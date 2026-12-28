"""Fester Zeitraum und Vergleich gespeicherter Charts, Grenzen des Kalender-Sprungs.

Aus main.py herausgelöst (dessen Längengrenze, siehe test_route_modules.py):
reine Regeln ohne Zugriff auf App oder Index. Der feste Zeitraum ist ein Tag
(JJJJ-MM-TT) in der gespeicherten Periode, siehe saved_charts.period_anchor —
ein Datum statt eines Versatzes, weil "ein Jahr zurück" mit der Zeit
weiterwandern würde.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .i18n import tr
from .limits import MAX_EVENT_TS, MIN_EVENT_TS
from .storage.paths import validate_entity_id
from .storage.query import RANGE_KEYS, ROLLING_RANGE_KEYS

# Vergleich eines gespeicherten Charts (saved_charts.compare_settings, JSON):
# an/aus, Art ("previous" = Vorperiode/Vorjahr, "year" = Vorjahres…,
# "longterm" = Langzeit), bei Langzeit Zahl der Vorjahre (0 = alle) und
# Ø-Linie, bei Vorjahr die Laufsumme und welche Entität die Soll-Linie ist.
COMPARE_MODES = ("previous", "year", "longterm")
LONGTERM_YEARS = (0, 2, 5, 10)


def period_anchor_or_400(value: str | None, range_key: str | None = None) -> str | None:
    """JJJJ-MM-TT oder None (laufende Periode). Alles andere ist ein Fehler des
    Aufrufers, kein Grund, still auf die laufende Periode zurückzufallen.

    „12 h“ und „3 Tage“ lassen sich nicht festhalten: Ein Tag nennt weder eine Tageshälfte noch, welche
    drei Tage gemeint sind."""
    if value is None:
        return None
    if range_key in ROLLING_RANGE_KEYS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum")) from None


def calendar_bounds(entity_rows, tz: ZoneInfo) -> dict:
    """Grenzen des Kalender-Sprungs im Chart-Editor: das ganze Archiv statt der
    gerade gewählten Entitäten — die Auswahl ändert sich im Editor laufend, der
    Kalender wird aber nur einmal aufgebaut."""
    # Nur plausible Zeitstempel (2000 bis 2100): ein unsinniger Wert in einer einzigen Entität (z. B. aus einem
    # Import) ließ sonst fromtimestamp() werfen und mit ihm jede Seite, die diese Grenzen braucht.
    firsts = [row["first_ts"] for row in entity_rows if row["first_ts"] and MIN_EVENT_TS <= row["first_ts"] <= MAX_EVENT_TS]
    lasts = [row["last_ts"] for row in entity_rows if row["last_ts"] and MIN_EVENT_TS <= row["last_ts"] <= MAX_EVENT_TS]
    day = lambda ts: datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d")  # noqa: E731
    return {
        "calendar_first_date": day(min(firsts)) if firsts else None,
        "calendar_last_date": day(max(lasts)) if lasts else None,
    }


def compare_settings_or_400(value: dict | None) -> dict:
    """Prüft und normalisiert den gespeicherten Vergleich. Unbekannte Schlüssel
    fallen weg, fehlende bekommen den Ausgangswert des Editors."""
    value = value or {}
    mode = value.get("mode", "previous")
    years = value.get("years", 5)
    target = value.get("target") or None
    if mode not in COMPARE_MODES or years not in LONGTERM_YEARS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Vergleich"))
    if target is not None:
        try:
            target = validate_entity_id(target)
        except ValueError:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Vergleich")) from None
    return {
        "compare": bool(value.get("compare", False)), "mode": mode, "years": years,
        "average": bool(value.get("average", True)), "cumsum": bool(value.get("cumsum", False)), "target": target,
    }


def stichtag_or_400(value: str | None) -> date | None:
    """Stichtag der Zeitraum-Navigation eines Dashboards (JJJJ-MM-TT) oder None
    (heute). Dieselbe Strenge wie period_anchor_or_400()."""
    anchor = period_anchor_or_400(value)
    return date.fromisoformat(anchor) if anchor else None


def stichtag_window(range_key: str, continuous: bool, stichtag: date | None, now: datetime) -> tuple[datetime, int]:
    """Übersetzt den Stichtag eines Dashboards in das, was query_series()
    versteht: (Bezugszeitpunkt, zusätzlicher Perioden-Versatz).

    Kalendarische Zeiträume bekommen die Periode, die den Stichtag enthält —
    vollständig, nicht am Stichtag gekappt: wer auf den Oktober 2025 blickt,
    will den ganzen Monat sehen. Das ist dieselbe Umrechnung wie
    PeriodNavigation.offsetForRange() für einen festen Zeitraum (Mittag als
    Anker), nur serverseitig, damit Charts, Tabellen und Werte-Kacheln
    dieselbe Regel teilen. Rollierende Fenster ("letzte 24 h") haben keine
    Periode, die den Tag enthalten könnte — sie enden am Ende des Stichtags.
    Ein Stichtag heute oder in der Zukunft ändert nichts."""
    if stichtag is None or stichtag >= now.date():
        return now, 0
    if continuous or range_key in ROLLING_RANGE_KEYS:
        return datetime.combine(stichtag + timedelta(days=1), time.min, tzinfo=now.tzinfo), 0
    today = now.date()
    if range_key == "hour":
        hour_now = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
        shift = (datetime.combine(stichtag, time(12)) - hour_now) // timedelta(hours=1)
    elif range_key == "day":
        shift = (stichtag - today).days
    elif range_key == "week":
        shift = ((stichtag - timedelta(days=stichtag.weekday())) - (today - timedelta(days=today.weekday()))).days // 7
    elif range_key == "month":
        shift = (stichtag.year * 12 + stichtag.month) - (today.year * 12 + today.month)
    elif range_key == "quarter":
        shift = (stichtag.year * 4 + (stichtag.month - 1) // 3) - (today.year * 4 + (today.month - 1) // 3)
    elif range_key == "year":
        shift = stichtag.year - today.year
    elif range_key == "decade":
        shift = stichtag.year // 10 - today.year // 10
    else:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))
    return now, min(shift, 0)


def entity_start_period(
    range_key: str | None, day: str | None, offset: int | None, now: datetime,
) -> tuple[str | None, int, str | None]:
    """Zeitraum, mit dem die Entitätsseite öffnet: (range, offset, date).

    ``day`` (JJJJ-MM-TT) meint den Kalenderzeitraum, der den Tag enthält; die Seite schaltet dafür
    "Rollierend" für diesen Besuch ab. Zukunft wird heute, Ungültiges gilt als nicht angegeben (ein
    alter Link soll die Seite öffnen, nicht einen Fehler). Das Quartal kennt die Seite nicht: es öffnet das
    Jahr. Eine Stunde lässt sich mit einem Datum nicht benennen, dort zählt ein mitgegebener Versatz."""
    if range_key not in RANGE_KEYS:
        return None, 0, None
    try:
        # fromisoformat() nähme auch 20260105; vor 1970 läge der Versatz teils außerhalb dessen, was die Abfrage zulässt.
        target = datetime.strptime(day or "", "%Y-%m-%d").date()
    except ValueError:
        target = None
    if target is None or target.year < 1970:
        return range_key, offset or 0, None
    target = min(target, now.date())
    if range_key == "quarter":
        range_key = "year"
    if range_key != "hour" or offset is None:
        offset = stichtag_window(range_key, False, target, now)[1]
    return range_key, offset, target.isoformat()
