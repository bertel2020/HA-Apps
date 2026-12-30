"""Berichtigt nach dem Update einmalig archivierte Monate von Schaltern und Text-Zuständen.

Bis zum ersten Wechsel eines Monats gilt der Zustand vom Ende des Monats davor. Änderte der sich nachträglich oder kamen
Monate in falscher Reihenfolge ins Archiv, blieb der Anfang falsch gerechnet; ältere Stände legten außerdem die doppelte
Stunde der Herbst-Zeitumstellung zusammen. Zu erkennen ist das nur durch Nachrechnen: Je Wartungstakt wird eine Entität
Monat für Monat mit dem Archiv verglichen und nur ein abweichender Monat ersetzt. Die Rohwerte ändern sich nicht."""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from ..i18n import N_, tr
from ..progress import JobProgress
from . import rollup, write_priority
from .coordinator import StorageCoordinator
from .index import STATE_TYPE, Index
from .paths import entity_dir, parquet_files

logger = logging.getLogger(__name__)

#: Warteschlange (JSON-Liste von Entitäten). Fehlt der Eintrag, ist die Suche noch nicht gelaufen; eine leere Liste
#: heißt „fertig“. Neue Monate stimmen von Anfang an (rollup.following_month_current).
SETTING_PENDING = "month_start_backfill_pending"

#: Bis zu dieser Abweichung je Zeile gilt ein Monat als richtig (Sekunden); darunter liegen nur Rundungsreste.
TOLERANCE_SECONDS = 1.0

_TYPES = ("switch", STATE_TYPE)
_LABEL = re.compile(r"\d{4}-\d{2}")

_progress = JobProgress("month-start-backfill", unit=N_("Monate"), label=N_("Frühere Monate prüfen"))
_queue_lock = threading.Lock()
#: Während ihrer Prüfung erneut angestellte Entitäten: Sie bleiben in der Warteschlange.
_requeued: set[str] = set()


def _read_queue(index: Index) -> list[str] | None:
    raw = index.get_setting(SETTING_PENDING)
    if raw is None:
        return None
    try:
        queue = json.loads(raw)
    except ValueError:
        return []
    return [entry for entry in queue if isinstance(entry, str)] if isinstance(queue, list) else []


def enqueue(index: Index, entity_ids: Iterable[str]) -> None:
    """Stellt Entitäten erneut an, deren Rollups ausgetauscht wurden: Ein selektiver Restore kann falsche Monate aus
    einem älteren Backup zurückbringen. Vor der ersten Suche ist nichts zu tun, sie findet sie selbst."""
    with _queue_lock:
        queue = _read_queue(index)
        if queue is None:
            return
        affected = [entity_id for entity_id in entity_ids if _is_affected(index, entity_id)]
        _requeued.update(affected)
        index.set_setting(SETTING_PENDING, json.dumps(list(dict.fromkeys([*queue, *affected]))))


def _is_affected(index: Index, entity_id: str) -> bool:
    entity = index.get_entity(entity_id)
    return entity is not None and entity["aggregation_type"] in _TYPES


def process_pending(
    data_dir: Path, index: Index, tz: ZoneInfo, coordinator: StorageCoordinator,
    stopped: Callable[[], bool] = lambda: False,
) -> None:
    """Ein Takt: der erste sucht nur, jeder weitere prüft die Monate einer Entität.

    Die Entität verlässt die Warteschlange erst, wenn sie fertig ist. Nach einem Abbruch beginnt ihre Prüfung von vorn;
    schon berichtigte Monate stimmen dann und kosten nur den Vergleich. Scheitert das Schreiben (etwa Platte voll),
    endet der Takt und der nächste versucht es erneut."""
    with _queue_lock:
        queue = _read_queue(index)
        if queue is None:
            found = [
                row["entity_id"] for row in index.list_entities(type_filter=list(_TYPES))
                if len(parquet_files(entity_dir(data_dir, "archive", row["entity_id"]), "????-??.parquet")) > 1
            ]
            index.set_setting(SETTING_PENDING, json.dumps(found))
            return
        if not queue:
            return
        entity_id = queue[0]
        _requeued.discard(entity_id)
    try:
        if _is_affected(index, entity_id) and not _check_entity(data_dir, index, tz, coordinator, entity_id, stopped):
            return
    except OSError:
        # Ans Ende der Warteschlange: Ein Fehler, der nur diese Entität trifft (Rechte, defekter Sektor), hielte
        # sonst alle dahinter auf.
        with _queue_lock:
            rest = [entry for entry in _read_queue(index) or [] if entry != entity_id]
            index.set_setting(SETTING_PENDING, json.dumps([*rest, entity_id]))
        raise
    with _queue_lock:
        if entity_id not in _requeued:
            remaining = [entry for entry in _read_queue(index) or [] if entry != entity_id]
            index.set_setting(SETTING_PENDING, json.dumps(remaining))
            if not remaining:
                logger.info("Archivierte Schaltzeiten geprüft · event=month_start_backfill_completed")


