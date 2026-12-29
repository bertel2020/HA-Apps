"""Schmale Charts mit drei oder mehr Einheiten zeigen je Seite nur eine Y-Achse, auf der Chart-Seite, der Kachel und der Karte."""

from __future__ import annotations

import json
import shutil

import pytest

from _paths import template_text
from test_chart_areas_page import A, B, C, D, _areas, _bar, _line, page  # noqa: F401
from test_chart_areas_tile import _tile

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

FOUR = [_bar(A), _line(C), _line(D, 40, "km/h", 2), _line(B, 3000, "W")]
OWN = {"series_style": {C: {"axis": "own"}, D: {"axis": "own"}}}

# Sichtbare Achsen, Kurvenfläche, Grenzen aller Achsen und Höhe der Punkte als Anteil der Kurvenfläche.
_LOOK = """
  const o = chart.getOption(), axes = chart.getModel().queryComponents({mainType: 'yAxis'}), box = chart.getModel().getComponent('grid', 0).coordinateSystem.getRect();
  return {axes: axes.filter((a) => a.get('show') !== false).map((a) => [a.get('name'), a.axis.position, a.get('offset')]), left: box.x, right: chart.getWidth() - box.x - box.width,
    extents: axes.map((a) => a.axis.scale.getExtent()), points: o.series.map((s, i) => chart.convertToPixel({seriesIndex: i}, s.data[3].slice(0, 2))[1]).map((y) => (y - box.y) / box.height),
    index: o.series.map((s) => s.yAxisIndex), zoom: (o.dataZoom || []).map((z) => [z.start, z.end]), selected: o.legend[0].selected%s};
"""
LOOK = _LOOK % ", hidden: page.surplusAxes, text: page.surplusAxesText"
TILE_LOOK = _LOOK % ""


def _width(px: int) -> str:
    """Die Chart-Seite in anderer Breite, wie nach dem Drehen des Handys; der Rahmen selbst kennt nur 1000 px."""
    return f"page.render.constructor('window.matchMedia = () => ({{matches: {str(px <= 640).lower()}}})')(); chartEl.clientWidth = {px}; Object.getPrototypeOf(chart).resize.call(chart, {{width: {px}, height: 400}});"


def _names(out: dict) -> list[str]:
    return [name for name, *_ in out["axes"]]


# ---- Chart-Seite ---------------------------------------------------------------------------------------------------

def test_four_units_on_a_phone_leave_one_axis_per_side(page) -> None:  # noqa: F811
    wide, _, phone = page(FOUR, LOOK, _width(375) + "page.render();", LOOK)
    assert phone["axes"] == [["kWh", "left", 0], ["°C", "right", 0]]
    assert phone["left"] < 90 and phone["right"] < 90 and 375 - phone["left"] - phone["right"] > 200
    assert phone["hidden"] == 2 and phone["text"] == "2 weitere Einheiten ohne Achse"
    # Die Serien hängen weiter an ihrer eigenen Achse, mit derselben Skala und Höhe.
    assert phone["index"] == [0, 1, 2, 3] and phone["extents"] == wide["extents"]
    assert phone["points"] == pytest.approx(wide["points"], abs=0.001)


def test_four_units_on_a_wide_screen_keep_four_axes(page) -> None:  # noqa: F811
    out = page(FOUR, LOOK)[0]
    assert _names(out) == ["kWh", "°C", "km/h", "W"] and out["hidden"] == 0
    assert [side for _, side, _ in out["axes"]] == ["left", "right", "left", "right"]
    assert out["axes"][2][2] > 0 and out["axes"][3][2] > 0


@pytest.mark.parametrize(("px", "count"), [(640, 2), (641, 4)])
def test_the_limit_is_640_pixels(page, px, count) -> None:  # noqa: F811
    assert len(page(FOUR, _width(px) + "page.render();", LOOK)[1]["axes"]) == count


def test_two_units_on_a_phone_stay_as_they_are(page) -> None:  # noqa: F811
    out = page(FOUR[:2], _width(375) + "page.render();", LOOK)[1]
    assert _names(out) == ["kWh", "°C"] and out["hidden"] == 0


