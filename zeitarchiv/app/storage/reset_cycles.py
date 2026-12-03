"""Rücksetzende Zähler beim Import (HA ``utility_meter``, verdichtete Historien):
Der Zähler-Kern bucht je Punkt ``max(0, Wert − Vorgänger)``. Ein Zähler, der
sich je Tag, Monat oder Jahr zurücksetzt und ohne den Wert 0 am Periodenanfang
vorliegt, verliert dadurch Verbrauch. ``insert_period_zeros()`` ergänzt diese 0,
``ResetStats`` schlägt den Zyklus aus dem Muster der Rückgänge vor.

Ein aufsummierter Zähler darf keine 0 bekommen: Sein ganzer Stand würde in jeder
Periode als Verbrauch gebucht. Deshalb ist ``NONE`` der Ausgangswert, und im
Zweifel wird nichts ergänzt.

Die Schwellen des Vorschlags sind Annahmen, nicht an echten Beständen gemessen."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

NONE, DAY, MONTH, YEAR = "none", "day", "month", "year"
CYCLES = (NONE, DAY, MONTH, YEAR)

# Anteil der Tageswechsel mit Rückgang, ab dem "täglich" vorgeschlagen wird.
DAY_DROP_SHARE = 0.3
# Anteil der Tage im Zeitraum, an denen Werte vorliegen müssen ("täglich").
DAY_COVERAGE = 0.5
# Monat/Jahr: fast alle Rückgänge liegen am Wechsel, und fast jeder Wechsel hat einen.
PERIOD_DROPS_AT_CHANGE = 0.9
PERIOD_CHANGES_WITH_DROP = 0.8


def _period_start(moment: datetime, cycle: str) -> datetime:
    if cycle == DAY:
        return moment.replace(hour=0, minute=0, second=0, microsecond=0)
    if cycle == MONTH:
        return moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return moment.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)


@dataclass
class ZeroInsertion:
    rows: list[tuple[float, float]]
    added: int
    shifted: int
    # Periode des letzten Werts; an den nächsten Abschnitt weiterreichen.
    last_period: float | None


def insert_period_zeros(
    rows: list[tuple[float, float]], cycle: str, tz: ZoneInfo, last_period: float | None = None
) -> ZeroInsertion:
    """``rows`` aufsteigend. Vor dem ersten Wert jeder Periode (lokale Zeit) kommt
    eine 0, außer dort steht schon eine.

    Die 0 liegt am Periodenanfang, aber nie vor dem Monat des ersten Werts: Der
    Importkern überspringt vorhandene Monate, und eine 0 in einem anderen Monat
    als ihr Wert ginge dabei verloren oder legte einen leeren Monat an. Liegt der
    erste Wert genau auf diesem Zeitpunkt (verdichtete Daten stempeln den Anfang
    des Fensters), rückt er um höchstens eine Sekunde nach hinten, damit beide
    Punkte erhalten bleiben."""
    if cycle not in (DAY, MONTH, YEAR):
        return ZeroInsertion(rows, 0, 0, last_period)
    result: list[tuple[float, float]] = []
    added = shifted = 0
    for position, (ts, value) in enumerate(rows):
        moment = datetime.fromtimestamp(ts, tz)
        start = _period_start(moment, cycle)
        period = start.timestamp()
        if period != last_period:
            last_period = period
            zero_ts = max(period, _period_start(moment, MONTH).timestamp())
            if ts > zero_ts:
                if value != 0:
                    result.append((zero_ts, 0.0))
                    added += 1
            elif value != 0:
                following = rows[position + 1][0] if position + 1 < len(rows) else ts + 2.0
                result.append((zero_ts, 0.0))
                ts = zero_ts + min(1.0, (following - zero_ts) / 2)
                added += 1
                shifted += 1
        result.append((ts, value))
    return ZeroInsertion(result, added, shifted, last_period)


@dataclass
class Suggestion:
    cycle: str
    # "no_drop", "too_few", "unclear", DAY, MONTH oder YEAR
    reason: str
    drops: int = 0
    changes: int = 0


@dataclass
class ResetStats:
    """Rückgänge und Periodenwechsel; ``feed()`` je Abschnitt in Zeitreihenfolge."""

    values: int = 0
    drops: int = 0
    day_changes: int = 0
    day_drops: int = 0
    month_changes: int = 0
    month_drops: int = 0
    year_changes: int = 0
    year_drops: int = 0
    first_day: date | None = None
    last_day: date | None = None
    last_value: float | None = None

    def feed(self, rows: list[tuple[float, float]], tz: ZoneInfo) -> None:
        for ts, value in rows:
            day = datetime.fromtimestamp(ts, tz).date()
            if self.last_day is None:
                self.first_day = day
            else:
                dropped = value < self.last_value
                self.drops += dropped
                if day != self.last_day:
                    self.day_changes += 1
                    self.day_drops += dropped
                    if (day.year, day.month) != (self.last_day.year, self.last_day.month):
                        self.month_changes += 1
                        self.month_drops += dropped
                    if day.year != self.last_day.year:
                        self.year_changes += 1
                        self.year_drops += dropped
            self.values += 1
            self.last_day, self.last_value = day, value

    def _resets_at(self, changes: int, drops: int, minimum: int) -> bool:
        return (
            changes >= minimum
            and drops > 0
            and drops / self.drops >= PERIOD_DROPS_AT_CHANGE
            and drops / changes >= PERIOD_CHANGES_WITH_DROP
            # Mit nur einem Wert je Periode ist das Muster nicht von Schwankungen zu trennen.
            and self.values / (changes + 1) >= 2
        )

    def suggest(self) -> Suggestion:
        if self.values < 2:
            return Suggestion(NONE, "too_few")
        if not self.drops:
            return Suggestion(NONE, "no_drop")
        if self._resets_at(self.year_changes, self.year_drops, 1):
            return Suggestion(YEAR, YEAR, self.year_drops, self.year_changes)
        if self._resets_at(self.month_changes, self.month_drops, 2):
            return Suggestion(MONTH, MONTH, self.month_drops, self.month_changes)
        span = (self.last_day - self.first_day).days + 1
        if (
            self.day_changes >= 3
            and self.day_drops / self.day_changes >= DAY_DROP_SHARE
            and (self.day_changes + 1) / span >= DAY_COVERAGE
        ):
            return Suggestion(DAY, DAY, self.day_drops, self.day_changes)
        return Suggestion(NONE, "unclear", self.drops)
