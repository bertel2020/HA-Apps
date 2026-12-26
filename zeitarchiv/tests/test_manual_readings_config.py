"""Einstellung „Manuell abgelesen“ in der Entitäts-Konfiguration (ROADMAP 1.84, Mockup-Variante A)."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

COUNTER, SENSOR = "sensor.cfg_zaehler", "sensor.cfg_messwert"


@pytest.fixture()
def entities(client):
    from app import main

    main.index.get_or_create_entity(COUNTER, "sensor", "total_increasing", "m³")
    main.index.get_or_create_entity(SENSOR, "sensor", "measurement", "W")
    main.index.set_config(COUNTER, value_filter="decimals", resolution="raw")
    yield main.index
    for entity_id in (COUNTER, SENSOR):
        main.index.delete_entity(entity_id)


def _page(client, entity_id: str = COUNTER) -> str:
    return client.get(f"/entities/{entity_id}/config").text


def _save(client, entity_id: str = COUNTER, **data: str):
    return client.post(f"/entities/{entity_id}/config", data=data)


def test_only_counters_offer_the_choice(client, entities) -> None:
    assert 'name="capture_mode"' in _page(client)
    assert 'name="capture_mode"' not in _page(client, SENSOR)


def test_the_deadline_appears_only_for_a_manual_counter(client, entities) -> None:
    assert 'name="reading_days"' not in _page(client)
    html = _save(client, capture_mode="manual").text
    assert 'name="reading_days"' in html and "Bis zum 5." in html
    assert entities.get_entity(COUNTER)["capture_mode"] == "manual"


def test_the_deadline_can_be_changed_on_its_own(client, entities) -> None:
    _save(client, capture_mode="manual")
    _save(client, reading_days="10")
    entity = entities.get_entity(COUNTER)
    assert (entity["capture_mode"], entity["reading_days"]) == ("manual", 10)


def test_resolution_and_filter_are_fixed_while_manual_and_come_back(client, entities) -> None:
    html = _save(client, capture_mode="manual").text
    for name in ("resolution", "value_filter", "value_filter_heartbeat"):
        assert f'name="{name}"' not in html
    assert "Nur geänderte Stände" in html
    html = _save(client, capture_mode="live").text
    for name in ("resolution", "value_filter", "value_filter_heartbeat"):
        assert f'name="{name}"' in html
    assert entities.get_entity(COUNTER)["value_filter"] == "decimals"


def test_a_manual_counter_counts_as_adjusted(client, entities) -> None:
    before = _page(client).count('class="badge adjusted"')
    html = _save(client, capture_mode="manual").text
    assert html.count('class="badge adjusted"') == before + 1
    assert "Standard: Laufend" in html


@pytest.mark.parametrize("data", [{"capture_mode": "sometimes"}, {"reading_days": "4"}, {"reading_days": "x"}])
def test_invalid_values_are_rejected(client, entities, data) -> None:
    assert _save(client, **data).status_code == 400


def test_a_sensor_ignores_the_setting(client, entities) -> None:
    assert _save(client, SENSOR, capture_mode="manual").status_code == 200
    assert entities.get_entity(SENSOR)["capture_mode"] == "live"


@pytest.mark.parametrize(
    ("now", "last", "deadline", "month_end"),
    [
        ((2026, 12, 26), (2026, 11, 30, 23, 59), date(2027, 1, 5), (2026, 12, 31, 23, 59)),
        ((2027, 1, 3), (2026, 11, 30, 23, 59), date(2027, 1, 5), (2026, 12, 31, 23, 59)),  # noch nicht abgelesen
        ((2027, 1, 3), (2026, 12, 31, 23, 59), date(2027, 2, 5), (2027, 1, 31, 23, 59)),  # schon abgelesen
        ((2027, 1, 6), None, date(2027, 2, 5), (2027, 1, 31, 23, 59)),
    ],
)
def test_the_next_reading_names_deadline_and_stored_time(now, last, deadline, month_end) -> None:
    from app.storage.manual_reading import next_reading

    tz = ZoneInfo("Europe/Berlin")
    last_ts = datetime(*last, tzinfo=tz).timestamp() if last else None
    result = next_reading(datetime(*now, 12, tzinfo=tz), last_ts, 5)
    assert result == (deadline, datetime(*month_end, tzinfo=tz))


def test_selective_restore_covers_the_setting() -> None:
    from app.storage import restore_selective

    assert {"capture_mode", "reading_days"} <= set(restore_selective.ENTITY_GROUPS["counter"])
    assert restore_selective._prettify("capture_mode", "manual") == "Manuell abgelesen"
    assert restore_selective._prettify("reading_days", 5) == "Bis zum 5."
