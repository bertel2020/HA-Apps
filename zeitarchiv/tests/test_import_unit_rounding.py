"""Alle Importwege geben die Einheit an den Abruf weiter: Ein Zähler in MWh wird auf 1 Wh gerundet, nicht auf 1 kWh."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from _paths import APP  # noqa: F401  (legt den App-Pfad auf sys.path)

from app import import_routes, influxdb_import_routes
from app.storage import ha_import, ha_statistics, influxdb_import, vm_import
from app.storage.index import Index
from app.storage.units import import_decimals

ENTITY = "sensor.netzbezug"
START = datetime(2026, 8, 1, tzinfo=timezone.utc)
END = START + timedelta(days=1)
RAW = 10.2012345678
FINE = 10.201235


@pytest.fixture()
def service(tmp_path) -> import_routes.ImportService:
    index = Index(tmp_path / "index.sqlite")
    index.get_or_create_entity(ENTITY, "sensor", "total_increasing", "MWh")
    fields = dict.fromkeys(import_routes.ImportDependencies.__dataclass_fields__)
    fields.update(data_dir=tmp_path, tz=timezone.utc, index=index)
    return import_routes.ImportService(import_routes.ImportDependencies(**fields))


@pytest.fixture()
def sources(monkeypatch) -> SimpleNamespace:
    """Home Assistant und VictoriaMetrics mit demselben feinen Zählerstand; ``meta_unit`` ist die Statistik-Einheit."""
    state = SimpleNamespace(meta_unit="MWh")
    start_ms = int(START.timestamp() * 1000)
    raw_entry = {"entity_id": ENTITY, "state": str(RAW), "last_changed": (START + timedelta(hours=20)).isoformat()}
    monkeypatch.setattr(ha_import, "_get", lambda path, params: [[raw_entry]])
    monkeypatch.setattr(ha_statistics, "fetch_statistic_meta", lambda ids: {
        i: ha_statistics.StatisticMeta(i, has_sum=True, unit=state.meta_unit) for i in ids
    })
    reply = {"id": 1, "success": True, "result": {ENTITY: [{"start": start_ms, "state": RAW}]}}
    monkeypatch.setattr(ha_statistics, "_ws_call", lambda commands: [reply for _ in commands])
    line = json.dumps({"metric": {}, "values": [RAW], "timestamps": [start_ms]}).encode()
    monkeypatch.setattr(vm_import, "_open", lambda request: line)
    return state


def _values(fetched) -> set[float]:
    return {value for _, value in fetched[ENTITY].rows}


@pytest.mark.parametrize("source", ["raw", "stats"])
def test_ha_import_keeps_1_wh(service, sources, source) -> None:
    fetched, errors = service._fetch_ha_history([ENTITY], START, END, source, "hour")
    assert errors == []
    assert _values(fetched) == {FINE}


def test_statistics_without_unit_use_the_stored_one(service, sources) -> None:
    sources.meta_unit = None
    fetched, _ = service._fetch_ha_history([ENTITY], START, END, "stats", "hour")
    assert _values(fetched) == {FINE}


def test_full_import_keeps_1_wh_in_raw_values_and_statistics(service, sources) -> None:
    fetched, errors = service._fetch_ha_full_history([ENTITY], START, START, END, True)
    assert errors == []
    assert len(fetched[ENTITY].rows) == 2
    assert _values(fetched) == {FINE}


def test_victoriametrics_import_keeps_1_wh(service, sources) -> None:
    fetched, errors = service._fetch_vm_history([ENTITY], START, END, "http://vm:8428")
    assert errors == []
    assert _values(fetched) == {FINE}


def test_influxdb_import_keeps_1_wh_when_only_the_archive_knows_the_unit(service, monkeypatch) -> None:
    """Der Measurement-Name kann statt der Einheit auch die Entity-ID sein."""
    series = {"name": ENTITY, "columns": ["time", "value"], "values": [[int(START.timestamp() * 1000), RAW]]}
    line = json.dumps({"results": [{"series": [series]}]}).encode()
    monkeypatch.setattr(influxdb_import, "_open_lines", lambda request, verify_tls=True: iter([line]))
    config = service._influx._config(influxdb_import_routes._EmptyForm())
    history = service._influx._fetch_history(ENTITY, config, START, END, True)
    assert _values({ENTITY: history}) == {FINE}


def test_import_decimals() -> None:
    assert import_decimals(None, " MWh ") == 6
    # MW (Leistung) und mWh sind keine Zähler in MWh.
    assert [import_decimals(unit) for unit in ("kWh", "Wh", "MW", "mWh", None)] == [3] * 5
