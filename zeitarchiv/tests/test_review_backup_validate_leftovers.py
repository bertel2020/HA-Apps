"""Fund der Sichtprüfung auf der Testinstanz (2026-12-01): ``validate_backup`` hinterließ je Prüfung zwei Dateien.

Die Prüfung entpackt ``index.sqlite`` neben das Backup und öffnet sie nur lesend. Ein Index im WAL-Modus (so schreibt
ihn der Snapshot) legt dabei ``.sqlite-shm`` und ``.sqlite-wal`` an, die ein Nur-Lese-Zugriff beim Schließen nicht
entfernt; gelöscht wurde nur die Hauptdatei. Jedes Backup und jede Prüfung ließ so zwei Dateien liegen."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.storage import backup
from app.storage.index import Index


def _backup_of_a_wal_index(tmp_path: Path) -> Path:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "°C")
    snapshot = tmp_path / "snapshot"
    from app.storage.coordinator import StorageCoordinator

    backup.create_source_snapshot(tmp_path, snapshot, ["sensor.a"], StorageCoordinator())
    index.close()
    # Der Snapshot trägt den WAL-Modus der Quelle (SQLite-Backup-API kopiert die Kopfzeile mit).
    mode = sqlite3.connect(snapshot / "index.sqlite").execute("PRAGMA journal_mode").fetchone()[0]
    assert mode == "wal"
    destination = tmp_path / "backups" / "zeitarchiv-backup-2026-12-01-120000.zip"
    backup.create_backup(snapshot, destination, consistent_sqlite=True)
    return destination


def _leftovers(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir() if path.name.startswith("."))


def test_validating_a_backup_leaves_nothing_behind(tmp_path: Path) -> None:
    destination = _backup_of_a_wal_index(tmp_path)
    assert _leftovers(destination.parent) == []  # auch create_backup prüft sein eigenes Ergebnis nicht
    backup.validate_backup(destination)
    assert _leftovers(destination.parent) == []


def test_a_failed_check_leaves_nothing_behind_either(tmp_path: Path) -> None:
    destination = _backup_of_a_wal_index(tmp_path)
    import zipfile

    broken = destination.with_name("zeitarchiv-backup-2026-12-01-120001.zip")
    with zipfile.ZipFile(destination) as source, zipfile.ZipFile(broken, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            target.writestr(item, b"kein sqlite" if item.filename == "index.sqlite" else data)
    with pytest.raises(ValueError):
        backup.validate_backup(broken, verify_checksums=False)
    assert _leftovers(broken.parent) == []
