"""Verhaltenstests für _detail_bucket_series() — die neue Datengrundlage für
die Energiebericht-Erweiterungen (Detail-Charts, Stärkster/schwächster Tag).

Prüft insbesondere die Bilanz-Identität für Verbrauch (dieselbe wie in
_monatsverlauf_for_year()) und die Unterscheidung Eigenverbrauch (Erzeugung
minus Einspeisung) vs. Eigenversorgung (Verbrauch minus Netzbezug) — beide
sind nur ohne Speicher identisch, mit Speicher unterscheiden sie sich um den
Netto-Speicher-Fluss (Entladung minus Ladung). Aufbau angelehnt an
test_energiedashboard_flow.py (eigene, kleinere Anlage: mehrere Tage statt
mehrerer Stunden EINES Tages, da _detail_bucket_series bei range="month"
Tages-Buckets liefert)."""

from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

import _paths  # noqa: F401
from _paths import TEMPLATES


try:
    import pyarrow as pa  # noqa: F401

    from app import energiedashboard_routes as ed
    from app.storage import hotbuffer
    from app.storage import query as query_mod
    from app.storage.index import Index

    _PYARROW_AVAILABLE = True
except ImportError:  # pragma: no cover — Umgebung ohne pyarrow
    _PYARROW_AVAILABLE = False

import pytest

pytestmark = pytest.mark.skipif(not _PYARROW_AVAILABLE, reason="pyarrow fehlt")

TZ = ZoneInfo("Europe/Berlin")
# Mitten im April 2024 — range="month"/offset=0 deckt dann den 1.-15. April
# vollständig über den Hot Buffer ab (kein Rollup/Archiv nötig, siehe
# _query_completed_plus_live_fine: current_month_start == window_start).
NOW = _dt.datetime(2024, 4, 15, 12, 0, 0, tzinfo=TZ)


class _FesteUhr(_dt.datetime):
    @classmethod
    def now(cls, tz=None):  # noqa: A003
        return NOW.astimezone(tz) if tz else NOW


class _Anlage:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.index = Index(tmp / "index.sqlite")
        self.service = ed.EnergieDashboardService(
            ed.EnergieDashboardDependencies(
                data_dir=tmp, index=self.index, tz=TZ, templates=None, app_root_context=None,
            )
        )

    def zaehler(self, entity_id: str, *werte: tuple[_dt.datetime, float]) -> None:
        self.index.get_or_create_entity(entity_id, "sensor", "total_increasing", "kWh")
        for zeitpunkt, stand in werte:
            self.index.record_write(entity_id, zeitpunkt.timestamp())
            hotbuffer.append(self.tmp, entity_id, zeitpunkt.timestamp(), stand, TZ)

    def close(self) -> None:
        self.index.close()


def _tag(tag: int, stunde: float) -> _dt.datetime:
    return _dt.datetime(2024, 4, tag, tzinfo=TZ) + _dt.timedelta(hours=stunde)


@pytest.fixture()
def tmp(tmp_path_factory) -> Path:
    d = Path(tempfile.mkdtemp(prefix="zeitarchiv-edash-detail-", dir=tmp_path_factory.mktemp("edash")))
    yield d
    shutil.rmtree(d, ignore_errors=True)


def _anlage_mit_speicher(tmp: Path) -> tuple[_Anlage, dict]:
    """Drei Tage mit Daten (1., 5., 10. April) — dazwischen bewusst Lücken,
    damit die Buckets erkennbar EINZELNEN Tagen zugeordnet sind, nicht nur
    einer Monatssumme. Speicher lädt/entlädt an Tag 1 und 5 symmetrisch
    (kein Nettoeffekt), an Tag 10 asymmetrisch (Netto-Entladung 4 kWh) —
    genau dort muss Eigenversorgung von Eigenverbrauch abweichen.

    Zusätzlicher Messpunkt bei NOW (15. April, Zählerstand unverändert seit
    dem 10.) für jede Entität: _entity_series() ersetzt bei offset=0 den
    zeitlich LETZTEN Bucket durch eine frische Tages-Abfrage für "heute"
    (siehe deren Docstring) — ohne einen Messpunkt exakt an NOW wäre der
    10. selbst (der sonst letzte Bucket mit Daten) fälschlich das Ziel
    dieses Ersetzens und ginge dabei verloren, weil der 15. selbst dann
    keine eigene Kontur hätte. Delta 0, ändert an keiner erwarteten Summe
    etwas."""
    a = _Anlage(tmp)
    a.zaehler("sensor.netz", (_tag(1, 0), 100.0), (_tag(1, 23), 104.0),
              (_tag(5, 0), 104.0), (_tag(5, 23), 110.0),
              (_tag(10, 0), 110.0), (_tag(10, 23), 113.0), (NOW, 113.0))
    a.zaehler("sensor.pv", (_tag(1, 0), 500.0), (_tag(1, 23), 520.0),
              (_tag(5, 0), 520.0), (_tag(5, 23), 560.0),
              (_tag(10, 0), 560.0), (_tag(10, 23), 600.0), (NOW, 600.0))
    a.zaehler("sensor.einspeisung", (_tag(1, 0), 50.0), (_tag(1, 23), 58.0),
              (_tag(5, 0), 58.0), (_tag(5, 23), 70.0),
              (_tag(10, 0), 70.0), (_tag(10, 23), 80.0), (NOW, 80.0))
    a.zaehler("sensor.speicher_laden", (_tag(1, 0), 10.0), (_tag(1, 23), 12.0),
              (_tag(5, 0), 12.0), (_tag(5, 23), 14.0),
              (_tag(10, 0), 14.0), (_tag(10, 23), 15.0), (NOW, 15.0))
    a.zaehler("sensor.speicher_entladen", (_tag(1, 0), 5.0), (_tag(1, 23), 7.0),
              (_tag(5, 0), 7.0), (_tag(5, 23), 9.0),
              (_tag(10, 0), 9.0), (_tag(10, 23), 14.0), (NOW, 14.0))

    config = ed._empty_config()
    config.update({
        "netzbezug": "sensor.netz",
        "einspeisung": "sensor.einspeisung",
        "erzeuger": [{"entity_id": "sensor.pv", "name": "Dach-PV"}],
        "speicher": [{
            "name": "Heimspeicher",
            "laden_entity_id": "sensor.speicher_laden",
            "entladen_entity_id": "sensor.speicher_entladen",
        }],
        "hub_name": "Haus",
    })
    return a, config


