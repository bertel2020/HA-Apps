"""Zeitstrahl ist der Standard für Charts, die nur aus Schaltern bestehen."""
from __future__ import annotations

from app.chart_types import effective_chart_type

TYPES = {"s1": "switch", "s2": "switch", "m1": "measurement"}


def _chart(chart_type: str, *entity_ids: str) -> dict:
    return {"chart_type": chart_type, "entity_ids": list(entity_ids)}


def test_auto_with_only_switches_becomes_timeline():
    assert effective_chart_type(_chart("auto", "s1", "s2"), TYPES) == "timeline"


def test_auto_with_mixed_or_empty_stays_auto():
    assert effective_chart_type(_chart("auto", "s1", "m1"), TYPES) == "auto"
    assert effective_chart_type(_chart("auto"), TYPES) == "auto"


def test_explicit_choices_are_kept():
    assert effective_chart_type(_chart("bar", "s1"), TYPES) == "bar"
    assert effective_chart_type(_chart("donut", "s1"), TYPES) == "donut"
    assert effective_chart_type(_chart("timeline", "m1"), TYPES) == "timeline"


def test_auto_with_only_states_stays_auto_so_the_range_decides():
    """Zeitstrahl bis zur Woche, danach Anteile: das entscheiden Editor und
    Kachel je Zeitraum, deshalb löst der Server "auto" hier nicht auf."""
    types = {**TYPES, "z1": "state", "z2": "state"}
    assert effective_chart_type(_chart("auto", "z1", "z2"), types) == "auto"
    # Mit einem Schalter dabei fallen die Zustände heraus, es bleibt der Zeitstrahl.
    assert effective_chart_type(_chart("auto", "z1", "s1"), types) == "timeline"
    # Eine Wahl bleibt; Anteile in einem Chart mit anderen Entitäten nicht.
    assert effective_chart_type(_chart("shares", "z1", "z2"), types) == "shares"
    assert effective_chart_type(_chart("shares", "z1", "s1"), types) == "timeline"


def test_with_several_areas_switches_stay_a_time_series():
    """Bereiche teilen sich eine Zeitachse mit Werten (Roadmap 1.100), der Zeitstrahl hat keine."""
    areas = {"chart_areas": {"areas": [{"id": "a1"}, {"id": "a2"}], "members": {}}}
    types = {**TYPES, "z1": "state"}
    assert effective_chart_type({**_chart("auto", "s1", "s2"), **areas}, types) == "auto"
    assert effective_chart_type({**_chart("auto", "z1", "s1"), **areas}, types) == "auto"
    assert effective_chart_type({**_chart("timeline", "s1", "s2"), **areas}, types) == "timeline", "ausdrücklich gewählt"
    assert effective_chart_type({**_chart("auto", "s1", "s2"), "chart_areas": {}}, types) == "timeline"
