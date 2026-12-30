"""Zählerstand zu einem Stichtag (Roadmap 1.110).

Am Monatswechsel liegt der Vormonat oft noch im Hot Buffer. ``_boundary_point`` suchte dort nur für den Monat des
Stichtags selbst und sonst im Archiv: Am Neujahrsmorgen fehlte so der Stand vom Jahresende, oder es kam ein älterer."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.storage import hotbuffer, meter_reading, query
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.zaehler"
NOW = datetime(2027, 1, 5, 12, 0, tzinfo=TZ)


def _ts(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> float:
    return datetime(year, month, day, hour, minute, tzinfo=TZ).timestamp()


def _index(tmp_path: Path) -> Index:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "total_increasing", "kWh")
    return index


def _hot(tmp_path: Path, *rows: tuple[float, float]) -> None:
    for ts, value in rows:
        hotbuffer.append(tmp_path, ENTITY, ts, value, TZ)


def _archive(tmp_path: Path, month: str, *rows: tuple[float, float], extremes: bool = False) -> None:
    directory = tmp_path / "archive" / ENTITY
    directory.mkdir(parents=True, exist_ok=True)
    columns = {"ts": [ts for ts, _ in rows], "value": [value for _, value in rows]}
    if extremes:
        columns["min_value"] = columns["value"]
        columns["max_value"] = columns["value"]
    pq.write_table(pa.table(columns), directory / f"{month}.parquet")


def test_new_year_reading_comes_from_the_december_that_is_not_rotated_yet(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _archive(tmp_path, "2026-11", (_ts(2026, 11, 30, 23), 900.0))
    _hot(tmp_path, (_ts(2026, 12, 31, 23, 50), 1000.0), (_ts(2027, 1, 1, 0, 10), 1001.0))

    assert query._boundary_point(tmp_path, ENTITY, _ts(2027, 1, 1), TZ, index=index) == (_ts(2026, 12, 31, 23, 50), 1000.0)
    index.close()


def test_a_stale_month_without_any_archive_is_found(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _hot(tmp_path, (_ts(2026, 12, 31, 23, 50), 1000.0))

    assert query._boundary_point(tmp_path, ENTITY, _ts(2027, 1, 1), TZ, index=index) == (_ts(2026, 12, 31, 23, 50), 1000.0)
    index.close()


def test_a_marked_value_in_the_stale_month_is_skipped(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _hot(tmp_path, (_ts(2026, 12, 30, 12), 998.0), (_ts(2026, 12, 31, 12), 99999.0))
    index.mark_deleted(ENTITY, [_ts(2026, 12, 31, 12)])

    assert query._boundary_point(tmp_path, ENTITY, _ts(2027, 1, 1), TZ, index=index) == (_ts(2026, 12, 30, 12), 998.0)
    index.close()


def test_archive_wins_over_the_hot_file_of_an_interrupted_rotation(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _archive(tmp_path, "2026-12", (_ts(2026, 12, 31, 12), 1000.0))
    _hot(tmp_path, (_ts(2026, 12, 31, 12), 5.0))

    assert query._boundary_point(tmp_path, ENTITY, _ts(2027, 1, 1), TZ, index=index) == (_ts(2026, 12, 31, 12), 1000.0)
    index.close()


def test_reading_shortly_before_the_date_has_no_next_value(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _hot(tmp_path, (_ts(2026, 12, 31, 23, 59), 1000.0), (_ts(2027, 1, 2, 8), 1010.0))

    reading = meter_reading.reading_at(tmp_path, index, ENTITY, meter_reading.end_of_day(date(2026, 12, 31), TZ), TZ, now=NOW)

    assert reading == meter_reading.Reading(_ts(2026, 12, 31, 23, 59), 1000.0, None, None)
    index.close()


def test_old_reading_also_names_the_next_value(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _hot(tmp_path, (_ts(2026, 12, 31, 12), 1000.0), (_ts(2027, 1, 2, 8), 1010.0))

    reading = meter_reading.reading_at(tmp_path, index, ENTITY, _ts(2027, 1, 1), TZ, now=NOW)

    assert reading == meter_reading.Reading(_ts(2026, 12, 31, 12), 1000.0, _ts(2027, 1, 2, 8), 1010.0)
    index.close()


def test_old_reading_without_any_later_value(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _hot(tmp_path, (_ts(2026, 12, 31, 12), 1000.0))

    reading = meter_reading.reading_at(tmp_path, index, ENTITY, _ts(2027, 1, 1), TZ, now=NOW)

    assert reading == meter_reading.Reading(_ts(2026, 12, 31, 12), 1000.0, None, None)
    index.close()


def test_reading_from_a_compacted_month(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _archive(tmp_path, "2026-03", (_ts(2026, 3, 31, 23), 500.0), (_ts(2026, 4, 1, 0), 501.0), extremes=True)

    reading = meter_reading.reading_at(tmp_path, index, ENTITY, _ts(2026, 4, 1), TZ, now=NOW)

    assert (reading.ts, reading.value) == (_ts(2026, 3, 31, 23), 500.0)
    index.close()


def test_no_reading_before_the_first_value(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _hot(tmp_path, (_ts(2027, 1, 2), 1000.0))

    assert meter_reading.reading_at(tmp_path, index, ENTITY, _ts(2027, 1, 1), TZ, now=NOW) is None
    index.close()


def test_end_of_day_is_the_next_local_midnight_across_the_time_change() -> None:
    assert meter_reading.end_of_day(date(2026, 3, 29), TZ) - _ts(2026, 3, 29) == 23 * 3600
    assert meter_reading.end_of_day(date(2026, 10, 25), TZ) - _ts(2026, 10, 25) == 25 * 3600
    assert meter_reading.end_of_day(date(2026, 12, 31), TZ) == _ts(2027, 1, 1)


def test_a_later_value_in_the_hot_file_of_an_archived_month_counts(tmp_path: Path) -> None:
    """Nachgetragene Ablesung nach der Rotation: Sie liegt bis zur nächsten Rotation nur in einer neuen Hot-Datei."""
    index = _index(tmp_path)
    _archive(tmp_path, "2026-12", (_ts(2026, 12, 31, 12), 1000.0))
    _hot(tmp_path, (_ts(2026, 12, 31, 23, 59), 1001.0))

    assert query._boundary_point(tmp_path, ENTITY, _ts(2027, 1, 1), TZ, index=index) == (_ts(2026, 12, 31, 23, 59), 1001.0)
    index.close()


def test_an_older_late_value_does_not_hide_the_archive_within_the_month(tmp_path: Path) -> None:
    index = _index(tmp_path)
    _archive(tmp_path, "2026-12", (_ts(2026, 12, 31, 12), 1000.0))
    _hot(tmp_path, (_ts(2026, 12, 10), 950.0))

    assert query._boundary_point(tmp_path, ENTITY, _ts(2026, 12, 31, 18), TZ, index=index) == (_ts(2026, 12, 31, 12), 1000.0)
    index.close()


@pytest.mark.parametrize("vanishes_while_reading", [False, True])
def test_a_rotation_during_the_lookup_still_finds_the_month(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vanishes_while_reading: bool,
) -> None:
    index = _index(tmp_path)
    _archive(tmp_path, "2026-11", (_ts(2026, 11, 30, 23), 900.0))
    _hot(tmp_path, (_ts(2026, 12, 31, 23, 50), 1000.0))
    original = query._last_hot_point

    def rotate_first(hot_file: Path, *args):
        if hot_file.stem.endswith("2026-12") and hot_file.exists():
            _archive(tmp_path, "2026-12", (_ts(2026, 12, 31, 23, 50), 1000.0))
            hot_file.unlink()
            if vanishes_while_reading:
                raise FileNotFoundError(hot_file)
        return original(hot_file, *args)

    monkeypatch.setattr(query, "_last_hot_point", rotate_first)

    assert query._boundary_point(tmp_path, ENTITY, _ts(2027, 1, 1), TZ, index=index) == (_ts(2026, 12, 31, 23, 50), 1000.0)
    index.close()
