"""Mittelwerte von Messwerten nach Dauer statt nach Anzahl der Meldungen (compute_duration_rollup).

Anlass: Ein Verbraucher meldet beim Laufen 422 W, um 15:05 einmal 0 W und danach nichts mehr. Nach Anzahl gemittelt
ergab die Stunde 211 W, Home Assistant kommt nach Dauer auf 35,8 W.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

try:
    import pyarrow as pa
    import pyarrow.parquet as pq

    from app.storage import query, rollup

    _AVAILABLE = True
except ImportError:  # pragma: no cover
    _AVAILABLE = False

pytestmark = pytest.mark.skipif(not _AVAILABLE, reason="pyarrow fehlt")

TZ = ZoneInfo("Europe/Berlin")
HOUR = 3600.0


def _ts(h: int, mi: int = 0, s: int = 0, day: int = 16, month: int = 12) -> float:
    return datetime(2026, month, day, h, mi, s, tzinfo=TZ).timestamp()


def _run(rows, boundary, start, end, **kwargs) -> dict[float, rollup.FineRow]:
    fine = rollup.compute_duration_rollup(
        rows, boundary, rollup.named_bucket_key(TZ, "stunde"), rollup.named_bucket_next(TZ, "stunde"),
        start, end, **kwargs,
    )
    assert [row.bucket_start for row in fine] == sorted(row.bucket_start for row in fine)
    return {row.bucket_start: row for row in fine}


def test_switch_off_hour_is_weighted_by_duration() -> None:
    hours = _run(
        [(_ts(15, 1, 18), 422.0), (_ts(15, 5, 5), 0.0)], (_ts(14, 51, 4), 421.0), _ts(15), _ts(17),
    )
    assert hours[_ts(15)].value == pytest.approx((421 * 78 + 422 * 227) / 3600)
    assert hours[_ts(15)].covered_seconds == HOUR
    # Die Stunde danach hat keine Meldung und bekommt den letzten Wert, nicht das Mittel der Stunde davor.
    assert hours[_ts(16)].value == 0.0
    assert (hours[_ts(16)].min_value, hours[_ts(16)].max_value) == (0.0, 0.0)


def test_negative_values_and_first_partial_hour() -> None:
    hours = _run([(_ts(10, 30), -100.0), (_ts(10, 45), 300.0)], None, _ts(10), _ts(11))
    assert hours[_ts(10)].value == pytest.approx(100.0)
    assert hours[_ts(10)].covered_seconds == 1800.0


def test_min_max_come_from_reports_only() -> None:
    # Tageshöchstwert-Sensor: steht abends auf 50 und springt kurz nach Mitternacht auf 0.
    hours = _run([(_ts(0, 0, 20), 0.0)], (_ts(22, day=15), 50.0), _ts(0), _ts(1))
    assert (hours[_ts(0)].min_value, hours[_ts(0)].max_value) == (0.0, 0.0)
    assert hours[_ts(0)].value == pytest.approx(50 * 20 / 3600)


def test_two_reports_with_the_same_timestamp() -> None:
    hours = _run([(_ts(10), 5.0), (_ts(10, 30), 1.0), (_ts(10, 30), 9.0)], None, _ts(10), _ts(11))
    assert hours[_ts(10)].value == pytest.approx(7.0)
    assert (hours[_ts(10)].min_value, hours[_ts(10)].max_value) == (1.0, 9.0)


def test_nothing_before_the_window_after_now_or_without_data() -> None:
    assert _run([], None, _ts(0), _ts(5)) == {}
    hours = _run([(_ts(1, 30), 4.0), (_ts(9), 8.0)], None, _ts(1), _ts(3, 20))
    assert list(hours) == [_ts(1), _ts(2), _ts(3)]
    assert hours[_ts(3)].covered_seconds == 1200.0


@pytest.mark.parametrize(("value", "hours_held"), [(5.0, 12), (0.0, 24)])
def test_hold_limit_without_outage_reports(value: float, hours_held: int) -> None:
    hours = _run([(_ts(0), value)], None, _ts(0), _ts(0, day=19))
    assert len(hours) == hours_held


def test_hold_limit_counts_from_the_boundary_timestamp() -> None:
    hours = _run([], (_ts(18, day=15), 5.0), _ts(0), _ts(0, day=17))
    assert list(hours) == [_ts(h) for h in range(6)]


def test_silence_means_unchanged_once_outages_are_reported() -> None:
    hours = _run([(_ts(0), 5.0)], None, _ts(0), _ts(0, day=18), outages_known_from=_ts(0))
    assert len(hours) == 48
    # Ein Wert aus der Zeit davor unterliegt weiter der Grenze.
    hours = _run([(_ts(0), 5.0)], None, _ts(0), _ts(0, day=18), outages_known_from=_ts(1))
    assert len(hours) == 12


def test_outage_counts_neither_value_nor_time() -> None:
    hours = _run(
        [(_ts(10), 100.0), (_ts(12, 30), 40.0)], None, _ts(10), _ts(14), outages=[(_ts(10, 30), _ts(12, 30))],
    )
    assert list(hours) == [_ts(10), _ts(12), _ts(13)]
    assert (hours[_ts(10)].value, hours[_ts(10)].covered_seconds) == (100.0, 1800.0)
    assert (hours[_ts(12)].value, hours[_ts(12)].covered_seconds) == (40.0, 1800.0)


def test_two_short_outages_in_one_hour_and_overlaps() -> None:
    outages = [(_ts(10, 40), _ts(10, 50)), (_ts(10, 10), _ts(10, 20)), (_ts(10, 15), _ts(10, 25))]
    hours = _run([(_ts(10), 10.0), (_ts(10, 30), 20.0)], None, _ts(10), _ts(11), outages=outages)
    assert hours[_ts(10)].covered_seconds == 35 * 60
    assert hours[_ts(10)].value == pytest.approx((10 * 15 + 20 * 20) / 35)


def test_open_outage_and_heartbeat_inside_it() -> None:
    # Das nachgeschriebene Lebenszeichen um 16 Uhr ist keine Messung und beendet den Ausfall nicht.
    hours = _run([(_ts(10), 7.0), (_ts(16), 7.0)], None, _ts(10), _ts(20), outages=[(_ts(11), None)])
    assert list(hours) == [_ts(10)]


def test_outage_across_the_window_start() -> None:
    hours = _run([(_ts(3), 8.0)], (_ts(22, day=15), 5.0), _ts(0), _ts(4), outages=[(_ts(23, day=15), _ts(3))])
    assert list(hours) == [_ts(3)]


@pytest.mark.parametrize("minutes", [5, 15])
def test_resolved_rows_belong_to_the_window_before_their_timestamp(minutes: int) -> None:
    # Nur das letzte Fenster vor 11 Uhr hat 100; gestempelt ist es mit 11:00.
    step = minutes * 60
    rows = [(ts, 0.0, 0.0, 0.0) for ts in (_ts(11) - 3 * step, _ts(11) - 2 * step, _ts(11) - step)]
    rows += [(_ts(11), 100.0, 90.0, 110.0), (_ts(11) + step, 0.0, 0.0, 0.0)]
    hours = _run(rows, None, _ts(10), _ts(12))
    assert hours[_ts(10)].value * hours[_ts(10)].covered_seconds == pytest.approx(100.0 * step)
    assert hours[_ts(10)].max_value == 110.0
    assert hours[_ts(11)].value == 0.0
    assert hours[_ts(11)].max_value == 0.0


def test_hourly_compacted_month_is_not_shifted_including_its_last_row() -> None:
    # Verdichtung auf 1 Stunde: Wert der Stunde h steht bei h+1, der letzte eine Sekunde vor dem Monatsende.
    start, end = _ts(0, day=1), datetime(2027, 1, 1, tzinfo=TZ).timestamp()
    count = round((end - start) / HOUR)
    rows = [(min(start + (i + 1) * HOUR, end - 1), float(i), float(i), float(i)) for i in range(count)]
    hours = _run(rows, None, start, end)
    assert [row.value for row in hours.values()] == pytest.approx([float(i) for i in range(count)], abs=0.001)


def test_raw_value_after_a_resolved_row() -> None:
    rows = [(_ts(10, 15), 10.0, 5.0, 15.0), (_ts(10, 30), 20.0, 18.0, 22.0), (_ts(10, 45), 60.0, None, None)]
    hours = _run(rows, None, _ts(10), _ts(11))
    assert hours[_ts(10)].value == pytest.approx((10 + 20 + 20 + 60) / 4)
    assert (hours[_ts(10)].min_value, hours[_ts(10)].max_value) == (5.0, 60.0)


@pytest.mark.parametrize(("month", "day", "count"), [(3, 29, 23), (10, 25, 25)])
def test_clock_change_days(month: int, day: int, count: int) -> None:
    start, end = _ts(0, day=day, month=month), _ts(0, day=day + 1, month=month)
    hours = _run([(start, 3.0), (start + 11 * HOUR, 4.0), (start + 22 * HOUR, 5.0)], None, start, end)
    assert len(hours) == count
    assert all(row.covered_seconds == HOUR for row in hours.values())


def test_month_is_weighted_by_covered_time_but_unchanged_for_old_rows() -> None:
    new = [
        rollup.FineRow(bucket_start=0.0, value=10.0, covered_seconds=3600.0),
        rollup.FineRow(bucket_start=3600.0, value=40.0, covered_seconds=1800.0),
    ]
    month = rollup.aggregate_fine_to_month(new, "standard", 0.0)
    assert (month.value, month.covered_seconds) == (pytest.approx(20.0), 5400.0)
    old = [rollup.FineRow(bucket_start=0.0, value=10.0), rollup.FineRow(bucket_start=3600.0, value=40.0)]
    month = rollup.aggregate_fine_to_month(old, "standard", 0.0)
    assert (month.value, month.covered_seconds) == (25.0, None)


def test_last_value_before_the_window_comes_with_its_timestamp(tmp_path: Path) -> None:
    folder = tmp_path / "archive" / "sensor.x"
    folder.mkdir(parents=True)
    pq.write_table(pa.table({"ts": [_ts(9, month=10), _ts(8, month=10)], "value": [2.0, 1.0]}), folder / "2026-10.parquet")
    expected = (_ts(9, month=10), 2.0)
    assert rollup.last_point_before_month(tmp_path, "sensor.x", 2026, 12) == expected
    assert rollup.last_value_before_month(tmp_path, "sensor.x", 2026, 12) == 2.0
    assert query._boundary_point(tmp_path, "sensor.x", _ts(0), TZ) == expected
    assert query._boundary_value(tmp_path, "sensor.x", _ts(0), TZ) == 2.0
    assert query._boundary_point(tmp_path, "sensor.y", _ts(0), TZ) is None
    assert rollup.last_point_before_month(tmp_path, "sensor.y", 2026, 12) is None
