"""Auffällige Werte: Aus Ausreißern und Zählerrückgängen wird eine Zeile je Ereignis (incidents.py)."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import incidents
from app.storage.hotbuffer import append
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=TZ)
STEP = 600.0
ENTITY = "sensor.pytest_ereignis"


@pytest.fixture
def store(tmp_path):
    index = Index(tmp_path / "index.sqlite")
    yield tmp_path, index
    index.close()


def _fill(store, values, *, state_class="total_increasing", unit="kWh", threshold="50", entity_id=ENTITY, end=NOW):
    """Schreibt die Werte so, dass der letzte zehn Minuten vor ``end`` liegt; liefert die Zeitstempel."""
    data_dir, index = store
    index.get_or_create_entity(entity_id, "sensor", state_class, unit)
    index.set_config(entity_id, outlier_threshold=threshold)
    first = end.timestamp() - len(values) * STEP
    stamps = [first + i * STEP for i in range(len(values))]
    for ts, value in zip(stamps, values):
        append(data_dir, entity_id, ts, float(value), TZ)
    index.set_first_ts_and_add_rows(entity_id, stamps[0], len(values))
    return stamps


def _events(store, entity_id=ENTITY):
    data_dir, index = store
    incidents.refresh_entity(data_dir, index, TZ, entity_id, NOW)
    return incidents.overview(index, NOW)["open"]


def _up(start, step, count):
    return [round(start + step * i, 3) for i in range(count)]


CALM = [20.0, 20.1, 20.3, 20.2, 20.0, 19.9, 20.1, 20.2, 20.4, 20.3, 20.1, 20.0]


# --- Ein Ereignis je Ursache, Folgefehler gehören dazu -------------------------


def test_a_spike_and_the_drop_after_it_are_one_event(store) -> None:
    ts = _fill(store, [*_up(1284, .1, 20), 9999, 9999.1, 9999.2, *_up(1286.2, .1, 8)])
    (event,) = _events(store)
    assert (event["type"], event["kind"]) == ("spike", "bad")
    assert event["bad"] == ts[20:23]
    assert event["follow"] == ts[23]  # der richtige Wert, der sonst als „Rückgang“ gemeldet wird


def test_an_outage_is_one_event_and_its_return_is_the_follow_up(store) -> None:
    ts = _fill(store, [*_up(4310, .5, 20), 0, 0, *_up(4321, .5, 7)])
    (event,) = _events(store)
    assert (event["type"], event["kind"]) == ("dropout", "bad")
    assert event["bad"] == ts[20:22]
    assert event["follow"] == ts[22]


def test_a_repeated_sensor_error_is_one_event(store) -> None:
    ts = _fill(store, [*CALM, -127, -127, -127, 20.1, 20.2, 20.0], state_class="measurement", unit="°C", threshold="20")
    (event,) = _events(store)
    assert (event["type"], event["kind"]) == ("code", "bad")
    assert event["bad"] == ts[12:15]


def test_a_device_that_reports_zero_several_times_is_not_called_wrong(store) -> None:
    # Aus den echten Daten: 417 W, fünfmal genau 0, dann wieder an. Das Gerät war aus.
    ts = _fill(store, [*(400 + v for v in CALM), 0, 0, 0, 420.1, 420.2, 420.0], state_class="measurement", unit="W", threshold="20")
    (event,) = _events(store)
    assert (event["type"], event["kind"], event["bad"]) == ("jump", "ask", ts[12:15])


def test_harmless_level_changes_of_one_entity_are_one_line(store) -> None:
    on = [60.0, 60.4, 59.8, 60.1]
    _fill(store, [*CALM, *on, *CALM, *on, *CALM], state_class="measurement", unit="W", threshold="20")
    (event,) = _events(store)
    assert (event["type"], event["kind"], event["count"]) == ("temporary", "fine", 2)


def test_a_single_sensor_jump_is_a_question_not_a_verdict(store) -> None:
    # Ein einzelner hoher Wert kann ein kurz laufendes Gerät sein.
    ts = _fill(store, [*CALM, 850, 20.1, 20.2, 20.0], state_class="measurement", unit="W", threshold="20")
    (event,) = _events(store)
    assert (event["type"], event["kind"], event["bad"]) == ("jump", "ask", [ts[12]])


def test_a_lasting_new_level_is_no_error(store) -> None:
    _fill(store, [*CALM, *[60.0, 60.1] * 8], state_class="measurement", unit="%", threshold="20")
    (event,) = _events(store)
    assert (event["type"], event["kind"], event["bad"]) == ("level", "fine", [])


def test_a_level_that_went_back_is_called_temporary(store) -> None:
    _fill(store, [*CALM, 60.0, 60.4, 59.8, 60.1, *CALM], state_class="measurement", unit="W", threshold="20")
    assert [event["type"] for event in _events(store)] == ["temporary"]


def test_a_fallback_to_an_older_level_asks_and_offers_nothing_to_mark(store) -> None:
    _fill(store, [*_up(4300.2, .38, 20), 4304.0, *_up(4304.3, .35, 80)])
    (event,) = _events(store)
    assert (event["type"], event["kind"], event["bad"]) == ("fallback", "ask", [])


def test_restarts_of_a_session_counter_are_one_line(store) -> None:
    cycle = _up(0, .4, 9)
    _fill(store, [*cycle, *cycle, *cycle, *_up(0, .4, 40)])
    (event,) = _events(store)
    assert (event["type"], event["kind"], event["count"]) == ("restart", "fine", 3)


def test_a_counter_that_steps_up_and_stays_there_is_a_question(store) -> None:
    _fill(store, [*_up(100, .1, 20), *_up(5000, .1, 20)])
    (event,) = _events(store)
    assert (event["type"], event["kind"], event["bad"]) == ("step", "ask", [])


def test_a_drop_at_the_end_of_the_data_stays_open(store) -> None:
    _fill(store, [*_up(4310, .5, 20), 0])
    (event,) = _events(store)
    assert (event["type"], event["kind"], event["bad"]) == ("open", "ask", [])


def test_many_single_jumps_are_one_line_without_a_mark_button(store) -> None:
    # Vielfach ausschlagende Schwelle: hunderte echte Werte dürfen nicht mit einem Klick markiert werden.
    values = []
    for _ in range(6):
        values += [*CALM, 850]
    _fill(store, [*values, *CALM], state_class="measurement", unit="W", threshold="20")
    (event,) = _events(store)
    assert (event["type"], event["kind"], event["bad"], event["count"]) == ("many", "ask", [], 6)


def test_events_older_than_30_days_are_left_out(store) -> None:
    data_dir, index = store
    _fill(store, [*_up(4310, .5, 20), 0, 0, *_up(4321, .5, 7)])
    incidents.refresh_entity(data_dir, index, TZ, ENTITY, NOW)
    later = datetime(2027, 1, 25, 12, 0, tzinfo=TZ)
    assert incidents.overview(index, later)["open"] == []


# --- Einstellungen der Entität gelten auch hier --------------------------------


def test_a_counter_that_reports_only_errors_shows_no_restarts(store) -> None:
    data_dir, index = store
    cycle = _up(0, .4, 9)
    _fill(store, [*cycle, *cycle, *_up(0, .4, 40)])
    index.set_counter_decreases(ENTITY, "resets")
    assert _events(store) == []


def test_without_outlier_detection_counter_errors_are_still_shown(store) -> None:
    _fill(store, [*_up(4310, .5, 20), 0, 0, *_up(4321, .5, 7)], threshold="off")
    assert [event["type"] for event in _events(store)] == ["dropout"]


# --- Aktionen -------------------------------------------------------------------


def _outage(store):
    ts = _fill(store, [*_up(4310, .5, 20), 0, 0, *_up(4321, .5, 7)])
    return ts, _events(store)[0]


def test_marking_marks_exactly_the_wrong_values_and_can_be_undone(store) -> None:
    data_dir, index = store
    ts, event = _outage(store)
    done = incidents.mark(data_dir, index, TZ, ENTITY, event["id"], NOW)
    assert sorted(index.get_deleted_counts(ENTITY, ts[0], ts[-1] + 1)) == ts[20:22]
    view = incidents.overview(index, NOW)
    assert view["open"] == [] and [e["done"]["how"] for e in view["done"]] == ["marked"]

    assert incidents.undo(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW) is True
    view = incidents.overview(index, NOW)
    assert [e["id"] for e in view["open"]] == [event["id"]] and view["done"] == []
    assert index.get_deleted_counts(ENTITY, ts[0], ts[-1] + 1) == {}


def test_values_kept_as_real_stay_unmarked_and_do_not_come_back(store) -> None:
    data_dir, index = store
    ts, event = _outage(store)
    done = incidents.keep(data_dir, index, TZ, ENTITY, event["id"], NOW)
    assert index.get_deleted_counts(ENTITY, ts[0], ts[-1] + 1) == {}
    assert _events(store) == []
    # Die Regel „Fehlwerte automatisch markieren“ darf sie nicht doch noch markieren.
    assert index.list_counter_mark_ignored(ENTITY) == set(ts[20:22])

    assert incidents.undo(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW) is True
    assert len(incidents.overview(index, NOW)["open"]) == 1
    assert index.list_counter_mark_ignored(ENTITY) == set()


def test_a_new_case_after_keeping_the_old_one_is_shown(store) -> None:
    data_dir, index = store
    cycle = _up(0, .4, 9)
    _fill(store, [*cycle, *cycle, *_up(0, .4, 40)], end=datetime(2026, 12, 20, 10, 0, tzinfo=TZ))
    incidents.keep(data_dir, index, TZ, ENTITY, _events(store)[0]["id"], NOW)
    append(data_dir, ENTITY, NOW.timestamp() - 3600, 0.0, TZ)
    for i in range(5):
        append(data_dir, ENTITY, NOW.timestamp() - 3000 + i * 60, 0.1 * i, TZ)
    assert [event["count"] for event in _events(store)] == [1]


def test_restarts_can_be_switched_off_and_on_again(store) -> None:
    data_dir, index = store
    cycle = _up(0, .4, 9)
    _fill(store, [*cycle, *cycle, *_up(0, .4, 40)])
    done = incidents.allow_restarts(data_dir, index, TZ, ENTITY, _events(store)[0]["id"], NOW)
    assert index.get_entity(ENTITY)["counter_decreases"] == "resets"
    assert incidents.overview(index, NOW)["open"] == []
    incidents.undo(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW)
    assert index.get_entity(ENTITY)["counter_decreases"] == "report"
    assert len(incidents.overview(index, NOW)["open"]) == 1


def test_an_event_that_changed_meanwhile_is_not_marked(store) -> None:
    data_dir, index = store
    ts, event = _outage(store)
    index.mark_deleted(ENTITY, ts[20:22], deleted_at=1.0)  # in einem zweiten Tab markiert
    assert incidents.mark(data_dir, index, TZ, ENTITY, event["id"], NOW) is None
    assert incidents.overview(index, NOW)["done"] == []


def test_marks_taken_back_elsewhere_are_no_longer_done(store) -> None:
    data_dir, index = store
    _ts, event = _outage(store)
    incidents.mark(data_dir, index, TZ, ENTITY, event["id"], NOW)
    index.undo_all_deleted(ENTITY)  # Reiter „Markiert“
    assert len(_events(store)) == 1
    assert incidents.overview(index, NOW)["done"] == []


# --- Hintergrundlauf ---------------------------------------------------------------


def test_the_background_run_measures_only_what_changed(store) -> None:
    data_dir, index = store
    ts, _event = _outage(store)
    now = NOW.timestamp()
    assert incidents.due_entities(index, now + 7200) == []  # keine neuen Werte
    index.record_write(ENTITY, now + 100, 4325.0)
    assert incidents.due_entities(index, now + 200) == []  # höchstens stündlich
    assert incidents.due_entities(index, now + 7200) == [ENTITY]
    incidents.refresh_entity(data_dir, index, TZ, ENTITY, NOW)
    index.set_config(ENTITY, outlier_threshold="20")
    assert incidents.due_entities(index, now) == [ENTITY]
    index.set_config(ENTITY, outlier_threshold="50")
    assert incidents.due_entities(index, now) == []
    index.mark_deleted(ENTITY, [ts[20]], deleted_at=1.0)
    assert incidents.due_entities(index, now) == [ENTITY]


def test_one_unreadable_entity_does_not_stop_the_others(store, monkeypatch) -> None:
    data_dir, index = store
    _fill(store, _up(1, .1, 5), entity_id="sensor.pytest_a")
    _fill(store, _up(1, .1, 5), entity_id="sensor.pytest_b")
    scan = incidents.scan_entity

    def failing(data_dir, index, tz, entity, now, *days):
        if entity["entity_id"] == "sensor.pytest_a":
            raise OSError("kaputt")
        return scan(data_dir, index, tz, entity, now, *days)

    monkeypatch.setattr(incidents, "scan_entity", failing)
    failed = []
    incidents.refresh_due(data_dir, index, TZ, NOW, on_error=lambda entity_id, exc: failed.append(entity_id))
    assert failed == ["sensor.pytest_a"]
    assert incidents.due_entities(index, NOW.timestamp()) == ["sensor.pytest_a"]


# --- Einzelansicht ------------------------------------------------------------------


def test_the_effect_shows_consumption_with_and_without_the_wrong_values(store) -> None:
    data_dir, index = store
    _ts, event = _outage(store)
    detail = incidents.detail(data_dir, index, TZ, ENTITY, event["id"], NOW)
    effect = detail["effect"]
    # 13 × 0,5 davor im gezeigten Ausschnitt, der Sprung 4319,5 → 4321, 6 × 0,5 danach
    assert effect["clean"] == pytest.approx(13 * .5 + 1.5 + 6 * .5)
    assert effect["dirty"] == pytest.approx(13 * .5 + 4321 + 6 * .5)
    assert [p["role"] for p in detail["points"]].count("bad") == 2
    assert [p["role"] for p in detail["points"]].count("follow") == 1


def test_the_marked_values_stay_visible_in_the_chart(store) -> None:
    data_dir, index = store
    ts, event = _outage(store)
    done = incidents.mark(data_dir, index, TZ, ENTITY, event["id"], NOW)
    detail = incidents.detail(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW)
    assert [p["ts"] for p in detail["points"] if p["role"] == "bad"] == ts[20:22]
    assert detail["effect"]["dirty"] > detail["effect"]["clean"]


def test_a_long_outage_is_thinned_for_the_chart_only(store) -> None:
    data_dir, index = store
    _fill(store, [*_up(4310, .5, 20), *[0] * 140, *_up(4381, .5, 10)])
    (event,) = _events(store)
    detail = incidents.detail(data_dir, index, TZ, ENTITY, event["id"], NOW)
    assert len(event["bad"]) == 140
    assert len(detail["points"]) <= incidents.MAX_POINTS


def test_archived_months_are_named(store) -> None:
    data_dir, index = store
    ts, event = _outage(store)
    assert incidents.detail(data_dir, index, TZ, ENTITY, event["id"], NOW)["archived"] is False
    january = datetime(2027, 1, 3, 12, 0, tzinfo=TZ)
    assert incidents.detail(data_dir, index, TZ, ENTITY, event["id"], january)["archived"] is True


def test_allowing_decreases_hides_the_counter_and_reporting_again_brings_it_back(store) -> None:
    data_dir, index = store
    cycle = _up(0, .4, 9)
    _fill(store, [*cycle, *cycle, *_up(0, .4, 40)])
    event = _events(store)[0]
    done = incidents.allow_restarts(data_dir, index, TZ, ENTITY, event["id"], NOW, mode="allow")
    assert index.get_entity(ENTITY)["counter_decreases"] == "allow"
    assert incidents.overview(index, NOW)["open"] == []
    assert incidents.undo(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW)
    assert index.get_entity(ENTITY)["counter_decreases"] == "report"

    incidents.allow_restarts(data_dir, index, TZ, ENTITY, event["id"], NOW, mode="allow")
    incidents.report_again(data_dir, index, TZ, ENTITY, NOW)
    view = incidents.overview(index, NOW)
    assert index.get_entity(ENTITY)["counter_decreases"] == "report"
    # Wieder offen, und kein „erledigt“, dessen „Rückgängig“ nichts mehr zurückzunehmen hätte.
    assert len(view["open"]) == 1 and view["done"] == []


# --- Längerer Zeitraum auf Abruf ----------------------------------------------------


def _old_and_new_outage(store) -> None:
    """Je ein Aussetzer vor gut 100 und vor wenigen Stunden, dazwischen keine Werte."""
    _fill(store, [*_up(4000, .5, 20), 0, 0, *_up(4011, .5, 7)], end=NOW - timedelta(days=100))
    _fill(store, [*_up(4310, .5, 20), 0, 0, *_up(4321, .5, 7)])


def _measure_history(store, days: int, now=NOW) -> None:
    data_dir, index = store
    incidents.measure_history(data_dir, index, TZ, now, days, on_error=lambda *_: pytest.fail("nicht lesbar"))


def test_a_longer_period_adds_older_events_without_touching_the_30_days(store) -> None:
    _data_dir, index = store
    _old_and_new_outage(store)
    recent = _events(store)
    assert len([e for e in recent if e["type"] == "dropout"]) == 1

    assert incidents.history_due(index, NOW, 365) == [ENTITY]
    _measure_history(store, 365)
    assert incidents.history_due(index, NOW, 365) == []
    assert incidents.history_due(index, NOW, 90) == []  # ein Jahr enthält auch 90 Tage

    view = incidents.overview(index, NOW, 365)
    assert len([e for e in view["open"] if e["type"] == "dropout"]) == 2
    assert len([e for e in incidents.overview(index, NOW, 90)["open"] if e["type"] == "dropout"]) == 1
    assert incidents.overview(index, NOW)["open"] == recent


def test_the_shorter_measurement_is_not_enough_for_the_year(store) -> None:
    _data_dir, index = store
    _old_and_new_outage(store)
    _measure_history(store, 90)
    assert incidents.history_due(index, NOW, 365) == [ENTITY]


def test_an_old_event_can_be_marked_and_taken_back(store) -> None:
    data_dir, index = store
    _old_and_new_outage(store)
    _events(store)
    _measure_history(store, 365)
    old = min((e for e in incidents.overview(index, NOW, 365)["open"] if e["type"] == "dropout"), key=lambda e: e["ts"])

    done = incidents.mark(data_dir, index, TZ, ENTITY, old["id"], NOW, days=365)
    assert done["bad"] == old["bad"] and index.count_marked_values() == 2
    view = incidents.overview(index, NOW, 365)
    assert old["ts"] not in [e["ts"] for e in view["open"]] and len(view["done"]) == 1
    assert incidents.history_due(index, NOW, 365) == []  # schon neu gemessen, die Seite muss nicht noch einmal warten

    assert incidents.undo(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW) is True
    assert old["ts"] in [e["ts"] for e in incidents.overview(index, NOW, 365)["open"]]


def test_an_unreadable_entity_does_not_keep_the_measurement_going(store, monkeypatch) -> None:
    data_dir, index = store
    _old_and_new_outage(store)
    failed = []

    def broken(*_args, **_kwargs):
        raise OSError("kaputt")

    monkeypatch.setattr(incidents, "scan_entity", broken)
    incidents.measure_history(data_dir, index, TZ, NOW, 365, on_error=lambda entity_id, _exc: failed.append(entity_id))
    assert failed == [ENTITY] and incidents.history_due(index, NOW, 365) == []
    assert incidents.overview(index, NOW, 365)["unreadable"] == 1


def test_changed_settings_make_the_older_events_due_again(store) -> None:
    _data_dir, index = store
    _old_and_new_outage(store)
    _measure_history(store, 365)
    index.set_config(ENTITY, outlier_threshold="off")
    assert incidents.history_due(index, NOW, 365) == [ENTITY]
