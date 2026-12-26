"""Rainers Forumhinweise vom 16.12.2026: Balkenzahlen in kleinen Charts und die Regenkachel im Wetterdashboard."""

from __future__ import annotations

from _paths import APP

CHART_TILE = (APP / "static/js/chart-tile-render.js").read_text(encoding="utf-8")
WETTER = (APP / "static/js/wetter.js").read_text(encoding="utf-8")


def test_bar_value_labels_that_are_wider_than_their_bar_are_staggered() -> None:
    """Gleich hohe, dicht stehende Balken: jede zweite Zahl eine Zeile höher, nur bei einfachen senkrechten Balken."""
    assert "labelLayout: (showValues && s.chart_type === 'bar' && !isStackedBar && !horizontalActive)" in CHART_TILE
    assert "params.labelRect.width > params.rect.width * 1.1" in CHART_TILE
    assert "moveOverlap" not in CHART_TILE.replace("moveOverlap (ECharts 5.5) rückt hier nichts", "")


def test_bars_with_exactly_zero_have_no_value_label() -> None:
    """Rainer, 25.12.2026: „0,0“ über jedem Tag ohne Laden stört. Nur genau 0, nur Balken, Tooltip unverändert."""
    editor = (APP / "static/js/pages/chart_editor.js").read_text(encoding="utf-8")
    entity = (APP / "static/js/pages/entity_detail.js").read_text(encoding="utf-8")
    assert "s.chart_type === 'bar' && params.value[1] === 0 ? ''" in CHART_TILE
    assert "chartType === 'bar' && params.data[1] === 0 ? '' : formatPointValue(params.data, true)" in editor
    assert "this.chartType === 'bar' && params.value[1] === 0 ? '' : fmtV(params.value[1])" in entity


def test_rain_tile_leaves_out_todays_zero_amounts_and_writes_minutes_with_capital_m() -> None:
    """„zuletzt Regen am … · 0,0 mm · 0 min“ las sich wie die Menge des letzten Regens; „min“ wirkte wie „mm“."""
    assert "mm.today.sum && (rain || first !== mm)" in WETTER
    assert "dur.today.minutes && (rain || first !== dur)" in WETTER
    assert "t('{n} min'" not in WETTER
    assert "${num(dur.today.minutes, 0)} min`" not in WETTER


def test_the_server_unit_min_is_shown_as_min_with_capital_m_in_the_weather_elements() -> None:
    """Die Einheit „min“ kommt vom Server und steuert Logik; angezeigt wird „Min.“, sonst wirkt sie wie „mm“."""
    for name in ("wetter.js", "element-table-render.js", "element-chart-render.js", "element-kpi-render.js"):
        source = (APP / "static/js" / name).read_text(encoding="utf-8")
        assert "const unitLabel = (unit) => (unit === 'min' ? t('Min.') : unit);" in source, name
    assert "escapeHtml(unitLabel(unit))" in (APP / "static/js/element-table-render.js").read_text(encoding="utf-8")
