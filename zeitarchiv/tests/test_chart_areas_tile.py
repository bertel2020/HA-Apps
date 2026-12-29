"""Bereiche eines Charts auf der Dashboard-Kachel (Roadmap 1.100, Pakete 2.1 und 2.2).

draw() aus chart-tile-render.js läuft in node und zeichnet mit dem echten ECharts, die Einstellungen kommen aus
chart_spec() wie bei der Karte."""

from __future__ import annotations

import hashlib
import itertools
import json
import re
import shutil

import pytest

from _paths import APP, APP_JS, STATIC, template_text
from app.card_routes import ad_hoc_chart, chart_spec
from app.chart_types import chart_grouping
from test_chart_areas_page import A, B, C, D, END, PLAIN, START, _areas, _bar, _COMPARE, _grouped, _GROUPS, _line, _THRESHOLDS, page  # noqa: F401
from test_period_jump import _node, _reply

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

NAMES = {A: "PV", B: "Haus <b>1</b>", C: "Außen", D: "Wind"}

_TILE = r"""
const fs = require('fs'), vm = require('vm');
const {dir, vendor, spec: ds, data, code, width, height, skip, hidden} = JSON.parse(fs.readFileSync(0, 'utf8'));
const style = {getPropertyValue: (n) => (n === '--font-scale' ? '1' : (n.startsWith('--font') ? 'monospace' : '#336699'))};
const el = () => ({style: {}, dataset: {}, getContext: () => ({font: '', measureText: (text) => ({width: String(text).length * 7})})});
const ctx = {console, Intl, setTimeout, clearTimeout, ZA_FORMAT: 'de-DE', ZA_NUMBER_FORMAT: 'de-DE', navigator: {userAgent: 'node'}, getComputedStyle: () => style,
  document: {documentElement: {...el(), dataset: {tz: 'Europe/Berlin'}}, body: el(), createElement: el, addEventListener() {}}};
ctx.window = ctx; ctx.globalThis = ctx; ctx.self = ctx; ctx.addEventListener = () => {};
vm.createContext(ctx);
const run = (file) => vm.runInContext(fs.readFileSync(file, 'utf8'), ctx, {filename: file});
run(vendor);
for (const n of ['server-time', 'i18n', 'html-escape', 'number-format', 'tooltip-hold', 'period-navigation', 'state-entities', 'chart-areas', 'chart-tile-render', 'legend-render']) {
  if (!skip.includes(n)) run(`${dir}/${n}.js`);
}
const R = ctx.ChartTileRender;
const chart = ctx.echarts.init(null, null, {renderer: 'svg', ssr: true, width, height});
let option, draws = 0;
const set = chart.setOption;
chart.setOption = (o, ...rest) => { if (rest[0] === true) { option = o; draws += 1; } return set.call(chart, {...o, animation: false}, ...rest); };
const spec = R.readSpec(ds), series = R.prepareSeries(data);
const draw = (extra = {}) => R.draw(chart, {spec, data, series, viewType: R.viewTypeFor(spec, series), multiYear: null, hiddenSet: new Set(hidden), style, ...extra});
draw();
const all = (type) => chart.getModel().queryComponents({mainType: type});
const from = data.window_start * 1000, to = data.period_end * 1000;
const pixels = () => all('xAxis').map((_a, n) => Array.from({length: 51}, (_, i) => chart.convertToPixel({xAxisIndex: n}, from + (to - from) * i / 50)));
const look = () => {
  const o = chart.getOption();
  return {
    titles: (o.title || []).map((t) => t.text).filter((x) => x && !x.includes(' je ')), notes: (o.title || []).map((t) => t.text).filter((x) => x.includes(' je ')), grids: o.grid.map((g) => [g.left, g.right, g.top, g.height]), pixels: pixels(),
    x: o.xAxis.map((a) => [a.gridIndex, a.min, a.max, a.axisLabel.show !== false]),
    y: o.yAxis.map((a, i) => ({grid: a.gridIndex, position: a.position, offset: a.offset, lines: a.splitLine.show,
      extent: all('yAxis')[i].axis.scale.getExtent(), labels: all('yAxis')[i].axis.getViewLabels().map((l) => l.formattedLabel)})),
    series: o.series.map((s) => ({name: s.name, type: s.type, x: s.xAxisIndex, y: s.yAxisIndex, data: s.data, average: s.markLine ? s.markLine.data.length : 0})),
    zoom: (o.dataZoom || []).length, draws,
  };
};
console.log(JSON.stringify(new Function('chart', 'R', 'ctx', 'spec', 'series', 'data', 'option', 'draw', 'look', 'all', code)(chart, R, ctx, spec, series, data, option, draw, look, all) ?? null));
process.exit(0);
"""


