"""Sammelaktion „Fehlwerte markieren“ in Housekeeping → Zählerrückgänge und die Einordnung
der Rückgänge auf der Bereinigungsseite einer Entität (counter_bulk.py)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from app import counter_bulk
from app.storage import cleanup, hotbuffer
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")


def _seed(tmp_path):
    """Zwei Zähler: z1 fällt kurz auf 0 und kehrt zurück (Fehlwert), z2 fällt und bleibt niedrig."""
    index = Index(tmp_path / "index.sqlite")
    now = datetime.now(TZ)
    base = now.timestamp() - 6 * 3600
    for entity_id, values in (
        ("sensor.z1", [100.0, 101.0, 0.0, 101.5, 102.0]),
        ("sensor.z2", [500.0, 501.0, 1.0] + [1.0 + i * 0.1 for i in range(1, 14)]),
    ):
        index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
        for i, value in enumerate(values):
            hotbuffer.append(tmp_path, entity_id, base + i * 300, value, TZ)
    return index, now, base


def test_only_the_returning_decreases_are_marked_and_the_snapshot_follows(tmp_path) -> None:
    index, now, base = _seed(tmp_path)
    index.set_counter_decrease_snapshot(cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now))

    outcome = counter_bulk.mark_returning(tmp_path, index, TZ, now=now)

    assert outcome["entities"] == {"sensor.z1": 1}
    assert outcome["values"] == 1
    # Genau der Fehlwert ist markiert, der Wert davor und danach nicht.
    assert index.get_deleted_counts("sensor.z1", base, base + 3600) == {base + 2 * 300: 1}
    assert index.get_deleted_counts("sensor.z2", base, base + 6 * 3600) == {}
    # Der Schnappschuss kennt nur noch den Zähler, der niedrig bleibt.
    rows = index.get_counter_decrease_snapshot()["rows"]
    assert [row["entity_id"] for row in rows] == ["sensor.z2"]
    index.close()


def test_the_bulk_marking_can_be_undone_as_the_same_batch(tmp_path) -> None:
    index, now, base = _seed(tmp_path)
    index.set_counter_decrease_snapshot(cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now))
    outcome = counter_bulk.mark_returning(tmp_path, index, TZ, now=now)

    restored = counter_bulk.undo_batch(tmp_path, index, TZ, outcome["batch_at"], list(outcome["entities"]))

    assert restored == 1
    assert index.get_deleted_counts("sensor.z1", base, base + 3600) == {}
    assert {row["entity_id"] for row in index.get_counter_decrease_snapshot()["rows"]} == {"sensor.z1", "sensor.z2"}
    actions = [row["action"] for row in index.list_entity_actions_for_entity("sensor.z1", limit=10)]
    assert "mark" in actions and "undo" in actions
    index.close()


def test_without_a_snapshot_nothing_is_marked(tmp_path) -> None:
    index, now, _ = _seed(tmp_path)
    assert counter_bulk.mark_returning(tmp_path, index, TZ, now=now)["entities"] == {}
    index.close()


def test_the_cleanup_page_gets_a_verdict_for_each_flagged_decrease(tmp_path) -> None:
    index, now, base = _seed(tmp_path)
    label = "Zählerrückgang"
    rows = [
        {"ts": base + 2 * 300, "flags": [{"label": label, "reason": "x"}]},
        {"ts": base + 1 * 300, "flags": []},
    ]
    assert counter_bulk.verdicts_for_rows(tmp_path, index, TZ, "sensor.z1", rows, now=now) == {base + 2 * 300: True}
    assert counter_bulk.verdicts_for_rows(tmp_path, index, TZ, "sensor.z2", [rows[0]], now=now) == {base + 2 * 300: False}
    assert counter_bulk.verdicts_for_rows(tmp_path, index, TZ, "sensor.z1", [rows[1]], now=now) == {}
    index.close()


def test_a_flagged_row_without_assessment_counts_as_open(tmp_path) -> None:
    """Markierung und Einordnung rechnen getrennt. Findet die Einordnung eine markierte Zeile
    nicht, steht sie als „Noch offen“ da, nicht ohne Einordnung."""
    index, now, base = _seed(tmp_path)
    rows = [{"ts": base + 1 * 300, "flags": [{"label": "Zählerrückgang", "reason": "x"}]}]
    details = counter_bulk.verdict_details_for_rows(tmp_path, index, TZ, "sensor.z1", rows, now=now)
    assert details[base + 1 * 300]["returns"] is None
    assert details[base + 1 * 300]["note"] == "Zu wenig Folgewerte für eine Einschätzung."
    assert counter_bulk.verdicts_for_rows(tmp_path, index, TZ, "sensor.z1", rows, now=now) == {}
    index.close()


def _seed_live(index, data_dir, now):
    # Nur 40 Minuten zurück; abgefragt wird der Bereich „alle“, weil „Tag“ um Mitternacht beginnt
    # und der Test in den ersten 40 Minuten des Tages sonst ins Leere liefe.
    base = now.timestamp() - 2400
    index.get_or_create_entity("sensor.pytest_bulk", "sensor", "total_increasing", "kWh")
    for i, value in enumerate([100.0, 101.0, 0.0, 101.5, 102.0]):
        hotbuffer.append(data_dir, "sensor.pytest_bulk", base + i * 300, value, TZ)
    # Der Bereich „alle“ beginnt beim ersten Wert der Entität, den nur der Index kennt.
    with index._lock, index._conn:
        index._conn.execute("UPDATE entities SET first_ts = ? WHERE entity_id = ?", (base, "sensor.pytest_bulk"))
    return base


def test_the_routes_mark_show_the_undo_hint_and_take_it_back(client) -> None:
    from app.main import DATA_DIR, index

    now = datetime.now(TZ)
    base = _seed_live(index, DATA_DIR, now)
    try:
        index.set_counter_decrease_snapshot(cleanup.scan_counter_decreases(DATA_DIR, index, TZ, now=now))
        page = client.get("/housekeeping").text
        assert "housekeeping/counter-decreases/mark-returning" in page
        assert "1 Fehlwert" in page
        assert "vorher" in page  # der Dialog nennt den betroffenen Wert, nicht nur die Anzahl
        assert 'data-confirm-label="1 Fehlwert markieren"' in page

        marked = client.post("/housekeeping/counter-decreases/mark-returning")
        assert marked.status_code == 200
        assert "housekeeping/counter-decreases/undo" in marked.text
        assert "entities/sensor.pytest_bulk/cleanup?tab=marked" in marked.text  # Link auf den Reiter „Markiert“
        assert "counter-result" in marked.text and ">OK<" in marked.text  # schließbar
        assert index.get_deleted_counts("sensor.pytest_bulk", base, base + 3600) == {base + 2 * 300: 1}
        assert "counter-bulk" not in marked.text  # nichts Offenes mehr
        assert "Aktuell ist 1 Wert zur Löschung markiert." in marked.text  # zentraler Hinweis samt Gesamtzahl

        vals = re.search(r"hx-vals='([^']+)'", marked.text).group(1).replace("&#34;", '"').replace("&quot;", '"')
        undone = client.post("/housekeeping/counter-decreases/undo", data=json.loads(vals))
        assert undone.status_code == 200
        assert index.get_deleted_counts("sensor.pytest_bulk", base, base + 3600) == {}
    finally:
        index.undo_all_deleted("sensor.pytest_bulk")
        index.set_counter_decrease_snapshot([])


def test_the_cleanup_page_gets_a_followup_note_with_each_verdict(tmp_path) -> None:
    """Die Begründung zum Urteil kommt aus derselben Quelle wie in Housekeeping: je Rückgang ein
    Satz, auch für Rückgänge ohne Entscheidung (dort „Zu wenig Folgewerte“)."""
    index, now, base = _seed(tmp_path)
    rows = [{"ts": base + 2 * 300, "flags": [{"label": "Zählerrückgang", "reason": "x"}]}]
    zurueck = counter_bulk.verdict_details_for_rows(tmp_path, index, TZ, "sensor.z1", rows, now=now)[base + 2 * 300]
    assert zurueck["returns"] is True
    assert "Stand danach wieder bei" in zurueck["note"] and "Min." in zurueck["note"]
    bleibt = counter_bulk.verdict_details_for_rows(tmp_path, index, TZ, "sensor.z2", rows, now=now)[base + 2 * 300]
    assert bleibt == {
        "returns": False, "spike": False, "long_high": False, "spike_count": 0, "high_date": None,
        "note": "Stand sprang danach nicht zurück.",
    }
    index.close()


def test_the_cleanup_page_shows_the_verdict_in_the_badge(client) -> None:
    from app.main import DATA_DIR, index

    now = datetime.now(TZ)
    _seed_live(index, DATA_DIR, now)
    try:
        html = client.get("/entities/sensor.pytest_bulk/rows?filter=counter_decreases&range=all").text
        assert "Zählerrückgang" in html
        assert "Vermutlich Fehlwert" in html
        assert "Stand danach wieder bei" in html
        assert 'class="flag-note"' in html
        assert 'class="flag-badge verdict-returns"' in html
        assert '<tr class="flag-act">' in html
    finally:
        index.set_counter_decrease_snapshot([])


def test_the_entity_marking_covers_the_chosen_range_not_only_the_last_30_days(tmp_path) -> None:
    index = Index(tmp_path / "index.sqlite")
    now = datetime.now(TZ)
    base = datetime(now.year - 1, 6, 10, 12, tzinfo=TZ).timestamp()
    index.get_or_create_entity("sensor.alt", "sensor", "total_increasing", "kWh")
    archive_dir = cleanup.entity_dir(tmp_path, "archive", "sensor.alt")
    archive_dir.mkdir(parents=True)
    pq.write_table(
        pa.table({
            "ts": [base + i * 300 for i in range(5)],
            "value": [100.0, 101.0, 0.0, 101.5, 102.0],
        }),
        archive_dir / f"{now.year - 1}-06.parquet",
    )

    assert counter_bulk.returning_timestamps(tmp_path, index, TZ, "sensor.alt", now=now) == []

    window = (base - 3600, now.timestamp())
    assert counter_bulk.mark_entity_returning(tmp_path, index, TZ, "sensor.alt", window) == 1
    assert index.get_deleted_counts("sensor.alt", base, base + 3600) == {base + 2 * 300: 1}
    index.close()


def test_window_marking_sees_context_outside_the_window(tmp_path) -> None:
    """Der Rückgang am Fensteranfang braucht seinen Vorwert, der am Fensterende seine Folgewerte —
    beide liegen außerhalb des Fensters, markiert wird aber nur darin."""
    index, now, base = _seed(tmp_path)
    fehlwert = base + 2 * 300
    # Fenster beginnt genau am Fehlwert und endet kurz danach: Vorwert (base + 300) und Folgewert
    # (base + 900) liegen außerhalb.
    assert counter_bulk.returning_timestamps(
        tmp_path, index, TZ, "sensor.z1", now=now, window=(fehlwert, fehlwert + 60)
    ) == [fehlwert]
    # Ein Fenster, das den Fehlwert nicht enthält, markiert ihn nicht, auch wenn er im Lesebereich liegt.
    assert counter_bulk.returning_timestamps(
        tmp_path, index, TZ, "sensor.z1", now=now, window=(fehlwert + 1, fehlwert + 600)
    ) == []
    index.close()


def test_mark_returning_twice_marks_each_value_only_once(tmp_path) -> None:
    from contextlib import contextmanager

    index, now, base = _seed(tmp_path)
    index.set_counter_decrease_snapshot(cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now))

    @contextmanager
    def lock(_entity_id):
        yield

    counter_bulk.mark_returning(tmp_path, index, TZ, now=now, entity_lock=lock)
    # zweiter Klick auf denselben (veralteten) Dialog
    index.set_counter_decrease_snapshot(cleanup.scan_counter_decreases(tmp_path, index, TZ, now=now))
    second = counter_bulk.mark_returning(tmp_path, index, TZ, now=now, entity_lock=lock)
    assert second["entities"] == {}
    assert index.get_deleted_counts("sensor.z1", base, base + 3600) == {base + 2 * 300: 1}
    index.close()


def test_housekeeping_names_a_long_high_run_and_links_its_day(client) -> None:
    from app.main import index

    ts = datetime(2026, 11, 11, 18, 21, tzinfo=TZ).timestamp()
    last = {
        "ts": ts, "previous": 4319.2, "value": 4315.5, "returns": False, "recovered_value": None,
        "recovered_after": None, "level_before": None, "high_since": ts - 2 * 86400, "high_level": 4315.0,
        "spike_count": 0,
    }
    row = {
        "entity_id": "sensor.pytest_long_high", "friendly_name": "Lange hoch", "unit": "kWh", "decimals": "1",
        "count": 1, "returning": 0, "returning_days": [], "returning_items": [], "last": last,
    }
    index.set_counter_decrease_snapshot([row])
    try:
        page = client.get("/housekeeping").text
        assert "Stand davor lange zu hoch" in page
        assert "entities/sensor.pytest_long_high/cleanup?filter=all&amp;range=day&amp;date=2026-11-09" in page
        assert "Nur Fehlwerte melden</button>" not in page.split("sensor.pytest_long_high")[1].split("</tr>")[0]
    finally:
        index.set_counter_decrease_snapshot([])


# 1.88 P3: „Werte davor markieren“ an einer Spitze aus mehreren Werten.
SPIKE_VALUES = [4314.8, 4315.0, 4319.2, 4319.2, 4319.2, *[4315.5 + i * 0.1 for i in range(10)]]


def _seed_spike(index, data_dir, entity_id, now):
    base = now.timestamp() - (len(SPIKE_VALUES) + 1) * 300
    index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
    for i, value in enumerate(SPIKE_VALUES):
        hotbuffer.append(data_dir, entity_id, base + i * 300, value, TZ)
    with index._lock, index._conn:
        index._conn.execute("UPDATE entities SET first_ts = ? WHERE entity_id = ?", (base, entity_id))
    return base


def test_mark_spike_marks_the_high_values_and_not_the_decrease(tmp_path) -> None:
    index = Index(tmp_path / "index.sqlite")
    now = datetime.now(TZ)
    base = _seed_spike(index, tmp_path, "sensor.s", now)
    drop = base + 5 * 300
    assert counter_bulk.mark_spike(tmp_path, index, TZ, "sensor.s", base + 6 * 300, now=now) == 0  # kein Rückgang
    assert counter_bulk.mark_spike(tmp_path, index, TZ, "sensor.s", drop, now=now) == 3
    assert sorted(index.get_deleted_counts("sensor.s", base, now.timestamp())) == [base + i * 300 for i in (2, 3, 4)]
    rows = cleanup.iter_raw_rows(tmp_path, index, "sensor.s", base, now.timestamp(), TZ, now=now)
    assert cleanup.classify_counter_decreases(rows, TZ) == []
    sources = [json.loads(row["detail"])["source"] for row in index.list_entity_actions_for_entity("sensor.s", actions=("mark",))]
    assert sources == ["counter_spike"]
    assert counter_bulk.mark_spike(tmp_path, index, TZ, "sensor.s", drop, now=now) == 0  # schon markiert
    index.close()


def test_mark_spike_routes_answer_housekeeping_and_the_cleanup_table(client) -> None:
    from app.main import DATA_DIR, index

    now = datetime.now(TZ)
    try:
        base = _seed_spike(index, DATA_DIR, "sensor.pytest_spike", now)
        index.set_counter_decrease_snapshot(
            cleanup.scan_counter_decreases(DATA_DIR, index, TZ, now=now, entity_ids={"sensor.pytest_spike"})
        )
        page = client.get("/housekeeping").text
        assert "Werte davor markieren (3)" in page
        assert "entities/sensor.pytest_spike/counter-decreases/mark-spike" in page

        table = client.get("/entities/sensor.pytest_spike/rows?filter=counter_decreases&range=all").text
        assert "Werte davor markieren (3)" in table

        bad = client.post("/entities/sensor.pytest_spike/counter-decreases/mark-spike", data={"ts": "x"})
        assert bad.status_code == 400
        marked = client.post(
            "/entities/sensor.pytest_spike/counter-decreases/mark-spike",
            data={"ts": repr(base + 5 * 300), "from": "cleanup", "filter": "counter_decreases", "range": "all"},
        )
        assert marked.status_code == 200
        assert "3 Zeile(n)" in marked.text and "Werte davor markieren" not in marked.text
        index.undo_all_deleted("sensor.pytest_spike")

        again = client.post(
            "/entities/sensor.pytest_spike/counter-decreases/mark-spike",
            data={"ts": repr(base + 5 * 300), "from": "housekeeping"},
        )
        assert again.status_code == 200 and "counter-marked-total" in again.text  # Abschnitt Zählerrückgänge
        assert len(index.get_deleted_counts("sensor.pytest_spike", base, now.timestamp())) == 3
    finally:
        index.undo_all_deleted("sensor.pytest_spike")
        index.set_counter_decrease_snapshot([])
