"""Zentrale Sammlung aktiver System-Hinweise für das Meldungs-Center in der
Topnav (Glocken-Icon, siehe _topnav.html) — läuft bei JEDEM Seitenaufruf mit
(context_processors in main.py), deshalb bewusst nur günstige Abfragen
(PRAGMA-Werte, LIMIT-1-Queries), keine vollständigen Tabellen-Scans. Kein
eigener Persistenz-/Dismiss-Mechanismus für die Meldungen SELBST: jede wird
direkt aus dem aktuellen Zustand abgeleitet und verschwindet automatisch,
sobald die zugrunde liegende Ursache behoben ist (Index optimiert, nächstes
Backup erfolgreich, …).

IDs folgen dem Schema "namespace.kind" (z. B. "system.index_optimization"),
optional "#instance" für Meldungsarten, die mehrfach gleichzeitig auftreten
können (z. B. künftig "entity.duplicate_values#sensor.wohnzimmer_temperatur")
— siehe Konzept-Diskussion zur Skalierbarkeit. "#" bewusst statt "." als
Trenner vor der Instanz, weil Entity-IDs selbst schon Punkte enthalten und
das Parsen sonst zweideutig würde.

Stummschaltung (siehe mute_notice()) ist nur für "info"/"warn" erlaubt, nie
für "error" — ein echter Fehler soll sich nie dauerhaft verstecken lassen."""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import counter_auto, data_quality, duplicates_auto, outlier_recommendation
from . import purge_auto
from . import ha_integration
from . import tips as tips_mod
from . import version_check
from .i18n import N_, tr
from .energiedashboard_routes import CONFIG_SCHEMA_VERSION, SETTING_CONFIG, SETTING_HOURLY_BACKFILL_PENDING
from .formatting import (
    decimals_to_int,
    format_int,
    format_size,
    format_day_month_timestamp,
    format_value,
)
from .index_optimization import get_index_optimization_state
from .report_routes import SOURCE_LABELS
from .storage import cleanup
from .route_support import dir_size_and_newest_mtime
from .storage import import_reports
from .storage.index import (
    MAX_STATES_PER_ENTITY,
    STATE_REJECTION_LIMIT,
    STATE_REJECTION_TYPE_MISMATCH,
    UNIT_REJECTION_CONVERTED,
    UNIT_REJECTION_MISMATCH,
    entity_last_seen,
    outlier_detection_applies,
)
from .version import APP_VERSION

MUTABLE_SEVERITIES = {"info", "warn"}
NOTICE_MUTES_SETTING = "notice_mutes"
TIPS_ENABLED_SETTING = "tips_enabled"
# Takt ist 30s (_maintenance_scheduler_loop) — 5 Minuten sind ~10 verpasste
# Durchläufe, großzügig genug für einzelne Ausreißer, eng genug um einen
# wirklich hängengebliebenen Thread zeitnah zu melden.
SCHEDULER_STALLED_SECONDS = 5 * 60
# Anders als der Wartungsplaner hat der Speicherindex-Hintergrundabgleich
# keinen festen Takt (Laufzeit pro Entität hängt von deren Datenmenge ab) —
# ein einzelner audit_storage_metadata()-Aufruf braucht aber normalerweise
# Millisekunden bis niedrige Sekunden, nicht Minuten. Derselbe Schwellwert
# wie beim Scheduler ist trotzdem großzügig genug, um legitim langsame
# Entitäten nicht fälschlich zu melden, und eng genug, um denselben
# deadlock-artigen Zustand zeitnah zu erkennen, der 0.76.0 bereits den
# Wartungsplaner unsichtbar hängen ließ.
RECONCILE_STALLED_SECONDS = 5 * 60
# Anders als Wartungsplaner/Hintergrundabgleich läuft der Backup-Worker immer
# in einem eigenen, vom Wartungsplaner losgelösten Thread (siehe main.py,
# _run_backup_background()) — dessen eigener Heartbeat _last_scheduler_tick
# bliebe von einem Hang dort also unberührt und würde ihn nie melden. Gleicher
# Schwellwert wie oben, aus denselben Gründen.
BACKUP_WORKER_STALLED_SECONDS = 5 * 60
# Eskalierende Schwellwerte statt eines einzelnen — je länger eine Entität
# schon schweigt, desto ernster die Severity. Bänder sind exklusiv (siehe
# _bucket_inactive_entities): dieselbe Entität zählt nie in mehr als einer
# gleichzeitig, sonst würde eine 10 Tage inaktive Entität info UND warn UND
# error gleichzeitig auslösen — redundant statt aussagekräftig.
INACTIVE_ENTITY_INFO_DAYS = 1
INACTIVE_ENTITY_WARN_DAYS = 3
INACTIVE_ENTITY_ERROR_DAYS = 7
# Prozentbasiert statt fester Byte-Schwelle — bleibt so von der SD-Karte bis
# zur NVMe-SSD sinnvoll (ein fester GB-Wert wäre auf kleinen Installationen
# zu spät, auf großen zu früh dran).
HOST_DISK_WARN_RATIO = 0.10
HOST_DISK_ERROR_RATIO = 0.05
# Entpackte Import-Quelldaten bleiben nach einem Import ABSICHTLICH liegen
# (import_routes.py import_delete(): "damit Zuordnung/Dry Run beliebig oft
# wiederholbar sind, ohne jedes Mal neu hochladen zu müssen") — es gibt dafür
# auch längst einen Knopf. Was fehlte, war der Hinweis: gemessen an der
# Testinstanz lagen dort 3,0 GB in 47.494 Dateien, seit zwölf Tagen unberührt,
# und damit 63,7 % der gesamten Belegung. Wer auf die Statistik-Seite sieht,
# sieht in erster Linie das.
#
# Zwei Bedingungen, damit die Meldung nicht im Weg steht:
# - Ein Mindestalter, damit sie nicht mitten in eine laufende Import-Sitzung
#   platzt. 24 Stunden statt eines "läuft gerade"-Flags: zwischen Hochladen,
#   Zuordnen und Probelauf können Stunden liegen, und die Meldung soll erst
#   kommen, wenn die Sitzung erkennbar vorbei ist.
# - Eine Mindestgröße, damit ein kleiner CSV-Rest nicht dauerhaft meldet.
#   100 MB sind gegriffen, nicht gemessen: klein genug, dass jeder Bestand,
#   der in der Aufschlüsselung überhaupt auffällt, gemeldet wird, groß genug,
#   dass die Meldung nicht mehr Aufmerksamkeit kostet als der Platz wert ist.
IMPORT_LEFTOVER_MIN_AGE_SECONDS = 24 * 3600
IMPORT_LEFTOVER_MIN_BYTES = 100 * 1024 * 1024
# Anders als die übrigen Kennzahlen dieser Datei kommt diese NICHT aus main.py
# hereingereicht, obwohl das dort das Muster ist (purge_totals, host_disk_usage
# …). Jene werden auch von Templates und vom Housekeeping-Bereich gebraucht und
# gehören deshalb dorthin; diese hier braucht genau eine Meldung. Sie hier zu
# halten spart vier Aufrufstellen samt Durchreiche-Parameter — und main.py
# steht unter einer Zeilengrenze (tests/test_route_modules.py), die dieser
# Zuwachs gerissen hätte.
#
# Dahinter steckt ein vollständiger Verzeichnis-Walk — gemessen 278 ms für
# 47.494 Dateien (3,0 GB) auf der Testinstanz. Der gehört weder in den
# Request-Pfad noch in jeden 30-Sekunden-Takt des Wartungsplaners, deshalb eine
# eigene Altersschwelle wie bei refresh_purge_preview_if_stale() in
# background.py.
_IMPORT_LEFTOVERS_MAX_AGE_SECONDS = 3600
_import_leftovers: dict | None = None
_import_leftovers_checked_at = 0.0


def _partial_import_detail(report: dict, source_label: str) -> str:
    """Meldungstext zu einem teilweise abgeschlossenen Import — mit den Zahlen
    aus dem Report, damit erkennbar ist, was fehlt, statt blind zu wiederholen.
    "Label: Zahl" statt Fließtext, damit es keine Singular-/Plural-Fälle gibt."""
    summary = report.get("summary") or {}
    parts = []
    errors = int(summary.get("errors", 0))
    invalid = int(summary.get("rows_invalid", 0))
    if errors:
        parts.append(tr("Fehler: {count}", count=errors))
    if invalid:
        parts.append(tr("Nicht importierbare Zeilen: {count}", count=invalid))
    text = tr("Der letzte {source_label}-Import wurde nur teilweise abgeschlossen.", source_label=source_label)
    if parts:
        text += " " + " · ".join(parts) + ". " + tr("Details unter Import → Reports.")
    return text


def refresh_import_leftovers_if_stale(*dirs: Path) -> None:
    """Vom Wartungsplaner aufgerufen. Größe und jüngste Änderungszeit der
    entpackten Import-Quelldaten, beides aus einem Walk."""
    global _import_leftovers, _import_leftovers_checked_at
    if (
        _import_leftovers is not None
        and time.time() - _import_leftovers_checked_at < _IMPORT_LEFTOVERS_MAX_AGE_SECONDS
    ):
        return
    total_bytes, newest_mtime = dir_size_and_newest_mtime(dirs)
    _import_leftovers = {"bytes": total_bytes, "newest_mtime": newest_mtime}
    _import_leftovers_checked_at = time.time()


def forget_import_leftovers() -> None:
    """Nach „Daten löschen“ im Import: Die Meldung steht sonst bis zur nächsten
    stündlichen Messung weiter da, obwohl die Quelldaten schon weg sind."""
    global _import_leftovers
    _import_leftovers = None


