"""Export-API (export_api.py, export_api_routes.py, ROADMAP 1.65 Schritte A und B).

Die Werte kommen über die Lesewege der Oberfläche; geprüft wird, dass der Export dieselben Zahlen liefert, an beiden
Umstellungstagen richtig zählt, in Teilen ohne Verlust und Doppel abholt, ``complete_until`` richtig setzt und die
Routen mit den festgelegten Codes antworten.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app import api_routes, card_elements, energy_routes, energy_series, export_api, export_api_routes, logging_setup
from app import read_access
from app.read_access import ReadAccess
from app.storage import hotbuffer, rollup
from app.storage import query as query_mod
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.ingestion import IngestEvent, IngestionService

TZ = ZoneInfo("Europe/Berlin")
UTC = ZoneInfo("UTC")
#: Laufender Monat November: September und Oktober stehen im Archiv (mit Rollup), der November im Hot Buffer.
NOW = datetime(2026, 11, 10, 12, 30, tzinfo=TZ)
ALL = ReadAccess(enabled=True, token_hash="x", scope="all", exclude_presence=False)


def _ts(*args: int, tz: ZoneInfo = TZ) -> float:
    return datetime(*args, tzinfo=tz).timestamp()


def _set(index: Index, entity_id: str, **fields) -> None:
    columns = ", ".join(f"{name} = ?" for name in fields)
    with index._conn:  # noqa: SLF001
        index._conn.execute(f"UPDATE entities SET {columns} WHERE entity_id = ?", (*fields.values(), entity_id))  # noqa: SLF001, S608


def _store(
    index: Index, data_dir: Path, entity_id: str, points: list[tuple[float, float]], *, domain: str = "sensor",
    state_class: str | None = "measurement", unit: str | None = "°C", now: datetime = NOW,
) -> None:
    """Wie im Betrieb: abgeschlossene Monate im Archiv samt Rollup, der laufende im Hot Buffer."""
    index.get_or_create_entity(entity_id, domain, state_class, unit)
    aggregation_type = index.get_entity(entity_id)["aggregation_type"]
    months: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for ts, value in points:
        local = datetime.fromtimestamp(ts, TZ)
        months.setdefault((local.year, local.month), []).append((ts, value))
    for (year, month), rows in sorted(months.items()):
        if (year, month) >= (now.year, now.month):
            for ts, value in rows:
                hotbuffer.append(data_dir, entity_id, ts, value, TZ)
            continue
        table = pa.table({"ts": [row[0] for row in rows], "value": [row[1] for row in rows]})
        archive = data_dir / "archive" / entity_id
        archive.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, archive / f"{year}-{month:02d}.parquet")
        rollup.append_completed_month(data_dir, entity_id, aggregation_type, table, year, month, TZ, index=index)
    for ts, value in points:
        index.record_write(entity_id, ts, value)
    _set(index, entity_id, last_seen_ts=min(points[-1][0], now.timestamp()))


def _every(start: datetime, stop: datetime, minutes: int, value) -> list[tuple[float, float]]:
    points, moment, step = [], start.timestamp(), 0
    while moment < stop.timestamp():
        points.append((moment, value(step)))
        moment, step = moment + minutes * 60, step + 1
    return points


def _counter_points(start: datetime, stop: datetime) -> list[tuple[float, float]]:
    """Zählerstand alle 20 Minuten; der Zuwachs schwankt und ist manchmal 0."""
    total, points = 1000.0, []
    for ts, step in _every(start, stop, 20, lambda step: step):
        points.append((ts, round(total, 6)))
        total += ((step * 7) % 11) * 0.05
    return points


@pytest.fixture
def store(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    query_mod._DAILY_YEAR_CACHE.clear()  # noqa: SLF001
    start = datetime(2026, 9, 1, tzinfo=TZ)
    _store(index, tmp_path, "sensor.netz", _counter_points(start, NOW), state_class="total_increasing", unit="kWh")
    _store(index, tmp_path, "sensor.temp", _every(start, NOW, 10, lambda step: 15 + (step % 37) / 4))
    _store(
        index, tmp_path, "switch.pumpe", _every(start, NOW, 45, lambda step: float(step % 3 == 0)),
        domain="switch", state_class=None, unit=None,
    )
    yield index, tmp_path
    index.close()
    query_mod._DAILY_YEAR_CACHE.clear()  # noqa: SLF001


def _query(store, entity_ids: str, start: float, end: float, *, now: datetime = NOW, access: ReadAccess = ALL, **params):
    index, data_dir = store
    request = export_api.parse_request(
        index, access, TZ, entity_ids=entity_ids, start=str(start), end=str(end),
        resolution=params.get("resolution"), agg=params.get("agg"), format_=params.get("format"),
        max_points=None if params.get("max_points") is None else str(params["max_points"]), tz_name=params.get("tz"),
    )
    return export_api.query_answer(data_dir, index, TZ, request, now)


def _by_ts(body: dict, entity_id: str, key: str = "value") -> dict:
    return {row["ts"]: row[key] for row in body["data"] if row["entity_id"] == entity_id}


# -- Gleiche Zahlen wie die Oberfläche -------------------------------------------------------------------------------


def test_the_counter_per_day_equals_the_energy_route_in_both_zones(store) -> None:
    index, data_dir = store
    for tz in (TZ, UTC):
        body = _query(store, "sensor.netz", _ts(2026, 9, 1, tz=tz), _ts(2026, 11, 11, tz=tz), resolution="1d", tz=tz.key)
        window = energy_series.parse_window("day", "2026-09-01", "2026-11-11", tz)
        energy = energy_routes.series_answer(data_dir, index, TZ, window, ["sensor.netz"], NOW)["entities"]["sensor.netz"]
        expected = {
            int(bound): pytest.approx(value, abs=1e-6)
            for bound, value in zip(window.bounds, energy["values"]) if value is not None
        }
        assert _by_ts(body, "sensor.netz") == expected
        assert {row["unit"] for row in body["data"]} == {"kWh"}
        assert {row["agg"] for row in body["data"]} == {"delta"}


@pytest.mark.parametrize(("day", "hours"), [((2026, 3, 29), 23), ((2026, 10, 25), 25)])
def test_a_day_with_daylight_saving_change_has_23_or_25_hours(store, day, hours) -> None:
    index, data_dir = store
    if day[1] == 3:
        _store(index, data_dir, "sensor.maerz", _counter_points(datetime(2026, 3, 28, tzinfo=TZ), datetime(2026, 3, 31, tzinfo=TZ)),
               state_class="total_increasing", unit="kWh")
        entity_id = "sensor.maerz"
    else:
        entity_id = "sensor.netz"
    start = _ts(*day)
    end = (datetime(*day, tzinfo=TZ) + timedelta(days=1)).timestamp()
    hourly = _query(store, entity_id, start, end, resolution="1h")
    daily = _query(store, entity_id, start, end, resolution="1d")
    assert len(hourly["data"]) == hours
    assert len(daily["data"]) == 1
    assert sum(row["value"] for row in hourly["data"]) == pytest.approx(daily["data"][0]["value"], abs=1e-6)
    times = [row["time"] for row in hourly["data"]]
    assert len(set(times)) == hours  # keine Stunde doppelt, dank Versatz in "time"


def test_measurement_hours_and_days_equal_the_charts_and_the_weather_dashboard(store) -> None:
    index, data_dir = store
    lo, hi = _ts(2026, 10, 20), _ts(2026, 11, 5)
    body = _query(store, "sensor.temp", lo, hi, resolution="1h", agg="mean")
    rows = query_mod.hourly_rows(
        data_dir, index, "sensor.temp", "standard", datetime.fromtimestamp(lo, TZ), datetime.fromtimestamp(hi, TZ), TZ, NOW,
    )
    assert _by_ts(body, "sensor.temp") == {
        int(row.bucket_start): pytest.approx(row.value, abs=1e-6) for row in rows if row.value is not None
    }
    assert _by_ts(body, "sensor.temp", "max") == {
        int(row.bucket_start): pytest.approx(row.max_value, abs=1e-6) for row in rows if row.value is not None
    }

    days = _query(store, "sensor.temp", lo, hi, resolution="1d", agg="min")
    points = query_mod.query_daily_series(
        data_dir, index, "sensor.temp", datetime.fromtimestamp(lo, TZ), datetime.fromtimestamp(hi, TZ), TZ, NOW,
    )
    assert _by_ts(days, "sensor.temp") == {int(point.day_start): pytest.approx(point.min_value) for point in points}
    assert _by_ts(days, "sensor.temp", "max") == {
        int(point.day_start): pytest.approx(point.max_value) for point in points
    }


def test_days_in_another_zone_use_the_same_rule_as_the_weather_dashboard(store) -> None:
    """Der eigene Weg für eine fremde Zone, in der App-Zone gerechnet, ergibt dieselben Tage wie query_daily_series."""
    index, data_dir = store
    lo, hi = _ts(2026, 10, 1), _ts(2026, 11, 10)
    ctx = export_api._Ctx(data_dir, index, TZ, TZ, NOW, query_mod.QueryReadCache())  # noqa: SLF001
    for entity_id in ("sensor.temp", "switch.pumpe"):
        entity = export_api._entity(index.get_entity(entity_id))  # noqa: SLF001
        agg = export_api.default_agg(entity.kind)
        own = export_api._days_from_hours(ctx, entity, lo, hi, agg)  # noqa: SLF001
        reference = export_api._days(ctx, entity, lo, hi, agg)  # noqa: SLF001
        assert [ts for ts, _ in own] == [ts for ts, _ in reference]
        assert [item["value"] for _, item in own] == pytest.approx([item["value"] for _, item in reference], abs=1e-6)


def test_switches_are_1_or_0_raw_and_seconds_per_hour(store) -> None:
    raw = _query(store, "switch.pumpe", _ts(2026, 11, 1), _ts(2026, 11, 2), resolution="raw")
    assert {row["value"] for row in raw["data"]} == {0, 1}
    assert all(isinstance(row["value"], int) for row in raw["data"])
    assert {row["unit"] for row in raw["data"]} == {None}
    assert "agg" not in raw["data"][0]
    hours = _query(store, "switch.pumpe", _ts(2026, 11, 1), _ts(2026, 11, 2), resolution="1h")
    assert len(hours["data"]) == 24
    assert {row["unit"] for row in hours["data"]} == {"s"}
    assert {row["agg"] for row in hours["data"]} == {"on_time"}
    assert all(0 <= row["value"] <= 3600 for row in hours["data"])
    assert sum(row["value"] for row in hours["data"]) > 0


def test_state_entities_come_raw_as_text_and_refuse_other_resolutions(store) -> None:
    index, data_dir = store
    service = IngestionService(data_dir, index, TZ)
    for position, (hour, state) in enumerate([(1, "heat"), (3, "off"), (5, "heat")]):
        service.ingest(IngestEvent(f"climate-{position}", "climate.wohnzimmer", "climate", _ts(2026, 11, 2, hour), None, state=state))
    body = _query(store, "climate.wohnzimmer", _ts(2026, 11, 2), _ts(2026, 11, 3))
    assert body["resolution"] == "raw"
    assert [row["value"] for row in body["data"]] == ["heat", "off", "heat"]
    assert body["data"][0]["unit"] is None
    with pytest.raises(export_api.ExportError) as err:
        _query(store, "climate.wohnzimmer,sensor.temp", _ts(2026, 11, 2), _ts(2026, 11, 3), resolution="1h")
    assert err.value.code == "resolution_not_supported"
    entities = {item["entity_id"]: item for item in export_api.entities_answer(index, ALL, TZ)["entities"]}
    assert entities["climate.wohnzimmer"]["kind"] == "state"
    assert entities["climate.wohnzimmer"]["aggs"] == []


def test_months_equal_the_energy_dashboard_and_add_up_from_days(store) -> None:
    """``1M``: Zähler wie das Energiedashboard je Monat (auch in UTC); Schalter und Messwerte passen zu ihren Tagen
    (Einschaltdauer als Summe, Min/Max als Extremwerte). Der Oktober hat die Umstellung auf Winterzeit."""
    index, data_dir = store
    for tz in (TZ, UTC):
        lo, hi = _ts(2026, 9, 1, tz=tz), _ts(2026, 12, 1, tz=tz)
        months = _query(store, "sensor.netz,switch.pumpe,sensor.temp", lo, hi, resolution="1M", tz=tz.key)
        assert months["resolution"] == "1M"
        starts = [int(_ts(2026, month, 1, tz=tz)) for month in (9, 10, 11)]
        assert sorted(_by_ts(months, "sensor.netz")) == starts
        window = energy_series.parse_window("month", "2026-09", "2026-12", tz)
        energy = energy_routes.series_answer(data_dir, index, TZ, window, ["sensor.netz"], NOW)["entities"]["sensor.netz"]
        assert _by_ts(months, "sensor.netz") == {
            int(bound): pytest.approx(value, abs=1e-6) for bound, value in zip(window.bounds, energy["values"])
        }
        days = _query(store, "switch.pumpe,sensor.temp", lo, hi, resolution="1d", tz=tz.key, max_points=20000)
        for start, stop in zip(starts, [*starts[1:], int(hi)]):
            def inside(entity_id: str, key: str = "value", start=start, stop=stop, days=days) -> list[float]:
                return [value for ts, value in _by_ts(days, entity_id, key).items() if start <= ts < stop]
            assert _by_ts(months, "switch.pumpe")[start] == pytest.approx(sum(inside("switch.pumpe")), abs=1e-3)
            assert _by_ts(months, "sensor.temp", "min")[start] == pytest.approx(min(inside("sensor.temp", "min")))
            assert _by_ts(months, "sensor.temp", "max")[start] == pytest.approx(max(inside("sensor.temp", "max")))
        assert {row["unit"] for row in months["data"] if row["entity_id"] == "switch.pumpe"} == {"s"}


def test_a_switch_that_is_on_now_counts_only_up_to_now(store) -> None:
    """Live gefunden: Bis zum Ende des laufenden Abschnitts gelesen, zählte ein eingeschalteter Schalter die Zukunft
    mit (Stunde 3600 s nach 52 Minuten). Gelesen wird wie in den Charts höchstens bis jetzt, in jeder Zone."""
    index, data_dir = store
    _store(index, data_dir, "switch.an", [(_ts(2026, 11, 9, 10), 1.0)], domain="switch", state_class=None, unit=None)
    lo, hi = _ts(2026, 11, 1), _ts(2026, 12, 1)
    expected = {"1min": 60, "15min": 15 * 60, "1h": 30 * 60, "1d": 12.5 * 3600, "1M": 26.5 * 3600}
    for tz in (TZ, UTC):
        for resolution, seconds in expected.items():
            window = (_ts(2026, 11, 10), hi) if resolution in ("1min", "15min") else (lo, hi)
            body = _query(store, "switch.an", *window, resolution=resolution, tz=tz.key, max_points=20000)
            last = body["data"][-1]
            if resolution == "1d" and tz is UTC:
                seconds = 11.5 * 3600  # Der UTC-Tag beginnt um 01:00 Ortszeit.
            assert last["value"] == pytest.approx(seconds), (tz.key, resolution)


@pytest.mark.parametrize(("resolution", "range_key"), [("1min", "hour"), ("5min", "day")])
def test_minutes_equal_the_charts_in_the_hour_and_day_view(store, resolution: str, range_key: str) -> None:
    """Messwerte und Schalter in Minuten kommen über den Weg der Charts (Ansicht Stunde: 1 min, Tag: 5 min), im
    archivierten Oktober wie im laufenden November."""
    index, data_dir = store
    for lo, hi in ((_ts(2026, 10, 20, 9), _ts(2026, 10, 20, 15)), (_ts(2026, 11, 9, 22), _ts(2026, 11, 10, 3))):
        body = _query(store, "sensor.temp,switch.pumpe", lo, hi, resolution=resolution, max_points=20000)
        assert body["next_start"] is None
        for entity_id, aggregation_type in (("sensor.temp", "standard"), ("switch.pumpe", "switch")):
            rows = query_mod._query_live_fine(  # noqa: SLF001
                data_dir, index, entity_id, aggregation_type, range_key, "line", datetime.fromtimestamp(lo, TZ),
                datetime.fromtimestamp(hi, TZ), TZ, NOW,
            )
            expected = {
                int(row.bucket_start): pytest.approx(row.on_seconds if aggregation_type == "switch" else row.value, abs=1e-6)
                for row in rows if (row.on_seconds if aggregation_type == "switch" else row.value) is not None
            }
            if aggregation_type == "switch":
                # Ganz ausgeschaltete Abschnitte fehlen in den Charts, im Export sind sie 0 (wie bei 1h und 1d).
                step = {"1min": 60, "5min": 300}[resolution]
                expected = {**dict.fromkeys(range(int(lo), int(hi), step), 0.0), **expected}
            assert _by_ts(body, entity_id) == expected, (entity_id, lo)


def test_minutes_add_up_to_hours_also_on_the_autumn_change(store) -> None:
    """Zähler und Schalter: die Minutenwerte summieren sich zur Stunde; Messwerte: Min/Max der Viertelstunden liegen in
    denen der Stunde. Am 25. Oktober hat der Tag 100 Viertelstunden."""
    lo, hi = _ts(2026, 10, 25), _ts(2026, 10, 26)
    hours = _query(store, "sensor.netz,switch.pumpe,sensor.temp", lo, hi, resolution="1h", max_points=20000)
    for resolution in ("1min", "5min", "15min"):
        body = _query(store, "sensor.netz,switch.pumpe,sensor.temp", lo, hi, resolution=resolution, max_points=20000)
        assert body["next_start"] is None
        for entity_id in ("sensor.netz", "switch.pumpe"):
            summed: dict[int, float] = {}
            for ts, value in _by_ts(body, entity_id).items():
                summed[ts // 3600 * 3600] = summed.get(ts // 3600 * 3600, 0.0) + value
            assert summed == pytest.approx(_by_ts(hours, entity_id), abs=1e-3), (entity_id, resolution)
        for ts, high in _by_ts(body, "sensor.temp", "max").items():
            assert high <= _by_ts(hours, "sensor.temp", "max")[ts // 3600 * 3600] + 1e-9
    quarters = _query(store, "sensor.netz", lo, hi, resolution="15min")
    assert len(quarters["data"]) == 100
    assert len({row["time"] for row in quarters["data"]}) == 100


def test_minutes_come_in_parts_across_days(store) -> None:
    ids, lo, hi = "sensor.netz,sensor.temp,switch.pumpe", _ts(2026, 10, 30, 20), _ts(2026, 11, 2, 4)
    whole = _query(store, ids, lo, hi, resolution="5min", max_points=20000)
    assert whole["next_start"] is None
    rows, pages = _all_pages(store, ids, lo, hi, resolution="5min", max_points=997)
    assert pages > 2
    assert rows == whole["data"]
    wide = _query(store, ids, lo, hi, resolution="5min", format="wide", max_points=20000)
    assert len(wide["data"]) == len({row["ts"] for row in whole["data"]})


def test_months_of_measurements_and_switches_equal_the_year_charts(store) -> None:
    """In der App-Zone kommen Monate über denselben Weg wie die Linien der Jahresansicht."""
    index, data_dir = store
    lo, hi = _ts(2026, 9, 1), _ts(2026, 12, 1)
    body = _query(store, "sensor.temp,switch.pumpe", lo, hi, resolution="1M")
    for entity_id, aggregation_type in (("sensor.temp", "standard"), ("switch.pumpe", "switch")):
        rows = query_mod.monthly_rows(
            data_dir, index, entity_id, aggregation_type, datetime.fromtimestamp(lo, TZ),
            datetime.fromtimestamp(hi, TZ), TZ, NOW,
        )
        expected = {
            int(row.bucket_start): pytest.approx(row.on_seconds if aggregation_type == "switch" else row.value, abs=1e-6)
            for row in rows
        }
        assert _by_ts(body, entity_id) == expected
    aligned = _query(store, "sensor.netz", _ts(2026, 10, 15), _ts(2026, 11, 2), resolution="1M")
    assert (aligned["start"], aligned["end"]) == (int(_ts(2026, 10, 1)), int(_ts(2026, 12, 1)))


def test_wide_is_long_with_one_column_per_entity(store) -> None:
    index, data_dir = store
    # Ein Messwert, der erst am 9. November beginnt: davor hat er keine Stunden, in wide steht dort null.
    _store(index, data_dir, "sensor.neu", _every(datetime(2026, 11, 9, 12, tzinfo=TZ), NOW, 10, lambda step: 5.0))
    ids, lo, hi = "sensor.netz,sensor.neu,switch.pumpe", _ts(2026, 11, 8), _ts(2026, 11, 11)
    long = _query(store, ids, lo, hi, resolution="1h")
    wide = _query(store, ids, lo, hi, resolution="1h", format="wide")
    assert {key: wide[key] for key in wide if key not in ("columns", "data")} == {
        key: long[key] for key in long if key != "data"
    }
    assert [column["key"] for column in wide["columns"]] == [
        "sensor.netz", "sensor.neu", "sensor.neu.min", "sensor.neu.max", "switch.pumpe",
    ]
    assert wide["columns"][3] == {
        "key": "sensor.neu.max", "entity_id": "sensor.neu", "name": "sensor.neu", "unit": "°C", "agg": "max",
    }
    assert wide["columns"][4]["unit"] == "s"
    back = []
    for row in wide["data"]:
        assert set(row) == {"time", "ts", *(column["key"] for column in wide["columns"])}
        for entity_id in ("sensor.netz", "sensor.neu", "switch.pumpe"):
            if row[entity_id] is not None:
                back.append((row["ts"], entity_id, row[entity_id]))
    assert back == [(row["ts"], row["entity_id"], row["value"]) for row in long["data"]]
    neu = {row["ts"]: row for row in long["data"] if row["entity_id"] == "sensor.neu"}
    assert all(row["sensor.neu.min"] == neu[row["ts"]]["min"] for row in wide["data"] if row["ts"] in neu)
    before = [row for row in wide["data"] if row["ts"] < _ts(2026, 11, 9, 12)]
    assert before and all(row["sensor.neu"] is None and row["sensor.neu.max"] is None for row in before)
    assert all(row["sensor.netz"] is not None for row in before)


def test_wide_needs_a_fixed_resolution_and_pages_like_long(store) -> None:
    with pytest.raises(export_api.ExportError) as err:
        _query(store, "sensor.temp", _ts(2026, 11, 1), _ts(2026, 11, 2), resolution="raw", format="wide")
    assert err.value.code == "resolution_not_supported"
    ids, lo, hi = "sensor.netz,sensor.temp", _ts(2026, 9, 1), _ts(2026, 11, 11)
    whole = _query(store, ids, lo, hi, resolution="1d", format="wide", max_points=20000)
    rows, pages = _all_pages(store, ids, lo, hi, resolution="1d", format="wide", max_points=31)
    assert pages > 2
    assert rows == whole["data"]


# -- Abholen in Teilen -------------------------------------------------------------------------------------------------


def _all_pages(store, entity_ids: str, start: float, end: float, **params) -> tuple[list[dict], int]:
    rows, pages, cursor = [], 0, start
    while cursor is not None:
        body = _query(store, entity_ids, cursor, end, **params)
        rows += body["data"]
        cursor, pages = body["next_start"], pages + 1
        assert pages < 200
    return rows, pages


@pytest.mark.parametrize("resolution", ["raw", "1h", "1d", "1M"])
def test_pages_lose_and_repeat_nothing_across_months(store, resolution: str) -> None:
    ids, lo, hi = "sensor.netz,sensor.temp,switch.pumpe", _ts(2026, 9, 1), _ts(2026, 11, 11)
    whole = _query(store, ids, lo, hi, resolution=resolution, max_points=20000)
    assert whole["next_start"] is None or resolution == "raw"
    small = {"raw": 997, "1h": 301, "1d": 31, "1M": 4}[resolution]
    rows, pages = _all_pages(store, ids, lo, hi, resolution=resolution, max_points=small)
    assert pages > 2
    if whole["next_start"] is None:
        assert rows == whole["data"]
    keys = [(row["ts"], row["entity_id"]) for row in rows] if resolution != "raw" else None
    if keys is not None:
        assert len(keys) == len(set(keys))
    assert rows == sorted(rows, key=lambda row: row["ts"])


def test_rows_with_the_same_time_are_never_split(store) -> None:
    index, data_dir = store
    points = [(_ts(2026, 11, 3, hour), float(hour)) for hour in range(10)]
    _store(index, data_dir, "sensor.a", points)
    _store(index, data_dir, "sensor.b", points)
    first = _query(store, "sensor.a,sensor.b", _ts(2026, 11, 3), _ts(2026, 11, 4), resolution="raw", max_points=3)
    assert [(row["ts"], row["entity_id"]) for row in first["data"]] == [
        (int(points[0][0]), "sensor.a"), (int(points[0][0]), "sensor.b"),
    ]
    assert first["next_start"] == int(points[1][0])
    rows, _pages = _all_pages(store, "sensor.a,sensor.b", _ts(2026, 11, 3), _ts(2026, 11, 4), resolution="raw", max_points=3)
    assert len(rows) == 20


def test_auto_picks_the_finest_resolution_and_milliseconds_are_recognised(store) -> None:
    day = _query(store, "sensor.temp", _ts(2026, 11, 1), _ts(2026, 11, 2))
    assert day["resolution"] == "1min"  # 1440 Abschnitte
    week = _query(store, "sensor.temp", _ts(2026, 11, 1) * 1000, _ts(2026, 11, 8) * 1000)
    assert week["resolution"] == "5min"  # 2016; 1 min wären 10 080
    assert week["start"] == int(_ts(2026, 11, 1))
    month = _query(store, "sensor.temp,sensor.netz", _ts(2026, 10, 1), _ts(2026, 11, 1))
    assert month["resolution"] == "1h"  # 2 x 745; 15 min wären 2 x 2980
    year = _query(store, "sensor.temp", _ts(2026, 1, 1), _ts(2027, 1, 1), max_points=5000)
    assert year["resolution"] == "1d"
    assert export_api.parse_time("1796079600000", "start") == 1796079600
    assert export_api.parse_time("1796079600", "start") == 1796079600
    # "time" und "ts" nennen dieselbe Millisekunde (isoformat schneidet ab, ts rundet).
    assert export_api.iso(1797579775.0629, TZ) == "2026-12-18T08:42:55.063+01:00"
    assert export_api._ts_out(1797579775.0629) == 1797579775.063  # noqa: SLF001


def test_buckets_are_aligned_and_complete_until_ignores_ended_entities(store) -> None:
    index, data_dir = store
    body = _query(store, "sensor.netz", _ts(2026, 11, 9, 10) + 600, _ts(2026, 11, 9, 12) + 60, resolution="1h")
    assert [row["ts"] for row in body["data"]] == [int(_ts(2026, 11, 9, h)) for h in (10, 11, 12)]

    _store(
        index, data_dir, "sensor.alt", _counter_points(datetime(2026, 9, 1, tzinfo=TZ), datetime(2026, 9, 5, tzinfo=TZ)),
        state_class="total_increasing", unit="kWh",
    )
    both = _query(store, "sensor.netz,sensor.alt", _ts(2026, 11, 1), _ts(2026, 11, 2), resolution="1d")
    # Der letzte Zählerstand von sensor.netz (alle 20 Minuten bis vor NOW); sensor.alt ist beendet und zählt nicht.
    assert both["complete_until"] == int(_ts(2026, 11, 10, 12, 20))
    assert {row["entity_id"] for row in both["data"]} == {"sensor.netz"}  # nach dem Ende eines Zählers: nichts


def test_quiet_switches_and_counters_do_not_hold_complete_until_back(store) -> None:
    """Schalter, Zustände und Zähler meldet Home Assistant nur bei einer Änderung: Für sie gilt der letzte Empfang
    überhaupt. Ein Messwert hält ``complete_until`` dagegen mit seinem eigenen letzten Empfang zurück."""
    index, _data_dir = store
    received = _ts(2026, 11, 10, 12, 20)
    _set(index, "switch.pumpe", last_ts=_ts(2026, 11, 9, 14), last_seen_ts=_ts(2026, 11, 9, 14))
    _set(index, "sensor.netz", last_ts=_ts(2026, 11, 8, 9), last_seen_ts=_ts(2026, 11, 8, 9))
    _set(index, "sensor.temp", last_seen_ts=received)
    assert index.get_last_received_ts() == received
    lo, hi = _ts(2026, 11, 7), _ts(2026, 11, 8)
    assert _query(store, "switch.pumpe,sensor.netz", lo, hi, resolution="1d")["complete_until"] == int(received)
    # Ein Messwert, der seit einer Stunde nichts geliefert hat, bremst; die Verbindung allein reicht für ihn nicht.
    _set(index, "sensor.temp", last_ts=_ts(2026, 11, 10, 11), last_seen_ts=_ts(2026, 11, 10, 11))
    _set(index, "switch.pumpe", last_seen_ts=received)  # Die Verbindung steht weiter.
    both = _query(store, "switch.pumpe,sensor.temp", lo, hi, resolution="1d")
    assert both["complete_until"] == int(_ts(2026, 11, 10, 11))


def test_parameter_errors_have_stable_codes(store) -> None:
    cases = [
        ({"entity_ids": ""}, "bad_parameter"),
        ({"entity_ids": ",".join(f"sensor.x{i}" for i in range(17))}, "too_many_entities"),
        ({"start": "abc"}, "bad_parameter"),
        ({"start": "200", "end": "100"}, "bad_parameter"),
        ({"resolution": "2h"}, "bad_parameter"),
        ({"format": "wide", "resolution": "raw"}, "resolution_not_supported"),
        ({"format": "csv"}, "bad_parameter"),
        ({"agg": "delta", "resolution": "1h"}, "agg_not_supported"),
        ({"agg": "median"}, "bad_parameter"),
        ({"max_points": "0"}, "bad_parameter"),
        ({"max_points": "20001"}, "bad_parameter"),
        ({"tz": "Mars/Base"}, "bad_parameter"),
        ({"entity_ids": "sensor.gibtsnicht"}, "unknown_entity"),
    ]
    index, _data_dir = store
    for change, code in cases:
        params = {"entity_ids": "sensor.temp", "start": "1796079600", "end": "1796166000", **change}
        with pytest.raises(export_api.ExportError) as err:
            export_api.parse_request(
                index, ALL, TZ, entity_ids=params["entity_ids"], start=params["start"], end=params["end"],
                resolution=params.get("resolution"), agg=params.get("agg"), format_=params.get("format"),
                max_points=params.get("max_points"), tz_name=params.get("tz"),
            )
        assert err.value.code == code, change


# -- Routen ------------------------------------------------------------------------------------------------------------


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, demo: bool = False):
    index = Index(tmp_path / "index.sqlite")
    monkeypatch.setattr(
        card_elements, "CONTEXT", card_elements.Context(energie=SimpleNamespace(deps=SimpleNamespace(data_dir=tmp_path))),
    )
    now = datetime.now(TZ).replace(minute=0, second=0, microsecond=0)
    _store(
        index, tmp_path, "sensor.netz", _counter_points(now - timedelta(hours=6), now),
        state_class="total_increasing", unit="kWh", now=now,
    )
    _store(index, tmp_path, "sensor.geheim", [(now.timestamp() - 3600, 1.0)], now=now)
    coordinator = StorageCoordinator()
    deps = api_routes.ApiDependencies(
        data_dir=tmp_path, index=index, tz=TZ, coordinator=coordinator,
        ingestion=IngestionService(tmp_path, index, TZ, coordinator),
        api_token=lambda: "integration-token", app_version="0.0.0-test",
        collect_notices=lambda: [], latest_backup=lambda: None, demo_mode_active=demo,
    )
    state = api_routes.ApiState()
    app = FastAPI()
    app.include_router(api_routes.create_api_router(deps, state))
    for key in ("api_auth_failure", "api_read_denied", "api_read"):
        logging_setup._RATE_LIMIT_STATE.pop(key, None)  # noqa: SLF001
    return app, index, state, now


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    app, index, state, now = _client(tmp_path, monkeypatch)
    token = read_access.generate(index)
    read_access.save(index, enabled=True, scope="include", entities=["sensor.netz"], exclude_presence=True)
    with TestClient(app) as client:
        yield client, index, state, {"Authorization": f"Bearer {token}"}, now
    index.close()


def _params(now: datetime, **extra) -> dict:
    return {"entity_ids": "sensor.netz", "start": int(now.timestamp() - 6 * 3600), "end": int(now.timestamp()), **extra}


def test_the_read_token_gets_entities_and_values_with_the_version_header(api) -> None:
    client, _index, state, headers, now = api
    entities = client.get("/api/v1/export/entities", headers=headers)
    assert entities.status_code == 200
    assert entities.headers["X-Zeitarchiv-Api-Version"] == "1"
    assert [item["entity_id"] for item in entities.json()["entities"]] == ["sensor.netz"]
    response = client.get("/api/v1/export/query", params=_params(now, resolution="1h"), headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["X-Zeitarchiv-Api-Version"] == "1"
    body = response.json()
    assert len(body["data"]) == 6
    assert body["next_start"] is None
    assert state.connection_stats["auth_failures"] == 0


@pytest.mark.parametrize(
    ("headers", "status", "code"),
    [
        ({"Authorization": "Bearer integration-token"}, 403, "integration_token"),
        ({"Authorization": "Bearer falsch"}, 401, "unauthorized"),
        ({}, 401, "unauthorized"),
    ],
)
def test_other_tokens_are_refused_with_a_code(api, headers, status, code) -> None:
    client, _index, state, _headers, now = api
    for path in ("/api/v1/export/entities", "/api/v1/export/query"):
        response = client.get(path, params=_params(now), headers=headers)
        assert response.status_code == status
        assert response.json()["detail"]["code"] == code
        assert response.headers["X-Zeitarchiv-Api-Version"] == "1"
    if code == "integration_token":
        assert state.connection_stats["auth_failures"] == 0


def test_switched_off_read_access_is_401(api) -> None:
    client, index, _state, headers, now = api
    read_access.save(index, enabled=False, scope="include", entities=["sensor.netz"], exclude_presence=True)
    response = client.get("/api/v1/export/query", params=_params(now), headers=headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "unauthorized"


def test_unknown_and_not_shared_entities_answer_the_same_404(api) -> None:
    client, _index, _state, headers, now = api
    answers = [
        client.get("/api/v1/export/query", params=_params(now, entity_ids=entity_id), headers=headers)
        for entity_id in ("sensor.geheim", "sensor.gibtsnicht")
    ]
    assert [answer.status_code for answer in answers] == [404, 404]
    assert {answer.json()["detail"]["code"] for answer in answers} == {"unknown_entity"}


def test_parameters_are_checked_only_after_the_token(api) -> None:
    client, _index, _state, headers, now = api
    assert client.get("/api/v1/export/query", params={"start": "x"}).status_code == 401
    response = client.get("/api/v1/export/query", params={"start": "x"}, headers=headers)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "bad_parameter"


def test_demo_mode_answers_503_before_the_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, index, _state, now = _client(tmp_path, monkeypatch, demo=True)
    with TestClient(app) as client:
        for headers in ({}, {"Authorization": "Bearer falsch"}):
            response = client.get("/api/v1/export/query", params=_params(now), headers=headers)
            assert response.status_code == 503
            assert response.json()["detail"]["code"] == "demo_mode"
    index.close()


def test_openapi_describes_only_health_and_the_export_without_a_token(api) -> None:
    client, index, _state, _headers, _now = api
    answer = client.get("/api/v1/export/openapi.json")
    assert answer.status_code == 200
    assert answer.headers["X-Zeitarchiv-Api-Version"] == "1"
    spec = answer.json()
    assert list(spec["paths"]) == ["/api/health", "/api/v1/export/entities", "/api/v1/export/query", "/api/v1/export/readings", "/api/v1/export/report"]
    assert spec["security"] == [{"readToken": []}]
    assert spec["components"]["securitySchemes"]["readToken"]["scheme"] == "bearer"
    assert "schemas" not in spec["components"]  # keine FastAPI-Validierungsfehler
    for item in spec["paths"].values():
        operation = item["get"]
        assert "422" not in operation["responses"]
        # Authorization übernimmt das Bearer-Schema; die Kopfzeile der Integration gehört nicht in die Beschreibung.
        assert all(param["in"] == "query" for param in operation.get("parameters", []))
    query = spec["paths"]["/api/v1/export/query"]["get"]
    params = {param["name"]: param for param in query["parameters"]}
    assert set(params) == {"entity_ids", "start", "end", "resolution", "agg", "format", "max_points", "tz"}
    assert params["resolution"]["schema"]["enum"] == list(export_api.RESOLUTIONS)
    # Swagger UI: Gruppe „Export“ statt „default“, Felder mit Beispielwerten vorbelegt.
    assert spec["tags"][0]["name"] == "Export"
    assert all(item["get"]["tags"] == ["Export"] for item in spec["paths"].values())
    assert params["entity_ids"]["example"] == "sensor.power" and params["tz"]["example"] == "Europe/Berlin"
    assert {name for name, param in params.items() if param["required"]} == {"entity_ids", "start", "end"}
    assert {"400", "401", "403", "404", "429", "503"} <= set(query["responses"])
    # Interne deutsche Docstrings bleiben draußen.
    assert "Demo-Modus" not in answer.text and "Integration" not in spec["paths"]["/api/health"]["get"]["description"]

    read_access.save(index, enabled=False, scope="include", entities=["sensor.netz"], exclude_presence=True)
    off = client.get("/api/v1/export/openapi.json")
    assert off.status_code == 404
    assert off.json()["detail"]["code"] == "not_found"


def test_openapi_answers_503_in_demo_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, index, _state, _now = _client(tmp_path, monkeypatch, demo=True)
    read_access.save(index, enabled=True, scope="all", entities=[], exclude_presence=True)
    with TestClient(app) as client:
        assert client.get("/api/v1/export/openapi.json").json()["detail"]["code"] == "demo_mode"
    index.close()


def test_the_app_has_its_own_api_page_instead_of_the_fastapi_docs(client) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404, path
    page = client.get("/settings/api-docs")
    assert page.status_code == 200
    assert "vendor/swagger-ui/swagger-ui-bundle.js" in page.text and "js/api-docs.js" in page.text
    assert 'data-spec="/api/v1/export/openapi.json"' in page.text
    assert "cdn" not in page.text.lower()


def test_too_many_queries_at_once_get_429_with_retry_after(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(export_api_routes, "MAX_RUNNING", 1)
    monkeypatch.setattr(export_api_routes, "WAIT_SECONDS", 0.01)
    app, index, _state, now = _client(tmp_path, monkeypatch)
    token = read_access.generate(index)
    read_access.save(index, enabled=True, scope="all", entities=[], exclude_presence=True)
    original = export_api.query_answer
    inside = []

    def nested(*args, **kwargs):
        # Während die erste Abfrage läuft, kommt eine zweite: kein Platz mehr.
        if not inside:
            inside.append(client.get("/api/v1/export/query", params=_params(now), headers=headers))
        return original(*args, **kwargs)

    monkeypatch.setattr(export_api, "query_answer", nested)
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        assert client.get("/api/v1/export/query", params=_params(now), headers=headers).status_code == 200
    assert inside[0].status_code == 429
    assert inside[0].json()["detail"]["code"] == "busy"
    assert inside[0].headers["Retry-After"] == "5"
    index.close()


# -- Vertrag -------------------------------------------------------------------------------------------------------


def test_contract_v1(tmp_path: Path) -> None:
    """Feste Beispielantwort: ``v1`` darf sich nicht unbemerkt ändern (neue Felder nur mit Absicht)."""
    index = Index(tmp_path / "index.sqlite")
    _store(
        index, tmp_path, "sensor.strom",
        [(_ts(2026, 11, 1, 0), 100.0), (_ts(2026, 11, 1, 12), 101.5), (_ts(2026, 11, 2, 6), 104.0)],
        state_class="total_increasing", unit="kWh",
    )
    _set(index, "sensor.strom", friendly_name="Strom", last_seen_ts=_ts(2026, 11, 10, 12))
    _store(index, tmp_path, "sensor.temp", [(_ts(2026, 11, 2, 6), 20.0), (_ts(2026, 11, 2, 6, 30), 22.0)])
    _set(index, "sensor.temp", last_seen_ts=_ts(2026, 11, 10, 12))

    assert export_api.entities_answer(index, ALL, TZ) == {
        "api_version": "1", "time_zone": "Europe/Berlin",
        "entities": [
            {"entity_id": "sensor.strom", "name": "Strom", "kind": "counter", "unit": "kWh", "default_agg": "delta",
             "aggs": ["delta"], "first_ts": 1793487600, "first": "2026-11-01T00:00:00+01:00",
             "last_ts": 1793595600, "last": "2026-11-02T06:00:00+01:00"},
            {"entity_id": "sensor.temp", "name": "sensor.temp", "kind": "measurement", "unit": "°C",
             "default_agg": "mean", "aggs": ["mean", "min", "max"], "first_ts": 1793595600,
             "first": "2026-11-02T06:00:00+01:00", "last_ts": 1793597400, "last": "2026-11-02T06:30:00+01:00"},
        ],
    }
    request = export_api.parse_request(
        index, ALL, TZ, entity_ids="sensor.strom", start="1793487600", end="1793660400", resolution="1d", agg=None,
        format_=None, max_points=None, tz_name=None,
    )
    assert export_api.query_answer(tmp_path, index, TZ, request, NOW) == {
        "api_version": "1", "resolution": "1d", "time_zone": "Europe/Berlin", "start": 1793487600, "end": 1793660400,
        "complete_until": 1794308400, "next_start": None,
        "data": [
            {"time": "2026-11-01T00:00:00+01:00", "ts": 1793487600, "entity_id": "sensor.strom", "name": "Strom",
             "unit": "kWh", "agg": "delta", "value": 1.5},
            {"time": "2026-11-02T00:00:00+01:00", "ts": 1793574000, "entity_id": "sensor.strom", "name": "Strom",
             "unit": "kWh", "agg": "delta", "value": 2.5},
        ],
    }
    request = export_api.parse_request(
        index, ALL, TZ, entity_ids="sensor.temp", start="1793595600", end="1793599200", resolution="raw", agg=None,
        format_=None, max_points=None, tz_name=None,
    )
    assert export_api.query_answer(tmp_path, index, TZ, request, NOW)["data"] == [
        {"time": "2026-11-02T06:00:00+01:00", "ts": 1793595600, "entity_id": "sensor.temp", "name": "sensor.temp",
         "unit": "°C", "value": 20.0},
        {"time": "2026-11-02T06:30:00+01:00", "ts": 1793597400, "entity_id": "sensor.temp", "name": "sensor.temp",
         "unit": "°C", "value": 22.0},
    ]
    columns = [
        {"key": "sensor.strom", "entity_id": "sensor.strom", "name": "Strom", "unit": "kWh", "agg": "delta"},
        {"key": "sensor.temp", "entity_id": "sensor.temp", "name": "sensor.temp", "unit": "°C", "agg": "mean"},
        {"key": "sensor.temp.min", "entity_id": "sensor.temp", "name": "sensor.temp", "unit": "°C", "agg": "min"},
        {"key": "sensor.temp.max", "entity_id": "sensor.temp", "name": "sensor.temp", "unit": "°C", "agg": "max"},
    ]
    request = export_api.parse_request(
        index, ALL, TZ, entity_ids="sensor.strom,sensor.temp", start="1793487600", end="1793660400", resolution="1d",
        agg=None, format_="wide", max_points=None, tz_name=None,
    )
    assert export_api.query_answer(tmp_path, index, TZ, request, NOW) == {
        "api_version": "1", "resolution": "1d", "time_zone": "Europe/Berlin", "start": 1793487600, "end": 1793660400,
        "complete_until": 1794308400, "next_start": None, "columns": columns,
        "data": [
            {"time": "2026-11-01T00:00:00+01:00", "ts": 1793487600, "sensor.strom": 1.5, "sensor.temp": None,
             "sensor.temp.min": None, "sensor.temp.max": None},
            {"time": "2026-11-02T00:00:00+01:00", "ts": 1793574000, "sensor.strom": 2.5, "sensor.temp": 21.923077,
             "sensor.temp.min": 20.0, "sensor.temp.max": 22.0},
        ],
    }
    request = export_api.parse_request(
        index, ALL, TZ, entity_ids="sensor.strom,sensor.temp", start="1793487600", end="1793660400", resolution="1M",
        agg=None, format_="wide", max_points=None, tz_name=None,
    )
    assert export_api.query_answer(tmp_path, index, TZ, request, NOW) == {
        "api_version": "1", "resolution": "1M", "time_zone": "Europe/Berlin", "start": 1793487600, "end": 1796079600,
        "complete_until": 1794308400, "next_start": None, "columns": columns,
        "data": [
            {"time": "2026-11-01T00:00:00+01:00", "ts": 1793487600, "sensor.strom": 4.0, "sensor.temp": 21.92,
             "sensor.temp.min": 20.0, "sensor.temp.max": 22.0},
        ],
    }
    index.close()


@pytest.mark.parametrize("resolution", ["auto", "raw", "1min", "5min", "15min", "1h", "1d", "1M"])
def test_an_implausible_last_ts_does_not_crash_the_export(api, resolution: str) -> None:
    """Ein unsinniger Zeitstempel in einer Entität (Issue HA-Apps#72) ergibt keine 500, weder in der Liste noch im Abruf."""
    client, index, _state, headers, now = api
    _set(index, "sensor.netz", last_ts=1.796e16)
    listed = client.get("/api/v1/export/entities", headers=headers)
    assert listed.status_code == 200
    entry = listed.json()["entities"][0]
    assert entry["last_ts"] == 17960000000000000 and entry["last"] is None
    response = client.get("/api/v1/export/query", params=_params(now, resolution=resolution), headers=headers)
    assert response.status_code == 200
