"""Zeitabschnitte langsamer Vorgänge (storage/timing.py) und was davon im Protokoll steht (HA-Zeitarchiv, Issue 25)."""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("pyarrow")

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from app import api_routes, logging_setup  # noqa: E402
from app.background import BackgroundService  # noqa: E402
from app.storage import cleanup, hotbuffer, resolution, rotate, timing, write_priority  # noqa: E402
from app.storage.coordinator import StorageCoordinator  # noqa: E402
from app.storage.index import Index, IndexBusy  # noqa: E402
from app.storage.ingestion import IngestionService  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")


def test_phases_add_up_and_an_inner_phase_pauses_the_outer() -> None:
    with timing.track() as spent:
        with timing.phase("outer"):
            time.sleep(0.02)
            with timing.phase("inner"):
                time.sleep(0.05)
        time.sleep(0.02)
    assert spent.seconds["inner"] >= 0.05
    assert 0.02 <= spent.seconds["outer"] < 0.05
    assert spent.seconds[timing.OTHER] >= 0.02
    assert sum(spent.seconds.values()) == pytest.approx(spent.total)


def test_without_track_nothing_is_recorded_and_errors_close_the_phase() -> None:
    with timing.phase("outside"):
        timing.count("late")
    with timing.track() as spent:
        with pytest.raises(ValueError):
            with timing.phase("failing"):
                raise ValueError
        time.sleep(0.01)
    assert "outside" not in spent.seconds and not spent.counts
    assert spent.seconds[timing.OTHER] >= 0.01


def test_memory_is_read_from_proc_and_missing_values_stay_visible(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    status = tmp_path / "status"
    status.write_text("Name:\tpython\nVmRSS:\t  204800 kB\nVmSwap:\t 1024 kB\n")
    monkeypatch.setattr(timing, "_PROC_STATUS", status)
    assert timing.memory_fields() == "memory_mb=200 swap_mb=1"
    monkeypatch.setattr(timing, "_PROC_STATUS", tmp_path / "missing")
    assert timing.memory_fields() == "memory_mb=- swap_mb=-"


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(logging_setup, "_RATE_LIMIT_STATE", {})
    index = Index(tmp_path / "index.sqlite")
    coordinator = StorageCoordinator()
    app = FastAPI()
    app.include_router(api_routes.create_api_router(api_routes.ApiDependencies(
        data_dir=tmp_path, index=index, tz=TZ, coordinator=coordinator,
        ingestion=IngestionService(tmp_path, index, TZ, coordinator),
        api_token=lambda: "integration-token", app_version="0.0.0-test",
        collect_notices=lambda: [], latest_backup=lambda: None,
    ), api_routes.ApiState()))
    with TestClient(app, headers={"Authorization": "Bearer integration-token"}) as client:
        yield client, index, coordinator, tmp_path
    index.close()


def _post(client: TestClient, name: str, ts: float) -> None:
    response = client.post("/api/write", json={"events": [{
        "event_id": name, "entity_id": "sensor.a", "domain": "sensor", "ts": ts, "value": ts % 7,
        "state_class": "measurement",
    }]})
    assert response.status_code == 200


def _slow_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if "event=ingest_batch_slow" in r.getMessage()]


def _field(line: str, name: str) -> float:
    return float(re.search(rf"\b{name}=([\d.]+)", line)[1])


def test_a_slow_batch_names_the_lock_it_waited_for(api, monkeypatch, caplog) -> None:
    client, _index, coordinator, _dir = api
    now = time.time()
    _post(client, "first", now - 10)
    monkeypatch.setattr(api_routes, "INGEST_SLOW_BATCH_MS", 100.0)
    held = threading.Event()

    def hold() -> None:
        with coordinator.entity("sensor.a"):
            held.set()
            time.sleep(0.3)

    holder = threading.Thread(target=hold)
    holder.start()
    assert held.wait(1)
    with caplog.at_level(logging.WARNING):
        _post(client, "older", now - 20)
    holder.join()
    [line] = _slow_lines(caplog)
    assert _field(line, "entity_lock_ms") >= 200
    assert _field(line, "index_lock_ms") < 100
    assert _field(line, "late") == 1
    assert "slowest_entity=sensor.a" in line and "memory_mb=" in line


def test_very_slow_batches_are_never_throttled(api, monkeypatch, caplog) -> None:
    client, *_ = api
    now = time.time()
    monkeypatch.setattr(api_routes, "INGEST_SLOW_BATCH_MS", 0.0)
    with caplog.at_level(logging.WARNING):
        for i in range(3):
            _post(client, f"slow{i}", now - 30 + i)
        assert len(_slow_lines(caplog)) == 1
        monkeypatch.setattr(api_routes, "INGEST_VERY_SLOW_BATCH_MS", 0.0)
        for i in range(3):
            _post(client, f"very{i}", now - 20 + i)
    assert len(_slow_lines(caplog)) == 4


