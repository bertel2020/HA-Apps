"""Verknüpfte Dashboards: gespeicherte Ziele, Links neben dem Titel, mitgenommener Tag und Rückweg."""

from __future__ import annotations

import itertools
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from app.storage import restore_selective as rs
from app.storage.coordinator import StorageCoordinator
from app.storage.dashboard_link_store import parse_links
from app.storage.index import Index

from _paths import APP
from test_restore_selective import TZ, _backup, live  # noqa: F401  (Fixture)

_zaehler = itertools.count(1)


@pytest.fixture
def index(tmp_path: Path):
    idx = Index(tmp_path / "index.sqlite")
    try:
        yield idx
    finally:
        idx.close()


def _stored(index: Index, dashboard_id: int) -> list:
    return parse_links(index.get_dashboard(dashboard_id)["links"])


# --- Speicherung -------------------------------------------------------------------------------------------------


def test_links_are_saved_in_order_without_duplicates_and_without_the_dashboard_itself(index: Index) -> None:
    a, b = index.create_dashboard("A"), index.create_dashboard("B")
    assert _stored(index, a) == []
    assert index.set_dashboard_links(a, ["wetter", b, 1, b, a, 999, "energie"]) is True
    assert _stored(index, a) == ["wetter", b, 1, "energie"]
    assert index.set_dashboard_links(999, [1]) is False


def test_more_than_six_links_and_unknown_kinds_are_rejected(index: Index) -> None:
    ids = [index.create_dashboard(f"D{n}") for n in range(8)]
    with pytest.raises(ValueError):
        index.set_dashboard_links(1, ids[:7])
    with pytest.raises(ValueError):
        index.set_dashboard_links(1, ["bericht"])
    assert _stored(index, 1) == []


def test_copy_keeps_links_and_delete_removes_links_to_the_dashboard(index: Index) -> None:
    a, b = index.create_dashboard("A"), index.create_dashboard("B")
    index.set_dashboard_links(a, [b, "energie"])
    assert _stored(index, index.duplicate_dashboard(a)) == [b, "energie"]
    index.delete_dashboard(b)
    assert _stored(index, a) == ["energie"]


def test_reset_clears_the_links_of_the_default_dashboard(index: Index) -> None:
    index.set_dashboard_links(1, ["energie"])
    index.reset_everything()
    assert _stored(index, 1) == []


def test_migration_adds_an_empty_column(tmp_path: Path) -> None:
    path = tmp_path / "index.sqlite"
    Index(path).close()
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE dashboards DROP COLUMN links")
    conn.commit()
    conn.close()
    reopened = Index(path)
    try:
        assert _stored(reopened, 1) == []
    finally:
        reopened.close()


@pytest.mark.parametrize("raw", [None, "", "kaputt", "{}", '[true, 1.5, "fremd", null]'])
def test_unreadable_links_count_as_none(raw) -> None:
    assert parse_links(raw) == []


# --- Selektive Wiederherstellung ---------------------------------------------------------------------------------


def _restore(live, zip_path: Path, names: set[str], choices: dict | None = None):  # noqa: F811
    data_dir, index, _ = live
    with rs.BackupSource(zip_path) as source:
        overview = rs.load_settings_overview(source, index, data_dir)
        keys = {d["key"]: d["name"] for d in overview["dashboards"] if d["name"] in names}
        plan = rs.make_plan(overview, set(keys), {k: (choices or {}).get(n, "copy") for k, n in keys.items()})
        return overview, rs.apply_settings(data_dir, index, source, overview, plan, source_label="b")


def _by_name(index: Index) -> dict[str, dict]:
    return {d["name"]: d for d in index.list_dashboards()}


def test_restored_dashboards_link_to_each_other_under_their_new_ids(live) -> None:  # noqa: F811
    data_dir, index, _ = live
    a, b, gone = (index.create_dashboard(n) for n in ("A", "B", "Weg"))
    index.set_dashboard_links(a, [b, gone, 1, "wetter"])
    index.set_dashboard_links(b, [a])
    zip_path = _backup(data_dir, data_dir)
    for dashboard_id in (a, b, gone):
        index.delete_dashboard(dashboard_id)
    other = index.create_dashboard("Fremd")

    _, result = _restore(live, zip_path, {"A", "B"})
    now = _by_name(index)
    assert now["A"]["id"] not in (a, other)
    # „Weg“ wurde nicht wiederhergestellt und entfällt, statt auf ein fremdes Dashboard zu zeigen.
    assert _stored(index, now["A"]["id"]) == [now["B"]["id"], 1, "wetter"]
    assert _stored(index, now["B"]["id"]) == [now["A"]["id"]]
    rs.undo(data_dir, index, StorageCoordinator(), result["rollback"], TZ)
    assert "A" not in _by_name(index)


