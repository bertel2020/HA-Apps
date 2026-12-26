"""Meldung und Housekeeping-Abschnitt zu Zählerrückgängen: Einordnung „kehrt zurück“ /
„bleibt niedrig“, die zählende Meldung und ihr Verschwinden nach dem Markieren."""

from __future__ import annotations

import time
from datetime import datetime
from zoneinfo import ZoneInfo

from app import notices
from app.storage import cleanup
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")


def _rows(*values: float, start: float = 1_000_000.0, step: float = 300.0):
    return [(start + i * step, v) for i, v in enumerate(values)]


def test_a_dip_that_comes_back_within_the_window_is_a_bad_value() -> None:
    found = cleanup.classify_counter_decreases(_rows(100, 101, 0, 101.5, 102))
    assert len(found) == 1
    assert found[0]["returns"] is True
    assert found[0]["previous"] == 101 and found[0]["value"] == 0
    assert found[0]["recovered_value"] == 101.5 and found[0]["recovered_after"] == 300


def test_a_reset_that_stays_low_is_not_a_bad_value() -> None:
    # 12 niedrige Folgewerte im 5-Minuten-Takt: beide Grenzen (30 Min., 10 Werte) sind überschritten.
    found = cleanup.classify_counter_decreases(_rows(500, 501, *[1 + i * 0.1 for i in range(14)]))
    assert [item["returns"] for item in found] == [False]


def test_the_assessment_stays_open_while_the_data_is_too_short_to_decide() -> None:
    found = cleanup.classify_counter_decreases(_rows(500, 501, 1, 1.1))
    assert [item["returns"] for item in found] == [None]


def test_return_window_is_time_based_and_the_first_follow_up_always_counts() -> None:
    # Dichter Takt (30 s): die Rückkehr kommt nach 9 Werten, also nach 4,5 Minuten — innerhalb von 30 Minuten.
    dense = _rows(100, 101, 0, *[0.1] * 8, 101.2, step=30.0)
    assert cleanup.classify_counter_decreases(dense)[0]["returns"] is True
    # Dünner Takt (1 h): der erste Folgewert darf auch nach einer Stunde entscheiden …
    sparse = _rows(100, 101, 0, 101.2, step=3600.0)
    assert cleanup.classify_counter_decreases(sparse)[0]["returns"] is True
    # … ein späterer nicht mehr: dass der Stand erst nach Stunden wieder über den Vorwert steigt, ist ein
    # Reset (früher zählten dafür 10 Werte, bei diesem Takt zehn Stunden).
    reset = _rows(100, 101, 0, 0.1, 101.2, step=3600.0)
    assert cleanup.classify_counter_decreases(reset)[0]["returns"] is False


def test_a_run_of_low_values_belongs_to_one_missing_value() -> None:
    item = cleanup.classify_counter_decreases(_rows(100, 101, 0, 0, 0, 101.5, step=60.0))[0]
    assert item["returns"] is True
    assert cleanup.marked_timestamps([item]) == [item["marks"][0], item["marks"][0] + 60, item["marks"][0] + 120]
    # Kehrt der Stand nicht zurück, wird nichts markiert.
    reset = cleanup.classify_counter_decreases(_rows(100, 101, 0, 0.1, 0.2, step=3600.0))
    assert cleanup.marked_timestamps(reset) == []


def test_float_noise_is_not_a_decrease() -> None:
    assert cleanup.classify_counter_decreases(_rows(123.45000000001, 123.45)) == []
    assert cleanup.detect_counter_decreases(_rows(123.45000000001, 123.45)) == {}
    assert cleanup.detect_counter_decreases(_rows(123.45, 123.40)) != {}

def test_rising_values_are_never_flagged_and_the_low_value_becomes_the_new_baseline() -> None:
    assert cleanup.classify_counter_decreases(_rows(1, 2, 3, 4)) == []
    found = cleanup.classify_counter_decreases(_rows(100, 5, 6, 7, 8))
    assert len(found) == 1  # 6, 7, 8 liegen über dem neuen Bezug 5


def _row(entity_id="sensor.zaehler", count=1, returning=1, returns=True) -> dict:
    ts = datetime(2026, 10, 3, 12, 0, tzinfo=TZ).timestamp()
    return {
        "entity_id": entity_id, "friendly_name": "Smart Meter", "unit": "kWh", "decimals": "auto",
        "count": count, "returning": returning,
        "last": {
            "ts": ts, "previous": 15204.3, "value": 0.0, "returns": returns,
            "recovered_value": 15204.6 if returns else None, "recovered_after": 300 if returns else None,
        },
    }


def test_no_notice_without_decreases() -> None:
    assert notices.counter_decrease_notice([], TZ) is None


