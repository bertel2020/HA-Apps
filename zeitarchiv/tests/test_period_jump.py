"""Klick in einem Diagramm öffnet den Zeitraum (ROADMAP 1.104, P3).

Die Zuordnung (period-jump.js) wird gegen die Rechnung des Servers geprüft. Die Klicks laufen auf den gerenderten Seiten mit
ihrem Skript in node, gezeichnet vom echten ECharts (ohne Browser), damit Trefferprüfung und Serienreihenfolge mitgeprüft sind."""

from __future__ import annotations

import itertools
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from _paths import APP_JS, STATIC, template_text
from app.chart_period import entity_start_period
from app.storage.query import _window

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 27, 14, 30, tzinfo=TZ)
H, D = 3600, 86400


def _ms(*parts: int) -> int:
    return int(datetime(*parts, tzinfo=TZ).timestamp() * 1000)


def _node(code: str, payload=None, tz: str = "America/New_York"):
    run = subprocess.run(
        ["node", "-e", code], input=json.dumps(payload), capture_output=True, text=True, timeout=60, env={**os.environ, "TZ": tz}
    )
    # Ohne die gepackten Zeilen von ECharts.
    assert run.returncode == 0, "\n".join(line[-200:] for line in run.stderr.splitlines())[-2500:]
    return json.loads(run.stdout)


# ---- Zuordnung ---------------------------------------------------------------------------------------

_JUMP = """
const fs = require('fs');
globalThis.window = globalThis; globalThis.document = {documentElement: {dataset: {tz: 'Europe/Berlin'}}};
window.ZA_FORMAT = 'de-DE';
for (const n of %s) (0, eval)(fs.readFileSync(`%s/${n}.js`, 'utf8'));
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(cases.map(([name, ...args]) => PeriodJump[name](...args))));
""" % (json.dumps(["server-time", "period-navigation", "period-jump"]), APP_JS)


def _jump(*calls: list) -> list:
    return _node(_JUMP, calls)


def _short(period: dict | None):
    return period and (period["range"], period["date"], period.get("offset"))


@pytest.mark.parametrize(("seconds", "range_key"), [
    (60, "hour"), (300, "hour"), (900, "hour"), (1800, "hour"), (H, "hour"),
    (6 * H, "day"), (23 * H, "day"), (D, "day"), (25 * H, "day"),
    (7 * D, "week"), (28 * D, "month"), (30 * D, "month"), (31 * D, "month"),
    (90 * D, "year"), (92 * D, "year"), (365 * D, "year"), (366 * D, "year"), (730 * D, "decade"),
])
def test_every_bar_width_has_a_period(seconds, range_key) -> None:
    assert _jump(["rangeForBar", seconds]) == [range_key]


@pytest.mark.parametrize(("seconds", "range_key"), [
    (H, "hour"), (D, "hour"), (25 * H, "hour"), (7 * D, "day"), (30 * D, "day"), (31 * D + H, "day"), (366 * D, "month"), (3653 * D, "year"),
])
def test_a_line_opens_one_step_finer_than_the_shown_span(seconds, range_key) -> None:
    assert _jump(["rangeForSpan", seconds]) == [range_key]


def test_the_server_opens_the_period_the_bar_stands_for() -> None:
    """Auch über Zeitumstellung, Jahreswechsel und Balken fester Breite hinweg."""
    cases = [
        (_ms(2026, 12, 14), D, "day", (2026, 12, 14)),
        (_ms(2026, 3, 29), D, "day", (2026, 3, 29)),  # 23 Stunden lang
        (_ms(2026, 10, 25), D, "day", (2026, 10, 25)),  # 25 Stunden lang
        (_ms(2026, 10, 25, 23), D, "day", (2026, 10, 26)),  # feste 24 Stunden seit Monatsbeginn, eine Stunde zu früh
        (_ms(2026, 12, 14, 5), H, "hour", (2026, 12, 14, 5)),
        (_ms(2026, 3, 29, 3), H, "hour", (2026, 3, 29, 3)),
        (_ms(2026, 12, 14, 5, 55), 300, "hour", (2026, 12, 14, 5)),
        (_ms(2026, 12, 14, 18), 6 * H, "day", (2026, 12, 14)),
        (_ms(2025, 12, 29), 7 * D, "week", (2025, 12, 29)),
        (_ms(2026, 2, 1), 30 * D, "month", (2026, 2, 1)),
        (_ms(2026, 1, 31), 30 * D, "month", (2026, 2, 1)),  # 30-Tage-Balken beginnt vor seinem Monat
        (_ms(2025, 4, 1), 90 * D, "year", (2025, 1, 1)),
        (_ms(2020, 12, 31), 365 * D, "year", (2021, 1, 1)),
        (_ms(2018, 1, 1), 730 * D, "decade", (2010, 1, 1)),
    ]
    now = int(NOW.timestamp() * 1000)
    periods = _jump(*[["forBar", start, seconds, {"now": now}] for start, seconds, *_ in cases])
    for (start, _seconds, range_key, expected), period in zip(cases, periods, strict=True):
        assert period["range"] == range_key
        opened = entity_start_period(period["range"], period["date"], period.get("offset"), NOW)
        assert _window(range_key, NOW, opened[1])[0].replace(tzinfo=None) == datetime(*expected), (start, period)


def test_the_running_period_the_future_and_the_end_of_the_window() -> None:
    now = int(NOW.timestamp() * 1000)
    today, tomorrow, week, future, ancient = _jump(
        ["forBar", _ms(2026, 12, 27), D, {"now": now}], ["forBar", _ms(2026, 12, 28), D, {"now": now}],
        ["forBar", _ms(2026, 12, 22), 7 * D, {"now": now}], ["at", now + D * 1000, "day", now], ["at", -1, "day", now],
    )
    # "jetzt" als Anker: ein Wechsel auf die Stunde bleibt danach bei der laufenden.
    assert today == {"range": "day", "date": "2026-12-27", "ms": now}
    assert (tomorrow, future, ancient) == (None, None, None)
    assert _short(week) == ("week", "2026-12-27", None)
    # Der letzte Balken ragt über das Fenster hinaus: seine Mitte zählt nur bis dorthin.
    last = [_ms(2025, 12, 27), 90 * D]
    assert [p["date"][:4] for p in _jump(["forBar", *last, {"now": now}], ["forBar", *last, {"now": now, "endMs": _ms(2026, 1, 1)}])] == ["2026", "2025"]


def test_the_address() -> None:
    now = int(NOW.timestamp() * 1000)
    hour = _jump(["at", _ms(2026, 12, 26, 9, 10), "hour", now])[0]
    assert _short(hour) == ("hour", "2026-12-26", -29)
    links = _jump(["href", "/ing/x", "sensor.a#count", hour], ["href", "", "sensor.a", {"range": "day", "date": "2026-12-01", "ms": 1}],
                  ["href", "", "x/../y?z", {"range": "day", "date": "2026-12-01"}])
    assert links == ["/ing/x/entities/sensor.a?range=hour&date=2026-12-26&offset=-29", "/entities/sensor.a?range=day&date=2026-12-01",
                     "/entities/x%2F..%2Fy%3Fz?range=day&date=2026-12-01"]


def test_the_label_uses_the_server_zone() -> None:
    at = _ms(2026, 12, 31, 23, 30)
    assert _jump(*[["label", {"range": r, "ms": at}] for r in ("hour", "day", "week", "month", "year", "decade")]) == [
        "31.12.2026, 23:00–00:00", "Do, 31.12.2026", "28.12.2026–03.01.2027", "Dezember 2026", "2026", "2020–2029"]


# ---- Seiten ------------------------------------------------------------------------------------------

