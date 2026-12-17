"""Live-Auflösung für Standard-Entitäten: Zeitfenster im Hot Buffer zu
Ø/Min/Max zusammenfassen, sobald das nächste Fenster beginnt.

Zähler und Switch brauchen das nicht — Zähler drosseln über
should_accept_write() (index.py, reines Zeitraster, kein Aggregieren),
Switch ist von der Auflösung ganz ausgenommen (siehe main.py-Konfigvalidierung).

Rohwerte werden immer normal in den Hot Buffer geschrieben, nie im RAM
gepuffert — ein Neustart mitten im Fenster verliert dadurch nichts, das
Zusammenfassen wird beim nächsten Schreibvorgang oder vom täglichen
Wartungslauf einfach nachgeholt (siehe background.py).

Zeitstempel der zusammengefassten Zeile ist das BUCKET-ENDE
(ceil(ts/interval)*interval), nicht der Bucket-Anfang: eine Zeile mit
ts=10:05:00 würde sonst behaupten, der Durchschnitt sei schon um 10:05:00
bekannt gewesen, obwohl die zugrundeliegenden Rohwerte erst bis 10:09:59
eintrafen. Bucket-Ende ist der einzige Zeitpunkt, zu dem das Fenster
tatsächlich vollständig bekannt ist.

Gemittelt wird nach Dauer: Jeder Rohwert zählt so lange, wie er im Fenster galt, der letzte Wert davor ab dem
Fensterbeginn (UMSETZUNGSPLAN_MITTELWERTE_NACH_DAUER.md, P4). Nach dem Fenster gilt aber nicht das Mittel weiter,
sondern der letzte Rohwert. Er steht als Haltezeile (rollup.is_carry) knapp hinter dem Fensterende: Er gilt, solange
Stille herrscht, und ist der Anfangswert des nächsten Fensters. Folgt dieses direkt, verschwindet die Haltezeile darin.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import rollup
from .atomic import write_file_atomically
from .hotbuffer import HotRecord, _parse_line, format_record, iter_records, read_tail_after
from .index import Index

_COPY_BLOCK = 1024 * 1024


def bucket_end(interval_seconds: int, ts: float) -> float:
    """Rundet ts auf das Ende seines Zeitfensters auf. Ein Rohwert exakt auf
    einer Rastergrenze gehört zum SCHLIESSENDEN Fenster, nicht zum neu
    beginnenden (Bucket-Grenzen sind (Ende-Intervall, Ende])."""
    return math.ceil(ts / interval_seconds) * interval_seconds


def _is_resolved(record: HotRecord) -> bool:
    return record[3] is not None or record[4] is not None


def _row(record: HotRecord) -> tuple[float, float, float | None, float | None]:
    """(ts, value, min_value, max_value), die Form der Rohzeilen in rollup.py."""
    return record[0], record[1], record[3], record[4]


def _pending_tail(path: Path) -> tuple[int, list[HotRecord]]:
    """(Byte-Offset, trailing Rohzeilen, die noch keinem Fenster zugeschlagen wurden (min_value ist None)).

    Bei normalem Betrieb sind das genau die Zeilen des aktuell offenen Fensters, weil jedes Fenster beim
    Überschreiten der nächsten Grenze sofort aufgelöst wird. Gelesen wird nur das Ende der Datei."""
    return read_tail_after(path, _is_resolved)


def pending_bucket_end(path: Path, interval_seconds: int) -> float | None:
    """Bucket-Ende des aktuell offenen Fensters, oder None, wenn es keine
    unaufgelösten Rohzeilen gibt (frische Datei oder alles schon aufgelöst).
    Eine Haltezeile allein ist kein offenes Fenster: Sie bleibt stehen, bis wieder ein Wert kommt.

    Das offene Fenster ist das späteste unter den offenen Zeilen, nicht das der zuletzt angehängten: Eine
    nachträglich eingefügte oder verspätete Zeile liegt am Dateiende, gehört aber in ein früheres Fenster."""
    _offset, pending = _pending_tail(path)
    return max((bucket_end(interval_seconds, record[0]) for record in pending if not rollup.is_carry(_row(record))), default=None)


def _resolved_timestamps(path: Path) -> set[float]:
    return {record[0] for record in iter_records(path) if _is_resolved(record)}


def _last_resolved(path: Path, offset: int) -> HotRecord | None:
    """Die letzte aufgelöste Zeile vor ``offset`` (dem Beginn der offenen Rohzeilen).

    Gelesen wird nur ein Block vor dem Offset, nicht die ganze Datei: Die Prüfung läuft bei jedem Schließen
    eines Fensters, bei 1-min-Auflösung also jede Minute und Entität."""
    if offset <= 0:
        return None
    block = 4096
    with path.open("rb") as handle:
        while True:
            start = max(0, offset - block)
            handle.seek(start)
            data = handle.read(offset - start)
            lines = data.split(b"\n")
            if start > 0:
                lines = lines[1:]  # die erste Zeile im Block ist vermutlich angeschnitten
            for raw in reversed(lines):
                text = raw.decode("utf-8", errors="replace").strip()
                if not text:
                    continue
                try:
                    record = _parse_line(text)
                except ValueError:
                    continue
                if record is not None and _is_resolved(record):
                    return record
            if start == 0:
                return None
            block *= 2


def _replace_tail(path: Path, offset: int, tail: list[HotRecord]) -> None:
    """Ersetzt alles ab ``offset`` durch ``tail`` (atomar). Der Anfang der Datei wird als Bytes kopiert, nicht
    neu geparst und formatiert: Das Neuschreiben der ganzen Datei dauerte bei 89 000 Zeilen 145 ms, das
    Kopieren der Bytes bleibt unter einer Millisekunde je MB."""

    def write(temporary: Path) -> None:
        with path.open("rb") as source, temporary.open("wb") as destination:
            remaining, last = offset, b""
            while remaining > 0:
                chunk = source.read(min(_COPY_BLOCK, remaining))
                if not chunk:
                    break
                destination.write(chunk)
                remaining -= len(chunk)
                last = chunk[-1:]
            if last and last != b"\n":
                destination.write(b"\n")  # die letzte Zeile des Anfangs war nicht abgeschlossen
            for record in tail:
                destination.write((format_record(record) + "\n").encode("utf-8"))

    write_file_atomically(path, write)


def window_mean(
    rows: list[tuple], boundary: tuple[float, float] | None, start_ts: float, end_ts: float,
    outages: list[tuple[float, float | None]] | None = None, outages_known_from: float | None = None,
) -> float | None:
    """Mittel eines Fensters nach Dauer, mit denselben Regeln wie die Stundenmittel (rollup.compute_duration_rollup).

    None, wenn im Fenster kein Wert eine Dauer hat (alles im Ausfall, oder der einzige Wert steht auf dem Fensterende)."""
    start, end = (datetime.fromtimestamp(ts, timezone.utc) for ts in (start_ts, end_ts))
    fine = rollup.compute_duration_rollup(
        rows, boundary, lambda _ts: start, lambda _key: end, start_ts, end_ts, outages, outages_known_from,
    )
    return fine[0].value if fine else None


def carry_row(end_ts: float, mean: float, last: float) -> tuple[float, float] | None:
    """Haltezeile (ts, value) hinter einem Fenster, oder None, wenn das Mittel schon der letzte Wert ist.

    Mit Toleranz, weil das Mittel aus gleichen Werten um ein Rundungsbit abweichen kann: Ein konstanter Sensor bekäme
    sonst zu jedem Fenster eine zweite Zeile."""
    if math.isclose(mean, last, rel_tol=1e-9, abs_tol=1e-12):
        return None
    return end_ts + rollup.CARRY_OFFSET, last


def collapse_pending_window(
    path: Path,
    interval_seconds: int,
    previous_point: Callable[[], tuple[float, float] | None] | None = None,
    outage_context: Callable[[float, float], tuple[list, float | None]] | None = None,
) -> int:
    """Fasst die trailing unaufgelösten Rohzeilen je Zeitfenster zu einer Ø/Min/Max-Zeile
    zusammen und schreibt die Datei neu. Kein Effekt, wenn es nichts
    Unaufgelöstes gibt (z. B. wenn der Wartungslauf zweimal über dieselbe
    Datei läuft). Liefert, um wie viele Zeilen die Datei geschrumpft ist —
    der Aufrufer zieht damit den Zeilenzähler im Index nach. Negativ, wenn sie
    gewachsen ist: Aus einer einzelnen Meldung werden Fenster und Haltezeile.

    previous_point liefert den letzten Wert vor dieser Datei (Vormonat), outage_context die Ausfälle eines Zeitraums
    samt dem Beginn der Ausfallmeldungen; beide werden nur gefragt, wenn wirklich ein Fenster geschlossen wird.

    Normalerweise ist es ein Fenster. Liegen darunter Zeilen aus früheren Fenstern (ein nachträglich
    eingefügter Wert, ein verspätetes Ereignis, ein nie aufgelöstes Fenster nach einem Absturz), bekommt jedes
    Fenster seine eigene Zeile bei seinem Bucket-Ende. Früher wurden alle zu EINER Zeile am Ende der letzten
    Zeile zusammengeworfen: Das Mittel des aktuellen Fensters landete dann beim früheren, und der eingefügte
    Wert verschwand als eigener Messpunkt. Hat ein früheres Fenster schon eine aufgelöste Zeile mit demselben
    Zeitstempel, bleiben die nachgetragenen Rohzeilen als eigene Messpunkte stehen (wie ein von Hand in einen
    archivierten Monat eingefügter Wert), statt einen zweiten Datensatz mit gleichem Zeitstempel zu erzeugen."""
    offset, pending = _pending_tail(path)
    ordered = sorted(pending, key=lambda record: record[0])
    groups: dict[float, list[HotRecord]] = {}
    for record in ordered:
        if not rollup.is_carry(_row(record)):
            groups.setdefault(bucket_end(interval_seconds, record[0]), []).append(record)
    if not groups:
        return 0
    last_resolved = _last_resolved(path, offset)
    # Mehrere Fenster: immer prüfen. Nur ein Fenster: ein verspäteter Wert kann in eine Minute fallen, die schon
    # eine aufgelöste Zeile hat (Wartungslauf oder Absturz hat sie geschlossen, bevor der Wert eintraf). Dann
    # entstünde eine zweite Zeile mit gleichem Zeitstempel. Aufgelöste Zeilen stehen aufsteigend, deshalb ist
    # die Suche nur nötig, wenn das Fenster nicht hinter der letzten aufgelösten Zeile liegt (der Normalfall).
    if len(groups) > 1 or (last_resolved is not None and min(groups) <= last_resolved[0]):
        taken = _resolved_timestamps(path)
    else:
        taken = set()
    if last_resolved is not None:
        # Ohne Haltezeile dahinter ist ihr Mittel zugleich der letzte Wert (siehe carry_row).
        before = (last_resolved[0], last_resolved[1])
    else:
        before = previous_point() if previous_point is not None else None
    outages, known_from = (
        outage_context(min(groups) - interval_seconds, max(groups)) if outage_context is not None else ([], None)
    )

    closed = {end_ts for end_ts in groups if end_ts not in taken}
    # Eine Haltezeile bleibt, solange kein Fenster direkt anschließt, das sie als Anfangswert aufnimmt.
    tail = [
        record for record in ordered
        if rollup.is_carry(_row(record)) and bucket_end(interval_seconds, record[0]) not in closed
    ]
    position = 0
    latest: tuple[float, float] | None = None
    for end_ts, records in groups.items():
        if end_ts not in closed:
            tail.extend(records)
            continue
        start_ts = end_ts - interval_seconds
        # Der jüngste Wert davor gilt ab dem Fensterbeginn, offen oder aufgelöst. Keiner bei einem nachgetragenen früheren
        # Fenster: Was vor ihm galt, ist hier nicht bekannt. Die Fenster steigen auf, deshalb genügt ein Durchlauf.
        while position < len(ordered) and (
            ordered[position][0] <= start_ts
            or rollup.is_carry(_row(ordered[position])) and ordered[position][0] < start_ts + 2 * rollup.CARRY_OFFSET
        ):
            latest = (min(ordered[position][0], start_ts), ordered[position][1])  # die Haltezeile gilt genau ab Beginn
            position += 1
        boundary = latest
        if before is not None and before[0] <= start_ts and (latest is None or before[0] > latest[0]):
            boundary = before
        values = [record[1] for record in records]
        mean = window_mean(
            [_row(record) for record in records], boundary, start_ts, end_ts, outages, known_from,
        )
        if mean is None:
            mean = sum(values) / len(values)
        tail.append((end_ts, mean, None, min(values), max(values)))
        following = end_ts + interval_seconds
        carry = carry_row(end_ts, mean, values[-1])
        if carry is not None and following not in closed and following not in taken:
            tail.append((*carry, None, None, None))
    tail.sort(key=lambda record: record[0])
    removed = len(pending) - len(tail)
    if removed == 0 and tail == pending:
        return 0
    _replace_tail(path, offset, tail)
    return removed


def _refresh_carry(path: Path, ts: float, value: float) -> int:
    """Ein Wert traf ein, nachdem sein Fenster schon geschlossen war (App oder Netz weg, der Wartungslauf war schneller).
    Er ist der neueste, also gilt er ab dem Fensterende weiter, nicht der Wert davor. Liefert die Zahl neuer Zeilen."""
    offset, pending = _pending_tail(path)
    last_resolved = _last_resolved(path, offset)
    if last_resolved is None or ts > last_resolved[0]:
        return 0
    carry_ts = last_resolved[0] + rollup.CARRY_OFFSET
    tail = [record for record in pending if record[0] != carry_ts]
    tail.append((carry_ts, value, None, None, None))
    _replace_tail(path, offset, tail)
    return len(tail) - len(pending)


def close_window(data_dir: Path, index: Index, entity_id: str, path: Path, interval_seconds: int, tz: ZoneInfo) -> None:
    """Schließt die offenen Fenster einer Entität und zieht den Zeilenzähler nach. Der Aufrufer hält die Entitätssperre."""
    def previous_point() -> tuple[float, float] | None:
        year, month = (int(part) for part in path.stem[len(entity_id) + 1:].split("-"))
        return rollup.last_point_before_month(data_dir, entity_id, year, month)

    removed = collapse_pending_window(
        path, interval_seconds, previous_point,
        lambda start_ts, end_ts: rollup.outage_context(index, entity_id, start_ts, end_ts),
    )
    if removed:
        index.add_row_count(entity_id, -removed)


def note_late_value(index: Index, entity_id: str, path: Path, ts: float, value: float) -> None:
    """Nach dem Anhängen eines verspäteten Werts, der neuer ist als alle bisherigen: siehe _refresh_carry()."""
    added = _refresh_carry(path, ts, value)
    if added:
        index.add_row_count(entity_id, added)
