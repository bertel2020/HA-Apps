"""Statistik-Seite: Speicheraufschlüsselung aus dem Cache, Verlauf je Tag ausgedünnt."""

from __future__ import annotations

from datetime import datetime


def test_storage_breakdown_reads_rollup_and_hot_from_the_cache(monkeypatch) -> None:
    import app.main as main

    monkeypatch.setattr(main._background, "cached_rollup_hot_sizes", lambda: (1234, 56))
    walked = []
    real_dir_size = main.dir_size
    monkeypatch.setattr(main, "dir_size", lambda path: walked.append(path.name) or real_dir_size(path))
    rows = {row["key"]: row["bytes"] for row in main._storage_breakdown({"total_size_bytes": 99})}
    assert (rows["archive"], rows["rollup"], rows["hot"]) == (99, 1234, 56)
    assert "rollup" not in walked and "hot" not in walked


def test_cache_is_filled_once_before_the_first_scheduler_run(monkeypatch, tmp_path) -> None:
    import app.background as background

    service = background.BackgroundService.__new__(background.BackgroundService)
    service.data_dir = tmp_path
    (tmp_path / "rollup").mkdir()
    (tmp_path / "rollup" / "a.parquet").write_bytes(b"x" * 10)
    service.rollup_size_cached = service.hot_size_cached = service.rollup_hot_size_cached = 0
    service._rollup_hot_size_last_refresh = 0.0
    assert service.cached_rollup_hot_sizes() == (10, 0)
    (tmp_path / "rollup" / "b.parquet").write_bytes(b"x" * 10)
    assert service.cached_rollup_hot_sizes() == (10, 0)  # danach nur noch der stündliche Lauf


def test_last_snapshot_per_day_keeps_the_newest_point() -> None:
    from app.growth_history import last_snapshot_per_day
    from app.main import TZ

    def ts(day, hour):
        return datetime(2026, 12, day, hour, tzinfo=TZ).timestamp()

    snapshots = [{"ts": ts(day, hour)} for day in (3, 4, 5) for hour in (0, 12, 23)]
    snapshots.append({"ts": ts(5, 23) + 600})
    thinned = last_snapshot_per_day(snapshots, TZ)
    assert [s["ts"] for s in thinned] == [ts(3, 23), ts(4, 23), ts(5, 23) + 600]


def test_only_year_and_all_are_thinned() -> None:
    from app.growth_history import DAILY_RANGES, RANGE_SINCE_SECONDS

    assert DAILY_RANGES == {"year", "all"}
    assert DAILY_RANGES <= set(RANGE_SINCE_SECONDS)
