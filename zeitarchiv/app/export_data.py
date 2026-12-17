"""Daten- und Dateilogik des CSV-/ZIP-Exports (Routen: export_routes.py).

Der Export liefert je Entität eine CSV (``timestamp,unix_ts,value``), bei mehreren
Entitäten automatisch als ZIP mit je einer CSV. Zeitraum und Auflösung sind
optional: ohne beides kommt die komplette Rohdaten-Historie wie bisher.

Die Form ist wählbar (CsvFormat): Datum und Uhrzeit getrennt, Unix-Zeit abwählbar,
Trennzeichen und Dezimalzeichen, UTF-8-Kennung für Excel. Mehrere Entitäten lassen
sich zusätzlich in einer gemeinsamen Datei ausgeben, "wide" (eine Spalte je Entität,
eine Zeile je Zeitpunkt; nur mit fester Auflösung, damit alle Reihen dasselbe Raster
haben) oder "long" (eine Zeile je Wert mit Entität und Einheit). Der Standard
(CsvFormat()) ist byteidentisch mit der Datei von früher.

Zeilenzahl vorab: Das Limit (MAX_EXPORT_ROWS) gilt je Datei. Für den Assistenten
und die Sperre vor dem Download braucht es die Zeilenzahl, bevor eine Zeile
gelesen wird. Ganze Monate liefert die Parquet-Metadaten-Zählung (archivierte
Monate) beziehungsweise die Zeilenzahl der Hot-Datei (laufender Monat) exakt;
nur ein angeschnittener Randmonat wird anteilig nach Zeit gerechnet. Zur Löschung
markierte Datensätze sind nicht abgezogen — die Zahl ist eine Schätzung, die das
Limit höchstens knapp überschätzt. Beim Streamen gilt das Limit zusätzlich hart
(ResultLimitExceeded)."""

from __future__ import annotations

import heapq
import itertools
import math
import queue
import re
import threading
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from .i18n import tr
from .storage import cleanup, query, rollup
from .storage.hotbuffer import hot_path
from .storage.index import Index, resolution_seconds
from .storage.paths import entity_dir

RESOLUTIONS = ("raw", "minute", "hour", "day")
_BUCKET_SECONDS = {"minute": 60, "hour": 3600, "day": 86400}
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CSV_HEADER = "timestamp,unix_ts,value\r\n"
# Zustands-Entitäten: der Rohwert als Text statt der Indexzahl, die nur in der
# Zuordnung der Entität etwas bedeutet. So lässt sich die Datei auch wieder
# einlesen (CSV-Import in eine Zustands-Entität).
STATE_CSV_HEADER = "timestamp,unix_ts,state\r\n"
_CHUNK_ROWS = 5000


def parse_day(text: str | None, tz: ZoneInfo) -> float | None:
    """'JJJJ-MM-TT' → Beginn dieses Tages (lokal) als Zeitstempel; leer → None."""
    if not text:
        return None
    if not _DATE_RE.match(text):
        raise ValueError(tr("Ungültiges Datum"))
    try:
        day = date.fromisoformat(text)
    except ValueError as err:
        raise ValueError(tr("Ungültiges Datum")) from err
    return datetime(day.year, day.month, day.day, tzinfo=tz).timestamp()


def parse_period(start: str | None, end: str | None, tz: ZoneInfo) -> tuple[float | None, float | None]:
    """Zeitraum als halboffenes Intervall [start, end): das Enddatum zählt noch mit."""
    start_ts = parse_day(start, tz)
    end_day = parse_day(end, tz)
    end_ts = None
    if end_day is not None:
        end_date = datetime.fromtimestamp(end_day, tz).date() + timedelta(days=1)
        end_ts = datetime(end_date.year, end_date.month, end_date.day, tzinfo=tz).timestamp()
    if start_ts is not None and end_ts is not None and end_ts <= start_ts:
        raise ValueError(tr("Das Enddatum liegt vor dem Startdatum"))
    return start_ts, end_ts


