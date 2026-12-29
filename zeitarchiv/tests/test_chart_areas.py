"""Bereiche eines Charts (saved_charts.chart_areas): mehrere Zeichenflächen mit einer Zeitachse.

Ohne Eintrag (``{}``) bleibt es bei einer Zeichenfläche. Hier geht es nur um das Datenmodell:
Bereinigung, Speichern, Lesen, Migration und selektive Wiederherstellung.
"""

from __future__ import annotations

import itertools
import sqlite3
from pathlib import Path

import pytest
from _paths import APP  # noqa: F401

from app.chart_types import CHART_AREAS_MAX, chart_area_conflicts, chart_areas_clean, effective_chart_type
from app.storage import backup, restore_selective
from app.storage.index import Index

IDS = ["sensor.bereich_a", "sensor.bereich_b", "sensor.bereich_c"]
AREAS = {
    "areas": [{"id": "a1", "title": "Temperatur", "height": "l"}, {"id": "a2", "title": "", "height": "s"}],
    "members": {"sensor.bereich_a": "a1", "sensor.bereich_b": "a2", "sensor.bereich_c": "a1"},
}


def _area(number: int, **extra) -> dict:
    return {"id": f"a{number}", "title": "", "height": "m", **extra}


def test_clean_keeps_a_valid_value_unchanged() -> None:
    assert chart_areas_clean(AREAS, IDS) == AREAS
    assert chart_areas_clean(chart_areas_clean(AREAS, IDS), IDS) == AREAS


def test_clean_drops_foreign_entities_bad_ids_duplicates_and_unknown_keys() -> None:
    raw = {
        "areas": [
            _area(1, title="  Oben  ", farbe="rot"), {"id": "x", "title": "kaputt"}, _area(1, title="doppelt"),
            _area(0), _area(1000), {"id": 3}, "a5", {"title": "ohne ID"}, _area(999),
        ],
        "members": {"sensor.bereich_a": "a999", "sensor.bereich_b": "a1", "sensor.bereich_fremd": "a1"},
        "unbekannt": True,
    }
    assert chart_areas_clean(raw, ["sensor.bereich_a", "sensor.bereich_b"]) == {
        "areas": [_area(1, title="Oben"), _area(999)],
        "members": {"sensor.bereich_a": "a999", "sensor.bereich_b": "a1"},
    }


def test_clean_assigns_every_series_and_falls_back_to_the_first_area() -> None:
    # Ohne Eintrag, unbekannter Bereich, unbrauchbarer Typ: jeweils ausdrücklich der erste Bereich.
    raw = {"areas": [_area(4), _area(2)], "members": {"sensor.bereich_b": "a7", "sensor.bereich_c": ["a2"]}}
    assert chart_areas_clean(raw, IDS)["members"] == dict.fromkeys(IDS, "a4")


def test_clean_limits_count_title_and_height() -> None:
    raw = {
        "areas": [_area(n, title="x" * 80, height="riesig") for n in range(1, 11)],
        "members": {"sensor.bereich_a": "a8", "sensor.bereich_b": "a9"},
    }
    clean = chart_areas_clean(raw, IDS)
    assert CHART_AREAS_MAX == 8
    assert [a["id"] for a in clean["areas"]] == [f"a{n}" for n in range(1, 9)]
    assert {a["title"] for a in clean["areas"]} == {"x" * 60}
    assert {a["height"] for a in clean["areas"]} == {"m"}
    # Der neunte Bereich fällt weg, seine Serie rutscht in den ersten.
    assert clean["members"] == {"sensor.bereich_a": "a8", "sensor.bereich_b": "a1", "sensor.bereich_c": "a1"}


@pytest.mark.parametrize("raw", [
    None, "kaputt", [], 7, {}, {"areas": "kaputt", "members": []}, {"areas": {"id": "a1"}}, {"areas": [None, 1]},
    {"areas": [_area(1)], "members": {"sensor.bereich_a": "a1"}},
    {"areas": [_area(1), _area(1)]},
])
def test_clean_returns_empty_for_broken_values_and_fewer_than_two_areas(raw) -> None:
    assert chart_areas_clean(raw, IDS) == {}


