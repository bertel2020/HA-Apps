"""Links von außen über Home Assistant (ha-link.js) in node: welche Adresse welche Seite der App öffnet."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from _paths import APP, template_text

SCRIPT = APP / "static/js/ha-link.js"

RUN = """
const vm = require('vm'), fs = require('fs');
const code = fs.readFileSync(process.argv[1], 'utf8');
const out = JSON.parse(process.argv[2]).map(({paths, report}) => {
  const frame = {};
  return paths.map((path) => {
    let target = null;
    const window = {
      frameElement: path === null ? null : frame,
      ServerTime: {parts: () => ({year: 2026, month: 2, day: 10})},
      parent: {location: {pathname: path}},
      location: {replace: (url) => { target = url; }},
    };
    vm.runInNewContext(code, {window, document: {currentScript: {dataset: {root: '/ing', report}}}});
    return target;
  });
});
console.log(JSON.stringify(out));
"""


def _open(*paths: str | None, report: str = "1") -> list[str | None]:
    """Seiten, die nacheinander im selben Rahmen laden, mit der jeweiligen Adresse von Home Assistant."""
    if shutil.which("node") is None:
        pytest.skip("node nicht verfügbar")
    run = subprocess.run(
        ["node", "-e", RUN, str(SCRIPT), json.dumps([{"paths": paths, "report": report}])],
        capture_output=True, text=True, check=True,
    )
    return json.loads(run.stdout)[0]


@pytest.mark.parametrize(("path", "target"), [
    ("/c1c_zeitarchiv/energiedashboard", "/ing/energiedashboard"),
    ("/c1c_zeitarchiv/energiedashboard/2025", "/ing/energiedashboard?range=year&offset=-1"),
    ("/c1c_zeitarchiv/energiedashboard/2025-11", "/ing/energiedashboard?range=month&offset=-3"),
    ("/app/local_zeitarchiv/energiedashboard/2026-01-31/", "/ing/energiedashboard?range=day&offset=-10"),
    ("/zeitarchiv/energiedashboard/report/2025", "/ing/energiedashboard/report?range=year&offset=-1"),
    # Zukunft zeigt den laufenden Zeitraum, ein unmögliches Datum die Standardansicht.
    ("/c1c_zeitarchiv/energiedashboard/2030", "/ing/energiedashboard?range=year&offset=0"),
    ("/c1c_zeitarchiv/energiedashboard/2025-02-30", "/ing/energiedashboard"),
    # Alles andere bleibt auf der Startseite, auch der Rahmen eines Kachel-Popups in der App selbst.
    ("/c1c_zeitarchiv", None),
    ("/c1c_zeitarchiv/settings/reset", None),
    ("/c1c_zeitarchiv/energiedashboard/../settings", None),
    ("/api/hassio_ingress/abc/energiedashboard", None),
    ("/energiedashboard/2025", None),
    (None, None),
])
def test_link_opens_the_period(path: str | None, target: str | None) -> None:
    assert _open(path) == [target]


def test_link_is_followed_once_per_frame() -> None:
    link = "/c1c_zeitarchiv/energiedashboard/2025"
    assert _open(link, link) == ["/ing/energiedashboard?range=year&offset=-1", None]


def test_without_energy_dashboard_the_report_link_opens_its_setup() -> None:
    assert _open("/c1c_zeitarchiv/energiedashboard/report/2025", report="") == ["/ing/energiedashboard?range=year&offset=-1"]


def test_every_page_loads_it_after_the_server_time() -> None:
    base = template_text("base.html")
    assert base.index("js/server-time.js") < base.index("js/ha-link.js") < base.index("js/page-memory.js")
