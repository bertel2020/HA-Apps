"""Auflösungen ab „1 Tag“ bis „2 Jahre“: echte Kalenderabschnitte.

Feste 30-Tage-Abschnitte legten 2025 Februar und März in einen Balken und
benannten die übrigen nach dem Vormonat. Die Funktionen stehen gleichlautend in
chart_editor.js und chart-tile-render.js (Kachel und Lovelace-Karte) und laufen
hier ohne ECharts in node. Der Server steht in Berlin, der Browser auch woanders.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from _paths import APP

FILES = ["static/js/pages/chart_editor.js", "static/js/chart-tile-render.js"]
BERLIN = ZoneInfo("Europe/Berlin")


def _ts(year: int, month: int = 1, day: int = 1, hour: int = 0) -> int:
    return int(datetime(year, month, day, hour, tzinfo=BERLIN).timestamp())


def _block(source: str, head: str) -> str:
    """Deklaration ab ``head`` bis zur schließenden Klammer in derselben Einrückung."""
    match = re.search(rf"^( *){re.escape(head)}.*?^\1}};?$", source, re.S | re.M)
    assert match, head
    return match.group(0)


def _run(path: str, body: str, browser_tz: str = "Europe/Berlin"):
    source = (APP / path).read_text(encoding="utf-8")
    code = "\n".join([
        "global.window = global; global.document = {documentElement: {dataset: {tz: 'Europe/Berlin'}}};",
        (APP / "static/js/server-time.js").read_text(encoding="utf-8"),
        *(_block(source, head) for head in (
            "const RESOLUTION_SECONDS", "const CALENDAR_STEPS", "function bucketAnchor",
            "function resamplePoints",
        )),
        f"console.log(JSON.stringify({body}));",
    ])
    result = subprocess.run(
        ["node", "-e", code], check=True, capture_output=True, text=True, env={**os.environ, "TZ": browser_tz},
    )
    return json.loads(result.stdout)


def _resample(path, points, range_key, preset, start, aggregation="counter", tz="Europe/Berlin"):
    rows = _run(path, f"resamplePoints({json.dumps(points)}, '{range_key}', '{preset}', '{aggregation}', {start})", tz)
    return [(row["ts"], row["value"]) for row in rows]


def _months(year: int) -> list[dict]:
    return [{"ts": _ts(year, m), "value": m} for m in range(1, 13)]


@pytest.mark.parametrize("path", FILES)
@pytest.mark.parametrize("year", [2024, 2025, 2026])
@pytest.mark.parametrize("tz", ["Europe/Berlin", "America/New_York", "Asia/Tokyo"])
def test_one_month_keeps_every_calendar_month(path, year, tz) -> None:
    assert _resample(path, _months(year), "year", "medium", _ts(year), tz=tz) == [
        (_ts(year, m), m) for m in range(1, 13)
    ]


@pytest.mark.parametrize("path", FILES)
def test_days_are_grouped_by_calendar_month(path) -> None:
    points = [{"ts": _ts(2025, m, d), "value": m} for m in (1, 2, 3) for d in (1, 15, 28)]
    assert _resample(path, points, "year", "medium", _ts(2025), "standard") == [
        (_ts(2025, 1), 1), (_ts(2025, 2), 2), (_ts(2025, 3), 3),
    ]


@pytest.mark.parametrize("path", FILES)
@pytest.mark.parametrize("year", [2024, 2025])
def test_three_months_are_calendar_quarters(path, year) -> None:
    assert _resample(path, _months(year), "year", "coarse", _ts(year)) == [
        (_ts(year, 1), 6), (_ts(year, 4), 15), (_ts(year, 7), 24), (_ts(year, 10), 33),
    ]


@pytest.mark.parametrize("path", FILES)
def test_decade_starts_at_new_year(path) -> None:
    points = [{"ts": _ts(y), "value": 1} for y in range(2017, 2027)]
    assert _resample(path, points, "decade", "medium", _ts(2017)) == [(_ts(y), 1) for y in range(2017, 2027)]
    assert _resample(path, points, "decade", "coarse", _ts(2017)) == [(_ts(y), 2) for y in range(2017, 2027, 2)]


@pytest.mark.parametrize("path", FILES)
def test_rolling_year_uses_calendar_months_too(path) -> None:
    start = _ts(2025, 11, 20)
    points = [{"ts": ts, "value": 1} for ts in (start, _ts(2025, 12), _ts(2026, 1), _ts(2026, 2), _ts(2026, 3))]
    assert [ts for ts, _ in _resample(path, points, "year", "medium", start)] == [
        _ts(2025, 11), _ts(2025, 12), _ts(2026, 1), _ts(2026, 2), _ts(2026, 3),
    ]


@pytest.mark.parametrize("path", FILES)
@pytest.mark.parametrize("month", [3, 10])
@pytest.mark.parametrize("tz", ["Europe/Berlin", "America/New_York"])
def test_one_day_follows_the_clock_change(path, month, tz) -> None:
    """Feste 24 Stunden legten den 29. und 30. März 2026 zusammen, im Oktober hießen die Tage danach nach dem Vortag."""
    days = [{"ts": _ts(2026, month, d), "value": d} for d in range(1, 32)]
    assert _resample(path, days, "month", "medium", _ts(2026, month), tz=tz) == [(_ts(2026, month, d), d) for d in range(1, 32)]


@pytest.mark.parametrize("path", FILES)
def test_one_day_of_a_week_collects_its_hours(path) -> None:
    start = _ts(2026, 10, 24, 14)  # rollierend, mitten am Tag
    hours = [{"ts": start + h * 3600, "value": 1} for h in range(72)]
    assert _resample(path, hours, "week", "coarse", start) == [
        (_ts(2026, 10, 24), 10), (_ts(2026, 10, 25), 25), (_ts(2026, 10, 26), 24), (_ts(2026, 10, 27), 13),
    ]


@pytest.mark.parametrize("path", FILES)
@pytest.mark.parametrize("month", [3, 10])
def test_one_week_counts_seven_calendar_days_from_the_start(path, month) -> None:
    days = [{"ts": _ts(2026, month, d), "value": 1} for d in range(1, 32)]
    weeks = [(_ts(2026, month, 1), 7), (_ts(2026, month, 8), 7), (_ts(2026, month, 15), 7), (_ts(2026, month, 22), 7), (_ts(2026, month, 29), 3)]
    assert _resample(path, days, "month", "coarse", _ts(2026, month)) == weeks
    # Rollierend beginnt das Fenster mitten am ersten Tag: der gehört trotzdem in die erste Woche.
    assert _resample(path, days, "month", "coarse", _ts(2026, month, 1, 14)) == weeks


@pytest.mark.parametrize("path", FILES)
def test_twelve_hours_and_three_days_sit_on_the_clock(path) -> None:
    """Beide Fenster beginnen irgendwann (hier 14:37): Die Abschnitte liegen trotzdem auf Viertelstunden, 3 und 6 Uhr."""
    start = _ts(2026, 12, 24, 14) + 37 * 60
    fine = [{"ts": _ts(2026, 12, 24, 14) + 35 * 60 + i * 300, "value": 1} for i in range(144)]
    got = _resample(path, fine, "12h", "medium", start)
    assert {ts % 900 for ts, _ in got} == {0} and [v for _, v in got[:3]] == [2, 3, 3]
    # Stundenwerte (Balken) bleiben auf ihrer Stunde, statt nach dem Fensterbeginn zu zählen.
    hours = [{"ts": _ts(2026, 12, 24, 14) + h * 3600, "value": h} for h in range(13)]
    for preset in ("medium", "coarse", "auto"):
        assert _resample(path, hours, "12h", preset, start) == [(p["ts"], p["value"]) for p in hours], preset
    for preset, step in (("medium", 3), ("coarse", 6)):
        got = _resample(path, [{"ts": _ts(2026, 12, 24, 14) + h * 3600, "value": 1} for h in range(73)], "3d", preset, start)
        assert {datetime.fromtimestamp(ts, BERLIN).hour % step for ts, _ in got} == {0}
        assert sum(v for _, v in got) == 73 and got[1][1] == step


@pytest.mark.parametrize("path", FILES)
def test_shorter_ranges_and_full_are_unchanged(path) -> None:
    start = _ts(2025, 6, 2)
    days = [{"ts": _ts(2025, 6, d, h), "value": 1} for d in (2, 3) for h in (0, 12)]
    assert _resample(path, days, "month", "medium", start) == [(_ts(2025, 6, 2), 2), (_ts(2025, 6, 3), 2)]
    assert _resample(path, _months(2025), "year", "auto", _ts(2025)) == [(_ts(2025, m), m) for m in range(1, 13)]


def test_full_year_stays_one_bar() -> None:
    assert _resample(FILES[0], _months(2025), "year", "full", _ts(2025)) == [(_ts(2025), 78)]


def _js(body: str):
    code = "\n".join([
        "global.window = global; global.document = {documentElement: {dataset: {tz: 'Europe/Berlin'}}};",
        "global.t = s => s; global.NumberFormat = {fmtDuration: String};",
        *((APP / f"static/js/{name}.js").read_text(encoding="utf-8")
          for name in ("server-time", "tooltip-hold", "period-navigation", "period-jump", "chart-click")),
        f"console.log(JSON.stringify({body}));",
    ])
    result = subprocess.run(["node", "-e", code], check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


def _shifted(stamps: list[int], start: int, before: int | None) -> list[float]:
    points = [{"ts": ts} for ts in stamps]
    before_js = "null" if before is None else before
    return _js(f"{stamps}.map(ServerTime.compareShifter({json.dumps(points)}, {start}, {before_js}).toAxis)")


@pytest.mark.parametrize(("current", "previous"), [(2025, 2024), (2024, 2023), (2026, 2025)])
def test_comparison_lands_on_the_same_month(current, previous) -> None:
    """Feste Tagesverschiebung läge nach einem Schaltjahr ab März einen Tag daneben."""
    stamps = [_ts(previous, m) for m in range(1, 13)]
    assert _shifted(stamps, _ts(current), _ts(previous)) == [_ts(current, m) * 1000 for m in range(1, 13)]


def test_comparison_of_quarters_decades_and_rolling_years() -> None:
    assert _shifted([_ts(2025, 10), _ts(2025, 11)], _ts(2026), _ts(2025, 10)) == [_ts(2026) * 1000, _ts(2026, 2) * 1000]
    assert _shifted([_ts(2007), _ts(2009)], _ts(2017), _ts(2007)) == [_ts(2017) * 1000, _ts(2019) * 1000]
    # 365 Tage zurück fällt nach dem 29. Februar in einen anderen Kalendermonat.
    for start in (_ts(2025, 2, 28), _ts(2025, 3, 1)):
        assert _shifted([_ts(2024, 3)], start, _ts(2024, 2, 29)) == [_ts(2025, 3) * 1000]


def test_days_and_hours_keep_the_plain_shift() -> None:
    """Nur Monate und Jahre wandern nach dem Kalender: bei Tagen fielen 29. Februar und 1. März zusammen."""
    days = [_ts(2024, 2, 28), _ts(2024, 2, 29), _ts(2024, 3, 1)]
    shift = _ts(2025) - _ts(2024)
    assert _shifted(days, _ts(2025), _ts(2024)) == [(ts + shift) * 1000 for ts in days]
    assert _shifted([_ts(2025, 6, 1)], _ts(2025, 6, 2), _ts(2025, 6, 1)) == [_ts(2025, 6, 2) * 1000]
    assert _shifted([_ts(2025, 3)], _ts(2025), None) == [_ts(2025, 3) * 1000]


@pytest.mark.parametrize(("current", "previous", "days"), [
    ((2026, 4), (2026, 3), 30), ((2026, 3), (2025, 3), 31), ((2026, 11), (2026, 10), 30), ((2026, 10), (2026, 9), 30),
])
def test_days_stay_aligned_across_the_clock_change(current, previous, days) -> None:
    """Der Tag der Zeitumstellung hat 23 oder 25 Stunden: fest verschoben lägen die Tage danach eine Stunde daneben."""
    stamps = [_ts(*previous, d) for d in range(1, days + 1)]
    expected = [_ts(*current, d) for d in range(1, days + 1)]
    assert _shifted(stamps, _ts(*current), _ts(*previous)) == [ts * 1000 for ts in expected]
    points = json.dumps([{"ts": ts} for ts in stamps])
    back = f"{expected}.map(ts => ServerTime.compareShifter({points}, {expected[0]}, {stamps[0]}).toReal(ts * 1000))"
    assert _js(back) == [ts * 1000 for ts in stamps]


def test_rolling_days_stay_aligned_across_the_clock_change() -> None:
    """Rollierend beginnt das Fenster mitten am Tag, die Tageswerte trotzdem um Mitternacht."""
    stamps = [_ts(2026, 3, d) for d in (28, 29, 30, 31)]
    assert _shifted(stamps, _ts(2026, 4, 26, 14), _ts(2026, 3, 27, 14)) == [
        ts * 1000 for ts in (_ts(2026, 4, 27), _ts(2026, 4, 28), _ts(2026, 4, 29), _ts(2026, 4, 30))
    ]


def test_hours_keep_the_plain_shift() -> None:
    hours = [_ts(2026, 3, 28) + h * 3600 for h in range(24)]
    shift = _ts(2026, 3, 29) - _ts(2026, 3, 28)
    assert _shifted(hours, _ts(2026, 3, 29), _ts(2026, 3, 28)) == [(ts + shift) * 1000 for ts in hours]


def test_click_on_a_shifted_line_finds_the_real_month() -> None:
    points = json.dumps([{"ts": _ts(2024, m)} for m in range(1, 13)])
    body = f"""(() => {{
      const shift = ServerTime.compareShifter({points}, {_ts(2025)}, {_ts(2024)});
      const entry = {{line: true, bucket: false, visible: () => true, shift: ({_ts(2025)} - {_ts(2024)}) * 1000, shifter: shift,
        data: {points}.map(p => [shift.toAxis(p.ts), 1, p.ts * 1000])}};
      const main = {{line: true, bucket: false, visible: () => true, data: entry.data.map(r => [r[0], 1, r[0]])}};
      const at = entries => ChartClick.select(entries, {_ts(2025, 3)} * 1000, 365 * 86400e3);
      const both = at([main, entry]);
      const alone = at([entry]);
      return [both.rows.map(r => PeriodJump.at(r.period.ms, 'month').date), alone.period.date, alone.band];
    }})()"""
    dates, alone, band = _js(body)
    assert [d[:7] for d in dates] == ["2025-03", "2024-03"]
    assert alone[:7] == "2024-03"
    assert band == [_ts(2025, 3) * 1000, _ts(2025, 4) * 1000]


@pytest.mark.parametrize("path", [*FILES, "static/js/pages/entity_detail.js"])
def test_every_comparison_uses_the_shifter(path) -> None:
    source = (APP / path).read_text(encoding="utf-8")
    assert "ServerTime.compareShifter(" in source
    assert "p.ts * 1000 + shift" not in source


@pytest.mark.parametrize(("rows", "expected"), [
    # Balken mit Vergleich (ohne holdBucket): die Überschrift nennt den gezeigten Zeitraum, nicht das Vorjahr.
    ([{"holdBucket": True, "holdAgeMs": 0}, {}], [0]),
    ([{"holdBucket": True, "holdAgeMs": 0}, {}, {"holdBucket": True, "holdAgeMs": 0}, {}], [0, 2]),
    # Hauptbalken veraltet (laufendes Jahr): es bleibt der Vergleich.
    ([{"holdBucket": True, "holdAgeMs": 9}, {}], [1]),
    # Linien richten sich wie bisher nach den Linien, auch neben Balken.
    ([{"holdBucket": False, "holdAgeMs": 0}, {}], [0, 1]),
    ([{"holdBucket": True, "holdAgeMs": 0}, {"holdBucket": False, "holdAgeMs": 0}], [1]),
    ([{"holdBucket": True, "holdAgeMs": 0}, {"holdBucket": True, "holdAgeMs": 0}], [0, 1]),
    ([{"holdBucket": True, "holdAgeMs": 9}], []),
    ([{}, {}], [0, 1]),
])
def test_tooltip_heading_names_the_shown_period(rows, expected) -> None:
    assert _js(f"TooltipHold.headingRows({json.dumps(rows)})") == expected


def test_chart_page_uses_the_heading_rule() -> None:
    assert "TooltipHold.headingRows(params)" in (APP / FILES[0]).read_text(encoding="utf-8")