def _series(monkeypatch, tmp: Path):
    a, config = _anlage_mit_speicher(tmp)
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    read_cache = query_mod.QueryReadCache()
    result = a.service._detail_bucket_series(  # noqa: SLF001 — Verhaltenstest der internen Hilfsfunktion
        config, "month", 0, NOW, read_cache,
    )
    return result, a


def test_periodensummen_entsprechen_der_bilanz_identitaet(monkeypatch, tmp: Path) -> None:
    """Netzbezug 4+6+3=13, Erzeugung 20+40+40=100, Einspeisung 8+12+10=30,
    Speicherladung 2+2+1=5, Speicherentladung 2+2+5=9 — Verbrauch daraus
    exakt wie in _monatsverlauf_for_year(): netz+erz+entladen-einsp-laden."""
    result, a = _series(monkeypatch, tmp)
    try:
        assert sum(result["netzbezug"].values()) == pytest.approx(13.0)
        assert sum(result["erzeugung"].values()) == pytest.approx(100.0)
        assert sum(result["einspeisung"].values()) == pytest.approx(30.0)
        erwarteter_verbrauch = 13.0 + 100.0 + 9.0 - 30.0 - 5.0
        assert sum(result["verbrauch"].values()) == pytest.approx(erwarteter_verbrauch)
    finally:
        a.close()


def test_eigenverbrauch_und_eigenversorgung_unterscheiden_sich_um_speicher_netto(
    monkeypatch, tmp: Path,
) -> None:
    """Ohne Speicher wären beide identisch (dieselbe physikalische Größe von
    zwei Seiten). Mit Netto-Speicherentladung (hier 9-5=4 kWh) liegt
    Eigenversorgung um genau diese 4 kWh über Eigenverbrauch — sie zählt die
    Speicherentladung als zusätzliche, nicht aus dem Netz stammende
    Versorgung mit, was Eigenverbrauch (reine PV-Größe) nicht tut."""
    result, a = _series(monkeypatch, tmp)
    try:
        eigenverbrauch_total = sum(result["eigenverbrauch"].values())
        eigenversorgung_total = sum(result["eigenversorgung"].values())
        assert eigenverbrauch_total == pytest.approx(70.0)  # erz100 - einsp30
        assert eigenversorgung_total == pytest.approx(74.0)  # verbrauch87 - netz13
        assert eigenversorgung_total - eigenverbrauch_total == pytest.approx(4.0)
    finally:
        a.close()


def test_tagesbuckets_sind_einzelnen_tagen_zugeordnet(monkeypatch, tmp: Path) -> None:
    """Der eigentliche Zweck der Funktion: nicht nur eine Periodensumme,
    sondern ein Bucket je Tag mit Daten. Day 10 hat wegen der asymmetrischen
    Speichernutzung eine andere Eigenverbrauch/Eigenversorgung-Differenz als
    Tag 1/5 (dort 0, an Tag 10 die vollen 4 kWh) — das lässt sich nur auf
    Tagesebene zeigen, nicht an der Periodensumme allein."""
    result, a = _series(monkeypatch, tmp)
    try:
        netzbezug_tage = sorted(result["netzbezug"].items())
        assert len(netzbezug_tage) >= 3, "Erwartet mindestens einen Bucket je beliefertem Tag (1./5./10.)"
        werte = sorted(round(v, 3) for v in result["netzbezug"].values() if v)
        assert werte == [3.0, 4.0, 6.0]

        diff_je_tag = {
            ts: round(result["eigenversorgung"].get(ts, 0.0) - result["eigenverbrauch"].get(ts, 0.0), 3)
            for ts in set(result["eigenverbrauch"]) | set(result["eigenversorgung"])
        }
        # Nur EIN Tag (der 10., mit Netto-Entladung) darf eine Abweichung
        # ungleich 0 zeigen — an Tag 1/5 war Ladung == Entladung.
        abweichende_tage = [v for v in diff_je_tag.values() if abs(v) > 0.01]
        assert abweichende_tage == pytest.approx([4.0])
    finally:
        a.close()


def test_ohne_erzeuger_oder_netzbezug_bleiben_serien_leer(monkeypatch, tmp: Path) -> None:
    """Kein Sonderfall im Code nötig — series() liefert für eine leere
    entity_id einfach {} zurück, die Bilanz-Identität rechnet klaglos mit
    Nullen weiter."""
    a = _Anlage(tmp)
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    config = ed._empty_config()
    read_cache = query_mod.QueryReadCache()
    try:
        result = a.service._detail_bucket_series(config, "month", 0, NOW, read_cache)  # noqa: SLF001
        assert result["erzeugung"] == {}
        assert result["netzbezug"] == {}
        assert result["verbrauch"] == {}
    finally:
        a.close()


# ---------------------------------------------------------------------------
# _staerkster_schwaechster_tag() / _is_outage_day() / _strongest_weakest_row()
#
# Nutzt dieselbe Anlage wie oben (Tag 1/5/10 mit Daten, Tag 15 = NOW mit
# Delta 0 überall — das ist zugleich der Ausfalltag-Testfall: Erzeugung UND
# Verbrauch sind dort beide 0, darf also nirgends als Rekord auftauchen).
# Erwartete Tageswerte (Hand gerechnet, siehe Kommentare oben in der Datei):
#   Tag  1: Netzbezug=4, Erzeugung=20, Einspeisung=8,  Verbrauch=16, Eigenverbrauch=12, Eigenversorgung=12
#   Tag  5: Netzbezug=6, Erzeugung=40, Einspeisung=12, Verbrauch=34, Eigenverbrauch=28, Eigenversorgung=28
#   Tag 10: Netzbezug=3, Erzeugung=40, Einspeisung=10, Verbrauch=37, Eigenverbrauch=30, Eigenversorgung=34
# ---------------------------------------------------------------------------

