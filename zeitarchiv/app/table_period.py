"""Zeitfenster einer Tabellenspalte, wenn die Tabelle an einem Kalenderjahr statt an „heute“ hängt (ROADMAP 1.111)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .chart_period import stichtag_window
from .i18n import tr
from .storage import query

FIRST_YEAR = 2000


@dataclass(frozen=True)
class ColumnPeriod:
    offset: int                          # Versatz relativ zu jetzt, immer <= 0
    year_over_year: bool
    relative: bool                       # wie heute aufgelöst, „Gleicher Zeitpunkt“-Vergleich erlaubt
    future_start: datetime | None = None  # gesetzt: nicht abfragen (noch nicht begonnen oder zu weit zurück)
    future_end: datetime | None = None


def table_year(period_year: int, stichtag: date | None, now: datetime) -> int:
    """Das angezeigte Jahr: ein festes bleibt, das laufende (0) folgt einem vergangenen Dashboard-Stichtag."""
    if period_year:
        return period_year
    return stichtag.year if stichtag is not None and stichtag < now.date() else now.year


def column_period(
    range_key: str, offset: int, year_over_year: bool, period_year: int | None, stichtag: date | None, now: datetime,
) -> ColumnPeriod:
    at = stichtag if stichtag is not None and stichtag < now.date() else None
    if period_year is not None and range_key in ("month", "quarter"):
        return _calendar_block(range_key, offset, year_over_year, table_year(period_year, at, now), now)
    if not period_year or period_year == now.year:
        # Relative Tabelle und „laufendes Jahr“ folgen dem Stichtag, das fest gewählte laufende Jahr nicht.
        shift = stichtag_window(range_key, False, None if period_year else at, now)[1]
        return ColumnPeriod(offset + shift, year_over_year, relative=shift == 0)
    # Ein vergangenes Jahr: Versatz 0 ist die letzte Periode darin.
    offset = min(offset, 0)
    relative = False
    if range_key == "hour":
        anchor = datetime(period_year, 12, 31, 23)
        hour_now = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
        offset += (anchor - hour_now) // timedelta(hours=1)  # Wanduhrzeit, wie query._window()
        if offset < -query._MAX_OFFSET["hour"]:  # noqa: SLF001
            start = anchor.replace(tzinfo=now.tzinfo)
            return ColumnPeriod(0, False, False, start, start + timedelta(hours=1))
    else:
        shift = stichtag_window(range_key, False, date(period_year, 12, 31), now)[1]
        offset += shift
        relative = shift == 0  # die Periode mit dem 31.12. läuft noch (Dekade, erste Januarwoche)
    return ColumnPeriod(offset, year_over_year, relative)


def _calendar_block(range_key: str, offset: int, year_over_year: bool, year: int, now: datetime) -> ColumnPeriod:
    """Monate und Quartale: Bezug ist der Dezember des Jahres, Versatz −11 … 0 sind Januar … Dezember."""
    per_year = 12 if range_key == "month" else 4
    if offset < -query._MAX_OFFSET[range_key]:  # noqa: SLF001
        raise query.InvalidPeriodError(tr("Zeitraum außerhalb des gültigen Bereichs"))
    index = year * per_year + per_year - 1 + min(offset, 0)
    start = _block_start(index, per_year, now)
    if year_over_year and start > now:
        # Die Periode selbst hat noch nicht begonnen, ihr Vorjahr kann es aber geben.
        index -= per_year
        start, year_over_year = _block_start(index, per_year, now), False
    if start > now:
        return ColumnPeriod(0, False, False, start, _block_start(index + 1, per_year, now))
    current = now.year * per_year + (now.month - 1) // (12 // per_year)
    return ColumnPeriod(index - current, year_over_year, relative=False)


def _block_start(index: int, per_year: int, now: datetime) -> datetime:
    year, part = divmod(index, per_year)
    return datetime(year, part * (12 // per_year) + 1, 1, tzinfo=now.tzinfo)