def test_a_third_unit_is_named_in_the_singular(page) -> None:  # noqa: F811
    assert page(FOUR[:3], _width(375) + "page.render();", LOOK)[1]["text"] == "1 weitere Einheit ohne Achse"


def test_turning_the_phone_chooses_again_and_keeps_zoom_and_legend(page) -> None:  # noqa: F811
    before = "chart.dispatchAction({type: 'dataZoom', start: 20, end: 60}); chart.dispatchAction({type: 'legendUnSelect', name: 'Wind'});"
    wide, *_, narrow, _, again = page(FOUR, LOOK, before, _width(375) + "page.resizeChart();", LOOK, _width(1000) + "page.resizeChart();", LOOK)
    assert _names(narrow) == ["kWh", "°C"] and narrow["hidden"] == 2 and narrow["left"] < 90 and narrow["right"] < 90
    assert again["axes"] == wide["axes"] and again["hidden"] == 0
    assert (again["left"], again["right"]) == (wide["left"], wide["right"])
    for out in (narrow, again):
        assert out["zoom"] == [[20, 60]] and out["selected"]["Wind"] is False


def test_own_axes_count_like_units(page) -> None:  # noqa: F811
    series = [_line(A, 10), _line(C), _line(D, 30)]
    out = page(series, _width(375) + "page.render();", LOOK, saved=OWN)[1]
    assert len(out["axes"]) == 2 and out["hidden"] == 1


_ALL = "const o = chart.getOption(); return {y: o.yAxis.map((a) => [a.type, a.show !== false]), x: o.xAxis.map((a) => [a.type, a.show !== false]), hidden: page.surplusAxes};"


def test_areas_and_horizontal_bars_keep_all_axes(page) -> None:  # noqa: F811
    areas = page(FOUR, _width(375) + "page.render(); page.resizeChart();", _ALL, saved=_areas(a="a1", c="a1", d="a1", b="a2"))[1]
    assert [show for _, show in areas["y"]] == [True] * 4 and areas["hidden"] == 0
    bars = [_bar(A), _bar(B, unit="W"), _bar(D, unit="km/h")]
    flat = page(bars, _width(375) + "page.render(); page.resizeChart();", _ALL, saved={"resolution_preset": "full", "horizontal": True})[1]
    assert flat["x"] == [["value", True]] * 3 and flat["y"] == [["category", True]] and flat["hidden"] == 0


def test_percent_and_duration_axes_keep_their_scale(page) -> None:  # noqa: F811
    series = [_bar(A), _bar(B, 3), _line(C, 3600, "", aggregation_type="switch"), _line(D, 40, "km/h", 2)]
    code = "return chart.getModel().queryComponents({mainType: 'yAxis'}).map((a) => [a.get('show') !== false, a.axis.getViewLabels().map((l) => l.formattedLabel).pop()]);"
    out = page(series, _width(375) + "page.render();", code, saved={"stacked": True, "normalize": True})[1]
    assert [show for show, _ in out] == [True, True, False]
    assert out[0][1] == "100 %" and out[1][1].endswith("h")


def test_the_page_shows_the_hint_below_the_chart() -> None:
    html = template_text("chart_editor.html")
    assert 'x-show="hasData && surplusAxes" x-cloak x-text="surplusAxesText"' in html
    assert html.index('id="chart"') < html.index("surplusAxesText") < html.index('class="chart-legend"')


# ---- Kachel und Karte ----------------------------------------------------------------------------------------------

def test_a_narrow_tile_leaves_one_axis_per_side_and_a_wide_one_all() -> None:
    wide, phone = _tile(FOUR, TILE_LOOK, width=1000), _tile(FOUR, TILE_LOOK, width=375)
    assert _names(wide) == ["kWh", "°C", "km/h", "W"]
    assert phone["axes"] == [["kWh", "left", 0], ["°C", "right", 0]]
    assert phone["left"] < 70 and phone["right"] < 70
    assert phone["extents"] == wide["extents"] and phone["points"] == pytest.approx(wide["points"], abs=0.001)
    assert _names(_tile(FOUR[:2], TILE_LOOK, width=375)) == ["kWh", "°C"]


