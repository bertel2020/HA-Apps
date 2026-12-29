"""Ändert sich der letzte Zustand eines archivierten Monats, muss auch der nächste archivierte Monat neu gerechnet werden:
Bis zu seinem ersten Wechsel gilt dort dieser Zustand (rollup.following_month_current)."""

from __future__ import annotations

import time
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.dataset as ds
import pytest

from app.storage import cleanup, hotbuffer, query, rollup, symcon_import
from app.storage.index import Index
from app.storage.ingestion import IngestEvent, IngestionService
from app.storage.rotate import rotate_all_stale

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 6, 10, 12, tzinfo=TZ)
ENTITY = "sensor.pytest_betriebszustand"
HOUR = 3600.0
#: Reihenfolge der ersten Meldung = Index.
LADEN, SAUGEN, PARKEN = 0.0, 1.0, 2.0
TEXTS = {LADEN: "charging", SAUGEN: "cleaning", PARKEN: "parked"}


def _ts(month: int, day: int, hour: int = 12) -> float:
    return datetime(2026, month, day, hour, tzinfo=TZ).timestamp()


#: Der Februar ist leer: Der nächste archivierte Monat nach dem Januar ist der März.
CHANGES = [
    (_ts(1, 5), LADEN), (_ts(1, 20), SAUGEN), (_ts(1, 25), PARKEN), (_ts(1, 31, 20), SAUGEN),
    (_ts(3, 3), LADEN), (_ts(3, 28), PARKEN),
    (_ts(4, 2), SAUGEN), (_ts(4, 10), LADEN),
]
MARCH_FIRST_CHANGE = _ts(3, 3) - _ts(3, 1, 0)


@pytest.fixture
def index(tmp_path: Path):
    built = Index(tmp_path / "index.sqlite")
    service = IngestionService(tmp_path, built, TZ)
    # Legt Entität und Zuordnung an; die Werte selbst schreibt _archive().
    for minute, (_idx, text) in enumerate(sorted(TEXTS.items())):
        service.ingest(IngestEvent(
            event_id=uuid.uuid4().hex, entity_id=ENTITY, domain="sensor", ts=_ts(6, 1) + minute * 60, value=None, state=text,
        ))
    assert built.get_entity(ENTITY)["aggregation_type"] == "state"
    assert {row["idx"]: row["text"] for row in built.get_state_map(ENTITY)} == TEXTS
    yield built
    built.close()


def _archive(data_dir: Path, index: Index, rows: list[tuple[float, float]]) -> None:
    for row in rows:
        hotbuffer.append_many(data_dir, ENTITY, [row], TZ)
    index.set_first_ts_and_add_rows(ENTITY, rows[0][0], len(rows))
    rotate_all_stale(data_dir, index, TZ, NOW)


@pytest.fixture
def archived(tmp_path: Path, index: Index):
    _archive(tmp_path, index, CHANGES)
    return tmp_path, index


def _rollups(data_dir: Path) -> dict[str, list[dict]]:
    return {
        level: sorted(
            ds.dataset(rollup.rollup_path(data_dir, ENTITY, level)).to_table().to_pylist(),
            key=lambda row: (row["bucket_start"], row["idx"]),
        )
        for level in ("stunde", "monat")
    }


def _month(data_dir: Path, month: int) -> dict[float, tuple[float, int]]:
    return {
        row["idx"]: (row["seconds"], row["entries"]) for row in _rollups(data_dir)["monat"] if row["bucket_start"] == _ts(month, 1, 0)
    }


def _assert_like_a_full_rebuild(data_dir: Path, index: Index) -> None:
    patched = _rollups(data_dir)
    rollup.rebuild_entity_rollups(data_dir, ENTITY, "state", TZ, index=index)
    assert patched == _rollups(data_dir)


def test_purging_the_last_change_of_a_month_updates_the_next_one(archived) -> None:
    data_dir, index = archived
    assert _month(data_dir, 3)[SAUGEN] == pytest.approx((MARCH_FIRST_CHANGE, 0))
    cleanup.soft_delete(index, ENTITY, [_ts(1, 31, 20)], deleted_at=time.time())
    cleanup.purge_archived_months(data_dir, index, TZ, NOW)
    march = _month(data_dir, 3)
    assert SAUGEN not in march
    assert march[PARKEN][0] == pytest.approx(MARCH_FIRST_CHANGE + _ts(4, 1, 0) - _ts(3, 28))
    _assert_like_a_full_rebuild(data_dir, index)


def test_purging_a_whole_month_updates_the_next_one(archived) -> None:
    data_dir, index = archived
    cleanup.soft_delete(index, ENTITY, [_ts(3, 3), _ts(3, 28)], deleted_at=time.time())
    cleanup.purge_archived_months(data_dir, index, TZ, NOW)
    # Im März gilt jetzt weiter der Zustand vom Januar, also auch Anfang April; sein „Saugen“ am 2.4. ist kein Beginn mehr.
    april = _month(data_dir, 4)
    assert PARKEN not in april
    assert april[SAUGEN] == pytest.approx((_ts(4, 10) - _ts(4, 1, 0), 0))
    _assert_like_a_full_rebuild(data_dir, index)


