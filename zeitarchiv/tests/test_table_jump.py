"""Klick auf einen Tabellenwert öffnet die Entität im Zeitraum der Spalte (ROADMAP 1.104, P4).

Die Zuordnung wird gegen die Fenster des Servers geprüft, die Zellen auf der gerenderten Tabellen-Seite mit ihrem Skript in node."""

from __future__ import annotations

import itertools
import json
import re
import shutil
from datetime import datetime

import pytest

from _paths import APP_JS, PAGE_CSS, template_text
from app.chart_period import entity_start_period
from app.storage.query import _shift_year, _window
from test_period_jump import CHART, ENTITY, NOW, TZ, _jump, _node, _opened, _popup

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

NOW_MS = int(NOW.timestamp() * 1000)


def _column_window(range_key: str, offset: int = 0, yoy: bool = False, now: datetime = NOW) -> tuple[datetime, datetime]:
    start, end, _natural = _window(range_key, now, offset)
    return (_shift_year(start, -1), _shift_year(end, -1)) if yoy else (start, end)


# ---- Zuordnung ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("now", [NOW, datetime(2026, 10, 25, 23, 30, tzinfo=TZ), datetime(2026, 3, 29, 3, 10, tzinfo=TZ), datetime(2027, 1, 1, 0, 1, tzinfo=TZ)])
def test_a_column_opens_its_own_period(now) -> None:
    columns = list(itertools.product(("hour", "day", "week", "month", "year", "decade"), (0, -1, -2, -5)))
    now_ms = int(now.timestamp() * 1000)
    periods = _jump(*[["forPeriod", key, _column_window(key, offset, now=now)[0].timestamp() * 1000, now_ms] for key, offset in columns])
    for (key, offset), period in zip(columns, periods, strict=True):
        opened = entity_start_period(period["range"], period["date"], period.get("offset"), now)
        # Der Beginn statt des Versatzes: in der übersprungenen Stunde der Zeitumstellung meinen zwei Versätze dieselbe.
        assert opened[0] == key and _window(key, now, opened[1])[0].timestamp() == _column_window(key, offset, now=now)[0].timestamp()


def test_a_quarter_opens_its_year() -> None:
    periods = _jump(*[["forPeriod", "quarter", _column_window("quarter", offset)[0].timestamp() * 1000, NOW_MS] for offset in range(0, -6, -1)])
    assert [(p["range"], p["date"][:4]) for p in periods] == [("year", "2026")] * 4 + [("year", "2025")] * 2


def test_a_year_over_year_column_opens_the_year_before() -> None:
    keys = ("hour", "day", "week", "month", "quarter", "year", "decade")
    periods = _jump(*[["forPeriod", key, _column_window(key, 0, True)[0].timestamp() * 1000, NOW_MS] for key in keys])
    opened = [entity_start_period(p["range"], p["date"], p.get("offset"), NOW) for p in periods]
    starts = [_window(key, NOW, offset)[0].replace(tzinfo=None) for key, offset, _day in opened]
    assert starts == [
        datetime(2025, 12, 27, 14), datetime(2025, 12, 27),
        # Das Fenster beginnt am Sonntag, 21.12.2025: die Kalenderwoche, in der sechs seiner sieben Tage liegen.
        datetime(2025, 12, 22), datetime(2025, 12, 1), datetime(2025, 1, 1), datetime(2025, 1, 1),
        # 2019 bis 2028: das Jahrzehnt, in dem neun seiner zehn Jahre liegen.
        datetime(2020, 1, 1)]


def test_without_a_fixed_period_there_is_no_target() -> None:
    assert _jump(["forPeriod", "month", None, NOW_MS], ["forPeriod", "all", NOW_MS, NOW_MS], ["forPeriod", "day", NOW_MS + 86_400_000, NOW_MS],
                 ["forPeriod", "toString", NOW_MS, NOW_MS]) == [None] * 4


# ---- HTML der Kacheln und der Karte ------------------------------------------------------------------