_PAGE = r"""
const vm = require('vm'), fs = require('fs');
const {dir, vendor, inline, script, component, href, data, steps, coarse, embedded, stored, now} = JSON.parse(fs.readFileSync(0, 'utf8'));
const log = [], store = stored || {};
// Für Tests mit vielen Serien: net.asked nennt die Entitäten je Anfrage; steht in net.status ein HTTP-Status für eine
// Entität, scheitert ihre Anfrage damit.
globalThis.net = {asked: [], status: {}};
const RealDate = Date;
let url = new URL(href, 'http://x');
const location = {
  get href() { return url.href; }, set href(to) { log.push(['go', to]); }, get origin() { return url.origin; },
  get pathname() { return url.pathname; }, get search() { return url.search; },
};
const style = {getPropertyValue: (n) => (n === '--font-scale' ? '1' : (n.startsWith('--font') ? 'monospace' : '#336699'))};
const el = () => ({style: {}, dataset: {}, clientWidth: 1000, isConnected: true, addEventListener() {}, querySelector: () => null, querySelectorAll: () => []});
const canvas = () => ({...el(), getContext: () => ({font: '', measureText: (text) => ({width: String(text).length * 7})})});
const chartEl = el(), body = el(), root = {...el(), dataset: {tz: 'Europe/Berlin'}, clientWidth: 1000};
// Ereignisse an der Zeichenfläche: chartEl.fire(Name, Felder) ruft die Handler und nennt, was sie damit gemacht haben.
const handlers = {};
Object.assign(chartEl, {
  addEventListener: (name, f) => { (handlers[name] ||= []).push(f); }, getBoundingClientRect: () => ({left: 0, top: 0}), setPointerCapture() {},
  offsetLeft: 0, offsetTop: 0, parentNode: {appendChild: (node) => { chartEl.overlay = node; }},
  fire: (name, fields) => { const done = {}; const e = {type: name, stopPropagation() { done.stopped = true; }, preventDefault() { done.prevented = true; }, target: {closest: () => null, setPointerCapture() {}}, ...fields};
    (handlers[name] || []).forEach((f) => f(e)); return done; },
});
const ctx = {
  console, URL, URLSearchParams, AbortController, Intl, location, setInterval: () => 0, clearInterval() {}, setTimeout, clearTimeout, requestAnimationFrame: (f) => setTimeout(f, 0),
  ZA_FORMAT: 'de-DE', ZA_NUMBER_FORMAT: 'de-DE', navigator: {userAgent: 'node'}, getComputedStyle: () => style,
  ResizeObserver: class { observe() {} }, matchMedia: () => ({matches: !!coarse}),
  history: {state: null, replaceState: (s, _t, to) => { url = new URL(to, url); log.push(['url', url.search]); }},
  sessionStorage: {getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; }},
  performance: {getEntriesByType: () => [{type: 'navigate'}], now: () => 0},
  open: (to, target) => log.push(['tab', to, target]),
  document: {documentElement: root, body, head: el(), addEventListener() {}, querySelector: () => null, querySelectorAll: () => [],
             getElementById: () => chartEl, createElement: canvas, visibilityState: 'visible'},
  fetch: async (to, init) => {
    if (init && init.body) { log.push(['save', JSON.parse(init.body).continuous]); return {ok: true, json: async () => ({})}; }
    const q = Object.fromEntries(new URL(to, 'http://x').searchParams);
    log.push(['query', q.range, Number(q.offset), q.continuous]);
    const ids = (q.entity_ids || '').split(',');
    net.asked.push(ids);
    const status = ids.map((id) => net.status[id]).find(Boolean);
    if (status) return {ok: false, status};
    if (ids.length === 10 || net.asked.length > 1 && data.series && data.series.length > 10) return {ok: true, status: 200,
      json: async () => JSON.parse(JSON.stringify({...data, series: data.series.filter((s) => ids.includes(s.entity_id))}))};
    return {ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(data))};
  },
};
ctx.Date = class extends RealDate { constructor(...a) { super(...(a.length ? a : [now])); } static now() { return now; } };
ctx.window = ctx; ctx.globalThis = ctx; ctx.self = ctx; ctx.addEventListener = () => {};
ctx.parent = embedded ? {postMessage: (m, to) => log.push(['message', m, to])} : ctx;
vm.createContext(ctx);
const run = (file) => vm.runInContext(fs.readFileSync(file, 'utf8'), ctx, {filename: file});
run(vendor);
// Die Ladereihenfolge ist die der Vorlage.
for (const n of ['server-time', 'page-memory', 'i18n', 'html-escape', 'number-format', 'axis-fit', 'tooltip-hold', 'period-navigation', 'state-entities',
                 'chart-zoom', 'zoom-refine', 'series-loader', 'period-jump', 'chart-click', 'chart-areas', 'chart-tile-render', 'legend-solo', 'entity-link']) run(`${dir}/${n}.js`);
log.length = 0;
let chart;
const init = ctx.echarts.init;
ctx.echarts.init = () => { chart = init(null, null, {renderer: 'svg', ssr: true, width: 1000, height: 400}); chart.getDom = () => chartEl; chart.resize = () => {};
  // Die Uhr steht still, eine Animation käme nie an.
  const set = chart.setOption; chart.setOption = (o, ...rest) => set.call(chart, {...o, animation: false}, ...rest);
  return chart; };
vm.runInContext(inline, ctx);
run(script);
const page = vm.runInContext(`${component}()`, ctx);
Object.defineProperties(page, {$nextTick: {value: (f) => { setTimeout(() => f && f(), 0); return Promise.resolve(); }}, $watch: {value: () => {}}, $refs: {value: {}}, $root: {value: root}});
let cursor = null;
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setTimeout(r, 0)); if (chart) { chart.getZr().flush(); chart.getZr().storage.getDisplayList(true); } };
const at = (x, y, e = {}) => ({zrX: x, zrY: y, event: {button: 0, preventDefault() {}, ...e}, ...e, preventDefault() {}});
// Serie nach Nummer, Anfang des Namens oder Kennung (Balken in Bereichen haben keinen Namen).
const indexOf = (list, series) => (typeof series === 'number' ? series : list.findIndex((s) => String(s.name).startsWith(series) || s.id === series));
const pixel = (series, row) => {
  const list = chart.getOption().series, index = indexOf(list, series);
  const raw = list[index].data[row], point = Array.isArray(raw) ? raw : [row, raw && raw.value !== undefined ? raw.value : raw];
  const [x, y] = chart.convertToPixel({seriesIndex: index}, list[index].encode ? [point[1], point[0]] : point.slice(0, 2));
  return {x, y, bar: list[index].type === 'bar'};
};
// Balken mittig in ihrer Fläche treffen: das echte Rechteck aus der Zeichnung.
const spot = (series, row) => {
  const list = chart.getOption().series, index = indexOf(list, series);
  if (list[index].type === 'custom') return inBar(index, row, 0.5);
  if (list[index].type !== 'bar') return pixel(series, row);
  let hit = null;
  const seen = (p) => { if (p.seriesIndex === index && p.dataIndex === row) hit = p.event; };
  chart.on('mousedown', seen);
  const box = chart.getModel().getSeriesByIndex(index).getData().getItemLayout(row);
  const x = box.x + box.width / 2, y = box.y + box.height / 2;
  chart.getZr().handler.mousedown(at(x, y)); chart.getZr().handler.mouseup(at(x, y)); chart.off('mousedown', seen);
  if (!hit) throw new Error(`Balken ${series}/${row} nicht getroffen`);
  return {x, y};
};
// Stelle in einem selbst gezeichneten Balken (Bereiche): f = 0 linker, 1 rechter Rand, einen halben Pixel nach innen.
const inBar = (index, row, f) => {
  const {x, y, width, height} = chart.getModel().getSeriesByIndex(index).getData().getItemGraphicEl(row).getBoundingRect();
  return {x: x + 0.5 + (width - 1) * f, y: y + height / 2};
};
const plot = (area) => chart.getModel().queryComponents({mainType: 'grid'})[area].coordinateSystem.getRect();
const act = {
  bar(series, row, f, e) { const p = inBar(indexOf(chart.getOption().series, series), row, f); act.tap(p.x, p.y, e); },
  // Höhe f im Bereich (0 oben, 1 unten, darüber hinaus: Zwischenraum) an der Stelle eines Zeitpunkts in ms.
  at(area, ms, f = 0.5, e = {}) { const r = plot(area); act.tap(chart.convertToPixel({xAxisIndex: area}, ms), r.y + r.height * f, e); },
  zoomAreas(start, end) { page.zoomAreas({start, end}); },
  showPick() { log.push(['pick', page.pick && {title: page.pick.title, rows: page.pick.rows.map((r) => [r.name, r.value, r.note, r.href])}]); },
  // Hervorhebung: [Bereich, [von, bis]] je Markierungsserie.
  marks() {
    const grids = chart.getModel().queryComponents({mainType: 'grid'});
    log.push(['marks', chart.getModel().getSeries().filter((s) => String(s.id).startsWith('pick')).map((s) => [
      grids.findIndex((g) => g.coordinateSystem === s.coordinateSystem.master), (s.option.markArea.data[0] || []).map((edge) => edge.xAxis)])]);
  },
  hover(x, y) { cursor = 'unberührt'; const h = chart.getZr().handler; h.proxy.setCursor = (c) => { cursor = c; }; h.mousemove(at(x, y)); setTimeout(() => log.push(['cursor', cursor]), 0); },
  tap(x, y, e = {}) { const h = chart.getZr().handler; h.mousedown(at(x, y, e)); h.mouseup(at(x, y, e)); if ((e.button || 0) === 0) h.click(at(x, y, e)); },
  click(series, row, e) { const p = spot(series, row); act.tap(p.x, p.y, e); },
  near(series, row, dy, e) { const p = pixel(series, row); act.tap(p.x, p.y + dy, e); },
  over(series, row) { const p = spot(series, row); act.hover(p.x, p.y); },
  touch(series, row, dx = 0) { const p = pixel(series, row); act.tap(p.x + dx, 200); log.push(['pick', page.pick && {title: page.pick.title, status: page.pick.status,
    rows: page.pick.rows.map((r) => [r.name, r.value, r.note, r.href])}]); },
  drag(series, row, e = {}) { const p = spot(series, row), h = chart.getZr().handler; h.mousedown(at(p.x, p.y, e)); h.mousemove(at(p.x + 60, p.y, e)); h.mousemove(at(p.x + 1, p.y, e)); h.mouseup(at(p.x + 1, p.y, e)); h.click(at(p.x + 1, p.y, e)); },
  zoomClick(series, row) { const p = spot(series, row), h = chart.getZr().handler; h.mousedown(at(p.x, p.y)); chart.dispatchAction({type: 'dataZoom', start: 10, end: 90}); h.mouseup(at(p.x, p.y)); h.click(at(p.x, p.y)); },
  zoom(start, end) { chart.dispatchAction({type: 'dataZoom', startValue: start, endValue: end}); },
  set(key, value) { page[key] = value; },
  call(name, ...args) { return page[name](...args); },
  row(i, e = {}) { page.openPick({preventDefault() { log.push(['prevented']); }, ...e}, page.pick.rows[i]); },
  state() { log.push(['state', page.range, page.offset, page.continuous, page.storedContinuous]); },
  picked() { log.push(['picked', !!page.pick]); },
  memory() { log.push(['memory', JSON.parse(store['za-pages']).cur.href]); },
  names() { log.push(['names', chart.getOption().series.map((s) => s.name)]); },
  clear() { log.length = 0; },
  // Freier Schritt für andere Tests der Seite: Funktionskörper mit log, chart und page, das Ergebnis landet im Protokoll.
  js(code) { log.push(['js', new Function('log', 'chart', 'page', 'chartEl', code)(log, chart, page, chartEl)]); },
};
(async () => {
  if (page.init) page.init(); else page.load();
  if (component === 'entityChart' && !log.length) page.load();
  await settle();
  for (const [name, ...args] of steps) { await act[name](...args); await settle(); }
  console.log(JSON.stringify(log));
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
"""

