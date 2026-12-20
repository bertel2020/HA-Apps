"""Schutz des Speicherindex vor unsinnigen Zeitstempeln (HA-Zeitarchiv#20, HA-Apps#72): Reconcile ignoriert sie in
Archivdateien und heilt einen bereits gespeicherten Wert; die Index-Schreiber übernehmen sie nicht."""

from __future__ import annotations

import signal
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
    # Ohne Schutz läuft die Bucket-Schleife bei Schalter und Zustand praktisch endlos: lieber ein Fehlschlag als ein
    # hängender Testlauf.
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError("Rollup hängt")))
    signal.alarm(30)
    try:
        rollup.append_completed_month(tmp_path, "sensor.t", aggregation_type, table, 2024, 1, TZ)
    finally:
        signal.alarm(0)
    month = rollup.read_rollup_table(rollup.rollup_path(tmp_path, "sensor.t", "monat"))
    assert month.num_rows >= 1
    assert max(month.column("bucket_start").to_pylist()) < 4_102_444_800.0


def test_a_manually_added_row_before_2000_is_refused(client) -> None:
    from app.main import index

    index.get_or_create_entity("sensor.pytest_ts_floor", "sensor", "measurement", "W", "Test")
    try:
        response = client.post(
            "/entities/sensor.pytest_ts_floor/rows/add", json={"ts": 1000.0, "value": 1.0},
        )
        assert response.status_code == 400
    finally:
        index.delete_entity("sensor.pytest_ts_floor")


def test_the_remaining_displays_survive_an_implausible_first_ts(index) -> None:
    from datetime import datetime

    from app import cleanup_stats
    from app.storage import query, restore_selective

    now = datetime(2026, 12, 20, 12, 0, tzinfo=TZ)
    start, end = cleanup_stats.rows_window("all", 0, now, HUGE, TZ)
    assert (start, end) == (now, now)
    assert restore_selective._fmt_month(HUGE, TZ) == "—"  # noqa: SLF001
    with index._conn:  # noqa: SLF001
        index._conn.execute("UPDATE entities SET first_ts = ? WHERE entity_id = 'sensor.t'", (HUGE,))  # noqa: SLF001
    assert query.query_previous_years(Path("."), index, "sensor.t", TZ, now, offset=0, years=0) == []


def test_the_boundary_point_before_a_month_skips_an_implausible_row(tmp_path) -> None:
    from app.storage import rollup

    _archive(tmp_path, [GOOD_FIRST, GOOD_LAST, HUGE])
    point = rollup.last_point_before_month(tmp_path, "sensor.t", 2024, 2)
    assert point is not None and point[0] == GOOD_LAST


def test_the_archive_warning_names_the_file(tmp_path, index, caplog) -> None:
    _archive(tmp_path, [GOOD_FIRST, HUGE], statistics=False)
    with caplog.at_level("WARNING"):
        reconcile.audit_storage_metadata(tmp_path, index, TZ, repair=True)
    assert "event=archive_implausible_ts file=sensor.t/2024-01.parquet rows=1" in caplog.text