def _spec(series: list[dict], **saved) -> dict:
    ids = list(dict.fromkeys(s.get("base_entity_id") or s["entity_id"] for s in series))
    chart = {**ad_hoc_chart(ids, "week", "auto"), "continuous": False, "entity_names": NAMES, "dynamic_y_axis": False, **saved}
    return {**chart_spec(chart, chart["chart_type"]), "animation": "true"}


def _tile(series: list[dict], code: str = "return look();", *, saved: dict | None = None, width: int = 600, height: int = 400,
          window: tuple = (START, END), skip: tuple = (), hidden: tuple = (), spec: dict | None = None):
    payload = {"dir": str(APP_JS), "vendor": str(STATIC / "vendor" / "echarts.min.js"), "spec": {**_spec(series, **(saved or {})), **(spec or {})},
               "data": _reply(*window, series), "code": code, "width": width, "height": height, "skip": skip, "hidden": hidden}
    return _node(_TILE, payload)


# ---- Ohne Bereiche -------------------------------------------------------------------------------------------------

# Die Option eines Zeichnens; statt der Funktionen steht darin, was sie liefern.
_OPTION = r"""
  const call = (f, ...args) => { try { return f(...args); } catch (e) { return 'Fehler: ' + e.message; } };
  const rows = (s) => [0, 1, (s.data || []).length - 1].map((i) => s.data[i]).filter(Boolean);
  const times = [1, 3].map((day) => (data.window_start + (day * 24 + 5) * 3600) * 1000);
  const tooltip = (f) => times.map((t) => call(f, option.series.map((s, seriesIndex) => ({s, seriesIndex}))
    .map(({s, seriesIndex}) => ({seriesIndex, seriesName: s.name, marker: '*', axisValue: t, data: (s.data || []).filter((r) => r[0] <= t).pop()})).filter((p) => p.data)));
  const plain = (value, path) => {
    if (typeof value === 'function') {
      if (path === 'tooltip.formatter') return tooltip(value);
      if (/Axis(\.\d+)?\.(min|max)$/.test(path)) return [call(value, {min: 3, max: 9}), call(value, {min: -4, max: -2})];
      if (/^xAxis.*axisLabel\.formatter$/.test(path)) return times.map((t) => call(value, t));
      if (/axisLabel\.formatter$/.test(path)) return [0, 12.5, 7200].map((v) => call(value, v));
      if (/^series\.\d+\.label\.formatter$/.test(path)) return rows(option.series[path.split('.')[1]]).map((row) => call(value, {value: row}));
      if (/formatter$/.test(path)) return call(value);
      return 'Funktion';
    }
    if (Array.isArray(value)) return value.map((v, i) => plain(v, `${path}.${i}`));
    if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map((k) => [k, plain(value[k], path ? `${path}.${k}` : k)]));
    return typeof value === 'number' && !Number.isFinite(value) ? String(value) : value;
  };
  return {option: plain(option, ''), svg: chart.renderToSVGString()};
"""

# Vor dem Umbau auf Bereiche festgehalten. Ändert sich die Darstellung absichtlich, nennt der Fehlschlag den neuen Wert.
_BEFORE = {
    "balken": "03f5ee859ae6539b", "gestapelt": "78c706f621a606f5", "eigene-stapel": "676bd33547ec4dfa", "anteile": "8939256e8d5db745",
    "anteile-mit-linie": "ce053be1b67b4c2e", "vergleich": "741e8d7a058a9ea9", "gemischt": "79a26f16729f19af", "gleitend-dynamisch": "c8a3ef8f242a8b2c",
    "vier-achsen": "eaf9e5e04f93903c", "voll": "4d306479feb2ba7b", "voll-waagerecht": "0dd1bfd528bdcf69",
}


@pytest.mark.parametrize("name", PLAIN)
def test_a_tile_without_areas_draws_as_before(name) -> None:
    series, saved = PLAIN[name]
    out = _tile(series, _OPTION, saved=saved, width=1000)  # schmal blendet Achsen aus, siehe test_chart_narrow_axes.py
    text = json.dumps(out["option"], ensure_ascii=False, sort_keys=True)
    assert "Fehler:" not in text
    assert hashlib.sha256(text.encode()).hexdigest()[:16] == _BEFORE[name], text


