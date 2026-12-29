"""Einschaltdauer eines Schalters über archivierte Monate, in denen er sich nicht meldet, und unabhängig davon, in welcher
Reihenfolge die Monate ins Archiv kommen.

Ein Archivmonat entsteht nur durch eine Meldung. Der Zustand davor gilt aber weiter: Die Dauer muss in „Automatisch“, in
fester Gruppierung und in einer unabhängigen Rechnung aus den Wechseln dieselbe sein."""

from __future__ import annotations

import datetime as _dt
import itertools
import random
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.dataset as ds
import pytest

from app.storage import cleanup, hotbuffer, rollup, symcon_import
from app.storage import query as query_mod
from app.storage.index import Index
from app.storage.rotate import rotate_all_stale, rotate_month_file

TZ = ZoneInfo("Europe/Berlin")
SWITCH = "binary_sensor.pytest_pumpe"
#: Kurz nach beiden Zeitumstellungen: Die rollierende Woche und der Monat enthalten sie.
NOWS = {
    "fruehjahr": _dt.datetime(2024, 4, 3, 10, 7, 30, tzinfo=TZ),
    "herbst": _dt.datetime(2024, 11, 2, 10, 7, 30, tzinfo=TZ),
}


def _ts(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> float:
    return _dt.datetime(year, month, day, hour, minute, tzinfo=TZ).timestamp()


#: Wechsel je Fall, als Tage vor „jetzt“.
PATTERNS = {
    "dauernd an": [(450.3, 1.0)],
    "an, aus nach fünf Monaten, wieder an": [(450.3, 1.0), (300.7, 0.0), (299.1, 1.0), (140.6, 0.0), (75.2, 1.0)],
    "dauernd aus nach dem Ausschalten": [(450.3, 1.0), (200.4, 0.0)],
    "an seit diesem Monat": [(450.3, 0.0), (0.4, 1.0)],
}


def _on_seconds(rows: list[tuple[float, float]], start: float, end: float) -> float:
    following = [row[0] for row in rows[1:]] + [float("inf")]
    return sum(max(0.0, min(b, end) - max(ts, start)) for (ts, value), b in zip(rows, following, strict=True) if value >= 0.5)


@pytest.fixture
def index(tmp_path: Path):
    built = Index(tmp_path / "index.sqlite")
    yield built
    built.close()


def _hot(data_dir: Path, index: Index, entity_id: str, rows: list[tuple[float, float]]) -> list[Path]:
    """Schreibt jeden Monat in seine Hot-Datei und gibt sie aufsteigend zurück."""
    paths = []
    for _month, group in itertools.groupby(rows, key=lambda row: f"{_dt.datetime.fromtimestamp(row[0], TZ):%Y-%m}"):
        part = list(group)
        hotbuffer.append_many(data_dir, entity_id, part, TZ)
        paths.append(hotbuffer.hot_path(data_dir, entity_id, part[0][0], TZ))
    index.set_first_ts_and_add_rows(entity_id, rows[0][0], len(rows))
    return paths


# --- Monate ohne Wechsel ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("now", NOWS.values(), ids=NOWS)
@pytest.mark.parametrize("pattern", PATTERNS)
def test_silent_months_count_the_same_in_every_grouping(tmp_path: Path, index: Index, now, pattern: str) -> None:
    rows = [(now.timestamp() - days * 86400, value) for days, value in PATTERNS[pattern]]
    index.get_or_create_entity(SWITCH, "binary_sensor", None, None)
    _hot(tmp_path, index, SWITCH, rows)
    rotate_all_stale(tmp_path, index, TZ, now=now)
    for range_key, offset, continuous, kind in itertools.product(
        ("week", "month", "quarter", "year", "decade"), (0, -1), (True, False), ("bar", "line"),
    ):
        case = (range_key, offset, continuous, kind)
        result = query_mod.query_series(
            tmp_path, index, SWITCH, range_key, TZ, now, offset, continuous, chart_type=kind,
        )
        lo, hi = result["window_start"], result["window_end"]
        expected = _on_seconds(rows, lo, min(hi, now.timestamp()))
        assert sum(p["value"] for p in result["points"]) == pytest.approx(expected, abs=1e-3), case
        stamps = [p["ts"] for p in result["points"]]
        assert stamps == sorted(set(stamps)), case
        starts = sum(1 for (_, before), (ts, value) in itertools.pairwise([(0.0, 0.0), *rows]) if value > before and lo <= ts < hi)
        assert sum(p["count"] for p in result["points"]) == starts, case
        fixed = query_mod.query_bucket_series(tmp_path, index, SWITCH, range_key, 86400, TZ, now, offset, continuous)
        assert sum(p["value"] for p in fixed["points"]) == pytest.approx(expected, abs=1e-3), case


@pytest.mark.parametrize("season", NOWS)
def test_each_silent_section_is_as_long_as_the_calendar_says(tmp_path: Path, index: Index, season: str) -> None:
    now = NOWS[season]
    index.get_or_create_entity(SWITCH, "binary_sensor", None, None)
    _hot(tmp_path, index, SWITCH, [(now.timestamp() - 450 * 86400, 1.0)])
    rotate_all_stale(tmp_path, index, TZ, now=now)
    for range_key, level in (("month", "tag"), ("year", "monat")):
        points = query_mod.query_series(tmp_path, index, SWITCH, range_key, TZ, now, -1, chart_type="bar")["points"]
        key_fn, next_fn = rollup.named_bucket_key(TZ, level), rollup.named_bucket_next(TZ, level)
        assert len(points) == {"fruehjahr": {"tag": 31, "monat": 12}, "herbst": {"tag": 31, "monat": 5}}[season][level]
        for point in points[level == "monat":]:  # ohne den Monat des Einschaltens
            assert point["value"] == pytest.approx(next_fn(key_fn(point["ts"])).timestamp() - point["ts"])
    days = query_mod.query_daily_series(
        tmp_path, index, SWITCH, now - _dt.timedelta(days=200), now - _dt.timedelta(days=2), TZ, now,
    )
    assert sum(day.value for day in days) == pytest.approx(
        (now - _dt.timedelta(days=2)).timestamp() - (now - _dt.timedelta(days=200)).timestamp()
    )


def test_a_silent_month_that_still_has_a_rollup_is_not_counted_twice(tmp_path: Path, index: Index) -> None:
    """Rollup ohne Archivdatei (die Rohwerte gibt es nicht mehr): Seine Zahl gilt, auch wenn sie null ist."""
    now = NOWS["fruehjahr"]
    index.get_or_create_entity(SWITCH, "binary_sensor", None, None)
    rows = [(_ts(2023, 11, 5), 1.0), (_ts(2023, 12, 1, 0), 0.0), (_ts(2024, 1, 10), 0.0), (_ts(2024, 2, 1, 0), 1.0)]
    _hot(tmp_path, index, SWITCH, rows)
    rotate_all_stale(tmp_path, index, TZ, now=now)
    for month in ("2023-12", "2024-01"):
        (tmp_path / "archive" / SWITCH / f"{month}.parquet").unlink()
    result = query_mod.query_series(tmp_path, index, SWITCH, "year", TZ, now, continuous=True)
    assert sum(p["value"] for p in result["points"]) == pytest.approx(_on_seconds(rows, result["window_start"], now.timestamp()))


def test_a_week_with_changes_costs_no_extra_reading(tmp_path: Path, index: Index, monkeypatch) -> None:
    now = NOWS["fruehjahr"]
    index.get_or_create_entity(SWITCH, "binary_sensor", None, None)
    _hot(tmp_path, index, SWITCH, [(_ts(2024, 3, day), float(day % 2)) for day in range(1, 31)])
    rotate_all_stale(tmp_path, index, TZ, now=now)
    read = []
    original = cleanup.iter_raw_rows
    monkeypatch.setattr(cleanup, "iter_raw_rows", lambda *a, **k: read.append(a[3:5]) or original(*a, **k))
    query_mod.query_series(tmp_path, index, SWITCH, "week", TZ, now, continuous=True)
    assert len(read) == 1, "nur die angeschnittene erste Stunde"


# --- Reihenfolge der Archivierung ------------------------------------------------------------------------------------

#: Jeder Monatsanfang hängt am Monat davor: Der Schalter ist über den Wechsel an oder aus, der März fehlt.
MONTHS = [
    (_ts(2023, 9, 10), 1.0), (_ts(2023, 9, 20), 0.0), (_ts(2023, 9, 30, 22), 1.0),
    (_ts(2023, 10, 29, 6), 0.0), (_ts(2023, 10, 31, 23), 1.0),
    (_ts(2023, 11, 15), 0.0), (_ts(2023, 12, 3), 1.0), (_ts(2024, 1, 20), 0.0), (_ts(2024, 1, 31, 5), 1.0),
    (_ts(2024, 2, 9), 0.0), (_ts(2024, 2, 28), 1.0), (_ts(2024, 4, 2), 0.0), (_ts(2024, 4, 30, 23), 1.0), (_ts(2024, 5, 4), 0.0),
]
LATER = _dt.datetime(2024, 6, 10, 12, tzinfo=TZ)
KINDS = {
    "switch": (SWITCH, "binary_sensor", None, None, MONTHS),
    "counter": ("sensor.pytest_zaehler", "sensor", "total_increasing", "kWh", [(ts, 100.0 + i * 3) for i, (ts, _) in enumerate(MONTHS)]),
    "standard": ("sensor.pytest_temperatur", "sensor", "measurement", "°C", [(ts, 20.0 + i) for i, (ts, _) in enumerate(MONTHS)]),
}


def _rollups(data_dir: Path, entity_id: str) -> dict[str, list[dict]]:
    found = {}
    for level in ("stunde", "tag", "monat", "jahr"):
        path = rollup.rollup_path(data_dir, entity_id, level)
        if path.exists():
            found[level] = sorted(ds.dataset(path).to_table().to_pylist(), key=lambda row: row["bucket_start"])
    return found


def _ascending(tmp_path: Path, kind: str) -> dict[str, list[dict]]:
    entity_id, domain, state_class, unit, rows = KINDS[kind]
    data_dir = tmp_path / "aufsteigend"
    data_dir.mkdir()
    index = Index(data_dir / "index.sqlite")
    index.get_or_create_entity(entity_id, domain, state_class, unit)
    for path in _hot(data_dir, index, entity_id, rows):
        rotate_month_file(path, data_dir, entity_id, index, TZ)
    index.close()
    return _rollups(data_dir, entity_id)


ORDERS = {
    "absteigend": lambda paths: paths[::-1],
    **{f"gemischt {seed}": (lambda paths, seed=seed: random.Random(seed).sample(paths, len(paths))) for seed in range(3)},
}


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("order", ORDERS)
def test_the_order_of_archiving_does_not_change_the_rollups(tmp_path: Path, index: Index, kind: str, order: str) -> None:
    entity_id, domain, state_class, unit, rows = KINDS[kind]
    index.get_or_create_entity(entity_id, domain, state_class, unit)
    paths = _hot(tmp_path, index, entity_id, rows)
    for path in ORDERS[order](paths):
        rotate_month_file(path, tmp_path, entity_id, index, TZ)
    assert _rollups(tmp_path, entity_id) == _ascending(tmp_path, kind)


def test_stale_months_are_archived_oldest_first(tmp_path: Path, index: Index, monkeypatch) -> None:
    index.get_or_create_entity(SWITCH, "binary_sensor", None, None)
    paths = _hot(tmp_path, index, SWITCH, MONTHS)
    original = Path.glob
    # Das Dateisystem gibt die Dateien in beliebiger Reihenfolge zurück.
    monkeypatch.setattr(Path, "glob", lambda self, *a, **k: iter(sorted(original(self, *a, **k), reverse=True)))
    assert hotbuffer.find_stale_hot_files(tmp_path, SWITCH, LATER.timestamp(), TZ) == paths
    assert rotate_all_stale(tmp_path, index, TZ, now=LATER) == len(paths)
    monkeypatch.undo()
    assert _rollups(tmp_path, SWITCH) == _ascending(tmp_path, "switch")


# --- Ein früherer Monat ändert sich nachträglich ---------------------------------------------------------------------


def _assert_like_a_full_rebuild(data_dir: Path, index: Index) -> None:
    patched = _rollups(data_dir, SWITCH)
    rollup.rebuild_entity_rollups(data_dir, SWITCH, "switch", TZ, index=index)
    assert patched == _rollups(data_dir, SWITCH)


@pytest.fixture
def archived(tmp_path: Path, index: Index):
    index.get_or_create_entity(SWITCH, "binary_sensor", None, None)
    _hot(tmp_path, index, SWITCH, MONTHS)
    rotate_all_stale(tmp_path, index, TZ, now=LATER)
    return tmp_path, index


def test_importing_an_earlier_month_gives_the_next_one_its_state(tmp_path: Path, index: Index) -> None:
    index.get_or_create_entity(SWITCH, "binary_sensor", None, None)
    later = [row for row in MONTHS if row[0] >= _ts(2024, 1, 1, 0)]
    _hot(tmp_path, index, SWITCH, later)
    rotate_all_stale(tmp_path, index, TZ, now=LATER)
    symcon_import.import_rows(tmp_path, index, [row for row in MONTHS if row not in later], SWITCH, TZ)
    january = next(row for row in _rollups(tmp_path, SWITCH)["monat"] if row["bucket_start"] == _ts(2024, 1, 1, 0))
    assert january["on_seconds"] == pytest.approx(_on_seconds(MONTHS, _ts(2024, 1, 1, 0), _ts(2024, 2, 1, 0)))
    _assert_like_a_full_rebuild(tmp_path, index)


def test_purging_the_last_change_of_a_month_updates_the_next_one(archived) -> None:
    data_dir, index = archived
    cleanup.soft_delete(index, SWITCH, [_ts(2024, 2, 28)], deleted_at=time.time())
    cleanup.purge_archived_months(data_dir, index, TZ, LATER)
    _assert_like_a_full_rebuild(data_dir, index)


def test_a_late_value_for_an_archived_month_updates_the_next_one(archived) -> None:
    data_dir, index = archived
    late = (_ts(2024, 1, 31, 20), 0.0)
    hotbuffer.append_many(data_dir, SWITCH, [late], TZ)
    rotate_all_stale(data_dir, index, TZ, now=LATER)
    february = next(row for row in _rollups(data_dir, SWITCH)["monat"] if row["bucket_start"] == _ts(2024, 2, 1, 0))
    assert february["on_seconds"] == pytest.approx(
        _on_seconds(sorted([*MONTHS, late]), _ts(2024, 2, 1, 0), _ts(2024, 3, 1, 0))
    )
    _assert_like_a_full_rebuild(data_dir, index)
