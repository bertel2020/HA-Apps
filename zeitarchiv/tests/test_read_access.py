"""Lese-Token für Skripte (read_access.py, ROADMAP 1.65 Schritt 0).

Der Lese-Token gilt nur auf /api/health und den Energie-Routen, nur bei eingeschaltetem Lesezugriff und nur für
freigegebene Entitäten. Überall sonst: 403 mit Code read_only_token. Der Token der Integration bleibt unverändert.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app import api_routes, card_elements, logging_setup, read_access
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.ingestion import IngestionService

TZ = ZoneInfo("Europe/Berlin")
FULL = {"Authorization": "Bearer integration-token"}
EVENT = {"event_id": "event-read-123456", "entity_id": "sensor.netz", "domain": "sensor", "ts": 1_700_000_000.0, "value": 1.0}
ENERGY = {"entity_id": ["sensor.netz", "sensor.wallbox"], "resolution": "day", "from": "2026-12-01", "to": "2026-12-03"}


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    index = Index(tmp_path / "index.sqlite")
    for entity_id in ("sensor.netz", "sensor.wallbox"):
        index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
    monkeypatch.setattr(
        card_elements, "CONTEXT",
        card_elements.Context(energie=SimpleNamespace(deps=SimpleNamespace(data_dir=tmp_path))),
    )
    coordinator = StorageCoordinator()
    state = api_routes.ApiState()
    deps = api_routes.ApiDependencies(
        data_dir=tmp_path, index=index, tz=TZ, coordinator=coordinator,
        ingestion=IngestionService(tmp_path, index, TZ, coordinator),
        api_token=lambda: "integration-token", app_version="0.0.0-test",
        collect_notices=lambda: [], latest_backup=lambda: None,
    )
    app = FastAPI()
    app.include_router(api_routes.create_api_router(deps, state))
    for key in ("api_auth_failure", "api_read_denied", "api_read"):
        logging_setup._RATE_LIMIT_STATE.pop(key, None)  # noqa: SLF001
    with TestClient(app) as client:
        yield client, index, state
    index.close()


def _read_token(index: Index, *, enabled: bool = True, scope: str = "include", entities=("sensor.netz",)) -> dict:
    token = read_access.generate(index)
    read_access.save(index, enabled=enabled, scope=scope, entities=list(entities), exclude_presence=True)
    return {"Authorization": f"Bearer {token}"}


def test_only_the_hash_is_stored_and_a_new_token_replaces_the_old(setup) -> None:
    _client, index, _state = setup
    first = read_access.generate(index)
    assert first.startswith(read_access.TOKEN_PREFIX)
    stored = {key: index.get_setting(key) for key in (read_access.SETTING_TOKEN_HASH, read_access.SETTING_TOKEN_HINT)}
    assert first not in "".join(value or "" for value in stored.values())
    assert stored[read_access.SETTING_TOKEN_HASH] == read_access.hash_token(first)
    second = read_access.generate(index)
    access = read_access.load(index)
    assert read_access.matches(access, second)
    assert not read_access.matches(access, first)
    read_access.remove_token(index)
    assert not read_access.matches(read_access.load(index), second)


def test_read_token_works_on_health_and_energy(setup) -> None:
    client, index, state = setup
    headers = _read_token(index)
    assert client.get("/api/health", headers=headers).status_code == 200
    response = client.get("/api/energy", params=ENERGY, headers=headers)
    assert response.status_code == 200
    assert state.connection_stats["read_requests_ok"] == 2
    assert state.connection_stats["auth_failures"] == 0


def test_a_hidden_entity_looks_like_an_unknown_one_without_unit(setup) -> None:
    client, index, _state = setup
    entities = client.get("/api/energy", params=ENERGY, headers=_read_token(index)).json()["entities"]
    assert list(entities) == ["sensor.netz", "sensor.wallbox"]
    # Beide ohne Werte (keine Daten), aber nur die freigegebene verrät ihre Einheit.
    assert entities["sensor.netz"]["status"] == "unknown"
    assert entities["sensor.netz"]["source_unit"] == "kWh"
    assert entities["sensor.wallbox"]["status"] == "unknown"
    assert entities["sensor.wallbox"]["source_unit"] is None


def test_the_integration_token_still_sees_every_entity(setup) -> None:
    client, index, _state = setup
    _read_token(index)
    entities = client.get("/api/energy", params=ENERGY, headers=FULL).json()["entities"]
    assert entities["sensor.wallbox"]["source_unit"] == "kWh"


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "/api/write", {"events": [EVENT]}),
        ("get", "/api/notices", None),
        ("get", "/api/card/items", None),
        ("get", "/api/ai/config", None),
        ("get", "/api/selection/jobs", None),
        ("post", "/api/catalog", {"entities": []}),
        ("post", "/api/selection/ack", {"job_id": "x", "status": "done"}),
    ],
)
def test_read_token_is_refused_with_403_everywhere_else(setup, method: str, path: str, body) -> None:
    client, index, state = setup
    headers = _read_token(index)
    response = getattr(client, method)(path, headers=headers, **({"json": body} if body is not None else {}))
    assert response.status_code == 403, response.text
    assert response.json()["detail"]["code"] == read_access.CODE_READ_ONLY
    assert state.connection_stats["read_denied"] == 1
    assert state.connection_stats["last_read_denied_reason"] == "read_only"
    assert state.connection_stats["auth_failures"] == 0


def test_switched_off_read_access_rejects_the_token_with_401(setup) -> None:
    client, index, state = setup
    headers = _read_token(index, enabled=False)
    assert client.get("/api/energy", params=ENERGY, headers=headers).status_code == 401
    assert state.connection_stats["read_denied"] == 1
    assert state.connection_stats["last_read_denied_reason"] == "disabled"
    assert state.connection_stats["auth_failures"] == 0


def test_a_removed_read_token_is_an_unknown_token(setup) -> None:
    client, index, state = setup
    headers = _read_token(index)
    read_access.remove_token(index)
    assert client.get("/api/health", headers=headers).status_code == 401
    assert state.connection_stats["auth_failures"] == 1
    assert state.connection_stats["read_denied"] == 0


def test_presence_stays_hidden_even_with_scope_all() -> None:
    access = read_access.ReadAccess(enabled=True, scope="all", exclude_presence=True)
    assert access.allows("sensor.netz")
    assert not access.allows("person.anna")
    assert not access.allows("device_tracker.phone")
    assert read_access.ReadAccess(scope="exclude", entities=frozenset({"sensor.netz"})).allows("sensor.x")
    assert not read_access.ReadAccess(scope="exclude", entities=frozenset({"sensor.netz"})).allows("sensor.netz")


# ------------------------------------------------ Einstellungen → Verbindung


def test_settings_section_creates_shows_once_and_saves(client) -> None:
    from app.main import index as app_index

    keys = (
        read_access.SETTING_ENABLED, read_access.SETTING_TOKEN_HASH, read_access.SETTING_TOKEN_HINT,
        read_access.SETTING_TOKEN_CREATED, read_access.SETTING_SCOPE, read_access.SETTING_ENTITY_LIST,
        read_access.SETTING_EXCLUDE_PRESENCE,
    )
    before = {key: app_index.get_setting(key) for key in keys}
    try:
        assert 'hx-get="settings/read-access"' in client.get("/settings").text
        # Ohne hx-disinherit erben die Token-Knöpfe das hx-select des Formulars, die Antwort bliebe leer.
        assert 'hx-disinherit="hx-select hx-select-oob hx-target hx-swap"' in client.get("/settings/read-access").text
        assert "Lese-Token erzeugen" in client.get("/settings/read-access").text
        created = client.post("/settings/read-access/token").text
        token = created.split('id="rt-fresh-token">', 1)[1].split("<", 1)[0]
        assert token.startswith(read_access.TOKEN_PREFIX)
        again = client.get("/settings/read-access").text
        assert token not in again and read_access.load(app_index).token_hint in again
        client.post("/settings/read-access", data={"enabled": "1", "scope": "bogus", "entity": ["sensor.x"]})
        access = read_access.load(app_index)
        assert access.enabled and access.scope == "include" and access.entities == {"sensor.x"}
        assert not access.exclude_presence
        client.post("/settings/read-access/token/remove")
        assert not read_access.load(app_index).has_token
    finally:
        app_index.set_settings({key: value or "" for key, value in before.items()})
