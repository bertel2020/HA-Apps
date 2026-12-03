"""Tests für app/influxdb_import_routes.py — Formularauswertung, Kontext,
Verfügbarkeit, Vorschau und Import über die echten Routen mit echtem Index und
Archiv im Temp-Ordner. Nur das HTTP zu InfluxDB ist ersetzt
(``influxdb_import._open_lines``)."""

from __future__ import annotations

import asyncio
import json
import time
import urllib.parse
from dataclasses import replace
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from starlette.requests import Request

from app import import_routes
from app.storage import influxdb_import
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
BASE_MS = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)


class FakeTemplates:
    def TemplateResponse(self, request, template_name, context):  # noqa: N802
        return template_name, context


@pytest.fixture()
def service(tmp_path) -> import_routes.ImportService:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(
        "sensor.demo", domain="sensor", state_class="measurement", unit="W", friendly_name="Demo"
    )
    index.get_or_create_entity(
        "sensor.other", domain="sensor", state_class="measurement", unit="W", friendly_name="Other"
    )
    deps = import_routes.ImportDependencies(
        data_dir=tmp_path, tz=TZ, index=index, coordinator=StorageCoordinator(),
        templates=FakeTemplates(), app_root_context=None, reports_context=None,
        run_storage_reconciliation=lambda **kwargs: {"entity_ids": kwargs["entity_ids"]},
        symcon_import_dir=tmp_path, csv_import_dir=tmp_path,
        symcon_names_path=tmp_path / "names.json",
        symcon_source_meta_path=tmp_path / "meta.json",
        symcon_scan_cache_path=tmp_path / "scan.json",
    )
    return import_routes.ImportService(replace(deps))


def _endpoint(service, path: str, method: str):
    from fastapi import APIRouter

    router = service.router() if hasattr(service, "router") else APIRouter()
    return next(r.endpoint for r in router.routes if r.path == path and method in r.methods)


def _request(path: str, fields: list[tuple[str, str]], method: str = "POST") -> Request:
    body = urllib.parse.urlencode(fields).encode()
    delivered = False

    async def receive():
        nonlocal delivered
        if delivered:
            return {"type": "http.request", "body": b"", "more_body": False}
        delivered = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request({
        "type": "http", "method": method, "path": path,
        "headers": [
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode()),
        ],
    }, receive)


def _fake_influx(monkeypatch, handler) -> list[urllib.request.Request]:
    seen: list = []

    def fake(request, verify_tls=True):
        seen.append((request, verify_tls))
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)
        return iter(handler(params, request).splitlines())

    monkeypatch.setattr(influxdb_import, "_open_lines", fake)
    return seen


def _history(params, request) -> bytes:
    query = params["q"][0]
    if "count(" in query:
        return json.dumps({"results": [{"series": [
            {"name": "W", "tags": {"domain": "sensor", "entity_id": "demo"}, "columns": ["time", "count"], "values": [[0, 3]]}
        ]}]}).encode()
    if "first(" in query or "last(" in query:
        stamp = BASE_MS if "first(" in query else BASE_MS + 120_000
        return json.dumps({"results": [{"series": [
            {"name": "W", "tags": {"domain": "sensor", "entity_id": "demo"}, "columns": ["time", "first"], "values": [[stamp, 1.0]]}
        ]}]}).encode()
    if "'demo'" in query:
        return json.dumps({"results": [{"series": [{"name": "W", "columns": ["time", "value"], "values": [
            [BASE_MS + i * 60_000, 10.0 + i] for i in range(3)
        ]}]}]}).encode()
    return b""


FORM = [
    ("entity_ids", "sensor.demo"), ("range_preset", "max"), ("base_url", "http://influx:8086"),
    ("database", "ha"), ("username", "roberto"), ("password", "geheim"), ("verify_tls", "on"),
]


def test_context_defaults_and_certificate_check_is_on(service) -> None:
    context = service._influx.context()
    assert context["influx_base_url"] == influxdb_import.DEFAULT_BASE_URL
    assert context["influx_database"] == influxdb_import.DEFAULT_DATABASE
    assert context["influx_verify_tls"] is True
    assert context["influx_availability_checked"] is False
    assert {e["entity_id"] for e in context["influx_entities"]} == {"sensor.demo", "sensor.other"}


