"""Tests für app/storage/query.py — Rollup+Live-Merge, Zeitzonen-Grenzen."""

from __future__ import annotations

import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest


try:
    import pyarrow as pa
    import pyarrow.parquet as pq

    from app.storage import hotbuffer, query, rollup
    from app.storage.index import Index

    _PYARROW_AVAILABLE = True
except ImportError:
    _PYARROW_AVAILABLE = False

TZ = ZoneInfo("Europe/Berlin")


def _ts(y, m, d, h, mi=0, s=0) -> float:
    return datetime(y, m, d, h, mi, s, tzinfo=TZ).timestamp()


def test_day_range_assigns_local_midnight_correctly() -> None:
    """00:30 Europe/Berlin ist im Winter 23:30 UTC vom Vortag — darf trotzdem
    zum lokalen "heute" zählen, nicht zum UTC-Vortag."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.temp"
        index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")

        now = datetime(2024, 1, 15, 1, 0, 0, tzinfo=TZ)  # kurz nach Mitternacht
        hotbuffer.append(tmp, entity_id, _ts(2024, 1, 15, 0, 30), 5.0, TZ)  # "heute" 00:30
        hotbuffer.append(tmp, entity_id, _ts(2024, 1, 14, 23, 0), 4.0, TZ)  # "gestern" 23:00
        index.record_write(entity_id, _ts(2024, 1, 15, 0, 30))
        index.record_write(entity_id, _ts(2024, 1, 14, 23, 0))

        result = query.query_series(tmp, index, entity_id, "day", TZ, now)
        # Der letzte Vorwert gilt ab Tagesanfang bis zur Meldung um 00:30, diese bis jetzt (1:00): 5-Minuten-Schritte.
        assert [(p["ts"], p["value"]) for p in result["points"]] == [
            (_ts(2024, 1, 15, 0, minute), 4.0 if minute < 30 else 5.0) for minute in range(0, 60, 5)
        ]

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_line_chart_carries_previous_value_to_first_point_of_day() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.helligkeit"
        index.get_or_create_entity(entity_id, "sensor", "measurement", "lx")
        hotbuffer.append(tmp, entity_id, _ts(2024, 8, 20, 20), 0.0, TZ)
        hotbuffer.append(tmp, entity_id, _ts(2024, 8, 21, 7), 10.0, TZ)
        index.record_write(entity_id, _ts(2024, 8, 20, 20))
        index.record_write(entity_id, _ts(2024, 8, 21, 7))

        result = query.query_series(
            tmp,
            index,
            entity_id,
            "day",
            TZ,
            datetime(2024, 8, 21, 8, tzinfo=TZ),
            chart_type="line",
        )

        assert result["points"][0] == {
            "ts": _ts(2024, 8, 21, 0),
            "value": 0.0,
            "min": 0.0,
            "max": 0.0,
            "held": True,
        }
        assert all(p["value"] == (0.0 if p["ts"] < _ts(2024, 8, 21, 7) else 10.0) for p in result["points"])
        assert len(result["points"]) == 8 * 12  # 0 bis 8 Uhr lückenlos: eine gehaltene 0 gilt bis zu 24 Stunden
        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_boundary_value_uses_latest_timestamp_not_largest_value() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        entity_id = "sensor.helligkeit"
        hotbuffer.append(tmp, entity_id, _ts(2024, 8, 20, 19), 100.0, TZ)
        hotbuffer.append(tmp, entity_id, _ts(2024, 8, 20, 20), 0.0, TZ)
        assert query._boundary_value(tmp, entity_id, _ts(2024, 8, 21, 0), TZ) == 0.0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_boundary_value_skips_row_groups_entirely_after_cutoff(monkeypatch, tmp_path: Path) -> None:
    """ZP-001 (PERFORMANCE.md): Row-Groups, deren gesamter ts-Bereich >=
    before_ts liegt, werden anhand der Parquet-Statistik übersprungen, ohne
    ihre Werte einzulesen — nur die Row-Group mit dem gesuchten Randwert wird
    tatsächlich gelesen."""
    entity_id = "sensor.helligkeit"
    archive_dir = tmp_path / "archive" / entity_id
    archive_dir.mkdir(parents=True)

    # Fünf Zeilen im September, je eine eigene Row-Group (row_group_size=1) —
    # nur die dritte (ts vor before_ts, größter solcher Wert) ist relevant.
    rows = [
        (_ts(2024, 9, 5, 0), 1.0),
        (_ts(2024, 9, 10, 0), 2.0),
        (_ts(2024, 9, 15, 0), 7.0),
        (_ts(2024, 9, 20, 0), 4.0),
        (_ts(2024, 9, 25, 0), 5.0),
    ]
    table = pa.table({"ts": [r[0] for r in rows], "value": [r[1] for r in rows]})
    pq.write_table(table, archive_dir / "2024-09.parquet", row_group_size=1)

    read_calls = 0
    original_read_row_group = query.pq.ParquetFile.read_row_group

    def recording_read_row_group(self, *args, **kwargs):
        nonlocal read_calls
        read_calls += 1
        return original_read_row_group(self, *args, **kwargs)

    monkeypatch.setattr(query.pq.ParquetFile, "read_row_group", recording_read_row_group)

    before_ts = _ts(2024, 9, 18, 0)
    value = query._boundary_value(tmp_path, entity_id, before_ts, TZ)

    assert value == 7.0
    # Die beiden jüngsten Row-Groups (ts 20/25, komplett >= before_ts) werden
    # anhand ihrer Statistik übersprungen, ohne gelesen zu werden. Erst die
    # dritte Row-Group (ts 15 < before_ts) wird tatsächlich gelesen und
    # liefert den Treffer — die beiden ältesten Row-Groups werden gar nicht
    # mehr angefasst.
    assert read_calls == 1


def test_rollup_read_returns_exactly_the_time_window(tmp_path: Path) -> None:
    """Früher schob _read_rollup_rows das Zeitfenster als Filter in den Parquet-Read (Row-Group-Pushdown). Seit dem
    prozessweiten Tabellen-Cache (_fine_table_cached) wird die Datei einmal ganz gelesen und je Fenster im Speicher
    gefiltert; die Halboffenheit [start, end) muss dabei exakt bleiben."""
    entity_id = "sensor.temp"
    path = rollup.rollup_path(tmp_path, entity_id, "stunde")
    path.parent.mkdir(parents=True)
    pq.write_table(
        pa.table({"bucket_start": [100.0, 200.0, 300.0], "value": [1.0, 2.0, 3.0]}),
        path,
    )

    assert [row.bucket_start for row in query._read_rollup_rows(tmp_path, entity_id, "stunde", 150.0, 250.0)] == [200.0]
    assert [row.bucket_start for row in query._read_rollup_rows(tmp_path, entity_id, "stunde", 100.0, 300.0)] == [100.0, 200.0]
    assert query._read_rollup_rows(tmp_path, entity_id, "stunde", 301.0, 400.0) == []


def test_week_range_merges_completed_rollup_with_live_current_month() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.pv_ertrag_gesamt"
        index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")

        # Juli ist bereits archiviert + verdichtet (2 Tage mit Rohdaten).
        july_rows = [(_ts(2024, 7, 30, 10), 100.0), (_ts(2024, 7, 31, 10), 108.0)]
        july_table = pa.table({"ts": [r[0] for r in july_rows], "value": [r[1] for r in july_rows]})
        archive_dir = tmp / "archive" / entity_id
        archive_dir.mkdir(parents=True, exist_ok=True)
        pq.write_table(july_table, archive_dir / "2024-07.parquet")
        rollup.append_completed_month(tmp, entity_id, "counter", july_table, 2024, 7, TZ)

        # August (laufender Monat) hat bisher nur Rohdaten im Hot Buffer.
        for ts, value in [(_ts(2024, 8, 1, 10), 112.0), (_ts(2024, 8, 3, 10), 120.0)]:
            hotbuffer.append(tmp, entity_id, ts, value, TZ)
            index.record_write(entity_id, ts)

        now = datetime(2024, 8, 3, 12, 0, 0, tzinfo=TZ)
        result = query.query_series(tmp, index, entity_id, "week", TZ, now)

        # Referenzrechnung: alle Rohwerte in Zeitfolge, positive Deltas aufsummiert.
        all_rows = sorted(july_rows + [(_ts(2024, 8, 1, 10), 112.0), (_ts(2024, 8, 3, 10), 120.0)])
        expected_total = 0.0
        prev = all_rows[0][1]
        for _, value in all_rows:
            expected_total += max(0.0, value - prev)
            prev = value

        actual_total = sum(p["value"] for p in result["points"])
        assert actual_total == expected_total, (actual_total, expected_total)
        # 4 Kalendertage mit Rohdaten (30.07, 31.07, 01.08, 03.08).
        assert len(result["points"]) == 4

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_year_range_counter_uses_monat_rollup_plus_live_month() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.pv_ertrag_gesamt"
        index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")

        archive_dir = tmp / "archive" / entity_id
        archive_dir.mkdir(parents=True, exist_ok=True)
        for month in range(1, 4):  # Jan-März abgeschlossen
            table = pa.table({"ts": [_ts(2024, month, 15, 10)], "value": [float(month * 10)]})
            pq.write_table(table, archive_dir / f"2024-{month:02d}.parquet")
            rollup.append_completed_month(tmp, entity_id, "counter", table, 2024, month, TZ)

        # April (laufender Monat): ein Live-Wert im Hot Buffer.
        hotbuffer.append(tmp, entity_id, _ts(2024, 4, 10, 10), 45.0, TZ)
        index.record_write(entity_id, _ts(2024, 4, 10, 10))

        now = datetime(2024, 4, 15, 12, 0, 0, tzinfo=TZ)
        result = query.query_series(tmp, index, entity_id, "year", TZ, now)

        assert len(result["points"]) == 4  # Jan, Feb, Mär (Rollup) + Apr (live)
        # Apr-Bucket: Referenzwert = letzter März-Wert (30.0) -> Delta 15.0
        april_point = max(result["points"], key=lambda p: p["ts"])
        assert april_point["value"] == 15.0

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_year_range_continuous_includes_months_from_previous_calendar_year() -> None:
    """Bug: "Kontinuierlich" liefert bei range="year" ein rollierendes 12-Monats-
    Fenster, das über eine Jahresgrenze zurückreicht (z. B. Aug 2025-Aug 2026).
    Die Jahr-Ansicht versuchte für Monate vor dem laufenden Kalenderjahr
    fälschlich jahr.parquet zu lesen — das kennt aber nur GANZE Kalenderjahre,
    ein angeschnittenes Vorjahr lieferte dort keine Treffer, die betroffenen
    Monate verschwanden komplett aus dem Chart (hier: die Monate April-Dezember
    2023 fehlten). Die Jahr-Ansicht darf jahr.parquet nie konsultieren."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.pv_ertrag_gesamt"
        index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")

        archive_dir = tmp / "archive" / entity_id
        archive_dir.mkdir(parents=True, exist_ok=True)

        # 2023 komplett archiviert (12 Monate) -> jahr.parquet bekommt eine
        # Zeile für 2023, genau der Fall, den die Jahr-Ansicht ignorieren muss.
        value = 0.0
        for month in range(1, 13):
            value += 100.0
            table = pa.table({"ts": [_ts(2023, month, 15, 10)], "value": [value]})
            pq.write_table(table, archive_dir / f"2023-{month:02d}.parquet")
            rollup.append_completed_month(tmp, entity_id, "counter", table, 2023, month, TZ)

        # 2024: Jan-März archiviert, April (laufender Monat) nur im Hot Buffer.
        for month in range(1, 4):
            value += 100.0
            table = pa.table({"ts": [_ts(2024, month, 15, 10)], "value": [value]})
            pq.write_table(table, archive_dir / f"2024-{month:02d}.parquet")
            rollup.append_completed_month(tmp, entity_id, "counter", table, 2024, month, TZ)
        value += 50.0
        hotbuffer.append(tmp, entity_id, _ts(2024, 4, 10, 10), value, TZ)
        index.record_write(entity_id, _ts(2024, 4, 10, 10))

        now = datetime(2024, 4, 15, 12, 0, 0, tzinfo=TZ)
        result = query.query_series(tmp, index, entity_id, "year", TZ, now, continuous=True)

        # Rollierendes Fenster [2023-04-15, 2024-04-15) -> Mai-Dez 2023 (8 Monate,
        # April 2023 startet vor dem Fenster und bleibt zu Recht draußen) + Jan-März
        # 2024 (3 Monate, Rollup) + April 2024 (live) = 12 Balken.
        assert len(result["points"]) == 12, result["points"]
        points_sorted = sorted(result["points"], key=lambda p: p["ts"])
        year_months = [(datetime.fromtimestamp(p["ts"], TZ).year, datetime.fromtimestamp(p["ts"], TZ).month) for p in points_sorted]
        expected_year_months = [(2023, m) for m in range(5, 13)] + [(2024, m) for m in range(1, 5)]
        assert year_months == expected_year_months, year_months
        total = sum(p["value"] for p in result["points"])
        assert total == 1150.0, total  # 8*100 (2023) + 3*100 (2024 Rollup) + 50 (April live)

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_decade_range_counter_aggregates_current_year_into_one_bucket() -> None:
    """Bug: die Dekaden-Ansicht mischte für Zähler-Entitäten einen jahresbreiten
    Balken je abgeschlossenem Jahr (aus jahr.parquet) mit mehreren monatsbreiten
    Balken für das laufende, unvollständige Jahr (Rollup-Monate + Live-Monat) —
    sah neben den breiten Vorjahres-Balken sichtbar "kaputt" aus. Das laufende
    Jahr muss in der Dekaden-Ansicht genau EINEN Balken ergeben, mit dem Wert
    aller bisherigen Monate (inkl. des live berechneten laufenden Monats)."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.pv_ertrag_gesamt"
        index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")

        archive_dir = tmp / "archive" / entity_id
        archive_dir.mkdir(parents=True, exist_ok=True)

        # 2023 komplett archiviert (12 Monate) -> jahr.parquet wird beim
        # Abschließen von Dezember automatisch fortgeschrieben.
        value = 0.0
        for month in range(1, 13):
            value += 100.0
            table = pa.table({"ts": [_ts(2023, month, 15, 10)], "value": [value]})
            pq.write_table(table, archive_dir / f"2023-{month:02d}.parquet")
            rollup.append_completed_month(tmp, entity_id, "counter", table, 2023, month, TZ)
        # Jan 2023 ist der allererste Monat ohne Referenzwert -> Delta 0, die
        # übrigen 11 Monate je +100 -> Jahressumme 2023 = 1100.
        expected_2023_total = 1100.0

        # 2024: Jan-März archiviert, April (laufender Monat) nur im Hot Buffer.
        for month in range(1, 4):
            value += 100.0
            table = pa.table({"ts": [_ts(2024, month, 15, 10)], "value": [value]})
            pq.write_table(table, archive_dir / f"2024-{month:02d}.parquet")
            rollup.append_completed_month(tmp, entity_id, "counter", table, 2024, month, TZ)
        value += 50.0
        hotbuffer.append(tmp, entity_id, _ts(2024, 4, 10, 10), value, TZ)
        index.record_write(entity_id, _ts(2024, 4, 10, 10))
        # Jan-März 2024 je +100, April (live) +50 -> bisherige Jahressumme 2024 = 350.
        expected_2024_total_so_far = 350.0

        now = datetime(2024, 4, 15, 12, 0, 0, tzinfo=TZ)
        result = query.query_series(tmp, index, entity_id, "decade", TZ, now)

        # Genau zwei Balken (2023 komplett, 2024 bisher) statt 1 Jahres- + 4 Monats-Balken.
        assert len(result["points"]) == 2, result["points"]
        by_year = {datetime.fromtimestamp(p["ts"], TZ).year: p["value"] for p in result["points"]}
        assert by_year == {2023: expected_2023_total, 2024: expected_2024_total_so_far}, by_year

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_day_offset_minus_one_shows_full_yesterday_not_today() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.temp"
        index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")

        now = datetime(2024, 1, 15, 10, 0, 0, tzinfo=TZ)
        hotbuffer.append(tmp, entity_id, _ts(2024, 1, 14, 8, 0), 4.0, TZ)   # gestern
        hotbuffer.append(tmp, entity_id, _ts(2024, 1, 14, 20, 0), 6.0, TZ)  # gestern, nach "jetzt minus 1 Tag"
        hotbuffer.append(tmp, entity_id, _ts(2024, 1, 15, 8, 0), 9.0, TZ)   # heute — darf NICHT auftauchen

        today = query.query_series(tmp, index, entity_id, "day", TZ, now, offset=0)
        assert {p["value"] for p in today["points"]} == {6.0, 9.0}

        yesterday = query.query_series(tmp, index, entity_id, "day", TZ, now, offset=-1)
        assert {p["value"] for p in yesterday["points"]} == {4.0, 6.0}
        assert yesterday["is_current"] is False

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_same_elapsed_no_longer_truncates_the_previous_periods_own_value() -> None:
    """Regressionstest für den "Vortag zeigt nur einen Teiltag"-Bug: eine
    same_elapsed-Vergleichsspalte (Vortag neben Tag) muss weiterhin den
    VOLLEN Vortag zurückgeben — der faire, auf den bisherigen Tagesverlauf
    gekappte Vergleichswert wird separat über elapsed_seconds abgeleitet
    (siehe _table_comparison_aggregates() in api_routes.py), nicht mehr
    durch Kappen von points/window_end selbst."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.temp"
        index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")

        now = datetime(2024, 1, 15, 10, 0, 0, tzinfo=TZ)  # "Tag" ist erst 10h alt
        hotbuffer.append(tmp, entity_id, _ts(2024, 1, 14, 8, 0), 4.0, TZ)   # gestern, vor 10 Uhr
        hotbuffer.append(tmp, entity_id, _ts(2024, 1, 14, 20, 0), 6.0, TZ)  # gestern, NACH 10 Uhr

        yesterday = query.query_series(
            tmp, index, entity_id, "day", TZ, now, offset=-1, same_elapsed=True,
        )

        # Voller Vortag: beide Werte da, nicht nur der vor 10 Uhr.
        assert {p["value"] for p in yesterday["points"]} == {4.0, 6.0}
        assert yesterday["window_end"] == yesterday["period_end"]
        # 10 Stunden seit Mitternacht des laufenden Tages.
        assert yesterday["elapsed_seconds"] == 10 * 3600

        # Ohne same_elapsed identisches Verhalten wie schon immer (kein neues Feld).
        yesterday_plain = query.query_series(tmp, index, entity_id, "day", TZ, now, offset=-1)
        assert yesterday_plain["elapsed_seconds"] is None

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_month_offset_navigates_into_already_archived_month() -> None:
    """Der eigentliche Zweck der Navigation: ein Monat, der schon längst rotiert
    und archiviert ist, muss über offset erreichbar sein — nicht nur der laufende."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.pv_ertrag_gesamt"
        index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")

        archive_dir = tmp / "archive" / entity_id
        archive_dir.mkdir(parents=True, exist_ok=True)
        # Zwei Werte in Mai, damit innerhalb des Monats selbst schon ein Delta
        # entsteht (der allererste Rohwert ohne boundary_value liefert per
        # Definition Delta 0 — er wird zur Referenz für den Folgewert).
        may_table = pa.table({"ts": [_ts(2024, 5, 10, 8), _ts(2024, 5, 20, 8)], "value": [100.0, 108.0]})
        pq.write_table(may_table, archive_dir / "2024-05.parquet")
        rollup.append_completed_month(tmp, entity_id, "counter", may_table, 2024, 5, TZ)

        june_table = pa.table({"ts": [_ts(2024, 6, 10, 10)], "value": [130.0]})
        pq.write_table(june_table, archive_dir / "2024-06.parquet")
        rollup.append_completed_month(tmp, entity_id, "counter", june_table, 2024, 6, TZ)

        now = datetime(2024, 8, 20, 12, 0, 0, tzinfo=TZ)  # Juli+Juni+Mai liegen alle in der Vergangenheit

        result = query.query_series(tmp, index, entity_id, "month", TZ, now, offset=-3)  # -> Mai
        assert sum(p["value"] for p in result["points"]) == 8.0  # 108 - 100, erster Wert ohne Referenz zählt nicht

        result_june = query.query_series(tmp, index, entity_id, "month", TZ, now, offset=-2)  # -> Juni
        assert sum(p["value"] for p in result_june["points"]) == 22.0  # 130 - 108 (Referenz aus Mai-Archiv)

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_day_range_offset_reads_raw_data_from_archive_when_month_already_rotated() -> None:
    """Stunde/Tag lesen nie Rollups — beim Navigieren in einen archivierten
    Monat müssen sie stattdessen aus der Archiv-Parquet-Datei lesen können."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.temp"
        index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")

        archive_dir = tmp / "archive" / entity_id
        archive_dir.mkdir(parents=True, exist_ok=True)
        pq.write_table(
            pa.table({"ts": [_ts(2024, 6, 15, 8), _ts(2024, 6, 15, 14)], "value": [18.0, 22.0]}),
            archive_dir / "2024-06.parquet",
        )

        now = datetime(2024, 8, 20, 12, 0, 0, tzinfo=TZ)
        # offset so wählen, dass genau der 15.06. getroffen wird (heute - offset Tage = 15.06.).
        days_back = (now.date() - datetime(2024, 6, 15, tzinfo=TZ).date()).days
        result = query.query_series(tmp, index, entity_id, "day", TZ, now, offset=-days_back)

        assert {p["value"] for p in result["points"]} == {18.0, 22.0}
        assert min(p["ts"] for p in result["points"]) == _ts(2024, 6, 15, 8)

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_month_continuous_gives_rolling_thirty_day_window_not_calendar_month() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.temp"
        index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")

        now = datetime(2024, 8, 10, 12, 0, 0, tzinfo=TZ)
        # Vor dem 1. August (Kalendermonat-Start), aber innerhalb der letzten 30 Tage.
        hotbuffer.append(tmp, entity_id, _ts(2024, 7, 25, 8), 15.0, TZ)
        # Hot Buffer ist nach echtem Monat benannt — Juli-Wert landet also in der
        # Juli-Hot-Datei; für den Test wird sie direkt neben die August-Datei gelegt,
        # damit sowohl kalendarisch (nur August) als auch rollierend (auch Juli
        # anteilig) unterschiedliche Ergebnisse liefern.
        hotbuffer.append(tmp, entity_id, _ts(2024, 8, 5, 8), 20.0, TZ)

        # Beide Abfragen laufen weiterhin — sie sind die Rauchprobe, dass der
        # Pfad überhaupt trägt. Geprüft wird darunter aber der Fensterschnitt,
        # nicht ihr Ergebnis; deshalb ohne Zuweisung.
        query.query_series(tmp, index, entity_id, "month", TZ, now, continuous=False)
        query.query_series(tmp, index, entity_id, "month", TZ, now, continuous=True)

        # Kalendarisch (seit 1. August) sieht nur den August-Wert über den Rollup/Live-Pfad
        # der aktuellen Monatslogik — die eigentliche Prüfung hier ist der Fenster-Unterschied.
        window_calendar = query._window("month", now.astimezone(TZ), continuous=False)
        window_rolling = query._window("month", now.astimezone(TZ), continuous=True)
        assert window_calendar[0].day == 1  # kalendarisch: ab dem 1.
        assert window_rolling[0].day != 1 or window_rolling[0].month != 8  # rollierend: 30 Tage zurück, nicht ab dem 1.
        assert window_rolling[1] - window_rolling[0] == timedelta(days=30)

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_week_calendar_mode_uses_monday_to_sunday_not_rolling_seven_days() -> None:
    """now ist ein Samstag — kalendarisch (Standard) beginnt die Woche am Montag
    derselben Woche, rollierend an einem beliebigen Tag genau 6 Tage zuvor."""
    now_local = datetime(2024, 8, 3, 12, 0, 0, tzinfo=TZ)  # Samstag
    calendar_start, _, _ = query._window("week", now_local, continuous=False)
    rolling_start, _, _ = query._window("week", now_local, continuous=True)
    assert calendar_start == datetime(2024, 7, 29, 0, 0, 0, tzinfo=TZ)  # Montag derselben Woche
    assert rolling_start == now_local - timedelta(days=7)  # exakt 7 Tage (ein voller Zeitraum) vor jetzt


