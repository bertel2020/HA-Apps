"""Zählersprung nach oben ausgleichen (ROADMAP 1.107).

Meldet ein Zähler von einem Wert zum nächsten viel mehr, als verbraucht wurde (getauschtes Gerät, zurückgesetzte und neu
gesetzte Zählung), hält ein Eintrag in ``counter_jumps`` den Versatz fest: Sprung minus echter Verbrauch in dieser Zeit.
Kein Rohwert ändert sich, der Zuwachs wird an einer einzigen Stelle gekürzt (``counter_rule.counter_deltas``).
Rückgängig löscht den Eintrag.

Liegt der Sprung in einem archivierten Monat, wird nur dieser Monat im Rollup neu gerechnet, unter demselben Marker wie jede
andere Änderung am Archiv (``rollup.pending``): Nach einem Abbruch holt der nächste Start ihn nach. Im laufenden Monat
genügt der Eintrag, er wird bei jeder Abfrage live gerechnet.

``ts`` des Eintrags ist der erste Wert nach dem Sprung. Sind zwischen dem Wert und seinem Vorgänger Werte zum Löschen
markiert, zählen sie im Rollup bis zur endgültigen Bereinigung noch mit; dann ist es der Wert mit dem größten Anstieg
dazwischen. Der Abzug trifft so in beiden Fällen den richtigen Schritt (erster Wert ab ``ts``, Vorgänger davor).

Balance und Undo unter der Sperre der Entität aufrufen. Fehler kommen als ``JumpError`` mit einem Code, die Texte dazu
gehören in die Oberfläche."""

from __future__ import annotations

import json
import math
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow.compute as pc
import pyarrow.parquet as pq

from . import cleanup, counter_rule, query, rollup
from .hotbuffer import hot_path, read_rows
from .index import Index
from .paths import entity_dir, parquet_files

#: Ein Zeitstempel aus der Oberfläche darf so weit vom gespeicherten abweichen (gerundet auf Millisekunden).
TS_TOLERANCE = 0.0005

ERROR_CODES = (
    "not_a_counter", "not_found", "no_previous", "not_risen", "already_balanced", "invalid_consumption", "changed",
)


