"""Kürzt gespeicherte Ausfälle, in denen importierte Werte liegen, nach jedem Import.

Die Mittelwerte nach Dauer lassen einen Ausfall aus (rollup.compute_duration_rollup). Bliebe er nach einem Import stehen,
zeigte „Werte bearbeiten“ alle Werte, Verlauf und Charts aber keinen.

Im Ausfall liegen auch Lebenszeichen (heartbeat_auto.py): der letzte Wert von davor, von der App selbst geschrieben. Sie
sind keine Messung und lassen sich nachträglich nicht sicher von importierten Werten unterscheiden: Die Event-ID fehlt
zusammengefassten Zeilen und Monaten, die eine frühere Version umgeschrieben hat. Deshalb kürzen nur die Zeitstempel des
Imports. Eine Suche im Bestand müsste raten und könnte echte Ausfälle löschen.

Um jede andere Zeile bleibt der Ausfall bis zum nächsten belegten Wert stehen. Gelöscht oder markiert wird nichts."""

from __future__ import annotations

import logging
import math
import time
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from . import hotbuffer, rollup
from .index import MIN_VALUE_OUTAGE_SECONDS, Index, heartbeat_seconds, resolution_seconds
from .paths import entity_dir, parquet_files, storage_area_dir

logger = logging.getLogger(__name__)

#: Längstes Fenster der Auflösungsstufen, falls die eingestellte Länge nicht mehr bekannt ist (jetzt Rohwerte).
_LONGEST_WINDOW = 3600.0
#: Abstand, mit dem ein Reststück vor einer unbelegten Zeile beginnt (sie muss echt darin liegen).
_BEFORE_ROW = 0.001


def _markers(data_dir: Path, entity_id: str) -> list[Path]:
    """Leere Marker vorhandener Archivmonate; solche mit Inhalt gehören zu einem unterbrochenen Purge."""
    folder = entity_dir(data_dir, "archive", entity_id)
    return [
        marker for marker in sorted(folder.glob(f"????-??{rollup.PENDING_SUFFIX}"))
        if marker.stat().st_size == 0 and marker.with_suffix(".parquet").exists()
    ]


@dataclass
class _Row:
    valid_from: float
    ts: float
    value: float
    proven: bool  # durch einen Zeitstempel des Imports belegt


@dataclass
class _Outage:
    start: float
    end: float | None
    rows: list[_Row] = field(default_factory=list)
    held_until: float = -math.inf  # so lange gilt ein importierter Wert von kurz davor hinein