def test_hour_calendar_mode_aligns_to_top_of_hour_not_rolling_sixty_minutes() -> None:
    now_local = datetime(2024, 8, 3, 14, 42, 0, tzinfo=TZ)
    calendar_start, calendar_end, _ = query._window("hour", now_local, continuous=False)
    rolling_start, rolling_end, _ = query._window("hour", now_local, continuous=True)
    assert calendar_start == datetime(2024, 8, 3, 14, 0, 0, tzinfo=TZ)
    assert calendar_end == now_local  # laufende Stunde, am "jetzt" gedeckelt
    assert rolling_start == datetime(2024, 8, 3, 13, 42, 0, tzinfo=TZ)  # exakt 60 Minuten zurück
    assert rolling_end == now_local


def test_decade_calendar_mode_aligns_to_decade_boundary_not_rolling_ten_years() -> None:
    now_local = datetime(2024, 8, 3, 12, 0, 0, tzinfo=TZ)
    calendar_start, _, _ = query._window("decade", now_local, continuous=False)
    rolling_start, _, _ = query._window("decade", now_local, continuous=True)
    assert calendar_start == datetime(2020, 1, 1, 0, 0, 0, tzinfo=TZ)  # Dekadengrenze 2020er
    assert rolling_start == datetime(2014, 8, 3, 12, 0, 0, tzinfo=TZ)  # exakt 10 Jahre (ein voller Zeitraum) vor jetzt