_RENDER = r"""
const fs = require('fs'), vm = require('vm');
globalThis.window = globalThis; globalThis.document = {documentElement: {lang: 'de'}}; globalThis.ZA_FORMAT = 'de-DE';
globalThis.t = (s, p) => s.replace(/\{(\w+)\}/g, (m, k) => (p && k in p ? p[k] : m));
globalThis.ServerTime = {withZone: (o) => o, parts: () => ({year: 2026, month: 12, day: 1})};
for (const f of ['number-format', 'html-escape', 'table-compute', 'table-tile-render']) vm.runInThisContext(fs.readFileSync(`%s/${f}.js`, 'utf8'));
const cell = (value) => ({value, unit: 'kWh'});
const cols = [{label: 'Dez', range_key: 'month', offset: 0, decimals: '1', heatmap: true}, {label: 'Nov', range_key: 'month', offset: -1, decimals: '1', width: 90}];
const rows = [{row_type: 'entity', label: 'PV', entity_ids: ['sensor.a']}, {row_type: 'formula', label: 'F', formula: 'A', accent: true}];
const values = [[cell(12.5), cell(3)], [cell(10), cell(2)]];
const args = {visibleCols: cols, allRows: rows, visibleRowIndexes: [0, 1], visibleRows: rows, values, allValues: values, windowStarts: [1, 2], windowEnds: [3, 4],
  isCurrent: [true, false], elapsedSeconds: [null, null], rowSums: [cell(22.5), cell(5)], sumOverlapping: false};
const html = (transpose, editor) => TableTileRender.buildHtml({...args, style: {show_row_sum: true, show_deviation: true, transpose}, ...(editor ? {editor} : {})});
const link = (row, col) => (row.row_type === 'entity' && col === cols[1] ? {href: '/x/entities/a?range=month&date="><b>', key: '"<k>'} : null);
console.log(JSON.stringify([false, true].map((tr) => ({plain: html(tr), off: html(tr, {valueLink: () => null}), on: html(tr, {valueLink: link}), jump: typeof PeriodJump}))));
""" % APP_JS


def test_tiles_and_the_card_get_no_links() -> None:
    for case in _node(_RENDER):
        assert case["jump"] == "undefined"
        assert "<a" not in case["plain"] and case["plain"] == case["off"]
        assert '<span class="tbl-cell"><span class="tbl-cell-number"><span class="tbl-number-whole">12</span>' in case["plain"]
    for name in ("dashboard-tiles.js", "table-tile-render.js", "table-compute.js"):
        assert "PeriodJump" not in (APP_JS / name).read_text(encoding="utf-8")
    assert "valueLink" not in (APP_JS / "dashboard-tiles.js").read_text(encoding="utf-8")


def test_a_link_only_replaces_the_wrapper_of_the_number() -> None:
    for case in _node(_RENDER):
        links = re.findall(r"<a [^>]*>", case["on"])
        assert links == ['<a class="tbl-cell value-jump" href="/x/entities/a?range=month&amp;date=&quot;&gt;&lt;b&gt;" data-jump="&quot;&lt;k&gt;">']
        assert re.sub(r"<a [^>]*>(.*?)</a>", r'<span class="tbl-cell">\1</span>', case["on"]) == case["plain"]


# ---- Tabellen-Seite ----------------------------------------------------------------------------------

