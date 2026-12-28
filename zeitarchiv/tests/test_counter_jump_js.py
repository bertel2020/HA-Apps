"""Dialog „Sprung ausgleichen“ (static/js/counter-jump.js) in node mit nachgestelltem DOM: Eingabe, Fehlercodes, Ablauf."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from _paths import APP

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")

SCRIPT = """
const fs = require('fs'), app = process.argv[1], scenario = process.argv[2];
let focused = null;
const node = name => ({
  name, textContent: '', hidden: false, disabled: false, value: '', dataset: {}, open: false, isConnected: true, handlers: {}, children: [],
  addEventListener(type, fn) { (this.handlers[type] ||= []).push(fn); },
  setAttribute() {}, select() {}, append(...c) { this.children.push(...c); }, replaceChildren(...c) { this.children = c; },
  focus() { focused = this; }, showModal() { this.open = true; }, close() { this.open = false; },
  parts: {}, querySelector(s) { return this.parts[s] ||= node(s); },
});
const byId = {};
const get = id => byId[id] ||= node(id);
const dialog = get('jump-dialog');
dialog.dataset.root = '/praefix';
global.window = {};
global.document = {getElementById: get, createElement: node, documentElement: {dataset: {}}};
global.t = window.t = (text, values) => text.replace(/\\{(\\w+)\\}/g, (m, k) => values && k in values ? values[k] : m);
window.ZA_FORMAT = 'de-DE';
(0, eval)(fs.readFileSync(app + '/static/js/number-format.js', 'utf8'));
global.NumberFormat = window.NumberFormat;
(0, eval)(fs.readFileSync(app + '/static/js/counter-jump.js', 'utf8'));
const jump = window.CounterJump;

const period = n => ({before_label: 'v' + n, after_label: 'n' + n});
const shown = {
  jump: 3565.5, unit: 'kWh', labels: {value: 'W', previous_value: 'P', jump: '3.565,5 kWh'},
  periods: {day: period(1), month: period(2), year: period(3)},
  times: {day: '07.01.2026', row: '12:00', previous: '07:00', pause: true, periods: {day: 'T', month: 'M', year: 'J'}},
};
const calls = [];
let answers = [];
global.fetch = async (url, options) => {
  calls.push([url, options ? JSON.parse(options.body) : null]);
  const [status, body] = answers.length ? answers.shift() : [200, shown];
  if (status === 0) throw new Error('offline');
  return {ok: status === 200, status, json: async () => body};
};
const form = dialog.querySelector('form'), input = get('jump-consumed'), submit = form.querySelector('[type=submit]');
const failed = dialog.querySelector('[data-jump="failed"]'), invalid = get('jump-invalid');
const wait = ms => new Promise(r => setTimeout(r, ms));
const fire = (target, type) => Promise.all(target.handlers[type].map(fn => fn({preventDefault() {}})));
const trigger = node('trigger');
const done = [];
const open = more => jump.open({...more, entity: 'sensor.a', ts: '12.5', name: 'Netz', trigger, done: e => done.push(e)});

