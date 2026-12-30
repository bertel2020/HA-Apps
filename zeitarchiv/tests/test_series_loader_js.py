"""Serien in Blöcken laden (static/js/series-loader.js), mit gestellten Antworten in node."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from _paths import APP_JS
from app.limits import CHART_BLOCK_ENTITIES

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

_CODE = r"""
const [dir, scenario] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const SeriesLoader = require(`${dir}/series-loader.js`);
const ids = n => Array.from({length: n}, (_, i) => `sensor.s${String(i).padStart(2, '0')}`);
let running = 0, most = 0;
const log = [];
// Antwort je Anfrage: answer(kind, ids, Nummer) -> Daten, {status} oder 'offline'. Spätere Anfragen sind schneller fertig.
let answer = (kind, list, n) => window_(list, 1000 + n, 2000 + n);
const window_ = (list, start, end, extra = {}) => ({
  window_start: start, window_end: end, period_end: 3000, is_current: true,
  series: list.map(id => ({entity_id: id, points: [{ts: start, value: 1, held: true}, {ts: 1500, value: 2}], ...extra})),
});
globalThis.fetch = async (url, {signal} = {}) => {
  const [kind, list] = url.split('?');
  const n = log.push({kind, ids: list.split(',')}) - 1;
  running += 1; most = Math.max(most, running);
  await new Promise(done => setTimeout(done, 30 - n * 3));
  running -= 1;
  if (signal && signal.aborted) { const e = new Error('x'); e.name = 'AbortError'; throw e; }
  const a = answer(kind, list.split(','), n);
  if (a === 'offline') throw new TypeError('Failed to fetch');
  if (a.status) return {ok: false, status: a.status, json: async () => { throw new Error('kein JSON'); }};
  return {ok: true, status: 200, json: async () => a};
};
const urls = (...kinds) => Object.fromEntries(['main', ...kinds].map(k => [k, list => `${k}?${list.join(',')}`]));
const names = data => data && data.series.map(s => s.entity_id);
const scenarios = {
  async order() {
    const r = await SeriesLoader.load({ids: ids(40).reverse(), urls: urls(), rolling: true});
    return {names: names(r.data), wanted: ids(40).reverse(), sizes: log.map(x => x.ids.length), most, failed: r.failed, limited: r.limited,
      window: [r.data.window_start, r.data.window_end, r.data.period_end], first: r.data.series.map(s => s.points[0].ts), second: r.data.series[39].points[1].ts};
  },
  async small() {
    let sent;
    answer = (kind, list) => (sent = window_(list, 1000, 2000));
    const r = await SeriesLoader.load({ids: ids(10), urls: urls()});
    return {requests: log.length, same: r.data === sent};
  },
  async extras() {
    answer = (kind, list) => window_(list, 1000, 2000, kind === 'heatmap' ? {cells: [1]} : kind === 'columns' ? {columns: [2], dt: 5} : {});
    const r = await SeriesLoader.load({ids: ids(12), urls: urls('heatmap', 'columns')});
    return {most, all: r.data.series.every(s => s.cells && s.columns && s.dt === 5), kinds: log.map(x => x.kind)};
  },
  async failure() {
    answer = (kind, list, n) => (list.includes('sensor.s10') ? {status: 502} : list.includes('sensor.s20') ? 'offline' : window_(list, 1000, 2000));
    const r = await SeriesLoader.load({ids: ids(35), urls: urls()});
    // Nur die fehlenden nachladen und einsetzen: Die Reihenfolge der Auswahl bleibt.
    log.length = 0; answer = (kind, list) => window_(list, 1000, 2000);
    const again = await SeriesLoader.load({ids: r.failed, urls: urls()});
    return {names: names(r.data), failed: r.failed, limited: r.limited, status: r.status, again: log.flatMap(x => x.ids),
      whole: names(SeriesLoader.join(ids(35), [r.data, again.data]))};
  },
  async limit() {
    answer = (kind, list) => {
      if (list.includes('sensor.s10')) return {status: 413};
      const data = window_(list, 1000, 2000);
      if (list.includes('sensor.s03')) Object.assign(data.series[3], {limit_exceeded: true, points: []});
      return data;
    };
    const r = await SeriesLoader.load({ids: ids(25), urls: urls()});
    return {failed: r.failed, limited: r.limited, count: r.data.series.length};
  },
  async columns_only() {
    answer = (kind, list) => (kind === 'main' ? {status: 413} : window_(list, 1000, 2000, {columns: [2], dt: 5}));
    const r = await SeriesLoader.load({ids: ids(2), urls: urls('columns')});
    return {names: names(r.data), limited: r.limited, failed: r.failed};
  },
  async nothing() {
    answer = () => ({status: 413});
    const over = await SeriesLoader.load({ids: ids(25), urls: urls()});
    answer = () => 'offline';
    const off = await SeriesLoader.load({ids: ids(3), urls: urls()});
    return {over: [over.data, over.status, over.limited.length], off: [off.data, off.status, off.failed.length]};
  },
  async abort() {
    const c = new AbortController();
    const p = SeriesLoader.load({ids: ids(50), urls: urls(), signal: c.signal}).then(() => 'fertig', e => e.name);
    setTimeout(() => c.abort(), 5);
    return {result: await p, requests: log.length, later: await new Promise(d => setTimeout(() => d(log.length), 80))};
  },
  async midnight() {
    answer = (kind, list, n) => window_(list, n === 0 ? 1000 : 87400, 88000);
    const r = await SeriesLoader.load({ids: ids(25), urls: urls()});
    return {start: r.data.window_start, requests: log.length, repeated: log[3].ids[0]};
  },
  async keep() {
    const part = (list, start) => ({window_start: start, window_end: start + 1000, series: list.map(id => ({entity_id: id, start}))});
    const previous = part(['a', 'b', 'c'], 1000);
    const run = (start, failed) => SeriesLoader.keep({...part(['a', 'c'], start), failed}, previous, ['a', 'b', 'c']);
    return {near: run(1010, ['b']).series.map(s => [s.entity_id, s.start]), moved: names(run(1200, ['b'])),
      complete: names(run(1000, [])), failed: run(1010, ['b']).failed};
  },
  async compare() {
    const part = (id, start) => ({window_start: start, window_end: 2000, series: [{entity_id: id, points: [],
      compare_window_start: start - 500, compare_points: [{ts: start - 500, value: 1}, {ts: 900, value: 2}]}]});
    const s = SeriesLoader.join(['a', 'b'], [part('a', 1000), part('b', 1003)]).series[1];
    return [s.compare_window_start, s.compare_points.map(p => p.ts)];
  },
};
scenarios[scenario]().then(out => console.log(JSON.stringify(out)));
"""


def _run(scenario: str):
    run = subprocess.run(
        ["node", "-e", _CODE], input=json.dumps([str(APP_JS), scenario]), capture_output=True, text=True, timeout=30, check=False,
    )
    assert run.returncode == 0, run.stderr[-2000:]
    return json.loads(run.stdout)


def test_blocks_of_ten_two_at_once_in_the_order_of_the_selection() -> None:
    out = _run("order")
    assert out["sizes"] == [CHART_BLOCK_ENTITIES] * 4 and out["most"] == 2
    assert out["names"] == out["wanted"]
    assert (out["failed"], out["limited"]) == ([], [])


def test_the_windows_of_the_blocks_are_aligned() -> None:
    out = _run("order")
    assert out["window"] == [1000, 2003, 3000]
    assert set(out["first"]) == {1000}, "der gehaltene Wert am Beginn rückt mit"
    assert out["second"] == 1500
    assert _run("compare") == [500, [500, 900]]


def test_up_to_ten_series_stay_one_unchanged_request() -> None:
    assert _run("small") == {"requests": 1, "same": True}


def test_cells_and_columns_come_per_block_and_count_as_requests() -> None:
    out = _run("extras")
    assert out["all"] is True and out["most"] == 2
    assert sorted(out["kinds"]) == ["columns", "columns", "heatmap", "heatmap", "main", "main"]


def test_a_failed_block_leaves_the_rest_and_only_the_missing_are_loaded_again() -> None:
    out = _run("failure")
    ids = [f"sensor.s{i:02d}" for i in range(35)]
    assert out["names"] == ids[:10] + ids[30:]
    assert out["failed"] == ids[10:30] == out["again"]
    assert (out["limited"], out["status"]) == ([], 502)
    assert out["whole"] == ids


def test_too_many_raw_values_are_told_apart_from_a_failure() -> None:
    out = _run("limit")
    assert out["failed"] == []
    assert out["limited"] == ["sensor.s03"] + [f"sensor.s{i}" for i in range(10, 20)]
    assert out["count"] == 15
    # Der Zeitstrahl in Jahr und Dekade zeichnet dann aus den Spalten.
    assert _run("columns_only") == {"names": ["sensor.s00", "sensor.s01"], "limited": [], "failed": []}


def test_without_any_answer_there_is_no_data_but_a_reason() -> None:
    assert _run("nothing") == {"over": [None, 413, 25], "off": [None, 0, 3]}


def test_an_abort_stops_the_remaining_blocks() -> None:
    assert _run("abort") == {"result": "AbortError", "requests": 2, "later": 2}


def test_blocks_from_before_midnight_are_fetched_again() -> None:
    assert _run("midnight") == {"start": 87400, "requests": 4, "repeated": "sensor.s00"}


def test_a_silent_reload_keeps_the_last_state_of_a_failed_series() -> None:
    """Nur auf derselben Achse: nach einem Sprung in einen anderen Zeitraum fehlt die Serie lieber."""
    assert _run("keep") == {
        "near": [["a", 1010], ["b", 1000], ["c", 1010]], "moved": ["a", "c"], "complete": ["a", "c"], "failed": ["b"],
    }
