"""Housekeeping → Datenqualität → Zu prüfen: Liste, Einzelansicht und Aktionen auf Routenebene (incident_routes.py)."""

from __future__ import annotations

import html as html_lib
import json
import re
import time

import pytest

ENTITY = "sensor.pytest_auffaellig"
SECOND = "sensor.pytest_auffaellig_zwei"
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


def _event_id(page: str, entity: str = ENTITY) -> str:
    item = page[page.index(f'data-entity="{entity}"'):]
    return re.search(r'data-event="([^"]+)"', item)[1]


def _post(client, path: str, event: str, **data) -> str:
    response = client.post(f"{PAGE}/{path}", data={"entity_id": ENTITY, "event": event, **data})
    assert response.status_code == 200, response.text
    return response.text


def _vals(page: str, path: str) -> dict:
    """Die hx-vals des Knopfs, der ``path`` aufruft."""
    return json.loads(html_lib.unescape(re.search(re.escape(f'{PAGE}{path}"') + r"[^>]*?hx-vals='([^']+)'", page)[1]))


@pytest.fixture
def two_outages(client, outage):
    """Dazu ein zweiter Zähler mit einem Aussetzer aus drei Werten."""
    from datetime import datetime

    from app import incidents
    from app.main import DATA_DIR, TZ, index
    from app.storage import hotbuffer

    values = [*(100 + .5 * i for i in range(20)), 0, 0, 0, *(112 + .5 * i for i in range(7))]
    first = time.time() - len(values) * 300
    index.get_or_create_entity(SECOND, "sensor", "total_increasing", "kWh")
    for i, value in enumerate(values):
        hotbuffer.append(DATA_DIR, SECOND, first + i * 300, float(value), TZ)
        index.record_write(SECOND, first + i * 300, float(value))
    incidents.refresh_entity(DATA_DIR, index, TZ, SECOND, datetime.now(TZ))
    yield index
    index.clear_entity_data(SECOND)
    index.set_counter_decreases(SECOND, "report")
    for path in {hotbuffer.hot_path(DATA_DIR, SECOND, ts, TZ) for ts in (first, time.time())}:
        path.unlink(missing_ok=True)


def _marked(index) -> tuple[int, int]:
    return tuple(sum(index.get_deleted_counts(e, 0, time.time()).values()) for e in (ENTITY, SECOND))


def test_all_wrong_values_can_be_marked_together_and_undone_together(client, two_outages) -> None:
    page = client.get(PAGE).text
    assert "2 Ereignisse mit zusammen 5 sicher falschen Werten." in page
    assert 'data-confirm-template="#inc-bulk-confirm"' in page
    done = client.post(f"{PAGE}/aktion", data=_vals(page, "/aktion"))
    assert done.status_code == 200 and "5 Werte markiert." in done.text
    assert _marked(two_outages) == (2, 3)
    assert "sicher falschen Werten" not in done.text
    back = client.post(f"{PAGE}/zurueck", data=_vals(done.text, "/zurueck")).text
    assert _marked(two_outages) == (0, 0) and "sicher falschen Werten" in back


def test_the_bulk_action_marks_only_the_events_that_were_shown(client, two_outages) -> None:
    """Ein inzwischen geändertes Ereignis bleibt liegen, die übrigen werden markiert, und die Meldung sagt es."""
    [_first, second] = sorted(json.loads(_vals(client.get(PAGE).text, "/aktion")["events"]))
    done = client.post(f"{PAGE}/aktion", data={"events": json.dumps([[ENTITY, "dropout-1-1-2"], second]), "action": "mark"}).text
    assert _marked(two_outages) == (0, 3)
    assert "3 Werte markiert. 1 Ereignis blieb unverändert." in done


def test_a_single_event_has_no_bulk_action(client, outage) -> None:
    assert "inc-bulk" not in client.get(PAGE).text


def test_only_marking_works_for_several_events(client, two_outages) -> None:
    events = _vals(client.get(PAGE).text, "/aktion")["events"]
    for data in ({"events": events, "action": "keep"}, {"events": "kein json", "action": "mark"}, {"events": "[1]", "action": "mark"}):
        assert client.post(f"{PAGE}/aktion", data=data).status_code == 400
    assert _marked(two_outages) == (0, 0)


