"""Auffällige Werte (Housekeeping → Datenqualität → Zu prüfen): eine Zeile je Ereignis statt eines Befunds je Wert.

Ausreißer-Erkennung und Zählerrückgänge melden beide Einzelwerte. Eine Spitze am Zähler erscheint dadurch doppelt:
als Ausreißer am ersten falschen Wert und als „Rückgang“ am ersten richtigen danach. Hier werden die Befunde der
letzten 30 Tage zu Ereignissen zusammengefasst: was falsch ist, was nur die Folge davon ist und was kein Fehler ist.

Erkannt wird nichts neu, es gelten Regeln und Einstellungen der Entität (cleanup.OutlierDetector,
cleanup.classify_counter_decreases). Der Wartungstakt misst die Entitäten der Reihe nach und legt die Ereignisse als
Schnappschuss ab, die Seite liest nur diesen. Einen längeren Zeitraum (PERIODS) misst sie erst auf Auswahl. Erledigte Ereignisse merkt sich eine zweite Liste: Markierte Werte liest
die Erkennung nicht mehr, ein als echt bestätigter Wert würde sonst beim nächsten Lauf wieder erscheinen.

``type``: spike (Spitze am Zähler), dropout (Aussetzer am Zähler), code (Sensor meldet einen bekannten Fehlercode),
jump (einzelner Sprung), many (viele einzelne Sprünge), step (Zähler springt hoch und bleibt), high (Zählerstand lange
zu hoch), fallback (Zähler fällt auf älteren Stand), open (noch nicht entscheidbar), restart (Zähler beginnt neu),
level (neues Niveau), temporary (zeitweise anderes Niveau). ``kind`` ist die Gruppe dazu: bad, ask oder fine."""

from __future__ import annotations

import itertools
import json
import statistics
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from pathlib import Path
from weakref import WeakKeyDictionary
from zoneinfo import ZoneInfo

from . import cleanup_stats, counter_bulk
from .storage import cleanup, counter_jump, counter_rule
from .storage.index import Index, effective_outlier_threshold, value_filter_decimals

WINDOW_DAYS = 30
#: Wählbare Zeiträume. Nur der erste wird laufend gemessen, die übrigen auf Abruf (measure_history).
PERIODS = (WINDOW_DAYS, 90, 365)
#: Hochzählen, wenn sich die Zusammenfassung ändert: gespeicherte Ereignisse gelten dann als veraltet.
RULES = 1
REFRESH_AGE_SECONDS = 3600
#: Zeitbudget je Wartungstakt (30 s); mindestens eine Entität kommt immer dran.
TICK_BUDGET_SECONDS = 5.0
#: Zeitbudget je Anfrage beim Messen auf Abruf; danach meldet die Seite den Fortschritt und fragt weiter.
HISTORY_BUDGET_SECONDS = 1.5
#: Ältere Ereignisse ändern sich nur durch Markieren, Einstellungen oder Nachimport; Letzteren fängt die Frist auf.
HISTORY_MAX_AGE_SECONDS = 86400

KINDS = {
    "spike": "bad", "dropout": "bad", "code": "bad",
    "jump": "ask", "many": "ask", "step": "ask", "high": "ask", "fallback": "ask", "open": "ask",
    "restart": "fine", "level": "fine", "temporary": "fine",
}
_KIND_ORDER = {"bad": 0, "ask": 1, "fine": 2}

#: Ab so vielen gleichen Ereignissen einer Entität steht nur noch eine Zeile da.
GROUP_FROM = 4
#: Harmloses („Kein Fehler“) steht je Entität und Art in einer Zeile.
FINE_GROUP_FROM = 2
#: Werte, mit denen Fühler und Zahlenformate einen Fehler melden. Nur sie gelten bei Messwerten als sicher falsch:
#: Mehrmals genau 0 W kann auch ein ausgeschaltetes Gerät sein.
ERROR_CODES = {-127.0, -273.15, -999.0, -9999.0, -32768.0, -3276.8, 32767.0, 3276.7, 65535.0, 6553.5}
#: Fällt ein Zähler höchstens auf diesen Anteil seines Stands, beginnt er neu; darüber ist er zurückgefallen.
RESTART_MAX_RATIO = 0.2
#: Ein erledigtes Ereignis bleibt so lange in der Liste, wie es offen erscheinen könnte, höchstens aber so viele.
MAX_DONE = 200

