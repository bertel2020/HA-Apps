"""Regressionstests zum Tabellen-Review vom 31.12.2026."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.api_routes import ApiDependencies, ApiState, TableQueryRequest, _table_aggregates, create_api_router
from app.background import BackgroundDependencies, BackgroundService
from app.card_routes import table_query_body
from app.storage import hotbuffer, query, rotate
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index

from _paths import APP, page_text

TZ = ZoneInfo("Europe/Berlin")
JS = APP / "static" / "js"


@pytest.fixture
def index(tmp_path: Path):
    idx = Index(tmp_path / "index.sqlite")
    yield idx
    idx.close()


def _write(tmp_path: Path, index: Index, entity_id: str, when: datetime, value: float) -> None:
    hotbuffer.append(tmp_path, entity_id, when.timestamp(), value, TZ)
    index.record_write(entity_id, when.timestamp())


def _column(**extra) -> dict:
    return {"label": "Monat", "range_key": "month", "offset": 0, "year_over_year": False, "decimals": "auto", **extra}


def _row(**extra) -> dict:
    return {"label": "A", "row_type": "entity", "entity_ids": ["sensor.a"], "formula": "", "formula_unit": "",
            "bold": False, "aggregation": "auto", "hidden": False, "show_label": False, "accent": False, **extra}


def test_saved_column_width_survives_a_reload(index: Index) -> None:
    table_id = index.create_saved_table("T", [_column(width=180)], [_row()])

    assert index.get_saved_table(table_id)["columns"][0]["width"] == 180


def test_a_month_change_is_not_held_back_by_the_hourly_throttle(tmp_path: Path, index: Index) -> None:
    service = BackgroundService(BackgroundDependencies(
        data_dir=tmp_path, tz=TZ, index=index, coordinator=StorageCoordinator(),
        base_dir=tmp_path, demo_mode_active=False,
        backups_dir=tmp_path / "backups", symcon_import_dir=tmp_path / "symcon",
        csv_import_dir=tmp_path / "csv", backup_default_time="03:00", backup_default_weekday=6,
        retention_default_time="04:00", retention_default_weekday=6,
        count_stale_entities=lambda: 0,
    ))
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "")
    december = datetime(2026, 12, 31, 20, tzinfo=TZ)
    _write(tmp_path, index, "sensor.a", december, 1.0)

    service._rotate_stale_months_if_due(datetime(2026, 12, 31, 23, 59, 40, tzinfo=TZ))
    service._rotate_stale_months_if_due(datetime(2027, 1, 1, 0, 0, 10, tzinfo=TZ))

    assert not hotbuffer.hot_path(tmp_path, "sensor.a", december.timestamp(), TZ).exists()


@pytest.mark.parametrize("range_key", ["quarter", "year"])
def test_the_average_over_months_is_weighted_by_covered_time(tmp_path: Path, index: Index, range_key: str) -> None:
    index.get_or_create_entity("sensor.t", "sensor", "measurement", "°C")
    # 2 Tage mit 0 °C im Januar, 27 Tage mit 10 °C im Februar, stündlich gemeldet.
    for start, hours, value in ((datetime(2026, 1, 30, tzinfo=TZ), 48, 0.0), (datetime(2026, 2, 1, tzinfo=TZ), 27 * 24, 10.0)):
        for hour in range(hours):
            _write(tmp_path, index, "sensor.t", datetime.fromtimestamp(start.timestamp() + hour * 3600, TZ), value)
    rotate.rotate_if_needed(tmp_path, "sensor.t", datetime(2026, 2, 27, tzinfo=TZ).timestamp(), index, TZ)

    result = query.query_series(tmp_path, index, "sensor.t", range_key, TZ, datetime(2026, 2, 28, tzinfo=TZ), with_coverage=True)

    assert _table_aggregates(result)["avg"] == pytest.approx(27 / 29 * 10, abs=0.05)  # nicht (0 + 10) / 2


@pytest.mark.parametrize(
    ("range_key", "now", "days"),
    [
        ("day", datetime(2028, 2, 29, 12, tzinfo=TZ), 1),
        ("day", datetime(2029, 3, 1, 12, tzinfo=TZ), 1),
        ("week", datetime(2028, 3, 8, 12, tzinfo=TZ), 7),
        ("week", datetime(2029, 3, 7, 12, tzinfo=TZ), 7),
    ],
)
def test_previous_year_windows_keep_their_length_around_february_29(
    tmp_path: Path, index: Index, range_key: str, now: datetime, days: int,
) -> None:
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "")

    result = query.query_series(tmp_path, index, "sensor.a", range_key, TZ, now, offset=-1, year_over_year=True)

    start = datetime.fromtimestamp(result["window_start"], TZ).date()
    end = datetime.fromtimestamp(result["window_end"], TZ).date()
    assert (end - start).days == days


def _query_endpoint(tmp_path: Path, index: Index):
    router = create_api_router(ApiDependencies(
        data_dir=tmp_path, index=index, tz=TZ, coordinator=StorageCoordinator(), ingestion=None,
        api_token=lambda: "test", app_version="test", collect_notices=lambda: [], latest_backup=lambda: None,
    ), ApiState())
    return next(route.endpoint for route in router.routes if route.path == "/api/query-table")


@pytest.mark.parametrize(("days_back", "fair"), [(0, True), (400, False)])
def test_a_dashboard_date_inside_the_running_period_still_compares_fairly(
    tmp_path: Path, index: Index, days_back: int, fair: bool,
) -> None:
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "")
    now = datetime.now(TZ)
    _write(tmp_path, index, "sensor.a", now, 1.0)
    at = datetime.fromtimestamp(now.timestamp() - days_back * 86400, TZ).date().isoformat()

    result = _query_endpoint(tmp_path, index)(TableQueryRequest(
        entity_ids=["sensor.a"], at=at,
        columns=[{"range_key": "year", "offset": -1, "year_over_year": False, "same_elapsed": True}],
    ))

    assert (result["columns"][0]["series"][0]["comparison_aggregates"] is not None) is fair


def test_the_card_asks_for_the_fair_comparison_with_a_dashboard_date() -> None:
    columns = [_column(), _column(label="Vormonat", offset=-1)]

    body = table_query_body(columns, [_row()], "2026-12-01")

    assert body["columns"][1]["same_elapsed"] is True


_NODE = r"""
const fs = require('fs'); const vm = require('vm');
globalThis.window = globalThis; globalThis.document = {documentElement: {lang: 'de'}};
globalThis.t = (s, p) => s.replace(/\{(\w+)\}/g, (m, k) => (p && k in p ? p[k] : m));
globalThis.ZA_FORMAT = 'de-DE';
globalThis.ServerTime = {withZone: o => ({...o, timeZone: 'Europe/Berlin'}),
  parts: e => { const d = new Date(e * 1000); return {year: d.getFullYear(), month: d.getMonth() + 1, day: d.getDate()}; }};
