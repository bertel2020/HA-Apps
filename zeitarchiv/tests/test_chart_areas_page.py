"""Zeichnen und Zoomen mehrerer Bereiche auf der Chart-Seite (Roadmap 1.100, Pakete 1.3 und 1.4).

Die gerenderte Seite läuft mit ihrem Skript in node und zeichnet mit dem echten ECharts (Rahmen aus test_period_jump.py)."""

from __future__ import annotations

import hashlib
import itertools
import json
import shutil
from datetime import datetime, timedelta

import pytest

from test_period_jump import NOW, TZ, _play, _points, _reply, _series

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

    def play(series: list[dict], *code: str, saved: dict | None = None, window: tuple = (START, END), now: datetime = NOW, **options) -> list:
        body = {"name": f"Bereiche {next(_number)}", "entity_ids": [s["entity_id"] for s in series], **WEEK,
                "entity_names": {A: "PV", B: "Haus <b>1</b>", C: "Außen", D: "Wind"}, **(saved or {})}
        # Bereiche direkt gespeichert: Neben einer unverträglichen Option lehnt sie der Server ab, ein älteres oder
        # wiederhergestelltes Chart kann beides tragen.
        areas = body.pop("chart_areas", {})
        response = client.post("/charts", json=body)
        assert response.status_code == 200, response.text
        with index._lock, index._conn:
            index._conn.execute("UPDATE saved_charts SET chart_areas = ? WHERE id = ?", (json.dumps(areas), response.json()["id"]))
        log = _play(client, f"/charts/{response.json()['id']}", "chart_editor.js", "chartEditor", _reply(*window, series, now),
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


# Der Zoom ohne Bereiche: nur die erste Zeitachse, Aufziehen über brush.
def test_a_chart_without_areas_zooms_on_its_own_axis(page) -> None:
    code = "return [chart.getOption().dataZoom, !!chart.getModel().getComponent('brush'), chartEl.style.touchAction || '', chartEl.fire('wheel', {}), chartEl.fire('pointerdown', {pointerType: 'mouse', button: 0, shiftKey: true, clientX: 500, clientY: 200}), chartEl.fire('mousedown', {})];"
    (zoom,), brush, touch, *events = page([_line(C, hours=1)], code, saved={"dynamic_y_axis": True})[0]
    assert zoom["filterMode"] == "filter" and "xAxisIndex" not in zoom and zoom["preventDefaultMouseMove"] is False
    assert brush and touch == "pan-y" and events == [{"stopped": True}, {}, {}]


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
    # Kam nach dem Festhalten dazu, siehe test_a_finger_is_not_held_back_by_the_chart.
    [z.pop("preventDefaultMouseMove") for z in out["option"].get("dataZoom", [])]
    text = json.dumps(out["option"], ensure_ascii=False, sort_keys=True)
    assert "Fehler:" not in text and out["height"] == ""
    assert hashlib.sha256(text.encode()).hexdigest()[:16] == _BEFORE[name], text


# ---- Mehrere Bereiche ----------------------------------------------------------------------------------------------

def _areas(heights: str = "mm", titles: tuple = ("Heizkreis", "Energie", "Dritter"), **members: str) -> dict:
    names = {"a": A, "b": B, "c": C, "d": D}
    return {"chart_areas": {"areas": [{"id": f"a{i + 1}", "title": titles[i], "height": h} for i, h in enumerate(heights)],
                            "members": {names[k]: v for k, v in members.items()}}}


def _grouped(step, **members: str) -> dict:
    """Zwei Bereiche mit fester Gruppierung."""
    saved = _areas(**members)
    saved["chart_areas"]["bucket"] = step
    return saved


# Gezeichneter Zustand: Zeichenflächen, Achsen, Serien und die Pixel gleicher Zeitpunkte.
_DRAWN = r"""
  const o = chart.getOption(), model = chart.getModel(), all = (type) => model.queryComponents({mainType: type});
  const from = page.windowStart * 1000, to = page.periodEnd * 1000;
  return {
    height: chartEl.style.height, titles: o.title.slice(0, o.grid.length).map((t) => t.text), notes: o.title.slice(o.grid.length).map((t) => t.text),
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
    assert out["zoom"] and "zoomen" in out["hint"]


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
    ("month", "coarse", [(2026, 10, d) for d in range(1, 32)], (2026, 11, 1)),  # Wochen gibt es mit Bereichen nicht
    ("decade", "auto", [(y, 1, 1) for y in range(2010, 2020)], (2020, 1, 1)),
])
def test_the_width_of_a_bar_follows_the_calendar(page, range_key, preset, starts, end) -> None:
    edges = [datetime(*day, tzinfo=TZ).timestamp() * 1000 for day in [*starts, end]]
    first, last = datetime(*starts[0], tzinfo=TZ), datetime(*end, tzinfo=TZ)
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


# ---- Anteile (%) ---------------------------------------------------------------------------------------------------

SHARES = {"stacked": True, "normalize": True}


def test_shares_have_a_percent_axis_per_area(page) -> None:
    out = page([_bar(A, 10), _bar(B, 30), _line(C), _bar(D, 7)], _DRAWN, saved={**_areas("mmm", a="a1", b="a1", c="a2", d="a3"), **SHARES})[0]
    assert [s["data"][0][2:5] for s in out["series"][:2]] == [[0, 25, 10], [25, 100, 30]]
    for one, two in zip(out["series"][0]["data"], out["series"][1]["data"]):
        assert one[7] + two[7] == pytest.approx(100) and two[3] == pytest.approx(100)
    assert out["y"][0]["extent"] == [0, 100] and out["y"][0]["labels"][-1] == "100 %"
    # Ein einzelner Balken hat keine Anteile, sein Bereich bleibt absolut.
    assert out["y"][2]["extent"][1] < 20 and out["series"][3]["data"][0][3] == 7


def test_shares_of_negative_bars_reach_below_zero(page) -> None:
    down = _series(B, "bar", [{"ts": p["ts"], "value": -30} for p in _points(START, 7)])
    out = page([_bar(A, 10), down, _line(C)], _DRAWN, saved={**_areas(a="a1", b="a1", c="a2"), **SHARES})[0]
    assert [s["data"][0][2:4] for s in out["series"][:2]] == [[0, 25], [0, -75]] and out["y"][0]["extent"] == [-100, 100]


def test_the_percent_axis_stays_while_zoomed_and_shares_follow_the_legend(page) -> None:
    code = _ZOOM + """zoom(48, 72); const zoomed = extents()[0]; page.toggleLegendItem('sensor.area_a', 'PV');
      return [zoomed, extents()[0], chart.getOption().series.slice(0, 2).map((s) => (s.data[0] || []).slice(2, 4))];"""
    saved = {**_areas(a="a1", b="a1", c="a2"), **SHARES, "dynamic_y_axis": True}
    assert page([_bar(A, 10), _bar(B, 30), _line(C)], code, saved=saved)[0] == [[0, 100], [0, 100], [[], [0, 100]]]


def test_the_tooltip_names_share_and_value(page) -> None:
    saved = {**_areas(c="a1", a="a2", b="a2"), **SHARES, "stack_groups": _GROUPS}
    out = page([_line(C), _bar(A, 10), _bar(B, 30)], _TIP % (5, 1), saved=saved)[0]
    assert out["text"][-3:] == ["PV 25 % (10,0 kWh)", "Haus &lt;b&gt;1&lt;/b&gt; 75 % (30,0 kWh)", "Σ Quellen 40,0 kWh"]


def test_shares_beside_a_line_keep_the_height(page) -> None:
    out = page([_bar(A, 10), _bar(B, 30), _line(C, unit="kWh"), _line(D)], _DRAWN + "", _TIP % (5, 0), saved={**_areas(a="a1", b="a1", c="a1", d="a2"), **SHARES})
    assert [s["data"][0][2:4] for s in out[0]["series"][:2]] == [[0, 10], [10, 40]] and out[0]["y"][0]["extent"][1] >= 40
    assert [s["type"] for s in out[0]["series"]] == ["custom", "custom", "line", "line"], "keine Hilfsserie vom Typ bar"
    assert "PV 10,0 kWh (25 %)" in out[1]["text"]


# ---- Vergleichen ---------------------------------------------------------------------------------------------------

PREVIOUS = {"compare_settings": {"compare": True, "mode": "previous"}}
_WEEK = timedelta(days=7)
_COMPARE_LINE = {**_COMPARE, "compare_points": _points(START - _WEEK, 168, timedelta(hours=1), 10)}


def test_pale_bars_stand_beside_the_current_ones_and_lines_are_dashed(page) -> None:
    look = """return chart.getOption().series.map((s) => [s.type, s.xAxisIndex, s.yAxisIndex, s.lineStyle && s.lineStyle.type,
      s.type === 'custom' ? s.data[0].slice(2) : s.data.length, s.itemStyle.color]);"""
    out = page([_line(C, **_COMPARE_LINE), _bar(A, 5, **_COMPARE), _bar(B, 8)], look, saved={**_areas(c="a1", a="a2", b="a2"), **PREVIOUS})[0]
    assert [row[:3] for row in out] == [["line", 0, 0], ["line", 0, 0], ["custom", 1, 1], ["custom", 1, 1], ["custom", 1, 1]]
    assert out[0][3] != "dashed" and out[1][3] == "dashed"
    # [unten, oben, Wert, Platz, Plätze]: der Vergleich gleich hinter dem eigenen Balken.
    assert [row[4] for row in out[2:]] == [[0, 5, 5, 0, 3], [0, 3, 3, 1, 3], [0, 8, 8, 2, 3]]
    assert "0.5" in out[3][5] and out[3][5] != out[2][5]


@pytest.mark.parametrize(("shown", "before"), [((2026, 2), (2026, 1)), ((2026, 3), (2026, 2)), ((2026, 11), (2026, 10))])
def test_a_month_beside_a_longer_or_shorter_one(page, shown, before) -> None:
    """Der 5. steht neben dem 5., auch über die Zeitumstellung; überzählige Tage fallen weg, fehlende bleiben leer."""
    start, old = datetime(*shown, 1, tzinfo=TZ), datetime(*before, 1, tzinfo=TZ)
    end = datetime(shown[0], shown[1] + 1, 1, tzinfo=TZ)
    days, old_days = (end.date() - start.date()).days, (start.date() - old.date()).days
    extra = {"compare_points": [{**p, "value": i + 1} for i, p in enumerate(_points(old, old_days))], "compare_window_start": old.timestamp(), "compare_window_end": start.timestamp()}
    series = [_series(A, "bar", _points(start, days), **extra), _series(C, "line", _points(start, days), unit="°C", **extra)]
    out = page(series, _DRAWN, saved={**_areas(a="a1", c="a2"), **PREVIOUS, "range_key": "month", "period_anchor": f"{start:%Y-%m}-10"}, window=(start, end), tz="Europe/Berlin")[0]
    own, compare, _line_own, line = [s["data"] for s in out["series"]]
    both = min(days, old_days)
    assert len(own) == days and len(compare) == both and [r[4] for r in compare] == list(range(1, both + 1))
    assert [r[:2] for r in compare] == [r[:2] for r in own[:both]]
    assert line[both - 1][0] == own[both - 1][0] and line[-1][0] <= end.timestamp() * 1000
    assert out["y"][0]["extent"][1] <= 35


def test_the_compare_stack_has_its_own_place_and_shares(page) -> None:
    series = [_bar(A, 10, **_COMPARE), _bar(B, 30, **{**_COMPARE, "compare_points": _points(START - _WEEK, 7, base=9)}), _line(C)]
    saved = {**_areas(a="a1", b="a1", c="a2"), **PREVIOUS, "stacked": True}
    rows = lambda out: [s["data"][0][2:7] for s in out["series"][:4]]  # noqa: E731
    assert rows(page(series, _DRAWN, saved=saved)[0]) == [[0, 10, 10, 0, 2], [0, 3, 3, 1, 2], [10, 40, 30, 0, 2], [3, 12, 9, 1, 2]]
    assert rows(page(series, _DRAWN, saved={**saved, "normalize": True})[0]) == [[0, 25, 10, 0, 2], [0, 25, 3, 1, 2], [25, 100, 30, 0, 2], [25, 100, 9, 1, 2]]


def test_a_hidden_series_takes_its_comparison_along(page) -> None:
    rows = "return chart.getOption().series.map((s) => (s.data[0] || []).slice(4, 7));"
    log = page([_bar(A, 5, **_COMPARE), _bar(B, 8, **_COMPARE), _line(C)], rows, "page.toggleLegendItem('sensor.area_a', 'PV');", rows, saved={**_areas(a="a1", b="a1", c="a2"), **PREVIOUS})
    assert log[0][:4] == [[5, 0, 4], [3, 1, 4], [8, 2, 4], [3, 3, 4]] and log[2][:4] == [[], [], [8, 0, 2], [3, 1, 2]]


@pytest.mark.parametrize("hour", [30, 47.5])
def test_the_tooltip_names_the_day_of_the_compared_value(page, hour) -> None:
    out = page([_line(C, **_COMPARE_LINE), _bar(A, 5, **_COMPARE)], _TIP % (hour, 1), saved={**_areas(c="a1", a="a2"), **PREVIOUS})[0]["text"]
    now, before = START + timedelta(hours=int(hour)), START - _WEEK + timedelta(hours=int(hour))
    assert out[0] == f"{now:%d.%m.%Y, %H:%M}"
    names = [line for line in out if "Vorperiode" in line]
    assert len(names) == 2 and f"{before:%d.%m.%Y, %H:%M}" in names[0] and f"{before:%d.%m.%Y}" in names[1] and "4,0 kWh" in names[1]
    assert [line.split(" ")[0] for line in out[1:]] == ["Heizkreis", "Außen", "Außen", "Energie", "PV", "PV"]


def test_the_comparison_finds_its_series_also_when_two_share_a_name(page) -> None:
    saved = {**_areas(a="a1", b="a2"), **PREVIOUS, "entity_names": {A: "X", B: "X"}}
    out = page([_bar(A, 5, **_COMPARE), _bar(B, 9, **_COMPARE)], _TIP % (50, 1), saved=saved)[0]["text"]
    assert ["Vorperiode" in line for line in out if line.startswith("X")] == [False, True, False, True], out


def test_after_now_the_tooltip_names_only_the_comparison(page) -> None:
    now = START + timedelta(days=3, hours=5)
    out = page([_line(C, **_COMPARE_LINE), _bar(A, 5, 4, **_COMPARE)], _TIP % (24 * 5 + 2, 1), _TIP % (24 * 3 + 2, 1), saved={**_areas(c="a1", a="a2"), **PREVIOUS}, now=now)
    later, today = (entry["text"] for entry in out)
    assert later[0].startswith(f"{START + timedelta(days=5):%d.%m.%Y}") and all("Vorperiode" in line for line in later if "kWh" in line or "°C" in line)
    assert sum("kWh" in line for line in today) == 2


def test_the_scales_follow_the_comparison_while_zoomed(page) -> None:
    high = {**_COMPARE, "compare_points": _points(START - _WEEK, 7, base=300)}
    code = _ZOOM + "zoom(48, 72); const on = extents()[0][1]; page.toggleLegendItem('sensor.area_a', 'PV'); return [on, extents()[0][1], apart()];"
    on, off, apart = page([_bar(A, 5, **high), _bar(B, 3), _series(C, "line", _points(START, 168 * 12, timedelta(minutes=5)), unit="W")], code, saved={**_areas(a="a1", b="a1", c="a2"), **PREVIOUS, "dynamic_y_axis": True})[0]
    assert on >= 302 and off <= 10 and apart < 0.5


def test_comparing_with_areas_uses_automatic_steps_and_keeps_the_chosen_one(page) -> None:
    code = """const seen = [[page.groupingActive, page.grouping]]; page.load = () => {};
      page.setCompareMode('previous'); seen.push([page.groupingActive, page.grouping, page.addAreaLocked]);
      page.resolutionPreset = 'coarse'; page.disableCompare(); seen.push([page.groupingActive, page.grouping, page.resolutionPreset]); return seen;"""
    assert page([_bar(A, **_COMPARE), _line(C)], code, saved=_grouped(3600, a="a1", c="a2"))[0] == [[True, 3600], [False, "auto", False], [True, 3600, "auto"]]


def test_a_running_sum_from_before_does_not_come_back_with_areas(page) -> None:
    """Laufsumme und Soll sind mit Bereichen ausgeblendet; ein Wechsel auf „Jahr“ machte das Chart sonst wieder ungeteilt."""
    saved = {**_areas(a="a1", c="a2"), "compare_settings": {"compare": True, "mode": "previous", "cumsum": True, "target": C}}
    code = """page.load = () => {}; const seen = [page.areaBlockedText]; page.applyRange('year');
      return [...seen, page.compareCumsum, page.compareSollEntityId, page.yearsCompareActive, page.drawnAreas().length];"""
    assert page([_bar(A, **_COMPARE), _line(C)], code, saved=saved)[0] == ["", False, "", False, 2]
    assert page([_bar(A, **_COMPARE), _line(C)], "page.load = () => {}; page.applyRange('year'); return page.compareCumsum;",
                saved={"compare_settings": saved["compare_settings"]}) == [True]


# ---- Zahlen und Schwellen an Balken --------------------------------------------------------------------------------

VALUES = {"show_values": True}
# Gezeichnete Beschriftungen je Balkenserie.
_NUMBERS = """const texts = () => chart.getModel().getSeries().filter((s) => s.subType === 'custom').map((s) => { const d = s.getData();
    return Array.from({length: d.count()}, (_, i) => { const el = d.getItemGraphicEl(i); if (!el) return null;
      const texts = el.childrenRef ? el.childrenRef().slice(1).map((t) => t.style.text) : []; return texts.length > 1 ? texts : texts[0] || ''; }); });
"""


def test_show_values_writes_the_numbers_on_the_bars(page) -> None:
    out = page([_bar(A, 5), _bar(B, 0), _line(C)], _NUMBERS + "return texts();", saved={**_areas(a="a1", b="a1", c="a2"), **VALUES})[0]
    assert out[0] == ["5,0", "6,0", "7,0", "5,0", "6,0", "7,0", "5,0"] and out[1][:3] == [None, "1,0", "2,0"], "0 ohne Balken und Zahl"


def test_numbers_too_wide_for_their_bars_are_left_out_together(page) -> None:
    days = _series(A, "bar", _points(START, 168, timedelta(hours=1), 12345))
    saved = {**_grouped(3600, a="a1", c="a2"), **VALUES}
    code = _NUMBERS + _ZOOM + "const seen = [new Set(texts()[0]).size]; zoom(24, 30); seen.push(texts()[0].filter(Boolean).length); page.resetZoom(); seen.push(texts()[0].filter(Boolean).length); return seen;"
    assert page([days, _series(C, "line", _points(START, 168 * 12, timedelta(minutes=5)), unit="W")], code, saved=saved)[0] == [1, 6, 0]


def test_numbers_of_a_stack_and_its_shares(page) -> None:
    series, base = [_bar(A, 10), _bar(B, 30), _line(C)], {**_areas("ll", a="a1", b="a1", c="a2"), "stacked": True}
    code = _NUMBERS + "return texts().map((s) => s[0]);"
    assert page(series, code, saved={**base, **VALUES})[0] == ["10,0", "30,0"]
    assert page(series, code, saved={**base, **VALUES, "normalize": True})[0] == ["25 %", "75 %"]
    assert page(series, code, saved={**base, "normalize": True})[0] == ["", ""]
    # Neben einer Linie derselben Achse bleibt die Höhe, die Anteile stehen im Segment und die Summe darüber.
    mixed = [_bar(A, 10), _bar(B, 30), _line(C, 20, "kWh"), _line(D)]
    assert page(mixed, code, saved={**_areas("ll", a="a1", b="a1", c="a1", d="a2"), "stacked": True, "normalize": True})[0] == ["25 %", ["75 %", "40,0"]]


def test_the_compared_bars_carry_their_numbers_too(page) -> None:
    out = page([_bar(A, 5, **_COMPARE), _line(C)], _NUMBERS + "return texts().map((s) => s[0]);", saved={**_areas(a="a1", c="a2"), **PREVIOUS, **VALUES})[0]
    assert out == ["5,0", "3,0"]


def test_numbers_find_room_above_the_highest_bar(page) -> None:
    code = """const d = chart.getModel().getSeriesByIndex(0).getData(), top = chart.getOption().grid[0].top;
      return Array.from({length: 7}, (_, i) => { const [bar, text] = d.getItemGraphicEl(i).childrenRef(); return [text.y < bar.shape.y, text.y - 10 >= top]; });"""
    assert page([_bar(A, 18), _line(C)], code, saved={**_areas("ss", a="a1", c="a2"), **VALUES})[0] == [[True, True]] * 7


@pytest.mark.parametrize("items", [[{"value": 6}], [{"value": 5.5, "color": "palette:2"}, {"value": 6.5, "color": "palette:3"}]])
def test_bars_can_be_coloured_by_thresholds_also_by_a_single_one(page, items) -> None:
    """Der Wert steht bei den eigenen Balken an Stelle 4. Dass der ganze Balken die Farbe nimmt, prüft die Kachel (test_chart_areas_tile.py)."""
    look = "const o = chart.getOption(); chart.renderToSVGString(); return [o.series[0].markLine.data.length, o.visualMap.map((v) => v.dimension)];"
    saved = {**_areas(a="a1", c="a2"), "thresholds": {A: {"items": items, "curve": True, "above": "palette:4"}}}
    assert page([_bar(A, 5), _line(C)], look, saved=saved)[0] == [len(items), [4]]


# ---- Fläche je Serie -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("areas", [{}, _areas(c="a1", d="a2")])
@pytest.mark.parametrize("fill", [True, False])
def test_an_area_is_filled_whatever_the_switch_says_and_asks_for_a_line(page, areas, fill) -> None:
    look = "return [chart.getOption().series.map((s) => (s.areaStyle || {}).opacity ?? null), page.kindsParam(page.selectedEntityIds), page.kindValue('sensor.area_c')];"
    saved = {**areas, **PREVIOUS, "area_fill": fill, "series_style": {C: {"kind": "area"}, D: {"kind": "line"}}}
    series = [_line(C, **_COMPARE_LINE), _line(D, 40, "%", 2)]
    # Kräftiger als die dezente Füllung des ganzen Charts, sonst wäre neben ihr kein Unterschied zu sehen.
    assert page(series, look, saved=saved)[0] == [[0.2, 0.1, 0.08 if fill else None], f"{C}:line,{D}:line", "area"]


def test_the_kind_of_a_series_can_be_set_to_area(page) -> None:
    code = "page.load = () => {}; const seen = []; for (const k of ['area', 'x', 'line', 'auto']) { page.setSeriesKind('sensor.area_c', k); seen.push(page.kindValue('sensor.area_c')); } return seen;"
    assert page([_line(C), _bar(A)], code) == [["area", "auto", "line", "auto"]]


def test_helper_lines_belong_to_the_area_of_their_series(page) -> None:
    saved = {**_areas(c="a1", a="a2", d="a2"), "average_line": True, "thresholds": {**_THRESHOLDS, A: {"items": [{"value": 6}]}}}
    out = page([_line(C), _bar(A), _line(D, 40, "%", 2)], _DRAWN, saved=saved)[0]
    # Durchschnitt an allen, dazu die Schwellen.
    assert [(s["x"], s["y"], s["average"]) for s in out["series"]] == [(0, 0, 3), (1, 1, 2), (1, 2, 1)]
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
    {"compare_settings": {"compare": True, "mode": "previous", "cumsum": True}, "range_key": "year"}, {"resolution_preset": "full"}, {"chart_type": "donut"},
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


# ---- Zoom ----------------------------------------------------------------------------------------------------------

HOUR = 3600
DYNAMIC = {"dynamic_y_axis": True}


def _values(entity: str, kind: str, values: list, hours: float, **extra) -> dict:
    points = [{"ts": START.timestamp() + i * hours * HOUR, "value": v} for i, v in enumerate(values)]
    return _series(entity, kind, points, **extra)


def _mixed() -> list[dict]:
    """Linie mit einer Spitze am ersten Tag, Balken mit dem höchsten am letzten Tag."""
    return [_values(C, "line", [900 if i == 5 else 20 + i % 3 for i in range(168)], 1, unit="°C"), _values(A, "bar", [5, 6, 7, 5, 6, 7, 400], 24)]


# Hilfen für die Schritte unten. zoom: Stunden nach Beginn; wheel: wie Strg + Rad, ECharts setzt den Ausschnitt selbst.
_ZOOM = r"""
  const all = (type) => chart.getModel().queryComponents({mainType: type});
  const ms = (hour) => (page.windowStart + hour * 3600) * 1000;
  const zoom = (from, to) => page.zoomAreas({start: ms(from), end: ms(to)});
  const wheel = (from, to) => chart.dispatchAction({type: 'dataZoom', startValue: ms(from), endValue: ms(to)});
  const extents = () => all('yAxis').map((a) => a.axis.scale.getExtent());
  const margins = () => chart.getOption().grid.map((g) => [g.left, g.right]);
  const hours = () => page.zoomRange && [page.zoomRange.start, page.zoomRange.end].map((t) => (t / 1000 - page.windowStart) / 3600);
  // Gleiche Zeit = gleiches Pixel, auf den Achsen und an den Kanten der gezeichneten Balken.
  const apart = () => {
    const [from, to] = all('xAxis')[0].axis.scale.getExtent();
    return Math.max(...Array.from({length: 51}, (_, i) => all('xAxis').map((_a, n) => chart.convertToPixel({xAxisIndex: n}, from + (to - from) * i / 50)))
      .map((xs) => Math.max(...xs) - Math.min(...xs)));
  };
"""


@pytest.mark.parametrize("step", ["zoom", "wheel"])
def test_the_zoom_moves_every_area(page, step) -> None:
    code = _ZOOM + f"""
      const seen = [], look = () => seen.push([all('xAxis').map((a) => a.axis.scale.getExtent()), apart(), hours()]);
      for (const [from, to] of [[24, 48], [30, 31], [100, 168], [0, 60]]) {{ {step}(from, to); look(); }}
      page.resetZoom(); look();
      return {{seen, zoom: chart.getOption().dataZoom[0], full: [ms(0), ms(168) - 1000]}};"""
    out = page([_line(C), _bar(A), _line(D, 13000, "W", 2)], code, saved=_areas("sml", c="a1", a="a2", d="a3"))[0]
    for extents, apart, _ in out["seen"]:
        assert len(extents) == 3 and all(e == extents[0] for e in extents) and apart < 0.5
    assert [pytest.approx(hours) for _, _, hours in out["seen"][:2]] == [[24, 48], [30, 31]]
    assert out["seen"][-1][0][0] == out["full"] and out["seen"][-1][2] is None
    assert out["zoom"]["xAxisIndex"] == [0, 1, 2] and out["zoom"]["filterMode"] == "none"


@pytest.mark.parametrize("step", ["zoom", "wheel"])
def test_the_y_axes_follow_the_zoom_when_dynamic(page, step) -> None:
    code = _ZOOM + f"const before = extents(); {step}(48, 72); const zoomed = extents(); {step}(150, 160); const late = extents(); page.resetZoom(); return [before, zoomed, late, extents()];"
    before, zoomed, late, after = page(_mixed(), code, saved={**_areas(c="a1", a="a2"), **DYNAMIC})[0]
    assert before[0][1] >= 900 and before[1][1] >= 400
    assert 18 <= zoomed[0][0] <= 20 and 22 <= zoomed[0][1] <= 24
    assert zoomed[1][0] == 0 and 7 <= zoomed[1][1] <= 10, "Balken behalten die Null"
    assert late[1][0] == 0 and late[1][1] >= 400
    assert after == before


def test_a_fixed_y_axis_does_not_move(page) -> None:
    code = _ZOOM + "const before = extents(); zoom(48, 72); return [before, extents()];"
    before, zoomed = page(_mixed(), code, saved={**_areas(c="a1", a="a2"), "dynamic_y_axis": False})[0]
    assert before == zoomed


def test_negative_bars_follow_downwards_and_keep_the_zero(page) -> None:
    bars = _values(A, "bar", [-3, -4, -3, -4, -3, -4, -500], 24)
    low, high = page([_line(C), bars], _ZOOM + "zoom(24, 72); return extents()[1];", saved={**_areas(c="a1", a="a2"), **DYNAMIC})[0]
    assert -8 <= low <= -4 and high == 0


def test_an_axis_without_values_in_the_window_keeps_its_scale(page) -> None:
    code = _ZOOM + "const before = extents(); zoom(120, 144); return [before, extents()];"
    before, zoomed = page([_line(C), _bar(A, count=3)], code, saved={**_areas(c="a1", a="a2"), **DYNAMIC})[0]
    assert zoomed[1] == before[1]


def test_window_and_scales_are_one_drawing_pass(page) -> None:
    code = _ZOOM + """
      zoom(48, 72);
      const calls = [], set = chart.setOption;
      chart.setOption = (o, ...rest) => { calls.push(Object.keys(o).sort()); return set.call(chart, o, ...rest); };
      zoom(50, 74); const own = calls.splice(0); page.resetZoom(); const reset = calls.splice(0)[0]; chart.setOption = set;
      return [own, reset];"""
    keys = ["animationDurationUpdate", "dataZoom", "xAxis", "yAxis"]
    assert page(_mixed(), code, saved={**_areas(c="a1", a="a2"), **DYNAMIC})[0] == [[keys], keys]


def test_the_margins_only_grow_while_zoomed(page) -> None:
    # Voll: „14.000,0 °C“; ab dem zweiten Tag kurze Zahlen, ganz am Ende wieder lange.
    line = _values(C, "line", [14000 if i < 5 else 1234567 if i > 160 else 20 + i % 3 for i in range(168)], 1, unit="°C")
    code = _ZOOM + "const seen = [margins()]; for (const w of [[48, 72], [150, 168], [48, 72]]) { zoom(...w); seen.push(margins()); } page.resetZoom(); return [...seen, margins()];"
    full, short, long, again, reset = page([line, _bar(A)], code, saved={**_areas(c="a1", a="a2"), **DYNAMIC})[0]
    assert short == full and long == again == reset == full
    line = _values(C, "line", [20 + i % 3 + (0.5 if 48 <= i < 50 else 0) for i in range(168)], 1, unit="°C", decimals=3)
    full, zoomed, other, reset = page([line, _bar(A)], _ZOOM + "const seen = [margins()]; zoom(48, 48.5); seen.push(margins()); zoom(100, 124); seen.push(margins()); page.resetZoom(); return [...seen, margins()];",
                                      saved={**_areas(c="a1", a="a2"), **DYNAMIC})[0]
    assert zoomed[0][0] >= full[0][0] and other == zoomed and reset == full
    for grids in (full, zoomed, other, reset):
        assert grids[0] == grids[1]


def test_only_the_lowest_axis_is_labelled_and_names_the_hour(page) -> None:
    code = _ZOOM + "zoom(30, 40); return all('xAxis').map((a) => [a.option.axisLabel.show, a.axis.getViewLabels().map((l) => l.formattedLabel)]);"
    top, low = page([_line(C), _bar(A)], code, saved=_areas(c="a1", a="a2"))[0]
    assert top[0] is False and low[0] is True and low[1] and all(":" in label for label in low[1])


def test_a_hidden_series_no_longer_counts_while_zoomed(page) -> None:
    series = [_line(C), _line(D, 500), _bar(A, 10), _bar(B, 300)]
    saved = {**_areas(c="a1", d="a1", a="a2", b="a2"), **DYNAMIC}
    out = page(series, _ZOOM + "zoom(48, 72); page.toggleLegendItem('sensor.area_d', 'Wind'); page.toggleLegendItem('sensor.area_b', 'Haus <b>1</b>'); return [extents(), !!page.zoomRange];", saved=saved)[0]
    assert out[0][0][1] <= 24 and out[0][1][1] <= 20 and out[1]


# Mit der Maus ziehen: von Stunde zu Stunde, begonnen im Bereich `area`.
_DRAG = _ZOOM + r"""
  const x = (hour) => chart.convertToPixel({xAxisIndex: 0}, ms(hour)), rect = (i) => all('grid')[i].coordinateSystem.getRect();
  const drag = (from, to, area, extra = {}, end = 'pointerup') => {
    const y = rect(area).y + 10, base = {pointerId: 1, pointerType: 'mouse', button: 0, shiftKey: true, clientY: y, ...extra};
    const a = x(from), b = x(to);  // vorab: Verschieben ändert die Achse
    chartEl.fire('pointerdown', {...base, clientX: a});
    const down = chartEl.fire('mousedown', {});
    const moves = [chartEl.fire('pointermove', {...base, clientX: (a + b) / 2}), chartEl.fire('pointermove', {...base, clientX: b}), chartEl.fire('mousemove', {})];
    const box = {...(chartEl.overlay || {style: {}}).style};
    chartEl.fire(end, {...base, clientX: b});
    return {down, moves, box, after: chartEl.overlay && chartEl.overlay.style.display};
  };
"""


@pytest.mark.parametrize("area", [0, 1, 2])
@pytest.mark.parametrize(("start", "end"), [(30, 60), (60, 30)])
def test_a_rectangle_over_all_areas_picks_the_window(page, area, start, end) -> None:
    code = _DRAG + f"""
      const px = [x(30), x(60)], top = rect(0).y, bottom = rect(2).y + rect(2).height;
      const first = drag({start}, {end}, {area}), range = hours();
      drag(40, 45, {area});  // noch einmal, im Ausschnitt
      return {{first, range, px, top, bottom, again: hours(), brush: !!chart.getModel().getComponent('brush')}};"""
    out = page([_line(C), _bar(A), _line(D, 13000, "W", 2)], code, saved=_areas("sml", c="a1", a="a2", d="a3"))[0]
    assert out["range"] == pytest.approx([30, 60], abs=0.01) and out["again"] == pytest.approx([40, 45], abs=0.01)
    box = {key: float(out["first"]["box"][key][:-2]) for key in ("left", "width", "top", "height")}
    assert (box["left"], box["left"] + box["width"]) == pytest.approx(tuple(out["px"]))
    assert (box["top"], box["top"] + box["height"]) == pytest.approx((out["top"], out["bottom"]))
    assert out["first"]["down"] == {"prevented": True} and out["first"]["moves"] == [{"stopped": True}] * 3
    assert out["first"]["after"] == "none" and out["brush"] is False


def test_a_rectangle_beyond_the_edge_ends_at_the_edge(page) -> None:
    out = page([_line(C), _bar(A)], _DRAG + "drag(150, 400, 1); return hours();", saved=_areas(c="a1", a="a2"))[0]
    assert out == pytest.approx([150, 168], abs=0.01)


@pytest.mark.parametrize("step", [
    "drag(30, 60, 0, {shiftKey: false})", "drag(30, 60, 0, {pointerType: 'touch'})", "drag(30, 60, 0, {button: 2})", "drag(30, 30.2, 0)",
    "drag(30, 60, 0, {}, 'pointercancel')", "drag(30, 60, 0, {clientY: 2})",
])
def test_other_gestures_do_not_zoom(page, step) -> None:
    assert page([_line(C), _bar(A)], _DRAG + f"{step}; return hours();", saved=_areas(c="a1", a="a2")) == [None]


def test_wheel_and_swipe_belong_to_the_page(page) -> None:
    code = "return [chartEl.fire('wheel', {}), chartEl.fire('wheel', {ctrlKey: true}), chartEl.style.touchAction, chart.getOption().dataZoom[0].preventDefaultMouseMove, chart.getOption().dataZoom[0].zoomOnMouseWheel];"
    leave = "page.chartAreas = {}; page.render(); return [chartEl.fire('wheel', {}), chartEl.style.touchAction];"
    out = page([_line(C), _bar(A)], code, leave, saved=_areas(c="a1", a="a2"))
    assert out == [[{"stopped": True}, {}, "pan-y", False, "ctrl"], [{"stopped": True}, "pan-y"]]
    # Nichts zu vergrößern: das Chart lässt alles, wie es ist.
    assert page([_bar(A), _bar(B)], "return [page.zoomAvailable, chart.getOption().dataZoom, chartEl.fire('wheel', {}), chartEl.style.touchAction];",
                saved=_grouped(86400, a="a1", b="a2")) == [[False, [], {}, ""]]


@pytest.mark.parametrize("saved", [{}, _areas(c="a1", a="a2")])
def test_a_finger_is_not_held_back_by_the_chart(page, saved) -> None:
    # ECharts selbst: Ein gezogener Finger (Mausereignisse ohne Taste) darf die Seite nicht anhalten.
    code = """
      const h = chart.getZr().handler, y = chart.getModel().getComponent('grid', 0).coordinateSystem.getRect().y + 10; let held = 0;
      const at = (dy) => ({zrX: 500, zrY: y + dy, preventDefault() { held += 1; }, stopPropagation() {}});
      h.mousedown(at(0)); h.mousemove(at(20)); h.mousemove(at(40)); h.mouseup(at(40));
      return [page.zoomAvailable, held, page.zoomRange];"""
    assert page([_line(C), _bar(A)], code, saved=saved) == [[True, 0, None]]


# ---- Zoom-Knöpfe und Verschieben ohne Taste ------------------------------------------------------------------------

def test_the_buttons_zoom_every_area_and_back(page) -> None:
    code = _ZOOM + """
      const seen = [], look = () => seen.push([hours(), all('xAxis').map((a) => a.axis.scale.getExtent()), apart(), page.canZoomIn]);
      page.zoomBy(0.5); look(); page.zoomBy(0.5); look(); page.zoomBy(2); look(); page.zoomBy(2); look();
      for (let i = 0; i < 12; i++) page.zoomBy(0.5); look(); page.resetZoom(); look();
      return seen;"""
    half, quarter, wider, full, tightest, reset = page([_line(C), _bar(A), _line(D, 13000, "W", 2)], code, saved=_areas("sml", c="a1", a="a2", d="a3"))[0]
    assert half[0] == pytest.approx([42, 126], abs=0.01) and quarter[0] == pytest.approx([63, 105], abs=0.01) and wider[0] == pytest.approx(half[0])
    assert full[0] is None and reset[0] is None and tightest[0][1] - tightest[0][0] == pytest.approx(1 / 6)
    assert [step[3] for step in (half, tightest, reset)] == [True, False, True]
    for _, extents, apart, _ in (half, quarter, wider, full, tightest, reset):
        assert len(extents) == 3 and all(extent == extents[0] for extent in extents) and apart < 0.5


@pytest.mark.parametrize(("series", "saved"), [([_line(C)], {}), ([_line(C), _bar(A)], {"dynamic_y_axis": True})])
def test_the_buttons_work_without_areas(page, series, saved) -> None:
    code = _ZOOM + "const seen = []; for (const by of [0.5, 0.5, 2, 2]) { page.zoomBy(by); seen.push(hours()); } page.zoomBy(0.5); page.resetZoom(); return [...seen, hours()];"
    half, quarter, wider, full, reset = page(series, code, saved=saved)[0]
    assert half == pytest.approx([42, 126], abs=0.1) and quarter == pytest.approx([63, 105], abs=0.1) and wider == pytest.approx(half, abs=0.1)
    assert full is None and reset is None


# Ziehen ohne Taste nach links um `by` Stunden, Zoom vorher auf den dritten und vierten Tag.
_PAN = _DRAG + "zoom(48, 96); const spans = () => all('xAxis').map((a) => a.axis.scale.getExtent()[0]); "


@pytest.mark.parametrize("area", [0, 1])
def test_dragging_without_a_key_moves_the_window_in_every_area(page, area) -> None:
    code = _PAN + f"const out = drag(80, 68, {area}, {{shiftKey: false}}); return {{out, hours: hours(), starts: spans(), overlay: !!chartEl.overlay}};"
    out = page([_line(C), _bar(A)], code, saved=_areas(c="a1", a="a2"))[0]
    assert out["hours"] == pytest.approx([60, 108], abs=0.01) and out["starts"][0] == out["starts"][1]
    # Beide Ereignisfamilien bleiben ECharts vorenthalten, sonst liefe der Tooltip mit.
    assert out["out"]["moves"] == [{"stopped": True}] * 3 and out["out"]["down"] == {"prevented": True} and out["overlay"] is False


def test_a_dragged_window_stops_at_the_edge(page) -> None:
    code = _PAN + "drag(50, 900, 0, {shiftKey: false}); const first = hours(); zoom(48, 96); drag(90, -900, 0, {shiftKey: false}); return [first, hours()];"
    first, last = page([_line(C), _bar(A)], code, saved=_areas(c="a1", a="a2"))[0]
    assert first == pytest.approx([0, 48], abs=0.01) and last == pytest.approx([120, 168], abs=0.01)


@pytest.mark.parametrize("step", [
    "drag(80, 68, 0, {shiftKey: false, pointerType: 'touch'})", "drag(80, 68, 0, {shiftKey: false, pointerType: 'pen'})",
    "drag(80, 68, 0, {shiftKey: false, button: 2})", "drag(80, 68, 0, {shiftKey: false, ctrlKey: true})", "drag(80, 68, 0, {shiftKey: false, clientY: 2})",
])
def test_only_the_mouse_alone_moves_the_window(page, step) -> None:
    out = page([_line(C), _bar(A)], _PAN + f"const out = {step}; return [hours(), out.moves];", saved=_areas(c="a1", a="a2"))[0]
    assert out[0] == pytest.approx([48, 96]) and out[1] == [{}, {}, {}]


def test_nothing_moves_without_a_zoom_or_without_areas(page) -> None:
    code = _DRAG + "const out = drag(80, 68, 0, {shiftKey: false}); return [hours(), out.moves, out.down];"
    assert page([_line(C), _bar(A)], code, saved=_areas(c="a1", a="a2")) == [[None, [{}, {}, {}], {}]]
    code = _DRAG + "page.zoomBy(0.5); const before = hours(), out = drag(80, 68, 0, {shiftKey: false}); return [before, hours(), out.moves, out.down];"
    before, after, moves, down = page([_line(C), _line(D, 40)], code)[0]
    assert before == after and moves == [{}, {}, {}] and down == {}


def test_less_than_four_pixels_is_still_a_click(page) -> None:
    code = _PAN + """
      const p = {pointerId: 1, pointerType: 'mouse', button: 0, clientY: rect(0).y + 10}, from = x(72), seen = [];
      chartEl.fire('pointerdown', {...p, clientX: from});
      for (const dx of [3, 5, 2]) seen.push([chartEl.fire('pointermove', {...p, clientX: from + dx}).stopped || false, hours()[0] < 48]);
      chartEl.fire('pointerup', {...p, clientX: from + 2});
      return seen;"""
    # Einmal über der Schwelle folgt der Ausschnitt dem Zeiger auch wieder zurück.
    assert page([_line(C), _bar(A)], code, saved=_areas(c="a1", a="a2")) == [[[False, False], [True, True], [True, True]]]


def test_shift_pulls_up_a_window_instead_of_moving(page) -> None:
    out = page([_line(C), _bar(A)], _PAN + "drag(60, 72, 0); return hours();", saved=_areas(c="a1", a="a2"))[0]
    assert out == pytest.approx([60, 72], abs=0.01)


def test_the_hint_names_the_buttons_and_dragging_where_they_work(page) -> None:
    code = "const seen = [page.zoomHint]; page.editing = true; seen.push(page.zoomHint); page.editing = false; page.popup = true; return [...seen, page.zoomHint];"
    for saved, moves in ((_areas(c="a1", a="a2"), True), ({}, False)):
        view, editing, popup = page([_line(C), _bar(A)], code, saved=saved)[0]
        assert "− und +" not in view and "− und +" in editing and editing == popup
        assert all("mit Strg und Mausrad zoomen" in hint and ("mit der Maus verschieben" in hint) is moves for hint in (view, editing))


# Antwort des Servers auf das Nachladen: Rohwerte alle 10 Minuten im angefragten Fenster, einer davon eine Spitze; mit
# bucket Abschnitte, die zusammen den Tageswert ergeben (5, 6, 7, …).
_REFINE = _ZOOM + r"""
  globalThis.asked = [];
  page.render.constructor('f', 'globalThis.fetch = f')(async (to) => {
    const q = Object.fromEntries(new URL(to, 'http://x').searchParams); asked.push(q);
    if (q.bucket) {
      const step = Number(q.bucket), rows = []; for (let ts = Number(q.from_ts); ts < Number(q.to_ts); ts += step) rows.push({ts, value: (5 + Math.floor((ts - page.windowStart) / 86400)) * step / 86400});
      return {ok: true, json: async () => ({series: q.entity_ids.split(',').map((entity_id) => ({entity_id, points: rows}))})};
    }
    const points = []; for (let ts = Math.ceil(q.from_ts / 600) * 600; ts < Number(q.to_ts); ts += 600) points.push({ts, value: ts === page.windowStart + 51 * 3600 ? 77 : 21});
    return {ok: true, json: async () => ({series: q.entity_ids.split(',').map((entity_id) => ({entity_id, points}))})};
  });
  zoom(48, 54); page._refine.run(); return extents();
"""


def test_lines_load_finer_values_and_the_scale_follows(page) -> None:
    look = _ZOOM + "const o = chart.getOption(); return {asked: globalThis.asked.length, ids: globalThis.asked.filter((q) => q.raw).map((q) => q.entity_ids).join(), state: page.refineState, y: extents(), line: o.series[0].data.length, bars: o.series[1].data.length, range: hours()};"
    out = page([_line(C), _bar(A)], _REFINE, look, _ZOOM + "page.resetZoom(); page._refine.run();", look, saved={**_areas(c="a1", a="a2"), **DYNAMIC})
    before, fine, _, coarse = out
    assert before[0][1] <= 24
    assert (fine["asked"], fine["ids"], fine["state"]) == (2, C, "raw")
    assert fine["line"] > 200 and fine["y"][0][1] >= 77 and fine["range"] == pytest.approx([48, 54])
    assert coarse["line"] == 169 and coarse["state"] == "" and coarse["y"][0][1] <= 24


def test_the_tooltip_names_the_finer_value(page) -> None:
    out = page([_line(C), _bar(A)], _REFINE, _TIP % (51.05, 1), saved=_areas(c="a1", a="a2"))[1]
    assert any("77,0 °C" in line for line in out["text"]) and any(line.startswith("PV 0,3 kWh") for line in out["text"]) and out["off"] < 0.5


# ---- Balken im Ausschnitt ------------------------------------------------------------------------------------------

_BARS = _ZOOM + """const o = chart.getOption(), n = o.grid.length, sum = (rows) => rows.reduce((s, r) => s + r[4], 0);
  return {state: page.refineBarState, hint: page.zoomHint, notes: o.title.slice(n).map((t) => t.text), y: extents().map((e) => e[1]), asked: (globalThis.asked || []).map((q) => [q.bucket, q.entity_ids]),
    bars: o.series.filter((s) => s.type === 'custom').map((s) => [s.data.length, Math.round(sum(s.data) * 1e6) / 1e6, s.data.every((r, i) => !i || r[0] === s.data[i - 1][1])]), range: hours()};"""


def test_bars_become_finer_in_the_section_and_coarse_again(page) -> None:
    fine, coarse = page([_bar(A), _bar(B, 5)], _REFINE, _BARS, _ZOOM + "page.resetZoom(); page._refine.run();", _BARS,
                        saved={**_areas(a="a1", b="a2"), **DYNAMIC})[1::2]
    # Stunde 48 bis 54 samt Rand berührt zwei Tage: nur sie werden ersetzt, die Summe bleibt, nichts überlappt.
    assert fine["state"] == "bars" and len(fine["asked"]) == 1 and fine["asked"][0][1] == f"{A},{B}"
    step = int(fine["asked"][0][0])
    assert step < 86400 and fine["bars"] == [[5 + 2 * 86400 // step, 41, True]] * 2 and fine["range"] == pytest.approx([48, 54])
    assert "ein Balken je" in fine["hint"] and fine["notes"][0] == fine["notes"][1] != "Σ je 1 Tag" and fine["y"][0] < 1
    assert coarse["bars"] == [[7, 41, True]] * 2 and coarse["state"] == "" and coarse["notes"] == ["Σ je 1 Tag"] * 2 and coarse["y"][0] >= 7


# Achse und Durchschnittslinie im Ausschnitt; top: höchster sichtbarer Balken der ersten Serie.
_FINE = _ZOOM + """const o = chart.getOption(), r = page.zoomRange || {start: -Infinity, end: Infinity};
  return {state: page.refineBarState, y: extents(), top: Math.max(...o.series.find((s) => s.type === 'custom').data.filter((b) => b[1] > r.start && b[0] < r.end).map((b) => b[3])),
    mark: o.series.map((s) => (s.markLine ? s.markLine.data.map((d) => d.yAxis) : null)), label: o.series.map((s) => (s.markLine && s.markLine.label && s.markLine.label.formatter ? s.markLine.label.formatter() : null)),
    outside: page.thresholdOutside, drawn: chart.renderToSVGString().match(/Ø [0-9,]+ kWh/g)};"""
_BACK = _ZOOM + "page.resetZoom(); page._refine.run();"


def test_finer_bars_fill_a_fixed_axis_too(page) -> None:
    """Die Achse der Tagesbalken machte Stundenbalken fast unsichtbar. Eine Achse nur mit Linien bleibt fest."""
    saved = {**_areas("mmm", a="a1", b="a2", c="a3"), "dynamic_y_axis": False}
    series = [_bar(A), _bar(B, 5), _line(C, 100)]
    before, _, fine, _, moved, _, back = page(series, _FINE, _REFINE, _FINE, _ZOOM + "zoom(120, 126); page._refine.run();", _FINE, _BACK, _FINE, saved=saved)
    for look in (fine, moved):
        assert look["state"] == "bars" and look["y"][0][0] == 0 and look["top"] <= look["y"][0][1] <= 2 * look["top"]
        assert look["y"][2] == before["y"][2]
    assert back["y"] == before["y"] and back["top"] == before["top"]


def test_a_fixed_axis_stays_when_its_finer_bars_are_hidden(page) -> None:
    saved = {**_areas(a="a1", c="a1", b="a2"), "dynamic_y_axis": False}
    code = "page.toggleLegendItem('sensor.area_a', 'PV');"
    before, _, _, hidden = page([_bar(A), _line(C, 100, unit="kWh"), _bar(B)], _FINE, _REFINE, code, _ZOOM + "return extents();", saved=saved)
    assert hidden[0] == before["y"][0]


@pytest.mark.parametrize("dynamic", [True, False])
def test_the_average_line_follows_the_finer_bars_and_comes_back(page, dynamic) -> None:
    saved = {**_areas(a="a1", c="a2"), "average_line": True, "dynamic_y_axis": dynamic, "thresholds": {A: {"items": [{"value": 6}]}}}
    before, _, fine, _, back = page([_bar(A), _line(C)], _FINE, _REFINE, _FINE, _BACK, _FINE, saved=saved)
    assert before["mark"][0] == [pytest.approx(41 / 7), 6] and before["label"][0] == "Ø 5,9 kWh"
    # Alle sichtbaren feinen Balken sind gleich hoch, ihr Durchschnitt ist ihre Höhe. Die Schwelle bleibt.
    assert fine["state"] == "bars" and fine["mark"][0] == [pytest.approx(fine["top"]), 6] and fine["label"][0] == "Ø 0,3 kWh"
    assert [look["drawn"] for look in (before, fine, back)] == [["Ø 5,9 kWh"], ["Ø 0,3 kWh"], ["Ø 5,9 kWh"]]
    assert fine["mark"][1] == before["mark"][1], "Linien behalten ihren Durchschnitt"
    assert (back["mark"], back["label"]) == (before["mark"], before["label"])


def test_thresholds_beyond_the_axis_of_finer_bars_are_named(page) -> None:
    saved = {**_areas(a="a1", c="a2"), "dynamic_y_axis": False, "thresholds": {A: {"items": [{"value": 6}]}}}
    before, _, fine, _, back = page([_bar(A), _line(C)], _FINE, _REFINE, _FINE, _BACK, _FINE, saved=saved)
    assert fine["outside"] != before["outside"] == back["outside"]


def test_few_day_bars_have_the_zoom_buttons_and_a_fixed_step_never_changes(page) -> None:
    look = "return [page.zoomAvailable, page.refineAvailable];"
    assert page([_bar(A), _bar(B)], look, saved=_areas(a="a1", b="a2")) == [[True, True]]
    assert page([_bar(A), _bar(B)], look, saved=_grouped(86400, a="a1", b="a2")) == [[False, False]]
    out = page([_line(C), _bar(A)], _REFINE, _BARS, saved=_grouped(86400, c="a1", a="a2"))[1]
    assert out["asked"] == [] and out["bars"] == [[7, 41, True]] and out["state"] == "" and out["notes"] == ["", "Σ je 1 Tag"]


# ---- Feste Gruppierung ---------------------------------------------------------------------------------------------

# Merkt sich die Abfragen ab hier; die Antwort bleibt dieselbe.
_ASK = """globalThis.urls = [];
  page.render.constructor('f', 'const old = globalThis.fetch; globalThis.fetch = (to, init) => { f(to); return old(to, init); };')((to) => { if (to.includes('query-multi')) urls.push(Object.fromEntries(new URL(to, 'http://x').searchParams)); });
"""
_GROUPING = "return {step: page.grouping, notice: page.groupingNotice, hint: page.groupingHint, raw: page.raw, preset: page.resolutionPreset, label: page.groupingButtonLabel, asked: (globalThis.urls || []).map((q) => [q.bucket, q.raw === 'true'])};"


def test_choosing_a_step_loads_it_and_automatic_leaves_it_out(page) -> None:
    out = page([_line(C), _bar(A)], _ASK + "page.setGrouping(900);", _GROUPING, "page.setGrouping('auto');", _GROUPING, saved=_areas(c="a1", a="a2"))
    assert (out[1]["step"], out[1]["label"], out[1]["asked"]) == (900, "Gruppierung: 15 min", [["900", False]])
    assert out[3]["step"] == "auto" and out[3]["asked"][1:] == [[None, False]]


def test_raw_values_say_what_the_bars_show(page) -> None:
    out = page([_line(C), _bar(A)], _GROUPING, saved=_grouped("raw", c="a1", a="a2"))[0]
    assert out["step"] == "raw" and "1 min" in out["hint"]
    assert page([_line(C), _line(D)], _GROUPING, saved=_grouped("raw", c="a1", d="a2"))[0]["hint"] == ""


def test_too_fine_steps_are_locked_with_a_reason(page) -> None:
    rows = "return page.groupingRows.map((r) => [r.step, r.locked, r.note]);"
    week = page([_line(C), _bar(A)], rows, saved=_areas(c="a1", a="a2"))[0]
    assert [row[0] for row in week] == ["auto", "raw", 60, 300, 900, 3600, 86400] and not any(row[1] for row in week)
    year = page([_line(C), _bar(A)], "page.range = 'year'; page.setGrouping(60); return [page.grouping, page.groupingRows.map((r) => [r.step, r.locked, r.note])];",
                saved=_areas(c="a1", a="a2"))[0]
    assert year[0] == "auto" and [row[0] for row in year[1] if row[1]] == ["raw", 60, 300]
    assert "8 Tage" in year[1][1][2] and "ein Jahr" in year[1][2][2] and "50.000" in year[1][2][2]


def test_a_longer_period_falls_back_to_automatic_and_says_so(page) -> None:
    out = page([_line(C), _bar(A)], _ASK + "page.range = 'month'; page.load();", _GROUPING, "page.range = 'week'; page.load();", _GROUPING,
               saved=_grouped("raw", c="a1", a="a2"))
    assert out[1]["step"] == "auto" and "einen Monat" in out[1]["notice"] and out[1]["asked"] == [[None, False]]
    assert out[3]["step"] == "auto", "beim Zurückwechseln bleibt es bei Automatisch"


@pytest.mark.parametrize(("saved", "step"), [({"raw": True}, "raw"), ({"resolution_preset": "coarse"}, 86400), ({"resolution_preset": "medium"}, "auto")])
def test_raw_values_and_resolution_become_the_grouping(page, saved, step) -> None:
    out = page([_line(C), _line(D)], _GROUPING, saved={**_areas(c="a1", d="a2"), **saved})[0]
    assert (out["step"], out["raw"], out["preset"]) == (step, False, "auto")


def test_a_chart_without_areas_knows_no_grouping(page) -> None:
    out = page([_line(C), _bar(A)], _ASK + "page.load();", "return [page.groupingActive, urls.map((q) => q.bucket || null)];", saved={"raw": True})
    assert out[1] == [False, [None]]


def test_the_menu_replaces_resolution_and_raw_values(client) -> None:
    from _paths import TEMPLATES

    html = (TEMPLATES / "chart_editor.html").read_text(encoding="utf-8")
    assert html.count("!groupingActive") == 2
    menu = html.split('class="menu-wrap grouping-menu"')[1].split("_zoom_buttons.html")[0]
    assert 'x-show="groupingActive"' in menu and ":disabled=\"row.locked\"" in menu and 'x-text="row.note"' in menu


def test_turning_the_phone_keeps_the_window(page) -> None:
    code = _ZOOM + "zoom(48, 72); page.render.constructor('window.matchMedia = () => ({matches: true})')(); page.resizeChart(); return [hours(), chartEl.style.height, apart(), extents()];"
    hours, height, apart, extents = page(_mixed(), code, saved={**_areas(c="a1", a="a2"), **DYNAMIC})[0]
    assert hours == pytest.approx([48, 72]) and height == "274px" and apart < 0.5 and extents[0][1] <= 24


def test_a_bar_that_begins_before_the_window_belongs_to_the_whole_view(page) -> None:
    """Rollierend beginnt der erste Balken vor dem Fenster. Ab dem Fensterbeginn gezeigt ist das schon ein Ausschnitt."""
    early = _values(A, "bar", [5] * 8, 24)
    for point in early["points"]:
        point["ts"] -= 12 * HOUR
    out = page([_line(C), early], _ZOOM + "zoom(0, 168); const cut = hours(); page.resetZoom(); return [cut, hours(), (all('xAxis')[1].axis.scale.getExtent()[0] - ms(0)) / 3600000];",
               saved=_areas(c="a1", a="a2"))[0]
    assert out[0] and out[0][0] == 0 and out[1:] == [None, -24]


# ---- Editor --------------------------------------------------------------------------------------------------------

# Was der Editor zeigt und was gezeichnet ist.
_EDITOR = r"""
  const o = chart.getOption();
  return {cards: page.areaCards.map((a) => [a.id, page.areaName(a.id), a.height, a.members]), value: page.areaValue('sensor.area_a'),
    grids: o.grid.length, titles: (o.title || []).slice(0, o.grid.length).map((x) => x.text).filter(Boolean), types: o.series.map((s) => s.type), at: o.series.map((s) => s.xAxisIndex || 0),
    height: chartEl.style.height || '', locked: page.addAreaLocked};
"""
_SAVE = """const bodies = [], run = page.render.constructor;
  run('f', 'globalThis.fetch = f')(async (_u, init) => { bodies.push(JSON.parse(init.body)); return {ok: true, json: async () => ({})}; });
  page.save(); globalThis.sent = bodies[0].chart_areas;"""
_SAVED = "return [globalThis.sent, page.chartAreas];"


def test_the_first_new_area_creates_two_and_does_not_change_the_view(page) -> None:
    svg = "return chart.renderToSVGString().replace(/(zr\\d+-)?(cls-|c)\\d+/g, '');"
    before, plain, _, after, drawn = page([_line(C), _bar(A)], _EDITOR, "page.render();" + svg, "page.addArea();", _EDITOR, "page.render();" + svg)
    assert before["cards"] == [] and before["value"] == ""
    assert after["cards"] == [["a1", "Bereich 1", "m", [C, A]], ["a2", "Bereich 2", "m", []]] and after["value"] == "a1"
    assert (after["grids"], after["titles"], after["types"], after["height"]) == (before["grids"], [], ["line", "bar"], "")
    assert drawn == plain


def test_assigning_a_series_divides_the_chart_and_back(page) -> None:
    _, _, split, _, back = page([_line(C), _bar(A), _bar(B, 3)], "page.addArea();", f"page.setArea('{A}', 'a2');", _EDITOR, f"page.setArea('{A}', 'a1');", _EDITOR)
    assert [card[3] for card in split["cards"]] == [[C, B], [A]] and split["value"] == "a2"
    assert (split["grids"], split["titles"], split["at"]) == (2, ["Bereich 1", "Bereich 2"], [0, 1, 0]) and split["types"] == ["line", "custom", "custom"]
    assert split["height"] == "334px"
    assert (back["grids"], back["titles"], back["types"], back["height"]) == (1, [], ["line", "bar", "bar"], "")


def test_an_empty_area_waits_in_the_editor(page) -> None:
    _, out = page([_line(C), _bar(A)], "page.addArea();", _EDITOR, saved=_areas(c="a1", a="a2"))
    assert [card[1] for card in out["cards"]] == ["Heizkreis", "Energie", "Bereich 3"] and out["titles"] == ["Heizkreis", "Energie"]


def test_title_and_height_are_drawn_at_once(page) -> None:
    code = "page.changeArea('a1', {title: 'Neu ' + 'x'.repeat(80)}); page.changeArea('a2', {height: 'l'}); page.changeArea('a2', {title: ''});"
    _, out = page([_line(C), _bar(A)], code, _EDITOR, saved=_areas(c="a1", a="a2"))
    assert out["titles"] == ["Neu " + "x" * 56] and out["height"] == f"{75 * 5 + 34}px"
    assert out["cards"][1][1:3] == ["Bereich 2", "l"], "ohne Titel nennt das Auswahlfeld die Nummer"


def test_dissolving_and_reordering(page) -> None:
    saved = _areas("sml", c="a1", a="a2", d="a3")
    series = [_line(C), _bar(A), _line(D, 40, "%", 2)]
    _, moved, _, first, _, none = page(series, "page.moveArea('a1', 1);", _EDITOR, "page.dissolveArea('a2');", _EDITOR, "page.dissolveArea('a3');", _EDITOR, saved=saved)
    assert moved["titles"] == ["Energie", "Heizkreis", "Dritter"] and moved["at"] == [1, 0, 2]
    assert [card[3] for card in first["cards"]] == [[C, A], [D]], "Serien des ersten rutschen in den nächsten"
    assert none["cards"] == [] and (none["grids"], none["height"]) == (1, "") and none["types"] == ["line", "bar", "line"]


def test_a_new_area_does_not_repeat_a_name_and_the_ninth_is_locked(page) -> None:
    _, some, _, eight = page([_line(C), _bar(A)], "page.addArea(); page.addArea(); page.dissolveArea('a1'); page.addArea();", _EDITOR,
                             "for (let i = 0; i < 9; i++) page.addArea();", _EDITOR)
    assert [card[1] for card in some["cards"]] == ["Bereich 2", "Bereich 3", "Bereich 4"] and some["locked"] is False
    assert len(eight["cards"]) == 8 and eight["locked"] is True


@pytest.mark.parametrize(("option", "locked"), [
    ({}, False), ({"stacked": True}, False), ({"stacked": True, "normalize": True}, False), ({"resolution_preset": "full"}, True),
    ({"chart_type": "donut"}, True), ({"compare_settings": {"compare": True, "mode": "previous"}}, False), ({"show_values": True}, False),
    ({"thresholds": {A: {"items": [{"value": 6}]}}}, False),
])
def test_an_option_that_does_not_fit_locks_the_button(page, option, locked) -> None:
    assert page([_bar(A, **_COMPARE), _bar(B, 3, **_COMPARE)], "page.addArea(); return [page.addAreaLocked, page.areaCards.length];",
                saved=option) == [[locked, 0 if locked else 2]]


def test_dropping_a_row_on_a_card_assigns_and_keeps_the_order(page) -> None:
    code = f"""
      const event = {{preventDefault() {{}}}};
      page.areaDragOver(event, 'a2'); const idle = page.areaOver;
      page.draggingEntityId = '{C}'; page.dragOrderSnapshot = ['{C}', '{A}']; page.selectedEntityIds = ['{A}', '{C}'];
      page.areaDragOver(event, 'a2'); const over = page.areaOver; page.areaDrop(event, 'a2');
      return [idle, over, page.areaOver, [...page.selectedEntityIds], page.areaCards.map((a) => a.members)];"""
    assert page([_line(C), _bar(A)], code, saved=_areas(c="a1", a="a2")) == [[None, "a2", None, [C, A], [[], [C, A]]]]


def test_an_own_axis_needs_the_same_unit_in_the_same_area(page) -> None:
    ask = f"return ['{C}', '{D}', '{A}'].map((id) => page.canOwnAxis(id));"
    series = [_line(C), _line(D, 40), _bar(A)]
    log = page(series, ask, "page.addArea();", ask, f"page.setArea('{D}', 'a2');", ask, f"page.setSeriesAxis('{D}', true);", ask)
    assert [log[0], log[2], log[4]] == [[True, True, False], [True, True, False], [False, False, False]]
    assert log[6] == [False, True, False], "eine gewählte eigene Achse bleibt abwählbar"


def test_saving_sends_only_areas_with_series(page) -> None:
    series = [_line(C), _bar(A)]
    sent, kept = page(series, "page.addArea();", f"page.setArea('{A}', 'a3');", _SAVE, _SAVED, saved=_areas(c="a1", a="a2"))[3]
    assert sent == kept == {"areas": [{"id": "a1", "title": "Heizkreis", "height": "m"}, {"id": "a3", "title": "Bereich 3", "height": "m"}],
                            "members": {C: "a1", A: "a3"}}
    assert page(series, "page.addArea();", _SAVE, _SAVED)[2] == [{}, {}]


def test_a_hidden_series_keeps_its_area(page) -> None:
    """Ausgeblendet wird sie nicht geladen, das Chart bleibt aber geteilt und ihr Bereich gespeichert."""
    code = f"page.hiddenEntityIds = ['{A}']; page.series = page.series.filter((s) => s.entity_id !== '{A}'); page.render();"
    _, out, _, (sent, _kept) = page([_line(C), _bar(A)], code, _EDITOR, _SAVE, _SAVED, saved=_areas(c="a1", a="a2"))
    assert out["titles"] == ["Heizkreis"] and out["grids"] == 1 and [card[3] for card in out["cards"]] == [[C], [A]]
    assert sent["members"] == {C: "a1", A: "a2"} and len(sent["areas"]) == 2


def test_switches_are_loaded_again_when_the_chart_is_divided_or_whole(page) -> None:
    from app.main import index

    for name in ("sensor.area_s", "sensor.area_t"):
        index.get_or_create_entity(name, "binary_sensor", None, None)
    series = [_series(name, "bar", _points(START, 7, base=3600), aggregation_type="switch", unit="") for name in ("sensor.area_s", "sensor.area_t")]
    code = """const calls = []; page.load = () => calls.push('load'); page.render = () => calls.push('render');
      page.addArea(); page.setArea('sensor.area_t', 'a2'); page.changeArea('a2', {height: 'l'}); page.dissolveArea('a2'); return calls;"""
    assert page(series, code, saved={"chart_type": "bar"}) == [["render", "load", "render", "load"]]
    assert page([_line(C), _bar(A)], code.replace("sensor.area_t", A)) == [["render"] * 4]


def test_the_page_offers_cards_and_a_field_per_series(client) -> None:
    html = client.get("/charts/new").text
    assert 'x-for="area in areaCards"' in html and "+ Bereich" in html and "Entitäten hierher ziehen" in html
    assert 'class="entity-name-stack entity-name-area"' in html and '@change="setArea(id, $event.target.value)"' in html


# ---- Gesperrte Optionen --------------------------------------------------------------------------------------------

_LOCKS = """return {button: page.addAreaLocked, text: page.areaBlockedText,
  on: {compare: page.compare, horizontal: page.horizontal, preset: page.resolutionPreset, donut: page.donut,
       timeline: page.timeline}};"""
_ALL_ON = """page.setLongterm(); page.setHorizontal(true);
  page.setDisplayMode('donut'); page.setDisplayMode('timeline');"""
_OFF = {"compare": False, "horizontal": False, "preset": "auto", "donut": False, "timeline": False}


@pytest.mark.parametrize("areas", ["page.addArea();", f"page.addArea(); page.setArea('{A}', 'a2');"])
def test_with_areas_the_options_cannot_be_switched_on(page, areas) -> None:
    """Es zählen die angelegten Bereiche, auch solange der zweite noch leer ist."""
    _, _, out = page([_bar(A), _bar(B, 3)], areas, _ALL_ON, _LOCKS, saved={"stacked": True})
    assert out == {"button": False, "text": "", "on": _OFF}


def test_without_areas_the_same_options_work(page) -> None:
    look = "return [page.normalize, page.showValues, page.thresholdItems('sensor.area_a').length];"
    assert page([_bar(A), _bar(B, 3)], "page.setNormalize(true); page.setShowValues(true); page.addThreshold('sensor.area_a');" + look,
                "page.setHorizontal(true); return [page.horizontal, page.resolutionPreset];", saved={"stacked": True}) == [[True, True, 1], [True, "full"]]


@pytest.mark.parametrize(("option", "off", "name"), [
    ({"compare_settings": {"compare": True, "mode": "previous", "cumsum": True}, "range_key": "year"}, "page.disableCompare();", "Vorjahr mit Laufsumme oder Soll"),
    ({"resolution_preset": "full"}, "page.resolutionPreset = 'auto'; page.onResolutionChange();", "Auflösung „Woche“"),
    ({"resolution_preset": "full", "horizontal": True}, "page.setHorizontal(false);", "Horizontal, Auflösung „Woche“"),
    ({"chart_type": "donut"}, "page.setDisplayMode('timeseries');", "Donut"),
])
def test_the_button_names_the_option_and_is_free_without_it(page, option, off, name) -> None:
    """Auch neben schon gespeicherten Bereichen: Ausschalten geht immer."""
    for areas in ({}, _areas(a="a1", b="a2")):
        before, _, after = page([_bar(A, **_COMPARE), _bar(B, 3, **_COMPARE)], _LOCKS, off, _LOCKS, saved={**areas, **option})
        assert (before["button"], before["text"]) == (True, f"Nicht zusammen mit mehreren Bereichen: {name}. Zuerst ausschalten.")
        assert (after["button"], after["text"]) == (False, "")


def test_shares_can_be_switched_on_with_areas(page) -> None:
    code = "page.addArea(); page.setNormalize(true); return [page.normalize, page.addAreaLocked];"
    assert page([_bar(A), _bar(B, 3)], code, saved={"stacked": True}) == [[True, False]]


def test_numbers_and_thresholds_can_be_switched_on_with_areas(page) -> None:
    code = f"page.setShowValues(true); page.addThreshold('{C}'); page.addThreshold('{A}'); return [page.showValues, page.thresholdItems('{C}').length, page.thresholdItems('{A}').length, page.addAreaLocked];"
    assert page([_line(C), _bar(A)], code, saved=_areas(c="a1", a="a2")) == [[True, 1, 1, False]]


def test_a_full_set_of_areas_needs_no_reason(page) -> None:
    assert page([_line(C), _bar(A)], "for (let i = 0; i < 9; i++) page.addArea(); return [page.addAreaLocked, page.areaBlockedText];") == [[True, ""]]


def test_switches_can_be_divided_after_leaving_the_timeline(page) -> None:
    from app.main import index

    for name in ("sensor.area_s", "sensor.area_t"):
        index.get_or_create_entity(name, "binary_sensor", None, None)
    series = [_series(name, "bar", _points(START, 7, base=3600), aggregation_type="switch", unit="") for name in ("sensor.area_s", "sensor.area_t")]
    code = """page.render = () => {}; page.load = () => {}; page.timeline = true; const seen = [page.addAreaLocked, page.areaBlockedText];
      page.setDisplayMode('timeseries'); seen.push(page.addAreaLocked); page.addArea(); page.setDisplayMode('timeline'); return [...seen, page.timeline];"""
    assert page(series, code, saved={"chart_type": "bar"}) == [
        [True, "Nicht zusammen mit mehreren Bereichen: Zeitstrahl. Zuerst ausschalten.", False, False]]


def test_the_menu_shows_the_reason_in_the_row(client) -> None:
    html = client.get("/charts/new").text
    for option in ("longterm", "yearsCompare", "full", "donut", "timeline", "shares", "changes", "heatmap", "horizontal"):
        assert f"areaLocks('{option}'" in html, option
    for text in ("Langzeit nicht mit mehreren Bereichen", "Laufsumme und Soll nicht mit mehreren Bereichen", "Donut nicht mit mehreren Bereichen", "Zeitstrahl und Donut nicht mit mehreren Bereichen",
                 "Horizontal nicht mit mehreren Bereichen", "nicht mit mehreren Bereichen"):
        assert text in html, text
    assert 'x-text="areaBlockedText"' in html


# ---- Legende -------------------------------------------------------------------------------------------------------

_LEGEND = """return {rows: page.legendRows.map((r) => (r.head ? [page.areaName(r.areaId), r.count, r.open]
    : [r.group ? r.name : '', r.members.map((m) => m.name), r.group ? r.sum : r.members[0].sum])),
  keys: page.legendRows.map((r) => r.key), hidden: [...page.legendHiddenIds]};"""
_ONE_STACK = {"stacked": True, "stack_groups": {"groups": [{"id": "g1", "name": "Q"}], "members": {A: "g1", B: "g1", C: "g1", D: "g1"}}}


def test_the_same_stack_in_two_areas_is_two_groups_in_the_legend(page) -> None:
    series = [_bar(A, 10), _bar(C, 100), _bar(B, 20), _bar(D, 200)]
    split = page(series, _LEGEND, saved={**_areas(a="a1", b="a1", c="a2", d="a2"), **_ONE_STACK})[0]
    assert split["rows"] == [["Heizkreis", 2, True], ["Q", ["PV", "Haus <b>1</b>"], "222,0 kWh"],
                             ["Energie", 2, True], ["Q", ["Außen", "Wind"], "2.112,0 kWh"]]
    assert len(set(split["keys"])) == 4
    whole = page(series, _LEGEND, saved=_ONE_STACK)[0]
    assert [row[1] for row in whole["rows"]] == [["PV", "Außen", "Haus <b>1</b>", "Wind"]]


def test_a_stack_with_one_member_in_an_area_is_no_group(page) -> None:
    out = page([_bar(A), _bar(B), _bar(C)], _LEGEND, saved={**_areas(a="a1", b="a1", c="a2"), **_ONE_STACK})[0]
    assert [row[0] for row in out["rows"]] == ["Heizkreis", "Q", "Energie", ""]


def test_the_legend_follows_the_order_of_the_areas_and_closes(page) -> None:
    series = [_line(C), _bar(A), _line(D, 40, "%", 2)]
    log = page(series, _LEGEND, "page.moveArea('a1', 1); page.toggleLegendArea('a1');", _LEGEND, "page.render();", _LEGEND, "page.toggleLegendArea('a1');", _LEGEND,
               "page.changeArea('a1', {title: ''});", _LEGEND, saved=_areas(c="a1", a="a2", d="a1"))
    first, _, closed, _, again, _, opened, _, untitled = [[row[:2] for row in entry["rows"]] if entry else None for entry in log]
    assert first == [["Heizkreis", 2], ["", ["Außen"]], ["", ["Wind"]], ["Energie", 1], ["", ["PV"]]]
    assert closed == again == [["Energie", 1], ["", ["PV"]], ["Heizkreis", 2]]
    assert opened == [["Energie", 1], ["", ["PV"]], ["Heizkreis", 2], ["", ["Außen"]], ["", ["Wind"]]]
    assert untitled[2] == ["Bereich 2", 2]


def test_only_this_series_works_across_areas_also_when_one_is_closed(page) -> None:
    drawn = "const s = chart.getOption().legend[0].selected; return [[...page.legendHiddenIds].sort(), Object.keys(s).filter((k) => s[k] === false).sort()];"
    solo = f"page.soloLegendItem('{A}');"
    _, _, alone, _, back = page([_line(C), _bar(A), _bar(B)], "page.toggleLegendArea('a1');", solo, drawn, solo, drawn, saved=_areas(c="a1", a="a2", b="a2"))
    assert alone == [[B, C], ["Außen", "Haus <b>1</b>"]] and back == [[], []]


def test_the_values_of_the_legend_cover_the_whole_period_while_zoomed(page) -> None:
    look = "return [page.zoomRange !== null, page.legendRows.flatMap((r) => r.members).map((m) => [m.last, m.min, m.max, m.average, m.sum])];"
    before, _, zoomed = page([_line(C), _bar(A)], look, "page.zoomBy(0.5);", look, saved=_areas(c="a1", a="a2"))
    assert before[0] is False and zoomed[0] is True and before[1] == zoomed[1]


@pytest.mark.parametrize("saved", [{}, {**_areas(a="a1", b="a2"), "chart_type": "donut"}, {**_areas(a="a1", b="a2"), "resolution_preset": "full"}])
def test_an_undivided_chart_keeps_a_flat_legend(page, saved) -> None:
    out = page([_bar(A), _bar(B, 3)], _LEGEND, saved=saved)[0]
    assert [row[1] for row in out["rows"]] == [["PV"], ["Haus <b>1</b>"]] and out["keys"] == [A, B]


def test_the_headings_are_buttons_in_chips_and_table(client) -> None:
    html = client.get("/charts/new").text
    assert html.count('x-for="entry in legendRows"') == 2
    assert html.count('@click="toggleLegendArea(entry.areaId)"') == 2 and html.count(':aria-expanded="entry.open.toString()"') == 2