# Täglich statt mehrtägig (Konzept-Entscheidung): nur so garantiert "morgen"
# auch wirklich einen ANDEREN Tipp, wenn der heutige ausgeblendet wurde —
# siehe hide_tip_today(). Bei einem mehrtägigen Fenster wäre der übernächste
# Tag noch derselbe (ausgeblendete) Tipp gewesen.
TIP_ROTATION_DAYS = 1
# Feste Presets statt eines Datums-Pickers im ohnehin schon engen
# Meldungs-Dropdown. "forever" (None) bleibt trotzdem sicher: der Fingerprint
# in _is_muted() lässt die Meldung wieder auftauchen, sobald sich ihr Inhalt
# merklich ändert — eine dauerhaft stummgeschaltete Empfehlung kann sich so
# nicht hinter einem längst überholten Zustand verstecken.
SNOOZE_PRESETS = {
    "1h": 60 * 60,
    "1d": 24 * 60 * 60,
    "7d": 7 * 24 * 60 * 60,
    "30d": 30 * 24 * 60 * 60,
    "forever": None,
}
SNOOZE_LABELS = {
    "1h": N_("1 Stunde"), "1d": N_("1 Tag"), "7d": N_("7 Tage"), "30d": N_("30 Tage"), "forever": N_("Dauerhaft"),
}


# Wie lange ein verworfener Zustandswert als Hinweis stehen bleibt — eine Woche
# nach dem letzten Vorkommen gilt die Entität als wieder passend.
STATE_REJECTION_NOTICE_SECONDS = 7 * 86400
# Mehr Entity-IDs würden die Meldung (und die Repair-Karte in HA) unlesbar machen.
_STATE_REJECTION_MAX_LISTED = 5


def state_rejection_notices(index, now: float | None = None) -> list[dict]:
    """Zustands-Entitäten mit verworfenen Werten (ROADMAP 1.29): Typ passt
    nicht mehr (der erste Wert legt ihn fest) oder die Obergrenze an
    verschiedenen Zuständen ist erreicht. Je Grund eine Meldung, die
    Integration macht daraus eine Repair-Karte (repairs.py dort)."""
    since = (now or time.time()) - STATE_REJECTION_NOTICE_SECONDS
    by_reason: dict[str, list[str]] = {}
    for entry in index.state_rejections(since):
        by_reason.setdefault(entry["reason"], []).append(entry["entity_id"])
    def listed(reason: str) -> tuple[list[str], str]:
        entity_ids = sorted(by_reason.get(reason, []))
        text = ", ".join(entity_ids[:_STATE_REJECTION_MAX_LISTED])
        if len(entity_ids) > _STATE_REJECTION_MAX_LISTED:
            text += f" (+{len(entity_ids) - _STATE_REJECTION_MAX_LISTED})"
        return entity_ids, text

    notices = []
    mismatch_ids, mismatch_text = listed(STATE_REJECTION_TYPE_MISMATCH)
    if mismatch_ids:
        notices.append({
            "id": "entities.state_type_mismatch",
            "severity": "warn",
            "title": tr("Werte verworfen: Typ passt nicht"),
            "detail": tr(
                "Diese Entitäten liefern Text statt Zahlen oder umgekehrt. Der erste Wert legt den Typ fest, abweichende Werte werden nicht gespeichert: {entities}.",
                entities=mismatch_text,
            ),
            "meta": tr("Entitäten"),
            "link": f"/entities/{mismatch_ids[0]}" if len(mismatch_ids) == 1 else "/entities",
        })
    limit_ids, limit_text = listed(STATE_REJECTION_LIMIT)
    if limit_ids:
        notices.append({
            "id": "entities.state_limit_reached",
            "severity": "warn",
            "title": tr("Zustände verworfen: Obergrenze erreicht"),
            "detail": tr(
                "Diese Entitäten haben schon {limit} verschiedene Zustände, neue werden nicht mehr gespeichert: {entities}. Meist steckt Freitext dahinter (Adresse, Versionsnummer), der sich nicht als Zustand eignet.",
                limit=MAX_STATES_PER_ENTITY, entities=limit_text,
            ),
            "meta": tr("Entitäten"),
            "link": f"/entities/{limit_ids[0]}" if len(limit_ids) == 1 else "/entities",
        })
    converted_ids, converted_text = listed(UNIT_REJECTION_CONVERTED)
    if converted_ids:
        notices.append({
            "id": "entities.unit_converted",
            "severity": "info",
            "title": tr("Einheit abweichend, Werte umgerechnet"),
            "detail": tr(
                "Diese Entitäten melden eine andere Einheit als gespeichert (z. B. Wh statt kWh). Die neuen Werte werden auf die gespeicherte Einheit umgerechnet: {entities}.",
                entities=converted_text,
            ),
            "meta": tr("Entitäten"),
            "link": f"/entities/{converted_ids[0]}" if len(converted_ids) == 1 else "/entities",
        })
    mismatch_unit_ids, mismatch_unit_text = listed(UNIT_REJECTION_MISMATCH)
    if mismatch_unit_ids:
        notices.append({
            "id": "entities.unit_mismatch",
            "severity": "warn",
            "title": tr("Einheit gewechselt, nicht umrechenbar"),
            "detail": tr(
                "Diese Entitäten melden eine andere Einheit, die sich nicht umrechnen lässt (z. B. °C statt °F). Die Werte werden unverändert gespeichert, die Reihe enthält danach beide Einheiten: {entities}.",
                entities=mismatch_unit_text,
            ),
            "meta": tr("Entitäten"),
            "link": f"/entities/{mismatch_unit_ids[0]}" if len(mismatch_unit_ids) == 1 else "/entities",
        })
    return notices


