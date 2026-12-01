"""Code-Review 2026-11-30, Energie/Wetter/Import/Demo (D-M3 bis D-M14), soweit sie nicht in den Import-Testdateien stehen."""

from __future__ import annotations

import datetime as _dt
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

try:
    from test_energiedashboard_flow import TZ as FLOW_TZ
    from test_energiedashboard_flow import _Anlage, _FesteUhr, _ts, ed, hotbuffer
    from test_energiedashboard_flow import _gauge, _mit_speicher
    from app import import_routes
    from app import wetter_analysis as analysis
    from app.storage import symcon_import
    from app.storage.coordinator import StorageCoordinator
    from app.storage.index import Index
    from app.storage.query import DailyPoint

    _AVAILABLE = True
except ImportError:  # pragma: no cover
    _AVAILABLE = False

pytestmark = pytest.mark.skipif(not _AVAILABLE, reason="pyarrow fehlt")


@pytest.fixture
def tmp():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


# ---------------------------------------------------------------- D-M3: Lücke gehört zum Netzbezug-Preis


def test_a_price_gap_of_the_pv_self_consumption_is_not_shown_as_the_grid_price_gap(monkeypatch, tmp: Path) -> None:
    """PV-Strom wird mit dem Netzbezug-Preis bewertet („Einsparung“). Fehlt der Preis zur Erzeugungszeit, aber nicht zur
    Bezugszeit, gehört die Lücke nicht zum Netzbezug und darf dessen Chip und Ø-Preis nicht verfälschen."""
    a = _Anlage(tmp)
    a.zaehler("sensor.netz", (0, 100.0), (17, 100.0), (18, 103.0), (23, 103.0))
    a.zaehler("sensor.pv", (0, 500.0), (6, 500.0), (10, 510.0), (23, 510.0))
    a.index.set_entity_hourly_rollup("sensor.netz", True)
    a.index.set_entity_hourly_rollup("sensor.pv", True)
    a.index.get_or_create_entity("sensor.preis", "sensor", "measurement", "EUR/kWh")
    for stunde in range(12, 24):  # der Preis ist erst ab 12 Uhr bekannt (stündliche Werte)
        hotbuffer.append(tmp, "sensor.preis", _ts(stunde), 0.30, FLOW_TZ)
        a.index.record_write("sensor.preis", _ts(stunde))
    config = ed._empty_config()
    config["netzbezug"] = "sensor.netz"
    config["erzeuger"] = [{"entity_id": "sensor.pv", "name": "PV"}]
    config["kosten"] = {"preis_netzbezug": "sensor.preis"}
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    try:
        kpi = a.service.compute_flow(config, "day", -1)["kpi"]
        assert kpi["netzbezug_cost"] == pytest.approx(3 * 0.30, abs=0.01)
        assert [gap["key"] for gap in kpi["kosten_luecke"]] == []
        assert kpi["netzbezug_avg_price"] == pytest.approx(0.30, abs=0.001)
    finally:
        a.close()


# ---------------------------------------------------------------- D-M4: Ø-Ladezustand zeitgewichtet


def test_the_mean_state_of_charge_of_the_running_month_is_not_pulled_by_todays_hourly_buckets(monkeypatch, tmp: Path) -> None:
    a, config = _mit_speicher(tmp, [{"name": "Speicher", "soc_entity_id": "sensor.soc", "capacity_kwh": 10.0}])
    # Vom 1. bis 15. März 100 %, am 16. (heute, bis 12 Uhr) 0 %.
    _gauge(a, "sensor.soc", "%", (-14 * 24, 100.0), (23, 100.0), (24, 0.0), (36, 0.0))
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    try:
        soc = a.service.compute_flow(config, "month", 0)["kpi"]["speicher_soc"]
        # Zeitgewichtet: 15 Tage zu 100 %, ein halber Tag zu 0 % → rund 97 %. Die Mittelung über die stündlichen
        # Buckets von heute ergab vorher rund 56 %.
        assert soc > 90
    finally:
        a.close()


# ---------------------------------------------------------------- D-M5: Regensensor, trockene Vorjahresabschnitte


