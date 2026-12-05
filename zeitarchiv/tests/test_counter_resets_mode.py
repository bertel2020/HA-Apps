"""Zählerrückgänge im Modus „Nur Fehlwerte melden“ (``resets``): Resets gelten als normal, Fehlwerte,
Spitzen und offene Rückgänge bleiben gemeldet."""

from __future__ import annotations

from datetime import datetime

from zoneinfo import ZoneInfo

from app import cleanup_stats, counter_bulk
from app.storage import cleanup, hotbuffer
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")

# 100, 101, 102 → Reset auf 1 (bleibt niedrig) → langsam wieder steigend → 0-Fehlwert (kehrt sofort zurück)
SESSION = [100.0, 101.0, 102.0, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 0.0, 6.5, 7.0]


def _counter(tmp_path, values=SESSION):
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.z", "sensor", "total_increasing", "kWh")
    now = datetime.now(TZ)
    base = now.timestamp() - (len(values) + 2) * 300
    for i, value in enumerate(values):
        hotbuffer.append(tmp_path, "sensor.z", base + i * 300, value, TZ)
    return index, now


def _stamps(tmp_path, index, now):
    return cleanup.classify_counter_decreases(
        cleanup.iter_raw_rows(tmp_path, index, "sensor.z", now.timestamp() - 86400, now.timestamp(), TZ, now=now), TZ
    )


def test_resets_mode_reports_only_bad_values(tmp_path) -> None:
    index, now = _counter(tmp_path)
    assert [r["count"] for r in cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now)] == [2]

    index.set_counter_decreases("sensor.z", "resets")

    found = cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now)
    assert [(r["count"], r["returning"]) for r in found] == [(1, 1)]
    assert found[0]["last"]["returns"] is True
    index.close()


def test_resets_mode_with_only_a_reset_drops_the_counter_from_the_scan(tmp_path) -> None:
    index, now = _counter(tmp_path, SESSION[:14])
    assert len(cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now)) == 1
    index.set_counter_decreases("sensor.z", "resets")
    assert cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now) == []
    index.close()


def test_a_spike_stays_reported_in_resets_mode(tmp_path) -> None:
    # 5 → 245 → 5,5: der niedrige Wert ist der gute, der hohe die Spitze davor (kein Reset)
    index, now = _counter(tmp_path, [4.0, 4.5, 5.0, 245.0, 5.5, 6.0, 6.5])
    index.set_counter_decreases("sensor.z", "resets")
    found = cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now)
    assert [r["count"] for r in found] == [1]
    assert found[0]["last"]["level_before"] is not None
    index.close()


def test_the_rule_survives_resets_mode_but_not_allow(tmp_path) -> None:
    index, now = _counter(tmp_path)
    index.set_counter_auto_mark("sensor.z", True, now.timestamp())
    index.set_counter_decreases("sensor.z", "resets")
    assert index.get_entity("sensor.z")["counter_auto_mark"] == 1
    assert [row["entity_id"] for row in index.list_counter_auto_entities()] == ["sensor.z"]
    index.set_counter_decreases("sensor.z", "allow")
    assert index.get_entity("sensor.z")["counter_auto_mark"] == 0
    index.close()


def test_the_resets_list_is_separate_from_the_allowed_list(tmp_path) -> None:
    index, _ = _counter(tmp_path)
    index.set_counter_decreases("sensor.z", "resets")
    assert [r["entity_id"] for r in index.list_counter_decreases_resets()] == ["sensor.z"]
    assert index.list_counter_decreases_allowed() == []
    assert cleanup_stats.counter_decreases_flagged(index.get_entity("sensor.z"))
    assert cleanup_stats.counter_resets_normal(index.get_entity("sensor.z"))
    index.close()


