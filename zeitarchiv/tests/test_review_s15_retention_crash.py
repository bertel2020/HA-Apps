"""Code-Review 2026-11-30, S15: Ein Absturz mitten in der Aufbewahrung darf keine Rollup-Zeilen ohne Archiv hinterlassen.

Die Aufbewahrung löschte erst die Archivdatei eines abgelaufenen Monats und beschnitt danach die Rollups anhand der
im Speicher gemerkten Monate. Brach sie dazwischen ab, gab es beim nächsten Lauf keine Archivdatei mehr, die den
Monat als abgelaufen verraten hätte: Die Rollup-Zeilen (Stunden/Tage, Monat, Jahr) blieben für immer stehen.
Jetzt bleibt die Archivdatei bis zuletzt liegen und ist damit der Merker für „noch aufzuräumen“."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.storage import retention, rollup
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.temp"


def _ts(y, m, d, h) -> float:
    return datetime(y, m, d, h, tzinfo=TZ).timestamp()


def _write_archive(tmp: Path, year: int, month: int) -> Path:
    path = tmp / "archive" / ENTITY / f"{year:04d}-{month:02d}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"ts": [_ts(year, month, 10, 8)], "value": [20.0]}), path)
    return path


def _write_rollup(tmp: Path, level: str, starts: list[float]) -> Path:
    path = rollup.rollup_path(tmp, ENTITY, level)
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({
        "bucket_start": starts, "value": [1.0] * len(starts),
        "min_value": [1.0] * len(starts), "max_value": [1.0] * len(starts),
    }), path)
    return path


def _bucket_starts(path: Path) -> list[float]:
    return pq.read_table(path).column("bucket_start").to_pylist()


def _setup(tmp: Path) -> tuple[Index, dict[str, Path]]:
    index = Index(tmp / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "measurement", "°C")
    index.set_config(ENTITY, retention="30d")
    _write_archive(tmp, 2024, 6)
    keep = _write_archive(tmp, 2024, 8)
    paths = {
        "keep": keep,
        "stunde": _write_rollup(tmp, "stunde", [_ts(2024, 6, 10, 8), _ts(2024, 8, 10, 8)]),
        "monat": _write_rollup(tmp, "monat", [_ts(2024, 6, 1, 0), _ts(2024, 8, 1, 0)]),
        "jahr": _write_rollup(tmp, "jahr", [_ts(2024, 1, 1, 0)]),
    }
    return index, paths


NOW = datetime(2024, 9, 15, 12, tzinfo=TZ)  # Cutoff: 16.08. — der Juni ist abgelaufen, der August nicht


def test_a_crash_while_pruning_the_rollups_is_repaired_by_the_next_run(tmp_path: Path, monkeypatch) -> None:
    index, paths = _setup(tmp_path)
    original = retention._prune_rollup_file_by_month  # noqa: SLF001
    calls = {"count": 0}

    def crash_once(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise OSError("Absturz mitten in der Aufbewahrung")
        return original(*args, **kwargs)

    monkeypatch.setattr(retention, "_prune_rollup_file_by_month", crash_once)
    with pytest.raises(OSError):
        retention.enforce_retention_for_entity(tmp_path, index, ENTITY, "30d", TZ, NOW)

    # Nach dem Absturz steht der abgelaufene Monat weiter im Archiv — der Merker für den nächsten Lauf.
    assert (tmp_path / "archive" / ENTITY / "2024-06.parquet").exists()

    result = retention.enforce_retention_for_entity(tmp_path, index, ENTITY, "30d", TZ, NOW)
    assert result["months_deleted"] == 1
    assert not (tmp_path / "archive" / ENTITY / "2024-06.parquet").exists()
    assert _bucket_starts(paths["stunde"]) == [_ts(2024, 8, 10, 8)]
    assert _bucket_starts(paths["monat"]) == [_ts(2024, 8, 1, 0)]
    assert paths["keep"].exists()
    index.close()


def test_the_year_rollup_survives_while_another_month_of_that_year_remains(tmp_path: Path) -> None:
    """Das Archiv wird jetzt NACH den Rollups gelöscht — die Jahresprüfung darf den abgelaufenen Monat nicht mehr
    mitzählen, sonst bliebe die Jahres-Zeile eines ganz abgelaufenen Jahres stehen."""
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "measurement", "°C")
    index.set_config(ENTITY, retention="30d")
    _write_archive(tmp_path, 2023, 5)
    year_2023 = _write_rollup(tmp_path, "jahr", [_ts(2023, 1, 1, 0)])
    _write_rollup(tmp_path, "monat", [_ts(2023, 5, 1, 0)])
    _write_rollup(tmp_path, "stunde", [_ts(2023, 5, 10, 8)])
    retention.enforce_retention_for_entity(tmp_path, index, ENTITY, "30d", TZ, NOW)
    assert not (tmp_path / "archive" / ENTITY / "2023-05.parquet").exists()
    assert not year_2023.exists() or _bucket_starts(year_2023) == []
    index.close()