def _same(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def _months(data_dir: Path, entity_id: str, first: str, now_label: str) -> Iterator[tuple[str, list[tuple]]]:
    """(Monat, Zeilen (ts, value, event_id, min, max)) aufsteigend; dieselbe Wahl zwischen Archiv und Hot-Datei wie
    cleanup.iter_raw_rows(), als gelöscht Markiertes ist noch dabei."""
    paths = {path.stem: path for path in parquet_files(entity_dir(data_dir, "archive", entity_id), "????-??.parquet")}
    paths.pop(now_label, None)
    for path in storage_area_dir(data_dir, "hot").glob(f"{entity_id}-????-??.csv"):
        paths.setdefault(path.stem[len(entity_id) + 1:], path)
    for label in sorted(label for label in paths if label >= first):
        path = paths[label]
        if path.suffix == ".parquet":
            table = pq.read_table(path)
            empty = [None] * table.num_rows
            rows = list(zip(*(
                table.column(name).to_pylist() if name in table.column_names else empty
                for name in ("ts", "value", "event_id", "min_value", "max_value")
            ), strict=True))
        else:
            rows = list(hotbuffer.iter_records(path))
        rows.sort(key=lambda row: row[0])
        yield label, rows


def _scan(
    data_dir: Path, index: Index, entity_id: str, tz: ZoneInfo, now: float, imported: list[tuple],
) -> list[_Outage]:
    """Die Ausfälle einer Entität mit den Zeilen darin."""
    outages = [_Outage(start, end) for start, end in index.list_value_outages(entity_id)]
    entity = index.get_entity(entity_id)
    if not outages or entity is None:
        return []
    points = _evidence(outages, imported, heartbeat_seconds(entity["value_filter_heartbeat"]))
    if not points:
        return []
    stamps = [point[0] for point in points]
    known = set(stamps)
    first = datetime.fromtimestamp(outages[0].start, tz)
    deleted = index.get_deleted_counts(entity_id, 0.0, math.inf)
    position = 0
    held_until = -math.inf
    now_label = datetime.fromtimestamp(now, tz).strftime("%Y-%m")
    for label, rows in _months(data_dir, entity_id, first.strftime("%Y-%m"), now_label):
        compacted = index.get_compacted_month(entity_id, int(label[:4]), int(label[5:7]))
        window = resolution_seconds(compacted["target_resolution"] if compacted is not None else entity["resolution"])
        for ts, value, event_id, low, high in rows:
            while position < len(outages) and (outages[position].end or math.inf) <= ts:
                position += 1
            outage = outages[position] if position < len(outages) and outages[position].start < ts else None
            resolved = low is not None
            if outage is None or ts > now:
                if ts not in deleted:
                    # Ein gekürzter offener Ausfall kann genau auf dem letzten importierten Wert beginnen.
                    ours = ts in known or event_id is None and position < len(outages) and outages[position].start == ts
                    held_until = _limit(ts, value) if ours else -math.inf
                continue
            if not outage.rows:
                outage.held_until = held_until
            span = (window or _LONGEST_WINDOW) if resolved else 0.0
            if rollup.is_carry((ts, value, low)):  # Haltezeile: gehört zum Fenster davor
                proven = outage.rows[-1].proven if outage.rows else False
            elif event_id is not None or ts in deleted:
                proven = False
            elif resolved:
                # Belegt, wenn Werte des Imports darin aufgegangen sind. Ein zusammengefasstes Lebenszeichen daneben
                # verrät sich am Wert; gleicht er den importierten, ist es ohne Folgen.
                inside = points[bisect_right(stamps, max(ts - span, outage.start)):bisect_right(stamps, ts)]
                proven = ts in known or bool(inside) and _fits(low, high, inside)
            else:
                proven = ts in known
            outage.rows.append(_Row(ts - span, ts, value, proven))
            held_until = _limit(ts, value) if proven else -math.inf
    return outages


def _fits(low: float, high: float | None, inside: list[tuple[float, float]]) -> bool:
    """Ob Min und Max einer zusammengefassten Zeile zwischen den importierten Werten liegen."""
    values = [value for _ts, value in inside]
    smallest, largest = min(values), max(values)
    top = low if high is None else high
    return (low > smallest or _same(low, smallest)) and (top < largest or _same(top, largest))


def _evidence(outages: list[_Outage], imported: list[tuple], heartbeat: int) -> list[tuple[float, float]]:
    """(Zeitstempel, Wert) des Imports, sortiert; leer, wenn keiner in einem Ausfall belegt ist.

    Ein Import kann selbst Lebenszeichen enthalten (eigener Export, Übertragen einer Entität). Sind alle Werte in einem
    Ausfall gleich und liegen sie im Abstand des Lebenszeichens, belegen sie nichts."""
    points = sorted((row[0], row[1]) for row in imported)
    stamps = [ts for ts, _value in points]
    dropped: set[float] = set()
    found = False
    for outage in outages:
        inside = points[bisect_right(stamps, outage.start):None if outage.end is None else bisect_left(stamps, outage.end)]
        if len(inside) > 1 and all(
            _same(a[1], b[1]) and 0.9 * heartbeat <= b[0] - a[0] <= 1.2 * heartbeat for a, b in pairwise(inside)
        ):
            dropped.update(ts for ts, _value in inside)
        elif inside:
            found = True
    return [point for point in points if point[0] not in dropped] if found else []


def _limit(ts: float, value: float) -> float:
    return ts + (rollup.HOLD_LIMIT_ZERO_SECONDS if value == 0 else rollup.HOLD_LIMIT_SECONDS)


def _remaining(outage: _Outage, now: float) -> list[tuple[float, float | None]]:
    """Was vom Ausfall bleibt. Ein belegter Wert gilt bis zum nächsten, höchstens so lange wie ohne Ausfallmeldung: So
    erscheinen auch Tageswerte, und ein langes Loch zwischen importierten Werten bleibt Ausfall. Vor einer unbelegten
    Zeile endet er; ein Rest mit einer solchen Zeile bleibt auch dann stehen, wenn er kurz ist."""
    rest: list[tuple[float, float | None]] = []
    cursor = max(outage.start, outage.held_until)
    last = outage.start
    must_keep = False
    for row in outage.rows:
        if not row.proven:
            cursor = max(min(cursor, row.valid_from - _BEFORE_ROW), outage.start)
            must_keep = True
            continue
        if row.valid_from > cursor and (must_keep or row.valid_from - cursor >= MIN_VALUE_OUTAGE_SECONDS):
            rest.append((cursor, row.valid_from))
        cursor, last, must_keep = _limit(row.ts, row.value), row.ts, False
    if outage.end is None:
        # Nie in der Zukunft, sonst könnte der nächste empfangene Wert den offenen Ausfall nicht beenden. Auch nicht
        # „jetzt“: Ein Wert, der während des Imports eintraf, trägt einen Zeitstempel kurz davor.
        rest.append((last if cursor > now else cursor, None))
    elif outage.end > cursor and (must_keep or outage.end - cursor >= MIN_VALUE_OUTAGE_SECONDS):
        rest.append((cursor, outage.end))
    return rest


def trim_after_import(data_dir: Path, index: Index, entity_id: str, tz: ZoneInfo, imported: list[tuple]) -> None:
    """Letzter Schritt eines Imports. Die Werte stehen schon: Ein Fehler hier lässt ihn nicht scheitern. Der Ausfall
    bleibt dann stehen, und ein erneuter Import holt es nach."""
    try:
        trim_entity(data_dir, index, entity_id, tz, imported)
    except Exception:
        logger.exception("Ausfälle nach dem Import nicht gekürzt · event=outage_trim_failed entity_id=%s", entity_id)


def trim_entity(data_dir: Path, index: Index, entity_id: str, tz: ZoneInfo, imported: list[tuple]) -> None:
    """Kürzt die Ausfälle einer Entität um die Zeilen (ts, value, …) des Imports und rechnet die Archivmonate ab dort neu.

    Der Aufrufer hält die Entitätssperre. Reihenfolge für einen Abbruch: erst die Marker aller betroffenen Monate
    (rollup.repair_pending holt sie beim Start nach), dann der Index, dann die Rollups."""
    entity = index.get_entity(entity_id)
    if entity is None or entity["aggregation_type"] != "standard":
        return
    now = time.time()
    remaining: dict[float, list[tuple[float, float | None]]] = {}
    for outage in _scan(data_dir, index, entity_id, tz, now, imported):
        if any(row.proven for row in outage.rows):
            rest = _remaining(outage, now)
            if rest != [(outage.start, outage.end)]:
                remaining[outage.start] = rest

    if remaining:
        first = datetime.fromtimestamp(min(remaining), tz).strftime("%Y-%m")
        for path in parquet_files(entity_dir(data_dir, "archive", entity_id), "????-??.parquet"):
            if path.stem >= first:
                # Vorhandene Marker können Angaben eines unterbrochenen Purge tragen; touch() lässt sie stehen.
                path.with_suffix(rollup.PENDING_SUFFIX).touch()
        index.replace_value_outages(entity_id, remaining)
    months = _rebuild_marked(data_dir, index, entity_id, tz)
    if remaining:
        logger.info(
            "Ausfall gekürzt, darin liegen Werte · event=outage_trimmed entity_id=%s outages=%d months=%d",
            entity_id, len(remaining), months,
        )


def _rebuild_marked(data_dir: Path, index: Index, entity_id: str, tz: ZoneInfo) -> int:
    """Rechnet die Monate mit leerem Marker neu, auch die aus einem gescheiterten früheren Versuch."""
    count = 0
    for marker in _markers(data_dir, entity_id):
        path = marker.with_suffix(".parquet")
        year, month = int(path.stem[:4]), int(path.stem[5:7])
        rollup.replace_month(data_dir, entity_id, "standard", pq.read_table(path), year, month, tz, index=index)
        # Der gescheiterte Versuch kann vor dem Folgemonat abgebrochen sein; mit dem Marker ginge das sonst verloren.
        rollup._replace_following_month(data_dir, entity_id, "standard", year, month, tz, index)
        marker.unlink(missing_ok=True)
        count += 1
    return count
