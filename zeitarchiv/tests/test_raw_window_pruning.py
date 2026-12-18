"""iter_raw_rows liest aus einem Archivmonat nur die Zeilengruppen, die das Fenster berühren.

Vorher wurde bei jedem Fenster der ganze Monat gelesen und erst danach gefiltert (Messung 18. Dezember 2026:
eine Stunde eines Sekundentakt-Monats 862 ms, 25 Entitäten 4,3 s). Das Ergebnis darf sich dadurch nie ändern."""

from __future__ import annotations

import datetime as dt
import random
import shutil
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

try:
    import pyarrow as pa
    import pyarrow.parquet as pq

    from app.storage import cleanup
    from app.storage.index import Index

    _PYARROW_AVAILABLE = True
except ImportError:  # pragma: no cover
    _PYARROW_AVAILABLE = False

pytestmark = pytest.mark.skipif(not _PYARROW_AVAILABLE, reason="pyarrow fehlt")

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.temperatur"
NOW = dt.datetime(2026, 11, 15, tzinfo=TZ)
START = dt.datetime(2026, 10, 1, tzinfo=TZ).timestamp()
GROUP = 100


@pytest.fixture()
def env():
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-raw-window-"))
    index = Index(tmp / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "measurement", "°C")
    yield tmp, index
    index.close()
    shutil.rmtree(tmp, ignore_errors=True)


def _rows(count: int = 1000) -> list[tuple[float, float]]:
    # Alle 60 s ein Wert, dazwischen doppelte Zeitstempel (verschiedene Werte, wie bei zwei Quellen).
    rows = [(START + 60 * i, float(i)) for i in range(count)]
    return rows + [(START + 60 * i, float(i) + 0.5) for i in range(0, count, 37)]


def _write(tmp: Path, rows, **options) -> None:
    path = tmp / "archive" / ENTITY / "2026-10.parquet"
    path.parent.mkdir(parents=True)
    pq.write_table(pa.table({"ts": [r[0] for r in rows], "value": [r[1] for r in rows]}), path, **options)


def _read(tmp, index, a: float, b: float) -> list[tuple]:
    return list(cleanup.iter_raw_rows(tmp, index, ENTITY, a, b, TZ, now=NOW))


def _expected(rows, a: float, b: float) -> list[tuple]:
    return sorted(r for r in rows if a <= r[0] < b)


def test_windows_give_the_same_rows_as_reading_everything(env):
    tmp, index = env
    rows = _rows()
    _write(tmp, sorted(rows), row_group_size=GROUP)
    rng = random.Random(7)
    for _ in range(40):
        a = START + rng.uniform(-3600, 60 * 1000)
        b = a + rng.choice([0, 60, 600, 5000, 60 * 1500])
        assert _read(tmp, index, a, b) == _expected(rows, a, b)


def test_window_edges_are_inclusive_at_the_start_and_exclusive_at_the_end(env):
    tmp, index = env
    rows = _rows()
    _write(tmp, sorted(rows), row_group_size=GROUP)
    # Genau auf der Grenze zweier Zeilengruppen (Zeile 100, 200).
    for edge in (START + 60 * GROUP, START + 60 * 2 * GROUP):
        assert _read(tmp, index, edge, edge + 60) == _expected(rows, edge, edge + 60)
        assert _read(tmp, index, edge - 60, edge) == _expected(rows, edge - 60, edge)


def test_only_the_row_groups_touching_the_window_are_read(env, monkeypatch):
    tmp, index = env
    _write(tmp, sorted(_rows()), row_group_size=GROUP)
    seen = []
    real = cleanup._overlapping_row_groups
    monkeypatch.setattr(cleanup, "_overlapping_row_groups", lambda *args: seen.append(real(*args)) or seen[-1])
    _read(tmp, index, START + 60 * 250, START + 60 * 260)
    assert seen == [[2]], "ein Fenster in einer Gruppe liest nur diese"
    _read(tmp, index, START + 60 * 2000, START + 60 * 2010)
    assert seen[-1] == [], "ein Fenster nach allen Daten liest keine Gruppe"


def test_a_legacy_unsorted_archive_is_still_returned_in_order(env):
    tmp, index = env
    rows = _rows()
    shuffled = rows[:]
    random.Random(3).shuffle(shuffled)
    _write(tmp, shuffled, row_group_size=GROUP)
    a, b = START + 60 * 150, START + 60 * 700
    assert _read(tmp, index, a, b) == _expected(rows, a, b)


def test_a_file_without_statistics_is_read_completely_but_correctly(env, monkeypatch):
    tmp, index = env
    rows = _rows()
    _write(tmp, sorted(rows), row_group_size=GROUP, write_statistics=False)
    seen = []
    real = cleanup._overlapping_row_groups
    monkeypatch.setattr(cleanup, "_overlapping_row_groups", lambda *args: seen.append(real(*args)) or seen[-1])
    a, b = START + 60 * 250, START + 60 * 260
    assert _read(tmp, index, a, b) == _expected(rows, a, b)
    assert len(seen[0]) == pq.ParquetFile(tmp / "archive" / ENTITY / "2026-10.parquet").metadata.num_row_groups, \
        "ohne Angaben bleibt nur das Überspringen weg"


def test_the_max_rows_limit_still_counts_only_rows_in_the_window(env):
    tmp, index = env
    rows = _rows()
    _write(tmp, sorted(rows), row_group_size=GROUP)
    a, b = START + 60 * 250, START + 60 * 260
    assert len(_expected(rows, a, b)) <= 12
    assert len(list(cleanup.iter_raw_rows(tmp, index, ENTITY, a, b, TZ, now=NOW, max_rows=12))) == len(_expected(rows, a, b))
