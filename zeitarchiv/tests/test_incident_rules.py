"""Aussetzer, Resets und ihre Folgefehler: Was ist der falsche Wert, und welcher ist der richtige danach?"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from app.storage import cleanup

TZ = ZoneInfo("Europe/Berlin")
HOUR = 3600.0


def _rows(*values: float, start: float = 1_000_000.0, step: float = 300.0):
    return [(start + i * step, float(v)) for i, v in enumerate(values)]


def _history(end: float, count: int = 20, inc: float = 0.5) -> list[float]:
    """Üblicher Verlauf bis ``end``, damit der übliche Anstieg bekannt ist."""
    return [end - (count - 1 - i) * inc for i in range(count)]


def _streaming(rows, *, mode="counter", factor=50.0, **options):
    return cleanup.analyze_raw_rows_page(
        lambda: iter(rows), filter_="all", page=1, page_size=1000, gap_threshold_minutes=None,
        outlier_factor=factor, tz=TZ, decimals="auto", outlier_mode=mode, **options,
    )


def _flagged(analysis, label: str) -> list[float]:
    return sorted(row["ts"] for row in analysis["rows"] if any(f["label"] == label for f in row["flags"]))


# --- Zählerrückgang: der Sprung zurück entscheidet, nicht die Uhr ------------


def test_an_outage_longer_than_30_minutes_is_a_bad_value() -> None:
    rows = _rows(*_history(115.0), 0, 0, 116.5, 117.0, step=HOUR)
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["returns"] is True
    assert cleanup.marked_timestamps([item]) == [rows[20][0], rows[21][0]]


def test_forty_zeros_at_one_minute_are_one_outage() -> None:
    rows = _rows(*_history(115.0), *[0] * 40, 115.5, 116.0, step=60.0)
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["returns"] is True and len(item["marks"]) == 40


def test_a_flicker_during_an_outage_does_not_end_it() -> None:
    rows = _rows(*_history(115.0), *[0] * 35, 0.2, 0, 0, 116.0, step=60.0)
    first = cleanup.classify_counter_decreases(rows)[0]
    assert first["returns"] is True and len(first["marks"]) == 38


def test_a_session_counter_that_overtakes_its_old_level_was_reset() -> None:
    # Steigt je Minute um 0,2, startet bei 1,8 neu und ist nach 10 Minuten wieder darüber: lauter echte Werte.
    cycle = [round(i * 0.2, 1) for i in range(10)]
    rows = _rows(*cycle, *cycle, *[round(i * 0.2, 1) for i in range(15)], step=60.0)
    found = cleanup.classify_counter_decreases(rows)
    assert [item["returns"] for item in found] == [False, False]
    assert cleanup.marked_timestamps(found) == []


def test_a_session_counter_that_overtakes_its_old_level_much_later_was_reset() -> None:
    rows = _rows(*_history(12.0), *[i * 0.5 for i in range(30)], step=HOUR)
    assert [item["returns"] for item in cleanup.classify_counter_decreases(rows)] == [False]


def test_a_counter_that_counted_on_after_the_drop_was_reset_even_if_it_jumps_later() -> None:
    # Nach dem Reset zählt er selbst bis 30, dann ein großer Schritt über den alten Stand (115).
    rows = _rows(*_history(115.0), 0, 10, 20, 30, 116, 117, step=HOUR)
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["returns"] is False


def test_a_jump_back_after_more_than_a_day_stays_a_reset() -> None:
    rows = _rows(*_history(115.0), *[0] * 30, 116.0, step=HOUR)
    assert cleanup.classify_counter_decreases(rows)[0]["returns"] is False


# --- Kleine Rückgänge: Der Stand bleibt nahe am Vorwert ----------------------
# Echte Verläufe des Demo-Boilers und des Demo-Wasserzählers; laut Generator sind alle Aussetzer.


def _boiler(end: float) -> list[float]:
    """Heizt in Schritten von etwa 0,45 kWh, dann Stillstand auf ``end``."""
    return [*_history(end, count=20, inc=0.45), end, end, end]


def test_a_small_drop_that_returns_to_the_exact_level_is_a_bad_value() -> None:
    # 1,03 kWh sind weniger als drei übliche Schritte; dass der Stand exakt wiederkehrt, ist trotzdem kein Zufall.
    rows = _rows(*_boiler(4521.219), 4520.189, 4520.189, 4521.219, 4521.219, step=1800.0)
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["returns"] is True
    assert cleanup.marked_timestamps([item]) == [rows[23][0], rows[24][0]]


def test_a_small_drop_that_keeps_counting_during_the_outage_is_a_bad_value() -> None:
    # Der Versatz von rund 1,7 kWh läuft mit (4488,558 → 4488,998), dann springt der Stand zurück.
    rows = _rows(*_boiler(4490.226), 4488.558, 4488.998, 4491.241, 4491.241, step=1800.0)
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["returns"] is True and len(item["marks"]) == 2


def test_the_good_values_between_two_outages_are_not_a_spike() -> None:
    rows = _rows(
        *_boiler(4489.799), 4487.992, 4487.992, 4489.799, 4489.799, 4490.226, 4488.558, 4488.998, 4491.241, 4491.241,
        step=1800.0,
    )
    found = cleanup.classify_counter_decreases(rows)
    assert [item["returns"] for item in found] == [True, True]
    assert [item["spike_marks"] for item in found] == [[], []]


def test_a_small_reset_that_counts_back_up_in_normal_steps_stays_a_reset() -> None:
    rows = _rows(*_boiler(4490.0), 4488.5, *[4488.5 + 0.45 * i for i in range(1, 8)], step=1800.0)
    assert [item["returns"] for item in cleanup.classify_counter_decreases(rows)] == [False]


def test_a_session_counter_with_equal_sessions_stays_a_reset() -> None:
    # Ladevorgänge zu je 5 kWh in Schritten von 2 kWh: Nach dem Neubeginn bei 0 steht er wieder genau auf 5,0.
    session = [0.0, 2.0, 4.0, 5.0]
    rows = _rows(*session * 6, 0.0, 0.0, 5.0, 5.0, step=1800.0)
    assert cleanup.classify_counter_decreases(rows)[-1]["returns"] is False


def test_one_normal_step_before_a_drop_is_not_a_spike() -> None:
    # Wasserzähler: 287,509 → 287,554 ist ein üblicher Schritt. Falsch ist nicht dieser Wert.
    rows = _rows(*_history(287.509, inc=0.04), 287.509, 287.554, 287.52, 287.52, 287.59, 287.631, step=1800.0)
    item = cleanup.classify_counter_decreases(rows)[0]
    assert item["spike_marks"] == [] and item["level_before"] is None


# --- Mitternacht --------------------------------------------------------------


def _midnight_outage():
    midnight = datetime(2026, 10, 6, 0, 0, tzinfo=TZ).timestamp()
    return midnight, _rows(*_history(1000.0), 0, 0, 1000.5, 1001.0, start=midnight - 19 * 300 - 60)


def test_two_zeros_after_midnight_are_an_outage_not_a_daily_reset() -> None:
    _midnight, rows = _midnight_outage()
    found = cleanup.classify_counter_decreases(rows, TZ)
    assert [item["returns"] for item in found] == [True]
    assert list(cleanup.detect_counter_decreases(rows, TZ)) == [rows[20][0]]
    analysis = _streaming(rows, counter_decrease_enabled=True)
    assert _flagged(analysis, "Zählerrückgang") == [rows[20][0]]


def test_a_daily_counter_that_reaches_yesterdays_level_stays_a_planned_reset() -> None:
    midnight = datetime(2026, 10, 6, 0, 0, tzinfo=TZ).timestamp()
    rows = _rows(*_history(10.0), *[i * 0.5 for i in range(23)], start=midnight - 19 * HOUR - 60, step=HOUR)
    assert cleanup.classify_counter_decreases(rows, TZ) == []
    assert cleanup.detect_counter_decreases(rows, TZ) == {}


# --- Folgefehler bei den Ausreißern --------------------------------------------


def test_the_good_value_after_a_long_outage_is_no_outlier() -> None:
    rows = _rows(*_history(130.0), *[0] * 12, 131, 131.5, 132, 132.5, step=HOUR)
    assert cleanup.detect_outliers(rows, 50, "auto", TZ, mode="counter") == {}
    assert _streaming(rows)["counts"]["outliers"] == 0


def test_a_digit_error_after_a_long_outage_is_still_an_outlier() -> None:
    rows = _rows(*_history(130.0), *[0] * 12, 1310, step=HOUR)
    assert list(cleanup.detect_outliers(rows, 50, "auto", TZ, mode="counter")) == [rows[-1][0]]


CALM = [20.0, 20.1, 20.3, 20.2, 20.0, 19.9, 20.1, 20.2, 20.4, 20.3, 20.1, 20.0]


def test_every_repeat_of_a_sensor_error_is_an_outlier() -> None:
    rows = _rows(*CALM, -127, -127, -127, -127, 20.1, 20.2, 20.0)
    expected = [row[0] for row in rows[12:16]]
    assert list(cleanup.detect_outliers(rows, 20, "auto", TZ)) == expected
    assert _flagged(_streaming(rows, mode="standard", factor=20.0), "Ausreißer") == expected


def test_a_lasting_new_level_is_marked_once() -> None:
    rows = _rows(*CALM, *[60.0] * 12)
    assert list(cleanup.detect_outliers(rows, 20, "auto", TZ)) == [rows[12][0]]


def test_a_device_switching_on_for_a_while_is_marked_once() -> None:
    # Schwankende Werte auf dem neuen Niveau sind ein laufendes Gerät, kein Sensorfehler.
    rows = _rows(*CALM, 60.0, 60.4, 59.8, 60.1, 20.1, 20.2)
    assert list(cleanup.detect_outliers(rows, 20, "auto", TZ)) == [rows[12][0]]


def test_repeats_do_not_change_the_threshold_recommendation() -> None:
    # Die Empfehlung zählt Vorfälle: vier gleiche Fehlwerte bleiben ein Vorfall.
    rows = _rows(*CALM, -127, -127, -127, -127, 20.1, 20.2, 20.0)
    profile = _streaming(rows, mode="standard", factor=20.0, outlier_tiers_since=0.0)["outlier_profile"]
    assert set(profile["tiers"].values()) == {1}


# --- Zeitraum ------------------------------------------------------------------


def test_the_hour_view_knows_the_values_before_it(client) -> None:
    from app.main import DATA_DIR, TZ as APP_TZ, index
    from app.storage import hotbuffer

    now = datetime.now(APP_TZ)
    hour = now.replace(minute=0, second=0, microsecond=0).timestamp()
    entity_id = "sensor.pytest_vorlauf"
    index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
    index.set_config(entity_id, outlier_threshold="50")
    # Vor der vollen Stunde üblicher Verlauf, ihr erster Wert ist die Spitze.
    values = [*[(hour - (30 - i) * 60, 100 + i * 0.1) for i in range(30)], (hour, 9999.0)]
    for ts, value in values:
        hotbuffer.append(DATA_DIR, entity_id, ts, value, APP_TZ)
    before, _after = cleanup.rows_around(DATA_DIR, index, entity_id, hour, hour + 3600, APP_TZ, now=now)
    assert [row[1] for row in before] == [value for _ts, value in values[:-1]]
    html = client.get(f"/entities/{entity_id}/rows", params={"filter": "outliers", "range": "hour"}).text
    assert "9999" in html.replace(".", "")
