"""Housekeeping-Bereich: Aufbewahrung, Rotation, Speicherplatz, Duplikate, Ausreißer.

Aus main.py ausgelagert (analog api_routes.py/report_routes.py/
import_routes.py). Der Anlass steht in test_route_modules.py: main.py hat ein
Zeilenbudget, und der Housekeeping-Bereich war mit rund 500 Zeilen der
größte zusammenhängende Brocken darin, der für sich steht.

Die Routen liegen teils unter /settings/… statt /housekeeping/… — die URLs
sind gewachsen, bevor die Housekeeping-Seite sie zusammenfasste, und ein
Umbenennen würde Lesezeichen und die Formular-Ziele in mehreren Templates
brechen. Maßgeblich ist, welche Seite sie bedienen, nicht ihr Pfad.

Was BEWUSST NICHT hier liegt: alles, was sich der Bereich mit dem
Wartungsplaner teilt — die beiden Vorschau-Zwischenspeicher
(load_purge_preview, refresh_*_if_stale), die Job-Klammer
(begin_/finish_retention_job), set_next_retention_run und
run_storage_reconciliation. Sie gehören seit 0.85.0 dem BackgroundService
(background.py) und werden von main.py als Callables in
HousekeepingDependencies hereingereicht — die Routen hier rufen sie auf, ohne
zu wissen, wer sie im Hintergrund pflegt.
"""

from __future__ import annotations

from .i18n import N_, tr, trn

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from . import formats
from . import cleanup_stats
from . import cleanup_tile, counter_auto, counter_bulk, data_quality, duplicates_auto, entity_usage, gap_recommendation
from . import outlier_recommendation
from . import demo_mode
from . import notices as notices_mod
from .backup_scheduler import parse_schedule_time
from .formatting import (
    format_datetime_ts,
    BACKUP_SCHEDULE_LABELS,
    COMPACT_AUTO_LABELS,
    COMPACT_MIN_AGE_MONTHS_LABELS,
    COMPACT_TARGET_LABELS,
    DECIMALS_LABELS,
    decimals_to_int,
    format_time_short,
    DEFAULT_COMPACT_AUTO_ENABLED,
    DEFAULT_COMPACT_MIN_AGE_MONTHS,
    DEFAULT_PURGE_AUTO_ENABLED,
    DUPLICATES_AUTO_MODES,
    DEFAULT_PURGE_MIN_AGE_DAYS,
    DEMO_APPEND_INTERVAL_LABELS,
    GAP_THRESHOLD_LABELS,
    OUTLIER_THRESHOLD_LABELS,
    PURGE_AUTO_LABELS,
    PURGE_MIN_AGE_DAYS_LABELS,
    RESOLUTION_LABELS,
    RETENTION_LABELS,
    VALUE_FILTER_HEARTBEAT_LABELS,
    VALUE_FILTER_LABELS,
    entity_display_name,
    format_compact_target,
    format_int,
    format_retention,
    format_size,
    format_time,
    format_day_month_timestamp,
    format_timestamp,
    format_uptime,
    format_value,
)
from .progress import JobBusy, JobProgress
from .route_support import MAX_FORM_FIELDS, STORAGE_LOCKED_TIMEOUT_SECONDS, UI_EXCLUSIVE_TIMEOUT_SECONDS
from .storage import cleanup, rotate
from .storage import reset as reset_storage
from .storage.coordinator import StorageCoordinator
from .storage.coordinator import CoordinatorBusy
from .storage.index import (
    DEFAULT_OUTLIER_THRESHOLD,
    STATE_TYPE,
    Index,
    entity_last_seen,
    gap_method,
    outlier_detection_applies,
)
from .storage.manual_reading import inactive_after_days


logger = logging.getLogger(__name__)

#: Fortschritt der manuellen Bereinigung. Modulweit statt im Router-Bau, damit
#: der Zustand nicht an der Router-Instanz hängt: /settings/purge/progress muss
#: denselben Auftrag sehen wie /settings/purge, auch wenn die Anzeige nach einem
#: Seitenwechsel neu aufgebaut wird. Es gibt genau einen Bereinigungslauf
#: gleichzeitig — der Auftrag hält die globale Wartungssperre, ein zweiter
#: könnte ohnehin nur warten.
_purge_progress = JobProgress("purge", unit=N_("Monate"), label=N_("Bereinigung"))
#: Öffentlicher Name für den Reiter „Markiert“ einer Entität (marked_values_routes.py):
#: die Bereinigung genau EINER Entität teilt sich diesen Auftrag. Es läuft damit
#: weiterhin höchstens eine Bereinigung gleichzeitig, und sie steht in der
#: Kopfleiste und in Housekeeping, egal von wo sie angestoßen wurde.
purge_progress = _purge_progress
#: Fortschritt des Zurücksetzens (Einstellungen → Zurücksetzen). Modulweit aus
#: demselben Grund wie _purge_progress: das Polling muss denselben Auftrag
#: sehen wie der Start, auch nach einem Seitenwechsel.
_reset_progress = JobProgress("reset", label=N_("Zurücksetzen"))

#: Fortschritt der manuellen Rotation. Sie bleibt bewusst synchron — wer sie
#: auslöst, wartet auf die Antwort und braucht keine eigene Anzeige. In der
#: Kopfleiste steht sie trotzdem, weil sie unter der globalen Wartungssperre
#: läuft: Für jeden ANDEREN Tab sieht das sonst nach einem grundlos hängenden
#: Server aus. Siehe JobProgress.track().
_rotation_progress = JobProgress("rotation", unit=N_("Entitäten"), label=N_("Rotation"))


def backup_failure_reason(index: Index, backups_dir: Path | None, job_id: int | None) -> str | None:
    """None, wenn der Backup-Lauf `job_id` belegt erfolgreich war (Job „success“, Dateiname gesetzt,
    Datei vorhanden); sonst der Grund. Das Vorab-Backup des Zurücksetzens löscht nur nach positivem
    Beleg: ein fehlendes Fehlerfeld allein heißt nicht, dass ein Backup entstanden ist."""
    if job_id is None:
        return tr("Backup-Lauf nicht gefunden")
    job = index.get_backup_job(job_id)
    if job is None or job["status"] != "success":
        status = job["status"] if job is not None else tr("unbekannt")
        return (job["error"] if job is not None and job["error"] else None) or tr(
            "Backup nicht erfolgreich (Status: {status})", status=status,
        )
    if backups_dir is not None:
        if not job["filename"] or not (backups_dir / job["filename"]).is_file():
            return tr("Backup-Datei nicht gefunden")
    return None


def _rotation_step(nummer: int, gesamt: int, entity_id: str) -> None:
    """Callback für rotate_all_stale(). Die Gesamtzahl kommt erst aus der
    Funktion selbst — sie zählt die Entitäten, nicht der Aufrufer."""
    _rotation_progress.set_total(gesamt)
    _rotation_progress.advance(done=nummer, detail=entity_id)


@dataclass(frozen=True)
class HousekeepingDependencies:
    """Laufzeitabhängigkeiten des Bereichs — Daten oben, geteilte Funktionen
    darunter. Die Callables sind kein Selbstzweck: jede davon wird auch
    außerhalb dieses Moduls gebraucht (Scheduler, Einstellungsseite), sonst
    wäre sie mit umgezogen."""

    data_dir: Path
    tz: ZoneInfo
    index: Index
    coordinator: StorageCoordinator
    # Demo-Modus (DEMO_MODUS_PLAN.md): base_dir ist IMMER die rohe
    # ZEITARCHIV_DATA_DIR, unabhängig vom aktuellen Modus — anders als
    # data_dir oben, das im Demo-Modus auf base_dir/demo zeigt. Housekeeping
    # braucht beide: data_dir für Zustand "aktiv" (läuft der Index gerade
    # gegen die Demo-Instanz), base_dir für Zustand "ungenutzt" (wo LÄGE
    # demo/, auch wenn gerade niemand hingegen läuft).
    base_dir: Path
    demo_mode_active: bool
    templates: Jinja2Templates
    retention_default_time: str
    retention_default_weekday: int
    chart_range_options: list
    backup_weekday_options: list
    # Objekt, kein Wert: es wird in-place verändert, die Referenz bleibt.
    retention_progress: object
    storage_locked: Callable[..., Callable]
    settings_archivierung_context: Callable[..., dict]
    refresh_purge_preview_if_stale: Callable[..., object]
    invalidate_purge_preview: Callable[[], None]
    refresh_retention_overview_if_stale: Callable[..., object]
    begin_retention_job: Callable[..., object]
    finish_retention_job: Callable[..., object]
    run_storage_reconciliation: Callable[..., dict]
    set_next_retention_run: Callable[..., float | None]
    chart_type_label: Callable[..., str]
    count_stale_entities: Callable[..., int]
    load_purge_preview: Callable[..., dict]
    load_retention_overview: Callable[..., dict]
    # Getter, KEINE Werte: beide werden in main.py per global neu gebunden
    # (Scheduler-Caches). Als Feldwert übergeben wäre hier für immer das
    # None vom Programmstart eingefroren.
    host_disk_usage_cached: Callable[[], dict | None]
    storage_reconcile_last: Callable[[], dict | None]
    # Für das optionale Vorab-Backup des Zurücksetzens. run_backup startet
    # einen Hintergrund-Thread und kehrt sofort zurück; backup_progress ist
    # das Objekt, an dem sich sein Ende ablesen lässt.
    run_backup: Callable[..., bool]
    backup_progress: object
    # Ordner der Backup-ZIPs: das Vorab-Backup des Zurücksetzens prüft, dass die Datei wirklich da ist.
    backups_dir: Path | None = None
    # Wertetabelle der Bereinigungsansicht (main._rows_fragment / _rows_form_common): „Werte davor markieren“
    # antwortet dort mit der neu gerechneten Tabelle.
    rows_fragment: Callable[..., HTMLResponse] | None = None
    rows_form_common: Callable[..., tuple] | None = None


def demo_progress_context() -> dict:
    """Flach, NUR für _job_progress.html — wie _purge_progress_context().
    Bewusst getrennt von demo_data_context() unten: würden done/total/
    error/result usw. direkt in dessen (mit den übrigen Einstellungen-
    Abschnitten geteilten) Kontext gemischt, kollidierten sie mit
    gleichnamigen Schlüsseln aus _settings_purge_context() & Co., sobald
    beide gleichzeitig in einem TemplateResponse-Kontext zusammengeführt
    werden. Modulweit statt in create_housekeeping_router() verschachtelt,
    damit settings_view() (main.py, Demo-Daten sitzt auf der Einstellungen-
    Seite, siehe DEMO_MODUS_PLAN.md) sie ohne HousekeepingDependencies
    aufrufen kann — braucht ohnehin keine deps."""
    return {
        **demo_mode.demo_progress.snapshot(),
        "progress_id": "demo-progress",
        "poll_url": "housekeeping/demo-data/progress",
    }


def demo_data_context(index: Index, base_dir: Path, demo_mode_active: bool) -> dict:
    """Einstellungen → Demo-Daten (DEMO_MODUS_PLAN.md) — drei mögliche
    Zustände, siehe demo_mode.current_demo_state(). "aktiv" und "ungenutzt"
    lesen ihre Zahlen aus komplett unterschiedlichen Quellen: der laufende
    Index (aktiv) bzw. ein reiner Dateisystem-Blick (ungenutzt) — dort wird
    NIE Index() gegen ein Verzeichnis geöffnet, das die laufende Instanz
    gerade nicht selbst verwendet (siehe demo_mode.py-Moduldoc).
    demo_progress bleibt absichtlich NAMESPACED (nicht wie
    demo_progress_context() oben flach) — dieser Kontext hier landet
    gemeinsam mit allen anderen Einstellungen-Abschnitten in EINEM Dict,
    flache done/total/error/result-Schlüssel wären dort ein Kollisionsrisiko.
    Modulweit statt verschachtelt (siehe demo_progress_context() oben) —
    braucht nur index/base_dir/demo_mode_active, keine restlichen deps."""
    dir_info = None if demo_mode_active else demo_mode.demo_dir_info(base_dir)
    state = demo_mode.current_demo_state(demo_mode_active, dir_info)
    if state is None:
        return {"demo_state": None}

    progress = demo_mode.demo_progress.snapshot()
    context: dict = {
        "demo_state": state,
        "demo_generating": progress["running"],
        "demo_progress": demo_progress_context(),
    }
    now = time.time()
    if state == "active":
        overview = index.get_overview()
        last_run_raw = index.get_setting("demo_append_last_run", "")
        last_run = float(last_run_raw) if last_run_raw else None
        interval = index.get_setting("demo_append_interval", "off")
        if interval not in DEMO_APPEND_INTERVAL_LABELS:
            interval = "off"
        interval_seconds = demo_mode.DEMO_APPEND_INTERVAL_SECONDS.get(interval)
        next_run_label = (
            tr("in {dauer}", dauer=format_uptime((last_run if last_run is not None else now) + interval_seconds - now))
            if interval_seconds is not None else "—"
        )
        context.update({
            "demo_entity_count_label": format_int(overview["entity_count"]),
            "demo_row_count_label": format_int(overview["total_rows"]),
            "demo_size_label": format_size(overview["total_size_bytes"]),
            "demo_last_run_label": tr("vor {format_uptime}", format_uptime=format_uptime(now - last_run)) if last_run else tr("Noch nie"),
            "demo_next_run_label": next_run_label,
            "demo_append_interval": interval,
            "demo_append_interval_options": list(DEMO_APPEND_INTERVAL_LABELS.items()),
        })
    else:  # "orphan"
        context.update({
            "demo_entity_count_label": format_int(dir_info["entity_count_approx"]),
            "demo_size_label": format_size(dir_info["size_bytes"]),
            "demo_newest_label": tr("vor {format_uptime}", format_uptime=format_uptime(now - dir_info['newest_mtime'])),
        })
    return context


def _form_in_threadpool(handler):
    """Macht aus ``handler(request, form)`` einen async-Handler, der das Formular liest und die übrige Arbeit im
    Threadpool erledigt. Die Einstellungs-Routen schreiben in den SQLite-Index; im Ereignisloop würde ein
    belegter Index (bis INDEX_LOCK_TIMEOUT_SECONDS) alle anderen Anfragen mit anhalten.

    Bewusst ohne functools.wraps: FastAPI folgt ``__wrapped__`` und läse ``form`` als Abfrageparameter."""

    async def route(request: Request) -> HTMLResponse:
        form = await request.form()
        return await run_in_threadpool(handler, request, form)

    route.__name__ = handler.__name__
    route.__doc__ = handler.__doc__
    return route


