"""Eigener Link an der Entität (ROADMAP 1.104, P1): Prüfung, Speichern, Knopf im Verlauf, Umzug und Wiederherstellung."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app import entity_link
from app.storage import backup, entity_migration, restore_selective as rs
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.query import _window

from _paths import APP_JS, PAGE_CSS, TEMPLATES

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "binary_sensor.eigener_link"
DAY = "/kameras?tag={start:YYYY-MM-DD}"
SPAN = "https://grafana.example:3000/d/x?from={start:ms}&to={end:ms}"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")

# (Adresse, Teil der Meldung)
BAD = [
    ("javascript:alert(1)", "beginnen"),
    ("JavaScript:alert(1)", "beginnen"),
    ("data:text/html,x", "beginnen"),
    ("//host/x", "beginnen"),
    ("/\\host/x", "nicht erlaubt"),
    ("/pfad\\x", "nicht erlaubt"),
    ("/\t/host", "nicht erlaubt"),
    ("https://a.example/\nx", "nicht erlaubt"),
    (" /pfad", "beginnen"),
    ("\u3000https://a.example", "beginnen"),
    ("kameras", "beginnen"),
    ("{name}://x", "beginnen"),
    ("https:/a.example", "beginnen"),
    ("https:///a.example", "Servernamen"),
    ("https://a b.example/", "Servernamen"),
    ("https://a.example:port/", "Servernamen"),
    ("https://{name}/x", "Server"),
    ("https://a.example{start:unix}/x", "Server"),
    ("https://{name}@a.example/x", "Server"),
    ("/x?{stop:unix}", "{stop:unix}"),
    ("/x?{start}", "{start}"),
    ("/x?a={", "Klammern"),
    ("/x?a=}", "Klammern"),
    ("/x?{{name}}", "Klammern"),
]
GOOD = [
    DAY, SPAN, "/", "/{entity_id}/{name}", "HTTPS://a.example", "http://homeassistant.local:8123/x", "http://[::1]:3000/x",
    "https://a.example?x={start:unix}", "https://müller.example/x", "/x?" + "&".join(entity_link.TOKENS),
]


# ---- Prüfung auf dem Server --------------------------------------------------------------------------


@pytest.mark.parametrize(("url", "message"), BAD)
def test_unsafe_or_broken_addresses_are_rejected_with_a_reason(url, message) -> None:
    with pytest.raises(entity_link.InvalidLinkError) as error:
        entity_link.check_url(url)
    assert message in str(error.value)
    # Dasselbe beim Ausliefern: ein Wert, der an der Prüfung vorbei in die Datenbank kam, ergibt keinen Knopf.
    assert entity_link.page({"link_label": "x", "link_url": url}) is None


@pytest.mark.parametrize("url", GOOD)
def test_allowed_addresses(url) -> None:
    entity_link.check_url(url)
    assert entity_link.page({"link_label": "x", "link_url": url}) == {"label": "x", "url": url}


def test_length_limits() -> None:
    entity_link.check_url("/" + "a" * (entity_link.MAX_URL_LENGTH - 1))
    with pytest.raises(entity_link.InvalidLinkError):
        entity_link.check_url("/" + "a" * entity_link.MAX_URL_LENGTH)


def test_the_button_text_has_a_default_and_an_empty_address_gives_no_button() -> None:
    assert entity_link.page({"link_label": None, "link_url": DAY}) == {"label": "Link öffnen", "url": DAY}
    assert entity_link.page({"link_label": "x", "link_url": None}) is None


# ---- Speichern und Seiten ----------------------------------------------------------------------------


@pytest.fixture()
def entity(client):
    from app.main import index

    index.get_or_create_entity(ENTITY, "binary_sensor", None, None)
    yield index
    index.set_config(ENTITY, link_label="", link_url="", custom_name="")


def _save(client, **data):
    return client.post(f"/entities/{ENTITY}/config", data=data)


def _own_link(html: str):
    return json.loads(re.search(r"const OWN_LINK = (.*);", html).group(1))


def test_saving_and_clearing_the_link(client, entity) -> None:
    assert _save(client, link_label="  Aufnahmen  ansehen ").status_code == 200
    response = _save(client, link_url=DAY + "  ")
    assert response.status_code == 200 and "✓ Gespeichert" in response.text
    row = entity.get_entity(ENTITY)
    assert (row["link_label"], row["link_url"]) == ("Aufnahmen ansehen", DAY)
    for query in ("", "?popup=1"):
        html = client.get(f"/entities/{ENTITY}{query}").text
        assert _own_link(html) == {"label": "Aufnahmen ansehen", "url": DAY}
        assert 'class="btn own-link"' in html
    # Andere Felder lassen den Link stehen.
    _save(client, custom_name="Keller")
    assert entity.get_entity(ENTITY)["link_url"] == DAY
    assert _save(client, link_url="   ").status_code == 200
    assert entity.get_entity(ENTITY)["link_url"] is None
    html = client.get(f"/entities/{ENTITY}").text
    assert _own_link(html) is None and 'class="btn own-link"' not in html


def test_a_rejected_address_keeps_the_stored_one(client, entity) -> None:
    _save(client, link_url=DAY)
    for url, message in BAD:
        response = _save(client, link_url=url)
        assert response.status_code == 400, url
        assert message in response.json()["detail"], url
    assert _save(client, link_label="x" * 41).status_code == 400
    assert entity.get_entity(ENTITY)["link_url"] == DAY


def test_html_in_the_label_stays_text(client, entity) -> None:
    label = "<img src=x onerror=a()>\"'"
    _save(client, link_label=label, link_url="/x?</script>")
    for page in (f"/entities/{ENTITY}", f"/entities/{ENTITY}/config"):
        html = client.get(page).text
        assert "<img src=x" not in html and "&lt;img src=x" in html
        assert "?</script>" not in html


def test_a_bad_address_in_the_database_is_never_delivered(client, entity) -> None:
    entity.set_config(ENTITY, link_url="javascript:alert(1)")
    html = client.get(f"/entities/{ENTITY}").text
    assert _own_link(html) is None and "javascript:alert" not in html
    # In der Konfiguration bleibt der Wert sichtbar, damit man ihn berichtigen kann.
    assert 'value="javascript:alert(1)"' in client.get(f"/entities/{ENTITY}/config").text


def test_the_config_section_offers_every_placeholder(client, entity) -> None:
    html = client.get(f"/entities/{ENTITY}/config").text
    section = html.split('id="cfg-link"')[1].split("</section>")[0]
    assert 'href="#cfg-link"' in html
    for token in entity_link.TOKENS:
        assert f'data-token="{token}"' in section
    assert f'data-entity="{ENTITY}"' in section
    assert "js/entity-link.js" in html


# ---- Adresse und Sichtbarkeit im Browser ---------------------------------------------------------------

_JS = r"""
const vm = require('vm'), fs = require('fs');
const [files, cases, frames, tz] = JSON.parse(fs.readFileSync(0, 'utf8'));
// Rahmen von außen nach innen: 'ha' (Home Assistant), 'app' (Seite von Zeitarchiv), 'fremd' (anderer Ursprung).
let parent = null;
for (const kind of frames) {
  const w = {document: {documentElement: {dataset: {tz}}, querySelector: (s) => s === 'home-assistant' && kind === 'ha' ? {} : null}};
  if (kind === 'fremd') Object.defineProperty(w, 'document', {get() { throw new Error('cross-origin'); }});
  w.parent = parent || w;
  w.top = parent ? parent.top : w;
  parent = w;
}
const ctx = parent;
Object.assign(ctx, {console, URL, Intl, location: {href: 'http://ha.local:8123/api/hassio_ingress/abc/entities/a', origin: 'http://ha.local:8123'}});
ctx.window = ctx; ctx.globalThis = ctx;
vm.createContext(ctx);
for (const f of files) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx);
console.log(JSON.stringify(cases.map(([url, period, who]) => ctx.EntityLink.build(url, period, who))));
"""
WHO = {"entityId": ENTITY, "name": "Tür & Töpfe/50 %"}


def _build(cases: list, frames=("ha", "app"), tz: str = "Europe/Berlin", who: dict = WHO) -> list:
    files = [str(APP_JS / "server-time.js"), str(APP_JS / "entity-link.js")]
    run = subprocess.run(
        ["node", "-e", _JS], input=json.dumps([files, [[*case, who] for case in cases], frames, tz]),
        capture_output=True, text=True, timeout=30,
    )
    assert run.returncode == 0, run.stderr[-1500:]
    return json.loads(run.stdout)


def _hrefs(cases: list, **kwargs) -> list[str | None]:
    return [link and link["href"] for link in _build(cases, **kwargs)]


def _period(range_key: str, now: datetime, offset: int = 0, continuous: bool = False) -> dict:
    """Wie die Seite sie aus der Antwort des Servers bildet: Ende ist period_end, nicht das bei „jetzt“ gekappte Fenster."""
    start, _capped, natural_end = _window(range_key, now, offset, continuous)
    return {"range": range_key, "continuous": continuous, "start": start.timestamp(), "end": natural_end.timestamp()}


NOW = datetime(2026, 12, 27, 14, 30, tzinfo=TZ)
ISO = "/x?a={start:YYYY-MM-DD}&b={end:YYYY-MM-DD}"
UNIX = "/x?a={start:unix}&b={end:unix}"


@needs_node
def test_the_placeholder_list_is_the_same_on_both_sides() -> None:
    source = (APP_JS / "entity-link.js").read_text(encoding="utf-8")
    assert set(re.findall(r"^\s+'(\{[^']+\})':", source, re.M)) == set(entity_link.TOKENS)


@needs_node
def test_the_address_of_running_and_past_periods() -> None:
    assert _hrefs([
        [ISO, _period("day", NOW)],
        [ISO, _period("day", NOW, -13)],
        [ISO, _period("week", NOW)],
        [ISO, _period("month", NOW)],
        [ISO, _period("month", NOW, -10)],
        [ISO, _period("year", NOW, -1)],
        [ISO, _period("decade", NOW)],
    ]) == [
        "/x?a=2026-12-27&b=2026-12-28", "/x?a=2026-12-14&b=2026-12-15", "/x?a=2026-12-21&b=2026-12-28",
        "/x?a=2026-12-01&b=2027-01-01", "/x?a=2026-02-01&b=2026-03-01", "/x?a=2025-01-01&b=2026-01-01",
        "/x?a=2020-01-01&b=2030-01-01",
    ]


@needs_node
@pytest.mark.parametrize(("day", "hours"), [((2026, 3, 29), 23), ((2026, 10, 25), 25)])
def test_the_clock_change_makes_the_day_shorter_or_longer(day, hours) -> None:
    now = datetime(*day, 12, tzinfo=TZ)
    start = int(datetime(*day, tzinfo=TZ).timestamp())
    iso, unix, ms = _hrefs([
        [ISO, _period("day", now)], [UNIX, _period("day", now)], ["/x?a={start:ms}&b={end:ms}", _period("day", now)],
    ])
    assert iso == f"/x?a={day[0]}-{day[1]:02}-{day[2]}&b={day[0]}-{day[1]:02}-{day[2] + 1}"
    assert unix == f"/x?a={start}&b={start + hours * 3600}"
    assert ms == f"/x?a={start}000&b={start + hours * 3600}000"


@needs_node
def test_an_end_date_covers_the_whole_window_when_it_ends_within_a_day() -> None:
    """Stunde und „Rollierend“ enden mitten am Tag. Ende ist ausschließlich gemeint, also der folgende Tag."""
    assert _hrefs([[ISO, _period("hour", NOW)], [ISO, _period("week", NOW, 0, True)]]) == [
        "/x?a=2026-12-27&b=2026-12-28", "/x?a=2026-12-20&b=2026-12-28",
    ]


# Aufbau wie im Medienbrowser von Home Assistant für Reolink: Teile sind schon kodiert, Monat und Tag ohne führende Null.
MEDIA = ("/media-browser/browser/app%2Cmedia-source%3A%2F%2Freolink/playlist%2Cmedia-source%3A%2F%2Freolink%2FDAY"
         "|DEMOENTRY|4|main|{start:YYYY}|{start:M}|{start:D}")


@needs_node
@pytest.mark.parametrize("server", ["", "https://ha.example.org"])
def test_year_month_and_day_without_leading_zero_leave_the_rest_untouched(server) -> None:
    entity_link.check_url(server + MEDIA)
    fixed = server + MEDIA.split("{")[0]
    assert _hrefs([
        [server + MEDIA, _period("day", datetime(2026, 9, 5, 12, tzinfo=TZ))],
        # Kurz nach Mitternacht in Berlin ist es in UTC noch der Vortag.
        [server + MEDIA, _period("day", datetime(2027, 1, 1, 0, 30, tzinfo=TZ))],
        [server + MEDIA, _period("month", NOW)],
    ]) == [fixed + "2026|9|5", fixed + "2027|1|1", None]


@needs_node
def test_names_are_encoded() -> None:
    assert _hrefs([["/x/{name}?e={entity_id}", None]]) == [
        f"/x/T%C3%BCr%20%26%20T%C3%B6pfe%2F50%20%25?e={ENTITY}"]
    # Auch ein Name mit Platzhalter darin wird nicht noch einmal ersetzt.
    assert _hrefs([["/x/{name}", None]], who={"entityId": ENTITY, "name": "{start:unix}"}) == ["/x/%7Bstart%3Aunix%7D"]


@needs_node
def test_longer_and_rolling_periods_need_an_end_in_the_address() -> None:
    fixed = [_period(r, NOW) for r in ("hour", "day", "week", "month", "year", "decade")]
    rolling = [_period(r, NOW, 0, True) for r in ("day", "month")]
    assert [bool(x) for x in _build([[DAY, p] for p in fixed + rolling])] == [True, True] + [False] * 6
    assert all(_build([[url, p] for url in (ISO, "/ohne/zeit/{entity_id}") for p in fixed + rolling]))
    # Solange kein Zeitraum geladen ist, gibt es nur Adressen ohne Zeit.
    assert [bool(x) for x in _build([[DAY, None], [ISO, None], ["/ohne", None]])] == [False, False, True]


@needs_node
def test_paths_only_inside_home_assistant() -> None:
    cases = [["/kameras", None], ["https://a.example/x", None]]
    inside = {"href": "/kameras", "external": False, "target": "_top", "rel": None}
    outside = {"href": "https://a.example/x", "external": True, "target": "_blank", "rel": "noopener noreferrer"}
    assert _build(cases, ("ha", "app")) == [inside, outside]
    assert _build(cases, ("ha", "app", "app")) == [inside, outside]  # Kachel-Popup
    assert _build(cases, ("app",)) == [None, outside]
    assert _build(cases, ("app", "app")) == [None, outside]  # Popup im Direktzugriff
    assert _build(cases, ("fremd", "app")) == [None, outside]  # Direktzugriff in einer Webseiten-Karte


@needs_node
def test_the_browser_never_builds_another_kind_of_address() -> None:
    assert _hrefs([[url, _period("day", NOW)] for url, _ in BAD]) == [None] * len(BAD)
    assert all(_hrefs([[url, _period("day", NOW)] for url in GOOD]))
    # Ein leerer Wert darf aus „/{name}/host“ kein „//host“ machen.
    assert _hrefs([["/{name}/host.example", None]], who={"entityId": ENTITY, "name": ""}) == [None]


@needs_node
def test_the_page_passes_the_loaded_calendar_period() -> None:
    source = (APP_JS / "pages" / "entity_detail.js").read_text(encoding="utf-8")
    assert "this.linkPeriod = {range: this.range, continuous: this.continuous, start: this.windowStart, end: this.periodEnd, offset: this.offset};" in source
    template = (TEMPLATES / "entity_detail.html").read_text(encoding="utf-8")
    assert template.index("js/entity-link.js") < template.index("js/pages/entity_detail.js")
    link = re.search(r'<a class="btn own-link".*?</a>', template, re.S).group(0)
    for part in (':href="ownLink?.href"', ':target="ownLink?.target"', ':rel="ownLink?.rel"', "EntityLink.jump($event, ownLink, returnUrl())"):
        assert part in link
    css = (PAGE_CSS / "entity_detail.css").read_text(encoding="utf-8")
    assert ".own-link{" in css and "max-width:100%" in css.split(".own-link{")[1].split("}")[0]


# ---- Datenbank, Umzug, Wiederherstellung ---------------------------------------------------------------


def test_an_old_database_gets_the_columns(tmp_path: Path) -> None:
    path = tmp_path / "index.sqlite"
    index = Index(path)
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "W")
    index.close()
    conn = sqlite3.connect(path)
    for column in ("link_label", "link_url"):
        conn.execute(f"ALTER TABLE entities DROP COLUMN {column}")
    conn.commit()
    conn.close()
    index = Index(path)
    try:
        assert index.get_entity("sensor.a")["link_url"] is None
        index.set_config("sensor.a", link_label="A", link_url="/a")
        assert index.get_entity("sensor.a")["link_label"] == "A"
    finally:
        index.close()


def _values(root: Path, index: Index, entity_id: str, day: int) -> None:
    index.get_or_create_entity(entity_id, "sensor", "measurement", "W")
    folder = root / "archive" / entity_id
    folder.mkdir(parents=True)
    ts = datetime(2020, 1, day, 12, tzinfo=TZ).timestamp()
    pq.write_table(pa.table({"ts": [ts], "value": [1.0]}), folder / "2020-01.parquet")
    index.record_write(entity_id, ts, 1.0)


@pytest.mark.parametrize(("post_action", "own", "expected"), [
    ("delete", None, ("Alt", "/alt")),
    ("clear", None, ("Alt", "/alt")),
    ("delete", "/neu", (None, "/neu")),  # ein eigener Link des Ziels bleibt
    ("keep", None, (None, None)),  # wie bei den Kacheln: die Quelle bleibt in Benutzung
])
def test_the_link_moves_with_the_entity(tmp_path: Path, post_action, own, expected) -> None:
    index = Index(tmp_path / "index.sqlite")
    try:
        _values(tmp_path, index, "sensor.alt", 1)
        _values(tmp_path, index, "sensor.neu", 2)
        index.set_config("sensor.alt", link_label="Alt", link_url="/alt")
        if own:
            index.set_config("sensor.neu", link_url=own)
        entity_migration.execute_migration(tmp_path, index, "sensor.alt", "sensor.neu", TZ, post_action=post_action)
        row = index.get_entity("sensor.neu")
        assert (row["link_label"], row["link_url"]) == expected
    finally:
        index.close()


@pytest.fixture()
def live(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    _values(tmp_path, index, "sensor.a", 1)
    yield tmp_path, index
    index.close()


def _backup(root: Path) -> Path:
    dest = root / "backups" / "b.zip"
    backup.create_backup(root, dest, consistent_sqlite=True)
    return dest


def test_selective_restore_takes_the_link_back_and_can_be_undone(live) -> None:
    root, index = live
    index.set_config("sensor.a", link_label="Alt", link_url="/alt")
    zip_path = _backup(root)
    index.set_config("sensor.a", link_label="Neu", link_url="/neu")
    with rs.BackupSource(zip_path) as source:
        overview = rs.load_settings_overview(source, index, root)
        lines = overview["entities"][0]["groups"]["disp"]["lines"]
        assert lines == ["Beschriftung des Links: Neu → Alt", "Adresse des Links: /neu → /alt"]
        plan = rs.make_plan(overview, {"e:sensor.a|disp"}, {})
        result = rs.apply_settings(root, index, source, overview, plan, source_label="b")
    assert index.get_entity("sensor.a")["link_url"] == "/alt"
    rs.undo(root, index, StorageCoordinator(), result["rollback"], TZ)
    assert index.get_entity("sensor.a")["link_url"] == "/neu"


def test_selective_restore_leaves_a_bad_address_in_the_backup(live) -> None:
    root, index = live
    index.set_config("sensor.a", link_label="Alt", link_url="javascript:alert(1)", decimals="1")
    zip_path = _backup(root)
    index.set_config("sensor.a", link_label="Neu", link_url="/neu", decimals="2")
    with rs.BackupSource(zip_path) as source:
        overview = rs.load_settings_overview(source, index, root)
        assert "javascript" not in json.dumps(overview["entities"])
        plan = rs.make_plan(overview, {"e:sensor.a|disp"}, {})
        rs.apply_settings(root, index, source, overview, plan, source_label="b")
    row = index.get_entity("sensor.a")
    assert (row["link_label"], row["link_url"], row["decimals"]) == ("Alt", "/neu", "1")
    # Auch eine Entität, die lokal fehlt und als Ganzes zurückkommt, bringt die Adresse nicht mit.
    index.delete_entity("sensor.a")
    shutil.rmtree(root / "archive" / "sensor.a")
    with rs.BackupSource(zip_path) as source:
        rs.restore_entities(root, index, StorageCoordinator(), source, ["sensor.a"], TZ, source_label="b")
    row = index.get_entity("sensor.a")
    assert (row["link_label"], row["link_url"]) == ("Alt", None)
