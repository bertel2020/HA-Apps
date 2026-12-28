"""Verlauf über der Werteliste in „Werte bearbeiten → Bereinigen“: dieselben Befunde wie die Tabelle, aber im
Zusammenhang der Werte davor und danach.

Zwei Darstellungen, je nach Zeitraum:

* ``points``: die einzelnen Werte (Stunde bis Monat). Was zusammengehört, steht als Gruppe dabei: ein Aussetzer mit
  allen niedrigen Werten bis zur Rückkehr, eine Spitze mit allen zu hohen. Die Tabelle markiert davon nur den Rückgang.
* ``bars``: Treffer je Monat, Tag oder Stunde, dazu die Liste der Fälle (``cases``) zum Durchgehen und der Ausschnitt
  um den neuesten; die übrigen lädt die Seite einzeln nach (excerpt()). Bei sehr vielen Ausreißern nur der Ausschnitt.
  Für Jahr und Gesamt, und wenn ein kürzerer Zeitraum für einzelne Werte zu dicht ist.

Die Erkennung selbst steht in storage/cleanup.py; hier wird nichts neu entschieden."""

from __future__ import annotations

import math
import weakref
from bisect import bisect_left
from collections import OrderedDict
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException

from . import cleanup_stats, counter_bulk
from .formatting import decimals_to_int
from .i18n import tr
from .limits import MAX_UI_ANALYSIS_ROWS
from .route_support import STORAGE_LOCKED_TIMEOUT_SECONDS
from .storage import cleanup
from .storage.coordinator import StorageCoordinator
from .storage.index import Index, effective_outlier_threshold, value_filter_decimals

#: Filter der Liste, zu denen es einen Verlauf gibt. Lücken, Duplikate und Wiederholungen sind keine falschen Werte.
FILTERS = ("all", "outliers", "counter_decreases")
#: Ab so vielen Werten zeigt ein Monat Balken je Tag statt einzelner Werte.
MONTH_POINTS_MAX = 1500
#: Mehr auffällige Werte werden nicht einzeln gezeichnet, sondern je Tag bzw. Stunde gezählt.
MARKED_MAX = 2000
#: So viele Punkte gehen höchstens an den Browser, wenn keiner davon auffällig ist; auffällige kommen immer dazu.
MAX_POINTS = 2400
#: Ab diesem Anteil (und dieser Anzahl) passt die Ausreißer-Erkennung vermutlich nicht zum Sensor.
MANY_SHARE, MANY_COUNT = 0.05, 20
#: Ausschnitt um einen Fall: der engste Umkreis mit genug Werten.
SAMPLE_SPANS = (5 * 3600, 2 * 86400, 60 * 86400)
SAMPLE_MIN_VALUES = 20
#: Länger ist kein Fall: ein Aussetzer oder eine Spitze reicht höchstens einen Tag, der Tag der Zeitumstellung hat 25 Stunden.
CASE_MAX_SECONDS = 25 * 3600

_REMEMBERED_MAX = 8
_remembered: weakref.WeakKeyDictionary[Index, OrderedDict] = weakref.WeakKeyDictionary()
_remembered_lock = Lock()


# --- Zählungen der Tabelle weiterverwenden ---


def _remember_key(index: Index, entity_id: str, range_key: str, offset: int) -> tuple:
    return entity_id, range_key, offset, index.finding_generation(entity_id)


def remember(index: Index, entity, range_key: str, offset: int, analysis: dict) -> None:
    """Merkt sich die Zählung, die die Tabelle für Jahr oder Gesamt gerade gemacht hat. Der Verlauf wird direkt danach
    geladen und müsste sonst dieselben Werte (bis zu Millionen) noch einmal durchgehen. Nach dem Markieren oder
    Zurückholen von Werten gilt sie nicht mehr."""
    with _remembered_lock:
        store = _remembered.setdefault(index, OrderedDict())
        key = _remember_key(index, entity["entity_id"], range_key, offset)
        store.pop(key, None)
        store[key] = {"counts": analysis["counts"], "daily": analysis["daily"]}
        while len(store) > _REMEMBERED_MAX:
            store.popitem(last=False)


