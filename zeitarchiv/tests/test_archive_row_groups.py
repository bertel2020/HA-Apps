"""Archivdateien werden in kleinen Zeilengruppen geschrieben, damit ein Zoom nur berührte Gruppen liest."""

from __future__ import annotations

import re
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from _paths import APP
from app import limits
from app.storage import cleanup
from app.storage.atomic import write_archive_table



def _table(rows: int) -> pa.Table:
    return pa.table({"ts": pa.array([1000.0 + i for i in range(rows)], pa.float64()),
                     "value": pa.array([float(i % 7) for i in range(rows)], pa.float64())})


def test_the_archive_writer_splits_into_row_groups(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(limits, "ARCHIVE_ROW_GROUP_ROWS", 100)
    path = tmp_path / "2026-12.parquet"
    write_archive_table(_table(450), path)
    metadata = pq.ParquetFile(path).metadata
    assert metadata.num_row_groups == 5 and metadata.num_rows == 450
    assert pq.read_table(path).equals(_table(450)), "Inhalt und Reihenfolge bleiben unverändert"


def test_the_default_group_size_is_small_enough_for_a_second_interval_month() -> None:
    assert 10_000 <= limits.ARCHIVE_ROW_GROUP_ROWS <= 100_000


def test_a_window_read_touches_only_the_overlapping_groups(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(limits, "ARCHIVE_ROW_GROUP_ROWS", 100)
    path = tmp_path / "2026-12.parquet"
    write_archive_table(_table(1000), path)
    read = []
    original = pq.ParquetFile.read_row_groups
    monkeypatch.setattr(pq.ParquetFile, "read_row_groups", lambda self, groups, *a, **k: (read.append(list(groups)), original(self, groups, *a, **k))[1])
    rows = list(cleanup._archive_batches(path, 1450.0, 1460.0, False)[0])
    assert len(rows) == 10 and rows[0][0] == 1450.0
    assert read == [[4]], "nur die Gruppe mit ts 1400-1499"


def test_every_archive_writer_goes_through_the_shared_helper() -> None:
    """Ein direkter pq.write_table außerhalb von atomic.py und rollup.py würde wieder eine Riesen-Gruppe schreiben."""
    offenders = []
    for path in APP.rglob("*.py"):
        if path.name in {"atomic.py", "rollup.py"}:
            continue
        if re.search(r"\bpq\.write_table\(", path.read_text(encoding="utf-8")):
            offenders.append(path.name)
    assert offenders == []
