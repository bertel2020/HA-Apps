"""Sprung nach Home Assistant und zurück (ROADMAP 1.104, P2): entity-link.js, ha-link.js und page-memory.js zusammen in
node, mit nachgebautem Fensterbaum (Home Assistant > App > Kachel-Popup), eigener Uhr und gemeinsamem Speicher je Tab."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from _paths import APP_JS, template_text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

_JS = r"""
const vm = require('vm'), fs = require('fs');
const [dir, steps] = JSON.parse(fs.readFileSync(0, 'utf8'));
const ORIGIN = 'http://ha.local:8123';
const code = Object.fromEntries(['server-time', 'ha-link', 'page-memory', 'entity-link'].map((n) => [n, fs.readFileSync(`${dir}/${n}.js`, 'utf8')]));
const log = [], store = {};
let now = Date.UTC(2026, 11, 27, 13, 50), timers = [], locked = false, reacts = true, panels = {}, ha, frame, app, popup;

const place = (win, path) => {
  let url = new URL(path, ORIGIN);
  win.location = {
    get href() { return url.href; }, set href(to) { log.push(['load', win === ha ? 'top' : 'frame', to]); },
    get origin() { return url.origin; }, get pathname() { return url.pathname; }, get search() { return url.search; },
    replace: (to) => log.push(['replace', to]),
  };
};
const page = (parent, frameElement, path, root) => {
  const w = {console, URL, Intl, parent, top: ha, frameElement, handlers: {}};
  w.Date = class extends Date { constructor(...a) { super(...(a.length ? a : [now])); } static now() { return now; } };
  w.document = {
    documentElement: {dataset: {tz: 'Asia/Kolkata'}}, currentScript: {dataset: {root, report: '1'}}, querySelector: () => null,
    createElement: () => ({}), head: {append: (el) => log.push(['head', el.name, el.content])},
  };
  Object.defineProperty(w, 'sessionStorage', {get() {
    if (locked) throw new Error('SecurityError');
    return {getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; }};
  }});
  w.performance = {getEntriesByType: () => [{type: 'navigate'}]};
  w.setTimeout = (fn, ms) => timers.push({fn, at: now + ms, w});
  w.addEventListener = (name, fn) => { w.handlers[name] = fn; };
  w.window = w;
  place(w, root + path);
  vm.createContext(w);
  for (const n of ['server-time', 'ha-link', 'page-memory', 'entity-link']) vm.runInContext(code[n], w);
  return w;
};
const event = () => ({preventDefault() {}});
const act = {
  // Home Assistant öffnet die App: neuer Rahmen.
  open(address, path, root = '/ing/abc') {
    ha = {document: {querySelector: (s) => (s === 'home-assistant' ? {hass: {panels}} : null)}};
    ha.parent = ha.top = ha;
    place(ha, address);
    // Absender wie im Browser: das Fenster, in dem die aufrufende Funktion entstand.
    ha.postMessage = function (data, target) {
      const source = arguments.callee.caller.constructor('return window')();
      log.push(['message', source.location === app.location ? 'app' : 'other', {...data}, target]);
      if (reacts) { place(ha, data.path); timers = timers.filter((t) => t.w !== app); }
    };
    frame = {};
    app = page(ha, frame, path, root);
  },
  go(path, root = '/ing/abc') { app = page(ha, frame, path, root); },
  popup(path) { popup = page(app, {}, path, '/ing/abc'); },
  jump(href, from = 'app', back) {
    const w = from === 'app' ? app : popup;
    w.EntityLink.jump(event(), {href, external: false}, back && ORIGIN + '/ing/abc' + back);
  },
  wait(ms) { now += ms; const due = timers.filter((t) => t.at <= now); timers = timers.filter((t) => t.at > now); due.forEach((t) => t.fn()); },
  reacts(v) { reacts = v; }, lock(v) { locked = v; }, panels(v) { panels = v; },
  forge(path) { const m = JSON.parse(store['za-return']); m.path = path; store['za-return'] = JSON.stringify(m); },
  raw(v) { store['za-return'] = v; },
  thaw() { app.handlers.pageshow({persisted: true}); },
  marker() { log.push(['marker', 'za-return' in store ? JSON.parse(store['za-return']).path : null]); },
  prev() { log.push(['prev', app.zaPrevPage]); },
};
act.panels({kameras: {}, c1c_zeitarchiv: {}, app: {}});
for (const [name, ...args] of steps) act[name](...args);
console.log(JSON.stringify(log));
"""

HA = "/c1c_zeitarchiv"
HOME = "/uebersicht"
ENTITY = "/entities/sensor.a"
ORIGIN = "http://ha.local:8123"
MESSAGE = ["message", "app", {"type": "home-assistant/navigate", "path": "/kameras?tag=2026-12-27"}, ORIGIN]
LINK = "/kameras?tag=2026-12-27"


def _run(*steps: list) -> list:
    run = subprocess.run(["node", "-e", _JS], input=json.dumps([str(APP_JS), steps]), capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr[-1500:]
    return json.loads(run.stdout)


def _replaced(log: list) -> list[str]:
    return [entry[1] for entry in log if entry[0] == "replace"]


def _return(*between: list, page: str = ENTITY, home: str = HOME, address: str = HA, root: str = "/ing/abc") -> list[str]:
    """Von ``page`` nach Home Assistant springen, dann die App neu öffnen. Seiten, die dabei geöffnet werden."""
    return _replaced(_run(["open", HA, page], ["jump", LINK], *between, ["open", address, home, root]))


# ---- Hinweg ------------------------------------------------------------------------------------------


def test_the_app_window_sends_the_message_and_nothing_else_happens() -> None:
    assert _run(["open", HA, ENTITY], ["jump", LINK], ["wait", 5000]) == [MESSAGE]


def test_from_the_popup_the_app_window_is_still_the_sender() -> None:
    steps = [["open", HA, "/dashboards/3?date=2026-12-01"], ["popup", ENTITY + "?popup=1"],
             ["jump", LINK, "popup", ENTITY + "?popup=1&range=day"], ["marker"]]
    assert _run(*steps) == [MESSAGE, ["marker", "/dashboards/3?date=2026-12-01"]]


@pytest.mark.parametrize("source", ["app", "popup"])
def test_without_a_reaction_the_whole_page_changes_once(source) -> None:
    steps = [["reacts", False], ["open", HA, ENTITY], ["popup", ENTITY], ["jump", LINK, source], ["wait", 499]]
    assert _run(*steps) == [MESSAGE]
    assert _run(*steps, ["wait", 1], ["wait", 5000]) == [MESSAGE, ["load", "top", LINK]]


def test_a_double_click_jumps_once() -> None:
    assert _run(["reacts", False], ["open", HA, ENTITY], ["jump", LINK], ["jump", LINK], ["wait", 500]) == [
        MESSAGE, ["load", "top", LINK]]


@pytest.mark.parametrize("target", [
    "/c1c_zeitarchiv/energiedashboard/2026-12-01",  # die App selbst: Home Assistant lüde den Rahmen nicht neu
    "/c1c_zeitarchiv",  # die Adresse, auf der Home Assistant schon steht
])
def test_a_link_to_the_app_itself_reloads_and_leaves_no_marker(target) -> None:
    assert _run(["open", HA, ENTITY], ["jump", target], ["wait", 5000], ["marker"]) == [["load", "top", target], ["marker", None]]


@pytest.mark.parametrize("target", ["/local/kameras.html", "/api/camera_proxy/camera.a", "/toString/x"])
def test_an_address_that_is_no_page_of_home_assistant_is_loaded(target) -> None:
    assert _run(["open", HA, ENTITY], ["jump", target], ["wait", 5000], ["marker"]) == [["load", "top", target], ["marker", ENTITY]]


def test_unknown_pages_of_home_assistant_get_the_message() -> None:
    assert _run(["panels", None], ["open", HA, ENTITY], ["jump", LINK]) == [MESSAGE]


# ---- Rückweg -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("home", ["/uebersicht", "/energiedashboard", "/wetterdashboard"])
def test_the_page_comes_back_once(home) -> None:
    page = ENTITY + "?range=month&date=2026-05-16"
    assert _return(page=page, home=home) == [f"{ORIGIN}/ing/abc{page}"]
    assert len(_return(["open", HA, home], page=page, home=home)) == 1


def test_the_shown_period_replaces_the_address_of_the_page() -> None:
    back = ENTITY + "?range=day&date=2026-12-20"
    log = _run(["open", HA, ENTITY + "?range=year&offset=-1"], ["jump", LINK, "app", back], ["open", HA, HOME])
    assert _replaced(log) == [f"{ORIGIN}/ing/abc{back}"]


def test_a_new_ingress_prefix_is_used() -> None:
    assert _return(root="/ing/neu") == [f"{ORIGIN}/ing/neu{ENTITY}"]


def test_the_marker_expires() -> None:
    assert len(_return(["wait", 29 * 60_000])) == 1
    assert _return(["wait", 31 * 60_000]) == []
    assert _return(["wait", -60_000]) == []  # Uhr zurückgestellt


def test_a_link_from_outside_wins_and_removes_the_marker() -> None:
    link = HA + "/energiedashboard/2025"
    assert _return(address=link) == ["/ing/abc/energiedashboard?range=year&offset=-1"]
    assert _return(["open", link, HOME]) == ["/ing/abc/energiedashboard?range=year&offset=-1"]


def test_the_overview_inside_the_app_is_never_redirected() -> None:
    log = _run(["reacts", False], ["open", HA, ENTITY], ["jump", LINK], ["go", HOME], ["marker"], ["open", HA, HOME])
    assert _replaced(log) == [] and log[-1] == ["marker", None]


def test_a_page_restored_by_the_browser_stays_and_removes_the_marker() -> None:
    assert _return(["open", HA, ENTITY]) == []
    assert _return(["open", HA, "/energiedashboard?range=day&offset=-1"]) == []
    # Ganzes Fenster aus dem Zwischenspeicher des Browsers: ohne Neuladen läuft kein Skript.
    assert _return(["thaw"]) == []


def test_another_place_in_home_assistant_does_not_use_the_marker() -> None:
    """Zeitarchiv in einer Webseiten-Karte auf der Zielseite: weder springen noch den Merker verbrauchen."""
    assert _return(["open", "/kameras", HOME]) == [f"{ORIGIN}/ing/abc{ENTITY}"]
    assert _replaced(_run(["open", HA, ENTITY], ["jump", LINK], ["open", "/kameras", HOME])) == []


@pytest.mark.parametrize("path", [
    "//boese.example/x", "/\\boese.example", "\\\\boese.example", "javascript:alert(1)", "https://boese.example/", "/../../api/x",
    "/%2e%2e/%2e%2e/x", "/\t/x", "", None, 5, {"a": 1},
])
def test_a_forged_marker_opens_nothing(path) -> None:
    assert _return(["forge", path]) == []


@pytest.mark.parametrize("raw", ["", "{", "null", "5", "[]", "{}"])
def test_a_broken_marker_opens_nothing(raw) -> None:
    assert _return(["raw", raw]) == []


def test_without_storage_the_jump_still_works() -> None:
    assert _run(["lock", True], ["open", HA, ENTITY], ["jump", LINK], ["open", HA, HOME]) == [MESSAGE]


def test_a_past_hour_stays_the_same_hour() -> None:
    """Ein Datum nennt keine Stunde, der Versatz zählt ab jetzt. Indien (+5:30): 19:20, die Stunde wechselt zur halben UTC-Stunde."""
    page = ENTITY + "?range=hour&date=2026-12-27&offset=-3"
    assert _return(["wait", 5 * 60_000], page=page) == [f"{ORIGIN}/ing/abc{page}"]
    assert _return(["wait", 29 * 60_000], page=page) == [f"{ORIGIN}/ing/abc{page}"]
    assert _return(["wait", 15 * 60_000], ["wait", 14 * 60_000], page=page) == [f"{ORIGIN}/ing/abc{page}"]
    late = [["open", HA, ENTITY], ["wait", 20 * 60_000], ["jump", LINK, "app", page.removeprefix("/ing/abc")], ["wait", 25 * 60_000], ["open", HA, HOME]]
    assert _replaced(_run(*late)) == [f"{ORIGIN}/ing/abc{page.replace('-3', '-4')}"]


def test_the_way_back_inside_the_app_survives() -> None:
    """Die Startseite ist nur eine Durchgangsstation: Der Rücklink der Entität nennt weiter das Dashboard."""
    log = _run(["open", HA, "/dashboards/3"], ["go", ENTITY], ["jump", LINK], ["open", HA, HOME], ["go", ENTITY], ["prev"])
    assert log[-1] == ["prev", f"{ORIGIN}/ing/abc/dashboards/3"]
    # Sonst nennte document.referrer die Startseite, und der geht in dynamic-back-link.js vor.
    assert ["head", "referrer", "no-referrer"] in log


def test_the_start_pages_are_the_ones_of_the_app() -> None:
    from app.main import STARTSEITE_LABELS

    source = (APP_JS / "ha-link.js").read_text(encoding="utf-8")
    assert set(re.search(r"const START = /\^\\/\(\?:([a-z|]+)\)\$/", source).group(1).split("|")) == set(STARTSEITE_LABELS)


def test_the_button_passes_the_shown_period() -> None:
    assert "EntityLink.jump($event, ownLink, returnUrl())" in template_text("entity_detail.html")
