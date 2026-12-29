"""Reine Logik des Nachladens beim Zoom (static/js/zoom-refine.js, Roadmap 1.100), unter node ausgeführt."""
import json
import os
import shutil
import subprocess

import pytest

from _paths import APP

MODULE = APP / "static/js/zoom-refine.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")


def _run(expression: str):
    script = f"const z = require({json.dumps(str(MODULE))}); console.log(JSON.stringify({expression}));"
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)


HOUR = 3600e3


def test_no_window_without_a_zoom_or_axis_limits() -> None:
    assert _run("z.requestWindow(null, 0, 1e9)") is None
    assert _run("z.requestWindow({start: 0, end: 1000}, null, 1e9)") is None
    assert _run("z.requestWindow({start: 5, end: 5}, 0, 1e9)") is None


def test_the_window_covers_the_visible_part_with_a_margin_and_is_in_whole_seconds() -> None:
    start, end = 10 * HOUR, 12 * HOUR
    window = _run(f"z.requestWindow({{start: {start}, end: {end}}}, 0, {48 * HOUR})")
    assert window["from"] * 1000 <= start - HOUR and window["to"] * 1000 >= end + HOUR
    assert window["to"] - window["from"] < 4 * 3600 + 2 * 3600 + 5, "höchstens Ausschnitt plus die doppelte halbe Spanne und Rundung"
    assert isinstance(window["from"], int) and isinstance(window["to"], int)


def test_the_window_is_clamped_to_the_axis() -> None:
    window = _run(f"z.requestWindow({{start: {0.2 * HOUR}, end: {2.9 * HOUR}}}, 0, {3 * HOUR})")
    assert window["from"] == 0 and window["to"] <= 3 * 3600 + 2


def test_equal_visible_windows_give_equal_requests_after_rounding() -> None:
    a = _run(f"z.requestWindow({{start: {10 * HOUR}, end: {12 * HOUR}}}, 0, {48 * HOUR})")
    b = _run(f"z.requestWindow({{start: {10 * HOUR}, end: {12 * HOUR}}}, 0, {48 * HOUR})")
    assert a == b


def test_a_window_longer_than_the_raw_limit_gives_none() -> None:
    day = 24 * HOUR
    assert _run(f"z.requestWindow({{start: {day}, end: {7 * day}}}, 0, {30 * day})") is None
    assert _run(f"z.requestWindow({{start: {day}, end: {2 * day}}}, 0, {30 * day})") is not None


@pytest.mark.parametrize(("bucket", "span_ms", "width", "expected"), [
    (3600, 2 * 3600e3, 1000, True),      # Stundenwerte, zwei Stunden auf 1000 Pixeln
    (60, 7 * 86400e3, 1000, False),      # Minutenwerte auf eine Woche: ein Bildpunkt umfasst Stunden
    (60, 3600e3, 1000, True),
    (None, 3600e3, 1000, False),
    (3600, 0, 1000, False),
    (3600, 3600e3, 0, False),
])
def test_needs_refine(bucket, span_ms, width, expected) -> None:
    assert _run(f"z.needsRefine({json.dumps(bucket)}, {span_ms}, {width})") is expected


MAP = "r => [r.ts * 1000, r.value, r.ts * 1000, 'W', 1, false]"


def test_merge_replaces_the_coarse_points_inside_the_window_only() -> None:
    coarse = "[[0, 1], [3600000, 2], [7200000, 3], [10800000, 4]]"
    fine = "[{ts: 3700, value: 20}, {ts: 3800, value: 21}, {ts: 7000, value: 22}]"
    out = _run(f"z.merge({coarse}, {fine}, 3600000, 10800000, null, {MAP})")
    assert [p[0] for p in out] == [0, 3700000, 3800000, 7000000, 10800000]
    assert out[1][1] == 20 and out[-1][1] == 4


def test_merge_keeps_the_time_order_with_unsorted_input() -> None:
    out = _run(f"z.merge([[0, 1]], [{{ts: 9, value: 1}}, {{ts: 3, value: 2}}], 1000, 20000, null, {MAP})")
    assert [p[0] for p in out] == sorted(p[0] for p in out)