def test_dry_months_of_earlier_years_count_as_zero_with_a_rain_switch() -> None:
    today = _dt.date(2025, 6, 15)
    # Regensensor ein/aus: nur ein Wechseltag im Mai 2024; alle anderen Monate haben keine Zeile (trocken).
    daily = {_dt.date(2024, 5, 3): 40.0, _dt.date(2025, 5, 4): 30.0}
    archive_start = _dt.date(2024, 1, 1)
    months = analysis.precipitation(daily, today, 1.0, hold_to_end=True, archive_start=archive_start)["months"]
    march = months[2]
    assert march["previous"] == 0.0  # 2024 war im Archiv, ohne Wechsel → trocken, nicht unbekannt
    without = analysis.precipitation(daily, today, 1.0)["months"][2]
    assert without["previous"] is None  # ohne Regensensor-Modus bleibt es unbekannt


# ---------------------------------------------------------------- D-M6: Heizen mit °F-Sensor


def test_series_in_fahrenheit_and_kelvin_are_converted_to_celsius() -> None:
    day = DailyPoint(day_start=0.0, value=50.0, min_value=41.0, max_value=59.0)
    (celsius,) = analysis.series_to_celsius([day], "°F")
    assert (celsius.value, celsius.min_value, celsius.max_value) == pytest.approx((10.0, 5.0, 15.0))
    (kelvin,) = analysis.series_to_celsius([DailyPoint(day_start=0.0, value=283.15)], "K")
    assert kelvin.value == pytest.approx(10.0)
    plain = [DailyPoint(day_start=0.0, value=7.0)]
    assert analysis.series_to_celsius(plain, "°C") is plain


# ---------------------------------------------------------------- D-M14: Zahlen im Setup


@pytest.mark.parametrize("text", ["nan", "NaN", "inf", "-inf", "Infinity", "abc", ""])
def test_the_setup_rejects_values_that_are_not_finite_numbers(text: str) -> None:
    assert ed._parse_float(text) is None


def test_the_setup_still_accepts_normal_numbers_with_comma_or_point() -> None:
    assert ed._parse_float("0,29") == pytest.approx(0.29)
    assert ed._parse_float(" 12.5 ") == pytest.approx(12.5)
    assert ed._parse_float("-3") == -3.0  # negative Preise sind bei dynamischen Tarifen möglich


# ---------------------------------------------------------------- D-M12: Upload-Fehler und Scan-Cache


class _Templates:
    def TemplateResponse(self, request, template_name, context):  # noqa: N802
        return template_name, context