CONTEXT_ROWS = 14
MAX_POINTS = 240

_SNAPSHOT_KEY = "incidents_snapshot"
_DONE_KEY = "incidents_done"
_LOCK = threading.RLock()
#: Auf Abruf Gemessenes je Entität, nur im Arbeitsspeicher: Es ist schnell neu gemessen und wäre als Einstellung groß.
_HISTORY: WeakKeyDictionary[Index, dict[str, dict]] = WeakKeyDictionary()


# --- Befunde zu Ereignissen zusammenfassen -------------------------------------


def _outlier_runs(rows: Iterable[tuple[float, float]], detector: cleanup.OutlierDetector) -> list[dict]:
    """Aufeinanderfolgende Ausreißer als ein Lauf, im Streaming: ``rows``, der übliche Wert davor (``usual``), der erste
    Wert danach (``next``) und ob der Verlauf innerhalb eines Tages zum üblichen Wert zurückkehrte (``returned``)."""
    runs: list[dict] = []
    before: deque[float] = deque(maxlen=8)
    current: dict | None = None
    watched: list[dict] = []
    for ts, value, ahead, _planned in cleanup._with_lookahead(rows):
        if detector.check(ts, value, ahead[0] if ahead else None, ahead) is not None:
            if current is None:
                current = {"rows": [], "usual": statistics.median(before) if before else value,
                           "prior": before[-1] if before else value, "next": None, "returned": False}
                runs.append(current)
            current["rows"].append((ts, value))
            continue
        if current is not None:
            current["next"] = (ts, value)
            watched.append(current)
            current = None
        for run in watched:
            run["returned"] = _nearer(value, run["usual"], run["rows"][-1][1])
        watched = [run for run in watched if not run["returned"] and ts - run["rows"][-1][0] < 86400]
        before.append(value)
    return runs


def _nearer(value: float, wanted: float, other: float) -> bool:
    return abs(value - wanted) < abs(value - other)


def _event(type_: str, ts: float, *, bad=(), **facts) -> dict:
    return {
        "type": type_, "kind": KINDS[type_], "ts": ts, "bad": list(bad), "follow": None, "end": ts,
        "previous": None, "value": None, "level": None, "since": None, **facts,
    }


def _from_decrease(item: dict) -> dict:
    facts = {"previous": item["previous"], "value": item["value"]}
    if item["returns"]:
        return _event(
            "dropout", item["marks"][0], bad=item["marks"], end=item["marks"][-1],
            follow=item["ts"] + item["recovered_after"], level=item["recovered_value"], **facts,
        )
    if item["level_before"] is not None:
        marks = item["spike_marks"]
        return _event(
            "spike", marks[0], bad=marks, end=marks[-1], follow=item["ts"],
            previous=item["level_before"], value=item["previous"], level=item["value"],
        )
    if item["high_since"] is not None:
        return _event("high", item["ts"], since=item["high_since"], level=item["high_level"], **facts)
    if item["returns"] is None:
        return _event("open", item["ts"], **facts)
    fresh_start = item["value"] <= item["previous"] * RESTART_MAX_RATIO
    return _event("restart" if fresh_start else "fallback", item["ts"], **facts)


def _from_run(run: dict, counter: bool) -> dict:
    stamps = [ts for ts, _value in run["rows"]]
    value = run["rows"][-1][1]
    base = run["prior"] if counter else run["usual"]
    facts = {"previous": base, "value": value, "end": stamps[-1]}
    if run["next"] is None:
        return _event("open", stamps[0], **facts)
    if not _nearer(run["next"][1], base, value):
        if counter:
            return _event("step", stamps[0], **facts)
        return _event("temporary" if run["returned"] else "level", stamps[0], **facts)
    code = not counter and all(v in ERROR_CODES for _ts, v in run["rows"])
    return _event("code" if code else "jump", stamps[0], bad=stamps, **facts)


