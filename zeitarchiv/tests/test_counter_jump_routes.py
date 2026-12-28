"""Zählersprung ausgleichen auf Routenebene (counter_jump_routes.py) und seine Wirkung auf die übrigen Seiten."""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

import pytest

ENTITY = "sensor.pytest_sprung_route"
URL = f"/entities/{ENTITY}/counter-jump"
STEP = 300


@pytest.fixture
def jump(client):
    """Ein Zähler mit einem Sprung um 3.565 kWh vor 100 Minuten; liefert dessen Zeitpunkt."""
    from app import incidents
    from app.main import DATA_DIR, TZ, index
    from app.storage import entity_removal, hotbuffer

    first = float(int(time.time()) - 60 * STEP)
    index.get_or_create_entity(ENTITY, "sensor", "total_increasing", "kWh")
    index.set_config(ENTITY, custom_name="Hausanschluss", outlier_threshold="50", decimals="1")
    for i in range(60):
        value = 8274 + .5 * i + (3565 if i >= 40 else 0)
        hotbuffer.append(DATA_DIR, ENTITY, first + i * STEP, value, TZ)
        index.record_write(ENTITY, first + i * STEP, value)
    index.set_first_ts_and_add_rows(ENTITY, first, 0)
    incidents.refresh_entity(DATA_DIR, index, TZ, ENTITY, datetime.now(TZ))
    yield first + 40 * STEP
    entity_removal.delete_entity(DATA_DIR, index, ENTITY)
    index.set_setting("incidents_done", "[]")
    index.set_setting("incidents_snapshot", "")


def _consumption() -> float:
    """Verbrauch von gestern und heute über die Rechnung von /api/energy."""
    from app import energy_series
    from app.main import DATA_DIR, TZ, index
    from app.storage.query import QueryReadCache

    today = datetime.now(TZ).date()
    window = energy_series.parse_window("day", str(today - timedelta(days=1)), str(today + timedelta(days=1)), TZ)
    slots, _rollup = energy_series.slot_increments(
        DATA_DIR, index, ENTITY, TZ, window.bounds[0], window.bounds[-1], 900, datetime.now(TZ), QueryReadCache(),
    )
    return sum(slots.values())


def test_preview_balance_list_and_undo(client, jump) -> None:
    shown = client.get(URL, params={"ts": jump}).json()
    assert (shown["ts"], shown["previous_ts"], shown["jump"]) == (jump, jump - STEP, 3565.5)
    assert shown["labels"]["jump"] == "3.565,5 kWh"
    day = shown["periods"]["day"]
    assert day["before"] - day["after"] == pytest.approx(3565.5)
    assert set(day) == {"start", "before", "after", "before_label", "after_label"}
    assert client.get(f"{URL}s").json() == {"jumps": []}

    before = _consumption()
    answer = client.post(URL, json={"ts": jump, "consumed": 0.5, "jump": shown["jump"]})
    assert answer.status_code == 200, answer.text
    assert (answer.json()["ts"], answer.json()["offset"]) == (jump, 3565.0)
    assert _consumption() == pytest.approx(before - 3565)
    (listed,) = client.get(f"{URL}s", params={"start": jump - 10, "end": jump + 10}).json()["jumps"]
    assert (listed["row_ts"], listed["status"], listed["labels"]["offset"]) == (jump, "ok", "3.565,0 kWh")
    assert client.get(f"{URL}s", params={"start": jump + 10}).json() == {"jumps": []}

    assert client.post(f"{URL}/undo", json={"ts": jump}).status_code == 200
    assert _consumption() == pytest.approx(before)
    again = client.post(f"{URL}/undo", json={"ts": jump})
    assert (again.status_code, again.json()) == (409, {"error": "not_found"})


