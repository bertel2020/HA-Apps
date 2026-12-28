"""Energie einzelner Zähler je Abschnitt (Stunde, Tag, Monat, Jahr) für ``GET /api/energy``.

Gerechnet wird EINMAL der Zuwachs je Grundraster-Zeitschlitz (UTC-Stunde, bei Zeitzonen mit Viertel- oder
Halbstunden-Versatz eine UTC-Viertelstunde, siehe ``slot_for``); Tag, Monat und Jahr sind Summen dieser Schlitze in
der angefragten Zone. Dadurch gilt immer Summe der Stunden = Tag = Monat = Jahr, auch an Tagen mit 23 oder 25
Stunden.

Quelle je App-Monat (Monate der Archivdateien, Zeitzone der App):

* Stunden-Rollup (``stunde.parquet``), wenn das Raster eine Stunde ist, der Monat abgeschlossen und rotiert ist,
  keine Werte als gelöscht markiert sind und die Stufe Zeilen für ihn hat. Die Stufe gibt es nur für Rollen des
  Energiedashboards (``entities.hourly_rollup``); alles andere geht den Rohdatenweg.
* Sonst die Rohwerte, vollständig (nie über ``max_rows`` gekappt) und monatsweise. Ein Archivmonat ohne gelöschte
  Werte wird mit pyarrow.compute gerechnet, der laufende Monat, eine nicht rotierte Hot-Datei und Monate mit
  gelöschten Werten gehen über ``cleanup.iter_raw_rows``.

Die Zähler-Deltaregel ist dieselbe Funktion wie im Rollup (``counter_rule.counter_deltas``), der erste Wert eines
Fensters zählt gegen den letzten Wert davor. ``total_increasing`` rechnet wie Home Assistant: unter 90 % des vorigen
Werts ein Rücksetzer (der neue Wert zählt ab 0), ein kleinerer Rückgang zählt negativ, Stunden können also negativ
sein. Andere Zähler (``total``) bleiben bei ``max(0, Δ)``. Ein Stunden-Rollup, das nach einer anderen Regel gebaut ist
als der heutigen der Entität (``counter_rule.rollup_is_current``, etwa vor dem Neuaufbau nach dem Update), wird nicht
gelesen; dann gelten die Rohwerte. Ausgeglichene Sprünge (``Index.counter_offsets``) sind auf beiden Wegen abgezogen.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .energy_units import ENERGY_UNITS, energy_unit_scale
from .i18n import tr
from .storage import cleanup, counter_rule
from .storage import query as query_mod
from .storage.hotbuffer import hot_path
from .storage.index import (
    MIN_RECEIVE_GAP_SECONDS,
    RECEIVE_GAPS_MAX_AGE_DAYS,
    Index,
    entity_last_seen,
)
from .storage.paths import entity_dir

RESOLUTIONS = ("hour", "day", "month", "year")

#: Entitäten je Anfrage.
MAX_ENTITIES = 16
#: Abschnitte je Anfrage (ein Jahr in Stunden passt nicht, ein Monat für viele Entitäten schon).
MAX_BUCKETS = 9000
#: Abschnitte mal Entitäten: hält Antwortgröße und Rechenzeit klein (zwölf Zähler × 31 Tage × 24 Stunden passen).
MAX_CELLS = 20000

#: Ohne empfangenen Wert seit so vielen Tagen gilt ein Zähler als beendet (getauscht, entfernt): Abschnitte nach seinem
#: letzten Wert sind dann null statt 0. Dieselbe Schwelle wie die schwerste Stufe der Meldung „Inaktive Entitäten“
#: (notices.INACTIVE_ENTITY_ERROR_DAYS). Kürzer ginge nicht: Home Assistant meldet einen unveränderten Zähler nicht, eine
#: Wallbox ohne Ladung bleibt also tagelang still und hat trotzdem 0 kWh verbraucht. Als „historisch“ markiert gilt sofort.
ENDED_AFTER_DAYS = 7

#: Nachkommastellen der Werte (1 mWh): fein genug, dass gerundete Stunden in Summe den gerundeten Tag ergeben.
DIGITS = 6

_FIRST_YEAR, _LAST_YEAR = 1970, 2200
_EPOCH_MAX = int(datetime(_LAST_YEAR + 1, 1, 1, tzinfo=timezone.utc).timestamp())
_EPOCH_RE = re.compile(r"[0-9]{1,12}")
_DAY_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_MONTH_RE = re.compile(r"([0-9]{4})-([0-9]{2})")
_YEAR_RE = re.compile(r"[0-9]{4}")
_TZ_RE = re.compile(r"[A-Za-z0-9_+\-/]{1,64}")


class RequestError(ValueError):
    """Ungültige Anfrage (400)."""


@dataclass(frozen=True)
class Window:
    resolution: str
    tz: ZoneInfo
    #: n + 1 Grenzen in UTC-Sekunden, aufsteigend; Abschnitt i ist [bounds[i], bounds[i + 1]).
    bounds: list[int]
    #: Beginn je Abschnitt: UTC-Sekunden bei hour, sonst lokales Datum, Monat oder Jahr als Text.
    labels: list[Any]
    #: Grundraster in Sekunden (3600 oder 900), auf dem alle Grenzen liegen.
    slot: int
    from_value: Any
    to_value: Any


def parse_tz(name: str | None, default: ZoneInfo) -> ZoneInfo:
    if name is None or name == "":
        return default
    if not _TZ_RE.fullmatch(name) or ".." in name:
        raise RequestError(f"{tr('Ungültige Eingabe')}: tz")
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        raise RequestError(f"{tr('Ungültige Eingabe')}: tz") from None


def _check_year(year: int) -> None:
    if not _FIRST_YEAR <= year <= _LAST_YEAR:
        raise RequestError(tr("Ungültiger Monat oder ungültiges Jahr"))


def _local_ts(day: date, tz: ZoneInfo) -> int:
    """Beginn eines lokalen Tages in UTC-Sekunden. Fällt Mitternacht in eine Sommerzeit-Lücke, beginnt der Tag mit
    der ersten gültigen Uhrzeit danach (fold=0 rechnet mit dem Versatz davor)."""
    return int(datetime(day.year, day.month, day.day, tzinfo=tz).timestamp())


def _parse_point(text: str | None, resolution: str, tz: ZoneInfo) -> Any:
    """Grenze aus ``from``/``to``: int (UTC-Sekunden, nur hour) oder date (lokaler Beginn eines Tages, Monats, Jahres)."""
    if text is None or text == "":
        raise RequestError(tr("Ungültiger Zeitraum"))
    try:
        if resolution == "hour" and _EPOCH_RE.fullmatch(text):
            value = int(text)
            if value >= _EPOCH_MAX:
                raise RequestError(tr("Ungültiger Monat oder ungültiges Jahr"))
            return value
        if resolution in ("hour", "day") and (match := _DAY_RE.fullmatch(text)):
            _check_year(int(match.group(1)))
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if resolution == "month" and (match := _MONTH_RE.fullmatch(text)):
            _check_year(int(match.group(1)))
            return date(int(match.group(1)), int(match.group(2)), 1)
        if resolution == "year" and _YEAR_RE.fullmatch(text):
            _check_year(int(text))
            return date(int(text), 1, 1)
    except ValueError as err:  # date(2026, 2, 30), Monat 13
        if isinstance(err, RequestError):
            raise
        raise RequestError(tr("Ungültiges Datum: {value}", value=text)) from None
    raise RequestError(tr("Ungültiges Datum: {value}", value=text))


def _next_month(day: date) -> date:
    return date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)


def slot_for(bounds: list[int]) -> int:
    """Grundraster: die UTC-Stunde, wenn alle Grenzen darauf liegen, sonst die Viertelstunde (Zonen mit +5:30, +5:45,
    +9:30, Lord Howe mit halber Stunde Sommerzeit). Andere Versätze gab es seit 1970 praktisch nicht mehr."""
    if all(bound % 3600 == 0 for bound in bounds):
        return 3600
    if all(bound % 900 == 0 for bound in bounds):
        return 900
    raise RequestError(f"{tr('Ungültige Eingabe')}: tz")


def parse_window(resolution: str | None, from_text: str | None, to_text: str | None, tz: ZoneInfo) -> Window:
    """Abschnitte aus Auflösung und halboffenem Intervall [from, to).

    hour: UTC-Sekunden auf voller Stunde oder ein lokales Datum (Tagesbeginn in ``tz``, muss auf einer vollen
    UTC-Stunde liegen); die Abschnitte sind UTC-Stunden. day: ``YYYY-MM-DD``, month: ``YYYY-MM``, year: ``YYYY``,
    jeweils lokal in ``tz``."""
    if resolution not in RESOLUTIONS:
        raise RequestError(tr("Ungültige Auflösung"))
    start, stop = _parse_point(from_text, resolution, tz), _parse_point(to_text, resolution, tz)
    if resolution == "hour":
        first = start if isinstance(start, int) else _local_ts(start, tz)
        last = stop if isinstance(stop, int) else _local_ts(stop, tz)
        if first % 3600 or last % 3600:
            raise RequestError(tr("Ungültiger Zeitraum"))
        if first >= last:
            raise RequestError(tr("Ungültiger Zeitraum"))
        if (last - first) // 3600 > MAX_BUCKETS:
            raise RequestError(f"{tr('Ungültiger Zeitraum')} (> {MAX_BUCKETS})")
        bounds = list(range(first, last + 1, 3600))
        return Window(
            resolution, tz, bounds, bounds[:-1], 3600,
            start if isinstance(start, int) else start.isoformat(), stop if isinstance(stop, int) else stop.isoformat(),
        )
    if start >= stop:
        raise RequestError(tr("Ungültiger Zeitraum"))
    if resolution == "day":
        count = (stop - start).days
        step, label = (lambda day: day + timedelta(days=1)), (lambda day: day.isoformat())
    elif resolution == "month":
        count = (stop.year - start.year) * 12 + stop.month - start.month
        step, label = _next_month, (lambda day: f"{day.year:04d}-{day.month:02d}")
    else:
        count = stop.year - start.year
        step, label = (lambda day: date(day.year + 1, 1, 1)), (lambda day: f"{day.year:04d}")
    if count > MAX_BUCKETS:
        raise RequestError(f"{tr('Ungültiger Zeitraum')} (> {MAX_BUCKETS})")
    days, day = [], start
    for _ in range(count + 1):
        days.append(day)
        day = step(day)
    bounds = [_local_ts(day, tz) for day in days]
    return Window(resolution, tz, bounds, [label(day) for day in days[:-1]], slot_for(bounds), label(start), label(stop))


# --- Zuwachs je Zeitschlitz ---------------------------------------------------------------------------------------


def _app_months(lo: float, hi: float, tz: ZoneInfo) -> list[tuple[int, int, float, float]]:
    """App-Monate (Archivdateien) zwischen lo und hi als (Jahr, Monat, Beginn, Ende), auf [lo, hi) zugeschnitten."""
    local = datetime.fromtimestamp(lo, tz)
    year, month = local.year, local.month
    months = []
    while True:
        start = datetime(year, month, 1, tzinfo=tz).timestamp()
        following = (year + 1, 1) if month == 12 else (year, month + 1)
        end = datetime(*following, 1, tzinfo=tz).timestamp()
        if start >= hi:
            return months
        months.append((year, month, max(start, lo), min(end, hi)))
        year, month = following


def _raw_month(
    data_dir: Path, index: Index, entity_id: str, tz: ZoneInfo, year: int, month: int, lo: float, hi: float,
    now_local: datetime, read_cache: query_mod.QueryReadCache,
) -> tuple[pa.Array, pa.Array]:
    """Alle Rohwerte eines App-Monats in [lo, hi) nach (ts, Wert) sortiert, ohne als gelöscht markierte."""
    archive = entity_dir(data_dir, "archive", entity_id) / f"{year:04d}-{month:02d}.parquet"
    current = (year, month) == (now_local.year, now_local.month)
    if not current and archive.exists() and not index.get_deleted_counts(entity_id, lo, hi):
        table = pq.read_table(archive, columns=["ts", "value"])
        ts = table.column("ts")
        table = table.filter(pc.and_(pc.greater_equal(ts, lo), pc.less(ts, hi)))
        table = table.filter(pc.is_valid(table.column("value")))
        # Wie iter_raw_rows: innerhalb eines Zeitstempels nach Wert, sonst hinge die Deltasumme von der Dateireihenfolge ab.
        table = table.sort_by([("ts", "ascending"), ("value", "ascending")])
        return table.column("ts").combine_chunks(), table.column("value").combine_chunks()
    rows = [
        row for row in cleanup.iter_raw_rows(
            data_dir, index, entity_id, lo, hi, tz, now=now_local, hot_rows_loader=read_cache.read_hot_rows,
        )
        if row[1] is not None
    ]
    return pa.array([row[0] for row in rows], pa.float64()), pa.array([row[1] for row in rows], pa.float64())


def _add_deltas(
    ts: pa.Array, values: pa.Array, previous: tuple[float, float] | None, slot: int, into: dict[int, float], rule: str,
    offsets: Sequence[tuple[float, float]] = (),
) -> tuple[float, float] | None:
    """Zählerzuwachs nach ``rule`` je Zeitschlitz, abzüglich ausgeglichener Sprünge; gibt den letzten Wert als
    (Zeitpunkt, Wert) zurück (Bezug für den nächsten Monat)."""
    count = len(values)
    if count == 0:
        return previous
    previous_ts, previous_value = previous or (None, None)
    delta = counter_rule.counter_deltas(values, previous_value, rule, ts=ts, previous_ts=previous_ts, offsets=offsets)
    slots = pc.multiply(pc.floor(pc.divide(ts, float(slot))), float(slot))
    grouped = pa.table({"slot": slots, "delta": delta}).group_by("slot").aggregate([("delta", "sum")])
    for start, total in zip(grouped.column("slot").to_pylist(), grouped.column("delta_sum").to_pylist()):
        key = int(start)
        into[key] = into.get(key, 0.0) + total
    return ts[count - 1].as_py(), values[count - 1].as_py()


def _hourly_rollup_month(
    data_dir: Path, index: Index, entity_id: str, tz: ZoneInfo, year: int, month: int, lo: float, hi: float,
) -> list | None:
    """Zeilen der Stunden-Stufe für einen abgeschlossenen, rotierten Monat; None, wenn sie dafür nicht taugt."""
    if not (entity_dir(data_dir, "archive", entity_id) / f"{year:04d}-{month:02d}.parquet").exists():
        return None
    # Eine liegen gebliebene Hot-Datei (verspätete Werte) steht noch nicht im Rollup.
    if hot_path(data_dir, entity_id, datetime(year, month, 15, tzinfo=tz).timestamp(), tz).exists():
        return None
    # Der Rollup kennt keine Löschmarkierungen; die Rohwerte lassen sie weg.
    if index.get_deleted_counts(entity_id, lo, hi):
        return None
    rows = query_mod._read_rollup_rows(data_dir, entity_id, "stunde", lo, hi)  # noqa: SLF001
    # Leer: keine Stufe für diesen Monat (keine Rolle, Nachberechnung offen) – die Rohwerte entscheiden.
    if not rows or any(row.bucket_start % 3600 for row in rows):
        return None
    return rows


def slot_increments(
    data_dir: Path, index: Index, entity_id: str, app_tz: ZoneInfo, lo: float, hi: float, slot: int,
    now: datetime, read_cache: query_mod.QueryReadCache,
) -> tuple[dict[int, float], bool]:
    """Zuwachs (in der Einheit der Quelle) je Zeitschlitz in [lo, hi); Schlitze ohne Zuwachs fehlen. Dazu, ob
    mindestens ein Monat aus dem Stunden-Rollup (nach der heutigen Regel) gelesen wurde."""
    now_local = now.astimezone(app_tz)
    current_month = (now_local.year, now_local.month)
    result: dict[int, float] = {}
    from_rollup = False
    previous: tuple[float, float] | None = None
    known = False  # ist ``previous`` der letzte Wert vor dem nächsten Rohdatenmonat?
    entity = index.get_entity(entity_id)
    rule = counter_rule.rule_for_entity(entity)
    offsets = index.counter_offsets(entity_id)
    # Ein Rollup nach einer anderen Regel (vor dem Neuaufbau im Wartungstakt) ergäbe andere Stunden als die Rohwerte.
    rollup_usable = entity is not None and counter_rule.rollup_is_current(data_dir, entity)
    for year, month, start, end in _app_months(lo, hi, app_tz):
        if slot == 3600 and rollup_usable and (year, month) < current_month:
            rows = _hourly_rollup_month(data_dir, index, entity_id, app_tz, year, month, start, end)
            if rows is not None:
                for row in rows:
                    key = int(row.bucket_start)
                    result[key] = result.get(key, 0.0) + (row.value or 0.0)
                known, from_rollup = False, True
                continue
        if not known:
            previous = query_mod._boundary_point(data_dir, entity_id, start, app_tz, read_cache, index=index)  # noqa: SLF001
            known = True
        ts, values = _raw_month(data_dir, index, entity_id, app_tz, year, month, start, end, now_local, read_cache)
        previous = _add_deltas(ts, values, previous, slot, result, rule, offsets)
    return result, from_rollup


# --- Antwort je Entität -------------------------------------------------------------------------------------------


def entity_end(entity: Any, now: datetime) -> float | None:
    """Zeitpunkt des letzten Werts, wenn der Zähler nichts mehr liefert (historisch oder seit ENDED_AFTER_DAYS still);
    sonst None, dann reichen die Abschnitte bis jetzt."""
    if not entity["last_ts"]:
        return None
    seen = entity_last_seen(entity) or entity["last_ts"]
    if entity["historic"] or now.timestamp() - seen > ENDED_AFTER_DAYS * 86400:
        return float(entity["last_ts"])
    return None


def known_gaps(index: Index, entity: Any, lo: float, hi: float, now: datetime) -> tuple[list[list[float]], float | None]:
    """Empfangspausen der Entität, die [lo, hi) berühren, und seit wann sie festgehalten werden.

    Als Lücke gilt, was die Lücken-Erkennung der Entität so nennt: eine Pause zwischen zwei EMPFANGENEN Werten, die
    länger ist als ihre Lücken-Schwelle (mindestens fünf Minuten, kürzere werden nicht festgehalten). Steht die
    Schwelle auf „Aus“ oder gibt es noch keine Aufzeichnung, ist nichts bekannt: ([], None). Ältere Pausen als
    RECEIVE_GAPS_MAX_AGE_DAYS räumt die App weg; ab dann gelten sie als bekannt."""
    threshold, since = entity["gap_threshold"], entity["receive_gaps_since"]
    if threshold in (None, "off") or since is None:
        return [], None
    try:
        minutes = max(float(threshold), MIN_RECEIVE_GAP_SECONDS / 60)
    except (TypeError, ValueError):
        return [], None
    known_since = max(float(since), now.timestamp() - RECEIVE_GAPS_MAX_AGE_DAYS * 86400)
    gaps = [
        [start, end]
        for start, end in index.list_receive_gaps(entity["entity_id"], from_ts=lo, min_seconds=minutes * 60)
        if start < hi
    ]
    return sorted(gaps), known_since


class _GapCover:
    """Für eine Zeit t: das größte Ende aller Lücken, die vor t beginnen (Lücken nach Beginn sortiert)."""

    def __init__(self, gaps: list[list[float]]) -> None:
        self.starts = [gap[0] for gap in gaps]
        self.max_end: list[float] = []
        best = float("-inf")
        for _start, end in gaps:
            best = max(best, end)
            self.max_end.append(best)

    def reach(self, moment: float) -> float:
        position = bisect.bisect_left(self.starts, moment)
        return self.max_end[position - 1] if position else float("-inf")


def _empty(status: str, source_unit: str | None, *, gaps: bool = True) -> dict:
    answer = {
        "status": status, "source_unit": source_unit, "aggregation": None, "rule": None, "rollup_current": False,
        "first_ts": None, "last_ts": None, "ended": False, "values": [], "complete": [], "covered_from": None,
        "complete_until": None, "gaps_known_since": None,
    }
    if gaps:
        answer["gaps"] = []
    return answer


def entity_answer(
    data_dir: Path, index: Index, app_tz: ZoneInfo, window: Window, entity_id: str, now: datetime,
    read_cache: query_mod.QueryReadCache, *, include_gaps: bool = True,
) -> dict:
    """Werte einer Entität je Abschnitt, oder ohne Werte mit dem Grund in ``status``.

    ``rule`` ist die Zählerregel der Entität (``counter_rule.RULE_HA`` oder ``RULE_CLIP``), ``rollup_current`` sagt,
    ob mindestens ein Monat aus dem Stunden-Rollup nach dieser Regel kam (False: alles aus den Rohwerten). Ohne
    ``include_gaps`` fehlt das Feld ``gaps``; Werte, ``complete`` und ``gaps_known_since`` rechnen trotzdem mit den
    Lücken."""
    entity = index.get_entity(entity_id)
    if entity is None or not entity["first_ts"]:
        # Unbekannt oder nie ein Wert: 200 statt 404, die Gegenseite liest 404 als fehlende Route.
        return _empty("unknown", (entity["unit"] or None) if entity is not None else None, gaps=include_gaps)
    source_unit = entity["unit"] or None
    # Messwerte, Zustände und Schalter haben keinen Zählerzuwachs: nie abfragen.
    if entity["aggregation_type"] != "counter":
        return _empty("not_energy_counter", source_unit, gaps=include_gaps)
    if source_unit not in ENERGY_UNITS:
        return _empty("unit", source_unit, gaps=include_gaps)

    bounds, now_ts = window.bounds, now.timestamp()
    first, last_ts = float(entity["first_ts"]), float(entity["last_ts"] or entity["first_ts"])
    end = entity_end(entity, now)
    last = end if end is not None else now_ts
    complete_until = min(entity_last_seen(entity) or last_ts, now_ts)

    # Auf das Raster gerundet: die Stunden-Stufe kennt nur ganze Stunden, der Schlitz mit dem ersten Wert gehört dazu.
    slot = window.slot
    lo = max(bounds[0], first // slot * slot)
    hi = min(bounds[-1], (last_ts // slot + 1) * slot)
    slots, from_rollup = (
        slot_increments(data_dir, index, entity_id, app_tz, lo, hi, slot, now, read_cache) if lo < hi else ({}, False)
    )
    scale = energy_unit_scale(source_unit)
    sums = [0.0] * (len(bounds) - 1)
    for start, value in slots.items():
        position = bisect.bisect_right(bounds, start) - 1
        if 0 <= position < len(sums):
            sums[position] += value
    gaps, gaps_known_since = known_gaps(index, entity, bounds[0], bounds[-1], now)
    cover = _GapCover(gaps)

    values: list[float | None] = []
    complete: list[bool] = []
    for position, total in enumerate(sums):
        start, stop = bounds[position], bounds[position + 1]
        # null: vor dem ersten Wert, nach dem letzten Wert eines beendeten Zählers, in der Zukunft, ganz in einer Lücke.
        # Dazwischen heißt ein Abschnitt ohne Zuwachs 0.
        has_data = stop > first and start <= last and cover.reach(start) < stop
        values.append(round(total * scale, DIGITS) + 0.0 if has_data else None)
        # Vollständig: ganz im bekannten Bereich, und keine Lücke über eine seiner Grenzen. Eine Lücke ganz innerhalb
        # des Abschnitts ändert seine Summe nicht (der Zuwachs landet beim Wert, der sie beendet, also im Abschnitt).
        complete.append(
            has_data and start >= first and stop <= complete_until
            and cover.reach(start) < start and cover.reach(stop) < stop
        )
    answer = {
        "status": "ok", "source_unit": source_unit, "aggregation": "sum", "rule": counter_rule.rule_for_entity(entity),
        "rollup_current": from_rollup, "first_ts": first, "last_ts": last_ts, "ended": end is not None,
        "values": values, "complete": complete, "covered_from": first, "complete_until": complete_until,
        "gaps_known_since": gaps_known_since,
    }
    if include_gaps:
        answer["gaps"] = gaps
    return answer