_number = itertools.count(1)
MONTH = {"range": "month", "start": datetime(2026, 12, 1, tzinfo=TZ), "end": datetime(2027, 1, 1, tzinfo=TZ)}


def _points(start: datetime, count: int, step: timedelta = timedelta(days=1), base: float = 5) -> list[dict]:
    return [{"ts": (start + i * step).timestamp(), "value": base + i % 3, "count": 1 + i % 3} for i in range(count)]


def _reply(start: datetime, end: datetime, series: list[dict], now: datetime = NOW, **extra) -> dict:
    return {"window_start": start.timestamp(), "window_end": min(end, now).timestamp(), "period_end": end.timestamp(),
            "is_current": start <= now < end, "series": series, **extra}


def _series(entity: str, kind: str, points: list[dict], **extra) -> dict:
    return {"entity_id": entity, "friendly_name": entity, "unit": "kWh", "decimals": 1, "chart_type": kind, "points": points,
            "aggregation_type": "counter" if kind == "bar" else "standard", **extra}


def _play(client, path: str, script: str, component: str, data: dict, steps, marker: str, tz: str = "America/New_York", **options) -> list:
    page = client.get(path)
    assert page.status_code == 200
    inline = next(s for s in re.findall(r"<script>(.*?)</script>", page.text, re.S) if marker in s)
    payload = {"dir": str(APP_JS), "vendor": str(STATIC / "vendor" / "echarts.min.js"), "inline": inline, "script": str(APP_JS / "pages" / script),
               "component": component, "href": path, "data": data, "steps": steps, "now": int(NOW.timestamp() * 1000), **options}
    return _node(_PAGE, payload, tz)


@pytest.fixture()
def chart(client, monkeypatch):
    """Chart-Seite mit einer vorgegebenen Antwort der Abfrage; ohne die ersten Einträge (erste Abfrage)."""
    from app.main import index

    monkeypatch.setattr("app.main.TZ", TZ)
    for name in ("a", "b"):
        index.get_or_create_entity(f"sensor.jump_{name}", "sensor", "total_increasing", "kWh")

    def play(data: dict, *steps, saved: dict | None = None, query: str = "", **options) -> list:
        body = {"name": f"Sprung {next(_number)}", "entity_ids": ["sensor.jump_a", "sensor.jump_b"], "range_key": "month",
                "entity_names": {"sensor.jump_a": "PV", "sensor.jump_b": "Haus <b>1</b>"}, **(saved or {})}
        response = client.post("/charts", json=body)
        assert response.status_code == 200, response.text
        log = _play(client, f"/charts/{response.json()['id']}{query}", "chart_editor.js", "chartEditor", data, steps, "const CHART_ID", **options)
        return [entry for entry in log if entry[0] != "query"]

    return play


def _month_bars(**extra) -> dict:
    return _reply(MONTH["start"], MONTH["end"], [
        _series("sensor.jump_a", "bar", _points(MONTH["start"], 27), **extra), _series("sensor.jump_b", "bar", _points(MONTH["start"], 27, base=3), **extra)])


def _opened(log: list) -> list[tuple]:
    """Geöffnete Entität und der Zeitraum, den der Server daraus macht: (Entität, range, Beginn)."""
    out = []
    for kind, target, *_ in log:
        if kind not in ("go", "tab"):
            continue
        parts = urlsplit(target)
        query = {key: value[0] for key, value in parse_qs(parts.query).items()}
        given = int(query["offset"]) if "offset" in query else None
        range_key, offset, _day = entity_start_period(query["range"], query["date"], given, NOW)
        out.append((parts.path.rsplit("/", 1)[1], range_key, _window(range_key, NOW, offset)[0].replace(tzinfo=None)))
    return out


def test_a_click_on_a_bar_opens_its_entity_on_that_day(chart) -> None:
    log = chart(_month_bars(), ["click", "PV", 13], ["click", "Haus", 26])
    assert _opened(log) == [("sensor.jump_a", "day", datetime(2026, 12, 14)), ("sensor.jump_b", "day", datetime(2026, 12, 27))]


@pytest.mark.parametrize(("range_key", "preset", "start", "end", "step", "row", "opened"), [
    ("hour", "auto", (2026, 12, 27, 13), (2026, 12, 27, 14), timedelta(minutes=5), 4, ("hour", (2026, 12, 27, 13))),
    ("hour", "coarse", (2026, 12, 27, 13), (2026, 12, 27, 14), timedelta(minutes=5), 1, ("hour", (2026, 12, 27, 13))),
    ("day", "auto", (2026, 12, 20), (2026, 12, 21), timedelta(hours=1), 9, ("hour", (2026, 12, 20, 9))),
    ("day", "medium", (2026, 12, 20), (2026, 12, 21), timedelta(hours=1), 9, ("hour", (2026, 12, 20, 9))),
    ("day", "full", (2026, 12, 20), (2026, 12, 21), timedelta(hours=1), 0, ("day", (2026, 12, 20))),
    ("week", "medium", (2026, 12, 14), (2026, 12, 21), timedelta(days=1), 2, ("day", (2026, 12, 16))),
    ("week", "full", (2026, 12, 14), (2026, 12, 21), timedelta(days=1), 0, ("week", (2026, 12, 14))),
    ("month", "coarse", (2026, 6, 1), (2026, 7, 1), timedelta(days=1), 1, ("week", (2026, 6, 8))),
    ("month", "full", (2026, 2, 1), (2026, 3, 1), timedelta(days=1), 0, ("month", (2026, 2, 1))),
    ("year", "auto", (2025, 1, 1), (2026, 1, 1), None, 1, ("month", (2025, 2, 1))),
    ("year", "medium", (2025, 1, 1), (2026, 1, 1), None, 1, ("month", (2025, 2, 1))),
    ("year", "coarse", (2025, 1, 1), (2026, 1, 1), None, 1, ("year", (2025, 1, 1))),
    ("year", "full", (2025, 1, 1), (2026, 1, 1), None, 0, ("year", (2025, 1, 1))),
    ("decade", "auto", (2010, 1, 1), (2020, 1, 1), timedelta(0), 3, ("year", (2013, 1, 1))),
    ("decade", "coarse", (2010, 1, 1), (2020, 1, 1), timedelta(0), 3, ("decade", (2010, 1, 1))),
])
def test_every_resolution_opens_the_period_of_its_bar(chart, range_key, preset, start, end, step, row, opened) -> None:
    start, end = datetime(*start, tzinfo=TZ), datetime(*end, tzinfo=TZ)
    if step is None:
        points = [{"ts": datetime(start.year, m, 1, tzinfo=TZ).timestamp(), "value": 5 + m % 3} for m in range(1, 13)]
    elif not step:
        points = [{"ts": datetime(y, 1, 1, tzinfo=TZ).timestamp(), "value": 5} for y in range(start.year, end.year)]
    else:
        points = _points(start, int((end - start) / step), step)
    data = _reply(start, end, [_series("sensor.jump_a", "bar", points)])
    log = chart(data, ["click", "PV", row], saved={"range_key": range_key, "resolution_preset": preset, "period_anchor": str((start + (end - start) / 2).date())})
    assert _opened(log) == [("sensor.jump_a", opened[0], datetime(*opened[1]))]


def test_a_horizontal_ranking_opens_the_whole_period(chart) -> None:
    log = chart(_month_bars(), ["click", "Haus", 0], saved={"resolution_preset": "full", "horizontal": True})
    assert _opened(log) == [("sensor.jump_b", "month", datetime(2026, 12, 1))]