def test_the_analysis_does_not_count_resets_in_resets_mode(tmp_path) -> None:
    index, now = _counter(tmp_path)

    def counted(resets_normal: bool) -> int:
        analysis = cleanup.analyze_raw_rows_page(
            lambda: cleanup.iter_raw_rows(tmp_path, index, "sensor.z", now.timestamp() - 86400, now.timestamp(), TZ, now=now),
            filter_="counter_decreases", page=1, page_size=50, gap_threshold_minutes=None, outlier_factor=None,
            tz=TZ, counter_decrease_enabled=True, counter_resets_normal=resets_normal,
        )
        return analysis["counts"]["counter_decreases"]

    assert counted(False) == 2
    assert counted(True) == 1
    index.close()


def test_switching_to_resets_updates_the_snapshot(tmp_path) -> None:
    index, now = _counter(tmp_path)
    index.set_counter_decrease_snapshot(cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now))
    counter_bulk.set_mode(tmp_path, index, TZ, "sensor.z", "resets")
    assert [r["count"] for r in index.get_counter_decrease_snapshot()["rows"]] == [1]
    index.close()


def test_the_route_accepts_resets_and_keeps_the_rule_available(client) -> None:
    from app.main import index

    index.get_or_create_entity("sensor.pytest_resets", "sensor", "total_increasing", "kWh")
    url = "/entities/sensor.pytest_resets/counter-decreases"
    try:
        assert client.post(url, data={"counter_decreases": "resets"}).status_code == 200
        assert index.get_entity("sensor.pytest_resets")["counter_decreases"] == "resets"
        assert client.post(url, data={"auto_mark": "on"}).status_code == 200
        assert index.get_entity("sensor.pytest_resets")["counter_auto_mark"] == 1
        assert client.post(url, data={"counter_decreases": "allow"}).status_code == 200
        assert client.post(url, data={"auto_mark": "on"}).status_code == 409
        assert client.post(url, data={"counter_decreases": "nonsense"}).status_code == 400
    finally:
        index.set_counter_decreases("sensor.pytest_resets", "report")


# 1.88: mehrere zu hohe Werte vor einem Rückgang (Spitze) und ein lange zu hoher Stand.
PLATEAU = [4315.0, 4319.2, 4319.2, 4319.2, *[4315.5 + i * 0.1 for i in range(10)]]
LONG_HIGH = [4315.0, *[4319.2 + i * 0.01 for i in range(60)], *[4315.5 + i * 0.1 for i in range(10)]]


def test_several_high_values_show_as_one_spike_with_their_count(tmp_path) -> None:
    from app import notices

    index, now = _counter(tmp_path, PLATEAU)
    item = _stamps(tmp_path, index, now)[0]
    note = counter_bulk.followup_note(item, dict(index.get_entity("sensor.z")))
    assert note.startswith("Die 3 Werte davor")
    found = cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now)
    assert found[0]["last"]["spike_count"] == 3
    assert counter_bulk.followup_note(found[0]["last"], found[0]).startswith("Die 3 Werte davor")
    assert "Die Werte davor waren vermutlich eine Spitze" in notices.counter_decrease_notice(found, TZ)["detail"]
    index.close()


def test_a_long_high_run_gets_its_own_verdict_and_a_link_day(tmp_path) -> None:
    from app import notices

    index, now = _counter(tmp_path, LONG_HIGH)
    item = _stamps(tmp_path, index, now)[0]
    rows = [{"ts": item["ts"], "flags": [{"label": "Zählerrückgang", "reason": "x"}]}]
    detail = counter_bulk.verdict_details_for_rows(tmp_path, index, TZ, "sensor.z", rows, now=now)[item["ts"]]
    assert detail["long_high"] is True and detail["spike"] is False
    assert detail["high_date"] == datetime.fromtimestamp(item["high_since"], TZ).strftime("%Y-%m-%d")
    assert detail["note"].startswith("Der Stand lag davor länger zu hoch")
    index.set_counter_decreases("sensor.z", "resets")
    found = cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now)
    assert found[0]["last"]["high_since"] == item["high_since"]  # im Modus „Nur Fehlwerte“ weiter gemeldet
    assert "länger zu hoch" in notices.counter_decrease_notice(found, TZ)["detail"]
    index.close()
