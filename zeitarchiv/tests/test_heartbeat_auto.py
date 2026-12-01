"""Lebenszeichen für stumme Entitäten (Issue „Lebenszeichen funktioniert nicht“).

Ein Zähler mit unverändertem Wert sendet nichts, das Lebenszeichen des Wertänderungsfilters wurde deshalb nie
geprüft und die Tabelle zeigte „–“. heartbeat_auto.py schreibt den letzten Wert nach, ohne den Empfang vorzutäuschen."""

from __future__ import annotations

from datetime import UTC
from pathlib import Path

import pytest

try:
    from app import heartbeat_auto
    from app.storage.index import Index
    from app.storage.ingestion import IngestEvent, IngestionService

    _AVAILABLE = True
except ImportError:
    _AVAILABLE = False

pytestmark = pytest.mark.skipif(not _AVAILABLE, reason="pyarrow nicht installiert")

T0 = 1_767_225_600.0
HOUR = 3600.0


def _setup(tmp_path: Path, *, value_filter: str = "decimals", heartbeat: str = "60"):
    index = Index(tmp_path / "index.sqlite")
    service = IngestionService(tmp_path, index, UTC)
    first = IngestEvent(event_id="a", entity_id="sensor.zaehler", domain="sensor", ts=T0, value=100.5,
                        state_class="total_increasing", unit="kWh")
    assert service.ingest(first) == "written"
    index.set_config("sensor.zaehler", value_filter=value_filter, value_filter_heartbeat=heartbeat)
    return index, service


def test_a_silent_counter_gets_its_last_value_written_after_the_heartbeat(tmp_path: Path) -> None:
    index, service = _setup(tmp_path)
    try:
        assert heartbeat_auto.write_due(index, service.ingest, T0 + 30 * 60) == 0
        assert heartbeat_auto.write_due(index, service.ingest, T0 + HOUR + 1) == 1
        entity = index.get_entity("sensor.zaehler")
        assert entity["last_ts"] == T0 + HOUR + 1
        assert entity["last_value"] == 100.5
        assert entity["row_count"] == 2
        # Direkt danach nicht noch einmal.
        assert heartbeat_auto.write_due(index, service.ingest, T0 + HOUR + 60) == 0
    finally:
        index.close()


def test_the_written_heartbeat_does_not_count_as_received(tmp_path: Path) -> None:
    index, service = _setup(tmp_path)
    try:
        heartbeat_auto.write_due(index, service.ingest, T0 + 5 * HOUR)
        entity = index.get_entity("sensor.zaehler")
        assert entity["last_seen_ts"] == T0
        gaps = index._conn.execute("SELECT COUNT(*) FROM receive_gaps").fetchone()[0]
        assert gaps == 0
    finally:
        index.close()


def test_entities_without_the_filter_are_left_alone(tmp_path: Path) -> None:
    index, service = _setup(tmp_path, value_filter="off")
    try:
        assert heartbeat_auto.write_due(index, service.ingest, T0 + 30 * HOUR) == 0
        assert index.get_entity("sensor.zaehler")["row_count"] == 1
    finally:
        index.close()


def test_a_received_value_still_advances_last_seen(tmp_path: Path) -> None:
    index, service = _setup(tmp_path)
    try:
        event = IngestEvent(event_id="b", entity_id="sensor.zaehler", domain="sensor", ts=T0 + 2 * HOUR,
                            value=101.0, state_class="total_increasing", unit="kWh")
        assert service.ingest(event) == "written"
        assert index.get_entity("sensor.zaehler")["last_seen_ts"] == T0 + 2 * HOUR
    finally:
        index.close()


def test_a_reported_value_is_only_kept_for_entities_with_the_filter(tmp_path: Path) -> None:
    """state_reported der Integration: ohne Wertänderungsfilter würde jede Meldung ein eigener Punkt."""
    def reported(event_id: str, ts: float) -> IngestEvent:
        return IngestEvent(event_id=event_id, entity_id="sensor.zaehler", domain="sensor", ts=ts, value=100.5,
                           state_class="total_increasing", unit="kWh", reported=True)

    index, service = _setup(tmp_path, value_filter="off")
    try:
        assert service.ingest(reported("r1", T0 + 2 * HOUR)) == "filtered"
        assert index.get_entity("sensor.zaehler")["row_count"] == 1
        index.set_config("sensor.zaehler", value_filter="decimals", value_filter_heartbeat="60")
        assert service.ingest(reported("r2", T0 + 3 * HOUR)) == "written"
        assert service.ingest(reported("r3", T0 + 3 * HOUR + 600)) == "filtered"
    finally:
        index.close()
