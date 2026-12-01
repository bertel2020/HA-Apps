"""Code-Review 2026-11-30, App-Kern B-M7 bis B-M9."""

from __future__ import annotations

import threading
import time

import pytest

from app import currency, export_data, notices


# ---------------------------------------------------------------- B-M7: Stummschaltung sprachneutral


def test_a_mute_survives_a_different_request_language() -> None:
    """Gespeichert ist der Text der Oberfläche (deutsch); /api/notices baut ihn in der Sprache der Anfrage (englisch)."""
    entry = {"detail_snapshot": "3 Entitäten haben eine begrenzte Aufbewahrungsfrist, 1,5 GB frei", "until": None}
    english = {"id": "x", "detail": "3 entities have a limited retention period, 1.5 GB free"}
    assert notices._is_muted(english, entry, time.time()) is True


def test_a_mute_ends_when_the_numbers_change_even_in_another_language() -> None:
    entry = {"detail_snapshot": "3 Entitäten haben eine begrenzte Aufbewahrungsfrist", "until": None}
    worse = {"id": "x", "detail": "9 entities have a limited retention period"}
    assert notices._is_muted(worse, entry, time.time()) is False


def test_a_mute_ends_when_another_entity_is_named() -> None:
    entry = {"detail_snapshot": "Bei sensor.pv fehlen Werte", "until": None}
    other = {"id": "x", "detail": "Values are missing for sensor.wallbox"}
    assert notices._is_muted(other, entry, time.time()) is False


def test_the_neutral_signature_ignores_separators_and_words() -> None:
    assert notices._neutral_signature("1.234,5 kWh bei sensor.pv") == ["12345", "sensor.pv"]
    assert notices._neutral_signature("1,234.5 kWh at sensor.pv") == ["12345", "sensor.pv"]


# ---------------------------------------------------------------- B-M8: Export gibt die Sperre frei


def test_an_abandoned_download_releases_the_lock(monkeypatch) -> None:
    monkeypatch.setattr(export_data, "_STREAM_CONSUMER_TIMEOUT_SECONDS", 0.6)
    monkeypatch.setattr(export_data, "_STREAM_POLL_SECONDS", 0.05)
    released = threading.Event()

    class Lock:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            released.set()
            return False

    def produce():
        for i in range(100):
            yield f"zeile {i}\r\n"

    stream = export_data._locked_stream(lambda: Lock(), produce)
    assert next(stream).startswith("zeile 0")
    # Der Abnehmer holt nichts mehr ab: Der Lese-Thread muss aufgeben und die Sperre freigeben.
    assert released.wait(timeout=5), "die Entitätssperre blieb gehalten"
    with pytest.raises(TimeoutError):
        for _ in stream:
            pass


def test_a_normal_download_is_unaffected() -> None:
    def produce():
        yield "a"
        yield "b"

    class Lock:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    assert "".join(export_data._locked_stream(lambda: Lock(), produce)) == "ab"


# ---------------------------------------------------------------- B-M9: Währung ohne Wartezeit


def test_an_expired_currency_is_refreshed_in_the_background(monkeypatch) -> None:
    calls: list[str] = []
    gate = threading.Event()

    def fetch() -> str:
        calls.append("fetch")
        gate.wait(timeout=2)
        return "CHF"

    monkeypatch.setattr(currency, "_fetch_ha_currency", fetch)
    monkeypatch.setattr(currency, "_ha_cache", (time.monotonic() - 1, "USD"))
    started = time.monotonic()
    assert currency.home_assistant_currency() == "USD"  # der alte Wert, sofort
    assert time.monotonic() - started < 1
    gate.set()
    for _ in range(100):
        if currency._ha_cache and currency._ha_cache[1] == "CHF":
            break
        time.sleep(0.02)
    assert currency._ha_cache[1] == "CHF" and calls == ["fetch"]


def test_the_first_currency_lookup_is_synchronous(monkeypatch) -> None:
    monkeypatch.setattr(currency, "_fetch_ha_currency", lambda: "CHF")
    monkeypatch.setattr(currency, "_ha_cache", None)
    assert currency.home_assistant_currency() == "CHF"


def test_resolving_the_language_does_not_run_on_the_event_loop(client, monkeypatch) -> None:
    """Die Abhängigkeit liest Einstellungen (Index-Sperre) und die Währung: Sie läuft im Threadpool."""
    import asyncio

    from app import i18n

    seen: list[str] = []
    original = i18n._language_for

    def spy(request, index):
        try:
            asyncio.get_running_loop()
            seen.append("loop")
        except RuntimeError:
            seen.append("thread")
        return original(request, index)

    monkeypatch.setattr(i18n, "_language_for", spy)
    client.get("/api/health")
    assert seen and seen[0] == "thread"