@pytest.mark.parametrize("areas", ["", "{", "[]", "5", '"x"', "null", '{"areas": 7}', '{"areas": [{"id": "a1"}]}', '{"areas": [{"id": "a1"}, {"id": "x"}], "members": 3}'])
def test_a_missing_or_broken_setting_means_one_area(areas) -> None:
    series = [_bar(A), _line(C)]
    plain = _spec(series)
    plain.pop("chartAreas")
    code = "return chart.renderToSVGString();"
    assert _tile(series, code, spec={"chartAreas": areas}) == _tile(series, code, spec={**plain, "chartAreas": "{}"})


def test_an_old_app_without_the_setting_and_an_old_card_without_the_module_draw_one_area() -> None:
    series, state = [_bar(A), _line(C)], "%s const o = chart.getOption(); return [o.grid.length, o.series.map((s) => s.type)];"
    old_app = "delete spec.chartAreas; draw();"
    assert _tile(series, state % old_app) == [1, ["bar", "line"]]
    # Die Karte wertet chart-tile-render.js aus, lädt chart-areas.js aber noch nicht; die neue App schickt die Bereiche.
    assert _tile(series, state % "", saved=_areas(a="a1", c="a2"), skip=("chart-areas",)) == [1, ["bar", "line"]]
    assert _tile(series, state % "", saved=_areas(a="a1", c="a2")) == [2, ["custom", "line"]]


# ---- Mehrere Bereiche ----------------------------------------------------------------------------------------------

def _apart(pixels: list[list[float]]) -> float:
    return max(max(xs) - min(xs) for xs in zip(*pixels))


def test_the_areas_share_one_time_axis() -> None:
    out = _tile([_line(C), _line(D, 40, "%", 2), _bar(A), _bar(B, 13000)], saved=_areas("sml", c="a1", d="a2", a="a2", b="a3"), height=484)
    assert out["titles"] == ["Heizkreis", "Energie", "Dritter"] and out["zoom"] == 0
    assert _apart(out["pixels"]) < 0.5 and len({(left, right) for left, right, *_ in out["grids"]}) == 1
    assert [labelled for *_, labelled in out["x"]] == [False, False, True] and [grid for grid, *_ in out["x"]] == [0, 1, 2]
    assert len({(low, high) for _, low, high, _ in out["x"]}) == 1
    assert [(s["type"], s["x"], s["y"]) for s in out["series"]] == [("line", 0, 0), ("line", 1, 1), ("custom", 1, 2), ("custom", 2, 3)]
    assert [(a["grid"], a["position"], a["offset"], a["lines"]) for a in out["y"]] == [
        (0, "left", 0, True), (1, "left", 0, True), (1, "right", 0, False), (2, "left", 0, True)]
    widest = max(len(label) for axis in out["y"] for label in axis["labels"] if axis["position"] == "left")
    assert out["grids"][0][0] == widest * 7 + 12, "Rand nach der gezeichneten Beschriftung"
    assert out["y"][0]["labels"][-1].endswith(" °C") and out["y"][3]["labels"][-1].endswith(" kWh")


_PAGE_LOOK = """const o = chart.getOption(), from = page.windowStart * 1000, to = page.periodEnd * 1000;
  return {pixels: o.xAxis.map((_a, n) => Array.from({length: 51}, (_, i) => chart.convertToPixel({xAxisIndex: n}, from + (to - from) * i / 50))),
    grids: o.grid.map((g) => [g.left, g.right, g.top, g.height]), titles: o.title.map((t) => t.text).filter((x) => x && !x.includes(' je ')), series: o.series.map((s) => [s.type, s.xAxisIndex, s.yAxisIndex]),
    bars: o.series.filter((s) => s.type === 'custom').map((s) => s.data)};"""