def test_the_outlier_check_reports_reading_and_pauses(api, monkeypatch, caplog) -> None:
    client, index, _coordinator, data_dir = api
    now = round(time.time(), 3)  # wie Home Assistant höchstens Mikrosekunden, sonst rundet die Fenstergrenze den ersten Wert weg
    for i in range(5):
        _post(client, f"e{i}", now - 60 + i)
    monkeypatch.setattr(BackgroundService, "_OUTLIER_RATE_ENTITY_SLOW_SECONDS", 0.0)
    monkeypatch.setattr(write_priority, "MAX_PAUSE_SECONDS", 0.1)
    service = BackgroundService.__new__(BackgroundService)
    service.data_dir, service.index, service.tz = data_dir, index, TZ
    service._maintenance_scheduler_stop = threading.Event()
    with caplog.at_level(logging.WARNING), write_priority.writing(), write_priority.background():
        service._refresh_due_outlier_rates()
    [line] = [r.getMessage() for r in caplog.records if "event=outlier_rate_slow" in r.getMessage()]
    assert _field(line, "hot_rows") == 5 and _field(line, "rows") == 5
    assert _field(line, "pause_ms") >= 90
    assert _field(line, "hot_read_ms") > 0 and _field(line, "sort_ms") == 0  # Datei ist schon in Reihenfolge


def test_reading_the_archive_has_its_own_phase(api, monkeypatch) -> None:
    _client, index, _coordinator, data_dir = api
    month = datetime(2026, 11, 1, tzinfo=TZ).timestamp()
    path = data_dir / "archive" / "sensor.a" / "2026-11.parquet"
    path.parent.mkdir(parents=True)
    pq.write_table(pa.table({"ts": [month + 1, month + 2], "value": [1.0, 2.0]}), path)

    def slow_batches(_file, **_kwargs):
        time.sleep(0.1)
        yield from pq.read_table(path).to_batches()

    monkeypatch.setattr(pq.ParquetFile, "iter_batches", slow_batches)
    with timing.track() as spent:
        rows = []
        for row in cleanup.iter_raw_rows(
            data_dir, index, "sensor.a", month, month + 10, TZ, now=datetime(2026, 12, 5, tzinfo=TZ),
        ):
            rows.append(row)
            time.sleep(0.05)  # Verarbeitung zählt nicht zum Lesen
    assert rows == [(month + 1, 1.0), (month + 2, 2.0)]
    assert 0.1 <= spent.seconds["archive"] < 0.19
    assert spent.seconds[timing.OTHER] >= 0.1


def test_global_maintenance_is_not_blamed_on_the_entity(api, monkeypatch, caplog) -> None:
    client, _index, coordinator, _dir = api
    monkeypatch.setattr(api_routes, "INGEST_SLOW_BATCH_MS", 100.0)
    held = threading.Event()

    def hold() -> None:
        with coordinator.exclusive():
            held.set()
            time.sleep(0.3)

    holder = threading.Thread(target=hold)
    holder.start()
    assert held.wait(1)
    with caplog.at_level(logging.WARNING):
        _post(client, "during-backup", time.time() - 10)
    holder.join()
    [line] = _slow_lines(caplog)
    assert _field(line, "maintenance_lock_ms") >= 200
    assert _field(line, "entity_lock_ms") < 100


@pytest.mark.parametrize("target, name", [
    ((resolution, "pending_bucket_end"), "file"),
    ((hotbuffer, "append"), "file"),
    ((hotbuffer, "contains_timestamp"), "search"),
    ((rotate, "rotate_if_needed"), "rotate"),
])
def test_file_work_while_saving_is_named(api, monkeypatch, caplog, target, name) -> None:
    client, index, _coordinator, _dir = api
    now = time.time()
    _post(client, "first", now - 10)
    with index._lock, index._conn:
        index._conn.execute("UPDATE entities SET resolution = '30s'")
    monkeypatch.setattr(api_routes, "INGEST_SLOW_BATCH_MS", 100.0)
    original = getattr(*target)

    def slow(*args, **kwargs):
        time.sleep(0.2)
        return original(*args, **kwargs)

    monkeypatch.setattr(*target, slow)
    with caplog.at_level(logging.WARNING):
        _post(client, "older", now - 20)
    [line] = _slow_lines(caplog)
    assert _field(line, f"{name}_ms") >= 190
    assert _field(line, "other_ms") < 150


def test_a_failed_batch_says_where_the_time_went(api, monkeypatch, caplog) -> None:
    client, index, *_ = api
    _post(client, "first", time.time() - 10)
    monkeypatch.setattr(index._lock, "_timeout", 0.2)
    index._lock._lock.acquire()
    try:
        with caplog.at_level(logging.ERROR), pytest.raises(IndexBusy):
            _post(client, "second", time.time() - 5)
    finally:
        index._lock._lock.release()
    [line] = [r.getMessage() for r in caplog.records if "event=ingest_batch_failed" in r.getMessage()]
    assert _field(line, "index_lock_ms") >= 190 and _field(line, "duration_ms") >= 190


def test_waiting_before_the_route_is_counted(api, monkeypatch, caplog) -> None:
    client, *_ = api
    app = client.app

    async def received_earlier(scope, receive, send) -> None:
        if scope["type"] == "http":
            scope.setdefault("state", {})["started"] = time.perf_counter() - 2
        await app(scope, receive, send)

    with caplog.at_level(logging.WARNING):
        _post(TestClient(received_earlier, headers=client.headers), "waited", time.time() - 10)
    [line] = _slow_lines(caplog)
    assert _field(line, "before_ms") >= 2000 > _field(line, "duration_ms")
