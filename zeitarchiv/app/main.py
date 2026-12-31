"""Zeitarchiv-App: FastAPI-Anwendung und -Instanz (`app`).

Enthält die UI-Seitenrouten (Übersicht, Entitäten, Charts, Tabellen,
Dashboards, Einstellungen, Backup) sowie gemeinsam genutzten Zustand
(Index, StorageCoordinator, IngestionService, Zeitzone). `/api/*`,
Import-Reports und der Symcon-/CSV-/Home-Assistant-Import sind bewusst in
eigene Module ausgelagert (api_routes.py, report_routes.py,
import_routes.py) — siehe test_route_modules.py für den Architekturvertrag
dahinter. Details zum Gesamtaufbau: docs/architecture.md.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import logging
import math
import os
import platform
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from pydantic import BaseModel, Field
from starlette.datastructures import FormData, MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import Receive, Scope, Send

from .staleness import stale_thresholds
from .formatting import (
    iso_day,
    TYPE_LABELS,
    BACKUP_KEEP_COUNT_LABELS,
    BACKUP_SCHEDULE_LABELS,
    COMPACT_TARGET_BLOCKED_REASONS,
    COMPACT_TARGET_LABELS,
    DECIMALS_LABELS,
    DISPLAY_MODE_LABELS,
    FONT_SCALE_LABELS,
    GAP_THRESHOLD_LABELS,
    OUTLIER_BLOCKED_REASONS,
    OUTLIER_THRESHOLD_LABELS,
    RESOLUTION_BLOCKED_REASONS,
    RESOLUTION_LABELS,
    RETENTION_LABELS,
    VALUE_FILTER_HEARTBEAT_LABELS,
    CAPTURE_MODE_LABELS,
    VALUE_FILTER_LABELS,
    IGNORE_VALUES_LABELS,
    decimals_to_int,
    entity_display_name,
    format_compact_target,
    format_int,
    format_resolution,
    format_retention,
    format_size,
    format_time,
    format_timestamp,
    format_type,
    format_uptime,
    format_value,
)
from .limits import (
    MAX_CSV_UPLOAD_BYTES,
    MIN_EVENT_TS,
    MAX_CHART_ENTITIES,
    MAX_MULTI_QUERY_ENTITIES,
    MAX_TABLE_COLUMNS,
    MAX_SETTINGS_UPLOAD_BYTES,
    MAX_UI_ANALYSIS_ROWS,
    MAX_ZIP_MEMBERS,
    MAX_ZIP_UNCOMPRESSED_BYTES,
    MAX_ZIP_UPLOAD_BYTES,
)
from .log_source import load_log_lines, validate_log_request
from . import ai_usage, currency, demo_mode, formats, i18n
from .i18n import N_, tr
from . import supervisor_stats
from .logging_setup import (
    ACCESS_LOG_LABELS,
    DEFAULT_ACCESS_LOG_MODE,
    DEFAULT_LOG_LEVEL,
    LOG_AREA_LABELS,
    LOG_LEVEL_LABELS,
    configure_logging,
    log_http_request,
)
from .security import ensure_api_token, generate_api_token
from .background import BackgroundDependencies, BackgroundService
from .backup_scheduler import parse_schedule_time
from .storage import (
    backup,
    cleanup,
    entity_migration,
    entity_removal,
    hotbuffer,
    import_reports,
)
from .storage import backup_external
from .storage import query as query_mod
from .storage.index import (
    DEFAULT_COMPACT_TARGET,
    DEFAULT_DECIMALS,
    DEFAULT_GAP_THRESHOLD,
    DEFAULT_OUTLIER_THRESHOLD,
    DEFAULT_RESOLUTION,
    DEFAULT_RETENTION,
    DEFAULT_VALUE_FILTER,
    DEFAULT_VALUE_FILTER_HEARTBEAT,
    effective_outlier_threshold,
    gap_method,
    MAX_IGNORE_VALUES,
    TooManyIgnoreValues,
    normalize_ignore_values,
    outlier_detection_applies,
    parse_ignore_values,
    value_filter_decimals,
    MAX_CUSTOM_NAME_LENGTH,
    MAX_SAVED_NAME_LENGTH,
    DuplicateNameError,
    Index,
    IndexBusy,
    InvalidNameError,
)
from .storage.ingestion import IngestionService
from .storage.coordinator import CoordinatorBusy, StorageCoordinator
from .storage.manual_reading import CAPTURE_LIVE, is_manual
from .storage.paths import ENTITY_ID_MAX_LENGTH, ENTITY_ID_PATTERN, InvalidEntityIdError, validate_entity_id
from .timezone_config import load_timezone
from .version import APP_VERSION
from . import ai_settings_routes, api_routes, dashboard_grid, entity_areas, entity_category_routes, ha_integration, selection_routes
from . import capture_config, consumers, entity_link, read_access_routes
from .import_routes import ImportDependencies, ImportService
from .index_optimization import (
    build_index_detail_context,
    get_index_optimization_state,
    optimize_index,
)
from .housekeeping_routes import (
    HousekeepingDependencies,
    create_housekeeping_router,
    demo_data_context,
)
from .backup_external_routes import BackupExternalDependencies, create_backup_external_router
from .restore_routes import RestoreDependencies, create_restore_router
from .export_routes import ExportDependencies, create_export_router
from .entity_delete_routes import EntityDeleteDependencies, create_entity_delete_router
from .entity_facts_routes import EntityFacts, EntityFactsDependencies, create_entity_facts_router, visible_row_count as _visible_row_count
from .counter_jump_routes import CounterJumpDependencies, create_counter_jump_router
from .incident_routes import IncidentDependencies, create_incident_router
from .marked_values_routes import MarkedValuesDependencies, create_marked_values_router
from .switch_count_routes import SwitchCountDependencies, create_switch_count_router
from .report_routes import ReportDependencies, ReportService
from .energiedashboard_routes import (
    SETTING_HOURLY_BACKFILL_PENDING,
    EnergieDashboardDependencies,
    EnergieDashboardService,
    energiedashboard_role_count,
    entity_has_energiedashboard_role,
    is_energiedashboard_configured,
)
from . import meter_reading_page, meter_reading_report
from .wetter_routes import WetterDependencies, WetterService, back_wetter, is_wetter_configured, wetter_role_count
from . import cleanup_course, cleanup_stats, counter_bulk, data_quality, entity_usage, gap_recommendation, outlier_recommendation
from . import backup_page, card_elements, dashboard_links, dashboard_tiles, growth_history, overview_tiles, page_layout, page_refresh, table_period, top_entities
from .dashboard_tiles import tile_metric_context as _tile_metric_context
from .route_support import (
    MAX_FORM_FIELDS,
    STORAGE_LOCKED_TIMEOUT_SECONDS,
    UI_EXCLUSIVE_TIMEOUT_SECONDS,
    CrossSiteGuardMiddleware,
    UploadLimitExceeded,
    UploadSizeLimitMiddleware,
    copy_upload_limited,
    dir_size,
    storage_locked,
)
from . import notices as notices_mod
from . import version_check
from .notices import collect_notices
from .chart_period import calendar_bounds, compare_settings_or_400, entity_start_period, period_anchor_or_400
from .chart_types import CHART_EDITOR_CHART_TYPES, ENTITY_CHART_TYPES, chart_areas_clean, chart_areas_problem, chart_type_label, chart_type_key, editor_display_prefill, effective_chart_type, heatmap_states_clean, series_colors_clean, series_style_clean, stack_groups_clean, thresholds_clean
from .progress import activity_snapshot, register_source

logger = logging.getLogger(__name__)
trace_logger = logging.getLogger("zeitarchiv.trace")
# Bereits frühe Bootstrap-Fehler (insbesondere eine ungültige Zeitzone) sollen
# den redigierten Handler/Ringpuffer erreichen. Nach Öffnen des Index wird
# unten mit den gespeicherten Nutzerwerten erneut idempotent konfiguriert.
configure_logging(DEFAULT_LOG_LEVEL, DEFAULT_ACCESS_LOG_MODE)

EntityId = Annotated[
    str,
    Field(
        min_length=3,
        max_length=ENTITY_ID_MAX_LENGTH,
        pattern=ENTITY_ID_PATTERN,
    ),
]

APP_DIR = Path(__file__).resolve().parent
BASE_DIR = Path(os.environ.get("ZEITARCHIV_DATA_DIR", "/data"))
_OPTIONS = demo_mode.load_options(BASE_DIR)  # Auflösung siehe demo_mode.py (DEMO_MODUS_PLAN.md)
DEMO_MODE = demo_mode.resolve_demo_mode(_OPTIONS)
DATA_DIR = demo_mode.demo_dir(BASE_DIR) if DEMO_MODE else BASE_DIR
# Entpackter Symcon-db-Ordner aus einem ZIP-Upload (Konzept Abschnitt 03) — kein
# Bind-Mount mehr nötig, bleibt bis zum expliziten /import/delete erhalten.
SYMCON_IMPORT_DIR = DATA_DIR / "symcon_import"
# Optionale ID→Name-Zuordnung aus einer separat hochgeladenen settings.json
# (Konzept "Offene Punkte") — bleibt gespeichert (kein erneuter Upload bei
# jedem Seitenaufruf/Neustart nötig), bewusst außerhalb von SYMCON_IMPORT_DIR,
# damit ein erneuter db-ZIP-Upload (ersetzt SYMCON_IMPORT_DIR komplett, siehe
# extract_zip) die einmal hochgeladenen Namen nicht mit wegwirft; Symcon-
# Variablen-IDs bleiben über Re-Exports desselben Systems ohnehin stabil. Der
# "Daten löschen"-Button (import_delete()) räumt beides zusammen weg — ein
# bewusster, kompletter Reset der Import-Sitzung, keine zwei getrennten.
SYMCON_NAMES_PATH = DATA_DIR / "symcon_names.json"
SYMCON_SOURCE_META_PATH = DATA_DIR / "symcon_source.json"
# Wie SYMCON_NAMES_PATH auf Platte statt nur im Prozessspeicher: das reine
# In-Memory-_ScanCache (siehe unten) verliert seinen Inhalt bei jedem
# Server-Neustart, wodurch /import trotz unveränderter, längst entpackter
# Daten jedes Mal von neuem den kompletten Symcon-Ordner scannen musste —
# bei einem echten Export mit hunderten Variablen spürbar langsam. Die Datei
# hält denselben Scan über einen Neustart hinweg fest; ein neuer ZIP-Upload
# überschreibt sie ohnehin komplett, "Daten löschen" räumt sie mit auf.
SYMCON_SCAN_CACHE_PATH = DATA_DIR / "symcon_scan_cache.json"
# Eigener CSV-Import (Konzept "Offene Punkte") — bewusst getrennt von
# SYMCON_IMPORT_DIR: eigenes, viel einfacheres Format (eine Datei, ein Ziel-
# Entität statt hunderter Symcon-Variablen), soll auf der Import-Seite klar
# getrennt vom Symcon-Assistenten bleiben statt sich mit dessen Zustand zu
# vermischen. Nur eine Datei gleichzeitig — ein neuer Upload ersetzt die vorige.
CSV_IMPORT_DIR = DATA_DIR / "csv_import"
# Backup (eigene Seite "Backup") — jeder Lauf schreibt eine neue,
# per Zeitstempel benannte Datei in ein eigenes Verzeichnis (statt eine feste
# Datei zu überschreiben), damit mehrere Stände nebeneinander bestehen bleiben
# und einzeln herunterladbar sind (Backup-Liste). Aufräumen übernimmt
# prune_backups() nach den Einstellungen "Anzahl behalten"/"Max. Alter".
BACKUPS_DIR = DATA_DIR / "backups"
_restore_startup_result = backup.apply_pending_restore(DATA_DIR, BACKUPS_DIR)
BACKUP_DEFAULT_TIME = "03:30"
BACKUP_DEFAULT_WEEKDAY = 6
RETENTION_DEFAULT_TIME = "04:30"
RETENTION_DEFAULT_WEEKDAY = 6
BACKUP_WEEKDAY_OPTIONS = [
    (0, N_("Montag")), (1, N_("Dienstag")), (2, N_("Mittwoch")), (3, N_("Donnerstag")),
    (4, N_("Freitag")), (5, N_("Samstag")), (6, N_("Sonntag")),
]


TZ = load_timezone(_OPTIONS, on_invalid=logger.error)

# Je eine Stufe unter/über "Normal" (Einstellungen, Bereich "Darstellung").
#
# Frühere Version davon nutzte CSS "zoom" auf <body> statt dieses reinen
# Multiplikators — zoom skaliert zwar mit echtem Reflow (anders als
# transform:scale), reißt aber die Mauskoordinaten-Berechnung von <canvas>-
# Inhalten unter sich mit: ECharts/zrender berechnen Klick-/Hover-Position aus
# dem MouseEvent relativ zur eigenen Canvas-Bounding-Box, und genau dieser
# Bezug geriet unter zoom messbar daneben (sichtbar als "Mauszeiger wirkt
# versetzt" auf jedem Chart inkl. des Donut-Charts, und als Legenden, die
# scheinbar nicht auf Klicks reagierten). Da JEDE Seite mit einem Chart
# betroffen war, kam ein Gegen-zoom auf einzelne Chart-Container als Workaround
# nicht in Frage — stattdessen jetzt ein reiner Zahlen-Multiplikator
# (--font-scale), den nur einzelne font-size-Deklarationen per
# calc(Npx * var(--font-scale, 1)) aufgreifen. Kein <canvas> und keine
# Maus-Koordinate wird dadurch je berührt, das Problem ist damit strukturell
# ausgeschlossen statt nur kaschiert. Skaliert bewusst NUR Schriftgrößen, nicht
# Abstände/Breiten (die blieben in px) — die praktisch übliche Bedeutung einer
# "Schriftgröße"-Einstellung, und ohne den Aufwand, jede Größenangabe im
# geteilten Stylesheet und in den Seiten-eigenen <style>-Blöcken anzufassen.
#
# Die Schlüssel bleiben über Umbenennungen hinweg stabil, damit gespeicherte
# Einstellungen ohne Migration gültig bleiben. Die Randstufen "Kleiner" (0,9)
# und "Größer" (1,4) sind wieder entfallen — 0,9 unterschied sich zu wenig von
# "Klein", 1,4 verschärfte den Seitenüberlauf auf schmalen Viewports;
# LEGACY_FONT_SCALE bildet ihre gespeicherte Auswahl auf die nächstgelegene
# verbliebene Stufe ab statt pauschal auf "Normal".
FONT_SCALE = {"1": "1", "2": "1.125", "3": "1.25"}
DASHBOARD_ROW_HEIGHT = {"1": 210, "2": 218, "3": 228}
LEGACY_FONT_SCALE = {"0": "1", "4": "3"}
COLOR_SCHEME_LABELS = {
    "zeitarchiv": N_("Zeitarchiv"),
    "home_assistant": N_("Home Assistant"),
    "modern": N_("Modern"),
}
COLOR_MODE_LABELS = {
    "auto": N_("Automatisch"),
    "light": N_("Hell"),
    "dark": N_("Dunkel"),
}
# Vormals eine pro-Chart-Einstellung (saved_charts.dashboard_animation) — gilt
# jetzt global für alle Dashboard-Kacheln (Einstellungen → Darstellung), da
# eine Kachel-für-Kachel-Steuerung in der Praxis kaum genutzt wurde und die
# Chart-Bearbeitung dafür unnötig überladen hat.
DASHBOARD_ANIMATION_LABELS = {"1": N_("An"), "0": N_("Aus")}
# Steuert, wohin "/" (Ingress-Root — was beim Öffnen von Zeitarchiv über die
# HA-Sidebar erscheint) weiterleitet. Die Übersicht selbst lebt dafür unter
# der eigenen URL "/uebersicht" statt weiter unter "/" — die Topnav
# verlinkt "Übersicht" fest auf "/uebersicht", damit dieser Link IMMER zur
# Übersicht führt, unabhängig von dieser Einstellung (sonst würde er bei
# startseite="energiedashboard" auf sich selbst zurückverweisen und die
# Übersicht wäre über die Topnav gar nicht mehr erreichbar).
STARTSEITE_LABELS = {
    "uebersicht": N_("Übersicht"), "energiedashboard": N_("Energiedashboard"), "wetterdashboard": N_("Wetterdashboard"),
}


def _current_font_scale() -> str:
    """Gespeicherte Stufe als garantiert gültiger FONT_SCALE-Schlüssel — einzige
    Stelle, die den Rohwert aus der Settings-Tabelle auslegt. Kontextprozessor,
    Einstellungsformular und Diagnose lesen darüber, damit eine entfallene Stufe
    überall dieselbe Ersatzstufe ergibt statt im Formular als leeres Label
    durchzuschlagen."""
    font_scale = index.get_setting("font_scale", "1")
    font_scale = LEGACY_FONT_SCALE.get(font_scale, font_scale)
    if font_scale not in FONT_SCALE:
        font_scale = "2"
    return font_scale


def _current_legend_size() -> str:
    """Globale Legendengröße (Einstellungen → Darstellung): "normal" oder "small"."""
    value = index.get_setting("legend_size", "normal")
    return value if value in _GLOBAL_LEGEND_SIZES else "normal"


def _font_scale_context(request: Request) -> dict:
    """Starlette context_processor: läuft für JEDE TemplateResponse automatisch
    mit, ohne dass jede einzelne Route den Skalierungsfaktor selbst in ihren
    Kontext aufnehmen müsste."""
    font_scale = _current_font_scale()
    color_scheme = index.get_setting("color_scheme", "zeitarchiv")
    color_mode = index.get_setting("color_mode", "auto")
    if color_scheme not in COLOR_SCHEME_LABELS:
        color_scheme = "zeitarchiv"
    if color_mode not in COLOR_MODE_LABELS:
        color_mode = "auto"
    dashboard_animation = index.get_setting("dashboard_animation", "1")
    if dashboard_animation not in DASHBOARD_ANIMATION_LABELS:
        dashboard_animation = "1"
    return {
        "font_scale_value": FONT_SCALE[font_scale],
        "legend_size_global": _current_legend_size(),
        "page_layout": page_layout.current(index),
        "page_refresh": page_refresh.current(index),
        "dashboard_row_height": DASHBOARD_ROW_HEIGHT[font_scale],
        "color_scheme": color_scheme,
        "color_mode": color_mode,
        "dashboard_animation_enabled": dashboard_animation == "1",
        # Für den Demo-Banner (base.html) — auf JEDER Seite sichtbar, auch auf
        # der einen, die den Rest der Topnav abbestellt
        # (_energiedashboard_report.html), deshalb hier global statt nur an
        # den zwei Stellen (Housekeeping, Einstellungen), die DEMO_MODE bisher
        # schon einzeln in ihren Kontext aufnahmen.
        "demo_mode_active": DEMO_MODE,
        # Seite steckt im Kachel-Popup des Dashboards (iframe, ?popup=1): ohne Topnav
        # und Rücklinks, nur lesend (siehe tile-popup.js, Roadmap 1.55).
        "popup_mode": request.query_params.get("popup") == "1",
    }


def _nav_dashboards_context(request: Request) -> dict:
    """Für das aufklappbare "Dashboards"-Menü in _topnav.html — läuft wie
    _font_scale_context automatisch für JEDE TemplateResponse mit, statt dass
    jede der ~10 Seiten, die _topnav.html einbinden, die Dashboard-Liste
    selbst in ihren Kontext aufnehmen müsste. list_dashboards() ist eine
    einfache, indexierte SELECT-Abfrage ohne Joins — auch bei vielen
    Dashboards auf jeder Seite unproblematisch.

    nav_energiedashboard_enabled kommt aus derselben settings-Tabelle wie das
    Energiedashboard selbst (energiedashboard_routes.py) — das Energiedashboard
    ist bewusst KEIN Eintrag in nav_dashboards_list (keine Zeile in
    dashboards), sondern ein fester, eigener Menüpunkt oberhalb der Liste."""
    return {
        "nav_dashboards_list": index.list_dashboards(),
        "nav_energiedashboard_enabled": index.get_setting("energiedashboard_enabled", "0") == "1",
        "nav_wetterdashboard_enabled": index.get_setting("wetterdashboard_enabled", "0") == "1",
        "nav_meter_readings": index.has_counter_entities(),
        "dashboard_links": lambda own: dashboard_links.navigation(index, request, own),  # Funktion: nur Dashboard-Seiten rechnen
    }


def _app_root_context(request: Request) -> dict:
    """Ingress-Präfix für absolute Links; lokal bleibt die App bei ``/``."""
    ingress_path = request.headers.get("x-ingress-path", "").rstrip("/")
    if (
        ingress_path
        and ingress_path.startswith("/")
        and ".." not in ingress_path
        and all(char.isalnum() or char in "/_-" for char in ingress_path)
    ):
        app_root = ingress_path
    else:
        app_root = str(request.scope.get("root_path", "")).rstrip("/")
    return {"app_root": app_root}


def _collect_all_notices(include_muted: bool = False) -> list[dict]:
    """Ein Aufhänger für drei gleichlautende collect_notices()-Aufrufstellen
    statt derselben elf Argumente je einmal (_background existiert erst
    später im Modul — unproblematisch, gebunden wird erst beim Aufruf)."""
    purge_preview = _background.load_purge_preview()
    return collect_notices(
        index, DATA_DIR / "index.sqlite", TZ, purge_preview["totals"],
        _background.storage_reconcile_last, _background.stale_entity_count_cached, _background.last_scheduler_tick,
        _background.last_reconcile_tick, _background.reconcile_in_progress(), _background.host_disk_usage_cached,
        _background.last_backup_worker_tick, _background.backup_progress.running, _background.demo_dir_info_cached,
        coordinator_busy_events=storage_coordinator.recent_busy_events(),
        duplicate_ratio_events=ingestion_service.recent_duplicate_ratio_events(),
        purge_rows=purge_preview["rows"], include_muted=include_muted,
    )


def _notices_context(request: Request) -> dict:
    """Für das Hinweis-Center (Glocken-Icon) in _topnav.html — läuft wie
    _app_root_context automatisch für JEDE TemplateResponse mit, statt dass
    jede der ~10 Seiten, die _topnav.html einbinden, die Hinweisliste selbst
    in ihren Kontext aufnehmen müsste. collect_notices() fragt bewusst nur
    günstige Werte ab (PRAGMA-Stats, LIMIT-1-Queries), siehe notices.py."""
    return {
        "notices": notices_mod.cached_notices(_collect_all_notices),
        "snooze_labels": notices_mod.SNOOZE_LABELS,
        # Rein im Arbeitsspeicher (siehe activity_snapshot()) — kein Datei-
        # oder Datenbankzugriff, deshalb tragbar in einem Kontextprozessor,
        # der bei JEDER TemplateResponse mitläuft. Serverseitig gerendert,
        # damit die Kopfleiste schon beim Seitenaufbau stimmt statt erst nach
        # dem ersten Poll; aktuell hält sie danach topnav-activity.js.
        "activity": activity_snapshot(),
    }


# Ohne die Doku-Seiten von FastAPI (/docs, /redoc, /openapi.json, Entscheidung 18.12.2026): Über Ingress beschrieben
# sie alle internen Routen, und Swagger kam vom CDN. Die Export-API hat ihre eigene, gepflegte Beschreibung
# (export_api_routes.py, /api/v1/export/openapi.json) und die Seite „API ausprobieren“.
app = FastAPI(
    title="Zeitarchiv", dependencies=i18n.dependencies(lambda: index), docs_url=None, redoc_url=None, openapi_url=None,
)
templates = Jinja2Templates(
    directory=str(APP_DIR / "templates"),
    context_processors=[_font_scale_context, _app_root_context, _nav_dashboards_context, _notices_context, i18n.make_context_processor(lambda: index)],
)
i18n.install(templates)
i18n.set_background_language(lambda: index)
templates.env.filters["retranslate"] = i18n.retranslate
app.include_router(i18n.make_router(lambda: index))
app.include_router(ai_settings_routes.make_router(lambda: index, templates, TZ))
app.include_router(selection_routes.make_router(lambda: index, templates, DATA_DIR, TZ))
app.include_router(entity_category_routes.make_router(lambda: index, templates, lambda: _add_category_column()))
app.include_router(dashboard_grid.make_router(lambda: index))
app.include_router(dashboard_links.make_router(lambda: index))


class RequestLoggingMiddleware:
    """Reine ASGI-Middleware statt BaseHTTPMiddleware (siehe ROADMAP.md,
    "Neu seit 0.76.1", Punkt 2) — BaseHTTPMiddleware führt die eigentliche
    Route in einem zweiten, über einen Memory-Stream verbundenen anyio-Task
    aus; bricht der Client mitten im Antwort-Versand ab, erzeugte genau das
    CancelledError/WouldBlock-Tracebacks ("Exception in ASGI application").
    Reines ASGI kennt diesen zweiten Task nicht, das Problem entfällt
    strukturell. request.state.request_id bleibt erhalten (dieselbe scope,
    api_routes.py liest es zur Ingest-Log-Korrelation) — muss VOR dem
    Aufruf der inneren App gesetzt werden, damit die Route es sieht."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        request_id = secrets.token_hex(6)
        scope.setdefault("state", {}).update(request_id=request_id, started=started)
        status_code = 500

        async def send_wrapper(message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            log_http_request(
                scope["method"], scope["path"], 500,
                (time.perf_counter() - started) * 1000, request_id=request_id,
            )
            raise
        log_http_request(
            scope["method"], scope["path"], status_code,
            (time.perf_counter() - started) * 1000, request_id=request_id,
        )


class SecurityHeadersMiddleware:
    """Reine ASGI-Middleware statt BaseHTTPMiddleware — siehe
    RequestLoggingMiddleware oben für die Begründung."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = (
                    "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'; "
                    "img-src 'self' data:; connect-src 'self'; "
                    # Seit ZG-14 liegen IBM Plex Sans/Mono als WOFF2 unter
                    # static/fonts/ und werden in app.css per @font-face gebunden.
                    # Vorher musste hier fonts.gstatic.com (die Schriftdateien) und
                    # fonts.googleapis.com (deren Stylesheet) offen stehen.
                    "font-src 'self'; "
                    "style-src 'self' 'unsafe-inline'; "
                    # Alpine.js' Standard-Build kompiliert x-* Ausdrücke über
                    # AsyncFunction und benötigt deshalb unsafe-eval. unsafe-inline wird
                    # für die bestehenden seitenlokalen Skripte/Handler benötigt. Externe
                    # Skriptquellen bleiben trotzdem vollständig auf 'self' begrenzt.
                    "script-src 'self' 'unsafe-inline' 'unsafe-eval'"
                )
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "SAMEORIGIN"
                headers["Referrer-Policy"] = "same-origin"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            await send(message)

        await self.app(scope, receive, send_wrapper)


class _CachedStaticFiles(StaticFiles):
    """StaticFiles liefert nur Last-Modified/ETag, kein Cache-Control — sicher
    lang cachebar, weil jede static/-Referenz einen Query-Parameter mit dem
    Inhalts-Hash der Datei trägt (asset() unten), der sich mit ihr mitändert.

    Eine Ausnahme trägt ihre Sicherheit anders: Die Schriften unter
    static/fonts/ werden aus app.css per url() referenziert und können dort
    keinen Parameter mitführen. Für sie gilt stattdessen die Regel, dass ein
    Update einen neuen Dateinamen bekommt (ZG-14)."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


# Zuerst eingehängt, damit sie innen sitzt: Die Anfrage-Protokollierung sieht dann auch die abgewiesenen Uploads.
app.add_middleware(
    UploadSizeLimitMiddleware,
    limits={"/import/upload": MAX_ZIP_UPLOAD_BYTES, "/import/settings-upload": MAX_SETTINGS_UPLOAD_BYTES, "/import/csv/upload": MAX_CSV_UPLOAD_BYTES},
)
app.add_middleware(CrossSiteGuardMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(consumers.ConsumerStatsMiddleware, token=lambda: _current_api_token())
app.add_middleware(GZipMiddleware, minimum_size=500)  # bislang kein Content-Encoding irgendwo
app.mount("/static", _CachedStaticFiles(directory=str(APP_DIR / "static")), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    # Browser fragen dieses Icon unabhängig vom aktuellen app_root-Präfix (Ingress)
    # immer unter dem Wurzelpfad an — ohne diese Route landet das als 404 im
    # Access-Log, obwohl das Addon-Icon längst existiert (addon/icon.png).
    return FileResponse(APP_DIR.parent / "icon.png", media_type="image/png")
class _AssetVersions:
    """Cache-Buster je Datei, aus ihrem Inhalt gebildet (ZG-05).

    Bis 0.84.0 waren css_v/js_v/vendor_v drei Zahlen: die jüngste mtime über
    alle Dateien eines Ordners. Das hatte zwei Fehler, und beide kosteten den
    Nutzer Bandbreite.

    Erstens speichert Git keine mtimes. Ein frischer CI-Checkout setzt alle
    Dateien auf die Checkout-Zeit, und COPY im Dockerfile übernimmt sie —
    vendor_v änderte sich damit bei JEDEM Release, auch wenn ECharts seit
    Monaten unverändert war. Jedes Add-on-Update ließ jeden Nutzer 1,0 MB
    ECharts neu laden, für nichts.

    Zweitens war es EINE Zahl über ALLE Dateien eines Ordners. Eine Änderung
    an einer der 30 JS-Dateien entwertete den Zwischenspeicher aller dreißig.

    Ein Inhalts-Hash behebt beides: Er ändert sich genau dann, wenn sich der
    Inhalt ändert, und nur für die betroffene Datei. Bei gleichem Inhalt
    liefert er nach jedem Rebuild denselben Wert.

    Gehasht wird nur, wenn (mtime, Größe) sich seit dem letzten Mal geändert
    haben — im Betrieb also einmal je Datei, danach kostet ein Aufruf einen
    stat() und einen Dict-Zugriff. Damit braucht es kein Zeitfenster mehr wie
    beim Vorgänger, und eine Änderung beim Entwickeln wirkt sofort statt erst
    nach einer Sekunde.

    Der Hash ist blake2b auf 8 Hexzeichen gekürzt. Das ist keine
    Sicherheitsfunktion, sondern eine Kennung: 32 Bit reichen, um zwei
    Fassungen derselben Datei zu unterscheiden, und ein kurzer Wert hält die
    URL lesbar.
    """

    def __init__(self, wurzel: Path) -> None:
        self._wurzel = wurzel
        self._cache: dict[str, tuple[tuple[int, int], str]] = {}

    def __call__(self, pfad: str) -> str:
        datei = self._wurzel / pfad
        bekannt = self._cache.get(pfad)
        try:
            zustand = datei.stat()
            kennung = (zustand.st_mtime_ns, zustand.st_size)
            if bekannt is not None and bekannt[0] == kennung:
                return bekannt[1]
            version = hashlib.blake2b(datei.read_bytes(), digest_size=4).hexdigest()
        except OSError:
            # Datei fehlt oder ist nicht lesbar: den zuletzt bekannten Wert
            # behalten, statt den Seitenaufbau an einem Cache-Buster scheitern
            # zu lassen. Dass ein Pfad überhaupt existiert, prüft
            # tests/test_asset_versions.py über alle Templates hinweg — zur
            # Laufzeit ist das der falsche Ort dafür.
            return bekannt[1] if bekannt else "0"
        self._cache[pfad] = (kennung, version)
        return version


asset_versions = _AssetVersions(APP_DIR / "static")


@pass_context
def asset(kontext, pfad: str) -> str:
    """Vollständige URL eines Assets unter static/, mit Cache-Buster.

    Ersetzt die Schreibweise "{{ app_root }}/static/<pfad>?v={{ css_v }}", die
    an 172 Stellen stand. Zwei Fehler waren dort jederzeit möglich und fielen
    beide erst beim Nutzer auf: den Präfix vergessen (ZG-03) oder den
    Cache-Buster vergessen (ZG-05, dann greift das immutable-Cache-Control von
    _CachedStaticFiles auf eine Datei, die sich noch ändert). Beides kann eine
    neue Zeile jetzt nicht mehr, weil sie nur noch den Pfad nennt.

    app_root kommt aus _app_root_context() und steht in jeder
    TemplateResponse. Der Rückfall auf "" ist für Tests, die ein Template
    direkt rendern.
    """
    return f"{kontext.get('app_root', '')}/static/{pfad}?v={asset_versions(pfad)}"


# Cache-Busting fürs geteilte Stylesheet (siehe app/static/css/README.md),
# macht das lange "immutable" Cache-Control von _CachedStaticFiles sicher.
# format_int/format_value als Jinja-Filter statt jede Stelle einzeln in Python
# vorzuformatieren: hier gerenderte Zahlen (Import-Vorschau/-Ergebnis, siehe
# _import_dry_run.html/_import_result.html) stecken in Dataclass-Listen aus
# storage/symcon_import.py, für die ein eigener "_label"-Wrapper pro Feld
# unverhältnismäßig wäre. Einzige Ausnahme von der sonstigen Konvention
# "in Python formatieren, _label ans Template reichen" — bewusst, weil die
# Alternative (jede Dataclass-Zahl vor jedem Render manuell in ein Dict mit
# *_label-Kopien übersetzen) hier mehr Code für denselben Zweck wäre.
templates.env.filters["format_int"] = format_int
templates.env.filters["format_value"] = format_value
templates.env.filters["format_money"] = currency.format_money
# Eine Funktion statt der drei Zahlen css_v/js_v/vendor_v (ZG-05). Ein
# Template schreibt {{ asset('js/pages/statistik.js') }} und bekommt Präfix und
# Cache-Buster mitgeliefert; welcher der drei Ordner gemeint ist, muss es nicht
# mehr wissen. Die Begründung für den Inhalts-Hash steht bei _AssetVersions.
templates.env.globals["asset"] = asset
# Zeitzone des Servers für die Oberfläche (data-tz am <html>, static/js/server-time.js):
# Datumsangaben dürfen nicht in der Zeitzone des Browsers entstehen.
templates.env.globals["server_tz"] = str(TZ)
# Namenslänge für Dashboards/Charts/Tabellen: als maxlength in die
# Eingabefelder, damit die Grenze schon beim Tippen gilt statt erst beim
# Speichern. Die verbindliche Prüfung bleibt serverseitig
# (_ensure_valid_name_locked() im Index) — maxlength ist nur die Bequemlichkeit.
templates.env.globals["max_name_length"] = MAX_SAVED_NAME_LENGTH
# Upload-Grenzen zentral aus limits.py an die Oberfläche weiterreichen. So
# zeigen die Dropzones stets dieselben Werte an, die das Backend tatsächlich
# durchsetzt, statt leicht veraltende Zahlen in mehreren Templates zu pflegen.
templates.env.globals["import_limits"] = {
    "zip_upload_gib": MAX_ZIP_UPLOAD_BYTES // (1024 * 1024 * 1024),
    "csv_upload_mib": MAX_CSV_UPLOAD_BYTES // (1024 * 1024),
    "zip_uncompressed_gib": MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024 * 1024),
    "zip_members": format_int(MAX_ZIP_MEMBERS),
}

index = Index(DATA_DIR / "index.sqlite")
if _restore_startup_result and _restore_startup_result.get("success"):
    index.reset_outage_reporting()
_previous_shutdown_clean = index.get_setting("storage_clean_shutdown", "0") == "1"
# Bereits beim Prozessaufbau als "läuft/unsauber" markieren. Nur der reguläre
# Shutdown setzt den Wert zurück; ein Crash erzwingt beim nächsten Start den
# synchronen Sicherheitsabgleich.
index.set_setting("storage_clean_shutdown", "0")
configure_logging(
    index.get_setting("log_level", DEFAULT_LOG_LEVEL) or DEFAULT_LOG_LEVEL,
    index.get_setting("access_log_mode", DEFAULT_ACCESS_LOG_MODE) or DEFAULT_ACCESS_LOG_MODE,
)
_interrupted_backup_jobs = index.recover_interrupted_backup_jobs()
if _interrupted_backup_jobs:
    logger.warning(
        "Unterbrochene Backup-Jobs erkannt · event=backup_jobs_interrupted jobs=%d",
        _interrupted_backup_jobs,
    )
_interrupted_retention_jobs = index.recover_interrupted_retention_jobs()
if _interrupted_retention_jobs:
    logger.warning(
        "Unterbrochene Retention-Jobs erkannt · event=retention_jobs_interrupted jobs=%d",
        _interrupted_retention_jobs,
    )
# Bestehende Installationen hatten nur diesen erfolgreichen Last-run-Wert.
# Einmalig in die neue, semantisch eindeutige Einstellung übernehmen.
if not index.get_setting("retention_last_success"):
    _legacy_retention_last_run = index.get_setting("retention_enforcement_last_run")
    if _legacy_retention_last_run:
        index.set_setting("retention_last_success", _legacy_retention_last_run)
storage_coordinator = StorageCoordinator()

# Die gesamte Hintergrundarbeit — Wartungsplaner, Backup, Aufbewahrung,
# Speicherabgleich und die beiden teuren Vorschau-Zwischenspeicher — lebt seit
# 0.85.0 in background.py. Hier steht nur noch das Einhängen. Der Dienst wird
# bewusst SO FRÜH gebaut: Der Speicherabgleich läuft weiter unten noch vor dem
# ersten Request, also lange bevor es ein Energiedashboard oder Router gibt.
# count_stale_entities als Lambda, weil _count_stale_entities() weiter unten in
# dieser Datei steht — aufgelöst wird es erst beim Aufruf.
_background = BackgroundService(BackgroundDependencies(
    data_dir=DATA_DIR, tz=TZ,
    index=index,
    coordinator=storage_coordinator,
    base_dir=BASE_DIR, demo_mode_active=DEMO_MODE,
    backups_dir=BACKUPS_DIR,
    symcon_import_dir=SYMCON_IMPORT_DIR,
    csv_import_dir=CSV_IMPORT_DIR,
    backup_default_time=BACKUP_DEFAULT_TIME,
    backup_default_weekday=BACKUP_DEFAULT_WEEKDAY,
    retention_default_time=RETENTION_DEFAULT_TIME,
    retention_default_weekday=RETENTION_DEFAULT_WEEKDAY,
    count_stale_entities=lambda: _count_stale_entities(),
    ingest=lambda event: ingestion_service.ingest(event),
))






# Beim ersten Start (und defensiv auch nach einem manuell geleerten DB-Wert)
# muss vor dem Öffnen eines HTTP-Listeners ein nicht-leerer Token existieren.
# ZEITARCHIV_API_TOKEN ist ausschließlich der explizite Override für den
# lokalen Compose-/Virtualenv-Test; im Supervisor wird immer kryptografisch
# sicher generiert und anschließend in SQLite persistiert.
ensure_api_token(index, development_token=os.environ.get("ZEITARCHIV_API_TOKEN"))
ingestion_service = IngestionService(DATA_DIR, index, TZ, storage_coordinator)
_recovered_ingest_events = ingestion_service.recover_pending()
_requires_synchronous_reconciliation = bool(_restore_startup_result) or not _previous_shutdown_clean
_background.requires_synchronous_reconciliation = _requires_synchronous_reconciliation
if _requires_synchronous_reconciliation:
    with storage_coordinator.exclusive():
        _background.run_storage_reconciliation(repair=True)
else:
    logger.info(
        "Speicherindex-Abgleich wird nach dem Start im Hintergrund ausgeführt · "
        "event=storage_reconcile_scheduled"
    )
logger.info(
    "Zeitarchiv gestartet · event=application_started data_dir=%s log_level=%s access_log=%s",
    DATA_DIR,
    index.get_setting("log_level", DEFAULT_LOG_LEVEL),
    index.get_setting("access_log_mode", DEFAULT_ACCESS_LOG_MODE),
)


def _current_api_token() -> str:
    """Aktueller, immer nicht-leerer Token aus der settings-Tabelle."""
    return ensure_api_token(index)


_api_state = api_routes.ApiState()
_SERVER_STARTED_AT = _api_state.server_started_at
_CONNECTION_STATS = _api_state.connection_stats
_write_capture_lock = _api_state.write_capture_lock
_write_capture = _api_state.write_capture
_entity_trace_lock = _api_state.entity_trace_lock
_entity_trace = _api_state.entity_trace
_ENTITY_TRACE_DURATION_SECONDS = 15 * 60
app.include_router(
    api_routes.create_api_router(
        api_routes.ApiDependencies(
            data_dir=DATA_DIR, index=index, tz=TZ,
            coordinator=storage_coordinator, ingestion=ingestion_service,
            api_token=_current_api_token,
            app_version=APP_VERSION,
            collect_notices=_collect_all_notices,
            latest_backup=lambda: notices_mod.latest_backup_info(index),
            demo_mode_active=DEMO_MODE,
        ),
        _api_state,
    )
)
app.include_router(read_access_routes.make_router(lambda: index, templates, TZ, lambda: _CONNECTION_STATS))
app.include_router(consumers.make_router(templates, TZ))
app.include_router(meter_reading_page.make_router(lambda: index, templates, DATA_DIR, TZ))
app.include_router(meter_reading_report.make_router(lambda: index, templates, DATA_DIR, TZ))

_report_service = ReportService(ReportDependencies(
    data_dir=DATA_DIR,
    tz=TZ,
    coordinator=storage_coordinator,
    templates=templates,
    app_root_context=_app_root_context,
))
_reports_context = _report_service.context
app.include_router(_report_service.router())

_energiedashboard_service = EnergieDashboardService(EnergieDashboardDependencies(
    data_dir=DATA_DIR,
    index=index,
    tz=TZ,
    templates=templates,
    app_root_context=_app_root_context,
))
# Nachgereicht statt in BackgroundDependencies: Der Wartungsplaner braucht den
# Energiedashboard-Dienst (Stunden-Rollup-Backfill, Heatmap-Cache), der
# Hintergrunddienst selbst muss aber schon vor ihm existieren — siehe oben.
_background.energiedashboard_service = _energiedashboard_service
app.include_router(_energiedashboard_service.router())

_wetter_service = WetterService(WetterDependencies(
    data_dir=DATA_DIR,
    index=index,
    tz=TZ,
    templates=templates,
    app_root_context=_app_root_context,
))
app.include_router(_wetter_service.router())
# Nachgereicht: Die Karte „Ertrag und Wetter“ im Energiedashboard liest Sonnenstunden aus dem Wetter-Dienst.
_energiedashboard_service.wetter = _wetter_service
card_elements.bind(index, energie=_energiedashboard_service, wetter=_wetter_service)


@app.exception_handler(StarletteHTTPException)
async def _http_error_handler(request: Request, exc: StarletteHTTPException):
    """Wer eine unbekannte Adresse im Browser öffnet (gelöschtes Chart, altes Lesezeichen), bekommt eine Seite mit
    Navigation statt rohem JSON. Abrufe aus Skripten, htmx und der Integration behalten die JSON-Antwort."""
    wants_page = (
        request.method == "GET"
        and "text/html" in request.headers.get("accept", "")
        and "hx-request" not in request.headers
    )
    if exc.status_code != 404 or not wants_page:
        return await http_exception_handler(request, exc)
    detail = exc.detail if exc.detail != "Not Found" else ""
    return templates.TemplateResponse(request, "not_found.html", {"detail": detail}, status_code=404)


@app.exception_handler(cleanup.ResultLimitExceeded)
async def _result_limit_handler(
    _request: Request, exc: cleanup.ResultLimitExceeded
) -> JSONResponse:
    return JSONResponse(status_code=413, content={"detail": str(exc)})


@app.exception_handler(InvalidNameError)
async def _invalid_name_handler(
    _request: Request, exc: InvalidNameError
) -> JSONResponse:
    """Abgelehnter Dashboard-/Chart-/Tabellenname — zentral statt in jeder
    einzelnen Speichern-Route, weil die Prüfung selbst im Index sitzt (siehe
    _ensure_valid_name_locked()). 409 Conflict bei einer Namenskollision (die
    Anfrage ist wohlgeformt, sie kollidiert nur mit dem Bestand), 400 bei einem
    zu langen Namen. Die Editoren zeigen "detail" unverändert an."""
    status = 409 if isinstance(exc, DuplicateNameError) else 400
    return JSONResponse(status_code=status, content={"detail": str(exc)})


@app.exception_handler(InvalidEntityIdError)
async def _invalid_entity_id_handler(_request: Request, exc: InvalidEntityIdError) -> JSONResponse:
    """Eine ungültige Entitäts-ID aus Pfad oder Formular ist ein Eingabefehler (400), kein Serverfehler."""
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(query_mod.InvalidPeriodError)
async def _invalid_period_handler(_request: Request, exc: query_mod.InvalidPeriodError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})  # absurder offset (Code-Review B-N8/D-N3)


@app.exception_handler(IndexBusy)
async def _index_busy_handler(_request: Request, exc: IndexBusy) -> JSONResponse:
    """Das Index-Lock war nicht innerhalb von INDEX_LOCK_TIMEOUT_SECONDS frei
    (siehe _TimeoutLock in index.py) — z. B. während eines laufenden VACUUM,
    im schlimmsten Fall ein Self-Deadlock, den dieser Timeout gerade heilt.
    503 statt der übrigen 4xx-Handler oben, weil das keine fehlerhafte
    Anfrage ist, sondern ein "gleich nochmal versuchen"-Zustand."""
    return JSONResponse(
        status_code=503,
        content={"detail": tr("Datenbank kurzzeitig ausgelastet — bitte in ein paar Sekunden erneut versuchen.")},
    )


@app.exception_handler(CoordinatorBusy)
async def _coordinator_busy_handler(_request: Request, exc: CoordinatorBusy) -> JSONResponse:
    """Wie _index_busy_handler, aber für den Storage-Coordinator statt des
    Index-Locks (siehe CoordinatorBusy/storage_locked() in route_support.py)."""
    return JSONResponse(
        status_code=503,
        content={"detail": tr("Speicherzugriff kurzzeitig ausgelastet — bitte in ein paar Sekunden erneut versuchen.")},
    )


def _storage_locked(entity_ids_getter):
    return storage_locked(storage_coordinator, entity_ids_getter)


def _sparkline_paths(values: list[float], width: float = 84, height: float = 28, pad: float = 2) -> dict[str, str] | None:
    """Baut die "d"-Pfaddaten für Linie + Füllfläche einer Sparkline (Konzept
    Abschnitt 03, "Verlaufs-Sparkline") — reine Pfad-Strings statt fertigem
    HTML, damit die Template-Auto-Escaping unverändert greift und das SVG-
    Markup selbst im Template bleibt statt in Python erzeugt zu werden. None
    bei weniger als zwei Punkten (keine Linie zeichenbar) — das Template
    blendet die Sparkline dann komplett aus."""
    if len(values) < 2:
        return None
    lo, hi = min(values), max(values)
    span = hi - lo or 1.0
    step = (width - 2 * pad) / (len(values) - 1)
    points = []
    for i, v in enumerate(values):
        x = pad + i * step
        y = pad + (height - 2 * pad) * (1 - (v - lo) / span)
        points.append((x, y))
    line = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in points)
    # Füllfläche: dieselbe Linie, dann runter zur Grundlinie und zurück zum
    # Anfang — schließt die Fläche unterhalb der Kurve, ohne die Linie selbst
    # noch einmal berechnen zu müssen.
    area = f"{line} L{points[-1][0]:.1f},{height:.1f} L{points[0][0]:.1f},{height:.1f} Z"
    return {"line": line, "area": area}



























