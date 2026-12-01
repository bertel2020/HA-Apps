"""Code-Review 2026-11-30, S17: Der Index-Snapshot muss zu den Dateien jeder Entität passen.

Das Backup kopierte den SQLite-Index einmal am Anfang und die Entitätsdateien danach, je Entität unter deren Sperre.
Der Index ist aber nicht nur Cache: ``deleted_points`` (gelöschte Zeilen), ``compacted_months`` (bereits verdichtet)
und ``entity_states`` (Zustandstexte) sind die maßgebliche Wahrheit über die Dateien. Änderte sich eine davon zwischen
beiden Kopien, passten Index und Dateien im Backup nicht zusammen (z. B. verdichtetes Archiv, aber Monat nicht als
verdichtet vermerkt)."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from app.storage import backup
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index


class _ChangingCoordinator(StorageCoordinator):
    """Führt vor dem Kopieren einer Entität eine Änderung aus — wie ein Schreibvorgang zwischen den beiden Kopien."""

    def __init__(self, before_entity) -> None:
        super().__init__()
        self._before_entity = before_entity

    @contextmanager
    def entity(self, entity_id: str, timeout: float | None = None):
        self._before_entity(entity_id)
        with super().entity(entity_id, timeout=timeout):
            yield


def _snapshot_rows(snapshot: Path, query: str, *params) -> list[tuple]:
    connection = sqlite3.connect(snapshot / "index.sqlite")
    try:
        return connection.execute(query, params).fetchall()
    finally:
        connection.close()


def test_changes_between_the_index_copy_and_the_entity_copy_reach_the_snapshot(tmp_path: Path) -> None:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "°C")
    index.get_or_create_entity("sensor.b", "sensor", "measurement", "°C")

    def change(entity_id: str) -> None:
        if entity_id == "sensor.a":
            index.mark_deleted("sensor.a", [100.0, 200.0], deleted_at=time.time(), values=[1.0, 2.0])
            index.set_compacted_month("sensor.a", 2026, 9, "1h", time.time())

    snapshot = tmp_path / "snapshot"
    backup.create_source_snapshot(tmp_path, snapshot, ["sensor.a", "sensor.b"], _ChangingCoordinator(change))

    assert _snapshot_rows(snapshot, "SELECT ts, value FROM deleted_points WHERE entity_id='sensor.a' ORDER BY ts") == [
        (100.0, 1.0), (200.0, 2.0),
    ]
    assert _snapshot_rows(snapshot, "SELECT year, month, target_resolution FROM compacted_months") == [(2026, 9, "1h")]
    index.close()


def test_the_state_of_one_entity_does_not_leak_into_another(tmp_path: Path) -> None:
    """Je Entität ersetzt: Die Zeilen der anderen bleiben, wie der erste Snapshot sie hatte."""
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "°C")
    index.get_or_create_entity("sensor.b", "sensor", "measurement", "°C")
    index.mark_deleted("sensor.b", [300.0], values=[3.0])  # schon vor dem Backup da

    def change(entity_id: str) -> None:
        if entity_id == "sensor.a":
            index.mark_deleted("sensor.a", [100.0], values=[1.0])

    snapshot = tmp_path / "snapshot"
    backup.create_source_snapshot(tmp_path, snapshot, ["sensor.a", "sensor.b"], _ChangingCoordinator(change))

    rows = _snapshot_rows(snapshot, "SELECT entity_id, ts FROM deleted_points ORDER BY entity_id, ts")
    assert rows == [("sensor.a", 100.0), ("sensor.b", 300.0)]
    index.close()


def test_a_point_removed_between_the_copies_is_gone_from_the_snapshot_too(tmp_path: Path) -> None:
    """Rückgängig gemacht (Markierung entfernt) nach der Index-Kopie: Das Backup darf sie nicht mehr enthalten."""
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "°C")
    index.mark_deleted("sensor.a", [100.0], values=[1.0])

    def change(entity_id: str) -> None:
        with index._lock, index._conn:  # noqa: SLF001 - Test simuliert das Zurücknehmen
            index._conn.execute("DELETE FROM deleted_points WHERE entity_id = ?", (entity_id,))  # noqa: SLF001

    snapshot = tmp_path / "snapshot"
    backup.create_source_snapshot(tmp_path, snapshot, ["sensor.a"], _ChangingCoordinator(change))
    assert _snapshot_rows(snapshot, "SELECT COUNT(*) FROM deleted_points") == [(0,)]
    index.close()