def build_notices(
    index,
    index_path: Path,
    tz: ZoneInfo,
    purge_totals: dict,
    storage_reconcile: dict | None,
    stale_entity_count: int,
    scheduler_last_tick: float,
    reconcile_last_tick: float,
    reconcile_in_progress: bool,
    host_disk_usage: dict | None = None,
    backup_worker_last_tick: float | None = None,
    backup_worker_in_progress: bool = False,
    demo_dir_info: dict | None = None,
    coordinator_busy_events: int = 0,
    duplicate_ratio_events: int = 0,
    purge_rows: list[dict] | None = None,
) -> list[dict]:
    """Ungefilterte, aktuell aktive Meldungen — auch stummgeschaltete sind
    hier noch enthalten (main.py braucht das z. B. beim Stummschalten selbst,
    um Titel/Text/Severity serverseitig nachzuschlagen statt dem Client zu
    vertrauen). Für die Anzeige in der Topnav siehe collect_notices().

    purge_totals/storage_reconcile/stale_entity_count/scheduler_last_tick/
    reconcile_last_tick/reconcile_in_progress/host_disk_usage/
    backup_worker_last_tick/backup_worker_in_progress kommen von main.py
    (jeweils aus bereits vorhandenen, günstigen Quellen: _load_purge_preview(),
    dem In-Prozess-Zustand _storage_reconcile_last, _count_stale_entities(),
    _last_scheduler_tick, _last_reconcile_tick, _reconcile_in_progress(),
    _host_disk_usage_cached, _last_backup_worker_tick, _backup_progress.running)
    statt hier selbst gelesen zu werden — vermeidet zweite, abweichende
    Kopien dieser main.py-spezifischen Zugriffe in diesem Modul.
    host_disk_usage ist {"free": int, "total": int} in Bytes oder None (z. B.
    wenn der Scheduler noch nicht gelaufen ist oder shutil.disk_usage
    fehlschlug). backup_worker_last_tick ist None, solange noch nie ein
    Backup gestartet wurde (dann kann auch backup_worker_in_progress nicht
    True sein). coordinator_busy_events kommt analog aus
    storage_coordinator.recent_busy_events() (main.py) — dieselbe
    Fire-and-forget-Zählung wie index.recent_lock_busy_events(), nur für
    CoordinatorBusy (Datei-Locks) statt IndexBusy (Index-Lock).
    duplicate_ratio_events kommt aus
    ingestion_service.recent_duplicate_ratio_events() (main.py), dieselbe
    Zählung für gehäufte "Hohe Duplikatquote im Ingest"-Vorkommen."""
    notices: list[dict] = []

    latest_version = version_check.latest_known_version(index)
    if latest_version and version_check.update_available(index, APP_VERSION):
        notices.append({
            "id": "system.update_available",
            "severity": "info",
            "title": tr("Update verfügbar"),
            "detail": tr("Version {latest_version} ist verfügbar (aktuell installiert: {APP_VERSION}).", latest_version=latest_version, APP_VERSION=APP_VERSION),
            "meta": tr("Über Zeitarchiv"),
            "link": "/settings#ueber",
        })

    integration_info = ha_integration.get_info(index)
    if integration_info and ha_integration.is_outdated(integration_info["version"]):
        notices.append({
            "id": "integration.outdated",
            "severity": "warn",
            "title": tr("Home-Assistant-Integration veraltet"),
            "detail": (
                tr("Die Zeitarchiv-Integration meldet sich mit Version {version}, unterstützt wird ab {MIN_SUPPORTED_INTEGRATION_VERSION}. Bitte über HACS oder manuell aktualisieren — sonst funktionieren neuere Funktionen (z. B. Rückmeldungen an Home Assistant) nicht zuverlässig.", version=integration_info['version'], MIN_SUPPORTED_INTEGRATION_VERSION=ha_integration.MIN_SUPPORTED_INTEGRATION_VERSION)
            ),
            "meta": tr("Verbindung"),
            "link": "/settings#verbindung",
        })

    latest_integration_version = ha_integration.latest_known_integration_version(index)
    integration_update_kind = (
        ha_integration.integration_update_kind(integration_info["version"], latest_integration_version)
        if integration_info and latest_integration_version
        else None
    )
    if integration_update_kind:
        notices.append({
            "id": "integration.update_available",
            "severity": "info",
            "title": (
                tr("Integrations-Bugfix verfügbar")
                if integration_update_kind == "bugfix"
                else tr("Neue Integrations-Version verfügbar")
            ),
            "detail": (
                tr("Version {latest_integration_version} der Home-Assistant-Integration ist verfügbar (aktuell verbunden: {version}).", latest_integration_version=latest_integration_version, version=integration_info['version'])
            ),
            "meta": tr("Verbindung"),
            "link": "/settings#verbindung",
        })

    optimization = get_index_optimization_state(index, index_path)
    if optimization["recommended"]:
        ratio_percent = round(optimization["reclaimable_ratio"] * 100)
        notices.append({
            "id": "system.index_optimization",
            "severity": "warn",
            "title": tr("Index-Optimierung empfohlen"),
            "detail": (
                tr("Indexdatei ist {format_size}, davon {format_size2} wiederherstellbar ({ratio_percent} %).", format_size=format_size(optimization['file_bytes']), format_size2=format_size(optimization['reclaimable_bytes']), ratio_percent=ratio_percent)
            ),
            "meta": tr("Statistik · System"),
            "link": "/statistik/index",
        })

    # Kein Tick seit über 5 Minuten (Takt ist 30s, das sind ~10 verpasste
    # Durchläufe) — deckt einen Wartungsplaner-Thread ab, der ganz aufgehört
    # hat zu laufen (Endlosschleife, blockierender Aufruf ohne eigenes
    # Timeout), nicht nur einen einzelnen fehlgeschlagenen Durchlauf (der
    # wird schon geloggt und beim nächsten Tick automatisch erneut versucht).
    # Nur erreichbar, solange die App selbst noch antwortet — ein Deadlock im
    # Index-Lock (siehe system.index_lock_contention unten) friert auch diese
    # Abfrage ein; dafür gibt's stattdessen den Docker-Healthcheck.
    scheduler_idle_seconds = time.time() - scheduler_last_tick
    if scheduler_idle_seconds > SCHEDULER_STALLED_SECONDS:
        notices.append({
            "id": "system.scheduler_stalled",
            "severity": "warn",
            "title": tr("Wartungsplaner reagiert nicht"),
            "detail": (
                tr("Seit {round} Minuten kein abgeschlossener Durchlauf des Wartungsplaners — Sicherungs-/Aufbewahrungspläne, Statistik-Schnappschüsse und Vorschauen könnten veraltet sein.", round=round(scheduler_idle_seconds / 60))
            ),
            "meta": tr("Diagnose"),
            "link": "/settings#diagnose",
        })

    # Analog zu system.scheduler_stalled oben, aber nur relevant, während der
    # Hintergrundabgleich tatsächlich noch laufen sollte (reconcile_in_
    # progress) — im synchronen Modus (Restore/Crash) oder nach normalem
    # Abschluss bleibt der letzte Tick sonst stehen und würde sonst dauerhaft
    # fälschlich als "veraltet" gelten.
    reconcile_idle_seconds = time.time() - reconcile_last_tick
    if reconcile_in_progress and reconcile_idle_seconds > RECONCILE_STALLED_SECONDS:
        notices.append({
            "id": "system.storage_reconcile_stalled",
            "severity": "warn",
            "title": tr("Speicherindex-Abgleich reagiert nicht"),
            "detail": (
                tr("Seit {round} Minuten kein Fortschritt beim Hintergrundabgleich des Speicherindex — möglicherweise an einer Entitäts-Sperre hängengeblieben.", round=round(reconcile_idle_seconds / 60))
            ),
            "meta": tr("Diagnose"),
            "link": "/settings#diagnose",
        })

    # Analog zu system.storage_reconcile_stalled oben, aber für den
    # Backup-Hintergrund-Thread (siehe _last_backup_worker_tick in main.py) —
    # dessen Hang bliebe anders als beim Wartungsplaner-Loop selbst vom
    # Scheduler-Heartbeat unbemerkt, weil der Backup-Worker immer in einem
    # eigenen, losgelösten Thread läuft. Nur relevant, während ein Backup
    # laut _backup_progress.running tatsächlich noch laufen sollte.
    if backup_worker_in_progress and backup_worker_last_tick is not None:
        backup_worker_idle_seconds = time.time() - backup_worker_last_tick
        if backup_worker_idle_seconds > BACKUP_WORKER_STALLED_SECONDS:
            notices.append({
                "id": "system.backup_worker_stalled",
                "severity": "warn",
                "title": tr("Backup reagiert nicht"),
                "detail": (
                    tr("Seit {round} Minuten kein Fortschritt beim laufenden Backup — möglicherweise an einer Entitäts-Sperre hängengeblieben.", round=round(backup_worker_idle_seconds / 60))
                ),
                "meta": tr("Diagnose"),
                "link": "/settings#diagnose",
            })

    # IndexBusy-Vorkommen (siehe _TimeoutLock in index.py) — heilt sich
    # selbst, bliebe sonst aber unbemerkt. Bewusst nur info: ein einzelnes
    # Vorkommen kann ein legitimes, länger laufendes VACUUM sein; erst
    # gehäuftes Auftreten wäre ein Hinweis auf ein echtes Problem.
    busy_events = index.recent_lock_busy_events()
    if busy_events:
        notices.append({
            "id": "system.index_lock_contention",
            "severity": "info",
            "title": tr("Kurzzeitige Datenbank-Überlastung erkannt"),
            "detail": (
                tr("{busy_events}× in den letzten 24h musste eine Datenbank-Operation abgebrochen werden, weil sie nicht rechtzeitig an die Reihe kam — trat z. B. bei einem laufenden VACUUM auf und hat sich von selbst gelöst.", busy_events=busy_events)
            ),
            "meta": tr("Diagnose"),
            "link": "/settings#diagnose",
        })

    # CoordinatorBusy-Vorkommen (siehe StorageCoordinator in
    # storage/coordinator.py) — Datei-Locks (Archiv/Rollup/Hot), nicht der
    # Index-Lock oben. Trifft eine synchrone HTTP-Route (storage_locked() in
    # route_support.py), während Backup/Retention/Rotation/Purge/Import
    # gerade exklusiven Zugriff halten oder viele Entitäten gleichzeitig
    # busy sind. Bewusst ebenfalls nur info, aus demselben Grund wie oben:
    # ein einzelnes Vorkommen ist erwartbar, erst Häufung wäre auffällig.
    coordinator_busy = coordinator_busy_events
    if coordinator_busy:
        notices.append({
            "id": "system.storage_lock_contention",
            "severity": "info",
            "title": tr("Kurzzeitige Speicherzugriffs-Überlastung erkannt"),
            "detail": (
                tr("{coordinator_busy}× in den letzten 24h musste ein Datei-Zugriff (Archiv/Rollup/Hot) abgebrochen werden, weil er nicht rechtzeitig an die Reihe kam — trat z. B. während eines laufenden Backups, einer Retention oder eines Imports auf und hat sich von selbst gelöst.", coordinator_busy=coordinator_busy)
            ),
            "meta": tr("Diagnose"),
            "link": "/settings#diagnose",
        })

    # Hohe Duplikatquote im Ingest (siehe api_routes.py, INGEST_DUPLICATE_
    # WARNING_RATIO) — anders als die beiden Busy-Meldungen oben kein
    # harmloser, selbstheilender App-interner Zustand, sondern ein Hinweis
    # auf ein Client-/Integrationsverhalten, das sich lohnt zu prüfen (z. B.
    # eine Automation oder ein Sensor, der wiederholt denselben Messwert
    # sendet). Ein echter Vorfall zeigte außerdem eine Nebenwirkung: bei
    # genug Duplikaten in einem Batch (jedes einzeln mit einem Archiv-
    # Dateilesen, siehe storage/ingestion.py._timestamp_exists()) hielt das
    # den Index-Lock so dicht besetzt, dass parallele Anfragen mit
    # IndexBusy/503 scheiterten — seit dem geteilten archive_cache je Batch
    # entschärft, aber die zugrunde liegende Duplikatquote bleibt ein
    # eigenständiges, meldenswertes Signal. Deshalb warn statt info.
    duplicate_ratio_busy = duplicate_ratio_events
    if duplicate_ratio_busy:
        notices.append({
            "id": "ingest.duplicate_ratio_high",
            "severity": "warn",
            "title": tr("Hohe Duplikatquote im Ingest erkannt"),
            "detail": (
                tr("{duplicate_ratio_busy}× in den letzten 24h bestand ein Schreibbatch überwiegend aus bereits vorhandenen Werten — möglicherweise sendet eine Automation oder ein Sensor wiederholt denselben Messwert. Lohnt einen Blick auf die sendende Quelle, sonst kein Handlungsbedarf von dieser Seite aus.", duplicate_ratio_busy=duplicate_ratio_busy)
            ),
            "meta": tr("Verbindung"),
            "link": "/settings#verbindung",
        })

    # errors sind Entitäten, die gar nicht erst geprüft werden konnten — ein
    # echtes ungelöstes Problem, unabhängig vom Reparatur-Status.
    if storage_reconcile and storage_reconcile.get("errors"):
        error_count = len(storage_reconcile["errors"])
        notices.append({
            "id": "system.storage_reconcile_errors",
            "severity": "warn",
            "title": tr("Speicherindex-Prüfung unvollständig"),
            "detail": (
                (tr("{error_count} Entität konnte beim letzten Abgleich nicht vollständig geprüft werden.", error_count=error_count) if error_count == 1 else tr("{error_count} Entitäten konnten beim letzten Abgleich nicht vollständig geprüft werden.", error_count=error_count))
            ),
            "meta": tr("Speicherplatz"),
            "link": "/housekeeping#speicherplatz",
        })

    # mismatches: der automatische Hintergrundabgleich repariert sie immer
    # sofort (main.py _run_storage_reconcile, repair=True) — dann nur info,
    # rein zur Kenntnis. Ein MANUELLER Klick auf "Speicher prüfen" ist dagegen
    # zunächst nur lesend (siehe _settings_storage_index_form.html); bleiben
    # dabei gefundene Abweichungen unrepariert stehen, ist das noch zu tun —
    # dann warn, weil eine echte Handlung (Button "Index reparieren") fehlt.
    # "acknowledged": Der Nutzer hat die Abweichungen selbst per "Index reparieren" behoben und sie damit gesehen —
    # die Info bliebe sonst bis zum nächsten Abgleich stehen, obwohl nichts mehr zu tun ist.
    if (
        storage_reconcile
        and storage_reconcile.get("mismatches")
        and not storage_reconcile.get("acknowledged")
    ):
        mismatch_count = len(storage_reconcile["mismatches"])
        repaired = bool(storage_reconcile.get("repaired"))
        notices.append({
            "id": "system.storage_reconcile_mismatches",
            "severity": "info" if repaired else "warn",
            "title": tr("Index-Abweichungen automatisch behoben") if repaired else tr("Index-Abweichungen gefunden"),
            "detail": (
                (tr("{mismatch_count} Abweichung zwischen Index und gespeicherten Rohdaten beim letzten Abgleich gefunden", mismatch_count=mismatch_count) if mismatch_count == 1 else tr("{mismatch_count} Abweichungen zwischen Index und gespeicherten Rohdaten beim letzten Abgleich gefunden", mismatch_count=mismatch_count))
                + (
                    tr(" und automatisch korrigiert — betrifft nur die Index-Metadaten, nicht die Messwerte.")
                    if repaired
                    else tr(", aber noch nicht behoben.")
                )
            ),
            "meta": tr("Speicherplatz"),
            "link": "/housekeeping#speicherplatz",
        })

    # corrupted: Zeilen, die iter_records() beim Lesen des Hot Buffers
    # übersprungen hat (siehe hotbuffer.py) — anders als errors/mismatches
    # oben ist die Entität selbst erfolgreich geprüft, aber einzelne
    # Rohwerte sind dauerhaft verloren (meist nach einem unsauberen
    # Absturz/Stromausfall). Ohne diese Meldung wäre der Verlust nur noch im
    # Log sichtbar, weil iter_records() die Zeile bewusst überspringt statt
    # die Prüfung abzubrechen.
    if storage_reconcile and storage_reconcile.get("corrupted"):
        corrupted = storage_reconcile["corrupted"]
        entity_count = len(corrupted)
        line_count = sum(entity["corrupt_line_count"] for entity in corrupted)
        notices.append({
            "id": "system.storage_reconcile_corrupted",
            "severity": "warn",
            "title": tr("Beschädigte Rohdaten gefunden"),
            "detail": (
                tr("{lines} in {entities} beim letzten Abgleich übersprungen und dauerhaft verloren — meist durch einen unsauberen Neustart (Stromausfall, harter Kill).", lines=(tr("{count} beschädigte Zeile", count=line_count) if line_count == 1 else tr("{count} beschädigte Zeilen", count=line_count)), entities=(tr("{count} Entität", count=entity_count) if entity_count == 1 else tr("{count} Entitäten", count=entity_count)))
            ),
            "meta": tr("Speicherplatz"),
            "link": "/housekeeping#speicherplatz",
        })

    last_backup = index.list_backup_jobs(1)
    if last_backup and last_backup[0]["status"] == "failed":
        notices.append({
            "id": "backup.job_failed",
            "severity": "error",
            "title": tr("Backup fehlgeschlagen"),
            "detail": last_backup[0]["error"] or tr("Die letzte Sicherung konnte nicht abgeschlossen werden."),
            "meta": tr("Sicherung"),
            "link": "/backup",
        })
    elif index.get_setting("backup_schedule", "off") == "off":
        notices.append({
            "id": "backup.no_schedule",
            "severity": "info",
            "title": tr("Kein automatisches Backup eingerichtet"),
            "detail": tr("Es ist aktuell kein Zeitplan für regelmäßige Sicherungen aktiv."),
            "meta": tr("Sicherung"),
            "link": "/backup",
        })

    # Externes Backup-Ziel (BACKUP_EXTERN_KONZEPT.md): das lokale Backup ist in
    # Ordnung, aber nicht übertragen — ein stilles Scheitern wäre schlimmer als
    # gar kein externes Ziel, weil man sich sicher fühlt.
    if index.get_setting("backup_external_type", "off") in ("dir", "webdav"):
        external_jobs = [
            row for row in index.list_backup_jobs(5) if row["external_status"] is not None
        ]
        if external_jobs and external_jobs[0]["external_status"] == "failed":
            notices.append({
                "id": "backup.external_failed",
                "severity": "warn",
                "title": tr("Externes Backup nicht übertragen"),
                "detail": external_jobs[0]["external_error"]
                or tr("Das letzte Backup konnte nicht auf das externe Ziel übertragen werden."),
                "meta": tr("Sicherung"),
                "link": "/backup",
            })

    last_retention = index.list_retention_jobs(1)
    if last_retention and last_retention[0]["status"] == "failed":
        notices.append({
            "id": "retention.job_failed",
            "severity": "error",
            "title": tr("Automatische Aufbewahrung fehlgeschlagen"),
            "detail": (
                last_retention[0]["error"]
                or tr("Der letzte geplante Bereinigungslauf ist fehlgeschlagen.")
            ),
            "meta": tr("Aufbewahrung"),
            "link": "/housekeeping#aufbewahrung",
        })
    elif index.get_setting("retention_enforcement", "off") not in ("daily", "weekly"):
        limited_count = sum(1 for e in index.list_entities() if e["retention"] != "unlimited")
        if limited_count:
            notices.append({
                "id": "retention.enforcement_disabled",
                "severity": "warn",
                "title": tr("Aufbewahrung konfiguriert, aber nicht aktiv"),
                "detail": (
                    (tr("{limited_count} Entität hat eine begrenzte Aufbewahrungsfrist, die automatische Durchsetzung ist aber ausgeschaltet — abgelaufene Werte werden dadurch nie automatisch entfernt.", limited_count=limited_count) if limited_count == 1 else tr("{limited_count} Entitäten haben eine begrenzte Aufbewahrungsfrist, die automatische Durchsetzung ist aber ausgeschaltet — abgelaufene Werte werden dadurch nie automatisch entfernt.", limited_count=limited_count))
                ),
                "meta": tr("Aufbewahrung"),
                "link": "/housekeeping#aufbewahrung",
            })

    import_reports_list = import_reports.list_all(index_path.parent)
    if import_reports_list and import_reports_list[0]["status"] in ("failed", "partial"):
        last_report = import_reports_list[0]
        source_label = SOURCE_LABELS.get(last_report.get("source_type"), N_("Unbekannt"))
        if last_report["status"] == "failed":
            notices.append({
                "id": "import.job_failed",
                "severity": "error",
                "title": tr("Import fehlgeschlagen"),
                "detail": tr("Der letzte {source_label}-Import konnte nicht abgeschlossen werden.", source_label=source_label),
                "meta": tr("Import"),
                "link": "/import?tab=reports",
            })
        else:
            notices.append({
                "id": "import.job_failed",
                "severity": "warn",
                "title": tr("Import unvollständig"),
                "detail": _partial_import_detail(last_report, source_label),
                "meta": tr("Import"),
                "link": "/import?tab=reports",
            })

    notices.extend(state_rejection_notices(index))

    # Grundlage ist ausschließlich der ohnehin vorhandene Cache (der
    # Wartungsplaner füllt ihn, je Takt im Zeitbudget) — die Meldung rechnet
    # nichts nach und kostet damit einen SELECT. Genau EINE Meldung für die
    # ganze Installation, egal ob eine oder hundert Entitäten betroffen sind:
    # das Meldungs-Center trägt Titel, zwei Sätze und einen Link, hundert
    # Entitäten passen dort nicht hinein — und hundert einzelne Meldungen wären
    # schlimmer, weil das Stummschalten je Meldung gedacht ist. Sie zählt und
    # verweist, sie zählt nicht auf.
    beurteilt = outlier_recommendation.recommendations(
        [e for e in index.list_entities() if outlier_detection_applies(e["aggregation_type"])],
        index.list_cleanup_alltime_stats(with_daily=False), time.time(),
    )
    zu_empfindlich = sum(1 for r in beurteilt.values() if r["status"] == outlier_recommendation.STATUS_TOO_SENSITIVE)
    ungeeignet = sum(1 for r in beurteilt.values() if r["status"] == outlier_recommendation.STATUS_UNSUITABLE)
    if zu_empfindlich or ungeeignet:
        teile = []
        if zu_empfindlich:
            teile.append(tr("{anzahl} mit zu empfindlicher Schwelle", anzahl=zu_empfindlich))
        if ungeeignet:
            teile.append(tr("{anzahl} mit vielen Treffern auch bei 100×", anzahl=ungeeignet))
        notices.append({
            "id": "entities.outlier_rate_high",
            "severity": "info",
            "title": tr("Ausreißer-Erkennung markiert auffällig viel"),
            "detail": (
                tr("Bei der Ausreißer-Erkennung passt die Schwelle nicht zu allen Entitäten: {teile}.", teile=", ".join(teile))
                + " " + tr("Eine zu empfindliche Schwelle markiert normales Verhalten als verdächtig.")
            ),
            "meta": tr("Housekeeping"),
            "link": "/housekeeping#ausreisser",
        })

    # entities.hourly_rollup wird bereits automatisch synchron gehalten (beim
    # Speichern der Energiedashboard-Konfiguration UND einmalig beim Start,
    # siehe sync_hourly_rollup_flags/_for_current_config) — eine Zähler-Rolle
    # OHNE das Flag sollte im laufenden Betrieb praktisch nie vorkommen. Was
    # tatsächlich vorkommt: das Flag ist gesetzt, aber der rückwirkende
    # Stunden-Rollup für bereits archivierte Monate läuft noch (der
    # Wartungsplaner arbeitet die Warteschlange mit einer Entität pro 30s-Tick
    # ab) — bis dahin kann das Tageslastprofil nach Wochentag für ältere
    # Monate unvollständig aussehen. Rein informativ, löst sich von selbst.
    try:
        hourly_backfill_pending = json.loads(index.get_setting(SETTING_HOURLY_BACKFILL_PENDING, "[]"))
    except (TypeError, ValueError, json.JSONDecodeError):
        hourly_backfill_pending = []
    if isinstance(hourly_backfill_pending, list) and hourly_backfill_pending:
        pending_count = len(hourly_backfill_pending)
        notices.append({
            "id": "energiedashboard.hourly_backfill_pending",
            "severity": "info",
            "title": tr("Tageslastprofil wird noch vervollständigt"),
            "detail": (
                (tr("{pending_count} Zähler-Entität holt im Energiedashboard gerade rückwirkend ihr Stunden-Rollup für bereits archivierte Monate nach — das Tageslastprofil nach Wochentag kann bis dahin für ältere Monate unvollständig sein.", pending_count=pending_count) if pending_count == 1 else tr("{pending_count} Zähler-Entitäten holen im Energiedashboard gerade rückwirkend ihr Stunden-Rollup für bereits archivierte Monate nach — das Tageslastprofil nach Wochentag kann bis dahin für ältere Monate unvollständig sein.", pending_count=pending_count))
            ),
            "meta": tr("Energiedashboard"),
            "link": "/energiedashboard",
        })

    # Downgrade-Schutz (siehe ROADMAP.md "Neu seit 0.76.1", Punkt 3 /
    # CONFIG_SCHEMA_VERSION in energiedashboard_routes.py): _load_config()
    # behandelt eine Config mit unbekannt hoher schema_version bereits
    # sicher als leer statt zu raten — diese Meldung erklärt nur, WARUM die
    # Energiedashboard-Einstellungen gerade leer wirken, statt das wie
    # stillen Datenverlust aussehen zu lassen.
    try:
        stored_energiedashboard_config = json.loads(index.get_setting(SETTING_CONFIG, "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        stored_energiedashboard_config = {}
    stored_config_schema_version = (
        stored_energiedashboard_config.get("schema_version", 0)
        if isinstance(stored_energiedashboard_config, dict) else 0
    )
    if isinstance(stored_config_schema_version, int) and stored_config_schema_version > CONFIG_SCHEMA_VERSION:
        notices.append({
            "id": "energiedashboard.config_from_newer_version",
            "severity": "warn",
            "title": tr("Energiedashboard-Konfiguration von neuerer Version"),
            "detail": (
                tr("Die gespeicherte Energiedashboard-Konfiguration wurde von einer neueren Zeitarchiv-Version geschrieben und wird von dieser Version sicherheitshalber als leer behandelt, statt sie falsch zu interpretieren. Ein Update auf die neuere Version stellt die eigentlichen Einstellungen wieder her.")
            ),
            "meta": tr("Energiedashboard"),
            "link": "/energiedashboard",
        })

    # Andere Frage als "wie viel Platz braucht Zeitarchiv intern" (siehe die
    # übrigen housekeeping.*-Meldungen) — prüft stattdessen, ob die
    # zugrunde liegende Host-Partition selbst knapp wird. shutil.disk_usage()
    # auf DATA_DIR statt der Supervisor-API (GET /host/info): Letztere würde
    # eine hassio_role über dem aktuellen Minimalstand erfordern (siehe
    # ROADMAP.md 2.2), für eine reine Speicherplatz-Anzeige nicht
    # gerechtfertigt. DATA_DIR ist in der Praxis (HAOS/Supervised, eine
    # Platte) dieselbe Partition wie der Rest des Hosts.
    if host_disk_usage and host_disk_usage.get("total"):
        free_bytes = host_disk_usage["free"]
        total_bytes = host_disk_usage["total"]
        free_ratio = free_bytes / total_bytes
        if free_ratio < HOST_DISK_WARN_RATIO:
            notices.append({
                "id": "housekeeping.host_disk_space_low",
                "severity": "error" if free_ratio < HOST_DISK_ERROR_RATIO else "warn",
                "title": tr("Host-Speicherplatz wird knapp"),
                "detail": (
                    tr("Noch {format_size} frei ({round} % der Partition) auf dem Dateisystem, auf dem Zeitarchiv seine Daten ablegt.", format_size=format_size(free_bytes), round=round(free_ratio * 100))
                ),
                "meta": tr("Speicherplatz"),
                "link": "/housekeeping#speicherplatz",
            })

    # Kein Fehler und keine Aufforderung, sondern eine Auskunft: die Dateien
    # liegen absichtlich dort (siehe Kommentar bei IMPORT_LEFTOVER_MIN_BYTES),
    # nur weiß das niemand, solange die App nichts sagt. Deshalb "info" und
    # stummschaltbar — wer sie behalten will, schaltet sie weg.
    if _import_leftovers and _import_leftovers["bytes"] >= IMPORT_LEFTOVER_MIN_BYTES:
        newest_mtime = _import_leftovers["newest_mtime"]
        age_seconds = time.time() - newest_mtime if newest_mtime else 0
        if age_seconds >= IMPORT_LEFTOVER_MIN_AGE_SECONDS:
            age_days = int(age_seconds // 86400)
            notices.append({
                "id": "housekeeping.import_leftovers",
                "severity": "info",
                "title": tr("Import-Quelldaten liegen noch"),
                "detail": (
                    tr("{format_size} entpackte Quelldaten aus einem Import liegen unverändert seit {days} im Datenverzeichnis. Zeitarchiv behält sie absichtlich, damit sich Zuordnung und Probelauf ohne erneuten Upload wiederholen lassen — nach einem abgeschlossenen Import werden sie nicht mehr gebraucht und lassen sich unter Import mit „Daten löschen“ entfernen.", format_size=format_size(_import_leftovers['bytes']), days=(tr("{count} Tag", count=age_days) if age_days == 1 else tr("{count} Tagen", count=age_days)))
                ),
                "meta": tr("Import"),
                "link": "/import?tab=symcon",
            })

    removable_rows = purge_totals.get("removable_rows", 0)
    # Bei eingeschalteter Automatik muss man nichts tun: die Meldung erscheint dann nur, wenn der
    # tägliche Lauf Markierungen über die Frist hinaus liegen gelassen hat.
    auto_enabled = purge_auto.settings(index)["enabled"]
    auto_overdue = auto_enabled and purge_auto.overdue(index)
    if removable_rows and (not auto_enabled or auto_overdue):
        entities_affected = purge_totals.get("entities_affected", 0)
        # Genau eine betroffene Entität: beim Namen nennen. Mit mehreren bleibt
        # es bei der Sammelmeldung — welche gemeint ist, zeigt dann die
        # Entitätenliste (markierte Zeilen).
        single = None
        if entities_affected == 1:
            single = next((row for row in (purge_rows or []) if row.get("removable_rows")), None)
        if single:
            name = single.get("friendly_name") or single["entity_id"]
            detail = (
                tr("{format_int} markierter Datensatz bei „{name}“ kann endgültig entfernt werden.", format_int=format_int(removable_rows), name=name)
                if removable_rows == 1
                else tr("{format_int} markierte Datensätze bei „{name}“ können endgültig entfernt werden.", format_int=format_int(removable_rows), name=name)
            )
        else:
            detail = tr("{format_int} markierte Datensätze über {entities} können endgültig entfernt werden.", format_int=format_int(removable_rows), entities=(tr("{count} Entität", count=entities_affected) if entities_affected == 1 else tr("{count} Entitäten", count=entities_affected)))
        # Nur wenn tatsächlich archivierte Monate betroffen sind: der laufende
        # Monat hat keine Rollups, seine Aggregation entsteht live aus dem
        # (bereits gefilterten) Hot Buffer.
        if purge_totals.get("archive_rows", 0):
            detail += " " + tr("Tages-, Monats- und Jahreswerte berücksichtigen die Löschung erst danach.")
        if auto_overdue:
            detail += " " + tr("Die automatische Bereinigung hat sie noch nicht entfernt.")
        notices.append({
            "id": "housekeeping.purge_available",
            "severity": "warn",
            "title": tr("Endgültige Bereinigung möglich"),
            "detail": detail,
            "meta": tr("Housekeeping"),
            # Immer die globale Bereinigung: nur dort läuft das endgültige
            # Entfernen. Die Seite der einzelnen Entität ("Werte bearbeiten")
            # markiert nur und wäre für die Meldung eine Sackgasse.
            "link": "/housekeeping#speicherplatz",
        })

    # Derselbe stündliche globale Duplikat-Schnappschuss, der bereits die
    # Housekeeping-Tabelle treibt (siehe main.py _refresh_duplicate_snapshot_if_stale) —
    # nur ein zusätzlicher, günstiger Blick auf denselben Cache.
    duplicate_rows = (index.get_duplicate_snapshot() or {}).get("rows", [])
    auto_state = duplicates_auto.settings(index)
    if auto_state["enabled"]:
        # Mit eingeschalteter Automatik zählt die Meldung nur, was sie nicht erledigt: Ausnahmen, Zustands-
        # Entitäten, angehaltene Entitäten und abweichende Werte im Modus „nur bei gleichem Wert“.
        open_rows = []
        for row in duplicate_rows:
            entity = index.get_entity(row["entity_id"])
            if entity is None:
                continue
            status, mode = duplicates_auto.entity_status(entity, auto_state["mode"])
            identical = row.get("identical")
            left = row["count"] if status != "on" else (row["count"] - identical if mode == "identical" and identical is not None else 0)
            if left > 0:
                open_rows.append({**row, "count": left})
        duplicate_rows = open_rows
    if duplicate_rows:
        duplicate_total = sum(row["count"] for row in duplicate_rows)
        notices.append({
            "id": "housekeeping.duplicates_found",
            "severity": "warn",
            "title": tr("Duplikate gefunden"),
            "detail": (
                tr("{format_int} doppelte Zeitstempel über {entities} in den letzten 30 Tagen.", format_int=format_int(duplicate_total), entities=(tr("{count} Entität", count=len(duplicate_rows)) if len(duplicate_rows) == 1 else tr("{count} Entitäten", count=len(duplicate_rows))))
                + (" " + tr("Die Automatik erledigt davon nichts: Ausnahmen, Zustands-Entitäten, angehaltene Entitäten und abweichende Werte bleiben stehen.") if auto_state["enabled"] else "")
            ),
            "meta": tr("Duplikate"),
            "link": "/housekeeping#duplikate",
        })
    notices.extend(duplicates_auto.notices(index, tz))

    counter_rows = (index.get_counter_decrease_snapshot() or {}).get("rows", [])
    pattern_rows = [row for row in counter_rows if len(row.get("returning_days", [])) >= cleanup.COUNTER_PATTERN_MIN_DAYS]
    notices.extend(counter_pattern_notice(row) for row in pattern_rows)
    notices.extend(counter_auto.notices(index, tz))
    counter_notice = counter_decrease_notice([row for row in counter_rows if row not in pattern_rows], tz)
    if counter_notice:
        notices.append(counter_notice)

    new_quality = data_quality.new_findings(index)
    if new_quality:
        notices.append({
            "id": "housekeeping.data_quality_new",
            "severity": "info",
            "title": tr("Neue Befunde in der Datenqualität"),
            "detail": tr(
                "{new} neue Befunde in {entities} Entität(en) seit dem letzten Besuch der Datenqualität.",
                new=format_int(new_quality["new"]), entities=format_int(new_quality["entities"]),
            ),
            "meta": tr("Datenqualität"),
            "link": "/housekeeping/datenqualitaet",
            # Der Text trägt Zahlen, die sich ständig ändern — ein Vergleich
            # darauf ließe „Dauerhaft“ nie halten.
            "mute_fingerprint": "data_quality_new",
        })

    if stale_entity_count:
        notices.append({
            "id": "housekeeping.rotation_pending",
            "severity": "info",
            "title": tr("Rotation ausstehend"),
            "detail": (
                (tr("{stale_entity_count} Entität hat eine noch nicht rotierte Hot-Datei aus einem vergangenen Monat.", stale_entity_count=stale_entity_count) if stale_entity_count == 1 else tr("{stale_entity_count} Entitäten haben eine noch nicht rotierte Hot-Datei aus einem vergangenen Monat.", stale_entity_count=stale_entity_count))
            ),
            "meta": tr("Rotation"),
            "link": "/housekeeping#rotation",
        })

    inactive_counts = _bucket_inactive_entities(index, tz)
    # Schwerste Stufe zuerst, damit sie bei gleichzeitig mehreren nicht-leeren
    # Bändern (unwahrscheinlich, aber möglich) oben in der Liste steht.
    for tier, threshold_days, severity in (
        ("error", INACTIVE_ENTITY_ERROR_DAYS, "error"),
        ("warn", INACTIVE_ENTITY_WARN_DAYS, "warn"),
        ("info", INACTIVE_ENTITY_INFO_DAYS, "info"),
    ):
        count = inactive_counts[tier]
        if not count:
            continue
        notices.append({
            "id": f"housekeeping.inactive_entities_{tier}",
            "severity": severity,
            "title": tr("Inaktive Entitäten gefunden"),
            "detail": (
                tr("{entities} seit mindestens {days} keinen neuen Wert geliefert.", entities=(tr("{count} Entität hat", count=count) if count == 1 else tr("{count} Entitäten haben", count=count)), days=(tr("{count} Tag", count=threshold_days) if threshold_days == 1 else tr("{count} Tagen", count=threshold_days)))
            ),
            "meta": tr("Housekeeping"),
            "link": "/housekeeping#entitaeten",
        })

    # „Historisch“-Markierung, obwohl wieder Werte kommen: die Markierung bleibt
    # bewusst stehen (siehe Handbuch „Historisch“), also muss jemand hinsehen.
    alive_historic = _count_alive_historic_entities(index)
    if alive_historic:
        notices.append({
            "id": "housekeeping.historic_alive",
            "severity": "warn",
            "title": tr("Historische Entitäten liefern wieder Werte"),
            "detail": (
                tr("{count} als historisch markierte Entität hat seit der Markierung neue Werte geliefert. Prüfen, ob die Markierung noch stimmt.", count=alive_historic) if alive_historic == 1
                else tr("{count} als historisch markierte Entitäten haben seit der Markierung neue Werte geliefert. Prüfen, ob die Markierung noch stimmt.", count=alive_historic)
            ),
            "meta": tr("Housekeeping"),
            "link": "/housekeeping#entitaeten",
        })

    # Demo-Modus (DEMO_MODUS_PLAN.md) — nur wenn main.py überhaupt einen
    # demo_dir_info übergibt: das passiert ausschließlich, wenn DIESE
    # Instanz NICHT selbst im Demo-Modus läuft (siehe demo_mode.py-Moduldoc)
    # UND der Wartungsplaner ein <DATA_DIR>/demo mit Inhalt gefunden hat
    # (BackgroundService._refresh_demo_dir_info_if_stale). severity "info",
    # nicht "warn" — eine liegengebliebene Demo-Instanz ist kein Problem.
    if demo_dir_info is not None:
        notices.append({
            "id": "system.demo_data_orphaned",
            "severity": "info",
            "title": tr("Demo-Daten vorhanden"),
            "detail": (
                tr("{format_size} unter <DATA_DIR>/demo — Demo-Modus ist deaktiviert, die Daten liegen ungenutzt.", format_size=format_size(demo_dir_info['size_bytes']))
            ),
            "meta": tr("Demo-Daten"),
            "link": "/settings#demo-daten",
        })

    # Ganz am Ende (niedrigste Priorität) — ein Tipp soll nie vor einer
    # echten Warnung/einem Fehler stehen. tips_enabled() global abschaltbar,
    # siehe Einstellungen → Meldungen.
    tip_notice = _current_tip_notice(index, tz)
    if tip_notice is not None:
        notices.append(tip_notice)

    # Einmal zentral statt in jedem Eintrag oben von Hand gesetzt — kann bei
    # neuen Meldungsarten nicht vergessen werden. Für main.py (Server-seitige
    # Prüfung vor dem Stummschalten) und die Anzeige des 🔕-Icons im Template.
    # setdefault statt Überschreiben: der Tipp trägt sein "mutable" bereits
    # explizit (immer False, siehe _current_tip_notice) — er nutzt bewusst
    # NICHT das allgemeine Stummschalt-System (siehe hide_tip_today()).
    for notice in notices:
        notice.setdefault("mutable", notice["severity"] in MUTABLE_SEVERITIES)
    return notices


def _bucket_inactive_entities(index, tz: ZoneInfo) -> dict[str, int]:
    """Zählt Entitäten ohne neuen Wert (entities.last_seen_ts: zuletzt EMPFANGEN,
    nicht zuletzt gespeichert — ein Filter darf eine tote Entität nicht verdecken)
    in drei EXKLUSIVE Bänder nach Tagen seit dem letzten Wert — dieselbe
    günstige Grundlage wie das "Inaktive Entitäten"-Dropdown auf der
    Housekeeping-Seite (main.py, _stale_entities_context), hier aber bewusst
    nur Zählungen statt der vollen, formatierten Zeilenliste. Nie empfangene
    Entitäten (last_ts NULL) zählen ins schwerste Band (error) — für sie
    gibt es kein "seit wann", nur "noch nie"."""
    now_ts = datetime.now(tz).timestamp()
    counts = {"info": 0, "warn": 0, "error": 0}
    for entity in index.list_entities():
        if entity["historic"]:
            continue
        last_ts = entity_last_seen(entity)
        if last_ts is None:
            counts["error"] += 1
            continue
        days = (now_ts - last_ts) / 86400
        if days >= INACTIVE_ENTITY_ERROR_DAYS:
            counts["error"] += 1
        elif days >= INACTIVE_ENTITY_WARN_DAYS:
            counts["warn"] += 1
        elif days >= INACTIVE_ENTITY_INFO_DAYS:
            counts["info"] += 1
    return counts


def _count_alive_historic_entities(index) -> int:
    """Historisch markierte Entitäten mit einem Wert NACH dem Markierzeitpunkt —
    dieselbe Bedingung wie „liefert noch Werte“ in der Housekeeping-Liste.
    Ohne Markierzeitpunkt (ältere Markierungen) keine Aussage, also nicht gezählt."""
    return sum(
        1 for e in index.list_entities()
        if e["historic"] and e["historic_since"] is not None
        and (entity_last_seen(e) or 0) > e["historic_since"]
    )


def tips_enabled(index) -> bool:
    return index.get_setting(TIPS_ENABLED_SETTING, "1") != "0"


# Zwischenspeicher für die Hinweisliste im Kontextprozessor von main.py (Code-Review B-M5): Sie läuft bei JEDER
# TemplateResponse, auch bei den Fragmenten, die per htmx alle 500 ms pollen, und fragt jedes Mal Index und
# Dateisystem ab. Für ein paar Sekunden alten Stand reicht das; was der Nutzer selbst ändert (stummschalten,
# Tipps), leert ihn sofort (invalidate_cache in den Änderungsfunktionen unten).
CONTEXT_CACHE_TTL_SECONDS = 10.0
_context_cache: tuple[float, list[dict]] | None = None
_context_cache_lock = threading.Lock()


def invalidate_cache() -> None:
    global _context_cache
    with _context_cache_lock:
        _context_cache = None


def cached_notices(collect) -> list[dict]:
    """Meldungen aus `collect()`, höchstens alle CONTEXT_CACHE_TTL_SECONDS neu gebaut. Rückgabe sind flache Kopien,
    damit eine Vorlage Einträge ändern darf, ohne den Zwischenspeicher zu verfälschen."""
    global _context_cache
    now = time.monotonic()
    with _context_cache_lock:
        cached = _context_cache
    if cached is not None and now - cached[0] < CONTEXT_CACHE_TTL_SECONDS:
        return [dict(notice) for notice in cached[1]]
    fresh = collect()
    with _context_cache_lock:
        _context_cache = (now, [dict(notice) for notice in fresh])
    return fresh


def set_tips_enabled(index, enabled: bool) -> None:
    index.set_setting(TIPS_ENABLED_SETTING, "1" if enabled else "0")
    invalidate_cache()


TIP_HIDDEN_SETTING = "tip_hidden_today"


def _load_hidden_tip(index) -> dict | None:
    """{"slug": ..., "ordinal": ...} des zuletzt für einen bestimmten Tag
    ausgeblendeten Tipps, oder None. Nur EIN Eintrag nötig (nicht pro Tipp):
    an einem gegebenen Tag ist immer nur der jeweils fällige Tipp überhaupt
    sichtbar (TIP_ROTATION_DAYS=1), also auch nur er ausblendbar."""
    raw = index.get_setting(TIP_HIDDEN_SETTING, "")
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) and "slug" in data and "ordinal" in data else None


def is_tip_hidden_today(index, slug: str, ordinal: int) -> bool:
    hidden = _load_hidden_tip(index)
    return hidden is not None and hidden["slug"] == slug and hidden["ordinal"] == ordinal


def hide_tip_today(index, slug: str, ordinal: int) -> None:
    index.set_setting(TIP_HIDDEN_SETTING, json.dumps({"slug": slug, "ordinal": ordinal}))
    invalidate_cache()


def unhide_tip_today(index) -> None:
    index.set_setting(TIP_HIDDEN_SETTING, "")
    invalidate_cache()


def resolve_today_tip(tz: ZoneInfo) -> tuple[dict, int]:
    """(Tipp, Kalendertag-Ordnungszahl) des heute fälligen Tipps — einzige
    Stelle, die tips.rotation_order() mit TIP_ROTATION_DAYS aufruft, damit
    "heute" überall in diesem Modul konsistent berechnet wird."""
    ordinal = datetime.now(tz).toordinal()
    return tips_mod.rotation_order(ordinal, TIP_ROTATION_DAYS)[0], ordinal


def _current_tip_notice(index, tz: ZoneInfo) -> dict | None:
    """Der heute fällige Tipp — None, wenn Tipps global deaktiviert sind oder
    genau dieser Tipp für heute ausgeblendet wurde (siehe hide_tip_today()).
    Bewusst KEIN automatischer Ersatz aus der Rotation mehr, wenn ausgeblendet
    — das war das vorherige Verhalten (Stummschalt-System, "erster nicht
    stummgeschaltete Tipp"), fühlte sich aber wie ein Sprung in der Rotation
    an statt wie ein einfaches "heute übersprungen". Mit täglicher Rotation
    kommt ohnehin morgen ein anderer Tipp fällig."""
    if not tips_enabled(index):
        return None
    tip, ordinal = resolve_today_tip(tz)
    if is_tip_hidden_today(index, tip["slug"], ordinal):
        return None
    return {
        "id": f"tips.{tip['slug']}",
        "severity": "info",
        "title": tr(tip["title"]),
        "detail": tr(tip["detail"]),
        "meta": tr(tip["meta"]),
        "link": tip.get("link"),
        # Eigenes Ausblenden statt des allgemeinen Stummschalt-Systems (siehe
        # hide_tip_today/_settings_tips_form.html) — taucht deshalb auch nicht
        # in Einstellungen → Meldungen → Stummgeschaltet auf, das ist nur für
        # das allgemeine System mit seinen Dauer-Presets gedacht.
        "mutable": False,
    }


def list_tips_with_status(index, tz: ZoneInfo) -> list[dict]:
    """Für den "Alle Tipps"-Dialog (Einstellungen → Meldungen) — jeder Tipp
    mit Kennzeichnung, ob er heute fällig ist und ob er (falls ja) gerade
    ausgeblendet ist. Nur der heute fällige Tipp lässt sich aus-/einblenden,
    siehe _current_tip_notice()."""
    today_tip, ordinal = resolve_today_tip(tz)
    hidden_today = is_tip_hidden_today(index, today_tip["slug"], ordinal)
    return [
        {
            **tip,
            "title": tr(tip["title"]),
            "detail": tr(tip["detail"]),
            "meta": tr(tip["meta"]),
            "is_today": tip["slug"] == today_tip["slug"],
            "hidden_today": tip["slug"] == today_tip["slug"] and hidden_today,
        }
        for tip in tips_mod.TIPS
    ]


def _load_mutes(index) -> dict:
    raw = index.get_setting(NOTICE_MUTES_SETTING, "{}")
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _save_mutes(index, mutes: dict) -> None:
    index.set_setting(NOTICE_MUTES_SETTING, json.dumps(mutes, ensure_ascii=False))
    invalidate_cache()


def _is_muted(notice: dict, mute_entry: dict | None, now: float) -> bool:
    if not mute_entry:
        return False
    until = mute_entry.get("until")
    if until is not None and until < now:
        return False
    # Fingerprint: nur stumm, solange sich der Inhalt seit dem Stummschalten
    # nicht geändert hat — sonst könnte eine später deutlich verschärfte
    # Bedingung hinter einer alten Stummschaltung verschwinden.
    # Meldungen, deren Text ständig wechselnde Zahlen trägt, geben stattdessen
    # einen festen "mute_fingerprint" an — sonst käme eine „dauerhaft“
    # ausgeblendete Meldung bei jeder neuen Zahl wieder. Ältere Einträge ohne
    # gespeicherten Fingerprint gelten dabei als passend.
    if "mute_fingerprint" in notice:
        return mute_entry.get("fingerprint", notice["mute_fingerprint"]) == notice["mute_fingerprint"]
    snapshot = mute_entry.get("detail_snapshot")
    if snapshot is None or snapshot == notice["detail"]:
        return True
    # Der gespeicherte Text steht in der Sprache, in der stummgeschaltet wurde; /api/notices baut ihn in der Sprache
    # der Anfrage (die Integration schickt oft keine). Ein Textvergleich ließ die Meldung dort aktiv (Code-Review B-M7).
    # Verglichen wird deshalb, was sich zwischen Sprachen nicht ändert: Zahlen und Kennungen.
    return _neutral_signature(snapshot) == _neutral_signature(notice["detail"])


_NEUTRAL_TOKEN = re.compile(r"\d[\d.,]*|[A-Za-z0-9]+(?:[._][A-Za-z0-9]+)+")


def _neutral_signature(text: str) -> list[str]:
    """Sprachneutraler Fingerabdruck eines Meldungstextes: Zahlen (ohne Tausender-/Dezimaltrennzeichen, denn „1,5“ und
    „1.5“ sind dieselbe Zahl) und Kennungen wie sensor.pv in Reihenfolge des Auftretens."""
    return [re.sub(r"[.,]", "", token) if token[0].isdigit() else token for token in _NEUTRAL_TOKEN.findall(text or "")]


# --------------------------------------------------------------------------
# Adapter für die Kopfleisten-Registratur (progress.py)
#
# Backup und Aufbewahrung tragen ihren Zustand in eigenen, älteren Klassen mit
# fachlichen Zusatzfeldern (job_id der Backup-Tabelle, Dateizähler) und werden
# dafür nicht umgeschrieben. Sie bekommen stattdessen hier je eine Lesefunktion,
# die daraus die Anzeigefelder macht — dieselben, die JobProgress.activity()
# liefert, damit die Kopfleiste alle Vorgänge gleich behandeln kann.
#
# Sie stehen in diesem Modul und nicht in main.py, weil sie Anzeigelogik der
# Glocke sind — und weil main.py ein Zeilenbudget hat (test_route_modules.py),
# dessen nächster planmäßiger Schnitt ausgerechnet die Hintergrundarbeit ist.
# --------------------------------------------------------------------------

def retention_activity(retention_progress) -> dict | None:
    """Aufbewahrung — ohne Zahlen.

    enforce_retention_all() arbeitet Entität für Entität ohne Zwischenstand
    nach außen; ein Balken müsste eine Gesamtzahl behaupten, die niemand kennt.
    Die Zeile in der Glocke trägt deshalb nur den Namen.

    Meldet AUCH den geplanten Lauf — gerade der ist es, den bisher niemand
    sieht, weil ihn niemand angestoßen hat.
    """
    with retention_progress.lock:
        if not retention_progress.running:
            return None
    return {"phase": tr("Aufbewahrung wird angewendet…"), "done": 0, "total": 0,
            "unit": "", "detail": "", "percent": 0}


def backup_activity(backup_progress) -> dict | None:
    """Backup — zählt Dateien, wie die Anzeige auf der Backup-Seite."""
    with backup_progress.lock:
        if not backup_progress.running:
            return None
        done, total = backup_progress.done, backup_progress.total
    return {
        "phase": tr("Backup wird erstellt…"),
        "done": min(done, total) if total else done,
        "total": total,
        "unit": "Dateien",
        "detail": "",
        "percent": int(min(done, total) / total * 100) if total else 0,
    }


def counter_value_label(value: float, row: dict) -> str:
    label = format_value(value, decimals_to_int(row.get("decimals")))
    return f"{label} {row['unit']}" if row.get("unit") else label


def counter_drop_labels(previous: float, value: float, row: dict) -> tuple[str, str]:
    """Vorwert und Wert eines Rückgangs als Text. Weichen sie nur hinter der eingestellten Stellenzahl ab
    (Shelly-Rundung um 0,001 kWh bei zwei Dezimalstellen), stünde sonst „von 1.780,66 kWh auf 1.780,66 kWh“ da:
    dann werden so viele Stellen gezeigt, bis der Unterschied sichtbar ist (höchstens sechs)."""
    decimals = decimals_to_int(row.get("decimals"))
    label = counter_value_label(previous, row), counter_value_label(value, row)
    if decimals is None or label[0] != label[1]:
        return label
    for extra in range(decimals + 1, 7):
        wider = {**row, "decimals": str(extra)}
        label = counter_value_label(previous, wider), counter_value_label(value, wider)
        if label[0] != label[1]:
            break
    return label


def counter_pattern_notice(row: dict) -> dict:
    """Ein Zähler, dessen Stand an mehreren Tagen kurz abfiel und zurückkehrte: das spricht für ein Problem
    an der Quelle (Gerät, Integration), nicht an einzelnen Werten. Ersetzt für diesen Zähler die
    Einzelmeldung (counter_decrease_notice) — zwei Meldungen zum selben Zähler wären nur Lärm."""
    name = row.get("friendly_name") or row["entity_id"]
    return {
        "id": f"housekeeping.counter_pattern.{row['entity_id']}", "severity": "warn",
        "title": tr("„{name}“ liefert wiederholt Fehlwerte", name=name),
        "detail": tr(
            "An {days} der letzten {window} Tage fiel der Zählerstand kurz ab und kehrte zurück. Das spricht für ein Problem an der Quelle (Gerät oder Integration), nicht an den einzelnen Werten. Setzt sich der Zähler planmäßig zurück, lassen sich Rückgänge in der Konfiguration erlauben.",
            days=len(row["returning_days"]), window=cleanup.COUNTER_PATTERN_DAYS,
        ),
        "meta": tr("Zählerrückgänge"), "link": f"/entities/{row['entity_id']}/cleanup",
    }


def counter_decrease_notice(rows: list[dict], tz: ZoneInfo) -> dict | None:
    """Meldung zu Zählerrückgängen der letzten 30 Tage (Schnappschuss aus
    cleanup.scan_counter_decreases). Eine einzige zählende Meldung statt je einer pro Zähler:
    bei einem betroffenen Zähler mit dem Hergang und Link auf seine Bereinigungsseite, bei
    mehreren mit Link auf die Übersicht in Housekeeping. Sie endet von selbst, sobald der
    Rückgang markiert oder entfernt ist (der Schnappschuss wird dann neu berechnet) oder
    aus dem 30-Tage-Fenster fällt."""
    if not rows:
        return None
    total = sum(row["count"] for row in rows)
    title = tr("Zählerrückgang erkannt") if total == 1 else tr("Zählerrückgänge erkannt")
    if len(rows) > 1:
        returning = sum(row["returning"] for row in rows)
        detail = tr(
            "{total} Rückgänge bei {entities} Zählern in den letzten 30 Tagen.",
            total=format_int(total), entities=format_int(len(rows)),
        )
        if returning:
            detail += " " + (
                tr("Bei einem davon kehrt der Stand zurück, das sieht nach einem Fehlwert aus.")
                if returning == 1
                else tr("Bei {count} davon kehrt der Stand zurück, das sieht nach Fehlwerten aus.", count=format_int(returning))
            )
        return {
            "id": "housekeeping.counter_decreases", "severity": "warn", "title": title, "detail": detail,
            "meta": tr("Zählerrückgänge"), "link": "/housekeeping#zaehlerrueckgaenge",
        }
    row = rows[0]
    name = row.get("friendly_name") or row["entity_id"]
    last = row["last"]
    when = format_day_month_timestamp(last["ts"], tz)
    if row["count"] > 1:
        detail = tr(
            "Bei „{name}“ gab es {count} Zählerrückgänge in den letzten 30 Tagen, zuletzt am {when}.",
            name=name, count=format_int(row["count"]), when=when,
        )
    else:
        previous_label, value_label = counter_drop_labels(last["previous"], last["value"], row)
        detail = tr(
            "Bei „{name}“ fiel der Zählerstand am {when} von {previous} auf {value}.",
            name=name, when=when, previous=previous_label, value=value_label,
        )
        if last["returns"]:
            detail += " " + tr(
                "Danach stieg er wieder auf {recovered}. Wahrscheinlich ein Fehlwert.",
                recovered=counter_value_label(last["recovered_value"], row),
            )
        elif last.get("level_before") is not None:
            detail += " " + (
                tr("Die Werte davor waren vermutlich eine Spitze, dieser Wert ist der gute.")
                if (last.get("spike_count") or 1) > 1
                else tr("Der Wert davor war vermutlich eine Spitze, dieser Wert ist der gute.")
            )
        elif last.get("high_since") is not None and last["returns"] is not True:
            detail += " " + tr("Der Stand lag davor länger zu hoch, vermutlich waren die Werte davor falsch.")
        elif last["returns"] is False:
            detail += " " + tr("Er blieb danach niedrig, vermutlich ein Reset oder Zählertausch.")
    return {
        "id": "housekeeping.counter_decreases", "severity": "warn", "title": title, "detail": detail,
        "meta": tr("Zählerrückgänge"), "link": f"/entities/{row['entity_id']}/cleanup",
    }


def pending_purge_for(entity, purge_rows: list[dict]) -> dict | None:
    """Banner auf der Verlaufsseite: zur Löschung markierte, noch nicht endgültig
    entfernte Werte. Die Anzahl kommt aus entities.deleted_count und ist damit
    sofort nach dem Markieren da; ob archivierte Monate betroffen sind (nur dann
    enthalten Tages-/Monats-/Jahreswerte die Werte noch), weiß nur die
    zwischengespeicherte Bereinigungsvorschau und fehlt bis zu deren nächster
    Aktualisierung — der Banner nennt den Zusatz dann einfach noch nicht."""
    count = int(entity["deleted_count"] or 0)
    if not count:
        return None
    row = next((r for r in purge_rows if r.get("entity_id") == entity["entity_id"]), None)
    return {"count": count, "archive": bool(row and row.get("archive_rows"))}


def collect_notices(
    index,
    index_path: Path,
    tz: ZoneInfo,
    purge_totals: dict,
    storage_reconcile: dict | None,
    stale_entity_count: int,
    scheduler_last_tick: float,
    reconcile_last_tick: float,
    reconcile_in_progress: bool,
    host_disk_usage: dict | None = None,
    backup_worker_last_tick: float | None = None,
    backup_worker_in_progress: bool = False,
    demo_dir_info: dict | None = None,
    coordinator_busy_events: int = 0,
    duplicate_ratio_events: int = 0,
    purge_rows: list[dict] | None = None,
    include_muted: bool = False,
) -> list[dict]:
    """Für die Anzeige in der Topnav — build_notices() abzüglich aktuell
    gültiger Stummschaltungen (beim Tipp bereits durch _current_tip_notice
    vorgefiltert, dieser Schritt betrifft ihn also nie doppelt).

    include_muted=True liefert auch die stummgeschalteten: Die Route zum Stummschalten schlägt die Meldung darin nach
    (eine schon stumme lässt sich so neu terminieren)."""
    mutes = {} if include_muted else _load_mutes(index)
    now = time.time()
    return [
        notice for notice in build_notices(
            index, index_path, tz, purge_totals, storage_reconcile, stale_entity_count,
            scheduler_last_tick, reconcile_last_tick, reconcile_in_progress, host_disk_usage,
            backup_worker_last_tick, backup_worker_in_progress, demo_dir_info,
            coordinator_busy_events=coordinator_busy_events,
            duplicate_ratio_events=duplicate_ratio_events,
            purge_rows=purge_rows,
        )
        if not _is_muted(notice, mutes.get(notice["id"]), now)
    ]


def latest_backup_info(index) -> dict | None:
    """Letztes ERFOLGREICHES Backup für /api/notices ("latest_backup"), die
    Grundlage für sensor.zeitarchiv_latest_backup in der HA-Integration und
    das Blueprint blueprints/automation/zeitarchiv/backup_upload.yaml dort.
    Bewusst getrennt von der "Backup fehlgeschlagen"-Meldung in
    build_notices(): die braucht den letzten Lauf überhaupt (für eine
    Warnung), diese hier den letzten erfolgreichen (für eine kopierbare
    Datei)."""
    job = index.get_last_successful_backup_job()
    if job is None:
        return None
    info = {
        "filename": job["filename"],
        "size_bytes": job["size_bytes"],
        "finished_at": job["finished_at"],
    }
    if job["external_status"] is not None:
        # Rein additiv: ältere Integrationen ignorieren das Feld.
        info["external"] = {
            "status": job["external_status"],
            "target": job["external_target"],
            "finished_at": job["external_finished_at"],
        }
    return info


def mute_notice(
    index, notice_id: str, title: str, detail: str, meta: str, until: float | None = None,
    fingerprint: str | None = None,
) -> None:
    mutes = _load_mutes(index)
    mutes[notice_id] = {
        "title": title,
        "detail_snapshot": detail,
        "meta": meta,
        "muted_at": time.time(),
        "until": until,
    }
    if fingerprint is not None:
        mutes[notice_id]["fingerprint"] = fingerprint
    _save_mutes(index, mutes)


def unmute_notice(index, notice_id: str) -> None:
    mutes = _load_mutes(index)
    if mutes.pop(notice_id, None) is not None:
        _save_mutes(index, mutes)


def list_muted_notices(index) -> list[dict]:
    """Für Einstellungen → Meldungen — zeigt gespeicherte Stummschaltungen
    unabhängig davon, ob die zugehörige Meldung gerade noch aktiv wäre
    (deshalb eine eigene title/detail/meta-Kopie beim Stummschalten, statt
    auf die aktuell aktive Liste angewiesen zu sein)."""
    mutes = _load_mutes(index)
    entries = [
        {
            "id": notice_id,
            "title": entry.get("title", notice_id),
            "detail": entry.get("detail_snapshot", ""),
            "meta": entry.get("meta", ""),
            "muted_at": entry.get("muted_at"),
            "until": entry.get("until"),
        }
        for notice_id, entry in mutes.items()
    ]
    entries.sort(key=lambda e: e["muted_at"] or 0, reverse=True)
    return entries