@app.get("/")
def app_root(request: Request) -> RedirectResponse:
    """Ingress-Root — was beim Öffnen von Zeitarchiv über die HA-Sidebar
    erscheint. Reine Weiche auf Basis der Einstellung "startseite"
    (Einstellungen → Darstellung), die eigentlichen Seiten leben unter
    ihrer jeweils eigenen URL (siehe STARTSEITE_LABELS-Kommentar oben)."""
    startseite = index.get_setting("startseite", "uebersicht")
    if startseite not in STARTSEITE_LABELS:
        startseite = "uebersicht"
    app_root = _app_root_context(request)["app_root"]
    target = startseite  # die Schlüssel der Einstellung sind zugleich die Pfade der Seiten
    return RedirectResponse(url=f"{app_root}/{target}", status_code=307)


@app.get("/uebersicht", response_class=HTMLResponse)
def entities_view(request: Request) -> HTMLResponse:
    overview = index.get_overview()
    snapshots, type_breakdown = overview_tiles.stats_extras(index, lambda key: tr(TYPE_LABELS[key]))
    context = {
        "entity_count": overview["entity_count"],
        "type_breakdown": type_breakdown,
        "total_rows": format_int(overview['total_rows']),
        # Archiv (live, indexiert) + Rollups/Hot Buffer (vom Wartungsplaner
        # stündlich vorgerechnet, siehe BackgroundService.rollup_hot_size_cached) —
        # bis 0.99.x zeigte diese Kachel nur das Archiv.
        "total_size": format_size(overview["total_size_bytes"] + _background.rollup_hot_size_cached),
        "rows_sparkline": _sparkline_paths([s["total_rows"] for s in snapshots]),
        "size_sparkline": _sparkline_paths([s["total_size_bytes"] for s in snapshots]),
        **_dashboard_tiles_context(index.get_default_dashboard_id()),
    }
    context.update(overview_tiles.page_context(index, TZ, context["total_rows"], context["total_size"]))
    return templates.TemplateResponse(request, "entities.html", context)


@app.get("/entities", response_class=HTMLResponse)
def entities_list_view(request: Request) -> HTMLResponse:
    """Eigene Seite für die Entitäten-Liste (vormals Teil der Übersichtsseite) —
    Suche/Filter/Tabelle unverändert über das bestehende /entities-table-
    Fragment, nur der umgebende Seitenrahmen ist jetzt die settings-layout-
    Familie (Sidebar wie Statistik/Import/Export/Backup)."""
    units = index.list_distinct_units()
    unit_options = [{"value": "__none__" if u is None else u, "label": tr("Ohne Einheit") if u is None else u} for u in units]
    return templates.TemplateResponse(
        request,
        "entities_list.html",
        {
            "unit_options": unit_options,
            "column_options": _entities_column_options(),
            "visible_columns": _entities_visible_columns(),
            "categories": index.list_entity_categories(),
            "area_names": entity_areas.area_names(DATA_DIR),
        },
    )


def _settings_archivierung_context(saved: bool = False) -> dict:
    return {
        "default_resolution": index.get_setting("default_resolution", DEFAULT_RESOLUTION),
        "default_retention": index.get_setting("default_retention", DEFAULT_RETENTION),
        "default_decimals": index.get_setting("default_decimals", DEFAULT_DECIMALS),
        "default_value_filter": index.get_setting("default_value_filter", DEFAULT_VALUE_FILTER),
        "default_value_filter_heartbeat": index.get_setting("default_value_filter_heartbeat", DEFAULT_VALUE_FILTER_HEARTBEAT),
        "default_gap_threshold": index.get_setting("default_gap_threshold", DEFAULT_GAP_THRESHOLD),
        "default_outlier_threshold": index.get_setting("default_outlier_threshold", DEFAULT_OUTLIER_THRESHOLD),
        "default_compact_target": index.get_setting("default_compact_target", DEFAULT_COMPACT_TARGET),
        "resolution_options": list(RESOLUTION_LABELS.items()),
        "retention_options": list(RETENTION_LABELS.items()),
        "decimals_options": list(DECIMALS_LABELS.items()),
        "value_filter_options": list(VALUE_FILTER_LABELS.items()),
        "value_filter_heartbeat_options": list(VALUE_FILTER_HEARTBEAT_LABELS.items()),
        "gap_threshold_options": list(GAP_THRESHOLD_LABELS.items()),
        "outlier_threshold_options": list(OUTLIER_THRESHOLD_LABELS.items()),
        "compact_target_options": list(COMPACT_TARGET_LABELS.items()),
        "saved": saved,
    }


def _count_stale_entities() -> int:
    """Für die Rotation-Sektion: Anzahl Entitäten mit mindestens einer noch
    nicht rotierten Hot-Datei aus einem vergangenen Monat — reines Zählen,
    ohne tatsächlich zu rotieren (das macht erst der Button-Klick).
    find_entities_with_stale_hot_files() statt find_stale_hot_files() je
    Entität in einer Schleife — EIN Verzeichnis-Listing statt N glob()-
    Aufrufen, die sonst bei jedem Laden von /settings erneut das komplette
    hot_dir je Entität durchsuchen (siehe Kommentar dort)."""
    now_ts = datetime.now(TZ).timestamp()
    entity_ids = [entity["entity_id"] for entity in index.list_entities()]
    # Ohne Sperren, gelesen werden nur Dateinamen: Mit denen aller Entitäten wartete die Zählung bis zu 30 s auf eine
    # belegte und hielt die übrigen fest, kein Wert wurde gespeichert (HA-Zeitarchiv, Issue 25).
    return len(hotbuffer.find_entities_with_stale_hot_files(DATA_DIR, set(entity_ids), now_ts, TZ))






























def _settings_darstellung_context(saved: bool = False) -> dict:
    color_scheme = index.get_setting("color_scheme", "zeitarchiv")
    if color_scheme not in COLOR_SCHEME_LABELS:
        color_scheme = "zeitarchiv"
    color_mode = index.get_setting("color_mode", "auto")
    if color_mode not in COLOR_MODE_LABELS:
        color_mode = "auto"
    dashboard_animation = index.get_setting("dashboard_animation", "1")
    if dashboard_animation not in DASHBOARD_ANIMATION_LABELS:
        dashboard_animation = "1"
    startseite = index.get_setting("startseite", "uebersicht")
    if startseite not in STARTSEITE_LABELS:
        startseite = "uebersicht"
    entity_defaults = _get_entity_chart_defaults()
    return {
        "font_scale": _current_font_scale(),
        "font_scale_options": list(FONT_SCALE_LABELS.items()),
        "font_scale_values": FONT_SCALE,
        "legend_size": _current_legend_size(),
        "legend_size_options": list(_LEGEND_SIZE_LABELS.items()),
        "color_scheme": color_scheme,
        "color_scheme_options": list(COLOR_SCHEME_LABELS.items()),
        "color_mode": color_mode,
        "color_mode_options": list(COLOR_MODE_LABELS.items()),
        "dashboard_animation": dashboard_animation,
        "dashboard_animation_options": list(DASHBOARD_ANIMATION_LABELS.items()),
        **page_layout.settings_context(),
        **page_refresh.settings_context(),
        "startseite": startseite,
        "startseite_options": list(STARTSEITE_LABELS.items()),
        # Globale Defaults für das Optionen-Menü der Entität-eigenen Chart-Seite
        # (entity_detail.html) — siehe _get_entity_chart_defaults()/
        # _resolve_entity_chart_options() weiter unten in dieser Datei. Bool-
        # Felder als "1"/"0"-Strings fürs Dropdown-Muster (wie dashboard_animation
        # oben), nicht als Python-bool.
        "entity_continuous": "1" if entity_defaults["continuous"] else "0",
        "entity_raw": "1" if entity_defaults["raw"] else "0",
        "entity_show_points": "1" if entity_defaults["show_points"] else "0",
        "entity_show_values": "1" if entity_defaults["show_values"] else "0",
        "entity_dynamic_y_axis": "1" if entity_defaults["dynamic_y_axis"] else "0",
        "entity_chart_stats": "1" if entity_defaults["chart_stats"] else "0",
        "entity_legend_metrics": entity_defaults["legend_metrics"],
        "entity_legend_metric_options": list(_ENTITY_LEGEND_METRIC_LABELS.items()),
        "entity_legend_style": entity_defaults["legend_style"],
        "entity_legend_style_options": list(_ENTITY_LEGEND_STYLE_LABELS.items()),
        "on_off_options": list(_ON_OFF_LABELS.items()),
        "saved": saved,
    }


def _settings_verbindung_context(saved: bool = False) -> dict:
    last_write_ts = index.get_last_write_ts()
    last_auth_failure_ts = _CONNECTION_STATS["last_auth_failure_ts"]
    integration_info = ha_integration.get_info(index)
    return {
        "api_token": _current_api_token(),
        "token_saved": saved,
        "last_write_at": (
            f"{format_timestamp(last_write_ts, TZ)} {format_time(last_write_ts, TZ)}"
            if last_write_ts is not None
            else None
        ),
        "write_requests_ok": _CONNECTION_STATS["write_requests_ok"],
        "auth_failures": _CONNECTION_STATS["auth_failures"],
        "last_auth_failure_at": (
            f"{format_timestamp(last_auth_failure_ts, TZ)} {format_time(last_auth_failure_ts, TZ)}"
            if last_auth_failure_ts is not None
            else None
        ),
        "server_started_at": f"{format_timestamp(_SERVER_STARTED_AT, TZ)} {format_time(_SERVER_STARTED_AT, TZ)}",
        "integration_version": integration_info["version"] if integration_info else None,
        "integration_last_seen_at": (
            f"{format_timestamp(integration_info['last_seen'], TZ)} {format_time(integration_info['last_seen'], TZ)}"
            if integration_info
            else None
        ),
        "integration_outdated": (
            bool(integration_info) and ha_integration.is_outdated(integration_info["version"])
        ),
        **_integration_update_context(integration_info),
    }


def _integration_update_context(integration_info: dict | None) -> dict:
    latest = ha_integration.latest_known_integration_version(index)
    kind = (
        ha_integration.integration_update_kind(integration_info["version"], latest)
        if integration_info and latest
        else None
    )
    return {
        "integration_latest_version": latest if kind else None,
        "integration_update_kind": kind,
    }


def _settings_background_processes_context() -> dict:
    """Letzter Lauf + Status je Wartungsplaner-Hintergrundaufgabe (Einstellungen → Diagnose,
    Abschnitt "Hintergrundprozesse") — bisher nur in den Server-Logs sichtbar (siehe
    _maintenance_scheduler_loop() in background.py). Rein lesend, löst selbst nichts aus; der
    Wartungsplaner läuft unabhängig alle 30s weiter, unabhängig davon, ob diese Seite gerade
    geöffnet ist. Liefert zusätzlich lock_status (Abschnitt "Sperren"), siehe BackgroundService.lock_status_rows()."""
    now = time.time()

    def row(name: str, hint: str, ts: float | None, *, error: bool = False) -> dict:
        if error:
            pill_class, pill_label = "error", tr("Fehler")
        elif ts is None:
            pill_class, pill_label = "none", "–"
        else:
            pill_class, pill_label = "ok", "OK"
        last_run = tr("vor {dauer}", dauer=format_uptime(now - ts)) if ts is not None else tr("noch nie gelaufen")
        return {"name": name, "hint": hint, "last_run": last_run, "pill_class": pill_class, "pill_label": pill_label}

    version_state = version_check.get_cached_state(index)
    reconcile = _background.storage_reconcile_last or {}
    reconcile_ts = reconcile.get("checked_at") or reconcile.get("started_at")

    rows = [
        row(
            tr("Statistik-Snapshot"), tr("Kennzahlen-Schnappschuss für die Statistik-Seite · stündlich"),
            index.get_latest_stats_snapshot_ts(),
        ),
        row(
            tr("Arbeitsspeicher-Snapshot"), tr("RAM-Verlauf für die Statistik-Seite · stündlich"),
            index.get_latest_memory_snapshot_ts(),
        ),
        row(
            tr("Aufbewahrung-Übersicht"), tr("Vorschau der von der Frist betroffenen Zeilen · bei Bedarf"),
            _background.load_retention_overview().get("generated_at"),
        ),
        row(
            tr("Löschvorschau"), tr("Vorschau für weich gelöschte, noch nicht entfernte Werte · bei Bedarf"),
            _background.load_purge_preview().get("generated_at"),
        ),
        row(
            tr("Duplikat-Erkennung"), tr("Zählt doppelte Zeitstempel je Entität vor · stündlich"),
            (index.get_duplicate_snapshot() or {}).get("checked_at"),
        ),
        row(tr("Zählerrückgang-Erkennung"), tr("Sucht Rückgänge bei Zählern der letzten 30 Tage · stündlich"), (index.get_counter_decrease_snapshot() or {}).get("checked_at")),
        row(tr("Fehlwerte-Regel"), tr("Markiert bei Zählern mit eingeschalteter Regel zurückkehrende Rückgänge · stündlich"), float(index.get_setting("counter_auto_mark_last_run") or 0) or None),
        row(
            tr("Versionsprüfung"), tr("Prüft auf GitHub, ob eine neuere Version verfügbar ist · täglich"),
            version_state.get("checked_at") if version_state else None,
        ),
        row(
            tr("Speicherindex-Abgleich"), tr("Gleicht Zeilenzahl/Größe je Entität mit den Dateien ab · nach Neustart"),
            reconcile_ts, error=bool(reconcile.get("errors")),
        ),
    ]

    # Kein row(): Der Stand ist eine Warteschlange, kein Zeitpunkt — dieselbe
    # Form wie beim Stunden-Rollup-Backfill unten. Ein "letzter Lauf" wäre hier
    # nichtssagend, weil in jedem Takt einer stattfindet, solange etwas offen
    # ist; die Frage ist, wie viel noch aussteht.
    outlier = cleanup_stats.outlier_rate_overview(index)
    outlier_gesamt = outlier["measured"] + outlier["pending"]
    rows.append({
        "name": tr("Ausreißer-Quoten"),
        "hint": tr("Misst je Entität die Markierungsquote über die ganze Historie · 1 Entität/30s"),
        "last_run": (
            tr("{measured} von {outlier_gesamt} gemessen", measured=outlier['measured'], outlier_gesamt=outlier_gesamt) if outlier_gesamt
            else tr("keine Entität mit Ausreißer-Erkennung")
        ),
        "pill_class": "pending" if outlier["pending"] else "ok",
        "pill_label": tr("{pending} ausstehend", pending=outlier['pending']) if outlier["pending"] else "OK",
    })

    if is_energiedashboard_configured(index):
        try:
            pending = json.loads(index.get_setting(SETTING_HOURLY_BACKFILL_PENDING, "[]"))
        except (TypeError, ValueError):
            pending = []
        pending_count = len(pending) if isinstance(pending, list) else 0
        rows.append({
            "name": tr("Energiedashboard · Stunden-Rollup-Backfill"),
            "hint": tr("Baut die feinere Auflösung für neu zugeordnete Zähler-Rollen rückwirkend auf · 1 Entität/30s"),
            "last_run": tr("Warteschlange leer") if not pending_count else "–",
            "pill_class": "pending" if pending_count else "ok",
            "pill_label": tr("{pending_count} ausstehend", pending_count=pending_count) if pending_count else "OK",
        })

        heatmap_snapshots = [
            index.get_heatmap_weekday_snapshot("month"), index.get_heatmap_weekday_snapshot("year"),
        ]
        heatmap_ts_values = [s["checked_at"] for s in heatmap_snapshots if s and s.get("checked_at") is not None]
        rows.append(row(
            tr("Energiedashboard · Tageslastprofil-Cache"),
            tr("Berechnet die Wochentags-Ansicht für Monat/Jahr im Voraus · täglich"),
            min(heatmap_ts_values) if heatmap_ts_values else None,
        ))

    return {"background_processes": rows, "lock_status": _background.lock_status_rows()}


def _debug_tools_context() -> dict:
    """Zustand der beiden Debugging-Werkzeuge (Konzept "Debugging: nächsten
    Schreibvorgang aufzeichnen" / "Entity-Trace") — eigene Funktion statt Teil
    von _settings_logging_context(), damit das per htmx per Polling
    nachgeladene Fragment (settings/logging/debug) nur diesen kleinen
    Ausschnitt neu rendert, nicht die ganze Protokollierung-Sektion."""
    now = time.time()
    with _write_capture_lock:
        api_routes.expire_write_capture(_write_capture, now)
        capture_armed = _write_capture["armed"]
        captured_at = _write_capture["captured_at"]
        capture_expires_at = _write_capture["expires_at"]
        payload = _write_capture["payload"]
    with _entity_trace_lock:
        api_routes.expire_entity_trace(_entity_trace, now)
        trace_entity_id = _entity_trace["entity_id"]
        trace_expires_at = _entity_trace["expires_at"]

    trace_active = bool(trace_entity_id) and (trace_expires_at or 0) > now
    return {
        "capture_armed": capture_armed,
        "capture_captured_at": (
            f"{format_timestamp(captured_at, TZ)} {format_time(captured_at, TZ)}" if captured_at else None
        ),
        "capture_event_count": len(payload["events"]) if payload else None,
        "capture_payload_json": json.dumps(payload, indent=2, ensure_ascii=False) if payload else None,
        "capture_expires_in_minutes": (
            max(1, round((capture_expires_at - now) / 60)) if capture_expires_at else None
        ),
        "trace_entity_id": trace_entity_id if trace_active else None,
        "trace_expires_in_minutes": (
            max(1, round((trace_expires_at - now) / 60)) if trace_active else None
        ),
        "entity_options": [
            {
                "entity_id": row["entity_id"],
                "label": entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"]),
                "ha_name": row["friendly_name"] or row["entity_id"],
                "is_custom": bool(row["custom_name"]),
            }
            for row in index.list_entities()
        ],
    }


def _settings_logging_context(saved: bool = False) -> dict:
    return {
        "log_level": index.get_setting("log_level", DEFAULT_LOG_LEVEL),
        "log_level_options": list(LOG_LEVEL_LABELS.items()),
        "access_log_mode": index.get_setting("access_log_mode", DEFAULT_ACCESS_LOG_MODE),
        "access_log_options": list(ACCESS_LOG_LABELS.items()),
        "logging_saved": saved,
        **_debug_tools_context(),
    }


def _settings_notices_context() -> dict:
    muted = [
        {
            **entry,
            "title": i18n.retranslate(entry["title"]),
            "detail": i18n.retranslate(entry["detail"]),
            "meta": i18n.retranslate(entry["meta"]),
            "muted_at_text": (
                f"{format_timestamp(entry['muted_at'], TZ)} {format_time(entry['muted_at'], TZ)}"
                if entry["muted_at"] else "—"
            ),
            "until_text": (
                f"{format_timestamp(entry['until'], TZ)} {format_time(entry['until'], TZ)}"
                if entry["until"] else None
            ),
        }
        for entry in notices_mod.list_muted_notices(index)
        # Tipps nutzen ihr eigenes Ausblenden (hide_tip_today), nicht das
        # allgemeine Stummschalt-System — ein hier trotzdem noch
        # vorhandener "tips."-Eintrag wäre nur ein Überbleibsel aus der Zeit
        # vor dieser Trennung und soll auch dann nicht mehr auftauchen.
        if not entry["id"].startswith("tips.")
    ]
    return {
        "muted_notices": muted,
        "tips_enabled": "1" if notices_mod.tips_enabled(index) else "0",
        "tips_on_off_options": list(_ON_OFF_LABELS.items()),
        "tips_list": notices_mod.list_tips_with_status(index, TZ), **data_quality.notice_kinds_context(index),
    }


@app.get("/settings", response_class=HTMLResponse)
def settings_view(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "settings.html",
        {
            "app_version": APP_VERSION,
            "timezone": str(TZ),
            "data_dir": str(DATA_DIR),
            "uptime": format_uptime(time.time() - _SERVER_STARTED_AT),
            "latest_version": version_check.latest_known_version(index),
            "update_available": version_check.update_available(index, APP_VERSION),
            **_settings_verbindung_context(),
            **_settings_darstellung_context(),
            **_settings_archivierung_context(),
            **_debug_tools_context(),
            **_settings_notices_context(),
            **_settings_background_processes_context(),
            **demo_data_context(index, BASE_DIR, DEMO_MODE),
        },
    )


@app.post("/notices/{notice_id}/mute")
async def mute_notice_route(request: Request, notice_id: str) -> dict:
    """Stummschaltung nur für als "mutable" markierte Meldungen — main.py
    vertraut dabei nicht dem Client, sondern schlägt Titel/Text/Severity
    server-seitig in den gerade aktiven Meldungen nach (build_notices()),
    bevor irgendwas gespeichert wird. Prüft notice["mutable"] statt die
    Severity erneut gegen MUTABLE_SEVERITIES zu spiegeln: ein Fehler
    (severity "error") lässt sich so nie stumm schalten, selbst bei einem
    manipulierten Request — UND ein Tipp (severity "info", aber explizit
    mutable=False, siehe notices._current_tip_notice) landet nicht versehentlich
    im allgemeinen Stummschalt-System, obwohl seine Severity das erlauben
    würde. Tipps haben ihr eigenes Ausblenden (settings_tips_hide()). Die
    Dauer kommt aus einer festen Preset-Liste (SNOOZE_PRESETS) statt einem
    frei wählbaren Datum — "forever" (None) eingeschlossen, bleibt trotzdem
    sicher, siehe Kommentar dort (Fingerprint statt Ablaufdatum)."""
    form = await request.form()

    def apply():
        # Dieselbe Quelle wie die Anzeige, mit allen Argumenten der Hintergrundarbeit: Ein eigener Aufruf ohne sie kannte
        # z. B. „Backup reagiert nicht“ nicht, und das Stummschalten endete mit 404 (Code-Review B-N1).
        notice = next((n for n in _collect_all_notices(include_muted=True) if n["id"] == notice_id), None)
        if notice is None:
            raise HTTPException(status_code=404, detail=tr("Meldung nicht gefunden oder nicht mehr aktiv"))
        if not notice["mutable"]:
            raise HTTPException(status_code=400, detail=tr("Diese Meldung lässt sich nicht stumm schalten"))
        duration = form.get("duration")
        if duration not in notices_mod.SNOOZE_PRESETS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Dauer"))
        seconds = notices_mod.SNOOZE_PRESETS[duration]
        until = time.time() + seconds if seconds is not None else None
        notices_mod.mute_notice(index, notice_id, notice["title"], notice["detail"], notice["meta"], until=until, fingerprint=notice.get("mute_fingerprint"))
        remaining = _collect_all_notices()
        return {"success": True, "remaining_count": len(remaining)}

    return await run_in_threadpool(apply)


@app.post("/notices/{notice_id}/unmute")
def unmute_notice_route(notice_id: str) -> dict:
    notices_mod.unmute_notice(index, notice_id)
    return {"success": True}


@app.get("/notices/panel", response_class=HTMLResponse)
def notices_panel(request: Request) -> HTMLResponse:
    """Frischer Inhalt für #notice-panel-body (Glocken-Menü) — von
    refreshNoticePanel() nach dem Zurückholen einer stummgeschalteten Meldung
    auf der Einstellungen-Seite abgerufen (_topnav.html), damit das Panel
    nicht bis zum nächsten vollständigen Seitenaufruf veraltet bleibt.
    Der Kontext kommt allein aus dem globalen context_processor
    ``_notices_context``: Jede TemplateResponse ruft ihn auf, auch die für ein
    Partial. Ihn hier zusätzlich selbst aufzurufen baute die Hinweisliste
    (Einstellungsabfragen, Auswertung aller Entitäten) zweimal je Aufruf."""
    return templates.TemplateResponse(request, "_notice_panel_body.html", {})


@app.get("/notices/activity", response_class=HTMLResponse)
def notices_activity() -> HTMLResponse:
    """Frischer Inhalt für #notice-activity (Glocken-Menü), Gegenstück zu
    notices_panel() — warum nur die LAUFENDEN Vorgänge und nichts über
    fertige, steht bei activity_snapshot() in progress.py.

    Das Fragment braucht nur ``activity``. Es wird deshalb ohne TemplateResponse gerendert: Die würde alle
    Kontextprozessoren durchlaufen (Hinweisliste samt Einstellungsabfragen, Navigation, Sprachkatalog) und diese Arbeit
    bei jedem Takt des Browsers (alle 8 s je offenem Tab) für eine Antwort von meist einem Byte erledigen. Sprache und
    Zahlenformat stehen schon in den ContextVars der App-Abhängigkeit (i18n.dependencies), ``_`` und ``format_int``
    sind Umgebungs-Globals bzw. -Filter."""
    return HTMLResponse(templates.get_template("_activity_block.html").render(activity=activity_snapshot()))


