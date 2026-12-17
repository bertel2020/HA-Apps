"""Ausfälle von Messwerten: Die Integration meldet unavailable/unknown, die App hält Beginn und Ende fest.

Grundlage der Mittelwerte nach Dauer: Die Zeit eines Ausfalls zählt weder zum Wert noch zur Dauer."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.storage.backup import ENTITY_STATE_TABLES, _refresh_entity_state
from app.storage.index import Index
from app.storage.ingestion import IngestEvent, IngestionService
from app.storage.restore_selective import _clear_entity_db, _restore_db_snapshots, _snapshot_entity_db

ENTITY = "sensor.leistung"
T0 = 1_790_000_000.0


class Ingest:
    """Schickt Werte und Ausfälle wie die Integration."""

    def __init__(self, tmp_path: Path) -> None:
        self.index = Index(tmp_path / "index.sqlite")
        self.service = IngestionService(tmp_path, self.index, ZoneInfo("Europe/Berlin"))
        self.count = 0

    def _send(self, ts: float, entity_id: str = ENTITY, **fields) -> str:
        self.count += 1
        fields = {"domain": "sensor", "state_class": "measurement", "unit": "W", "value": None, **fields}
        return self.service.ingest(IngestEvent(event_id=f"e{self.count}", entity_id=entity_id, ts=T0 + ts, **fields))

    def value(self, ts: float, value: float = 5.0, **fields) -> str:
        return self._send(ts, value=value, **{"outages": True, **fields})

    def down(self, ts: float, state: str = "unavailable", **fields) -> str:
        return self._send(ts, state=state, **fields)

    def outages(self, entity_id: str = ENTITY, *window) -> list:
        return [
            (start - T0, None if end is None else end - T0)
            for start, end in self.index.list_value_outages(entity_id, *window)
        ]


@pytest.fixture()
def ingest(tmp_path: Path):
    ingest = Ingest(tmp_path)
    yield ingest
    ingest.index.close()


def test_outage_lasts_until_the_next_received_value(ingest: Ingest) -> None:
    ingest.value(0)
    assert ingest.down(100) == "skipped"
    assert ingest.outages() == [(100, None)]
    ingest.down(200, "unknown")  # läuft schon
    ingest.value(1000, 6.0)
    assert ingest.outages() == [(100, 1000)]
    entity = ingest.index.get_entity(ENTITY)
    assert entity["row_count"] == 2, "ein Ausfall ist kein Rohwert"


def test_the_same_value_discarded_by_the_filter_ends_the_outage(ingest: Ingest) -> None:
    ingest.value(0)
    ingest.index._conn.execute("UPDATE entities SET value_filter = 'decimals'")
    ingest.down(100)
    assert ingest.value(1000) == "filtered"
    assert ingest.outages() == [(100, 1000)]


def test_an_ignored_value_does_not_end_the_outage(ingest: Ingest) -> None:
    ingest.value(0)
    ingest.index._conn.execute("UPDATE entities SET ignore_values_enabled = 1, ignore_values = '0'")
    ingest.down(100)
    assert ingest.value(500, 0.0) == "filtered"
    assert ingest.outages() == [(100, None)]
    ingest.value(1000)
    assert ingest.outages() == [(100, 1000)]


def test_heartbeats_and_late_values_do_not_end_the_outage(ingest: Ingest) -> None:
    ingest.value(0)
    ingest.down(100)
    ingest.value(500, synthetic=True, outages=False)
    ingest.value(50, 7.0)
    assert ingest.outages() == [(100, None)]


def test_short_outages_are_dropped(ingest: Ingest) -> None:
    ingest.value(0)
    ingest.down(100)
    ingest.value(159)
    assert ingest.outages() == []


def test_a_repeated_message_does_not_reopen_a_finished_outage(ingest: Ingest) -> None:
    ingest.value(0)
    ingest.down(100)
    ingest.value(1000)
    ingest.down(100)
    ingest.down(900)
    assert ingest.outages() == [(100, 1000)]


def test_only_known_measurements_have_outages(ingest: Ingest) -> None:
    ingest.down(0, entity_id="sensor.unbekannt")
    assert ingest.index.get_entity("sensor.unbekannt") is None
    ingest.value(0, entity_id="sensor.zaehler", state_class="total_increasing", unit="kWh")
    ingest.down(100, entity_id="sensor.zaehler")
    assert ingest.outages("sensor.zaehler") == []


def test_reporting_starts_with_the_first_marked_value(ingest: Ingest) -> None:
    ingest.value(0, outages=False)
    assert ingest.index.get_entity(ENTITY)["outages_since"] is None
    ingest.value(100, 6.0)
    ingest.value(200, 7.0)
    assert ingest.index.get_entity(ENTITY)["outages_since"] == T0 + 100
    ingest.index.reset_outage_reporting()
    assert ingest.index.get_entity(ENTITY)["outages_since"] is None


def test_window_includes_every_outage_that_touches_it(ingest: Ingest) -> None:
    ingest.value(0)
    for start in (100, 2000, 4000):
        ingest.down(start)
        if start < 4000:
            ingest.value(start + 900)
    assert ingest.outages(ENTITY, T0 + 1000, T0 + 2000) == []
    assert ingest.outages(ENTITY, T0 + 999, T0 + 2001) == [(100, 1000), (2000, 2900)]
    assert ingest.outages(ENTITY, T0 + 9000) == [(4000, None)]


def test_clearing_and_deleting_removes_outages(ingest: Ingest) -> None:
    for clear in (
        lambda: ingest.index.clear_entity_data(ENTITY), ingest.index.clear_all_values,
        lambda: ingest.index.delete_entity(ENTITY),
    ):
        ingest.value(ingest.count)
        ingest.down(5000)
        assert ingest.outages() == [(5000, None)]
        clear()
        assert ingest.outages() == []
        entity = ingest.index.get_entity(ENTITY)
        assert entity is None or entity["outages_since"] is None


def test_prune_follows_the_retention_of_the_entity(ingest: Ingest) -> None:
    ingest.value(0)
    ingest.down(100)
    ingest.value(1000)
    ingest.down(2000)
    later = T0 + 400 * 86400
    assert ingest.index.prune_value_outages(later, {"unlimited": None}) == 0
    ingest.index._conn.execute("UPDATE entities SET retention = '1y'")
    assert ingest.index.prune_value_outages(later, {"1y": 365}) == 1
    assert ingest.outages() == [(2000, None)], "ein laufender Ausfall bleibt"


def test_backup_and_selective_restore_carry_outages(ingest: Ingest, tmp_path: Path) -> None:
    assert "value_outages" in ENTITY_STATE_TABLES
    ingest.value(0)
    other = Index(tmp_path / "snapshot.sqlite")
    ingest.down(100)
    conn = ingest.index._conn
    ingest.index._conn.commit()
    _refresh_entity_state(conn, other._conn, ENTITY)
    assert other.list_value_outages(ENTITY) == [(T0 + 100, None)]
    other.close()

    with ingest.index._lock, conn:
        snapshot = _snapshot_entity_db(conn, ENTITY)
        _clear_entity_db(conn, ENTITY)
    assert ingest.outages() == []
    _restore_db_snapshots(ingest.index, [ENTITY], {ENTITY: snapshot}, [])
    assert ingest.outages() == [(100, None)]
    assert ingest.index.get_entity(ENTITY)["outages_since"] == T0


def test_an_older_index_gets_the_column(tmp_path: Path) -> None:
    path = tmp_path / "index.sqlite"
    Index(path).close()
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE entities DROP COLUMN outages_since")
        conn.execute("DROP TABLE value_outages")
    index = Index(path)
    index.get_or_create_entity(ENTITY, "sensor", "measurement", "W")
    assert index.get_entity(ENTITY)["outages_since"] is None
    assert index.open_value_outage(ENTITY, T0)
    index.close()


def test_the_app_announces_the_capability() -> None:
    from app.api_routes import API_CAPABILITIES, EventIn

    assert "outages" in API_CAPABILITIES
    event = EventIn(entity_id=ENTITY, domain="sensor", ts=T0, state="unavailable", outages=True)
    assert event.outages
