"""Seite Housekeeping → Auffällige Werte: Liste, Einzelansicht und Aktionen auf Routenebene (incident_routes.py)."""

from __future__ import annotations

import html as html_lib
import json
import re
import time

import pytest

ENTITY = "sensor.pytest_auffaellig"
PAGE = "/housekeeping/auffaellige-werte"


@pytest.fixture
def outage(client):
    """Ein Zähler, der zweimal hintereinander 0 meldete und dann weiterzählte."""
    from app.main import DATA_DIR, TZ, index
    from app.storage import hotbuffer

    values = [*(4310 + .5 * i for i in range(20)), 0, 0, *(4321 + .5 * i for i in range(7))]
    first = time.time() - len(values) * 300
    index.get_or_create_entity(ENTITY, "sensor", "total_increasing", "kWh")
    index.set_config(ENTITY, custom_name="Hausanschluss <Bezug>", outlier_threshold="50")
    for i, value in enumerate(values):
        hotbuffer.append(DATA_DIR, ENTITY, first + i * 300, float(value), TZ)
        index.record_write(ENTITY, first + i * 300, float(value))
    from datetime import datetime

    from app import incidents
    incidents.refresh_entity(DATA_DIR, index, TZ, ENTITY, datetime.now(TZ))
    yield index
    index.clear_entity_data(ENTITY)
    for path in {hotbuffer.hot_path(DATA_DIR, ENTITY, ts, TZ) for ts in (first, time.time())}:
        path.unlink(missing_ok=True)
    index.set_setting("incidents_done", "[]")
    index.set_setting("incidents_snapshot", "")


def _event_id(page: str) -> str:
    item = page[page.index(f'data-entity="{ENTITY}"'):]
    return re.search(r'data-event="([^"]+)"', item)[1]


def _post(client, path: str, event: str, **data) -> str:
    response = client.post(f"{PAGE}/{path}", data={"entity_id": ENTITY, "event": event, **data})
    assert response.status_code == 200, response.text
    return response.text


def test_the_page_names_the_event_in_plain_words(client, outage) -> None:
    page = client.get(PAGE).text
    assert "Aussetzer: 2 Werte auf 0" in page
    assert "Hausanschluss &lt;Bezug&gt;" in page and "Hausanschluss <Bezug>" not in page
    assert 'data-kind="bad"' in page


def test_the_detail_carries_chart_effect_and_the_mark_button(client, outage) -> None:
    event = _event_id(client.get(PAGE).text)
    detail = client.get(f"{PAGE}/detail", params={"entity_id": ENTITY, "event": event})
    assert detail.status_code == 200
    assert "2 falsche Werte markieren" in detail.text and "Werte sind echt" in detail.text
    chart = json.loads(html_lib.unescape(re.search(r'data-chart="([^"]+)"', detail.text)[1]))
    assert [p["role"] for p in chart["points"]].count("bad") == 2
    assert "richtig, nicht markieren" in detail.text  # der Folgewert in der Werteliste


def test_marking_and_undoing_from_the_page(client, outage) -> None:
    event = _event_id(client.get(PAGE).text)
    done = _post(client, "aktion", event, action="mark")
    assert "2 Werte markiert" in done and "Rückgängig" in done
    assert sum(outage.get_deleted_counts(ENTITY, 0, time.time()).values()) == 2
    back = _post(client, "zurueck", _event_id(done))
    assert "Aussetzer: 2 Werte auf 0" in back and 'data-kind="bad"' in back


def test_a_stale_event_changes_nothing_and_says_so(client, outage) -> None:
    text = _post(client, "aktion", "dropout-1-1-2", action="mark")
    assert "inzwischen geändert" in text
    assert outage.get_deleted_counts(ENTITY, 0, time.time()) == {}


def test_unknown_input_is_rejected(client, outage) -> None:
    assert client.post(f"{PAGE}/aktion", data={"entity_id": ENTITY, "event": "x", "action": "weg"}).status_code == 400
    assert client.post(f"{PAGE}/aktion", data={"entity_id": "sensor.gibt_es_nicht", "event": "x", "action": "mark"}).status_code == 404
    gone = client.get(f"{PAGE}/detail", params={"entity_id": ENTITY, "event": "weg"})
    assert gone.status_code == 200 and "inzwischen geändert" in gone.text


def test_housekeeping_links_to_the_page(client, outage) -> None:
    page = client.get("/housekeeping").text
    assert f'href="{PAGE}"' in page
    assert 'id="auffaellige-werte"' in page and "housekeeping#auffaellige-werte" in page
