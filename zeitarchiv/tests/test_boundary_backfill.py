"""Früher falsch archivierte Monate von Schaltern und Text-Zuständen berichtigen sich nach dem Update einmal von selbst
(storage/boundary_backfill.py)."""

from __future__ import annotations

import ast
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
from _paths import APP
from app.storage import backup, boundary_backfill, rollup
from app.storage import restore_selective as rs
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
SWITCH, OTHER, STATE = "binary_sensor.pumpe", "binary_sensor.regen", "sensor.betrieb"
HOUR = 3600.0


def _ts(month: int, day: int, hour: int = 12) -> float:
    return datetime(2024, month, day, hour, tzinfo=TZ).timestamp()


#: An über den Wechsel auf Juni, im Juni nur eine Meldung am 3.; der Juli bleibt stumm, der August beginnt mit „aus“.
CHANGES = [(_ts(4, 2), 0.0), (_ts(5, 20), 1.0), (_ts(6, 3), 0.0), (_ts(6, 20), 1.0), (_ts(8, 2), 0.0), (_ts(8, 9), 1.0)]
JUNE = _ts(6, 3) - _ts(6, 1, 0) + _ts(7, 1, 0) - _ts(6, 20)


@pytest.fixture
def live(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    yield tmp_path, index, StorageCoordinator()
    index.close()


def _archive(live, entity_id: str, changes=CHANGES) -> None:
    """Archiviert die Wechsel mit richtigem Rollup."""
    data_dir, index, _ = live
    index.get_or_create_entity(entity_id, entity_id.split(".")[0], None, None, state=entity_id == STATE)
    kind = index.get_entity(entity_id)["aggregation_type"]
    folder = data_dir / "archive" / entity_id
    folder.mkdir(parents=True, exist_ok=True)
    for month in sorted({datetime.fromtimestamp(ts, TZ).month for ts, _ in changes}):
        rows = [row for row in changes if datetime.fromtimestamp(row[0], TZ).month == month]
        table = pa.table({"ts": [row[0] for row in rows], "value": [row[1] for row in rows]})
        pq.write_table(table, folder / f"2024-{month:02d}.parquet")
        rollup.append_completed_month(data_dir, entity_id, kind, table, 2024, month, TZ, index=index)


def _spoil(live, entity_id: str, month: int, monkeypatch) -> None:
    """Rechnet einen Monat wie früher: ohne den Zustand vom Ende des Monats davor."""
    data_dir, index, _ = live
    with monkeypatch.context() as patch:
        patch.setattr(rollup, "last_point_before_month", lambda *args: None)
        rollup.replace_month(
            data_dir, entity_id, index.get_entity(entity_id)["aggregation_type"],
            pq.read_table(data_dir / "archive" / entity_id / f"2024-{month:02d}.parquet"), 2024, month, TZ, index=index,
        )


def _tick(live, **kwargs) -> None:
    data_dir, index, coordinator = live
    boundary_backfill.process_pending(data_dir, index, TZ, coordinator, **kwargs)


def _queue(live) -> list[str]:
    return json.loads(live[1].get_setting(boundary_backfill.SETTING_PENDING))


def _rows(live, entity_id: str, level: str) -> list[dict]:
    path = rollup.rollup_path(live[0], entity_id, level)
    return sorted(rollup.read_rollup_table(path).to_pylist(), key=lambda row: (row["bucket_start"], row.get("idx", 0)))


def _on(live, month: int, level: str = "stunde", entity_id: str = SWITCH) -> float:
    start, end = rollup.period_span(TZ, 2024, month)
    return sum(row["on_seconds"] for row in _rows(live, entity_id, level) if start <= row["bucket_start"] < end)


def _files(live, *areas: str) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(live[0])): (path.read_bytes(), path.stat().st_mtime_ns)
        for area in areas for path in sorted((live[0] / area).rglob("*")) if path.is_file()
    }


# --- Berichtigen -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("entity_id", [SWITCH, STATE])
def test_a_wrong_start_of_a_month_is_corrected(live, monkeypatch, entity_id: str) -> None:
    _archive(live, entity_id)
    right = [_rows(live, entity_id, level) for level in ("stunde", "monat")]
    raw = _files(live, "archive")
    for month in (6, 8):  # der August liegt hinter dem stummen Juli
        _spoil(live, entity_id, month, monkeypatch)
    assert [_rows(live, entity_id, level) for level in ("stunde", "monat")] != right
    _tick(live)
    assert _queue(live) == [entity_id]
    _tick(live)
    assert [_rows(live, entity_id, level) for level in ("stunde", "monat")] == right
    assert _queue(live) == []
    assert _files(live, "archive") == raw


