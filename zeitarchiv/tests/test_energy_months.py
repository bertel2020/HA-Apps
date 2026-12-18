"""Monatswerte der Energiebilanz für andere Integrationen (GET /api/energy/months)."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI, HTTPException
from starlette.testclient import TestClient

from app import card_elements, energy_routes
from app.api_routes import API_CAPABILITIES

TZ = ZoneInfo("Europe/Berlin")
AUTH = {"Authorization": "Bearer geheim"}
CONFIG = {"netzbezug": "sensor.netz", "erzeuger": [{"entity_id": "sensor.pv"}]}


class _Index:
    first = {"sensor.netz": datetime(2023, 11, 21, 9, tzinfo=TZ), "sensor.pv": datetime(2022, 3, 1, tzinfo=TZ)}

    def get_entity(self, entity_id: str):
        return {"first_ts": self.first[entity_id].timestamp()} if entity_id in self.first else None

    def get_setting(self, key: str, default=None):
        return default


class _Energy:
    def __init__(self) -> None:
        self.offsets: list[int] = []
        self.gaps: list[dict] = []

    def compute_flow(self, config: dict, range_key: str, offset: int, read_cache=None) -> dict:
        assert range_key == "month"
        self.offsets.append(offset)
        return {"kpi": {
            "erzeugung": 100.0, "verbrauch": 150.0, "netzbezug": 70.0, "einspeisung": 20.0, "speicher_laden": None, "speicher_entladen": None,
            "netzbezug_cost": 21.0, "vermiedene_kosten": 24.0, "einspeisung_revenue": 1.6, "kosten_luecke": self.gaps,
        }}


@pytest.fixture
def energy(monkeypatch: pytest.MonkeyPatch) -> _Energy:
    service = _Energy()
    monkeypatch.setattr(card_elements, "CONTEXT", card_elements.Context(index=_Index(), energie=service))
    monkeypatch.setattr("app.energiedashboard_routes._load_config", lambda index: CONFIG)
    return service


def _client() -> TestClient:
    def check_auth(authorization, request_id, version, **_options) -> None:
        if authorization != AUTH["Authorization"]:
            raise HTTPException(status_code=401)

    app = FastAPI()
    app.include_router(energy_routes.create_energy_router(_Index(), TZ, check_auth))
    return TestClient(app)


def test_a_year_starts_with_the_grid_meter(energy: _Energy) -> None:
    body = _client().get("/api/energy/months", params={"year": 2023}, headers=AUTH).json()
    assert body["first_day"] == "2023-11-21" and body["tz"] == "Europe/Berlin"
    assert [m["month"] for m in body["months"]] == ["2023-11", "2023-12"]
    assert body["months"][0] == {
        "month": "2023-11", "pv": 100.0, "house": 150.0, "import": 70.0, "export": 20.0, "battery_in": None, "battery_out": None,
        "import_cost": 21.0, "avoided_cost": 24.0, "feed_in": 1.6,
    }


def test_each_month_asks_for_its_own_period() -> None:
    energy = _Energy()
    now = datetime(2026, 3, 15, tzinfo=TZ)
    months = energy_routes.months_of(energy, CONFIG, 2026, datetime(2023, 11, 21, tzinfo=TZ), now)
    assert [m["month"] for m in months] == ["2026-01", "2026-02", "2026-03"]
    assert energy.offsets == [-2, -1, 0]
    energy.offsets.clear()
    energy_routes.months_of(energy, CONFIG, 2023, datetime(2023, 11, 21, tzinfo=TZ), now)
    assert energy.offsets == [-28, -27]


def test_years_without_data_are_empty(energy: _Energy) -> None:
    for year in (2019, 2199):
        assert _client().get("/api/energy/months", params={"year": year}, headers=AUTH).json()["months"] == []
    assert energy.offsets == []


def test_a_missing_price_gives_no_amount_instead_of_a_small_one(energy: _Energy) -> None:
    energy.gaps = [{"key": "netzbezug"}]
    month = _client().get("/api/energy/months", params={"year": 2023}, headers=AUTH).json()["months"][0]
    assert month["import_cost"] is None and month["avoided_cost"] is None
    assert month["feed_in"] == 1.6


def test_the_token_is_checked_first(energy: _Energy) -> None:
    assert _client().get("/api/energy/months", params={"year": 2023}).status_code == 401
    assert energy.offsets == []


def test_without_an_energy_dashboard_the_answer_is_409(energy: _Energy, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.energiedashboard_routes._load_config", lambda index: {})
    assert _client().get("/api/energy/months", params={"year": 2023}, headers=AUTH).status_code == 409


def test_the_app_announces_it() -> None:
    assert "energy_months" in API_CAPABILITIES