def test_merge_holds_the_last_value_to_the_end_of_the_window() -> None:
    out = _run(f"z.merge([[0, 1], [3600000, 2]], [{{ts: 3700, value: 20}}], 3000000, 3900000, 9000000, {MAP})")
    assert out[-1][0] == 9000000 and out[-1][1] == 20, "der letzte feine Wert wird gehalten, nicht der grobe"
    assert out[-1][2] == 3700000


def test_merge_does_not_add_a_hold_point_when_the_series_already_reaches_the_end() -> None:
    out = _run(f"z.merge([[0, 1], [9000000, 2]], [], 3000000, 4000000, 9000000, {MAP})")
    assert [p[0] for p in out] == [0, 9000000]


def test_merge_skips_rows_the_mapper_rejects() -> None:
    out = _run("z.merge([[0, 1]], [{ts: 5, value: null}, {ts: 6, value: 3}], 1000, 20000, null, r => r.value == null ? null : [r.ts * 1000, r.value, r.ts * 1000])")
    assert [p[0] for p in out] == [0, 6000]


def test_the_cache_is_least_recently_used() -> None:
    script = (
        "(() => { const c = z.createCache(2); c.set('a', 1); c.set('b', 2); c.get('a'); c.set('c', 3); "
        "return [c.get('a'), c.get('b'), c.get('c'), c.size]; })()"
    )
    assert _run(script) == [1, None, 3, 2]


# --- Ablauf (createController) mit einem Ersatz-Host ------------------------------------------------------------

HARNESS = r"""
const z = require(%(module)s);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const MAP = r => [r.ts * 1000, r.value, r.ts * 1000, r.value, null];
function make(opts = {}) {
  const log = {fetches: [], data: [], states: []};
  const series = [{id: 'val', entityId: 'sensor.a', coarse: [[0, 1], [3600000, 2], [7200000, 3]], bucketSeconds: 3600, mapRow: MAP, refined: false}];
  const state = {ctx: {series, windowEnd: 8000}, visible: {start: 3000000, end: 4000000}};
  const host = {
    ctx: () => state.ctx, visible: () => state.visible, axis: () => [0, 86400000], width: () => 800,
    fetchWindow: async (params, signal) => {
      log.fetches.push(params);
      if (opts.delay) await sleep(opts.delay);
      if (opts.fail) throw new Error('500');
      return {series: [{entity_id: 'sensor.a', thinned: !!opts.thinned, limit_exceeded: !!opts.limit,
        points: [{ts: 3500, value: 10}, {ts: 3600, value: 11}]}]};
    },
    setData: (updates, refined) => log.data.push({n: updates.length, refined, xs: updates[0].data.map(p => p[0])}),
    setState: s => log.states.push(s),
  };
  const ctl = z.createController(host, {delayMs: 5, failureHoldMs: 40, ...opts});
  return {ctl, log, state, series};
}
async function main() { %(body)s }
main().then(r => console.log(JSON.stringify(r)));
"""


def _flow(body: str):
    script = HARNESS % {"module": json.dumps(str(MODULE)), "body": body}
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)


def test_the_controller_debounces_and_loads_once_for_a_burst_of_zoom_events() -> None:
    out = _flow("const t = make(); for (let i = 0; i < 6; i++) { t.ctl.schedule(); await sleep(1); } await sleep(60); return t.log;")
    assert len(out["fetches"]) == 1
    assert out["fetches"][0]["raw"] == "true" and out["fetches"][0]["entity_ids"] == "sensor.a"
    assert int(out["fetches"][0]["to_ts"]) > int(out["fetches"][0]["from_ts"]) and out["fetches"][0]["px"] == "800"
    assert out["states"] == ["loading", "raw"] and out["data"][-1]["refined"] is True


def test_the_controller_replaces_the_window_and_keeps_the_coarse_points_outside() -> None:
    out = _flow("const t = make(); t.ctl.schedule(); await sleep(60); return t.log.data[0].xs;")
    assert 3500000 in out and 3600000 in out and 0 in out and 7200000 in out


def test_the_controller_runs_only_one_request_at_a_time_and_follows_up_afterwards() -> None:
    body = (
        "const t = make({delay: 30}); t.ctl.run(); await sleep(5); "
        "t.state.visible = {start: 3100000, end: 3900000}; t.ctl.run(); await sleep(150); "
        "return {n: t.log.fetches.length, states: t.log.states};"
    )
    out = _flow(body)
    assert out["n"] == 2, "die zweite Anfrage kommt erst nach der ersten"


