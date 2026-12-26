"""Von Hand abgelesene Zähler (ROADMAP 1.84, Issue HA-Zeitarchiv#17).

Eine Ablesung in den ersten Tagen eines Monats gilt für den Vormonat. Sie wird mit dem Zeitpunkt „Monatsletzter 23:59“
gespeichert, damit Tabellen, Charts und Energiedashboard den Verbrauch ohne eigene Regel richtig zuordnen."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app import heartbeat_auto
from app.storage import hotbuffer, query, rotate
from app.storage.index import Index
from app.storage.ingestion import IngestEvent, IngestionService

TZ = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.kaltwasser"


def _ts(*parts: int) -> float:
    return datetime(*parts, tzinfo=TZ).timestamp()


class Meter:
    """Ein Zähler samt Schreibweg; der erste Stand 1000 liegt am 31.10.2026 um 23:59."""

    def __init__(self, path: Path, *, days: int = 5, manual: bool = True, resolution: str = "raw") -> None:
        self.path = path
        self.index = Index(path / "index.sqlite")
        self.service = IngestionService(path, self.index, TZ)
        self.count = 0
        assert self.send(_ts(2026, 10, 31, 23, 59), 1000.0) == "written"
        self.index.set_config(ENTITY, value_filter="decimals", value_filter_heartbeat="360", resolution=resolution)
        if manual:
            self.index.set_capture_mode(ENTITY, "manual", days)

    def event(self, ts: float, value: float, event_id: str | None = None) -> IngestEvent:
        self.count += 1
        return IngestEvent(
            event_id=event_id or f"e{self.count}", entity_id=ENTITY, domain="sensor", ts=ts, value=value,
            state_class="total_increasing", unit="m³",
        )

    def send(self, ts: float, value: float) -> str:
        return self.service.ingest(self.event(ts, value))

    def months(self) -> dict[int, float]:
        points = query.query_daily_series(
            self.path, self.index, ENTITY, datetime(2026, 11, 1, tzinfo=TZ), datetime(2027, 1, 1, tzinfo=TZ), TZ,
            datetime(2026, 12, 20, tzinfo=TZ),
        )
        result: dict[int, float] = {}
        for point in points:
            month = datetime.fromtimestamp(point.day_start, TZ).month
            result[month] = round(result.get(month, 0.0) + (point.value or 0.0), 3)
        return result

    @property
    def entity(self):
        return self.index.get_entity(ENTITY)


@pytest.fixture()
def meter(tmp_path: Path):
    created: list[Meter] = []

    def make(**options) -> Meter:
        created.append(Meter(tmp_path, **options))
        return created[-1]

    yield make
    for item in created:
        item.index.close()


def test_a_reading_at_the_start_of_a_month_counts_for_the_month_before(meter) -> None:
    m = meter()
    assert m.send(_ts(2026, 12, 1, 10), 1008.4) == "written"
    assert m.entity["last_ts"] == _ts(2026, 11, 30, 23, 59)
    # Ohne weiteren Anstoß: der November ist sofort vollständig, nicht erst nach der stündlichen Rotation.
    assert m.months() == {11: 8.4}


def test_a_continuous_counter_keeps_its_time(meter) -> None:
    m = meter(manual=False)
    m.send(_ts(2026, 12, 1, 10), 1008.4)
    assert m.entity["last_ts"] == _ts(2026, 12, 1, 10)


@pytest.mark.parametrize(("day", "month"), [(5, 11), (6, 12)])
def test_the_deadline_day_is_the_last_one_that_counts_for_the_month_before(meter, day: int, month: int) -> None:
    m = meter(days=5)
    m.send(_ts(2026, 12, day, 23, 59), 1008.4)
    assert datetime.fromtimestamp(m.entity["last_ts"], TZ).month == month


@pytest.mark.parametrize(
    ("read", "stored"),
    [
        ((2026, 1, 1, 0, 0), (2025, 12, 31, 23, 59)),  # Jahreswechsel, Mitternacht
        ((2026, 4, 2, 8, 0), (2026, 3, 31, 23, 59)),  # Sommerzeit gilt schon
        ((2026, 11, 1, 8, 0), (2026, 10, 31, 23, 59)),  # Winterzeit gilt schon
        ((2024, 3, 1, 8, 0), (2024, 2, 29, 23, 59)),  # Schaltjahr
    ],
)
def test_the_stored_time_is_local_time_on_the_last_day(read, stored) -> None:
    from app.storage.manual_reading import stored_ts

    assert stored_ts(_ts(*read), None, 5, TZ) == _ts(*stored)


def test_an_unchanged_reading_is_not_stored(meter) -> None:
    """Home Assistant meldet nach einem Neustart den alten Stand noch einmal; er darf den Platz der Ablesung nicht belegen."""
    m = meter()
    assert m.send(_ts(2026, 12, 1, 6), 1000.0) == "filtered"
    assert m.send(_ts(2026, 12, 2, 10), 1008.4) == "written"
    assert m.months() == {11: 8.4}


def test_there_is_no_heartbeat_for_a_manual_counter(meter) -> None:
    m = meter()
    assert heartbeat_auto.write_due(m.index, m.service.ingest, _ts(2026, 12, 1, 8)) == 0
    m.send(_ts(2026, 12, 1, 10), 1008.4)
    assert m.months() == {11: 8.4}


def test_a_value_already_stored_in_the_new_month_keeps_the_reading_at_its_time(meter) -> None:
    """Vor dem Umschalten geschriebenes Lebenszeichen: zurückdatiert läge die Ablesung davor und der Stand fiele wieder."""
    m = meter(manual=False)
    assert heartbeat_auto.write_due(m.index, m.service.ingest, _ts(2026, 12, 1, 8)) == 1
    m.index.set_capture_mode(ENTITY, "manual", 5)
    m.send(_ts(2026, 12, 1, 10), 1008.4)
    assert m.entity["last_ts"] == _ts(2026, 12, 1, 10)
    assert m.months()[12] == 8.4


def test_a_corrected_second_reading_also_counts_for_the_month_before(meter) -> None:
    m = meter(resolution="1h")
    m.send(_ts(2026, 12, 1, 10), 1004.8)
    assert m.send(_ts(2026, 12, 1, 10, 5), 1008.4) == "written"
    assert m.entity["last_ts"] == _ts(2026, 11, 30, 23, 59, 1)
    assert m.months() == {11: 8.4}


def test_the_receipt_time_stays_the_real_one(meter) -> None:
    m = meter()
    m.send(_ts(2026, 12, 1, 10), 1008.4)
    assert m.entity["last_seen_ts"] == _ts(2026, 12, 1, 10)


def test_a_repeated_event_is_a_duplicate_even_after_switching_the_mode(meter) -> None:
    m = meter()
    event = m.event(_ts(2026, 12, 1, 10), 1008.4)
    assert m.service.ingest(event) == "written"
    m.index.set_capture_mode(ENTITY, "live", 5)
    assert m.service.ingest(event) == "duplicate"


@pytest.mark.parametrize("retry", [True, False])
def test_a_crash_after_writing_is_recovered_from_the_month_before(meter, retry: bool) -> None:
    """Der Claim trägt den empfangenen Zeitpunkt (Dezember), die Zeile liegt im November."""
    m = meter()
    event = m.event(_ts(2026, 12, 1, 10), 1008.4, "absturz")
    m.index.claim_ingest_event(event.event_id, ENTITY, event.ts)
    rotate.rotate_if_needed(m.path, ENTITY, event.ts, m.index, TZ)  # wie der Schreibweg: Oktober ist schon im Archiv
    hotbuffer.append(m.path, ENTITY, _ts(2026, 11, 30, 23, 59), event.value, TZ, event_id=event.event_id)
    if retry:
        assert m.service.ingest(event) == "recovered"
    else:
        assert m.service.recover_pending() == 1
    assert m.entity["last_ts"] == _ts(2026, 11, 30, 23, 59)
    rotate.rotate_if_needed(m.path, ENTITY, _ts(2026, 12, 2), m.index, TZ)
    assert m.months() == {11: 8.4}


def test_the_mode_rejects_unknown_values(meter) -> None:
    m = meter()
    with pytest.raises(ValueError):
        m.index.set_capture_mode(ENTITY, "sometimes", 5)
    with pytest.raises(ValueError):
        m.index.set_capture_mode(ENTITY, "manual", 4)


def test_the_heating_view_assigns_a_backdated_reading_to_its_month(meter) -> None:
    """Der Reiter Heizen (ROADMAP 1.82) rechnet selbst in Ablesezeiträumen; 23:59 zählt dort zum laufenden Monat."""
    from datetime import date, timedelta

    from app import wetter_analysis as analysis

    m = meter()
    m.send(_ts(2026, 12, 1, 10), 1008.4)
    counter = query.query_daily_series(
        m.path, m.index, ENTITY, datetime(2026, 10, 1, tzinfo=TZ), datetime(2027, 1, 1, tzinfo=TZ), TZ,
        datetime(2026, 12, 20, tzinfo=TZ),
    )
    temperature = [
        query.DailyPoint(day_start=datetime.combine(date(2026, 10, 1) + timedelta(days=i), datetime.min.time(), TZ).timestamp(),
                         value=5.0)
        for i in range(80)
    ]
    rows = analysis.heating_readings(
        temperature, counter, 1.0, TZ, date(2026, 12, 20), {date(2026, 10, 31), date(2026, 11, 30)})
    assert [(row[0], row[2], row[4]) for row in rows] == [("2026-11-15", [8.4], ["2026-11-01", "2026-11-30", 30])]
