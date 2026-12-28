"""Zeichnen mehrerer Bereiche auf der Chart-Seite (Roadmap 1.100, Paket 1.3).

Die gerenderte Seite läuft mit ihrem Skript in node und zeichnet mit dem echten ECharts (Rahmen aus test_period_jump.py)."""

from __future__ import annotations

import hashlib
import itertools
import json
import shutil
from datetime import datetime, timedelta

import pytest

from test_period_jump import TZ, _play, _points, _reply, _series

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

A, B, C, D = "sensor.area_a", "sensor.area_b", "sensor.area_c", "sensor.area_d"
START, END = datetime(2026, 12, 14, tzinfo=TZ), datetime(2026, 12, 21, tzinfo=TZ)
_number = itertools.count(1)
WEEK = {"range_key": "week", "period_anchor": "2026-12-16"}


@pytest.fixture()
def page(client, monkeypatch):
    """Speichert ein Chart, öffnet seine Seite mit der vorgegebenen Antwort und führt JavaScript darauf aus."""
    from app.main import index

    monkeypatch.setattr("app.main.TZ", TZ)
    for entity in (A, B, C, D):
        index.get_or_create_entity(entity, "sensor", "total_increasing", "kWh")

    def play(series: list[dict], *code: str, saved: dict | None = None, window: tuple = (START, END), **options) -> list:
        body = {"name": f"Bereiche {next(_number)}", "entity_ids": [s["entity_id"] for s in series], **WEEK,
                "entity_names": {A: "PV", B: "Haus <b>1</b>", C: "Außen", D: "Wind"}, **(saved or {})}
        response = client.post("/charts", json=body)
        assert response.status_code == 200, response.text
        log = _play(client, f"/charts/{response.json()['id']}", "chart_editor.js", "chartEditor", _reply(*window, series),
                    [["js", step] for step in code], "const CHART_ID", **options)
        return [entry[1] for entry in log if entry[0] == "js"]

    return play


def _bar(entity: str, base: float = 5, count: int = 7, **extra) -> dict:
    return _series(entity, "bar", _points(START, count, base=base), **extra)


