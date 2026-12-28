"""Vorfahrt für die Aufnahme (storage/write_priority.py) und die übrigen Bremsen aus HA-Zeitarchiv, Issue 25:
Wartung, Sperre aller Entitäten, wiederholte Pakete und die Token-Prüfung auf der Ereignisschleife."""

from __future__ import annotations

import ast
import asyncio
import sys
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from _paths import APP

pytest.importorskip("pyarrow")

from fastapi import FastAPI  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from app import api_routes, consumers  # noqa: E402
from app.background import BackgroundService  # noqa: E402
from app.storage import cleanup, write_priority  # noqa: E402
from app.storage.coordinator import StorageCoordinator  # noqa: E402
from app.storage.index import Index, IndexBusy  # noqa: E402
from app.storage.ingestion import IngestionService  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
FULL = {"Authorization": "Bearer integration-token"}


def _in_thread(run) -> threading.Event:
    done = threading.Event()

    def target() -> None:
        run()
        done.set()

    threading.Thread(target=target, daemon=True).start()
    return done


def _breathe_in_background() -> None:
    with write_priority.background():
        write_priority.breathe()


def test_maintenance_waits_until_the_batch_is_saved() -> None:
    with write_priority.writing():
        done = _in_thread(_breathe_in_background)
        assert not done.wait(0.1)
    assert done.wait(1)


def test_everything_else_never_waits() -> None:
    coordinator = StorageCoordinator()

    def with_lock() -> None:
        # Auf genau diese Sperre könnte die Aufnahme warten.
        with write_priority.background(), coordinator.entity("sensor.a"), coordinator.entities(["sensor.b"]):
            write_priority.breathe()

    with write_priority.writing():
        assert _in_thread(write_priority.breathe).wait(1)
        assert _in_thread(with_lock).wait(1)
    assert _in_thread(_breathe_in_background).wait(1)


def test_after_the_lock_maintenance_waits_again() -> None:
    coordinator = StorageCoordinator()

    def run() -> None:
        with write_priority.background():
            with coordinator.exclusive():
                pass
            write_priority.breathe()

    with write_priority.writing():
        assert not _in_thread(run).wait(0.1)


def test_a_constant_stream_of_values_does_not_starve_maintenance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(write_priority, "MAX_PAUSE_SECONDS", 0.05)
    waits: list[float] = []

    def run() -> None:
        with write_priority.background():
            for _ in range(20):
                started = time.monotonic()
                write_priority.breathe()
                waits.append(time.monotonic() - started)

    with write_priority.writing():
        assert _in_thread(run).wait(2)
    assert waits[0] >= 0.04 and sum(waits[1:]) < 0.04  # eine Pause, danach rechnet sie am Stück


