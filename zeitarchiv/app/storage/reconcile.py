"""Prüft und repariert den abgeleiteten SQLite-Speicherindex.

Parquet-Dateien und Hot Buffer sind die Quelle der Wahrheit. ``entities`` hält
deren Kennzahlen nur als schnellen Cache für Listen und Statistik. Diese
Prüfung rekonstruiert den Cache ohne Rohwerte oder Rollups zu verändern.
"""

from __future__ import annotations

import logging
import math
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from ..limits import MAX_EVENT_TS
from . import hotbuffer
from .index import Index, resolution_seconds
from .paths import entity_dir, parquet_files, storage_area_dir

logger = logging.getLogger(__name__)


def _plausible(ts: float) -> bool:
    return math.isfinite(ts) and ts <= MAX_EVENT_TS


def _parquet_bounds(parquet_file: pq.ParquetFile, label: str = "") -> tuple[float | None, float | None]:
    """Liest Zeitgrenzen bevorzugt aus Metadaten, mit sicherem Spalten-Fallback.

    Ein Zeitstempel nach 2100 (oder nicht endlich) zählt nicht als Grenze: Eine einzelne Unsinnszeile in der Datei
    würde sonst über den Abgleich in ``entities.first_ts``/``last_ts`` landen und Seiten mit einem 500 scheitern
    lassen. Liegt eine Grenze der Statistik außerhalb, wird die Spalte gelesen und nur der plausible Teil gewertet;
    die Zeile selbst bleibt in der Datei (Abfragen filtern nach Zeitfenster und treffen sie nicht)."""
    metadata = parquet_file.metadata
    ts_index = parquet_file.schema_arrow.names.index("ts")
    minima: list[float] = []
    maxima: list[float] = []
    for group_index in range(metadata.num_row_groups):
        stats = metadata.row_group(group_index).column(ts_index).statistics
        if stats is not None and stats.has_min_max and _plausible(float(stats.min)) and _plausible(float(stats.max)):
            minima.append(float(stats.min))
            maxima.append(float(stats.max))
            continue
        column = parquet_file.read_row_group(group_index, columns=["ts"]).column("ts")
        values = column.to_pylist()
        present = [float(value) for value in values if value is not None]
        good = [value for value in present if _plausible(value)]
        if len(good) != len(present):
            logger.warning(
                "Zeitstempel nach 2100 in einer Archivdatei übersprungen · event=archive_implausible_ts "
                "file=%s rows=%d", label, len(present) - len(good),
            )
        if good:
            minima.append(min(good))
            maxima.append(max(good))
    return (min(minima), max(maxima)) if minima else (None, None)


def _entity_storage_stats(data_dir: Path, entity_id: str) -> dict:
    archive_dir = entity_dir(data_dir, "archive", entity_id)
    archive_files = parquet_files(archive_dir)
    row_count = 0
    size_bytes = 0
    first_values: list[float] = []
    last_values: list[float] = []

    for path in archive_files:
        parquet_file = pq.ParquetFile(path)
        row_count += parquet_file.metadata.num_rows
        size_bytes += path.stat().st_size
        first_ts, last_ts = _parquet_bounds(parquet_file, f"{entity_id}/{path.name}")
        if first_ts is not None:
            first_values.append(first_ts)
            last_values.append(last_ts)

    hot_dir = storage_area_dir(data_dir, "hot")
    hot_files = sorted(hot_dir.glob(f"{entity_id}-*.csv")) if hot_dir.exists() else []
    corrupt_line_count = 0
    corrupt_months: list[str] = []
    for path in hot_files:
        hot_count = 0
        hot_first: float | None = None
        hot_last: float | None = None
        file_corrupt_lines: list[str] = []
        for ts, _value, _event_id, _min_value, _max_value in hotbuffer.iter_records(
            path, corrupt_lines=file_corrupt_lines
        ):
            hot_count += 1
            hot_first = ts if hot_first is None else min(hot_first, ts)
            hot_last = ts if hot_last is None else max(hot_last, ts)
        row_count += hot_count
        if hot_first is not None:
            first_values.append(hot_first)
            last_values.append(hot_last)
        if file_corrupt_lines:
            corrupt_line_count += len(file_corrupt_lines)
            # Dateiname ist {entity_id}-{YYYY-MM}.csv (siehe paths.py) — der
            # Glob oben garantiert das Präfix, also reicht ein fester Schnitt
            # statt einer erneuten Validierung.
            corrupt_months.append(path.stem[len(entity_id) + 1:])

    return {
        "row_count": row_count,
        # Bestehende Semantik: size_bytes beschreibt das komprimierte Archiv;
        # der laufende, unkomprimierte Hot Buffer wird separat ausgewiesen.
        "size_bytes": size_bytes,
        "first_ts": min(first_values) if first_values else None,
        "last_ts": max(last_values) if last_values else None,
        "archive_files": len(archive_files),
        "hot_files": len(hot_files),
        # Übersprungene, nicht mehr rekonstruierbare Hot-Buffer-Zeilen (siehe
        # hotbuffer.iter_records) — zählt und verortet hier mit, damit ein
        # Datenverlust nicht lautlos im Log verschwindet, sondern im
        # Abgleichsbericht auftaucht (audit_storage_metadata() sammelt daraus
        # "corrupted", inklusive der betroffenen Monate).
        "corrupt_line_count": corrupt_line_count,
        "corrupt_months": corrupt_months,
    }


