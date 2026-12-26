"""Verlauf über der Werteliste in „Bereinigen“ (cleanup_course.py): welche Werte er zeigt, wann er zu Balken
zusammenfasst und dass ein Klick den Wert in der Liste findet."""

from __future__ import annotations

import re
import subprocess
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from _paths import APP
from app import cleanup_course
from app.storage import hotbuffer
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 15, 18, 0, tzinfo=TZ)
STEP = 300


@pytest.fixture
def index(tmp_path):
    idx = Index(tmp_path / "index.sqlite")
    yield idx
    idx.close()


def _fill(tmp_path, index, values, *, start=None, step=STEP, entity_id="sensor.z", state_class="total_increasing", unit="kWh"):
    start = NOW.timestamp() - len(values) * step if start is None else start
    index.get_or_create_entity(entity_id, "sensor", state_class, unit)
    index.set_config(entity_id, outlier_threshold="10")
    for i, value in enumerate(values):
        hotbuffer.append(tmp_path, entity_id, start + i * step, float(value), TZ)
    with index._lock, index._conn:  # noqa: SLF001
        index._conn.execute("UPDATE entities SET first_ts = ?, last_ts = ? WHERE entity_id = ?",  # noqa: SLF001
                            (start, start + (len(values) - 1) * step, entity_id))
    return start


def _course(tmp_path, index, range_key="day", filter_="all", offset=0, entity_id="sensor.z", now=NOW):
    return cleanup_course.course(tmp_path, index, TZ, entity_id, filter_, range_key, offset, now=now)


OUTAGE = [*(100 + .5 * i for i in range(20)), 0, 0, *(111 + .5 * i for i in range(20))]
SPIKE = [*(100 + .5 * i for i in range(20)), 9000, 9001, *(111 + .5 * i for i in range(20))]
RESET = [*(100 + .5 * i for i in range(20)), *(.5 * i for i in range(20))]


def test_an_outage_is_one_group_with_all_its_values(tmp_path, index) -> None:
    start = _fill(tmp_path, index, OUTAGE)
    result = _course(tmp_path, index, filter_="counter_decreases")
    assert result["mode"] == "points"
    assert (result["n"], result["decreases"]) == (len(OUTAGE), 1)
    (group,) = result["groups"]
    assert (group["role"], group["label"], group["n"]) == ("bad", "Vermutlich Fehlwert", 2)
    assert (group["from"], group["to"]) == (start + 20 * STEP, start + 21 * STEP)
    assert (group["before"], group["value"]) == (109.5, 0)
    assert group["note"].startswith("Stand danach wieder bei")
    assert [p[0] for p in result["points"] if len(p) > 2] == [start + 20 * STEP, start + 21 * STEP]


def test_a_spike_marks_the_high_values_and_not_the_good_one_after(tmp_path, index) -> None:
    start = _fill(tmp_path, index, SPIKE)
    result = _course(tmp_path, index, filter_="counter_decreases")
    (group,) = result["groups"]
    assert (group["role"], group["label"], group["n"]) == ("bad", "Spitze davor", 2)
    assert (group["from"], group["to"]) == (start + 20 * STEP, start + 21 * STEP)
    follow = [p for p in result["points"] if len(p) > 3]
    assert [p[0] for p in follow] == [start + 22 * STEP]


def test_a_reset_is_not_a_wrong_value(tmp_path, index) -> None:
    _fill(tmp_path, index, RESET)
    assert [g["role"] for g in _course(tmp_path, index)["groups"]] == ["reset"]


def test_resets_disappear_when_the_counter_only_reports_wrong_values(tmp_path, index) -> None:
    _fill(tmp_path, index, RESET)
    index.set_counter_decreases("sensor.z", "resets")
    result = _course(tmp_path, index)
    assert (result["groups"], result["decreases"]) == ([], 0)


def _wave(n, bad=()):
    return [900 if i in bad else 20 + (i % 5) for i in range(n)]


def test_the_filter_decides_which_values_are_marked(tmp_path, index) -> None:
    start = _fill(tmp_path, index, _wave(60, {40}), state_class="measurement", unit="W")
    result = _course(tmp_path, index, filter_="outliers")
    assert [(g["role"], g["from"]) for g in result["groups"]] == [("warn", start + 40 * STEP)]
    assert (result["outliers"], result["decreases"], result["many"]) == (1, None, False)
    for other in ("gaps", "duplicates", "repetitions"):
        assert _course(tmp_path, index, filter_=other) is None


def test_states_and_switches_have_no_course(tmp_path, index) -> None:
    index.get_or_create_entity("switch.s", "switch", None, None)
    assert _course(tmp_path, index, entity_id="switch.s") is None