def _counted(data_dir: Path, index: Index, tz: ZoneInfo, entity, range_key: str, offset: int,
             start: float, end: float, now: datetime) -> dict:
    with _remembered_lock:
        known = _remembered.get(index, {}).get(_remember_key(index, entity["entity_id"], range_key, offset))
    if known is not None:
        return known
    factor = _outlier_factor(entity)
    analysis = cleanup.analyze_raw_rows_page(
        lambda: cleanup.iter_raw_rows(data_dir, index, entity["entity_id"], start, end, tz, now=now),
        filter_="none", page=1, page_size=1, gap_threshold_minutes=None, outlier_factor=factor, tz=tz,
        decimals=value_filter_decimals(entity), counter_decrease_enabled=cleanup_stats.counter_decreases_flagged(entity),
        counter_resets_normal=cleanup_stats.counter_resets_normal(entity), outlier_mode=cleanup_stats.outlier_mode(entity),
        reasons=False, accepted_jumps=cleanup.accepted_jumps(index, entity["entity_id"]),
    )
    remember(index, entity, range_key, offset, analysis)
    return analysis


# --- Befunde als Gruppen ---


def _outlier_factor(entity) -> float | None:
    threshold = effective_outlier_threshold(entity["aggregation_type"], entity["outlier_threshold"])
    return None if threshold == "off" else float(threshold)


def _decreases(data_dir: Path, index: Index, tz: ZoneInfo, entity, start: float, end: float, now: datetime) -> list[dict]:
    """Eingeordnete Rückgänge im Zeitraum, mit demselben Vor- und Nachlauf wie die Einordnung der Tabelle."""
    found = cleanup.classify_counter_decreases(
        cleanup.iter_raw_rows(
            data_dir, index, entity["entity_id"], start - cleanup.CONTEXT_LOOKBACK_SECONDS,
            min(end + cleanup.COUNTER_OUTAGE_SECONDS, now.timestamp()), tz, now=now,
        ),
        tz,
    )
    if cleanup_stats.counter_resets_normal(entity):
        found = cleanup.without_resets(found)
    return found


def _is_spike(item: dict) -> bool:
    return item["returns"] is not True and item["level_before"] is not None


def _role(item: dict) -> str:
    if item["returns"] is True or _is_spike(item):
        return "bad"
    return "reset" if cleanup.is_plain_reset(item) else "open"


def _label(item: dict) -> str:
    """Dieselben Worte wie die Marke in der Tabelle (_rows_table.html)."""
    if item["returns"] is True:
        return tr("Vermutlich Fehlwert")
    if _is_spike(item):
        return tr("Spitze davor")
    if item["high_since"] is not None:
        return tr("Stand davor lange zu hoch")
    return tr("Vermutlich Reset") if item["returns"] is False else tr("Noch offen")


def _members(item: dict) -> list[float]:
    """Die Werte, die ein Rückgang meint: die niedrigen bis zur Rückkehr, die zu hohen davor oder er selbst."""
    if item["returns"] is True:
        return item["marks"]
    return item["spike_marks"] if _is_spike(item) else [item["ts"]]


