"""Ausgeglichene Zählersprünge (storage/counter_jump.py) in der Oberfläche: Zeitangaben für den Dialog und die Angaben je
Zeile der Bereinigungsansicht."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import formats
from .i18n import N_, tr
from .notices import counter_value_label
from .storage import cleanup, counter_jump, query
from .storage.index import Index

_MONTHS = (
    N_("Januar"), N_("Februar"), N_("März"), N_("April"), N_("Mai"), N_("Juni"),
    N_("Juli"), N_("August"), N_("September"), N_("Oktober"), N_("November"), N_("Dezember"),
)
_DAY_SECONDS = 86400
#: Ab so viel Abstand zum Wert davor nennt der Dialog die Lücke.
_PAUSE_SECONDS = 7200


def times(entry: dict, tz: ZoneInfo) -> dict:
    """Tag des Sprungs, Zeit der Werte davor und danach und die Namen der Zeiträume aus ``counter_jump.preview``."""
    row, previous = (datetime.fromtimestamp(entry[key], tz) for key in ("row_ts", "previous_ts"))
    last = datetime.fromtimestamp(entry["end_ts"], tz)
    same_day = last.date() == previous.date()
    start = datetime.fromtimestamp(entry["periods"]["day"]["start"], tz)
    return {
        "day": formats.format_date(row),
        "row": formats.format_clock(last) if same_day else formats.format_datetime(last, seconds=False),
        "previous": formats.format_clock(previous) if same_day else formats.format_datetime(previous, seconds=False),
        "pause": entry["steps"] == 1 and entry["row_ts"] - entry["previous_ts"] >= _PAUSE_SECONDS,
        "periods": {
            "day": formats.format_date(start), "month": f"{tr(_MONTHS[start.month - 1])} {start.year}",
            "year": tr("Jahr {year}", year=start.year),
        },
    }


def row_marks(
    data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, rows: list[dict], start: float, end: float,
    now: datetime | None = None,
) -> dict:
    """Für die Zeilen einer Seite: ``counter`` (ist ein Zähler), ``balanced`` (Zeitpunkt der Zeile → Ausgleich),
    ``outdated`` (Ausgleiche im Zeitraum, die nicht mehr zu den Werten passen) und ``risen`` (Zeitpunkte der Ausreißer, an
    denen der Zähler nach oben sprang und oben blieb)."""
    now = now or datetime.now(tz)
    entity = index.get_entity(entity_id)
    counter = entity is not None and entity["aggregation_type"] == "counter"
    marks = {"counter": counter, "balanced": {}, "outdated": [], "risen": set()}
    if entity is None or not (counter or index.list_counter_jumps(entity_id)):
        return marks
    for entry in counter_jump.listing(data_dir, index, tz, entity_id, now, start, end):
        shown = {
            "ts": entry["ts"], "when": formats.format_datetime(datetime.fromtimestamp(entry["row_ts"], tz), seconds=False),
            "offset": counter_value_label(entry["offset"], dict(entity)),
        }
        if entry["status"] == "ok":
            marks["balanced"][entry["row_ts"]] = shown
        else:
            marks["outdated"].append(shown)
    label = tr("Ausreißer")
    outliers = {row["ts"] for row in rows if any(flag["label"] == label for flag in row.get("flags") or [])}
    if counter and outliers:
        marks["risen"] = _risen(data_dir, index, tz, entity_id, outliers, now)
    return marks


def _risen(data_dir: Path, index: Index, tz: ZoneInfo, entity_id: str, stamps: set[float], now: datetime) -> set[float]:
    """Werte, die über ihrem Vorgänger liegen und danach binnen eines Tages nicht auf den Stand davor zurückkehren: Eine
    Spitze ist ein Fehlwert und gehört gelöscht. Ein Neustart von unten (Stand unter dem Wert davor) zählt nicht als
    Rückkehr. Gelesen wird je Gruppe naher Werte nur deren Zeitraum, auch wenn die Seite ein ganzes Jahr umfasst."""
    groups: list[list[float]] = []
    for ts in sorted(stamps):
        if groups and ts - groups[-1][-1] <= _DAY_SECONDS:
            groups[-1].append(ts)
        else:
            groups.append([ts])
    risen: set[float] = set()
    for group in groups:
        before = query._boundary_point(data_dir, entity_id, group[0], tz, index=index)
        previous = before[1] if before is not None else None
        pending: list[tuple[float, float, float]] = []  # Zeitpunkt, Wert davor, Wert
        until = min(group[-1] + _DAY_SECONDS, now.timestamp() + 1)
        for ts, value in cleanup.iter_raw_rows(data_dir, index, entity_id, group[0], until, tz, now=now):
            kept = []
            for at, low, high in pending:
                if ts - at > _DAY_SECONDS:
                    risen.add(at)
                elif not low - (high - low) * 0.01 <= value < (low + high) / 2:
                    kept.append((at, low, high))
            pending = kept
            if ts in stamps and previous is not None and value > previous:
                pending.append((ts, previous, value))
            previous = value
        risen.update(at for at, _low, _high in pending)
    return risen