def build(decreases: list[dict], runs: list[dict], *, counter: bool, mode: str = "report") -> list[dict]:
    """Einzelne Ereignisse, zeitlich aufsteigend. ``mode`` ist die Einstellung „Zählerrückgänge“ der Entität. Ein
    Ausreißer, der zu einem Rückgang gehört (Spitze davor, Rückkehr danach), ergibt kein zweites Ereignis."""
    flagged = {ts for run in runs for ts, _value in run["rows"]}
    events: list[dict] = []
    explained: set[float] = set()
    high: list[tuple[float, float]] = []
    for item in decreases:
        if item["ts"] in explained:
            continue  # Flackern innerhalb eines Aussetzers, der schon als Ganzes erfasst ist
        event = _from_decrease(item)
        explained.update(event["bad"], [item["ts"]])
        if event["follow"] is not None:
            explained.add(event["follow"])
        if event["type"] == "high":
            high.append((event["since"], event["ts"]))
        if mode == "allow" and not flagged.intersection(event["bad"]):
            continue
        if mode == "resets" and event["type"] in ("restart", "fallback"):
            continue
        events.append(event)
    for run in runs:
        first = run["rows"][0][0]
        if first in explained or any(start < first <= end for start, end in high):
            continue
        events.append(_from_run(run, counter))
    return sorted(events, key=lambda event: event["ts"])


def group(events: list[dict]) -> list[dict]:
    """Viele gleiche Ereignisse einer Entität als eine Zeile, die jüngste zuerst. ``occurrences`` sind die Zeitpunkte
    der einzelnen Ereignisse, ``base_type`` ihr Typ (für „erledigt“)."""
    result: list[dict] = []
    keyed = sorted(events, key=lambda event: (event["type"], event["ts"]))
    for type_, members in itertools.groupby(keyed, key=lambda event: event["type"]):
        items = list(members)
        together = len(items) >= (FINE_GROUP_FROM if KINDS[type_] == "fine" else GROUP_FROM)
        for bundle in ([items] if together else [[item] for item in items]):
            event = {**bundle[-1], "count": len(bundle), "base_type": type_, "last_bad": bundle[-1]["bad"],
                     "bad": [ts for item in bundle for ts in item["bad"]],
                     "occurrences": [item["ts"] for item in bundle]}
            if type_ == "jump" and together:
                # Eine zu strenge Schwelle meldet hunderte echte Werte: die markiert niemand mit einem Klick.
                event.update(type="many", kind=KINDS["many"], bad=[], last_bad=[])
            event["id"] = f"{event['type']}-{round(event['ts'] * 1000)}-{event['count']}-{len(event['bad'])}"
            result.append(event)
    return result


# --- Messen und speichern ---------------------------------------------------------


def _window_start(now: datetime, days: int = WINDOW_DAYS) -> float:
    return now.timestamp() - days * 86400


def scan_entity(
    data_dir: Path, index: Index, tz: ZoneInfo, entity, now: datetime, days: int = WINDOW_DAYS
) -> list[dict]:
    """Ereignisse einer Entität in den letzten ``days`` Tagen. Gelesen wird ab drei Tagen davor, damit ein Befund am Anfang
    des Fensters seinen Bezug hat."""
    start = _window_start(now, days)

    def rows():
        return cleanup.iter_raw_rows(
            data_dir, index, entity["entity_id"], start - cleanup.CONTEXT_LOOKBACK_SECONDS, now.timestamp(), tz, now=now
        )

    threshold = effective_outlier_threshold(entity["aggregation_type"], entity["outlier_threshold"])
    runs = [] if threshold == "off" else _outlier_runs(rows(), cleanup.OutlierDetector(
        factor=float(threshold), mode=cleanup_stats.outlier_mode(entity), decimals=value_filter_decimals(entity), tz=tz,
        reasons=False, accepted_jumps=cleanup.accepted_jumps(index, entity["entity_id"]),
    ))
    decreases = cleanup.classify_counter_decreases(rows(), tz) if entity["state_class"] == "total_increasing" else []
    events = build(
        decreases, runs, counter=entity["aggregation_type"] == "counter", mode=entity["counter_decreases"] or "report"
    )
    return [event for event in events if event["ts"] >= start]


def _load(index: Index, key: str, empty):
    raw = index.get_setting(key)
    try:
        value = json.loads(raw) if raw else empty
    except json.JSONDecodeError:
        return empty
    return value if isinstance(value, type(empty)) else empty


