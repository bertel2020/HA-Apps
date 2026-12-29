"""Charts mit vielen Serien: in Blöcken geladen, Teilausfall mit Nachladen, kurzer Tooltip und gestrichelte Linien ab der
neunten Serie, auf der Chart-Seite, der Kachel und der Karte."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from _paths import APP, APP_JS, template_text
from test_chart_areas_page import C, _line, page  # noqa: F401
from test_chart_areas_tile import _tile

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

ROOT = Path(__file__).resolve().parents[1]
IDS = [f"sensor.viele_{i:02d}" for i in range(24)]
FAIL = "for (const id of %s) net.status[id] = %d; page.load();"
STATE = """return {asked: net.asked.splice(0).map((ids) => ids.length), series: page.series.map((s) => s.entity_id), missing: page.missingIds,
  limited: page.limitedIds, error: page.loadError, loading: page.loading, text: page.missingText};"""


def _lines(count: int) -> list[dict]:
    return [_line(entity, 10 + i, hours=6) for i, entity in enumerate(IDS[:count])]


def _areas(count: int, first: int) -> dict:
    """Die ersten `first` Serien im ersten Bereich, der Rest im zweiten."""
    areas = [{"id": "a1", "title": "Oben", "height": "m"}, {"id": "a2", "title": "Unten", "height": "m"}]
    return {"chart_areas": {"areas": areas, "members": {entity: "a1" if i < first else "a2" for i, entity in enumerate(IDS[:count])}}}


@pytest.fixture(autouse=True)
def _known(client):
    from app.main import index

    for entity in IDS:
        index.get_or_create_entity(entity, "sensor", "measurement", "°C")


# ---- Chart-Seite ---------------------------------------------------------------------------------------------------

def test_the_page_loads_24_series_in_blocks(page) -> None:  # noqa: F811
    out = page(_lines(24), STATE)[0]
    assert out["asked"] == [10, 10, 4] and out["series"] == IDS
    assert out["missing"] == [] and out["error"] is False


def test_a_failed_block_leaves_the_rest_and_the_retry_loads_only_the_missing(page) -> None:  # noqa: F811
    out = page(_lines(24), FAIL % (json.dumps([IDS[12]]), 502), STATE + "", "net.status = {}; page.retryMissing();", STATE)
    broken, repaired = out[1], out[3]
    assert broken["series"] == IDS[:10] + IDS[20:] and broken["missing"] == IDS[10:20]
    assert broken["text"] == "10 von 24 Serien nicht geladen" and broken["error"] is False and broken["loading"] is False
    assert repaired["asked"] == [10] and repaired["series"] == IDS and repaired["missing"] == []


def test_a_silent_reload_keeps_the_old_values_of_a_failed_block(page) -> None:  # noqa: F811
    out = page(_lines(24), f"net.status[{json.dumps(IDS[12])}] = 503; page.load({{silent: true}});", STATE)[1]
    assert out["series"] == IDS and out["missing"] == IDS[10:20]


def test_too_many_raw_values_get_their_own_hint_and_no_retry(page) -> None:  # noqa: F811
    out = page(_lines(24), FAIL % (json.dumps([IDS[12]]), 413), STATE)[1]
    assert out["missing"] == [] and out["limited"] == IDS[10:20]
    everything = page(_lines(24), FAIL % (json.dumps(IDS), 502), STATE)[1]
    assert everything["error"] is True and everything["missing"] == []


def test_the_page_names_the_missing_series_with_a_button() -> None:
    html = template_text("chart_editor.html")
    block = html.split('class="hint hint-status chart-missing"', 1)[1].split("</p>", 1)[0]
    assert 'role="status"' in html.split("chart-missing", 1)[1][:80]
    assert 'x-text="missingText"' in block and '@click="retryMissing()"' in block and "Erneut versuchen" in block


# ---- Kurzer Tooltip ------------------------------------------------------------------------------------------------

# Zeiger in einen Bereich halten und den Text des Tooltips lesen.
_HOVER = """
  const at = (%s + 30 * 3600) * 1000, g = chart.getOption().grid[%d];
  const x = chart.convertToPixel({xAxisIndex: %d}, at), y = g.top + g.height / 2;
  chart.getZr().handler.mousemove({zrX: x, zrY: y, event: {}, preventDefault() {}});
  const html = chart.getOption().tooltip[0].formatter([{seriesIndex: 0, axisValue: at, data: [at, 1]}]);
  return html.replace(/<\\/div>/g, '|').replace(/<[^>]*>/g, ' ').replace(/ +/g, ' ').split('|').map((l) => l.trim()).filter(Boolean);