@app.get("/settings/muted-notices", response_class=HTMLResponse)
def settings_muted_notices(request: Request) -> HTMLResponse:
    """Frischer Inhalt für #muted-notices-body (Einstellungen · Meldungen) —
    von refreshMutedNotices() nach dem Stummschalten einer Meldung im
    Glocken-Menü abgerufen (_topnav.html), Gegenstück zu notices_panel()."""
    return templates.TemplateResponse(request, "_muted_notices_body.html", _settings_notices_context())


async def _read_form(request: Request) -> FormData:
    """Liest das Formular auf dem Loop. Die Route selbst ist ein normales ``def`` und läuft im Threadpool: Index,
    Kontextprozessoren der Vorlagen und Sperren blockieren dort nicht den Event-Loop (Code-Review B-M9)."""
    return await request.form()


async def _read_large_form(request: Request) -> FormData:
    """Wie ``_read_form``, mit dem hohen Feldlimit für Zeilenauswahlen (ein Feld je angekreuzter Zeile)."""
    return await request.form(max_fields=MAX_FORM_FIELDS)


@app.post("/settings/tips-enabled", response_class=HTMLResponse)
def settings_tips_enabled(request: Request, form: FormData = Depends(_read_form)) -> HTMLResponse:
    """Globaler Schalter für den rotierenden Tipp im Meldungs-Center (siehe
    notices.tips_enabled/_current_tip_notice) — ausgeschaltet erscheint gar
    kein Tipp mehr, unabhängig vom Rotationsstand oder einem einzeln
    ausgeblendeten Tipp."""
    enabled = form.get("tips_enabled")
    if enabled not in _ON_OFF_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Wert"))
    notices_mod.set_tips_enabled(index, enabled == "1")
    return templates.TemplateResponse(request, "_settings_tips_form.html", _settings_notices_context())


@app.post("/settings/tips/hide", response_class=HTMLResponse)
def settings_tips_hide(request: Request, form: FormData = Depends(_read_form)) -> HTMLResponse:
    """Blendet den HEUTE fälligen Tipp für den Rest des Tages aus (siehe
    notices.hide_tip_today) — vertraut dem übergebenen slug nicht blind,
    sondern lehnt ab, falls er nicht (mehr) dem tatsächlich heute fälligen
    Tipp entspricht (z. B. ein Klick aus einem seit Mitternacht offenen,
    veralteten Dialog)."""
    slug = form.get("slug")
    today_tip, ordinal = notices_mod.resolve_today_tip(TZ)
    if slug != today_tip["slug"]:
        raise HTTPException(status_code=400, detail=tr("Nur der heute fällige Tipp lässt sich ausblenden"))
    notices_mod.hide_tip_today(index, slug, ordinal)
    return templates.TemplateResponse(request, "_tips_list_body.html", _settings_notices_context())


@app.post("/settings/tips/unhide", response_class=HTMLResponse)
def settings_tips_unhide(request: Request) -> HTMLResponse:
    notices_mod.unhide_tip_today(index)
    return templates.TemplateResponse(request, "_tips_list_body.html", _settings_notices_context())


@app.get("/settings/ram", response_class=HTMLResponse)
def settings_ram(request: Request) -> HTMLResponse:
    # Per htmx nachgeladen statt Teil von settings_view() (Supervisor-Aufruf soll Seitenaufbau nicht blockieren).
    return templates.TemplateResponse(request, "_settings_ram.html", {"ram_text": supervisor_stats.describe_memory_usage()})


@app.get("/backup", response_class=HTMLResponse)
def backup_view(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "backup.html", _backup_context(with_warnings=True))


@app.get("/logs", response_class=HTMLResponse)
def logs_view(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "logs.html",
        {
            "log_filter_options": [("all", tr("Alle")), *LOG_LEVEL_LABELS.items()],
            "log_area_options": [("all", tr("Alle")), *LOG_AREA_LABELS.items()],
            **_settings_logging_context(),
        },
    )


@app.get("/api/logs")
async def api_logs(
    level: str = "all",
    search: str = "",
    source: str = "local",
    area: str = "all",
    limit: int = Query(default=500, ge=50, le=2_000),
) -> dict:
    level, search, limit, source, area = validate_log_request(level, search, limit, source, area)
    result = await run_in_threadpool(
        lambda: load_log_lines(level=level, search=search, limit=limit, source=source, area=area)
    )
    return {
        **result,
        "count": len(result["lines"]),
        "generated_at": time.time(),
    }


@app.get("/logs/download", response_class=PlainTextResponse)
async def logs_download(
    level: str = "all", search: str = "", source: str = "local", area: str = "all"
) -> PlainTextResponse:
    level, search, _, source, area = validate_log_request(level, search, 5_000, source, area)
    result = await run_in_threadpool(
        lambda: load_log_lines(level=level, search=search, limit=5_000, source=source, area=area)
    )
    content = "\n".join(result["lines"])
    if content:
        content += "\n"
    return PlainTextResponse(
        content,
        headers={
            "Content-Disposition": (
                "attachment; filename=\"zeitarchiv-protokoll-"
                f"{datetime.now(TZ).strftime('%Y%m%d-%H%M%S')}.log\""
            )
        },
    )


@app.post("/settings/token/generate", response_class=HTMLResponse)
def settings_token_generate(request: Request) -> HTMLResponse:
    """Erzeugt einen neuen, zufälligen Token und ersetzt einen evtl. vorhandenen
    — GUI ist jetzt die alleinige Quelle der Wahrheit dafür (siehe
    _current_api_token()), die HA-Add-on-Konfiguration wird dadurch nicht
    mehr angefasst/gebraucht. token_urlsafe(32) statt z. B. uuid4: liefert
    ein für Bearer-Header unproblematisches, ausreichend langes Zufallstoken
    ohne Sonderzeichen."""
    index.set_setting("api_token", generate_api_token())
    return templates.TemplateResponse(
        request, "_settings_verbindung_form.html", _settings_verbindung_context(saved=True)
    )

@app.post("/settings/darstellung", response_class=HTMLResponse)
async def settings_darstellung(request: Request) -> HTMLResponse:
    """Globale Schriftgröße (Einstellungen, Bereich "Darstellung") — wirkt über
    den _font_scale_context-Kontextprozessor auf jede Seite, siehe FONT_SCALE oben."""
    form = await request.form()

    def apply():
        font_scale = form.get("font_scale")
        color_scheme = form.get("color_scheme")
        color_mode = form.get("color_mode")
        if font_scale is not None and font_scale not in FONT_SCALE_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Schriftgröße"))
        if font_scale is not None:
            index.set_setting("font_scale", str(font_scale))
        legend_size = form.get("legend_size")
        if legend_size is not None and legend_size not in _GLOBAL_LEGEND_SIZES:
            raise HTTPException(status_code=400, detail=tr("Ungültige Legendengröße"))
        if legend_size is not None:
            index.set_setting("legend_size", str(legend_size))
        if color_scheme is not None and color_scheme not in COLOR_SCHEME_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiges Farbschema"))
        if color_scheme is not None:
            index.set_setting("color_scheme", str(color_scheme))
        if color_mode is not None and color_mode not in COLOR_MODE_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Darstellungsmodus"))
        if color_mode is not None:
            index.set_setting("color_mode", str(color_mode))
        dashboard_animation = form.get("dashboard_animation")
        if dashboard_animation is not None and dashboard_animation not in DASHBOARD_ANIMATION_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Dashboard-Animation"))
        if dashboard_animation is not None:
            index.set_setting("dashboard_animation", str(dashboard_animation))
        startseite = form.get("startseite")
        if startseite is not None and startseite not in STARTSEITE_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Startseite"))
        if startseite is not None:
            index.set_setting("startseite", str(startseite))
        try:
            page_layout.apply_form(index, form)
            page_refresh.apply_form(index, form)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # Globale Defaults für das Optionen-Menü der Entität-eigenen Chart-Seite
        # (entity_detail.html) — jedes Feld postet wie oben einzeln für sich,
        # _update_entity_chart_default() liest/schreibt das gemeinsame
        # "entity_chart_defaults"-Setting darum jedes Mal frisch statt es über
        # mehrere Requests hinweg im Speicher zu halten.
        bool_fields = {
            "entity_continuous": "continuous", "entity_raw": "raw",
            "entity_show_points": "show_points", "entity_show_values": "show_values",
            "entity_dynamic_y_axis": "dynamic_y_axis", "entity_chart_stats": "chart_stats",
        }
        for form_key, option_key in bool_fields.items():
            value = form.get(form_key)
            if value is None:
                continue
            if value not in _ON_OFF_LABELS:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Wert"))
            _update_entity_chart_default(option_key, value == "1")
        entity_legend_style = form.get("entity_legend_style")
        if entity_legend_style is not None and entity_legend_style not in _CHART_LEGEND_STYLES:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Legenden-Stil"))
        if entity_legend_style is not None:
            _update_entity_chart_default("legend_style", entity_legend_style)
        if "entity_legend_metrics" in form:
            entity_legend_metrics = form.getlist("entity_legend_metrics")
            if not set(entity_legend_metrics) <= _CHART_LEGEND_METRICS:
                raise HTTPException(status_code=400, detail=tr("Ungültige Legenden-Kennzahl"))
            _update_entity_chart_default("legend_metrics", entity_legend_metrics)

        return templates.TemplateResponse(
            request, "_settings_darstellung_form.html", _settings_darstellung_context(saved=True)
        )

    return await run_in_threadpool(apply)


@app.post("/settings/logging", response_class=HTMLResponse)
async def settings_logging(request: Request) -> HTMLResponse:
    """Speichert und aktiviert Protokollstufen ohne App-Neustart."""
    form = await request.form()

    def apply():
        level = str(form.get("log_level", DEFAULT_LOG_LEVEL))
        access_mode = str(form.get("access_log_mode", DEFAULT_ACCESS_LOG_MODE))
        if level not in LOG_LEVEL_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiges Loglevel"))
        if access_mode not in ACCESS_LOG_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiges HTTP-Protokoll"))
        index.set_setting("log_level", level)
        index.set_setting("access_log_mode", access_mode)
        configure_logging(level, access_mode)
        logger.info(
            "Protokollierung geändert · event=logging_configuration_changed "
            "level=%s http_access=%s",
            level,
            access_mode,
        )
        return templates.TemplateResponse(
            request, "_settings_logging_form.html", _settings_logging_context(saved=True)
        )

    return await run_in_threadpool(apply)


@app.get("/settings/logging/debug", response_class=HTMLResponse)
def settings_logging_debug(request: Request) -> HTMLResponse:
    """Nur der Debug-Werkzeuge-Ausschnitt — per htmx-Polling nachgeladen,
    solange eine Aufzeichnung scharf ist oder ein Trace läuft (siehe
    _debug_tools_context())."""
    return templates.TemplateResponse(request, "_settings_debug_tools.html", _debug_tools_context())


@app.post("/settings/logging/capture-write/arm", response_class=HTMLResponse)
def settings_capture_write_arm(request: Request) -> HTMLResponse:
    """Zeichnet GENAU den nächsten eingehenden /api/write-Request auf (Rohdaten
    inkl. Werten/Entity-IDs, aber ohne Authorization-Header) — kein Dauer-
    Logging, siehe Kommentar bei _write_capture oben."""
    now = time.time()
    with _write_capture_lock:
        _write_capture["armed"] = True
        _write_capture["captured_at"] = None
        _write_capture["expires_at"] = now + api_routes.WRITE_CAPTURE_TTL_SECONDS
        _write_capture["payload"] = None
    api_routes.schedule_write_capture_expiry(_api_state)
    return templates.TemplateResponse(request, "_settings_debug_tools.html", _debug_tools_context())


@app.post("/settings/logging/capture-write/clear", response_class=HTMLResponse)
def settings_capture_write_clear(request: Request) -> HTMLResponse:
    with _write_capture_lock:
        _write_capture["armed"] = False
        _write_capture["captured_at"] = None
        _write_capture["expires_at"] = None
        _write_capture["payload"] = None
    return templates.TemplateResponse(request, "_settings_debug_tools.html", _debug_tools_context())


@app.get("/settings/logging/capture-write/download")
def settings_capture_write_download() -> Response:
    with _write_capture_lock:
        api_routes.expire_write_capture(_write_capture)
        payload = _write_capture["payload"]
        captured_at = _write_capture["captured_at"]
    if payload is None:
        raise HTTPException(status_code=404, detail=tr("Keine Aufzeichnung vorhanden"))
    filename = f"zeitarchiv-write-capture-{datetime.fromtimestamp(captured_at, TZ).strftime('%Y%m%d-%H%M%S')}.json"
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/settings/logging/trace/start", response_class=HTMLResponse)
def settings_trace_start(request: Request, form: FormData = Depends(_read_form)) -> HTMLResponse:
    """Startet ein zeitlich begrenztes Trace einer einzelnen Entität (Konzept
    "Debugging: Entity-Trace") — protokolliert deren Rohwerte über
    zeitarchiv.trace, unabhängig vom allgemeinen Loglevel, für
    _ENTITY_TRACE_DURATION_SECONDS, dann automatisch wieder aus."""
    entity_id = str(form.get("entity_id", "")).strip()
    if not entity_id:
        raise HTTPException(status_code=400, detail=tr("Entity-ID fehlt"))
    try:
        validate_entity_id(entity_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    with _entity_trace_lock:
        _entity_trace["entity_id"] = entity_id
        _entity_trace["started_at"] = time.time()
        _entity_trace["expires_at"] = time.time() + _ENTITY_TRACE_DURATION_SECONDS
    trace_logger.debug(
        "Trace gestartet · event=entity_trace_started entity_id=%s duration_minutes=%d",
        entity_id,
        _ENTITY_TRACE_DURATION_SECONDS // 60,
    )
    return templates.TemplateResponse(request, "_settings_debug_tools.html", _debug_tools_context())


@app.post("/settings/logging/trace/stop", response_class=HTMLResponse)
def settings_trace_stop(request: Request) -> HTMLResponse:
    with _entity_trace_lock:
        entity_id = _entity_trace["entity_id"]
        _entity_trace["entity_id"] = None
        _entity_trace["started_at"] = None
        _entity_trace["expires_at"] = None
    if entity_id:
        trace_logger.debug("Trace beendet · event=entity_trace_stopped entity_id=%s", entity_id)
    return templates.TemplateResponse(request, "_settings_debug_tools.html", _debug_tools_context())








# Anmeldung der beiden älteren Zustände bei der Kopfleisten-Registratur. Die
# Adapter selbst stehen in notices.py, wo auch der Rest der Glocken-Anzeige
# lebt — main.py hat ein Zeilenbudget (test_route_modules.py), und
# Anzeigelogik ist genau das, was hier nicht mehr dazukommen soll.
register_source("retention", N_("Aufbewahrung"), lambda: notices_mod.retention_activity(_background.retention_progress))
register_source("backup", N_("Backup"), lambda: notices_mod.backup_activity(_background.backup_progress))




















@asynccontextmanager
async def _lifespan(_: FastAPI):
    overview_tiles.ensure_defaults(index)
    _background.start()
    yield
    _background.stop()
    ai_usage.USAGE.flush()


# Nachträglich statt über FastAPI(lifespan=...) gesetzt: _start_/_stop_
# _maintenance_scheduler() referenzieren Module-Zustand (Scheduler-Threads,
# _energiedashboard_service, index), der erst nach der App-Instanziierung
# (Zeile ~326) definiert wird — app.router.lifespan_context wird laut
# Starlette erst beim tatsächlichen Start gelesen, nicht bei Zuweisung.
app.router.lifespan_context = _lifespan


_BACKUP_SORT_COLUMNS = [("created_at", N_("Erstellt")), ("size_bytes", N_("Größe"))]


def _backup_list_context(sort: str = "created_at", direction: str = "desc", page: int = 1, page_size: int = 10) -> dict:
    """Sortierte/paginierte Backup-Liste (Konzept-Erweiterung: sortierbare
    Spalten + Paging, analog zur Entitäten-Übersicht/_entities_table_response)
    — eigene Funktion statt Teil von _backup_context(), damit das per htmx
    nachladbare Tabellen-Fragment (_backup_table.html, Route /backup/list)
    dieselbe Sortier-/Paging-Logik nutzt, ohne den kompletten Backup-Status-
    Kontext (Fortschritt, Jobs, Rollbacks, Warnungen) mit aufzubauen."""
    if sort not in dict(_BACKUP_SORT_COLUMNS):
        sort = "created_at"
    if direction not in ("asc", "desc"):
        direction = "desc"
    raw = backup.list_backups(BACKUPS_DIR)
    raw.sort(key=lambda b: b[sort], reverse=(direction == "desc"))
    page_raw, pagination = _paginate(raw, page, page_size)
    external_states = index.list_backup_external_states()
    external_enabled = backup_external.load_config(index).enabled
    backups = []
    for b in page_raw:
        job = external_states.get(b["filename"])
        status = job["external_status"] if job is not None else None
        backups.append({
            "filename": b["filename"],
            "size": format_size(b["size_bytes"]),
            "created_at": f"{format_timestamp(b['created_at'], TZ)} {format_time(b['created_at'], TZ)}",
            "external_status": status or "none",
            "external_error": (job["external_error"] if job is not None else None) or "",
            "external_can_retry": external_enabled and job is not None and status in (None, "failed"),
        })
    show_external = external_enabled or any(
        row["external_status"] for row in external_states.values()
    )

    def _next_dir(column: str) -> str:
        return "asc" if sort == column and direction == "desc" else "desc"

    columns = [
        {
            "key": key,
            "label": label,
            "next_dir": _next_dir(key),
            "active": sort == key,
            "arrow": ("↓" if direction == "asc" else "↑") if sort == key else "",  # App-Regel: aufsteigend ↓ (app.css)
        }
        for key, label in _BACKUP_SORT_COLUMNS
    ]
    return {
        "backups": backups,
        "backup_show_external": show_external,
        "backup_columns": columns,
        "backup_sort": sort,
        "backup_dir": direction,
        "backup_pagination": pagination,
        "backup_total": pagination["total"],
    }


def _backup_context(
    *, message: str | None = None, offer_restart: bool = False,
    sort: str = "created_at", direction: str = "desc", page: int = 1, page_size: int = 10, with_warnings: bool = False,
) -> dict:
    with _background.backup_progress.lock:
        running = _background.backup_progress.running
        done = _background.backup_progress.done
        total = _background.backup_progress.total
    percent = int(done / total * 100) if total else 0

    next_raw = index.get_setting("backup_schedule_next_run", "")
    try:
        next_ts = float(next_raw) if next_raw else None
    except ValueError:
        next_ts = None
    if next_ts is None and index.get_setting("backup_schedule", "off") != "off":
        next_ts = _background.set_next_backup_run(datetime.now(TZ))

    def display_ts(raw: str | None) -> str:
        try:
            ts = float(raw) if raw else None
        except ValueError:
            ts = None
        return f"{format_timestamp(ts, TZ)} {format_time(ts, TZ)}" if ts else "—"

    schedule_value = index.get_setting("backup_schedule", "off")
    last_success_raw = index.get_setting("backup_last_success", "")

    global _restore_startup_result
    if message is None and _restore_startup_result:
        if _restore_startup_result.get("success"):
            message = tr(
                "{source} wurde wiederhergestellt. Der vorherige Stand liegt in {rollback}.",
                source=_restore_startup_result["source"], rollback=_restore_startup_result["rollback"],
            )
        else:
            message = tr("Wiederherstellung fehlgeschlagen: {get}", get=_restore_startup_result.get('error', 'Unbekannter Fehler'))
        # Einmalige Meldung nach einem Neustart — ohne dieses Löschen würde sie bei
        # JEDER folgenden Aktion ohne eigene message (Backup löschen, Backup starten,
        # Fortschritts-Polling) erneut auftauchen, weil _restore_startup_result für
        # die gesamte Prozesslaufzeit gesetzt bleibt.
        _restore_startup_result = None
    return {
        "running": running,
        "done": done,
        "total": total,
        "percent": percent,
        "backup_message": message,
        "backup_offer_restart": offer_restart,
        # Warnungen nur für das Zeitplan-Formular (backup_page.warnings); hier keine, s. dort.
        "backup_warnings": backup_page.warnings(index, DATA_DIR) if with_warnings else [],
        **_backup_list_context(sort, direction, page, page_size),
        "backup_jobs": backup_page.history(index, DATA_DIR, TZ),
        "backup_rollbacks": backup_page.rollbacks(DATA_DIR, TZ),
        "backup_schedule": schedule_value,
        "backup_schedule_options": list(BACKUP_SCHEDULE_LABELS.items()),
        "backup_schedule_time": index.get_setting("backup_schedule_time", BACKUP_DEFAULT_TIME),
        "backup_schedule_weekday": int(index.get_setting("backup_schedule_weekday", str(BACKUP_DEFAULT_WEEKDAY))),
        "backup_weekday_options": BACKUP_WEEKDAY_OPTIONS,
        "backup_timezone": str(TZ),
        "backup_next_run": display_ts(str(next_ts) if next_ts is not None else None),
        "backup_last_success": display_ts(last_success_raw),
        "backup_last_failure": display_ts(index.get_setting("backup_last_failure", "")),
        "backup_external_enabled": backup_external.load_config(index).enabled,
        "backup_keep_count": index.get_setting("backup_keep_count", "unlimited"),
        "backup_keep_count_options": list(BACKUP_KEEP_COUNT_LABELS.items()),
        "backup_keep_days": index.get_setting("backup_keep_days", "unlimited"),
        "backup_keep_days_options": list(RETENTION_LABELS.items()),
    }


@app.post("/backup/start", response_class=HTMLResponse)
def backup_start(request: Request) -> HTMLResponse:
    """Startet das Erstellen eines Backup-ZIPs im Hintergrund (Konzept
    "Backups" — zusätzlich zu, nicht statt der automatischen Supervisor-
    Snapshots von /data). Ein neuer Lauf ersetzt ein vorheriges Backup erst,
    wenn er selbst fertig ist (create_backup schreibt atomar über eine
    .part-Datei) — ein fehlgeschlagener/abgebrochener Lauf lässt das alte
    Backup deshalb unangetastet nutzbar."""
    _background.run_backup()
    return _backup_status_response(request)


@app.get("/backup/progress", response_class=HTMLResponse)
def backup_progress(request: Request) -> HTMLResponse:
    return _backup_status_response(request)


def _backup_status_response(request: Request) -> HTMLResponse:
    """Nur der #backup-status-Ausschnitt (Fortschrittsbalken oder Button+
    Download-Link), nie das ganze _settings_backup_form.html — sonst würde
    der statische Hinweistext beim htmx-Swap (hx-target="#backup-status")
    verdoppelt, weil er außerhalb dieses Ausschnitts liegt und stehen bleibt."""
    stand = _background.backup_progress.snapshot()  # Poll alle 500 ms: nur Zahlen, kein Verzeichnis-Scan (B-M6)
    template, ctx = ("_settings_backup_progress.html", stand) if stand["running"] else ("_settings_backup_ready.html", _backup_context())
    return templates.TemplateResponse(request, template, ctx)


@app.post("/backup/schedule", response_class=HTMLResponse)
async def backup_schedule_save(request: Request) -> HTMLResponse:
    """Speichert Kalenderzeitplan und berechnet dessen nächsten Termin neu."""
    form = await request.form()

    def apply():
        schedule = form.get("backup_schedule")
        keep_count = form.get("backup_keep_count")
        keep_days = form.get("backup_keep_days")
        schedule_time = str(form.get("backup_schedule_time", BACKUP_DEFAULT_TIME))
        weekday_raw = str(form.get("backup_schedule_weekday", BACKUP_DEFAULT_WEEKDAY))
        if schedule is not None and schedule not in BACKUP_SCHEDULE_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitplan"))
        if keep_count is not None and keep_count not in BACKUP_KEEP_COUNT_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Anzahl"))
        if keep_days is not None and keep_days not in RETENTION_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Aufbewahrung"))
        try:
            parse_schedule_time(schedule_time)
            weekday = int(weekday_raw)
            if weekday not in range(7):
                raise ValueError
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Sicherungszeitpunkt")) from exc
        if schedule is not None:
            index.set_setting("backup_schedule", str(schedule))
        if keep_count is not None:
            index.set_setting("backup_keep_count", str(keep_count))
        if keep_days is not None:
            index.set_setting("backup_keep_days", str(keep_days))
        index.set_setting("backup_schedule_time", schedule_time)
        index.set_setting("backup_schedule_weekday", str(weekday))
        _background.set_next_backup_run(datetime.now(TZ))
        return templates.TemplateResponse(
            request, "_settings_backup_schedule_form.html", _backup_context(with_warnings=True)
        )

    return await run_in_threadpool(apply)


@app.post("/backup/verify/{filename}", response_class=HTMLResponse)
def backup_verify(
    request: Request, filename: str, sort: str = "created_at", dir: str = "desc", page: int = 1, page_size: int = 10,
) -> HTMLResponse:
    """Prüft ein Backup. Sortierung und Seite der Liste kommen mit, damit sie nach dem Neuladen bleiben."""
    view = {"sort": sort, "direction": dir, "page": page, "page_size": page_size}
    path = backup.resolve_backup_path(BACKUPS_DIR, filename)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail=tr("Backup nicht gefunden"))
    try:
        manifest = backup.validate_backup(path)
    except ValueError as exc:
        return templates.TemplateResponse(
            request,
            "_settings_backup_ready.html",
            _backup_context(message=tr("Prüfung fehlgeschlagen: {exc}", exc=exc), **view),
        )
    version = manifest.get("format_version", 0)
    return templates.TemplateResponse(
        request,
        "_settings_backup_ready.html",
        _backup_context(message=tr("Backup erfolgreich geprüft (Formatversion {version}).", version=version), **view),
    )


@app.post("/backup/import", response_class=HTMLResponse)
async def backup_import(request: Request, file: UploadFile = File(...)) -> HTMLResponse:
    """Importiert ein portables Backup erst nach vollständiger Validierung.

    Der Upload wird unter einem nicht sichtbaren temporären Namen geschrieben.
    Erst nach ZIP-, Prüfsummen- und SQLite-Prüfung erscheint er atomar in der
    Backup-Liste; ein ungültiger oder abgebrochener Upload hinterlässt nichts.
    """
    def reply(message: str) -> HTMLResponse:
        # Kontext und Rendern im Threadpool: Die Kontextprozessoren der Vorlage lesen den Index (Code-Review B-M9).
        return templates.TemplateResponse(request, "_settings_backup_ready.html", _backup_context(message=message))

    if not file.filename or not file.filename.lower().endswith(".zip"):
        return await run_in_threadpool(reply, tr("Import fehlgeschlagen: Bitte eine ZIP-Datei auswählen."))
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    staging = BACKUPS_DIR / f".backup-upload-{secrets.token_hex(12)}.zip"
    try:
        await run_in_threadpool(copy_upload_limited, file.file, staging, MAX_ZIP_UPLOAD_BYTES)
        manifest = await run_in_threadpool(backup.validate_backup, staging)

        def install_locked() -> Path:
            # Gehört zwingend in den Threadpool, obwohl die Arbeit selbst nur
            # ein replace() ist: exclusive() wartet unbegrenzt, bis keine
            # Entitätsoperation und keine andere Wartung mehr läuft. Im
            # Event-Loop ausgeführt hielte allein dieses Warten den gesamten
            # Server an — auch /api/health —, solange z. B. ein Import oder
            # ein Retention-Lauf den exklusiven Zugriff hält.
            with storage_coordinator.exclusive(timeout=UI_EXCLUSIVE_TIMEOUT_SECONDS):  # B-N10: 503 statt Stau
                return backup.install_validated_backup(staging, BACKUPS_DIR, datetime.now(TZ))

        destination = await run_in_threadpool(install_locked)
    except UploadLimitExceeded as exc:
        logger.warning("Backup-Import abgelehnt · %s", exc)
        return await run_in_threadpool(reply, tr("Import fehlgeschlagen: {exc}", exc=exc))
    except (OSError, ValueError) as exc:
        logger.warning("Backup-Import fehlgeschlagen · %s", exc)
        return await run_in_threadpool(reply, tr("Import fehlgeschlagen: {exc}", exc=exc))
    finally:
        staging.unlink(missing_ok=True)
        await file.close()
    version = manifest.get("format_version", 0)
    logger.info(
        "Backup importiert · Datei=%s · Formatversion=%s · Größe=%s",
        destination.name,
        version,
        format_size(destination.stat().st_size),
    )
    return await run_in_threadpool(
        reply,
        tr("Backup importiert und erfolgreich geprüft (Formatversion {version}, {name}).", version=version, name=destination.name),
    )


@app.post("/backup/restore/{filename}", response_class=HTMLResponse)
def backup_restore_prepare(request: Request, filename: str) -> HTMLResponse:
    """Validiert ein Backup und merkt den atomaren Restore für den Neustart vor."""
    try:
        backup.prepare_restore(DATA_DIR, BACKUPS_DIR, filename)
    except ValueError as exc:
        return templates.TemplateResponse(
            request,
            "_settings_backup_ready.html",
            _backup_context(message=tr("Wiederherstellung nicht vorbereitet: {exc}", exc=exc)),
        )
    return templates.TemplateResponse(
        request,
        "_settings_backup_ready.html",
        _backup_context(
            message=tr("Wiederherstellung vorbereitet. Das Backup wird beim nächsten Start eingespielt, der aktuelle Stand bleibt als Rollback erhalten."),
            offer_restart=True,
        ),
    )


@app.post("/backup/rollback/restore/{name}", response_class=HTMLResponse)
def backup_rollback_restore(request: Request, name: str) -> HTMLResponse:
    """Merkt einen Rollback-Stand für den Neustart vor — dasselbe Vormerk-
    Prinzip wie backup_restore_prepare(), nur mit einem Rollback-Verzeichnis
    statt einem Backup-ZIP als Quelle (Konzept "Restore-Rollbacks",
    22.09.2026: bislang ließ sich ein Rollback nur löschen, nie einspielen)."""
    try:
        backup.prepare_restore_from_rollback(DATA_DIR, name)
    except ValueError as exc:
        return templates.TemplateResponse(
            request,
            "_settings_backup_ready.html",
            _backup_context(message=tr("Wiederherstellung nicht vorbereitet: {exc}", exc=exc)),
        )
    return templates.TemplateResponse(
        request,
        "_settings_backup_ready.html",
        _backup_context(
            message=tr("Wiederherstellung vorbereitet. Der gewählte Rollback-Stand wird beim nächsten Start eingespielt, der aktuelle Stand bleibt zusätzlich als neuer Rollback erhalten."),
            offer_restart=True,
        ),
    )


@app.post("/backup/rollback/delete/{name}", response_class=HTMLResponse)
def backup_rollback_delete(request: Request, name: str) -> HTMLResponse:
    with storage_coordinator.exclusive(timeout=UI_EXCLUSIVE_TIMEOUT_SECONDS):
        deleted = backup.delete_restore_rollback(DATA_DIR, name)
    if not deleted:
        raise HTTPException(status_code=404, detail=tr("Rollback nicht gefunden"))
    return templates.TemplateResponse(
        request,
        "_settings_backup_ready.html",
        _backup_context(message=tr("Rollback-Daten wurden gelöscht.")),
    )


@app.post("/system/restart", response_class=HTMLResponse)
def system_restart(request: Request) -> HTMLResponse:
    """Ziel des "Jetzt neu starten"-Dialogs nach einem vorgemerkten Restore
    (siehe backup_restore_prepare()/backup_rollback_restore()) — ruft die
    Supervisor-Selbst-Neustart-API auf (supervisor_stats.restart_addon(),
    dasselbe Zugriffsmuster wie die RAM-Anzeige). Außerhalb eines
    HA-Supervisors (z. B. lokale Entwicklung) kommt eine klare Fehlermeldung
    zurück statt eines stillen Fehlschlags."""
    try:
        supervisor_stats.restart_addon()
        message = tr("Neustart angefordert — die Seite lädt in Kürze neu.")
    except RuntimeError as exc:
        message = tr("Automatischer Neustart nicht möglich: {exc}. Bitte das Add-on manuell neu starten.", exc=exc)
    return templates.TemplateResponse(
        request, "_settings_backup_ready.html", _backup_context(message=message),
    )


@app.get("/backup/download/{filename}")
def backup_download(filename: str) -> StreamingResponse:
    path = backup.resolve_backup_path(BACKUPS_DIR, filename)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail=tr("Backup nicht gefunden"))

    def generate():
        with path.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                yield chunk

    return StreamingResponse(
        generate(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/backup/delete/{filename}", response_class=HTMLResponse)
def backup_delete(request: Request, filename: str) -> HTMLResponse:
    """Löscht ein einzelnes manuelles Backup nach UI-Bestätigung."""
    with storage_coordinator.exclusive(timeout=UI_EXCLUSIVE_TIMEOUT_SECONDS):
        deleted = backup.delete_backup(BACKUPS_DIR, filename)
    if not deleted:
        raise HTTPException(status_code=404, detail=tr("Backup nicht gefunden"))
    return _backup_status_response(request)


@app.post("/backup/delete-all", response_class=HTMLResponse)
def backup_delete_all(request: Request) -> HTMLResponse:
    """Löscht alle vorhandenen Backup-ZIPs nach UI-Bestätigung (nicht den
    Ausführungsverlauf oder Restore-Rollbacks, die bleiben eigenständig über
    ihre jeweiligen Löschaktionen steuerbar)."""
    # Noch nicht auf das externe Ziel übertragene Backups bleiben liegen: Ist das Ziel ausgefallen, gäbe es sie
    # sonst nirgends mehr (dieselbe Regel wie beim automatischen Aufräumen).
    protected = _background._unsent_backup_names() if backup_external.load_config(index).enabled else set()
    with storage_coordinator.exclusive(timeout=UI_EXCLUSIVE_TIMEOUT_SECONDS):
        count = backup.delete_all_backups(BACKUPS_DIR, protected)
        kept = len([name for name in protected if (BACKUPS_DIR / name).is_file()])
    if count and kept:
        message = tr(
            "{count} Backup(s) gelöscht, {kept} noch nicht auf das externe Ziel übertragene bleiben liegen.",
            count=count, kept=kept,
        )
    elif count:
        message = tr("{count} Backup(s) gelöscht.", count=count)
    elif kept:
        message = tr("{kept} Backup(s) sind noch nicht auf das externe Ziel übertragen und bleiben liegen.", kept=kept)
    else:
        message = tr("Keine Backups zum Löschen vorhanden.")
    return templates.TemplateResponse(request, "_settings_backup_ready.html", _backup_context(message=message))


@app.get("/backup/list", response_class=HTMLResponse)
def backup_list(
    request: Request,
    sort: str = "created_at",
    dir: str = "desc",
    page: int = 1,
    page_size: int = 10,
) -> HTMLResponse:
    """Nur das Backup-Tabellen-Fragment (Sortier-/Seiten-Wechsel) — dasselbe
    Prinzip wie /entities-table, aber auf #backup-table-wrap statt des
    gesamten #backup-status begrenzt, damit Import-Dropzone/Ausführungs-
    verlauf/Rollbacks beim reinen Umsortieren nicht mit neu gerendert werden."""
    return templates.TemplateResponse(
        request, "_backup_table.html", _backup_list_context(sort, dir, page, page_size)
    )


@app.get("/api/stats-snapshots")
def api_stats_snapshots(range: str = "month") -> dict:
    if range not in growth_history.RANGE_SINCE_SECONDS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))
    return {"points": growth_history.points(index, range, TZ)}