def _snapshot(index: Index) -> dict[str, dict]:
    stored = _load(index, _SNAPSHOT_KEY, {})
    return stored.get("entities", {}) if stored.get("rules") == RULES else {}


def _config_key(entity) -> str:
    return "|".join(str(part) for part in (
        cleanup.OUTLIER_RULE_VERSION, Index._COUNTER_DECREASE_RULES, entity["aggregation_type"], entity["state_class"],
        entity["outlier_threshold"], entity["decimals"], entity["counter_decreases"],
    ))


def due_entities(index: Index, now: float) -> list[str]:
    """Entitäten, deren Ereignisse neu zu messen sind, die nie gemessenen zuerst: geänderte Einstellungen oder
    Markierungen sofort, neue Werte höchstens stündlich."""
    measured = _snapshot(index)
    due: list[tuple[float, str]] = []
    for entity in index.list_entities():
        entity_id = entity["entity_id"]
        if not entity["first_ts"]:
            continue
        entry = measured.get(entity_id)
        if (entry is None or entry["config"] != _config_key(entity)
                or entry["generation"] != index.finding_generation(entity_id)):
            due.append((0.0, entity_id))
        elif entry["last_ts"] != entity["last_ts"] and now - entry["at"] >= REFRESH_AGE_SECONDS:
            due.append((entry["at"], entity_id))
    return [entity_id for _at, entity_id in sorted(due)]


def _measure(
    data_dir: Path, index: Index, tz: ZoneInfo, entity, now: datetime, days: int = WINDOW_DAYS
) -> dict:
    # Vor dem Lesen gemerkt: Wird währenddessen markiert, passt die Zahl nicht mehr, und der nächste Takt misst erneut.
    generation = index.finding_generation(entity["entity_id"])
    return {
        "at": now.timestamp(), "last_ts": entity["last_ts"], "config": _config_key(entity),
        "generation": generation, "events": scan_entity(data_dir, index, tz, entity, now, days),
    }


def _store(index: Index, measured: dict[str, dict]) -> None:
    known = {entity["entity_id"] for entity in index.list_entities()}
    with _LOCK:
        entities = {key: entry for key, entry in {**_snapshot(index), **measured}.items() if key in known}
        index.set_setting(_SNAPSHOT_KEY, json.dumps({"rules": RULES, "entities": entities}))


def refresh_entity(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, now: datetime) -> None:
    """Misst die letzten 30 Tage neu, und den längeren Zeitraum, falls er gemessen war und nicht mehr stimmt."""
    entity = index.get_entity(entity_id)
    if entity is None:
        return
    _store(index, {entity_id: _measure(data_dir, index, tz, entity, now)})
    entry = _history(index).get(entity_id)
    if entry is not None and not _history_valid(index, entity, entry, now, entry["days"]):
        _history(index)[entity_id] = {**_measure(data_dir, index, tz, entity, now, entry["days"]), "days": entry["days"]}


def refresh_due(
    data_dir: Path, index: Index, tz: ZoneInfo, now: datetime, *, stopped: Callable[[], bool] = lambda: False,
    on_error: Callable[[str, Exception], None],
) -> int:
    """Misst fällige Entitäten, bis das Zeitbudget verbraucht ist, und speichert sie in einem Zug. Eine Entität, die
    sich nicht lesen lässt, hält die übrigen nicht auf. Liefert die Anzahl gemessener Entitäten."""
    started = time.monotonic()
    measured: dict[str, dict] = {}
    for entity_id in due_entities(index, now.timestamp()):
        try:
            measured[entity_id] = _measure(data_dir, index, tz, index.get_entity(entity_id), now)
        except Exception as exc:  # noqa: BLE001 — gemeldet wird mit der Entität, siehe BackgroundTasks
            on_error(entity_id, exc)
        if stopped() or time.monotonic() - started >= TICK_BUDGET_SECONDS:
            break
    if measured:
        _store(index, measured)
    return len(measured)


def _history(index: Index) -> dict[str, dict]:
    return _HISTORY.setdefault(index, {})


def _history_valid(index: Index, entity, entry: dict | None, now: datetime, days: int) -> bool:
    return (
        entry is not None and entry["days"] >= days and entry["config"] == _config_key(entity)
        and entry["generation"] == index.finding_generation(entity["entity_id"])
        and now.timestamp() - entry["at"] < HISTORY_MAX_AGE_SECONDS
    )


