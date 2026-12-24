"""Legende: Doppelklick, Strg/⌘-Klick und langes Drücken zeigen nur eine Serie (ROADMAP 1.102).

legend-solo.js läuft in node; dazu die Verdrahtung auf Chart-Seite und Dashboard-Kachel.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from _paths import APP, template_text

JS = APP / "static/js"
SOLO = JS / "legend-solo.js"

PRELUDE = """
const fs = require('fs');
global.window = {}; global.t = s => s;
let timers = [];
global.setTimeout = fn => { timers.push(fn); return timers.length; };
global.clearTimeout = id => { if (id) timers[id - 1] = null; };
const runTimers = () => { const due = timers; timers = timers.map(() => null); due.forEach(fn => fn && fn()); };
(0, eval)(fs.readFileSync(process.argv[1], 'utf8'));
const L = window.LegendSolo;
// Kleinstes Ereignisziel: capture zuerst, stopPropagation beendet die Kette.
function makeRoot() {
  const handlers = [];
  return {
    contains: () => true,
    addEventListener: (type, fn, capture) => handlers.push({type, fn, capture: !!capture}),
    emit(type, props = {}) {
      const e = {target: {closest: () => props.item ?? 'a'}, isPrimary: true, pointerType: 'touch', clientX: 0, clientY: 0,
        stopped: false, prevented: false, stopPropagation() { this.stopped = true; }, preventDefault() { this.prevented = true; }, ...props};
      handlers.filter(h => h.type === type).sort((a, b) => b.capture - a.capture).forEach(h => { if (!e.stopped) h.fn(e); });
      return e;
    },
  };
}
"""


def run(body: str):
    if not shutil.which("node"):
        pytest.skip("node fehlt")
    script = PRELUDE + f"console.log(JSON.stringify((() => {{ {body} }})()));"
    done = subprocess.run(["node", "-e", script, str(SOLO)], check=True, capture_output=True, text=True)
    return json.loads(done.stdout)


@pytest.mark.parametrize(
    ("hidden", "key", "expected"),
    [
        ([], "b", ["a", "c"]),  # isolieren
        (["a", "c"], "b", []),  # noch einmal: wieder alle
        (["a", "c"], "a", ["b", "c"]),  # von einer Serie direkt zur nächsten
        (["b"], "b", ["a", "c"]),  # eine ausgeblendete Serie isolieren blendet sie ein
        (["a"], "b", ["a", "c"]),  # einzeln Ausgeblendetes zählt nicht als "schon isoliert"
        (["x"], "b", ["x", "a", "c"]),  # nicht in der Legende geführt: unverändert
        (["x", "a", "c"], "b", ["x"]),
        (["a"], "fremd", ["a"]),
    ],
)
def test_next_hidden(hidden, key, expected) -> None:
    assert run(f"return L.nextHidden({json.dumps(hidden)}, ['a', 'b', 'c'], {json.dumps(key)});") == expected


def test_single_series_stays_visible() -> None:
    assert run("return L.nextHidden([], ['a'], 'a');") == []


def test_visibility_is_sent_in_two_bundled_actions() -> None:
    calls = run("""
      const calls = [];
      L.applyVisibility({dispatchAction: a => calls.push(a)},
        [{name: 'a', visible: false}, {name: 'b', visible: true}, {name: 'c', visible: false}]);
      L.applyVisibility({dispatchAction: a => calls.push(a)}, [{name: 'a', visible: true}]);
      return calls;""")
    assert calls == [
        {"type": "legendUnSelect", "batch": [{"name": "a"}, {"name": "c"}]},
        {"type": "legendSelect", "batch": [{"name": "b"}]},
        {"type": "legendSelect", "batch": [{"name": "a"}]},
    ]


def test_long_press_isolates_once_and_swallows_the_click() -> None:
    result = run("""
      const root = makeRoot(), solo = [];
      L.bindGestures(root, '.x', item => solo.push(item));
      root.emit('pointerdown', {item: 'b'});
      runTimers();
      const menu = root.emit('contextmenu');
      root.emit('pointerup');
      const first = root.emit('click'), second = root.emit('click');
      return [solo, menu.prevented, first.stopped, second.stopped];""")
    assert result == [["b"], True, True, False]


def test_android_context_menu_counts_as_long_press() -> None:
    result = run("""
      const root = makeRoot(), solo = [];
      L.bindGestures(root, '.x', item => solo.push(item));
      root.emit('pointerdown', {item: 'b'});
      const menu = root.emit('contextmenu');
      root.emit('pointercancel');
      runTimers();
      return [solo, menu.prevented];""")
    assert result == [["b"], True]


def test_tap_scroll_and_mouse_are_no_long_press() -> None:
    result = run("""
      const root = makeRoot(), solo = [];
      L.bindGestures(root, '.x', item => solo.push(item));
      root.emit('pointerdown'); root.emit('pointerup'); runTimers();
      const tap = root.emit('click');
      root.emit('pointerdown'); root.emit('pointermove', {clientY: 30}); runTimers();
      root.emit('pointerdown', {pointerType: 'mouse'}); runTimers();
      const menu = root.emit('contextmenu');
      return [solo, tap.stopped, menu.prevented];""")
    assert result == [[], False, False]


def test_double_click_does_not_select_text() -> None:
    result = run("""
      const root = makeRoot();
      L.bindGestures(root, '.x', () => {});
      return [root.emit('mousedown', {detail: 1}).prevented, root.emit('mousedown', {detail: 2}).prevented];""")
    assert result == [False, True]


def test_donut_tooltip_survives_a_slice_that_just_disappeared() -> None:
    """ECharts öffnet den Tooltip nach dem Aus- oder Einblenden erneut, auch über einer verschwindenden Scheibe ohne Datenindex."""
    for path, name in ((JS / "pages/chart_editor.js", "this.series"), (JS / "chart-tile-render.js", "series")):
        source = path.read_text(encoding="utf-8")
        after = source[source.index(f"const s = {name}[p.dataIndex];"):]
        assert after.split("\n")[1].strip().startswith("if (!s) return '';"), path.name


def test_chart_page_and_tiles_use_the_shared_logic() -> None:
    editor = (JS / "pages/chart_editor.js").read_text(encoding="utf-8")
    tiles = (JS / "dashboard-tiles.js").read_text(encoding="utf-8")
    for source in (editor, tiles):
        for name in ("nextHidden", "applyVisibility", "bindGestures", "wantsSolo"):
            assert f"LegendSolo.{name}(" in source
    assert "legendCompanions[stat.name]" in editor
    assert "listed.includes(x.legendOwner)" in tiles
    template = template_text("chart_editor.html")
    # Ein <button> löst bei ⌘ + Enter keinen Klick aus.
    assert '@keydown.enter="LegendSolo.wantsSolo($event)' in template
    # Chips und Tabelle.
    assert template.count('@dblclick="onLegendDblclick(stat.entityId, $event)"') == 2
    assert template.count(':data-legend-entity="stat.entityId"') == 2


@pytest.mark.parametrize(
    ("template", "consumer"),
    [
        ("chart_editor.html", "js/pages/chart_editor.js"),
        ("dashboard_detail.html", "js/dashboard-tiles.js"),
        ("entities.html", "js/dashboard-tiles.js"),
    ],
)
def test_script_is_loaded_before_its_consumer(template, consumer) -> None:
    text = template_text(template)
    assert 0 < text.index("js/legend-solo.js") < text.index(consumer)
