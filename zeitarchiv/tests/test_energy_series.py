"""Energie einzelner Zähler je Stunde, Tag, Monat, Jahr für andere Integrationen (GET /api/energy)."""

from __future__ import annotations

import bisect
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import FastAPI, HTTPException
from starlette.testclient import TestClient

from app import card_elements, energy_routes, energy_series
from app.api_routes import API_CAPABILITIES
from app.storage import hotbuffer, rollup
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
KOLKATA = ZoneInfo("Asia/Kolkata")
AUTH = {"Authorization": "Bearer geheim"}
#: Laufender Monat November: Januar bis Oktober stehen im Archiv, der November im Hot Buffer.
NOW = datetime(2026, 11, 10, 12, 30, tzinfo=TZ)


def _ts(*args: int, tz: ZoneInfo = TZ) -> float:
    return datetime(*args, tzinfo=tz).timestamp()


def _hourly(start: datetime, stop: datetime, value: float = 1000.0) -> list[tuple[float, float]]:
    """Zählerstände zu jeder vollen UTC-Stunde in [start, stop]; der Zuwachs schwankt und ist manchmal 0."""
    points, moment, step = [], int(start.timestamp()), 0
    while moment <= stop.timestamp():
        points.append((float(moment), round(value, 6)))
        value += ((step * 7) % 11) * 0.1
        moment, step = moment + 3600, step + 1
    return points


def _oracle(points: list[tuple[float, float]], bounds: list[int], scale: float = 1.0) -> list[float]:
    """Erwartung ohne den Code unter Test: max(0, Δ) je Wert, dem Abschnitt seines Zeitstempels zugeschlagen."""
    sums, previous = [0.0] * (len(bounds) - 1), None
    for ts, value in points:
        delta = 0.0 if previous is None else max(0.0, value - previous)
        previous = value
        position = bisect.bisect_right(bounds, ts) - 1
        if 0 <= position < len(sums):
            sums[position] += delta * scale
    return sums


def _set(index: Index, entity_id: str, **fields) -> None:
    columns = ", ".join(f"{name} = ?" for name in fields)
    with index._conn:  # noqa: SLF001
        index._conn.execute(f"UPDATE entities SET {columns} WHERE entity_id = ?", (*fields.values(), entity_id))  # noqa: SLF001, S608


def _counter(
    index: Index, data_dir: Path, entity_id: str, points: list[tuple[float, float]], *, unit: str = "kWh",
    hourly: bool = False, state_class: str = "total_increasing",
) -> None:
    """Wie im Betrieb: abgeschlossene Monate im Archiv (mit Stunden-Stufe bei ``hourly``), der laufende im Hot Buffer."""
    index.get_or_create_entity(entity_id, "sensor", state_class, unit)
    months: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for ts, value in points:
        local = datetime.fromtimestamp(ts, TZ)
        months.setdefault((local.year, local.month), []).append((ts, value))
    for (year, month), rows in sorted(months.items()):
        if (year, month) >= (NOW.year, NOW.month):
            for ts, value in rows:
                hotbuffer.append(data_dir, entity_id, ts, value, TZ)
            continue
        table = pa.table({"ts": [row[0] for row in rows], "value": [row[1] for row in rows]})
        archive = data_dir / "archive" / entity_id
        archive.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, archive / f"{year}-{month:02d}.parquet")
        if hourly:
            rollup.append_completed_month(data_dir, entity_id, "counter", table, year, month, TZ, hourly_rollup=True)
    for ts, value in points:
        index.record_write(entity_id, ts, value)
    _set(index, entity_id, last_seen_ts=min(points[-1][0], NOW.timestamp()))