@pytest.fixture
def api(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    coordinator = StorageCoordinator()
    ingestion = IngestionService(tmp_path, index, TZ, coordinator)
    app = FastAPI()
    app.include_router(api_routes.create_api_router(api_routes.ApiDependencies(
        data_dir=tmp_path, index=index, tz=TZ, coordinator=coordinator, ingestion=ingestion,
        api_token=lambda: "integration-token", app_version="0.0.0-test",
        collect_notices=lambda: [], latest_backup=lambda: None,
    ), api_routes.ApiState()))
    with TestClient(app, headers=FULL) as client:
        yield client, index, ingestion, tmp_path
    index.close()


def _events(count: int) -> list[dict]:
    start = time.time() - 3600
    return [{"event_id": f"e{i}", "entity_id": f"sensor.s{i % 3}", "domain": "sensor", "ts": start + i, "value": float(i),
             "state_class": "measurement"} for i in range(count)]


def test_the_duplicate_scan_waits_for_the_batch(api, monkeypatch: pytest.MonkeyPatch) -> None:
    client, index, _ingestion, data_dir = api
    assert client.post("/api/write", json={"events": _events(6)}).json()["written"] == 6
    monkeypatch.setattr(write_priority, "MAX_PAUSE_SECONDS", 30)

    def scan() -> None:
        with write_priority.background():
            cleanup.count_duplicate_rows_by_entity(data_dir, index, TZ)

    with write_priority.writing():
        done = _in_thread(scan)
        assert not done.wait(0.2)
    assert done.wait(2)


def test_evaluating_the_rows_makes_room_too(api, monkeypatch: pytest.MonkeyPatch) -> None:
    """Archivierte Monate und schon gelesene Zeilen kommen nicht aus der Hot-Datei; auch dort pausiert die Schleife."""
    _client, index, _ingestion, data_dir = api
    breaths: list[int] = []
    monkeypatch.setattr(write_priority, "breathe", lambda: breaths.append(1))
    now = time.time()
    rows = [(now - 1500 + i, 1.0) for i in range(4 * write_priority.ROWS_PER_BREATH)]
    result = list(cleanup.iter_raw_rows(data_dir, index, "sensor.a", now - 1600, now, TZ, hot_rows_loader=lambda _path: rows))
    assert len(result) == len(rows) and len(breaths) >= 4


def test_the_route_announces_its_batch(api, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _index, ingestion, _data_dir = api
    seen: list[int] = []
    original = ingestion.ingest
    monkeypatch.setattr(ingestion, "ingest", lambda *args: (seen.append(write_priority._writers), original(*args))[1])
    client.post("/api/write", json={"events": _events(2)})
    assert seen == [1, 1] and write_priority._writers == 0


def test_a_repeated_batch_is_recognised_without_saving_again(api, monkeypatch: pytest.MonkeyPatch) -> None:
    client, index, ingestion, _data_dir = api
    events = _events(6)
    client.post("/api/write", json={"events": events})
    original = ingestion.ingest
    saved: list[str] = []
    monkeypatch.setattr(ingestion, "ingest", lambda event, *args: (saved.append(event.event_id), original(event, *args))[1])
    new = {**events[0], "event_id": "neu", "ts": events[-1]["ts"] + 10}
    counts = client.post("/api/write", json={"events": [*events, new]}).json()
    assert (counts["duplicate"], counts["written"], saved) == (6, 1, ["neu"])
    assert index.get_entity("sensor.s0")["row_count"] == 3


def test_an_open_or_foreign_event_id_takes_the_normal_way(api) -> None:
    _client, index, _ingestion, _data_dir = api
    index.get_or_create_entity("sensor.a", "sensor", "measurement", None)
    index.claim_ingest_event("offen", "sensor.a", 1.0)
    index.claim_ingest_event("fertig", "sensor.a", 2.0)
    index.complete_ingest_event("fertig", "sensor.a", 2.0, recorded=False)
    ids = ["offen", "fertig", *(f"x{i}" for i in range(1200))]
    assert index.completed_ingest_events(ids) == {"fertig": ("sensor.a", 2.0)}
    assert index.completed_ingest_events([]) == {}


def test_a_maintenance_step_counts_as_background(monkeypatch: pytest.MonkeyPatch) -> None:
    service = BackgroundService.__new__(BackgroundService)
    service._step_failures = {}
    with service._maintenance_step("beispiel"):
        assert write_priority._local.background
    assert not write_priority._local.background


def test_counting_stale_files_takes_no_storage_lock() -> None:
    tree = ast.parse((APP / "main.py").read_text(encoding="utf-8"))
    function = next(node for node in ast.walk(tree)
                    if isinstance(node, ast.FunctionDef) and node.name == "_count_stale_entities")
    assert "storage_coordinator" not in {node.id for node in ast.walk(function) if isinstance(node, ast.Name)}


def _middleware(token):
    async def inner(scope, receive, send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})

    stats = consumers.ConsumerStats()
    return consumers.ConsumerStatsMiddleware(inner, token=token, stats=stats), stats


async def _call(middleware) -> int:
    sent: list[dict] = []

    async def send(message) -> None:
        sent.append(message)

    scope = {"type": "http", "path": "/api/notices", "headers": [(b"authorization", b"Bearer integration-token")]}
    await middleware(scope, None, send)
    return sent[0]["status"]


def test_waiting_for_the_token_does_not_stop_other_requests() -> None:
    release = threading.Event()

    def token() -> str:
        assert release.wait(5)
        return "integration-token"

    async def run() -> int:
        middleware, stats = _middleware(token)
        waiting = asyncio.create_task(_call(middleware))
        await asyncio.sleep(0.05)  # käme nie zurück, hielte das Warten die Schleife an
        assert not waiting.done()
        release.set()
        assert await waiting == 200
        return len(stats.snapshot())

    assert asyncio.run(run()) == 1


def test_a_busy_index_only_costs_the_count() -> None:
    def token() -> str:
        raise IndexBusy("belegt")

    middleware, stats = _middleware(token)
    assert asyncio.run(_call(middleware)) == 200
    assert stats.snapshot() == []


def test_the_app_shortens_the_switch_interval_at_start() -> None:
    before = sys.getswitchinterval()
    try:
        write_priority.shorten_switch_interval()
        assert sys.getswitchinterval() == pytest.approx(write_priority.SWITCH_INTERVAL_SECONDS)
    finally:
        sys.setswitchinterval(before)
    source = (APP / "background.py").read_text(encoding="utf-8")
    start = source.index("    def start(self")
    assert "write_priority.shorten_switch_interval()" in source[start:source.index("\n    def ", start + 10)]