@pytest.mark.parametrize(("series", "saved"), [
    ([_line(C), _bar(A), _bar(B, 3)], {**_areas(c="a1", a="a2", b="a2"), "stacked": True}),
    ([_line(C), _line(D, 40, "%", 2), _bar(A), _bar(B, 13000)], _areas("sml", c="a1", d="a2", a="a2", b="a3")),
    ([_line(C, hours=2), _bar(A)], {**_areas("lm", c="a2", a="a1"), "resolution_preset": "coarse"}),
    ([_line(C), _bar(A, 10), _bar(B, 30)], {**_areas(c="a1", a="a2", b="a2"), "stacked": True, "normalize": True}),
])
def test_a_moment_has_the_same_pixel_as_on_the_chart_page(page, series, saved) -> None:  # noqa: F811
    saved = {"dynamic_y_axis": False, **saved}
    on_page = page(series, _PAGE_LOOK, saved=saved)[0]
    # Die Höhe der Chart-Seite (ChartAreas.chartHeight()) und ihre Breite im Test.
    units = sum({"s": 1, "m": 2, "l": 3}[area["height"]] for area in saved["chart_areas"]["areas"])
    tile = _tile(series, saved=saved, width=1000, height=75 * units + 34)
    assert tile["titles"] == on_page["titles"] and tile["grids"] == on_page["grids"]
    assert max(abs(a - b) for mine, theirs in zip(tile["pixels"], on_page["pixels"], strict=True) for a, b in zip(mine, theirs, strict=True)) < 0.5
    assert [[s["type"], s["x"], s["y"]] for s in tile["series"]] == on_page["series"]
    assert [s["data"] for s in tile["series"] if s["type"] == "custom"] == on_page["bars"]


@pytest.mark.parametrize("option", [
    {"compare_settings": {"compare": True, "mode": "previous", "cumsum": True}, "range_key": "year"}, {"resolution_preset": "full"}, {"chart_type": "donut"},
])
def test_an_option_that_does_not_fit_wins_over_the_areas(option) -> None:
    out = _tile([_bar(A, **_COMPARE), _bar(B, 3, **_COMPARE)], "return [(chart.getOption().grid || []).length, chart.getOption().series.map((s) => s.type)];",
                saved={**_areas(a="a1", b="a2"), **option})
    assert out[0] <= 1 and "custom" not in out[1]


def test_the_same_stack_in_two_areas_is_not_added_up() -> None:
    saved = {**_areas(a="a1", b="a1", c="a2", d="a2"), "stacked": True}
    out = _tile([_bar(A, 10), _bar(B, 20), _bar(C, 100), _bar(D, 200)], saved=saved)
    assert [s["data"][0][2:4] for s in out["series"]] == [[0, 10], [10, 30], [0, 100], [100, 300]]


def test_the_legend_adds_up_a_stack_only_within_its_area() -> None:
    groups = {"groups": [{"id": "g1", "name": "Q"}], "members": {A: "g1", B: "g1", C: "g1"}}
    code = """return ctx.LegendRender.groupByStack(ctx.LegendRender.buildLegendItems({series, data, spec, multiYear: null}))
      .map((e) => [e.group, e.items.map((i) => i.name)]);"""
    series = [_bar(A), _bar(B), _bar(C)]
    assert _tile(series, code, saved={"stacked": True, "stack_groups": groups}) == [[True, ["PV", "Haus <b>1</b>", "Außen"]]]
    out = _tile(series, code, saved={**_areas(a="a1", b="a1", c="a2"), "stacked": True, "stack_groups": groups})
    assert out == [[True, ["PV", "Haus <b>1</b>"]], [False, ["Außen"]]]


def test_helper_lines_belong_to_the_area_of_their_series() -> None:
    saved = {**_areas(c="a1", a="a2", d="a2"), "average_line": True, "thresholds": {**_THRESHOLDS, A: {"items": [{"value": 6}]}}}
    out = _tile([_line(C), _bar(A), _line(D, 40, "%", 2)], saved=saved)
    assert [(s["x"], s["y"], s["average"]) for s in out["series"]] == [(0, 0, 3), (1, 1, 2), (1, 2, 1)]
    out = _tile([_line(C), _line(D, 40, "%", 2)], saved={**saved, **_areas(c="a1", d="a2"), "average_style": "rolling"})
    assert sorted((s["name"], s["x"], s["y"]) for s in out["series"]) == [
        ("Außen", 0, 0), ("Außen (Ø gleitend)", 0, 0), ("Wind", 1, 1), ("Wind (Ø gleitend)", 1, 1)]


# ---- Platz ---------------------------------------------------------------------------------------------------------

THREE = [_line(C), _line(D, 40, "%", 2), _bar(A)]
THREE_AREAS = _areas("mmm", c="a1", d="a2", a="a3")