def create_housekeeping_router(deps: HousekeepingDependencies) -> APIRouter:
    router = APIRouter()

    def _duplicate_rows_for_display() -> tuple[list[dict], list[dict], str]:
        """Liest den gecachten globalen Duplikat-Schnappschuss (siehe
        _refresh_duplicate_snapshot_if_stale, stündlich, 30-Tage-Fenster über alle
        Entitäten) und bereitet ihn für die Anzeige im Housekeeping-Bereich auf —
        eigene Funktion statt Inline-Code in housekeeping_view(), damit die
        Aufbereitung unabhängig von der Route testbar/lesbar bleibt."""
        duplicate_rows = (deps.index.get_duplicate_snapshot() or {}).get("rows", [])
        auto_state = duplicates_auto.settings(deps.index)
        duplicates_by_entity = []
        for row in duplicate_rows:
            entity = deps.index.get_entity(row["entity_id"])
            status, mode = duplicates_auto.entity_status(entity, auto_state["mode"]) if entity is not None else ("on", auto_state["mode"])
            identical = row.get("identical")
            duplicates_by_entity.append({
                "entity_id": row["entity_id"],
                "friendly_name": row["friendly_name"],
                "count": format_int(row['count']),
                "count_raw": row["count"],
                # Spalte „davon gleicher Wert“ (Automatik aus) bzw. Automatik-Status je Entität (an)
                "identical_raw": identical if identical is not None else -1,
                "identical_label": format_int(identical) if identical is not None else "—",
                "status": status,
                "differs": row["count"] - identical if status == "on" and mode == "identical" and identical is not None else 0,
                "found_label": format_int(row["count"]),
            })
        duplicates_total = format_int(sum(row['count'] for row in duplicate_rows))
        return duplicate_rows, duplicates_by_entity, duplicates_total

    def _keep_together(label: str) -> str:
        """Wert und Einheit nicht trennen: sonst steht „kWh“ allein in der nächsten Zeile."""
        return label.replace(" ", "\u00a0")

    def _counter_decreases_for_display() -> list[dict]:
        """Housekeeping → Zählerrückgänge: der gecachte Schnappschuss (stündlich, oder sofort
        neu nach dem Markieren), je Zähler mit dem letzten Rückgang und seiner Einordnung."""
        rows = []
        for row in (deps.index.get_counter_decrease_snapshot() or {}).get("rows", []):
            last = row["last"]
            if last["returns"]:
                verdict = "returns"
                note = tr(
                    "Stand danach wieder bei {value} (nach {minutes} Min.)",
                    minutes=max(1, round((last["recovered_after"] or 0) / 60)),
                    value=_keep_together(notices_mod.counter_value_label(last["recovered_value"], row)),
                )
            elif last.get("level_before") is not None and last["returns"] is not True:
                verdict = "spike"
                note = counter_bulk.followup_note(last, row)
            elif last.get("high_since") is not None and last["returns"] is not True:
                verdict = "long_high"
                note = counter_bulk.followup_note(last, row)
            elif last["returns"] is False:
                verdict = "stays"
                note = tr("Stand sprang danach nicht zurück. Setzt sich der Zähler planmäßig zurück?")
            else:
                verdict = "open"
                note = tr("Zu wenig Folgewerte für eine Einschätzung.")
            rows.append({
                "entity_id": row["entity_id"],
                "friendly_name": row["friendly_name"],
                "returning": row.get("returning", 0),
                "unit_label": row.get("unit") or "",
                "count": row["count"],
                "count_label": format_int(row["count"]),
                "last_ts": last["ts"],
                "last_label": f"{format_day_month_timestamp(last['ts'], deps.tz)} {format_time_short(last['ts'], deps.tz)}",
                "change": tr(
                    "{previous} → {value}",
                    previous=_keep_together(notices_mod.counter_drop_labels(last["previous"], last["value"], row)[0]),
                    value=_keep_together(notices_mod.counter_drop_labels(last["previous"], last["value"], row)[1]),
                ),
                "verdict": verdict,
                "note": note,
                "high_date": counter_bulk.high_since_date(last, deps.tz),
                "spike_count": counter_bulk.spike_count(last) if verdict == "spike" else 0,
                "returning_detail": [
                    {
                        "when": f"{format_day_month_timestamp(item['ts'], deps.tz)} {format_time_short(item['ts'], deps.tz)}",
                        "value": _keep_together(notices_mod.counter_drop_labels(item["previous"], item["value"], row)[1]),
                        "previous": _keep_together(notices_mod.counter_drop_labels(item["previous"], item["value"], row)[0]),
                    }
                    for item in reversed(row.get("returning_items") or [])
                ],
            })
        # Zähler mit der Regel „Fehlwerte automatisch markieren“: ihr Stand neben den offenen Rückgängen,
        # auch wenn nichts mehr offen ist (die Regel hat es ja schon erledigt).
        rule = counter_auto.summary(deps.index)
        for row in rows:
            row["rule"] = rule.get(row["entity_id"])
        listed = {row["entity_id"] for row in rows}
        for entity_id, state in rule.items():
            if entity_id in listed or not (state["marked"] or state["halted"]):
                continue
            entity = deps.index.get_entity(entity_id)
            rows.append({
                "entity_id": entity_id, "friendly_name": entity["custom_name"] or entity["friendly_name"], "returning": 0,
                "unit_label": "", "count": 0, "count_label": "0", "last_ts": 0, "last_label": "—", "change": "",
                "verdict": "none", "note": tr("nichts offen"), "rule": state,
            })
        return rows

    # Zählermodus („report“/„resets“/„allow“) für das Konfigurationsfeld; None bei allem, was kein Zähler ist.
    def _counter_mode(entity_id: str) -> str | None:
        entity = deps.index.get_entity(entity_id)
        if entity is None or entity["state_class"] != "total_increasing":
            return None
        return entity["counter_decreases"] if entity["counter_decreases"] in ("resets", "allow") else "report"

    deps.templates.env.globals["counter_decrease_mode"] = _counter_mode
    deps.templates.env.globals["counter_auto_limit"] = counter_auto.MAX_PER_RUN
    # Kachel „Status“ der Übersicht (entities.html), siehe cleanup_tile.status().
    deps.templates.env.globals["cleanup_status"] = lambda: cleanup_tile.status(deps.index, deps.tz)

    def _counter_auto_state(entity_id: str) -> dict:
        entity = deps.index.get_entity(entity_id)
        return {"on": bool(entity and entity["counter_auto_mark"]), "halted": bool(entity and entity["counter_auto_halted_at"] is not None)}

    deps.templates.env.globals["counter_auto_state"] = _counter_auto_state
    # Einordnung der Zählerrückgänge in der Bereinigungsansicht (_rows_table.html).
    deps.templates.env.globals["counter_verdicts"] = lambda entity_id, rows: counter_bulk.verdict_details_for_rows(
        deps.data_dir, deps.index, deps.tz, entity_id, rows
    )

    def _counter_decreases_context(result: dict | None = None) -> dict:
        """Kontext von _counter_decreases.html: die Tabelle samt Sammelaktion „Fehlwerte markieren“
        und, nach einer Aktion, dem Ergebnishinweis mit „Rückgängig“."""
        rows = _counter_decreases_for_display()

        def _rule_on(entity_id: str) -> bool:
            entity = deps.index.get_entity(entity_id)
            return entity is not None and bool(entity["counter_auto_mark"])

        # Zähler mit eingeschalteter Regel markiert der stündliche Lauf selbst; mark_returning überspringt
        # sie. Gehörten ihre Fehlwerte zur Summe, kündigte der Dialog mehr an, als der Klick markiert.
        bulk_rows = [row for row in rows if row["returning"] and not _rule_on(row["entity_id"])]
        returning = sum(row["returning"] for row in bulk_rows)
        bulk = None
        if returning:
            total = sum(row["count"] for row in rows)
            entries = []
            for row in bulk_rows:
                shown = row["returning_detail"][:3]
                name = row["friendly_name"] or row["entity_id"]
                entries.append({
                    "name": name,
                    "entity_id": row["entity_id"] if name != row["entity_id"] else "",
                    "details": shown,
                    "more": max(0, row["returning"] - len(shown)) if shown else 0,
                    # Schnappschuss aus einer älteren Version: nur die Anzahl bekannt
                    "count_label": _values_label(row["returning"]),
                })
            what = trn("{returning} Fehlwert", "{returning} Fehlwerte", returning, returning=returning)
            title = tr("{what} markieren?", what=what)
            bulk = {
                "lead": tr("{returning} von {total} Rückgängen kehren zurück", returning=returning, total=total),
                "rest": tr("und sehen nach Fehlwerten aus."),
                "button": trn("{returning} Fehlwert markieren …", "{returning} Fehlwerte markieren …", returning, returning=returning),
                "confirm_label": trn("{returning} Fehlwert markieren", "{returning} Fehlwerte markieren", returning, returning=returning),
                # Die Frage für htmx (hx-confirm braucht einen Text); angezeigt wird der gegliederte Inhalt
                # aus dem <template> in _counter_decreases.html.
                "confirm": title,
                "title": title,
                "entries": entries,
            }
        return {
            "counter_decreases": rows,
            "counter_resets": [
                {"entity_id": row["entity_id"], "name": row["custom_name"] or row["friendly_name"] or row["entity_id"]}
                for row in deps.index.list_counter_decreases_resets()
            ],
            "counter_allowed": [
                {"entity_id": row["entity_id"], "name": row["custom_name"] or row["friendly_name"] or row["entity_id"]}
                for row in deps.index.list_counter_decreases_allowed()
            ],
            "counter_bulk": bulk,
            "counter_result": result,
            "marked_total": deps.index.count_marked_values(),
        }

    def _values_label(count: int) -> str:
        return trn("{count} Wert", "{count} Werte", count)

    def _host_disk_usage_context() -> dict:
        """Für die immer sichtbare Host-Speicherplatz-Zeile in housekeeping.html —
        andere Frage als Zeitarchivs eigene interne Aufschlüsselung (Speicherindex,
        Bereinigung), siehe notices.py housekeeping.host_disk_space_low."""
        usage = deps.host_disk_usage_cached()
        if not usage or not usage.get("total"):
            return {"host_disk_usage": None}
        free_ratio = usage["free"] / usage["total"]
        # Dieselben Schwellwerte wie housekeeping.host_disk_space_low (notices.py)
        # — der Balken wechselt die Farbe genau dann, wenn auch die Notice
        # anspringen würde, statt eine unabhängige zweite Meinung zu sein.
        if free_ratio < notices_mod.HOST_DISK_ERROR_RATIO:
            severity = "danger"
        elif free_ratio < notices_mod.HOST_DISK_WARN_RATIO:
            severity = "warning"
        else:
            severity = "positive"
        return {
            "host_disk_usage": {
                "free_label": format_size(usage["free"]),
                "total_label": format_size(usage["total"]),
                "free_percent": round(free_ratio * 100),
                "used_percent": round((1 - free_ratio) * 100),
                "severity": severity,
            }
        }

    def _settings_rotation_context(result: str | None = None) -> dict:
        return {"stale_count": deps.count_stale_entities(), "result": result}

    def _settings_compact_context(saved: bool = False) -> dict:
        return {
            "compact_auto_enabled": deps.index.get_setting("compact_auto_enabled", DEFAULT_COMPACT_AUTO_ENABLED),
            "compact_min_age_months": deps.index.get_setting(
                "compact_min_age_months", DEFAULT_COMPACT_MIN_AGE_MONTHS
            ),
            "compact_auto_options": list(COMPACT_AUTO_LABELS.items()),
            "compact_min_age_options": list(COMPACT_MIN_AGE_MONTHS_LABELS.items()),
            "saved": saved,
        }

    # Aktionstyp/Auslöser → Anzeigetext für Housekeeping → Aktivität. Lokal
    # statt in formatting.py, dasselbe Muster wie status_labels in
    # _settings_retention_context() — nur für diese eine Seite gebraucht.
    _ACTIVITY_ACTION_LABELS = {
        "add": N_("Hinzufügen"), "correct": N_("Korrektur"), "purge": N_("Bereinigen"),
        "mark": N_("Markieren"), "undo": N_("Rückgängig"),
        "compact": N_("Verdichten"), "retention": N_("Aufbewahrung"),
        "duplicates_auto_run": N_("Duplikate automatisch entfernen"),
    }
    _ACTIVITY_STATUS_LABELS = {
        "success": N_("Erfolgreich"), "failed": N_("Fehlgeschlagen"), "interrupted": N_("Abgebrochen"),
        # "queued"/"running"/"skipped" kommen nur von retention_jobs — entity_actions
        # protokolliert ausschließlich bereits abgeschlossene ("success") Aktionen.
        "queued": N_("Geplant"), "running": N_("Läuft"), "skipped": N_("Übersprungen"),
    }
    # Filter-Dropdowns (Aktionstyp/Status/Zeitraum): erste Option ist immer der
    # leere Wert = "kein Filter", genau wie bei den bestehenden dd-picker-
    # Filtern (siehe _rows_filter_menu.html). Die Entität-Liste ist dynamisch
    # (siehe _settings_activity_context) und deshalb kein Modulkonstante.
    _ACTIVITY_ACTION_FILTER_OPTIONS = [("", N_("Alle"))] + list(_ACTIVITY_ACTION_LABELS.items())
    _ACTIVITY_STATUS_FILTER_OPTIONS = [("", N_("Alle"))] + list(_ACTIVITY_STATUS_LABELS.items())
    _ACTIVITY_DAYS_FILTER_OPTIONS = [("", N_("Alle")), ("7", N_("7 Tage")), ("30", N_("30 Tage")), ("90", N_("90 Tage"))]

    # Nur für die Monatsliste im Verdichten-Detail (unten) — dieselben Namen
    # wie main.py:_MONTH_NAMES_DE, hier lokal statt geteilt, weil sonst nirgends
    # in diesem Modul gebraucht.
    _MONTH_NAMES_DE = (
        N_("Januar"), N_("Februar"), N_("März"), N_("April"), N_("Mai"), N_("Juni"),
        N_("Juli"), N_("August"), N_("September"), N_("Oktober"), N_("November"), N_("Dezember"),
    )

    def _month_year_label(month_key: str) -> str:
        """"2023-10" -> "Oktober 2023". Ungültige/unerwartete Werte kommen
        unverändert zurück, statt die ganze Detail-Zeile mit einem Fehler
        abzubrechen — das JSON stammt aus einer früheren Verdichten-Zeile,
        deren genaues Format sich in einer künftigen Version ändern könnte."""
        try:
            year_str, month_str = month_key.split("-")
            return f"{tr(_MONTH_NAMES_DE[int(month_str) - 1])} {year_str}"
        except (ValueError, IndexError):
            return month_key

    def _activity_detail_label(action: str, detail_json: str | None) -> str:
        """Liest das JSON-detail-Feld einer Verdichten- oder automatischen
        Bereinigen-Zeile (main.py compact_rows/background.py
        _run_automatic_compaction_if_due/_run_automatic_purge_if_due) für die
        Anzeige aus. Die übrigen Aktionstypen (u. a. der manuelle Purge) füllen
        detail bisher nicht — leerer String, keine Sonderbehandlung im
        Template nötig (Zelle zeigt dann einfach „—")."""
        if not detail_json or action not in ("compact", "purge"):
            return ""
        try:
            detail = json.loads(detail_json)
        except (TypeError, ValueError):
            return ""
        # Beschriftete Zeilen statt einer dicht mit "·" verketteten Zeile —
        # zeigt jeden Wert mit eigenem Label, dank white-space:pre-line auf
        # .confirm-message (app.css) auch als eigene Zeile im Popup.
        if action == "compact":
            months_list = sorted(detail.get("months_compacted") or [])
            lines = [tr("Zielauflösung: {format_compact_target}", format_compact_target=format_compact_target(detail.get('target_resolution', '')))]
            if months_list:
                lines.append(tr("Zeitraum: {join}", join=', '.join(_month_year_label(m) for m in months_list)))
            rows_before, rows_after = detail.get("rows_before"), detail.get("rows_after")
            if rows_before is not None and rows_after is not None:
                lines.append(tr("Zeilen: {format_int} → {format_int2}", format_int=format_int(rows_before), format_int2=format_int(rows_after)))
            stale_markers = detail.get("stale_markers_removed")
            if stale_markers:
                lines.append(
                    (trn("Aufgeräumt: {count} verwaiste Löschmarkierung", "Aufgeräumt: {count} verwaiste Löschmarkierungen", stale_markers, count=format_int(stale_markers)))
                )
            return "\n".join(lines)
        # action == "purge" — bisher nur vom automatischen Lauf gefüllt (siehe
        # Docstring), der manuelle Button kennt kein Mindestalter.
        min_age_label = PURGE_MIN_AGE_DAYS_LABELS.get(
            str(detail.get("min_age_days", "")), f"{detail.get('min_age_days')} Tage"
        )
        lines = [tr("Mindestalter der Markierung: {min_age_label}", min_age_label=min_age_label)]
        months_purged = detail.get("months_purged")
        if months_purged:
            lines.append(tr("Neu berechnete Monate: {format_int}", format_int=format_int(months_purged)))
        return "\n".join(lines)

    def _settings_activity_context(
        limit: int = 100,
        entity_filter: str = "",
        action_filter: str = "",
        status_filter: str = "",
        days_filter: str = "",
    ) -> dict:
        """Housekeeping → Aktivität: vereint entity_actions (Korrektur/
        Hinzufügen/Bereinigen/Verdichten — bisher spurlos) mit retention_jobs
        (hatte schon eine eigene Historie, siehe _settings_retention_context)
        zu EINER zeitlich sortierten Liste. Backup bleibt bewusst außen vor —
        betrifft die ganze Installation, keine einzelnen Datensätze.

        Die vier Filter (Entität/Aktionstyp/Status/Zeitraum) wirken serverseitig
        auf den vollen Bestand beider Tabellen (bis zu deren Obergrenzen 500/100,
        siehe Index.list_entity_actions/list_retention_jobs) — NICHT erst auf die
        bereits auf `limit` gekürzte Anzeige, sonst würde ein Filter auf einen
        länger zurückliegenden Treffer stumm leerlaufen. Die Entität-Filterliste
        stammt bewusst nur aus entity_actions (retention_jobs betreffen per
        Definition mehrere Entitäten, sind über den Entität-Filter also nie
        gezielt erreichbar)."""
        entity_options_map: dict[str, str] = {}
        rows = []
        for a in deps.index.list_entity_actions(500):
            entity = deps.index.get_entity(a["entity_id"]) if a["entity_id"] else None
            if entity is not None:
                entity_label = entity_display_name(a["entity_id"], entity["friendly_name"], entity["custom_name"])
                entity_options_map[a["entity_id"]] = entity_label
            else:
                entity_label = a["entity_id"] or tr("mehrere Entitäten")
            rows.append({
                "created_at": f"{format_timestamp(a['created_at'], deps.tz)} {format_time(a['created_at'], deps.tz)}",
                "created_at_ts": a["created_at"],
                "action_key": a["action"],
                "action": _ACTIVITY_ACTION_LABELS.get(a["action"], a["action"]),
                "entity_key": a["entity_id"] or "",
                "entity_label": entity_label,
                "trigger": tr("Automatisch") if a["trigger"] == "automatic" else tr("Manuell"),
                "rows_affected": format_int(a["rows_affected"]) if a["rows_affected"] is not None else "—",
                "status": _ACTIVITY_STATUS_LABELS.get(a["status"], a["status"]),
                "status_key": a["status"],
                "error": a["error"],
                "detail_label": _activity_detail_label(a["action"], a["detail"]),
            })
        for job in deps.index.list_retention_jobs(100):
            rows.append({
                "created_at": f"{format_timestamp(job['created_at'], deps.tz)} {format_time(job['created_at'], deps.tz)}",
                "created_at_ts": job["created_at"],
                "action_key": "retention",
                "action": _ACTIVITY_ACTION_LABELS["retention"],
                "entity_key": "",
                "entity_label": (
                    tr("{count} Entitäten", count=job["entities_affected"]) if job["entities_affected"] else tr("mehrere Entitäten")
                ),
                "trigger": tr("Automatisch") if job["trigger"] == "scheduled" else tr("Manuell"),
                "rows_affected": format_int(job["rows_deleted"]) if job["rows_deleted"] is not None else "—",
                "status": _ACTIVITY_STATUS_LABELS.get(job["status"], job["status"]),
                "status_key": job["status"],
                "error": job["error"],
                "detail_label": "",
            })
        rows.sort(key=lambda r: r["created_at_ts"], reverse=True)

        if entity_filter:
            rows = [r for r in rows if r["entity_key"] == entity_filter]
        if action_filter:
            rows = [r for r in rows if r["action_key"] == action_filter]
        if status_filter:
            rows = [r for r in rows if r["status_key"] == status_filter]
        if days_filter:
            cutoff = time.time() - int(days_filter) * 86400
            rows = [r for r in rows if r["created_at_ts"] >= cutoff]

        return {
            "activity_rows": rows[:limit],
            "activity_entity_filter": entity_filter,
            "activity_action_filter": action_filter,
            "activity_status_filter": status_filter,
            "activity_days_filter": days_filter,
            "activity_entity_options": [("", tr("Alle Entitäten"))] + sorted(
                entity_options_map.items(), key=lambda kv: kv[1]
            ),
            "activity_action_options": _ACTIVITY_ACTION_FILTER_OPTIONS,
            "activity_status_options": _ACTIVITY_STATUS_FILTER_OPTIONS,
            "activity_days_options": _ACTIVITY_DAYS_FILTER_OPTIONS,
        }

    @router.get("/housekeeping/activity", response_class=HTMLResponse)
    def housekeeping_activity(
        request: Request, entity: str = "", action: str = "", status: str = "", days: str = ""
    ) -> HTMLResponse:
        """Von #activity-filter-form (housekeeping.html) abgerufen, wenn einer der
        vier Filter geändert wird — rendert wie housekeeping_stale_entities nur
        die Tabelle neu, nicht die ganze Seite."""
        return deps.templates.TemplateResponse(
            request,
            "_housekeeping_activity_form.html",
            _settings_activity_context(
                entity_filter=entity, action_filter=action, status_filter=status, days_filter=days
            ),
        )

    def _settings_storage_index_context(report: dict | None = None) -> dict:
        report = report if report is not None else deps.storage_reconcile_last()
        if report is None:
            return {"storage_audit": None}
        rows = []
        for row in report["mismatches"]:
            rows.append({
                **row,
                "indexed_visible_rows_label": format_int(row['indexed_visible_rows']),
                "actual_visible_rows_label": format_int(row['actual_visible_rows']),
                "difference_label": format_int(row['actual_visible_rows'] - row['indexed_visible_rows'], signed=True),
                "indexed_size_label": format_size(row["indexed_size_bytes"]),
                "actual_size_label": format_size(row["actual_size_bytes"]),
            })
        checked_at = report.get("checked_at")
        return {
            "storage_audit": {
                **report,
                "rows": rows,
                "checked_at_label": (
                    f"{format_timestamp(checked_at, deps.tz)} {format_time(checked_at, deps.tz)}"
                    if checked_at else "—"
                ),
            }
        }

    def _settings_purge_context(result: str | None = None) -> dict:
        """Liefert die stets sichtbare, rein lesende Bereinigungsvorschau — aus
        dem Zwischenspeicher (siehe deps.refresh_purge_preview_if_stale()), NICHT bei
        jedem Aufruf neu berechnet. Die Aktualisierung übernimmt der
        Wartungsplaner (_maintenance_scheduler_loop()) im Hintergrund; nach einem
        tatsächlichen Purge-Klick erzwingt settings_purge() zusätzlich eine
        sofortige Aktualisierung, damit das Ergebnis nicht die alten Zahlen zeigt."""
        return {"result": result, "purge_preview": deps.load_purge_preview()}

    def _settings_purge_auto_context(saved: bool = False) -> dict:
        return {
            "purge_auto_enabled": deps.index.get_setting("purge_auto_enabled", DEFAULT_PURGE_AUTO_ENABLED),
            "purge_min_age_days": deps.index.get_setting("purge_min_age_days", DEFAULT_PURGE_MIN_AGE_DAYS),
            "purge_auto_options": list(PURGE_AUTO_LABELS.items()),
            "purge_min_age_options": list(PURGE_MIN_AGE_DAYS_LABELS.items()),
            "purge_auto_saved": saved,
        }

    def _settings_retention_context(result: str | None = None) -> dict:
        limited_count = sum(1 for entity in deps.index.list_entities() if entity["retention"] != "unlimited")
        schedule = deps.index.get_setting("retention_enforcement", "off")
        if schedule not in BACKUP_SCHEDULE_LABELS:
            schedule = "off"
        enabled = schedule in ("daily", "weekly")
        next_raw = deps.index.get_setting("retention_enforcement_next_run", "")
        try:
            next_ts = float(next_raw) if next_raw else None
        except ValueError:
            next_ts = None
        if enabled and next_ts is None:
            next_ts = deps.set_next_retention_run(datetime.now(deps.tz))

        retention_overview = deps.load_retention_overview()
        retention_totals = retention_overview.get("totals", {})
        retention_history_30d = deps.index.get_retention_job_totals(time.time() - 30 * 86400)
        retention_history_all = deps.index.get_retention_job_totals(0.0)
        retention_groups = {
            row["retention"]: row for row in retention_overview.get("groups", [])
            if isinstance(row, dict) and row.get("retention")
        }
        by_retention = []
        for row in deps.index.get_stats_by_retention():
            due = retention_groups.get(row["retention"], {})
            rows_due = int(due.get("rows_due", 0) or 0)
            months_due = int(due.get("months_due", 0) or 0)
            next_expiration_ts = due.get("next_expiration_ts")
            if rows_due or months_due:
                next_expiration = tr("Jetzt fällig")
            elif isinstance(next_expiration_ts, (int, float)):
                next_expiration = (
                    f"{format_timestamp(next_expiration_ts, deps.tz)} "
                    f"{format_time(next_expiration_ts, deps.tz)}"
                )
            else:
                next_expiration = "—"
            by_retention.append({
                "label": format_retention(row["retention"]),
                "entity_count": format_int(row["entity_count"]),
                "total_rows": format_int(row['total_rows']),
                "total_size": format_size(row["total_size_bytes"]),
                "rows_due": format_int(rows_due),
                "months_due": months_due,
                "entities_due": int(due.get("entities_due", 0) or 0),
                "bytes_due": format_size(int(due.get("bytes_due", 0) or 0)),
                "next_expiration": next_expiration,
            })

        def display_ts(raw: str | None) -> str:
            try:
                ts = float(raw) if raw else None
            except ValueError:
                ts = None
            return f"{format_timestamp(ts, deps.tz)} {format_time(ts, deps.tz)}" if ts else "—"

        status_labels = {
            "queued": N_("Geplant"), "running": N_("Läuft"), "success": N_("Erfolgreich"),
            "failed": N_("Fehlgeschlagen"), "interrupted": N_("Abgebrochen"), "skipped": N_("Übersprungen"),
        }
        jobs = []
        for job in deps.index.list_retention_jobs(8):
            jobs.append({
                "created_at": f"{format_timestamp(job['created_at'], deps.tz)} {format_time(job['created_at'], deps.tz)}",
                "created_at_ts": job["created_at"],
                "trigger": "Zeitplan" if job["trigger"] == "scheduled" else "Manuell",
                "status": status_labels.get(job["status"], job["status"]),
                "status_key": job["status"],
                "rows_deleted": format_int(job["rows_deleted"]) if job["rows_deleted"] is not None else "—",
                "months_deleted": job["months_deleted"] if job["months_deleted"] is not None else "—",
                "entities_affected": format_int(job["entities_affected"]) if job["entities_affected"] is not None else "—",
                "bytes_freed": format_size(job["bytes_freed"] or 0) if job["bytes_freed"] else "—",
                "error": job["error"],
            })
        with deps.retention_progress.lock:
            running = deps.retention_progress.running
        last_success_raw = deps.index.get_setting("retention_last_success", "")
        return {
            "retention_enforcement_enabled": enabled,
            "retention_enforcement_schedule": schedule,
            "retention_enforcement_options": list(BACKUP_SCHEDULE_LABELS.items()),
            "retention_enforcement_time": deps.index.get_setting("retention_enforcement_time", deps.retention_default_time),
            "retention_enforcement_weekday": int(
                deps.index.get_setting("retention_enforcement_weekday", str(deps.retention_default_weekday))
            ),
            "retention_weekday_options": deps.backup_weekday_options,
            "retention_timezone": str(deps.tz),
            "retention_next_run": display_ts(str(next_ts) if next_ts is not None else None),
            "retention_last_success": display_ts(last_success_raw),
            "retention_last_failure": display_ts(deps.index.get_setting("retention_last_failure", "")),
            "last_run": display_ts(last_success_raw) if last_success_raw else None,
            "retention_jobs": jobs,
            "retention_running": running,
            "limited_retention_count": format_int(limited_count),
            "retention_due_rows": format_int(int(retention_totals.get('rows_deleted', 0) or 0)),
            "retention_due_entities": int(retention_totals.get("entities_affected", 0) or 0),
            "retention_due_months": int(retention_totals.get("months_deleted", 0) or 0),
            "retention_due_size": format_size(int(retention_totals.get("bytes_freed", 0) or 0)),
            "retention_history_30d_rows": format_int(retention_history_30d['rows_deleted']),
            "retention_history_30d_size": format_size(retention_history_30d["bytes_freed"]),
            "retention_history_all_rows": format_int(retention_history_all['rows_deleted']),
            "retention_history_all_size": format_size(retention_history_all["bytes_freed"]),
            "by_retention": by_retention,
            "retention_preview_generated_at": (
                f"{format_timestamp(retention_overview['generated_at'], deps.tz)} "
                f"{format_time(retention_overview['generated_at'], deps.tz)}"
                if isinstance(retention_overview.get("generated_at"), (int, float))
                else tr("Wird berechnet …")
            ),
            "result": result,
        }

    _STALE_ENTITIES_DAY_OPTIONS = [("1", N_("1 Tag")), ("3", N_("3 Tage")), ("7", N_("7 Tage")), ("14", N_("14 Tage")), ("30", N_("30 Tage"))]
    _STALE_ENTITIES_DEFAULT_DAYS = "3"


    def _stale_entities_context(days: str = _STALE_ENTITIES_DEFAULT_DAYS, hist_open: bool = False) -> dict:
        """Entitäten, deren letzter EMPFANGENER Wert (entities.last_seen_ts, sonst last_ts —
        kein neuer Hintergrundjob nötig) länger als der gewählte Schwellwert
        zurückliegt. Meist harmlos (Gerät im Standby, seltener Sensor), aber ein
        früher Hinweis auf eine tote Integration oder eine umbenannte/entfernte
        HA-Entität. Nie empfangene Entitäten (last_ts NULL) erscheinen unabhängig
        vom gewählten Schwellwert immer — für sie gibt es kein sinnvolles "seit
        wann", das sich unter- oder überschreiten ließe.

        Als „historisch“ markierte Entitäten (entities.historic) fehlen in dieser
        Liste und stehen stattdessen vollständig — unabhängig vom Schwellwert,
        auch wenn sie gerade Werte liefern — im eigenen Abschnitt darunter, damit
        sich die Markierung dort wieder zurücknehmen lässt."""
        if days not in dict(_STALE_ENTITIES_DAY_OPTIONS):
            days = _STALE_ENTITIES_DEFAULT_DAYS
        now_ts = time.time()

        def _row(entity, last_ts, days_ago) -> dict:
            since = entity["historic_since"] if entity["historic"] else None
            # „Liefert noch Werte“: seit der Markierung ist ein Wert eingetroffen.
            # Die Zahl ist der Zuwachs von row_count (kann durch Löschen kleiner
            # werden, daher nie unter 0); ohne Markierzeitpunkt keine Aussage.
            alive = since is not None and last_ts is not None and last_ts > since
            return {
                "since_label": formats.format_date(datetime.fromtimestamp(since, deps.tz)) if since is not None else "—",
                "alive": alive,
                "new_values": format_int(max((entity["row_count"] or 0) - (entity["historic_rows"] or 0), 0)) if alive else "0",
                "entity_id": entity["entity_id"],
                "display_name": entity_display_name(entity["entity_id"], entity["friendly_name"], entity["custom_name"]),
                "has_name": bool(entity["custom_name"] or entity["friendly_name"]),
                "last_value_label": (
                    format_datetime_ts(last_ts, deps.tz, comma=True) if last_ts is not None else tr("Nie empfangen")
                ),
                # 10**6 Tage statt float('inf') — sortiert serverseitig genauso
                # zuverlässig an die Spitze, ist aber über data-sort auch für
                # sortable-table.js' parseFloat() im Client ein gültiger Wert
                # ("inf" wird dort zu NaN).
                "days_ago_raw": days_ago if days_ago is not None else 10**6,
                "days_ago_label": tr("{format_value} Tage", format_value=format_value(days_ago, 1)) if days_ago is not None else "—",
                "row_count": format_int(entity["row_count"]),
                "row_count_raw": entity["row_count"],
            }

        rows = []
        historic_rows = []
        for entity in deps.index.list_entities():
            last_ts = entity_last_seen(entity)
            days_ago = None if last_ts is None else (now_ts - last_ts) / 86400
            if entity["historic"]:
                historic_rows.append(_row(entity, last_ts, days_ago))
            elif last_ts is None or days_ago >= inactive_after_days(entity, int(days)):
                rows.append(_row(entity, last_ts, days_ago))
        rows.sort(key=lambda r: r["days_ago_raw"], reverse=True)
        historic_rows.sort(key=lambda r: (not r["alive"], r["display_name"].lower()))
        return {
            "stale_entities": rows,
            "stale_entities_days": days,
            "stale_entities_day_options": _STALE_ENTITIES_DAY_OPTIONS,
            "historic_entities": historic_rows,
            "historic_open": hist_open,
            "historic_alive_count": sum(1 for r in historic_rows if r["alive"]),
        }


    @router.post("/housekeeping/entities/{entity_id}/historic", response_class=HTMLResponse)
    def housekeeping_set_historic(
        request: Request, entity_id: str, value: str = Query("1"), days: str = Query(_STALE_ENTITIES_DEFAULT_DAYS),
        hist_open: str = Query("0"),
    ) -> HTMLResponse:
        """Setzt bzw. entfernt die Markierung „historisch“. Antwortet mit dem
        Inhalt von #stale-entities-body, damit die Liste und der Abschnitt
        darunter in einem Zug aktualisiert werden; die Entitätsseite lädt nach
        dem Aufruf neu und ignoriert den Rumpf."""
        if deps.index.get_entity(entity_id) is None:
            raise HTTPException(status_code=404, detail=tr("Entität nicht gefunden"))
        deps.index.set_entity_historic(entity_id, value == "1")
        return deps.templates.TemplateResponse(
            request, "_stale_entities_body.html", _stale_entities_context(days, hist_open == "1")
        )


    @router.get("/housekeeping/stale-entities", response_class=HTMLResponse)
    def housekeeping_stale_entities(request: Request, days: str = _STALE_ENTITIES_DEFAULT_DAYS) -> HTMLResponse:
        """Von refreshStaleEntities() bzw. dem hx-trigger="change" auf
        #stale-entities-form (housekeeping.html) abgerufen, wenn der Schwellwert
        im Dropdown geändert wird — rendert nur die Tabelle neu, nicht die ganze
        Seite."""
        return deps.templates.TemplateResponse(request, "_stale_entities_body.html", _stale_entities_context(days))


    def _duplicates_auto_view(state: dict) -> dict:
        """Anzeigewerte der Automatik für _duplicates_auto.html (Schalter, Modus, Takt, Läufe der letzten 7 Tage)."""
        def when(ts: float) -> str:
            return f"{format_timestamp(ts, deps.tz)} {format_time_short(ts, deps.tz)}"

        runs = []
        for run in duplicates_auto.runs(deps.index):
            runs.append({
                "when": when(run["created_at"]), "total": run["total"], "first": run["first"], "manual": run["manual"],
                "undone": run["undone"], "run_at_raw": repr(run["run_at"]),
                "summary": (
                    tr("{values} Werte bei {entities}", values=format_int(run["total"]), entities=duplicates_auto.entities_label(len(run["entities"])))
                    if run["total"] else tr("nichts markiert")
                ),
                "entities": [
                    {"entity_id": e["entity_id"], "name": e["name"], "count_label": format_int(e["count"]), "left": e["left"]}
                    for e in run["entities"]
                ],
                "halted_names": [_entity_label(deps.index, entity_id) for entity_id in run["halted"]],
            })
        return {
            "enabled": state["enabled"], "mode": state["mode"],
            "mode_label": tr(DUPLICATES_AUTO_MODES[state["mode"]]),
            "since_label": format_timestamp(state["since"], deps.tz) if state["since"] else "—",
            "last_label": format_time_short(state["last_run"], deps.tz) if state["last_run"] else "—",
            "next_label": (
                tr("gegen {time}", time=format_time_short(state["last_run"] + duplicates_auto.RUN_INTERVAL_SECONDS, deps.tz))
                if state["last_run"] else tr("beim nächsten Takt")
            ),
            "runs": runs,
        }

    def _entity_label(index: Index, entity_id: str) -> str:
        entity = index.get_entity(entity_id)
        return (entity["custom_name"] or entity["friendly_name"] or entity_id) if entity is not None else entity_id

    def _duplicates_context(result: dict | None = None, dialog: dict | None = None, rows: tuple | None = None) -> dict:
        """Kontext von _duplicates_auto.html (Abschnitt „Duplikate“): Tabelle, Schalter, Läufe; ``dialog`` öffnet die
        Bestätigung zum Einschalten bzw. Ändern des Modus."""
        state = duplicates_auto.settings(deps.index)
        _, duplicates_by_entity, duplicates_total = rows or _duplicate_rows_for_display()
        return {
            "duplicates_by_entity": duplicates_by_entity, "duplicates_total": duplicates_total,
            "dup_auto": _duplicates_auto_view(state), "dup_auto_limit": duplicates_auto.MAX_PER_ENTITY,
            "dup_result": result, "dup_dialog": dialog,
        }

    def _duplicates_dialog(mode: str, change: bool) -> dict:
        texts = {
            "identical": tr("Zwei identische Zeilen zur selben Zeit: eine bleibt. Dabei geht nichts verloren."),
            "all": tr("Je Zeitstempel bleibt der größte Wert. Passt zu Zählern, bei Messwerten ist das eine Annahme."),
        }
        return {
            "mode": mode, "change": change,
            "modes": [(value, tr(label), texts[value]) for value, label in DUPLICATES_AUTO_MODES.items()],
            "preview": duplicates_auto.preview(deps.index, mode),
        }

    def _duplicates_response(request: Request, result: dict | None = None, dialog: dict | None = None) -> HTMLResponse:
        return deps.templates.TemplateResponse(request, "_duplicates_auto.html", _duplicates_context(result, dialog))

    def _form_mode(form) -> str:
        mode = str(form.get("mode", ""))
        if mode not in DUPLICATES_AUTO_MODES:
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe"))
        return mode

    @router.get("/housekeeping/duplicates/auto", response_class=HTMLResponse)
    def duplicates_auto_view(request: Request) -> HTMLResponse:
        """Abschnitt „Duplikate“ ohne Dialog (z. B. nach „Abbrechen“)."""
        return _duplicates_response(request)

    @router.post("/housekeeping/duplicates/auto/preview", response_class=HTMLResponse)
    def duplicates_auto_preview(request: Request, mode: str = Form(""), change: str = Form("")) -> HTMLResponse:
        """Schalter „Automatisch entfernen“ (aus → an) oder „Modus ändern“: zeigt die Bestätigung samt Vorschau,
        schreibt aber nichts. Gewechselter Modus lädt die Vorschau neu."""
        if mode not in DUPLICATES_AUTO_MODES:
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe"))
        return _duplicates_response(request, dialog=_duplicates_dialog(mode, bool(change)))

    @router.post("/housekeeping/duplicates/auto/enable", response_class=HTMLResponse)
    def duplicates_auto_enable(request: Request, mode: str = Form("")) -> HTMLResponse:
        if mode not in DUPLICATES_AUTO_MODES:
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe"))
        duplicates_auto.enable(deps.index, mode, time.time())
        return _duplicates_response(request, {
            "message": tr("Automatik eingeschaltet."),
            "note": tr("Der erste Lauf kommt beim nächsten Wartungstakt (innerhalb weniger Minuten). Jeder Lauf erscheint hier und als Meldung."),
        })

    @router.post("/housekeeping/duplicates/auto/mode", response_class=HTMLResponse)
    def duplicates_auto_mode(request: Request, mode: str = Form("")) -> HTMLResponse:
        if mode not in DUPLICATES_AUTO_MODES:
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe"))
        duplicates_auto.set_mode(deps.index, mode)
        return _duplicates_response(request, {"message": tr("Modus geändert."), "note": tr("Er gilt ab dem nächsten Lauf.")})

    @router.post("/housekeeping/duplicates/auto/disable", response_class=HTMLResponse)
    def duplicates_auto_disable(request: Request) -> HTMLResponse:
        duplicates_auto.disable(deps.index)
        return _duplicates_response(request, {
            "message": tr("Automatik ausgeschaltet."),
            "note": tr("Bereits markierte Werte bleiben markiert und lassen sich weiter zurücknehmen."),
        })

    @router.post("/housekeeping/duplicates/auto/undo", response_class=HTMLResponse)
    async def duplicates_auto_undo(request: Request) -> HTMLResponse:
        """Nimmt einen Lauf (oder nur eine Entität daraus) zurück."""
        form = await request.form()
        try:
            run_at = float(form.get("run_at", ""))
        except ValueError:
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe")) from None
        entity_id = str(form.get("entity_id", "")) or None
        restored = await run_in_threadpool(duplicates_auto.undo_run, deps.index, run_at, _bounded_entity_lock, entity_id)
        if restored:
            deps.invalidate_purge_preview()
        return _duplicates_response(request, {
            "message": tr("{values} Werte wiederhergestellt.", values=format_int(restored)),
            "note": tr("Diese Zeitstempel werden nicht erneut automatisch entfernt."),
        })

    @router.post("/housekeeping/duplicates/auto/resume", response_class=HTMLResponse)
    async def duplicates_auto_resume(request: Request) -> HTMLResponse:
        """„Fortsetzen“ bei einer angehaltenen Entität: räumt sie jetzt ohne Sicherung auf."""
        form = await request.form()
        entity_id = str(form.get("entity_id", ""))
        if deps.index.get_entity(entity_id) is None:
            raise HTTPException(status_code=404, detail=tr("Entität nicht gefunden"))
        marked = await run_in_threadpool(
            duplicates_auto.resume_entity, deps.data_dir, deps.index, deps.tz, entity_id, _bounded_entity_lock
        )
        if marked:
            deps.invalidate_purge_preview()
        return _duplicates_response(request, {
            "message": tr("{values} Werte markiert.", values=format_int(marked)) if marked else tr("Nichts zu markieren."),
            "note": tr("Die Automatik läuft für diese Entität wieder mit."),
        })

    def _duplicates_auto_field_context(entity_id: str) -> dict:
        entity = deps.index.get_entity(entity_id)
        return {
            "entity_id": entity_id,
            "dup_state": entity_status_for_field(entity),
        }

    def entity_status_for_field(entity) -> dict:
        state = duplicates_auto.settings(deps.index)
        status, _ = duplicates_auto.entity_status(entity, state["mode"])
        return {"status": status, "global_on": state["enabled"], "exempt": entity["duplicates_auto"] == "off"}

    @router.post("/entities/{entity_id}/duplicates-auto", response_class=HTMLResponse)
    def entity_duplicates_auto(request: Request, entity_id: str, mode: str = Form(""), from_: str = Form("", alias="from")) -> HTMLResponse:
        """Ausnahme „Duplikate nie automatisch entfernen“ je Entität (``off``) oder zurück zur globalen Einstellung
        (``inherit``). Kommt von der Konfiguration (liefert nur das Feld) oder aus Housekeeping (liefert den Abschnitt)."""
        if mode not in ("inherit", "off"):
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe"))
        if deps.index.get_entity(entity_id) is None:
            raise HTTPException(status_code=404, detail=tr("Entität nicht gefunden"))
        deps.index.set_duplicates_auto(entity_id, mode)
        if from_ == "housekeeping":
            return _duplicates_response(request)
        return deps.templates.TemplateResponse(request, "_duplicates_auto_field.html", _duplicates_auto_field_context(entity_id))

    deps.templates.env.globals["duplicates_auto_field"] = lambda entity_id: (
        _duplicates_auto_field_context(entity_id) if deps.index.get_entity(entity_id) is not None else None
    )

    # --- Lücken-Erkennung: Übersicht und Sammelaktion (Housekeeping) ---------------------------------------------
    # Beide Übersichten starten mit „Eingeschaltet“ (Schwelle nicht „Aus“): Wer die Erkennung für die meisten
    # Entitäten ausgeschaltet hat, sähe sonst unter „Alle“ eine lange Liste, in der nichts zu tun ist. „Ausgeschaltet“ und
    # „Alle“ bleiben als Chips erreichbar (ausgeschaltete ohne Messung nur unter „Alle“). Der Schlüssel gehört in die Whitelists unten, denn alle Sammelaktionen rechnen
    # ihre Zeilen mit dem Filter aus dem Formular neu aus; unbekannte Werte fallen auf diesen Standard zurück.
    _OVERVIEW_DEFAULT_FILTER = "enabled"

    def _overview_counts(rows: list[dict], filters: tuple[str, ...]) -> dict[str, int]:
        """Zähler der Chips: je Beurteilung die Zeilen, „Eingeschaltet“ nach der Einstellung (nicht nach der Beurteilung)."""
        counts = {key: sum(1 for r in rows if r["status"] == key) for key in filters if key not in ("all", "enabled")}
        counts["enabled"] = sum(1 for r in rows if r["threshold"] != "off")
        return counts

    def _overview_shown(rows: list[dict], status: str) -> list[dict]:
        if status == "all":
            return rows
        if status == "enabled":
            # Nach der Einstellung, nicht nach der Beurteilung: Eine ausgeschaltete Entität ohne Messung gilt dort als
            # „Noch keine Empfehlung“ und wäre sonst im Standard sichtbar.
            return [r for r in rows if r["threshold"] != "off"]
        return [r for r in rows if r["status"] == status]

    _GAP_FILTERS = ("enabled", "all", "too_sensitive", "unsuitable", "finer", "ok", "disabled", "insufficient")

    def _write_thresholds(field: str, changes: list[tuple[str, str]]) -> set[str]:
        """Schreibt die Schwellen (Entität, Stufe) in ``field`` und liefert die geänderten Entitäten. Gewartet wird nur auf
        die erste gesperrte: Ein Backup oder Import sperrt alle, sonst summierte sich die Wartezeit je Entität."""
        written: set[str] = set()
        timeout = STORAGE_LOCKED_TIMEOUT_SECONDS
        for entity_id, threshold in changes:
            try:
                with deps.coordinator.entity(entity_id, timeout=timeout):
                    deps.index.set_config(entity_id, **{field: threshold})
                written.add(entity_id)
            except CoordinatorBusy:
                timeout = 0
        return written

    def _gap_status(value) -> str:
        """Gewählter Filter („Chip“) der Übersicht; Unbekanntes gilt als „alle“."""
        return value if value in _GAP_FILTERS else _OVERVIEW_DEFAULT_FILTER

    def _gap_overview_context(
        *, message: str | None = None, undo: list[str] | None = None, confirm: dict | None = None, status: str = _OVERVIEW_DEFAULT_FILTER,
    ) -> dict:
        """Zeilen des Abschnitts „Lücken-Erkennung“: je Entität Methode, Schwelle, gefundene Lücken (aus dem Cache der
        Datenqualität, nur zur aktuellen Schwelle und Methode gültig, sonst „–“) und Beginn der Aufzeichnung. ``status``
        schränkt die gezeigten Zeilen auf eine Beurteilung ein; die Zähler der Chips gelten immer für alle."""
        entries = deps.index.list_cleanup_alltime_stats(with_daily=False)
        entities = [e for e in deps.index.list_entities() if e["aggregation_type"] != STATE_TYPE]
        recommendations = gap_recommendation.recommendations(deps.index, entities, entries, time.time())
        energy_texts = entity_usage.energy_entity_ids(deps.index)
        rows = []
        for entity in entities:
            entity_id = entity["entity_id"]
            recommendation = recommendations[entity_id]
            details = gap_recommendation.describe(entity, recommendation)
            differs = gap_recommendation.differs(entity, recommendation)
            method = gap_method(entity)
            entry = entries.get(entity_id)
            off = entity["gap_threshold"] == "off"
            measured = (
                not off and entry is not None and "counts" in entry and cleanup_stats.gaps_measured(entity, entry)
                and cleanup_stats.gaps_assessed(entity)
            )
            gaps = ((entry.get("counts") or {}).get("gaps") or 0) if measured else None
            since = entity["receive_gaps_since"]
            rows.append({
                "entity_id": entity_id,
                "friendly_name": entity["custom_name"] or entity["friendly_name"] or entity_id,
                "method": method,
                "method_label": tr("Empfangene Werte") if method == "receive" else tr("Gespeicherte Werte"),
                "threshold": entity["gap_threshold"],
                "threshold_label": GAP_THRESHOLD_LABELS.get(entity["gap_threshold"], entity["gap_threshold"]),
                "gaps": gaps,
                "gaps_label": format_int(gaps) if gaps is not None else "–",
                "since_label": (
                    formats.format_date(datetime.fromtimestamp(since, deps.tz)) if since is not None else tr("noch nicht begonnen")
                ) if method == "receive" else "–",
                "status": recommendation["status"],
                "recommended": recommendation["recommended"],
                "differs": differs,
                "energy": entity_id in energy_texts,
                # „Aus“ hat im Energiedashboard eine Nebenwirkung (siehe ENERGY_OFF_NOTE): nur einzeln und bewusst.
                "actionable": (
                    differs and recommendation["status"] in gap_recommendation.ACTIONABLE
                    and not (recommendation["recommended"] == "off" and entity_id in energy_texts)
                ),
                **details,
            })
            if recommendation["recommended"] == "off" and entity_id in energy_texts and differs:
                rows[-1]["status_tip"] += " " + tr(str(gap_recommendation.ENERGY_OFF_NOTE))
        rows.sort(key=lambda r: (r["rank"], r["gaps"] is None, -(r["gaps"] or 0), r["friendly_name"].lower()))
        counts = _overview_counts(rows, _GAP_FILTERS)
        shown = _overview_shown(rows, status)
        return {
            "rows": shown, "total": len(rows), "counts": counts, "status": status,
            "message": message, "undo": undo or [], "confirm": confirm,
            "threshold_options": list(GAP_THRESHOLD_LABELS.items()),
            "actionable_count": sum(1 for r in shown if r["actionable"]),
        }

    def _gap_chosen_rows(form) -> list[dict]:
        """Gewählte Zeilen: bei „alle“ die des Filters, sonst die genannten Entitäten, egal in welchem Filter sie gerade
        stehen (siehe _outlier_chosen_rows)."""
        everything = bool(form.get("all"))
        rows = _gap_overview_context(status=_gap_status(form.get("status")) if everything else "all")["rows"]
        if everything:
            return rows
        listed = {row["entity_id"]: row for row in rows}
        chosen = dict.fromkeys(str(v) for k, v in form.multi_items() if k == "entity_id")
        return [listed[i] for i in chosen if i in listed]

    def _gap_overview_targets(form) -> tuple[list[dict], str | None]:
        """Zu ändernde Entitäten (alle oder die gewählten) und die gewünschte Schwelle. Entitäten, die schon darauf
        stehen oder nicht in der Übersicht vorkommen, fallen heraus; ungültige Schwellen werden abgelehnt."""
        threshold = form.get("threshold")
        if threshold is None or str(threshold) not in GAP_THRESHOLD_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Lücken-Schwellwert"))
        threshold = str(threshold)
        return [row for row in _gap_chosen_rows(form) if row["threshold"] != threshold], threshold

    def _gap_groups(targets: list[dict]) -> list[dict]:
        groups: dict[str, dict] = {}
        for row in targets:
            groups.setdefault(row["threshold"], {"label": row["threshold_label"], "count": 0})["count"] += 1
        return sorted(groups.values(), key=lambda g: -g["count"])

    def _gap_overview_response(request: Request, **context) -> HTMLResponse:
        return deps.templates.TemplateResponse(request, "_gap_overview.html", {"gap_overview": _gap_overview_context(**context)})

    @router.get("/housekeeping/luecken-erkennung", response_class=HTMLResponse)
    def gap_overview_view(request: Request, status: str = _OVERVIEW_DEFAULT_FILTER) -> HTMLResponse:
        return _gap_overview_response(request, status=_gap_status(status))

    @router.post("/housekeeping/luecken-erkennung/preview", response_class=HTMLResponse)
    @_form_in_threadpool
    def gap_overview_preview(request: Request, form) -> HTMLResponse:
        targets, threshold = _gap_overview_targets(form)
        confirm = {
            "status": _gap_status(form.get("status")),
            "entity_ids": [t["entity_id"] for t in targets], "count": len(targets),
            "threshold": threshold, "threshold_label": GAP_THRESHOLD_LABELS[threshold], "groups": _gap_groups(targets),
            "energy_names": [t["friendly_name"] for t in targets if t["energy"]] if threshold == "off" else [],
            "entities": [
                {"name": t["friendly_name"], "id": t["entity_id"], "old": t["threshold_label"], "new": GAP_THRESHOLD_LABELS[threshold]}
                for t in targets
            ],
        }
        return _gap_overview_response(request, confirm=confirm, status=confirm["status"])

    def _gap_set(request: Request, changes: list[tuple[dict, str]], status: str = _OVERVIEW_DEFAULT_FILTER) -> HTMLResponse:
        """Setzt die Schwelle je Entität (Zeile, neue Schwelle) und stößt die Neumessung der Lücken an. Nur die Einstellung
        ändert sich, nie Daten; eine gerade gesperrte Entität (Backup, Import) bleibt stehen."""
        written = _write_thresholds("gap_threshold", [(row["entity_id"], threshold) for row, threshold in changes])
        done = [(row, threshold) for row, threshold in changes if row["entity_id"] in written]
        busy = len(changes) - len(done)
        remeasured = data_quality.request_remeasure(deps.index, [r["entity_id"] for r, _t in done]) if done else 0

        def label(threshold: str) -> str:
            return tr("Aus") if threshold == "off" else tr(str(GAP_THRESHOLD_LABELS[threshold]))

        targets = {t for _r, t in done}
        if len(done) == 1:
            row, threshold = done[0]
            message = tr("„{name}“: Lücken-Erkennung von {old} auf {new} gesetzt.", name=row["friendly_name"],
                         old=tr(str(row["threshold_label"])), new=label(threshold))
        elif done and len(targets) == 1:
            message = tr("{count} Entitäten auf {new} gesetzt.", count=len(done), new=label(next(iter(targets))))
        elif done:
            message = tr("{count} Empfehlungen übernommen.", count=len(done))
        else:
            message = tr("Nichts zu ändern.")
        if done:
            message += " " + tr("Die Lücken werden neu gemessen.")
        if busy:
            message += " " + tr("{busy} Entität(en) waren gerade gesperrt und blieben unverändert.", busy=busy)
        logger.info("Lücken-Erkennung gesetzt · event=gap_threshold_bulk_set count=%d busy=%d remeasure=%d",
                    len(done), busy, remeasured)
        return _gap_overview_response(
            request, message=message, undo=[f"{r['entity_id']}|{r['threshold']}" for r, _t in done], status=status,
        )

    @router.post("/housekeeping/luecken-erkennung/apply", response_class=HTMLResponse)
    @_form_in_threadpool
    def gap_overview_apply(request: Request, form) -> HTMLResponse:
        targets, threshold = _gap_overview_targets(form)
        return _gap_set(request, [(row, threshold) for row in targets], _gap_status(form.get("status")))

    def _gap_recommendation_targets(form) -> list[dict]:
        """Entitäten, bei denen die Empfehlung etwas ändert: für „alle“ nur die gestörten (zu empfindlich, nicht
        geeignet) im gewählten Filter, bei einer Auswahl jede gewählte mit abweichender Empfehlung. Die Empfehlung wird hier neu berechnet,
        nicht aus dem Browser übernommen. ``from_all`` kommt aus dem Popup von „alle“: Es nennt die gezeigten Entitäten, die
        Einschränkung (kein „Aus“ im Energiedashboard) gilt weiter, falls sich die Empfehlung inzwischen geändert hat."""
        needed = "actionable" if form.get("all") or form.get("from_all") else "differs"
        return [row for row in _gap_chosen_rows(form) if row[needed]]

    @router.post("/housekeeping/luecken-erkennung/recommend/preview", response_class=HTMLResponse)
    @_form_in_threadpool
    def gap_recommend_preview(request: Request, form) -> HTMLResponse:
        targets = _gap_recommendation_targets(form)
        groups: dict[tuple[str, str], int] = {}
        for row in targets:
            key = (str(row["threshold_label"]), row["recommended_label"])
            groups[key] = groups.get(key, 0) + 1
        confirm = {
            "mode": "recommend", "from_all": bool(form.get("all")), "status": _gap_status(form.get("status")),
            "entity_ids": [t["entity_id"] for t in targets],
            "count": len(targets),
            "groups": [{"old": o, "new": n, "count": c} for (o, n), c in sorted(groups.items(), key=lambda kv: -kv[1])],
            "energy_names": [t["friendly_name"] for t in targets if t["energy"] and t["recommended"] == "off"],
            "entities": [
                {"name": t["friendly_name"], "id": t["entity_id"], "old": t["threshold_label"], "new": t["recommended_label"]}
                for t in targets
            ],
        }
        return _gap_overview_response(request, confirm=confirm, status=confirm["status"])

    @router.post("/housekeeping/luecken-erkennung/recommend/apply", response_class=HTMLResponse)
    @_form_in_threadpool
    def gap_recommend_apply(request: Request, form) -> HTMLResponse:
        return _gap_set(
            request, [(row, row["recommended"]) for row in _gap_recommendation_targets(form)], _gap_status(form.get("status")),
        )

    @router.post("/housekeeping/luecken-erkennung/undo", response_class=HTMLResponse)
    @_form_in_threadpool
    def gap_overview_undo(request: Request, form) -> HTMLResponse:
        """Stellt die vorherigen Schwellen wieder her. Die Werte kommen vom Browser und werden gegen die Stufen und die
        vorhandenen Entitäten geprüft; mehr als „Schwelle dieser Entität zurücksetzen“ ist damit nicht möglich."""
        changes: list[tuple[str, str]] = []
        for key, value in form.multi_items():
            if key != "undo" or "|" not in str(value):
                continue
            entity_id, _sep, old = str(value).rpartition("|")
            if old not in GAP_THRESHOLD_LABELS or deps.index.get_entity(entity_id) is None:
                continue
            changes.append((entity_id, old))
        written = _write_thresholds("gap_threshold", changes)
        restored = [entity_id for entity_id, _old in changes if entity_id in written]
        if restored:
            data_quality.request_remeasure(deps.index, restored)
        message = tr("{count} Änderung(en) zurückgenommen. Die Lücken werden neu gemessen.", count=len(restored))
        return _gap_overview_response(request, message=message, status=_gap_status(form.get("status")))

    # --- Ausreißer-Erkennung: Beurteilung und Sammelaktion (Housekeeping) ----------------------------------------
    _OUTLIER_FILTERS = ("enabled", "all", "too_sensitive", "unsuitable", "blind", "coarser", "finer", "ok", "disabled", "insufficient")

    def _outlier_status(value) -> str:
        """Gewählter Filter („Chip“) der Übersicht; Unbekanntes gilt als „alle“."""
        return value if value in _OUTLIER_FILTERS else _OVERVIEW_DEFAULT_FILTER

    def _outlier_overview_context(
        *, message: str | None = None, undo: list[str] | None = None, confirm: dict | None = None, status: str = _OVERVIEW_DEFAULT_FILTER,
    ) -> dict:
        """Zeilen des Abschnitts „Ausreißer“: je Entität mit Ausreißer-Erkennung Schwelle, Beurteilung und die Grenzfälle
        je Stufe (aus dem Stufen-Profil im Cache, siehe outlier_recommendation). Entitäten, bei denen die Erkennung
        strukturell nicht angeboten wird (Schalter, Zustände), kommen nicht vor."""
        entries = deps.index.list_cleanup_alltime_stats(with_daily=False)
        entities = [e for e in deps.index.list_entities() if outlier_detection_applies(e["aggregation_type"])]
        recommendations = outlier_recommendation.recommendations(entities, entries, time.time())
        rows = []
        for entity in entities:
            entity_id = entity["entity_id"]
            recommendation = recommendations[entity_id]
            details = outlier_recommendation.describe(entity, recommendation)
            differs = outlier_recommendation.differs(entity, recommendation)
            recommended = recommendation["recommended"]
            show_recommended = recommended is not None and recommendation["status"] != outlier_recommendation.STATUS_UNSUITABLE
            steps = [
                {
                    "label": tr(str(OUTLIER_THRESHOLD_LABELS[str(tier)])), "count": format_value(count, 0),
                    "current": str(tier) == entity["outlier_threshold"], "recommended": show_recommended and differs and str(tier) == recommended,
                }
                for tier, count in sorted((recommendation["tier_borderline"] or {}).items())
            ]
            rows.append({
                "entity_id": entity_id,
                "friendly_name": entity["custom_name"] or entity["friendly_name"] or entity_id,
                "threshold": entity["outlier_threshold"],
                "threshold_label": OUTLIER_THRESHOLD_LABELS.get(entity["outlier_threshold"], entity["outlier_threshold"]),
                "status": recommendation["status"],
                "steps": steps,
                "errors": recommendation["errors"],
                "errors_label": (
                    format_value(recommendation["errors"], 1 if recommendation["errors"] < 10 else 0)
                    if recommendation["errors"] is not None else "–"
                ),
                "recommended": recommended if show_recommended else None,
                "differs": differs,
                **details,
            })
            if not show_recommended:
                rows[-1]["recommended_label"] = "–"
        rows.sort(key=lambda r: (r["rank"], -(r["errors"] or 0), r["friendly_name"].lower()))
        counts = _overview_counts(rows, _OUTLIER_FILTERS)
        shown = _overview_shown(rows, status)
        return {
            "rows": shown, "total": len(rows), "counts": counts, "status": status, "message": message,
            "undo": undo or [], "confirm": confirm,
            # Sammelknopf „Alle übernehmen“: gilt für die sichtbaren Zeilen (gewählter Filter) mit abweichender Empfehlung.
            "differs_count": sum(1 for r in shown if r["differs"]),
            "threshold_options": list(OUTLIER_THRESHOLD_LABELS.items()), "default_threshold": DEFAULT_OUTLIER_THRESHOLD,
        }

    def _outlier_chosen_rows(form) -> list[dict]:
        """Gewählte Zeilen: bei „alle“ die des Filters, sonst die genannten Entitäten, egal in welchem Filter sie gerade
        stehen. Die Hintergrundmessung verschiebt sie zwischen Vorschau und Bestätigung; geändert wird, was das Popup nannte."""
        everything = bool(form.get("all"))
        rows = _outlier_overview_context(status=_outlier_status(form.get("status")) if everything else "all")["rows"]
        if everything:
            return rows
        listed = {row["entity_id"]: row for row in rows}
        chosen = dict.fromkeys(str(v) for k, v in form.multi_items() if k == "entity_id")
        return [listed[i] for i in chosen if i in listed]

    def _outlier_overview_targets(form) -> tuple[list[dict], str]:
        """Zu ändernde Entitäten (alle im gewählten Filter oder die gewählten) und die gewünschte Schwelle. Entitäten, die
        schon darauf stehen oder nicht in der Übersicht vorkommen, fallen heraus; ungültige Schwellen werden abgelehnt."""
        threshold = str(form.get("threshold"))
        if threshold not in OUTLIER_THRESHOLD_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Ausreißer-Schwellwert"))
        return [row for row in _outlier_chosen_rows(form) if row["threshold"] != threshold], threshold

    def _outlier_recommendation_targets(form) -> list[dict]:
        """Entitäten, bei denen die Empfehlung etwas ändert: für „alle“ jede im gewählten Filter sichtbare, bei einer Auswahl
        jede gewählte, jeweils mit abweichender Empfehlung. Die Empfehlung wird hier neu berechnet, nicht aus dem Browser
        übernommen."""
        return [row for row in _outlier_chosen_rows(form) if row["differs"]]

    def _outlier_overview_response(request: Request, **context) -> HTMLResponse:
        return deps.templates.TemplateResponse(request, "_outlier_overview.html", {"outlier_overview": _outlier_overview_context(**context)})

    @router.get("/housekeeping/ausreisser", response_class=HTMLResponse)
    def outlier_overview_view(request: Request, status: str = _OVERVIEW_DEFAULT_FILTER) -> HTMLResponse:
        return _outlier_overview_response(request, status=_outlier_status(status))

    def _outlier_confirm(request: Request, form, changes: list[tuple[dict, str]], **mode) -> HTMLResponse:
        """Bestätigung mit alter und neuer Schwelle je Entität; schreibt nichts."""
        def label(threshold: str) -> str:
            return tr(str(OUTLIER_THRESHOLD_LABELS[threshold]))

        groups: dict[tuple[str, str], int] = {}
        for row, new in changes:
            key = (label(row["threshold"]), label(new))
            groups[key] = groups.get(key, 0) + 1
        confirm = {
            "status": _outlier_status(form.get("status")),
            "entity_ids": [row["entity_id"] for row, _new in changes], "count": len(changes),
            "groups": [{"old": o, "new": n, "count": c} for (o, n), c in sorted(groups.items(), key=lambda kv: -kv[1])],
            "entities": [
                {"name": row["friendly_name"], "id": row["entity_id"], "old": label(row["threshold"]), "new": label(new)}
                for row, new in changes
            ],
            # Einschalten prüft auch die alten Werte: Die Meldung „Neue Befunde“ kann danach einmal eine große Zahl nennen.
            "switches_on": any(row["threshold"] == "off" and new != "off" for row, new in changes),
            **mode,
        }
        return _outlier_overview_response(request, confirm=confirm, status=confirm["status"])

    @router.post("/housekeeping/ausreisser/preview", response_class=HTMLResponse)
    @_form_in_threadpool
    def outlier_overview_preview(request: Request, form) -> HTMLResponse:
        targets, threshold = _outlier_overview_targets(form)
        return _outlier_confirm(
            request, form, [(row, threshold) for row in targets],
            mode="own", threshold=threshold, threshold_label=tr(str(OUTLIER_THRESHOLD_LABELS[threshold])),
        )

    @router.post("/housekeeping/ausreisser/apply", response_class=HTMLResponse)
    @_form_in_threadpool
    def outlier_overview_apply(request: Request, form) -> HTMLResponse:
        targets, threshold = _outlier_overview_targets(form)
        return _outlier_set(request, [(row, threshold) for row in targets], _outlier_status(form.get("status")))

    @router.post("/housekeeping/ausreisser/recommend/preview", response_class=HTMLResponse)
    @_form_in_threadpool
    def outlier_recommend_preview(request: Request, form) -> HTMLResponse:
        return _outlier_confirm(
            request, form, [(row, row["recommended"]) for row in _outlier_recommendation_targets(form)], mode="recommend",
        )

    @router.post("/housekeeping/ausreisser/recommend/apply", response_class=HTMLResponse)
    @_form_in_threadpool
    def outlier_recommend_apply(request: Request, form) -> HTMLResponse:
        return _outlier_set(
            request, [(row, row["recommended"]) for row in _outlier_recommendation_targets(form)], _outlier_status(form.get("status")),
            recommended=True,
        )

    def _outlier_set(
        request: Request, changes: list[tuple[dict, str]], status: str, *, recommended: bool = False,
    ) -> HTMLResponse:
        """Setzt die Schwelle je Entität (Zeile, neue Schwelle) und stößt die Neumessung an. Nur die Einstellung ändert
        sich, nie Daten; eine gerade gesperrte Entität (Backup, Import) bleibt stehen."""
        written = _write_thresholds("outlier_threshold", [(row["entity_id"], threshold) for row, threshold in changes])
        done = [(row, threshold) for row, threshold in changes if row["entity_id"] in written]
        busy = len(changes) - len(done)
        remeasured = data_quality.request_remeasure(deps.index, [r["entity_id"] for r, _t in done]) if done else 0
        if len(done) == 1:
            row, threshold = done[0]
            message = tr("„{name}“: Ausreißer-Schwelle von {old} auf {new} gesetzt.", name=row["friendly_name"],
                         old=tr(str(row["threshold_label"])), new=tr(str(OUTLIER_THRESHOLD_LABELS[threshold])))
        elif done and recommended:
            message = tr("{count} Empfehlungen übernommen.", count=len(done))
        elif done:
            message = tr("{count} Entitäten auf {new} gesetzt.", count=len(done),
                         new=tr(str(OUTLIER_THRESHOLD_LABELS[done[0][1]])))
        else:
            message = tr("Nichts zu ändern.")
        if done:
            message += " " + tr("Die Ausreißer werden neu gemessen.")
        if busy:
            message += " " + tr("{busy} Entität(en) waren gerade gesperrt und blieben unverändert.", busy=busy)
        logger.info("Ausreißer-Schwelle gesetzt · event=outlier_threshold_bulk_set count=%d busy=%d remeasure=%d",
                    len(done), busy, remeasured)
        return _outlier_overview_response(
            request, message=message, undo=[f"{r['entity_id']}|{r['threshold']}" for r, _t in done],
            status=status,
        )

    @router.post("/housekeeping/ausreisser/undo", response_class=HTMLResponse)
    @_form_in_threadpool
    def outlier_overview_undo(request: Request, form) -> HTMLResponse:
        """Stellt die vorherigen Schwellen wieder her. Die Werte kommen vom Browser und werden gegen die Stufen und die
        vorhandenen Entitäten geprüft; mehr als „Schwelle dieser Entität zurücksetzen“ ist damit nicht möglich."""
        changes: list[tuple[str, str]] = []
        for key, value in form.multi_items():
            if key != "undo" or "|" not in str(value):
                continue
            entity_id, _sep, old = str(value).rpartition("|")
            entity = deps.index.get_entity(entity_id)
            if old not in OUTLIER_THRESHOLD_LABELS or entity is None or not outlier_detection_applies(entity["aggregation_type"]):
                continue
            changes.append((entity_id, old))
        written = _write_thresholds("outlier_threshold", changes)
        restored = [entity_id for entity_id, _old in changes if entity_id in written]
        if restored:
            data_quality.request_remeasure(deps.index, restored)
        message = tr("{count} Änderung(en) zurückgenommen. Die Ausreißer werden neu gemessen.", count=len(restored))
        return _outlier_overview_response(request, message=message, status=_outlier_status(form.get("status")))

    @router.get("/housekeeping", response_class=HTMLResponse)
    def housekeeping_view(request: Request) -> HTMLResponse:
        """Sammelt Dinge, die niemandem auffallen, solange man nicht gezielt danach
        sucht: ungenutzte Charts/Tabellen (kein Dashboard-Pin), Entitäten mit
        erkannten Duplikaten (bestehender globaler Schnappschuss, siehe
        _duplicate_rows_for_display), Entitäten ohne neue Werte, Entitäten mit
        auffällig hoher Ausreißer-Quote und mit unwirksamer Lücken-Erkennung. Wiederholungen sind bewusst noch nicht
        enthalten (siehe Diskussion zu Schwellwert/Kalibrierung)."""
        aggregation_types = {
            row["entity_id"]: row["aggregation_type"] for row in deps.index.list_entities()
        }
        unused_charts = [
            {
                "id": c["id"],
                "name": c["name"],
                "entity_count": len(c["entity_ids"]),
                "range_label": dict(deps.chart_range_options).get(c["range_key"], c["range_key"]),
                "type_label": deps.chart_type_label(c, aggregation_types),
            }
            for c in deps.index.list_unused_saved_charts()
        ]
        unused_tables = [
            {"id": t["id"], "name": t["name"], "row_count": t["row_count"], "column_count": t["column_count"]}
            for t in deps.index.list_unused_saved_tables()
        ]
        duplicates_auto.mark_seen(deps.index)  # die Glocken-Meldung über automatische Läufe gilt mit dem Besuch als gesehen
        return deps.templates.TemplateResponse(
            request,
            "housekeeping.html",
            {
                "unused_charts": unused_charts,
                "unused_tables": unused_tables,
                "chart_count": deps.index.count_saved_charts(),
                "table_count": deps.index.count_saved_tables(),
                **_duplicates_context(rows=_duplicate_rows_for_display()),
                **_counter_decreases_context(),
                "data_quality": data_quality.build_matrix(deps.index),
                "gap_overview": _gap_overview_context(),
                "outlier_overview": _outlier_overview_context(),
                **_stale_entities_context(),
                **_host_disk_usage_context(),
                **_settings_storage_index_context(),
                **_settings_purge_context(),
                **_settings_purge_auto_context(),
                **_settings_retention_context(),
                **_settings_rotation_context(),
                **_settings_compact_context(),
                **_settings_activity_context(),
            },
        )

    @router.post("/settings/archivierung", response_class=HTMLResponse)
    @_form_in_threadpool
    def settings_archivierung(request: Request, form) -> HTMLResponse:
        """Speichert die globalen Standardwerte für neu erkannte Entitäten
        (Einstellungen-Bereich, Konzept Abschnitt 03) — wirkt nur auf Entitäten,
        die AB JETZT zum ersten Mal einen Wert senden; bereits archivierte
        Entitäten behalten ihre individuelle Einstellung aus der jeweiligen
        Konfigurationsseite unverändert (Index.get_or_create_entity() greift nur
        beim Neuanlegen auf diese Standardwerte zu)."""
        fields = {
            "default_resolution": (form.get("default_resolution"), RESOLUTION_LABELS, tr("Ungültige Auflösung")),
            "default_retention": (form.get("default_retention"), RETENTION_LABELS, tr("Ungültige Aufbewahrung")),
            "default_decimals": (form.get("default_decimals"), DECIMALS_LABELS, tr("Ungültige Nachkommastellen")),
            "default_value_filter": (form.get("default_value_filter"), VALUE_FILTER_LABELS, tr("Ungültiger Wertänderungsfilter")),
            "default_value_filter_heartbeat": (form.get("default_value_filter_heartbeat"), VALUE_FILTER_HEARTBEAT_LABELS, tr("Ungültiges Lebenszeichen des Wertänderungsfilters")),
            "default_gap_threshold": (form.get("default_gap_threshold"), GAP_THRESHOLD_LABELS, tr("Ungültige Lücken-Erkennung")),
            "default_outlier_threshold": (form.get("default_outlier_threshold"), OUTLIER_THRESHOLD_LABELS, tr("Ungültige Ausreißer-Erkennung")),
            "default_compact_target": (form.get("default_compact_target"), COMPACT_TARGET_LABELS, tr("Ungültiges Verdichtungsziel")),
        }
        for _key, (value, labels, error) in fields.items():
            if value is not None and value not in labels:
                raise HTTPException(status_code=400, detail=error)
        for key, (value, _labels, _error) in fields.items():
            if value is not None:
                deps.index.set_setting(key, str(value))
        context = deps.settings_archivierung_context(saved=True)
        return deps.templates.TemplateResponse(request, "_settings_archivierung_form.html", context)


    @router.post("/settings/rotation", response_class=HTMLResponse)
    def settings_rotation(request: Request) -> HTMLResponse:
        """Manueller Rotations-Anstoß (Konzept "Offene Punkte": Rotation läuft sonst
        nur lazy beim nächsten Schreibvorgang einer Entität — eine Entität, die
        komplett aufhört zu senden, würde ihre letzte Hot-Datei sonst nie von
        selbst archivieren)."""
        with _rotation_progress.track():
            _rotation_progress.set_phase(N_("Hot-Dateien werden archiviert"))
            with deps.coordinator.exclusive():
                rotated = rotate.rotate_all_stale(
                    deps.data_dir, deps.index, deps.tz, on_entity=_rotation_step
                )
        if rotated == 0:
            result = tr("Nichts zu tun — alle Entitäten sind bereits aktuell rotiert.")
        else:
            result = trn("{count} Monatsdatei archiviert.", "{count} Monatsdateien archiviert.", rotated)
        logger.info(
            "Manuelle Rotation abgeschlossen · event=manual_rotation_completed files=%d",
            rotated,
        )
        return deps.templates.TemplateResponse(
            request, "_settings_rotation_form.html", _settings_rotation_context(result=result)
        )


    @router.post("/settings/compact", response_class=HTMLResponse)
    @_form_in_threadpool
    def settings_compact(request: Request, form) -> HTMLResponse:
        """Speichert die globalen Verdichten-Einstellungen (Schalter +
        Mindestalter) — die eigentliche Verdichtung läuft anschließend im
        Wartungsplaner (background.py), nicht hier. Standardmäßig aus (siehe
        DEFAULT_COMPACT_AUTO_ENABLED)."""
        auto_enabled = form.get("compact_auto_enabled")
        min_age_months = form.get("compact_min_age_months")
        if auto_enabled is not None and auto_enabled not in COMPACT_AUTO_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Wert für Automatische Verdichtung"))
        if min_age_months is not None and min_age_months not in COMPACT_MIN_AGE_MONTHS_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiges Mindestalter"))
        if auto_enabled is not None:
            deps.index.set_setting("compact_auto_enabled", auto_enabled)
        if min_age_months is not None:
            deps.index.set_setting("compact_min_age_months", min_age_months)
        return deps.templates.TemplateResponse(
            request, "_housekeeping_compact_form.html", _settings_compact_context(saved=True)
        )


    @router.post("/settings/purge-auto", response_class=HTMLResponse)
    @_form_in_threadpool
    def settings_purge_auto(request: Request, form) -> HTMLResponse:
        """Speichert die globalen Einstellungen der automatischen Bereinigung
        (Schalter + Mindestalter der Löschmarkierung) — der eigentliche Purge
        läuft anschließend im Wartungsplaner (background.py), nicht hier.
        Standardmäßig aus (siehe DEFAULT_PURGE_AUTO_ENABLED)."""
        auto_enabled = form.get("purge_auto_enabled")
        min_age_days = form.get("purge_min_age_days")
        if auto_enabled is not None and auto_enabled not in PURGE_AUTO_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Wert für Automatische Bereinigung"))
        if min_age_days is not None and min_age_days not in PURGE_MIN_AGE_DAYS_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiges Mindestalter"))
        if auto_enabled is not None:
            deps.index.set_setting("purge_auto_enabled", auto_enabled)
        if min_age_days is not None:
            deps.index.set_setting("purge_min_age_days", min_age_days)
        return deps.templates.TemplateResponse(
            request, "_settings_purge_auto_form.html", _settings_purge_auto_context(saved=True)
        )


    @router.post("/settings/quality-notice-kinds", response_class=HTMLResponse)
    @_form_in_threadpool
    def settings_quality_notice_kinds(request: Request, form) -> HTMLResponse:
        """Befundarten, die die Meldung „Neue Befunde in der Datenqualität“ auslösen."""
        data_quality.set_notice_kinds(deps.index, form.getlist("kind"))
        return deps.templates.TemplateResponse(
            request, "_settings_quality_notice_form.html", data_quality.notice_kinds_context(deps.index)
        )


    @router.post("/settings/storage-index/check", response_class=HTMLResponse)
    def settings_storage_index_check(request: Request) -> HTMLResponse:
        """Erstellt eine rein lesende Vorschau möglicher Indexabweichungen."""
        # Mit Zeitbudget (503 statt Stau): ein wartendes exclusive() hält neue Entitätsoperationen an, auch die Aufnahme aus HA.
        with deps.coordinator.exclusive(timeout=UI_EXCLUSIVE_TIMEOUT_SECONDS):
            report = deps.run_storage_reconciliation(repair=False)
        return deps.templates.TemplateResponse(
            request, "_settings_storage_index_form.html", _settings_storage_index_context(report)
        )


    @router.post("/settings/storage-index/repair", response_class=HTMLResponse)
    def settings_storage_index_repair(request: Request) -> HTMLResponse:
        """Prüft erneut und ersetzt nur abgeleitete Metadaten atomar."""
        with deps.coordinator.exclusive(timeout=UI_EXCLUSIVE_TIMEOUT_SECONDS):
            report = deps.run_storage_reconciliation(repair=True)
            # Dasselbe Objekt, das die Glocke liest (storage_reconcile_last): nach der manuellen Reparatur kein Hinweis mehr.
            report["acknowledged"] = True
        return deps.templates.TemplateResponse(
            request, "_settings_storage_index_form.html", _settings_storage_index_context(report)
        )


    def _purge_progress_context() -> dict:
        return {
            **_purge_progress.snapshot(),
            "progress_id": "purge-progress",
            "poll_url": "settings/purge/progress",
        }

    def _purge_worker() -> str:
        """Der eigentliche Lauf, im Hintergrund-Thread. Rückgabewert ist der
        Ergebnistext, den die Vorlage nach dem letzten Polling anzeigt."""
        # Die Gesamtzahl kommt aus derselben Vorschau, die die Seite ohnehin
        # zeigt (deps.load_purge_preview()) — der Balken zählt also gegen
        # genau die Zahl, die der Nutzer vor dem Klick gelesen hat. Fehlt sie,
        # bleibt der Balken leer und die Zeile darüber trägt den Stand; das
        # ist ehrlicher als eine geschätzte Gesamtzahl.
        vorschau = deps.load_purge_preview() or {}
        _purge_progress.set_phase(
            N_("Bereinigung läuft…"),
            int(vorschau.get("totals", {}).get("archive_months", 0) or 0),
        )
        started_at = time.time()
        with deps.coordinator.exclusive():
            hot_purged = cleanup.purge_hot_buffer(deps.data_dir, deps.index, deps.tz)
            archive_result = cleanup.purge_archived_months(
                deps.data_dir, deps.index, deps.tz,
                on_month=lambda anzahl, kennung: _purge_progress.advance(anzahl, kennung),
            )
        total_rows = hot_purged + archive_result["rows_purged"]
        months = archive_result["months_purged"]
        if total_rows == 0:
            result = tr("Nichts zu bereinigen — aktuell keine entfernbaren Datensätze gefunden.")
        elif months == 0:
            result = (trn("{total_rows} Zeile physisch entfernt.", "{total_rows} Zeilen physisch entfernt.", total_rows, total_rows=total_rows))
        else:
            result = (
                tr("{rows} physisch entfernt, davon {months} neu berechnet.", rows=(trn("{count} Zeile", "{count} Zeilen", total_rows)), months=(trn("{count} bereits archivierter Monat", "{count} bereits archivierte Monate", months)))
            )
        logger.info(
            "Manuelle Bereinigung abgeschlossen · event=manual_cleanup_completed "
            "rows=%d months=%d",
            total_rows,
            months,
        )
        if total_rows:
            deps.index.log_entity_action(
                None, "purge", "manual", started_at, time.time(), "success", rows_affected=total_rows
            )
        deps.refresh_purge_preview_if_stale(force=True)
        return result

    @router.post("/settings/purge", response_class=HTMLResponse)
    def settings_purge(request: Request) -> HTMLResponse:
        """Manueller Anstoß, der zur Löschung markierte Datensätze überall
        physisch entfernt — sowohl im laufenden Monat (Hot Buffer, purge_hot_buffer())
        als auch in bereits archivierten Monaten (Parquet-Rewrite + Rollup-
        Neuberechnung, purge_archived_months()). Konzept "Offene Punkte".

        Läuft seit 0.85.0 im Hintergrund und antwortet sofort mit der
        Fortschrittsanzeige, statt die Antwort bis zum Ende offen zu halten.
        Gemessen an einem echten Bestand dauert der Lauf rund 20 Sekunden
        (163 Archivmonate neu berechnet) — und hält dabei die globale
        Wartungssperre, hält also auch die Aufnahme aus Home Assistant an.
        Genau deshalb muss er sichtbar sein statt stumm.

        Ein zweiter Klick startet keinen zweiten Lauf (JobProgress.claim), er
        bekommt die Anzeige des bereits laufenden zurück."""
        try:
            _purge_progress.start(_purge_worker, logger)
        except JobBusy:
            logger.info("Bereinigung bereits aktiv · event=manual_cleanup_already_running")
        return deps.templates.TemplateResponse(
            request, "_job_progress.html", _purge_progress_context()
        )

    @router.get("/settings/purge/progress", response_class=HTMLResponse)
    def settings_purge_progress(request: Request) -> HTMLResponse:
        """Poll-Ziel der Fortschrittsanzeige: liefert entweder wieder die
        Anzeige (und damit das nächste Polling) oder das fertige Formular
        ohne hx-trigger, was das Polling von selbst beendet."""
        stand = _purge_progress.snapshot()
        if not stand["started"]:
            return HTMLResponse("")
        if stand["running"]:
            return deps.templates.TemplateResponse(
                request, "_job_progress.html", _purge_progress_context()
            )
        if stand["error"]:
            ergebnis = tr("Bereinigung fehlgeschlagen: {error}", error=stand['error'])
        else:
            ergebnis = stand["result"]
        return deps.templates.TemplateResponse(
            request, "_settings_purge_form.html", _settings_purge_context(result=ergebnis)
        )


    @router.get("/settings/purge/marked", response_class=HTMLResponse)
    def settings_purge_marked(
        request: Request,
        search: str = Query(default="", max_length=200),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=10, le=200),
    ) -> HTMLResponse:
        """Erste Ebene der "Markierte Datensätze"-Detailansicht: betroffene
        Entitäten mit Anzahl markierter Vorkommen, nicht mehr die einzelnen
        Zeilen direkt — bei einer einzelnen Entität mit hunderttausenden
        Markierungen (siehe Endgültige Bereinigung, "Betroffene Entitäten")
        wäre das eine endlose flache Liste ohne Orientierung. Klick auf eine
        Entität lädt die zweite Ebene (settings_purge_marked_entity()).

        Paginiert wie dort (Seitenberechnung im Python statt SQL LIMIT/OFFSET,
        weil get_deleted_points_by_entity() unpaginiert bleiben muss — auch
        aufgerufen von background.py für eine vollständige Entitätenliste):
        die Anzahl BETROFFENER ENTITÄTEN bleibt auch bei riesigen
        Markierungszahlen je Entität überschaubar, ein zusätzlicher
        SQL-Umbau lohnt sich hier nicht."""
        rows = deps.index.get_deleted_points_by_entity(search=search)
        entities = [
            {
                "entity_id": row["entity_id"],
                "friendly_name": row["friendly_name"],
                "count": format_int(row["n"]),
                "last_marked": (
                    f"{format_timestamp(row['last_deleted_at'], deps.tz)} "
                    f"{format_time(row['last_deleted_at'], deps.tz)}"
                ),
            }
            for row in rows
        ]
        total = len(entities)
        total_pages = max(1, -(-total // page_size))
        page = max(1, min(page, total_pages))
        start = (page - 1) * page_size
        pagination = {
            "page": page, "page_size": page_size, "total": total, "total_pages": total_pages,
            "start": start + 1 if total else 0, "end": min(start + page_size, total),
        }
        return deps.templates.TemplateResponse(
            request, "_settings_marked_points.html",
            {"entities": entities[start:start + page_size], "search": search, "pagination": pagination},
        )

    @router.get("/settings/purge/marked/{entity_id}", response_class=HTMLResponse)
    def settings_purge_marked_entity(
        request: Request,
        entity_id: str,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=10, le=200),
    ) -> HTMLResponse:
        """Zweite Ebene: einzelne Markierungen EINER Entität, inklusive ihres
        Werts. Der Wert steht in deleted_points selbst nicht — ein weich
        gelöschter Zeitstempel wird aus allen normalen Ansichten
        rausgefiltert (cleanup.py-Modul-Docstring), deshalb liest
        read_values_for_timestamps() ihn eigens aus Hot Buffer/Archiv nach,
        beschränkt auf die aktuelle Seite (20-200 Zeitstempel), nicht die
        komplette Historie der Entität."""
        entity = deps.index.get_entity(entity_id)
        if entity is None:
            raise HTTPException(status_code=404, detail=tr("Unbekannte Entität"))
        result = deps.index.list_deleted_points_for_entity(entity_id, page=page, page_size=page_size)
        values = cleanup.read_values_for_timestamps(
            deps.data_dir, entity_id, [row["ts"] for row in result["rows"]], deps.tz
        )
        decimals_int = decimals_to_int(entity["decimals"])
        rows = [
            {
                **row,
                "measured_at": f"{format_timestamp(row['ts'], deps.tz)} {format_time(row['ts'], deps.tz)}",
                "marked_at": f"{format_timestamp(row['deleted_at'], deps.tz)} {format_time(row['deleted_at'], deps.tz)}",
                "value_label": format_value(values[row["ts"]], decimals_int) if row["ts"] in values else "—",
            }
            for row in result["rows"]
        ]
        return deps.templates.TemplateResponse(
            request,
            "_settings_marked_points_entity.html",
            {
                "entity_id": entity_id,
                "entity_label": entity_display_name(entity_id, entity["friendly_name"], entity["custom_name"]),
                "unit": entity["unit"],
                "rows": rows,
                "pagination": result["pagination"],
            },
        )


    @router.post("/settings/retention-enforcement", response_class=HTMLResponse)
    @_form_in_threadpool
    def settings_retention_enforcement_toggle(request: Request, form) -> HTMLResponse:
        """Schaltet die automatische, tägliche Anwendung der Aufbewahrungsfrist
        an/aus (Konzept "Offene Punkte": Aufbewahrung wurde bisher nur
        gespeichert, nie angewendet) — bewusst standardmäßig aus, weil das anders
        als der Purge im Bereinigungs-Werkzeug ganze, nie zuvor markierte
        Zeiträume endgültig löscht."""
        schedule = form.get("retention_enforcement")
        schedule_time = str(form.get("retention_enforcement_time", deps.retention_default_time))
        weekday_raw = str(form.get("retention_enforcement_weekday", deps.retention_default_weekday))
        if schedule not in BACKUP_SCHEDULE_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitplan"))
        try:
            parse_schedule_time(schedule_time)
            weekday = int(weekday_raw)
            if weekday not in range(7):
                raise ValueError
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=tr("Ungültige Uhrzeit")) from exc
        deps.index.set_setting("retention_enforcement", schedule)
        deps.index.set_setting("retention_enforcement_time", schedule_time)
        deps.index.set_setting("retention_enforcement_weekday", str(weekday))
        deps.set_next_retention_run(datetime.now(deps.tz))
        return deps.templates.TemplateResponse(
            request, "_settings_retention_form.html", _settings_retention_context()
        )


    def _retention_result_text(totals: dict, *, preview: bool = False) -> str:
        if totals["rows_deleted"] == 0:
            return (
                tr("Vorschau: Aktuell würden keine Werte gelöscht.")
                if preview else
                tr("Nichts zu tun — keine Werte jenseits der konfigurierten Aufbewahrungsfrist gefunden.")
            )
        action = tr("würden endgültig gelöscht") if preview else tr("endgültig gelöscht")
        storage_action = tr("würden frei") if preview else tr("wurden frei")
        prefix = tr("Vorschau: ") if preview else ""
        return (
            tr("{prefix}{rows} in {files} über {entities} {action}; etwa {format_size} Archivspeicher {storage_action}.", prefix=prefix, rows=(trn("{count} Zeile", "{count} Zeilen", totals['rows_deleted'])), files=(trn("{count} Monatsdatei", "{count} Monatsdateien", totals['months_deleted'])), entities=(trn("{count} Entität", "{count} Entitäten", totals['entities_affected'])), action=action, format_size=format_size(totals['bytes_freed']), storage_action=storage_action)
        )


    @router.post("/settings/retention-enforcement/preview", response_class=HTMLResponse)
    def settings_retention_enforcement_preview(request: Request) -> HTMLResponse:
        overview = deps.refresh_retention_overview_if_stale(force=True)
        totals = overview["totals"]
        return deps.templates.TemplateResponse(
            request,
            "_settings_retention_form.html",
            _settings_retention_context(result=_retention_result_text(totals, preview=True)),
        )


    @router.post("/settings/retention-enforcement/run", response_class=HTMLResponse)
    def settings_retention_enforcement_run(request: Request) -> HTMLResponse:
        """Manueller Anstoß, unabhängig vom Automatik-Schalter — läuft sofort,
        unabhängig davon ob/wann der tägliche Automatik-Lauf zuletzt lief."""
        job_id = deps.begin_retention_job("manual")
        if job_id is None:
            result = tr("Retention läuft bereits — es wurde kein zweiter Lauf gestartet.")
        else:
            outcome = deps.finish_retention_job(job_id)
            if outcome["status"] == "success":
                result = _retention_result_text(outcome["totals"])
            else:
                result = tr("Retention fehlgeschlagen: {error}", error=outcome['error'])
        return deps.templates.TemplateResponse(
            request, "_settings_retention_form.html", _settings_retention_context(result=result)
        )

    @router.get("/housekeeping/datenqualitaet", response_class=HTMLResponse)
    def data_quality_view(
        request: Request, page: int = 1, page_size: int = data_quality.DEFAULT_PAGE_SIZE,
        period: str = data_quality.DEFAULT_PERIOD,
        q: str = "", kind: str = "all", sort: str = "total", dir: str = "desc",
    ) -> HTMLResponse:
        """Datenqualität: Duplikate, Zählerrückgänge und Ausreißer aller Entitäten in einer Matrix
        (siehe data_quality.build_matrix). Eigene Seite statt Abschnitt in /housekeeping, weil sie
        mit aufklappbaren Zeilen deutlich mehr Platz braucht als die übrigen Abschnitte. Der Pfad
        liegt unter /housekeeping, damit die Hauptnavigation dort aktiv bleibt."""
        matrix = data_quality.build_matrix(
            deps.index, period=period, today=datetime.now(deps.tz).date(), tz=deps.tz
        )
        all_rows = matrix["rows"]  # vor Filter und Seiten: Grundlage des „gesehen“-Stands
        # Die Heatmap-Ansicht (data_quality.build_heatmap, _data_quality_heatmap.html) ist vorerst
        # aus der Oberfläche genommen, siehe ROADMAP.md; Dienst und Vorlage bleiben bestehen.
        if sort not in data_quality.SORT_KEYS:
            sort = "total"
        if kind not in data_quality.KIND_KEYS:
            kind = "all"
        direction = "asc" if dir == "asc" else "desc"
        matrix["rows"] = data_quality.filter_and_sort(
            matrix["rows"], q=q, kind=kind, sort=sort, direction=direction
        )
        matrix["rows"], pagination = data_quality.paginate(matrix["rows"], page, page_size)
        # Zustand der Ansicht für Links, Pager und Formulare: nur, was vom Standard abweicht
        state = {
            "period": matrix["period"], "q": q.strip(), "kind": kind,
            "sort": sort, "dir": direction, "page_size": pagination["page_size"],
        }
        defaults = {
            "period": data_quality.DEFAULT_PERIOD, "q": "", "kind": "all", "sort": "total",
            "dir": "desc", "page_size": data_quality.DEFAULT_PAGE_SIZE,
        }

        def dq_url(**changes) -> str:
            """Query-String der Ansicht mit den übergebenen Änderungen (page, sort, …)."""
            merged = {**state, **changes}
            query = urlencode({k: v for k, v in merged.items() if v not in ("", None) and v != defaults.get(k)})
            return f"?{query}" if query else ""  # ohne Pfad: die Vorlage setzt app_root davor

        # Besuch merken, bevor die Seite (samt Meldungen) gerendert wird: der Hinweis "neue Befunde
        # seit dem letzten Besuch" soll auf dieser Seite selbst nicht mehr erscheinen.
        data_quality.mark_seen(deps.index, all_rows if matrix['period'] == 'all' else None)
        return deps.templates.TemplateResponse(
            request, "data_quality.html",
            {
                "data_quality": matrix, "heatmap": None, "pagination": pagination, "view": "table",
                "dq_state": state, "dq_url": dq_url,
            },
        )

    @router.get("/entities/{entity_id}/data-quality", response_class=HTMLResponse)
    @deps.storage_locked(lambda args: args["entity_id"])
    def entity_data_quality(request: Request, entity_id: str) -> HTMLResponse:
        """Aufgeklappte Zeile der Datenqualitäts-Übersicht: die jüngsten Einzelbefunde
        dieser Entität (siehe data_quality.findings_for_entity). Wird erst beim Aufklappen geladen,
        weil sie die Rohdaten liest."""
        entity = deps.index.get_entity(entity_id)
        if entity is None:
            raise HTTPException(status_code=404, detail=tr("Entität nicht gefunden"))
        return deps.templates.TemplateResponse(
            request,
            "_data_quality_detail.html",
            {
                "groups": data_quality.findings_for_entity(deps.data_dir, deps.index, deps.tz, entity),
                # state_class total: Zählerrückgänge werden nicht geprüft (siehe „n. a.“ in der Übersicht).
                "counter_na": entity["state_class"] == "total",
            },
        )

    def _bounded_entity_lock(entity_id: str):
        """Entitätssperre mit Zeitbudget für die Sammelaktionen der Datenqualität: während eines Backups
        oder Imports hinge der Request sonst unbegrenzt; die Entität landet stattdessen unter „nicht
        verarbeitet“ und die übrigen laufen weiter."""
        return deps.coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS)

    @router.post("/housekeeping/datenqualitaet/neu-messen")
    async def data_quality_remeasure(request: Request) -> JSONResponse:
        """„Neu messen“: mit gewählten Entitäten genau diese, ohne alle mit neuen Werten seit der letzten
        Messung (siehe data_quality.request_remeasure). Die Messung selbst läuft im Wartungstakt."""
        entity_ids = [
            str(v) for k, v in (await request.form(max_fields=MAX_FORM_FIELDS)).multi_items() if k == "entity_id"
        ]
        requested = await run_in_threadpool(data_quality.request_remeasure, deps.index, entity_ids or None)
        return JSONResponse({"requested": requested})

    @router.post("/housekeeping/datenqualitaet/duplicates/preview", response_class=HTMLResponse)
    async def data_quality_duplicates_preview(request: Request) -> HTMLResponse:
        """Sammelaktion der Datenqualität, Schritt 1: zeigt je gewählter Entität, wie viele Duplikate
        entfernt würden, ohne etwas zu schreiben. Gelöscht wird erst nach der Bestätigung."""
        entity_ids = [
            str(v) for k, v in (await request.form(max_fields=MAX_FORM_FIELDS)).multi_items() if k == "entity_id"
        ]
        preview = await run_in_threadpool(
            data_quality.preview_duplicate_removal, deps.data_dir, deps.index, deps.tz, entity_ids,
            _bounded_entity_lock,
        )
        return deps.templates.TemplateResponse(
            request, "_data_quality_bulk.html", {"step": "preview", "bulk": preview}
        )

    @router.post("/housekeeping/datenqualitaet/duplicates/delete", response_class=HTMLResponse)
    async def data_quality_duplicates_delete(request: Request) -> HTMLResponse:
        """Schritt 2: entfernt die Duplikate der bestätigten Entitäten (Soft-Delete, rückgängig machbar)."""
        entity_ids = [
            str(v) for k, v in (await request.form(max_fields=MAX_FORM_FIELDS)).multi_items() if k == "entity_id"
        ]
        done = await run_in_threadpool(
            data_quality.remove_duplicates, deps.data_dir, deps.index, deps.tz, entity_ids,
            _bounded_entity_lock,
        )
        if done["total"]:
            deps.invalidate_purge_preview()
        return deps.templates.TemplateResponse(
            request, "_data_quality_bulk.html", {"step": "done", "bulk": done}
        )

    @router.post("/housekeeping/datenqualitaet/duplicates/undo", response_class=HTMLResponse)
    async def data_quality_duplicates_undo(request: Request) -> HTMLResponse:
        """Nimmt den Sammellauf von eben wieder zurück (je Entität die zuletzt gelöschte Charge)."""
        form = await request.form(max_fields=MAX_FORM_FIELDS)
        entity_ids = [str(v) for k, v in form.multi_items() if k == "entity_id"]
        try:
            batch_ats = [float(v) for k, v in form.multi_items() if k == "batch_at"]
        except ValueError:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zahlenwert in der Anfrage.")) from None
        if len(batch_ats) != len(entity_ids):
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zahlenwert in der Anfrage."))
        restored = await run_in_threadpool(
            data_quality.undo_duplicate_removal, deps.index, list(zip(entity_ids, batch_ats)),
            _bounded_entity_lock,
        )
        if restored:
            deps.invalidate_purge_preview()
        return deps.templates.TemplateResponse(
            request, "_data_quality_bulk.html", {"step": "undone", "bulk": {"total_label": format_int(restored)}}
        )

    @router.post("/entities/{entity_id}/counter-decreases", response_class=HTMLResponse)
    async def entity_counter_decreases(request: Request, entity_id: str) -> HTMLResponse:
        """Stellt einen Zähler auf „Melden“, „Nur Fehlwerte melden“ oder „Erlauben“ (planmäßig zurücksetzender Zähler).
        Kommt von der Konfigurationsseite (liefert nur das Feld zurück) oder aus Housekeeping
        (Feld ``from=housekeeping``, liefert den Abschnitt Zählerrückgänge zurück)."""
        form = await request.form()
        auto_mark = form.get("auto_mark")
        mode = str(form.get("counter_decreases", "" if auto_mark else "x"))
        if (mode and mode not in ("report", "resets", "allow")) or auto_mark not in (None, "on", "off"):
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe"))
        current = _counter_mode(entity_id)
        if current is None:
            raise HTTPException(status_code=404, detail=tr("Kein Zähler"))
        if mode:
            await run_in_threadpool(counter_bulk.set_mode, deps.data_dir, deps.index, deps.tz, entity_id, mode)
            current = mode
        if auto_mark:
            if current == "allow":  # die Regel gibt es nur, solange Fehlwerte gemeldet werden
                raise HTTPException(status_code=409, detail=tr("Nur bei „Melden“ möglich"))
            deps.index.set_counter_auto_mark(entity_id, auto_mark == "on", time.time())
        mode = current
        if form.get("from") == "housekeeping":
            return deps.templates.TemplateResponse(request, "_counter_decreases.html", _counter_decreases_context())
        return deps.templates.TemplateResponse(
            request, "_counter_decrease_field.html", {"entity_id": entity_id, "counter_mode": mode}
        )

    @router.post("/entities/{entity_id}/counter-decreases/mark-spike", response_class=HTMLResponse)
    async def entity_counter_mark_spike(request: Request, entity_id: str) -> HTMLResponse:
        """„Werte davor markieren“ an einem Rückgang mit der Einordnung „Spitze davor“: markiert die zu hohen Werte
        vor ``ts``. Aus Housekeeping (``from=housekeeping``) kommt der Abschnitt Zählerrückgänge zurück, aus der
        Bereinigungsansicht die Wertetabelle mit denselben Filtern."""
        form = await request.form()
        try:
            ts = float(form.get("ts", ""))
        except ValueError:
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe")) from None
        if _counter_mode(entity_id) is None:
            raise HTTPException(status_code=404, detail=tr("Kein Zähler"))

        def run() -> int:
            with _bounded_entity_lock(entity_id):
                return counter_bulk.mark_spike(deps.data_dir, deps.index, deps.tz, entity_id, ts)

        marked = await run_in_threadpool(run)
        if marked:
            deps.invalidate_purge_preview()
        if form.get("from") == "housekeeping":
            return deps.templates.TemplateResponse(request, "_counter_decreases.html", _counter_decreases_context())
        return await run_in_threadpool(
            deps.rows_fragment, request, entity_id, *deps.rows_form_common(form), deleted_count=marked or None
        )

    @router.post("/dashboard/cleanup-size/{pin_id}", response_class=HTMLResponse)
    def dashboard_cleanup_size(pin_id: int, dashboard_id: int = 1, size: str = "large") -> HTMLResponse:
        """Größe der Kachel „Bereinigung“: ``large`` (2×2, drei Zeilen) oder ``small`` (1×1, nur die Summe).
        Die Antwort lässt htmx die Seite neu laden (HX-Refresh), das Raster baut main.py auf."""
        if size not in ("large", "small"):
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe"))
        dashboard = deps.index.get_dashboard(dashboard_id)
        if dashboard is not None and dashboard["locked"]:
            raise HTTPException(status_code=423, detail=tr("Dashboard ist fixiert — Layout-Änderungen sind gesperrt"))
        span = 2 if size == "large" else 1
        if not deps.index.set_dashboard_cleanup_size(dashboard_id, pin_id, span, span):
            raise HTTPException(status_code=404, detail=tr("Dashboard-Kachel nicht gefunden"))
        return HTMLResponse("", headers={"HX-Refresh": "true"})

    @router.post("/housekeeping/counter-decreases/mark-returning", response_class=HTMLResponse)
    async def housekeeping_counter_mark_returning(request: Request) -> HTMLResponse:
        """Markiert alle zurückkehrenden Zählerrückgänge zur Löschung (counter_bulk.py)."""

        def run() -> dict:
            outcome = counter_bulk.mark_returning(deps.data_dir, deps.index, deps.tz, entity_lock=deps.coordinator.entity)
            entity_ids = list(outcome["entities"])
            if not entity_ids:
                return {"message": tr("Nichts zu markieren: es kehrt kein Rückgang mehr zurück.")}
            one = len(entity_ids) == 1
            items = []
            for entity_id in entity_ids:
                entity = deps.index.get_entity(entity_id)
                items.append({
                    "name": (entity is not None and (entity["custom_name"] or entity["friendly_name"])) or entity_id,
                    "count_label": _values_label(outcome["entities"][entity_id]),
                    "link": f"entities/{entity_id}/cleanup?tab=marked",
                })
            return {
                "message": (
                    tr("{values} markiert.", values=_values_label(outcome["values"]))
                    if one else
                    tr("{values} bei {entities} Entitäten markiert.", values=_values_label(outcome["values"]), entities=len(entity_ids))
                ),
                "entries": items,
                "note": tr("Sie zählen in Charts, Tabellen und Statistik nicht mehr mit und werden erst bei der endgültigen Bereinigung gelöscht."),
                "undo_vals": json.dumps({"batch_at": repr(outcome["batch_at"]), "entity_ids": ",".join(entity_ids)}),
            }

        result = await run_in_threadpool(run)
        deps.invalidate_purge_preview()
        return deps.templates.TemplateResponse(request, "_counter_decreases.html", _counter_decreases_context(result))

    @router.post("/housekeeping/counter-decreases/undo", response_class=HTMLResponse)
    async def housekeeping_counter_undo(request: Request) -> HTMLResponse:
        """Nimmt eine Sammelmarkierung von oben wieder zurück (gleiche Charge, gleiche Entitäten)."""
        form = await request.form()
        try:
            batch_at = float(form.get("batch_at", ""))
        except ValueError:
            raise HTTPException(status_code=400, detail=tr("Ungültige Eingabe")) from None
        entity_ids = [e for e in str(form.get("entity_ids", "")).split(",") if e]
        restored = await run_in_threadpool(
            counter_bulk.undo_batch, deps.data_dir, deps.index, deps.tz, batch_at, entity_ids, deps.coordinator.entity
        )
        deps.invalidate_purge_preview()
        result = {"message": tr("{values} wieder aktiv.", values=_values_label(restored))}
        return deps.templates.TemplateResponse(request, "_counter_decreases.html", _counter_decreases_context(result))

    @router.post("/housekeeping/demo-data/append-now", response_class=HTMLResponse)
    def housekeeping_demo_data_append_now(request: Request) -> HTMLResponse:
        """"Jetzt ergänzen" (DEMO_MODUS_PLAN.md Abschnitt 6) — nur im
        Demo-Modus erreichbar, der Button rendert sonst gar nicht erst
        (_housekeeping_demo_data_body.html). Läuft wie die Bereinigung im
        Hintergrund; ein zweiter Klick bekommt die Anzeige des schon
        laufenden Auftrags zurück (JobProgress.claim)."""
        if not deps.demo_mode_active:
            raise HTTPException(status_code=409, detail=tr("Nur im Demo-Modus verfügbar"))
        try:
            demo_mode.demo_progress.start(demo_mode.build_demo_worker(deps.data_dir, deps.index, deps.tz, deps.coordinator, "append"), logger)
        except JobBusy:
            logger.info("Demo-Daten-Generierung bereits aktiv · event=demo_generate_already_running")
        return deps.templates.TemplateResponse(request, "_job_progress.html", demo_progress_context())

    @router.post("/housekeeping/demo-data/regenerate", response_class=HTMLResponse)
    def housekeeping_demo_data_regenerate(request: Request) -> HTMLResponse:
        """"Neu erzeugen" — leert vorhandene Demo-Werte und würfelt die
        komplette Historie neu (Rückfrage per hx-confirm im Template, wie
        beim manuellen Löschen im Bereinigen-Tab)."""
        if not deps.demo_mode_active:
            raise HTTPException(status_code=409, detail=tr("Nur im Demo-Modus verfügbar"))
        try:
            demo_mode.demo_progress.start(demo_mode.build_demo_worker(deps.data_dir, deps.index, deps.tz, deps.coordinator, "regenerate"), logger)
        except JobBusy:
            logger.info("Demo-Daten-Generierung bereits aktiv · event=demo_generate_already_running")
        return deps.templates.TemplateResponse(request, "_job_progress.html", demo_progress_context())

    @router.get("/housekeeping/demo-data/progress", response_class=HTMLResponse)
    def housekeeping_demo_data_progress(request: Request) -> HTMLResponse:
        """Poll-Ziel, wie settings_purge_progress(): liefert entweder wieder
        die Anzeige (nächstes Polling) oder den fertigen Abschnitt zurück,
        was das Polling von selbst beendet."""
        stand = demo_mode.demo_progress.snapshot()
        if not stand["started"]:
            return HTMLResponse("")
        if stand["running"]:
            return deps.templates.TemplateResponse(request, "_job_progress.html", demo_progress_context())
        return deps.templates.TemplateResponse(
            request, "_housekeeping_demo_data_body.html",
            demo_data_context(deps.index, deps.base_dir, deps.demo_mode_active),
        )

    @router.post("/housekeeping/demo-data/interval", response_class=HTMLResponse)
    async def housekeeping_demo_data_interval(request: Request) -> HTMLResponse:
        """Speichert den Zeitplan für die automatische Ergänzung (Scheduler-
        Hook siehe background.py). Nur im Demo-Modus sinnvoll — der Dropdown
        rendert sonst nicht."""
        if not deps.demo_mode_active:
            raise HTTPException(status_code=409, detail=tr("Nur im Demo-Modus verfügbar"))
        form = await request.form()
        interval = form.get("demo_append_interval")
        if interval not in DEMO_APPEND_INTERVAL_LABELS:
            raise HTTPException(status_code=400, detail=tr("Ungültiges Intervall"))
        deps.index.set_setting("demo_append_interval", str(interval))
        return deps.templates.TemplateResponse(
            request, "_housekeeping_demo_data_body.html",
            demo_data_context(deps.index, deps.base_dir, deps.demo_mode_active),
        )

    @router.post("/housekeeping/demo-data/remove", response_class=HTMLResponse)
    def housekeeping_demo_data_remove(request: Request) -> HTMLResponse:
        """Entfernt <BASE_DIR>/demo vollständig (DEMO_MODUS_PLAN.md
        Abschnitt 8) — nur außerhalb des Demo-Modus erreichbar: Index()
        dürfte sonst nie gegen ein Verzeichnis geöffnet werden, das die
        laufende Instanz selbst gerade verwendet (siehe demo_mode.py-
        Moduldoc). Der Button rendert im Demo-Modus gar nicht erst, diese
        Prüfung ist reine Verteidigung gegen einen veralteten Tab.

        hx-swap="delete" auf dem Button entfernt #demo-daten unabhängig vom
        Response-Body — die Antwort trägt trotzdem etwas: ein Out-of-Band-
        Swap für den Nav-Eintrag (liegt außerhalb von #demo-daten) und ein
        <script>, das refreshNoticePanel() (_topnav.html) aufruft, damit die
        Glocke sofort verschwindet statt erst beim nächsten Seitenaufruf."""
        if deps.demo_mode_active:
            raise HTTPException(status_code=409, detail=tr("Nicht möglich, während die Instanz im Demo-Modus läuft"))
        demo_mode.remove_demo_dir(deps.base_dir)
        return HTMLResponse(
            '<div id="demo-nav-entry" hx-swap-oob="delete"></div>'
            "<script>refreshNoticePanel();</script>"
        )

    # -- Zurücksetzen (Einstellungen) --------------------------------------

    def _reset_context(error: str | None = None, result: str | None = None) -> dict:
        info = reset_storage.preview(deps.index)
        return {
            "reset_info": info,
            "reset_size": format_size(info["size_bytes"]),
            "reset_word": tr("LÖSCHEN"),
            "reset_demo": deps.demo_mode_active,
            "reset_error": error,
            "reset_result": result,
        }

    def _reset_progress_context() -> dict:
        return {
            **_reset_progress.snapshot(),
            "progress_id": "reset-progress",
            "poll_url": "settings/reset/progress",
        }

    def _reset_worker(scope: str, with_backup: bool) -> str:
        started_at = time.time()
        if with_backup:
            _reset_progress.set_phase(N_("Backup wird erstellt…"))
            # Läuft schon ein Backup, erst dessen Ende abwarten und dann ein
            # eigenes starten — ein fremder Lauf wäre kein Backup VOR dem Reset.
            while True:
                with deps.backup_progress.lock:
                    busy = deps.backup_progress.running
                if not busy:
                    break
                time.sleep(0.5)
            if not deps.run_backup(trigger="manual"):
                raise RuntimeError(tr("Backup konnte nicht gestartet werden"))
            with deps.backup_progress.lock:
                backup_job_id = deps.backup_progress.last_job_id
            time.sleep(0.2)
            while True:
                with deps.backup_progress.lock:
                    busy = deps.backup_progress.running
                    error = deps.backup_progress.error
                if not busy:
                    break
                time.sleep(0.5)
            # Kein Backup, kein Löschen: genau dafür war die Option da. Positiv geprüft (Job
            # „success“ + Datei da), nicht nur am Fehlerfeld: scheitert schon das Eintragen des
            # Fehlschlags, bleibt das Feld sonst leer und der Reset löschte ohne Backup.
            reason = error or backup_failure_reason(deps.index, deps.backups_dir, backup_job_id)
            if reason:
                raise RuntimeError(tr("Backup fehlgeschlagen, es wurde nichts gelöscht: {error}", error=reason))
        _reset_progress.set_phase(N_("Daten werden gelöscht…"))
        with deps.coordinator.exclusive():
            before = reset_storage.reset(deps.data_dir, deps.index, scope)
        deps.invalidate_purge_preview()
        logger.info(
            "Zurücksetzen abgeschlossen · event=reset_completed scope=%s "
            "entities=%d rows=%d duration_s=%.1f",
            scope, before["entities"], before["rows"], time.time() - started_at,
        )
        if scope == reset_storage.SCOPE_FULL:
            return tr("Zeitarchiv wurde komplett zurückgesetzt.")
        return tr("Alle Messwerte wurden gelöscht.")

    @router.get("/settings/reset", response_class=HTMLResponse)
    def settings_reset_form(request: Request) -> HTMLResponse:
        stand = _reset_progress.snapshot()
        if stand["running"]:
            return deps.templates.TemplateResponse(request, "_job_progress.html", _reset_progress_context())
        return deps.templates.TemplateResponse(request, "_settings_reset_form.html", _reset_context())

    @router.post("/settings/reset", response_class=HTMLResponse)
    async def settings_reset(request: Request) -> HTMLResponse:
        """Startet das Zurücksetzen im Hintergrund. Das Bestätigungswort wird
        hier noch einmal geprüft — der deaktivierte Knopf im Formular ist nur
        Bedienkomfort, kein Schutz. Zwei Umfänge: nur Messwerte oder alles."""
        if deps.demo_mode_active:
            raise HTTPException(status_code=409, detail=tr("Nicht möglich, während die Instanz im Demo-Modus läuft"))
        form = await request.form()
        scope = str(form.get("scope", ""))
        with_backup = form.get("backup") == "1"
        if scope not in reset_storage.SCOPES:
            return deps.templates.TemplateResponse(
                request, "_settings_reset_form.html",
                _reset_context(error=tr("Bitte einen Umfang wählen.")), status_code=422,
            )
        if str(form.get("confirm", "")).strip() != tr("LÖSCHEN"):
            return deps.templates.TemplateResponse(
                request, "_settings_reset_form.html",
                _reset_context(error=tr("Bestätigungswort stimmt nicht.")), status_code=422,
            )
        try:
            _reset_progress.start(lambda: _reset_worker(scope, with_backup), logger)
        except JobBusy:
            logger.info("Zurücksetzen bereits aktiv · event=reset_already_running")
        return deps.templates.TemplateResponse(request, "_job_progress.html", _reset_progress_context())

    @router.get("/settings/reset/progress", response_class=HTMLResponse)
    def settings_reset_progress(request: Request) -> HTMLResponse:
        stand = _reset_progress.snapshot()
        if not stand["started"]:
            return HTMLResponse("")
        if stand["running"]:
            return deps.templates.TemplateResponse(request, "_job_progress.html", _reset_progress_context())
        if stand["error"]:
            return deps.templates.TemplateResponse(
                request, "_settings_reset_form.html", _reset_context(error=stand["error"])
            )
        return deps.templates.TemplateResponse(
            request, "_settings_reset_form.html", _reset_context(result=stand["result"])
        )

    return router
