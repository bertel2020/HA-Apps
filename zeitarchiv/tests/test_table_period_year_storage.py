"""Zeitbezug einer Tabelle speichern, duplizieren, wiederherstellen (ROADMAP 1.111)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
COLUMN = {"label": "Monat", "range_key": "month", "offset": 0, "year_over_year": False}
ROW = {"label": "A", "row_type": "entity", "entity_ids": ["sensor.a"], "formula": "", "formula_unit": "",
       "bold": False, "aggregation": "auto", "hidden": False, "show_label": False, "accent": False}


@pytest.mark.parametrize("period_year", [None, 0, 2025])
def test_the_calendar_year_is_saved_and_changed(tmp_path: Path, period_year) -> None:
    index = Index(tmp_path / "index.sqlite")
    table_id = index.create_saved_table("T", [COLUMN], [ROW], {}, period_year=period_year)
    assert index.get_saved_table(table_id)["period_year"] == period_year
    index.update_saved_table(table_id, "T", [COLUMN], [ROW], {}, period_year=2024)
    assert index.get_saved_table(table_id)["period_year"] == 2024
    index.close()


def test_an_older_database_gets_the_column(tmp_path: Path) -> None:
    path = tmp_path / "index.sqlite"
    index = Index(path)
    table_id = index.create_saved_table("T", [COLUMN], [ROW])
    index.close()
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE saved_tables DROP COLUMN period_year")

    index = Index(path)
    assert index.get_saved_table(table_id)["period_year"] is None
    index.close()


def test_the_routes_keep_the_year_and_refuse_a_wrong_one() -> None:
    from app import main

    body = main._SaveTableBody(name="ZZ 1.111", columns=[COLUMN], rows=[ROW], period_year=2025)
    table_id = main.tables_create(body)["id"]
    copy_id = main.tables_duplicate(table_id)["id"]
    try:
        assert main.index.get_saved_table(copy_id)["period_year"] == 2025
        assert main._table_editor_context(main.index.get_saved_table(table_id))["period_year"] == 2025
        for wrong in (1999, datetime.now(TZ).year + 1):
            with pytest.raises(HTTPException) as error:
                main.tables_create(body.model_copy(update={"name": "ZZ falsch", "period_year": wrong}))
            assert error.value.status_code == 400
    finally:
        main.index.delete_saved_table(table_id)
        main.index.delete_saved_table(copy_id)


@pytest.mark.parametrize("drop_column", [False, True])
def test_a_selective_restore_brings_the_year_back(tmp_path: Path, drop_column) -> None:
    from app.storage import restore_selective as rs
    from test_restore_selective import _backup

    index = Index(tmp_path / "index.sqlite")
    table_id = index.create_saved_table("T", [COLUMN], [ROW], {}, period_year=None if drop_column else 2025)
    if drop_column:  # Sicherung von vor der Änderung
        with index._lock, index._conn:
            index._conn.execute("ALTER TABLE saved_tables DROP COLUMN period_year")
    zip_path = _backup(tmp_path, tmp_path)
    if drop_column:
        with index._lock, index._conn:
            index._conn.execute("ALTER TABLE saved_tables ADD COLUMN period_year INTEGER")
    index.update_saved_table(table_id, "T", [COLUMN], [ROW], {}, period_year=2024)

    with rs.BackupSource(zip_path) as source:
        overview = rs.load_settings_overview(source, index, tmp_path)
        item = overview["tables"][0]
        assert item["st"] == "diff"  # nur das Jahr weicht ab
        plan = rs.make_plan(overview, {item["key"]}, {item["key"]: "over"})
        rs.apply_settings(tmp_path, index, source, overview, plan, source_label="b")
    assert index.get_saved_table(table_id)["period_year"] == (None if drop_column else 2025)
    index.close()


@pytest.mark.parametrize("period_year", [None, 0, 2025])
def test_editor_and_dashboard_tile_receive_the_year(period_year) -> None:
    from fastapi.testclient import TestClient

    from app import main

    table_id = main.tables_create(main._SaveTableBody(name="ZZ Kachel", columns=[COLUMN], rows=[ROW], period_year=period_year))["id"]
    dashboard_id = main.index.create_dashboard("ZZ Zeitbezug")
    main.index.pin_item_to_dashboard(dashboard_id, "table", table_id)
    literal = "null" if period_year is None else str(period_year)
    try:
        client = TestClient(main.app, client=("127.0.0.1", 50000))
        assert f"const INITIAL_PERIOD_YEAR = {literal};" in client.get(f"/tables/{table_id}").text
        assert f"data-period-year='{literal}'" in client.get(f"/dashboards/{dashboard_id}").text
    finally:
        main.index.delete_dashboard(dashboard_id)
        main.index.delete_saved_table(table_id)