def test_a_month_with_many_values_becomes_one_bar_per_day(tmp_path, index) -> None:
    n = 2000
    start = NOW.timestamp() - n * STEP
    _fill(tmp_path, index, _wave(n, {700, 1900}), state_class="measurement", unit="W")
    result = _course(tmp_path, index, "month", "outliers")
    assert (result["mode"], result["step"]) == ("bars", "day")
    assert len(result["bars"]) == 15  # 1. bis heute
    assert sum(bar["n"] for bar in result["bars"]) == result["n"] == n
    hit = [bar for bar in result["bars"] if bar["warn"]]
    assert sum(bar["warn"] for bar in hit) == result["outliers"] == 2
    assert all(bar["from"] <= start + i * STEP < bar["to"] for bar, i in zip(hit, (700, 1900)))


def test_a_month_without_findings_stays_a_line_and_is_thinned(tmp_path, index) -> None:
    n = 4000
    _fill(tmp_path, index, _wave(n), state_class="measurement", unit="W")
    result = _course(tmp_path, index, "month", "outliers")
    assert result["mode"] == "points"
    assert result["n"] == n
    assert len(result["points"]) <= cleanup_course.MAX_POINTS
    assert {p[1] for p in result["points"]} >= {20, 24}


def test_thinning_keeps_every_marked_value(tmp_path, index) -> None:
    n = 4000
    bad = set(range(600, 3900, 300))
    start = NOW.timestamp() - n * 60
    _fill(tmp_path, index, _wave(n, bad), step=60, state_class="measurement", unit="W")
    result = _course(tmp_path, index, "week", "outliers")
    marked = {p[0] for p in result["points"] if len(p) > 2}
    window = {start + i * 60 for i in bad if start + i * 60 >= result["from"]}
    assert window and marked == window