def history_due(index: Index, now: datetime, days: int) -> list[str]:
    """Entitäten, die für einen Zeitraum über 30 Tage noch zu messen sind."""
    if days <= WINDOW_DAYS:
        return []
    history = _history(index)
    return [
        entity["entity_id"] for entity in index.list_entities()
        if entity["first_ts"] and not _history_valid(index, entity, history.get(entity["entity_id"]), now, days)
    ]


def measure_history(
    data_dir: Path, index: Index, tz: ZoneInfo, now: datetime, days: int, *, on_error: Callable[[str, Exception], None]
) -> None:
    """Misst für den gewählten Zeitraum, bis das Zeitbudget einer Anfrage verbraucht ist. Eine Entität, die sich nicht
    lesen lässt, gilt als gemessen (``unreadable``), sonst fragte die Seite endlos weiter."""
    started = time.monotonic()
    for entity_id in history_due(index, now, days):
        entity = index.get_entity(entity_id)
        if entity is None:
            continue
        try:
            entry = _measure(data_dir, index, tz, entity, now, days)
        except Exception as exc:  # noqa: BLE001 — gemeldet wird mit der Entität
            on_error(entity_id, exc)
            entry = {"at": now.timestamp(), "config": _config_key(entity), "events": [], "unreadable": True,
                     "generation": index.finding_generation(entity_id)}
        _history(index)[entity_id] = {**entry, "days": days}
        if time.monotonic() - started >= HISTORY_BUDGET_SECONDS:
            break


def _entity_events(snapshot: dict | None, history: dict | None) -> list[dict]:
    """Die letzten 30 Tage aus dem laufend gemessenen Schnappschuss, davor aus der Messung auf Abruf."""
    if snapshot is None or history is None:
        return (snapshot or history or {"events": []})["events"]
    seam = snapshot["at"] - WINDOW_DAYS * 86400
    return [*(event for event in history["events"] if event["ts"] < seam), *snapshot["events"]]


# --- Übersicht -----------------------------------------------------------------------


def balanced_id(ts: float) -> str:
    return f"balanced-{round(ts * 1000)}"


def _balanced_entries(index: Index) -> list[dict]:
    """Ausgeglichene Zählersprünge als erledigte Ereignisse, unmittelbar aus ihrer Tabelle: Wird der Ausgleich an anderer
    Stelle zurückgenommen, ist auch der Eintrag weg."""
    entries = []
    for jump in counter_jump.grouped(index.list_counter_jumps()):
        event = _event(
            "step", jump["row_ts"], previous=jump["previous_value"], value=jump["value"], previous_ts=jump["previous_ts"],
            end=jump["end_ts"], count=1, base_type="step", last_bad=[], occurrences=jump["rows"],
            id=balanced_id(jump["ts"]),
        )
        entries.append({
            "id": event["id"], "entity_id": jump["entity_id"], "event": event, "how": "balanced", "at": jump["created_at"],
        })
    return entries


def _done_entries(index: Index, now: datetime, days: int = WINDOW_DAYS) -> list[dict]:
    """Erledigte Ereignisse, das jüngste zuerst. Wurden die Markierungen anderswo zurückgenommen (Reiter „Markiert“)
    oder endgültig entfernt, ist hier nichts mehr zurückzunehmen: Der Eintrag entfällt."""
    start = _window_start(now, days)
    entries = []
    balanced = _balanced_entries(index)
    replaced = {(entry["entity_id"], entry["event"]["ts"]) for entry in balanced}
    for entry in [*balanced, *_load(index, _DONE_KEY, [])]:
        if entry["how"] == "kept" and entry["event"]["base_type"] == "step" and (
            replaced.intersection((entry["entity_id"], ts) for ts in entry["event"]["occurrences"])
        ):
            continue  # erst zur Kenntnis genommen, dann ausgeglichen
        if entry["event"]["ts"] < start or index.get_entity(entry["entity_id"]) is None:
            continue
        if entry["how"] == "marked" and not index.count_deleted_by_batch(entry["entity_id"], [entry["batch"]]):
            continue
        entries.append(entry)
    return sorted(entries, key=lambda entry: entry["at"], reverse=True)