def test_the_corrected_number_matches_the_changes(live, monkeypatch) -> None:
    _archive(live, SWITCH)
    _spoil(live, SWITCH, 6, monkeypatch)
    assert _on(live, 6) == pytest.approx(JUNE - (_ts(6, 3) - _ts(6, 1, 0)))
    _tick(live)
    _tick(live)
    assert _on(live, 6) == _on(live, 6, "monat") == pytest.approx(JUNE)


def test_the_doubled_hour_in_autumn_is_corrected(live) -> None:
    """Früher lagen beide 02:00-Stunden in einer Zeile mit 7200 Sekunden."""
    _archive(live, SWITCH, [(_ts(9, 5), 1.0), (_ts(10, 30), 0.0)])
    first = datetime(2024, 10, 27, 2, tzinfo=TZ).timestamp()
    segment = rollup.rollup_path(live[0], SWITCH, "stunde") / "2024-10.parquet"
    right = pq.read_table(segment.open("rb"))
    keep = right.filter(pc.invert(pc.is_in(right.column("bucket_start"), pa.array([first, first + HOUR]))))
    both = pa.table({"bucket_start": [first], "on_seconds": [2 * HOUR], "on_count": [0]}, schema=right.schema)
    pq.write_table(pa.concat_tables([keep, both]).sort_by("bucket_start"), segment)
    month = _on(live, 10)
    _tick(live)
    _tick(live)
    hours = {row["bucket_start"]: row["on_seconds"] for row in _rows(live, SWITCH, "stunde")}
    assert (hours[first], hours[first + HOUR]) == (HOUR, HOUR)
    assert _on(live, 10) == pytest.approx(month)


def test_rollups_in_the_old_single_file_form_are_corrected(live, monkeypatch) -> None:
    _archive(live, SWITCH)
    right = [_rows(live, SWITCH, level) for level in ("stunde", "monat")]
    _spoil(live, SWITCH, 6, monkeypatch)
    for level in ("stunde", "monat"):
        path = rollup.rollup_path(live[0], SWITCH, level)
        table = rollup.read_rollup_table(path)
        for segment in path.iterdir():
            segment.unlink()
        path.rmdir()
        pq.write_table(table, path)
    _tick(live)
    _tick(live)
    assert [_rows(live, SWITCH, level) for level in ("stunde", "monat")] == right


# --- Unangetastet ----------------------------------------------------------------------------------------------------


def test_correct_months_are_not_rewritten_and_take_no_lock(live, monkeypatch) -> None:
    _archive(live, SWITCH)
    _spoil(live, SWITCH, 6, monkeypatch)
    before = _files(live, "rollup", "archive")
    held: list[str] = []
    real = live[2].entity
    monkeypatch.setattr(live[2], "entity", lambda entity_id: held.append(entity_id) or real(entity_id))
    _tick(live)
    _tick(live)
    after = _files(live, "rollup", "archive")
    assert before.keys() == after.keys()
    assert {Path(name).name for name in before if before[name] != after[name]} == {"2024-06.parquet"}
    assert held == [SWITCH]


def test_a_second_run_changes_nothing(live, monkeypatch) -> None:
    _archive(live, SWITCH)
    _spoil(live, SWITCH, 6, monkeypatch)
    _tick(live)
    _tick(live)
    first = _files(live, "rollup", "archive")
    boundary_backfill.enqueue(live[1], [SWITCH])
    assert _queue(live) == [SWITCH]
    _tick(live)
    assert _files(live, "rollup", "archive") == first
    assert _queue(live) == []


def test_differences_from_rounding_stay(live) -> None:
    _archive(live, SWITCH)
    segment = rollup.rollup_path(live[0], SWITCH, "monat") / "2024-06.parquet"
    table = pq.read_table(segment.open("rb"))
    pq.write_table(table.set_column(1, "on_seconds", pc.add(table.column("on_seconds"), 0.5)), segment)
    before = _files(live, "rollup")
    _tick(live)
    _tick(live)
    assert _files(live, "rollup") == before