def _rows(monkeypatch, tmp: Path):
    a, config = _anlage_mit_speicher(tmp)
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    read_cache = query_mod.QueryReadCache()
    rows = a.service._staerkster_schwaechster_tag(config, "month", 0, NOW, read_cache)  # noqa: SLF001
    return {row["label"]: row for row in rows}, a


def test_ausfalltag_taucht_nirgends_als_rekord_auf(monkeypatch, tmp: Path) -> None:
    """Tag 15 (NOW) hat Erzeugung=Verbrauch=0 — ein klassischer Ausfalltag,
    kein echter "bester Verbrauchstag" (0 kWh Verbrauch wäre sonst für
    Verbrauch, wo weniger besser ist, fälschlich der Bestwert)."""
    rows, a = _rows(monkeypatch, tmp)
    try:
        for row in rows.values():
            for seite in ("best", "worst"):
                eintrag = row[seite]
                if eintrag is not None:
                    assert "15." not in eintrag["date_label"], f"{row['label']}/{seite}: {eintrag}"
    finally:
        a.close()


def test_stromertrag_gleichstand_gewinnt_chronologisch_frueherer_tag(monkeypatch, tmp: Path) -> None:
    """Tag 5 und Tag 10 haben beide 40 kWh Erzeugung — Tag 5 muss gewinnen
    (chronologisch früher), nicht per Zufall irgendeiner der beiden."""
    rows, a = _rows(monkeypatch, tmp)
    try:
        stromertrag = rows["Stromertrag"]
        assert stromertrag["best"]["date_label"] == "5. Apr"
        assert stromertrag["best"]["value"] == pytest.approx(40.0)
        assert stromertrag["worst"]["date_label"] == "1. Apr"
        assert stromertrag["worst"]["value"] == pytest.approx(20.0)
        # (20+40+40)/3 — der Bezugspunkt fürs "ggü. Ø X" im Bericht.
        assert stromertrag["avg"] == pytest.approx(33.3, abs=0.1)
    finally:
        a.close()


def test_netzbezug_und_verbrauch_sind_invertiert(monkeypatch, tmp: Path) -> None:
    """Bei Netzbezug/Verbrauch ist "bester Tag" der mit dem NIEDRIGSTEN
    Wert — Tag 10 hat den niedrigsten Netzbezug (3) und sollte dort als
    bester Tag erscheinen, obwohl er bei Erzeugung der (gleich-)höchste ist."""
    rows, a = _rows(monkeypatch, tmp)
    try:
        netzbezug = rows["Netzbezug"]
        assert netzbezug["best"]["date_label"] == "10. Apr"
        assert netzbezug["best"]["value"] == pytest.approx(3.0)
        assert netzbezug["worst"]["date_label"] == "5. Apr"
        assert netzbezug["worst"]["value"] == pytest.approx(6.0)

        verbrauch = rows["Verbrauch"]
        assert verbrauch["best"]["date_label"] == "1. Apr"
        assert verbrauch["best"]["value"] == pytest.approx(16.0)
        assert verbrauch["worst"]["date_label"] == "10. Apr"
        assert verbrauch["worst"]["value"] == pytest.approx(37.0)
    finally:
        a.close()


def test_autarkie_und_eigenverbrauch_als_tagesquote_in_prozent(monkeypatch, tmp: Path) -> None:
    """Autarkie = (Verbrauch-Netzbezug)/Verbrauch, Eigenverbrauch =
    Eigenverbrauch/Erzeugung — beide als Tagesquote in %, mit Delta in
    Prozentpunkten (as_points=True), nicht als relative %-Änderung wie bei
    den kWh-Kennzahlen."""
    rows, a = _rows(monkeypatch, tmp)
    try:
        autarkie = rows["Autarkie"]
        assert autarkie["is_pkt"] is True
        # Tag 10: (37-3)/37*100 = 91.9 % — der höchste der drei Tage.
        assert autarkie["best"]["date_label"] == "10. Apr"
        assert autarkie["best"]["value"] == pytest.approx(91.9, abs=0.1)
        # Tag 1: (16-4)/16*100 = 75.0 % — der niedrigste.
        assert autarkie["worst"]["date_label"] == "1. Apr"
        assert autarkie["worst"]["value"] == pytest.approx(75.0, abs=0.1)

        eigenverbrauch = rows["Eigenverbrauch"]
        # Tag 10: 30/40*100 = 75 %, Tag 1: 12/20*100 = 60 %.
        assert eigenverbrauch["best"]["date_label"] == "10. Apr"
        assert eigenverbrauch["best"]["value"] == pytest.approx(75.0, abs=0.1)
        assert eigenverbrauch["worst"]["date_label"] == "1. Apr"
        assert eigenverbrauch["worst"]["value"] == pytest.approx(60.0, abs=0.1)
    finally:
        a.close()


def test_ohne_gueltigen_tag_bleiben_best_und_worst_none(monkeypatch, tmp: Path) -> None:
    """Eine Anlage ganz ohne Daten (nur der Ausfalltag NOW) darf nicht mit
    einem falschen "Rekord" aus lauter Nullen antworten."""
    a = _Anlage(tmp)
    a.zaehler("sensor.netz", (NOW, 100.0))
    a.zaehler("sensor.pv", (NOW, 500.0))
    monkeypatch.setattr(ed, "datetime", _FesteUhr)
    config = ed._empty_config()
    config.update({"netzbezug": "sensor.netz", "erzeuger": [{"entity_id": "sensor.pv", "name": "PV"}], "hub_name": "Haus"})
    read_cache = query_mod.QueryReadCache()
    try:
        rows = {row["label"]: row for row in a.service._staerkster_schwaechster_tag(config, "month", 0, NOW, read_cache)}  # noqa: SLF001
        assert rows["Stromertrag"]["best"] is None
        assert rows["Stromertrag"]["worst"] is None
    finally:
        a.close()


