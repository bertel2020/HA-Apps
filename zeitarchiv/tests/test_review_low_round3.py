"""Code-Review 2026-11-30, dritte Runde Niedrig-Befunde (B-N3, B-N7, B-N12, F-N11)."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from _paths import ADDON
from app import ai_settings, ai_tools
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
APP = ADDON / "app"


def test_counter_coverage_in_the_hour_period_counts_five_minute_buckets() -> None:
    start = datetime(2026, 5, 1, 10, 0, tzinfo=TZ)
    end = datetime(2026, 5, 1, 11, 0, tzinfo=TZ)
    assert ai_tools._expected_buckets("minute", start, end) == 60
    assert ai_tools._expected_buckets("minute", start, end, step=300) == 12  # B-N3


def test_ai_settings_revision_only_counts_real_changes(tmp_path) -> None:
    index = Index(tmp_path / "index.sqlite")
    kwargs = {"enabled": True, "scope": "all", "entities": ["sensor.a"], "exclude_presence": False}
    first = ai_settings.save(index, **kwargs)
    rev = ai_settings.config_rev(index)
    again = ai_settings.save(index, **kwargs)  # Autosave mit denselben Werten
    assert ai_settings.config_rev(index) == rev
    assert again.enabled == first.enabled
    ai_settings.save(index, **{**kwargs, "enabled": False})
    assert ai_settings.config_rev(index) == rev + 1
    index.close()


def test_set_settings_writes_all_or_nothing(tmp_path) -> None:
    index = Index(tmp_path / "index.sqlite")
    index.set_settings({"a": "1", "b": "2"})
    assert (index.get_setting("a"), index.get_setting("b")) == ("1", "2")
    index.close()


def test_ai_route_only_locks_known_entities() -> None:
    source = (APP / "ai_routes.py").read_text(encoding="utf-8")
    assert "deps.index.get_entity(item) is not None" in source  # B-N7


def test_nav_drawer_is_a_dialog_and_pickers_announce_their_state() -> None:
    nav = (APP / "templates" / "_topnav.html").read_text(encoding="utf-8")
    assert 'role="dialog"' in nav and "@keydown.escape.window" in nav and ":inert" in nav  # F-N11
    assert 'x-ref="drawerBurger"' in nav and "$refs.drawerBurger.focus()" in nav  # Fokus kehrt zum Burger zurück
    script = (APP / "static" / "js" / "dd-picker.js").read_text(encoding="utf-8")
    assert "aria-expanded" in script and "aria-haspopup" in script and "'listbox'" in script


def test_export_buckets_stay_one_hour_across_the_autumn_clock_change() -> None:

    from datetime import timezone

    from app import export_data

    # 25.10.2026: 02:00–03:00 gibt es zweimal (MESZ, dann MEZ).
    first = datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc).timestamp()   # 02:30 MESZ
    second = datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc).timestamp()  # 02:30 MEZ
    for ts in (first, second):
        start, end = export_data._bucket_bounds(ts, "hour", TZ)
        assert end - start == 3600 and start <= ts < end  # B-N13
    start, end = export_data._bucket_bounds(first, "minute", TZ)
    assert end - start == 60
    day_start, day_end = export_data._bucket_bounds(first, "day", TZ)
    assert day_end - day_start == 25 * 3600


def test_chart_create_and_update_share_one_validation() -> None:
    source = (ADDON / "app" / "main.py").read_text(encoding="utf-8")
    assert source.count("_validate_chart_body(body)") == 2  # B-N19
    assert source.count("Ungültige Donut-Aggregation") == 1


def test_no_template_puts_a_translated_label_into_a_js_string() -> None:
    """F-N12: Ein Apostroph in der Übersetzung (fr: „Aujourd'hui“) beendet sonst den JS-String im onclick."""
    import re

    offenders = []
    for path in sorted((ADDON / "app" / "templates").glob("*.html")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"selectDD(?:Option|Request)\('[^']*', *'[^']*(?:\{\{[^}]*\}\})?[^']*', *'\{\{", line):
                offenders.append(f"{path.name}:{number}")
    assert offenders == []


def test_texts_from_the_i18n_review_are_translated() -> None:
    import json

    from app.i18n import translate

    catalog = json.loads((ADDON / "app" / "i18n" / "en.json").read_text(encoding="utf-8"))["app"]
    for text in (
        "Unbekannt", "Lokaler Prozesspuffer", "Nicht angefordert", "Preis Netzbezug", "Preis Einspeisung",
        "CO2-Faktor Netzbezug", "Demo-Daten sind bereits aktuell — nichts zu ergänzen.",
    ):
        assert text in catalog, text
    assert translate("Abgebrochen: {error}", "en", error="x") == "Aborted: x"
    assert translate("Nicht in kWh: {items}", "en", items="a, b") == "Not in kWh: a, b"


def test_load_profile_places_hours_by_timestamp() -> None:
    """D-N2: Eine fehlende Stunde lässt ihre Zelle leer, statt spätere Werte nach links zu schieben."""
    from types import SimpleNamespace

    from app.energiedashboard_routes import EnergieDashboardService  # noqa: PLC0415

    service = object.__new__(EnergieDashboardService)
    service.deps = SimpleNamespace(tz=TZ)
    start = datetime(2026, 5, 1, 0, 0, tzinfo=TZ)
    stamps = [datetime(2026, 5, 1, hour, tzinfo=TZ).timestamp() for hour in (0, 1, 5, 6)]  # 2–4 Uhr fehlen
    flow = {
        "kpi_series": {"verbrauch": [1.0, 3.0, 4.0, 8.0]}, "verbrauch_bucket_ts": stamps,
        "window_start_ts": start.timestamp(),
    }
    service.compute_flow = lambda *args, **kwargs: flow
    rows = service.compute_heatmap({}, days=1)["rows"]
    assert rows[0]["hours"][:8] == [1.0, 2.0, None, None, None, 1.0, 4.0, None]


def test_custom_import_range_uses_calendar_days_of_the_installation() -> None:
    """D-N7: „1.12. bis 1.12.“ ist der lokale Tag, nicht der UTC-Tag (der in Berlin um 1 Uhr beginnt)."""
    from datetime import timezone

    from app.route_support import custom_range_bounds

    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    start, end = custom_range_bounds("2026-12-01", "2026-12-01", TZ, now, 30)
    assert start == datetime(2026, 11, 30, 23, 0, tzinfo=timezone.utc)
    assert end == datetime(2026, 12, 1, 23, 0, tzinfo=timezone.utc)
    # Sommerzeit: der lokale Tag beginnt zwei Stunden vor UTC-Mitternacht.
    start, _ = custom_range_bounds("2026-07-01", "2026-07-02", TZ, now, 30)
    assert start == datetime(2026, 6, 30, 22, 0, tzinfo=timezone.utc)
    # Ende nie nach „jetzt“, ungültige Eingaben fallen auf die Vorgabe zurück.
    _, end = custom_range_bounds("2026-12-01", "2027-01-01", TZ, now, 30)
    assert end == now
    start, end = custom_range_bounds("kaputt", "", TZ, now, 30)
    assert (end, now - start) == (now, timedelta(days=30))


def test_stale_upload_files_are_removed_at_startup(tmp_path) -> None:
    from app.import_routes import remove_stale_upload_files

    for name in ("_symcon_upload.zip", "_symcon_upload.zip.part", "_csv_upload", "_csv_upload.part", "index.sqlite"):
        (tmp_path / name).write_bytes(b"x")
    assert remove_stale_upload_files(tmp_path) == 4  # D-N13
    assert [path.name for path in tmp_path.iterdir()] == ["index.sqlite"]
    assert remove_stale_upload_files(tmp_path) == 0


def test_max_range_labels_name_the_ten_year_limit() -> None:
    from app import import_routes, influxdb_import_routes

    assert "10 Jahre" in str(import_routes.VM_RANGE_PRESETS["max"])
    assert "10 Jahre" in str(influxdb_import_routes.INFLUX_RANGE_PRESETS["max"])  # D-N7
