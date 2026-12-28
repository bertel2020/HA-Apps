"""Tooltips der Diagramme bleiben im Fenster (TooltipHold.attach in tooltip-hold.js).

ECharts klappt einen Tooltip nach links um, sobald er rechts über das Diagramm ragt, prüft aber nicht, ob er dann links
aus dem Fenster läuft: Auf dem Handy fehlten so die Namen. `confine` allein genügt nicht, denn bei langen Namen ist der
Tooltip breiter als das Diagramm.
"""

from __future__ import annotations

import json
import re
import subprocess

import pytest

from _paths import APP, TEMPLATES, page_text

JS = APP / "static" / "js"

SCRIPT = r"""
const win = {};
new Function('window', 'document', require('fs').readFileSync(process.argv[1], 'utf8'))(win, {});
const {vw, left, width, height, x, y, w, h, tooltip} = JSON.parse(process.argv[2]);
let seen = null;
const chart = {
  setOption: (option, ...rest) => { seen = {option, rest}; return 'ok'; },
  getDom: () => ({ownerDocument: {documentElement: {clientWidth: vw}}, getBoundingClientRect: () => ({left})}),
};
win.TooltipHold.attach(chart);
const given = {tooltip, series: [1]};
const result = chart.setOption(given, true);
const tip = seen.option.tooltip;
console.log(JSON.stringify({
  result, rest: seen.rest, series: seen.option.series, tip, untouched: given.tooltip === tooltip && !('position' in (tooltip || {})),
  pos: tip && typeof tip.position === 'function' ? tip.position([x, y], [], null, null, {contentSize: [w, h], viewSize: [width, height]}) : null,
}));
"""

PHONE = {"vw": 375, "left": 41, "width": 293, "height": 420, "y": 200, "h": 229, "tooltip": {"trigger": "axis"}}


def _run(**case) -> dict:
    run = subprocess.run(
        ["node", "-e", SCRIPT, str(JS / "tooltip-hold.js"), json.dumps(case)], check=True, capture_output=True, text=True
    )
    return json.loads(run.stdout)


@pytest.mark.parametrize("x", [0, 90, 150, 293])
@pytest.mark.parametrize("w", [120, 300, 359])
def test_a_tooltip_stays_inside_a_narrow_window(x: int, w: int) -> None:
    pos = _run(**PHONE, x=x, w=w)["pos"]
    on_screen = PHONE["left"] + pos[0]
    assert on_screen >= 8
    assert on_screen + w <= PHONE["vw"] - 8


def test_with_enough_room_the_position_is_the_one_echarts_picks() -> None:
    desktop = {"vw": 1400, "left": 300, "width": 800, "height": 420, "w": 300, "h": 200, "tooltip": {"trigger": "axis"}}
    assert _run(**desktop, x=100, y=50)["pos"] == [120, 70]
    # rechts und unten kein Platz im Diagramm: umklappen
    assert _run(**desktop, x=700, y=300)["pos"] == [380, 80]


def test_long_names_may_wrap_instead_of_leaving_the_window() -> None:
    css = _run(**PHONE, x=90, w=300)["tip"]["extraCssText"]
    assert "max-width:calc(100vw - 16px)" in css
    assert "white-space:normal" in css


def test_other_options_and_arguments_pass_through() -> None:
    out = _run(**PHONE, x=90, w=300)
    assert out["result"] == "ok"
    assert out["rest"] == [True]
    assert out["series"] == [1]
    assert out["tip"]["trigger"] == "axis"
    assert out["untouched"]


@pytest.mark.parametrize("tooltip", [None, {"show": False}, {"position": "top"}, {"confine": True}])
def test_missing_hidden_or_placed_tooltips_are_left_alone(tooltip: dict | None) -> None:
    assert _run(**{**PHONE, "tooltip": tooltip}, x=90, w=300)["tip"] == tooltip


@pytest.mark.parametrize("script", ["pages/chart_editor.js", "pages/entity_detail.js", "pages/statistik.js", "dashboard-tiles.js", "energiedashboard.js"])
def test_every_chart_instance_is_attached(script: str) -> None:
    source = (JS / script).read_text(encoding="utf-8")
    assert source.count("TooltipHold.attach(") == len(re.findall(r"= echarts\.init\(", source))


@pytest.mark.parametrize(("page", "script"), [
    ("entity_detail.html", "js/pages/entity_detail.js"),
    ("statistik.html", "js/pages/statistik.js"),
    ("energiedashboard.html", "js/energiedashboard.js"),
])
def test_a_page_loads_the_helper_before_its_script(page: str, script: str) -> None:
    html = page_text(TEMPLATES / page)
    assert html.index("js/tooltip-hold.js") < html.index(script)
