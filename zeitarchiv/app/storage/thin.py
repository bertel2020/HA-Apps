"""Rohwerte auf die Breite eines Charts ausdünnen (Roadmap 1.100, Zoom auf der Chart-Seite).

Ein Chart ist nur ``px`` Bildpunkte breit; mehr als wenige Punkte je Bildpunkt ändern das Bild nicht. Statt bei sehr
vielen Rohwerten abzubrechen (HTTP 413), behält thin_for_pixels() je Bildpunkt-Spalte den ersten, den letzten, den
kleinsten und den größten Wert (M4). Das sind ausschließlich echte Rohwerte mit echtem Zeitstempel, nichts Gemitteltes,
und eine Linie durch sie sieht aus wie die Linie durch alle."""

from __future__ import annotations

import math
from collections.abc import Iterable

#: So viele Punkte je Bildpunkt-Spalte darf das Ergebnis höchstens haben (erster, letzter, kleinster, größter).
POINTS_PER_PIXEL = 4
PX_MIN = 50
PX_MAX = 4000


def clamp_px(px: int) -> int:
    return max(PX_MIN, min(PX_MAX, px))


def thin_for_pixels(
    rows: Iterable[tuple[float, float]], start_ts: float, end_ts: float, px: int,
) -> tuple[list[tuple[float, float]], bool]:
    """Liefert ``(punkte, ausgedünnt)`` für Zeilen ``(ts, value)`` in [start_ts, end_ts), aufsteigend nach Zeit.

    Bis ``POINTS_PER_PIXEL * px`` Zeilen kommen sie unverändert zurück (``ausgedünnt`` False). Darüber bleiben je
    Spalte die vier Randpunkte, in der Reihenfolge des Stroms. Gestreamt: gehalten werden höchstens die Schwelle und
    vier Punkte je Spalte, nie alle Zeilen. Nicht endliche Werte zählen nicht für kleinsten und größten Wert."""
    px = clamp_px(px)
    limit = POINTS_PER_PIXEL * px
    span = end_ts - start_ts
    width = span / px if span > 0 else 1.0
    raw: list[tuple[float, float]] | None = []
    # Je Spalte (erster, letzter, kleinster, größter) als (Laufnummer, ts, value); None = noch leer.
    columns: dict[int, list] = {}
    for n, (ts, value) in enumerate(rows):
        if raw is not None:
            if n < limit:
                raw.append((ts, value))
            else:
                raw = None
        col = min(px - 1, max(0, int((ts - start_ts) / width)))
        item = (n, ts, value)
        slot = columns.get(col)
        if slot is None:
            columns[col] = [item, item, item if math.isfinite(value) else None, item if math.isfinite(value) else None]
            continue
        slot[1] = item
        if math.isfinite(value):
            if slot[2] is None or value < slot[2][2]:
                slot[2] = item
            if slot[3] is None or value > slot[3][2]:
                slot[3] = item
    if raw is not None:
        return raw, False
    kept: dict[int, tuple[float, float]] = {}
    for slot in columns.values():
        for item in slot:
            if item is not None:
                kept[item[0]] = (item[1], item[2])
    return [kept[n] for n in sorted(kept)], True
