"""Routen der Export-API (ROADMAP 1.65): ``GET /api/v1/export/entities``, ``GET /api/v1/export/query`` und die
maschinenlesbare Beschreibung ``GET /api/v1/export/openapi.json`` (Schritt B3).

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

``openapi.json`` braucht keinen Token (sie enthält keine Daten, Postman importiert sie per Link), gibt es aber nur bei
eingeschaltetem Lesezugriff (sonst 404) und nicht im Demo-Modus (503). Sie beschreibt nur ``/api/health`` und den
Export, erzeugt aus den Routen selbst; Kopfzeilen wie ``Authorization`` ersetzt das Bearer-Schema, interne Kopfzeilen
der Integration und die FastAPI-Validierungsfehler (422, die Routen prüfen selbst) fallen weg. Die Swagger-Seite der
App (``read_access_routes.py``) liest dieselbe Beschreibung.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse

from . import export_api, formats, i18n, read_access
from .read_access import ReadAccess
from .storage.index import Index

VERSION_HEADER = "X-Zeitarchiv-Api-Version"
#: Gleichzeitige Abfragen und wie lange eine weitere wartet, bevor sie 429 bekommt.
MAX_RUNNING = 2
WAIT_SECONDS = 5.0
RETRY_AFTER_SECONDS = 5

OPENAPI_PATH = "/api/v1/export/openapi.json"
#: Pflichtparameter der Abfrage (in der Route optional, damit ihr Fehlen 400 ``bad_parameter`` ergibt, nicht 422).
REQUIRED = ("entity_ids", "start", "end")
#: Gruppe in Swagger UI (sonst „default“).
TAG = "Export"
#: Was die Beschreibung zeigt, in dieser Reihenfolge.
DOCUMENTED = ("/api/health", "/api/v1/export/entities", "/api/v1/export/query", "/api/v1/export/readings",
              "/api/v1/export/report")

# Texte der Beschreibung: Englisch wie die Fehlermeldungen (Clients und Postman lesen sie, nicht die Oberfläche).
DESCRIPTION = (
    "Read-only access to the Zeitarchiv archive for scripts, Grafana (Infinity) and other tools. "
    "Authenticate with the read token from Settings → Connection → API access (read-only) "
    "(`Authorization: Bearer <read token>`); only shared entities are visible. "
    "Times go in as Unix time in seconds (values from 10^11 on count as milliseconds) and come back as `ts` "
    "and as ISO 8601 `time` with offset. Errors have the form `{\"detail\": {\"code\": …, \"message\": …}}`; "
    "rely on `code` only. Long queries come in parts: ask again with `start=next_start` until it is `null`. "
    "Values after `complete_until` are provisional."
)
HEALTH_DOC = {
    "summary": "Connection test",
    "description": "Answers `{\"status\": \"ok\", …}` for a valid read token. 401 if the token is missing or wrong, "
    "or read access is switched off.",
}
_ERROR = {"type": "object", "properties": {"detail": {"type": "object", "properties": {
    "code": {"type": "string"}, "message": {"type": "string"}}}}}


_READINGS_EXAMPLE = {
    "api_version": "1", "time_zone": "Europe/Berlin", "at_ts": 1798758000, "at": "2027-01-01T00:00:00+01:00",
    "meters": [{
        "entity_id": "sensor.grid_import", "name": "Grid import", "meter_number": "1EMH0012345678", "unit": "kWh",
        "value": 12375.678, "ts": 1798756200, "time": "2026-12-31T23:30:00+01:00",
    }],
}


_REPORT_EXAMPLE = {
    "api_version": "1", "time_zone": "Europe/Berlin", "from": "2026-11-01", "to": "2026-11-30", "running": False,
    "meters": [{
        "entity_id": "sensor.grid_import", "name": "Grid import", "meter_number": "1EMH0012345678", "unit": "kWh",
        "start": 12100.2, "end": 12375.7, "gain": 275.5, "prior": 260.0, "change_percent": 6, "note": "",
    }],
    "text": "Meter report 01/11/2026 – 30/11/2026\n\nGrid import (1EMH0012345678)\n  …",
}


def _errors(*cases: tuple[int, str, str]) -> dict:
    """Antworten für die OpenAPI-Beschreibung: je Status ein Beispiel mit Code und Anlass."""
    grouped: dict[int, list[tuple[str, str]]] = {}
    for status, code, when in cases:
        grouped.setdefault(status, []).append((code, when))
    return {
        status: {
            "description": "; ".join(f"`{code}`: {when}" for code, when in items),
            "content": {"application/json": {"schema": _ERROR, "example": {
                "detail": {"code": items[0][0], "message": items[0][1]}}}},
        }
        for status, items in grouped.items()
    }


_AUTH_ERRORS = (
    (401, "unauthorized", "missing or invalid token, or read access is switched off"),
    (403, "integration_token", "the integration token cannot be used here; use the read token"),
    (503, "demo_mode", "Zeitarchiv is running in demo mode"),
)
_ENTITIES_EXAMPLE = {
    "api_version": "1", "time_zone": "Europe/Berlin", "entities": [{
        "entity_id": "sensor.power", "name": "Power", "kind": "counter", "unit": "kWh", "default_agg": "delta",
        "aggs": ["delta"], "first_ts": 1793487600, "first": "2026-11-01T00:00:00+01:00",
        "last_ts": 1793595600, "last": "2026-11-02T06:00:00+01:00",
    }],
}
_QUERY_EXAMPLE = {
    "api_version": "1", "resolution": "1d", "time_zone": "Europe/Berlin", "start": 1793487600, "end": 1793660400,
    "complete_until": 1794308400, "next_start": None, "data": [{
        "time": "2026-11-01T00:00:00+01:00", "ts": 1793487600, "entity_id": "sensor.power", "name": "Power",
        "unit": "kWh", "agg": "delta", "value": 1.5,
    }],
}


def export_openapi(routes: list) -> dict:
    """OpenAPI-Beschreibung nur von ``/api/health`` und dem Export, aus den Routen der App erzeugt.

    Erzeugt wird aus allen Routen und danach zugeschnitten: eingebundene Router stehen in ``app.routes`` nur
    verschachtelt (``_IncludedRouter``), ein Filter vorher fände die Export-Routen nicht."""
    spec = get_openapi(
        title="Zeitarchiv export API", version=export_api.API_VERSION, description=DESCRIPTION, routes=routes,
    )
    paths = spec.get("paths", {})
    spec["paths"] = {path: paths[path] for path in DOCUMENTED if path in paths}
    for path, item in spec["paths"].items():
        for operation in item.values():
            params = [param for param in operation.get("parameters", []) if param.get("in") != "header"]
            for param in params:
                # Swagger UI belegt die Felder nur aus ``example`` am Parameter vor, FastAPI schreibt die Beispiele
                # aber ins Schema (``schema.examples``).
                examples = param.get("schema", {}).get("examples")
                if examples:
                    param["example"] = examples[0]
                # Die Route nimmt sie optional an, um selbst mit 400 und Code zu antworten; für Swagger und
                # Client-Generatoren sind sie Pflicht.
                if param["name"] in REQUIRED:
                    param["required"] = True
            operation["tags"] = [TAG]
            if params:
                operation["parameters"] = params
            else:
                operation.pop("parameters", None)
            operation.get("responses", {}).pop("422", None)
            if path == "/api/health":
                operation.update(HEALTH_DOC)
                operation["responses"].update(_errors(_AUTH_ERRORS[0]))
    components = spec.setdefault("components", {})
    used = json.dumps(spec["paths"])
    schemas = {name: schema for name, schema in components.get("schemas", {}).items()
               if f"#/components/schemas/{name}" in used}
    components.pop("schemas", None)
    if schemas:
        components["schemas"] = schemas
    components["securitySchemes"] = {"readToken": {
        "type": "http", "scheme": "bearer", "description": "The read token (starts with `zr_`).",
    }}
    spec["security"] = [{"readToken": []}]
    spec["tags"] = [{"name": TAG, "description": "Connection test, shared entities and their values."}]
    return spec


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
    described: list[dict] = []  # einmal erzeugt; die Routen ändern sich nach dem Start nicht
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

    @router.get(OPENAPI_PATH, include_in_schema=False)
    def export_openapi_json(request: Request) -> JSONResponse:
        """Beschreibung für Postman, Client-Generatoren und die Swagger-Seite der App; ohne Token."""
        if demo_mode():
            raise _error(503, "demo_mode", "Zeitarchiv is running in demo mode; the export is not available")
        if not read_access.load(index).enabled:
            raise _error(404, "not_found", "read access is switched off")
        if not described:
            described.append(export_openapi(request.app.routes))
        return JSONResponse(described[0], headers={VERSION_HEADER: export_api.API_VERSION})

    @router.get(
        "/api/v1/export/entities",
        summary="Entities the read token may see",
        description="Kind (`measurement`, `counter`, `switch`, `state`), stored unit, possible `agg` values and the "
        "time span of each shared entity with data, sorted by `entity_id`. `first` and `last` are `null` if a stored "
        "time cannot be shown as a date (`first_ts` and `last_ts` then still hold the number).",
        responses={
            200: {"content": {"application/json": {"example": _ENTITIES_EXAMPLE}}}, **_errors(*_AUTH_ERRORS),
        },
    )
    def export_entities(
        request: Request, response: Response, authorization: str | None = Header(default=None),
    ) -> dict:
        """Entitäten, die der Lese-Token sehen darf: Art, Einheit, mögliche Verdichtungen, erster und letzter Wert."""
        access = authorize(request, authorization)
        response.headers[VERSION_HEADER] = export_api.API_VERSION
        return export_api.entities_answer(index, access, tz)

    # Alles als Text und ohne Pflichtfelder: geprüft wird erst nach dem Token (sonst verriete ein 422 vor dem 401 die
    # Route), und Fehler kommen in der eigenen Form statt als FastAPI-Validierungsfehler.
    @router.get(
        "/api/v1/export/query",
        summary="Values of shared entities",
        description="Every bucket that touches `[start, end)` comes in full; empty buckets are left out (`long`) or "
        "`null` (`wide`). Counters give the consumption per bucket, switches the on time in seconds, measurements "
        "`value` plus `min` and `max`; state entities only with `raw`. More than `max_points` values end before a "
        "point in time, `next_start` says where to continue.",
        responses={
            200: {"content": {"application/json": {"example": _QUERY_EXAMPLE}}},
            **_errors(
                (400, "bad_parameter", "a value is missing or invalid"),
                (400, "too_many_entities", f"more than {export_api.MAX_ENTITIES} entities"),
                (400, "agg_not_supported", "agg does not fit the kind, e.g. delta on a measurement"),
                (400, "resolution_not_supported", "state entities without raw, or wide with raw"),
                *_AUTH_ERRORS[:2],
                (404, "unknown_entity", "unknown or not shared (deliberately the same)"),
                (429, "busy", "two queries are already running; see Retry-After"),
                _AUTH_ERRORS[2],
            ),
        },
    )
    def export_query(
        request: Request,
        response: Response,
        entity_ids: str | None = Query(
            default=None, description=f"Comma-separated entity IDs, at most {export_api.MAX_ENTITIES}. Required.",
            examples=["sensor.power"],
        ),
        start: str | None = Query(
            default=None, description="Start, Unix time in seconds or milliseconds. Required.",
            examples=["1793487600"],
        ),
        end: str | None = Query(
            default=None, description="End (exclusive), Unix time in seconds or milliseconds. Required.",
            examples=["1793660400"],
        ),
        resolution: str | None = Query(
            default=None, description="Bucket size; `auto` (default) takes the finest that fits into `max_points`.",
            json_schema_extra={"enum": list(export_api.RESOLUTIONS)},
        ),
        agg: str | None = Query(
            default=None, description="Aggregation; default per kind (`default_agg` in the entity list).",
            json_schema_extra={"enum": list(export_api.ALL_AGGS)},
        ),
        format_: str | None = Query(
            default=None, alias="format", description="`long` (one row per value, default) or `wide` (one "
            "column per entity, measurements also `<entity_id>.min`/`.max`).",
            json_schema_extra={"enum": list(export_api.FORMATS)},
        ),
        max_points: str | None = Query(
            default=None, description=f"Values per response, 1 to {export_api.MAX_POINTS} "
            f"(default {export_api.DEFAULT_MAX_POINTS}).",
        ),
        tz_name: str | None = Query(
            default=None, alias="tz", description="IANA time zone for `1d` and `1M`; default: the app's.",
            examples=["Europe/Berlin"],
        ),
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

    @router.get(
        "/api/v1/export/readings",
        summary="Meter readings at a point in time",
        description="The last stored value of each counter up to the given time (never interpolated); `value` is `null` "
        "if there is none. Without `entity_ids`: the meters chosen on the page \"Meter readings\" that are shared, "
        "with their meter numbers. `date` means the end of that day in the app's time zone, `at` is Unix time; "
        "without both: now.",
        responses={
            200: {"content": {"application/json": {"example": _READINGS_EXAMPLE}}},
            **_errors(
                (400, "bad_parameter", "a value is missing or invalid"),
                (400, "not_a_counter", "readings exist for counters only"),
                *_AUTH_ERRORS[:2],
                (404, "unknown_entity", "unknown or not shared (deliberately the same)"),
                (429, "busy", "two queries are already running; see Retry-After"),
                _AUTH_ERRORS[2],
            ),
        },
    )
    def export_readings(
        request: Request,
        response: Response,
        entity_ids: str | None = Query(
            default=None, description="Comma-separated counter entity IDs.", examples=["sensor.grid_import"],
        ),
        date: str | None = Query(default=None, description="YYYY-MM-DD, end of that day.", examples=["2026-12-31"]),
        at: str | None = Query(default=None, description="Unix time in seconds or milliseconds."),
        authorization: str | None = Header(default=None),
    ) -> dict:
        """Zählerstände zu einem Zeitpunkt."""
        access = authorize(request, authorization)
        if not slots.acquire(timeout=WAIT_SECONDS):
            raise _error(
                429, "busy", "too many queries at the same time; try again shortly",
                {"Retry-After": str(RETRY_AFTER_SECONDS)},
            )
        try:
            answer = export_api.readings_answer(
                data_dir, index, access, tz, entity_ids=entity_ids, date_text=date, at=at, now=clock(),
            )
        except export_api.ExportError as err:
            raise _error(err.status, err.code, err.message) from None
        finally:
            slots.release()
        response.headers[VERSION_HEADER] = export_api.API_VERSION
        return answer

    @router.get(
        "/api/v1/export/report",
        summary="Meter report for a period",
        description="Start and end reading, increase, the same period a year before and the change for the shared "
        "meters of the page \"Meter readings\", plus the same as ready-made `text` in the app's language (e.g. for "
        "an e-mail). Without parameters: the last finished month. `period` with `date` gives the period containing "
        "that day; `from` and `to` any range, both days included.",
        responses={
            200: {"content": {"application/json": {"example": _REPORT_EXAMPLE}}},
            **_errors(
                (400, "bad_parameter", "a value is missing or invalid"), *_AUTH_ERRORS[:2],
                (429, "busy", "two queries are already running; see Retry-After"), _AUTH_ERRORS[2],
            ),
        },
    )
    def export_report(
        request: Request,
        response: Response,
        period: str | None = Query(
            default=None, description="`month` (default), `quarter` or `year`.",
            json_schema_extra={"enum": list(export_api.REPORT_PERIODS)},
        ),
        date: str | None = Query(default=None, description="YYYY-MM-DD, a day inside the wanted period."),
        from_: str | None = Query(default=None, alias="from", description="YYYY-MM-DD, first day."),
        to: str | None = Query(default=None, description="YYYY-MM-DD, last day."),
        authorization: str | None = Header(default=None),
    ) -> dict:
        """Zählerbericht „Verbrauch im Zeitraum“."""
        access = authorize(request, authorization)
        language = i18n.remembered_for_scripts(index, request.headers.get("accept-language", ""))
        if language:  # gilt nur für diese Anfrage (ContextVar im Thread der Route)
            i18n.current_language.set(language)
            formats.current_format.set(formats._format_for(request, index, language)[1])  # noqa: SLF001
        if not slots.acquire(timeout=WAIT_SECONDS):
            raise _error(
                429, "busy", "too many queries at the same time; try again shortly",
                {"Retry-After": str(RETRY_AFTER_SECONDS)},
            )
        try:
            answer = export_api.report_answer(
                data_dir, index, access, tz, period=period, date_text=date, start=from_, end=to, now=clock(),
            )
        except export_api.ExportError as err:
            raise _error(err.status, err.code, err.message) from None
        finally:
            slots.release()
        response.headers[VERSION_HEADER] = export_api.API_VERSION
        return answer

    return router