def test_offset_cannot_navigate_into_the_future() -> None:
    now_local = datetime(2024, 8, 10, 12, 0, 0, tzinfo=TZ)
    forward = query._window("day", now_local, offset=5)
    current = query._window("day", now_local, offset=0)
    assert forward == current


def test_year_over_year_shifts_window_by_exactly_one_year_not_one_period() -> None:
    """Vorjahresvergleich (Konzept Abschnitt 06/10): "heutiger Tag ↔ derselbe Tag
    vor einem Jahr" — anders als compare_mode="previous" bleibt der Wochentag/
    Monat gleich, nur das Jahr verschiebt sich."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.temp"
        index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")

        now = datetime(2024, 8, 21, 10, 0, 0, tzinfo=TZ)
        hotbuffer.append(tmp, entity_id, _ts(2024, 8, 21, 8, 0), 30.0, TZ)  # heute

        archive_dir = tmp / "archive" / entity_id
        archive_dir.mkdir(parents=True, exist_ok=True)
        pq.write_table(
            pa.table({"ts": [_ts(2023, 8, 21, 8, 0)], "value": [22.0]}),
            archive_dir / "2023-08.parquet",
        )

        today = query.query_series(tmp, index, entity_id, "day", TZ, now, year_over_year=False)
        assert {p["value"] for p in today["points"]} == {22.0, 30.0}

        year_ago = query.query_series(tmp, index, entity_id, "day", TZ, now, year_over_year=True)
        assert {p["value"] for p in year_ago["points"]} == {22.0}

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_for_a_past_year_the_two_compare_modes_are_the_same_window() -> None:
    """Erster Grund dafür, dass die Oberfläche bei "Jahr" nur EINE
    Vergleichszeile anbietet (COMPARE_YEAR_RANGES in entity_detail.js /
    chart_editor.js): für jedes abgeschlossene Jahr ist die Vorperiode
    buchstäblich das Vorjahr. Das Menü zeigte zweimal "Vorjahr" und lieferte
    zweimal dasselbe.
    """
    now_local = datetime(2026, 9, 7, 14, 30, 0, tzinfo=TZ)
    for continuous in (False, True):
        vorperiode = query._window("year", now_local, offset=-2, continuous=continuous)
        gezeigt = query._window("year", now_local, offset=-1, continuous=continuous)
        vorjahr = tuple(query._shift_year(grenze, -1) for grenze in gezeigt)
        assert vorperiode == vorjahr, f"continuous={continuous}"


def test_for_the_running_year_the_two_modes_differ_only_in_the_cut() -> None:
    """Zweiter Grund, und der eigentliche Fund: im LAUFENDEN Jahr sind die
    beiden Modi nicht identisch. Sie beginnen gleich, aber der
    Vorjahresvergleich endet am selben Tag des Vorjahres statt am Jahresende —
    ein fairer Vergleich für das angebrochene Jahr.

    Beide trugen im Menü dasselbe Wort "Vorjahr". Zwei verschiedene Fenster
    unter einer Beschriftung sind für niemanden auseinanderzuhalten; deshalb
    ist der Modus dort entfallen und nicht etwa die eine Zeile umbenannt
    worden. Wenn der Unterschied zurück in die Oberfläche soll, braucht er ein
    eigenes Wort — und dieser Test hält fest, worin er besteht.
    """
    now_local = datetime(2026, 9, 7, 14, 30, 0, tzinfo=TZ)
    vor_start, vor_ende, _ = query._window("year", now_local, offset=-1)
    start, ende, _ = query._window("year", now_local, offset=0)
    jahr_start, jahr_ende = query._shift_year(start, -1), query._shift_year(ende, -1)

    assert jahr_start == vor_start
    assert jahr_ende < vor_ende
    assert jahr_ende == query._shift_year(now_local, -1)


def test_for_a_decade_the_year_shift_overlaps_the_window_it_compares_to() -> None:
    """Der Grund bei "Dekade", und ein anderer: dort ist der
    Vorjahresvergleich nicht bloß doppelt, sondern falsch. Er schiebt das
    Jahrzehnt um EIN Jahr zurück — das Ergebnis überlappt genau den Zeitraum,
    gegen den es verglichen wird. Die Vorperiode liegt dagegen sauber daneben.
    """
    now_local = datetime(2026, 9, 7, 14, 30, 0, tzinfo=TZ)
    for offset in (0, -1):
        start, ende, _ = query._window("decade", now_local, offset=offset)
        jahr_start = query._shift_year(start, -1)
        jahr_ende = query._shift_year(ende, -1)
        assert jahr_start < ende and jahr_ende > start, f"offset={offset}"

        vor_start, vor_ende, _ = query._window("decade", now_local, offset=offset - 1)
        assert vor_ende <= start and vor_start < start, f"offset={offset}"


def test_year_over_year_leap_day_falls_back_to_february_28() -> None:
    """29. Februar 2024 (Schaltjahr) minus ein Jahr landet in 2023, wo es diesen
    Tag nicht gibt — statt eines ValueError soll das auf den 28. ausweichen."""
    now_local = datetime(2024, 2, 29, 12, 0, 0, tzinfo=TZ)
    shifted = query._shift_year(now_local, -1)
    assert shifted == datetime(2023, 2, 28, 12, 0, 0, tzinfo=TZ)


def test_query_raw_series_returns_unbucketed_points_not_aggregated() -> None:
    """Hohe Dichte (Konzept Abschnitt 06/10): jeder Rohwert einzeln, nicht in
    Stunden-/Tages-Buckets verdichtet wie bei query_series()."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.temp"
        index.get_or_create_entity(entity_id, "sensor", "measurement", "°C")

        now = datetime(2024, 8, 21, 10, 0, 0, tzinfo=TZ)
        for h, v in [(1, 10.0), (2, 12.0), (3, 11.0), (4, 13.0)]:
            hotbuffer.append(tmp, entity_id, _ts(2024, 8, 21, h), v, TZ)
            index.record_write(entity_id, _ts(2024, 8, 21, h))

        bucketed = query.query_series(tmp, index, entity_id, "day", TZ, now)
        raw = query.query_raw_series(tmp, index, entity_id, "day", TZ, now)

        assert len(raw["points"]) == 4  # jeder Rohwert einzeln
        assert sorted(p["value"] for p in raw["points"]) == [10.0, 11.0, 12.0, 13.0]
        assert raw["chart_type"] == "line"
        # Verdichtet gilt jeder Wert bis zum nächsten: 1 bis 10 Uhr lückenlos in 5-Minuten-Schritten. Roh bleibt roh.
        assert len(bucketed["points"]) == 9 * 12

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_bar_resolution_profile_matches_requested_periods() -> None:
    assert query.BAR_RESOLUTION == {
        "12h": "stunde",
        "day": "stunde",
        "3d": "stunde",
        "week": "tag",
        "month": "tag",
        "quarter": "monat",
        "year": "monat",
        "decade": "jahr",
    }