@pytest.mark.parametrize(("body", "status", "code"), [
    ({"consumed": -1}, 422, "invalid_consumption"),
    ({"consumed": 9999}, 422, "invalid_consumption"),
    ({"jump": 12.0}, 409, "changed"),
    ({"ts_offset": 7}, 409, "not_found"),
    ({"ts_offset": -40 * STEP}, 422, "no_previous"),
])
def test_refusals_change_nothing(client, jump, body, status, code) -> None:
    ts = jump + body.pop("ts_offset", 0)
    answer = client.post(URL, json={"ts": ts, **body})
    assert (answer.status_code, answer.json()) == (status, {"error": code})
    assert client.get(f"{URL}s").json() == {"jumps": []}


def test_until_balances_the_whole_rise_and_any_entry_undoes_it(client, jump) -> None:
    before = _consumption()
    until = jump + 2 * STEP
    shown = client.get(URL, params={"ts": jump, "until": until}).json()
    assert (shown["steps"], shown["jump"], shown["times"]["pause"]) == (3, 3566.5, False)
    answer = client.post(URL, json={"ts": jump, "until": until, "consumed": 1.5, "jump": shown["jump"]})
    assert answer.status_code == 200, answer.text
    assert (answer.json()["ts"], answer.json()["labels"]["offset"]) == (jump, "3.565,0 kWh")
    assert _consumption() == pytest.approx(before - 3565)
    page = client.post("/housekeeping/auffaellige-werte/ausgeglichen", data={"entity_id": ENTITY, "ts": jump}).text
    assert "Sprung ausgeglichen. 3.565,0 kWh zählen nicht mehr als Verbrauch." in page
    listed = client.get(f"{URL}s").json()["jumps"]
    assert len(listed) == 3
    assert client.post(f"{URL}/undo", json={"ts": listed[-1]["ts"]}).status_code == 200
    assert client.get(f"{URL}s").json() == {"jumps": []}
    assert _consumption() == pytest.approx(before)


def test_a_second_balance_and_unknown_entities_are_refused(client, jump) -> None:
    assert client.post(URL, json={"ts": jump}).status_code == 200
    answer = client.post(URL, json={"ts": jump})
    assert (answer.status_code, answer.json()) == (409, {"error": "already_balanced"})
    assert client.get(URL, params={"ts": jump}).status_code == 409
    for method, path in (("get", URL), ("get", f"{URL}s"), ("post", URL), ("post", f"{URL}/undo")):
        path = path.replace(ENTITY, "sensor.pytest_gibt_es_nicht")
        kwargs = {"params": {"ts": jump}} if method == "get" else {"json": {"ts": jump}}
        assert getattr(client, method)(path, **kwargs).status_code == 404


def test_the_pages_show_a_balanced_jump(client, jump) -> None:
    from app import incidents
    from app.main import TZ, index

    client.post(URL, json={"ts": jump, "consumed": 0.5})
    (done,) = [e for e in incidents.overview(index, datetime.now(TZ))["done"] if e["entity_id"] == ENTITY]
    page = client.get("/housekeeping/auffaellige-werte").text
    assert done["done"]["id"] in page
    detail = client.get("/housekeeping/auffaellige-werte/detail", params={"entity_id": ENTITY, "event": done["done"]["id"]})
    assert detail.status_code == 200
    for text in ("3.565,5\u00a0kWh</dt><dd>vorher", "0,5\u00a0kWh</dt><dd>jetzt", "Was beim Ausgleichen passiert", "Sprung ausgeglichen"):
        assert text in detail.text, text
    assert "data-jump-ts" not in detail.text
    for path in (f"/entities/{ENTITY}/cleanup", f"/entities/{ENTITY}/history", "/housekeeping/activity"):
        assert client.get(path).status_code == 200, path

    undone = client.post(
        "/housekeeping/auffaellige-werte/zurueck", data={"entity_id": ENTITY, "event": done["done"]["id"]},
    )
    assert "Zurückgenommen." in undone.text
    assert client.get(f"{URL}s").json() == {"jumps": []}


def _rows(client, **params) -> str:
    return client.get(f"/entities/{ENTITY}/rows", params={"range": "week", "page_size": 1000, **params}).text


