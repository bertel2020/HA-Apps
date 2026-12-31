"""Berichte zu den Zählerständen (Roadmap 1.110): Ableseprotokoll und Verbrauch im Zeitraum."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from _paths import APP

from app import meter_reading_page as page
from app import meter_reading_report as report
from app.storage import hotbuffer, rotate
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=TZ)


@pytest.fixture
def index(tmp_path: Path):
    idx = Index(tmp_path / "index.sqlite")
    try:
        yield idx
    finally:
        idx.close()


def _setup(tmp_path: Path, index: Index, values: list[tuple[datetime, float]], dates: list[dict] | None = None) -> None:
    index.get_or_create_entity("sensor.strom", "sensor", "total_increasing", "kWh", friendly_name="Netzbezug")
    for at, value in values:
        hotbuffer.append(tmp_path, "sensor.strom", at.timestamp(), value, TZ)
        index.record_write("sensor.strom", at.timestamp(), value)
    page.save_config(index, {"meters": [{"entity_id": "sensor.strom", "number": "1EMH"}], "dates": dates or []})


def _monthly() -> list[tuple[datetime, float]]:
    """Stand am Ende jedes Monats: 2024 und 2025 je 100 kWh im Monat, 2026 je 90."""
    result, value = [(datetime(2023, 12, 31, 23, 30, tzinfo=TZ), 1000.0)], 1000.0
    for number in range(35):  # Januar 2024 bis November 2026
        year, month = 2024 + number // 12, number % 12 + 1
        value += 90.0 if year == 2026 else 100.0
        if (year, month) == (2025, 12):  # Ablesung zur Monatsmitte, sonst wäre der Teilvergleich eine Datenlücke
            result.append((datetime(2025, 12, 15, 11, 0, tzinfo=TZ), value - 100.0))
        result.append((datetime(year + month // 12, month % 12 + 1, 1, tzinfo=TZ) - timedelta(minutes=30), value))
    result.append((datetime(2026, 12, 15, 11, 30, tzinfo=TZ), value + 45.0))
    return result


def _context(tmp_path: Path, index: Index, **params: str) -> dict:
    return report.context(tmp_path, index, params, TZ, NOW)


def test_the_reading_protocol_lists_the_stands_of_the_chosen_day(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, _monthly())

    data = _context(tmp_path, index, pick="year")

    assert (data["kind"], data["title"]) == ("reading", "Zählerstände")
    assert data["subtitle"] == "Stichtag 31.12.2025, Ende des Tages"
    row = data["rows"][0]
    assert (row["name"], row["number"], row["value"], row["date"], row["time"]) == (
        "Netzbezug", "1EMH", "3.400", "31.12.2025", "23:30")
    assert data["landscape"] is False


def test_the_protocol_without_a_day_reads_now(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, _monthly())

    data = _context(tmp_path, index)

    assert data["subtitle"] == "Stand am 15.12.2026, 12:00 Uhr"
    assert data["rows"][0]["value"] == "4.435"


def test_the_consumption_report_starts_with_the_last_finished_year(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, _monthly())

    data = _context(tmp_path, index, kind="use")

    assert (data["kind"], data["title"], data["landscape"]) == ("use", "Zählerbericht", True)
    assert data["subtitle"] == "01.01.2025 – 31.12.2025"
    assert (data["start_label"], data["end_label"]) == ("31.12.2024", "31.12.2025")
    row = data["rows"][0]
    assert (row["start"], row["end"], row["gain"], row["prior"]) == ("2.200", "3.400", "+1.200", "+1.200")
    assert (row["percent"], row["tone"], row["note"]) == ("± 0 %", "", "")
    assert [month["label"] for month in data["months"][0]["columns"]][:3] == ["01/25", "02/25", "03/25"]
    assert data["months"][0]["rows"][0]["values"] == ["+100"] * 12


def test_the_running_year_is_compared_with_the_same_part_a_year_before(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, _monthly())

    data = _context(tmp_path, index, kind="use", pick="year", date="2026-12-31")

    assert data["subtitle"] == "01.01.2026 – 15.12.2026 · läuft noch"
    row = data["rows"][0]
    # 11 Monate zu 90 und 45 im Dezember; Vorjahr bis 15.12.2025: 11 Monate zu 100.
    assert (row["gain"], row["prior"], row["percent"]) == ("+1.035", "+1.100", "▼ −6 %")


def test_the_arrows_move_by_the_period_and_stop_at_the_running_one(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, _monthly())

    last = _context(tmp_path, index, kind="use", pick="month")
    running = _context(tmp_path, index, kind="use", pick="month", date="2026-12-31")

    assert last["subtitle"] == "01.11.2026 – 30.11.2026"
    assert last["previous_url"] == "?kind=use&pick=month&date=2026-10-31"
    assert last["next_url"] == "?kind=use&pick=month&date=2026-12-31"
    assert running["next_url"] == ""
    assert last["months"] == []  # ein einzelner Monat braucht keine Monatswerte


def test_a_free_range_counts_both_days(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, _monthly())

    data = _context(tmp_path, index, kind="use", **{"from": "2025-03-01", "to": "2025-04-30"})

    assert data["subtitle"] == "01.03.2025 – 30.04.2025"
    assert data["rows"][0]["gain"] == "+200"
    assert data["previous_url"] == data["next_url"] == ""


@pytest.mark.parametrize("params", [
    {"from": "2025-05-01", "to": "2025-04-30"}, {"from": "kaputt", "to": "2025-04-30"}, {"from": "2027-01-01", "to": "2027-02-01"},
])
def test_an_unusable_range_falls_back_to_the_default(tmp_path: Path, index: Index, params: dict) -> None:
    _setup(tmp_path, index, _monthly())

    assert _context(tmp_path, index, kind="use", **params)["subtitle"] == "01.01.2025 – 31.12.2025"


def test_an_own_yearly_date_gives_the_accounting_year(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, _monthly(), [{"name": "Abrechnung", "day": "03-31"}, {"name": "Einzug", "day": "2025-08-14"}])

    data = _context(tmp_path, index, kind="use", pick="d0")

    assert data["subtitle"] == "01.04.2025 – 31.03.2026"
    assert data["rows"][0]["gain"] == "+1.170"
    # Ein einmaliger Stichtag bildet keinen Zeitraum.
    assert [chip["label"] for chip in data["chips"]] == ["Monat", "Quartal", "Jahr", "Abrechnung"]


def test_a_gap_at_a_boundary_is_named_instead_of_compared(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, [
        (datetime(2023, 12, 31, 23, 0, tzinfo=TZ), 0.0), (datetime(2024, 12, 31, 23, 0, tzinfo=TZ), 100.0),
        (datetime(2025, 10, 1, tzinfo=TZ), 150.0),
    ])

    row = _context(tmp_path, index, kind="use")["rows"][0]

    assert (row["gain"], row["percent"], row["note"]) == ("+50", "", "Datenlücke")


def test_a_meter_that_started_in_the_period_has_no_amount(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, [(datetime(2025, 6, 3, 8, 0, tzinfo=TZ), 5.0), (datetime(2025, 12, 31, 20, 0, tzinfo=TZ), 80.0)])

    row = _context(tmp_path, index, kind="use")["rows"][0]

    assert (row["start"], row["end"], row["gain"], row["note"]) == (None, "80", None, "erst seit 03.06.2025")


def test_archived_months_give_the_same_report(tmp_path: Path, index: Index) -> None:
    _setup(tmp_path, index, _monthly())
    before = _context(tmp_path, index, kind="use")
    rotate.rotate_all_stale(tmp_path, index, TZ, now=NOW)

    assert _context(tmp_path, index, kind="use") == before


def test_the_report_pages_and_the_button_appear_in_the_app() -> None:
    from fastapi.testclient import TestClient

    from app import main

    client = TestClient(main.app)
    entity_id = "sensor.pytest_meter_report"
    main.index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
    try:
        assert "Noch keine Zähler ausgewählt." in client.get("/zaehlerstaende/bericht").text
        for days, value in ((800, 10.0), (400, 100.0), (1, 210.0)):
            at = datetime.now(main.TZ) - timedelta(days=days)
            hotbuffer.append(main.DATA_DIR, entity_id, at.timestamp(), value, main.TZ)
            main.index.record_write(entity_id, at.timestamp(), value)
        page.save_config(main.index, {"meters": [{"entity_id": entity_id}]})

        assert "/zaehlerstaende/bericht?pick=month" in client.get("/zaehlerstaende?pick=month").text
        reading = client.get("/zaehlerstaende/bericht").text
        assert "window.print()" in reading and 'id="meter-report-sign"' in reading and "A4 landscape" not in reading
        use = client.get("/zaehlerstaende/bericht?kind=use").text
        assert "A4 landscape" in use and "Vorjahr" in use and "css/pages/meter_report.css" in use
        # Wie der Energiebericht: Zeitraumkarte und Kalender der App, keine Browser-Datumsfelder.
        for html in (reading, use):
            assert 'class="report-period' in html and "calendarPicker(" in html and 'type="date"' not in html
            assert "vendor/alpine.min.js" in html  # ohne Kopfleiste lädt sonst niemand Alpine, der Kalender bliebe tot
            assert 'type="checkbox"' not in html and 'class="chip active" data-part=' in html
        assert 'openDay("from"' in use and 'openDay("to"' in use and 'openDay("date"' in reading
    finally:
        main.index.set_setting(page.SETTING, "")


def test_the_report_stylesheet_prints_without_the_toolbar() -> None:
    css = (APP / "static/css/pages/meter_report.css").read_text()
    assert "@media print" in css and ".noprint" in css
