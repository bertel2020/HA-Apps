"""Mehrere Zähler für Netzbezug und Einspeisung: Alle Ansichten rechnen mit der Summe.

Der erste Zähler steht wie bisher in ``netzbezug``/``einspeisung``, weitere in ``netzbezug_weitere``/``einspeisung_weitere``.
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import json
from types import SimpleNamespace

import pytest

try:
    from test_energiedashboard_flow import TZ, _Anlage, _beispielanlage, _FesteUhr, _ts, ed, hotbuffer, tmp  # noqa: F401 — tmp ist eine Fixture
    from test_energiedashboard_tile import _client
    from test_price_before_window_and_units import _tarif_vor_dem_fenster
    from app import energie_langzeit as lz
    from app import entity_usage
    from app.storage.query import QueryReadCache

    _AVAILABLE = True
except ImportError:  # pragma: no cover
    _AVAILABLE = False

pytestmark = pytest.mark.skipif(not _AVAILABLE, reason="pyarrow fehlt")


def _zwei_zaehler(tmp):
    """Beispielanlage (Bezug 6, Erzeugung 10, Einspeisung 3) mit einem zweiten Bezugszähler (+4) und einem zweiten
    Einspeisezähler (+1): Bezug 10, Einspeisung 4, Verbrauch 16."""
    a, config = _beispielanlage(tmp)
    a.zaehler("sensor.netz2", (0, 10.0), (12, 11.0), (23, 14.0))
    a.zaehler("sensor.einspeisung2", (0, 5.0), (12, 5.5), (23, 6.0))
    config["netzbezug_weitere"] = [{"entity_id": "sensor.netz2"}]
    config["einspeisung_weitere"] = [{"entity_id": "sensor.einspeisung2"}]
    return a, config


@pytest.fixture()
def anlage(monkeypatch, tmp):  # noqa: F811
    a, config = _zwei_zaehler(tmp)
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    yield a, config
    a.close()


def test_grid_meters_starts_with_the_first_meter_and_drops_empty_and_repeated_ones() -> None:
    config = {"netzbezug": "sensor.a", "netzbezug_weitere": [
        {"entity_id": "sensor.b"}, {"entity_id": ""}, {"entity_id": "sensor.a"}, {"entity_id": "sensor.b"}, {},
    ]}
    assert lz.grid_meters(config, "netzbezug") == ["sensor.a", "sensor.b"]
    assert lz.grid_meters(config, "einspeisung") == []
    assert lz.grid_meters({"netzbezug": "sensor.a"}, "netzbezug") == ["sensor.a"]  # Konfiguration vor dieser Funktion


def test_the_figures_use_the_sum_of_all_grid_meters(anlage) -> None:
    a, config = anlage
    kpi = a.service.compute_flow(config, "day", -1)["kpi"]
    assert kpi["netzbezug"] == pytest.approx(10.0)
    assert kpi["einspeisung"] == pytest.approx(4.0)
    assert kpi["verbrauch"] == pytest.approx(16.0)
    assert kpi["autarkie"] == pytest.approx(37.5)
    assert kpi["eigenverbrauch"] == pytest.approx(60.0)


def test_the_flow_keeps_one_node_and_links_to_an_entity_only_with_one_meter(anlage) -> None:
    a, config = anlage
    flow = a.service.compute_flow(config, "day", -1)
    nodes = {n["name"]: n for n in flow["nodes"]}
    assert nodes["Netzbezug"]["value"] == pytest.approx(10.0) and nodes["Netzbezug"]["entity_id"] is None
    assert nodes["Netzbezug"]["tile"] == "netzbezug" and nodes["Einspeisung"]["tile"] == "einspeisung"
    share = next(i for i in flow["versorgung_breakdown"] if i["name"] == "Netzbezug")
    assert share["value"] == pytest.approx(10.0) and share["entity_id"] is None

    config.update(netzbezug_weitere=[], einspeisung_weitere=[])
    nodes = {n["name"]: n for n in a.service.compute_flow(config, "day", -1)["nodes"]}
    assert nodes["Netzbezug"]["entity_id"] == "sensor.netz" and "tile" not in nodes["Netzbezug"]


def test_without_the_new_keys_nothing_changes(monkeypatch, tmp) -> None:  # noqa: F811
    a, config = _beispielanlage(tmp)
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    try:
        mit_leeren_listen = a.service.compute_flow(config, "day", -1)
        alt = {k: v for k, v in config.items() if not k.endswith("_weitere")}
        assert a.service.compute_flow(alt, "day", -1) == mit_leeren_listen
        assert mit_leeren_listen["kpi"]["netzbezug"] == pytest.approx(6.0)
    finally:
        a.close()


def test_wh_and_kwh_meters_add_up(anlage) -> None:
    a, config = anlage
    a.index.get_or_create_entity("sensor.netz_wh", "sensor", "total_increasing", "Wh")
    for stunde, stand in ((0, 1000.0), (23, 3000.0)):
        hotbuffer.append(a.tmp, "sensor.netz_wh", _ts(stunde), stand, TZ)
        a.index.record_write("sensor.netz_wh", _ts(stunde))
    config["netzbezug_weitere"] = [{"entity_id": "sensor.netz_wh"}]
    assert a.service.compute_flow(config, "day", -1)["kpi"]["netzbezug"] == pytest.approx(8.0)


@pytest.mark.parametrize("range_key, offset", [("day", -1), ("month", 0)])
def test_peak_and_off_peak_registers_with_a_switching_price(monkeypatch, tmp, range_key, offset) -> None:  # noqa: F811
    """8 kWh zu 0,40 (6 bis 22 Uhr) und 4 kWh zu 0,20 ergeben 4,00 €."""
    a = _Anlage(tmp)
    a.zaehler("sensor.ht", (0, 100.0), (7, 101.0), (12, 104.0), (21, 108.0), (23, 108.0))
    a.zaehler("sensor.nt", (0, 50.0), (3, 52.0), (5, 53.0), (22.5, 53.5), (23.5, 54.0))
    for eid in ("sensor.ht", "sensor.nt"):
        a.index.set_entity_hourly_rollup(eid, True)
    a.index.get_or_create_entity("sensor.preis", "sensor", "measurement", "EUR/kWh")
    a.index.set_config("sensor.preis", gap_threshold="off")
    for stunde, preis in ((-2, 0.2), (0, 0.2), (6, 0.4), (22, 0.2)):
        hotbuffer.append(tmp, "sensor.preis", _ts(stunde), preis, TZ)
        a.index.record_write("sensor.preis", _ts(stunde))
    config = {**ed._empty_config(), "netzbezug": "sensor.ht", "netzbezug_weitere": [{"entity_id": "sensor.nt"}],
              "kosten": {"preis_netzbezug": "sensor.preis"}}
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    try:
        kpi = a.service.compute_flow(config, range_key, offset)["kpi"]
        assert kpi["netzbezug_cost"] == pytest.approx(4.0, abs=0.01)
        assert kpi["kosten_aufloesung"] == "stunde"
    finally:
        a.close()


def test_a_second_meter_without_values_does_not_change_the_costs(monkeypatch, tmp) -> None:  # noqa: F811
    a, config = _tarif_vor_dem_fenster(tmp)
    a.index.get_or_create_entity("sensor.netz2", "sensor", "total_increasing", "kWh")
    config["netzbezug_weitere"] = [{"entity_id": "sensor.netz2"}]
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    try:
        kpi = a.service.compute_flow(config, "month", 0)["kpi"]
        assert kpi["netzbezug_cost"] == pytest.approx(1.80, abs=0.01) and kpi["kosten_aufloesung"] == "stunde"
    finally:
        a.close()


def test_every_view_shows_the_same_grid_import(anlage) -> None:
    a, config = anlage
    now, cache = _FesteUhr.now(TZ), QueryReadCache()
    service = a.service
    assert service.compute_flow(config, "month", 0)["kpi"]["netzbezug"] == pytest.approx(10.0)
    detail = service._detail_bucket_series(config, "month", 0, now, cache)
    assert sum(detail["netzbezug"].values()) == pytest.approx(10.0)
    assert sum(detail["einspeisung"].values()) == pytest.approx(4.0)
    monat = next(r for r in service._monatsverlauf_for_year(config, 2024, now, cache) if r["name"] == "März")
    assert monat["netzbezug"] == pytest.approx(10.0) and monat["verbrauch"] == pytest.approx(16.0)
    trend = service.compute_trends(config)["autarkie_trend"]
    assert 37.5 in [v for row in trend for v in row["months"]]
    grid = service.compute_heatmap_weekday(config, "month", 0)
    assert sum(v or 0 for row in grid["rows"] for v in row["hours"]) == pytest.approx(16.0, abs=0.05)
    assert lz.role_entities(config)["netzbezug"] == ["sensor.netz", "sensor.netz2"]
    assert lz.role_entities(config)["einspeisung"] == ["sensor.einspeisung", "sensor.einspeisung2"]


def test_all_meters_count_as_used_and_are_checked_by_name(anlage) -> None:
    a, config = anlage
    a.index.set_setting(ed.SETTING_CONFIG, json.dumps(config))
    assert {"sensor.netz2", "sensor.einspeisung2"} <= ed.configured_entity_ids(config)
    assert ed.entity_has_energiedashboard_role(a.index, "sensor.netz2")
    roles = dict(a.service._config_entity_roles(config))
    assert roles["sensor.netz"] == "Netzbezug: sensor.netz" and roles["sensor.netz2"] == "Netzbezug: sensor.netz2"
    usages = entity_usage.find_usages(a.index, ["sensor.netz", "sensor.netz2"])
    assert [len(usages[eid]) for eid in ("sensor.netz", "sensor.netz2")] == [1, 1]


def test_a_silent_meter_is_named_in_the_status(anlage) -> None:
    a, config = anlage
    a.index.get_or_create_entity("sensor.still", "sensor", "total_increasing", "kWh")
    alt = _dt.datetime(2024, 1, 5, tzinfo=TZ).timestamp()
    hotbuffer.append(a.tmp, "sensor.still", alt, 1.0, TZ)
    a.index.record_write("sensor.still", alt)
    config["netzbezug_weitere"] = [{"entity_id": "sensor.still"}]
    text = json.dumps(a.service.compute_flow(config, "day", 0)["quality"], ensure_ascii=False)
    assert "Netzbezug: sensor.still" in text


# --- Kachel-Popup ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("range_key, offset, resolution", [("day", -1, "day"), ("week", 0, "hour")])
def test_the_popup_shows_one_series_per_meter_and_the_previous_period_as_sum(anlage, range_key, offset, resolution) -> None:
    a, config = anlage
    tile = a.service.compute_tile(config, "netzbezug", range_key, offset, resolution=resolution)
    assert tile["entity_id"] is None and tile["total"] == pytest.approx(10.0)
    assert [(s["entity_id"], s["value"], s["share"]) for s in tile["series"]] == [
        ("sensor.netz", pytest.approx(6.0), 60.0), ("sensor.netz2", pytest.approx(4.0), 40.0),
    ]
    assert sum(v or 0 for s in tile["series"] for v in s["values"]) == pytest.approx(10.0)
    assert len(tile["previous"]["values"]) == len(tile["keys"])


def test_the_previous_period_in_the_popup_is_the_sum_of_all_meters(anlage) -> None:
    a, config = anlage
    previous = a.service.compute_tile(config, "netzbezug", "day", 0)["previous"]["values"]
    assert sum(v or 0 for v in previous) == pytest.approx(10.0)


def test_the_popup_of_a_single_meter_stays_as_it_was(anlage) -> None:
    a, config = anlage
    config["netzbezug_weitere"] = []
    tile = a.service.compute_tile(config, "netzbezug", "day", -1)
    assert tile["entity_id"] == "sensor.netz"
    assert [set(s) for s in tile["series"]] == [{"name", "entity_id", "values"}]


# --- Einrichtung -------------------------------------------------------------------------------------------


@pytest.fixture()
def speichern(monkeypatch, tmp):  # noqa: F811
    """POST auf die echte Route; die Antwortseite selbst wird hier nicht gerendert."""
    from fastapi.responses import HTMLResponse

    a, _config = _zwei_zaehler(tmp)
    a.service.deps = dataclasses.replace(
        a.service.deps, app_root_context=lambda _request: {},
        templates=SimpleNamespace(TemplateResponse=lambda *_a, **_k: HTMLResponse("ok")),
    )
    client = _client(a)

    def post(**form):
        response = client.post("/energiedashboard/setup", data=form)
        return response.status_code, ed._load_config(a.index)

    yield post
    a.close()


def test_saving_drops_empty_and_repeated_meters(speichern) -> None:
    status, config = speichern(
        netzbezug="sensor.netz", netzbezug_weitere_entity_id=["", "sensor.netz2", "sensor.netz", "sensor.netz2"],
        einspeisung="sensor.einspeisung", einspeisung_weitere_entity_id=["sensor.einspeisung2"],
    )
    assert status == 200
    assert config["netzbezug"] == "sensor.netz" and config["netzbezug_weitere"] == [{"entity_id": "sensor.netz2"}]
    assert config["einspeisung_weitere"] == [{"entity_id": "sensor.einspeisung2"}]


def test_saving_moves_the_next_meter_up_when_the_first_is_empty(speichern) -> None:
    status, config = speichern(netzbezug="", netzbezug_weitere_entity_id=["sensor.netz2"])
    assert status == 200 and config["netzbezug"] == "sensor.netz2" and config["netzbezug_weitere"] == []


def test_saving_without_any_import_meter_is_still_refused(speichern) -> None:
    assert speichern(netzbezug="", netzbezug_weitere_entity_id=[""])[0] == 422


# --- Einrichtungsseite: die Logik aus dem gerenderten x-data läuft in node -----------------------------------


@pytest.fixture()
def einrichtung(client):
    """Rendert die Einrichtung mit der übergebenen Zuordnung und führt darin JavaScript aus (``s`` ist der Seitenstand)."""
    import html
    import re
    import shutil
    import subprocess

    from app import main

    if shutil.which("node") is None:
        pytest.skip("node fehlt")
    index = main.index
    vorher = index.get_setting(ed.SETTING_CONFIG, "")

    def run(config: dict, script: str):
        index.set_setting(ed.SETTING_CONFIG, json.dumps({**ed._empty_config(), **config}))
        seite = client.get("/energiedashboard/setup").text
        ausdruck = html.unescape(re.search(r"<div x-data='(\{.*?)' class=\"settings-panel\">", seite, re.S).group(1))
        js = (
            "const t = (k, p) => k.replace(/\\{(\\w+)\\}/g, (_, n) => (p || {})[n]); t.n = (a, b, n) => t(n === 1 ? a : b, {count: n});"
            "const NumberFormat = {fmt: String, parse: Number}; const openEdashDialog = () => {};"
            f"const s = ({ausdruck}); s.$refs = {{haDialog: {{close() {{}}}}}};"
            f"const out = (() => {{ {script} }})(); console.log(JSON.stringify(out));"
        )
        result = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr[-800:]
        return json.loads(result.stdout), seite

    yield run
    index.set_setting(ed.SETTING_CONFIG, vorher)


ZWEI = {"netzbezug": "sensor.a", "netzbezug_weitere": [{"entity_id": "sensor.b"}]}


def test_the_setup_dialog_edits_a_draft_and_takes_it_over_on_apply(einrichtung) -> None:
    out, seite = einrichtung(ZWEI, """
        s.openMeters("netzbezug");
        s.draft.weitere.push(s.meterRow("sensor.c"));
        const offen = s.meterIds("netzbezug");
        s.applyMeters("netzbezug");
        return {offen, danach: s.meterIds("netzbezug")};
    """)
    assert out == {"offen": ["sensor.a", "sensor.b"], "danach": ["sensor.a", "sensor.b", "sensor.c"]}
    assert 'name="netzbezug_weitere_entity_id"' in seite and 'name="einspeisung_weitere_entity_id"' in seite


def test_the_setup_dialog_moves_up_and_drops_empty_and_repeated_meters(einrichtung) -> None:
    out, _seite = einrichtung(ZWEI, """
        s.openMeters("netzbezug");
        s.draft.netzbezug = "";
        s.draft.weitere.push(s.meterRow(""), s.meterRow("sensor.b"), s.meterRow("sensor.c"));
        s.applyMeters("netzbezug");
        return {erster: s.netzbezug, weitere: s.weitere.netzbezug.map(r => r.entity_id)};
    """)
    assert out == {"erster": "sensor.b", "weitere": ["sensor.c"]}


# --- Popup im Browser: energieFlow() läuft in node -----------------------------------------------------------


def _popup(series: list[dict], *, mode: str = "bar", resolution: str = "day", kpi: str = "netzbezug") -> dict:
    """Zeichnet das Popup mit den übergebenen Serien; liefert Zeilen, Umschalter und die ECharts-Option."""
    import shutil
    import subprocess

    from _paths import APP

    if shutil.which("node") is None:
        pytest.skip("node fehlt")
    data = {"kpi": kpi, "resolution": resolution, "keys": [0, 1], "labels": ["a", "b"], "series": series,
            "previous": {"name": "Vortag", "values": [1, 1]}}
    script = f"""
        globalThis.window = globalThis; window.addEventListener = () => {{}};
        globalThis.location = {{search: "", href: ""}};
        globalThis.document = {{documentElement: {{}}, addEventListener() {{}}, querySelector: () => null, getElementById: () => null}};
        globalThis.getComputedStyle = () => ({{getPropertyValue: (n) => n}});
        globalThis.t = (k, p) => k.replace(/\\{{(\\w+)\\}}/g, (_, n) => (p || {{}})[n]); t.n = t;
        globalThis.NumberFormat = {{fmt: String}}; globalThis.ElementChartRender = {{}}; globalThis.TooltipHold = {{attach() {{}}}};
        let option; globalThis.echarts = {{init: () => ({{setOption: (o) => {{ option = o; }}, resize() {{}}}})}};
        {(APP / "static" / "js" / "energiedashboard.js").read_text(encoding="utf-8")}
        const f = window.energieFlow(); f.$refs = {{tileChartEl: {{}}}}; f.fmt = String;
        f.tile = {{kpi: "{kpi}", mode: "{mode}", data: {json.dumps(data)}}};
        f.renderTileChart();
        console.log(JSON.stringify({{rows: f.tileRows(), share: f.tileHasShare(), modes: f.tileHasModes(),
            series: option.series.map(s => ({{name: s.name, type: s.type, stack: s.stack || null, data: s.data}}))}}));
    """
    result = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr[-800:]
    return json.loads(result.stdout)


HT = {"name": "HT", "entity_id": "sensor.ht", "value": 6, "share": 75, "values": [3, 3]}
NT = {"name": "NT", "entity_id": "sensor.nt", "value": 2, "share": 25, "values": [1, 1]}


def test_popup_stacks_the_meters_and_lists_them_with_links() -> None:
    out = _popup([HT, NT])
    assert [(r["name"], r["entity_id"], r["valueText"]) for r in out["rows"]] == [
        ("HT", "sensor.ht", "6 kWh · 75 %"), ("NT", "sensor.nt", "2 kWh · 25 %"),
    ]
    assert out["share"] and out["modes"]
    assert [(s["name"], s["type"], s["stack"]) for s in out["series"]] == [
        ("HT", "bar", "total"), ("NT", "bar", "total"), ("Vortag", "line", None),
    ]


@pytest.mark.parametrize("kwargs", [{"mode": "share"}, {"mode": "line"}, {"resolution": "hour"}])
def test_popup_leaves_out_the_previous_sum_when_the_meters_are_not_stacked_in_kwh(kwargs) -> None:
    assert [s["name"] for s in _popup([HT, NT], **kwargs)["series"]] == ["HT", "NT"]


def test_popup_share_mode_shows_percent_per_meter() -> None:
    assert [s["data"] for s in _popup([HT, NT], mode="share")["series"]] == [[75, 75], [25, 25]]


def test_popup_of_one_meter_is_unchanged() -> None:
    out = _popup([{"name": "Netzbezug", "entity_id": "sensor.netz", "values": [3, 3]}], mode="line")
    assert out["rows"] == [] and not out["share"] and out["modes"]
    assert [(s["name"], s["stack"]) for s in out["series"]] == [("Netzbezug", None), ("Vortag", None)]


# --- „Aus Home Assistant übernehmen“ -------------------------------------------------------------------------

_HA = """
    const vorschlag = (...ids) => ids.map(id => ({assign: "netzbezug:" + id, confidence: "ok"}));
    const stand = () => s.meterIds("netzbezug");
    s.haRows = s.haClassify(vorschlag("sensor.a", "sensor.b", "sensor.c"));
    const zeilen = s.haRows.map(r => [r.ids[0], r.kind, r.checked]);
