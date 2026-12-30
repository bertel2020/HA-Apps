"""Rollup-Engine: verdichtet abgeschlossene Perioden nach Konzept Abschnitt 05.

Wird von rotate.py direkt nach dem Archivieren eines Monats aufgerufen. Enthält
NUR abgeschlossene Perioden (fertige Tage/Stunden/Monate/Jahre) — die noch
offene, laufende Periode berechnet query.py live aus dem Hot Buffer (siehe
Plan "Eine Lücke aus dem Konzept, die hier geschlossen wird").

Bucket-Größen exakt nach den zwei Tabellen aus Konzept Abschnitt 05:
  Zähler:          Stunde=5min Tag=1h Woche/Monat=1Tag Jahr=1Monat Dekade=1Jahr
  Standard/Binär:  Stunde=1min Tag=5min Woche/Monat=1Std Jahr/Dekade=1Monat

Daraus folgen die persistierten Rollup-Stufen:
  Zähler:          tag.parquet (bedient Woche+Monat), monat.parquet (Jahr), jahr.parquet (Dekade)
  Standard/Binär:  stunde.parquet (bedient Woche+Monat), monat.parquet (Jahr+Dekade)
  Zustand:         stunde.parquet und monat.parquet wie Binär, aber im Langformat
                   (eine Zeile je Bucket und darin vorkommendem Zustand)
"""

from __future__ import annotations

from ..i18n import tr
from ..limits import MAX_EVENT_TS

import calendar
import math
import os
from contextlib import contextmanager
import json
import logging
import shutil
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from . import counter_rule as counter_rule_mod, write_priority
from .atomic import replace_durably, write_file_atomically
from .index import STATE_TYPE, Index, resolution_seconds
from .paths import entity_dir, parquet_files

logger = logging.getLogger(__name__)

FINE_LEVEL = {"counter": "tag", "standard": "stunde", "switch": "stunde", STATE_TYPE: "stunde"}


@dataclass(frozen=True)
class FineRow:
    bucket_start: float  # Unix-Timestamp (UTC) des Bucket-Anfangs
    value: float | None = None  # Zähler/Standard: Summe bzw. Mittelwert
    min_value: float | None = None
    max_value: float | None = None
    on_seconds: float | None = None  # Schalter: Einschaltdauer in Sekunden
    # Schalter: wie oft er im Bucket eingeschaltet wurde (0→1). None heißt "nicht erfasst" (Rollup aus der Zeit vor
    # der Zählung), nie 0 — eine Summe über ein Fenster mit unbekannten Anteilen ist selbst unbekannt (sum_counts).
    on_count: int | None = None
    # Zustand: Index -> (Sekunden in diesem Zustand, wie oft er im Bucket begann).
    # Die Summe der Begin-Zähler ergibt die Wechsel (ROADMAP 1.29).
    states: dict[int, tuple[float, int]] | None = None
    # Standard: Sekunden des Buckets, für die ein Wert galt (compute_duration_rollup). None heißt, der Mittelwert
    # wurde noch nach Anzahl der Meldungen gebildet.
    covered_seconds: float | None = None
    # Standard: Zahl der Meldungen im Bucket; 0 heißt, dass nur der gehaltene Wert gilt. None wie bei covered_seconds.
    reports: int | None = None


def merge_state_rows(rows: list[FineRow], bucket_start: float) -> FineRow:
    """Fasst Zustands-Zeilen zu einem gröberen Bucket zusammen — Sekunden und
    Begin-Zähler addieren sich je Zustand."""
    merged: dict[int, list] = {}
    for row in rows:
        for idx, (seconds, entries) in (row.states or {}).items():
            acc = merged.setdefault(idx, [0.0, 0])
            acc[0] += seconds
            acc[1] += entries
    return FineRow(
        bucket_start=bucket_start,
        states={idx: (seconds, entries) for idx, (seconds, entries) in sorted(merged.items())},
    )


def sum_counts(rows: list[FineRow]) -> int | None:
    """Summe der Einschaltvorgänge; unbekannt, sobald ein Teil unbekannt ist.

    Eine Teilsumme wäre falsch niedrig und sähe richtig aus: Ein Monat, dessen erste Wochen aus der Zeit vor der
    Zählung stammen, zeigte sonst \"3 Vorgänge\" statt \"nicht erfasst\"."""
    total = 0
    for row in rows:
        if row.on_count is None:
            return None
        total += row.on_count
    return total


def read_rollup_table(path: Path) -> pa.Table:
    """Liest eine Rollup-Datei oder ein Dataset-Verzeichnis mit einheitlichem Schema.

    pyarrow nimmt bei einem Verzeichnis das Schema der ERSTEN Datei und lässt Spalten weg, die dort fehlen. Seit
    ``on_count`` (Schalter) und ``covered_seconds`` (Messwerte) liegen Segmente ohne und mit der Spalte nebeneinander;
    ohne diese Vereinheitlichung verschwände sie, solange das älteste Segment sie nicht kennt. Fehlende Werte kommen
    als null."""
    if not path.is_dir():
        return pq.read_table(path)
    files = [f for f in parquet_files(path) if not f.name.startswith(".")]
    if len(files) < 2:
        return pq.read_table(path)
    schema = pa.unify_schemas([pq.read_schema(f) for f in files])
    return pq.read_table(path, schema=schema)


def rollup_dir(data_dir: Path, entity_id: str) -> Path:
    return entity_dir(data_dir, "rollup", entity_id)


def rollup_path(data_dir: Path, entity_id: str, level: str) -> Path:
    return rollup_dir(data_dir, entity_id) / f"{level}.parquet"


