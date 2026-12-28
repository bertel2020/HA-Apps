"""Zählersprung nach oben ausgleichen (ROADMAP 1.107): Der Versatz wird nur vom Verbrauch abgezogen, kein Rohwert ändert sich."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pyarrow.dataset as ds
import pytest

from app import energy_series, incidents
from app.storage import cleanup, counter_jump, entity_migration, entity_removal, query, rollup
from app.storage.counter_jump import JumpError
from app.storage.counter_rule import RULE_CLIP, RULE_HA, counter_deltas
from app.storage.hotbuffer import append
from app.storage.index import Index
from app.storage.rotate import rotate_all_stale

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=TZ)
ENTITY = "sensor.pytest_sprung"
JUMP = 3565.0


def _at(*parts: int) -> float:
    return datetime(*parts, tzinfo=TZ).timestamp()


@pytest.fixture
def store(tmp_path):
    index = Index(tmp_path / "index.sqlite")
    yield tmp_path, index
    index.close()


def _fill(store, rows, *, state_class="total_increasing", unit="kWh", entity_id=ENTITY, now=NOW, threshold="off"):
    data_dir, index = store
    index.get_or_create_entity(entity_id, "sensor", state_class, unit)
    index.set_config(entity_id, outlier_threshold=threshold)
    index.set_entity_hourly_rollup(entity_id, True)
    for ts, value in rows:
        append(data_dir, entity_id, ts, float(value), TZ)
    index.set_first_ts_and_add_rows(entity_id, rows[0][0], len(rows))
    index.record_write(entity_id, rows[-1][0], rows[-1][1])
    rotate_all_stale(data_dir, index, TZ, now)
    return rows


def _daily(start: datetime, days: int, first: float, *, jump_on: int | None = None, reset_on: int | None = None,
           per_day: float = 1.0, jump: float = JUMP) -> list[tuple[float, float]]:
    """Zwei Werte am Tag (6 und 18 Uhr), je ``per_day``/2 mehr. ``jump_on``/``reset_on``: Nummer des Tages, an dessen Morgen
    der Zähler springt bzw. neu bei 0 beginnt."""
    rows, value = [], first
    for number in range(days):
        day = start + timedelta(days=number)
        for hour in (6, 18):
            value += per_day / 2
            if hour == 6 and number == reset_on:
                value = 0.0
            if hour == 6 and number == jump_on:
                value += jump
            rows.append((day.replace(hour=hour).timestamp(), round(value, 3)))
    return rows


def _levels(store, entity_id=ENTITY) -> dict[str, dict[float, float]]:
    found = {}
    for level in ("stunde", "tag", "monat", "jahr"):
        path = rollup.rollup_path(store[0], entity_id, level)
        table = ds.dataset(path).to_table() if path.exists() else None
        found[level] = {} if table is None else dict(
            zip(table.column("bucket_start").to_pylist(), table.column("value").to_pylist())
        )
    return found


def _days(store, start: datetime, end: datetime, *, now=NOW, entity_id=ENTITY) -> dict[float, float]:
    rows = query._query_completed_plus_live_fine(
        store[0], store[1], entity_id, "counter", "line", start, end, TZ, now,
    )
    return {row.bucket_start: row.value for row in rows}


def _total(store, start: datetime, end: datetime, **kwargs) -> float:
    return sum(_days(store, start, end, **kwargs).values())


def _raw_hours(store, start: float, end: float, *, now=NOW, entity_id=ENTITY) -> dict[int, float]:
    """Stunden aus den Rohwerten über dasselbe Modul wie /api/energy, ohne den Stunden-Rollup."""
    slots, from_rollup = energy_series.slot_increments(
        store[0], store[1], entity_id, TZ, start, end, 900, now, query.QueryReadCache(),
    )
    assert not from_rollup
    hours: dict[int, float] = {}
    for slot, value in slots.items():
        hours[slot // 3600 * 3600] = hours.get(slot // 3600 * 3600, 0.0) + value
    return hours


def _balance(store, ts, consumed=0.0, *, now=NOW, entity_id=ENTITY, **kwargs):
    return counter_jump.balance(store[0], store[1], TZ, entity_id, ts, consumed, now, **kwargs)


def _undo(store, ts, *, entity_id=ENTITY):
    return counter_jump.undo(store[0], store[1], TZ, entity_id, ts)


def _jump_ts(rows, jump=JUMP) -> float:
    return next(after[0] for before, after in zip(rows, rows[1:]) if after[1] - before[1] >= jump * 0.9)


def _raw_rows(store, entity_id=ENTITY):
    return list(cleanup.iter_raw_rows(store[0], store[1], entity_id, 0.0, NOW.timestamp(), TZ, now=NOW))


# --- Rechenkern ---------------------------------------------------------------------------


@pytest.mark.parametrize("rule", [RULE_CLIP, RULE_HA])
def test_offset_with_a_restart_before_the_jump(rule) -> None:
    """Rechenbeispiel aus der ROADMAP: 115 kWh echter Verbrauch, Neustart, später ein Sprung um 3.565."""
    values = [1000.0, 1100.0, 0.0, 5.0, 3575.0, 3580.0]
    stamps = [float(i) for i in range(len(values))]
    assert sum(counter_deltas(values, None, rule).to_pylist()) == pytest.approx(3680.0)
    balanced = counter_deltas(values, None, rule, ts=stamps, offsets=[(4.0, JUMP)]).to_pylist()
    assert sum(balanced) == pytest.approx(115.0)
    assert balanced[4] == pytest.approx(5.0)


@pytest.mark.parametrize("rule", [RULE_CLIP, RULE_HA])
def test_offset_with_a_restart_after_the_jump(rule) -> None:
    values = [100.0, 105.0, 3670.0, 3675.0, 0.0, 7.0]
    balanced = counter_deltas(values, None, rule, ts=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0], offsets=[(2.0, JUMP)]).to_pylist()
    assert balanced == pytest.approx([0.0, 5.0, 0.0, 5.0, 0.0, 7.0])


def test_offset_belongs_to_the_first_value_from_its_time_on() -> None:
    kwargs = {"ts": [10.0, 20.0], "offsets": [(5.0, 100.0)]}
    # Der Vorgänger liegt davor: Der erste Wert trägt den Abzug, auch wenn er später liegt als der Eintrag.
    assert counter_deltas([150.0, 151.0], 40.0, RULE_CLIP, previous_ts=1.0, **kwargs).to_pylist() == [10.0, 1.0]
    # Der Vorgänger liegt schon dahinter (Fenstergrenze): Der Abzug steckt im früheren Fenster.
    assert counter_deltas([150.0, 151.0], 40.0, RULE_CLIP, previous_ts=6.0, **kwargs).to_pylist() == [110.0, 1.0]
    # Ohne Vorgänger zählt der erste Wert 0, es gibt nichts abzuziehen.
    assert counter_deltas([150.0, 151.0], None, RULE_CLIP, **kwargs).to_pylist() == [0.0, 1.0]


@pytest.mark.parametrize("rule", [RULE_CLIP, RULE_HA])
def test_offset_never_pushes_a_step_below_zero(rule) -> None:
    kwargs = {"ts": [1.0, 2.0, 3.0], "offsets": [(2.0, 50.0)]}
    assert counter_deltas([100.0, 110.0, 111.0], None, rule, **kwargs).to_pylist() == [0.0, 0.0, 1.0]
    # Ein Neustart an der Stelle: Der Schritt ist kein Sprung nach oben, er bleibt, wie er ist.
    plain = counter_deltas([100.0, 20.0, 21.0], None, rule).to_pylist()
    assert counter_deltas([100.0, 20.0, 21.0], None, rule, **kwargs).to_pylist() == plain


def test_offsets_on_the_same_step_and_on_the_same_timestamp() -> None:
    both = counter_deltas([100.0, 400.0], None, RULE_CLIP, ts=[1.0, 5.0], offsets=[(2.0, 100.0), (4.0, 150.0)])
    assert both.to_pylist() == [0.0, 50.0]
    # Zwei Zeilen zum selben Zeitpunkt, die erste noch mit dem alten Stand: Der Sprung steckt in der zweiten.
    twice = counter_deltas([100.0, 100.0, 400.0], None, RULE_CLIP, ts=[1.0, 5.0, 5.0], offsets=[(5.0, 300.0)])
    assert twice.to_pylist() == [0.0, 0.0, 0.0]


# --- Ausgleichen und Rückgängig, Rohwerte und Rollups -----------------------------------------

#: Fall → (Beginn, Tage, Tag des Sprungs)
CASES = {
    "mitten im Monat": (datetime(2025, 12, 1, tzinfo=TZ), 90, 45),
    "am Monatsersten": (datetime(2025, 12, 1, tzinfo=TZ), 90, 31),
    "am Jahreswechsel, 13 Monate zurück": (datetime(2025, 11, 1, tzinfo=TZ), 60, 3),
    "im laufenden Monat": (datetime(2026, 11, 1, tzinfo=TZ), 45, 40),
    "am Ersten des laufenden Monats": (datetime(2026, 11, 1, tzinfo=TZ), 45, 30),
}


@pytest.mark.parametrize("state_class", ["total", "total_increasing"])
@pytest.mark.parametrize("case", CASES)
def test_balance_and_undo(store, state_class, case) -> None:
    start, days, jump_on = CASES[case]
    rows = _fill(store, _daily(start, days, 100.0, jump_on=jump_on), state_class=state_class)
    end = start + timedelta(days=days)
    before, before_days, raw = _levels(store), _days(store, start, end), _raw_rows(store)
    before_hours = _raw_hours(store, rows[0][0] // 3600 * 3600, rows[-1][0] + 3600)
    ts = _jump_ts(rows)
    jump_day = datetime.fromtimestamp(ts, TZ).replace(hour=0).timestamp()
    assert before_days[jump_day] == pytest.approx(JUMP + 1.0)

    entry = _balance(store, ts, 0.5)
    assert entry["offset"] == pytest.approx(JUMP)
    after = _days(store, start, end)
    assert after[jump_day] == pytest.approx(1.0)
    assert {day: value for day, value in after.items() if day != jump_day} == {
        day: value for day, value in before_days.items() if day != jump_day
    }
    assert sum(after.values()) == pytest.approx(days - 0.5)
    assert _raw_rows(store) == raw

    # Rohwerte und Stunden-Rollup ergeben dieselben Stunden, und ein vollständiger Neuaufbau ändert nichts.
    hours = _raw_hours(store, rows[0][0] // 3600 * 3600, rows[-1][0] + 3600)
    from_rollup = {row.bucket_start: row.value for row in query._hourly_rows(
        store[0], store[1], ENTITY, "counter", start, end, TZ, NOW, None,
    )}
    assert {k: v for k, v in hours.items() if v} == pytest.approx({k: v for k, v in from_rollup.items() if v})
    patched = _levels(store)
    rollup.rebuild_entity_rollups(store[0], ENTITY, "counter", TZ, hourly_rollup=True, index=store[1])
    assert _levels(store) == patched

    assert _undo(store, entry["ts"])["offset"] == pytest.approx(JUMP)
    assert _levels(store) == before  # auf den Rechenfehler genau, nicht nur ungefähr
    assert _days(store, start, end) == before_days
    assert _raw_hours(store, rows[0][0] // 3600 * 3600, rows[-1][0] + 3600) == before_hours
    assert _undo(store, entry["ts"]) is None


def test_the_year_rollup_follows(store) -> None:
    rows = _fill(store, _daily(datetime(2024, 1, 1, tzinfo=TZ), 366 + 31, 100.0, jump_on=6))
    year = _at(2024, 1, 1)
    before = _levels(store)
    assert before["jahr"][year] == pytest.approx(JUMP + 365.5)
    entry = _balance(store, _jump_ts(rows), 0.5)
    assert _levels(store)["jahr"][year] == pytest.approx(365.5)
    _undo(store, entry["ts"])
    assert _levels(store) == before


def test_the_sub_day_view_and_a_cut_day_use_the_offset(store) -> None:
    rows = _fill(store, _daily(datetime(2026, 1, 1, tzinfo=TZ), 40, 100.0, jump_on=10))
    ts = _jump_ts(rows)
    _balance(store, ts, 0.5)
    day = datetime(2026, 1, 11, tzinfo=TZ)
    fine = query._query_live_fine(
        store[0], store[1], ENTITY, "counter", "day", "line", day, day + timedelta(days=1), TZ, NOW,
    )
    assert sum(row.value for row in fine) == pytest.approx(1.0)
    # Bis 12 Uhr, also mitten im Tag abgeschnitten: aus den Rohwerten.
    cut = query._fine_rows_until(store[0], store[1], ENTITY, "counter", "tag", day, day.replace(hour=12), TZ, NOW)
    assert sum(row.value for row in cut) == pytest.approx(0.5)
    # Beginnt das Fenster hinter dem Sprung, gehört der Abzug nicht hinein.
    later = query._fine_rows_until(
        store[0], store[1], ENTITY, "counter", "tag", day.replace(hour=12), day.replace(hour=20), TZ, NOW,
    )
    assert sum(row.value for row in later) == pytest.approx(0.5)


def test_the_month_row_of_the_running_month(store) -> None:
    rows = _fill(store, _daily(datetime(2026, 11, 20, tzinfo=TZ), 25, 100.0, jump_on=15))
    _balance(store, _jump_ts(rows), 0.5)
    row = query._month_live_row(store[0], store[1], ENTITY, "counter", datetime(2026, 12, 1, tzinfo=TZ), NOW, NOW, TZ)
    assert row.value == pytest.approx(14.0)


def test_two_jumps(store) -> None:
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = _daily(start, 60, 100.0, jump_on=10)
    rows = [(ts, value + (500.0 if ts >= _at(2026, 2, 5) else 0.0)) for ts, value in rows]
    _fill(store, rows)
    first = _balance(store, _jump_ts(rows), 0.5)
    second_ts = next(ts for ts, _value in rows if ts >= _at(2026, 2, 5))
    shown = counter_jump.preview(store[0], store[1], TZ, ENTITY, second_ts, 0.5, NOW)
    # Das Jahr „bisher“ enthält den ersten Ausgleich schon.
    assert shown["periods"]["year"]["before"] == pytest.approx(559.5)
    assert shown["periods"]["year"]["after"] == pytest.approx(59.5)
    second = _balance(store, second_ts, 0.5)
    end = start + timedelta(days=60)
    assert _total(store, start, end) == pytest.approx(59.5)
    _undo(store, first["ts"])
    assert _total(store, start, end) == pytest.approx(59.5 + JUMP)
    _undo(store, second["ts"])
    assert _total(store, start, end) == pytest.approx(59.5 + JUMP + 500)


@pytest.mark.parametrize("state_class", ["total", "total_increasing"])
@pytest.mark.parametrize(("reset_on", "jump_on"), [(10, 40), (40, 10)])
def test_a_restart_before_or_after_the_jump(store, state_class, reset_on, jump_on) -> None:
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = _fill(store, _daily(start, 60, 5000.0, jump_on=jump_on, reset_on=reset_on), state_class=state_class)
    before = _total(store, start, start + timedelta(days=60))
    _balance(store, _jump_ts(rows), 0.5)
    assert _total(store, start, start + timedelta(days=60)) == pytest.approx(before - JUMP)


# --- Wert am Sprung markiert, entfernt, verdichtet, korrigiert -----------------------------------


@pytest.mark.parametrize("day", [10, 30], ids=["mitten im Monat", "letzter Wert des Monats"])
def test_the_value_at_the_jump_is_removed(store, day) -> None:
    """Der Abzug wandert auf den nächsten Wert, bei der letzten Zeile des Monats in den Folgemonat."""
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = _daily(start, 60, 100.0)
    at = start.replace(day=day + 1, hour=18).timestamp()
    rows = [(ts, value + (JUMP if ts >= at else 0.0)) for ts, value in rows]
    _fill(store, rows)
    _balance(store, at, 0.5)
    end = start + timedelta(days=60)
    assert _total(store, start, end) == pytest.approx(59.5)
    cleanup.soft_delete(store[1], ENTITY, [at], deleted_at=time.time())
    assert sum(_raw_hours(store, start.timestamp(), end.timestamp()).values()) == pytest.approx(59.5)
    cleanup.purge_archived_months(store[0], store[1], TZ, NOW)
    assert _total(store, start, end) == pytest.approx(59.5)
    assert sum(_raw_hours(store, start.timestamp(), end.timestamp()).values()) == pytest.approx(59.5)
    (entry,) = counter_jump.listing(store[0], store[1], TZ, ENTITY, NOW)
    assert entry["status"] == "ok"
    assert entry["row_ts"] > at
    patched = _levels(store)
    rollup.rebuild_entity_rollups(store[0], ENTITY, "counter", TZ, hourly_rollup=True, index=store[1])
    assert _levels(store) == patched
    _undo(store, entry["ts"])
    assert _total(store, start, end) == pytest.approx(59.5 + JUMP)


def test_the_first_jumped_value_was_already_marked(store) -> None:
    """Wer den Ausreißer erst gelöscht hat, gleicht am nächsten Wert aus. Der Rollup kennt die Markierung noch nicht: Dort
    steckt der Sprung weiter im markierten Wert, und der Ausgleich muss auch da wirken."""
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = _fill(store, _daily(start, 60, 100.0, jump_on=10))
    marked = _jump_ts(rows)
    following = next(ts for ts, _value in rows if ts > marked)
    cleanup.soft_delete(store[1], ENTITY, [marked], deleted_at=time.time())
    end = start + timedelta(days=60)
    shown = counter_jump.preview(store[0], store[1], TZ, ENTITY, following, 1.0, NOW)
    entry = _balance(store, following, 1.0)
    assert entry["row_ts"] == following
    assert _total(store, start, end) == pytest.approx(59.5)
    assert shown["periods"]["year"]["after"] == pytest.approx(59.5)
    assert sum(_raw_hours(store, start.timestamp(), end.timestamp()).values()) == pytest.approx(59.5)
    cleanup.purge_archived_months(store[0], store[1], TZ, NOW)
    assert _total(store, start, end) == pytest.approx(59.5)


def test_compacting_keeps_the_offset(store) -> None:
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = [(start.timestamp() + i * 600.0, 100.0 + i * 0.01 + (JUMP if i >= 2005 else 0.0)) for i in range(6000)]
    _fill(store, rows)
    _balance(store, rows[2005][0], 0.01)
    end = datetime(2026, 2, 12, tzinfo=TZ)
    assert _total(store, start, end) == pytest.approx(59.99)
    before = _days(store, start, end)
    cleanup.compact_raw_values(store[0], store[1], ENTITY, start.timestamp(), _at(2026, 2, 1), "1h", TZ, now=NOW)
    assert len(_raw_rows(store)) < 3000
    # Das Verdichten schiebt Zuwachs um höchstens eine Stunde über die Tagesgrenze, mit und ohne Ausgleich.
    assert _days(store, start, end) == pytest.approx(before, abs=0.0501)
    assert sum(_raw_hours(store, start.timestamp(), end.timestamp()).values()) == pytest.approx(59.99)
    assert counter_jump.listing(store[0], store[1], TZ, ENTITY, NOW)[0]["status"] == "ok"


def test_correcting_the_values_makes_the_entry_outdated(store) -> None:
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = _fill(store, _daily(start, 40, 100.0))
    at = _at(2026, 1, 20, 18)
    value = dict(rows)[at]
    cleanup.correct_raw_value(store[0], store[1], ENTITY, at, value, value + JUMP, TZ)
    entry = _balance(store, at)
    assert counter_jump.listing(store[0], store[1], TZ, ENTITY, NOW)[0]["status"] == "ok"
    cleanup.correct_raw_value(store[0], store[1], ENTITY, at, value + JUMP, value, TZ)
    (listed,) = counter_jump.listing(store[0], store[1], TZ, ENTITY, NOW)
    assert listed["status"] == "outdated"
    # Der Schritt sinkt höchstens auf 0, nie darunter.
    assert min(_days(store, start, start + timedelta(days=40)).values()) >= 0
    _undo(store, entry["ts"])
    assert _total(store, start, start + timedelta(days=40)) == pytest.approx(39.5)


def test_an_interrupted_balance_is_finished_on_start(store, monkeypatch) -> None:
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = _fill(store, _daily(start, 60, 100.0, jump_on=10))
    original = rollup.replace_month
    monkeypatch.setattr(rollup, "replace_month", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Absturz")))
    with pytest.raises(RuntimeError):
        _balance(store, _jump_ts(rows), 0.5)
    monkeypatch.setattr(rollup, "replace_month", original)
    assert rollup.repair_pending(store[0], store[1], TZ) == 1
    assert _total(store, start, start + timedelta(days=60)) == pytest.approx(59.5)
    with monkeypatch.context() as patch:
        patch.setattr(rollup, "replace_month", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Absturz")))
        with pytest.raises(RuntimeError):
            _undo(store, _jump_ts(rows))
    rollup.repair_pending(store[0], store[1], TZ)
    assert _total(store, start, start + timedelta(days=60)) == pytest.approx(59.5 + JUMP)


# --- Vorschau und Fehlerfälle -------------------------------------------------------------


def test_preview_matches_the_result(store) -> None:
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = _fill(store, _daily(start, 60, 100.0, jump_on=10))
    ts = _jump_ts(rows)
    shown = counter_jump.preview(store[0], store[1], TZ, ENTITY, ts, 0.5, NOW)
    assert (shown["ts"], shown["previous_ts"]) == (ts, _at(2026, 1, 10, 18))
    assert shown["jump"] == pytest.approx(JUMP + 0.5)
    assert shown["offset"] == pytest.approx(JUMP)
    assert shown["periods"]["day"] == {
        "start": _at(2026, 1, 11), "before": pytest.approx(JUMP + 1.0), "after": pytest.approx(1.0),
    }
    assert shown["periods"]["month"]["after"] == pytest.approx(30.5)
    assert shown["periods"]["year"]["after"] == pytest.approx(59.5)
    assert store[1].list_counter_jumps(ENTITY) == []
    _balance(store, ts, 0.5)
    assert _total(store, start, start + timedelta(days=60)) == pytest.approx(shown["periods"]["year"]["after"])


def _code(call, *args, **kwargs) -> str:
    with pytest.raises(JumpError) as error:
        call(*args, **kwargs)
    return error.value.code


def test_errors(store) -> None:
    rows = _fill(store, _daily(datetime(2026, 1, 1, tzinfo=TZ), 40, 100.0, jump_on=10, reset_on=30))
    ts = _jump_ts(rows)
    assert _code(_balance, store, ts + 1.0) == "not_found"
    assert _code(_balance, store, rows[0][0]) == "no_previous"
    assert _code(_balance, store, _at(2026, 1, 31, 6)) == "not_risen"
    assert _code(_balance, store, ts, -1.0) == "invalid_consumption"
    assert _code(_balance, store, ts, JUMP + 0.5) == "invalid_consumption"
    assert _code(_balance, store, ts, float("nan")) == "invalid_consumption"
    assert _code(_balance, store, ts, 0.0, expected_jump=12.0) == "changed"
    assert store[1].list_counter_jumps(ENTITY) == []
    _balance(store, ts, 0.0, expected_jump=JUMP + 0.5)
    assert _code(_balance, store, ts) == "already_balanced"
    store[1].get_or_create_entity("sensor.pytest_messwert", "sensor", "measurement", "W")
    assert _code(_balance, store, ts, entity_id="sensor.pytest_messwert") == "not_a_counter"


# --- Ausreißer, Auffällige Werte, Verlauf ---------------------------------------------------


def test_the_value_is_no_longer_an_outlier(store) -> None:
    rows = _fill(store, _daily(datetime(2026, 12, 1, tzinfo=TZ), 19, 100.0, jump_on=14), threshold="50")
    data_dir, index = store
    ts = _jump_ts(rows)

    def findings() -> set[float]:
        window = [(t, v) for t, v in _raw_rows(store) if t >= _at(2026, 12, 14)]
        outliers, _drops = cleanup.window_findings(
            data_dir, index, ENTITY, window, _at(2026, 12, 14), NOW.timestamp(), TZ, now=NOW, factor=50.0,
            decimals="auto", mode="counter", counter=True, resets_normal=False,
        )
        return set(outliers)

    def counted() -> int:
        from app import cleanup_stats

        return cleanup_stats.alltime_counts(data_dir, index, TZ, index.get_entity(ENTITY), NOW, force=True)["outliers"]

    assert findings() == {ts}
    assert counted() == 1
    entry = _balance(store, ts, 0.5)
    assert findings() == set()
    assert counted() == 0
    _undo(store, entry["ts"])
    assert findings() == {ts}


def test_the_incident_is_done_and_can_be_undone_there(store) -> None:
    data_dir, index = store
    rows = _fill(store, _daily(datetime(2026, 12, 1, tzinfo=TZ), 19, 100.0, jump_on=14), threshold="50")
    ts = _jump_ts(rows)
    incidents.refresh_entity(data_dir, index, TZ, ENTITY, NOW)
    (event,) = incidents.overview(index, NOW)["open"]
    assert (event["type"], event["ts"]) == ("step", ts)
    assert incidents.detail(data_dir, index, TZ, ENTITY, event["id"], NOW)["effect"]["step"] == pytest.approx(JUMP + 0.5)

    _balance(store, ts, 0.5)
    incidents.refresh_entity(data_dir, index, TZ, ENTITY, NOW)
    view = incidents.overview(index, NOW)
    assert view["open"] == []
    (done,) = view["done"]
    assert (done["done"]["how"], done["type"], done["ts"]) == ("balanced", "step", ts)
    effect = incidents.detail(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW)["effect"]
    assert effect["step"] == pytest.approx(0.5)
    assert effect["dirty"] == pytest.approx(effect["clean"])

    assert incidents.undo(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW)
    assert not incidents.undo(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW)
    view = incidents.overview(index, NOW)
    assert [e["type"] for e in view["open"]] == ["step"]
    assert view["done"] == []


def _spread(at: datetime, *rises: float, days: int = 40) -> tuple[list[tuple[float, float]], float, float]:
    """Halbstündlich 0,5 kWh, ab ``at`` steigt der Zähler dazu in jedem Schritt um ``rises``. Dazu erster und letzter
    Zeitpunkt des Anstiegs."""
    first, value, rows = at - timedelta(days=2), 100.0, []
    for number in range(days * 48):
        ts = first.timestamp() + number * 1800
        step = round((ts - at.timestamp()) / 1800)
        value += 0.5 + (rises[step] if 0 <= step < len(rises) else 0.0)
        rows.append((ts, round(value, 3)))
    return rows, at.timestamp(), at.timestamp() + (len(rises) - 1) * 1800


@pytest.mark.parametrize("at", [
    datetime(2026, 3, 10, 12, 0, tzinfo=TZ), datetime(2026, 3, 10, 23, 30, tzinfo=TZ),
    datetime(2026, 3, 31, 23, 30, tzinfo=TZ), datetime(2026, 12, 10, 12, 0, tzinfo=TZ),
], ids=["ein Tag", "ueber Mitternacht", "ueber den Monatswechsel", "laufender Monat"])
def test_a_rise_over_several_values_is_balanced_and_undone_as_a_whole(store, at) -> None:
    rises = (300.0, 200.0, 100.0)
    days = 9 if at.month == 12 else 40
    rows, ts, until = _spread(at, *rises, days=days)
    plain, _ts, _until = _spread(at, days=days)
    _fill(store, rows)
    _fill(store, plain, entity_id="sensor.pytest_echt")
    span = (at - timedelta(days=5), at + timedelta(days=50))
    before, levels, raw = _days(store, *span), _levels(store), _raw_rows(store)

    shown = counter_jump.preview(store[0], store[1], TZ, ENTITY, ts, 1.5, NOW, until)
    assert (shown["steps"], shown["end_ts"], shown["jump"]) == (3, until, pytest.approx(601.5))
    entry = _balance(store, ts, 1.5, until=until, expected_jump=shown["jump"])
    assert (entry["ts"], entry["offset"], entry["consumed"]) == (ts, pytest.approx(600.0), pytest.approx(1.5))
    after = _days(store, *span)
    assert sum(before.values()) - sum(after.values()) == pytest.approx(600.0)
    for name, key in (("day", at.replace(hour=0, minute=0)), ("month", at.replace(day=1, hour=0, minute=0))):
        assert shown["periods"][name]["start"] == key.timestamp()
    assert after[at.replace(hour=0, minute=0).timestamp()] == pytest.approx(shown["periods"]["day"]["after"])
    real = _days(store, *span, entity_id="sensor.pytest_echt")
    assert after.keys() == real.keys()
    # Der echte Verbrauch verteilt sich nach der Größe der Schritte: höchstens er selbst liegt an einem anderen Tag.
    assert all(after[day] == pytest.approx(real[day], abs=1.5) for day in real)
    assert _raw_rows(store) == raw

    second = store[1].list_counter_jumps(ENTITY)[1]["ts"]
    assert _undo(store, second)["offset"] == pytest.approx(600.0)
    assert store[1].list_counter_jumps(ENTITY) == []
    assert _days(store, *span) == before
    assert _levels(store) == levels
    logged = store[1].list_entity_actions_for_entity(ENTITY)
    assert [(row["action"], row["rows_affected"]) for row in logged] == [("jump_undo", 3), ("jump_balance", 3)]


def test_the_rise_ends_where_the_counter_falls(store) -> None:
    rows, ts, until = _spread(datetime(2026, 3, 10, 12, 0, tzinfo=TZ), 300.0, 200.0, -50.0, 100.0)
    _fill(store, rows)
    entry = _balance(store, ts, until=until)
    assert (entry["steps"], entry["end_ts"], entry["offset"]) == (2, ts + 1800, pytest.approx(501.0))


def test_a_balanced_step_inside_the_rise_is_refused(store) -> None:
    rows, ts, until = _spread(datetime(2026, 3, 10, 12, 0, tzinfo=TZ), 300.0, 200.0, 100.0)
    _fill(store, rows)
    _balance(store, ts + 1800)
    with pytest.raises(JumpError) as error:
        _balance(store, ts, until=until)
    assert error.value.code == "already_balanced"
    assert len(store[1].list_counter_jumps(ENTITY)) == 1


def test_the_incident_over_several_values_is_done_with_one_balance(store) -> None:
    data_dir, index = store
    rows, ts, until = _spread(datetime(2026, 12, 10, 12, 0, tzinfo=TZ), 300.0, 200.0, 100.0, days=9)
    _fill(store, rows, threshold="50")
    incidents.refresh_entity(data_dir, index, TZ, ENTITY, NOW)
    (event,) = incidents.overview(index, NOW)["open"]
    assert (event["type"], event["ts"], event["end"]) == ("step", ts, until)
    shown = counter_jump.preview(data_dir, index, TZ, ENTITY, ts, 0.0, NOW, until)
    assert shown["jump"] == pytest.approx(event["value"] - event["previous"])

    _balance(store, ts, 1.5, until=until)
    incidents.refresh_entity(data_dir, index, TZ, ENTITY, NOW)
    view = incidents.overview(index, NOW)
    assert view["open"] == []
    (done,) = view["done"]
    assert (done["ts"], done["end"], done["value"] - done["previous"]) == (ts, until, pytest.approx(601.5))
    effect = incidents.detail(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW)["effect"]
    assert (effect["step_raw"], effect["step"]) == (pytest.approx(601.5), pytest.approx(1.5))
    assert incidents.undo(data_dir, index, TZ, ENTITY, done["done"]["id"], NOW)
    assert index.list_counter_jumps(ENTITY) == []


def test_balancing_replaces_an_earlier_acknowledgement(store) -> None:
    data_dir, index = store
    rows = _fill(store, _daily(datetime(2026, 12, 1, tzinfo=TZ), 19, 100.0, jump_on=14), threshold="50")
    incidents.refresh_entity(data_dir, index, TZ, ENTITY, NOW)
    (event,) = incidents.overview(index, NOW)["open"]
    assert incidents.keep(data_dir, index, TZ, ENTITY, event["id"], NOW)
    _balance(store, _jump_ts(rows))
    assert [e["done"]["how"] for e in incidents.overview(index, NOW)["done"]] == ["balanced"]


def test_the_history_knows_both_steps(store) -> None:
    rows = _fill(store, _daily(datetime(2026, 1, 1, tzinfo=TZ), 40, 100.0, jump_on=10))
    entry = _balance(store, _jump_ts(rows), 0.5)
    _undo(store, entry["ts"])
    logged = store[1].list_entity_actions_for_entity(ENTITY)
    assert [row["action"] for row in logged] == ["jump_undo", "jump_balance"]


# --- Entität löschen, übertragen, Einheit, Sicherung ------------------------------------------------


@pytest.mark.parametrize("remove", ["delete_all_values", "delete_entity"])
def test_deleting_values_or_the_entity_removes_the_entries(store, remove) -> None:
    rows = _fill(store, _daily(datetime(2026, 1, 1, tzinfo=TZ), 40, 100.0, jump_on=10))
    _balance(store, _jump_ts(rows))
    getattr(entity_removal, remove)(store[0], store[1], ENTITY)
    assert store[1].list_counter_jumps(ENTITY) == []


def test_clearing_everything_removes_the_entries(store) -> None:
    rows = _fill(store, _daily(datetime(2026, 1, 1, tzinfo=TZ), 40, 100.0, jump_on=10))
    _balance(store, _jump_ts(rows))
    store[1].clear_all_values()
    assert store[1].list_counter_jumps() == []


@pytest.mark.parametrize("post_action", ["delete", "keep"])
def test_a_transfer_takes_the_entries_along_in_the_target_unit(store, post_action) -> None:
    data_dir, index = store
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = _fill(store, _daily(start, 60, 100.0, jump_on=10))
    late = _at(2026, 2, 20, 6)
    _balance(store, _jump_ts(rows), 0.5)
    target = "sensor.pytest_sprung_neu"
    _fill(store, [(ts, 1000.0 * i) for i, (ts, _v) in enumerate(rows) if ts >= late], entity_id=target, unit="Wh")
    entity_migration.execute_migration(data_dir, index, ENTITY, target, TZ, factor=1000.0, post_action=post_action)
    (entry,) = index.list_counter_jumps(target)
    assert (entry["offset"], entry["unit"]) == (pytest.approx(JUMP * 1000), "Wh")
    assert _total(store, start, datetime(2026, 2, 19, tzinfo=TZ), entity_id=target) == pytest.approx(48_500.0)
    assert len(index.list_counter_jumps(ENTITY)) == (1 if post_action == "keep" else 0)


def test_a_transfer_leaves_entries_behind_whose_values_stay_behind(store) -> None:
    data_dir, index = store
    rows = _fill(store, _daily(datetime(2026, 1, 1, tzinfo=TZ), 60, 100.0, jump_on=40))
    _balance(store, _jump_ts(rows))
    target = "sensor.pytest_sprung_neu"
    _fill(store, [(ts, value) for ts, value in rows if ts >= _at(2026, 1, 20)], entity_id=target)
    entity_migration.execute_migration(data_dir, index, ENTITY, target, TZ, post_action="keep")
    assert index.list_counter_jumps(target) == []


def test_the_offset_follows_the_unit_of_the_entity(store) -> None:
    rows = _fill(store, _daily(datetime(2026, 1, 1, tzinfo=TZ), 40, 100.0, jump_on=10))
    index = store[1]
    _balance(store, _jump_ts(rows), 0.5)
    with index._lock, index._conn:
        index._conn.execute("UPDATE entities SET unit = 'Wh' WHERE entity_id = ?", (ENTITY,))
    assert index.counter_offsets(ENTITY) == ((_jump_ts(rows), pytest.approx(JUMP * 1000)),)
    with index._lock, index._conn:
        index._conn.execute("UPDATE entities SET unit = 'm³' WHERE entity_id = ?", (ENTITY,))
    assert index.counter_offsets(ENTITY) == ((_jump_ts(rows), pytest.approx(JUMP)),)


def test_an_old_database_gets_the_table(tmp_path) -> None:
    index = Index(tmp_path / "index.sqlite")
    with index._lock, index._conn:
        index._conn.execute("DROP TABLE counter_jumps")
    index.close()
    index = Index(tmp_path / "index.sqlite")
    assert index.list_counter_jumps() == []
    assert index.counter_offsets(ENTITY) == ()
    index.close()


def test_backup_refreshes_the_entries_with_the_files(store, tmp_path) -> None:
    from app.storage.backup import ENTITY_STATE_TABLES, _refresh_entity_state

    assert "counter_jumps" in ENTITY_STATE_TABLES
    rows = _fill(store, _daily(datetime(2026, 1, 1, tzinfo=TZ), 40, 100.0, jump_on=10))
    other = Index(tmp_path / "other.sqlite")
    _balance(store, _jump_ts(rows))
    _refresh_entity_state(store[1]._conn, other._conn, ENTITY)
    other._conn.commit()
    assert len(other.list_counter_jumps(ENTITY)) == 1
    other.close()


def test_a_type_change_keeps_the_offset(store) -> None:
    """Meldet Home Assistant die state_class kurz nicht, entstehen die Rollups neu, danach wieder als Zähler."""
    data_dir, index = store
    start = datetime(2026, 1, 1, tzinfo=TZ)
    rows = _fill(store, _daily(start, 40, 100.0, jump_on=10))
    _balance(store, _jump_ts(rows), 0.5)
    for new_type in ("standard", "counter"):
        rollup.rebuild_entity_rollups(data_dir, ENTITY, new_type, TZ, hourly_rollup=True, index=index)
    assert _total(store, start, start + timedelta(days=40)) == pytest.approx(39.5)


# --- Ohne Eintrag bleibt alles beim Alten ----------------------------------------------------------


def test_without_an_entry_the_subtraction_is_never_reached(store, monkeypatch) -> None:
    from app.storage import counter_rule

    def fail(*_args, **_kwargs):
        raise AssertionError("ohne Eintrag darf der Abzug nicht laufen")

    monkeypatch.setattr(counter_rule, "_subtract_offsets", fail)
    start = datetime(2026, 11, 1, tzinfo=TZ)
    _fill(store, _daily(start, 45, 100.0, jump_on=10))
    assert _total(store, start, start + timedelta(days=45)) == pytest.approx(44.5 + JUMP)
    assert _raw_hours(store, start.timestamp(), NOW.timestamp())


def test_a_selective_restore_and_its_undo_keep_the_entries(store) -> None:
    import json

    from app.storage.restore_selective import _clear_entity_db, _restore_db_snapshots, _snapshot_entity_db

    index = store[1]
    rows = _fill(store, _daily(datetime(2026, 1, 1, tzinfo=TZ), 40, 100.0, jump_on=10))
    _balance(store, _jump_ts(rows), 0.5)
    before = index.list_counter_jumps(ENTITY)
    with index._lock, index._conn:
        snapshot = json.loads(json.dumps(_snapshot_entity_db(index._conn, ENTITY)))  # so liegt sie in der Rollback-Datei
        _clear_entity_db(index._conn, ENTITY)
    assert index.list_counter_jumps(ENTITY) == []
    _restore_db_snapshots(index, [ENTITY], {ENTITY: snapshot}, [])
    assert index.list_counter_jumps(ENTITY) == before
    del snapshot["counter_jumps"]  # Rollback-Info von vor diesem Update
    _restore_db_snapshots(index, [ENTITY], {ENTITY: snapshot}, [])
    assert index.list_counter_jumps(ENTITY) == []
