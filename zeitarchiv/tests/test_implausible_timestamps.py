"""Ein unsinniger Zeitstempel in einer Entität darf keine Seite mit einem 500 ersetzen (Issue HA-Zeitarchiv#20)."""

from __future__ import annotations

from zoneinfo import ZoneInfo

import pytest

from app import chart_period, dashboard_tiles, formatting
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
HUGE = 1.796e16  # Jahr ~569 Mio.: datetime.fromtimestamp wirft ValueError


@pytest.fixture
def index(tmp_path):
    idx = Index(tmp_path / "index.sqlite")
    try:
        yield idx
    finally:
        idx.close()


def _entity(index: Index, entity_id: str, first_ts: float, last_ts: float) -> None:
    index._conn.execute(
        "INSERT INTO entities (entity_id, aggregation_type, first_ts, last_ts, updated_at) VALUES (?, 'standard', ?, ?, 0)",
        (entity_id, first_ts, last_ts),
    )
    index._conn.commit()


def test_calendar_bounds_ignore_implausible_timestamps() -> None:
    rows = [
        {"first_ts": 1_700_000_000.0, "last_ts": 1_750_000_000.0},
        {"first_ts": 5.0, "last_ts": HUGE},
    ]
    bounds = chart_period.calendar_bounds(rows, TZ)
    assert bounds == {"calendar_first_date": "2023-11-14", "calendar_last_date": "2025-06-15"}


def test_calendar_bounds_without_plausible_values_are_empty() -> None:
    assert chart_period.calendar_bounds([{"first_ts": HUGE, "last_ts": HUGE}], TZ) == {
        "calendar_first_date": None, "calendar_last_date": None,
    }


def test_tiles_context_survives_an_entity_with_an_implausible_last_ts(index) -> None:
    _entity(index, "sensor.ok", 1_700_000_000.0, 1_750_000_000.0)
    _entity(index, "sensor.kaputt", 1_700_000_000.0, HUGE)
    context = dashboard_tiles.tiles_context(index, TZ, index.get_default_dashboard_id())
    assert context["calendar_last_date"] == "2025-06-15"


def test_timestamp_formatters_fall_back_instead_of_raising() -> None:
    assert formatting.format_timestamp(HUGE, TZ) == "—"
    assert formatting.format_day_month_timestamp(HUGE, TZ) == "—"
    assert formatting.format_time(HUGE, TZ) == ""
    assert formatting.format_timestamp(1_750_000_000.0, TZ) != "—"


def test_day_and_datetime_helpers_return_a_fallback_for_an_implausible_timestamp() -> None:
    assert formatting.iso_day(None, TZ) is None
    assert formatting.iso_day(HUGE, TZ) is None
    assert formatting.iso_day(1_750_000_000.0, TZ) == "2025-06-15"
    assert formatting.format_datetime_ts(HUGE, TZ, comma=True) == "—"
    assert formatting.format_datetime_ts(1_750_000_000.0, TZ, comma=True) != "—"