def overview(index: Index, now: datetime, days: int = WINDOW_DAYS) -> dict:
    """``open`` und ``done``: Ereignisse mit ``entity_id``; dazu, wie viele Entitäten schon gemessen sind und wie viele
    sich beim Messen auf Abruf nicht lesen ließen."""
    start = _window_start(now, days)
    done = _done_entries(index, now, days)
    kept = {
        (entry["entity_id"], entry["event"]["base_type"], ts)
        for entry in done if entry["how"] == "kept" for ts in entry["event"]["occurrences"]
    }
    known = {entity["entity_id"] for entity in index.list_entities() if entity["first_ts"]}
    measured = _snapshot(index)
    opened: list[dict] = []
    history = _history(index) if days > WINDOW_DAYS else {}
    for entity_id in [key for key in {**measured, **history} if key in known]:
        found = _entity_events(measured.get(entity_id), history.get(entity_id))
        events = [e for e in found if e["ts"] >= start and (entity_id, e["type"], e["ts"]) not in kept]
        opened += [{**event, "entity_id": entity_id, "done": None} for event in group(events)]
    opened.sort(key=lambda event: (_KIND_ORDER[event["kind"]], -event["ts"]))
    return {
        "open": opened,
        "done": [
            {**entry["event"], "entity_id": entry["entity_id"], "done": {k: entry[k] for k in ("id", "how", "at")}}
            for entry in done
        ],
        "measured": len(known) - len(history_due(index, now, days)) if days > WINDOW_DAYS else len(known & measured.keys()),
        "total": len(known),
        "unreadable": sum(1 for key in known if history.get(key, {}).get("unreadable")),
    }


def find(index: Index, entity_id: str, event_id: str, now: datetime, days: int = WINDOW_DAYS) -> dict | None:
    """Ein offenes (``id``) oder erledigtes (``done.id``) Ereignis."""
    view = overview(index, now, days)
    for event in view["open"]:
        if event["entity_id"] == entity_id and event["id"] == event_id:
            return event
    for event in view["done"]:
        if event["entity_id"] == entity_id and event["done"]["id"] == event_id:
            return event
    return None


# --- Aktionen (unter der Entitätssperre aufrufen) ---------------------------------------


def _current(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, event_id: str, now: datetime, days: int
) -> dict | None:
    """Das offene Ereignis nach frischer Messung. None, wenn es sich seit der Anzeige geändert hat: Kennung und Anzahl
    der Werte müssen noch stimmen, sonst träfe der Klick andere Werte als die gezeigten."""
    refresh_entity(data_dir, index, tz, entity_id, now)
    event = find(index, entity_id, event_id, now, days)
    return event if event is not None and event["done"] is None else None


def _finish(index: Index, event: dict, how: str, **extra) -> dict:
    at = time.time()
    stored = {key: value for key, value in event.items() if key not in ("entity_id", "done")}
    entry = {"id": f"done-{round(at * 1_000_000)}", "entity_id": event["entity_id"], "event": stored,
             "how": how, "at": at, **extra}
    with _LOCK:
        index.set_setting(_DONE_KEY, json.dumps([entry, *_load(index, _DONE_KEY, [])][:MAX_DONE]))
    return {**event, "done": {"id": entry["id"], "how": how, "at": at}}


def mark(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, event_id: str, now: datetime, days: int = WINDOW_DAYS
) -> dict | None:
    """Markiert die falschen Werte des Ereignisses zur Löschung, nie den Folgewert."""
    event = _current(data_dir, index, tz, entity_id, event_id, now, days)
    if event is None or not event["bad"]:
        return None
    before = index.get_counter_decrease_snapshot()
    batch = time.time()
    cleanup.soft_delete(index, entity_id, event["bad"], deleted_at=batch, source="incident")
    done = _finish(index, event, "marked", batch=batch)
    _after_change(data_dir, index, tz, entity_id, now, before)
    return done


def keep(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, event_id: str, now: datetime, days: int = WINDOW_DAYS
) -> dict | None:
    """„Werte sind echt“ / „Zur Kenntnis genommen“: Das Ereignis verschwindet aus der Liste, die Daten bleiben."""
    event = _current(data_dir, index, tz, entity_id, event_id, now, days)
    if event is None:
        return None
    if event["bad"]:
        index.set_counter_mark_ignored(entity_id, event["bad"], True)
    return _finish(index, event, "kept")


