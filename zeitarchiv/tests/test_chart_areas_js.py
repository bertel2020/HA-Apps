"""Reine Rechnung der Chart-Bereiche (static/js/chart-areas.js, Roadmap 1.100), unter node ausgeführt.

Die Pixel-Tests zeichnen mit dem ausgelieferten ECharts, die Kalender-Tests mit dem echten server-time.js in der Zone des
Servers (Berlin), während node in New York steht."""
import json
import os
import shutil
import subprocess
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from _paths import APP, APP_JS, template_text
from app.chart_types import chart_area_conflicts
from app.limits import BUCKET_SECONDS, MAX_BUCKET_POINTS, MAX_CHART_BUCKET_POINTS
from test_chart_areas import TYPES, combinations

MODULE = APP / "static/js/chart-areas.js"
ECHARTS = APP / "static/vendor/echarts.min.js"
TZ = ZoneInfo("Europe/Berlin")

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

_SETUP = f"""
const c = require({json.dumps(str(MODULE))});
const useServerTime = () => {{
  globalThis.window = globalThis; globalThis.document = {{documentElement: {{dataset: {{tz: 'Europe/Berlin'}}}}}};
  (0, eval)(require('fs').readFileSync({json.dumps(str(APP_JS / "server-time.js"))}, 'utf8'));
}};
const A = (n, height = 'm') => ({{id: 'a' + n, title: 'T' + n, height}});
const V = (list, members = {{}}) => ({{areas: list, members}});
const full = (list) => c.resolve(V(list, Object.fromEntries(list.map((a) => ['s.' + a.id, a.id]))), list.map((a) => 's.' + a.id));
"""


def _node(body: str):
    run = subprocess.run(["node", "-e", f"{_SETUP}\nconsole.log(JSON.stringify((() => {{ {body} }})()));"],
                         capture_output=True, text=True, timeout=60, env={**os.environ, "TZ": "America/New_York"})
    assert run.returncode == 0, "\n".join(line[-200:] for line in run.stderr.splitlines())[-2500:]
    return json.loads(run.stdout)


def _run(expression: str):
    return _node(f"return {expression};")


def _ts(*parts: int) -> int:
    return int(datetime(*parts, tzinfo=TZ).timestamp())


def test_the_editor_loads_the_module_before_its_own_script() -> None:
    html = template_text("chart_editor.html")
    assert html.index("asset('js/chart-areas.js')") < html.index("asset('js/pages/chart_editor.js')")


# --- resolve, active ------------------------------------------------------------------------------------------------

def test_without_areas_there_is_nothing_to_resolve() -> None:
    assert _run("[null, undefined, {}, {areas: []}, {areas: 'x'}, V([null, {}, {id: 5}, {id: 'g1'}])].map(v => c.resolve(v, ['s.x']))") == [[]] * 6


def test_members_keep_the_order_of_the_series_and_the_unassigned_go_to_the_first_area() -> None:
    out = _run("c.resolve(V([A(1), A(2, 'l')], {'s.b': 'a2', 's.c': 'a9', 's.fremd': 'a2'}), ['s.c', 's.b', 's.a', 'constructor'])")
    assert out == [
        {"id": "a1", "title": "T1", "height": "m", "members": ["s.c", "s.a", "constructor"], "empty": False},
        {"id": "a2", "title": "T2", "height": "l", "members": ["s.b"], "empty": False},
    ]


def test_empty_areas_stay_and_are_marked_also_when_every_series_is_hidden() -> None:
    assert _run("c.resolve(V([A(1), A(2)], {'s.a': 'a2'}), ['s.a']).map(a => a.empty)") == [True, False]
    assert _run("c.resolve(V([A(1), A(2)], {'s.a': 'a2'}), []).map(a => a.empty)") == [True, True]


def test_broken_areas_are_repaired() -> None:
    out = _run("c.resolve(V([{id: 'a1', height: 'xl', title: 7}, A(1), ...[2,3,4,5,6,7,8,9].map(n => A(n))]), [])")
    assert [a["id"] for a in out] == [f"a{n}" for n in range(1, 9)], "doppelte ID und neunter Bereich fallen weg"
    assert (out[0]["height"], out[0]["title"]) == ("m", "")


def test_the_area_mode_counts_the_created_areas_not_the_drawn_ones() -> None:
    assert _run("[c.active(null), c.active({}), c.active(V([A(1)])), c.active(V([A(1), A(2)])), c.active(c.resolve(V([A(1), A(2)]), []))]") == [
        False, False, False, True, True]


# --- chartHeight, layout, fit ---------------------------------------------------------------------------------------

def test_the_height_grows_with_the_areas_one_two_three() -> None:
    small, medium, large = _run("['s', 'm', 'l'].map(h => c.chartHeight(full([A(1, h)])))")
    assert medium - small == large - medium == 75
    assert _run("c.chartHeight(full([1, 2, 3, 4, 5].map(n => A(n))))") == 750 + 34
    assert _run("c.chartHeight([])") == 0
    assert _run("c.chartHeight(c.resolve(V([A(1), A(2)]), ['s.a']))") == medium, "leere Bereiche brauchen keinen Platz"
    assert _run("c.chartHeight(full([A(1)]), {mobile: true})") < medium


_MEASURE = "measure: (t) => t.length * 7"


def test_all_areas_share_the_largest_margins() -> None:
    out = _node(f"""return c.layout({{areas: full([A(1), A(2)]), width: 1000, height: 334, {_MEASURE},
      axes: [{{areaId: 'a1', labels: ['1']}}, {{areaId: 'a2', labels: ['5', '1.000,5 kWh']}}, {{areaId: 'a2', labels: ['100 W']}}]}});""")
    assert out["left"] == 11 * 7 + 12 and out["right"] == 5 * 7 + 12
    assert {(g["left"], g["right"], g["containLabel"]) for g in out["grids"]} == {(out["left"], out["right"], False)}
    assert [(a["gridIndex"], a["position"], a["offset"], a["splitLine"]) for a in out["axes"]] == [
        (0, "left", 0, True), (1, "left", 0, True), (1, "right", 0, False)]


