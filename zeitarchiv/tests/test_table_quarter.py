"""Zeitraum-Typ "Quartal" für Tabellenspalten (ROADMAP 1.85)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.chart_period import stichtag_window
from app.storage import query, rollup
from app.storage.index import Index

from _paths import APP

TZ = ZoneInfo("Europe/Berlin")


@pytest.mark.parametrize(("now", "offset", "start", "end"), [
    (datetime(2026, 12, 4, 18, tzinfo=TZ), 0, datetime(2026, 10, 1, tzinfo=TZ), datetime(2027, 1, 1, tzinfo=TZ)),
    (datetime(2026, 12, 4, 18, tzinfo=TZ), -1, datetime(2026, 7, 1, tzinfo=TZ), datetime(2026, 10, 1, tzinfo=TZ)),
    (datetime(2026, 2, 10, 9, tzinfo=TZ), -1, datetime(2025, 10, 1, tzinfo=TZ), datetime(2026, 1, 1, tzinfo=TZ)),
    (datetime(2026, 2, 10, 9, tzinfo=TZ), -5, datetime(2024, 10, 1, tzinfo=TZ), datetime(2025, 1, 1, tzinfo=TZ)),
])
def test_quartal_ist_kalendarisch(now, offset, start, end):
    window_start, _capped, natural_end = query._window("quarter", now, offset)  # noqa: SLF001
    assert (window_start, natural_end) == (start, end)


@pytest.mark.parametrize(("stichtag", "shift"), [
    (date(2026, 10, 1), 0),
    (date(2026, 9, 30), -1),
    (date(2025, 12, 31), -4),
])
def test_stichtag_waehlt_das_quartal_das_ihn_enthaelt(stichtag, shift):
    now = datetime(2026, 12, 4, 18, tzinfo=TZ)
    assert stichtag_window("quarter", False, stichtag, now) == (now, shift)


def test_zaehler_summiert_die_drei_monate_des_quartals(tmp_path: Path):
    entity_id = "sensor.wallbox"
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
    monate = [(datetime(2026, m, 1, tzinfo=TZ).timestamp(), float(m)) for m in range(1, 12)]
    ziel = rollup.rollup_dir(tmp_path, entity_id)
    ziel.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table({"bucket_start": [t for t, _ in monate], "value": [v for _, v in monate]}), ziel / "monat.parquet",
    )
    now = datetime(2026, 12, 4, 18, tzinfo=TZ)
    # Vorquartal Juli bis September: 7 + 8 + 9.
    result = query.query_series(tmp_path, index, entity_id, "quarter", TZ, now, offset=-1, chart_type="bar")
    assert sum(p["value"] for p in result["points"]) == 24.0
    assert len(result["points"]) == 3
    index.close()


def test_editor_bietet_quartal_an_und_speichern_erlaubt_es():
    editor = (APP / "static/js/pages/table_editor.js").read_text(encoding="utf-8")
    assert "quarter: t('Quartal')" in editor
    assert "quarter" in query.RANGE_KEYS
    main = (APP / "main.py").read_text(encoding="utf-8")
    assert "if c.range_key not in query_mod.RANGE_KEYS:" in main