# 34 px Zeitachse, 16 px Hinweiszeile: darunter teilen sich die Bereiche den Rest zu gleichen Teilen.
@pytest.mark.parametrize(("height", "titles"), [
    (34 + 3 * 60, ["Heizkreis", "Energie", "Dritter"]),
    (34 + 3 * 60 - 1, ["Heizkreis", "Energie", "+1 Bereich"]),
    (34 + 16 + 2 * 60, ["Heizkreis", "Energie", "+1 Bereich"]),
    (34 + 16 + 2 * 60 - 1, ["Heizkreis", "+2 Bereiche"]),
    (40, ["Heizkreis", "+2 Bereiche"]),
])
def test_areas_without_room_are_left_out_from_the_bottom(height, titles) -> None:
    out = _tile(THREE, saved=THREE_AREAS, height=height)
    drawn = [title for title in titles if not title.startswith("+")]
    assert out["titles"] == titles
    assert len(out["grids"]) == len(drawn) == len(out["x"]) and [s["x"] for s in out["series"]] == list(range(len(drawn)))
    assert out["x"][-1][3] is True, "die unterste gezeichnete Zeitachse ist beschriftet"
    if height > 40:
        assert all(grid[3] + 24 >= 60 for grid in out["grids"])


def test_a_new_height_changes_the_number_of_areas_and_the_same_height_does_nothing() -> None:
    code = """const seen = [look()]; const size = (h) => { chart.resize({width: 600, height: h}); seen.push(look()); };
      size(400); size(150); size(150); size(400); return seen.map((s) => [s.titles.length, s.titles[s.titles.length - 1], s.draws]);"""
    assert _tile(THREE, code, saved=THREE_AREAS) == [
        [3, "Dritter", 1], [3, "Dritter", 1], [2, "+2 Bereiche", 2], [2, "+2 Bereiche", 2], [3, "Dritter", 3]]


def test_a_series_in_a_left_out_area_stays_in_the_legend_and_hidden() -> None:
    code = """const names = ctx.LegendRender.buildLegendItems({series, data, spec, multiYear: null}).map((i) => i.name);
      chart.dispatchAction({type: 'legendUnSelect', name: 'PV'});
      chart.resize({width: 600, height: 400});
      const hidden = look().series[2].data.length;
      chart.dispatchAction({type: 'legendSelect', name: 'PV'});
      return [names, hidden, look().series[2].data.length];"""
    assert _tile(THREE, code, saved=THREE_AREAS, height=150) == [["Außen", "Wind", "PV"], 0, 7]


# ---- Legende, Tooltip, Wechsel -------------------------------------------------------------------------------------

def test_a_series_hidden_in_the_legend_leaves_no_gap() -> None:
    rows = "return chart.getOption().series.slice(0, 2).map((s) => (s.data[0] || []).slice(2, 7));"
    saved = {**_areas(a="a1", b="a1", c="a2"), "stacked": True}
    series = [_bar(A, 10), _bar(B, 20), _line(C)]
    both, second = [[0, 10, 10, 0, 1], [10, 30, 20, 0, 1]], [[], [0, 20, 20, 0, 1]]
    assert _tile(series, rows, saved=saved) == both
    assert _tile(series, rows, saved=saved, hidden=("PV",)) == second
    toggle = "chart.dispatchAction({type: '%s', name: 'PV'});"
    assert _tile(series, toggle % "legendUnSelect" + rows, saved=saved) == second
    assert _tile(series, toggle % "legendUnSelect" + toggle % "legendSelect" + rows, saved=saved) == both


def test_the_rolling_average_follows_its_series_in_the_legend() -> None:
    saved = {**_areas(c="a1", d="a2"), "average_line": True, "average_style": "rolling"}
    code = """const on = () => { const s = chart.getOption().legend[0].selected; return ['Außen', 'Außen (Ø gleitend)', 'Wind'].map((n) => s[n]); };
      chart.dispatchAction({type: 'legendUnSelect', name: 'Außen'}); const off = on();
      chart.dispatchAction({type: 'legendSelect', name: 'Außen'}); return [off, on()];"""
    assert _tile([_line(C), _line(D, 40, "%", 2)], code, saved=saved) == [[False, False, True], [True, True, True]]


