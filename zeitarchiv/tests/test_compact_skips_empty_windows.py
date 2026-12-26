"""Verdichten läuft nicht mehr jedes leere Fenster eines gehaltenen Werts ab (compute_duration_rollup, reported_only).

Anlass: Bei Ziel 30 s sind es rund 87.000 Fenster je Monat, auch wenn der Sensor nur alle 5 Minuten meldet."""

from __future__ import annotations

import math
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import _paths  # noqa: F401
import pytest
from app.storage import cleanup, rollup

BERLIN = ZoneInfo("Europe/Berlin")
MONTH_START = datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()
MONTH_END = datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp()
# Kurz vor dem Ende der Sommerzeit, damit auch die örtlichen Stunden den Wechsel enthalten.
START = datetime(2026, 10, 24, 18, tzinfo=timezone.utc).timestamp()


def _grid(interval: int):
    return (
        lambda ts: datetime.fromtimestamp(math.floor(ts / interval) * interval, timezone.utc),
        lambda start: start + timedelta(seconds=interval),
    )


def test_the_work_depends_on_the_reports_not_on_the_length_of_the_month(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0
    original = rollup.compute_duration_rollup

    def counted(function):
        def wrapper(value):
            nonlocal calls
            calls += 1
            return function(value)
        return wrapper

    def spy(rows, boundary, key_fn, next_fn, *args, **kwargs):
        return original(rows, boundary, counted(key_fn), counted(next_fn), *args, **kwargs)

    monkeypatch.setattr(rollup, "compute_duration_rollup", spy)
    # Ein Wert je Stunde, jeweils mitten im Fenster: 720 Meldungen bei 86.400 Fenstern.
    rows = [(MONTH_START + hour * 3600 + 7.5, float(hour % 9), None, None) for hour in range(720)]
    cleanup._compacted_standard_rows(rows, 30, MONTH_END, (MONTH_START - 100, 3.0), None, MONTH_START)
    assert 0 < calls <= 8 * len(rows)


def _random_case(rng: random.Random) -> tuple[list[tuple], dict]:
    """Sortierte Zeilen aller Arten samt Randwert, Ausfällen, Haltegrenze und Fensterende."""
    interval = rng.choice([30, 300, 300, 3600, 3600])
    span = interval * rng.randint(3, 400 if interval == 30 else 90)
    resolved_window = rng.choice([30, 60, 300, 3600])
    # Zeitstempel oft genau auf dem Raster, sonst mit Mikrosekunden; seltene Meldungen lassen lange Lücken.
    stamps = []
    for _ in range(rng.choice([1, 2, 5, 20, 80])):
        ts = START + rng.uniform(0, span)
        stamps.append(START + round((ts - START) / 30) * 30.0 if rng.random() < 0.3 else round(ts, 6))
    with_resolved = rng.random() < 0.6
    rows: list[tuple] = []
    for ts in stamps:
        value = rng.choice([0.0, rng.uniform(-50, 500), round(rng.uniform(0, 30), 1)])
        kind = rng.random()
        if with_resolved and kind < 0.4:
            ts = math.ceil(ts / resolved_window) * float(resolved_window)
            rows.append((ts, value, value - rng.random(), value + rng.random()))
            if rng.random() < 0.5:
                rows.append((ts + rollup.CARRY_OFFSET, value + 1.7, None, None))
        else:
            rows.append((ts, value, None, None))
            if kind > 0.85:
                rows.append((ts, value + 0.3, None, None))
    rows.sort(key=lambda row: (row[0], row[1]))
    outages = []
    for _ in range(rng.choice([0, 0, 1, 4])):
        begin = START + rng.uniform(-span / 4, span)
        if rng.random() < 0.3:
            begin = math.floor(begin / interval) * float(interval)
        outages.append((begin, None if rng.random() < 0.15 else begin + rng.choice([5, interval, span / 5])))
    return rows, {
        "interval": interval,
        "boundary": rng.choice([None, (START - rng.choice([0.5, 40, 50_000]), rng.choice([0.0, 12.3]))]),
        "window_start": rng.choice([rows[0][0] - interval, START, START + span / 3]),
        "hold_end": rng.choice([START + span, START + span * rng.random(), rows[-1][0], rows[-1][0] + 90_000]),
        "outages": outages or None,
        "known_from": rng.choice([None, START - 100_000, START + span / 2]),
        "resolved_window": rng.choice([None, float(resolved_window)]),
    }


def _seen(rows: list[tuple], case: dict, every: list, reported: list) -> set[str]:
    """Welche Sonderfälle dieser Zufallsfall enthält."""
    checks = {
        "übersprungen": len(reported) < len(every),
        "zusammengefasst": any(row[2] is not None for row in rows),
        "Haltezeile": any(rollup.is_carry(row) for row in rows),
        "gleicher Zeitstempel": len({row[0] for row in rows}) < len(rows),
        "Randwert": case["boundary"] is not None,
        "Ausfall": case["outages"] is not None,
        "Haltegrenze": any(
            later[0] - row[0] > rollup.HOLD_LIMIT_SECONDS for row, later in zip(rows, rows[1:])
        ) and case["known_from"] is None,
        "Ende vor der letzten Zeile": case["hold_end"] < rows[-1][0],
        "angebrochenes Fenster": any(0 < row.covered_seconds < case["interval"] for row in reported),
    }
    return {name for name, hit in checks.items() if hit}


@pytest.mark.parametrize("grid", ["Raster", "örtliche Stunden"])
def test_reported_windows_are_bit_identical_to_the_full_run(grid: str) -> None:
    rng = random.Random(20261226)
    seen: Counter[str] = Counter()
    for number in range(600):
        rows, case = _random_case(rng)
        functions = _grid(case["interval"]) if grid == "Raster" else (
            rollup.named_bucket_key(BERLIN, "stunde"), rollup.named_bucket_next(BERLIN, "stunde"),
        )
        args = (
            rows, case["boundary"], *functions, case["window_start"], case["hold_end"],
            case["outages"], case["known_from"], case["resolved_window"],
        )
        every = rollup.compute_duration_rollup(*args)
        reported = rollup.compute_duration_rollup(*args, reported_only=True)
        # Gleichheit der Dataclass vergleicht jedes Feld exakt, ohne Toleranz.
        assert reported == [row for row in every if row.reports], (number, rows, case)
        seen.update(_seen(rows, case, every, reported))
    assert len(seen) == 9 and min(seen.values()) >= 20, seen


def test_compacted_rows_are_the_same_as_without_skipping(monkeypatch: pytest.MonkeyPatch) -> None:
    original = rollup.compute_duration_rollup

    def full_run(*args, reported_only=False, **kwargs):
        fine = original(*args, **kwargs)
        return [row for row in fine if row.reports] if reported_only else fine

    rng = random.Random(4711)
    shortened = 0
    for number in range(400):
        rows, case = _random_case(rng)
        # Das Monatsende liegt immer hinter der letzten Zeile, manchmal knapp dahinter und mitten im Fenster.
        month_end = rows[-1][0] + rng.choice([2.0, 1800.0, 90_000.0, math.inf])
        args = (rows, case["interval"], month_end, case["boundary"], case["outages"], case["known_from"])
        skipped = cleanup._compacted_standard_rows(*args)
        with monkeypatch.context() as patch:
            patch.setattr(rollup, "compute_duration_rollup", full_run)
            assert skipped == cleanup._compacted_standard_rows(*args), (number, rows, case)
        shortened += skipped is not rows
    assert shortened >= 50