def test_bar_chart_geometry_stapelt_comp_b_auf_comp_a() -> None:
    """Regressionstest für einen echten Bug: comp_a und comp_b wurden zuerst
    beide unabhängig von der Grundlinie aus nach oben gezeichnet (statt
    gestapelt) — der jeweils kleinere Anteil verschwand dadurch komplett
    unter dem größeren, statt als eigenes, farblich erkennbares Segment zu
    erscheinen (in der Optik: der Legenden-Farbton stimmte nicht mit dem
    tatsächlich sichtbaren Balken überein). comp_b muss oberhalb von comp_a
    beginnen, nicht bei derselben y-Koordinate."""
    current = [{"label": "1.–7.", "a": 30.0, "b": 10.0, "day_count": 7}]
    previous = [{"label": "1.–7.", "a": 20.0, "b": 5.0, "day_count": 7}]
    geometry = ed.EnergieDashboardService._bar_chart_geometry(  # noqa: SLF001
        current, previous, "a", "b", current_avg=40.0, previous_avg=25.0,
    )
    bar = geometry["bars"][0]["current"]
    # comp_a reicht von der Grundlinie bis a_y — comp_b schließt GENAU DORT
    # an (b_y + b_h == a_y), überlappt also nicht mit comp_a.
    assert bar["a_y"] + bar["a_h"] == pytest.approx(geometry["baseline_y"])
    assert bar["b_y"] + bar["b_h"] == pytest.approx(bar["a_y"])
    # Und die Summe beider Segmente ergibt exakt den Hintergrundbalken (die
    # tatsächlich gemessene Gesamtsumme comp_a+comp_b).
    assert bar["b_y"] == pytest.approx(bar["backing_y"])


def test_monatssumme_des_laufenden_monats_ist_ein_einziger_monatswert(monkeypatch, tmp: Path) -> None:
    """Jahresbericht/Trend-Popups (Code-Review D3): _monthly_sum_by_year() muss für den laufenden
    Monat EINEN Monats-Bucket mit der Summe seit dem 1. liefern. Die Feinaufschlüsselung in
    Tages-Buckets (nur für Sparklines) hatte den Monats-Slot sonst auf den letzten Tag
    reduziert."""
    a, _config = _anlage_mit_speicher(tmp)
    try:
        monkeypatch.setattr(ed, "datetime", _FesteUhr)
        monthly = a.service._monthly_sum_by_year(  # noqa: SLF001
            ["sensor.netz"], NOW, query_mod.QueryReadCache(),
        )
        april = {ts: v for ts, v in monthly.items() if _dt.datetime.fromtimestamp(ts, TZ).year == 2024}
        assert list(april) == [_dt.datetime(2024, 4, 1, tzinfo=TZ).timestamp()]
        assert april[_dt.datetime(2024, 4, 1, tzinfo=TZ).timestamp()] == pytest.approx(13.0)
    finally:
        a.close()


def test_heutige_stunden_werden_nicht_als_tage_gezaehlt(monkeypatch, tmp: Path) -> None:
    """Code-Review D-M1: Die Detail-Serien sind Tages-Buckets. Stunden von heute (Verfeinerung nur
    für Sparklines) dürfen nicht als eigene „Tage“ in Stärkster/schwächster Tag oder Ø eingehen."""
    a = _Anlage(tmp)
    try:
        monkeypatch.setattr(ed, "datetime", _FesteUhr)
        heute = _dt.datetime(2024, 4, 15, tzinfo=TZ)
        a.zaehler(
            "sensor.pv",
            (_tag(14, 0), 0.0), (heute + _dt.timedelta(hours=8), 5.0),
            (heute + _dt.timedelta(hours=10), 9.0), (NOW, 12.0),
        )
        config = ed._empty_config()
        config.update({"erzeuger": [{"entity_id": "sensor.pv", "name": "PV"}]})
        series = a.service._detail_bucket_series(  # noqa: SLF001
            config, "month", 0, NOW, query_mod.QueryReadCache(),
        )
        assert series["erzeugung"]
        for ts in series["erzeugung"]:
            local = _dt.datetime.fromtimestamp(ts, TZ)
            assert (local.hour, local.minute) == (0, 0), local
    finally:
        a.close()


def test_detail_charts_mischen_nicht_den_vormonat_in_den_laufenden_monat(monkeypatch, tmp: Path) -> None:
    """Code-Review D-M2: Die Balken-Gruppen sind kalendarisch beschriftet (1.–7. …). Ein
    rollierendes 30-Tage-Fenster würde Märztage in die April-Gruppen mischen."""
    a, config = _anlage_mit_speicher(tmp)
    try:
        monkeypatch.setattr(ed, "datetime", _FesteUhr)
        # Zusätzlich Daten Ende März (liegen im rollierenden, nicht im kalendarischen Fenster).
        a.zaehler(
            "sensor.pv",
            (_dt.datetime(2024, 3, 25, tzinfo=TZ), 400.0), (_dt.datetime(2024, 3, 26, tzinfo=TZ), 450.0),
        )
        calls: list[bool] = []
        original = a.service._detail_bucket_series  # noqa: SLF001

        def spy(cfg, range_key, offset, now, read_cache, continuous=False):
            calls.append(continuous)
            return original(cfg, range_key, offset, now, read_cache, continuous)

        monkeypatch.setattr(a.service, "_detail_bucket_series", spy)
        charts = a.service._report_detail_charts(  # noqa: SLF001
            config, "month", 0, NOW, query_mod.QueryReadCache(),
        )
        assert charts is not None
        assert calls == [False, False]
    finally:
        a.close()