def test_a_line_opens_one_step_finer_and_only_when_hit(chart) -> None:
    hours = _points(MONTH["start"], 26 * 24, timedelta(hours=1))
    data = _reply(MONTH["start"], MONTH["end"], [_series("sensor.jump_a", "line", hours), _series("sensor.jump_b", "line", _points(MONTH["start"], 26 * 24, timedelta(hours=1), 50))])
    at = 24 * 9 + 5  # 10. Dezember, 5 Uhr
    assert _opened(chart(data, ["near", "PV", at, 0], ["near", "Haus", at, 3])) == [
        ("sensor.jump_a", "day", datetime(2026, 12, 10)), ("sensor.jump_b", "day", datetime(2026, 12, 10))]
    assert chart(data, ["near", "PV", at, -80]) == []
    # Hineingezoomt zählt der Ausschnitt.
    zoom = ["zoom", _ms(2026, 12, 10), _ms(2026, 12, 10, 12)]
    assert _opened(chart(data, zoom, ["near", "PV", at, 0])) == [("sensor.jump_a", "hour", datetime(2026, 12, 10, 5))]


def test_a_comparison_opens_its_own_time(chart) -> None:
    november = datetime(2026, 11, 1, tzinfo=TZ)
    extra = {"compare_points": _points(november, 30, base=4), "compare_window_start": november.timestamp(), "compare_window_end": MONTH["start"].timestamp()}
    log = chart(_month_bars(**extra), ["click", "PV (", 13], ["click", "Haus <b>1</b> (", 0], saved={"compare_settings": {"compare": True, "mode": "previous"}})
    assert _opened(log) == [("sensor.jump_a", "day", datetime(2026, 11, 14)), ("sensor.jump_b", "day", datetime(2026, 11, 1))]


def test_helper_series_do_not_jump(chart) -> None:
    lines = _reply(MONTH["start"], MONTH["end"], [_series("sensor.jump_a", "line", _points(MONTH["start"], 27))])
    only = {"average_line": True, "average_style": "rolling_only"}
    log = chart(lines, ["names"], ["near", 1, 12, 0], ["near", 0, 12, 0], saved=only)
    assert log == [["names", ["PV", "PV (Ø gleitend)"]]]
    # Summe über einem Stapel neben einer Linie derselben Einheit: das leere Segment obenauf ist kein Ziel.
    stack = _reply(MONTH["start"], MONTH["end"], [_series("sensor.jump_a", "bar", _points(MONTH["start"], 27)), _series("sensor.jump_b", "bar", _points(MONTH["start"], 27))])
    log = chart(stack, ["click", "PV", 3], ["click", "Haus", 3], saved={"stacked": True, "normalize": True})
    assert [entity for entity, *_ in _opened(log)] == ["sensor.jump_a", "sensor.jump_b"]


@pytest.mark.parametrize("chart_type", ["donut"])
def test_a_donut_does_not_jump(chart, chart_type) -> None:
    assert chart(_month_bars(), ["tap", 500, 80], ["hover", 500, 80], saved={"chart_type": chart_type}) == [["cursor", "default"]]


def _year_data(**extra) -> dict:
    def months(year: int, count: int = 12) -> list[dict]:
        return [{"ts": datetime(year, m, 1, tzinfo=TZ).timestamp(), "value": 5 + m + (2026 - year)} for m in range(1, count + 1)]

    start, before = datetime(2026, 1, 1, tzinfo=TZ), datetime(2025, 1, 1, tzinfo=TZ)
    series = _series("sensor.jump_a", "bar", months(2026), compare_points=months(2025), compare_window_start=before.timestamp(),
                     compare_window_end=start.timestamp(), years=[{"year": y, "points": months(y)} for y in (2025, 2024)])
    return _reply(start, datetime(2027, 1, 1, tzinfo=TZ), [{**series, **extra}])


def test_the_month_comparison_opens_the_real_month_and_year(chart) -> None:
    # Diese beiden Ansichten verteilen auf Monate in der Zeitzone des Browsers, deshalb hier dieselbe wie auf dem Server.
    berlin = {"tz": "Europe/Berlin"}
    saved = {"range_key": "year", "entity_ids": ["sensor.jump_a"], "compare_settings": {"compare": True, "mode": "previous", "cumsum": True}}
    log = chart(_year_data(), ["click", "PV (2026)", 2], ["click", "PV (2025)", 2], ["near", "PV (2026) kumuliert", 8, 0], saved=saved, **berlin)
    assert _opened(log) == [("sensor.jump_a", "month", datetime(2026, 3, 1)), ("sensor.jump_a", "month", datetime(2025, 3, 1))]
    # Rollierend stecken in einem Monatsbalken zwei Jahre.
    assert chart(_year_data(), ["click", "PV (2026)", 2], saved={**saved, "continuous": True}, **berlin) == []


def test_the_multi_year_comparison_opens_the_year_of_the_line(chart) -> None:
    saved = {"range_key": "year", "entity_ids": ["sensor.jump_a"], "compare_settings": {"compare": True, "mode": "longterm", "years": 2, "average": True}}
    log = chart(_year_data(), ["near", "2024", 4, 0], ["near", "2026", 4, 0], ["near", "Ø", 7, 0], saved=saved, tz="Europe/Berlin")
    assert _opened(log) == [("sensor.jump_a", "month", datetime(2024, 5, 1)), ("sensor.jump_a", "month", datetime(2026, 5, 1))]


def test_editing_switches_the_clicks_off(chart) -> None:
    assert chart(_month_bars(), ["click", "PV", 13], ["over", "PV", 13], query="?edit=1") == [["cursor", "default"]]
    assert _opened(chart(_month_bars(), ["set", "editing", True], ["click", "PV", 3], ["set", "editing", False], ["click", "PV", 4])) == [
        ("sensor.jump_a", "day", datetime(2026, 12, 5))]


def test_the_cursor_is_a_hand_only_on_a_target(chart) -> None:
    assert chart(_month_bars(), ["over", "PV", 13], ["hover", 980, 40]) == [["cursor", "pointer"], ["cursor", "default"]]


def test_zooming_never_jumps(chart) -> None:
    for step in (["drag", "PV", 13], ["drag", "PV", 13, {"ctrlKey": True}], ["zoomClick", "PV", 13], ["click", "PV", 13, {"shiftKey": True}],
                 ["click", "PV", 13, {"altKey": True}], ["click", "PV", 13, {"touches": [{}, {}]}]):
        assert chart(_month_bars(), step) == [], step
        # Danach wirkt der nächste Klick wieder.
    assert len(chart(_month_bars(), ["drag", "PV", 13], ["click", "PV", 13])) == 1


@pytest.mark.parametrize("event", [{"ctrlKey": True}, {"metaKey": True}, {"button": 1}])
def test_a_modifier_or_the_middle_button_opens_a_new_tab(chart, event) -> None:
    for query in ("", "?popup=1"):
        log = chart(_month_bars(), ["click", "PV", 13, event], query=query, embedded=bool(query))
        assert log == [["tab", "/entities/sensor.jump_a?range=day&date=2026-12-14", "_blank"]]


# ---- Mehrere Bereiche (Roadmap 1.100, Paket 1.5) -----------------------------------------------------

WEEK = (datetime(2026, 12, 14, tzinfo=TZ), datetime(2026, 12, 21, tzinfo=TZ))
HOURLY = timedelta(hours=1)
PV, HAUS, WIND = "m:sensor.jump_a", "m:sensor.jump_b", "m:sensor.jump_d"


@pytest.fixture()
def areas(chart):
    """Woche mit drei Bereichen: Linie | Balken PV und Haus | Linie und Balken Wind."""
    from app.main import index

    for name in ("c", "d", "e"):
        index.get_or_create_entity(f"sensor.jump_{name}", "sensor", "total_increasing", "kWh")

    def play(*steps, saved: dict | None = None, window: tuple = WEEK, series: list[dict] | None = None, **options) -> list:
        start = window[0]
        series = series or [
            _series("sensor.jump_c", "line", _points(start, 168, HOURLY, 20), unit="°C"), _series("sensor.jump_a", "bar", _points(start, 7)),
            _series("sensor.jump_b", "bar", _points(start, 7, base=3)),
            _series("sensor.jump_e", "line", [{**p, "value": 50} for p in _points(start, 168, HOURLY)], unit="%"),  # über den Balken
            _series("sensor.jump_d", "bar", _points(start, 7, base=2)),
        ]
        members = {"sensor.jump_c": "a1", "sensor.jump_a": "a2", "sensor.jump_b": "a2", "sensor.jump_d": "a3", "sensor.jump_e": "a3"}
        body = {"entity_ids": [s["entity_id"] for s in series if "#" not in s["entity_id"]], "dynamic_y_axis": False, "range_key": "week", "period_anchor": "2026-12-16",
                "entity_names": {"sensor.jump_c": "Außen", "sensor.jump_e": "Feuchte", "sensor.jump_a": "PV", "sensor.jump_b": "Haus", "sensor.jump_d": "Wind"},
                "chart_areas": {"areas": [{"id": f"a{i}", "title": f"Bereich {i}", "height": "s"} for i in (1, 2, 3)], "members": members}, **(saved or {})}
        return chart(_reply(*window, series), *steps, saved=body, **options)

    return play