def test_the_controller_drops_an_answer_for_an_old_chart() -> None:
    body = (
        "const t = make({delay: 30}); const p = t.ctl.run(); await sleep(5); "
        "t.state.ctx = {series: t.state.ctx.series.map(x => ({...x})), windowEnd: 8000}; await p; await sleep(20); "
        "return t.log.data.length;"
    )
    assert _flow(body) == 0


def test_the_controller_serves_a_repeated_window_from_its_cache_until_reset() -> None:
    body = (
        "const t = make(); await t.ctl.run(); t.state.ctx.series[0].refined = false; await t.ctl.run(); const a = t.log.fetches.length; "
        "t.ctl.reset(); t.state.ctx.series[0].refined = false; await t.ctl.run(); return [a, t.log.fetches.length];"
    )
    assert _flow(body) == [1, 2]


def test_the_controller_keeps_the_coarse_data_and_pauses_after_an_error() -> None:
    body = (
        "const t = make({fail: true}); await t.ctl.run(); await t.ctl.run(); const during = t.log.fetches.length; "
        "await sleep(60); await t.ctl.run(); return {during, after: t.log.fetches.length, states: t.log.states, data: t.log.data.length};"
    )
    out = _flow(body)
    assert out["during"] == 1 and out["after"] == 2, "innerhalb der Sperre keine Wiederholung, danach wieder"
    assert out["states"][:2] == ["loading", "error"] and out["data"] == 0


def test_the_controller_restores_the_coarse_data_when_the_zoom_is_reset_or_too_large() -> None:
    body = (
        "const t = make(); await t.ctl.run(); t.state.visible = null; await t.ctl.run(); "
        "t.state.visible = {start: 0, end: 20 * 86400000}; t.state.ctx.series[0].refined = true; await t.ctl.run(); "
        "return {refined: t.log.data.map(d => d.refined), states: t.log.states, coarse: t.log.data[1].xs};"
    )
    out = _flow(body)
    assert out["refined"][:2] == [True, False] and out["coarse"] == [0, 3600000, 7200000]
    assert out["states"][-1] == "toolarge" or out["states"][-1] == "", out["states"]


def test_the_controller_reports_thinned_and_limit_answers() -> None:
    assert _flow("const t = make({thinned: true}); await t.ctl.run(); return t.log.states;") == ["loading", "thinned"]
    out = _flow("const t = make({limit: true}); await t.ctl.run(); return {s: t.log.states, d: t.log.data.length};")
    assert out == {"s": ["loading", "limit"], "d": 0}


def test_cancel_stops_a_pending_debounce() -> None:
    assert _flow("const t = make(); t.ctl.schedule(); t.ctl.cancel(); await sleep(40); return t.log.fetches.length;") == 0


# --- Balken der Bereiche (createBarController) ------------------------------------------------------------------------
# Der Ersatz-Server zählt je Minute einen festen Wert: Die Summe der Balken muss vor und nach dem Verfeinern dieselbe sein.

