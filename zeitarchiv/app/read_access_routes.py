"""Einstellungen → Verbindung → „Lesezugriff für Skripte“ (read_access.py, ROADMAP 1.65 Schritt 0).

Eigenes Modul statt main.py (Zeilenbudget, siehe test_route_modules.py). Der Abschnitt wird wie der
KI-Zugriff per htmx nachgeladen und speichert jede Änderung sofort. Der Klartext eines neuen
Lese-Tokens steht nur in der Antwort auf „Lese-Token erzeugen“; danach kennt die App nur den Hash.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from . import export_api, host_address, read_access
from .formatting import entity_display_name, format_time, format_timestamp
from .i18n import tr
from .storage.index import Index

logger = logging.getLogger(__name__)

TEMPLATE = "_settings_lesezugriff_form.html"


def make_router(
    get_index: Callable[[], Index], templates: Jinja2Templates, tz: ZoneInfo, get_stats: Callable[[], dict],
) -> APIRouter:
    router = APIRouter()
    host_address.start()

    def when(ts: float | None) -> str | None:
        return f"{format_timestamp(ts, tz)} {format_time(ts, tz)}" if ts else None

    def context(saved: bool = False, fresh_token: str | None = None) -> dict:
        index = get_index()
        access = read_access.load(index)
        rows = index.list_entities()
        stats = get_stats()
        scope_options = [
            ("all", tr("Alle")),
            ("exclude", tr("Alle außer den gewählten")),
            ("include", tr("Nur die gewählten")),
        ]
        reasons = {"read_only": tr("nur lesen"), "disabled": tr("Lesezugriff aus")}
        allowed = sum(1 for row in rows if access.allows(row["entity_id"]))
        # Beispiele mit der ersten freigegebenen Entität mit Daten (wie in der Entitätenliste des Exports), sonst mit
        # einem Platzhalter. Zustände nicht: sie gibt es nur mit resolution=raw, die Beispiele fragen je Stunde.
        example = next(
            (row["entity_id"] for row in rows
             if row["first_ts"] and access.allows(row["entity_id"]) and export_api.kind_of(row) != "state"),
            "sensor.example",
        )
        addresses = host_address.current()
        return {
            "rt_access": access,
            "rt_scope_options": scope_options,
            "rt_scope_label": dict(scope_options)[access.scope],
            "rt_allowed_count": allowed,
            "rt_entity_count": len(rows),
            "rt_entities": [
                {
                    "entity_id": row["entity_id"],
                    "label": entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"]),
                    "unit": row["unit"] or "",
                    "checked": row["entity_id"] in access.entities,
                }
                for row in rows
            ],
            "rt_missing": sorted(access.entities - {row["entity_id"] for row in rows}),
            "rt_created_at": when(access.token_created),
            "rt_fresh_token": fresh_token,
            "rt_saved": saved,
            "rt_example_entity": example,
            "rt_lan": addresses.lan,
            "rt_ip": addresses.ip,
            "rt_internal": addresses.internal,
            "rt_tz": tz.key,
            "rt_last_read_at": when(stats.get("last_read_ts")),
            "rt_read_count": stats.get("read_requests_ok", 0),
            "rt_denied": stats.get("read_denied", 0),
            "rt_last_denied_at": when(stats.get("last_read_denied_ts")),
            "rt_last_denied_reason": reasons.get(stats.get("last_read_denied_reason") or ""),
        }

    def render(request: Request, **kwargs) -> HTMLResponse:
        return templates.TemplateResponse(request, TEMPLATE, context(**kwargs))

    @router.get("/settings/read-access", response_class=HTMLResponse)
    def read_access_form(request: Request) -> HTMLResponse:
        return render(request)

    @router.get("/settings/api-docs", response_class=HTMLResponse)
    def api_docs(request: Request) -> HTMLResponse:
        """„API ausprobieren“: Swagger UI für die Export-API (ROADMAP 1.65 B3). Die Seite lädt die Beschreibung selbst
        und zeigt bei ausgeschaltetem Lesezugriff einen Hinweis; Port 8127 erreicht sie nicht (kein location in nginx)."""
        return templates.TemplateResponse(request, "api_docs.html", {})

    @router.post("/settings/read-access", response_class=HTMLResponse)
    async def read_access_save(request: Request) -> HTMLResponse:
        form = await request.form()
        scope = str(form.get("scope", "include"))
        if scope not in read_access.SCOPES:
            scope = "include"
        enabled = form.get("enabled") == "1"
        entities = [str(item) for item in form.getlist("entity")]
        exclude_presence = form.get("exclude_presence") == "1"
        read_access.save(
            get_index(), enabled=enabled, scope=scope, entities=entities, exclude_presence=exclude_presence,
        )
        logger.info(
            "Lesezugriff geändert · event=read_access_changed enabled=%s scope=%s entities=%d exclude_presence=%s",
            enabled, scope, len(entities), exclude_presence,
        )
        return render(request, saved=True)

    @router.post("/settings/read-access/token", response_class=HTMLResponse)
    def read_access_token(request: Request) -> HTMLResponse:
        token = read_access.generate(get_index())
        logger.info("Lese-Token erzeugt · event=read_token_generated")
        return render(request, fresh_token=token)

    @router.post("/settings/read-access/token/remove", response_class=HTMLResponse)
    def read_access_token_remove(request: Request) -> HTMLResponse:
        read_access.remove_token(get_index())
        logger.info("Lese-Token entfernt · event=read_token_removed")
        return render(request)

    return router
