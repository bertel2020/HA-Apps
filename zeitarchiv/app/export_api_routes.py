"""Routen der Export-API (ROADMAP 1.65, Schritt A): ``GET /api/v1/export/entities`` und ``GET /api/v1/export/query``.

Erreichbar über Port 8127 (je ein exaktes ``location =`` in nginx.conf), nur mit dem Lese-Token (read_access.py) bei
eingeschaltetem Lesezugriff. Reihenfolge der Prüfungen:

1. Demo-Modus: 503 ``demo_mode``, noch vor dem Token. Der Lese-Token liegt im Datenverzeichnis und gilt im Demo-Modus
   nicht; ein 401 ließe den Client den Fehler beim Token suchen.
2. Token: falsch, fehlt oder Lesezugriff aus 401 ``unauthorized``; der Token der Integration 403
   ``integration_token`` (er zählt nicht als Auth-Fehler der Integration).
3. Parameter und Entitäten (export_api.parse_request); unbekannt und nicht freigegeben sind beide 404.
4. Höchstens zwei Abfragen gleichzeitig, mit kurzer Wartezeit (Grafana lädt alle Panels auf einmal); sonst 429
   ``busy`` mit ``Retry-After``.

Fehler haben die Form ``{"detail": {"code", "message"}}`` wie die Token-Prüfung; jede Antwort trägt den Header
``X-Zeitarchiv-Api-Version``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response

from . import export_api
from .read_access import ReadAccess
from .storage.index import Index

VERSION_HEADER = "X-Zeitarchiv-Api-Version"
#: Gleichzeitige Abfragen und wie lange eine weitere wartet, bevor sie 429 bekommt.
MAX_RUNNING = 2
WAIT_SECONDS = 5.0
RETRY_AFTER_SECONDS = 5


def _error(status: int, code: str, message: str, headers: dict | None = None) -> HTTPException:
    return HTTPException(
        status_code=status, detail={"code": code, "message": message},
        headers={VERSION_HEADER: export_api.API_VERSION, **(headers or {})},
    )


def create_export_router(
    data_dir: Path, index: Index, tz: ZoneInfo, check_auth: Callable[..., ReadAccess | None],
    demo_mode: Callable[[], bool], now: Callable[[], datetime] | None = None,
) -> APIRouter:
    router = APIRouter()
    slots = threading.BoundedSemaphore(MAX_RUNNING)
    clock = now or (lambda: datetime.now(tz))

    def authorize(request: Request, authorization: str | None) -> ReadAccess:
        if demo_mode():
            raise _error(503, "demo_mode", "Zeitarchiv is running in demo mode; the export is not available")
        try:
            access = check_auth(authorization, getattr(request.state, "request_id", "-"), None, level="read")
        except HTTPException as exc:
            if exc.status_code == 401:
                raise _error(401, "unauthorized", "missing or invalid token, or read access is switched off") from None
            raise
        if access is None:
            raise _error(403, "integration_token", "the integration token cannot be used here; use the read token")
        return access

    @router.get("/api/v1/export/entities")
    def export_entities(
        request: Request, response: Response, authorization: str | None = Header(default=None),
    ) -> dict:
        """Entitäten, die der Lese-Token sehen darf: Art, Einheit, mögliche Verdichtungen, erster und letzter Wert."""
        access = authorize(request, authorization)
        response.headers[VERSION_HEADER] = export_api.API_VERSION
        return export_api.entities_answer(index, access, tz)

    # Alles als Text und ohne Pflichtfelder: geprüft wird erst nach dem Token (sonst verriete ein 422 vor dem 401 die
    # Route), und Fehler kommen in der eigenen Form statt als FastAPI-Validierungsfehler.
    @router.get("/api/v1/export/query")
    def export_query(
        request: Request,
        response: Response,
        entity_ids: str | None = Query(default=None),
        start: str | None = Query(default=None),
        end: str | None = Query(default=None),
        resolution: str | None = Query(default=None),
        agg: str | None = Query(default=None),
        format_: str | None = Query(default=None, alias="format"),
        max_points: str | None = Query(default=None),
        tz_name: str | None = Query(default=None, alias="tz"),
        authorization: str | None = Header(default=None),
    ) -> dict:
        """Werte freigegebener Entitäten (``long`` oder ``wide``), bei großen Fenstern in Teilen (``next_start``)."""
        access = authorize(request, authorization)
        try:
            parsed = export_api.parse_request(
                index, access, tz, entity_ids=entity_ids, start=start, end=end, resolution=resolution, agg=agg,
                format_=format_, max_points=max_points, tz_name=tz_name,
            )
        except export_api.ExportError as err:
            raise _error(err.status, err.code, err.message) from None
        if not slots.acquire(timeout=WAIT_SECONDS):
            raise _error(
                429, "busy", "too many queries at the same time; try again shortly",
                {"Retry-After": str(RETRY_AFTER_SECONDS)},
            )
        try:
            answer = export_api.query_answer(data_dir, index, tz, parsed, clock())
        except export_api.ExportError as err:
            raise _error(err.status, err.code, err.message) from None
        finally:
            slots.release()
        response.headers[VERSION_HEADER] = export_api.API_VERSION
        return answer

    return router
