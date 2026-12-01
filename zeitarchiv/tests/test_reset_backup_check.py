"""Vorab-Backup beim Zurücksetzen (Code-Review B-M2): gelöscht wird nur nach positivem Beleg."""

from __future__ import annotations

import time
from zoneinfo import ZoneInfo

import pytest

try:
    from app.background import BackgroundDependencies, BackgroundService
    from app.housekeeping_routes import backup_failure_reason
    from app.storage.coordinator import StorageCoordinator
    from app.storage.index import Index

    _DEPS_AVAILABLE = True
except ImportError:  # pragma: no cover — Umgebung ohne pyarrow
    _DEPS_AVAILABLE = False

pytestmark = pytest.mark.skipif(not _DEPS_AVAILABLE, reason="pyarrow nicht installiert")

TZ = ZoneInfo("Europe/Berlin")


@pytest.fixture()
def index(tmp_path):
    idx = Index(tmp_path / "index.sqlite")
    yield idx
    idx.close()


def test_success_needs_status_and_existing_file(index, tmp_path) -> None:
    backups = tmp_path / "backups"
    backups.mkdir()
    job = index.create_backup_job("manual")
    assert backup_failure_reason(index, backups, job)  # noch „queued“
    index.update_backup_job(job, status="success", filename="b.zip")
    assert backup_failure_reason(index, backups, job)  # Datei fehlt
    (backups / "b.zip").write_bytes(b"zip")
    assert backup_failure_reason(index, backups, job) is None


def test_failed_job_and_unknown_job_are_not_success(index, tmp_path) -> None:
    job = index.create_backup_job("manual")
    index.update_backup_job(job, status="failed", error="Platte voll")
    assert "Platte voll" in backup_failure_reason(index, tmp_path, job)
    assert backup_failure_reason(index, tmp_path, None)
    assert backup_failure_reason(index, tmp_path, 9999)


def test_failure_is_reported_even_when_recording_it_in_the_db_fails(tmp_path, monkeypatch) -> None:
    """Der Kern von B-M2: scheitert update_backup_job(status='failed'), blieb backup_progress.error
    leer, und der Reset las das als Erfolg."""
    index = Index(tmp_path / "index.sqlite")
    service = BackgroundService(BackgroundDependencies(
        data_dir=tmp_path, tz=TZ, index=index, coordinator=StorageCoordinator(),
        base_dir=tmp_path, demo_mode_active=False,
        backups_dir=tmp_path / "backups", symcon_import_dir=tmp_path / "symcon",
        csv_import_dir=tmp_path / "csv", backup_default_time="03:00", backup_default_weekday=6,
        retention_default_time="04:00", retention_default_weekday=6,
        count_stale_entities=lambda: 0,
    ))
    try:
        original = index.update_backup_job

        def update(job_id, **values):
            if values.get("status") == "failed":
                raise RuntimeError("Index belegt")
            return original(job_id, **values)

        monkeypatch.setattr(index, "update_backup_job", update)
        monkeypatch.setattr(
            "app.background.backup.create_source_snapshot",
            lambda *a, **k: (_ for _ in ()).throw(OSError("Platte voll")),
        )
        assert service.run_backup(trigger="manual") is True
        for _ in range(100):
            with service.backup_progress.lock:
                if not service.backup_progress.running:
                    break
            time.sleep(0.05)
        with service.backup_progress.lock:
            assert service.backup_progress.error
            job_id = service.backup_progress.last_job_id
        assert job_id is not None
        assert backup_failure_reason(index, tmp_path / "backups", job_id)
    finally:
        index.close()
