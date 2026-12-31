"""Prozessweiter Lese-Cache für die Monats-CSV des Hot Buffers (Roadmap 1.100, Zoom auf der Chart-Seite).

Jeder Zoomschritt liest Rohwerte aus dem laufenden Monat. Die Datei vollständig zu parsen kostete bei 242.000 Zeilen
(14 Tage im 5-s-Takt) rund 110 ms, Sortieren und Filtern nochmal etwa 50 ms — je Entität und Anfrage. Dieser Cache hält je
Datei die nach (ts, Wert) sortierten Zeitstempel und Werte als kompakte Zahlenfelder (16 Byte je Zeile), liest beim
nächsten Zugriff nur die seither angehängten Zeilen nach und gibt ein Fenster per Binärsuche heraus.

Der Cache ist nur eine Abkürzung: ``window()`` und ``last_before()`` liefern dasselbe wie das vollständige Lesen
(cleanup.read_rows_with_extremes() + Sortieren + Filtern) oder melden „nicht zuständig“, und dann gilt der alte Weg.

Wann die Datei als nur angehängt gilt: gleiche Inode, nicht kürzer als der gelesene Teil, und die ersten und letzten
64 Byte vor dem gelesenen Ende sind noch dieselben. Jedes andere Schreiben (atomares Neuschreiben beim Bereinigen,
Rotation, Verkürzen) ändert Inode, Länge oder diese Bytes und führt zum vollständigen Neulesen. Soft-Deletes stehen im
Index, nicht in der Datei, und werden vom Aufrufer wie bisher angewendet."""

from __future__ import annotations

import array
import io
import math
import threading
from bisect import bisect_left
from collections import OrderedDict
from collections.abc import Iterator
from pathlib import Path

import pyarrow as pa

from . import hotbuffer, timing

#: Höchstens so viele Zeilen insgesamt (16 Byte je Zeile, mit Min/Max mehr); ältere Dateien fliegen zuerst heraus.
MAX_CACHED_ROWS = 4_000_000
_SIGNATURE_BYTES = 64


class _Entry:
    __slots__ = ("ino", "size", "mtime_ns", "offset", "head", "tail", "ts", "val", "lo", "hi", "dirty", "rest", "unusable")

    def __init__(self) -> None:
        self.ino = 0
        self.size = 0
        self.mtime_ns = 0
        self.offset = 0          # bis hierher (nach dem letzten Zeilenumbruch) ist die Datei gelesen
        self.head = b""
        self.tail = b""
        self.ts = array.array("d")
        self.val = array.array("d")
        self.lo: array.array | None = None   # erst angelegt, wenn eine Zeile Min/Max trägt (NaN = keiner)
        self.hi: array.array | None = None
        self.dirty = False       # angehängte Zeilen liegen nicht in (ts, Wert)-Reihenfolge
        self.rest: list[tuple] = []  # Zeile ohne Zeilenumbruch am Ende: wie früher gelesen, aber nicht gemerkt
        self.unusable = False    # NaN-Zeitstempel/-Wert: die Sortierung wäre nicht mehr eindeutig


def _signatures(handle, offset: int) -> tuple[bytes, bytes]:
    handle.seek(0)
    head = handle.read(_SIGNATURE_BYTES)
    handle.seek(max(0, offset - _SIGNATURE_BYTES))
    return head, handle.read(min(offset, _SIGNATURE_BYTES))


def _records(chunk: bytes):
    if not chunk:
        return
    # newline=None: dieselbe Zeilenerkennung wie beim Lesen der Datei im Textmodus.
    yield from hotbuffer.records_from_lines(io.StringIO(chunk.decode("utf-8"), newline=None), Path("<hot-cache>"))


#: So viele Zeilen gibt CompactHotRows am Stück als Python-Tupel heraus.
_COMPACT_CHUNK_ROWS = 8192


