"""/api/query-multi mit fester Gruppierung (``bucket``, Bereiche Stufe 4): dieselben Werte in Abschnitten von 1, 5 und
15 Minuten, 1 Stunde und 1 Tag, für einen Zeitraum und für ein freies Fenster.

Der teuerste Fehler wäre eine Summe, die von der Gruppierung abhängt. Die Vergleichstests rechnen die Erwartung deshalb
unabhängig aus den geschriebenen Werten: an Fensterrändern, über die Monatsgrenze (Archiv und laufender Monat) und an
beiden Zeitumstellungen."""

from __future__ import annotations

import datetime as _dt
import itertools
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app import api_routes
from app.limits import BUCKET_SECONDS, MAX_BUCKET_POINTS
from app.storage import hotbuffer
from app.storage import query as query_mod
from app.storage.coordinator import StorageCoordinator
from app.storage.index import Index
from app.storage.ingestion import IngestionService
from app.storage.rotate import rotate_all_stale

TZ = ZoneInfo("Europe/Berlin")
COUNTER, ROLE, METER, SWITCH, SENSOR = (
    "sensor.zaehler", "sensor.zaehler_rolle", "sensor.zaehler_total", "binary_sensor.pumpe", "sensor.temperatur",
)
#: Frühjahr: März (mit Umstellung am 31.) liegt im Archiv, April läuft. Herbst: Oktober (27.) im Archiv, November läuft.
CASES = {
    "fruehjahr": (_dt.datetime(2024, 4, 3, 10, 7, 30, tzinfo=TZ), _dt.datetime(2024, 3, 20, tzinfo=TZ), _dt.date(2024, 3, 31)),
    "herbst": (_dt.datetime(2024, 11, 2, 10, 7, 30, tzinfo=TZ), _dt.datetime(2024, 10, 20, tzinfo=TZ), _dt.date(2024, 10, 27)),
}


def _local(*args: int) -> float:
    return _dt.datetime(*args, tzinfo=TZ).timestamp()