def test_further_axes_of_an_area_move_outwards() -> None:
    out = _node(f"""return c.layout({{areas: full([A(1)]), width: 1000, height: 300, {_MEASURE},
      axes: [{{areaId: 'a1', labels: ['1234']}}, {{areaId: 'a1', width: 30}}, {{areaId: 'a1', width: 50}}, {{areaId: 'a1', width: 20}}]}});""")
    assert [(a["position"], a["offset"]) for a in out["axes"]] == [("left", 0), ("right", 0), ("left", 40), ("right", 30)]
    assert (out["left"], out["right"]) == (90, 50)


def test_the_margins_do_not_shrink_below_the_given_ones_and_never_eat_the_chart() -> None:
    axes = "axes: [{areaId: 'a1', width: 60}]"
    assert _run(f"c.layout({{areas: full([A(1)]), width: 1000, height: 300, minLeft: 80, minRight: 33, {axes}}})")["left"] == 80
    assert _run(f"c.layout({{areas: full([A(1)]), width: 1000, height: 300, minLeft: 40, {axes}}})")["left"] == 60
    assert _run(f"c.layout({{areas: full([A(1)]), width: 100, height: 300, {axes}}})")["left"] == 40
    assert _run(f"c.layout({{areas: full([A(1)]), width: 0, height: 300, {axes}}})")["left"] == 60, "Breite noch unbekannt"


@pytest.mark.parametrize("heights", ["m", "sml", "lllll", "smlsmlsm"])
@pytest.mark.parametrize("total", [None, 301, 137])
def test_the_areas_fill_the_height_without_overlap(heights: str, total: int | None) -> None:
    out = _node(f"""const areas = full({json.dumps(list(heights))}.map((h, i) => A(i + 1, h)));
      const height = {json.dumps(total)} ?? c.chartHeight(areas);
      return {{height, grids: c.layout({{areas, width: 800, height}}).grids}};""")
    grids = out["grids"]
    assert len(grids) == len(heights)
    for above, below in zip(grids, grids[1:]):
        assert above["top"] + above["height"] <= below["top"]
    assert all(g["height"] >= 1 for g in grids)
    if total is None:
        assert grids[-1]["top"] + grids[-1]["height"] == out["height"] - 34, "darunter bleibt genau die Zeitachse"
        bands = [g["height"] + 24 for g in grids]
        assert bands == [75 * {"s": 1, "m": 2, "l": 3}[h] for h in heights]


def test_the_layout_leaves_out_empty_areas_and_their_axes() -> None:
    out = _node("""const areas = c.resolve(V([A(1), A(2), A(3)], {'s.a': 'a2', 's.b': 'a3'}), ['s.a', 's.b']);
      return c.layout({areas, width: 800, height: 300, axes: [{areaId: 'a1', width: 300}, {areaId: 'a3', width: 50}]});""")
    assert [g["areaId"] for g in out["grids"]] == ["a2", "a3"]
    assert [(a["areaId"], a["gridIndex"]) for a in out["axes"]] == [("a3", 1)] and out["left"] == 50
    assert _run("c.layout({areas: [], width: 800, height: 300})")["grids"] == []


@pytest.mark.parametrize(("heights", "px", "shown"), [
    ("mmm", 180, 3), ("mmm", 179, 2), ("mmm", 119, 1), ("mmm", 10, 1), ("m", 10, 1), ("mmmmmmmm", 480, 8),
    ("lls", 419, 2), ("lls", 420, 3),   # der kleinste entscheidet: 420 / 7 = 60
])
def test_a_tile_shows_the_areas_that_are_high_enough(heights: str, px: int, shown: int) -> None:
    out = _run(f"c.fit(full({json.dumps(list(heights))}.map((h, i) => A(i + 1, h))), {px}, 60)")
    assert [a["id"] for a in out["shown"]] == [f"a{n + 1}" for n in range(shown)]
    assert out["hidden"] == len(heights) - shown


def test_a_tile_does_not_count_empty_areas_as_missing() -> None:
    assert _run("c.fit(c.resolve(V([A(1), A(2)]), ['s.a']), 50, 60).hidden") == 0
    assert _run("c.fit([], 50, 60)") == {"shown": [], "hidden": 0}


# --- visibleExtent --------------------------------------------------------------------------------------------------

LINE = "[{data: [[0, 100], [10, 5], [20, 7], [30, 6], [40, -50], [50, 999]]}]"


@pytest.mark.parametrize(("start", "end", "expected"), [
    (10, 30, (5, 7)),        # genau auf den Punkten: die Nachbarn zählen nicht
    (11, 29, (5, 7)),        # Punkt vor und nach dem Rand
    (12, 13, (5, 7)),        # kein Punkt im Ausschnitt
    (5, 35, (-50, 100)),
    (60, 70, (999, 999)),    # letzter Wert wird gehalten
    (-20, -10, (100, 100)),  # vor dem ersten Punkt: nur der nächste
])
def test_the_extent_covers_the_visible_part_and_its_neighbours(start, end, expected) -> None:
    out = _run(f"c.visibleExtent({LINE}, {start}, {end})")
    assert (out["min"], out["max"], out["bars"]) == (*expected, False)


def test_the_extent_skips_gaps_and_is_null_without_values() -> None:
    assert _run("c.visibleExtent([{data: [[0, 3], [10, null], [20, 4]]}], 0, 20)") == {"min": 3, "max": 4, "bars": False}
    assert _run("[c.visibleExtent([], 0, 1), c.visibleExtent([{data: []}], 0, 1), c.visibleExtent([{data: [[0, null]]}], 0, 1)]") == [None] * 3


