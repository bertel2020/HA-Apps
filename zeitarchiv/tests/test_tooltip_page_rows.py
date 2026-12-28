"""Tooltips der Chart- und der Entitätsseite: Farben des Themes, Zeit des Servers, vollständige Zeilen.

Beide Seiten gaben dem Tooltip keine Farbe mit (ECharts nimmt dann Weiß, auch im Dunkelmodus), formatierten die Zeit in
der Zone des Browsers und ließen beim gleitenden Durchschnitt den Zeitstempel weg („Invalid Date“).
"""

from __future__ import annotations

import json
import os
import re
import subprocess

import pytest

from _paths import APP

JS = APP / "static" / "js"
PAGES = ["chart_editor.js", "entity_detail.js"]
DEZ_BERLIN = 1796079600  # 2026-12-01 00:00 Europe/Berlin


def _source(page: str) -> str:
    return (JS / "pages" / page).read_text(encoding="utf-8")


def _node(script: str, zone: str = "Europe/Berlin"):
    run = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True, env={**os.environ, "TZ": zone})
    return json.loads(run.stdout)


@pytest.mark.parametrize("given", [{"trigger": "axis"}, {"trigger": "item", "textStyle": {"fontSize": 12}}])
def test_a_tooltip_without_colours_takes_those_of_the_theme(given: dict) -> None:
    tip = _node(f"""
      const win = {{}};
      new Function('window', {json.dumps((JS / "tooltip-hold.js").read_text(encoding="utf-8"))})(win);
      let seen;
      const chart = {{setOption: o => {{ seen = o; }}, getDom: () => null}};
      win.TooltipHold.attach(chart);
      chart.setOption({{tooltip: {json.dumps(given)}}});
      console.log(JSON.stringify(seen.tooltip));
    """)
    assert tip["backgroundColor"] == "var(--surface)"
    assert tip["borderColor"] == "var(--border)"
    assert tip["textStyle"] == {"color": "var(--ink-muted)", **given.get("textStyle", {})}


def test_own_colours_win_over_those_of_the_theme() -> None:
    own = {"backgroundColor": "#111", "borderColor": "#222", "textStyle": {"color": "#333"}}
    tip = _node(f"""
      const win = {{}};
      new Function('window', {json.dumps((JS / "tooltip-hold.js").read_text(encoding="utf-8"))})(win);
      let seen;
      const chart = {{setOption: o => {{ seen = o; }}, getDom: () => null}};
      win.TooltipHold.attach(chart);
      chart.setOption({{tooltip: {json.dumps(own)}}});
      console.log(JSON.stringify(seen.tooltip));
    """)
    assert {key: tip[key] for key in own} == own


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("zone", ["Europe/Berlin", "America/New_York", "Asia/Tokyo"])
def test_the_tooltip_names_the_time_of_the_server(page: str, zone: str) -> None:
    function = re.search(r"    function fmtTooltipTimestamp\(.*?\n    }\n", _source(page), re.S).group(0)
    texts = _node(f"""
      global.window = global;
      global.document = {{documentElement: {{lang: 'de', dataset: {{tz: 'Europe/Berlin'}}}}}};
      {(JS / "server-time.js").read_text(encoding="utf-8")}
      const LOCALE = 'de-DE';
      {function}
      console.log(JSON.stringify([0, 3600, 86400, 86400 * 30, 86400 * 365].map(s => fmtTooltipTimestamp({DEZ_BERLIN * 1000}, s))));
    """, zone)
    assert texts == ["01.12.2026, 00:00:00", "01.12.2026, 00:00", "Di, 01.12.2026", "Dezember 2026", "2026"]


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("zone", ["Europe/Berlin", "America/New_York"])
def test_times_in_a_timeline_tooltip_are_those_of_the_server(page: str, zone: str) -> None:
    source = _source(page)
    clock = re.search(r"const fmtTime = ms => .*", source).group(0)
    stamp = re.search(r"const stamp = ms => .*", source).group(0)
    texts = _node(f"""
      global.window = global;
      global.document = {{documentElement: {{lang: 'de', dataset: {{tz: 'Europe/Berlin'}}}}}};
      {(JS / "server-time.js").read_text(encoding="utf-8")}
      const LOCALE = 'de-DE';
      {clock}
      {stamp}
      const ms = {(DEZ_BERLIN + 7) * 1000};
      console.log(JSON.stringify([fmtTime(ms), stamp(ms)]));
    """, zone)
    assert texts == ["00:00:07", "01.12., 00:00"]


@pytest.mark.parametrize("page", PAGES)
def test_a_rolling_average_row_carries_its_time(page: str) -> None:
    mapping = re.search(r"\.filter\(p => p\.value !== null\)\s*\.map\((p => \[.*?\])\)", _source(page), re.S).group(1)
    row = _node(f"""
      const s = {{unit: 'kWh'}}, seriesDecimals = 2, isDurationSeries = () => false, countView = false;
      console.log(JSON.stringify(({mapping})({{ts: 100, value: 5}})));
    """)
    assert row[:3] == [100000, 5, 100000]
