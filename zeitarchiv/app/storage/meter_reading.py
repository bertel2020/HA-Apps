"""Zählerstand zu einem Stichtag (Roadmap 1.110): der letzte gespeicherte Wert davor, nie interpoliert."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import cleanup, query
from .index import Index

#: Ist der Stand älter als das (in Sekunden), gehört der nächste Wert dazu, damit man die Lücke beurteilen kann.
STALE_AFTER = 3600.0


@dataclass(frozen=True)
class Reading:
    ts: float
    value: float
    next_ts: float | None
    next_value: float | None


def end_of_day(day: date, tz: ZoneInfo) -> float:
    """Stichtagszeitpunkt „Ende des Tages“: die folgende Mitternacht, auch an Tagen mit Zeitumstellung."""
    return datetime.combine(day + timedelta(days=1), time(), tz).timestamp()


def reading_at(
    data_dir: Path, index: Index, entity_id: str, before_ts: float, tz: ZoneInfo, now: datetime | None = None,
) -> Reading | None:
    """Stand unmittelbar vor ``before_ts``, None ohne Wert davor. Als gelöscht markierte Werte zählen nicht."""
    point = query._boundary_point(data_dir, entity_id, before_ts, tz, index=index)  # noqa: SLF001
    if point is None:
        return None
    ts, value = point
    following = None
    if before_ts - ts > STALE_AFTER:
        now = now or datetime.now(tz)
        rows = cleanup.iter_raw_rows(data_dir, index, entity_id, before_ts, now.timestamp() + 1.0, tz, now=now)
        following = next(iter(rows), None)
    next_ts, next_value = following if following is not None else (None, None)
    return Reading(ts, value, next_ts, next_value)
