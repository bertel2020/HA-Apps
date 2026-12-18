"""/api/query-multi mit freiem Rohwert-Fenster (from_ts/to_ts, Roadmap 1.100): Zoom auf der Chart-Seite lädt für den
gezeigten Ausschnitt nach. Aufbau wie test_switch_count_query_multi.py: echter Index, Werte über hotbuffer.append(),
feste Uhr, Router in einer eigenen FastAPI-App."""

from __future__ import annotations

import datetime as _dt
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app import api_routes
from app.limits import MAX_RAW_WINDOW_SECONDS
from app.storage import hotbuffer
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.ingestion import IngestionService

TZ = ZoneInfo("Europe/Berlin")
NOW = _dt.datetime(2024, 3, 15, 12, 0, 0, tzinfo=TZ)
ENTITY = "sensor.temperatur"


def _ts(hour: float) -> float:
    return _dt.datetime(2024, 3, 15, tzinfo=TZ).timestamp() + hour * 3600


class _FixedClock(_dt.datetime):
    @classmethod
    def now(cls, tz=None):  # type: ignore[override]
        return NOW.astimezone(tz) if tz else NOW


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "measurement", "°C")
    # Alle 10 Minuten ein Wert von 00:00 bis 11:50; der Wert ist die Minute des Tages geteilt durch zehn.
    for i in range(72):
        hotbuffer.append(tmp_path, ENTITY, _ts(i / 6), float(i), TZ)
        index.record_write(ENTITY, _ts(i / 6))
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


def _get(client, a: float, b: float, extra: str = "&raw=true", entity: str = ENTITY):
    return client.get(f"/api/query-multi?entity_ids={entity}&from_ts={a}&to_ts={b}{extra}")


def test_the_window_returns_exactly_the_raw_values_in_it(client) -> None:
    response = _get(client, _ts(2), _ts(3))
    assert response.status_code == 200
    series = response.json()["series"][0]
    assert [p["ts"] for p in series["points"]] == [_ts(2 + k / 6) for k in range(6)]
    assert [p["value"] for p in series["points"]] == [12.0, 13.0, 14.0, 15.0, 16.0, 17.0]
    assert series["raw_count"] == 6 and series["thinned"] is False
    assert series["window_start"] == _ts(2) and series["window_end"] == _ts(3)


def test_the_value_before_the_window_is_held_at_its_start(client) -> None:
    series = _get(client, _ts(2) + 300, _ts(3)).json()["series"][0]
    first = series["points"][0]
    assert first["held"] is True and first["ts"] == _ts(2) + 300 and first["value"] == 12.0
    assert series["raw_count"] == 5, "der Haltepunkt zählt nicht als Rohwert"


def test_the_window_end_is_capped_at_now_but_the_requested_end_is_kept(client) -> None:
    series = _get(client, _ts(11), _ts(14)).json()["series"][0]
    assert series["window_end"] == NOW.timestamp()
    assert series["points"][-1]["ts"] == _ts(11 + 5 / 6)


def test_a_window_without_data_is_empty_but_still_valid(client) -> None:
    series = _get(client, _ts(20), _ts(21)).json()["series"][0]
    assert series["points"] == [] or all(p.get("held") for p in series["points"])
    assert series["raw_count"] == 0


def test_an_unknown_entity_gives_an_empty_entry_with_the_window_fields(client) -> None:
    series = _get(client, _ts(2), _ts(3), entity="sensor.gibt_es_nicht").json()["series"][0]
    assert series["points"] == [] and series["window_start"] == _ts(2)


def test_without_a_window_raw_still_covers_the_whole_period(client) -> None:
    series = client.get(f"/api/query-multi?entity_ids={ENTITY}&range=day&raw=true").json()["series"][0]
    assert len(series["points"]) == 72
    assert "raw_count" not in series, "ohne freies Fenster bleibt die Antwort unverändert"


@pytest.mark.parametrize("query, reason", [
    ("from_ts=1000&raw=true", "nur der Beginn"),
    ("to_ts=1000&raw=true", "nur das Ende"),
    ("from_ts=nan&to_ts=1000&raw=true", "nicht endlich"),
    ("from_ts=1000&to_ts=inf&raw=true", "nicht endlich"),
    ("from_ts=1000&to_ts=2000", "ohne Rohwerte"),
    ("from_ts=1000&to_ts=2000&raw=true&compare=true", "mit Vergleich"),
    ("from_ts=1000&to_ts=2000&raw=true&heatmap=true", "mit Heatmap"),
    ("from_ts=1000&to_ts=1000.5&raw=true", "zu kurz"),
    (f"from_ts=1000&to_ts={1000 + MAX_RAW_WINDOW_SECONDS + 1}&raw=true", "zu lang"),
    ("from_ts=2000&to_ts=1000&raw=true", "Ende vor Beginn"),
])
def test_invalid_windows_are_rejected_with_400(client, query: str, reason: str) -> None:
    response = client.get(f"/api/query-multi?entity_ids={ENTITY}&{query}")
    assert response.status_code == 400, reason


def test_the_longest_allowed_window_is_accepted(client) -> None:
    assert _get(client, _ts(0), _ts(0) + MAX_RAW_WINDOW_SECONDS).status_code == 200
