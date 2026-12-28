"""Verlauf eines Ereignisses (pages/incidents.js) in node: Lage der Beschriftung."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest
from _paths import APP

JS = APP / "static" / "js" / "pages" / "incidents.js"

SCRIPT = """
const fs = require('fs');
const [file, width, chart] = [process.argv[1], Number(process.argv[2]), process.argv[3]];
const svg = {clientWidth: width, innerHTML: ''};
const plot = {offsetWidth: width, dataset: {chart}, classList: {toggle() {}}, querySelector: s => s === 'svg' ? svg : {}};
const handlers = {};
const root = {
  dataset: {}, addEventListener: (name, fn) => { handlers[name] = fn; },
  querySelector: () => ({hidden: false}), querySelectorAll: s => s === '.inc-plot' ? [plot] : [],
};
global.window = {addEventListener() {}, location: {}};
global.document = {getElementById: () => root, querySelector: () => root};
global.escapeHtml = s => s;
global.htmx = {trigger() {}};
(0, eval)(fs.readFileSync(file, 'utf8'));
handlers['htmx:afterSettle']({target: {}});
console.log(svg.innerHTML);
"""


def label_position(width: int, bad_value: float) -> tuple[float, float, str]:
    """Lage der Beschriftung des letzten falschen Werts bei 15 richtigen, 31 falschen, 15 richtigen Werten."""
    points = [
        {
            "ts": i * 1800, "value": bad_value if 15 <= i < 46 else 2.3 if i < 15 else 2.9,
            "role": "bad" if 15 <= i < 46 else "good", "label": "0 kWh" if 15 <= i < 46 else "2,9 kWh", "note": "", "time": "07.12. 00:00",
        }
        for i in range(61)
    ]
    chart = json.dumps({"points": points, "counter": True, "done": False})
    out = subprocess.run(["node", "-e", SCRIPT, str(JS), str(width), chart], capture_output=True, text=True, check=True, timeout=20).stdout
    match = re.search(r'<text x="([\d.]+)" y="([\d.]+)" class="inc-value" text-anchor="(\w+)"', out)
    assert match, out[:500]
    return float(match[1]), float(match[2]), match[3]


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
@pytest.mark.parametrize(("bad_value", "marker_y"), [(0, 216), (9, 20)])
def test_the_label_of_the_last_wrong_value_does_not_cover_the_others_on_a_phone(bad_value: float, marker_y: int) -> None:
    _, y, anchor = label_position(330, bad_value)
    assert anchor == "end"
    # Textmitte liegt rund 5 px über der Grundlinie; Markierung und Schrift sind je etwa 7 px hoch zu beiden Seiten.
    assert abs((y - 5) - marker_y) >= 14
    assert 12 <= y <= 224


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
def test_the_label_stays_beside_the_value_where_there_is_room() -> None:
    _, y, anchor = label_position(1180, 0)
    assert (anchor, y) == ("start", 221)


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
@pytest.mark.parametrize(("after", "below"), [(0.0, False), (3.0, True)])
def test_the_name_of_a_step_is_not_drawn_on_a_rising_line(after: float, below: bool) -> None:
    """Steigt der Zähler nach dem Sprung weiter, liefe die Linie durch eine Beschriftung über dem Punkt."""
    points = [
        {"ts": i * 3600, "value": 100 + (20 if i >= 10 else 0) + max(0, min(i - 10, 2)) * after,
         "role": "mark" if i == 10 else "good", "label": "1 kWh", "note": "Sprung ausgeglichen", "time": "07.01. 12:00"}
        for i in range(24)
    ]
    chart = json.dumps({"points": points, "counter": True, "done": True})
    out = subprocess.run(["node", "-e", SCRIPT, str(JS), "900", chart], capture_output=True, text=True, check=True, timeout=20).stdout
    label = re.search(r'<text x="[\d.]+" y="([\d.]+)" class="inc-value"[^>]*>Sprung ausgeglichen', out)
    ring = re.search(r'class="inc-ring" cx="[\d.]+" cy="([\d.]+)"', out)
    assert label and ring, out[-600:]
    assert (float(label[1]) > float(ring[1])) is below


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
@pytest.mark.parametrize("width", [280, 330, 900])
def test_the_name_of_a_step_fits_into_the_chart(width: int) -> None:
    points = [
        {"ts": i * 3600, "value": 100 + 20 * max(0, min(i - 14, 3)), "role": "mark" if 15 <= i <= 17 else "good",
         "label": "11.620,05 kWh", "note": "Sprung ausgeglichen", "time": "07.01. 12:00"}
        for i in range(31)
    ]
    chart = json.dumps({"points": points, "counter": True, "done": True})
    out = subprocess.run(["node", "-e", SCRIPT, str(JS), str(width), chart], capture_output=True, text=True, check=True, timeout=20).stdout
    label = re.search(r'<text x="([\d.]+)" y="([\d.]+)" class="inc-value" text-anchor="(\w+)"', out)
    assert label, out[-600:]
    length = len("Sprung ausgeglichen") * 7.5
    start = float(label[1]) - (length if label[3] == "end" else 0)
    assert start >= 0 and start + length <= width


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
@pytest.mark.parametrize("width", [280, 317, 900])
def test_the_last_value_has_room_beside_the_line(width: int) -> None:
    points = [
        {"ts": i * 3600, "value": 8274 + i + (3565 if i > 9 else 0), "role": "mark" if i == 10 else "good",
         "label": "11.843,07 kWh", "note": "Sprung", "time": "07.01. 12:00"} for i in range(20)
    ]
    chart = json.dumps({"points": points, "counter": True, "done": False})
    out = subprocess.run(["node", "-e", SCRIPT, str(JS), str(width), chart], capture_output=True, text=True, check=True, timeout=20).stdout
    match = re.search(r'<text x="([\d.]+)" y="[\d.]+" >11\.843,07 kWh', out)
    assert match, out[-600:]
    # Schmal gemessen braucht die Beschriftung rund 6,5 px je Zeichen.
    assert float(match[1]) + 13 * 6.5 <= width