def test_one_meter_names_the_meter_and_links_to_its_cleanup_page() -> None:
    notice = notices.counter_decrease_notice([_row()], TZ)
    assert notice["title"] == "Zählerrückgang erkannt"
    assert "Smart Meter" in notice["detail"] and "03.10." in notice["detail"]
    assert "Wahrscheinlich ein Fehlwert" in notice["detail"]
    assert notice["link"] == "/entities/sensor.zaehler/cleanup"


def test_a_meter_that_stays_low_is_described_as_a_possible_replacement() -> None:
    notice = notices.counter_decrease_notice([_row(returning=0, returns=False)], TZ)
    assert "Zählertausch" in notice["detail"]


def test_several_meters_give_one_counting_notice_linking_to_the_events() -> None:
    rows = [_row("sensor.a", count=2, returning=2), _row("sensor.b", count=1, returning=0, returns=False)]
    notice = notices.counter_decrease_notice(rows, TZ)
    assert notice["title"] == "Zählerrückgänge erkannt"
    assert "3 Rückgänge bei 2 Zählern" in notice["detail"]
    assert "Bei 2 davon" in notice["detail"]
    assert notice["link"] == "/housekeeping/auffaellige-werte"


def test_marking_invalidates_the_snapshot_so_the_notice_ends(tmp_path) -> None:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.z", "sensor", "total_increasing", "kWh")
    index.set_counter_decrease_snapshot([_row("sensor.z")])
    assert not index.is_counter_decrease_snapshot_stale()

    cleanup.soft_delete(index, "sensor.z", [1_000_600.0])

    assert index.is_counter_decrease_snapshot_stale()
    assert index.get_counter_decrease_snapshot()["rows"] == []
    index.close()


def test_the_scan_only_looks_at_counters_and_skips_marked_values(tmp_path) -> None:
    from app.storage import hotbuffer

    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.z", "sensor", "total_increasing", "kWh")
    index.get_or_create_entity("sensor.t", "sensor", "measurement", "°C")
    now = datetime.now(TZ)
    base = now.timestamp() - 3600
    values = [100.0, 101.0, 0.0, 101.5]
    for entity_id in ("sensor.z", "sensor.t"):
        for i, value in enumerate(values):
            hotbuffer.append(tmp_path, entity_id, base + i * 300, value, TZ)

    result = cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now)
    assert [row["entity_id"] for row in result] == ["sensor.z"]
    assert result[0]["last"]["returns"] is True

    assert result[0]["returning"] == 1

    index.mark_deleted("sensor.z", [base + 2 * 300])
    assert cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now) == []
    index.close()


def test_a_long_outage_counts_as_one_returning_decrease(tmp_path) -> None:
    """Drei Nullen hintereinander sind ein Rückgang, nicht drei: „Bei 3 davon“ von einem Rückgang wäre falsch."""
    from app.storage import hotbuffer

    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity("sensor.z", "sensor", "total_increasing", "kWh")
    now = datetime.now(TZ)
    for i, value in enumerate([100.0, 101.0, 0.0, 0.0, 0.0, 101.5]):
        hotbuffer.append(tmp_path, "sensor.z", now.timestamp() - 3600 + i * 300, value, TZ)
    row = cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now)[0]
    assert (row["count"], row["returning"]) == (1, 1)
    index.close()


def test_a_daily_reset_to_zero_is_not_a_decrease_but_a_glitch_at_midnight_with_a_high_value_is() -> None:
    day = datetime(2026, 10, 5, 23, 0, tzinfo=TZ).timestamp()
    reset = [(day, 12.5), (day + 1800, 12.5), (day + 3600 + 1300, 0.0), (day + 3600 + 1600, 0.1)]
    assert cleanup.classify_counter_decreases(reset) != []  # ohne Zeitzone: jeder Rückgang
    assert cleanup.classify_counter_decreases(reset, TZ) == []
    # Fällt der Stand über Mitternacht nur leicht, ist es kein planmäßiges Rücksetzen.
    slight = [(day, 12.5), (day + 3600 + 1300, 9.0)]
    assert len(cleanup.classify_counter_decreases(slight, TZ)) == 1
    # Dasselbe Verhalten mitten am Tag: auch ein Rückgang auf 0 zählt.
    midday = [(day + 40000, 12.5), (day + 40300, 0.0)]
    assert len(cleanup.classify_counter_decreases(midday, TZ)) == 1


