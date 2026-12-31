"""Seite „Zählerstände“ (Roadmap 1.110): alle ausgewählten Zähler zu einem Stichtag.

Gewählt wird der Stichtag über die Adresse (?pick=…&date=…&time=…), die Seite wird vollständig gerendert. Liste,
Zählernummern und eigene Stichtage stehen als JSON in einer Einstellung."""

from __future__ import annotations

import json
import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from starlette.requests import Request

from . import formats
from .energie_langzeit import grid_meters
from .formatting import (
    decimals_to_int,
    entity_display_name,
    format_datetime_ts,
    format_retention,
    format_time_short,
    format_timestamp,
)
from .i18n import tr
from .storage import hot_cache, hotbuffer, meter_reading, query, rollup
from .storage.index import Index

SETTING = meter_reading.SETTING
MAX_METERS = 50
MAX_DATES = 20
MAX_NUMBER_LENGTH = 40
MAX_NAME_LENGTH = 40
#: Kürzere Fristen als zwei Jahre reichen für eine Jahresabrechnung nicht.
SHORT_RETENTION = {"30d", "90d", "365d"}
#: Ist der Stand an einer Zeitraumgrenze älter, wird mit diesem Zeitraum nicht verglichen.
GAP_AFTER = 2 * 86400.0
_YEARLY = re.compile(r"\d{2}-\d{2}", re.ASCII)
_ONCE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d", re.ASCII)
_OWN = re.compile(r"d(\d{1,2})", re.ASCII)


# --- Liste und eigene Stichtage -----------------------------------------------------------------------------------


def _valid_day(value: str) -> bool:
    try:
        if _YEARLY.fullmatch(value):
            date.fromisoformat(f"2024-{value}")  # Schaltjahr: der 29.2. ist erlaubt
            return True
        if _ONCE.fullmatch(value):
            date.fromisoformat(value)
            return True
    except ValueError:
        return False
    return False