@pytest.fixture
def store(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    yield index, tmp_path
    index.close()


YEAR_POINTS = _hourly(datetime(2026, 1, 1, tzinfo=TZ), NOW)


def _answer(store, entity_ids, resolution, start, stop, tz: ZoneInfo = TZ, now: datetime = NOW) -> dict:
    index, data_dir = store
    window = energy_series.parse_window(resolution, start, stop, tz)
    return energy_routes.series_answer(data_dir, index, TZ, window, list(entity_ids), now)


def _values(body: dict, entity_id: str) -> list:
    return body["entities"][entity_id]["values"]


def _approx(values: list) -> list:
    return [None if value is None else pytest.approx(value, abs=1e-6) for value in values]


# -- Summen: Stunde = Tag = Monat = Jahr --------------------------------------------------------------------------


@pytest.mark.parametrize("hourly", [False, True], ids=["rohwerte", "stunden-stufe"])
def test_hours_days_months_and_year_add_up(store, hourly: bool) -> None:
    _counter(*store, "sensor.netz", YEAR_POINTS, hourly=hourly)
    year = _values(_answer(store, ["sensor.netz"], "year", "2026", "2027"), "sensor.netz")
    months = _values(_answer(store, ["sensor.netz"], "month", "2026-01", "2027-01"), "sensor.netz")
    days = _values(_answer(store, ["sensor.netz"], "day", "2026-01-01", "2027-01-01"), "sensor.netz")
    total = YEAR_POINTS[-1][1] - YEAR_POINTS[0][1]
    assert year == [pytest.approx(total, abs=1e-6)]
    # Dezember liegt in der Zukunft: null, nicht 0.
    assert months[-1] is None and sum(months[:-1]) == pytest.approx(total, abs=1e-5)
    assert len(days) == 365 and days[-1] is None and sum(v for v in days if v is not None) == pytest.approx(total, abs=1e-4)
    for month in (3, 10):
        stop = f"2026-{month + 1:02d}-01"
        hours = _values(_answer(store, ["sensor.netz"], "hour", f"2026-{month:02d}-01", stop), "sensor.netz")
        assert sum(hours) == pytest.approx(months[month - 1], abs=1e-5)


@pytest.mark.parametrize(("day", "hours"), [("2026-03-29", 23), ("2026-10-25", 25), ("2026-06-01", 24)])
def test_a_day_with_daylight_saving_change_has_23_or_25_hours(store, day: str, hours: int) -> None:
    _counter(*store, "sensor.netz", YEAR_POINTS)
    following = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    body = _answer(store, ["sensor.netz"], "hour", day, following)
    assert len(body["buckets"]) == hours
    assert body["buckets"][0] == int(_ts(*date.fromisoformat(day).timetuple()[:3]))
    day_value = _values(_answer(store, ["sensor.netz"], "day", day, following), "sensor.netz")
    assert sum(_values(body, "sensor.netz")) == pytest.approx(day_value[0], abs=1e-6)


def test_values_match_the_counter_and_hourly_rollup_matches_raw(store, monkeypatch: pytest.MonkeyPatch) -> None:
    _counter(*store, "sensor.roh", YEAR_POINTS)
    _counter(*store, "sensor.rolle", YEAR_POINTS, hourly=True)
    raw_months: list[tuple[str, int, int]] = []
    original = energy_series._raw_month  # noqa: SLF001

    def spy(data_dir, index, entity_id, tz, year, month, *args, **kwargs):
        raw_months.append((entity_id, year, month))
        return original(data_dir, index, entity_id, tz, year, month, *args, **kwargs)

    monkeypatch.setattr(energy_series, "_raw_month", spy)
    body = _answer(store, ["sensor.roh", "sensor.rolle"], "hour", "2026-03-01", "2026-04-01")
    expected = _oracle(YEAR_POINTS, [int(_ts(2026, 3, 1)) + 3600 * i for i in range(744)])
    assert len(body["buckets"]) == 743
    assert _values(body, "sensor.roh") == _approx(expected)
    assert _values(body, "sensor.rolle") == _approx(expected)
    # Die Rolle liest den abgeschlossenen März aus der Stunden-Stufe, nicht aus den Rohwerten.
    assert ("sensor.roh", 2026, 3) in raw_months and not any(name == "sensor.rolle" for name, *_ in raw_months)


def test_the_running_month_comes_from_the_hot_buffer(store) -> None:
    _counter(*store, "sensor.rolle", YEAR_POINTS, hourly=True)
    body = _answer(store, ["sensor.rolle"], "day", "2026-11-01", "2026-11-12")
    bounds = [int(_ts(2026, 11, day)) for day in range(1, 13)]
    expected = _oracle(YEAR_POINTS, bounds)
    # 1.–10. November mit Werten (der 10. bis jetzt), der 11. ist Zukunft.
    assert _values(body, "sensor.rolle") == _approx(expected[:10] + [None])


@pytest.mark.parametrize("hourly", [False, True], ids=["rohwerte", "stunden-stufe"])
def test_half_hour_zone_days_and_months(store, hourly: bool) -> None:
    _counter(*store, "sensor.netz", YEAR_POINTS, hourly=hourly)
    window = energy_series.parse_window("day", "2026-02-01", "2026-03-01", KOLKATA)
    assert window.slot == 900 and window.bounds[0] == int(_ts(2026, 2, 1, tz=KOLKATA))
    days = _answer(store, ["sensor.netz"], "day", "2026-02-01", "2026-03-01", tz=KOLKATA)
    assert days["tz"] == "Asia/Kolkata" and days["buckets"][0] == "2026-02-01"
    assert _values(days, "sensor.netz") == _approx(_oracle(YEAR_POINTS, window.bounds))
    months = _answer(store, ["sensor.netz"], "month", "2026-02", "2026-04", tz=KOLKATA)
    month_bounds = [int(_ts(2026, month, 1, tz=KOLKATA)) for month in (2, 3, 4)]
    assert _values(months, "sensor.netz") == _approx(_oracle(YEAR_POINTS, month_bounds))
    assert _values(months, "sensor.netz")[0] == pytest.approx(sum(_values(days, "sensor.netz")), abs=1e-5)


# -- null, 0, Ende, laufender Abschnitt ------------------------------------------------------------------------------


def test_null_before_the_first_value_and_zero_without_increase(store) -> None:
    points = _hourly(datetime(2026, 3, 10, 6, tzinfo=TZ), datetime(2026, 3, 20, tzinfo=TZ))
    # Danach steht der Zähler still, meldet sich aber täglich: 0 kWh, nicht „keine Daten“.
    flat = points[-1][1]
    points += [(_ts(2026, 3, day, 12), flat) for day in range(21, 32)] + [(_ts(2026, 4, 1, 12), flat)]
    _counter(*store, "sensor.wallbox", points)
    _set(store[0], "sensor.wallbox", last_seen_ts=NOW.timestamp() - 3600)
    entity = _answer(store, ["sensor.wallbox"], "day", "2026-03-01", "2026-04-01")["entities"]["sensor.wallbox"]
    values = entity["values"]
    assert values[:9] == [None] * 9 and values[9] is not None and values[9] > 0
    assert values[21:] == [0.0] * 10
    assert entity["ended"] is False and entity["first_ts"] == entity["covered_from"] == points[0][0]
    # Der Tag mit dem ersten Wert ist angebrochen: nicht vollständig, die Tage danach schon.
    assert entity["complete"][9] is False and entity["complete"][10] is True


def test_an_ended_counter_has_null_after_its_last_value(store) -> None:
    points = _hourly(datetime(2026, 1, 1, tzinfo=TZ), datetime(2026, 2, 14, tzinfo=TZ))
    _counter(*store, "sensor.alt", points)
    entity = _answer(store, ["sensor.alt"], "month", "2026-01", "2027-01")["entities"]["sensor.alt"]
    assert entity["ended"] is True and entity["last_ts"] == points[-1][0]
    assert entity["values"][:2] == _approx(_oracle(points, [int(_ts(2026, m, 1)) for m in (1, 2, 3)]))
    assert entity["values"][2:] == [None] * 10
    # Januar ganz bekannt; der Februar endet nach dem letzten Wert, sein Rest ist unbekannt.
    assert entity["complete"][:3] == [True, False, False]


def test_a_historic_counter_ends_at_once(store) -> None:
    _counter(*store, "sensor.netz", YEAR_POINTS)
    _set(store[0], "sensor.netz", historic=1)
    entity = _answer(store, ["sensor.netz"], "day", "2026-11-09", "2026-11-12")["entities"]["sensor.netz"]
    assert entity["ended"] is True and entity["values"][2] is None and entity["values"][1] is not None


def test_the_running_hour_is_not_complete(store) -> None:
    _counter(*store, "sensor.netz", YEAR_POINTS)
    _set(store[0], "sensor.netz", last_seen_ts=NOW.timestamp())
    start = int(_ts(2026, 11, 10, 9))
    entity = _answer(store, ["sensor.netz"], "hour", str(start), str(start + 6 * 3600))["entities"]["sensor.netz"]
    # 9, 10, 11 Uhr fertig; 12 Uhr läuft; 13 und 14 Uhr sind Zukunft.
    assert entity["complete"] == [True, True, True, False, False, False]
    assert [value is None for value in entity["values"]] == [False] * 4 + [True] * 2
    assert entity["complete_until"] == NOW.timestamp()


def test_a_meter_reset_does_not_count_negative(store) -> None:
    points = [(_ts(2026, 3, 14, 0), 100.0), (_ts(2026, 3, 14, 12), 105.0), (_ts(2026, 3, 15, 0), 0.5),
              (_ts(2026, 3, 15, 12), 3.0)]
    _counter(*store, "sensor.wallbox", points)
    values = _values(_answer(store, ["sensor.wallbox"], "month", "2026-03", "2026-04"), "sensor.wallbox")
    assert values == [pytest.approx(7.5)]


@pytest.mark.parametrize(("unit", "factor"), [("Wh", 1000.0), ("kWh", 1.0), ("MWh", 0.001)])
def test_wh_and_mwh_come_out_in_kwh(store, unit: str, factor: float) -> None:
    points = [(ts, value * factor) for ts, value in YEAR_POINTS]
    _counter(*store, "sensor.zaehler", points, unit=unit)
    body = _answer(store, ["sensor.zaehler"], "month", "2026-01", "2026-03")
    assert body["unit"] == "kWh" and body["entities"]["sensor.zaehler"]["source_unit"] == unit
    expected = _oracle(YEAR_POINTS, [int(_ts(2026, m, 1)) for m in (1, 2, 3)])
    assert _values(body, "sensor.zaehler") == [pytest.approx(v, rel=1e-6) for v in expected]


# -- Lücken ----------------------------------------------------------------------------------------------------------


def test_known_gaps_null_inside_and_incomplete_across_a_boundary(store) -> None:
    index = store[0]
    _counter(*store, "sensor.netz", YEAR_POINTS)
    since, gap = _ts(2026, 1, 1), (_ts(2026, 3, 5, 10), _ts(2026, 3, 5, 14))
    _set(index, "sensor.netz", receive_gaps_since=since, gap_threshold="15", last_seen_ts=NOW.timestamp())
    with index._conn:  # noqa: SLF001
        index._conn.execute("INSERT INTO receive_gaps (entity_id, start_ts, end_ts) VALUES (?, ?, ?)", ("sensor.netz", *gap))  # noqa: SLF001
    hours = _answer(store, ["sensor.netz"], "hour", str(int(gap[0]) - 3600), str(int(gap[1]) + 7200))
    entity = hours["entities"]["sensor.netz"]
    assert entity["gaps"] == [list(gap)] and entity["gaps_known_since"] == since
    # 9 | 10 (Lücke beginnt) | 11 12 13 (ganz in der Lücke) | 14 (Wert beendet sie) | 15
    assert [value is None for value in entity["values"]] == [False, False, True, True, True, False, False]
    assert entity["complete"] == [True, False, False, False, False, False, True]
    # Der Tag enthält die Lücke ganz: seine Summe stimmt, er ist vollständig.
    day = _answer(store, ["sensor.netz"], "day", "2026-03-05", "2026-03-06")["entities"]["sensor.netz"]
    assert day["complete"] == [True] and day["gaps"] == [list(gap)]


def test_without_gap_detection_nothing_is_known(store) -> None:
    _counter(*store, "sensor.netz", YEAR_POINTS)
    _set(store[0], "sensor.netz", receive_gaps_since=_ts(2026, 1, 1), gap_threshold="off")
    entity = _answer(store, ["sensor.netz"], "month", "2026-01", "2026-02")["entities"]["sensor.netz"]
    assert entity["gaps"] == [] and entity["gaps_known_since"] is None


# -- Status je Entität und mehrere Entitäten --------------------------------------------------------------------------


def test_several_entities_with_their_own_status(store, monkeypatch: pytest.MonkeyPatch) -> None:
    index, data_dir = store
    _counter(index, data_dir, "sensor.netz", YEAR_POINTS)
    _counter(index, data_dir, "sensor.leistung", YEAR_POINTS, unit="W", state_class="measurement")
    _counter(index, data_dir, "sensor.gas", YEAR_POINTS, unit="m³")
    index.get_or_create_entity("sensor.leer", "sensor", "total_increasing", "kWh")
    asked: list[str] = []
    original = energy_series.slot_increments
    monkeypatch.setattr(
        energy_series, "slot_increments", lambda data_dir, index, entity_id, *a, **k: asked.append(entity_id)
        or original(data_dir, index, entity_id, *a, **k),
    )
    names = ["sensor.netz", "sensor.leistung", "sensor.gas", "sensor.leer", "sensor.fehlt"]
    body = _answer(store, names, "month", "2026-01", "2026-03")
    assert list(body["entities"]) == names and body["buckets"] == ["2026-01", "2026-02"]
    status = {name: (entity["status"], entity["source_unit"]) for name, entity in body["entities"].items()}
    assert status == {
        "sensor.netz": ("ok", "kWh"), "sensor.leistung": ("not_energy_counter", "W"), "sensor.gas": ("unit", "m³"),
        "sensor.leer": ("unknown", "kWh"), "sensor.fehlt": ("unknown", None),
    }
    assert all(body["entities"][name]["values"] == [] for name in names[1:])
    assert body["entities"]["sensor.netz"]["aggregation"] == "sum"
    # Nur der Zähler wird gerechnet; ein Messwert käme sonst als Mittelwert heraus.
    assert asked == ["sensor.netz"]


# -- Anfrage ---------------------------------------------------------------------------------------------------------


def test_window_parsing() -> None:
    hours = energy_series.parse_window("hour", "1774224000", "1774231200", TZ)
    assert hours.labels == [1774224000, 1774227600] and hours.from_value == 1774224000
    months = energy_series.parse_window("month", "2025-11", "2026-02", TZ)
    assert months.labels == ["2025-11", "2025-12", "2026-01"] and months.to_value == "2026-02"
    years = energy_series.parse_window("year", "2024", "2026", TZ)
    assert years.labels == ["2024", "2025"] and years.bounds[1] == int(_ts(2025, 1, 1))
    # Lokale Grenzen: Mitternacht in Berlin ist 23 oder 22 Uhr UTC.
    assert energy_series.parse_window("day", "2026-07-01", "2026-07-02", TZ).bounds[0] == int(
        datetime(2026, 6, 30, 22, tzinfo=timezone.utc).timestamp()
    )


@pytest.fixture
def client(store, monkeypatch: pytest.MonkeyPatch):
    index, data_dir = store
    monkeypatch.setattr(card_elements, "CONTEXT", card_elements.Context(energie=SimpleNamespace(deps=SimpleNamespace(data_dir=data_dir))))
    _counter(index, data_dir, "sensor.netz", YEAR_POINTS)

    def check_auth(authorization, request_id, version) -> None:
        if authorization != AUTH["Authorization"]:
            raise HTTPException(status_code=401)

    app = FastAPI()
    app.include_router(energy_routes.create_energy_router(index, TZ, check_auth))
    return TestClient(app)


GOOD = {"entity_id": "sensor.netz", "resolution": "month", "from": "2026-01", "to": "2026-03"}


def test_the_route_answers(client: TestClient) -> None:
    response = client.get("/api/energy", params={**GOOD, "entity_id": ["sensor.netz", "sensor.fehlt"]}, headers=AUTH)
    assert response.status_code == 200, response.text
    body = response.json()
    assert {key: body[key] for key in ("spec_version", "tz", "unit", "resolution", "from", "to", "buckets")} == {
        "spec_version": 1, "tz": "Europe/Berlin", "unit": "kWh", "resolution": "month", "from": "2026-01",
        "to": "2026-03", "buckets": ["2026-01", "2026-02"],
    }
    assert set(body["entities"]["sensor.netz"]) == {
        "status", "source_unit", "aggregation", "first_ts", "last_ts", "ended", "values", "complete", "covered_from",
        "complete_until", "gaps_known_since", "gaps",
    }
    assert client.get("/api/energy", params={**GOOD, "tz": "Asia/Kolkata"}, headers=AUTH).json()["tz"] == "Asia/Kolkata"


@pytest.mark.parametrize("params", [{}, GOOD, {**GOOD, "entity_id": "../x", "from": "x"}])
def test_the_token_is_checked_first(client: TestClient, params: dict) -> None:
    assert client.get("/api/energy", params=params).status_code == 401


@pytest.mark.parametrize("change", [
    {"entity_id": None}, {"entity_id": "netz"}, {"entity_id": "sensor/../x"}, {"entity_id": "Sensor.Netz"},
    {"entity_id": [f"sensor.z{i}" for i in range(17)]},
    {"resolution": None}, {"resolution": "week"}, {"from": None}, {"to": None},
    {"from": "2026-03", "to": "2026-03"}, {"from": "2026-04", "to": "2026-03"},
    {"from": "2026-13"}, {"from": "2026-01-01"}, {"from": "1969-12", "to": "1970-02"}, {"to": "2201-01"},
    {"resolution": "day", "from": "2026-02-30", "to": "2026-03-01"},
    {"resolution": "day", "from": "1774224000", "to": "2026-03-01"},
    {"resolution": "year", "from": "26", "to": "2027"},
    {"resolution": "hour", "from": "1774224001", "to": "1774231200"},
    {"resolution": "hour", "from": "-3600", "to": "1774231200"},
    {"resolution": "hour", "from": "2026-03-01", "to": "2026-03-02", "tz": "Asia/Kolkata"},
    {"resolution": "day", "from": "2000-01-01", "to": "2030-01-01"},
    {"resolution": "day", "from": "2000-01-01", "to": "2024-01-01", "entity_id": ["sensor.a", "sensor.b", "sensor.c"]},
    {"tz": "Mars/Olympus"}, {"tz": "../../etc/passwd"}, {"tz": "Europe"},
])
def test_a_wrong_request_is_400(client: TestClient, change: dict) -> None:
    params = {key: value for key, value in {**GOOD, **change}.items() if value is not None}
    response = client.get("/api/energy", params=params, headers=AUTH)
    assert response.status_code == 400, response.text


def test_without_the_energy_service_the_answer_is_409(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(card_elements, "CONTEXT", card_elements.Context())
    assert client.get("/api/energy", params=GOOD, headers=AUTH).status_code == 409


def test_a_second_query_at_the_same_time_is_429(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    entered, release = threading.Event(), threading.Event()

    def slow(*args, **kwargs) -> dict:
        entered.set()
        release.wait(5)
        return energy_series._empty("unknown", None)  # noqa: SLF001

    monkeypatch.setattr(energy_series, "entity_answer", slow)
    monkeypatch.setattr("app.energiedashboard_routes._load_config", lambda index: {})
    first: dict = {}
    worker = threading.Thread(target=lambda: first.update(r=client.get("/api/energy", params=GOOD, headers=AUTH)))
    worker.start()
    try:
        assert entered.wait(5)
        assert client.get("/api/energy", params=GOOD, headers=AUTH).status_code == 429
        # Die Bilanz hat ihren eigenen Platz und wartet nicht auf die Zähler (dort fehlt nur die Einrichtung: 409).
        assert client.get("/api/energy/months", params={"year": 2025}, headers=AUTH).status_code != 429
    finally:
        release.set()
        worker.join(5)
    assert first["r"].status_code == 200


def test_the_app_announces_it() -> None:
    assert {"energy_months", "energy"} <= set(API_CAPABILITIES)
    assert "energy_entity" not in API_CAPABILITIES
