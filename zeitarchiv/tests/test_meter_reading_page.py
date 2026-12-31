"""Seite „Zählerstände“ (Roadmap 1.110, P1): Liste, Stichtage, Anzeige."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from _paths import APP

from app import meter_reading_page as page
from app.storage import entity_migration, hotbuffer, meter_reading, rotate
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=TZ)


@pytest.fixture
def index(tmp_path: Path):
    idx = Index(tmp_path / "index.sqlite")
    try:
        yield idx
    finally:
        idx.close()


def _counter(index: Index, entity_id: str, unit: str = "kWh", name: str | None = None) -> None:
    index.get_or_create_entity(entity_id, "sensor", "total_increasing", unit, friendly_name=name)


def _write(tmp_path: Path, index: Index, entity_id: str, at: datetime, value: float) -> None:
    hotbuffer.append(tmp_path, entity_id, at.timestamp(), value, TZ)
    index.record_write(entity_id, at.timestamp(), value)


# --- Liste und Stichtage speichern --------------------------------------------------------------------------------


def test_saved_list_keeps_order_numbers_and_dates(index: Index) -> None:
    _counter(index, "sensor.gas", "m³")
    _counter(index, "sensor.strom")

    page.save_config(index, {
        "meters": [{"entity_id": "sensor.strom", "number": " 1EMH "}, {"entity_id": "sensor.gas"}],
        "dates": [{"name": "Abrechnung", "day": "03-31"}, {"name": "Einzug", "day": "2025-08-14"}],
    })

    assert page.load_config(index) == {
        "meters": [{"entity_id": "sensor.strom", "number": "1EMH"}, {"entity_id": "sensor.gas", "number": ""}],
        "dates": [{"name": "Abrechnung", "day": "03-31"}, {"name": "Einzug", "day": "2025-08-14"}],
    }


@pytest.mark.parametrize("payload", [
    {"meters": [{"entity_id": "sensor.unbekannt"}]},
    {"meters": [{"entity_id": "sensor.temperatur"}]},
    {"meters": [{"entity_id": "sensor.strom"}, {"entity_id": "sensor.strom"}]},
    {"dates": [{"name": "", "day": "03-31"}]},
    {"dates": [{"name": "x", "day": "02-30"}]},
    {"dates": [{"name": "x", "day": "31.03."}]},
])
def test_invalid_input_is_rejected_and_nothing_is_saved(index: Index, payload: dict) -> None:
    _counter(index, "sensor.strom")
    index.get_or_create_entity("sensor.temperatur", "sensor", "measurement", "°C")

    with pytest.raises(ValueError):
        page.save_config(index, payload)

    assert page.load_config(index) == {"meters": [], "dates": []}


def test_a_broken_stored_value_gives_an_empty_list(index: Index) -> None:
    index.set_setting(page.SETTING, "{kaputt")
    assert page.load_config(index) == {"meters": [], "dates": []}
    index.set_setting(page.SETTING, json.dumps({"meters": [5, {"entity_id": "sensor.a"}], "dates": "x"}))
    assert page.load_config(index) == {"meters": [{"entity_id": "sensor.a", "number": ""}], "dates": []}


# --- Stichtag wählen ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("pick", "today", "expected"), [
    ("month", date(2026, 12, 15), date(2026, 11, 30)),
    ("month", date(2026, 12, 31), date(2026, 12, 31)),
    ("quarter", date(2026, 12, 15), date(2026, 9, 30)),
    ("year", date(2026, 12, 15), date(2025, 12, 31)),
    ("d0", date(2026, 12, 15), date(2026, 3, 31)),
    ("d0", date(2027, 3, 31), date(2027, 3, 31)),
    ("d1", date(2026, 12, 15), date(2025, 8, 14)),
    ("d2", date(2027, 12, 1), date(2027, 2, 28)),
])
def test_quick_choice_takes_the_last_reached_day(pick: str, today: date, expected: date) -> None:
    dates = [{"name": "a", "day": "03-31"}, {"name": "b", "day": "2025-08-14"}, {"name": "c", "day": "02-29"}]
    assert page.pick_day(pick, today, dates) == expected


def test_a_one_time_date_in_the_future_cannot_be_picked() -> None:
    assert page.pick_day("d0", date(2026, 1, 1), [{"name": "a", "day": "2026-08-14"}]) is None


def test_arrows_step_in_the_kind_of_the_active_choice() -> None:
    dates = [{"name": "a", "day": "03-31"}]
    assert page.neighbour(date(2026, 11, 30), "month", -1, dates) == date(2026, 10, 31)
    assert page.neighbour(date(2026, 10, 31), "month", 1, dates) == date(2026, 11, 30)
    assert page.neighbour(date(2026, 9, 30), "quarter", -1, dates) == date(2026, 6, 30)
    assert page.neighbour(date(2025, 12, 31), "year", -1, dates) == date(2024, 12, 31)
    assert page.neighbour(date(2026, 3, 31), "d0", -1, dates) == date(2025, 3, 31)
    assert page.neighbour(date(2026, 5, 1), "", 1, dates) == date(2026, 5, 2)


def test_a_chosen_time_includes_its_minute_and_never_lies_in_the_future() -> None:
    moment = page.resolve_moment({"date": "2026-12-01", "time": "08:15"}, [], NOW)
    assert moment.before_ts == datetime(2026, 12, 1, 8, 16, tzinfo=TZ).timestamp()
    today = page.resolve_moment({"date": "2026-12-15"}, [], NOW)
    assert today.before_ts == pytest.approx(NOW.timestamp(), abs=2)
    future = page.resolve_moment({"date": "2027-05-01"}, [], NOW)
    assert (future.day, future.is_now) == (date(2026, 12, 15), True)
    broken = page.resolve_moment({"date": "gestern", "time": "99:99"}, [], NOW)
    assert broken.is_now


# --- Anzeige ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("value", "decimals", "expected"), [
    (12345.6789, None, ("12345", "678")), (4321.089, 2, ("4321", "08")), (100.0, None, ("100", "")),
    (100.0, 2, ("100", "00")), (-1.239, 2, ("-1", "23")), (0.29, 2, ("0", "29")),
])
def test_values_are_cut_off_not_rounded(value: float, decimals: int | None, expected: tuple[str, str]) -> None:
    assert page.truncate(value, decimals) == expected


def test_row_shows_value_time_copy_text_and_what_came_next(tmp_path: Path, index: Index) -> None:
    _counter(index, "sensor.strom", name="Netzbezug")
    _write(tmp_path, index, "sensor.strom", datetime(2026, 11, 30, 16, 42, tzinfo=TZ), 12345.6)
    _write(tmp_path, index, "sensor.strom", datetime(2026, 12, 1, 8, 2, tzinfo=TZ), 12346.0)
    page.save_config(index, {"meters": [{"entity_id": "sensor.strom", "number": "1EMH"}]})
    moment = page.resolve_moment({"pick": "month"}, [], NOW)

    (row,) = page.rows(tmp_path, index, page.load_config(index), moment, TZ, NOW)

    assert (row["name"], row["number"], row["unit"]) == ("Netzbezug", "1EMH", "kWh")
    assert row["value"] == "12.345,6"
    assert row["copy_value"] == "12345,6"
    assert "30.11" in row["measured"] and "16:42" in row["measured"]
    assert row["note"].startswith("nächster Wert") and "+0,4 kWh" in row["note"]


def test_row_says_unchanged_when_the_next_value_is_the_same(tmp_path: Path, index: Index) -> None:
    _counter(index, "sensor.strom")
    _write(tmp_path, index, "sensor.strom", datetime(2026, 11, 30, 16, 0, tzinfo=TZ), 5.0)
    _write(tmp_path, index, "sensor.strom", datetime(2026, 12, 1, 8, 0, tzinfo=TZ), 5.0)
    config = {"meters": [{"entity_id": "sensor.strom", "number": ""}], "dates": []}

    (row,) = page.rows(tmp_path, index, config, page.resolve_moment({"pick": "month"}, [], NOW), TZ, NOW)

    assert row["note"].startswith("unverändert bis")


def test_rows_are_padded_so_the_decimal_separators_line_up(tmp_path: Path, index: Index) -> None:
    values = {"sensor.drei": 1.125, "sensor.eine": 2167.2, "sensor.ganz": 40.0}
    for entity_id, value in values.items():
        _counter(index, entity_id)
        _write(tmp_path, index, entity_id, datetime(2026, 11, 30, 12, 0, tzinfo=TZ), value)
    _counter(index, "sensor.leer")
    config = {"meters": [{"entity_id": e, "number": ""} for e in (*values, "sensor.leer")], "dates": []}

    rows = page.rows(tmp_path, index, config, page.resolve_moment({"pick": "month"}, [], NOW), TZ, NOW)

    # Unsichtbarer Platzhalter: angezeigt und kopiert wird weiterhin nur, was gemessen wurde.
    assert [row["pad"] for row in rows] == ["", "00", ",000", ""]
    assert [row["value"] for row in rows] == ["1,125", "2.167,2", "40", None]


def test_rows_without_a_reading_say_why(tmp_path: Path, index: Index) -> None:
    _counter(index, "sensor.neu")
    _counter(index, "sensor.leer")
    _write(tmp_path, index, "sensor.neu", datetime(2026, 12, 3, 10, 0, tzinfo=TZ), 1.0)
    config = {"meters": [{"entity_id": e, "number": ""} for e in ("sensor.neu", "sensor.leer", "sensor.weg")], "dates": []}

    neu, leer, weg = page.rows(tmp_path, index, config, page.resolve_moment({"pick": "month"}, [], NOW), TZ, NOW)

    assert neu["value"] is None and neu["note"].startswith("Archiv beginnt") and "03.12" in neu["note"]
    assert leer["note"] == "Noch keine Werte"
    assert weg["note"] == "Nicht mehr im Archiv" and weg["name"] == "sensor.weg"


# --- Mitziehen ----------------------------------------------------------------------------------------------------


def test_moving_records_takes_the_list_entry_along(tmp_path: Path, index: Index) -> None:
    _counter(index, "sensor.alt")
    _counter(index, "sensor.neu")
    _write(tmp_path, index, "sensor.alt", datetime(2026, 12, 1, tzinfo=TZ), 1.0)
    page.save_config(index, {"meters": [{"entity_id": "sensor.alt", "number": "7"}]})

    entity_migration.execute_migration(tmp_path, index, "sensor.alt", "sensor.neu", TZ, post_action="delete")

    assert page.load_config(index)["meters"] == [{"entity_id": "sensor.neu", "number": "7"}]


def test_menu_entry_needs_a_counter(index: Index) -> None:
    assert index.has_counter_entities() is False
    _counter(index, "sensor.strom")
    assert index.has_counter_entities() is True


# --- Routen ------------------------------------------------------------------------------------------------------


def test_the_page_and_saving_work_through_the_app() -> None:
    from fastapi.testclient import TestClient

    from app import main

    client = TestClient(main.app)
    main.index.get_or_create_entity("sensor.pytest_zaehlerstand", "sensor", "total_increasing", "kWh")
    try:
        empty = client.get("/zaehlerstaende")
        assert empty.status_code == 200 and "Zähler auswählen" in empty.text

        saved = client.post("/zaehlerstaende/config", json={
            "meters": [{"entity_id": "sensor.pytest_zaehlerstand", "number": "<b>7</b>"}],
            "dates": [{"name": "O'Brien \"A\"", "day": "03-31"}],
        })
        assert saved.status_code == 200
        assert client.post("/zaehlerstaende/config", json={"meters": [{"entity_id": "sensor.gibt_es_nicht"}]}).status_code == 422

        for query in ("", "?pick=month", "?pick=d0", "?date=2026-01-31&time=08:00", "?pick=quatsch&date=x"):
            response = client.get("/zaehlerstaende" + query)
            assert response.status_code == 200, query
            assert "<b>7</b>" not in response.text and "&lt;b&gt;7&lt;/b&gt;" in response.text
        assert "/zaehlerstaende" in client.get("/dashboards").text
        # Neben dem Menüpunkt hat die Seite eine feste Karte in der Dashboard-Übersicht.
        overview = client.get("/dashboards").text
        card = overview[overview.index('id="meter-pin-card"'):][:1500]
        assert 'href="zaehlerstaende"' in card and "1 Zähler" in card
        # Zähler wählt man mit dem Picker der App, nicht mit dem Auswahlfeld des Browsers.
        html = client.get("/zaehlerstaende").text
        dialog = html[html.index('<dialog class="detail-dialog meter-editor"'):html.index("</dialog>")]
        assert "entityPicker(" in dialog and "<select" not in dialog
        assert "js/entity-picker.js" in html
        # Die Attribute der Bedienung müssen als Ganzes beim Browser ankommen (tojson in "…" schnitte sie ab).
        for name, value in _attributes(client.get("/zaehlerstaende?date=2026-01-31").text, ("x-data", "@change")):
            if value.startswith(("meterReadings", "calendarPicker", "openTime")):
                assert value.endswith(")"), (name, value)
    finally:
        main.index.set_setting(page.SETTING, "")


def _attributes(html: str, names: tuple[str, ...]) -> list[tuple[str, str]]:
    from html.parser import HTMLParser

    found: list[tuple[str, str]] = []

    class Parser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            found.extend((name, value or "") for name, value in attrs if name in names)

    Parser().feed(html)
    return found


# --- Befunde aus dem Review ----------------------------------------------------------------------------------------


def test_now_does_not_read_the_month_again_looking_for_later_values(
    tmp_path: Path, index: Index, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _counter(index, "sensor.still")
    _write(tmp_path, index, "sensor.still", datetime(2026, 12, 15, 3, 0, tzinfo=TZ), 1.0)
    monkeypatch.setattr(meter_reading.cleanup, "iter_raw_rows", lambda *a, **k: pytest.fail("unnötig gelesen"))
    config = {"meters": [{"entity_id": "sensor.still", "number": ""}], "dates": []}

    (row,) = page.rows(tmp_path, index, config, page.resolve_moment({}, [], NOW), TZ, NOW)

    assert row["value"] == "1"


@pytest.mark.parametrize("value", [1e25, 3.4028235e38, -1e30])
def test_an_extreme_value_does_not_break_the_page(value: float) -> None:
    whole, fraction = page.truncate(value, 2)
    assert float(whole) == pytest.approx(value) and fraction == "00"


def test_float_noise_does_not_cost_a_digit() -> None:
    assert page.truncate(1.1289999999999998, 3) == ("1", "129")


def test_a_listed_entry_that_stopped_being_a_counter_does_not_block_saving(index: Index) -> None:
    _counter(index, "sensor.wechsel")
    page.save_config(index, {"meters": [{"entity_id": "sensor.wechsel"}]})
    index.get_or_create_entity("sensor.wechsel", "sensor", "measurement", "kWh", on_type_change=lambda *_: None)

    page.save_config(index, {"meters": [{"entity_id": "sensor.wechsel"}], "dates": [{"name": "a", "day": "03-31"}]})

    assert page.load_config(index)["dates"]


@pytest.mark.parametrize("entity_id", [["x"], {"a": 1}, 5, None])
def test_a_wrong_type_is_rejected_as_invalid_input(index: Index, entity_id: object) -> None:
    with pytest.raises(ValueError):
        page.save_config(index, {"meters": [{"entity_id": entity_id}]})


def test_arrows_leave_a_one_time_date(tmp_path: Path, index: Index) -> None:
    page.save_config(index, {"dates": [{"name": "Einzug", "day": "2025-08-14"}]})

    context = page.context(tmp_path, index, {"pick": "d0"}, TZ, NOW)

    assert "pick" not in context["previous_url"] and "date=2025-08-13" in context["previous_url"]


# --- Oberfläche nach Richtung A: App-Tabelle, Auswahl aus dem Energiedashboard ------------------------------------


def test_row_splits_the_measured_time_like_the_entity_list(tmp_path: Path, index: Index) -> None:
    _counter(index, "sensor.strom")
    _write(tmp_path, index, "sensor.strom", datetime(2026, 11, 30, 16, 42, tzinfo=TZ), 5.0)
    config = {"meters": [{"entity_id": "sensor.strom", "number": ""}], "dates": []}

    (row,) = page.rows(tmp_path, index, config, page.resolve_moment({"pick": "month"}, [], NOW), TZ, NOW)

    assert (row["date"], row["time"]) == ("30.11.2026", "16:42")


def test_energy_meters_come_grouped_with_their_role(index: Index, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import energiedashboard_routes

    for entity_id in ("sensor.bezug", "sensor.pv", "sensor.laden", "sensor.box"):
        _counter(index, entity_id)
    config = {"netzbezug": "sensor.bezug", "einspeisung": "sensor.fehlt", "erzeuger": [{"entity_id": "sensor.pv"}],
              "speicher": [{"laden_entity_id": "sensor.laden"}], "verbraucher": [{"entity_id": "sensor.box"}, {"entity_id": "sensor.pv"}]}
    monkeypatch.setattr(energiedashboard_routes, "_load_config", lambda _index: config)

    groups = page.energy_groups(index)

    # Jeder Zähler steht einmal, in seiner ersten Rolle; Unbekanntes und leere Gruppen fallen weg.
    assert [(g["key"], [(m["entity_id"], m["role"]) for m in g["meters"]]) for g in groups] == [
        ("netz", [("sensor.bezug", "Bezug")]),
        ("erzeuger", [("sensor.pv", "Erzeugung")]),
        ("speicher", [("sensor.laden", "Laden")]),
        ("verbraucher", [("sensor.box", "Verbrauch")]),
    ]


def test_the_page_is_an_app_table_and_shows_only_columns_with_content(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from app import energiedashboard_routes, main

    client = TestClient(main.app)
    ids = ("sensor.pytest_ui_a", "sensor.pytest_ui_b")
    for entity_id in ids:
        main.index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
    monkeypatch.setattr(energiedashboard_routes, "_load_config", lambda _index: {"netzbezug": ids[0]})
    try:
        # Leerzustand: auf der Seite nur die Startkarte, die Auswahlliste erst im Dialog.
        empty = client.get("/zaehlerstaende").text
        first = empty[:empty.index("<dialog")]
        assert "meter-start" in first and "Zähler auswählen …" in first and "Andere Zähler wählen …" in first
        assert "sel-table" not in first and "entityPicker(" not in first
        dialog = empty[empty.index('<dialog class="detail-dialog meter-energy"'):]
        assert 'class="dt sel-table"' in dialog and "entityPicker(" in dialog
        # Der Knopf für Zähler außerhalb des Energiedashboards muss ins Auge fallen und sagt, wofür er da ist.
        assert "meter-accent" in dialog and "Wasser, Gas und alles außerhalb des Energiedashboards" in dialog

        page.save_config(main.index, {"meters": [{"entity_id": ids[0]}]})
        one = client.get("/zaehlerstaende").text
        assert 'class="dt meter-dt"' in one and "js/table-cards.js" in one
        table = one[one.index('class="dt meter-dt"'):one.index("</table>")]
        assert "<th>Zählernummer</th>" not in table and "Alle kopieren" not in one
        assert "+ Stichtag</button>" not in one[:one.index("<dialog")]
        assert 'type="time"' in one

        page.save_config(main.index, {"meters": [{"entity_id": ids[0], "number": "1EMH"}, {"entity_id": ids[1]}]})
        two = client.get("/zaehlerstaende").text
        table = two[two.index('class="dt meter-dt"'):two.index("</table>")]
        assert "<th>Zählernummer</th>" in table and "Alle kopieren" in two

        energy = client.get("/zaehlerstaende/energy").json()
        (meter,) = energy["groups"][0]["meters"]
        assert (meter["entity_id"], meter["role"], meter["unit"]) == (ids[0], "Bezug", "kWh")
        assert "value" in meter
        assert client.post("/zaehlerstaende/from-energy").status_code in (404, 405)
    finally:
        main.index.set_setting(page.SETTING, "")


# --- Dialog mit Reitern --------------------------------------------------------------------------------------------


def test_the_dialog_is_named_after_what_it_edits_and_has_two_tabs() -> None:
    from fastapi.testclient import TestClient

    from app import main

    client = TestClient(main.app)
    main.index.get_or_create_entity("sensor.pytest_tabs", "sensor", "total_increasing", "kWh")
    try:
        page.save_config(main.index, {"meters": [{"entity_id": "sensor.pytest_tabs"}]})
        html = client.get("/zaehlerstaende").text
    finally:
        main.index.set_setting(page.SETTING, "")
    assert "Zählerstände bearbeiten" not in html and "Liste bearbeiten" not in html
    assert html.count("Zähler und Stichtage") == 2  # Knopf der Seite und Überschrift des Dialogs
    dialog = html[html.index('<dialog class="detail-dialog meter-editor"'):html.index("</dialog>")]
    assert dialog.count('class="entity-tab"') == 2 and "meter-date-dt" not in dialog
    # Zeilen mit Griff wie im Räume-Dialog statt Tabelle; die Pfeile bleiben, weil Ziehen am Handy nicht geht.
    assert "<table" not in dialog and "meter-grip" in dialog and 'draggable="true"' in dialog
    assert "Die Reihenfolge gilt für die Tabelle und zum Kopieren." in dialog and dialog.count("meter-addbtn") >= 2


_EDITOR = r"""
const make = new Function('t', 'fetch', 'location', require('fs').readFileSync(process.argv[1], 'utf8') + '; return meterReadings;');
const sent = [];
const meterReadings = make(
  (text) => text,
  (url, options) => { sent.push(JSON.parse(options.body)); return Promise.resolve({ok: true}); },
  {search: ''});