def entity_window(entity, start_ts: float | None, end_ts: float | None) -> tuple[float, float] | None:
    """Zeitfenster der Entität im gewünschten Zeitraum; None, wenn nichts darin liegt."""
    first_ts, last_ts = entity["first_ts"], entity["last_ts"]
    if first_ts is None or last_ts is None:
        return None
    window_start = first_ts if start_ts is None else max(first_ts, start_ts)
    window_end = last_ts + 1 if end_ts is None else min(last_ts + 1, end_ts)
    if window_end <= window_start:
        return None
    return window_start, window_end


def _month_spans(start_ts: float, end_ts: float, tz: ZoneInfo) -> Iterator[tuple[int, int, float, float]]:
    first = datetime.fromtimestamp(start_ts, tz)
    last = datetime.fromtimestamp(end_ts, tz)
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
        yield (
            year,
            month,
            datetime(year, month, 1, tzinfo=tz).timestamp(),
            datetime(next_year, next_month, 1, tzinfo=tz).timestamp(),
        )
        year, month = next_year, next_month


#: Zeilen je Monatsdatei, gültig solange Änderungszeit und Größe gleich bleiben. Ohne den Cache öffnete jede
#: Schätzung (jede Änderung der Auswahl oder des Zeitraums im Assistenten) je Entität und Monat eine Datei:
#: ein Jahr über 178 Entitäten 0,2–0,5 s, drei Jahre fast 1 s. Ein stat() kostet einen Bruchteil davon.
_MONTH_ROWS_CACHE: dict[Path, tuple[int, int, int]] = {}
#: Obergrenze der Einträge (je Eintrag ein Pfad und drei Zahlen); darüber fängt der Cache von vorn an.
_MONTH_ROWS_CACHE_MAX = 50_000


def _cached_rows(path: Path, count: Callable[[Path], int]) -> int:
    try:
        stat = path.stat()
    except FileNotFoundError:
        _MONTH_ROWS_CACHE.pop(path, None)
        return 0
    cached = _MONTH_ROWS_CACHE.get(path)
    if cached is not None and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]
    rows = count(path)
    if len(_MONTH_ROWS_CACHE) >= _MONTH_ROWS_CACHE_MAX:
        _MONTH_ROWS_CACHE.clear()
    _MONTH_ROWS_CACHE[path] = (stat.st_mtime_ns, stat.st_size, rows)
    return rows


def _hot_file_rows(path: Path) -> int:
    with path.open("rb") as handle:
        return sum(1 for line in handle if line.strip())


def _archive_rows(path: Path) -> int:
    return int(pq.ParquetFile(path).metadata.num_rows)


def _month_rows(
    data_dir: Path, entity_id: str, year: int, month: int, tz: ZoneInfo, now_month: str, archive_dir: Path,
) -> int:
    key = f"{year:04d}-{month:02d}"
    if key == now_month:
        path = hot_path(data_dir, entity_id, datetime(year, month, 15, tzinfo=tz).timestamp(), tz)
        return _cached_rows(path, _hot_file_rows)
    return _cached_rows(archive_dir / f"{key}.parquet", _archive_rows)


def estimate_raw_rows(
    data_dir: Path, entity_id: str, window: tuple[float, float], tz: ZoneInfo, now: datetime | None = None
) -> int:
    now_month = (now or datetime.now(tz)).strftime("%Y-%m")
    # Einmal je Entität statt je Monat: entity_dir() prüft den Pfad mit realpath gegen Symlink-Ausbrüche, das
    # war mit dem Cache der größte Posten (0,7 von 0,8 s für drei Jahre über 178 Entitäten).
    archive_dir = entity_dir(data_dir, "archive", entity_id)
    window_start, window_end = window
    total = 0.0
    for year, month, month_start, month_end in _month_spans(window_start, window_end, tz):
        overlap = min(window_end, month_end) - max(window_start, month_start)
        if overlap <= 0:
            continue
        rows = _month_rows(data_dir, entity_id, year, month, tz, now_month, archive_dir)
        total += rows * (1.0 if overlap >= month_end - month_start else overlap / (month_end - month_start))
    return math.ceil(total)