BARS = r"""
const z = require(%(module)s);
const areas = require(%(areas)s);
globalThis.window = globalThis; globalThis.document = {documentElement: {dataset: {tz: 'Europe/Berlin'}}};
(0, eval)(require('fs').readFileSync(%(time)s, 'utf8'));
const cal = ServerTime.calendarSpan;
const at = (...p) => ServerTime.toEpoch(...p);
const HOUR = 3600, H = 3600e3;
const minute = (id, ts) => (id === 'sensor.b' ? 2 : 1) * (1 + (ts / 60) %% 7);
const amount = (id, from, to) => { let sum = 0; for (let t = from; t < to; t += 60) sum += minute(id, t); return sum; };
const spanOf = (ts, step, origin) => step.seconds ? [Math.floor(ts / step.seconds) * step.seconds, (Math.floor(ts / step.seconds) + 1) * step.seconds] : cal(ts, step, origin);
function sections(id, from, to, step, origin) {
  const out = [];
  for (let [a, b] = spanOf(from, step, origin); a < to; [a, b] = spanOf(b, step, origin)) out.push({ts: a, value: amount(id, a, b)});
  return out;
}
function make({start, end, step, bars = [['sensor.a', null]], visible, opts = {}, ...ctx}) {
  const log = {fetches: [], states: [], sets: 0}, state = {};
  state.ctx = {windowStart: start, periodEnd: end, bars: bars.map(([entityId, stackKey, own]) => ({
    id: 'm:' + entityId, entityId, stackKey, step: own || step, origin: start, coarse: sections(entityId, start, end, own || step, start),
  })), ...ctx};
  state.visible = visible; state.shown = new Map(state.ctx.bars.map(b => [b.id, b.coarse]));
  const host = {
    ctx: () => state.ctx, visible: () => state.visible && {start: state.visible[0] * 1000, end: state.visible[1] * 1000},
    axis: () => [start * 1000, end * 1000 - 1000], small: () => !!opts.small,
    fetchWindow: async params => {
      log.fetches.push(params);
      if (opts.fail) throw new Error('500');
      const own = areas.stepOf(+params.bucket);
      return {series: params.entity_ids.split(',').filter(id => id !== opts.missing).map(id => (id === opts.limited
        ? {entity_id: id, limit_exceeded: true, points: []}
        : {entity_id: id, points: sections(id, +params.from_ts, Math.min(+params.to_ts, end), own, start)}))};
    },
    setBars: (points, step) => { log.sets += 1; log.step = step; state.shown = points; }, setState: s => log.states.push(s),
  };
  const sum = id => state.shown.get('m:' + id).reduce((n, p) => n + p.value, 0);
  // Balken stehen lückenlos und ohne Überlappung nebeneinander.
  const tidy = id => {
    const bar = state.ctx.bars.find(b => b.entityId === id);
    const spans = areas.barLayout([{areaId: 'a', step: bar.step, origin: start, points: state.shown.get(bar.id)}])[0];
    return spans.every((s, i) => !i || s[0] === spans[i - 1][1]);
  };
  const steps = id => [...new Set(state.shown.get('m:' + id).map(p => p.step ? areas.stepSeconds(p.step) : 0))].sort((a, b) => a - b);
  return {ctl: z.createBarController(host, {delayMs: 1, failureHoldMs: 40}), log, state, sum, tidy, steps};
}
(async () => { %(body)s })().then(r => console.log(JSON.stringify(r)));
"""


def _bars(body: str):
    script = BARS % {
        "module": json.dumps(str(MODULE)), "areas": json.dumps(str(APP / "static/js/chart-areas.js")),
        "time": json.dumps(str(APP / "static/js/server-time.js")), "body": body,
    }
    run = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, env={**os.environ, "TZ": "America/New_York"})
    assert run.returncode == 0, run.stderr[-2000:]
    return json.loads(run.stdout)


@pytest.mark.parametrize("start, end, step, visible, expected", [
    # Woche, sechs Stunden über Mitternacht: zwei ganze Tage in Stunden
    ("at(2024,5,6)", "at(2024,5,13)", "{days: 1}", "[at(2024,5,8,22), at(2024,5,9,4)]", [0, 3600]),
    # Tag der Zeitumstellung im Frühjahr und im Herbst
    ("at(2024,3,25)", "at(2024,4,1)", "{days: 1}", "[at(2024,3,31,1), at(2024,3,31,6)]", [0, 900]),
    ("at(2024,10,21)", "at(2024,10,28)", "{days: 1}", "[at(2024,10,27,1), at(2024,10,27,3)]", [0, 300]),
    # Tag: Stunden zu Minuten; am Rand des Zeitraums
    ("at(2024,5,6)", "at(2024,5,7)", "{seconds: 3600}", "[at(2024,5,6), at(2024,5,6,0,40)]", [0, 60]),
    ("at(2024,5,6)", "at(2024,5,7)", "{seconds: 3600}", "[at(2024,5,6,23,20), at(2024,5,7) - 1]", [0, 60]),
    # Jahr: Monate zu Tagen, und zu Minuten mit Tagen für den Rest des Monats
    ("at(2024,1,1)", "at(2025,1,1)", "{months: 1}", "[at(2024,3,20), at(2024,4,10)]", [0, 86400]),
    ("at(2024,1,1)", "at(2025,1,1)", "{months: 1}", "[at(2024,3,31,1), at(2024,3,31,2)]", [0, 60, 86400]),
])
def test_finer_bars_add_up_to_the_same_sum_without_gaps_or_overlap(start, end, step, visible, expected) -> None:
    out = _bars(f"""const t = make({{start: {start}, end: {end}, step: {step}, visible: {visible}}});
      const before = t.sum('sensor.a'); await t.ctl.run();
      return {{before, after: t.sum('sensor.a'), tidy: t.tidy('sensor.a'), steps: t.steps('sensor.a'), states: t.log.states,
        points: Math.max(...t.log.fetches.map(f => (f.to_ts - f.from_ts) / f.bucket))}};""")
    assert out["after"] == pytest.approx(out["before"]) and out["tidy"]
    assert out["steps"] == expected and out["states"] == ["loading", "bars"]
    assert out["points"] < 3500, "auch in einem Jahr bleibt die Abfrage klein"