def test_bar_chart_achse_endet_auf_rundem_teilstrich() -> None:
    """Energiebericht-Balken haben eine kWh-Skala: Teilstriche in runden Schritten, der
    oberste liegt über dem größten Balken und markiert die volle Chart-Höhe."""
    current = [{"label": "1.–7.", "a": 30.0, "b": 10.0, "day_count": 7}]
    previous = [{"label": "1.–7.", "a": 20.0, "b": 5.0, "day_count": 7}]
    geometry = ed.EnergieDashboardService._bar_chart_geometry(  # noqa: SLF001
        current, previous, "a", "b", current_avg=40.0, previous_avg=25.0,
    )
    assert [t["value"] for t in geometry["ticks"]] == [0.0, 10.0, 20.0, 30.0, 40.0]
    assert geometry["ticks"][0]["y"] == pytest.approx(geometry["baseline_y"])
    assert geometry["ticks"][-1]["y"] == pytest.approx(ed._CHART_TOP_PAD)  # noqa: SLF001
    # Der größte Balken (40) reicht genau bis zum obersten Teilstrich.
    assert geometry["bars"][0]["current"]["backing_y"] == pytest.approx(ed._CHART_TOP_PAD)  # noqa: SLF001
    assert ed._nice_axis_step(0.0) == 0.0  # noqa: SLF001
    assert ed._nice_axis_step(757.6) == 200.0  # noqa: SLF001


def test_monatsbericht_hat_einen_balken_je_tag_ohne_vorperiodenbalken() -> None:
    """Rainer, Dezember 2026: Tagesbalken statt fünf Wochenpaare. Die Vorperiode erscheint nur
    als Ø-Linie, und die fällt bei unvollständigem Vergleich (previous_avg=None) weg."""
    start = _dt.datetime(2026, 11, 1, tzinfo=TZ)
    series = {"a": {(start + _dt.timedelta(days=d)).timestamp(): 1.0 + d for d in range(30)}, "b": {}}
    groups = ed.EnergieDashboardService._month_scope_groups(None, series, start, TZ)  # noqa: SLF001
    assert len(groups) == 30
    assert groups[0]["a"] == 1.0 and groups[29]["a"] == 30.0
    assert [g["label"] for g in groups if g["label"]] == ["1", "5", "10", "15", "20", "25", "30"]
    geometry = ed.EnergieDashboardService._bar_chart_geometry(  # noqa: SLF001
        groups, None, "a", "b", current_avg=15.5, previous_avg=None,
    )
    assert geometry["single"] and geometry["avg_y_previous"] is None
    assert all(bar["previous"] is None for bar in geometry["bars"])


def test_laufende_summe_vergleicht_bis_zum_selben_tag() -> None:
    """Laufender Monat am 10.: verglichen wird mit den ersten 10 Tagen der Vorperiode,
    nicht mit ihrer ganzen Summe."""
    geometry = ed.EnergieDashboardService._cumulative_geometry(  # noqa: SLF001
        [2.0] * 30, [1.0] * 31, elapsed=10,
    )
    assert geometry["current_total"] == pytest.approx(20.0)
    assert geometry["previous_same_day"] == pytest.approx(10.0)
    assert geometry["compare_day"] == 10 and not geometry["full_previous"]
    assert geometry["pct"] == pytest.approx(100.0)
    assert len(geometry["labels"]) == 31 and geometry["labels"][-1] == "31"
    # Abgeschlossener Monat (30 Tage) gegen ganzen Vormonat (31 Tage), wie die Kacheln.
    full = ed.EnergieDashboardService._cumulative_geometry(  # noqa: SLF001
        [2.0] * 30, [1.0] * 31, elapsed=30, running_period=False,
    )
    assert full["previous_same_day"] == pytest.approx(31.0) and full["full_previous"]


def test_bericht_reihenfolge_wird_bereinigt_und_kosten_co2_zusammengelegt() -> None:
    """Unbekannte/doppelte Abschnitte fallen weg, fehlende kommen ans Ende. Kosten und CO₂ direkt
    hintereinander werden ein Block mit zwei Karten."""
    order = ed._bericht_reihenfolge(["co2", "unbekannt", "kosten", "co2"])  # noqa: SLF001
    assert order[:2] == ["co2", "kosten"] and sorted(order) == sorted(ed.BERICHT_ABSCHNITTE)
    config = {"bericht_reihenfolge": order, **{f"bericht_{k}": True for k in ed.BERICHT_ABSCHNITTE}}
    config["bericht_kennzahlen"] = False
    sections = ed._bericht_abschnitte(config)  # noqa: SLF001
    assert sections[0] == "kosten_co2" and "kennzahlen" not in sections and "co2" not in sections


def test_bericht_schalter_uebernehmen_bisherige_kachel_kopplung() -> None:
    """Ohne eigene Schalter folgen Kosten, CO₂ und Verbraucheranteile im Bericht weiter den
    Dashboard-Kacheln; ein gespeicherter eigener Schalter gewinnt."""
    import json

    class _Index:
        def __init__(self, data: dict) -> None:
            self.data = data

        def get_setting(self, key, default=""):
            return json.dumps(self.data)

    old = ed._load_config(_Index({"show_kostenanalyse": False, "show_verbraucheranteile": False}))  # noqa: SLF001
    assert not old["bericht_kosten"] and not old["bericht_co2"] and not old["bericht_verbraucher"]
    new = ed._load_config(_Index({"show_kostenanalyse": False, "bericht_kosten": True}))  # noqa: SLF001
    assert new["bericht_kosten"] and not new["bericht_co2"]