def _row(page: str, ts: float) -> str:
    return next(row for row in re.findall(r"<tr class=.*?</tr>", page, re.S) if f'value="{ts}:' in row)


def test_the_dialog_times_name_the_day_only_when_it_differs(client, jump) -> None:
    from app import counter_jump_view
    from app.main import TZ

    times = client.get(URL, params={"ts": jump}).json()["times"]
    assert set(times) == {"day", "row", "previous", "pause", "periods"} and times["pause"] is False
    at = datetime(2026, 1, 7, 12, 0, tzinfo=TZ)
    start = {"day": {"start": at.replace(hour=0).timestamp()}}
    entry = {"row_ts": at.timestamp(), "end_ts": at.timestamp(), "steps": 1,
             "previous_ts": at.replace(hour=7).timestamp(), "periods": start}
    assert counter_jump_view.times(entry, TZ) == {
        "day": "07.01.2026", "row": "12:00", "previous": "07:00", "pause": True,
        "periods": {"day": "07.01.2026", "month": "Januar 2026", "year": "Jahr 2026"},
    }
    entry["previous_ts"] = at.replace(day=6, hour=23).timestamp()
    assert counter_jump_view.times(entry, TZ)["previous"] == "06.01.2026 23:00"


def test_cleanup_offers_the_balance_at_the_outlier_and_in_the_action_bar(client, jump) -> None:
    page = _rows(client)
    assert "data-jump-picked" in page
    row = _row(page, jump)
    assert "Ausreißer" in row and f'data-jump-ts="{jump}"' in row
    assert page.count("data-jump-ts=") == 1
    correct = _rows(client, mode="correct")
    assert "data-jump-picked" not in correct and "data-jump-ts" not in correct

    client.post(URL, json={"ts": jump})
    row = _row(_rows(client), jump)
    assert "Sprung ausgeglichen" in row and f'data-jump-undo="{jump}"' in row
    assert "Ausreißer" not in row and "data-jump-ts" not in row
    assert "data-jump-undo" not in _rows(client, mode="correct")


def test_the_balanced_row_does_not_depend_on_the_outlier_detection(client, jump) -> None:
    from app.main import index

    index.set_config(ENTITY, outlier_threshold="off")
    page = _rows(client)
    assert "data-jump-picked" in page and "data-jump-ts" not in page
    client.post(URL, json={"ts": jump})
    assert "Sprung ausgeglichen" in _row(_rows(client), jump)


def test_a_spike_is_an_outlier_without_the_balance_button(client, jump) -> None:
    from app.main import DATA_DIR, TZ, index
    from app.storage import hotbuffer

    last = jump + 19 * STEP + 60
    for ts, value in ((last, 11869.0), (last + 60, 30000.0), (last + 120, 11869.5)):
        hotbuffer.append(DATA_DIR, ENTITY, ts, value, TZ)
        index.record_write(ENTITY, ts, value)
    index.invalidate_finding_caches(ENTITY)
    row = _row(_rows(client), last + 60)
    assert "Ausreißer" in row and "data-jump-ts" not in row


def test_the_course_above_the_list_forgets_a_balanced_jump_too(client, jump) -> None:
    def outliers(filter_: str) -> int:
        return client.get(f"/entities/{ENTITY}/rows/course", params={"range": "week", "filter": filter_}).json()["outliers"]

    before = {name: outliers(name) for name in ("all", "outliers")}
    client.post(URL, json={"ts": jump})
    assert {name: outliers(name) for name in before} == {name: count - 1 for name, count in before.items()}