def test_the_extent_of_bars_keeps_zero_and_follows_negative_values() -> None:
    bars = "[{bars: [[0, 10, 0, 5, 5, 0, 1], [10, 20, 0, 3, 3, 0, 1], [10, 20, 0, -2, -2, 0, 1], [20, 30, 0, 90, 90, 0, 1]]}]"
    assert _run(f"c.visibleExtent({bars}, 0, 10)") == {"min": 0, "max": 5, "bars": True}
    assert _run(f"c.visibleExtent({bars}, 12, 20)") == {"min": -2, "max": 3, "bars": True}, "Teil eines Balkens zählt, die Kante nicht"
    assert _run(f"c.visibleExtent({bars}, 40, 50)") is None


# --- barLayout ------------------------------------------------------------------------------------------------------

def _bars(series: str, keys: str = "[]") -> list:
    return _node(f"useServerTime(); return c.barLayout({series}, {keys});")


def _s(*values, area: str = "a1") -> str:
    points = [{"ts": i * 3600, "value": v} for i, v in enumerate(values)]
    return json.dumps({"areaId": area, "points": points, "step": {"seconds": 3600}, "origin": 0})


def test_a_single_series_fills_its_time_slices() -> None:
    assert _bars(f"[{_s(2, -3)}]") == [[[0, 3600000, 0, 2, 2, 0, 1], [3600000, 7200000, 0, -3, -3, 0, 1]]]


def test_a_stack_adds_positive_and_negative_values_separately() -> None:
    out = _bars(f"[{_s(2)}, {_s(-1)}, {_s(3)}, {_s(-4)}]", "['x', 'x', 'x', 'x']")
    assert [(r[0][2], r[0][3], r[0][5], r[0][6]) for r in out] == [(0, 2, 0, 1), (0, -1, 0, 1), (2, 5, 0, 1), (-1, -5, 0, 1)]


def test_unstacked_bars_share_the_slice_with_the_stacks() -> None:
    out = _bars(f"[{_s(1)}, {_s(2)}, {_s(3)}, {_s(4)}]", "['x', null, 'x', null]")
    assert [(r[0][2], r[0][5], r[0][6]) for r in out] == [(0, 0, 3), (0, 1, 3), (1, 0, 3), (0, 2, 3)]


def test_the_same_stack_in_two_areas_is_not_added_up() -> None:
    out = _bars(f"[{_s(10)}, {_s(10, area='a2')}, {_s(1, area='a2')}]", "['x', 'x', null]")
    assert [(r[0][2], r[0][3], r[0][5], r[0][6]) for r in out] == [(0, 10, 0, 1), (0, 10, 0, 2), (0, 1, 1, 2)]