class Setup:
    def __init__(self, tmp: Path, now: _dt.datetime, first: _dt.datetime, switch_day: _dt.date, pace: int = 1) -> None:
        """``pace``: so viel seltener melden alle Entitäten (für Tests über mehr als ein Jahr)."""
        self.tmp, self.now, self.first, self.switch_day = tmp, now, first.timestamp(), switch_day
        self.index = Index(tmp / "index.sqlite")
        self.rows: dict[str, list[tuple[float, float]]] = {}
        end = now.timestamp()
        # Alle 7 Minuten 13 Sekunden ein Zählerwert: trifft nie auf eine Abschnittsgrenze. Einmal läuft er zurück.
        steps = int((end - self.first) // (433 * pace))
        counter, value = [], 100.0
        for i in range(steps):
            value += 0.01 * (i % 5)
            if i == steps // 3:
                value = 0.3  # Rücksetzer
            counter.append((self.first + i * 433 * pace, round(value, 4)))
        self._write(COUNTER, "sensor", "total_increasing", "kWh", counter)
        self.index.get_or_create_entity(ROLE, "sensor", "total_increasing", "kWh")
        self.index.set_entity_hourly_rollup(ROLE, True)
        self._write(ROLE, "sensor", "total_increasing", "kWh", counter)
        self._write(METER, "sensor", "total", "kWh", counter)
        # 47 Minuten an, 74 Minuten aus.
        switch, ts, on = [], self.first + 60, True
        while ts < end:
            switch.append((ts, 1.0 if on else 0.0))
            ts += (47 * 60 if on else 74 * 60) * pace
            on = not on
        self._write(SWITCH, "binary_sensor", None, None, switch)
        self._write(SENSOR, "sensor", "measurement", "°C", [
            (self.first + i * 97 * pace, float((i * 7) % 50)) for i in range(int((end - self.first) // (97 * pace)))
        ])
        rotate_all_stale(tmp, self.index, TZ, now=now)

    def _write(self, entity_id: str, domain: str, state_class, unit, rows) -> None:
        self.index.get_or_create_entity(entity_id, domain, state_class, unit)
        # append_many() schreibt alles in die Monatsdatei der ersten Zeile.
        for _month, group in itertools.groupby(rows, key=lambda row: f"{_dt.datetime.fromtimestamp(row[0], TZ):%Y-%m}"):
            part = list(group)
            # Monat für Monat archivieren wie im Betrieb: Das Rollup eines Monats braucht den letzten Wert davor.
            rotate_all_stale(self.tmp, self.index, TZ, now=_dt.datetime.fromtimestamp(part[0][0], TZ))
            hotbuffer.append_many(self.tmp, entity_id, part, TZ)
        self.index.record_write(entity_id, rows[0][0])
        self.index.record_write(entity_id, rows[-1][0])
        self.rows[entity_id] = rows

    # Erwartungen, unabhängig von der Rechnung der App.
    def growth(self, entity_id: str, start: float, end: float) -> float:
        total, previous = 0.0, None
        for ts, value in self.rows[entity_id]:
            if previous is not None and start <= ts < end:
                if value >= previous:
                    total += value - previous
                elif entity_id != METER:
                    total += value if value < 0.9 * previous else value - previous
            previous = value
        return total

    def on_seconds(self, start: float, end: float) -> float:
        rows = [*self.rows[SWITCH], (self.now.timestamp(), 0.0)]
        return sum(
            max(0.0, min(b[0], end) - max(a[0], start)) for a, b in zip(rows, rows[1:], strict=False) if a[1] >= 0.5
        )

    def integral(self, start: float, end: float) -> float:
        rows = [*self.rows[SENSOR], (self.now.timestamp(), 0.0)]
        return sum(a[1] * max(0.0, min(b[0], end) - max(a[0], start)) for a, b in zip(rows, rows[1:], strict=False))


@pytest.fixture(params=list(CASES))
def setup(request, tmp_path: Path):
    built = Setup(tmp_path, *CASES[request.param])
    yield built
    built.index.close()


@pytest.fixture(params=list(CASES))
def long_setup(request, tmp_path: Path):
    """Wie ``setup``, aber mit 15 Monaten Vorlauf, damit auch ein rollierendes Jahr mitten im Archiv beginnt."""
    now, _first, switch_day = CASES[request.param]
    built = Setup(tmp_path, now, now - _dt.timedelta(days=450), switch_day, pace=7)
    yield built
    built.index.close()


@pytest.fixture
def client(setup: Setup, monkeypatch: pytest.MonkeyPatch):
    yield from _client(setup, monkeypatch)


@pytest.fixture
def long_client(long_setup: Setup, monkeypatch: pytest.MonkeyPatch):
    yield from _client(long_setup, monkeypatch)


def _client(setup: Setup, monkeypatch: pytest.MonkeyPatch):
    now = setup.now

    class _FixedClock(_dt.datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return now.astimezone(tz) if tz else now

    coordinator = StorageCoordinator()
    deps = api_routes.ApiDependencies(
        data_dir=setup.tmp, index=setup.index, tz=TZ, coordinator=coordinator,
        ingestion=IngestionService(setup.tmp, setup.index, TZ, coordinator), api_token=lambda: "test-token",
        app_version="0.0.0-test", collect_notices=lambda: [], latest_backup=lambda: None,
    )
    app = FastAPI()
    app.include_router(api_routes.create_api_router(deps, api_routes.ApiState()))
    monkeypatch.setattr(api_routes, "datetime", _FixedClock)
    with TestClient(app) as test_client:
        yield test_client


def _query(client, entity_ids: str, bucket, **params) -> dict:
    response = client.get("/api/query-multi", params={"entity_ids": entity_ids, "bucket": bucket, **params})
    assert response.status_code == 200, response.text
    return response.json()


def _section_end(ts: float, bucket: int) -> float:
    """Ende des Abschnitts, der bei ts beginnt: Tage und die Stunde nach dem Kalender, sonst echte Sekunden."""
    if bucket < 86400:
        return ts + bucket
    day = _dt.datetime.fromtimestamp(ts, TZ)
    return (day + _dt.timedelta(days=1)).timestamp()


# --- Summe der Teile = Summe des Ganzen ----------------------------------------------------------------------------


def _windows(setup: Setup) -> dict[str, tuple[float, float]]:
    day = setup.switch_day
    midnight = _local(day.year, day.month, day.day)
    after = _dt.datetime(day.year, day.month, day.day, tzinfo=TZ) + _dt.timedelta(days=1)
    month = setup.now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    return {
        "krumme Ränder im Archiv": (setup.first + 3 * 86400 + 4321, setup.first + 5 * 86400 + 777),
        "Tag der Zeitumstellung": (midnight, after.timestamp()),
        "mitten in der Umstellung": (midnight + 1.6 * 3600, midnight + 3.4 * 3600),
        "über die Monatsgrenze": (month - 1.3 * 86400, month + 0.7 * 86400),
        "bis jetzt": (setup.now.timestamp() - 5 * 3600 - 17, setup.now.timestamp() + 3600),
    }


@pytest.mark.parametrize("name", ["krumme Ränder im Archiv", "Tag der Zeitumstellung", "mitten in der Umstellung", "über die Monatsgrenze", "bis jetzt"])
@pytest.mark.parametrize("bucket", BUCKET_SECONDS)
def test_every_section_of_a_free_window_is_whole_and_right(setup: Setup, client, name: str, bucket: int) -> None:
    start, end = _windows(setup)[name]
    now = setup.now.timestamp()
    data = _query(client, ",".join([COUNTER, ROLE, METER, SWITCH, SENSOR]), bucket, from_ts=start, to_ts=end)
    series = {entry["entity_id"]: entry for entry in data["series"]}
    assert len(series) == 5
    for entry in series.values():
        lo, hi = entry["window_start"], entry["window_end"]
        # Nach außen auf Abschnittsgrenzen, nie mehr als ein Abschnitt je Seite.
        assert lo <= start < _section_end(lo, bucket)
        assert hi == now if end > now else hi >= end
        if hi < now:
            assert hi - end < 90001 if bucket == 86400 else hi - end < bucket
        assert entry["points"][0]["ts"] >= lo and entry["points"][-1]["ts"] < hi
    lo, hi = series[COUNTER]["window_start"], series[COUNTER]["window_end"]
    for entity_id in (COUNTER, ROLE, METER):
        points = series[entity_id]["points"]
        for point in points:
            stop = min(_section_end(point["ts"], bucket), hi)
            assert point["value"] == pytest.approx(setup.growth(entity_id, point["ts"], stop), abs=1e-6), entity_id
        assert sum(p["value"] for p in points) == pytest.approx(setup.growth(entity_id, lo, hi), abs=1e-6)
    points = series[SWITCH]["points"]
    for point in points:
        stop = min(_section_end(point["ts"], bucket), hi)
        assert point["value"] == pytest.approx(setup.on_seconds(point["ts"], stop), abs=1e-3)
    assert sum(p["value"] for p in points) == pytest.approx(setup.on_seconds(lo, hi), abs=1e-3)
    points = [p for p in series[SENSOR]["points"]]
    lengths = [min(_section_end(p["ts"], bucket), hi) - p["ts"] for p in points]
    assert sum(lengths) == pytest.approx(hi - lo)
    assert sum(p["value"] * length for p, length in zip(points, lengths, strict=True)) == pytest.approx(setup.integral(lo, hi), rel=1e-6)


@pytest.mark.parametrize("params", [
    {"range": "week"}, {"range": "week", "offset": -1}, {"range": "week", "continuous": "true"},
    {"range": "month", "offset": -1}, {"range": "month", "continuous": "true"}, {"range": "day"}, {"range": "day", "continuous": "true"},
], ids=str)
def test_the_sum_of_a_period_does_not_depend_on_the_grouping(setup: Setup, client, params: dict) -> None:
    sums: dict[str, dict[int, float]] = {}
    for bucket in BUCKET_SECONDS:
        data = _query(client, ",".join([COUNTER, ROLE, METER, SWITCH]), bucket, **params)
        for entry in data["series"]:
            sums.setdefault(entry["entity_id"], {})[bucket] = sum(p["value"] for p in entry["points"])
    lo, hi = data["window_start"], data["window_end"]
    for entity_id, by_bucket in sums.items():
        expected = setup.on_seconds(lo, hi) if entity_id == SWITCH else setup.growth(entity_id, lo, hi)
        assert by_bucket == {bucket: pytest.approx(expected, abs=1e-3) for bucket in BUCKET_SECONDS}, entity_id


# --- Automatische Gruppierung: der angeschnittene Anfang im Archiv -------------------------------------------------


def _integral_of(points: list[dict], start: float, end: float) -> float:
    """Wert mal Dauer: Jeder Punkt gilt vom Beginn seines Abschnitts (im Fenster) bis zum nächsten."""
    stamps = [max(p["ts"], start) for p in points] + [end]
    return sum(p["value"] * (b - a) for p, a, b in zip(points, stamps, stamps[1:], strict=False))


@pytest.mark.parametrize("params", [
    {"range": "week"}, {"range": "week", "offset": -1}, {"range": "month"}, {"range": "month", "offset": -1},
    {"range": "quarter"}, {"range": "year"},
], ids=str)
def test_the_automatic_grouping_counts_the_cut_first_section(long_setup: Setup, long_client, params: dict) -> None:
    """Ein rollierender Zeitraum beginnt mitten am Tag. Liegt sein Anfang in einem archivierten Monat, fehlte der erste
    Tag (Zähler) oder die erste Stunde (Schalter, Messwert): Das Rollup kennt nur ganze Abschnitte."""
    ids = [COUNTER, ROLE, METER, SWITCH, SENSOR]
    for kind in ("line", "bar"):
        query = {
            "entity_ids": ",".join(ids), "continuous": "true", "kinds": ",".join(f"{x}:{kind}" for x in ids), **params,
        }
        response = long_client.get("/api/query-multi", params=query)
        assert response.status_code == 200, response.text
        data = response.json()
        lo, hi = data["window_start"], data["window_end"]
        assert lo > long_setup.first
        series = {entry["entity_id"]: entry["points"] for entry in data["series"]}
        fixed = {
            entry["entity_id"]: entry["points"]
            for entry in _query(long_client, ",".join(ids), 86400, continuous="true", **params)["series"]
        } if params["range"] != "quarter" else None
        for entity_id in (COUNTER, ROLE, METER, SWITCH):
            total = sum(p["value"] for p in series[entity_id])
            expected = long_setup.on_seconds(lo, hi) if entity_id == SWITCH else long_setup.growth(entity_id, lo, hi)
            assert total == pytest.approx(expected, abs=1e-3), (entity_id, kind)
            if fixed is not None:
                assert total == pytest.approx(sum(p["value"] for p in fixed[entity_id]), abs=1e-3), (entity_id, kind)
        stamps = [p["ts"] for p in series[SENSOR]]
        assert len(stamps) == len(set(stamps)) and not series[SENSOR][0].get("held")
        assert _integral_of(series[SENSOR], lo, hi) == pytest.approx(long_setup.integral(lo, hi), rel=1e-6), kind


@pytest.mark.parametrize("name", ["im selben Abschnitt", "bis zur Grenze", "über mehrere", "ab der Grenze"])
def test_a_cut_start_is_counted_once(setup: Setup, name: str) -> None:
    """Auch an der Zeitumstellung, wo zwei Ortszeiten derselben Zone nicht nach ihrer Uhrzeit vergleichbar sind."""
    day = setup.switch_day
    half_past_one = _local(day.year, day.month, day.day, 1, 30)
    for start in (half_past_one + i * 1800 for i in range(5)):
        if name == "ab der Grenze":
            start += 1800 if start % 3600 else 0
        ends = {
            "im selben Abschnitt": [start + 600], "bis zur Grenze": [start + 1800],
            "über mehrere": [start + 3600, start + 3 * 3600 + 600, start + 20 * 3600], "ab der Grenze": [start + 3600, start + 5000],
        }[name]
        for end in ends:
            bounds = [_dt.datetime.fromtimestamp(ts, TZ) for ts in (start, end)]

            def rows(entity_id: str, kind: str, level: str, bounds=bounds):
                found = query_mod._fine_rows_until(setup.tmp, setup.index, entity_id, kind, level, *bounds, TZ, setup.now)
                stamps = [row.bucket_start for row in found]
                assert stamps == sorted(set(stamps))
                return found

            for level, entity_id in (("tag", COUNTER), ("stunde", ROLE)):
                total = sum(row.value for row in rows(entity_id, "counter", level))
                assert total == pytest.approx(setup.growth(entity_id, start, end), abs=1e-6)
            assert sum(row.on_seconds for row in rows(SWITCH, "switch", "stunde")) == pytest.approx(setup.on_seconds(start, end))
            hours = rows(SENSOR, "standard", "stunde")
            assert sum(row.covered_seconds for row in hours) == pytest.approx(end - start)
            assert sum(row.value * row.covered_seconds for row in hours) == pytest.approx(setup.integral(start, end))


def test_only_the_cut_section_is_read_from_the_raw_values(long_setup: Setup, monkeypatch) -> None:
    read: list[tuple[float, float]] = []
    original = query_mod._raw_sections

    def spy(data_dir, index, entity_id, aggregation_type, start, end, *rest):
        read.append((start.timestamp(), end.timestamp()))
        return original(data_dir, index, entity_id, aggregation_type, start, end, *rest)

    monkeypatch.setattr(query_mod, "_raw_sections", spy)
    for entity_id, seconds in ((COUNTER, 86400), (SWITCH, 3600), (SENSOR, 3600)):
        read.clear()
        query_mod.query_series(long_setup.tmp, long_setup.index, entity_id, "year", TZ, long_setup.now, continuous=True)
        assert len(read) == 1 and 0 < read[0][1] - read[0][0] < seconds, entity_id
        read.clear()
        query_mod.query_series(long_setup.tmp, long_setup.index, entity_id, "year", TZ, long_setup.now)
        assert read == [], "ein Kalenderzeitraum beginnt auf einer Grenze"


def test_a_dense_first_day_does_not_break_the_chart(setup: Setup, monkeypatch) -> None:
    """Der angeschnittene Tag darf mehr Rohwerte haben als die Rohwert-Ansicht zeigt (100.000)."""
    monkeypatch.setattr(query_mod, "MAX_RAW_QUERY_POINTS", 10)
    start = _dt.datetime.fromtimestamp(setup.first + 3 * 86400 + 4321, TZ)
    end = _dt.datetime(start.year, start.month, start.day, tzinfo=TZ) + _dt.timedelta(days=2)
    rows = query_mod._fine_rows_until(setup.tmp, setup.index, COUNTER, "counter", "tag", start, end, TZ, setup.now)
    assert sum(row.value for row in rows) == pytest.approx(setup.growth(COUNTER, start.timestamp(), end.timestamp()), abs=1e-6)


def test_the_change_of_clocks_gives_days_of_23_and_25_hours(setup: Setup, client) -> None:
    start, end = _windows(setup)["Tag der Zeitumstellung"]
    hours = _query(client, SENSOR, 3600, from_ts=start, to_ts=end)["series"][0]["points"]
    assert len(hours) == (23 if setup.switch_day.month == 3 else 25) == round((end - start) / 3600)
    assert [b["ts"] - a["ts"] for a, b in zip(hours, hours[1:], strict=False)] == [3600] * (len(hours) - 1)
    days = _query(client, SENSOR, 86400, from_ts=start + 1, to_ts=end - 1)["series"][0]["points"]
    assert [p["ts"] for p in days] == [start]


def test_the_running_section_is_marked_as_partial(setup: Setup, client) -> None:
    now = setup.now.timestamp()
    for bucket in BUCKET_SECONDS:
        for entry in _query(client, f"{COUNTER},{SENSOR}", bucket, from_ts=now - 7200, to_ts=now + 7200)["series"]:
            flags = [bool(p.get("partial")) for p in entry["points"]]
            assert flags[:-1] == [False] * (len(flags) - 1)
            assert flags[-1] is (_section_end(entry["points"][-1]["ts"], bucket) > now)
    past = _query(client, COUNTER, 3600, from_ts=now - 90000, to_ts=now - 80000)["series"][0]
    assert not any(p.get("partial") for p in past["points"])


def test_values_marked_as_deleted_count_in_no_grouping(setup: Setup, client) -> None:
    """Ein Rollup kennt keine Löschmarken: Ein Tag aus ihm ergäbe eine andere Summe als seine Minuten."""
    rows = setup.rows[COUNTER]
    start = _local(setup.switch_day.year, setup.switch_day.month, setup.switch_day.day)
    victims = [row for row in rows if start + 3 * 3600 <= row[0] < start + 5 * 3600]
    setup.index.mark_deleted(COUNTER, [ts for ts, _ in victims], values=[v for _, v in victims])
    setup.rows[COUNTER] = [row for row in rows if row not in victims]
    end = _section_end(start, 86400)
    for bucket in BUCKET_SECONDS:
        points = _query(client, COUNTER, bucket, from_ts=start, to_ts=end)["series"][0]["points"]
        assert sum(p["value"] for p in points) == pytest.approx(setup.growth(COUNTER, start, end), abs=1e-6), bucket


def test_a_switch_that_stays_on_counts_across_the_month(setup: Setup, client) -> None:
    """Vor dem Fenster eingeschaltet, seitdem kein Wechsel: jeder Abschnitt ist voll „an“."""
    entity_id = "binary_sensor.dauer"
    setup._write(entity_id, "binary_sensor", None, None, [(setup.first + 100, 1.0)])
    rotate_all_stale(setup.tmp, setup.index, TZ, now=setup.now)
    start, end = _windows(setup)["über die Monatsgrenze"]
    for bucket in BUCKET_SECONDS:
        entry = _query(client, entity_id, bucket, from_ts=start, to_ts=end)["series"][0]
        assert sum(p["value"] for p in entry["points"]) == pytest.approx(entry["window_end"] - entry["window_start"]), bucket


def test_the_number_of_switchings_is_grouped_too(setup: Setup, client) -> None:
    start, end = _windows(setup)["krumme Ränder im Archiv"]
    start, end = query_mod.bucket_window(start, end, 86400, TZ)
    expected = sum(1 for ts, value in setup.rows[SWITCH] if value and start <= ts < end)
    for bucket in BUCKET_SECONDS:
        entry = _query(client, SWITCH, bucket, from_ts=start, to_ts=end, metrics=f"{SWITCH}:count")["series"][0]
        assert entry["source_type"] == "switch"
        assert sum(p["value"] or 0 for p in entry["points"]) == expected, bucket


# --- Form der Antwort -----------------------------------------------------------------------------------------------


def test_lines_start_at_the_window_and_bars_do_not_invent_a_point(setup: Setup, client) -> None:
    quiet = "sensor.ruhig"
    now = setup.now.timestamp()
    setup._write(quiet, "sensor", "measurement", "°C", [(now - 90000, 5.0), (now - 600, 6.0)])
    line = _query(client, quiet, 60, range="day")["series"][0]
    assert line["points"][0]["ts"] == setup.now.replace(hour=0, minute=0, second=0).timestamp() and line["points"][0].get("held")
    assert line["chart_type"] == "line"
    bars = _query(client, quiet, 60, range="day", kinds=f"{quiet}:bar")["series"][0]
    assert bars["chart_type"] == "bar"


def test_an_unknown_entity_is_empty_but_valid(client) -> None:
    entry = _query(client, "sensor.gibt_es_nicht", 60, range="day")["series"][0]
    assert entry["points"] == []
    entry = _query(client, "sensor.gibt_es_nicht", 60, from_ts=1000, to_ts=2000)["series"][0]
    assert entry["points"] == [] and entry["window_start"] == 960


def test_without_a_bucket_the_answer_is_unchanged(setup: Setup, client) -> None:
    data = client.get(f"/api/query-multi?entity_ids={COUNTER}&range=day").json()
    assert all("partial" not in p for p in data["series"][0]["points"])


@pytest.mark.parametrize("query, reason", [
    ("bucket=7", "keine erlaubte Stufe"),
    ("bucket=0", "keine erlaubte Stufe"),
    ("bucket=60&raw=true", "mit Rohwerten"),
    ("bucket=raw&raw=true", "beides zugleich"),
    ("bucket=raw&range=month", "Rohwerte für einen Monat"),
    (f"bucket=raw&from_ts=1000000&to_ts={1000000 + 9 * 86400}", "Rohwerte für ein langes Fenster"),
    ("bucket=roh", "kein Wort"),
    ("bucket=060", "keine Zahl in anderer Schreibweise"),
    ("bucket=60&compare=true", "mit Vergleich"),
    ("bucket=60&range=month&heatmap=true", "mit Heatmap"),
    ("bucket=60&range=year&columns=true&px=300", "mit Spalten"),
    ("bucket=60&range=year", "zu viele Punkte je Serie"),
    ("bucket=3600&range=decade", "zu viele Punkte je Serie"),
    (f"bucket=60&from_ts=1000000&to_ts={1000000 + 60 * (MAX_BUCKET_POINTS + 2)}", "freies Fenster mit zu vielen Punkten"),
    ("bucket=60&from_ts=1000", "nur der Beginn"),
])
def test_invalid_requests_are_rejected_with_400(client, query: str, reason: str) -> None:
    assert client.get(f"/api/query-multi?entity_ids={COUNTER}&{query}").status_code == 400, reason


def test_many_entities_share_a_limit_of_points(client) -> None:
    ids = ",".join(f"sensor.viele_{i}" for i in range(12))  # 12 × 44.640 Punkte
    assert client.get(f"/api/query-multi?entity_ids={ids}&bucket=60&range=month").status_code == 400
    assert client.get(f"/api/query-multi?entity_ids={ids}&bucket=300&range=month").status_code == 200


def test_too_many_raw_rows_leave_the_series_out_and_the_rest_comes(setup: Setup, client, monkeypatch) -> None:
    for _ in range(50):  # die Reihenfolge folgt der Dichte laut Index
        setup.index.record_write(SENSOR, setup.rows[SENSOR][-1][0])
    monkeypatch.setattr(api_routes, "MAX_RAW_REQUEST_ROWS", 1000)
    data = _query(client, f"{SENSOR},{SWITCH}", 60, range="week", offset=-1)
    by_id = {entry["entity_id"]: entry for entry in data["series"]}
    assert by_id[SENSOR]["limit_exceeded"] is True and by_id[SENSOR]["points"] == []
    assert by_id[SWITCH]["points"] and "limit_exceeded" not in by_id[SWITCH]


def test_a_dense_week_in_minutes_is_not_cut_off(setup: Setup, client, monkeypatch) -> None:
    """Ein 5-Sekunden-Sensor hat 120.960 Werte je Woche, mehr als die 100.000 der Rohwert-Ansicht."""
    monkeypatch.setattr(query_mod, "MAX_RAW_QUERY_POINTS", 100)
    entry = _query(client, SENSOR, 60, range="week", offset=-1)["series"][0]
    assert len(entry["points"]) > 5000


def _by_id(client, entity_ids: str, bucket, **params) -> dict[str, dict]:
    return {entry["entity_id"]: entry for entry in _query(client, entity_ids, bucket, **params)["series"]}


@pytest.mark.parametrize("params", [{"range": "day"}, {"range": "week"}, {"range": "hour", "continuous": True}])
def test_ungrouped_lines_come_raw_and_everything_else_in_minutes(setup: Setup, client, params: dict) -> None:
    ids = f"{SENSOR},{COUNTER},{SWITCH}"
    raw = {x["entity_id"]: x for x in client.get("/api/query-multi", params={"entity_ids": SENSOR, "raw": True, **params}).json()["series"]}
    minutes = _by_id(client, ids, 60, **params)
    mixed = _by_id(client, ids, "raw", **params)
    assert mixed[SENSOR]["points"] == raw[SENSOR]["points"] and mixed[SENSOR]["chart_type"] == "line"
    assert mixed[COUNTER] == minutes[COUNTER] and mixed[SWITCH] == minutes[SWITCH]


def test_an_ungrouped_sensor_drawn_as_bars_stays_in_minutes(setup: Setup, client) -> None:
    params = {"range": "day", "kinds": f"{SENSOR}:bar"}
    assert _by_id(client, SENSOR, "raw", **params) == _by_id(client, SENSOR, 60, **params)


def test_ungrouped_values_in_a_free_window(setup: Setup, client) -> None:
    end = setup.now.timestamp() - 3 * 86400
    points = _by_id(client, SENSOR, "raw", from_ts=end - 3600, to_ts=end)[SENSOR]["points"]
    expected = [value for ts, value in setup.rows[SENSOR] if end - 3600 < ts < end]
    assert len(expected) > 30 and [p["value"] for p in points if end - 3600 < p["ts"] < end] == expected
