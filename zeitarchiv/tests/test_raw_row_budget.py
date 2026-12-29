"""Gemeinsames Zeilenbudget der Rohwert-Abfragen (/api/query-multi mit raw): Was nicht mehr hineinpasst, trägt
limit_exceeded, der Rest kommt. Dazu: Während ein großes Chart in Blöcken lädt, nimmt der Server weiter Werte an."""

from __future__ import annotations

import datetime as _dt
import threading
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app import api_routes
from app.limits import CHART_BLOCK_ENTITIES
from app.storage import hotbuffer
from app.storage import query as query_mod
from app.storage.cleanup import ResultLimitExceeded
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.ingestion import IngestionService

TZ = ZoneInfo("Europe/Berlin")
NOW = _dt.datetime(2024, 3, 15, 12, 0, 0, tzinfo=TZ)
START = _dt.datetime(2024, 3, 15, tzinfo=TZ).timestamp()
MANY = [f"sensor.viele_{i:02d}" for i in range(40)]


class _FixedClock(_dt.datetime):
    @classmethod
    def now(cls, tz=None):  # type: ignore[override]
        return NOW.astimezone(tz) if tz else NOW


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    index = Index(tmp_path / "index.sqlite")
    # Werte je Stunde, in 11 Stunden: dicht 660, mittel 330, wenig 11.
    for entity_id, per_hour in {"sensor.dicht": 60, "sensor.mittel": 30, "sensor.wenig": 1}.items():
        index.get_or_create_entity(entity_id, "sensor", "measurement", "W")
        for i in range(11 * per_hour):
            ts = START + i * 3600 / per_hour
            hotbuffer.append(tmp_path, entity_id, ts, float(i), TZ)
            index.record_write(entity_id, ts)
    for entity_id in MANY:
        index.get_or_create_entity(entity_id, "sensor", "measurement", "W")
        hotbuffer.append(tmp_path, entity_id, START, 1.0, TZ)
        index.record_write(entity_id, START)
    coordinator = StorageCoordinator()
    deps = api_routes.ApiDependencies(
        data_dir=tmp_path, index=index, tz=TZ, coordinator=coordinator,
        ingestion=IngestionService(tmp_path, index, TZ, coordinator), api_token=lambda: "test-token",
        app_version="0.0.0-test", collect_notices=lambda: [], latest_backup=lambda: None,
    )
    app = FastAPI()
    app.include_router(api_routes.create_api_router(deps, api_routes.ApiState()))
    monkeypatch.setattr(api_routes, "datetime", _FixedClock)
    with TestClient(app) as test_client:
        yield test_client
    index.close()


def _query(client, ids: list[str], **params):
    response = client.get("/api/query-multi", params={"entity_ids": ",".join(ids), "range": "day", "raw": "true", **params})
    assert response.status_code == 200, response.text
    return response.json()


def _summary(data: dict) -> list[tuple[str, int, bool]]:
    return [(s["entity_id"], len(s["points"]), bool(s.get("limit_exceeded"))) for s in data["series"]]


def test_below_the_budget_nothing_changes(client) -> None:
    data = _query(client, ["sensor.dicht", "sensor.wenig"])
    assert _summary(data) == [("sensor.dicht", 660, False), ("sensor.wenig", 11, False)]
    assert all("limit_exceeded" not in s for s in data["series"])


def test_over_the_budget_the_densest_is_left_out_and_the_order_stays(client, monkeypatch) -> None:
    monkeypatch.setattr(api_routes, "MAX_RAW_REQUEST_ROWS", 500)
    data = _query(client, ["sensor.dicht", "sensor.mittel", "sensor.wenig"])
    assert _summary(data) == [("sensor.dicht", 0, True), ("sensor.mittel", 330, False), ("sensor.wenig", 11, False)]
    assert data["window_start"] == START and data["is_current"] is True


def test_one_entity_over_its_own_limit_does_not_take_the_others_with_it(client, monkeypatch) -> None:
    monkeypatch.setattr(query_mod, "MAX_RAW_QUERY_POINTS", 400)
    assert _summary(_query(client, ["sensor.dicht", "sensor.wenig"])) == [("sensor.dicht", 0, True), ("sensor.wenig", 11, False)]


def test_if_nothing_fits_the_query_still_fails(client, monkeypatch) -> None:
    # main.py macht aus ResultLimitExceeded ein 413; die Test-App hat den Handler nicht.
    monkeypatch.setattr(api_routes, "MAX_RAW_REQUEST_ROWS", 5)
    with pytest.raises(ResultLimitExceeded):
        _query(client, ["sensor.dicht", "sensor.wenig"])


def test_the_zoom_window_shares_the_budget_too(client, monkeypatch) -> None:
    monkeypatch.setattr(api_routes, "MAX_RAW_REQUEST_ROWS", 500)
    window = {"from_ts": START, "to_ts": START + 12 * 3600, "px": 100}
    data = _query(client, ["sensor.dicht", "sensor.mittel"], **window)
    dense, middle = data["series"]
    assert dense["limit_exceeded"] is True and dense["points"] == []
    assert middle["limit_exceeded"] is False and middle["raw_count"] > 0
    # Passt gar nichts, bleibt es beim Vermerk: Die Chart-Seite behält ihre groben Werte.
    monkeypatch.setattr(api_routes, "MAX_RAW_REQUEST_ROWS", 5)
    assert all(s["limit_exceeded"] for s in _query(client, ["sensor.dicht", "sensor.mittel"], **window)["series"])


def test_rows_of_an_entity_that_does_not_fit_count_too() -> None:
    budget = query_mod.RowBudget(10)
    list(budget.count([(1.0, 1.0)] * 4))
    assert budget.left == 6


def test_the_server_takes_values_while_a_chart_with_40_series_loads(client, monkeypatch) -> None:
    """Ein Block sperrt nur seine Entitäten: Werte für die übrigen kommen an, die eigenen nach dem Block."""
    reading, go_on = threading.Event(), threading.Event()
    real = query_mod.query_raw_series

    def slow(data_dir, index, entity_id, *args, **kwargs):
        if entity_id == MANY[0]:
            reading.set()
            assert go_on.wait(10)
        return real(data_dir, index, entity_id, *args, **kwargs)

    monkeypatch.setattr(query_mod, "query_raw_series", slow)
    blocks = [MANY[i:i + CHART_BLOCK_ENTITIES] for i in range(0, len(MANY), CHART_BLOCK_ENTITIES)]
    loaded: list[int] = []
    chart = threading.Thread(target=lambda: loaded.extend(len(_query(client, block)["series"]) for block in blocks))
    written: dict[str, dict] = {}

    def write(entity_id: str) -> None:
        event = {"entity_id": entity_id, "ts": START + 3600, "value": 2.0, "domain": "sensor", "state_class": "measurement", "unit": "W"}
        response = client.post("/api/write", json={"events": [event]}, headers={"Authorization": "Bearer test-token"})
        written[entity_id] = response.json()

    chart.start()
    try:
        assert reading.wait(10)
        other = threading.Thread(target=write, args=(MANY[-1],))
        other.start()
        other.join(10)
        assert written[MANY[-1]]["written"] == 1, "eine Entität außerhalb des Blocks wartet nicht"
        own = threading.Thread(target=write, args=(MANY[0],))
        own.start()
    finally:
        go_on.set()
    chart.join(20)
    own.join(20)
    assert loaded == [10, 10, 10, 10]
    assert written[MANY[0]]["written"] == 1
