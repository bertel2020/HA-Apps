"""Code-Review 2026-11-30, S8: Die doppelte Stunde nach der Herbst-Zeitumstellung.

Am 25.10.2026 läuft in Europe/Berlin die Stunde 02:00–03:00 zweimal (erst MESZ, dann MEZ). Das Ende eines Buckets
wurde in Wanduhrzeit gerechnet (02:00 MESZ + 1 h = 03:00 MEZ, real zwei Stunden), und beide 02:00-Buckets waren als
Dictionary-Schlüssel gleich (Python ignoriert ``fold``). Folge: Schalter und Zustände zählten bis zu eine Stunde zu
viel, und die beiden Stunden standen in einer Zeile."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.storage import rollup
from app.storage.index import STATE_TYPE

TZ = ZoneInfo("Europe/Berlin")


def _utc(hour: int, minute: int = 0, day: int = 25) -> float:
    return datetime(2026, 10, day, hour, minute, tzinfo=timezone.utc).timestamp()


# 25.10.2026: 02:00 MESZ = 00:00 UTC, die zweite 02:00 (MEZ) = 01:00 UTC.
FIRST_HOUR, SECOND_HOUR = _utc(0), _utc(1)


def _switch(rows, end):
    fine, _ = rollup.compute_fine_rollup(rows, "switch", "stunde", TZ, None, end)
    return {row.bucket_start: (row.on_seconds, row.on_count) for row in fine}


def test_a_switch_on_for_ten_minutes_counts_ten_minutes() -> None:
    # 02:50 bis 03:00 MESZ (= 00:50–01:00 UTC): zehn Minuten, vor dem Fix 3900 s.
    rows = [(_utc(0, 50), 1.0), (_utc(1, 0), 0.0)]
    assert _switch(rows, _utc(3)) == {FIRST_HOUR: (600.0, 1)}


def test_the_repeated_hour_is_two_separate_buckets() -> None:
    # 02:30 MESZ bis 02:30 MEZ (= 00:30–01:30 UTC): zweimal eine halbe Stunde.
    rows = [(_utc(0, 30), 1.0), (_utc(1, 30), 0.0)]
    assert _switch(rows, _utc(3)) == {FIRST_HOUR: (1800.0, 1), SECOND_HOUR: (1800.0, 0)}


def test_a_long_interval_over_the_change_adds_up_to_real_time() -> None:
    # Von 01:00 MESZ (= 23:00 UTC am Vortag) bis 04:00 MEZ (= 03:00 UTC): vier echte Stunden.
    rows = [(_utc(23, day=24), 1.0)]
    fine, _ = rollup.compute_fine_rollup(rows, "switch", "stunde", TZ, None, _utc(3))
    assert sum(row.on_seconds for row in fine) == 4 * 3600
    assert len(fine) == 4


def test_standard_and_counter_rows_keep_both_hours_apart() -> None:
    standard, _ = rollup.compute_fine_rollup(
        [(_utc(0, 10), 10.0), (_utc(1, 10), 20.0)], "standard", "stunde", TZ, None, _utc(3)
    )
    assert {row.bucket_start: row.value for row in standard} == {FIRST_HOUR: 10.0, SECOND_HOUR: 20.0}
    counter, _ = rollup.compute_fine_rollup(
        [(_utc(0, 10), 5.0), (_utc(1, 10), 8.0)], "counter", "stunde", TZ, 4.0, _utc(3)
    )
    assert {row.bucket_start: row.value for row in counter} == {FIRST_HOUR: 1.0, SECOND_HOUR: 3.0}


def test_state_seconds_are_attributed_to_the_right_real_hour() -> None:
    # Zustand 1 von 02:50 MESZ bis 02:10 MEZ (= 00:50–01:10 UTC), davor Zustand 0.
    rows = [(_utc(0, 50), 1.0), (_utc(1, 10), 0.0)]
    fine, _ = rollup.compute_fine_rollup(rows, STATE_TYPE, "stunde", TZ, 0.0, _utc(2), window_start_ts=_utc(0))
    by_hour = {row.bucket_start: {idx: seconds for idx, (seconds, _entries) in row.states.items()} for row in fine}
    assert by_hour[FIRST_HOUR] == {0: 3000.0, 1: 600.0}
    assert by_hour[SECOND_HOUR] == {1: 600.0, 0: 3000.0}


def test_live_sub_day_buckets_follow_real_time_on_that_day() -> None:
    key_fn = rollup.seconds_bucket_key(TZ, 300)
    next_fn = rollup.seconds_bucket_next(300)
    first, second = key_fn(_utc(0, 12)), key_fn(_utc(1, 12))  # 02:12 MESZ und 02:12 MEZ
    assert first != second
    assert second.timestamp() - first.timestamp() == 3600
    assert next_fn(first).timestamp() - first.timestamp() == 300
    # Mitternacht bleibt lokal: der Bucket um 00:00 Ortszeit beginnt um 22:00 UTC des Vortags.
    assert key_fn(_utc(22, 2, day=24)).timestamp() == _utc(22, 0, day=24)


def test_hour_keys_are_one_real_hour_apart_around_the_change() -> None:
    key_fn = rollup.named_bucket_key(TZ, "stunde")
    next_fn = rollup.named_bucket_next(TZ, "stunde")
    assert next_fn(key_fn(_utc(0, 30))) == key_fn(_utc(1, 30))
    assert key_fn(_utc(0, 30)) != key_fn(_utc(1, 30))
    # Tage bleiben Wanduhr: 25 Stunden am Umstellungstag.
    day = rollup.named_bucket_key(TZ, "tag")(_utc(5))
    assert rollup.named_bucket_next(TZ, "tag")(day).timestamp() - day.timestamp() == 25 * 3600


def test_hourly_bar_series_of_a_switch_on_the_change_day(tmp_path) -> None:
    """Durchgängig über query_series: halb in der ersten, halb in der zweiten 02:00-Stunde = zwei Balken à 30 min."""
    from app.storage import hotbuffer, query
    from app.storage.index import Index

    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("binary_sensor.pumpe", "binary_sensor", None, None)
    for ts, value in ((_utc(0, 30), 1.0), (_utc(1, 30), 0.0)):  # 02:30 MESZ bis 02:30 MEZ
        hotbuffer.append(tmp_path, "binary_sensor.pumpe", ts, value, TZ)
    now = datetime(2026, 10, 25, 20, 0, tzinfo=TZ)
    series = query.query_series(tmp_path, index, "binary_sensor.pumpe", "day", TZ, now, chart_type="bar")
    assert [(point["ts"], point["value"]) for point in series["points"]] == [(FIRST_HOUR, 1800.0), (SECOND_HOUR, 1800.0)]
    index.close()