class CompactHotRows:
    """Zeilen einer Hot-Datei für EINEN Durchgang der Wartung, als Zahlenfelder (16 Byte je Zeile) statt als Tupel.

    Die Ausreißer-Messung liest auch Entitäten mit Millionen Zeilen im laufenden Monat. Als Tupellisten samt sortierter
    Kopie waren das rund 230 Byte je Zeile (1,4 GB bei 6 Mio.), und das Sortieren in Python hielt die Aufnahme am Stück
    auf. Sortiert wird hier nur, wenn die Datei nicht schon in (ts, Wert)-Reihenfolge steht, und dann in Arrow, das
    andere Threads weiterrechnen lässt."""

    def __init__(self) -> None:
        self._files: dict[Path, tuple[array.array, array.array]] = {}

    def window(self, path: Path, start_ts: float, end_ts: float, extremes: bool = False) -> Iterator[tuple] | None:
        """Als ``hot_window_loader`` von cleanup.iter_raw_rows(); None (nicht zuständig) mit Min/Max."""
        if extremes:
            return None
        if path not in self._files:
            self._files[path] = self._load(path)
        times, values = self._files[path]
        return self._rows(times, values, bisect_left(times, start_ts), bisect_left(times, end_ts))

    @staticmethod
    def _rows(times, values, first: int, last: int) -> Iterator[tuple]:
        for start in range(first, last, _COMPACT_CHUNK_ROWS):
            stop = min(start + _COMPACT_CHUNK_ROWS, last)
            yield from zip(times[start:stop], values[start:stop])

    @staticmethod
    def _load(path: Path) -> tuple[array.array, array.array]:
        times, values = array.array("d"), array.array("d")
        ordered = True
        last_ts = last_value = -math.inf
        with timing.phase("hot_read"):
            for ts, value, _event_id, _low, _high in hotbuffer.iter_records(path):
                if ts < last_ts or (ts == last_ts and value < last_value):
                    ordered = False
                last_ts, last_value = ts, value
                times.append(ts)
                values.append(value)
        timing.count("hot_rows", len(times))
        if not ordered:
            with timing.phase("sort"):
                times, values = _sorted_columns(times, values)
        return times, values


def _sorted_columns(times: array.array, values: array.array) -> tuple[array.array, array.array]:
    columns = [
        pa.Array.from_buffers(pa.float64(), len(column), [None, pa.py_buffer(column)]) for column in (times, values)
    ]
    table = pa.table(columns, names=["ts", "value"]).sort_by([("ts", "ascending"), ("value", "ascending")])
    result = []
    for name in ("ts", "value"):
        column = array.array("d")
        for chunk in table.column(name).chunks:
            data = memoryview(chunk.buffers()[1]).cast("B")
            column.frombytes(data[chunk.offset * 8:(chunk.offset + len(chunk)) * 8])
        result.append(column)
    return result[0], result[1]


