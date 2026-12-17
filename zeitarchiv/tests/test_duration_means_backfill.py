"""Archivierte Monate von Messwerten rechnen sich nach dem Update von selbst nach Dauer neu.

UMSETZUNGSPLAN_MITTELWERTE_NACH_DAUER.md, P3."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import _paths  # noqa: F401
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from app.storage import backup, duration_backfill, rollup
from app.storage import restore_selective as rs
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
A, B = "sensor.a", "sensor.b"
OLD = 211.0  # Mittel nach Anzahl


def _ts(month: int, day: int, hour: int, minute: int = 0) -> float:
    return datetime(2024, month, day, hour, minute, tzinfo=TZ).timestamp()


def _old_rollup(data_dir: Path, entity_id: str, month: int, legacy: bool = False) -> None:
    for level, start in (("stunde", _ts(month, 3, 15)), ("monat", _ts(month, 1, 0))):
        target = data_dir / "rollup" / entity_id / f"{level}.parquet"
        table = pa.table({"bucket_start": [start], "value": [OLD], "min_value": [0.0], "max_value": [422.0]})
        if legacy:
            target.parent.mkdir(parents=True, exist_ok=True)
            pq.write_table(table, target)
        else:
            target.mkdir(parents=True, exist_ok=True)
            pq.write_table(table, target / f"2024-{month:02d}.parquet")


def _old_month(data_dir: Path, index: Index, entity_id: str, month: int, legacy: bool = False) -> Path:
    """Um 15 Uhr 422 W, ab 15:05 Uhr 0 W; das Rollup stammt aus der Zeit vor der Rechnung nach Dauer."""
    index.get_or_create_entity(entity_id, "sensor", "measurement", "W")
    folder = data_dir / "archive" / entity_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"2024-{month:02d}.parquet"
    pq.write_table(
        pa.table({
            "ts": [_ts(month, 3, 15), _ts(month, 3, 15, 5)], "value": [422.0, 0.0],
            "min_value": pa.array([None, None], pa.float64()), "max_value": pa.array([None, None], pa.float64()),
        }),
        path,
    )
    _old_rollup(data_dir, entity_id, month, legacy)
    return path


def _hour(data_dir: Path, entity_id: str, month: int) -> float | None:
    rows = rollup.read_rollup_table(rollup.rollup_path(data_dir, entity_id, "stunde")).to_pylist()
    return next((row["value"] for row in rows if row["bucket_start"] == _ts(month, 3, 15)), None)


def _queue(index: Index) -> list[str]:
    return json.loads(index.get_setting(duration_backfill.SETTING_PENDING))


@pytest.fixture
def live(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    yield tmp_path, index, StorageCoordinator()
    index.close()


def _tick(live) -> None:
    data_dir, index, coordinator = live
    duration_backfill.process_pending(data_dir, index, TZ, coordinator)


def test_the_first_tick_only_searches_and_the_next_ones_work_one_entity_each(live) -> None:
    data_dir, index, _ = live
    _old_month(data_dir, index, A, 6)
    _old_month(data_dir, index, B, 6)
    index.get_or_create_entity("sensor.zaehler", "sensor", "total_increasing", "kWh")
    _tick(live)
    assert _queue(index) == [A, B]
    assert _hour(data_dir, A, 6) == OLD
    _tick(live)
    assert _hour(data_dir, A, 6) == pytest.approx(422 * 5 / 60)
    assert _hour(data_dir, B, 6) == OLD
    _tick(live)
    assert _hour(data_dir, B, 6) == pytest.approx(422 * 5 / 60)
    assert _queue(index) == []


def test_the_raw_values_stay_and_a_second_run_changes_nothing(live) -> None:
    data_dir, index, _ = live
    path = _old_month(data_dir, index, A, 6)
    raw = path.read_bytes()
    _tick(live)
    _tick(live)
    segment = data_dir / "rollup" / A / "stunde.parquet" / "2024-06.parquet"
    first = segment.read_bytes(), segment.stat().st_mtime_ns
    index.set_setting(duration_backfill.SETTING_PENDING, json.dumps([A]))
    _tick(live)
    assert (segment.read_bytes(), segment.stat().st_mtime_ns) == first
    assert path.read_bytes() == raw
    assert not list(path.parent.glob("*" + rollup.PENDING_SUFFIX))


def test_a_month_without_raw_values_keeps_its_rollup(live) -> None:
    data_dir, index, _ = live
    _old_month(data_dir, index, A, 5).unlink()
    _old_month(data_dir, index, A, 6)
    _tick(live)
    _tick(live)
    assert _hour(data_dir, A, 5) == OLD
    assert _hour(data_dir, A, 6) == pytest.approx(422 * 5 / 60)
    assert _queue(index) == []


def test_the_old_single_file_form_is_recalculated_too(live) -> None:
    data_dir, index, _ = live
    _old_month(data_dir, index, A, 6, legacy=True)
    _tick(live)
    _tick(live)
    rows = rollup.read_rollup_table(rollup.rollup_path(data_dir, A, "monat")).to_pylist()
    assert len(rows) == 1 and rows[0]["covered_seconds"] is not None
    assert _hour(data_dir, A, 6) == pytest.approx(422 * 5 / 60)


def test_an_interrupted_run_continues_with_the_remaining_months(live, monkeypatch) -> None:
    data_dir, index, _ = live
    for month in (5, 6, 7):
        _old_month(data_dir, index, A, month)
    _tick(live)
    real = rollup.append_completed_month

    def full_disk(*args, **kwargs):
        if args[5] == 6:
            raise OSError("Platte voll")
        return real(*args, **kwargs)

    monkeypatch.setattr(rollup, "append_completed_month", full_disk)
    with pytest.raises(OSError):
        _tick(live)
    assert _queue(index) == [A]
    assert _hour(data_dir, A, 5) == pytest.approx(422 * 5 / 60)
    assert _hour(data_dir, A, 7) == OLD  # kein weiterer Monat verliert sein Rollup

    monkeypatch.setattr(rollup, "append_completed_month", real)
    _tick(live)
    assert [_hour(data_dir, A, month) for month in (5, 6, 7)] == [pytest.approx(422 * 5 / 60)] * 3
    assert _queue(index) == []


def test_an_unreadable_month_keeps_its_values_and_does_not_block_the_queue(live) -> None:
    data_dir, index, _ = live
    _old_month(data_dir, index, A, 5).write_bytes(b"kaputt")
    _old_month(data_dir, index, A, 6)  # sein Anfangswert käme aus dem kaputten Monat
    _old_month(data_dir, index, A, 7)
    _tick(live)
    _tick(live)
    assert [_hour(data_dir, A, month) for month in (5, 6)] == [OLD, OLD]
    assert _hour(data_dir, A, 7) == pytest.approx(422 * 5 / 60)
    assert _queue(index) == []


def test_a_deleted_or_retyped_entity_leaves_the_queue(live) -> None:
    data_dir, index, _ = live
    index.get_or_create_entity("sensor.zaehler", "sensor", "total_increasing", "kWh")
    index.set_setting(duration_backfill.SETTING_PENDING, json.dumps(["sensor.weg", "sensor.zaehler"]))
    _tick(live)
    _tick(live)
    assert _queue(index) == []


def test_each_month_takes_the_lock_on_its_own(live, monkeypatch) -> None:
    data_dir, index, coordinator = live
    _old_month(data_dir, index, A, 5)
    _old_month(data_dir, index, A, 6)
    _tick(live)
    held: list[str] = []
    real = coordinator.entity
    monkeypatch.setattr(coordinator, "entity", lambda entity_id: held.append(entity_id) or real(entity_id))
    _tick(live)
    assert held == [A] * 3  # zwei Monate und der Abschluss


def test_a_selective_restore_of_old_rollups_is_recalculated_again(live) -> None:
    data_dir, index, coordinator = live
    _old_month(data_dir, index, A, 6)
    zip_path = data_dir / "backups" / "alt.zip"
    backup.create_backup(data_dir, zip_path, consistent_sqlite=True)
    _tick(live)
    _tick(live)
    assert _queue(index) == []
    with rs.BackupSource(zip_path) as source:
        result = rs.restore_entities(data_dir, index, coordinator, source, [A], TZ, source_label="alt.zip")
    assert _hour(data_dir, A, 6) == OLD
    assert _queue(index) == [A]
    _tick(live)
    assert _hour(data_dir, A, 6) == pytest.approx(422 * 5 / 60)

    rs.undo(data_dir, index, coordinator, result["rollback"], TZ)
    assert _queue(index) == [A]
    _tick(live)
    assert _queue(index) == []