def _groups(entity, rows: list[tuple[float, float]], decreases: list[dict], outliers: dict[float, str],
            before: float | None) -> tuple[list[dict], dict[float, int], set[float]]:
    """(Gruppen, Zeitstempel → Gruppe, richtige Werte nach einer Spitze) der Zeilen ``rows``. Ein Wert gehört zu
    höchstens einer Gruppe; ein Rückgang innerhalb eines Aussetzers ist kein zweites Ereignis."""
    values: dict[float, float] = {}
    previous: dict[float, float | None] = {}
    last = before
    for ts, value in rows:
        if ts not in values:
            values[ts], previous[ts] = value, last
        last = value
    groups: list[dict] = []
    member_of: dict[float, int] = {}
    follow: set[float] = set()

    def add(stamps: list[float], role: str, label: str, note: str) -> None:
        own = [ts for ts in stamps if ts in values and ts not in member_of]
        if not own:
            return
        member_of.update(dict.fromkeys(own, len(groups)))
        groups.append({
            "role": role, "label": label, "note": note, "n": len(own), "from": own[0], "to": own[-1],
            "before": previous[own[0]], "value": values[own[0]],
        })

    for item in decreases:
        add(_members(item), _role(item), _label(item), counter_bulk.followup_note(item, entity))
        if _is_spike(item) and item["ts"] in values:
            follow.add(item["ts"])
    for ts in sorted(outliers):
        add([ts], "warn", tr("Ausreißer"), outliers[ts])
    return groups, member_of, follow - set(member_of)


