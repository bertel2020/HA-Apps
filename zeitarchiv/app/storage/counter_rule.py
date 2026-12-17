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

Rollups, die mit einer anderen Regel gebaut wurden als der heutigen der Entität (alle Rollups vor dieser Regel sind
``RULE_CLIP``), erkennt ``rollup_is_current``; die Kennung liegt als Datei ``RULE_MARKER`` im Rollup-Ordner der Entität
(siehe ``rollup.append_completed_month`` und ``rollup.rebuild_entity_rollups``).
"""

from __future__ import annotations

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


def counter_deltas(values: pa.Array | Sequence[float], previous: float | None, rule: str) -> pa.Array:
    """Zuwachs je Wert nach ``rule``. ``previous`` ist der Wert davor (Bezug für den ersten Zuwachs); ohne ihn zählt
    der erste Wert 0."""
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
