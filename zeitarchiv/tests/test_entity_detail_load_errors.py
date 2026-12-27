"""Entitätsseite: ein HTTP-Fehler beim Laden ist kein leerer Zeitraum (Code-Review F-M1).

Ein einzelnes 503 (Index belegt) setzte vorher Fenster und „aktuell“ auf undefined: Das Chart blieb leer, das Nachladen
stand dauerhaft auf „vergangen“. Jetzt gilt es als Ladefehler, und beim stillen Nachladen bleibt der Stand unberührt."""

from __future__ import annotations

import json
import re
import subprocess

import pytest

from _paths import APP_JS

SCRIPT = APP_JS / "pages" / "entity_detail.js"

_RUNNER = r"""
const [method, status, silent] = process.argv.slice(1);
const vm = require('vm');
const payload = {points: [[1, 2]], window_start: 100, window_end: 200, period_end: 200, is_current: true,
                 aggregation_type: 'standard', states: [], marked_ranges: [], marked_total: 0};
const ctx = {
  BASE: '', ENTITY_ID: 'sensor.a', URLSearchParams,
  StateEntities: {SERVER_SHARE_RANGES: [], COLUMN_RANGES: []},
  document: {getElementById: () => null},
  Date, Math, String, Number,
  fetch: async () => ({ok: Number(status) === 200, status: Number(status), json: async () => payload}),
};
vm.createContext(ctx);
vm.runInContext('const component = {' + method + '};', ctx);
const state = {
  _requestId: 0, loading: false, loadError: false, range: 'day', offset: 0, continuous: false, compare: false,
  compareMode: 'off', raw: false, chartType: 'line', showMarked: false, isState: false, stateMode: '',
  points: [['alt', 1]], isCurrent: true, windowStart: 1, refreshFacts() {}, closePick() {}, render() {}, $nextTick(fn) {},
};
ctx.__state = state;
vm.runInContext('component.load.call(__state, {silent: ' + (silent === 'true') + '})', ctx).then(() => {
  console.log(JSON.stringify({loading: state.loading, loadError: state.loadError, points: state.points,
                              windowStart: state.windowStart, isCurrent: state.isCurrent}));
});
"""


def _run(status: int, silent: bool) -> dict:
    source = SCRIPT.read_text(encoding="utf-8")
    match = re.search(r"^( *)async load\(\{silent = false\} = \{\}\) \{.*?^\1\}", source, re.M | re.S)
    assert match
    result = subprocess.run(
        ["node", "-e", _RUNNER, match.group(0).strip(), str(status), str(silent).lower()],
        check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout)


def test_a_server_error_is_a_load_error_not_an_empty_period() -> None:
    state = _run(503, silent=False)
    assert state["loadError"] is True and state["loading"] is False
    assert state["points"] == [["alt", 1]] and state["windowStart"] == 1  # nichts überschrieben


def test_a_failed_silent_refresh_leaves_the_chart_and_the_refresh_state_alone() -> None:
    state = _run(503, silent=True)
    assert state["loadError"] is False and state["isCurrent"] is True
    assert state["points"] == [["alt", 1]] and state["windowStart"] == 1


@pytest.mark.parametrize("silent", [False, True])
def test_a_successful_load_still_applies_the_result(silent) -> None:
    state = _run(200, silent=silent)
    assert state["points"] == [[1, 2]] and state["windowStart"] == 100 and state["isCurrent"] is True
    assert state["loadError"] is False