def _timestamps_equal(left: float | None, right: float | None) -> bool:
    if left is None or right is None:
        return left is right
    return abs(left - right) < 0.001


def _window_end_equal(indexed: float | None, actual: float | None, interval: int | None) -> bool:
    """Wie _timestamps_equal, nur dass bei einer Entität mit Auflösung auch das Fensterende gilt.

    Der Index merkt sich den Zeitstempel des Rohwerts (record_write), die zusammengefasste Zeile in
    der Datei trägt das Ende ihres Fensters (resolution.collapse_pending_window). Das ist kein
    Fehler: erst ein Wert zwischen Rohwert und Fensterende gilt als gleich."""
    if _timestamps_equal(indexed, actual):
        return True
    if interval is None or indexed is None or actual is None:
        return False
    return indexed <= actual <= math.ceil(indexed / interval) * interval + 0.001


def audit_storage_metadata(
    data_dir: Path,
    index: Index,
    tz: ZoneInfo,
    *,
    entity_ids: list[str] | None = None,
    repair: bool = False,
) -> dict:
    """Prüft alle oder ausgewählte Entitäten und repariert optional atomar.

    ``tz`` gehört bewusst zur Signatur der zentralen Speicherprüfung, auch wenn
    die Dateinamen bereits Monatsangaben tragen. Dadurch bleibt der Aufruf an
    allen Storage-Lebenszykluspunkten eindeutig und kann später ohne API-Bruch
    auch kalendarische Validierungen ergänzen.
    """
    del tz
    wanted = set(entity_ids) if entity_ids is not None else None
    entities = [
        entity for entity in index.list_entities()
        if wanted is None or entity["entity_id"] in wanted
    ]
    mismatches: list[dict] = []
    errors: list[dict] = []
    corrupted: list[dict] = []

    for entity in entities:
        entity_id = entity["entity_id"]
        try:
            actual = _entity_storage_stats(data_dir, entity_id)
        except (OSError, ValueError, KeyError, IndexError) as exc:
            errors.append({"entity_id": entity_id, "error": str(exc) or exc.__class__.__name__})
            continue

        # Unabhängig von changed_fields unten erfasst: eine übersprungene
        # kaputte Zeile kann den row_count zufällig unverändert lassen (z. B.
        # wenn deleted_count das bereits ausgleicht) und würde sonst gar
        # nicht erst als mismatch auftauchen, obwohl Daten verloren gingen.
        if actual.get("corrupt_line_count"):
            corrupted.append({
                "entity_id": entity_id,
                "friendly_name": entity["friendly_name"],
                "corrupt_line_count": actual["corrupt_line_count"],
                "months": actual.get("corrupt_months", []),
            })

        deleted_count = int(entity["deleted_count"] or 0)
        indexed_rows = int(entity["row_count"] or 0)
        actual_rows = int(actual["row_count"])
        changed_fields = []
        if indexed_rows != actual_rows:
            changed_fields.append("row_count")
        if int(entity["size_bytes"] or 0) != int(actual["size_bytes"]):
            changed_fields.append("size_bytes")
        # Nur Standard-Entitäten werden fensterweise zusammengefasst (siehe ingestion.py).
        interval = resolution_seconds(entity["resolution"]) if entity["aggregation_type"] == "standard" else None
        if not _window_end_equal(entity["first_ts"], actual["first_ts"], interval):
            changed_fields.append("first_ts")
        if not _window_end_equal(entity["last_ts"], actual["last_ts"], interval):
            changed_fields.append("last_ts")
        if not changed_fields:
            continue

        # Der Index trägt einen Unsinnswert (z. B. nach einem älteren Fehler): Abgleich beim Start heilt ihn,
        # ein Hinweis im Protokoll macht das nachvollziehbar.
        bad = [name for name in ("first_ts", "last_ts") if entity[name] is not None and not _plausible(entity[name])]
        if bad:
            logger.warning(
                "Unsinnige Zeitstempelgrenze im Index %s · event=index_implausible_ts entity=%s fields=%s",
                "wird repariert" if repair else "gefunden", entity_id, ",".join(bad),
            )

        mismatches.append({
            "entity_id": entity_id,
            "friendly_name": entity["friendly_name"],
            "deleted_count": deleted_count,
            "indexed_row_count": indexed_rows,
            "actual_row_count": actual_rows,
            "indexed_visible_rows": max(0, indexed_rows - deleted_count),
            "actual_visible_rows": max(0, actual_rows - deleted_count),
            "indexed_size_bytes": int(entity["size_bytes"] or 0),
            "actual_size_bytes": int(actual["size_bytes"]),
            "indexed_first_ts": entity["first_ts"],
            "actual_first_ts": actual["first_ts"],
            "indexed_last_ts": entity["last_ts"],
            "actual_last_ts": actual["last_ts"],
            "changed_fields": changed_fields,
        })

    if repair and mismatches:
        index.replace_entity_storage_stats(mismatches)

    return {
        "checked_at": time.time(),
        "entities_checked": len(entities),
        "mismatches": mismatches,
        "errors": errors,
        "corrupted": corrupted,
        "repaired": bool(repair and mismatches),
    }
