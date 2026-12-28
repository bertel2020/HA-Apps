"""Kürzt gespeicherte Ausfälle, in denen inzwischen importierte Werte liegen, einmalig nach dem Update.

Die Mittelwerte nach Dauer lassen einen Ausfall aus (rollup.compute_duration_rollup). Vor der Korrektur ließ ein Import
den Ausfall stehen, den er füllte: „Werte bearbeiten“ zeigte alle Werte, Verlauf und Charts keinen. Neue Importe kürzen
ihn selbst (symcon_import.import_rows).

Lebenszeichen stehen ebenfalls als Rohwerte in einem Ausfall, sind aber keine Messung. Sie wiederholen immer denselben
Wert; erst mindestens zwei verschiedene Werte belegen deshalb einen Import."""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from zoneinfo import ZoneInfo

from . import cleanup, rollup
from .coordinator import StorageCoordinator
from .index import Index

logger = logging.getLogger(__name__)

#: Warteschlange (JSON-Liste von Entitäten). Fehlt der Eintrag, ist die Suche noch nicht gelaufen; leer heißt „fertig“.
SETTING_PENDING = "outage_trim_pending"
_TICK_SECONDS = 5.0
_LONGEST_WINDOW = 3600.0
_queue_lock = threading.Lock()


def _read_queue(index: Index) -> list[str] | None:
    raw = index.get_setting(SETTING_PENDING)
    return None if raw is None else json.loads(raw)


def enqueue(index: Index, entity_ids: Iterable[str]) -> None:
    """Stellt Entitäten erneut an, deren Ausfälle aus einem Backup zurückkamen. Vor der ersten Suche ist nichts zu tun."""
    with _queue_lock:
        queue = _read_queue(index)
        if queue is not None:
            index.set_setting(SETTING_PENDING, json.dumps(list(dict.fromkeys([*queue, *entity_ids]))))


def _dequeue(index: Index, entity_id: str) -> None:
    with _queue_lock:
        index.set_setting(SETTING_PENDING, json.dumps([e for e in _read_queue(index) or [] if e != entity_id]))


def process_pending(data_dir: Path, index: Index, tz: ZoneInfo, coordinator: StorageCoordinator) -> None:
    """Ein Wartungstakt: Entitäten der Reihe nach, bis eine gekürzt wurde oder die Zeit um ist."""
    if _read_queue(index) is None:
        found = [
            row["entity_id"] for row in index.list_entities(type_filter="standard")
            if index.list_value_outages(row["entity_id"])
        ]
        with _queue_lock:
            index.set_setting(SETTING_PENDING, json.dumps(found))
    deadline = time.monotonic() + _TICK_SECONDS
    for entity_id in _read_queue(index) or []:
        try:
            with coordinator.entity(entity_id):
                trimmed = trim_entity(data_dir, index, entity_id, tz)
        except Exception:
            # Eine unlesbare Datei soll die übrigen Entitäten nicht aufhalten.
            logger.exception("Ausfälle nicht geprüft · event=outage_trim_failed entity_id=%s", entity_id)
            trimmed = False
        _dequeue(index, entity_id)
        if trimmed or time.monotonic() > deadline:
            return


def trim_entity(data_dir: Path, index: Index, entity_id: str, tz: ZoneInfo) -> bool:
    """Kürzt die Ausfälle einer Entität um die Werte darin; der Aufrufer hält die Entitätssperre."""
    outages = index.list_value_outages(entity_id)
    if not outages:
        return False
    now = time.time()
    rows = list(cleanup.iter_raw_rows(
        data_dir, index, entity_id, outages[0][0], max(now if end is None else end for _start, end in outages), tz,
        extremes=True,
    ))
    stamps: list[float] = []
    for start, end in outages:
        inside = [
            row for row in rows
            if start < row[0] < (math.inf if end is None else end) and not rollup.is_carry(row)
            # Eine zusammengefasste Zeile kurz nach Beginn enthält noch Werte von davor.
            and (row[2] is None or row[0] - _LONGEST_WINDOW >= start)
        ]
        stamps += _measured(inside)
    return apply(data_dir, index, entity_id, stamps, tz) is not None


def _measured(rows: list[tuple]) -> list[float]:
    """Zeitstempel ohne die gleichbleibenden Werte an beiden Enden (Lebenszeichen vor und nach dem importierten Teil)."""
    def same(a: tuple, b: tuple) -> bool:
        return math.isclose(a[1], b[1], rel_tol=1e-9, abs_tol=1e-12)

    if all(same(row, rows[0]) for row in rows):
        return []
    first = next(i for i, row in enumerate(rows) if not same(row, rows[0])) - 1
    last = next(i for i in range(len(rows) - 1, -1, -1) if not same(rows[i], rows[-1])) + 1
    return [row[0] for row in rows[first:last + 1]]


def apply(data_dir: Path, index: Index, entity_id: str, stamps: list[float], tz: ZoneInfo) -> float | None:
    """Kürzt die Ausfälle um ``stamps`` und rechnet die betroffenen Archivmonate neu; liefert den frühesten Beginn."""
    changed_from = index.cut_value_outages(entity_id, stamps)
    if changed_from is not None:
        months = rollup.replace_months_from(data_dir, entity_id, changed_from, tz, index)
        logger.info(
            "Ausfall gekürzt, darin liegen Werte · event=outage_trimmed entity_id=%s months=%d", entity_id, months
        )
    return changed_from