@pytest.fixture
def import_service(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    deps = import_routes.ImportDependencies(
        data_dir=tmp_path, tz=ZoneInfo("Europe/Berlin"), index=index, coordinator=StorageCoordinator(),
        templates=_Templates(), app_root_context=None, reports_context=None,
        run_storage_reconciliation=lambda **kwargs: {},
        symcon_import_dir=tmp_path / "symcon", csv_import_dir=tmp_path / "csv",
        symcon_names_path=tmp_path / "names.json", symcon_source_meta_path=tmp_path / "meta.json",
        symcon_scan_cache_path=tmp_path / "scan.json",
    )
    yield import_routes.ImportService(replace(deps)), tmp_path
    index.close()


def test_an_unexpected_upload_error_is_reported_and_the_old_scan_cache_is_dropped(import_service, monkeypatch) -> None:
    service, tmp_path = import_service
    (tmp_path / "scan.json").write_text("{}", encoding="utf-8")
    with service._scan_cache.lock:
        service._scan_cache.variables = ["alt"]

    def full_disk(*args, **kwargs):
        raise OSError("Platte voll")

    monkeypatch.setattr(symcon_import, "extract_zip", full_disk)
    tmp_zip = tmp_path / "upload.zip"
    tmp_zip.write_bytes(b"x")
    service._run_upload_background(tmp_zip, {})
    for _ in range(100):
        with service._upload_progress.lock:
            if not service._upload_progress.running:
                break
        time.sleep(0.05)

    assert service._upload_progress.phase == "error"
    assert "Platte voll" in service._upload_progress.error
    assert not (tmp_path / "scan.json").exists()
    assert service._scan_cache.variables is None


# ---------------------------------------------------------------- D-M9: Demo „Ergänzen“ deterministisch je Kalendertag


def test_the_demo_weather_and_cycles_of_a_day_do_not_change_between_runs() -> None:
    import random

    from app import demo_generation as dg

    tz = ZoneInfo("Europe/Berlin")
    start = _dt.datetime(2026, 11, 20, tzinfo=tz)
    end = _dt.datetime(2026, 12, 1, 12, tzinfo=tz)
    first = dg.WeatherContext(start, end, random.Random(1))
    second = dg.WeatherContext(start, end, random.Random(2))
    assert first._cloud == second._cloud and first._temp_offset == second._temp_offset
    # Der Lauf von „Ergänzen“ beginnt später, das Wetter eines gemeinsamen Tages bleibt gleich.
    later = dg.WeatherContext(_dt.datetime(2026, 11, 28, tzinfo=tz), end, random.Random(3))
    assert later._cloud["2026-12-01"] == pytest.approx(first._cloud["2026-12-01"], abs=1e-6)
    schedule_a = dg.build_appliance_schedules(start, end, random.Random(1))
    schedule_b = dg.build_appliance_schedules(_dt.datetime(2026, 11, 28, tzinfo=tz), end, random.Random(2))
    assert schedule_a["herd"]["2026-12-01"] == schedule_b["herd"]["2026-12-01"]


# ---------------------------------------------------------------- D-M11: Import schreibt unter Entitätssperren


def test_the_symcon_import_does_not_hold_the_global_lock_while_it_writes(import_service, monkeypatch) -> None:
    service, tmp_path = import_service
    coordinator = service.deps.coordinator
    seen: list[bool] = []

    def import_variable(data_dir, index, variable, target, *args, **kwargs):
        # Während des Schreibens darf ein anderer Thread eine ANDERE Entität sperren; die globale Sperre hätte ihn
        # ausgesperrt (Code-Review D-M11).
        result: list[bool] = []

        def other() -> None:
            try:
                with coordinator.entity("sensor.andere", timeout=0.5):
                    result.append(True)
            except Exception:  # noqa: BLE001
                pass

        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        seen.append(bool(result))
        raise ValueError("kein echter Import")

    monkeypatch.setattr(symcon_import, "import_variable", import_variable)
    monkeypatch.setattr(service, "_symcon_associations", lambda _id: None)
    service.deps.index.get_or_create_entity("sensor.ziel", "sensor", "measurement", "W")
    variable = symcon_import.SymconVariable(
        variable_id="1", files=[], row_count=1, skipped_rows=0, first_ts=0.0, last_ts=1.0,
        min_value=0.0, max_value=1.0, readable=True,
    )
    service._run_import_background([(variable, "sensor.ziel", 1.0)])
    for _ in range(100):
        with service._import_progress.lock:
            if not service._import_progress.running:
                break
        time.sleep(0.05)
    assert seen == [True]


# ---------------------------------------------------------------- Fund der Sichtprüfung: Bericht ohne Abweichung


def test_the_report_template_copes_with_a_row_without_delta() -> None:
    """Am Monatsersten (ein einziger Tag, Einspeisung 0) ist der Ø 0 und die Abweichung None: Die Vorlage rechnete
    `None >= 0` und der Bericht endete mit HTTP 500."""
    service = ed.EnergieDashboardService.__new__(ed.EnergieDashboardService)
    zeilen = service._strongest_weakest_row(
        {1.0: 0.0}, {1.0: 5.0}, {1.0: 5.0}, False, ZoneInfo("Europe/Berlin"),
    )
    assert zeilen["best"]["delta"] is None and zeilen["worst"]["delta"] is None
    from _paths import TEMPLATES

    template = (TEMPLATES / "_energiedashboard_report.html").read_text(encoding="utf-8")
    assert "row.best.delta is not none" in template and "row.worst.delta is not none" in template