def _line(entity: str, base: float = 20, unit: str = "°C", hours: int = 1, **extra) -> dict:
    return _series(entity, "line", _points(START, 168 // hours, timedelta(hours=hours), base), unit=unit, **extra)


# ---- Ohne Bereiche -------------------------------------------------------------------------------------------------

# Die Option eines neuen Zeichnens. Funktionen stehen mit dem darin, was sie liefern: Achsengrenzen, Beschriftungen, Tooltip.
_OPTION = r"""
  let option;
  const set = chart.setOption;
  chart.setOption = (o, ...rest) => { if (rest[0] === true) option = o; return set(o, ...rest); };
  page.render();
  chart.setOption = set;
  const call = (f, ...args) => { try { return f(...args); } catch (e) { return 'Fehler: ' + e.message; } };
  const rows = (s) => [0, 1, (s.data || []).length - 1].map((i) => s.data[i]).filter(Boolean);
  const times = [1, 3].map((day) => (page.windowStart + (day * 24 + 5) * 3600) * 1000);
  const tooltip = (f) => times.map((t) => call(f, option.series.map((s, seriesIndex) => ({s, seriesIndex}))
    .map(({s, seriesIndex}) => ({seriesIndex, seriesName: s.name, marker: '*', axisValue: t, data: (s.data || []).filter((r) => r[0] <= t).pop()})).filter((p) => p.data)));
  const plain = (value, path, owner) => {
    if (typeof value === 'function') {
      if (path === 'tooltip.formatter') return tooltip(value);
      if (/Axis(\.\d+)?\.(min|max)$/.test(path)) return [call(value, {min: 3, max: 9}), call(value, {min: -4, max: -2})];
      if (/^xAxis.*axisLabel\.formatter$/.test(path)) return times.map((t) => call(value, t));
      if (/axisLabel\.formatter$/.test(path)) return [0, 12.5, 7200].map((v) => call(value, v));
      if (/^series\.\d+\.label\.formatter$/.test(path)) return rows(option.series[path.split('.')[1]]).map((data) => call(value, {data}));
      if (/formatter$/.test(path)) return call(value);
      return 'Funktion';
    }
    if (Array.isArray(value)) return value.map((v, i) => plain(v, `${path}.${i}`));
    if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map((k) => [k, plain(value[k], path ? `${path}.${k}` : k)]));
    return typeof value === 'number' && !Number.isFinite(value) ? String(value) : value;
  };
  const main = page.series[0];
  return {option: plain(option, ''), height: chartEl.style.height || '', svg: chart.renderToSVGString()};
"""

_GROUPS = {"groups": [{"id": "g1", "name": "Quellen"}], "members": {A: "g1", B: "g1"}}
_COMPARE = {"compare_points": _points(START - timedelta(days=7), 7, base=3), "compare_window_start": (START - timedelta(days=7)).timestamp(),
            "compare_window_end": START.timestamp()}
_THRESHOLDS = {C: {"items": [{"value": 21.5, "color": "palette:2", "label": "Ziel", "band": True}, {"value": 20.5, "color": "palette:3"}], "curve": True}}

PLAIN = {
    "balken": ([_bar(A), _bar(B, 3)], {}),
    "gestapelt": ([_bar(A), _bar(B, 3)], {"stacked": True}),
    "eigene-stapel": ([_bar(A), _bar(B, 3), _bar(D, 1)], {"stacked": True, "stack_groups": _GROUPS}),
    "anteile": ([_bar(A), _bar(B, 3)], {"stacked": True, "normalize": True}),
    "anteile-mit-linie": ([_bar(A), _bar(B, 3), _line(C, unit="kWh")], {"stacked": True, "normalize": True}),
    "vergleich": ([_bar(A, **_COMPARE), _line(C, **_COMPARE)], {"compare_settings": {"compare": True, "mode": "previous"}, "show_values": True}),
    "gemischt": ([_line(C), _bar(A), _line(D, 40, "%", 2)], {"average_line": True, "area_fill": True, "thresholds": _THRESHOLDS}),
    "gleitend-dynamisch": ([_line(C), _line(D, 40, "°C", 2)],
                           {"average_line": True, "average_style": "rolling", "dynamic_y_axis": True, "series_style": {D: {"axis": "own"}}}),
    "vier-achsen": ([_line(C), _bar(A), _line(D, 40, "%", 2), _bar(B, 3, unit="W")], {"resolution_preset": "coarse"}),
    "voll": ([_bar(A), _bar(B, 3)], {"resolution_preset": "full"}),
    "voll-waagerecht": ([_bar(A), _bar(B, 3)], {"resolution_preset": "full", "horizontal": True, "show_values": True}),
}


# Vor dem Umbau auf Bereiche festgehalten. Ändert sich die Darstellung absichtlich, nennt der Fehlschlag den neuen Wert.
_BEFORE = {
    "balken": "3944bb967b29b76c", "gestapelt": "621eadcc1fd28037", "eigene-stapel": "2b886d7f85fc96a8", "anteile": "3c70201ce8bf1f3f",
    "anteile-mit-linie": "dea61aaa5afcf20c", "vergleich": "90def171a4a530fb", "gemischt": "4cddcee9d216980e", "gleitend-dynamisch": "fab1520d703f1cfb",
    "vier-achsen": "6d00c685a28e6a4a", "voll": "c384b1d2c00500c7", "voll-waagerecht": "aa7dd169cad8adba",
}


@pytest.mark.parametrize("name", PLAIN)
def test_a_chart_without_areas_draws_as_before(page, name) -> None:
    series, saved = PLAIN[name]
    out = page(series, _OPTION, saved=saved)[0]
    text = json.dumps(out["option"], ensure_ascii=False, sort_keys=True)
    assert "Fehler:" not in text and out["height"] == ""
    assert hashlib.sha256(text.encode()).hexdigest()[:16] == _BEFORE[name], text


# ---- Mehrere Bereiche ----------------------------------------------------------------------------------------------

def _areas(heights: str = "mm", titles: tuple = ("Heizkreis", "Energie", "Dritter"), **members: str) -> dict:
    names = {"a": A, "b": B, "c": C, "d": D}
    return {"chart_areas": {"areas": [{"id": f"a{i + 1}", "title": titles[i], "height": h} for i, h in enumerate(heights)],
                            "members": {names[k]: v for k, v in members.items()}}}


# Gezeichneter Zustand: Zeichenflächen, Achsen, Serien und die Pixel gleicher Zeitpunkte.
_DRAWN = r"""
  const o = chart.getOption(), model = chart.getModel(), all = (type) => model.queryComponents({mainType: type});
  const from = page.windowStart * 1000, to = page.periodEnd * 1000;
  return {
    height: chartEl.style.height, titles: (o.title || []).map((t) => t.text),
    grids: o.grid.map((g) => [g.left, g.right, g.top, g.height]),
    x: o.xAxis.map((a) => [a.gridIndex, a.min, a.max, a.axisLabel.show !== false]),
    y: o.yAxis.map((a, i) => ({grid: a.gridIndex, position: a.position, offset: a.offset, lines: a.splitLine.show,
      extent: all('yAxis')[i].axis.scale.getExtent(), labels: all('yAxis')[i].axis.getViewLabels().map((l) => l.formattedLabel)})),
    series: o.series.map((s) => ({name: s.name, type: s.type, x: s.xAxisIndex, y: s.yAxisIndex, data: s.data,
      average: s.markLine ? s.markLine.data.length : 0})),
    apart: Math.max(...Array.from({length: 51}, (_, i) => o.xAxis.map((_a, n) => chart.convertToPixel({xAxisIndex: n}, from + (to - from) * i / 50)))
      .map((xs) => Math.max(...xs) - Math.min(...xs))),
    zoom: page.zoomAvailable, hint: page.zoomHint,
  };
"""


def test_the_areas_share_one_time_axis(page) -> None:
    out = page([_line(C), _line(D, 40, "%", 2), _bar(A), _bar(B, 13000)], _DRAWN, saved=_areas("sml", c="a1", d="a2", a="a2", b="a3"))[0]
    assert out["titles"] == ["Heizkreis", "Energie", "Dritter"] and out["height"] == f"{75 * 6 + 34}px"
    assert out["apart"] < 0.5 and len({(left, right) for left, right, *_ in out["grids"]}) == 1
    assert [labelled for *_, labelled in out["x"]] == [False, False, True] and [grid for grid, *_ in out["x"]] == [0, 1, 2]
    assert len({(low, high) for _, low, high, _ in out["x"]}) == 1
    assert [(s["type"], s["x"], s["y"]) for s in out["series"]] == [("line", 0, 0), ("line", 1, 1), ("custom", 1, 2), ("custom", 2, 3)]
    # Seite und Gitterlinien zählen je Bereich.
    assert [(a["grid"], a["position"], a["offset"], a["lines"]) for a in out["y"]] == [
        (0, "left", 0, True), (1, "left", 0, True), (1, "right", 0, False), (2, "left", 0, True)]
    widest = max(len(label) for axis in out["y"] for label in axis["labels"] if axis["position"] == "left")
    assert out["grids"][0][0] == widest * 7 + 12, "Rand nach der gezeichneten Beschriftung"
    assert (out["zoom"], out["hint"]) == (False, "")


def test_a_small_area_keeps_a_readable_axis(page) -> None:
    for options in ({}, {"coarse": True}):  # coarse: matchMedia sagt überall ja, also auch „Handy“
        out = page([_line(C), _bar(A, 7.123)], _DRAWN, saved=_areas("ss", c="a1", a="a2"), **options)[0]
        height = out["grids"][0][3]
        assert height == (36 if options else 51)
        for axis in out["y"]:
            assert 2 <= len(axis["labels"]) and (len(axis["labels"]) - 1) * 14 <= height, axis["labels"]


def test_bars_cover_their_time_slice(page) -> None:
    rows = page([_bar(A), _line(C)], _DRAWN, saved=_areas(a="a1", c="a2"))[0]["series"][0]["data"]
    days = [(START + timedelta(days=i)).timestamp() * 1000 for i in range(8)]
    assert [row[:2] for row in rows] == [list(edge) for edge in zip(days, days[1:])]
    assert [row[2:5] for row in rows[:3]] == [[0, 5, 5], [0, 6, 6], [0, 7, 7]]


@pytest.mark.parametrize(("range_key", "preset", "starts", "end"), [
    ("year", "auto", [(2025, m, 1) for m in range(1, 13)], (2026, 1, 1)),
    ("month", "auto", [(2026, 10, d) for d in range(1, 32)], (2026, 11, 1)),  # 25. Oktober: 25 Stunden
    ("week", "medium", [(2026, 10, d) for d in range(19, 26)], (2026, 10, 26)),  # 6 Stunden sind feiner als der Tag des Servers
    ("month", "coarse", [(2026, 10, d) for d in (1, 8, 15, 22, 29)], (2026, 11, 5)),
    ("decade", "auto", [(y, 1, 1) for y in range(2010, 2020)], (2020, 1, 1)),
])
def test_the_width_of_a_bar_follows_the_calendar(page, range_key, preset, starts, end) -> None:
    edges = [datetime(*day, tzinfo=TZ).timestamp() * 1000 for day in [*starts, end]]
    first, last = datetime(*starts[0], tzinfo=TZ), datetime(*end, tzinfo=TZ)
    if (range_key, preset) == ("month", "coarse"):
        last = datetime(2026, 11, 1, tzinfo=TZ)
        points = _points(first, 31)
    else:
        points = [{"ts": ts / 1000, "value": 2} for ts in edges[:-1]]
    saved = {**_areas(a="a1", c="a2"), "range_key": range_key, "resolution_preset": preset, "period_anchor": str(datetime(*starts[1]).date())}
    series = [_series(A, "bar", points), _series(C, "line", points, unit="W")]
    rows = page(series, _DRAWN, saved=saved, window=(first, last), tz="Europe/Berlin")[0]["series"][0]["data"]
    assert [row[:2] for row in rows] == [list(edge) for edge in zip(edges, edges[1:])]


@pytest.mark.parametrize("groups", [{}, {"stack_groups": {"groups": [{"id": "g1", "name": "Q"}], "members": {A: "g1", B: "g1", C: "g1", D: "g1"}}}])
def test_the_same_stack_in_two_areas_is_not_added_up(page, groups) -> None:
    series = [_bar(A, 10), _bar(B, 20), _bar(C, 100), _bar(D, 200)]
    out = page(series, _DRAWN, saved={**_areas(a="a1", b="a1", c="a2", d="a2"), "stacked": True, **groups})[0]
    assert [s["data"][0][2:4] for s in out["series"]] == [[0, 10], [10, 30], [0, 100], [100, 300]]
    assert [axis["grid"] for axis in out["y"]] == [0, 1]
    assert out["y"][0]["extent"][0] == 0 and 34 <= out["y"][0]["extent"][1] <= 50 and out["y"][1]["extent"][1] >= 304


def test_a_series_hidden_in_the_legend_leaves_no_gap(page) -> None:
    # Dazu, wie viele Balken jeder Farbe wirklich gezeichnet sind.
    rows = """const svg = chart.renderToSVGString();
      return chart.getOption().series.slice(0, 2).map((s) => [...(s.data[0] || []).slice(2, 7), svg.split(`fill="${s.itemStyle.color}"`).length - 1]);"""
    log = page([_bar(A, 10), _bar(B, 20), _line(C)], rows, "page.toggleLegendItem('sensor.area_a', 'PV');", rows,
               "page.toggleLegendItem('sensor.area_a', 'PV');", "page.soloLegendItem('sensor.area_a');", rows, "page.render();", rows,
               saved={**_areas(a="a1", b="a1", c="a2"), "stacked": True, "series_colors": {A: "#d9a441", B: "#2e8b57"}})
    before, _, hidden, _, _, solo, _, again = log
    assert before == [[0, 10, 10, 0, 1, 7], [10, 30, 20, 0, 1, 7]]
    assert hidden == [[0], [0, 20, 20, 0, 1, 7]]
    assert solo == again == [[0, 10, 10, 0, 1, 7], [0]]


def test_negative_bars_hang_below_zero(page) -> None:
    points = [{"ts": p["ts"], "value": -3} for p in _points(START, 7)]
    out = page([_bar(A, 10), _series(B, "bar", points), _line(C)], _DRAWN, saved={**_areas(a="a1", b="a1", c="a2"), "stacked": True})[0]
    assert out["series"][1]["data"][0][2:4] == [0, -3] and out["y"][0]["extent"][0] <= -3


def test_helper_lines_belong_to_the_area_of_their_series(page) -> None:
    saved = {**_areas(c="a1", a="a2", d="a2"), "average_line": True, "thresholds": {**_THRESHOLDS, A: {"items": [{"value": 6}]}}}
    out = page([_line(C), _bar(A), _line(D, 40, "%", 2)], _DRAWN, saved=saved)[0]
    # Durchschnitt an allen, Schwellen nur an der Linie.
    assert [(s["x"], s["y"], s["average"]) for s in out["series"]] == [(0, 0, 3), (1, 1, 1), (1, 2, 1)]
    out = page([_line(C), _line(D, 40, "%", 2)], _DRAWN, saved={**saved, **_areas(c="a1", d="a2"), "average_style": "rolling"})[0]
    assert [(s["name"], s["x"], s["y"]) for s in out["series"]] == [
        ("Außen", 0, 0), ("Außen (Ø gleitend)", 0, 0), ("Wind", 1, 1), ("Wind (Ø gleitend)", 1, 1)]


def test_the_count_of_a_switch_stays_with_its_duration(page) -> None:
    count = _series(A + "#count", "line", _points(START, 7), unit="", base_entity_id=A, base_name="PV", source_type="switch")
    out = page([_line(C), _bar(A, aggregation_type="switch"), count], _DRAWN, saved={**_areas(c="a1", a="a2"), "entity_ids": [C, A]})[0]
    assert [s["x"] for s in out["series"]] == [0, 1, 1]


def test_an_empty_area_is_not_drawn(page) -> None:
    out = page([_line(C), _bar(A)], _DRAWN, saved={**_areas("mmm", c="a1", a="a3", b="a2"), "entity_ids": [C, A, B]})[0]
    assert out["titles"] == ["Heizkreis", "Dritter"] and out["height"] == "334px"


# Zeiger an einen Zeitpunkt (Stunden nach Beginn) in einem Bereich halten, der Text des Tooltips ohne Auszeichnung.
_TIP = r"""
  const at = (page.windowStart + %s * 3600) * 1000, area = %d;
  const x = chart.convertToPixel({xAxisIndex: area}, at), g = chart.getOption().grid[area];
  chart.dispatchAction({type: 'updateAxisPointer', currTrigger: 'mousemove', x, y: g.top + g.height / 2});
  const lines = chart.getModel().queryComponents({mainType: 'xAxis'}).map((a) => chart.convertToPixel({xAxisIndex: a.componentIndex}, a.axis.model.get(['axisPointer', 'value'])));
  const html = chart.getOption().tooltip[0].formatter([{seriesIndex: 0, axisValue: 0, data: [0, 1]}]);
  return {html, off: Math.max(...lines.map((l) => Math.abs(l - x))), text: html.replace(/<\/div>/g, '|').replace(/<[^>]*>/g, ' ').replace(/ +/g, ' ').split('|').map((l) => l.trim()).filter(Boolean)};
"""


@pytest.mark.parametrize("area", [0, 1])
@pytest.mark.parametrize("hour", [1, 47.5, 60, 71.9])  # auch kurz vor dem nächsten Balken
def test_the_tooltip_names_the_values_under_the_pointer_in_every_area(page, area, hour) -> None:
    out = page([_line(C), _bar(A), _bar(B, 3)], _TIP % (hour, area), saved=_areas(titles=("Heiz<i>kreis", ""), c="a1", a="a2", b="a2"))[0]
    day, value = int(hour // 24), 20 + int(hour) % 3
    assert out["off"] < 0.5, "Fadenkreuz am Zeiger, in jedem Bereich"
    assert "Heiz&lt;i&gt;kreis" in out["html"] and "<i>" not in out["html"]
    stamp = START + timedelta(hours=int(hour))
    assert out["text"] == [f"{stamp:%d.%m.%Y, %H:%M}", "Heiz&lt;i&gt;kreis", f"Außen {value},0 °C", f"PV {5 + day % 3},0 kWh", f"Haus &lt;b&gt;1&lt;/b&gt; {3 + day % 3},0 kWh"]


def test_the_tooltip_adds_up_a_stack_and_marks_an_old_value(page) -> None:
    saved = {**_areas(c="a1", a="a2", b="a2"), "stacked": True, "stack_groups": _GROUPS, "average_line": True, "average_style": "rolling"}
    out = page([_line(C), _bar(A), _bar(B, 3, 2)], _TIP % (30, 1), _TIP % (60, 1), saved=saved)
    assert out[0]["text"][-3:] == ["PV 6,0 kWh", "Haus &lt;b&gt;1&lt;/b&gt; 4,0 kWh", "Σ Quellen 10,0 kWh"]
    assert any(line.startswith("Außen (Ø gleitend)") for line in out[0]["text"])
    # Der zweite Balken endete nach 48 Stunden.
    assert any("Haus" in line and "vor " in line for line in out[1]["text"]) and not any("PV" in line and "vor " in line for line in out[1]["text"])


def test_an_open_tooltip_is_closed_before_drawing_again(page) -> None:
    spy = """const calls = [], send = chart.dispatchAction, set = chart.setOption;
      chart.dispatchAction = (a, ...r) => { calls.push(a.type); return send.call(chart, a, ...r); };
      chart.setOption = (o, ...r) => { if (r[0] === true) calls.push('neu'); return set.call(chart, o, ...r); };
      page.render(); chart.dispatchAction = send; chart.setOption = set; return calls;"""
    assert page([_line(C), _bar(A)], spy, saved=_areas(c="a1", a="a2"))[0] == ["hideTip", "neu"]
    assert page([_line(C), _bar(A)], spy)[0] == ["neu"]


@pytest.mark.parametrize("option", [
    {"compare_settings": {"compare": True, "mode": "previous"}}, {"stacked": True, "normalize": True}, {"resolution_preset": "full"}, {"chart_type": "donut"},
])
def test_an_option_that_does_not_fit_wins_over_the_areas(page, option) -> None:
    out = page([_bar(A, **_COMPARE), _bar(B, 3, **_COMPARE)], "return [(chart.getOption().grid || []).length, chart.getOption().series.map((s) => s.type), chartEl.style.height || ''];",
               saved={**_areas(a="a1", b="a2"), **option})[0]
    assert out[0] <= 1 and "custom" not in out[1] and out[2] == ""


def test_switches_stay_a_time_series_with_areas(page) -> None:
    from app.main import index

    for name in ("sensor.area_s", "sensor.area_t"):
        index.get_or_create_entity(name, "binary_sensor", None, None)
    series = [_series(name, "bar", _points(START, 7, base=3600), aggregation_type="switch", unit="") for name in ("sensor.area_s", "sensor.area_t")]
    state = "return [page.timeline, page.raw, chart.getOption().series.map((s) => s.type)];"
    plain = "page.render = () => {}; page.typeChosen = false; page.timeline = false; page.raw = false; page.load();"  # Zeitstrahl braucht eine echte Leinwand
    areas = {"chart_areas": {"areas": [{"id": "a1"}, {"id": "a2"}], "members": {"sensor.area_t": "a2"}}}
    assert page(series, state, saved=areas)[0] == [False, False, ["custom", "custom"]]
    assert page(series, plain, "return [page.timeline, page.raw];", saved={"chart_type": "bar"})[1] == [True, True]


def test_saving_keeps_the_areas(page) -> None:
    """Der Editor kann sie noch nicht bearbeiten, darf sie aber nicht löschen."""
    save = """const bodies = [], run = page.render.constructor;
      run('f', 'globalThis.fetch = f')(async (_u, init) => { bodies.push(JSON.parse(init.body)); return {ok: true, json: async () => ({})}; });
      page.save(); return bodies.map((b) => b.chart_areas);"""
    saved = _areas("sl", c="a2", a="a1")
    assert page([_line(C), _bar(A)], save, saved=saved) == [[{**saved["chart_areas"], "areas": [
        {"id": "a1", "title": "Heizkreis", "height": "s"}, {"id": "a2", "title": "Energie", "height": "l"}]}]]
    assert page([_line(C), _bar(A)], save) == [[{}]]


def test_a_click_does_nothing_yet(page) -> None:
    tap = """const h = chart.getZr().handler, e = {zrX: 500, zrY: 250, event: {button: 0, preventDefault() {}}, preventDefault() {}};
      h.mousedown(e); h.mouseup(e); h.click(e); return page.pick;"""
    assert page([_line(C), _bar(A)], tap, saved=_areas(c="a1", a="a2")) == [None]
