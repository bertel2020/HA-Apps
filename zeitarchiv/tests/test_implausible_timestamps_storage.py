"""Schutz des Speicherindex vor unsinnigen Zeitstempeln (HA-Zeitarchiv#20, HA-Apps#72): Reconcile ignoriert sie in
Archivdateien und heilt einen bereits gespeicherten Wert; die Index-Schreiber übernehmen sie nicht."""

from __future__ import annotations

from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.storage import reconcile
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
HUGE = 1.796e16
GOOD_FIRST, GOOD_LAST = 1_704_067_200.0, 1_704_067_260.0


@pytest.fixture
def index(tmp_path: Path):
    idx = Index(tmp_path / "index.sqlite")
    idx.get_or_create_entity("sensor.t", "sensor", "measurement", "W", "Test")
    yield idx
    idx.close()


def _archive(tmp_path: Path, timestamps: list[float], *, statistics: bool = True) -> None:
    folder = tmp_path / "archive" / "sensor.t"
    folder.mkdir(parents=True)
    pq.write_table(
        pa.table({"ts": timestamps, "value": [1.0] * len(timestamps)}), folder / "2024-01.parquet",
        write_statistics=statistics,
    )


@pytest.mark.parametrize("statistics", [True, False])
def test_reconcile_ignores_an_implausible_row_in_an_archive_file_and_heals_the_index(tmp_path, index, statistics) -> None:
    _archive(tmp_path, [GOOD_FIRST, GOOD_LAST, HUGE], statistics=statistics)
    with index._conn:  # noqa: SLF001
        index._conn.execute("UPDATE entities SET last_ts = ? WHERE entity_id = 'sensor.t'", (HUGE,))  # noqa: SLF001
    report = reconcile.audit_storage_metadata(tmp_path, index, TZ, repair=True)
    assert report["repaired"] is True
    entity = index.get_entity("sensor.t")
    assert (entity["first_ts"], entity["last_ts"]) == (GOOD_FIRST, GOOD_LAST)


def test_the_index_writers_do_not_take_an_implausible_timestamp(index) -> None:
    index.record_write("sensor.t", GOOD_FIRST, 1.0)
    index.bump_ts_bounds("sensor.t", HUGE, 2.0)
    index.set_first_ts("sensor.t", HUGE)
    index.set_first_ts_and_add_rows("sensor.t", HUGE, 5)
    entity = index.get_entity("sensor.t")
    assert (entity["first_ts"], entity["last_ts"]) == (GOOD_FIRST, GOOD_FIRST)
    assert entity["row_count"] == 6  # die Zeilen zählen trotzdem


def test_replace_entity_storage_stats_keeps_the_old_bounds_for_an_implausible_value(index) -> None:
    index.record_write("sensor.t", GOOD_FIRST, 1.0)
    index.replace_entity_storage_stats([{
        "entity_id": "sensor.t", "actual_row_count": 3, "actual_size_bytes": 9,
        "actual_first_ts": HUGE, "actual_last_ts": HUGE,
    }])
    entity = index.get_entity("sensor.t")
    assert (entity["first_ts"], entity["last_ts"], entity["row_count"]) == (GOOD_FIRST, GOOD_FIRST, 3)
    index.replace_entity_storage_stats([{
        "entity_id": "sensor.t", "actual_row_count": 0, "actual_size_bytes": 0,
        "actual_first_ts": None, "actual_last_ts": None,
    }])
    assert index.get_entity("sensor.t")["first_ts"] is None  # NULL (keine Daten) bleibt erlaubt


def test_reconcile_logs_an_implausible_index_bound_and_heals_it(tmp_path, index, caplog) -> None:
    _archive(tmp_path, [GOOD_FIRST, GOOD_LAST])
    with index._conn:  # noqa: SLF001
        index._conn.execute("UPDATE entities SET last_ts = ? WHERE entity_id = 'sensor.t'", (HUGE,))  # noqa: SLF001
    with caplog.at_level("WARNING"):
        reconcile.audit_storage_metadata(tmp_path, index, TZ, repair=True)
    assert "event=index_implausible_ts entity=sensor.t fields=last_ts" in caplog.text
    assert index.get_entity("sensor.t")["last_ts"] == GOOD_LAST
    caplog.clear()
    with caplog.at_level("WARNING"):
        reconcile.audit_storage_metadata(tmp_path, index, TZ, repair=True)
    assert "index_implausible_ts" not in caplog.text


@pytest.mark.parametrize("aggregation_type", ["standard", "counter", "switch", "state"])
def test_the_rollup_ignores_an_implausible_row_in_a_month_file(tmp_path, aggregation_type) -> None:
    """Ohne Schutz scheiterte der Zähler an ``fromtimestamp``, Schalter und Zustand liefen bis ins Jahr 569 Millionen."""
    from app.storage import rollup

    table = pa.table({"ts": [GOOD_FIRST + 3600, GOOD_FIRST + 7200, HUGE], "value": [1.0, 2.0, 3.0]})
    rollup.append_completed_month(tmp_path, "sensor.t", aggregation_type, table, 2024, 1, TZ)
    month = rollup.read_rollup_table(rollup.rollup_path(tmp_path, "sensor.t", "monat"))
    assert month.num_rows >= 1
    assert max(month.column("bucket_start").to_pylist()) < 4_102_444_800.0