def _month_str(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def segment_name(year: int, month: int) -> str:
    """Dateiname des Monatssegments in einem Rollup-Dataset (siehe _append_table())."""
    return f"{_month_str(year, month)}.parquet"


def last_point_before_month(data_dir: Path, entity_id: str, year: int, month: int) -> tuple[float, float] | None:
    """Last raw (ts, value) of the most recent archive month file before ``year-month``,
    the reference value for the counter delta at the start of the month (concept
    section 05). Searches backwards past months without any file, so the first
    increase after a quiet month is not lost (same rule as query._boundary_value)."""
    archive_dir = entity_dir(data_dir, "archive", entity_id)
    if not archive_dir.exists():
        return None
    target = _month_str(year, month)
    for path in parquet_files(archive_dir, "????-??.parquet", reverse=True):
        if path.stem >= target:
            continue
        table = pq.read_table(path, columns=["ts", "value"])
        # Eine Unsinnszeile (nach 2100, nan) wäre sonst die „letzte“ und ließe dem Folgemonat die Haltedauer fehlen.
        table = table.filter(pc.less_equal(table.column("ts"), MAX_EVENT_TS)).sort_by("ts")
        if table.num_rows:
            return table.column("ts")[-1].as_py(), table.column("value")[-1].as_py()
    return None


def last_value_before_month(data_dir: Path, entity_id: str, year: int, month: int) -> float | None:
    """Nur der Wert aus last_point_before_month()."""
    point = last_point_before_month(data_dir, entity_id, year, month)
    return None if point is None else point[1]


def _absolute(ts: float) -> datetime:
    """Bucket-Anfang als UTC-Zeitpunkt. Für Stunden und Sub-Tages-Buckets: In Ortszeit wären die beiden
    02:00-Stunden nach der Herbst-Zeitumstellung als Schlüssel gleich (Python ignoriert ``fold``), und
    „+ 1 Stunde“ ergäbe dort zwei echte Stunden (Code-Review S8). ``.timestamp()`` bleibt unverändert."""
    return datetime.fromtimestamp(ts, timezone.utc)


def _bucket_key(ts: float, tz: ZoneInfo, level: str) -> datetime:
    """"tag"/"stunde" sind die persistierten Rollup-Stufen; "monat"/"jahr" werden
    zusätzlich von query.py genutzt, um die noch laufende Periode live aus dem
    Hot Buffer als einen einzelnen Bucket zu berechnen (siehe query.py)."""
    local = datetime.fromtimestamp(ts, tz)
    if level == "tag":
        return local.replace(hour=0, minute=0, second=0, microsecond=0)
    if level == "stunde":
        return _absolute(local.replace(minute=0, second=0, microsecond=0).timestamp())
    if level == "monat":
        return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if level == "jahr":
        return local.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    raise ValueError(tr("Unbekanntes Bucket-Level: {level}", level=level))


def _named_bucket_next(level: str):
    """Start des jeweils nächsten Buckets. Tag, Monat und Jahr als Datumsarithmetik in Ortszeit (Monate mit
    28-31 Tagen, Tage mit 23/25 Stunden); die Stunde auf dem absoluten Schlüssel aus ``_bucket_key``, also
    wirklich +3600 s, auch in der doppelten Stunde der Herbst-Zeitumstellung."""
    if level == "tag":
        return lambda start: start + timedelta(days=1)
    if level == "stunde":
        return lambda start: start + timedelta(hours=1)
    if level == "monat":
        def _next(start: datetime) -> datetime:
            year, month = (start.year + 1, 1) if start.month == 12 else (start.year, start.month + 1)
            return start.replace(year=year, month=month)
        return _next
    if level == "jahr":
        return lambda start: start.replace(year=start.year + 1)
    raise ValueError(tr("Unbekanntes Bucket-Level: {level}", level=level))


def named_bucket_key(tz: ZoneInfo, level: str):
    """Bucket-Funktion für die benannten Stufen tag/stunde/monat/jahr — öffentlicher
    Wrapper um _bucket_key, für query.py (Live-Berechnung der laufenden Periode)."""
    return lambda ts: _bucket_key(ts, tz, level)


def named_bucket_next(tz: ZoneInfo, level: str):
    """Passende bucket_next_fn zu named_bucket_key — für compute_fine_rollup_with_key,
    damit lang laufende Schalter-Intervalle korrekt über mehrere Buckets verteilt werden."""
    return _named_bucket_next(level)


def seconds_bucket_key(tz: ZoneInfo, bucket_seconds: int):
    """Bucket-Funktion für Sub-Tages-Auflösungen (Stunde/Tag-Ansicht in query.py,
    nie persistiert). Rundet auf lokale Kalendertag-Grenzen ab, nicht auf UTC —
    sonst würde z. B. ein 5-Minuten-Bucket um Mitternacht Europe/Berlin verrutschen."""

    def key_fn(ts: float) -> datetime:
        # Abstand zur lokalen Mitternacht in echten Sekunden: Die Differenz zweier Ortszeiten derselben Zone
        # rechnet in Wanduhrzeit und ließe die beiden 02:00-Stunden am Herbst-Umstellungstag verschmelzen.
        local = datetime.fromtimestamp(ts, tz)
        day_start = local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        bucket_index = int((ts - day_start) // bucket_seconds)
        return _absolute(day_start + bucket_index * bucket_seconds)

    return key_fn


def seconds_bucket_next(bucket_seconds: int):
    """Passende bucket_next_fn zu seconds_bucket_key."""
    return lambda start: start + timedelta(seconds=bucket_seconds)


def _sane_rows(rows: list[tuple]) -> list[tuple]:
    """Rohzeilen ohne Zeitstempel nach 2100 (oder nan). Eine einzelne Unsinnszeile im Archiv ließe sonst die
    Bucket-Schleifen bis ins Jahr 569 Millionen laufen (Schalter/Zustand: Stillstand) oder in ``fromtimestamp``
    scheitern (Zähler). Die Zeilen sind nach Zeit sortiert, der Normalfall kostet deshalb nur einen Blick aufs Ende."""
    if rows and not rows[-1][0] <= MAX_EVENT_TS:
        return [row for row in rows if row[0] <= MAX_EVENT_TS]
    return rows


def compute_fine_rollup(
    rows: list[tuple[float, float]],
    aggregation_type: str,
    level: str,
    tz: ZoneInfo,
    boundary_value: float | None,
    window_end_ts: float,
    window_start_ts: float | None = None,
    counter_rule: str = counter_rule_mod.RULE_CLIP,
    boundary_ts: float | None = None,
    counter_offsets: Sequence[tuple[float, float]] = (),
) -> tuple[list[FineRow], float | None]:
    """Verdichtet sortierte (ts, value)-Rohzeilen auf benannte Buckets (tag/stunde/monat/jahr).

    Gibt die Bucket-Zeilen zurück sowie (nur für Zähler relevant) den letzten
    gesehenen Rohwert, damit der Aufrufer ihn als boundary_value an den
    nächsten Monat/Aufruf weiterreichen kann.
    """
    return compute_fine_rollup_with_key(
        rows,
        aggregation_type,
        lambda ts: _bucket_key(ts, tz, level),
        boundary_value,
        window_end_ts,
        bucket_next_fn=_named_bucket_next(level),
        window_start_ts=window_start_ts,
        counter_rule=counter_rule,
        boundary_ts=boundary_ts,
        counter_offsets=counter_offsets,
    )


def compute_fine_rollup_with_key(
    rows: list[tuple],
    aggregation_type: str,
    bucket_key_fn,
    boundary_value: float | None,
    window_end_ts: float,
    bucket_next_fn=None,
    window_start_ts: float | None = None,
    counter_rule: str = counter_rule_mod.RULE_CLIP,
    boundary_ts: float | None = None,
    counter_offsets: Sequence[tuple[float, float]] = (),
) -> tuple[list[FineRow], float | None]:
    """Wie compute_fine_rollup, aber mit einer frei wählbaren Bucket-Funktion —
    genutzt von query.py für die Sekunden-genauen Stunde/Tag-Ansichten.

    bucket_next_fn (Bucket-Start -> nächster Bucket-Start) wird nur für Schalter-
    Entitäten gebraucht: ein Intervall, das länger als ein Bucket "an" bleibt
    (z. B. ein Regensensor, der stundenlang unverändert meldet), muss korrekt auf
    alle betroffenen Buckets aufgeteilt werden statt komplett im Start-Bucket zu
    landen — sonst zeigt ein einzelner 5-Minuten-Bucket z. B. 3000 Sekunden "an".

    rows sind (ts, value). Bei Standard-Entitäten darf eine Zeile um (min_value, max_value) erweitert sein: Die
    Live-Auflösung und die Verdichtung speichern je Fenster den echten kleinsten und größten Rohwert neben dem
    Mittel. Min/Max des Buckets sind dann die echten Extremwerte statt "Min/Max der Mittelwerte" (ein kurzer Frost
    von −1 °C bei einem Stundenmittel von +0,5 °C ginge sonst verloren).

    window_start_ts gilt nur für Zustände: boundary_value ist dort der Zustand,
    der beim Fensteranfang schon galt, und reicht von window_start_ts bis zum
    ersten Wechsel im Fenster. Ohne ihn fehlte jedem Monat die Zeit bis zu
    seinem ersten Wechsel, und ein Monat ganz ohne Wechsel bliebe leer.

    counter_rule gilt nur für Zähler: die Regel der Entität (``counter_rule.rule_for_entity``), der Zuwachs je Wert
    kommt aus ``counter_rule.counter_deltas``. Ohne Angabe ``max(0, Δ)``.

    counter_offsets: ausgeglichene Sprünge eines Zählers (``Index.counter_offsets``). Dann gehört zu boundary_value auch
    sein Zeitpunkt boundary_ts, sonst fehlte der Abzug beim ersten Wert des Fensters.
    """
    rows = _sane_rows(rows)
    if aggregation_type == STATE_TYPE:
        return _compute_state_rollup(
            rows, bucket_key_fn, boundary_value, window_start_ts, window_end_ts, bucket_next_fn
        ), (rows[-1][1] if rows else boundary_value)

    # Schalter: War er beim Fensteranfang schon „an“ und wechselt erst später (oder gar nicht), zählt die Zeit ab
    # Fensteranfang trotzdem als Einschaltdauer — wie bei den Zuständen (_compute_state_rollup). Sonst fehlt etwa dem
    # laufenden Tag die Regenzeit, wenn der Regen am Vorabend begann und seitdem kein Wechsel kam.
    carried_on = (
        aggregation_type == "switch"
        and boundary_value is not None and boundary_value >= 0.5
        and window_start_ts is not None
        and (not rows or rows[0][0] > window_start_ts)
    )

    if not rows and not carried_on:
        return [], boundary_value

    if aggregation_type == "counter":
        buckets: dict[datetime, float] = {}
        deltas = counter_rule_mod.counter_deltas(
            [row[1] for row in rows], boundary_value, counter_rule,
            ts=[row[0] for row in rows] if counter_offsets else None, previous_ts=boundary_ts, offsets=counter_offsets,
        ).to_pylist()
        for row, delta in zip(rows, deltas):
            key = bucket_key_fn(row[0])
            buckets[key] = buckets.get(key, 0.0) + delta
        prev_value = rows[-1][1]
        fine = [
            FineRow(bucket_start=key.timestamp(), value=total)
            for key, total in sorted(buckets.items())
        ]
        return fine, prev_value

    if aggregation_type == "standard":
        sums: dict[datetime, list[float]] = {}
        lows: dict[datetime, list[float]] = {}
        highs: dict[datetime, list[float]] = {}
        for row in rows:
            ts, value = row[0], row[1]
            low = row[2] if len(row) > 2 and row[2] is not None else value
            high = row[3] if len(row) > 3 and row[3] is not None else value
            key = bucket_key_fn(ts)
            sums.setdefault(key, []).append(value)
            lows.setdefault(key, []).append(low)
            highs.setdefault(key, []).append(high)
        fine = [
            FineRow(
                bucket_start=key.timestamp(),
                value=sum(values) / len(values),
                min_value=min(lows[key]),
                max_value=max(highs[key]),
            )
            for key, values in sorted(sums.items())
        ]
        return fine, None

    if aggregation_type == "switch":
        if bucket_next_fn is None:
            raise ValueError(tr("bucket_next_fn wird für Schalter-Entitäten benötigt"))
        on_seconds: dict[datetime, float] = {}
        # Der übernommene „an“-Zustand ist nur ein Anfangsabschnitt für die Dauer; als Einschaltvorgang zählt er
        # unten nicht (die Schleife über die Einschaltvorgänge nimmt weiter nur echte Zeilen).
        intervals = [(window_start_ts, boundary_value), *rows] if carried_on else rows
        for i, (ts, value) in enumerate(intervals):
            if i % write_priority.ROWS_PER_BREATH == 0:
                write_priority.breathe()
            interval_end = intervals[i + 1][0] if i + 1 < len(intervals) else window_end_ts
            if value < 0.5:
                continue
            # Ein "an"-Intervall kann mehrere Buckets überspannen (z. B. ein
            # Regensensor, der stundenlang unverändert meldet) — deshalb wird
            # die Dauer an jeder Bucket-Grenze abgeschnitten und korrekt verteilt,
            # statt komplett dem Start-Bucket zugerechnet zu werden.
            current = ts
            while current < interval_end:
                bucket_start = bucket_key_fn(current)
                bucket_end_ts = bucket_next_fn(bucket_start).timestamp()
                segment_end = min(interval_end, bucket_end_ts)
                on_seconds[bucket_start] = on_seconds.get(bucket_start, 0.0) + max(
                    0.0, segment_end - current
                )
                current = segment_end
        # Einschaltvorgänge: nur ein Wechsel auf "an" zählt. Der vom Fensteranfang übernommene Zustand ist keiner,
        # und ein doppelt gemeldetes "an" (Import, Neustart von HA) auch nicht — dieselbe Regel wie bei den
        # Zustands-Entitäten (_compute_state_rollup). Ohne bekannten Vorzustand zählt das erste "an".
        starts: dict[datetime, int] = {}
        was_on = None if boundary_value is None else boundary_value >= 0.5
        for ts, value in rows:
            is_on = value >= 0.5
            if is_on and was_on is not True:
                key = bucket_key_fn(ts)
                starts[key] = starts.get(key, 0) + 1
            was_on = is_on
        # Ein Bucket mit Einschaltvorgang, aber ohne Dauer (An und Aus im selben Zeitstempel) bekommt trotzdem eine
        # Zeile; ohne Dauer UND ohne Vorgang bleibt es bei keiner Zeile wie bisher.
        fine = [
            FineRow(bucket_start=key.timestamp(), on_seconds=on_seconds.get(key, 0.0), on_count=starts.get(key, 0))
            for key in sorted(on_seconds.keys() | starts.keys())
        ]
        return fine, None

    raise ValueError(tr("Unbekannter Aggregationstyp: {aggregation_type}", aggregation_type=aggregation_type))


#: Ohne Ausfallmeldung gilt ein Wert höchstens so lange (Sekunden), damit ein toter Sensor nicht tagelang seinen
#: letzten Wert behält. Der Wert 0 gilt länger: Eine PV-Anlage schweigt in Winternächten über 12 Stunden.
HOLD_LIMIT_SECONDS = 12 * 3600.0
HOLD_LIMIT_ZERO_SECONDS = 24 * 3600.0


#: Abstand einer Haltezeile zum Fensterende davor. Ein Bruchteil, den Home Assistant nicht erzeugen kann: Seine Zeitstempel
#: haben Mikrosekunden, 1/1024 s liegt dazwischen. So ist die Zeile ohne eigene Spalte zu erkennen, auch im Archiv.
CARRY_OFFSET = 1.0 / 1024.0


def is_carry(row: tuple) -> bool:
    """Haltezeile hinter einem zusammengefassten Fenster: der letzte Rohwert des Fensters, der ab seinem Ende gilt.

    Geschrieben von Live-Auflösung und Verdichtung (resolution.py). Sie ist keine Meldung: Sie zählt für den Wert und die
    Dauer, aber nicht für Min/Max und die Zahl der Meldungen."""
    return row[0] - math.floor(row[0]) == CARRY_OFFSET and (len(row) < 3 or row[2] is None)


def _resolved_window_seconds(rows: list[tuple]) -> float:
    """Fensterlänge zusammengefasster Zeilen (Live-Auflösung, Verdichtung): ihr kleinster Abstand, auf volle
    30 Sekunden gerundet (die letzte Zeile eines verdichteten Monats steht eine Sekunde vor dem Monatsende).

    Aus den Zeilen statt aus der Einstellung der Entität, weil die sich nachträglich geändert haben kann.
    0, wenn es keine zwei solchen Zeilen gibt."""
    stamps = [row[0] for row in rows if len(row) > 2 and row[2] is not None]
    gaps = [later - earlier for earlier, later in pairwise(stamps) if later > earlier]
    return math.ceil(min(gaps) / 30.0) * 30.0 if gaps else 0.0


def _merge_outages(outages: list[tuple[float, float | None]]) -> list[tuple[float, float]]:
    """Ausfälle sortiert und ohne Überlappung; ein offener Ausfall (Ende None) reicht ins Unendliche."""
    merged: list[tuple[float, float]] = []
    for start, end in sorted((start, math.inf if end is None else end) for start, end in outages):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def compute_duration_rollup(
    rows: list[tuple],
    boundary: tuple[float, float] | None,
    bucket_key_fn,
    bucket_next_fn,
    window_start_ts: float,
    hold_end_ts: float,
    outages: list[tuple[float, float | None]] | None = None,
    outages_known_from: float | None = None,
    resolved_window: float | None = None,
    reported_only: bool = False,
    configured_window: float | None = None,
) -> list[FineRow]:
    """Messwert-Buckets nach Dauer: Jeder Wert zählt so lange, wie er galt (UMSETZUNGSPLAN_MITTELWERTE_NACH_DAUER.md).

    rows sind sortierte (ts, value) oder (ts, value, min_value, max_value); boundary ist der letzte Rohwert vor dem
    Fenster samt Zeitstempel. hold_end_ts ist das Fensterende oder „jetzt“, je nachdem, was früher liegt.

    * Ein Rohwert gilt bis zum nächsten. Eine zusammengefasste Zeile (Min/Max gesetzt) trägt das ENDE ihres Fensters
      und gilt zusätzlich rückwärts für dieses Fenster. Das erste Fenster nach hold_end_ts darf deshalb in rows stehen:
      Es zählt mit dem Teil, der davor liegt. resolved_window ist die eingestellte Fensterlänge, falls bekannt; in
      einem kurzen Ausschnitt lässt sie sich aus den Abständen der Zeilen allein nicht sicher ablesen.
    * outages (Beginn, Ende oder None für „läuft noch“) zählen weder zum Wert noch zur Dauer. Zeilen darin sind
      selbst nachgeschriebene Lebenszeichen und keine Messung.
    * Ab outages_known_from werden Ausfälle gemeldet, Stille heißt dort „unverändert“. Ein Wert von davor gilt
      höchstens HOLD_LIMIT_SECONDS (0: HOLD_LIMIT_ZERO_SECONDS); None heißt, dass die Grenze immer gilt.
    * Min/Max kommen nur aus Meldungen im Bucket. Nur ein Bucket ohne Meldung nimmt den gehaltenen Wert: Sonst
      erschiene ein Tageshöchstwert, der kurz nach Mitternacht auf 0 springt, als Höchstwert des neuen Tages.
    * configured_window ist die eingestellte Fensterlänge nur für die Frage, ob eine zusammengefasste Zeile ganz im
      Ausfall liegt. Bei wenigen Zeilen im Monat ist der Abstand, aus dem sie sonst folgt, der des Lebenszeichens.
    * reported_only liefert nur Buckets mit Meldung und überspringt die übrigen, statt jeden Bucket eines gehaltenen
      Werts zu durchlaufen. Die gelieferten Buckets sind bitgleich zu denen ohne den Schalter.

    Ein Bucket ohne abgedeckte Zeit fehlt in der Antwort."""
    rows = _sane_rows(rows)
    gaps = _merge_outages(outages or [])
    resolved_window = min((w for w in (_resolved_window_seconds(rows), resolved_window) if w), default=0.0)

    inside_window = min((w for w in (resolved_window, configured_window) if w), default=0.0)

    # (gilt ab, Zeitstempel, Wert, Min, Max); Min/Max None bei Randwert und Haltezeile, sie sind keine Meldung im Fenster.
    timeline: list[tuple[float, float, float, float | None, float | None]] = []
    previous_ts = -math.inf
    if boundary is not None:
        timeline.append((boundary[0], boundary[0], boundary[1], None, None))
        previous_ts = boundary[0]
    gap_index = 0
    for row in rows:
        ts, value = row[0], row[1]
        resolved = len(row) > 2 and row[2] is not None
        if ts > hold_end_ts and not (resolved and ts - resolved_window < hold_end_ts):
            break
        while gap_index < len(gaps) and gaps[gap_index][1] <= ts:
            gap_index += 1
        if not resolved and gap_index < len(gaps) and gaps[gap_index][0] < ts:
            continue
        if is_carry(row):
            low = high = None
        else:
            low = row[2] if resolved else value
            high = row[3] if resolved and len(row) > 3 and row[3] is not None else value
        valid_from = max(previous_ts, ts - resolved_window) if resolved else ts
        if (
            resolved and low is not None and inside_window and low == high and math.isclose(value, low, rel_tol=1e-9)
            and gap_index < len(gaps) and gaps[gap_index][0] <= ts - inside_window
        ):
            # Das ganze Fenster liegt im Ausfall: zusammengefasste Lebenszeichen, keine Meldung für Min/Max. Der Wert
            # bleibt aber bekannt: Kommt der Sensor unverändert zurück, speichert der Filter nichts, und er gilt weiter.
            low = high = None
            valid_from = max(previous_ts, ts - inside_window)
        elif low is None:
            valid_from = max(previous_ts, ts - CARRY_OFFSET)  # Haltezeile: genau ab dem Fensterende
        timeline.append((valid_from, ts, value, low, high))
        previous_ts = ts

    # je Bucket: gewichtete Summe, Dauer, Min und Max der Meldungen, Min und Max der gehaltenen Werte, Zahl der Meldungen
    acc: dict[float, list] = {}
    bucket_start = bucket_end = -math.inf
    entry: list = []

    def enter_bucket(ts: float) -> None:
        nonlocal bucket_start, bucket_end, entry
        key = bucket_key_fn(ts)
        bucket_start, bucket_end = key.timestamp(), bucket_next_fn(key).timestamp()
        entry = acc.setdefault(bucket_start, [0.0, 0.0, None, None, None, None, 0])

    gap_index = 0
    for i, (valid_from, ts, value, low, high) in enumerate(timeline):
        limit = math.inf
        if outages_known_from is None or ts < outages_known_from:
            limit = ts + (HOLD_LIMIT_ZERO_SECONDS if value == 0 else HOLD_LIMIT_SECONDS)
        following = timeline[i + 1][0] if i + 1 < len(timeline) else math.inf
        current = max(valid_from, window_start_ts)
        end = min(following, limit, hold_end_ts)
        # Eine Meldung zählt für Min/Max auch, wenn sie keine Dauer hat (zwei Werte im selben Zeitstempel).
        # Bei einer zusammengefassten Zeile gilt das für jeden Bucket ihres Fensters, nicht für die Zeit danach.
        reported_until = ts if valid_from < ts else math.nextafter(ts, math.inf)
        if low is not None and current < reported_until:
            mark = current
            while mark < reported_until and mark < hold_end_ts:
                if not bucket_start <= mark < bucket_end:
                    enter_bucket(mark)
                entry[2] = low if entry[2] is None else min(entry[2], low)
                entry[3] = high if entry[3] is None else max(entry[3], high)
                entry[6] += 1
                mark = bucket_end
        while current < end:
            while gap_index < len(gaps) and gaps[gap_index][1] <= current:
                gap_index += 1
            stop = end
            if gap_index < len(gaps):
                if gaps[gap_index][0] <= current:
                    current = gaps[gap_index][1]
                    continue
                stop = min(end, gaps[gap_index][0])
            if not bucket_start <= current < bucket_end:
                enter_bucket(current)
            stop = min(stop, bucket_end)
            duration = stop - current
            entry[0] += value * duration
            entry[1] += duration
            entry[4] = value if entry[4] is None else min(entry[4], value)
            entry[5] = value if entry[5] is None else max(entry[5], value)
            current = stop
            if reported_only and reported_until <= current == bucket_end < following:
                # Bis zur nächsten Zeile kommt keine Meldung mehr. Weiter am Anfang des Buckets, in dem sie beginnt:
                # Dort zählt der gehaltene Wert davor mit.
                if following == math.inf:
                    break
                current = max(current, bucket_key_fn(following).timestamp())
    return [
        FineRow(
            bucket_start=start,
            value=weighted / covered,
            min_value=low if low is not None else held_low,
            max_value=high if high is not None else held_high,
            covered_seconds=covered,
            reports=reports,
        )
        for start, (weighted, covered, low, high, held_low, held_high, reports) in sorted(acc.items())
        if covered > 0 and (reports or not reported_only)
    ]


def _compute_state_rollup(
    rows: list[tuple[float, float]],
    bucket_key_fn,
    boundary_value: float | None,
    window_start_ts: float | None,
    window_end_ts: float,
    bucket_next_fn,
) -> list[FineRow]:
    """Dauer je Zustand und Bucket — die Verallgemeinerung von on_seconds.

    Ein Abschnitt zählt nur dort als Beginn, wo der Zustand tatsächlich
    wechselt: der vom Fensteranfang übernommene Zustand ist keiner, und ein
    doppelt gemeldeter gleicher Zustand (Import, Neustart von HA) auch nicht.
    """
    if bucket_next_fn is None:
        raise ValueError(tr("bucket_next_fn wird für Zustands-Entitäten benötigt"))
    segments = list(rows)
    if boundary_value is not None and window_start_ts is not None and (
        not segments or segments[0][0] > window_start_ts
    ):
        segments.insert(0, (window_start_ts, boundary_value))
    acc: dict[datetime, dict[int, list]] = {}
    previous = boundary_value
    for i, (ts, value) in enumerate(segments):
        if i % write_priority.ROWS_PER_BREATH == 0:
            write_priority.breathe()
        idx = int(round(value))
        interval_end = segments[i + 1][0] if i + 1 < len(segments) else window_end_ts
        if previous is None or int(round(previous)) != idx:
            acc.setdefault(bucket_key_fn(ts), {}).setdefault(idx, [0.0, 0])[1] += 1
        previous = value
        current = ts
        while current < interval_end:
            bucket_start = bucket_key_fn(current)
            segment_end = min(interval_end, bucket_next_fn(bucket_start).timestamp())
            acc.setdefault(bucket_start, {}).setdefault(idx, [0.0, 0])[0] += max(0.0, segment_end - current)
            current = segment_end
    return [
        FineRow(
            bucket_start=key.timestamp(),
            states={idx: (seconds, entries) for idx, (seconds, entries) in sorted(per_state.items())},
        )
        for key, per_state in sorted(acc.items())
    ]


_STATE_SCHEMA = pa.schema(
    [
        ("bucket_start", pa.float64()),
        ("idx", pa.int32()),
        ("seconds", pa.float64()),
        ("entries", pa.int32()),
    ]
)


def _fine_schema(aggregation_type: str) -> pa.Schema:
    if aggregation_type == STATE_TYPE:
        return _STATE_SCHEMA
    if aggregation_type == "counter":
        return pa.schema([("bucket_start", pa.float64()), ("value", pa.float64())])
    if aggregation_type == "standard":
        return pa.schema(
            [
                ("bucket_start", pa.float64()),
                ("value", pa.float64()),
                ("min_value", pa.float64()),
                ("max_value", pa.float64()),
                ("covered_seconds", pa.float64()),
                ("reports", pa.int32()),
            ]
        )
    return pa.schema([("bucket_start", pa.float64()), ("on_seconds", pa.float64()), ("on_count", pa.int32())])


def _fine_rows_to_table(rows: list[FineRow], aggregation_type: str) -> pa.Table:
    if aggregation_type == STATE_TYPE:
        # Langformat: die Zahl der Zustände ist je Entität verschieden und kann
        # wachsen — mit einer Spalte je Zustand müsste jede Datei bei einem
        # neuen Zustand neu geschrieben werden (ROADMAP 1.29, Speicherung).
        flat = [
            (row.bucket_start, idx, seconds, entries)
            for row in rows
            for idx, (seconds, entries) in sorted((row.states or {}).items())
        ]
        return pa.table(
            {
                "bucket_start": [r[0] for r in flat],
                "idx": [r[1] for r in flat],
                "seconds": [r[2] for r in flat],
                "entries": [r[3] for r in flat],
            },
            schema=_STATE_SCHEMA,
        )
    if aggregation_type == "counter":
        return pa.table(
            {"bucket_start": [r.bucket_start for r in rows], "value": [r.value for r in rows]},
            schema=_fine_schema(aggregation_type),
        )
    if aggregation_type == "standard":
        return pa.table(
            {
                "bucket_start": [r.bucket_start for r in rows],
                "value": [r.value for r in rows],
                "min_value": [r.min_value for r in rows],
                "max_value": [r.max_value for r in rows],
                "covered_seconds": [r.covered_seconds for r in rows],
                "reports": [r.reports for r in rows],
            },
            schema=_fine_schema(aggregation_type),
        )
    return pa.table(
        {
            "bucket_start": [r.bucket_start for r in rows],
            "on_seconds": [r.on_seconds for r in rows],
            "on_count": [r.on_count for r in rows],
        },
        schema=_fine_schema(aggregation_type),
    )


def _segment_dir(path: Path) -> Path:
    """Stellt ein Parquet-Dataset-Verzeichnis her, ohne Legacy-Daten zu lesen.

    Frühere Versionen speicherten je Stufe genau eine Datei. Sie wird beim
    ersten neuen Segment per Rename als ``legacy.parquet`` in ein Dataset
    übernommen; das ist unabhängig von der Historiengröße und vermeidet ein
    vollständiges Dekomprimieren und Neuschreiben.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_name(f".{path.name}.segments-migration")
    if not path.exists() and staging.exists():
        staging.replace(path)
    if path.is_file():
        staging.mkdir(exist_ok=True)
        path.replace(staging / "legacy.parquet")
        staging.replace(path)
    else:
        path.mkdir(parents=True, exist_ok=True)
    return path


def _append_table(path: Path, new_rows: pa.Table, segment_key: str) -> None:
    """Schreibt genau ein unveränderliches Periodensegment atomar.

    Derselbe Schlüssel wird bei einer gezielten Neuberechnung ersetzt. Andere
    Monate/Jahre werden weder gelesen noch neu komprimiert.
    """
    dataset_dir = _segment_dir(path)
    target = dataset_dir / f"{segment_key}.parquet"
    temporary = dataset_dir / f".{segment_key}.tmp.parquet"
    pq.write_table(new_rows.sort_by("bucket_start"), temporary, compression="zstd")
    # Mit fsync vor dem Umbenennen: sonst kann das Ziel nach Stromausfall/hartem Kill als 0-Byte-Datei
    # zurückbleiben (Rename war schon auf der Platte, die Daten nicht).
    replace_durably(temporary, target)


def rows_for_extremes(rows: list[FineRow]) -> list[FineRow]:
    """Die Messwert-Zeilen, aus denen Tiefst- und Höchstwert eines Zeitraums kommen: nur die mit echten Meldungen.

    Eine Zeile ohne Meldung trägt den Wert von davor. Er zählt nur, wenn es im ganzen Zeitraum keine Meldung gibt, sonst
    stünde der Wert von gestern als Höchstwert von heute da."""
    return [r for r in rows if r.reports != 0] or rows


def merge_standard_rows(rows: list[FineRow], bucket_start: float, full_seconds: float = 3600.0) -> FineRow:
    """Fasst Messwert-Zeilen zu einem gröberen Bucket zusammen, gewichtet nach abgedeckter Zeit.

    Zeilen aus der Zeit vor der Rechnung nach Dauer kennen keine abgedeckte Zeit und zählen als volle Länge
    (``full_seconds``). Kennt keine Zeile sie, ist es das einfache Mittel wie früher."""
    valued = [r for r in rows if r.value is not None]
    measured = rows_for_extremes(valued)
    lows = [r.min_value for r in measured if r.min_value is not None]
    highs = [r.max_value for r in measured if r.max_value is not None]
    covered = reports = None
    if any(r.covered_seconds is not None for r in valued):
        weights = [full_seconds if r.covered_seconds is None else r.covered_seconds for r in valued]
        covered = sum(weights)
        average = sum(r.value * weight for r, weight in zip(valued, weights, strict=True)) / covered if covered else None
        if all(r.reports is not None for r in valued):
            reports = sum(r.reports for r in valued)
    else:
        average = sum(r.value for r in valued) / len(valued) if valued else None
    return FineRow(
        bucket_start=bucket_start,
        value=average,
        min_value=min(lows) if lows else None,
        max_value=max(highs) if highs else None,
        covered_seconds=covered,
        reports=reports,
    )


def _aggregate_fine_to_month(rows: list[FineRow], aggregation_type: str, month_start_ts: float) -> FineRow:
    if aggregation_type == STATE_TYPE:
        return merge_state_rows(rows, month_start_ts)
    if aggregation_type == "counter":
        return FineRow(bucket_start=month_start_ts, value=sum(r.value or 0.0 for r in rows))
    if aggregation_type == "standard":
        return merge_standard_rows(rows, month_start_ts)
    return FineRow(bucket_start=month_start_ts, on_seconds=sum(r.on_seconds or 0.0 for r in rows), on_count=sum_counts(rows))


aggregate_fine_to_month = _aggregate_fine_to_month
"""Öffentlicher Name für query.py: ein angeschnittener Monat wird dort aus
feineren Zeilen genauso verdichtet wie die Monatszeile beim Archivieren."""


def outage_context(
    index: Index | None, entity_id: str, start_ts: float, end_ts: float,
) -> tuple[list[tuple[float, float | None]], float | None]:
    """(Ausfälle im Fenster, seit wann Ausfälle gemeldet werden) für compute_duration_rollup()."""
    entity = index.get_entity(entity_id) if index is not None else None
    if entity is None:
        return [], None
    return index.list_value_outages(entity_id, start_ts, end_ts), entity["outages_since"]


def configured_window(index: Index | None, entity_id: str, year: int, month: int) -> float | None:
    """Fensterlänge eines Archivmonats laut Verdichtung oder Auflösung der Entität; None bei Rohwerten."""
    entity = index.get_entity(entity_id) if index is not None else None
    if entity is None:
        return None
    compacted = index.get_compacted_month(entity_id, year, month)
    return resolution_seconds(compacted["target_resolution"] if compacted is not None else entity["resolution"])


def append_completed_month(
    data_dir: Path,
    entity_id: str,
    aggregation_type: str,
    month_table: pa.Table,
    year: int,
    month: int,
    tz: ZoneInfo,
    hourly_rollup: bool = False,
    index: Index | None = None,
    counter_rule: str | None = None,
) -> None:
    """Wird direkt nach dem Archivieren eines Monats aufgerufen (siehe rotate.py).

    Schreibt die feine Rollup-Stufe (Tag bzw. Stunde) UND die Monats-Stufe
    fort. Für Zähler-Entitäten prüft es zusätzlich, ob damit ein
    vollständiges, vergangenes Kalenderjahr erreicht ist, und schreibt dann
    jahr.parquet fort.

    hourly_rollup=True schreibt für Zähler-Entitäten ZUSÄTZLICH zur normalen
    Tages-Stufe eine feinere Stunden-Stufe fort (additiv, ersetzt sie nicht —
    bestehende Leser wie query.py/retention.py erwarten weiterhin tag.parquet
    unverändert). Grundlage für die wochentagsweise Aggregation im
    Tageslastprofil bei Energiedashboard-Rollen (siehe energiedashboard_routes.py).

    index liefert die aufgezeichneten Ausfälle eines Messwerts (value_outages). Ohne ihn gilt für jeden Wert die feste
    Haltegrenze, siehe compute_duration_rollup().

    counter_rule: Zählerregel (counter_rule.py); ohne Angabe die der Entität aus ``index`` (ohne index
    ``max(0, Δ)``). Legt der Aufruf den Rollup-Ordner einer Zähler-Entität erst an, hält er die Regel dort fest; an
    einen bestehenden Ordner wird nur angehängt, dessen Kennung bleibt (ein Neuaufbau schreibt sie neu).
    """
    level = FINE_LEVEL[aggregation_type]
    if counter_rule is None:
        counter_rule = counter_rule_mod.rule_for_entity(index.get_entity(entity_id) if index is not None else None)
    new_rollup_folder = aggregation_type == "counter" and not rollup_dir(data_dir, entity_id).exists()
    fine_rows, hourly_rows, month_row = compute_completed_month(
        data_dir, entity_id, aggregation_type, month_table, year, month, tz,
        hourly_rollup=hourly_rollup, index=index, counter_rule=counter_rule,
    )
    for target_level, rows in ((level, fine_rows), ("stunde", hourly_rows)):
        if rows:
            _append_table(
                rollup_path(data_dir, entity_id, target_level),
                _fine_rows_to_table(rows, aggregation_type),
                _month_str(year, month),
            )
    _append_table(
        rollup_path(data_dir, entity_id, "monat"),
        _fine_rows_to_table([month_row], aggregation_type),
        _month_str(year, month),
    )

    if aggregation_type == "counter":
        _maybe_append_year(data_dir, entity_id, year, tz)
        if new_rollup_folder:
            counter_rule_mod.write_rule(rollup_dir(data_dir, entity_id), counter_rule)


def compute_completed_month(
    data_dir: Path,
    entity_id: str,
    aggregation_type: str,
    month_table: pa.Table,
    year: int,
    month: int,
    tz: ZoneInfo,
    hourly_rollup: bool = False,
    index: Index | None = None,
    counter_rule: str | None = None,
) -> tuple[list[FineRow], list[FineRow], FineRow]:
    """Rechnet einen Archivmonat, ohne zu schreiben: (feine Stufe, zusätzliche Stunden-Stufe eines Zählers, Monatszeile).

    Parameter wie append_completed_month()."""
    level = FINE_LEVEL[aggregation_type]
    if counter_rule is None:
        counter_rule = counter_rule_mod.rule_for_entity(index.get_entity(entity_id) if index is not None else None)
    rows_raw: list[tuple] = sorted(
        zip(month_table.column("ts").to_pylist(), month_table.column("value").to_pylist())
    )
    if (
        aggregation_type == "standard"
        and "min_value" in month_table.column_names
        and "max_value" in month_table.column_names
    ):
        # Zeilen mit gespeichertem Min/Max (Live-Auflösung, Verdichtung): die echten Extremwerte in den Rollup
        # übernehmen. Ältere Archive ohne diese Spalten bleiben bei (ts, value).
        rows_raw = sorted(
            zip(
                month_table.column("ts").to_pylist(),
                month_table.column("value").to_pylist(),
                month_table.column("min_value").to_pylist(),
                month_table.column("max_value").to_pylist(),
            ),
            key=lambda row: (row[0], row[1]),
        )

    # Zähler: Bezugswert für das erste Delta. Zustand und Schalter: der Zustand, der beim
    # Monatsanfang schon galt (siehe compute_fine_rollup_with_key).
    boundary_ts, boundary_value = (
        (last_point_before_month(data_dir, entity_id, year, month) or (None, None))
        if aggregation_type in ("counter", "switch", STATE_TYPE)
        else (None, None)
    )
    offsets = index.counter_offsets(entity_id) if aggregation_type == "counter" and index is not None else ()

    month_start = datetime(year, month, 1, tzinfo=tz)
    days_in_month = calendar.monthrange(year, month)[1]
    month_end = datetime(year, month, days_in_month, 23, 59, 59, tzinfo=tz) + timedelta(seconds=1)

    if aggregation_type == "standard":
        outages, known_from = outage_context(index, entity_id, month_start.timestamp(), month_end.timestamp())
        fine_rows = compute_duration_rollup(
            rows_raw, last_point_before_month(data_dir, entity_id, year, month),
            named_bucket_key(tz, level), named_bucket_next(tz, level),
            month_start.timestamp(), month_end.timestamp(), outages, known_from,
            configured_window=configured_window(index, entity_id, year, month) if outages else None,
        )
    else:
        fine_rows, _ = compute_fine_rollup(
            rows_raw, aggregation_type, level, tz, boundary_value, month_end.timestamp(),
            window_start_ts=month_start.timestamp(), counter_rule=counter_rule,
            boundary_ts=boundary_ts, counter_offsets=offsets,
        )
    hourly_rows: list[FineRow] = []
    if aggregation_type == "counter" and hourly_rollup and level != "stunde":
        hourly_rows, _ = compute_fine_rollup(
            rows_raw, aggregation_type, "stunde", tz, boundary_value, month_end.timestamp(), counter_rule=counter_rule,
            boundary_ts=boundary_ts, counter_offsets=offsets,
        )
    return fine_rows, hourly_rows, _aggregate_fine_to_month(fine_rows, aggregation_type, month_start.timestamp())


def _maybe_append_year(data_dir: Path, entity_id: str, year: int, tz: ZoneInfo) -> None:
    now_year = datetime.now(tz).year
    if year >= now_year:
        return  # nur vergangene, vollständige Jahre verdichten

    monat_path = rollup_path(data_dir, entity_id, "monat")
    if not monat_path.exists():
        return
    year_start = datetime(year, 1, 1, tzinfo=tz).timestamp()
    year_end = datetime(year + 1, 1, 1, tzinfo=tz).timestamp()
    table = pq.read_table(
        monat_path,
        filters=[("bucket_start", ">=", year_start), ("bucket_start", "<", year_end)],
    )
    months_in_year = table.num_rows
    if months_in_year < 12:
        return  # Jahr noch nicht vollständig archiviert

    jahr_path = rollup_path(data_dir, entity_id, "jahr")
    if jahr_path.exists():
        existing_years = pq.read_table(
            jahr_path,
            columns=["bucket_start"],
            filters=[("bucket_start", "=", year_start)],
        )
        if existing_years.num_rows:
            return  # schon geschrieben

    total = sum(table.column("value").to_pylist())
    _append_table(
        jahr_path,
        pa.table({"bucket_start": [year_start], "value": [total]}, schema=_fine_schema("counter")),
        f"{year:04d}",
    )


def period_span(tz: ZoneInfo, year: int, month: int | None = None) -> tuple[float, float]:
    """Anfang und (exklusives) Ende eines Kalenderjahres oder -monats als Zeitstempel.

    Ein Kalenderzeitraum ist ein zusammenhängendes Intervall — zwei Grenzen
    genügen also, wo die frühere Fassung jede einzelne Zeile in ein datetime
    umwandelte, um Jahr und Monat abzulesen.

    Nachgeprüft, weil die Gleichwertigkeit an Zeitumstellungen scheitern
    KÖNNTE: über alle 598 Zonen der Zeitzonendatenbank und alle Monatsgrenzen
    von 1970 bis 2040 sind beide Formulierungen deckungsgleich — auch an den
    396 Grenzen, an denen die lokale Mitternacht des Ersten wegen einer
    Umstellung gar nicht existiert (Africa/Cairo 2014-08 etwa springt direkt
    auf 01:00). Dort sekundenweise über je drei Stunden abgetastet.
    """
    if month is None:
        return (
            datetime(year, 1, 1, tzinfo=tz).timestamp(),
            datetime(year + 1, 1, 1, tzinfo=tz).timestamp(),
        )
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    return (
        datetime(year, month, 1, tzinfo=tz).timestamp(),
        datetime(next_year, next_month, 1, tzinfo=tz).timestamp(),
    )


def drop_rows_in_spans(path: Path, dataset_dir: Path | None, spans: list[tuple[float, float]]) -> None:
    """Entfernt aus EINER Rollup-Datei alle Zeilen, deren bucket_start in eine
    der Zeitspannen fällt. Bleibt keine Zeile übrig, verschwindet die Datei —
    und mit ihr ein leer gewordenes Dataset-Verzeichnis.

    Die Maske entsteht in pyarrow statt in Python. Die frühere Fassung baute je
    Zeile zwei datetime-Objekte, um Jahr und Monat zu vergleichen; an einer
    Stunden-Stufe mit 104.530 Zeilen gemessen waren das 52,6 der 79,1 ms eines
    Beschnitts — mehr als Lesen (2,6 ms) und Schreiben (23,9 ms) zusammen.
    Gelesen wird weiterhin die ganze Datei; das war nie der teure Teil.
    """
    if not spans:
        return
    table = pq.read_table(path)
    if table.num_rows == 0:
        # Eigener Ausgang, kein Schönheitsfehler: pc.all() liefert auf einer
        # leeren Maske weder True noch False, sondern Null. Ohne diese Zeile
        # fiele eine leere Datei in den Zweig "nichts bleibt übrig" und würde
        # gelöscht — die frühere Fassung ließ sie liegen (all([]) ist True),
        # und dabei bleibt es.
        return
    starts = table.column("bucket_start")
    keep = None
    for start_ts, end_ts in spans:
        outside = pc.or_(pc.less(starts, start_ts), pc.greater_equal(starts, end_ts))
        keep = outside if keep is None else pc.and_(keep, outside)
    if pc.all(keep).as_py():
        return
    if not pc.any(keep).as_py():
        path.unlink()
        if dataset_dir is not None and not any(dataset_dir.iterdir()):
            dataset_dir.rmdir()
        return
    write_file_atomically(path, lambda tmp: pq.write_table(table.filter(keep), tmp, compression="zstd"))


def _remove_rows_for_month(path: Path, tz: ZoneInfo, year: int, month: int) -> None:
    """Entfernt Zeilen mit bucket_start im angegebenen Kalendermonat aus einer
    Rollup-Datei — für einen nachträglichen Archiv-Purge (cleanup.py), der den
    Rohdaten-Bestand eines bereits archivierten Monats verändert hat."""
    if not path.exists():
        return
    dataset_dir = path if path.is_dir() else None
    if dataset_dir is not None:
        segment = path / f"{_month_str(year, month)}.parquet"
        if segment.exists():
            segment.unlink()
        # Nur die einmalig übernommene Legacy-Datei kann zusätzlich Zeilen
        # dieses Monats enthalten. Periodensegmente bleiben unangetastet.
        path = path / "legacy.parquet"
        if not path.exists():
            if not any(dataset_dir.iterdir()):
                dataset_dir.rmdir()
            return
    drop_rows_in_spans(path, dataset_dir, [period_span(tz, year, month)])


def _remove_row_for_year(path: Path, tz: ZoneInfo, year: int) -> None:
    if not path.exists():
        return
    dataset_dir = path if path.is_dir() else None
    if dataset_dir is not None:
        segment = path / f"{year:04d}.parquet"
        if segment.exists():
            segment.unlink()
        path = path / "legacy.parquet"
        if not path.exists():
            if not any(dataset_dir.iterdir()):
                dataset_dir.rmdir()
            return
    drop_rows_in_spans(path, dataset_dir, [period_span(tz, year)])


def remove_month(
    data_dir: Path, entity_id: str, aggregation_type: str, year: int, month: int, tz: ZoneInfo,
    hourly_rollup: bool = False,
) -> None:
    """Entfernt alle Rollup-Zeilen eines Monats ohne Ersatz — für den seltenen
    Fall, dass nach einem Archiv-Purge (cleanup.py) kein Rohwert des Monats
    mehr übrig ist (der komplette Monat war weich gelöscht)."""
    level = FINE_LEVEL[aggregation_type]
    _remove_rows_for_month(rollup_path(data_dir, entity_id, level), tz, year, month)
    if aggregation_type == "counter" and hourly_rollup and level != "stunde":
        _remove_rows_for_month(rollup_path(data_dir, entity_id, "stunde"), tz, year, month)
    _remove_rows_for_month(rollup_path(data_dir, entity_id, "monat"), tz, year, month)
    if aggregation_type == "counter":
        _remove_row_for_year(rollup_path(data_dir, entity_id, "jahr"), tz, year)


# Marker neben einer Archivdatei, solange deren Rollup-Zeilen noch nicht zu ihr passen. Jede Änderung an einem
# Archivmonat besteht aus zwei Dateioperationen (Archiv schreiben, Rollup neu berechnen), die sich nicht atomar
# zusammenfassen lassen: ein Absturz dazwischen ließ den Monat ohne oder mit veralteten Rollup-Zeilen zurück, die
# Zahlen in Charts und Statistik wichen dann von den Rohdaten ab, ohne dass etwas darauf hinwies. Gilt für die
# Rotation (neuer Monat), das Neuschreiben (Hinzufügen, Korrigieren, Verdichten) und den Archiv-Purge.
PENDING_SUFFIX = ".rollup-pending"
#: Marker je Entität: Die Rollups sind nicht mehr verlässlich (ein Archiv wurde verändert oder ein Neuaufbau
#: läuft) und müssen komplett neu gebaut werden. Liegt im Archivordner der Entität, ohne Endung .parquet.
REBUILD_MARKER = ".rebuild-pending"


@contextmanager
def pending(archive_path: Path, payload: dict | None = None):
    """Legt den Marker an, bevor das Archiv angefasst wird, und entfernt ihn erst, wenn auch das Rollup neu
    berechnet ist. Bei einem Fehler bleibt er stehen; repair_pending() holt das beim nächsten Start nach.

    Liefert den Marker: scheitert das atomare Schreiben der Archivdatei selbst, ist die Datei unverändert und es gibt
    nichts nachzuziehen, dann darf der Aufrufer ihn entfernen (siehe write_archive_pending).

    ``payload`` (JSON) hält fest, was der Aufrufer nach dem Ersetzen der Datei noch nachziehen muss; der Archiv-Purge
    legt hier ab, welche Markierungen er entfernen will (cleanup.finish_interrupted_purges).

    Lag schon ein Marker (eine frühere Änderung brach ab), bleibt er auch nach einem Erfolg liegen: Diese Änderung
    muss nicht alles nachziehen, was damals fehlte, etwa den Folgemonat. Das holt repair_pending()."""
    marker = archive_path.with_suffix(PENDING_SUFFIX)
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    earlier = marker.read_bytes() if marker.exists() else None
    if payload is not None:
        marker.write_text(json.dumps(payload), encoding="utf-8")
    elif earlier is None:
        marker.touch()
    try:
        yield marker
    except BaseException:
        # write_archive_pending() entfernt den Marker, wenn die Datei unverändert blieb; der frühere gilt weiter.
        if earlier is not None and not marker.exists():
            marker.write_bytes(earlier)
        raise
    if earlier is None or payload is not None:
        marker.unlink(missing_ok=True)


def write_archive_pending(marker: Path, write) -> None:
    """Führt das atomare Schreiben der Archivdatei aus. Wirft es, bleibt die Datei, wie sie war
    (write_file_atomically); der Marker wird dann entfernt, weil das Rollup noch zu ihr passt."""
    try:
        write()
    except BaseException:
        marker.unlink(missing_ok=True)
        raise


def mark_rebuild_pending(data_dir: Path, entity_id: str) -> None:
    """Legt den Neuaufbau-Marker an, bevor ein Archiv der Entität verändert wird. rebuild_entity_rollups() entfernt
    ihn nach dem Umschalten; bricht der Vorgang vorher ab, baut repair_pending() beim Start neu auf."""
    folder = entity_dir(data_dir, "archive", entity_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / REBUILD_MARKER).touch()


def clear_rebuild_pending(data_dir: Path, entity_id: str) -> None:
    (entity_dir(data_dir, "archive", entity_id) / REBUILD_MARKER).unlink(missing_ok=True)


def repair_pending(data_dir: Path, index, tz: ZoneInfo) -> int:
    """Rechnet die Rollup-Zeilen jedes Monats neu, dessen Marker noch liegt (Absturz oder Fehler zwischen
    Archiv und Rollup, siehe pending), aus der Archivdatei, wie sie jetzt ist; fehlt die Datei (der Monat wurde
    ganz entfernt, oder die Rotation brach vor dem Schreiben ab), werden seine Rollup-Zeilen entfernt. Bricht die
    Rotation vor dem Löschen der Hot-Datei ab, rotiert die nächste Rotation den Monat ganz normal weiter.
    Idempotent. Gibt die Zahl der Monate zurück."""
    repaired = 0
    for marker in sorted((data_dir / "archive").glob(f"*/*{PENDING_SUFFIX}")):
        # Ein Fehler bei einer Entität darf die übrigen nicht blockieren; der Marker bleibt stehen,
        # der nächste Start versucht es erneut.
        try:
            entity = index.get_entity(marker.parent.name)
            try:
                year, month = int(marker.stem[:4]), int(marker.stem[5:7])
            except ValueError:
                marker.unlink(missing_ok=True)
                continue
            if entity is not None:
                archive_path = marker.with_suffix(".parquet")
                hourly = bool(entity["hourly_rollup"])
                if archive_path.exists():
                    replace_month(
                        data_dir, entity["entity_id"], entity["aggregation_type"], pq.read_table(archive_path),
                        year, month, tz, hourly_rollup=hourly, index=index,
                    )
                else:
                    remove_month(
                        data_dir, entity["entity_id"], entity["aggregation_type"], year, month, tz,
                        hourly_rollup=hourly,
                    )
                if entity["aggregation_type"] in _CARRIED_TYPES:
                    # Der Abbruch kann vor dem Nachziehen des Folgemonats passiert sein (following_month_current).
                    _replace_following_month(data_dir, entity["entity_id"], entity["aggregation_type"], year, month, tz, index)
            marker.unlink(missing_ok=True)
            repaired += 1
        except Exception:
            logger.exception(
                "Rollup-Reparatur eines Monats fehlgeschlagen, Marker bleibt · "
                "event=pending_rollup_month_repair_failed entity_id=%s marker=%s",
                marker.parent.name, marker.name,
            )
    for marker in sorted((data_dir / "archive").glob(f"*/{REBUILD_MARKER}")):
        try:
            entity = index.get_entity(marker.parent.name)
            if entity is not None:
                rebuild_entity_rollups(
                    data_dir, entity["entity_id"], entity["aggregation_type"], tz,
                    hourly_rollup=bool(entity["hourly_rollup"]), index=index,
                )
            marker.unlink(missing_ok=True)
            repaired += 1
        except Exception:
            logger.exception(
                "Rollup-Neuaufbau fehlgeschlagen, Marker bleibt · "
                "event=pending_rollup_rebuild_failed entity_id=%s", marker.parent.name,
            )
    repaired += _rebuild_empty_rollup_files(data_dir, index, tz)
    # Reste abgebrochener Neuaufbauten (Staging-Ordner); beim Start läuft kein Neuaufbau.
    for leftover in data_dir.glob(".*-type-rebuild-*"):
        shutil.rmtree(leftover, ignore_errors=True)
    return repaired


def _rebuild_empty_rollup_files(data_dir: Path, index, tz: ZoneInfo) -> int:
    """Baut die Rollups von Entitäten neu auf, deren Rollup-Segment eine leere Datei (0 Bytes) ist.

    So eine Datei bleibt zurück, wenn ein früherer Stand das Segment ohne fsync umbenannt hat und der Rechner
    danach hart beendet wurde; jeder lesende Wartungsschritt scheitert sonst dauerhaft daran. Das Archiv ist
    unverändert, also reicht ein Neuaufbau daraus. Gibt die Zahl der neu aufgebauten Entitäten zurück."""
    rollup_root = data_dir / "rollup"
    if not rollup_root.is_dir():
        return 0
    rebuilt = 0
    for entity_folder in sorted(p for p in rollup_root.iterdir() if p.is_dir()):
        empty = [
            segment
            for segment in entity_folder.glob("*.parquet/[!.]*.parquet")
            if segment.is_file() and segment.stat().st_size == 0
        ]
        if not empty:
            continue
        entity = index.get_entity(entity_folder.name)
        if entity is None:
            continue
        logger.warning(
            "Leere Rollup-Datei gefunden, Rollups werden aus dem Archiv neu berechnet · "
            "event=empty_rollup_rebuilt entity_id=%s files=%d",
            entity["entity_id"], len(empty),
        )
        try:
            rebuild_entity_rollups(
                data_dir, entity["entity_id"], entity["aggregation_type"], tz,
                hourly_rollup=bool(entity["hourly_rollup"]), index=index,
            )
        except Exception:
            logger.exception(
                "Neuaufbau wegen leerer Rollup-Datei fehlgeschlagen · "
                "event=empty_rollup_rebuild_failed entity_id=%s", entity["entity_id"],
            )
            continue
        rebuilt += 1
    return rebuilt


def replace_month(
    data_dir: Path, entity_id: str, aggregation_type: str, month_table: pa.Table, year: int, month: int, tz: ZoneInfo,
    hourly_rollup: bool = False, index: Index | None = None,
) -> None:
    """Ersetzt die Rollup-Zeilen eines bereits archivierten Monats durch frisch
    aus month_table berechnete — für den nachträglichen Archiv-Purge
    (cleanup.py), bei dem sich der Rohdaten-Bestand des Monats geändert hat
    (weich gelöschte Zeilen wurden tatsächlich entfernt). Entfernt zuerst die
    veralteten Zeilen (append_completed_month() hängt sonst nur an, statt zu
    ersetzen — siehe _append_table), berechnet danach exakt wie beim ersten
    Archivieren neu, inklusive eines bereits vorhandenen Jahres-Werts bei
    Zähler-Entitäten."""
    remove_month(data_dir, entity_id, aggregation_type, year, month, tz, hourly_rollup=hourly_rollup)
    append_completed_month(
        data_dir, entity_id, aggregation_type, month_table, year, month, tz, hourly_rollup=hourly_rollup, index=index
    )


def _following_archive_month(data_dir: Path, entity_id: str, year: int, month: int) -> Path | None:
    """Die nächste vorhandene Archivdatei nach diesem Monat; leere Monate dazwischen haben keine."""
    label = _month_str(year, month)
    later = [path for path in parquet_files(entity_dir(data_dir, "archive", entity_id), "????-??.parquet") if path.stem > label]
    return min(later, key=lambda path: path.stem, default=None)


#: Typen, bei denen der letzte Wert eines Monats in den nächsten hineinreicht: Ein Messwert, der Zustand eines Schalters und
#: ein Text-Zustand gelten weiter, ein Zähler ist der Bezug für den ersten Zuwachs.
_CARRIED_TYPES = ("standard", "counter", "switch", STATE_TYPE)


def _replace_following_month(
    data_dir: Path, entity_id: str, aggregation_type: str, year: int, month: int, tz: ZoneInfo, index: Index | None,
) -> None:
    following = _following_archive_month(data_dir, entity_id, year, month)
    if following is not None:
        entity = index.get_entity(entity_id) if index is not None else None
        replace_month(
            data_dir, entity_id, aggregation_type, pq.read_table(following),
            int(following.stem[:4]), int(following.stem[5:7]), tz,
            hourly_rollup=entity is not None and bool(entity["hourly_rollup"]), index=index,
        )


@contextmanager
def following_month_current(
    data_dir: Path, entity_id: str, aggregation_type: str, year: int, month: int, tz: ZoneInfo, index: Index | None,
):
    """Umschließt die Änderung eines Archivmonats und rechnet den nächsten Monat nach, wenn sich sein Anfangswert ändert.

    Für alle Typen in _CARRIED_TYPES: Ein Messwert gilt über den Monatswechsel weiter (compute_duration_rollup), ein
    Schalter bleibt an, ein Text-Zustand bestehen, bei einem Zähler zählt der erste Zuwachs seit diesem Wert. Innerhalb
    von pending() verwenden, dann holt repair_pending() beim Start auch den Folgemonat nach."""
    following = _following_archive_month(data_dir, entity_id, year, month) if aggregation_type in _CARRIED_TYPES else None
    if following is None:
        yield
        return
    target = int(following.stem[:4]), int(following.stem[5:7])
    before = last_point_before_month(data_dir, entity_id, *target)
    yield
    if last_point_before_month(data_dir, entity_id, *target) != before:
        _replace_following_month(data_dir, entity_id, aggregation_type, year, month, tz, index)


def replace_months_from(data_dir: Path, entity_id: str, start_ts: float, tz: ZoneInfo, index: Index) -> int:
    """Rechnet die archivierten Monate eines Messwerts ab dem Monat von ``start_ts`` neu und gibt ihre Zahl zurück.

    Für einen Ausfall, der erst gemeldet wird, wenn sein Beginn schon archiviert ist: Home Assistant war über den
    Monatswechsel aus. Der Aufrufer hält die Entitätssperre."""
    first = datetime.fromtimestamp(start_ts, tz).strftime("%Y-%m")
    paths = [path for path in parquet_files(entity_dir(data_dir, "archive", entity_id), "????-??.parquet") if path.stem >= first]
    for path in paths:
        with pending(path):
            replace_month(
                data_dir, entity_id, "standard", pq.read_table(path), int(path.stem[:4]), int(path.stem[5:7]), tz, index=index,
            )
    return len(paths)


def archived_months(data_dir: Path, entity_id: str, column: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Archivierte Monate einer Entität und davon die, deren Rollup die Spalte ``column`` noch nicht hat.

    Gemessen an der Monats-Stufe: Sie wird zuletzt geschrieben und bekommt für jeden archivierten Monat eine Zeile. Ein
    Rollup in der alten Ein-Datei-Form (ohne Segmente) kennt keine später eingeführte Spalte."""
    months: list[tuple[int, int]] = []
    for path in parquet_files(entity_dir(data_dir, "archive", entity_id), "????-??.parquet"):
        try:
            months.append((int(path.stem[:4]), int(path.stem[5:7])))
        except ValueError:
            continue
    known: set[tuple[int, int]] = set()
    level = rollup_path(data_dir, entity_id, "monat")
    if level.is_dir():
        for segment in parquet_files(level, "????-??.parquet"):
            if column in pq.read_schema(segment).names:
                known.add((int(segment.stem[:4]), int(segment.stem[5:7])))
    return months, [month for month in months if month not in known]


def switch_count_months(data_dir: Path, entity_id: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Archivierte Monate eines Schalters und davon die ohne Einschaltungs-Anzahl (ROADMAP 1.74)."""
    return archived_months(data_dir, entity_id, "on_count")


def backfill_switch_counts(data_dir: Path, entity_id: str, tz: ZoneInfo, on_month=None) -> int:
    """Rechnet die Einschaltungs-Anzahl für alle archivierten Monate nach, die sie noch nicht haben.

    Je Monat aus dem Archiv, wie beim Archivieren (replace_month); der Marker (pending) lässt einen Abbruch beim
    nächsten Start aus dem Archiv nachziehen. Andere Monate und die Rollups ohne Archiv bleiben unangetastet — ein
    Gesamtneuaufbau (rebuild_entity_rollups) würde Monate verlieren, deren Rohdaten es nicht mehr gibt.
    ``on_month(fertig, gesamt, jahr, monat)`` meldet den Fortschritt. Gibt die Zahl der nachgerechneten Monate zurück."""
    _, missing = switch_count_months(data_dir, entity_id)
    for done, (year, month) in enumerate(missing, start=1):
        archive_path = entity_dir(data_dir, "archive", entity_id) / f"{_month_str(year, month)}.parquet"
        table = pq.read_table(archive_path)
        with pending(archive_path):
            replace_month(data_dir, entity_id, "switch", table, year, month, tz)
        if on_month is not None:
            on_month(done, len(missing), year, month)
    return len(missing)


def rebuild_entity_rollups(
    data_dir: Path,
    entity_id: str,
    aggregation_type: str,
    tz: ZoneInfo,
    hourly_rollup: bool = False,
    index: Index | None = None,
) -> None:
    """Baut alle abgeschlossenen Rollups aus unveränderten Roharchiven neu.

    Der vollständige Ersatz wird außerhalb des aktiven Rollup-Verzeichnisses
    erzeugt. Erst nach erfolgreicher Berechnung wird auf demselben Dateisystem
    per Rename umgeschaltet; Fehler lassen den bisherigen Stand unangetastet.
    Der Aufrufer hält dabei die Entitätssperre.

    hourly_rollup=True baut zusätzlich die feinere Stunden-Rollup-Stufe für
    Zähler-Entitäten auf — derselbe Mechanismus dient auch als rückwirkender
    Backfill, wenn eine Entität nachträglich einer Energiedashboard-Rolle
    zugeordnet wird (siehe energiedashboard_routes.py).

    Zähler werden nach der Regel der Entität aus ``index`` gebaut (ohne index ``max(0, Δ)``); der neue Ordner hält
    sie fest (counter_rule.RULE_MARKER) und wird mit ihr zusammen umgeschaltet.
    """
    counter_rule = counter_rule_mod.rule_for_entity(index.get_entity(entity_id) if index is not None else None)
    archive_dir = entity_dir(data_dir, "archive", entity_id)
    (data_dir / "rollup").mkdir(parents=True, exist_ok=True)
    mark_rebuild_pending(data_dir, entity_id)
    staging_root = Path(
        tempfile.mkdtemp(prefix=f".{entity_id}-type-rebuild-", dir=data_dir)
    )
    target_dir = entity_dir(data_dir, "rollup", entity_id)
    previous_dir = staging_root / "previous-rollup"
    replacement_dir = entity_dir(staging_root, "rollup", entity_id)
    switched = False
    try:
        staged_archive_parent = staging_root / "archive"
        staged_archive_parent.mkdir(parents=True, exist_ok=True)
        if archive_dir.exists():
            staged_archive_dir = staged_archive_parent / entity_id
            staged_archive_dir.mkdir(parents=True, exist_ok=True)
            for source in parquet_files(archive_dir):
                target = staged_archive_dir / source.name
                try:
                    os.link(source, target)
                except OSError:
                    shutil.copy2(source, target)

        archive_files = parquet_files(archive_dir)
        for archive_path in archive_files:
            try:
                year, month = (int(part) for part in archive_path.stem.split("-"))
            except ValueError:
                continue
            table = pq.read_table(archive_path)
            append_completed_month(
                staging_root,
                entity_id,
                aggregation_type,
                table,
                year,
                month,
                tz,
                hourly_rollup=hourly_rollup,
                index=index,
                counter_rule=counter_rule,
            )

        replacement_dir.mkdir(parents=True, exist_ok=True)
        if aggregation_type == "counter":
            counter_rule_mod.write_rule(replacement_dir, counter_rule)
        if target_dir.exists():
            target_dir.replace(previous_dir)
        try:
            replacement_dir.replace(target_dir)
            switched = True
            clear_rebuild_pending(data_dir, entity_id)
        except Exception:
            if previous_dir.exists() and not target_dir.exists():
                previous_dir.replace(target_dir)
            raise
    finally:
        # Nach erfolgreichem Umschalten enthält staging_root nur noch den alten
        # Rollup-Stand. Bei einem Fehler wurde dieser oben zurückgeschaltet.
        if switched or not previous_dir.exists():
            shutil.rmtree(staging_root, ignore_errors=True)


#: Entitäten, deren Neuaufbau nach der Zählerregel in diesem Prozess gescheitert ist: kein Takt versucht sie endlos
#: erneut; nach einem Neustart wieder.
_counter_rule_failed: set[str] = set()


def rebuild_next_stale_counter_rule(data_dir: Path, index: Index, tz: ZoneInfo, entity_lock) -> str | None:
    """Baut die Rollups EINES Zählers neu, dessen Rollups nach einer anderen Regel gebaut sind als seiner heutigen
    (counter_rule.rollup_is_current): nach dem Update alle Zähler mit ``total_increasing``, später einer, dessen
    ``state_class`` sich geändert hat. Je Wartungstakt einer, wie beim Stunden-Rollup; bis dahin liest
    ``energy_series`` für ihn die Rohwerte. ``entity_lock(entity_id)`` ist die Entitätssperre des Koordinators.
    Gibt die neu aufgebaute Entität zurück, sonst None."""
    for entity in index.list_entities(type_filter="counter"):
        entity_id = entity["entity_id"]
        if entity_id in _counter_rule_failed or counter_rule_mod.rollup_is_current(data_dir, entity):
            continue
        with entity_lock(entity_id):
            current = index.get_entity(entity_id)
            if current is None or counter_rule_mod.rollup_is_current(data_dir, current):
                return None
            try:
                rebuild_entity_rollups(
                    data_dir, entity_id, current["aggregation_type"], tz,
                    hourly_rollup=bool(current["hourly_rollup"]), index=index,
                )
            except Exception:
                _counter_rule_failed.add(entity_id)
                logger.exception(
                    "Neuaufbau nach der Zählerregel fehlgeschlagen · event=counter_rule_rebuild_failed entity_id=%s",
                    entity_id,
                )
                return None
        logger.info(
            "Rollups nach der Zählerregel neu aufgebaut · event=counter_rule_rebuilt entity_id=%s rule=%s",
            entity_id, counter_rule_mod.rule_for_entity(current),
        )
        return entity_id
    return None