def test_kosten_je_verbraucher_uebernehmen_den_alten_bericht_chip() -> None:
    """Der Schalter „Kosten je Verbraucher“ ersetzt den Bericht-Chip „Kosten-Spalte“: wer ihn
    ausgeschaltet hatte, bekommt den neuen Schalter aus; sonst gilt die Vorgabe an."""
    import json

    class _Index:
        def __init__(self, data: dict) -> None:
            self.data = data

        def get_setting(self, key, default=""):
            return json.dumps(self.data)

    assert ed._load_config(_Index({}))["show_verbraucher_kosten"]  # noqa: SLF001
    assert not ed._load_config(_Index({"bericht_verbraucher_kosten": False}))["show_verbraucher_kosten"]  # noqa: SLF001
    kept = ed._load_config(_Index({"bericht_verbraucher_kosten": False, "show_verbraucher_kosten": True}))  # noqa: SLF001
    assert kept["show_verbraucher_kosten"] and "bericht_verbraucher_kosten" not in kept


class _IndexStub:
    def __init__(self, first_ts: dict[str, float | None]) -> None:
        self.first_ts = first_ts

    def get_entity(self, entity_id: str):
        return {"first_ts": self.first_ts[entity_id]} if entity_id in self.first_ts else None


def _coverage_service(first_ts: dict[str, float | None]):
    return ed.EnergieDashboardService(
        ed.EnergieDashboardDependencies(
            data_dir=Path("."), index=_IndexStub(first_ts), tz=TZ, templates=None, app_root_context=None,
        )
    )


def test_vorperiode_mit_spaetem_archivbeginn_ist_unvollstaendig() -> None:
    """Energiebericht März 2024 (offset=-1 bei NOW 15.4.): Vorperiode ist der Februar mit 29 Tagen.
    Beginnt das Archiv einer Rolle am 22.2., sind nur 8 Tage erfasst — der Vergleich wird ausgeblendet.
    Eine Rolle ganz ohne Daten zählt nicht (sie fehlt in beiden Perioden gleich)."""
    config = {"netzbezug": "sensor.netz", "einspeisung": "sensor.ein", "erzeuger": [{"entity_id": "sensor.pv"}]}
    spaet = _dt.datetime(2024, 2, 22, tzinfo=TZ).timestamp()
    frueh = _dt.datetime(2023, 1, 1, tzinfo=TZ).timestamp()
    result = _coverage_service({"sensor.netz": frueh, "sensor.pv": spaet, "sensor.ein": None}) \
        ._comparison_coverage(config, "month", -1, NOW)  # noqa: SLF001
    assert not result["complete"]
    assert (result["covered_days"], result["total_days"]) == (8, 29)
    assert result["first_day"] == _dt.date(2024, 2, 22)
    # Tagesstreifen: 29 Februartage, ab dem 22. erfasst. Früher in der Bericht-Route gebaut, wo der
    # Query-Parameter `range` die eingebaute range() überdeckte (500 bei unvollständigem Vormonat).
    assert len(result["day_strip"]) == 29 and sum(result["day_strip"]) == 8

    voll = _coverage_service({"sensor.netz": frueh, "sensor.pv": frueh, "sensor.ein": None}) \
        ._comparison_coverage(config, "month", -1, NOW)  # noqa: SLF001
    assert voll["complete"]
    assert voll["covered_days"] == voll["total_days"] == 29


def test_tageskalender_markiert_rekordtage_und_laesst_zukunft_leer(monkeypatch) -> None:
    """Monatsbericht April 2024 bei NOW 15.4.: 30 Felder, der 1.4. ist ein Montag (kein Vorlauf).
    Stromertrag: höchster Tag stärkster, niedrigster schwächster; Verbrauch umgekehrt. Tage nach
    heute sind 'future' ohne Wert, ein Tag ohne Bucket bleibt None."""
    def ts(day: int) -> float:
        return _dt.datetime(2024, 4, day, tzinfo=TZ).timestamp()

    erzeugung = {ts(d): 10.0 + d for d in range(1, 16) if d != 5}
    verbrauch = {ts(d): 40.0 + d for d in range(1, 16)}
    service = _coverage_service({})
    monkeypatch.setattr(service, "_detail_bucket_series",
                        lambda *a, **k: {"erzeugung": erzeugung, "verbrauch": verbrauch})
    config = {"erzeuger": [{"entity_id": "sensor.pv"}]}
    cals = service._report_day_calendar(config, 0, NOW, None)  # noqa: SLF001
    solar, use = cals
    assert solar["lead"] == 0 and len(solar["cells"]) == 30
    assert solar["cells"][14]["best"] and solar["cells"][0]["worst"]
    assert solar["cells"][4]["value"] is None and not solar["cells"][4]["future"]
    assert solar["cells"][15]["future"] and solar["cells"][15]["value"] is None
    assert use["cells"][0]["best"] and use["cells"][14]["worst"]
    assert solar["cells"][0]["t"] == 0.0 and solar["cells"][14]["t"] == 1.0
    # Ohne Erzeuger kein Stromertrag-Kalender.
    assert [c["label"] for c in service._report_day_calendar({}, 0, NOW, None)] == ["Verbrauch"]  # noqa: SLF001


def test_dashboard_tagesverlauf_waehlt_monat_und_tag(monkeypatch) -> None:
    """Karte „Tagesverlauf“ im Dashboard: Monat zeigt den Monat (Versatz wie gewählt), Tag den Monat
    des Tages samt selected_day; Stunde/Jahr und eine abgeschaltete Karte liefern nichts."""
    service = _coverage_service({})
    seen: list[int] = []

    def fake_calendar(config, month_offset, now, read_cache):
        seen.append(month_offset)
        return [{"label": "Verbrauch"}]

    monkeypatch.setattr(service, "_report_day_calendar", fake_calendar)
    month = service.compute_day_calendar({}, "month", -2, NOW)
    assert month["month_offset"] == -2 and month["selected_day"] is None
    assert (month["year"], month["month"]) == (2024, 2)
    # 20 Tage vor dem 15.4. ist der 26.3.: Monat März (Versatz -1), Tag 26.
    day = service.compute_day_calendar({}, "day", -20, NOW)
    assert (day["month_offset"], day["selected_day"], day["month"]) == (-1, 26, 3)
    assert seen == [-2, -1]
    for range_key in ("hour", "year"):
        assert service.compute_day_calendar({}, range_key, 0, NOW)["calendars"] == []
    assert service.compute_day_calendar({"show_tageskalender": False}, "month", 0, NOW)["calendars"] == []


