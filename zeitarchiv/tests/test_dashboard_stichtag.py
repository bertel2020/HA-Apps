"""Stichtag der Zeitraum-Navigation eines Dashboards (chart_period.stichtag_window())."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI, HTTPException
from starlette.testclient import TestClient

from app import api_routes
from app.chart_period import stichtag_or_400, stichtag_window
from app.storage import hotbuffer, query, rotate
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.ingestion import IngestionService

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 10, 21, 14, 20, tzinfo=TZ)  # Mittwoch


def test_ohne_oder_mit_heutigem_stichtag_bleibt_alles_wie_es_ist():
    assert stichtag_window("month", False, None, NOW) == (NOW, 0)
    assert stichtag_window("month", False, date(2026, 10, 21), NOW) == (NOW, 0)
    assert stichtag_window("day", True, date(2026, 10, 22), NOW) == (NOW, 0)


@pytest.mark.parametrize(("range_key", "stichtag", "shift"), [
    ("day", date(2026, 10, 20), -1),
    ("day", date(2025, 10, 21), -365),
    # Kalenderwochen: Montag 19.10. ist dieselbe Woche, Sonntag 18.10. die davor.
    ("week", date(2026, 10, 19), 0),
    ("week", date(2026, 10, 18), -1),
    ("month", date(2026, 10, 1), 0),
    ("month", date(2025, 12, 31), -10),
    ("year", date(2025, 10, 21), -1),
    ("decade", date(2019, 12, 31), -1),
    ("hour", date(2026, 10, 20), -26),  # Mittag des Vortags
])
def test_kalendarische_zeitraeume_bekommen_die_periode_die_den_stichtag_enthaelt(range_key, stichtag, shift):
    assert stichtag_window(range_key, False, stichtag, NOW) == (NOW, shift)


def test_rollierende_fenster_enden_am_ende_des_stichtags():
    jetzt, versatz = stichtag_window("week", True, date(2025, 3, 30), NOW)
    assert versatz == 0
    assert jetzt == datetime(2025, 3, 31, 0, 0, tzinfo=TZ)


def test_stichtag_wird_streng_geprueft():
    assert stichtag_or_400(None) is None
    assert stichtag_or_400("2025-10-21") == date(2025, 10, 21)
    with pytest.raises(HTTPException):
        stichtag_or_400("21.10.2025")


@pytest.fixture(scope="module")
def archiv(tmp_path_factory):
    """Stundenwerte über gut drei Monate, die abgeschlossenen Monate wie im Betrieb ins Archiv rotiert."""
    data_dir = tmp_path_factory.mktemp("stichtag")
    index = Index(data_dir / "index.sqlite")
    jetzt = datetime.now(TZ)
    monat = jetzt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    for _ in range(3):
        monat = (monat - timedelta(days=1)).replace(day=1)
    for entity_id, state_class, unit in (("sensor.temp", "measurement", "°C"), ("sensor.kwh", "total_increasing", "kWh")):
        index.get_or_create_entity(entity_id, "sensor", state_class, unit)
    ts, stand = monat.timestamp(), 0.0
    while ts < jetzt.timestamp():
        stand += 0.5
        for entity_id, value in (("sensor.temp", ts / 86400 % 30), ("sensor.kwh", stand)):
            rotate.rotate_if_needed(data_dir, entity_id, ts, index, TZ)
            hotbuffer.append(data_dir, entity_id, ts, value, TZ)
            index.record_write(entity_id, ts)
        ts += 3600
    coordinator = StorageCoordinator()
    deps = api_routes.ApiDependencies(
        data_dir=data_dir, index=index, tz=TZ, coordinator=coordinator,
        ingestion=IngestionService(data_dir, index, TZ, coordinator), api_token=lambda: "t", app_version="0",
        collect_notices=lambda: [], latest_backup=lambda: None,
    )
    app = FastAPI()
    app.include_router(api_routes.create_api_router(deps, api_routes.ApiState()))
    # Mitte des Monats: weder der Stichtag noch das Ende seines Tages berühren den nächsten.
    stichtag = (monat + timedelta(days=45)).replace(day=14).date()
    return SimpleNamespace(client=TestClient(app), at=stichtag.isoformat(), index=index, data_dir=data_dir)


@pytest.mark.parametrize(("range_key", "tage"), [("day", 1), ("week", 7), ("month", 30)])
@pytest.mark.parametrize("raw", [False, True])
def test_rollierend_mit_stichtag_im_archivierten_monat_zeigt_das_ganze_fenster(archiv, range_key, tage, raw):
    antwort = archiv.client.get("/api/query-multi", params={
        "entity_ids": "sensor.temp", "range": range_key, "continuous": True, "at": archiv.at, "raw": raw,
    }).json()
    punkte = [p for p in antwort["series"][0]["points"] if not p.get("held")]
    assert antwort["window_end"] - antwort["window_start"] == pytest.approx(tage * 86400, abs=3600)
    # Der letzte Wert liegt am Ende des Fensters, nicht am Anfang des Monats; dazwischen fehlt nichts.
    assert punkte[-1]["ts"] >= antwort["window_end"] - 86400
    assert punkte[0]["ts"] <= antwort["window_start"] + 86400
    if raw:
        assert len(punkte) == pytest.approx(tage * 24, abs=1)


def test_rollierender_zaehler_mit_stichtag_summiert_den_ganzen_tag(archiv):
    antwort = archiv.client.get("/api/query-multi", params={
        "entity_ids": "sensor.kwh", "range": "day", "continuous": True, "at": archiv.at,
    }).json()
    assert sum(p["value"] or 0 for p in antwort["series"][0]["points"]) == pytest.approx(12, abs=0.6)


def test_rollierender_vergleich_mit_stichtag_zeigt_die_vorperiode(archiv):
    reihe = archiv.client.get("/api/query-multi", params={
        "entity_ids": "sensor.kwh", "range": "week", "continuous": True, "at": archiv.at, "compare": True,
    }).json()["series"][0]
    assert sum(p["value"] or 0 for p in reihe["compare_points"]) == pytest.approx(84, abs=0.6)


@pytest.mark.parametrize(("range_key", "continuous"), [("week", True), ("month", True), ("month", False)])
def test_werte_kachel_mit_stichtag_nennt_den_stand_am_ende_des_fensters(archiv, range_key, continuous):
    antwort = archiv.client.get("/api/entity-stats", params={
        "entity_ids": "sensor.temp", "range": range_key, "continuous": continuous, "at": archiv.at, "stats": True,
    }).json()
    assert antwort["series"][0]["last_ts"] == pytest.approx(antwort["window_end"], abs=3601)


def test_seit_wann_ein_zustand_gilt_wird_auch_im_archivierten_monat_gefunden(tmp_path):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("binary_sensor.tuer", "binary_sensor", None, None)
    jetzt = datetime(2026, 10, 21, 12, tzinfo=TZ)
    offen = datetime(2026, 8, 10, 8, tzinfo=TZ)
    for zeit, wert in ((datetime(2026, 8, 1, 8, tzinfo=TZ), 0.0), (offen, 1.0), (datetime(2026, 8, 20, 8, tzinfo=TZ), 0.0), (jetzt - timedelta(days=1), 1.0)):
        rotate.rotate_if_needed(tmp_path, "binary_sensor.tuer", zeit.timestamp(), index, TZ)
        hotbuffer.append(tmp_path, "binary_sensor.tuer", zeit.timestamp(), wert, TZ)
        index.record_write("binary_sensor.tuer", zeit.timestamp())
    ende = datetime(2026, 8, 15, tzinfo=TZ)
    seit = query.state_since(tmp_path, index, "binary_sensor.tuer", TZ, jetzt, ende)
    assert seit == pytest.approx((ende - offen).total_seconds()) or seit == offen.timestamp()