def _storage_breakdown(overview: dict | None = None) -> list[dict]:
    """Speicherbedarf nach Kategorie — für "archive" die bereits inkrementell
    im Index gepflegte Summe (siehe Index.add_size_bytes(), aktualisiert bei
    Rotation/Import/Retention/Purge) statt eines vollständigen Dateisystem-
    Walks bei jedem Diagnose-Download (siehe ROADMAP.md, Performance ZP-011).
    "rollup" bleibt ein echter Walk: der Index führt Rollup-Dateigrößen nicht
    mit, nur Archiv-Parquet-Größen. Alle übrigen Kategorien (Hot Buffer,
    Import, Backups) sind ohnehin nicht im Index abgebildet.

    "backups" zählt neben den Backup-ZIPs auch die Restore-Rollbacks mit
    (Konzept "Restore-Rollbacks", 22.09.2026) — die liegen als volle Kopien
    von BACKUP_ENTRIES direkt unter DATA_DIR, nicht unter backups/, würden
    sonst aber unsichtbar Speicherplatz belegen, den diese Aufschlüsselung
    eigentlich vollständig erklären soll.

    "rollup" und "hot" kommen aus dem stündlichen Cache des Wartungsplaners
    (BackgroundService.cached_rollup_hot_sizes) statt aus einem Walk je Aufruf:
    derselbe Stand wie die Kachel "Größe", die Summe beider Stellen passt damit
    zusammen. `overview` erspart dem Aufrufer, der ihn schon hat, eine zweite
    Abfrage."""
    if overview is None:
        overview = index.get_overview()
    rollup_bytes, hot_bytes = _background.cached_rollup_hot_sizes()
    index_path = DATA_DIR / "index.sqlite"
    rollback_bytes = sum(
        row["size_bytes"] for row in backup.list_restore_rollback_details(DATA_DIR)
    )
    return [
        {"key": "archive", "label": tr("Archiv"), "bytes": overview["total_size_bytes"]},
        {"key": "rollup", "label": "Rollups", "bytes": rollup_bytes},
        {"key": "hot", "label": tr("Laufender Monat (Hot Buffer)"), "bytes": hot_bytes},
        {"key": "index", "label": tr("Index"), "bytes": index_path.stat().st_size if index_path.exists() else 0},
        {"key": "backups", "label": "Backups", "bytes": dir_size(DATA_DIR / "backups") + rollback_bytes},
        {"key": "reports", "label": tr("Import-Reports"), "bytes": dir_size(DATA_DIR / "reports")},
        {
            "key": "import",
            "label": tr("Import-Zwischendateien"),
            "bytes": dir_size(DATA_DIR / "symcon_import") + dir_size(DATA_DIR / "csv_import"),
        },
    ]


def _index_optimization_state() -> dict:
    return get_index_optimization_state(index, DATA_DIR / "index.sqlite")


def _diagnostics_payload() -> dict:
    """Bereinigte App-Diagnose ohne Token, Messwerte oder Entitäts-IDs."""
    overview = index.get_overview()
    storage = _storage_breakdown(overview)
    audit = _background.storage_reconcile_last or {}
    return {
        "format": "zeitarchiv-diagnostics",
        "format_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "application": {
            "version": APP_VERSION,
            "timezone": str(TZ),
            "data_dir": str(DATA_DIR),
            "uptime_seconds": round(max(0.0, time.time() - _SERVER_STARTED_AT), 1),
        },
        "runtime": {
            "python_version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "system": platform.system(),
            "architecture": platform.machine(),
        },
        "formats": {
            "portable_backup": backup.BACKUP_FORMAT_VERSION,
            "import_report": import_reports.FORMAT_VERSION,
        },
        "configuration": {
            "default_resolution": index.get_setting("default_resolution", DEFAULT_RESOLUTION),
            "default_retention": index.get_setting("default_retention", DEFAULT_RETENTION),
            "retention_enforcement": index.get_setting("retention_enforcement", "off"),
            "retention_enforcement_time": index.get_setting(
                "retention_enforcement_time", RETENTION_DEFAULT_TIME
            ),
            "backup_schedule": index.get_setting("backup_schedule", "off"),
            "log_level": index.get_setting("log_level", DEFAULT_LOG_LEVEL),
            "access_log_mode": index.get_setting("access_log_mode", DEFAULT_ACCESS_LOG_MODE),
            "color_scheme": index.get_setting("color_scheme", "zeitarchiv"),
            "color_mode": index.get_setting("color_mode", "auto"),
            "font_scale": _current_font_scale(),
        },
        "storage": {
            "entity_count": int(overview["entity_count"]),
            "total_rows": int(overview["total_rows"]),
            "indexed_archive_bytes": int(overview["total_size_bytes"]),
            "filesystem_total_bytes": sum(int(row["bytes"]) for row in storage),
            "categories": {row["key"]: int(row["bytes"]) for row in storage},
            "import_report_count": len(import_reports.list_all(DATA_DIR)),
            "backup_count": len(list(BACKUPS_DIR.glob("zeitarchiv-backup-*.zip"))),
        },
        "storage_index_audit": {
            "checked_at": audit.get("checked_at"),
            "entities_checked": int(audit.get("entities_checked", 0) or 0),
            "mismatch_count": len(audit.get("mismatches", [])),
            "error_count": len(audit.get("errors", [])),
            "corrupted_entity_count": len(audit.get("corrupted", [])),
            "corrupted_line_count": sum(
                entity["corrupt_line_count"] for entity in audit.get("corrupted", [])
            ),
            "repaired": bool(audit.get("repaired", False)),
        },
    }


@app.get("/settings/diagnostics")
def settings_diagnostics_download() -> Response:
    # Ohne Sperre: nur Index-Werte und Verzeichnisgrößen, ein parallel aufräumender Import wird toleriert.
    payload = _diagnostics_payload()
    filename = f"zeitarchiv-diagnose-{datetime.now(TZ).strftime('%Y%m%d-%H%M%S')}.json"
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _ingestion_rate_per_second(snapshots: list[dict], window_seconds: float) -> float | None:
    """Ø Netto-Zeilenzuwachs pro Sekunde über die letzten window_seconds,
    aus den stündlichen stats_snapshots abgeleitet (siehe
    Index.get_stats_snapshots) — kein eigener Ereignis-Log nötig, da die
    Snapshots ohnehin unabhängig von Seitenaufrufen stündlich geschrieben
    werden. None, wenn vor dem Fenster noch kein Snapshot liegt (zu wenig
    Verlauf) oder gar keine zwei Snapshots vorhanden sind."""
    if len(snapshots) < 2:
        return None
    latest = snapshots[-1]
    cutoff = latest["ts"] - window_seconds
    baseline = next((s for s in reversed(snapshots[:-1]) if s["ts"] <= cutoff), None)
    if baseline is None:
        return None
    elapsed = latest["ts"] - baseline["ts"]
    if elapsed <= 0:
        return None
    # Retention-Läufe können total_rows zwischen zwei Snapshots senken (endgültig
    # gelöschte Zeilen) — als Ingest-Rate auf 0 statt negativ anzeigen, da eine
    # negative "Eventrate" hier verwirrender wäre als informativ.
    return max(0.0, (latest["total_rows"] - baseline["total_rows"]) / elapsed)



@app.get("/statistik", response_class=HTMLResponse)
def statistik_view(request: Request) -> HTMLResponse:
    """Allgemeine Statistik (Konzept Abschnitt 03/10) — Aufschlüsselung
    nach Typ/Auflösung/Aufbewahrung plus Wachstumsverlauf aus denselben
    Schnappschüssen wie die Sparklines auf der Startseite.

    Ohne Entitätssperren: gelesen werden nur Index-Werte und Verzeichnisgrößen. Eine Sperre auf alle Entitäten
    hielte dagegen die Aufnahme jeder alphabetisch davor liegenden Entität an, solange ein Import läuft."""
    overview = index.get_overview()
    by_type = [
        {
            "label": format_type(row["aggregation_type"]),
            "entity_count": format_int(row["entity_count"]),
            "total_rows": format_int(row['total_rows']),
            "total_size": format_size(row["total_size_bytes"]),
            "entity_count_raw": row["entity_count"],
            "total_rows_raw": row["total_rows"],
            "total_size_raw": row["total_size_bytes"],
        }
        for row in index.get_stats_by_type()
    ]
    by_resolution = [
        {
            "label": format_resolution(row["resolution"]),
            "entity_count": format_int(row["entity_count"]),
            "total_rows": format_int(row['total_rows']),
            "total_size": format_size(row["total_size_bytes"]),
            "entity_count_raw": row["entity_count"],
            "total_rows_raw": row["total_rows"],
            "total_size_raw": row["total_size_bytes"],
        }
        for row in index.get_stats_by_resolution()
    ]
    growth_points = growth_history.points(index, "month", TZ)
    storage_breakdown_raw = _storage_breakdown(overview)
    index_optimization = _index_optimization_state()
    storage_total_bytes = sum(row["bytes"] for row in storage_breakdown_raw)
    storage_breakdown = [
        {
            "key": row["key"],
            "label": row["label"],
            "bytes": row["bytes"],
            "size": format_size(row["bytes"]),
            "percent": round(row["bytes"] / storage_total_bytes * 100, 1) if storage_total_bytes else 0,
            "percent_label": format_value(row["bytes"] / storage_total_bytes * 100 if storage_total_bytes else 0, 1),
            "href": {
                "index": "statistik/index",
                "backups": "backup",
                "import": "import",
                "reports": "import?tab=reports",
            }.get(row["key"]),
            "optimization_recommended": (
                row["key"] == "index" and index_optimization["recommended"]
            ),
        }
        for row in storage_breakdown_raw
    ]

    rate_per_hour = _ingestion_rate_per_second(growth_points, 24 * 3600)
    rate_per_day = _ingestion_rate_per_second(growth_points, 7 * 86400)
    dashboard_count = len(index.list_dashboards())
    dashboard_pin_count = index.count_dashboard_pins()

    return templates.TemplateResponse(
        request,
        "statistik.html",
        {
            "entity_count": overview["entity_count"],
            "total_rows": format_int(overview['total_rows']),
            # Derselbe Wert wie die "Größe"-Kachel auf der Übersicht (Archiv +
            # gecachte Rollups/Hot Buffer). storage_breakdown_raw liest seit
            # 2026-12-05 denselben Cache, die Zeilen Archiv + Rollups + Hot
            # Buffer ergeben also genau diese Summe.
            "total_size": format_size(overview["total_size_bytes"] + _background.rollup_hot_size_cached),
            "chart_count": index.count_saved_charts(),
            "table_count": index.count_saved_tables(),
            "dashboard_count": dashboard_count,
            "dashboard_pin_count": dashboard_pin_count,
            # Dieselbe Messung wie events_per_hour, nur auf einen Tag gerechnet:
            # der Zuwachs der letzten 24 Stunden als Anzahl statt als Rate. Erst
            # dadurch steht neben dem 7-Tage-Schnitt (events_per_day) eine
            # gleich benannte Zahl, die sich direkt mit ihm vergleichen lässt.
            "new_rows_24h": format_int(round(rate_per_hour * 86400)) if rate_per_hour is not None else None,
            "events_per_hour": format_int(round(rate_per_hour * 3600)) if rate_per_hour is not None else None,
            "events_per_day": format_int(round(rate_per_day * 86400)) if rate_per_day is not None else None,
            "by_type": by_type,
            "by_resolution": by_resolution,
            "top_entities": top_entities.context(index, overview["total_size_bytes"]),
            "growth_points": growth_points,
            "has_growth_history": len(growth_points) >= 2,
            "growth_range_options": growth_history.RANGE_OPTIONS,
            "storage_breakdown": storage_breakdown,
            "storage_total_size": format_size(storage_total_bytes),
        },
    )




_INDEX_DETAIL_GROUPS = [
    {
        "label": N_("Entitäten und Archivstatus"),
        "description": (
            N_("Konfiguration, Anzeigenamen, Einheiten, letzter Wert sowie die vom Dateibestand abgeleiteten Zeilen- und Größenstände jeder Entität.")
        ),
        "tables": ["entities"],
    },
    {
        "label": N_("Schreibsicherheit und Bereinigung"),
        "description": (
            N_("Idempotenzstatus eingehender Ereignisse, vorgemerkte, noch nicht physisch entfernte Rohwerte und die festgehaltenen Pausen zwischen empfangenen Werten.")
        ),
        "tables": ["ingested_events", "deleted_points", "receive_gaps", "value_outages", "counter_jumps"],
    },
    {
        "label": N_("Charts, Tabellen und Dashboards"),
        "description": (
            N_("Gespeicherte Ansichten, Tabellenaufbau, Dashboards sowie Position und Darstellungsoptionen ihrer Kacheln; keine Messwerte.")
        ),
        "tables": [
            "saved_charts", "saved_tables", "table_columns", "table_rows",
            "dashboards", "dashboard_pins",
        ],
    },
    {
        "label": N_("Statistikverlauf"),
        "description": (
            N_("Stündliche Schnappschüsse von Datenbestand, Speichergröße und optionalem RAM-Verbrauch für Verlaufsanzeigen.")
        ),
        "tables": ["stats_snapshots", "memory_snapshots"],
    },
    {
        "label": N_("Einstellungen und Wartung"),
        "description": (
            N_("App-Einstellungen sowie Ausführungsverläufe von Backups und Aufbewahrungsbereinigungen. Import-Reports selbst liegen als JSON-Dateien vor.")
        ),
        "tables": ["settings", "backup_jobs", "retention_jobs"],
    },
]


def _statistik_index_context(optimization_result: dict | None = None) -> dict:
    return build_index_detail_context(
        index,
        DATA_DIR / "index.sqlite",
        _INDEX_DETAIL_GROUPS,
        optimization_result,
    )


@app.get("/statistik/index", response_class=HTMLResponse)
def statistik_index_detail(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "statistik_index.html", _statistik_index_context()
    )


@app.post("/statistik/index/optimize", response_class=HTMLResponse)
def statistik_index_optimize(request: Request) -> HTMLResponse:
    """Führt ein ausdrücklich angefordertes, abgesichertes VACUUM aus.

    Liefert nur das Partial (htmx-Swap von #statistik-index-body), nicht mehr
    die ganze Seite — vorher löste "Index optimieren" eine komplette
    Formular-Navigation aus: während des (synchron unter Lock laufenden,
    siehe Index.vacuum_database()) VACUUMs war nichts von der App zu sehen,
    und ein unerwarteter Fehler landete als nackte Internal-Server-Error-
    Antwort statt in der Seite. Der bereits vorhandene try/except in
    optimize_index() fängt die erwartbaren Fehlerfälle weiterhin ab und
    zeigt sie über index_optimization_result im Partial an."""
    result = optimize_index(
        index, DATA_DIR / "index.sqlite", storage_coordinator
    )
    return templates.TemplateResponse(
        request,
        "_statistik_index_body.html",
        _statistik_index_context(optimization_result=result),
    )


# Spalten der Entitäten-Tabelle jenseits von Favorit-Stern und Entität
# (Name+ID) — beide sind Kernfunktion (Favorisieren, Navigation) und deshalb
# nicht abwählbar. Die Tabelle ist mit allen Spalten strukturell breiter als
# der verfügbare Platz im Settings-Panel (min-width:1100px vs. ~862px, siehe
# .col-*-Kommentar in entities_list.html) — statt das immer wegzuscrollen,
# lässt sich hier auswählen, welche Spalten überhaupt sichtbar sind. Auswahl
# wird wie font_scale über die settings-Tabelle persistiert (index.get_setting/
# set_setting), gilt also global fürs ganze Add-on, nicht pro Browser.
ENTITIES_OPTIONAL_COLUMNS = [
    ("type", N_("Typ")),
    # Nur anbietbar, wenn es mindestens eine Kategorie gibt (ROADMAP 1.42),
    # siehe _entities_column_options().
    ("category", N_("Kategorie")),
    # Nur anbietbar, wenn die Integration Räume geschickt hat (Katalog), siehe
    # _entities_column_options(); nicht sortierbar, weil die Räume nicht in der Datenbank liegen.
    ("area", N_("Raum")),
    ("first_ts", N_("Erster Wert")),
    ("last_ts", N_("Letzter Wert")),
    ("resolution", N_("Auflösung")),
    ("retention", N_("Aufbewahrung")),
    ("unit", N_("Einheit")),
    ("rows", N_("Datensätze")),
    ("size", N_("Größe")),
    ("value_filter", N_("Wertfilter")),
    ("gap_threshold", N_("Lücken")),
    ("outlier_threshold", N_("Ausreißer")),
    ("counter_decreases", N_("Zählerrückgänge")),
    ("historic", N_("Historisch")),
]
# Nur Auflösung/Aufbewahrung initial aus — diese beiden Konfigurationsdetails
# sind für den ersten Überblick am ehesten verzichtbar. Alle übrigen Spalten,
# einschließlich erstem und letztem Wert, sind standardmäßig sichtbar.
ENTITIES_DEFAULT_COLUMNS = "type,first_ts,last_ts,unit,rows,size"


def _entities_visible_columns() -> set[str]:
    valid = {key for key, _ in ENTITIES_OPTIONAL_COLUMNS}
    saved = index.get_setting("entities_columns", None)
    has_categories = bool(index.list_entity_categories())
    columns = {c for c in (ENTITIES_DEFAULT_COLUMNS if saved is None else saved).split(",") if c} & valid
    # Die Kategorie-Spalte erscheint von selbst, sobald es Kategorien gibt; wer
    # die Spalten schon einmal gewählt hat, behält seine Auswahl (siehe
    # entity_category_routes: die erste angelegte Kategorie nimmt sie auf).
    # Dafür weicht „Größe“ (am wenigsten gebraucht), damit die Liste nicht breiter wird.
    if has_categories and saved is None:
        columns.add("category")
        columns.discard("size")
    if not has_categories:
        columns.discard("category")
    # „Raum“ ist nie Vorgabe (eine Spalte mehr in einer ohnehin breiten Liste), nur auf Wunsch.
    if not entity_areas.area_map(DATA_DIR):
        columns.discard("area")
    return columns


def _add_category_column() -> None:
    """Nimmt „Kategorie“ in eine bereits gespeicherte Spaltenauswahl auf, wenn die
    erste Kategorie entsteht — sonst bliebe die Spalte für alle verborgen, die ihre
    Spalten früher einmal gewählt haben."""
    saved = index.get_setting("entities_columns", None)
    if saved is None:
        return
    columns = [c for c in saved.split(",") if c]
    if "category" not in columns:
        index.set_setting("entities_columns", ",".join(["category", *columns]))


def _entities_column_options() -> list[tuple[str, str]]:
    """Spaltenauswahl der Liste; „Kategorie“ nur, solange es Kategorien gibt, „Raum“ nur mit Katalog."""
    has_categories = bool(index.list_entity_categories())
    has_areas = bool(entity_areas.area_map(DATA_DIR))
    return [
        (key, label) for key, label in ENTITIES_OPTIONAL_COLUMNS
        if (key != "category" or has_categories) and (key != "area" or has_areas)
    ]


def _entities_table_response(
    request: Request,
    search: str,
    type_filter: list[str],
    unit_filter: str,
    sort: str,
    direction: str,
    page: int = 1,
    page_size: int = 20,
    favorites_only: bool = False,
    visible_columns: set[str] | None = None,
    category_filter: list[str] | None = None,
    area_filter: list[str] | None = None,
) -> HTMLResponse:
    if visible_columns is None:
        visible_columns = _entities_visible_columns()
    # Der Raum-Filter wirkt nur, solange die Spalte sichtbar ist (wie Typ und Einheit: ein
    # Filter ohne sichtbare Spalte wäre unsichtbar wirksam).
    area_sets = entity_areas.area_filter(DATA_DIR, area_filter) if "area" in visible_columns else None
    total = index.count_entities(
        search=search or None, type_filter=type_filter, unit_filter=unit_filter, favorites_only=favorites_only,
        category_filter=category_filter, area_filter=area_sets,
    )
    pagination = _paginate_meta(total, page, page_size)
    page_matched = index.list_entities(
        search=search or None, type_filter=type_filter, unit_filter=unit_filter, sort=sort, direction=direction,
        favorites_only=favorites_only, category_filter=category_filter, area_filter=area_sets,
        limit=pagination["page_size"], offset=(pagination["page"] - 1) * pagination["page_size"],
    )
    # Nur die tatsächlich sichtbaren Spalten formatieren statt immer alle elf
    # (siehe _entities_table.html, das jede optionale Spalte ohnehin schon per
    # visible_columns ein-/ausblendet) — bei page_size=1000 sonst bis zu 1000
    # unnötige format_*()-Aufrufe pro ausgeblendeter Spalte (PERFORMANCE.md,
    # ZP-014). entity_id/friendly_name/display_name/has_custom_name/
    # is_favorite werden immer gebraucht (Entität-Spalte, Favoriten-Stern).
    categories = {c["id"]: c for c in index.list_entity_categories()}
    category_of = index.category_map_for([row["entity_id"] for row in page_matched]) if "category" in visible_columns else {}
    areas = entity_areas.area_map(DATA_DIR) if "area" in visible_columns else {}
    rows = []
    for row in page_matched:
        entry = {
            "entity_id": row["entity_id"],
            "friendly_name": row["friendly_name"],
            "display_name": entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"]),
            "has_custom_name": bool(row["custom_name"]),
            "is_favorite": bool(row["is_favorite"]),
            # Zur Löschung markierte, noch nicht bereinigte Werte — immer
            # gebraucht (Zeilentönung + Hinweiszeile), keine Spalte zum Abwählen.
            "pending_purge": int(row["deleted_count"] or 0),
        }
        if "category" in visible_columns:
            entry["category"] = categories.get(category_of.get(row["entity_id"]))
        if "area" in visible_columns:
            entry["area"] = areas.get(row["entity_id"])
        if "type" in visible_columns:
            entry["aggregation_type"] = row["aggregation_type"]
            entry["type_label"] = format_type(row["aggregation_type"])
            entry["state_class"] = row["state_class"] or ""
        if "first_ts" in visible_columns:
            entry["first_ts"] = format_timestamp(row["first_ts"], TZ)
            entry["first_ts_time"] = format_time(row["first_ts"], TZ)
        if "last_ts" in visible_columns:
            entry["last_ts"] = format_timestamp(row["last_ts"], TZ)
            entry["last_ts_time"] = format_time(row["last_ts"], TZ)
        if "resolution" in visible_columns:
            entry["resolution_label"] = format_resolution(row["resolution"])
        if "retention" in visible_columns:
            entry["retention_label"] = format_retention(row["retention"])
        if "unit" in visible_columns:
            entry["unit"] = row["unit"]
        if "rows" in visible_columns:
            entry["row_count"] = _visible_row_count(row)
        if "size" in visible_columns:
            entry["size"] = format_size(row["size_bytes"])
        if "value_filter" in visible_columns:
            # Kurzform statt der vollen Dropdown-Beschriftung ("Gleiche
            # gerundete Werte filtern") — die Spaltenüberschrift "Wertfilter"
            # gibt den Kontext schon vor, in der Tabellenzelle reicht An/Aus.
            entry["value_filter_label"] = "An" if row["value_filter"] == "decimals" else "Aus"
        if "gap_threshold" in visible_columns:
            entry["gap_threshold_label"] = GAP_THRESHOLD_LABELS.get(row["gap_threshold"], row["gap_threshold"])
        if "outlier_threshold" in visible_columns:
            # "—" statt der gespeicherten Zahl, wo die Erkennung strukturell
            # nicht greift: eine Zahl, die nichts bewirkt, in einer Spalte
            # neben Zahlen, die etwas bewirken, ist irreführender als ein
            # sichtbares "gilt hier nicht".
            entry["outlier_threshold_label"] = (
                OUTLIER_THRESHOLD_LABELS.get(row["outlier_threshold"], row["outlier_threshold"])
                if outlier_detection_applies(row["aggregation_type"])
                else "—"
            )
        if "counter_decreases" in visible_columns:
            # Nur Zähler kennen die Einstellung (Standard: melden); bei allen anderen
            # Typen wäre „Melden“ eine Aussage über etwas, das es dort nicht gibt.
            entry["counter_decreases_label"] = (
                {"allow": tr("Erlaubt"), "resets": tr("Nur Fehlwerte melden")}.get(row["counter_decreases"], tr("Melden"))
                if row["aggregation_type"] == "counter"
                else "—"
            )
        if "historic" in visible_columns:
            entry["historic_label"] = tr("Ja") if row["historic"] else "—"
        rows.append(entry)

    def _next_dir(column: str) -> str:
        return "desc" if sort == column and direction == "asc" else "asc"

    columns = [("entity_id", N_("Entität"))] + [
        (key, label) for key, label in ENTITIES_OPTIONAL_COLUMNS if key in visible_columns
    ]
    # Eine CSS-Klasse pro Spalte, gemeinsam von <th> und <td> genutzt (siehe
    # _entities_table.html) — steuert dort sowohl feste Breite als auch
    # Ausrichtung (Entität links, Typ zentriert, alles andere rechts) in
    # genau einer Regel je Klasse statt Positions-Selektoren, die bei
    # ein-/ausgeblendeten optionalen Spalten sonst verrutschen würden.
    col_class = {"entity_id": "col-entity", "first_ts": "col-date", "last_ts": "col-date"}
    header_links = [
        {
            "key": key,
            "label": label,
            "next_dir": _next_dir(key),
            "active": sort == key,
            "arrow": ("↓" if direction == "asc" else "↑") if sort == key else "",
            "col_class": col_class.get(key) or "col-" + key.replace("_", "-"),
        }
        for key, label in columns
    ]

    return templates.TemplateResponse(
        request,
        "_entities_table.html",
        {
            "rows": rows,
            "search": search,
            "type": type_filter,
            "unit": unit_filter,
            "sort": sort,
            "dir": direction,
            "favorites_only": favorites_only,
            "columns": header_links,
            "visible_columns": visible_columns,
            "pagination": pagination,
        },
    )


@app.get("/entities-table", response_class=HTMLResponse)
def entities_table(
    request: Request,
    search: str = "",
    type: list[str] = Query(["all"]),
    unit: str = "all",
    sort: str = "entity_id",
    dir: str = "asc",
    page: int = 1,
    page_size: int = 20,
    favorites: bool = False,
    category: list[str] = Query(["all"]),
    area: list[str] = Query(["all"]),
    columns: list[str] = Query([]),
    columns_submitted: bool = False,
) -> HTMLResponse:
    # columns_submitted unterscheidet "die Spalten-Auswahl aus #controls kam
    # tatsächlich mit" von "columns fehlt einfach im Request" (z. B. ein
    # externer/manueller Aufruf dieser Route ohne das Hidden-Field) — sonst
    # würde ein Aufruf ohne columns-Parameter die gespeicherte Auswahl
    # versehentlich auf "keine Spalten sichtbar" zurücksetzen (leere Liste).
    if columns_submitted:
        valid = {key for key, _ in ENTITIES_OPTIONAL_COLUMNS}
        index.set_setting("entities_columns", ",".join(c for c in columns if c in valid))
    return _entities_table_response(
        request, search, type, unit, sort, dir, page, page_size, favorites, _entities_visible_columns(),
        category_filter=category, area_filter=area,
    )


def _entity_config_adjusted(entity) -> dict[str, dict[str, str]]:
    """Felder der Konfiguration, die vom globalen Standard (Einstellungen → Archivierung)
    abweichen, mit Wert und Beschriftung des Standards (das Abzeichen setzt darauf zurück). Gesperrte Felder fehlen: dort gibt es
    nichts einzustellen. Für Zustände gilt, was beim Anlegen erzwungen wird (siehe
    Index.get_or_create_entity), nicht der globale Wert."""
    defaults = _settings_archivierung_context()
    kind = entity["aggregation_type"]
    expected = {name: defaults[f"default_{name}"] for name in (
        "resolution", "retention", "decimals", "value_filter", "value_filter_heartbeat", "gap_threshold", "outlier_threshold", "compact_target")}
    if kind == "state":
        expected.update(resolution="raw", compact_target="off", value_filter="off")
    if kind == "counter":
        expected["capture_mode"] = CAPTURE_LIVE
    if is_manual(entity):  # Auflösung und Filter gelten dann nicht (feste Felder im Formular)
        for name in ("resolution", "value_filter", "value_filter_heartbeat"):
            del expected[name]
    labels = {
        "capture_mode": CAPTURE_MODE_LABELS,
        "resolution": RESOLUTION_LABELS, "retention": RETENTION_LABELS, "decimals": DECIMALS_LABELS,
        "value_filter": VALUE_FILTER_LABELS, "value_filter_heartbeat": VALUE_FILTER_HEARTBEAT_LABELS, "gap_threshold": GAP_THRESHOLD_LABELS,
        "outlier_threshold": OUTLIER_THRESHOLD_LABELS, "compact_target": COMPACT_TARGET_LABELS,
    }
    blocked = {
        "resolution": RESOLUTION_BLOCKED_REASONS, "compact_target": COMPACT_TARGET_BLOCKED_REASONS,
        "outlier_threshold": OUTLIER_BLOCKED_REASONS,
    }
    titles = {
        "capture_mode": N_("Art der Erfassung"),
        "resolution": N_("Auflösung"), "retention": N_("Aufbewahrung"), "decimals": N_("Nachkommastellen"),
        "value_filter": N_("Wertänderungsfilter"), "value_filter_heartbeat": N_("Lebenszeichen"), "gap_threshold": N_("Lücken-Erkennung"),
        "outlier_threshold": N_("Ausreißer-Erkennung"), "compact_target": N_("Verdichtungsziel"),
    }
    return {
        name: {
            "value": value, "label": tr(str(labels[name].get(value, value))),
            "current": tr(str(labels[name].get(entity[name], entity[name]))), "title": tr(str(titles[name])),
        }
        for name, value in expected.items()
        if entity[name] != value and kind not in blocked.get(name, {})
        and not (name == "value_filter_heartbeat" and entity["value_filter"] != "decimals")  # nur bei aktivem Filter
        and not (name == "decimals" and kind in ("switch", "state"))  # 0/1 und Zustandsindizes haben keine Nachkommastellen
    }


def _gap_recommendation_context(entity) -> dict:
    """Empfehlung für die Lücken-Erkennung dieser Entität samt Beschriftungen für die Konfigurationsseite."""
    result = gap_recommendation.recommendation_for(index, entity, time.time())
    energy_note = (
        tr(str(gap_recommendation.ENERGY_OFF_NOTE))
        if result["recommended"] == "off" and entity["entity_id"] in entity_usage.energy_entity_ids(index) else None
    )
    return {
        **gap_recommendation.describe(entity, result), "status": result["status"], "recommended": result["recommended"],
        "differs": gap_recommendation.differs(entity, result), "energy_note": energy_note,
    }


def _gap_note(entity) -> str | None:
    """Hinweis auf der Bereinigungs-Seite, wie die Lücken dieser Entität gezählt werden (nur Empfangs-Methode)."""
    if entity["gap_threshold"] == "off" or gap_method(entity) != "receive":
        return None
    since = entity["receive_gaps_since"]
    if since is None:
        return tr("Lücken: Gezählt werden Pausen zwischen empfangenen Werten, sobald der erste Wert eintrifft. Bis dahin gibt es hier keine Bewertung.")
    return tr(
        "Lücken: Gezählt werden Pausen zwischen empfangenen Werten, ab {since}. Davor gibt es bei dieser Entität keine Bewertung.",
        since=formats.format_date(datetime.fromtimestamp(since, TZ)),
    )


def _entity_config_context(entity) -> dict:
    """Gemeinsamer Kontext für die volle Konfigurationsseite (GET) und das per
    htmx nachgeladene/gespeicherte Formular-Fragment (POST) — beide zeigen
    dieselben Details, denselben aktuellen Konfigurationsstand und dieselbe
    Werte-Vorschau (die sich bei einer Nachkommastellen-Änderung mit aktualisiert,
    weil sie im selben Fragment liegt)."""
    entity_id = entity["entity_id"]
    decimals = entity["decimals"]
    decimals_int = decimals_to_int(decimals)

    now = datetime.now(TZ)
    # deque statt list_raw_rows(max_rows=...): sonst ResultLimitExceeded bei dichten Entitäten (Issue #4).
    # Erst ein kurzes Fenster, dann breiter, bis zehn Zeilen da sind: Die Seite liest sonst für zehn Vorschauzeilen
    # unter der Entitätssperre bis zu 60 Tage Rohwerte (Code-Review B-N14).
    last_rows: deque[tuple[float, float]] = deque(maxlen=10)
    for window_days in (1, 7, 60):
        last_rows.clear()
        window_start = (now - timedelta(days=window_days)).timestamp()
        for ts, value in cleanup.iter_raw_rows(DATA_DIR, index, entity_id, window_start, now.timestamp(), TZ, now=now):
            last_rows.append((ts, value))
        if len(last_rows) >= last_rows.maxlen:
            break
    preview_rows = [
        {
            "formatted_ts": formats.format_datetime(datetime.fromtimestamp(ts, TZ)),
            "formatted_value": format_value(value, decimals_int),
        }
        for ts, value in reversed(last_rows)
    ]

    return {
        **capture_config.context(entity, now),
        **entity_link.context(entity),
        "entity_id": entity_id,
        "friendly_name": entity["friendly_name"],
        "custom_name": entity["custom_name"] or "",
        # Für den Favoritenstern im Seitenkopf: die drei Entitätsseiten tragen
        # seit der Reiterzeile denselben Kopf, und dort gehört er dazu.
        "is_favorite": bool(entity["is_favorite"]), "historic": bool(entity["historic"]),
        "custom_name_max_length": MAX_CUSTOM_NAME_LENGTH,
        "categories": index.list_entity_categories(), "category_id": index.get_entity_category_id(entity_id),
        "adjusted": _entity_config_adjusted(entity),
        "aggregation_type": entity["aggregation_type"],
        "type_label": format_type(entity["aggregation_type"]),
        "state_class": entity["state_class"] or "",
        "unit": entity["unit"] or "—",
        "facts": _entity_facts(entity),
        "resolution": entity["resolution"],
        "resolution_blocked_reason": RESOLUTION_BLOCKED_REASONS.get(entity["aggregation_type"]),
        # Nur bei Standard und Auflösung != raw relevant — siehe resolution.py.
        "resolution_averages_standard": (
            entity["aggregation_type"] == "standard" and entity["resolution"] != DEFAULT_RESOLUTION
        ),
        "retention": entity["retention"],
        "decimals": decimals,
        "value_filter": entity["value_filter"],
        "value_filter_heartbeat": entity["value_filter_heartbeat"],
        "ignore_values_mode": "on" if entity["ignore_values_enabled"] else "off",
        "ignore_values": entity["ignore_values"].replace(";", "; "),
        "ignore_values_blocked": entity["aggregation_type"] in ("switch", "state"),
        "ignore_values_options": list(IGNORE_VALUES_LABELS.items()),
        "gap_threshold": entity["gap_threshold"],
        "gap_method": gap_method(entity),
        "gap_recommendation": _gap_recommendation_context(entity),
        "gap_since_label": (
            formats.format_date(datetime.fromtimestamp(entity["receive_gaps_since"], TZ))
            if entity["receive_gaps_since"] is not None else None
        ),
        "outlier_threshold": entity["outlier_threshold"],
        "outlier_blocked_reason": OUTLIER_BLOCKED_REASONS.get(entity["aggregation_type"]),
        "outlier_rate": _outlier_rate_labels(cleanup_stats.outlier_rate(index, entity)),
        "outlier_recommendation": outlier_recommendation.config_context(index, entity, time.time()),
        "display_mode": entity["display_mode"],
        "compact_target": entity["compact_target"],
        "compact_target_blocked_reason": COMPACT_TARGET_BLOCKED_REASONS.get(entity["aggregation_type"]),
        "resolution_options": list(RESOLUTION_LABELS.items()),
        "retention_options": list(RETENTION_LABELS.items()),
        "decimals_options": list(DECIMALS_LABELS.items()),
        "value_filter_options": list(VALUE_FILTER_LABELS.items()),
        "value_filter_heartbeat_options": list(VALUE_FILTER_HEARTBEAT_LABELS.items()),
        "gap_threshold_options": list(GAP_THRESHOLD_LABELS.items()),
        "outlier_threshold_options": list(OUTLIER_THRESHOLD_LABELS.items()),
        "display_mode_options": list(DISPLAY_MODE_LABELS.items()),
        "compact_target_options": list(COMPACT_TARGET_LABELS.items()),
        "preview_rows": preview_rows,
    }


