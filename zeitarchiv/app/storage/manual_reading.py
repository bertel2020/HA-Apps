"""Von Hand abgelesene Zähler (``entities.capture_mode = 'manual'``, ROADMAP 1.84).

Wer einen Zähler am Monatsersten abliest, meint den Verbrauch des Vormonats. Der Stand wird deshalb mit dem Zeitpunkt
„Monatsletzter 23:59“ (Ortszeit) gespeichert, wenn er bis zum eingestellten Tag eintrifft. So stimmt jede Auswertung,
ohne die Regel zu kennen. Der Ledger behält den empfangenen Zeitpunkt (siehe ``ingestion.py``)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

CAPTURE_LIVE = "live"
CAPTURE_MANUAL = "manual"
CAPTURE_MODES = (CAPTURE_LIVE, CAPTURE_MANUAL)
#: Bis zu welchem Tag eine Ablesung zum Vormonat zählt.
READING_DAYS = (1, 3, 5, 7, 10, 15)
DEFAULT_READING_DAYS = 5
#: Ohne neuen Wert seit so vielen Tagen fehlt eine Ablesung: ein Monat und die übliche Frist.
INACTIVE_AFTER_DAYS = 40


def is_manual(entity) -> bool:
    """Nur Zähler: Wechselt die Art der Entität, gilt die Einstellung nicht mehr."""
    return entity["aggregation_type"] == "counter" and entity["capture_mode"] == CAPTURE_MANUAL


def inactive_after_days(entity, days: float) -> float:
    """Ab wann eine Entität als inaktiv gilt: ``days``, bei von Hand abgelesenen Zählern frühestens nach 40 Tagen."""
    return max(days, INACTIVE_AFTER_DAYS) if is_manual(entity) else days


def previous_month_end(ts: float, tz: ZoneInfo) -> float:
    """23:59 Uhr Ortszeit am letzten Tag des Monats vor ``ts``."""
    last_day = datetime.fromtimestamp(ts, tz).date().replace(day=1) - timedelta(days=1)
    return datetime(last_day.year, last_day.month, last_day.day, 23, 59, tzinfo=tz).timestamp()


def stored_ts(ts: float, last_ts: float | None, days: int, tz: ZoneInfo) -> float:
    """Zeitpunkt, unter dem eine Ablesung gespeichert wird.

    Liegt in der Minute des Monatsendes schon eine Ablesung (Tippfehler korrigiert), folgt die neue eine Sekunde
    danach. Liegt schon ein späterer Wert vor, bleibt ``ts``: Zurückdatiert stünde die Ablesung vor einem älteren
    Stand, und der Zähler fiele scheinbar wieder."""
    if datetime.fromtimestamp(ts, tz).day > days:
        return ts
    target = previous_month_end(ts, tz)
    if last_ts is None or last_ts < target:
        return target
    return last_ts + 1 if last_ts + 1 < target + 60 else ts


def next_reading(now: datetime, last_ts: float | None, days: int) -> tuple[date, datetime]:
    """Bis wann die nächste Ablesung zum Vormonat zählt und unter welchem Zeitpunkt sie dann gespeichert wird."""
    first = now.date().replace(day=1)
    month_end = previous_month_end(now.timestamp(), now.tzinfo)
    if now.day > days or (last_ts is not None and last_ts >= month_end):
        first = (first + timedelta(days=32)).replace(day=1)
        month_end = previous_month_end(datetime(first.year, first.month, 1, tzinfo=now.tzinfo).timestamp(), now.tzinfo)
    return first.replace(day=days), datetime.fromtimestamp(month_end, now.tzinfo)
