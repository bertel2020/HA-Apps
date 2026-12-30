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


@pytest.mark.parametrize("script", ["pages/chart_editor.js", "pages/entity_detail.js", "chart-tile-render.js"])
def test_the_rolling_average_dot_has_the_colour_of_its_line(script: str) -> None:
    source = (JS / script).read_text(encoding="utf-8")
    series = source[source.index("(Ø gleitend)"):][:900]
    line = re.search(r"lineStyle: \{width: 2\.5, color(?:: (.*?))?\},", series).group(1)
    dot = re.search(r"itemStyle: \{color(?:: (.*?))?\},", series)
    assert dot and dot.group(1) == line


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("zone", ["Europe/Berlin", "America/New_York", "Asia/Tokyo"])
def test_axis_and_period_heading_use_the_time_of_the_server(page: str, zone: str) -> None:
    source = _source(page)
    label = re.search(r"    function formatPeriodLabel\(.*?\n    }\n", source, re.S).group(0)
    # Auf der Chart-Seite stehen die Formatierer vor der Funktion, auf der Entitätsseite darin.
    formats = "" if "const fmtDay = " in label else "\n".join(
        re.findall(r"^    const (?:fmtDay|fmtDayMonth|fmtMonthYear|fmtMonthShort|fmtTime|serverYear) = .*$", source, re.M))
    axis = re.search(r"          const fmt = ts => \{.*?\n          };\n", source, re.S).group(0)
    call = "formatPeriodLabel(range, false, a, b, 5, false)" if page == "entity_detail.js" else "formatPeriodLabel(range, false, a, b, false)"
    out = _node(f"""
      global.window = global;
      global.document = {{documentElement: {{lang: 'de', dataset: {{tz: 'Europe/Berlin'}}}}}};
      {(JS / "server-time.js").read_text(encoding="utf-8")}
      const LOCALE = 'de-DE', t = (text, values) => text.replace('{{range}}', values && values.range);
      {formats}
      {label}
      const heading = (range, a, b) => {call};
      const tick = (range, ts) => (function () {{ {axis} return fmt(ts); }}).call({{range}});
      const day = {DEZ_BERLIN}, year = {DEZ_BERLIN} - 334 * 86400;
      console.log(JSON.stringify([
        heading('hour', day, day + 3600), heading('day', day, day + 86400), heading('week', day, day + 7 * 86400),
        heading('month', day, day + 31 * 86400), heading('year', year, day + 31 * 86400),
        tick('day', day), tick('month', day), tick('year', day), tick('decade', year),
      ]));
    """, zone)
    assert out == [
        "01.12.2026 · 00:00–00:59 Uhr", "01.12.2026", "01.12.–07.12. 2026", "Dez. 2026", "2026",
        "00:00", "01.12.", "Dez. 2026", "2026",
    ]


@pytest.mark.parametrize("zone", ["Europe/Berlin", "America/New_York"])
def test_the_zoom_section_is_named_in_the_time_of_the_server(zone: str) -> None:
    source = (JS / "chart-zoom.js").read_text(encoding="utf-8")
    function = re.search(r"  function rangeLabel\(.*?\n  }\n", source, re.S).group(0)
    out = _node(f"""
      global.window = global;
      global.document = {{documentElement: {{lang: 'de', dataset: {{tz: 'Europe/Berlin'}}}}}};
      {(JS / "server-time.js").read_text(encoding="utf-8")}
      window.ZA_FORMAT = 'de-DE';
      {function}
      const a = {DEZ_BERLIN * 1000};
      console.log(JSON.stringify([2 * 3600e3, 5 * 864e5, 500 * 864e5].map(span => rangeLabel({{start: a, end: a + span}}))));
    """, zone)
    assert out == ["00:00 – 02:00", "01.12. – 06.12.", "2026 – 2028"]


def test_ticks_inside_a_zoom_and_the_compared_year_follow_the_server() -> None:
    for page in PAGES:
        source = _source(page)
        assert "getFullYear()" not in source
        assert ".getMonth()" not in source
    tick = re.search(r"        zoomTickLabel\(ms\) \{.*?\n        },\n", _source("chart_editor.js"), re.S).group(0)
    assert len(re.findall(r"toLocale(?:Date|Time)String\(", tick)) == tick.count("ServerTime.withZone(") == 3