def _outlier_rate_labels(rate: dict | None) -> dict | None:
    """Die gemeinsamen Beschriftungen (cleanup_stats.rate_labels) plus den
    Zeitpunkt — den braucht nur das Konfigurationsfeld, wo der Knopf zum
    Nachrechnen daneben steht."""
    if rate is None:
        return None
    return dict(
        cleanup_stats.rate_labels(rate),
        # Datum UND Uhrzeit: der Cache lebt 15 Minuten, "am 07.09.2026"
        # allein sagt nicht, ob das vor fünf Minuten oder heute früh war.
        computed_label=(
            f'{format_timestamp(rate["computed_at"], TZ)} {format_time(rate["computed_at"], TZ)}'
        ),
    )


@app.post("/entities/{entity_id}/outlier-rate", response_class=HTMLResponse)
def entity_outlier_rate(request: Request, entity_id: str) -> HTMLResponse:
    """Rechnet die Markierungsquote der Ausreißer-Erkennung EINMAL nach, auf
    Klick. Bewusst kein Hintergrundlauf über alle Entitäten: ein Vollscan je
    Entität ist teuer (siehe alltime_counts()), und gebraucht wird die Zahl
    genau dann, wenn jemand die Schwelle gerade einstellt."""
    entity = _require_entity(entity_id)
    # Unter der Entitätssperre (Code-Review B-N9): Der Vollscan liest Archiv und Hot Buffer, die eine Rotation oder ein
    # Import gleichzeitig umschreiben könnten.
    with storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
        cleanup_stats.alltime_counts(DATA_DIR, index, TZ, entity, datetime.now(TZ), force=True)
    return templates.TemplateResponse(
        request, "_entity_config_form.html", _entity_config_context(_require_entity(entity_id))
    )


@app.get("/entities/{entity_id}/config", response_class=HTMLResponse)
@_storage_locked(lambda args: args["entity_id"])
def entity_config_page(request: Request, entity_id: str) -> HTMLResponse:
    entity = _require_entity(entity_id)
    return templates.TemplateResponse(request, "entity_config.html", _entity_config_context(entity))


@app.post("/entities/{entity_id}/config", response_class=HTMLResponse)
def update_entity_config(request: Request, entity_id: str, form: FormData = Depends(_read_form)) -> HTMLResponse:
    """Auflösung/Aufbewahrung/Nachkommastellen einer Entität ändern (Konzept
    Abschnitt 03) — im eigenen Konfigurationsbereich der Entität, ähnlich dem
    Bereinigungs-Werkzeug ausgelagert statt inline in der Übersichtstabelle.
    Ändert nur den Index-Wert; wirkt sich für die Auflösung ab dem nächsten
    Schreibvorgang aus (Drosselung in /api/write), die Aufbewahrung ist aktuell
    rein informativ (kein Purge-Job, siehe Konzept Abschnitt 09)."""
    entity = _require_entity(entity_id)
    resolution = form.get("resolution")
    retention = form.get("retention")
    decimals = form.get("decimals")
    value_filter = form.get("value_filter")
    value_filter_heartbeat = form.get("value_filter_heartbeat")
    ignore_values_mode = form.get("ignore_values_mode")
    ignore_values_text = form.get("ignore_values")
    gap_threshold = form.get("gap_threshold")
    outlier_threshold = form.get("outlier_threshold")
    display_mode = form.get("display_mode")
    compact_target = form.get("compact_target")
    custom_name = form.get("custom_name")
    if custom_name is not None:
        custom_name = custom_name.strip()
        if len(custom_name) > MAX_CUSTOM_NAME_LENGTH:
            raise HTTPException(
                status_code=400,
                detail=tr("Der Anzeigename darf höchstens {MAX_CUSTOM_NAME_LENGTH} Zeichen lang sein", MAX_CUSTOM_NAME_LENGTH=MAX_CUSTOM_NAME_LENGTH),
            )
    if resolution is not None and resolution not in RESOLUTION_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Auflösung"))
    if retention is not None and retention not in RETENTION_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Aufbewahrung"))
    if decimals is not None and decimals not in DECIMALS_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Nachkommastellen-Angabe"))
    if value_filter is not None and value_filter not in VALUE_FILTER_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Wertänderungsfilter"))
    if value_filter_heartbeat is not None and value_filter_heartbeat not in VALUE_FILTER_HEARTBEAT_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültiges Lebenszeichen des Wertänderungsfilters"))
    if ignore_values_mode is not None and ignore_values_mode not in IGNORE_VALUES_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Angabe bei „Werte ignorieren“"))
    capture_config.validate(form)
    link = entity_link.validate(form)
    if gap_threshold is not None and gap_threshold not in GAP_THRESHOLD_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Lücken-Schwellwert"))
    if outlier_threshold is not None and outlier_threshold not in OUTLIER_THRESHOLD_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Ausreißer-Schwellwert"))
    if compact_target is not None and compact_target not in COMPACT_TARGET_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültiges Verdichtungsziel"))
    # Für Zähler/Schalter ist das Feld deaktiviert (siehe
    # outlier_detection_applies()). Ein trotzdem mitgeschickter Wert wird
    # verworfen statt abgelehnt: die Einstellung wirkt für diese Typen ohnehin
    # nicht, ein HTTP 400 würde ein Problem behaupten, wo keines ist.
    if not outlier_detection_applies(entity["aggregation_type"]):
        outlier_threshold = None
    # Switch-Entities: Auflösung bleibt fest auf "raw" — ein Zeitfenster
    # könnte sonst einen echten Zustandswechsel verwerfen (siehe
    # should_accept_write()-Docstring). Wie beim outlier_threshold oben:
    # ein trotzdem mitgeschickter Wert wird verworfen statt mit HTTP 400
    # abgelehnt, das Feld ist im Formular für Switch deaktiviert.
    if entity["aggregation_type"] in ("switch", "state"):
        resolution = None
        compact_target = None
    if display_mode is not None and display_mode not in DISPLAY_MODE_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Anzeigemodus"))
    # Werte ignorieren: für Schalter gesperrt (0 ist dort ein echter Zustand);
    # ein trotzdem mitgeschickter Wert wird wie bei outlier_threshold verworfen.
    # Die Liste bleibt beim Ausschalten gespeichert. Beim ersten Einschalten
    # ohne Liste wird "0" vorbelegt, der Hauptfall (Wert 0 beim HA-Start).
    ignore_values_enabled: bool | None = None
    ignore_values_normalized: str | None = None
    if entity["aggregation_type"] in ("switch", "state"):
        ignore_values_mode = None
        ignore_values_text = None
    if ignore_values_text is not None:
        try:
            ignore_values_normalized = normalize_ignore_values(parse_ignore_values(ignore_values_text))
        except TooManyIgnoreValues:
            raise HTTPException(
                status_code=400, detail=tr("Höchstens {max} Werte erlaubt", max=MAX_IGNORE_VALUES)
            ) from None
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=tr("„{part}“ ist keine Zahl. Bitte nur Zahlen eintragen, getrennt durch Semikolon.", part=str(exc)),
            ) from None
    if ignore_values_mode is not None:
        ignore_values_enabled = ignore_values_mode == "on"
    effective_list = ignore_values_normalized if ignore_values_normalized is not None else entity["ignore_values"]
    if ignore_values_enabled is None and entity["ignore_values_enabled"] and ignore_values_normalized == "":
        raise HTTPException(
            status_code=400,
            detail=tr("Bei eingeschaltetem „Werte ignorieren“ muss mindestens ein Wert eingetragen sein."),
        )
    if ignore_values_enabled and not effective_list:
        ignore_values_normalized = "0"
    def update_locked() -> HTMLResponse:
        with storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):  # B-N10: 503 statt Stau
            index.set_config(
                entity_id,
                resolution=str(resolution) if resolution is not None else None,
                retention=str(retention) if retention is not None else None,
                decimals=str(decimals) if decimals is not None else None,
                value_filter=str(value_filter) if value_filter is not None else None,
                value_filter_heartbeat=str(value_filter_heartbeat) if value_filter_heartbeat is not None else None,
                gap_threshold=str(gap_threshold) if gap_threshold is not None else None,
                outlier_threshold=str(outlier_threshold) if outlier_threshold is not None else None,
                display_mode=str(display_mode) if display_mode is not None else None,
                custom_name=custom_name if custom_name is not None else None,
                compact_target=str(compact_target) if compact_target is not None else None,
                ignore_values_enabled=ignore_values_enabled,
                ignore_values=ignore_values_normalized,
                **link,
            )
            capture_config.save(index, entity, form)
            if retention is not None:
                _background.invalidate_retention_overview()
            context = _entity_config_context(_require_entity(entity_id))
            context["saved"] = True
            return templates.TemplateResponse(request, "_entity_config_form.html", context)

    return update_locked()


def _require_entity(entity_id: str):
    _validate_entity_id_or_400(entity_id)
    entity = index.get_entity(entity_id)
    if entity is None:
        raise HTTPException(status_code=404, detail=tr("Entität nicht gefunden"))
    return entity


def _validate_entity_id_or_400(entity_id: str) -> str:
    try:
        return validate_entity_id(entity_id)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=tr("Ungültige Entitäts-ID")) from err


@app.post("/entities/{entity_id}/favorite")
def entity_favorite_toggle(entity_id: str) -> dict:
    entity = _require_entity(entity_id)
    new_state = not entity["is_favorite"]
    index.set_entity_favorite(entity_id, new_state)
    return {"is_favorite": new_state}


class _EntityChartOptionsBody(BaseModel):
    """Vollständiger Schnappschuss des Optionen-Menüs.

    Jedes Feld des Menüs MUSS hier stehen: Pydantic verwirft unbekannte Felder
    stillschweigend, und set_entity_chart_options() speichert genau das, was
    model_dump() liefert. Ein vergessenes Feld wird also gesendet, angenommen
    (HTTP 200) und nie gespeichert — beim nächsten Laden steht es wieder auf
    dem globalen Default. Genau so ist show_marked seit seiner Einführung
    durchgefallen.
    """

    continuous: bool
    raw: bool
    chart_type: str
    show_points: bool
    show_values: bool
    dynamic_y_axis: bool
    chart_stats: bool
    show_marked: bool = False
    average_line: bool = False
    legend_metrics: list[str]
    legend_style: str
    legend_size: str = ""
    decimals: str
    # Wechsel-Protokoll unter dem Zeitstrahl (nur Zustands-Entitäten).
    state_log: bool = True
    area_fill: bool = True
    average_style: Literal["flat", "rolling", "rolling_only"] = "flat"
    switch_metric: Literal["", "duration", "count", "both"] = ""


@app.post("/entities/{entity_id}/chart-options")
def entity_set_chart_options(entity_id: str, body: _EntityChartOptionsBody) -> dict:
    """Speichert die aktuellen Chart-Optionen (Optionen-Menü, entity_detail.html)
    als vollständigen Snapshot für diese Entität — jede Änderung im Menü
    schickt sofort den gesamten aktuellen Stand, kein separater Speichern-
    Button (siehe Kommentar bei _resolve_entity_chart_options())."""
    _require_entity(entity_id)
    data = body.model_dump()
    _validate_entity_chart_options(data)
    index.set_entity_chart_options(entity_id, data)
    return {"ok": True}


@app.post("/entities/{entity_id}/chart-options/reset")
def entity_reset_chart_options(entity_id: str) -> dict:
    """"Auf Standard zurücksetzen" (Optionen-Menü) — wirft die individuelle
    Übersteuerung weg, die Entität folgt danach wieder live den globalen
    Defaults."""
    _require_entity(entity_id)
    index.set_entity_chart_options(entity_id, {})
    return {"ok": True}


@app.post("/entities/{entity_id}/values/delete-all")
@_storage_locked(lambda args: args["entity_id"])
def entity_delete_all_values(entity_id: str) -> dict:
    """Löscht alle Werte, behält aber Konfiguration und Entitätseintrag."""
    _require_entity(entity_id)
    entity_removal.delete_all_values(DATA_DIR, index, entity_id)
    _background.invalidate_retention_overview()
    return {"ok": True}


@app.post("/entities/{entity_id}/delete")
@_storage_locked(lambda args: args["entity_id"])
def entity_delete(entity_id: str) -> dict:
    """Entfernt eine Entität einschließlich aller Werte und Indexmetadaten."""
    _require_entity(entity_id)
    entity_removal.delete_entity(DATA_DIR, index, entity_id)
    _background.invalidate_retention_overview()
    return {"ok": True}


app.include_router(create_entity_delete_router(EntityDeleteDependencies(
    index=index, data_dir=DATA_DIR, tz=TZ, coordinator=storage_coordinator, background=_background,
)))
_entity_facts_service = EntityFacts(EntityFactsDependencies(
    index=index, data_dir=DATA_DIR, tz=TZ, coordinator=storage_coordinator,
    require_entity=lambda entity_id: _require_entity(entity_id),
))
_entity_facts = _entity_facts_service.facts
app.include_router(create_entity_facts_router(_entity_facts_service))
app.include_router(create_switch_count_router(SwitchCountDependencies(
    data_dir=DATA_DIR, tz=TZ, coordinator=storage_coordinator, templates=templates,
    require_entity=lambda entity_id: _require_entity(entity_id),
)))


@app.get("/entities/{entity_id}/migrate", response_class=HTMLResponse)
@_storage_locked(lambda args: args["entity_id"])
def entity_migrate_page(request: Request, entity_id: str) -> HTMLResponse:
    """Migrations-Assistent (Konzept-Erweiterung): überträgt den archivierten
    Verlauf dieser Entität (als Quelle vorbelegt) vollständig in eine andere —
    typischer Auslöser: Home Assistant hat die Entität ersetzt oder
    umbenannt. Siehe entity_migration.py für die eigentliche Logik.

    ?target=<entity_id> setzt die Ziel-Entität vorbelegt (genutzt vom
    "Quelle/Ziel tauschen"-Knopf in Schritt 1: der lädt schlicht diese Seite
    für die bisherige Ziel-Entität neu, mit der bisherigen Quelle als
    vorbelegtem Ziel — eine echte beidseitig editierbare Auswahl bräuchte
    zwei unabhängige Picker samt eigener Kompatibilitätsprüfung je Seite,
    ohne dass "Quelle" dabei noch eine feste Bedeutung hätte)."""
    entity = _require_entity(entity_id)
    # Jeder Kandidat trägt dieselben Kennzahlen wie die Quelle oben — die
    # Ziel-Vergleichskarte in Schritt 1 kann sie dadurch rein clientseitig
    # aus candidates[] übernehmen, sobald eine Ziel-Entität gewählt wird,
    # ohne einen eigenen Rundtrip nur für diese Anzeige.
    # label bewusst NUR der Anzeigename, ohne "(entity_id)"-Anhängsel — wie
    # all_entities()/entity_pin_options im Dashboard-Kachel-Picker (siehe
    # dashboard_context()) und entity_options im Energiedashboard-Setup. Die
    # entity_id steht stattdessen im Hover-Tooltip (ha_name/entity_id, siehe
    # entity-picker.js scheduleHover() und das Popover-Markup unten) — nicht
    # dauerhaft in der Zeile, das war der App-Standard-Bruch, den der
    # bisherige "Label (entity_id)"-Zusammenbau hatte.
    #
    # Nur Entitäten desselben aggregation_type stehen überhaupt zur Wahl —
    # eine Migration zwischen unterschiedlichen Zähltypen unterstützt
    # entity_migration.py ohnehin nicht (IncompatibleTypesError, siehe dort).
    # Vorfiltern statt es erst in der Vorschau als Fehler zu melden: dann
    # bleibt in Schritt 2 nur noch ein möglicher Einheiten-Unterschied übrig
    # (siehe migrate-factor-input in _entity_migrate_preview.html) — die
    # Typ-Prüfung in entity_migration.py selbst bleibt trotzdem bestehen, als
    # Schutz gegen eine zwischenzeitlich (in einem anderen Tab) geänderte
    # Entität, nicht nur als UI-Vorfilter.
    candidates = []
    for row in index.list_entities(sort="entity_id"):
        if row["entity_id"] == entity_id or row["aggregation_type"] != entity["aggregation_type"]:
            continue
        candidates.append({
            "entity_id": row["entity_id"],
            "label": entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"]),
            "ha_name": row["friendly_name"] or row["entity_id"],
            "is_custom": bool(row["custom_name"]),
            "type_label": format_type(row["aggregation_type"]),
            "unit": row["unit"] or "—",
            "row_count": format_int(_visible_row_count(row)),
            "first_ts": format_timestamp(row["first_ts"], TZ),
            "last_ts": format_timestamp(row["last_ts"], TZ),
        })
    requested_target = request.query_params.get("target", "")
    initial_target_entity_id = (
        requested_target if any(c["entity_id"] == requested_target for c in candidates) else ""
    )
    return templates.TemplateResponse(
        request,
        "entity_migrate.html",
        {
            "entity_id": entity_id,
            "display_name": entity_display_name(entity_id, entity["friendly_name"], entity["custom_name"]),
            "type_label": format_type(entity["aggregation_type"]),
            "unit": entity["unit"] or "—",
            "row_count": format_int(_visible_row_count(entity)),
            "first_ts": format_timestamp(entity["first_ts"], TZ),
            "last_ts": format_timestamp(entity["last_ts"], TZ),
            "candidates": candidates,
            "initial_target_entity_id": initial_target_entity_id,
        },
    )


class _EntityMigratePreviewBody(BaseModel):
    target_entity_id: str
    factor: float = 1.0
    overlap_resolution: str = "target"


@app.post("/entities/{entity_id}/migrate/preview", response_class=HTMLResponse)
@_storage_locked(lambda args: [args["entity_id"], args["body"].target_entity_id])
def entity_migrate_preview(request: Request, entity_id: str, body: _EntityMigratePreviewBody) -> HTMLResponse:
    """Vorschau ohne Schreibvorgang (Migrations-Assistent, Schritt 2) — Typ-Prüfung
    blockiert hart (IncompatibleTypesError), ein Einheiten-Unterschied wird nur
    gemeldet. Dieselbe Sperre wie beim Ausführen: die Zeilenzahlen sollen zur
    tatsächlichen Übertragung passen, nicht zu einem zwischenzeitlich veränderten
    Stand."""
    source = _require_entity(entity_id)
    target = _require_entity(body.target_entity_id)
    if body.overlap_resolution not in entity_migration.OVERLAP_RESOLUTIONS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Umgang mit Überschneidungen"))
    plan = None
    error = None
    result_first_ts = None
    result_last_ts = None
    try:
        plan = entity_migration.plan_migration(
            DATA_DIR, index, entity_id, body.target_entity_id, TZ, factor=body.factor,
        )
        # Der Zeitraum, den die Ziel-Entität NACH der Übertragung hätte —
        # unabhängig von overlap_resolution, denn die überschreibt nur
        # Werte an bereits bestehenden Zeitstempeln, nie den insgesamt
        # abgedeckten Zeitraum.
        first_candidates = [ts for ts in (source["first_ts"], target["first_ts"]) if ts is not None]
        last_candidates = [ts for ts in (source["last_ts"], target["last_ts"]) if ts is not None]
        if first_candidates:
            result_first_ts = format_timestamp(min(first_candidates), TZ)
        if last_candidates:
            result_last_ts = format_timestamp(max(last_candidates), TZ)
    except ValueError as exc:
        error = str(exc)
    return templates.TemplateResponse(
        request,
        "_entity_migrate_preview.html",
        {
            "entity_id": entity_id,
            "target_entity_id": body.target_entity_id,
            "target_display_name": entity_display_name(
                body.target_entity_id, target["friendly_name"], target["custom_name"]
            ),
            "factor": body.factor,
            "overlap_resolution": body.overlap_resolution,
            "plan": plan,
            "error": error,
            "result_first_ts": result_first_ts,
            "result_last_ts": result_last_ts,
            "skipped_from": format_timestamp(plan.skipped_from_ts, TZ) if plan and plan.skipped_from_ts else None,
        },
    )


class _EntityMigrateExecuteBody(BaseModel):
    target_entity_id: str
    factor: float = 1.0
    post_action: str = "delete"
    overlap_resolution: str = "target"


@app.post("/entities/{entity_id}/migrate")
@_storage_locked(lambda args: [args["entity_id"], args["body"].target_entity_id])
def entity_migrate_execute(entity_id: str, body: _EntityMigrateExecuteBody) -> dict:
    """Führt die Migration aus (Migrations-Assistent, Schritt 3). post_action
    siehe entity_migration.POST_ACTIONS, overlap_resolution siehe
    entity_migration.OVERLAP_RESOLUTIONS."""
    _require_entity(entity_id)
    _require_entity(body.target_entity_id)
    if body.post_action not in entity_migration.POST_ACTIONS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Aktion für die Quelle"))
    if body.overlap_resolution not in entity_migration.OVERLAP_RESOLUTIONS:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Umgang mit Überschneidungen"))
    try:
        result = entity_migration.execute_migration(
            DATA_DIR, index, entity_id, body.target_entity_id, TZ,
            factor=body.factor, post_action=body.post_action, overlap_resolution=body.overlap_resolution,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _background.invalidate_retention_overview()
    return {
        "ok": True,
        "target_entity_id": result.target_entity_id,
        "rows_transferred": result.rows_transferred,
        "duplicate_rows": result.duplicate_rows,
        "overwritten_rows": result.overwritten_rows,
        "skipped_counter_rows": result.skipped_counter_rows,
        "post_action": result.post_action,
        "overlap_resolution": result.overlap_resolution,
        "repointed_dashboards": result.repointed_dashboards,
    }


# ---------------------------------------------------------------------------
# Charts-Bereich (Konzept "Offene Punkte": eigener Bereich zum Erstellen und
# "Ablegen" von Charts, inkl. Multi-Entitäts-Charts) — ein gespeichertes Chart
# ist eine gespeicherte Auswahl (Entitäten + Zeitraum), keine eingefrorenen
# Werte: beim Ansehen lädt es über /api/query-multi immer live neu, genau wie
# die Entität-eigene Chart-Seite oben. /charts/new und /charts/{id} teilen
# sich dieselbe Editor-Seite (chart_editor.html) — Anlegen und Bearbeiten
# unterscheiden sich nur darin, ob schon eine gespeicherte Konfiguration zum
# Vorbefüllen existiert.
# ---------------------------------------------------------------------------

_CHART_RANGE_OPTIONS = [
    ("hour", N_("Stunde")), ("day", N_("Tag")), ("week", N_("Woche")),
    ("month", N_("Monat")), ("year", N_("Jahr")), ("decade", N_("Dekade")),
]
_CHART_RESOLUTION_PRESETS = {"auto", "medium", "coarse", "full"}
_CHART_LEGEND_METRICS = {"last", "min", "max", "average", "sum"}
# "off" blendet die Legende ganz aus (ROADMAP 1.52). Die Größe ist je Chart leer
# (folgt der globalen Einstellung "Legendengröße") oder "normal"/"small".
_CHART_LEGEND_STYLES = {"chips", "table", "off"}
_CHART_LEGEND_SIZES = {"", "normal", "small"}
_GLOBAL_LEGEND_SIZES = {"normal", "small"}
# "Flach" (bisherige waagerechte Durchschnittslinie) oder "Gleitend" (neue
# Trendlinie über Linien-Serien) — verschachtelt unter "Durchschnittslinie",
# siehe chart_editor.js render()/movingAverage().
_CHART_AVERAGE_STYLES = {"flat", "rolling", "rolling_only"}
# "Aggregation" (Optionen-Menü, nur bei Darstellungsart "Donut" sichtbar) —
# welcher Einzelwert je Serie deren Anteil am Donut bildet, siehe
# chart_editor.js renderDonut().
_CHART_DONUT_AGGREGATIONS = {"sum", "average", "last"}

# Optionen-Menü der Entität-eigenen Chart-Seite (entity_detail.html) — im
# Gegensatz zum Chart-Editor (saved_charts, ein Feld pro Chart) hier zweistufig:
# ein globaler Default (Setting "entity_chart_defaults", Einstellungen →
# Darstellung) plus eine optionale, vollständige Übersteuerung pro Entität
# (entities.chart_options), siehe _resolve_entity_chart_options() unten.
_ENTITY_CHART_OPTION_DEFAULTS = {
    "continuous": False,
    "raw": False,
    "chart_type": "auto",
    "show_points": False,
    "show_values": False,
    "dynamic_y_axis": False,
    "chart_stats": True,
    # Bereiche mit zur Löschung markierten Werten als Band im Chart. Standard aus:
    # der Normalfall ist eine Entität ohne offene Markierungen, und ein
    # Schalter, der bei fast allen nichts bewirkt, gehört nicht in die
    # Voreinstellung. Wer bereinigt, schaltet ihn für diese Entität ein — oder
    # kommt über den Link aus der Purge-Vorschau, der ihn per ?marked=1 für
    # den Besuch mitbringt, ohne ihn zu speichern.
    "show_marked": False,
    # Waagerechte Linie beim Durchschnitt der gezeigten Punkte. Standard aus:
    # sie beantwortet eine Zusatzfrage ("wo liegt der Schnitt im Bild"), und ein
    # Chart, das ungefragt eine zweite Linie zeichnet, erklärt sich schlechter
    # als eines mit nur der Messkurve. Bewusst NICHT an legend_metrics gekoppelt:
    # die Legende nennt die Zahl, die Linie zeigt die Lage — das eine will man
    # oft ohne das andere.
    "average_line": False,
    "legend_metrics": ["last", "min", "max", "average", "sum"],
    "legend_style": "chips",
    "legend_size": "",
    "decimals": "auto",
    "area_fill": True,  # wie im Chart-Editor und auf Dashboard-Kacheln
    "average_style": "flat",
    # Zustands-Entitäten (ROADMAP 1.29): Wechsel-Protokoll unter dem
    # Zeitstrahl standardmäßig offen; ohne Wirkung bei allen anderen Typen.
    "state_log": True,
    "switch_metric": "",  # Schalter (1.74): Balken zeigen Dauer/Anzahl/Beides; leer = folgt dem Anzeigemodus der Entität
}
_ENTITY_CHART_DECIMALS = {"auto", "0", "1", "2", "3", "4"}
_ON_OFF_LABELS = {"1": N_("An"), "0": N_("Aus")}
_ENTITY_LEGEND_STYLE_LABELS = {"chips": N_("Chips"), "table": N_("Tabelle"), "off": N_("Aus")}
_LEGEND_SIZE_LABELS = {"normal": N_("Normal"), "small": N_("Klein")}
_ENTITY_LEGEND_METRIC_LABELS = {"last": N_("Aktuell"), "min": N_("Min"), "max": N_("Max"), "average": N_("Durchschnitt"), "sum": N_("Summe")}


def _validate_entity_chart_options(data: dict) -> None:
    if "chart_type" in data and data["chart_type"] not in ENTITY_CHART_TYPES:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Diagrammtyp"))
    if "legend_metrics" in data and not set(data["legend_metrics"]) <= _CHART_LEGEND_METRICS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Legenden-Kennzahl"))
    if "legend_style" in data and data["legend_style"] not in _CHART_LEGEND_STYLES:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Legenden-Stil"))
    if "legend_size" in data and data["legend_size"] not in _CHART_LEGEND_SIZES:
        raise HTTPException(status_code=400, detail=tr("Ungültige Legendengröße"))
    if "decimals" in data and data["decimals"] not in _ENTITY_CHART_DECIMALS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Nachkommastellen"))


def _get_entity_chart_defaults() -> dict:
    defaults = dict(_ENTITY_CHART_OPTION_DEFAULTS)
    raw = index.get_setting("entity_chart_defaults")
    if raw:
        try:
            stored = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            stored = {}
        for key in defaults:
            if key in stored:
                defaults[key] = stored[key]
    return defaults


def _update_entity_chart_default(key: str, value) -> None:
    current = _get_entity_chart_defaults()
    current[key] = value
    index.set_setting("entity_chart_defaults", json.dumps(current))


def _resolve_entity_chart_options(entity) -> dict:
    """Effektive Chart-Optionen einer Entität — globale Defaults, von den
    (vollständigen, siehe set_entity_chart_options()) Overrides der Entität
    übersteuert, sobald diese mindestens einmal geändert wurden."""
    options = _get_entity_chart_defaults()
    raw = entity["chart_options"] if entity is not None else None
    if raw:
        try:
            overrides = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            overrides = {}
        for key in options:
            if key in overrides:
                options[key] = overrides[key]
    return options


def _aggregation_types() -> dict[str, str]:
    return {row["entity_id"]: row["aggregation_type"] for row in index.list_entities()}


@app.get("/charts", response_class=HTMLResponse)
def charts_list(request: Request) -> HTMLResponse:
    charts = index.list_saved_charts()
    # Einmal alle Entitätstypen holen statt je Chart einzeln nachzuschlagen.
    aggregation_types = _aggregation_types()
    existing = entity_usage.existing_entity_ids(index)
    rows = [
        {
            "id": c["id"],
            "name": c["name"],
            "entity_count": len(c["entity_ids"]),
            "missing_ids": entity_usage.missing_entity_ids(c["entity_ids"], existing),
            "range_label": dict(_CHART_RANGE_OPTIONS).get(c["range_key"], c["range_key"]),
            "type_label": chart_type_label(c, aggregation_types),
            "type_key": chart_type_key(c, aggregation_types),
            # Nur für "Neueste/Älteste zuerst" im Browser (card-browser.js),
            # nicht zum Anzeigen — deshalb roh statt formatiert.
            "created_at": c["created_at"],
            "is_favorite": c["is_favorite"],
        }
        for c in charts
    ]
    return templates.TemplateResponse(request, "charts.html", {"rows": rows})


def _chart_editor_context(chart: dict | None, prefill: dict | None = None) -> dict:
    """prefill füllt ein NEUES (chart=None) Chart mit Startwerten vor, z. B. von
    "Als Chart speichern" auf der Entität-eigenen Chart-Seite (entity_detail.html)
    — übernimmt die dort gerade betrachtete Entität + Zeitraum-Einstellungen,
    damit nur noch ein Name vergeben und gespeichert werden muss. Ein
    bestehendes Chart (chart != None) ignoriert prefill immer, dessen eigene
    gespeicherte Werte haben Vorrang."""
    rows = index.list_entities()
    entity_options = [
        {
            "entity_id": row["entity_id"], "label": entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"]),
            "unit": row["unit"] or "",
            "aggregation_type": row["aggregation_type"], "is_favorite": bool(row["is_favorite"]),  # entityMultiPicker
        }
        for row in rows
    ]
    prefill = prefill or {}
    return {
        "chart_id": chart["id"] if chart else None,
        "chart_name": chart["name"] if chart else prefill.get("name", ""),
        "selected_entity_ids": chart["entity_ids"] if chart else prefill.get("entity_ids", []),
        "max_entities": MAX_CHART_ENTITIES,
        "range_key": chart["range_key"] if chart else prefill.get("range_key", "day"),
        "continuous": chart["continuous"] if chart else prefill.get("continuous", False),
        "resolution_preset": chart["resolution_preset"] if chart else prefill.get("resolution_preset", "auto"),
        "dynamic_y_axis": chart["dynamic_y_axis"] if chart else prefill.get("dynamic_y_axis", True),
        "chart_stats": chart["chart_stats"] if chart else prefill.get("chart_stats", True),
        "legend_metrics": chart["legend_metrics"] if chart else prefill.get("legend_metrics", ["sum"]),
        "legend_style": chart["legend_style"] if chart else prefill.get("legend_style", "chips"),
        "legend_size": chart["legend_size"] if chart else prefill.get("legend_size", ""),
        "legend_size_global": _current_legend_size(),
        "chart_type": effective_chart_type(chart, _aggregation_types()) if chart else prefill.get("chart_type", "auto"),
        "decimals": chart["decimals"] if chart else prefill.get("decimals", "auto"),
        "show_values": chart["show_values"] if chart else prefill.get("show_values", False),
        "average_line": chart["average_line"] if chart else prefill.get("average_line", False),
        "area_fill": chart["area_fill"] if chart else prefill.get("area_fill", True), "show_points": chart["show_points"] if chart else prefill.get("show_points", False),
        "raw": chart["raw"] if chart else prefill.get("raw", False),
        "stacked": chart["stacked"] if chart else False,
        "normalize": chart["normalize"] if chart else False,
        "average_style": chart["average_style"] if chart else prefill.get("average_style", "flat"),
        "horizontal": chart["horizontal"] if chart else False,
        "donut_aggregation": chart["donut_aggregation"] if chart else "sum",
        "period_anchor": chart["period_anchor"] if chart else prefill.get("period_anchor"),  # Start des Editors
        "entity_names": chart["entity_names"] if chart else {},
        "hidden_entity_ids": chart["hidden_entity_ids"] if chart else [],
        "entity_options": entity_options,
        **calendar_bounds(rows, TZ),
        "range_options": _CHART_RANGE_OPTIONS,
        "dashboard_usage": index.list_item_dashboards("chart", chart["id"]) if chart else [],
        "missing_ids": entity_usage.missing_entity_ids(chart["entity_ids"], entity_usage.existing_entity_ids(index)) if chart else [],
        # Vergleich: gespeichert am Chart (compare_settings), bei einem neuen Chart aus dem prefill.
        "compare": chart["compare_settings"].get("compare", False) if chart else prefill.get("compare", False),
        "compare_mode": chart["compare_settings"].get("mode", "previous") if chart else prefill.get("compare_mode", "previous"),
        "compare_settings": chart["compare_settings"] if chart else {},
        "heatmap_states": chart["heatmap_states"] if chart else prefill.get("heatmap_states", {}),
        "series_colors": chart["series_colors"] if chart else {},
        "stack_groups": chart["stack_groups"] if chart else {},
        "series_style": chart["series_style"] if chart else {},
        "thresholds": chart["thresholds"] if chart else {},
        "chart_areas": chart["chart_areas"] if chart else {},
    }


@app.get("/charts/new", response_class=HTMLResponse)
def charts_new(
    request: Request,
    entity_id: str | None = None,
    name: str | None = None,
    range: str = Query("day", alias="range"),
    continuous: bool = False,
    resolution_preset: str = "auto",
    compare: bool = False,
    compare_mode: str = "previous",
    anchor: str | None = None,
) -> HTMLResponse:
    prefill = None
    if entity_id:
        try:
            entity_id = validate_entity_id(entity_id)
        except ValueError:
            entity_id = None
    if entity_id:
        prefill = {
            "entity_ids": [entity_id],
            "name": (name or "").strip(),
            "range_key": range if range in dict(_CHART_RANGE_OPTIONS) else "day",
            "continuous": continuous,
            "resolution_preset": resolution_preset if resolution_preset in _CHART_RESOLUTION_PRESETS else "auto",
            "compare": compare,
            "compare_mode": compare_mode if compare_mode in ("previous", "year") else "previous",
            "period_anchor": period_anchor_or_400(anchor),
        }
        prefill |= editor_display_prefill(
            request.query_params, _CHART_LEGEND_METRICS, _CHART_LEGEND_STYLES, _ENTITY_CHART_DECIMALS)
    return templates.TemplateResponse(request, "chart_editor.html", _chart_editor_context(None, prefill))


class _SaveChartBody(BaseModel):
    name: str
    entity_ids: list[EntityId]
    range_key: str
    continuous: bool = False
    entity_names: dict[str, str] = {}
    hidden_entity_ids: list[EntityId] = []
    resolution_preset: str = "auto"
    dynamic_y_axis: bool = True
    chart_stats: bool = True
    legend_metrics: list[str] = ["sum"]
    legend_style: str = "chips"
    legend_size: str = ""
    chart_type: str = "auto"
    decimals: str = "auto"
    show_values: bool = False
    average_line: bool = False
    area_fill: bool = True
    show_points: bool = False
    raw: bool = False
    stacked: bool = False
    normalize: bool = False
    average_style: str = "flat"
    horizontal: bool = False
    donut_aggregation: str = "sum"
    period_anchor: str | None = None  # fester Zeitraum, siehe chart_period.py
    compare_settings: dict = {}  # Vergleich, siehe chart_period.py
    heatmap_states: dict[str, str] = {}  # gezeichneter Zustand je Entität der Heatmap
    series_colors: dict[str, str] = {}  # eigene Serienfarbe, siehe series_colors_clean()
    stack_groups: dict = {}  # Stapel und Zuordnung, siehe stack_groups_clean()
    series_style: dict = {}  # Darstellung je Serie, siehe series_style_clean()
    thresholds: dict = {}  # Schwellen je Serie, siehe thresholds_clean()
    chart_areas: dict = {}  # Bereiche und Zuordnung, siehe chart_areas_clean()


def _hidden_for(body: _SaveChartBody) -> list[str]:
    """Ausgeblendete Serien, auf die tatsächlich ausgewählten begrenzt.

    Der Editor filtert schon beim Absenden, hier noch einmal: eine ID, die
    nicht in entity_ids steht, hätte im Chart keine Entsprechung und würde
    stumm mitgespeichert, bis sie irgendwann wieder auftaucht."""
    erlaubt = set(body.entity_ids)
    return [eid for eid in body.hidden_entity_ids if eid in erlaubt]


def _validate_chart_body(body: _SaveChartBody) -> None:
    """Gemeinsame Prüfung für Anlegen und Ändern (Code-Review B-N19)."""
    if not body.name.strip():
        raise HTTPException(status_code=400, detail=tr("Bitte einen Namen für das Chart angeben"))
    if not body.entity_ids:
        raise HTTPException(status_code=400, detail=tr("Bitte mindestens eine Entität auswählen"))
    if len(body.entity_ids) > MAX_CHART_ENTITIES:
        raise HTTPException(
            status_code=400,
            detail=tr("Maximal {max} Entitäten pro Chart.", max=MAX_CHART_ENTITIES),
        )
    if body.range_key not in dict(_CHART_RANGE_OPTIONS):
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))
    if body.resolution_preset not in _CHART_RESOLUTION_PRESETS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Chart-Auflösung"))
    if not set(body.legend_metrics) <= _CHART_LEGEND_METRICS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Legenden-Kennzahl"))
    if body.legend_style not in _CHART_LEGEND_STYLES:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Legenden-Stil"))
    if body.legend_size not in _CHART_LEGEND_SIZES:
        raise HTTPException(status_code=400, detail=tr("Ungültige Legendengröße"))
    if body.chart_type not in CHART_EDITOR_CHART_TYPES:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Diagrammtyp"))
    if body.decimals not in _ENTITY_CHART_DECIMALS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Nachkommastellen"))
    if body.average_style not in _CHART_AVERAGE_STYLES:
        raise HTTPException(status_code=400, detail=tr("Ungültige Durchschnittslinien-Darstellung"))
    if body.donut_aggregation not in _CHART_DONUT_AGGREGATIONS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Donut-Aggregation"))
    if problem := chart_areas_problem(body.model_dump(), _aggregation_types()):
        raise HTTPException(status_code=400, detail=problem)