def test_availability_passes_the_form_through_and_the_cache_never_holds_the_password(service, monkeypatch) -> None:
    seen = _fake_influx(monkeypatch, _history)
    endpoint = _endpoint(service, "/import/influxdb/availability", "POST")
    template, context = asyncio.run(endpoint(_request("/import/influxdb/availability", FORM)))

    assert template == "_influxdb_import_section.html"
    row = next(e for e in context["influx_entities"] if e["entity_id"] == "sensor.demo")
    assert row["has_data"] is True and row["available_count"].startswith("3")
    assert next(e for e in context["influx_entities"] if e["entity_id"] == "sensor.other")["has_data"] is None
    assert context["influx_username"] == "roberto"
    assert "geheim" not in json.dumps(context, default=str)
    assert "geheim" not in repr(service._influx._availability)
    # Zugangsdaten gehen nur im Header, Datenbank und Zertifikatsschalter kommen an.
    request, verify_tls = seen[0]
    assert request.get_header("Authorization") is not None and "geheim" not in request.full_url
    assert "db=ha" in request.full_url and verify_tls is True


def test_a_failed_availability_check_is_shown_and_kept(service, monkeypatch) -> None:
    def broken(params, request):
        raise influxdb_import.InfluxApiError("InfluxDB nicht erreichbar: weg")

    monkeypatch.setattr(influxdb_import, "_open_lines", lambda request, verify_tls=True: broken(None, request))
    endpoint = _endpoint(service, "/import/influxdb/availability", "POST")
    _, context = asyncio.run(endpoint(_request("/import/influxdb/availability", FORM)))
    assert "weg" in context["influx_availability_error"]
    assert service._influx.context(config=service._influx._config(_FormFrom(FORM)))["influx_availability_error"]


class _FormFrom:
    def __init__(self, fields):
        self._fields = fields

    def get(self, key, default=None):
        return next((v for k, v in reversed(self._fields) if k == key), default)

    def getlist(self, key):
        return [v for k, v in self._fields if k == key]


def test_availability_without_a_marked_entity_asks_for_one(service, monkeypatch) -> None:
    seen = _fake_influx(monkeypatch, _history)
    endpoint = _endpoint(service, "/import/influxdb/availability", "POST")
    _, context = asyncio.run(endpoint(_request("/import/influxdb/availability", [("range_preset", "max")])))
    assert context["influx_availability_error"] and seen == []


def test_dry_run_plans_without_writing(service, monkeypatch, tmp_path) -> None:
    _fake_influx(monkeypatch, _history)
    endpoint = _endpoint(service, "/import/influxdb/dry-run", "POST")
    template, context = asyncio.run(endpoint(_request("/import/influxdb/dry-run", FORM)))
    assert template == "_influxdb_import_dry_run.html" and not context["errors"]
    (item,) = context["items"]
    assert item["entity_id"] == "sensor.demo" and item["plan"].rows_to_import + item["plan"].rows_to_merge == 3
    # Eine Vorschau erzeugt keinen Importbericht und schreibt kein Archiv.
    assert not [p for p in tmp_path.rglob("*.json") if "influxdb" in p.read_text(encoding="utf-8")]
    assert service.deps.index.get_entity("sensor.demo") is not None


def test_dry_run_reports_unknown_entities_and_fetch_errors(service, monkeypatch) -> None:
    def broken(request, verify_tls=True):
        raise influxdb_import.InfluxApiError("database not found")

    monkeypatch.setattr(influxdb_import, "_open_lines", broken)
    endpoint = _endpoint(service, "/import/influxdb/dry-run", "POST")
    _, context = asyncio.run(endpoint(_request(
        "/import/influxdb/dry-run", [*FORM, ("entity_ids", "sensor.gibtsnicht")]
    )))
    assert context["items"] == []
    assert any("sensor.gibtsnicht" in e for e in context["errors"])
    assert any("sensor.demo" in e and "database not found" in e for e in context["errors"])


