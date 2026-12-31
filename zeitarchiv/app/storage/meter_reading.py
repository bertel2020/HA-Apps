"""Zählerstand zu einem Stichtag (Roadmap 1.110): der letzte gespeicherte Wert davor, nie interpoliert."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import cleanup, query
from .index import Index

#: Ist der Stand älter als das (in Sekunden), gehört der nächste Wert dazu, damit man die Lücke beurteilen kann.
STALE_AFTER = 3600.0
#: Einstellung mit Zählerliste und eigenen Stichtagen der Seite „Zählerstände“ (JSON).
SETTING = "meter_readings"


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
    read_cache: query.QueryReadCache | None = None, with_next: bool = True,
) -> Reading | None:
    """Stand bis ``before_ts``, None ohne Wert davor. Als gelöscht markierte Werte zählen nicht."""
    # Ein zusammengefasster Wert trägt das Ende seines Fensters: Steht er genau auf Mitternacht, zählt er noch zum Tag.
    # Am Monatsersten nicht, dort stempelt die Verdichtung das letzte Fenster vor die Grenze.
    if datetime.fromtimestamp(before_ts, tz).day != 1:
        before_ts += 0.001
    point = query._boundary_point(data_dir, entity_id, before_ts, tz, read_cache, index=index)  # noqa: SLF001
    if point is None:
        return None
    ts, value = point
    following = None
    now = now or datetime.now(tz)
    # Reicht der Stichtag bis jetzt, kann danach nichts kommen; die Monatsdatei bliebe umsonst ein zweites Mal zu lesen.
    if with_next and before_ts - ts > STALE_AFTER and before_ts <= now.timestamp():
        rows = cleanup.iter_raw_rows(
            data_dir, index, entity_id, before_ts, now.timestamp() + 1.0, tz, now=now,
            hot_rows_loader=read_cache.read_hot_rows if read_cache is not None else None,
            hot_window_loader=read_cache.hot_window if read_cache is not None else None,
        )
        following = next(iter(rows), None)
    next_ts, next_value = following if following is not None else (None, None)
    return Reading(ts, value, next_ts, next_value)


def repoint(index: Index, source_entity_id: str, target_entity_id: str) -> None:
    """Nimmt den Listeneintrag beim „Datensätze übertragen“ mit; steht das Ziel schon drin, entfällt die Quelle."""
    try:
        data = json.loads(index.get_setting(SETTING, "") or "{}")
        meters = data["meters"]
        ids = [meter["entity_id"] for meter in meters]
    except (ValueError, KeyError, TypeError):
        return
    if source_entity_id not in ids:
        return
    if target_entity_id in ids:
        del meters[ids.index(source_entity_id)]
    else:
        meters[ids.index(source_entity_id)]["entity_id"] = target_entity_id
    index.set_setting(SETTING, json.dumps(data, ensure_ascii=False))
