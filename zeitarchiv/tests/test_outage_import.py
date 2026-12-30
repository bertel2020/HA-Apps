"""Importierte Werte in einem gemeldeten Ausfall erscheinen im Verlauf (HA-Zeitarchiv, Issue 25).

Die Mittelwerte nach Dauer lassen einen Ausfall aus. Wurde er per Import gefüllt, blieb der Verlauf ein einziger Punkt,
obwohl „Werte bearbeiten“ alle Werte zeigte."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app import heartbeat_auto
from app.storage import cleanup, entity_migration, outage_trim, query, rollup
from app.storage.index import Index
from app.storage.ingestion import IngestEvent, IngestionService
from app.storage.paths import entity_dir
from app.storage.symcon_import import import_rows

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.hof_temperatur"
HOUR = 3600.0


@pytest.fixture()
def index(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "measurement", "°C", "Hof")
    yield index
    index.close()


def _outage(index: Index, start: float, end: float | None) -> None:
    with index._lock, index._conn:
        index._conn.execute("INSERT INTO value_outages VALUES (?, ?, ?)", (ENTITY, start, end))


def _rows(start: float, hours: int) -> list[tuple[float, float]]:
    return [(start + i * HOUR / 4, 4.0 + i % 20 / 10) for i in range(hours * 4)]


# --- Ausfall kürzen ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("end", "hours", "expected"),
    [
        (100, [10, 11, 12], [(0, 10), (24, 100)]),  # der letzte Wert gilt 12 h weiter
        (100, [10, 11, 50, 51], [(0, 10), (23, 50), (63, 100)]),  # Loch über 12 h bleibt Ausfall
        (100, [10, 34], [(0, 10), (22, 34), (46, 100)]),  # Tageswerte
        (30, [0.01, 9, 18], []),  # Reste unter einer Minute entfallen
        (None, [10, 11], [(0, 10), (23, None)]),
        (None, [190, 195], [(0, 190), (195, None)]),  # „jetzt“ ist Stunde 200: nie ein Beginn in der Zukunft
    ],
)
def test_what_remains_of_an_outage(end, hours, expected) -> None:
    outage = outage_trim._Outage(0, None if end is None else end * HOUR, [
        outage_trim._Row(h * HOUR, h * HOUR, 5.0, True) for h in hours
    ])
    rest = [(a / HOUR, None if b is None else b / HOUR) for a, b in outage_trim._remaining(outage, 200 * HOUR)]
    assert rest == pytest.approx(expected) if end is not None else rest == expected


# --- Import -----------------------------------------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(TZ)


def _day_points(tmp_path: Path, index: Index, start: float) -> list[dict]:
    window = datetime.fromtimestamp(start, TZ)
    fine = query.query_series(
        tmp_path, index, ENTITY, "day", TZ, _now(), offset=(window.date() - _now().date()).days,
    )
    return fine["points"]


def _previous_month() -> tuple[int, int]:
    now = _now()
    return (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)


@pytest.fixture()
def day() -> float:
    """Ein Tag im Vormonat: unabhängig vom Datum, an dem der Test läuft, ganz vorbei."""
    return datetime(*_previous_month(), 15, tzinfo=TZ).timestamp()


def test_imported_values_inside_an_outage_are_shown(tmp_path: Path, index: Index, day: float) -> None:
    _outage(index, day - 5 * HOUR, day + 40 * HOUR)
    import_rows(tmp_path, index, _rows(day - 2 * HOUR, 30), ENTITY, TZ)
    points = _day_points(tmp_path, index, day)
    assert len(points) > 200
    assert max(p["value"] for p in points) > min(p["value"] for p in points)


def test_importing_the_same_values_again_repairs_chart_and_rollup(tmp_path: Path, index: Index, day: float) -> None:
    rows = _rows(day, 24)
    import_rows(tmp_path, index, rows, ENTITY, TZ)
    good = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "monat")).to_pylist()
    _outage(index, day - HOUR, day + 30 * HOUR)
    rollup.replace_months_from(tmp_path, ENTITY, day, TZ, index)
    assert len(_day_points(tmp_path, index, day)) <= 1

    import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True)
    assert len(_day_points(tmp_path, index, day)) > 200
    again = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "monat")).to_pylist()
    assert again[0]["min_value"] == good[0]["min_value"] and again[0]["max_value"] == good[0]["max_value"]


# --- Lebenszeichen im Ausfall ----------------------------------------------------------------------------------------


def _heartbeats(tmp_path: Path, index: Index, start: float, hours: range, value: float = 5.0, ids: bool = True) -> None:
    """Archivmonat wie nach der Rotation: ein live empfangener Wert, danach Lebenszeichen, alle mit Event-ID."""
    stamps = [start - HOUR, *(start + h * HOUR + 30 for h in hours)]
    path = entity_dir(tmp_path, "archive", ENTITY) / f"{datetime.fromtimestamp(start, TZ):%Y-%m}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = {"ts": stamps, "value": [value] * len(stamps)}
    if ids:
        columns["event_id"] = [f"e{ts}" for ts in stamps]
    pq.write_table(pa.table(columns), path)
    index.set_first_ts_and_add_rows(ENTITY, stamps[0], len(stamps))
    rollup.replace_months_from(tmp_path, ENTITY, start, TZ, index)


def test_the_outage_between_two_imported_blocks_stays(tmp_path: Path, index: Index, day: float) -> None:
    _heartbeats(tmp_path, index, day, range(6, 240, 6))
    _outage(index, day, day + 240 * HOUR)
    rows = [(day + d * 24 * HOUR + 60 + i * HOUR / 4, 20.0 + i % 3) for d in (1, 7) for i in range(96)]
    import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True)
    assert _day_points(tmp_path, index, day + 4 * 24 * HOUR)[1:] == []
    outages = index.list_value_outages(ENTITY)
    assert len([1 for start, end in outages if end - start > HOUR]) == 3
    assert all(end - start < 60 for start, end in outages if end - start <= HOUR)  # Reste um die Lebenszeichen


def test_an_import_in_two_parts_leaves_no_seam(tmp_path: Path, index: Index, day: float) -> None:
    _outage(index, day, day + 48 * HOUR)
    rows = _rows(day + 30, 47)
    for part in (rows[:90], rows[90:]):
        import_rows(tmp_path, index, part, ENTITY, TZ, include_existing_months=True)
    assert index.list_value_outages(ENTITY) == []


def test_migration_transfers_every_value(tmp_path: Path, index: Index, day: float) -> None:
    _heartbeats(tmp_path, index, day, range(6, 48, 6))
    _outage(index, day, None)
    with index._lock, index._conn:
        index._conn.execute("UPDATE entities SET last_ts = ?, last_value = 5", (day + 48 * HOUR,))
    assert len(entity_migration._read_source_rows(tmp_path, index, ENTITY, TZ)) == 8


def test_collapsed_heartbeats_do_not_lower_the_minimum(tmp_path: Path, index: Index, day: float) -> None:
    rows = [(day + i * 900.0 + 60, 20.0) for i in range(8)] + [(day + 3600.0, 5.0, 5.0, 5.0)]
    table = pa.table({name: [r[i] if len(r) > i else None for r in sorted(rows)] for i, name in enumerate(("ts", "value", "min_value", "max_value"))})
    path = entity_dir(tmp_path, "archive", ENTITY) / f"{datetime.fromtimestamp(day, TZ):%Y-%m}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)
    index.set_config(ENTITY, resolution="5min")
    fine = rollup.compute_duration_rollup(
        sorted(rows), None, rollup.named_bucket_key(TZ, "stunde"), rollup.named_bucket_next(TZ, "stunde"),
        day, day + 2 * HOUR, [(day + 3299.0, day + 3660.0)], None, resolved_window=300.0,
    )
    assert [r.min_value for r in fine] == [20.0, 20.0]


def test_a_collapsed_heartbeat_beside_imported_values_is_no_evidence(tmp_path: Path, index: Index, day: float) -> None:
    index.set_config(ENTITY, resolution="5min")
    path = entity_dir(tmp_path, "archive", ENTITY) / f"{datetime.fromtimestamp(day, TZ):%Y-%m}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    beat = day + 6 * HOUR
    pq.write_table(pa.table({"ts": [beat], "value": [5.0], "min_value": [5.0], "max_value": [5.0]}), path)
    _outage(index, day, day + 30 * HOUR)
    rows = [(day + 60 + i * 120, 20.0 + i % 3) for i in range(400)]
    import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True)
    assert [(a, b) for a, b in index.list_value_outages(ENTITY) if a < beat <= b]
    fine = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "stunde")).to_pylist()
    assert min(r["min_value"] for r in fine) == 20.0


def test_own_export_with_heartbeats_is_no_evidence(tmp_path: Path, index: Index, day: float) -> None:
    _heartbeats(tmp_path, index, day, range(6, 48, 6), ids=False)
    _outage(index, day, day + 48 * HOUR)
    rows = [(day + h * HOUR + 30, 5.0) for h in range(6, 48, 6)]
    import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True)
    assert index.list_value_outages(ENTITY) == [(day, day + 48 * HOUR)]


@pytest.mark.parametrize("ids", [True, False])
def test_heartbeats_do_not_show_between_imported_values(tmp_path: Path, index: Index, day: float, ids: bool) -> None:
    """Auch ohne Event-ID (Monat von einer früheren Version umgeschrieben), und ohne etwas zu markieren."""
    _heartbeats(tmp_path, index, day, range(6, 48, 6), ids=ids)
    _outage(index, day, day + 48 * HOUR)
    rows = [(day + 90 + i * HOUR / 4, 20.0 + i % 4) for i in range(100)]
    import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True)

    def check() -> None:
        measured = [p for p in _day_points(tmp_path, index, day) if not p.get("held")]
        assert len(measured) > 90 and min(p["min"] for p in measured) == 20.0
        fine = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "stunde")).to_pylist()
        assert min(r["min_value"] for r in fine if day < r["bucket_start"] < day + 30 * HOUR) == 20.0

    check()
    assert index.get_deleted_points_count() == 0
    assert index.list_value_outages(ENTITY)[-1][1] == day + 48 * HOUR
    # Ein weiterer Import im selben Monat baut die Rollups neu auf.
    more = [(day + 5 * 24 * HOUR + i * HOUR, 9.0 + i) for i in range(4)]
    import_rows(tmp_path, index, more, ENTITY, TZ, include_existing_months=True)
    check()


@pytest.mark.parametrize("change", ["add", "correct", "purge"])
def test_a_rewritten_month_keeps_the_event_ids(tmp_path: Path, index: Index, day: float, change: str) -> None:
    _heartbeats(tmp_path, index, day, range(6, 96, 6))
    other = day + 200 * HOUR
    import_rows(tmp_path, index, [(other, 8.0), (other + HOUR, 9.0)], ENTITY, TZ, include_existing_months=True)
    if change == "add":
        cleanup.add_raw_value(tmp_path, index, ENTITY, other + 60, 8.5, TZ)
    elif change == "correct":
        assert cleanup.correct_raw_value(tmp_path, index, ENTITY, day - HOUR, 5.0, 5.2, TZ)
    else:
        cleanup.soft_delete(index, ENTITY, [other])
        cleanup.purge_archived_months(tmp_path, index, TZ)
    table = pq.read_table(next(tmp_path.glob("archive/*/*.parquet"))).to_pylist()
    assert [r["event_id"] for r in table if r["ts"] < other] == [f"e{r['ts']}" for r in table if r["ts"] < other]
    assert all(r["event_id"] is None for r in table if r["ts"] >= other)


@pytest.mark.parametrize("restart", [False, True])
def test_a_failed_trim_neither_fails_the_import_nor_leaves_wrong_months(
    tmp_path: Path, index: Index, day: float, monkeypatch, restart: bool
) -> None:
    start = day - 70 * 24 * HOUR
    rows = _rows(start, 72 * 24)
    import_rows(tmp_path, index, rows, ENTITY, TZ)
    good = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "monat")).to_pylist()
    _outage(index, start - HOUR, day + 60 * HOUR)
    rollup.replace_months_from(tmp_path, ENTITY, start, TZ, index)

    def disk_full(*_args, **_kwargs):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(rollup, "replace_month", disk_full)
        assert import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True).duplicate_rows == len(rows)
    if restart:
        rollup.repair_pending(tmp_path, index, TZ)
    else:
        import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True)
    months = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "monat")).to_pylist()
    assert len(months) == len(good) >= 3
    assert [m["value"] for m in months[:-1]] == pytest.approx([m["value"] for m in good[:-1]])
    assert not list(tmp_path.glob("archive/*/*.rollup-pending"))


def test_an_open_repair_also_rebuilds_the_following_month(tmp_path: Path, index: Index, day: float, monkeypatch) -> None:
    """Ein Import findet den Marker einer abgebrochenen Änderung; ohne Folgemonat bliebe dessen Anfang falsch."""
    start = day - 70 * 24 * HOUR
    import_rows(tmp_path, index, _rows(start, 72 * 24), ENTITY, TZ)
    first = sorted(tmp_path.glob("archive/*/????-??.parquet"))[0]
    first.with_suffix(".rollup-pending").touch()
    following: list = []
    monkeypatch.setattr(rollup, "_replace_following_month", lambda *args: following.append(args[3:5]))
    outage_trim._rebuild_marked(tmp_path, index, ENTITY, TZ)
    assert following == [(int(first.stem[:4]), int(first.stem[5:7]))]


# --- Über den echten Schreibweg, mit eingestellter Auflösung ------------------------------------------------------------


class _Live:
    """Empfangene Werte, Ausfall und Lebenszeichen, wie die App sie selbst schreibt."""

    def __init__(self, data_dir: Path, index: Index, resolution: str) -> None:
        self.data_dir, self.index = data_dir, index
        self.service = IngestionService(data_dir, index, TZ)
        index.set_config(ENTITY, resolution=resolution, value_filter="decimals", value_filter_heartbeat="360")

    def _send(self, ts: float, **values) -> str:
        return self.service.ingest(IngestEvent(
            event_id=uuid.uuid4().hex, entity_id=ENTITY, domain="sensor", ts=ts, state_class="measurement",
            unit="°C", friendly_name="Hof", outages=True, **values,
        ))

    def value(self, ts: float, value: float) -> str:
        return self._send(ts, value=value)

    def unavailable(self, ts: float) -> None:
        self._send(ts, value=None, state="unavailable")

    def heartbeats(self, start: float, end: float) -> None:
        for step in range(int((end - start) // 300)):
            heartbeat_auto.write_due(self.index, self.service.ingest, start + step * 300)


def _hours(tmp_path: Path, start: float, end: float) -> list[dict]:
    table = rollup.read_rollup_table(rollup.rollup_path(tmp_path, ENTITY, "stunde")).to_pylist()
    return [row for row in table if start <= row["bucket_start"] < end]


def test_a_sensor_returning_with_the_same_value_keeps_it(tmp_path: Path, index: Index, day: float) -> None:
    """Ohne Import: Der Filter speichert den unveränderten Wert nicht, und das Fenster vom Beginn trägt ein Mittel."""
    live = _Live(tmp_path, index, "1h")
    for minute in range(0, 40, 5):
        live.value(day + minute * 60, 1000.0 + minute)
    live.value(day + 40 * 60, 0.0)
    live.unavailable(day + 50 * 60)
    live.heartbeats(day + 50 * 60, day + 9 * HOUR)
    assert live.value(day + 9 * HOUR, 0.0) == "filtered"
    live.heartbeats(day + 9 * HOUR, day + 30 * HOUR)
    live.value(day + 30 * HOUR, 50.0)
    live.value(_now().timestamp() - 60, 60.0)
    assert {row["value"] for row in _hours(tmp_path, day + 9 * HOUR, day + 28 * HOUR)} == {0.0}
    assert {p["value"] for p in _day_points(tmp_path, index, day) if p["ts"] >= day + 9 * HOUR} == {0.0}


def test_a_new_import_shows_values_collapsed_since_the_first(tmp_path: Path, index: Index, monkeypatch) -> None:
    now = _now().timestamp()
    start = (now - 30 * HOUR) // 300 * 300
    if datetime.fromtimestamp(start - HOUR, TZ).month != _now().month:
        pytest.skip("am Monatsanfang liegt der Zeitraum nicht im laufenden Monat")
    live = _Live(tmp_path, index, "5min")
    live.value(start - HOUR, 5.0)
    index.set_config(ENTITY, value_filter="off")
    live.unavailable(start)
    rows = [(start + 607 + i * 60, 7.0) for i in range(26 * 60)]
    with monkeypatch.context() as patch:  # Import mit der bisherigen Version
        patch.setattr(outage_trim, "trim_after_import", lambda *_args: None)
        import_rows(tmp_path, index, rows, ENTITY, TZ)
    live.value(now - 1200, 6.0)
    live.value(now - 600, 6.0)
    import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True)
    assert len(index.list_value_outages(ENTITY)) <= 2
    today = datetime.combine(_now().date(), datetime.min.time(), TZ).timestamp()
    points = [*_day_points(tmp_path, index, today - 12 * HOUR), *_day_points(tmp_path, index, today)]
    middle = [p for p in points if start + HOUR < p["ts"] < start + 25 * HOUR]
    assert middle and all(p["value"] == 7.0 for p in middle)


def test_compaction_keeps_hidden_heartbeats_out(tmp_path: Path, index: Index, day: float) -> None:
    live = _Live(tmp_path, index, "5min")
    live.value(day - 3 * HOUR, 5.0)
    live.unavailable(day)
    live.heartbeats(day, day + 96 * HOUR)
    live.value(day + 96 * HOUR, 21.0)
    live.value(_now().timestamp() - 60, 21.0)
    rows = [(day + 2 * HOUR + 7 + i * 900, 20.0 + i % 3) for i in range(330)]
    import_rows(tmp_path, index, rows, ENTITY, TZ, include_existing_months=True)
    imported = (day + 2 * HOUR, day + 84 * HOUR)
    before = _hours(tmp_path, *imported)
    assert len(before) > 80 and min(row["min_value"] for row in before) == 20.0
    month = datetime.fromtimestamp(day, TZ)
    cleanup.compact_raw_values(tmp_path, index, ENTITY, month.replace(day=1).timestamp(), day + 5 * 24 * HOUR, "1h", TZ)
    after = _hours(tmp_path, *imported)
    assert len(after) > 80 and min(row["min_value"] for row in after) == 20.0
    assert min(row["value"] for row in after) >= 20.0
