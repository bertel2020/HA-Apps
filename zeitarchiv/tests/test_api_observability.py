"""Regressionstests für Ingest-Korrelation, Trace-Ergebnis und Capture-TTL."""

from __future__ import annotations

import time

import pytest
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from starlette.requests import Request

from app.api_routes import (  # noqa: E402
    ApiDependencies,
    ApiState,
    EventIn,
    WriteRequest,
    create_api_router,
    expire_entity_trace,
    expire_write_capture,
    schedule_write_capture_expiry,
)
from app import logging_setup  # noqa: E402
from app.logging_setup import (  # noqa: E402
    DEFAULT_LOG_LEVEL,
    configure_logging,
    current_access_mode,
    local_log_lines,
)
from app.storage.coordinator import StorageCoordinator  # noqa: E402


@pytest.fixture(autouse=True)
def _logging_zurueckstellen():
    """configure_logging() ist global — diese Datei schaltet das Access-Log ab,
    um die eigenen Logzeilen ungestört lesen zu können, und ließ es bis
    September 2026 abgeschaltet zurück.

    Aufgefallen ist das erst bei ZG-05, und der Weg dorthin sagt, warum eine
    solche Zusicherung nötig ist: `test_http_middleware.py` (viel später im
    Lauf) erwartet, dass ein 404 im Access-Log landet, und bekam es trotzdem —
    weil irgendein Test dazwischen zufällig `from app.main import …` als
    erstes ausführte und der Modulimport `configure_logging()` erneut aufruft.
    Die Testsuite hing damit an der Reihenfolge, in der Module zum ersten Mal
    importiert werden. Ein Import, der in einer Testdatei dazukommt, kippt sie.

    Deshalb hier: wer globalen Zustand ändert, stellt ihn zurück."""
    vorher = current_access_mode()
    yield
    configure_logging(DEFAULT_LOG_LEVEL, vorher)


class _FakeIngestion:
    def __init__(self, result: str = "written") -> None:
        self.result = result

    def ingest(self, _event, _archive_cache=None) -> str:
        return self.result


class _FakeIndex:
    """Minimaler get_setting/set_setting-Stub für ha_integration.record_seen()
    — der Endpunkt wird hier direkt als Python-Funktion aufgerufen statt über
    FastAPI, wodurch x_zeitarchiv_integration_version nicht None sondern das
    unaufgelöste Header(default=None)-Sentinel ist (truthy) und check_auth()
    daher immer record_seen(deps.index, ...) auslöst."""

    def __init__(self) -> None:
        self._settings: dict[str, str] = {}

    def get_setting(self, key: str) -> str | None:
        return self._settings.get(key)

    def completed_ingest_events(self, event_ids: list[str]) -> dict:
        return {}

    def set_setting(self, key: str, value: str) -> None:
        self._settings[key] = value


def _write_endpoint(state: ApiState, result: str = "written"):
    router = create_api_router(
        ApiDependencies(
            data_dir=Path("/tmp"),
            index=_FakeIndex(),
            tz=ZoneInfo("Europe/Berlin"),
            coordinator=StorageCoordinator(),
            ingestion=_FakeIngestion(result),
            api_token=lambda: "test-token",
            app_version="test",
            collect_notices=lambda: [],
            latest_backup=lambda: None,
        ),
        state,
    )
    route = next(route for route in router.routes if route.path == "/api/write")
    # Der Token wird als Route-Abhängigkeit geprüft (vor der Validierung des Bodys). FastAPI führt sie vor dem
    # Endpunkt aus; hier ersetzt der Direktaufruf genau diese Reihenfolge. x_zeitarchiv_integration_version
    # fehlt sonst als unaufgelöstes Header(default=None)-Sentinel statt echtem None — siehe _FakeIndex.
    authenticate = route.dependencies[0].dependency

    def call(payload, request, authorization):
        authenticate(request, authorization, x_zeitarchiv_integration_version=None)
        return route.endpoint(payload, request)

    return call


def _health_endpoint(state: ApiState):
    router = create_api_router(
        ApiDependencies(
            data_dir=Path("/tmp"),
            index=_FakeIndex(),
            tz=ZoneInfo("Europe/Berlin"),
            coordinator=StorageCoordinator(),
            ingestion=_FakeIngestion(),
            api_token=lambda: "test-token",
            app_version="test",
            collect_notices=lambda: [],
            latest_backup=lambda: None,
        ),
        state,
    )
    raw = next(route.endpoint for route in router.routes if route.path == "/api/health")
    return lambda request, authorization: raw(
        request, authorization, x_zeitarchiv_integration_version=None,
    )


def _request(request_id: str) -> Request:
    request = Request({"type": "http", "method": "POST", "path": "/api/write", "headers": []})
    request.state.request_id = request_id
    return request


def _health_request(request_id: str) -> Request:
    request = Request({"type": "http", "method": "GET", "path": "/api/health", "headers": []})
    request.state.request_id = request_id
    return request