def test_start_imports_entity_by_entity_and_writes_a_report_without_the_password(service, monkeypatch, tmp_path) -> None:
    _fake_influx(monkeypatch, _history)
    endpoint = _endpoint(service, "/import/influxdb/start", "POST")
    template, _ = asyncio.run(endpoint(_request("/import/influxdb/start", FORM)))
    assert template == "_job_progress.html"

    progress = service._influx._progress
    for _ in range(100):
        stand = progress.snapshot()
        if not stand["running"]:
            break
        time.sleep(0.05)
    assert stand["result"]["errors"] == []
    (item,) = stand["result"]["items"]
    assert item["entity_id"] == "sensor.demo"
    assert item["result"].rows_imported + item["result"].rows_merged == 3

    reports = sorted(tmp_path.rglob("*.json"))
    texts = [p.read_text(encoding="utf-8") for p in reports if "influxdb" in p.read_text(encoding="utf-8")]
    assert texts, "kein Importbericht der Quelle influxdb gefunden"
    assert all("geheim" not in t for t in texts)
    assert any('"base_url": "http://influx:8086"' in t and '"database": "ha"' in t for t in texts)


def test_start_without_entities_returns_the_message_instead_of_a_job(service) -> None:
    endpoint = _endpoint(service, "/import/influxdb/start", "POST")
    template, context = asyncio.run(endpoint(_request("/import/influxdb/start", [("range_preset", "max")])))
    assert template == "_influxdb_import_result.html" and context["errors"]


def test_progress_endpoint_is_silent_before_any_run(service) -> None:
    endpoint = _endpoint(service, "/import/influxdb/progress", "GET")
    response = endpoint(_request("/import/influxdb/progress", [], method="GET"))
    assert response.body == b""


# ------------------------------------------------------------ Verbindungstest


def test_connection_check_shows_version_database_and_never_the_password(service, monkeypatch) -> None:
    calls = []

    def fake(base_url, database, auth, verify_tls=True):
        calls.append((base_url, database, auth, verify_tls))
        return "1.8.10", ["sensor", "switch"]

    monkeypatch.setattr(influxdb_import, "check_connection", fake)
    monkeypatch.setattr(influxdb_import, "fetch_retention_policies", lambda *args, **kwargs: [])
    endpoint = _endpoint(service, "/import/influxdb/connection", "POST")
    template, context = asyncio.run(endpoint(_request("/import/influxdb/connection", FORM)))
    assert template == "_connection_check_result.html" and context["ok"] is True
    assert "1.8.10" in context["message"] and "ha" in context["message"] and "2" in context["message"]
    assert "geheim" not in json.dumps(context)
    assert calls == [("http://influx:8086", "ha", ("roberto", "geheim"), True)]