def test_a_narrow_tile_on_a_wide_screen_keeps_all_axes() -> None:
    desktop = "ctx.matchMedia = () => ({matches: false}); draw(); "
    out = _tile(FOUR, desktop + TILE_LOOK, width=375)
    assert _names(out) == ["kWh", "°C", "km/h", "W"]


def test_a_resized_tile_chooses_again() -> None:
    resize = "chart.resize({width: %d, height: 400});"
    wide = _tile(FOUR, TILE_LOOK, width=1000)
    assert _tile(FOUR, resize % 375 + TILE_LOOK, width=1000) == _tile(FOUR, TILE_LOOK, width=375)
    assert _tile(FOUR, resize % 1000 + TILE_LOOK, width=375) == wide
    # Danach mit zwei Einheiten neu gezeichnet: Die alte Wahl gilt nicht weiter.
    two = "draw({series: series.slice(0, 2)});" + resize % 375 + "return chart.getOption().yAxis.map((a) => a.show !== false);"
    assert _tile(FOUR, two, width=1000) == [True, True]


def test_a_narrow_tile_with_areas_or_horizontal_bars_keeps_all_axes() -> None:
    code = "const o = chart.getOption(); return [o.xAxis, o.yAxis].map((list) => list.filter((a) => a.show !== false).length);"
    assert _tile(FOUR, code, width=375, saved=_areas(a="a1", c="a1", d="a1", b="a2")) == [2, 4]
    bars = [_bar(A), _bar(B, unit="W"), _bar(D, unit="km/h")]
    assert _tile(bars, code, width=375, saved={"resolution_preset": "full", "horizontal": True}) == [3, 1]


def test_the_tooltip_of_a_narrow_tile_still_names_all_units() -> None:
    code = "const at = data.window_start * 1000 + 30 * 3600e3; return chart.getOption().tooltip[0].formatter([{seriesIndex: 0, axisValue: at, marker: '', seriesName: 'PV', data: [at, 1, 'kWh', null, false]}]);"
    html = json.dumps(_tile(FOUR, code, width=375), ensure_ascii=False)
    assert all(unit in html for unit in ("kWh", "°C", "km/h", " W"))


# ---- Datumsangaben unter dem Chart ---------------------------------------------------------------------------------

# Abstände der Datumsangaben in Pixeln und der gesetzte Mindestabstand.
DATES = r"""
  const box = (el) => { const b = el.getBoundingRect().clone(); b.applyTransform(el.transform || [1, 0, 0, 1, 0, 0]); return b; };
  const dates = chart.getZr().storage.getDisplayList(true).filter((el) => el.style && /^\d\d\.\d\d\.$/.test(el.style.text)).map((el) => [box(el), el.style.text]).sort((a, b) => a[0].x - b[0].x);
  return {texts: dates.map(([, text]) => text), gaps: dates.slice(1).map(([b], i) => b.x - dates[i][0].x - dates[i][0].width),
    margin: chart.getOption().xAxis.map((a) => a.axisLabel.minMargin ?? null)};
"""


@pytest.mark.parametrize("saved", [{}, _areas(a="a1", c="a2")])
def test_the_dates_of_a_week_keep_a_gap_on_a_phone(page, saved) -> None:  # noqa: F811
    wide, _, phone = page(FOUR[:2], DATES, _width(375) + "page.render();", DATES, saved=saved)
    assert len(wide["texts"]) == 7 and set(wide["margin"]) == {None}
    assert len(phone["texts"]) >= 2 and min(phone["gaps"]) >= 7.9


@pytest.mark.parametrize("width", [260, 300, 340, 600])
def test_the_dates_of_a_week_keep_a_gap_on_a_tile(width) -> None:
    out = _tile(FOUR[:2], DATES, width=width)
    assert len(out["texts"]) >= 2 and min(out["gaps"]) >= 7.9


def test_the_dates_on_a_wide_tile_stay_as_they_are() -> None:
    out = _tile(FOUR[:2], DATES, width=1000)
    assert len(out["texts"]) == 7 and out["margin"] == [None]
