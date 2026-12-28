"""Chart-Zeiträume „12 h“ und „3 Tage“ (Roadmap 1.100, Paket 1.9): immer rollierend, nur in Charts, nie als fester Zeitraum."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import HTTPException

from app.chart_period import entity_start_period, period_anchor_or_400, stichtag_window
from app.storage import hotbuffer, query, rollup
from app.storage.index import Index

from _paths import APP, APP_JS
from test_period_jump import NOW as PAGE_NOW, _play, _reply, _series

TZ = ZoneInfo("Europe/Berlin")
UTC = ZoneInfo("UTC")
KEYS = ("12h", "3d")
EDITOR = (APP / "static/js/pages/chart_editor.js").read_text(encoding="utf-8")
TILE = (APP / "static/js/chart-tile-render.js").read_text(encoding="utf-8")
NOW = datetime(2026, 12, 27, 14, 37, 20, tzinfo=TZ)
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")


def _window(key: str, now: datetime = NOW, offset: int = 0, continuous: bool = False) -> tuple[datetime, datetime, datetime]:
    return query._window(key, now, offset, continuous)  # noqa: SLF001


def _node(code: str, tz: str = "Europe/Berlin"):
    env = {**os.environ, "TZ": tz}
    return json.loads(subprocess.run(["node", "-e", code], check=True, capture_output=True, text=True, env=env).stdout)


# ---- Fenster ---------------------------------------------------------------------------------------------------------

def test_both_windows_end_now_whatever_the_rolling_switch_says() -> None:
    for continuous in (False, True):
        assert _window("12h", continuous=continuous) == (datetime(2026, 12, 27, 2, 37, 20, tzinfo=TZ), NOW, NOW)
        assert _window("3d", continuous=continuous) == (datetime(2026, 12, 24, 14, 37, 20, tzinfo=TZ), NOW, NOW)


def test_the_future_is_out_of_reach_and_the_past_ends_somewhere() -> None:
    for key in KEYS:
        assert _window(key, offset=2) == _window(key)
        with pytest.raises(query.InvalidPeriodError):
            _window(key, offset=-1_000_000)


@pytest.mark.parametrize("now", [
    NOW,
    datetime(2026, 3, 29, 9, 15, tzinfo=TZ),  # Morgen nach der Umstellung auf Sommerzeit
    datetime(2026, 10, 25, 9, 15, tzinfo=TZ),  # auf Winterzeit
    datetime(2026, 10, 25, 2, 30, fold=1, tzinfo=TZ),  # die zweite 02:30
])
def test_the_arrows_step_by_whole_windows_without_a_gap(now) -> None:
    for key in KEYS:
        windows = [_window(key, now, offset) for offset in range(0, -12, -1)]
        for newer, older in zip(windows, windows[1:]):
            assert older[1].timestamp() == newer[0].timestamp(), key


def test_twelve_hours_are_twelve_hours_across_the_clock_change() -> None:
    for now in (datetime(2026, 3, 29, 9, 15, tzinfo=TZ), datetime(2026, 10, 25, 9, 15, tzinfo=TZ)):
        for offset in range(0, -4, -1):
            start, end, _ = _window("12h", now, offset)
            assert end.timestamp() - start.timestamp() == 12 * 3600
    assert _window("12h", datetime(2026, 3, 29, 9, 15, tzinfo=TZ))[0] == datetime(2026, 3, 28, 20, 15, tzinfo=TZ)


def test_three_days_keep_the_time_of_day_across_the_clock_change() -> None:
    """Wie „Woche“ rollierend: dieselbe Uhrzeit drei Kalendertage vorher, also 71 oder 73 Stunden."""
    for now, hours in ((datetime(2026, 3, 30, 9, 15, tzinfo=TZ), 71), (datetime(2026, 10, 26, 9, 15, tzinfo=TZ), 73)):
        start, end, _ = _window("3d", now)
        assert (start.hour, start.minute, (end.date() - start.date()).days) == (9, 15, 3)
        assert end.timestamp() - start.timestamp() == hours * 3600


def test_a_dashboard_day_ends_the_window_at_its_midnight() -> None:
    midnight = datetime(2026, 11, 11, tzinfo=TZ)
    for key in KEYS:
        assert stichtag_window(key, False, date(2026, 11, 10), NOW) == (midnight, 0)
        assert stichtag_window(key, False, NOW.date(), NOW) == (NOW, 0)


# ---- Vergleich -------------------------------------------------------------------------------------------------------

@pytest.fixture()
def store(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")

    class Store:
        def add(self, entity_id: str, rows: list[tuple[float, float]], state_class: str = "measurement", month: tuple | None = None):
            index.get_or_create_entity(entity_id, "sensor", state_class, "kWh" if state_class != "measurement" else "W")
            for ts, value in rows:
                if month is None:
                    hotbuffer.append(tmp_path, entity_id, ts, value, TZ)
                index.record_write(entity_id, ts)
            if month is not None:
                table = pa.table({"ts": [r[0] for r in rows], "value": [r[1] for r in rows]})
                folder = tmp_path / "archive" / entity_id
                folder.mkdir(parents=True, exist_ok=True)
                pq.write_table(table, folder / f"{month[0]}-{month[1]:02d}.parquet")
                kind = "counter" if state_class == "total_increasing" else "standard"
                rollup.append_completed_month(tmp_path, entity_id, kind, table, *month, TZ)

        def ask(self, entity_id: str, key: str, now: datetime = NOW, **options) -> dict:
            return query.query_series(tmp_path, index, entity_id, key, TZ, now, **options)

        def cut(self, entity_id: str, key: str):
            return query.query_compare_cut(tmp_path, index, entity_id, key, TZ, NOW, offset=0, continuous=False, year_over_year=False)

    yield Store()
    index.close()


def test_the_previous_year_compares_the_same_length(store) -> None:
    for key in KEYS:
        now = store.ask("sensor.keiner", key)
        year = store.ask("sensor.keiner", key, year_over_year=True, full_period=True)
        assert year["window_end"] == datetime(2025, 12, 27, 14, 37, 20, tzinfo=TZ).timestamp()
        assert year["window_end"] - year["window_start"] == now["window_end"] - now["window_start"]


def test_the_previous_year_of_a_leap_day_is_not_an_empty_window(store) -> None:
    """28.02. 20 Uhr bis 29.02. 8 Uhr: Beide Grenzen für sich verschoben, läge das Ende vor dem Anfang."""
    store.add("sensor.a", [(datetime(2027, 2, 27, 21, tzinfo=TZ).timestamp(), 1.0)])
    for entity_id in ("sensor.a", "sensor.keiner"):
        for key, length in (("12h", 12), ("3d", 72)):
            got = store.ask(entity_id, key, datetime(2028, 2, 29, 8, tzinfo=TZ), year_over_year=True)
            assert got["window_end"] == datetime(2027, 2, 28, 8, tzinfo=TZ).timestamp()
            assert got["window_end"] - got["window_start"] == length * 3600


def test_there_is_no_cut_sum_for_a_window_that_is_always_complete(store) -> None:
    store.add("sensor.a", [(NOW.timestamp() - 60, 1.0)])
    assert [store.cut("sensor.a", key) for key in KEYS] == [None, None]


# ---- Auflösung -------------------------------------------------------------------------------------------------------

def _steps(result: dict) -> set[int]:
    stamps = [p["ts"] for p in result["points"] if not p.get("held")]
    return {int(b - a) for a, b in zip(stamps, stamps[1:])}


def test_twelve_hours_show_five_minutes_as_line_and_hours_as_bars(store) -> None:
    start = NOW.timestamp() - 13 * 3600
    store.add("sensor.a", [(start + i * 300, float(i)) for i in range(13 * 12)])
    line, bar = store.ask("sensor.a", "12h"), store.ask("sensor.a", "12h", chart_type="bar")
    assert _steps(line) == {300} and 144 <= len(line["points"]) <= 146
    assert _steps(bar) == {3600} and len(bar["points"]) == 13  # erste und letzte Stunde angeschnitten


def test_three_days_show_hours_for_every_kind(store) -> None:
    start = NOW.timestamp() - 80 * 3600
    store.add("sensor.a", [(start + i * 900, float(i)) for i in range(80 * 4)])
    store.add("sensor.z", [(start + i * 900, float(i)) for i in range(80 * 4)], "total_increasing")
    for entity_id in ("sensor.a", "sensor.z"):
        for chart_type in ("line", "bar"):
            got = store.ask(entity_id, "3d", chart_type=chart_type)
            assert _steps(got) == {3600} and len(got["points"]) in (73, 74), (entity_id, chart_type)
    # Vier Meldungen je Stunde, jede um 1 höher: das ganze Fenster zählt, auch die angeschnittene erste Stunde.
    total = sum(p["value"] for p in store.ask("sensor.z", "3d")["points"])
    assert total == pytest.approx(72 * 4, abs=1)


def test_the_last_archived_month_and_the_running_one_join_without_a_gap(store) -> None:
    """Ein Zähler ohne gespeicherte Stundenwerte: der abgeschlossene Teil kommt aus den Rohwerten."""
    now = datetime(2026, 12, 2, 10, 30, tzinfo=TZ)
    first = datetime(2026, 11, 20, tzinfo=TZ).timestamp()
    turn = datetime(2026, 12, 1, tzinfo=TZ).timestamp()
    rows = [(first + i * 600, i / 6) for i in range(int((now.timestamp() - first) // 600))]
    for entity_id, state_class in (("sensor.z", "total_increasing"), ("sensor.a", "measurement")):
        store.add(entity_id, [r for r in rows if r[0] < turn], state_class, month=(2026, 11))
        store.add(entity_id, [r for r in rows if r[0] >= turn], state_class)
        for offset in (0, -1):
            got = store.ask(entity_id, "3d", now, offset=offset)
            stamps = [p["ts"] for p in got["points"]]
            assert len(set(stamps)) == len(stamps) and _steps(got) == {3600}, (entity_id, offset)
            if state_class == "total_increasing":
                assert sum(p["value"] for p in got["points"]) == pytest.approx(72, abs=0.4)


def test_raw_values_and_single_changes_are_available(store) -> None:
    for key in KEYS:
        assert key in query.STATE_TIMELINE_RANGES
        assert key in query.STATE_SHARE_LEVEL


# ---- Nur für Charts, nicht als fester Zeitraum -----------------------------------------------------------------------

def test_tables_and_the_entity_page_do_not_know_them() -> None:
    assert not set(KEYS) & set(query.RANGE_KEYS)
    assert entity_start_period("12h", "2026-12-20", 0, NOW) == (None, 0, None)


def test_a_fixed_period_is_refused(client) -> None:
    assert period_anchor_or_400("2026-12-01", "day") == "2026-12-01"
    for key in KEYS:
        assert period_anchor_or_400(None, key) is None
        with pytest.raises(HTTPException) as error:
            period_anchor_or_400("2026-12-01", key)
        assert error.value.status_code == 400
        body = {"name": f"Kurz {key}", "entity_ids": ["sensor.a"], "range_key": key}
        assert client.post("/charts", json={**body, "period_anchor": "2026-12-01"}).status_code == 400
        saved = client.post("/charts", json=body)
        assert saved.status_code == 200
        chart = f"/charts/{saved.json()['id']}"
        assert client.post(chart, json={**body, "period_anchor": "2026-12-01"}).status_code == 400
        assert client.get(chart).status_code == 200


def test_the_query_route_takes_them_and_a_table_does_not(client) -> None:
    for key, seconds in (("12h", 12 * 3600), ("3d", 3 * 86400)):
        got = client.get("/api/query-multi", params={"entity_ids": "sensor.a", "range": key, "offset": -1}).json()
        assert abs(got["window_end"] - got["window_start"] - seconds) <= 3600
        table = {"name": "T", "columns": [{"label": "x", "range_key": key}], "rows": [{"label": "a", "row_type": "entity", "entity_ids": ["sensor.a"]}]}
        assert client.post("/tables", json=table).status_code == 400
        table["columns"][0]["range_key"] = "day"
        assert client.post("/tables", json={**table, "name": f"T {key}"}).status_code == 200


# ---- Server gegen JavaScript -----------------------------------------------------------------------------------------

def _js_table(source: str, name: str) -> dict:
    """Objekt oder Liste einer const-Zuweisung in der Skriptdatei, mit t() als Durchreiche und Funktionen als true."""
    body = re.search(rf"const {name} = ([\[{{].*?[\]}}]);", source, re.S).group(1)
    body = re.sub(r"\(\) => bucketFns\.\w+\(\d*\)", "true", body)
    return _node(f"const t = s => s; const HOUR = 3600, DAY = 86400; console.log(JSON.stringify({body}));")


@needs_node
def test_every_chart_range_is_known_everywhere() -> None:
    """Ein neuer Zeitraum hängt an vielen Tabellen; fehlt er in einer, zeichnet das Chart leise falsch oder gar nicht."""
    from app.main import _CHART_RANGE_OPTIONS

    ranges = {key for key, _label in _CHART_RANGE_OPTIONS}
    assert ranges >= set(KEYS)
    js = {name: (APP_JS / f"{name}.js").read_text(encoding="utf-8") for name in ("period-jump", "state-entities", "period-navigation")}
    for name, source in (("Editor", EDITOR), ("Kachel", TILE)):
        assert set(_js_table(source, "RESOLUTION_SECONDS")) == ranges, name
    assert set(_js_table(EDITOR, "RESOLUTION_LABELS")) == ranges
    assert {key: set(steps) for key, steps in _js_table(EDITOR, "RESOLUTION_LABELS").items()} \
        == {key: set(steps) for key, steps in _js_table(EDITOR, "RESOLUTION_SECONDS").items()}
    assert set(_js_table(js["period-jump"], "BAR_SECONDS")) >= ranges
    assert set(_js_table(js["state-entities"], "RANGE_BUCKETS")) == ranges
    assert _js_table(js["period-navigation"], "ROLLING_RANGES") == list(query.ROLLING_RANGE_KEYS)
    for function in ("formatPeriodLabel", "formatPeriodForFilename"):
        body = EDITOR.split(f"function {function}(")[1].split("\n    }\n")[0]
        assert set(re.findall(r"case '(\w+)':", body)) == ranges, function
    for function in ("previousPeriodLabel",):
        body = EDITOR.split(f"function {function}(")[1].split("\n    }\n")[0]
        assert set(re.findall(r"'?(\w+)'?: t\(", body)) == ranges, function
    offsets = js["period-navigation"].split("function offsetForRange(")[1].split("\n  }\n")[0]
    assert set(re.findall(r"case '(\w+)':", offsets)) == ranges


@needs_node
def test_the_bar_width_is_the_one_of_the_server() -> None:
    seconds = {"stunde": 3600, "tag": 86400, "monat": 30 * 86400, "jahr": 365 * 86400}
    bars = _js_table((APP_JS / "period-jump.js").read_text(encoding="utf-8"), "BAR_SECONDS")
    for key, level in query.BAR_RESOLUTION.items():
        assert bars[key] == seconds[level], key


@needs_node
def test_the_compare_year_ranges_agree() -> None:
    from app.card_routes import COMPARE_YEAR_RANGES

    assert _js_table(EDITOR, "COMPARE_YEAR_RANGES") == _js_table(TILE, "COMPARE_YEAR_RANGES") == list(COMPARE_YEAR_RANGES)
    assert set(KEYS) <= set(COMPARE_YEAR_RANGES)


@needs_node
@pytest.mark.parametrize("browser", ["Europe/Berlin", "Pacific/Honolulu", "Asia/Kolkata"])
@pytest.mark.parametrize("now", [NOW, datetime(2026, 3, 30, 1, 10, tzinfo=TZ), datetime(2026, 10, 26, 1, 10, tzinfo=TZ)])
def test_the_browser_finds_the_window_that_holds_a_moment(now, browser) -> None:
    """Beim Wechsel des Zeitraums und beim Sprung im Kalender: der Versatz des Browsers trifft das Fenster des Servers."""
    moments = [now - timedelta(minutes=25 + 217 * i) for i in range(60)]
    code = (
        "global.window = global; global.document = {documentElement: {dataset: {tz: 'Europe/Berlin'}}};"
        f"{(APP_JS / 'server-time.js').read_text(encoding='utf-8')}\n"
        f"const p = require({json.dumps(str(APP_JS / 'period-navigation.js'))});"
        f"const at = {json.dumps([m.timestamp() * 1000 for m in moments])};"
        f"console.log(JSON.stringify(['12h', '3d'].map(r => at.map(ms => p.offsetForRange(r, ms, {now.timestamp() * 1000})))));"
    )
    for key, offsets in zip(KEYS, _node(code, browser)):
        for moment, offset in zip(moments, offsets):
            start, end, _ = _window(key, now, offset)
            assert start.timestamp() <= moment.timestamp() <= end.timestamp(), (key, moment, offset)


@needs_node
def test_now_and_the_future_are_the_running_window() -> None:
    script = json.dumps(str(APP_JS / "period-navigation.js"))
    now = int(NOW.timestamp() * 1000)
    code = f"const p = require({script}); console.log(JSON.stringify(['12h', '3d'].flatMap(r => [0, 9e8].map(d => p.offsetForRange(r, {now} + d, {now})))));"
    assert _node(code) == [0, 0, 0, 0]


@needs_node
def test_the_axis_of_three_days_names_the_day_at_midnight() -> None:
    """Sonst stünde dort dreimal 00:00 und 12:00 ohne jeden Tag. Beide Zeichner haben denselben Formatierer."""
    stamps = [datetime(2026, 12, 26, h, tzinfo=TZ).timestamp() for h in (0, 12)]
    tile = re.search(r"  function fmtAxis\(.*?\n  }\n", TILE, re.S).group(0)
    editor = re.search(r"          const fmt = ts => \{\n.*?\n          };\n", EDITOR, re.S).group(0)
    code = ("global.window = global; global.document = {documentElement: {dataset: {tz: 'Europe/Berlin'}}}; const LOCALE = 'de-DE';"
            f"{(APP_JS / 'server-time.js').read_text(encoding='utf-8')}\n{tile}"
            f"const page = function (range, stamps) {{ this.range = range;\n{editor} return stamps.map(fmt); }};"
            f"const at = {json.dumps(stamps)}; console.log(JSON.stringify(['12h', '3d'].map(r => [at.map(ts => fmtAxis(r, ts)), page.call({{}}, r, at)])));")
    assert _node(code, "Asia/Tokyo") == [[["00:00", "12:00"]] * 2, [["26.12.", "12:00"]] * 2]


# ---- Chart-Seite -----------------------------------------------------------------------------------------------------

def _page(client, saved: dict, *code: str, window: tuple, path: str = "", series: list | None = None) -> list:
    entity = "sensor.kurz"
    from app.main import index

    index.get_or_create_entity(entity, "sensor", "measurement", "W")
    for chart in index.list_saved_charts():
        client.post(f"/charts/{chart['id']}/delete")
    response = client.post("/charts", json={"name": "Kurzer Zeitraum", "entity_ids": [entity], **saved})
    assert response.status_code == 200, response.text
    start = window[0].timestamp()
    points = [{"ts": start + i * 3600, "value": 5.0 + i % 4, "min": 5.0, "max": 9.0} for i in range(12)]
    log = _play(client, f"/charts/{response.json()['id']}{path}", "chart_editor.js", "chartEditor",
                _reply(*window, series or [_series(entity, "line", points, unit="W")]), [["js", step] for step in code], "const CHART_ID")
    return [entry[1] for entry in log if entry[0] == "js"]


HALF_DAY = (datetime(2026, 12, 26, 22, 30, tzinfo=TZ), datetime(2026, 12, 27, 10, 30, tzinfo=TZ))
THREE_DAYS = (datetime(2026, 12, 24, 14, 37, tzinfo=TZ), datetime(2026, 12, 27, 14, 37, tzinfo=TZ))


def test_the_page_offers_both_as_chips_in_order_of_length(client) -> None:
    html = client.get("/charts/new").text
    assert re.findall(r"@click=\"setRange\('(\w+)'\)\">([^<]+)<", html) == [
        ("hour", "Stunde"), ("12h", "12 h"), ("day", "Tag"), ("3d", "3 Tage"), ("week", "Woche"),
        ("month", "Monat"), ("year", "Jahr"), ("decade", "Dekade"),
    ]


@needs_node
def test_the_period_is_named_with_its_times(client, monkeypatch) -> None:
    monkeypatch.setattr("app.main.TZ", TZ)
    names = "return [page.periodLabel, page.exportFilename, page.comparePreviousLabel, page.compareYearLabel, page.compareYearAvailable, page.alwaysRolling];"
    assert _page(client, {"range_key": "12h"}, names, window=HALF_DAY)[0] == [
        "26.12. 22:30 – 27.12. 10:29 Uhr", "Kurzer_Zeitraum_26.12._22-30-27.12._10-29", "Vorherige 12 Stunden", "Vorjahreszeitraum", True, True]
    same_day = (HALF_DAY[0].replace(day=27, hour=2), HALF_DAY[1].replace(hour=14))
    assert _page(client, {"range_key": "12h"}, names, window=same_day)[0][0] == "27.12.2026 · 02:30–14:29 Uhr"
    assert _page(client, {"range_key": "3d"}, names, window=THREE_DAYS)[0] == [
        "24.12.–27.12. 2026", "Kurzer_Zeitraum_24.12.-27.12._2026", "Vorherige 3 Tage", "Vorjahreszeitraum", True, True]


@needs_node
def test_arrows_walk_by_windows_and_a_past_one_is_not_saved_as_fixed(client, monkeypatch) -> None:
    monkeypatch.setattr("app.main.TZ", TZ)
    walk = "page.goBack(); page.goBack(); const two = page.offset; page.goForward(); return [two, page.offset, page.canGoForward, page.periodAnchorForSave];"
    for key, window in (("12h", HALF_DAY), ("3d", THREE_DAYS)):
        assert _page(client, {"range_key": key}, walk, window=window)[0] == [-2, -1, True, None]


@needs_node
def test_switching_the_range_keeps_the_rolling_choice_for_the_others(client, monkeypatch) -> None:
    monkeypatch.setattr("app.main.TZ", TZ)
    switch = "page.setRange('day'); const day = [page.range, page.continuous, page.alwaysRolling]; page.setRange('3d'); return [...day, page.continuous, page.alwaysRolling];"
    assert _page(client, {"range_key": "12h"}, switch, window=HALF_DAY)[0] == ["day", False, False, False, True]
    # „Voll“ gibt es bei einem Fenster ohne Kalendergrenze nicht, Rohwerte bleiben wählbar.
    options = "page.resolutionPreset = 'full'; page.applyRange('12h'); return [page.resolutionPreset, page.resolutionOptions.map(o => o.value), page.rawAvailable];"
    assert _page(client, {"range_key": "day"}, options, window=HALF_DAY)[0] == ["auto", ["auto", "medium", "coarse"], True]


@needs_node
def test_the_way_back_from_an_entity_shows_the_same_window(client, monkeypatch) -> None:
    monkeypatch.setattr("app.main.TZ", TZ)
    state = "return [page.range, page.offset, page.continuous];"
    assert _page(client, {"range_key": "day"}, state, window=HALF_DAY, path="?range=12h&offset=-3")[0] == ["12h", -3, False]
    assert _page(client, {"range_key": "day"}, state, window=THREE_DAYS, path="?range=3d&offset=-1&continuous=true")[0] == ["3d", -1, True]


@needs_node
def test_the_calendar_picks_a_day_and_jumps_to_the_window_around_its_noon(client, monkeypatch) -> None:
    """Der Kalender braucht keinen eigenen Eintrag: Er bietet wie bei Stunde, Tag und Woche einzelne Tage an."""
    monkeypatch.setattr("app.main.TZ", TZ)
    source = (APP_JS / "calendar-picker.js").read_text(encoding="utf-8")
    mode = source.split("get pickerMode() {")[1].split("\n    },")[0]
    assert "return 'day';" in mode and not any(key in mode for key in KEYS)
    day = (PAGE_NOW.astimezone(TZ) - timedelta(days=20)).date()
    # Der Schritt läuft außerhalb der Seite; über deren eigenen Function-Konstruktor ist jumpToDate() erreichbar.
    jump = f"page.goBack.constructor('p', 'globalThis.Alpine = {{$data: () => p}}; jumpToDate(\"{day}\")')(page); return page.offset;"
    for key in KEYS:
        offset = _page(client, {"range_key": key}, jump, window=HALF_DAY)[0]
        noon = datetime.fromisoformat(f"{day}T12:00").replace(tzinfo=TZ)
        start, end, _ = _window(key, PAGE_NOW.astimezone(TZ), offset)
        assert start.timestamp() - 5 <= noon.timestamp() <= end.timestamp() + 5, (key, offset)
