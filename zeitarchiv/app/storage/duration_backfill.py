"""Rechnet archivierte Monate von Messwerten nach dem Update nach Dauer neu (UMSETZUNGSPLAN_MITTELWERTE_NACH_DAUER.md, P3).

Läuft von selbst im Wartungstakt. Eine Suche legt einmal alle Messwerte mit alten Monaten in eine Warteschlange, danach
kommt je Takt höchstens eine Entität dran. Gerechnet wird je Monat aus dem Archiv; Monate, deren Rohwerte es nicht mehr
gibt, behalten ihr Rollup (ein Gesamtneuaufbau würde sie verlieren). Die Rohwerte selbst ändern sich nicht."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterable
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from ..i18n import N_, tr
from ..progress import JobProgress
from . import rollup
from .coordinator import StorageCoordinator
from .index import Index
from .paths import entity_dir

logger = logging.getLogger(__name__)

#: Warteschlange (JSON-Liste von Entitäten). Fehlt der Eintrag, ist die Suche noch nicht gelaufen; eine leere Liste
#: heißt „fertig“. Neue Monate werden schon beim Archivieren nach Dauer gerechnet.
SETTING_PENDING = "duration_means_backfill_pending"

_progress = JobProgress("duration-means-backfill", unit=N_("Monate"), label=N_("Mittelwerte nachrechnen"))
_queue_lock = threading.Lock()


def _missing(data_dir: Path, entity_id: str) -> list[tuple[int, int]]:
    return rollup.archived_months(data_dir, entity_id, "covered_seconds")[1]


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
    """Stellt Entitäten erneut an, deren Rollups ausgetauscht wurden: Ein selektiver Restore legt auch die aus einem
    Backup von vor dem Update zurück. Vor der ersten Suche ist nichts zu tun, sie findet sie selbst."""
    with _queue_lock:
        queue = _read_queue(index)
        if queue is not None:
            index.set_setting(SETTING_PENDING, json.dumps(list(dict.fromkeys([*queue, *entity_ids]))))


def _dequeue(index: Index, entity_id: str) -> None:
    with _queue_lock:
        queue = _read_queue(index) or []
        index.set_setting(SETTING_PENDING, json.dumps([entry for entry in queue if entry != entity_id]))


def process_pending(data_dir: Path, index: Index, tz: ZoneInfo, coordinator: StorageCoordinator) -> None:
    """Ein Takt: der erste sucht nur, jeder weitere rechnet die Monate einer Entität nach.

    Die Entität verlässt die Warteschlange erst, wenn sie fertig ist; nach einem Abbruch geht es mit den restlichen
    Monaten weiter. Scheitert das Schreiben (etwa Platte voll), endet der Takt und der nächste versucht es erneut."""
    queue = _read_queue(index)
    if queue is None:
        found = [
            row["entity_id"] for row in index.list_entities(type_filter="standard") if _missing(data_dir, row["entity_id"])
        ]
        index.set_setting(SETTING_PENDING, json.dumps(found))
        return
    if not queue:
        return
    entity_id = queue[0]
    failed: set[tuple[int, int]] = set()
    months = _missing(data_dir, entity_id)
    if months:
        with _progress.track():
            _progress.set_phase(tr("Mittelwerte werden nach Dauer nachgerechnet"), total=len(months))
            _progress.set_detail(entity_id)
            for done, month in enumerate(months, start=1):
                # Sperre je Monat statt für die ganze Historie: Neue Werte warten höchstens einen Monat lang.
                with coordinator.entity(entity_id):
                    if not _is_standard(index, entity_id):
                        break
                    if not _recompute_month(data_dir, index, tz, entity_id, *month):
                        failed.add(month)
                _progress.advance(done)
    with coordinator.entity(entity_id):
        # Unter der Sperre: Ein Restore zwischen zwei Monaten kann wieder alte Rollups gebracht haben.
        if not _is_standard(index, entity_id) or set(_missing(data_dir, entity_id)) <= failed:
            _dequeue(index, entity_id)
            if months:
                logger.info(
                    "Mittelwerte nach Dauer nachgerechnet · event=duration_means_backfilled entity_id=%s months=%d failed=%d",
                    entity_id, len(months) - len(failed), len(failed),
                )


def _is_standard(index: Index, entity_id: str) -> bool:
    entity = index.get_entity(entity_id)
    return entity is not None and entity["aggregation_type"] == "standard"


def _recompute_month(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, year: int, month: int) -> bool:
    """Rechnet einen Monat neu; False, wenn er sich nicht rechnen lässt. Fehler beim Schreiben laufen weiter."""
    path = entity_dir(data_dir, "archive", entity_id) / rollup.segment_name(year, month)
    if not path.exists():
        return True  # inzwischen gelöscht oder abgelaufen
    try:
        table = pq.read_table(path)
        # Auch der Vormonat wird gebraucht. Vorab geprüft, damit ein unlesbarer nicht erst auffällt, wenn die
        # bisherigen Zeilen dieses Monats schon entfernt sind.
        rollup.last_point_before_month(data_dir, entity_id, year, month)
    except Exception:
        logger.exception(
            "Archivmonat nicht lesbar, Mittelwerte bleiben unverändert · "
            "event=duration_means_month_unreadable entity_id=%s month=%s", entity_id, path.stem,
        )
        return False
    try:
        with rollup.pending(path):
            rollup.replace_month(data_dir, entity_id, "standard", table, year, month, tz, index=index)
    except OSError:
        raise
    except Exception:
        logger.exception(
            "Mittelwerte eines Monats nicht nachgerechnet, nächster Versuch beim Start · "
            "event=duration_means_month_failed entity_id=%s month=%s", entity_id, path.stem,
        )
        return False
    return True