STACKED = {"stacked": True}
GROUPS = {"stacked": True, "stack_groups": {"groups": [{"id": "g1", "name": "Q"}], "members": {"sensor.jump_a": "g1", "sensor.jump_b": "g1"}}}


def _day(day: int) -> datetime:
    return datetime(2026, 12, day)


@pytest.mark.parametrize("saved", [{}, STACKED, GROUPS])
@pytest.mark.parametrize("edge", [0, 0.5, 1])
def test_a_bar_opens_its_day_in_every_area_and_up_to_its_edges(areas, saved, edge) -> None:
    log = areas(["bar", PV, 2, edge], ["bar", HAUS, 2, edge], ["bar", WIND, 0, edge], ["bar", WIND, 6, edge], saved=saved)
    assert _opened(log) == [("sensor.jump_a", "day", _day(16)), ("sensor.jump_b", "day", _day(16)), ("sensor.jump_d", "day", _day(14)), ("sensor.jump_d", "day", _day(20))]


@pytest.mark.parametrize("fill", [True, False])
def test_the_area_under_a_line_does_not_hide_the_bars(areas, fill) -> None:
    log = areas(["bar", WIND, 2, 0.5], ["near", "Feuchte", 24 * 2 + 12, 0], ["near", "Feuchte", 12, 8], saved={"area_fill": fill})
    assert [entity for entity, *_ in _opened(log)] == ["sensor.jump_d", "sensor.jump_e", "sensor.jump_e"]


@pytest.mark.parametrize("fill", [True, False])
@pytest.mark.parametrize("compare", [{}, {"compare_settings": {"compare": True, "mode": "previous"}}])
def test_the_area_under_a_line_does_not_hide_the_bars_without_areas(chart, fill, compare) -> None:
    series = [_series("sensor.jump_a", "bar", _points(WEEK[0], 7)), _series("sensor.jump_b", "line", [{**p, "value": 50} for p in _points(WEEK[0], 168, HOURLY)], unit="%")]
    # Balken stehen mittig auf ihrem Beginn; unten im Chart, weit weg von der Linie. Zwischen den Balken ist kein Ziel.
    log = chart(_reply(*WEEK, series), ["at", 0, _ms(2026, 12, 16), 0.95], ["at", 0, _ms(2026, 12, 16, 12), 0.95], ["near", "Haus", 24 * 2 + 12, 0],
                saved={"range_key": "week", "period_anchor": "2026-12-16", "area_fill": fill, **compare})
    assert _opened(log) == [("sensor.jump_a", "day", _day(16)), ("sensor.jump_b", "day", _day(16))]


@pytest.mark.parametrize("edge", [0, 1])
def test_a_zoomed_bar_opens_its_day_in_every_area(areas, edge) -> None:
    # Der Balken des 16. ist auf beiden Seiten abgeschnitten.
    zoom = ["zoomAreas", _ms(2026, 12, 16, 6), _ms(2026, 12, 16, 18)]
    assert _opened(areas(zoom, ["bar", PV, 2, edge], ["bar", WIND, 2, edge], saved=STACKED)) == [("sensor.jump_a", "day", _day(16)), ("sensor.jump_d", "day", _day(16))]


def test_a_line_opens_in_its_own_area(areas) -> None:
    at = 24 * 3 + 7
    steps = [["near", "Außen", at, 0], ["near", "Feuchte", at, 3], ["near", "Feuchte", at, 0, {"button": 1}]]
    log = areas(*steps)
    assert _opened(log) == [("sensor.jump_c", "day", _day(17)), ("sensor.jump_e", "day", _day(17)), ("sensor.jump_e", "day", _day(17))]
    assert [entry[0] for entry in log] == ["go", "go", "tab"]
    zoom = ["zoomAreas", _ms(2026, 12, 17), _ms(2026, 12, 17, 12)]
    assert _opened(areas(zoom, *steps[:2])) == [("sensor.jump_c", "hour", datetime(2026, 12, 17, 7)), ("sensor.jump_e", "hour", datetime(2026, 12, 17, 7))]


def test_between_the_areas_and_beside_a_line_nothing_opens(areas) -> None:
    low = [_series("sensor.jump_c", "line", _points(WEEK[0], 168, HOURLY, 0), unit="°C"), _series("sensor.jump_a", "bar", _points(WEEK[0], 2)),
           _series("sensor.jump_d", "bar", _points(WEEK[0], 2, base=2))]
    noon = _ms(2026, 12, 18, 12)
    # Knapp unter dem ersten Bereich liegt seine Linie noch in Reichweite, dort steht aber schon der nächste Titel.
    for step in (["at", 0, noon, 1.03], ["at", 0, noon, 1.2], ["at", 1, noon, -0.2], ["at", 1, noon, 1.2], ["at", 2, noon, 1.3], ["at", 1, noon], ["at", 2, noon]):
        assert areas(step, series=low) == [], step
        assert areas(step, ["picked"], series=low, coarse=True)[0][1] is (0 <= step[3] <= 1 if len(step) > 3 else True), step


def test_the_calendar_decides_what_a_wide_bar_stands_for(areas) -> None:
    window = (datetime(2025, 1, 1, tzinfo=TZ), datetime(2026, 1, 1, tzinfo=TZ))
    months = [{"ts": datetime(2025, m, 1, tzinfo=TZ).timestamp(), "value": 5} for m in range(1, 13)]
    series = [_series("sensor.jump_a", "bar", months), _series("sensor.jump_d", "bar", months)]
    log = areas(["bar", WIND, 1, 1], ["bar", WIND, 11, 1], ["bar", PV, 2, 0], series=series, window=window, saved={"range_key": "year", "period_anchor": "2025-06-01"})
    assert _opened(log) == [("sensor.jump_d", "month", datetime(2025, 2, 1)), ("sensor.jump_d", "month", datetime(2025, 12, 1)), ("sensor.jump_a", "month", datetime(2025, 3, 1))]


def test_a_series_shown_again_keeps_its_clicks(areas) -> None:
    log = areas(["call", "toggleLegendItem", "sensor.jump_a", "PV"], ["bar", HAUS, 4, 0.5], ["call", "toggleLegendItem", "sensor.jump_a", "PV"], ["bar", PV, 4, 0.5],
                saved={**STACKED, "hidden_entity_ids": []})
    assert _opened(log) == [("sensor.jump_b", "day", _day(18)), ("sensor.jump_a", "day", _day(18))]


@pytest.mark.parametrize("step", [
    ["drag", PV, 2], ["drag", PV, 2, {"ctrlKey": True}], ["zoomClick", PV, 2], ["bar", PV, 2, 0.5, {"shiftKey": True}], ["bar", PV, 2, 0.5, {"touches": [{}, {}]}],
])
def test_zooming_never_jumps_with_areas(areas, step) -> None:
    assert areas(step) == []
    assert len(areas(["drag", PV, 2], ["bar", PV, 2, 0.5])) == 1


def test_pulling_up_a_window_is_no_click_even_without_the_key_at_the_end(areas) -> None:
    """ECharts sieht von diesem Ziehen nur Drücken und Loslassen. Zurück am Anfang und Umschalt schon los sähe es aus wie ein Klick."""
    pull = """const r = chart.getModel().getSeriesByIndex(1).getData().getItemGraphicEl(2).getBoundingRect(), x = r.x + r.width / 2, y = r.y + r.height / 2, h = chart.getZr().handler;
      const e = (shiftKey) => ({zrX: x, zrY: y, button: 0, shiftKey, event: {}, preventDefault() {}}), p = {pointerId: 1, pointerType: 'mouse', button: 0, shiftKey: true, clientY: y};
      chartEl.fire('pointerdown', {...p, clientX: x}); h.mousedown(e(true));
      const moved = chartEl.fire('pointermove', {...p, clientX: x + 90}); chartEl.fire('pointermove', {...p, clientX: x + 1});
      chartEl.fire('pointerup', {...p, clientX: x + 1}); h.mouseup(e(false)); h.click(e(false)); return !!moved.stopped;"""
    assert areas(["js", pull], ["bar", PV, 2, 0.5]) == [["js", True], ["go", "/entities/sensor.jump_a?range=day&date=2026-12-16"]]