_PAGE = r"""
const vm = require('vm'), fs = require('fs');
const {dir, inline, href, reply, steps, embedded, now} = JSON.parse(fs.readFileSync(0, 'utf8'));
const log = [], RealDate = Date;
let clock = now;
const url = new URL(href, 'http://x');
const location = {get href() { return url.href; }, set href(to) { log.push(['go', to]); }, get origin() { return url.origin; }, get search() { return url.search; }, get pathname() { return url.pathname; }};
const root = {dataset: {tz: 'Europe/Berlin'}, lang: 'de', isConnected: true, addEventListener() {}};
const ctx = {console, URL, URLSearchParams, Intl, location, setInterval: () => 0, clearInterval() {}, setTimeout: () => 0, ZA_FORMAT: 'de-DE', ZA_NUMBER_FORMAT: 'de-DE',
  ResizeObserver: class { observe() {} }, Alpine: {$data: () => ({})},
  document: {documentElement: root, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null, readyState: 'complete'},
  fetch: async () => ({ok: true, json: async () => JSON.parse(JSON.stringify(reply))})};
ctx.Date = class extends RealDate { constructor(...a) { super(...(a.length ? a : [clock])); } static now() { return clock; } };
ctx.window = ctx; ctx.globalThis = ctx; ctx.addEventListener = () => {};
ctx.parent = embedded ? {postMessage: (m, to) => log.push(['message', m, to])} : ctx;
vm.createContext(ctx);
for (const n of ['server-time', 'i18n', 'html-escape', 'number-format', 'period-navigation', 'period-jump', 'table-compute', 'table-tile-render']) vm.runInContext(fs.readFileSync(`${dir}/${n}.js`, 'utf8'), ctx);
vm.runInContext(inline, ctx);
vm.runInContext(fs.readFileSync(`${dir}/pages/table_editor.js`, 'utf8'), ctx);
const page = vm.runInContext('tableEditor()', ctx);
Object.defineProperties(page, {$nextTick: {value: () => {}}, $watch: {value: () => {}}, $refs: {value: {}}, $root: {value: root}});
const grid = () => page.rows.map((row) => page.columns.map((col) => (page.valueLink(row, col) || {}).href || null));
const act = {
  grid() { log.push(['grid', grid()]); },
  html(transpose) { page.style.transpose = transpose; log.push(['html', page.transposedHtml()]); },
  set(key, value) { page[key] = value; },
  wait(ms) { clock += ms; },
  click(r, c, e = {}) {
    const link = page.valueLink(page.rows[r], page.columns[c]);
    const a = link && {dataset: {jump: link.key}, href: link.href, getAttribute: () => a.href, setAttribute: (_n, v) => { a.href = v; }};
    let prevented = false;
    page.openValue({type: 'click', button: 0, target: {closest: (s) => (s.includes('data-jump') ? a : null)}, preventDefault() { prevented = true; }, ...e});
    log.push(['click', a && a.href, prevented]);
  },
};
(async () => {
  await page.load();
  for (const [name, ...args] of steps) await act[name](...args);
  console.log(JSON.stringify(log));
})().catch((e) => { console.error(e); process.exit(1); });
"""

_number = itertools.count(1)
MONTHS = [{"label": "", "range_key": "month", "offset": 0}, {"label": "", "range_key": "month", "offset": -1}]
PV = {"label": "Max", "row_type": "entity", "entity_ids": ["sensor.cell_a"]}


@pytest.fixture()
def table(client, monkeypatch):
    from app.main import index

    monkeypatch.setattr("app.main.TZ", TZ)
    for name in ("a", "b", "s"):
        index.get_or_create_entity(f"sensor.cell_{name}", "sensor", "total_increasing", "kWh")
        index.set_config(f"sensor.cell_{name}", custom_name=f"Haus <b>{name}</b>")

    def play(columns: list[dict], rows: list[dict], *steps, query: str = "", empty: tuple = (), kind: str = "counter", **options) -> list:
        response = client.post("/tables", json={"name": f"Sprung {next(_number)}", "columns": columns, "rows": rows, "style": {}})
        assert response.status_code == 200, response.text
        page = client.get(f"/tables/{response.json()['id']}{query}")
        inline = next(s for s in re.findall(r"<script>(.*?)</script>", page.text, re.S) if "const TABLE_ID" in s)
        reply = []
        for ci, column in enumerate(columns):
            start, end = _column_window(column["range_key"], column.get("offset", 0), column.get("year_over_year", False))
            series = [{"entity_id": f"sensor.cell_{n}", "unit": "kWh", "aggregation_type": kind,
                       "aggregates": dict.fromkeys(("auto", "sum", "avg", "min", "max", "last"), None if (n, ci) in empty else 0 if n == "s" else 5)} for n in "abs"]
            reply.append({"series": series, "window_start": start.timestamp(), "window_end": end.timestamp(), "is_current": column.get("offset", 0) == 0})
        return _node(_PAGE, {"dir": str(APP_JS), "inline": inline, "href": f"/tables/1{query}", "reply": {"columns": reply}, "steps": steps, "now": NOW_MS, **options})

    return play


