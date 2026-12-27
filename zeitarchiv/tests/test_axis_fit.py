"""Linker Rand der Charts aus der gemessenen Breite der Y-Achsen-Beschriftung (axis-fit.js)."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from _paths import APP, TEMPLATES, page_text

JS = APP / "static" / "js" / "axis-fit.js"


def test_both_chart_pages_load_and_attach_axis_fit() -> None:
    for template, script in (("entity_detail.html", "pages/entity_detail.js"), ("chart_editor.html", "pages/chart_editor.js")):
        assert "js/axis-fit.js" in page_text(TEMPLATES / template), template
        assert "AxisFit.attach(chartInstance)" in (APP / "static" / "js" / script).read_text(encoding="utf-8"), script


def test_axis_fit_is_loaded_before_the_page_scripts() -> None:
    for template, page_script in (("entity_detail.html", "js/pages/entity_detail.js"), ("chart_editor.html", "js/pages/chart_editor.js")):
        html = page_text(TEMPLATES / template)
        assert html.index("js/axis-fit.js") < html.index(page_script), template


def test_axis_fit_measures_instead_of_guessing() -> None:
    text = JS.read_text(encoding="utf-8")
    assert "measureText" in text and "getViewLabels" in text
    assert "document.fonts.ready" in text


@pytest.mark.parametrize("fragment", ["counts.left !== 1 || counts.right > 1", "grid.length !== 1"])
def test_axis_fit_leaves_multi_axis_and_multi_grid_charts_alone(fragment: str) -> None:
    assert fragment in JS.read_text(encoding="utf-8")


def test_axis_fit_reserves_room_for_a_single_right_axis() -> None:
    # containLabel:false nimmt auch den Platz rechter Beschriftungen weg (Werte der zweiten Achse wurden abgeschnitten).
    assert "right: margins.right" in JS.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
@pytest.mark.parametrize("event", ["legendselected", "legendunselected", "legendselectchanged"])
def test_axis_fit_measures_again_when_the_legend_changes_the_scale(event: str) -> None:
    # Die Legende schaltet über dispatchAction, nicht über setOption: „23,5 °C“ passte sonst nicht in den Rand für „24 °C“.
    script = """
const fs = require('fs');
global.window = {};
global.document = {createElement: () => ({getContext: () => ({measureText: text => ({width: text.length * 7})})})};
eval(fs.readFileSync(process.argv[1], 'utf8'));
let labels = ['24 °C'];
let grid = {left: 24, right: 10, containLabel: true};
const handlers = {};
const axisLabel = {get: () => true, getFont: () => '12px mono'};
const axisModel = {
  axis: {position: 'left', getViewLabels: () => labels.map(formattedLabel => ({formattedLabel}))},
  getModel: () => axisLabel, get: () => true,
};
const chart = {
  isDisposed: () => false, getDom: () => ({clientWidth: 1000}), resize() {},
  getOption: () => ({grid: [grid]}), getModel: () => ({queryComponents: () => [axisModel]}),
  setOption(option) { grid = {...grid, ...option.grid}; },
  on(name, handler) { handlers[name] = handler; },
};
window.AxisFit.attach(chart);
chart.setOption({});
const before = grid.left;
labels = ['23,5 °C'];
if (handlers[process.argv[2]]) handlers[process.argv[2]]();
console.log(JSON.stringify([before, grid.left]));
"""
    result = subprocess.run(["node", "-e", script, str(JS), event], capture_output=True, text=True, check=True, timeout=20)
    assert json.loads(result.stdout) == [5 * 7 + 12, 7 * 7 + 12]