def test_moving_the_window_is_no_click(areas) -> None:
    """Auch dieses Ziehen sieht ECharts nur als Drücken und Loslassen, hier sogar ohne Taste."""
    pull = """const r = chart.getModel().getSeriesByIndex(1).getData().getItemGraphicEl(2).getBoundingRect(), x = r.x + r.width / 2, y = r.y + r.height / 2, h = chart.getZr().handler;
      const e = {zrX: x, zrY: y, button: 0, event: {}, preventDefault() {}}, p = {pointerId: 1, pointerType: 'mouse', button: 0, clientY: y};
      chartEl.fire('pointerdown', {...p, clientX: x}); h.mousedown(e);
      for (const dx of %s) chartEl.fire('pointermove', {...p, clientX: x + dx});
      chartEl.fire('pointerup', {...p, clientX: x}); h.mouseup(e); h.click(e);"""
    zoom = ["zoomAreas", _ms(2026, 12, 15), _ms(2026, 12, 18)]
    assert _opened(areas(zoom, ["js", pull % "[90, 0]"])) == []
    # Ein Klick bleibt einer, auch wenn die Maus dabei ein wenig rutscht, und auch der nächste nach dem Verschieben.
    for steps in ([["js", pull % "[2, 0]"]], [["js", pull % "[90, 0]"], ["bar", PV, 2, 0.5]]):
        assert _opened(areas(zoom, *steps)) == [("sensor.jump_a", "day", _day(16))]


def test_editing_switches_the_clicks_off_with_areas(areas) -> None:
    assert areas(["bar", PV, 2, 0.5], ["over", PV, 2], query="?edit=1") == [["cursor", "default"]]
    assert areas(["over", PV, 2], ["over", WIND, 2], ["hover", 500, 2]) == [["cursor", "pointer"], ["cursor", "pointer"], ["cursor", "default"]]


@pytest.mark.parametrize("area", [0, 1, 2])
@pytest.mark.parametrize("hour", [1, 12, 23])
def test_a_tap_in_any_area_selects_the_day_under_the_finger(areas, area, hour) -> None:
    log = areas(["at", area, _ms(2026, 12, 16, hour)], ["showPick"], ["marks"], ["call", "closePick"], ["marks"], coarse=True)
    pick, marks, cleared = log
    assert pick[1]["title"] == "Mi, 16.12.2026"
    assert [(name, note, href) for name, _value, note, href in pick[1]["rows"] if name in ("PV", "Haus", "Wind")] == [
        (name, "", f"/entities/sensor.jump_{key}?range=day&date=2026-12-16") for name, key in (("PV", "a"), ("Haus", "b"), ("Wind", "d"))]
    assert [name for name, *_ in pick[1]["rows"]] == ["Außen", "PV", "Haus", "Feuchte", "Wind"]
    day = [_ms(2026, 12, 16), _ms(2026, 12, 17)]
    assert marks == ["marks", [[0, day], [1, day], [2, day]]] and cleared == ["marks", [[0, []], [1, []], [2, []]]]


def test_a_tap_in_a_long_month_stays_in_it(areas) -> None:
    window = (datetime(2025, 1, 1, tzinfo=TZ), datetime(2026, 1, 1, tzinfo=TZ))
    months = [{"ts": datetime(2025, m, 1, tzinfo=TZ).timestamp(), "value": 5} for m in range(1, 13)]
    series = [_series("sensor.jump_a", "bar", months), _series("sensor.jump_d", "bar", months)]
    log = areas(["at", 1, _ms(2025, 1, 31, 12)], ["showPick"], ["at", 0, _ms(2025, 3, 1, 12)], ["showPick"], series=series, window=window, coarse=True,
                saved={"range_key": "year", "period_anchor": "2025-06-01"})
    assert [entry[1]["title"] for entry in log] == ["Januar 2025", "März 2025"]
    assert [[row[2] for row in entry[1]["rows"]] for entry in log] == [["", ""], ["", ""]]


def test_an_empty_slot_with_areas_takes_the_neighbour_and_a_far_one_nothing(areas) -> None:
    series = [_series("sensor.jump_a", "bar", _points(WEEK[0], 2)), _series("sensor.jump_d", "bar", _points(WEEK[0], 2, base=2))]
    log = areas(["at", 1, _ms(2026, 12, 16, 12)], ["showPick"], ["at", 1, _ms(2026, 12, 18, 12)], ["showPick"], ["marks"], series=series, coarse=True)
    assert (log[0][1]["title"], len(log[0][1]["rows"])) == ("Di, 15.12.2026", 2)
    assert log[1][1] == {"title": "Fr, 18.12.2026", "rows": []} and log[2] == ["marks", [[0, []], [1, []]]]


def test_the_count_of_a_switch_belongs_to_the_day_of_its_duration(areas) -> None:
    start = WEEK[0]
    count = _series("sensor.jump_a#count", "line", _points(start, 7), unit="", base_entity_id="sensor.jump_a", base_name="PV", source_type="switch")
    series = [_series("sensor.jump_c", "line", _points(start, 168, HOURLY, 20), unit="°C"), _series("sensor.jump_a", "bar", _points(start, 7, base=3600), aggregation_type="switch", unit=""), count]
    for steps in ([], [["set", "legendHiddenIds", ["sensor.jump_a"]]]):
        pick = areas(*steps, ["at", 1, _ms(2026, 12, 16, 20)], ["showPick"], series=series, coarse=True)[-1][1]
        assert pick["title"] == "Mi, 16.12.2026"
        assert [(value, note) for name, value, note, _href in pick["rows"] if "Anzahl" in name] == [("7,0", "")]


COMPARED = {"compare_settings": {"compare": True, "mode": "previous"}}


def _compared(days: int = 7, start: datetime = WEEK[0], before: datetime = WEEK[0] - timedelta(days=7), count: int = 7) -> list[dict]:
    extra = {"compare_points": _points(before, count, base=4), "compare_window_start": before.timestamp(), "compare_window_end": start.timestamp()}
    return [_series("sensor.jump_a", "bar", _points(start, days), **extra), _series("sensor.jump_d", "bar", _points(start, days, base=2), **extra)]


@pytest.mark.parametrize("edge", [0, 0.5, 1])
def test_a_compared_bar_opens_its_own_day(areas, edge) -> None:
    log = areas(["bar", PV, 2, edge], ["bar", "c:sensor.jump_a", 2, edge], ["bar", "c:sensor.jump_d", 6, edge], series=_compared(), saved=COMPARED)
    assert _opened(log) == [("sensor.jump_a", "day", _day(16)), ("sensor.jump_a", "day", _day(9)), ("sensor.jump_d", "day", _day(13))]


def test_a_tap_lists_the_compared_days_with_their_date(areas) -> None:
    pick, marks = areas(["at", 1, _ms(2026, 12, 16, 20)], ["showPick"], ["marks"], series=_compared(), saved=COMPARED, coarse=True)
    assert pick[1]["title"] == "Mi, 16.12.2026"
    assert [(note, href.split("date=")[1]) for _name, _value, note, href in pick[1]["rows"]] == [
        ("", "2026-12-16"), ("Mi, 09.12.2026", "2026-12-09"), ("", "2026-12-16"), ("Mi, 09.12.2026", "2026-12-09")]
    assert marks == ["marks", [[0, [_ms(2026, 12, 16), _ms(2026, 12, 17)]], [1, [_ms(2026, 12, 16), _ms(2026, 12, 17)]]]]


def test_a_tap_beyond_the_last_own_bar_stays_on_its_day(areas) -> None:
    """Oktober mit 31 Tagen und Zeitumstellung neben dem laufenden November."""
    window = (datetime(2026, 11, 1, tzinfo=TZ), datetime(2026, 12, 1, tzinfo=TZ))
    series = _compared(10, window[0], datetime(2026, 10, 1, tzinfo=TZ), 31)
    pick, marks = areas(["at", 0, _ms(2026, 11, 26, 23)], ["showPick"], ["marks"], ["bar", "c:sensor.jump_a", 25, 1], series=series, window=window, coarse=True,
                        saved={**COMPARED, "range_key": "month", "period_anchor": "2026-11-10"})[:2]
    # Im November fehlen Werte: Der nächste eigene Balken ist weit weg, also bleibt die Auswahl beim angetippten Tag.
    assert pick[1]["title"] == "Do, 26.11.2026" and marks[0] == "marks"


def test_a_swipe_over_the_areas_selects_nothing(areas) -> None:
    assert areas(["drag", PV, 2], ["picked"], coarse=True) == [["picked", False]]


def test_a_tap_with_lines_only_marks_every_area(areas) -> None:
    series = [_series("sensor.jump_c", "line", _points(WEEK[0], 168, HOURLY, 20), unit="°C"), _series("sensor.jump_e", "line", _points(WEEK[0], 168, HOURLY, 50), unit="%")]
    log = areas(["at", 1, _ms(2026, 12, 17, 5)], ["showPick"], ["marks"], series=series, coarse=True)
    day = [_ms(2026, 12, 17), _ms(2026, 12, 18)]
    assert log[0][1]["title"] == "Do, 17.12.2026" and log[1] == ["marks", [[0, day], [1, day]]]


def test_a_chart_without_areas_has_one_mark_as_before(chart) -> None:
    log = chart(_month_bars(), ["touch", "PV", 13], ["js", "return chart.getModel().getSeries().filter((s) => String(s.id).startsWith('pick')).map((s) => [s.id, s.option.xAxisIndex, s.option.yAxisIndex, s.option.markArea.data[0].map((e) => e.xAxis)]);"], coarse=True)
    noon = 12 * H * 1000
    assert log[1][1] == [["pick", None, None, [_ms(2026, 12, 14) - noon, _ms(2026, 12, 14) + noon]]]


