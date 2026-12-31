"""Export-API für Skripte, Grafana und andere Werkzeuge (ROADMAP 1.65, Schritte A und B): Logik ohne Routen.

``GET /api/v1/export/entities`` sagt, was der Lese-Token sehen darf; ``GET /api/v1/export/query`` liefert die Werte
(Routen in ``export_api_routes.py``). Gelesen wird über dieselben Wege wie in der Oberfläche, damit die Zahlen
übereinstimmen:

* Messwerte: ``raw`` aus den Rohwerten, ``1min``/``5min``/``15min`` nach Dauer aus den Rohwerten wie die Charts in
  der Ansicht Stunde und Tag, ``1h`` aus den Stundenzeilen (Ø, Min, Max wie in den Charts), ``1d`` wie im
  Wetterdashboard (``query_daily_series``: Ø der Stunden-Ø, echte Min/Max), ``1M`` wie die Linien der Jahresansicht.
* Zähler: ``raw`` sind die Zählerstände; sonst der Zuwachs je Abschnitt über
  ``energy_series.slot_increments`` (dieselben Zahlen wie im Energiedashboard und in ``/api/energy``, aber in der
  Einheit der Entität, ohne Umrechnung auf kWh).
* Schalter: ``raw`` als ``1``/``0``, sonst die Einschaltdauer in Sekunden.
* Zustände: nur ``raw``, der Zustand als Text.

Abschnitte bis ``1h`` liegen in absoluter Zeit (auf ganzen Vielfachen ihrer Länge) (ein Umstellungstag hat 23 oder 25 Stunden), ``1d`` und ``1M``
beginnen um Mitternacht in ``tz``. Jeder Abschnitt, der ``[start, end)`` berührt, kommt ganz. Leere Abschnitte fehlen
(im Format ``long``); ``wide`` hat eine Zeile je Zeitpunkt mit einem Wert und ``null`` in den übrigen Spalten.

Lange Abfragen kommen in Teilen: Je Entität werden höchstens ``max_points + 1`` Zeilen gelesen, monatsweise (``1d`` und
``1M``: jahresweise, Minuten: tageweise) und mit Abbruch, sobald es reicht. Zusammengeführt wird nach Zeit, dann Entität; geschnitten nur vor einem
neuen Zeitpunkt, sodass bis ``next_start`` alle Entitäten vollständig sind. Hat eine Entität ``max_points + 1`` Zeilen
geliefert, liegt der Schnitt spätestens bei ihrer letzten gelesenen Zeile: alles davor ist vollständig gelesen.
"""

from __future__ import annotations

import bisect
import itertools
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import energy_series, meter_reading_page, meter_reading_report
from .formatting import entity_display_name
from .read_access import ReadAccess
from .storage import cleanup, hot_cache, meter_reading, rollup
from .storage import query as query_mod
from .storage.index import STATE_TYPE, STATE_UNAVAILABLE_INDEX, Index, entity_last_seen
from .storage.paths import InvalidEntityIdError, validate_entity_id

API_VERSION = "1"
MAX_ENTITIES = 16
DEFAULT_MAX_POINTS = 5000
MAX_POINTS = 20000
#: Ab hier gilt eine Zeitangabe als Millisekunden (10¹¹ s wären das Jahr 5138).
MS_THRESHOLD = 10**11
#: Nachkommastellen verdichteter Werte (Mittelwerte hätten sonst Rundungsrauschen).
DIGITS = 6

RESOLUTIONS = ("auto", "raw", "1min", "5min", "15min", "1h", "1d", "1M")
#: Stufen in absoluter Zeit und ihre Länge in Sekunden, fein nach grob (``auto`` probiert sie in dieser Reihenfolge).
STEPS = {"1min": 60, "5min": 300, "15min": 900, "1h": 3600}
FORMATS = ("long", "wide")
LATER_FORMATS = ("csv",)
#: Stufen, deren Abschnitte in ``tz`` liegen und jahresweise gelesen werden.
_CALENDAR = ("1d", "1M")

KINDS = {"standard": "measurement", "counter": "counter", "switch": "switch", STATE_TYPE: "state"}
AGGS = {"measurement": ("mean", "min", "max"), "counter": ("delta",), "switch": ("on_time",), "state": ()}
ALL_AGGS = ("mean", "min", "max", "delta", "on_time")

_EPOCH_MAX = int(datetime(2201, 1, 1, tzinfo=timezone.utc).timestamp())


