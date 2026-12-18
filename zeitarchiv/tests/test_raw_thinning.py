"""Ausdünnen der Rohwerte auf die Chartbreite (Roadmap 1.100): thin_for_pixels() und das freie Fenster mit px."""

from __future__ import annotations

import datetime as _dt
import math
import random
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app import api_routes
from app.storage import hotbuffer
from app.storage import thin as thin_mod
from app.storage.cleanup import ResultLimitExceeded
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.ingestion import IngestionService
from app.storage.thin import POINTS_PER_PIXEL, thin_for_pixels

TZ = ZoneInfo("Europe/Berlin")
NOW = _dt.datetime(2024, 3, 15, 12, 0, 0, tzinfo=TZ)
ENTITY = "sensor.dicht"


def test_few_rows_come_back_unchanged() -> None:
    rows = [(float(i), float(i % 7)) for i in range(100)]
    points, thinned = thin_for_pixels(rows, 0.0, 100.0, 50)
    assert points == rows and thinned is False


def test_many_rows_are_thinned_to_at_most_four_per_column() -> None:
    rng = random.Random(7)
    rows = [(i * 0.1, rng.uniform(-50, 50)) for i in range(20_000)]
    points, thinned = thin_for_pixels(rows, 0.0, 2000.0, 100)
    assert thinned is True
    assert len(points) <= POINTS_PER_PIXEL * 100
    assert len(points) < len(rows) / 10


def test_every_kept_point_is_a_real_raw_value() -> None:
    rng = random.Random(3)
    rows = [(i * 0.5, round(rng.uniform(0, 1000), 3)) for i in range(10_000)]
    points, _ = thin_for_pixels(rows, 0.0, 5000.0, 80)
    assert set(points) <= set(rows)


def test_first_last_minimum_and_maximum_survive_and_time_stays_ascending() -> None:
    rng = random.Random(11)
    rows = [(i * 0.5, rng.uniform(0, 1000)) for i in range(10_000)]
    points, _ = thin_for_pixels(rows, 0.0, 5000.0, 80)
    assert points[0] == rows[0] and points[-1] == rows[-1]
    assert max(v for _, v in points) == max(v for _, v in rows)
    assert min(v for _, v in points) == min(v for _, v in rows)
    stamps = [t for t, _ in points]
    assert stamps == sorted(stamps)


def test_duplicate_timestamps_keep_the_order_of_the_stream() -> None:
    rows = [(float(i // 5), float(i)) for i in range(5000)]
    points, thinned = thin_for_pixels(rows, 0.0, 1000.0, 50)
    assert thinned is True
    values = [v for _, v in points]
    assert values == sorted(values), "die Reihenfolge des Stroms bleibt erhalten"


def test_values_on_column_borders_and_at_the_end_land_in_a_column() -> None:
    rows = [(i * 1.0, float(i)) for i in range(1000)]
    points, _ = thin_for_pixels(rows, 0.0, 1000.0, 50)
    assert points[-1] == rows[-1]
    # Eine Zeile genau auf dem Ende (nicht im Fenster, aber vom Aufrufer nie geliefert) darf nicht abstürzen.
    thin_for_pixels(rows + [(1000.0, 1.0)], 0.0, 1000.0, 50)


def test_non_finite_values_do_not_count_for_minimum_and_maximum() -> None:
    rows = [(float(i), float("nan") if i % 3 == 0 else float(i % 10)) for i in range(5000)]
    points, thinned = thin_for_pixels(rows, 0.0, 5000.0, 50)
    assert thinned is True
    finite = [v for _, v in points if math.isfinite(v)]
    assert max(finite) == 9.0 and min(finite) == 0.0


def test_px_is_clamped() -> None:
    assert thin_mod.clamp_px(1) == thin_mod.PX_MIN and thin_mod.clamp_px(10**6) == thin_mod.PX_MAX


def _ts(hour: float) -> float:
    return _dt.datetime(2024, 3, 15, tzinfo=TZ).timestamp() + hour * 3600


class _FixedClock(_dt.datetime):
    @classmethod
    def now(cls, tz=None):  # type: ignore[override]
        return NOW.astimezone(tz) if tz else NOW


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "measurement", "W")
    index.get_or_create_entity("sensor.zustand", "sensor", None, None)
    # 3 Stunden im Sekundentakt = 10.800 Werte.
    for i in range(10_800):
        hotbuffer.append(tmp_path, ENTITY, _ts(0) + i, float((i * 37) % 500), TZ)
    index.record_write(ENTITY, _ts(3))
    coordinator = StorageCoordinator()
    deps = api_routes.ApiDependencies(
        data_dir=tmp_path, index=index, tz=TZ, coordinator=coordinator,
        ingestion=IngestionService(tmp_path, index, TZ, coordinator), api_token=lambda: "test-token",
        app_version="0.0.0-test", collect_notices=lambda: [], latest_backup=lambda: None,
    )
    app = FastAPI()
    app.include_router(api_routes.create_api_router(deps, api_routes.ApiState()))
    monkeypatch.setattr(api_routes, "datetime", _FixedClock)
    with TestClient(app) as test_client:
        yield test_client
    index.close()


def _get(client, extra: str):
    return client.get(f"/api/query-multi?entity_ids={ENTITY}&from_ts={_ts(0)}&to_ts={_ts(3)}&raw=true{extra}")


def test_with_px_a_dense_window_is_thinned_and_flagged(client) -> None:
    series = _get(client, "&px=100").json()["series"][0]
    assert series["thinned"] is True and series["limit_exceeded"] is False
    assert len(series["points"]) <= POINTS_PER_PIXEL * 100


def test_a_window_below_the_threshold_is_not_thinned(client) -> None:
    response = client.get(f"/api/query-multi?entity_ids={ENTITY}&from_ts={_ts(0)}&to_ts={_ts(0) + 100}&raw=true&px=100")
    series = response.json()["series"][0]
    assert series["thinned"] is False and len(series["points"]) == 100


def test_without_px_the_old_limit_still_applies(client, monkeypatch) -> None:
    # main.py macht aus ResultLimitExceeded ein 413; die Test-App hat den Handler nicht, der Fehler kommt also durch.
    monkeypatch.setattr("app.storage.query.MAX_RAW_QUERY_POINTS", 5000)
    with pytest.raises(ResultLimitExceeded):
        _get(client, "")


def test_with_px_the_scan_limit_marks_only_that_series(client, monkeypatch) -> None:
    monkeypatch.setattr("app.storage.query.MAX_RAW_SCAN_ROWS", 5000)
    response = _get(client, "&px=100")
    assert response.status_code == 200
    series = response.json()["series"][0]
    assert series["limit_exceeded"] is True and series["points"] == []


def test_states_are_never_thinned(client, tmp_path) -> None:
    from app.storage.query import query_raw_window
    index = Index(tmp_path / "other.sqlite")
    index.get_or_create_entity("sensor.s", "sensor", None, None)
    entity = index.get_entity("sensor.s")
    assert entity is not None
    result = query_raw_window(tmp_path, index, "sensor.s", _ts(0), _ts(1), TZ, NOW, px=50)
    assert result["thinned"] is False
    index.close()