@pytest.mark.parametrize("bucket", ["raw", 60, 300, 900, 3600, 86400])
def test_clean_keeps_a_fixed_grouping(bucket) -> None:
    assert chart_areas_clean({**AREAS, "bucket": bucket}, IDS) == {**AREAS, "bucket": bucket}
    assert chart_areas_clean({**AREAS, "areas": AREAS["areas"][:1], "bucket": bucket}, IDS) == {}


@pytest.mark.parametrize("bucket", [None, "auto", "", 0, 7, True, 60.0, "60", [60], {}])
def test_clean_treats_an_unknown_grouping_as_automatic(bucket) -> None:
    assert chart_areas_clean({**AREAS, "bucket": bucket}, IDS) == AREAS


def test_clean_survives_broken_member_and_field_types() -> None:
    raw = {"areas": [{"id": "a1", "title": 5, "height": ["l"]}, {"id": "a2"}], "members": "kaputt"}
    assert chart_areas_clean(raw, IDS) == {"areas": [_area(1), _area(2)], "members": dict.fromkeys(IDS, "a1")}


def test_empty_areas_stay_unless_the_caller_is_saving() -> None:
    raw = {"areas": [_area(1), _area(2), _area(3)], "members": {"sensor.bereich_b": "a3"}}
    assert [a["id"] for a in chart_areas_clean(raw, IDS)["areas"]] == ["a1", "a2", "a3"]
    # Der erste Bereich hat keinen Eintrag, aber Mitglieder: Er bleibt, nur der wirklich leere fällt weg.
    saved = chart_areas_clean(raw, IDS, drop_empty=True)
    assert saved == {
        "areas": [_area(1), _area(3)], "members": {"sensor.bereich_a": "a1", "sensor.bereich_b": "a3", "sensor.bereich_c": "a1"},
    }
    # Bleibt nur einer übrig, ist es wieder ein normales Chart.
    assert chart_areas_clean({"areas": [_area(1), _area(2)]}, IDS, drop_empty=True) == {}


def test_chart_areas_survive_save_open_change_and_duplicate(client) -> None:
    from app import main

    for eid in IDS:
        main.index.get_or_create_entity(eid, "sensor", "measurement", "°C")
    body = {"name": "Bereiche-Probe", "entity_ids": IDS, "range_key": "day", "chart_areas": AREAS}
    chart_id = client.post("/charts", json=body).json()["id"]
    chart = main.index.get_saved_chart(chart_id)
    assert chart["chart_areas"] == AREAS
    assert main._chart_editor_context(chart)["chart_areas"] == AREAS
    assert client.get(f"/charts/{chart_id}").status_code == 200

    kopie = client.post(f"/charts/{chart_id}/duplicate").json()["id"]
    assert main.index.get_saved_chart(kopie)["chart_areas"] == AREAS

    moved = {**AREAS, "members": {**AREAS["members"], "sensor.bereich_c": "a2"}}
    client.post(f"/charts/{chart_id}", json={**body, "name": "Bereiche-Probe 2", "chart_areas": moved})
    assert main.index.get_saved_chart(chart_id)["chart_areas"] == moved
    assert main.index.get_saved_chart(kopie)["chart_areas"] == AREAS

    client.post(f"/charts/{chart_id}", json={**body, "chart_areas": {}})
    assert main.index.get_saved_chart(chart_id)["chart_areas"] == {}


def test_saving_cleans_and_removes_empty_areas(client) -> None:
    from app import main

    raw = {"areas": [*AREAS["areas"], _area(3, title="leer")], "members": {"sensor.bereich_b": "a2", "sensor.bereich_fremd": "a3"}}
    body = {"name": "Bereiche-Leer", "entity_ids": IDS, "range_key": "day", "chart_areas": raw}
    chart_id = client.post("/charts", json=body).json()["id"]
    assert main.index.get_saved_chart(chart_id)["chart_areas"] == AREAS
    client.post(f"/charts/{chart_id}", json=body)
    assert main.index.get_saved_chart(chart_id)["chart_areas"] == AREAS