def _payload() -> WriteRequest:
    return WriteRequest(events=[EventIn(
        event_id="event-observe-123456",
        entity_id="sensor.temp",
        domain="sensor",
        ts=1_700_000_000.0,
        value=21.5,
        unit="°C",
    )])


def test_entity_trace_logs_final_ingest_result_and_correlation() -> None:
    configure_logging("debug", "off")
    state = ApiState()
    state.entity_trace.update(
        entity_id="sensor.temp", started_at=time.time(), expires_at=time.time() + 60
    )
    result = _write_endpoint(state, "filtered")(
        _payload(), _request("request-observe"), "Bearer test-token"
    )
    assert result["filtered"] == 1
    lines = local_log_lines(search="request-observe", limit=50)
    assert any("event=entity_trace" in line and "result=filtered" in line for line in lines)
    assert any("event=ingest_batch_completed" in line and "duration_ms=" in line for line in lines)


def test_expired_capture_and_trace_are_fully_cleared() -> None:
    capture = {
        "armed": False,
        "captured_at": 1.0,
        "expires_at": time.time() - 1,
        "payload": {"events": []},
    }
    trace = {"entity_id": "sensor.temp", "started_at": 1.0, "expires_at": time.time() - 1}
    assert expire_write_capture(capture)
    assert capture == {"armed": False, "captured_at": None, "expires_at": None, "payload": None}
    assert expire_entity_trace(trace)
    assert trace == {"entity_id": None, "started_at": None, "expires_at": None}


def test_armed_capture_expires_instead_of_recording_late_request() -> None:
    state = ApiState()
    state.write_capture.update(armed=True, expires_at=time.time() - 1)
    _write_endpoint(state)(_payload(), _request("expired-capture"), "Bearer test-token")
    assert state.write_capture["payload"] is None
    assert state.write_capture["armed"] is False


def test_capture_is_deleted_by_timer_without_followup_request() -> None:
    state = ApiState()
    state.write_capture.update(
        armed=False,
        captured_at=time.time(),
        expires_at=time.time() + 0.03,
        payload={"events": [{"entity_id": "sensor.sensitive"}]},
    )
    schedule_write_capture_expiry(state)
    deadline = time.monotonic() + 0.5
    while state.write_capture["payload"] is not None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert state.write_capture == {
        "armed": False,
        "captured_at": None,
        "expires_at": None,
        "payload": None,
    }


def test_auth_failure_is_correlated_without_logging_token() -> None:
    configure_logging("debug", "off")
    state = ApiState()
    try:
        _write_endpoint(state)(_payload(), _request("bad-auth-request"), "Bearer top-secret")
        raise AssertionError("Ungültiger Token wurde akzeptiert")
    except HTTPException as exc:
        assert exc.status_code == 401
    lines = local_log_lines(search="bad-auth-request", limit=50)
    assert any("event=api_auth_failure" in line for line in lines)
    assert not any("top-secret" in line for line in lines)


def test_docker_healthcheck_probe_on_api_health_is_not_counted_as_auth_failure() -> None:
    """Der Docker-HEALTHCHECK (healthcheck.py, alle 30s) ruft /api/health
    absichtlich OHNE Token ab — das darf weder den "Auth-Fehler seit
    Start"-Zähler erhöhen noch eine api_auth_failure-Meldung loggen (an
    einer echten Installation beobachtet: der Zähler stieg dadurch
    unaufhaltsam, obwohl die Verbindung nie gestört war)."""
    configure_logging("debug", "off")
    state = ApiState()
    try:
        _health_endpoint(state)(_health_request("healthcheck-request"), None)
        raise AssertionError("Fehlender Token wurde akzeptiert")
    except HTTPException as exc:
        assert exc.status_code == 401
    assert state.connection_stats["auth_failures"] == 0
    lines = local_log_lines(search="healthcheck-request", limit=50)
    assert not any("event=api_auth_failure" in line for line in lines)


def test_wrong_token_on_api_health_still_counts_as_auth_failure() -> None:
    """Gegenstück: ein tatsächlich FALSCHER (nicht fehlender) Token auf
    /api/health — z. B. queue_writer.py::_probe_demo_mode() mit einem
    echten, aber abgelehnten Token — ist kein Healthcheck und muss weiter
    zählen."""
    configure_logging("debug", "off")
    # log_rate_limited() haelt seinen Unterdrueckungs-Zustand modulweit fest
    # (logging_setup._RATE_LIMIT_STATE) - ohne Reset wuerde ein vorheriger
    # Test im selben Lauf, der ebenfalls "api_auth_failure" geloggt hat,
    # die Meldung hier fuer 300s unterdruecken.
    logging_setup._RATE_LIMIT_STATE.pop("api_auth_failure", None)
    state = ApiState()
    try:
        _health_endpoint(state)(_health_request("wrong-token-request"), "Bearer wrong")
        raise AssertionError("Ungültiger Token wurde akzeptiert")
    except HTTPException as exc:
        assert exc.status_code == 401
    assert state.connection_stats["auth_failures"] == 1
    lines = local_log_lines(search="wrong-token-request", limit=50)
    assert any("event=api_auth_failure" in line for line in lines)
