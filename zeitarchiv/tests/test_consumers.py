"""Abfragen über die Integration (consumers.py): wer mit dem Token der Integration liest.

Gezählt wird je Abnehmer: nach Pfad (Karte, KI, Energie, Integration) oder nach dem Namen aus X-Zeitarchiv-Caller.
Schreiben, der Lese-Token und falsche Tokens zählen nicht.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.templating import Jinja2Templates
from starlette.testclient import TestClient

from _paths import TEMPLATES
from app import api_routes, card_elements, consumers, read_access
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.ingestion import IngestionService

TZ = ZoneInfo("Europe/Berlin")
FULL = {"Authorization": "Bearer integration-token"}
ENERGY = {"entity_id": ["sensor.netz", "sensor.pv", "sensor.wallbox"], "resolution": "day", "from": "2026-12-01",
          "to": "2026-12-18"}


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.netz", "sensor", "total_increasing", "kWh")
    monkeypatch.setattr(
        card_elements, "CONTEXT",
        card_elements.Context(energie=SimpleNamespace(deps=SimpleNamespace(data_dir=tmp_path))),
    )
    coordinator = StorageCoordinator()
    deps = api_routes.ApiDependencies(
        data_dir=tmp_path, index=index, tz=TZ, coordinator=coordinator,
        ingestion=IngestionService(tmp_path, index, TZ, coordinator),
        api_token=lambda: "integration-token", app_version="0.0.0-test",
        collect_notices=lambda: [], latest_backup=lambda: None,
    )
    stats = consumers.ConsumerStats()
    app = FastAPI()
    app.include_router(api_routes.create_api_router(deps, api_routes.ApiState()))
    app.include_router(consumers.make_router(Jinja2Templates(directory=str(TEMPLATES)), TZ, stats))
    app.add_middleware(consumers.ConsumerStatsMiddleware, token=lambda: "integration-token", stats=stats)
    with TestClient(app) as client:
        yield client, index, stats
    index.close()


def test_kind_follows_the_path() -> None:
    assert consumers.kind_of("/api/card/series") == consumers.KIND_CARD
    assert consumers.kind_of("/api/ai/config") == consumers.KIND_AI
    assert consumers.kind_of("/api/energy") == consumers.KIND_ENERGY
    assert consumers.kind_of("/api/energy/months") == consumers.KIND_ENERGY
    assert consumers.kind_of("/api/notices") == consumers.KIND_INTEGRATION
    assert consumers.kind_of("/api/energyx") == consumers.KIND_INTEGRATION


def test_a_named_caller_gets_its_own_row_with_the_scope_of_its_last_request(setup) -> None:
    client, _index, stats = setup
    caller = {**FULL, "X-Zeitarchiv-Caller": "Home Energy Center 0.2.0"}
    assert client.get("/api/energy", params=ENERGY, headers=caller).status_code == 200
    client.get("/api/energy", params=ENERGY, headers=FULL)
    client.get("/api/health", headers=FULL)
    rows = {row["caller"] or row["kind"]: row for row in stats.snapshot()}
    named = rows["Home Energy Center 0.2.0"]
    assert named["count"] == 1 and named["kind"] == consumers.KIND_ENERGY
    assert named["last"]["entities"] == 3 and named["last"]["resolution"] == "day"
    assert rows[consumers.KIND_ENERGY]["count"] == 1  # ohne Namen: nach der Art
    assert rows[consumers.KIND_INTEGRATION]["count"] == 1


def test_writes_read_tokens_and_wrong_tokens_do_not_count(setup) -> None:
    client, index, stats = setup
    client.post("/api/write", json={"events": []}, headers=FULL)
    client.get("/api/health", headers={"Authorization": "Bearer falsch"})
    token = read_access.generate(index)
    read_access.save(index, enabled=True, scope="all", entities=[], exclude_presence=True)
    assert client.get("/api/health", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.get("/settings/consumers").status_code == 200
    assert stats.snapshot() == []


def test_busy_and_errors_are_noted(setup) -> None:
    client, _index, stats = setup
    caller = {**FULL, "X-Zeitarchiv-Caller": "Home Energy Center 0.2.0"}
    client.get("/api/energy", params={"entity_id": "sensor.netz", "resolution": "week"}, headers=caller)
    stats.record("/api/energy", "Home Energy Center 0.2.0", 429, 3000.0)
    row = next(row for row in stats.snapshot() if row["caller"])
    assert (row["count"], row["busy"], row["errors"], row["last_error_status"]) == (2, 1, 1, 400)


def test_a_bad_name_counts_without_one_and_the_list_stays_short() -> None:
    stats = consumers.ConsumerStats()
    for number in range(consumers.MAX_CONSUMERS + 3):
        stats.record("/api/energy", f"Integration {number}", 200, 1.0)
    items = stats.snapshot()
    assert len(items) == consumers.MAX_CONSUMERS + 1
    assert sum(item["count"] for item in items if item["caller"] is None) == 3
    assert not consumers.CALLER.fullmatch("a\nb") and not consumers.CALLER.fullmatch(" x")


def test_the_section_lists_each_consumer(setup) -> None:
    client, _index, stats = setup
    stats.record("/api/energy", "Home Energy Center 0.2.0", 200, 412.0, b"entity_id=a.b&entity_id=c.d&resolution=day"
                 b"&from=2026-12-01&to=2026-12-18")
    stats.record("/api/energy", "Home Energy Center 0.2.0", 429, 5.0)
    stats.record("/api/card/series", None, 200, 30.0)
    text = client.get("/settings/consumers").text
    assert "Home Energy Center 0.2.0" in text and "Lovelace-Karte" in text
    assert "2 Abnehmer" in text and "1× belegt (429)" in text
    assert "<details class=\"ki-fold\">" in text
    # Die Zeilen sind Daten, keine Hilfe: mit .hint blendete sie der Schalter für Hilfetexte aus.
    rows = text[text.index('class="ab-list"'):text.index("ab-refresh")]
    assert 'class="hint"' not in rows and "Zuletzt:" in rows
    assert "<details class=\"ki-fold\" open>" in client.get("/settings/consumers", params={"open": "1"}).text
    stats.clear()
    assert "Noch keine Abfragen seit dem Start der App." in client.get("/settings/consumers").text


def test_the_settings_page_loads_the_section(client) -> None:
    assert 'hx-get="settings/consumers"' in client.get("/settings").text
