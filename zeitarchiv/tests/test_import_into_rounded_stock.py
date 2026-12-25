"""Feine Importwerte in einem Bestand, der noch auf 1 kWh gerundet ist (Zähler in MWh).

Live-Werte kamen früher mit drei Stellen in MWh an. Ein feiner Wert, der zwischen ihnen ergänzt wird, darf nicht unter
einem aufgerundeten Nachbarn liegen: Der Verbrauch zählte sonst jeden scheinbaren Rücksprung doppelt."""

from __future__ import annotations

from datetime import datetime, timezone

import pyarrow.parquet as pq
import pytest

from _paths import APP  # noqa: F401  (legt den App-Pfad auf sys.path)

from app.storage import counter_rule, hotbuffer, symcon_import
from app.storage.index import Index
from app.storage.paths import entity_dir

ENTITY = "sensor.netzbezug"
KWH_PER_HOUR = 0.6
HOURS = 480


def _month_start(current: bool) -> float:
    now = datetime.now(timezone.utc)
    year, month = (now.year, now.month) if current else (now.year - 1, 6)
    return datetime(year, month, 1, tzinfo=timezone.utc).timestamp()


def _meter(start: float, ts: float) -> float:
    return 10 + KWH_PER_HOUR / 1000 * (ts - start) / 3600


def _rounded_live_values(start: float) -> list[tuple[float, float]]:
    """Alle zehn Minuten gemeldet, auf 1 kWh gerundet, unveränderte Werte vom Wertfilter verworfen."""
    rows: list[tuple[float, float]] = []
    for step in range(HOURS * 6):
        ts = start + step * 600
        value = round(_meter(start, ts), 3)
        if not rows or rows[-1][1] != value:
            rows.append((ts, value))
    return rows


def _hourly_statistics(start: float) -> list[tuple[float, float]]:
    return [
        (start + hour * 3600 - 1, round(_meter(start, start + hour * 3600 - 1), 6)) for hour in range(1, HOURS + 1)
    ]


def _stored(data_dir, start: float, current: bool) -> list[tuple[float, float]]:
    if current:
        return sorted(hotbuffer.read_rows(hotbuffer.hot_path(data_dir, ENTITY, start, timezone.utc)))
    (archive,) = entity_dir(data_dir, "archive", ENTITY).glob("*.parquet")
    return [(row["ts"], row["value"]) for row in pq.read_table(archive).to_pylist()]


@pytest.mark.parametrize("current", [False, True])
@pytest.mark.parametrize("state_class", ["total", "total_increasing"])
def test_fine_values_between_rounded_ones_add_no_consumption(tmp_path, current, state_class) -> None:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", state_class, "MWh")
    start = _month_start(current)
    live, statistics = _rounded_live_values(start), _hourly_statistics(start)
    symcon_import.import_rows(tmp_path, index, list(live), ENTITY, timezone.utc)
    symcon_import.import_rows(
        tmp_path, index, list(statistics), ENTITY, timezone.utc, include_existing_months=True
    )

    rows = _stored(tmp_path, start, current)
    assert len(rows) == len(live) + len(statistics)
    values = [row[1] for row in rows]
    assert all(later >= earlier for earlier, later in zip(values, values[1:]))
    deltas = counter_rule.counter_deltas(values, None, counter_rule.rule_for(state_class)).to_pylist()
    assert sum(deltas) * 1000 == pytest.approx(KWH_PER_HOUR * HOURS, abs=1.0)
    # Nur wer an einem gerundeten Nachbarn anstößt, wird angeglichen; die übrigen behalten 1 Wh.
    assert len(set(values) & {value for _, value in statistics}) > HOURS / 3


def test_only_differences_from_rounding_are_adjusted() -> None:
    entity = {"aggregation_type": "counter", "unit": "MWh"}
    existing = [(10.0, 10.202), (30.0, 10.203)]

    def adjusted(value: float, ts: float = 20.0, **changes) -> float:
        return symcon_import.fit_rounded_neighbours([(ts, value)], existing, {**entity, **changes})[0][1]

    assert adjusted(10.201612) == 10.202  # Vorgänger war aufgerundet
    assert adjusted(10.203412) == 10.203  # Nachfolger war abgerundet
    assert adjusted(10.202612) == 10.202612  # passt dazwischen
    assert adjusted(10.2) == 10.2  # echter Rückgang, keine Rundung
    assert adjusted(0.0001) == 0.0001  # Rücksetzer
    assert adjusted(10.201612, unit="kWh") == 10.201612
    assert adjusted(10.201612, aggregation_type="standard") == 10.201612


def test_fine_neighbours_leave_a_real_decrease_alone() -> None:
    entity = {"aggregation_type": "counter", "unit": "MWh"}
    rows = symcon_import.fit_rounded_neighbours([(20.0, 10.201812)], [(10.0, 10.202034)], entity)
    assert rows == [(20.0, 10.201812)]


def test_extreme_values_of_a_row_are_kept() -> None:
    entity = {"aggregation_type": "counter", "unit": "MWh"}
    rows = symcon_import.fit_rounded_neighbours([(20.0, 10.2018, 1.0, 2.0)], [(10.0, 10.202)], entity)
    assert rows == [(20.0, 10.202, 1.0, 2.0)]


def test_hot_buffer_is_used_for_the_current_month(tmp_path) -> None:
    """Der laufende Monat wird ohne „Archivlücken füllen“ zusammengeführt."""
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "total", "MWh")
    start = _month_start(True)
    hotbuffer.append_many(tmp_path, ENTITY, [(start, 10.202)], timezone.utc)
    symcon_import.import_rows(tmp_path, index, [(start + 60, 10.2017)], ENTITY, timezone.utc)
    assert [v for _, v in hotbuffer.read_rows(hotbuffer.hot_path(tmp_path, ENTITY, start, timezone.utc))] == [
        10.202, 10.202,
    ]
