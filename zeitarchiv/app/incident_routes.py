"""Reiter „Zu prüfen“ der Datenqualität (Housekeeping): Texte, Einzelansicht und Aktionen zu den Ereignissen aus incidents.py."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from . import counter_auto, incidents
from .formatting import format_day_month_timestamp, format_int, format_time_short
from .i18n import N_, tr, trn
from .notices import counter_drop_labels, counter_value_label
from .route_support import STORAGE_LOCKED_TIMEOUT_SECONDS
from .storage.coordinator import CoordinatorBusy, StorageCoordinator
from .storage import counter_jump
from .storage.index import Index

logger = logging.getLogger(__name__)

PERIOD_LABELS = {30: N_("Letzte 30 Tage"), 90: N_("Letzte 90 Tage"), 365: N_("Letzte 12 Monate")}
#: Form des Verlaufs als kleines Zeichen (64 × 40).
SHAPES = {
    "spike": "M2 30H22V6H40V28H62", "dropout": "M2 10H22V34H40V8H62",
    "code": "M2 12L12 9L22 12V34H42V11L52 9L62 12", "jump": "M2 30H27L32 6L37 30H62",
    "many": "M2 30H10L14 8L18 30H28L32 8L36 30H46L50 8L54 30H62", "step": "M2 34L26 28V12L62 6",
    "high": "M2 30H14V8H46V28H62", "fallback": "M2 30L30 8V24L62 8", "open": "M2 12H40V32H46",
    "restart": "M2 34L22 8V34L42 8V34L62 12", "level": "M2 30H30V12H62", "temporary": "M2 30H18V12H44V30H62",
}
KIND_LABELS = {"bad": N_("Falsche Werte"), "ask": N_("Bitte ansehen"), "fine": N_("Kein Fehler")}
MARKER_LABELS = {
    "restart": N_("Neustart"), "fallback": N_("alter Stand"), "level": N_("neues Niveau"),
    "temporary": N_("anderes Niveau"), "high": N_("wieder wie zuvor"),
}
#: So viele Werte zeigt die Werteliste höchstens; ein langer Aussetzer steht vollständig in der Bereinigung.
MAX_TABLE_ROWS = 40
#: So viele Ereignisse nennt die Rückfrage der Sammelaktion einzeln.
MAX_BULK_ENTRIES = 6


@dataclass(frozen=True)
class IncidentDependencies:
    index: Index
    data_dir: Path
    tz: ZoneInfo
    coordinator: StorageCoordinator
    templates: Jinja2Templates
    invalidate_purge_preview: Callable[[], None]


def _title(event: dict, entity: dict) -> str:
    count = len(event["bad"])
    n = format_int(count)

    def label(value) -> str:
        return counter_value_label(value, entity).replace(" ", "\u00a0")

    kind = event["type"]
    if kind == "spike":
        return trn("Spitze: {count} Wert viel zu hoch", "Spitze: {count} Werte viel zu hoch", count, count=n)
    if kind == "dropout" and event["value"] == 0:
        return trn("Aussetzer: {count} Wert auf 0", "Aussetzer: {count} Werte auf 0", count, count=n)
    if kind == "dropout":
        return trn("Aussetzer: {count} Wert zu niedrig", "Aussetzer: {count} Werte zu niedrig", count, count=n)
    if kind == "code":
        return trn("Aussetzer: {count} Wert auf {value}", "Aussetzer: {count} Werte auf {value}",
                   count, count=n, value=label(event["value"]))
    if kind == "jump":
        return trn("Kurzer Sprung: {count} Wert bei {value}", "Kurzer Sprung: {count} Werte bis {value}",
                   count, count=n, value=label(event["value"]))
    if kind == "many":
        return tr("{count} kurze Sprünge", count=format_int(event["count"]))
    if kind == "step":
        return tr("Zähler sprang um {value} nach oben", value=label(event["value"] - event["previous"]))
    if kind == "high":
        return tr("Zählerstand lag länger zu hoch")
    if kind == "fallback":
        return tr("Rückfall: Zähler verlor {value}", value=_loss(event, entity))
    if kind == "restart":
        return tr("Neustart: Zähler beginnt wieder bei {value}", value=label(event["value"]))
    if kind == "open":
        return tr("Sprung von {before} auf {value}, noch offen", before=label(event["previous"]), value=label(event["value"]))
    values = {"before": label(event["previous"]), "value": label(event["value"])}
    if kind == "temporary":
        return tr("Zeitweise anderes Niveau: von {before} auf {value}", **values)
    return tr("Neues Niveau: von {before} auf {value}", **values)


def _loss(event: dict, entity: dict) -> str:
    """Verlorener Stand; ein winziger Rückgang mit so vielen Stellen, dass nicht „0 kWh“ dasteht."""
    loss = event["previous"] - event["value"]
    for decimals in (entity.get("decimals"), "3", "6"):
        text = counter_value_label(loss, {**entity, "decimals": decimals})
        if any(char in "123456789" for char in text.split(" ")[0]):
            break
    return text.replace(" ", "\u00a0")


def _explanation(event: dict, entity: dict) -> str:
    def label(value) -> str:
        return counter_value_label(value, entity).replace(" ", "\u00a0")

    kind = event["type"]
    if kind == "spike":
        return tr(
            "Der Zähler sprang von {before} auf {value} und zählte danach bei {after} normal weiter. Falsch sind nur die Werte dazwischen.",
            before=label(event["previous"]), value=label(event["value"]), after=label(event["level"]),
        )
    if kind == "dropout":
        return tr(
            "Der Zähler fiel von {before} auf {value} und sprang in einem Schritt auf {after} zurück. Ein echter Neustart würde langsam von unten hochzählen.",
            before=label(event["previous"]), value=label(event["value"]), after=label(event["level"]),
        )
    if kind == "code":
        return tr(
            "Der Sensor meldete {value}, einen typischen Fehlercode. Davor und danach liegen die Werte wie gewohnt bei rund {before}.",
            value=label(event["value"]), before=label(event["previous"]),
        )
    if kind == "jump":
        return tr(
            "Der Wert liegt weit außerhalb des üblichen Bereichs (rund {before}), danach ist alles wie zuvor. Das kann ein Messfehler sein oder ein Gerät, das nur kurz lief.",
            before=label(event["previous"]),
        )
    if kind == "many":
        return tr(
            "Der Sensor springt oft kurz auf andere Werte. Bei so vielen Fällen sind die Werte meist echt und die Schwelle der Ausreißer-Erkennung ist zu streng.",
        )
    if kind == "step" and event["end"] > event["ts"]:
        return tr(
            "Der Zähler stieg über mehrere Messwerte von {before} auf {value} und zählt von dort weiter. Nach einer Lücke ist das der nachgeholte Verbrauch, sonst ein falscher Stand.",
            before=label(event["previous"]), value=label(event["value"]),
        )
    if kind == "step":
        return tr(
            "Der Zähler stieg in einem Schritt von {before} auf {value} und zählt von dort weiter. Nach einer Lücke ist das der nachgeholte Verbrauch, sonst ein falscher Stand.",
            before=label(event["previous"]), value=label(event["value"]),
        )
    if kind == "high":
        return tr(
            "Der Zähler sprang von {before} nach oben, blieb lange dort und liegt jetzt wieder beim früheren Stand. Falsch sind vermutlich die vielen Werte dazwischen. Den Zeitraum ansehen und dort markieren.",
            before=label(event["level"]),
        )
    if kind == "fallback":
        before, value = counter_drop_labels(event["previous"], event["value"], entity)
        return tr(
            "Der Zähler ist von {before} auf {value} zurückgefallen und zählt von dort weiter. Die Werte wurden so gemeldet, keiner davon ist ein Messfehler. Markieren hilft hier nicht.",
            before=before.replace(" ", "\u00a0"), value=value.replace(" ", "\u00a0"),
        )
    if kind == "open":
        return tr("Es gibt noch zu wenige Werte danach, um zu sagen, ob das ein Fehler war. Der Eintrag ordnet sich von selbst ein.")
    if kind == "restart":
        return tr("Der Zähler fällt auf einen kleinen Wert und zählt von dort wieder hoch. So verhalten sich Sitzungs- und Tageszähler, und auch ein getauschter Zähler.")
    if kind == "temporary":
        return tr("Der Wert sprang, blieb eine Weile dort und kam wieder zurück. So sieht ein Gerät aus, das zeitweise läuft.")
    return tr("Der Wert sprang und blieb dort. Das passiert zum Beispiel, wenn ein Sensor umgehängt oder getauscht wird. Ab jetzt gilt das neue Niveau als normal.")


def _when(event: dict, tz: ZoneInfo) -> str:
    start, end = event["ts"], event["end"]
    day, last_day = format_day_month_timestamp(start, tz), format_day_month_timestamp(end, tz)
    clock, last_clock = format_time_short(start, tz), format_time_short(end, tz)
    if (day, clock) == (last_day, last_clock):
        text = f"{day}, {clock}"
    elif day == last_day:
        text = f"{day}, {clock} – {last_clock}"
    else:
        text = f"{day}, {clock} – {last_day}, {last_clock}"
    if event["type"] == "many":
        return tr("zuletzt {when}", when=text)
    if event["count"] > 1:
        return tr("{count}-mal, zuletzt {when}", count=format_int(event["count"]), when=text)
    return text


def _describe(event: dict, entity: dict, tz: ZoneInfo) -> dict:
    done = event["done"]
    return {
        "entity_id": event["entity_id"], "event": done["id"] if done else event["id"],
        "kind": "done" if done else event["kind"], "label": tr("Erledigt") if done else tr(KIND_LABELS[event["kind"]]),
        "title": _title(event, entity), "when": _when(event, tz), "shape": SHAPES[event["type"]],
        "name": entity["custom_name"] or entity["friendly_name"] or event["entity_id"],
    }


def _effect_lines(event: dict, effect: dict, entity: dict) -> dict:
    """Überschrift und Zeilen des Kastens „Auswirkung“."""
    def label(value) -> str:
        # Ein gerechneter Mittelwert hätte sonst mehr Stellen als jeder Messwert.
        return counter_value_label(round(value, 2) if abs(value) >= 1 else value, entity).replace(" ", "\u00a0")

    counter = effect["measure"] == "sum"
    done = event["done"] is not None and event["done"]["how"] == "marked"
    if event["bad"] and effect["clean"] is not None:
        return {
            "title": tr("Verbrauch im gezeigten Zeitraum") if counter else tr("Mittelwert im gezeigten Zeitraum"),
            "rows": [
                {"value": label(effect["dirty"]), "bad": True, "text": tr("vorher") if done else tr("mit diesen Werten")},
                {"value": label(effect["clean"]), "bad": False, "text": tr("jetzt") if done else tr("nach dem Markieren")},
            ],
        }
    title = tr("Auswirkung auf den Verbrauch") if counter else tr("Auswirkung")
    step = effect["step"]
    if event["done"] is not None and event["done"]["how"] == "balanced" and step is not None:
        return {
            "title": title,
            "rows": [
                {"value": label(effect["step_raw"]), "bad": True, "text": tr("vorher")},
                {"value": label(step), "bad": False, "text": tr("jetzt")},
            ],
        }
    if step is None:
        return {"title": title, "text": tr("Steht noch nicht fest.") if event["type"] == "open"
                else tr("Keine. Die Werte zählen wie gemeldet.")}
    if event["type"] == "restart":
        return {"title": title, "text": tr("Keine. Nach dem Neustart zählt der Verbrauch ab 0 weiter.")}
    if step < 0:
        return {"title": title, "text": tr("Dieser Schritt zählt mit {value}. Die Tagessumme ist dadurch zu niedrig.", value=label(step))}
    if step == 0 and event["type"] != "step":
        return {"title": title, "text": tr("Keine. Der Rückgang selbst zählt als 0.")}
    return {"title": title, "text": tr("Dieser Schritt zählt als Verbrauch von {value}.", value=label(step))}


def _role_text(point: dict, event: dict) -> str:
    if point["role"] == "bad":
        if event["done"] is not None and event["done"]["how"] == "kept":
            return tr("als echt bestätigt")
        if event["done"] is not None:
            return tr("markiert")
        return tr("auffällig") if event["kind"] == "ask" else tr("falsch")
    if point["role"] == "follow":
        return tr("richtig, nicht markieren")
    if point["role"] == "mark":
        if event["done"] is not None and event["done"]["how"] == "balanced":
            return tr("Sprung ausgeglichen")
        return tr(MARKER_LABELS.get(event["type"], N_("Sprung")))
    return tr("richtig") if event["bad"] else tr("wie gemeldet")


def _near(points: list[dict]) -> list[dict]:
    """Die auffälligen Werte und je zwei davor und danach."""
    special = [i for i, point in enumerate(points) if point["role"] in ("bad", "mark")]
    shown = sorted({j for i in special for j in range(i - 2, i + 3) if 0 <= j < len(points)})
    return [points[i] for i in shown]


def _period(raw) -> int:
    """Gewählter Zeitraum in Tagen; Unbekanntes fällt auf die laufend gemessenen 30 Tage zurück."""
    return next((days for days in incidents.PERIODS if str(days) == str(raw)), incidents.WINDOW_DAYS)


def _measure_failed(entity_id: str, exc: Exception) -> None:
    logger.warning("Auffällige Werte von %s ließen sich nicht messen: %s", entity_id, exc)


def create_incident_router(deps: IncidentDependencies) -> APIRouter:
    router = APIRouter()

    def now() -> datetime:
        return datetime.now(deps.tz)

    def count_kinds(events: list[dict]) -> dict[str, int]:
        counts = {kind: sum(event["kind"] == kind for event in events) for kind in KIND_LABELS}
        return {"open": counts["bad"] + counts["ask"], **counts}

    def summary() -> dict:
        """Kurzfassung für den Abschnitt in Housekeeping und die Zahl am Reiter „Zu prüfen“."""
        return {
            "counts": count_kinds(incidents.overview(deps.index, now())["open"]),
            "labels": {kind: tr(label) for kind, label in KIND_LABELS.items()},
        }

    deps.templates.env.globals["incident_summary"] = summary

    def bulk_context(events: list[dict], items: list[dict]) -> dict | None:
        """Sammelaktion für die sicher falschen Werte; bei einem einzelnen Ereignis genügt sein eigener Knopf. Die
        Kennungen gehen mit, damit der Klick genau die gezeigten Ereignisse trifft."""
        chosen = [(event, item) for event, item in zip(events, items, strict=True) if event["kind"] == "bad"]
        if len(chosen) < 2:
            return None
        values = sum(len(event["bad"]) for event, _item in chosen)
        return {
            "events": json.dumps([[item["entity_id"], item["event"]] for _event, item in chosen]),
            "event_count": format_int(len(chosen)), "count": format_int(values),
            "entries": [item for _event, item in chosen[:MAX_BULK_ENTRIES]],
            "more": max(0, len(chosen) - MAX_BULK_ENTRIES),
            "archived": any(incidents.archived(event, now(), deps.tz) for event, _item in chosen),
        }

    def counters_context() -> dict:
        """Zähler mit eigener Regel, unter der Liste eingeklappt."""
        def named(row) -> dict:
            return {"entity_id": row["entity_id"], "name": row["custom_name"] or row["friendly_name"] or row["entity_id"]}

        return {
            "resets": [named(row) for row in deps.index.list_counter_decreases_resets()],
            "allowed": [named(row) for row in deps.index.list_counter_decreases_allowed()],
            "auto": [
                {**named(deps.index.get_entity(entity_id)), **state}
                for entity_id, state in counter_auto.summary(deps.index).items()
            ],
        }

    def list_context(notice: dict | None = None, opened: str = "", active: str = "open", days: int = incidents.WINDOW_DAYS) -> dict:
        view = incidents.overview(deps.index, now(), days)
        entities = {entity["entity_id"]: dict(entity) for entity in deps.index.list_entities()}
        items = [_describe(event, entities[event["entity_id"]], deps.tz) for event in [*view["open"], *view["done"]]]
        counts = {**count_kinds(view["open"]), "done": len(view["done"])}
        labels = {"open": N_("Offen"), **KIND_LABELS, "done": N_("Erledigt")}
        return {
            "items": items, "notice": notice, "opened": opened, "counts": counts,
            "active": active if active in labels and (active != "done" or view["done"]) else "open",
            "filters": [{"key": key, "label": tr(label), "count": counts[key]} for key, label in labels.items() if key != "done" or counts["done"]],
            "bulk": bulk_context(view["open"], items[:len(view["open"])]), "counters": counters_context(),
            "marked_total": deps.index.count_marked_values(),
            "measured": view["measured"], "total": view["total"], "window_days": days,
            "measuring": days > incidents.WINDOW_DAYS and view["measured"] < view["total"], "unreadable": view["unreadable"],
            "periods": [{"days": value, "label": tr(PERIOD_LABELS[value])} for value in incidents.PERIODS],
            # Die Zahl am Reiter meint immer die laufend gemessenen 30 Tage
            "tab_count": counts["open"] if days == incidents.WINDOW_DAYS else summary()["counts"]["open"],
        }

    def entity_or_404(entity_id: str) -> dict:
        entity = deps.index.get_entity(entity_id)
        if entity is None:
            raise HTTPException(status_code=404, detail=tr("Unbekannte Entität"))
        return dict(entity)

    async def fragment(request: Request, notice: dict, opened: str = "") -> HTMLResponse:
        days = _period((await request.form()).get("days"))
        context = await run_in_threadpool(list_context, notice, opened, days=days)
        return deps.templates.TemplateResponse(request, "_incidents.html", {**context, "swapped": True})

    @router.get("/housekeeping/auffaellige-werte", response_class=HTMLResponse)
    def incidents_page(request: Request, filter: str = "open", days: str = "") -> HTMLResponse:
        return deps.templates.TemplateResponse(request, "incidents.html", list_context(active=filter, days=_period(days)))

    @router.post("/housekeeping/auffaellige-werte/messen", response_class=HTMLResponse)
    def measure_period(request: Request, days: str = Form("")) -> HTMLResponse:
        """Misst ein Stück des gewählten Zeitraums. Die Fortschrittsanzeige ruft das wiederholt auf und wird dabei durch
        ihren neuen Stand ersetzt; ist alles gemessen, kommt die ganze Liste."""
        period = _period(days)
        incidents.measure_history(deps.data_dir, deps.index, deps.tz, now(), period, on_error=_measure_failed)
        context = list_context(days=period)
        if context["measuring"]:
            return deps.templates.TemplateResponse(request, "_incident_measure.html", context)
        return deps.templates.TemplateResponse(
            request, "_incidents.html", {**context, "swapped": True},
            headers={"HX-Retarget": "#incidents", "HX-Reswap": "innerHTML"},
        )

    @router.get("/housekeeping/auffaellige-werte/detail", response_class=HTMLResponse)
    def incident_detail(request: Request, entity_id: str, event: str, days: str = "") -> HTMLResponse:
        entity = entity_or_404(entity_id)
        found = incidents.detail(deps.data_dir, deps.index, deps.tz, entity_id, event, now(), _period(days))
        if found is None:
            return deps.templates.TemplateResponse(request, "_incident_detail.html", {"detail": None})
        return deps.templates.TemplateResponse(request, "_incident_detail.html", {"detail": _detail_context(found, entity)})

    def _detail_context(found: dict, entity: dict) -> dict:
        event, points = found["event"], found["points"]

        def clock(ts: float) -> str:
            return f"{format_day_month_timestamp(ts, deps.tz)} {format_time_short(ts, deps.tz)}"

        for point in points:
            point.update(time=clock(point["ts"]), label=counter_value_label(point["value"], entity),
                         note=_role_text(point, event))
        near = _near(points)
        count = len(event["bad"])
        chart = {
            "points": [{key: point[key] for key in ("ts", "value", "role", "time", "label", "note")} for point in points],
            "counter": found["effect"]["measure"] == "sum", "done": event["done"] is not None,
        }
        mark_label = ""
        if count and event["done"] is None:
            n = format_int(count)
            mark_label = (
                trn("{count} falschen Wert markieren", "{count} falsche Werte markieren", count, count=n)
                if event["kind"] == "bad" else trn("{count} Wert markieren", "{count} Werte markieren", count, count=n)
            )
        return {
            "item": _describe(event, entity, deps.tz), "chart": json.dumps(chart), "say": _explanation(event, entity),
            "effect": _effect_lines(event, found["effect"], entity), "archived": found["archived"],
            "has_bad": bool(count), "has_follow": any(p["role"] == "follow" for p in points),
            "certain": event["kind"] == "bad", "how": event["done"]["how"] if event["done"] else None,
            "mark_label": mark_label,
            "can_allow_restarts": event["type"] == "restart" and event["done"] is None,
            "rows": near[:MAX_TABLE_ROWS], "more": max(0, len(near) - MAX_TABLE_ROWS),
            "day": datetime.fromtimestamp(event["since"] or event["ts"], deps.tz).strftime("%Y-%m-%d"),
            "many": event["type"] == "many",
            "jump_ts": event["ts"] if event["type"] == "step" and event["done"] is None else None,
            "jump_until": event["end"],
        }

    async def read_form(request: Request) -> tuple[list[tuple[str, str]], str]:
        """Ein Ereignis (``entity_id``, ``event``) oder mehrere (``events``: JSON-Liste solcher Paare), dazu ``action``."""
        form = await request.form()
        try:
            raw = json.loads(str(form["events"])) if "events" in form else [[form.get("entity_id"), form.get("event")]]
            pairs = [(str(entity_id or ""), str(event or "")) for entity_id, event in raw]
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe")) from None
        for entity_id in {entity_id for entity_id, _event in pairs}:
            entity_or_404(entity_id)
        return pairs, str(form.get("action", ""))

    def run_locked(pairs: list[tuple[str, str]], run: Callable) -> list:
        """``run`` je Ereignis unter der Entitätssperre; liefert die Ergebnisse der gelungenen. Ist der Speicher belegt
        (Backup, Import), endet eine Sammelaktion dort, statt für jede weitere Entität erneut zu warten."""
        done = []
        for entity_id, event_id in pairs:
            try:
                with deps.coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
                    result = run(deps.data_dir, deps.index, deps.tz, entity_id, event_id, now())
            except CoordinatorBusy:
                if not done:
                    raise
                break
            if result:
                done.append(result)
        return done

    changed = N_("Das Ereignis hat sich inzwischen geändert. Die Liste ist jetzt aktuell.")

    def skipped_text(count: int) -> str:
        return " " + trn(
            "{count} Ereignis blieb unverändert.", "{count} Ereignisse blieben unverändert.", count, count=format_int(count)
        ) if count else ""

    @router.post("/housekeeping/auffaellige-werte/aktion", response_class=HTMLResponse)
    async def incident_action(request: Request) -> HTMLResponse:
        """``action``: ``mark`` (falsche Werte markieren, auch für mehrere Ereignisse), ``keep`` (als echt bestätigen, zur
        Kenntnis nehmen), ``restarts`` (Neustarts dieses Zählers nicht mehr melden) oder ``allow`` (Rückgänge erlauben)."""
        pairs, action = await read_form(request)
        run = {
            "mark": incidents.mark, "keep": incidents.keep, "restarts": incidents.allow_restarts,
            "allow": partial(incidents.allow_restarts, mode="allow"),
        }.get(action)
        if run is None or (len(pairs) != 1 and action != "mark"):
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe"))
        days = _period((await request.form()).get("days"))
        done = await run_in_threadpool(run_locked, pairs, partial(run, days=days))
        if not done:
            return await fragment(request, {"text": tr(changed)})
        if action == "mark":
            deps.invalidate_purge_preview()
            count = sum(len(event["bad"]) for event in done)
            text = trn("{count} Wert markiert.", "{count} Werte markiert.", count, count=format_int(count))
            text += skipped_text(len(pairs) - len(done))
        elif action == "restarts":
            text = tr("Neustarts dieses Zählers werden nicht mehr gemeldet, Fehlwerte weiterhin.")
        elif action == "allow":
            text = tr("Rückgänge dieses Zählers sind jetzt erlaubt und werden nicht mehr gemeldet.")
        else:
            text = tr("Als erledigt vermerkt. Die Daten bleiben unverändert.")
        undo = json.dumps([[event["entity_id"], event["done"]["id"]] for event in done])
        return await fragment(request, {"text": text, "undo": undo}, opened=done[0]["done"]["id"] if len(done) == 1 else "")

    @router.post("/housekeeping/auffaellige-werte/ausgeglichen", response_class=HTMLResponse)
    async def incident_balanced(request: Request, entity_id: str = Form(...), ts: float = Form(...)) -> HTMLResponse:
        """Die Liste, nachdem der Dialog den Sprung mit dem Eintrag ``ts`` ausgeglichen hat (counter_jump_routes.py)."""
        entity = entity_or_404(entity_id)
        jump = counter_jump.find(deps.index, entity_id, ts)
        if jump is None:
            return await fragment(request, {"text": tr(changed)})
        event_id = incidents.balanced_id(jump["ts"])
        text = tr("Sprung ausgeglichen. {value} zählen nicht mehr als Verbrauch.", value=counter_value_label(jump["offset"], entity))
        return await fragment(request, {"text": text, "undo": json.dumps([[entity_id, event_id]])}, opened=event_id)

    @router.post("/housekeeping/auffaellige-werte/zurueck", response_class=HTMLResponse)
    async def incident_undo(request: Request) -> HTMLResponse:
        pairs, _action = await read_form(request)
        done = await run_in_threadpool(run_locked, pairs, incidents.undo)
        if not done:
            return await fragment(request, {"text": tr(changed)})
        deps.invalidate_purge_preview()
        return await fragment(request, {"text": tr("Zurückgenommen.") + skipped_text(len(pairs) - len(done))})

    @router.post("/housekeeping/auffaellige-werte/melden", response_class=HTMLResponse)
    async def incident_report_again(request: Request) -> HTMLResponse:
        """„Wieder melden“ in den eingeklappten Listen unter den Ereignissen."""
        [(entity_id, _event)], _action = await read_form(request)
        if entity_or_404(entity_id)["state_class"] != "total_increasing":
            raise HTTPException(status_code=404, detail=tr("Kein Zähler"))

        def run(data_dir, index, tz, entity_id, _event, at) -> bool:
            incidents.report_again(data_dir, index, tz, entity_id, at)
            return True

        await run_in_threadpool(run_locked, [(entity_id, "")], run)
        return await fragment(request, {"text": tr("Rückgänge dieses Zählers werden wieder gemeldet.")})

    return router
