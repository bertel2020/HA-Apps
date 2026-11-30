"""Archivmonate stehen nach der Rotation zeitlich sortiert (app/storage/rotate.py, iter_raw_rows).

Die Hot-CSV ist nicht immer chronologisch (nachgetragene Werte, Importe in den laufenden Monat). Das Archiv wird
sortiert geschrieben; ältere, unsortierte Archive liest iter_raw_rows sortiert und ein Reparaturlauf schreibt sie neu."""

from __future__ import annotations

import datetime as dt
import shutil
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

try:
    import pyarrow as pa
    import pyarrow.parquet as pq

    from app.storage import cleanup, hotbuffer, rotate
    from app.storage.index import Index

    _PYARROW_AVAILABLE = True
except ImportError:  # pragma: no cover
    _PYARROW_AVAILABLE = False

pytestmark = pytest.mark.skipif(not _PYARROW_AVAILABLE, reason="pyarrow fehlt")

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.zaehler"


def _ts(day: int, hour: int) -> float:
    return dt.datetime(2026, 10, day, hour, tzinfo=TZ).timestamp()


ROWS = [(_ts(1, 6), 100.0), (_ts(1, 12), 110.0), (_ts(1, 18), 120.0), (_ts(1, 9), 105.0), (_ts(1, 15), 115.0)]


@pytest.fixture()
def env():
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-archive-sorted-"))
    index = Index(tmp / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "total_increasing", "kWh")
    yield tmp, index
    index.close()
    shutil.rmtree(tmp, ignore_errors=True)


def _archive_path(tmp: Path) -> Path:
    return tmp / "archive" / ENTITY / "2026-10.parquet"


def _rotate_unsorted(tmp: Path, index) -> None:
    for ts, value in ROWS:
        hotbuffer.append(tmp, ENTITY, ts, value, TZ)
        index.record_write(ENTITY, ts)
    rotate.rotate_month_file(hotbuffer.hot_path(tmp, ENTITY, ROWS[0][0], TZ), tmp, ENTITY, index, TZ)


def _file_ts(tmp: Path) -> list[float]:
    return pq.read_table(_archive_path(tmp)).column("ts").to_pylist()


def _read(tmp, index):
    return list(cleanup.iter_raw_rows(
        tmp, index, ENTITY, _ts(1, 0), _ts(2, 0), TZ, now=dt.datetime(2026, 11, 15, tzinfo=TZ)
    ))


def test_rotation_writes_archive_sorted(env):
    tmp, index = env
    _rotate_unsorted(tmp, index)
    assert _file_ts(tmp) == sorted(ts for ts, _ in ROWS)


def test_iter_raw_rows_sorts_legacy_unsorted_archive(env):
    tmp, index = env
    _archive_path(tmp).parent.mkdir(parents=True)
    pq.write_table(pa.table({"ts": [t for t, _ in ROWS], "value": [v for _, v in ROWS]}), _archive_path(tmp))
    assert [ts for ts, _ in _read(tmp, index)] == sorted(ts for ts, _ in ROWS)


def test_repair_rewrites_unsorted_archive_only(env):
    tmp, index = env
    _archive_path(tmp).parent.mkdir(parents=True)
    pq.write_table(pa.table({"ts": [t for t, _ in ROWS], "value": [v for _, v in ROWS]}), _archive_path(tmp))
    assert rotate.repair_unsorted_archives(tmp, index, [ENTITY]) == 1
    assert _file_ts(tmp) == sorted(ts for ts, _ in ROWS)
    assert sorted(pq.read_table(_archive_path(tmp)).column("value").to_pylist()) == sorted(v for _, v in ROWS)
    assert rotate.repair_unsorted_archives(tmp, index, [ENTITY]) == 0
