"""Zählerstände für Skripte (Export-API) und für die KI (ROADMAP 1.110), dazu der Tipp."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from test_export_api import TZ, _client, _ts

from app import ai_settings, ai_tools, read_access, tips
from app import meter_reading_page as page
from app.storage import hotbuffer
from app.storage.index import Index


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from starlette.testclient import TestClient

    app, index, _state, now = _client(tmp_path, monkeypatch)
    token = read_access.generate(index)
    read_access.save(index, enabled=True, scope="include", entities=["sensor.netz"], exclude_presence=True)
    index.get_or_create_entity("sensor.wasser", "sensor", "total_increasing", "m³")
    page.save_config(index, {"meters": [{"entity_id": "sensor.netz", "number": "1EMH"}, {"entity_id": "sensor.wasser"}]})
    with TestClient(app) as client:
        yield client, index, {"Authorization": f"Bearer {token}"}, now
    index.close()


def test_readings_give_the_listed_meters_the_token_may_see(api) -> None:
    client, _index, headers, now = api

    answer = client.get("/api/v1/export/readings", headers=headers)

    assert answer.status_code == 200
    assert answer.headers["X-Zeitarchiv-Api-Version"] == "1"
    body = answer.json()
    [meter] = body["meters"]
    assert (meter["entity_id"], meter["meter_number"], meter["unit"]) == ("sensor.netz", "1EMH", "kWh")
    assert meter["value"] >= 1000.0 and meter["ts"] <= body["at_ts"] and meter["time"].startswith(str(now.year))
    assert body["time_zone"] == "Europe/Berlin"


def test_readings_at_a_time_take_the_last_value_up_to_it(api) -> None:
    client, _index, headers, now = api
    first = now.timestamp() - 6 * 3600

    body = client.get("/api/v1/export/readings", params={"at": int(first)}, headers=headers).json()
    before = client.get("/api/v1/export/readings", params={"at": int(first) - 60}, headers=headers).json()

    assert body["meters"][0]["value"] == 1000.0 and body["meters"][0]["ts"] == first
    assert (before["meters"][0]["value"], before["meters"][0]["ts"]) == (None, None)


def test_readings_by_date_mean_the_end_of_that_day(api) -> None:
    client, _index, headers, now = api
    yesterday = (now.date() - timedelta(days=1)).isoformat()

    body = client.get("/api/v1/export/readings", params={"date": yesterday}, headers=headers).json()

    assert body["at_ts"] == _ts(now.year, now.month, now.day)


@pytest.mark.parametrize(("params", "status", "code"), [
    ({"date": "31.12."}, 400, "bad_parameter"),
    ({"date": "2999-01-01"}, 400, "bad_parameter"),
    ({"date": "2026-01-01", "at": "1"}, 400, "bad_parameter"),
    ({"entity_ids": "sensor.geheim"}, 404, "unknown_entity"),
    ({"entity_ids": "sensor.gibtsnicht"}, 404, "unknown_entity"),
])
def test_readings_reject_what_the_token_may_not_ask(api, params: dict, status: int, code: str) -> None:
    client, _index, headers, _now = api

    answer = client.get("/api/v1/export/readings", params=params, headers=headers)

    assert (answer.status_code, answer.json()["detail"]["code"]) == (status, code)


def test_readings_need_the_token_and_are_described(api) -> None:
    client, _index, headers, _now = api

    assert client.get("/api/v1/export/readings").status_code == 401
    spec = client.get("/api/v1/export/openapi.json").json()
    operation = spec["paths"]["/api/v1/export/readings"]["get"]
    assert {param["name"] for param in operation["parameters"]} == {"entity_ids", "date", "at"}


def _ai(tmp_path: Path, index: Index, **access) -> ai_tools.AiToolContext:
    return ai_tools.AiToolContext(
        data_dir=tmp_path, index=index, tz=TZ, language="de", access=ai_settings.AiAccess(enabled=True, **access))


@pytest.fixture
def meters(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    for entity_id, unit in (("sensor.strom", "kWh"), ("sensor.gas", "m³")):
        index.get_or_create_entity(entity_id, "sensor", "total_increasing", unit)
        for at, value in ((datetime(2025, 12, 31, 23, 0, tzinfo=TZ), 100.0), (datetime(2026, 3, 1, tzinfo=TZ), 150.0)):
            hotbuffer.append(tmp_path, entity_id, at.timestamp(), value, TZ)
            index.record_write(entity_id, at.timestamp(), value)
    page.save_config(index, {"meters": [{"entity_id": "sensor.strom", "number": "1EMH"}, {"entity_id": "sensor.gas"}]})
    yield index
    index.close()


def test_the_ai_gets_the_listed_readings_of_a_day(tmp_path: Path, meters: Index) -> None:
    out = ai_tools.get_meter_readings(_ai(tmp_path, meters), date(2025, 12, 31).isoformat())

    assert out["date"] == "2025-12-31"
    assert [(m["entity_id"], m["meter_number"], m["value"], m["unit"]) for m in out["meters"]] == [
        ("sensor.strom", "1EMH", 100.0, "kWh"), ("sensor.gas", "", 100.0, "m³")]
    assert out["meters"][0]["measured"].startswith("2025-12-31T23:00")


def test_the_ai_never_learns_about_meters_that_are_not_shared(tmp_path: Path, meters: Index) -> None:
    ctx = _ai(tmp_path, meters, scope="include", entities=frozenset({"sensor.strom"}))

    listed = ai_tools.get_meter_readings(ctx)
    asked = ai_tools.get_meter_readings(ctx, None, ["sensor.gas", "sensor.weg"])

    assert [m["entity_id"] for m in listed["meters"]] == ["sensor.strom"]
    assert [m["error"] for m in asked["meters"]] == ["entity_not_found", "entity_not_found"]


def test_the_ai_says_when_there_is_no_list_and_refuses_bad_days(tmp_path: Path, meters: Index) -> None:
    page.save_config(meters, {})

    assert "entity_ids" in ai_tools.get_meter_readings(_ai(tmp_path, meters))["note"]
    for bad in ("31.12.2025", "2999-01-01"):
        with pytest.raises(ai_tools.AiToolError):
            ai_tools.get_meter_readings(_ai(tmp_path, meters), bad)


def test_the_tool_is_offered_as_an_entity_tool(tmp_path: Path, meters: Index) -> None:
    assert "get_meter_readings" in ai_tools.ENTITY_TOOLS
    names = [tool["name"] for tool in ai_tools.tool_config(_ai(tmp_path, meters))]
    assert "zeitarchiv_get_meter_readings" in names


def test_a_tip_points_to_the_meter_readings() -> None:
    [tip] = [tip for tip in tips.TIPS if tip["slug"] == "zaehlerstaende"]
    assert tip["link"] == "/zaehlerstaende"