def test_new_chart_has_no_areas() -> None:
    from app import main

    assert main._chart_editor_context(None)["chart_areas"] == {}


def test_database_without_the_column_is_migrated(tmp_path: Path) -> None:
    path = tmp_path / "index.sqlite"
    index = Index(path)
    chart_id = index.create_saved_chart("Alt", IDS, "day", False)
    index.close()
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE saved_charts DROP COLUMN chart_areas")
    conn.commit()
    conn.close()

    index = Index(path)
    try:
        assert index.get_saved_chart(chart_id)["chart_areas"] == {}
        index.update_saved_chart(chart_id, "Alt", IDS, "day", False, chart_areas=AREAS)
        assert index.get_saved_chart(chart_id)["chart_areas"] == AREAS
    finally:
        index.close()


@pytest.mark.parametrize("stored", ["{kaputt", "", "null", "[1]", '{"areas": 5}'])
def test_broken_stored_value_reads_as_no_areas(tmp_path: Path, stored: str) -> None:
    index = Index(tmp_path / "index.sqlite")
    try:
        chart_id = index.create_saved_chart("Kaputt", IDS, "day", False, chart_areas=AREAS)
        with index._lock, index._conn:
            index._conn.execute("UPDATE saved_charts SET chart_areas = ? WHERE id = ?", (stored, chart_id))
        assert index.get_saved_chart(chart_id)["chart_areas"] == {}
        assert index.list_saved_charts()[0]["chart_areas"] == {}
    finally:
        index.close()


def test_selective_restore_names_and_brings_back_the_areas(tmp_path: Path) -> None:
    index = Index(tmp_path / "index.sqlite")
    try:
        chart_id = index.create_saved_chart("Bereiche", IDS, "day", False, chart_areas=AREAS)
        zip_path = tmp_path / "backups" / "b.zip"
        backup.create_backup(tmp_path, zip_path, consistent_sqlite=True)
        index.update_saved_chart(chart_id, "Bereiche", IDS, "day", False)

        with restore_selective.BackupSource(zip_path) as source:
            overview = restore_selective.load_settings_overview(source, index, tmp_path)
            entry = next(c for c in overview["charts"] if c["name"] == "Bereiche")
            assert (entry["st"], entry["detail"]) == ("diff", "Geändert: Bereiche")
            plan = restore_selective.make_plan(overview, {entry["key"]}, {})
            restore_selective.apply_settings(tmp_path, index, source, overview, plan, source_label="b")
        restored = [c for c in index.list_saved_charts() if c["chart_areas"]]
        assert [c["chart_areas"] for c in restored] == [AREAS]
    finally:
        index.close()


# --- Unverträgliche Optionen (Paket 1.7) -----------------------------------------------------------------------------

_number = itertools.count(1)
# Zwei Zähler (Balken), zwei Messwerte (Linien), zwei Schalter, zwei Zustände.
TYPES = {
    **{f"sensor.sperre_{kind}{n}": kind for kind in ("counter", "standard", "switch", "state") for n in (1, 2)},
}
COUNTERS, LINES, SWITCHES, STATES = ([e for e, t in TYPES.items() if t == kind] for kind in ("counter", "standard", "switch", "state"))
LIMIT = {"items": [{"value": 5}]}


def _split(ids: list[str]) -> dict:
    return {"areas": [_area(1), _area(2)], "members": {ids[0]: "a1", **dict.fromkeys(ids[1:], "a2")}}