def test_the_tab_opens_with_the_open_events_and_takes_a_filter(client, outage) -> None:
    page = client.get(PAGE).text
    assert 'class="chip active" data-filter="open"' in page and 'data-filter="done"' not in page
    fine = client.get(PAGE, params={"filter": "fine"}).text
    assert 'class="chip active" data-filter="fine"' in fine
    assert re.search(rf'data-entity="{ENTITY}" data-event="[^"]+" hidden', fine)
    assert 'class="chip active" data-filter="open"' in client.get(PAGE, params={"filter": "quatsch"}).text


def test_both_tabs_carry_the_same_heading_and_link_to_each_other(client, outage) -> None:
    for url, current in ((PAGE, PAGE), ("/housekeeping/datenqualitaet", "/housekeeping/datenqualitaet")):
        page = client.get(url).text
        tabs = page[page.index('class="entity-tabs"'):]
        tabs = tabs[:tabs.index("</nav>")]
        assert PAGE in tabs and "/housekeeping/datenqualitaet" in tabs
        assert re.search(re.escape(current) + r'" aria-current="page"', tabs)


def test_counters_with_allowed_decreases_are_listed_and_can_be_reported_again(client, two_outages) -> None:
    two_outages.set_counter_decreases(SECOND, "allow")
    page = client.get(PAGE).text
    assert "Zähler mit erlaubten Rückgängen" in page and f"entities/{SECOND}/config" in page
    again = client.post(f"{PAGE}/melden", data={"entity_id": SECOND})
    assert again.status_code == 200 and "werden wieder gemeldet" in again.text
    assert two_outages.get_entity(SECOND)["counter_decreases"] == "report"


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
    assert 'data-filter="done"' in done
    assert "2 Werte markiert" in done and "Rückgängig" in done
    assert sum(outage.get_deleted_counts(ENTITY, 0, time.time()).values()) == 2
    assert 'id="inc-open-count" hx-swap-oob="true"' in done  # die Zahl am Reiter zieht mit
    back = client.post(f"{PAGE}/zurueck", data=_vals(done, "/zurueck")).text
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


def test_housekeeping_shows_three_numbers_that_lead_to_the_matching_filter(client, outage) -> None:
    page = client.get("/housekeeping").text
    for kind in ("bad", "ask", "fine"):
        assert f'href="{PAGE}?filter={kind}"' in page
    assert 'href="/housekeeping/datenqualitaet"' in page and "Gesamte Historie" in page
    assert "auffaellige-werte" not in page[page.index('class="settings-nav"'):page.index("</nav>", page.index('class="settings-nav"'))]
    assert 'id="zaehlerrueckgaenge"' not in page


def test_the_period_stands_beside_the_filters(client, outage) -> None:
    """Der Zeitraum stand nur im Hinweistext; ohne ihn wirkt die Liste wie die ganze Historie."""
    from app import incidents

    page = client.get(PAGE).text
    filters = page[page.index('class="inc-filters"'):page.index("</div>", page.index('class="inc-filters"'))]
    assert f"Letzte {incidents.WINDOW_DAYS} Tage" in filters


def test_a_longer_period_is_measured_first_and_then_shown(client, two_outages) -> None:
    page = client.get(f"{PAGE}?days=365").text
    assert '<option value="365" selected' in page
    assert "inc-measure" in page and "inc-item" not in page and "inc-bulk" not in page

    for _attempt in range(200):
        response = client.post(f"{PAGE}/messen", data={"days": 365})
        assert response.status_code == 200
        if response.headers.get("HX-Retarget"):
            break
    assert response.headers["HX-Retarget"] == "#incidents" and response.headers["HX-Reswap"] == "innerHTML"
    assert f'data-entity="{ENTITY}"' in response.text and "inc-measure" not in response.text
    # Die Aktionen bleiben im gewählten Zeitraum
    result = _post(client, "aktion", _event_id(response.text), action="mark", days=365)
    assert '<option value="365" selected' in result and "markiert." in result


def test_an_unknown_period_falls_back_to_30_days(client, outage) -> None:
    for days in ("7", "abc", "99999"):
        assert '<option value="30" selected' in client.get(PAGE, params={"days": days}).text


def test_the_collective_action_names_archived_months(client, two_outages, monkeypatch) -> None:
    from app import incidents

    text = "Einige Monate sind schon archiviert"
    monkeypatch.setattr(incidents, "archived", lambda _event, _now, _tz: False)
    assert text not in client.get(PAGE).text
    monkeypatch.setattr(incidents, "archived", lambda _event, _now, _tz: True)
    assert text in client.get(PAGE).text
