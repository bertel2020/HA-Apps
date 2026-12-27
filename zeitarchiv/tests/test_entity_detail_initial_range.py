"""Tests für die optionalen range/offset-Query-Parameter auf /entities/{id}
(Nutzerwunsch: Energiedashboard-KPI-Kacheln verlinken auf den Entitäts-Chart
mit dem dort gerade gewählten Zeitraum). Ungültige/fehlende Werte müssen auf
das bisherige Alpine-Standardverhalten zurückfallen ('day'/0), nicht auf
einen Fehler oder ungültigen Zeitraum."""

from __future__ import annotations

from datetime import datetime, timezone

from app.chart_period import entity_start_period

from _paths import APP, page_text


MAIN_SOURCE = (APP / "main.py").read_text(encoding="utf-8")
ENTITY_DETAIL_SOURCE = (
    page_text("entity_detail.html")
)


def test_entity_detail_route_accepts_range_and_offset_query_params() -> None:
    assert 'range_key: str | None = Query(None, alias="range")' in MAIN_SOURCE
    assert "entity_start_period(range_key, date, offset, datetime.now(TZ))" in MAIN_SOURCE
    now = datetime(2026, 12, 27, 14, 0, tzinfo=timezone.utc)
    assert entity_start_period("month", None, -2, now) == ("month", -2, None)
    assert entity_start_period("month", None, None, now) == ("month", 0, None)


def test_entity_detail_route_ignores_offset_without_a_valid_range() -> None:
    """Ein offset ohne gültigen range wäre bedeutungslos (kein Zeitraum, auf
    den er sich bezöge) — main.py muss ihn dann verwerfen, nicht ungeprüft
    an den Client durchreichen."""
    assert entity_start_period("quatsch", None, -2, datetime(2026, 12, 27, tzinfo=timezone.utc)) == (None, 0, None)
    assert '"initial_offset": initial_offset' in MAIN_SOURCE


def test_entity_chart_seeds_range_and_offset_from_the_query_params() -> None:
    assert "const INITIAL_RANGE = {{ initial_range | tojson }};" in ENTITY_DETAIL_SOURCE
    assert "const INITIAL_OFFSET = {{ initial_offset | tojson }};" in ENTITY_DETAIL_SOURCE
    assert "range: INITIAL_RANGE || 'day'," in ENTITY_DETAIL_SOURCE
    assert "offset: INITIAL_OFFSET," in ENTITY_DETAIL_SOURCE
