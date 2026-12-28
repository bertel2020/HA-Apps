"""Housekeeping → Lücken-Erkennung: Übersicht je Entität und Sammelaktion „Schwelle setzen“.

Geändert wird nur die Einstellung der Lücken-Erkennung, nie Daten. Der Server prüft die Schwelle gegen die Stufen und
liest die Entitäten selbst; was der Browser schickt, sind nur Entitäts-IDs (oder „alle“) und beim Rückgängig die
vorherigen Stufen."""

from __future__ import annotations

import re
from contextlib import contextmanager

import pytest

from app import data_quality
from app.storage.coordinator import CoordinatorBusy, StorageCoordinator
from app.storage.index import gap_method


@pytest.fixture()
def entities(client):
    from app.main import index

    ids = ("sensor.go_test_a", "sensor.go_test_b", "sensor.go_test_c")
    for entity_id in ids:
        index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")
        index.set_config(entity_id, resolution="raw", gap_threshold="15", value_filter="off")
    index.set_config(ids[2], value_filter="decimals")
    yield index, ids
    for entity_id in ids:
        index.set_config(entity_id, resolution="raw", gap_threshold="15", value_filter="off")


@pytest.fixture()
def remeasured(monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr(data_quality, "request_remeasure", lambda idx, ids=None: calls.append(list(ids or [])) or len(ids or []))
    return calls


def test_the_section_is_in_the_page_and_in_the_navigation(client, entities) -> None:
    html = client.get("/housekeeping").text
    assert 'id="luecken-erkennung"' in html and "housekeeping#luecken-erkennung" in html
    assert "sensor.go_test_a" in html
    assert 'class="page page-wide"' in html


def test_the_table_shows_method_threshold_and_measured_gaps(client, entities) -> None:
    index, _ids = entities
    index.set_cleanup_alltime_stats("sensor.go_test_a", {"gaps": 7, "all": 100}, "off", 1, gap_threshold="15", gap_profile={"tiers": {"1": 0}})
    html = client.get("/housekeeping/luecken-erkennung").text
    row_a = html[html.index("sensor.go_test_a"):]
    row_a = row_a[:row_a.index("</tr>")]
    assert "Gespeicherte Werte" in row_a and "15 Minuten" in row_a and ">7<" in row_a
    row_c = html[html.index('value="sensor.go_test_c"'):]
    row_c = row_c[:row_c.index("</tr>")]
    assert "Empfangene Werte" in row_c and "noch nicht begonnen" in row_c and ">–<" in row_c
    assert gap_method(index.get_entity("sensor.go_test_c")) == "receive"


def test_the_most_gaps_come_first(client, entities) -> None:
    index, _ids = entities
    index.set_cleanup_alltime_stats("sensor.go_test_b", {"gaps": 500, "all": 1000}, "off", 1, gap_threshold="15", gap_profile={"tiers": {"1": 0}})
    html = client.get("/housekeeping/luecken-erkennung").text
    assert html.index("sensor.go_test_b") < html.index("sensor.go_test_a")


def test_the_default_view_hides_switched_off_entities_and_bulk_actions_follow_it(client, entities) -> None:
    index, _ids = entities
    index.set_config("sensor.go_test_b", gap_threshold="off")
    html = client.get("/housekeeping/luecken-erkennung").text
    assert 'sensor.go_test_a' in html and "sensor.go_test_b" not in html and "Eingeschaltet" in html
    assert "sensor.go_test_b" in client.get("/housekeeping/luecken-erkennung?status=all").text
    # „Auf alle setzen“ ohne Filter im Formular betrifft nur die sichtbaren, eingeschalteten Entitäten.
    preview = client.post("/housekeeping/luecken-erkennung/preview", data={"threshold": "30", "all": "1"}).text
    assert "sensor.go_test_a" in preview and "sensor.go_test_b" not in preview


def test_switched_off_entities_are_sorted_behind_the_ones_that_fit() -> None:
    from app import gap_recommendation as gr

    assert gr.STATUS_RANK[gr.STATUS_OK] < gr.STATUS_RANK[gr.STATUS_DISABLED] < gr.STATUS_RANK[gr.STATUS_INSUFFICIENT]


def test_state_entities_are_not_listed(client, entities) -> None:
    index, _ids = entities
    assert index.get_or_create_entity("sensor.go_test_text", "sensor", None, None, state=True) == "state"
    html = client.get("/housekeeping/luecken-erkennung").text
    assert "sensor.go_test_a" in html and "sensor.go_test_text" not in html


def test_preview_groups_by_old_threshold_and_writes_nothing(client, entities) -> None:
    index, _ids = entities
    index.set_config("sensor.go_test_b", gap_threshold="60")
    r = client.post("/housekeeping/luecken-erkennung/preview",
                    data={"threshold": "360", "entity_id": ["sensor.go_test_a", "sensor.go_test_b"]})
    assert r.status_code == 200
    assert "1 &times; von 15 Minuten" in r.text and "1 &times; von 1 Stunde" in r.text
    assert "6 Stunden" in r.text
    assert index.get_entity("sensor.go_test_a")["gap_threshold"] == "15"


def test_preview_skips_entities_that_already_have_the_threshold(client, entities) -> None:
    r = client.post("/housekeeping/luecken-erkennung/preview", data={"threshold": "15", "entity_id": ["sensor.go_test_a"]})
    assert "Nichts zu ändern." in r.text


def test_apply_sets_the_threshold_and_requests_the_remeasurement(client, entities, remeasured) -> None:
    index, _ids = entities
    r = client.post("/housekeeping/luecken-erkennung/apply", data={"threshold": "60", "entity_id": ["sensor.go_test_a"]})
    assert r.status_code == 200
    assert index.get_entity("sensor.go_test_a")["gap_threshold"] == "60"
    assert index.get_entity("sensor.go_test_b")["gap_threshold"] == "15"
    assert "Lücken-Erkennung von 15 Minuten auf 1 Stunde gesetzt" in r.text
    assert "Die Lücken werden neu gemessen." in r.text
    assert 'value="sensor.go_test_a|15"' in r.text
    assert remeasured == [["sensor.go_test_a"]]


def test_apply_can_switch_the_detection_off(client, entities, remeasured) -> None:
    index, _ids = entities
    client.post("/housekeeping/luecken-erkennung/apply", data={"threshold": "off", "entity_id": ["sensor.go_test_b"]})
    assert index.get_entity("sensor.go_test_b")["gap_threshold"] == "off"


def test_apply_rejects_an_unknown_threshold(client, entities, remeasured) -> None:
    for value in ("2", "abc", ""):
        r = client.post("/housekeeping/luecken-erkennung/apply", data={"threshold": value, "entity_id": ["sensor.go_test_a"]})
        assert r.status_code == 400
    assert client.post("/housekeeping/luecken-erkennung/apply", data={"entity_id": ["sensor.go_test_a"]}).status_code == 400
    assert remeasured == []


def test_apply_ignores_ids_that_are_not_listed(client, entities, remeasured) -> None:
    r = client.post("/housekeeping/luecken-erkennung/apply", data={"threshold": "60", "entity_id": ["sensor.gibt_es_nicht"]})
    assert "Nichts zu ändern." in r.text
    assert remeasured == []


def test_undo_restores_the_previous_steps_and_remeasures(client, entities, remeasured) -> None:
    index, _ids = entities
    client.post("/housekeeping/luecken-erkennung/apply", data={"threshold": "60", "entity_id": ["sensor.go_test_a", "sensor.go_test_b"]})
    r = client.post("/housekeeping/luecken-erkennung/undo", data={"undo": ["sensor.go_test_a|15", "sensor.go_test_b|15"]})
    assert "2 Änderung(en) zurückgenommen" in r.text
    assert index.get_entity("sensor.go_test_a")["gap_threshold"] == "15"
    assert remeasured[-1] == ["sensor.go_test_a", "sensor.go_test_b"]


def test_undo_rejects_unknown_steps_and_entities(client, entities, remeasured) -> None:
    index, _ids = entities
    r = client.post("/housekeeping/luecken-erkennung/undo",
                    data={"undo": ["sensor.go_test_a|bogus", "sensor.gibt_es_nicht|15", "kaputt"]})
    assert "0 Änderung(en) zurückgenommen" in r.text
    assert index.get_entity("sensor.go_test_a")["gap_threshold"] == "15"
    assert remeasured == []


# --- Empfehlung -------------------------------------------------------------------------------------------------

import time  # noqa: E402


@pytest.fixture()
def profiled(client, entities):
    """a: gespeicherte Werte, Profil mit 150 Pausen je 30 Tage über 15 Minuten (zu empfindlich, empfohlen 30 Minuten);
    c: Empfangs-Methode mit 20-Minuten-Pausen (empfohlen 30 Minuten); b: ohne Profil."""
    index, ids = entities
    now = time.time()
    index.set_cleanup_alltime_stats(
        ids[0], {"gaps": 120, "all": 5000}, "off", 1, gap_threshold="15",
        gap_profile={"method": "stored", "days": 30.0, "events": 4000,
                     "tiers": {"1": 800, "5": 400, "15": 150, "30": 3, "60": 1, "180": 0, "360": 0, "720": 0, "1440": 0}},
    )
    index._conn.execute(
        "UPDATE entities SET receive_gaps_since = ?, last_seen_ts = ?, last_ts = ? WHERE entity_id = ?",
        (now - 40 * 86400, now - 60, now - 60, ids[2]),
    )
    index._conn.execute("UPDATE entities SET last_seen_ts = ?, last_ts = ? WHERE entity_id = ?", (now - 60, now - 60, ids[0]))
    index._conn.executemany(
        "INSERT OR IGNORE INTO receive_gaps (entity_id, start_ts, end_ts) VALUES (?, ?, ?)",
        [(ids[2], now - 39 * 86400 + i * 4000, now - 39 * 86400 + i * 4000 + 1200) for i in range(200)],
    )
    index._conn.commit()
    yield index, ids
    index._conn.execute("DELETE FROM receive_gaps WHERE entity_id = ?", (ids[2],))
    index._conn.execute("UPDATE entities SET last_seen_ts = NULL, last_ts = NULL, receive_gaps_since = NULL WHERE entity_id IN (?, ?, ?)", ids)
    index._conn.commit()


def _row(html: str, entity_id: str) -> str:
    i = html.index(f'value="{entity_id}"')
    return html[i:html.index("</tr>", i)]


def test_the_table_shows_recommendation_and_judgement(client, profiled) -> None:
    html = client.get("/housekeeping/luecken-erkennung").text
    assert "Zu empfindlich" in _row(html, "sensor.go_test_a") and "30 Minuten" in _row(html, "sensor.go_test_a")
    assert "Zu empfindlich" in _row(html, "sensor.go_test_c")
    assert "Noch keine Empfehlung" in _row(html, "sensor.go_test_b")


def test_the_judgement_comes_before_the_gap_count_in_the_order(client, profiled) -> None:
    html = client.get("/housekeeping/luecken-erkennung").text
    assert html.index('value="sensor.go_test_a"') < html.index('value="sensor.go_test_b"')


def test_recommend_preview_lists_old_and_new_and_writes_nothing(client, profiled) -> None:
    index, _ids = profiled
    r = client.post("/housekeeping/luecken-erkennung/recommend/preview", data={"entity_id": ["sensor.go_test_a"]})
    assert "1 &times; 15 Minuten &rarr; 30 Minuten" in r.text
    assert index.get_entity("sensor.go_test_a")["gap_threshold"] == "15"


def test_recommend_all_covers_only_the_disturbed_ones(client, profiled, remeasured) -> None:
    index, _ids = profiled
    index.set_config("sensor.go_test_b", gap_threshold="15")
    r = client.post("/housekeeping/luecken-erkennung/recommend/apply", data={"all": "1"})
    assert r.status_code == 200
    assert index.get_entity("sensor.go_test_a")["gap_threshold"] == "30"
    assert index.get_entity("sensor.go_test_c")["gap_threshold"] == "30"
    assert index.get_entity("sensor.go_test_b")["gap_threshold"] == "15"  # keine Empfehlung
    assert "2 Entitäten auf 30 Minuten gesetzt." in r.text and "Die Lücken werden neu gemessen." in r.text
    assert 'value="sensor.go_test_a|15"' in r.text
    assert sorted(remeasured[-1]) == ["sensor.go_test_a", "sensor.go_test_c"]


def test_recommend_for_a_selection_ignores_entities_without_a_recommendation(client, profiled, remeasured) -> None:
    index, _ids = profiled
    r = client.post("/housekeeping/luecken-erkennung/recommend/apply",
                    data={"entity_id": ["sensor.go_test_b", "sensor.gibt_es_nicht"]})
    assert "Nichts zu ändern." in r.text
    assert index.get_entity("sensor.go_test_b")["gap_threshold"] == "15"
    assert remeasured == []


def test_the_configuration_page_offers_the_recommendation(client, profiled) -> None:
    html = client.get("/entities/sensor.go_test_a/config").text
    assert "Empfehlung" in html and "Zu empfindlich" in html
    assert "gap_threshold" in html and "&#34;30&#34;" in html  # Knopf mit dem empfohlenen Wert
    quiet = client.get("/entities/sensor.go_test_b/config").text
    assert "Noch keine Empfehlung" in quiet and "Empfehlung übernehmen" not in quiet


# --- Energiedashboard und Bereinigungs-Hinweis ---------------------------------------------------------------------

def _energy_uses(monkeypatch, *entity_ids: str) -> None:
    from app import entity_usage

    monkeypatch.setattr(entity_usage, "energy_entity_ids", lambda index: set(entity_ids))


def test_off_is_never_part_of_apply_all_for_entities_in_the_energy_dashboard(client, profiled, remeasured, monkeypatch) -> None:
    index, ids = profiled
    index._conn.execute("UPDATE entities SET resolution = 'raw' WHERE entity_id = ?", (ids[0],))
    index.set_cleanup_alltime_stats(
        ids[0], {"gaps": 900, "all": 5000}, "off", 1, gap_threshold="15",
        gap_profile={"method": "stored", "days": 30.0, "events": 4000,
                     "tiers": {"1": 950, "5": 900, "15": 800, "30": 700, "60": 600, "180": 500, "360": 400, "720": 300, "1440": 200}},
    )
    _energy_uses(monkeypatch, ids[0])
    client.post("/housekeeping/luecken-erkennung/recommend/apply", data={"all": "1"})
    assert index.get_entity(ids[0])["gap_threshold"] == "15"  # nicht geeignet → Aus, aber im Energiedashboard: nicht in „alle“
    assert index.get_entity(ids[2])["gap_threshold"] == "30"  # die übrigen werden übernommen
    assert "Wird im Energiedashboard verwendet" in client.get("/housekeeping/luecken-erkennung").text


def test_the_confirmation_names_energy_entities_that_would_be_switched_off(client, profiled, monkeypatch) -> None:
    index, ids = profiled
    _energy_uses(monkeypatch, ids[1])
    r = client.post("/housekeeping/luecken-erkennung/preview", data={"threshold": "off", "entity_id": [ids[0], ids[1]]})
    assert "Wird im Energiedashboard verwendet: sensor.go_test_b" in r.text
    r = client.post("/housekeeping/luecken-erkennung/preview", data={"threshold": "60", "entity_id": [ids[0], ids[1]]})
    assert "Energiedashboard" not in r.text


def test_the_cleanup_page_says_how_gaps_are_counted_for_receive_entities(client, profiled) -> None:
    index, ids = profiled
    html = client.get(f"/entities/{ids[2]}/rows?range=all").text
    assert "Gezählt werden Pausen zwischen empfangenen Werten, ab" in html
    plain = client.get(f"/entities/{ids[0]}/rows?range=all").text
    assert "Gezählt werden Pausen" not in plain


# --- Bestätigung als Popup ---------------------------------------------------------------------------------------

def test_the_confirmation_is_a_modal_dialog_with_the_affected_entities(client, profiled) -> None:
    r = client.post("/housekeeping/luecken-erkennung/recommend/preview", data={"entity_id": ["sensor.go_test_a", "sensor.go_test_c"]})
    assert "<dialog" in r.text and "data-gc-modal" in r.text
    assert "Betroffene Entitäten (2)" in r.text
    for entity_id in ("sensor.go_test_a", "sensor.go_test_c"):
        assert entity_id in r.text.split("<details")[1].split("</details>")[0]
    assert "15 Minuten &rarr; 30 Minuten" in r.text
    own = client.post("/housekeeping/luecken-erkennung/preview", data={"threshold": "60", "entity_id": ["sensor.go_test_a"]})
    assert "<dialog" in own.text and "15 Minuten &rarr; 1 Stunde" in own.text
    empty = client.post("/housekeeping/luecken-erkennung/preview", data={"threshold": "15", "entity_id": ["sensor.go_test_b"]})
    assert "<dialog" in empty.text and "Nichts zu ändern." in empty.text and "data-gc-cancel" in empty.text


def test_the_toast_after_applying_stays_in_the_page_and_not_in_a_dialog(client, profiled, remeasured) -> None:
    r = client.post("/housekeeping/luecken-erkennung/apply", data={"threshold": "60", "entity_id": ["sensor.go_test_a"]})
    assert "<dialog" not in r.text and "gc-toast" in r.text and "Rückgängig" in r.text


def test_primary_buttons_use_the_class_that_survives_hover(client, profiled) -> None:
    """`.btn:hover` (Hintergrund = Fläche) schlägt `.btn-primary` (weiße Schrift): Beim Darüberfahren stünde weißer Text
    auf weißem Grund. Die Klasse `primary` hat dafür eine eigene Hover-Regel (`.btn.primary:hover`)."""
    html = client.get("/housekeeping/luecken-erkennung").text
    preview = client.post("/housekeeping/luecken-erkennung/recommend/preview", data={"all": "1"}).text
    for fragment in (html, preview):
        assert "btn-primary" not in fragment
    assert "btn btn-sm primary" in html and "btn btn-sm primary" in preview


# --- Popup, Sperren und Rückgängig (wie bei den Ausreißern) ----------------------------------------------------------

def _confirm_form(html: str) -> dict[str, list[str]]:
    """Felder und Ziel des Popups, so wie der Browser sie beim Klick auf „Übernehmen“ sendet."""
    form = html[html.index('<form id="gc-confirm-form">'):html.index("</dialog>")]
    data: dict[str, list[str]] = {}
    for name, value in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', form[:form.index("</form>")]):
        data.setdefault(name, []).append(value)
    data["url"] = re.findall(r'hx-post="([^"]*)"', form)
    return data


def test_the_popup_applies_exactly_what_it_showed_even_if_the_filter_moved_on(client, profiled, remeasured) -> None:
    index, ids = profiled
    sent = _confirm_form(client.post(
        "/housekeeping/luecken-erkennung/preview", data={"threshold": "60", "all": "1", "status": "too_sensitive"}).text)
    assert sent.pop("url") == ["/housekeeping/luecken-erkennung/apply"]
    assert sent["threshold"] == ["60"] and sorted(sent["entity_id"]) == [ids[0], ids[2]] and "all" not in sent
    index.set_config(ids[0], gap_threshold="30")  # inzwischen anders beurteilt: nicht mehr „zu empfindlich“
    client.post("/housekeeping/luecken-erkennung/apply", data=sent)
    assert index.get_entity(ids[0])["gap_threshold"] == "60" and index.get_entity(ids[2])["gap_threshold"] == "60"


def test_recommend_all_never_switches_off_an_energy_entity_that_changed_after_the_popup(
    client, profiled, remeasured, monkeypatch,
) -> None:
    index, ids = profiled
    _energy_uses(monkeypatch, ids[0])
    sent = _confirm_form(client.post("/housekeeping/luecken-erkennung/recommend/preview", data={"all": "1"}).text)
    assert sent.pop("url") == ["/housekeeping/luecken-erkennung/recommend/apply"]
    assert sorted(sent["entity_id"]) == [ids[0], ids[2]] and "all" not in sent
    index.set_cleanup_alltime_stats(  # neu gemessen: jetzt „nicht geeignet“, empfohlen „Aus“
        ids[0], {"gaps": 900, "all": 5000}, "off", 1, gap_threshold="15",
        gap_profile={"method": "stored", "days": 30.0, "events": 4000,
                     "tiers": {"1": 950, "5": 900, "15": 800, "30": 700, "60": 600, "180": 500, "360": 400, "720": 300, "1440": 200}},
    )
    client.post("/housekeeping/luecken-erkennung/recommend/apply", data=sent)
    assert index.get_entity(ids[0])["gap_threshold"] == "15"
    assert index.get_entity(ids[2])["gap_threshold"] == "30"


def test_undo_keeps_the_filter(client, entities, remeasured) -> None:
    index, ids = entities
    index.set_config(ids[1], gap_threshold="off")
    applied = client.post("/housekeeping/luecken-erkennung/apply",
                          data={"threshold": "15", "status": "insufficient", "entity_id": [ids[1]]}).text
    assert index.get_entity(ids[1])["gap_threshold"] == "15"
    assert '<input type="hidden" name="status" value="insufficient">' in applied[:applied.index("Rückgängig")]
    undone = client.post("/housekeeping/luecken-erkennung/undo", data={"status": "insufficient", "undo": [f"{ids[1]}|off"]}).text
    assert ids[1] in undone  # im Standardfilter „Eingeschaltet“ wäre die ausgeschaltete Entität nicht zu sehen


@pytest.mark.parametrize("path, data", [
    ("apply", {"threshold": "60", "entity_id": ["sensor.go_test_a", "sensor.go_test_b", "sensor.go_test_c"]}),
    ("undo", {"undo": ["sensor.go_test_a|30", "sensor.go_test_b|30", "sensor.go_test_c|30"]}),
])
def test_a_backup_lets_the_bulk_action_wait_only_once(client, entities, remeasured, monkeypatch, path, data) -> None:
    waits: list[float] = []

    @contextmanager
    def busy(_self, entity_id, timeout=None):
        waits.append(timeout)
        raise CoordinatorBusy(entity_id)
        yield

    monkeypatch.setattr(StorageCoordinator, "entity", busy)
    assert client.post(f"/housekeeping/luecken-erkennung/{path}", data=data).status_code == 200
    assert waits[0] > 0 and waits[1:] == [0, 0] and remeasured == []


# --- Eigene Schwelle feiner als die Empfehlung ---------------------------------------------------------------------

_PREVIEW = "/housekeeping/luecken-erkennung/preview"
_FINER = "feiner als empfohlen"


def _switch(html: str) -> dict[str, list[str]]:
    """Felder, die der Knopf „Empfehlung übernehmen“ im Popup der eigenen Schwelle sendet."""
    form = html[html.index('<form id="gc-switch-form">'):]
    data: dict[str, list[str]] = {}
    for name, value in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', form[:form.index("</form>")]):
        data.setdefault(name, []).append(value)
    return data


def _never_quiet(index, entity_id: str) -> None:
    """Profil, bei dem selbst 24 Stunden zu oft anschlagen: empfohlen wird „Aus“."""
    index.set_cleanup_alltime_stats(
        entity_id, {"gaps": 900, "all": 5000}, "off", 1, gap_threshold="15",
        gap_profile={"method": "stored", "days": 30.0, "events": 4000,
                     "tiers": {"1": 950, "5": 900, "15": 800, "30": 700, "60": 600, "180": 500, "360": 400, "720": 300, "1440": 200}},
    )


@pytest.mark.parametrize("threshold, recommended, method, finer", [
    ("15", "60", "receive", True), ("60", "60", "receive", False), ("180", "60", "receive", False),
    ("15", "off", "receive", True), ("off", "60", "receive", False), ("off", "off", "receive", False),
    ("15", None, "receive", False),
    ("1", "5", "receive", False),  # Empfangs-Methode: „1 Minute“ gilt wie „5 Minuten“
    ("1", "5", "stored", True),
])
def test_when_a_threshold_is_finer_than_recommended(threshold, recommended, method, finer) -> None:
    from app import gap_recommendation as gr

    assert gr.finer_than_recommended(threshold, recommended, method) is finer


def test_the_popup_warns_if_the_own_threshold_is_finer_and_offers_the_recommendation(client, profiled) -> None:
    index, ids = profiled
    for entity_id in ids:
        index.set_config(entity_id, gap_threshold="off")
    html = client.post(_PREVIEW, data={"threshold": "15", "entity_id": list(ids), "status": "disabled"}).text
    assert f"Bei 2 von 3 Entität(en) ist das {_FINER}." in html
    assert "15 Minuten setzen" in html  # die eigene Schwelle bleibt möglich
    details = html.split("<details")[1].split("</details>")[0]
    assert details.count("empfohlen: 30 Minuten") == 2 and details.count("Noch keine Empfehlung") == 1
    assert details.index(ids[2]) < details.index(ids[1])  # abweichende zuerst
    assert all(index.get_entity(i)["gap_threshold"] == "off" for i in ids)


def test_the_popup_stays_as_it_was_if_nothing_is_finer(client, profiled) -> None:
    _index, ids = profiled
    for threshold in ("60", "off"):
        html = client.post(_PREVIEW, data={"threshold": threshold, "entity_id": list(ids)}).text
        assert _FINER not in html and "gc-switch-form" not in html and "empfohlen:" not in html


def test_the_button_leads_to_the_recommendation_for_the_same_selection(client, profiled, remeasured) -> None:
    index, ids = profiled
    for entity_id in ids:
        index.set_config(entity_id, gap_threshold="off")
    sent = _switch(client.post(_PREVIEW, data={"threshold": "15", "entity_id": list(ids), "status": "disabled"}).text)
    assert sorted(sent["entity_id"]) == sorted(ids) and sent["status"] == ["disabled"]
    html = client.post("/housekeeping/luecken-erkennung/recommend/preview", data=sent).text
    assert "2 &times; Aus &rarr; 30 Minuten" in html and "1 Entität(en) bleiben unverändert" in html
    apply = _confirm_form(html)
    assert apply.pop("url") == ["/housekeeping/luecken-erkennung/recommend/apply"]
    client.post("/housekeeping/luecken-erkennung/recommend/apply", data=apply)
    assert [index.get_entity(i)["gap_threshold"] for i in ids] == ["30", "off", "30"]


def test_no_button_if_the_recommendation_would_change_nothing(client, profiled) -> None:
    index, ids = profiled
    index.set_config(ids[0], gap_threshold="30")  # steht schon auf der Empfehlung
    html = client.post(_PREVIEW, data={"threshold": "15", "entity_id": [ids[0]]}).text
    assert _FINER in html and "gc-switch-form" not in html


def test_from_all_the_button_never_switches_off_an_energy_entity(client, profiled, remeasured, monkeypatch) -> None:
    index, ids = profiled
    index._conn.execute("UPDATE entities SET resolution = 'raw' WHERE entity_id = ?", (ids[0],))
    _never_quiet(index, ids[0])
    _energy_uses(monkeypatch, ids[0])
    html = client.post(_PREVIEW, data={"threshold": "5", "all": "1", "status": "enabled"}).text
    html = client.post("/housekeeping/luecken-erkennung/recommend/preview", data=_switch(html)).text
    apply = _confirm_form(html)
    del apply["url"]
    assert ids[0] not in apply["entity_id"] and ids[2] in apply["entity_id"]
    # auch dann nicht, wenn sich die Empfehlung erst nach dem Popup auf „Aus“ geändert hat
    client.post("/housekeeping/luecken-erkennung/recommend/apply", data={**apply, "entity_id": [ids[0], ids[2]]})
    assert index.get_entity(ids[0])["gap_threshold"] == "15" and index.get_entity(ids[2])["gap_threshold"] == "30"


def test_a_selected_energy_entity_can_be_switched_off_with_the_warning(client, profiled, monkeypatch) -> None:
    index, ids = profiled
    _never_quiet(index, ids[0])
    _energy_uses(monkeypatch, ids[0])
    html = client.post(_PREVIEW, data={"threshold": "5", "entity_id": [ids[0]]}).text
    assert "empfohlen: Aus" in html
    html = client.post("/housekeeping/luecken-erkennung/recommend/preview", data=_switch(html)).text
    assert "15 Minuten &rarr; Aus" in html and "Wird im Energiedashboard verwendet: sensor.go_test_a" in html


_RECOMMEND_PREVIEW = "/housekeeping/luecken-erkennung/recommend/preview"


def _dialog(html: str) -> str:
    return html[html.index("<dialog"):html.index("</dialog>")]


def test_the_popup_warns_even_if_all_entities_already_have_the_finer_threshold(client, profiled, remeasured) -> None:
    index, ids = profiled
    html = _dialog(client.post(_PREVIEW, data={"threshold": "15", "entity_id": list(ids)}).text)
    assert f"Bei 2 von 3 Entität(en) ist das {_FINER}." in html and "3 Entität(en) stehen schon auf 15 Minuten." in html
    assert "Nichts zu ändern." not in html and "15 Minuten setzen" not in html  # nichts zu setzen, nur der Wechsel
    assert "gc-confirm-form" not in html
    apply = _confirm_form(client.post(_RECOMMEND_PREVIEW, data=_switch(html)).text)
    client.post(apply.pop("url")[0], data=apply)
    assert [index.get_entity(i)["gap_threshold"] for i in ids] == ["30", "15", "30"]


def test_the_warning_and_the_button_include_entities_that_already_have_the_threshold(client, profiled) -> None:
    index, ids = profiled
    index.set_config(ids[2], gap_threshold="off")
    html = client.post(_PREVIEW, data={"threshold": "15", "entity_id": list(ids)}).text
    assert "Bei 1 Entität(en) wird die Lücken-Erkennung auf 15 Minuten gesetzt." in html
    assert f"Bei 2 von 3 Entität(en) ist das {_FINER}." in html and "2 Entität(en) stehen schon auf 15 Minuten." in html
    assert _confirm_form(html)["entity_id"] == [ids[2]]  # gesetzt wird nur, was sich ändert
    assert sorted(_switch(html)["entity_id"]) == sorted(ids)
    details = html.split("<details")[1].split("</details>")[0]
    assert ids[0] in details and ids[2] in details and ids[1] not in details


def test_from_all_no_button_if_only_a_protected_energy_entity_is_too_fine(client, profiled, monkeypatch) -> None:
    index, ids = profiled
    _never_quiet(index, ids[0])
    _energy_uses(monkeypatch, ids[0])
    index.set_config(ids[2], gap_threshold="1440")  # weicht ab, ist bei 1 Stunde aber nicht zu fein
    html = _dialog(client.post(_PREVIEW, data={"threshold": "60", "all": "1", "status": "enabled"}).text)
    assert _FINER in html and "gc-switch-form" not in html and "ihren eigenen Wert" not in html


def test_from_all_the_recommendation_popup_names_the_protected_energy_entities(client, profiled, monkeypatch) -> None:
    index, ids = profiled
    _never_quiet(index, ids[0])
    _energy_uses(monkeypatch, ids[0])
    html = client.post(_PREVIEW, data={"threshold": "5", "all": "1", "status": "enabled"}).text
    html = _dialog(client.post(_RECOMMEND_PREVIEW, data=_switch(html)).text)
    assert "Bleibt unverändert, weil im Energiedashboard verwendet: sensor.go_test_a." in html
