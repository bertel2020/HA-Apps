"""Zeitraum „Woche“ im Energiedashboard (Roadmap 1.94).

Die Woche ist die ISO-Woche Mo–So. Geprüft wird, was dafür neu ist oder an der Woche anders läuft als an den
übrigen Zeiträumen: das Fenster über einen Monatswechsel und über die Jahresgrenze (KW 53), der Vergleich mit der
Vorwoche, die Auffälligkeiten gegen die drei Vorwochen, das Tageslastprofil der gewählten Woche, die Achse der
Kachel-Popups, eine Woche mit Zeitumstellung und im Frontend Titel, Kalendersprung und Knopf-Reihenfolge."""

from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from _paths import APP, TEMPLATES

from test_energiedashboard_flow import _Anlage, ed

import pyarrow as pa
import pyarrow.parquet as pq

from app import energiedashboard_buckets as eb
from app.storage import hotbuffer, rollup

TZ = ed.ZoneInfo("Europe/Berlin")
JS = (APP / "static/js/energiedashboard.js").read_text(encoding="utf-8")
VIEW = (TEMPLATES / "_energiedashboard_view.html").read_text(encoding="utf-8")


def _uhr(jetzt: _dt.datetime) -> type:
    class _Uhr(_dt.datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: A003 — bewusst dieselbe Signatur
            return jetzt.astimezone(tz) if tz else jetzt

    return _Uhr


# Donnerstag, 10.12.2026: laufend KW 50 (7.–13.12.), Vorwoche KW 49 (30.11.–6.12.) über den Monatswechsel.
JETZT = _dt.datetime(2026, 12, 10, 12, 0, tzinfo=TZ)


def _ts(month: int, day: int, hour: int = 0, year: int = 2026) -> float:
    return _dt.datetime(year, month, day, hour, tzinfo=TZ).timestamp()


def _zaehler(a: _Anlage, entity_id: str, *werte: tuple[float, float], laufend: tuple[int, int] = (2026, 12)) -> None:
    """Zählerstände als (ts, Stand). Werte aus abgeschlossenen Monaten (vor ``laufend``) landen wie im Betrieb im
    Archiv samt Rollup, nur der laufende Monat im Hot-Buffer: eine vergangene Woche liest ihre Tage aus dem Rollup."""
    a.index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
    monate: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for ts, stand in werte:
        local = _dt.datetime.fromtimestamp(ts, TZ)
        monate.setdefault((local.year, local.month), []).append((ts, stand))
        a.index.record_write(entity_id, ts)
    for (jahr, monat), punkte in sorted(monate.items()):
        if (jahr, monat) >= laufend:
            for ts, stand in punkte:
                hotbuffer.append(a.tmp, entity_id, ts, stand, TZ)
            continue
        tabelle = pa.table({"ts": [p[0] for p in punkte], "value": [p[1] for p in punkte]})
        archiv = a.tmp / "archive" / entity_id
        archiv.mkdir(parents=True, exist_ok=True)
        pq.write_table(tabelle, archiv / f"{jahr}-{monat:02d}.parquet")
        # hourly_rollup wie bei jeder Rolle im Betrieb (sync_hourly_rollup_flags): die Auflösung „Stunde“ der Woche
        # liest abgeschlossene Monate aus dieser Stufe.
        rollup.append_completed_month(a.tmp, entity_id, "counter", tabelle, jahr, monat, TZ, hourly_rollup=True)


@pytest.fixture()
def tmp(tmp_path_factory) -> Path:
    d = Path(tempfile.mkdtemp(prefix="zeitarchiv-edash-woche-", dir=tmp_path_factory.mktemp("edash")))
    yield d
    shutil.rmtree(d, ignore_errors=True)


def _verlauf(start: _dt.date, tageswerte: list[float], bis: _dt.datetime, stand: float = 100.0) -> list[tuple[float, float]]:
    """Stündliche Zählerstände ab ``start`` 0:00 bis ``bis`` (wie ein Zähler im Betrieb; mit nur wenigen Punkten
    verteilt der Rollup die Differenzen an Monatsgrenzen anders als hier gedacht). Der Tageswert fällt gleichmäßig
    zwischen 2 und 22 Uhr an: Wem die Stunde über Mitternacht gehört, regelt die Abfrage für alle Zeiträume gleich,
    das ist hier nicht Gegenstand."""
    punkte = []
    tag = 0
    moment = _dt.datetime.combine(start, _dt.time(), TZ)
    while moment <= bis and tag < len(tageswerte):
        punkte.append((moment.timestamp(), round(stand, 6)))
        if 2 <= moment.hour < 22:
            stand += tageswerte[tag] / 20
        moment = (moment + _dt.timedelta(hours=1)).astimezone(TZ)
        if moment.hour == 0:
            tag += 1
    if moment <= bis:
        punkte.append((moment.timestamp(), round(stand, 6)))
    return punkte


# Netz je Tag: KW 48 (23.–29.11.) = 10 kWh, KW 49 (30.11.–6.12.) = 20 kWh, KW 50 bis jetzt 2 kWh je Tag.
NETZ_TAGE = [1, 1, 1, 1, 2, 2, 2] + [2, 2, 3, 3, 3, 3, 4] + [2] * 4
# Waschmaschine ab 9.11.: je 1 kWh in KW 46–48 (am Samstag), 5 kWh in KW 49 (Auffälligkeit gegen die drei Vorwochen).
WASCH_TAGE = ([0, 0, 0, 0, 0, 1, 0] * 3) + [0, 0, 5, 0, 0, 0, 0] + [0] * 4


@pytest.fixture()
def anlage(monkeypatch, tmp: Path):
    a = _Anlage(tmp)
    _zaehler(a, "sensor.netz", *_verlauf(_dt.date(2026, 11, 23), NETZ_TAGE, JETZT))
    _zaehler(a, "sensor.waschmaschine", *_verlauf(_dt.date(2026, 11, 9), WASCH_TAGE, JETZT, stand=0.0))
    config = ed._empty_config()  # noqa: SLF001
    config.update({
        "netzbezug": "sensor.netz",
        "verbraucher": [{"entity_id": "sensor.waschmaschine", "name": "Waschmaschine"}],
        "hub_name": "Haus",
    })
    monkeypatch.setattr(ed, "datetime", _uhr(JETZT))
    yield a, config
    a.close()


# --- Konstanten -----------------------------------------------------------------------------------


def test_week_sits_between_day_and_month_and_has_its_compare_label() -> None:
    assert list(ed.RANGE_LABELS) == ["hour", "day", "week", "month", "year"]
    assert ed.COMPARE_LABELS["week"] == "Vorwoche"
    # Ohne feinere Aufschlüsselung wäre der laufende Tag am Montag der einzige Bucket (Sparkline leer).
    assert ed._FINER_RANGE["week"] == "day"  # noqa: SLF001
    assert ed.ANOMALIE_BASELINE_STEP["week"] == 1
    # Wochen liegen quer zu Monaten: kein gröberer Zeitraum mit genau einem Bucket je Woche.
    assert "week" not in ed._COARSER_RANGE  # noqa: SLF001


def test_reports_stay_month_and_year_only() -> None:
    assert ed.REPORT_RANGE_KEYS == ("month", "year")


# --- Fluss und Vergleich --------------------------------------------------------------------------


def test_past_week_spans_the_month_change_and_carries_the_iso_week(anlage) -> None:
    a, config = anlage
    flow = a.service.compute_flow(config, "week", -1)
    assert flow["range"] == "week"
    assert flow["window_start_ts"] == _ts(11, 30)
    assert flow["window_end_ts"] == _ts(12, 7)
    assert (flow["iso_week"], flow["iso_year"]) == (49, 2026)
    assert flow["kpi"]["netzbezug"] == pytest.approx(20.0)


def test_past_week_compares_calendar_week_against_the_one_before(anlage) -> None:
    a, config = anlage
    flow = a.service.compute_flow(config, "week", -1)
    vergleich, _jetzt, vorher = a.service.compute_period_comparison(config, "week", -1, flow, None)
    assert vorher["netzbezug"] == pytest.approx(10.0)
    assert vergleich["netzbezug"]["pct"] == pytest.approx(100.0)


def test_running_week_is_marked_and_ends_now(anlage) -> None:
    a, config = anlage
    flow = a.service.compute_flow(config, "week", 0)
    assert (flow["iso_week"], flow["iso_year"]) == (50, 2026)
    assert flow["window_start_ts"] == _ts(12, 7)
    assert flow["window_end_ts"] == pytest.approx(JETZT.timestamp())


def test_other_ranges_carry_no_iso_week(anlage) -> None:
    a, config = anlage
    assert "iso_week" not in a.service.compute_flow(config, "month", -1)


@pytest.mark.parametrize(
    ("jetzt", "offset", "erwartet", "start"),
    [
        # Sa 2.1.2027 liegt noch in KW 53 des ISO-Jahres 2026 (28.12.2026–3.1.2027).
        (_dt.datetime(2027, 1, 2, 12, tzinfo=TZ), 0, (53, 2026), (2026, 12, 28)),
        (_dt.datetime(2027, 1, 4, 12, tzinfo=TZ), 0, (1, 2027), (2027, 1, 4)),
        (_dt.datetime(2027, 1, 4, 12, tzinfo=TZ), -1, (53, 2026), (2026, 12, 28)),
        # 29.12.2025 (Montag) gehört schon zu KW 1/2026.
        (_dt.datetime(2026, 1, 1, 12, tzinfo=TZ), 0, (1, 2026), (2025, 12, 29)),
    ],
)
def test_iso_week_and_year_at_the_year_change(monkeypatch, tmp: Path, jetzt, offset, erwartet, start) -> None:
    a = _Anlage(tmp)
    try:
        _zaehler(a, "sensor.netz", (jetzt.timestamp() - 3600, 1.0), laufend=(jetzt.year, jetzt.month))
        config = ed._empty_config()  # noqa: SLF001
        config.update({"netzbezug": "sensor.netz", "hub_name": "Haus"})
        monkeypatch.setattr(ed, "datetime", _uhr(jetzt))
        flow = a.service.compute_flow(config, "week", offset, skip_quality=True)
        assert (flow["iso_week"], flow["iso_year"]) == erwartet
        assert flow["window_start_ts"] == _dt.datetime(*start, tzinfo=TZ).timestamp()
    finally:
        a.close()


def test_anomaly_compares_with_the_three_previous_weeks(anlage) -> None:
    a, config = anlage
    flow = a.service.compute_flow(config, "week", -1)
    anomalien = flow["anomalien"]
    assert [x["name"] for x in anomalien] == ["Waschmaschine"]
    assert anomalien[0]["value"] == pytest.approx(5.0)
    assert anomalien[0]["baseline"] == pytest.approx(1.0)


# --- Tageslastprofil ------------------------------------------------------------------------------


def test_heatmap_shows_the_days_of_the_chosen_week(anlage) -> None:
    a, config = anlage
    rows = a.service.compute_heatmap(config, week_offset=-1)["rows"]
    assert [r["label"] for r in rows] == ["Mo 30.", "Di 1.", "Mi 2.", "Do 3.", "Fr 4.", "Sa 5.", "So 6."]
    assert all(len(r["hours"]) == 24 for r in rows)


def test_heatmap_of_the_running_week_keeps_future_days_empty(anlage) -> None:
    a, config = anlage
    rows = a.service.compute_heatmap(config, week_offset=0)["rows"]
    assert [r["label"] for r in rows][0] == "Mo 7."
    assert rows[-1]["label"] == "So 13."
    for future in rows[4:]:  # Fr 11. bis So 13.
        assert future["hours"] == [None] * 24
    # Heute (Do) nur bis jetzt.
    assert rows[3]["hours"][13] is None


def test_heatmap_without_week_stays_the_last_seven_days(anlage) -> None:
    a, config = anlage
    rows = a.service.compute_heatmap(config)["rows"]
    assert [r["label"] for r in rows] == ["Fr", "Sa", "So", "Mo", "Di", "Mi", "Do"]


def test_heatmap_route_defaults_to_the_last_seven_days() -> None:
    source = (APP / "energiedashboard_routes.py").read_text(encoding="utf-8")
    assert 'def energiedashboard_heatmap(range: str = "day", offset: int = 0)' in source
    assert 'if range == "week":\n                return self.compute_heatmap(config, week_offset=offset)' in source


# --- Kachel-Popups --------------------------------------------------------------------------------


def test_tile_axis_has_weekday_and_date_and_compares_with_the_previous_week(anlage) -> None:
    a, config = anlage
    tile = a.service.compute_single_tile(config, "netzbezug", "week", -1)
    assert tile["labels"] == ["Mo 30.", "Di 1.", "Mi 2.", "Do 3.", "Fr 4.", "Sa 5.", "So 6."]
    assert tile["previous"]["name"] == "Vorwoche"
    assert sum(v for v in tile["series"][0]["values"] if v is not None) == pytest.approx(20.0)


def test_a_week_with_the_dst_change_folds_into_seven_days() -> None:
    """23.–29.3.2026: der Sonntag hat 23 Stunden, die Woche 167. Jeder Tag landet trotzdem auf seinem Wochentag."""
    start = _ts(3, 23)
    hourly = {start + 3600 * i: 1.0 for i in range(167)}
    folded = eb.fold_series(hourly, "week", TZ)
    assert eb.axis_keys("week", _dt.datetime(2026, 3, 23, tzinfo=TZ)) == list(range(7))
    assert [folded[k] for k in range(7)] == [24.0] * 6 + [23.0]


# --- Frontend -------------------------------------------------------------------------------------


def test_frontend_offers_week_between_day_and_month() -> None:
    assert "const RANGE_KEYS = ['hour', 'day', 'week', 'month', 'year'];" in JS
    assert "{key: 'day', label: t('Tag')}, {key: 'week', label: t('Woche')}, {key: 'month', label: t('Monat')}" in JS
    assert "else if (this.range === 'week') delta = weekDeltaFor(dateStr, cur);" in JS
    assert "if (this.range === 'week') return this.periodText;" in JS


def test_anomaly_hint_names_the_three_previous_weeks() -> None:
    assert "week: t('Verglichen wird mit den letzten drei Wochen.')" in VIEW


def test_new_strings_are_in_every_catalog() -> None:
    for path in sorted((APP / "i18n").glob("*.json")):
        if path.name.endswith(".meta.json") or path.name == "glossary.json":
            continue
        catalog = json.loads(path.read_text(encoding="utf-8"))
        assert "KW {week}" in catalog["js"], path.name
        assert "Verglichen wird mit den letzten drei Wochen." in catalog["js"], path.name
        assert "Vorwoche" in catalog["app"], path.name


def _node(script: str) -> str:
    return subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")
@pytest.mark.parametrize(
    ("datum", "montag", "erwartet"),
    [
        ("2026-12-30", (2026, 12, 28), 0),
        ("2027-01-03", (2026, 12, 28), 0),  # Sonntag von KW 53
        ("2027-01-04", (2026, 12, 28), 1),  # KW 1/2027
        ("2026-12-31", (2027, 1, 4), -1),  # zurück in KW 53/2026
        ("2026-03-29", (2026, 3, 23), 0),  # Sommerzeit-Sonntag (23 Stunden)
        ("2026-03-30", (2026, 3, 23), 1),
        ("2026-10-25", (2026, 10, 26), -1),  # Winterzeit-Sonntag (25 Stunden)
        ("2026-11-30", (2026, 12, 7), -1),
        ("2026-01-01", (2026, 12, 7), -49),
    ],
)
def test_week_delta_counts_iso_weeks(datum, montag, erwartet) -> None:
    function = re.search(r"function weekDeltaFor\(dateStr, cur\) \{.*?\n  \}\n", JS, re.S).group(0)
    y, m, d = montag
    out = _node(f"{function}\nconsole.log(weekDeltaFor({datum!r}, {{year: {y}, month: {m}, day: {d}}}));")
    assert int(out) == erwartet


@pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")
@pytest.mark.parametrize(
    ("iso_week", "start", "offset", "erwartet"),
    [
        (49, (2026, 11, 30), -1, "KW 49 · 30. Nov. – 6. Dez. 2026"),
        (53, (2026, 12, 28), -1, "KW 53 · 28. Dez. 2026 – 3. Jan. 2027"),
        (13, (2026, 3, 23), -1, "KW 13 · 23. März – 29. März 2026"),
        (50, (2026, 12, 7), 0, "KW 50 · 7. Dez. – 13. Dez. 2026 · bis 10.12."),
    ],
)
def test_week_title(iso_week, start, offset, erwartet) -> None:
    function = re.search(r"function weekLabel\(data, start, zone\) \{.*?\n  \}\n", JS, re.S).group(0)
    start_ts = _dt.datetime(*start, tzinfo=TZ).timestamp()
    script = (
        "const TZ = 'Europe/Berlin';"
        "const window = {ZA_FORMAT: 'de-DE', ServerTime: {parts: (s) => {"
        "  const p = new Intl.DateTimeFormat('en-CA', {timeZone: TZ, year: 'numeric', month: 'numeric', day: 'numeric'})"
        "    .formatToParts(new Date(s * 1000));"
        "  const g = (k) => Number(p.find((x) => x.type === k).value);"
        "  return {year: g('year'), month: g('month'), day: g('day')};}}};"
        "const t = (k, v) => k.replace(/\\{(\\w+)\\}/g, (_, n) => v[n]);"
        "const zone = (o) => ({...o, timeZone: TZ});"
        f"{function}\n"
        f"console.log(weekLabel({{iso_week: {iso_week}, offset: {offset}, window_end_ts: {JETZT.timestamp()}}},"
        f" new Date({start_ts} * 1000), zone));"
    )
    assert _node(script).strip() == erwartet


# --- Auflösung „Stunde“ (P5) ------------------------------------------------------------------------


def _service(anlage):
    a, config = anlage
    return a.service, config


def test_tile_hourly_resolution_has_168_hours_and_same_total(anlage) -> None:
    service, config = _service(anlage)
    # Vorwoche KW 49 (30.11.–6.12.): November aus der Stunden-Rollup-Stufe, Dezember aus dem Hot Buffer.
    taeglich = service.compute_tile(config, "verbrauch", "week", -1)
    stuendlich = service.compute_tile(config, "verbrauch", "week", -1, resolution="hour")
    assert taeglich["resolution"] == "day" and stuendlich["resolution"] == "hour"
    assert len(stuendlich["keys"]) == len(stuendlich["labels"]) == 168
    assert stuendlich["labels"][0] == "Mo 30. 00:00" and stuendlich["labels"][-1] == "So 6. 23:00"
    for tag_reihe, stunden_reihe in zip(taeglich["series"], stuendlich["series"]):
        assert sum(v or 0 for v in stunden_reihe["values"]) == pytest.approx(sum(v or 0 for v in tag_reihe["values"]))
    # Zeilen und Summe bleiben, nur die Serien werden feiner.
    assert stuendlich["total"] == taeglich["total"]
    # Tag 2 (Di 1.12., 2 kWh) verteilt sich auf 2–22 Uhr.
    netz = next(r for r in stuendlich["series"] if r["kind"] != "device" and r["entity_id"] != "sensor.waschmaschine")
    dienstag = netz["values"][24:48]
    assert dienstag[0] == pytest.approx(0) and dienstag[5] > 0


def test_single_tile_hourly_has_previous_week_by_position(anlage) -> None:
    service, config = _service(anlage)
    data = service.compute_tile(config, "netzbezug", "week", -1, resolution="hour")
    assert data["resolution"] == "hour" and len(data["series"][0]["values"]) == 168
    assert data["previous"]["name"] == "Vorwoche" and len(data["previous"]["values"]) == 168
    # KW 49 = 20 kWh, KW 48 = 10 kWh; Stunde 3 der Woche (Mo 3:00) gegen Mo 3:00 der Vorwoche: 1/20 gegen 1/20.
    assert sum(v or 0 for v in data["series"][0]["values"]) == pytest.approx(20)
    assert sum(v or 0 for v in data["previous"]["values"]) == pytest.approx(10)
    assert data["series"][0]["values"][3] == pytest.approx(0.1)
    assert data["previous"]["values"][3] == pytest.approx(0.05)


def test_hourly_resolution_only_for_week(anlage) -> None:
    service, config = _service(anlage)
    data = service.compute_tile(config, "verbrauch", "month", 0, resolution="hour")
    assert data["resolution"] == "day"
    with pytest.raises(ValueError):
        service.compute_flow(config, "month", 0, hourly=True)


def test_week_hours_follow_dst() -> None:
    service = ed.EnergieDashboardService.__new__(ed.EnergieDashboardService)
    service.deps = type("D", (), {"tz": TZ})()
    herbst = _dt.datetime(2026, 10, 19, tzinfo=TZ)  # Woche mit dem 25.10. (Zeitumstellung, Stunde doppelt)
    fruehling = _dt.datetime(2026, 3, 23, tzinfo=TZ)  # Woche mit dem 29.3. (Stunde fehlt)
    assert len(service._week_hours(herbst)) == 169  # noqa: SLF001
    assert len(service._week_hours(fruehling)) == 167  # noqa: SLF001
    labels = service._hour_labels(service._week_hours(herbst))  # noqa: SLF001
    assert labels.count("So 25. 02:00") == 2


def test_frontend_resolution_switch_only_for_week() -> None:
    # Der Schalter steht nur bei der Woche, die Anfrage trägt die Auflösung nur dann.
    assert "tileHasResolution() {\n        return this.range === 'week';" in JS
    assert "if (this.tileHasResolution()) params.set('resolution', this.tile.resolution);" in JS
    assert 'x-show="tileHasResolution()"' in VIEW
    assert "@click=\"setTileResolution('hour')\"" in VIEW
    # Stundenwerte sind immer eine Linie, deshalb kein Knopf „Balken“.
    assert 'x-show="!tileHourly()"' in VIEW
    assert "const isLine = hourly ? !isShare" in JS


def test_route_rejects_unknown_resolution() -> None:
    quelle = (APP / "energiedashboard_routes.py").read_text(encoding="utf-8")
    assert 'if resolution not in ("day", "hour"):' in quelle