def allow_restarts(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, event_id: str, now: datetime, days: int = WINDOW_DAYS,
    mode: str = "resets",
) -> dict | None:
    """Stellt den Zähler auf „Nur Fehlwerte melden“ (``resets``) oder „Erlauben“ (``allow``)."""
    event = _current(data_dir, index, tz, entity_id, event_id, now, days)
    if event is None or event["type"] != "restart":
        return None
    previous = index.get_entity(entity_id)["counter_decreases"] or "report"
    counter_bulk.set_mode(data_dir, index, tz, entity_id, mode)
    done = _finish(index, event, "restarts", previous_mode=previous)
    refresh_entity(data_dir, index, tz, entity_id, now)
    return done


def report_again(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, now: datetime) -> None:
    """Stellt den Zähler zurück auf „Melden“. Der Eintrag „erledigt“ zur früheren Umstellung entfällt: Sein
    „Rückgängig“ hätte nichts mehr zurückzunehmen."""
    counter_bulk.set_mode(data_dir, index, tz, entity_id, "report")
    with _LOCK:
        entries = _load(index, _DONE_KEY, [])
        kept = [e for e in entries if e["entity_id"] != entity_id or e["how"] != "restarts"]
        index.set_setting(_DONE_KEY, json.dumps(kept))
    refresh_entity(data_dir, index, tz, entity_id, now)


def undo(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, done_id: str, now: datetime) -> bool:
    jump = next((j for j in index.list_counter_jumps(entity_id) if balanced_id(j["ts"]) == done_id), None)
    if jump is not None:
        counter_jump.undo(data_dir, index, tz, entity_id, jump["ts"])
        refresh_entity(data_dir, index, tz, entity_id, now)
        return True
    with _LOCK:
        entries = _load(index, _DONE_KEY, [])
        entry = next((e for e in entries if e["id"] == done_id and e["entity_id"] == entity_id), None)
        if entry is None:
            return False
        index.set_setting(_DONE_KEY, json.dumps([e for e in entries if e is not entry]))
    before = index.get_counter_decrease_snapshot()
    if entry["how"] == "marked":
        cleanup.undo_delete_batch(index, entity_id, entry["batch"])
        index.invalidate_counter_decrease_snapshot_for(entity_id)
    elif entry["how"] == "restarts":
        counter_bulk.set_mode(data_dir, index, tz, entity_id, entry["previous_mode"])
    elif entry["event"]["bad"]:
        index.set_counter_mark_ignored(entity_id, entry["event"]["bad"], False)
    _after_change(data_dir, index, tz, entity_id, now, before)
    return True


def _after_change(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, now: datetime, before) -> None:
    counter_bulk.refresh_snapshot(data_dir, index, tz, before, {entity_id})
    refresh_entity(data_dir, index, tz, entity_id, now)


# --- Einzelansicht: Verlauf und Auswirkung ------------------------------------------------


