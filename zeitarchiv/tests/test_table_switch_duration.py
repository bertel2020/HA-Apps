"""Tabellenzelle eines Schalters (Auto/Σ): die Einschaltdauer in Sekunden wird als Zeit angezeigt, nicht als nackte Zahl."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from _paths import APP

COMPUTE = APP / "static/js/table-compute.js"

SCRIPT = r"""
const fs = require('fs');
global.window = {NumberFormat: {fmt: (v, d) => d == null ? String(v) : v.toFixed(d), DECIMAL_SEP: ',',
  fmtDuration: s => { const t = Math.round(s), h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60);
    return h > 0 ? (m > 0 ? `${h}h ${m}m` : `${h}h`) : (m > 0 ? `${m}m` : `${t % 60}s`); }}};
global.t = s => s;
global.t.n = (one, other, n) => (n === 1 ? one : other);
global.document = {documentElement: {lang: 'de'}};
require('vm').runInThisContext(fs.readFileSync(process.argv[1], 'utf8'));
const TC = window.TableCompute;
const sw = (id, aggregates) => ({entity_id: id, unit: '', decimals: null, aggregation_type: 'switch', aggregates});
const run = async (rows, series) => TC.computeValues('', [{range_key: 'day', offset: 0}], rows, {queryTable: async () => ({columns: [{series}]})});
(async () => {
  const one = await run([{row_type: 'entity', entity_ids: ['switch.a'], aggregation: 'auto'}], [sw('switch.a', {auto: 1136})]);
  const cell = one.values[0][0];
  const count = await run([{row_type: 'entity', entity_ids: ['switch.a'], aggregation: 'count_sum'}], [sw('switch.a', {count_sum: 4})]);
  console.log(JSON.stringify({text: TC.cellText(cell, 'auto'), value: cell.value, unit: TC.cellUnit(cell),
    count: TC.cellText(count.values[0][0], 'auto')}));
})();
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
def test_switch_duration_cell_is_shown_as_time() -> None:
    out = subprocess.run(["node", "-e", SCRIPT, str(COMPUTE)], capture_output=True, text=True, check=True)
    result = json.loads(out.stdout)
    assert result["text"] == "18m"  # 1136 s, nicht „1.136“
    assert result["value"] == 1136  # gerechnet wird weiter in Sekunden
    assert result["unit"] == ""
    assert result["count"] == "4 Einschaltungen"  # die Anzahl bleibt eine Zahl mit Einheit