class JumpError(ValueError):
    """``code`` ist einer aus ERROR_CODES."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _close(first: float, second: float) -> bool:
    return math.isclose(first, second, rel_tol=1e-9, abs_tol=1e-6)


def _physical_rows(data_dir: Path, entity_id: str, start: float, end: float, tz: ZoneInfo) -> list[tuple[float, float]]:
    """Alle Zeilen in [start, end] samt der zum Löschen markierten, wie der Rollup sie sieht."""
    rows: list[tuple[float, float]] = []
    for year, month in cleanup._months_between(start, end + 1, tz):
        archive = entity_dir(data_dir, "archive", entity_id) / f"{year:04d}-{month:02d}.parquet"
        if archive.exists():
            table = pq.read_table(archive, columns=["ts", "value"])
            stamps = table.column("ts")
            table = table.filter(pc.and_(pc.greater_equal(stamps, start), pc.less_equal(stamps, end)))
            rows += zip(table.column("ts").to_pylist(), table.column("value").to_pylist())
        hot = hot_path(data_dir, entity_id, datetime(year, month, 15, tzinfo=tz).timestamp(), tz)
        if hot.exists():
            rows += [(ts, value) for ts, value in read_rows(hot) if start <= ts <= end]
    return sorted(row for row in rows if row[1] is not None)


def _archive_from(data_dir: Path, entity_id: str, ts: float, tz: ZoneInfo) -> Path | None:
    """Archivmonat, dessen Rollup den Abzug trägt: der mit dem ersten Wert ab ``ts``. Meist der Monat von ``ts``, nach dem
    Entfernen des Werts kann es ein späterer sein."""
    label = datetime.fromtimestamp(ts, tz).strftime("%Y-%m")
    folder = entity_dir(data_dir, "archive", entity_id)
    for path in sorted(parquet_files(folder, "????-??.parquet"), key=lambda path: path.stem) if folder.exists() else ():
        if path.stem < label:
            continue
        latest = pc.max(pq.read_table(path, columns=["ts"]).column("ts")).as_py()
        if latest is not None and latest >= ts:
            return path
    return None


def _step(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, start: float, end: float, now: datetime,
) -> tuple[tuple[float, float], tuple[float, float] | None] | None:
    """Der erste Wert in [start, end) und sein Vorgänger, ohne markierte Werte. Bei mehreren Zeilen zum selben Zeitpunkt
    der größte Wert: Der ganze Anstieg gehört zu diesem Zeitpunkt."""
    row: tuple[float, float] | None = None
    for ts, value in cleanup.iter_raw_rows(data_dir, index, entity_id, start, end, tz, now=now):
        if row is not None and ts != row[0]:
            break
        row = (ts, value if row is None else max(value, row[1]))
    if row is None:
        return None
    return row, query._boundary_point(data_dir, entity_id, row[0], tz, index=index)


def _plan(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, ts: float, consumed: float, now: datetime,
) -> dict[str, Any]:
    """Prüft den Sprung bei ``ts`` und rechnet den Eintrag aus, ohne etwas zu schreiben."""
    entity = index.get_entity(entity_id)
    if entity is None or entity["aggregation_type"] != "counter":
        raise JumpError("not_a_counter")
    if not math.isfinite(ts):
        raise JumpError("not_found")
    found = _step(data_dir, index, tz, entity_id, ts - TS_TOLERANCE, ts + TS_TOLERANCE, now)
    if found is None:
        raise JumpError("not_found")
    (row_ts, value), previous = found
    if previous is None:
        raise JumpError("no_previous")
    previous_ts, previous_value = previous
    if any(previous_ts < at <= row_ts for at, _offset in index.counter_offsets(entity_id)):
        raise JumpError("already_balanced")
    jump = value - previous_value
    if jump <= 0:
        raise JumpError("not_risen")
    if not math.isfinite(consumed) or not 0 <= consumed < jump:
        raise JumpError("invalid_consumption")

    at = row_ts
    rows = [(previous_ts, previous_value), (row_ts, value)]
    if index.get_deleted_counts(entity_id, previous_ts, row_ts + TS_TOLERANCE):
        physical = _physical_rows(data_dir, entity_id, previous_ts, row_ts, tz)
        rises = [
            (after[1] - before[1], after[0]) for before, after in zip(physical, physical[1:]) if after[0] > previous_ts
        ]
        if rises:
            at = max(rises, key=lambda rise: rise[0])[1]
            if _archive_from(data_dir, entity_id, at, tz) is not None:
                rows = physical
    return {
        "ts": at, "row_ts": row_ts, "value": value, "previous_ts": previous_ts, "previous_value": previous_value,
        "jump": jump, "consumed": consumed, "offset": jump - consumed, "unit": entity["unit"] or "",
        "taken": _taken(rows, counter_rule.rule_for_entity(entity), at, jump - consumed),
    }


def _taken(rows: list[tuple[float, float]], rule: str, at: float, offset: float) -> float:
    """Was der Eintrag vom Verbrauch tatsächlich abzieht, gerechnet wie überall sonst."""
    stamps, values = [row[0] for row in rows], [row[1] for row in rows]
    before = counter_rule.counter_deltas(values, None, rule).to_pylist()
    after = counter_rule.counter_deltas(values, None, rule, ts=stamps, offsets=[(at, offset)]).to_pylist()
    return math.fsum(before) - math.fsum(after)


def preview(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, ts: float, consumed: float, now: datetime,
) -> dict[str, Any]:
    """Der Sprung bei ``ts`` und was der Ausgleich ändert: Verbrauch von Tag, Monat und Jahr davor und danach.

    „Davor“ enthält schon vorhandene Ausgleiche und ist dieselbe Rechnung wie in Charts und Energiedashboard."""
    plan = _plan(data_dir, index, tz, entity_id, ts, consumed, now)
    local = datetime.fromtimestamp(plan["ts"], tz)
    year = datetime(local.year, 1, 1, tzinfo=tz)
    starts = {
        "day": datetime(local.year, local.month, local.day, tzinfo=tz),
        "month": datetime(local.year, local.month, 1, tzinfo=tz),
        "year": year,
    }
    days = query._query_completed_plus_live_fine(
        data_dir, index, entity_id, "counter", "line", year, datetime(local.year + 1, 1, 1, tzinfo=tz), tz,
        now.astimezone(tz),
    )
    keys = {
        "day": lambda day: (day.month, day.day) == (local.month, local.day),
        "month": lambda day: day.month == local.month,
        "year": lambda _day: True,
    }
    dated = [(datetime.fromtimestamp(row.bucket_start, tz), row.value or 0.0) for row in days]
    taken = plan.pop("taken")
    periods = {}
    for name, inside in keys.items():
        before = math.fsum(value for day, value in dated if inside(day))
        periods[name] = {"start": starts[name].timestamp(), "before": before, "after": before - taken}
    return {**plan, "periods": periods}


def _recalculated(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, ts: float, change) -> None:
    """Führt ``change`` (Eintrag anlegen oder löschen) aus und rechnet den Monat, der den Abzug trägt, im Rollup neu."""
    path = _archive_from(data_dir, entity_id, ts, tz)
    if path is None:
        change()
        return
    entity = index.get_entity(entity_id)
    with rollup.pending(path):
        change()
        rollup.replace_month(
            data_dir, entity_id, "counter", pq.read_table(path), int(path.stem[:4]), int(path.stem[5:7]), tz,
            hourly_rollup=bool(entity["hourly_rollup"]), index=index,
        )


def _log(index: Index, entity_id: str, action: str, started: float, entry: dict[str, Any]) -> None:
    index.invalidate_finding_caches(entity_id)
    detail = {key: entry[key] for key in ("ts", "row_ts", "previous_value", "value", "offset", "consumed", "unit")}
    index.log_entity_action(
        entity_id, action, "manual", started, time.time(), "success", rows_affected=1, detail=json.dumps(detail),
    )


def balance(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, ts: float, consumed: float, now: datetime,
    *, expected_jump: float | None = None,
) -> dict[str, Any]:
    """Gleicht den Sprung bei ``ts`` aus und liefert den Eintrag. ``expected_jump`` ist der Sprung, den die Oberfläche
    gezeigt hat: Weicht er ab, haben sich die Werte seitdem geändert (Code ``changed``)."""
    started = time.time()
    plan = _plan(data_dir, index, tz, entity_id, ts, consumed, now)
    if expected_jump is not None and not _close(expected_jump, plan["jump"]):
        raise JumpError("changed")
    entry = {key: value for key, value in plan.items() if key not in ("taken", "jump")} | {"created_at": started}
    _recalculated(data_dir, index, tz, entity_id, entry["ts"], lambda: index.add_counter_jumps(entity_id, [entry]))
    _log(index, entity_id, "jump_balance", started, entry)
    return entry


def undo(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, ts: float) -> dict[str, Any] | None:
    """Nimmt den Ausgleich mit dem Zeitpunkt ``ts`` (Feld ``ts`` des Eintrags) zurück; None, wenn es ihn nicht gibt."""
    started = time.time()
    entry = next((e for e in index.list_counter_jumps(entity_id) if abs(e["ts"] - ts) <= TS_TOLERANCE), None)
    if entry is None:
        return None
    entity = index.get_entity(entity_id)

    def change() -> None:
        index.delete_counter_jumps(entity_id, [entry["ts"]])

    if entity is not None and entity["aggregation_type"] == "counter":
        _recalculated(data_dir, index, tz, entity_id, entry["ts"], change)
    else:
        change()
    _log(index, entity_id, "jump_undo", started, entry)
    return entry


def listing(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, now: datetime,
    start: float | None = None, end: float | None = None,
) -> list[dict[str, Any]]:
    """Ausgleiche der Entität mit dem Wert, an dem sie heute wirken, und ``status``: ``ok`` oder ``outdated``, wenn der
    Schritt dort kleiner ist als der Versatz (die Werte wurden inzwischen korrigiert oder gelöscht). ``start``/``end``
    grenzen auf den Zeitraum der angezeigten Werte ein."""
    entity = index.get_entity(entity_id)
    if entity is None:
        return []
    factors = {at: offset for at, offset in index.counter_offsets(entity_id)}
    result = []
    for entry in index.list_counter_jumps(entity_id):
        factor = factors[entry["ts"]] / entry["offset"] if entry["offset"] else 1.0
        entry = {**entry, "unit": entity["unit"] or "", "status": "outdated"} | {
            key: entry[key] * factor for key in ("offset", "value", "previous_value", "consumed")
        }
        last = entity["last_ts"]
        found = (
            _step(data_dir, index, tz, entity_id, entry["ts"], last + 1, now)
            if last is not None and last >= entry["ts"] else None
        )
        if found is not None:
            (row_ts, value), previous = found
            entry |= {"row_ts": row_ts, "value": value}
            if previous is not None:
                entry |= {"previous_ts": previous[0], "previous_value": previous[1]}
                step = value - previous[1]
                if entity["aggregation_type"] == "counter" and (
                    step >= entry["offset"] or _close(step, entry["offset"])
                ):
                    entry |= {"status": "ok", "consumed": max(0.0, step - entry["offset"])}
        if (start is None or entry["row_ts"] >= start) and (end is None or entry["row_ts"] < end):
            result.append(entry)
    return result
