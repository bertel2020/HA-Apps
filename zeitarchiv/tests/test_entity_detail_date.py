"""``?range=…&date=JJJJ-MM-TT`` auf der Entitätsseite (ROADMAP 1.104, P0): fester Kalenderzeitraum, auch wenn die
Entität „Rollierend“ gespeichert hat, und die Sprünge aus Wetter- und Energiedashboard, die ihn benutzen."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.chart_period import entity_start_period
from app.storage.query import _window

from _paths import APP_JS, template_text

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.fester_zeitraum"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")


def _start(range_key: str | None, day: str | None, now: datetime, offset: int | None = None) -> tuple:
    return entity_start_period(range_key, day, offset, now)


NOW = datetime(2026, 12, 27, 14, 30, tzinfo=TZ)


# ---- Umrechnung auf dem Server ---------------------------------------------------------------------


@pytest.mark.parametrize(("range_key", "day", "now", "offset"), [
    ("day", "2026-12-27", NOW, 0),
    ("day", "2026-12-20", NOW, -7),
    ("month", "2026-10-31", NOW, -2),
    ("year", "2024-02-29", NOW, -2),
    ("decade", "2019-12-31", NOW, -1),
    ("hour", "2026-12-26", NOW, -26),  # ohne Versatz: Mittag des Tages
    # Zeitumstellung: der Tag davor und danach, kurz nach Mitternacht.
    ("day", "2026-03-28", datetime(2026, 3, 30, 0, 10, tzinfo=TZ), -2),
    ("day", "2026-10-25", datetime(2026, 10, 26, 0, 10, tzinfo=TZ), -1),
    ("day", "2026-10-24", datetime(2026, 10, 26, 0, 10, tzinfo=TZ), -2),
    # Wochen- und Jahreswechsel: der 1. Januar 2027 (Freitag) liegt in der Woche ab dem 28. Dezember.
    ("week", "2026-12-27", datetime(2026, 12, 28, 9, 0, tzinfo=TZ), -1),
    ("week", "2026-12-31", datetime(2027, 1, 1, 9, 0, tzinfo=TZ), 0),
    ("month", "2026-12-31", datetime(2027, 1, 1, 0, 5, tzinfo=TZ), -1),
    ("year", "2026-12-31", datetime(2027, 1, 1, 0, 5, tzinfo=TZ), -1),
])
def test_a_date_opens_the_calendar_period_that_contains_it(range_key, day, now, offset) -> None:
    assert _start(range_key, day, now) == (range_key, offset, day)
    start, _end, natural_end = _window(range_key, now, offset)
    if range_key != "hour":
        assert start.date() <= date.fromisoformat(day) < natural_end.date()


def test_a_quarter_opens_the_year() -> None:
    assert _start("quarter", "2025-05-10", NOW) == ("year", -1, "2025-05-10")
    # Ohne Datum bleibt alles wie bisher.
    assert _start("quarter", None, NOW, -3) == ("quarter", -3, None)


def test_the_future_is_clamped_to_today() -> None:
    assert _start("day", "2027-03-01", NOW) == ("day", 0, "2026-12-27")
    assert _start("year", "2031-01-01", NOW) == ("year", 0, "2026-12-27")


@pytest.mark.parametrize("day", ["", "gestern", "2025-02-30", "2025-13-01", "20250110", "0001-01-01", "2025-01-10T12:00"])
def test_an_invalid_date_is_ignored(day) -> None:
    assert _start("month", day, NOW) == ("month", 0, None)
    assert _start("month", day, NOW, -4) == ("month", -4, None)


def test_a_date_without_a_valid_range_is_ignored_like_an_offset() -> None:
    assert _start(None, "2025-01-10", NOW, -4) == (None, 0, None)
    assert _start("quatsch", "2025-01-10", NOW, -4) == (None, 0, None)


def test_the_date_wins_over_the_offset_except_for_the_hour() -> None:
    assert _start("day", "2026-12-20", NOW, -1) == ("day", -7, "2026-12-20")
    # Ein Datum kennt keine Stunde: der Versatz nennt sie, das Datum macht den Zeitraum nur fest.
    assert _start("hour", "2026-12-27", NOW, -3) == ("hour", -3, "2026-12-27")
    assert _start("hour", "2026-12-27", NOW, 0) == ("hour", 0, "2026-12-27")


# ---- Seite -------------------------------------------------------------------------------------------


@pytest.fixture()
def entity(client):
    from app.main import _get_entity_chart_defaults, index

    index.get_or_create_entity(ENTITY, "sensor", "total_increasing", "kWh")

    def options(**extra) -> None:
        index.set_entity_chart_options(ENTITY, {**_get_entity_chart_defaults(), **extra})

    yield options
    index.set_entity_chart_options(ENTITY, {})


_PAGE = r"""
const vm = require('vm'), fs = require('fs');
const [files, inline, steps, href] = JSON.parse(fs.readFileSync(0, 'utf8'));
const sent = {saved: [], queries: []};
const ctx = {
  console, URLSearchParams, URL, Intl, location: {href}, setInterval: () => 0, t: (s) => s, appAlert: async () => true,
  document: {documentElement: {dataset: {tz: 'Europe/Berlin'}}, addEventListener() {}, querySelector: () => null,
             getElementById: () => null},
  fetch: async (url, init) => {
    if (init) sent.saved.push(JSON.parse(init.body));
    else sent.queries.push(Object.fromEntries(new URL(url, 'http://x').searchParams));
    return {ok: false, status: 500, json: async () => ({})};
  },
};
ctx.window = ctx; ctx.globalThis = ctx; ctx.addEventListener = () => {};
vm.createContext(ctx);
for (const file of files.slice(0, -1)) vm.runInContext(fs.readFileSync(file, 'utf8'), ctx);
vm.runInContext(inline, ctx);
vm.runInContext(fs.readFileSync(files[files.length - 1], 'utf8'), ctx);
(async () => {
  const chart = vm.runInContext('entityChart()', ctx);
  chart.render = () => {}; chart.$nextTick = () => {};
  chart.$return = (shown) => { chart.linkPeriod = shown; sent.back = chart.returnUrl().replace('http://x', ''); };
  const seen = {range: chart.range, offset: chart.offset, continuous: chart.continuous, custom: chart.hasCustomOptions()};
  chart.load();
  for (const [name, ...args] of steps) await chart[name](...args);
  await new Promise((r) => setTimeout(r, 0));
  console.log(JSON.stringify({...seen, ...sent, after: {range: chart.range, offset: chart.offset, continuous: chart.continuous}}));
})();
"""


def _page(client, query: str, *steps: list) -> tuple[str, dict]:
    """Die gerenderte Seite und ihr Skript in node: Startwerte, Abfragen und gespeicherte Optionen."""
    response = client.get(f"/entities/{ENTITY}{query}")
    assert response.status_code == 200
    inline = next(s for s in re.findall(r"<script>(.*?)</script>", response.text, re.S) if "const INITIAL_RANGE" in s)
    files = [str(APP_JS / name) for name in
             ("server-time.js", "number-format.js", "period-navigation.js", "state-entities.js", "pages/entity_detail.js")]
    run = subprocess.run(["node", "-e", _PAGE], input=json.dumps([files, inline, steps, f"http://x/entities/{ENTITY}{query}"]), capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr[-1500:]
    return response.text, json.loads(run.stdout)


def _today() -> date:
    return datetime.now(TZ).date()


@pytest.fixture(autouse=True)
def _berlin(monkeypatch):
    monkeypatch.setattr("app.main.TZ", TZ)


@needs_node
def test_the_page_opens_the_fixed_day_although_the_entity_is_rolling(client, entity) -> None:
    entity(continuous=True)
    day = _today() - timedelta(days=5)
    _, page = _page(client, f"?range=day&date={day}")
    assert (page["range"], page["offset"], page["continuous"]) == ("day", -5, False)
    assert (page["queries"][0]["offset"], page["queries"][0]["continuous"]) == ("-5", "false")
    # Ohne Datum gilt die gespeicherte Einstellung wie bisher.
    _, page = _page(client, "?range=day&offset=-5")
    assert (page["offset"], page["continuous"]) == (-5, True)
    _, page = _page(client, "?range=day&date=2025-02-30")
    assert (page["offset"], page["continuous"]) == (0, True)


@needs_node
def test_saving_an_option_after_the_jump_keeps_the_stored_rolling_mode(client, entity) -> None:
    query = f"?range=day&date={_today() - timedelta(days=5)}"
    entity(continuous=True)
    _, page = _page(client, query, ["setLegendSize", "klein"], ["setRange", "month"], ["setLegendSize", ""])
    assert [body["continuous"] for body in page["saved"]] == [True, True]
    assert page["after"]["continuous"] is False
    # Der Nutzer bedient den Schalter: ab da gilt seine Wahl.
    _, page = _page(client, query, ["toggleContinuous"], ["toggleContinuous"], ["setLegendSize", "klein"])
    assert [body["continuous"] for body in page["saved"]] == [True, False, False]
    entity(continuous=False)
    _, page = _page(client, query, ["setLegendSize", "klein"])
    assert [body["continuous"] for body in page["saved"]] == [False]


@needs_node
def test_a_visit_by_date_is_not_a_custom_option(client, entity) -> None:
    from app.main import _get_entity_chart_defaults

    entity()
    default = _get_entity_chart_defaults()["continuous"]
    query = f"?range=day&date={_today()}"
    assert _page(client, query)[1]["custom"] is _page(client, "")[1]["custom"]
    entity(continuous=not default)
    assert _page(client, query)[1]["custom"] is True


@needs_node
def test_the_date_stays_the_anchor_when_the_range_changes(client, entity) -> None:
    entity()
    day = _today().replace(day=1) - timedelta(days=20)
    _, page = _page(client, f"?range=month&date={day}", ["setRange", "day"])
    assert (page["offset"], page["after"]["offset"]) == (-1, (day - _today()).days)
    # Heute bleibt "jetzt" der Anker, sonst spränge der Wechsel auf die Stunde zum Mittag.
    _, page = _page(client, f"?range=day&date={_today()}", ["setRange", "hour"])
    assert page["after"]["offset"] == 0


@needs_node
def test_the_way_back_from_home_assistant_names_the_shown_period(client, entity) -> None:
    """ROADMAP 1.104, P2: nicht die Adresse, mit der die Seite geöffnet wurde."""
    entity()
    noon = datetime.combine(_today(), datetime.min.time(), TZ).replace(hour=12)
    start, _, end = _window("week", noon, -2)
    past = {"range": "week", "continuous": False, "start": start.timestamp(), "end": end.timestamp(), "offset": -2}
    now = {"range": "day", "continuous": False, "start": noon.timestamp() - 43200, "end": noon.timestamp() + 43200, "offset": 0}
    opened = "?range=day&date=2025-01-10&from_dashboard=3"
    for shown, query in [
        (past, f"range=week&date={(start + timedelta(days=3)).date()}&from_dashboard=3"),
        (now, f"range=day&date={_today()}&from_dashboard=3"),
        ({**past, "continuous": True}, "range=week&from_dashboard=3&offset=-2"),
        ({**now, "range": "hour", "offset": -5, "start": noon.timestamp(), "end": noon.timestamp() + 3600},
         f"range=hour&date={_today()}&from_dashboard=3&offset=-5"),
        (None, opened[1:]),
    ]:
        assert _page(client, opened, ["$return", shown])[1]["back"] == f"/entities/{ENTITY}?{query}"


def test_the_back_link_leads_to_the_same_period(client, entity, monkeypatch) -> None:
    monkeypatch.setattr("app.main.entity_has_energiedashboard_role", lambda *_: True)
    today = _today()
    for query, back in [
        (f"?range=day&date={today - timedelta(days=5)}", "range=day&amp;offset=-5"),
        (f"?range=year&date={today.year - 2}-07-01", "range=year&amp;offset=-2"),
        (f"?range=quarter&date={today.year - 1}-05-01", "range=year&amp;offset=-1"),
        (f"?range=hour&offset=-3&date={today}", "range=hour&amp;offset=-3"),
        ("?range=month&offset=-3", "range=month&amp;offset=-3"),
        ("", "range=day&amp;offset=0"),
    ]:
        assert f"/energiedashboard?{back}\"" in client.get(f"/entities/{ENTITY}{query}").text, query


# ---- Sprünge aus Wetter und Energie ------------------------------------------------------------------


def _method(file: str, name: str) -> str:
    """Quelltext einer Methode (gleiche Einrückung am Ende) aus einer Alpine-Komponente."""
    source = (APP_JS / file).read_text(encoding="utf-8")
    match = re.search(rf"^( *){name}\([^)]*\) \{{.*?^\1\}}", source, re.M | re.S)
    assert match, name
    return match.group(0).strip()


def _node(now: datetime, setup: str, expression: str, tz: str = "America/New_York"):
    code = f"""
        const window = globalThis; globalThis.document = {{documentElement: {{dataset: {{tz: 'Europe/Berlin'}}}}}};
        Date.now = () => {int(now.timestamp() * 1000)};
        {(APP_JS / "server-time.js").read_text(encoding="utf-8")}
        const ZT = window.ServerTime;
        {setup}
        console.log(JSON.stringify({expression}));
    """
    run = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": tz})
    assert run.returncode == 0, run.stderr[-1500:]
    return json.loads(run.stdout)


@needs_node
@pytest.mark.parametrize("now", [
    NOW, datetime(2027, 1, 1, 0, 10, tzinfo=TZ), datetime(2026, 3, 30, 0, 10, tzinfo=TZ), datetime(2026, 3, 31, 23, 50, tzinfo=TZ),
    datetime(2026, 10, 26, 0, 10, tzinfo=TZ), datetime(2028, 2, 29, 12, 0, tzinfo=TZ),
])
def test_the_energy_dashboard_links_to_exactly_its_own_period(now) -> None:
    cases = [(r, o) for r in ("hour", "day", "week", "month", "year") for o in (0, -1, -2, -5, -13, -30)]
    links = _node(
        now, f"const c = {{{_method('energiedashboard.js', 'entityPeriod')}, {_method('energiedashboard.js', 'entityHref')}}};",
        f"{json.dumps(cases)}.map(([range, offset]) => Object.assign(c, {{range, offset}}).entityHref('sensor.a'))",
    )
    for (range_key, offset), link in zip(cases, links, strict=True):
        path, query = link.split("?")
        params = dict(part.split("=") for part in query.split("&"))
        assert path == "entities/sensor.a"
        given = int(params["offset"]) if "offset" in params else None
        assert _start(params["range"], params["date"], now, given) == (range_key, offset, params["date"]), link
        if offset == 0:
            assert params["date"] == now.date().isoformat()


def test_the_quality_dialog_uses_the_same_period() -> None:
    view = template_text("_energiedashboard_view.html")
    assert view.count("?${entityPeriod()}`") == 2
    assert "offset=${offset}" not in view


@needs_node
def test_the_long_term_tables_link_to_the_month_and_the_year() -> None:
    source = (APP_JS / "energie-langzeit.js").read_text(encoding="utf-8")
    helper = re.search(r"^  function linkDate\(.*?^  \}", source, re.M | re.S).group(0)
    setup = f"{helper}\nconst c = {{{_method('energie-langzeit.js', 'matrixLink')}}};"
    assert _node(NOW, setup, "[c.matrixLink({entity_id: 'sensor.a'}, 2025, 3), c.matrixLink({entity_id: 'sensor.a'}, 2026, 12), c.matrixLink({}, 2025, 3)]") == [
        "entities/sensor.a?range=month&date=2025-03-15", "entities/sensor.a?range=month&date=2026-12-27", "",
    ]
    assert _node(NOW, helper, "linkDate()") == "2026-12-27"
    assert source.count("?range=month&date=${linkDate(year, month)}`") == 2
    assert "?range=year&date=${linkDate()}" in source
    assert not re.search(r"entities/.*offset=", source)


@needs_node
def test_the_weather_dashboard_links_to_the_day() -> None:
    setup = f"const c = {{{_method('wetter.js', 'matrixDate')}, {_method('wetter.js', 'matrixLink')}, {_method('wetter.js', 'recordLink')}}};"
    # Spalte 59 ist der 29. Februar, Spalte 0 der 1. Januar.
    assert _node(NOW, setup, "[c.matrixLink({entity_id: 'sensor.t'}, 2024, 59), c.matrixLink({entity_id: 'sensor.t'}, 2026, 0),"
                 " c.recordLink({entity_id: 'sensor.t', date: '2025-07-02'})]") == [
        "entities/sensor.t?range=day&date=2024-02-29", "entities/sensor.t?range=day&date=2026-01-01",
        "entities/sensor.t?range=day&date=2025-07-02",
    ]