def _check_entity(
    data_dir: Path, index: Index, tz: ZoneInfo, coordinator: StorageCoordinator, entity_id: str,
    stopped: Callable[[], bool],
) -> bool:
    """Prüft alle Monate einer Entität; False, wenn die App vorher beendet wird."""
    try:
        months = _checkable_months(data_dir, entity_id, tz)
    except Exception:
        logger.exception(
            "Archiv nicht lesbar, Schaltzeiten bleiben unverändert · event=month_start_entity_unreadable entity_id=%s",
            entity_id,
        )
        return True
    corrected: list[str] = []
    failed = 0
    with _progress.track():
        _progress.set_phase(tr("Schalter und Zustände früherer Monate werden geprüft"), total=len(months))
        _progress.set_detail(entity_id)
        for done, label in enumerate(months, start=1):
            if stopped():
                return False
            write_priority.breathe()
            # Verglichen wird ohne Sperre. Ändert sich der Monat währenddessen oder scheitert das Lesen, entscheidet der
            # zweite Vergleich unter der Sperre.
            try:
                correct = _is_correct(data_dir, index, tz, entity_id, label)
            except Exception:
                correct = False
            if not correct:
                with coordinator.entity(entity_id):
                    result = _correct_month(data_dir, index, tz, entity_id, label)
                if result:
                    corrected.append(label)
                failed += result is None
            _progress.advance(done)
    if corrected or failed:
        logger.info(
            "Archivierte Schaltzeiten berichtigt · event=month_start_backfilled entity_id=%s months=%d corrected=%s failed=%d",
            entity_id, len(months), ",".join(corrected) or "-", failed,
        )
    return True


def _checkable_months(data_dir: Path, entity_id: str, tz: ZoneInfo) -> list[str]:
    """Die Archivmonate („JJJJ-MM“), deren Anfangszustand sich aus den Rohwerten ergibt.

    Nicht dabei sind der erste Monat und einer, vor dem Rohwerte fehlen, deren Auswertung es noch gibt: Der Zustand davor
    ist dort nicht mehr bekannt, die gespeicherte Zahl kann richtig sein. Dasselbe gilt nach einer unlesbaren Datei. Ein
    Monat ohne Datei und ohne Auswertung hatte dagegen nur keinen Wechsel."""
    folder = entity_dir(data_dir, "archive", entity_id)
    readable = {path.stem: path for path in parquet_files(folder, "????-??.parquet") if _LABEL.fullmatch(path.stem)}
    # Eine leere (0-Byte-)Datei lässt parquet_files() aus; auch ihr Monat ist unbekannt.
    present = {path.stem for path in folder.glob("????-??.parquet") if _LABEL.fullmatch(path.stem)}
    known = False
    months = []
    for label in sorted(present | _rollup_months(data_dir, entity_id, tz)):
        path = readable.get(label)
        if path is None:
            known = False
            continue
        if known:
            months.append(label)
        try:
            known = pq.read_metadata(path).num_rows > 0 or known
        except Exception:
            known = False
    return months


def _rollup_months(data_dir: Path, entity_id: str, tz: ZoneInfo) -> set[str]:
    """Monate mit einer Zeile in der Monats-Stufe, auch in der alten Ein-Datei-Form."""
    level = rollup.rollup_path(data_dir, entity_id, "monat")
    legacy = level / "legacy.parquet" if level.is_dir() else level
    months = {path.stem for path in parquet_files(level, "????-??.parquet")} if level.is_dir() else set()
    if legacy.exists():
        starts = pq.read_table(legacy, columns=["bucket_start"]).column("bucket_start").to_pylist()
        months |= {f"{datetime.fromtimestamp(start, tz):%Y-%m}" for start in starts}
    return months