def test_overwriting_restores_the_links_and_undo_takes_them_back(live) -> None:  # noqa: F811
    data_dir, index, _ = live
    a, b = index.create_dashboard("A"), index.create_dashboard("B")
    index.set_dashboard_links(a, [b])
    zip_path = _backup(data_dir, data_dir)
    index.set_dashboard_links(a, ["energie"])

    overview, result = _restore(live, zip_path, {"A"}, {"A": "over"})
    assert {d["name"]: d["st"] for d in overview["dashboards"]}["A"] == "diff"
    assert _stored(index, a) == [b]
    rs.undo(data_dir, index, StorageCoordinator(), result["rollback"], TZ)
    assert _stored(index, a) == ["energie"]


def test_equal_links_under_other_ids_are_no_difference(live) -> None:  # noqa: F811
    data_dir, index, _ = live
    a, b = index.create_dashboard("A"), index.create_dashboard("B")
    index.set_dashboard_links(a, [b])
    zip_path = _backup(data_dir, data_dir)
    index.delete_dashboard(b)
    index.set_dashboard_links(a, [index.create_dashboard("B")])
    with rs.BackupSource(zip_path) as source:
        overview = rs.load_settings_overview(source, index, data_dir)
    assert {d["name"]: d["st"] for d in overview["dashboards"]}["A"] == "same"


# --- Seiten ------------------------------------------------------------------------------------------------------


@pytest.fixture
def pages(client):
    from app.main import index

    n = next(_zaehler)
    old = {key: index.get_setting(key, "0") for key in ("energiedashboard_enabled", "wetterdashboard_enabled")}
    for key in old:
        index.set_setting(key, "1")
    a, b = index.create_dashboard(f"Quelle {n}"), index.create_dashboard(f"Ziel <{n}>")
    yield index, a, b, n
    index.set_dashboard_links(index.get_default_dashboard_id(), [])
    for dashboard_id in (a, b):
        index.delete_dashboard(dashboard_id)
    for key, value in old.items():
        index.set_setting(key, value)


def _nav(html: str) -> list[tuple[str, str]]:
    block = re.search(r'<nav class="dash-links".*?</nav>', html, re.S)
    if not block:
        return []
    return [(href.replace("&amp;", "&"), " ".join(re.sub(r"<[^>]+>", "", text).split()))
            for href, text in re.findall(r'<a [^>]*href="([^"]*)"[^>]*>(.*?)</a>', block.group(0), re.S)]


def test_without_links_nothing_is_rendered(client, pages) -> None:
    _, a, _, _ = pages
    assert _nav(client.get(f"/dashboards/{a}").text) == []


def test_links_stand_beside_the_title_and_carry_origin_and_day(client, pages) -> None:
    index, a, b, n = pages
    default = index.get_default_dashboard_id()
    index.set_dashboard_links(a, [b, default, "energie", "wetter"])
    links = _nav(client.get(f"/dashboards/{a}?date=2026-03-05").text)
    assert [href for href, _ in links] == [
        f"/dashboards/{b}?from_dashboard={a}&date=2026-03-05", f"/uebersicht?from_dashboard={a}&date=2026-03-05",
        f"/energiedashboard?from_dashboard={a}&date=2026-03-05", f"/wetterdashboard?from_dashboard={a}&date=2026-03-05"]
    assert links[0][1] == f"Ziel &lt;{n}&gt;"
    index.set_setting("wetterdashboard_enabled", "0")
    assert len(_nav(client.get(f"/dashboards/{a}").text)) == 3
    assert _stored(index, a)[-1] == "wetter"  # nur ausgeblendet


def test_overview_shows_the_links_of_the_default_dashboard(client, pages) -> None:
    index, _, b, _ = pages
    default = index.get_default_dashboard_id()
    index.set_dashboard_links(default, [b])
    assert _nav(client.get("/uebersicht").text)[0][0] == f"/dashboards/{b}?from_dashboard={default}"


@pytest.mark.parametrize("path", ["/dashboards/{b}", "/uebersicht", "/energiedashboard", "/wetterdashboard"])
def test_every_target_shows_the_way_back_for_one_step(client, pages, path) -> None:
    _, a, b, n = pages
    links = _nav(client.get(path.format(b=b) + f"?from_dashboard={a}&date=2026-03-05").text)
    assert links == [(f"/dashboards/{a}?date=2026-03-05", f"‹ Quelle {n}")]


def test_way_back_leads_to_energy_and_weather_and_is_not_listed_twice(client, pages) -> None:
    index, a, _, _ = pages
    index.set_dashboard_links(a, ["energie", "wetter"])
    links = _nav(client.get(f"/dashboards/{a}?from_dashboard=energie").text)
    assert links == [("/energiedashboard", "‹ Energiedashboard"), (f"/wetterdashboard?from_dashboard={a}", "Wetterdashboard")]


@pytest.mark.parametrize("origin", ["999999", "https://example.org", "²", "", "{a}"])
def test_invalid_origin_shows_no_way_back(client, pages, origin) -> None:
    _, a, _, _ = pages
    response = client.get(f"/dashboards/{a}", params={"from_dashboard": origin.format(a=a), "date": '"><script>'})
    assert response.status_code == 200 and _nav(response.text) == []