DEC, NOV = "/entities/sensor.cell_a?range=month&date=2026-12-27", "/entities/sensor.cell_a?range=month&date=2026-11-16"


def test_the_value_of_one_entity_links_to_the_period_of_its_column(table) -> None:
    columns = [{"label": "", "range_key": key, **extra} for key, extra in (
        ("hour", {"offset": -1}), ("day", {}), ("day", {"offset": -1}), ("week", {"offset": -1}), ("month", {"offset": -2}), ("quarter", {"offset": -1}),
        ("year", {}), ("decade", {"offset": -1}), ("month", {"year_over_year": True}), ("day", {"offset": -1, "year_over_year": True}))]
    [[_, [hrefs]]] = table(columns, [PV], ["grid"])
    assert _opened([["go", href] for href in hrefs]) == [("sensor.cell_a", key, datetime(*start)) for key, start in (
        ("hour", (2026, 12, 27, 13)), ("day", (2026, 12, 27)), ("day", (2026, 12, 26)), ("week", (2026, 12, 14)), ("month", (2026, 10, 1)), ("year", (2026, 1, 1)),
        ("year", (2026, 1, 1)), ("decade", (2010, 1, 1)), ("month", (2025, 12, 1)), ("day", (2025, 12, 26)))]


def test_only_cells_with_one_entity_and_a_value_are_links(table) -> None:
    rows = [
        PV, *({**PV, "aggregation": a} for a in ("min", "max", "sum", "avg", "last")), {**PV, "display_format": "duration"},
        {"label": "Null", "row_type": "entity", "entity_ids": ["sensor.cell_s"]},
        {"label": "Trenner", "row_type": "separator", "show_label": True},
        {"label": "Anteil", "row_type": "entity", "entity_ids": ["sensor.cell_a"], "percent_of_total": True},
        {"label": "Gruppe", "row_type": "group", "entity_ids": ["sensor.cell_a", "sensor.cell_b"]},
        {"label": "Gruppe 1", "row_type": "group", "entity_ids": ["sensor.cell_a"]},
        {"label": "Formel", "row_type": "formula", "formula": "A*2"}, {"label": "Fest", "row_type": "formula", "formula": "5"},
        {"label": "Summe", "row_type": "summary", "aggregation": "sum"},
        {"label": "Leer", "row_type": "entity", "entity_ids": ["sensor.cell_b"]},
    ]
    [[_, grid]] = table(MONTHS, rows, ["grid"], empty=(("b", 0), ("b", 1)))
    zero = [href.replace("cell_a", "cell_s") for href in (DEC, NOV)]
    assert grid == [[DEC, NOV]] * 7 + [zero] + [[None, None]] * 8


def test_one_empty_period_has_no_link(table) -> None:
    [[_, grid]] = table(MONTHS, [PV], ["grid"], empty=(("a", 0),))
    assert grid == [[None, NOV]]


def test_state_entities_open_their_period(table) -> None:
    [[_, grid]] = table(MONTHS, [{**PV, "aggregation": "last"}], ["grid"], kind="state")
    assert grid == [[DEC, NOV]]


def test_editing_switches_the_links_off(table) -> None:
    log = table(MONTHS, [PV], ["grid"], ["html", True], ["set", "editing", False], ["grid"], query="?edit=1")
    assert log[0][1] == [[None, None]] and "value-jump" not in log[1][1] and log[2][1] == [[DEC, NOV]]


def test_the_transposed_table_has_the_same_links(table) -> None:
    rows = [PV, {"label": "Formel", "row_type": "formula", "formula": "A*2"}, {"label": "b", "row_type": "entity", "entity_ids": ["sensor.cell_b"]}]
    log = table(MONTHS, rows, ["grid"], ["html", True])
    found = [href.replace("&amp;", "&") for href in re.findall(r'<a class="tbl-cell value-jump" href="([^"]*)"', log[1][1])]
    assert found == [row[ci] for ci in (0, 1) for row in log[0][1] if row[ci]]
    assert '<a href="/entities/sensor.cell_a">Max</a>' in log[1][1]  # der Name bleibt ein Link auf die Entität


def test_on_the_page_the_browser_follows_the_link(table) -> None:
    assert table(MONTHS, [PV], ["click", 0, 1]) == [["click", NOV, False]]
    assert table(MONTHS, [PV], ["click", 0, 1], query="?popup=1") == [["click", NOV, False]]  # als eigener Tab geöffnet


def test_the_popup_asks_the_dashboard_and_names_the_entity(table) -> None:
    message = {"zaPopupOpen": {"href": NOV, "title": "Haus <b>a</b>"}}
    assert table(MONTHS, [PV], ["click", 0, 1], query="?popup=1", embedded=True) == [["message", message, "http://x"], ["click", NOV, True]]


@pytest.mark.parametrize("event", [{"ctrlKey": True}, {"metaKey": True}, {"shiftKey": True}, {"altKey": True}, {"type": "auxclick", "button": 1}, {"type": "contextmenu"}])
def test_modifiers_stay_with_the_browser(table, event) -> None:
    assert table(MONTHS, [PV], ["click", 0, 1, event], query="?popup=1", embedded=True) == [["click", NOV, False]]


def test_an_hour_stays_the_same_hour_on_an_old_page(table) -> None:
    hour = [{"label": "", "range_key": "hour", "offset": -1}]
    log = table(hour, [PV], ["grid"], ["wait", 2 * 3_600_000], ["click", 0, 0])
    assert log[0][1] == [["/entities/sensor.cell_a?range=hour&date=2026-12-27&offset=-1"]]
    assert log[1] == ["click", "/entities/sensor.cell_a?range=hour&date=2026-12-27&offset=-3", False]


def test_the_page_wires_both_orientations() -> None:
    html = template_text("table_editor.html")
    assert '<a class="tbl-cell value-jump" :href="valueLink(row, col)?.href ?? null" :data-jump="valueLink(row, col)?.key ?? null">' in html
    assert '@click="openValue($event)" @auxclick="openValue($event)" @contextmenu="openValue($event)"' in html
    assert html.index("js/period-navigation.js") < html.index("js/period-jump.js") < html.index("js/pages/table_editor.js")
    assert "x-html" not in html
    # Die Summen bleiben Text.
    assert html.count("value-jump") == 1


def test_the_styles_stay_out_of_the_card() -> None:
    """build_card_table_css.py übernimmt Regeln, deren Selektor Tabellenklassen nennt."""
    css = (PAGE_CSS / "table_editor.css").read_text(encoding="utf-8")
    selectors = [head for head in re.findall(r"([^{}]+)\{", re.sub(r"/\*.*?\*/", "", css, flags=re.S)) if "value-jump" in head]
    assert len(selectors) >= 3
    assert not [head for head in selectors if re.search(r"\.tbl-|table\.dt|\.dt\.compact", head)]


# ---- Popup -------------------------------------------------------------------------------------------


def test_the_back_button_names_where_it_leads() -> None:
    jump = ["message", {"zaPopupOpen": {"href": ENTITY, "title": "PV"}}]
    log = _popup(["label"], jump, ["loaded"], ["label"], ["close"], ["open", "table"], ["label"], jump, ["loaded"], ["label"], ["back"], ["head"])
    assert [entry[1:] for entry in log if entry[0] == "label"] == [["Zurück zum Chart"] * 2] * 2 + [["Zurück zur Tabelle"] * 2] * 2
    assert log[-1] == CHART
    dialog = template_text("_tile_popup.html")
    assert 'data-chart="Zurück zum Chart" data-table="Zurück zur Tabelle"' in dialog


def test_new_texts_exist_in_every_language() -> None:
    for path in (APP_JS.parents[1] / "i18n").glob("??.json"):
        assert json.loads(path.read_text(encoding="utf-8"))["app"].get("Zurück zur Tabelle"), path.name
