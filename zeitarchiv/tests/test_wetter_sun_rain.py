"""Wetterdashboard: Sonnenstunden zählen nicht bei Niederschlag (ROADMAP 1.78).

Eine helle Stunde ist keine Sonnenstunde, wenn der Regen-Sensor (Ein/Aus) darin länger als 30 Minuten an war:

- Genau 30 Minuten zählen noch als Sonne, 31 nicht.
- Ohne zugeordneten Ein/Aus-Sensor (auch mit einem Zähler) ändert sich nichts.
- Stunden vor dem Archivbeginn des Sensors zählen nach Licht allein, die laufende Stunde erst nach ihrem Ende.
- Die nasse Stunde bleibt eine helle Stunde im Nenner des Sonnenanteils (Haifis, 26.11.: sonst wäre ein verregneter Tag „sonnig“).
- Der Monats-Cache der Sonnentage kennt den Regen-Sensor.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import _paths  # noqa: F401
from app import wetter_routes
from app.storage.index import Index
from app.storage.ingestion import IngestEvent, IngestionService
from app.wetter_routes import WetterDependencies, WetterService

TZ = ZoneInfo("Europe/Berlin")
LUX = "sensor.lux_sued"
RAIN = "binary_sensor.regen"
NOW = datetime(2026, 11, 27, 12, tzinfo=TZ)


def _ts(hour: int, minute: int = 0, day: int = 26) -> float:
    return datetime(2026, 11, day, hour, minute, tzinfo=TZ).timestamp()


@pytest.fixture
def setup(tmp_path: Path):
    index = Index(tmp_path / "index.sqlite")
    service = WetterService(WetterDependencies(
        data_dir=tmp_path, index=index, tz=TZ, templates=None, app_root_context=lambda request: {},
    ))
    try:
        yield service, IngestionService(tmp_path, index, TZ), index
    finally:
        index.close()


def _lux(ingest: IngestionService, values: dict[int, float], day: int = 26) -> None:
    # Gleiche Werte nacheinander würde die Aufnahme als unverändert verwerfen: je Stunde ein Hauch anders.
    for hour, value in values.items():
        value += hour / 100.0
        ingest.ingest(IngestEvent(
            event_id=uuid.uuid4().hex, entity_id=LUX, domain="sensor", ts=_ts(hour, 30, day), value=value,
            unit="lx", state_class="measurement",
        ))


def _rain(ingest: IngestionService, *events: tuple[int, float]) -> None:
    for value, ts in events:
        ingest.ingest(IngestEvent(
            event_id=uuid.uuid4().hex, entity_id=RAIN, domain="binary_sensor", ts=ts, value=float(value),
        ))


def _configure(index: Index, **roles) -> None:
    wetter_routes._save_config(index, {**wetter_routes._empty_config(), "illuminance": LUX, **roles})


def _sun_hours(service: WetterService, now: datetime = NOW, at: str = "2026-11-26") -> float:
    return service.compute_sunhours(at, now)["sun_hours"]


BRIGHT = {hour: 40000.0 for hour in range(9, 15)}  # sechs sonnige Stunden


def test_without_a_rain_sensor_the_light_alone_decides(setup) -> None:
    service, ingest, index = setup
    _lux(ingest, BRIGHT)
    _configure(index)

    assert _sun_hours(service) == pytest.approx(6.0)


def test_an_hour_with_more_than_thirty_minutes_of_rain_is_no_sun_hour(setup) -> None:
    service, ingest, index = setup
    _lux(ingest, BRIGHT)
    _rain(ingest, (0, _ts(8)), (1, _ts(10)), (0, _ts(10, 31)), (0, _ts(20)))
    _configure(index, precip_dur=RAIN)

    assert _sun_hours(service) == pytest.approx(5.0)  # 10 Uhr: 31 Minuten an


def test_exactly_thirty_minutes_still_count_as_sun(setup) -> None:
    service, ingest, index = setup
    _lux(ingest, BRIGHT)
    _rain(ingest, (0, _ts(8)), (1, _ts(11)), (0, _ts(11, 30)), (0, _ts(20)))
    _configure(index, precip_dur=RAIN)

    assert _sun_hours(service) == pytest.approx(6.0)


def test_a_long_rain_covers_every_hour_it_fills_mostly(setup) -> None:
    service, ingest, index = setup
    _lux(ingest, BRIGHT)
    _rain(ingest, (0, _ts(8)), (1, _ts(10, 45)), (0, _ts(12, 44)), (0, _ts(20)))
    _configure(index, precip_dur=RAIN)

    # 10 Uhr: 15 Minuten (zählt), 11 Uhr: ganz (nass), 12 Uhr: 44 Minuten (nass)
    assert _sun_hours(service) == pytest.approx(4.0)


def test_a_rain_counter_without_an_on_off_sensor_changes_nothing(setup) -> None:
    service, ingest, index = setup
    _lux(ingest, BRIGHT)
    ingest.ingest(IngestEvent(
        event_id=uuid.uuid4().hex, entity_id="sensor.regen_mm", domain="sensor", ts=_ts(9), value=1.0,
        unit="mm", state_class="total_increasing",
    ))
    _configure(index, precip_mm="sensor.regen_mm")

    assert _sun_hours(service) == pytest.approx(6.0)


def test_hours_before_the_rain_sensor_started_count_by_the_light_alone(setup) -> None:
    service, ingest, index = setup
    _lux(ingest, BRIGHT)
    _rain(ingest, (0, _ts(12)), (1, _ts(13)), (0, _ts(14, 20)), (0, _ts(20)))
    _configure(index, precip_dur=RAIN)

    assert _sun_hours(service) == pytest.approx(5.0)  # 13 Uhr nass; 9 bis 11 Uhr vor dem Sensor zählen


def test_the_running_hour_turns_wet_only_after_it_has_ended(setup) -> None:
    service, ingest, index = setup
    _lux(ingest, {9: 40000.0, 10: 40000.0, 11: 40000.0})
    _rain(ingest, (0, _ts(8)), (1, _ts(10)), (1, _ts(11, 20)))
    _configure(index, precip_dur=RAIN)

    now = datetime(2026, 11, 26, 11, 45, tzinfo=TZ)
    # 9 Uhr: 1, 10 Uhr: nass (60 Minuten an), 11 Uhr läuft: nach Licht bis jetzt (0,75)
    assert _sun_hours(service, now) == pytest.approx(1.75)


def _day_class(service: WetterService, now: datetime = NOW) -> dict:
    return next(row for row in service.compute_dayimage(now, days=3)["days"] if row["date"] == "2026-11-26")


def test_a_wet_bright_hour_stays_in_the_denominator_of_the_sun_share(setup) -> None:
    service, ingest, index = setup
    # Zehn helle Stunden, zwei davon über der Sonnen-Schwelle: 20 % wären „wechselhaft“.
    _lux(ingest, {hour: (40000.0 if hour in (11, 12) else 9000.0) for hour in range(8, 18)})
    _configure(index)
    assert _day_class(service)["class"] == "mixed"

    _rain(ingest, (0, _ts(3)), (1, _ts(10, 30)), (0, _ts(12, 50)), (0, _ts(20)))
    _configure(index, precip_dur=RAIN)

    day = _day_class(service)
    assert day["class"] == "overcast"
    assert day["sun_hours"] == pytest.approx(0.0)
    assert day["bright_hours"] == pytest.approx(10.0)


def test_the_month_cache_knows_the_rain_sensor(setup) -> None:
    service, ingest, index = setup
    _lux(ingest, BRIGHT)
    _rain(ingest, (0, _ts(8)), (1, _ts(10)), (0, _ts(20)))
    _configure(index, precip_dur=RAIN)
    config = wetter_routes._load_config(index)

    assert "precip_dur" in wetter_routes.SUN_CACHE_CONFIG_KEYS
    assert set(service._sun_segment_stats(config)) == {LUX, RAIN}
    _configure(index)
    assert set(service._sun_segment_stats(wetter_routes._load_config(index))) == {LUX}