_TIP = r"""
  const at = (data.window_start + %s * 3600) * 1000, area = %d;
  const x = chart.convertToPixel({xAxisIndex: area}, at), g = chart.getOption().grid[area];
  chart.dispatchAction({type: 'updateAxisPointer', currTrigger: 'mousemove', x, y: g.top + g.height / 2});
  const lines = all('xAxis').map((a) => chart.convertToPixel({xAxisIndex: a.componentIndex}, a.axis.model.get(['axisPointer', 'value'])));
  const html = chart.getOption().tooltip[0].formatter([{seriesIndex: 0, axisValue: 0, data: [0, 1]}]);
  return {html, off: Math.max(...lines.map((l) => Math.abs(l - x))), text: html.replace(/<\/div>/g, '|').replace(/<[^>]*>/g, ' ').replace(/ +/g, ' ').split('|').map((l) => l.trim()).filter(Boolean)};
"""


@pytest.mark.parametrize("area", [0, 1])
@pytest.mark.parametrize("hour", [1, 47.5, 71.9])
def test_the_tooltip_names_the_values_under_the_pointer_in_every_area(area, hour) -> None:
    out = _tile([_line(C), _bar(A), _bar(B, 3)], _TIP % (hour, area), saved=_areas(titles=("Heiz<i>kreis", ""), c="a1", a="a2", b="a2"))
    day, value = int(hour // 24), 20 + int(hour) % 3
    assert out["off"] < 0.5 and "<i>" not in out["html"] and "<b>" not in out["html"]
    assert out["text"][1:] == ["Heiz&lt;i&gt;kreis", f"Außen {value},0 °C", f"PV {5 + day % 3},0 kWh", f"Haus &lt;b&gt;1&lt;/b&gt; {3 + day % 3},0 kWh"]


def test_the_tooltip_adds_up_a_stack() -> None:
    saved = {**_areas(c="a1", a="a2", b="a2"), "stacked": True, "stack_groups": _GROUPS}
    out = _tile([_line(C), _bar(A), _bar(B, 3)], _TIP % (30, 1), saved=saved)
    assert out["text"][-3:] == ["PV 6,0 kWh", "Haus &lt;b&gt;1&lt;/b&gt; 4,0 kWh", "Σ Quellen 10,0 kWh"]


def test_shares_have_a_percent_axis_and_the_tooltip_names_share_and_value() -> None:
    saved = {**_areas(c="a1", a="a2", b="a2"), "stacked": True, "normalize": True, "stack_groups": _GROUPS}
    series = [_line(C), _bar(A, 10), _bar(B, 30)]
    out = _tile(series, saved=saved)
    assert [s["data"][0][2:4] for s in out["series"][1:]] == [[0, 25], [25, 100]]
    assert out["y"][1]["labels"][-1] == "100 %", "das Zeichen steht nur einmal da"
    assert _tile(series, _TIP % (5, 1), saved=saved)["text"][-3:] == ["PV 25 % (10,0 kWh)", "Haus &lt;b&gt;1&lt;/b&gt; 75 % (30,0 kWh)", "Σ Quellen 40,0 kWh"]


def test_show_values_and_thresholds_work_on_the_bars_of_a_tile() -> None:
    code = """for (let i = 0; i < 8; i++) R.PALETTE[i] = `#00000${i}`; draw();
      const d = chart.getModel().getSeriesByIndex(1).getData(); return Array.from({length: d.count()}, (_, i) => { const e = d.getItemGraphicEl(i);
      return e.childrenRef ? [e.childAt(1).style.text, e.childAt(0).style.fill] : ['', e.style.fill]; });"""
    saved = {**_areas(c="a1", a="a2"), "show_values": True, "thresholds": {A: {"items": [{"value": 6}], "curve": True, "above": "palette:4"}}}
    out = _tile([_line(C), _bar(A)], code, saved=saved, width=900)
    assert [text for text, _ in out[:3]] == ["5,0", "6,0", "7,0"] and out[0][1] != out[1][1] == out[2][1]
    assert {text for text, _ in _tile([_line(C), _bar(A, 12345)], code, saved=saved, width=200)} == {""}


def test_an_area_is_filled_on_the_tile_too_and_asks_for_a_line() -> None:
    saved = {"area_fill": False, "series_style": {C: {"kind": "area"}, D: {"kind": "line"}}}
    code = """let url; ctx.URLSearchParams = URLSearchParams; ctx.SeriesLoader = {load: ({ids, urls}) => { url = decodeURIComponent(urls.main(ids)); return new Promise(() => {}); }}; R.fetchChartData(spec);
      return [chart.getOption().series.map((s) => (s.areaStyle || {}).opacity ?? null), url];"""
    for areas in ({}, _areas(c="a1", d="a2")):
        fills, url = _tile([_line(C), _line(D, 40, "%", 2)], code, saved={**areas, **saved})
        assert fills == [0.2, None] and f"{C}:line,{D}:line" in url


PREVIOUS = {"compare_settings": {"compare": True, "mode": "previous"}}


def test_the_comparison_stands_beside_its_bar_and_below_it_in_the_tooltip() -> None:
    saved, series = {**_areas(c="a1", a="a2", b="a2"), **PREVIOUS}, [_line(C, **_COMPARE), _bar(A, 5, **_COMPARE), _bar(B, 8)]
    out = _tile(series, saved=saved)
    assert [(s["type"], s["x"], s["y"]) for s in out["series"]] == [("line", 0, 0), ("custom", 1, 1), ("custom", 1, 1), ("line", 0, 0), ("custom", 1, 1)]
    assert [out["series"][i]["data"][0][3:7] for i in (1, 4, 2)] == [[5, 5, 0, 3], [3, 3, 1, 3], [8, 8, 2, 3]]
    text = _tile(series, _TIP % (30, 1), saved=saved)["text"]
    assert text[2:] == [text[2], "Außen (Vorperiode) 4,0 °C", "Energie", "PV 6,0 kWh", "PV (Vorperiode) 4,0 kWh", "Haus &lt;b&gt;1&lt;/b&gt; 9,0 kWh"] and text[2].startswith("Außen 2")


def test_a_hidden_series_takes_its_comparison_along() -> None:
    code = "chart.dispatchAction({type: 'legendUnSelect', name: 'PV'}); return look().series.map((s) => (s.data[0] || []).slice(4, 7));"
    out = _tile([_bar(A, 5, **_COMPARE), _bar(B, 8, **_COMPARE), _line(C)], code, saved={**_areas(a="a1", b="a1", c="a2"), **PREVIOUS})
    assert (out[0], out[3], out[1], out[4]) == ([], [], [8, 0, 2], [3, 1, 2])


def test_the_comparison_finds_its_series_also_when_two_share_a_name() -> None:
    saved = {**_areas(a="a1", b="a2"), **PREVIOUS, "entity_names": {A: "X", B: "X"}}
    out = _tile([_bar(A, 5, **_COMPARE), _bar(B, 9, **_COMPARE)], _TIP % (50, 1), saved=saved)["text"]
    assert ["Vorperiode" in line for line in out if line.startswith("X")] == [False, True, False, True], out


def test_an_open_tooltip_is_closed_before_drawing_again() -> None:
    spy = """const calls = [], send = chart.dispatchAction;
      chart.dispatchAction = (a, ...r) => { calls.push(a.type); return send.call(chart, a, ...r); };
      draw(); return calls;"""
    assert _tile([_line(C), _bar(A)], spy, saved=_areas(c="a1", a="a2")) == ["hideTip"]
    assert _tile([_line(C), _bar(A)], spy) == []


def test_a_tile_without_areas_is_not_drawn_again_on_resize_or_from_the_legend() -> None:
    code = "chart.dispatchAction({type: 'legendUnSelect', name: 'PV'}); chart.resize({width: 500, height: 200}); return look().draws;"
    assert _tile([_line(C), _bar(A)], code) == 1
    # Auch nicht mehr, nachdem dieselbe Kachel Bereiche hatte.
    assert _tile([_line(C), _bar(A)], "spec.chartAreas = {}; draw(); " + code, saved=_areas(c="a1", a="a2")) == 2


# ---- Durchreichen --------------------------------------------------------------------------------------------------

def test_the_areas_of_a_saved_chart_reach_tile_and_card(client) -> None:
    from app.main import _current_api_token, index

    for entity in (A, C):
        index.get_or_create_entity(entity, "sensor", "total_increasing", "kWh")
    areas = _areas("sl", titles=("O'Heiz<i>", "Energie"), a="a1", c="a2")["chart_areas"]
    chart_id = client.post("/charts", json={"name": "Bereiche Kachel", "entity_ids": [A, C], "range_key": "week", "chart_areas": areas}).json()["id"]
    card = client.get("/api/card/chart", params={"id": chart_id}, headers={"Authorization": f"Bearer {_current_api_token()}"}).json()
    assert json.loads(card["spec"]["chartAreas"]) == areas
    dashboard = index.create_dashboard("Bereiche")
    try:
        assert index.pin_item_to_dashboard(dashboard, "chart", chart_id)
        tile = client.get(f"/dashboards/{dashboard}").text.split(f"charts/{chart_id}?from_dashboard", 1)[1].split("</a>", 1)[0]
        assert json.loads(re.search(r"data-chart-areas='([^']*)'", tile).group(1)) == areas
    finally:
        # Ein übriges Dashboard belegt eine der höchstens zehn Kacheln der Übersicht (test_overview_tiles.py).
        index.delete_dashboard(dashboard)
        index.delete_saved_chart(chart_id)


def test_the_tile_carries_the_attribute_the_renderer_reads() -> None:
    assert "data-chart-areas='{{ tile.chart_areas | default({}) | tojson }}'" in template_text("_dashboard_tiles.html")
    assert "ds.chartAreas" in (APP_JS / "chart-tile-render.js").read_text(encoding="utf-8")
    assert json.loads(chart_spec(ad_hoc_chart([A], "week", "auto"), "auto")["chartAreas"]) == {}
    chart = ad_hoc_chart([A], "week", "auto")
    chart.pop("chart_areas")
    assert chart_spec(chart, "auto")["chartAreas"] == "{}"


@pytest.mark.parametrize("name", ["dashboard_detail.html", "entities.html"])
def test_pages_with_tiles_load_the_module_before_the_renderer(name) -> None:
    html = template_text(name)
    assert html.index("asset('js/chart-areas.js')") < html.index("asset('js/chart-tile-render.js')")


def test_tile_and_chart_page_agree_on_the_width_of_a_bar() -> None:
    sources = [(APP / f"static/js/{name}").read_text(encoding="utf-8") for name in ("chart-tile-render.js", "pages/chart_editor.js")]
    found = [re.search(r"function barResolution\(.*?\n {2,4}\}\n", source, re.S).group(0) for source in sources]
    assert re.sub(r"\s+", " ", found[0]) == re.sub(r"\s+", " ", found[1])


# ---- Feste Gruppierung ---------------------------------------------------------------------------------------------

def test_tile_and_card_agree_on_the_step_in_effect() -> None:
    """groupingOf() hier, chart_grouping() für die Karte: Bei verschiedenen Antworten passten Daten und Balkenbreite nicht."""
    cases = list(itertools.product(("raw", 60, 900, 86400, None), ("hour", "week", "month", "year", "decade"), ("auto", "full"),
                                   ("bar", "auto", "timeline", "donut", "heatmap"), (1, 20), (False, True)))
    areas = _areas(a="a1", c="a2")["chart_areas"]
    specs = [{"chartAreas": {**areas, **({"bucket": step} if step else {})}, "range": range_key, "resolutionPreset": preset,
              "chartType": kind, "entityIds": ["sensor.x"] * count, "compare": {"mode": "previous"} if compare else None}
             for step, range_key, preset, kind, count, compare in cases]
    seen = _tile([_bar(A), _line(C)], f"return {json.dumps(specs)}.map((s) => R.groupingOf(s));")
    expected = [chart_grouping({"chart_areas": {**areas, "bucket": step} if step else areas, "resolution_preset": preset}, kind, range_key, count, compare)
                for step, range_key, preset, kind, count, compare in cases]
    assert [None if value == "auto" else str(value) for value in seen] == expected and len(set(expected)) == 5


def test_the_tile_asks_for_the_step_and_draws_it() -> None:
    code = """const seen = []; Object.assign(ctx, {URLSearchParams, SeriesLoader: {load: ({ids, urls}) => { seen.push(urls.main(ids)); return new Promise(() => {}); }}});
      R.fetchChartData(spec); return seen;"""
    series = [_bar(A), _line(C)]
    assert "bucket=3600" in _tile(series, code, saved=_grouped(3600, a="a1", c="a2"))[0]
    assert "bucket" not in _tile(series, code, saved=_areas(a="a1", c="a2"))[0] and "bucket" not in _tile(series, code)[0]
    assert _tile(series, saved=_grouped(86400, a="a1", c="a2"))["notes"] == ["\u03a3 je 1 Tag"]
