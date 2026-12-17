"""Code-Review 2026-11-30, Niedrig-Befunde Storage (S6, S9, S10, S12, S16)."""

from __future__ import annotations

import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.background import BackgroundDependencies, BackgroundService
from app.storage import hotbuffer
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")


@pytest.fixture()
def dienst(tmp_path):
    index = Index(tmp_path / "index.sqlite")
    service = BackgroundService(BackgroundDependencies(
        data_dir=tmp_path, tz=TZ, index=index, coordinator=StorageCoordinator(),
        base_dir=tmp_path, demo_mode_active=False,
        backups_dir=tmp_path / "backups", symcon_import_dir=tmp_path / "symcon",
        csv_import_dir=tmp_path / "csv", backup_default_time="03:00", backup_default_weekday=6,
        retention_default_time="04:00", retention_default_weekday=6,
        count_stale_entities=lambda: 0,
    ))
    yield service, tmp_path, index
    index.close()


# ---------------------------------------------------------------- S6


def test_a_failing_first_index_access_does_not_leave_retention_marked_as_running(dienst, monkeypatch) -> None:
    service, _tmp, index = dienst
    job_id = service.begin_retention_job("manual")
    assert service.retention_progress.running is True

    def busy(*args, **kwargs):
        raise RuntimeError("Index belegt")

    monkeypatch.setattr(index, "update_retention_job", busy)
    with pytest.raises(RuntimeError):
        service.finish_retention_job(job_id)
    assert service.retention_progress.running is False
    assert service.retention_progress.job_id is None


def test_a_failing_first_index_access_does_not_leave_the_backup_marked_as_running(dienst, monkeypatch) -> None:
    service, _tmp, index = dienst
    original = index.update_backup_job

    def busy(job_id, **values):
        if values.get("status") == "running":
            raise RuntimeError("Index belegt")
        return original(job_id, **values)

    monkeypatch.setattr(index, "update_backup_job", busy)
    assert service.run_backup(trigger="manual") is True
    for _ in range(100):
        with service.backup_progress.lock:
            if not service.backup_progress.running:
                break
        time.sleep(0.05)
    assert service.backup_progress.running is False


# ---------------------------------------------------------------- S9


def test_the_resolution_safety_net_waits_a_grace_period(dienst) -> None:
    service, tmp_path, index = dienst
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "W")
    index.set_config("sensor.a", resolution="5min")
    now = datetime(2026, 12, 2, 10, 2, 30, tzinfo=TZ)
    start = now.timestamp() - 400
    hotbuffer.append(tmp_path, "sensor.a", start, 1.0, TZ)
    hotbuffer.append(tmp_path, "sensor.a", start + 20, 3.0, TZ)
    index.record_write("sensor.a", start + 20)
    from app.storage import resolution

    pending_end = resolution.pending_bucket_end(hotbuffer.hot_path(tmp_path, "sensor.a", now.timestamp(), TZ), 300)
    assert pending_end is not None
    just_after = datetime.fromtimestamp(pending_end + 30, TZ)
    rows_before = len(hotbuffer.read_rows(hotbuffer.hot_path(tmp_path, "sensor.a", now.timestamp(), TZ)))
    service._flush_stale_resolution_windows(just_after)
    assert len(hotbuffer.read_rows(hotbuffer.hot_path(tmp_path, "sensor.a", now.timestamp(), TZ))) == rows_before
    service._resolution_flush_last_run = 0.0
    later = datetime.fromtimestamp(pending_end + 120, TZ)
    service._flush_stale_resolution_windows(later)
    assert hotbuffer.read_rows(hotbuffer.hot_path(tmp_path, "sensor.a", now.timestamp(), TZ))[0][0] == pending_end


# ---------------------------------------------------------------- S10 + S16: selektiver Restore


def test_the_rollback_snapshot_keeps_the_value_of_marked_points(tmp_path) -> None:
    from app.storage import restore_selective as rs

    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "W")
    with index._lock, index._conn:
        index._conn.execute(
            "INSERT INTO deleted_points (entity_id, ts, deleted_at, value) VALUES ('sensor.a', 200.0, 1.0, 7.5)"
        )
        snapshot = rs._snapshot_entity_db(index._conn, "sensor.a")
        assert [7.5] == [row[2] for row in snapshot["deleted_points"] if row[0] == 200.0]
    rs._restore_db_snapshots(index, ["sensor.a"], {"sensor.a": snapshot}, [])
    with index._lock, index._conn:
        value = index._conn.execute("SELECT value FROM deleted_points WHERE ts = 200.0").fetchone()[0]
    assert value == 7.5
    index.close()


def test_an_old_rollback_info_without_the_value_still_restores(tmp_path) -> None:
    from app.storage import restore_selective as rs

    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "W")
    snapshot = {"existed": True, "deleted_points": [[300.0, 2.0]], "counter_mark_ignored": [],
                "compacted_months": [], "entity_states": []}
    rs._restore_db_snapshots(index, ["sensor.a"], {"sensor.a": snapshot}, [])
    with index._lock, index._conn:
        row = index._conn.execute("SELECT ts, value FROM deleted_points").fetchone()
    assert tuple(row) == (300.0, None)
    index.close()


# ---------------------------------------------------------------- S12


def test_an_append_after_a_torn_last_line_does_not_fuse_with_it(tmp_path) -> None:
    ts = datetime(2026, 12, 2, 10, tzinfo=TZ).timestamp()
    path = hotbuffer.hot_path(tmp_path, "sensor.a", ts, TZ)
    path.parent.mkdir(parents=True)
    path.write_bytes(f"{ts},1.0\n{ts + 60},2".encode())  # angeschnitten: die „2“ war z. B. „2.5“
    hotbuffer.append(tmp_path, "sensor.a", ts + 120, 9.0, TZ)
    rows = hotbuffer.read_rows(path)
    assert (ts + 120, 9.0) in rows
    assert all(value != 29.0 for _ts, value in rows)  # kein Fantasiewert aus „2“ + „ts+120,9.0“