# (Entitäten, Optionen, was daran nicht zu mehreren Bereichen passt)
CASES = [
    (COUNTERS, {}, []),
    (COUNTERS, {"compare_settings": {"compare": True, "mode": "previous"}}, ["compare"]),
    (COUNTERS, {"compare_settings": {"compare": True, "mode": "year"}}, ["compare"]),
    (COUNTERS, {"compare_settings": {"compare": False, "mode": "year"}}, []),
    (COUNTERS, {"stacked": True}, []),
    (COUNTERS, {"stacked": True, "normalize": True}, ["normalize"]),
    # „Anteile (%)“ wirkt nur an mindestens zwei gestapelten Balken.
    (COUNTERS, {"normalize": True}, []),
    ([COUNTERS[0], LINES[0]], {"stacked": True, "normalize": True}, []),
    (COUNTERS, {"stacked": True, "normalize": True, "hidden_entity_ids": COUNTERS[:1]}, []),
    (COUNTERS, {"stacked": True, "normalize": True, "raw": True}, []),
    (COUNTERS, {"stacked": True, "normalize": True, "series_style": {COUNTERS[0]: {"kind": "line"}}}, []),
    (LINES, {"stacked": True, "normalize": True, "series_style": {e: {"kind": "bar"} for e in LINES}}, ["normalize"]),
    (COUNTERS, {"resolution_preset": "full"}, ["full"]),
    (COUNTERS, {"resolution_preset": "coarse"}, []),
    (COUNTERS, {"resolution_preset": "full", "horizontal": True}, ["horizontal", "full"]),
    # „Horizontal“ wirkt nur bei der Auflösung „Voll“.
    (COUNTERS, {"horizontal": True}, []),
    (COUNTERS, {"chart_type": "donut"}, ["donut"]),
    (SWITCHES, {"chart_type": "timeline"}, ["timeline"]),
    (SWITCHES, {"chart_type": "auto"}, []),
    (SWITCHES, {"chart_type": "bar"}, []),
    (STATES, {"chart_type": "auto"}, ["states"]),
    (STATES, {"chart_type": "shares"}, ["states", "shares"]),
    (STATES, {"chart_type": "changes"}, ["states", "changes"]),
    (STATES, {"chart_type": "heatmap", "range_key": "month"}, ["states", "heatmap"]),
    # Neben anderen Serien fallen Zustände heraus, das Chart bleibt ein Zeitverlauf.
    ([LINES[0], STATES[0]], {}, []),
    (COUNTERS, {"show_values": True}, ["showValues"]),
    (SWITCHES, {"show_values": True}, ["showValues"]),
    (LINES, {"show_values": True}, []),
    (COUNTERS, {"show_values": True, "raw": True}, []),
    ([LINES[0], COUNTERS[0]], {"show_values": True, "hidden_entity_ids": COUNTERS[:1]}, []),
    (COUNTERS, {"thresholds": {COUNTERS[0]: LIMIT}}, ["thresholds"]),
    ([LINES[0], COUNTERS[0]], {"thresholds": {LINES[0]: LIMIT}}, []),
    (COUNTERS, {"thresholds": {COUNTERS[0]: {"items": []}, "sensor.sperre_fremd": LIMIT}}, []),
    (COUNTERS, {"thresholds": {COUNTERS[0]: LIMIT}, "series_style": {COUNTERS[0]: {"kind": "line"}}}, []),
    (COUNTERS, {"average_line": True}, []),
]
OPTION_NAMES = {
    "compare": "Vergleichen", "normalize": "Anteile (%)", "horizontal": "Horizontal", "full": "Auflösung „Woche“", "donut": "Donut",
    "timeline": "Zeitstrahl", "showValues": "Werte anzeigen", "thresholds": "Schwellen an Balken",
}


@pytest.fixture()
def typed(client):
    from app import main

    for entity_id, kind in TYPES.items():
        state_class = {"counter": "total_increasing", "standard": "measurement"}.get(kind)
        main.index.get_or_create_entity(entity_id, "binary_sensor" if kind == "switch" else "sensor", state_class, None, state=kind == "state")
    assert {e: t for e, t in main._aggregation_types().items() if e in TYPES} == TYPES
    return client