def test_counters_and_measurements_are_never_searched_or_queued(live) -> None:
    data_dir, index, _ = live
    for entity_id, state_class, unit in (("sensor.zaehler", "total_increasing", "kWh"), ("sensor.watt", "measurement", "W")):
        index.get_or_create_entity(entity_id, "sensor", state_class, unit)
        folder = data_dir / "archive" / entity_id
        folder.mkdir(parents=True)
        for month in (5, 6):
            pq.write_table(pa.table({"ts": [_ts(month, 3)], "value": [1.0]}), folder / f"2024-{month:02d}.parquet")
    _tick(live)
    assert _queue(live) == []
    boundary_backfill.enqueue(index, ["sensor.zaehler", "sensor.watt"])
    assert _queue(live) == []


# --- Ausnahmen -------------------------------------------------------------------------------------------------------


def test_the_first_archived_month_keeps_its_numbers(live) -> None:
    """Die Aufbewahrungsfrist hat April und Mai samt Rollup gelöscht; der Anfang des Juni stimmt trotzdem."""
    _archive(live, SWITCH)
    for month in (4, 5):
        (live[0] / "archive" / SWITCH / f"2024-{month:02d}.parquet").unlink()
        rollup.remove_month(live[0], SWITCH, "switch", 2024, month, TZ)
    before = _files(live, "rollup")
    _tick(live)
    _tick(live)
    assert _files(live, "rollup") == before
    assert _on(live, 6) == pytest.approx(JUNE)


def test_a_month_after_missing_raw_values_keeps_its_numbers(live, monkeypatch) -> None:
    """Der Mai hat noch ein Rollup, aber keine Rohwerte: Aus dem April käme für den Juni „aus“ statt „an“."""
    _archive(live, SWITCH)
    (live[0] / "archive" / SWITCH / "2024-05.parquet").unlink()
    _spoil(live, SWITCH, 8, monkeypatch)
    _tick(live)
    _tick(live)
    assert _on(live, 6) == pytest.approx(JUNE)
    assert _on(live, 5) == pytest.approx(_ts(6, 1, 0) - _ts(5, 20))
    # Der August folgt auf den lesbaren Juni und wird berichtigt.
    assert _on(live, 8) == pytest.approx(_ts(8, 2) - _ts(8, 1, 0) + _ts(9, 1, 0) - _ts(8, 9))


@pytest.mark.parametrize("content", [b"kaputt", b""])
def test_an_unreadable_month_stays_and_does_not_block_the_queue(live, monkeypatch, content: bytes) -> None:
    _archive(live, SWITCH)
    _archive(live, OTHER)
    for month in (6, 8):
        _spoil(live, SWITCH, month, monkeypatch)
    _spoil(live, OTHER, 6, monkeypatch)
    (live[0] / "archive" / SWITCH / "2024-06.parquet").write_bytes(content)
    before = _files(live, "rollup/" + SWITCH)
    for _ in range(3):
        _tick(live)
    assert _files(live, "rollup/" + SWITCH) == before
    assert _on(live, 6, entity_id=OTHER) == pytest.approx(JUNE)
    assert _queue(live) == []


# --- Abbruch, Neustart, Restore --------------------------------------------------------------------------------------


def test_stopping_the_app_ends_between_two_months_and_a_restart_continues(live, monkeypatch) -> None:
    _archive(live, SWITCH)
    right = _rows(live, SWITCH, "stunde")
    for month in (6, 8):
        _spoil(live, SWITCH, month, monkeypatch)
    _tick(live)
    asked = iter([False, False, True])  # Mai und Juni, dann Stopp
    _tick(live, stopped=lambda: next(asked))
    assert _on(live, 6) == pytest.approx(JUNE)
    assert _rows(live, SWITCH, "stunde") != right
    assert _queue(live) == [SWITCH]

    data_dir, index, _ = live
    index.close()
    reopened = Index(data_dir / "index.sqlite")
    try:
        _tick((data_dir, reopened, StorageCoordinator()))
        assert _rows(live, SWITCH, "stunde") == right
        assert json.loads(reopened.get_setting(boundary_backfill.SETTING_PENDING)) == []
    finally:
        reopened.close()


