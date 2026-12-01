"""Code-Review 2026-11-30, D-N11: Vergleiche im Wetterdashboard.

1. „Aktuell trocken“ begann am 1.1. neu: Eine Trockenphase, die im Dezember anfing, zählte im Januar nur die Tage
   des neuen Jahres.
2. „Bis jetzt“ im Vorjahr zählte abends einen Tag mehr: Der laufende Tag ist nie belegt (Kenntage), sein Gegenstück
   im Vorjahr schon, sobald es ab 18 Uhr genug Stunden hat.
3. Die Spalte „Heute“ verglich am 29.2. einen Tag mit dem 28.2. und 1.3. des Vorjahres (48 Stunden).
4. Der Vergleich im Tagesverlauf setzte den angefangenen heutigen Tag neben einen ganzen Vergleichstag."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app import period_columns
from app import wetter_analysis as wa

TZ = ZoneInfo("Europe/Berlin")


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


# ---------------------------------------------------------------- 1. Trockenphase über den Jahreswechsel


def test_the_current_dry_spell_continues_across_new_year() -> None:
    daily = {day: 0.0 for day in _days(date(2025, 12, 28), date(2026, 1, 5))}
    daily[date(2025, 12, 27)] = 5.0  # Regentag davor
    result = wa.precipitation(daily, date(2026, 1, 5), wet_threshold=1.0)
    assert result["current_dry_days"] == 9  # 28.12. bis 5.1.
    # Die Kennzahlen des Jahres bleiben beim laufenden Jahr.
    assert result["longest_dry_days"] == 5


def test_a_wet_day_in_the_new_year_still_ends_the_spell() -> None:
    daily = {day: 0.0 for day in _days(date(2025, 12, 28), date(2026, 1, 5))}
    daily[date(2026, 1, 3)] = 4.0
    assert wa.precipitation(daily, date(2026, 1, 5), 1.0)["current_dry_days"] == 2


def test_a_gap_between_the_years_still_ends_the_spell() -> None:
    daily = {date(2025, 12, 20): 0.0, **{day: 0.0 for day in _days(date(2026, 1, 1), date(2026, 1, 3))}}
    assert wa.precipitation(daily, date(2026, 1, 3), 1.0)["current_dry_days"] == 3


def test_a_spell_that_ended_days_ago_is_not_current() -> None:
    daily = {day: 0.0 for day in _days(date(2025, 12, 28), date(2026, 1, 2))}
    assert wa.precipitation(daily, date(2026, 1, 5), 1.0)["current_dry_days"] == 0


def test_a_rain_sensor_without_rows_counts_dry_days_across_the_year_boundary() -> None:
    """Regensensor ein/aus: Tage ohne Wechsel haben keine Zeile und sind trocken (hold_to_end)."""
    daily = {date(2025, 12, 20): 30.0}
    result = wa.precipitation(
        daily, date(2026, 1, 5), 1.0, hold_to_end=True, archive_start=date(2025, 12, 1),
    )
    assert result["current_dry_days"] == 16  # 21.12. bis 5.1.


# ---------------------------------------------------------------- 2. Kenntage im Vorjahr „bis jetzt“


def test_the_previous_year_counterpart_of_today_is_excluded_like_today() -> None:
    today = date(2026, 8, 20)
    window = {"partial": True, "natural_end": datetime(2026, 9, 1, tzinfo=TZ), "vj_end": datetime(2025, 8, 20, 21, tzinfo=TZ)}
    assert period_columns.vj_today(window, today) == date(2025, 8, 20)


def test_a_complete_previous_period_keeps_all_its_days() -> None:
    today = date(2026, 8, 20)
    complete = {"partial": False, "natural_end": datetime(2026, 9, 1, tzinfo=TZ), "vj_end": datetime(2025, 9, 1, tzinfo=TZ)}
    assert period_columns.vj_today(complete, today) == today  # Vorjahresmonat komplett: nichts ausschließen
    # „Komplett“-Modus mit einem laufenden Zeitraum: das Vorjahresfenster reicht bis zum natürlichen Ende.
    full = {"partial": True, "natural_end": datetime(2026, 9, 1, tzinfo=TZ), "vj_end": datetime(2025, 9, 1, tzinfo=TZ)}
    assert period_columns.vj_today(full, today) == today


# ---------------------------------------------------------------- 3. „Heute“ rund um den 29.2.


def test_the_day_column_next_to_a_leap_day_compares_with_exactly_one_day() -> None:
    """28.2.2029: das Vorjahr hat den 29.2. dazwischen, die verschobenen Enden ergaben 48 Stunden. 28.2.2028: das
    verschobene Ende fiel auf den Anfang (0 Stunden). Eine Tagesspalte vergleicht immer einen Tag mit einem Tag."""
    for now in (datetime(2029, 2, 28, 12, tzinfo=TZ), datetime(2028, 2, 28, 12, tzinfo=TZ),
                datetime(2028, 2, 29, 12, tzinfo=TZ), datetime(2028, 3, 1, 12, tzinfo=TZ)):
        win = period_columns.column_windows({"heute": ("day", 0)}, "heute", now, "komplett")
        assert win["vj_end"] - win["vj_start"] == timedelta(days=1), now
        assert win["vj_start"].hour == 0


def test_the_partial_day_column_keeps_the_same_time_of_day() -> None:
    now = datetime(2029, 2, 28, 20, tzinfo=TZ)
    win = period_columns.column_windows({"heute": ("day", 0)}, "heute", now, "bis_jetzt")
    assert (win["vj_start"], win["vj_end"]) == (datetime(2028, 2, 28, tzinfo=TZ), datetime(2028, 2, 28, 20, tzinfo=TZ))


def test_other_ranges_keep_shifting_both_ends() -> None:
    now = datetime(2028, 2, 29, 20, tzinfo=TZ)
    month = period_columns.column_windows({"monat": ("month", 0)}, "monat", now, "komplett")
    assert (month["vj_start"], month["vj_end"]) == (datetime(2027, 2, 1, tzinfo=TZ), datetime(2027, 3, 1, tzinfo=TZ))


def test_a_normal_day_is_unchanged() -> None:
    now = datetime(2026, 8, 20, 12, tzinfo=TZ)
    win = period_columns.column_windows({"heute": ("day", 0)}, "heute", now, "komplett")
    assert (win["vj_start"], win["vj_end"]) == (datetime(2025, 8, 20, tzinfo=TZ), datetime(2025, 8, 21, tzinfo=TZ))
    with pytest.raises(HTTPException):
        period_columns.parse_stichtag("kaputt", date(2026, 8, 20))


def test_a_rain_sensor_without_any_row_is_dry_since_the_archive_began() -> None:
    result = wa.precipitation({}, date(2026, 1, 5), 1.0, hold_to_end=True, archive_start=date(2025, 12, 30))
    assert result["current_dry_days"] == 7


def test_kenntage_of_the_previous_year_stop_before_the_unfinished_counterpart_day() -> None:
    from app.storage.query import DailyPoint

    now = datetime(2026, 8, 20, 21, tzinfo=TZ)  # abends: der Vorjahrestag hat schon ≥ 18 Stunden Daten
    win = period_columns.column_windows({"monat": ("month", 0)}, "monat", now, "bis_jetzt")
    points = [
        DailyPoint(day_start=datetime(2025, 8, day, tzinfo=TZ).timestamp(), value=20.0, min_value=10.0, max_value=25.0,
                   hours=24, covered=True)
        for day in range(1, 21)
    ]
    start, end = win["vj_start"].timestamp(), win["vj_end"].timestamp()
    wrongly = wa.count_kenntage(points, TZ, start, end, now.date())
    correctly = wa.count_kenntage(points, TZ, start, end, period_columns.vj_today(win, now.date()))
    assert wrongly["days"] == 20 and correctly["days"] == 19  # der 20.8. ist im Vorjahr noch nicht „vorbei“
