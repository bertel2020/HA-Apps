"""Code-Review 2026-11-30, Niedrig-Befunde App-Kern/Energie/Wetter/Import (B-N1, B-N2, B-N4, B-N6, B-N8, B-N11, D-N3, D-N6, D-N9)."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import ai_tools, notices, route_support, selection_catalog
from app.storage import query as query_mod
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")


# ---------------------------------------------------------------- B-N1: Stummschalten kennt alle Meldungen


def test_collect_notices_can_include_the_muted_ones(tmp_path) -> None:
    index = Index(tmp_path / "index.sqlite")

    def collect_all(include_muted: bool) -> list[dict]:
        return notices.collect_notices(
            index, tmp_path / "index.sqlite", TZ, {}, None, 4, time.time(), time.time(), False,
            include_muted=include_muted,
        )

    def collect(include_muted: bool) -> list[str]:
        return [n["id"] for n in collect_all(include_muted)]

    pending = next(n for n in collect_all(False) if n["id"] == "housekeeping.rotation_pending")
    assert "housekeeping.rotation_pending" in collect(False)
    notices.mute_notice(index, pending["id"], pending["title"], pending["detail"], pending["meta"], until=None)
    assert "housekeeping.rotation_pending" not in collect(False)
    assert "housekeeping.rotation_pending" in collect(True)  # die Route zum Stummschalten findet sie weiter
    index.close()


# ---------------------------------------------------------------- B-N2: nicht geprüft ist nicht „0“


def test_a_compared_counter_does_not_claim_zero_decreases(tmp_path) -> None:
    index = Index(tmp_path / "index.sqlite")
    now = datetime.now(TZ)
    ctx = ai_tools.AiToolContext(data_dir=tmp_path, index=index, tz=TZ, language="de")
    window = ai_tools._Window(start=now - timedelta(days=1), end=now, natural_end=now, points=[], running=True)
    row = {"entity_id": "sensor.z", "aggregation_type": "counter"}
    assert ai_tools._quality(ctx, row, window, "stunde", None)["counter_decreases"] is None
    assert ai_tools._quality(ctx, row, window, "stunde", {})["counter_decreases"] == 0  # geprüft, keine gefunden
    index.close()


# ---------------------------------------------------------------- B-N4: Notizen nur bei eingeschaltetem Zugriff


def test_the_api_prompt_is_only_exposed_with_the_notes_when_access_is_on(client) -> None:
    from app import ai_settings
    from app.main import index

    source = open(ai_tools.__file__, encoding="utf-8").read()
    assert "API_PROMPT" in source
    routes = open(ai_tools.__file__.replace("ai_tools.py", "ai_routes.py"), encoding="utf-8").read()
    assert "ai_tools.api_prompt(ctx) if access.enabled else ai_tools.API_PROMPT" in routes
    assert ai_settings is not None and index is not None


# ---------------------------------------------------------------- B-N6: unhashbare JSON-Werte


@pytest.mark.parametrize("value", [["a"], {"a": 1}, None, 3.5, True])
def test_clean_result_and_ways_survive_unhashable_values(value) -> None:
    assert selection_catalog.clean_result(value) is None or isinstance(selection_catalog.clean_result(value), str)
    ways = selection_catalog._clean_via([{"type": value}, {"type": "pattern", "value": "sensor.*", "level": value}])
    assert isinstance(ways, list)
    assert selection_catalog._member(value, {"a"}) is False


# ---------------------------------------------------------------- B-N8 / D-N3: absurder offset ist ein Eingabefehler


@pytest.mark.parametrize("range_key", ["hour", "day", "week", "month", "year", "decade"])
def test_an_absurd_offset_is_rejected_as_a_period_error(range_key: str) -> None:
    now = datetime.now(TZ)
    with pytest.raises(query_mod.InvalidPeriodError):
        query_mod._window(range_key, now, offset=-10**9)
    start, _end, _natural = query_mod._window(range_key, now, offset=-2)
    assert start < now


def test_the_api_answers_400_for_an_absurd_offset(client) -> None:
    response = client.get("/api/query", params={"entity_id": "sensor.x", "range": "day", "offset": "-9999999999"})
    assert response.status_code == 400


# ---------------------------------------------------------------- B-N11: Fortsetzen hebt das Anhalten erst unter der Sperre auf


def test_resuming_the_duplicate_automation_halts_again_when_cleaning_fails(tmp_path, monkeypatch) -> None:
    from contextlib import nullcontext

    from app import duplicates_auto

    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.a", "sensor", "measurement", "W")
    index.set_duplicates_auto_halted("sensor.a", 1.0)
    monkeypatch.setattr(duplicates_auto, "entity_status", lambda entity, mode: ("on", "all"))
    monkeypatch.setattr(duplicates_auto, "settings", lambda idx: {"mode": "all"})

    def broken(*args, **kwargs):
        raise OSError("Archiv beschädigt")

    monkeypatch.setattr(duplicates_auto, "process_entity", broken)
    with pytest.raises(OSError):
        duplicates_auto.resume_entity(tmp_path, index, TZ, "sensor.a", lambda _id: nullcontext())
    assert index.get_entity("sensor.a")["duplicates_auto_halted_at"] is not None
    index.close()


# ---------------------------------------------------------------- D-N6: Zugangsdaten nicht im Importbericht


@pytest.mark.parametrize(("raw", "expected"), [
    ("http://nutzer:geheim@influx:8086", "http://influx:8086"),
    ("https://influx.local:8086/pfad", "https://influx.local:8086/pfad"),
    ("http://nutzer:geheim@[::1", "http://[::1"),
    ("", ""),
])
def test_urls_lose_their_credentials_for_reports(raw: str, expected: str) -> None:
    assert route_support.redact_url(raw) == expected
    assert "geheim" not in route_support.redact_url(raw)


# ---------------------------------------------------------------- D-N9: Wetter


def test_an_unknown_precipitation_mode_is_not_a_server_error() -> None:
    from app import wetter_routes

    service = wetter_routes.WetterService.__new__(wetter_routes.WetterService)
    assert service._precip_role({"precip_mm": "sensor.a"}, "bogus") is None


# ---------------------------------------------------------------- Frontend (F-N1, F-N2, F-N5, F-N6, F-N7, F-N8): Quelltext-Verträge

from _paths import APP_JS  # noqa: E402


def _js(*parts: str) -> str:
    return APP_JS.joinpath(*parts).read_text(encoding="utf-8")


@pytest.mark.parametrize("page", ["chart_editor.js", "table_editor.js", "dashboard_editor.js"])
def test_the_save_button_stays_locked_until_the_redirect_after_creating(page: str) -> None:
    """F-N6: Das finally gab den Knopf vor der Weiterleitung frei, ein zweiter Klick legte das Objekt doppelt an."""
    source = _js("pages", page)
    assert "this._navigating = true;" in source
    assert "if (!this._navigating) this.saving = false;" in source


def test_deleting_a_dashboard_reports_a_network_error() -> None:
    source = _js("pages", "dashboard_editor.js")
    body = source[source.index("async deleteDashboard()"):]
    assert "try {" in body[:600] and "catch (error)" in body[:900]


def test_a_tile_without_data_loses_its_legend() -> None:
    source = _js("dashboard-tiles.js")
    assert source.count("clearStaleLegend(el);") == 2


def test_state_donuts_are_disposed_with_the_grid() -> None:
    source = _js("dashboard-tiles.js")
    assert "disposeDonuts();" in source and "donutCharts.add(chart);" in source


def test_loaders_ignore_answers_of_older_requests() -> None:
    assert "_recordsSeq" in _js("energie-langzeit.js")
    wetter = _js("wetter.js")
    assert "_daylengthSeq" in wetter and "_longtermSeq" in wetter


def test_the_energy_heatmap_is_emptied_on_an_http_error() -> None:
    assert "this.heatmap = {rows: [], max_value: 0};" in _js("energiedashboard.js")


# ---------------------------------------------------------------- Zweite Runde: B-N8, B-N9, B-N10, B-N16, D-N8, D-N10, D-N12, F-N4



def test_non_finite_numbers_in_the_compact_body_are_a_400_not_a_500(client) -> None:
    from app.main import index

    index.get_or_create_entity("sensor.pytest_compact_nan", "sensor", "measurement", "W")
    kopf = {"Content-Type": "application/json"}
    for body in (
        '{"start_ts": NaN, "end_ts": 10, "target_resolution": "1h"}',
        '{"start_ts": 0, "end_ts": Infinity, "target_resolution": "1h"}',
    ):
        response = client.post("/entities/sensor.pytest_compact_nan/rows/compact/preview", content=body, headers=kopf)
        assert response.status_code == 400, body


def test_the_outlier_rate_recalculation_runs_under_the_entity_lock() -> None:
    from pathlib import Path

    source = (Path(ai_tools.__file__).parent / "main.py").read_text(encoding="utf-8")
    body = source[source.index("def entity_outlier_rate"):][:900]
    assert "storage_coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS)" in body


def test_marked_value_routes_wait_only_a_limited_time_for_the_entity_lock() -> None:
    from pathlib import Path

    source = (Path(ai_tools.__file__).parent / "marked_values_routes.py").read_text(encoding="utf-8")
    assert "coordinator.entity(entity_id):" not in source
    assert source.count("coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS)") == 3


def test_times_are_shortened_without_cutting_the_am_pm_suffix() -> None:
    from app import formats, formatting

    moment = datetime(2026, 12, 2, 15, 41, 7, tzinfo=TZ).timestamp()
    token = formats.current_format.set("en-US")
    try:
        assert formatting.format_time_short(moment, TZ) == "3:41 PM"
        assert formatting.format_day_month_timestamp(moment, TZ) == "12/02"
    finally:
        formats.current_format.reset(token)
    token = formats.current_format.set("de-DE")
    try:
        assert formatting.format_time_short(moment, TZ) == "15:41"
    finally:
        formats.current_format.reset(token)


def test_the_ha_cache_key_contains_the_custom_dates() -> None:
    from app.import_routes import ImportService

    token = ImportService._range_token
    assert token("max", "2026-01-01", "2026-02-01") == "max"
    assert token("custom", "2026-01-01", "2026-02-01") != token("custom", "2026-03-01", "2026-04-01")
    key = ImportService._ha_cache_key
    assert key("raw", "hour", token("custom", "a", "b")) != key("raw", "hour", token("custom", "a", "c"))


def test_an_inch_counter_is_not_labelled_mm() -> None:
    from app import wetter_routes

    class FakeIndex:
        def get_entity(self, entity_id):
            return {"sensor.zoll": {"unit": "in"}, "sensor.ohne": {"unit": None}}.get(entity_id)

    class FakeDeps:
        index = FakeIndex()

    service = wetter_routes.WetterService.__new__(wetter_routes.WetterService)
    service.deps = FakeDeps()
    assert service._amount_unit("sensor.zoll") == "in"
    assert service._amount_unit("sensor.ohne") == "mm"
    assert service._amount_unit("sensor.unbekannt") == "mm"


def test_a_missing_temperature_is_not_reported_as_missing_precipitation() -> None:
    from pathlib import Path

    source = (Path(ai_tools.__file__).parent / "wetter_routes.py").read_text(encoding="utf-8")
    assert source.count('tr("Kein Niederschlag zugeordnet.") if metric == "precip" else tr("Noch nicht eingerichtet")') >= 3


def test_a_failed_silent_reload_clears_a_stuck_loading_state() -> None:
    assert _js("pages", "entity_detail.js").count("requestId === this._requestId && (!silent || this.loading)") == 2
    chart = _js("pages", "chart_editor.js").split("if (requestId !== this._requestId) return;\n          if (!result.data) {", 1)[1]
    assert "if (!silent || this.loading) {\n              this.loading = false;" in chart[:300]