"""


def _hover(source: str, area: int) -> str:
    return _HOVER.replace("\\\\", "\\") % (source, area, area)


def test_up_to_eight_series_the_tooltip_names_every_area(page) -> None:  # noqa: F811
    text = page(_lines(8), _hover("page.windowStart", 1), saved=_areas(8, 3))[0]
    assert "Oben" in text and "Unten" in text and len(text) == 1 + 2 + 8


@pytest.mark.parametrize(("area", "title", "own"), [(0, "Oben", 3), (1, "Unten", 6)])
def test_from_nine_series_only_the_area_under_the_pointer(page, area, title, own) -> None:  # noqa: F811
    text = page(_lines(9), _hover("page.windowStart", area), saved=_areas(9, 3))[0]
    assert text[1] == title and len(text) == 1 + 1 + own + 1
    assert text[-1] == f"+{9 - own} in anderen Bereichen — Klick auf eine freie Stelle: Alle anzeigen"
    tile = _tile(_lines(9), "ctx.TooltipHold.attach(chart); draw();" + _hover("data.window_start", area), saved=_areas(9, 3))
    assert tile[1] == title and len(tile) == 1 + 1 + own + 1 and tile[-1] == f"+{9 - own} in anderen Bereichen"


def test_a_click_beside_the_lines_lists_all_series_of_that_time(page) -> None:  # noqa: F811
    click = """
      const g = chart.getOption().grid[0], x = chart.convertToPixel({xAxisIndex: 0}, (page.windowStart + 30 * 3600) * 1000), y = g.top + g.height - 3;
      const h = chart.getZr().handler, e = {zrX: x, zrY: y, event: {button: 0, preventDefault() {}}, preventDefault() {}};
      h.mousemove(e); chart.getOption().tooltip[0].formatter([{seriesIndex: 0, axisValue: 0, data: [0, 1]}]);
      h.mousedown(e); h.mouseup(e); h.click(e);"""
    picked = "return page.pick && page.pick.rows.length;"
    # Die Achse beginnt bei null, unten im Bereich ist Platz.
    many = page(_lines(9), click, picked, saved={**_areas(9, 3), "dynamic_y_axis": False})
    assert many[1] == 9
    assert page(_lines(8), click, picked, saved={**_areas(8, 3), "dynamic_y_axis": False})[1] is None


# ---- Gestrichelt ab der neunten Serie --------------------------------------------------------------------------------

def test_a_repeated_palette_colour_is_dashed_within_its_area(page) -> None:  # noqa: F811
    look = "return chart.getOption().series.filter((s) => s.type === 'line' && s.lineStyle).map((s) => s.lineStyle.type || 'solid');"
    assert page(_lines(10), look)[0] == ["solid"] * 8 + ["dashed"] * 2
    assert _tile(_lines(10), look) == ["solid"] * 8 + ["dashed"] * 2
    # Eine selbst gewählte Farbe bleibt durchgezogen.
    assert page(_lines(10), look, saved={"series_colors": {IDS[8]: "palette:0"}})[0] == ["solid"] * 9 + ["dashed"]


def test_the_colour_counts_per_area_and_by_the_whole_selection() -> None:
    code = """const A = require(process.argv[1]); const ids = [...'abcdefghijkl'];
      const run = (value, n) => [...A.dashed(value, ids.slice(0, n), 8, (id) => ids.indexOf(id) % 8, (id) => id === 'k')].join('');
      const two = (first) => ({areas: [{id: 'a1'}, {id: 'a2'}], members: Object.fromEntries(ids.map((id, i) => [id, i < first ? 'a1' : 'a2']))});
      console.log(JSON.stringify([run({}, 8), run({}, 12), run(two(5), 12), run(two(1), 12)]));"""
    run = subprocess.run(["node", "-e", code, str(APP_JS / "chart-areas.js")], capture_output=True, text=True, timeout=30, check=True)
    # i, j, l wiederholen die Farben von a, b, d; k hat eine eigene. Im zweiten Bereich sind a bis e nicht vergeben.
    assert json.loads(run.stdout) == ["", "ijl", "", "jl"]


# ---- Kachel ---------------------------------------------------------------------------------------------------------

_FETCH = r"""
const fs = require('fs');
globalThis.window = globalThis; globalThis.document = {documentElement: {dataset: {tz: 'Europe/Berlin'}}, body: {}};
window.ZA_FORMAT = 'de-DE'; window.ZA_NUMBER_FORMAT = 'de-DE'; globalThis.getComputedStyle = () => ({getPropertyValue: () => ''});
const [dir, spec] = JSON.parse(fs.readFileSync(0, 'utf8'));
for (const n of ['server-time', 'i18n', 'html-escape', 'number-format', 'tooltip-hold', 'period-navigation', 'state-entities', 'chart-areas', 'series-loader', 'chart-tile-render'])
  (0, eval)(fs.readFileSync(`${dir}/${n}.js`, 'utf8'));
