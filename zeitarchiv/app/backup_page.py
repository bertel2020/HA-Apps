"""Aufbereitung der Backup-Seite: Ausführungsverlauf, Restore-Rollbacks und Warnungen.

Aus main.py herausgelöst (Grenze in test_route_modules). Die Warnungen braucht nur das
Zeitplan-Formular oben auf der Seite; sie kosten einen Gang über den ganzen Datenbestand
und werden deshalb nur dort berechnet, nicht bei jeder Aktion im unteren Teil."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from .formatting import format_size, format_time, format_timestamp, format_uptime
from .i18n import N_, tr
from .storage import backup

#: So viele Läufe zeigt der Ausführungsverlauf (seitenweise zu zehn). Vorher waren es zehn,
#: dazu kamen die Wiederherstellungen: Der Pager versprach mehr Verlauf, als es gab.
HISTORY_LIMIT = 100

TRIGGER_LABELS = {"scheduled": N_("Zeitplan"), "manual": N_("Manuell")}
STATUS_LABELS = {
    "queued": N_("Geplant"), "running": N_("Läuft"), "success": N_("Erfolgreich"),
    "failed": N_("Fehlgeschlagen"), "interrupted": N_("Abgebrochen"), "skipped": N_("Übersprungen"),
}

#: Größe des Datenbestands für die Warnung „Wenig freier Speicher“: zählt jede Datei
#: (Testdaten: 13.357 Dateien, 175–280 ms). Für eine Warnung genügt ein Stand von vor ein paar Minuten.
SOURCE_SIZE_MAX_AGE = 600
_source_size: dict[Path, tuple[float, int]] = {}


def stamp(ts: float | None, tz: ZoneInfo) -> str:
    return f"{format_timestamp(ts, tz)} {format_time(ts, tz)}" if ts is not None else "—"


def history(index, data_dir: Path, tz: ZoneInfo) -> list[dict]:
    """Backup-Läufe und Wiederherstellungen, neueste zuerst."""
    jobs = []
    for job in index.list_backup_jobs(HISTORY_LIMIT):
        started, finished = job["started_at"], job["finished_at"]
        jobs.append({
            "trigger": TRIGGER_LABELS.get(job["trigger"], N_("Manuell")),
            "status": STATUS_LABELS.get(job["status"], job["status"]),
            "status_key": job["status"],
            "created_at": stamp(job["created_at"], tz),
            "created_at_ts": job["created_at"],
            "duration": format_uptime(finished - started) if started is not None and finished is not None else "—",
            "duration_s": max(0.0, finished - started) if started is not None and finished is not None else -1,
            "size": format_size(job["size_bytes"]) if job["size_bytes"] else "—",
            "error": job["error"],
        })
    for event in backup.list_restore_events(data_dir):
        jobs.append({
            "trigger": N_("Wiederherstellung"),
            "status": STATUS_LABELS["success"],
            "status_key": "success",
            "created_at": stamp(event["created_at"], tz),
            "created_at_ts": event["created_at"],
            "duration": "—",
            "duration_s": -1,
            "size": format_size(event["size_bytes"]) if event["size_bytes"] else "—",
            "error": None,
        })
    jobs.sort(key=lambda job: job["created_at_ts"], reverse=True)
    return jobs


def rollbacks(data_dir: Path, tz: ZoneInfo) -> list[dict]:
    return [
        {"name": row["name"], "size": format_size(row["size_bytes"]), "created_at": stamp(row["created_at"], tz)}
        for row in backup.list_restore_rollback_details(data_dir)
    ]


def source_size(data_dir: Path, now: float | None = None) -> int:
    now = time.monotonic() if now is None else now
    cached = _source_size.get(data_dir)
    if cached is not None and now - cached[0] < SOURCE_SIZE_MAX_AGE:
        return cached[1]
    size = backup.estimate_size_bytes(data_dir)
    _source_size[data_dir] = (now, size)
    return size


def warnings(index, data_dir: Path) -> list[str]:
    """Hinweise über dem Zeitplan: wenig freier Speicher, letztes Backup zu alt."""
    result = []
    try:
        free_bytes = shutil.disk_usage(data_dir).free
        size = source_size(data_dir)
        if size and free_bytes < size * 2:
            result.append(
                tr("Wenig freier Speicher: Für ein Backup werden ungefähr {format_size} frei empfohlen.", format_size=format_size(size * 2))
            )
    except OSError:
        pass
    try:
        last_success = float(index.get_setting("backup_last_success", "") or 0) or None
    except ValueError:
        last_success = None
    stale_after = {"daily": 2 * 86400, "weekly": 14 * 86400}.get(index.get_setting("backup_schedule", "off"))
    if stale_after and last_success and time.time() - last_success > stale_after:
        result.append(tr("Das letzte erfolgreiche Backup ist älter als zwei Sicherungsintervalle."))
    return result