@pytest.mark.parametrize(("ids", "options", "conflicts"), CASES)
def test_the_server_refuses_what_does_not_fit_several_areas(typed, ids, options, conflicts) -> None:
    from app import main

    body = {"name": f"Sperre {next(_number)}", "entity_ids": ids, "range_key": "week", **options}
    divided = {**body, "chart_areas": _split(ids)}
    # Ohne Bereiche (auch mit nur einem gefüllten) geht jede Kombination, beim Anlegen wie beim Ändern.
    plain = typed.post("/charts", json=body)
    assert plain.status_code == 200
    chart_id = plain.json()["id"]
    assert typed.post(f"/charts/{chart_id}", json={**body, "chart_areas": {"areas": [_area(1), _area(2)], "members": {}}}).status_code == 200

    created, changed = typed.post("/charts", json={**divided, "name": f"{body['name']} neu"}), typed.post(f"/charts/{chart_id}", json=divided)
    assert created.status_code == changed.status_code == (400 if conflicts else 200), created.text
    if not conflicts:
        assert main.index.get_saved_chart(chart_id)["chart_areas"] == divided["chart_areas"]
        return
    assert main.index.get_saved_chart(chart_id)["chart_areas"] == {}, "abgelehnt heißt unverändert"
    detail = created.json()["detail"]
    assert changed.json()["detail"] == detail
    if "states" in conflicts:
        assert detail == "Zustände lassen sich nicht auf mehrere Bereiche aufteilen."
    else:
        names = ", ".join(OPTION_NAMES[option] for option in conflicts)
        assert detail == f"Nicht zusammen mit mehreren Bereichen: {names}. Bitte ausschalten oder die Bereiche auflösen."


def test_the_refusal_names_every_option_and_is_translated(typed) -> None:
    body = {"name": "Sperre", "entity_ids": COUNTERS, "range_key": "month", "resolution_preset": "full", "show_values": True,
            "compare_settings": {"compare": True, "mode": "previous"}, "chart_areas": _split(COUNTERS)}
    german = typed.post("/charts", json=body).json()["detail"]
    assert "Vergleichen, Auflösung „Monat“, Werte anzeigen" in german
    english = typed.post("/charts", json=body, headers={"Accept-Language": "en"}).json()["detail"]
    assert "panels" in english and "Compare" in english and "Month" in english and "Show values" in english


def test_switches_with_areas_stay_a_time_series() -> None:
    chart = {"entity_ids": SWITCHES, "chart_type": "auto", "chart_areas": _split(SWITCHES)}
    assert effective_chart_type(chart, TYPES) == "auto"
    assert effective_chart_type({**chart, "chart_areas": {}}, TYPES) == "timeline"


def combinations() -> list[dict]:
    """Alle Kombinationen der Optionen, für den Vergleich mit dem Editor (test_chart_areas_js.py)."""
    flags = ("compare", "stacked", "normalize", "horizontal", "show_values", "raw")
    kinds = [(COUNTERS, ("auto", "donut")), ([*LINES, COUNTERS[0]], ("auto", "donut")), (SWITCHES, ("auto", "bar", "timeline", "donut")),
             (STATES, ("auto", "shares", "changes", "heatmap", "donut"))]
    out = []
    for values in itertools.product((False, True), repeat=len(flags)):
        options = dict(zip(flags, values, strict=True))
        for preset, limits, (ids, chart_types) in itertools.product(("auto", "full"), ((), (COUNTERS[0], LINES[0])), kinds):
            out += [{**options, "compare_settings": {"compare": options["compare"]}, "resolution_preset": preset, "chart_type": chart_type,
                     "entity_ids": ids, "hidden_entity_ids": [], "series_style": {}, "thresholds": {e: LIMIT for e in limits if e in ids}}
                    for chart_type in chart_types]
    return out


def test_every_combination_is_judged_one_by_one() -> None:
    """Jede Option zählt für sich: Keine Kombination hebt eine Sperre auf oder schafft eine neue."""
    seen = set()
    for chart in combinations():
        found = chart_area_conflicts(chart, TYPES)
        seen.update(found)
        assert ("compare" in found) == chart["compare"] and ("full" in found) == (chart["resolution_preset"] == "full")
        assert ("horizontal" in found) == (chart["horizontal"] and chart["resolution_preset"] == "full")
    assert seen == {"compare", "normalize", "horizontal", "full", "states", "showValues", "thresholds", "timeline", "donut", "shares", "changes", "heatmap"}
