"""Demo-Modus: Werte des Vormonats, die das Ergänzen erst nach dem Monatswechsel nachholt.

Schläft der Rechner über Mitternacht am Monatsende, archiviert die Rotation beim Aufwachen den Vormonat, bevor das
Ergänzen die fehlenden Werte schreibt. write_entity() reichte sie an import_rows() ohne include_existing_months
weiter; der schon archivierte Monat landete in to_skip und die Werte gingen verloren. Im Energiedashboard fehlte dann
am Monatsletzten die letzte Stunde, und die erste Stunde des neuen Monats zählte sie doppelt (gesehen am 30.11.2026)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from app.demo_generation import DEMO_ENTITIES, write_entity
from app.storage import query as query_mod
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")
ZAEHLER = next(e for e in DEMO_ENTITIES if e.entity_id == "sensor.demo_stromzaehler_bezug")


def _ts(day: int, hour: int, minute: int = 22) -> float:
    # März 2025: sicher ein abgeschlossener Monat, unabhängig davon, wann der Test läuft.
    return datetime(2025, 3, day, hour, minute, 55, tzinfo=TZ).timestamp()


def test_late_rows_of_an_already_archived_month_are_added(tmp_path: Path) -> None:
    index = Index(tmp_path / "index.sqlite")
    try:
        # Bis 22:52 am Monatsletzten geschrieben, dann archiviert (wie die Rotation um 0:22).
        frueh = [(_ts(31, h, m), 100.0 + h + m / 60) for h in range(0, 23) for m in (22, 52)]
        write_entity(tmp_path, index, TZ, ZAEHLER, frueh)
        archiv = tmp_path / "archive" / ZAEHLER.entity_id / "2025-03.parquet"
        assert archiv.exists()

        # Das Ergänzen holt 23:22 und 23:52 nach, der Monat ist schon archiviert.
        spaet = [(_ts(31, 23, 22), 123.4), (_ts(31, 23, 52), 123.9)]
        write_entity(tmp_path, index, TZ, ZAEHLER, spaet)

        ts = pq.read_table(archiv, columns=["ts"]).column("ts").to_pylist()
        assert spaet[0][0] in ts and spaet[1][0] in ts
        assert len(ts) == len(frueh) + 2

        # Vorhandene Werte bleiben, ein erneutes Schreiben derselben Zeitstempel verdoppelt nichts.
        write_entity(tmp_path, index, TZ, ZAEHLER, [(_ts(31, 23, 22), 999.0)])
        tabelle = pq.read_table(archiv).to_pydict()
        assert len(tabelle["ts"]) == len(frueh) + 2
        assert tabelle["value"][tabelle["ts"].index(spaet[0][0])] == 123.4

        # Und die Stunde 23 ist danach auch in der Tagesabfrage da (Rollup neu aggregiert).
        jetzt = datetime(2025, 4, 15, 12, tzinfo=TZ)
        tag = query_mod.query_series(tmp_path, index, ZAEHLER.entity_id, "day", TZ, jetzt, offset=-15)
        stunden = {datetime.fromtimestamp(p["ts"], TZ).hour for p in tag["points"] if p["value"]}
        assert 23 in stunden
    finally:
        index.close()
