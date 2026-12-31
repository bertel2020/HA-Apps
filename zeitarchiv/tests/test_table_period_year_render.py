"""Kalenderjahr in Rechenkern und Tabellen-Darstellung (ROADMAP 1.111)."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from _paths import APP

JS = APP / "static" / "js"

SCRIPT = r"""
const fs = require('fs'); const vm = require('vm');
globalThis.window = globalThis; globalThis.document = {documentElement: {lang: 'de'}};
globalThis.t = (s, p) => s.replace(/\{(\w+)\}/g, (m, k) => (p && k in p ? p[k] : m));
globalThis.ZA_FORMAT = 'de-DE';
globalThis.ServerTime = {withZone: o => ({...o, timeZone: 'Europe/Berlin'}),
  parts: e => { const d = new Date(e * 1000); return {year: d.getFullYear(), month: d.getMonth() + 1, day: d.getDate()}; }};
for (const f of ['number-format.js', 'html-escape.js', 'table-compute.js', 'table-tile-render.js']) {
  vm.runInThisContext(fs.readFileSync(process.argv[1] + '/' + f, 'utf8'));
}
const col = (range_key, offset, extra = {}) => ({label: range_key + offset, range_key, offset, decimals: '0', ...extra});
const vy = (offset) => col('month', offset, {year_over_year: true});
const blocks = [col('month', -11), col('month', -10), col('month', -9), vy(-11), vy(-10), vy(-9)];
const compare = [col('month', -1), col('day', -1), col('year', -1), vy(0)].map(c => [
  TableCompute.isComparisonColumn(c, null), TableCompute.isComparisonColumn(c, 0)]);
const rows = [
  {row_type: 'entity', label: 'PV', entity_ids: ['sensor.a']},
  {row_type: 'formula', label: 'Doppelt', formula: 'A*2'},
];
const columns = [col('month', -11), col('month', -10), col('month', -9)];
let asked = null;
const queryTable = async body => {
  asked = body.period_year;
  return {calendar_year: 2025, columns: [5, 7, null].map(v => ({window_start: 0, window_end: 1,
    series: v == null ? [] : [{entity_id: 'sensor.a', unit: 'kWh', aggregation_type: 'counter', aggregates: {auto: v}}]}))};
};
(async () => {
  const table = await TableTileRender.compute(columns, rows, {periodYear: 0, queryTable});
  const style = {show_row_sum: true, show_deviation: true};
  console.log(JSON.stringify({
    compare, asked,
    pairs: [0, 1, 2].map(i => TableCompute.comparisonIndexForBase(blocks, i, 0)),
    sums: table.rowSums.map(c => c && c.value),
    future: table.values[2].map(c => c && {value: c.value, error: !!c.error}),
    html: TableTileRender.buildHtml({...table, style}),
    transposed: TableTileRender.buildHtml({...table, style: {...style, transpose: true}}),
    relativeHtml: TableTileRender.buildHtml({...table, calendarYear: null, style}),
  }));
})();
"""


@pytest.fixture(scope="module")
def out() -> dict:
    if shutil.which("node") is None:
        pytest.skip("node fehlt")
    run = subprocess.run(["node", "-e", SCRIPT, str(JS)], capture_output=True, text=True, check=True)
    return json.loads(run.stdout)


def test_in_a_calendar_year_earlier_months_are_not_comparisons(out) -> None:
    # [relativ, Kalender] für Monat −1, Tag −1, Jahr −1, Vorjahresmonat
    assert out["compare"] == [[True, False], [True, True], [True, True], [True, True]]


def test_blocks_of_months_and_previous_year_months_pair_by_month(out) -> None:
    assert out["pairs"] == [3, 4, 5]


def test_the_year_goes_to_the_query(out) -> None:
    assert out["asked"] == 0


def test_sum_and_formula_cope_with_a_future_month(out) -> None:
    assert out["sums"][0] == 12
    assert out["future"] == [None, {"value": None, "error": False}]


def test_the_corner_cell_names_the_year(out) -> None:
    for html in (out["html"], out["transposed"]):
        assert ">2025</th>" in html
    assert ">2025</th>" not in out["relativeHtml"]
    assert "tbl-cell-deviation" not in out["html"]  # Februar gegen Januar ist keine Abweichung
