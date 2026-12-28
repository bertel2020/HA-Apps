"""Verknüpfte Dashboards: Links neben dem Titel und der Rückweg zum vorigen Dashboard.

Die Herkunft steht in der Adresse (?from_dashboard=…), nicht im Referrer: der fehlt unter HA-Ingress oft. So übersteht
sie Neuladen und mehrere Tabs. Der Rückweg reicht bewusst nur eine Stufe weit."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from starlette.requests import Request

from . import i18n
from .i18n import tr
from .storage.dashboard_link_store import MAX_LINKS, parse_links
from .storage.index import Index


def _fixed_pages() -> dict[str, dict]:
    return {
        "energie": {"path": "/energiedashboard", "name": tr("Energiedashboard"), "setting": "energiedashboard_enabled"},
        "wetter": {"path": "/wetterdashboard", "name": tr("Wetterdashboard"), "setting": "wetterdashboard_enabled"},
    }


def _targets(index: Index) -> dict[int | str, dict]:
    """Alle Ziele: eigene Dashboards, dann Energie und Wetter. „off“ steht für eine ausgeschaltete Seite."""
    targets: dict[int | str, dict] = {}
    for row in index.list_dashboards():
        default = bool(row["is_default"])
        targets[row["id"]] = {
            "key": row["id"], "off": False, "name": i18n.retranslate(row["name"]) if default else row["name"],
            "path": "/uebersicht" if default else f"/dashboards/{row['id']}",
        }
    for key, page in _fixed_pages().items():
        targets[key] = {"key": key, "off": index.get_setting(page["setting"], "0") != "1", "name": page["name"], "path": page["path"]}
    return targets


def _page_params(request: Request) -> dict[str, str]:
    """from_dashboard und date der Seite. Tauscht htmx nur die Ansicht aus (Rollen gespeichert), stehen sie nicht in
    der Anfrage, sondern in der Adresse der Seite."""
    params = dict(request.query_params)
    if "from_dashboard" not in params:
        try:
            query = parse_qs(urlsplit(request.headers.get("hx-current-url", "")).query)
        except ValueError:
            query = {}
        params = {**{key: values[0] for key, values in query.items()}, **params}
    return params


def _valid_day(value: str | None) -> str | None:
    if not value or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value, re.ASCII):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def navigation(index: Index, request: Request, own: int | str) -> dict:
    """Rückweg und Links der Seite ``own`` (Dashboard-ID, „energie“ oder „wetter“)."""
    params = _page_params(request)
    origin_raw = params.get("from_dashboard", "")
    origin: int | str = int(origin_raw) if re.fullmatch(r"\d{1,18}", origin_raw, re.ASCII) else origin_raw
    dashboard = index.get_dashboard(own) if isinstance(own, int) else None
    chosen = parse_links(dashboard["links"]) if dashboard else []
    if not chosen and not origin_raw:
        return {"back": None, "links": []}
    day = _valid_day(params.get("date"))
    targets = _targets(index)

    def entry(key: int | str, **query: object) -> dict | None:
        target = targets.get(key)
        if target is None or target["off"] or key == own:
            return None
        if day:
            query["date"] = day
        return {"name": target["name"], "path": target["path"], "query": f"?{urlencode(query)}" if query else ""}

    back = entry(origin)
    links = [entry(key, from_dashboard=own) for key in chosen if not (back and key == origin)]
    return {"back": back, "links": [link for link in links if link]}


def editor_context(index: Index, dashboard: dict) -> dict:
    """Auswahl im Dashboard-Editor. Eine ausgeschaltete Seite steht nur dabei, wenn sie schon gewählt ist."""
    targets = _targets(index)
    chosen = [key for key in parse_links(dashboard["links"]) if key in targets]
    return {
        "link_targets": [t for key, t in targets.items() if key != dashboard["id"] and (not t["off"] or key in chosen)],
        "links_chosen": chosen, "links_max": MAX_LINKS,
    }


class _LinksBody(BaseModel):
    links: list[int | str]


def make_router(get_index: Callable[[], Index]) -> APIRouter:
    router = APIRouter()

    @router.post("/dashboards/{dashboard_id}/links")
    def dashboards_links(dashboard_id: int, body: _LinksBody) -> dict:
        """Auch bei fixierten Dashboards: die Sperre gilt dem Kachel-Layout."""
        index = get_index()
        try:
            found = index.set_dashboard_links(dashboard_id, body.links)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not found:
            raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
        return {"ok": True, "links": parse_links(index.get_dashboard(dashboard_id)["links"])}

    return router