def _rows_near(
    data_dir: Path, index: Index, tz: ZoneInfo, event: dict, now: datetime
) -> list[tuple[float, float]]:
    """Die Werte rund um das (jüngste) Ereignis samt der schon markierten."""
    entity_id = event["entity_id"]
    bad = event["last_bad"]
    first, last = (bad[0], bad[-1]) if bad else (event["ts"], event["end"] if event["type"] == "step" else event["ts"])
    if event["type"] == "restart" and len(event["occurrences"]) > 1:
        first = max(event["occurrences"][-2], first - 86400)
    context = min(120, max(CONTEXT_ROWS, len(bad) // 2))

    def read(start: float, end: float):
        return cleanup.iter_raw_rows(data_dir, index, entity_id, start, end, tz, now=now)

    before: list = []
    for days in (3, WINDOW_DAYS):  # ein seltener Sensor braucht einen längeren Vorlauf
        before = list(deque(read(first - days * 86400, first), maxlen=context))
        if len(before) >= 4:
            break
    until = min(last + WINDOW_DAYS * 86400, now.timestamp())
    inside = list(read(first, last + 0.0005))
    after = list(itertools.islice(read(last + 0.0005, until), context)) if until > last else []
    rows = [*before, *inside, *after]
    if event["done"] is not None and event["done"]["how"] == "marked":
        seen = {ts for ts, _value in rows}
        low, top = rows[0][0] if rows else first, rows[-1][0] if rows else last
        wanted = [ts for ts in event["bad"] if min(low, first) <= ts <= max(top, last) and ts not in seen]
        rows += cleanup.read_values_for_timestamps(data_dir, entity_id, wanted, tz, now=now).items()
    return sorted(rows)


def _thin(points: list[dict]) -> list[dict]:
    """Höchstens MAX_POINTS Punkte: Ein langer Aussetzer braucht nicht jede seiner Nullen im Bild."""
    bad = [i for i, point in enumerate(points) if point["role"] == "bad"]
    room = MAX_POINTS - (len(points) - len(bad))
    if len(points) <= MAX_POINTS or room < 2 or len(bad) <= room:
        return points[:MAX_POINTS]
    keep_bad = {bad[round(i * (len(bad) - 1) / (room - 1))] for i in range(room)}
    return [point for i, point in enumerate(points) if point["role"] != "bad" or i in keep_bad]


def _effect(event: dict, points: list[dict], entity, offsets: Sequence[tuple[float, float]] = ()) -> dict:
    """Was das Ereignis im gezeigten Ausschnitt ausmacht: Verbrauch (Zähler) oder Mittelwert mit und ohne die falschen
    Werte; ``step`` ist bei einem Rückgang oder Sprung, was dieser eine Schritt zum Verbrauch beiträgt, ``step_raw``
    dasselbe ohne Ausgleich (``offsets``, ausgeglichene Sprünge)."""
    good = [point for point in points if point["role"] != "bad"]
    values = [point["value"] for point in points]
    clean = [point["value"] for point in good]
    if entity["aggregation_type"] == "counter":
        rule = counter_rule.rule_for_entity(entity)
        step = step_raw = None
        if event["type"] in ("fallback", "restart", "step", "high") and event["previous"] is not None:
            step_raw = counter_rule.counter_delta(event["previous"], event["value"], rule)
            # Ein Sprung kann über mehrere Werte gehen: Seine Ausgleiche liegen dann zwischen ts und end.
            at = event["end"] if event["type"] == "step" else event["ts"]
            step = counter_rule.counter_deltas(
                [event["value"]], event["previous"], rule, ts=[at], previous_ts=event.get("previous_ts"),
                offsets=offsets,
            )[0].as_py()

        def total(shown: list[dict], stands: list[float]) -> float:
            return sum(counter_rule.counter_deltas(
                stands, None, rule, ts=[point["ts"] for point in shown], offsets=offsets,
            ).to_pylist())

        return {
            "measure": "sum", "step": step, "step_raw": step_raw,
            "dirty": total(points, values), "clean": total(good, clean),
        }
    return {
        "measure": "mean", "step": None, "step_raw": None,
        "dirty": statistics.fmean(values) if values else None, "clean": statistics.fmean(clean) if clean else None,
    }


def archived(event: dict, now: datetime, tz: ZoneInfo) -> bool:
    """Ob falsche Werte in einem schon archivierten Monat liegen."""
    month = now.astimezone(tz).strftime("%Y-%m")
    return any(datetime.fromtimestamp(ts, tz).strftime("%Y-%m") < month for ts in event["bad"])


def detail(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, event_id: str, now: datetime, days: int = WINDOW_DAYS
) -> dict | None:
    """Ereignis mit Verlauf (``points``: Zeit, Wert, Rolle), Auswirkung und ob falsche Werte schon archiviert sind."""
    event = find(index, entity_id, event_id, now, days)
    if event is None:
        return None
    bad = {round(ts, 3) for ts in event["bad"]}
    marks = set() if event["bad"] else {round(ts, 3) for ts in event["occurrences"]}
    follow = round(event["follow"], 3) if event["follow"] is not None else None
    points = []
    for ts, value in _rows_near(data_dir, index, tz, event, now):
        key = round(ts, 3)
        role = "bad" if key in bad else "follow" if key == follow else "mark" if key in marks else "good"
        points.append({"ts": ts, "value": value, "role": role})
    offsets = index.counter_offsets(entity_id)
    return {
        "event": event, "points": _thin(points), "effect": _effect(event, points, index.get_entity(entity_id), offsets),
        "archived": archived(event, now, tz),
    }
