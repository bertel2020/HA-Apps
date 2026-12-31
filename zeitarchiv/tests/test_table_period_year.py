"""Kalenderjahr als Zeitbezug einer Tabelle (ROADMAP 1.111): Auflösung der Spalten in Zeitfenster."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app import table_period
from app.api_routes import ApiDependencies, ApiState, TableQueryRequest, create_api_router
from app.storage import query
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 1, 15, 10, tzinfo=TZ)


def _resolve(range_key, offset, period_year, *, yoy=False, at=None, now=NOW):
    return table_period.column_period(range_key, offset, yoy, period_year, at, now)


def _start(period, range_key, now=NOW) -> datetime:
    """Beginn des Fensters, das die Abfrage mit diesem Ergebnis liest."""
    if period.future_start is not None:
        return period.future_start
    start = query._window(range_key, now, period.offset)[0]
    return query._shift_year(start, -1) if period.year_over_year else start


def _at(*args) -> datetime:
    return datetime(*args, tzinfo=TZ)


def test_without_a_calendar_year_the_column_stays_relative() -> None:
    period = _resolve("month", -3, None)
    assert (period.offset, period.relative, period.future_start) == (-3, True, None)


@pytest.mark.parametrize(
    ("range_key", "offset", "period_year", "start"),
    [
        ("month", -11, 0, _at(2026, 1, 1)),
        ("month", -10, 0, _at(2026, 2, 1)),
        ("month", -11, 2025, _at(2025, 1, 1)),
        ("month", 0, 2025, _at(2025, 12, 1)),
        ("month", -12, 2025, _at(2024, 12, 1)),
        ("quarter", -3, 2025, _at(2025, 1, 1)),
        ("year", 0, 2025, _at(2025, 1, 1)),
        ("day", 0, 2025, _at(2025, 12, 31)),
        ("week", 0, 2025, _at(2025, 12, 29)),
        ("hour", 0, 2025, _at(2025, 12, 31, 23)),
    ],
)
def test_calendar_columns_start_where_the_year_says(range_key, offset, period_year, start) -> None:
    assert _start(_resolve(range_key, offset, period_year), range_key) == start


def test_a_month_that_has_not_begun_is_not_queried() -> None:
    assert _resolve("month", -11, 0).future_start is None
    period = _resolve("month", -10, 0)
    assert (period.future_start, period.future_end) == (_at(2026, 2, 1), _at(2026, 3, 1))


def test_the_running_year_resolves_other_ranges_like_today() -> None:
    period = _resolve("day", 0, 0)
    assert (period.offset, period.relative) == (0, True)


def test_the_previous_year_of_a_month_stays_a_comparison() -> None:
    january = _resolve("month", -11, 0, yoy=True)
    assert january.year_over_year and _start(january, "month") == _at(2025, 1, 1)
    february = _resolve("month", -10, 0, yoy=True)
    assert february.future_start is None and not february.year_over_year
    assert _start(february, "month") == _at(2025, 2, 1)


@pytest.mark.parametrize(
    ("period_year", "range_key", "offset", "start"),
    [
        (0, "month", -11, _at(2024, 1, 1)),
        (0, "day", 0, _at(2024, 3, 5)),
        (2025, "month", -11, _at(2025, 1, 1)),
        (2025, "day", 0, _at(2025, 12, 31)),
    ],
)
def test_a_dashboard_date_moves_only_the_running_year(period_year, range_key, offset, start) -> None:
    assert _start(_resolve(range_key, offset, period_year, at=date(2024, 3, 5)), range_key) == start


@pytest.mark.parametrize("at", [NOW.date(), date(2027, 3, 1)])
def test_a_dashboard_date_of_today_or_later_has_no_effect(at) -> None:
    for period_year in (0, 2025):
        assert _resolve("month", -11, period_year, at=at) == _resolve("month", -11, period_year)


@pytest.mark.parametrize("range_key", ["week", "decade"])
def test_the_previous_year_of_other_ranges_keeps_todays_rules(range_key) -> None:
    period = _resolve(range_key, 0, 2025, yoy=True)
    assert period.year_over_year and period.offset == _resolve(range_key, 0, 2025).offset


def test_hours_are_counted_in_wall_time_across_summer_time() -> None:
    now = _at(2026, 7, 15, 10)
    assert _start(_resolve("hour", 0, 2025, now=now), "hour", now) == _at(2025, 12, 31, 23)


def test_an_hour_column_too_far_back_stays_empty() -> None:
    period = _resolve("hour", 0, 2000)
    assert period.future_start == _at(2000, 12, 31, 23)


@pytest.fixture
def endpoint(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "")
    router = create_api_router(ApiDependencies(
        data_dir=tmp_path, index=index, tz=TZ, coordinator=StorageCoordinator(), ingestion=None,
        api_token=lambda: "test", app_version="test", collect_notices=lambda: [], latest_backup=lambda: None,
    ), ApiState())
    yield next(route.endpoint for route in router.routes if route.path == "/api/query-table")
    index.close()


def _request(period_year, *columns) -> TableQueryRequest:
    return TableQueryRequest(entity_ids=["sensor.a"], period_year=period_year, columns=[
        {"range_key": key, "offset": offset, "year_over_year": False} for key, offset in columns
    ])


def test_the_query_names_the_year_and_leaves_future_months_empty(endpoint) -> None:
    year = datetime.now(TZ).year
    result = endpoint(_request(0, ("month", 0)))  # Dezember des laufenden Jahres
    column = result["columns"][0]
    assert result["calendar_year"] == year
    if datetime.now(TZ).month < 12:
        assert column["series"] == [] and column["is_current"] is False
        assert column["window_start"] == column["window_end"] == datetime(year, 12, 1, tzinfo=TZ).timestamp()


def test_the_query_without_a_year_answers_as_before(endpoint) -> None:
    assert "calendar_year" not in endpoint(_request(None, ("month", 0)))


@pytest.mark.parametrize("period_year", [1999, datetime.now(TZ).year + 1, -1])
def test_an_impossible_year_is_refused(endpoint, period_year) -> None:
    with pytest.raises(HTTPException) as error:
        endpoint(_request(period_year, ("month", 0)))
    assert error.value.status_code == 400


def test_a_year_2000_table_with_an_hour_column_answers(endpoint) -> None:
    result = endpoint(_request(2000, ("hour", 0), ("month", 0)))
    assert result["columns"][0]["series"] == []


def test_the_window_of_a_past_december_is_the_whole_month(endpoint) -> None:
    year = datetime.now(TZ).year - 1
    column = endpoint(_request(year, ("month", 0)))["columns"][0]
    start = datetime(year, 12, 1, tzinfo=TZ)
    assert column["window_start"] == start.timestamp()
    assert column["window_end"] == (start + timedelta(days=31)).timestamp()


def test_a_period_of_a_past_year_that_still_runs_is_the_current_one() -> None:
    # Die Dekade mit dem 31.12.2025 läuft noch: ihr Vergleich wird wie bei heute gekappt.
    assert _resolve("decade", 0, 2025).relative
    assert not _resolve("day", 0, 2025).relative


@pytest.mark.parametrize("range_key", ["month", "quarter"])
def test_an_absurd_offset_is_an_input_error(range_key) -> None:
    with pytest.raises(query.InvalidPeriodError):
        _resolve(range_key, -30000, 0)
