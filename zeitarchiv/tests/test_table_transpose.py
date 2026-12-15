"""Achsen tauschen (ROADMAP 1.86): die getauschte Tabelle zeigt dieselben Zellen, nur anders angeordnet."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from _paths import APP, TEMPLATES

JS = APP / "static" / "js"

SCRIPT = r"""
const fs = require('fs'); const vm = require('vm');
const js = process.argv[1];
globalThis.window = globalThis; globalThis.document = {documentElement: {lang: 'de'}};
globalThis.t = (s, p) => s.replace(/\{(\w+)\}/g, (m, k) => (p && k in p ? p[k] : m));
globalThis.ZA_FORMAT = 'de-DE';
globalThis.ServerTime = {withZone: o => ({...o, timeZone: 'Europe/Berlin'}),
  parts: e => { const d = new Date(e * 1000); return {year: d.getFullYear(), month: d.getMonth() + 1, day: d.getDate()}; }};
for (const f of ['number-format.js', 'html-escape.js', 'table-compute.js', 'table-tile-render.js']) {
  vm.runInThisContext(fs.readFileSync(js + '/' + f, 'utf8'));
}
const cell = (value, unit = 'kWh') => (value == null ? null : {value, unit});
const visibleCols = [
  {label: 'Dez 2026', range_key: 'month', offset: 0, decimals: '1', group_label: '2026'},
  {label: 'Nov 2026', range_key: 'month', offset: -1, decimals: '1', group_label: '2026'},
  {label: 'Dez 2025', range_key: 'month', offset: 0, year_over_year: true, decimals: '2', group_label: '2025'},
];
const allRows = [
  {row_type: 'separator', label: 'Macan', show_label: true},
  {row_type: 'entity', label: 'Ladung', entity_ids: ['sensor.a']},
  {row_type: 'entity', label: 'Kosten', entity_ids: ['sensor.b'], bold: true},
  {row_type: 'entity', label: 'Versteckt', entity_ids: ['sensor.h'], hidden: true},
  {row_type: 'separator', label: 'MG 4', show_label: true},
  {row_type: 'entity', label: 'Leer', entity_ids: ['sensor.e'], hide_if_empty: true},
  {row_type: 'entity', label: 'Ladung MG', entity_ids: ['sensor.c']},
  {row_type: 'formula', label: 'Gesamt', formula: 'A+E', accent: true},
];
const allValues = [
  [null, cell(210.4), cell(48.39, '€'), cell(5), null, cell(0), cell(152.3), cell(362.7)],
  [null, cell(188), cell(43.24, '€'), cell(6), null, null, cell(96.4), cell(284.4)],
  [null, cell(175.2), null, cell(7), null, cell(0), null, cell(175.2)],
];
const visibleRowIndexes = allRows.map((r, i) => (r.hidden ? -1 : i)).filter(i => i >= 0);
const args = {
  visibleCols, allRows, visibleRowIndexes, visibleRows: visibleRowIndexes.map(i => allRows[i]),
  values: allValues.map(c => visibleRowIndexes.map(i => c[i])), allValues,
  windowStarts: [1796083200, 1793404800, 1764547200], windowEnds: [1796500000, 1796083200, 1767225600],
  isCurrent: [true, false, false], elapsedSeconds: [null, 400000, null],
  rowSums: [null, cell(573.6), cell(91.63, '€'), null, null, cell(0), cell(248.7), cell(822.3)], sumOverlapping: true,
};
const style = {show_row_sum: true, row_sum_position: 'right'};
const gapArgs = (rows, extra = {}) => {
  const idx = rows.map((_, i) => i);
  const vals = visibleCols.map((_, ci) => rows.map((r, i) => (r.row_type === 'separator' ? null : cell(10 * (i + 1) + ci))));
  return {...args, allRows: rows, visibleRowIndexes: idx, visibleRows: rows, values: vals, allValues: vals,
    rowSums: rows.map(() => null), sumOverlapping: false, style: {transpose: true, ...extra}};
};
const ent = label => ({row_type: 'entity', label, entity_ids: ['sensor.x']});
const blank = (extra = {}) => ({row_type: 'separator', label: '', hide_line: true, ...extra});
const gapRows = [ent('A'), blank(), ent('B'), ent('C')];
console.log(JSON.stringify({
  gap: TableTileRender.buildHtml(gapArgs(gapRows)),
  gapLabelled: TableTileRender.buildHtml(gapArgs([ent('A'), blank({show_label: true, label: 'Neu'}), ent('B')])),
  gapSum: TableTileRender.buildHtml(gapArgs(gapRows, {show_row_sum: true, row_sum_position: 'right'})),
  gapEqual: TableTileRender.buildHtml(gapArgs(gapRows, {equal_value_cols: true})),
  gapDouble: TableTileRender.buildHtml(gapArgs([ent('A'), blank(), blank(), ent('B')])),
  gapLeading: TableTileRender.buildHtml(gapArgs([blank(), ent('A'), ent('B')])),
  normal: TableTileRender.buildHtml({...args, style}),
  transposed: TableTileRender.buildHtml({...args, style: {...style, transpose: true}}),
  sumTop: TableTileRender.buildHtml({...args, style: {show_row_sum: true, transpose: true}}),
  editor: TableTileRender.buildTransposedHtml({...args, style: {transpose: true},
    editor: {letters: TableCompute.rowLetters(allRows), numbers: [1, 2, 4], linkBase: '/base'}}),
  plain: TableTileRender.buildHtml({...args, style: {transpose: true}}),
}));
"""


@pytest.fixture(scope="module")
def html() -> dict:
    if shutil.which("node") is None:
        pytest.skip("node fehlt")
    run = subprocess.run(["node", "-e", SCRIPT, str(JS)], check=True, capture_output=True, text=True)
    return json.loads(run.stdout)


def _body_rows(table: str) -> list[str]:
    body = table.split("<tbody>", 1)[1]
    return re.findall(r"<tr[^>]*>(.*?)</tr>", body)


def _value_cells(row: str) -> list[str]:
    cells = re.findall(r'<td class="tbl-num[^"]*"[^>]*>(.*?)</td>', row)
    return [re.sub(r"<[^>]+>", "", c) for c in cells]


def test_every_value_lands_in_the_mirrored_cell(html: dict) -> None:
    normal = [_value_cells(r) for r in _body_rows(html["normal"]) if "tbl-separator-row" not in r]
    normal = [cells[:3] for cells in normal if cells]  # ohne Σ-Spalte rechts
    transposed = [
        _value_cells(r) for r in re.findall(r"<tr(?![^>]*tbl-t-)[^>]*>(.*?)</tr>", html["transposed"].split("<tbody>", 1)[1])
    ]
    assert normal == [list(col) for col in zip(*transposed, strict=True)]


def test_sections_become_heads_and_column_groups_become_rows(html: dict) -> None:
    table = html["transposed"]
    assert '<th colspan="2" class="tbl-group-header">Macan</th>' in table
    assert '<th colspan="2" class="tbl-group-header tbl-t-section">MG 4</th>' in table
    assert table.count('class="tbl-t-midrow"') == 2
    assert ">Versteckt<" not in table and ">Leer<" not in table  # ausgeblendet / bei leer ausblenden
    assert '<th class="tbl-t-bold">Kosten</th>' in table
    assert '<th class="tbl-t-accent">Gesamt</th>' in table


def test_the_sum_column_becomes_a_sum_row_with_its_warning(html: dict) -> None:
    rows = _body_rows(html["transposed"])
    assert "tbl-sum-warn" in rows[-1] and "tbl-t-sumrow-bottom" in html["transposed"]
    top = _body_rows(html["sumTop"])
    assert "tbl-sum-head" in top[0]
    assert "tbl-t-sumrow" not in html["plain"]


def test_editing_aids_follow_their_rows_and_periods(html: dict) -> None:
    editor = html["editor"]
    # Buchstaben aus allen Datenzeilen: C ist die ausgeblendete, D die leere Zeile — E und F behalten ihren.
    # Nur als Attribut: die grauen Kreise zeichnet der Editor außerhalb der Tabelle (syncTransposedMarks()).
    assert re.findall(r'data-t-letter="(\w)"', editor) == ["A", "B", "E", "F"]
    assert re.findall(r'data-t-number="(\d+)"', editor) == ["1", "2", "4"]
    assert '<a href="/base/entities/sensor.a">Ladung</a>' in editor
    assert "data-t-" not in html["plain"] and "<a href" not in html["plain"]


def test_switch_csv_and_preview_are_wired() -> None:
    main = (APP / "main.py").read_text(encoding="utf-8")
    assert "transpose: bool = False" in main
    compute = (JS / "table-compute.js").read_text(encoding="utf-8")
    assert "if (style.transpose) classes.push('tbl-style-transposed');" in compute
    editor = (JS / "pages" / "table_editor.js").read_text(encoding="utf-8")
    assert "const matrix = this.style.transpose ?" in editor
    template = (TEMPLATES / "table_editor.html").read_text(encoding="utf-8")
    assert '@click="style.transpose = !style.transpose"' in template
    assert "table-tile-render.js" in template
    assert "syncTransposedMarks()" in template and "tTopSlots" in template and "tLeftSlots" in template


def test_a_blank_row_becomes_an_empty_spacer_column(html: dict) -> None:
    table = html["gap"]
    assert "tbl-t-gap" not in table
    # Kopf: A, Spacer, B, C — und in jeder Zeitraum-Zeile an derselben Stelle
    assert re.search(r'<th>A</th><th class="tbl-t-spacer" aria-hidden="true"></th><th>B</th><th>C</th>', table)
    rows = [r for r in _body_rows(table) if "tbl-label-col" in r]  # ohne Gruppen-Zwischenzeilen
    assert len(rows) == 3
    assert all(r.count('class="tbl-t-spacer"') == 1 for r in rows)
    assert all(len(_value_cells(r)) == 3 for r in rows)  # der Spacer ist keine Wertzelle


def test_spacer_in_group_heads_sum_row_midrow_and_column_widths(html: dict) -> None:
    assert '<th class="tbl-t-spacer" aria-hidden="true"></th><th colspan="1" class="tbl-group-header">Neu</th>' in html["gapLabelled"]
    sum_rows = [r for r in _body_rows(html["gapSum"]) if "tbl-sum-head" in r]
    assert sum_rows and sum_rows[0].count('class="tbl-t-spacer"') == 1
    assert 'class="tbl-t-midrow"><td colspan="5">' in html["gap"]  # Beschriftung + 3 Größen + Spacer
    assert html["gapEqual"].count("<col ") == 5 and '<col style="width:14px">' in html["gapEqual"]


def test_only_one_spacer_between_sections_and_none_at_the_start(html: dict) -> None:
    assert html["gapDouble"].count('<th class="tbl-t-spacer"') == 1
    assert "tbl-t-spacer" not in html["gapLeading"]
