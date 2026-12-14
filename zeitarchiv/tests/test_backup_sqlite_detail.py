"""HA-Apps#70: Schlägt die SQLite-Prüfung eines Backups fehl, nennt die Meldung, was SQLite bemängelt."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.storage import backup


def _index_with_stale_search_index(path: Path, rows: int) -> None:
    """Ein Suchindex, der nicht zu seiner Tabelle passt: lesbar, aber ``integrity_check`` findet ihn."""
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE t (a, b)")
    connection.execute("CREATE INDEX idx_t ON t (a)")
    connection.executemany("INSERT INTO t VALUES (?, ?)", [(n, n + 1000) for n in range(rows)])
    connection.execute("PRAGMA writable_schema = ON")
    connection.execute("UPDATE sqlite_master SET sql = 'CREATE INDEX idx_t ON t (b)' WHERE name = 'idx_t'")
    connection.commit()
    connection.close()


def test_the_error_names_what_sqlite_found(tmp_path: Path) -> None:
    _index_with_stale_search_index(tmp_path / "index.sqlite", rows=1)
    with pytest.raises(ValueError) as caught:
        backup.create_backup(tmp_path, tmp_path / "backups" / "b.zip", consistent_sqlite=True)
    assert str(caught.value) == "SQLite-Integritätsprüfung fehlgeschlagen: row 1 missing from index idx_t"


def test_a_long_report_is_cut_off(tmp_path: Path) -> None:
    _index_with_stale_search_index(tmp_path / "index.sqlite", rows=20)
    with pytest.raises(ValueError) as caught:
        backup.create_backup(tmp_path, tmp_path / "backups" / "b.zip", consistent_sqlite=True)
    message = str(caught.value)
    assert message.count("missing from index") == backup.SQLITE_DETAIL_LINES
    assert message.endswith(f"… (+{20 - backup.SQLITE_DETAIL_LINES})")


def test_an_unreadable_index_keeps_the_sqlite_reason(tmp_path: Path) -> None:
    (tmp_path / "index.sqlite").write_bytes(b"kein sqlite" * 100)
    destination = tmp_path / "backups" / "b.zip"
    backup.create_backup(tmp_path, destination)  # ohne Prüfung geschrieben
    with pytest.raises(ValueError) as caught:
        backup.validate_backup(destination)
    assert str(caught.value) == "index.sqlite ist keine gültige SQLite-Datenbank: file is not a database"