def test_gaps_and_missing_slices_do_not_shift_the_stack() -> None:
    out = _bars(f"[{_s(1, None, 3)}, {_s(5, 6, 7)}]", "['x', 'x']")
    assert [r[0] // 3600000 for r in out[0]] == [0, 2]
    assert [r[2] for r in out[1]] == [1, 0, 3]
    assert _bars("[]") == [] and _bars(f"[{_s()}]") == [[]]


def _shared(mode: str, *values: tuple) -> list:
    """Ein Stapel mit Anteilen: je Serie die Zeilen."""
    items = ", ".join(f"{{...{_s(*v)}, share: '{mode}'}}" for v in values)
    return _bars(f"[{items}]", json.dumps(["x"] * len(values)))


def test_shares_fill_every_slice_to_one_hundred_percent() -> None:
    rows = _shared("axis", (1, 2, 0), (3, 2, 0), (4, None, 0))
    assert [[r[2:5] for r in own] for own in rows] == [
        [[0, 12.5, 1], [0, 50, 2], [0, 0, 0]], [[12.5, 50, 3], [50, 100, 2], [0, 0, 0]], [[50, 100, 4], [0, 0, 0]]]
    assert [own[0][7] for own in rows] == [12.5, 37.5, 50]


def test_shares_of_negative_values_hang_below_zero_and_count_with_their_size() -> None:
    rows = _shared("axis", (6,), (-3,), (2,), (-1,))
    assert [own[0][2:4] for own in rows] == [[0, 50], [0, -25], [50, pytest.approx(66.667, abs=0.01)], [-25, pytest.approx(-33.333, abs=0.01)]]
    assert sum(abs(own[0][7]) for own in rows) == pytest.approx(100)
    assert _shared("axis", (-2,), (-2,))[1][0][2:4] == [-50, -100]


def test_labelled_shares_keep_the_height_and_carry_the_sum_on_top() -> None:
    rows = _shared("label", (1, 5), (3, 0), (-4, 0))
    assert [own[0][2:4] for own in rows] == [[0, 1], [1, 4], [0, -4]]
    assert [own[0][7:] for own in rows] == [[12.5, None], [37.5, 0], [-50, None]], "Summe am obersten Segment"
    assert [own[1][8] for own in rows] == [5, None, None], "ein leeres Segment trägt sie nicht"
    assert _shared("label", (-1,), (-3,))[1][0][8] == -4, "nur negative: am untersten"


def test_shares_count_per_area_and_without_them_the_rows_stay_as_they_are() -> None:
    items = f"[{{...{_s(1)}, share: 'axis'}}, {{...{_s(3)}, share: 'axis'}}, {{...{_s(5, area='a2')}, share: 'axis'}}, {_s(7, area='a2')}]"
    rows = _bars(items, "['x', 'x', 'x', null]")
    assert [own[0][3] for own in rows] == [25, 100, 100, 7] and [len(own[0]) for own in rows] == [9, 9, 9, 7]


def test_a_percent_axis_never_puts_90_next_to_100() -> None:
    assert _run("[60, 100, 130, 150, 400].map((h) => [c.tickCount(h, false), c.tickCount(h, true)])") == [[2, 2], [3, 2], [4, 2], [5, 5], [5, 5]]
    # So rundet ECharts: Schritte von 20 oder 50, auch mit negativen Anteilen.
    script = "const e = require(%r); console.log(JSON.stringify([[0, 5], [0, 2], [-100, 5], [-100, 2]].map(([min, splitNumber]) => e.helper.createScale([min, 100], {type: 'value', splitNumber}).getTicks().map((t) => t.value))));" % str(ECHARTS)
    ticks = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert ticks == [[0, 20, 40, 60, 80, 100], [0, 50, 100], [-100, -50, 0, 50, 100], [-100, 0, 100]]


@pytest.mark.parametrize(("extent", "expected"), [((0, 100), [0, 100]), ((-33, 67), [-100, 100]), ((-100, 0), [-100, 0]), ((None, None), [0, 100])])
def test_the_percent_axis_ends_at_one_hundred(extent, expected) -> None:
    low, high = (json.dumps(v) if v is not None else "NaN" for v in extent)
    assert _run(f"['min', 'max'].map((k) => c.PERCENT_AXIS[k]({{min: {low}, max: {high}}}))") == expected


def test_months_are_as_wide_as_the_calendar_says() -> None:
    starts = [_ts(2026, m, 1) for m in range(1, 13)]
    points = [{"ts": ts, "value": 1} for ts in starts]
    rows = _bars(f"[{json.dumps({'areaId': 'a1', 'points': points, 'step': {'months': 1}, 'origin': starts[0]})}]")[0]
    edges = [ts * 1000 for ts in [*starts, _ts(2027, 1, 1)]]
    assert [r[0] for r in rows] == edges[:-1] and [r[1] for r in rows] == edges[1:]


def test_the_days_of_the_clock_change_have_23_and_25_hours() -> None:
    for day, hours in (((2026, 3, 29), 23), ((2026, 10, 25), 25), ((2026, 10, 26), 24)):
        points = [{"ts": _ts(*day), "value": 1}]
        item = {"areaId": "a1", "points": points, "step": {"days": 1}, "origin": _ts(day[0], day[1], 1)}
        begin, end = _bars(f"[{json.dumps(item)}]")[0][0][:2]
        assert begin == _ts(*day) * 1000 and end - begin == hours * 3600_000


def test_the_repeated_hour_keeps_two_bars() -> None:
    start = _ts(2026, 10, 25, 2)
    points = [{"ts": start, "value": 1}, {"ts": start + 3600, "value": 2}]
    rows = _bars(f"[{json.dumps({'areaId': 'a1', 'points': points, 'step': {'seconds': 3600}, 'origin': start})}]")[0]
    assert rows[0][1] == rows[1][0] and [r[2] for r in rows] == [0, 0]


def test_bars_without_a_step_are_an_error_not_an_invisible_chart() -> None:
    assert _node("try { c.barLayout([{points: [{ts: 0, value: 1}]}]); return 'still'; } catch (e) { return e.message; }") != "still"


# --- renderBar ------------------------------------------------------------------------------------------------------

def _shape(row: list, scale: float = 1) -> dict | None:
    """Fläche 100…300 × 0…100, ein Pixel je `scale` Zeiteinheiten ab x = 100, Null bei y = 50."""
    return _node(f"""const row = {json.dumps(row)};
      const item = c.renderBar({{coordSys: {{x: 100, y: 0, width: 200, height: 100}}}},
        {{value: (i) => row[i], coord: ([x, y]) => [100 + x / {scale}, 50 - y], visual: () => '#123456'}});
      return item ? {{...item.shape, fill: item.style.fill}} : null;""")


def test_a_bar_covers_its_slice_with_a_small_gap() -> None:
    assert _shape([20, 60, 0, 10, 10, 0, 1]) == {"x": 121, "y": 40, "width": 38, "height": 10, "fill": "#123456"}
    first, second = _shape([20, 60, 0, 10, 10, 0, 2]), _shape([20, 60, 0, -10, -10, 1, 2])
    assert first["x"] + first["width"] == second["x"] and first["width"] == second["width"] == 19
    assert (second["y"], second["height"]) == (50, 10), "negative Balken hängen an der Null"


def test_narrow_bars_stay_one_pixel_wide() -> None:
    assert _shape([1000, 1010, 0, 10, 10, 0, 1], scale=100)["width"] == 1


def test_bars_are_clipped_to_their_area() -> None:
    left, right = _shape([-50, 50, 0, 10, 10, 0, 1]), _shape([150, 900, 0, 10, 10, 0, 1])
    assert left["x"] == 100 and left["x"] + left["width"] == 149
    assert right["x"] + right["width"] == 300
    tall = _shape([20, 60, 0, 500, 500, 0, 1])
    assert (tall["y"], tall["height"]) == (0, 50)
    assert _shape([-50, -10, 0, 10, 10, 0, 1]) is None and _shape([200, 240, 0, 10, 10, 0, 1]) is None
    assert _shape([20, 60, 0, 0, 0, 0, 1]) is None


# --- Zahlen an Balken -----------------------------------------------------------------------------------------------

def _labelled(row: list, label: str = "", fit: str = "span: 40, text: 20", scale: float = 1) -> dict | None:
    """Wie _shape(), mit Beschriftung: ein Zeichen ist 5 Pixel breit, die Schrift 10 hoch."""
    return _node(f"""const row = {json.dumps(row)};
      const label = {{text: (r) => String(r[4]), sum: (v) => `S${{v}}`, measure: (t) => t.length * 5, fontSize: 10, color: 'ink', {label}}};
      label.fit = {{sum: 0, {fit}}};
      const item = c.barRenderer(label)({{coordSys: {{x: 100, y: 0, width: 200, height: 100}}}},
        {{value: (i) => row[i] ?? NaN, coord: ([x, y]) => [100 + x / {scale}, 50 - y], visual: () => '#123456'}});
      if (!item) return null;
      const [bar, ...texts] = item.type === 'group' ? item.children : [item];
      return {{shape: bar.shape, texts: texts.map((t) => [t.style.text, t.x, t.y, t.style.verticalAlign, t.style.fill])}};""")


def test_the_number_stands_above_its_bar_and_below_a_negative_one() -> None:
    up, down = _labelled([20, 60, 0, 10, 10, 0, 1]), _labelled([20, 60, 0, -10, -10, 0, 1])
    assert up["texts"] == [["10", 140, 37, "bottom", "ink"]] and down["texts"] == [["-10", 140, 63, "top", "ink"]]
    assert up["shape"] == {k: v for k, v in _shape([20, 60, 0, 10, 10, 0, 1]).items() if k != "fill"}


def test_without_room_above_the_number_moves_into_the_bar() -> None:
    assert _labelled([20, 60, 0, 45, 45, 0, 1])["texts"] == [["45", 140, 8, "top", "#fff"]]
    assert _labelled([20, 60, 0, -45, -45, 0, 1])["texts"] == [["-45", 140, 92, "bottom", "#fff"]]
    assert _labelled([20, 60, 0, 45, 45, 0, 1], "pale: true")["texts"][0][4] == "ink", "Weiß wäre auf dem blassen Balken nicht zu lesen"


def test_a_number_that_does_not_fit_and_a_zero_are_left_out() -> None:
    assert _labelled([20, 60, 0, 10, 10, 0, 1], fit="span: 40, text: 45")["texts"] == [], "alle oder keine"
    assert _labelled([20, 60, 0, 10, 10, 0, 1], fit="span: 20, text: 24")["texts"] == [], "der schmalste Balken zählt"
    assert _labelled([190, 230, 0, 10, 12345, 0, 1])["texts"] == [], "am Rand abgeschnitten"
    assert _labelled([20, 60, 0, 10, 0, 0, 1])["texts"] == []
    assert _labelled([200, 240, 0, 10, 10, 0, 1]) is None


def test_in_a_stack_the_number_stands_in_its_segment() -> None:
    assert _labelled([20, 60, 5, 25, 20, 0, 1], "stacked: true")["texts"] == [["20", 140, 35, "middle", "#fff"]]
    assert _labelled([20, 60, 5, 12, 7, 0, 1], "stacked: true")["texts"] == [], "zu niedrig"


def test_the_sum_stands_on_top_of_the_stack() -> None:
    fit = "span: 40, text: 20, sum: 15"
    assert _labelled([20, 60, 5, 25, 20, 0, 1, 80, 25], "stacked: true", fit)["texts"] == [["20", 140, 35, "middle", "#fff"], ["S25", 140, 22, "bottom", "ink"]]
    assert _labelled([20, 60, -5, -25, -20, 0, 1, -80, -25], "stacked: true", fit)["texts"][1] == ["S-25", 140, 78, "top", "ink"]
    assert len(_labelled([20, 60, 5, 25, 20, 0, 1, 80, None], "stacked: true", fit)["texts"]) == 1
    assert len(_labelled([20, 60, 5, 25, 20, 0, 1, 80, 25], "stacked: true", "span: 40, text: 20, sum: 50")["texts"]) == 1


def test_the_fit_is_shared_by_the_bars_of_an_area() -> None:
    out = _node("""const label = (n) => ({text: (r) => 'x'.repeat(n * r[4]), sum: (v) => `S${v}`, measure: (t) => t.length * 5});
      const bar = (areaId, l) => ({item: {areaId}, label: l}), bars = [bar('a1', label(1)), bar('a1', label(2)), bar('a2', label(1)), bar('a1', undefined)];
      const rows = [[[0, 40, 0, 1, 1, 0, 2], [40, 60, 0, 3, 3, 0, 2]], [[0, 40, 0, 2, 2, 1, 2]], [[0, 90, 0, 1, 1, 0, 1, 50, 1234]], [[0, 1, 0, 9, 9, 0, 9]]];
      c.fitLabels(bars, (b) => rows[bars.indexOf(b)]);
      return bars.map((b) => b.label && b.label.fit);""")
    assert out == [{"span": 10, "text": 20, "sum": 0}, {"span": 10, "text": 20, "sum": 0}, {"span": 90, "text": 5, "sum": 25}, None]


# --- mit dem ausgelieferten ECharts -----------------------------------------------------------------------------------

@pytest.mark.parametrize("zoom", [None, (30, 40), (50.2, 50.6)])
def test_the_same_moment_is_on_the_same_pixel_in_every_area(zoom) -> None:
    """Linie oben, Balken unten, verschieden breite Beschriftungen: mit type 'bar' lägen beide auseinander."""
    out = _node(f"""
      const echarts = require({json.dumps(str(ECHARTS))});
      const H = 3600e3, T0 = Date.UTC(2026, 11, 14), T1 = T0 + 168 * H, zoom = {json.dumps(zoom)};
      const areas = full([A(1), A(2), A(3, 's')]);
      const height = c.chartHeight(areas);
      const plan = c.layout({{areas, width: 900, height, {_MEASURE},
        axes: [{{areaId: 'a1', labels: ['1']}}, {{areaId: 'a2', labels: ['12.345,6 kWh']}}, {{areaId: 'a3', labels: ['10']}}, {{areaId: 'a3', labels: ['1000 W']}}]}});
      const points = (f) => Array.from({{length: 168}}, (_, i) => ({{ts: T0 / 1000 + i * 3600, value: f(i)}}));
      const step = {{seconds: 3600}};
      const bars = c.barLayout([{{areaId: 'a2', points: points((i) => 12000 + i), step}}, {{areaId: 'a3', points: points((i) => i % 7 - 3), step}}]);
      const seen = [];
      const custom = (n, y) => ({{type: 'custom', xAxisIndex: n, yAxisIndex: y, data: bars[n - 1], encode: {{x: [0, 1], y: [2, 3]}}, clip: true,
        renderItem: (params, api) => {{ const item = c.renderBar(params, api);
          if (item) seen.push([api.coord([api.value(0), 0])[0], api.value(0), item.shape.x, item.shape.width, n]); return item; }}}});
      const chart = echarts.init(null, null, {{renderer: 'svg', ssr: true, width: 900, height}});
      chart.setOption({{animation: false, grid: plan.grids,
        xAxis: plan.grids.map((_, i) => ({{type: 'time', gridIndex: i, min: T0, max: T1}})),
        yAxis: plan.axes.map((a) => ({{type: 'value', gridIndex: a.gridIndex, position: a.position, offset: a.offset}})),
        dataZoom: [{{type: 'inside', xAxisIndex: [0, 1, 2], filterMode: 'none', ...(zoom ? {{start: zoom[0], end: zoom[1]}} : {{}})}}],
        series: [{{type: 'line', data: points((i) => i).map((p) => [p.ts * 1000, p.value])}}, custom(1, 1), custom(2, 2)]}});
      chart.renderToSVGString();
      const at = (i, t) => chart.convertToPixel({{xAxisIndex: i}}, t);
      let axes = 0;
      for (let i = 0; i <= 50; i++) {{ const xs = [0, 1, 2].map((n) => at(n, T0 + (T1 - T0) * i / 50)); axes = Math.max(axes, Math.max(...xs) - Math.min(...xs)); }}
      const out = {{axes, bars: Math.max(...seen.map(([x, t]) => Math.abs(x - at(0, t)))), drawn: seen.length, areas: new Set(seen.map((s) => s[4])).size,
        inside: seen.every(([, , x, w]) => x >= plan.left - 1e-6 && x + w <= 900 - plan.right + 1e-6)}};
      chart.dispose();  // sonst hält sein Zeitgeber node am Leben
      return out;""")
    assert out["axes"] < 0.5 and out["bars"] < 0.5, out
    assert out["areas"] == 2 and out["inside"] is True, out
    assert out["drawn"] > 100 if zoom is None else 0 < out["drawn"] < 60, out


# --- conflicts ------------------------------------------------------------------------------------------------------

TWO = "V([A(1), A(2)])"
ALWAYS = {"longterm", "yearsCompare", "horizontal", "full", "timeline", "donut", "shares", "changes", "heatmap", "states"}


def test_nothing_is_locked_without_a_second_area() -> None:
    for areas in ("null", "{}", "V([A(1)])"):
        assert _run(f"c.conflicts({{areas: {areas}}})") == {"locked": {}, "blocking": [], "add": None}


def test_several_areas_lock_the_options_that_do_not_fit() -> None:
    out = _run(f"c.conflicts({{areas: {TWO}}})")
    assert set(out["locked"]) == ALWAYS and set(out["locked"].values()) == {"areas"} and out["add"] is None


@pytest.mark.parametrize(("state", "blocking"), [
    ("longterm: true", ["longterm"]), ("yearsCompare: true", ["yearsCompare"]), ("compare: true", []),
    ("stacked: true, normalize: true", []),
    ("resolutionPreset: 'full'", ["full"]),
    ("resolutionPreset: 'full', horizontal: true", ["horizontal", "full"]),
    ("resolutionPreset: 'coarse', horizontal: true", []),
    ("chartType: 'auto'", []), ("chartType: 'bar'", []),
    ("chartType: 'donut'", ["donut"]), ("chartType: 'timeline'", ["timeline"]), ("chartType: 'heatmap'", ["heatmap"]),
    ("chartType: 'shares', hasState: true", ["states", "shares"]),
])
def test_an_active_option_blocks_another_area_and_is_named(state: str, blocking: list[str]) -> None:
    for areas in ("{}", TWO):
        out = _run(f"c.conflicts({{areas: {areas}, {state}}})")
        assert out["blocking"] == blocking
        assert out["add"] == ({"reason": "options", "options": blocking} if blocking else None)


def test_editor_and_server_agree_on_every_combination() -> None:
    charts = combinations()
    states = []
    for chart in charts:
        longterm = chart["compare"] and chart["compare_settings"]["mode"] == "longterm"
        states.append({"longterm": longterm, "yearsCompare": chart["compare"] and not longterm and chart["range_key"] == "year" and chart["cumsum"],
                       "horizontal": chart["horizontal"], "resolutionPreset": chart["resolution_preset"], "chartType": chart["chart_type"],
                       "hasState": TYPES[chart["entity_ids"][0]] == "state"})
    # Gleiche Zustände nur einmal, sonst wird die Befehlszeile zu lang.
    unique = {json.dumps(state): state for state in states}
    blocking = _run(f"{json.dumps(list(unique.values()))}.map((s) => c.conflicts({{...s, areas: {TWO}}}).blocking)")
    editor = [dict(zip(unique, blocking, strict=True))[json.dumps(state)] for state in states]
    assert len(charts) > 1000 and editor == [chart_area_conflicts(chart, TYPES) for chart in charts]


def test_the_ninth_area_is_refused() -> None:
    eight = "V([1, 2, 3, 4, 5, 6, 7, 8].map(n => A(n)))"
    assert _run(f"c.conflicts({{areas: {eight}}}).add") == {"reason": "max"}
    assert _node(f"const v = {eight}; return c.add(v, ['s.a']) === v;") is True


# --- Bearbeiten -----------------------------------------------------------------------------------------------------

IDS = "['s.a', 's.b', 's.c']"


def test_the_first_new_area_creates_two_and_moves_nothing() -> None:
    for empty in ("null", "{}"):
        assert _run(f"c.add({empty}, {IDS}, n => 'Bereich ' + n)") == {
            "areas": [{"id": "a1", "title": "Bereich 1", "height": "m"}, {"id": "a2", "title": "Bereich 2", "height": "m"}],
            "members": {"s.a": "a1", "s.b": "a1", "s.c": "a1"}}


def test_a_further_area_takes_a_free_id_and_keeps_the_rest() -> None:
    out = _run(f"c.add({{...V([A(1), A(999)], {{'s.b': 'a999'}}), bucket: '1h'}}, {IDS})")
    assert [a["id"] for a in out["areas"]] == ["a1", "a999", "a2"] and out["bucket"] == "1h"
    assert out["members"] == {"s.a": "a1", "s.b": "a999", "s.c": "a1"}


def test_assigning_changes_one_series_and_leaves_the_input_alone() -> None:
    out = _node(f"const v = {TWO}, before = JSON.stringify(v); return [c.assign(v, {IDS}, 's.b', 'a2'), JSON.stringify(v) === before];")
    assert out[0]["members"] == {"s.a": "a1", "s.b": "a2", "s.c": "a1"} and out[1] is True
    assert _node(f"const v = {TWO}; return [c.assign(v, {IDS}, 's.b', 'a9') === v, c.assign(v, {IDS}, 's.x', 'a2') === v];") == [True, True]


THREE = "V([A(1), A(2), A(3)], {'s.b': 'a2', 's.c': 'a3'})"


def test_dissolving_the_first_area_moves_its_series_to_the_next() -> None:
    out = _run(f"c.dissolve({THREE}, {IDS}, 'a1')")
    assert [a["id"] for a in out["areas"]] == ["a2", "a3"]
    assert out["members"] == {"s.a": "a2", "s.b": "a2", "s.c": "a3"}


def test_dissolving_another_area_returns_its_series_to_the_first() -> None:
    assert _run(f"c.dissolve({THREE}, {IDS}, 'a3').members") == {"s.a": "a1", "s.b": "a2", "s.c": "a1"}
    assert _node(f"const v = {THREE}; return c.dissolve(v, {IDS}, 'a7') === v;") is True


def test_dissolving_down_to_one_area_ends_the_area_mode() -> None:
    assert _run(f"c.dissolve({TWO}, {IDS}, 'a1')") == {}


def test_moving_an_area_keeps_every_series_where_it_was() -> None:
    out = _run(f"c.move({THREE}, {IDS}, 'a1', 1)")
    assert [a["id"] for a in out["areas"]] == ["a2", "a1", "a3"]
    assert out["members"]["s.a"] == "a1", "ohne Zuordnung wäre sie jetzt in a2, dem neuen ersten"
    assert [a["id"] for a in _run(f"c.move({THREE}, {IDS}, 'a3', -2).areas")] == ["a3", "a1", "a2"]
    assert _node(f"const v = {THREE}; return [['a1', -1], ['a3', 1], ['a9', 1]].map(([id, d]) => c.move(v, {IDS}, id, d) === v);") == [True] * 3


def test_saving_drops_the_empty_areas() -> None:
    out = _run(f"c.forSave({{...V([A(1), A(2), A(3)], {{'s.b': 'a3', 's.alt': 'a2'}}), bucket: '1h'}}, {IDS})")
    assert [a["id"] for a in out["areas"]] == ["a1", "a3"] and out["bucket"] == "1h"
    assert out["members"] == {"s.a": "a1", "s.b": "a3", "s.c": "a1"}
    assert _run(f"[c.forSave({TWO}, {IDS}), c.forSave({TWO}, []), c.forSave(null, {IDS}), c.forSave({{}}, {IDS})]") == [{}] * 4


def test_a_new_series_joins_the_first_area_also_after_reordering() -> None:
    moved = f"c.move({THREE}, {IDS}, 'a1', 1)"
    assert _run(f"c.resolve({moved}, [...{IDS}, 's.neu']).map(a => a.members)") == [["s.b", "s.neu"], ["s.a"], ["s.c"]]


def test_a_removed_series_leaves_no_trace_after_the_next_edit() -> None:
    assert _run(f"c.assign({THREE}, ['s.a', 's.b'], 's.a', 'a3').members") == {"s.a": "a3", "s.b": "a2"}


# --- Legende --------------------------------------------------------------------------------------------------------

_LEGEND = """const E = (key, areaId, ...members) => ({key, areaId, members: members.length ? members : [{}]});
  const entries = [E('x', 'a1'), E('y', 'a2'), E('z', 'a1', {}, {}, {extra: true})], areas = full([A(2), A(1), A(3)]);"""


def test_the_legend_lists_the_entries_under_their_area_in_drawing_order() -> None:
    rows = _node(_LEGEND + "return c.legendRows(areas, entries).map((r) => (r.head ? [r.areaId, r.count, r.open, r.members] : r.key));")
    # Der dritte Bereich hat keinen Eintrag („In Legende“ aus) und damit keine Kopfzeile; die Zusatzzeile zählt nicht als Serie.
    assert rows == [["a2", 1, True, []], "y", ["a1", 3, True, []], "x", "z"]


def test_a_closed_area_keeps_its_heading_only() -> None:
    rows = _node(_LEGEND + "return c.legendRows(areas, entries, ['a1']).map((r) => (r.head ? [r.areaId, r.count, r.open] : r.key));")
    assert rows == [["a2", 1, True], "y", ["a1", 3, False]]


def test_the_legend_without_areas_stays_the_same_list() -> None:
    assert _node(_LEGEND + "return c.legendRows([], entries, ['a1']) === entries;") is True


# --- Feste Gruppierung und feinere Balken beim Zoom -----------------------------------------------------------------

def test_the_grouping_limits_are_the_ones_of_the_server() -> None:
    source = MODULE.read_text(encoding="utf-8")
    assert _run("c.BUCKETS") == list(BUCKET_SECONDS)
    assert f"MAX_POINTS = {MAX_BUCKET_POINTS};" in source and f"MAX_CHART_POINTS = {MAX_CHART_BUCKET_POINTS};" in source


def test_a_grouping_needs_areas_and_survives_editing() -> None:
    two = "V([A(1), A(2)], {'s.x': 'a1', 's.y': 'a2'})"
    assert _run(f"c.grouping(c.withGrouping({two}, 300))") == 300
    assert _run(f"c.grouping(c.withGrouping({two}, 'raw'))") == "raw"
    assert _run(f"[null, {{}}, {two}, {{...{two}, bucket: 7}}, {{...V([A(1)]), bucket: 60}}].map(c.grouping)") == ["auto"] * 5
    assert "bucket" not in _run(f"c.withGrouping({{...{two}, bucket: 60}}, 'auto')")
    edited = _run(f"""(() => {{ const v = c.withGrouping({two}, 60), ids = ['s.x', 's.y'];
      return [c.add(v, ids), c.move(v, ids, 'a1', 1), c.assign(v, ids, 's.x', 'a2'), c.forSave(v, ids), c.dissolve(v, ids, 'a2')]; }})()""")
    assert [v.get("bucket") for v in edited] == [60, 60, 60, 60, None]


@pytest.mark.parametrize("step, scope, series, expected", [
    ("'auto'", "decade", 200, None),
    ("'raw'", "week", 200, None),
    ("'raw'", "month", 1, {"reason": "raw"}),
    (60, "month", 11, None),
    (60, "month", 12, {"reason": "chart", "points": 535680, "count": 12}),
    (60, "year", 1, {"reason": "series", "points": 527040}),
    (300, "year", 1, {"reason": "series", "points": 105408}),
    (900, "year", 1, None),
    (3600, "decade", 1, {"reason": "series", "points": 87672}),
    (86400, "decade", 100, None),
    (86400, "hour", 1, None),  # zu grob ist erlaubt
])
def test_too_fine_groupings_are_locked_with_a_reason(step, scope, series, expected) -> None:
    assert _run(f"c.groupingLock({step}, {{range: '{scope}', series: {series}}})") == expected


def test_bars_get_finer_with_the_visible_span_but_never_coarser() -> None:
    hours = [0.25, 1, 1.5, 3, 5, 6, 48, 49, 96, 97, 2880, 2881]
    steps = f"(base, small) => {hours}.map(h => c.barStep(h * 3600000, base, small))"
    assert _run(f"({steps})({{months: 1}}, false)") == [60, 60, 300, 300, 900, 3600, 3600, 3600, 3600, 86400, 86400, None]
    assert _run(f"({steps})({{days: 1}}, true)") == [60, 60, 300, 300, 900, 3600, 3600, None, None, None, None, None]
    assert _run(f"({steps})({{seconds: 3600}}, false)") == [60, 60, 300, 300, 900] + [None] * 7
    assert _run(f"({steps})({{seconds: 60}}, false)") == [None] * 12
    assert _run("['raw', 60, 3600, 86400].map(c.stepOf)") == [{"seconds": 60}, {"seconds": 60}, {"seconds": 3600}, {"days": 1}]


def test_a_window_grows_to_whole_bars_across_the_change_of_clocks() -> None:
    start = _ts(2024, 3, 25)
    days = [_ts(2024, 3, 25 + i) for i in range(7)] + [_ts(2024, 4, 1)]
    points = [{"ts": ts, "value": 1} for ts in days]
    result = _node(f"""useServerTime();
      const item = {{points: {json.dumps(points)}, step: {{days: 1}}, origin: {start}}};
      const at = (from, to) => c.wholeBars([item], {{from, to}}, [{start}, {_ts(2024, 4, 2)}]);
      return [at({_ts(2024, 3, 31, 1)}, {_ts(2024, 3, 31, 5)}), at({_ts(2024, 3, 30, 22)}, {_ts(2024, 3, 31, 4)}), at({_ts(2024, 4, 1, 1)}, {_ts(2024, 4, 9)})];""")
    assert result == [
        {"from": _ts(2024, 3, 31), "to": _ts(2024, 4, 1)},
        {"from": _ts(2024, 3, 30), "to": _ts(2024, 4, 1)},
        {"from": _ts(2024, 4, 1), "to": _ts(2024, 4, 2)},
    ]


def test_finer_bars_stand_next_to_coarse_ones_and_replace_every_bar_they_touch() -> None:
    fine = [{"ts": 7200 + i * 900, "value": 2, "step": {"seconds": 900}} for i in range(4)]
    result = _run(f"""(() => {{
      const item = {{areaId: 'a1', step: {{seconds: 3600}}, origin: 0, points: [0, 3600, 7200, 10800].map(ts => ({{ts, value: 8}}))}};
      const points = c.replaceBars(item, {json.dumps(fine)}, {{from: 7200, to: 10800}});
      return c.barLayout([{{...item, points}}, {{...item, points}}], ['s', 's']);
    }})()""")
    assert [bar[:2] for bar in result[0]] == [
        [0, 3600e3], [3600e3, 7200e3], *([7200e3 + i * 900e3, 8100e3 + i * 900e3] for i in range(4)), [10800e3, 14400e3],
    ]
    assert [bar[2:4] for bar in result[1]] == [[8, 16], [8, 16], *[[2, 4]] * 4, [8, 16]]


def test_the_step_stands_behind_the_name_of_an_area() -> None:
    call = """c.titles({areas: [{title: 'Strom'}, {title: ''}, {title: 'x'.repeat(90)}], notes: ['Σ je 1 Tag', 'Σ je 1 Tag', ''],
      plan: {left: 50, right: 10, grids: [{top: 24}, {top: 100}, {top: 200}]}, width: 400, fontSize: 12, measure: t => t.length * 7})"""
    names, steps = (lambda rows: (rows[:3], rows[3:]))(_run(call))
    assert [n["text"][:5] for n in names] == ["Strom", "", "xxxxx"] and [s["text"] for s in steps] == ["Σ je 1 Tag", "Σ je 1 Tag", ""]
    assert steps[0]["left"] == names[0]["left"] + 45 and steps[1]["left"] == names[1]["left"]
    assert names[0]["textStyle"]["width"] < names[2]["textStyle"]["width"] == 324
