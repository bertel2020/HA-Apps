"""„Werte anzeigen“ mit Vergleich: Zahlen auch über den blassen Balken, sofern sie nebeneinander passen."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from _paths import APP

JS = APP / "static/js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
def test_compare_labels_appear_all_or_none_depending_on_the_bar_width() -> None:
    script = """
const fs = require('fs');
global.window = global; global.document = {documentElement: {lang: 'de', dataset: {}}, body: {dataset: {}}};
global.t = s => s;
(0, eval)(fs.readFileSync(process.argv[1], 'utf8'));
const label = {show: true, formatter: p => p.value[1] === 0 ? '' : String(p.value[1])};
const main = {type: 'bar', label, data: [[0, 1234], [1, 5]]};
const cmp = {type: 'bar', label, compareLabel: true, data: [[0, 7], [1, 0]]};
const stacked = {type: 'bar', stack: 'a', label, data: [[0, 123456789]]};
const line = {type: 'line', data: [[0, 1]]};
window.NumberFormat.fitCompareLabels([main, cmp, stacked, line]);
const at = (width, text) => cmp.labelLayout({text, labelRect: {width: 6 * text.length}, rect: {width}});
console.log(JSON.stringify([at(28, '7'), at(12, '7'), at(12, ''), main.labelLayout === undefined]));
"""
    result = subprocess.run(["node", "-e", script, str(JS / "number-format.js")], capture_output=True, text=True, check=True)
    # Maßgeblich ist die längste Zahl aller Balken („1234“ = 24 px), nicht die eigene („7“ = 6 px).
    assert json.loads(result.stdout) == [{}, {"x": -9999, "y": -9999}, {}, True]


@pytest.mark.parametrize("name", ["chart-tile-render.js", "pages/chart_editor.js", "pages/entity_detail.js"])
def test_all_three_charts_label_the_compare_bars(name: str) -> None:
    source = (JS / name).read_text(encoding="utf-8")
    assert "compareLabel = true;" in source
    assert "NumberFormat.fitCompareLabels(" in source