"""


def test_taking_over_all_meters_of_home_assistant_into_an_empty_field(einrichtung) -> None:
    out, _seite = einrichtung({}, _HA + """
        s.haApply();
        const danach = stand(), anzahl = s.haApplied();
        s.haRevert();
        return {zeilen, danach, anzahl, zurueck: stand()};
    """)
    assert out["zeilen"] == [["sensor.a", "new", True], ["sensor.b", "new", True], ["sensor.c", "new", True]]
    assert out["danach"] == ["sensor.a", "sensor.b", "sensor.c"] and out["anzahl"] == 3 and out["zurueck"] == []


def test_meters_are_added_when_the_chosen_one_belongs_to_home_assistant(einrichtung) -> None:
    """Das ändert vorhandene Summen, deshalb ist nichts vorab angehakt."""
    out, _seite = einrichtung(ZWEI, _HA + """
        s.haRows.forEach(r => { r.checked = true; });
        s.haApply();
        const danach = stand();
        s.haRevert();
        return {zeilen, danach, zurueck: stand()};
    """)
    assert out["zeilen"] == [["sensor.c", "add", False]]
    assert out["danach"] == ["sensor.a", "sensor.b", "sensor.c"] and out["zurueck"] == ["sensor.a", "sensor.b"]


def test_checked_meters_replace_a_meter_home_assistant_does_not_use(einrichtung) -> None:
    config = {"netzbezug": "sensor.x", "netzbezug_weitere": [{"entity_id": "sensor.y"}]}
    out, _seite = einrichtung(config, _HA + """
        s.haRows[0].checked = s.haRows[2].checked = true;
        s.haApply();
        const danach = stand();
        s.haRevert();
        return {zeilen, danach, zurueck: stand()};
    """)
    assert out["zeilen"] == [["sensor.a", "replace", False], ["sensor.b", "replace", False], ["sensor.c", "replace", False]]
    assert out["danach"] == ["sensor.a", "sensor.c"] and out["zurueck"] == ["sensor.x", "sensor.y"]


def test_undo_keeps_meters_that_were_changed_by_hand_afterwards(einrichtung) -> None:
    out, _seite = einrichtung({}, _HA + """
        s.haApply();
        s.setMeters("netzbezug", ["sensor.z"]);
        s.haRevert();
        return stand();
    """)
    assert out == ["sensor.z"]