# ---- Weg zurück --------------------------------------------------------------------------------------


def test_the_popup_asks_the_dashboard_to_open_the_entity(chart) -> None:
    log = chart(_month_bars(), ["click", "Haus", 13], query="?popup=1", embedded=True)
    assert log == [["message", {"zaPopupOpen": {"href": "/entities/sensor.jump_b?range=day&date=2026-12-14", "title": "Haus <b>1</b>"}}, "http://x"]]


def test_the_way_back_names_the_shown_period(chart) -> None:
    october = _reply(datetime(2026, 10, 1, tzinfo=TZ), datetime(2026, 11, 1, tzinfo=TZ), [_series("sensor.jump_a", "bar", _points(datetime(2026, 10, 1, tzinfo=TZ), 31))])
    log = chart(october, ["call", "goBack"], ["call", "goBack"], ["click", "PV", 4], ["memory"], query="?from_dashboard=3")
    assert log[0] == ["url", "?from_dashboard=3&range=month&date=2026-10-16"]
    assert _opened(log) == [("sensor.jump_a", "day", datetime(2026, 10, 5))]
    assert log[-1][1].endswith("?from_dashboard=3&range=month&date=2026-10-16")
    # Der gespeicherte Zeitraum braucht keine Angabe, das Diagramm bleibt „immer aktuell“.
    assert [entry[0] for entry in chart(_month_bars(), ["click", "PV", 4])] == ["go"]


@pytest.mark.parametrize(("query", "state"), [
    ("range=month&date=2026-10-16", ["month", -2, False]),
    ("range=year&date=2024-07-01", ["year", -2, False]),
    ("range=hour&date=2026-12-26&hour=9", ["hour", -29, False]),
    ("range=week&continuous=true&offset=-3", ["week", -3, True]),
    ("range=month&date=2026-13-40", ["month", 0, False]),
    ("range=quatsch&date=2026-10-16", ["month", 0, False]),
    ("range=month&date=2026-10-16&edit=1", ["month", 0, False]),
    ("range=month", ["month", 0, False]),
])
def test_the_chart_opens_with_the_period_of_its_address(chart, query, state) -> None:
    log = chart(_month_bars(), ["state"], query=f"?{query}")
    assert log[0][1:4] == state


# ---- Handy -------------------------------------------------------------------------------------------


def test_a_tap_selects_the_day_and_lists_the_values(chart) -> None:
    log = chart(_month_bars(), ["touch", "PV", 13], ["row", 1], coarse=True)
    assert log[0] == ["pick", {"title": "Mo, 14.12.2026", "status": "Mo, 14.12.2026: 2 Werte", "rows": [
        ["PV", "6,0 kWh", "", "/entities/sensor.jump_a?range=day&date=2026-12-14"],
        ["Haus <b>1</b>", "4,0 kWh", "", "/entities/sensor.jump_b?range=day&date=2026-12-14"]]}]
    assert log[1:] == [["prevented"], ["go", "/entities/sensor.jump_b?range=day&date=2026-12-14"]]


def test_a_row_is_a_real_link_for_the_browser(chart) -> None:
    assert chart(_month_bars(), ["touch", "PV", 13], ["row", 0, {"ctrlKey": True}], coarse=True)[1:] == []


def test_the_list_follows_the_legend_and_closes(chart) -> None:
    log = chart(_month_bars(), ["set", "legendHiddenIds", ["sensor.jump_a"]], ["touch", "Haus", 13], ["call", "closePick"], ["picked"],
                ["touch", "PV", 13], ["call", "refreshNow"], ["picked"], ["call", "goBack"], ["picked"], coarse=True)
    assert [row[0] for row in log[0][1]["rows"]] == ["Haus <b>1</b>"]
    # Das stille Nachladen lässt die Auswahl stehen, ein anderer Zeitraum hebt sie auf.
    assert [entry[1] for entry in log if entry[0] == "picked"] == [False, True, False]


def test_an_empty_day_selects_itself_without_rows(chart) -> None:
    data = _reply(MONTH["start"], MONTH["end"], [_series("sensor.jump_a", "bar", _points(MONTH["start"], 1) + _points(datetime(2026, 12, 20, tzinfo=TZ), 1))])
    pick = chart(data, ["touch", "PV", 0, 300], coarse=True)[0][1]
    assert pick["rows"] == [] and pick["title"] == "Fr, 11.12.2026" and pick["status"].endswith("Keine Daten für diesen Zeitraum.")


def test_lines_and_comparisons_name_their_own_time_on_the_phone(chart) -> None:
    november = datetime(2026, 11, 1, tzinfo=TZ)
    extra = {"compare_points": _points(november, 30 * 24, timedelta(hours=1), 4), "compare_window_start": november.timestamp(), "compare_window_end": MONTH["start"].timestamp()}
    data = _reply(MONTH["start"], MONTH["end"], [_series("sensor.jump_a", "line", _points(MONTH["start"], 600, timedelta(hours=1)), **extra)])
    pick = chart(data, ["touch", "PV", 24 * 9 + 5], coarse=True, saved={"compare_settings": {"compare": True, "mode": "previous"}})[0][1]
    assert pick["title"] == "Do, 10.12.2026"
    assert [(row[2], row[3].split("date=")[1]) for row in pick["rows"]] == [("05:00", "2026-12-10"), ("Di, 10.11.2026", "2026-11-10")]


def test_a_long_press_or_a_swipe_selects_nothing(chart) -> None:
    # Langes Drücken: zrender löst dann keinen Klick aus. Wischen: es wurde gezogen.
    assert chart(_month_bars(), ["drag", "PV", 13], ["picked"], coarse=True) == [["picked", False]]


# ---- Entitätsseite -----------------------------------------------------------------------------------


@pytest.fixture()
def entity(client, monkeypatch):
    from app.main import _get_entity_chart_defaults, index

    monkeypatch.setattr("app.main.TZ", TZ)
    index.get_or_create_entity("sensor.jump_e", "sensor", "total_increasing", "kWh")

    def play(data: dict, *steps, query: str = "?range=month", options: dict | None = None, **extra) -> list:
        index.set_entity_chart_options("sensor.jump_e", {**_get_entity_chart_defaults(), **(options or {})})
        try:
            return _play(client, f"/entities/sensor.jump_e{query}", "entity_detail.js", "entityChart", data, [["clear"], *steps], "const ENTITY_ID", **extra)
        finally:
            index.set_entity_chart_options("sensor.jump_e", {})

    return play


def _single(points: list[dict], start: datetime = MONTH["start"], end: datetime = MONTH["end"], **extra) -> dict:
    return _reply(start, end, [], points=points, aggregation_type="counter", chart_type="bar", **extra)


@pytest.mark.parametrize("raw", [False, True])
def test_the_zoom_buttons_work_on_the_entity_page(entity, raw) -> None:
    data = _reply(MONTH["start"], MONTH["end"], [], points=_points(MONTH["start"], 700, timedelta(hours=1)), aggregation_type="standard", chart_type="line")
    look = "const r = page.zoomRange; return [page.zoomAvailable, r && [r.start, r.end].map((t) => (t / 1000 - page.windowStart) / 86400), page.zoomHint.includes('− und +')];"
    steps = [["js", look], ["call", "zoomBy", 0.5], ["js", look], ["call", "zoomBy", 2], ["js", look], ["call", "zoomBy", 0.5], ["call", "resetZoom"], ["js", look]]
    before, half, full, reset = [entry[1] for entry in entity(data, *steps, options={"raw": raw}) if entry[0] == "js"]
    assert before == full == reset == [True, None, True]
    # Der Dezember läuft noch (jetzt: 27.12., 14:30): + zielt auf die Mitte der vorhandenen Daten (Tag 0 bis 26,6),
    # nicht auf die Mitte des ganzen Monats (Tag 7,75 bis 23,25).
    assert half[1] == pytest.approx([5.55, 21.05], abs=0.05)


@pytest.mark.parametrize(("points", "options", "zoomable"), [(700, {}, True), (20, {"raw": True}, False)])
def test_the_entity_page_keeps_scrolling_over_the_chart(entity, points, options, zoomable) -> None:
    data = _reply(MONTH["start"], MONTH["end"], [], points=_points(MONTH["start"], points, timedelta(hours=1)), aggregation_type="standard", chart_type="line")
    code = """
      const h = chart.getZr().handler, y = chart.getModel().getComponent('grid', 0).coordinateSystem.getRect().y + 10; let held = 0;
      const at = (dy) => ({zrX: 500, zrY: y + dy, preventDefault() { held += 1; }, stopPropagation() {}});
      h.mousedown(at(0)); h.mousemove(at(20)); h.mousemove(at(40)); h.mouseup(at(40));
      return [page.zoomAvailable, chartEl.fire('wheel', {}), chartEl.fire('wheel', {ctrlKey: true}), held, page.zoomRange];"""
    out = [entry[1] for entry in entity(data, ["js", code], options=options) if entry[0] == "js"][0]
    assert out == [zoomable, {"stopped": True} if zoomable else {}, {}, 0, None]