def load_config(index: Index) -> dict:
    """Gespeicherter Stand; Unlesbares fällt weg, statt die Seite zu sperren."""
    try:
        data = json.loads(index.get_setting(SETTING, "") or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    meters, dates = data.get("meters"), data.get("dates")
    return {
        "meters": [
            {"entity_id": m["entity_id"], "number": str(m.get("number") or "")}
            for m in (meters if isinstance(meters, list) else [])
            if isinstance(m, dict) and isinstance(m.get("entity_id"), str)
        ],
        "dates": [
            {"name": d["name"], "day": d["day"]}
            for d in (dates if isinstance(dates, list) else [])
            if isinstance(d, dict) and isinstance(d.get("name"), str) and isinstance(d.get("day"), str) and _valid_day(d["day"])
        ],
    }


def save_config(index: Index, payload: dict) -> dict:
    """Prüft und speichert; ValueError mit Meldung, dann bleibt der alte Stand."""
    meters = payload.get("meters") or []
    dates = payload.get("dates") or []
    if not isinstance(meters, list) or not isinstance(dates, list) or len(meters) > MAX_METERS or len(dates) > MAX_DATES:
        raise ValueError(tr("Zu viele oder ungültige Einträge."))
    seen: set[str] = set()
    clean_meters = []
    known = index.get_entities([m["entity_id"] for m in meters if isinstance(m, dict) and isinstance(m.get("entity_id"), str)])
    stored = {m["entity_id"] for m in load_config(index)["meters"]}
    for meter in meters:
        entity_id = meter.get("entity_id") if isinstance(meter, dict) else None
        if not isinstance(entity_id, str):
            raise ValueError(tr("Zu viele oder ungültige Einträge."))
        entity = known.get(entity_id)
        # Ein schon gelisteter Zähler darf stehen bleiben, auch gelöscht oder mit inzwischen anderem Typ.
        is_counter = entity_id in stored or (entity is not None and entity["aggregation_type"] == "counter")
        if not is_counter or entity_id in seen:
            raise ValueError(tr("Zu viele oder ungültige Einträge."))
        seen.add(entity_id)
        clean_meters.append({"entity_id": entity_id, "number": str(meter.get("number") or "").strip()[:MAX_NUMBER_LENGTH]})
    clean_dates = []
    for entry in dates:
        name = str(entry.get("name") or "").strip() if isinstance(entry, dict) else ""
        day = str(entry.get("day") or "") if isinstance(entry, dict) else ""
        if not name or len(name) > MAX_NAME_LENGTH or not _valid_day(day):
            raise ValueError(tr("Jeder Stichtag braucht einen Namen und ein gültiges Datum."))
        clean_dates.append({"name": name, "day": day})
    config = {"meters": clean_meters, "dates": clean_dates}
    index.set_setting(SETTING, json.dumps(config, ensure_ascii=False))
    return config


def energy_groups(index: Index) -> list[dict]:
    """Zähler aus dem Energiedashboard zum Auswählen: nach Netz, Erzeuger, Speicher, Verbraucher, jeder einmal mit
    seiner ersten Rolle. Was nicht (mehr) als Zähler im Archiv steht, fehlt."""
    from .energiedashboard_routes import _load_config  # spät: das Modul ist groß

    config = _load_config(index)
    speicher = config.get("speicher") or []
    groups = [
        ("netz", tr("Netz"), [(e, tr("Bezug")) for e in grid_meters(config, "netzbezug")]
         + [(e, tr("Einspeisung")) for e in grid_meters(config, "einspeisung")]),
        ("erzeuger", tr("Erzeuger"), [(row.get("entity_id"), tr("Erzeugung")) for row in config.get("erzeuger") or []]),
        ("speicher", tr("Speicher"), [pair for row in speicher for pair in
                                      ((row.get("laden_entity_id"), tr("Laden")), (row.get("entladen_entity_id"), tr("Entladen")))]),
        ("verbraucher", tr("Verbraucher"), [(row.get("entity_id"), tr("Verbrauch")) for row in config.get("verbraucher") or []]),
    ]
    known = index.get_entities([e for _, _, members in groups for e, _ in members if e])
    seen: set[str] = set()
    result = []
    for key, label, members in groups:
        meters = []
        for entity_id, role in members:
            entity = known.get(entity_id)
            if entity is None or entity["aggregation_type"] != "counter" or entity_id in seen:
                continue
            seen.add(entity_id)
            name = entity_display_name(entity_id, entity["friendly_name"], entity["custom_name"])
            meters.append({"entity_id": entity_id, "name": name, "role": role})
        if meters:
            result.append({"key": key, "label": label, "meters": meters})
    return result


def energy_choice(data_dir: Path, index: Index, tz: ZoneInfo, now: datetime | None = None) -> list[dict]:
    """``energy_groups`` mit dem aktuellen Stand je Zähler: Er zeigt, was sich zum Ablesen eignet."""
    now = now or datetime.now(tz)
    groups = energy_groups(index)
    meters = [meter for group in groups for meter in group["meters"]]
    config = {"meters": [{"entity_id": m["entity_id"], "number": ""} for m in meters]}
    for meter, row in zip(meters, rows(data_dir, index, config, resolve_moment({}, [], now), tz, now), strict=True):
        meter.update(value=row["value"], unit=row["unit"])
    return groups


# --- Stichtag -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Moment:
    day: date
    time: str
    before_ts: float
    is_now: bool
    pick: str


def _month_end(year: int, month: int) -> date:
    """Letzter Tag des Monats; ``month`` darf über das Jahr hinausreichen (0 = Dezember davor)."""
    year, month = year + (month - 1) // 12, (month - 1) % 12 + 1
    return date(year, month, monthrange(year, month)[1])


def _yearly(day: str, year: int) -> date:
    month, number = int(day[:2]), int(day[3:])
    return date(year, month, min(number, monthrange(year, month)[1]))


def _own(pick: str, dates: list[dict]) -> str | None:
    match = _OWN.fullmatch(pick)
    return dates[int(match.group(1))]["day"] if match and int(match.group(1)) < len(dates) else None


def pick_day(pick: str, today: date, dates: list[dict]) -> date | None:
    """Jüngster schon erreichter Tag der Schnellwahl; None, wenn es keinen gibt (einmaliger Stichtag in der Zukunft)."""
    if pick == "month":
        return today if today == _month_end(today.year, today.month) else _month_end(today.year, today.month - 1)
    if pick == "quarter":
        end = _month_end(today.year, (today.month + 2) // 3 * 3)
        return end if today == end else _month_end(today.year, (today.month - 1) // 3 * 3)
    if pick == "year":
        return today if (today.month, today.day) == (12, 31) else date(today.year - 1, 12, 31)
    own = _own(pick, dates)
    if own is None:
        return None
    if _ONCE.fullmatch(own):
        day = date.fromisoformat(own)
        return day if day <= today else None
    day = _yearly(own, today.year)
    return day if day <= today else _yearly(own, today.year - 1)


def neighbour(day: date, pick: str, direction: int, dates: list[dict]) -> date:
    """Der Stichtag davor (-1) oder danach (+1) in der Art der aktiven Schnellwahl."""
    if pick == "month":
        return _month_end(day.year, day.month + direction)
    if pick == "quarter":
        return _month_end(day.year, (day.month + 2) // 3 * 3 + 3 * direction)
    if pick == "year":
        return date(day.year + direction, 12, 31)
    own = _own(pick, dates)
    if own is not None and _YEARLY.fullmatch(own):
        return _yearly(own, day.year + direction)
    return day + timedelta(days=direction)


def resolve_moment(params, dates: list[dict], now: datetime) -> Moment:
    """Stichtag aus der Adresse. Unbrauchbares und Zukünftiges ergibt „Jetzt“."""
    today = now.date()
    pick = params.get("pick") or ""
    if pick not in ("month", "quarter", "year") and _own(pick, dates) is None:
        pick = ""
    raw = params.get("date") or ""
    day = None
    if _ONCE.fullmatch(raw):
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            day = None
    if day is None and pick:
        day = pick_day(pick, today, dates)
    latest = now.timestamp() + 1.0
    if day is None or day > today or day.year < 1971:
        return Moment(today, "", latest, True, "")
    clock = params.get("time") or ""
    if not _TIME.fullmatch(clock):
        clock = ""
    if clock:
        # fold=1: In der doppelten Stunde der Zeitumstellung ist der zweite Durchlauf gemeint.
        chosen = datetime.combine(day, datetime.strptime(clock, "%H:%M").time(), now.tzinfo).replace(fold=1).timestamp()
        if chosen <= now.timestamp():
            # Die gewählte Minute zählt mit: gesucht wird vor dem Beginn der nächsten.
            return Moment(day, clock, min(chosen + 60.0, latest), False, pick)
        clock = ""  # Uhrzeit, die erst noch kommt
    return Moment(day, "", min(meter_reading.end_of_day(day, now.tzinfo), latest), day == today, pick)


# --- Anzeige ------------------------------------------------------------------------------------------------------


def _decimal(value: float) -> Decimal:
    # Rechenrauschen wie 1.1289999999999998 darf beim Abschneiden keine Stelle kosten.
    return Decimal(repr(round(float(value), 9)))


def truncate(value: float | Decimal, decimals: int | None) -> tuple[str, str]:
    """(Vorkommastellen, Nachkommastellen), abgeschnitten: Ein Zählerstand zeigt nie mehr, als gemessen wurde."""
    exact = value if isinstance(value, Decimal) else _decimal(value)
    digits = 3 if decimals is None else decimals
    with localcontext() as context:
        context.prec = 400  # auch ein Ausreißer wie 3.4e38 darf die Seite nicht sperren
        text = f"{exact.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_DOWN):f}"
    whole, _, fraction = text.partition(".")
    if decimals is None:
        fraction = fraction.rstrip("0")
    if whole == "-0" and not fraction.strip("0"):
        whole = "0"
    return whole, fraction


def _text(parts: tuple[str, str], *, grouped: bool) -> str:
    seps = formats.number_separators()
    whole, fraction = parts
    if grouped and seps["thousands"]:
        sign, digits = ("-", whole[1:]) if whole.startswith("-") else ("", whole)
        whole = sign + f"{int(digits):,}".replace(",", seps["thousands"])
    return f"{whole}{seps['decimal']}{fraction}" if fraction else whole


def rows(data_dir: Path, index: Index, config: dict, moment: Moment, tz: ZoneInfo, now: datetime) -> list[dict]:
    """Eine Zeile je gelistetem Zähler."""
    cache = query.QueryReadCache(hot_cache.SHARED)
    entities = index.get_entities([m["entity_id"] for m in config["meters"]])
    result = []
    fractions: list[tuple[dict, str]] = []
    for meter in config["meters"]:
        entity_id = meter["entity_id"]
        entity = entities.get(entity_id)
        row = {"entity_id": entity_id, "name": entity_id, "number": meter["number"], "unit": "",
               "value": None, "pad": "", "copy_value": "", "measured": "", "date": "", "time": "", "note": "", "warn": False}
        result.append(row)
        if entity is None:
            row.update(note=tr("Nicht mehr im Archiv"), warn=True)
            continue
        row.update(name=entity_display_name(entity_id, entity["friendly_name"], entity["custom_name"]), unit=entity["unit"] or "")
        reading = meter_reading.reading_at(data_dir, index, entity_id, moment.before_ts, tz, now=now, read_cache=cache)
        if reading is None:
            first = entity["first_ts"]
            if first is None:
                row["note"] = tr("Noch keine Werte")
            elif first >= moment.before_ts:
                note = tr("Archiv beginnt am {date}", date=format_datetime_ts(first, tz))
                if entity["retention"] != "unlimited":
                    note += " · " + tr("Aufbewahrung: {value}", value=format_retention(entity["retention"]))
                row.update(note=note, warn=True)
            else:
                row["note"] = tr("Kein Wert vor diesem Zeitpunkt")
            continue
        decimals = decimals_to_int(entity["decimals"])
        parts = truncate(reading.value, decimals)
        fractions.append((row, parts[1]))
        row.update(value=_text(parts, grouped=True), copy_value=_text(parts, grouped=False),
                   measured=format_datetime_ts(reading.ts, tz), date=format_timestamp(reading.ts, tz),
                   time=format_time_short(reading.ts, tz))
        if reading.next_ts is None:
            continue
        when = format_datetime_ts(reading.next_ts, tz)
        difference = _decimal(reading.next_value) - _decimal(reading.value)
        if not difference:
            row["note"] = tr("unverändert bis {date}", date=when)
        else:
            amount = _text(truncate(difference, decimals), grouped=True)
            sign = "+" if difference > 0 else ""
            row.update(note=tr("nächster Wert {date}: {amount}", date=when, amount=f"{sign}{amount} {row['unit']}".strip()), warn=True)
    _pad(fractions)
    return result


def _pad(fractions: list[tuple[dict, str]]) -> None:
    """Unsichtbarer Platzhalter hinter jedem Stand, damit die Kommas untereinander stehen."""
    longest = max((len(fraction) for _, fraction in fractions), default=0)
    separator = formats.number_separators()["decimal"]
    for row, fraction in fractions:
        missing = "0" * (longest - len(fraction))
        row["pad"] = separator + missing if missing and not fraction else missing


# --- Änderung und Verlauf -----------------------------------------------------------------------------------------

#: Gezeigte Zeiträume je Takt; eigene jährliche Stichtage zählen wie Jahre.
SPAN = {"month": 12, "quarter": 8}
PER_YEAR = {"month": 12, "quarter": 4}


def _percent(current: Decimal | None, before: Decimal | None) -> int | None:
    """Veränderung gegenüber demselben Zeitraum ein Jahr zuvor."""
    if current is None or before is None or current < 0 or before <= 0:
        return None
    return round((current - before) / before * 100)


def _directions(index: Index) -> dict[str, str]:
    """Ob mehr günstig ("up") oder ungünstig ("down") ist, nach der Rolle im Energiedashboard. Was dort fehlt,
    bleibt ohne Wertung."""
    from .energiedashboard_routes import _load_config  # spät: das Modul ist groß

    config = _load_config(index)

    def of(key: str) -> list:
        return [row.get("entity_id") for row in config.get(key) or []]

    result = dict.fromkeys(of("verbraucher") + list(grid_meters(config, "netzbezug")), "down")
    result.update(dict.fromkeys(of("erzeuger") + list(grid_meters(config, "einspeisung")), "up"))
    return result


def _percent_text(percent: int | None) -> str:
    """Wie in den Vergleichstabellen: Pfeil und echtes Minus."""
    if percent is None:
        return ""
    if percent == 0:
        return "± 0 %"
    if percent > 999:
        return "▲ > 999 %"
    return f"▲ +{percent} %" if percent > 0 else f"▼ −{-percent} %"


def _tone(percent: int | None, better: str | None) -> str:
    if not percent or not better:
        return ""
    return "good" if (percent > 0) == (better == "up") else "bad"


def _change_text(gain: Decimal | None, decimals: int | None = None) -> str | None:
    """Ein Zuwachs braucht weniger Stellen als ein Stand: ab 100 keine, unter 1 bis zu drei, nie mehr als der Zähler."""
    if gain is None:
        return None
    size = abs(gain)
    digits = 0 if size >= Decimal("99.95") else 1 if size >= Decimal("9.995") else 2 if size >= Decimal("0.9995") else 3
    if decimals is not None:
        digits = min(digits, decimals)
    with localcontext() as context:
        context.prec = 400
        rounded = gain.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    text = _text(truncate(rounded, None), grouped=True)
    return "+" + text if rounded > 0 else text.replace("-", "−")


def _gain(data_dir: Path, index: Index, entity_id: str, start_ts: float, end_ts: float, difference: Decimal,
          stale: list[tuple[float, float]], tz: ZoneInfo, now: datetime, cache) -> Decimal:
    """Zuwachs in [start, end) nach der Zählerregel der App, aus denselben Monats- und Tageswerten wie die Charts
    (Rücksetzer zählen wie dort). Gibt es keine solchen Werte, gilt der Unterschied der beiden Stände."""
    start, end = datetime.fromtimestamp(start_ts, tz), datetime.fromtimestamp(end_ts, tz)
    current = now.astimezone(tz).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    # Ein noch nicht archivierter früherer Monat hat keine Rollups: ab ihm wird wie im laufenden Monat gerechnet.
    waiting = [first for first, following in stale if first < end_ts and following > start_ts]
    if waiting:
        current = min(current, datetime.fromtimestamp(min(waiting), tz))
    found = []
    if start < current:  # archivierte Monate aus den Rollups
        found = query._month_rows_until(  # noqa: SLF001
            data_dir, index, entity_id, "counter", start, min(end, current), tz, now, cache)
        if not found:
            return difference
    if end > current:  # der laufende (und ein noch wartender) Monat steht in keinem Rollup
        found += query._counter_sections(  # noqa: SLF001
            data_dir, index, entity_id, max(start, current), end, tz, now, rollup.named_bucket_key(tz, "monat"),
            cache, query.RowBudget(query.MAX_RAW_SCAN_ROWS))
    values = [item.value for item in found if item.value is not None]
    return _decimal(sum(values)) if values else difference


def _unarchived(data_dir: Path, entity_id: str, tz: ZoneInfo, now: datetime) -> list[tuple[float, float]]:
    """(Beginn, Ende) der früheren Monate, die noch nicht im Archiv stehen."""
    result = []
    for path in hotbuffer.find_stale_hot_files(data_dir, entity_id, now.timestamp(), tz):
        year, month = int(path.stem[-7:-3]), int(path.stem[-2:])
        result.append((datetime(year, month, 1, tzinfo=tz).timestamp(),
                       datetime(year + month // 12, month % 12 + 1, 1, tzinfo=tz).timestamp()))
    return result


def year_before_day(day: date) -> date:
    """Derselbe Tag ein Jahr früher; ein Monatsletzter bleibt Monatsletzter (28.02.2029 → 29.02.2028)."""
    length = monthrange(day.year - 1, day.month)[1]
    last = day.day == monthrange(day.year, day.month)[1]
    return date(day.year - 1, day.month, length if last else min(day.day, length))


def _year_before(moment_ts: float, tz: ZoneInfo) -> float:
    at = datetime.fromtimestamp(moment_ts, tz)
    if (at.hour, at.minute, at.second) == (0, 0, 0):
        # Ein Tagesende: den Tag davor verschieben, sonst fehlt um den 28.02. eines Schaltjahres ein Tag.
        return meter_reading.end_of_day(year_before_day(at.date() - timedelta(days=1)), tz)
    return at.replace(year=at.year - 1, day=min(at.day, monthrange(at.year - 1, at.month)[1])).timestamp()


def period_reader(data_dir: Path, index: Index, entity_id: str, first_ts: float, tz: ZoneInfo, now: datetime, cache):
    """(stand, gained) eines Zählers für Zeitraumgrenzen: ``stand(ts)`` = (Wert, Messzeit) oder None,
    ``gained(älter, neuer, start_ts, end_ts)`` = Zuwachs nach der Zählerregel der App."""
    unarchived = _unarchived(data_dir, entity_id, tz, now)

    def stand(before_ts: float) -> tuple[Decimal, float] | None:
        if before_ts <= first_ts:
            return None
        reading = meter_reading.reading_at(
            data_dir, index, entity_id, before_ts, tz, now=now, read_cache=cache, with_next=False)
        return None if reading is None else (_decimal(reading.value), reading.ts)

    def gained(older: tuple | None, newer: tuple | None, start_ts: float, end_ts: float) -> Decimal | None:
        if older is None or newer is None:
            return None
        return _gain(data_dir, index, entity_id, start_ts, end_ts, newer[0] - older[0], unarchived, tz, now, cache)

    return stand, gained


def stale(point: tuple | None, at: float, after: float = GAP_AFTER) -> bool:
    """Ist der Stand an einer Grenze so alt, dass sich der Zeitraum nicht vergleichen lässt?"""
    return point is not None and at - point[1] > after


def add_history(data_dir: Path, index: Index, meter_rows: list[dict], moment: Moment, dates: list[dict],
                tz: ZoneInfo, now: datetime) -> dict:
    """Ergänzt je Zeile Zuwachs seit dem vorigen Stichtag, Balken und frühere Stichtage; liefert die Spaltenköpfe.

    Der Takt folgt der Schnellwahl; „Jetzt“, ein freier Tag und ein einmaliger Stichtag zählen in Monaten."""
    own = _own(moment.pick, dates)
    kind = moment.pick if moment.pick in SPAN or moment.pick == "year" or (own and _YEARLY.fullmatch(own)) else "month"
    span, per_year = SPAN.get(kind, 5), PER_YEAR.get(kind, 1)
    days = [pick_day(kind, moment.day - timedelta(days=1), dates)]
    while len(days) < span + per_year:
        days.append(neighbour(days[-1], kind, -1, dates))
    full = pick_day(kind, moment.day, dates) == moment.day and moment.before_ts >= meter_reading.end_of_day(moment.day, tz)
    moments = [moment.before_ts] + [meter_reading.end_of_day(day, tz) for day in days]
    # Ein angebrochener Zeitraum wird nur mit demselben Stück aus dem Vorjahr verglichen.
    period_note = "" if full else tr("läuft noch") if moment.before_ts >= now.timestamp() else tr("Teilzeitraum")
    directions = _directions(index)
    labels = [formats.format_date(datetime.combine(day, datetime.min.time())) for day in [moment.day, *days]]

    cache = query.QueryReadCache(hot_cache.SHARED)
    entities = index.get_entities([row["entity_id"] for row in meter_rows])
    for row in meter_rows:
        row.update(change=None, compare="", tone="", since="", bars=[], history=[])
        entity = entities.get(row["entity_id"])
        if entity is None or entity["first_ts"] is None:
            continue
        decimals = decimals_to_int(entity["decimals"])
        stand, gained = period_reader(data_dir, index, row["entity_id"], entity["first_ts"], tz, now, cache)

        points = [stand(before_ts) for before_ts in moments]
        values = [None if point is None else point[0] for point in points]
        gains = [gained(points[i + 1], points[i], moments[i + 1], moments[i]) for i in range(len(moments) - 1)]
        gaps = [stale(points[i], moments[i]) or stale(points[i + 1], moments[i + 1]) for i in range(len(gains))]
        priors = [(gains[i + per_year], gaps[i + per_year]) for i in range(span)]
        if not full:
            then_ts = _year_before(moment.before_ts, tz)
            then = stand(then_ts)
            priors[0] = (gained(points[per_year + 1], then, moments[per_year + 1], then_ts),
                         stale(then, then_ts) or stale(points[per_year + 1], moments[per_year + 1]))
        percents = [_percent(gains[i], priors[i][0]) for i in range(span)]
        # Nach einer Datenlücke sähe der Vergleich wie Sparen oder Mehrverbrauch aus.
        lacking = [percents[i] is not None and (gaps[i] or priors[i][1]) for i in range(span)]
        percents = [None if lacking[i] else percents[i] for i in range(span)]
        if values[0] is not None and values[1] is None and entity["first_ts"] >= moments[1]:
            row["since"] = tr("erst seit {date}", date=formats.format_date(datetime.fromtimestamp(entity["first_ts"], tz)))
        top = max((gain for gain in gains[:span] if gain is not None and gain > 0), default=None)
        better = directions.get(row["entity_id"])

        history = []
        for i in range(span):
            if values[i] is None:
                break
            gain, percent = gains[i], percents[i]
            bar = max(4, round(gain / top * 100)) if top and gain is not None and gain > 0 else 0
            history.append({"date": labels[i], "value": _text(truncate(values[i], decimals), grouped=True),
                            "change": _change_text(gain, decimals), "bar": bar,
                            "percent": tr("Lücke") if lacking[i] else _percent_text(percent), "tone": _tone(percent, better)})
        if not any(entry["change"] is not None for entry in history):
            continue
        bars = [{"height": entry["bar"], "title": f"{entry['date']}: {entry['change'] or '—'} {row['unit']}".strip()}
                for entry in reversed(history)]
        compare = _percent_text(percents[0])
        row.update(change=history[0]["change"], tone=_tone(percents[0], better), history=history,
                   compare=tr("{delta} zum Vorjahr", delta=compare) if compare else tr("Datenlücke") if lacking[0] else "",
                   bars=[{"height": 0, "title": ""}] * (span - len(bars)) + bars)

    title = {"month": tr("{count} Monate", count=span), "quarter": tr("{count} Quartale", count=span)}
    return {
        "since_label": tr("Seit {date}", date=labels[1]),
        "span_label": title.get(kind, tr("{count} Jahre", count=span)),
        "has_history": any(row["history"] or row["since"] for row in meter_rows),
        "period_note": period_note,
    }


def _url(pick: str, day: date | None, clock: str) -> str:
    params = {key: value for key, value in (("pick", pick), ("date", day.isoformat() if day else ""), ("time", clock)) if value}
    return f"?{urlencode(params)}" if params else "?"


def context(data_dir: Path, index: Index, params, tz: ZoneInfo, now: datetime | None = None) -> dict:
    now = now or datetime.now(tz)
    today = now.date()
    config = load_config(index)
    dates = config["dates"]
    moment = resolve_moment(params, dates, now)
    fixed = [("month", tr("Monatsende")), ("quarter", tr("Quartalsende")), ("year", tr("Jahresende"))]
    own = [(f"d{number}", entry["name"]) for number, entry in enumerate(dates)]
    chips = [{"label": tr("Jetzt"), "url": "?", "active": moment.is_now and not moment.pick}]
    for pick, label in fixed + own:
        reachable = pick_day(pick, today, dates) is not None
        chips.append({"label": label, "url": _url(pick, None, "") if reachable else "", "active": moment.pick == pick})
    # Ein einmaliger Stichtag hat keine Nachbarn seiner Art: Die Pfeile gehen tageweise und lassen ihn los.
    own = _own(moment.pick, dates)
    step = "" if own is not None and _ONCE.fullmatch(own) else moment.pick
    previous = neighbour(moment.day, step, -1, dates)
    following = neighbour(moment.day, step, 1, dates)
    hint = tr("Letzter gespeicherter Wert je Zähler.")
    if not moment.is_now:
        if moment.time:
            hint = tr("Letzter Wert bis {time} Uhr", time=moment.time)
        else:
            end = datetime.fromtimestamp(meter_reading.end_of_day(moment.day, tz), tz)
            hint = tr("Ende des Tages, entspricht {date}, 00:00 Uhr", date=formats.format_date(end))
    meter_rows = rows(data_dir, index, config, moment, tz, now)
    history = add_history(data_dir, index, meter_rows, moment, dates, tz, now)
    counters = index.list_entities(type_filter="counter", sort="entity_id")
    options = [
        {"entity_id": e["entity_id"], "label": entity_display_name(e["entity_id"], e["friendly_name"], e["custom_name"]),
         "unit": e["unit"], "aggregation_type": e["aggregation_type"],
         "warning": tr("Aufbewahrung nur {value}: Ältere Werte werden gelöscht.", value=format_retention(e["retention"]))
         if e["retention"] in SHORT_RETENTION else ""}
        for e in counters
    ]
    firsts = [e["first_ts"] for e in counters if e["first_ts"] is not None]
    return {
        **history,
        "rows": meter_rows, "config": config, "options": options, "chips": chips,
        "moment": moment, "date_label": formats.format_date(datetime.combine(moment.day, datetime.min.time())),
        "date_iso": moment.day.isoformat(), "hint": hint,
        "previous_url": _url(step, previous, moment.time) if previous.year >= 1971 else "",
        "next_url": _url(step, following, moment.time) if following <= today else "",
        "first_date": datetime.fromtimestamp(min(firsts), tz).date().isoformat() if firsts else today.isoformat(),
        "today": today.isoformat(),
        "date_chosen": bool(moment.pick) or not moment.is_now,
        "has_numbers": any(row["number"] for row in meter_rows),
        "has_notes": any(row["note"] for row in meter_rows),
        "report_query": urlencode({key: value for key in ("pick", "date", "time") if (value := params.get(key))}),
        "energy_count": sum(len(group["meters"]) for group in energy_groups(index)),
        "counter_count": len(counters),
    }


def make_router(get_index, templates, data_dir: Path, tz: ZoneInfo) -> APIRouter:
    router = APIRouter()

    @router.get("/zaehlerstaende")
    def meter_readings_page(request: Request):
        return templates.TemplateResponse(
            request, "meter_readings.html", context(data_dir, get_index(), request.query_params, tz),
        )

    @router.post("/zaehlerstaende/config")
    def meter_readings_save(payload: dict):
        try:
            save_config(get_index(), payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"ok": True}

    @router.get("/zaehlerstaende/energy")
    def meter_readings_energy():
        return {"groups": energy_choice(data_dir, get_index(), tz)}

    return router
