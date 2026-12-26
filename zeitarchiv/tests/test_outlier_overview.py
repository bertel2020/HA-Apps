"""Housekeeping → Ausreißer: Beurteilung je Entität, Sammelaktionen „Empfehlung übernehmen“ und „Eigene Schwelle“.

Geändert wird nur die Schwelle der Ausreißer-Erkennung, nie Daten. Der Server berechnet die Empfehlung selbst; der Browser
schickt nur Entitäts-IDs (oder „alle“) und beim Rückgängig die vorherigen Stufen."""

from __future__ import annotations

import re
import time
from contextlib import contextmanager

import pytest

from app import data_quality
from app.storage.cleanup import OUTLIER_RULE_VERSION
from app.storage.coordinator import CoordinatorBusy, StorageCoordinator

NOISY = {"10": 900, "20": 900, "50": 900, "100": 0}
QUIET = {"10": 0, "20": 0, "50": 0, "100": 0}
LOUD = {"10": 900, "20": 800, "50": 700, "100": 600}
IDS = ("sensor.oo_test_eng", "sensor.oo_test_ruhig", "sensor.oo_test_laut", "sensor.oo_test_aus")


def _profile(index, entity_id, tiers, *, schwelle):
    index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")
    index.set_config(entity_id, outlier_threshold=schwelle)
    index.record_write(entity_id, time.time())
    if tiers is not None:
        index.set_cleanup_alltime_stats(
            entity_id, {"all": 5000}, schwelle, OUTLIER_RULE_VERSION, gap_threshold="r15", daily={},
            outlier_profile={"rule": OUTLIER_RULE_VERSION, "days": 60.0, "judged": 5000, "blind": 0, "tiers": tiers},
        )


@pytest.fixture()
def entities(client):
    from app.main import index

    _profile(index, IDS[0], NOISY, schwelle="20")
    _profile(index, IDS[1], QUIET, schwelle="50")
    _profile(index, IDS[2], LOUD, schwelle="50")
    _profile(index, IDS[3], None, schwelle="off")
    yield index
    for entity_id in IDS:
        index.set_config(entity_id, outlier_threshold="50")


