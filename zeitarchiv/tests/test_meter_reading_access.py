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


@pytest.fixture
def year(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Zwei Zähler mit Ständen an den Jahresenden, nur "sensor.netz" ist freigegeben."""
    from starlette.testclient import TestClient

    app, index, _state, now = _client(tmp_path, monkeypatch)
    token = read_access.generate(index)
    read_access.save(index, enabled=True, scope="include", entities=["sensor.strom"], exclude_presence=True)
    last = now.year - 1
    for entity_id in ("sensor.strom", "sensor.heimlich"):
        index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh", friendly_name=entity_id[7:])
        for at, value in (
            (datetime(last - 2, 12, 31, 23, 0, tzinfo=TZ), 100.0), (datetime(last - 1, 12, 31, 23, 0, tzinfo=TZ), 1100.0),
            (datetime(last, 12, 31, 23, 0, tzinfo=TZ), 2300.0),
        ):
            hotbuffer.append(tmp_path, entity_id, at.timestamp(), value, TZ)
            index.record_write(entity_id, at.timestamp(), value)
    page.save_config(index, {"meters": [{"entity_id": "sensor.strom", "number": "1EMH"}, {"entity_id": "sensor.heimlich"}]})
    with TestClient(app) as client:
        yield client, {"Authorization": f"Bearer {token}"}, last
    index.close()


def test_the_report_comes_as_numbers_and_as_text_for_an_email(year) -> None:
    client, headers, last = year

    answer = client.get("/api/v1/export/report", params={"period": "year"}, headers=headers)

    assert answer.status_code == 200 and answer.headers["X-Zeitarchiv-Api-Version"] == "1"
    body = answer.json()
    assert (body["from"], body["to"], body["running"]) == (f"{last}-01-01", f"{last}-12-31", False)
    [meter] = body["meters"]
    assert meter == {
        "entity_id": "sensor.strom", "name": "strom", "meter_number": "1EMH", "unit": "kWh", "start": 1100.0,
        "end": 2300.0, "gain": 1200.0, "prior": 1000.0, "change_percent": 20, "note": "",
    }
    assert body["text"].splitlines() == [
        f"Zählerbericht 01.01.{last} – 31.12.{last}",
        "",
        "strom (1EMH)",
        f"  Stand 31.12.{last - 1}: 1.100 kWh",
        f"  Stand 31.12.{last}: 2.300 kWh",
        "  Zuwachs: +1.200 kWh (Vorjahr: +1.000 kWh, ▲ +20 %)",
    ]
    assert "heimlich" not in answer.text


def test_the_report_takes_a_free_range_and_the_period_of_a_date(year) -> None:
    client, headers, last = year

    free = client.get("/api/v1/export/report", params={"from": f"{last}-01-01", "to": f"{last}-12-31"}, headers=headers)
    quarter = client.get("/api/v1/export/report", params={"period": "quarter", "date": f"{last}-02-15"}, headers=headers)
    default = client.get("/api/v1/export/report", headers=headers)

    assert free.json()["meters"][0]["gain"] == 1200.0
    assert (quarter.json()["from"], quarter.json()["to"]) == (f"{last}-01-01", f"{last}-03-31")
    assert default.json()["from"].endswith("-01")  # Vorgabe: der letzte abgeschlossene Monat


@pytest.mark.parametrize("params", [
    {"period": "week"}, {"from": "2025-01-01"}, {"from": "2025-02-01", "to": "2025-01-01"}, {"date": "kaputt"},
    {"date": "2999-01-01"}, {"from": "2025-01-01", "to": "2025-01-31", "period": "month"},
])
def test_the_report_rejects_unclear_periods_instead_of_guessing(year, params: dict) -> None:
    client, headers, _last = year

    answer = client.get("/api/v1/export/report", params=params, headers=headers)

    assert (answer.status_code, answer.json()["detail"]["code"]) == (400, "bad_parameter")


def test_the_report_needs_the_token_and_is_described(year) -> None:
    client, _headers, _last = year

    assert client.get("/api/v1/export/report").status_code == 401
    operation = client.get("/api/v1/export/openapi.json").json()["paths"]["/api/v1/export/report"]["get"]
    assert {param["name"] for param in operation["parameters"]} == {"period", "date", "from", "to"}


def test_the_report_text_follows_the_browser_language_when_the_caller_names_none(
        year, monkeypatch: pytest.MonkeyPatch) -> None:
    """Home Assistant schickt kein Accept-Language; bei „Automatisch“ zählt die zuletzt gesehene Browsersprache."""
    from app import i18n

    client, headers, last = year
    monkeypatch.setattr(i18n, "_last_seen", "en")

    text = client.get("/api/v1/export/report", params={"period": "year"}, headers=headers).json()["text"]

    assert text.startswith("Meter report ") and "Increase: +1,200 kWh" in text


def test_the_ai_says_when_no_listed_meter_is_shared(tmp_path: Path, meters: Index) -> None:
    out = ai_tools.get_meter_readings(_ai(tmp_path, meters, scope="include", entities=frozenset()))

    assert out["note"].startswith("No shared meters")