def test_bericht_abschnitte_haben_vorgaben() -> None:
    config = ed._empty_config()  # noqa: SLF001
    assert config["bericht_tageskalender"] is False
    assert all(config[k] for k in ("bericht_kurzfazit", "bericht_detail", "bericht_rekordtage", "bericht_auffaelligkeiten"))


def test_ladebeleg_eingabe_wird_geprueft() -> None:
    assert ed._parse_ladebeleg("") is None  # noqa: SLF001
    assert ed._parse_ladebeleg("kein json") is None  # noqa: SLF001
    beleg = ed._parse_ladebeleg('{"abgabe": " Rainer ", "empfaenger": "Joanna", "preisregel": "fixed", "preis_ct": "30,5"}')  # noqa: SLF001
    # Ohne Bezeichnung ein Ladebericht: so waren alle Berichte vor Roadmap 1.95 gemeint.
    assert beleg == {"art": "laden", "abgabe": "Rainer", "empfaenger": "Joanna", "preisregel": "fixed", "preis_fest": 0.305}
    # Unbekannte Preisregel fällt auf „fixed“ zurück, ein negativer Preis gilt als nicht eingetragen.
    beleg = ed._parse_ladebeleg('{"preisregel": "mischpreis", "preis_ct": "-3"}')  # noqa: SLF001
    assert beleg["preisregel"] == "fixed" and beleg["preis_fest"] is None


def test_ladebeleg_fester_preis_rechnet_je_tag(monkeypatch) -> None:
    """Fester Preis: Betrag je Ladetag = kWh × Preis; Tage unter 0,05 kWh (Standby) fehlen auf dem Beleg."""
    def ts(day: int) -> float:
        return _dt.datetime(2024, 3, day, tzinfo=TZ).timestamp()

    service = _coverage_service({})
    monkeypatch.setattr(service, "_entity_series", lambda *a, **k: ({ts(2): 21.4, ts(3): 0.01, ts(9): 18.6}, False))
    row = {"entity_id": "sensor.wallbox", "ladebeleg": {"preisregel": "fixed", "preis_fest": 0.30}}
    data = service.ladebeleg_data({}, row, -1, NOW, None)
    assert [d["kwh"] for d in data["days"]] == [21.4, 18.6]
    assert [d["amount"] for d in data["days"]] == [6.42, 5.58]
    assert data["total_kwh"] == 40.0 and data["amount"] == 12.0 and data["price"] == 0.30


def test_ladebericht_ohne_betrag_zeigt_nur_energie(monkeypatch) -> None:
    """Preisregel „none“: reine Übersicht, weder Preis noch Betrag (auch nicht je Tag)."""
    assert ed._parse_ladebeleg('{"preisregel": "none"}')["preisregel"] == "none"  # noqa: SLF001
    service = _coverage_service({})
    ts = _dt.datetime(2024, 3, 2, tzinfo=TZ).timestamp()
    monkeypatch.setattr(service, "_entity_series", lambda *a, **k: ({ts: 21.4}, False))
    row = {"entity_id": "sensor.wallbox", "ladebeleg": {"preisregel": "none", "preis_fest": 0.30}}
    data = service.ladebeleg_data({}, row, -1, NOW, None)
    assert data["total_kwh"] == 21.4 and data["amount"] is None and data["price"] is None
    assert "amount" not in data["days"][0]


def test_speicher_tage_voll_und_leer_zaehlen_einmal(monkeypatch) -> None:
    """Ein Tag, der 98 % erreicht, zählt als voll, auch wenn er nachts bis zur unteren Grenze lief;
    leer heißt Tagesminimum höchstens 2 Punkte über dem Monatsminimum."""
    points = [
        {"ts": _dt.datetime(2024, 3, 1, 12, tzinfo=TZ).timestamp(), "value": 60.0, "min": 10.0, "max": 100.0},   # voll
        {"ts": _dt.datetime(2024, 3, 2, 12, tzinfo=TZ).timestamp(), "value": 20.0, "min": 11.0, "max": 40.0},    # leer (11 ≤ 10 + 2)
        {"ts": _dt.datetime(2024, 3, 3, 12, tzinfo=TZ).timestamp(), "value": 50.0, "min": 30.0, "max": 70.0},    # dazwischen
        {"ts": _dt.datetime(2024, 3, 4, 12, tzinfo=TZ).timestamp(), "value": None, "min": None, "max": None},    # keine Daten
    ]
    monkeypatch.setattr(ed.query_mod, "query_series", lambda *a, **k: {"points": points})
    service = _coverage_service({})
    monkeypatch.setattr(service, "_storage_capacity", lambda config: 12.0)
    config = {"speicher": [{"entladen_entity_id": "sensor.ent", "soc_entity_id": "sensor.soc"}]}
    detail = service._report_storage_detail(config, {"speicher_entladen": 270.0}, "month", -1, NOW, None)  # noqa: SLF001
    assert detail["cycles"] == 22.5
    (soc,) = detail["socs"]
    assert soc["name"] == ""
    assert (soc["full"], soc["empty"], soc["between"], soc["days"], soc["points"]) == (1, 1, 1, 3, 4)


def test_ladezustand_stunden_werden_zu_tagen() -> None:
    """query_series liefert beim Monat Stunden-Buckets; der Bericht zählt aber Tage."""
    def ts(day: int, hour: int) -> float:
        return _dt.datetime(2024, 3, day, hour, tzinfo=TZ).timestamp()

    points = [
        {"ts": ts(1, 6), "value": 20.0, "min": 10.0, "max": 30.0},
        {"ts": ts(1, 14), "value": 90.0, "min": 80.0, "max": 100.0},
        {"ts": ts(2, 6), "value": None, "min": None, "max": None},
    ]
    days = ed.EnergieDashboardService._daily_soc_points(points, TZ)  # noqa: SLF001
    assert [(d["value"], d["min"], d["max"]) for d in days] == [(55.0, 10.0, 100.0), (None, None, None)]


