"""Schwellen je Serie (saved_charts.thresholds, ROADMAP 1.80): Linien, Bänder, Linienart, Ausblenden,
„Bereich über der höchsten“ und „Kurve einfärben“.

Gespeichert wird nur Bereinigtes (thresholds_clean()); Editor, Kachel und Karte zeichnen mit derselben
Funktion aus chart-tile-render.js.
"""

from __future__ import annotations

from _paths import APP, template_text
from app.chart_types import thresholds_clean

COUNTER = "sensor.schwelle_zaehler"
VALUE = "sensor.schwelle_wert"
SWITCH = "sensor.schwelle_schalter"
STATE = "sensor.schwelle_zustand"
IDS = [COUNTER, VALUE, SWITCH, STATE]
TYPES = {COUNTER: "counter", VALUE: "standard", SWITCH: "switch", STATE: "state"}
EDITOR_JS = (APP / "static/js/pages/chart_editor.js").read_text(encoding="utf-8")
TILE_JS = (APP / "static/js/chart-tile-render.js").read_text(encoding="utf-8")
LEGEND_JS = (APP / "static/js/legend-render.js").read_text(encoding="utf-8")


def test_clean_keeps_valid_items_sorted_descending() -> None:
    raw = {VALUE: {
        "items": [
            {"value": 20, "color": "palette:4", "label": "kühl", "band": True},
            {"value": 22, "color": "palette:2", "line": "dotted", "hidden": True},
            {"value": 21.5, "color": "palette:6", "line": "dashed", "band": False},
        ],
        "above": "palette:2",
        "curve": True,
    }}
    assert thresholds_clean(raw, IDS, TYPES) == {VALUE: {
        "items": [
            {"value": 22.0, "color": "palette:2", "line": "dotted", "hidden": True},
            {"value": 21.5, "color": "palette:6"},
            {"value": 20.0, "color": "palette:4", "label": "kühl", "band": True},
        ],
        "above": "palette:2",
        "curve": True,
    }}


def test_clean_drops_switches_states_foreign_entities_and_empty_entries() -> None:
    item = {"items": [{"value": 1, "color": "palette:0"}]}
    raw = {COUNTER: item, SWITCH: item, STATE: item, "sensor.fremd": item, VALUE: {"items": []}}
    assert thresholds_clean(raw, IDS, TYPES) == {COUNTER: {"items": [{"value": 1.0, "color": "palette:0"}]}}
    assert thresholds_clean(None, IDS) == {}
    assert thresholds_clean("kaputt", IDS) == {}


def test_clean_rejects_broken_values_duplicates_and_colors() -> None:
    raw = {VALUE: {"items": [
        {"value": "20"}, {"value": True}, {"value": float("nan")}, {"value": float("inf")},
        {"value": 5, "color": "#ff0000", "line": "wellig", "label": "  {zu} lange Beschriftung  "},
        {"value": 5, "color": "palette:1"},
    ], "above": "#00ff00", "curve": "ja"}}
    # Nur die erste 5 bleibt; fremde Farbe wird zur letzten Palettenfarbe, unbekannte Linie zu „gestrichelt“,
    # die Beschriftung verliert {} und wird auf 12 Zeichen gekürzt.
    assert thresholds_clean(raw, IDS, TYPES) == {VALUE: {"items": [
        {"value": 5.0, "color": "palette:7", "label": "zu lange Bes"},
    ]}}


def test_clean_keeps_at_most_six_per_series() -> None:
    raw = {VALUE: {"items": [{"value": v, "color": "palette:0"} for v in range(10)]}}
    assert [t["value"] for t in thresholds_clean(raw, IDS, TYPES)[VALUE]["items"]] == [5.0, 4.0, 3.0, 2.0, 1.0, 0.0]


def test_thresholds_survive_save_open_duplicate_and_reset(client) -> None:
    from app.main import index

    index.get_or_create_entity(VALUE, "sensor", "measurement", "°C")
    thresholds = {VALUE: {"items": [{"value": 21.0, "color": "palette:2", "label": "Ziel", "band": True}], "curve": True}}
    body = {"name": "Schwellen-Probe", "entity_ids": [VALUE], "range_key": "day", "thresholds": thresholds}
    chart_id = client.post("/charts", json=body).json()["id"]
    assert index.get_saved_chart(chart_id)["thresholds"] == thresholds
    assert '"Ziel"' in client.get(f"/charts/{chart_id}").text

    kopie = client.post(f"/charts/{chart_id}/duplicate").json()["id"]
    assert index.get_saved_chart(kopie)["thresholds"] == thresholds

    client.post(f"/charts/{chart_id}", json={**body, "thresholds": {}})
    assert index.get_saved_chart(chart_id)["thresholds"] == {}


def test_tile_and_card_get_the_thresholds() -> None:
    from app.card_routes import ad_hoc_chart, chart_spec

    assert "data-thresholds=" in template_text("_dashboard_tiles.html")
    chart = {**ad_hoc_chart([VALUE], "day", "auto"), "thresholds": {VALUE: {"items": [{"value": 1.0, "color": "palette:0"}]}}}
    assert '"palette:0"' in chart_spec(chart, "auto")["thresholds"]


def test_editor_tile_and_legend_share_the_drawing() -> None:
    # Eine Funktion für alle drei (Parität): Editor, Kachel und Legende rufen thresholdDecor/applyThresholds.
    assert "function thresholdDecor(" in TILE_JS and "applyThresholds(cfg, thresholdDecor(" in TILE_JS
    assert "ChartTileRender.thresholdDecor(" in EDITOR_JS and "ChartTileRender.applyThresholds(" in EDITOR_JS
    assert "thresholdLegendColor(" in LEGEND_JS and "thresholdLegendColor(" in EDITOR_JS
    template = template_text("chart_editor.html")
    assert "js/chart-tile-render.js" in template
    assert "toggleThresholdsOpen(id)" in template and "setThreshold(id, ti" in template
