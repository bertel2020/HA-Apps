"""Beispiele unter Einstellungen → Verbindung → Lesezugriff (ROADMAP 1.65 Schritt B4).

Adressen kommen vom Supervisor (``host_address.py``), die Entität ist die erste freigegebene mit Daten, der Token
bleibt ein Platzhalter.
"""

from __future__ import annotations

import html
import json
import logging
import urllib.error
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app import host_address, read_access, read_access_routes
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.main import templates

    monkeypatch.setattr(host_address, "start", lambda: None)
    index = Index(tmp_path / "index.sqlite")
    for entity_id, aggregation in (
        ("binary_sensor.tuer", "state"), ("sensor.leer", "mean"), ("sensor.netz", "delta"), ("sensor.temp", "mean"),
    ):
        index.get_or_create_entity(entity_id, "sensor", None, "kWh")
        index._conn.execute(  # noqa: SLF001
            "UPDATE entities SET aggregation_type = ?, first_ts = ? WHERE entity_id = ?",
            (aggregation, None if entity_id == "sensor.leer" else 1_700_000_000, entity_id),
        )
    index._conn.commit()  # noqa: SLF001
    read_access.save(index, enabled=True, scope="exclude", entities=["sensor.netz"], exclude_presence=True)
    app = FastAPI()
    app.include_router(read_access_routes.make_router(lambda: index, templates, TZ, dict))

    def get(addresses: host_address.Addresses) -> str:
        monkeypatch.setattr(host_address, "_current", addresses)
        with TestClient(app) as client:
            return html.unescape(client.get("/settings/read-access").text)

    yield get
    index.close()


def test_examples_use_the_first_shared_entity_with_data_and_a_token_placeholder(page) -> None:
    text = page(host_address.Addresses())
    # Zustand (nur raw), ohne Daten und nicht freigegeben fallen weg.
    assert "entity_ids=sensor.temp&" in text and "sensor.netz" not in text.split("Beispiele", 1)[1]
    assert 'Authorization: Bearer <Lese-Token>"' in text
    assert "http://homeassistant.local:8127/api/v1/export/query" in text
    assert "start=${__from}&end=${__to}&format=wide&tz=Europe/Berlin" in text
    assert "Grafana als App" not in text  # ohne Supervisor kein interner Name
    assert 'params["start"] = body["next_start"]' in text


def test_examples_show_the_supervisor_addresses(page) -> None:
    text = page(host_address.Addresses(host="haus.local", ip="192.168.1.20", internal="a0d7b954-zeitarchiv"))
    assert "curl http://haus.local:8127/api/health" in text
    assert "IP-Adresse 192.168.1.20" in text
    assert "http://a0d7b954-zeitarchiv:8127/api/v1/export/query?entity_ids=sensor.temp" in text
    assert "http://haus.local:8127/api/v1/export/query?entity_ids=sensor.temp&start=${__from}" in text


def test_supervisor_answers_become_addresses(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    answers = {
        "/host/info": {"hostname": "Haus"},
        "/network/info": {"interfaces": [
            {"primary": False, "ipv4": {"address": ["10.0.0.5/24"]}},
            {"primary": True, "ipv4": {"address": ["127.0.0.1/8", "192.168.1.20/24"]}},
        ]},
        "/addons/self/info": {"hostname": "a0d7b954-zeitarchiv"},
    }
    monkeypatch.setattr(host_address, "_get", lambda path, token: answers[path])
    monkeypatch.setattr(host_address, "_current", host_address.Addresses())
    host_address._load("token")  # noqa: SLF001
    assert host_address.current() == host_address.Addresses("haus.local", "192.168.1.20", "a0d7b954-zeitarchiv")

    def refused(path: str, token: str) -> dict:
        if path == "/network/info":
            raise TimeoutError
        if path == "/addons/self/info":
            return {}
        raise urllib.error.HTTPError(path, 403, "Forbidden", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(host_address, "_get", refused)
    with caplog.at_level(logging.INFO, logger=host_address.__name__):
        host_address._load("token")  # noqa: SLF001
    assert host_address.current() == host_address.Addresses()
    # Die Info-Zeile nennt je fehlender Adresse den Grund, ohne Debug-Log.
    assert "problems=/host/info:HTTP 403,/network/info:TimeoutError,/addons/self/info:leer" in caplog.text
    assert host_address.current().lan == "homeassistant.local"
    assert host_address._host({"hostname": "bad host; rm"}) is None  # noqa: SLF001
    assert json.dumps(host_address.current().__dict__)  # nur einfache Werte


def test_without_supervisor_token_nothing_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SUPERVISOR_TOKEN", raising=False)
    monkeypatch.setattr(host_address, "_get", lambda path, token: pytest.fail("ohne Token keine Abfrage"))
    host_address.start()