def test_correcting_the_last_state_of_a_month_updates_the_next_one(archived) -> None:
    data_dir, index = archived
    assert cleanup.correct_raw_value(data_dir, index, ENTITY, _ts(1, 31, 20), SAUGEN, LADEN, TZ, NOW)
    march = _month(data_dir, 3)
    assert SAUGEN not in march
    # Laden lief schon: Die Meldung am 3.3. ist kein neuer Beginn.
    assert march[LADEN] == pytest.approx((_ts(3, 28) - _ts(3, 1, 0), 0))
    _assert_like_a_full_rebuild(data_dir, index)


def test_adding_a_state_at_the_end_of_a_month_updates_the_next_one(archived) -> None:
    data_dir, index = archived
    cleanup.add_raw_value(data_dir, index, ENTITY, _ts(1, 31, 22), PARKEN, TZ, NOW)
    assert SAUGEN not in _month(data_dir, 3)
    _assert_like_a_full_rebuild(data_dir, index)


def test_a_late_state_for_an_archived_month_updates_the_next_one(archived) -> None:
    data_dir, index = archived
    hotbuffer.append_many(data_dir, ENTITY, [(_ts(1, 31, 22), PARKEN)], TZ)
    rotate_all_stale(data_dir, index, TZ, NOW)
    assert SAUGEN not in _month(data_dir, 3)
    _assert_like_a_full_rebuild(data_dir, index)


def test_a_late_state_for_a_month_without_archive_updates_the_next_one(archived) -> None:
    data_dir, index = archived
    hotbuffer.append_many(data_dir, ENTITY, [(_ts(2, 14), PARKEN)], TZ)
    rotate_all_stale(data_dir, index, TZ, NOW)
    assert SAUGEN not in _month(data_dir, 3)
    _assert_like_a_full_rebuild(data_dir, index)


def test_the_evaluations_show_the_corrected_state(archived) -> None:
    data_dir, index = archived
    cleanup.correct_raw_value(data_dir, index, ENTITY, _ts(1, 31, 20), SAUGEN, PARKEN, TZ, NOW)
    points = query.query_state_shares(data_dir, index, ENTITY, "year", TZ, NOW)["points"]
    march = next(point for point in points if point["ts"] == _ts(3, 1, 0))
    assert {idx for idx, _seconds, _begins in march["states"]} == {LADEN, PARKEN}
    hours = query.query_state_hours(
        data_dir, index, ENTITY, datetime(2026, 3, 1, tzinfo=TZ), datetime(2026, 3, 2, tzinfo=TZ), TZ, NOW,
    )
    assert len(hours) == 24
    assert all(states == {PARKEN: HOUR} for states in hours.values())


def test_a_crash_before_the_next_month_was_updated_is_repaired_at_start(archived, monkeypatch) -> None:
    data_dir, index = archived

    def crash(*_args, **_kwargs):
        raise RuntimeError("Absturz")

    with monkeypatch.context() as patch:
        patch.setattr(rollup, "_replace_following_month", crash)
        with pytest.raises(RuntimeError):
            cleanup.correct_raw_value(data_dir, index, ENTITY, _ts(1, 31, 20), SAUGEN, PARKEN, TZ, NOW)
    assert SAUGEN in _month(data_dir, 3)
    assert rollup.repair_pending(data_dir, index, TZ) == 1
    assert SAUGEN not in _month(data_dir, 3)
    _assert_like_a_full_rebuild(data_dir, index)


def test_a_change_that_keeps_the_last_state_leaves_the_next_month_alone(archived, monkeypatch) -> None:
    data_dir, index = archived
    replaced = []
    original = rollup.replace_month
    monkeypatch.setattr(rollup, "replace_month", lambda *a, **k: replaced.append(a[4:6]) or original(*a, **k))
    assert cleanup.correct_raw_value(data_dir, index, ENTITY, _ts(1, 20), SAUGEN, PARKEN, TZ, NOW)
    assert replaced == [(2026, 1)]


def test_importing_earlier_months_rebuilds_once(tmp_path: Path, index: Index, monkeypatch) -> None:
    """Der Import baut Zustände am Ende ganz neu auf; den Folgemonat vorher einzeln zu rechnen wäre doppelte Arbeit."""
    _archive(tmp_path, index, [row for row in CHANGES if row[0] >= _ts(3, 1, 0)])
    assert SAUGEN not in _month(tmp_path, 3)
    replaced = []
    original = rollup.replace_month
    monkeypatch.setattr(rollup, "replace_month", lambda *a, **k: replaced.append(a[4:6]) or original(*a, **k))
    earlier = [row for row in CHANGES if row[0] < _ts(2, 1, 0)]
    symcon_import.import_rows(tmp_path, index, earlier, ENTITY, TZ, accepts_state=True)
    assert replaced == []
    assert _month(tmp_path, 3)[SAUGEN] == pytest.approx((MARCH_FIRST_CHANGE, 0))
    _assert_like_a_full_rebuild(tmp_path, index)