def test_druckseiten_css_setzt_seitenzaehler_und_escaped_text() -> None:
    css = ed.print_page_css('Energiebericht "Nov" </style>')
    assert 'content:"Seite " counter(page) " von " counter(pages)' in css
    assert '\\"Nov\\"' in css and "</style>" not in css
    # Oben leere Randboxen auf jeder Seite: Chrome lässt seine eigene Kopfzeile nur weg, wenn die
    # Seite am oberen Rand eigene Randboxen hat (content:none erzeugt keine).
    assert '@top-left{content:""}@top-center{content:""}@top-right{content:""}' in css
    assert "content:none" not in css and "@page:first" not in css


def test_spezifischer_ertrag_je_erzeuger_und_gesamt() -> None:
    config = {"erzeuger": [{"entity_id": "sensor.dach", "kwp": 7.0}, {"entity_id": "sensor.bkw", "kwp": 2.0}]}
    current = {"erzeuger_breakdown": [{"entity_id": "sensor.dach", "value": 536.2}, {"entity_id": "sensor.bkw", "value": 87.7}]}
    year_ago = {"erzeuger_breakdown": [{"entity_id": "sensor.dach", "value": 504.8}, {"entity_id": "sensor.bkw", "value": 81.1}]}
    spez = ed.EnergieDashboardService._report_specific_yield(config, current, year_ago)  # noqa: SLF001
    assert spez["rows"]["sensor.dach"] == {"kwp": 7.0, "value": 76.6, "prev": 72.1}
    assert spez["total"] == {"kwp": 9.0, "value": 69.3, "prev": 65.1}
    # Ohne Leistung bei einem Erzeuger keine Summenzeile; ganz ohne Leistung keine Spalte.
    config["erzeuger"][1].pop("kwp")
    assert ed.EnergieDashboardService._report_specific_yield(config, current, None)["total"] is None  # noqa: SLF001
    assert ed.EnergieDashboardService._report_specific_yield({"erzeuger": [{"entity_id": "x"}]}, current, None) is None  # noqa: SLF001


# --- Bezeichnung Laden/Verbrauch (Roadmap 1.95) ---------------------------------------------------


def test_monatsbericht_bezeichnung_laden_oder_verbrauch() -> None:
    assert ed._parse_ladebeleg('{"art": "verbrauch"}')["art"] == "verbrauch"  # noqa: SLF001
    assert ed._parse_ladebeleg('{"art": "laden"}')["art"] == "laden"  # noqa: SLF001
    assert ed._parse_ladebeleg('{"art": "heizung"}')["art"] == "laden"  # noqa: SLF001
    texte = ed._ladebeleg_texts  # noqa: SLF001
    assert texte({"ladebeleg": {"art": "verbrauch"}})["bericht"] == "Verbrauchsbericht"
    assert texte({"ladebeleg": {"art": "verbrauch"}})["abschnitt"] == "Tageswerte"
    assert texte({"ladebeleg": {}})["bericht"] == "Ladebericht"  # gespeichert vor 1.95
    # Beide Wortsätze haben dieselben Schlüssel und Platzhalter, die Vorlage kann jeden einsetzen.
    laden, verbrauch = ed.LADEBELEG_TEXTE["laden"], ed.LADEBELEG_TEXTE["verbrauch"]
    assert laden.keys() == verbrauch.keys()
    for key in laden:
        assert re.findall(r"{\w+}", laden[key]) == re.findall(r"{\w+}", verbrauch[key])


def test_monatsbericht_vorlage_nimmt_den_wortsatz() -> None:
    vorlage = (TEMPLATES / "_energiedashboard_ladebeleg.html").read_text(encoding="utf-8")
    # Keine festen Ladetexte mehr; der Name des Verbrauchers ist die Überschrift.
    for fest in ('_("Ladebericht")', '_("Ladungen")', '_("Geladen von")', '_("In diesem Monat wurde nicht geladen.")'):
        assert fest not in vorlage
    assert "<h1>{{ name }}</h1>" in vorlage and "{{ texts.bericht }} &middot;" in vorlage
    bericht = (TEMPLATES / "_energiedashboard_report.html").read_text(encoding="utf-8")
    assert "{{ b.label }}" in bericht and 'Ladebericht {name}", name=b.name' not in bericht


def test_monatsbericht_vorgabe_aus_dem_namen() -> None:
    """Setup: Wallbox und Auto bekommen beim Einschalten einen Ladebericht, alles andere einen Verbrauchsbericht."""
    setup = (TEMPLATES / "_energiedashboard_setup.html").read_text(encoding="utf-8")
    regex = re.search(r"return (/.*?/)\.test\(text\)", setup).group(1)
    faelle = {
        "Wallbox Garage": "laden", "sensor.wallbox_energy": "laden", "E-Auto": "laden", "sensor.ev_charger": "laden",
        "Heizung": "verbrauch", "Wärmepumpe": "verbrauch", "Warmwasser": "verbrauch", "Automatik-Pumpe": "verbrauch",
    }
    skript = f"const r = {regex}; const f = {json.dumps(faelle)};" + (
        "const bad = Object.entries(f).filter(([t, art]) => (r.test(t.toLowerCase()) ? 'laden' : 'verbrauch') !== art);"
        "console.log(JSON.stringify(bad));"
    )
    if shutil.which("node") is None:
        pytest.skip("node fehlt")
    out = subprocess.run(["node", "-e", skript], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == []
    # Gespeichert wird die Bezeichnung, ohne Auswahl die Vorgabe.
    assert "art: row.beleg_art || belegArtGuess(row)" in setup
    assert 'beleg_art: row.ladebeleg ? (row.ladebeleg.art || "laden") : ""' in setup