const asked = [], bad = new Set([spec.probe]);
globalThis.fetch = async (url) => {
  const ids = new URL(url, 'http://x').searchParams.get('entity_ids').split(',');
  asked.push(ids.length);
  if (ids.some((id) => bad.has(id))) return {ok: false, status: 502};
  return {ok: true, status: 200, json: async () => ({window_start: 1, window_end: 2, period_end: 3, series: ids.map((id) => ({entity_id: id, points: []}))})};
};
(async () => {
  const s = ChartTileRender.readSpec(spec);
  const first = await ChartTileRender.fetchChartData(s, {});
  bad.clear(); const before = asked.splice(0);
  const again = await ChartTileRender.fetchChartData(s, {have: first});
  console.log(JSON.stringify({before, failed: first.failed, count: first.series.length, asked, ids: again.series.map((x) => x.entity_id), left: again.failed}));
})();
"""


def test_the_tile_loads_in_blocks_and_fetches_only_the_missing_again() -> None:
    from test_chart_areas_tile import _spec

    run = subprocess.run(["node", "-e", _FETCH], input=json.dumps([str(APP_JS), {**_spec(_lines(24)), "probe": IDS[12]}]),
                         capture_output=True, text=True, timeout=30, check=False)
    assert run.returncode == 0, run.stderr[-1500:]
    out = json.loads(run.stdout)
    assert out["before"] == [10, 10, 4] and out["failed"] == IDS[10:20] and out["count"] == 14
    assert out["asked"] == [10] and out["ids"] == IDS and out["left"] == []


def test_the_tile_shows_the_hint_beside_its_link_and_reuses_the_retry_button() -> None:
    tiles = (APP / "static/js/dashboard-tiles.js").read_text(encoding="utf-8")
    body = tiles.split("function showMissing(el, data) {", 1)[1].split("\n  }\n", 1)[0]
    assert "tile.appendChild(note);" in body and "renderTile(el, {quiet: true, have: data});" in body
    assert "tile?.classList.remove('has-missing');" in tiles
    for template in ("dashboard_detail.html", "entities.html", "chart_editor.html"):
        html = template_text(template)
        assert html.index("js/series-loader.js") < html.index("js/chart-tile-render.js"), template


# ---- Karte ----------------------------------------------------------------------------------------------------------

def test_the_card_has_the_hint_in_every_language() -> None:
    card = (ROOT / "custom_components/zeitarchiv/frontend/zeitarchiv-card.js").read_text(encoding="utf-8")
    assert card.count("    missingSeries: '") == card.count("    limitedSeries: '") == card.count("    staleError: '") == 8
    assert "this._showMissing(result);" in card