def test_a_midnight_drop_that_comes_straight_back_is_a_glitch_not_a_reset() -> None:
    midnight = datetime(2026, 10, 6, 0, 0, tzinfo=TZ).timestamp()
    # Lebenszeitzähler: 1000 → 0 → 1000 über den Tageswechsel. Der erste Folgewert erreicht den Vorwert wieder.
    glitch = [(midnight - 300, 1000.0), (midnight + 60, 0.0), (midnight + 360, 1000.5)]
    found = cleanup.classify_counter_decreases(glitch, TZ)
    assert [item["returns"] for item in found] == [True]
    assert list(cleanup.detect_counter_decreases(glitch, TZ)) == [midnight + 60]
    # Ein echter Tageszähler steigt danach langsam: weiterhin kein Rückgang.
    daily = [(midnight - 300, 12.5), (midnight + 60, 0.0), (midnight + 360, 0.05)]
    assert cleanup.classify_counter_decreases(daily, TZ) == []
    assert cleanup.detect_counter_decreases(daily, TZ) == {}
    # Der Rückgang am Ende der Daten (noch kein Folgewert) bleibt ein Reset.
    assert cleanup.classify_counter_decreases(daily[:2], TZ) == []


def test_a_snapshot_computed_under_older_rules_is_stale_and_not_shown(tmp_path) -> None:
    import json

    index = Index(tmp_path / "index.sqlite")
    index.set_setting(
        "counter_decrease_snapshot_cache", json.dumps({"checked_at": time.time(), "rows": [_row("sensor.alt")]})
    )
    assert index.is_counter_decrease_snapshot_stale()
    assert index.get_counter_decrease_snapshot() is None

    index.set_counter_decrease_snapshot([_row("sensor.neu")])
    assert not index.is_counter_decrease_snapshot_stale()
    assert index.get_counter_decrease_snapshot()["rows"][0]["entity_id"] == "sensor.neu"
    index.close()


def test_the_row_marker_skips_a_daily_reset_but_keeps_it_for_compaction() -> None:
    day = datetime(2026, 10, 5, 23, 0, tzinfo=TZ).timestamp()
    reset = [(day, 12.5), (day + 3600 + 1300, 0.0)]
    assert len(cleanup.detect_counter_decreases(reset)) == 1  # ohne Zeitzone (Verdichtung): jeder Rückgang
    assert cleanup.detect_counter_decreases(reset, TZ) == {}
    midday = [(day + 40000, 12.5), (day + 40300, 0.0)]
    assert len(cleanup.detect_counter_decreases(midday, TZ)) == 1


def test_a_single_spike_makes_the_following_value_the_good_one() -> None:
    # 480 → 999.999 → 480,1: der Rückgang ist der gute Wert, die Spitze davor der Fehlwert.
    item = cleanup.classify_counter_decreases(_rows(479.5, 479.6, 479.7, 999.999, 479.8, 479.9, 480.0))[0]
    assert item["previous"] == 999.999 and item["value"] == 479.8
    assert item["returns"] is not True
    assert item["level_before"] == 479.7
    # Markiert wird weiterhin nichts: die Einordnung ändert nur die Anzeige.
    assert cleanup.marked_timestamps([item]) == []


def test_a_single_spike_names_its_timestamp() -> None:
    rows = _rows(479.5, 479.6, 479.7, 999.999, 479.8, 479.9, 480.0)
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["spike_marks"] == [rows[3][0]]
    assert item["high_since"] is None


def _after(*values: float) -> list[float]:
    """Genug Folgewerte im 5-Minuten-Takt, damit der Rückgang als „bleibt niedrig“ entschieden ist."""
    return [*values, *[values[-1] + (i + 1) * 0.1 for i in range(8)]]


def test_several_high_values_before_a_drop_are_a_spike_not_a_reset() -> None:
    # 4315,0 → dreimal 4319,2 → 4315,5: zu hoch waren die drei Werte, nicht 4315,5.
    rows = _rows(4314.8, 4315.0, 4319.2, 4319.2, 4319.2, *_after(4315.5))
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["value"] == 4315.5 and item["returns"] is False
    assert item["level_before"] == 4315.0
    assert item["spike_marks"] == [rows[2][0], rows[3][0], rows[4][0]]
    assert not cleanup.is_plain_reset(item)
    # Ohne die zu hohen Werte bleibt kein Rückgang übrig.
    kept = [row for row in rows if row[0] not in item["spike_marks"]]
    assert cleanup.classify_counter_decreases(kept) == []


def test_a_spike_stands_out_against_a_long_history_of_small_steps() -> None:
    # Wie der echte Fall: viele Schritte um 0,1, dann +4,2 und dreimal 4319,2, dann 4315,5.
    history = [4312.0 + i * 0.1 for i in range(31)]
    rows = _rows(*history, 4319.2, 4319.2, 4319.2, *_after(4315.5))
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["level_before"] == history[-1] and len(item["spike_marks"]) == 3