def _thinned(points: list[list], limit: int) -> list[list]:
    """Kleinster und größter Wert je Abschnitt; auffällige Werte bleiben alle erhalten."""
    if len(points) <= limit:
        return points
    size = math.ceil(len(points) / (limit // 2 - 1))
    kept = [points[0]]
    for at in range(0, len(points), size):
        part = points[at:at + size]
        ends = {id(min(part, key=lambda p: p[1])), id(max(part, key=lambda p: p[1]))}
        kept += [p for p in part if len(p) > 2 or id(p) in ends]
    if kept[-1] is not points[-1]:
        kept.append(points[-1])
    return kept[1:] if kept[0] is kept[1] else kept


class _Window:
    """Zeilen eines kurzen Zeitraums mit ihren Befunden."""

    def __init__(self, data_dir: Path, index: Index, tz: ZoneInfo, entity, filter_: str,
                 start: float, end: float, now: datetime) -> None:
        entity_id = entity["entity_id"]
        self.rows = cleanup.list_raw_rows(data_dir, index, entity_id, start, end, tz, now=now, max_rows=MAX_UI_ANALYSIS_ROWS)
        counter = cleanup_stats.counter_decreases_flagged(entity) and filter_ != "outliers"
        factor = _outlier_factor(entity) if filter_ != "counter_decreases" else None
        self.outliers, self.flagged = cleanup.window_findings(
            data_dir, index, entity_id, self.rows, start, end, tz, now=now, factor=factor, decimals=entity["decimals"],
            mode=cleanup_stats.outlier_mode(entity), counter=counter,
            resets_normal=cleanup_stats.counter_resets_normal(entity),
        )
        self.decreases = _decreases(data_dir, index, tz, entity, start, end, now) if counter else []
        before = cleanup.rows_around(data_dir, index, entity_id, start, start, tz, now=now)[0]
        self.groups, self.member_of, self.follow = _groups(
            entity, self.rows, self.decreases, self.outliers, before[-1][1] if before else None,
        )

    def points(self) -> list[list]:
        """[Zeit, Wert], bei auffälligen Werten mit ihrer Gruppe; [.., Gruppe, 1] ist der richtige Wert nach der Spitze."""
        found = []
        for ts, value in self.rows:
            if ts in self.member_of:
                found.append([ts, value, self.member_of[ts]])
            elif ts in self.follow:
                spike = next(i for i, g in reversed(list(enumerate(self.groups))) if g["role"] == "bad" and g["to"] < ts)
                found.append([ts, value, spike, 1])
            else:
                found.append([ts, value])
        return _thinned(found, MAX_POINTS)


# --- Balken ---


def _slots(step: str, start: float, end: float, tz: ZoneInfo) -> list[tuple[float, float]]:
    """Kalendermonate, Tage oder Stunden, die [start, end) berühren."""
    moment = datetime.fromtimestamp(start, tz).replace(minute=0, second=0, microsecond=0)
    if step != "hour":
        moment = moment.replace(hour=0)
    if step == "month":
        moment = moment.replace(day=1)
    slots = []
    at = moment.timestamp()
    while at < end:
        if step == "hour":
            following = at + 3600
        elif step == "day":
            day = datetime.fromtimestamp(at, tz).date() + timedelta(days=1)
            following = datetime(day.year, day.month, day.day, tzinfo=tz).timestamp()
        else:
            month = datetime.fromtimestamp(at, tz)
            following = datetime(month.year + month.month // 12, month.month % 12 + 1, 1, tzinfo=tz).timestamp()
        slots.append((at, following))
        at = following
    return slots


def _bars(step: str, start: float, end: float, tz: ZoneInfo, decreases: list[dict], outliers: list[tuple[float, int]],
          rows: list[tuple[float, float]] | None) -> list[dict]:
    bars = [{"from": a, "to": b, "bad": 0, "warn": 0, "reset": 0} for a, b in _slots(step, start, end, tz)]
    if rows is not None:
        for bar in bars:
            bar["n"] = 0

    def count(events, key) -> None:
        at = 0
        for ts, amount in sorted(events):
            while at < len(bars) - 1 and ts >= bars[at]["to"]:
                at += 1
            if bars:
                bars[at][key] += amount

    count([(item["ts"], 1) for item in decreases if _role(item) == "bad"], "bad")
    count([(item["ts"], 1) for item in decreases if _role(item) != "bad"], "reset")
    count(outliers, "warn")
    if rows is not None:
        count([(ts, 1) for ts, _value in rows], "n")
    return bars


def _cases(decreases: list[dict], outliers: list[tuple[float, int]], step: str, tz: ZoneInfo) -> list[list]:
    """Die Fälle zum Durchgehen, älteste zuerst: [von, bis, Rolle, markierte Zeilen der Liste].

    Ein Rückgang ist ein Fall mit allen Werten, die er meint; einer innerhalb eines Aussetzers zählt zu diesem.
    Ausreißer stehen je Tag zusammen (bei Balken je Stunde je Stunde), weil für Jahr und Gesamt nur Tageszahlen
    vorliegen. Meldet die Ausreißer-Erkennung an einem Tag nur, was schon als Rückgang dasteht, entfällt der Tag."""
    cases: list[list] = []
    claimed: set[float] = set()
    for item in decreases:
        own = [ts for ts in _members(item) if ts not in claimed]
        if own:
            claimed.update(own)
            cases.append([own[0], own[-1], _role(item), 1])
        elif cases:
            cases[-1][3] += 1
    hits: dict[tuple[float, float], int] = {}
    for ts, amount in outliers:
        (slot,) = _slots("hour" if step == "hour" else "day", ts, ts + 0.001, tz)
        hits[slot] = hits.get(slot, 0) + amount
    known = sorted(claimed)
    for (start, end), amount in hits.items():
        if amount > bisect_left(known, end) - bisect_left(known, start):
            cases.append([start, end - 0.001, "warn", amount])
    return sorted(cases)


def _excerpt(data_dir: Path, index: Index, tz: ZoneInfo, entity, filter_: str, at: float, to: float,
             start: float, end: float, now: datetime, *, last_only: bool = False) -> dict:
    """Die Werte rund um einen Fall. ``focus`` sind die Gruppen, die zu ihm gehören. Mit ``last_only`` zählt von den
    Ausreißern eines Tages nur der letzte: bei sehr vielen wäre der ganze Tag zu dicht."""

    def own(window: _Window) -> list[int]:
        found = [i for i, g in enumerate(window.groups) if g["from"] <= to and g["to"] >= at]
        same = [i for i in found if window.groups[i]["from"] == at and window.groups[i]["role"] != "warn"]
        return same[:1] or [i for i in found if window.groups[i]["role"] == "warn"] or found

    if to > at:  # Ausreißer eines Tages: der Ausschnitt richtet sich nach ihnen, nicht nach dem ganzen Tag
        window = _Window(data_dir, index, tz, entity, filter_, at, to + 0.001, now)
        groups = [window.groups[i] for i in own(window)][-1 if last_only else 0:]
        if groups:
            at, to = groups[0]["from"], max(g["to"] for g in groups)
    for span in SAMPLE_SPANS:
        a, b = min(at, max(start, at - span)), max(to + 0.001, min(end, to + span))
        window = _Window(data_dir, index, tz, entity, filter_, a, b, now)
        if len(window.rows) >= SAMPLE_MIN_VALUES:
            break
    focus = own(window)
    return {
        "at": window.groups[focus[-1]]["from"] if focus else at, "from": a, "to": b,
        "points": window.points(), "groups": window.groups, "focus": focus,
    }


# --- Antwort ---


def has_course(entity) -> bool:
    """Zustände und Schalter haben keinen Verlauf, an dem sich ein falscher Wert erkennen ließe."""
    return entity["aggregation_type"] not in ("state", "switch")


def _period(entity, range_key: str, offset: int, now: datetime, tz: ZoneInfo) -> tuple[float, float]:
    if range_key not in cleanup_stats.CLEANUP_RANGE_KEYS:
        range_key = "day"
    start, end = cleanup_stats.rows_window(
        range_key, 0 if range_key == "all" else min(offset, 0), now, entity["first_ts"], tz,
    )
    return start.timestamp(), end.timestamp()


def course(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, filter_: str, range_key: str, offset: int,
           *, now: datetime | None = None) -> dict | None:
    """Verlauf zu Filter und Zeitraum der Liste, oder None, wenn es dafür keinen gibt."""
    entity = index.get_entity(entity_id)
    if entity is None or filter_ not in FILTERS or not has_course(entity):
        return None
    now = now or datetime.now(tz)
    if range_key not in cleanup_stats.CLEANUP_RANGE_KEYS:
        range_key = "day"
    offset = 0 if range_key == "all" else min(offset, 0)
    start, end = _period(entity, range_key, offset, now, tz)
    cases: list[list] = []
    counter = cleanup_stats.counter_decreases_flagged(entity) and filter_ != "outliers"
    outlier = _outlier_factor(entity) is not None and filter_ != "counter_decreases"
    result = {
        "unit": entity["unit"] or "", "decimals": decimals_to_int(entity["decimals"]), "counter": counter,
        "from": start, "to": end,
    }

    if range_key in ("year", "all"):
        counted = _counted(data_dir, index, tz, entity, range_key, offset, start, end, now)
        total = counted["counts"]["all"]
        outliers = counted["counts"]["outliers"] if outlier else None
        decreases = counted["counts"]["counter_decreases"] if counter else None
        found = [item for item in _decreases(data_dir, index, tz, entity, start, end, now)
                 if start <= item["ts"] < end] if decreases else []
        days = [
            (datetime.strptime(day, "%Y-%m-%d").replace(hour=12, tzinfo=tz).timestamp(), hits["outliers"])
            for day, hits in counted["daily"].items() if hits.get("outliers")
        ] if outlier else []
        result.update(mode="bars" if outliers or decreases else "none", step="month")
        if result["mode"] == "bars":
            result["bars"] = _bars("month", start, end, tz, found, days, None)
            cases = _cases(found, days, "month", tz)
    else:
        window = _Window(data_dir, index, tz, entity, filter_, start, end, now)
        total = len(window.rows)
        outliers = len(window.outliers) if outlier else None
        decreases = len(window.flagged) if counter else None
        marked = len(window.member_of)
        if marked and range_key != "hour" and (marked > MARKED_MAX or (range_key == "month" and total > MONTH_POINTS_MAX)):
            step = "hour" if range_key == "day" else "day"
            found = [item for item in window.decreases if start <= item["ts"] < end]
            hits = [(ts, 1) for ts in window.outliers]
            result.update(mode="bars", step=step, bars=_bars(step, start, end, tz, found, hits, window.rows))
            cases = _cases(found, [(g["from"], 1) for g in window.groups if g["role"] == "warn"], step, tz)
        else:
            result.update(mode="points", points=window.points(), groups=window.groups)
    result.update(
        n=total, outliers=outliers, decreases=decreases,
        many=bool(outliers and outliers >= MANY_COUNT and outliers / total > MANY_SHARE),
    )
    if cases:
        if not result["many"]:
            result["cases"] = cases
        result["sample"] = _excerpt(data_dir, index, tz, entity, filter_, *cases[-1][:2], start, end, now, last_only=result["many"])
    return result


def excerpt(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, filter_: str, range_key: str, offset: int,
            at: float, to: float, *, now: datetime | None = None) -> dict | None:
    """Der Ausschnitt zu einem Fall aus ``cases`` von course()."""
    entity = index.get_entity(entity_id)
    if entity is None or filter_ not in FILTERS or not has_course(entity):
        return None
    now = now or datetime.now(tz)
    start, end = _period(entity, range_key, offset, now, tz)
    return _excerpt(data_dir, index, tz, entity, filter_, at, min(to, at + CASE_MAX_SECONDS), start, end, now)


# --- Aus dem Verlauf gewählte Werte in der Liste ---


def _parse_pick(pick: str) -> tuple[float, float, float] | None:
    try:
        first, last, at = (float(part) for part in pick.split(":"))
    except ValueError:
        return None
    return (first, last, at) if all(map(math.isfinite, (first, last, at))) else None


def picked(data_dir: Path, index: Index, tz: ZoneInfo, entity, rows: list[tuple[float, float]], flagged, pick: str,
           now: datetime) -> dict[float, str]:
    """Werte, die zu den im Verlauf gewählten gehören, aber selbst keinen Befund tragen (die zweite 0 eines
    Aussetzers): Zeitstempel → Begründung. ``pick`` ist „von:bis:Wert“ aus dem Verlauf, ``flagged`` die Rückgänge."""
    chosen = _parse_pick(pick)
    if chosen is None or not cleanup_stats.counter_decreases_flagged(entity):
        return {}
    first, last, _at = chosen
    own = {ts for ts, _value in rows if first <= ts <= last}
    if not own:
        return {}
    reason = tr("Gehört zum selben Aussetzer oder zur selben Spitze.")
    return {
        ts: reason
        for item in _decreases(data_dir, index, tz, entity, min(own), max(own), now) if _role(item) == "bad"
        for ts in _members(item) if ts in own and ts not in flagged
    }


def page_for(rows: list[tuple[float, float]], pick: str, page: int, page_size: int) -> int:
    """Seite 0 heißt „die Seite mit dem gewählten Wert“."""
    chosen = _parse_pick(pick)
    if page > 0 or chosen is None:
        return page
    size = 1000 if page_size <= 0 else min(page_size, 1000)
    return next((at // size + 1 for at, (ts, _value) in enumerate(rows) if ts == chosen[2]), 1)


def make_router(index: Index, data_dir: Path, tz: ZoneInfo, coordinator: StorageCoordinator) -> APIRouter:
    router = APIRouter()

    @router.get("/entities/{entity_id}/rows/course")
    def rows_course(entity_id: str, filter: str = "all", range: str = "day", offset: int = 0) -> dict | None:
        if index.get_entity(entity_id) is None:
            raise HTTPException(status_code=404, detail=tr("Unbekannte Entität"))
        with coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            return course(data_dir, index, tz, entity_id, filter, range, offset)

    @router.get("/entities/{entity_id}/rows/course/case")
    def rows_course_case(entity_id: str, at: float, to: float, filter: str = "all", range: str = "day",
                         offset: int = 0) -> dict | None:
        if index.get_entity(entity_id) is None:
            raise HTTPException(status_code=404, detail=tr("Unbekannte Entität"))
        if not (math.isfinite(at) and math.isfinite(to) and 0 <= at <= to < 1e11):
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))
        with coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            return excerpt(data_dir, index, tz, entity_id, filter, range, offset, at, to)

    return router
