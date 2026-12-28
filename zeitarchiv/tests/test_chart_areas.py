"""Bereiche eines Charts (saved_charts.chart_areas): mehrere Zeichenflächen mit einer Zeitachse.

Ohne Eintrag (``{}``) bleibt es bei einer Zeichenfläche. Hier geht es nur um das Datenmodell:
Bereinigung, Speichern, Lesen, Migration und selektive Wiederherstellung.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from _paths import APP  # noqa: F401

from app.chart_types import CHART_AREAS_MAX, chart_areas_clean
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