@app.post("/charts")
def charts_create(body: _SaveChartBody) -> dict:
    _validate_chart_body(body)
    entity_names = {k: v.strip() for k, v in body.entity_names.items() if v.strip()}
    chart_id = index.create_saved_chart(
        body.name.strip(), body.entity_ids, body.range_key, body.continuous,
        entity_names, hidden_entity_ids=_hidden_for(body),
        resolution_preset=body.resolution_preset, dynamic_y_axis=body.dynamic_y_axis,
        chart_stats=body.chart_stats, legend_metrics=body.legend_metrics,
        legend_style=body.legend_style, legend_size=body.legend_size, chart_type=body.chart_type,
        decimals=body.decimals, show_values=body.show_values,
        average_line=body.average_line, area_fill=body.area_fill, show_points=body.show_points, raw=body.raw,
        stacked=body.stacked, normalize=body.normalize, average_style=body.average_style,
        horizontal=body.horizontal, donut_aggregation=body.donut_aggregation,
        period_anchor=period_anchor_or_400(body.period_anchor), compare_settings=compare_settings_or_400(body.compare_settings),
        heatmap_states=heatmap_states_clean(body.heatmap_states, body.entity_ids),
        series_colors=series_colors_clean(body.series_colors, body.entity_ids),
        stack_groups=stack_groups_clean(body.stack_groups, body.entity_ids),
        series_style=series_style_clean(body.series_style, body.entity_ids, _aggregation_types()),
        thresholds=thresholds_clean(body.thresholds, body.entity_ids, _aggregation_types()),
        chart_areas=chart_areas_clean(body.chart_areas, body.entity_ids, drop_empty=True),
    )
    return {"id": chart_id}


@app.get("/charts/{chart_id}", response_class=HTMLResponse)
def charts_view(request: Request, chart_id: int, from_dashboard: str | None = None) -> HTMLResponse:
    chart = index.get_saved_chart(chart_id)
    if chart is None:
        raise HTTPException(status_code=404, detail=tr("Chart nicht gefunden"))
    return templates.TemplateResponse(
        request, "chart_editor.html",
        {**_chart_editor_context(chart), "back_dashboard": _back_dashboard(from_dashboard)},
    )


@app.post("/charts/{chart_id}")
def charts_update(chart_id: int, body: _SaveChartBody) -> dict:
    if index.get_saved_chart(chart_id) is None:
        raise HTTPException(status_code=404, detail=tr("Chart nicht gefunden"))
    _validate_chart_body(body)
    entity_names = {k: v.strip() for k, v in body.entity_names.items() if v.strip()}
    index.update_saved_chart(
        chart_id, body.name.strip(), body.entity_ids, body.range_key,
        body.continuous, entity_names, hidden_entity_ids=_hidden_for(body),
        resolution_preset=body.resolution_preset,
        dynamic_y_axis=body.dynamic_y_axis, chart_stats=body.chart_stats, legend_metrics=body.legend_metrics,
        legend_style=body.legend_style, legend_size=body.legend_size, chart_type=body.chart_type,
        decimals=body.decimals, show_values=body.show_values,
        average_line=body.average_line, area_fill=body.area_fill, show_points=body.show_points, raw=body.raw,
        stacked=body.stacked, normalize=body.normalize, average_style=body.average_style,
        horizontal=body.horizontal, donut_aggregation=body.donut_aggregation,
        period_anchor=period_anchor_or_400(body.period_anchor), compare_settings=compare_settings_or_400(body.compare_settings),
        heatmap_states=heatmap_states_clean(body.heatmap_states, body.entity_ids),
        series_colors=series_colors_clean(body.series_colors, body.entity_ids),
        stack_groups=stack_groups_clean(body.stack_groups, body.entity_ids),
        series_style=series_style_clean(body.series_style, body.entity_ids, _aggregation_types()),
        thresholds=thresholds_clean(body.thresholds, body.entity_ids, _aggregation_types()),
        chart_areas=chart_areas_clean(body.chart_areas, body.entity_ids, drop_empty=True),
    )
    return {"id": chart_id}


@app.post("/charts/{chart_id}/delete")
def charts_delete(chart_id: int) -> dict:
    index.delete_saved_chart(chart_id)
    return {"ok": True}


@app.post("/charts/{chart_id}/favorite")
def charts_favorite_toggle(chart_id: int) -> dict:
    chart = index.get_saved_chart(chart_id)
    if chart is None:
        raise HTTPException(status_code=404, detail=tr("Chart nicht gefunden"))
    new_state = not chart["is_favorite"]
    index.set_chart_favorite(chart_id, new_state)
    return {"is_favorite": new_state}


@app.post("/charts/{chart_id}/duplicate")
def charts_duplicate(chart_id: int) -> dict:
    """Kopie bleibt bewusst unfavorisiert (create_saved_chart() setzt keinen
    is_favorite-Wert) — sonst gäbe es nach dem Duplizieren eines Favoriten
    zwei inhaltsgleiche favorisierte Karten."""
    chart = index.get_saved_chart(chart_id)
    if chart is None:
        raise HTTPException(status_code=404, detail=tr("Chart nicht gefunden"))
    new_id = index.create_saved_chart(
        index.copy_name_for("saved_charts", chart["name"]),
        chart["entity_ids"], chart["range_key"], chart["continuous"],
        chart["entity_names"], hidden_entity_ids=chart["hidden_entity_ids"],
        resolution_preset=chart["resolution_preset"],
        dynamic_y_axis=chart["dynamic_y_axis"],
        chart_stats=chart["chart_stats"], legend_metrics=chart["legend_metrics"],
        legend_style=chart["legend_style"], legend_size=chart["legend_size"], chart_type=chart["chart_type"],
        decimals=chart["decimals"], show_values=chart["show_values"],
        average_line=chart["average_line"], area_fill=chart["area_fill"], show_points=chart["show_points"], raw=chart["raw"],
        stacked=chart["stacked"], normalize=chart["normalize"], average_style=chart["average_style"],
        horizontal=chart["horizontal"], donut_aggregation=chart["donut_aggregation"],
        period_anchor=chart["period_anchor"], compare_settings=chart["compare_settings"],
        heatmap_states=chart["heatmap_states"], series_colors=chart["series_colors"],
        stack_groups=chart["stack_groups"], series_style=chart["series_style"],
        thresholds=chart["thresholds"], chart_areas=chart["chart_areas"],
    )
    return {"id": new_id}


def _dashboard_tiles_context(dashboard_id: int, auto_open_pin_id: int | None = None) -> dict:
    return dashboard_tiles.tiles_context(index, TZ, dashboard_id, auto_open_pin_id)


def _require_dashboard_unlocked(dashboard_id: int) -> None:
    """Lehnt Layout-ändernde Aktionen (Pin/Unpin/Resize/Reorder) auf einem
    fixierten Dashboard serverseitig ab — nicht nur die Bedienelemente
    ausblenden, sonst könnte ein offener alter Tab oder ein direkter
    API-Aufruf die Sperre umgehen. 423 (Locked) statt 403/409, weil das
    genau diesen Fall beschreibt: die Ressource existiert und der Aufrufer
    ist berechtigt, ist aber aktiv gesperrt."""
    dashboard = index.get_dashboard(dashboard_id)
    if dashboard is not None and dashboard["locked"]:
        raise HTTPException(status_code=423, detail=tr("Dashboard ist fixiert — Layout-Änderungen sind gesperrt"))


def _back_dashboard(from_dashboard: str | None) -> dict | None:
    """Rücklink zum Dashboard, von dem aus eine Kachel geöffnet wurde (?from_dashboard=…).

    Serverseitig statt über document.referrer (dynamic-back-link.js): unter HA-Ingress fehlt der
    Referrer oft, dann fehlte der Rückweg zum Dashboard ganz. Gültig ist nur eine vorhandene
    Dashboard-ID; alles andere (fremde Werte, gelöschtes Dashboard) ergibt keinen Link, nie einen Fehler.
    Das Standard-Dashboard führt zur Übersichtsseite, die es als Startseite zeigt."""
    if not from_dashboard or not from_dashboard.isdigit():
        return None
    dashboard = index.get_dashboard(int(from_dashboard))
    if dashboard is None:
        return None
    if dashboard["is_default"]:
        return {"path": "/uebersicht", "label": tr("← zurück zur Übersicht")}
    return {
        "path": f"/dashboards/{dashboard['id']}",
        "label": tr("← zurück zum Dashboard „{name}“", name=dashboard["name"]),
    }


def _get_dashboard_or_404(dashboard_id: int) -> dict:
    dashboard = index.get_dashboard(dashboard_id)
    if dashboard is None:
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    return dashboard


# -- Sektionen: Formular-POSTs statt JSON-Body, damit der "+ Sektion"-Reiter
# in _dashboard_tiles.html ein normales <form hx-post=…> bleiben kann wie die
# übrigen Picker-Einträge dort — kein zusätzlicher JS-Mechanismus nötig.
@app.post("/dashboard/section/add", response_class=HTMLResponse)
def dashboard_section_add(request: Request, dashboard_id: int = Form(1), name: str = Form(...)) -> HTMLResponse:
    _get_dashboard_or_404(dashboard_id)
    _require_dashboard_unlocked(dashboard_id)
    name = name.strip()
    if not name:
        raise HTTPException(status_code=422, detail=tr("Name darf nicht leer sein"))
    index.add_dashboard_section(dashboard_id, name)
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


@app.post("/dashboard/section/{section_id}/rename", response_class=HTMLResponse)
def dashboard_section_rename(
    request: Request, section_id: int, dashboard_id: int = Form(1), name: str = Form(...)
) -> HTMLResponse:
    _get_dashboard_or_404(dashboard_id)
    _require_dashboard_unlocked(dashboard_id)
    name = name.strip()
    if not name:
        raise HTTPException(status_code=422, detail=tr("Name darf nicht leer sein"))
    if not index.rename_dashboard_section(dashboard_id, section_id, name):
        raise HTTPException(status_code=404, detail=tr("Sektion nicht gefunden"))
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


@app.post("/dashboard/section/{section_id}/remove", response_class=HTMLResponse)
def dashboard_section_remove(request: Request, section_id: int, dashboard_id: int = 1) -> HTMLResponse:
    """Löst die Sektion auf — die Kacheln bleiben erhalten, siehe
    index.remove_dashboard_section()."""
    _get_dashboard_or_404(dashboard_id)
    _require_dashboard_unlocked(dashboard_id)
    index.remove_dashboard_section(dashboard_id, section_id)
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


@app.post("/charts/{chart_id}/pin", response_class=HTMLResponse)
def charts_pin(request: Request, chart_id: int, dashboard_id: int = 1) -> HTMLResponse:
    if index.get_saved_chart(chart_id) is None:
        raise HTTPException(status_code=404, detail=tr("Chart nicht gefunden"))
    _get_dashboard_or_404(dashboard_id)
    _require_dashboard_unlocked(dashboard_id)
    index.pin_item_to_dashboard(dashboard_id, "chart", chart_id)
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


@app.post("/charts/{chart_id}/unpin", response_class=HTMLResponse)
def charts_unpin(request: Request, chart_id: int, dashboard_id: int = 1) -> HTMLResponse:
    _require_dashboard_unlocked(dashboard_id)
    index.unpin_item_from_dashboard(dashboard_id, "chart", chart_id)
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


class _DashboardPinRef(BaseModel):
    item_type: str
    item_id: int
    item_entity_id: str | None = None


class _ReorderDashboardBody(BaseModel):
    dashboard_id: int = 1
    pins: list[_DashboardPinRef]


class _ResizeDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    item_type: str
    item_id: int
    # Obergrenzen des größten Falls (8 Spalten präzise bei 4 Kacheln pro Zeile) — die vom Dashboard
    # abhängigen Grenzen prüft index.set_dashboard_pin_size() (dashboard_grid.size_limits()).
    grid_cols: int = Field(ge=1, le=8)
    grid_rows: int = Field(ge=1, le=6)


@app.post("/dashboard/reorder")
def dashboard_reorder(body: _ReorderDashboardBody) -> dict:
    """Persistiert die per Drag&Drop auf einer Dashboard-Seite geänderte
    Kachel-Reihenfolge — das Frontend hat die Kacheln zu diesem Zeitpunkt
    schon live im DOM umsortiert (dashboard-tiles.js), dieser Aufruf schreibt
    das nur noch fest, ohne selbst ein neues Fragment zurückzugeben. Ein
    eigener Pfad statt "/charts/reorder"/"/tables/reorder", weil eine
    Kachel-Reihenfolge Charts UND Tabellen gemischt enthalten kann."""
    _require_dashboard_unlocked(body.dashboard_id)
    index.reorder_dashboard_pins(body.dashboard_id, [(p.item_type, p.item_id, p.item_entity_id) for p in body.pins])
    return {"ok": True}


@app.post("/dashboard/size")
def dashboard_size(body: _ResizeDashboardTileBody) -> dict:
    if body.item_type not in {"chart", "table"}:
        raise HTTPException(status_code=422, detail=tr("Ungültiger Dashboard-Kacheltyp"))
    _require_dashboard_unlocked(body.dashboard_id)
    dashboard = index.get_dashboard(body.dashboard_id)
    max_cols, max_rows = dashboard_grid.size_limits(dashboard)
    try:
        updated = index.set_dashboard_pin_size(
            body.dashboard_id, body.item_type, body.item_id, body.grid_cols, body.grid_rows, max_cols=max_cols, max_rows=max_rows
        )
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    if not updated:
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    return {"ok": True, "grid_cols": body.grid_cols, "grid_rows": body.grid_rows}


class _LegendDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    item_type: str
    item_id: int
    show_legend: bool


@app.post("/dashboard/legend")
def dashboard_legend(body: _LegendDashboardTileBody) -> dict:
    if body.item_type != "chart":
        raise HTTPException(status_code=422, detail=tr("Legende ist nur für Charts verfügbar"))
    _require_dashboard_unlocked(body.dashboard_id)
    if not index.set_dashboard_pin_legend(
        body.dashboard_id, body.item_type, body.item_id, body.show_legend
    ):
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    return {"ok": True, "show_legend": body.show_legend}


# -- Werte-Kacheln (item_type='entity'): eine Entität direkt anheften, ohne
# zuerst ein Chart/eine Tabelle anzulegen (Konzept-Erweiterung). Eigene Routen
# statt die obigen chart/table-Endpunkte zu erweitern, weil neu Angeheftetes
# über eine entity_id (TEXT) statt einer Integer-item_id identifiziert wird
# — bestehende Kacheln danach aber über pin_id (dieselbe item_id-Spalte wie
# bei Chart/Tabelle, siehe pin_entity_to_dashboard() in index.py), damit
# dieselbe Entität mehrfach mit unterschiedlichen Einstellungen angeheftet
# werden kann, ohne dass eine Änderung mehrere Kacheln träfe. -------------

@app.post("/dashboard/pin-entity/{entity_id}", response_class=HTMLResponse)
def dashboard_pin_entity(request: Request, entity_id: str, dashboard_id: int = 1) -> HTMLResponse:
    _require_entity(entity_id)
    _get_dashboard_or_404(dashboard_id)
    _require_dashboard_unlocked(dashboard_id)
    new_pin_id = index.pin_entity_to_dashboard(dashboard_id, entity_id)
    return templates.TemplateResponse(
        request, "_dashboard_tiles.html",
        _dashboard_tiles_context(dashboard_id, auto_open_pin_id=new_pin_id),
    )


@app.post("/dashboard/entity/{pin_id}", response_class=HTMLResponse)
async def dashboard_entity_change(
    request: Request, pin_id: int, dashboard_id: int = 1
) -> HTMLResponse:
    form = await request.form()

    def apply():
        _require_dashboard_unlocked(dashboard_id)
        new_entity_id = str(form.get("new_entity_id", "")).strip()
        _require_entity(new_entity_id)
        if not index.set_dashboard_entity_pin_entity(dashboard_id, pin_id, new_entity_id):
            raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
        return templates.TemplateResponse(
            request, "_dashboard_tiles.html",
            _dashboard_tiles_context(dashboard_id, auto_open_pin_id=pin_id),
        )

    return await run_in_threadpool(apply)


@app.post("/dashboard/pin-cleanup", response_class=HTMLResponse)
def dashboard_pin_cleanup(request: Request, dashboard_id: int = 1) -> HTMLResponse:
    _get_dashboard_or_404(dashboard_id)
    _require_dashboard_unlocked(dashboard_id)
    index.pin_cleanup_to_dashboard(dashboard_id)
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


@app.post("/dashboard/unpin-cleanup/{pin_id}", response_class=HTMLResponse)
def dashboard_unpin_cleanup(request: Request, pin_id: int, dashboard_id: int = 1) -> HTMLResponse:
    _require_dashboard_unlocked(dashboard_id)
    index.unpin_item_from_dashboard(dashboard_id, "cleanup", pin_id)
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


@app.post("/dashboard/unpin-entity/{pin_id}", response_class=HTMLResponse)
def dashboard_unpin_entity(request: Request, pin_id: int, dashboard_id: int = 1) -> HTMLResponse:
    _require_dashboard_unlocked(dashboard_id)
    index.unpin_entity_from_dashboard(dashboard_id, pin_id)
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


@app.get("/dashboard/transfer-targets")
def dashboard_transfer_targets() -> dict:
    """Für den Zieldialog „Kopieren/Verschieben nach …“ einer Werte-Kachel: alle Dashboards mit Belegung,
    Sperre und ihren Sektionen (nur Werte-Kachel-Ziele; Sektionen zählen nicht zum Limit)."""
    targets = []
    for dash in index.list_dashboards():
        pins = index.list_dashboard_pins(dash["id"])
        targets.append({
            "id": dash["id"],
            "name": dash["name"],
            "locked": bool(dash["locked"]),
            "used": sum(1 for p in pins if p["item_type"] != "section"),
            "sections": [{"id": p["id"], "title": p["title"] or ""} for p in pins if p["item_type"] == "section"],
        })
    return {"limit": index.DASHBOARD_TILE_LIMIT, "targets": targets}


@app.post("/dashboard/entity/{pin_id}/transfer", response_class=HTMLResponse)
async def dashboard_entity_transfer(request: Request, pin_id: int, dashboard_id: int = 1) -> HTMLResponse:
    form = await request.form()

    def apply():
        try:
            target_id = int(form.get("target_dashboard_id", ""))
            section_raw = str(form.get("section_id", "")).strip()
            section_id = int(section_raw) if section_raw else None
        except ValueError as err:
            raise HTTPException(status_code=422, detail=tr("Ungültige Angaben")) from err
        move = form.get("mode") == "move"
        try:
            index.transfer_entity_pin(dashboard_id, pin_id, target_id, section_id, move)
        except LookupError as err:
            # Ziel-Dashboard oder -Sektion kann inzwischen (etwa in einem anderen Tab) gelöscht sein.
            detail = tr("Ziel nicht gefunden — bitte Dialog neu öffnen") if "target" in str(err) else tr("Dashboard-Kachel nicht gefunden")
            raise HTTPException(status_code=404, detail=detail) from err
        except PermissionError as err:
            raise HTTPException(status_code=423, detail=tr("Dashboard ist fixiert — Layout-Änderungen sind gesperrt")) from err
        except OverflowError as err:
            raise HTTPException(
                status_code=409,
                detail=tr("Das Ziel-Dashboard ist voll ({limit} Kacheln).", limit=index.DASHBOARD_TILE_LIMIT),
            ) from err
        target = index.get_dashboard(target_id)
        response = templates.TemplateResponse(
            request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id)
        )
        response.headers["HX-Trigger"] = json.dumps(
            {"tileTransferred": {"move": move, "target_id": target_id, "target_name": target["name"]}}
        )
        return response

    return await run_in_threadpool(apply)


class _ResizeDashboardEntityTileBody(BaseModel):
    dashboard_id: int = 1
    pin_id: int
    grid_cols: int = Field(ge=1, le=8)
    grid_rows: int = Field(ge=1, le=6)


@app.post("/dashboard/entity-size")
def dashboard_entity_size(body: _ResizeDashboardEntityTileBody) -> dict:
    _require_dashboard_unlocked(body.dashboard_id)
    dashboard = index.get_dashboard(body.dashboard_id)
    max_cols, max_rows = dashboard_grid.size_limits(dashboard)
    try:
        updated = index.set_dashboard_entity_pin_size(
            body.dashboard_id, body.pin_id, body.grid_cols, body.grid_rows, max_cols=max_cols, max_rows=max_rows
        )
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    if not updated:
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    return {"ok": True, "grid_cols": body.grid_cols, "grid_rows": body.grid_rows}


class _SparklineDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    pin_id: int
    show_sparkline: bool


@app.post("/dashboard/sparkline")
def dashboard_sparkline(body: _SparklineDashboardTileBody) -> dict:
    _require_dashboard_unlocked(body.dashboard_id)
    if not index.set_dashboard_entity_pin_sparkline(body.dashboard_id, body.pin_id, body.show_sparkline):
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    return {"ok": True, "show_sparkline": body.show_sparkline}


class _SparklineResolutionDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    pin_id: int
    resolution: str


@app.post("/dashboard/sparkline-resolution")
def dashboard_sparkline_resolution(body: _SparklineResolutionDashboardTileBody) -> dict:
    _require_dashboard_unlocked(body.dashboard_id)
    try:
        updated = index.set_dashboard_entity_pin_sparkline_resolution(
            body.dashboard_id, body.pin_id, body.resolution
        )
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    if not updated:
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    return {"ok": True, "resolution": body.resolution}


class _ShowAgeDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    pin_id: int
    show_age: bool


@app.post("/dashboard/entity-show-age")
def dashboard_entity_show_age(body: _ShowAgeDashboardTileBody) -> dict:
    _require_dashboard_unlocked(body.dashboard_id)
    if not index.set_dashboard_entity_pin_show_age(body.dashboard_id, body.pin_id, body.show_age):
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    return {"ok": True, "show_age": body.show_age}


class _StateViewDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    pin_id: int
    state_view: str


@app.post("/dashboard/entity-state-view")
def dashboard_entity_state_view(body: _StateViewDashboardTileBody) -> dict:
    """Darstellung einer Zustands-Kachel: Streifen oder Donut (ROADMAP 1.29)."""
    _require_dashboard_unlocked(body.dashboard_id)
    try:
        updated = index.set_dashboard_entity_pin_state_view(body.dashboard_id, body.pin_id, body.state_view)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    if not updated:
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    return {"ok": True, "state_view": body.state_view}


class _StaleModeDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    pin_id: int
    stale_mode: str


@app.post("/dashboard/entity-stale-mode")
def dashboard_entity_stale_mode(body: _StaleModeDashboardTileBody) -> dict:
    _require_dashboard_unlocked(body.dashboard_id)
    try:
        updated = index.set_dashboard_entity_pin_stale_mode(body.dashboard_id, body.pin_id, body.stale_mode)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    if not updated:
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    thresholds = stale_thresholds(body.stale_mode)
    return {
        "ok": True, "stale_mode": body.stale_mode,
        "stale_warn_after": thresholds[0] if thresholds else "",
        "stale_stale_after": thresholds[1] if thresholds else "",
    }


class _ShowPeriodDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    pin_id: int
    show_period: bool


def _get_dashboard_entity_pin(dashboard_id: int, pin_id: int) -> dict | None:
    """Eine einzelne Werte-Kachel per Pin-ID (statt entity_id, die seit dem
    Mehrfach-Anheften-Feature auf mehrere Kacheln zutreffen kann) — gemeinsam
    von den beiden Endpunkten genutzt, die nach dem Speichern den vollen
    Kachel-Kontext zurückgeben."""
    return next(
        (p for p in index.list_dashboard_pins(dashboard_id)
         if p["item_type"] == "entity" and p["item_id"] == pin_id),
        None,
    )


@app.post("/dashboard/entity-show-period")
def dashboard_entity_show_period(body: _ShowPeriodDashboardTileBody) -> dict:
    _require_dashboard_unlocked(body.dashboard_id)
    if not index.set_dashboard_entity_pin_show_period(body.dashboard_id, body.pin_id, body.show_period):
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    # Voller Kachel-Kontext statt nur {"show_period": ...} zurück: anders als
    # show_age (rein additiv, eigenes <span>) wirkt show_period auf dieselbe
    # Stelle wie Zeitraum/Hauptwert/Kennzahlen-Zeile (Kennzahlen-Zeile ODER
    # Wert-Bereich, siehe _tile_metric_context()) — der Browser kann das
    # deshalb mit derselben uebernehmen(ctx)-Logik anwenden wie
    # /dashboard/entity-metrics, statt eine dritte Variante zu bauen.
    pin = _get_dashboard_entity_pin(body.dashboard_id, body.pin_id)
    if pin is None:
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    entity = index.get_entity(pin["item_entity_id"])
    return {
        "ok": True,
        **_tile_metric_context(pin, entity["aggregation_type"] if entity else None),
    }


class _DecimalsDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    pin_id: int
    decimals: str


@app.post("/dashboard/entity-decimals")
def dashboard_entity_decimals(body: _DecimalsDashboardTileBody) -> dict:
    _require_dashboard_unlocked(body.dashboard_id)
    try:
        updated = index.set_dashboard_entity_pin_decimals(body.dashboard_id, body.pin_id, body.decimals)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    if not updated:
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    return {"ok": True, "decimals": body.decimals}


class _TitleDashboardTileBody(BaseModel):
    dashboard_id: int = 1
    pin_id: int
    title: str = ""


@app.post("/dashboard/entity-title")
def dashboard_entity_title(body: _TitleDashboardTileBody) -> dict:
    _require_dashboard_unlocked(body.dashboard_id)
    title = body.title.strip()
    if not index.set_dashboard_entity_pin_title(body.dashboard_id, body.pin_id, title or None):
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    return {"ok": True, "title": title}


class _MetricsDashboardTileBody(BaseModel):
    """Zeitraum und Kennzahlen einer Werte-Kachel.

    Alle vier Felder optional, None heißt "unverändert lassen" — anders als
    bei den übrigen Kachel-Einstellungen bewusst EIN Endpunkt für vier Werte:
    sie hängen voneinander ab (der Hauptwert fällt aus der Kennzahlen-Zeile
    heraus, ein Entitätswechsel kann eine Kennzahl unanwendbar machen), und
    getrennte Endpunkte bräuchten dafür zwei Runden.
    """

    dashboard_id: int = 1
    pin_id: int
    range_key: str | None = None
    continuous: bool | None = None
    primary_metric: str | None = None
    stats_metrics: list[str] | None = None


@app.post("/dashboard/entity-metrics")
def dashboard_entity_metrics(body: _MetricsDashboardTileBody) -> dict:
    _require_dashboard_unlocked(body.dashboard_id)
    try:
        geaendert = index.set_dashboard_entity_pin_metrics(
            body.dashboard_id,
            body.pin_id,
            range_key=body.range_key,
            continuous=body.continuous,
            primary_metric=body.primary_metric,
            stats_metrics=body.stats_metrics,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not geaendert:
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    pin = _get_dashboard_entity_pin(body.dashboard_id, body.pin_id)
    if pin is None:
        raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
    entity = index.get_entity(pin["item_entity_id"])
    # Den fertigen Anzeigezustand zurückgeben statt nur "ok": der Browser muss
    # das Zeitraum-Etikett und die um Hauptwert und Entitätstyp bereinigte
    # Kennzahlen-Liste sonst selbst nachbilden — genau die Regeln, die hier
    # schon stehen.
    return {
        "ok": True,
        **_tile_metric_context(pin, entity["aggregation_type"] if entity else None),
    }


# -- Dashboards (Konzept "Dashboards"-Menüpunkt: mehrere, unabhängige
# Dashboards zusätzlich zur festen Übersichtsseite "/", siehe dashboards-
# Tabelle in storage/index.py). ---------------------------------------------

class _DashboardCreateBody(BaseModel):
    name: str


class _DashboardRenameBody(BaseModel):
    name: str


@app.get("/dashboards", response_class=HTMLResponse)
def dashboards_list(request: Request) -> HTMLResponse:
    dashboards = index.list_dashboards()
    pin_counts = {d["id"]: index.count_dashboard_pins(d["id"]) for d in dashboards}
    return templates.TemplateResponse(
        request, "dashboards.html", {
            "dashboards": dashboards,
            "pin_counts": pin_counts,
            # Für die feste Energiedashboard-Kachel (kein echtes Dashboard,
            # siehe energiedashboard_routes.py) — "enabled" kommt bereits
            # global aus _nav_dashboards_context, "configured" nur hier.
            "energiedashboard_configured": is_energiedashboard_configured(index),
            "energiedashboard_role_count": energiedashboard_role_count(index),
            # Wie beim Energiedashboard: "enabled" kommt global aus _nav_dashboards_context.
            "wetter_configured": is_wetter_configured(index),
            "wetter_role_count": wetter_role_count(index),
            "meter_count": len(meter_reading_page.load_config(index)["meters"]),
            # Für das Startseiten-Symbol an der Energiedashboard-Kachel unten
            # (STARTSEITE_LABELS oben) — Default "uebersicht" spiegelt
            # dieselbe Rückfallregel wie überall sonst, wo diese Einstellung
            # gelesen wird.
            "startseite": index.get_setting("startseite", "uebersicht"),
        }
    )


@app.post("/dashboards")
def dashboards_create(body: _DashboardCreateBody) -> dict:
    # Ohne Eingabe einen freien Vorgabenamen wählen ("Neues Dashboard 2", …)
    # statt an der Eindeutigkeitsprüfung zu scheitern — der Nutzer hat hier
    # ja gerade KEINEN Namen genannt, den man ihm zurückweisen könnte.
    name = body.name.strip() or index.free_name_for("dashboards", tr("Neues Dashboard"))
    dashboard_id = index.create_dashboard(name)
    return {"id": dashboard_id, "name": name}


@app.get("/dashboards/new", response_class=HTMLResponse)
def dashboards_new(request: Request) -> HTMLResponse:
    # Muss VOR "/dashboards/{dashboard_id}" registriert sein, sonst würde
    # dieser Pfad zuerst dort landen und an der int-Konvertierung von "new"
    # scheitern (siehe dasselbe Muster bei /charts/new vor /charts/{chart_id}).
    return templates.TemplateResponse(request, "dashboard_editor.html", {"dashboard": None})


def _dashboard_editor_context(dashboard: dict) -> dict:
    """Beim Standard-Dashboard kommen die Optionen der Übersichtsseite dazu (früher unter Einstellungen → Darstellung)."""
    context = {"dashboard": dashboard, **dashboard_links.editor_context(index, dashboard)}
    if dashboard["is_default"]:
        context.update(overview_tiles.settings_context(index))
    return context


@app.post("/dashboards/overview-settings", response_class=HTMLResponse)
async def dashboards_overview_settings(request: Request) -> HTMLResponse:
    """Speichert eine Änderung der Übersichtsseiten-Optionen und liefert den Block neu zurück."""
    form = await request.form()

    def apply():
        try:
            overview_tiles.apply_form(index, form)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return templates.TemplateResponse(
            request, "_dashboard_overview_options.html", overview_tiles.settings_context(index)
        )

    return await run_in_threadpool(apply)


@app.get("/dashboards/{dashboard_id}", response_class=HTMLResponse)
def dashboard_detail(request: Request, dashboard_id: int) -> HTMLResponse:
    dashboard = _get_dashboard_or_404(dashboard_id)
    context = {
        "dashboard": dashboard,
        **_dashboard_tiles_context(dashboard_id),
    }
    return templates.TemplateResponse(request, "dashboard_detail.html", context)


@app.get("/dashboards/{dashboard_id}/edit", response_class=HTMLResponse)
def dashboards_edit(request: Request, dashboard_id: int) -> HTMLResponse:
    dashboard = _get_dashboard_or_404(dashboard_id)
    return templates.TemplateResponse(
        request, "dashboard_editor.html", _dashboard_editor_context(dashboard)
    )


@app.post("/dashboards/{dashboard_id}/rename")
def dashboards_rename(dashboard_id: int, body: _DashboardRenameBody) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail=tr("Name darf nicht leer sein"))
    if not index.rename_dashboard(dashboard_id, name):
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    return {"ok": True, "name": name}


class _DashboardLockBody(BaseModel):
    locked: bool


@app.post("/dashboards/{dashboard_id}/lock")
def dashboards_lock(dashboard_id: int, body: _DashboardLockBody) -> dict:
    """Fixieren/Entfixieren bleibt unabhängig vom Sperrstatus selbst immer
    möglich (sonst gäbe es kein Zurück aus einem fixierten Dashboard) — nur
    Kachel-Layout-Aktionen (Pin/Unpin/Resize/Reorder) werden durch
    _require_dashboard_unlocked() blockiert, nicht diese Route hier."""
    if not index.set_dashboard_locked(dashboard_id, body.locked):
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    return {"ok": True, "locked": body.locked}