def test_connection_check_reports_the_error_text(service, monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise influxdb_import.InfluxApiError("Die Datenbank wurde nicht gefunden")

    monkeypatch.setattr(influxdb_import, "check_connection", fail)
    endpoint = _endpoint(service, "/import/influxdb/connection", "POST")
    template, context = asyncio.run(endpoint(_request("/import/influxdb/connection", FORM)))
    assert context == {"ok": False, "message": "Die Datenbank wurde nicht gefunden"}


def test_vm_connection_check_uses_the_form_address(service, monkeypatch) -> None:
    from app.storage import vm_import

    seen = []
    monkeypatch.setattr(vm_import, "check_connection", lambda base_url: seen.append(base_url) or 7)
    endpoint = _endpoint(service, "/import/vm/connection", "POST")
    template, context = asyncio.run(endpoint(_request("/import/vm/connection", [("base_url", "http://vm:8428")])))
    assert seen == ["http://vm:8428"] and context["ok"] is True and "7" in context["message"]

    def fail(base_url):
        raise vm_import.VmApiError("VictoriaMetrics nicht erreichbar: refused")

    monkeypatch.setattr(vm_import, "check_connection", fail)
    template, context = asyncio.run(endpoint(_request("/import/vm/connection", [])))
    assert context["ok"] is False and "nicht erreichbar" in context["message"]


# ------------------------------------------------------------ Abschnitte großer Entitäten

MONTHS = ((2026, 1), (2026, 2), (2026, 3))


def _stamp(year: int, month: int, minute: int) -> int:
    return int(datetime(year, month, 15, 12, minute, tzinfo=timezone.utc).timestamp() * 1000)


def _sectioned(on_history=None):
    """Drei Monate mit je drei Punkten; die Zählabfrage meldet je Monat drei Punkte."""

    def handler(params, request) -> bytes:
        query = params["q"][0]
        if "GROUP BY time(1d)" in query:
            return json.dumps({"results": [{"series": [{"name": "W", "columns": ["time", "count"], "values": [
                [int(datetime(y, m, 15, tzinfo=timezone.utc).timestamp() * 1000), 3] for y, m in MONTHS
            ]}]}]}).encode()
        if "'demo'" in query:
            low = int(query.split("time >= ")[1].split("ms")[0])
            high = int(query.split("time < ")[1].split("ms")[0])
            if on_history:
                on_history(low)
            rows = [[_stamp(y, m, i), 10.0 + i] for y, m in MONTHS for i in range(3) if low <= _stamp(y, m, i) < high]
            return json.dumps({"results": [{"series": [{"name": "W", "columns": ["time", "value"], "values": rows}]}]}).encode()
        return b""

    return handler


def _run_import(service, fields=FORM):
    endpoint = _endpoint(service, "/import/influxdb/start", "POST")
    asyncio.run(endpoint(_request("/import/influxdb/start", fields)))
    progress = service._influx._progress
    for _ in range(200):
        stand = progress.snapshot()
        if not stand["running"]:
            return stand["result"]
        time.sleep(0.05)
    raise AssertionError("Import lief nicht durch")


def test_a_large_history_is_imported_in_sections_and_nothing_is_lost(service, monkeypatch) -> None:
    monkeypatch.setattr(influxdb_import, "SECTION_TARGET_ROWS", 4)
    seen = _fake_influx(monkeypatch, _sectioned())
    result = _run_import(service)

    assert result["errors"] == []
    (item,) = result["items"]
    assert item["sections"] == 3
    assert item["result"].imported_months == ["2026-01", "2026-02", "2026-03"]
    assert item["result"].rows_imported == 9 and item["result"].skipped_months == []
    # Gelesen wurde je Abschnitt, nicht die ganze Historie in einem Zug.
    history_queries = [r.full_url for r, _ in seen if "time+%3E%3D" in r.full_url and "GROUP+BY+time" not in r.full_url]
    assert len(history_queries) >= 3


def test_each_section_writes_under_the_entity_lock_not_the_global_one(service, monkeypatch) -> None:
    monkeypatch.setattr(influxdb_import, "SECTION_TARGET_ROWS", 4)
    _fake_influx(monkeypatch, _sectioned())
    coordinator = service.deps.coordinator
    entity_calls, original = [], coordinator.entity

    def spy(entity_id):
        entity_calls.append(entity_id)
        return original(entity_id)

    monkeypatch.setattr(coordinator, "entity", spy)
    in_write = []
    original_import = import_routes.symcon_import.import_rows

    def guarded(*args, **kwargs):
        # exclusive() hält auch jede entity()-Sperre an; hier darf der Schreibvorgang nur unter entity() laufen.
        in_write.append(len(entity_calls))
        return original_import(*args, **kwargs)

    monkeypatch.setattr(import_routes.symcon_import, "import_rows", guarded)
    result = _run_import(service)
    assert result["errors"] == []
    assert entity_calls.count("sensor.demo") == 3  # je Abschnitt einmal, dazwischen freigegeben
    assert in_write == [1, 2, 3]


def test_a_small_history_stays_one_section(service, monkeypatch) -> None:
    _fake_influx(monkeypatch, _sectioned())
    result = _run_import(service)
    (item,) = result["items"]
    assert item["sections"] == 1 and item["result"].rows_imported == 9


def test_cancelling_between_sections_keeps_what_is_written_and_marks_the_rest(service, monkeypatch) -> None:
    monkeypatch.setattr(influxdb_import, "SECTION_TARGET_ROWS", 4)
    second_section_start = int(datetime(2026, 2, 1, tzinfo=ZoneInfo("Europe/Berlin")).timestamp() * 1000)

    def cancel_when_second_section_starts(low: int) -> None:
        if low >= second_section_start:
            service._influx._cancel.set()

    _fake_influx(monkeypatch, _sectioned(on_history=cancel_when_second_section_starts))
    result = _run_import(service)

    (item,) = result["items"]
    assert item["result"].imported_months == ["2026-01"]
    assert any("abgebrochen" in e for e in result["errors"])


def test_a_second_run_after_a_cancel_skips_the_written_months_without_duplicates(service, monkeypatch) -> None:
    monkeypatch.setattr(influxdb_import, "SECTION_TARGET_ROWS", 4)
    _fake_influx(monkeypatch, _sectioned())
    first = _run_import(service)
    assert first["errors"] == []
    second = _run_import(service)
    (item,) = second["items"]
    assert item["result"].rows_imported == 0
    assert item["result"].skipped_months == ["2026-01", "2026-02", "2026-03"]


def test_one_failing_section_is_reported_with_its_months_and_the_others_are_written(service, monkeypatch) -> None:
    monkeypatch.setattr(influxdb_import, "SECTION_TARGET_ROWS", 4)
    base = _sectioned()
    feb = int(datetime(2026, 2, 1, tzinfo=ZoneInfo("Europe/Berlin")).timestamp() * 1000)

    def handler(params, request) -> bytes:
        query = params["q"][0]
        if "'demo'" in query and "GROUP BY" not in query:
            low = int(query.split("time >= ")[1].split("ms")[0])
            if low == feb:
                raise influxdb_import.InfluxApiError("InfluxDB meldet: kaputt")
        return base(params, request)

    def fake(request, verify_tls=True):
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)
        return iter(handler(params, request).splitlines())

    monkeypatch.setattr(influxdb_import, "_open_lines", fake)
    result = _run_import(service)
    (item,) = result["items"]
    assert item["result"].imported_months == ["2026-01", "2026-03"]
    assert any("Abschnitt 2/3" in e and "2026-02" in e and "kaputt" in e for e in result["errors"])