const config = {meters: [], dates: [{name: 'Abrechnung', day: '03-31'}, {name: 'Einzug', day: '2025-08-14'}]};
const page = meterReadings('', config, [{entity_id: 'sensor.a', label: 'A'}, {entity_id: 'sensor.b', label: 'B'}], '');
page.$refs = {editor: {showModal() {}}};
page.openEditor();
const opened = page.dates.map(d => ({yearly: d.yearly, day: d.day, month: d.month, date: d.date}));
page.save();
page.setYearly(page.dates[0], false);
page.setYearly(page.dates[1], true);
const switched = page.dates.map(d => ({day: d.day, month: d.month, date: d.date}));
page.groups = [{key: 'netz', meters: [{entity_id: 'sensor.a'}]}];
page.intoEditor = false;
page.addExtra('sensor.b');
page.addExtra('sensor.a');
page.takeGrid();
page.meters = [{entity_id: 'a'}, {entity_id: 'b'}, {entity_id: 'c'}];
page.dragStart(0, {dataTransfer: {setData() {}}, target: {closest: () => null}});
page.dropOn(2);
page.dropOn(0);
const dragged = page.meters.map(m => m.entity_id);
console.log(JSON.stringify({dragged, grid: sent[1].meters, opened, sent: sent[0].dates, switched, picked: page.picked, extras: page.extras.map(m => m.entity_id), values: page.extras.map(m => m.value === null)}));
"""


def test_yearly_dates_are_edited_as_day_and_month_without_a_year() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node fehlt")
    script = APP / "static" / "js" / "pages" / "meter_readings.js"
    done = subprocess.run([node, "-e", _EDITOR, str(script)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)

    assert result["opened"] == [
        {"yearly": True, "day": "31", "month": 3, "date": ""},
        {"yearly": False, "day": "14", "month": 8, "date": "2025-08-14"},
    ]
    # Das Speicherformat bleibt: MM-DD jährlich, volles Datum einmalig.
    assert result["sent"] == [{"name": "Abrechnung", "day": "03-31"}, {"name": "Einzug", "day": "2025-08-14"}]
    year = date.today().year
    assert result["switched"] == [
        {"day": "31", "month": 3, "date": f"{year}-03-31"},
        {"day": "14", "month": 8, "date": "2025-08-14"},
    ]
    # Ein Zähler aus den Gruppen wird dort angekreuzt, ein anderer kommt unter „Weitere“ dazu.
    assert result["picked"] == ["sensor.b", "sensor.a"] and result["extras"] == ["sensor.b"]
    # „Übernehmen“ auf der Startkarte nimmt nur die Netzzähler, nicht die Häkchen aus dem Dialog.
    assert result["grid"] == [{"entity_id": "sensor.a", "number": ""}]
    # Ziehen verschiebt einmal; ein Ablegen ohne laufendes Ziehen tut nichts.
    assert result["dragged"] == ["b", "c", "a"]
    assert result["values"] == [True]  # ohne Stand steht in der Zelle „—“, nicht nichts


_FOLDS = r"""
const make = new Function('t', 'fetch', 'location', require('fs').readFileSync(process.argv[1], 'utf8') + '; return meterReadings;');
const groups = JSON.parse(process.argv[2]);
const page = make((text) => text, () => Promise.resolve({ok: true, json: () => Promise.resolve({groups})}), {search: ''})(
  '', {meters: [], dates: []}, [{entity_id: 'sensor.w', label: 'Wasser'}], '');