for (const f of ['number-format.js', 'html-escape.js', 'table-compute.js', 'table-tile-render.js']) {
  vm.runInThisContext(fs.readFileSync(process.argv[1] + '/' + f, 'utf8'));
}
const rows = [{row_type: 'entity', label: 'PV', entity_ids: ['sensor.a']}];
const columns = [
  {label: 'Vormonat', range_key: 'month', offset: -1, hidden: true, decimals: 'auto'},
  {label: 'Monat', range_key: 'month', offset: 0, decimals: 'auto'},
  {label: 'Vorvormonat', range_key: 'month', offset: -2, hidden: true, decimals: 'auto'},
  {label: 'Vorjahr', range_key: 'month', offset: 0, year_over_year: true, decimals: 'auto'},
];
let asked = null;
const queryTable = async body => {
  asked = body.columns.map(c => [c.offset, c.year_over_year]);
  const value = c => (c.year_over_year ? 40 : c.offset === 0 ? 20 : c.offset === -2 ? 10 : 80);
  return {columns: body.columns.map(c => ({window_start: 0, window_end: 1, is_current: c.offset === 0,
    series: [{entity_id: 'sensor.a', unit: 'kWh', aggregation_type: 'counter', aggregates: {auto: value(c)}}]}))};
};
(async () => {
  const table = await TableTileRender.compute(columns, rows, {queryTable});
  const html = TableTileRender.buildHtml({...table, style: {show_deviation: true}});
  console.log(JSON.stringify({asked, html, heads: table.visibleCols.length}));
})();
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
def test_tiles_and_card_compare_against_a_hidden_column_like_the_editor() -> None:
    out = json.loads(subprocess.run(
        ["node", "-e", _NODE, str(JS)], capture_output=True, text=True, check=True,
    ).stdout)

    # Sichtbare zuerst, ausgeblendete hinten: bereits installierte Karten lesen die Antwort nach Position.
    assert out["asked"] == [[0, False], [0, True], [-2, False], [-1, False]] or out["asked"] == [[0, False], [0, True], [-1, False], [-2, False]]
    assert out["heads"] == 2
    # Editor: „Monat“ vergleicht mit der nächsten Vergleichsspalte rechts davon (Vorvormonat, ausgeblendet): +100 %.
    assert "+100" in out["html"]
    assert "Gegenüber Vorvormonat" in out["html"]


def test_the_editor_keeps_row_sums_and_group_members_per_column_and_row() -> None:
    editor = page_text("table_editor.html")

    assert "entity_ids: [...this.rows[index].entity_ids]" in editor
    assert "this._computedByUid" in editor
    duplicate = editor[editor.index("duplicateColumn(colUid) {"):editor.index("duplicateRow(rowUid) {")]
    assert "this.load()" in duplicate