@pytest.mark.parametrize("coarse", [True, False])
def test_the_dates_on_the_entity_page_keep_a_gap_on_a_phone(entity, coarse) -> None:
    # Der Rahmen beantwortet jede matchMedia-Frage mit coarse, also auch die nach der Breite.
    log = entity(_single(_points(MONTH["start"], 27)), ["js", "return chart.getOption().xAxis[0].axisLabel.minMargin ?? null;"], coarse=coarse)
    assert log == [["js", 8 if coarse else None]]


def test_the_entity_page_goes_one_step_finer_without_reloading(entity) -> None:
    log = entity(_single(_points(MONTH["start"], 27)), ["click", 0, 13], ["state"])
    assert log[0] == ["query", "day", -13, "false"]
    assert log[-1][:4] == ["state", "day", -13, False]
    assert not [entry for entry in log if entry[0] in ("go", "tab")]


def test_the_stored_rolling_mode_survives_the_click(entity) -> None:
    log = entity(_single(_points(MONTH["start"], 27)), ["click", 0, 13], ["state"], ["call", "setLegendSize", "klein"], options={"continuous": True})
    assert ["state", "day", -13, False, True] in log
    assert ["save", True] in log and ["save", False] not in log


def test_the_hour_is_the_finest_step(entity) -> None:
    start = datetime(2026, 12, 27, 14, tzinfo=TZ)
    hour = _single(_points(start, 6, timedelta(minutes=5)), start, start + timedelta(hours=1))
    assert entity(hour, ["click", 0, 3], ["over", 0, 3], query="?range=hour") == [["cursor", "default"]]


def test_a_comparison_on_the_entity_page_opens_its_own_time(entity) -> None:
    november = datetime(2026, 11, 1, tzinfo=TZ)
    data = _single(_points(MONTH["start"], 27), compare_points=_points(november, 30), compare_window_start=november.timestamp(), compare_window_end=MONTH["start"].timestamp())
    log = entity(data, ["call", "setCompareMode", "previous"], ["clear"], ["click", 1, 13])
    assert log[0] == ["query", "day", -43, "false"]


def test_the_tap_on_the_entity_page_offers_one_row(entity) -> None:
    log = entity(_single(_points(MONTH["start"], 27)), ["touch", 0, 13], ["row", 0], ["picked"], coarse=True)
    assert log[0][1]["title"] == "Mo, 14.12.2026" and len(log[0][1]["rows"]) == 1
    assert log[1:3] == [["prevented"], ["query", "day", -13, "false"]] and log[-1] == ["picked", False]


def test_a_new_tab_keeps_the_page(entity) -> None:
    log = entity(_single(_points(MONTH["start"], 27)), ["click", 0, 13, {"metaKey": True}], ["state"])
    assert log[0] == ["tab", "/entities/sensor.jump_e?range=day&date=2026-12-14", "_blank"]
    assert log[1][1:3] == ["month", 0]


def test_states_and_the_timeline_keep_their_clicks() -> None:
    source = (APP_JS / "pages" / "entity_detail.js").read_text(encoding="utf-8")
    assert "series: () => (this.isState ? null : clickSeries)" in source
    assert "this.focusStateRow(p.value[4])" in source and "this.drillState(p.dataIndex)" in source


# ---- Vorlagen ----------------------------------------------------------------------------------------


def test_names_are_never_inserted_as_html() -> None:
    pick = template_text("_chart_pick.html")
    assert "x-html" not in pick and 'x-text="row.name"' in pick and 'role="status"' in pick
    for name in ("chart_editor.html", "entity_detail.html"):
        page = template_text(name)
        assert '{% include "_chart_pick.html" %}' in page
        assert page.index("js/period-jump.js") < page.index("js/chart-click.js") < page.index(f"js/pages/{name.replace('.html', '.js')}")
        assert page.index("js/period-navigation.js") < page.index("js/period-jump.js")


def test_the_dashboard_tiles_do_not_jump() -> None:
    for name in ("dashboard-tiles.js", "chart-tile-render.js"):
        source = (APP_JS / name).read_text(encoding="utf-8")
        assert "PeriodJump" not in source and "ChartClick" not in source


# ---- Popup -------------------------------------------------------------------------------------------

_POPUP = r"""
const vm = require('vm'), fs = require('fs');
const [file, steps] = JSON.parse(fs.readFileSync(0, 'utf8'));
const log = [], handlers = {}, node = (name) => ({
  name, hidden: name === 'back', textContent: '', attrs: {}, listeners: {}, classList: {toggle() {}}, dataset: {chart: 'Zurück zum Chart', table: 'Zurück zur Tabelle'},
  addEventListener(k, f) { this.listeners[k] = f; }, setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k]; },
  set href(v) { this.attrs.href = v; }, contains: () => false, querySelector: () => node('x'), focus() { log.push(['focus', name]); },
});
const parts = Object.fromEntries(['frame', 'title', 'edit', 'page', 'back', 'refresh-wrap', 'close'].map((n) => [n, node(n)]));
let inside = new URL('http://x/ing/charts/5?popup=1&range=month&date=2026-10-16');
const win = {location: {get pathname() { return inside.pathname; }, get search() { return inside.search; }, replace(to) { inside = new URL(to, inside); log.push(['frame', to]); }}};
parts.frame.contentWindow = win;
const dialog = {...node('dialog'), open: false, dataset: {root: '/ing'}, showModal() { this.open = true; }, close() { this.open = false; this.listeners.close(); },
  querySelector: (s) => parts[s.replace('.tile-popup-', '')] || node(s)};
dialog.addEventListener = function (k, f) { this.listeners[k] = f; };
const ctx = {console, URL, setInterval: () => 0, location: {href: 'http://x/ing/dashboards/3', origin: 'http://x'}, history: {state: null, pushState() {}, back() {}},
  document: {getElementById: () => dialog, addEventListener(k, f) { (handlers[k] ||= []).push(f); }}, addEventListener(k, f) { handlers['w:' + k] = f; }};
ctx.window = ctx; vm.createContext(ctx); vm.runInContext(fs.readFileSync(file, 'utf8'), ctx);
const act = {
  open(itemType = 'chart') {
    const anchor = {dataset: {}, getAttribute: () => '/ing/charts/5?from_dashboard=3', closest: () => ({dataset: {itemType}}), querySelector: () => ({textContent: 'Kachel'})};
    handlers.click.forEach((f) => f({button: 0, target: {closest: () => anchor}, preventDefault() {}}));
  },
  message(data, origin = 'http://x', source = 'frame') { handlers['w:message']({data, origin, source: source === 'frame' ? win : {}}); },
  loaded() { parts.frame.listeners.load(); }, back() { parts.back.listeners.click(); }, close() { dialog.close(); },
  label() { log.push(['label', parts.back.title, parts.back.attrs['aria-label']]); },
  head() { log.push(['head', parts.title.textContent, parts.edit.attrs.href, parts.page.attrs.href, parts.back.hidden]); },
};
for (const [name, ...args] of steps) act[name](...args);
console.log(JSON.stringify(log));
"""

ENTITY = "/ing/entities/sensor.a?range=day&date=2026-10-05"
CHART = ["head", "Kachel", "/ing/charts/5?from_dashboard=3&edit=1", "/ing/charts/5?from_dashboard=3", True]


def _popup(*steps: list) -> list:
    return _node(_POPUP, [str(APP_JS / "tile-popup.js"), [["open"], *steps]])


def test_the_popup_head_follows_the_page_and_leads_back() -> None:
    jump = ["message", {"zaPopupOpen": {"href": ENTITY, "title": "<b>PV</b>"}}]
    log = _popup(["head"], jump, jump, ["head"], ["loaded"], ["back"], ["head"], ["back"])
    assert log == [
        CHART, ["frame", ENTITY + "&popup=1"], ["head", "<b>PV</b>", ENTITY, ENTITY, False],
        ["frame", "/ing/charts/5?popup=1&range=month&date=2026-10-16"], ["focus", "frame"], CHART]


def test_reopening_the_popup_forgets_the_way_back() -> None:
    log = _popup(["message", {"zaPopupOpen": {"href": ENTITY, "title": "PV"}}], ["loaded"], ["close"], ["open"], ["head"])
    assert log[-1] == CHART


@pytest.mark.parametrize("step", [
    ["message", {"zaPopupOpen": {"href": ENTITY}}, "http://boese"], ["message", {"zaPopupOpen": {"href": ENTITY}}, "http://x", "other"],
    *(["message", {"zaPopupOpen": {"href": href}}] for href in (
        "//boese/ing/entities/a", "https://boese/ing/entities/a", "javascript:alert(1)", "/ing/settings", "/entities/sensor.a", "/ing/entities/../settings",
        "/ing/entities/a/b", "/ing/entities/", "http://[", 5, None)),
])
def test_only_entities_of_this_app_from_the_frame_are_opened(step) -> None:
    assert _popup(step, ["head"]) == [CHART]