class _DashboardPreciseModeBody(BaseModel):
    precise_mode: bool


@app.post("/dashboards/{dashboard_id}/precise-mode")
def dashboards_precise_mode(dashboard_id: int, body: _DashboardPreciseModeBody) -> dict:
    if not index.set_dashboard_precise_mode(dashboard_id, body.precise_mode):
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    return {"ok": True, "precise_mode": body.precise_mode}


class _DashboardFillGapsBody(BaseModel):
    fill_gaps: bool


@app.post("/dashboards/{dashboard_id}/fill-gaps")
def dashboards_fill_gaps(dashboard_id: int, body: _DashboardFillGapsBody) -> dict:
    if not index.set_dashboard_fill_gaps(dashboard_id, body.fill_gaps):
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    return {"ok": True, "fill_gaps": body.fill_gaps}


class _DashboardLegendAlignBody(BaseModel):
    legend_align: bool


@app.post("/dashboards/{dashboard_id}/legend-align")
def dashboards_legend_align(dashboard_id: int, body: _DashboardLegendAlignBody) -> dict:
    if not index.set_dashboard_legend_align(dashboard_id, body.legend_align):
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    return {"ok": True, "legend_align": body.legend_align}


class _DashboardPeriodNavBody(BaseModel):
    period_nav: bool


@app.post("/dashboards/{dashboard_id}/period-nav")
def dashboards_period_nav(dashboard_id: int, body: _DashboardPeriodNavBody) -> dict:
    if not index.set_dashboard_period_nav(dashboard_id, body.period_nav):
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    return {"ok": True, "period_nav": body.period_nav}


@app.post("/dashboards/{dashboard_id}/delete")
def dashboards_delete(dashboard_id: int) -> dict:
    if not index.delete_dashboard(dashboard_id):
        raise HTTPException(status_code=400, detail=tr("Dashboard kann nicht gelöscht werden"))
    return {"ok": True}


@app.post("/dashboards/{dashboard_id}/favorite")
def dashboards_favorite_toggle(dashboard_id: int) -> dict:
    dashboard = index.get_dashboard(dashboard_id)
    if dashboard is None:
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    new_state = not dashboard["is_favorite"]
    index.set_dashboard_favorite(dashboard_id, new_state)
    return {"is_favorite": new_state}


@app.post("/dashboards/{dashboard_id}/duplicate")
def dashboards_duplicate(dashboard_id: int) -> dict:
    new_id = index.duplicate_dashboard(dashboard_id)
    if new_id is None:
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    return {"id": new_id}


@app.post("/dashboards/{dashboard_id}/set-default")
def dashboards_set_default(dashboard_id: int) -> dict:
    if not index.set_default_dashboard(dashboard_id):
        raise HTTPException(status_code=404, detail=tr("Dashboard nicht gefunden"))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Vergleichstabellen (Konzept "Offene Punkte", Abschnitt "Vergleichstabellen-
# Bereich — Überlegungen") — Vorbild Symcon-Archiv-Vergleichstabellen: Zeilen
# sind Größen (Entität/Gruppe/Formel), Spalten sind Zeiträume. Wie bei den
# Charts ist eine gespeicherte Tabelle nur die STRUKTUR (Spalten-/Zeilen-
# Definition) — die tatsächlichen Zellenwerte berechnet table_editor.html bei
# jedem Aufruf live über /api/query-multi, hier gibt es keinen eigenen
# Aggregations- oder Formel-Code: beides läuft client-seitig (siehe
# static/js/table-editor.js), damit query_series() die einzige Quelle für
# aggregierte Werte bleibt, statt einen zweiten, potenziell abweichenden
# Rechenweg in Python zu pflegen.
#
# "Entitäts-Gruppen" bewusst NICHT als eigenständiges, wiederverwendbares
# Konzept (das Konzept-Dokument nennt das als mögliche Erweiterung, auch für
# Charts) — hier lebt eine Gruppe nur als table_rows.entity_ids einer
# einzelnen "group"-Zeile. Ein eigenständiges entity_groups-Objekt wäre
# verfrühte Abstraktion, solange nur dieser eine Verwendungsfall existiert.
# ---------------------------------------------------------------------------


class _TableColumnBody(BaseModel):
    label: str
    range_key: str
    offset: int = 0
    year_over_year: bool = False
    # Dieselbe Konvention wie das entity-eigene "Nachkommastellen"-Feld
    # (formatting.DECIMALS_LABELS, siehe _entity_config_form.html): "auto"
    # oder eine Ziffer als String, rein für die Anzeige in dieser Spalte.
    decimals: str = "auto"
    # Ausgeblendet heißt: nicht in der Vorschau/Kachel gerendert, ABER
    # weiterhin mitberechnet (siehe TableCompute.computeValues()) — eine
    # ausgeblendete Vergleichsspalte (Versatz/Vorjahr) liefert ihre
    # Abweichung so trotzdem an der Basisspalte.
    hidden: bool = False
    # Leer = keine übergreifende Kopfzeile. Zwei oder mehr direkt
    # aufeinanderfolgende Spalten mit demselben (nicht-leeren) group_label
    # bekommen in der Vorschau/Kachel eine gemeinsame, überspannende
    # Kopfzeile darüber (z. B. "2025" über mehreren Monatsspalten).
    group_label: str = ""
    # Färbt die Zellen dieser Spalte nach ihrem Wert ein (heller = niedrig,
    # kräftiger = hoch), relativ zu den anderen Zeilen DERSELBEN Spalte im
    # selben Abschnitt — bewusst spaltenweise statt zeilenweise (war
    # ursprünglich _TableRowBody.heatmap): eine Zeile enthält oft sehr
    # unterschiedliche Größenordnungen nebeneinander (Tag vs. Jahr), ein
    # Vergleich über die eigene Zeile hinweg wäre irreführend. Sinnvoll ist
    # der Vergleich mehrerer Zeilen INNERHALB derselben Spalte.
    heatmap: bool = False
    # Manuell gezogene Spaltenbreite in Pixeln (siehe table_editor.html
    # Ziehgriff am rechten Spaltenrand) — None/nicht gesetzt heißt automatische
    # Breite (Standard-Tabellenlayout, richtet sich nach dem Inhalt).
    width: int | None = None
    # Zählt diese Spalte zur Σ-Spalte (style.show_row_sum) mit? Ausgeblendete
    # Spalten zählen nie mit, unabhängig von diesem Feld.
    in_sum: bool = True


_TABLE_ROW_AGGREGATIONS = ("auto", "avg", "min", "max", "sum", "last", "count_sum")  # count_sum: Einschaltungen eines Schalters (1.74)
_TABLE_ROW_SUM_MODES = ("auto", "yes", "no")
# Zeilenbeschriftung/Abschnittsname — dieselbe Zahl wie das maxlength-Attribut
# des Felds in table_editor.html, hier zusätzlich serverseitig durchgesetzt
# (ein Request kann das clientseitige maxlength umgehen).
MAX_TABLE_ROW_LABEL_LENGTH = 30


class _TableRowBody(BaseModel):
    label: str
    row_type: str
    entity_ids: list[EntityId] = []
    formula: str = ""
    formula_unit: str = ""
    bold: bool = False
    # Nur für row_type "entity"/"group" relevant — "auto" ist das bisherige,
    # implizite Verhalten (Zähler/Schalter -> Summe, sonst Durchschnitt).
    aggregation: str = "auto"
    # Dieselbe Bedeutung wie bei _TableColumnBody.hidden — ausgeblendete
    # Zeilen bleiben Teil der Buchstaben-Zuordnung (rowLetters()), damit eine
    # Formel, die auf eine versteckte Hilfszeile verweist, nicht bricht. Gilt
    # auch für row_type "separator" (rein optisch, keine Berechnung betroffen).
    hidden: bool = False
    # Nur für row_type "separator" relevant — ob der Abschnittsname (label)
    # als Überschrift angezeigt wird. War früher ein einzelner globaler
    # Schalter (_TableStyleBody.separator_labels), jetzt pro Trennlinie
    # einstellbar statt für alle gleichzeitig.
    show_label: bool = False
    # Nur für row_type "formula" relevant — dieselbe optische Hervorhebung
    # wie die frühere globale _TableStyleBody.formula_row_accent, jetzt pro
    # Formelzeile einstellbar.
    accent: bool = False
    # Nur für row_type "entity"/"group" relevant — zeigt statt des absoluten
    # Werts den prozentualen Anteil an der Summe aller Entität-/Gruppen-Zeilen
    # derselben Spalte (bis zur vorherigen Trennlinie).
    percent_of_total: bool = False
    # Nur für row_type "entity"/"group"/"formula" relevant — Beitrag zur Σ-Spalte:
    # "auto" (bisheriges Verhalten), "yes" (Zellwerte der Zeile addieren, egal welche
    # Aggregation) oder "no" (Zeile bleibt in der Σ-Spalte leer).
    sum_mode: str = "auto"
    # Nur für row_type "entity"/"group" relevant — blendet die Zeile aus,
    # wenn sie in ALLEN sichtbaren Spalten entweder keinen Wert oder 0 hat
    # (z. B. ein stillgelegtes Gerät), ohne dass man sie manuell über
    # "hidden" ein-/ausschalten muss.
    hide_if_empty: bool = False
    # Nur für row_type "separator" relevant — blendet die Linie aus: die
    # Trennlinie wird zur Leerzeile, hat aber weiter ihre Abschnittsgrenze
    # für Summenzeilen und Anteile.
    hide_line: bool = False
    display_format: Literal["auto", "duration", "duration_hm"] = "auto"  # entity/group/formula: "duration" zeigt Stunden als "TT hh:mm", "duration_hm" als "hh:mm" ohne Tage (nur Einheit h), rein optisch


class _TableStyleBody(BaseModel):
    """Rein optische Darstellung einer Vergleichstabelle (Konzept-Erweiterung
    "professionelles UI-Design") — bewusst getrennt von Spalten/Zeilen, siehe
    Kommentar bei saved_tables.style_json in index.py. Keines dieser Felder
    fließt in eine Berechnung ein, nur ins CSS von table_editor.html/den
    Dashboard-Kacheln."""
    zebra: bool = False
    borders: str = "horizontal"
    density: str = "comfortable"
    header_accent: bool = False
    first_col_accent: bool = False
    first_col_bold: bool = False
    sticky_first_col: bool = False
    sticky_header: bool = False
    comparison_columns: bool = False
    show_deviation: bool = False
    explicit_missing: bool = False
    show_units: bool = True
    align_units: bool = False
    small_units: bool = False
    align_numbers: bool = False
    # Dieselbe Bedeutung wie _TableColumnBody.width, nur für die
    # Beschriftungsspalte (die kein eigenes Spalten-Objekt hat) — None heißt
    # automatische Breite (so breit wie der längste Zeilentext).
    label_col_width: int | None = None
    # Ausrichtung der Kopfzeile (Zeiträume) bzw. der Werte-Zellen — Standard
    # bei beiden rechtsbündig (siehe table-compute.js styleClasses()).
    header_align: str = "right"
    value_align: str = "right"
    # Alle Werte-Spalten gleich breit (width:1%-Trick im CSS) — betrifft
    # bewusst nur die Werte-Spalten, nicht die Beschriftungsspalte (siehe
    # table_editor.html tbl-style-equal-cols).
    equal_value_cols: bool = False
    # Σ-Spalte: je Zeile die Summe über die Zeitspalten (siehe
    # TableCompute.computeRowSums()). Beschriftung und Position links/rechts
    # der Werte-Spalten frei wählbar.
    show_row_sum: bool = False
    row_sum_label: str = "Σ"
    row_sum_position: str = "left"
    transpose: bool = False  # Achsen tauschen: nur die Anzeige (ROADMAP 1.86)


_TABLE_ROW_SUM_POSITIONS = ("left", "right")
MAX_TABLE_ROW_SUM_LABEL_LENGTH = 12
_TABLE_BORDER_OPTIONS = ("horizontal", "grid", "none")
_TABLE_DENSITY_OPTIONS = ("comfortable", "compact")
_TABLE_ALIGN_OPTIONS = ("left", "center", "right")


class _SaveTableBody(BaseModel):
    name: str
    columns: list[_TableColumnBody]
    rows: list[_TableRowBody]
    style: _TableStyleBody = _TableStyleBody()
    # Zeitbezug (table_period.py): None relativ zu heute, 0 laufendes Kalenderjahr, sonst das Jahr.
    period_year: int | None = None


@app.get("/tables", response_class=HTMLResponse)
def tables_list(request: Request) -> HTMLResponse:
    existing = entity_usage.existing_entity_ids(index)
    rows = []
    for table in index.list_saved_tables():
        full = index.get_saved_table(table["id"])
        missing = entity_usage.missing_entity_ids(entity_usage.table_entity_ids(full), existing) if full else []
        rows.append({**table, "missing_ids": missing})
    return templates.TemplateResponse(request, "tables.html", {"rows": rows})


def _table_editor_context(table: dict | None) -> dict:
    entity_options = [
        {
            "entity_id": row["entity_id"],
            "label": entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"]),
            "ha_name": row["friendly_name"] or row["entity_id"],
            "is_custom": bool(row["custom_name"]),
            "aggregation_type": row["aggregation_type"],
        }
        for row in index.list_entities()
    ]
    return {
        "table_id": table["id"] if table else None,
        "table_name": table["name"] if table else "",
        "columns": table["columns"] if table else [],
        "rows": table["rows"] if table else [],
        "style": table["style"] if table else {},
        "period_year": table["period_year"] if table else None,
        "entity_options": entity_options,
        "range_options": _CHART_RANGE_OPTIONS,
        "dashboard_usage": index.list_item_dashboards("table", table["id"]) if table else [],
        "missing_ids": entity_usage.missing_entity_ids(entity_usage.table_entity_ids(table), entity_usage.existing_entity_ids(index)) if table else [],
    }


@app.get("/tables/new", response_class=HTMLResponse)
def tables_new(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "table_editor.html", _table_editor_context(None))


def _validate_table_body(body: _SaveTableBody) -> None:
    if not body.name.strip():
        raise HTTPException(status_code=400, detail=tr("Bitte einen Namen für die Tabelle angeben"))
    if not body.columns:
        raise HTTPException(status_code=400, detail=tr("Bitte mindestens eine Spalte anlegen"))
    if not body.rows:
        raise HTTPException(status_code=400, detail=tr("Bitte mindestens eine Zeile anlegen"))
    year = body.period_year
    if year is not None and year != 0 and not table_period.FIRST_YEAR <= year <= datetime.now(TZ).year:
        raise HTTPException(status_code=400, detail=tr("Ungültiges Kalenderjahr"))
    # Dieselben Grenzen wie die Abfrage (TableQueryRequest): Sonst ließe sich eine Tabelle speichern, die Vorschau
    # und Kachel danach nie mehr laden (422) und die Karte nur mit 500 beantwortet.
    if len(body.columns) > MAX_TABLE_COLUMNS:
        raise HTTPException(
            status_code=400,
            detail=tr("Eine Tabelle darf höchstens {limit} Spalten haben", limit=MAX_TABLE_COLUMNS),
        )
    used_entities = {entity_id for r in body.rows for entity_id in r.entity_ids}
    if len(used_entities) > MAX_MULTI_QUERY_ENTITIES:
        raise HTTPException(
            status_code=400,
            detail=tr(
                "Eine Tabelle darf höchstens {limit} verschiedene Entitäten enthalten (jetzt {count})",
                limit=MAX_MULTI_QUERY_ENTITIES, count=len(used_entities),
            ),
        )
    for c in body.columns:
        if c.range_key not in query_mod.RANGE_KEYS:  # Tabellen kennen zusätzlich "quarter"
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum in einer Spalte"))
        if c.decimals not in DECIMALS_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Nachkommastellen-Option in einer Spalte"))
        if c.width is not None and not (30 <= c.width <= 800):
            raise HTTPException(status_code=400, detail=tr("Ungültige Spaltenbreite"))
    if body.style.label_col_width is not None and not (30 <= body.style.label_col_width <= 800):
        raise HTTPException(status_code=400, detail=tr("Ungültige Spaltenbreite"))
    for r in body.rows:
        if r.row_type not in ("entity", "group", "formula", "separator", "summary"):
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zeilentyp"))
        if len(r.label) > MAX_TABLE_ROW_LABEL_LENGTH:
            raise HTTPException(
                status_code=400,
                detail=tr("Eine Zeilenbeschriftung darf höchstens {MAX_TABLE_ROW_LABEL_LENGTH} Zeichen lang sein", MAX_TABLE_ROW_LABEL_LENGTH=MAX_TABLE_ROW_LABEL_LENGTH),
            )
        if r.row_type in ("entity", "group") and not r.entity_ids:
            raise HTTPException(status_code=400, detail=tr("Zeile \"{label}\" braucht mindestens eine Entität", label=r.label))
        if r.row_type == "formula" and not r.formula.strip():
            raise HTTPException(status_code=400, detail=tr("Zeile \"{label}\" braucht eine Formel", label=r.label))
        # summary: dieselben zwei Werte wie die Aggregation von Entität-/
        # Gruppen-Zeilen (Summe/Durchschnitt), nur ohne "auto"/"min"/"max" —
        # eine automatische Summenzeile ist immer eindeutig Summe oder
        # Durchschnitt, nie kontextabhängig wie bei einer einzelnen Entität.
        if r.row_type == "summary" and r.aggregation not in ("sum", "avg"):
            raise HTTPException(status_code=400, detail=tr("Zeile \"{label}\" braucht Summe oder Durchschnitt", label=r.label))
        if r.aggregation not in _TABLE_ROW_AGGREGATIONS:
            raise HTTPException(status_code=400, detail=tr("Zeile \"{label}\" hat eine ungültige Aggregation", label=r.label))
        if r.sum_mode not in _TABLE_ROW_SUM_MODES:
            raise HTTPException(status_code=400, detail=tr("Zeile \"{label}\" hat eine ungültige Σ-Einstellung", label=r.label))
    if body.style.borders not in _TABLE_BORDER_OPTIONS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Rahmen-Option"))
    if body.style.density not in _TABLE_DENSITY_OPTIONS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Dichte-Option"))
    if body.style.header_align not in _TABLE_ALIGN_OPTIONS or body.style.value_align not in _TABLE_ALIGN_OPTIONS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Ausrichtungs-Option"))
    if body.style.row_sum_position not in _TABLE_ROW_SUM_POSITIONS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Position der Summenspalte"))
    if len(body.style.row_sum_label) > MAX_TABLE_ROW_SUM_LABEL_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=tr("Die Beschriftung der Summenspalte darf höchstens {MAX_TABLE_ROW_SUM_LABEL_LENGTH} Zeichen lang sein", MAX_TABLE_ROW_SUM_LABEL_LENGTH=MAX_TABLE_ROW_SUM_LABEL_LENGTH),
        )


# Muss VOR "/tables/{table_id}" stehen — dieselbe Begründung wie bei
# "/charts/reorder" oben (sonst würde "new" als table_id-Pfadparameter
# fehlinterpretiert).
@app.post("/tables")
def tables_create(body: _SaveTableBody) -> dict:
    _validate_table_body(body)
    table_id = index.create_saved_table(
        body.name.strip(),
        [c.model_dump() for c in body.columns],
        [r.model_dump() for r in body.rows],
        body.style.model_dump(),
        period_year=body.period_year,
    )
    return {"id": table_id}


@app.get("/tables/{table_id}", response_class=HTMLResponse)
def tables_view(request: Request, table_id: int, from_dashboard: str | None = None) -> HTMLResponse:
    table = index.get_saved_table(table_id)
    if table is None:
        raise HTTPException(status_code=404, detail=tr("Tabelle nicht gefunden"))
    return templates.TemplateResponse(
        request, "table_editor.html",
        {**_table_editor_context(table), "back_dashboard": _back_dashboard(from_dashboard)},
    )


@app.post("/tables/{table_id}")
def tables_update(table_id: int, body: _SaveTableBody) -> dict:
    if index.get_saved_table(table_id) is None:
        raise HTTPException(status_code=404, detail=tr("Tabelle nicht gefunden"))
    _validate_table_body(body)
    index.update_saved_table(
        table_id,
        body.name.strip(),
        [c.model_dump() for c in body.columns],
        [r.model_dump() for r in body.rows],
        body.style.model_dump(),
        period_year=body.period_year,
    )
    return {"id": table_id}


@app.post("/tables/{table_id}/delete")
def tables_delete(table_id: int) -> dict:
    index.delete_saved_table(table_id)
    return {"ok": True}


@app.post("/tables/{table_id}/favorite")
def tables_favorite_toggle(table_id: int) -> dict:
    table = index.get_saved_table(table_id)
    if table is None:
        raise HTTPException(status_code=404, detail=tr("Tabelle nicht gefunden"))
    new_state = not table["is_favorite"]
    index.set_table_favorite(table_id, new_state)
    return {"is_favorite": new_state}


@app.post("/tables/{table_id}/duplicate")
def tables_duplicate(table_id: int) -> dict:
    """Kopie bleibt bewusst unfavorisiert (create_saved_table() setzt keinen
    is_favorite-Wert) — sonst gäbe es nach dem Duplizieren eines Favoriten
    zwei inhaltsgleiche favorisierte Karten."""
    table = index.get_saved_table(table_id)
    if table is None:
        raise HTTPException(status_code=404, detail=tr("Tabelle nicht gefunden"))
    new_id = index.create_saved_table(
        index.copy_name_for("saved_tables", table["name"]),
        table["columns"], table["rows"], table["style"], period_year=table["period_year"],
    )
    return {"id": new_id}


@app.post("/tables/{table_id}/pin", response_class=HTMLResponse)
def tables_pin(request: Request, table_id: int, dashboard_id: int = 1) -> HTMLResponse:
    if index.get_saved_table(table_id) is None:
        raise HTTPException(status_code=404, detail=tr("Tabelle nicht gefunden"))
    _get_dashboard_or_404(dashboard_id)
    _require_dashboard_unlocked(dashboard_id)
    index.pin_item_to_dashboard(dashboard_id, "table", table_id)
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


@app.post("/tables/{table_id}/unpin", response_class=HTMLResponse)
def tables_unpin(request: Request, table_id: int, dashboard_id: int = 1) -> HTMLResponse:
    _require_dashboard_unlocked(dashboard_id)
    index.unpin_item_from_dashboard(dashboard_id, "table", table_id)
    return templates.TemplateResponse(request, "_dashboard_tiles.html", _dashboard_tiles_context(dashboard_id))


@app.get("/entities/{entity_id}", response_class=HTMLResponse)
@_storage_locked(lambda args: args["entity_id"])
def entity_detail(
    request: Request,
    entity_id: str,
    range_key: str | None = Query(None, alias="range"),
    offset: int | None = None,
    date: str | None = None,
    marked: bool = False,
    from_dashboard: str | None = None,
    from_wetter: str | None = None,
) -> HTMLResponse:
    # URLs dieser Seite laufen über app_root: unter Ingress hat sie einen
    # dynamischen Pfad-Präfix, ein fest absoluter Pfad ("/api/query") würde
    # daran vorbeizeigen (Konzept Abschnitt 06). Früher stand hier ein
    # relativer Rückweg je Verschachtelungstiefe; app_root ist tiefenunabhängig
    # und muss deshalb beim Anlegen einer Route nicht mitgedacht werden.
    entity = _require_entity(entity_id)
    # range mit offset oder date optional per Query-Parameter — z. B. vom
    # Energiedashboard aus verlinkt, mit dem dort gerade gewählten Zeitraum.
    # Ungültiger/fehlender range-Wert fällt auf das Alpine-eigene Standard-
    # verhalten zurück ('day'/0, siehe entityChart()), statt eine Fehlerseite zu zeigen.
    initial_range, initial_offset, initial_date = entity_start_period(range_key, date, offset, datetime.now(TZ))
    # first_date/last_date grenzen den Kalender-Sprung (Periode-Label anklicken)
    # auf den Zeitraum ein, in dem die Entität überhaupt Daten hat — dieselbe
    # Konvention wie bei entity_cleanup() unten.
    first_date = iso_day(entity["first_ts"] or None, TZ)
    last_date = iso_day(entity["last_ts"] or None, TZ)
    chart_options = _resolve_entity_chart_options(entity)
    # "Nachkommastellen" im Optionen-Menü übersteuert, sofern nicht "Auto", die
    # globale Anzeige-Einstellung der Entität (entities.decimals, Konfiguration-
    # Seite) nur für diese Chart-Ansicht — dieselbe Override-Konvention wie die
    # Werte-Kachel-Übersteuerung auf Dashboards (dashboard_pins.decimals).
    effective_decimals = chart_options["decimals"] if chart_options["decimals"] != "auto" else entity["decimals"]
    return templates.TemplateResponse(
        request,
        "entity_detail.html",
        {
            "entity_id": entity_id,
            "back_dashboard": _back_dashboard(from_dashboard),
            "back_wetter": back_wetter(from_wetter),
            "friendly_name": entity["friendly_name"],
            "custom_name": entity["custom_name"] or "",
            "aggregation_type": entity["aggregation_type"],
            "type_label": format_type(entity["aggregation_type"]),
            "state_class": entity["state_class"] or "",
            "unit": entity["unit"],
            "facts": _entity_facts(entity),
            "decimals": decimals_to_int(effective_decimals),
            "display_mode": entity["display_mode"],
            "first_date": first_date,
            "last_date": last_date,
            "is_favorite": bool(entity["is_favorite"]), "historic": bool(entity["historic"]),
            "chart_options": chart_options,
            "entity_chart_defaults": _get_entity_chart_defaults(),
            "initial_range": initial_range,
            "initial_offset": initial_offset,
            "initial_date": initial_date,
            "own_link": entity_link.page(entity),
            # ?marked=1 schaltet die Markierungs-Anzeige NUR für diesen Besuch
            # ein — der Link aus der Purge-Vorschau (Housekeeping ->
            # Speicherplatz -> Endgültige Bereinigung) führt hierher, und wer von dort kommt,
            # will sie sehen. Bewusst ohne Speichern: die Seite über einen Link
            # zu öffnen ist keine Einstellung, und beim nächsten Aufruf ohne
            # Parameter gilt wieder, was im Optionen-Menü steht.
            "initial_marked": marked,
            # Steuert den statischen "zurück zum Energiedashboard"-Link (nur
            # gezeigt, wenn der Rücksprung dorthin überhaupt sinnvoll ist) —
            # bewusst zusätzlich zum referrer-basierten dynamic-back-link.js,
            # das unter Home-Assistant-Ingress beim Sprung aus der
            # Sidebar-Kachel nicht zuverlässig funktioniert (document.referrer
            # fehlt dort).
            "used_in_energiedashboard": entity_has_energiedashboard_role(index, entity_id),
            "pending_purge": notices_mod.pending_purge_for(entity, _background.load_purge_preview()["rows"]),
        },
    )


@app.get("/entities/{entity_id}/cleanup", response_class=HTMLResponse)
@_storage_locked(lambda args: args["entity_id"])
def entity_cleanup(
    request: Request, entity_id: str, filter: str = "all", range_key: str = Query("day", alias="range"),
    date: str | None = None, from_: str | None = Query(None, alias="from"),
) -> HTMLResponse:
    entity = _require_entity(entity_id)
    outlier_detection_enabled = effective_outlier_threshold(
        entity["aggregation_type"], entity["outlier_threshold"]
    ) != "off"
    # Startwerte aus dem Link der Datenqualitäts-Übersicht (Housekeeping).
    initial_filter, initial_range = data_quality.initial_cleanup_view(
        filter, range_key,
        outliers=outlier_detection_enabled,
        gaps=entity["gap_threshold"] != "off",
        counter_decreases=cleanup_stats.counter_decreases_flagged(entity),
    )
    # Heatmap: ?date=JJJJ-MM-TT öffnet den Zeitraum "Tag" für genau diesen Tag.
    initial_offset = (
        data_quality.offset_for_day(date, datetime.now(TZ).date()) if initial_range == "day" else 0
    )
    # first_date/last_date grenzen den Kalender-Sprung auf den Zeitraum ein, in
    # dem die Entität überhaupt Daten hat (Monatsnavigation im Widget) — welche
    # einzelnen Tage INNERHALB dieses Bereichs tatsächlich Daten haben, liefert
    # /entities/{id}/data-days on demand je sichtbarem Monat (Konzept "Offene
    # Punkte": ein natives <input type="date"> konnte das nicht).
    first_date = iso_day(entity["first_ts"] or None, TZ)
    last_date = iso_day(entity["last_ts"] or None, TZ)
    return templates.TemplateResponse(
        request,
        "cleanup.html",
        {
            "entity_id": entity_id,
            "friendly_name": entity["friendly_name"],
            "custom_name": entity["custom_name"] or "",
            "facts": _entity_facts(entity),
            "first_date": first_date,
            "last_date": last_date,
            "gap_detection_enabled": entity["gap_threshold"] != "off",
            "gap_note": _gap_note(entity),
            "outlier_detection_enabled": outlier_detection_enabled,
            "counter_decrease_enabled": cleanup_stats.counter_decreases_flagged(entity),
            "initial_filter": initial_filter,
            "initial_range": initial_range,
            "initial_offset": initial_offset, "from_quality": from_ == "datenqualitaet",  # Rücklink, auch ohne Referrer (HA-Ingress)
            "is_favorite": bool(entity["is_favorite"]),
            "aggregation_type": entity["aggregation_type"],
            "compact_target_options": list(COMPACT_TARGET_LABELS.items()),
            "marked_count": int(entity["deleted_count"] or 0),
            "pending_purge": notices_mod.pending_purge_for(entity, _background.load_purge_preview()["rows"]),
        },
    )


@app.get("/entities/{entity_id}/data-days")
@_storage_locked(lambda args: args["entity_id"])
def entity_data_days(entity_id: str, year: int, month: int) -> dict:
    """Für das Kalender-Widget der Bereinigungs-Seite: welche Tage des
    angefragten Monats haben mindestens einen Rohwert (zur Löschung markierte
    Datensätze ausgeschlossen) — damit das Widget Tage MIT Lücke innerhalb des
    Entität-Zeitraums ausgrauen kann, statt nur den Gesamtzeitraum
    einzugrenzen."""
    _require_entity(entity_id)
    if not (1 <= month <= 12 and 1970 <= year <= 2100):
        raise HTTPException(status_code=400, detail=tr("Ungültiger Monat oder ungültiges Jahr"))
    days_in_month = calendar.monthrange(year, month)[1]
    month_start = datetime(year, month, 1, tzinfo=TZ)
    month_end = datetime(year, month, days_in_month, 23, 59, 59, tzinfo=TZ)
    rows = cleanup.list_raw_rows(
        DATA_DIR, index, entity_id, month_start.timestamp(), month_end.timestamp() + 1, TZ,
        max_rows=MAX_UI_ANALYSIS_ROWS
    )
    days = sorted({datetime.fromtimestamp(ts, TZ).day for ts, _ in rows})
    return {"days": days}