def test_the_dry_run_plans_sections_and_sums_them(service, monkeypatch) -> None:
    monkeypatch.setattr(influxdb_import, "SECTION_TARGET_ROWS", 4)
    _fake_influx(monkeypatch, _sectioned())
    endpoint = _endpoint(service, "/import/influxdb/dry-run", "POST")
    _, context = asyncio.run(endpoint(_request("/import/influxdb/dry-run", FORM)))
    assert not context["errors"]
    (item,) = context["items"]
    assert item["sections"] == 3 and item["plan"].rows_to_import + item["plan"].rows_to_merge == 9
    assert item["plan"].months_to_import == ["2026-01", "2026-02", "2026-03"]
    assert "9" in item["available_label"]


def test_the_cancel_route_only_acts_on_a_running_import(service) -> None:
    endpoint = _endpoint(service, "/import/influxdb/cancel", "POST")
    template, context = endpoint(_request("/import/influxdb/cancel", []))
    assert template == "_job_progress.html" and context["cancel_url"] == "import/influxdb/cancel"
    assert not service._influx._cancel.is_set()  # nichts läuft: nichts vorzumerken


# ------------------------------------------------------------ Retention Policy

POLICIES = [
    influxdb_import.RetentionPolicy("autogen", "8736h0m0s", True),
    influxdb_import.RetentionPolicy("infinite", "0s", False),
]


def test_connection_check_offers_the_policies_and_keeps_the_choice(service, monkeypatch) -> None:
    monkeypatch.setattr(influxdb_import, "check_connection", lambda *args, **kwargs: ("1.8.10", ["sensor"]))
    monkeypatch.setattr(influxdb_import, "fetch_retention_policies", lambda *args, **kwargs: POLICIES)
    endpoint = _endpoint(service, "/import/influxdb/connection", "POST")
    _, context = asyncio.run(endpoint(_request("/import/influxdb/connection", [*FORM, ("retention_policy", "infinite")])))
    assert "2 " in context["message"] and "Retention" in context["message"]
    assert context["influx_retention_policy"] == "infinite"
    assert [o["value"] for o in context["influx_retention_options"]] == ["", "autogen", "infinite", "*"]
    assert context["influx_retention_options"][0]["label"].endswith("(autogen)")
    assert "unbegrenzt" in context["influx_retention_options"][2]["label"]
    assert "52 Wochen" in context["influx_retention_options"][1]["label"]
    # Die Liste bleibt beim Neuzeichnen der Sektion erhalten, ohne neue Abfrage
    config = service._influx._config(_FormFrom([*FORM, ("retention_policy", "infinite")]))
    assert [o["value"] for o in service._influx.context(config=config)["influx_retention_options"]] == ["", "autogen", "infinite", "*"]