(async () => {
  const out = {};
  if (scenario === 'eingabe') {
    await open();
    for (const text of ['', '2,5', '2.5', '1.234,5', 'abc', '-1', '3565,5', '99999', '12abc']) {
      input.value = text;
      fire(input, 'input');
      out[text] = [submit.disabled, invalid.textContent];
    }
  } else if (scenario === 'vorschau') {
    await open();
    input.value = '1'; fire(input, 'input');
    input.value = '2,5'; fire(input, 'input');
    await wait(300);
    out.calls = calls;
  } else if (scenario === 'speichern') {
    await Promise.all([open(), open()]);
    out.opened = calls.length;
    input.value = '';
    answers = [[200, {ts: 12.5, labels: {}}]];
    await Promise.all([fire(form, 'submit'), fire(form, 'submit')]);
    fire(dialog, 'close');
    Object.assign(out, {calls: calls.slice(1), done, open: dialog.open, focused: focused.name});
  } else if (scenario === 'mehrere') {
    answers = [[200, {...shown, steps: 3, times: {...shown.times, pause: false}}]];
    await open({until: '14.25'});
    out.texts = [dialog.querySelector('[data-jump="row-when"]').textContent, get('jump-hint').textContent];
    input.value = '1'; fire(input, 'input');
    await wait(300);
    await fire(form, 'submit');
    out.calls = calls;
  } else if (scenario === 'abbrechen') {
    await open();
    dialog.close();
    fire(dialog, 'close');
    Object.assign(out, {done, focused: focused.name});
  } else {
    const [status, code] = JSON.parse(scenario);
    answers = [[status, code ? {error: code} : {}]];
    await open();
    out.title = get('jump-info-title').textContent;
    out.text = get('jump-info-text').textContent;
    out.dialogs = [dialog.open, get('jump-info').open];
    get('jump-info').close();
    fire(get('jump-info'), 'close');
    out.focused = focused.name;
    answers = [[200, shown], [status, code ? {error: code} : {}]];
    await open();
    await fire(form, 'submit');
    Object.assign(out, {still: dialog.open, failed: failed.textContent, again: submit.disabled, done});
  }
  console.log(JSON.stringify(out));
})();
"""


def _run(scenario: str) -> dict:
    done = subprocess.run(["node", "-e", SCRIPT, str(APP), scenario], capture_output=True, text=True, timeout=20)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_consumption_follows_the_number_format_and_empty_means_zero() -> None:
    result = _run("eingabe")
    number, smaller = "Bitte eine Zahl ab 0 eingeben, zum Beispiel 2,5.", "Der Wert muss kleiner sein als der Sprung (3.565,5 kWh)."
    assert result == {
        "": [False, ""], "2,5": [False, ""], "2.5": [False, ""], "1.234,5": [False, ""],
        "abc": [True, number], "-1": [True, number], "12abc": [True, number], "3565,5": [True, smaller], "99999": [True, smaller],
    }


def test_only_the_last_entry_asks_for_a_new_preview() -> None:
    assert _run("vorschau")["calls"] == [
        ["/praefix/entities/sensor.a/counter-jump?ts=12.5", None],
        ["/praefix/entities/sensor.a/counter-jump?ts=12.5&consumed=2.5", None],
    ]


def test_a_double_click_opens_and_saves_once() -> None:
    result = _run("speichern")
    assert result["opened"] == 1
    assert result["calls"] == [["/praefix/entities/sensor.a/counter-jump", {"ts": 12.5, "consumed": 0, "jump": 3565.5}]]
    assert result["done"] == [{"ts": 12.5, "labels": {}}]
    assert result["open"] is False


def test_a_rise_over_several_values_is_sent_and_named_as_a_whole() -> None:
    result = _run("mehrere")
    assert result["texts"] == [
        "Letzter Wert des Sprungs, 12:00",
        "Der Sprung verteilt sich auf mehrere Messwerte und wird als Ganzes ausgeglichen. "
        "Ist der Verbrauch nicht bekannt, bleibt es bei 0.",
    ]
    url = "/praefix/entities/sensor.a/counter-jump"
    assert result["calls"] == [
        [f"{url}?ts=12.5&until=14.25", None], [f"{url}?ts=12.5&until=14.25&consumed=1", None],
        [url, {"ts": 12.5, "consumed": 1, "jump": 3565.5, "until": 14.25}],
    ]


def test_leaving_the_dialog_returns_the_focus_and_changes_nothing() -> None:
    assert _run("abbrechen") == {"done": [], "focused": "trigger"}


NOTHING, FAILED = "Hier gibt es nichts auszugleichen", "Das hat nicht geklappt"


@pytest.mark.parametrize(("status", "code", "title", "text"), [
    (409, "already_balanced", NOTHING, "schon ausgeglichen"), (422, "not_risen", NOTHING, "nicht gestiegen"),
    (422, "no_previous", NOTHING, "gibt es keinen weiteren"), (422, "not_a_counter", NOTHING, "nur Sprünge von Zählern"),
    (409, "changed", FAILED, "inzwischen geändert"), (409, "not_found", FAILED, "inzwischen geändert"),
    (503, None, FAILED, "gerade belegt"), (404, None, FAILED, "fehlgeschlagen"), (0, None, FAILED, "fehlgeschlagen"),
])
def test_every_refusal_is_explained(status, code, title, text) -> None:
    result = _run(json.dumps([status, code]))
    assert result["title"] == title and text in result["text"]
    assert result["dialogs"] == [False, True] and result["focused"] == "trigger"
    # Beim Speichern bleibt der Dialog mit dem Grund stehen und lässt sich erneut abschicken.
    assert result["still"] is True and text in result["failed"]
    assert result["again"] is False and result["done"] == []


def test_every_code_of_the_server_has_a_text() -> None:
    from app.storage.counter_jump import ERROR_CODES

    source = (APP / "static/js/counter-jump.js").read_text(encoding="utf-8")
    # invalid_consumption fängt schon die Prüfung der Eingabe ab.
    assert [code for code in ERROR_CODES if f"case '{code}'" not in source] == ["invalid_consumption"]