def test_a_high_run_that_keeps_counting_is_a_spike_too() -> None:
    # Versatz von +3,8, der mitläuft: 4318,8 … 4319,2, dann wieder beim echten Stand.
    rows = _rows(4315.0, 4318.8, 4318.9, 4319.0, 4319.2, *_after(4315.5))
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["level_before"] == 4315.0
    assert item["spike_marks"] == [row[0] for row in rows[1:5]]


def test_a_reset_to_zero_and_a_meter_swap_stay_resets() -> None:
    reset = cleanup.classify_counter_decreases(_rows(500, 501, *_after(0.0)))[0]
    assert cleanup.is_plain_reset(reset) and reset["spike_marks"] == []
    # Neuer Zähler bei 1200, der alte lag schon vor 4 Tagen darüber (Stundentakt).
    old = [(1_000_000.0 + i * 3600, 1300.0 + i) for i in range(100)]
    new = [(old[-1][0] + (i + 1) * 300, 1200.0 + i * 0.1) for i in range(10)]
    swap = cleanup.classify_counter_decreases(old + new)[0]
    assert cleanup.is_plain_reset(swap) and swap["high_since"] is None


def test_a_small_reset_of_a_counter_that_rose_normally_is_not_a_spike() -> None:
    # Stieg in kleinen Schritten von 590 auf 592,2, dann Rückgang auf 590,1: Vorher gab es zwar einen Wert bis 590,1,
    # aber keinen Sprung nach oben. Das ist ein Reset, keine Spitze (Demo-Boiler der Testinstanz).
    rows = _rows(*[590.0 + i * 0.2 for i in range(12)], *_after(590.1))
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["returns"] is False
    assert item["level_before"] is None and item["spike_marks"] == [] and item["high_since"] is None
    assert cleanup.is_plain_reset(item)


def test_a_reset_after_normal_big_steps_is_not_a_spike() -> None:
    # Wallbox: lädt in Schritten von 5,5 kWh, steht dann still, Reset um 5 kWh. Der Sprung vor dem Stillstand ist
    # ein üblicher Schritt, keine Spitze (Demo-Wallbox der Testinstanz).
    charging = [2170.0 + i * 5.5 for i in range(12)]
    rows = _rows(*charging, *[charging[-1]] * 6, *_after(charging[-1] - 5.0))
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["returns"] is False and cleanup.is_plain_reset(item)


def test_too_many_high_values_are_reported_as_long_high_without_marks() -> None:
    # 60 zu hohe Werte (5 Stunden): über der Grenze von 50 Werten.
    rows = _rows(4315.0, *[4319.2 + i * 0.01 for i in range(60)], *_after(4315.5))
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["level_before"] is None and item["spike_marks"] == []
    assert item["high_since"] == rows[0][0] and item["high_level"] == 4315.0
    assert not cleanup.is_plain_reset(item)
    assert cleanup.without_resets([item]) == [item]


def test_few_high_values_over_more_than_a_day_are_long_high() -> None:
    # 30 zu hohe Werte im Stundentakt: wenige Werte, aber länger als 24 Stunden.
    rows = _rows(4315.0, *[4319.2 + i * 0.01 for i in range(30)], step=3600)
    rows += [(rows[-1][0] + (i + 1) * 300, 4315.5 + i * 0.1) for i in range(10)]
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["spike_marks"] == [] and item["high_since"] == rows[0][0]


def test_a_matching_value_older_than_the_lookback_is_a_reset() -> None:
    rows = _rows(4315.0, *[4319.2 + i * 0.01 for i in range(80)], step=3600)  # 80 Stunden zu hoch
    rows += [(rows[-1][0] + (i + 1) * 300, 4315.5 + i * 0.1) for i in range(10)]
    item = cleanup.classify_counter_decreases(rows)[0]
    assert cleanup.is_plain_reset(item)


def test_a_returning_dip_carries_no_spike_fields() -> None:
    item = cleanup.classify_counter_decreases(_rows(100, 101, 150, 0, 151, 152))[-1]
    assert item["returns"] is True
    assert item["spike_marks"] == [] and item["high_since"] is None and item["level_before"] is None


def test_a_dip_and_a_reset_are_not_taken_for_a_spike() -> None:
    dip = cleanup.classify_counter_decreases(_rows(100, 101, 0, 101.5, 102))[0]
    assert dip["returns"] is True and dip["level_before"] is None
    reset = cleanup.classify_counter_decreases(_rows(500, 501, *[1 + i * 0.1 for i in range(14)]))[0]
    assert reset["level_before"] is None