page.loadGroups().then(() => {
  const start = page.shownGroups.filter(g => page.isOpen(g)).map(g => g.key);
  page.toggleFold('netz');
  page.addExtra('sensor.w');
  console.log(JSON.stringify({start, after: page.shownGroups.filter(g => page.isOpen(g)).map(g => g.key)}));
});
"""


@pytest.mark.parametrize("keys, start, after", [
    (["netz", "erzeuger"], ["netz"], ["weitere"]),
    (["erzeuger", "speicher"], ["erzeuger"], ["erzeuger", "netz", "weitere"]),  # ohne Netz: die erste Gruppe
])
def test_only_the_grid_group_starts_unfolded(keys: list[str], start: list[str], after: list[str]) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node fehlt")
    groups = [{"key": key, "meters": [{"entity_id": "sensor." + key}]} for key in keys]
    script = APP / "static" / "js" / "pages" / "meter_readings.js"
    done = subprocess.run([node, "-e", _FOLDS, str(script), json.dumps(groups)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)

    assert result["start"] == start
    # Ein selbst hinzugefügter Zähler muss zu sehen sein.
    assert [key for key in result["after"] if key != "netz"] == [key for key in after if key != "netz"]


# --- Änderung und Verlauf -----------------------------------------------------------------------------------------


def _monthly(tmp_path: Path, index: Index, entity_id: str = "sensor.verlauf") -> None:
    """Stand zu jedem Monatsende Okt 2024 bis Nov 2026: 2025 je 100, 2026 je 110 Zuwachs; dazu 50 im Dezember."""
    _counter(index, entity_id)
    value = 1000.0
    for number in range(10, 36):
        year, month = 2024 + (number - 1) // 12, (number - 1) % 12 + 1
        value += 110 if year == 2026 else 100
        _write(tmp_path, index, entity_id, datetime.combine(page._month_end(year, month), datetime.min.time(), TZ).replace(hour=23), value)
    _write(tmp_path, index, entity_id, datetime(2026, 12, 14, 8, 0, tzinfo=TZ), value + 50)
    page.save_config(index, {"meters": [{"entity_id": entity_id}], "dates": [{"name": "a", "day": "03-31"}]})


def _view(tmp_path: Path, index: Index, **params) -> tuple[dict, dict]:
    data = page.context(tmp_path, index, params, TZ, NOW)
    return data, data["rows"][0]


def test_a_month_end_shows_the_consumption_and_the_year_before(tmp_path: Path, index: Index) -> None:
    _monthly(tmp_path, index)
    data, row = _view(tmp_path, index, pick="month")

    assert (data["since_label"], data["span_label"]) == ("Seit 31.10.2026", "12 Monate")
    assert (row["change"], row["compare"], data["period_note"]) == ("+110", "▲ +10 % zum Vorjahr", "")
    assert len(row["history"]) == 12 and len(row["bars"]) == 12
    newest, oldest = row["history"][0], row["history"][-1]
    assert (newest["date"], newest["change"], newest["percent"], newest["bar"]) == ("30.11.2026", "+110", "▲ +10 %", 100)
    assert (oldest["date"], oldest["change"], oldest["percent"]) == ("31.12.2025", "+100", "± 0 %")
    assert [row["bars"][i]["height"] for i in (0, -1)] == [91, 100]
    assert row["bars"][-1]["title"] == "30.11.2026: +110 kWh"


def test_a_running_month_is_compared_with_the_same_part_a_year_before(tmp_path: Path, index: Index) -> None:
    _monthly(tmp_path, index)
    _write(tmp_path, index, "sensor.verlauf", datetime(2025, 12, 14, 8, 0, tzinfo=TZ), 2440.0)

    data, row = _view(tmp_path, index)

    assert (data["since_label"], data["period_note"]) == ("Seit 30.11.2026", "läuft noch")
    assert (row["change"], row["compare"], row["history"][0]["percent"]) == ("+50", "▲ +25 % zum Vorjahr", "▲ +25 %")


@pytest.mark.parametrize(("config", "tone"), [
    ({"netzbezug": "sensor.verlauf"}, "bad"), ({"einspeisung": "sensor.verlauf"}, "good"),
    ({"erzeuger": [{"entity_id": "sensor.verlauf"}]}, "good"), ({"verbraucher": [{"entity_id": "sensor.verlauf"}]}, "bad"),
    ({}, ""),
])
def test_the_colour_says_whether_more_is_good(
    tmp_path: Path, index: Index, monkeypatch: pytest.MonkeyPatch, config: dict, tone: str,
) -> None:
    from app import energiedashboard_routes

    monkeypatch.setattr(energiedashboard_routes, "_load_config", lambda _index: config)
    _monthly(tmp_path, index)

    _, row = _view(tmp_path, index, pick="month")

    assert (row["tone"], row["history"][0]["tone"]) == (tone, tone)


@pytest.mark.parametrize(("gain", "text"), [
    (1088.342, "+1.088"), (99.96, "+100"), (50.04, "+50"), (2.841, "+2,84"), (0.04, "+0,04"), (0.24, "+0,24"), (-0.01, "−0,01"), (0.0, "0"),
])
def test_a_change_is_shown_with_fewer_digits_than_a_reading(tmp_path: Path, index: Index, gain: float, text: str) -> None:
    _counter(index, "sensor.klein")
    _write(tmp_path, index, "sensor.klein", datetime(2026, 10, 31, 23, 0, tzinfo=TZ), 2000.0)
    _write(tmp_path, index, "sensor.klein", datetime(2026, 11, 30, 23, 0, tzinfo=TZ), 2000.0 + gain)
    page.save_config(index, {"meters": [{"entity_id": "sensor.klein"}]})

    _, row = _view(tmp_path, index, pick="month")

    assert row["change"] == text


def test_the_span_follows_the_active_choice(tmp_path: Path, index: Index) -> None:
    _monthly(tmp_path, index)
    quarter, row = _view(tmp_path, index, pick="quarter")
    assert (quarter["since_label"], quarter["span_label"], row["change"]) == ("Seit 30.06.2026", "8 Quartale", "+330")
    year, row = _view(tmp_path, index, pick="year")
    assert (year["since_label"], year["span_label"], row["change"]) == ("Seit 31.12.2024", "5 Jahre", "+1.200")
    own, row = _view(tmp_path, index, pick="d0")
    assert (own["since_label"], own["span_label"], row["change"]) == ("Seit 31.03.2025", "5 Jahre", "+1.230")
    # Vor dem Archivbeginn gibt es nichts zu zeigen.
    assert [entry["date"] for entry in row["history"]] == ["31.03.2026", "31.03.2025"]


def test_a_reset_counts_like_in_the_rest_of_the_app(tmp_path: Path, index: Index) -> None:
    _counter(index, "sensor.neu")
    for day, value in ((datetime(2026, 11, 30, 23, 0), 900.0), (datetime(2026, 12, 5, 12, 0), 0.0),
                       (datetime(2026, 12, 10, 12, 0), 1000.0)):
        _write(tmp_path, index, "sensor.neu", day.replace(tzinfo=TZ), value)
    page.save_config(index, {"meters": [{"entity_id": "sensor.neu"}]})

    _, row = _view(tmp_path, index)

    assert row["change"] == "+1.000"


def test_an_archived_month_with_a_reset_uses_the_rollup(tmp_path: Path, index: Index) -> None:
    _counter(index, "sensor.alt")
    for day, value in ((datetime(2026, 10, 31, 23, 0), 900.0), (datetime(2026, 11, 30, 23, 0), 5.0)):
        _write(tmp_path, index, "sensor.alt", day.replace(tzinfo=TZ), value)
    rotate.rotate_all_stale(tmp_path, index, TZ, now=NOW)
    page.save_config(index, {"meters": [{"entity_id": "sensor.alt"}]})

    _, row = _view(tmp_path, index, pick="month")

    assert (row["change"], row["history"][0]["bar"]) == ("+5", 100)


@pytest.mark.parametrize("rotated", [False, True])
def test_the_increase_is_the_same_before_and_after_archiving(tmp_path: Path, index: Index, rotated: bool) -> None:
    _monthly(tmp_path, index)
    if rotated:
        rotate.rotate_all_stale(tmp_path, index, TZ, now=NOW)
    for pick, change in (("month", "+110"), ("quarter", "+330"), ("year", "+1.200"), ("d0", "+1.230")):
        assert _view(tmp_path, index, pick=pick)[1]["change"] == change, pick


def test_a_gap_is_not_reported_as_a_saving(tmp_path: Path, index: Index) -> None:
    _counter(index, "sensor.still")
    for month in range(8, 32):  # Aug 2024 bis Jul 2026, danach verstummt
        year, number = 2024 + (month - 1) // 12, (month - 1) % 12 + 1
        _write(tmp_path, index, "sensor.still",
               datetime.combine(page._month_end(year, number), datetime.min.time(), TZ).replace(hour=23), 100.0 * month)
    page.save_config(index, {"meters": [{"entity_id": "sensor.still"}]})

    _, row = _view(tmp_path, index, pick="month")

    assert (row["compare"], row["tone"], row["history"][0]["percent"]) == ("Datenlücke", "", "Lücke")


@pytest.mark.parametrize(("params", "note"), [
    ({}, "läuft noch"), ({"pick": "month"}, ""), ({"date": "2026-12-05"}, "Teilzeitraum"),
    ({"pick": "month", "date": "2026-11-30", "time": "12:00"}, "Teilzeitraum"),
])
def test_only_a_period_reaching_now_is_called_running(tmp_path: Path, index: Index, params: dict, note: str) -> None:
    _monthly(tmp_path, index)
    assert _view(tmp_path, index, **params)[0]["period_note"] == note


def test_a_huge_percentage_is_capped() -> None:
    assert page._percent_text(299900) == "▲ > 999 %"


def test_a_meter_that_started_in_the_period_says_since_when(tmp_path: Path, index: Index) -> None:
    _counter(index, "sensor.jung")
    _write(tmp_path, index, "sensor.jung", datetime(2026, 12, 3, 8, 0, tzinfo=TZ), 7.0)
    page.save_config(index, {"meters": [{"entity_id": "sensor.jung"}]})

    data, row = _view(tmp_path, index)

    assert (row["change"], row["since"], data["has_history"]) == (None, "erst seit 03.12.2026", True)


def test_a_time_still_to_come_means_now() -> None:
    moment = page.resolve_moment({"date": "2026-12-15", "time": "23:00"}, [], NOW)
    assert (moment.time, moment.is_now) == ("", True)


def test_the_repeated_hour_means_its_second_pass() -> None:
    moment = page.resolve_moment({"date": "2026-10-25", "time": "02:30"}, [], NOW)
    assert moment.before_ts == datetime(2026, 10, 25, 2, 30, fold=1, tzinfo=TZ).timestamp() + 60


def test_a_value_stamped_at_midnight_belongs_to_the_day_before(tmp_path: Path, index: Index) -> None:
    # Zusammengefasste Werte tragen das Ende ihres Fensters.
    _counter(index, "sensor.stunde")
    _write(tmp_path, index, "sensor.stunde", datetime(2026, 8, 15, 0, 0, tzinfo=TZ), 42.0)
    reading = meter_reading.reading_at(
        tmp_path, index, "sensor.stunde", meter_reading.end_of_day(date(2026, 8, 14), TZ), TZ, now=NOW)
    assert reading is not None and reading.value == 42.0


def test_the_change_columns_and_the_history_appear_in_the_page() -> None:
    from fastapi.testclient import TestClient

    from app import main

    client = TestClient(main.app)
    entity_id = "sensor.pytest_meter_history"
    main.index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
    try:
        page.save_config(main.index, {"meters": [{"entity_id": entity_id}]})
        # Ohne Werte keine leeren Spalten.
        assert "meter-detail" not in client.get("/zaehlerstaende").text

        for days, value in ((70, 100.0), (40, 150.0), (1, 210.0)):
            at = datetime.now(main.TZ) - timedelta(days=days)
            hotbuffer.append(main.DATA_DIR, entity_id, at.timestamp(), value, main.TZ)
            main.index.record_write(entity_id, at.timestamp(), value)
        html = client.get("/zaehlerstaende").text
        assert "meter-detail" in html and 'class="meter-spark"' in html and "Seit " in html
        assert 'data-cards="off"' in html and "toggleRow" in html
        assert "▸" in html and 'class="meter-slot" title="' in html
        # Am Handy stehen Messzeit und Hinweis unter dem Stand; die Balken sind vorlesbar.
        assert "meter-m-info" in html and 'role="img" aria-label="' in html
        assert "<th class=\"meter-right\">Zählerstand</th>" in html and "<th>Zählername</th>" in html
    finally:
        main.index.set_setting(page.SETTING, "")


def test_copying_twice_does_not_keep_the_done_label() -> None:
    script = (APP / "static/js/pages/meter_readings.js").read_text()
    program = script + """
    const timers = [];
    global.t = s => s; global.window = {isSecureContext: true};
    global.setTimeout = fn => timers.push(fn) - 1; global.clearTimeout = id => { timers[id] = null; };
    Object.defineProperty(global, 'navigator', {value: {clipboard: {writeText: async () => {}}}});
    const page = meterReadings('', {meters: [], dates: []}, [], '');
    const button = {textContent: 'Alle kopieren', dataset: {done: 'Kopiert'}, classList: {add() {}, remove() {}}};
    (async () => {
      await page.copy('x', button); await page.copy('x', button);
      timers.filter(Boolean).forEach(fn => fn());
      console.log(button.textContent);
    })();
    """
    node = shutil.which("node")
    if node is None:
        pytest.skip("node fehlt")
    out = subprocess.run([node, "-e", program], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "Alle kopieren"


@pytest.mark.parametrize("anchor,expected", [
    # Platz darunter: alle Monate passen.
    ({"top": 200, "bottom": 236, "left": 500, "width": 130}, {"top": 240, "left": 500, "width": 160, "maxHeight": 390}),
    # Unten knapp: nach oben klappen.
    ({"top": 600, "bottom": 636, "left": 500, "width": 180}, {"top": 206, "left": 500, "width": 180, "maxHeight": 390}),
    # Niedriges Fenster: so hoch wie möglich, Rest wird gescrollt. Rechts nicht aus dem Fenster.
    ({"top": 100, "bottom": 136, "left": 950, "width": 130}, {"top": 140, "left": 832, "width": 160, "maxHeight": 152}),
])
def test_the_month_list_floats_next_to_its_button(anchor: dict, expected: dict) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node fehlt")
    view = {"width": 1000, "height": 300 if anchor["top"] == 100 else 800}
    script = (APP / "static/js/pages/meter_readings.js").read_text()
    program = script + f"\nconsole.log(JSON.stringify(meterListPlace({json.dumps(anchor)}, 390, {json.dumps(view)})));"
    out = subprocess.run([node, "-e", program], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == expected


def test_a_long_search_list_floats_no_higher_than_its_cap() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node fehlt")
    script = (APP / "static/js/pages/meter_readings.js").read_text()
    program = script + """
    global.t = s => s; global.window = {innerWidth: 1000, innerHeight: 900};
    const list = {style: {}, scrollHeight: 2000};
    const button = {getBoundingClientRect: () => ({top: 100, bottom: 140, left: 200, width: 360})};
    meterReadings('', {meters: [], dates: []}, [], '').placeList(button, list, 320);
    console.log(JSON.stringify(list.style));
    """
    out = subprocess.run([node, "-e", program], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == {"top": "144px", "left": "200px", "width": "360px", "maxHeight": "320px"}


def test_the_meter_search_in_the_dialog_floats() -> None:
    html = (APP / "templates/meter_readings.html").read_text()
    assert "dd-picker-popover-alpine meter-float" in html and 'x-ref="list"' in html


def test_the_meter_search_in_the_energy_dialog_floats_too() -> None:
    html = (APP / "templates/meter_readings.html").read_text()
    assert html.count("dd-picker-popover-alpine meter-float") == 2


def test_a_wider_list_stays_inside_a_phone_screen() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node fehlt")
    script = (APP / "static/js/pages/meter_readings.js").read_text()
    anchor = {"top": 200, "bottom": 236, "left": 44, "width": 287}
    program = script + f"\nconsole.log(JSON.stringify(meterListPlace({json.dumps(anchor)}, 320, {{width: 375, height: 800}}, 360)));"
    out = subprocess.run([node, "-e", program], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == {"top": 240, "left": 8, "width": 359, "maxHeight": 320}
