"""Tests für app/storage/reset_cycles.py — Startwerte rücksetzender Zähler und
Vorschlag des Reset-Zyklus."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.storage import reset_cycles as rc
from app.storage.rollup import compute_fine_rollup

TZ = ZoneInfo("Europe/Berlin")


def _ts(*parts: int) -> float:
    return datetime(*parts, tzinfo=TZ).timestamp()


def _deltas(rows: list[tuple[float, float]]) -> float:
    previous, total = rows[0][1], 0.0
    for _, value in rows:
        total += max(0.0, value - previous)
        previous = value
    return round(total, 6)


def _daily(values: list[float], start=(2026, 3, 1)) -> list[tuple[float, float]]:
    first = datetime(*start, 23, 50, tzinfo=TZ)
    return [((first + timedelta(days=i)).timestamp(), v) for i, v in enumerate(values)]


def test_no_cycle_leaves_the_rows_alone() -> None:
    rows = _daily([1.0, 2.0])
    result = rc.insert_period_zeros(rows, rc.NONE, TZ)
    assert result.rows == rows and result.added == 0


def test_a_daily_meter_gets_a_zero_before_every_day_and_books_the_day_value() -> None:
    result = rc.insert_period_zeros(_daily([9.4, 11.2, 8.7]), rc.DAY, TZ)
    assert result.added == 3 and result.rows[0] == (_ts(2026, 3, 1), 0.0)
    assert _deltas(result.rows) == 29.3


def test_several_values_per_day_get_only_one_zero() -> None:
    rows = [(_ts(2026, 3, 1, 8), 2.0), (_ts(2026, 3, 1, 20), 5.0), (_ts(2026, 3, 2, 8), 1.0)]
    result = rc.insert_period_zeros(rows, rc.DAY, TZ)
    assert result.added == 2 and _deltas(result.rows) == 6.0


def test_a_monthly_meter_gets_zeros_only_at_month_starts() -> None:
    rows = [(_ts(2026, 11, 15), 140.0), (_ts(2026, 11, 30), 310.0), (_ts(2026, 12, 1, 12), 12.0)]
    result = rc.insert_period_zeros(rows, rc.MONTH, TZ)
    assert [r for r in result.rows if r[1] == 0] == [(_ts(2026, 11, 1), 0.0), (_ts(2026, 12, 1), 0.0)]
    assert _deltas(result.rows) == 322.0


def test_a_yearly_zero_never_lies_before_the_month_of_its_value() -> None:
    result = rc.insert_period_zeros([(_ts(2026, 3, 10), 40.0), (_ts(2026, 5, 10), 70.0)], rc.YEAR, TZ)
    assert result.rows[0] == (_ts(2026, 3, 1), 0.0) and result.added == 1


def test_the_period_is_carried_into_the_next_section() -> None:
    first = rc.insert_period_zeros([(_ts(2026, 1, 20), 5.0)], rc.YEAR, TZ)
    second = rc.insert_period_zeros([(_ts(2026, 2, 20), 8.0)], rc.YEAR, TZ, first.last_period)
    assert first.added == 1 and second.added == 0


def test_an_existing_zero_at_the_start_is_not_doubled() -> None:
    rows = [(_ts(2026, 3, 1), 0.0), (_ts(2026, 3, 1, 23), 4.0)]
    assert rc.insert_period_zeros(rows, rc.DAY, TZ).rows == rows


def test_a_value_exactly_at_the_period_start_moves_back_and_is_kept() -> None:
    """Verdichtete Daten stempeln den Anfang des Fensters."""
    rows = [(_ts(2026, 3, 1), 9.4), (_ts(2026, 3, 2), 11.2)]
    result = rc.insert_period_zeros(rows, rc.DAY, TZ)
    assert result.shifted == 2 and result.added == 2
    assert result.rows[:2] == [(_ts(2026, 3, 1), 0.0), (_ts(2026, 3, 1) + 1, 9.4)]
    assert [t for t, _ in result.rows] == sorted({t for t, _ in result.rows})
    assert _deltas(result.rows) == 20.6


def test_zeros_follow_local_days_across_daylight_saving() -> None:
    rows = [(_ts(2026, 3, 29, 12), 1.0), (_ts(2026, 3, 30, 12), 2.0)]
    zeros = [t for t, v in rc.insert_period_zeros(rows, rc.DAY, TZ).rows if v == 0]
    assert zeros == [_ts(2026, 3, 29), _ts(2026, 3, 30)] and zeros[1] - zeros[0] == 23 * 3600


def test_the_counter_rollup_books_each_day_with_the_zeros() -> None:
    rows = rc.insert_period_zeros(_daily([9.4, 11.2, 8.7]), rc.DAY, TZ).rows
    fine, _ = compute_fine_rollup(rows, "counter", "tag", TZ, None, rows[-1][0] + 1)
    assert [round(row.value, 6) for row in fine] == [9.4, 11.2, 8.7]


def _suggest(rows: list[tuple[float, float]]) -> str:
    stats = rc.ResetStats()
    stats.feed(rows, TZ)
    result = stats.suggest()
    return result.cycle if result.reason != "unclear" else "unclear"


def test_a_daily_meter_is_recognised() -> None:
    assert _suggest(_daily([9.4, 11.2, 8.7, 12.0, 7.5, 9.0, 8.0])) == rc.DAY


def test_a_running_total_is_left_alone() -> None:
    assert _suggest(_daily([1234.5, 1243.9, 1255.1, 1260.0])) == rc.NONE


def test_a_replaced_meter_is_unclear_and_changes_nothing() -> None:
    values = [float(i) for i in range(20)] + [float(i) for i in range(20)]
    assert _suggest(_daily(values)) == "unclear"


def test_a_monthly_meter_with_several_values_is_recognised() -> None:
    rows = [(_ts(2026, m, d), float(d * 10)) for m in range(1, 7) for d in (5, 15, 25)]
    assert _suggest(rows) == rc.MONTH


def test_a_yearly_meter_is_recognised() -> None:
    rows = [(_ts(y, m, 10), float(m * 100)) for y in (2023, 2024, 2025) for m in range(1, 13)]
    assert _suggest(rows) == rc.YEAR


def test_one_value_per_month_stays_unclear() -> None:
    rows = [(_ts(2026, m, 28), v) for m, v in enumerate([120.0, 135.0, 110.0, 90.0, 95.0, 80.0], 1)]
    assert _suggest(rows) == "unclear"


def test_the_statistics_span_sections() -> None:
    rows = _daily([9.4, 11.2, 8.7, 12.0, 7.5, 9.0])
    split, whole = rc.ResetStats(), rc.ResetStats()
    split.feed(rows[:3], TZ)
    split.feed(rows[3:], TZ)
    whole.feed(rows, TZ)
    assert split == whole