def test_a_full_disk_is_tried_again_in_the_next_tick(live, monkeypatch) -> None:
    _archive(live, SWITCH)
    right = _rows(live, SWITCH, "stunde")
    for month in (6, 8):
        _spoil(live, SWITCH, month, monkeypatch)
    _tick(live)

    def full_disk(*args, **kwargs):
        raise OSError("Platte voll")

    with monkeypatch.context() as patch:
        patch.setattr(rollup, "append_completed_month", full_disk)
        with pytest.raises(OSError):
            _tick(live)
    assert _queue(live) == [SWITCH]
    assert list((live[0] / "archive" / SWITCH).glob("*" + rollup.PENDING_SUFFIX))
    _tick(live)
    assert _rows(live, SWITCH, "stunde") == right
    # Der Marker des gescheiterten Versuchs bleibt bis zum nächsten Start (rollup.pending).
    rollup.repair_pending(live[0], live[1], TZ)
    assert _rows(live, SWITCH, "stunde") == right
    assert not list((live[0] / "archive" / SWITCH).glob("*" + rollup.PENDING_SUFFIX))


def test_one_entity_per_tick_and_later_ones_are_not_searched_again(live, monkeypatch) -> None:
    for entity_id in (SWITCH, OTHER):
        _archive(live, entity_id)
        _spoil(live, entity_id, 6, monkeypatch)
    _tick(live)
    _tick(live)
    assert _queue(live) == [OTHER]
    _tick(live)
    assert _queue(live) == []
    _archive(live, STATE)
    _tick(live)
    assert _queue(live) == []


def test_a_deleted_or_retyped_entity_leaves_the_queue(live) -> None:
    live[1].get_or_create_entity("sensor.zaehler", "sensor", "total_increasing", "kWh")
    live[1].set_setting(boundary_backfill.SETTING_PENDING, json.dumps(["sensor.weg", "sensor.zaehler"]))
    _tick(live)
    _tick(live)
    assert _queue(live) == []


def test_an_entity_restored_during_its_check_stays_queued(live) -> None:
    _archive(live, SWITCH)
    _tick(live)
    _tick(live, stopped=lambda: boundary_backfill.enqueue(live[1], [SWITCH]) or False)
    assert _queue(live) == [SWITCH]
    _tick(live)
    assert _queue(live) == []


def test_a_selective_restore_of_a_wrong_month_is_corrected_again(live, monkeypatch) -> None:
    data_dir, index, coordinator = live
    _archive(live, SWITCH)
    _spoil(live, SWITCH, 6, monkeypatch)
    zip_path = data_dir / "backups" / "alt.zip"
    backup.create_backup(data_dir, zip_path, consistent_sqlite=True)
    _tick(live)
    _tick(live)
    assert _on(live, 6) == pytest.approx(JUNE)
    with rs.BackupSource(zip_path) as source:
        result = rs.restore_entities(data_dir, index, coordinator, source, [SWITCH], TZ, source_label="alt.zip")
    assert _on(live, 6) != pytest.approx(JUNE)
    assert _queue(live) == [SWITCH]
    _tick(live)
    assert _on(live, 6) == pytest.approx(JUNE)
    rs.undo(data_dir, index, coordinator, result["rollback"], TZ)
    assert _queue(live) == [SWITCH]


def test_the_maintenance_scheduler_runs_it_with_its_stop_signal() -> None:
    """Gelesen statt gestartet: Ein echter Durchlauf riefe auch die Netz-Schritte auf."""
    loop = next(
        node for node in ast.walk(ast.parse((APP / "background.py").read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef) and node.name == "_maintenance_scheduler_loop"
    )
    calls = [
        node for node in ast.walk(loop)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "boundary_backfill.process_pending"
    ]
    assert len(calls) == 1
    assert {kw.arg: ast.unparse(kw.value) for kw in calls[0].keywords} == {"stopped": "self._maintenance_scheduler_stop.is_set"}


def test_a_write_error_of_one_entity_does_not_block_the_others(live, monkeypatch) -> None:
    _archive(live, SWITCH)
    _archive(live, STATE)
    _spoil(live, SWITCH, 6, monkeypatch)
    _spoil(live, STATE, 6, monkeypatch)
    _tick(live)
    first = _queue(live)[0]

    def denied(*args, **kwargs):
        raise PermissionError("kein Schreibrecht")

    with monkeypatch.context() as patch:
        patch.setattr(rollup, "append_completed_month", denied)
        with pytest.raises(PermissionError):
            _tick(live)
    assert _queue(live)[-1] == first and len(_queue(live)) == 2
