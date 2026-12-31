"""Externe Zeitarchiv-API: Authentifizierung, Aufnahme und Abfragen."""

from __future__ import annotations

from .i18n import N_, tr, trn

import logging
import math
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field, ValidationError, model_validator

from . import ai_settings, ha_integration, read_access, selection_jobs, table_period
from .ai_routes import AiDependencies, create_ai_router
from .card_routes import create_card_router
from .energy_routes import create_energy_router
from .export_api_routes import create_export_router
from .selection_routes import create_catalog_router
from .chart_period import stichtag_or_400, stichtag_window
from .chart_types import SERIES_QUERY_KINDS, SERIES_STYLE_TYPES
from .switch_counts import SERIES_METRICS, default_metric, switch_count_entries
from .formatting import decimals_to_int, entity_display_name
from .limits import (
    BUCKET_SECONDS,
    MAX_BUCKET_POINTS,
    MAX_CHART_BUCKET_POINTS,
    MAX_EVENT_TEXT_LENGTH,
    MAX_EVENT_TS,
    MAX_MARKED_RANGES,
    MAX_MULTI_QUERY_ENTITIES,
    MAX_RAW_REQUEST_ROWS,
    MAX_RAW_WINDOW_SECONDS,
    MAX_TABLE_COLUMNS,
    MAX_WRITE_EVENTS,
)
from .logging_setup import log_rate_limited
from .route_support import storage_locked
from .storage import query as query_mod
from .storage import thin as thin_mod
from .storage import timing, write_priority
from .storage.cleanup import ResultLimitExceeded
from .storage.coordinator import StorageCoordinator
from .storage.index import DASHBOARD_TILE_RANGES, Index
from .storage.ingestion import IngestEvent, IngestionService, legacy_event_id
from .storage.paths import ENTITY_ID_MAX_LENGTH, ENTITY_ID_PATTERN, validate_entity_id


logger = logging.getLogger(__name__)
trace_logger = logging.getLogger("zeitarchiv.trace")

WRITE_CAPTURE_TTL_SECONDS = 60 * 60
INGEST_WARNING_MIN_EVENTS = 20
INGEST_DUPLICATE_WARNING_RATIO = 0.50
INGEST_DISCARDED_WARNING_RATIO = 0.95
INGEST_SLOW_BATCH_MS = 1_000.0
# Ab hier wird jedes Paket gemeldet, sonst höchstens eines in fünf Minuten: Gerade die langsamsten fehlten im Protokoll.
INGEST_VERY_SLOW_BATCH_MS = 10_000.0
INGEST_PHASES = ("maintenance_lock", "entity_lock", "index_lock", "index", "search", "rotate", "rollup", "file")

EntityId = Annotated[
    str,
    Field(min_length=3, max_length=ENTITY_ID_MAX_LENGTH, pattern=ENTITY_ID_PATTERN),
]

# Die Trennlinie in diesem Modell (ZG-24): was die NACHRICHT beschreibt, wird
# hier abgelehnt; was die MESSUNG beschreibt, nicht.
#
# Der Grund ist das Verhalten des einzigen echten Clients. Der Queue-Writer der
# Integration wiederholt einen Batch "bis zum Erfolg oder bis zum expliziten
# Stopp" und unterscheidet dabei nicht zwischen 4xx und 5xx. Eine Ablehnung
# hier trifft deshalb nie nur ein Event, sondern hält den kompletten Batch
# dauerhaft fest — und mit ihm die Messwerte aller anderen Entitäten darin.
#
# Für einen kaputten Zeitstempel oder ein NaN wäre das der falsche Tausch: ein
# HA-Sensor, dessen Zustand als "nan" rendert, ist ein Datenzustand, kein
# Protokollfehler, und er kommt wieder. Solche Events sortiert deshalb
# IngestionService._ingest_entity_locked() einzeln als "skipped" aus — der
# Batch läuft weiter, die Quote landet in der bestehenden
# INGEST_DISCARDED_WARNING_RATIO-Warnung.
#
# Ein 100.000 Zeichen langer friendly_name ist dagegen kein Datenzustand,
# sondern ein fehlerhafter Client. Dafür ist 422 die richtige Antwort.
EventText = Annotated[str, Field(max_length=MAX_EVENT_TEXT_LENGTH)]

# Fähigkeiten, die /api/health der Integration meldet. Eine Fähigkeit statt
# eines Versionsvergleichs: Die Integration muss dann keine App-Version
# kennen, ab der etwas geht, und eine Fähigkeit lässt sich auch wieder
# zurücknehmen. "state": /api/write nimmt Text-Zustände (state/state_label).
# "ai": /api/ai/* existiert (ROADMAP 1.31); ob der Zugriff eingeschaltet ist,
# sagt erst die Antwort dort (403 = aus).
# "cards": /api/card/items und /api/card/chart existieren, gespeicherte Charts für
# die Lovelace-Karte. "card_series": /api/card/entities und /api/card/series, die
# Karte ohne gespeichertes Chart. "card_spark": /api/card/spark, die Sparkline unter
# einer Kachelkarte. "card_table": /api/card/table, gespeicherte Tabellen. "card_elements":
# /api/card/elements und /api/card/element, Bausteine der Dashboards Energie und Wetter.
# "energy_months": /api/energy/months, Monatswerte der Energiebilanz für andere Integrationen.
# "energy": /api/energy, Energie einzelner Zähler (z. B. Wallbox) je Stunde, Tag, Monat oder Jahr für andere Integrationen.
# "outages": /api/write nimmt den Ausfall eines Messwerts als state "unavailable"/"unknown" an.
API_CAPABILITIES = (
    "state", "ai", "catalog", "selection", "cards", "card_series", "card_spark", "card_table", "card_elements", "energy_months",
    "energy",
    "outages",
)


class EventIn(BaseModel):
    event_id: str | None = Field(
        default=None, min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$"
    )
    entity_id: EntityId
    domain: EventText
    ts: float
    value: float | None = None
    state_class: EventText | None = None
    unit: EventText | None = None
    friendly_name: EventText | None = None
    # Text-Zustand statt value (Typ "state"). Ältere Apps ignorieren beide
    # Felder stillschweigend — die Integration schickt sie deshalb nur, wenn
    # /api/health die Fähigkeit "state" meldet.
    state: EventText | None = None
    state_label: EventText | None = None
    # Unveränderter Wert, den Home Assistant nur erneut gemeldet hat (state_reported). Die App speichert ihn nur
    # für Entitäten mit Wertänderungsfilter (Lebenszeichen); ältere Apps ignorieren das Feld.
    reported: bool = False
    # Die Integration meldet den Ausfall dieses Messwerts als state "unavailable"/"unknown". Erst damit heißt Stille
    # „unverändert“; ältere Integrationen schicken das Feld nicht.
    outages: bool = False

    @model_validator(mode="after")
    def _value_or_state(self) -> "EventIn":
        # Wie bisher ein fehlendes value: eine Nachricht ohne Messung ist ein
        # Protokollfehler des Clients, kein Datenzustand (siehe oben).
        if self.value is None and self.state is None:
            raise ValueError("value oder state erforderlich")
        return self


class WriteRequest(BaseModel):
    events: list[EventIn] = Field(min_length=1, max_length=MAX_WRITE_EVENTS)


class TableQueryColumn(BaseModel):
    range_key: str
    offset: int = 0
    year_over_year: bool = False
    # "Gleicher Zeitpunkt"-Vergleich (Konzept-Erweiterung Vergleichstabelle):
    # nur sinnvoll/wirksam für offset<0 — siehe query.query_series().
    same_elapsed: bool = False


class TableQueryRequest(BaseModel):
    """Alle Zeitfenster einer Vergleichstabelle in einem Storage-Snapshot."""

    entity_ids: list[EntityId] = Field(min_length=1, max_length=MAX_MULTI_QUERY_ENTITIES)
    columns: list[TableQueryColumn] = Field(min_length=1, max_length=MAX_TABLE_COLUMNS)
    # Stichtag der Zeitraum-Navigation eines Dashboards (JJJJ-MM-TT), siehe
    # chart_period.stichtag_window(). None = heute.
    at: str | None = None
    # Zeitbezug (table_period.py): None relativ zu heute, 0 laufendes Kalenderjahr, sonst das Jahr.
    period_year: int | None = None


@dataclass
class ApiState:
    """Prozesslokaler Diagnosezustand, den auch die Settings-Routen anzeigen."""

    server_started_at: float = field(default_factory=time.time)
    connection_stats: dict = field(default_factory=lambda: {
        "write_requests_ok": 0,
        "auth_failures": 0,
        "last_auth_failure_ts": None,
        # Lese-Token (read_access.py): eigene Zähler, damit die Seite "Verbindung" für die Integration unberührt bleibt.
        "read_requests_ok": 0,
        "last_read_ts": None,
        "read_denied": 0,
        "last_read_denied_ts": None,
        "last_read_denied_reason": None,
    })
    write_capture_lock: threading.Lock = field(default_factory=threading.Lock)
    write_capture: dict = field(default_factory=lambda: {
        "armed": False, "captured_at": None, "expires_at": None, "payload": None,
    })
    entity_trace_lock: threading.Lock = field(default_factory=threading.Lock)
    entity_trace: dict = field(default_factory=lambda: {
        "entity_id": None, "started_at": None, "expires_at": None,
    })