@pytest.fixture()
def remeasured(monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr(data_quality, "request_remeasure", lambda idx, ids=None: calls.append(list(ids or [])) or len(ids or []))
    return calls


def _row(html: str, entity_id: str) -> str:
    start = html.index(f"entities/{entity_id}/config")
    return html[start:html.index("</tr>", start)]


def test_each_assessment_is_shown(client, entities) -> None:
    html = client.get("/housekeeping/ausreisser?status=all").text
    assert "Zu empfindlich" in _row(html, IDS[0]) and "50×" in _row(html, IDS[0])
    assert "Könnte feiner sein" in _row(html, IDS[1])
    assert "Nicht geeignet" in _row(html, IDS[2]) and "Bereinigung öffnen" in _row(html, IDS[2])
    assert "Ausgeschaltet" in _row(html, IDS[3])


def test_the_default_view_hides_switched_off_entities_but_the_chips_keep_them_reachable(client, entities) -> None:
    html = client.get("/housekeeping/ausreisser").text
    assert IDS[0] in html and IDS[3] not in html
    assert "Eingeschaltet" in html and 'aria-pressed="true"' in html
    assert IDS[3] in client.get("/housekeeping/ausreisser?status=disabled").text
    assert IDS[3] in client.get("/housekeeping/ausreisser?status=all").text
    assert IDS[3] not in client.get("/housekeeping/ausreisser?status=bogus").text


def test_the_default_view_says_so_when_every_entity_is_switched_off(client, entities) -> None:
    index = entities
    before = {e["entity_id"]: e["outlier_threshold"] for e in index.list_entities()}
    try:
        for entity_id in before:
            index.set_config(entity_id, outlier_threshold="off")
        html = client.get("/housekeeping/ausreisser").text
        assert "Bei keiner Entität ist die Erkennung eingeschaltet" in html
        assert "Eingeschaltet 0" in html and IDS[3] not in html
        assert IDS[3] in client.get("/housekeeping/ausreisser?status=all").text
    finally:
        for entity_id, old in before.items():
            index.set_config(entity_id, outlier_threshold=old)


def test_every_row_can_be_selected_and_says_whether_a_recommendation_differs(client, entities) -> None:
    html = client.get("/housekeeping/ausreisser?status=all").text
    for entity_id, differs in zip(IDS, ("1", "1", "0", "0")):
        assert f'value="{entity_id}" data-gc-check data-gc-rec="{differs}"' in html


def test_the_filter_keeps_only_the_chosen_assessment(client, entities) -> None:
    html = client.get("/housekeeping/ausreisser?status=unsuitable").text
    assert IDS[2] in html and IDS[0] not in html
    assert client.get("/housekeeping/ausreisser?status=bogus").status_code == 200


def test_state_and_switch_entities_are_not_listed(client, entities) -> None:
    entities.get_or_create_entity("binary_sensor.oo_test_schalter", "binary_sensor", "measurement", None)
    assert "oo_test_schalter" not in client.get("/housekeeping/ausreisser").text


def test_preview_names_old_and_new_and_writes_nothing(client, entities) -> None:
    r = client.post("/housekeeping/ausreisser/recommend/preview", data={"all": "1"})
    assert r.status_code == 200
    assert "1 &times; 20× &rarr; 100×" in r.text or "1 &times; 20× &rarr; 50×" in r.text
    assert entities.get_entity(IDS[0])["outlier_threshold"] == "20"


def test_apply_all_touches_every_visible_row_with_a_different_recommendation(client, entities, remeasured) -> None:
    r = client.post("/housekeeping/ausreisser/recommend/apply", data={"all": "1"})
    assert r.status_code == 200
    assert entities.get_entity(IDS[0])["outlier_threshold"] in ("50", "100")
    assert entities.get_entity(IDS[1])["outlier_threshold"] == "10"  # „könnte feiner sein“
    assert entities.get_entity(IDS[2])["outlier_threshold"] == "50"  # nicht geeignet: keine Empfehlung
    assert remeasured == [[IDS[0], IDS[1]]]
    assert f'value="{IDS[0]}|20"' in r.text  # Rückgängig trägt die alte Stufe


def test_a_selection_only_applies_where_the_recommendation_differs(client, entities, remeasured) -> None:
    r = client.post("/housekeeping/ausreisser/recommend/apply", data={"entity_id": [IDS[2], IDS[3]]})
    assert "Nichts zu ändern." in r.text
    assert entities.get_entity(IDS[2])["outlier_threshold"] == "50" and remeasured == []


def test_undo_restores_the_previous_threshold(client, entities, remeasured) -> None:
    client.post("/housekeeping/ausreisser/recommend/apply", data={"all": "1"})
    r = client.post("/housekeeping/ausreisser/undo", data={"undo": f"{IDS[0]}|20"})
    assert entities.get_entity(IDS[0])["outlier_threshold"] == "20"
    assert "1 Änderung(en) zurückgenommen" in r.text


@pytest.mark.parametrize("value", ["bogus|x", f"{IDS[0]}|7", "sensor.gibt_es_nicht|20", "ohne-trenner"])
def test_undo_ignores_invalid_values(client, entities, remeasured, value) -> None:
    client.post("/housekeeping/ausreisser/undo", data={"undo": value})
    assert entities.get_entity(IDS[0])["outlier_threshold"] == "20" and remeasured == []


# --- Konfigurationsseite -------------------------------------------------------


def _config(client, entity_id):
    return client.get(f"/entities/{entity_id}/config").text


def test_config_page_offers_the_recommendation_only_when_too_sensitive(client, entities) -> None:
    html = _config(client, IDS[0])
    assert "Zu empfindlich" in html and "Empfehlung übernehmen" in html
    assert '{&#34;outlier_threshold&#34;: &#34;50&#34;}' in html or '{&#34;outlier_threshold&#34;: &#34;100&#34;}' in html
    quiet = _config(client, IDS[1])
    assert "Könnte feiner sein" in quiet and '{&#34;outlier_threshold&#34;' not in quiet


def test_config_page_explains_unsuitable_and_unmeasured(client, entities) -> None:
    assert "Nicht geeignet" in _config(client, IDS[2])
    off = _config(client, IDS[3])
    field = off[off.index('id="outlier-threshold-btn"'):]
    assert OFF_HINT in field and "<strong>Empfehlung:</strong>" not in field[:field.index(OFF_HINT)]


# --- Eigene Schwelle -----------------------------------------------------------

OFF_HINT = "Solange die Erkennung aus ist, gibt es keine Empfehlung. Üblich ist 50×."
NEW_FINDINGS = "Danach kann einmal eine größere Zahl neuer Befunde gemeldet werden."


def test_the_bar_offers_every_step_with_50_preselected(client, entities) -> None:
    html = client.get("/housekeeping/ausreisser?status=disabled").text
    assert "Eigene Schwelle" in html and '<option value="50" selected>' in html
    for value in ("10", "20", "100", "off"):
        assert f'<option value="{value}">' in html
    assert OFF_HINT in _row(html, IDS[3])


def test_switched_off_entities_can_be_switched_on_together_and_undone(client, entities, remeasured) -> None:
    data = {"threshold": "50", "status": "disabled", "entity_id": [IDS[3]]}
    preview = client.post("/housekeeping/ausreisser/preview", data=data).text
    assert "1 &times; Aus &rarr; 50×" in preview and NEW_FINDINGS in preview
    assert entities.get_entity(IDS[3])["outlier_threshold"] == "off" and remeasured == []
    applied = client.post("/housekeeping/ausreisser/apply", data=data).text
    assert entities.get_entity(IDS[3])["outlier_threshold"] == "50" and remeasured == [[IDS[3]]]
    assert f'value="{IDS[3]}|off"' in applied
    client.post("/housekeeping/ausreisser/undo", data={"undo": f"{IDS[3]}|off"})
    assert entities.get_entity(IDS[3])["outlier_threshold"] == "off"


def test_set_for_all_follows_the_filter_and_skips_equal_steps(client, entities, remeasured) -> None:
    client.post("/housekeeping/ausreisser/apply", data={"threshold": "50", "all": "1", "status": "enabled"})
    assert entities.get_entity(IDS[0])["outlier_threshold"] == "50"
    assert entities.get_entity(IDS[3])["outlier_threshold"] == "off"
    assert IDS[1] not in remeasured[0] and IDS[2] not in remeasured[0]


def _confirm_form(html: str) -> dict[str, list[str]]:
    """Felder und Ziel des Popups, so wie der Browser sie beim Klick auf „Übernehmen“ sendet."""
    form = html[html.index('<form id="oo-confirm-form">'):html.index("</dialog>")]
    data: dict[str, list[str]] = {}
    for name, value in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', form):
        data.setdefault(name, []).append(value)
    data["url"] = re.findall(r'hx-post="([^"]*)"', form)
    return data


def test_the_popup_applies_exactly_what_it_showed_even_if_the_filter_moved_on(client, entities, remeasured) -> None:
    preview = client.post("/housekeeping/ausreisser/preview", data={"threshold": "100", "all": "1", "status": "too_sensitive"}).text
    sent = _confirm_form(preview)
    assert sent.pop("url") == ["/housekeeping/ausreisser/apply"]
    assert sent["threshold"] == ["100"] and sent["entity_id"] == [IDS[0]] and "all" not in sent
    _profile(entities, IDS[0], QUIET, schwelle="20")  # inzwischen neu gemessen: nicht mehr „zu empfindlich“
    client.post("/housekeeping/ausreisser/apply", data=sent)
    assert entities.get_entity(IDS[0])["outlier_threshold"] == "100"


def test_the_recommendation_popup_leads_to_the_recommendation_route(client, entities) -> None:
    sent = _confirm_form(client.post("/housekeeping/ausreisser/recommend/preview", data={"all": "1"}).text)
    assert sent["url"] == ["/housekeeping/ausreisser/recommend/apply"] and "threshold" not in sent
    assert sent["entity_id"] == [IDS[0], IDS[1]]


def test_all_switched_off_entities_can_be_switched_on_and_undo_keeps_the_filter(client, entities, remeasured) -> None:
    entities.set_config(IDS[2], outlier_threshold="off")
    applied = client.post("/housekeeping/ausreisser/apply", data={"threshold": "50", "all": "1", "status": "disabled"}).text
    assert {entities.get_entity(i)["outlier_threshold"] for i in IDS[2:]} == {"50"}
    assert "2 Entitäten auf 50× gesetzt." in applied
    assert '<input type="hidden" name="status" value="disabled">' in applied[:applied.index("Rückgängig")]
    undone = client.post("/housekeeping/ausreisser/undo", data={"status": "disabled", "undo": [f"{i}|off" for i in IDS[2:]]}).text
    assert IDS[2] in undone and IDS[3] in undone and IDS[0] not in undone


def test_recommendations_with_the_same_target_are_still_called_recommendations(client, entities, remeasured) -> None:
    _profile(entities, IDS[1], NOISY, schwelle="10")
    html = client.post("/housekeeping/ausreisser/recommend/apply", data={"all": "1"}).text
    assert "2 Empfehlungen übernommen." in html


def test_a_backup_lets_the_bulk_action_wait_only_once(client, entities, remeasured, monkeypatch) -> None:
    waits: list[float] = []

    @contextmanager
    def busy(_self, entity_id, timeout=None):
        waits.append(timeout)
        raise CoordinatorBusy(entity_id)
        yield

    monkeypatch.setattr(StorageCoordinator, "entity", busy)
    html = client.post("/housekeeping/ausreisser/apply", data={"threshold": "100", "entity_id": list(IDS)}).text
    assert waits[0] > 0 and waits[1:] == [0, 0, 0]
    assert "4 Entität(en) waren gerade gesperrt" in html and remeasured == []


def test_the_note_about_new_findings_only_appears_when_switching_on(client, entities) -> None:
    for data in ({"threshold": "100", "entity_id": [IDS[0]]}, {"threshold": "off", "entity_id": [IDS[0]]}):
        html = client.post("/housekeeping/ausreisser/preview", data=data).text
        assert "Schwelle setzen" in html and NEW_FINDINGS not in html


@pytest.mark.parametrize("value", [None, "", "7", "bogus"])
def test_an_unknown_step_is_rejected(client, entities, remeasured, value) -> None:
    data = {"entity_id": [IDS[0]]} | ({} if value is None else {"threshold": value})
    for action in ("preview", "apply"):
        assert client.post(f"/housekeeping/ausreisser/{action}", data=data).status_code == 400
    assert entities.get_entity(IDS[0])["outlier_threshold"] == "20" and remeasured == []


def test_switches_and_unknown_entities_are_ignored(client, entities, remeasured) -> None:
    entities.get_or_create_entity("binary_sensor.oo_test_schalter", "binary_sensor", "measurement", None)
    before = entities.get_entity("binary_sensor.oo_test_schalter")["outlier_threshold"]
    r = client.post("/housekeeping/ausreisser/apply", data={
        "threshold": "10", "status": "all", "entity_id": ["binary_sensor.oo_test_schalter", "sensor.gibt_es_nicht"]})
    assert "Nichts zu ändern." in r.text and remeasured == []
    assert entities.get_entity("binary_sensor.oo_test_schalter")["outlier_threshold"] == before