def test_an_outdated_balance_is_explained_and_can_be_removed(client, jump) -> None:
    client.post(URL, json={"ts": jump})
    value = client.get(f"{URL}s").json()["jumps"][0]["value"]
    changed = client.post(f"/entities/{ENTITY}/rows/correct", json={"ts": jump, "old_value": value, "new_value": 8294.0})
    assert changed.status_code == 200, changed.text
    page = _rows(client)
    assert "passt nicht mehr zu den Werten" in page and "Ausgleich entfernen" in page
    assert page.count(f'data-jump-undo="{jump}"') == 1
    assert client.post(f"{URL}/undo", json={"ts": jump}).status_code == 200
    assert "Ausgleich entfernen" not in _rows(client)


def test_entities_that_are_no_counters_show_nothing_of_it(client) -> None:
    from app.main import DATA_DIR, TZ, index
    from app.storage import entity_removal, hotbuffer

    entity_id, now = "sensor.pytest_sprung_messwert", float(int(time.time()) - 600)
    index.get_or_create_entity(entity_id, "sensor", "measurement", "W")
    hotbuffer.append(DATA_DIR, entity_id, now, 5.0, TZ)
    index.record_write(entity_id, now, 5.0)
    try:
        assert "data-jump" not in client.get(f"/entities/{entity_id}/rows").text
        assert "jump-dialog" not in client.get(f"/entities/{entity_id}/cleanup").text
        assert "jump-dialog" in client.get(f"/entities/{ENTITY}/cleanup").text or index.get_entity(ENTITY) is None
    finally:
        entity_removal.delete_entity(DATA_DIR, index, entity_id)


def test_the_open_case_offers_the_balance_and_moves_to_done(client, jump) -> None:
    from app import incidents
    from app.main import TZ, index

    (case,) = [e for e in incidents.overview(index, datetime.now(TZ))["open"] if e["entity_id"] == ENTITY]
    detail = client.get("/housekeeping/auffaellige-werte/detail", params={"entity_id": ENTITY, "event": case["id"]}).text
    assert f'data-jump-ts="{jump}"' in detail and f'data-entity="{ENTITY}"' in detail and 'data-name="Hausanschluss"' in detail
    assert "Was beim Ausgleichen passiert" in detail and "Zur Kenntnis genommen" in detail
    assert 'id="jump-dialog"' in client.get("/housekeeping/auffaellige-werte").text

    address = "/housekeeping/auffaellige-werte/ausgeglichen"
    assert "inzwischen geändert" in client.post(address, data={"entity_id": ENTITY, "ts": jump}).text
    entry = client.post(URL, json={"ts": jump, "consumed": 0.5}).json()
    page = client.post(address, data={"entity_id": ENTITY, "ts": entry["ts"]}).text
    assert "Sprung ausgeglichen. 3.565,0 kWh zählen nicht mehr als Verbrauch." in page
    assert re.search(r'hx-vals=\'[^\']*balanced-', page) and "data-open" in page
    assert client.post(address, data={"entity_id": "sensor.pytest_gibt_es_nicht", "ts": jump}).status_code == 404


def test_history_and_activity_name_the_balance(client, jump) -> None:
    client.post(URL, json={"ts": jump, "consumed": 0.5})
    client.post(f"{URL}/undo", json={"ts": jump})
    for filter_ in ("all", "correct"):
        page = client.get(f"/entities/{ENTITY}/history", params={"filter": filter_}).text
        assert "Zählersprung am" in page and "3.565,0 kWh zählen nicht mehr als Verbrauch" in page
        assert "Ausgleich des Zählersprungs am" in page and "3.565,0 kWh zählen wieder als Verbrauch" in page
        assert "jump_" not in page
    activity = client.get("/housekeeping/activity").text
    assert "Zählersprung ausgleichen" in activity and "Sprungausgleich zurücknehmen" in activity


def test_the_dialog_names_the_counter_even_with_hints_hidden() -> None:
    """Zähler und Datum sind Angaben, keine Hilfe: „Hinweistexte ausblenden“ darf sie nicht mitnehmen."""
    from _paths import TEMPLATES

    dialog = (TEMPLATES / "_counter_jump_dialog.html").read_text(encoding="utf-8")
    assert '<p class="hint hint-status" data-jump="about">' in dialog
