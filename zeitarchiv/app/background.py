"""Hintergrundarbeit: Wartungsplaner, Backup, Aufbewahrung, Speicherabgleich.

Alles, was ohne Request läuft — und deshalb bis 0.85.0 nur deshalb in main.py
stand, weil es dort beim Start eingehängt wurde.

Der Anlass für den Umzug steht in test_route_modules.py: main.py hat ein
Zeilenbudget, und dessen Kommentar benennt diese Gruppe seit dem 7. September
2026 ausdrücklich als den nächsten Schnitt — sie ist klar abgegrenzt, hängt an
keinem Request und ist von den Routen nur über eine Handvoll Aufrufe erreichbar.
Sie umfasste zuletzt 570 Zeilen, also 10 % der Datei.

Der zweite, konkrete Anlass: Die Kopfleiste zeigt seit 0.85.0 laufende
Vorgänge an (siehe progress.py und _activity_block.html). Fünf Vorgänge fehlen
dort noch — Speicherabgleich, Stunden-Rollup-Backfill, Rotation,
Rollup-Neuaufbau bei Typwechsel — und sie sitzen alle in genau diesem Modul.
Jede Anmeldung hätte main.py weiter wachsen lassen.

Aufbau nach dem Muster der übrigen ausgelagerten Bereiche (api_routes.py,
import_routes.py, housekeeping_routes.py): eine eingefrorene
Abhängigkeiten-Datenklasse und ein Dienst, der sie bekommt. Der Unterschied zu
jenen: Dieser Dienst hält Zustand — Threads, Lebenszeichen, Zwischenspeicher.
Genau der lag vorher als Modul-Globale in main.py und musste dort mit `global`
neu gebunden werden; als Instanzattribut sehen alle Leser über die Instanz
automatisch den aktuellen Wert, ohne dass es dafür Getter braucht.

Der Umzug selbst war rein mechanisch: jeder Modul-Globale X wurde zu self.X,
danach ein zweiter Durchlauf für sprechendere Attributnamen. Beide Schritte
wurden rückwärts gegen das Original geprüft, damit kein Kommentar und keine
Zeile Logik unbemerkt verloren geht.
"""

from __future__ import annotations

import contextlib
import json
import logging
import secrets
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .error_text import user_message
from .i18n import N_, tr
from .logging_setup import log_rate_limited
from . import cleanup_stats, counter_auto, duplicates_auto, heartbeat_auto, incidents
from . import demo_mode
from . import ha_integration
from . import notices as notices_mod
from . import supervisor_stats
from . import version_check
from .backup_scheduler import next_scheduled_run
from .formatting import (
    DEFAULT_COMPACT_AUTO_ENABLED,
    DEFAULT_COMPACT_MIN_AGE_MONTHS,
    DEFAULT_PURGE_AUTO_ENABLED,
    DEFAULT_PURGE_MIN_AGE_DAYS,
)
from .energiedashboard_routes import (
    process_pending_hourly_backfill,
    refresh_heatmap_weekday_cache_if_stale,
    sync_hourly_rollup_flags_for_current_config,
)
from .progress import JobBusy, JobProgress
from .switch_count_routes import process_pending_backfill as process_pending_switch_count_backfill
from .route_support import STORAGE_LOCKED_TIMEOUT_SECONDS, dir_size
from .storage import backup, backup_external, boundary_backfill, cleanup, duration_backfill, hotbuffer, reconcile, rollup
from .storage import resolution as resolution_mod
from .storage import restore_selective
from .storage import rotate as rotate_mod
from .storage import retention as retention_mod
from .storage import timing, write_priority
from .storage.coordinator import StorageCoordinator
from .storage.index import Index, resolution_seconds
from .storage.ingestion import IngestEvent

logger = logging.getLogger(__name__)

#: Zwischenspeicher-Schlüssel und Höchstalter der beiden teuren Vorschauen.
#: Modulweit statt am Dienst: Es sind Konstanten, keine Zustände.
PURGE_PREVIEW_SETTING = "purge_preview_snapshot"
PURGE_PREVIEW_MAX_AGE_SECONDS = 3600
RETENTION_OVERVIEW_SETTING = "retention_overview_snapshot"
RETENTION_OVERVIEW_MAX_AGE_SECONDS = 3600


class _RetentionProgress:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.job_id: int | None = None


