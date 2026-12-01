"""Code-Review 2026-11-30, S11: Ein noch nicht rotierter Vormonat (Hot-Datei) gehört zum Verlauf.

``iter_raw_rows`` las für jeden Monat außer dem laufenden nur das Archiv und übersprang einen Vormonat, dessen
Hot-Datei noch nicht rotiert war (typisch in den ersten Tagen eines Monats). Die Migration übernahm ihn deshalb nicht
und „Quelle löschen“ vernichtete ihn."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from app.storage import cleanup, entity_migration, hotbuffer
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")


def _previous_month_ts(day: int, hour: int = 12) -> float:
    first = datetime.now(TZ).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_month = first - timedelta(days=1)
    return datetime(last_month.year, last_month.month, day, hour, tzinfo=TZ).timestamp()


def _entity(index: Index, entity_id: str, state_class: str = "measurement") -> None:
    index.get_or_create_entity(entity_id, "sensor", state_class, "°C")


def test_iter_raw_rows_reads_a_previous_month_that_is_still_in_the_hot_buffer(tmp_path: Path) -> None:
    index = Index(tmp_path / "index.sqlite")
    _entity(index, "sensor.alt")
    for day, value in ((3, 10.0), (4, 11.0), (28, 12.0)):
        hotbuffer.append(tmp_path, "sensor.alt", _previous_month_ts(day), value, TZ)
    rows = list(cleanup.iter_raw_rows(tmp_path, index, "sensor.alt", _previous_month_ts(1, 0), _previous_month_ts(28) + 1, TZ))
    assert [value for _ts, value in rows] == [10.0, 11.0, 12.0]
    index.close()


def test_an_archive_wins_when_both_exist_and_nothing_is_counted_twice(tmp_path: Path) -> None:
    """Unterbrochene Rotation: Archiv geschrieben, Hot-Datei noch da — dieselben Zeilen dürfen nicht doppelt kommen."""
    index = Index(tmp_path / "index.sqlite")
    _entity(index, "sensor.doppelt")
    stamps = [_previous_month_ts(5), _previous_month_ts(6)]
    for ts, value in zip(stamps, (1.0, 2.0), strict=True):
        hotbuffer.append(tmp_path, "sensor.doppelt", ts, value, TZ)
    archive = tmp_path / "archive" / "sensor.doppelt"
    archive.mkdir(parents=True)
    label = datetime.fromtimestamp(stamps[0], TZ).strftime("%Y-%m")
    pq.write_table(pa.table({"ts": stamps, "value": [1.0, 2.0]}), archive / f"{label}.parquet")
    rows = list(cleanup.iter_raw_rows(tmp_path, index, "sensor.doppelt", stamps[0] - 1, stamps[1] + 1, TZ))
    assert [value for _ts, value in rows] == [1.0, 2.0]
    index.close()


def test_migration_with_delete_keeps_a_previous_month_that_was_not_rotated_yet(tmp_path: Path) -> None:
    index = Index(tmp_path / "index.sqlite")
    _entity(index, "sensor.quelle")
    _entity(index, "sensor.ziel")
    for day, value in ((3, 10.0), (4, 11.0)):
        ts = _previous_month_ts(day)
        hotbuffer.append(tmp_path, "sensor.quelle", ts, value, TZ)
        index.record_write("sensor.quelle", ts, value)
    result = entity_migration.execute_migration(
        tmp_path, index, "sensor.quelle", "sensor.ziel", TZ, post_action="delete",
    )
    assert result.rows_transferred == 2
    assert index.get_entity("sensor.quelle") is None
    rows = list(cleanup.iter_raw_rows(
        tmp_path, index, "sensor.ziel", _previous_month_ts(1, 0), _previous_month_ts(28) + 1, TZ,
    ))
    assert [value for _ts, value in rows] == [10.0, 11.0]
    index.close()