def _indexed_rows(entity) -> int | None:
    """Rohwerte laut Index (ohne zur Löschung markierte), wenn der Zeitraum die ganze Historie umfasst.
    Spart je Monat das Öffnen einer Parquet-Datei: "Alles" über 178 Entitäten las sonst ~4.000 Dateien."""
    try:
        return max(0, int(entity["row_count"] or 0) - int(entity["deleted_count"] or 0))
    except (KeyError, IndexError):
        return None


def estimate_rows(
    data_dir: Path, entity, start_ts: float | None, end_ts: float | None, tz: ZoneInfo,
    now: datetime | None = None,
) -> dict[str, int]:
    """Zeilen je Auflösung für den Zeitraum. Aggregiert gibt es höchstens so viele
    Zeilen wie Rohwerte und höchstens so viele wie Intervalle im Fenster. Ausnahme: Eine schon zusammengefasste Zeile
    eines Messwerts gilt für ihr ganzes Fenster, eine 15-Minuten-Zeile ergibt also 15 Minutenwerte."""
    window = entity_window(entity, start_ts, end_ts)
    if window is None:
        return dict.fromkeys(RESOLUTIONS, 0)
    raw = _indexed_rows(entity) if window == entity_window(entity, None, None) else None
    if raw is None:
        raw = estimate_raw_rows(data_dir, entity["entity_id"], window, tz, now)
    span = window[1] - window[0]
    stored = max(
        (resolution_seconds(entity[column]) or 0 for column in ("resolution", "compact_target")), default=0,
    ) if entity["aggregation_type"] == "standard" else 0
    result = {"raw": raw}
    for name, seconds in _BUCKET_SECONDS.items():
        result[name] = min(raw * max(1, stored // seconds), math.ceil((span + stored) / seconds) + 1)
    return result


def _bucket_bounds(ts: float, resolution: str, tz: ZoneInfo) -> tuple[float, float]:
    moment = datetime.fromtimestamp(ts, tz)
    # Minute und Stunde: Das Ende in absoluter Zeit (+60 s / +3600 s). Mit Wanduhr-Arithmetik reichte der
    # Bucket der ersten 02:00-Stunde nach der Herbst-Zeitumstellung über beide Stunden (Code-Review B-N13).
    if resolution == "minute":
        start = moment.replace(second=0, microsecond=0)
        return start.timestamp(), start.timestamp() + 60
    if resolution == "hour":
        start = moment.replace(minute=0, second=0, microsecond=0)
        return start.timestamp(), start.timestamp() + 3600
    start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def aggregate_rows(
    rows: Iterable[tuple[float, float]], resolution: str, tz: ZoneInfo
) -> Iterator[tuple[float, float]]:
    """Zähler und Schalter: der letzte Wert je Intervall (lokale Zeit) aus zeitlich sortierten Rohwerten. Das Ergebnis
    trägt den Beginn des Intervalls als Zeitstempel. Messwerte: siehe mean_rows()."""
    bucket_start = bucket_end = last = 0.0
    open_bucket = False
    for ts, value in rows:
        if not (open_bucket and bucket_start <= ts < bucket_end):
            if open_bucket:
                yield bucket_start, last
            bucket_start, bucket_end = _bucket_bounds(ts, resolution, tz)
            open_bucket = True
        last = value
    if open_bucket:
        yield bucket_start, last


def mean_rows(
    data_dir: Path, index: Index, entity, start_ts: float, end_ts: float | None, resolution: str, tz: ZoneInfo,
    now: datetime | None = None,
) -> Iterator[tuple[float, float]]:
    """Messwerte: Mittel je Intervall nach Dauer, mit derselben Rechnung wie Charts und Tabellen
    (rollup.compute_duration_rollup). end_ts None: bis zum letzten Wert.

    Nur Intervalle mit einer Meldung, wie bisher: In einer Datei soll eine Lücke als Lücke zu sehen sein, und ein selten
    meldender Sensor ergäbe je Minute sonst ein Vielfaches der Zeilen. Der Wert von davor zählt aber im ersten Intervall
    nach der Stille mit. Gerechnet wird tageweise, damit nie mehr als ein Tag Rohwerte im Speicher liegt."""
    entity_id = entity["entity_id"]
    now = now or datetime.now(tz)
    last_day_end = _bucket_bounds(entity["last_ts"], "day", tz)[1]
    end = last_day_end if end_ts is None else min(end_ts, last_day_end)
    hold_end = min(end, max(now.timestamp(), entity["last_ts"]))
    boundary = query._boundary_point(data_dir, entity_id, start_ts, tz, index=index)  # noqa: SLF001
    if resolution == "day":
        key_fn, next_fn = rollup.named_bucket_key(tz, "tag"), rollup.named_bucket_next(tz, "tag")
    else:
        seconds = _BUCKET_SECONDS[resolution]
        key_fn, next_fn = rollup.seconds_bucket_key(tz, seconds), rollup.seconds_bucket_next(seconds)

    def day_means(day_start: float, day_end: float, rows: list[tuple]) -> Iterator[tuple[float, float]]:
        window_start, window_end = max(day_start, start_ts), min(day_end, hold_end)
        outages, known_from = rollup.outage_context(index, entity_id, window_start, window_end)
        for row in rollup.compute_duration_rollup(
            rows, boundary, key_fn, next_fn, window_start, window_end, outages, known_from,
            query.configured_window(index, entity_id, rows, window_start, tz),
        ):
            if row.reports and row.value is not None:
                yield row.bucket_start, row.value

    day_start = day_end = -math.inf
    day: list[tuple] = []
    # Bis knapp hinter das Ende: Eine zusammengefasste Zeile trägt das Ende ihres Fensters und gilt davor.
    for row in cleanup.iter_raw_rows(
        data_dir, index, entity_id, start_ts, end + rollup.CARRY_OFFSET / 2, tz, now=now, extremes=True,
    ):
        ts, resolved = row[0], row[2] is not None
        if ts >= end and not resolved:
            break
        if not (ts < day_end or resolved and ts == day_end):
            if day:
                yield from day_means(day_start, day_end, day)
                boundary = (day[-1][0], day[-1][1])
                day = []
            # Eine Zeile genau auf Mitternacht schließt den Tag davor ab.
            day_start, day_end = _bucket_bounds(ts - 1 if resolved else ts, "day", tz)
        day.append(row)
    if day:
        yield from day_means(day_start, day_end, day)


LAYOUTS = ("per_entity", "wide", "long")
SEPARATORS = {"comma": ",", "semicolon": ";", "tab": "\t"}
DECIMALS = {"point": ".", "comma": ","}
#: Entitäten, die "wide" nebeneinander zeigt: mehr Spalten sind in keinem Programm mehr lesbar.
MAX_WIDE_ENTITIES = 50
_BOM = "\ufeff"


@dataclass(frozen=True)
class CsvFormat:
    """Form der Datei. Der Standard ist die Datei von früher."""

    layout: str = "per_entity"
    sep: str = ","
    decimal: str = "."
    bom: bool = False
    split_time: bool = False
    unix: bool = True


def parse_format(
    layout: str = "per_entity", sep: str = "comma", decimal: str = "point", bom: bool = False,
    time: str = "stamp", unix: bool = True,
) -> CsvFormat:
    """CsvFormat aus den Wörtern der Oberfläche; ValueError bei Unbekanntem oder einer Kombination,
    in der die Datei nicht lesbar wäre (Komma als Trenn- und als Dezimalzeichen)."""
    if layout not in LAYOUTS:
        raise ValueError(tr("Unbekannte Anordnung"))
    if sep not in SEPARATORS or decimal not in DECIMALS or time not in ("stamp", "split"):
        raise ValueError(tr("Unbekanntes Dateiformat"))
    if SEPARATORS[sep] == DECIMALS[decimal]:
        raise ValueError(tr("Komma als Trennzeichen und als Dezimalzeichen zugleich ist nicht möglich"))
    return CsvFormat(layout, SEPARATORS[sep], DECIMALS[decimal], bom, time == "split", unix)


#: Anfangszeichen, bei denen Excel & Co. eine Zelle als Formel auswerten (CSV-Injection).
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def _cell(text: str, fmt: CsvFormat) -> str:
    """Text für CSV maskiert (Trennzeichen, Anführungszeichen, Zeilenumbruch).

    Beginnt der Text mit einem Zeichen, das eine Tabellenkalkulation als Formel liest (= + - @), steht ein ' davor.
    Entitätsnamen, Einheiten und Zustandstexte kommen aus Home Assistant; ein Gerät mit dem Namen
    ``=HYPERLINK(…)`` würde sonst beim Öffnen der Datei ausgeführt. Zahlen laufen nicht über diese Funktion."""
    if text.startswith(_FORMULA_STARTS):
        text = "'" + text
    if any(c in text for c in (fmt.sep, '"', "\r", "\n")):
        return '"' + text.replace('"', '""') + '"'
    return text


def _number(text: str, fmt: CsvFormat) -> str:
    return text if fmt.decimal == "." else text.replace(".", fmt.decimal)


def _time_headers(fmt: CsvFormat) -> list[str]:
    return ["date", "time"] if fmt.split_time else ["timestamp"]


def _time_cells(ts: float, tz: ZoneInfo, fmt: CsvFormat) -> list[str]:
    moment = datetime.fromtimestamp(ts, tz)
    cells = [moment.strftime("%Y-%m-%d"), moment.strftime("%H:%M:%S")] if fmt.split_time else [
        moment.strftime("%Y-%m-%d %H:%M:%S")
    ]
    if fmt.unix:
        cells.append(_number(f"{ts:.3f}", fmt))
    return cells


def _time_columns(fmt: CsvFormat) -> list[str]:
    return _time_headers(fmt) + (["unix_ts"] if fmt.unix else [])


def _line(cells: list[str], fmt: CsvFormat) -> str:
    return fmt.sep.join(cells) + "\r\n"


_STREAM_QUEUE_CHUNKS = 8
_STREAM_POLL_SECONDS = 0.2
_STREAM_DONE = object()
# Wie lange der Lese-Thread auf den Abnehmer eines Blocks wartet, bevor er aufgibt und die Entitätssperre freigibt. Ein
# pausierter oder abgerissener Download hielt sie sonst bis zum Ende der Verbindung (bis zu einer Stunde): Ein wartendes
# exclusive() (Backup, Aufbewahrung) hielt dann die gesamte Aufnahme an (Code-Review B-M8).
_STREAM_CONSUMER_TIMEOUT_SECONDS = 60.0


def _locked_stream(lock: Callable[[], object], produce: Callable[[], Iterator[str]]) -> Iterator[str]:
    """Reicht die Textblöcke von `produce()` weiter, ohne dass der aufrufende Thread die Sperre hält.

    Die Entitätssperre des Coordinators ist ein RLock und gehört dem Thread, der sie nimmt. Ein Generator in
    einer StreamingResponse wird aber Block für Block in wechselnden Worker-Threads weitergeschaltet — nähme er die
    Sperre selbst, liefe die Freigabe in einem anderen Thread ("cannot release un-acquired lock"), und jedes spätere
    exclusive() (Backup, Retention, Restore) bliebe hängen. Deshalb liest ein eigener Thread unter der Sperre und
    gibt sie selbst wieder frei; der Generator holt die Blöcke über eine begrenzte Warteschlange ab (Gegendruck,
    der erste Block kommt wie bisher sofort). Bricht der Abnehmer ab, endet der Thread beim nächsten Block."""
    chunks: queue.Queue = queue.Queue(maxsize=_STREAM_QUEUE_CHUNKS)
    stop = threading.Event()
    abandoned = threading.Event()  # der Lese-Thread hat aufgegeben, weil der Abnehmer zu lange nichts abholte

    def put(item: object) -> bool:
        waited = 0.0
        while not stop.is_set():
            try:
                chunks.put(item, timeout=_STREAM_POLL_SECONDS)
                return True
            except queue.Full:
                waited += _STREAM_POLL_SECONDS
                if waited >= _STREAM_CONSUMER_TIMEOUT_SECONDS:
                    abandoned.set()
                    return False
        return False

    def run() -> None:
        outcome: object = _STREAM_DONE
        try:
            with lock():  # type: ignore[attr-defined]
                for chunk in produce():
                    if not put(chunk):
                        return
        except BaseException as exc:  # an den Abnehmer weiterreichen, der sie auslöst
            outcome = exc
        put(outcome)

    threading.Thread(target=run, name="zeitarchiv-export", daemon=True).start()
    try:
        while True:
            try:
                item = chunks.get(timeout=_STREAM_POLL_SECONDS)
            except queue.Empty:
                if abandoned.is_set():
                    raise TimeoutError(tr("CSV-Export abgebrochen: Der Download wurde zu lange nicht abgeholt")) from None
                continue
            if item is _STREAM_DONE:
                return
            if isinstance(item, BaseException):
                raise item
            yield item  # type: ignore[misc]
    finally:
        stop.set()


def _limit_error(max_rows: int) -> Exception:
    return cleanup.ResultLimitExceeded(tr("CSV-Export ist auf {MAX_EXPORT_ROWS} Zeilen begrenzt", MAX_EXPORT_ROWS=max_rows))


def _format_value(value: float, aggregated_mean: bool) -> str:
    return f"{value:.10g}" if aggregated_mean else f"{value}"


def _state_cell(texts: dict[int, str], value: float, fmt: CsvFormat = CsvFormat()) -> str:
    """Rohtext eines Zustands, für CSV maskiert (Trennzeichen, Anführungszeichen,
    Zeilenumbruch). -1 ist "nicht verfügbar", ein unbekannter Index bleibt leer."""
    idx = int(round(value))
    return _cell("unavailable" if idx == -1 else texts.get(idx, ""), fmt)


def csv_chunks(
    data_dir: Path,
    index: Index,
    entity,
    start_ts: float | None,
    end_ts: float | None,
    resolution: str,
    tz: ZoneInfo,
    coordinator,
    max_rows: int,
    fmt: CsvFormat = CsvFormat(),
) -> Iterator[str]:
    """Die CSV einer Entität in Textblöcken. Die Entitätssperre liegt beim Lesen (wie beim Schreiben in
    archivierten Monaten), gehalten von einem eigenen Thread — siehe _locked_stream."""
    entity_id = entity["entity_id"]
    is_state = entity["aggregation_type"] == "state"
    # Zustände gibt es nur roh: eine Summe oder ein Mittel über Indizes sagt nichts.
    if is_state:
        resolution = "raw"
    def produce() -> Iterator[str]:
        yield (_BOM if fmt.bom else "") + _line(_time_columns(fmt) + ["state" if is_state else "value"], fmt)
        texts = {row["idx"]: row["text"] for row in index.get_state_map(entity_id)} if is_state else {}
        mean = resolution != "raw" and entity["aggregation_type"] == "standard"
        rows = _series(data_dir, index, entity, start_ts, end_ts, resolution, tz, max_rows)
        buffer: list[str] = []
        emitted = 0
        for ts, value in rows:
            emitted += 1
            if emitted > max_rows:
                raise _limit_error(max_rows)
            cell = _state_cell(texts, value, fmt) if is_state else _number(_format_value(value, mean), fmt)
            buffer.append(_line(_time_cells(ts, tz, fmt) + [cell], fmt))
            if len(buffer) >= _CHUNK_ROWS:
                yield "".join(buffer)
                buffer.clear()
        if buffer:
            yield "".join(buffer)

    yield from _locked_stream(lambda: coordinator.entity(entity_id), produce)


def _series(data_dir: Path, index: Index, entity, start_ts, end_ts, resolution: str, tz: ZoneInfo, max_rows: int):
    """Die Reihe einer Entität im Zeitraum in der gewählten Auflösung (leer ohne Daten)."""
    window = entity_window(entity, start_ts, end_ts)
    if window is None:
        return iter(())
    if resolution != "raw" and entity["aggregation_type"] == "standard":
        return mean_rows(data_dir, index, entity, window[0], end_ts, resolution, tz)
    raw = cleanup.iter_raw_rows(
        data_dir, index, entity["entity_id"], window[0], window[1], tz,
        # Aggregiert zählt das Limit die Zeilen der Datei, nicht die gelesenen Rohwerte.
        max_rows=max_rows if resolution == "raw" else None,
    )
    return raw if resolution == "raw" else aggregate_rows(raw, resolution, tz)


def long_chunks(
    data_dir: Path,
    index: Index,
    entities: list,
    names: dict[str, str],
    start_ts: float | None,
    end_ts: float | None,
    resolution: str,
    tz: ZoneInfo,
    coordinator,
    max_rows: int,
    fmt: CsvFormat,
) -> Iterator[str]:
    """Gemeinsame Datei "untereinander": eine Zeile je Wert mit Entität und Einheit. Die Entitäten kommen
    nacheinander, jede unter ihrer eigenen Sperre; das Limit zählt die Zeilen der ganzen Datei."""
    yield (_BOM if fmt.bom else "") + _line(["entity"] + _time_columns(fmt) + ["value", "unit"], fmt)
    emitted = 0
    for entity in entities:
        entity_id = entity["entity_id"]
        mean = resolution != "raw" and entity["aggregation_type"] == "standard"
        head = [_cell(names[entity_id], fmt)]
        tail = _cell(entity["unit"] or "", fmt)
        def produce(entity=entity, mean=mean, head=head, tail=tail) -> Iterator[str]:
            nonlocal emitted
            buffer: list[str] = []
            for ts, value in _series(data_dir, index, entity, start_ts, end_ts, resolution, tz, max_rows - emitted):
                emitted += 1
                if emitted > max_rows:
                    raise _limit_error(max_rows)
                buffer.append(_line(head + _time_cells(ts, tz, fmt) + [_number(_format_value(value, mean), fmt), tail], fmt))
                if len(buffer) >= _CHUNK_ROWS:
                    yield "".join(buffer)
                    buffer.clear()
            if buffer:
                yield "".join(buffer)

        yield from _locked_stream(lambda entity_id=entity_id: coordinator.entity(entity_id), produce)


def _tagged(position: int, rows: Iterable[tuple[float, float]]) -> Iterator[tuple[float, int, float]]:
    """Reihe mit der Spalte der Entität, damit der Merge sie wieder zuordnen kann."""
    for ts, value in rows:
        yield ts, position, value


def wide_chunks(
    data_dir: Path,
    index: Index,
    entities: list,
    names: dict[str, str],
    start_ts: float | None,
    end_ts: float | None,
    resolution: str,
    tz: ZoneInfo,
    coordinator,
    max_rows: int,
    fmt: CsvFormat,
) -> Iterator[str]:
    """Gemeinsame Datei "nebeneinander": eine Spalte je Entität, eine Zeile je Zeitpunkt. Nur mit fester
    Auflösung, denn dann tragen alle Reihen denselben Zeitstempel (Beginn des Intervalls). Wo eine Entität
    keinen Wert hat, bleibt die Zelle leer (keine Null, keine Fortschreibung). Alle Entitäten sind gesperrt,
    solange gelesen wird, deadlock-frei in sortierter Reihenfolge (coordinator.entities)."""
    heads = [
        _cell(f"{names[entity['entity_id']]} [{entity['unit']}]" if entity["unit"] else names[entity["entity_id"]], fmt)
        for entity in entities
    ]
    means = [entity["aggregation_type"] == "standard" for entity in entities]
    def produce() -> Iterator[str]:
        yield (_BOM if fmt.bom else "") + _line(_time_columns(fmt) + heads, fmt)
        streams = [
            _tagged(position, _series(data_dir, index, entity, start_ts, end_ts, resolution, tz, max_rows))
            for position, entity in enumerate(entities)
        ]
        buffer: list[str] = []
        emitted = 0
        for ts, group in itertools.groupby(heapq.merge(*streams, key=lambda item: item[0]), key=lambda item: item[0]):
            emitted += 1
            if emitted > max_rows:
                raise _limit_error(max_rows)
            cells = [""] * len(entities)
            for _ts, position, value in group:
                cells[position] = _number(_format_value(value, means[position]), fmt)
            buffer.append(_line(_time_cells(ts, tz, fmt) + cells, fmt))
            if len(buffer) >= _CHUNK_ROWS:
                yield "".join(buffer)
                buffer.clear()
        if buffer:
            yield "".join(buffer)

    yield from _locked_stream(lambda: coordinator.entities([entity["entity_id"] for entity in entities]), produce)


def estimate_joint_rows(
    data_dir: Path, entities: list, start_ts: float | None, end_ts: float | None, resolution: str,
    layout: str, tz: ZoneInfo,
) -> int:
    """Zeilen einer gemeinsamen Datei vorab. "long": die Summe der Entitäten. "wide": die Zeitpunkte, also
    höchstens die Summe und höchstens so viele wie Intervalle im gemeinsamen Zeitfenster."""
    estimates = [estimate_rows(data_dir, entity, start_ts, end_ts, tz)[resolution] for entity in entities]
    total = sum(estimates)
    if layout != "wide":
        return total
    windows = [w for w in (entity_window(entity, start_ts, end_ts) for entity in entities) if w is not None]
    if not windows:
        return 0
    span = max(w[1] for w in windows) - min(w[0] for w in windows)
    return min(total, math.ceil(span / _BUCKET_SECONDS[resolution]) + 1)


class _Sink:
    """Nicht rücklesbarer Schreibpuffer: ZipFile erkennt das (kein seek) und
    schreibt Datenbeschreiber statt Kopfdaten nachträglich zu korrigieren."""

    def __init__(self) -> None:
        self.buffer = bytearray()
        self._position = 0

    def write(self, data: bytes) -> int:
        self.buffer += data
        self._position += len(data)
        return len(data)

    def tell(self) -> int:
        return self._position

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        data = bytes(self.buffer)
        self.buffer.clear()
        return data


def zip_stream(files: list[tuple[str, Callable[[], Iterator[str]]]], now: datetime) -> Iterator[bytes]:
    """Baut das ZIP beim Lesen und reicht es sofort weiter, ohne Zwischendatei.
    Die erste Antwort kommt damit schon nach den ersten Zeilen, nicht erst nach
    der letzten Entität (wichtig hinter dem Ingress-Proxy)."""
    sink = _Sink()
    stamp = (now.year, now.month, now.day, now.hour, now.minute, now.second)
    with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_DEFLATED) as archive:  # type: ignore[arg-type]
        for name, make_chunks in files:
            info = zipfile.ZipInfo(name, date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            with archive.open(info, "w", force_zip64=True) as handle:
                for chunk in make_chunks():
                    handle.write(chunk.encode("utf-8"))
                    data = sink.take()
                    if data:
                        yield data
        data = sink.take()
        if data:
            yield data
    tail = sink.take()
    if tail:
        yield tail


def period_suffix(start: str | None, end: str | None) -> str:
    """Dateinamen-Zusatz: '_2025', '_2025-09' oder '_von_bis' (leer ohne Zeitraum)."""
    if not start and not end:
        return ""
    if start and end:
        try:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
        except ValueError:
            return ""
        if first.month == 1 and first.day == 1 and last == date(first.year, 12, 31):
            return f"_{first.year}"
        if first.year == last.year and first.month == last.month and first.day == 1:
            next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
            if last == next_month - timedelta(days=1):
                return f"_{first.year}-{first.month:02d}"
    return f"_{start or 'anfang'}_bis_{end or 'ende'}"


def file_suffix(start: str | None, end: str | None, resolution: str) -> str:
    return period_suffix(start, end) + ("" if resolution == "raw" else f"_{resolution}")
