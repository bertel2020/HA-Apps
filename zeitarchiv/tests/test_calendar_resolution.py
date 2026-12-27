"""Auflösung „1 Monat“, „3 Monate“, „1 Jahr“, „2 Jahre“: echte Kalenderabschnitte.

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
            "const RESOLUTION_SECONDS", "const CALENDAR_MONTHS", "function bucketAnchor",
            "function resamplePoints", "function compareShifter",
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
def test_shorter_ranges_and_full_are_unchanged(path) -> None:
    start = _ts(2025, 6, 2)
    days = [{"ts": _ts(2025, 6, d, h), "value": 1} for d in (2, 3) for h in (0, 12)]
    assert _resample(path, days, "month", "medium", start) == [(_ts(2025, 6, 2), 2), (_ts(2025, 6, 3), 2)]
    assert _resample(path, _months(2025), "year", "auto", _ts(2025)) == [(_ts(2025, m), m) for m in range(1, 13)]


def test_full_year_stays_one_bar() -> None:
    assert _resample(FILES[0], _months(2025), "year", "full", _ts(2025)) == [(_ts(2025), 78)]


@pytest.mark.parametrize("path", FILES)
@pytest.mark.parametrize(("current", "previous"), [(2025, 2024), (2024, 2023), (2026, 2025)])
def test_comparison_lands_on_the_same_month(path, current, previous) -> None:
    """Feste Tagesverschiebung läge nach einem Schaltjahr ab März einen Tag daneben."""
    stamps = [_ts(previous, m) for m in range(1, 13)]
    body = f"{stamps}.map(compareShifter('year', 'medium', {_ts(current)}, {_ts(previous)}))"
    assert _run(path, body) == [_ts(current, m) * 1000 for m in range(1, 13)]


@pytest.mark.parametrize("path", FILES)
def test_comparison_of_decades_and_rolling_years(path) -> None:
    body = f"{[_ts(y) for y in (2007, 2009)]}.map(compareShifter('decade', 'coarse', {_ts(2017)}, {_ts(2007)}))"
    assert _run(path, body) == [_ts(2017) * 1000, _ts(2019) * 1000]
    # 365 Tage zurück fällt nach dem 29. Februar in einen anderen Kalendermonat.
    body = f"[{_ts(2024, 3)}].map(compareShifter('year', 'medium', {_ts(2025, 2, 28)}, {_ts(2024, 2, 29)}))"
    assert _run(path, body) == [_ts(2025, 3) * 1000]
    body = f"[{_ts(2024, 3)}].map(compareShifter('year', 'medium', {_ts(2025, 3, 1)}, {_ts(2024, 2, 29)}))"
    assert _run(path, body) == [_ts(2025, 3) * 1000]


@pytest.mark.parametrize("path", FILES)
def test_comparison_shift_is_unchanged_otherwise(path) -> None:
    start, before = _ts(2025), _ts(2024)
    body = f"[{_ts(2024, 5)}].map(compareShifter('year', 'auto', {start}, {before}))"
    assert _run(path, body) == [(_ts(2024, 5) + start - before) * 1000]
    assert _run(path, f"[5].map(compareShifter('year', 'medium', {start}, null))") == [5000]


@pytest.mark.parametrize("path", FILES)
def test_every_comparison_uses_the_shifter(path) -> None:
    source = (APP / path).read_text(encoding="utf-8")
    assert "p.ts * 1000 + shift" not in source