class _BackupProgress:
    """Geteilter Fortschritts-Status für das Erstellen eines Backup-ZIPs im
    Hintergrund-Thread (eigene Seite "Backup") — dasselbe Muster wie beim
    Symcon-Import (_UploadProgress/_ImportProgress, Konzept Abschnitt 04):
    /backup/progress wird per htmx-Self-Polling (hx-trigger="every 500ms")
    abgefragt, damit ein großes Archiv den Server nicht für die volle Dauer
    eines einzelnen Requests blockiert."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.done = 0
        self.total = 0
        self.job_id: int | None = None
        # Bleibt nach dem Ende stehen (job_id wird zurückgesetzt): damit kann der Aufrufer
        # eines Vorab-Backups (Zurücksetzen) das Ergebnis GENAU seines Laufs nachschlagen.
        self.last_job_id: int | None = None
        self.error: str | None = None

    def snapshot(self) -> dict:
        """Nur die Zahlen für den Fortschrittsbalken (running, done, total, percent), unter der Sperre gelesen."""
        with self.lock:
            done, total = self.done, self.total
            return {
                "running": self.running, "done": done, "total": total,
                "percent": int(done / total * 100) if total else 0,
            }

@dataclass(frozen=True)
class BackgroundDependencies:
    """Was die Hintergrundarbeit von außen braucht — Daten oben, Funktionen
    darunter, wie in den übrigen Bereichsmodulen."""

    data_dir: Path
    tz: ZoneInfo
    index: Index
    coordinator: StorageCoordinator
    # Demo-Modus (DEMO_MODUS_PLAN.md): base_dir ist IMMER die rohe
    # ZEITARCHIV_DATA_DIR, unabhängig vom aktuellen Modus (siehe
    # housekeeping_routes.HousekeepingDependencies für dieselbe
    # Unterscheidung und ihre Begründung).
    base_dir: Path
    demo_mode_active: bool
    backups_dir: Path
    symcon_import_dir: Path
    csv_import_dir: Path
    backup_default_time: str
    backup_default_weekday: int
    retention_default_time: str
    retention_default_weekday: int
    #: Zählt Entitäten mit einem abgeschlossenen Monat im Hot Buffer. Bleibt in
    #: main.py, weil es auch der Request-Pfad live aufruft (Housekeeping-Seite).
    count_stale_entities: Callable[[], int]
    #: Schreibpfad der Aufnahme für das nachgeschriebene Lebenszeichen (heartbeat_auto.py). Als Funktion, weil der
    #: Dienst in main.py früher gebaut wird als die Aufnahme.
    ingest: Callable[[IngestEvent], str] | None = None


class BackgroundService:
    """Wartungsplaner, Backup-, Retention- und Abgleich-Läufe samt ihrem Zustand."""

    # Mindestabstand zwischen zwei Kurzzeilen eines dauerhaft scheiternden Wartungsschritts.
    _STEP_FAILURE_LOG_INTERVAL_SECONDS = 3600
    # Ab dieser Dauer meldet ein Wartungsschritt sich im Protokoll (im Normalbetrieb dauern sie Millisekunden);
    # je Schritt höchstens alle 5 Minuten, damit ein dauerhaft langsamer Schritt das Log nicht füllt.
    _STEP_SLOW_SECONDS = 5.0
    _STEP_SLOW_LOG_INTERVAL_SECONDS = 300.0
    # Je Entität in der Ausreißer-Messung: nennt Entität und Zeilenzahl, die der Schritt-Eintrag nicht kennt.
    _OUTLIER_RATE_ENTITY_SLOW_SECONDS = 3.0

    def __init__(self, deps: BackgroundDependencies) -> None:
        self.deps = deps
        # Abhängigkeiten flach am Dienst, nicht über self.deps.x: Der Code
        # darunter stammt unverändert aus main.py, wo dieselben Namen
        # Modul-Globale waren. Eine Ebene weniger hält den Umzug lesbar und
        # war beim Prüfen die Voraussetzung dafür, ihn umkehrbar zu machen.
        self.data_dir = deps.data_dir
        self.tz = deps.tz
        self.index = deps.index
        self.coordinator = deps.coordinator
        # Sicherheitsnetz für die Standard-Live-Auflösung (resolution.py) —
        # rein in-memory, kein Settings-Wert: geht beim Neustart auf 0
        # zurück, was höchstens einen zusätzlichen Lauf beim nächsten Tick
        # bedeutet, keinen verlorenen.
        self._resolution_flush_last_run = 0.0
        self._rotation_last_run = 0.0
        self._rotation_last_month = ""
        self._compact_last_run = 0.0
        self._purge_last_run = 0.0
        self._backup_prune_last_run = 0.0
        self.base_dir = deps.base_dir
        self.demo_mode_active = deps.demo_mode_active
        self._ingest = deps.ingest
        self._heartbeat_last_run = 0.0
        self.backups_dir = deps.backups_dir
        self.symcon_import_dir = deps.symcon_import_dir
        self.csv_import_dir = deps.csv_import_dir
        self.backup_default_time = deps.backup_default_time
        self.backup_default_weekday = deps.backup_default_weekday
        self.retention_default_time = deps.retention_default_time
        self.retention_default_weekday = deps.retention_default_weekday
        self.count_stale_entities = deps.count_stale_entities

        # Wird von main.py nachgereicht: Der Dienst muss vor dem
        # Energiedashboard existieren, weil der Speicherabgleich beim Start
        # früher läuft als dessen Aufbau. Der Wartungsplaner startet erst
        # danach und findet ihn dann vor.
        self.energiedashboard_service: object | None = None
        #: Setzt main.py beim Start: True nach einer Wiederherstellung oder
        #: einem unsauberen Herunterfahren — dann läuft der Abgleich synchron
        #: vor dem ersten Request statt im Hintergrund.
        self.requires_synchronous_reconciliation = False

        # --- Zustand, vorher Modul-Globale in main.py ---------------------
        self.retention_progress = _RetentionProgress()
        self.backup_progress = _BackupProgress()
        #: Der Startabgleich läuft über ALLE Entitäten und ist auf einem großen
        #: Bestand der längste Vorgang überhaupt — dabei nimmt er reihum jede
        #: Entitätssperre und bremst so die frisch angelaufene Aufnahme. Ohne
        #: Eintrag in der Kopfleiste sähe das nach einem grundlos zähen Server
        #: kurz nach dem Start aus.
        self.reconcile_progress = JobProgress(
            "storage-reconcile", unit=N_("Entitäten"), label=N_("Speicherabgleich")
        )
        self.storage_reconcile_last: dict | None = None
        self._storage_reconcile_thread: threading.Thread | None = None
        self._storage_reconcile_stop = threading.Event()
        self._storage_reconcile_completed = False
        self._maintenance_scheduler_stop = threading.Event()
        # Fehlerzustand je Wartungsschritt für die Log-Drosselung (_note_step_failure);
        # nur vom Planer-Thread berührt.
        self._step_failures: dict[str, dict] = {}
        self._maintenance_scheduler_thread: threading.Thread | None = None

        # Vom Wartungsplaner (alle 30s) gepflegter Zwischenstand für die Meldungen
        # (housekeeping.rotation_pending). count_stale_entities() nahm früher die
        # Sperren ALLER Entitäten und listet weiterhin das ganze hot-Verzeichnis. Als Teil von _notices_context() lief das bisher bei JEDER
        # Template-Antwort, auch bei jedem htmx-Such-Fragment pro Tastendruck — in
        # Produktion mit laufender Ingestion (die dieselben Sperren je Entität hält)
        # der Grund für sekundenlange Hänger beim Filtern der Entitätenliste. Nur
        # _settings_rotation_context() (Housekeeping → Rotation, bewusster
        # Seitenaufruf) zählt weiterhin live.
        self.stale_entity_count_cached = 0

        # Für housekeeping.host_disk_space_low (notices.py) — Host-Speicherplatz statt
        # Zeitarchivs eigener interner Aufschlüsselung. Wie stale_entity_count_cached
        # im Wartungsplaner statt pro Request aktualisiert; shutil.disk_usage() selbst
        # ist zwar günstig genug für den Request-Pfad (siehe index_optimization.py),
        # aber _notices_context() läuft bei JEDER Template-Antwort (siehe deren
        # Docstring) — ein Syscall weniger pro Seitenaufruf ist der einfachere Weg,
        # konsistent mit dem Rest dieser Cache-Gruppe zu bleiben.
        self.host_disk_usage_cached: dict | None = None

        # Demo-Modus (DEMO_MODUS_PLAN.md, Abschnitt "Notify-Meldung"/"Belegter
        # Platz"): nur relevant, wenn DIESE Instanz NICHT im Demo-Modus läuft
        # (siehe demo_mode.py-Moduldoc, warum dafür nie Index() geöffnet
        # wird) — anders als host_disk_usage_cached (shutil.disk_usage, jeden
        # Tick) deshalb mit eigenem, selteneren Auffrisch-Takt (siehe
        # _refresh_demo_dir_info_if_stale): ein Verzeichnis-Walk ist teurer
        # als ein einzelner Syscall.
        self.demo_dir_info_cached: dict | None = None
        self._demo_dir_info_last_refresh = 0.0

        # Für die "Größe"-Kachel der Übersichtsseite (entities_view): die zeigte
        # bisher nur index.get_overview()["total_size_bytes"], also allein das
        # Archiv — Rollups und Hot Buffer trägt der Index nicht mit (siehe
        # _storage_breakdown()-Docstring, ROADMAP.md ZP-011). Anders als beim
        # Archiv bliebe für die Summe nur ein echter Verzeichnis-Walk übrig, und
        # die Übersicht ist — anders als der seltene Diagnose-Download, für den
        # ZP-011 einen Walk noch hinnahm — die Standard-Startseite. Deshalb wie
        # demo_dir_info_cached: im Wartungsplaner vorgerechnet statt pro
        # Seitenaufruf, hier mit stündlichem statt 5-minütigem Takt (Nutzerwunsch
        # 2026-09-22 — die Kachel muss nicht sekundengenau sein).
        self.rollup_hot_size_cached = 0
        # Dieselben beiden Walks getrennt gehalten: die Speicheraufschlüsselung
        # der Statistik-Seite zeigt Rollups und Hot Buffer als eigene Zeilen und
        # liest sie von hier, statt bei jedem Aufruf selbst zu walken
        # (rollup/ hatte auf der Testinstanz 9.638 Dateien, ~490 ms kalt).
        self.rollup_size_cached = 0
        self.hot_size_cached = 0
        self._rollup_hot_size_last_refresh = 0.0

        # Zeitpunkt des letzten (versuchten) Wartungsplaner-Durchlaufs — unabhängig
        # davon, ob er erfolgreich war (siehe try/except in
        # _maintenance_scheduler_loop()). Erkennt einen Thread, der ganz aufgehört
        # hat zu ticken (z. B. eine Endlosschleife oder ein blockierender Aufruf ohne
        # eigenes Timeout), nicht nur einzelne fehlgeschlagene Durchläufe — die
        # werden schon geloggt. Initial auf den Startzeitpunkt gesetzt, damit vor dem
        # ersten Tick keine falsche "seit 1970 kein Tick"-Meldung entsteht.
        self.last_scheduler_tick = time.time()

        # Analog zu last_scheduler_tick, aber pro geprüfter Entität statt pro
        # Schleifendurchlauf aktualisiert — der Hintergrundabgleich hat keinen festen
        # Takt wie der Wartungsplaner (Laufzeit hängt von der Datenmenge je Entität
        # ab), ein Deadlock am selben Index-Lock (siehe 0.76.0-Fund in
        # Index.get_or_create_entity()) würde ihn aber genauso unsichtbar hängen
        # lassen. Initial auf den Startzeitpunkt gesetzt, siehe oben.
        self.last_reconcile_tick = time.time()

        # Lebenszeichen des Backup-Hintergrund-Threads — analog zu
        # last_reconcile_tick, aber für create_source_snapshot()/create_backup():
        # dieser Thread läuft IMMER losgelöst vom Wartungsplaner (auch bei geplanten
        # Backups), ein Hang an einem Entitäts-Lock bliebe also vom
        # Scheduler-Heartbeat unentdeckt. Nur relevant, während
        # backup_progress.running True ist (siehe notices.py).
        self.last_backup_worker_tick = time.time()
        self._external_retry_lock = threading.Lock()

    def run_storage_reconciliation(self,
        *, entity_ids: list[str] | None = None, repair: bool, per_entity: bool = False,
    ) -> dict:
        """Indexabgleich. Ohne ``per_entity`` bereits durch den Aufrufer koordiniert (Housekeeping, Start).

        Mit ``per_entity=True`` sperrt die Funktion selbst eine Entität nach der anderen und liefert einen
        zusammengefassten Bericht; der Aufrufer darf dann KEINE Sperre halten. So bleibt nach einem Import nur
        die gerade geprüfte Entität kurz für ``/api/write`` gesperrt, statt dass ein globales ``exclusive()`` den
        ganzen Abgleich lang alles anhält (Code-Review D-M11); dasselbe Muster wie beim Hintergrundabgleich."""
        if per_entity and entity_ids is not None:
            reports = []
            for entity_id in sorted(set(entity_ids)):
                with self.coordinator.entity(entity_id):
                    reports.append(reconcile.audit_storage_metadata(
                        self.data_dir, self.index, self.tz, entity_ids=[entity_id], repair=repair
                    ))
            report = {
                "checked_at": time.time(),
                "entities_checked": sum(item["entities_checked"] for item in reports),
                "mismatches": [row for item in reports for row in item["mismatches"]],
                "errors": [row for item in reports for row in item["errors"]],
                "corrupted": [row for item in reports for row in item["corrupted"]],
                "repaired": any(item["repaired"] for item in reports),
            }
        else:
            report = reconcile.audit_storage_metadata(
                self.data_dir, self.index, self.tz, entity_ids=entity_ids, repair=repair
            )
        self.storage_reconcile_last = report
        if report["mismatches"]:
            logger.warning(
                "Speicherindex %s · event=storage_reconcile_completed mismatches=%d errors=%d",
                "repariert" if report["repaired"] else "geprüft",
                len(report["mismatches"]),
                len(report["errors"]),
            )
        elif report["errors"]:
            logger.error(
                "Speicherindex-Prüfung beendet · event=storage_reconcile_failed errors=%d",
                len(report["errors"]),
            )
        else:
            logger.info(
                "Speicherindex konsistent · event=storage_reconcile_completed entities=%d",
                report["entities_checked"],
            )
        if report["corrupted"]:
            logger.warning(
                "Beschädigte Hot-Buffer-Zeilen beim Abgleich übersprungen · "
                "event=storage_reconcile_corrupt_lines entities=%d lines=%d",
                len(report["corrupted"]),
                sum(entity["corrupt_line_count"] for entity in report["corrupted"]),
            )
        return report

    def reconcile_in_progress(self) -> bool:
        """True nur, während der Hintergrund-Thread tatsächlich noch laufen
        sollte. Im synchronen Modus (self.requires_synchronous_reconciliation) wird
        er nie gestartet — dann bliebe self._storage_reconcile_completed sonst
        dauerhaft False und eine Stall-Meldung würde fälschlich für immer aktiv
        bleiben, obwohl der Abgleich längst (synchron, vor dem ersten Request)
        passiert ist."""
        return self._storage_reconcile_thread is not None and not self._storage_reconcile_completed

    def begin_retention_job(self, trigger: str, scheduled_for: float | None = None) -> int | None:
        with self.retention_progress.lock:
            if self.retention_progress.running:
                if trigger == "scheduled":
                    skipped_id = self.index.create_retention_job(trigger, scheduled_for)
                    self.index.update_retention_job(
                        skipped_id,
                        status="skipped",
                        finished_at=time.time(),
                        error=tr("Übersprungen, weil bereits ein Retention-Lauf aktiv ist"),
                    )
                return None
            job_id = self.index.create_retention_job(trigger, scheduled_for)
            self.retention_progress.running = True
            self.retention_progress.job_id = job_id
            return job_id

    def finish_retention_job(self, job_id: int, *, now: datetime | None = None) -> dict:
        started_at = time.time()
        try:
            # Im try: Wirft schon dieser erste Indexzugriff (IndexBusy bei VACUUM), muss das finally den Merker
            # „läuft“ zurücksetzen; sonst blieb jeder weitere Lauf bis zum Neustart „übersprungen“ (Code-Review S6).
            self.index.update_retention_job(job_id, status="running", started_at=started_at)
            logger.info("Retention gestartet · event=retention_started job_id=%d", job_id)
            with self.coordinator.exclusive():
                totals = retention_mod.enforce_retention_all(self.data_dir, self.index, self.tz, now=now)
            finished_at = time.time()
            self.index.update_retention_job(
                job_id,
                status="success",
                finished_at=finished_at,
                rows_deleted=totals["rows_deleted"],
                bytes_freed=totals["bytes_freed"],
                months_deleted=totals["months_deleted"],
                entities_affected=totals["entities_affected"],
            )
            self.index.set_setting("retention_enforcement_last_run", str(finished_at))
            self.index.set_setting("retention_last_success", str(finished_at))
            try:
                self.refresh_retention_overview_if_stale(force=True)
            except Exception:
                # Die Löschung war erfolgreich; ein Fehler der rein informativen
                # Folgevorschau darf den Job nicht nachträglich als Fehler markieren.
                logger.exception(
                    "Retention-Übersicht konnte nicht aktualisiert werden · "
                    "event=retention_followup_failed job_id=%d",
                    job_id,
                )
            logger.info(
                "Retention erfolgreich · event=retention_completed job_id=%d rows_deleted=%d "
                "months_deleted=%d bytes_freed=%d duration_s=%.1f",
                job_id,
                totals["rows_deleted"],
                totals["months_deleted"],
                totals["bytes_freed"],
                max(0.0, finished_at - started_at),
            )
            return {"status": "success", "totals": totals}
        except Exception as exc:
            logger.exception(
                "Retention fehlgeschlagen · event=retention_failed job_id=%d phase=enforce",
                job_id,
            )
            finished_at = time.time()
            error = user_message(exc)
            self.index.update_retention_job(
                job_id,
                status="failed",
                finished_at=finished_at,
                error=error,
            )
            self.index.set_setting("retention_last_failure", str(finished_at))
            return {"status": "failed", "error": error}
        finally:
            with self.retention_progress.lock:
                self.retention_progress.running = False
                self.retention_progress.job_id = None

    def _run_retention_background(self, *, scheduled_for: float | None = None) -> bool:
        job_id = self.begin_retention_job("scheduled", scheduled_for)
        if job_id is None:
            return False
        threading.Thread(
            target=self.finish_retention_job,
            args=(job_id,),
            name="zeitarchiv-retention",
            daemon=True,
        ).start()
        return True

    def set_next_retention_run(self, now: datetime) -> float | None:
        schedule = self.index.get_setting("retention_enforcement", "off")
        if schedule not in ("daily", "weekly"):
            schedule = "off"
        weekday = int(self.index.get_setting("retention_enforcement_weekday", str(self.retention_default_weekday)))
        next_run = next_scheduled_run(
            now,
            schedule,
            self.index.get_setting("retention_enforcement_time", self.retention_default_time),
            weekday,
        )
        self.index.set_setting("retention_enforcement_next_run", "" if next_run is None else str(next_run.timestamp()))
        return None if next_run is None else next_run.timestamp()

    def _run_retention_enforcement_if_due(self, now: datetime) -> None:
        """Führt genau einen fälligen Lauf (täglich/wöchentlich) aus, unabhängig von Requests."""
        if self.index.get_setting("retention_enforcement", "off") not in ("daily", "weekly"):
            return
        raw_next = self.index.get_setting("retention_enforcement_next_run", "")
        try:
            next_ts = float(raw_next) if raw_next else self.set_next_retention_run(now)
        except (TypeError, ValueError):
            next_ts = self.set_next_retention_run(now)
        if next_ts is None or now.timestamp() < next_ts:
            return
        self._run_retention_background(scheduled_for=next_ts)
        self.set_next_retention_run(now)

    def _run_demo_append_if_due(self, now: datetime) -> None:
        """Automatisches "Jetzt ergänzen" für den Demo-Modus
        (DEMO_MODUS_PLAN.md, Abschnitt "Scheduler-Intervall") — anders als
        _run_retention_enforcement_if_due() oben KEIN Kalendertermin
        (next_scheduled_run(), "einmal nachts"), sondern ein reines
        Intervall ("alle 15 Minuten"): demo_append_interval/
        demo_append_last_run leben in der Demo-Instanz-eigenen index.sqlite,
        genau wie retention_enforcement_* in der jeweils echten."""
        if not self.demo_mode_active:
            return
        interval = demo_mode.DEMO_APPEND_INTERVAL_SECONDS.get(
            self.index.get_setting("demo_append_interval", "off")
        )
        if interval is None:
            return
        last_run_raw = self.index.get_setting("demo_append_last_run", "")
        try:
            last_run = float(last_run_raw) if last_run_raw else 0.0
        except (TypeError, ValueError):
            last_run = 0.0
        if now.timestamp() - last_run < interval:
            return
        try:
            demo_mode.demo_progress.start(
                demo_mode.build_demo_worker(self.data_dir, self.index, self.tz, self.coordinator, "append"),
                logger,
            )
        except JobBusy:
            # Ein manuelles "Jetzt ergänzen"/"Neu erzeugen" läuft gerade —
            # der nächste Tick (30s) versucht es erneut, kein verlorener Lauf.
            pass

    def _empty_retention_overview(self) -> dict:
        return {
            "generated_at": None,
            "totals": {
                "rows_deleted": 0,
                "bytes_freed": 0,
                "months_deleted": 0,
                "entities_affected": 0,
            },
            "groups": [],
        }

    def load_retention_overview(self) -> dict:
        raw = self.index.get_setting(RETENTION_OVERVIEW_SETTING, "")
        if not raw:
            return self._empty_retention_overview()
        try:
            value = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            return self._empty_retention_overview()
        if not isinstance(value, dict) or not isinstance(value.get("groups"), list):
            return self._empty_retention_overview()
        return value

    def refresh_retention_overview_if_stale(self, *, force: bool = False) -> dict:
        """Aktualisiert die teure Dateivorschau höchstens einmal pro Stunde."""
        current = self.load_retention_overview()
        generated_at = current.get("generated_at")
        now_ts = time.time()
        if (
            not force
            and isinstance(generated_at, (int, float))
            and now_ts - generated_at < RETENTION_OVERVIEW_MAX_AGE_SECONDS
        ):
            return current
        limited_ids = [
            entity["entity_id"]
            for entity in self.index.list_entities()
            if entity["retention"] != "unlimited"
        ]
        with self.coordinator.entities(limited_ids):
            overview = retention_mod.preview_retention_overview(self.data_dir, self.index, self.tz)
        self.index.set_setting(
            RETENTION_OVERVIEW_SETTING,
            json.dumps(overview, ensure_ascii=False, separators=(",", ":")),
        )
        logger.debug(
            "Retention-Übersicht aktualisiert · fällige Zeilen=%d · Entitäten=%d",
            overview["totals"]["rows_deleted"],
            overview["totals"]["entities_affected"],
        )
        return overview

    def invalidate_retention_overview(self) -> None:
        self.index.set_setting(RETENTION_OVERVIEW_SETTING, "")

    def _refresh_stale_entity_count(self) -> None:
        self.stale_entity_count_cached = self.count_stale_entities()

    def _refresh_host_disk_usage(self) -> None:
        usage = shutil.disk_usage(self.data_dir)
        self.host_disk_usage_cached = {"free": usage.free, "total": usage.total}

    #: Anders als host_disk_usage_cached (ein einzelner Syscall, jeden Tick):
    #: demo_mode.demo_dir_info() geht rekursiv über <BASE_DIR>/demo — bei
    #: vielen Dateien spürbar teurer, deshalb höchstens alle 5 Minuten statt
    #: jede 30s.
    _DEMO_DIR_INFO_MAX_AGE_SECONDS = 300

    def _refresh_demo_dir_info_if_stale(self, *, force: bool = False) -> None:
        """Nur relevant, wenn DIESE Instanz NICHT im Demo-Modus läuft (siehe
        demo_mode.py-Moduldoc) — sonst bleibt demo_dir_info_cached auf dem
        Stand von vor dem Umschalten stehen, was aber niemand liest: die
        Einstellungen-Seite fragt im Demo-Modus stattdessen live
        index.get_overview() ab (Zustand "aktiv", siehe
        housekeeping_routes.demo_data_context())."""
        if self.demo_mode_active:
            return
        now = time.time()
        if not force and now - self._demo_dir_info_last_refresh < self._DEMO_DIR_INFO_MAX_AGE_SECONDS:
            return
        self.demo_dir_info_cached = demo_mode.demo_dir_info(self.base_dir)
        self._demo_dir_info_last_refresh = now

    #: Wie _DEMO_DIR_INFO_MAX_AGE_SECONDS ein echter Verzeichnis-Walk (zwei,
    #: für rollup/ und hot/), aber seltener als jene 5 Minuten: die Kachel, die
    #: diesen Wert zeigt, verträgt eine stündliche statt minütliche Auflösung.
    _ROLLUP_HOT_SIZE_MAX_AGE_SECONDS = 3600

    def _refresh_rollup_hot_size_if_stale(self, *, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._rollup_hot_size_last_refresh < self._ROLLUP_HOT_SIZE_MAX_AGE_SECONDS:
            return
        self.rollup_size_cached = dir_size(self.data_dir / "rollup")
        self.hot_size_cached = dir_size(self.data_dir / "hot")
        self.rollup_hot_size_cached = self.rollup_size_cached + self.hot_size_cached
        self._rollup_hot_size_last_refresh = now

    def cached_rollup_hot_sizes(self) -> tuple[int, int]:
        """(Rollups, Hot Buffer) in Bytes aus dem stündlichen Cache. Vor dem
        ersten Lauf des Wartungsplaners (direkt nach dem Start) wird einmal
        gemessen, damit die Aufschlüsselung nicht 0 B zeigt."""
        if not self._rollup_hot_size_last_refresh:
            self._refresh_rollup_hot_size_if_stale(force=True)
        return self.rollup_size_cached, self.hot_size_cached

    def _empty_purge_preview(self) -> dict:
        return {
            "generated_at": None,
            "totals": {
                "marked_rows": 0,
                "removable_rows": 0,
                "hot_rows": 0,
                "archive_rows": 0,
                "archive_months": 0,
                "entities_affected": 0,
                "not_removable_rows": 0,
            },
            "rows": [],
        }

    def invalidate_purge_preview(self) -> None:
        """Erzwingt eine Aktualisierung der Bereinigungsvorschau beim nächsten
        Wartungsplaner-Durchlauf (binnen ~30s), NICHT synchron im aufrufenden
        Request — der Vollscan ist teuer (siehe self.refresh_purge_preview_if_stale)
        und würde sonst jeden einzelnen Markier-Klick auf der Bereinigungsseite
        spürbar verlangsamen. Nach dem Markieren neuer Datensätze zur Löschung
        aufgerufen (delete_rows, Duplikate-/Wiederholungen-Löschung), damit
        Housekeeping → Speicherplatz nicht bis zu einer Stunde lang veraltete
        Zahlen zeigt, nur weil noch niemand "Jetzt bereinigen" geklickt hat."""
        current = self.load_purge_preview()
        current["generated_at"] = 0
        self.index.set_setting(PURGE_PREVIEW_SETTING, json.dumps(current, ensure_ascii=False, separators=(",", ":")))

    def load_purge_preview(self) -> dict:
        raw = self.index.get_setting(PURGE_PREVIEW_SETTING, "")
        if not raw:
            return self._empty_purge_preview()
        try:
            value = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            return self._empty_purge_preview()
        if not isinstance(value, dict) or not isinstance(value.get("rows"), list):
            return self._empty_purge_preview()
        return value

    def refresh_purge_preview_if_stale(self, *, force: bool = False) -> dict:
        """Aktualisiert die teure Bereinigungsvorschau (liest für jede Entität mit
        markierten Löschungen die betroffenen Archiv-Parquet-Dateien) höchstens
        einmal pro Stunde — dieselbe Zwischenspeicher-Konvention wie
        self.refresh_retention_overview_if_stale(). Ohne diesen Cache lief
        preview_purge() bei JEDEM Aufruf von /settings neu; bei einer Entität mit
        sehr vielen markierten Zeilen und vielen Archiv-Monaten machte allein das
        die Einstellungen-Seite spürbar langsam (mehrere Sekunden)."""
        current = self.load_purge_preview()
        generated_at = current.get("generated_at")
        now_ts = time.time()
        if (
            not force
            and isinstance(generated_at, (int, float))
            and now_ts - generated_at < PURGE_PREVIEW_MAX_AGE_SECONDS
        ):
            return current
        entity_ids = [row["entity_id"] for row in self.index.get_deleted_points_by_entity()]
        with self.coordinator.entities(entity_ids):
            preview = cleanup.preview_purge(self.data_dir, self.index, self.tz)
        preview["generated_at"] = now_ts
        self.index.set_setting(
            PURGE_PREVIEW_SETTING,
            json.dumps(preview, ensure_ascii=False, separators=(",", ":")),
        )
        logger.debug(
            "Bereinigungsvorschau aktualisiert · entfernbare Zeilen=%d · Entitäten=%d",
            preview["totals"]["removable_rows"],
            preview["totals"]["entities_affected"],
        )
        return preview

    def run_backup(self, *, trigger: str = "manual", scheduled_for: float | None = None) -> bool:
        with self.backup_progress.lock:
            if self.backup_progress.running:
                if trigger == "scheduled":
                    skipped_id = self.index.create_backup_job(trigger, scheduled_for)
                    self.index.update_backup_job(
                        skipped_id,
                        status="skipped",
                        finished_at=time.time(),
                        error=tr("Übersprungen, weil bereits ein Backup läuft"),
                    )
                return False
            job_id = self.index.create_backup_job(trigger, scheduled_for)
            self.backup_progress.running = True
            self.backup_progress.done = 0
            self.backup_progress.total = backup.estimate_file_count(self.data_dir)
            self.backup_progress.job_id = job_id
            self.backup_progress.last_job_id = job_id
            self.backup_progress.error = None
        logger.info(
            "Backup gestartet · event=backup_started job_id=%d trigger=%s",
            job_id,
            trigger,
        )

        def on_progress(done: int, total: int) -> None:
            with self.backup_progress.lock:
                self.backup_progress.done = done
                self.backup_progress.total = total
            self.last_backup_worker_tick = time.time()

        def on_entity_snapshot_done(done: int, total: int) -> None:
            self.last_backup_worker_tick = time.time()

        def worker() -> None:
            started_at = time.time()
            self.last_backup_worker_tick = started_at
            snapshot_dir = self.backups_dir / f".backup-source-{job_id}-{secrets.token_hex(6)}"
            try:
                # Im try (Code-Review S6): ein scheiternder erster Indexzugriff darf den Merker „läuft“ nicht stehen lassen.
                self.index.update_backup_job(job_id, status="running", started_at=started_at)
                self.backups_dir.mkdir(parents=True, exist_ok=True)
                backup.cleanup_stale_source_snapshots(self.backups_dir)
                entity_ids = [row["entity_id"] for row in self.index.list_entities()]
                backup.create_source_snapshot(
                    self.data_dir,
                    snapshot_dir,
                    entity_ids,
                    self.coordinator,
                    on_entity_done=on_entity_snapshot_done,
                )
                with self.backup_progress.lock:
                    self.backup_progress.total = backup.estimate_file_count(snapshot_dir)

                dest_path = self.backups_dir / f"zeitarchiv-backup-{datetime.now(self.tz).strftime('%Y-%m-%d-%H%M%S')}.zip"
                backup.create_backup(
                    snapshot_dir,
                    dest_path,
                    on_progress=on_progress,
                    consistent_sqlite=True,
                    metadata={
                        "timezone": str(self.tz),
                        "trigger": trigger,
                        "snapshot_mode": "entity-consistent",
                    },
                )
                keep_count, keep_days = self._backup_keep_rules()
                protected = None
                if backup_external.load_config(self.index).enabled:
                    # Externes Ziel: erst übertragen, dann lokal aufräumen. Nicht
                    # übertragene Backups bleiben lokal liegen (Konzept).
                    self.index.update_backup_job(
                        job_id, filename=dest_path.name, size_bytes=dest_path.stat().st_size,
                    )
                    current_ok = self.external_transfer(dest_path.name, job_id)
                    if current_ok:
                        self._retry_pending_external(exclude=dest_path.name)
                    protected = self._unsent_backup_names()
                    if not current_ok:
                        protected.add(dest_path.name)
                cleanup_error = None
                try:
                    backup.prune_backups(self.backups_dir, keep_count, keep_days, time.time(), protected)
                except OSError as exc:
                    cleanup_error = f"Backup gültig; alte Sicherungen konnten nicht bereinigt werden: {exc}"[:2000]
                    logger.exception(
                        "Alte Backups konnten nicht bereinigt werden · "
                        "event=backup_prune_failed job_id=%d",
                        job_id,
                    )
                finished_at = time.time()
                self.index.update_backup_job(
                    job_id,
                    status="success",
                    finished_at=finished_at,
                    filename=dest_path.name,
                    size_bytes=dest_path.stat().st_size,
                    error=cleanup_error,
                )
                self.index.set_setting("backup_last_success", str(finished_at))
                logger.info(
                    "Backup erfolgreich · event=backup_completed job_id=%d file=%s "
                    "size_bytes=%d duration_s=%.1f",
                    job_id,
                    dest_path.name,
                    dest_path.stat().st_size,
                    max(0.0, finished_at - started_at),
                )
            except Exception as exc:
                logger.exception(
                    "Backup fehlgeschlagen · event=backup_failed job_id=%d",
                    job_id,
                )
                finished_at = time.time()
                error = user_message(exc)
                # Fehler ZUERST melden: wirft das Eintragen in die Datenbank (z. B. IndexBusy),
                # darf der Wartende (Vorab-Backup beim Zurücksetzen) das nicht als Erfolg lesen.
                with self.backup_progress.lock:
                    self.backup_progress.error = error
                try:
                    self.index.update_backup_job(
                        job_id,
                        status="failed",
                        finished_at=finished_at,
                        error=error,
                    )
                    self.index.set_setting("backup_last_failure", str(finished_at))
                except Exception:
                    logger.exception(
                        "Backup-Fehlschlag konnte nicht eingetragen werden · "
                        "event=backup_failure_record_failed job_id=%d",
                        job_id,
                    )
            finally:
                shutil.rmtree(snapshot_dir, ignore_errors=True)
                with self.backup_progress.lock:
                    self.backup_progress.running = False
                    self.backup_progress.job_id = None

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _backup_keep_rules(self) -> tuple[int | None, int | None]:
        keep_count_raw = self.index.get_setting("backup_keep_count", "unlimited")
        keep_days_raw = self.index.get_setting("backup_keep_days", "unlimited")
        keep_count = int(keep_count_raw) if keep_count_raw != "unlimited" else None
        return keep_count, retention_mod.RETENTION_DAYS.get(keep_days_raw)

    def _prune_backups_if_due(self, now_ts: float) -> None:
        """Wendet „Anzahl behalten“/„Max. Alter“ auch ohne neues Backup an.

        Sonst griff die Bereinigung nur direkt nach einem Backup: Wer selten
        von Hand sichert, behielt Backups weit über das eingestellte Alter
        hinaus, und eine gesenkte Anzahl wirkte erst beim nächsten Lauf.
        Höchstens stündlich (ein Verzeichnis-Listing), nur lokal — das externe
        Ziel räumt weiter nach jeder Übertragung auf, damit die Wartung nicht
        vom Netzwerkspeicher abhängt. Läuft gerade ein Backup, wartet sie; das
        Backup räumt am Ende ohnehin selbst auf."""
        if now_ts - self._backup_prune_last_run < 3600:
            return
        if self.backup_progress.running or not self.backups_dir.is_dir():
            return
        self._backup_prune_last_run = now_ts
        keep_count, keep_days = self._backup_keep_rules()
        protected = None
        if backup_external.load_config(self.index).enabled:
            protected = self._unsent_backup_names()
        removed = backup.prune_backups(self.backups_dir, keep_count, keep_days, now_ts, protected)
        if removed:
            logger.info("Alte Backups bereinigt · event=backup_pruned removed=%d", removed)

    def _unsent_backup_names(self) -> set[str]:
        """Backups, die lokal bleiben müssen: Übertragung fehlgeschlagen oder
        noch im Gange. Alte Backups ohne Status (von vor der Einrichtung des
        Ziels) gehören nicht dazu und werden wie bisher aufgeräumt."""
        return {
            filename
            for filename, row in self.index.list_backup_external_states().items()
            if row["external_status"] in (backup_external.STATUS_FAILED, backup_external.STATUS_RUNNING)
        }

    def external_transfer(self, filename: str, job_id: int | None = None) -> bool:
        """Überträgt ein lokales Backup auf das externe Ziel und hält das Ergebnis
        im Job fest. Wirft nie; True nur bei erfolgreicher Übertragung samt
        Aufräumen am Ziel. Läuft über den Watchdog, damit ein hängender
        Netzwerkspeicher den Worker nicht festhält."""
        config = backup_external.load_config(self.index)
        if job_id is None:
            row = self.index.get_backup_job_by_filename(filename)
            if row is None:
                return False
            job_id = int(row["id"])
        source = self.backups_dir / filename
        self.index.update_backup_job(
            job_id, external_status=backup_external.STATUS_RUNNING,
            external_target=config.target_label, external_error=None,
        )
        keep_count, keep_days = self._backup_keep_rules()

        def work(beat: Callable[[], None]) -> str:
            def on_beat() -> None:
                beat()
                self.last_backup_worker_tick = time.time()

            if config.type == "webdav":
                client = backup_external.webdav_client(config, self.base_dir)
                backup_external.transfer_webdav(client, source, on_beat)
                if config.keep == "same":
                    backup_external.prune_webdav(client, keep_count, keep_days, time.time(), self.tz)
                return client.display_url
            target = backup_external.resolve_target(config.mount, config.subfolder)
            backup_external.cleanup_stale_parts(target)
            backup_external.transfer(source, target, on_beat)
            if config.keep == "same":
                backup_external.prune_external(target, keep_count, keep_days, time.time())
            return str(target)

        try:
            target = backup_external.run_with_watchdog(work)
        except (backup_external.ExternalTargetError, OSError, ValueError) as exc:
            logger.warning(
                "Externes Backup fehlgeschlagen · event=backup_external_failed job_id=%s file=%s error=%s",
                job_id, filename, exc,
            )
            self.index.update_backup_job(
                job_id, external_status=backup_external.STATUS_FAILED,
                external_finished_at=time.time(), external_error=user_message(exc),
            )
            return False
        logger.info(
            "Externes Backup übertragen · event=backup_external_completed job_id=%s file=%s target=%s",
            job_id, filename, target,
        )
        self.index.update_backup_job(
            job_id, external_status=backup_external.STATUS_OK, external_target=target,
            external_finished_at=time.time(), external_error=None,
        )
        return True

    def _retry_pending_external(self, exclude: str | None = None) -> None:
        """Nach einer gelungenen Übertragung die zuvor fehlgeschlagenen
        nachholen, älteste zuerst; beim ersten Fehler Schluss (Ziel ist dann
        offenbar wieder weg)."""
        for filename, row in self.index.list_backup_external_states().items():
            if filename == exclude or row["external_status"] != backup_external.STATUS_FAILED:
                continue
            if not (self.backups_dir / filename).is_file():
                continue
            if not self.external_transfer(filename, int(row["id"])):
                return

    def retry_external(self, filename: str) -> bool:
        """„Erneut übertragen“: im Hintergrund, nie parallel zu einem Backup oder
        einer anderen Übertragung. False, wenn nichts gestartet wurde."""
        if self.backup_progress.running or not (self.backups_dir / filename).is_file():
            return False
        if not backup_external.load_config(self.index).enabled:
            return False
        if self.index.get_backup_job_by_filename(filename) is None:
            return False
        if not self._external_retry_lock.acquire(blocking=False):
            return False
        # Sofort sichtbar machen, bevor der Thread anläuft (sonst zeigt die
        # sofort zurückgegebene Tabelle noch „fehlgeschlagen“).
        row = self.index.get_backup_job_by_filename(filename)
        self.index.update_backup_job(int(row["id"]), external_status=backup_external.STATUS_RUNNING)

        def worker() -> None:
            try:
                self.external_transfer(filename)
            finally:
                self._external_retry_lock.release()

        threading.Thread(target=worker, daemon=True).start()
        return True

    def set_next_backup_run(self, now: datetime) -> float | None:
        schedule = self.index.get_setting("backup_schedule", "off")
        time_value = self.index.get_setting("backup_schedule_time", self.backup_default_time)
        weekday = int(self.index.get_setting("backup_schedule_weekday", str(self.backup_default_weekday)))
        next_run = next_scheduled_run(now, schedule, time_value, weekday)
        self.index.set_setting("backup_schedule_next_run", "" if next_run is None else str(next_run.timestamp()))
        return None if next_run is None else next_run.timestamp()

    def _run_backup_schedule_if_due(self, now: datetime) -> None:
        """Startet höchstens einen verpassten Termin und plant sofort den nächsten."""
        schedule = self.index.get_setting("backup_schedule", "off")
        if schedule not in {"daily", "weekly"}:
            return
        raw_next = self.index.get_setting("backup_schedule_next_run", "")
        try:
            next_ts = float(raw_next) if raw_next else self.set_next_backup_run(now)
        except (TypeError, ValueError):
            next_ts = self.set_next_backup_run(now)
        if next_ts is None or now.timestamp() < next_ts:
            return
        self.run_backup(trigger="scheduled", scheduled_for=next_ts)
        self.set_next_backup_run(now)

    def _background_storage_reconciliation(self) -> None:
        """Prüft einen normalen, sauber beendeten Bestand entitätsweise.

        Dadurch ist der HTTP-Listener sofort verfügbar und ein großer Bestand hält
        nie sämtliche Entitäten gleichzeitig an. Nach Restore/Crash wird dieser
        Pfad bewusst nicht verwendet; dort lief der Abgleich bereits synchron.
        """
        started_at = time.time()
        reports: list[dict] = []
        entities = [entity["entity_id"] for entity in self.index.list_entities()]
        # track() statt start(): Der Thread existiert hier bereits und wird
        # über _storage_reconcile_stop/-_thread beendet — ein zweiter, von
        # JobProgress verwalteter, hätte diesen Abbruchweg unterlaufen.
        with self.reconcile_progress.track():
            self.reconcile_progress.set_phase(N_("Speicherindex wird geprüft"), total=len(entities))
            for entity_id in entities:
                if self._storage_reconcile_stop.is_set():
                    return
                self.reconcile_progress.advance(detail=entity_id)
                with self.coordinator.entity(entity_id):
                    reports.append(
                        reconcile.audit_storage_metadata(
                            self.data_dir, self.index, self.tz, entity_ids=[entity_id], repair=True
                        )
                    )
                # Nach jeder Entität statt nur einmal am Ende — sonst würde ein Hänger
                # an der Entitäts-Sperre (with self.coordinator.entity(...)) oder
                # im audit_storage_metadata()-Aufruf selbst nie sichtbar, weil der
                # Tick sowieso erst nach vollständigem Durchlauf käme.
                self.last_reconcile_tick = time.time()
        self.storage_reconcile_last = {
            "checked_at": time.time(),
            "started_at": started_at,
            "entities_checked": sum(report["entities_checked"] for report in reports),
            "mismatches": [item for report in reports for item in report["mismatches"]],
            "errors": [item for report in reports for item in report["errors"]],
            "corrupted": [item for report in reports for item in report["corrupted"]],
            "repaired": any(report["repaired"] for report in reports),
            "background": True,
        }
        self._storage_reconcile_completed = True
        logger.info(
            "Speicherindex-Hintergrundabgleich beendet · event=storage_reconcile_completed "
            "entities=%d mismatches=%d errors=%d duration_s=%.1f",
            self.storage_reconcile_last["entities_checked"],
            len(self.storage_reconcile_last["mismatches"]),
            len(self.storage_reconcile_last["errors"]),
            max(0.0, time.time() - started_at),
        )
        if self.storage_reconcile_last["corrupted"]:
            logger.warning(
                "Beschädigte Hot-Buffer-Zeilen beim Hintergrundabgleich übersprungen · "
                "event=storage_reconcile_corrupt_lines entities=%d lines=%d",
                len(self.storage_reconcile_last["corrupted"]),
                sum(entity["corrupt_line_count"] for entity in self.storage_reconcile_last["corrupted"]),
            )

    def _refresh_duplicate_snapshot_if_stale(self) -> None:
        """Berechnet die Duplikat-Zählung für /housekeeping höchstens einmal pro
        Stunde im Hintergrund (ZP-002 in PERFORMANCE.md) — dieselbe teure
        Rohdaten-Prüfung wie zuvor, aber nicht mehr bei jedem Seitenaufruf."""
        if not self.index.is_duplicate_snapshot_stale():
            return
        rows = cleanup.count_duplicate_rows_by_entity(
            self.data_dir, self.index, self.tz
        )
        self.index.set_duplicate_snapshot(
            [
                {"entity_id": r["entity_id"], "friendly_name": r["friendly_name"], "count": r["count"], "identical": r["identical"]}
                for r in rows
            ]
        )

    def _write_heartbeats_if_due(self) -> None:
        """Schreibt das Lebenszeichen für stumme Entitäten nach, höchstens alle fünf Minuten (heartbeat_auto.py)."""
        now = time.time()
        if self._ingest is None or self.demo_mode_active or now - self._heartbeat_last_run < heartbeat_auto.CHECK_INTERVAL_SECONDS:
            return
        self._heartbeat_last_run = now
        heartbeat_auto.write_due(self.index, self._ingest, now)

    def _run_duplicates_auto_if_due(self) -> None:
        """Stündlicher Lauf von „Duplikate automatisch entfernen“ (Housekeeping → Duplikate, standardmäßig aus).
        Die Entitätssperre hat ein Zeitbudget: belegte Entitäten (Backup, Import) kommen im nächsten Lauf dran."""
        ran = duplicates_auto.run_if_due(
            self.data_dir, self.index, self.tz,
            lambda entity_id: self.coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS),
        )
        if ran:
            self.invalidate_purge_preview()  # neue Markierungen: Speicherplatz-Zahlen neu rechnen

    def _refresh_counter_decrease_snapshot_if_stale(self) -> None:
        """Zählerrückgänge der letzten 30 Tage für die Meldung und Housekeeping →
        Zählerrückgänge, höchstens einmal pro Stunde (wie die Duplikat-Zählung) — oder
        sofort, wenn das Markieren den Stand ungültig gemacht hat."""
        if not self.index.is_counter_decrease_snapshot_stale():
            return
        self.index.set_counter_decrease_snapshot(
            cleanup.scan_counter_decreases(self.data_dir, self.index, self.tz)
        )

    def _refresh_due_outlier_rates(self) -> None:
        """Erneuert die Gesamt-Zählung fälliger Entitäten — Grundlage für
        Housekeeping → Ausreißer, die Datenqualität und die zugehörige Meldung.

        Die Liste dort zeigt genau die Zahlen, die auch am Schwellenfeld der
        Entität stehen. Ohne diesen Lauf stünden dort nur die Entitäten, deren
        Bereinigungsseite jemand von Hand geöffnet hat — also fast keine, und
        eine leere Liste sähe aus wie "alles in Ordnung".

        Je Takt nur so lange, wie das Zeitbudget reicht (mindestens eine
        Entität): ein kompletter Durchgang kostete an der Testinstallation 37 s.
        Welche drankommen und in welcher Reihenfolge, entscheidet cleanup_stats
        (nie gemessene zuerst, dann nur Entitäten mit neuen Werten)."""
        begonnen = time.monotonic()
        for entity in cleanup_stats.due_entities_for_outlier_rate(self.index, time.time()):
            with timing.track() as spent:
                counts = cleanup_stats.alltime_counts(
                    self.data_dir, self.index, self.tz, entity, datetime.now(self.tz), force=True
                )
            if spent.total >= self._OUTLIER_RATE_ENTITY_SLOW_SECONDS:
                log_rate_limited(
                    logger,
                    logging.WARNING,
                    f"outlier_rate_slow:{entity['entity_id']}",
                    "Langsame Ausreißer-Messung · event=outlier_rate_slow entity=%s rows=%s duration_ms=%.1f "
                    "hot_rows=%d %s %s",
                    entity["entity_id"],
                    counts.get("all", "?") if isinstance(counts, dict) else "?",
                    spent.total * 1000,
                    spent.counts.get("hot_rows", 0),
                    spent.fields(("hot_read", "sort", "archive", "pause", "index_lock", "index")),
                    timing.memory_fields(),
                    interval_seconds=self._STEP_SLOW_LOG_INTERVAL_SECONDS,
                )
            if (
                time.monotonic() - begonnen >= cleanup_stats.OUTLIER_RATE_TICK_BUDGET_SECONDS
                or self._maintenance_scheduler_stop.is_set()
            ):
                return

    @staticmethod
    def _log_entity_step_failure(step: str, entity_id: str, exc: BaseException) -> None:
        """Ein Fehler bei EINER Entität in einer Hintergrundschleife: melden (mit Entität, gedrosselt je
        Schritt und Entität) und mit der nächsten weitermachen. Vorher beendete die Ausnahme die ganze
        Schleife, und das Log nannte nur den Schrittnamen (Code-Review S5)."""
        log_rate_limited(
            logger,
            logging.ERROR,
            f"entity_step_failed:{step}:{entity_id}",
            "Schritt für eine Entität fehlgeschlagen · event=entity_step_failed step=%s entity_id=%s error=%r",
            step,
            entity_id,
            exc,
            interval_seconds=3600,
        )

    def _rotate_stale_months_if_due(self, now: datetime) -> None:
        """Archiviert die Hot-Datei des Vormonats auch bei Entitäten, die seit dem Monatswechsel nichts mehr
        gesendet haben.

        Rotiert wurde sonst nur beim nächsten Schreibvorgang der Entität (oder von Hand). Bis dahin liest jede
        Auswertung für einen vergangenen Monat nur das Archiv und fand dort nichts: Ein selten schaltender Sensor
        hatte seinen Vormonat in keiner Tages-, Wochen-, Monats- und Jahresansicht. Läuft höchstens stündlich,
        nach einem Monatswechsel aber sofort: Sonst fehlte der alte Monat bis zu eine Stunde lang;
        der Fund kostet ein einziges Verzeichnis-Listing, geschrieben wird nur, wenn etwas fällig ist. Je
        Entität unter ihrer Entitätssperre (wie die Rotation beim Schreiben), nicht unter der globalen."""
        now_ts = now.timestamp()
        month = now.astimezone(self.tz).strftime("%Y-%m")
        if month == self._rotation_last_month and now_ts - self._rotation_last_run < 3600:
            return
        self._rotation_last_run, self._rotation_last_month = now_ts, month
        entity_ids = {row["entity_id"] for row in self.index.list_entities()}
        for entity_id in sorted(hotbuffer.find_entities_with_stale_hot_files(self.data_dir, entity_ids, now_ts, self.tz)):
            try:
                with self.coordinator.entity(entity_id):
                    rotate_mod.rotate_if_needed(self.data_dir, entity_id, now_ts, self.index, self.tz)
            except Exception as exc:  # noqa: BLE001 — eine beschädigte Entität darf die übrigen nicht blockieren
                self._log_entity_step_failure("rotate_stale", entity_id, exc)

    # Karenz nach dem Fensterende, bevor das Sicherheitsnetz ein Auflösungsfenster schließt: Ein Sensor, dessen Event
    # knapp nach dem Fensterende eintrifft, soll es noch selbst abschließen (Code-Review S9).
    _RESOLUTION_FLUSH_GRACE_SECONDS = 90.0

    def _flush_stale_resolution_windows(self, now: datetime) -> None:
        """Sicherheitsnetz für die Standard-Live-Auflösung (resolution.py):
        schließt Zeitfenster ab, die nie durch das nächste Live-Event
        abgeschlossen wurden, weil die Entity währenddessen verstummt ist
        (WLAN-Ausfall, abgeschaltet). Alle 5 Minuten statt bei jedem
        30s-Tick, weil dafür jede betroffene Hotbuffer-Datei gelesen werden
        muss — Datenverlust entsteht dadurch nicht, die Rohwerte liegen ja
        längst sicher im Hotbuffer, nur das Zusammenfassen verzögert sich."""
        now_ts = now.timestamp()
        if now_ts - self._resolution_flush_last_run < 300:
            return
        self._resolution_flush_last_run = now_ts
        for entity in self.index.list_entities():
            if entity["aggregation_type"] != "standard":
                continue
            interval = resolution_seconds(entity["resolution"])
            if interval is None:
                continue
            entity_id = entity["entity_id"]
            try:
                with self.coordinator.entity(entity_id):
                    path = hotbuffer.hot_path(self.data_dir, entity_id, now_ts, self.tz)
                    pending_end = resolution_mod.pending_bucket_end(path, interval)
                    if pending_end is not None and now_ts >= pending_end + self._RESOLUTION_FLUSH_GRACE_SECONDS:
                        resolution_mod.close_window(self.data_dir, self.index, entity_id, path, interval, self.tz)
            except Exception as exc:  # noqa: BLE001 — siehe _rotate_stale_months_if_due
                self._log_entity_step_failure("flush_resolution", entity_id, exc)

    def _run_automatic_compaction_if_due(self, now: datetime) -> None:
        """Automatische Verdichtung (Housekeeping → Verdichten) — standardmäßig
        AUS (siehe DEFAULT_COMPACT_AUTO_ENABLED), muss bewusst aktiviert
        werden, bevor sie in bereits archivierte Daten eingreift. Läuft
        höchstens einmal täglich statt bei jedem 30s-Tick: anders als die
        Live-Auflösung (die aktiv offene Fenster abschließen muss) ist die
        rückwirkende Verdichtung nicht zeitkritisch — ein archivierter Monat
        wartet notfalls einen Tag länger.

        Verdichtet je Entität alles bis zum Mindestalter-Stichtag in einem
        Rutsch (compact_raw_values() selbst überspringt bereits verdichtete/
        noch nicht archivierte Monate) — kein eigener Fortschritts-Zustand
        nötig, weil die Funktion selbst idempotent und pro Aufruf begrenzt
        auf tatsächlich fällige Monate ist."""
        now_ts = now.timestamp()
        if now_ts - self._compact_last_run < 86400:
            return
        self._compact_last_run = now_ts
        if self.index.get_setting("compact_auto_enabled", DEFAULT_COMPACT_AUTO_ENABLED) != "on":
            return
        min_age_months = int(
            self.index.get_setting("compact_min_age_months", DEFAULT_COMPACT_MIN_AGE_MONTHS)
        )
        # Letzter noch ZULÄSSIGER Monat (Mindestalter erreicht), nicht der
        # erste unzulässige — als end_ts an compact_raw_values() übergeben,
        # dessen Monats-Iteration (_months_between) den Endmonat einschließt.
        total_months = now.year * 12 + (now.month - 1) - min_age_months
        cutoff_year, cutoff_month = divmod(total_months, 12)
        cutoff_month += 1
        cutoff_ts = datetime(cutoff_year, cutoff_month, 1, tzinfo=self.tz).timestamp()
        for entity in self.index.list_entities():
            if entity["aggregation_type"] in ("switch", "state") or entity["compact_target"] == "off":
                continue
            entity_id = entity["entity_id"]
            started_at = time.time()
            try:
                with self.coordinator.entity(entity_id):
                    result = cleanup.compact_raw_values(
                        self.data_dir, self.index, entity_id, 0.0, cutoff_ts,
                        entity["compact_target"], self.tz, now=now,
                    )
            except cleanup.CompactionError:
                # z. B. Ziel nicht mehr gültig zwischen zwei Läufen —
                # kein Grund, die übrigen Entitäten zu überspringen.
                continue
            except Exception as exc:  # noqa: BLE001 — z. B. beschädigtes Archiv einer einzelnen Entität
                self._log_entity_step_failure("compact_auto", entity_id, exc)
                continue
            if result["months_compacted"]:
                self.index.log_entity_action(
                    entity_id, "compact", "automatic", started_at, time.time(), "success",
                    rows_affected=result["rows_before"] - result["rows_after"],
                    detail=json.dumps({
                        "target_resolution": entity["compact_target"],
                        "months_compacted": result["months_compacted"],
                        "rows_before": result["rows_before"],
                        "rows_after": result["rows_after"],
                        "stale_markers_removed": result["stale_markers_removed"],
                    }),
                )

    def _run_automatic_purge_if_due(self, now: datetime) -> None:
        """Automatische Bereinigung (Housekeeping → Speicherplatz) — standardmäßig
        AUS (siehe DEFAULT_PURGE_AUTO_ENABLED), läuft höchstens einmal täglich wie
        die automatische Verdichtung: physisches Entfernen ist nicht zeitkritisch.

        Das Mindestalter bezieht sich auf deleted_points.deleted_at (wann eine
        Zeile zur Löschung markiert wurde), NICHT auf ihren eigenen Zeitstempel —
        sonst liefe "Rückgängig" (undo_last_deleted_batch(), macht nur die
        zuletzt markierte Charge rückgängig) regelmäßig ins Leere, weil die
        Automatik genau diese Charge schon wieder physisch entfernt hätte, bevor
        jemand sie zurückholen konnte.

        Anders als die Verdichten-Automatik (Sperre je Entität) braucht das hier
        dieselbe globale Sperre wie der manuelle Button (purge_archived_months()
        schreibt echte Archivdateien um) — läuft deshalb synchron im
        Wartungsplaner-Tick statt in einem eigenen Thread wie die geplante
        Aufbewahrung, die zusätzlich eine Live-Fortschrittsanzeige für einen
        manuell ausgelösten Lauf bedienen muss. Hier schaut niemand zu; das
        Ergebnis erscheint danach nur in Housekeeping → Aktivität."""
        now_ts = now.timestamp()
        if now_ts - self._purge_last_run < 86400:
            return
        self._purge_last_run = now_ts
        if self.index.get_setting("purge_auto_enabled", DEFAULT_PURGE_AUTO_ENABLED) != "on":
            return
        min_age_days = int(self.index.get_setting("purge_min_age_days", DEFAULT_PURGE_MIN_AGE_DAYS))
        cutoff_ts = now_ts - min_age_days * 86400
        started_at = time.time()
        with self.coordinator.exclusive():
            hot_purged = cleanup.purge_hot_buffer(self.data_dir, self.index, self.tz, now=now, older_than=cutoff_ts)
            archive_result = cleanup.purge_archived_months(
                self.data_dir, self.index, self.tz, now=now, older_than=cutoff_ts
            )
        total_rows = hot_purged + archive_result["rows_purged"]
        if total_rows:
            self.index.log_entity_action(
                None, "purge", "automatic", started_at, time.time(), "success",
                rows_affected=total_rows,
                detail=json.dumps({
                    "min_age_days": min_age_days,
                    "months_purged": archive_result["months_purged"],
                }),
            )
            self.refresh_purge_preview_if_stale(force=True)

    @contextlib.contextmanager
    def _maintenance_step(self, name: str):
        """Fängt den Fehler EINES Wartungsschritts ab, damit die übrigen im
        selben Takt trotzdem laufen. Vorher standen alle Schritte in einem
        gemeinsamen try: ein dauerhaft scheiternder Schritt weit vorn (z. B.
        der Duplikat-Scan) übersprang bei jedem 30-s-Takt alles danach —
        Backup-Zeitplan, Aufbewahrung, Kompaktierung und automatische Löschung
        liefen dann nie."""
        started = time.monotonic()
        try:
            with write_priority.background():
                yield
        except Exception as exc:
            self._note_step_failure(name, exc)
        else:
            self._note_step_success(name)
        finally:
            self._note_step_duration(name, time.monotonic() - started)

    def _note_step_duration(self, name: str, seconds: float) -> None:
        """Meldet einen auffällig langen Wartungsschritt. Ohne diese Zeile fällt eine dauerhaft belastende
        Hintergrundarbeit nur als CPU-Last auf, ohne dass das Protokoll sagt, welcher Schritt es ist."""
        if seconds >= self._STEP_SLOW_SECONDS:
            log_rate_limited(
                logger,
                logging.WARNING,
                f"maintenance_step_slow:{name}",
                "Langsamer Wartungsschritt · event=maintenance_step_slow step=%s duration_ms=%.1f",
                name,
                seconds * 1000,
                interval_seconds=self._STEP_SLOW_LOG_INTERVAL_SECONDS,
            )

    def _note_step_failure(self, name: str, exc: Exception) -> None:
        """Drosselt die Fehlermeldungen eines dauerhaft scheiternden Schritts:
        der erste Fehler kommt mit Traceback, danach höchstens einmal je
        Stunde eine Kurzzeile mit Zähler. Bei 30-s-Takt wären es sonst 120
        identische Tracebacks pro Stunde, die das Log verdrängen."""
        now = time.monotonic()
        state = self._step_failures.get(name)
        if state is None:
            self._step_failures[name] = {"count": 1, "since_log": 0, "last_log": now}
            logger.exception(
                "Wartungsschritt fehlgeschlagen · event=maintenance_step_failed step=%s", name
            )
            return
        state["count"] += 1
        state["since_log"] += 1
        if now - state["last_log"] >= self._STEP_FAILURE_LOG_INTERVAL_SECONDS:
            logger.error(
                "Wartungsschritt scheitert weiterhin · event=maintenance_step_still_failing "
                "step=%s failures=%d since_last_log=%d error=%s: %s",
                name, state["count"], state["since_log"], type(exc).__name__, exc,
            )
            state["since_log"] = 0
            state["last_log"] = now

    def _note_step_success(self, name: str) -> None:
        state = self._step_failures.pop(name, None)
        if state is not None:
            logger.info(
                "Wartungsschritt wieder erfolgreich · event=maintenance_step_recovered "
                "step=%s failures=%d",
                name, state["count"],
            )

    def _maintenance_scheduler_loop(self) -> None:
        """Prüft interne Zeitpläne und schreibt Statistikpunkte ohne UI-Aufruf."""
        while not self._maintenance_scheduler_stop.is_set():
            try:
                with self._maintenance_step("stats_snapshot"):
                    self._refresh_rollup_hot_size_if_stale()
                    if self.index.record_stats_snapshot_if_stale(extra_size_bytes=self.rollup_hot_size_cached):
                        logger.debug(
                            "Stündlicher Statistik-Schnappschuss gespeichert · "
                            "event=hourly_stats_snapshot_completed"
                        )
                with self._maintenance_step("memory_snapshot"):
                    supervisor_stats.maybe_record_memory_snapshot(self.index)
                with self._maintenance_step("retention_overview"):
                    self.refresh_retention_overview_if_stale()
                with self._maintenance_step("purge_preview"):
                    self.refresh_purge_preview_if_stale()
                with self._maintenance_step("duplicate_snapshot"):
                    self._refresh_duplicate_snapshot_if_stale()
                with self._maintenance_step("duplicates_auto"):
                    self._run_duplicates_auto_if_due()
                with self._maintenance_step("counter_decrease_snapshot"):
                    self._refresh_counter_decrease_snapshot_if_stale()
                with self._maintenance_step("counter_auto_mark"):
                    counter_auto.run_if_due(self.data_dir, self.index, self.tz, self.coordinator.entity)
                with self._maintenance_step("outlier_rate"):
                    self._refresh_due_outlier_rates()
                with self._maintenance_step("incidents"):
                    incidents.refresh_due(
                        self.data_dir, self.index, self.tz, datetime.now(self.tz),
                        stopped=self._maintenance_scheduler_stop.is_set,
                        on_error=lambda entity_id, exc: self._log_entity_step_failure("incidents", entity_id, exc),
                    )
                with self._maintenance_step("stale_entity_count"):
                    self._refresh_stale_entity_count()
                with self._maintenance_step("host_disk_usage"):
                    self._refresh_host_disk_usage()
                with self._maintenance_step("import_leftovers"):
                    notices_mod.refresh_import_leftovers_if_stale(self.symcon_import_dir, self.csv_import_dir)
                with self._maintenance_step("version_check"):
                    version_check.refresh_if_stale(self.index)
                with self._maintenance_step("integration_version_check"):
                    ha_integration.refresh_integration_version_check_if_stale(self.index)
                with self._maintenance_step("hourly_backfill"):
                    process_pending_hourly_backfill(self.data_dir, self.index, self.tz, self.coordinator)
                with self._maintenance_step("counter_rule_rebuild"):
                    rollup.rebuild_next_stale_counter_rule(self.data_dir, self.index, self.tz, self.coordinator.entity)
                with self._maintenance_step("switch_count_backfill"):
                    process_pending_switch_count_backfill(self.data_dir, self.index, self.tz, self.coordinator)
                with self._maintenance_step("month_start_backfill"):
                    boundary_backfill.process_pending(
                        self.data_dir, self.index, self.tz, self.coordinator, stopped=self._maintenance_scheduler_stop.is_set,
                    )
                with self._maintenance_step("duration_means_backfill"):
                    duration_backfill.process_pending(self.data_dir, self.index, self.tz, self.coordinator)
                with self._maintenance_step("heatmap_weekday_cache"):
                    refresh_heatmap_weekday_cache_if_stale(self.energiedashboard_service)
                with self._maintenance_step("backup_schedule"):
                    self._run_backup_schedule_if_due(datetime.now(self.tz))
                with self._maintenance_step("backup_prune"):
                    self._prune_backups_if_due(time.time())
                with self._maintenance_step("retention_enforcement"):
                    self._run_retention_enforcement_if_due(datetime.now(self.tz))
                with self._maintenance_step("demo_dir_info"):
                    self._refresh_demo_dir_info_if_stale()
                with self._maintenance_step("rollup_hot_size"):
                    self._refresh_rollup_hot_size_if_stale()
                with self._maintenance_step("demo_append"):
                    self._run_demo_append_if_due(datetime.now(self.tz))
                with self._maintenance_step("rotate_stale_months"):
                    self._rotate_stale_months_if_due(datetime.now(self.tz))
                with self._maintenance_step("heartbeat_auto"):
                    self._write_heartbeats_if_due()
                with self._maintenance_step("flush_resolution_windows"):
                    self._flush_stale_resolution_windows(datetime.now(self.tz))
                with self._maintenance_step("automatic_compaction"):
                    self._run_automatic_compaction_if_due(datetime.now(self.tz))
                with self._maintenance_step("automatic_purge"):
                    self._run_automatic_purge_if_due(datetime.now(self.tz))
            except Exception:
                logger.exception(
                    "Wartungsplaner konnte den nächsten Lauf nicht prüfen · "
                    "event=maintenance_scheduler_failed"
                )
            self.last_scheduler_tick = time.time()
            self._maintenance_scheduler_stop.wait(30)

    def start(self) -> None:
        write_priority.shorten_switch_interval()
        # Einmalig beim Start: entities.hourly_rollup für eine bereits VOR diesem
        # Feature gespeicherte Energiedashboard-Konfiguration nachziehen, sonst
        # bräuchte jede bestehende Installation ein manuelles erneutes Speichern
        # des Setup-Formulars, damit der rückwirkende Backfill überhaupt anläuft.
        sync_hourly_rollup_flags_for_current_config(self.energiedashboard_service)
        # Einmalig beim Start: Archivmonate, bei denen das Neuschreiben zwischen Archivdatei und Rollup
        # unterbrochen wurde (Marker neben der Archivdatei, siehe rollup.pending), bekommen ihre
        # Rollup-Zeilen aus der Archivdatei neu berechnet. Ohne Marker kostet der Lauf ein Verzeichnis-Listing.
        try:
            cleanup.finish_interrupted_purges(self.data_dir, self.index, self.tz)
            repaired = rollup.repair_pending(self.data_dir, self.index, self.tz)
            if repaired:
                logger.warning(
                    "Rollups unterbrochener Archiv-Änderungen neu berechnet · "
                    "event=pending_rollups_repaired months=%d", repaired,
                )
        except Exception:
            logger.exception(
                "Rollups unterbrochener Archiv-Änderungen konnten nicht neu berechnet werden · "
                "event=pending_rollups_repair_failed"
            )
        # Einmalig beim Start: Archivmonate, die vor der sortierten Rotation unsortiert geschrieben wurden
        # (Hot-CSV mit nachgetragenen/späten Zeilen), werden sortiert neu geschrieben. Ab dem zweiten Lauf kostet
        # das je Archivdatei nur das Lesen der ts-Spalte.
        # Abgebrochener selektiver Restore (Absturz zwischen Verschieben und Abschluss): Originale
        # zurücklegen und verwaiste Staging-/Trash-Verzeichnisse löschen (Code-Review S3).
        try:
            restore_selective.recover_interrupted(self.data_dir, self.index, self.coordinator, self.tz)
        except Exception:
            logger.exception(
                "Abgebrochene selektive Restores konnten nicht geprüft werden · "
                "event=selective_restore_recovery_failed"
            )
        try:
            sorted_files = 0
            for entity in self.index.list_entities():
                entity_id = entity["entity_id"]
                with self.coordinator.entity(entity_id):
                    sorted_files += rotate_mod.repair_unsorted_archives(self.data_dir, self.index, [entity_id])
            if sorted_files:
                logger.warning(
                    "Unsortierte Archivmonate neu geschrieben · event=archive_sort_repaired files=%d", sorted_files
                )
        except Exception:
            logger.exception(
                "Unsortierte Archivmonate konnten nicht repariert werden · event=archive_sort_repair_failed"
            )
        # Einmalig beim Start: compact_raw_values() räumte deleted_points bisher
        # nicht auf (Fund vom 18.09.2026) — für jeden VOR diesem Fix bereits
        # verdichteten Monat holt das die seither verwaisten Markierungen nach.
        # Idempotent (siehe dort), kostet ab dem zweiten Lauf nur einen
        # Tabellen-Scan über compacted_months.
        try:
            removed = cleanup.remove_deleted_points_for_already_compacted_months(self.index, self.tz)
            if removed:
                logger.info(
                    "Verwaiste Löschmarkierungen bereits verdichteter Monate aufgeräumt · "
                    "event=stale_deleted_points_backfill_completed removed=%d",
                    removed,
                )
        except Exception:
            logger.exception(
                "Verwaiste Löschmarkierungen konnten nicht aufgeräumt werden · "
                "event=stale_deleted_points_backfill_failed"
            )
        # Einmalig beim Start: Grenzzeilen verdichteter Monate (Zeitstempel = Beginn des Folgemonats, aber in der
        # Datei des alten Monats) zurück in den eigenen Monat setzen. Idempotent.
        try:
            moved = cleanup.repair_compacted_month_boundary_rows(self.data_dir, self.index, self.tz)
            if moved:
                logger.info(
                    "Grenzzeilen verdichteter Monate korrigiert · event=compacted_boundary_rows_repaired rows=%d",
                    moved,
                )
        except Exception:
            logger.exception(
                "Grenzzeilen verdichteter Monate konnten nicht korrigiert werden · "
                "event=compacted_boundary_rows_repair_failed"
            )
        # Einmalig beim Start: retention.enforce_retention_for_entity() räumte
        # deleted_points ebenfalls nicht auf, wenn die Aufbewahrung einen
        # kompletten Archiv-Monat löschte (derselbe Fund, 18.09.2026) — anders
        # als beim Verdichten gibt es dafür keine Tabelle mit den betroffenen
        # Monaten, deshalb prüft dieser Lauf direkt gegen die Realität statt
        # gegen eine Monatsliste (siehe cleanup.remove_deleted_points_with_no_
        # matching_row()). Idempotent, deckt nebenbei jede andere, noch
        # unbekannte Ursache für verwaiste Markierungen mit ab.
        try:
            removed = cleanup.remove_deleted_points_with_no_matching_row(self.data_dir, self.index, self.tz)
            if removed:
                logger.info(
                    "Löschmarkierungen ohne passende Rohdatenzeile aufgeräumt · "
                    "event=orphaned_deleted_points_backfill_completed removed=%d",
                    removed,
                )
        except Exception:
            logger.exception(
                "Löschmarkierungen ohne passende Rohdatenzeile konnten nicht aufgeräumt werden · "
                "event=orphaned_deleted_points_backfill_failed"
            )
        # Einmal vorab, damit die erste Seite nach dem Start nicht 30s lang
        # fälschlich "0 ausstehende Rotationen" meldet — zu diesem Zeitpunkt hält
        # noch niemand Entitäts-Sperren, der Aufruf ist hier ungefährlich.
        try:
            self._refresh_stale_entity_count()
        except Exception:
            logger.exception("Rotation-Zähler beim Start nicht ermittelbar · event=stale_entity_count_failed")
        try:
            self._refresh_host_disk_usage()
        except Exception:
            logger.exception("Host-Speicherplatz beim Start nicht ermittelbar · event=host_disk_usage_failed")
        # Erststart-Generierung (DEMO_MODUS_PLAN.md, Abschnitt "Erststart-
        # Generierung"): NICHT synchron vor dem ersten Request — eine volle
        # Historie dauert deutlich länger als ein Healthcheck-Timeout
        # verträgt. Läuft stattdessen über denselben Hintergrund-Thread wie
        # "Jetzt ergänzen"/"Neu erzeugen" (demo_mode.demo_progress), die
        # Einstellungen-Seite zeigt währenddessen den Fortschrittsbalken.
        # entity_count == 0 statt
        # eines Dateisystem-Checks — der Index ist an dieser Stelle ohnehin
        # schon offen; nur EXAKT leer löst aus, eine bereits (auch nur
        # teilweise) gefüllte Demo-Instanz aus einem vorigen Lauf wird beim
        # Neustart nie automatisch überschrieben.
        if self.demo_mode_active:
            try:
                if self.index.get_overview()["entity_count"] == 0:
                    demo_mode.demo_progress.start(
                        demo_mode.build_demo_worker(self.data_dir, self.index, self.tz, self.coordinator, "fresh"),
                        logger,
                    )
            except Exception:
                logger.exception("Erststart-Generierung der Demo-Daten fehlgeschlagen · event=demo_fresh_start_failed")
        if not self.requires_synchronous_reconciliation and (
            self._storage_reconcile_thread is None or not self._storage_reconcile_thread.is_alive()
        ):
            self._storage_reconcile_stop.clear()
            self._storage_reconcile_thread = threading.Thread(
                target=self._background_storage_reconciliation,
                name="zeitarchiv-storage-reconcile",
                daemon=True,
            )
            self._storage_reconcile_thread.start()
        if self._maintenance_scheduler_thread is not None and self._maintenance_scheduler_thread.is_alive():
            return
        self._maintenance_scheduler_stop.clear()
        self._maintenance_scheduler_thread = threading.Thread(
            target=self._maintenance_scheduler_loop,
            name="zeitarchiv-maintenance-scheduler",
            daemon=True,
        )
        self._maintenance_scheduler_thread.start()

    def stop(self) -> None:
        self._maintenance_scheduler_stop.set()
        if self._maintenance_scheduler_thread is not None:
            self._maintenance_scheduler_thread.join(timeout=5)
        self._storage_reconcile_stop.set()
        if self._storage_reconcile_thread is not None:
            self._storage_reconcile_thread.join(timeout=5)
        # Ein abgebrochener Hintergrundabgleich gilt vorsichtshalber nicht als
        # sauberer Shutdown; dann wird beim nächsten Start synchron geprüft. Das gilt ebenso, wenn ein Thread
        # nach dem join() mit Zeitgrenze noch läuft: er kann mitten in einer Schreibarbeit stecken.
        threads_stopped = not any(
            thread is not None and thread.is_alive()
            for thread in (self._maintenance_scheduler_thread, self._storage_reconcile_thread)
        )
        if threads_stopped and (self.requires_synchronous_reconciliation or self._storage_reconcile_completed):
            self.index.set_setting("storage_clean_shutdown", "1")

    def lock_status_rows(self) -> list[dict]:
        """Für Einstellungen → Diagnose, Abschnitt "Sperren" — dieselben
        IndexBusy-/CoordinatorBusy-Zähler wie die gleichnamigen Meldungen in
        notices.py (system.index_lock_contention/system.storage_lock_contention),
        hier aber dauerhaft als Stand statt nur als vorübergehende Meldung für
        24h nach dem letzten Vorkommen — praktisch für eine Umgebung, die man
        nicht laufend im Blick hat. Kein row(): auch hier ein Zähler statt
        eines Zeitpunkts (analog zu "Ausreißer-Quoten"), aber über ein festes
        24h-Fenster statt einer Warteschlange — "Letzte 24 Stunden" bleibt
        deshalb als Kontext stehen, unabhängig vom Zählerstand."""
        def row(name: str, hint: str, count: int) -> dict:
            return {
                "name": name,
                "hint": hint,
                "last_run": tr("Letzte 24 Stunden"),
                "pill_class": "pending" if count else "ok",
                "pill_label": f"{count}×" if count else "OK",
            }

        return [
            row(
                tr("Datenbank-Überlastung"),
                tr("Wie oft ein Datenbank-Zugriff nicht rechtzeitig drankam · 24h"),
                self.index.recent_lock_busy_events(),
            ),
            row(
                tr("Speicherzugriff-Überlastung"),
                tr("Wie oft ein Datei-Zugriff (Archiv/Rollup/Hot) nicht rechtzeitig drankam · 24h"),
                self.coordinator.recent_busy_events(),
            ),
        ]
