"""Mittelwerte nach Dauer in den Ansichten: dieselbe Stunde, derselbe Tag, derselbe Monat überall gleich.

Die Rechnung selbst prüft test_duration_rollup.py. Hier geht es um den Weg durch Aufnahme, Archivierung und Abfrage."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app import ai_tools, energiedashboard_routes as ed
from app.api_routes import _table_aggregates
from app.storage import cleanup, query, rollup, rotate
from app.storage.index import Index
from app.storage.ingestion import IngestEvent, IngestionService
from test_energiedashboard_flow import _FesteUhr
from test_price_before_window_and_units import _tarif_vor_dem_fenster

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.leistung"


def _at(month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=TZ)


class Plant:
    """Schickt Werte wie die Integration und fragt wie die Oberfläche."""

    def __init__(self, tmp_path: Path) -> None:
        self.dir = tmp_path
        self.index = Index(tmp_path / "index.sqlite")
        self.service = IngestionService(tmp_path, self.index, TZ)
        self.count = 0

    def send(self, when: datetime, value: float | None, outages: bool = True, **fields) -> str:
        self.count += 1
        if value is None:
            fields["state"] = "unavailable"
        else:
            fields["outages"] = outages
        return self.service.ingest(IngestEvent(
            event_id=f"e{self.count}", entity_id=ENTITY, ts=when.timestamp(), domain="sensor", state_class="measurement",
            unit="W", value=value, **fields,
        ))

    def rotate(self, now: datetime) -> None:
        rotate.rotate_if_needed(self.dir, ENTITY, now.timestamp(), self.index, TZ)

    def values(self, range_key: str, now: datetime, chart_type: str = "bar", offset: int = 0) -> dict[float, float]:
        result = query.query_series(self.dir, self.index, ENTITY, range_key, TZ, now, offset=offset, chart_type=chart_type)
        return {point["ts"]: point["value"] for point in result["points"]}

    def days(self, start: datetime, end: datetime, now: datetime) -> dict[float, query.DailyPoint]:
        points = query.query_daily_series(self.dir, self.index, ENTITY, start, end, TZ, now)
        return {point.day_start: point for point in points}

    def rollup_rows(self, level: str, start: datetime, end: datetime) -> dict[float, rollup.FineRow]:
        rows = query._read_rollup_rows(self.dir, ENTITY, level, start.timestamp(), end.timestamp())
        return {row.bucket_start: row for row in rows}


@pytest.fixture()
def plant(tmp_path: Path):
    plant = Plant(tmp_path)
    yield plant
    plant.index.close()


def _pump_day(plant: Plant, month: int, day: int) -> None:
    """10:00 bis 10:12 läuft die Pumpe und meldet jede Minute, danach steht sie und meldet nur einmal 0."""
    plant.send(_at(month, day, 0), 0.0)
    for minute in range(12):
        plant.send(_at(month, day, 10, minute), 1000.0 + minute)
    plant.send(_at(month, day, 10, 12), 0.0)


PUMP_HOUR = sum(1000.0 + minute for minute in range(12)) / 60


def test_the_same_hour_is_equal_in_every_view_before_and_after_archiving(plant: Plant) -> None:
    _pump_day(plant, 6, 20)
    hour = _at(6, 20, 10).timestamp()
    live = _at(6, 21, 12)
    for archived in (False, True):
        now = live
        if archived:
            plant.send(_at(7, 2), 0.0)
            now = _at(7, 2, 12)
            plant.rotate(now)
            assert (plant.dir / "archive" / ENTITY / "2026-06.parquet").exists()
        back = (now.date() - live.date()).days
        assert plant.values("day", now, offset=-1 - back)[hour] == pytest.approx(PUMP_HOUR)
        five_minutes = plant.values("day", now, "line", offset=-1 - back)
        assert sum(five_minutes[hour + step * 300] for step in range(12)) / 12 == pytest.approx(PUMP_HOUR)
        day = plant.days(_at(6, 20), _at(6, 21), now)[_at(6, 20).timestamp()]
        assert day.value == pytest.approx(PUMP_HOUR / 24)
        assert (day.min_value, day.max_value) == (0.0, 1011.0)


def test_the_month_is_equal_before_and_after_archiving(plant: Plant) -> None:
    for day in (1, 9, 20, 30):
        _pump_day(plant, 6, day)
    month = _at(6, 1).timestamp()
    before = plant.values("year", _at(6, 30, 23, 59))[month]
    plant.send(_at(7, 2), 0.0)
    plant.rotate(_at(7, 2, 12))
    after = plant.values("year", _at(7, 2, 12))[month]
    assert after == pytest.approx(4 * PUMP_HOUR / (30 * 24))
    assert before == pytest.approx(after, rel=1e-3)


def test_yesterdays_value_counts_for_the_average_but_not_as_todays_maximum(plant: Plant) -> None:
    """Der Tageshöchstwert eines Ertragszählers, der kurz nach Mitternacht auf 0 springt."""
    plant.send(_at(6, 19, 20), 5000.0)
    plant.send(_at(6, 20, 2), 0.0)
    plant.send(_at(6, 20, 12), 100.0)
    day = plant.days(_at(6, 20), _at(6, 21), _at(6, 21, 12))[_at(6, 20).timestamp()]
    assert (day.min_value, day.max_value) == (0.0, 100.0)
    assert day.value == pytest.approx((2 * 5000.0 + 12 * 100.0) / 24)


def test_an_outage_across_the_month_change_is_taken_out_of_both_months(plant: Plant) -> None:
    plant.send(_at(6, 1), 100.0)
    plant.send(_at(6, 30, 12), 200.0)
    plant.send(_at(6, 30, 18), None)
    plant.send(_at(7, 1, 6), 50.0)
    plant.rotate(_at(7, 1, 6))
    june = plant.rollup_rows("monat", _at(6, 1), _at(7, 1))[_at(6, 1).timestamp()]
    assert june.covered_seconds == pytest.approx((30 * 24 - 6) * 3600)
    july = plant.days(_at(7, 1), _at(7, 2), _at(7, 2, 12))[_at(7, 1).timestamp()]
    assert july.value == pytest.approx(50.0) and july.hours == 18


def test_a_late_outage_message_recomputes_the_archived_month(plant: Plant) -> None:
    """Home Assistant ist über den Monatswechsel aus: Die App archiviert, der Ausfallbeginn kommt erst danach."""
    plant.send(_at(6, 1), 100.0)
    plant.rotate(_at(7, 1, 6))
    assert len(plant.rollup_rows("stunde", _at(6, 30), _at(7, 1))) == 24
    plant.send(_at(6, 30, 12), None)
    plant.send(_at(7, 1, 8), 50.0)
    assert len(plant.rollup_rows("stunde", _at(6, 30), _at(7, 1))) == 12


def test_a_silent_month_keeps_its_value(plant: Plant) -> None:
    plant.send(_at(5, 10), 21.0)
    plant.rotate(_at(6, 2))
    plant.send(_at(7, 5), 25.0)
    months = plant.values("year", _at(7, 6))
    assert months[_at(6, 1).timestamp()] == pytest.approx(21.0)
    assert months[_at(7, 1).timestamp()] == pytest.approx((4 * 21.0 + 1 * 25.0) / 5)


def test_a_silent_month_stays_empty_without_outage_reports(plant: Plant) -> None:
    plant.send(_at(5, 10), 21.0, outages=False)
    plant.rotate(_at(6, 2))
    plant.send(_at(7, 5), 25.0, outages=False)
    assert _at(6, 1).timestamp() not in plant.values("year", _at(7, 6))


def test_correcting_the_last_value_also_updates_the_start_of_the_next_month(plant: Plant) -> None:
    plant.send(_at(5, 31, 20), 10.0)
    plant.send(_at(6, 1, 6), 30.0)
    plant.rotate(_at(7, 1, 12))
    first = _at(6, 1).timestamp()
    assert plant.rollup_rows("stunde", _at(6, 1), _at(6, 2))[first].value == 10.0
    assert cleanup.correct_raw_value(plant.dir, plant.index, ENTITY, _at(5, 31, 20).timestamp(), 10.0, 12.0, TZ, now=_at(7, 1, 12))
    assert plant.rollup_rows("stunde", _at(6, 1), _at(6, 2))[first].value == 12.0
    assert plant.rollup_rows("monat", _at(6, 1), _at(7, 1))[first].value == pytest.approx((6 * 12.0 + 714 * 30.0) / 720)


def test_a_rebuild_gives_the_same_rollups_as_archiving(plant: Plant) -> None:
    plant.send(_at(5, 31, 20), 10.0)
    plant.send(_at(6, 1, 6), 30.0)
    plant.send(_at(6, 12, 6), None)
    plant.send(_at(6, 14, 6), 40.0)
    plant.rotate(_at(7, 1, 12))
    archived = plant.rollup_rows("stunde", _at(5, 1), _at(7, 1))
    rollup.rebuild_entity_rollups(plant.dir, ENTITY, "standard", TZ, index=plant.index)
    assert plant.rollup_rows("stunde", _at(5, 1), _at(7, 1)) == archived


@pytest.mark.parametrize("reports_outages", [False, True])
def test_a_tariff_unchanged_for_weeks_still_prices_everything(monkeypatch, tmp_path: Path, reports_outages: bool) -> None:
    plant, config = _tarif_vor_dem_fenster(tmp_path, mit_wechsel=False)
    if reports_outages:
        plant.index._conn.execute("UPDATE entities SET outages_since = first_ts WHERE entity_id = 'sensor.preis'")
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    try:
        kpi = plant.service.compute_flow(config, "month", 0)["kpi"]
        assert kpi["netzbezug_cost"] == pytest.approx(0.60, abs=0.01)
        assert kpi["kosten_luecke"] == []
    finally:
        plant.close()


@pytest.mark.parametrize("chart_type", ["bar", "line"])
def test_the_value_from_yesterday_is_not_the_maximum_of_today(plant: Plant, chart_type: str) -> None:
    plant.send(_at(6, 9, 22), 500.0)
    plant.send(_at(6, 10, 3, 20), 100.0)
    plant.send(_at(6, 10, 8), 120.0)
    result = query.query_series(plant.dir, plant.index, ENTITY, "day", TZ, _at(6, 10, 12), chart_type=chart_type)
    totals = _table_aggregates(result)
    assert (totals["min"], totals["max"]) == (100.0, 120.0)
    assert totals["avg"] > 120.0  # für das Mittel zählt der gehaltene Wert


def test_a_day_without_any_report_still_shows_the_held_value(plant: Plant) -> None:
    plant.send(_at(6, 9, 22), 500.0)
    totals = _table_aggregates(
        query.query_series(plant.dir, plant.index, ENTITY, "day", TZ, _at(6, 10, 6), chart_type="bar")
    )
    assert (totals["min"], totals["max"]) == (500.0, 500.0)


def test_the_assistant_gets_the_same_extremes(plant: Plant) -> None:
    plant.send(_at(6, 9, 22), 500.0)
    plant.send(_at(6, 10, 3, 20), 100.0)
    plant.send(_at(6, 10, 8), 120.0)
    points = query.query_series(plant.dir, plant.index, ENTITY, "day", TZ, _at(6, 10, 12), chart_type="bar")["points"]
    window = ai_tools._Window(_at(6, 10), _at(6, 10, 12), _at(6, 11), points, True)
    measures = ai_tools._measures("standard", window, 1, TZ)
    assert (measures["min"], measures["max"]) == (100.0, 120.0)