def _split(label: str) -> tuple[int, int]:
    return int(label[:4]), int(label[5:7])


def _is_correct(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, label: str) -> bool:
    """Rechnet einen Monat wie beim Archivieren und vergleicht beide Rollup-Stufen mit dem Ergebnis."""
    aggregation_type = index.get_entity(entity_id)["aggregation_type"]
    year, month = _split(label)
    table = pq.read_table(entity_dir(data_dir, "archive", entity_id) / f"{label}.parquet")
    fine, _hourly, month_row = rollup.compute_completed_month(
        data_dir, entity_id, aggregation_type, table, year, month, tz, index=index,
    )
    return all(
        _same(
            rollup._fine_rows_to_table(rows, aggregation_type).to_pylist(),
            _stored_rows(rollup.rollup_path(data_dir, entity_id, level), tz, label),
        )
        for level, rows in ((rollup.FINE_LEVEL[aggregation_type], fine), ("monat", [month_row]))
    )


def _stored_rows(path: Path, tz: ZoneInfo, label: str) -> list[dict]:
    rows: list[dict] = []
    if path.is_dir():
        segment = path / f"{label}.parquet"
        if segment.exists():
            rows += _read(segment).to_pylist()
        path = path / "legacy.parquet"
    if path.exists():
        start, end = rollup.period_span(tz, *_split(label))
        rows += _read(path, [("bucket_start", ">=", start), ("bucket_start", "<", end)]).to_pylist()
    return rows


def _read(path: Path, filters: list[tuple] | None = None) -> pa.Table:
    # Als Datei geöffnet: Über den Pfad gelesen, hielte pyarrow den Ordner „….parquet“ womöglich für ein Dataset.
    with path.open("rb") as handle:
        return pq.read_table(handle, filters=filters)


def _same(expected: list[dict], stored: list[dict]) -> bool:
    def by_bucket(rows: list[dict]) -> dict[tuple, tuple[float, int | None]]:
        # Schalter: on_seconds/on_count, Text-Zustand: seconds/entries je idx. Fehlt on_count (Rollup von vor der
        # Zählung), ist die Anzahl unbekannt und nicht 0.
        return {
            (row["bucket_start"], row.get("idx")): (
                row["seconds"] if "idx" in row else row["on_seconds"], row["entries"] if "idx" in row else row.get("on_count"),
            )
            for row in rows
        }

    wanted, found = by_bucket(expected), by_bucket(stored)
    if len(found) != len(stored):
        return False  # eine Zeile steht doppelt im Rollup
    for key in wanted.keys() | found.keys():
        seconds, count = wanted.get(key, (0.0, 0))
        stored_seconds, stored_count = found.get(key, (0.0, 0))
        if count != stored_count or abs((seconds or 0.0) - (stored_seconds or 0.0)) > TOLERANCE_SECONDS:
            return False
    return True


def _correct_month(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, label: str) -> bool | None:
    """Prüft den Monat unter der Sperre erneut und ersetzt ihn bei einer Abweichung. True heißt berichtigt, False
    nichts zu tun, None nicht möglich. Fehler beim Schreiben laufen weiter."""
    if not _is_affected(index, entity_id):
        return False
    path = entity_dir(data_dir, "archive", entity_id) / f"{label}.parquet"
    try:
        # Neu bestimmt: Inzwischen kann die Aufbewahrungsfrist den Monat oder den davor gelöscht haben.
        if label not in _checkable_months(data_dir, entity_id, tz) or _is_correct(data_dir, index, tz, entity_id, label):
            return False
        table = pq.read_table(path)
    except Exception:
        logger.exception(
            "Archivmonat nicht lesbar, Schaltzeiten bleiben unverändert · "
            "event=month_start_month_unreadable entity_id=%s month=%s", entity_id, label,
        )
        return None
    try:
        with rollup.pending(path):
            rollup.replace_month(
                data_dir, entity_id, index.get_entity(entity_id)["aggregation_type"], table, *_split(label), tz, index=index,
            )
    except OSError:
        raise
    except Exception:
        logger.exception(
            "Archivmonat nicht berichtigt, nächster Versuch beim Start · "
            "event=month_start_month_failed entity_id=%s month=%s", entity_id, label,
        )
        return None
    return True