@dataclass(frozen=True)
class ApiDependencies:
    data_dir: Path
    index: Index
    tz: ZoneInfo
    coordinator: StorageCoordinator
    ingestion: IngestionService
    api_token: Callable[[], str]
    app_version: str
    collect_notices: Callable[[], list[dict]]
    latest_backup: Callable[[], dict | None]
    # Grundlage für sensor.zeitarchiv_betriebsmodus (Integration) — siehe
    # DEMO_MODUS_PLAN.md Punkt 11. Default False, damit die zahlreichen
    # Test-Konstruktionsstellen dieser Dataclass (Schreib-/Lese-Endpunkte,
    # die mit Demo-Modus nichts zu tun haben) nicht alle angefasst werden
    # müssen — main.py setzt ihn explizit auf DEMO_MODE.
    demo_mode_active: bool = False


def expire_write_capture(capture: dict, now: float | None = None) -> bool:
    """Entfernt einen abgelaufenen scharfen oder bereits gefüllten Capture."""
    now = time.time() if now is None else now
    expires_at = capture.get("expires_at")
    if expires_at is None or expires_at > now:
        return False
    capture.update(armed=False, captured_at=None, expires_at=None, payload=None)
    return True


def expire_entity_trace(trace: dict, now: float | None = None) -> bool:
    """Setzt einen abgelaufenen Entity-Trace vollständig zurück."""
    now = time.time() if now is None else now
    expires_at = trace.get("expires_at")
    if expires_at is None or expires_at > now:
        return False
    trace.update(entity_id=None, started_at=None, expires_at=None)
    return True


def schedule_write_capture_expiry(state: ApiState) -> None:
    """Löscht einen Capture zum gesetzten Ablaufzeitpunkt auch ohne UI-Poll."""
    with state.write_capture_lock:
        expected_expires_at = state.write_capture.get("expires_at")
    if expected_expires_at is None:
        return

    def expire_if_current() -> None:
        with state.write_capture_lock:
            if state.write_capture.get("expires_at") == expected_expires_at:
                expire_write_capture(state.write_capture, expected_expires_at + 0.001)

    timer = threading.Timer(
        max(0.0, float(expected_expires_at) - time.time()) + 0.01,
        expire_if_current,
    )
    timer.daemon = True
    timer.start()


def log_slow_batch(
    request_id: str, events: int, before_ms: float, duration_ms: float, spent: timing.Timing, slowest: tuple[float, str],
) -> None:
    """Meldet ein langsames Paket und worauf es gewartet hat (Abschnitte: storage/timing.py)."""
    message = (
        "Langsamer Ingest-Batch · event=ingest_batch_slow request_id=%s events=%d duration_ms=%.1f "
        "before_ms=%.1f %s late=%d slowest_entity=%s slowest_ms=%.1f %s"
    )
    args = (
        request_id, events, duration_ms, before_ms, spent.fields(INGEST_PHASES), spent.counts.get("late", 0),
        slowest[1], slowest[0] * 1000, timing.memory_fields(),
    )
    if before_ms + duration_ms >= INGEST_VERY_SLOW_BATCH_MS:
        logger.warning(message, *args)
    else:
        log_rate_limited(logger, logging.WARNING, "ingest_slow_batch", message, *args, interval_seconds=300)