def test_a_single_policy_offers_no_all_entry_and_a_missing_right_is_tolerated(service, monkeypatch) -> None:
    monkeypatch.setattr(influxdb_import, "check_connection", lambda *args, **kwargs: ("1.8.10", ["sensor"]))
    monkeypatch.setattr(influxdb_import, "fetch_retention_policies", lambda *args, **kwargs: POLICIES[:1])
    endpoint = _endpoint(service, "/import/influxdb/connection", "POST")
    _, context = asyncio.run(endpoint(_request("/import/influxdb/connection", FORM)))
    assert [o["value"] for o in context["influx_retention_options"]] == ["", "autogen"]

    def refused(*args, **kwargs):
        raise influxdb_import.InfluxApiError("keine Berechtigung")

    monkeypatch.setattr(influxdb_import, "fetch_retention_policies", refused)
    _, context = asyncio.run(endpoint(_request("/import/influxdb/connection", FORM)))
    assert context["ok"] is True
    assert [o["value"] for o in context["influx_retention_options"]] == [""]


def test_the_policy_is_part_of_the_availability_key_and_reaches_the_queries(service, monkeypatch) -> None:
    seen = _fake_influx(monkeypatch, _history)
    endpoint = _endpoint(service, "/import/influxdb/availability", "POST")
    asyncio.run(endpoint(_request("/import/influxdb/availability", [*FORM, ("retention_policy", "infinite")])))
    assert seen and all('FROM "infinite"./.*/' in urllib.parse.parse_qs(urllib.parse.urlsplit(r.full_url).query)["q"][0] for r, _ in seen)
    with_policy = service._influx._config(_FormFrom([*FORM, ("retention_policy", "infinite")]))
    without = service._influx._config(_FormFrom(FORM))
    assert with_policy.connection_key() != without.connection_key()
    assert service._influx.context(config=without)["influx_availability_checked"] is False
    assert service._influx.context(config=with_policy)["influx_availability_checked"] is True


def test_a_form_with_more_than_a_thousand_fields_is_accepted(service, monkeypatch) -> None:
    """Code-Review D1: Starlette lehnt Formulare ab 1000 Feldern mit „400 Too many fields“ ab. Bei
    „Alle markieren“ über viele Entitäten schickt der Import je Entität ein Feld."""
    seen = _fake_influx(monkeypatch, _history)
    endpoint = _endpoint(service, "/import/influxdb/availability", "POST")
    fields = FORM + [("entity_ids", f"sensor.demo_{i}") for i in range(1500)]
    _, context = asyncio.run(endpoint(_request("/import/influxdb/availability", fields)))
    assert context is not None and seen is not None


def test_a_cancel_between_two_entities_leaves_a_message(service, monkeypatch) -> None:
    """Code-Review D-M13: Ein Abbruch am Kopf der Schleife (zwischen zwei Entitäten) hinterließ keine Meldung; fehlende
    Entitäten sahen wie ein Erfolg aus."""
    _fake_influx(monkeypatch, _history)
    original = service._influx._item_head

    def cancel_after_the_first_entity(entity_id, span):
        service._influx._cancel.set()  # gesetzt, nachdem die erste Entität fertig ist: der Kopf der Schleife sieht es
        return original(entity_id, span)

    monkeypatch.setattr(service._influx, "_item_head", cancel_after_the_first_entity)
    fields = [f for f in FORM if f[0] != "entity_ids"] + [("entity_ids", "sensor.demo"), ("entity_ids", "sensor.other")]
    result = _run_import(service, fields)

    assert [item["entity_id"] for item in result["items"]] == ["sensor.demo"]
    assert any("abgebrochen" in e for e in result["errors"])


# ------------------------------------------------------------ Reset-Zyklus


def _daily_meter(params, request) -> bytes:
    """Tageszähler: ein Wert je Tag am Abend, fällt jeden zweiten Tag."""
    query = params["q"][0]
    if "count(" in query or "'meter'" not in query:
        return b""
    return json.dumps({"results": [{"series": [{"name": "kWh", "columns": ["time", "value"], "values": [
        [BASE_MS + day * 86_400_000 + 20 * 3_600_000, value]
        for day, value in enumerate([9.0, 11.0, 8.0, 12.0, 7.0, 9.0])
    ]}]}]}).encode()


