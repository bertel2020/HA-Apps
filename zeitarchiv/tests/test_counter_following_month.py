"""Ändert sich der letzte Wert eines archivierten Zählermonats, muss auch der Folgemonat neu gerechnet werden: Sein erster
Zuwachs bezieht sich auf diesen Wert (rollup.following_month_current)."""

from __future__ import annotations

import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.storage import cleanup, rollup
from app.storage.hotbuffer import append
from app.storage.index import Index
from app.storage.rotate import rotate_all_stale

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=TZ)
ENTITY = "sensor.pytest_folgemonat"


def _ts(year: int, month: int, day: int, hour: int = 12) -> float:
    return datetime(year, month, day, hour, tzinfo=TZ).timestamp()


@pytest.fixture(params=["total", "total_increasing"])
def store(tmp_path, request):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", request.param, "kWh")
    index.set_entity_hourly_rollup(ENTITY, True)
    rows = [
        (_ts(2025, 12, 10), 1000.0), (_ts(2025, 12, 31, 23), 1010.0),
        (_ts(2026, 1, 1, 8), 1012.0), (_ts(2026, 1, 20), 1030.0),
        (_ts(2026, 3, 5), 1050.0),
    ]
    for ts, value in rows:
        append(tmp_path, ENTITY, ts, value, TZ)
    index.set_first_ts_and_add_rows(ENTITY, rows[0][0], len(rows))
    rotate_all_stale(tmp_path, index, TZ, NOW)
    yield tmp_path, index
    index.close()


def _rows(data_dir, level: str) -> dict[str, float]:
    import pyarrow.dataset as ds

    path = rollup.rollup_path(data_dir, ENTITY, level)
    if not path.exists():
        return {}
    table = ds.dataset(path).to_table()
    return {
        datetime.fromtimestamp(start, TZ).strftime("%Y-%m-%d %H"): value
        for start, value in zip(table.column("bucket_start").to_pylist(), table.column("value").to_pylist())
    }


def _all_levels(data_dir) -> dict[str, dict[str, float]]:
    return {level: _rows(data_dir, level) for level in ("stunde", "tag", "monat", "jahr")}


def _assert_like_a_full_rebuild(data_dir, index) -> None:
    patched = _all_levels(data_dir)
    rollup.rebuild_entity_rollups(data_dir, ENTITY, "counter", TZ, hourly_rollup=True, index=index)
    rebuilt = _all_levels(data_dir)
    for level, rows in rebuilt.items():
        assert patched[level] == pytest.approx(rows), level


def test_correcting_the_last_value_of_a_month_updates_the_next_month(store) -> None:
    data_dir, index = store
    assert _rows(data_dir, "monat")["2026-01-01 00"] == pytest.approx(20.0)
    assert cleanup.correct_raw_value(data_dir, index, ENTITY, _ts(2025, 12, 31, 23), 1010.0, 1009.0, TZ)
    assert _rows(data_dir, "monat")["2026-01-01 00"] == pytest.approx(21.0)
    assert _rows(data_dir, "stunde")["2026-01-01 08"] == pytest.approx(3.0)
    _assert_like_a_full_rebuild(data_dir, index)


def test_purging_the_last_value_of_a_month_updates_the_next_month(store) -> None:
    data_dir, index = store
    cleanup.soft_delete(index, ENTITY, [_ts(2025, 12, 31, 23)], deleted_at=time.time())
    cleanup.purge_archived_months(data_dir, index, TZ, NOW)
    assert _rows(data_dir, "monat")["2026-01-01 00"] == pytest.approx(30.0)
    _assert_like_a_full_rebuild(data_dir, index)


def test_purging_a_whole_month_updates_the_next_one_after_a_pause(store) -> None:
    data_dir, index = store
    cleanup.soft_delete(index, ENTITY, [_ts(2026, 1, 1, 8), _ts(2026, 1, 20)], deleted_at=time.time())
    cleanup.purge_archived_months(data_dir, index, TZ, NOW)
    # Der Januar ist weg; der März zählt jetzt seit dem letzten Wert des Dezembers.
    assert _rows(data_dir, "monat")["2026-03-01 00"] == pytest.approx(40.0)
    _assert_like_a_full_rebuild(data_dir, index)


def test_adding_a_later_value_updates_the_next_month(store) -> None:
    data_dir, index = store
    cleanup.add_raw_value(data_dir, index, ENTITY, _ts(2026, 1, 31), 1040.0, TZ, now=NOW)
    assert _rows(data_dir, "monat")["2026-03-01 00"] == pytest.approx(10.0)
    _assert_like_a_full_rebuild(data_dir, index)


def test_an_interrupted_edit_also_updates_the_next_month_on_start(store, monkeypatch) -> None:
    data_dir, index = store
    original = rollup.replace_month

    def crash(*_args, **_kwargs):
        raise RuntimeError("Absturz")

    monkeypatch.setattr(rollup, "replace_month", crash)
    with pytest.raises(RuntimeError):
        cleanup.correct_raw_value(data_dir, index, ENTITY, _ts(2025, 12, 31, 23), 1010.0, 1009.0, TZ)
    monkeypatch.setattr(rollup, "replace_month", original)
    assert rollup.repair_pending(data_dir, index, TZ) == 1
    assert _rows(data_dir, "monat")["2026-01-01 00"] == pytest.approx(21.0)
    _assert_like_a_full_rebuild(data_dir, index)


def test_an_edit_in_the_middle_leaves_the_next_month_alone(store, monkeypatch) -> None:
    data_dir, index = store
    calls: list[tuple[int, int]] = []
    original = rollup.replace_month

    def record(data_dir, entity_id, aggregation_type, table, year, month, *args, **kwargs):
        calls.append((year, month))
        return original(data_dir, entity_id, aggregation_type, table, year, month, *args, **kwargs)

    monkeypatch.setattr(rollup, "replace_month", record)
    cleanup.correct_raw_value(data_dir, index, ENTITY, _ts(2025, 12, 10), 1000.0, 1001.0, TZ)
    assert calls == [(2025, 12)]


def test_a_later_edit_does_not_swallow_an_open_repair(store, monkeypatch) -> None:
    """Der liegengebliebene Marker bleibt, bis repair_pending() auch den Folgemonat nachgeholt hat."""
    data_dir, index = store

    def crash(*_args, **_kwargs):
        raise RuntimeError("Absturz")

    with monkeypatch.context() as patch:
        patch.setattr(rollup, "_replace_following_month", crash)
        with pytest.raises(RuntimeError):
            cleanup.correct_raw_value(data_dir, index, ENTITY, _ts(2025, 12, 31, 23), 1010.0, 1009.0, TZ)
    assert cleanup.correct_raw_value(data_dir, index, ENTITY, _ts(2025, 12, 10), 1000.0, 1001.0, TZ)
    assert rollup.repair_pending(data_dir, index, TZ) == 1
    assert _rows(data_dir, "monat")["2026-01-01 00"] == pytest.approx(21.0)
    _assert_like_a_full_rebuild(data_dir, index)
