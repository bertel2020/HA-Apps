"""Code-Review 2026-11-30, S11 (Rest): Die Migration führt Min/Max verdichteter Zeilen mit.

Verdichtete Archivzeilen tragen neben dem Mittelwert den echten kleinsten und größten Rohwert des Fensters
(``min_value``/``max_value``). Die Migration übertrug nur ``(ts, value)``; danach waren es gewöhnliche Werte, und ein
kurzer Frost von −1 °C bei einem Mittel von +0,5 °C ging verloren."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.storage import entity_migration
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")


def _ts(y: int, m: int, d: int, h: int = 12) -> float:
    return datetime(y, m, d, h, tzinfo=TZ).timestamp()


def _compacted_month(root: Path, entity_id: str, label: str, rows: list[tuple[float, float, float | None, float | None]]) -> None:
    archive = root / "archive" / entity_id
    archive.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({
        "ts": [r[0] for r in rows], "value": [r[1] for r in rows],
        "min_value": [r[2] for r in rows], "max_value": [r[3] for r in rows],
    }), archive / f"{label}.parquet")


def _setup(tmp_path: Path, rows) -> Index:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.quelle", "sensor", "measurement", "°C")
    index.get_or_create_entity("sensor.ziel", "sensor", "measurement", "°C")
    _compacted_month(tmp_path, "sensor.quelle", "2020-03", rows)
    for ts, value, *_ in rows:
        index.record_write("sensor.quelle", ts, value)
    return index


def _target_rows(tmp_path: Path, label: str = "2020-03") -> dict[float, tuple]:
    table = pq.read_table(tmp_path / "archive" / "sensor.ziel" / f"{label}.parquet")
    columns = table.column_names
    assert "min_value" in columns and "max_value" in columns
    return {
        ts: (value, low, high)
        for ts, value, low, high in zip(
            table.column("ts").to_pylist(), table.column("value").to_pylist(),
            table.column("min_value").to_pylist(), table.column("max_value").to_pylist(), strict=True,
        )
    }


SOURCE = [(_ts(2020, 3, 1), 0.5, -1.0, 2.0), (_ts(2020, 3, 2), 3.0, 1.0, 5.0), (_ts(2020, 3, 3), 4.0, None, None)]


def test_min_and_max_of_compacted_rows_reach_the_target(tmp_path: Path) -> None:
    index = _setup(tmp_path, SOURCE)
    entity_migration.execute_migration(tmp_path, index, "sensor.quelle", "sensor.ziel", TZ, post_action="keep")
    rows = _target_rows(tmp_path)
    assert rows[SOURCE[0][0]] == (0.5, -1.0, 2.0)  # der kurze Frost bleibt sichtbar
    assert rows[SOURCE[1][0]] == (3.0, 1.0, 5.0)
    assert rows[SOURCE[2][0]] == (4.0, None, None)  # Rohwert ohne Extremwerte bleibt ein Rohwert
    index.close()


def test_min_and_max_follow_the_conversion_factor(tmp_path: Path) -> None:
    index = _setup(tmp_path, SOURCE)
    entity_migration.execute_migration(
        tmp_path, index, "sensor.quelle", "sensor.ziel", TZ, factor=2.0, post_action="keep",
    )
    assert _target_rows(tmp_path)[SOURCE[0][0]] == (1.0, -2.0, 4.0)
    index.close()


def test_a_negative_factor_swaps_min_and_max(tmp_path: Path) -> None:
    index = _setup(tmp_path, SOURCE)
    entity_migration.execute_migration(
        tmp_path, index, "sensor.quelle", "sensor.ziel", TZ, factor=-1.0, post_action="keep",
    )
    assert _target_rows(tmp_path)[SOURCE[0][0]] == (-0.5, -2.0, 1.0)  # Min und Max vertauschen sich
    index.close()


def test_new_rows_in_an_existing_target_month_bring_their_extremes(tmp_path: Path) -> None:
    index = _setup(tmp_path, SOURCE)
    existing = _ts(2020, 3, 10)
    _compacted_month(tmp_path, "sensor.ziel", "2020-03", [(existing, 9.0, 8.0, 10.0)])
    index.record_write("sensor.ziel", existing, 9.0)
    entity_migration.execute_migration(tmp_path, index, "sensor.quelle", "sensor.ziel", TZ, post_action="keep")
    rows = _target_rows(tmp_path)
    assert rows[existing] == (9.0, 8.0, 10.0)
    assert rows[SOURCE[0][0]] == (0.5, -1.0, 2.0)
    index.close()


def test_an_old_target_archive_without_extreme_columns_gets_them(tmp_path: Path) -> None:
    index = _setup(tmp_path, SOURCE)
    existing = _ts(2020, 3, 10)
    archive = tmp_path / "archive" / "sensor.ziel"
    archive.mkdir(parents=True)
    pq.write_table(pa.table({"ts": [existing], "value": [9.0]}), archive / "2020-03.parquet")
    index.record_write("sensor.ziel", existing, 9.0)
    entity_migration.execute_migration(tmp_path, index, "sensor.quelle", "sensor.ziel", TZ, post_action="keep")
    rows = _target_rows(tmp_path)
    assert rows[existing] == (9.0, None, None)
    assert rows[SOURCE[1][0]] == (3.0, 1.0, 5.0)
    index.close()


def test_a_plain_source_still_migrates_without_extreme_columns(tmp_path: Path) -> None:
    """Ohne verdichtete Zeilen ändert sich nichts: kein Min/Max, keine zusätzlichen Spalten."""
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.quelle", "sensor", "measurement", "°C")
    index.get_or_create_entity("sensor.ziel", "sensor", "measurement", "°C")
    archive = tmp_path / "archive" / "sensor.quelle"
    archive.mkdir(parents=True)
    pq.write_table(pa.table({"ts": [_ts(2020, 3, 1)], "value": [1.0]}), archive / "2020-03.parquet")
    index.record_write("sensor.quelle", _ts(2020, 3, 1), 1.0)
    entity_migration.execute_migration(tmp_path, index, "sensor.quelle", "sensor.ziel", TZ, post_action="keep")
    table = pq.read_table(tmp_path / "archive" / "sensor.ziel" / "2020-03.parquet")
    assert table.column_names == ["ts", "value"]
    assert table.column("value").to_pylist() == [1.0]
    index.close()


@pytest.mark.parametrize("aggregation", ["counter"])
def test_counters_are_not_touched(tmp_path: Path, aggregation: str) -> None:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.quelle", "sensor", "total_increasing", "kWh")
    index.get_or_create_entity("sensor.ziel", "sensor", "total_increasing", "kWh")
    _compacted_month(tmp_path, "sensor.quelle", "2020-03", [(_ts(2020, 3, 1), 5.0, 4.0, 6.0)])
    index.record_write("sensor.quelle", _ts(2020, 3, 1), 5.0)
    entity_migration.execute_migration(tmp_path, index, "sensor.quelle", "sensor.ziel", TZ, post_action="keep")
    table = pq.read_table(tmp_path / "archive" / "sensor.ziel" / "2020-03.parquet")
    assert table.column_names == ["ts", "value"]
    index.close()


def test_extremes_of_the_current_month_survive_in_the_hot_buffer(tmp_path: Path) -> None:
    """Der laufende Monat liegt im Hot Buffer: Zeilen der Live-Auflösung tragen dort ebenfalls Min/Max."""
    from app.storage import hotbuffer

    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.quelle", "sensor", "measurement", "°C")
    index.get_or_create_entity("sensor.ziel", "sensor", "measurement", "°C")
    now = datetime.now(TZ)
    first = now.replace(day=1, hour=1, minute=0, second=0, microsecond=0).timestamp()
    records = [(first, 0.5, None, -1.0, 2.0), (first + 3600, 3.0, None, None, None)]
    hotbuffer.append_records(tmp_path, "sensor.quelle", records, TZ)
    for record in records:
        index.record_write("sensor.quelle", record[0], record[1])
    entity_migration.execute_migration(tmp_path, index, "sensor.quelle", "sensor.ziel", TZ, post_action="keep")
    migrated = {r[0]: (r[1], r[3], r[4]) for r in hotbuffer.read_full_rows(hotbuffer.hot_path(tmp_path, "sensor.ziel", first, TZ))}
    assert migrated[first] == (0.5, -1.0, 2.0)
    assert migrated[first + 3600] == (3.0, None, None)
    index.close()