def _validate_entity_id_or_400(entity_id: str) -> None:
    try:
        validate_entity_id(entity_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _table_aggregates(result: dict, empty_is_none: bool = False) -> dict[str, float | None]:
    """Verdichtet eine Chart-Serie auf die sechs Tabellen-Aggregationen.

    ``empty_is_none``: ein Zeitraum ohne einen einzigen Wert liefert für Σ, Ø und
    "Automatisch" ``None`` statt 0 (Tabellen: fehlende Werte nicht als 0 weiterrechnen)."""
    points = result["points"]
    has_values = any(point["value"] is not None for point in points)
    total = sum((point["value"] or 0.0) for point in points)
    average = total / len(points) if points else 0.0
    if result["aggregation_type"] == "standard" and any("covered" in point for point in points):
        # Nach abgedeckter Zeit: Ein angebrochener Monat zählt sonst so viel wie ein voller. Punkte aus alten
        # Rollups ohne diese Angabe zählen wie ein voller Bucket, nur gehaltene Randpunkte gar nicht.
        full = max(point.get("covered", 0.0) for point in points)
        weighted = [
            (point["value"], point.get("covered", 0.0 if point.get("held") else full))
            for point in points if point["value"] is not None
        ]
        weight = sum(seconds for _value, seconds in weighted)
        if weight:
            average = sum(value * seconds for value, seconds in weighted) / weight
    measured = query_mod.points_for_extremes(points)
    minima = [
        point["min"] if point["min"] is not None else point["value"]
        for point in measured
        if point["min"] is not None or point["value"] is not None
    ]
    maxima = [
        point["max"] if point["max"] is not None else point["value"]
        for point in measured
        if point["max"] is not None or point["value"] is not None
    ]
    automatic = total if result["aggregation_type"] in ("counter", "switch") else average
    counts = _count_aggregates(points) if result["aggregation_type"] == "switch" else {}
    # Zuletzt erfasster Wert des Zeitraums (letzter Punkt mit Wert); bei Standard-
    # Linien trägt der Randpunkt am Fensteranfang den Wert auch ohne neue Messung.
    last_values = [point["value"] for point in points if point["value"] is not None]
    if empty_is_none and not has_values:
        automatic = average = total = None
    return {
        "last": last_values[-1] if last_values else None,
        "auto": automatic,
        "avg": average,
        "min": min(minima) if minima else None,
        "max": max(maxima) if maxima else None,
        "sum": total,
        **counts,
    }


def _count_aggregates(points: list[dict]) -> dict[str, float | int | None]:
    """Kennzahlen der Einschaltvorgänge einer Schalter-Serie (ROADMAP 1.74), mit Präfix ``count_``.

    Ein Zeitraum ohne bekannte Anzahl liefert überall None; eine einzige unbekannte Zahl macht auch die Summe und
    den Mittelwert unbekannt (eine Teilsumme wäre falsch niedrig). Min, Max und "zuletzt" kommen aus den bekannten
    Punkten."""
    known = [point["count"] for point in points if point.get("count") is not None]
    complete = bool(points) and len(known) == len(points)
    total = sum(known) if complete else None
    return {
        "count_last": known[-1] if known else None,
        "count_avg": total / len(points) if complete else None,
        "count_min": min(known) if known else None,
        "count_max": max(known) if known else None,
        "count_sum": total,
    }


#: Sparkline-Auflösungen der Werte-Kachel als Bucket-Länge in Sekunden.
#: Spiegelt resampleSparklinePoints() in static/js/dashboard-tiles.js — das
#: Ausdünnen wandert mit /api/entity-stats auf den Server, damit nicht mehr
#: jeder Rohpunkt eines Tages zum Browser übertragen wird, nur um dort
#: verworfen zu werden.
_SPARKLINE_BUCKET_SECONDS = {"raw": 0, "5min": 300, "15min": 900, "30min": 1800, "1h": 3600}

#: Zeiträume, für die Rohwerte überhaupt abgefragt werden. Dieselbe Grenze wie
#: im Optionen-Menü der Entitätsseite (entity_detail.html): darüber sprengt die
#: Punktzahl MAX_RAW_QUERY_POINTS, und ein Monat als Sparkline braucht ohnehin
#: keine Sekundenauflösung — dort sind die Buckets der Abfrage (1 Tag bzw.
#: 1 Monat) die richtige Dichte.
_RAW_CAPABLE_RANGES = ("hour", "day", "week")


def _resample_sparkline(points: list[dict], resolution: str) -> list[dict]:
    """Dünnt Rohpunkte auf einen Punkt je Bucket aus — der jeweils LETZTE des
    Buckets, wie im Browser bisher: er passt gleichermaßen für Messwerte,
    kumulative Zähler und Schalter und lässt den aktuellen Stand intakt."""
    bucket_seconds = _SPARKLINE_BUCKET_SECONDS.get(resolution, 0)
    if not bucket_seconds or len(points) < 2:
        return points
    buckets: dict[int, dict] = {}
    for point in points:
        buckets[int(point["ts"] // bucket_seconds)] = point
    return [buckets[key] for key in sorted(buckets)]


def _duration_noun(seconds: int) -> str:
    """"Stunde", "5 Minuten", "2 Stunden" — für Tooltip-Text, nicht für Rechnen."""
    if seconds % 3600 == 0:
        hours = seconds // 3600
        return trn("Stunde", "{hours} Stunden", hours, hours=hours)
    minutes = max(1, seconds // 60)
    return trn("Minute", "{minutes} Minuten", minutes, minutes=minutes)


_ROLLUP_LEVEL_NOUNS = {"minute": N_("Minute"), "stunde": N_("Stunde"), "tag": N_("Tag"), "monat": N_("Monat"), "jahr": N_("Jahr")}


def _counter_bucket_label(range_key: str) -> str | None:
    """Wie lang ein Bucket bei einem ZÄHLER ist, als Wort für den Tooltip.

    Nur bei Zählern nötig, und nur dort ehrlich: dessen Min/Ø/Max beziehen
    sich auf Bucket-Deltas, "Max" heißt also "stärkster Tag" und nicht
    "größter Messwert". Bei Messwerten wäre der Hinweis irreführend — deren
    Bucket-Min/-Max sind die echten Extremwerte der Rohdaten (das Rollup führt
    min_value/max_value mit), und nur der Durchschnitt hängt überhaupt an der
    Bucket-Größe.

    Aus LIVE_BUCKET_SECONDS/BAR_RESOLUTION abgeleitet statt danebengeschrieben:
    eine zweite Tabelle würde beim nächsten Auflösungswechsel unbemerkt
    veralten und dann etwas Falsches erklären.
    """
    live_seconds = query_mod.LIVE_BUCKET_SECONDS["counter"].get(range_key)
    if live_seconds is not None:
        return _duration_noun(live_seconds)
    return _ROLLUP_LEVEL_NOUNS.get(query_mod.BAR_RESOLUTION.get(range_key, ""))


def _tile_aggregates(result: dict) -> dict[str, float | None]:
    """Die Kennzahlen einer Werte-Kachel aus einer gebucketen Serie.

    Aufsatz auf _table_aggregates(), aber mit zwei Nullungen: was für den
    Entitätstyp keine Aussage ist, kommt gar nicht erst beim Browser an, statt
    dort noch einmal ausgeblendet zu werden.

    * ``sum`` nur bei Zählern und Schaltern — dieselbe Regel wie in der
      Chart-Legende (``hasSum`` in entity_detail.html). Die Summe von
      Momentanwerten (20 °C + 21 °C + …) ist keine Temperatur.
    * ``min``/``max`` nicht bei Schaltern — deren Bucket-Werte sind
      Einschaltsekunden, "kleinster Wert" hieße dort "kürzeste Stunde" und
      wäre als bloße Zahl neben dem Zustand nicht lesbar.

    Bewusst NICHT aus den Rohwerten gerechnet, auch wo diese für die Sparkline
    ohnehin vorliegen: Rohwerte eines Zählers sind Zählerstände, ihre Summe
    wäre eine sinnlose Zahl in der Größenordnung "Zählerstand × Messpunkte".
    Erst query_series() bildet daraus die Bucket-Deltas, deren Summe den
    Verbrauch der Periode ergibt.
    """
    aggregation_type = result.get("aggregation_type")
    values = _table_aggregates(result)
    has_sum = aggregation_type in ("counter", "switch")
    is_switch = aggregation_type == "switch"
    return {
        "min": None if is_switch else values["min"],
        "avg": values["avg"],
        "max": None if is_switch else values["max"],
        "sum": values["sum"] if has_sum else None,
    }


def _tile_state(
    deps: "ApiDependencies", entity_id: str, range_key: str, continuous: bool, now: datetime, anchor: datetime, offset: int,
    window_end: float | None, read_cache: query_mod.QueryReadCache,
) -> dict | None:
    """Alles, was eine Zustands-Kachel zeigt (ROADMAP 1.29): aktueller Zustand
    und seit wann, der Streifen der letzten 24 Stunden, die Anteile der
    letzten sieben Tage (Kachel ab zwei Spalten) und die Dauer je Zustand im
    gewählten Zeitraum (Donut). Alles in einer Runde, damit eine Kachel
    keinen zweiten Request braucht.

    ``window_end``: Ende des gezeigten Zeitraums. Liegt er als Versatz in der
    Vergangenheit, gehören auch Zustand, Streifen und Tage an dieses Ende."""
    state_at = anchor if offset == 0 or window_end is None else datetime.fromtimestamp(window_end, deps.tz)
    strip = query_mod.query_raw_series(
        deps.data_dir, deps.index, entity_id, "day", deps.tz, now, continuous=True, anchor=state_at,
    )
    points = [p for p in strip["points"] if p["value"] is not None]
    if not points:
        return None
    days = query_mod.query_state_shares(
        deps.data_dir, deps.index, entity_id, "week", deps.tz, now, continuous=True, read_cache=read_cache,
        anchor=state_at,
    )
    period = query_mod.query_series(
        deps.data_dir, deps.index, entity_id, range_key, deps.tz, now,
        offset=offset, continuous=continuous, read_cache=read_cache, anchor=anchor,
    )
    durations = query_mod.state_durations(period)
    return {
        "idx": int(round(points[-1]["value"])),
        "last_ts": points[-1]["ts"],
        "since": (
            query_mod.state_since(deps.data_dir, deps.index, entity_id, deps.tz, now, anchor) if offset == 0 else None
        ),
        "states": strip.get("states") or query_mod.state_legend(deps.index, entity_id),
        "strip": [{"ts": p["ts"], "value": p["value"]} for p in points],
        "strip_start": strip["window_start"],
        "strip_end": strip["window_end"],
        "days": [{"ts": p["ts"], "states": p["states"]} for p in days["points"]],
        "durations": [[idx, seconds] for idx, seconds in sorted(durations.items())],
    }


def _table_comparison_aggregates(result: dict) -> dict[str, float | None] | None:
    """Fairer Vergleichswert für eine abgeschlossene "Vor-"Spalte (Vortag/
    Vorwoche/…): dieselben Punkte wie der jetzt immer vollständige
    Hauptwert, aber zusätzlich auf denselben Abstand vom Periodenanfang
    gekappt, den die noch laufende aktuelle Periode gerade hat
    (elapsed_seconds, siehe query_series()) — sonst vergliche z. B. "Tag
    bisher" unfair gegen den ganzen "Vortag" statt gegen "Vortag bis zur
    selben Uhrzeit". None, wenn kein fairer Vergleich angefordert wurde
    (kein same_elapsed, offset>=0, oder year_over_year)."""
    comparison_points = result.get("comparison_points")
    if comparison_points is None:
        return None
    return _table_aggregates({**result, "points": comparison_points}, empty_is_none=True)


def create_api_router(deps: ApiDependencies, state: ApiState) -> APIRouter:
    router = APIRouter()
    def locked(getter):
        return storage_locked(deps.coordinator, getter)

    def check_auth(
        authorization: str | None,
        request_id: str = "-",
        integration_version: str | None = None,
        *,
        missing_token_is_healthcheck: bool = False,
        level: str = "full",
    ) -> read_access.ReadAccess | None:
        """Prüft den Bearer-Token. ``level="full"`` (Standard): nur der Token der Integration. ``level="read"``:
        auch der Lese-Token (read_access.py), wenn der Lesezugriff an ist; dann kommt seine Freigabe zurück, beim
        Token der Integration None. Der Lese-Token auf einer ``full``-Route ergibt 403 mit Code
        ``read_only_token``, bei ausgeschaltetem Lesezugriff 401. Beides zählt im eigenen Zähler
        ``read_denied``, nicht bei den Auth-Fehlern der Integration.

        missing_token_is_healthcheck (nur von /api/health gesetzt): der
        Docker-HEALTHCHECK (siehe healthcheck.py/Dockerfile) fragt diesen
        Endpunkt alle 30s absichtlich OHNE Token ab — dieselbe Ausnahme wie
        in logging_setup.py::log_http_request() für die Zugriffs-Log-Zeile,
        hier zusätzlich für den "Auth-Fehler seit Start"-Zähler und dessen
        Meldung. Ein tatsächlich FALSCHER Token auf /api/health (z. B. aus
        queue_writer.py::_probe_demo_mode()) zählt weiterhin — nur ein
        komplett fehlender Token an diesem einen Endpunkt gilt als Healthcheck,
        kein echtes Auth-Problem."""
        expected = f"Bearer {deps.api_token()}"
        # Als Bytes vergleichen: compare_digest() wirft bei str mit Nicht-ASCII-Zeichen einen TypeError, und den
        # Header kann auf dem öffentlichen Port jeder Client frei wählen (500 statt 401, ohne Auth-Fehlerzähler).
        if authorization is None or not secrets.compare_digest(
            authorization.encode("utf-8", "surrogatepass"), expected.encode("utf-8", "surrogatepass")
        ):
            if authorization is not None and authorization.startswith("Bearer "):
                access = read_access.lookup(deps.index, authorization[len("Bearer "):])
                if access is not None:
                    return read_grant(access, level, request_id)
            if not (missing_token_is_healthcheck and authorization is None):
                state.connection_stats["auth_failures"] += 1
                state.connection_stats["last_auth_failure_ts"] = time.time()
                log_rate_limited(
                    logger,
                    logging.WARNING,
                    "api_auth_failure",
                    "API-Authentifizierung fehlgeschlagen · event=api_auth_failure request_id=%s gesamt_seit_start=%d",
                    request_id,
                    state.connection_stats["auth_failures"],
                    interval_seconds=300,
                )
            raise HTTPException(status_code=401, detail=tr("Ungültiger oder fehlender API-Token"))
        if integration_version:
            ha_integration.record_seen(deps.index, integration_version)
        return None

    def read_grant(access: read_access.ReadAccess, level: str, request_id: str) -> read_access.ReadAccess:
        """Der Lese-Token stimmt. Ob er hier gilt, entscheiden Schalter und Stufe der Route."""
        stats = state.connection_stats
        reason = None
        if not access.enabled:
            reason, status, detail = "disabled", 401, tr("Ungültiger oder fehlender API-Token")
        elif level != "read":
            reason, status = "read_only", 403
            detail = {"code": read_access.CODE_READ_ONLY, "message": tr("Der Lese-Token darf hier nicht zugreifen.")}
        if reason is not None:
            stats["read_denied"] = stats.get("read_denied", 0) + 1
            stats["last_read_denied_ts"] = time.time()
            stats["last_read_denied_reason"] = reason
            log_rate_limited(
                logger, logging.WARNING, "api_read_denied",
                "Lese-Token abgelehnt · event=api_read_denied reason=%s request_id=%s gesamt_seit_start=%d",
                reason, request_id, stats["read_denied"], interval_seconds=300,
            )
            raise HTTPException(status_code=status, detail=detail)
        stats["read_requests_ok"] = stats.get("read_requests_ok", 0) + 1
        stats["last_read_ts"] = time.time()
        log_rate_limited(
            logger, logging.INFO, "api_read",
            "Lesezugriff mit Lese-Token · event=api_read request_id=%s gesamt_seit_start=%d",
            request_id, stats["read_requests_ok"], interval_seconds=300,
        )
        return access

    def parse_series_kinds_or_400(raw: str, allowed: tuple[str, ...] = SERIES_QUERY_KINDS) -> dict[str, str]:
        out: dict[str, str] = {}
        for item in raw.split(","):
            if not item.strip():
                continue
            entity_id, _sep, kind = item.strip().rpartition(":")
            if not entity_id or kind not in allowed:
                raise HTTPException(status_code=400, detail=tr("Ungültige Darstellung je Serie"))
            _validate_entity_id_or_400(entity_id)
            out[entity_id] = kind
        return out

    def validate_window_or_400(
        from_ts: float | None, to_ts: float | None, raw: bool, bucket: int | None, compare: bool, heatmap: bool, columns: bool,
    ) -> bool:
        """True, wenn ein freies Fenster [from_ts, to_ts) angefragt ist. Es gibt nur für Rohwerte und mit fester
        Gruppierung (bucket): Sonst bräuchte es eine Bucket-Größe je Fensterlänge, und Vergleich, Heatmap und Spalten
        haben eigene Fenster."""
        if from_ts is None and to_ts is None:
            return False
        if from_ts is None or to_ts is None:
            raise HTTPException(status_code=400, detail=tr("Beginn und Ende des Fensters gehören zusammen"))
        if not (math.isfinite(from_ts) and math.isfinite(to_ts)):
            raise HTTPException(status_code=400, detail=tr("Ungültiges Zeitfenster"))
        if not (raw or bucket is not None) or compare or heatmap or columns:
            raise HTTPException(status_code=400, detail=tr("Ein freies Zeitfenster gibt es nur für Rohwerte oder mit fester Gruppierung"))
        if not (0 <= from_ts and to_ts <= MAX_EVENT_TS) and bucket is not None:
            raise HTTPException(status_code=400, detail=tr("Ungültiges Zeitfenster"))
        if to_ts - from_ts < 1:
            raise HTTPException(status_code=400, detail=tr("Das Zeitfenster ist zu kurz"))
        if raw and to_ts - from_ts > MAX_RAW_WINDOW_SECONDS:
            raise HTTPException(
                status_code=400,
                detail=tr("Das Zeitfenster ist zu lang (höchstens {days} Tage)", days=MAX_RAW_WINDOW_SECONDS // 86400),
            )
        return True

    def bucket_seconds_or_400(bucket: str | None) -> int | None:
        """Feste Gruppierung in Sekunden. „raw“ liest Linien von Messwerten ungruppiert; Balken brauchen einen Abschnitt und
        stehen auf der feinsten Stufe, deren Sekunden hier zurückkommen."""
        if bucket is None:
            return None
        if bucket == "raw":
            return BUCKET_SECONDS[0]
        if bucket not in {str(step) for step in BUCKET_SECONDS}:
            raise HTTPException(status_code=400, detail=tr("Ungültige Gruppierung"))
        return int(bucket)

    def validate_bucket_or_400(
        bucket: int, unbucketed: bool, seconds: float, entities: int, raw: bool, compare: bool, heatmap: bool, columns: bool,
    ) -> None:
        """Feste Gruppierung: nicht mit anderen Darstellungen und nicht zu fein für das Fenster."""
        if raw or compare or heatmap or columns:
            raise HTTPException(status_code=400, detail=tr("Eine feste Gruppierung geht nicht mit Rohwerten, Vergleich, Heatmap oder Spalten"))
        points = seconds / bucket
        # Eine Stunde Luft: Die Woche der Zeitumstellung im Herbst ist länger als sieben Tage, ein Tag länger als 24 Stunden.
        if unbucketed and seconds > MAX_RAW_WINDOW_SECONDS + 3600:
            raise HTTPException(
                status_code=400,
                detail=tr("Das Zeitfenster ist zu lang (höchstens {days} Tage)", days=MAX_RAW_WINDOW_SECONDS // 86400),
            )
        if points > MAX_BUCKET_POINTS or points * entities > MAX_CHART_BUCKET_POINTS:
            raise HTTPException(status_code=400, detail=tr("Die Gruppierung ist zu fein für diesen Zeitraum"))

    def series_kind(entity, kind: str | None) -> str | None:
        """Linie oder Balken für eine Serie: nur Zähler und Messwerte lassen es zu, sonst gilt die Entitätsart."""
        return kind if entity is not None and entity["aggregation_type"] in SERIES_STYLE_TYPES else None

    def limited_multi_entity_ids(args: dict) -> list[str]:
        ids = [item.strip() for item in args["entity_ids"].split(",") if item.strip()]
        if len(ids) > MAX_MULTI_QUERY_ENTITIES:
            raise HTTPException(
                status_code=413,
                detail=tr("Maximal {MAX_MULTI_QUERY_ENTITIES} Entitäten pro Abfrage", MAX_MULTI_QUERY_ENTITIES=MAX_MULTI_QUERY_ENTITIES),
            )
        return ids

    @router.get("/api/health")
    def health(
        request: Request,
        authorization: str | None = Header(default=None),
        x_zeitarchiv_integration_version: str | None = Header(default=None),
    ) -> dict:
        """`demo_mode` steht seit DEMO_MODUS_REAUTH_PLAN.md im Body — bewusst
        auch bei abgelehntem Token (401): das ist der einzige Endpunkt, den
        eine Integration mit einem gerade abgelehnten Token noch erreichen
        kann, und damit die einzige Stelle, an der sie "Ziel ist im
        Demo-Modus" von "Token wirklich ungültig" unterscheiden kann, bevor
        sie einen Reauth auslöst (siehe queue_writer.py dort). Kein
        Datenleck: keine echten Werte, keine Entity-IDs, kein Token."""
        try:
            check_auth(
                authorization,
                getattr(request.state, "request_id", "-"),
                x_zeitarchiv_integration_version,
                missing_token_is_healthcheck=True,
                level="read",
            )
        except HTTPException as exc:
            exc.detail = {"message": exc.detail, "demo_mode": deps.demo_mode_active}
            raise
        return {
            "status": "ok",
            "version": deps.app_version,
            "demo_mode": deps.demo_mode_active,
            "capabilities": list(API_CAPABILITIES),
        }

    @router.get("/api/notices")
    def notices(
        request: Request,
        authorization: str | None = Header(default=None),
        x_zeitarchiv_integration_version: str | None = Header(default=None),
    ) -> dict:
        """Aktuell aktive, nicht stummgeschaltete Meldungen (siehe notices.py)
        als stabile API — Grundlage für die HA-Integration (Repairs/Entities),
        bewusst dieselbe gefilterte Liste wie im Glocken-Icon der Zeitarchiv-
        UI, damit eine dort stummgeschaltete Meldung nicht in HA weiter nervt."""
        check_auth(
            authorization,
            getattr(request.state, "request_id", "-"),
            x_zeitarchiv_integration_version,
        )
        return {
            "notices": deps.collect_notices(),
            "latest_backup": deps.latest_backup(),
            "demo_mode": deps.demo_mode_active,
            # Auch hier, nicht nur in /api/health: Die Integration fragt
            # /api/health nur beim Start, diesen Endpunkt aber jede Minute —
            # so greift eine neue Fähigkeit nach einem App-Update ohne
            # Neustart von Home Assistant.
            "capabilities": list(API_CAPABILITIES),
            # Zählt jede Änderung am KI-Zugriff hoch: Ändert sich der Wert, holt
            # die Integration /api/ai/config neu (siehe ai_settings.py).
            "ai_config_rev": ai_settings.config_rev(deps.index),
            # Dasselbe für die Aufträge des Auswahl-Assistenten (ROADMAP 1.33):
            # ändert sich der Wert, holt die Integration /api/selection/jobs.
            "selection_rev": selection_jobs.rev(deps.data_dir),
        }

    def require_write_auth(
        request: Request,
        authorization: str | None = Header(default=None),
        x_zeitarchiv_integration_version: str | None = Header(default=None),
    ) -> None:
        check_auth(authorization, getattr(request.state, "request_id", "-"), x_zeitarchiv_integration_version)

    # Der Token wird als Abhängigkeit geprüft: FastAPI führt sie vor der Schema-Validierung des Bodys aus. Ein
    # Client ohne gültigen Token bekommt so 401 statt einer 422 mit den Feldern des Schemas.
    @router.post("/api/write", dependencies=[Depends(require_write_auth)])
    def write(payload: WriteRequest, request: Request) -> dict:
        request_id = getattr(request.state, "request_id", "-")
        state.connection_stats["write_requests_ok"] += 1
        now = time.time()
        captured_now = False
        with state.write_capture_lock:
            expire_write_capture(state.write_capture, now)
            if state.write_capture["armed"]:
                state.write_capture.update(
                    armed=False,
                    captured_at=now,
                    expires_at=now + WRITE_CAPTURE_TTL_SECONDS,
                    payload=payload.model_dump(),
                )
                captured_now = True
        if captured_now:
            schedule_write_capture_expiry(state)

        with state.entity_trace_lock:
            expire_entity_trace(state.entity_trace, now)
            trace_entity = state.entity_trace["entity_id"]
            trace_active = bool(trace_entity) and (state.entity_trace["expires_at"] or 0) > now

        counts = {"written": 0, "skipped": 0, "filtered": 0, "duplicate": 0, "recovered": 0}
        # Über den ganzen Batch geteilt statt je Event neu: verhindert, dass
        # ein Duplikat-Sturm (viele Events derselben Entität/desselben
        # Zeitstempels, z. B. eine hängende Integrations-Wiederholung)
        # dieselbe Archiv-Monatsdatei bei jedem einzelnen Event erneut liest
        # (siehe _timestamp_exists() in storage/ingestion.py) — gemessen an
        # einem echten Vorfall: 100 Duplikate à ~850 ms statt weniger ms nach
        # dem ersten Treffer.
        archive_cache: dict[tuple[str, float], bool] = {}
        started = time.perf_counter()
        slowest = (0.0, "-")
        spent: timing.Timing | None = None
        try:
            with write_priority.writing(), timing.track() as spent:
                # Wiederholt Home Assistant ein Paket, sind dessen Werte schon gespeichert: ein Zugriff statt mehrerer je Wert.
                with timing.phase("index"):
                    known = deps.index.completed_ingest_events([event.event_id for event in payload.events if event.event_id])
                for event in payload.events:
                    event_started = time.perf_counter()
                    event_data = event.model_dump()
                    # state/state_label nur in den Hash, wenn gesetzt: sonst
                    # änderte sich die Übergangs-ID alter Integrationen ohne
                    # event_id mit diesem Update, und ein Retry über das Update
                    # hinweg würde doppelt gespeichert.
                    event_id = event.event_id or legacy_event_id({
                        key: value for key, value in event_data.items()
                        if key != "event_id"
                        and not (key in ("state", "state_label") and value is None)
                        and not (key in ("reported", "outages") and not value)
                    })
                    if known.get(event_id) == (event.entity_id, event.ts):
                        result = "duplicate"
                    else:
                        result = deps.ingestion.ingest(IngestEvent(event_id=event_id, **{
                            key: value for key, value in event_data.items() if key != "event_id"
                        }), archive_cache)
                    counts[result] += 1
                    slowest = max(slowest, (time.perf_counter() - event_started, event.entity_id))
                    if trace_active and event.entity_id == trace_entity:
                        trace_logger.debug(
                            "Entity-Trace · event=entity_trace request_id=%s entity_id=%s "
                            "event_id=%s ts=%s time=%s value=%s state=%r unit=%s domain=%s result=%s",
                            request_id,
                            event.entity_id,
                            event_id[:12],
                            event.ts,
                            datetime.fromtimestamp(event.ts, deps.tz).isoformat(timespec="milliseconds"),
                            event.value,
                            event.state,
                            event.unit or "—",
                            event.domain,
                            result,
                        )
        except Exception:
            logger.exception(
                "Ingest-Batch fehlgeschlagen · event=ingest_batch_failed request_id=%s events=%d duration_ms=%.1f %s",
                request_id,
                len(payload.events),
                (time.perf_counter() - started) * 1000,
                spent.fields(INGEST_PHASES) if spent is not None else "",
            )
            raise
        duration_ms = (time.perf_counter() - started) * 1000
        throughput = len(payload.events) / max(duration_ms / 1000, 0.001)
        logger.debug(
            "Schreibbatch verarbeitet · event=ingest_batch_completed request_id=%s "
            "events=%d written=%d skipped=%d filtered=%d duplicate=%d recovered=%d "
            "duration_ms=%.1f events_per_second=%.1f",
            request_id,
            len(payload.events),
            counts["written"],
            counts["skipped"],
            counts["filtered"],
            counts["duplicate"],
            counts["recovered"],
            duration_ms,
            throughput,
        )
        event_count = len(payload.events)
        # Vor dem Speichern: Übertragung, Prüfung des Tokens und Warten auf einen freien Thread.
        before_ms = (started - getattr(request.state, "started", started)) * 1000
        if before_ms + duration_ms >= INGEST_SLOW_BATCH_MS:
            log_slow_batch(request_id, event_count, before_ms, duration_ms, spent, slowest)
        if event_count >= INGEST_WARNING_MIN_EVENTS:
            duplicate_ratio = counts["duplicate"] / event_count
            discarded_ratio = (counts["filtered"] + counts["skipped"]) / event_count
            if duplicate_ratio >= INGEST_DUPLICATE_WARNING_RATIO:
                deps.ingestion.record_duplicate_ratio_event()
                log_rate_limited(
                    logger,
                    logging.WARNING,
                    "ingest_duplicate_ratio",
                    "Hohe Duplikatquote im Ingest · event=ingest_duplicate_ratio request_id=%s "
                    "events=%d duplicate=%d ratio=%.3f",
                    request_id,
                    event_count,
                    counts["duplicate"],
                    duplicate_ratio,
                    interval_seconds=300,
                )
            if discarded_ratio >= INGEST_DISCARDED_WARNING_RATIO:
                log_rate_limited(
                    logger,
                    logging.WARNING,
                    "ingest_discarded_ratio",
                    "Hohe Filterquote im Ingest · event=ingest_discarded_ratio request_id=%s "
                    "events=%d filtered=%d skipped=%d ratio=%.3f",
                    request_id,
                    event_count,
                    counts["filtered"],
                    counts["skipped"],
                    discarded_ratio,
                    interval_seconds=300,
                )
        return counts

    @router.get("/api/query")
    @locked(lambda args: args["entity_id"])
    def api_query(
        entity_id: str,
        range: str = Query("day", alias="range"),
        offset: int = 0,
        continuous: bool = False,
        compare: bool = False,
        compare_mode: str = "previous",
        raw: bool = False,
        chart_type: str | None = None,
        marked: bool = False,
        heatmap: bool = False,
        columns: bool = False,
        px: int = 0,
    ) -> dict:
        _validate_entity_id_or_400(entity_id)
        if chart_type not in (None, "line", "bar"):
            raise HTTPException(status_code=400, detail=tr("Ungültiger Diagrammtyp"))
        if heatmap and range not in query_mod.STATE_HEATMAP_RANGES:
            raise HTTPException(status_code=400, detail=tr("Die Heatmap gibt es erst ab dem Zeitraum Monat"))
        if columns and range not in query_mod.STATE_COLUMNS_RANGES:
            raise HTTPException(status_code=400, detail=tr("Die Spalten gibt es nur für Jahr und Dekade"))
        if columns and px <= 0:
            raise HTTPException(status_code=400, detail=tr("Die Breite in Bildpunkten fehlt"))
        now = datetime.now(deps.tz)
        # Ein Cache für beide Abfragen dieses Requests: Mit "Vergleichen" wird
        # dieselbe Entität zweimal abgefragt, nur mit verschobenem Fenster —
        # ohne ihn liest der zweite Aufruf jahr.parquet/monat.parquet erneut.
        # Gemessen bei Zeitraum "Dekade": 81,6 -> 6,9 ms. query_raw_series()
        # nimmt bewusst keinen: Rohwerte gibt es nur für kurze Zeiträume, die
        # keine groben Rollup-Stufen anfassen.
        read_cache = query_mod.QueryReadCache()
        # Kein frühes return im raw-Zweig mehr: die Markierungen unten gelten
        # für beide Pfade, und ein zweiter Ausgang hätte sie im
        # Rohwert-Modus stillschweigend übersprungen — ausgerechnet dort, wo
        # sie am genauesten sitzen.
        if columns:
            entity = deps.index.get_entity(entity_id)
            if entity is not None and entity["aggregation_type"] != query_mod.STATE_TYPE:
                raise HTTPException(status_code=400, detail=tr("Die Spalten gibt es nur für Zustands-Entitäten"))
            result = query_mod.query_state_columns(
                deps.data_dir, deps.index, entity_id, range, deps.tz, now, px,
                offset=offset, continuous=continuous, read_cache=read_cache,
            )
        elif heatmap:
            entity = deps.index.get_entity(entity_id)
            if entity is not None and entity["aggregation_type"] != query_mod.STATE_TYPE:
                raise HTTPException(status_code=400, detail=tr("Die Heatmap gibt es nur für Zustands-Entitäten"))
            result = query_mod.query_state_heatmap(
                deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                offset=offset, continuous=continuous, read_cache=read_cache,
            )
        elif raw:
            result = query_mod.query_raw_series(
                deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                offset=offset, continuous=continuous,
            )
        else:
            result = query_mod.query_series(
                deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                offset=offset, continuous=continuous, chart_type=chart_type,
                read_cache=read_cache,
            )
        if compare and not raw and not heatmap and not columns:
            compare_result = query_mod.query_series(
                deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                offset=offset if compare_mode == "year" else offset - 1,
                continuous=continuous,
                year_over_year=compare_mode == "year", full_period=True,
                chart_type=chart_type,
                read_cache=read_cache,
            )
            result.update(
                compare_points=compare_result["points"],
                compare_window_start=compare_result["window_start"],
                compare_window_end=compare_result["window_end"],
            )
        # Zur Löschung markierte Bereiche — nur auf Anforderung, obwohl sie
        # billig sind (reine Index-Abfrage, kein Zugriff auf Hot Buffer oder
        # Archiv): ein Feld, das fast immer leer ist, gehört nicht in jede
        # Antwort. Hier und nicht in query_series()/query_raw_series(), damit
        # beide Pfade dieselbe Ergänzung bekommen, ohne sie zweimal einzubauen.
        if marked:
            bereiche, gesamt = query_mod.marked_ranges_in_window(
                deps.index, entity_id,
                result["window_start"], result["window_end"], MAX_MARKED_RANGES,
            )
            result["marked_ranges"] = bereiche
            result["marked_total"] = gesamt
        return result

    @router.get("/api/query-multi")
    @locked(limited_multi_entity_ids)
    def api_query_multi(
        entity_ids: str,
        range: str = Query("day", alias="range"),
        offset: int = 0,
        continuous: bool = False,
        year_over_year: bool = False,
        compare: bool = False,
        compare_mode: str = "previous",
        raw: bool = False,
        previous_years: int = 1,
        at: str | None = None,
        heatmap: bool = False,
        columns: bool = False,
        px: int = 0,
        kinds: str = "",
        metrics: str = "",
        from_ts: float | None = None,
        to_ts: float | None = None,
        bucket: str | None = None,
    ) -> dict:
        # from_ts/to_ts: freies Fenster [from_ts, to_ts) in Unix-Sekunden, nur für Rohwerte und mit bucket (Zoom auf der
        # Chart-Seite). bucket: feste Abschnitte in Sekunden (BUCKET_SECONDS) statt der des Zeitraums oder „raw“.
        # kinds: Darstellung je Serie („entity_id:bar,entity_id:line“); ohne Eintrag gilt die Entitätsart.
        # metrics: Schalter als Anzahl der Einschaltungen („entity_id:count“) oder Dauer und Anzahl („entity_id:both“).
        # at: Stichtag der Zeitraum-Navigation eines Dashboards — verschiebt
        # Bezugszeitpunkt bzw. Versatz, alles Weitere (Vergleich, Langzeit)
        # rechnet unverändert relativ dazu.
        # now bleibt die echte Uhrzeit (Archiv oder Hot Buffer?), anchor legt nur das Fenster fest.
        now = datetime.now(deps.tz)
        anchor, shift = stichtag_window(range, continuous, stichtag_or_400(at), now)
        offset += shift
        ids = limited_multi_entity_ids({"entity_ids": entity_ids})
        for entity_id in ids:
            _validate_entity_id_or_400(entity_id)
        kind_of = parse_series_kinds_or_400(kinds)
        metric_of = parse_series_kinds_or_400(metrics, SERIES_METRICS)
        unbucketed = bucket == "raw"
        bucket_seconds = bucket_seconds_or_400(bucket)
        free_window = validate_window_or_400(from_ts, to_ts, raw, bucket_seconds, compare, heatmap, columns)
        if bucket_seconds is not None:
            if free_window:
                seconds = to_ts - from_ts
            else:
                period = query_mod.period_window(range, anchor, deps.tz, offset, continuous)
                seconds = period[1] - period[0]
            validate_bucket_or_400(bucket_seconds, unbucketed, seconds, len(ids), raw, compare, heatmap, columns)
        if heatmap and range not in query_mod.STATE_HEATMAP_RANGES:
            raise HTTPException(status_code=400, detail=tr("Die Heatmap gibt es erst ab dem Zeitraum Monat"))
        if columns and range not in query_mod.STATE_COLUMNS_RANGES:
            raise HTTPException(status_code=400, detail=tr("Die Spalten gibt es nur für Jahr und Dekade"))
        if columns and px <= 0:
            raise HTTPException(status_code=400, detail=tr("Die Breite in Bildpunkten fehlt"))
        if previous_years < 0:
            raise HTTPException(status_code=400, detail=tr("Ungültige Anzahl Vergleichsjahre"))
        # Mehrjahresvergleich (compare_mode "longterm", im Chart-Editor
        # "Langzeit"): nur Zeitraum "Jahr", genau eine Entität, kalendarisch —
        # bei mehr Entitäten wüchse der Aufwand mit Entitäten mal Jahren, und
        # ein rollierendes Fenster hat keine Kalendermonate, die sich
        # übereinanderlegen ließen. previous_years = Zahl der Vorjahre, 0 heißt
        # "alle". Die übliche Vergleichsreihe (compare_points) entfällt dann,
        # die Vorjahre stehen in "years".
        multi_year = (
            compare and not raw and compare_mode == "longterm" and range == "year"
            and not continuous and len(ids) == 1
        )
        read_cache = query_mod.QueryReadCache() if multi_year else None

        def is_state(entity_id: str) -> bool:
            entity = deps.index.get_entity(entity_id)
            return entity is not None and entity["aggregation_type"] == query_mod.STATE_TYPE

        def read_raw_entity(entity_id: str, budget, moment: datetime, width: int) -> dict:
            if free_window:
                return query_mod.query_raw_window(
                    deps.data_dir, deps.index, entity_id, from_ts, to_ts, deps.tz, moment, px=width, budget=budget,
                )
            return query_mod.query_raw_series(
                deps.data_dir, deps.index, entity_id, range, deps.tz, moment,
                offset=offset, continuous=continuous, anchor=anchor, budget=budget,
            )

        def read_raw(wanted: list[str]) -> dict[str, dict]:
            budget = query_mod.RowBudget(MAX_RAW_REQUEST_ROWS)
            results: dict[str, dict] = {}
            first_error: ResultLimitExceeded | None = None
            for entity_id in query_mod.by_density(deps.index, wanted):
                try:
                    results[entity_id] = read_raw_entity(
                        entity_id, budget, datetime.now(deps.tz) if free_window else now, thin_mod.clamp_px(px) if px > 0 else 0,
                    )
                except ResultLimitExceeded as exc:
                    first_error = first_error or exc
                    results[entity_id] = query_mod.raw_limit_result(deps.index, entity_id)
                    if free_window:
                        results[entity_id].update(
                            window_start=from_ts, window_end=max(from_ts, min(to_ts, now.timestamp())),
                            period_end=to_ts, is_current=to_ts > now.timestamp(),
                        )
            # Nichts passt: ein Fehler (413) wie bei einer einzelnen Entität, kein leeres Chart. Beim Zoom (px) bleiben
            # die groben Werte stehen, dort genügt der Vermerk an den Serien.
            if first_error is not None and not (free_window and px > 0) and all(
                result.get("limit_exceeded") for result in results.values()
            ):
                raise first_error
            return results

        def read_buckets() -> dict[str, dict]:
            """Feste Gruppierung mit gemeinsamem Zeilenbudget: Was nicht hineinpasst, bleibt leer, der Rest kommt."""
            budget = query_mod.RowBudget(MAX_RAW_REQUEST_ROWS)
            moment = datetime.now(deps.tz) if free_window else now
            options = {"offset": offset, "continuous": continuous, "anchor": anchor, "window": (from_ts, to_ts) if free_window else None}
            results: dict[str, dict] = {}
            for entity_id in query_mod.by_density(deps.index, ids):
                entity = deps.index.get_entity(entity_id)
                kind = series_kind(entity, kind_of.get(entity_id))
                line = entity is not None and entity["aggregation_type"] == "standard" and kind != "bar"
                try:
                    if unbucketed and line:
                        results[entity_id] = read_raw_entity(entity_id, budget, moment, 0)
                        continue
                    results[entity_id] = query_mod.query_bucket_series(
                        deps.data_dir, deps.index, entity_id, range, bucket_seconds, deps.tz, moment, chart_type=kind, budget=budget, **options,
                    )
                except ResultLimitExceeded:
                    results[entity_id] = query_mod.bucket_limit_result(deps.index, entity_id, range, bucket_seconds, deps.tz, moment, **options)
                    results[entity_id].update(limit_exceeded=True, **({"chart_type": kind} if kind else {}))
            return results

        series = []
        window_start = window_end = period_end = None
        is_current = True
        # Rohwerte vorab, mit einem gemeinsamen Zeilenbudget: Passt eine Entität nicht mehr hinein, kommt der Rest trotzdem.
        raw_results = read_raw([
            entity_id for entity_id in ids if not ((heatmap or columns) and is_state(entity_id))
        ]) if raw else {}
        bucket_results = read_buckets() if bucket_seconds is not None else {}
        for entity_id in ids:
            entity = deps.index.get_entity(entity_id)
            # Hauptabfrage, Vergleichsreihe und „Summe bis zum gleichen Tag“ lesen dieselbe Monats-CSV und dieselben
            # Rollup-Stufen. Der Cache gilt je Entität und nicht je Anfrage: Bei vielen Entitäten läge sonst jede
            # Hot-Datei bis zum Ende der Anfrage im Speicher (auf kleinen Geräten Hunderte MB bei großen Dateien).
            entity_cache = read_cache if read_cache is not None else query_mod.QueryReadCache()
            # Heatmap: nur die Zellen der Zustands-Entitäten; alles andere
            # kommt unverändert, die Oberfläche wirft es für die Heatmap ohnehin
            # heraus (Zustände stehen nie neben anderen Serien).
            if columns and entity is not None and entity["aggregation_type"] == query_mod.STATE_TYPE:
                # Zeitstrahl in Jahr/Dekade: Spalten statt Rohwechseln, die über der Grenze abbrächen.
                result = query_mod.query_state_columns(
                    deps.data_dir, deps.index, entity_id, range, deps.tz, now, px,
                    offset=offset, continuous=continuous, anchor=anchor,
                )
            elif heatmap and entity is not None and entity["aggregation_type"] == query_mod.STATE_TYPE:
                result = query_mod.query_state_heatmap(
                    deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                    offset=offset, continuous=continuous, anchor=anchor,
                )
            elif raw:
                result = raw_results[entity_id]
            elif bucket_seconds is not None:
                result = bucket_results[entity_id]
            else:
                result = query_mod.query_series(
                    deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                    offset=offset, continuous=continuous, year_over_year=year_over_year, anchor=anchor,
                    chart_type=series_kind(entity, kind_of.get(entity_id)), read_cache=entity_cache,
                )
            entry = {
                "entity_id": entity_id,
                "friendly_name": entity_display_name(
                    entity_id,
                    entity["friendly_name"] if entity else None,
                    entity["custom_name"] if entity else None,
                ),
                "unit": (entity["unit"] if entity else None) or "",
                "decimals": decimals_to_int(entity["decimals"]) if entity else None,
                "display_mode": (entity["display_mode"] if entity else None) or "onoff",
                "aggregation_type": result["aggregation_type"],
                "chart_type": result["chart_type"],
                "points": result["points"],
            }
            # Zustands-Entitäten: Zuordnung Index → Text für Legende, Tooltip
            # und CSV (die Oberfläche zeigt nie den Index).
            if free_window and bucket_seconds is not None:
                entry.update(
                    limit_exceeded=bool(result.get("limit_exceeded")),
                    window_start=result["window_start"], window_end=result["window_end"],
                )
            elif free_window:
                entry.update(
                    raw_count=result["raw_count"], thinned=result["thinned"], limit_exceeded=result["limit_exceeded"],
                    window_start=result["window_start"], window_end=result["window_end"],
                )
            elif result.get("limit_exceeded"):
                entry["limit_exceeded"] = True
            if result.get("states") is not None:
                entry["states"] = result["states"]
            if result.get("cells") is not None:
                entry["cells"] = result["cells"]
            if result.get("columns") is not None:
                entry["columns"] = result["columns"]
                entry["dt"] = result["dt"]
            if compare and not raw and compare_mode != "longterm" and not heatmap and not columns:
                compare_result = query_mod.query_series(
                    deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                    offset=offset if compare_mode == "year" else offset - 1,
                    continuous=continuous, anchor=anchor,
                    year_over_year=compare_mode == "year", full_period=True,
                    chart_type=series_kind(entity, kind_of.get(entity_id)), read_cache=entity_cache,
                )
                entry.update(
                    compare_points=compare_result["points"],
                    compare_window_start=compare_result["window_start"],
                    compare_window_end=compare_result["window_end"],
                )
                # Summe „bis zum gleichen Tag“ (Chart-Legende): nur dort, wo es eine Summe gibt
                # (Zähler, Schalter) und die aktuelle Periode noch läuft.
                if result["aggregation_type"] in ("counter", "switch"):
                    cut = query_mod.query_compare_cut(
                        deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                        offset=offset, continuous=continuous, year_over_year=compare_mode == "year",
                        read_cache=entity_cache,
                    )
                    if cut:
                        entry.update(compare_cut_points=cut["points"], compare_cut_end=cut["window_end"])
            if multi_year:
                entry["years"] = query_mod.query_previous_years(
                    deps.data_dir, deps.index, entity_id, deps.tz, now,
                    offset=offset, years=previous_years, read_cache=read_cache,
                )
            if result["aggregation_type"] == "switch":
                # Ohne ausdrückliche Wahl gilt der Anzeigemodus der Entität; die Oberfläche zeigt ihn als Vorgabe.
                entry["default_metric"] = default_metric(entry["display_mode"])
                metric = metric_of.get(entity_id) or entry["default_metric"]
            if not raw and result["aggregation_type"] == "switch" and metric != "duration":
                series.extend(switch_count_entries(entry, metric))
            else:
                series.append(entry)
            if window_start is None and "window_start" in result:
                window_start, window_end = result["window_start"], result["window_end"]
                period_end, is_current = result["period_end"], result["is_current"]
        return {
            "series": series, "window_start": window_start, "window_end": window_end,
            "period_end": period_end, "is_current": is_current,
        }

    @router.get("/api/entity-stats")
    @locked(limited_multi_entity_ids)
    def api_entity_stats(
        entity_ids: str,
        range: str = Query("day", alias="range"),
        continuous: bool = False,
        resolution: str = "raw",
        stats: bool = False,
        at: str | None = None,
    ) -> dict:
        """Alles, was eine Werte-Kachel anzeigt, in einer Runde — für mehrere
        Kacheln gleichzeitig.

        Der Browser holte bisher je Kachel die kompletten Rohpunkte des Tages
        und rechnete daraus aktuellen Wert, Alter und Sparkline. Das skaliert
        weder auf viele Kacheln (ein Request je Kachel) noch auf Zeiträume
        jenseits einer Woche (Rohpunkte eines Jahres). Hier gruppiert der
        Client stattdessen nach (Zeitraum, rollierend, Auflösung) und holt je
        Gruppe einen Request; alle Entitäten einer Gruppe teilen sich denselben
        request-lokalen Lese-Cache, sodass eine gemeinsam genutzte Monats-CSV
        nur einmal geparst wird.

        ``stats=false`` (der Normalfall: Kachel ohne Kennzahlen) macht genau
        das, was der bisherige Roh-Request tat — die gebucketete Zweitabfrage
        entsteht nur für Kacheln, die auch wirklich eine Kennzahl zeigen.
        """
        if range not in DASHBOARD_TILE_RANGES:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))
        if resolution not in _SPARKLINE_BUCKET_SECONDS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Sparkline-Auflösung"))
        ids = list(dict.fromkeys(limited_multi_entity_ids({"entity_ids": entity_ids})))
        for entity_id in ids:
            _validate_entity_id_or_400(entity_id)

        # at: Stichtag der Zeitraum-Navigation, siehe api_query_multi().
        now = datetime.now(deps.tz)
        anchor, offset = stichtag_window(range, continuous, stichtag_or_400(at), now)
        read_cache = query_mod.QueryReadCache()
        # Rohwerte liefern zwei Dinge auf einmal: die Sparkline-Punkte und den
        # aktuellen Wert samt Alter. Jenseits einer Woche gibt es sie nicht,
        # dort übernehmen die Buckets die Sparkline — der aktuelle Wert kommt
        # dann aus einem eigenen, kleinen rollierenden 24-Stunden-Fenster.
        raw_capable = range in _RAW_CAPABLE_RANGES
        series = []
        window_start = window_end = None
        for entity_id in ids:
            entity = deps.index.get_entity(entity_id)
            aggregation_type = entity["aggregation_type"] if entity else None
            points: list[dict] = []
            last_value = last_ts = None

            if raw_capable:
                raw = query_mod.query_raw_series(
                    deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                    offset=offset, continuous=continuous, anchor=anchor,
                )
                points = _resample_sparkline(
                    [p for p in raw["points"] if p["value"] is not None], resolution
                )
                if window_start is None:
                    window_start, window_end = raw["window_start"], raw["window_end"]

            aggregates = None
            if stats or not raw_capable:
                bucketed = query_mod.query_series(
                    deps.data_dir, deps.index, entity_id, range, deps.tz, now,
                    offset=offset, continuous=continuous, read_cache=read_cache, anchor=anchor,
                )
                if stats:
                    aggregates = _tile_aggregates(bucketed)
                if not raw_capable:
                    points = [p for p in bucketed["points"] if p["value"] is not None]
                    if window_start is None:
                        window_start, window_end = bucketed["window_start"], bucketed["window_end"]

            if points and raw_capable:
                last_value, last_ts = points[-1]["value"], points[-1]["ts"]
            else:
                # Bei Monat/Jahr wäre der letzte Bucket-Wert bei einem Zähler
                # ein Tages-/Monatsdelta, kein Zählerstand — der "aktuelle
                # Wert" muss deshalb immer aus Rohwerten kommen. Rollierend,
                # damit die Kachel nicht kurz nach Mitternacht ohne Wert
                # dasteht, nur weil der Kalendertag noch fast leer ist.
                # Mit Stichtag: der Stand am Ende des gezeigten Zeitraums.
                recent_anchor = anchor if offset == 0 else datetime.fromtimestamp(window_end, deps.tz)
                recent = query_mod.query_raw_series(
                    deps.data_dir, deps.index, entity_id, "day", deps.tz, now, continuous=True, anchor=recent_anchor,
                )
                fresh = [p for p in recent["points"] if p["value"] is not None]
                if fresh:
                    last_value, last_ts = fresh[-1]["value"], fresh[-1]["ts"]

            state = (
                _tile_state(deps, entity_id, range, continuous, now, anchor, offset, window_end, read_cache)
                if aggregation_type == "state" else None
            )
            if state is not None:
                last_value, last_ts = state["idx"], state["last_ts"]
            series.append({
                "entity_id": entity_id,
                "unit": (entity["unit"] if entity else None) or "",
                "decimals": decimals_to_int(entity["decimals"]) if entity else None,
                "aggregation_type": aggregation_type,
                # Nur bei Zustands-Entitäten, siehe _tile_state().
                "state": state,
                # Nur bei Zählern gesetzt — dort erklärt der Kachel-Tooltip
                # damit, worauf sich Min/Ø/Max beziehen ("Ø je Tag").
                "bucket_label": (
                    _counter_bucket_label(range) if aggregation_type == "counter" else None
                ),
                "last": last_value,
                "last_ts": last_ts,
                "aggregates": aggregates,
                # Nur ts/value — min/max je Bucket trägt die Sparkline nicht,
                # und bei einem Monat wären es sonst 30 überflüssige Paare.
                "points": [{"ts": p["ts"], "value": p["value"]} for p in points],
            })

        return {
            "range": range,
            "continuous": continuous,
            # Womit die Sparkline tatsächlich gezeichnet wird: "raw" ist durch
            # resolution ausgedünnt, "buckets" kommt aus der gebucketen
            # Abfrage und ignoriert resolution. Die Kachel-Einstellungen grauen
            # die Auflösungs-Reihe danach aus, statt die Regel zu kennen.
            "sparkline_source": "raw" if raw_capable else "buckets",
            "window_start": window_start,
            "window_end": window_end,
            "series": series,
        }

    def use_raw_last_value(
        aggregates: dict, entity_id: str, end_ts: float, read_cache: query_mod.QueryReadCache,
    ) -> None:
        """"Aktueller Wert" einer Messwert-Zeile ist der letzte ROHWERT vor dem Fensterende.

        Die Chart-Punkte tragen nur Bucket-Mittel (5 Minuten, Stunde oder Monat je nach Zeitraum): "last" aus ihnen
        ergab für denselben Sensor je Spalte einen anderen Wert, bei einer Sitzungsdauer, die auf 0 zurückfällt, im
        Quartal sogar das halbe Monatsmittel. Ein Zeitraum ohne Wert bleibt leer (``last`` ist dann None)."""
        if aggregates.get("last") is None:
            return
        raw = query_mod._boundary_value(deps.data_dir, entity_id, end_ts, deps.tz, read_cache, index=deps.index)
        if raw is not None:
            aggregates["last"] = raw

    @router.post("/api/query-table")
    @locked(lambda args: args["body"].entity_ids)
    def api_query_table(body: TableQueryRequest) -> dict:
        """Lädt eine komplette Vergleichstabelle mit nur einer Sperr-/HTTP-Runde.

        Alle Spalten teilen denselben Zeitpunkt und denselben request-lokalen
        Lese-Cache. Besonders die laufende Monats-CSV jeder Entität wird damit
        nur einmal geparst, auch wenn Tag, Monat und Jahr nebeneinander stehen.
        """
        ids = list(dict.fromkeys(body.entity_ids))
        for entity_id in ids:
            _validate_entity_id_or_400(entity_id)
        for column in body.columns:
            if column.range_key not in query_mod.RANGE_KEYS:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Tabellenzeitraum"))

        real_now = datetime.now(deps.tz)
        stichtag = stichtag_or_400(body.at)
        period_year = body.period_year
        if period_year is not None and period_year != 0 and not table_period.FIRST_YEAR <= period_year <= real_now.year:
            raise HTTPException(status_code=400, detail=tr("Ungültiges Kalenderjahr"))
        read_cache = query_mod.QueryReadCache()
        column_results = []
        for column in body.columns:
            # Tabellenspalten sind immer kalendarisch, Stichtag und Kalenderjahr
            # verschieben also nur den Versatz (siehe table_period.py).
            period = table_period.column_period(
                column.range_key, column.offset, column.year_over_year, period_year, stichtag, real_now,
            )
            if period.future_start is not None:
                start = period.future_start.timestamp()
                column_results.append({
                    "series": [], "window_start": start, "window_end": start,
                    "period_end": period.future_end.timestamp(), "is_current": False, "elapsed_seconds": None,
                })
                continue
            series = []
            window_start = window_end = period_end = elapsed_seconds = None
            is_current = True
            for entity_id in ids:
                entity = deps.index.get_entity(entity_id)
                result = query_mod.query_series(
                    deps.data_dir,
                    deps.index,
                    entity_id,
                    column.range_key,
                    deps.tz,
                    real_now,
                    offset=period.offset,
                    year_over_year=period.year_over_year,
                    read_cache=read_cache,
                    # Liegt der Dashboard-Stichtag vor der laufenden Periode, sind beide Spalten abgeschlossen
                    # und es gibt nichts zu kappen.
                    same_elapsed=column.same_elapsed and period.relative,
                    with_coverage=True,
                )
                aggregates = _table_aggregates(result, empty_is_none=True)
                comparison_aggregates = _table_comparison_aggregates(result)
                if result["aggregation_type"] == "standard":
                    use_raw_last_value(aggregates, entity_id, result["window_end"], read_cache)
                    if comparison_aggregates is not None and result.get("elapsed_seconds") is not None:
                        use_raw_last_value(
                            comparison_aggregates, entity_id,
                            result["window_start"] + result["elapsed_seconds"], read_cache,
                        )
                series.append({
                    "entity_id": entity_id,
                    "friendly_name": entity_display_name(
                        entity_id,
                        entity["friendly_name"] if entity else None,
                        entity["custom_name"] if entity else None,
                    ),
                    "unit": (entity["unit"] if entity else None) or "",
                    "decimals": decimals_to_int(entity["decimals"]) if entity else None,
                    "display_mode": (entity["display_mode"] if entity else None) or "onoff",
                    "aggregation_type": result["aggregation_type"],
                    # Tabellen brauchen nur einen Skalar je Zelle. Die teils
                    # tausenden Chart-Punkte nicht als JSON zum Browser zu
                    # schicken spart Transfer und dortige Reduktion.
                    "aggregates": aggregates,
                    # Fairer Vergleichswert für same_elapsed-Spalten (Vortag
                    # bis zur selben Uhrzeit statt der ganze Vortag) — None,
                    # wenn kein fairer Vergleich angefordert wurde.
                    "comparison_aggregates": comparison_aggregates,
                })
                if window_start is None and "window_start" in result:
                    window_start = result["window_start"]
                    window_end = result["window_end"]
                    period_end = result["period_end"]
                    is_current = result["is_current"]
                    elapsed_seconds = result.get("elapsed_seconds")
            column_results.append({
                "series": series,
                "window_start": window_start,
                "window_end": window_end,
                "period_end": period_end,
                "is_current": is_current,
                "elapsed_seconds": elapsed_seconds,
            })
        if period_year is None:
            return {"columns": column_results}
        return {"columns": column_results, "calendar_year": table_period.table_year(period_year, stichtag, real_now)}

    def card_table_query(body: dict) -> dict:
        """Tabellenabfrage der Karte. Eine Tabelle über den Grenzen der Abfrage (Entitäten, Spalten) ergab hier einen
        rohen ValidationError, also 500; jetzt eine Antwort mit Begründung."""
        try:
            request = TableQueryRequest(**body)
        except ValidationError as exc:
            raise HTTPException(
                status_code=400,
                detail=tr("Die Tabelle ist zu groß für die Abfrage (höchstens {entities} Entitäten und {columns} Spalten)", entities=MAX_MULTI_QUERY_ENTITIES, columns=MAX_TABLE_COLUMNS),
            ) from exc
        return api_query_table(request)

    router.include_router(create_ai_router(AiDependencies(
        data_dir=deps.data_dir, index=deps.index, tz=deps.tz,
        coordinator=deps.coordinator, check_auth=check_auth,
        collect_notices=deps.collect_notices, latest_backup=deps.latest_backup,
    )))
    router.include_router(create_catalog_router(deps.data_dir, check_auth))
    router.include_router(create_energy_router(deps.index, deps.tz, check_auth))
    router.include_router(create_export_router(
        deps.data_dir, deps.index, deps.tz, check_auth, lambda: deps.demo_mode_active,
    ))
    router.include_router(create_card_router(
        deps.index, str(deps.tz), check_auth, api_query_multi,
        card_table_query,
    ))
    return router
