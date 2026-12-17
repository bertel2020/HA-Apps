"""Zählerregel (app/storage/counter_rule.py): eine Rechnung für Rollup und Rohdatenweg, total_increasing wie HA."""

from __future__ import annotations

import random
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.storage import counter_rule, rollup
from app.storage.counter_rule import RULE_CLIP, RULE_HA, counter_deltas
from app.storage.index import value_filter_decimals

TZ = ZoneInfo("Europe/Berlin")


def _deltas(values: list[float], previous: float | None = None, rule: str = RULE_HA) -> list[float]:
    return counter_deltas(values, previous, rule).to_pylist()


def test_rule_follows_state_class() -> None:
    assert counter_rule.rule_for("total_increasing") == RULE_HA
    assert counter_rule.rule_for("total") == RULE_CLIP
    assert counter_rule.rule_for(None) == RULE_CLIP
    assert counter_rule.rule_for_entity(None) == RULE_CLIP


def test_first_value_counts_zero() -> None:
    assert _deltas([100.0, 101.0]) == pytest.approx([0.0, 1.0])
    assert _deltas([100.0, 101.0], rule=RULE_CLIP) == pytest.approx([0.0, 1.0])
    assert _deltas([]) == []
    # Mit Vorgänger zählt der erste Wert gegen ihn.
    assert _deltas([101.0], previous=100.0) == pytest.approx([1.0])


def test_reset_to_zero() -> None:
    assert _deltas([100.0, 0.0, 2.0]) == pytest.approx([0.0, 0.0, 2.0])


def test_reset_to_a_small_value_counts_that_value() -> None:
    # Wie Home Assistant: der neue Zyklus beginnt bei 0, der Stand nach dem Rücksetzer zählt mit.
    assert _deltas([100.0, 0.8, 1.5]) == pytest.approx([0.0, 0.8, 0.7])
    # Die alte Regel verliert die 0,8.
    assert _deltas([100.0, 0.8, 1.5], rule=RULE_CLIP) == pytest.approx([0.0, 0.0, 0.7])


def test_small_dip_counts_negative_and_nets_out() -> None:
    deltas = _deltas([100.0, 99.5, 100.2])
    assert deltas == pytest.approx([0.0, -0.5, 0.7])
    assert sum(deltas) == pytest.approx(0.2)
    # max(0, Δ) zählte den Wiederanstieg doppelt: 0,7 statt 0,2.
    assert sum(_deltas([100.0, 99.5, 100.2], rule=RULE_CLIP)) == pytest.approx(0.7)


def test_the_90_percent_boundary() -> None:
    # Genau 90 % und knapp darüber: Rückgang (netto), knapp darunter: Rücksetzer.
    assert _deltas([90.0], previous=100.0) == pytest.approx([-10.0])
    assert _deltas([90.001], previous=100.0) == pytest.approx([-9.999])
    assert _deltas([89.999], previous=100.0) == pytest.approx([89.999])


def test_total_keeps_the_old_rule() -> None:
    assert _deltas([100.0, 99.5, 100.2, 0.8, 2.0], rule=RULE_CLIP) == pytest.approx([0.0, 0.0, 0.7, 0.0, 1.2])


def test_scalar_and_rollup_use_the_same_rule() -> None:
    rng = random.Random(7)
    values, value = [], 50.0
    for _ in range(500):
        roll = rng.random()
        value = 0.0 if roll < 0.01 else (value * rng.uniform(0.92, 0.99) if roll < 0.05 else value + rng.uniform(0, 2))
        values.append(round(value, 6))
    start = datetime(2026, 3, 1, tzinfo=TZ).timestamp()
    rows = [(start + 300 * position, reading) for position, reading in enumerate(values)]
    for rule in (RULE_HA, RULE_CLIP):
        expected = _deltas(values, previous=40.0, rule=rule)
        assert [counter_rule.counter_delta(before, after, rule) for before, after in zip([40.0, *values], values)] == (
            pytest.approx(expected)
        )
        fine, last = rollup.compute_fine_rollup(
            rows, "counter", "stunde", TZ, 40.0, start + 300 * len(values), counter_rule=rule,
        )
        assert last == values[-1]
        assert sum(row.value for row in fine) == pytest.approx(sum(expected))
        by_hour: dict[float, float] = {}
        for (ts, _value), delta in zip(rows, expected):
            key = ts - (ts - start) % 3600
            by_hour[key] = by_hour.get(key, 0.0) + delta
        assert {row.bucket_start: row.value for row in fine} == pytest.approx(by_hour)


def test_rollup_without_rule_keeps_the_old_behaviour() -> None:
    start = datetime(2026, 3, 1, tzinfo=TZ).timestamp()
    rows = [(start, 100.0), (start + 600, 0.8), (start + 1200, 1.5)]
    fine, _ = rollup.compute_fine_rollup(rows, "counter", "stunde", TZ, None, start + 3600)
    assert fine[0].value == pytest.approx(0.7)
    fine, _ = rollup.compute_fine_rollup(rows, "counter", "stunde", TZ, None, start + 3600, counter_rule=RULE_HA)
    assert fine[0].value == pytest.approx(1.5)


# -- Wertfilter: nie gröber als 1 Wh bei Energiezählern ------------------------------------------------------------


@pytest.mark.parametrize(
    ("decimals", "aggregation_type", "unit", "expected"),
    [
        ("auto", "counter", "MWh", "6"),
        ("auto", "counter", "kWh", "auto"),
        ("auto", "counter", "Wh", "auto"),
        ("auto", "counter", "m³", "auto"),
        ("auto", "standard", "MWh", "auto"),
        ("2", "counter", "MWh", "2"),
        ("0", "counter", "MWh", "0"),
    ],
)
def test_value_filter_decimals(decimals: str, aggregation_type: str, unit: str, expected: str) -> None:
    entity = {"decimals": decimals, "aggregation_type": aggregation_type, "unit": unit}
    assert value_filter_decimals(entity) == expected
