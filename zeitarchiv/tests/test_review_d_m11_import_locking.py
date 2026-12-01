"""Code-Review 2026-11-30, D-M11 (Rest): Der Abgleich nach einem Import und die Vorschauen sperren je Entität.

Der Abgleich der geschriebenen Entitäten lief unter einem globalen ``exclusive()`` ohne Zeitlimit, die Vorschauen
(Dry Run) hielten alle gewählten Entitäten gleichzeitig. Dauerte das bei vielen Entitäten Minuten, blieb
``/api/write`` so lange stehen. Jetzt nimmt der Abgleich je Entität deren Sperre (wie der Hintergrundabgleich beim Start),
und die Vorschau plant eine Entität nach der anderen."""

from __future__ import annotations

import re
from contextlib import contextmanager
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from _paths import APP

from app.background import BackgroundDependencies, BackgroundService
from app.storage import hotbuffer
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")


class _RecordingCoordinator(StorageCoordinator):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[tuple[str, str]] = []

    @contextmanager
    def entity(self, entity_id: str, timeout: float | None = None):
        self.events.append(("entity", entity_id))
        with super().entity(entity_id, timeout=timeout):
            yield

    @contextmanager
    def exclusive(self, timeout: float | None = None):
        self.events.append(("exclusive", ""))
        with super().exclusive(timeout=timeout):
            yield


@pytest.fixture()
def service(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    coordinator = _RecordingCoordinator()
    background = BackgroundService(BackgroundDependencies(
        data_dir=tmp_path, tz=TZ, index=index, coordinator=coordinator, base_dir=tmp_path, demo_mode_active=False,
        backups_dir=tmp_path / "backups", symcon_import_dir=tmp_path / "symcon", csv_import_dir=tmp_path / "csv",
        backup_default_time="03:00", backup_default_weekday=6, retention_default_time="04:00",
        retention_default_weekday=6, count_stale_entities=lambda: 0,
    ))
    yield background, coordinator, index
    index.close()


def _entity_with_unrecorded_row(tmp_path: Path, index: Index, entity_id: str) -> None:
    """Eine Zeile in der Hot-Datei, die der Index nicht kennt: der Abgleich findet eine Abweichung."""
    index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")
    hotbuffer.append(tmp_path, entity_id, 1_700_000_000.0, 1.0, TZ)


def test_the_reconciliation_after_an_import_locks_one_entity_at_a_time(service, tmp_path: Path) -> None:
    background, coordinator, index = service
    for entity_id in ("sensor.a", "sensor.b"):
        _entity_with_unrecorded_row(tmp_path, index, entity_id)

    report = background.run_storage_reconciliation(entity_ids=["sensor.b", "sensor.a"], repair=True, per_entity=True)

    assert coordinator.events == [("entity", "sensor.a"), ("entity", "sensor.b")]  # nie exclusive()
    assert report["entities_checked"] == 2
    assert sorted(item["entity_id"] for item in report["mismatches"]) == ["sensor.a", "sensor.b"]
    assert report["repaired"] is True
    # Ein zusammengefasster Bericht, nicht der der zuletzt geprüften Entität.
    assert background.storage_reconcile_last is report


def test_the_default_reconciliation_is_unchanged(service, tmp_path: Path) -> None:
    """Ohne per_entity gilt weiter: Der Aufrufer koordiniert (Housekeeping, Start), die Funktion sperrt nichts."""
    background, coordinator, index = service
    _entity_with_unrecorded_row(tmp_path, index, "sensor.a")
    report = background.run_storage_reconciliation(entity_ids=["sensor.a"], repair=True)
    assert coordinator.events == []
    assert [item["entity_id"] for item in report["mismatches"]] == ["sensor.a"]


def test_a_failing_entity_does_not_stop_the_others(service, tmp_path: Path) -> None:
    background, _coordinator, index = service
    _entity_with_unrecorded_row(tmp_path, index, "sensor.b")
    report = background.run_storage_reconciliation(entity_ids=["sensor.fehlt", "sensor.b"], repair=True, per_entity=True)
    assert [item["entity_id"] for item in report["mismatches"]] == ["sensor.b"]


def _source(name: str) -> str:
    return (APP / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["import_routes.py", "influxdb_import_routes.py"])
def test_no_import_path_holds_the_global_lock_around_the_reconciliation(name: str) -> None:
    source = _source(name)
    for match in re.finditer(r"run_storage_reconciliation\(", source):
        before = source[max(0, match.start() - 160):match.start()]
        assert "exclusive()" not in before, f"{name}: Abgleich unter exclusive()"
    for match in re.finditer(r"deps\.run_storage_reconciliation\(\s*entity_ids=(?!\[target\])", source):
        call = source[match.start():match.start() + 200]
        assert "per_entity=True" in call, f"{name}: {call[:80]!r}"


def test_the_previews_no_longer_lock_all_selected_entities_at_once() -> None:
    source = _source("import_routes.py")
    assert "coordinator.entities(" not in source
