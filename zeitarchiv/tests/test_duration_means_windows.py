"""Live-Auflösung und Verdichtung mitteln nach Dauer und halten danach den letzten Rohwert (Haltezeile).

UMSETZUNGSPLAN_MITTELWERTE_NACH_DAUER.md, P4."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import _paths  # noqa: F401
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from app import export_data
from app.storage import cleanup, hotbuffer, query, resolution, rollup
from app.storage.index import Index
from app.storage.ingestion import IngestEvent, IngestionService

UTC = timezone.utc
ENTITY = "sensor.p"
DAY = datetime(2026, 11, 3, tzinfo=UTC).timestamp()
CARRY = rollup.CARRY_OFFSET


def _file(tmp_path: Path, records: list[tuple]) -> Path:
    path = tmp_path / "x.csv"
    hotbuffer.write_records(path, records)
    return path


def _raw(ts: float, value: float) -> tuple:
    return (ts, value, None, None, None)


def _resolved(ts: float, value: float, low: float, high: float) -> tuple:
    return (ts, value, None, low, high)


@pytest.fixture
def index(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "measurement", "W")
    yield index
    index.close()


# ------------------------------------------------------------------ Haltezeile


def test_the_marker_survives_the_file_and_no_home_assistant_timestamp_looks_like_it() -> None:
    ts = DAY + 300 + CARRY
    assert rollup.is_carry((ts, 1.0))
    assert float(str(ts)) == ts
    assert not rollup.is_carry((ts, 1.0, 0.5, 1.5))
    # Home Assistant hat Mikrosekunden: kein einziger davon trifft die Marke.
    assert not any(rollup.is_carry((DAY + micro / 1_000_000, 1.0)) for micro in range(900, 1100))


def test_a_carry_row_counts_for_the_mean_but_not_as_a_report() -> None:
    start = datetime.fromtimestamp(DAY, UTC)
    rows = [(DAY + CARRY, 422.0, None, None), (DAY + 1800, 0.0, None, None)]
    fine = rollup.compute_duration_rollup(
        rows, None, rollup.named_bucket_key(UTC, "stunde"), rollup.named_bucket_next(UTC, "stunde"),
        start.timestamp(), DAY + 3600,
    )
    assert fine[0].value == pytest.approx(211.0, abs=0.001)
    assert (fine[0].min_value, fine[0].max_value, fine[0].reports) == (0.0, 0.0, 1)


# ------------------------------------------------------------------ Live-Auflösung


def test_a_window_is_averaged_by_duration_and_the_last_value_is_held(tmp_path: Path) -> None:
    path = _file(tmp_path, [_raw(0.0, 0.0), _raw(400.0, 422.0), _raw(550.0, 0.0)])
    assert resolution.collapse_pending_window(path, 300) == 0
    assert hotbuffer.read_full_rows(path) == [
        _resolved(0.0, 0.0, 0.0, 0.0),
        _resolved(600.0, pytest.approx(211.0), 0.0, 422.0),  # 150 von 300 Sekunden
        _raw(600.0 + CARRY, 0.0),
    ]


def test_the_held_value_starts_the_next_window_and_the_carry_row_disappears_in_it(tmp_path: Path) -> None:
    path = _file(tmp_path, [_resolved(300.0, 100.0, 0.0, 422.0), _raw(300.0 + CARRY, 422.0), _raw(375.0, 0.0)])
    resolution.collapse_pending_window(path, 300)
    rows = hotbuffer.read_full_rows(path)
    assert [row[0] for row in rows] == [300.0, 600.0, 600.0 + CARRY]
    assert rows[1][1] == pytest.approx(422 * 75 / 300, abs=0.01)
    assert rows[1][3:] == (0.0, 0.0)  # der gehaltene Wert ist keine Meldung


def test_the_carry_row_stays_over_a_silence(tmp_path: Path) -> None:
    path = _file(tmp_path, [_resolved(300.0, 100.0, 0.0, 422.0), _raw(300.0 + CARRY, 7.0), _raw(3400.0, 9.0)])
    resolution.collapse_pending_window(path, 300)
    rows = hotbuffer.read_full_rows(path)
    assert [row[0] for row in rows] == [300.0, 300.0 + CARRY, 3600.0, 3600.0 + CARRY]
    assert rows[2][1] == pytest.approx((7 * 100 + 9 * 200) / 300)


def test_a_carry_row_alone_is_no_open_window(tmp_path: Path) -> None:
    path = _file(tmp_path, [_resolved(300.0, 100.0, 0.0, 422.0), _raw(300.0 + CARRY, 7.0)])
    before = path.read_bytes()
    assert resolution.pending_bucket_end(path, 300) is None
    assert resolution.collapse_pending_window(path, 300) == 0
    assert path.read_bytes() == before


def test_a_constant_sensor_gets_no_carry_row(tmp_path: Path) -> None:
    path = _file(tmp_path, [_raw(10.0, 21.3), _raw(77.0, 21.3), _raw(211.0, 21.3)])
    resolution.collapse_pending_window(path, 300)
    assert len(hotbuffer.read_full_rows(path)) == 1


def test_an_outage_counts_neither_for_the_value_nor_the_duration(tmp_path: Path) -> None:
    path = _file(tmp_path, [_resolved(300.0, 10.0, 10.0, 10.0), _raw(500.0, 40.0)])
    resolution.collapse_pending_window(path, 300, None, lambda _start, _end: ([(400.0, 500.0)], 0.0))
    assert hotbuffer.read_full_rows(path)[1][1] == pytest.approx(25.0)  # 100 s mit 10, 100 s mit 40


def test_the_first_window_of_a_month_starts_with_the_value_of_the_previous_one(tmp_path: Path) -> None:
    path = _file(tmp_path, [_raw(450.0, 0.0)])
    resolution.collapse_pending_window(path, 300, lambda: (250.0, 100.0))
    assert hotbuffer.read_full_rows(path)[0][1] == pytest.approx(50.0)


def _ingest(service: IngestionService, ts: float, value: float, monkeypatch, now: float | None = None) -> None:
    monkeypatch.setattr("app.storage.ingestion.time.time", lambda: now if now is not None else ts + 1)
    service.ingest(IngestEvent(
        entity_id=ENTITY, domain="sensor", state_class="measurement", unit="W", value=value, ts=ts,
        event_id=f"e{ts}", friendly_name=None,
    ))


def test_live_path_hour_mean_and_row_count(tmp_path: Path, index: Index, monkeypatch) -> None:
    """Das TWWP-Beispiel mit 15 Minuten Auflösung: 5 Minuten 422 W, dann aus."""
    index.set_config(ENTITY, resolution="15min")
    service = IngestionService(tmp_path, index, UTC)
    for minute, value in ((-30, 0.0), (10, 422.0), (15.5, 0.0)):
        _ingest(service, DAY + 36000 + minute * 60, value, monkeypatch)
    path = hotbuffer.hot_path(tmp_path, ENTITY, DAY, UTC)
    resolution.close_window(tmp_path, index, ENTITY, path, 900, UTC)
    rows = hotbuffer.read_full_rows(path)
    assert index.get_entity(ENTITY)["row_count"] == len(rows)
    now = datetime.fromtimestamp(DAY + 13 * 3600, UTC)
    fine = query._live_standard_hours(
        tmp_path, index, ENTITY, datetime.fromtimestamp(DAY + 36000, UTC), now, UTC, now, None,
    )
    assert fine[0].value == pytest.approx(422 * 5.5 / 60, abs=0.01)
    assert [row.value for row in fine[1:]] == [0.0, 0.0]


def test_a_value_after_its_window_was_closed_is_the_one_that_holds(tmp_path: Path, index: Index, monkeypatch) -> None:
    index.set_config(ENTITY, resolution="5min")
    service = IngestionService(tmp_path, index, UTC)
    _ingest(service, DAY + 10, 0.0, monkeypatch)
    _ingest(service, DAY + 100, 422.0, monkeypatch)
    path = hotbuffer.hot_path(tmp_path, ENTITY, DAY, UTC)
    resolution.close_window(tmp_path, index, ENTITY, path, 300, UTC)  # der Wartungslauf war schneller
    _ingest(service, DAY + 250, 5.0, monkeypatch, now=DAY + 900)
    rows = hotbuffer.read_full_rows(path)
    assert rows[-1] == _raw(DAY + 300 + CARRY, 5.0)
    assert index.get_entity(ENTITY)["row_count"] == len(rows)


def test_yesterdays_value_is_no_maximum_of_today_with_live_resolution(tmp_path: Path, index: Index, monkeypatch) -> None:
    index.set_config(ENTITY, resolution="5min")
    service = IngestionService(tmp_path, index, UTC)
    _ingest(service, DAY - 400, 1.0, monkeypatch)
    _ingest(service, DAY - 60, 900.0, monkeypatch)
    _ingest(service, DAY + 1200, 3.0, monkeypatch)
    now = datetime.fromtimestamp(DAY + 7200, UTC)
    hours = query._live_standard_hours(tmp_path, index, ENTITY, datetime.fromtimestamp(DAY, UTC), now, UTC, now, None)
    assert hours[0].max_value == 3.0


def test_collapsing_value_by_value_equals_one_pass_over_the_month(tmp_path: Path) -> None:
    """Im Betrieb schließt jeder Wert sein Vorgängerfenster, beim Umstellen von „raw“ läuft der ganze Monat auf einmal."""
    values, ts = [], DAY + 3.25
    for number in range(400):
        ts += 20 + (number * 53) % 190 + (4000 if number % 90 == 89 else 0)
        values.append(_raw(ts, float((number * 31) % 17)))
    at_once = _file(tmp_path, values)
    resolution.collapse_pending_window(at_once, 300)
    expected = hotbuffer.read_full_rows(at_once)
    step = tmp_path / "step.csv"
    for record in values:
        pending_end = resolution.pending_bucket_end(step, 300)
        if pending_end is not None and resolution.bucket_end(300, record[0]) > pending_end:
            resolution.collapse_pending_window(step, 300)
        with step.open("a", encoding="utf-8") as handle:
            handle.write(hotbuffer.format_record(record) + "\n")
    resolution.collapse_pending_window(step, 300)
    rows = hotbuffer.read_full_rows(step)
    assert [row[0] for row in rows] == [row[0] for row in expected]
    assert [row[1] for row in rows] == pytest.approx([row[1] for row in expected])
    assert [row[3:] for row in rows] == [row[3:] for row in expected]


# ------------------------------------------------------------------ Verdichten


def _hours(rows: list[tuple], start: float, end: float, boundary=None) -> list[tuple]:
    return [
        (row.bucket_start, round(row.value, 9), row.min_value, row.max_value)
        for row in rollup.compute_duration_rollup(
            rows, boundary, rollup.named_bucket_key(UTC, "stunde"), rollup.named_bucket_next(UTC, "stunde"), start, end,
        )
    ]


@pytest.mark.parametrize("interval", [300, 900, 3600])
def test_compacting_keeps_the_hour_means_and_the_value_for_the_next_month(interval: int) -> None:
    end = DAY + 2 * 86400
    rows, ts = [], DAY + 7.5
    for number in range(4000):
        ts += 11 + (number * 37) % 40 + (5400 if number % 900 == 899 else 0)
        if ts >= end:
            break
        rows.append((ts, float((number * 7919) % 500), None, None))
    boundary = (DAY - 500, 77.0)
    compacted = cleanup._compacted_rows_for_month(rows, "standard", interval, end, boundary)
    assert len(compacted) < len(rows)
    before, after = _hours(rows, DAY, end, boundary), _hours(compacted, DAY, end, boundary)
    assert [row[0] for row in after] == [row[0] for row in before]
    for old, new in zip(before, after, strict=True):
        assert new[1:] == pytest.approx(old[1:], abs=0.01)
    assert compacted[-1][1] == rows[-1][1]


def test_compacting_does_not_grow_a_month_of_a_slow_sensor() -> None:
    rows = [(DAY + i * 1200 + 5, float(i % 7), None, None) for i in range(50)]
    assert cleanup._compacted_rows_for_month(rows, "standard", 300, DAY + 86400) == rows


def test_compacting_never_targets_finer_windows_than_the_stored_ones(index: Index) -> None:
    index.set_config(ENTITY, resolution="1h")
    entity = index.get_entity(ENTITY)
    assert cleanup._month_target(entity, [(DAY, 1.0, 0.5, 1.5)], "5min") == "1h"
    assert cleanup._month_target(entity, [(DAY, 1.0, None, None)], "5min") == "5min"


# ------------------------------------------------------------------ CSV-Export


def _archive(tmp_path: Path, index: Index, rows: list[tuple]) -> None:
    directory = tmp_path / "archive" / ENTITY
    directory.mkdir(parents=True)
    columns = zip(*rows, strict=True)
    pq.write_table(
        pa.table({name: pa.array(column, pa.float64()) for name, column in zip(
            ("ts", "value", "min_value", "max_value"), columns, strict=True)}),
        directory / "2026-11.parquet",
    )
    index.add_row_count(ENTITY, len(rows))
    index.bump_ts_bounds(ENTITY, rows[0][0], rows[0][1])
    index.bump_ts_bounds(ENTITY, rows[-1][0], rows[-1][1])


def _export(tmp_path: Path, index: Index, resolution: str, start: float = DAY, end: float | None = None) -> list[tuple]:
    return list(export_data.mean_rows(
        tmp_path, index, index.get_entity(ENTITY), start, end, resolution, UTC, now=datetime(2026, 12, 5, tzinfo=UTC),
    ))


def test_the_export_averages_by_duration_and_leaves_silent_hours_out(tmp_path: Path, index: Index) -> None:
    _archive(tmp_path, index, [
        (DAY + 36000, 422.0, None, None), (DAY + 36300, 0.0, None, None), (DAY + 50400 + 1800, 60.0, None, None),
    ])
    assert _export(tmp_path, index, "hour") == [
        (DAY + 36000, pytest.approx(422 * 5 / 60)), (DAY + 50400, pytest.approx(30.0)),  # halbe Stunde 0, halbe 60
    ]
    # Ein Zeitraum mittendrin beginnt mit dem Wert von davor.
    assert _export(tmp_path, index, "hour", start=DAY + 50400) == [(DAY + 50400, pytest.approx(30.0))]
    assert _export(tmp_path, index, "hour", end=DAY + 43200) == [(DAY + 36000, pytest.approx(422 * 5 / 60))]


@pytest.mark.parametrize("interval", [None, 900, 3600])
def test_the_export_equals_the_stored_hours(tmp_path: Path, index: Index, interval: int | None) -> None:
    """Auch über Mitternacht und mit zusammengefassten Zeilen, deren letzte genau auf dem Tagesende steht."""
    rows, ts = [], DAY + 7.5
    while (ts := ts + 11 + (len(rows) * 37) % 140 + (9000 if len(rows) % 300 == 299 else 0)) < DAY + 3 * 86400 - 2:
        rows.append((ts, float((len(rows) * 7919) % 500), None, None))
    if interval is not None:
        rows = cleanup._compacted_rows_for_month(rows, "standard", interval)
        index.set_config(ENTITY, resolution={900: "15min", 3600: "1h"}[interval])
    _archive(tmp_path, index, rows)
    end = DAY + 3 * 86400
    stored = rollup.compute_duration_rollup(
        rows, None, rollup.named_bucket_key(UTC, "stunde"), rollup.named_bucket_next(UTC, "stunde"), DAY, end,
        None, None, interval,
    )
    expected = [(row.bucket_start, pytest.approx(row.value)) for row in stored if row.reports]
    assert _export(tmp_path, index, "hour", end=end) == expected
    assert len(_export(tmp_path, index, "day", end=end)) == 3


def test_the_estimate_knows_that_one_stored_window_gives_several_minutes(tmp_path: Path, index: Index) -> None:
    index.set_config(ENTITY, resolution="15min")
    _archive(tmp_path, index, [(DAY + 900 * i, float(i), float(i), float(i)) for i in range(1, 5)])
    estimate = export_data.estimate_rows(tmp_path, index.get_entity(ENTITY), None, None, UTC)
    assert len(_export(tmp_path, index, "minute")) <= estimate["minute"]
    assert estimate["raw"] == 4
