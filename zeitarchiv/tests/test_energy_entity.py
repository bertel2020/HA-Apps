"""Monatsenergie eines einzelnen Energiezählers für andere Integrationen (GET /api/energy/entity)."""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI, HTTPException
from starlette.testclient import TestClient

from app import card_elements, energy_routes
from app.api_routes import API_CAPABILITIES

TZ = ZoneInfo("Europe/Berlin")
AUTH = {"Authorization": "Bearer geheim"}
NOW = datetime(2026, 3, 15, 12, tzinfo=TZ)


def _ts(*args: int) -> float:
    return datetime(*args, tzinfo=TZ).timestamp()


def _entity(aggregation_type="counter", unit="kWh", first=(2025, 5, 14), last=(2026, 3, 15, 11), historic=0) -> dict:
    return {
        "aggregation_type": aggregation_type, "unit": unit, "historic": historic,
        "first_ts": _ts(*first) if first else None, "last_ts": _ts(*last) if last else None, "last_seen_ts": None,
    }


class _Index:
    def __init__(self) -> None:
        self.entities: dict[str, dict] = {"sensor.wallbox": _entity()}

    def get_entity(self, entity_id: str):
        return self.entities.get(entity_id)


class _Energy:
    """Ersatz für EnergieDashboardService.entity_year_months: Monate ohne Eintrag haben keinen Bucket."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []
        self.values: dict[int, float] = {}

    def entity_year_months(self, entity_id: str, year: int, now: datetime, read_cache=None) -> dict[int, float]:
        self.calls.append((entity_id, year))
        return dict(self.values)


@pytest.fixture
def index() -> _Index:
    return _Index()


@pytest.fixture
def energy(monkeypatch: pytest.MonkeyPatch) -> _Energy:
    service = _Energy()
    monkeypatch.setattr(card_elements, "CONTEXT", card_elements.Context(energie=service))
    return service


def _check_auth(authorization, request_id, version) -> None:
    if authorization != AUTH["Authorization"]:
        raise HTTPException(status_code=401)


def _client(index, tz: ZoneInfo = TZ) -> TestClient:
    app = FastAPI()
    app.include_router(energy_routes.create_energy_router(index, tz, _check_auth))
    return TestClient(app)


def _get(index, **params) -> dict:
    response = _client(index).get("/api/energy/entity", params=params, headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()


# -- Monate ------------------------------------------------------------------------------------------------------


def test_twelve_months_with_null_before_the_start_and_in_the_future(index: _Index, energy: _Energy) -> None:
    energy.values = {5: 12.34567, 7: 40.0}
    body = energy_routes.entity_answer(energy, index, TZ, "sensor.wallbox", 2025, NOW)
    assert body["status"] == "ok" and body["first_day"] == "2025-05-14" and body["last_day"] is None
    assert body["source_unit"] == "kWh" and body["aggregation"] == "sum" and body["unit"] == "kWh"
    values = [m["value"] for m in body["months"]]
    assert [m["month"] for m in body["months"]] == [f"2025-{m:02d}" for m in range(1, 13)]
    # Vor dem Archivbeginn null, der angeschnittene Startmonat zählt, ohne Bucket 0.
    assert values == [None, None, None, None, 12.346, 0.0, 40.0, 0.0, 0.0, 0.0, 0.0, 0.0]

    energy.values = {1: 5.0, 3: 2.5}
    values = [m["value"] for m in energy_routes.entity_answer(energy, index, TZ, "sensor.wallbox", 2026, NOW)["months"]]
    # Der laufende Monat (März) reicht bis jetzt, danach Zukunft.
    assert values == [5.0, 0.0, 2.5] + [None] * 9


def test_years_outside_the_archive_are_null_without_a_query(index: _Index, energy: _Energy) -> None:
    for year in (2024, 2027):
        body = energy_routes.entity_answer(energy, index, TZ, "sensor.wallbox", year, NOW)
        assert body["status"] == "ok" and [m["value"] for m in body["months"]] == [None] * 12
    assert energy.calls == []


def test_after_the_last_value_of_a_replaced_counter_the_months_are_null(index: _Index, energy: _Energy) -> None:
    # Seit Oktober still: länger als ENDED_AFTER_DAYS, der Zähler gilt als beendet.
    index.entities["sensor.wallbox"] = _entity(last=(2025, 10, 3, 8))
    energy.values = {6: 3.0}
    body = energy_routes.entity_answer(energy, index, TZ, "sensor.wallbox", 2025, NOW)
    assert body["last_day"] == "2025-10-03"
    assert [m["value"] for m in body["months"]][4:] == [0.0, 3.0, 0.0, 0.0, 0.0, 0.0, None, None]
    assert [m["value"] for m in energy_routes.entity_answer(energy, index, TZ, "sensor.wallbox", 2026, NOW)["months"]] == [None] * 12


def test_a_quiet_counter_is_not_ended_too_early(index: _Index, energy: _Energy) -> None:
    """Ein unveränderter Zähler sendet nichts: drei Tage ohne Ladung sind 0 kWh, kein Ende."""
    index.entities["sensor.wallbox"] = _entity(last=(2026, 3, 12, 8))
    body = energy_routes.entity_answer(energy, index, TZ, "sensor.wallbox", 2026, NOW)
    assert body["last_day"] is None and body["months"][2]["value"] == 0.0


def test_a_historic_counter_ends_at_its_last_value(index: _Index, energy: _Energy) -> None:
    index.entities["sensor.wallbox"] = _entity(last=(2026, 2, 20), historic=1)
    body = energy_routes.entity_answer(energy, index, TZ, "sensor.wallbox", 2026, NOW)
    assert body["last_day"] == "2026-02-20"
    assert [m["value"] for m in body["months"]][:3] == [0.0, 0.0, None]


# -- Status ------------------------------------------------------------------------------------------------------


def test_an_unknown_entity_is_200_with_status_unknown(index: _Index, energy: _Energy) -> None:
    body = _get(index, entity_id="sensor.gibt_es_nicht", year=2025)
    assert body["status"] == "unknown" and body["months"] == [] and body["entity_id"] == "sensor.gibt_es_nicht"
    assert body["spec_version"] == 1 and body["year"] == 2025 and body["tz"] == "Europe/Berlin" and body["unit"] == "kWh"
    assert energy.calls == []


def test_an_entity_without_values_is_unknown(index: _Index, energy: _Energy) -> None:
    index.entities["sensor.neu"] = _entity(first=None, last=None)
    assert _get(index, entity_id="sensor.neu", year=2025)["status"] == "unknown"


@pytest.mark.parametrize(("aggregation_type", "unit"), [("standard", "W"), ("standard", "kWh"), ("switch", None), ("state", None)])
def test_measurements_switches_and_states_are_no_energy_counters(
    index: _Index, energy: _Energy, aggregation_type: str, unit: str | None,
) -> None:
    index.entities["sensor.x"] = _entity(aggregation_type=aggregation_type, unit=unit)
    body = _get(index, entity_id="sensor.x", year=2025)
    assert body["status"] == "not_energy_counter" and body["months"] == [] and body["source_unit"] == unit
    assert "first_day" not in body and "aggregation" not in body
    assert energy.calls == []


def test_a_counter_in_cubic_metres_is_the_wrong_unit(index: _Index, energy: _Energy) -> None:
    index.entities["sensor.gas"] = _entity(unit="m³")
    body = _get(index, entity_id="sensor.gas", year=2025)
    assert body["status"] == "unit" and body["source_unit"] == "m³" and body["months"] == []
    assert energy.calls == []


# -- Route -------------------------------------------------------------------------------------------------------


def test_the_route_answers_with_the_months(index: _Index, energy: _Energy) -> None:
    body = _get(index, entity_id="sensor.wallbox", year=2025)
    assert body["status"] == "ok" and len(body["months"]) == 12
    assert energy.calls == [("sensor.wallbox", 2025)]


def test_the_token_is_checked_first(index: _Index, energy: _Energy) -> None:
    client = _client(index)
    assert client.get("/api/energy/entity", params={"entity_id": "sensor.wallbox", "year": 2025}).status_code == 401
    assert client.get("/api/energy/entity", params={"entity_id": "../x", "year": 1}).status_code == 401
    assert energy.calls == []


@pytest.mark.parametrize("params", [
    {"entity_id": "wallbox", "year": 2025}, {"entity_id": "sensor/../x", "year": 2025}, {"entity_id": "Sensor.X", "year": 2025},
    {"entity_id": "sensor.wallbox", "year": 1969}, {"entity_id": "sensor.wallbox", "year": 2201},
])
def test_a_wrong_entity_id_or_year_is_400(index: _Index, energy: _Energy, params: dict) -> None:
    assert _client(index).get("/api/energy/entity", params=params, headers=AUTH).status_code == 400
    assert energy.calls == []


def test_without_the_energy_service_the_answer_is_409(index: _Index, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(card_elements, "CONTEXT", card_elements.Context())
    response = _client(index).get("/api/energy/entity", params={"entity_id": "sensor.wallbox", "year": 2025}, headers=AUTH)
    assert response.status_code == 409


def test_a_second_query_at_the_same_time_is_429(index: _Index, monkeypatch: pytest.MonkeyPatch) -> None:
    entered, release = threading.Event(), threading.Event()

    class _Slow(_Energy):
        def entity_year_months(self, *args, **kwargs):
            entered.set()
            release.wait(5)
            return {}

    monkeypatch.setattr(card_elements, "CONTEXT", card_elements.Context(energie=_Slow()))
    monkeypatch.setattr("app.energiedashboard_routes._load_config", lambda index: {})
    client = _client(index)
    params = {"entity_id": "sensor.wallbox", "year": 2025}
    first: dict = {}
    worker = threading.Thread(target=lambda: first.update(r=client.get("/api/energy/entity", params=params, headers=AUTH)))
    worker.start()
    try:
        assert entered.wait(5)
        assert client.get("/api/energy/entity", params=params, headers=AUTH).status_code == 429
        # Die Bilanz hat ihren eigenen Platz und wartet nicht auf den Zähler (dort fehlt nur die Einrichtung: 409).
        assert client.get("/api/energy/months", params={"year": 2025}, headers=AUTH).status_code != 429
    finally:
        release.set()
        worker.join(5)
    assert first["r"].status_code == 200


def test_the_app_announces_it() -> None:
    assert {"energy_months", "energy_entity"} <= set(API_CAPABILITIES)


# -- Echter Speicher: Einheiten, Zählerreset, laufender Monat ----------------------------------------------------

try:
    import pyarrow  # noqa: F401

    from app import energiedashboard_routes as ed
    from app.storage import hotbuffer
    from app.storage.index import Index

    _PYARROW_AVAILABLE = True
except ImportError:  # pragma: no cover — Umgebung ohne pyarrow
    _PYARROW_AVAILABLE = False

real_storage = pytest.mark.skipif(not _PYARROW_AVAILABLE, reason="pyarrow fehlt")
LIVE_NOW = datetime(2024, 3, 16, 12, tzinfo=TZ)


def _service(tmp_path: Path, unit: str, readings: list[tuple[int, int, float]]) -> tuple[ed.EnergieDashboardService, Index]:
    """Ein Zähler ``sensor.wallbox`` in ``unit`` mit Ständen (Tag im März 2024, Stunde, Stand)."""
    index = Index(tmp_path / "index.sqlite")
    service = ed.EnergieDashboardService(
        ed.EnergieDashboardDependencies(data_dir=tmp_path, index=index, tz=TZ, templates=None, app_root_context=None)
    )
    index.get_or_create_entity("sensor.wallbox", "sensor", "total_increasing", unit)
    for day, hour, value in readings:
        ts = _ts(2024, 3, day, hour)
        hotbuffer.append(tmp_path, "sensor.wallbox", ts, value, TZ)
        index.record_write("sensor.wallbox", ts, value)
    return service, index


@real_storage
@pytest.mark.parametrize(("unit", "factor"), [("Wh", 1000.0), ("kWh", 1.0), ("MWh", 0.001)])
def test_wh_and_mwh_come_out_in_kwh(tmp_path: Path, unit: str, factor: float) -> None:
    service, index = _service(tmp_path, unit, [(14, 0, 100.0 * factor), (15, 12, 106.0 * factor), (16, 11, 110.0 * factor)])
    assert service.entity_year_months("sensor.wallbox", 2024, LIVE_NOW) == {3: pytest.approx(10.0)}
    body = energy_routes.entity_answer(service, index, TZ, "sensor.wallbox", 2024, LIVE_NOW)
    assert body["source_unit"] == unit and body["first_day"] == "2024-03-14" and body["last_day"] is None
    # Der laufende Monat bis jetzt, davor kein Archiv, danach Zukunft.
    assert [m["value"] for m in body["months"]] == [None, None, 10.0] + [None] * 9


@real_storage
def test_a_meter_reset_does_not_count_negative(tmp_path: Path) -> None:
    service, _index = _service(tmp_path, "kWh", [(14, 0, 100.0), (14, 12, 105.0), (15, 0, 0.5), (15, 12, 3.0)])
    value = service.entity_year_months("sensor.wallbox", 2024, LIVE_NOW)[3]
    # 5 kWh vor dem Reset, danach 2,5 kWh; nie die −104,5 des Sprungs.
    assert value == pytest.approx(7.5)
