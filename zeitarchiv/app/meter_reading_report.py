"""Berichte zu den Zählerständen (Roadmap 1.110), gedruckt über den Browser.

Ableseprotokoll (ein Stichtag) und Verbrauch im Zeitraum (Anfangs- und Endstand, Vorjahr, Monatswerte). Stände und
Zuwächse rechnet meter_reading_page, damit Seite und Bericht nie verschiedene Zahlen zeigen."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from starlette.requests import Request

from . import formats
from . import meter_reading_page as page
from .formatting import decimals_to_int, entity_display_name
from .i18n import tr
from .storage import hot_cache, meter_reading, query
from .storage.index import Index
from .storage.manual_reading import inactive_after_days

#: Mehr Monatsspalten als zwei Jahre liest niemand; längere freie Zeiträume bekommen keine Monatswerte.
MAX_MONTHS = 24


def _date_text(day: date) -> str:
    return formats.format_date(datetime.combine(day, datetime.min.time()))


def _parse_day(value: str | None) -> date | None:
    try:
        day = date.fromisoformat(value or "")
    except ValueError:
        return None
    return day if day.year >= 1971 else None


def _link(**params: str) -> str:
    query_text = urlencode({key: value for key, value in params.items() if value})
    return f"?{query_text}" if query_text else "?"


# --- Ableseprotokoll ----------------------------------------------------------------------------------------------


def _reading(data_dir: Path, index: Index, config: dict, params, tz: ZoneInfo, now: datetime) -> dict:
    dates = config["dates"]
    moment = page.resolve_moment(params, dates, now)
    fixed = [("month", tr("Monatsende")), ("quarter", tr("Quartalsende")), ("year", tr("Jahresende"))]
    chips = [{"label": tr("Jetzt"), "url": "?", "active": moment.is_now and not moment.pick}]
    for pick, label in fixed + [(f"d{number}", entry["name"]) for number, entry in enumerate(dates)]:
        reachable = page.pick_day(pick, now.date(), dates) is not None
        chips.append({"label": label, "url": _link(pick=pick) if reachable else "", "active": moment.pick == pick})
    if moment.is_now or moment.time:
        clock = moment.time or now.strftime("%H:%M")
        subtitle = tr("Stand am {date}, {time} Uhr", date=_date_text(moment.day), time=clock)
    else:
        subtitle = tr("Stichtag {date}, Ende des Tages", date=_date_text(moment.day))
    return {
        "kind": "reading", "title": tr("Zählerstände"), "subtitle": subtitle, "landscape": False, "chips": chips,
        "rows": page.rows(data_dir, index, config, moment, tz, now), "date_iso": moment.day.isoformat(),
        "date_label": _date_text(moment.day),
        "pick": moment.pick, "date": params.get("date") or "", "time": moment.time,
    }


# --- Verbrauch im Zeitraum ----------------------------------------------------------------------------------------


def _period(params, dates: list[dict], now: datetime) -> dict:
    """Zeitraum aus der Adresse: frei (from/to, beide Tage zählen mit) oder nach Schnellwahl (date = Stichtag am Ende).
    Vorgabe ist das letzte abgeschlossene Jahr."""
    today, tz = now.date(), now.tzinfo
    pick = params.get("pick") or ""
    own = page._own(pick, dates)  # noqa: SLF001
    if pick not in ("month", "quarter", "year") and not (own and page._YEARLY.fullmatch(own)):  # noqa: SLF001
        pick = "year"
    first, last = _parse_day(params.get("from")), _parse_day(params.get("to"))
    free = first is not None and last is not None and first <= last and first <= today
    if free:
        start_day, until, pick = first - timedelta(days=1), min(last, today), ""
    else:
        # Vorgabe ist der letzte abgeschlossene Zeitraum: am letzten Tag selbst läuft er noch.
        until = page.pick_day(pick, today - timedelta(days=1), dates)
        chosen = _parse_day(params.get("date"))
        if chosen is not None and chosen <= today + timedelta(days=366):
            at = page.pick_day(pick, chosen, dates)
            if at != chosen:
                at = page.neighbour(at, pick, 1, dates)
            if page.neighbour(at, pick, -1, dates) < today:
                until = at
        start_day = page.neighbour(until, pick, -1, dates)
    end_of_until = meter_reading.end_of_day(until, tz)
    running = end_of_until > now.timestamp()
    previous = following = ""
    if not free:
        if start_day.year >= 1971:
            previous = _link(kind="use", pick=pick, date=start_day.isoformat())
        if until < today:
            following = _link(kind="use", pick=pick, date=page.neighbour(until, pick, 1, dates).isoformat())
    return {
        "pick": pick, "start_day": start_day, "end_day": min(until, today),
        "start_ts": meter_reading.end_of_day(start_day, tz), "end_ts": min(end_of_until, now.timestamp() + 1.0),
        "running": running, "previous_url": previous, "next_url": following,
    }


def _segments(start_ts: float, end_ts: float, tz: ZoneInfo) -> list[float]:
    """Grenzen der Kalendermonate im Zeitraum; leer, wenn es nur einer ist oder zu viele sind."""
    bounds = [start_ts]
    at = datetime.fromtimestamp(start_ts, tz)
    while len(bounds) <= MAX_MONTHS:
        at = datetime(at.year + at.month // 12, at.month % 12 + 1, 1, tzinfo=tz)
        if at.timestamp() >= end_ts:
            break
        bounds.append(at.timestamp())
    return [] if len(bounds) < 2 or len(bounds) > MAX_MONTHS else [*bounds, end_ts]


def _use(data_dir: Path, index: Index, config: dict, params, tz: ZoneInfo, now: datetime) -> dict:
    dates = config["dates"]
    period = _period(params, dates, now)
    start_ts, end_ts = period["start_ts"], period["end_ts"]
    before_start, before_end = page._year_before(start_ts, tz), page._year_before(end_ts, tz)  # noqa: SLF001
    bounds = _segments(start_ts, end_ts, tz)
    directions = page._directions(index)  # noqa: SLF001
    cache = query.QueryReadCache(hot_cache.SHARED)
    entities = index.get_entities([meter["entity_id"] for meter in config["meters"]])
    rows, monthly = [], []
    for meter in config["meters"]:
        entity_id = meter["entity_id"]
        entity = entities.get(entity_id)
        row = {"entity_id": entity_id, "name": entity_id, "number": meter["number"], "unit": "", "start": None,
               "end": None, "gain": None, "prior": None, "percent": "", "tone": "", "note": "",
               "raw": dict.fromkeys(("start", "end", "gain", "prior", "change_percent"))}
        rows.append(row)
        if entity is None:
            row["note"] = tr("Nicht mehr im Archiv")
            continue
        row.update(name=entity_display_name(entity_id, entity["friendly_name"], entity["custom_name"]), unit=entity["unit"] or "")
        if entity["first_ts"] is None:
            row["note"] = tr("Noch keine Werte")
            continue
        decimals = decimals_to_int(entity["decimals"])
        # Von Hand abgelesen heißt ein Wert im Monat: Dort ist erst ein ausgebliebener Ablesetermin eine Lücke.
        gap_after = inactive_after_days(entity, page.GAP_AFTER / 86400) * 86400
        stand, gained = page.period_reader(data_dir, index, entity_id, entity["first_ts"], tz, now, cache)
        start, end = stand(start_ts), stand(end_ts)
        for key, point in (("start", start), ("end", end)):
            if point is not None:
                row["raw"][key] = float(point[0])
                row[key] = page._text(page.truncate(point[0], decimals), grouped=True)  # noqa: SLF001
        gain = gained(start, end, start_ts, end_ts)
        old_start, old_end = stand(before_start), stand(before_end)
        # Nach einer Lücke im Vorjahr gehört ein Teil des Zuwachses in einen anderen Zeitraum: lieber keine Zahl.
        old_gap = page.stale(old_start, before_start, gap_after) or page.stale(old_end, before_end, gap_after)
        prior = None if old_gap else gained(old_start, old_end, before_start, before_end)
        row.update(gain=page._change_text(gain, decimals), prior=page._change_text(prior, decimals))  # noqa: SLF001
        row["raw"].update({key: None if value is None else float(value) for key, value in (("gain", gain), ("prior", prior))})
        gap = page.stale(start, start_ts, gap_after) or page.stale(end, end_ts, gap_after)
        if end is None:
            row["note"] = tr("Kein Wert vor diesem Zeitpunkt")
        elif start is None:
            row["note"] = tr("erst seit {date}", date=_date_text(datetime.fromtimestamp(entity["first_ts"], tz).date()))
        elif gap:
            row["note"] = tr("Datenlücke")
        if old_gap and not row["note"]:
            row["note"] = tr("Datenlücke im Vorjahr")
        percent = page._percent(gain, prior)  # noqa: SLF001
        if percent is not None and not gap:
            row.update(percent=page._percent_text(percent), tone=page._tone(percent, directions.get(entity_id)))  # noqa: SLF001
            row["raw"]["change_percent"] = percent
        if bounds:
            points = [stand(at) for at in bounds]
            amounts = [gained(points[i], points[i + 1], bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
            values = []
            for i, amount in enumerate(amounts):
                # Fehlen an einer Monatsgrenze Werte, stünde sonst erst „0“ und danach eine Spitze da.
                if amount is not None and (page.stale(points[i], bounds[i], gap_after) or page.stale(points[i + 1], bounds[i + 1], gap_after)):
                    values.append(tr("Lücke"))
                else:
                    values.append(page._change_text(amount, decimals) or "—")  # noqa: SLF001
            monthly.append((row, values))

    labels = [datetime.fromtimestamp(at, tz).strftime("%m/%y") for at in bounds[:-1]]
    months = [{"columns": [{"label": label} for label in labels[i:i + 12]],
               "rows": [{"name": row["name"], "unit": row["unit"], "values": values[i:i + 12]} for row, values in monthly]}
              for i in range(0, len(labels), 12)] if monthly else []
    first_day = period["start_day"] + timedelta(days=1)
    subtitle = f"{_date_text(first_day)} – {_date_text(period['end_day'])}"
    if period["running"]:
        subtitle += " · " + tr("läuft noch")
    fixed = [("month", tr("Monat")), ("quarter", tr("Quartal")), ("year", tr("Jahr"))]
    own = [(f"d{number}", entry["name"]) for number, entry in enumerate(dates)
           if page._YEARLY.fullmatch(entry["day"])]  # noqa: SLF001
    return {
        "kind": "use", "title": tr("Zählerbericht"), "subtitle": subtitle, "landscape": True, "rows": rows,
        "running": period["running"],
        "months": months, "chips": [{"label": label, "url": _link(kind="use", pick=pick), "active": period["pick"] == pick}
                                    for pick, label in fixed + own],
        "start_label": _date_text(period["start_day"]), "end_label": _date_text(period["end_day"]),
        "from_label": _date_text(first_day), "from_iso": first_day.isoformat(), "to_iso": period["end_day"].isoformat(),
        "previous_url": period["previous_url"], "next_url": period["next_url"],
        "pick": period["pick"], "date": params.get("date") or "", "time": "",
    }


# --- Für die Export-API -------------------------------------------------------------------------------------------


def as_text(data: dict) -> str:
    """Der Bericht als reiner Text, etwa für eine E-Mail aus Home Assistant."""
    lines = [f"{data['title']} {data['subtitle']}"]
    for row in data["rows"]:
        lines += ["", f"{row['name']} ({row['number']})" if row["number"] else row["name"]]
        for label, key in ((data["start_label"], "start"), (data["end_label"], "end")):
            if row[key] is not None:
                lines.append(f"  {tr('Stand {date}', date=label)}: {row[key]} {row['unit']}".rstrip())
        if row["gain"]:
            compare = ""
            if row["prior"]:
                change = f", {row['percent']}" if row["percent"] else ""
                compare = f" ({tr('Vorjahr')}: {row['prior']} {row['unit']}{change})"
            lines.append(f"  {tr('Zuwachs')}: {row['gain']} {row['unit']}{compare}")
        if row["note"]:
            lines.append(f"  {row['note']}")
    if not data["rows"]:
        lines += ["", tr("Noch keine Zähler ausgewählt.")]
    return "\n".join(lines)


def use_report(data_dir: Path, index: Index, meters: list[dict], dates: list[dict], params: dict, tz: ZoneInfo,
               now: datetime) -> dict:
    """„Verbrauch im Zeitraum“ für genau diese Zähler (die Export-API gibt nur freigegebene hinein)."""
    return _use(data_dir, index, {"meters": meters, "dates": dates}, params, tz, now)


def context(data_dir: Path, index: Index, params, tz: ZoneInfo, now: datetime | None = None) -> dict:
    now = now or datetime.now(tz)
    build = _use if params.get("kind") == "use" else _reading
    config = page.load_config(index)
    data = build(data_dir, index, config, params, tz, now)
    # Der Kalender reicht so weit zurück wie der älteste Zähler der Liste.
    entities = index.get_entities([meter["entity_id"] for meter in config["meters"]])
    first = min((row["first_ts"] for row in entities.values() if row["first_ts"]), default=now.timestamp())
    data["first_date"] = datetime.fromtimestamp(first, tz).date().isoformat()
    # Beim Wechsel der Berichtsart und zurück zur Seite bleibt die Schnellwahl erhalten.
    pick, day = data["pick"], data["date"]
    data.update(
        reading_url=_link(pick=pick, date=day), use_url=_link(kind="use", pick=pick, date=day),
        back_query=urlencode({key: value for key, value in (("pick", pick), ("date", day), ("time", data["time"])) if value}),
        today=now.date().isoformat(),
        created=tr("Erstellt am {date}, {time} Uhr aus den in Zeitarchiv gespeicherten Werten. Keine Ablesung durch den Versorger.",
                   date=_date_text(now.date()), time=now.strftime("%H:%M")),
    )
    return data


def make_router(get_index, templates, data_dir: Path, tz: ZoneInfo) -> APIRouter:
    router = APIRouter()

    @router.get("/zaehlerstaende/bericht")
    def meter_report(request: Request):
        from .energiedashboard_routes import print_page_css  # spät: das Modul ist groß

        data = context(data_dir, get_index(), request.query_params, tz)
        css = print_page_css(f"Zeitarchiv · {data['title']}")
        if data["landscape"]:
            css += "@page{size:A4 landscape}"
        return templates.TemplateResponse(request, "meter_report.html", {**data, "print_css": css})

    return router