class HotRowsCache:
    def __init__(self, max_rows: int = MAX_CACHED_ROWS) -> None:
        self._max_rows = max_rows
        self._lock = threading.RLock()
        self._entries: OrderedDict[Path, _Entry] = OrderedDict()

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    # --- Aufbau -------------------------------------------------------------------------------------------------

    def _fresh_entry(self, path: Path) -> _Entry | None:
        """Der auf den Stand der Datei gebrachte Eintrag, oder None, wenn es die Datei nicht gibt."""
        try:
            stat = path.stat()
        except FileNotFoundError:
            self._entries.pop(path, None)
            return None
        entry = self._entries.get(path)
        if entry is not None and (entry.ino, entry.size, entry.mtime_ns) == (stat.st_ino, stat.st_size, stat.st_mtime_ns):
            self._entries.move_to_end(path)
            return entry
        with path.open("rb") as handle:
            if (
                entry is not None and entry.ino == stat.st_ino and stat.st_size >= entry.offset
                and _signatures(handle, entry.offset) == (entry.head, entry.tail)
            ):
                self._read_more(entry, handle)
            else:
                entry = _Entry()
                self._read_more(entry, handle)
                self._entries[path] = entry
            entry.ino, entry.size, entry.mtime_ns = stat.st_ino, stat.st_size, stat.st_mtime_ns
        self._entries.move_to_end(path)
        self._evict(keep=path)
        return entry

    def _read_more(self, entry: _Entry, handle) -> None:
        handle.seek(entry.offset)
        data = handle.read()
        cut = data.rfind(b"\n") + 1
        self._append(entry, data[:cut])
        entry.rest = list(_records(data[cut:]))
        entry.offset += cut
        entry.head, entry.tail = _signatures(handle, entry.offset)

    @staticmethod
    def _append(entry: _Entry, chunk: bytes) -> None:
        last = (entry.ts[-1], entry.val[-1]) if len(entry.ts) else None
        for ts, value, _event_id, low, high in _records(chunk):
            if math.isnan(ts) or math.isnan(value):
                entry.unusable = True
            key = (ts, value)
            if last is not None and key < last:
                entry.dirty = True
            last = key
            if entry.lo is None and (low is not None or high is not None):
                entry.lo = array.array("d", [math.nan]) * len(entry.ts)
                entry.hi = array.array("d", [math.nan]) * len(entry.ts)
            entry.ts.append(ts)
            entry.val.append(value)
            if entry.lo is not None:
                entry.lo.append(math.nan if low is None else low)
                entry.hi.append(math.nan if high is None else high)

    @staticmethod
    def _sort(entry: _Entry) -> None:
        order = sorted(range(len(entry.ts)), key=lambda i: (entry.ts[i], entry.val[i]))
        entry.ts = array.array("d", (entry.ts[i] for i in order))
        entry.val = array.array("d", (entry.val[i] for i in order))
        if entry.lo is not None:
            entry.lo = array.array("d", (entry.lo[i] for i in order))
            entry.hi = array.array("d", (entry.hi[i] for i in order))
        entry.dirty = False

    def _evict(self, keep: Path) -> None:
        total = sum(len(e.ts) for e in self._entries.values())
        for path in list(self._entries):
            if total <= self._max_rows or len(self._entries) <= 1:
                break
            if path == keep:
                continue
            total -= len(self._entries.pop(path).ts)

    # --- Abfragen -----------------------------------------------------------------------------------------------

    def window(self, path: Path, start_ts: float, end_ts: float, extremes: bool) -> list[tuple] | None:
        """Zeilen mit start_ts <= ts < end_ts, nach (ts, Wert) sortiert, als (ts, Wert) bzw. mit ``extremes`` als
        (ts, Wert, min, max) — dasselbe wie die ganze Datei zu lesen, zu sortieren und zu filtern. None: nicht
        zuständig (kein Cache-Weg), dann gilt das vollständige Lesen."""
        with self._lock:
            entry = self._fresh_entry(path)
            if entry is None:
                return []
            if entry.unusable:
                return None
            if entry.dirty:
                self._sort(entry)
            first = bisect_left(entry.ts, start_ts)
            last = bisect_left(entry.ts, end_ts)
            times, values = entry.ts[first:last], entry.val[first:last]
            if not extremes:
                rows = list(zip(times, values))
            elif entry.lo is None:
                rows = [(t, v, None, None) for t, v in zip(times, values)]
            else:
                rows = [
                    (t, v, None if lo != lo else lo, None if hi != hi else hi)
                    for t, v, lo, hi in zip(times, values, entry.lo[first:last], entry.hi[first:last])
                ]
            extra = [
                (r[0], r[1], r[3], r[4]) if extremes else (r[0], r[1])
                for r in entry.rest if start_ts <= r[0] < end_ts
            ]
            if extra:
                rows = sorted(rows + extra, key=lambda r: (r[0], r[1]))
            return rows

    def last_before(self, path: Path, before_ts: float) -> tuple[float, float] | None | bool:
        """Das größte (ts, Wert)-Paar mit ts < before_ts (ohne Soft-Deletes), None ohne ein solches, False: nicht
        zuständig."""
        with self._lock:
            entry = self._fresh_entry(path)
            if entry is None:
                return None
            if entry.unusable:
                return False
            if entry.dirty:
                self._sort(entry)
            index = bisect_left(entry.ts, before_ts)
            best = (entry.ts[index - 1], entry.val[index - 1]) if index > 0 else None
            for r in entry.rest:
                if r[0] < before_ts and (best is None or (r[0], r[1]) > best):
                    best = (r[0], r[1])
            return best


#: Der eine Cache des Prozesses; Tests leeren ihn mit clear().
SHARED = HotRowsCache()