@pytest.fixture()
def meter(service):
    service.deps.index.get_or_create_entity(
        "sensor.meter", domain="sensor", state_class="total_increasing", unit="kWh", friendly_name="Meter"
    )
    return [("entity_ids", "sensor.meter"), *[f for f in FORM if f[0] != "entity_ids"]]


def _dry_run(service, fields):
    endpoint = _endpoint(service, "/import/influxdb/dry-run", "POST")
    _, context = asyncio.run(endpoint(_request("/import/influxdb/dry-run", fields)))
    assert context["errors"] == []
    (item,) = context["items"]
    return item


def _start(service, fields) -> dict:
    endpoint = _endpoint(service, "/import/influxdb/start", "POST")
    asyncio.run(endpoint(_request("/import/influxdb/start", fields)))
    for _ in range(100):
        stand = service._influx._progress.snapshot()
        if not stand["running"]:
            break
        time.sleep(0.05)
    assert stand["result"]["errors"] == []
    (item,) = stand["result"]["items"]
    return item


def test_the_preview_suggests_the_daily_cycle_and_counts_the_zeros(service, meter, monkeypatch) -> None:
    _fake_influx(monkeypatch, _daily_meter)
    item = _dry_run(service, meter)
    assert item["reset"]["cycle"] == "day" and item["reset"]["added"] == 6
    assert item["plan"].rows_to_import == 12


def test_the_choice_in_the_preview_beats_the_suggestion(service, meter, monkeypatch) -> None:
    _fake_influx(monkeypatch, _daily_meter)
    item = _dry_run(service, [*meter, ("reset_cycle__sensor.meter", "none")])
    assert item["reset"]["cycle"] == "none" and item["reset"]["added"] == 0
    assert item["plan"].rows_to_import == 6


def test_an_entity_that_is_no_counter_gets_no_cycle(service, monkeypatch) -> None:
    _fake_influx(monkeypatch, _history)
    assert "reset" not in _dry_run(service, [*FORM, ("reset_cycle__sensor.demo", "day")])


def test_start_adds_zeros_only_with_a_chosen_cycle(service, meter, monkeypatch) -> None:
    _fake_influx(monkeypatch, _daily_meter)
    item = _start(service, meter)
    assert "reset_cycle" not in item
    assert item["result"].rows_imported + item["result"].rows_merged == 6


def test_start_with_the_daily_cycle_writes_the_zeros_and_reports_them(service, meter, monkeypatch, tmp_path) -> None:
    _fake_influx(monkeypatch, _daily_meter)
    item = _start(service, [*meter, ("reset_cycle__sensor.meter", "day")])
    assert item["reset_cycle"] == "day" and item["zeros_added"] == 6
    assert item["result"].rows_imported + item["result"].rows_merged == 12
    assert any('"zeros_added": 6' in p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.json"))


def test_sections_share_the_period_of_a_yearly_counter(service, meter, monkeypatch) -> None:
    """Über Abschnitte hinweg bekommt ein Jahr nur eine 0."""
    def handler(params, request):
        query = params["q"][0]
        if "'meter'" not in query:
            return b""
        low, high = (int(part.split("ms")[0]) for part in query.replace("< ", ">= ").split("time >= ")[1:3])
        days = [d for d in (0, 40, 80) if low <= BASE_MS + d * 86_400_000 + 43_200_000 < high]
        if "count(" in query:
            values = [[BASE_MS + d * 86_400_000, 1] for d in days]
        else:
            values = [[BASE_MS + d * 86_400_000 + 43_200_000, float(d + 1)] for d in days]
        return json.dumps({"results": [{"series": [{"name": "kWh", "columns": ["time", "value"], "values": values}]}]}).encode()

    _fake_influx(monkeypatch, handler)
    monkeypatch.setattr(influxdb_import, "SECTION_TARGET_ROWS", 1)
    item = _start(service, [*meter, ("reset_cycle__sensor.meter", "year")])
    assert item["sections"] == 3 and item["zeros_added"] == 1