def _two_months(tmp_path, index):
    """Aussetzer im November und im Dezember, je Stunde ein Wert."""
    start = datetime(2026, 11, 10, tzinfo=TZ).timestamp()
    hours = int((NOW.timestamp() - start) // 3600)
    values = [1000 + i for i in range(hours)]
    for i in (100, 700):
        values[i] = 0
    _fill(tmp_path, index, values, start=start, step=3600)
    return start


def test_all_counts_per_month_and_shows_the_last_wrong_value(tmp_path, index) -> None:
    start = _two_months(tmp_path, index)
    result = _course(tmp_path, index, "all", "counter_decreases")
    assert (result["mode"], result["step"]) == ("bars", "month")
    assert [(datetime.fromtimestamp(b["from"], TZ).month, b["bad"], b["reset"]) for b in result["bars"]] == [(11, 1, 0), (12, 1, 0)]
    sample = result["sample"]
    assert sample["at"] == start + 700 * 3600
    assert sample["from"] <= sample["at"] <= sample["to"]
    assert [g["role"] for g in sample["groups"]] == ["bad"]


def test_the_sample_follows_the_chosen_period(tmp_path, index) -> None:
    """Der Ausschnitt zeigt Treffer des gewählten Jahres, nicht die allerletzten."""
    start = datetime(2025, 12, 1, tzinfo=TZ).timestamp()
    hours = int((NOW.timestamp() - start) // 3600)
    values = [1000 + i for i in range(hours)]
    for i in (300, hours - 200):
        values[i] = 0
    _fill(tmp_path, index, values, start=start, step=3600)
    past = _course(tmp_path, index, "year", "counter_decreases", offset=-1)
    assert past["sample"]["at"] == start + 300 * 3600
    assert past["sample"]["to"] <= past["to"]
    assert _course(tmp_path, index, "year", "counter_decreases")["sample"]["at"] == start + (hours - 200) * 3600


def test_the_sample_of_outliers_is_around_the_last_one(tmp_path, index) -> None:
    n = 600
    start = NOW.timestamp() - n * STEP
    _fill(tmp_path, index, _wave(n, {200, 500}), state_class="measurement", unit="W")
    result = _course(tmp_path, index, "all", "outliers")
    assert result["sample"]["at"] == start + 500 * STEP
    assert result["bars"][-1]["warn"] == 2


def test_no_findings_in_a_long_period_need_neither_bars_nor_sample(tmp_path, index) -> None:
    _fill(tmp_path, index, _wave(100), state_class="measurement", unit="W")
    result = _course(tmp_path, index, "all", "outliers")
    assert (result["mode"], result["outliers"]) == ("none", 0)


def test_very_many_outliers_suggest_a_wrong_setting(tmp_path, index) -> None:
    _fill(tmp_path, index, _wave(300, set(range(60, 300, 12))), state_class="measurement", unit="W")
    assert _course(tmp_path, index, "all", "outliers")["many"] is True


def test_an_empty_period_has_no_values(tmp_path, index) -> None:
    _fill(tmp_path, index, OUTAGE)
    result = _course(tmp_path, index, "day", offset=-30)
    assert (result["mode"], result["n"]) == ("points", 0)


def test_the_counts_of_the_table_are_reused(tmp_path, index, monkeypatch) -> None:
    """Jahr und Gesamt haben für die Tabelle schon alles gelesen; der Verlauf zählt nicht noch einmal."""
    _two_months(tmp_path, index)
    entity = index.get_entity("sensor.z")
    cleanup_course.remember(index, entity, "all", 0, {"counts": {"all": 5, "outliers": 0, "counter_decreases": 2}, "daily": {}})
    monkeypatch.setattr(cleanup_course.cleanup, "analyze_raw_rows_page", lambda *a, **k: pytest.fail("noch einmal gezählt"))
    assert _course(tmp_path, index, "all", "counter_decreases")["n"] == 5


def test_a_deleted_value_invalidates_the_remembered_counts(tmp_path, index) -> None:
    start = _two_months(tmp_path, index)
    entity = index.get_entity("sensor.z")
    cleanup_course.remember(index, entity, "all", 0, {"counts": {"all": 5, "outliers": 0, "counter_decreases": 2}, "daily": {}})
    cleanup_course.cleanup.soft_delete(index, "sensor.z", [start + 700 * 3600])
    result = _course(tmp_path, index, "all", "counter_decreases")
    assert result["n"] != 5
    assert result["decreases"] == 1


# --- Fall für Fall (Balken) ---


def _case(tmp_path, index, case, range_key="all", filter_="counter_decreases", offset=0):
    return cleanup_course.excerpt(tmp_path, index, TZ, "sensor.z", filter_, range_key, offset, case[0], case[1], now=NOW)


def test_all_lists_every_decrease_as_a_case(tmp_path, index) -> None:
    start = _two_months(tmp_path, index)
    result = _course(tmp_path, index, "all", "counter_decreases")
    assert result["cases"] == [[start + i * 3600, start + i * 3600, "bad", 1] for i in (100, 700)]
    assert result["sample"]["at"] == result["cases"][-1][0]


def test_a_case_can_be_loaded_on_its_own(tmp_path, index) -> None:
    start = _two_months(tmp_path, index)
    found = _case(tmp_path, index, _course(tmp_path, index, "all", "counter_decreases")["cases"][0])
    assert found["at"] == start + 100 * 3600
    (focus,) = found["focus"]
    assert found["groups"][focus]["from"] == start + 100 * 3600
    assert [p[0] for p in found["points"] if len(p) == 3 and p[2] == focus] == [start + 100 * 3600]


def test_a_long_outage_is_shown_with_all_its_values(tmp_path, index) -> None:
    """Der Ausschnitt reicht über den ganzen Aussetzer, sonst wählte „Diese Werte auswählen“ nur einen Teil."""
    start = NOW.timestamp() - 40 * 86400
    values = [1000 + i for i in range(40 * 24)]
    values[300:320] = [0] * 20
    _fill(tmp_path, index, values, start=start, step=3600)
    (case,) = _course(tmp_path, index, "all", "counter_decreases")["cases"]
    assert case == [start + 300 * 3600, start + 319 * 3600, "bad", 1]
    found = _case(tmp_path, index, case)
    assert found["groups"][found["focus"][0]]["n"] == 20
    assert found["from"] < case[0] and found["to"] > case[1]


def test_a_reset_is_a_case_of_its_own_kind(tmp_path, index) -> None:
    _fill(tmp_path, index, RESET)
    assert [case[2] for case in _course(tmp_path, index, "all", "counter_decreases")["cases"]] == ["reset"]


def test_outliers_are_cases_per_day(tmp_path, index) -> None:
    n = 2000
    start = NOW.timestamp() - n * STEP
    _fill(tmp_path, index, _wave(n, {700, 1900, 1905}), state_class="measurement", unit="W")
    for range_key in ("month", "all"):
        result = _course(tmp_path, index, range_key, "outliers")
        assert [case[2:] for case in result["cases"]] == [["warn", 1], ["warn", 2]]
        assert result["sample"]["at"] == start + 1905 * STEP
        found = _case(tmp_path, index, result["cases"][-1], range_key, "outliers")
        assert [found["groups"][i]["from"] for i in found["focus"]] == [start + i * STEP for i in (1900, 1905)]


def test_very_many_outliers_are_not_listed_one_by_one(tmp_path, index) -> None:
    _fill(tmp_path, index, _wave(300, set(range(60, 300, 12))), state_class="measurement", unit="W")
    result = _course(tmp_path, index, "all", "outliers")
    assert result["many"] and "cases" not in result
    # Der Ausschnitt liegt eng um den letzten Treffer; der ganze Tag wäre zu dicht.
    last = NOW.timestamp() - (300 - 288) * STEP
    assert result["sample"]["at"] == last
    assert result["sample"]["from"] == last - cleanup_course.SAMPLE_SPANS[0]


# --- Liste und Route ---

ENTITY = "sensor.pytest_verlauf"


@pytest.fixture
def live(client):
    from app.main import DATA_DIR, TZ as APP_TZ, index as app_index

    # Gestern Mittag: der Tag ist vollständig, egal wann der Test läuft.
    noon = (datetime.now(APP_TZ) - timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0).timestamp()
    values = []
    for _ in range(3):
        values += [*(100 + .5 * i + len(values) for i in range(10)), 0, 0]
    values += [500 + i for i in range(10)]
    app_index.get_or_create_entity(ENTITY, "sensor", "total_increasing", "kWh")
    for i, value in enumerate(values):
        hotbuffer.append(DATA_DIR, ENTITY, noon + i * 60, float(value), APP_TZ)
        app_index.record_write(ENTITY, noon + i * 60, float(value))
    yield noon
    app_index.clear_entity_data(ENTITY)
    hotbuffer.hot_path(DATA_DIR, ENTITY, noon, APP_TZ).unlink(missing_ok=True)


def _stamps(html):
    return [float(ts) for ts in re.findall(r'name="ts" value="([\d.]+):', html)]


def test_the_route_answers_like_the_table(client, live) -> None:
    data = client.get(f"/entities/{ENTITY}/rows/course?range=day&offset=-1&filter=counter_decreases").json()
    assert data["decreases"] == 3
    assert [g["n"] for g in data["groups"]] == [2, 2, 2]
    assert client.get("/entities/sensor.gibt_es_nicht/rows/course").status_code == 404
    assert client.get(f"/entities/{ENTITY}/rows/course?range=day&filter=gaps").json() is None


def test_the_route_returns_one_case(client, live) -> None:
    base = f"/entities/{ENTITY}/rows/course"
    case = client.get(f"{base}?range=all&filter=counter_decreases").json()["cases"][0]
    found = client.get(f"{base}/case?range=all&filter=counter_decreases&at={case[0]}&to={case[1]}").json()
    assert found["groups"][found["focus"][0]]["n"] == 2
    assert client.get(f"{base}/case?at=nan&to=1").status_code == 400
    assert client.get(f"{base}/case?at=5&to=1").status_code == 400
    assert client.get("/entities/sensor.gibt_es_nicht/rows/course/case?at=1&to=1").status_code == 404


def test_a_picked_group_shows_its_values_on_the_right_page(client, live) -> None:
    first = live + 10 * 60
    base = f"/entities/{ENTITY}/rows?range=day&offset=-1&filter=counter_decreases&page_size=10"
    assert len(_stamps(client.get(base).text)) == 3
    html = client.get(f"{base}&page=0&pick={first}:{first + 60}:{first}").text
    assert _stamps(html)[-2:] == [first + 60, first]
    assert html.count("Gehört dazu") == 1
    everything = client.get(f"/entities/{ENTITY}/rows?range=day&offset=-1&page_size=10&page=0&pick={first}:{first + 60}:{first}").text
    assert first in _stamps(everything)
    assert 'data-page="4"' in everything


def test_a_broken_pick_is_ignored(client, live) -> None:
    for pick in ("x", "1:2", "nan:nan:nan", "::"):
        response = client.get(f"/entities/{ENTITY}/rows?range=day&offset=-1&filter=counter_decreases&page=0&pick={pick}")
        assert response.status_code == 200
        assert len(_stamps(response.text)) == 3


def test_the_delete_button_takes_values_picked_on_other_pages(client, live) -> None:
    html = client.get(f"/entities/{ENTITY}/rows?range=day&offset=-1").text
    assert 'hx-include="[name=ts]:checked, #rows-picked, #controls, [name=page_size]"' in html
    page = client.get(f"/entities/{ENTITY}/cleanup").text
    controls = page[page.index('id="controls"'):page.index('id="rows-course"')]
    assert 'name="pick"' in controls
    assert 'id="rows-picked"' in page and 'id="rows-picked"' not in controls


def test_the_script_is_valid() -> None:
    script = APP / "static" / "js" / "cleanup-course.js"
    assert subprocess.run(["node", "--check", str(script)], capture_output=True, check=False).returncode == 0


def test_adjusting_the_detection_leads_to_its_setting(client, live) -> None:
    script = (APP / "static/js/cleanup-course.js").read_text(encoding="utf-8")
    target = script.split("/config#", 1)[1].split('"', 1)[0]
    assert f'id="{target}"' in client.get(f"/entities/{ENTITY}/config").text
