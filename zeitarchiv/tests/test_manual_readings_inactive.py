"""Ein von Hand abgelesener Zähler meldet sich einmal im Monat; erst nach 40 Tagen fehlt eine Ablesung (ROADMAP 1.84)."""

from __future__ import annotations

import time
from zoneinfo import ZoneInfo

import pytest

from app import cleanup_tile, notices
from app.storage.index import Index

ENTITY = "sensor.inaktiv_zaehler"


def _seen(index, days: float, *, manual: bool) -> None:
    index.get_or_create_entity(ENTITY, "sensor", "total_increasing", "m³")
    index.record_write(ENTITY, time.time() - days * 86400)
    index.set_capture_mode(ENTITY, "manual" if manual else "live", 5)


@pytest.mark.parametrize(("days", "manual", "inactive"), [(39, True, 0), (41, True, 1), (4, False, 1), (2, False, 0)])
def test_the_status_tile_waits_forty_days_for_a_manual_reading(tmp_path, days, manual, inactive) -> None:
    index = Index(tmp_path / "index.sqlite")
    _seen(index, days, manual=manual)
    assert cleanup_tile.inactive_entities(index) == inactive
    index.close()


@pytest.mark.parametrize(("days", "expected"), [(39, 0), (41, 1)])
def test_the_notice_waits_forty_days_too(tmp_path, days, expected) -> None:
    index = Index(tmp_path / "index.sqlite")
    _seen(index, days, manual=True)
    assert sum(notices._bucket_inactive_entities(index, ZoneInfo("Europe/Berlin")).values()) == expected
    index.close()


@pytest.mark.parametrize("threshold", ["1", "3", "30"])
def test_the_housekeeping_list_waits_forty_days_at_every_threshold(client, threshold) -> None:
    from app.main import index

    try:
        _seen(index, 39, manual=True)
        assert ENTITY not in client.get(f"/housekeeping/stale-entities?days={threshold}").text
        index.set_capture_mode(ENTITY, "live", 5)
        assert ENTITY in client.get(f"/housekeeping/stale-entities?days={threshold}").text
    finally:
        index.delete_entity(ENTITY)


def test_the_housekeeping_list_shows_a_missing_reading(client) -> None:
    from app.main import index

    try:
        _seen(index, 41, manual=True)
        assert ENTITY in client.get("/housekeeping/stale-entities?days=3").text
    finally:
        index.delete_entity(ENTITY)