def test_all_members_of_a_stack_change_together_or_not_at_all() -> None:
    call = """const t = make({start: at(2024,5,6), end: at(2024,5,13), step: {days: 1}, visible: [at(2024,5,8,22), at(2024,5,9,4)],
      bars: [['sensor.a', 's'], ['sensor.b', 's'], ['sensor.c', null]], opts: %s}); await t.ctl.run();
      return [t.steps('sensor.a'), t.steps('sensor.b'), t.steps('sensor.c'), t.log.states.at(-1)];"""
    assert _bars(call % "{}") == [[0, 3600], [0, 3600], [0, 3600], "bars"]
    assert _bars(call % "{limited: 'sensor.b'}") == [[0], [0], [0, 3600], "limit"]
    assert _bars(call % "{missing: 'sensor.b'}") == [[0], [0], [0, 3600], "error"]


def test_a_member_that_is_fine_enough_already_counts_as_loaded() -> None:
    out = _bars("""const t = make({start: at(2024,5,6,10), end: at(2024,5,6,11), step: {seconds: 300}, visible: [at(2024,5,6,10,10), at(2024,5,6,10,30)],
      bars: [['sensor.a', 's'], ['sensor.b', 's', {seconds: 60}]]}); await t.ctl.run();
      return [t.log.fetches.map(f => f.entity_ids), t.steps('sensor.a'), t.steps('sensor.b')];""")
    assert out == [["sensor.a"], [0, 60], [0]]


def test_leaving_the_zoom_brings_the_coarse_bars_back_and_a_redraw_forgets_them() -> None:
    out = _bars("""const t = make({start: at(2024,5,6), end: at(2024,5,13), step: {days: 1}, visible: [at(2024,5,8,22), at(2024,5,9,4)]});
      await t.ctl.run(); t.state.visible = null; await t.ctl.run();
      const first = [t.log.sets, t.log.step, t.steps('sensor.a'), t.log.states.at(-1)];
      t.ctl.cancel(); await t.ctl.run(); return [...first, t.log.sets];""")
    assert out == [2, None, [0], "", 2]


def test_a_repeated_window_comes_from_the_cache_and_a_failure_is_not_repeated_at_once() -> None:
    call = """const t = make({start: at(2024,5,6), end: at(2024,5,13), step: {days: 1}, visible: [at(2024,5,8,22), at(2024,5,9,4)], opts: %s});
      await t.ctl.run(); await t.ctl.run(); return [t.log.fetches.length, t.log.states.at(-1), t.sum('sensor.a') > 0];"""
    assert _bars(call % "{}") == [1, "bars", True]
    assert _bars(call % "{fail: true}") == [1, "error", True]


def test_a_rolling_period_does_not_reach_in_front_of_its_beginning() -> None:
    out = _bars("""const start = at(2024,5,6,10,7);
      const t = make({start, end: at(2024,5,13,10,7), step: {days: 1}, visible: [start, start + 4 * HOUR]}); await t.ctl.run();
      return [+t.log.fetches[0].from_ts - start, t.tidy('sensor.a'), t.steps('sensor.a')];""")
    assert out == [0, True, [0, 900]]
