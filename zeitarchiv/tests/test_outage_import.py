"""Importierte Werte in einem gemeldeten Ausfall erscheinen im Verlauf (HA-Zeitarchiv, Issue 25).

Die Mittelwerte nach Dauer lassen einen Ausfall aus. Wurde er per Import gefüllt, blieb der Verlauf ein einziger Punkt,
obwohl „Werte bearbeiten“ alle Werte zeigte."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.storage import hotbuffer, outage_trim, query, rollup
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.symcon_import import import_rows

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.hof_temperatur"
HOUR = 3600.0


@pytest.fixture()
def index(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "measurement", "°C", "Hof")
    yield index
    index.close()


def _outage(index: Index, start: float, end: float | None) -> None:
    with index._lock, index._conn:
        index._conn.execute("INSERT INTO value_outages VALUES (?, ?, ?)", (ENTITY, start, end))


def _rows(start: float, hours: int) -> list[tuple[float, float]]:
    return [(start + i * HOUR / 4, 4.0 + i % 20 / 10) for i in range(hours * 4)]


# --- Ausfall kürzen ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("end", "stamps", "expected"),
    [
        (100_000, [10_000, 20_000, 30_000], [(0, 10_000), (30_000, 100_000)]),
        (None, [10_000, 20_000], [(0, 10_000), (20_000, None)]),
        (30_000, [30, 20_000, 29_990], []),  # Reste unter einer Minute entfallen
        (200_000, [10_000, 20_000, 100_000, 110_000], [(0, 10_000), (20_000, 100_000), (110_000, 200_000)]),  # Loch > 12 h
        (100_000, [10_000], [(0, 100_000)]),  # ein einzelner Wert deckt keine Zeit ab
        (100_000, [-5, 100_000, 100_005], [(0, 100_000)]),
    ],
)
def test_values_split_the_outage(index: Index, end, stamps, expected) -> None:
    _outage(index, 0, end)
    changed = index.cut_value_outages(ENTITY, stamps)
    assert index.list_value_outages(ENTITY) == expected
    assert (changed is None) == (expected == [(0, end)])


# --- Import -----------------------------------------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(TZ)


def _day_points(tmp_path: Path, index: Index, start: float) -> list[dict]:
    window = datetime.fromtimestamp(start, TZ)
    fine = query.query_series(
        tmp_path, index, ENTITY, "day", TZ, _now(), offset=(window.date() - _now().date()).days,
    )
    return fine["points"]


def _previous_month() -> tuple[int, int]:
    now = _now()
    return (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)


@pytest.fixture()
def day() -> float:
    """Ein Tag im Vormonat: unabhängig vom Datum, an dem der Test läuft, ganz vorbei."""
    return datetime(*_previous_month(), 15, tzinfo=TZ).timestamp()


def test_imported_values_inside_an_outage_are_shown(tmp_path: Path, index: Index, day: float) -> None:
    _outage(index, day - 5 * HOUR, day + 40 * HOUR)
    import_rows(tmp_path, index, _rows(day - 2 * HOUR, 30), ENTITY, TZ)
    points = _day_points(tmp_path, index, day)
    assert len(points) > 200
    assert max(p["value"] for p in points) > min(p["value"] for p in points)


def test_importing_the_same_values_again_repairs_chart_and_rollup(tmp_path: Path, index: Index, day: float) -> None:
    rows = _rows(day, 24)
    import_rows(tmp_path, index, rows, ENTITY, TZ)
    good = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "monat")).to_pylist()
    _outage(index, day - HOUR, day + 30 * HOUR)
    rollup.replace_months_from(tmp_path, ENTITY, day, TZ, index)
    assert len(_day_points(tmp_path, index, day)) <= 1

    import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True)
    assert len(_day_points(tmp_path, index, day)) > 200
    again = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "monat")).to_pylist()
    assert again[0]["min_value"] == good[0]["min_value"] and again[0]["max_value"] == good[0]["max_value"]


# --- Bestehende Ausfälle nach dem Update ------------------------------------------------------------------------------


def _run_until_done(tmp_path: Path, index: Index) -> None:
    coordinator = StorageCoordinator()
    for _ in range(5):
        outage_trim.process_pending(tmp_path, index, TZ, coordinator)
    assert json.loads(index.get_setting(outage_trim.SETTING_PENDING)) == []


def test_existing_outages_are_repaired_once(tmp_path: Path, index: Index, day: float) -> None:
    import_rows(tmp_path, index, _rows(day, 24), ENTITY, TZ)
    _outage(index, day - HOUR, day + 30 * HOUR)
    rollup.replace_months_from(tmp_path, ENTITY, day, TZ, index)
    _run_until_done(tmp_path, index)
    assert len(_day_points(tmp_path, index, day)) > 200
    month = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "monat")).to_pylist()
    assert month[0]["covered_seconds"] > 23 * HOUR


def test_heartbeats_leave_the_outage_alone(tmp_path: Path, index: Index, day: float) -> None:
    import_rows(tmp_path, index, [(day + i * HOUR, 6.7) for i in range(24)], ENTITY, TZ)
    _outage(index, day - HOUR, day + 30 * HOUR)
    _run_until_done(tmp_path, index)
    assert index.list_value_outages(ENTITY) == [(day - HOUR, day + 30 * HOUR)]


def test_a_resolved_window_from_before_the_outage_is_no_evidence(tmp_path: Path, index: Index) -> None:
    """Mittel des angeschnittenen Fensters, Haltezeile und Lebenszeichen: Der Sensor ist wirklich ausgefallen."""
    start = _now().timestamp() - 10 * HOUR
    end = (start // 300 + 1) * 300
    hotbuffer.append_records(tmp_path, ENTITY, [
        (end, 5.2, None, 5.0, 5.4), (end + rollup.CARRY_OFFSET, 5.0, None, None, None),
        (end + 2 * HOUR, 5.0, None, None, None), (end + 3 * HOUR, 5.0, None, None, None),
    ], TZ)
    _outage(index, start, None)
    _run_until_done(tmp_path, index)
    assert index.list_value_outages(ENTITY) == [(start, None)]