def _paginate(items: list, page: int, page_size: int) -> tuple[list, dict]:
    """Teilt eine Liste in Seiten für Tabellen mit potenziell vielen Zeilen
    (Bereinigung u. a.), deren Gesamtmenge bereits vollständig im Speicher
    vorliegt. Die Obergrenze 1000 verhindert eine unbegrenzte Materialisierung
    durch alte ``page_size=0``-URLs oder manuell veränderte Requests. page
    wird auf den gültigen Bereich begrenzt, damit ein veralteter Seiten-Wert
    nach einem Filterwechsel nie eine leere Seite zeigt."""
    total = len(items)
    page_size = 1000 if page_size <= 0 else min(page_size, 1000)
    total_pages = max(1, -(-total // page_size))  # ceil ohne math.ceil-Import
    page = max(1, min(page, total_pages))
    start = (page - 1) * page_size
    end = min(start + page_size, total)
    return items[start:end], {
        "page": page, "page_size": page_size, "total": total, "total_pages": total_pages,
        "start": start + 1 if total else 0, "end": end,
    }


def _paginate_meta(total: int, page: int, page_size: int) -> dict:
    """Berechnet dieselbe Seiteninfo wie `_paginate()`, aber für eine bereits
    bekannte Trefferzahl statt einer im Speicher vorliegenden Liste — für
    Aufrufer, die per SQL `LIMIT`/`OFFSET` paginieren, statt die komplette
    Ergebnismenge zu laden (ZP-004 in PERFORMANCE.md)."""
    _, pagination = _paginate([None] * total, page, page_size)
    return pagination


# "Jahr" kann wie "Gesamt" MAX_UI_ANALYSIS_ROWS überschreiten (stiller 413, htmx swappt 4xx nicht ein) — beide laufen über den Streaming-Pfad.
_STREAMING_RANGE_KEYS = ("year", "all")

_MONTH_NAMES_DE = (
    N_("Januar"), N_("Februar"), N_("März"), N_("April"), N_("Mai"), N_("Juni"),
    N_("Juli"), N_("August"), N_("September"), N_("Oktober"), N_("November"), N_("Dezember"),
)




def _rows_period_label(range_key: str, offset: int, window_start: datetime, window_end: datetime, now: datetime) -> str:
    """Deutsches Zeitraum-Label für die Navigationsleiste — inhaltlich identisch
    zu formatPeriodLabel() in entity_detail.html, hier aber serverseitig, weil
    die Bereinigungsseite ihr Fenster per Formular-Roundtrip statt per
    Alpine-Reaktivität berechnet."""
    display_end = window_end - timedelta(seconds=1)  # window_end ist exklusiv
    if range_key == "hour":
        span = f"{formats.format_clock(window_start)}–{formats.format_clock(display_end)}"
        return f"{formats.format_date(window_start)} · {tr('{range} Uhr', range=span)}"
    if range_key == "day":
        if offset == 0:
            return tr("Heute")
        if offset == -1:
            return tr("Gestern")
        return formats.format_date(window_start)
    if range_key == "week":
        if formats.current_format.get() != "de-DE":
            return f"{formats.format_date(window_start)}–{formats.format_date(display_end)}"
        return f"{formats.format_day_month(window_start)}–{formats.format_day_month(display_end)} {display_end.year}"
    if range_key == "month":
        label = f"{tr(_MONTH_NAMES_DE[window_start.month - 1])[:3]} {window_start.year}"
        return tr("{label} (bis heute)", label=label) if window_end >= now else label
    if range_key == "year":
        return tr("{year} (bis heute)", year=window_start.year) if window_end >= now else f"{window_start.year}"
    if range_key == "all":
        return tr("Gesamter Zeitraum (seit {strftime})", strftime=formats.format_date(window_start))
    return ""


def _rows_fragment(
    request: Request, entity_id: str, filter_: str, range_key: str, offset: int = 0, page: int = 1, page_size: int = 20,
    mode: str = "cleanup", sort: str = "", deleted_count: int | None = None, pick: str = "",
) -> HTMLResponse:
    entity = index.get_entity(entity_id)
    sort = sort if sort in cleanup.ROW_SORTS else ""
    decimals_int = decimals_to_int(entity["decimals"])
    now = datetime.now(TZ)
    if range_key not in cleanup_stats.CLEANUP_RANGE_KEYS:
        range_key = "day"
    offset = 0 if range_key == "all" else min(offset, 0)
    window_start, window_end = cleanup_stats.rows_window(range_key, offset, now, entity["first_ts"], TZ)

    gap_threshold = entity["gap_threshold"]
    outlier_threshold = effective_outlier_threshold(
        entity["aggregation_type"], entity["outlier_threshold"]
    )
    if range_key in _STREAMING_RANGE_KEYS:
        # Können Millionen Rohwerte umfassen: materialisiert nur die angeforderte Seite (zwei Streaming-Durchläufe).
        effective_page_size = 1000 if page_size <= 0 else min(page_size, 1000)
        # Beide Durchläufe lesen bei einem Fenster, das den laufenden Monat
        # einschließt, sonst dieselbe Hot-CSV zweimal neu von Platte (siehe
        # PERFORMANCE.md, ZP-012) — QueryReadCache ist request-lokal, macht
        # daraus nur einen Lesevorgang.
        read_cache = query_mod.QueryReadCache()

        def rows_factory():
            return cleanup.iter_raw_rows(
                DATA_DIR,
                index,
                entity_id,
                window_start.timestamp(),
                window_end.timestamp(),
                TZ,
                now=now,
                hot_rows_loader=read_cache.read_hot_rows,
            )

        analysis = cleanup.analyze_raw_rows_page(
            rows_factory,
            filter_=filter_,
            page=page,
            page_size=effective_page_size,
            **cleanup.gap_options(
                index, entity, window_start.timestamp(), window_end.timestamp(), data_dir=DATA_DIR, tz=TZ
            ),
            outlier_factor=(
                None if outlier_threshold == "off" else float(outlier_threshold)
            ),
            tz=TZ,
            decimals=value_filter_decimals(entity),
            counter_decrease_enabled=cleanup_stats.counter_decreases_flagged(entity),
            counter_resets_normal=cleanup_stats.counter_resets_normal(entity),
            outlier_mode=cleanup_stats.outlier_mode(entity),
            sort=sort, accepted_jumps=cleanup.accepted_jumps(index, entity_id),
            gap_tiers_since=(now.timestamp() - gap_recommendation.WINDOW_DAYS * 86400) if range_key == "all" else None,
            outlier_tiers_since=(
                now.timestamp() - outlier_recommendation.WINDOW_DAYS * 86400
                if range_key == "all" and outlier_threshold != "off" else None
            ),
        )
        counts = analysis["counts"]
        daily_counts = analysis["daily"]
        cleanup_course.remember(index, entity, range_key, offset, analysis)  # der Verlauf darüber zählt dasselbe
        pagination = analysis["pagination"]
        display_rows = [
            {
                **row,
                "formatted_value": format_value(row["value"], decimals_int),
                "formatted_ts": formats.format_datetime(datetime.fromtimestamp(row["ts"], TZ)),
            }
            for row in analysis["rows"]
        ]
    else:
        rows = cleanup.list_raw_rows(
            DATA_DIR,
            index,
            entity_id,
            window_start.timestamp(),
            window_end.timestamp(),
            TZ,
            now=now,
            max_rows=MAX_UI_ANALYSIS_ROWS,
        )
        outliers, counter_decreases = cleanup.window_findings(
            DATA_DIR, index, entity_id, rows, window_start.timestamp(), window_end.timestamp(), TZ, now=now,
            factor=None if outlier_threshold == "off" else float(outlier_threshold), decimals=entity["decimals"],
            mode=cleanup_stats.outlier_mode(entity), counter=cleanup_stats.counter_decreases_flagged(entity),
            resets_normal=cleanup_stats.counter_resets_normal(entity),
        )
        gap_args = cleanup.gap_options(
            index, entity, window_start.timestamp(), window_end.timestamp(), data_dir=DATA_DIR, tz=TZ
        )
        gaps = cleanup.detect_gaps(
            rows, gap_args["gap_threshold_minutes"], entity["decimals"], TZ,
            gap_args.get("receive_gaps"), gap_args.get("gap_stored_until"),
        )
        duplicates = cleanup.detect_duplicates(rows, entity["decimals"])
        repetitions = cleanup.detect_repetitions(rows, value_filter_decimals(entity), TZ)
        counts = {
            "all": len(rows),
            "outliers": len(outliers),
            "gaps": len(gaps),
            "duplicates": len(duplicates),
            "repetitions": len(repetitions),
            "counter_decreases": len(counter_decreases),
        }
        # Im Verlauf gewählte Werte ohne eigenen Befund (die zweite 0 eines Aussetzers) stehen mit in der Liste.
        picked = cleanup_course.picked(DATA_DIR, index, TZ, entity, rows, counter_decreases, pick, now)
        found = {"outliers": outliers, "gaps": gaps, "duplicates": duplicates, "repetitions": repetitions,
                 "counter_decreases": counter_decreases}.get(filter_)
        if found is not None:
            rows = [(ts, value) for ts, value in rows if ts in found or ts in picked]

        if sort:
            rows = cleanup.sort_rows(rows, sort, (outliers, gaps, duplicates, repetitions, counter_decreases))
        else:
            rows = list(reversed(rows))
        page_rows, pagination = _paginate(rows, cleanup_course.page_for(rows, pick, page, page_size), page_size)
        display_rows = [
            {
                "ts": ts,
                "value": value,
                "formatted_value": format_value(value, decimals_int),
                "formatted_ts": formats.format_datetime(datetime.fromtimestamp(ts, TZ)),
                "flags": [
                    {"label": label, "reason": reasons[ts]}
                    for label, reasons in (
                        (tr("Ausreißer"), outliers),
                        (tr("Lücke"), gaps),
                        (tr("Duplikat"), duplicates),
                        (tr("Wiederholung"), repetitions),
                        (tr("Zählerrückgang"), counter_decreases),
                        (tr("Gehört dazu"), picked),
                    )
                    if ts in reasons
                ],
            }
            for ts, value in page_rows
        ]
    if mode not in ("cleanup", "correct"):
        mode = "cleanup"

    # Nur relevant im Korrigieren-Reiter, und nur, wenn der angezeigte
    # Zeitraum vollständig in EINEM bereits verdichteten Monat liegt — bei
    # Jahr/Gesamt (mehrere Monate, teils verdichtet, teils nicht) wäre ein
    # einzelner Hinweis irreführend, deshalb bewusst kein Hinweis dafür.
    # window_end ist EXKLUSIV (siehe rows_window()-Docstring) — bei "Monat"
    # zeigt es exakt auf den 1. des FOLGEMONATS, ein direkter Vergleich mit
    # window_start würde die Monatsgleichheit also fälschlich verneinen.
    # Eine Sekunde davor liegt dagegen sicher noch im angezeigten Monat.
    window_last_moment = datetime.fromtimestamp(window_end.timestamp() - 1, TZ)
    compacted_month_hint = None
    if mode == "correct" and (window_start.year, window_start.month) == (window_last_moment.year, window_last_moment.month):
        marker = index.get_compacted_month(entity_id, window_start.year, window_start.month)
        if marker is not None:
            compacted_month_hint = (
                tr("Dieser Monat wurde am {format_timestamp} auf {format_compact_target} verdichtet — angezeigte Zeilen sind bereits zusammengefasst, keine Rohwerte mehr.", format_timestamp=format_timestamp(marker['compacted_at'], TZ), format_compact_target=format_compact_target(marker['target_resolution']))
            )

    # Zustands-Entitäten (ROADMAP 1.29): Text statt Index, Rohwert daneben;
    # die bekannten Zustände sind zugleich die Auswahl beim Korrigieren.
    state_options = None
    if entity["aggregation_type"] == "state":
        state_options = _state_options(entity_id)
        by_idx = {option["idx"]: option for option in state_options}
        for row in display_rows:
            option = by_idx.get(int(round(row["value"])))
            if option is not None:
                row["formatted_value"] = option["label"]
                row["state_raw"] = option["text"] if option["text"] != option["label"] else None

    period_label = _rows_period_label(range_key, offset, window_start, window_end, now)
    first_date = iso_day(entity["first_ts"] or None, TZ)
    last_date = iso_day(entity["last_ts"] or None, TZ)

    if range_key == "all":
        # Zeitraum "Gesamt" deckt exakt dasselbe Fenster ab wie die Gesamt-
        # Zeitraum-Kachel — ein zweiter Vollscan wäre hier reine Verschwendung,
        # der Cache bleibt aber trotzdem aufgefrischt (nächster Aufruf mit
        # engerem Zeitraum-Chip muss dann nicht sofort neu scannen).
        alltime_counts, alltime_stale = counts, False
        index.set_cleanup_alltime_stats(
            entity_id, counts, outlier_threshold, cleanup.OUTLIER_RULE_VERSION,
            daily=daily_counts, gap_threshold=cleanup.gap_cache_key(entity),
            gap_profile=analysis.get("gap_profile") if gap_method(entity) == "stored" else None,
            outlier_profile=analysis.get("outlier_profile"),
        )
    else:
        alltime_counts, alltime_stale = cleanup_stats.alltime_counts_or_invalidated(DATA_DIR, index, TZ, entity, now)

    return templates.TemplateResponse(
        request,
        "_rows_table.html",
        {
            "entity_id": entity_id,
            "rows": display_rows,
            "state_options": state_options,
            "filter": filter_,
            "sort": sort,
            "mode": mode,
            "range": range_key,
            "offset": offset,
            "unit": entity["unit"] or "",
            "period_label": period_label,
            "window_start_ts": window_start.timestamp(),
            "window_end_ts": window_end.timestamp(),
            "is_current": offset == 0,
            "counts": counts,
            "alltime_counts": alltime_counts,
            "alltime_stale": alltime_stale,
            "range_row_count_label": format_int(counts['all']),
            "total_row_count_label": format_int(_visible_row_count(entity)),
            "pagination": pagination,
            "gap_detection_enabled": gap_threshold != "off",
            "gap_note": _gap_note(entity),
            "outlier_detection_enabled": outlier_threshold != "off",
            "counter_decrease_enabled": cleanup_stats.counter_decreases_flagged(entity),
            "last_batch_count": index.last_deleted_batch_size(entity_id),
            "marked_count": int(entity["deleted_count"] or 0),
            "first_date": first_date,
            "last_date": last_date,
            "deleted_count": deleted_count, "generation": index.finding_generation(entity_id),
            "compacted_month_hint": compacted_month_hint,
            "pending_purge": notices_mod.pending_purge_for(entity, _background.load_purge_preview()["rows"]),
        },
    )


@app.get("/entities/{entity_id}/rows", response_class=HTMLResponse)
@_storage_locked(lambda args: args["entity_id"])
def entity_rows(
    request: Request,
    entity_id: str,
    filter: str = "all",
    range_key: str = Query("day", alias="range"),
    offset: int = 0,
    page: int = 1,
    page_size: int = 20,
    mode: str = "cleanup",
    sort: str = "",
    pick: str = "",
) -> HTMLResponse:
    _require_entity(entity_id)
    return _rows_fragment(request, entity_id, filter, range_key, offset, page, page_size, mode, sort, pick=pick)


def _rows_form_common(form) -> tuple[str, str, int, int, int, str, str]:
    filter_ = str(form.get("filter", "all"))
    range_key = str(form.get("range", "day"))
    try:
        offset = int(form.get("offset", 0))
        page = int(form.get("page", 1))
        page_size = int(form.get("page_size", 20))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zahlenwert in der Anfrage.")) from None
    mode = str(form.get("mode", "cleanup"))
    return filter_, range_key, offset, page, page_size, mode, str(form.get("sort", ""))


@app.post("/entities/{entity_id}/rows/delete", response_class=HTMLResponse)
def delete_rows(request: Request, entity_id: str, form: FormData = Depends(_read_large_form)) -> HTMLResponse:
    _require_entity(entity_id)
    # Das Formular liest _read_large_form: Starlette erlaubt standardmäßig nur 1000 Felder. Jede angekreuzte
    # Zeile ist ein Feld ("ts"), bei 1000 Zeilen pro Seite plus range/filter/...
    # also zu viel: der Request scheiterte mit 400, ohne dass etwas gelöscht wurde.
    # Jede Zeile trägt "Zeitstempel:Wert" (ältere Formulare nur den Zeitstempel): der Wert benennt bei mehreren Zeilen
    # mit demselben Zeitstempel die gemeinte.
    try:
        pairs = [str(raw).partition(":") for key, raw in form.multi_items() if key == "ts"]
        timestamps, row_values = [float(p[0]) for p in pairs], [float(p[2]) if p[2] else None for p in pairs]
    except ValueError:
        timestamps, row_values = [math.nan], [None]
    _require_finite(*timestamps, *(v for v in row_values if v is not None))
    filter_, range_key, offset, page, page_size, mode, sort = _rows_form_common(form)
    source = str(form.get("source", "manual"))
    entity = _require_entity(entity_id)
    deleted_total = 0

    def delete_locked() -> HTMLResponse:
        nonlocal deleted_total
        with storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            to_mark = timestamps
            marked_values = row_values
            if source == "duplicates":
                # Die Vorschau kann veraltet sein (Duplikate inzwischen anderswo
                # entfernt, Bestätigung doppelt abgeschickt): ein Zeitstempel würde
                # dann ein zweites Mal markiert und blendete auch das letzte
                # verbliebene Vorkommen aus. Deshalb unter der Sperre neu bestimmen,
                # wie es auch die Sammelaktion tut; die Zeitstempel aus dem Formular
                # zählen hier nicht.
                now = datetime.now(TZ)
                effective_offset = 0 if range_key == "all" else min(offset, 0)
                window_start, window_end = cleanup_stats.rows_window(
                    range_key, effective_offset, now, entity["first_ts"], TZ
                )
                to_mark = [ts for ts, _value in cleanup.duplicate_rows_in_window(DATA_DIR, index, entity_id, window_start.timestamp(), window_end.timestamp(), TZ, now)]
                marked_values = [None] * len(to_mark)
            cleanup.soft_delete(index, entity_id, to_mark, source=source, values=marked_values)
            deleted_total = len(to_mark)
            return _rows_fragment(
                request, entity_id, filter_, range_key, offset, page, page_size, mode, sort,
                deleted_count=len(to_mark) or None,
            )

    result = delete_locked()
    if deleted_total:
        _background.invalidate_purge_preview()
    return result


def _state_options(entity_id: str) -> list[dict]:
    """Bekannte Zustände einer Zustands-Entität für Anzeige und Korrigieren:
    ``{idx, text, label}``, label = HA-Übersetzung oder Rohwert."""
    options = []
    for item in query_mod.state_legend(index, entity_id):
        if item["idx"] < 0:
            options.append({"idx": item["idx"], "text": item["text"], "label": tr("nicht verfügbar")})
        else:
            options.append({"idx": item["idx"], "text": item["text"], "label": item["label"] or item["text"]})
    return options


def _require_finite(*numbers: float) -> None:
    """NaN/Infinity ließen sich nicht mehr korrigieren (NaN == NaN ist nie wahr) und stünden in
    Rollups und Statistik; die Aufnahme prüft das ebenfalls (isfinite)."""
    if not all(math.isfinite(number) for number in numbers):
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zahlenwert in der Anfrage."))


class _AddValueBody(BaseModel):
    ts: float
    value: float


@app.post("/entities/{entity_id}/rows/add")
@_storage_locked(lambda args: args["entity_id"])
def add_row(entity_id: str, body: _AddValueBody) -> dict:
    """Bearbeitungsbereich, Reiter "Hinzufügen" — fügt einen einzelnen Rohwert
    nachträglich ein (Konzept-Erweiterung), z. B. um eine Lücke zu schließen.
    Reines JSON statt Formular/htmx-Fragment wie bei /rows/delete: der
    "Hinzufügen"-Reiter zeigt keine Zeilen-Tabelle, die neu geladen werden
    müsste — nur eine Erfolgsmeldung im Formular selbst (siehe cleanup.html)."""
    entity = _require_entity(entity_id)
    if entity["aggregation_type"] == "state":
        raise HTTPException(status_code=400, detail=tr("Hinzufügen ist für Zustände nicht verfügbar"))
    _require_finite(body.ts, body.value)
    now = datetime.now(TZ)
    if body.ts < MIN_EVENT_TS or body.ts > now.timestamp() + 3600:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitstempel"))
    started_at = time.time()
    cleanup.add_raw_value(DATA_DIR, index, entity_id, body.ts, body.value, TZ, now=now)
    index.log_entity_action(
        entity_id, "add", "manual", started_at, time.time(), "success", 1, json.dumps({"ts": body.ts, "value": body.value})
    )
    return {"ok": True}


class _CorrectValueBody(BaseModel):
    ts: float
    old_value: float
    new_value: float


@app.post("/entities/{entity_id}/rows/correct")
@_storage_locked(lambda args: args["entity_id"])
def correct_row(entity_id: str, body: _CorrectValueBody) -> dict:
    """Bearbeitungsbereich, Reiter "Korrigieren" — ändert den Wert EINES
    vorhandenen Rohwerts, identifiziert über (ts, old_value) genau wie die
    Zeile, die der Reiter gerade anzeigt (siehe cleanup.py
    correct_raw_value() für die Duplikat-Vorsicht bei mehreren Vorkommen
    desselben Zeitstempels). Wie /rows/add reines JSON statt htmx-Fragment —
    der Aufrufer (cleanup.html) triggert nach Erfolg selbst ein Neuladen von
    #controls, damit die Tabelle den neuen Wert zeigt."""
    entity = _require_entity(entity_id)
    _require_finite(body.ts, body.old_value, body.new_value)
    if entity["aggregation_type"] == "state" and body.new_value not in {
        float(option["idx"]) for option in _state_options(entity_id)
    }:
        raise HTTPException(status_code=400, detail=tr("Unbekannter Zustand"))
    started_at = time.time()
    changed = cleanup.correct_raw_value(
        DATA_DIR, index, entity_id, body.ts, body.old_value, body.new_value, TZ
    )
    if not changed:
        raise HTTPException(status_code=404, detail=tr("Kein passender Rohwert gefunden (evtl. zwischenzeitlich geändert)"))
    index.log_entity_action(
        entity_id, "correct", "manual", started_at, time.time(), "success", rows_affected=1,
        detail=json.dumps({"ts": body.ts, "old": body.old_value, "new": body.new_value}),
    )
    return {"ok": True}


class _CompactValuesBody(BaseModel):
    start_ts: float
    end_ts: float
    target_resolution: str


def _validate_compact_body(entity_id: str, body: _CompactValuesBody) -> None:
    if body.target_resolution not in COMPACT_TARGET_LABELS or body.target_resolution == "off":
        raise HTTPException(status_code=400, detail=tr("Ungültiges Verdichtungsziel"))
    # nan/inf: Pydantic nimmt sie an, ein Ablehnen dort erzeugte HTTP 500 (die Fehlerantwort kann NaN nicht ausgeben).
    if not (math.isfinite(body.start_ts) and math.isfinite(body.end_ts)) or body.end_ts <= body.start_ts:
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))


@app.post("/entities/{entity_id}/rows/compact/preview")
def compact_rows_preview(entity_id: str, body: _CompactValuesBody) -> dict:
    """Bearbeitungsbereich, Reiter "Verdichten" — Zeilenzahl vorher/geschätzt
    danach, bevor der Nutzer bestätigt (siehe cleanup.preview_compact_raw_values()).
    Rein lesend, deshalb ohne @_storage_locked: dieselbe Nichtsperre wie bei
    der Bereinigungs-Vorschau (settings/purge/preview). Synchron statt async
    wie /rows/add — FastAPI bedient einen "def"-Pfad ohnehin über den
    Thread-Pool, kein zusätzliches await nötig."""
    _require_entity(entity_id)
    _validate_compact_body(entity_id, body)
    try:
        return cleanup.preview_compact_raw_values(
            DATA_DIR, index, entity_id, body.start_ts, body.end_ts, body.target_resolution, TZ,
        )
    except cleanup.CompactionError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.post("/entities/{entity_id}/rows/compact")
@_storage_locked(lambda args: args["entity_id"])
def compact_rows(entity_id: str, body: _CompactValuesBody) -> dict:
    """Bearbeitungsbereich, Reiter "Verdichten" — verdichtet bereits
    archivierte Monate im angegebenen Zeitraum auf target_resolution
    (Roadmap 1.16/Verdichten, siehe cleanup.compact_raw_values()). Reines
    JSON wie /rows/add, nicht umkehrbar. @_storage_locked braucht einen
    synchronen Handler (siehe dessen Docstring), deshalb wie /rows/add/
    /rows/correct kein async def."""
    _require_entity(entity_id)
    _validate_compact_body(entity_id, body)
    started_at = time.time()
    try:
        result = cleanup.compact_raw_values(
            DATA_DIR, index, entity_id, body.start_ts, body.end_ts, body.target_resolution, TZ,
        )
    except cleanup.CompactionError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    index.log_entity_action(
        entity_id, "compact", "manual", started_at, time.time(), "success",
        rows_affected=result["rows_before"] - result["rows_after"],
        detail=json.dumps({
            "target_resolution": body.target_resolution,
            "months_compacted": result["months_compacted"],
            "rows_before": result["rows_before"],
            "rows_after": result["rows_after"],
            "stale_markers_removed": result["stale_markers_removed"],
        }),
    )
    logger.info(
        "Manuelle Verdichtung abgeschlossen · event=manual_compaction_completed "
        "entity_id=%s target=%s rows_before=%d rows_after=%d months=%d",
        entity_id, body.target_resolution, result["rows_before"], result["rows_after"],
        len(result["months_compacted"]),
    )
    return {"ok": True, **result}


@app.post("/entities/{entity_id}/rows/undo", response_class=HTMLResponse)
def undo_rows(request: Request, entity_id: str, form: FormData = Depends(_read_form)) -> HTMLResponse:
    _require_entity(entity_id)
    filter_, range_key, offset, page, page_size, mode, sort = _rows_form_common(form)
    # Die Vorschau gibt die Kennung der Charge mit, die sie gezeigt hat: genau
    # die wird zurückgenommen, auch wenn inzwischen eine neuere entstanden ist
    # (Zählerregel, zweiter Tab). Ohne Kennung (älteres Formular) gilt die jüngste.
    batch_at_raw = form.get("batch_at")
    try:
        batch_at = float(batch_at_raw) if batch_at_raw not in (None, "") else None
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=tr("Ungültiger Zahlenwert in der Anfrage.")) from None

    def undo_locked() -> HTMLResponse:
        with storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            if batch_at is None:
                cleanup.undo_last_delete(index, entity_id)
            else:
                cleanup.undo_delete_batch(index, entity_id, batch_at)
            return _rows_fragment(request, entity_id, filter_, range_key, offset, page, page_size, mode, sort)

    return undo_locked()


_UNDO_PREVIEW_LIMIT = 50


@app.post("/entities/{entity_id}/rows/undo-preview", response_class=HTMLResponse)
def undo_preview(request: Request, entity_id: str, form: FormData = Depends(_read_form)) -> HTMLResponse:
    """Zeigt, was "Rückgängig" wiederherstellen würde, ohne etwas zu ändern —
    analog zu duplicates_preview() oben: der eigentliche Undo läuft weiterhin
    über /rows/undo, jetzt aber erst nach Bestätigung statt direkt beim ersten
    Klick. Zeigt genau die zuletzt weich gelöschte Charge (gleicher
    deleted_at-Zeitstempel, siehe Index.get_last_deleted_batch())."""
    entity = _require_entity(entity_id)
    decimals_int = decimals_to_int(entity["decimals"])
    filter_, range_key, offset, page, page_size, mode, sort = _rows_form_common(form)

    def load_preview() -> tuple[float | None, list[float], list[tuple[float, float]]]:
        with storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            batch_at = index.last_deleted_at(entity_id)
            batch = index.get_last_deleted_batch(entity_id)
            # Die Vorschau zeigt nur die neuesten Zeilen: nicht jeden Monat der ganzen Charge lesen.
            return batch_at, batch, cleanup.get_raw_values_for_timestamps(DATA_DIR, entity_id, sorted(batch)[-_UNDO_PREVIEW_LIMIT:], TZ)

    batch_at, batch_timestamps, values = load_preview()
    preview_rows = [
        {
            "formatted_value": format_value(value, decimals_int),
            "formatted_ts": formats.format_datetime(datetime.fromtimestamp(ts, TZ)),
        }
        for ts, value in list(reversed(values))[:_UNDO_PREVIEW_LIMIT]
    ]

    return templates.TemplateResponse(
        request,
        "_undo_preview.html",
        {
            "entity_id": entity_id,
            "total_to_restore": len(batch_timestamps),
            "batch_at": batch_at,
            "preview_rows": preview_rows,
            "truncated": max(0, len(batch_timestamps) - _UNDO_PREVIEW_LIMIT),
            "filter": filter_,
            "range": range_key,
            "offset": offset,
            "page": page,
            "page_size": page_size,
        },
    )


_DUPLICATES_PREVIEW_LIMIT = 50


@app.post("/entities/{entity_id}/rows/duplicates-preview", response_class=HTMLResponse)
def duplicates_preview(request: Request, entity_id: str, form: FormData = Depends(_read_form)) -> HTMLResponse:
    """Berechnet, was "Duplikate automatisch entfernen" löschen würde, ohne
    etwas zu schreiben (Konzept Abschnitt 04) — zeigt die betroffenen Zeilen
    zur Bestätigung, bevor der eigentliche Löschvorgang (weiterhin über
    /rows/delete, mit denselben Zeitstempeln als versteckte Formularfelder)
    ausgelöst wird. Läuft immer über den ganzen aktuellen Zeitraum (range/offset),
    unabhängig vom gerade aktiven Filter-Chip — Duplikate müssen unter allen
    Zeilen gesucht werden, nicht nur den z. B. gerade nach "Ausreißer" gefilterten."""
    entity = _require_entity(entity_id)
    decimals_int = decimals_to_int(entity["decimals"])
    filter_, range_key, offset, page, page_size, mode, sort = _rows_form_common(form)
    now = datetime.now(TZ)
    offset = 0 if range_key == "all" else min(offset, 0)
    window_start, window_end = cleanup_stats.rows_window(range_key, offset, now, entity["first_ts"], TZ)

    def load_to_delete() -> list[tuple[float, float]]:
        with storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            return cleanup.duplicate_rows_in_window(DATA_DIR, index, entity_id, window_start.timestamp(), window_end.timestamp(), TZ, now)

    # duplicate_rows_to_delete() braucht rows weiterhin aufsteigend nach
    # (Zeitstempel, Wert) — erst für die Anzeige unten drehen wir auf
    # neueste-zuerst um (Konzept: Listen mit Werten generell neueste oben).
    to_delete = load_to_delete()
    preview_rows = [
        {
            "ts": ts,
            "formatted_value": format_value(value, decimals_int),
            "formatted_ts": formats.format_datetime(datetime.fromtimestamp(ts, TZ)),
        }
        for ts, value in list(reversed(to_delete))[:_DUPLICATES_PREVIEW_LIMIT]
    ]

    return templates.TemplateResponse(
        request,
        "_duplicates_preview.html",
        {
            "entity_id": entity_id,
            "total_to_delete": len(to_delete),
            "affected": len(to_delete) + len({ts for ts, _ in to_delete}),
            "preview_rows": preview_rows,
            "truncated": max(0, len(to_delete) - _DUPLICATES_PREVIEW_LIMIT),
            "filter": filter_,
            "range": range_key,
            "offset": offset,
            "page": page,
            "page_size": page_size,
        },
    )


_REPETITIONS_PREVIEW_LIMIT = 50


@app.post("/entities/{entity_id}/rows/repetitions-preview", response_class=HTMLResponse)
def repetitions_preview(request: Request, entity_id: str, form: FormData = Depends(_read_form)) -> HTMLResponse:
    """Zeigt gerundet gleiche Folgewerte vor dem Soft-Delete zur Bestätigung."""
    entity = _require_entity(entity_id)
    decimals_int = decimals_to_int(entity["decimals"])
    filter_, range_key, offset, page, page_size, mode, sort = _rows_form_common(form)
    now = datetime.now(TZ)
    offset = 0 if range_key == "all" else min(offset, 0)
    window_start, window_end = cleanup_stats.rows_window(range_key, offset, now, entity["first_ts"], TZ)

    def load_preview() -> tuple[int, list[tuple[float, float]]]:
        with storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            rows = cleanup.iter_raw_rows(
                DATA_DIR, index, entity_id,
                window_start.timestamp(), window_end.timestamp(), TZ, now=now
            )
            newest: deque[tuple[float, float]] = deque(maxlen=_REPETITIONS_PREVIEW_LIMIT)
            total = 0
            for row in cleanup.iter_repeated_rows(rows, value_filter_decimals(entity)):
                newest.append(row)
                total += 1
            return total, list(reversed(newest))

    total_to_delete, newest_rows = load_preview()
    preview_rows = [
        {
            "formatted_value": format_value(value, decimals_int),
            "formatted_ts": formats.format_datetime(datetime.fromtimestamp(ts, TZ)),
        }
        for ts, value in newest_rows
    ]

    return templates.TemplateResponse(
        request,
        "_repetitions_preview.html",
        {
            "entity_id": entity_id,
            "total_to_delete": total_to_delete,
            "preview_rows": preview_rows,
            "truncated": max(0, total_to_delete - _REPETITIONS_PREVIEW_LIMIT),
            "filter": filter_,
            "range": range_key,
            "offset": offset,
            "page": page,
            "page_size": page_size,
        },
    )


@app.post("/entities/{entity_id}/rows/repetitions-delete", response_class=HTMLResponse)
def repetitions_delete(request: Request, entity_id: str, form: FormData = Depends(_read_form)) -> HTMLResponse:
    """Verdichtet den gewählten Zeitraum streaming-basiert und soft-delete-sicher."""
    entity = _require_entity(entity_id)
    filter_, range_key, offset, page, page_size, mode, sort = _rows_form_common(form)
    now = datetime.now(TZ)
    offset = 0 if range_key == "all" else min(offset, 0)
    window_start, window_end = cleanup_stats.rows_window(range_key, offset, now, entity["first_ts"], TZ)

    deleted_total = 0

    def delete_locked() -> HTMLResponse:
        nonlocal deleted_total
        with storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            rows = cleanup.iter_raw_rows(
                DATA_DIR, index, entity_id,
                window_start.timestamp(), window_end.timestamp(), TZ, now=now
            )
            batch: list[float] = []
            deleted_at = time.time()
            for ts, _value in cleanup.iter_repeated_rows(rows, value_filter_decimals(entity)):
                batch.append(ts)
                if len(batch) >= 10_000:
                    cleanup.soft_delete(index, entity_id, batch, deleted_at=deleted_at, source="repetitions")
                    deleted_total += len(batch)
                    batch = []
            if batch:
                cleanup.soft_delete(index, entity_id, batch, deleted_at=deleted_at, source="repetitions")
                deleted_total += len(batch)
            return _rows_fragment(
                request, entity_id, filter_, range_key, offset, page, page_size, mode, sort,
                deleted_count=deleted_total or None,
            )

    result = delete_locked()
    if deleted_total:
        _background.invalidate_purge_preview()
    return result


@app.post("/entities/{entity_id}/rows/counter-returning-delete", response_class=HTMLResponse)
def counter_returning_delete(request: Request, entity_id: str, form: FormData = Depends(_read_form)) -> HTMLResponse:
    entity = _require_entity(entity_id)
    args = _rows_form_common(form)
    _filter, range_key, offset = args[:3]
    offset = 0 if range_key == "all" else min(offset, 0)
    window_start, window_end = cleanup_stats.rows_window(range_key, offset, datetime.now(TZ), entity["first_ts"], TZ)
    def run() -> HTMLResponse:
        with storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            n = counter_bulk.mark_entity_returning(
                DATA_DIR, index, TZ, entity_id, (window_start.timestamp(), window_end.timestamp())
            )
            n and _background.invalidate_purge_preview()
            return _rows_fragment(request, entity_id, *args, deleted_count=n or None)
    return run()


# Symcon-/CSV-/Home-Assistant-Import (Upload, Scan, Dry-Run/Start, /import
# selbst) — ausgelagert nach import_routes.py, gleiches Muster wie oben bei
# api_routes.py/report_routes.py (Konzept "main.py-Zeilenbudget", siehe
# test_route_modules.py). _import_service bleibt hier als Modulattribut
# erreichbar, falls andere Stellen (z. B. Tests) direkt darauf zugreifen wollen.
_import_service = ImportService(ImportDependencies(
    data_dir=DATA_DIR,
    tz=TZ,
    index=index,
    coordinator=storage_coordinator,
    templates=templates,
    app_root_context=_app_root_context,
    reports_context=_reports_context,
    run_storage_reconciliation=_background.run_storage_reconciliation,
    symcon_import_dir=SYMCON_IMPORT_DIR,
    csv_import_dir=CSV_IMPORT_DIR,
    symcon_names_path=SYMCON_NAMES_PATH,
    symcon_source_meta_path=SYMCON_SOURCE_META_PATH,
    symcon_scan_cache_path=SYMCON_SCAN_CACHE_PATH,
))
app.include_router(_import_service.router())

# Housekeeping-Bereich (Aufbewahrung, Rotation, Speicherplatz, Duplikate) —
# ganz am Ende eingehängt wie die übrigen ausgelagerten Router. Die
# hereingereichten Funktionen bleiben bewusst hier: sie werden auch vom
# Hintergrund-Scheduler und von der Einstellungsseite gebraucht (siehe
# Modul-Docstring in housekeeping_routes.py).
app.include_router(create_backup_external_router(BackupExternalDependencies(
    index=index, templates=templates, background=_background, tz=TZ, base_dir=BASE_DIR,
    backup_table_context=lambda: _backup_list_context(),
)))
app.include_router(create_restore_router(RestoreDependencies(
    index=index, templates=templates, data_dir=DATA_DIR, backups_dir=BACKUPS_DIR,
    coordinator=storage_coordinator, tz=TZ,
)))
app.include_router(create_export_router(ExportDependencies(
    index=index, data_dir=DATA_DIR, tz=TZ, coordinator=storage_coordinator, templates=templates,
    visible_row_count=_visible_row_count, paginate_meta=_paginate_meta,
)))
app.include_router(create_marked_values_router(MarkedValuesDependencies(
    index=index, data_dir=DATA_DIR, tz=TZ, coordinator=storage_coordinator, templates=templates,
    invalidate_purge_preview=_background.invalidate_purge_preview,
    load_purge_rows=lambda: _background.load_purge_preview()["rows"],
)))
app.include_router(cleanup_course.make_router(index, DATA_DIR, TZ, storage_coordinator))
app.include_router(create_counter_jump_router(CounterJumpDependencies(index, DATA_DIR, TZ, storage_coordinator, templates)))
app.include_router(create_incident_router(IncidentDependencies(
    index=index, data_dir=DATA_DIR, tz=TZ, coordinator=storage_coordinator, templates=templates,
    invalidate_purge_preview=_background.invalidate_purge_preview,
)))
app.include_router(create_housekeeping_router(HousekeepingDependencies(
    data_dir=DATA_DIR,
    tz=TZ,
    index=index,
    coordinator=storage_coordinator,
    base_dir=BASE_DIR, demo_mode_active=DEMO_MODE,
    templates=templates,
    retention_default_time=RETENTION_DEFAULT_TIME,
    retention_default_weekday=RETENTION_DEFAULT_WEEKDAY,
    chart_range_options=_CHART_RANGE_OPTIONS,
    backup_weekday_options=BACKUP_WEEKDAY_OPTIONS,
    retention_progress=_background.retention_progress,
    storage_locked=_storage_locked,
    settings_archivierung_context=_settings_archivierung_context,
    refresh_purge_preview_if_stale=_background.refresh_purge_preview_if_stale,
    invalidate_purge_preview=_background.invalidate_purge_preview,
    refresh_retention_overview_if_stale=_background.refresh_retention_overview_if_stale,
    begin_retention_job=_background.begin_retention_job,
    finish_retention_job=_background.finish_retention_job,
    run_storage_reconciliation=_background.run_storage_reconciliation,
    set_next_retention_run=_background.set_next_retention_run,
    chart_type_label=chart_type_label,
    count_stale_entities=_count_stale_entities,
    load_purge_preview=_background.load_purge_preview,
    load_retention_overview=_background.load_retention_overview,
    # Lambdas statt der Werte: beide werden per global neu gebunden,
    # ein Feldwert wäre für immer das None vom Programmstart.
    host_disk_usage_cached=lambda: _background.host_disk_usage_cached,
    storage_reconcile_last=lambda: _background.storage_reconcile_last,
    run_backup=_background.run_backup,
    backup_progress=_background.backup_progress, backups_dir=BACKUPS_DIR,
    rows_fragment=_rows_fragment, rows_form_common=_rows_form_common,
)))