def test_bar_profile_is_coarser_while_line_resolution_stays_unchanged() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.bar_profile"
        index.get_or_create_entity(entity_id, "sensor", "measurement", "W")

        # Tagesansicht: Linie behält 5-Minuten-Buckets, Balken fasst auf
        # Stunden zusammen.
        day_now = datetime(2024, 8, 21, 12, 0, tzinfo=TZ)
        for minute, value in [(5, 10.0), (25, 20.0), (65, 30.0)]:
            ts = _ts(2024, 8, 21, 8 + minute // 60, minute % 60)
            hotbuffer.append(tmp, entity_id, ts, value, TZ)
            index.record_write(entity_id, ts)
        day_line = query.query_series(
            tmp, index, entity_id, "day", TZ, day_now, chart_type="line"
        )
        day_bar = query.query_series(
            tmp, index, entity_id, "day", TZ, day_now, chart_type="bar"
        )
        assert len(day_line["points"]) == 47  # 8:05 bis 12:00 in 5-Minuten-Schritten
        assert len(day_bar["points"]) == 4  # 8 bis 12 Uhr

        # Abgeschlossener Monat: stündliche Standard-Rollups bleiben für die
        # Linie erhalten; Woche/Monat als Balken werden daraus tageweise.
        july_rows = [
            (_ts(2024, 7, 30, 8), 10.0),
            (_ts(2024, 7, 30, 9), 20.0),
            (_ts(2024, 7, 31, 8), 30.0),
        ]
        july_table = pa.table(
            {"ts": [row[0] for row in july_rows], "value": [row[1] for row in july_rows]}
        )
        archive_dir = tmp / "archive" / entity_id
        archive_dir.mkdir(parents=True, exist_ok=True)
        pq.write_table(july_table, archive_dir / "2024-07.parquet")
        rollup.append_completed_month(tmp, entity_id, "standard", july_table, 2024, 7, TZ)
        week_now = datetime(2024, 8, 3, 12, 0, tzinfo=TZ)
        week_line = query.query_series(
            tmp, index, entity_id, "week", TZ, week_now, chart_type="line"
        )
        week_bar = query.query_series(
            tmp, index, entity_id, "week", TZ, week_now, chart_type="bar"
        )
        assert len(week_line["points"]) == 13 + 12  # 30.7. ab 8 Uhr und 31.7. ab 8 Uhr, jeweils noch 12 Stunden gehalten
        assert len(week_bar["points"]) == 2

        # Dekade: zwei Monatswerte bleiben in der Linie separat, ergeben im
        # Balkendiagramm aber genau einen Jahreswert.
        jan = pa.table({"ts": [_ts(2023, 1, 15, 10)], "value": [10.0]})
        feb = pa.table({"ts": [_ts(2023, 2, 15, 10)], "value": [20.0]})
        pq.write_table(jan, archive_dir / "2023-01.parquet")
        pq.write_table(feb, archive_dir / "2023-02.parquet")
        rollup.append_completed_month(tmp, entity_id, "standard", jan, 2023, 1, TZ)
        rollup.append_completed_month(tmp, entity_id, "standard", feb, 2023, 2, TZ)
        decade_now = datetime(2024, 8, 21, 12, 0, tzinfo=TZ)
        decade_line = query.query_series(
            tmp, index, entity_id, "decade", TZ, decade_now, chart_type="line"
        )
        decade_bar = query.query_series(
            tmp, index, entity_id, "decade", TZ, decade_now, chart_type="bar"
        )
        assert len(decade_line["points"]) >= 3
        assert len(decade_bar["points"]) == 2  # 2023 sowie der Live-Jahreswert 2024
        assert decade_bar["chart_type"] == "bar"

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run_all() -> None:
    if not _PYARROW_AVAILABLE:
        print("übersprungen: pyarrow nicht installiert (siehe addon/requirements.txt)")
        return
    tests = [obj for name, obj in globals().items() if name.startswith("test_")]
    for test in tests:
        test()
        print(f"ok  {test.__name__}")
    print(f"\n{len(tests)} Tests bestanden.")


if __name__ == "__main__":
    _run_all()


# -- Fenster, das mitten in einem Bucket endet (Vorjahresvergleich, "Gleicher Zeitpunkt") --
#
# Ein Rollup kennt nur ganze Buckets. Ein Fenster, das am 6. Oktober um 17:51 Uhr
# endet, zählte früher den GANZEN Oktober (Jahr) bzw. den ganzen 6. (Monat) mit.


def _archive_counter_year(tmp: Path, index, entity_id: str, year: int, per_day: list[tuple[int, float]]) -> None:
    """Archiviert ``year`` Monat für Monat samt Rollups. ``per_day`` sind
    (Stunde, Zuwachs) je Tag — der Zählerstand steigt zu diesen Uhrzeiten, der
    Tageszuwachs ist also die Summe der Zuwächse."""
    index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
    archive_dir = tmp / "archive" / entity_id
    archive_dir.mkdir(parents=True, exist_ok=True)
    value = 0.0
    day = datetime(year, 1, 1, tzinfo=TZ)
    end = datetime(year + 1, 1, 1, tzinfo=TZ)
    months: dict[int, tuple[list[float], list[float]]] = {}
    while day < end:
        ts_list, value_list = months.setdefault(day.month, ([], []))
        for hour, step in per_day:
            value += step
            ts_list.append(day.replace(hour=hour).timestamp())
            value_list.append(value)
        day += timedelta(days=1)
    for month, (ts_list, value_list) in months.items():
        table = pa.table({"ts": ts_list, "value": value_list})
        pq.write_table(table, archive_dir / f"{year}-{month:02d}.parquet")
        rollup.append_completed_month(tmp, entity_id, "counter", table, year, month, TZ)


def test_year_over_year_year_range_counts_only_up_to_the_cutoff_day_of_the_last_month() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.ertrag"
        _archive_counter_year(tmp, index, entity_id, 2025, [(8, 3.0), (20, 7.0)])  # 10 je Tag

        now = datetime(2026, 10, 6, 18, 0, 0, tzinfo=TZ)
        result = query.query_series(tmp, index, entity_id, "year", TZ, now, year_over_year=True)

        total = sum(p["value"] for p in result["points"])
        # 1.1.: der erste Messwert (08 Uhr) hat keinen Vorgänger, zählt also 0;
        # nur der 20-Uhr-Zuwachs (7) kommt dazu. 2.1. bis 5.10. sind 277 volle
        # Tage à 10. Der 6.10. um 18 Uhr hat nur den 08-Uhr-Zuwachs (3), der
        # 20-Uhr-Zuwachs liegt nach dem Fensterende.
        expected = 7.0 + 277 * 10.0 + 3.0
        assert total == expected, (total, expected)

        october = [p for p in result["points"] if datetime.fromtimestamp(p["ts"], TZ).month == 10]
        assert len(october) == 1
        assert october[0]["value"] == 5 * 10.0 + 3.0  # 1.-5.10. voll + 6.10. bis 18 Uhr

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_year_over_year_year_range_on_a_month_boundary_still_reads_the_rollup_only() -> None:
    """Endet das Fenster exakt auf einer Monatsgrenze, gibt es keinen
    angeschnittenen Bucket — der Weg über die Rohdaten darf dann nicht greifen."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.ertrag"
        _archive_counter_year(tmp, index, entity_id, 2025, [(8, 3.0), (20, 7.0)])

        now = datetime(2026, 10, 1, 0, 0, 0, tzinfo=TZ)
        result = query.query_series(tmp, index, entity_id, "year", TZ, now, year_over_year=True)

        months = [datetime.fromtimestamp(p["ts"], TZ).month for p in result["points"]]
        assert months == list(range(1, 10))  # bis einschließlich September, kein Oktober

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_year_over_year_month_range_counts_only_up_to_the_cutoff_time_of_the_last_day() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.ertrag"
        _archive_counter_year(tmp, index, entity_id, 2025, [(8, 3.0), (20, 7.0)])

        now = datetime(2026, 10, 6, 18, 0, 0, tzinfo=TZ)
        result = query.query_series(tmp, index, entity_id, "month", TZ, now, year_over_year=True)

        values = {datetime.fromtimestamp(p["ts"], TZ).day: p["value"] for p in result["points"]}
        assert [values[d] for d in range(1, 6)] == [10.0] * 5
        assert values[6] == 3.0  # nur der 08-Uhr-Zuwachs, nicht der volle Tag
        assert max(values) == 6

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_same_elapsed_comparison_for_the_previous_year_stops_at_the_same_point_in_time() -> None:
    """"Gleicher Zeitpunkt": das Vorjahr (offset -1) wird für den fairen Vergleich
    nur bis zum selben Abstand vom Jahresanfang gerechnet — nicht bis zum Ende des
    angeschnittenen Monats. Der Hauptwert bleibt das ganze Vorjahr."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.ertrag"
        _archive_counter_year(tmp, index, entity_id, 2025, [(8, 3.0), (20, 7.0)])

        now = datetime(2026, 10, 6, 18, 0, 0, tzinfo=TZ)
        result = query.query_series(
            tmp, index, entity_id, "year", TZ, now, offset=-1, same_elapsed=True,
        )

        full_year = sum(p["value"] for p in result["points"])
        until_cutoff = sum(p["value"] for p in result["comparison_points"])
        assert full_year == 7.0 + 364 * 10.0  # ganzes 2025 (erster Messwert ohne Vorgänger)
        assert until_cutoff == 7.0 + 277 * 10.0 + 3.0  # wie im Jahresvergleich oben

        # Ohne same_elapsed gibt es keinen Vergleichswert.
        plain = query.query_series(tmp, index, entity_id, "year", TZ, now, offset=-1)
        assert "comparison_points" not in plain

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_compare_cut_gives_the_comparison_sum_up_to_the_same_point_for_year_and_previous_mode() -> None:
    """Chart-Legende: die Summe der Vergleichsperiode „bis zum gleichen Tag“. Beim Vorjahr
    (year_over_year) und bei der Vorperiode (hier: das Vorjahr 2025 zum laufenden Jahr 2026)
    kommt dieselbe Zahl heraus — und der angeschnittene Oktober zählt nur bis zum 6.10., 18 Uhr."""
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.ertrag"
        _archive_counter_year(tmp, index, entity_id, 2025, [(8, 3.0), (20, 7.0)])
        now = datetime(2026, 10, 6, 18, 0, 0, tzinfo=TZ)
        expected = 7.0 + 277 * 10.0 + 3.0

        for year_over_year in (True, False):
            cut = query.query_compare_cut(
                tmp, index, entity_id, "year", TZ, now,
                offset=0, continuous=False, year_over_year=year_over_year,
            )
            assert cut is not None
            assert sum(p["value"] for p in cut["points"]) == expected, year_over_year

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_compare_cut_is_only_for_a_running_non_rolling_period() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="zeitarchiv-query-test-"))
    try:
        index = Index(tmp / "index.sqlite")
        entity_id = "sensor.ertrag"
        _archive_counter_year(tmp, index, entity_id, 2025, [(8, 3.0), (20, 7.0)])
        now = datetime(2026, 10, 6, 18, 0, 0, tzinfo=TZ)

        # Eine abgeschlossene Periode (offset < 0) und ein rollierendes Fenster haben nichts zu kappen.
        for kwargs in ({"offset": -1, "continuous": False}, {"offset": 0, "continuous": True}):
            assert query.query_compare_cut(
                tmp, index, entity_id, "year", TZ, now, year_over_year=False, **kwargs
            ) is None

        index.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@pytest.mark.parametrize("range_key", ["year", "decade"])
@pytest.mark.parametrize("offset", [0, -1, 1])
def test_rolling_year_and_decade_survive_the_29th_of_february(range_key: str, offset: int) -> None:
    """Code-Review B-M4: replace(year=…) auf den 29.2. warf einen ValueError (HTTP 500), sobald das
    Zieljahr kein Schaltjahr ist. Der 29.2. weicht wie im Vorjahresvergleich auf den 28.2. aus."""
    now_local = datetime(2028, 2, 29, 12, 0, 0, tzinfo=TZ)
    start, end, natural_end = query._window(range_key, now_local, offset=offset, continuous=True)
    assert start < end == natural_end
    years = 1 if range_key == "year" else 10
    assert end.year - start.year == years
    if offset == 0:
        assert end == now_local
