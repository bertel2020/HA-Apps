"""Einstellungen → Verbindung → „Abfragen über die Integration“: wer mit dem Token der Integration liest.

Über die Integration fragen mehrere Abnehmer: die Lovelace-Karte (/api/card/*), der KI-Zugriff (/api/ai/*), andere
Integrationen über die Energie-Routen (das Home Energy Center) und die Integration selbst (Meldungen, Katalog,
Verbindungstest). Die Art ergibt sich aus dem Pfad; den Namen eines Abnehmers schickt die Integration als
``X-Zeitarchiv-Caller`` mit, wenn der Aufrufer ihn nennt (``get_energy(..., caller=...)``). Schreibzugriffe zählt
weiter ``connection_stats`` (Verbindungsstatus), der Lese-Token seine eigenen Zähler; beides zählt hier nicht.

Eine reine ASGI-Middleware, weil nur sie Pfad, Status und Dauer zugleich sieht. Sie prüft den Token nur für /api/-Pfade
mit Authorization-Kopf und wertet nichts aus, was die Route nicht ohnehin bekommt. Zähler nur im Speicher, seit Start.
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from collections.abc import Callable
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from starlette.types import Receive, Scope, Send

from .formatting import format_int, format_time, format_timestamp, format_value
from .i18n import tr, trn
from .storage.index import IndexBusy

TEMPLATE = "_settings_abfragen_form.html"
HEADER = b"x-zeitarchiv-caller"
#: Dasselbe Muster wie in der Integration (api.py, _CALLER). Was nicht passt, zählt ohne Namen.
CALLER = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._/\-]{0,63}")
#: Höchstens so viele Abnehmer; weitere Namen landen bei ihrer Art ohne Namen.
MAX_CONSUMERS = 12
#: Schreiben zählt der Verbindungsstatus.
SKIPPED = frozenset({"/api/write"})

KIND_CARD, KIND_AI, KIND_ENERGY, KIND_INTEGRATION = "card", "ai", "energy", "integration"


def kind_of(path: str) -> str:
    if path.startswith("/api/card/"):
        return KIND_CARD
    if path.startswith("/api/ai/"):
        return KIND_AI
    if path in ("/api/energy", "/api/energy/months"):
        return KIND_ENERGY
    return KIND_INTEGRATION


def scope_of(path: str, query: bytes) -> dict:
    """Umfang einer Energie-Abfrage aus dem Query-String, für die Zeile „Zuletzt“. Sonst leer."""
    if kind_of(path) != KIND_ENERGY:
        return {}
    params = parse_qs(query.decode("latin-1"), max_num_fields=64)
    first = {key: (values[0] if values else "")[:32] for key, values in params.items()}
    return {
        "entities": len(params.get("entity_id", [])),
        "resolution": first.get("resolution", ""),
        "from": first.get("from", ""),
        "to": first.get("to", ""),
        "year": first.get("year", ""),
    }


class ConsumerStats:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, dict] = {}

    def record(self, path: str, caller: str | None, status: int, duration_ms: float, query: bytes = b"",
               now: float | None = None) -> None:
        kind = kind_of(path)
        now = time.time() if now is None else now
        with self._lock:
            key = f"caller:{caller}" if caller else kind
            if key not in self._items and caller and len(self._items) >= MAX_CONSUMERS:
                key = kind
            item = self._items.setdefault(key, {
                "kind": kind, "caller": caller if key.startswith("caller:") else None, "count": 0, "busy": 0,
                "errors": 0, "last_ts": None, "last_busy_ts": None, "last_error_status": None, "last": None,
            })
            item["count"] += 1
            item["last_ts"] = now
            if status == 429:
                item["busy"] += 1
                item["last_busy_ts"] = now
            elif status >= 400:
                item["errors"] += 1
                item["last_error_status"] = status
            item["last"] = {"path": path, "status": status, "duration_ms": duration_ms, **scope_of(path, query)}

    def snapshot(self) -> list[dict]:
        with self._lock:
            items = [{**item, "last": dict(item["last"] or {})} for item in self._items.values()]
        return sorted(items, key=lambda item: item["last_ts"] or 0, reverse=True)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


STATS = ConsumerStats()


class ConsumerStatsMiddleware:
    """Zählt Abfragen mit dem Token der Integration je Abnehmer (siehe Modulkopf)."""

    def __init__(self, app, token: Callable[[], str], stats: ConsumerStats = STATS) -> None:
        self.app = app
        self.token = token
        self.stats = stats

    def _is_integration(self, auth: bytes) -> bool:
        """Läuft im Threadpool: Der Token kommt aus dem Index, und das Warten auf dessen Sperre (bis 8 s) hielte auf
        der Ereignisschleife jede andere Anfrage an. Ist der Index belegt, wird die Abfrage nur nicht gezählt."""
        try:
            token = self.token()
        except IndexBusy:
            return False
        return secrets.compare_digest(auth, f"Bearer {token}".encode("utf-8", "surrogatepass"))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "") if scope["type"] == "http" else ""
        if not path.startswith("/api/") or path in SKIPPED:
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        auth = headers.get(b"authorization")
        if auth is None or not await run_in_threadpool(self._is_integration, auth):
            await self.app(scope, receive, send)
            return
        raw = headers.get(HEADER, b"").decode("latin-1")
        caller = raw if CALLER.fullmatch(raw) else None
        started = time.perf_counter()
        status = 500

        async def send_wrapper(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            self.stats.record(path, caller, status, (time.perf_counter() - started) * 1000, scope.get("query_string", b""))


def make_router(templates: Jinja2Templates, tz: ZoneInfo, stats: ConsumerStats = STATS) -> APIRouter:
    router = APIRouter()

    def when(ts: float | None) -> str | None:
        return f"{format_timestamp(ts, tz)} {format_time(ts, tz)}" if ts else None

    def bound(value: str) -> str:
        """Epoche (Stundenwerte) als Datum, sonst wie gefragt (2026-12-01, 2026-12, 2026)."""
        return format_timestamp(int(value), tz) if value.isdigit() and len(value) >= 9 else value

    def row(item: dict) -> dict:
        names = {
            KIND_CARD: (tr("Lovelace-Karte"), tr("Karte „zeitarchiv-card“")),
            KIND_AI: (tr("KI-Zugriff"), tr("Über den MCP-Server von Home Assistant")),
            KIND_ENERGY: (tr("Andere Integration"), tr("Energiewerte, ohne Namen")),
            KIND_INTEGRATION: (tr("Integration"), tr("Meldungen, Katalog, Verbindungstest")),
        }
        name, detail = names[item["kind"]]
        if item["caller"]:
            name, detail = item["caller"], tr("Energiewerte") if item["kind"] == KIND_ENERGY else detail
        last = item["last"]
        parts = [last.get("path", "")]
        resolutions = {"hour": tr("Stunde"), "day": tr("Tag"), "month": tr("Monat"), "year": tr("Jahr")}
        if last.get("entities"):
            parts.append(trn("{count} Zähler", "{count} Zähler", last["entities"], count=last["entities"]))
        if last.get("resolution"):
            parts.append(resolutions.get(last["resolution"], last["resolution"]))
        if last.get("from") and last.get("to"):
            parts.append(f"{bound(last['from'])} – {bound(last['to'])}")
        if last.get("year"):
            parts.append(last["year"])
        if last.get("duration_ms") is not None:
            parts.append(f"{format_value(last['duration_ms'] / 1000, 1)} s")
        notes = []
        if item["busy"]:
            notes.append(tr("{count}× belegt (429), zuletzt {time}", count=item["busy"],
                            time=format_time(item["last_busy_ts"], tz)))
        if item["errors"]:
            notes.append(tr("{count}× Fehler, zuletzt Status {status}", count=item["errors"],
                            status=item["last_error_status"]))
        return {
            "name": name, "detail": detail, "count": format_int(item["count"]), "last_at": when(item["last_ts"]),
            "last": " · ".join(part for part in parts if part), "notes": notes,
        }

    @router.get("/settings/consumers", response_class=HTMLResponse)
    def consumers_form(request: Request) -> HTMLResponse:
        rows = [row(item) for item in stats.snapshot()]
        return templates.TemplateResponse(
            request, TEMPLATE, {"ab_rows": rows, "ab_open": request.query_params.get("open") == "1"},
        )

    return router
