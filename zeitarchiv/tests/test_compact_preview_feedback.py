"""Die Vorschau beim Verdichten reagiert immer sichtbar.

Auslöser: Browser ohne Monatsauswahl zeigen <input type="month"> als Textfeld. Aus „11/2026“ wurde NaN,
ServerTime.toEpoch() warf außerhalb des try, und der Klick auf „Vorschau“ blieb ohne jede Reaktion.
"""
import json
import subprocess

import pytest

from _paths import APP_JS, PAGE_JS, TEMPLATES

NOV_BERLIN = 1793487600  # 2026-11-01 00:00 Europe/Berlin
NOV_ENDE = 1796079599    # 2026-11-30 23:59:59 Europe/Berlin


def _preview(start: str, end: str, antwort: str = "{ok: true, json: async () => ({months: 0})}") -> dict:
    """Führt previewCompact() in node aus; Status und Knopf werden auch WÄHREND der Anfrage festgehalten."""
    skript = f"""
    global.window = global;
    const felder = {{}};
    const feld = (id) => felder[id] ??= {{value: '', textContent: '', className: '', innerHTML: '', appendChild() {{}}}};
    global.document = {{
      documentElement: {{lang: 'de', dataset: {{tz: 'Europe/Berlin'}}}},
      getElementById: feld, addEventListener() {{}}, createElement: () => ({{}}), querySelector: () => null,
      body: {{addEventListener() {{}}}},
    }};
    global.location = {{search: ''}};
    global.BASE = ''; global.ENTITY_ID = 'sensor.x';
    {(APP_JS / "server-time.js").read_text()}
    {(APP_JS / "i18n.js").read_text()}
    {(PAGE_JS / "cleanup.js").read_text()}
    feld('compact-start').value = {json.dumps(start)};
    feld('compact-end').value = {json.dumps(end)};
    feld('compact-target').value = '5min';
    const knopf = {{disabled: false}};
    const status = feld('compact-value-status');
    const out = {{body: null, waehrend: null}};
    global.fetch = async (url, options) => {{
      out.body = JSON.parse(options.body);
      out.waehrend = {{text: status.textContent, gesperrt: knopf.disabled}};
      return {antwort};
    }};
    previewCompact(knopf).catch((e) => {{ out.geworfen = String(e); }}).then(() => {{
      console.log(JSON.stringify({{
        ...out, text: status.textContent, klasse: status.className, gesperrt: knopf.disabled,
        ergebnis: feld('compact-preview').innerHTML,
      }}));
    }});
    """
    lauf = subprocess.run(["node", "-e", skript], capture_output=True, text=True, check=True)
    return json.loads(lauf.stdout)


@pytest.mark.parametrize("eingabe", ["2026-11", "11/2026", "11.2026", " 2026/11 "])
def test_a_month_typed_as_text_is_understood(eingabe):
    ergebnis = _preview(eingabe, eingabe)
    assert "geworfen" not in ergebnis
    assert (ergebnis["body"]["start_ts"], ergebnis["body"]["end_ts"]) == (NOV_BERLIN, NOV_ENDE)


@pytest.mark.parametrize("eingabe", ["November 2026", "2026-13", "11/26", "abc"])
def test_an_unreadable_month_is_reported_instead_of_ignored(eingabe):
    ergebnis = _preview(eingabe, "2026-11")
    assert "geworfen" not in ergebnis
    assert ergebnis["body"] is None
    assert "JJJJ-MM" in ergebnis["text"] and "err" in ergebnis["klasse"]


def test_the_preview_shows_that_it_is_working_and_cannot_be_started_twice():
    ergebnis = _preview("2026-11", "2026-11")
    assert ergebnis["waehrend"] == {"text": "Vorschau wird berechnet…", "gesperrt": True}
    assert (ergebnis["text"], ergebnis["gesperrt"]) == ("", False)
    assert ergebnis["ergebnis"]
    assert 'onclick="previewCompact(this)"' in (TEMPLATES / "cleanup.html").read_text(encoding="utf-8")


def test_a_failed_preview_reports_the_error_and_releases_the_button():
    ergebnis = _preview("2026-11", "2026-11", "{ok: false, json: async () => ({})}")
    assert (ergebnis["text"], ergebnis["gesperrt"]) == ("Vorschau fehlgeschlagen.", False)
