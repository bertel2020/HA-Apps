"""Wachstumsverlauf der Statistik-Seite: Zeiträume und Punkte aus den stündlichen
Schnappschüssen (stats_snapshots). Aus main.py herausgelöst, damit Seite und
/api/stats-snapshots dieselbe Auswahl treffen."""

from __future__ import annotations

import time
from datetime import datetime, tzinfo

from .i18n import N_

RANGE_SINCE_SECONDS = {"day": 86400, "month": 30 * 86400, "year": 365 * 86400, "all": None}
RANGE_OPTIONS = [("day", N_("Tag")), ("month", N_("Monat")), ("year", N_("Jahr")), ("all", N_("Gesamt"))]

#: Zeiträume mit einem Punkt je Tag statt je Stunde: ein Jahr wären sonst ~8.760
#: Punkte, "Gesamt" wächst unbegrenzt — mehr, als der Chart auflösen kann.
DAILY_RANGES = {"year", "all"}


def last_snapshot_per_day(snapshots: list[dict], tz: tzinfo) -> list[dict]:
    """Je Kalendertag (Serverzone) der letzte Schnappschuss. Der jüngste Punkt
    bleibt dadurch immer erhalten, die Linie endet am aktuellen Stand."""
    by_day: dict = {}
    for snapshot in snapshots:
        by_day[datetime.fromtimestamp(snapshot["ts"], tz).date()] = snapshot
    return list(by_day.values())


def points(index, range_key: str, tz: tzinfo) -> list[dict]:
    """Punkte des Zeitraums `range_key` (ein Schlüssel aus RANGE_SINCE_SECONDS)."""
    seconds = RANGE_SINCE_SECONDS[range_key]
    snapshots = index.get_stats_snapshots(0.0 if seconds is None else time.time() - seconds)
    if range_key in DAILY_RANGES:
        snapshots = last_snapshot_per_day(snapshots, tz)
    return [
        {"ts": s["ts"], "total_rows": s["total_rows"], "total_size_bytes": s["total_size_bytes"]}
        for s in snapshots
    ]
