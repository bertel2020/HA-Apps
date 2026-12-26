"""Fehlwerte eines Zählers markieren und die Einordnung der Rückgänge auf der Bereinigungsseite einer Entität
(counter_bulk.py). Die Sammelaktion über alle Zähler prüft test_incident_routes.py."""

from __future__ import annotations

import json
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


def _clear_live(index, data_dir, entity_id, base, now):
    """Räumt einen Zähler der laufenden App weg. Der Wartungstakt (30 s) misst ihn sonst mit, und er taucht in den
    Tests zu „Zu prüfen“ (test_incident_routes.py) als weiteres Ereignis auf."""
    index.clear_entity_data(entity_id)
    for path in {hotbuffer.hot_path(data_dir, entity_id, ts, TZ) for ts in (base, now.timestamp())}:
        path.unlink(missing_ok=True)
    index.set_counter_decrease_snapshot([])


def test_marking_a_counter_twice_marks_each_value_only_once(tmp_path) -> None:
    index, now, base = _seed(tmp_path)
    window = (base, now.timestamp())
    assert counter_bulk.mark_entity_returning(tmp_path, index, TZ, "sensor.z1", window) == 1
    assert counter_bulk.mark_entity_returning(tmp_path, index, TZ, "sensor.z1", window) == 0
    assert counter_bulk.mark_entity_returning(tmp_path, index, TZ, "sensor.z2", window) == 0  # bleibt niedrig
    assert index.get_deleted_counts("sensor.z1", base, base + 3600) == {base + 2 * 300: 1}
    index.close()


def test_the_cleanup_page_gets_a_followup_note_with_each_verdict(tmp_path) -> None:
    """Die Begründung zum Urteil kommt aus counter_bulk.followup_note: je Rückgang ein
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
    base = _seed_live(index, DATA_DIR, now)
    try:
        html = client.get("/entities/sensor.pytest_bulk/rows?filter=counter_decreases&range=all").text
        assert "Zählerrückgang" in html
        assert "Vermutlich Fehlwert" in html
        assert "Stand danach wieder bei" in html
        assert 'class="flag-note"' in html
        assert 'class="flag-badge verdict-returns"' in html
        assert '<tr class="flag-act">' in html
    finally:
        _clear_live(index, DATA_DIR, "sensor.pytest_bulk", base, now)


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


def test_mark_spike_routes_answer_the_cleanup_table(client) -> None:
    from app.main import DATA_DIR, index

    now = datetime.now(TZ)
    base = _seed_spike(index, DATA_DIR, "sensor.pytest_spike", now)
    try:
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
    finally:
        _clear_live(index, DATA_DIR, "sensor.pytest_spike", base, now)
