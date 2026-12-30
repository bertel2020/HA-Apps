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


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
def test_axis_fit_leaves_two_areas_alone_but_measures_their_labels() -> None:
    """Bei mehreren Bereichen rechnet chart-areas.js die Ränder, für alle Bereiche dieselben. AxisFit liefert nur die Breiten.

    getOption() kopiert dabei alle Daten und darf deshalb gar nicht erst aufgerufen werden: das liefe bei jedem Bild des Zooms."""
    script = """
const fs = require('fs');
global.window = {};
global.document = {createElement: () => ({getContext: () => ({measureText: text => ({width: text.length * 7})})})};
eval(fs.readFileSync(process.argv[1], 'utf8'));
const chart = require(process.argv[2]).init(null, null, {renderer: 'svg', ssr: true, width: 800, height: 400});
chart.getDom = () => ({clientWidth: 800});
let copies = 0;
const getOption = chart.getOption.bind(chart);
chart.getOption = () => { copies += 1; return getOption(); };
window.AxisFit.attach(chart);
const axis = (gridIndex, unit) => ({type: 'value', gridIndex, min: 0, max: 100, axisLabel: {formatter: v => v + unit}});
chart.setOption({animation: false, grid: [{left: 50, right: 20, height: 100}, {left: 50, right: 20, top: 200, height: 100}],
  xAxis: [{type: 'time', gridIndex: 0}, {type: 'time', gridIndex: 1}], yAxis: [axis(0, ' W'), axis(1, ' ct/kWh')], series: []});
const seen = copies;
console.log(JSON.stringify([seen, getOption().grid.map(g => [g.left, g.right, !!g.containLabel]),
  chart.getModel().queryComponents({mainType: 'yAxis'}).map(window.AxisFit.labelWidth)]));
process.exit(0);
"""
    result = subprocess.run(["node", "-e", script, str(JS), str(APP / "static/vendor/echarts.min.js")], capture_output=True, text=True, check=True, timeout=20)
    assert json.loads(result.stdout) == [0, [[50, 20, False]] * 2, [len("100 W") * 7, len("100 ct/kWh") * 7]]


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
def test_axis_fit_keeps_the_page_margin_when_the_left_axis_has_no_labels() -> None:
    """Zeitstrahl: leere Kategorien links. Mit 12 px Rand war die erste Datumsbeschriftung angeschnitten („1.12.“)."""
    script = """
const fs = require('fs');
global.window = {};
global.document = {createElement: () => ({getContext: () => ({measureText: text => ({width: text.length * 7})})})};
eval(fs.readFileSync(process.argv[1], 'utf8'));
let grid = {left: 24, right: 20, containLabel: true};
const axisLabel = {get: () => true, getFont: () => '12px mono'};
const axisModel = {
  axis: {position: 'left', getViewLabels: () => ['', '', ''].map(formattedLabel => ({formattedLabel}))},
  getModel: () => axisLabel, get: () => true,
};
const chart = {
  isDisposed: () => false, getDom: () => ({clientWidth: 1000}), resize() {},
  getOption: () => ({grid: [grid]}), getModel: () => ({queryComponents: () => [axisModel]}),
  setOption(option) { grid = {...grid, ...option.grid}; }, on() {},
};
window.AxisFit.attach(chart);
chart.setOption({});
chart.resize();
console.log(JSON.stringify([grid.left, grid.containLabel]));
"""
    result = subprocess.run(["node", "-e", script, str(JS)], capture_output=True, text=True, check=True, timeout=20)
    assert json.loads(result.stdout) == [24, True]
