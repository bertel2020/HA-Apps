"""Reine Logik des Nachladens beim Zoom (static/js/zoom-refine.js, Roadmap 1.100), unter node ausgeführt."""
import json
import shutil
import subprocess

import pytest

from _paths import APP

MODULE = APP / "static/js/zoom-refine.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")


def _run(expression: str):
    script = f"const z = require({json.dumps(str(MODULE))}); console.log(JSON.stringify({expression}));"
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)


HOUR = 3600e3


def test_no_window_without_a_zoom_or_axis_limits() -> None:
    assert _run("z.requestWindow(null, 0, 1e9)") is None
    assert _run("z.requestWindow({start: 0, end: 1000}, null, 1e9)") is None
    assert _run("z.requestWindow({start: 5, end: 5}, 0, 1e9)") is None


def test_the_window_covers_the_visible_part_with_a_margin_and_is_in_whole_seconds() -> None:
    start, end = 10 * HOUR, 12 * HOUR
    window = _run(f"z.requestWindow({{start: {start}, end: {end}}}, 0, {48 * HOUR})")
    assert window["from"] * 1000 <= start - HOUR and window["to"] * 1000 >= end + HOUR
    assert window["to"] - window["from"] < 4 * 3600 + 2 * 3600 + 5, "höchstens Ausschnitt plus die doppelte halbe Spanne und Rundung"
    assert isinstance(window["from"], int) and isinstance(window["to"], int)


def test_the_window_is_clamped_to_the_axis() -> None:
    window = _run(f"z.requestWindow({{start: {0.2 * HOUR}, end: {2.9 * HOUR}}}, 0, {3 * HOUR})")
    assert window["from"] == 0 and window["to"] <= 3 * 3600 + 2


def test_equal_visible_windows_give_equal_requests_after_rounding() -> None:
    a = _run(f"z.requestWindow({{start: {10 * HOUR}, end: {12 * HOUR}}}, 0, {48 * HOUR})")
    b = _run(f"z.requestWindow({{start: {10 * HOUR}, end: {12 * HOUR}}}, 0, {48 * HOUR})")
    assert a == b


def test_a_window_longer_than_the_raw_limit_gives_none() -> None:
    day = 24 * HOUR
    assert _run(f"z.requestWindow({{start: {day}, end: {7 * day}}}, 0, {30 * day})") is None
    assert _run(f"z.requestWindow({{start: {day}, end: {2 * day}}}, 0, {30 * day})") is not None


@pytest.mark.parametrize(("bucket", "span_ms", "width", "expected"), [
    (3600, 2 * 3600e3, 1000, True),      # Stundenwerte, zwei Stunden auf 1000 Pixeln
    (60, 7 * 86400e3, 1000, False),      # Minutenwerte auf eine Woche: ein Bildpunkt umfasst Stunden
    (60, 3600e3, 1000, True),
    (None, 3600e3, 1000, False),
    (3600, 0, 1000, False),
    (3600, 3600e3, 0, False),
])
def test_needs_refine(bucket, span_ms, width, expected) -> None:
    assert _run(f"z.needsRefine({json.dumps(bucket)}, {span_ms}, {width})") is expected


MAP = "r => [r.ts * 1000, r.value, r.ts * 1000, 'W', 1, false]"


def test_merge_replaces_the_coarse_points_inside_the_window_only() -> None:
    coarse = "[[0, 1], [3600000, 2], [7200000, 3], [10800000, 4]]"
    fine = "[{ts: 3700, value: 20}, {ts: 3800, value: 21}, {ts: 7000, value: 22}]"
    out = _run(f"z.merge({coarse}, {fine}, 3600000, 10800000, null, {MAP})")
    assert [p[0] for p in out] == [0, 3700000, 3800000, 7000000, 10800000]
    assert out[1][1] == 20 and out[-1][1] == 4


def test_merge_keeps_the_time_order_with_unsorted_input() -> None:
    out = _run(f"z.merge([[0, 1]], [{{ts: 9, value: 1}}, {{ts: 3, value: 2}}], 1000, 20000, null, {MAP})")
    assert [p[0] for p in out] == sorted(p[0] for p in out)


def test_merge_holds_the_last_value_to_the_end_of_the_window() -> None:
    out = _run(f"z.merge([[0, 1], [3600000, 2]], [{{ts: 3700, value: 20}}], 3000000, 3900000, 9000000, {MAP})")
    assert out[-1][0] == 9000000 and out[-1][1] == 20, "der letzte feine Wert wird gehalten, nicht der grobe"
    assert out[-1][2] == 3700000


def test_merge_does_not_add_a_hold_point_when_the_series_already_reaches_the_end() -> None:
    out = _run(f"z.merge([[0, 1], [9000000, 2]], [], 3000000, 4000000, 9000000, {MAP})")
    assert [p[0] for p in out] == [0, 9000000]


def test_merge_skips_rows_the_mapper_rejects() -> None:
    out = _run("z.merge([[0, 1]], [{ts: 5, value: null}, {ts: 6, value: 3}], 1000, 20000, null, r => r.value == null ? null : [r.ts * 1000, r.value, r.ts * 1000])")
    assert [p[0] for p in out] == [0, 6000]


def test_the_cache_is_least_recently_used() -> None:
    script = (
        "(() => { const c = z.createCache(2); c.set('a', 1); c.set('b', 2); c.get('a'); c.set('c', 3); "
        "return [c.get('a'), c.get('b'), c.get('c'), c.size]; })()"
    )
    assert _run(script) == [1, None, 3, 2]