def test_way_back_survives_a_swap_of_the_energy_page(client, pages) -> None:
    """Nach dem Speichern der Rollen tauscht htmx die Ansicht aus; die Herkunft steht dann nur in der Adresse der Seite."""
    from starlette.requests import Request

    from app import dashboard_links

    index, a, _, _ = pages
    scope = {"type": "http", "method": "POST", "path": "/energiedashboard/setup", "query_string": b"",
             "headers": [(b"hx-current-url", f"http://x/energiedashboard?range=day&from_dashboard={a}".encode())]}
    assert dashboard_links.navigation(index, Request(scope), "energie")["back"]["path"] == f"/dashboards/{a}"


def test_route_saves_even_on_a_locked_dashboard_and_validates(client, pages) -> None:
    index, a, b, _ = pages
    index.set_dashboard_locked(a, True)
    assert client.post(f"/dashboards/{a}/links", json={"links": [b, "energie"]}).json() == {"ok": True, "links": [b, "energie"]}
    assert client.post(f"/dashboards/{a}/links", json={"links": ["fremd"]}).status_code == 422
    assert client.post("/dashboards/99999/links", json={"links": []}).status_code == 404


def test_editor_offers_all_other_dashboards_and_only_after_creation(client, pages) -> None:
    from app import dashboard_links

    index, a, b, _ = pages
    keys = [t["key"] for t in dashboard_links.editor_context(index, index.get_dashboard(a))["link_targets"]]
    assert a not in keys and {b, index.get_default_dashboard_id(), "energie", "wetter"} <= set(keys)
    section = client.get(f"/dashboards/{a}/edit").text.split('id="dash-links"')[1]
    # Hinweise starten je nach Breite eingeklappt: ohne „i“ in der Überschrift wäre der Text nicht erreichbar.
    assert re.search(r'class="hint-toggle".*?</h3>\s*<p class="settings-compact-hint" hidden>', section, re.S)
    assert 'id="dash-links"' not in client.get("/dashboards/new").text


def test_editor_keeps_a_switched_off_target_that_is_already_chosen(client, pages) -> None:
    from app import dashboard_links

    index, a, _, _ = pages
    index.set_dashboard_links(a, ["wetter"])
    index.set_setting("wetterdashboard_enabled", "0")
    targets = {t["key"]: t for t in dashboard_links.editor_context(index, index.get_dashboard(a))["link_targets"]}
    assert targets["wetter"]["off"] is True
    index.set_dashboard_links(a, [])
    assert "wetter" not in {t["key"] for t in dashboard_links.editor_context(index, index.get_dashboard(a))["link_targets"]}


# --- Skript: der Link folgt dem angezeigten Tag --------------------------------------------------------------------


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
def test_link_addresses_follow_the_shown_day(tmp_path: Path) -> None:
    script = (APP / "static/js/dashboard-links.js").read_text(encoding="utf-8")
    harness = tmp_path / "links.js"
    harness.write_text("""
const run = (search, stichtag) => {
  const handlers = {};
  const link = {href: '/dashboards/2?from_dashboard=1', getAttribute() { return this.href; }, setAttribute(k, v) { this.href = v; }};
  const window = {location: {search}, addEventListener: (n, f) => { handlers[n] = f; }};
  if (stichtag !== undefined) window.DashboardStichtag = stichtag;
  const document = {querySelectorAll: () => [link], addEventListener: (n, f) => { handlers[n] = f; }};
  new Function('window', 'document', SCRIPT)(window, document);
  return {window, link, fire: (n, e) => { handlers[n](e || {}); return link.href; }};
};
const eq = (a, b) => { if (a !== b) throw new Error(a + ' !== ' + b); };
// Ohne Zeitraum-Navigation gilt der Tag aus der Adresse.
eq(run('?date=2026-03-05').link.href, '/dashboards/2?from_dashboard=1&date=2026-03-05');
eq(run('?date=unsinn').link.href, '/dashboards/2?from_dashboard=1');
// Mit Navigation zählt der Stichtag (null = heute), auch gegen die Adresse.
const p = run('?date=2099-01-01', null);
eq(p.link.href, '/dashboards/2?from_dashboard=1');
p.window.DashboardStichtag = '2026-03-04';
eq(p.fire('dashboard-stichtag'), '/dashboards/2?from_dashboard=1&date=2026-03-04');
p.window.DashboardStichtag = null;
eq(p.fire('dashboard-stichtag'), '/dashboards/2?from_dashboard=1');
// Energiedashboard: der letzte Tag des gezeigten Zeitraums.
eq(p.fire('energie-window', {detail: {at: '2026-11-30'}}), '/dashboards/2?from_dashboard=1&date=2026-11-30');
eq(p.fire('energie-window', {detail: {at: null}}), '/dashboards/2?from_dashboard=1');
""".replace("SCRIPT", __import__("json").dumps(script)), encoding="utf-8")
    result = subprocess.run(["node", str(harness)], capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr
