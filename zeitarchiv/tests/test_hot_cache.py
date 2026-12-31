"""Prozessweiter Lese-Cache der Hot-CSV (storage/hot_cache.py, Roadmap 1.100).

Maßstab ist immer das vollständige Lesen: window() muss genau das liefern, was cleanup.read_rows_with_extremes() +
Sortieren + Filtern liefert, egal wie die Datei zwischen zwei Zugriffen verändert wurde."""

from __future__ import annotations

import datetime as _dt
import math
import random
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.storage import cleanup, hotbuffer
from app.storage import hot_cache as hot_cache_mod
from app.storage.atomic import write_text_atomically
from app.storage.hot_cache import CompactHotRows, HotRowsCache
from app.storage.index import Index
from app.storage.query import query_raw_window

TZ = ZoneInfo("Europe/Berlin")
BASE = _dt.datetime(2026, 12, 4, tzinfo=TZ).timestamp()


@pytest.fixture
def csv(tmp_path: Path) -> Path:
    path = tmp_path / "hot.csv"
    path.write_text("", encoding="utf-8")
    return path


def _reference(path: Path, start: float, end: float, extremes: bool) -> list[tuple]:
    rows = sorted(cleanup.read_rows_with_extremes(path), key=cleanup._ts_and_value)
    rows = [r for r in rows if start <= r[0] < end]
    return rows if extremes else [(r[0], r[1]) for r in rows]


def _append(path: Path, lines: list[str]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write("".join(line + "\n" for line in lines))


def _check(cache: HotRowsCache, path: Path, windows: list[tuple[float, float]]) -> None:
    for start, end in windows:
        for extremes in (False, True):
            assert cache.window(path, start, end, extremes) == _reference(path, start, end, extremes), (start, end, extremes)


WINDOWS = [(BASE - 10, BASE + 10**7), (BASE + 100, BASE + 400), (BASE + 5, BASE + 6), (BASE + 10**6, BASE + 10**7)]


def test_it_matches_a_full_read_including_duplicates_and_out_of_order_rows(csv: Path) -> None:
    rng = random.Random(5)
    lines = [f"{BASE + rng.randint(0, 2000)},{rng.randint(0, 9)}.5" for _ in range(600)]
    lines += [f"{BASE + 50},1.5,id{i},,"for i in range(3)] + [f"{BASE + 60},2.0,ide,1.0,3.0"]
    _append(csv, lines)
    _check(HotRowsCache(), csv, WINDOWS)


def test_rows_with_min_and_max_keep_them_and_others_stay_none(csv: Path) -> None:
    _append(csv, [f"{BASE},1.0", f"{BASE + 1},2.0,,0.5,2.5", f"{BASE + 2},3.0"])
    cache = HotRowsCache()
    assert cache.window(csv, BASE, BASE + 10, True) == [(BASE, 1.0, None, None), (BASE + 1, 2.0, 0.5, 2.5), (BASE + 2, 3.0, None, None)]
    _check(cache, csv, WINDOWS)


def test_appended_rows_are_read_on_top_without_parsing_the_file_again(csv: Path, monkeypatch) -> None:
    _append(csv, [f"{BASE + i},{i}.0" for i in range(1000)])
    cache = HotRowsCache()
    _check(cache, csv, WINDOWS)
    parsed: list[int] = []
    original = hotbuffer.records_from_lines

    def counting(lines, path, corrupt=None):
        lines = list(lines)
        parsed.append(len(lines))
        return original(lines, path, corrupt)

    monkeypatch.setattr(hotbuffer, "records_from_lines", counting)
    _append(csv, [f"{BASE + 1000 + i},{i}.0" for i in range(5)])
    rows = cache.window(csv, BASE, BASE + 10**7, True)
    assert parsed == [5], "nur die neuen Zeilen werden gelesen"
    parsed.clear()
    assert cache.window(csv, BASE + 990, BASE + 1010, True) == rows[990:1005]
    assert parsed == [], "eine unveränderte Datei wird gar nicht gelesen"
    monkeypatch.setattr(hotbuffer, "records_from_lines", original)
    _check(cache, csv, WINDOWS + [(BASE + 990, BASE + 1010)])


def test_a_late_row_that_belongs_in_the_middle_is_sorted_in(csv: Path) -> None:
    _append(csv, [f"{BASE + i},{i}.0" for i in range(0, 100, 2)])
    cache = HotRowsCache()
    _check(cache, csv, WINDOWS)
    _append(csv, [f"{BASE + 11},99.0", f"{BASE + 11},1.0"])
    _check(cache, csv, WINDOWS)


def test_a_last_line_without_newline_is_read_like_before_and_completed_later(csv: Path) -> None:
    csv.write_text(f"{BASE},1.0\n{BASE + 1},2.0\n{BASE + 2},3.5", encoding="utf-8")
    cache = HotRowsCache()
    _check(cache, csv, WINDOWS)
    with csv.open("a", encoding="utf-8") as handle:
        handle.write("\n" + f"{BASE + 3},4.0\n")
    _check(cache, csv, WINDOWS)


def test_a_truncated_line_that_is_continued_is_read_correctly(csv: Path) -> None:
    csv.write_text(f"{BASE},1.0\n{BASE + 1},2", encoding="utf-8")
    cache = HotRowsCache()
    _check(cache, csv, WINDOWS)
    with csv.open("a", encoding="utf-8") as handle:
        handle.write(f".75\n{BASE + 2},3.0\n")
    _check(cache, csv, WINDOWS)


def test_a_corrupt_line_is_skipped_and_the_rest_is_read(csv: Path) -> None:
    _append(csv, [f"{BASE},1.0", "kaputt,zeile", f"{BASE + 1},2.0"])
    _check(HotRowsCache(), csv, WINDOWS)


def test_an_atomic_rewrite_with_other_content_is_noticed(csv: Path) -> None:
    _append(csv, [f"{BASE + i},{i}.0" for i in range(500)])
    cache = HotRowsCache()
    _check(cache, csv, WINDOWS)
    # Wie beim Bereinigen: Datei atomar mit anderem, auch LÄNGEREM Inhalt ersetzen.
    write_text_atomically(csv, "".join(f"{BASE + i},{i + 1}.0\n" for i in range(800)))
    _check(cache, csv, WINDOWS)


def test_a_rewrite_with_the_same_size_but_other_values_is_noticed(csv: Path) -> None:
    csv.write_text("".join(f"{BASE + i},{i % 10}.0\n" for i in range(300)), encoding="utf-8")
    cache = HotRowsCache()
    _check(cache, csv, WINDOWS)
    write_text_atomically(csv, "".join(f"{BASE + i},{(i + 1) % 10}.0\n" for i in range(300)))
    _check(cache, csv, WINDOWS)


def test_a_shorter_file_is_read_again_from_scratch(csv: Path) -> None:
    _append(csv, [f"{BASE + i},{i}.0" for i in range(500)])
    cache = HotRowsCache()
    _check(cache, csv, WINDOWS)
    csv.write_text("".join(f"{BASE + i},{i}.0\n" for i in range(100)), encoding="utf-8")
    _check(cache, csv, WINDOWS)


def test_a_missing_file_gives_no_rows_and_a_recreated_one_is_read(csv: Path) -> None:
    cache = HotRowsCache()
    _append(csv, [f"{BASE},1.0"])
    _check(cache, csv, WINDOWS)
    csv.unlink()
    assert cache.window(csv, BASE - 1, BASE + 10, False) == []
    assert cache.last_before(csv, BASE + 10) is None
    _append(csv, [f"{BASE + 5},7.0"])
    _check(cache, csv, WINDOWS)


def test_last_before_is_the_largest_pair_below_the_limit(csv: Path) -> None:
    _append(csv, [f"{BASE + 5},3.0", f"{BASE + 5},9.0", f"{BASE + 7},1.0", f"{BASE + 2},8.0"])
    cache = HotRowsCache()
    assert cache.last_before(csv, BASE + 6) == (BASE + 5, 9.0)
    assert cache.last_before(csv, BASE + 5) == (BASE + 2, 8.0), "ts == before_ts zählt nicht"
    assert cache.last_before(csv, BASE) is None
    csv.write_text(csv.read_text(encoding="utf-8") + f"{BASE + 5.5},4.0", encoding="utf-8")  # ohne Zeilenumbruch
    assert cache.last_before(csv, BASE + 6) == (BASE + 5.5, 4.0)


def test_nan_values_switch_the_cache_off_for_that_file(csv: Path) -> None:
    _append(csv, [f"{BASE},1.0", f"{BASE + 1},nan", f"{BASE + 2},3.0"])
    cache = HotRowsCache()
    assert cache.window(csv, BASE, BASE + 10, False) is None
    assert cache.last_before(csv, BASE + 10) is False


def test_the_row_budget_evicts_the_oldest_file_but_never_the_current_one(tmp_path: Path) -> None:
    cache = HotRowsCache(max_rows=250)
    paths = []
    for n in range(3):
        path = tmp_path / f"{n}.csv"
        _append(path, [f"{BASE + i},{i}.0" for i in range(200)])
        paths.append(path)
        _check(cache, path, WINDOWS)
    assert len(cache._entries) == 1 and paths[2] in cache._entries
    _check(cache, paths[0], WINDOWS)


def test_the_cache_stays_small_per_row(csv: Path) -> None:
    _append(csv, [f"{BASE + i},{i}.0" for i in range(1000)])
    cache = HotRowsCache()
    cache.window(csv, BASE, BASE + 10**6, False)
    entry = cache._entries[csv]
    assert entry.ts.itemsize * len(entry.ts) + entry.val.itemsize * len(entry.val) == 16 * 1000
    assert entry.lo is None


def test_the_window_query_gives_the_same_answer_with_and_without_the_shared_cache(tmp_path: Path, monkeypatch) -> None:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.t", "sensor", "measurement", "W")
    now = _dt.datetime.fromtimestamp(BASE + 5000, TZ)
    rng = random.Random(1)
    for i in range(400):
        hotbuffer.append(tmp_path, "sensor.t", BASE + i * 10, float(rng.randint(0, 50)), TZ)
    first = query_raw_window(tmp_path, index, "sensor.t", BASE + 500, BASE + 1500, TZ, now)
    hotbuffer.append(tmp_path, "sensor.t", BASE + 4000, 7.0, TZ)
    second = query_raw_window(tmp_path, index, "sensor.t", BASE + 500, BASE + 4100, TZ, now)
    monkeypatch.setattr(hot_cache_mod, "SHARED", HotRowsCache(max_rows=0))
    monkeypatch.setattr("app.storage.query.hot_cache.SHARED", HotRowsCache(max_rows=0))
    hot_cache_mod.SHARED.window = lambda *a, **k: None  # type: ignore[method-assign]
    hot_cache_mod.SHARED.last_before = lambda *a, **k: False  # type: ignore[method-assign]
    plain_first = query_raw_window(tmp_path, index, "sensor.t", BASE + 500, BASE + 1500, TZ, now)
    plain_second = query_raw_window(tmp_path, index, "sensor.t", BASE + 500, BASE + 4100, TZ, now)
    assert first == plain_first and second == plain_second
    assert not any(math.isnan(p["value"]) for p in second["points"])
    index.close()


@pytest.mark.parametrize("ordered", [True, False])
def test_the_compact_reader_matches_a_full_read(csv: Path, monkeypatch: pytest.MonkeyPatch, ordered: bool) -> None:
    monkeypatch.setattr(hot_cache_mod, "_COMPACT_CHUNK_ROWS", 7)
    rng = random.Random(8)
    rows = [(BASE + rng.randint(0, 2000), rng.randint(0, 9) + 0.5) for _ in range(600)]
    _append(csv, [f"{ts},{value}" for ts, value in (sorted(rows) if ordered else rows)])
    reader = CompactHotRows()
    for start, end in WINDOWS:
        assert list(reader.window(csv, start, end)) == _reference(csv, start, end, False)
    assert reader.window(csv, BASE, BASE + 10, True) is None  # Min/Max liest der bisherige Weg


def test_the_compact_reader_reads_the_file_once_and_copes_without_one(csv: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _append(csv, [f"{BASE},1.0", f"{BASE + 1},2.0"])
    reads: list[Path] = []
    original = hotbuffer.iter_records
    monkeypatch.setattr(hotbuffer, "iter_records", lambda path: reads.append(path) or original(path))
    reader = CompactHotRows()
    assert list(reader.window(csv, BASE, BASE + 10)) == list(reader.window(csv, BASE, BASE + 10))
    assert reads == [csv]
    assert list(reader.window(csv.with_name("fehlt.csv"), BASE, BASE + 10)) == []
