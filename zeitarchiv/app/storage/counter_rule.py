"""Zählerregel: Zuwachs eines Zählers von einem Wert zum nächsten.

EINE Stelle für alle Wege, die aus Zählerständen Zuwächse bilden: die Rollups (``rollup.compute_fine_rollup_with_key``,
beim Archivieren und für die Live-Abfragen in ``query.py``) und ``energy_series`` (``GET /api/energy``). Beide rufen
``counter_deltas`` auf, damit Stunden aus dem Rollup und aus den Rohwerten gleich sind.

Zwei Regeln, nach ``state_class`` der Entität:

* ``total_increasing`` (``RULE_HA``), wie der Recorder von Home Assistant (``sensor/recorder.py``, ``reset_detected``
  und die Summenbildung in ``compile_statistics``): Fällt ein Wert unter 90 % des vorigen, beginnt ein neuer Zyklus
  bei 0, der Zuwachs ist der neue Wert selbst (ein Rücksetzer auf 0,8 kWh zählt 0,8 kWh). Ein kleinerer Rückgang ist
  KEIN Rücksetzer und zählt negativ (100 → 99,5 → 100,2 ergibt −0,5 und +0,7). Einzelne Abschnitte können dadurch
  negativ sein.
* sonst (``total``, ohne ``state_class``, importierte Zähler) ``RULE_CLIP``: ``max(0, Δ)``, ein Rückgang zählt 0 und
  der neue Anfangsstand nach einem Rücksprung geht verloren. Home Assistant rechnet ``total`` netto und mit
  ``last_reset``; das kennt das Archiv nicht.

Der erste Wert ohne Vorgänger zählt 0 (Anfangsstand), wie bei Home Assistant.

Ausgeglichene Sprünge (Tabelle ``counter_jumps``, ``counter_jump.py``): Springt ein Zähler nach oben, ohne dass etwas
verbraucht wurde, hält ein Eintrag Zeitpunkt und Versatz fest. ``counter_deltas`` zieht den Versatz vom Zuwachs des ersten
Werts ab diesem Zeitpunkt ab, wenn der Wert davor vor ihm liegt. Dafür braucht es die Zeitpunkte der Werte und den des
Vorgängers. Der Schritt sinkt nie unter 0, und einen Rücksetzer verändert der Abzug nicht.

Rollups, die mit einer anderen Regel gebaut wurden als der heutigen der Entität (alle Rollups vor dieser Regel sind
``RULE_CLIP``), erkennt ``rollup_is_current``; die Kennung liegt als Datei ``RULE_MARKER`` im Rollup-Ordner der Entität
(siehe ``rollup.append_completed_month`` und ``rollup.rebuild_entity_rollups``).
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc

from .paths import entity_dir

RULE_CLIP = "clip"
RULE_HA = "ha_total_increasing"
RULES = (RULE_CLIP, RULE_HA)
#: Wie Home Assistant: unter 90 % des vorigen Werts ist ein Rücksetzer.
RESET_RATIO = 0.9
#: Datei im Rollup-Ordner der Entität mit der Regel, nach der ihre Zähler-Rollups gebaut sind. Fehlt sie, stammen die
#: Rollups aus der Zeit vor der Regelkennung, also ``RULE_CLIP``.
RULE_MARKER = ".counter-rule"


def rule_for(state_class: str | None) -> str:
    """Regel für eine ``state_class``."""
    return RULE_HA if state_class == "total_increasing" else RULE_CLIP


def rule_for_entity(entity: Mapping[str, Any] | None) -> str:
    """Regel einer Entitätszeile (``RULE_CLIP`` ohne Zeile)."""
    if entity is None:
        return RULE_CLIP
    return rule_for(entity["state_class"])


def counter_deltas(
    values: pa.Array | Sequence[float],
    previous: float | None,
    rule: str,
    *,
    ts: pa.Array | Sequence[float] | None = None,
    previous_ts: float | None = None,
    offsets: Sequence[tuple[float, float]] = (),
) -> pa.Array:
    """Zuwachs je Wert nach ``rule``. ``previous`` ist der Wert davor (Bezug für den ersten Zuwachs); ohne ihn zählt
    der erste Wert 0.

    ``offsets`` sind die ausgeglichenen Sprünge der Entität (Zeitpunkt, Versatz); dann müssen ``ts`` (aufsteigend, je Wert
    einer) und zu ``previous`` auch ``previous_ts`` angegeben sein."""
    deltas = _plain_deltas(values, previous, rule)
    if not offsets or len(deltas) == 0:
        return deltas
    if ts is None:
        raise ValueError("offsets brauchen die Zeitpunkte der Werte")
    return _subtract_offsets(deltas, values, previous, ts, previous_ts, offsets)


def _subtract_offsets(
    deltas: pa.Array, values: pa.Array | Sequence[float], previous: float | None,
    ts: pa.Array | Sequence[float], previous_ts: float | None, offsets: Sequence[tuple[float, float]],
) -> pa.Array:
    """Zieht jeden Versatz vom Zuwachs des ersten Werts ab seinem Zeitpunkt ab, siehe Modul-Docstring."""

    def plain(sequence, position):
        item = sequence[position]
        return item.as_py() if isinstance(item, pa.Scalar) else item

    count = len(deltas)
    result: list[float] | None = None
    for at, offset in offsets:
        first = bisect_left(range(count), at, key=lambda position: plain(ts, position))
        if first == count:
            continue
        before_ts = plain(ts, first - 1) if first else previous_ts
        if before_ts is None or before_ts >= at:
            continue  # kein Vorgänger, oder der Abzug gehört in das Fenster davor
        if result is None:
            result = deltas.to_pylist()
        remaining, position, first_ts = offset, first, plain(ts, first)
        # Mehrere Zeilen zum selben Zeitpunkt: Der Sprung kann in jeder von ihnen stecken.
        while remaining > 0 and position < count and plain(ts, position) == first_ts:
            before = plain(values, position - 1) if position else previous
            if before is not None and plain(values, position) > before and result[position] > 0:
                taken = min(result[position], remaining)
                result[position] -= taken
                remaining -= taken
            position += 1
    return deltas if result is None else pa.array(result, pa.float64())


def _plain_deltas(values: pa.Array | Sequence[float], previous: float | None, rule: str) -> pa.Array:
    """Der Zuwachs ohne ausgeglichene Sprünge."""
    if not isinstance(values, pa.Array):
        values = pa.array(values, pa.float64())
    count = len(values)
    if count == 0:
        return pa.array([], pa.float64())
    first = previous if previous is not None else values[0].as_py()
    before = pa.concat_arrays([pa.array([first], pa.float64()), values.slice(0, count - 1).cast(pa.float64())])
    values = values.cast(pa.float64())
    difference = pc.subtract(values, before)
    if rule == RULE_HA:
        reset = pc.less(values, pc.multiply(before, RESET_RATIO))
        return pc.if_else(reset, values, difference)
    return pc.max_element_wise(difference, pa.scalar(0.0))


def counter_delta(previous: float | None, value: float, rule: str) -> float:
    """Ein einzelner Zuwachs, dieselbe Rechnung wie ``counter_deltas``."""
    return counter_deltas([value], previous, rule)[0].as_py()


def stored_rule(data_dir: Path, entity_id: str) -> str:
    """Regel, nach der die Zähler-Rollups der Entität gebaut sind."""
    try:
        text = (entity_dir(data_dir, "rollup", entity_id) / RULE_MARKER).read_text(encoding="utf-8").strip()
    except OSError:
        return RULE_CLIP
    return text if text in RULES else RULE_CLIP


def write_rule(rollup_folder: Path, rule: str) -> None:
    """Hält die Regel im (schon angelegten) Rollup-Ordner fest."""
    rollup_folder.mkdir(parents=True, exist_ok=True)
    (rollup_folder / RULE_MARKER).write_text(rule, encoding="utf-8")


def rollup_is_current(data_dir: Path, entity: Mapping[str, Any]) -> bool:
    """Passen die Zähler-Rollups der Entität zur heutigen Regel? Ohne Rollup-Ordner gibt es nichts Veraltetes."""
    if entity["aggregation_type"] != "counter":
        return True
    if not entity_dir(data_dir, "rollup", entity["entity_id"]).exists():
        return True
    return stored_rule(data_dir, entity["entity_id"]) == rule_for_entity(entity)
