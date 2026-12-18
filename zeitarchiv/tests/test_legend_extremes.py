"""Min und Max der Chart-Legende: nur aus gemeldeten Werten, wie points_for_extremes() in storage/query.py."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from _paths import APP

JS = APP / "static/js"


def test_every_legend_skips_held_points_for_min_and_max() -> None:
    # Drei Stellen rechnen die Legende: Kachel und Karte, Chart-Editor, Verlauf einer Entität.
    for path in (JS / "legend-render.js", JS / "pages/chart_editor.js", JS / "pages/entity_detail.js"):
        text = path.read_text(encoding="utf-8")
        assert "filter(p => !p.held)" in text, path.name
        assert ".points.map(p => Number.isFinite(p.min)" not in text and " points.map(p => Number.isFinite(p.min)" not in text
SCRIPT = """
const fs = require('fs');
global.window = global;
global.t = (text) => text; global.t.n = (one) => one;
global.NumberFormat = {};
global.ChartTileRender = {fmtCompactNumber: String, stateRows() {}, switchOnDuration() {}, withOpacity() {}, durationSeries: () => false};
(0, eval)(fs.readFileSync(process.argv[1], 'utf8'));
const stats = (points) => {
  const item = window.LegendRender.buildStatsItem(
    {aggregation_type: 'standard', unit: 'W'}, points, 'P', '#000', {windowEnd: 0, timeline: false, effectiveDecimals: () => 0});
  return [item.min, item.max];
};
const held = {value: 500, min: 500, max: 500, held: true};
console.log(JSON.stringify([stats([held, {value: 233, min: 100, max: 120}]), stats([held])]));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
def test_held_values_do_not_set_min_and_max_of_the_legend() -> None:
    done = subprocess.run(
        ["node", "-e", SCRIPT, str(JS / "legend-render.js")], capture_output=True, text=True, check=True,
    )
    assert json.loads(done.stdout) == [["100 W", "120 W"], ["500 W", "500 W"]]