class ExportError(Exception):
    """Fehler mit stabilem Code; ``message`` ist immer Englisch (Clients verlassen sich nur auf ``code``)."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _bad(message: str) -> ExportError:
    return ExportError(400, "bad_parameter", message)


@dataclass(frozen=True)
class Entity:
    entity_id: str
    name: str
    kind: str
    unit: str | None
    row: Any


@dataclass(frozen=True)
class Request:
    entities: list[Entity]
    start: float
    end: float
    resolution: str
    agg: str | None
    max_points: int
    tz: ZoneInfo
    format: str = "long"


# --- Hilfen -------------------------------------------------------------------------------------------------------


def kind_of(entity: Any) -> str:
    return KINDS.get(entity["aggregation_type"], "measurement")


def default_agg(kind: str) -> str | None:
    aggs = AGGS[kind]
    return aggs[0] if aggs else None


def _ts_out(ts: float) -> int | float:
    return int(ts) if float(ts).is_integer() else round(float(ts), 3)


def iso(ts: float, tz: ZoneInfo) -> str | None:
    """ISO mit Versatz, auf dieselben Millisekunden gerundet wie ``ts`` (isoformat schneidet sonst ab).

    ``None`` für einen nicht darstellbaren Zeitstempel (Jahr außerhalb von 1 bis 9999): ``first_ts``/``last_ts``
    erscheinen in der Entitätenliste trotzdem als Zahl, so lässt sich eine solche Entität finden."""
    shown = _ts_out(ts)
    try:
        return datetime.fromtimestamp(shown, tz).isoformat(timespec="seconds" if isinstance(shown, int) else "milliseconds")
    except (ValueError, OverflowError, OSError):
        return None


def _round(value: float | None) -> float | None:
    return None if value is None else round(float(value), DIGITS) + 0.0


def visible(index: Index, access: ReadAccess, entity_id: str) -> Any | None:
    """Die Entität, wenn es sie gibt und der Lese-Token sie sehen darf; sonst None (beides gleich behandelt)."""
    if not access.allows(entity_id):
        return None
    return index.get_entity(entity_id)


def _entity(row: Any) -> Entity:
    kind = kind_of(row)
    return Entity(
        entity_id=row["entity_id"], name=entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"]),
        kind=kind, unit=(row["unit"] or None) if kind != "state" else None, row=row,
    )


# --- Entitätenliste -----------------------------------------------------------------------------------------------


def entities_answer(index: Index, access: ReadAccess, app_tz: ZoneInfo) -> dict:
    """Alle freigegebenen Entitäten mit Daten: Art, Einheit, mögliche Verdichtungen, erster und letzter Wert."""
    items = []
    for row in sorted(index.list_entities(), key=lambda item: item["entity_id"]):
        if not row["first_ts"] or not access.allows(row["entity_id"]):
            continue
        entity = _entity(row)
        first, last = float(row["first_ts"]), float(row["last_ts"] or row["first_ts"])
        items.append({
            "entity_id": entity.entity_id, "name": entity.name, "kind": entity.kind, "unit": entity.unit,
            "default_agg": default_agg(entity.kind), "aggs": list(AGGS[entity.kind]),
            "first_ts": _ts_out(first), "first": iso(first, app_tz),
            "last_ts": _ts_out(last), "last": iso(last, app_tz),
        })
    return {"api_version": API_VERSION, "time_zone": app_tz.key, "entities": items}


# --- Zählerstände ---------------------------------------------------------------------------------------------------


def readings_answer(
    data_dir: Path, index: Index, access: ReadAccess, app_tz: ZoneInfo, *, entity_ids: str | None,
    date_text: str | None, at: str | None, now: datetime,
) -> dict:
    """Stand je Zähler zu einem Zeitpunkt (Vorgabe jetzt). Ohne ``entity_ids`` die Liste der Seite „Zählerstände“,
    davon nur die freigegebenen."""
    numbers = {meter["entity_id"]: meter["number"] for meter in meter_reading_page.load_config(index)["meters"]}
    if date_text is not None and at is not None:
        raise _bad("use either date or at")
    moment = now.timestamp()
    if date_text is not None:
        try:
            day = date.fromisoformat(date_text)
        except ValueError:
            raise _bad("date must be YYYY-MM-DD") from None
        if not 1971 <= day.year <= 9999 or day > now.astimezone(app_tz).date():
            raise _bad("date must not be in the future")
        before = meter_reading.end_of_day(day, app_tz)
    elif at is not None:
        before = parse_time(at, "at") + 1.0
    else:
        before = moment + 1.0
    before = min(before, moment + 1.0)
    if entity_ids is None:
        rows = [row for entity_id in numbers if (row := visible(index, access, entity_id)) is not None]
    else:
        wanted = list(dict.fromkeys(part.strip() for part in entity_ids.split(",") if part.strip()))
        if not wanted or len(wanted) > MAX_ENTITIES:
            raise ExportError(400, "too_many_entities" if wanted else "bad_parameter",
                              f"entity_ids needs 1 to {MAX_ENTITIES} entities")
        rows = [visible(index, access, entity_id) for entity_id in wanted]
        if any(row is None for row in rows):
            raise ExportError(404, "unknown_entity", "unknown or not shared entity")
        if any(kind_of(row) != "counter" for row in rows):
            raise ExportError(400, "not_a_counter", "readings exist for counters only")
    cache = query_mod.QueryReadCache(hot_cache.SHARED)
    meters = []
    for row in rows:
        entity = _entity(row)
        reading = meter_reading.reading_at(
            data_dir, index, entity.entity_id, before, app_tz, now=now, read_cache=cache, with_next=False,
        ) if entity.kind == "counter" and row["first_ts"] and row["first_ts"] < before else None
        meters.append({
            "entity_id": entity.entity_id, "name": entity.name, "meter_number": numbers.get(entity.entity_id, ""),
            "unit": entity.unit, "value": None if reading is None else _round(reading.value),
            "ts": None if reading is None else _ts_out(reading.ts),
            "time": None if reading is None else iso(reading.ts, app_tz),
        })
    at_ts = min(before, moment) if at is None else before - 1.0
    return {"api_version": API_VERSION, "time_zone": app_tz.key, "at_ts": _ts_out(at_ts), "at": iso(at_ts, app_tz),
            "meters": meters}


# --- Zählerbericht --------------------------------------------------------------------------------------------------

REPORT_PERIODS = ("month", "quarter", "year")


def report_answer(
    data_dir: Path, index: Index, access: ReadAccess, app_tz: ZoneInfo, *, period: str | None, date_text: str | None,
    start: str | None, end: str | None, now: datetime,
) -> dict:
    """Verbrauch im Zeitraum für die freigegebenen Zähler der Seite „Zählerstände“, als Zahlen und als Text. Anders
    als die Seite rät die API nicht: Ein unklarer Zeitraum ist ein Fehler."""
    now = now.astimezone(app_tz)
    today = now.date()

    def day(text: str, name: str) -> date:
        try:
            value = date.fromisoformat(text)
        except ValueError:
            raise _bad(f"{name} must be YYYY-MM-DD") from None
        if not 1971 <= value.year <= 9999 or value > today:
            raise _bad(f"{name} must not be in the future")
        return value

    if start is not None or end is not None:
        if start is None or end is None or period is not None or date_text is not None:
            raise _bad("use from and to together, without period and date")
        if day(start, "from") > day(end, "to"):
            raise _bad("from must not be after to")
        params = {"from": start, "to": end}
    else:
        period = period or "month"
        if period not in REPORT_PERIODS:
            raise _bad("period must be month, quarter or year")
        if date_text is not None:
            day(date_text, "date")
        else:
            # Abgeschlossen heißt: gestern schon zu Ende. Am letzten Tag des Zeitraums läuft er noch.
            date_text = meter_reading_page.pick_day(period, today - timedelta(days=1), []).isoformat()
        params = {"pick": period, "date": date_text}
    config = meter_reading_page.load_config(index)
    meters = [meter for meter in config["meters"] if visible(index, access, meter["entity_id"]) is not None]
    data = meter_reading_report.use_report(data_dir, index, meters, config["dates"], params, app_tz, now)
    return {
        "api_version": API_VERSION, "time_zone": app_tz.key, "from": data["from_iso"], "to": data["to_iso"],
        "running": data["running"],
        "meters": [{
            "entity_id": row["entity_id"], "name": row["name"], "meter_number": row["number"],
            "unit": row["unit"] or None, **{key: value if value is None else _round(value) if key != "change_percent"
            else value for key, value in row["raw"].items()}, "note": row["note"],
        } for row in data["rows"]],
        "text": meter_reading_report.as_text(data),
    }


# --- Parameter ----------------------------------------------------------------------------------------------------


def parse_time(text: str | None, name: str) -> float:
    if text is None or text.strip() == "":
        raise _bad(f"'{name}' is required (Unix time in seconds or milliseconds)")
    try:
        value = float(text)
    except ValueError:
        raise _bad(f"'{name}' must be Unix time in seconds or milliseconds") from None
    if not math.isfinite(value) or value < 0:
        raise _bad(f"'{name}' must be Unix time in seconds or milliseconds")
    if value >= MS_THRESHOLD:
        value /= 1000.0
    if value >= _EPOCH_MAX:
        raise _bad(f"'{name}' is out of range")
    return value


def parse_request(
    index: Index, access: ReadAccess, app_tz: ZoneInfo, *, entity_ids: str | None, start: str | None,
    end: str | None, resolution: str | None, agg: str | None, format_: str | None, max_points: str | None,
    tz_name: str | None,
) -> Request:
    """Prüft alle Parameter. Reihenfolge der Fehler: Form der Parameter, dann Entitäten (404), dann Verträglichkeit."""
    ids = list(dict.fromkeys(item.strip() for item in (entity_ids or "").split(",") if item.strip()))
    if not ids:
        raise _bad("'entity_ids' is required (comma-separated)")
    if len(ids) > MAX_ENTITIES:
        raise ExportError(400, "too_many_entities", f"at most {MAX_ENTITIES} entities per request")
    for item in ids:
        try:
            validate_entity_id(item)
        except InvalidEntityIdError:
            raise _bad(f"invalid entity_id: {item[:80]}") from None
    start_ts, end_ts = parse_time(start, "start"), parse_time(end, "end")
    if start_ts >= end_ts:
        raise _bad("'start' must be before 'end'")
    resolution = resolution or "auto"
    if resolution not in RESOLUTIONS:
        raise _bad(f"'resolution' must be one of {', '.join(RESOLUTIONS)}")
    format_ = format_ or "long"
    if format_ in LATER_FORMATS:
        raise _bad(f"format '{format_}' is not available yet")
    if format_ not in FORMATS:
        raise _bad("'format' must be 'long' or 'wide'")
    if agg is not None and agg != "" and agg not in ALL_AGGS:
        raise _bad(f"'agg' must be one of {', '.join(ALL_AGGS)}")
    try:
        points = DEFAULT_MAX_POINTS if max_points in (None, "") else int(max_points)
    except ValueError:
        raise _bad(f"'max_points' must be a whole number from 1 to {MAX_POINTS}") from None
    if not 1 <= points <= MAX_POINTS:
        raise _bad(f"'max_points' must be a whole number from 1 to {MAX_POINTS}")
    if points < len(ids):
        raise _bad("'max_points' must be at least the number of entities")
    try:
        tz = energy_series.parse_tz(tz_name, app_tz)
    except energy_series.RequestError:
        raise _bad("'tz' must be an IANA time zone name") from None

    entities = []
    for item in ids:
        row = visible(index, access, item)
        if row is None:
            raise ExportError(404, "unknown_entity", f"unknown entity: {item}")
        entities.append(_entity(row))

    kinds = {entity.kind for entity in entities}
    if resolution == "auto":
        resolution = "raw" if kinds == {"state"} else _auto(start_ts, end_ts, points, len(entities))
    if resolution != "raw" and "state" in kinds:
        raise ExportError(400, "resolution_not_supported", "state entities are only available with resolution=raw")
    if format_ == "wide" and resolution == "raw":
        raise ExportError(400, "resolution_not_supported", "format=wide needs a fixed resolution, not raw")
    chosen = agg or None
    if chosen is not None and resolution != "raw":
        for entity in entities:
            if chosen not in AGGS[entity.kind]:
                raise ExportError(
                    400, "agg_not_supported", f"agg '{chosen}' is not available for {entity.entity_id} ({entity.kind})",
                )
    return Request(entities, start_ts, end_ts, resolution, chosen, points, tz, format_)


def _auto(start: float, end: float, max_points: int, count: int) -> str:
    """Die feinste Stufe, bei der das Fenster unter ``max_points`` bleibt; reicht auch ``1d`` nicht, in Teilen. Nie
    ``1M``: Kalendermonate sind ungleich lang, das käme für ein Grafana-Panel überraschend (Entscheidung 18.12.2026)."""
    for name, step in STEPS.items():
        if math.ceil((end - start // step * step) / step) * count <= max_points:
            return name
    return "1d"


# --- Abschnitte ---------------------------------------------------------------------------------------------------


def _day_start(ts: float, tz: ZoneInfo) -> int:
    local = datetime.fromtimestamp(ts, tz)
    return int(datetime(local.year, local.month, local.day, tzinfo=tz).timestamp())


def _next_day(ts: int, tz: ZoneInfo) -> int:
    local = datetime.fromtimestamp(ts, tz).date() + timedelta(days=1)
    return int(datetime(local.year, local.month, local.day, tzinfo=tz).timestamp())


def _month_start(ts: float, tz: ZoneInfo) -> int:
    local = datetime.fromtimestamp(ts, tz)
    return int(datetime(local.year, local.month, 1, tzinfo=tz).timestamp())


def _next_month(ts: int, tz: ZoneInfo) -> int:
    local = datetime.fromtimestamp(ts, tz)
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    return int(datetime(year, month, 1, tzinfo=tz).timestamp())


def bucket_range(resolution: str, start: float, end: float, tz: ZoneInfo) -> tuple[float, float]:
    """Auf Abschnitte ausgerichtetes Fenster: vom Abschnitt, der ``start`` enthält, bis hinter den, der vor ``end``
    endet. ``raw`` bleibt genau."""
    if resolution in STEPS:
        step = STEPS[resolution]
        return float(int(start) // step * step), float(math.ceil(end / step) * step)
    if resolution == "1d":
        last = _day_start(end, tz)
        return float(_day_start(start, tz)), float(last if last == end else _next_day(last, tz))
    if resolution == "1M":
        last = _month_start(end, tz)
        return float(_month_start(start, tz)), float(last if last == end else _next_month(last, tz))
    return start, end


def _day_chunks(lo: float, hi: float) -> list[tuple[float, float]]:
    """[lo, hi) in UTC-Tagen: Minuten werden tageweise gelesen (ein Monat ``1min`` wären 43 200 Abschnitte)."""
    first = int(lo) // 86400 * 86400
    return [(max(lo, float(day)), min(hi, float(day + 86400))) for day in range(first, int(math.ceil(hi)), 86400)]


def _chunks(lo: float, hi: float, tz: Any, yearly: bool) -> list[tuple[float, float]]:
    """[lo, hi) in Kalendermonaten (bzw. -jahren) von ``tz``; die Grenzen von lo/hi bleiben erhalten."""
    local = datetime.fromtimestamp(lo, tz)
    year, month = local.year, 1 if yearly else local.month
    chunks = []
    while True:
        begin = datetime(year, month, 1, tzinfo=tz).timestamp()
        if begin >= hi:
            return chunks
        year, month = (year + 1, 1) if yearly or month == 12 else (year, month + 1)
        stop = datetime(year, month, 1, tzinfo=tz).timestamp()
        if stop > lo:
            chunks.append((max(begin, lo), min(stop, hi)))


# --- Werte je Art ---------------------------------------------------------------------------------------------------


@dataclass
class _Ctx:
    data_dir: Path
    index: Index
    app_tz: ZoneInfo
    tz: ZoneInfo
    now: datetime
    cache: query_mod.QueryReadCache


def _dt(ts: float, tz: ZoneInfo) -> datetime:
    return datetime.fromtimestamp(ts, tz)


def _read_end(ctx: _Ctx, hi: float) -> float:
    """Gelesen wird höchstens bis jetzt, wie in den Charts und im Wetterdashboard (``query._window`` deckelt dort das
    Ende). Bis zum Ende des laufenden Abschnitts gelesen, zählte ein eingeschalteter Schalter die Zukunft mit (live
    gesehen: laufende Stunde 3600 s nach 52 Minuten, Dezember 24,8 Tage am 18.)."""
    return min(hi, ctx.now.timestamp())


def _raw_rows(ctx: _Ctx, entity: Entity, lo: float, hi: float, limit: int) -> list[tuple[float, dict]]:
    labels: dict[int, str] = {}
    if entity.kind == "state":
        labels = {item["idx"]: item["text"] for item in ctx.index.get_state_map(entity.entity_id)}
        labels[STATE_UNAVAILABLE_INDEX] = "unavailable"
    rows = []
    source = cleanup.iter_raw_rows(
        ctx.data_dir, ctx.index, entity.entity_id, lo, hi, ctx.app_tz,
        now=ctx.now.astimezone(ctx.app_tz), hot_rows_loader=ctx.cache.read_hot_rows,
    )
    for ts, value in itertools.islice((row[:2] for row in source if row[1] is not None), limit):
        if entity.kind == "state":
            index_value = int(round(value))
            out: Any = labels.get(index_value, str(index_value))
        elif entity.kind == "switch":
            out = 1 if value >= 0.5 else 0
        else:
            out = value
        rows.append((float(ts), {"value": out}))
    return rows


def _switch_with_zeros(ctx: _Ctx, entity: Entity, rows: list[tuple[float, dict]], starts: list[int]) -> list[tuple[float, dict]]:
    """Ein Schalter, der einen ganzen Abschnitt aus war, hat dort keine Zeile; im Export ist das 0 Sekunden, nicht
    „keine Daten“. Aufgefüllt wird ab dem Abschnitt mit dem ersten Wert bis zum Ende des Schalters bzw. bis jetzt."""
    first = float(entity.row["first_ts"])
    end = energy_series.entity_end(entity.row, ctx.now)
    last = end if end is not None else ctx.now.timestamp()
    have = {int(ts) for ts, _item in rows}
    for position, start in enumerate(starts):
        stop = starts[position + 1] if position + 1 < len(starts) else None
        if start not in have and (stop is None or stop > first) and start <= last:
            rows.append((float(start), {"value": 0.0}))
    return sorted(rows, key=lambda item: item[0])


def _step_starts(lo: float, hi: float, step: int = 3600) -> list[int]:
    return list(range(int(lo), int(hi), step)) if int(lo) % step == 0 else []


def _day_starts(lo: float, hi: float, tz: ZoneInfo, step=_next_day) -> list[int]:
    starts = [int(lo)]
    while (following := step(starts[-1], tz)) < hi:
        starts.append(following)
    return starts


def _month_starts(lo: float, hi: float, tz: ZoneInfo) -> list[int]:
    return _day_starts(lo, hi, tz, _next_month)


def _measure(agg: str, value: float | None, low: float | None, high: float | None) -> dict | None:
    if value is None:
        return None
    low = value if low is None else low
    high = value if high is None else high
    shown = {"mean": value, "min": low, "max": high}[agg]
    return {"value": _round(shown), "min": _round(low), "max": _round(high)}


def _hours(ctx: _Ctx, entity: Entity, lo: float, hi: float, agg: str) -> list[tuple[float, dict]]:
    aggregation_type = entity.row["aggregation_type"]
    if (end := _read_end(ctx, hi)) <= lo:
        return []
    rows = query_mod.hourly_rows(
        ctx.data_dir, ctx.index, entity.entity_id, aggregation_type, _dt(lo, ctx.app_tz), _dt(end, ctx.app_tz),
        ctx.app_tz, ctx.now.astimezone(ctx.app_tz), ctx.cache,
    )
    out = []
    for row in sorted(rows, key=lambda item: item.bucket_start):
        if not lo <= row.bucket_start < hi:
            continue
        if entity.kind == "switch":
            if row.on_seconds is not None:
                out.append((row.bucket_start, {"value": _round(row.on_seconds)}))
        elif (item := _measure(agg, row.value, row.min_value, row.max_value)) is not None:
            out.append((row.bucket_start, item))
    return _switch_with_zeros(ctx, entity, out, _step_starts(lo, hi)) if entity.kind == "switch" else out


def _minutes(ctx: _Ctx, entity: Entity, lo: float, hi: float, agg: str, step: int) -> list[tuple[float, dict]]:
    """Abschnitte von 1, 5 oder 15 Minuten wie die Charts in der Ansicht Stunde und Tag (``query.minute_rows``)."""
    if (end := _read_end(ctx, hi)) <= lo:
        return []
    rows = query_mod.minute_rows(
        ctx.data_dir, ctx.index, entity.entity_id, entity.row["aggregation_type"], _dt(lo, ctx.app_tz),
        _dt(end, ctx.app_tz), ctx.app_tz, ctx.now.astimezone(ctx.app_tz), step, ctx.cache,
    )
    out = []
    for row in sorted(rows, key=lambda item: item.bucket_start):
        if not lo <= row.bucket_start < hi:
            continue
        if entity.kind == "switch":
            if row.on_seconds is not None:
                out.append((float(row.bucket_start), {"value": _round(row.on_seconds)}))
        elif (item := _measure(agg, row.value, row.min_value, row.max_value)) is not None:
            out.append((float(row.bucket_start), item))
    return _switch_with_zeros(ctx, entity, out, _step_starts(lo, hi, step)) if entity.kind == "switch" else out


def _days_from_hours(
    ctx: _Ctx, entity: Entity, lo: float, hi: float, agg: str, monthly: bool = False,
) -> list[tuple[float, dict]]:
    """Tageswerte in einer anderen Zone als der App-Zone: dieselbe Rechnung wie ``query_mod._daily_points``, aber die
    Stundenzeilen in der App-Zone gelesen (Archivmonate) und erst die Tage in ``tz`` gebildet. ``monthly``: dasselbe
    für Monate in ``tz`` (die Monats-Rollups liegen in der App-Zone und passen dann nicht)."""
    start_of = _month_start if monthly else _day_start
    is_switch = entity.kind == "switch"
    read_from = lo if is_switch else lo - query_mod.DAILY_CARRY_HOURS * 3600.0
    if (end := _read_end(ctx, hi)) <= lo:
        return []
    rows = query_mod.hourly_rows(
        ctx.data_dir, ctx.index, entity.entity_id, entity.row["aggregation_type"], _dt(read_from, ctx.app_tz),
        _dt(end, ctx.app_tz), ctx.app_tz, ctx.now.astimezone(ctx.app_tz), ctx.cache,
    )
    if not is_switch:
        rows = query_mod._carry_forward_hours(rows, hi, ctx.now.timestamp())  # noqa: SLF001
    grouped: dict[int, list[rollup.FineRow]] = {}
    for row in rows:
        if not lo <= row.bucket_start < hi or ((row.on_seconds is None) if is_switch else (row.value is None)):
            continue
        grouped.setdefault(start_of(row.bucket_start, ctx.tz), []).append(row)
    out = []
    for day in sorted(grouped):
        day_rows = grouped[day]
        if is_switch:
            out.append((float(day), {"value": _round(sum(row.on_seconds for row in day_rows))}))
            continue
        measured = rollup.rows_for_extremes(day_rows)
        minima = [row.min_value for row in measured if row.min_value is not None]
        maxima = [row.max_value for row in measured if row.max_value is not None]
        item = _measure(
            agg, sum(row.value for row in day_rows) / len(day_rows), min(minima) if minima else None,
            max(maxima) if maxima else None,
        )
        out.append((float(day), item))
    if not is_switch:
        return out
    return _switch_with_zeros(ctx, entity, out, (_month_starts if monthly else _day_starts)(lo, hi, ctx.tz))


def _days(ctx: _Ctx, entity: Entity, lo: float, hi: float, agg: str) -> list[tuple[float, dict]]:
    if ctx.tz.key != ctx.app_tz.key:
        return _days_from_hours(ctx, entity, lo, hi, agg)
    if (end := _read_end(ctx, hi)) <= lo:
        return []
    points = query_mod.query_daily_series(
        ctx.data_dir, ctx.index, entity.entity_id, _dt(lo, ctx.tz), _dt(end, ctx.tz), ctx.tz,
        ctx.now.astimezone(ctx.app_tz), ctx.cache,
    )
    out = []
    for point in points:
        if not lo <= point.day_start < hi or point.value is None:
            continue
        if entity.kind == "switch":
            out.append((float(point.day_start), {"value": _round(point.value)}))
        elif (item := _measure(agg, point.value, point.min_value, point.max_value)) is not None:
            out.append((float(point.day_start), item))
    return _switch_with_zeros(ctx, entity, out, _day_starts(lo, hi, ctx.tz)) if entity.kind == "switch" else out


def _months(ctx: _Ctx, entity: Entity, lo: float, hi: float, agg: str) -> list[tuple[float, dict]]:
    """Monatswerte wie die Linien der Jahresansicht (Rollup plus laufender Monat); in einer fremden Zone aus Stunden."""
    if ctx.tz.key != ctx.app_tz.key:
        return _days_from_hours(ctx, entity, lo, hi, agg, monthly=True)
    if (end := _read_end(ctx, hi)) <= lo:
        return []
    rows = query_mod.monthly_rows(
        ctx.data_dir, ctx.index, entity.entity_id, entity.row["aggregation_type"], _dt(lo, ctx.tz), _dt(end, ctx.tz),
        ctx.tz, ctx.now.astimezone(ctx.app_tz), ctx.cache,
    )
    out = []
    for row in sorted(rows, key=lambda item: item.bucket_start):
        if not lo <= row.bucket_start < hi:
            continue
        if entity.kind == "switch":
            if row.on_seconds is not None:
                out.append((float(row.bucket_start), {"value": _round(row.on_seconds)}))
        elif (item := _measure(agg, row.value, row.min_value, row.max_value)) is not None:
            out.append((float(row.bucket_start), item))
    return _switch_with_zeros(ctx, entity, out, _month_starts(lo, hi, ctx.tz)) if entity.kind == "switch" else out


def _counter_buckets(
    ctx: _Ctx, entity: Entity, bounds: list[int], slot: int,
) -> list[tuple[float, dict]]:
    """Zuwachs je Abschnitt wie ``energy_series.entity_answer``: 0 ohne Zuwachs, fehlend vor dem ersten Wert, nach dem
    Ende eines beendeten Zählers, in der Zukunft und ganz in einer bekannten Lücke."""
    row = entity.row
    first, last_ts = float(row["first_ts"]), float(row["last_ts"] or row["first_ts"])
    end = energy_series.entity_end(row, ctx.now)
    last = end if end is not None else ctx.now.timestamp()
    lo = max(bounds[0], first // slot * slot)
    hi = min(bounds[-1], (last_ts // slot + 1) * slot)
    slots: dict[int, float] = {}
    if lo < hi:
        slots, _rollup = energy_series.slot_increments(
            ctx.data_dir, ctx.index, entity.entity_id, ctx.app_tz, lo, hi, slot, ctx.now, ctx.cache,
        )
    sums = [0.0] * (len(bounds) - 1)
    for start, value in slots.items():
        position = bisect.bisect_right(bounds, start) - 1
        if 0 <= position < len(sums):
            sums[position] += value
    gaps, _since = energy_series.known_gaps(ctx.index, row, bounds[0], bounds[-1], ctx.now)
    cover = energy_series._GapCover(gaps)  # noqa: SLF001
    out = []
    for position, total in enumerate(sums):
        start, stop = bounds[position], bounds[position + 1]
        if stop > first and start <= last and cover.reach(start) < stop:
            out.append((float(start), {"value": _round(total)}))
    return out


def _counter_hours(ctx: _Ctx, entity: Entity, lo: float, hi: float, step: int = 3600) -> list[tuple[float, dict]]:
    """Zuwachs je Stunde (bzw. je ``step`` Sekunden: 1, 5, 15 Minuten, dann immer aus den Rohwerten)."""
    return _counter_buckets(ctx, entity, list(range(int(lo), int(hi) + 1, step)), step)


def _counter_days(ctx: _Ctx, entity: Entity, lo: float, hi: float, step=_next_day) -> list[tuple[float, dict]]:
    """Zuwachs je Ortstag (bzw. mit ``step=_next_month`` je Ortsmonat): dieselben Zahlen wie im Energiedashboard."""
    bounds = [int(lo)]
    while bounds[-1] < hi:
        bounds.append(step(bounds[-1], ctx.tz))
    try:
        slot = energy_series.slot_for(bounds)
    except energy_series.RequestError:
        raise ExportError(400, "bad_parameter", "'tz' has an offset that is not a multiple of 15 minutes") from None
    return _counter_buckets(ctx, entity, bounds, slot)


def entity_rows(ctx: _Ctx, entity: Entity, request: Request, lo: float, hi: float, limit: int) -> list[tuple[float, dict]]:
    """Zeilen einer Entität in [lo, hi), nach Zeit; höchstens ``limit`` (gelesen wird abschnittsweise, mit Abbruch)."""
    row = entity.row
    if not row["first_ts"]:
        return []
    first, last = float(row["first_ts"]), float(row["last_ts"] or row["first_ts"])
    if request.resolution == "raw":
        stop = min(hi, max(last, ctx.now.timestamp()) + 1.0)
        return _raw_rows(ctx, entity, max(lo, first), stop, limit) if max(lo, first) < stop else []
    agg = request.agg or default_agg(entity.kind)
    resolution = request.resolution
    yearly = resolution in _CALENDAR
    now_ts = ctx.now.timestamp()
    # Vor dem ersten Wert gibt es nichts; nach dem letzten haben Messwerte noch gehaltene Stunden, Zähler Nullen.
    # Nichts nach jetzt lesen (ein ``end`` weit in der Zukunft ergäbe sonst Hunderte leere Monate).
    if resolution == "1M":
        begin, stop = float(_month_start(first, ctx.tz)), float(_next_month(_month_start(now_ts, ctx.tz), ctx.tz))
    elif resolution == "1d":
        begin, stop = float(_day_start(first, ctx.tz)), float(_next_day(_day_start(now_ts, ctx.tz), ctx.tz))
    else:
        step = STEPS[resolution]
        begin, stop = float(int(first) // step * step), float(math.ceil(now_ts / step) * step)
    begin, stop = max(lo, begin), min(hi, stop)
    out: list[tuple[float, dict]] = []
    # Minuten in UTC-Tagen, 1h in UTC-Monaten (Grenzen auf vollen Stunden, auch bei Zonen mit halber Stunde Versatz),
    # 1d und 1M in Jahren von tz.
    if resolution in STEPS and resolution != "1h":
        chunks = _day_chunks(begin, stop)
    else:
        chunks = _chunks(begin, stop, ctx.tz if yearly else timezone.utc, yearly)
    for chunk_lo, chunk_hi in chunks:
        if entity.kind == "counter":
            if resolution == "1M":
                part = _counter_days(ctx, entity, chunk_lo, chunk_hi, _next_month)
            elif yearly:
                part = _counter_days(ctx, entity, chunk_lo, chunk_hi)
            else:
                part = _counter_hours(ctx, entity, chunk_lo, chunk_hi, STEPS[resolution])
        elif resolution in STEPS and resolution != "1h":
            part = _minutes(ctx, entity, chunk_lo, chunk_hi, agg, STEPS[resolution])
        elif resolution == "1M":
            part = _months(ctx, entity, chunk_lo, chunk_hi, agg)
        elif yearly:
            part = _days(ctx, entity, chunk_lo, chunk_hi, agg)
        else:
            part = _hours(ctx, entity, chunk_lo, chunk_hi, agg)
        out.extend(part)
        if len(out) >= limit:
            break
    return out[:limit]


# --- Abfrage ------------------------------------------------------------------------------------------------------


#: Arten, die Home Assistant nur bei einer Änderung meldet: Ihr eigener letzter Empfang sagt nichts darüber, bis wann ihr
#: Wert feststeht (eine Pumpe, die tagelang aus ist; eine Wallbox ohne Ladung).
_CHANGE_ONLY_KINDS = ("counter", "switch", "state")


def complete_until(entities: list[Entity], now: datetime, last_received: float | None) -> float:
    """Bis wann alle Werte endgültig sind, höchstens jetzt.

    Messwerte: ihr letzter Empfang (Home Assistant meldet auch unveränderte Werte erneut). Zähler, Schalter und
    Zustände: der letzte Empfang von Home Assistant überhaupt (``last_received``, über alle Entitäten); solange
    irgendetwas ankommt, steht die Verbindung, und ohne Meldung hat sich ihr Wert nicht geändert. Fehlt der Wert, gilt
    ihr eigener letzter Empfang. Beendete Entitäten (``energy_series.entity_end``) zählen nicht, sonst bliebe der Wert
    für immer stehen."""
    now_ts = now.timestamp()
    moments = []
    for entity in entities:
        if not entity.row["last_ts"] or energy_series.entity_end(entity.row, now) is not None:
            continue
        own = entity_last_seen(entity.row) or float(entity.row["last_ts"])
        if entity.kind in _CHANGE_ONLY_KINDS and last_received is not None:
            own = max(own, last_received)
        moments.append(min(own, now_ts))
    return min(moments) if moments else now_ts


def query_answer(
    data_dir: Path, index: Index, app_tz: ZoneInfo, request: Request, now: datetime,
) -> dict:
    """Antwort von ``/api/v1/export/query`` (``long`` oder ``wide``), mit ``next_start`` für das Abholen in Teilen."""
    ctx = _Ctx(data_dir, index, app_tz, request.tz, now, query_mod.QueryReadCache())
    lo, hi = bucket_range(request.resolution, request.start, request.end, request.tz)
    limit = request.max_points + 1
    merged: list[tuple[float, int, int, dict]] = []
    for order, entity in enumerate(request.entities):
        for sequence, (ts, item) in enumerate(entity_rows(ctx, entity, request, lo, hi, limit)):
            merged.append((ts, order, sequence, item))
    merged.sort(key=lambda item: item[:3])

    next_start = None
    if len(merged) > request.max_points:
        cut = merged[request.max_points][0]
        if cut == merged[0][0]:
            # Schon der erste Zeitpunkt passt nicht (gleiche Zeitstempel bei raw): ganz ausliefern, sonst ginge es
            # nie weiter.
            cut = next((item[0] for item in merged if item[0] > cut), None)
        if cut is not None:
            merged = [item for item in merged if item[0] < cut]
            next_start = _ts_out(cut)

    answer = {
        "api_version": API_VERSION, "resolution": request.resolution, "time_zone": request.tz.key,
        "start": _ts_out(lo), "end": _ts_out(hi),
        "complete_until": _ts_out(complete_until(request.entities, now, index.get_last_received_ts())),
        "next_start": next_start,
    }
    if request.format == "wide":
        columns = wide_columns(request)
        answer["columns"] = columns
        answer["data"] = _wide_rows(request, merged, [column["key"] for column in columns])
        return answer
    data = []
    for ts, order, _sequence, item in merged:
        entity = request.entities[order]
        row = {"time": iso(ts, request.tz), "ts": _ts_out(ts), "entity_id": entity.entity_id, "name": entity.name}
        if request.resolution == "raw":
            row["unit"] = None if entity.kind == "switch" else entity.unit
        else:
            row["unit"] = _unit(entity)
            row["agg"] = request.agg or default_agg(entity.kind)
        row.update(item)
        data.append(row)
    answer["data"] = data
    return answer


def _unit(entity: Entity) -> str | None:
    return "s" if entity.kind == "switch" else entity.unit


def wide_columns(request: Request) -> list[dict]:
    """Spalten von ``format=wide``: je Entität eine mit der unveränderten ``entity_id`` als Schlüssel; Messwerte dazu
    ``<entity_id>.min`` und ``<entity_id>.max`` (Entscheidung 18.12.2026), genau wie ``long`` sie mitgibt. Eine
    ``entity_id`` hat genau einen Punkt, die Zusatzspalten fallen also nie mit einer echten Entität zusammen."""
    columns = []
    for entity in request.entities:
        agg = request.agg or default_agg(entity.kind)
        base = {"entity_id": entity.entity_id, "name": entity.name, "unit": _unit(entity)}
        columns.append({"key": entity.entity_id, **base, "agg": agg})
        if entity.kind == "measurement":
            columns.append({"key": f"{entity.entity_id}.min", **base, "agg": "min"})
            columns.append({"key": f"{entity.entity_id}.max", **base, "agg": "max"})
    return columns


def _wide_rows(request: Request, merged: list[tuple[float, int, int, dict]], keys: list[str]) -> list[dict]:
    """Eine Zeile je Zeitpunkt, an dem mindestens eine Entität einen Wert hat; alle Spalten immer da, sonst ``null``."""
    rows: dict[float, dict] = {}
    for ts, order, _sequence, item in merged:
        row = rows.get(ts)
        if row is None:
            row = rows[ts] = {"time": iso(ts, request.tz), "ts": _ts_out(ts), **dict.fromkeys(keys)}
        entity_id = request.entities[order].entity_id
        row[entity_id] = item["value"]
        if "min" in item:
            row[f"{entity_id}.min"], row[f"{entity_id}.max"] = item["min"], item["max"]
    return [rows[ts] for ts in sorted(rows)]

