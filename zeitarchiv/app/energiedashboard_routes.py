"""Energiedashboard: eigenständige Sankey-Ansicht des Energieflusses (Netzbezug/
Erzeuger/Speicherentladung -> zentraler Sammelknoten (Default "Haus", frei
benennbar) -> Verbraucher/Grundlast/Einspeisung/Speicherladung), komplett
unabhängig vom regulären dashboards/dashboard_pins-
System. Ein/Aus-Schalter und Rollen-Konfiguration liegen als zwei Schlüssel in
der bereits vorhandenen generischen settings-Tabelle (Index.get_setting/
set_setting, exakt das Muster von font_scale/color_scheme/dashboard_animation)
statt eines eigenen Tables — es gibt genau eine Instanz, kein m:n-Bedarf
(dieselbe Begründung wie bei saved_charts.entity_ids als JSON-TEXT). Gleiches
Modul-Muster wie api_routes.py/report_routes.py/import_routes.py (Dependencies-
Dataclass + Service mit router()), siehe main.py "main.py-Zeilenbudget".

Perioden-Werte je Rolle nutzen ausschließlich vorhandene Bausteine —
query_series() für die Rohdaten und _table_aggregates()["auto"] für den
korrekten Perioden-Delta-Wert (behandelt Zähler-Resets bereits transparent,
siehe rollup.py) — kein eigener Subtraktions-/Aggregations-Code."""

from __future__ import annotations

from .i18n import N_, tr

import bisect
import calendar
import json
import logging
import math
import re
import statistics
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from . import energie_langzeit, wetter_routes
from .energie_langzeit import grid_meters
from . import energiedashboard_buckets as eb
from . import formats
from .chart_period import calendar_bounds
from .energy_units import ENERGY_UNITS, energy_unit_scale
from .formatting import entity_display_name
from .limits import MAX_RAW_QUERY_POINTS
from .progress import JobProgress
from .storage import cleanup as cleanup_mod
from .storage import query as query_mod
from .storage import rollup as rollup_mod
from .storage.index import Index

logger = logging.getLogger(__name__)

# Preis-Entitäten liefern meist Euro je kWh, manche (Tarif-Templates) Cent je kWh. Die Einheit
# der Entität entscheidet; gerechnet wird intern immer in der Währung selbst.
_CENT_PRICE_UNITS = frozenset({
    "ct/kwh", "cent/kwh", "c/kwh", "¢/kwh", "p/kwh", "pence/kwh", "rp/kwh", "rappen/kwh", "öre/kwh", "gr/kwh", "grosz/kwh",
})


def _price_unit_scale(unit: str | None) -> float:
    """0,01 für Einheiten wie "ct/kWh", sonst 1,0 (Währung je kWh, unbekannte Einheit)."""
    normalized = "".join((unit or "").lower().replace("·", "").replace(".", "").split())
    return 0.01 if normalized in _CENT_PRICE_UNITS else 1.0

SETTING_ENABLED = "energiedashboard_enabled"
SETTING_CONFIG = "energiedashboard_config"
# Ab dieser Version reist ein "schema_version"-Feld im SETTING_CONFIG-JSON
# mit (siehe _load_config()/_save_config() unten) — Schutz gegen künftige
# Formänderungen, die beim Downgrade auf eine ältere Zeitarchiv-Version
# crashen oder falsch interpretiert werden könnten (siehe ROADMAP.md, "Neu
# seit 0.76.1": genau das ist 0.75.0 mit der damaligen speicher-Dict→Liste-
# Änderung passiert, siehe Migration in _load_config()). Fehlt das Feld
# (ältere, unversionierte Configs), gilt implizit Version 0.
CONFIG_SCHEMA_VERSION = 1
# Zähler-Entitäten, die als Energiedashboard-Rolle konfiguriert sind, warten
# hier auf ihren rückwirkenden Rollup-Backfill (bereits archivierte Monate),
# bevor _wartungsplaner sie einzeln nachträgt — siehe process_pending_hourly_backfill().
SETTING_HOURLY_BACKFILL_PENDING = "energiedashboard_hourly_backfill_pending"
#: Meldet den Nachbau an der Kopfleiste an. Ein Backfill über eine lange
#: Historie hält die Entitätssperre und lässt damit die Aufnahme genau dieser
#: Entität warten — sichtbar nur hier, denn ausgelöst hat ihn niemand
#: absichtlich: er hängt am Speichern der Energiedashboard-Konfiguration und
#: läuft erst Minuten später im Wartungsplaner an.
_backfill_progress = JobProgress("hourly-backfill", label=N_("Stunden-Rollup"))
# Kurzlebiger Cache für den Speicher-Wirkungsgrad (siehe _speicher_efficiency).
# Sechs Stunden: der Wert wird über die gesamte Historie gebildet und bewegt
# sich innerhalb eines Tages nicht sichtbar, ein Nutzer soll eine korrigierte
# Sensor-Zuordnung aber auch nicht erst am nächsten Tag wirken sehen — Letzteres
# fängt ohnehin schon die Signatur ab, die Zeitspanne deckt nur neue Messdaten.
SETTING_EFFICIENCY_CACHE = "energiedashboard_speicher_efficiency_cache"
EFFICIENCY_CACHE_TTL_SECONDS = 6 * 60 * 60

# Reihenfolge = Reihenfolge der Knöpfe. "week" ist die ISO-Woche Mo–So (siehe query._window), unabhängig von der Sprache.
RANGE_LABELS = {"hour": N_("Stunde"), "day": N_("Tag"), "week": N_("Woche"), "month": N_("Monat"), "year": N_("Jahr")}
RANGE_KEYS = tuple(RANGE_LABELS)
# Eigene Kopie statt Import von main.py._MONTH_NAMES_DE — dort modul-privat
# (Unterstrich-Präfix), und eine einzelne kurze Konstante rechtfertigt keine
# Kopplung zwischen den Modulen.
_MONTH_NAMES_DE = (
    N_("Januar"), N_("Februar"), N_("März"), N_("April"), N_("Mai"), N_("Juni"),
    N_("Juli"), N_("August"), N_("September"), N_("Oktober"), N_("November"), N_("Dezember"),
)
# Energiebericht (siehe /energiedashboard/report): gerechnet wird er nur für
# Monat/Jahr — Stunde/Tag/Woche sind zu kurze Zeiträume für einen druckbaren
# Rückblick (siehe ROADMAP.md 1.7). Die Route nimmt sie trotzdem an und zeigt
# dann den Monatsbericht des Monats, in dem der Zeitraum endet.
REPORT_RANGE_KEYS = ("month", "year")
# Perioden-Vergleich: immer rollierend (zwei aneinander anschließende
# Fenster fester Länge, siehe compute_flow(..., continuous=True) in
# energiedashboard_data) statt kalendarisch — bleibt dadurch auch für die
# noch laufende Periode und bei dünn archivierten Zeiträumen aussagekräftig.
# Labels bewusst weiter "Vortag/Vormonat/Vorjahr" (nicht "letzte 24 Std."
# o. ä.): auf ±1 Tag/Monat/Jahr genau ist das rollierende Fenster ohnehin
# dasselbe, nur ohne Kalendergrenze als Bezugspunkt.
COMPARE_LABELS = {
    "hour": N_("Vorstunde"), "day": N_("Vortag"), "week": N_("Vorwoche"), "month": N_("Vormonat"), "year": N_("Vorjahr"),
}

# Ab diesem Sensor-Alter gilt ein Wert als "seit Längerem keine neuen Daten"
# und fließt als Warnung in die Bilanz-Kachel ein — unabhängig vom gerade
# betrachteten historischen Zeitraum (auch beim Blick auf "letzten Monat" soll
# ein AKTUELL kaputter Sensor auffallen).
STALE_SECONDS = 2 * 24 * 60 * 60

# Obergrenze für die Zählerrückgang-Prüfung (Rohwerte-Scan je Rolle) — bei
# sehr langen Zeiträumen (Jahr) oder hochfrequenten Sensoren bricht die
# Prüfung dann kontrolliert ab (ResultLimitExceeded) statt die ganze Seite
# zu verlangsamen; die Kachel markiert das als "nicht geprüft" statt einen
# falschen "unauffällig"-Status vorzutäuschen. Deutlich kleiner als
# MAX_RAW_QUERY_POINTS (100.000, siehe limits.py) — hier reicht ein
# günstiger, schneller Scan, kein vollständiger Chart-Datenabruf.
RESET_CHECK_MAX_ROWS = 20_000
# Mindestanteil des Zeitraums mit archivierten Werten, ab dem die Speicher-
# Wirkungsgrad-Prüfung (ohne SOC-Sensor) in Monat/Jahr aussagekräftig ist.
STORAGE_CHECK_MIN_COVERAGE = 0.9
# Energiebericht: unter diesem Anteil archivierter Zeit in der Vorperiode werden
# die "ggü. Vormonat/Vorjahr"-Vergleiche ausgeblendet. Beginnt das Archiv mitten
# im Vormonat, verglich der Bericht sonst z. B. 30 gegen 10 Tage ("+2.128 %").
COMPARE_MIN_COVERAGE = 0.9

# Sparkline-Verfeinerung für die noch laufende Periode (siehe _entity_series):
# "Woche" und "Monat" bucketen auf Tagesebene, "Jahr" auf Monatsebene — der jeweils
# LETZTE (noch nicht abgeschlossene) Bucket ist am Montag bzw. am 1. eines Monats/Jahres
# dadurch der EINZIGE Bucket, eine Sparkline (braucht >=2 Punkte) bleibt also
# tagelang leer. Der feinere Zeitraum hier deckt exakt denselben Zeitraum ab
# (query_series("day"/"month", offset=0) beginnt an derselben Kalendergrenze
# wie der laufende Tages-/Monats-Bucket), ersetzt also nur dessen Auflösung,
# ohne die Summe zu verändern.
_FINER_RANGE = {"week": "day", "month": "day", "year": "month"}

# Kennzahlen-Kacheln mit Diagramm-Popup (compute_tile). Netzbezug und Einspeisung sind genau eine Entität und
# brauchen keinen compute_flow-Lauf (compute_single_tile).
TILE_KPIS = ("erzeugung", "netzbezug", "einspeisung", "verbrauch", "speicher")

# Umgekehrte Richtung: der nächstgröbere Zeitraum, dessen EINZELNE Buckets
# jeweils genau eine Periode des feineren umfassen ("day" liefert Stunden-,
# "month" Tages-, "year" Monats-, "decade" Jahres-Buckets). Damit lassen sich
# die Vergleichsperioden der Auffälligkeiten-Prüfung aus einer Abfrage ablesen,
# statt je Periode eine eigene zu stellen — siehe _anomaly_baseline().
#
# BEWUSST unvollständig: "day" und "year" fehlen, obwohl es für sie einen
# gröberen Zeitraum gäbe. Der Aufwand einer Abfrage hängt nicht an ihrer ANZAHL,
# sondern am gescannten Datenvolumen — und eine gröbere Abfrage liest mehr, als
# die drei Einzelabfragen zusammen brauchen. Nachgemessen (drei Entitäten,
# Demo-Daten):
#
#   Zeitraum   3x einzeln   1x grob    -> genutzt?
#   hour            3,8 ms    1,8 ms      ja
#   day             5,7 ms   49,9 ms      NEIN (Monatsabfrage liest den ganzen
#                                         Monat, drei Tagesabfragen nur 3 Tage)
#   month          33,3 ms   15,0 ms      ja
#   year           32,3 ms   34,1 ms      NEIN ("decade" scannt zehn Jahre)
#
# Für die ausgelassenen Fälle bleibt es bei den Einzelabfragen (siehe den
# Fallback in _anomaly_baseline). "week" fehlt aus einem anderen Grund: Wochen
# liegen quer zu Monaten, kein gröberer Zeitraum hat je Woche genau einen Bucket.
_COARSER_RANGE = {"hour": "day", "month": "year"}

# Tageslastprofil-Heatmap: datetime.weekday() liefert 0=Montag.
_WEEKDAY_LABELS = [N_("Mo"), N_("Di"), N_("Mi"), N_("Do"), N_("Fr"), N_("Sa"), N_("So")]
HEATMAP_DAYS = 7

# Energiebericht, "Erzeugung & Verbrauch im Detail": feste abstrakte
# Koordinaten für die serverseitig gerenderten SVG-Balken-Charts (dasselbe
# Prinzip wie _sparkline_paths() in main.py — Geometrie komplett in Python,
# das Template rendert nur fertige Zahlen). Die viewBox skaliert per CSS
# (width:100%, preserveAspectRatio="none") responsiv, Python muss die
# tatsächliche Renderbreite nie kennen.
_CHART_VB_W = 600.0
_CHART_VB_H = 200.0
_CHART_BASELINE_Y = 170.0
_CHART_TOP_PAD = 10.0


def _nice_axis_step(max_value: float, target_ticks: int = 4) -> float:
    """Runde Schrittweite für die kWh-Achse der Bericht-Balken: 1/2/2,5/5×10^n,
    so dass max_value in etwa target_ticks Schritte passt. 0 bei max_value<=0
    (leerer Chart, keine Skala)."""
    if max_value <= 0:
        return 0.0
    raw = max_value / target_ticks
    magnitude = 10 ** math.floor(math.log10(raw))
    for factor in (1.0, 2.0, 2.5, 5.0, 10.0):
        if factor * magnitude >= raw:
            return factor * magnitude
    return 10.0 * magnitude
# Beschriftete Tage unter den Tagesbalken des Monatsberichts: 31 Zahlen wären im
# Druck zu eng, der letzte Tag des Monats kommt immer dazu.
_DAY_LABELS_SHOWN = frozenset((1, 5, 10, 15, 20, 25))

# "Stärkster & schwächster Tag": ein Tag mit Erzeugung UND Verbrauch unter
# dieser Schwelle gilt als Sensor-/Datenausfall, nicht als echter Rekord
# (siehe _is_outage_day) — 0.01 kWh statt exakt 0, um Rundungsrauschen aus
# der Zähler-Deltabildung nicht als "hat doch Daten" fehlzudeuten.
_OUTAGE_EPSILON_KWH = 0.01


DEFAULT_HUB_NAME = N_("Haus")

# Auffälligkeiten (Schwellenwert-Färbung): bewusst eine EIGENE Leiter und
# ausdrücklich NICHT die Ausreißer-Schwelle je Entität (OUTLIER_THRESHOLD_
# LABELS in formatting.py). Verglichen wird hier ein Perioden-Gesamtwert mit
# dem Schnitt der Vorperioden — ein Prozentsatz ist dafür die richtige Größe,
# weil beide Seiten dieselbe Größenordnung haben. Die Ausreißer-Erkennung sucht
# dagegen unplausible EINZELwerte und misst deshalb in Vielfachen des Üblichen.
# Spaltenhervorhebung der Vergleichstabelle (siehe app.css, data-col-hl): aus, Paare abwechselnd, nur Zeitraum-Spalten,
# eigene Auswahl (die Zeiträume markiert man im Menü „Spalten“, gemerkt je Browser).
COL_HIGHLIGHT_MODES = ("off", "pairs", "main", "custom")
DEFAULT_COL_HIGHLIGHT = "pairs"
ANOMALIE_SCHWELLE_LABELS = {"off": N_("Aus"), "25": "25 %", "50": "50 %", "100": "100 %", "200": "200 %", "300": "300 %"}
# Anzahl vorheriger Perioden, deren Schnitt als "üblicher" Vergleichswert
# dient — mehrere statt nur der einen Vorperiode, damit ein Gerät, das
# einfach nicht jeden Tag läuft (z. B. Waschmaschine), nicht bei jedem
# normalen Lauf als "Anomalie" markiert wird.
ANOMALIE_BASELINE_PERIODS = 3

# Abstand der Vergleichsperioden in Einheiten des angezeigten Zeitraums. Bei
# "Tag" ist es der gleiche Wochentag der Vorwochen (Sa gegen die letzten drei
# Sa, nicht gegen Do/Fr/Fr), bei "Stunde" dieselbe Uhrzeit der Vortage (Mittag
# gegen die letzten drei Mittage, nicht gegen die drei Stunden davor), beim Monat
# derselbe Monat der Vorjahre (Jahreszeiten), bei Woche und Jahr die unmittelbar
# vorangehenden (eine Woche hat keinen „gleichen Wochentag“, die drei Vorwochen
# liegen jahreszeitlich noch nah genug).
ANOMALIE_BASELINE_STEP = {"hour": 24, "day": 7, "week": 1, "month": 12}
# Perioden, bei denen der Vergleich auf die unmittelbar vorangehenden zurückfällt, wenn es im
# gewählten Abstand keine Daten gibt (Monat: kein Vorjahr). Ein Verbraucher mit Jahreszeiten
# (Wärmepumpe) wäre sonst im Oktober gegen Juli bis September stets „+1000 %“.
ANOMALIE_BASELINE_FALLBACK_RANGES = {"month"}

# Mindestabstand zum Vergleichswert in kWh, ab dem eine Überschreitung der
# Prozentschwelle als Auffälligkeit gilt. Ohne ihn wäre ein Gerät, das von
# 0,05 auf 0,12 kWh steigt, "+140 %" und würde bei vielen kleinen Verbrauchern
# ständig anschlagen — ein Prozentwert allein sagt nichts über die Größe.
ANOMALIE_MIN_ABSTAND_KWH = 0.1

# Spielraum der Bilanzprüfung: Eine negative Grundlast gilt erst als Fehler, wenn sie den größeren der
# beiden Werte überschreitet. Ist der Verbrauch vollständig erfasst, schwankt sie um null: Die Zähler
# runden und melden zu verschiedenen Zeitpunkten, und dieser Fehler wächst mit der Energiemenge.
GRUNDLAST_TOLERANZ_KWH = 0.05
GRUNDLAST_TOLERANZ_ANTEIL = 0.005


def _empty_config() -> dict:
    return {
        "netzbezug": None,
        "einspeisung": None,
        # Optionale Anzeige-Namen für die beiden Netz-Rollen — analog zu
        # "name" bei Erzeuger/Speicher/Verbraucher, aber als eigene Skalare
        # statt Teil eines dict/list-Eintrags, weil netzbezug/einspeisung
        # selbst weiterhin einfache Entity-ID-Strings bleiben (kein
        # Schema-Umbau auf {entity_id, name}-Objekte für diese zwei Rollen).
        # Der Sankey-Knotenname bleibt intern immer "Netzbezug"/"Einspeisung"
        # (siehe compute_flow) — nur "label" für die Anzeige weicht ab.
        "netzbezug_name": None,
        "einspeisung_name": None,
        # Weitere Zähler derselben Rolle als [{"entity_id": …}], ihre Werte werden addiert (energie_langzeit.grid_meters).
        # netzbezug/einspeisung bleiben der erste Zähler: Eine ältere App rechnet damit weiter.
        "netzbezug_weitere": [],
        "einspeisung_weitere": [],
        "erzeuger": [],
        "speicher": [],
        "verbraucher": [],
        "verbraucher_gruppen": [],
        "hub_name": None,
        "kosten": None,
        "co2": None,
        "prognose": None,
        # Sichtbarkeit der optionalen Kacheln — alles per Default an. Fehlt
        # der Schlüssel in einer älteren gespeicherten Config (vor dieser
        # Funktion), liefert _load_config() automatisch diesen True-Default,
        # ohne Migration. Energiefluss (Sankey) ist nicht abschaltbar, daher
        # kein eigener Schlüssel dafür.
        "show_autarkie": True,
        "show_verbraucheranteile": True,
        "show_versorgungsanteile": True,
        "show_kostenanalyse": True,
        "show_co2": True,
        "show_tageslastprofil": True,
        # Karte „Tagesverlauf“ (Tageskalender wie im Monatsbericht), nur in Monat und Tag sichtbar.
        "show_tageskalender": True,
        "show_bilanz_datenqualitaet": True,
        # Verbraucheranteile standardmäßig je Einzelgerät — Gruppierung ist
        # ein Opt-in, weil sie einzelne Geräte hinter Gruppennamen verbirgt
        # (nur relevant, wer überhaupt Gruppen angelegt hat).
        "verbraucheranteile_gruppieren": False,
        # Farblegende unter dem Energiefluss — anders als die Kachel-Schalter
        # oben per Default AUS: der Sankey ist auch ohne sie lesbar (Tooltip
        # nennt Name, Wert und Anteil), und eine zusätzliche Zeile unter dem
        # Diagramm soll niemandem ungefragt untergeschoben werden. Bestehende
        # gespeicherte Configs kennen den Schlüssel nicht und bekommen über
        # _load_config() automatisch diesen False-Default — die Legende
        # erscheint also erst, wenn man sie hier einschaltet.
        "show_sankey_legende": False,
        # Kosten je Verbraucher (Verbrauch × Netzbezug-Preis, als käme alles aus dem Netz) in Dashboard,
        # Energiebericht und KI-Assistent. Ein Richtwert, keine echten Kosten — deshalb abschaltbar.
        # Ersetzt seit Dezember 2026 den Bericht-Chip „Kosten-Spalte“ (bericht_verbraucher_kosten),
        # dessen Wert _load_config() übernimmt.
        "show_verbraucher_kosten": True,
        # Abschnitte des Energieberichts (Karte „Energiebericht“ im Setup), je einer mit eigenem
        # Schalter und in der Reihenfolge von bericht_reihenfolge (siehe BERICHT_ABSCHNITTE). Kosten,
        # CO₂ und Verbraucheranteile hingen bis Dezember 2026 an den Kachel-Schaltern des Dashboards;
        # _load_config() übernimmt deren Wert, solange die eigenen Schlüssel fehlen.
        "bericht_reihenfolge": [],
        "bericht_kurzfazit": True,
        "bericht_kennzahlen": True,
        "bericht_speicher": True,
        "bericht_kosten": True,
        "bericht_co2": True,
        "bericht_erzeuger": True,
        "bericht_verbraucher": True,
        "bericht_monatsverlauf": True,
        # Unteroption: laufende Summe unter den Tagesbalken.
        "bericht_laufende_summe": True,
        "bericht_detail": True,
        "bericht_tageskalender": False,
        "bericht_rekordtage": True,
        "bericht_auffaelligkeiten": True,
        # Speicher ausführlich (Vollzyklen, Ladezustand im Monat, Tage voll/leer) statt der vier
        # Textzeilen — neu, deshalb per Default aus.
        "bericht_speicher_detail": False,
        # Vergleich der Kennzahlen im Monatsbericht: "vormonat" (bisher), "vorjahr" (gleicher Monat
        # im Vorjahr), "beide" oder "kein". Der Jahresbericht vergleicht mit dem Vorjahr, außer bei "kein".
        "bericht_vergleich": "vormonat",
        # Schwellenwert für die Verbraucher-Auffälligkeiten-Markierung (siehe
        # ANOMALIE_SCHWELLE_LABELS) — "50" (Default an, +50 %) statt "off",
        # analog zu den übrigen Kacheln, die ebenfalls per Default sichtbar
        # sind.
        "anomalie_schwelle": "50",
        # Schwellen der Kenntage im Reiter „Langzeit“ (siehe energie_langzeit.KENNTAGE_DEFAULTS). Nur geänderte Werte
        # stehen drin, ein fehlender Schlüssel heißt „Vorgabe“.
        "kenntage": {},
        # Im Reiter „Langzeit“ abgewählte Bereiche (siehe energie_langzeit.TABLE_BLOCKS und CARD_BLOCKS). Leer heißt: alles
        # sichtbar, auch für Configs aus älteren Versionen.
        "langzeit_ausblenden": [],
        "col_highlight": DEFAULT_COL_HIGHLIGHT,
    }


LADEBELEG_PREISREGELN = ("fixed", "grid", "none")
#: Bezeichnung des Monatsberichts je Verbraucher (Roadmap 1.95): „Laden“ für Wallbox und Auto, „Verbrauch“ für Heizung,
#: Warmwasser usw. Je Art ein fester Wortsatz statt freiem Text, damit alle Sprachen ihn übersetzen können.
LADEBELEG_ARTEN = ("laden", "verbrauch")
LADEBELEG_TEXTE = {
    "laden": {
        "bericht": N_("Ladebericht"), "titel": N_("Ladebericht — {name}, {period}"),
        "fuss": N_("Ladebericht {name} · {period}"), "link": N_("Ladebericht {name}"),
        "abschnitt": N_("Ladungen"), "empfaenger": N_("Geladen von"),
        "leer": N_("In diesem Monat wurde nicht geladen."), "summe": N_("Geladen {period}"),
    },
    "verbrauch": {
        "bericht": N_("Verbrauchsbericht"), "titel": N_("Verbrauchsbericht — {name}, {period}"),
        "fuss": N_("Verbrauchsbericht {name} · {period}"), "link": N_("Verbrauchsbericht {name}"),
        "abschnitt": N_("Tageswerte"), "empfaenger": N_("Bezogen von"),
        "leer": N_("In diesem Monat wurde nichts verbraucht."), "summe": N_("Verbraucht {period}"),
    },
}
BERICHT_VERGLEICHE = ("vormonat", "vorjahr", "beide", "kein")
# Abschnitte des Energieberichts in der Standard-Reihenfolge; Schalter je Abschnitt: bericht_<id>.
BERICHT_ABSCHNITTE = (
    "kurzfazit", "kennzahlen", "detail", "speicher", "kosten", "co2", "erzeuger", "verbraucher",
    "monatsverlauf", "tageskalender", "rekordtage", "auffaelligkeiten",
)


def _bericht_reihenfolge(stored) -> list[str]:
    """Gespeicherte Reihenfolge der Bericht-Abschnitte, bereinigt: Unbekanntes und Doppeltes fällt
    weg, fehlende (z. B. aus einer neueren Version hinzugekommene) Abschnitte kommen ans Ende."""
    seen: list[str] = []
    for key in stored if isinstance(stored, list) else []:
        if key in BERICHT_ABSCHNITTE and key not in seen:
            seen.append(key)
    return seen + [key for key in BERICHT_ABSCHNITTE if key not in seen]


def _bericht_setup_rows(config: dict) -> list[dict]:
    """Zeilen der Abschnittsliste im Setup (Karte „Energiebericht“), in der gespeicherten Reihenfolge."""
    co2 = config.get("co2") or {}
    has_co2 = bool(co2.get("faktor_netzbezug_entity") or co2.get("faktor_netzbezug_fixed") is not None)
    texts = {
        "kurzfazit": (tr("Kurzfazit"), tr("Eine Zeile mit Autarkie, Kosten-Saldo und CO₂-Bilanz über den Kennzahlen.")),
        "kennzahlen": (tr("Kennzahlen im Überblick"), tr("Kacheln für Erzeugung, Netzbezug, Verbrauch, Einspeisung, Autarkie und Eigenverbrauch.")),
        "detail": (tr("Erzeugung &amp; Verbrauch im Detail"), tr("Tagesbalken, im Jahresbericht Monatsbalken, mit Ø-Linien.")),
        "speicher": (tr("Speicher"), tr("Ladung, Entladung, Vollzyklen und Wirkungsgrad.")),
        "kosten": (tr("Kosten"), tr("Netzbezug, Grundpreis, Einspeisung und Saldo.")),
        "co2": (tr("CO₂-Bilanz"), tr("Ausstoß durch Netzbezug, vermiedenes CO₂ und Bilanz.")),
        "erzeuger": (tr("Erzeuger"), tr("Anteile je Erzeuger, mit Anlagenleistung auch kWh/kWp. Erscheint ab zwei Erzeugern.")),
        "verbraucher": (tr("Verbraucheranteile"), tr("kWh und Anteil je Verbraucher.")),
        "monatsverlauf": (tr("Monatsverlauf"), tr("Tabelle mit Erzeugung, Verbrauch, Netzbezug und Autarkie je Monat.")),
        "tageskalender": (tr("Tageskalender"), tr("Kalender des Monats, stärkster und schwächster Tag markiert.")),
        "rekordtage": (tr("Stärkster &amp; schwächster Tag"), tr("Die Tage mit dem höchsten und niedrigsten Wert je Kennzahl.")),
        "auffaelligkeiten": (tr("Auffälligkeiten"), tr("Verbraucher, die deutlich über ihrem Schnitt liegen.")),
    }
    badges = {"monatsverlauf": tr("nur Jahr"), "tageskalender": tr("nur Monat")}
    subs = {
        "detail": [("bericht_laufende_summe", tr("Laufende Summe (nur Monat)"))],
        "speicher": [("bericht_speicher_detail", tr("Ausführlich: Ladezustand je Tag"))],
    }
    rows = []
    for key in _bericht_reihenfolge(config.get("bericht_reihenfolge")):
        name, desc = texts[key]
        rows.append({
            "key": key, "name": name, "desc": desc, "badge": badges.get(key), "on": bool(config.get(f"bericht_{key}")),
            "note": tr("Erscheint erst mit einem CO₂-Faktor (Karte „CO₂“ weiter unten).") if key == "co2" and not has_co2 else None,
            "subs": [{"name": n, "label": label, "on": bool(config.get(n))} for n, label in subs.get(key, [])],
        })
    return rows


def _bericht_abschnitte(config: dict) -> list[str]:
    """Eingeschaltete Abschnitte in Bericht-Reihenfolge. Kosten und CO₂ direkt hintereinander werden
    zu einem Block mit zwei Karten nebeneinander („kosten_co2“), wie vor der Trennung."""
    active = [key for key in _bericht_reihenfolge(config.get("bericht_reihenfolge")) if config.get(f"bericht_{key}")]
    merged: list[str] = []
    for key in active:
        if merged and {merged[-1], key} == {"kosten", "co2"}:
            merged[-1] = "kosten_co2"
        else:
            merged.append(key)
    return merged


def _css_string(text: str) -> str:
    """Text als CSS-Zeichenkette in doppelten Anführungszeichen (für @page-Randboxen in einem
    <style>-Block): Backslash, Anführungszeichen, Zeilenumbruch und „<“ (kein </style>) escapen."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("<", "\\3C ")
    return f'"{escaped}"'


def print_page_css(footer_left: str) -> str:
    """@page-Regeln für die Druckblätter (Energiebericht, Ladebeleg): unten links ein Titel,
    unten rechts „Seite x von y“. Chrome/Edge ab 131 drucken diese Randboxen; Firefox und
    Safari ignorieren sie und drucken wie bisher.

    Oben bleibt der Rand leer, aber mit leeren Randboxen statt keinen: Chrome blendet seine
    eigene Kopfzeile (Datum, Seitentitel) je Seitenrand aus, sobald die Seite dort eigene
    Randboxen hat. Mit ``content:none`` auf Seite 1 druckte Chrome dort seine Kopfzeile; eine
    eigene Kopfzeile ab Seite 2 wiederholte nur die Fußzeile (Forum, Dezember 2026).

    Seitenzähler: die Übersetzung von „Seite {page} von {pages}“ wird an den Platzhaltern
    zerlegt, damit counter(page)/counter(pages) an der Stelle stehen, die die Sprache vorgibt."""
    page_text = tr("Seite {page} von {pages}", page="\x00", pages="\x01")
    parts = []
    for chunk in re.split("(\x00|\x01)", page_text):
        if chunk == "\x00":
            parts.append("counter(page)")
        elif chunk == "\x01":
            parts.append("counter(pages)")
        elif chunk:
            parts.append(_css_string(chunk))
    box = "font-family:'IBM Plex Mono',monospace;font-size:7.5pt;color:#677064;"
    return (
        "@page{size:A4;margin:14mm 12mm 16mm;"
        f"@bottom-left{{content:{_css_string(footer_left)};{box}}}"
        f"@bottom-right{{content:{' '.join(parts)};{box}}}"
        '@top-left{content:""}@top-center{content:""}@top-right{content:""}}'
    )


def _parse_ladebeleg(raw: str) -> dict | None:
    """Ladebericht-Angaben eines Verbrauchers aus dem Setup (ein JSON je Zeile, leer = kein Bericht;
    intern weiter „Ladebeleg“, damit gespeicherte Einstellungen gelten). Preisregel „fixed“ (fester
    Preis) braucht einen Preis ≥ 0 (Eingabe in Cent, gespeichert in Euro wie die übrigen Preise);
    „grid“ bewertet mit dem Netzbezugspreis der Kostenanalyse; „none“ zeigt nur die Energie."""
    if not raw or not raw.strip():
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    preisregel = data.get("preisregel") if data.get("preisregel") in LADEBELEG_PREISREGELN else "fixed"
    preis_ct = _parse_float(str(data.get("preis_ct") or ""))
    return {
        # Ohne Angabe „laden“: Berichte von vor 1.95 waren alle Ladeberichte und sollen es bleiben.
        "art": data.get("art") if data.get("art") in LADEBELEG_ARTEN else "laden",
        "abgabe": str(data.get("abgabe") or "").strip()[:60],
        "empfaenger": str(data.get("empfaenger") or "").strip()[:60],
        "preisregel": preisregel,
        "preis_fest": round(preis_ct / 100, 4) if preis_ct is not None and preis_ct >= 0 else None,
    }


def _ladebeleg_texts(row: dict) -> dict[str, str]:
    """Wortsatz (unübersetzte Schlüssel) zur Bezeichnung des Monatsberichts eines Verbrauchers, siehe LADEBELEG_TEXTE."""
    art = (row.get("ladebeleg") or {}).get("art")
    return LADEBELEG_TEXTE[art if art in LADEBELEG_ARTEN else "laden"]


def _load_config(index: Index) -> dict:
    raw = index.get_setting(SETTING_CONFIG, "")
    config = _empty_config()
    if not raw:
        return config
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return config
    if not isinstance(data, dict):
        return config
    stored_schema_version = data.get("schema_version", 0)
    if not isinstance(stored_schema_version, int) or stored_schema_version > CONFIG_SCHEMA_VERSION:
        # Von einer neueren Zeitarchiv-Version gespeichert (Downgrade-Fall) —
        # Felder/Formen können diesem Code unbekannt sein. Sicherer leerer
        # Stand statt zu raten oder an einer unerwarteten Form zu crashen;
        # da hier nicht zurückgespeichert wird, bleiben die eigentlichen,
        # neueren Daten in der DB unangetastet (siehe notices.py,
        # energiedashboard.config_from_newer_version).
        return config
    config.update({key: data[key] for key in config if key in data})
    # Migration: "speicher" war früher ein einzelnes Objekt (oder None), ist
    # jetzt eine Liste (mehrere Speicher gleichzeitig). Ältere gespeicherte
    # Configs bekommen ihren einen Speicher automatisch als Ein-Element-Liste
    # zurück statt ihn beim Laden zu verlieren.
    if isinstance(config.get("speicher"), dict):
        config["speicher"] = [config["speicher"]]
    elif config.get("speicher") is None:
        config["speicher"] = []
    # Migration (Dezember 2026): Kosten, CO₂ und Verbraucheranteile im Bericht folgten bisher den
    # Dashboard-Kacheln. Ohne eigenen Schalter bleibt es beim bisherigen Verhalten.
    for key, legacy in (
        ("bericht_kosten", "show_kostenanalyse"), ("bericht_co2", "show_kostenanalyse"),
        ("bericht_verbraucher", "show_verbraucheranteile"),
    ):
        if key not in data:
            config[key] = bool(config.get(legacy, True))
    if "show_verbraucher_kosten" not in data:
        config["show_verbraucher_kosten"] = bool(data.get("bericht_verbraucher_kosten", True))
    return config


def _save_config(index: Index, config: dict) -> None:
    index.set_setting(
        SETTING_CONFIG,
        json.dumps({**config, "schema_version": CONFIG_SCHEMA_VERSION}, ensure_ascii=False),
    )


def sync_hourly_rollup_flags(index: Index, role_entity_ids: list[str]) -> None:
    """Setzt/löscht entities.hourly_rollup passend zu den aktuell als
    Energiedashboard-Rolle zugeordneten Zähler-Entitäten (Netzbezug,
    Einspeisung, Erzeuger, Verbraucher, Speicher laden/entladen — siehe
    _config_entity_roles()). Nur Zähler sind betroffen: Standard/Schalter
    bekommen über FINE_LEVEL ohnehin bereits stündliche Rollups.

    Neu geflaggte Entitäten werden zusätzlich in eine Warteschlange
    eingereiht (process_pending_hourly_backfill holt sie im Wartungsplaner
    ab) — ohne das würden nur ab jetzt archivierte Monate die neue
    Stunden-Stufe bekommen, bereits archivierte Monate blieben ohne
    Wochentags-Auswertung. Wird eine Rolle wieder entfernt, bleibt bereits
    geschriebene Stunden-Rollup-Daten unangetastet liegen (kein Rückbau) —
    seltener Fall, der Speicherplatz-Nachteil ist vernachlässigbar."""
    role_counters = set()
    for entity_id in set(role_entity_ids):
        row = index.get_entity(entity_id)
        if row is not None and row["aggregation_type"] == "counter":
            role_counters.add(entity_id)

    currently_flagged = set(index.list_hourly_rollup_entity_ids())
    newly_flagged = role_counters - currently_flagged
    no_longer_role = currently_flagged - role_counters

    for entity_id in newly_flagged:
        index.set_entity_hourly_rollup(entity_id, True)
    for entity_id in no_longer_role:
        index.set_entity_hourly_rollup(entity_id, False)

    if newly_flagged:
        try:
            pending = set(json.loads(index.get_setting(SETTING_HOURLY_BACKFILL_PENDING, "[]")))
        except (TypeError, ValueError):
            pending = set()
        pending |= newly_flagged
        index.set_setting(SETTING_HOURLY_BACKFILL_PENDING, json.dumps(sorted(pending)))


def sync_hourly_rollup_flags_for_current_config(service: "EnergieDashboardService") -> None:
    """Öffentlicher Wrapper für main.py (Startup-Hook): synchronisiert
    entities.hourly_rollup für die AKTUELL gespeicherte Konfiguration einmalig
    beim Serverstart — sonst müsste jede Installation, deren Konfiguration
    bereits vor Einführung dieses Features gespeichert wurde, das
    Setup-Formular einmal manuell erneut speichern, damit der rückwirkende
    Backfill für ihre bestehenden Rollen überhaupt startet (siehe
    sync_hourly_rollup_flags(), sonst nur bei jedem Speichern aufgerufen)."""
    index = service.deps.index
    config = _load_config(index)
    if not _is_configured(config):
        return
    sync_hourly_rollup_flags(index, [eid for eid, _ in service._config_entity_roles(config)])


def process_pending_hourly_backfill(data_dir: Path, index: Index, tz: ZoneInfo, coordinator) -> None:
    """Baut für höchstens EINE wartende Entität (siehe sync_hourly_rollup_flags())
    die Stunden-Rollup-Stufe rückwirkend aus den bereits archivierten Monaten
    auf — je Wartungslauf (main.py, alle 30s) bewusst nur eine, damit ein
    einzelner Tick auch bei einer Entität mit langer Historie nicht spürbar
    blockiert; die Warteschlange leert sich über mehrere Läufe von selbst."""
    try:
        pending = json.loads(index.get_setting(SETTING_HOURLY_BACKFILL_PENDING, "[]"))
    except (TypeError, ValueError):
        pending = []
    if not isinstance(pending, list) or not pending:
        return
    entity_id, *remaining = pending
    index.set_setting(SETTING_HOURLY_BACKFILL_PENDING, json.dumps(remaining))
    with coordinator.entity(entity_id):
        entity = index.get_entity(entity_id)
        if entity is None or not entity["hourly_rollup"]:
            return  # Rolle wurde zwischenzeitlich wieder entfernt
        # Erst hier, nicht schon vor dem Entnehmen aus der Warteschlange: Sonst
        # zeigte die Kopfleiste bei jedem 30s-Takt kurz einen Vorgang an, auch
        # wenn nichts zu tun war oder die Rolle inzwischen wieder weg ist.
        with _backfill_progress.track():
            _backfill_progress.set_phase(tr("Stunden-Rollup wird nachgebaut"))
            _backfill_progress.set_detail(entity_id)
            rollup_mod.rebuild_entity_rollups(data_dir, entity_id, "counter", tz, hourly_rollup=True, index=index)


def refresh_heatmap_weekday_cache_if_stale(service: "EnergieDashboardService") -> None:
    """Berechnet das wochentagsweise gruppierte Tageslastprofil (Monat/Jahr,
    jeweils offset=0 — der einzige Stand, den der Wartungsplaner vorhält)
    höchstens einmal täglich im Hintergrund vor (compute_heatmap_weekday()),
    damit eine Jahresansicht nicht bei jedem Seitenaufruf über alle
    Rollen-Entitäten neu rechnet. Wird beim Speichern der Konfiguration
    invalidiert (siehe die Setup-Save-Route), damit eine geänderte
    Rollenzuordnung nicht bis zu 24h lang eine veraltete Ansicht zeigt."""
    index = service.deps.index
    config = _load_config(index)
    if not _is_configured(config):
        return
    for range_key in ("month", "year"):
        if not index.is_heatmap_weekday_stale(range_key):
            continue
        grid = service.compute_heatmap_weekday(config, range_key, 0)
        index.set_heatmap_weekday_snapshot(range_key, grid)


def configured_entity_ids(config: dict) -> set[str]:
    """Alle Entitäten, die schon eine Rolle im Energiedashboard haben (Netz, Erzeuger, Speicher, Verbraucher)."""
    used = {*grid_meters(config, "netzbezug"), *grid_meters(config, "einspeisung")}
    used |= {row.get("entity_id") for row in (config.get("erzeuger") or []) + (config.get("verbraucher") or [])}
    for storage in config.get("speicher") or []:
        used |= {storage.get(key) for key in ("laden_entity_id", "entladen_entity_id", "soc_entity_id", "capacity_entity_id")}
    return {entity_id for entity_id in used if entity_id}


def active_role_config(index: Index) -> dict | None:
    """Rollenbelegung oder ``None``, wenn das Energiedashboard ausgeschaltet ist (der Auswahl-Assistent bietet dann
    keine Rollen an)."""
    return _load_config(index) if _is_enabled(index) else None


#: Ziele der Zuordnung aus dem Auswahl-Assistenten (ROADMAP 1.54): Felder mit einer Entität, Listen mit neuen Zeilen.
ASSIGN_FIELDS = ("netzbezug", "einspeisung")
ASSIGN_LISTS = ("erzeuger", "speicher", "verbraucher")
MAX_ASSIGN = 40


def apply_assignments(config: dict, values: list[str], options: dict[str, dict]) -> tuple[dict, int]:
    """Kopie der Konfiguration mit den Zuordnungen „Ziel:Entität“ aus dem Auswahl-Assistenten.

    Es wird nichts gespeichert: die Einrichtung zeigt das Ergebnis zum Prüfen, gespeichert wird dort. Ein leeres
    Netzfeld wird gesetzt, zu einem belegten kommt der Zähler dazu; Listen werden nur angehängt; eine Entität, die schon eine Rolle hat, wird übersprungen.
    Zählerrollen verlangen einen archivierten Zähler (``aggregation_type`` „counter“), ein Speicher (``ziel:entladen,laden``)
    mindestens eine Seite. Ungültiges fällt still weg. Rückgabe: Konfiguration und Zahl der angewendeten Zuordnungen."""
    merged = {**config, "erzeuger": [dict(r) for r in config.get("erzeuger") or []],
              "speicher": [dict(r) for r in config.get("speicher") or []],
              "verbraucher": [dict(r) for r in config.get("verbraucher") or []],
              "netzbezug_weitere": [dict(r) for r in config.get("netzbezug_weitere") or []],
              "einspeisung_weitere": [dict(r) for r in config.get("einspeisung_weitere") or []]}
    used = configured_entity_ids(merged)

    def usable(entity_id: str) -> bool:
        option = options.get(entity_id)
        return bool(entity_id) and option is not None and option["aggregation_type"] == "counter" and entity_id not in used

    applied = 0
    for value in values[:MAX_ASSIGN]:
        target, _sep, rest = value.partition(":")
        if target in ASSIGN_FIELDS:
            if usable(rest):
                if merged.get(target):
                    merged[f"{target}_weitere"].append({"entity_id": rest})
                else:
                    merged[target] = rest
                used.add(rest)
                applied += 1
        elif target in ("erzeuger", "verbraucher"):
            if usable(rest):
                row = {"entity_id": rest, "name": options[rest]["label"]}
                merged[target].append({**row, "kwp": None} if target == "erzeuger" else {**row, "gruppe": "", "parent": ""})
                used.add(rest)
                applied += 1
        elif target == "speicher":
            out_id, _comma, in_id = rest.partition(",")
            ids = [eid for eid in (out_id, in_id) if usable(eid)]
            if ids and (out_id != in_id):
                merged["speicher"].append({
                    "name": options[ids[0]]["label"], "entladen_entity_id": out_id if out_id in ids else "",
                    "laden_entity_id": in_id if in_id in ids else "", "soc_entity_id": "", "capacity_kwh": None,
                    "capacity_entity_id": "",
                })
                used.update(ids)
                applied += 1
    return merged, applied


def _is_enabled(index: Index) -> bool:
    return index.get_setting(SETTING_ENABLED, "0") == "1"


def _check_cascade(rows: list[dict]) -> None:
    """Ablehnen, was die Oberfläche gar nicht anbietet: Zeiger auf sich selbst, auf einen
    unbekannten Verbraucher oder auf ein Gerät, das selbst hinter einem Zwischenzähler hängt."""
    ids = {row["entity_id"] for row in rows}
    parent_of = {row["entity_id"]: row["parent"] for row in rows if row.get("parent")}
    for entity_id, parent in parent_of.items():
        if parent == entity_id:
            raise HTTPException(status_code=422, detail=tr("Ein Verbraucher kann nicht hinter sich selbst hängen."))
        if parent not in ids:
            raise HTTPException(status_code=422, detail=tr("Der Zwischenzähler „{name}“ ist kein Verbraucher in dieser Liste.", name=parent))
        if parent in parent_of:
            raise HTTPException(
                status_code=422,
                detail=tr("„{name}“ hängt selbst hinter einem Zwischenzähler und kann keiner sein. Es ist nur eine Ebene möglich.", name=parent),
            )


def cascade_structure(rows: list[dict]) -> tuple[dict[str, list[dict]], set[str]]:
    """Zwischenzähler-Kaskade der Verbraucher: (Kinder je Zwischenzähler, Entity-IDs der Kinder).

    Ein Verbraucher kann über ``parent`` (Entity-ID eines anderen Verbrauchers) hinter einem
    Zwischenzähler hängen. Es gilt genau EINE Ebene: Ein Verbraucher, der selbst Kinder hat,
    gilt nie als Kind. Ein unbekannter Zeiger oder einer auf sich selbst wird ignoriert, der
    Verbraucher bleibt dann eigenständig. Die Reihenfolge der Kinder ist die der Konfiguration."""
    ids = {row["entity_id"] for row in rows if row.get("entity_id")}
    parent_of: dict[str, str] = {}
    for row in rows:
        entity_id = row.get("entity_id")
        parent = (row.get("parent") or "").strip()
        if entity_id and parent and parent != entity_id and parent in ids:
            parent_of[entity_id] = parent
    parents = set(parent_of.values())
    child_ids = {entity_id for entity_id in parent_of if entity_id not in parents}
    children: dict[str, list[dict]] = {}
    for row in rows:
        entity_id = row.get("entity_id")
        if entity_id in child_ids:
            children.setdefault(parent_of[entity_id], []).append(row)
    return children, child_ids


def _is_configured(config: dict) -> bool:
    return bool(config.get("netzbezug"))


def entity_has_energiedashboard_role(index: Index, entity_id: str) -> bool:
    """Ob entity_id irgendeiner Energiedashboard-Rolle zugeordnet ist — für
    main.py: der statische "zurück zum Energiedashboard"-Link auf der
    Entitäts-Detailseite wird nur gezeigt, wenn der Rücksprung dorthin
    überhaupt sinnvoll ist. Bewusst NICHT referrer-basiert (siehe
    dynamic-back-link.js) — unter Home-Assistant-Ingress fehlt
    document.referrer beim Sprung aus der Sidebar-Kachel zuverlässig (vermutlich
    Referrer-Policy/Ingress-Iframe-bedingt), ein rein clientseitiger Link wäre
    dort also unzuverlässig. Leichtgewichtiger Mitgliedschafts-Check statt der
    vollen _config_entity_roles()-Liste (die u. a. Anzeigenamen auflöst, hier
    unnötig)."""
    config = _load_config(index)
    if entity_id in grid_meters(config, "netzbezug") + grid_meters(config, "einspeisung"):
        return True
    if any(erz.get("entity_id") == entity_id for erz in config.get("erzeuger") or []):
        return True
    if any(v.get("entity_id") == entity_id for v in config.get("verbraucher") or []):
        return True
    return any(
        entity_id in (sp.get("laden_entity_id"), sp.get("entladen_entity_id"))
        for sp in config.get("speicher") or []
    )


def is_energiedashboard_configured(index: Index) -> bool:
    """Öffentlicher Zugriff für main.py (Dashboards-Übersicht: Status-Text der
    festen Energiedashboard-Kachel), ohne die interne Config-Struktur nach
    main.py durchsickern zu lassen."""
    return _is_configured(_load_config(index))


def energiedashboard_role_count(index: Index) -> int:
    """Anzahl zugeordneter Rollen für die Status-Zeile der festen Kachel auf
    /dashboards — dasselbe Prinzip wie "N Kacheln" bei echten Dashboards,
    nur für Rollen statt Kacheln. Netzbezug/Einspeisung zählen je 1 (auch mit mehreren Zählern),
    Erzeuger/Verbraucher je Eintrag, Speicher als Ganzes 1 (nicht pro Feld)."""
    config = _load_config(index)
    count = 0
    if config.get("netzbezug"):
        count += 1
    if config.get("einspeisung"):
        count += 1
    count += len(config.get("erzeuger") or [])
    if config.get("speicher"):
        count += 1
    count += len(config.get("verbraucher") or [])
    return count


def _parse_float(text: str) -> float | None:
    text = (text or "").strip().replace(",", ".")
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    # "nan"/"inf" sind für Python gültige Zahlen, für Preise und Kapazitäten aber nicht: gespeichert machten sie die
    # Kosten zu NaN und den Kapazitätsschnitt zu None (Code-Review D-M14).
    return value if math.isfinite(value) else None


@dataclass(frozen=True)
class EnergieDashboardDependencies:
    data_dir: Path
    index: Index
    tz: ZoneInfo
    templates: Jinja2Templates
    app_root_context: Callable[[Request], dict]


class EnergieDashboardService:
    def __init__(self, deps: EnergieDashboardDependencies) -> None:
        self.deps = deps
        self.langzeit = energie_langzeit.EnergieLangzeitService(
            deps.data_dir, deps.index, deps.tz, entity_series=self._entity_series,
            radiation_entity=lambda: wetter_routes.radiation_entity(deps.index),
            storage_capacity=self._storage_capacity,
            sun_days=self._wetter_sun_days,
            temperature_entity=lambda: wetter_routes.temperature_entity(deps.index),
        )

    #: Der Wetter-Dienst entsteht in main.py nach diesem Dienst und wird dort nachgereicht (wie ``_background.energiedashboard_service``).
    wetter: wetter_routes.WetterService | None = None

    def _wetter_sun_days(self, now: datetime) -> list[dict] | None:
        """Sonnentage des Wetterdashboards für „Ertrag und Wetter“ (Reiter „Langzeit“); None ohne Wetterdienst oder Helligkeit."""
        return self.wetter.archive_sun_days(now) if self.wetter is not None else None

    def _storage_capacity(self, config: dict) -> float | None:
        """Summe der Kapazität aller Speicher mit Entlade-Entität in kWh (für die Kenntage im Reiter „Langzeit“); None, wenn sie
        nicht bei jedem dieser Speicher bekannt ist, denn eine halbe Summe ergäbe falsche Prozentwerte."""
        now = datetime.now(self.deps.tz)
        read_cache = query_mod.QueryReadCache()
        total = 0.0
        speicher = [sp for sp in config.get("speicher") or [] if sp.get("entladen_entity_id")]
        for sp in speicher:
            capacity = self._resolve_speicher_capacity(sp, now, read_cache)
            if not capacity or capacity <= 0:
                return None
            total += float(capacity)
        return total or None

    def _entity_options(self) -> list[dict]:
        # "unit"/"aggregation_type" zusätzlich zu den bisherigen Feldern — die
        # Rollen-Kacheln-Popups filtern die Auswahl damit clientseitig auf
        # plausible Kandidaten je Rolle (siehe entityPicker in
        # entity-picker.js): "unit" für z. B. nur kWh bei Netzbezug/nur % bei
        # Speicher-Ladezustand, "aggregation_type" zusätzlich, um "switch"
        # (An/Aus-Schalter, hat nie eine erfasste Einheit) generell und
        # "standard"-Gauges bei den echten Zähler-Rollen (Netzbezug/
        # Einspeisung/Erzeuger/Speicher-Ladung&Entladung/Verbraucher)
        # auszuschließen.
        return [
            {
                "entity_id": row["entity_id"],
                "label": entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"]),
                "ha_name": row["friendly_name"] or row["entity_id"],
                "is_custom": bool(row["custom_name"]),
                "unit": row["unit"],
                "aggregation_type": row["aggregation_type"],
                # Für die Speicher-Kapazitäts-Kachel (siehe capacityLabel() im
                # Setup-Formular): zeigt dort den letzten bekannten Messwert
                # in kWh an, egal ob die Kapazität über eine Entität oder
                # einen festen Wert kommt — ohne last_value bliebe bei
                # Entitäts-Zuordnung nur der Entitätsname sichtbar, keine
                # Zahl. Bewusst last_value (billig, schon geladen) statt
                # einer echten Boundary-Value-Abfrage wie im Datenendpunkt
                # (_resolve_speicher_capacity) — für eine Vorschau im
                # Einrichtungsformular reicht der letzte bekannte Stand.
                "last_value": row["last_value"],
            }
            for row in self.deps.index.list_entities()
        ]

    def _entity_series(
        self, entity_id: str, range_key: str, offset: int, now: datetime,
        read_cache: query_mod.QueryReadCache, continuous: bool = False, refine: bool = True,
    ) -> tuple[dict[float, float], bool]:
        """(Bucket-Zeitstempel -> Perioden-Delta-Wert, veraltet?) für eine
        Rolle. Fehlende/nie archivierte Entitäten liefern ({}, True) statt
        eines Fehlers — das Dashboard degradiert (fehlende Knoten/Warnung),
        statt kaputtzugehen. Die Buckets selbst kommen 1:1 aus query_series()
        (dieselbe Zähler-Delta-Logik wie die Summe, siehe Modul-Docstring) —
        die Summe der Bucket-Werte ergibt denselben Perioden-Wert wie
        _table_aggregates()["auto"], nur mit Verlauf für die Sparkline.

        continuous: identisch zum gleichnamigen Parameter in query_series()/
        _window() — ein rollierendes Fenster fester Länge, das genau bei
        `now` (verschoben um `offset` ganze Fensterlängen) endet, statt an
        der Kalendergrenze. Nur für den Perioden-Vergleich genutzt (siehe
        compute_flow/energiedashboard_data): ein rollierendes Fenster ist
        IMMER vollständig (keine "bisher gelaufene Periode"-Problematik wie
        bei der kalendarischen Ansicht), der Vergleich bleibt dadurch auch
        z. B. am 1. eines Monats aussagekräftig."""
        if not entity_id:
            return {}, False
        # Innerhalb EINES Requests fragen mehrere Bausteine dieselbe Kombination
        # aus (Entität, Zeitraum, Offset) an — der Wirkungsgrad-Trend und
        # _monthly_sum_by_year() etwa beide die Lade-/Entlade-Zähler über
        # dieselben Jahres-Offsets. Gemessen waren so 23 von 76 Aufrufen pro
        # compute_flow() reine Wiederholungen. read_cache allein half dagegen
        # nicht: der cached nur die geparsten Hot-Buffer-Zeilen, die Rollup-
        # Aggregation darüber lief trotzdem jedes Mal neu. Das Ergebnis ist für
        # die Dauer des Requests unveränderlich (dieselbe Begründung wie beim
        # Hot-Row-Cache), und keine Aufrufstelle verändert die zurückgegebene
        # Serie — sonst wäre eine geteilte Referenz nicht zulässig.
        memo_key = ("edash_entity_series", entity_id, range_key, offset, continuous, refine)
        cached = read_cache.memo.get(memo_key)
        if cached is not None:
            return cached
        entity = self.deps.index.get_entity(entity_id)
        # Wh/MWh-Zähler werden hier nach kWh umgerechnet; alles andere (kWh, %, Preise) bleibt unverändert.
        scale = energy_unit_scale(entity["unit"]) if entity is not None else 1.0
        result = query_mod.query_series(
            self.deps.data_dir, self.deps.index, entity_id, range_key,
            self.deps.tz, now, offset=offset, read_cache=read_cache, continuous=continuous,
        )
        series = {p["ts"]: (p["value"] or 0.0) * scale for p in result["points"]}
        finer_range = _FINER_RANGE.get(range_key)
        if refine and not continuous and offset == 0 and finer_range and series:
            # Letzten (noch laufenden) Bucket durch die feinere Aufschlüsselung
            # desselben Zeitraums ersetzen (siehe _FINER_RANGE oben).
            finer_result = query_mod.query_series(
                self.deps.data_dir, self.deps.index, entity_id, finer_range,
                self.deps.tz, now, offset=0, read_cache=read_cache,
            )
            # Nur ersetzen, was die feinere Abfrage auch abdeckt. Ein Wert, der sich nur
            # selten ändert (Tarif-Helfer), hat im Monat nur den Randpunkt am Fensteranfang;
            # ihn zu löschen ließe den Preis erst ab heute gelten, und der ganze Rest des
            # Monats stünde ohne Preis da.
            if max(series) >= finer_result["window_start"]:
                del series[max(series)]
            for point in finer_result["points"]:
                series[point["ts"]] = (point["value"] or 0.0) * scale
        stale = True
        if entity is not None and entity["last_ts"]:
            stale = (now.timestamp() - entity["last_ts"]) > STALE_SECONDS
        # Als „historisch“ markierte Entitäten liefern bewusst nie mehr neue Werte.
        if entity is not None and entity["historic"]:
            stale = False
        read_cache.memo[memo_key] = (series, stale)
        return series, stale

    def _entity_hourly_series(
        self, entity_id: str, window_start: datetime, window_end: datetime, now: datetime,
        read_cache: query_mod.QueryReadCache,
    ) -> tuple[dict[float, float], bool]:
        """Wie _entity_series, aber in Stunden-Buckets über ein beliebiges Fenster (Woche mit Auflösung „Stunde“).
        Zähler als Stunden-Delta, Messwerte (Ladestand, Preise) als Stundenmittel, beides aus
        query_hourly_counter_series (Stunden-Rollup für abgeschlossene Monate, Hot Buffer für den laufenden).
        Die Stunden-Rollup-Stufe pflegt sync_hourly_rollup_flags für alle Rollen; andere Entitäten
        liefern für abgeschlossene Monate nichts. Der Veraltet-Status kommt unverändert aus _entity_series."""
        if not entity_id:
            return {}, False
        memo_key = ("edash_entity_hourly", entity_id, window_start.timestamp(), window_end.timestamp())
        cached = read_cache.memo.get(memo_key)
        if cached is not None:
            return cached
        entity = self.deps.index.get_entity(entity_id)
        if entity is None:
            return {}, True
        aggregation_type = entity["aggregation_type"]
        if aggregation_type not in ("counter", "standard"):
            return {}, False
        scale = energy_unit_scale(entity["unit"]) if aggregation_type == "counter" else 1.0
        raw = query_mod.query_hourly_counter_series(
            self.deps.data_dir, self.deps.index, entity_id, window_start, window_end, self.deps.tz,
            now.astimezone(self.deps.tz), read_cache, aggregation_type=aggregation_type,
        )
        series = {ts: value * scale for ts, value in raw.items() if window_start.timestamp() <= ts < window_end.timestamp()}
        stale = True
        if entity["last_ts"]:
            stale = (now.timestamp() - entity["last_ts"]) > STALE_SECONDS
        if entity["historic"]:
            stale = False
        read_cache.memo[memo_key] = (series, stale)
        return series, stale

    @staticmethod
    def _series_total(series: dict[float, float]) -> float:
        return round(sum(series.values()), 3)

    def _resolve_speicher_capacity(self, sp: dict, now: datetime, read_cache: dict) -> float | None:
        """Kapazität in kWh für einen Speicher — Entität hat Vorrang vor dem
        festen Wert (dieselbe Vorrang-Logik wie bei Kosten/CO2). Kapazitäts-
        Sensoren (Batterie-/BMS-Integrationen) melden häufig Wh statt kWh —
        bei erkannter Wh-Einheit automatisch durch 1000 geteilt, damit
        Anzeige und Gewichtung überall konsistent kWh verwenden, ohne dass
        Nutzer selbst umrechnen müssen. Wie beim SOC-Jetzt-Wert liest
        _boundary_value() den tatsächlich letzten Rohwert (kein Live-State,
        aber dieselbe "aktueller Wert, keine Historie nötig"-Logik wie bei
        der PV-Prognose)."""
        entity_id = sp.get("capacity_entity_id")
        if entity_id:
            raw_value = query_mod._boundary_value(  # noqa: SLF001 — siehe Modul-Docstring
                self.deps.data_dir, entity_id, now.timestamp() + 1, self.deps.tz, read_cache, index=self.deps.index,
            )
            if raw_value is not None:
                entity = self.deps.index.get_entity(entity_id)
                if entity and entity["unit"] == "Wh":
                    raw_value = raw_value / 1000.0
                return round(raw_value, 3)
        return sp.get("capacity_kwh")

    @staticmethod
    def _capacity_weighted_avg(pairs: list[tuple[float, float]]) -> float | None:
        """Kapazitätsgewichteter Schnitt über mehrere Speicher (z. B. SOC %) —
        ein einfacher Durchschnitt würde "ein Speicher leer, einer voll"
        fälschlich als "50 %" ausweisen, obwohl der tatsächliche
        Gesamtfüllstand von den jeweiligen Kapazitäten abhängt. Ein Speicher
        ohne hinterlegte Kapazität geht mit Gewicht 1 ein — schlechtere
        Näherung als eine echte Kapazitätsangabe, aber besser, als ihn ganz
        aus dem Schnitt herauszulassen."""
        total_weight = sum(w for _, w in pairs)
        if total_weight <= 0:
            return None
        return sum(v * w for v, w in pairs) / total_weight

    def _monthly_sum_by_year(
        self, entity_ids: list[str], now: datetime, read_cache: query_mod.QueryReadCache,
    ) -> dict[float, float]:
        """Summierte Monats-Buckets (über ggf. mehrere Entitäten, z. B. alle
        Erzeuger zusammen) für die letzten 3 Kalenderjahre — Baustein für die
        Trend-Popups (Autarkie/Eigenverbrauch/Wirkungsgrad). "year" liefert
        Monats-Buckets, aber jeweils nur für EIN Kalenderjahr, daher über
        mehrere offsets hinweg zusammengeführt. 3 Jahre ist derselbe
        Kompromiss wie beim Wirkungsgrad-Trend: genug für eine erkennbare
        Kurve, ohne beliebig viele Einzel-Abfragen zu brauchen."""
        merged: dict[float, float] = {}
        for year_offset in range(0, -3, -1):
            for entity_id in entity_ids:
                if not entity_id:
                    continue
                # refine=False: die Monatsverfeinerung (Tages-Buckets im laufenden Monat) ist
                # nur für Sparklines gedacht. Hier würden die Tages-Zeitstempel den
                # Monats-Slot des laufenden Monats überschreiben (letzter Tag gewinnt)
                # und bei Mittelwerten (SOC) falsch aufsummiert.
                series, _ = self._entity_series(
                    entity_id, "year", year_offset, now, read_cache, refine=False,
                )
                for ts, value in series.items():
                    merged[ts] = merged.get(ts, 0.0) + value
        return merged

    @staticmethod
    def _series_merge(*series: dict[float, float], factors: list[float] | None = None) -> dict[float, float]:
        """Bucket-weise Summe (optional mit Vorzeichen/Faktor je Serie, für
        z. B. 'Ladung minus Entladung') über mehrere gleich getaktete
        Serien — alle Rollen laufen über denselben range_key/offset/now, ihre
        Bucket-Zeitstempel sind daher deckungsgleich."""
        factors = factors or [1.0] * len(series)
        merged: dict[float, float] = {}
        for one_series, factor in zip(series, factors):
            for ts, value in one_series.items():
                merged[ts] = merged.get(ts, 0.0) + factor * value
        return merged

    def _detail_bucket_series(
        self, config: dict, range_key: str, offset: int, now: datetime,
        read_cache: query_mod.QueryReadCache, continuous: bool = False,
    ) -> dict[str, dict[float, float]]:
        """Feinstufige Bucket-Serien (Tag bei 'month', Monat bei 'year') für
        Erzeugung/Netzbezug/Einspeisung/Verbrauch/Eigenverbrauch/
        Eigenversorgung EINER Periode — Grundlage für die Detail-Charts und
        die Stärkster/schwächster-Tag-Tabelle im Energiebericht.

        Eigene _entity_series()-Aufrufe statt Zugriff auf compute_flow()-
        interne Variablen (die dort lokal bleiben und nicht zurückgegeben
        werden) — kostet nichts extra: jeder Aufruf hier für eine
        (entity_id, range_key, offset, continuous)-Kombination, die
        compute_flow() im selben Request bereits für 'current' geladen hat,
        trifft denselben read_cache-Memo (siehe _entity_series-Docstring).

        Verbrauch wird NICHT über die Verbraucher-Gruppen aufgebaut (der
        aufwendigste, fehleranfälligste Teil von compute_flow()), sondern
        über dieselbe Bilanz-Identität wie in _monatsverlauf_for_year():
        bus_in (Netzbezug+Erzeugung+Speicherentladung) minus Einspeisung
        minus Speicherladung. Eigenverbrauch/Eigenversorgung sind dieselbe
        physikalische Größe (selbst genutzter PV-Strom) von zwei Seiten
        betrachtet, aber NICHT identisch, sobald ein Speicher mitspielt —
        Eigenversorgung = Verbrauch-Netzbezug enthält zusätzlich die
        Netto-Speicherentladung, Eigenverbrauch = Erzeugung-Einspeisung
        nicht. Beide unabhängig auf 0 gekappt (Messungenauigkeiten können
        sie sonst leicht negativ werden lassen), wie pv_eigenverbrauch_series
        in compute_flow() es bereits für die eine Seite tut.

        continuous muss für die Vorperiode (offset-1) DIESELBE Regel
        befolgen wie compute_period_comparison() für die aktuelle Periode
        (True nur bei offset==0, sonst False) — sonst widerspricht ein
        Chart, der diese Funktion für die Vorperiode aufruft, der
        "vs. Vormonat/Vorjahr"-Prozentzahl der KPI-Kachel auf derselben
        Seite. Aufrufstellen reichen das explizit durch, statt es hier
        selbst aus offset abzuleiten (siehe _report_detail_charts)."""
        def series(entity_id: str | None) -> dict[float, float]:
            if not entity_id:
                return {}
            # refine=False: die Verfeinerung des laufenden Buckets (heute in Stunden, laufender
            # Monat in Tagen) ist nur für Sparklines gedacht. Hier würden Stunden von heute als
            # eigene „Tage“ in Rekord-/Durchschnittswerte eingehen (Code-Review D-M1) und der
            # laufende Monat im Jahresdiagramm in mehrere Gruppen zerfallen.
            return self._entity_series(
                entity_id, range_key, offset, now, read_cache, continuous=continuous, refine=False,
            )[0]

        netzbezug_series = self._series_merge(*[series(eid) for eid in grid_meters(config, "netzbezug")])
        erzeuger_ids = [e.get("entity_id") for e in (config.get("erzeuger") or []) if e.get("entity_id")]
        erzeugung_series = self._series_merge(*[series(eid) for eid in erzeuger_ids]) if erzeuger_ids else {}
        einspeisung_series = self._series_merge(*[series(eid) for eid in grid_meters(config, "einspeisung")])

        speicher_list = config.get("speicher") or []
        laden_ids = [sp.get("laden_entity_id") for sp in speicher_list if sp.get("laden_entity_id")]
        entladen_ids = [sp.get("entladen_entity_id") for sp in speicher_list if sp.get("entladen_entity_id")]
        speicher_laden_series = self._series_merge(*[series(eid) for eid in laden_ids]) if laden_ids else {}
        speicher_entladen_series = self._series_merge(*[series(eid) for eid in entladen_ids]) if entladen_ids else {}

        bus_in_series = self._series_merge(netzbezug_series, erzeugung_series, speicher_entladen_series)
        verbrauch_series = self._series_merge(
            bus_in_series, einspeisung_series, speicher_laden_series, factors=[1.0, -1.0, -1.0],
        )
        eigenverbrauch_series = {
            ts: max(v, 0.0)
            for ts, v in self._series_merge(erzeugung_series, einspeisung_series, factors=[1.0, -1.0]).items()
        }
        eigenversorgung_series = {
            ts: max(v, 0.0)
            for ts, v in self._series_merge(verbrauch_series, netzbezug_series, factors=[1.0, -1.0]).items()
        }
        return {
            "erzeugung": erzeugung_series,
            "netzbezug": netzbezug_series,
            "einspeisung": einspeisung_series,
            "verbrauch": verbrauch_series,
            "eigenverbrauch": eigenverbrauch_series,
            "eigenversorgung": eigenversorgung_series,
        }

    def _month_scope_groups(
        self, series_by_role: dict[str, dict[float, float]], window_start: datetime, tz: ZoneInfo,
    ) -> list[dict]:
        """Eine Gruppe je Kalendertag des Monats (Rainer, Dezember 2026: fünf Wochenpaare
        zeigten den Verlauf schlechter als schmale Tagesbalken). Tage ohne Bucket zählen
        0; label ist nur an _DAY_LABELS_SHOWN und am Monatsletzten gesetzt."""
        days_in_month = calendar.monthrange(window_start.year, window_start.month)[1]
        groups: list[dict] = [
            {"label": str(day) if day in _DAY_LABELS_SHOWN or day == days_in_month else "", "day": day}
            for day in range(1, days_in_month + 1)
        ]
        for role, series in series_by_role.items():
            for group in groups:
                group[role] = 0.0
            for ts, value in series.items():
                local = datetime.fromtimestamp(ts, tz)
                if (local.year, local.month) == (window_start.year, window_start.month):
                    groups[local.day - 1][role] += value
        return groups

    @staticmethod
    def _year_scope_groups(series_by_role: dict[str, dict[float, float]], tz: ZoneInfo) -> list[dict]:
        """Die Monats-Buckets aus _detail_bucket_series() sind bei range='year'
        bereits in der richtigen Granularität — hier nur noch nach Monat
        sortiert und mit Label versehen, keine echte Umgruppierung."""
        all_ts = sorted({ts for series in series_by_role.values() for ts in series})
        groups: list[dict] = []
        for ts in all_ts:
            local = datetime.fromtimestamp(ts, tz)
            group: dict = {
                "label": tr(_MONTH_NAMES_DE[local.month - 1])[:3],
                "day_count": calendar.monthrange(local.year, local.month)[1],
            }
            for role, series in series_by_role.items():
                group[role] = series.get(ts, 0.0)
            groups.append(group)
        return groups

    @staticmethod
    def _bar_chart_geometry(
        current_groups: list[dict], previous_groups: list[dict] | None,
        comp_a: str, comp_b: str, current_avg: float, previous_avg: float | None,
    ) -> dict:
        """Fertige SVG-Balken-Geometrie in der festen _CHART_VB_W×_CHART_VB_H-
        viewBox: je Periode ein gestapelter Balken aus comp_a und comp_b
        (backing_* = deren Summe, nur noch als Geometrie-Wert, nicht mehr
        gezeichnet), je Periode eine gestrichelte Ø-Linie und dazu die
        Teilstriche der kWh-Achse (ticks).
        current_avg/previous_avg werden vom Aufrufer übergeben statt hier
        berechnet — die Normalisierung unterscheidet sich je Zeitraum
        (Monat: Ø je Tag; Jahr: einfacher Schnitt über die vorhandenen
        Monate), das ist reine Aufrufer-Logik, keine Geometrie.
        previous_groups=None (Monatsbericht): ein Balken je Gruppe, die Vorperiode
        erscheint nur als Ø-Linie; previous_avg=None lässt auch die weg."""
        usable_h = _CHART_BASELINE_Y - _CHART_TOP_PAD
        all_totals = [g[comp_a] + g[comp_b] for g in current_groups + (previous_groups or [])]
        if previous_avg is not None:
            all_totals.append(previous_avg)
        max_total = max(all_totals) if all_totals else 0.0
        # Skala bis zum nächsten runden Teilstrich über dem größten Balken statt
        # exakt bis max_total — sonst endet die oberste Hilfslinie bei einem
        # krummen Wert. Die Ticks gehen als fertige y-Koordinaten ans Template.
        step = _nice_axis_step(max_total)
        axis_max = math.ceil(max_total / step - 1e-9) * step if step else 0.0
        tick_count = round(axis_max / step) if step else 0
        tick_values = [i * step for i in range(tick_count + 1)]
        tick_decimals = 0 if step >= 1 else (1 if step >= 0.1 else 2)
        max_total = axis_max
        n = len(current_groups)
        group_w = _CHART_VB_W / n if n else _CHART_VB_W
        bar_w = group_w * (0.66 if previous_groups is None else 0.32)
        inner_gap = group_w * 0.06
        outer_pad = (group_w - 2 * bar_w - inner_gap) / 2

        def scaled(v: float) -> float:
            return (v / max_total * usable_h) if max_total > 0 else 0.0

        def bar(x: float, group: dict) -> dict:
            # comp_b STAPELT sich auf comp_a (von der Grundlinie aus), nicht
            # beide unabhängig von der Grundlinie aus — sonst überdeckt der
            # jeweils größere Anteil den kleineren komplett (beide starten
            # bei derselben y-Koordinate), statt eine erkennbare Aufteilung
            # zu zeigen. b_y schließt exakt an backing_y an (a_h+b_h==total_h).
            total_h = scaled(group[comp_a] + group[comp_b])
            a_h = scaled(group[comp_a])
            b_h = scaled(group[comp_b])
            a_y = _CHART_BASELINE_Y - a_h
            b_y = a_y - b_h
            return {
                "x": round(x, 1), "w": round(bar_w, 1),
                "backing_y": round(_CHART_BASELINE_Y - total_h, 1), "backing_h": round(total_h, 1),
                "a_y": round(a_y, 1), "a_h": round(a_h, 1),
                "b_y": round(b_y, 1), "b_h": round(b_h, 1),
            }

        bars = []
        if previous_groups is None:
            for i, cur in enumerate(current_groups):
                bars.append({
                    "label": cur["label"], "previous": None,
                    "current": bar(i * group_w + (group_w - bar_w) / 2, cur),
                })
        else:
            for i, (cur, prev) in enumerate(zip(current_groups, previous_groups)):
                gx = i * group_w + outer_pad
                bars.append({
                    "label": cur["label"],
                    "previous": bar(gx, prev),
                    "current": bar(gx + bar_w + inner_gap, cur),
                })
        return {
            "bars": bars,
            "single": previous_groups is None,
            "avg_y_current": round(_CHART_BASELINE_Y - scaled(current_avg), 1),
            "avg_y_previous": round(_CHART_BASELINE_Y - scaled(previous_avg), 1) if previous_avg is not None else None,
            "baseline_y": _CHART_BASELINE_Y,
            "ticks": [
                {"value": v, "y": round(_CHART_BASELINE_Y - scaled(v), 1),
                 "pct": round((_CHART_BASELINE_Y - scaled(v)) / _CHART_VB_H * 100, 2)}
                for v in tick_values
            ],
            "tick_decimals": tick_decimals,
            "view_box": f"0 0 {_CHART_VB_W:g} {_CHART_VB_H:g}",
            "width": _CHART_VB_W,
        }

    @staticmethod
    def _cumulative_geometry(
        current_daily: list[float], previous_daily: list[float], elapsed: int, running_period: bool = True,
    ) -> dict:
        """Laufende Monatssumme als Linie (Monatsbericht, unter den Tagesbalken): die
        aktuelle Periode bis zum Tag `elapsed`, die Vergleichsperiode über ihre ganze
        Länge. Im laufenden Monat (running_period) wird bis zum selben Kalendertag
        verglichen, nicht mit dem ganzen Vormonat. Ein abgeschlossener Monat tritt gegen
        den ganzen Vergleichsmonat an, wie die Kennzahl-Kacheln (30 gegen 31 Tage)."""
        n = max(len(current_daily), len(previous_daily)) or 1
        usable_h = _CHART_BASELINE_Y - _CHART_TOP_PAD

        def running(values: list[float]) -> list[float]:
            out, total = [], 0.0
            for v in values:
                total += v
                out.append(total)
            return out

        cur = running(current_daily[:elapsed])
        prev = running(previous_daily)
        max_total = max(cur + prev) if cur or prev else 0.0
        step = _nice_axis_step(max_total)
        axis_max = math.ceil(max_total / step - 1e-9) * step if step else 0.0
        tick_count = round(axis_max / step) if step else 0
        slot = _CHART_VB_W / n

        def y(v: float) -> float:
            return round(_CHART_BASELINE_Y - (v / axis_max * usable_h if axis_max > 0 else 0.0), 1)

        def path(values: list[float]) -> str:
            return "".join(f"{'L' if i else 'M'}{round((i + 0.5) * slot, 1)} {y(v)}" for i, v in enumerate(values))

        cur_path = path(cur)
        area = (
            f"{cur_path}L{round((len(cur) - 0.5) * slot, 1)} {_CHART_BASELINE_Y}L{round(0.5 * slot, 1)} {_CHART_BASELINE_Y}Z"
            if cur else ""
        )
        compare_day = min(len(cur), len(prev)) if running_period else len(prev)
        current_total = cur[-1] if cur else 0.0
        previous_same_day = prev[compare_day - 1] if compare_day else 0.0
        return {
            "current_path": cur_path,
            "area_path": area,
            "previous_path": path(prev),
            "current_total": current_total,
            "previous_same_day": previous_same_day,
            "compare_day": compare_day,
            "full_previous": compare_day == len(prev),
            "pct": ((current_total - previous_same_day) / previous_same_day * 100) if previous_same_day > 0 else None,
            "labels": [
                str(d) if d in _DAY_LABELS_SHOWN or d == n else "" for d in range(1, n + 1)
            ],
            "ticks": [
                {"value": i * step, "y": y(i * step), "pct": round(y(i * step) / _CHART_VB_H * 100, 2)}
                for i in range(tick_count + 1)
            ],
            "tick_decimals": 0 if step >= 1 else (1 if step >= 0.1 else 2),
            "view_box": f"0 0 {_CHART_VB_W:g} {_CHART_VB_H:g}",
            "width": _CHART_VB_W,
        }

    def _report_detail_charts(
        self, config: dict, range_key: str, offset: int, now: datetime,
        read_cache: query_mod.QueryReadCache, compare_offset: int | None = None,
        compare_complete: bool = True, with_compare: bool = True, with_cumulative: bool = True,
    ) -> dict | None:
        """Fertige Chart-Geometrie für die zwei Balken-Charts in "Erzeugung &
        Verbrauch im Detail": Stromertrag (Eigenverbrauch/Einspeisung) und
        Verbrauch (Netzbezug/Eigenversorgung). None, wenn weder Erzeuger
        noch Netzbezug konfiguriert sind — der Abschnitt entfällt dann im
        Template wie die übrigen optionalen Abschnitte.

        Die Perioden sind kalendarisch (continuous=False), auch bei offset==0: die
        Gruppen sind nach Kalendertag/-monat beschriftet, ein rollierendes Fenster
        würde zwei Monate/Jahre mischen. Der Balken-Vergleich kann deshalb von der
        rollierenden "vs. Vormonat/Vorjahr"-Prozentzahl der KPI-Kachel abweichen.

        compare_offset: Vergleichsperiode der linken Balken, Standard die direkte Vorperiode
        (Einstellung „Vergleich: Vorjahresmonat“ → offset - 12).
        compare_complete=False (Vergleichsperiode nur teilweise aufgezeichnet): im
        Monatsbericht keine Vorperioden-Ø-Linie und keine laufende Summe, sonst stünde
        im Diagramm ein Vergleich, den der Hinweis darüber gerade ausblendet.
        with_compare=False (Vergleich „Kein“): keine Vorperiode, auch nicht im Jahresbericht.
        with_cumulative=False: ohne laufende Summe (Unteroption im Setup)."""
        if not with_compare:
            compare_complete = False
        prev_offset = offset - 1 if compare_offset is None else compare_offset
        if not (config.get("erzeuger") or config.get("netzbezug")):
            return None
        # Kalendarische Perioden, nicht rollierend: ein rollierender Zeitraum (30 Tage/12 Monate bis
        # jetzt) reicht in den Vormonat/das Vorjahr, die Tages-/Monatsgruppen sind aber
        # kalendarisch beschriftet und würden zwei Perioden mischen (Code-Review D-M2).
        continuous = False
        current = self._detail_bucket_series(config, range_key, offset, now, read_cache, continuous)
        previous = (
            self._detail_bucket_series(config, range_key, prev_offset, now, read_cache, continuous)
            if with_compare else {}
        )

        if range_key == "month":
            window_start, _window_end, _natural_end = query_mod._window(  # noqa: SLF001 — siehe Modul-Docstring
                range_key, now.astimezone(self.deps.tz), offset, continuous,
            )
            prev_window_start, _pwe, _pne = query_mod._window(  # noqa: SLF001
                range_key, now.astimezone(self.deps.tz), prev_offset, continuous,
            )
            current_groups = self._month_scope_groups(current, window_start, self.deps.tz)
            previous_groups = self._month_scope_groups(previous, prev_window_start, self.deps.tz)
            # Laufender Monat: Ø nur über die Tage bis heute, sonst drücken die leeren
            # Resttage den Schnitt.
            elapsed = now.astimezone(self.deps.tz).day if offset == 0 else len(current_groups)

            def chart(comp_a: str, comp_b: str) -> dict:
                cur_total = sum(g[comp_a] + g[comp_b] for g in current_groups[:elapsed])
                prev_total = sum(g[comp_a] + g[comp_b] for g in previous_groups)
                return self._bar_chart_geometry(
                    current_groups, None, comp_a, comp_b, cur_total / (elapsed or 1),
                    prev_total / len(previous_groups) if compare_complete and previous_groups else None,
                )

            def daily(groups: list[dict], role: str) -> list[float]:
                return [g[role] for g in groups]

            cumulative = None
            if compare_complete and with_cumulative:
                # Erzeugung = Eigenverbrauch + Einspeisung, Verbrauch = Netzbezug + Eigenversorgung,
                # wie die Balken darüber (nicht die Rohserien, die bei Messfehlern abweichen).
                def total_of(groups: list[dict], a: str, b: str) -> list[float]:
                    return [x + y for x, y in zip(daily(groups, a), daily(groups, b))]

                cumulative = {
                    "erzeugung": self._cumulative_geometry(
                        total_of(current_groups, "eigenverbrauch", "einspeisung"),
                        total_of(previous_groups, "eigenverbrauch", "einspeisung"), elapsed, offset == 0,
                    ),
                    "verbrauch": self._cumulative_geometry(
                        total_of(current_groups, "netzbezug", "eigenversorgung"),
                        total_of(previous_groups, "netzbezug", "eigenversorgung"), elapsed, offset == 0,
                    ),
                }
            return {
                "is_month": True,
                "stromertrag": chart("eigenverbrauch", "einspeisung"),
                "verbrauch": chart("netzbezug", "eigenversorgung"),
                "cumulative": cumulative,
            }

        current_groups = self._year_scope_groups(current, self.deps.tz)
        previous_groups = self._year_scope_groups(previous, self.deps.tz) if with_compare else None

        def monthly_avg(groups: list[dict] | None, comp_a: str, comp_b: str) -> float | None:
            if groups is None:
                return None
            total = sum(g[comp_a] + g[comp_b] for g in groups)
            return total / len(groups) if groups else 0.0

        return {
            "is_month": False,
            "stromertrag": self._bar_chart_geometry(
                current_groups, previous_groups, "eigenverbrauch", "einspeisung",
                monthly_avg(current_groups, "eigenverbrauch", "einspeisung"),
                monthly_avg(previous_groups, "eigenverbrauch", "einspeisung"),
            ),
            "verbrauch": self._bar_chart_geometry(
                current_groups, previous_groups, "netzbezug", "eigenversorgung",
                monthly_avg(current_groups, "netzbezug", "eigenversorgung"),
                monthly_avg(previous_groups, "netzbezug", "eigenversorgung"),
            ),
            "cumulative": None,
        }

    @staticmethod
    def _is_outage_day(erzeugung_val: float, verbrauch_val: float) -> bool:
        """Ein Tag gilt als Sensor-/Datenausfall (nicht als echter Rekord-
        Kandidat), wenn AN DIESEM TAG sowohl Erzeugung als auch Verbrauch
        praktisch bei 0 liegen — ein Haushalt hat immer eine Grundlast,
        beide gleichzeitig bei 0 ist real unplausibel. Bewusst NICHT nur
        eine einzelne Kennzahl geprüft (z. B. Netzbezug=0 ist für sich genommen
        ein völlig plausibler, sehr guter Tag)."""
        return erzeugung_val < _OUTAGE_EPSILON_KWH and verbrauch_val < _OUTAGE_EPSILON_KWH

    def _strongest_weakest_row(
        self, values_by_day: dict[float, float], erzeugung_by_day: dict[float, float],
        verbrauch_by_day: dict[float, float], invert: bool, tz: ZoneInfo, as_points: bool = False,
    ) -> dict:
        """Bester/schlechtester Tag einer Kennzahl über die vorhandenen Tage.

        invert=True für Kennzahlen, bei denen weniger besser ist (Netzbezug,
        Verbrauch) — "bester Tag" ist dann der mit dem NIEDRIGSTEN Wert.
        Ausfalltage (siehe _is_outage_day) sind von BEIDEN Seiten
        ausgeschlossen, nicht nur vom schlechtesten: sonst könnte ein toter
        Sensor (z. B. Verbrauch=0 durch Ausfall) als "bester" Verbrauchstag
        gewinnen, weil dort weniger besser ist. Gibt es keinen einzigen
        gültigen Tag, sind best/worst beide None — das Template zeigt dann
        "–" statt eines falschen Werts."""
        valid = [
            ts for ts, v in values_by_day.items()
            if v is not None and not self._is_outage_day(erzeugung_by_day.get(ts, 0.0), verbrauch_by_day.get(ts, 0.0))
        ]
        if not valid:
            return {"best": None, "worst": None, "avg": None}
        avg = sum(values_by_day[ts] for ts in valid) / len(valid)
        valid.sort()  # bei Gleichstand gewinnt der chronologisch erste Tag
        best_fn = min if invert else max
        worst_fn = max if invert else min

        def entry(ts: float) -> dict:
            v = values_by_day[ts]
            local = datetime.fromtimestamp(ts, tz)
            delta = (v - avg) if as_points else ((v - avg) / avg * 100 if avg else None)
            return {
                "date_label": formats.day_month_label(local.day, tr(_MONTH_NAMES_DE[local.month - 1])[:3]),
                "value": v,
                "delta": round(delta, 1) if delta is not None else None,
            }

        return {
            "best": entry(best_fn(valid, key=lambda ts: values_by_day[ts])),
            "worst": entry(worst_fn(valid, key=lambda ts: values_by_day[ts])),
            "avg": round(avg, 1),
        }

    def _staerkster_schwaechster_tag(
        self, config: dict, range_key: str, offset: int, now: datetime,
        read_cache: query_mod.QueryReadCache,
    ) -> list[dict]:
        """Bester/schlechtester Tag je Kennzahl (Stromertrag, Netzbezug,
        Verbrauch, Einspeisung, Autarkie, Eigenverbrauch — letztere zwei als
        Tagesquote in %, nicht in kWh) für die aktuelle Berichtsperiode.

        Bei range='year' Tagesserien aller (bereits vergangenen) Monate des
        Jahres zusammengeführt — dieselbe Monatsschleife wie
        _anomalien_for_months(), deren compute_flow()-Aufrufe für 'current'
        im selben Request bereits denselben read_cache gefüllt haben,
        wodurch die entsprechenden _entity_series()-Treffer hier aus dem
        Memo kommen statt neu zu laden."""
        if range_key == "month":
            series = self._detail_bucket_series(config, "month", offset, now, read_cache)
        else:
            window_start, _we, _ne = query_mod._window(  # noqa: SLF001 — siehe Modul-Docstring
                "year", now.astimezone(self.deps.tz), offset,
            )
            base_total_months = now.year * 12 + (now.month - 1)
            series: dict[str, dict[float, float]] = {}
            for month in range(1, 13):
                month_offset = (window_start.year * 12 + (month - 1)) - base_total_months
                if month_offset > 0:
                    break
                month_series = self._detail_bucket_series(config, "month", month_offset, now, read_cache)
                for role, role_series in month_series.items():
                    series.setdefault(role, {}).update(role_series)

        erzeugung_by_day = series.get("erzeugung", {})
        verbrauch_by_day = series.get("verbrauch", {})
        netzbezug_by_day = series.get("netzbezug", {})
        eigenverbrauch_by_day = series.get("eigenverbrauch", {})

        autarkie_pct_by_day = {
            ts: (verbrauch_by_day[ts] - netzbezug_by_day.get(ts, 0.0)) / verbrauch_by_day[ts] * 100
            for ts in verbrauch_by_day if verbrauch_by_day[ts] > 0
        }
        eigenverbrauch_pct_by_day = {
            ts: eigenverbrauch_by_day.get(ts, 0.0) / erzeugung_by_day[ts] * 100
            for ts in erzeugung_by_day if erzeugung_by_day[ts] > 0
        }

        tz = self.deps.tz
        rows = []
        for label, role, invert in (
            (tr("Stromertrag"), "erzeugung", False),
            (tr("Netzbezug"), "netzbezug", True),
            (tr("Verbrauch"), "verbrauch", True),
            (tr("Einspeisung"), "einspeisung", False),
        ):
            result = self._strongest_weakest_row(
                series.get(role, {}), erzeugung_by_day, verbrauch_by_day, invert, tz,
            )
            rows.append({"label": label, "role": role, "unit": "kWh", "decimals": 1, "is_pkt": False, **result})
        for label, role, values_by_day in (
            (tr("Autarkie"), "autarkie", autarkie_pct_by_day),
            (tr("Eigenverbrauch"), "eigenverbrauch", eigenverbrauch_pct_by_day),
        ):
            result = self._strongest_weakest_row(
                values_by_day, erzeugung_by_day, verbrauch_by_day, False, tz, as_points=True,
            )
            rows.append({"label": label, "role": role, "unit": "%", "decimals": 0, "is_pkt": True, **result})
        return rows

    def ladebeleg_data(
        self, config: dict, row: dict, offset: int, now: datetime, read_cache: query_mod.QueryReadCache,
    ) -> dict:
        """Ladebeleg eines Verbrauchers für einen Kalendermonat: Tage mit Ladung (kWh je Tag) und
        Betrag. Fester Preis: kWh × Preis je Tag. Netzbezugspreis: dieselben Kosten wie die
        Verbraucheranteile des Energieberichts (bucket- bzw. stundengenau, auch dynamisch); je Tag
        steht dann nur die Energie, der Betrag gilt für den Monat."""
        tz = self.deps.tz
        beleg = row["ladebeleg"]
        series, _stale = self._entity_series(row["entity_id"], "month", offset, now, read_cache, refine=False)
        days = [
            {"date": datetime.fromtimestamp(ts, tz).date(), "kwh": round(value, 2)}
            for ts, value in sorted(series.items()) if value is not None and value >= 0.05
        ]
        total_kwh = round(sum(d["kwh"] for d in days), 2)
        price = None
        amount = None
        if beleg["preisregel"] == "fixed" and beleg.get("preis_fest") is not None:
            price = beleg["preis_fest"]
            for d in days:
                d["amount"] = round(d["kwh"] * price, 2)
            amount = round(sum(d["amount"] for d in days), 2)
        elif beleg["preisregel"] == "grid":
            flow = self.compute_flow(config, "month", offset, read_cache=read_cache)
            item = next(
                (v for v in flow.get("verbraucher_breakdown") or [] if v.get("entity_id") == row["entity_id"]), None,
            )
            if item is not None and item.get("kosten") is not None:
                amount = item["kosten"]
                price = round(amount / total_kwh, 4) if total_kwh > 0 else None
        return {"days": days, "total_kwh": total_kwh, "price": price, "amount": amount}

    def _report_storage_detail(
        self, config: dict, kpi: dict, range_key: str, offset: int, now: datetime,
        read_cache: query_mod.QueryReadCache,
    ) -> dict | None:
        """Speicher ausführlich für den Energiebericht: Vollzyklen (Entladung ÷ Kapazität) und im
        Monatsbericht der Ladezustand je Tag (min/Mittel/max) samt Tagen „voll“ (Tagesmaximum
        ≥ 98 %) und „leer“ (Tagesminimum höchstens 2 Punkte über dem Monatsminimum, also an der
        unteren Grenze, die je Anlage verschieden ist). Ein Verlauf je Speicher mit
        Ladezustand-Entität, nicht gemittelt: zwei Speicher in einer Linie wären nicht lesbar."""
        capacity = self._storage_capacity(config)
        entladen = kpi.get("speicher_entladen")
        detail: dict = {
            "capacity": capacity,
            "cycles": round(entladen / capacity, 1) if capacity and entladen is not None else None,
        }
        socs = []
        speicher_mit_soc = [sp for sp in config.get("speicher") or [] if sp.get("soc_entity_id")]
        for sp in speicher_mit_soc if range_key == "month" else []:
            points = query_mod.query_series(
                self.deps.data_dir, self.deps.index, sp["soc_entity_id"], "month", self.deps.tz, now,
                offset=offset, read_cache=read_cache,
            )["points"]
            soc = self._soc_month_summary(self._daily_soc_points(points, self.deps.tz))
            if soc is not None:
                # Name nur, wenn es mehrere Verläufe gibt; sonst reicht die Überschrift „Ladezustand“.
                soc["name"] = (sp.get("name") or tr("Speicher")) if len(speicher_mit_soc) > 1 else ""
                socs.append(soc)
        detail["socs"] = socs
        if detail["cycles"] is None and not detail["socs"]:
            return None
        return detail

    @staticmethod
    def _daily_soc_points(points: list[dict], tz: ZoneInfo) -> list[dict]:
        """Ladezustand-Buckets (beim Monat stündlich) zu Tagen: Mittel der Bucket-Mittel, kleinstes
        Minimum, größtes Maximum. Tage ohne Wert bleiben als Lücke (value None) erhalten, damit der
        Verlauf die Kalenderposition behält."""
        by_day: dict = {}
        for p in points:
            day = datetime.fromtimestamp(p["ts"], tz).date()
            entry = by_day.setdefault(day, {"ts": p["ts"], "values": [], "mins": [], "maxs": []})
            if p.get("value") is not None:
                entry["values"].append(p["value"])
                entry["mins"].append(p["min"] if p.get("min") is not None else p["value"])
                entry["maxs"].append(p["max"] if p.get("max") is not None else p["value"])
        return [
            {
                "ts": e["ts"],
                "value": sum(e["values"]) / len(e["values"]) if e["values"] else None,
                "min": min(e["mins"]) if e["mins"] else None,
                "max": max(e["maxs"]) if e["maxs"] else None,
            }
            for _day, e in sorted(by_day.items())
        ]

    @staticmethod
    def _soc_month_summary(points: list[dict]) -> dict | None:
        """Ladezustand eines Monats aus den Tages-Buckets (Mittel, min, max): SVG-Koordinaten in
        einer 300×100-viewBox sowie Tage voll/leer/dazwischen (siehe _report_storage_detail)."""
        days = [
            {
                "mean": p["value"],
                "min": p["min"] if p.get("min") is not None else p["value"],
                "max": p["max"] if p.get("max") is not None else p["value"],
            }
            for p in points if p.get("value") is not None
        ]
        if not days:
            return None
        floor = min(d["min"] for d in days)
        # Jeder Tag zählt einmal: wer 98 % erreicht, ist „voll“, auch wenn er nachts leer lief.
        full = sum(1 for d in days if d["max"] >= 98)
        empty = sum(1 for d in days if d["max"] < 98 and d["min"] <= floor + 2)
        n = len(points)

        def y(v: float) -> float:
            return round(100 - max(0.0, min(100.0, v)) * 0.92 - 4, 2)

        def x(i: int) -> float:
            return round((i + 0.5) * 300 / n, 2)

        indexed = [(i, p) for i, p in enumerate(points) if p.get("value") is not None]
        band_top = [f"{x(i)},{y(p['max'] if p.get('max') is not None else p['value'])}" for i, p in indexed]
        band_bottom = [f"{x(i)},{y(p['min'] if p.get('min') is not None else p['value'])}" for i, p in reversed(indexed)]
        return {
            "band": " ".join(band_top + band_bottom),
            "line": " ".join(f"{x(i)},{y(p['value'])}" for i, p in indexed),
            "mean": round(sum(d["mean"] for d in days) / len(days), 1),
            "grid_y": [y(50), y(100)],
            "full": full, "empty": empty, "between": max(0, len(days) - full - empty),
            "floor": floor, "days": len(days), "points": n,
        }

    def _report_day_calendar(
        self, config: dict, offset: int, now: datetime, read_cache: query_mod.QueryReadCache,
    ) -> list[dict]:
        """Tageskalender des Monatsberichts: je Kennzahl (Stromertrag, Verbrauch) ein
        Monatsraster Mo–So mit dem Tageswert. ``t`` (0–1) steuert die Farbtiefe zwischen
        kleinstem und größtem Tageswert des Monats; der stärkste und schwächste Tag
        wird markiert (beim Verbrauch ist der niedrigste der stärkste). Tage ohne
        Daten bleiben ``None``, Tage nach heute bekommen ``future``."""
        tz = self.deps.tz
        series = self._detail_bucket_series(config, "month", offset, now, read_cache)
        window_start, _we, _ne = query_mod._window(  # noqa: SLF001 — siehe Modul-Docstring
            "month", now.astimezone(tz), offset,
        )
        first = window_start.date()
        days_in_month = calendar.monthrange(first.year, first.month)[1]
        today = now.astimezone(tz).date()
        calendars = []
        for label, role, lower_is_better, color in (
            (tr("Stromertrag"), "erzeugung", False, "--energy-solar"),
            (tr("Verbrauch"), "verbrauch", True, "--chart-7"),
        ):
            if role == "erzeugung" and not any(e.get("entity_id") for e in config.get("erzeuger") or []):
                continue
            by_day = {
                datetime.fromtimestamp(ts, tz).date(): value for ts, value in series.get(role, {}).items()
            }
            values = [v for d, v in by_day.items() if d.month == first.month and d <= today]
            if not values:
                continue
            low, high = min(values), max(values)
            best = min(values) if lower_is_better else max(values)
            worst = max(values) if lower_is_better else min(values)
            cells = []
            for day in range(1, days_in_month + 1):
                date = first.replace(day=day)
                value = by_day.get(date) if date <= today else None
                cells.append({
                    "day": day,
                    "value": value,
                    "future": date > today,
                    "t": round((value - low) / (high - low), 3) if value is not None and high > low else (1.0 if value is not None else 0.0),
                    "best": value is not None and value == best and best != worst,
                    "worst": value is not None and value == worst and best != worst,
                })
            calendars.append({
                "label": label, "color": color, "low": low, "high": high, "lower_is_better": lower_is_better,
                # Leere Felder vor dem 1. (Mo = 0) als Liste: im Bericht-Template überdeckt die
                # Kontextvariable `range` die eingebaute range().
                "lead": first.weekday(), "lead_cells": [None] * first.weekday(), "cells": cells,
            })
        return calendars

    @staticmethod
    def _sparkline(series: dict[float, float]) -> list[float]:
        """Kumulierte Bucket-Werte statt der einzelnen Bucket-Deltas: die
        KPI-Kacheln zeigen eine Periodensumme (z. B. "Erzeugung: 8,6 kWh"),
        eine Sparkline aus den einzelnen Bucket-Deltas kann dabei fallen
        (ein sonnenärmerer Tag nach einem sonnigen) und wirkt dadurch wie ein
        Rückgang, obwohl die zugrunde liegende Größe (ein Zähler) monoton
        steigt. Kumulativ steigt die Linie durchgehend und endet exakt am
        angezeigten Periodenwert — löst nebenbei auch das Problem eines
        "abstürzenden" letzten (noch nicht abgeschlossenen) Buckets, ganz
        ohne ihn eigens verwerfen zu müssen."""
        running = 0.0
        result = []
        for ts in sorted(series):
            running += series[ts]
            result.append(round(running, 3))
        return result

    @staticmethod
    def _compare_kpi(current: dict, previous: dict) -> dict:
        """Prozentuale Veränderung je KPI gegenüber der Vorperiode.
        speicher_soc bewusst ausgelassen — das ist ein Prozentwert (Ø-
        Ladezustand), keine Energiemenge; "Veränderung in %" davon wäre eine
        Prozentpunkt-Differenz und würde neben den echten %-Änderungen der
        anderen KPIs falsch gelesen."""
        result: dict[str, dict] = {}
        for key in ("erzeugung", "verbrauch", "netzbezug", "speicher_netto", "einspeisung"):
            prev_value = previous.get(key)
            cur_value = current.get(key)
            if prev_value is None or cur_value is None:
                result[key] = {"pct": None, "abs": None}
                continue
            if key == "speicher_netto":
                # Vorzeichenbehafteter Saldo (Ladung − Entladung) statt einer
                # stets nicht-negativen Summe wie bei den übrigen KPIs — kann
                # positiv, negativ oder genau 0 sein. "%" ist dafür nie
                # zuverlässig lesbar (Division durch nahe-0, Vorzeichenwechsel
                # zwischen den Perioden), daher hier IMMER die absolute
                # kWh-Differenz statt %, unabhängig vom Vorperioden-Wert —
                # anders als unten wird das auch bei exakt 0 gezeigt (0,0 kWh
                # ist eine ebenso gültige Aussage wie jeder andere Wert).
                result[key] = {"pct": None, "abs": round(cur_value - prev_value, 2)}
                continue
            if prev_value == 0:
                # % ist bei einer Vorperiode von exakt 0 mathematisch
                # undefiniert (Division durch 0). Kommt bei diesen stets
                # nicht-negativen KPIs praktisch nie vor, aber falls doch:
                # absolute Differenz als Fallback, nur wenn sie selbst
                # ungleich 0 ist (sonst gäbe es ohnehin nichts zu berichten).
                delta = round(cur_value - prev_value, 2)
                result[key] = {"pct": None, "abs": delta if delta != 0 else None}
                continue
            result[key] = {"pct": round((cur_value - prev_value) / abs(prev_value) * 100, 1), "abs": None}
        return result

    def _display_name(self, entity_id: str, given_name: str) -> str:
        """Vorrang: eigener Name > HA-Friendly-Name > Entity-ID als letzter
        Ausweg. Serverseitig maßgeblich (das Formular füllt den Namen beim
        Auswählen zwar schon client-seitig vor, aber ein leer gelassenes oder
        wieder gelöschtes Namensfeld soll trotzdem nie die rohe Entity-ID
        zeigen, wenn ein Friendly-Name bekannt ist)."""
        given_name = (given_name or "").strip()
        if given_name:
            return given_name
        entity = self.deps.index.get_entity(entity_id)
        if entity is None:
            return entity_id
        return entity_display_name(entity_id, entity["friendly_name"], entity["custom_name"])

    def _grid_meter_labels(self, config: dict, kind: str) -> list[tuple[str, str]]:
        """(Entität, Bezeichnung) je Zähler der Rolle: bei einem der Name der Rolle, bei mehreren „Rolle: Zähler“,
        damit eine Meldung den richtigen nennt."""
        name = config.get(f"{kind}_name") or (tr("Netzbezug") if kind == "netzbezug" else tr("Einspeisung"))
        meters = grid_meters(config, kind)
        if len(meters) == 1:
            return [(meters[0], name)]
        return [(eid, f"{name}: {self._display_name(eid, '')}") for eid in meters]

    def _config_entity_roles(self, config: dict) -> list[tuple[str, str]]:
        """Alle konfigurierten (entity_id, Rollen-Label)-Paare — Grundlage für
        die Datenqualitäts-Prüfungen unten, die (anders als der eigentliche
        Fluss-Aufbau) über ALLE Rollen laufen, unabhängig vom Sankey. Der
        Ladezustand (SOC) bleibt bewusst außen vor: der ist ein Gauge (%),
        keine kWh-Zähler-Rolle — Einheit/Zählertyp-Prüfungen würden ihn sonst
        fälschlich als Fehler markieren."""
        roles = self._grid_meter_labels(config, "netzbezug") + self._grid_meter_labels(config, "einspeisung")
        for erz in config.get("erzeuger") or []:
            entity_id = erz.get("entity_id")
            if entity_id:
                roles.append((entity_id, self._display_name(entity_id, erz.get("name", ""))))
        for verbraucher in config.get("verbraucher") or []:
            entity_id = verbraucher.get("entity_id")
            if entity_id:
                roles.append((entity_id, self._display_name(entity_id, verbraucher.get("name", ""))))
        for sp in config.get("speicher") or []:
            sp_name = sp.get("name") or tr("Speicher")
            if sp.get("laden_entity_id"):
                roles.append((sp["laden_entity_id"], tr("{name} (Ladung)", name=sp_name)))
            if sp.get("entladen_entity_id"):
                roles.append((sp["entladen_entity_id"], tr("{name} (Entladung)", name=sp_name)))
        return roles

    def _check_entity_metadata(self, entity_roles: list[tuple[str, str]]) -> dict:
        """Einheit (kWh), Aggregationstyp (Zähler) und doppelt zugeordnete
        Entitäten je Rolle — typische Einrichtungsfehler (z. B. ein
        Leistungs- statt Energiezähler zugeordnet, oder dieselbe Entität aus
        Versehen zweimal), die sonst erst an unplausiblen Summen auffallen
        würden statt direkt benannt zu werden."""
        unit_issues: list[str] = []
        type_issues: list[str] = []
        seen: dict[str, list[str]] = {}
        for entity_id, label in entity_roles:
            entity = self.deps.index.get_entity(entity_id)
            if entity is None:
                continue
            if entity["unit"] and entity["unit"] not in ENERGY_UNITS:
                unit_issues.append(f"{label} ({entity['unit']})")
            if entity["aggregation_type"] != "counter":
                type_issues.append(label)
            seen.setdefault(entity_id, []).append(label)
        duplicate_labels = [" / ".join(labels) for labels in seen.values() if len(labels) > 1]
        return {"unit_issues": unit_issues, "type_issues": type_issues, "duplicate_labels": duplicate_labels}

    def _check_counter_resets(
        self, entity_roles: list[tuple[str, str]], window_start_ts: float, window_end_ts: float,
        now: datetime, read_cache: query_mod.QueryReadCache,
    ) -> tuple[list[tuple[str, str]], bool]:
        """Rohwerte je Rolle im Fenster auf abnehmende Zählerstände prüfen
        (Reset/Zählertausch/Neustart der Integration). rollup.py behandelt
        das für die Summenbildung bereits (Zählerregel, siehe
        storage/counter_rule.py), verwirft die
        Information dabei aber — hier unabhängig davon, rein für die
        Anzeige. Betroffene Rollen kommen als (Label, entity_id) zurück, damit die
        Anzeige zur Entität verlinken kann. Gibt zusätzlich zurück, ob wirklich JEDE Rolle geprüft
        werden konnte (False, wenn eine Prüfung wegen zu vieler Rohwerte
        abgebrochen wurde — dann lieber ehrlich "nicht geprüft" zeigen, als
        einen falschen "unauffällig"-Status vorzutäuschen)."""
        reset_hits: list[tuple[str, str]] = []
        fully_checked = True
        for entity_id, label in entity_roles:
            entity = self.deps.index.get_entity(entity_id)
            # Bewusst erlaubte Rückgänge (Entitäts-Einstellung „Zählerrückgänge erlauben“)
            # sind keine Auffälligkeit.
            if entity is not None and entity["counter_decreases"] == "allow":
                continue
            try:
                rows = sorted(cleanup_mod.iter_raw_rows(
                    self.deps.data_dir, self.deps.index, entity_id, window_start_ts, window_end_ts,
                    self.deps.tz, now=now, max_rows=RESET_CHECK_MAX_ROWS,
                    hot_rows_loader=read_cache.read_hot_rows,
                ))
            except cleanup_mod.ResultLimitExceeded:
                fully_checked = False
                continue
            previous_value = None
            for _ts, value in rows:
                if previous_value is not None and value < previous_value - 0.001:
                    reset_hits.append((label, entity_id))
                    break
                previous_value = value
        return reset_hits, fully_checked

    @staticmethod
    def _report_specific_yield(config: dict, current: dict, year_ago: dict | None) -> dict | None:
        """Spezifischer Ertrag (kWh je kWp) je Erzeuger für die Erzeuger-Tabelle des Berichts, aus
        der im Setup eingetragenen Anlagenleistung. None, wenn kein Erzeuger eine Leistung hat.
        Mit Vorjahresmonat (nur wenn der Bericht ihn ohnehin vergleicht) auch dessen Wert.
        Die Summenzeile nur, wenn bei allen Erzeugern eine Leistung eingetragen ist."""
        kwp = {e["entity_id"]: e["kwp"] for e in config.get("erzeuger") or [] if e.get("entity_id") and e.get("kwp")}
        if not kwp:
            return None
        prev = {i.get("entity_id"): i["value"] for i in (year_ago or {}).get("erzeuger_breakdown") or []}
        rows = {}
        for item in current.get("erzeuger_breakdown") or []:
            entity_id = item.get("entity_id")
            if entity_id in kwp:
                rows[entity_id] = {
                    "kwp": kwp[entity_id],
                    "value": round(item["value"] / kwp[entity_id], 1),
                    "prev": round(prev[entity_id] / kwp[entity_id], 1) if entity_id in prev else None,
                }
        breakdown = current.get("erzeuger_breakdown") or []
        total = None
        if breakdown and all(i.get("entity_id") in kwp for i in breakdown):
            total_kwp = sum(kwp[i["entity_id"]] for i in breakdown)
            total = {
                "kwp": total_kwp,
                "value": round(sum(i["value"] for i in breakdown) / total_kwp, 1),
                "prev": round(sum(prev[i["entity_id"]] for i in breakdown) / total_kwp, 1)
                if all(i["entity_id"] in prev for i in breakdown) else None,
            }
        return {"rows": rows, "total": total}

    def _report_comparison(
        self, config: dict, range_key: str, offset: int, now: datetime, kpi_compare: dict,
        current_kpi: dict, previous_kpi: dict, label: str | None, compare_offset: int | None,
    ) -> dict:
        """Ein Vergleich für die Kennzahlen-Kacheln des Energieberichts: Änderungen je Kennzahl,
        Prozentpunkte für Autarkie/Eigenverbrauch (selbst schon Prozentwerte) und die Abdeckung
        der Vergleichsperiode. label None = Name des Vergleichsmonats („November 2025“)."""
        def pkt(key: str) -> float | None:
            cur, prev = current_kpi.get(key), previous_kpi.get(key)
            return round(cur - prev, 1) if cur is not None and prev is not None else None

        coverage = self._comparison_coverage(config, range_key, offset, now, compare_offset)
        start = coverage["window_start"]
        period_title = (
            tr("Jahr {year}", year=start.year) if range_key == "year"
            else f"{tr(_MONTH_NAMES_DE[start.month - 1])} {start.year}"
        )
        if not coverage["complete"]:
            coverage["period_title"] = period_title
            coverage["first_day_label"] = formats.format_date(datetime.combine(coverage["first_day"], datetime.min.time()))
        return {
            "label": label or period_title,
            "kpi": kpi_compare,
            "pkt": {"autarkie": pkt("autarkie"), "eigenverbrauch": pkt("eigenverbrauch")},
            "coverage": coverage,
            "compare_offset": compare_offset,
        }

    def _comparison_coverage(
        self, config: dict, range_key: str, offset: int, now: datetime, compare_offset: int | None = None,
    ) -> dict:
        """Abdeckung der Vorperiode, mit der der Energiebericht vergleicht: dasselbe
        Fenster wie compute_period_comparison() (rollierend nur für die laufende
        Periode). Maßgeblich ist die Entität, deren Archiv am spätesten beginnt —
        ihre Lücke verzerrt Erzeugung/Netzbezug/Verbrauch/Einspeisung.

        Rollen ohne jeden archivierten Wert zählen nicht: sie fehlen in beiden
        Perioden gleich und machen den Vergleich nicht schief. Verbraucher
        ebenso nicht, die Kennzahlen-Kacheln rechnen ohne sie.

        compare_offset: andere Vergleichsperiode als die direkte Vorperiode (Vorjahresmonat:
        offset - 12), immer kalendarisch."""
        entity_ids = grid_meters(config, "netzbezug") + grid_meters(config, "einspeisung")
        entity_ids += [e.get("entity_id") for e in config.get("erzeuger") or []]
        for sp in config.get("speicher") or []:
            entity_ids += [sp.get("laden_entity_id"), sp.get("entladen_entity_id")]
        window_start, window_end, _natural_end = query_mod._window(  # noqa: SLF001 — siehe Modul-Docstring
            range_key, now.astimezone(self.deps.tz),
            offset - 1 if compare_offset is None else compare_offset,
            continuous=(offset == 0 and compare_offset is None),
        )
        start_ts, end_ts = window_start.timestamp(), window_end.timestamp()
        latest_first = start_ts
        for entity_id in filter(None, entity_ids):
            entity = self.deps.index.get_entity(entity_id)
            first_ts = entity["first_ts"] if entity is not None else None
            if first_ts is not None:
                latest_first = max(latest_first, first_ts)
        coverage = 1.0 if end_ts <= start_ts else max(0.0, (end_ts - min(latest_first, end_ts)) / (end_ts - start_ts))
        first_day = datetime.fromtimestamp(min(latest_first, end_ts), self.deps.tz).date()
        total_days = (window_end.date() - window_start.date()).days
        covered_days = max(0, (window_end.date() - first_day).days)
        # Tagesstreifen nur im Monatsbericht (ein Jahr hätte 365 Striche). Hier statt in der
        # Bericht-Route berechnet: dort überdeckt der Query-Parameter `range` die eingebaute range().
        day_strip = [
            (window_start.date() + timedelta(days=i)) >= first_day for i in range(total_days)
        ] if range_key == "month" else []
        return {
            "day_strip": day_strip,
            "complete": coverage >= COMPARE_MIN_COVERAGE,
            "coverage": coverage,
            "window_start": window_start,
            "first_day": first_day,
            "total_days": total_days,
            "covered_days": covered_days,
        }

    def _storage_coverage(
        self, entity_ids: list[str], window_start: datetime, window_end: datetime, now: datetime,
    ) -> float:
        """Anteil des (bis jetzt reichenden) Fensters, der ab dem ersten archivierten Wert
        der Entitäten liegt; bei mehreren Entitäten gilt der schlechteste Wert."""
        end_ts = min(window_end, now).timestamp()
        start_ts = window_start.timestamp()
        if end_ts <= start_ts:
            return 1.0
        coverage = 1.0
        for entity_id in entity_ids:
            entity = self.deps.index.get_entity(entity_id)
            first_ts = entity["first_ts"] if entity is not None else None
            if first_ts is None:
                return 0.0
            coverage = min(coverage, (end_ts - max(start_ts, first_ts)) / (end_ts - start_ts))
        return coverage

    def _grundpreis_zustand(
        self, entity_id: str, window_start: datetime, window_end: datetime, now: datetime,
        read_cache: query_mod.QueryReadCache, fallback: Callable[[], dict[float, float]],
    ) -> dict[float, float]:
        """Zeitpunkt -> Wert der Grundpreis-Entität: der letzte Rohwert vor dem Fenster plus
        alle Rohwerte darin. Die Bucket-Serie von _entity_series() taugt dafür nicht: Ein
        Helfer, der sich nur bei Änderungen meldet, hätte im Monat nur einen Randpunkt, und
        der laufende Bucket wird dort durch die feinere Auflösung ersetzt (Randpunkt weg).
        Meldet die Entität so oft, dass die Rohwerte das Abfragelimit sprengen (kein Helfer,
        sondern ein Sensor), bleibt die Bucket-Serie als Ersatz."""
        tz = self.deps.tz
        start_ts = window_start.timestamp()
        zustand: dict[float, float] = {}
        vorher = query_mod._boundary_value(  # noqa: SLF001 — siehe Modul-Docstring
            self.deps.data_dir, entity_id, start_ts, tz, read_cache, index=self.deps.index
        )
        if vorher is not None:
            zustand[start_ts] = vorher
        try:
            for ts, value in cleanup_mod.iter_raw_rows(
                self.deps.data_dir, self.deps.index, entity_id, start_ts, min(window_end, now).timestamp(), tz,
                now=now, max_rows=MAX_RAW_QUERY_POINTS, hot_rows_loader=read_cache.read_hot_rows,
            ):
                zustand[ts] = value
        except cleanup_mod.ResultLimitExceeded:
            return fallback()
        return zustand

    def _grundpreis_tage(self, window_start: datetime, window_end: datetime, now: datetime) -> list[tuple[float, float, float]]:
        """(Beginn, Ende des Abschnitts, Anteil an einem Tag) je lokalem Kalendertag im Zeitraum,
        bis höchstens `now`. Ein angebrochener Tag zählt anteilig nach Sekunden (Tage mit
        Zeitumstellung sind 23 bzw. 25 Stunden lang und zählen trotzdem als ein ganzer Tag)."""
        tz = self.deps.tz
        ende = min(window_end, now)
        result: list[tuple[float, float, float]] = []
        tag = window_start.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        while tag < ende:
            naechster = (tag + timedelta(days=1, hours=3)).replace(hour=0, minute=0, second=0, microsecond=0)
            start = max(tag, window_start)
            stop = min(naechster, ende)
            if stop > start:
                result.append((start.timestamp(), stop.timestamp(), (stop - start).total_seconds() / (naechster - tag).total_seconds()))
            tag = naechster
        return result

    def compute_flow(
        self, config: dict, range_key: str, offset: int, continuous: bool = False, skip_quality: bool = False,
        read_cache: query_mod.QueryReadCache | None = None, with_detail: bool = False, hourly: bool = False,
    ) -> dict:
        """with_detail: legt zusätzlich die Bucket-Serien je Zeile unter "detail" ab (Kachel-Popups, siehe
        compute_tile). Standardmäßig aus: /energiedashboard/data, Bericht und KI-Werkzeuge bekommen
        das Feld nicht, sie würden die Serien nur mitschleppen.

        hourly: alle Rollen-Serien in Stunden- statt Tages-Buckets (nur Woche, Kachel-Popup mit Auflösung
        „Stunde“, Roadmap 1.94). Summen und Zeilen bleiben dieselben, nur die Serien werden feiner; die
        Stunden kommen aus der Stunden-Rollup-Stufe der Rollen (siehe _entity_hourly_series).

        read_cache optional von außen durchgereicht (main.py/hier unten:
        mehrere compute_flow()-Aufrufe desselben Requests teilen sich dann
        einen Cache, statt sich überlappende Hot-Buffer-Dateien mehrfach
        unabhängig voneinander neu einzulesen — QueryReadCache selbst bleibt
        request-lokal, siehe dessen Docstring in query.py, wird hier nur
        NICHT mehr implizit pro Aufruf neu erzeugt)."""
        if range_key not in RANGE_KEYS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))
        now = datetime.now(self.deps.tz)
        if read_cache is None:
            read_cache = query_mod.QueryReadCache()
        window_start, window_end, _period_end = query_mod._window(  # noqa: SLF001 — siehe Modul-Docstring
            range_key, now.astimezone(self.deps.tz), offset, continuous,
        )

        if hourly and (range_key != "week" or continuous):
            raise ValueError("hourly nur für die kalendarische Woche")

        def entity_series(entity_id: str) -> tuple[dict[float, float], bool]:
            if hourly:
                return self._entity_hourly_series(entity_id, window_start, window_end, now, read_cache)
            return self._entity_series(entity_id, range_key, offset, now, read_cache, continuous=continuous)
        # Name des zentralen Sammelknotens — frei benennbar (Default "Haus"),
        # da es dafür keine feste HA-Konvention gibt (siehe Recherche zum
        # offiziellen Energy-Dashboard: der dortige Sankey benennt seinen
        # Sammelpunkt gar nicht prominent).
        hub_name = (config.get("hub_name") or "").strip() or tr(DEFAULT_HUB_NAME)

        nodes: list[dict] = []
        links: list[dict] = []
        stale_labels: list[str] = []
        factor_gap_entries: list[tuple[str, float, int, str]] = []
        # Lücke des Netzbezug-Preises, wie sie beim Preis des eigentlichen Netzbezugs entstand (nicht bei Einsparung/Verbrauchern).
        netzbezug_gap_entries: list[tuple[str, float, int, str]] = []

        hourly_energy_cache: dict[str, dict[float, float] | None] = {}
        hourly_price_cache: dict[str, dict[float, float]] = {}
        silent_hours_cache: dict[str, set[float]] = {}

        def hourly_of(entity_id: str | None) -> dict[float, float] | None:
            """Stundenreihe eines Zählers für die Kostenrechnung, oder None.

            Mit Buckets von Tag oder Monat gälte ein Preis für alles, was darin
            verbraucht wurde (gemessen: bei einem Tagestarif 23 bis 29 % zu
            niedrig). None heißt: mit den Buckets des Zeitraums weiterrechnen,
            weil die Stundenstufe fehlt (frisch eingerichtet, Nachtrag läuft)
            oder die Summe der Stunden nicht zur Bucket-Summe passt.
            Ein Zähler ohne Verbrauch im Zeitraum (noch nicht gestartet, ausgetauscht)
            liefert dagegen eine leere Reihe: Er trägt nichts bei, None verwürfe die
            Stundenrechnung auch für alle Zähler, die mit ihm summiert werden.
            """
            if not entity_id or continuous or query_mod.BAR_RESOLUTION.get(range_key) == "stunde":
                return None
            if entity_id in hourly_energy_cache:
                return hourly_energy_cache[entity_id]
            if not any(entity_series(entity_id)[0].values()):
                hourly_energy_cache[entity_id] = {}
                return hourly_energy_cache[entity_id]
            hourly_energy_cache[entity_id] = None
            entity = self.deps.index.get_entity(entity_id)
            if entity is None or entity["aggregation_type"] != "counter" or not entity["hourly_rollup"]:
                return None
            energy_scale = energy_unit_scale(entity["unit"])
            energy_hourly = {
                ts: value * energy_scale
                for ts, value in query_mod.query_hourly_counter_series(
                    self.deps.data_dir, self.deps.index, entity_id, window_start, window_end,
                    self.deps.tz, now, read_cache,
                ).items()
            }
            if not energy_hourly:
                return None
            erwartet = sum(entity_series(entity_id)[0].values())
            stuendlich = sum(energy_hourly.values())
            if abs(erwartet - stuendlich) > max(0.05, 0.02 * abs(erwartet)):
                # Sonst widerspräche die Kostenzeile der Kennzahl daneben.
                logger.warning(
                    "Stundenreihe von %s weicht von der Bucket-Summe ab (%.3f gegen %.3f kWh), "
                    "Kosten werden mit den Buckets des Zeitraums gerechnet",
                    entity_id, stuendlich, erwartet,
                )
                return None
            hourly_energy_cache[entity_id] = energy_hourly
            return energy_hourly

        def hourly_grid(kind: str) -> dict[float, float] | None:
            """Stundenreihe aller Zähler für Netzbezug bzw. Einspeisung; {} ohne Zähler, None wie bei hourly_of."""
            meters = grid_meters(config, kind)
            return hourly_merge([hourly_of(eid) for eid in meters]) if meters else {}

        def grid_series(kind: str) -> tuple[dict[float, float], bool]:
            """Summe aller Zähler der Rolle; meldet veraltete einzeln. Zweiter Wert: ob einer davon veraltet ist."""
            parts = []
            any_stale = False
            for eid, label in self._grid_meter_labels(config, kind):
                series, stale = entity_series(eid)
                parts.append(series)
                add_stale_issue(label, stale)
                any_stale = any_stale or stale
            return self._series_merge(*parts), any_stale

        def grid_node_link(kind: str) -> dict:
            """Ziel des Knotens: bei einem Zähler seine Entität, bei mehreren das Diagramm-Popup der Kachel."""
            meters = grid_meters(config, kind)
            return {"entity_id": meters[0]} if len(meters) == 1 else {"entity_id": None, "tile": kind}

        def hourly_price(price_entity_id: str) -> dict[float, float]:
            if price_entity_id not in hourly_price_cache:
                price_entity = self.deps.index.get_entity(price_entity_id)
                scale = _price_unit_scale(price_entity["unit"]) if price_entity is not None else 1.0
                series: dict[float, float] = (
                    {
                        ts: value * scale
                        for ts, value in query_mod.query_hourly_counter_series(
                            self.deps.data_dir, self.deps.index, price_entity_id, window_start, window_end,
                            self.deps.tz, now, read_cache, aggregation_type="standard",
                        ).items()
                    }
                    if price_entity is not None and price_entity["aggregation_type"] == "standard"
                    else {}
                )
                start_ts = window_start.timestamp()
                if series and min(series) > start_ts:
                    # Ein Preis gilt bis zum nächsten Wert. Die Stundenreihe enthält aber nur Stunden mit einem
                    # Rohwert; der Preis, der schon am Fensteranfang galt (Tarif-Helfer, der sich selten ändert),
                    # fehlt. Ersetzt sie die Bucket-Reihe (die diesen Randpunkt hat), gälten alle Stunden vor der
                    # ersten Änderung als "ohne Preis" und die Kosten wären entsprechend zu niedrig.
                    vorher = query_mod._boundary_value(  # noqa: SLF001 — siehe Modul-Docstring
                        self.deps.data_dir, price_entity_id, start_ts, self.deps.tz, read_cache, index=self.deps.index
                    )
                    if vorher is not None:
                        series[start_ts] = vorher * scale
                hourly_price_cache[price_entity_id] = series
            return hourly_price_cache[price_entity_id]

        def hourly_merge(parts: list[dict[float, float] | None], factors: list[float] | None = None) -> dict[float, float] | None:
            """Summe von Stundenreihen; None, sobald eine davon fehlt."""
            if not parts or any(part is None for part in parts):
                return None
            return self._series_merge(*parts, factors=factors)

        def _carry_limit(entity_id: str, stuetzstellen: list[float]) -> float | None:
            """Wie lange ein Faktorwert fortgeschrieben werden darf, in Sekunden.

            Unbegrenztes Fortschreiben wäre die nächste stille Lüge: ein seit
            Wochen toter Preissensor legte seinen letzten Wert über den ganzen
            Zeitraum. Die Grenze ist das Maximum aus zwei Größen, weil beide
            für sich zu eng wären:

            * die Lücken-Schwelle der Entität (``gap_threshold``, Minuten) —
              die vorhandene Antwort der App auf "ab wann ist eine Lücke eine
              echte Lücke". "off" heißt bewusst: unbegrenzt.
            * der übliche Abstand der Stützstellen selbst. Ein Sensor, der
              alle 15 Minuten sendet, hat auch bei bester Gesundheit
              15-Minuten-Abstände; bei gröberen Zeiträumen sind es Stunden
              oder Tage, weil die Abfrage dann gröber bucketet. Ohne diesen
              Anteil gälte bei "Monat" jeder Tagesbucket als Lücke.

            Der Abstand wird als Median genommen, nicht als Minimum oder
            Mittel: ein einzelner dichter oder ein einzelner weiter Abstand
            soll die Grenze nicht verschieben.
            """
            entity = self.deps.index.get_entity(entity_id)
            schwelle = (entity["gap_threshold"] if entity else "15") or "15"
            if schwelle == "off":
                return None
            abstaende = [b - a for a, b in zip(stuetzstellen, stuetzstellen[1:]) if b > a]
            takt = statistics.median(abstaende) if abstaende else 0.0
            minuten = int(schwelle) if str(schwelle).isdigit() else 15
            return max(float(minuten) * 60.0, takt)

        def _without_filled_hours(entity_id: str, stuetzstellen: list[float]) -> list[float]:
            """Stützstellen ohne die aufgefüllten Stunden (siehe query.silent_hours).

            Die Reihe hält einen Wert auch ohne neue Meldung. Ob ein Preis noch gilt, entscheidet weiter _carry_limit
            anhand echter Meldungen: Sonst wäre der übliche Abstand immer eine Stunde, und ein Tarif, der sich alle paar
            Tage ändert, gälte nach der Haltegrenze als fehlend. Aufgefüllt ist eine stille Stunde, die direkt an den
            vorigen Punkt anschließt; der Randpunkt am Fensteranfang und gröbere Buckets bleiben."""
            if entity_id not in silent_hours_cache:
                silent_hours_cache[entity_id] = query_mod.silent_hours(
                    self.deps.data_dir, self.deps.index, entity_id, window_start, window_end,
                    self.deps.tz, now.astimezone(self.deps.tz), read_cache,
                )
            still = silent_hours_cache[entity_id]
            if not still:
                return stuetzstellen
            stunde = rollup_mod.named_bucket_key(self.deps.tz, "stunde")
            return [
                ts for i, ts in enumerate(stuetzstellen)
                if i == 0 or ts - stuetzstellen[i - 1] > 3600.0 or stunde(ts).timestamp() not in still
            ]

        def _gap_detection_off(entity_id: str) -> bool:
            entity = self.deps.index.get_entity(entity_id)
            return bool(entity) and entity["gap_threshold"] == "off"

        def add_factor_gap(label: str, ohne_faktor: float, gesamt: float, unit: str = "kWh") -> None:
            """Merkt sich Energie (beim Grundpreis: Tage), für die kein Preis/Faktor gilt.

            Vorher verschwand sie stillschweigend aus der Summe. Gemeldet wird
            erst ab einem Prozent, damit ein einzelner Bucket am
            Periodenanfang — vor dem ersten bekannten Wert — keine Warnung
            auslöst, die niemand abstellen kann.
            """
            if gesamt <= 0 or ohne_faktor <= 0:
                return
            anteil = ohne_faktor / gesamt
            if anteil < 0.01:
                return
            eintrag = (label, round(ohne_faktor, 2), round(anteil * 100), unit)
            if eintrag not in factor_gap_entries:
                factor_gap_entries.append(eintrag)

        def add_stale_issue(label: str, stale: bool) -> None:
            # Dieselbe Preis-Entität kann mehrfach durchlaufen ("Netzbezug
            # Kosten" und "Vermiedene Kosten" nutzen denselben Netzbezug-
            # Preis) — ohne den in-Check würde ihr Label doppelt in der
            # Meldung auftauchen.
            if stale and label not in stale_labels:
                stale_labels.append(label)

        bus_in = 0.0
        erzeuger_sum = 0.0
        erzeuger_series_list: list[dict[float, float]] = []
        erzeuger_breakdown: list[dict] = []

        netzbezug_ids = grid_meters(config, "netzbezug")
        netzbezug_val = 0.0
        netzbezug_series: dict[float, float] = {}
        if netzbezug_ids:
            netzbezug_series, stale = grid_series("netzbezug")
            netzbezug_val = self._series_total(netzbezug_series)
            nodes.append({
                "name": tr("Netzbezug"), **grid_node_link("netzbezug"), "role": "source",
                "value": max(netzbezug_val, 0.0), "stale": stale,
                "label": config.get("netzbezug_name") or tr("Netzbezug"),
            })
            links.append({"source": tr("Netzbezug"), "target": hub_name, "value": max(netzbezug_val, 0.0)})
            bus_in += netzbezug_val

        for erz in config.get("erzeuger") or []:
            entity_id = erz.get("entity_id")
            if not entity_id:
                continue
            name = self._display_name(entity_id, erz.get("name", ""))
            series, stale = entity_series(entity_id)
            val = self._series_total(series)
            nodes.append({
                "name": name, "entity_id": entity_id, "role": "source",
                "value": max(val, 0.0), "stale": stale,
            })
            links.append({"source": name, "target": hub_name, "value": max(val, 0.0)})
            bus_in += val
            erzeuger_sum += val
            erzeuger_series_list.append(series)
            erzeuger_breakdown.append({"name": name, "value": round(max(val, 0.0), 3), "entity_id": entity_id})
            add_stale_issue(name, stale)

        # Mehrere Speicher gleichzeitig (z. B. Hausspeicher + separates
        # Balkonkraftwerk): jeder bekommt sein eigenes Node-Paar im Sankey
        # (analog zu Erzeuger/Verbraucher, kein eigenes Gruppierungs-Konzept
        # nötig — realistisch sind das 1-2 Speicher, nicht die vielen
        # Einzelgeräte, die bei Verbrauchern die Gruppen-Funktion nötig
        # machten). Energiemengen (Laden/Entladen) werden über alle Speicher
        # SUMMIERT; SOC (%) dagegen kapazitätsgewichtet GEMITTELT (siehe
        # _capacity_weighted_avg) — eine reine Summe ergäbe bei zwei Speichern
        # bis zu 200 %, ein unkapazitätsgewichteter Schnitt würde "einer
        # leer, einer voll" fälschlich als "50 %" ausweisen.
        speicher_list: list[dict] = config.get("speicher") or []
        speicher_entladen_val = 0.0
        speicher_laden_val = 0.0
        speicher_entladen_series_list: list[dict[float, float]] = []
        speicher_laden_series_list: list[dict[float, float]] = []
        # (Name, Entladung, Ladung) je Speicher — nur für die Plausibilitäts-
        # Prüfung weiter unten (Entladung darf Ladung nicht übersteigen),
        # dort pro Speicher statt nur aggregiert geprüft, damit ein einzelner
        # falsch zugeordneter Speicher nicht von einem unauffälligen Rest
        # verdeckt wird.
        speicher_per_entity: list[dict] = []
        # Parallel zu speicher_list (per Index, nicht per Name — Namen sind
        # frei vergeben und müssen nicht eindeutig sein) für die Ladung-Sink-
        # Knoten weiter unten, die erst nach Einspeisung/vor Grundlast
        # emittiert werden (Grundlast braucht die aggregierte Summe zuerst).
        speicher_laden_vals: list[float] = []
        soc_period_pairs: list[tuple[float, float]] = []
        soc_now_pairs: list[tuple[float, float]] = []
        soc_now_breakdown: list[dict] = []
        speicher_breakdown: list[dict] = []
        for sp in speicher_list:
            sp_name = sp.get("name") or tr("Speicher")
            sp_entladen_val = 0.0
            sp_laden_val = 0.0
            sp_entladen_series: dict[float, float] = {}
            sp_laden_series: dict[float, float] = {}
            if sp.get("entladen_entity_id"):
                sp_entladen_series, stale = entity_series(sp["entladen_entity_id"])
                sp_entladen_val = self._series_total(sp_entladen_series)
                speicher_entladen_series_list.append(sp_entladen_series)
                label = tr("{name} (Entladung)", name=sp_name)
                nodes.append({
                    "name": label, "entity_id": sp["entladen_entity_id"], "role": "source",
                    "kind": "storage_out",
                    "value": max(sp_entladen_val, 0.0), "stale": stale,
                })
                links.append({"source": label, "target": hub_name, "value": max(sp_entladen_val, 0.0)})
                bus_in += sp_entladen_val
                add_stale_issue(label, stale)
            if sp.get("laden_entity_id"):
                sp_laden_series, stale = entity_series(sp["laden_entity_id"])
                sp_laden_val = self._series_total(sp_laden_series)
                speicher_laden_series_list.append(sp_laden_series)
                add_stale_issue(tr("{name} (Ladung)", name=sp_name), stale)
            speicher_entladen_val += sp_entladen_val
            speicher_laden_val += sp_laden_val
            speicher_entry = {
                "name": sp_name, "entladen_val": sp_entladen_val, "laden_val": sp_laden_val,
                "has_both": bool(sp.get("laden_entity_id")) and bool(sp.get("entladen_entity_id")),
                "entity_ids": [eid for eid in (sp.get("laden_entity_id"), sp.get("entladen_entity_id")) if eid],
                # Für die Wirkungsgrad-Plausibilitätsprüfung weiter unten: wie
                # weit der Ladestand SELBST im Fenster gesunken ist (kWh) —
                # nur gesetzt, wenn SOC-Sensor + Kapazität vorliegen und
                # mindestens zwei Messpunkte im Fenster liegen (siehe die
                # soc_entity_id-Auswertung unten).
                "soc_delta_kwh": None,
                "capacity_kwh": None,
                "laden_series": sp_laden_series, "entladen_series": sp_entladen_series,
            }
            speicher_per_entity.append(speicher_entry)
            speicher_laden_vals.append(sp_laden_val)
            if len(speicher_list) > 1 and (sp_entladen_val or sp_laden_val):
                speicher_breakdown.append({"name": sp_name, "value": round(sp_laden_val - sp_entladen_val, 3)})

            # Einmal aufgelöst und im dict zwischengespeichert (Entität ODER
            # fester Wert, siehe _resolve_speicher_capacity) — die drei
            # weiteren Stellen unten (SOC-Kapazitätssumme, SOC-Trend-
            # Gewichtung, Wirkungsgrad-Delta) lesen denselben Wert, statt die
            # Entität je Stelle erneut abzufragen.
            capacity_kwh = self._resolve_speicher_capacity(sp, now, read_cache)
            sp["_resolved_capacity_kwh"] = capacity_kwh
            speicher_entry["capacity_kwh"] = capacity_kwh
            weight = capacity_kwh if capacity_kwh else 1.0
            if sp.get("soc_entity_id"):
                # SOC ist ein Gauge (%), nicht Zähler — "auto" ist hier der
                # Perioden-Durchschnitt, ein plausibler Kompakt-Wert für die KPI.
                soc_series, _stale = entity_series(sp["soc_entity_id"])
                # Perioden-Ø aus einer Serie OHNE Verfeinerung (refine=False): Sonst ersetzt die Tages-/Stunden-
                # aufschlüsselung den letzten Bucket, und der laufende Monat/das laufende Jahr zählte mit vielen
                # schmalen Buckets neben den breiten vollen (Code-Review D-M4). Zusätzlich nach Bucket-Dauer gewichtet.
                soc_mean_series, _ = self._entity_series(
                    sp["soc_entity_id"], range_key, offset, now, read_cache, continuous=continuous, refine=False,
                )
                if soc_mean_series:
                    soc_times = sorted(soc_mean_series)
                    soc_end_ts = min(window_end, now).timestamp()
                    soc_widths = [
                        max((soc_times[i + 1] if i + 1 < len(soc_times) else soc_end_ts) - ts, 0.0)
                        for i, ts in enumerate(soc_times)
                    ]
                    soc_total_width = sum(soc_widths)
                    soc_mean = (
                        sum(soc_mean_series[ts] * width for ts, width in zip(soc_times, soc_widths)) / soc_total_width
                        if soc_total_width > 0 else sum(soc_mean_series.values()) / len(soc_mean_series)
                    )
                    soc_period_pairs.append((soc_mean, weight))
                # Erster/letzter Messpunkt im FENSTER (nicht der Perioden-Ø
                # oben) — derselbe Ansatz wie in _compute_speicher_efficiency,
                # nur für das aktuell angezeigte Fenster statt die gesamte
                # Historie, siehe Nutzung bei speicher_entladen_exceeds_names.
                if capacity_kwh and len(soc_series) >= 2:
                    soc_start = soc_series[min(soc_series)]
                    soc_end = soc_series[max(soc_series)]
                    speicher_entry["soc_delta_kwh"] = (soc_end - soc_start) / 100.0 * capacity_kwh
                # Aktueller (Jetzt-)Füllstand, unabhängig vom gewählten
                # Zeitraum — der Perioden-Ø oben kann bei Monat/Jahr deutlich
                # vom tatsächlichen Stand gerade eben abweichen.
                # index.get_entity()["last_value"] wäre die billigere Variante
                # (kein Datei-Zugriff), ist aber NICHT zuverlässig: die Spalte
                # wird nur bei laufender Live-Ingestion gepflegt, nicht bei
                # per reconcile() neu aufgebauten Metadaten (z. B. nach
                # Reparatur/Bulk-Import) — dort bleibt last_value trotz
                # vorhandener Daten None. _boundary_value() liest stattdessen
                # den tatsächlich letzten Rohwert aus Hot-Buffer/Archiv.
                raw_value = query_mod._boundary_value(  # noqa: SLF001 — siehe Modul-Docstring
                    self.deps.data_dir, sp["soc_entity_id"], now.timestamp() + 1, self.deps.tz, read_cache, index=self.deps.index,
                )
                if raw_value is not None:
                    soc_now_pairs.append((raw_value, weight))
                    soc_now_breakdown.append({
                        "name": sp_name, "soc": round(raw_value, 1),
                        "kwh": round(raw_value / 100 * capacity_kwh, 1) if capacity_kwh else None,
                    })

        speicher_entladen_series = (
            self._series_merge(*speicher_entladen_series_list) if speicher_entladen_series_list else {}
        )
        speicher_laden_series = self._series_merge(*speicher_laden_series_list) if speicher_laden_series_list else {}

        speicher_soc = round(self._capacity_weighted_avg(soc_period_pairs), 1) if soc_period_pairs else None
        speicher_soc_now = round(self._capacity_weighted_avg(soc_now_pairs), 1) if soc_now_pairs else None
        # % ist die primäre, immer verständliche Einheit; die kWh-Entsprechung
        # nur als Zusatz, wenn für ALLE Speicher mit SOC eine Kapazität
        # hinterlegt ist — bei nur teilweise bekannten Kapazitäten wäre die
        # Summe sonst irreführend niedrig (fehlende Speicher zählen nicht mit,
        # ihr SOC ging aber mit Gewicht 1 in den Schnitt oben ein).
        speicher_soc_capacity_total = sum(
            sp.get("_resolved_capacity_kwh") or 0.0 for sp in speicher_list if sp.get("soc_entity_id")
        )
        speicher_soc_capacity_complete = all(
            sp.get("_resolved_capacity_kwh") for sp in speicher_list if sp.get("soc_entity_id")
        )
        speicher_soc_kwh = (
            round(speicher_soc / 100 * speicher_soc_capacity_total, 1)
            if speicher_soc is not None and speicher_soc_capacity_complete and speicher_soc_capacity_total
            else None
        )
        speicher_soc_now_kwh = (
            round(speicher_soc_now / 100 * speicher_soc_capacity_total, 1)
            if speicher_soc_now is not None and speicher_soc_capacity_complete and speicher_soc_capacity_total
            else None
        )

        # (Der Speicher-SOC-Trend fürs Popup steht jetzt in compute_trends() —
        # siehe dort, warum die vier Ring-Trends nicht mehr bei jedem
        # Perioden-Wechsel mitberechnet werden.)

        # PV-Prognose: dieselbe "aktueller Rohwert statt Perioden-Query"-Logik
        # wie beim Jetzt-Füllstand oben — eine Prognose-Entität (z. B.
        # Forecast.Solar "Geschätzte Energieerzeugung – Resttag") liefert
        # einen einzigen, ständig aktualisierten kWh-Wert, keine über Tag/
        # Monat/Jahr aggregierbare Zeitreihe. Bewusst kein fester Fallback-
        # Wert wie bei Kosten/CO2 — eine Prognose lässt sich nicht sinnvoll
        # als fixe Zahl eintragen.
        prognose = config.get("prognose") or {}
        prognose_rest_heute = None
        prognose_morgen = None
        if prognose.get("rest_heute_entity_id"):
            raw_value = query_mod._boundary_value(  # noqa: SLF001 — siehe Modul-Docstring
                self.deps.data_dir, prognose["rest_heute_entity_id"], now.timestamp() + 1, self.deps.tz, read_cache, index=self.deps.index,
            )
            if raw_value is not None:
                prognose_rest_heute = round(raw_value, 1)
        if prognose.get("morgen_entity_id"):
            raw_value = query_mod._boundary_value(  # noqa: SLF001 — siehe Modul-Docstring
                self.deps.data_dir, prognose["morgen_entity_id"], now.timestamp() + 1, self.deps.tz, read_cache, index=self.deps.index,
            )
            if raw_value is not None:
                prognose_morgen = round(raw_value, 1)

        speicher_efficiency = None
        speichers_with_both = [sp for sp in speicher_list if sp.get("laden_entity_id") and sp.get("entladen_entity_id")]
        if not (continuous or skip_quality) and speichers_with_both:
            speicher_efficiency = self._speicher_efficiency(speichers_with_both, now, read_cache)

        # Verbraucher hängen im Sankey je nach Gruppen-Zuordnung ein- oder
        # zweistufig am Bus: mit Gruppe Bus -> Gruppenname (Summe der
        # Gruppen-Mitglieder) -> einzelnes Gerät; ohne Gruppe direkt
        # Bus -> Gerät, wie Erzeuger/Einspeisung. Ersetzt den früheren
        # einzelnen "Verbraucher"-Sammelknoten für ALLE Geräte: der lag bei
        # sehr ungleichen Größenordnungen (ein Klumpen neben Einspeisung/
        # Grundlast) sichtbar quer zu ECharts' Sankey-Layout und erzeugte
        # unruhige, sich kreuzende Bänder. Mehrere, vom Nutzer frei benannte
        # Gruppen liegen typischerweise näher an der Größenordnung ihrer
        # Geschwisterknoten. Gruppen werden nach absteigendem Gesamtwert
        # sortiert (größte zuerst) — reduziert Kreuzungen zusätzlich. Der
        # Farbmix (blend) sitzt nur auf Bus -> Gruppe bzw. Bus -> Gerät
        # (ungruppiert); Gruppe -> Gerät nutzt den normalen Verlaufs-Farbton,
        # da sich "wie grün" nicht sinnvoll weiter auf einzelne Geräte
        # herunterbrechen lässt (dieselbe Begründung wie bei Grundlast).
        #
        # Kollisionshinweis: ein Gruppenname, der zufällig mit einem anderen
        # Knoten übereinstimmt (Bus-Name, "Grundlast", "Einspeisung", ein
        # anderer Rollen-Name), würde im Sankey denselben Knoten teilen —
        # bewusst nicht validiert (sehr unwahrscheinlich, kein Datenverlust,
        # nur ein optisch verwirrender Sankey).
        # Auffälligkeiten (Schwellenwert-Färbung): wie bei den Trend-Popups
        # nur für die tatsächlich angezeigte Periode nötig, nicht für die
        # verworfenen Vergleichs-/Heatmap-Hilfsaufrufe — sonst würde sich die
        # zusätzliche Baseline-Abfrage je Verbraucher (ANOMALIE_BASELINE_PERIODS
        # Perioden zurück) mit jedem dieser Aufrufe vervielfachen. Bewusst nur
        # für Verbraucher/Gruppen, NICHT für Grundlast — die ist ein
        # rechnerischer Rest ohne eigenen Sensor; ihre Baseline würde eine
        # komplette Bus-Bilanz je Vergleichsperiode neu berechnen (alle
        # Quellen erneut abfragen) und wäre damit der mit Abstand teuerste
        # Teil, für einen Wert, den man ohnehin nicht gezielt "reparieren"
        # kann.
        anomalie_schwelle = config.get("anomalie_schwelle") or "50"
        anomalie_active = not (continuous or skip_quality) and anomalie_schwelle != "off"
        anomalie_factor = 1 + int(anomalie_schwelle) / 100 if anomalie_active else None
        anomalien: list[dict] = []

        # Vergleichsperioden EINMAL bestimmen statt je Verbraucher: die
        # Zeitstempel hängen nur an range_key/offset, nicht an der Entität.
        anomalie_coarser = _COARSER_RANGE.get(range_key)
        anomalie_step = ANOMALIE_BASELINE_STEP.get(range_key, 1)
        # Beim Monat zählen nur Vorjahre MIT Daten; wo es keins gibt, fällt der Vergleich auf
        # die unmittelbar vorangehenden Perioden zurück (Schritt 1).
        anomalie_has_fallback = range_key in ANOMALIE_BASELINE_FALLBACK_RANGES

        def _baseline_plan(step: int) -> tuple[list[float], list[int]]:
            """Anfangszeitpunkte der Vergleichsperioden und die gröberen Abfragefenster, die sie abdecken."""
            starts: list[float] = []
            coarse_offsets: list[int] = []
            now_local = now.astimezone(self.deps.tz)
            for i in range(1, ANOMALIE_BASELINE_PERIODS + 1):
                period_start, _pw_end, _pp_end = query_mod._window(  # noqa: SLF001 — siehe Modul-Docstring
                    range_key, now_local, offset - i * step,
                )
                starts.append(period_start.timestamp())
            if anomalie_coarser:
                # Welche groben Fenster decken diese Zeitstempel ab? Meist genau
                # eines — an einer Monats-/Jahresgrenze zwei (die letzten drei
                # Tage am 2. eines Monats liegen in zwei Monaten).
                for start in starts:
                    # Bei "Stunde" liegt der Vergleich bis zu drei Tage zurück, dazu der Versatz
                    # der angezeigten Stunde selbst — das grobe Fenster muss so weit reichen.
                    for coarse_offset in range(0, -(ANOMALIE_BASELINE_PERIODS + 4 + (abs(offset) // step if step > 1 else 0)), -1):
                        cw_start, cw_end, _cp_end = query_mod._window(  # noqa: SLF001
                            anomalie_coarser, now_local, coarse_offset,
                        )
                        if cw_start.timestamp() <= start < cw_end.timestamp():
                            if coarse_offset not in coarse_offsets:
                                coarse_offsets.append(coarse_offset)
                            break
            return starts, coarse_offsets

        anomalie_plan: tuple[list[float], list[int]] = ([], [])
        anomalie_fallback_plan: tuple[list[float], list[int]] = ([], [])
        if anomalie_active:
            anomalie_plan = _baseline_plan(anomalie_step)
            if anomalie_has_fallback:
                anomalie_fallback_plan = _baseline_plan(1)

        def _baseline_from(entity_id: str, plan: tuple[list[float], list[int]], step: int, only_with_data: bool) -> float | None:
            starts, coarse_offsets = plan
            """Mittel der letzten ANOMALIE_BASELINE_PERIODS Vergleichsperioden (Abstand: ANOMALIE_BASELINE_STEP).

            Beim Monat sind das die gleichen Monate der Vorjahre; nur Jahre MIT Daten zählen
            (ein fehlendes Jahr als 0 würde den Schnitt senken und bei jeder jungen Installation
            Fehlalarme auslösen). Hat die Entität kein Vorjahr, gilt der Schnitt der letzten drei
            Monate (Plan ``fallback``).

            Aus einer (selten zwei) gröberen Abfrage abgelesen statt je Periode
            einzeln gestellt — gemessen 15 % eines Requests für einen Wert, der
            drei Zahlen braucht. Über 1092 Vergleiche (Demo-Daten und echtes
            Archiv, vier Zeiträume, Offsets 0 bis -12) liefert das exakt
            dieselben Werte bei 38 % der Abfragen.

            Bewusst query_series() statt _entity_series(): Letzteres ersetzt bei
            offset=0 den letzten Bucket durch eine feinere Aufschlüsselung und
            löscht dafür max(series). Bei einer Entität, die vor Monaten
            aufgehört hat zu senden, ist das NICHT die laufende Periode, sondern
            ihr letzter Datenmonat — also womöglich genau eine der gesuchten
            Vergleichsperioden. Genau daran ist der erste Anlauf gescheitert
            (bis zu 456 kWh Abweichung an echten Daten).
            """
            if not coarse_offsets:
                # Kein gröberer Zeitraum hinterlegt (Tag, Woche, Jahr; siehe
                # _COARSER_RANGE) — dann je Periode einzeln, dort gemessen
                # günstiger als eine gröbere Abfrage.
                serien = [
                    self._entity_series(entity_id, range_key, offset - i * step, now, read_cache)[0]
                    for i in range(1, ANOMALIE_BASELINE_PERIODS + 1)
                ]
                values = [self._series_total(serie) for serie in serien if serie or not only_with_data]
                return sum(values) / len(values) if values else None
            buckets: dict[float, float] = {}
            with_data: set[float] = set()
            anomalie_entity = self.deps.index.get_entity(entity_id)
            anomalie_scale = energy_unit_scale(anomalie_entity["unit"]) if anomalie_entity is not None else 1.0
            for coarse_offset in coarse_offsets:
                result = query_mod.query_series(
                    self.deps.data_dir, self.deps.index, entity_id, anomalie_coarser,
                    self.deps.tz, now, offset=coarse_offset, read_cache=read_cache,
                )
                for point in result["points"]:
                    buckets[point["ts"]] = (point["value"] or 0.0) * anomalie_scale
                    if point["value"] is not None:
                        with_data.add(point["ts"])
            # round() wie _series_total(), damit beide Wege bis auf die letzte
            # Stelle dasselbe ergeben. Ein fehlender Bucket ist 0 — genau das
            # liefert die Einzelabfrage für eine Periode ohne Daten auch.
            values = [
                round(buckets.get(start, 0.0), 3) for start in starts
                if not only_with_data or start in with_data
            ]
            return sum(values) / len(values) if values else None

        def _anomaly_baseline(entity_id: str) -> float | None:
            baseline = _baseline_from(entity_id, anomalie_plan, anomalie_step, anomalie_has_fallback)
            if baseline is None and anomalie_has_fallback:
                baseline = _baseline_from(entity_id, anomalie_fallback_plan, 1, False)
            return baseline

        verbraucher_sum = 0.0
        verbraucher_display_sum = 0.0
        verbraucher_series_list: list[dict[float, float]] = []
        verbraucher_breakdown: list[dict] = []
        # Bucket-Serien je Verbraucher (+ später Grundlast) für die
        # Kosten-Spalte in der Verbraucheranteile-Tabelle — Name als Schlüssel
        # statt Index, weil verbraucher_breakdown weiter unten sortiert wird.
        verbraucher_series_by_name: dict[str, dict[float, float]] = {}
        # Dieselben Serien je Entität: Anzeigenamen müssen nicht eindeutig sein, die Entität ist es.
        # Das Popup (with_detail) schlägt Entitätszeilen darüber nach, damit keine Serie still von einer
        # gleichnamigen überschrieben wird.
        verbraucher_series_by_entity: dict[str, dict[float, float]] = {}
        # Woraus sich die Serie einer Zeile zusammensetzt, damit die Kosten sie aus
        # Stundenreihen nachbauen können: ("entity", id), ("rest", id, [Kind-ids]),
        # ("group", [Namen]) oder ("grundlast",).
        # Schlüssel: die Entität (Entitätszeilen), "rest:<Zähler>" (Rest hinter einem Zwischenzähler) oder der
        # Name (Gruppen, Grundlast). Anzeigenamen sind nicht eindeutig (zwei „Steckdose“), die Entität schon.
        verbraucher_rezept: dict[str, tuple] = {}
        gruppen_totals: dict[str, float] = {}
        gruppen_baseline_totals: dict[str, float] = {}
        # Eine Gruppe mit nur EINEM Mitglied ist keine Gruppierung, sondern eine
        # Umbenennung: im Sankey entstand daraus eine zusätzliche Ebene mit
        # einem Knoten, durch den derselbe Wert unverändert hindurchfloss
        # ("Mobilität" -> "Wallbox", beide 44,9 kWh). Das kostete eine ganze
        # Spalte Breite für ein langes, flaches Band ohne Aussage und drückte
        # alle echten Verzweigungen zusammen. Solche Mitglieder hängen deshalb
        # direkt am Bus, genau wie ein Gerät ohne Gruppe — die Gruppe bleibt in
        # der Konfiguration bestehen und wirkt wieder, sobald ein zweites Gerät
        # dazukommt. Gezählt wird über die KONFIGURATION, nicht über die Werte
        # dieser Periode: eine Gruppe mit drei Geräten, von denen gerade nur
        # eines lief, bleibt eine Gruppe (dieselbe Begründung wie beim
        # ungefilterten Zählen für die Tooltip-Anteile).
        gruppen_mitglieder: dict[str, int] = {}
        for verbraucher in config.get("verbraucher") or []:
            if not verbraucher.get("entity_id"):
                continue
            gruppe_name_cfg = (verbraucher.get("gruppe") or "").strip()
            if gruppe_name_cfg:
                gruppen_mitglieder[gruppe_name_cfg] = gruppen_mitglieder.get(gruppe_name_cfg, 0) + 1
        verbraucher_rows = config.get("verbraucher") or []
        kinder_je_zaehler, kind_ids = cascade_structure(verbraucher_rows)
        zaehler_ueberschreitung: list[tuple[str, float, float]] = []

        def build_row(verbraucher: dict, name: str, gruppe: str | None, blend: bool) -> tuple:
            """Serie, Wert und Sankey-Knoten EINES Verbrauchers samt Auffälligkeits-Prüfung."""
            entity_id = verbraucher["entity_id"]
            series, stale = entity_series(entity_id)
            val = self._series_total(series)
            display_val = max(val, 0.0)
            node = {
                "name": name, "entity_id": entity_id, "role": "sink",
                "value": display_val, "stale": stale,
                # Hängt das Gerät direkt am Bus (ohne Gruppe, oder weil seine
                # Ein-Mitglied-Gruppe oben aufgelöst wurde), bekommt seine Bahn
                # den PV/Netz-Mischton — genau wie Gruppen und Grundlast. Die
                # Begründung im Kommentar oben gilt symmetrisch: nach der
                # Vermischung am Bus lässt sich "wie grün" nicht mehr auf
                # einzelne Verbraucher zurückrechnen, für ein einzelnes Gerät so
                # wenig wie für eine Gruppe. Ohne dieses Flag hing die Farbe
                # eines Geräts davon ab, ob es zufällig gruppiert ist — eine
                # reine Darstellungsfrage hätte damit die Bedeutung der Farbe
                # bestimmt. Innerhalb einer Gruppe (Gruppe -> Gerät) oder hinter
                # einem Zwischenzähler bleibt es beim normalen Verlaufs-Farbton,
                # dort trägt bereits die Bahn davor den Mischton.
                **({"blend": True} if blend else {}),
            }
            if anomalie_active:
                # Baseline == 0 (Gerät lief in keiner der Vergleichsperioden)
                # bewusst nicht bewertet — sonst würde ein Gerät, das schlicht
                # nicht jeden Tag läuft (Waschmaschine), bei praktisch jedem
                # normalen Lauf als "unendlich % über dem Schnitt" markiert.
                baseline = _anomaly_baseline(entity_id)
                if gruppe and baseline is not None:
                    gruppen_baseline_totals[gruppe] = gruppen_baseline_totals.get(gruppe, 0.0) + baseline
                if baseline and display_val > baseline * anomalie_factor and display_val - baseline >= ANOMALIE_MIN_ABSTAND_KWH:
                    pct = round((display_val / baseline - 1) * 100)
                    node["anomaly"] = True
                    node["anomaly_pct"] = pct
                    node["anomaly_baseline"] = round(baseline, 3)
                    if not gruppe:
                        anomalien.append({
                            "name": name, "entity_id": entity_id, "value": round(display_val, 3),
                            "baseline": round(baseline, 3), "pct": pct,
                        })
            add_stale_issue(name, stale)
            return series, val, display_val, node

        for verbraucher in verbraucher_rows:
            entity_id = verbraucher.get("entity_id")
            if not entity_id or entity_id in kind_ids:
                continue  # Kinder entstehen unten, innerhalb ihres Zwischenzählers
            name = self._display_name(entity_id, verbraucher.get("name", ""))
            gruppe = (verbraucher.get("gruppe") or "").strip() or None
            if gruppe and gruppen_mitglieder.get(gruppe, 0) < 2:
                gruppe = None
            anomalien_vorher = len(anomalien)
            series, val, display_val, node = build_row(verbraucher, name, gruppe, blend=gruppe is None)
            verbraucher_rezept[entity_id] = ("entity", entity_id)
            kinder = kinder_je_zaehler.get(entity_id, [])
            kind_eintraege: list[dict] = []
            if kinder:
                # Zwischenzähler: sein Wert enthält die Geräte dahinter bereits. Für die Bilanz zählt
                # nur er selbst (unten verbraucher_sum += val), die Kinder sind Aufschlüsselung.
                # Der Rest ist Zähler minus Geräte, je Bucket auf 0 gekappt wie die Grundlast.
                kinder_summe = 0.0
                kinder_mehrverbrauch = 0.0
                kinder_serien: list[dict[float, float]] = []
                for kind in kinder:
                    kind_name = self._display_name(kind["entity_id"], kind.get("name", ""))
                    kind_series, kind_val, kind_display, kind_node = build_row(kind, kind_name, None, blend=False)
                    links.append({"source": name, "target": kind_name, "value": kind_display})
                    kind_eintraege.append({
                        "name": kind_name, "value": round(kind_display, 3), "entity_id": kind["entity_id"],
                        "parent": name,
                    })
                    nodes.append(kind_node)
                    verbraucher_series_by_name[kind_name] = kind_series
                    verbraucher_series_by_entity[kind["entity_id"]] = kind_series
                    verbraucher_rezept[kind["entity_id"]] = ("entity", kind["entity_id"])
                    kinder_summe += kind_display
                    kinder_serien.append(kind_series)
                    if kind_node.get("anomaly"):
                        kinder_mehrverbrauch += kind_display - kind_node["anomaly_baseline"]
                # Der Zwischenzähler enthält seine Geräte: steigt eines davon, steigt er mit.
                # Erklären die auffälligen Geräte mindestens die Hälfte seines eigenen
                # Mehrverbrauchs, ist es EIN Befund (das Gerät), nicht zwei. Die Hälfte statt
                # "alles", weil der Zähler auch durch den Rest ohne eigenen Sensor steigen
                # kann — das bliebe sonst unsichtbar. Der Sankey-Knoten behält seine Färbung.
                if len(anomalien) > anomalien_vorher and anomalien[anomalien_vorher]["name"] == name:
                    eigener = anomalien[anomalien_vorher]
                    if kinder_mehrverbrauch >= (eigener["value"] - eigener["baseline"]) / 2:
                        del anomalien[anomalien_vorher]
                if kinder_summe > display_val + 0.05:
                    zaehler_ueberschreitung.append((name, round(kinder_summe, 2), round(display_val, 2)))
                    display_val = kinder_summe
                    node["value"] = display_val
                rest = max(display_val - kinder_summe, 0.0)
                rest_name = tr("{name}, übrige Verbraucher", name=name)
                rest_series = {
                    ts: max(value, 0.0)
                    for ts, value in self._series_merge(
                        series, *kinder_serien, factors=[1.0] + [-1.0] * len(kinder_serien)
                    ).items()
                }
                if rest > 0:
                    nodes.append({"name": rest_name, "role": "sink", "value": round(rest, 3)})
                    links.append({"source": name, "target": rest_name, "value": round(rest, 3)})
                kind_eintraege.sort(key=lambda item: item["value"], reverse=True)
                if rest > 0:
                    kind_eintraege.append({
                        "name": rest_name, "value": round(rest, 3), "parent": name, "rest": True,
                        "series_key": f"rest:{entity_id}",
                    })
                verbraucher_series_by_name[rest_name] = rest_series
                verbraucher_series_by_entity[f"rest:{entity_id}"] = rest_series
                verbraucher_rezept[f"rest:{entity_id}"] = ("rest", entity_id, [kind["entity_id"] for kind in kinder])
            nodes.append(node)
            if gruppe:
                links.append({"source": gruppe, "target": name, "value": display_val})
                gruppen_totals[gruppe] = gruppen_totals.get(gruppe, 0.0) + display_val
            else:
                links.append({"source": hub_name, "target": name, "value": display_val})
            verbraucher_sum += val
            verbraucher_display_sum += display_val
            verbraucher_series_list.append(series)
            verbraucher_breakdown.append({
                "name": name, "value": round(display_val, 3), "entity_id": entity_id, "gruppe": gruppe,
                **({"kind": "meter"} if kinder else {}),
            })
            verbraucher_breakdown.extend(kind_eintraege)
            verbraucher_series_by_name[name] = series
            verbraucher_series_by_entity[entity_id] = series
        if config.get("verbraucheranteile_gruppieren"):
            # Verbraucheranteile-Tabelle optional nach Gruppe: dieselbe (bereits
            # auf >=2 Mitglieder gefilterte) gruppe wie im Sankey oben. Die
            # Gruppe ist eine Summenzeile OBEN, ihre Mitglieder hängen mit
            # parent=Gruppe darunter — wie die Geräte hinter einem Zwischenzähler,
            # statt in der Gruppenzeile zu verschwinden. Ein Zwischenzähler in der
            # Gruppe ist ein Mitglied wie jedes andere; seine Geräte behalten ihren
            # parent (den Zähler) und rücken eine Ebene tiefer. Der Gruppenwert
            # ist die Summe der MITGLIEDER (Zähler inklusive seiner Geräte), nie
            # zusätzlich der Geräte — sonst zählten sie doppelt. Bucket-Serien
            # werden mitgemerged, damit die Kosten-Spalte weiter unten
            # (verbraucher_series_by_name) die Gruppenzeile bucket-genau bewertet.
            grouped_values: dict[str, float] = {}
            grouped_series: dict[str, list[dict[float, float]]] = {}
            grouped_members: dict[str, list[str]] = {}
            grouped_order: list[str] = []
            for item in verbraucher_breakdown:
                gruppe_name = item.get("gruppe")
                if item.get("parent") or not gruppe_name:
                    continue
                if gruppe_name not in grouped_values:
                    grouped_values[gruppe_name] = 0.0
                    grouped_series[gruppe_name] = []
                    grouped_members[gruppe_name] = []
                    grouped_order.append(gruppe_name)
                grouped_values[gruppe_name] += item["value"]
                # Entitätszeilen über die Entität nachschlagen: zwei Mitglieder mit gleichem Anzeigenamen
                # würden sonst dieselbe (letzte) Serie bekommen.
                member_entity = item.get("entity_id")
                grouped_series[gruppe_name].append(
                    verbraucher_series_by_entity.get(member_entity) if member_entity
                    else verbraucher_series_by_name.get(item["name"], {})
                )
                grouped_members[gruppe_name].append(member_entity or item["name"])
                item["parent"] = gruppe_name
            for gruppe_name in grouped_order:
                verbraucher_series_by_name[gruppe_name] = self._series_merge(*grouped_series[gruppe_name])
                verbraucher_rezept[gruppe_name] = ("group", grouped_members[gruppe_name])
                verbraucher_breakdown.append(
                    {"name": gruppe_name, "value": round(grouped_values[gruppe_name], 3), "kind": "group"}
                )
        for gruppe_name in sorted(gruppen_totals, key=gruppen_totals.get, reverse=True):  # type: ignore[arg-type]
            total = gruppen_totals[gruppe_name]
            if total <= 0:
                continue
            gruppe_node = {"name": gruppe_name, "role": "sink", "blend": True, "value": round(total, 3)}
            if anomalie_active:
                gruppe_baseline = gruppen_baseline_totals.get(gruppe_name)
                if (
                    gruppe_baseline and total > gruppe_baseline * anomalie_factor
                    and total - gruppe_baseline >= ANOMALIE_MIN_ABSTAND_KWH
                ):
                    pct = round((total / gruppe_baseline - 1) * 100)
                    gruppe_node["anomaly"] = True
                    gruppe_node["anomaly_pct"] = pct
                    gruppe_node["anomaly_baseline"] = round(gruppe_baseline, 3)
                    anomalien.append({
                        "name": gruppe_name, "value": round(total, 3),
                        "baseline": round(gruppe_baseline, 3), "pct": pct,
                    })
            nodes.append(gruppe_node)
            links.append({"source": hub_name, "target": gruppe_name, "value": round(total, 3)})
        anomalien.sort(key=lambda a: a["pct"], reverse=True)

        einspeisung_ids = grid_meters(config, "einspeisung")
        einspeisung_val = 0.0
        einspeisung_series: dict[float, float] = {}
        if einspeisung_ids:
            einspeisung_series, stale = grid_series("einspeisung")
            einspeisung_val = self._series_total(einspeisung_series)
            nodes.append({
                "name": tr("Einspeisung"), **grid_node_link("einspeisung"), "role": "sink",
                "value": max(einspeisung_val, 0.0), "stale": stale,
                "label": config.get("einspeisung_name") or tr("Einspeisung"),
            })
            links.append({"source": hub_name, "target": tr("Einspeisung"), "value": max(einspeisung_val, 0.0)})

        for sp, sp_laden_val in zip(speicher_list, speicher_laden_vals):
            if not sp.get("laden_entity_id"):
                continue
            sp_name = sp.get("name") or tr("Speicher")
            label = tr("{name} (Ladung)", name=sp_name)
            nodes.append({
                "name": label, "entity_id": sp["laden_entity_id"], "role": "sink",
                "kind": "storage_in",
                "value": max(sp_laden_val, 0.0), "stale": False,
            })
            links.append({"source": hub_name, "target": label, "value": max(sp_laden_val, 0.0)})

        # Grundlast ist der algebraische Rest, kein eigener Sensor — negativ
        # bedeutet: Verbraucher+Einspeisung+Speicherladung übersteigen den Bus,
        # physikalisch unmöglich und damit das eigentliche Bilanz-Warnsignal
        # (falsches Vorzeichen, doppelt gezählter Sensor, o. ä.).
        grundlast = bus_in - verbraucher_sum - einspeisung_val - speicher_laden_val
        grundlast_negative = grundlast < -max(GRUNDLAST_TOLERANZ_KWH, bus_in * GRUNDLAST_TOLERANZ_ANTEIL)
        grundlast_display = max(grundlast, 0.0)
        nodes.append({"name": tr("Grundlast"), "role": "sink", "blend": True, "value": round(grundlast_display, 3)})
        links.append({"source": hub_name, "target": tr("Grundlast"), "value": round(grundlast_display, 3)})

        nodes.insert(0, {"name": hub_name, "role": "bus", "value": round(max(bus_in, 0.0), 3)})

        # Anteil "grüner" (nicht aus dem Netz stammender) Energie am Bus —
        # EIN Wert für die ganze Periode (nicht je Verbraucher, das ließe
        # sich nach der Vermischung am Bus nicht mehr zurückrechnen), färbt
        # im Frontend die Flüsse Bus→Verbraucher/Grundlast als PV/Netz-
        # Farbverlauf statt einer Einheitsfarbe (siehe renderChart()).
        green_ratio = None
        if bus_in > 0:
            green_ratio = round(max(0.0, min(1.0, (bus_in - max(netzbezug_val, 0.0)) / bus_in)), 3)

        erzeugung_total = round(erzeuger_sum, 3)
        verbrauch_total = round(verbraucher_sum + grundlast_display, 3)
        netzbezug_total = round(max(netzbezug_val, 0.0), 3)
        einspeisung_total = round(max(einspeisung_val, 0.0), 3)

        # Autarkiegrad: welcher Anteil des Verbrauchs kam NICHT aus dem Netz.
        # Eigenverbrauchsquote: welcher Anteil der Erzeugung wurde selbst
        # verbraucht (nicht eingespeist). Die beiden Standard-Kennzahlen aus
        # HA's eigenem Energy-Dashboard — bewusst aus den ohnehin schon
        # berechneten KPI-Summen abgeleitet, kein eigener Datenpfad. Auf
        # 0..100 gedeckelt (Rundungs-/Vorzeichenrauschen bei sehr kleinen
        # Summen könnte sonst leicht über/unter die plausible Spanne rutschen).
        autarkie = None
        if verbrauch_total > 0:
            autarkie = round(max(0.0, min(1.0, 1 - netzbezug_total / verbrauch_total)) * 100, 1)
        eigenverbrauch = None
        if erzeugung_total > 0:
            eigenverbrauch = round(max(0.0, min(1.0, (erzeugung_total - einspeisung_total) / erzeugung_total)) * 100, 1)

        # (Autarkie-/Eigenverbrauch-Trend fürs Popup: siehe compute_trends().)

        # Verbraucheranteile: dieselben Verbraucher-Werte wie im Sankey, plus
        # Grundlast als gleichwertiger Eintrag (beide zusammen ergeben immer
        # genau die Verbrauch-KPI-Summe) — sortiert nach Anteil, größter zuerst.
        verbraucher_breakdown.append({"name": tr("Grundlast"), "value": round(grundlast_display, 3)})
        for item in verbraucher_breakdown:
            item["share"] = round(item["value"] / verbrauch_total * 100, 1) if verbrauch_total > 0 else None
        # Oberste Ebene nach Wert; darunter (eingerückt per "level") die Mitglieder einer Gruppe nach Wert,
        # bzw. hinter einem Zwischenzähler seine Geräte (Wert absteigend) und zuletzt der Rest, genau in der
        # Reihenfolge, in der sie berechnet wurden.
        kinder_je_eltern: dict[str, list[dict]] = {}
        for item in verbraucher_breakdown:
            if item.get("parent"):
                kinder_je_eltern.setdefault(item["parent"], []).append(item)
        oberste = [item for item in verbraucher_breakdown if not item.get("parent")]
        oberste.sort(key=lambda item: item["value"], reverse=True)
        verbraucher_breakdown = []

        def _emit_breakdown(item: dict, level: int) -> None:
            item["level"] = level
            verbraucher_breakdown.append(item)
            kinder = kinder_je_eltern.get(item["name"], [])
            if item.get("kind") == "group":
                kinder = sorted(kinder, key=lambda kind: kind["value"], reverse=True)
            for kind in kinder:
                _emit_breakdown(kind, level + 1)

        for item in oberste:
            _emit_breakdown(item, 0)

        # Versorgungsanteile: Pendant zu Verbraucheranteile für die
        # Angebotsseite — Erzeuger bleiben mit ihrem VOLLEN Ertrag stehen
        # (Nutzerwunsch: der volle Ertrag eines Erzeugers, z. B. eines
        # Balkonkraftwerks mit eigenem Speicher, soll sichtbar bleiben, auch
        # wenn ein Teil davon in dessen Speicher statt direkt ins Haus
        # fließt). Ein Speicher taucht hier deshalb NICHT als Bruttowert
        # ("Speicherentladung") auf, sondern als EIN Netto-Posten
        # "Speichernutzung" (Entladen minus Laden) — kann negativ sein
        # (Periode überwiegend geladen statt entladen). Ohne das würde die
        # Summe dieser Kachel den vollen Erzeuger-Ertrag als "Versorgung"
        # ausweisen, obwohl ein Teil davon noch im Speicher steckt statt
        # beim Verbrauch/der Einspeisung angekommen zu sein — dieselbe
        # Netto-Logik, die Grundlast weiter unten schon für speicher_laden_val
        # anwendet, hier nur explizit als eigene Zeile statt implizit im Bus.
        versorgung_breakdown: list[dict] = [dict(item) for item in erzeuger_breakdown]
        if netzbezug_ids:
            versorgung_breakdown.append({
                "name": config.get("netzbezug_name") or tr("Netzbezug"),
                "value": round(max(netzbezug_val, 0.0), 3),
                "entity_id": netzbezug_ids[0] if len(netzbezug_ids) == 1 else None,
            })
        if speicher_laden_val or speicher_entladen_val:
            versorgung_breakdown.append({
                "name": tr("Speichernutzung"), "value": round(speicher_entladen_val - speicher_laden_val, 3),
            })
        # Summe der Zeilen statt bus_in als Nenner — deckt sich dadurch immer
        # mit Verbrauch + Einspeisung (der Teil, der wirklich "versorgt"
        # wurde), auch wenn ein Erzeuger brutto mehr lieferte, als am Bus
        # netto verfügbar war.
        versorgung_total = round(sum(item["value"] for item in versorgung_breakdown), 3)
        for item in versorgung_breakdown:
            item["share"] = round(item["value"] / versorgung_total * 100, 1) if versorgung_total > 0 else None
        versorgung_breakdown.sort(key=lambda item: item["value"], reverse=True)

        # Sparklines je KPI-Kachel — Bucket-Verlauf statt nur Periodensumme,
        # aus denselben query_series()-Punkten, die für die Summen ohnehin
        # schon geladen wurden (kein zweiter Fetch).
        erzeugung_series = self._series_merge(*erzeuger_series_list) if erzeuger_series_list else {}
        verbraucher_total_series = self._series_merge(*verbraucher_series_list) if verbraucher_series_list else {}
        bus_in_series = self._series_merge(
            netzbezug_series, erzeugung_series, speicher_entladen_series
        )
        grundlast_series = self._series_merge(
            bus_in_series, verbraucher_total_series, einspeisung_series, speicher_laden_series,
            factors=[1.0, -1.0, -1.0, -1.0],
        )
        grundlast_series_clamped = {ts: max(v, 0.0) for ts, v in grundlast_series.items()}
        verbraucher_series_by_name[tr("Grundlast")] = grundlast_series_clamped
        verbraucher_rezept[tr("Grundlast")] = ("grundlast",)
        verbrauch_series = self._series_merge(verbraucher_total_series, grundlast_series_clamped)
        speicher_netto_series = self._series_merge(
            speicher_laden_series, speicher_entladen_series, factors=[1.0, -1.0]
        )

        # Kosten: bucket-weise Preis×Energie statt Periodensumme×Ø-Preis —
        # macht auch dynamische/variable Tarife (z. B. Spotpreis-Sensoren)
        # korrekt mit, nicht nur einen über die Periode konstanten Preis.
        # PV-Eigenverbrauch ist keine eigene Sensor-Rolle (dafür gibt es
        # i. d. R. keinen HA-Sensor), sondern dieselbe Ableitung wie bei der
        # Eigenverbrauchsquote: Erzeugung minus Einspeisung, je Bucket auf
        # 0 gekappt (kann durch Messungenauigkeiten sonst leicht negativ
        # werden). Übersprungen bei continuous/skip_quality — dieselbe
        # Begründung wie bei den Datenqualitäts-Prüfungen: nur für die
        # tatsächlich angezeigte Periode nötig, nicht für die verworfenen
        # Vergleichs-/Heatmap-Hilfsaufrufe.
        kosten = config.get("kosten") or {}
        co2 = config.get("co2") or {}
        stunden_gerechnet: set[str] = set()
        netzbezug_stuendlich = False
        netzbezug_cost = None
        einspeisung_revenue = None
        vermiedene_kosten = None
        eigenverbrauch_verguetung = None
        grundpreis_cost = None
        grundpreis_info = None
        co2_ausstoss = None
        co2_vermieden = None
        if not (continuous or skip_quality):
            erzeuger_ids = [erz["entity_id"] for erz in (config.get("erzeuger") or []) if erz.get("entity_id")]
            speicher_cfg = config.get("speicher") or []
            top_verbraucher_ids = [
                row["entity_id"] for row in verbraucher_rows if row.get("entity_id") and row["entity_id"] not in kind_ids
            ]

            def hourly_pv_eigenverbrauch() -> dict[float, float] | None:
                # Wie pv_eigenverbrauch_series unten, nur je Stunde gekappt.
                erzeugung = hourly_merge([hourly_of(eid) for eid in erzeuger_ids])
                einspeisung = hourly_grid("einspeisung")
                if erzeugung is None or einspeisung is None:
                    return None
                diff = self._series_merge(erzeugung, einspeisung, factors=[1.0, -1.0])
                return {ts: max(v, 0.0) for ts, v in diff.items()}

            def hourly_grundlast() -> dict[float, float] | None:
                def ids(key: str) -> list[dict[float, float] | None]:
                    return [hourly_of(sp[key]) for sp in speicher_cfg if sp.get(key)]

                einspeisung = hourly_grid("einspeisung")
                parts = [
                    hourly_grid("netzbezug"),
                    hourly_merge([hourly_of(eid) for eid in erzeuger_ids]) if erzeuger_ids else {},
                    hourly_merge(ids("entladen_entity_id")) if ids("entladen_entity_id") else {},
                    hourly_merge([hourly_of(eid) for eid in top_verbraucher_ids]) if top_verbraucher_ids else {},
                    einspeisung,
                    hourly_merge(ids("laden_entity_id")) if ids("laden_entity_id") else {},
                ]
                if any(part is None for part in parts):
                    return None
                diff = self._series_merge(*parts, factors=[1.0, 1.0, 1.0, -1.0, -1.0, -1.0])
                return {ts: max(v, 0.0) for ts, v in diff.items()}

            def hourly_consumer(key: str) -> dict[float, float] | None:
                rezept = verbraucher_rezept.get(key)
                if rezept is None:
                    return None
                if rezept[0] == "entity":
                    return hourly_of(rezept[1])
                if rezept[0] == "rest":
                    teile = hourly_merge(
                        [hourly_of(rezept[1])] + [hourly_of(kid) for kid in rezept[2]],
                        [1.0] + [-1.0] * len(rezept[2]),
                    )
                    return None if teile is None else {ts: max(v, 0.0) for ts, v in teile.items()}
                if rezept[0] == "group":
                    return hourly_merge([hourly_consumer(member) for member in rezept[1]])
                return hourly_grundlast()

            def _bucket_factor(
                energy_series: dict[float, float],
                factor_entity_id: str | None,
                fixed_factor: float | None,
                label: str,
                hourly_energy: Callable[[], dict[float, float] | None] | None = None,
            ) -> float | None:
                # Gemeinsame bucket-weise Faktor×Energie-Rechnung für Kosten
                # (€/kWh) UND CO2 (g/kWh) — Entität hat Vorrang vor dem festen
                # Faktor (bucket-genau, macht auch variable/dynamische Tarife
                # bzw. eine live CO2-Intensität korrekt mit), der feste Wert
                # ist nur der Ersatz ohne passende Entität. Bei Kosten liegt
                # der feste Wert schon in Euro vor (Formular nimmt Cent
                # entgegen, siehe energiedashboard_setup_save), bei CO2 direkt
                # in g/kWh — hier keine weitere Umrechnung nötig.
                if factor_entity_id:
                    factor_series, stale = entity_series(factor_entity_id)
                    # Lückenerkennung "Aus" heißt: die Entität meldet sich nur bei
                    # Änderungen (typisch: ein Helfer mit dem Tarif). Dass sie seit
                    # Tagen nichts gesendet hat, ist dann kein Zeichen für einen Ausfall.
                    add_stale_issue(label, stale and not _gap_detection_off(factor_entity_id))
                    if not factor_series:
                        # Ohne einen einzigen Wert in diesem Zeitraum gälte sonst "Kosten 0" bzw. gar keine
                        # Zeile, und nichts weist darauf hin. Bei den Preisen als Lücke melden (100 %).
                        gesamt = sum(energy_series.values())
                        if gesamt <= 0 or label.startswith("CO2"):
                            add_factor_gap(label, gesamt, gesamt)
                            return None
                        add_factor_gap(label, gesamt, gesamt)
                        return 0.0
                    factor_entity = self.deps.index.get_entity(factor_entity_id)
                    scale = _price_unit_scale(factor_entity["unit"]) if factor_entity is not None else 1.0
                    if scale != 1.0:
                        factor_series = {ts: value * scale for ts, value in factor_series.items()}
                    stunden_energie = hourly_energy() if hourly_energy else None
                    stunden_preis = hourly_price(factor_entity_id) if stunden_energie else {}
                    if stunden_energie and stunden_preis:
                        energy_series, factor_series = stunden_energie, stunden_preis
                        stunden_gerechnet.add(label)
                    # Der Faktor wird als ZUSTAND ausgewertet, nicht über
                    # Schlüsselgleichheit: es gilt der letzte Preis bzw. die
                    # letzte CO2-Intensität, die zum Bucket-Beginn bekannt war.
                    #
                    # Vorher stand hier `if ts in factor_series`. Das setzte
                    # voraus, dass beide Reihen auf demselben Zeitraster
                    # liegen — sie tun es nicht: ein Zähler bekommt bei
                    # Zeitraum "Tag" Stunden-Buckets, ein Messwert
                    # 5-Minuten-Buckets (LIVE_BUCKET_SECONDS in
                    # storage/query.py). Getroffen hat es nur, wenn der
                    # Preissensor zufällig in den ersten fünf Minuten einer
                    # Stunde einen Wert hatte. Ein Sensor, der alle 15 Minuten
                    # ab :07 sendet, lieferte NULL Treffer und damit 0,00 € —
                    # bei gesunder Anlage und ohne Fehlermeldung. Betroffen
                    # war ausgerechnet, wer eine Preis-Entität statt eines
                    # festen Betrags nutzt, also dynamische Tarife.
                    #
                    # Ein Preis ist ohnehin kein Messpunkt, sondern gilt bis
                    # zum nächsten Wert — dieselbe Annahme, mit der
                    # query_series() für Messwert-Linien einen Randpunkt am
                    # Fensteranfang setzt.
                    stuetzstellen = sorted(factor_series)
                    gemeldet = _without_filled_hours(factor_entity_id, stuetzstellen)
                    grenze = _carry_limit(factor_entity_id, gemeldet)
                    summe = 0.0
                    ohne_faktor = 0.0
                    for ts, value in energy_series.items():
                        stelle = bisect.bisect_right(stuetzstellen, ts) - 1
                        beleg = bisect.bisect_right(gemeldet, ts) - 1
                        if beleg < 0 or (grenze is not None and ts - gemeldet[beleg] > grenze):
                            # Vor dem ersten bekannten Wert, oder die letzte
                            # Angabe ist zu alt, um sie noch fortzuschreiben.
                            ohne_faktor += value
                            continue
                        summe += value * factor_series[stuetzstellen[stelle]]
                    add_factor_gap(label, ohne_faktor, sum(energy_series.values()))
                    return round(summe, 3)
                if fixed_factor is not None:
                    return round(sum(energy_series.values()) * fixed_factor, 3)
                return None

            netzbezug_cost = _bucket_factor(
                netzbezug_series, kosten.get("preis_netzbezug"), kosten.get("preis_netzbezug_fixed"), "Preis Netzbezug",
                lambda: hourly_grid("netzbezug"),
            )
            netzbezug_stuendlich = "Preis Netzbezug" in stunden_gerechnet
            stunden_gerechnet.clear()
            netzbezug_gap_entries = [entry for entry in factor_gap_entries if entry[0] == "Preis Netzbezug"]
            if netzbezug_cost is not None:
                netzbezug_cost = round(netzbezug_cost, 2)
            einspeisung_revenue = _bucket_factor(
                einspeisung_series, kosten.get("preis_einspeisung"), kosten.get("preis_einspeisung_fixed"), "Preis Einspeisung",
                lambda: hourly_grid("einspeisung"),
            )
            if einspeisung_revenue is not None:
                einspeisung_revenue = round(einspeisung_revenue, 2)

            # PV-Eigenverbrauch ist keine eigene Sensor-Rolle (dafür gibt es
            # i. d. R. keinen HA-Sensor), sondern dieselbe Ableitung wie bei
            # der Eigenverbrauchsquote: Erzeugung minus Einspeisung, je Bucket
            # auf 0 gekappt (kann durch Messungenauigkeiten sonst leicht
            # negativ werden) — EINMAL berechnet, für "Vermiedene Kosten" UND
            # "Vermiedenes CO2" gemeinsam genutzt.
            pv_eigenverbrauch_series = {
                ts: max(v, 0.0)
                for ts, v in self._series_merge(erzeugung_series, einspeisung_series, factors=[1.0, -1.0]).items()
            }
            # Vermiedene Kosten braucht KEINEN eigenen Preis (das frühere
            # "PV-Eigenverbrauch-Preis"-Feld wurde entfernt) — der Wert
            # selbst verbrauchten PV-Stroms entspricht per Definition dem,
            # was man sonst für dieselbe Menge Netzbezug gezahlt hätte, also
            # PV-Eigenverbrauch (kWh) × Netzbezug-Preis, mit demselben
            # Preis/derselben Preis-Entität wie "Netzbezug Kosten" oben.
            if kosten.get("preis_netzbezug") or kosten.get("preis_netzbezug_fixed") is not None:
                vermiedene_kosten = _bucket_factor(
                    pv_eigenverbrauch_series,
                    kosten.get("preis_netzbezug"),
                    kosten.get("preis_netzbezug_fixed"),
                    "Preis Netzbezug",
                    hourly_pv_eigenverbrauch,
                )
                if vermiedene_kosten is not None:
                    vermiedene_kosten = round(vermiedene_kosten, 2)

            # Eigenverbrauchsvergütung: eigenes, bewusst separates Preisfeld —
            # anders als "Einsparung" oben ist das hier eine ECHTE Zahlung
            # (z. B. KWK-Zuschlag auf Eigenverbrauch), kein rechnerischer
            # Vergleichswert zum Netzbezug-Preis. Seltener Fall, deshalb im
            # Setup als eigens zu aktivierendes Feld geführt (siehe
            # _energiedashboard_setup.html) — hier im Code aber kein
            # Sonderfall: derselbe _bucket_factor() wie bei den anderen
            # Preisfeldern, auf derselben pv_eigenverbrauch_series wie
            # "Einsparung".
            if kosten.get("preis_eigenverbrauch") or kosten.get("preis_eigenverbrauch_fixed") is not None:
                eigenverbrauch_verguetung = _bucket_factor(
                    pv_eigenverbrauch_series,
                    kosten.get("preis_eigenverbrauch"),
                    kosten.get("preis_eigenverbrauch_fixed"),
                    tr("Vergütung Eigenverbrauch"),
                    hourly_pv_eigenverbrauch,
                )
                if eigenverbrauch_verguetung is not None:
                    eigenverbrauch_verguetung = round(eigenverbrauch_verguetung, 2)

            # Grundpreis: €/Monat, tageweise anteilig (Monatswert × 12 / 365 je Tag).
            # Im laufenden Zeitraum zählt nur die bisher verstrichene Zeit. Eine
            # Entität gilt als Zustand: der zuletzt bekannte Wert zu Beginn des
            # Tagesabschnitts (genauer: bis zu dessen Ende), OHNE Fortschreib-Grenze — ein Grundpreis gilt bis
            # zur nächsten Änderung, ein Helfer meldet sich nur dann. Fehlt der
            # Wert (noch kein Eintrag vor dem Abschnitt), wird der Abschnitt nicht
            # angesetzt und als Lücke in Tagen gemeldet.
            if kosten.get("grundpreis") or kosten.get("grundpreis_fixed") is not None:
                tage = self._grundpreis_tage(window_start, window_end, now)
                gesamt_tage = sum(weight for _start, _ende, weight in tage)
                entity_id_gp = kosten.get("grundpreis")
                stuetzstellen_gp: list[float] = []
                werte_gp: dict[float, float] = {}
                if entity_id_gp:
                    werte_gp = self._grundpreis_zustand(
                        entity_id_gp, window_start, window_end, now, read_cache, lambda: entity_series(entity_id_gp)[0]
                    )
                    stuetzstellen_gp = sorted(werte_gp)
                summe_gp = 0.0
                ohne_wert = 0.0
                monatswerte: list[float] = []
                for _start_ts, ende_ts, weight in tage:
                    if entity_id_gp:
                        # Der letzte VOR dem Ende des Abschnitts bekannte Wert: ein Wert, der im
                        # Lauf des Tages gesetzt wurde, gilt für diesen Tag (sonst wäre schon
                        # der erste Tag nach der Einrichtung eine Lücke).
                        stelle = bisect.bisect_left(stuetzstellen_gp, ende_ts) - 1
                        if stelle < 0:
                            ohne_wert += weight
                            continue
                        monat = werte_gp[stuetzstellen_gp[stelle]]
                    else:
                        monat = kosten["grundpreis_fixed"]
                    monatswerte.append(monat)
                    summe_gp += weight * monat * 12.0 / 365.0
                add_factor_gap(tr("Grundpreis"), ohne_wert, gesamt_tage, tr("Tage"))
                if monatswerte or not entity_id_gp:
                    grundpreis_cost = round(summe_gp, 2)
                grundpreis_info = {
                    "tage": round(gesamt_tage - ohne_wert, 1),
                    "monat": round(monatswerte[-1], 2) if monatswerte else None,
                }

            # CO2-Bilanz: dieselbe Faktor×Energie-Logik wie Kosten, aber ein
            # einziger Faktor (g CO2/kWh) für den bezogenen Netzstrom — PV und
            # Speicher gelten als emissionsfrei, brauchen also keinen eigenen
            # Faktor. Ergebnis liegt in Gramm vor und wird erst fürs Anzeigen
            # (kpi.co2_ausstoss/co2_vermieden, bereits durch 1000 geteilt) in
            # kg umgerechnet — die Rohsumme in Gramm ist die genauere
            # Zwischengröße, falls hier später noch weitergerechnet wird.
            if co2.get("faktor_netzbezug_entity") or co2.get("faktor_netzbezug_fixed") is not None:
                co2_ausstoss_g = _bucket_factor(
                    netzbezug_series, co2.get("faktor_netzbezug_entity"), co2.get("faktor_netzbezug_fixed"), "CO2-Faktor Netzbezug",
                    lambda: hourly_grid("netzbezug"),
                )
                co2_vermieden_g = _bucket_factor(
                    pv_eigenverbrauch_series, co2.get("faktor_netzbezug_entity"), co2.get("faktor_netzbezug_fixed"), "CO2-Faktor Netzbezug",
                    hourly_pv_eigenverbrauch,
                )
                co2_ausstoss = round(co2_ausstoss_g / 1000.0, 2) if co2_ausstoss_g is not None else None
                co2_vermieden = round(co2_vermieden_g / 1000.0, 2) if co2_vermieden_g is not None else None

            # Kosten je Verbraucher (Verbraucheranteile-Tabelle) — wie bei
            # "Einsparung" mit dem Netzbezug-Preis bewertet: es gibt keine
            # Möglichkeit nachzuvollziehen, welche einzelnen kWh eines
            # Verbrauchers aus PV bzw. Netz stammen, daher wird die volle
            # Verbrauchsmenge zum Netzbezug-Preis bewertet — dieselbe
            # Konvention wie bei den meisten Smart-Plug-/Kostenrechnern.
            # Grundlast bekommt genauso eine Kosten-Spalte (eigene Bucket-
            # Serie, siehe grundlast_series_clamped oben).
            if kosten.get("preis_netzbezug") or kosten.get("preis_netzbezug_fixed") is not None:
                for item in verbraucher_breakdown:
                    # Entität statt Anzeigename: zwei „Steckdose“ bekamen sonst dieselbe Serie (Code-Review D-N1).
                    row_key = item.get("entity_id") or item.get("series_key") or item["name"]
                    series = verbraucher_series_by_entity.get(row_key)
                    if series is None:
                        series = verbraucher_series_by_name.get(item["name"])
                    if series is None:
                        continue
                    item_kosten = _bucket_factor(
                        series, kosten.get("preis_netzbezug"), kosten.get("preis_netzbezug_fixed"), "Preis Netzbezug",
                        lambda key=row_key: hourly_consumer(key),
                    )
                    item["kosten"] = round(item_kosten, 2) if item_kosten is not None else None
        # Eigenverbrauchsvergütung fließt hier mit ein (echter Geldfluss wie
        # Einspeisung Erlös) — "Einsparung"/vermiedene_kosten bewusst nicht
        # (rein rechnerischer Vergleichswert, siehe Kommentar dort).
        net_cost = (
            round(
                (netzbezug_cost or 0.0) + (grundpreis_cost or 0.0)
                - (einspeisung_revenue or 0.0) - (eigenverbrauch_verguetung or 0.0),
                2,
            )
            if netzbezug_cost is not None or einspeisung_revenue is not None
            or eigenverbrauch_verguetung is not None or grundpreis_cost is not None
            else None
        )
        # Lücken, die die KOSTEN betreffen (nicht den CO2-Faktor): Chip, Hero-Zeile und
        # Kostenanalyse zeigen daran, dass der Betrag zu niedrig ist.
        # Derselbe Preis wird mehrfach verrechnet (Netzbezug, Einsparung, je Verbraucher);
        # ein Eintrag je Preis genügt, und der erste ist der des eigentlichen Betrags.
        # "key" ordnet die Lücke der betroffenen Kachel zu (Kostenanalyse im Dashboard).
        kosten_luecke: list[dict] = []
        kosten_schluessel = {
            "Preis Netzbezug": ("netzbezug", tr("Netzbezug-Preis")),
            "Preis Einspeisung": ("einspeisung", tr("Einspeisevergütung")),
            tr("Vergütung Eigenverbrauch"): ("eigenverbrauch", tr("Vergütung Eigenverbrauch")),
            tr("Grundpreis"): ("grundpreis", tr("Grundpreis")),
        }
        for label, menge, anteil, einheit in factor_gap_entries:
            if label not in kosten_schluessel:
                continue  # CO2-Faktor: betrifft nicht die Kosten
            if label == "Preis Netzbezug" and (label, menge, anteil, einheit) not in netzbezug_gap_entries:
                # Dieselbe Preis-Entität bewertet auch Einsparung und Verbraucher. Deren Lücke (z. B. PV-Eigenverbrauch)
                # ist nicht die des Netzbezugs und verfälschte sonst Chip und Ø-Preis (Code-Review D-M3).
                continue
            schluessel, anzeige = kosten_schluessel[label]
            if any(eintrag["key"] == schluessel for eintrag in kosten_luecke):
                continue
            kosten_luecke.append(
                {"key": schluessel, "label": anzeige, "menge": menge, "anteil": anteil, "einheit": einheit}
            )

        # Ø-Preis je kWh nur bei einer Preis-Entität: Mit festem Preis wäre er
        # nur der eingegebene Wert, erst bei wechselndem Tarif sagt er etwas.
        # Energie ohne Preis zählt nicht mit, sonst käme ein zu niedriger Preis heraus.
        netzbezug_avg_price = None
        if netzbezug_cost is not None and kosten.get("preis_netzbezug"):
            ohne_preis = next((e["menge"] for e in kosten_luecke if e["key"] == "netzbezug"), 0.0)
            mit_preis = netzbezug_val - ohne_preis
            if mit_preis > 0:
                netzbezug_avg_price = round(netzbezug_cost / mit_preis, 4)
        # Der Preis gilt je Bucket; was ein Bucket umfasst, steht in BAR_RESOLUTION.
        # Daraus erkennt die Kachel, ob die Kosten stundengenau sind (sonst Hinweis).
        kosten_aufloesung = query_mod.BAR_RESOLUTION.get(range_key) if netzbezug_cost is not None else None
        if netzbezug_stuendlich:
            kosten_aufloesung = "stunde"

        # Metadaten-/Zählerrückgang-Prüfungen nur für die tatsächlich
        # angezeigte Periode — energiedashboard_data ruft compute_flow()
        # zusätzlich zweimal mit continuous=True nur für den rollierenden
        # Perioden-Vergleich auf, und compute_heatmap() ruft compute_flow()
        # bis zu 7× (einmal je Tag) nur für die kpi_series (deren quality-
        # Feld in beiden Fällen verworfen wird); den Rohwerte-Scan dafür
        # unnötig zu vervielfachen wäre reine Verschwendung.
        if continuous or skip_quality:
            entity_roles: list[tuple[str, str]] = []
            metadata = {"unit_issues": [], "type_issues": [], "duplicate_labels": []}
            reset_hits: list[tuple[str, str]] = []
            resets_fully_checked = True
        else:
            entity_roles = self._config_entity_roles(config)
            metadata = self._check_entity_metadata(entity_roles)
            reset_hits, resets_fully_checked = self._check_counter_resets(
                entity_roles, window_start.timestamp(), window_end.timestamp(), now, read_cache
            )

        # Dynamische Bilanz-Beschreibung mit den tatsächlich zugeordneten
        # Rollen-Namen (Vorbild: Mockup-Text "Dach-PV + Balkon-PV + Netzbezug
        # entsprechen Verbrauch + Speicherladung + Einspeisung") statt einer
        # generischen Standardformulierung — macht die Prüfung nachvollziehbar
        # statt nur "ja/nein".
        balance_sources = [
            self._display_name(erz["entity_id"], erz.get("name", ""))
            for erz in (config.get("erzeuger") or []) if erz.get("entity_id")
        ]
        # "Speicherentladung"/"Speicherladung" als EIN generisches Label statt
        # je Speicher einzeln benannt (anders als bei Erzeugern) — die Bilanz-
        # Gleichung selbst kennt nur die Summe, mehrere Namen hier würden bei
        # mehreren Speichern nur unnötig lang statt informativer.
        if any(sp.get("entladen_entity_id") for sp in speicher_list):
            balance_sources.append("Speicherentladung")
        if netzbezug_ids:
            balance_sources.append(config.get("netzbezug_name") or tr("Netzbezug"))
        balance_sinks = [tr("Verbrauch")]
        if any(sp.get("laden_entity_id") for sp in speicher_list):
            balance_sinks.append("Speicherladung")
        if einspeisung_ids:
            balance_sinks.append(config.get("einspeisung_name") or tr("Einspeisung"))
        balance_description = (
            tr("{join} entsprechen {join2}, innerhalb der Toleranz. Nicht einzeln gemessene Lasten erscheinen als „Grundlast“.", join=' + '.join(balance_sources), join2=' + '.join(balance_sinks))
            if balance_sources else
            tr("Verbraucher, Einspeisung und Speicherladung übersteigen nicht den Energiebus.")
        )

        # Speicher: über einen längeren Zeitraum kann nicht mehr entladen als
        # geladen worden sein (Wirkungsgrad ≤ 100 %) — eine spürbare
        # Überschreitung deutet auf vertauschte Ladung/Entladung-Zuordnung hin.
        # Je Speicher einzeln geprüft (nicht nur aggregiert), damit ein
        # einzelner falsch zugeordneter Speicher nicht von einem
        # unauffälligen Rest verdeckt wird.
        #
        # Bei kurzen Fenstern ("Stunde"/"Tag") ist das ohne Weiteres aber ein
        # Fehlalarm: ein Speicher, der zu Fensterbeginn schon geladen war
        # (z. B. morgens, vor der ersten PV-Ladung des Tages), entlädt dann
        # zunächst mehr, als im selben Fenster geladen wurde — ganz normal,
        # nichts vertauscht. Mit SOC-Sensor + Kapazität lässt sich das
        # korrigieren: erlaubt ist Ladung PLUS der tatsächliche Rückgang des
        # Ladestands im Fenster selbst (soc_delta_kwh negativ). Ohne SOC-Sensor
        # fehlt diese Korrekturgröße — dort ist die Kapazität der Spielraum (Monat/Jahr);
        # ohne Kapazität läuft die Prüfung nur noch fürs Jahr, wo ein einzelner nicht
        # abgeschlossener Zyklus im Verhältnis zur Gesamtmenge kaum noch ins Gewicht fällt.
        speicher_entladen_exceeds_names = []
        for e in speicher_per_entity:
            if not e["has_both"]:
                continue
            # Woche/Monat/Jahr: nur über einen (fast) vollständig archivierten Zeitraum. Beginnt das
            # Archiv mitten im Monat, kann ein bei Archivbeginn gefüllter Speicher scheinbar mehr
            # entladen als laden; die SOC-Korrektur unten deckt nur den Ladestand im Fenster ab,
            # nicht den vor dem ersten archivierten Wert.
            if range_key in ("week", "month", "year") and (
                self._storage_coverage(e["entity_ids"], window_start, window_end, now) < STORAGE_CHECK_MIN_COVERAGE
            ):
                continue
            soc_delta_kwh = e.get("soc_delta_kwh")
            if soc_delta_kwh is not None:
                threshold = e["laden_val"] + max(0.0, -soc_delta_kwh) + 0.05
            elif e.get("capacity_kwh"):
                # Ohne SOC-Sensor ist der Ladestand zu Fensterbeginn unbekannt: ein bei Monatsbeginn
                # voller Speicher darf höchstens seine Kapazität mehr entladen als laden (z. B. ein
                # PV-armer Oktober). Mehr deutet weiter auf vertauschte Zuordnung hin.
                threshold = e["laden_val"] + e["capacity_kwh"] + 0.05
            elif range_key == "year":
                threshold = e["laden_val"] + 0.05
            else:
                continue
            if e["entladen_val"] > threshold:
                speicher_entladen_exceeds_names.append(e["name"])

        # Immer alle Prüfungen zeigen (nicht nur bei Problemen) — ein Sankey,
        # der scheinbar exakt aufgeht, aber auf veralteten, falsch
        # vorzeichenbehafteten oder falsch zugeordneten Werten beruht, ist
        # schlimmer als gar keiner. Die Kachel soll aktiv zeigen, WAS geprüft
        # wurde, nicht nur schweigen, wenn nichts auffällt.
        quality_checks = [
            {
                "label": tr("Sensorwerte aktuell"),
                "ok": not stale_labels,
                "detail": (
                    tr("Veraltet (>2 Tage ohne neue Werte): ") + ", ".join(tr(item) for item in stale_labels)
                    if stale_labels
                    else tr("Alle zugeordneten Sensoren melden aktuelle Werte.")
                ),
            },
            {
                # Energie ohne gültigen Preis bzw. CO2-Faktor fiel früher
                # ersatzlos aus der Summe — die Kachel zeigte dann einen zu
                # niedrigen Betrag, ohne das kenntlich zu machen. Jetzt wird
                # der Rest, der auch durch Fortschreiben nicht abgedeckt ist,
                # ausgewiesen statt verschwiegen.
                "label": tr("Preise und Faktoren vollständig"),
                "ok": not factor_gap_entries,
                "detail": (
                    tr("Ohne gültigen Wert: ")
                    + ", ".join(
                        f"{tr(bezeichnung)} ({menge} {einheit}, {anteil} %)"
                        for bezeichnung, menge, anteil, einheit in factor_gap_entries
                    )
                    if factor_gap_entries
                    else tr("Für die gesamte Energie liegt ein Preis bzw. CO2-Faktor vor.")
                ),
            },
            {
                "label": tr("Grundlast plausibel"),
                "ok": not grundlast_negative,
                "detail": (
                    tr("Grundlast wäre rechnerisch negativ ({round} kWh) — Zuordnung oder Vorzeichen der Rollen prüfen.", round=round(grundlast, 2))
                    if grundlast_negative
                    else balance_description
                ),
            },
            {
                "label": tr("Einheit korrekt (kWh)"),
                "ok": not metadata["unit_issues"],
                "detail": (
                    tr("Nicht in kWh: {items}", items=", ".join(metadata["unit_issues"]))
                    if metadata["unit_issues"]
                    else tr("Alle zugeordneten Rollen sind in kWh.")
                ),
            },
            {
                "label": tr("Zähler-Typ korrekt"),
                "ok": not metadata["type_issues"],
                "detail": (
                    tr("Kein Zähler (Summe ergibt hier keinen Sinn): ") + ", ".join(metadata["type_issues"])
                    if metadata["type_issues"]
                    else tr("Alle zugeordneten Rollen sind Zähler (steigende Gesamtsumme).")
                ),
            },
            {
                "label": tr("Keine doppelt zugeordneten Entitäten"),
                "ok": not metadata["duplicate_labels"],
                "detail": (
                    tr("Mehrfach zugeordnet: {items}", items="; ".join(metadata["duplicate_labels"]))
                    if metadata["duplicate_labels"]
                    else tr("Jede Entität ist nur einer Rolle zugeordnet.")
                ),
            },
            {
                "label": tr("Zählerrücksetzung erkannt") if reset_hits else tr("Keine Zählerrücksetzungen"),
                "ok": not reset_hits,
                # Die betroffenen Rollen stehen nicht im Text, sondern als
                # "links" daneben: die Anzeige verlinkt sie zur Entitätsansicht.
                "links": [{"label": label, "entity_id": entity_id} for label, entity_id in reset_hits],
                "detail": (
                    tr("Zählerstand ist gesunken (Reset oder Tausch?): ")
                    if reset_hits
                    else (
                        tr("Keine abnehmenden Zählerstände im Zeitraum.")
                        if resets_fully_checked
                        else tr("Keine abnehmenden Zählerstände in den geprüften Rollen (bei mind. einer Rolle wegen der Datenmenge nicht vollständig geprüft).")
                    )
                ),
            },
        ]
        if speicher_entladen_exceeds_names:
            quality_checks.append({
                "label": tr("Speicher-Wirkungsgrad plausibel"),
                "ok": False,
                "detail": (
                    tr("Entladung übersteigt Ladung — Ladung/Entladung vertauscht? ")
                    + ", ".join(speicher_entladen_exceeds_names)
                ),
            })
        if zaehler_ueberschreitung:
            quality_checks.append({
                "label": tr("Zwischenzähler plausibel"),
                "ok": False,
                "detail": " ".join(
                    tr(
                        "{name}: Die Geräte ({kinder} kWh) liegen über dem Zwischenzähler ({zaehler} kWh). Zähler oder Zuordnung prüfen.",
                        name=name, kinder=kinder, zaehler=zaehler,
                    )
                    for name, kinder, zaehler in zaehler_ueberschreitung
                ),
            })
        quality_plausible = all(check["ok"] for check in quality_checks)

        detail: dict | None = None
        if with_detail:
            # Nur die oberste Ebene (level 0): Geräte hinter einem Zwischenzähler und Mitglieder einer
            # Gruppe stecken im Wert ihres Elternteils, gestapelt würden sie doppelt zählen. Entitätszeilen
            # über die Entität nachschlagen (Namen sind nicht eindeutig), Gruppen und Grundlast über den Namen.
            verbrauch_rows = []
            for item in verbraucher_breakdown:
                if item.get("level", 0) != 0:
                    continue
                item_entity = item.get("entity_id")
                item_series = (
                    verbraucher_series_by_entity.get(item_entity) if item_entity
                    else verbraucher_series_by_name.get(item["name"])
                )
                # Grundlast hat weder Entität noch kind; das Popup erkennt sie nicht am Namen (ein Gerät kann so heißen).
                is_grundlast = not item_entity and not item.get("kind") and item["name"] == tr("Grundlast")
                verbrauch_rows.append({
                    "name": item["name"], "entity_id": item_entity,
                    "kind": "grundlast" if is_grundlast else item.get("kind"),
                    "value": item["value"], "share": item.get("share"), "series": item_series or {},
                })
            detail = {
                "erzeugung": [
                    {"name": item["name"], "entity_id": item["entity_id"], "value": item["value"], "series": item_series}
                    for item, item_series in zip(erzeuger_breakdown, erzeuger_series_list)
                ],
                "verbrauch": verbrauch_rows,
                "speicher": {
                    "laden": speicher_laden_series,
                    "entladen": speicher_entladen_series,
                    "units": [
                        {
                            "name": entry["name"],
                            "laden_entity_id": sp.get("laden_entity_id"), "laden": round(entry["laden_val"], 3),
                            "entladen_entity_id": sp.get("entladen_entity_id"), "entladen": round(entry["entladen_val"], 3),
                        }
                        for sp, entry in zip(speicher_list, speicher_per_entity)
                    ],
                },
            }

        return {
            "range": range_key,
            "range_label": RANGE_LABELS[range_key],
            "offset": offset,
            "unit": "kWh",
            "window_start_ts": window_start.timestamp(),
            "window_end_ts": window_end.timestamp(),
            # Kalenderwoche für den Titel („KW 53 · 28. Dez. 2026 – 3. Jan. 2027“): ISO-Woche und ISO-Jahr kommen
            # vom Server, damit das Frontend keine ISO-Rechnung braucht (ISO-Jahr ≠ Kalenderjahr an der Jahresgrenze).
            **(
                {"iso_week": window_start.isocalendar()[1], "iso_year": window_start.isocalendar()[0]}
                if range_key == "week" else {}
            ),
            "nodes": nodes,
            "links": links,
            "green_ratio": green_ratio,
            # Die vier Ring-Trends stehen bewusst NICHT mehr hier, sondern
            # unter /energiedashboard/trends — siehe compute_trends().
            "kpi": {
                "erzeugung": erzeugung_total,
                "verbrauch": verbrauch_total,
                "netzbezug": netzbezug_total,
                # None statt 0.0, wenn gar keine Lade-/Entladung-Rolle
                # zugeordnet ist — sonst nicht von einem echten "0,0 kWh
                # diese Periode" zu unterscheiden (siehe x-show in
                # _energiedashboard_view.html, das darauf die Sichtbarkeit
                # der Speicher-Kachel steuert).
                "speicher_netto": (
                    round(speicher_laden_val - speicher_entladen_val, 3)
                    if any(sp.get("laden_entity_id") or sp.get("entladen_entity_id") for sp in speicher_list)
                    else None
                ),
                # Roh-Summen (statt nur speicher_netto) für den Energiebericht
                # — dort sollen Ladung/Entladung wie bei den übrigen KPIs
                # einzeln als Zahl stehen, nicht nur als Saldo.
                "speicher_laden": (
                    round(speicher_laden_val, 3) if any(sp.get("laden_entity_id") for sp in speicher_list) else None
                ),
                "speicher_entladen": (
                    round(speicher_entladen_val, 3) if any(sp.get("entladen_entity_id") for sp in speicher_list) else None
                ),
                "speicher_soc": speicher_soc,
                "speicher_soc_kwh": speicher_soc_kwh,
                "speicher_soc_now": speicher_soc_now,
                "speicher_soc_now_kwh": speicher_soc_now_kwh,
                "speicher_efficiency": speicher_efficiency,
                "prognose_rest_heute": prognose_rest_heute,
                "prognose_morgen": prognose_morgen,
                "einspeisung": einspeisung_total,
                "autarkie": autarkie,
                "eigenverbrauch": eigenverbrauch,
                "netzbezug_cost": netzbezug_cost,
                "netzbezug_avg_price": netzbezug_avg_price,
                "kosten_aufloesung": kosten_aufloesung,
                "einspeisung_revenue": einspeisung_revenue,
                "vermiedene_kosten": vermiedene_kosten,
                "eigenverbrauch_verguetung": eigenverbrauch_verguetung,
                "grundpreis_cost": grundpreis_cost,
                "grundpreis_info": grundpreis_info,
                "kosten_luecke": kosten_luecke,
                "net_cost": net_cost,
                "co2_ausstoss": co2_ausstoss,
                "co2_vermieden": co2_vermieden,
            },
            # Zeitstempel der Stunden-/Tages-Buckets von kpi_series["verbrauch"]: das Tageslastprofil ordnet
            # die Werte danach ein, nicht nach der Listenposition (Code-Review D-N2).
            "verbrauch_bucket_ts": sorted(verbrauch_series),
            "kpi_series": {
                "erzeugung": self._sparkline(erzeugung_series),
                "verbrauch": self._sparkline(verbrauch_series),
                "netzbezug": self._sparkline(netzbezug_series),
                "speicher_netto": self._sparkline(speicher_netto_series),
                "einspeisung": self._sparkline(einspeisung_series),
            },
            "verbraucher_breakdown": verbraucher_breakdown,
            "erzeuger_breakdown": erzeuger_breakdown,
            "versorgung_breakdown": versorgung_breakdown,
            "speicher_breakdown": speicher_breakdown,
            "speicher_soc_now_breakdown": soc_now_breakdown,
            "anomalien": anomalien,
            "anomalien_aktiv": anomalie_schwelle != "off",
            "quality": {"plausible": quality_plausible, "checks": quality_checks},
            **({"detail": detail} if detail is not None else {}),
        }

    def compute_tile(
        self, config: dict, kpi: str, range_key: str, offset: int, read_cache: query_mod.QueryReadCache | None = None,
        resolution: str = "day",
    ) -> dict:
        """Daten für das Diagramm-Popup einer Kennzahlen-Kachel (Verbrauch, Speicher) auf der festen
        Achse aus energiedashboard_buckets: je Serie ein Wert je Achsenposition, ``None`` für Buckets,
        die es (noch) nicht gibt. Die Zeilen und Summen kommen aus denselben Zahlen wie die Kachel
        (Breakdown), die Serien aus den Buckets; sie stimmen nur ohne Klammerung der Grundlast je Bucket
        exakt überein, und nur die Serien sind für das Diagramm gedacht."""
        if kpi not in TILE_KPIS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Kennzahl"))
        # Vorwärts über "jetzt" hinaus gibt es nichts; _window kappt ebenfalls auf 0. Ohne das fragte die Vorperiode
        # (offset - 1) dasselbe Fenster wie die aktuelle und hieße trotzdem "Vortag".
        offset = min(offset, 0)
        # Auflösung „Stunde“ gibt es nur bei der Woche (Roadmap 1.94): 168 Stundenwerte statt 7 Tagesbalken.
        hourly = resolution == "hour" and range_key == "week"
        if kpi in ("netzbezug", "einspeisung"):
            return self.compute_single_tile(config, kpi, range_key, offset, read_cache, resolution=resolution)
        flow = self.compute_flow(
            config, range_key, offset, skip_quality=True, read_cache=read_cache, with_detail=True, hourly=hourly,
        )
        tz = self.deps.tz
        window_start = datetime.fromtimestamp(flow["window_start_ts"], tz)

        if hourly:
            hours = self._week_hours(window_start)

            def values(series: dict[float, float]) -> list[float | None]:
                return self._tile_nonneg([series.get(ts) for ts in hours])

            axis = list(range(len(hours)))
            labels = self._hour_labels(hours)
        else:
            def values(series: dict[float, float]) -> list[float | None]:
                return self._tile_nonneg(eb.align(series, {}, range_key, window_start, tz)["current"])

            axis = eb.axis_keys(range_key, window_start)
            labels = self._tile_labels(range_key, axis, window_start)
        result: dict = {
            "kpi": kpi, "range": range_key, "offset": offset, "unit": "kWh",
            "resolution": "hour" if hourly else "day", "keys": axis, "labels": labels,
        }
        if kpi == "erzeugung":
            # Anteil an der Summe der gezeigten (auf 0 gekappten) Zeilen: die Kachel summiert ungekappt, ein
            # Erzeuger mit negativem Wert ließe sonst Zähler und Nenner auseinanderlaufen.
            total = flow["kpi"]["erzeugung"]
            rows_total = sum(row["value"] for row in flow["detail"]["erzeugung"])
            result["series"] = [
                {
                    "name": row["name"], "entity_id": row["entity_id"], "kind": None, "value": row["value"],
                    "share": round(row["value"] / rows_total * 100, 1) if rows_total > 0 else None,
                    "values": values(row["series"]),
                }
                for row in flow["detail"]["erzeugung"]
            ]
            result["total"] = total
        elif kpi == "verbrauch":
            result["series"] = [
                {
                    "name": row["name"], "entity_id": row["entity_id"], "kind": row["kind"],
                    "value": row["value"], "share": row["share"], "values": values(row["series"]),
                }
                for row in flow["detail"]["verbrauch"]
            ]
            result["total"] = flow["kpi"]["verbrauch"]
        else:
            storage = flow["detail"]["speicher"]
            result["series"] = [
                {"name": tr("Ladung"), "role": "laden", "values": values(storage["laden"])},
                {"name": tr("Entladung"), "role": "entladen", "values": values(storage["entladen"])},
            ]
            result["units"] = storage["units"]
            result["soc"] = (
                self._tile_soc_hourly(config, window_start, hours, read_cache) if hourly
                else self._tile_soc(config, range_key, offset, window_start, read_cache)
            )
            result["total"] = {
                "laden": round(sum(storage["laden"].values()), 3),
                "entladen": round(sum(storage["entladen"].values()), 3),
            }
        return result

    def compute_single_tile(
        self, config: dict, kpi: str, range_key: str, offset: int, read_cache: query_mod.QueryReadCache | None = None,
        resolution: str = "day",
    ) -> dict:
        """Popup von Netzbezug und Einspeisung: nur deren Zähler, deshalb ohne compute_flow. Aktueller Zeitraum
        plus der Vorzeitraum (kalendarisch, ``offset - 1``) auf derselben Achse. Die Prozentzahl der Kachel
        (rollierend) wird im Popup nicht wiederholt, die Linie ist die Bucket-Sicht auf den Vorzeitraum."""
        if range_key not in RANGE_KEYS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))
        offset = min(offset, 0)
        tz = self.deps.tz
        now = datetime.now(tz)
        cache = read_cache if read_cache is not None else query_mod.QueryReadCache()
        meters = grid_meters(config, kpi)
        entity_id = meters[0] if len(meters) == 1 else None
        name = config.get(f"{kpi}_name") or (tr("Netzbezug") if kpi == "netzbezug" else tr("Einspeisung"))
        window_start, window_end, _period_end = query_mod._window(range_key, now.astimezone(tz), offset)  # noqa: SLF001 — siehe Modul-Docstring
        previous_label = tr(COMPARE_LABELS.get(range_key, N_("Vorperiode")))
        result = {"kpi": kpi, "range": range_key, "offset": offset, "unit": "kWh", "entity_id": entity_id}

        def rows(per_meter: list[dict[float, float]], columns: list[list[float | None]]) -> list[dict]:
            """Eine Serie je Zähler. Bei mehreren mit Menge und Anteil für die Zeilen unter dem Diagramm."""
            if entity_id:
                return [{"name": name, "entity_id": entity_id, "values": columns[0]}]
            values = [round(max(sum(series.values()), 0.0), 3) for series in per_meter]
            return [
                {
                    "name": self._display_name(eid, ""), "entity_id": eid, "value": value,
                    "share": round(value / sum(values) * 100, 1) if sum(values) > 0 else None, "values": column,
                }
                for eid, value, column in zip(meters, values, columns)
            ]

        if resolution == "hour" and range_key == "week":
            # Stundenwerte der Woche, die Vorwoche nach Position (Stunde n der Woche) daneben. In einer Woche mit
            # Zeitumstellung sind es 167 oder 169 Stunden; die Vorwoche wird dann am Ende gekürzt oder aufgefüllt.
            hours = self._week_hours(window_start)
            prev_start = query_mod._window(range_key, now.astimezone(tz), offset - 1)[0]  # noqa: SLF001
            prev_hours = self._week_hours(prev_start)
            current_h = [self._entity_hourly_series(eid, window_start, window_end, now, cache)[0] for eid in meters]
            previous_h = self._series_merge(
                *[self._entity_hourly_series(eid, prev_start, window_start, now, cache)[0] for eid in meters]
            )
            prev_values = [previous_h.get(ts) for ts in prev_hours]
            prev_values = (prev_values + [None] * len(hours))[: len(hours)]
            return {
                **result, "resolution": "hour", "keys": list(range(len(hours))), "labels": self._hour_labels(hours),
                "series": rows(current_h, [self._tile_nonneg([series.get(ts) for ts in hours]) for series in current_h]),
                "previous": {"name": previous_label, "values": self._tile_nonneg(prev_values)} if meters else None,
                "total": round(max(sum(self._series_merge(*current_h).values()), 0.0), 3),
            }
        current = [self._entity_series(eid, range_key, offset, now, cache)[0] for eid in meters]
        previous = self._series_merge(*[self._entity_series(eid, range_key, offset - 1, now, cache)[0] for eid in meters])
        # Ohne Zähler bleibt die Achse stehen, die Serien sind leer. Die Achse hängt nur vom Zeitraum ab.
        aligned = [eb.align(series, previous, range_key, window_start, tz) for series in current or [{}]]
        axis = aligned[0]["keys"]
        return {
            **result, "resolution": "day", "keys": axis, "labels": self._tile_labels(range_key, axis, window_start),
            "series": rows(current, [self._tile_nonneg(one["current"]) for one in aligned]) if meters else [],
            "previous": {"name": previous_label, "values": self._tile_nonneg(aligned[0]["previous"])} if meters else None,
            "total": round(max(sum(self._series_merge(*current).values()), 0.0), 3),
        }

    def _week_hours(self, window_start: datetime) -> list[float]:
        """Anfang jeder Stunde der Woche ab ``window_start`` (lokaler Montag 0:00) bis zum nächsten Montag 0:00:
        168 Stunden, in einer Woche mit Zeitumstellung 167 oder 169. In absoluten Sekunden gezählt, damit die
        doppelte Stunde im Oktober zweimal und die fehlende im März gar nicht vorkommt."""
        start = window_start.timestamp()
        end = (window_start.replace(tzinfo=None) + timedelta(days=7)).replace(tzinfo=self.deps.tz).timestamp()
        return [float(ts) for ts in range(int(start), int(end), 3600)]

    def _hour_labels(self, hours: list[float]) -> list[str]:
        """„Mo 30. 14:00“ je Stunde: Tag und Uhrzeit, weil die Achse über sieben Tage läuft."""
        labels = []
        for ts in hours:
            local = datetime.fromtimestamp(ts, self.deps.tz)
            labels.append(f"{tr(_WEEKDAY_LABELS[local.weekday()])} {local.day}. {local.hour:02d}:00")
        return labels

    def _tile_soc_hourly(
        self, config: dict, window_start: datetime, hours: list[float], read_cache: query_mod.QueryReadCache | None,
    ) -> list[float | None] | None:
        """Ladestand je Stunde über die Woche (Auflösung „Stunde“, Roadmap 1.94), kapazitätsgewichtet wie
        _tile_soc. Stunden ohne Messwert bleiben Lücke, nicht 0 %."""
        if not hours:
            return None
        now = datetime.now(self.deps.tz)
        cache = read_cache if read_cache is not None else query_mod.QueryReadCache()
        window_end = datetime.fromtimestamp(hours[-1] + 3600, self.deps.tz)
        weighted: dict[float, list[tuple[float, float]]] = {}
        for sp in config.get("speicher") or []:
            soc_id = sp.get("soc_entity_id")
            if not soc_id:
                continue
            series, _stale = self._entity_hourly_series(soc_id, window_start, window_end, now, cache)
            weight = self._resolve_speicher_capacity(sp, now, cache) or 1.0
            for ts, mean in series.items():
                weighted.setdefault(ts, []).append((mean, weight))
        if not weighted:
            return None
        return [round(self._capacity_weighted_avg(weighted[ts]), 1) if ts in weighted else None for ts in hours]

    def _tile_soc(
        self, config: dict, range_key: str, offset: int, window_start: datetime,
        read_cache: query_mod.QueryReadCache | None,
    ) -> list[float | None] | None:
        """Ladestand in % je Achsenposition, über alle Speicher mit SOC-Sensor kapazitätsgewichtet
        gemittelt; None ohne SOC-Sensor oder Daten. Nur bei Stunde und Tag: bei Monat und Jahr wäre es
        ein grober Mittelwert je Bucket, der ein Bild vortäuscht. Eigene Abfrage statt der Serie aus
        compute_flow, weil _entity_series fehlende Buckets zu 0 macht, was bei einem Messwert als
        Ladestand 0 % erschiene."""
        if range_key not in ("hour", "day"):
            return None
        now = datetime.now(self.deps.tz)
        cache = read_cache if read_cache is not None else query_mod.QueryReadCache()
        weighted: dict[int, list[tuple[float, float]]] = {}
        for sp in config.get("speicher") or []:
            soc_id = sp.get("soc_entity_id")
            if not soc_id:
                continue
            result = query_mod.query_series(
                self.deps.data_dir, self.deps.index, soc_id, range_key, self.deps.tz, now,
                offset=offset, read_cache=cache,
            )
            points = {p["ts"]: p["value"] for p in result["points"] if p["value"] is not None}
            weight = self._resolve_speicher_capacity(sp, now, cache) or 1.0
            for key, mean in eb.fold_mean(points, range_key, self.deps.tz).items():
                weighted.setdefault(key, []).append((mean, weight))
        if not weighted:
            return None
        return [
            round(self._capacity_weighted_avg(weighted[key]), 1) if key in weighted else None
            for key in eb.axis_keys(range_key, window_start)
        ]

    @staticmethod
    def _tile_nonneg(values: list[float | None]) -> list[float | None]:
        """Negative Bucket-Werte (nach einem Zählerreset) auf 0 kappen: sie ergäben negative Balkenstücke und in
        der Prozentansicht Anteile unter 0 oder über 100 %. Lücken (None) bleiben Lücken."""
        return [None if value is None else max(value, 0.0) for value in values]

    @staticmethod
    def _tile_labels(range_key: str, axis: list[int], window_start: datetime) -> list[str]:
        """Beschriftung je Achsenposition: Minute, Uhrzeit, Wochentag, Tag, Monatskürzel, Jahr."""
        if range_key == "hour":
            return [f"{window_start.hour:02d}:{key:02d}" for key in axis]
        if range_key == "day":
            return [f"{key:02d}:00" for key in axis]
        if range_key == "week":
            # Wochentag + Datum ("Mo 30.", "Di 1."): die Woche geht oft über einen Monatswechsel.
            return [f"{tr(_WEEKDAY_LABELS[key])} {(window_start + timedelta(days=key)).day}." for key in axis]
        if range_key == "year":
            return [tr(_MONTH_NAMES_DE[key - 1])[:3] for key in axis]
        if range_key == "decade":
            return [str(window_start.year + key) for key in axis]
        return [str(key) for key in axis]

    def _speicher_efficiency(
        self, speichers_with_both: list[dict], now: datetime, read_cache: query_mod.QueryReadCache,
    ) -> float | None:
        """Wirkungsgrad mit kurzlebigem Cache.

        Die Berechnung darunter liest die GESAMTE Historie (range "decade") und
        kostete damit bei jedem Seitenaufruf 71-72 ms — gemessen 15-19 % eines
        /energiedashboard/data-Requests und damit mehr als die Trends, bevor die
        ausgelagert wurden. Der Wert ändert sich dabei praktisch nicht: ein
        weiterer Tag Messdaten verschiebt einen über Jahre gemittelten
        Wirkungsgrad nicht sichtbar. Anders als die Trends lässt er sich aber
        nicht nachladen — er steht im Ring auf der Hauptseite.

        Deshalb on demand gecacht statt im Wartungsplaner vorberechnet
        (dasselbe Muster wie is_cleanup_alltime_stats_stale in index.py): der
        erste Aufruf nach Ablauf zahlt, alle folgenden sind kostenlos. Die
        Signatur enthält die beteiligten Entitäten und die konfigurierte
        Kapazität — ändert sich die Rollenzuordnung, ist der Cache sofort
        ungültig, ohne dass jemand an eine Invalidierung denken muss. Bewusst
        die KONFIGURIERTEN Kapazitätsfelder, nicht der aufgelöste Messwert:
        sonst verwürfe ein schwankender Kapazitätssensor den Cache ständig.

        Ein "checked_at" aus der Zukunft (Systemzeit zurückgestellt) gilt als
        abgelaufen — sonst hinge ein falscher Wert bis zum Aufholen der Uhr fest.
        """
        signatur = json.dumps(
            [
                [
                    sp.get("laden_entity_id"), sp.get("entladen_entity_id"),
                    sp.get("soc_entity_id"), sp.get("capacity_entity_id"), sp.get("capacity_kwh"),
                ]
                for sp in speichers_with_both
            ],
            sort_keys=True,
        )
        raw = self.deps.index.get_setting(SETTING_EFFICIENCY_CACHE, "")
        if raw:
            try:
                eintrag = json.loads(raw)
            except (TypeError, ValueError):
                eintrag = None
            if isinstance(eintrag, dict) and eintrag.get("signatur") == signatur:
                alter = now.timestamp() - (eintrag.get("checked_at") or 0)
                if 0 <= alter < EFFICIENCY_CACHE_TTL_SECONDS:
                    return eintrag.get("value")
        wert = self._compute_speicher_efficiency(speichers_with_both, now, read_cache)
        self.deps.index.set_setting(
            SETTING_EFFICIENCY_CACHE,
            json.dumps({"signatur": signatur, "checked_at": now.timestamp(), "value": wert}),
        )
        return wert

    def _compute_speicher_efficiency(
        self, speichers_with_both: list[dict], now: datetime, read_cache: query_mod.QueryReadCache,
    ) -> float | None:
        # Selbst berechnet statt manuell im Setup einzutragen (vorher
        # "Wirkungsgrad"-Feld, ohne Auswirkung auf die Berechnung) —
        # Entladung/Ladung über die GESAMTE bisherige Historie statt nur
        # die angezeigte Periode, weil sich ein unterschiedlicher Start-/
        # End-Füllstand über viele Lade-/Entladezyklen hinweg
        # herausmittelt und so eine deutlich stabilere Schätzung ergibt.
        # "decade" (10 Jahre) ist der größte vorhandene range_key in
        # query.py und deckt die Speicher-Lebensdauer damit praktisch
        # immer komplett ab. Über mehrere Speicher hinweg werden Ladung
        # und (korrigierte) Entladung SUMMIERT statt als Schnitt der
        # einzelnen Quoten gemittelt — ergibt denselben blended
        # Wirkungsgrad, den man bekäme, behandelte man alle Speicher als
        # einen einzigen großen (korrekt gewichtet nach tatsächlichem
        # Energiedurchsatz statt nach Anzahl Speicher).
        total_laden_all = 0.0
        total_entladen_all = 0.0
        total_corrected_laden = 0.0
        for sp in speichers_with_both:
            laden_all, _ = self._entity_series(sp["laden_entity_id"], "decade", 0, now, read_cache)
            entladen_all, _ = self._entity_series(sp["entladen_entity_id"], "decade", 0, now, read_cache)
            laden_all_total = self._series_total(laden_all)
            entladen_all_total = self._series_total(entladen_all)
            total_laden_all += laden_all_total
            total_entladen_all += entladen_all_total

            # Korrektur um den aktuell noch im Speicher steckenden
            # Füllstand: ohne sie zählt "Ladung" auch Energie mit, die
            # noch gar nicht wieder entladen wurde (verfälscht die Quote
            # vor allem bei kurzer Historie oder kurz nach einer großen
            # Ladung). Nötig dafür: SOC am Anfang UND am Ende der
            # Historie plus eine hinterlegte Kapazität — fehlt eins
            # davon, bleibt es bei der einfachen (unkorrigierten) Menge
            # dieses Speichers als Fallback.
            capacity_kwh = sp.get("_resolved_capacity_kwh")
            corrected = laden_all_total
            if capacity_kwh and sp.get("soc_entity_id"):
                soc_all, _ = self._entity_series(sp["soc_entity_id"], "decade", 0, now, read_cache)
                if len(soc_all) >= 2:
                    soc_start = soc_all[min(soc_all)]
                    soc_end = soc_all[max(soc_all)]
                    delta_kwh = (soc_end - soc_start) / 100.0 * capacity_kwh
                    corrected = laden_all_total - delta_kwh
            total_corrected_laden += corrected

        if total_corrected_laden > 0:
            return round(max(0.0, min(1.0, total_entladen_all / total_corrected_laden)) * 100, 1)
        elif total_laden_all > 0:
            return round(max(0.0, min(1.0, total_entladen_all / total_laden_all)) * 100, 1)
        return None

    def compute_period_comparison(
        self, config: dict, range_key: str, offset: int, current: dict,
        read_cache: query_mod.QueryReadCache,
    ) -> tuple[dict, dict, dict]:
        """(kpi_compare, Kennzahlen aktuell, Kennzahlen Vorperiode) für den
        "vs. Vorperiode"-Vergleich.

        Rollierend (continuous=True, endet exakt "jetzt" statt an der
        Kalendergrenze) NUR für die aktuell noch laufende Periode (offset=0) —
        dort wäre ein kalendarischer Vergleich unfair, weil "heute bis 8 Uhr"
        gegen "gestern komplett" anträte. Für eine bereits abgeschlossene
        Periode (offset<0) dagegen kalendarisch, exakt wie der angezeigte Wert
        selbst: sonst vergleicht die Prozentzahl ein an "jetzt" verankertes
        Fenster, das mit der angezeigten Kalenderperiode nichts mehr zu tun hat
        — beobachtet als "Tag N zeigt weniger kWh als Tag N-1, der Vergleich
        aber +X %".

        Diese Regel stand wortgleich in /energiedashboard/data UND im
        Energiebericht. Genau die Konstellation, in der ein Fehler einmal
        behoben und beim zweiten Vorkommen vergessen wird — deshalb hier an
        einer Stelle, wo sie sich auch ohne laufende App testen lässt.
        """
        if offset == 0:
            rolling_current = self.compute_flow(
                config, range_key, offset, continuous=True, read_cache=read_cache,
            )
            rolling_previous = self.compute_flow(
                config, range_key, offset - 1, continuous=True, read_cache=read_cache,
            )
        else:
            rolling_current = current
            # skip_quality: gebraucht werden nur die Energiemengen und Quoten (Vergleich, Autarkie, Eigenverbrauch).
            # Ohne die Markierung rechnete die Vorperiode Kosten, Auffälligkeiten (je drei weitere Perioden),
            # Speicher-Wirkungsgrad und Datenqualität mit und kostete damit etwa das Doppelte. Der laufende Fall
            # oben (continuous) überspringt dasselbe ohnehin.
            rolling_previous = self.compute_flow(
                config, range_key, offset - 1, skip_quality=True, read_cache=read_cache,
            )
        return (
            self._compare_kpi(rolling_current["kpi"], rolling_previous["kpi"]),
            rolling_current["kpi"],
            rolling_previous["kpi"],
        )

    def compute_trends(
        self, config: dict, read_cache: query_mod.QueryReadCache | None = None,
    ) -> dict:
        """Die vier Ring-Trends (Wirkungsgrad/Autarkie/Eigenverbrauch/
        Speicher-SOC) als eigener, nachgeladener Datensatz.

        Vorher liefen diese Berechnungen in compute_flow() mit und damit bei
        JEDEM Laden des Dashboards — gemessen 74 % der Rechenzeit eines
        /energiedashboard/data-Requests (Tag-Ansicht) für Zahlen, die man erst
        nach einem Klick auf einen der Ringe überhaupt zu sehen bekommt.

        Zusätzlich hängen sie gar nicht am gewählten Zeitraum: alle vier gehen
        über die letzten drei KALENDERJAHRE (siehe _monthly_sum_by_year()),
        unabhängig von range/offset. Sie bei jedem Umschalten zwischen Stunde/
        Tag/Monat/Jahr und bei jedem Perioden-Schritt neu zu berechnen, war
        also doppelt umsonst. Deshalb hier ohne range/offset-Parameter — ein
        Aufruf je Seitenaufruf genügt.

        Unterschied zum bisherigen Verhalten: der SOC-Trend hing vorher daran,
        ob im ANGEZEIGTEN Zeitraum SOC-Werte vorlagen (soc_period_pairs). Das
        war eine Kopplung ohne Grund — ob ein Drei-Jahres-Trend etwas zeigt,
        sollte nicht davon abhängen, ob ausgerechnet der gewählte Tag Werte
        hatte. Jetzt entscheidet allein, ob eine SOC-Entität zugeordnet ist."""
        now = datetime.now(self.deps.tz)
        if read_cache is None:
            read_cache = query_mod.QueryReadCache()
        speicher_list: list[dict] = config.get("speicher") or []

        def by_year_rows(monthly: dict[float, float], to_pct) -> list[dict]:
            """Gemeinsames Gerüst aller vier Trends: eine Zeile je Jahr mit
            fester 12-Slot-Sparkline (Jan..Dez). Fehlende Monate (vor
            Inbetriebnahme oder noch in der Zukunft) bleiben als Lücke im
            jeweiligen Slot, statt die Kurve zusammenzustauchen — so stehen
            Jan..Dez über alle Jahres-Zeilen an derselben x-Position und
            lassen sich direkt vergleichen (wie die 24 Stunden-Zellen im
            Tageslastprofil). to_pct(ts) gibt den Prozentwert oder None."""
            rows: dict[str, list[float | None]] = {}
            for ts in sorted(monthly):
                value = to_pct(ts)
                if value is None:
                    continue
                dt = datetime.fromtimestamp(ts, self.deps.tz)
                rows.setdefault(dt.strftime("%Y"), [None] * 12)[dt.month - 1] = value
            return [{"year": year_key, "months": rows[year_key]} for year_key in sorted(rows)]

        # --- Speicher-SOC: kapazitätsgewichtetes Monatsmittel -------------
        # Ein Gauge (%) braucht keine Ratio-Rechnung, der Monats-Bucket IST
        # schon der Ø dieses Monats. Über mehrere Speicher hinweg gewichtet
        # gemittelt statt summiert (sonst bis zu 200 %) — dieselbe Begründung
        # wie bei speicher_soc in compute_flow().
        soc_weighted_sum: dict[float, float] = {}
        soc_weight_sum: dict[float, float] = {}
        for sp in speicher_list:
            if not sp.get("soc_entity_id"):
                continue
            sp_weight = self._resolve_speicher_capacity(sp, now, read_cache) or 1.0
            for ts, val in self._monthly_sum_by_year([sp["soc_entity_id"]], now, read_cache).items():
                soc_weighted_sum[ts] = soc_weighted_sum.get(ts, 0.0) + val * sp_weight
                soc_weight_sum[ts] = soc_weight_sum.get(ts, 0.0) + sp_weight
        speicher_soc_trend = by_year_rows(
            soc_weighted_sum,
            lambda ts: round(soc_weighted_sum[ts] / soc_weight_sum[ts], 1) if soc_weight_sum.get(ts) else None,
        )

        # --- Wirkungsgrad: Entladung/Ladung je Monat ----------------------
        # Bewusst OHNE die SOC-Korrektur des Momentanwerts (die lohnt vor allem
        # bei kurzen Fenstern) — hält den Trend einfach, statt je Monat eine
        # eigene Korrektur zu brauchen. += statt .update(), weil sich die
        # Zeitstempel MEHRERER Speicher im selben Monat überschneiden.
        speicher_laden_ids = [sp["laden_entity_id"] for sp in speicher_list if sp.get("laden_entity_id")]
        speicher_entladen_ids = [sp["entladen_entity_id"] for sp in speicher_list if sp.get("entladen_entity_id")]
        speichers_with_both = [
            sp for sp in speicher_list if sp.get("laden_entity_id") and sp.get("entladen_entity_id")
        ]
        monthly_laden = self._monthly_sum_by_year(
            [sp["laden_entity_id"] for sp in speichers_with_both], now, read_cache,
        )
        monthly_entladen = self._monthly_sum_by_year(
            [sp["entladen_entity_id"] for sp in speichers_with_both], now, read_cache,
        )
        speicher_efficiency_trend = by_year_rows(
            monthly_laden,
            lambda ts: (
                round(max(0.0, min(1.0, monthly_entladen.get(ts, 0.0) / monthly_laden[ts])) * 100, 1)
                if monthly_laden.get(ts, 0.0) > 0 else None
            ),
        )

        # --- Autarkie / Eigenverbrauch ------------------------------------
        # Dieselben Formeln wie in compute_flow(), nur monatlich. Statt die
        # komplette Bus-/Grundlast-Bilanz je Monat neu aufzubauen (aufwendig),
        # dieselbe Erhaltungs-Identität: bus_in = Netzbezug + Erzeugung +
        # Speicher-Entladung, Verbrauch = bus_in − Einspeisung − Speicherladung.
        erzeuger_ids = [erz["entity_id"] for erz in (config.get("erzeuger") or []) if erz.get("entity_id")]
        netzbezug_monthly = self._monthly_sum_by_year(grid_meters(config, "netzbezug"), now, read_cache)
        erzeugung_monthly = self._monthly_sum_by_year(erzeuger_ids, now, read_cache)
        einspeisung_monthly = self._monthly_sum_by_year(grid_meters(config, "einspeisung"), now, read_cache)
        entladen_monthly = self._monthly_sum_by_year(speicher_entladen_ids, now, read_cache)
        laden_monthly = self._monthly_sum_by_year(speicher_laden_ids, now, read_cache)
        alle_monate = {ts: 0.0 for ts in sorted(set(netzbezug_monthly) | set(erzeugung_monthly))}

        def monatsbilanz(ts: float) -> tuple[float, float, float, float]:
            netzbezug_month = max(netzbezug_monthly.get(ts, 0.0), 0.0)
            erzeugung_month = erzeugung_monthly.get(ts, 0.0)
            einspeisung_month = max(einspeisung_monthly.get(ts, 0.0), 0.0)
            bus_in_month = netzbezug_month + erzeugung_month + entladen_monthly.get(ts, 0.0)
            verbrauch_month = bus_in_month - einspeisung_month - laden_monthly.get(ts, 0.0)
            return netzbezug_month, erzeugung_month, einspeisung_month, verbrauch_month

        def autarkie_pct(ts: float) -> float | None:
            netzbezug_month, _erz, _ein, verbrauch_month = monatsbilanz(ts)
            if verbrauch_month <= 0:
                return None
            return round(max(0.0, min(1.0, 1 - netzbezug_month / verbrauch_month)) * 100, 1)

        def eigenverbrauch_pct(ts: float) -> float | None:
            _netz, erzeugung_month, einspeisung_month, _verbrauch = monatsbilanz(ts)
            if erzeugung_month <= 0:
                return None
            return round(max(0.0, min(1.0, (erzeugung_month - einspeisung_month) / erzeugung_month)) * 100, 1)

        return {
            "speicher_efficiency_trend": speicher_efficiency_trend,
            "speicher_soc_trend": speicher_soc_trend,
            "autarkie_trend": by_year_rows(alle_monate, autarkie_pct),
            "eigenverbrauch_trend": by_year_rows(alle_monate, eigenverbrauch_pct),
        }

    def compute_heatmap(
        self, config: dict, days: int = HEATMAP_DAYS, read_cache: query_mod.QueryReadCache | None = None,
        week_offset: int | None = None,
    ) -> dict:
        """Tageslastprofil: Verbrauch je Stunde für die letzten `days` Tage, mit ``week_offset`` stattdessen für
        die sieben Tage (Mo–So) der ISO-Woche mit diesem Versatz (Zeitraum „Woche“ im Dashboard). Tage dieser
        Woche, die noch kommen, bleiben als Zeile mit leeren Zellen stehen, damit die Woche immer sieben Zeilen
        hat; ihre Beschriftung trägt dann das Datum („Mo 30.“), weil die Woche über einen Monatswechsel gehen kann.
        Kein zweiter Datenpfad — nutzt dieselbe (kumulierte) "Verbrauch"-
        Sparkline wie die KPI-Kachel je Tag und rechnet sie durch
        Rückwärts-Differenzieren wieder in einzelne Stunden-Deltas um, statt
        die Rollen-Summen ein zweites Mal separat zu holen. Der heutige Tag
        (offset=0) liefert dabei naturgemäß nur Stunden bis "jetzt" — auf 24
        Einträge mit None für die noch bevorstehenden Stunden aufgefüllt,
        damit jede Zeile gleich viele Zellen hat (Frontend blendet None-
        Zellen nur aus, statt die Zeile zu verkürzen).

        read_cache optional durchgereicht — die HEATMAP_DAYS-vielen
        compute_flow()-Aufrufe hier fragen dieselben Rollen-Entitäten für oft
        benachbarte (häufig sogar in derselben Monatsdatei liegende) Tage ab;
        ein gemeinsamer Cache erspart das mehrfache Neueinlesen."""
        if read_cache is None:
            read_cache = query_mod.QueryReadCache()
        rows: list[dict] = []
        max_value = 0.0
        if week_offset is not None:
            now_local = datetime.now(self.deps.tz)
            week_start = query_mod._window("week", now_local, min(week_offset, 0))[0]  # noqa: SLF001 — siehe Modul-Docstring
            # Versatz jedes Wochentags zu heute in Tagen, über das Kalenderdatum (nicht über Sekunden, sonst
            # verrutscht ein Tag in einer Woche mit Zeitumstellung); neueste zuerst wie im Zweig unten.
            day_offsets = [
                ((week_start + timedelta(days=i)).date() - now_local.date()).days for i in range(6, -1, -1)
            ]
        else:
            day_offsets = list(range(0, -days, -1))
        for offset in day_offsets:
            if offset > 0:
                day_local = datetime.combine(now_local.date() + timedelta(days=offset), datetime.min.time())
                rows.append({"label": f"{tr(_WEEKDAY_LABELS[day_local.weekday()])} {day_local.day}.", "hours": [None] * 24})
                continue
            flow = self.compute_flow(config, "day", offset, skip_quality=True, read_cache=read_cache)
            cumulative = flow["kpi_series"]["verbrauch"]
            # Nach lokaler Stunde einsortieren statt nach Position: Fehlt eine Stunde (HA-Ausfall 02–05 Uhr), bleibt
            # ihre Zelle leer, statt dass alle späteren Werte nach links rutschen; an Zeitumstellungstagen
            # (23/25 Stunden) landen die Werte ebenfalls in der richtigen Spalte (Code-Review D-N2).
            hourly: list[float | None] = [None] * 24
            previous = 0.0
            for bucket_ts, value in zip(flow["verbrauch_bucket_ts"], cumulative, strict=True):
                delta = round(value - previous, 3)
                previous = value
                hour = datetime.fromtimestamp(bucket_ts, self.deps.tz).hour
                hourly[hour] = round((hourly[hour] or 0.0) + delta, 3)
                max_value = max(max_value, hourly[hour])
            day_local = datetime.fromtimestamp(flow["window_start_ts"], self.deps.tz)
            label = tr(_WEEKDAY_LABELS[day_local.weekday()])
            rows.append({"label": f"{label} {day_local.day}." if week_offset is not None else label, "hours": hourly})
        rows.reverse()  # älteste Tag zuerst
        return {"rows": rows, "max_value": round(max_value, 3)}

    def compute_heatmap_weekday(
        self, config: dict, range_key: str, offset: int = 0,
        read_cache: query_mod.QueryReadCache | None = None,
    ) -> dict:
        """Tageslastprofil bei Monat/Jahr: Verbrauch je Wochentag/Stunde, über
        alle im Zeitraum liegenden Kalendertage gemittelt (Mo-So statt sieben
        konkreter Kalendertage wie bei compute_heatmap()) — Grundlage für den
        Wochentags-Modus des Tageslastprofils.

        Baut dieselbe Verbrauch-Formel wie compute_flow() nach (Verbraucher-
        Summe + geklemmte Grundlast), aber aus Stunden-Buckets über den
        GESAMTEN Zeitraum (query_hourly_counter_series(), gespeist aus der
        zusätzlichen stunde.parquet-Stufe, siehe entities.hourly_rollup) statt
        über HEATMAP_DAYS einzelne compute_flow()-Aufrufe je Kalendertag wie
        compute_heatmap() — nur so lässt sich nach Wochentag UND Stunde
        gruppieren, nicht nur nach Kalendertag, und bleibt bei einer
        Jahresansicht trotzdem mit wenigen Parquet-Lesevorgängen günstig statt
        365 Einzel-Tagesabfragen."""
        if range_key not in ("month", "year"):
            raise HTTPException(status_code=400, detail=tr("Nur 'month' oder 'year' unterstützt"))
        if read_cache is None:
            read_cache = query_mod.QueryReadCache()
        now = datetime.now(self.deps.tz)
        window_start, window_end, _period_end = query_mod._window(range_key, now, offset)  # noqa: SLF001 — siehe Modul-Docstring

        def hourly(entity_id: str | None) -> dict[float, float]:
            if not entity_id:
                return {}
            entity = self.deps.index.get_entity(entity_id)
            if entity is None or entity["aggregation_type"] != "counter":
                # Fehlkonfigurierte Nicht-Zähler-Rolle — wird bereits an
                # anderer Stelle (_check_entity_metadata) als Einrichtungsfehler
                # gemeldet, hier einfach ignorieren statt falsche Zähler-
                # Delta-Logik auf Rohwerte anzuwenden.
                return {}
            scale = energy_unit_scale(entity["unit"])
            return {
                ts: value * scale
                for ts, value in query_mod.query_hourly_counter_series(
                    self.deps.data_dir, self.deps.index, entity_id, window_start, window_end,
                    self.deps.tz, now, read_cache,
                ).items()
            }

        speicher_list = config.get("speicher") or []
        netzbezug_series = self._series_merge(*[hourly(eid) for eid in grid_meters(config, "netzbezug")])
        erzeuger_series_list = [
            hourly(erz.get("entity_id")) for erz in (config.get("erzeuger") or []) if erz.get("entity_id")
        ]
        speicher_entladen_series_list = [
            hourly(sp.get("entladen_entity_id")) for sp in speicher_list if sp.get("entladen_entity_id")
        ]
        speicher_laden_series_list = [
            hourly(sp.get("laden_entity_id")) for sp in speicher_list if sp.get("laden_entity_id")
        ]
        speicher_entladen_series = (
            self._series_merge(*speicher_entladen_series_list) if speicher_entladen_series_list else {}
        )
        speicher_laden_series = self._series_merge(*speicher_laden_series_list) if speicher_laden_series_list else {}
        # Nur die oberste Ebene: Geräte hinter einem Zwischenzähler sind in dessen Wert schon enthalten.
        _kinder, kind_ids = cascade_structure(config.get("verbraucher") or [])
        verbraucher_series_list = [
            hourly(verbraucher.get("entity_id"))
            for verbraucher in (config.get("verbraucher") or [])
            if verbraucher.get("entity_id") and verbraucher["entity_id"] not in kind_ids
        ]
        einspeisung_series = self._series_merge(*[hourly(eid) for eid in grid_meters(config, "einspeisung")])

        erzeugung_series = self._series_merge(*erzeuger_series_list) if erzeuger_series_list else {}
        verbraucher_total_series = self._series_merge(*verbraucher_series_list) if verbraucher_series_list else {}
        bus_in_series = self._series_merge(netzbezug_series, erzeugung_series, speicher_entladen_series)
        grundlast_series = self._series_merge(
            bus_in_series, verbraucher_total_series, einspeisung_series, speicher_laden_series,
            factors=[1.0, -1.0, -1.0, -1.0],
        )
        grundlast_clamped = {ts: max(v, 0.0) for ts, v in grundlast_series.items()}
        verbrauch_series = self._series_merge(verbraucher_total_series, grundlast_clamped)

        buckets: dict[tuple[int, int], list[float]] = {}
        for ts, value in verbrauch_series.items():
            local = datetime.fromtimestamp(ts, self.deps.tz)
            buckets.setdefault((local.weekday(), local.hour), []).append(value)

        max_value = 0.0
        rows: list[dict] = []
        for weekday in range(7):
            hours: list[float | None] = []
            for hour in range(24):
                values = buckets.get((weekday, hour))
                if not values:
                    hours.append(None)
                    continue
                avg = round(sum(values) / len(values), 3)
                hours.append(avg)
                max_value = max(max_value, avg)
            rows.append({"label": tr(_WEEKDAY_LABELS[weekday]), "hours": hours})

        return {"rows": rows, "max_value": round(max_value, 3)}

    def _monatsverlauf_for_year(
        self, config: dict, year: int, now: datetime, read_cache: query_mod.QueryReadCache,
    ) -> list[dict]:
        """Erzeugung/Verbrauch/Netzbezug/Autarkie je Monat EINES Kalenderjahres,
        für den Monatsverlauf-Abschnitt im Energiebericht (Jahr). Dieselbe
        Erhaltungs-Identität und dieselben _monthly_sum_by_year()-Bausteine
        wie beim Autarkie-/Eigenverbrauch-Trend in compute_flow() (siehe
        dort) — hier aber nur die Roh-kWh-Werte statt nur der Quote, und
        gefiltert auf ein einzelnes Jahr statt aller drei zusammengeführt.
        _monthly_sum_by_year() selbst deckt nur die letzten 3 Kalenderjahre
        ab (dieselbe Begründung wie dort) — bei einem älteren Berichtsjahr
        bleibt dieser Abschnitt dadurch leer, statt falsche/fehlende Werte
        vorzutäuschen."""
        erzeuger_ids = [erz.get("entity_id") for erz in (config.get("erzeuger") or []) if erz.get("entity_id")]
        speicher_list = config.get("speicher") or []
        speicher_entladen_ids = [sp.get("entladen_entity_id") for sp in speicher_list if sp.get("entladen_entity_id")]
        speicher_laden_ids = [sp.get("laden_entity_id") for sp in speicher_list if sp.get("laden_entity_id")]
        netzbezug_monthly = self._monthly_sum_by_year(grid_meters(config, "netzbezug"), now, read_cache)
        erzeugung_monthly = self._monthly_sum_by_year(erzeuger_ids, now, read_cache)
        einspeisung_monthly = self._monthly_sum_by_year(grid_meters(config, "einspeisung"), now, read_cache)
        entladen_monthly = self._monthly_sum_by_year(speicher_entladen_ids, now, read_cache)
        laden_monthly = self._monthly_sum_by_year(speicher_laden_ids, now, read_cache)
        rows_by_month: dict[int, dict] = {}
        for ts in sorted(set(netzbezug_monthly) | set(erzeugung_monthly)):
            dt = datetime.fromtimestamp(ts, self.deps.tz)
            if dt.year != year:
                continue
            netzbezug_month = max(netzbezug_monthly.get(ts, 0.0), 0.0)
            erzeugung_month = erzeugung_monthly.get(ts, 0.0)
            einspeisung_month = max(einspeisung_monthly.get(ts, 0.0), 0.0)
            entladen_month = entladen_monthly.get(ts, 0.0)
            laden_month = laden_monthly.get(ts, 0.0)
            bus_in_month = netzbezug_month + erzeugung_month + entladen_month
            verbrauch_month = bus_in_month - einspeisung_month - laden_month
            autarkie_month = None
            if verbrauch_month > 0:
                autarkie_month = round(max(0.0, min(1.0, 1 - netzbezug_month / verbrauch_month)) * 100, 1)
            rows_by_month[dt.month] = {
                "name": tr(_MONTH_NAMES_DE[dt.month - 1]),
                "erzeugung": round(erzeugung_month, 1),
                "verbrauch": round(verbrauch_month, 1),
                "netzbezug": round(netzbezug_month, 1),
                "autarkie": autarkie_month,
            }
        return [rows_by_month[m] for m in sorted(rows_by_month)]

    def _anomalien_for_months(
        self, config: dict, year: int, now: datetime, read_cache: query_mod.QueryReadCache,
    ) -> list[dict]:
        """Auffälligkeiten je bereits vergangenem Monat EINES Kalenderjahres,
        für den Energiebericht (Jahr) — ruft compute_flow() für jeden Monat
        einzeln auf (dieselbe Methode wie die Tageslastprofil-Heatmap für
        ~90 Tage, unkritisch in der Kostenwirkung für eine einmalige,
        gezielte Aktion statt eines Live-Seitenaufrufs), damit die
        Auffälligkeiten-Erkennung exakt dieselbe ist wie live im Dashboard
        für den jeweiligen Monat — keine zweite, eigene Schwellenwert-Logik
        nur für den Bericht."""
        base_total_months = now.year * 12 + (now.month - 1)
        result: list[dict] = []
        for month in range(1, 13):
            offset = (year * 12 + (month - 1)) - base_total_months
            if offset > 0:
                break
            flow = self.compute_flow(config, "month", offset, read_cache=read_cache)
            for anomaly in flow.get("anomalien") or []:
                result.append({"month": tr(_MONTH_NAMES_DE[month - 1]), **anomaly})
        return result

    def _page_context(self, request: Request, assign: list[str] | None = None, setup: str = "") -> dict:
        config = _load_config(self.deps.index)
        options = {option["entity_id"]: option for option in self._entity_options()}
        valid = [value for value in (assign or [])[:MAX_ASSIGN] if apply_assignments(config, [value], options)[1]]
        return {
            "assign_query": urlencode([("assign", value) for value in valid]),
            # ?setup=bericht (Link „Abschnitte anpassen“ im Energiebericht): Setup gleich öffnen und
            # zum Feld „Energiebericht“ scrollen. /energiedashboard/setup allein ist nur ein Fragment.
            "open_setup": setup if setup in ("bericht",) else "",
            "configured": _is_configured(config),
            "enabled": _is_enabled(self.deps.index),
            "config": config,
            # Erster und letzter Tag des Archivs für den Kalender der Stichtag-Leiste im Reiter „Langzeit“.
            **calendar_bounds(self.deps.index.list_entities(), self.deps.tz),
            **self.deps.app_root_context(request),
        }

    def router(self) -> APIRouter:
        router = APIRouter()
        deps = self.deps

        @router.get("/energiedashboard", response_class=HTMLResponse)
        def energiedashboard_page(
            request: Request, assign: list[str] = Query(default=[]), setup: str = Query(""),
        ) -> HTMLResponse:
            return deps.templates.TemplateResponse(
                request, "energiedashboard.html", self._page_context(request, assign, setup)
            )

        @router.post("/energiedashboard/enable")
        def energiedashboard_enable() -> dict:
            deps.index.set_setting(SETTING_ENABLED, "1")
            return {"enabled": True}

        @router.post("/energiedashboard/disable")
        def energiedashboard_disable() -> dict:
            # Konfiguration bleibt erhalten — Deaktivieren blendet die Funktion
            # nur aus, erneutes Aktivieren zeigt sofort wieder denselben Stand.
            deps.index.set_setting(SETTING_ENABLED, "0")
            return {"enabled": False}

        @router.get("/energiedashboard/setup/vorschlaege")
        def energiedashboard_setup_suggestions() -> dict:
            """Zuordnungen aus den Rollen des Energie-Dashboards von Home Assistant für „Aus Home Assistant übernehmen“
            (nichts wird gespeichert). Alle archivierten Entitäten mit einer Rolle zählen, nicht nur kürzlich übernommene.

            Bewusst ohne Blick in die gespeicherte Konfiguration: Die Einrichtung vergleicht selbst mit ihrem (womöglich noch
            ungespeicherten) Stand und zeigt je Vorschlag „bisher → neu“, auch wenn ein Feld schon belegt ist."""
            # Erst hier importiert: selection_roles importiert dieses Modul.
            from . import selection_catalog, selection_roles

            catalog = selection_catalog.load(deps.data_dir)
            if catalog is None:
                return {"has_catalog": False, "proposals": []}
            options = {option["entity_id"]: option for option in self._entity_options()}
            ids = [row["entity_id"] for row in catalog["entities"] if row.get("energy_role") and row["entity_id"] in options]
            proposals = [
                {"target": item["target"], "assign": item["assign"], "confidence": item["confidence"]}
                for item in selection_roles.energie_proposals({}, catalog["entities"], ids)
                if apply_assignments({}, [item["assign"]], options)[1]
            ]
            return {"has_catalog": True, "proposals": proposals}

        @router.get("/energiedashboard/setup", response_class=HTMLResponse)
        def energiedashboard_setup_form(request: Request, assign: list[str] = Query(default=[])) -> HTMLResponse:
            config = _load_config(deps.index)
            options = {option["entity_id"]: option for option in self._entity_options()}
            config, prefill_count = apply_assignments(config, assign, options)
            # Aufgelöste Kapazität je bereits konfiguriertem Speicher (nur für
            # dessen capacity_entity_id, nicht für jede Entität in
            # entity_options — dieselbe Berechnung wie im Datenendpunkt,
            # siehe _resolve_speicher_capacity) — die Kachel zeigt damit auch
            # bei Entitäts-Zuordnung eine echte kWh-Zahl statt nur des
            # Entitätsnamens (Kontrolle der Wh/kWh-Umrechnung, ohne dafür das
            # Popup öffnen zu müssen). entities.last_value (der günstigere
            # Fallback in _entity_options()) ist für viele Kapazitäts-
            # Sensoren leer (siehe Kommentar dort) — hier wird stattdessen
            # der tatsächlich letzte archivierte Rohwert gelesen.
            now = datetime.now(self.deps.tz)
            read_cache = query_mod.QueryReadCache()
            resolved_capacities = {
                sp["capacity_entity_id"]: self._resolve_speicher_capacity(sp, now, read_cache)
                for sp in (config.get("speicher") or [])
                if sp.get("capacity_entity_id")
            }
            return deps.templates.TemplateResponse(
                request, "_energiedashboard_setup.html",
                {
                    "config": config, "entity_options": self._entity_options(), "prefill_count": prefill_count,
                    "resolved_capacities": resolved_capacities,
                    "anomalie_schwelle_options": list(ANOMALIE_SCHWELLE_LABELS.items()),
                    "bericht_rows": _bericht_setup_rows(config),
                    **deps.app_root_context(request),
                },
            )

        @router.post("/energiedashboard/setup", response_class=HTMLResponse)
        def energiedashboard_setup_save(
            request: Request,
            hub_name: str = Form(""),
            netzbezug: str = Form(""),
            netzbezug_name: str = Form(""),
            netzbezug_weitere_entity_id: list[str] = Form([]),
            einspeisung: str = Form(""),
            einspeisung_name: str = Form(""),
            einspeisung_weitere_entity_id: list[str] = Form([]),
            erzeuger_entity_id: list[str] = Form([]),
            erzeuger_name: list[str] = Form([]),
            erzeuger_kwp: list[str] = Form([]),
            speicher_name: list[str] = Form([]),
            speicher_laden_entity_id: list[str] = Form([]),
            speicher_entladen_entity_id: list[str] = Form([]),
            speicher_soc_entity_id: list[str] = Form([]),
            speicher_capacity_kwh: list[str] = Form([]),
            speicher_capacity_entity_id: list[str] = Form([]),
            verbraucher_entity_id: list[str] = Form([]),
            verbraucher_beleg: list[str] = Form([]),
            verbraucher_name: list[str] = Form([]),
            verbraucher_gruppe: list[str] = Form([]),
            verbraucher_parent: list[str] = Form([]),
            verbraucher_gruppen: list[str] = Form([]),
            preis_netzbezug: str = Form(""),
            preis_einspeisung: str = Form(""),
            preis_eigenverbrauch: str = Form(""),
            preis_netzbezug_fixed: str = Form(""),
            preis_einspeisung_fixed: str = Form(""),
            preis_eigenverbrauch_fixed: str = Form(""),
            grundpreis: str = Form(""),
            grundpreis_fixed: str = Form(""),
            co2_faktor_netzbezug_entity: str = Form(""),
            co2_faktor_netzbezug_fixed: str = Form(""),
            prognose_rest_heute_entity_id: str = Form(""),
            prognose_morgen_entity_id: str = Form(""),
            show_autarkie: str = Form(""),
            show_verbraucheranteile: str = Form(""),
            show_versorgungsanteile: str = Form(""),
            show_kostenanalyse: str = Form(""),
            show_co2: str = Form(""),
            show_tageslastprofil: str = Form(""),
            show_tageskalender: str = Form(""),
            show_bilanz_datenqualitaet: str = Form(""),
            show_sankey_legende: str = Form(""),
            bericht_kurzfazit: str = Form(""),
            bericht_detail: str = Form(""),
            bericht_tageskalender: str = Form(""),
            bericht_rekordtage: str = Form(""),
            bericht_auffaelligkeiten: str = Form(""),
            bericht_speicher_detail: str = Form(""),
            bericht_kennzahlen: str = Form(""),
            bericht_speicher: str = Form(""),
            bericht_kosten: str = Form(""),
            bericht_co2: str = Form(""),
            bericht_erzeuger: str = Form(""),
            bericht_verbraucher: str = Form(""),
            bericht_monatsverlauf: str = Form(""),
            bericht_laufende_summe: str = Form(""),
            show_verbraucher_kosten: str = Form(""),
            bericht_reihenfolge: list[str] = Form([]),
            bericht_vergleich: str = Form("vormonat"),
            verbraucheranteile_gruppieren: str = Form(""),
            anomalie_schwelle: str = Form("50"),
            kt_autark: str = Form(""),
            kt_sonnig: str = Form(""),
            kt_truebe: str = Form(""),
            kt_stark: str = Form(""),
            kt_schwach: str = Form(""),
            kt_einsp: str = Form(""),
            langzeit_zeigen: list[str] = Form([]),
            col_highlight: str = Form(""),
        ) -> HTMLResponse:
            # Leere und doppelte Zähler entfallen; fehlt der erste, rückt der nächste nach.
            bezug_ids = list(dict.fromkeys(eid.strip() for eid in (netzbezug, *netzbezug_weitere_entity_id) if eid.strip()))
            einspeise_ids = list(dict.fromkeys(eid.strip() for eid in (einspeisung, *einspeisung_weitere_entity_id) if eid.strip()))
            if not bezug_ids:
                raise HTTPException(status_code=422, detail=tr("Netzbezug ist Pflicht"))
            if anomalie_schwelle not in ANOMALIE_SCHWELLE_LABELS:
                raise HTTPException(status_code=422, detail=tr("Ungültige Auffälligkeiten-Schwelle"))

            if col_highlight and col_highlight not in COL_HIGHLIGHT_MODES:
                raise HTTPException(status_code=422, detail=tr("Ungültige Spaltenhervorhebung: {value}", value=col_highlight))
            # Abgewählt ist, was im Formular nicht angehakt ist; „energie“ lässt sich nicht abwählen.
            langzeit_ausblenden = [
                key for key in (*energie_langzeit.TABLE_BLOCKS[1:], *energie_langzeit.CARD_BLOCKS)
                if key not in langzeit_zeigen
            ]
            kenntage: dict[str, float] = {}
            for key, raw in (
                ("autark", kt_autark), ("sonnig", kt_sonnig), ("truebe", kt_truebe),
                ("speicher_stark", kt_stark), ("speicher_schwach", kt_schwach), ("einspeisung", kt_einsp),
            ):
                value = _parse_float(raw)
                low, high = energie_langzeit.KENNTAGE_LIMITS[key]
                if value is not None and low <= value <= high and value != energie_langzeit.KENNTAGE_DEFAULTS[key]:
                    kenntage[key] = value

            def pairs(
                entity_ids: list[str], names: list[str], gruppen: list[str] | None = None,
                parents: list[str] | None = None, kwps: list[str] | None = None,
                belege: list[str] | None = None,
            ) -> list[dict]:
                # Reihen ohne gewählte Entität (z. B. eine per "+ hinzufügen"
                # angelegte, dann leer gelassene Zeile) werden stillschweigend
                # übersprungen statt einer leeren Rolle gespeichert zu werden.
                # gruppen (nur für Verbraucher) ist ein optionaler, parallel
                # zu entity_ids/names übermittelter dritter Formular-Array —
                # ohne ihn (Erzeuger-Aufruf) bekommt kein Eintrag ein
                # "gruppe"-Feld.
                rows = []
                for idx, eid in enumerate(entity_ids):
                    if not eid.strip():
                        continue
                    row = {
                        "entity_id": eid.strip(),
                        "name": (names[idx] if idx < len(names) else "").strip(),
                    }
                    if kwps is not None:
                        # Anlagenleistung (nur Erzeuger), optional; nicht positiv gilt als nicht angegeben.
                        kwp = _parse_float(kwps[idx] if idx < len(kwps) else "")
                        if kwp is not None and kwp > 0:
                            row["kwp"] = kwp
                    if gruppen is not None:
                        row["gruppe"] = (gruppen[idx] if idx < len(gruppen) else "").strip() or None
                    if parents is not None:
                        # Zwischenzähler (Entity-ID eines anderen Verbrauchers); ein Gerät hat ENTWEDER
                        # eine Gruppe oder einen Zwischenzähler, damit der Energiefluss eindeutig bleibt.
                        parent = (parents[idx] if idx < len(parents) else "").strip()
                        if parent:
                            row["parent"] = parent
                            row["gruppe"] = None
                    if belege is not None:
                        beleg = _parse_ladebeleg(belege[idx] if idx < len(belege) else "")
                        if beleg:
                            row["ladebeleg"] = beleg
                    rows.append(row)
                return rows

            def speicher_rows(
                names: list[str], laden_ids: list[str], entladen_ids: list[str],
                soc_ids: list[str], capacities: list[str], capacity_entity_ids: list[str],
            ) -> list[dict]:
                # Eine Zeile zählt als "vorhanden", sobald mindestens EINE der
                # drei Entitäten gesetzt ist — Name/Kapazität allein wären ein
                # Speicher ohne jede Messgröße. Reihen ganz ohne jede Angabe
                # (z. B. eine per "+ hinzufügen" angelegte, dann leer
                # gelassene Zeile) werden stillschweigend übersprungen,
                # dasselbe Prinzip wie pairs() oben.
                max_len = max(
                    (len(names), len(laden_ids), len(entladen_ids), len(soc_ids), len(capacities), len(capacity_entity_ids)),
                    default=0,
                )
                rows = []
                for idx in range(max_len):
                    laden_id = (laden_ids[idx] if idx < len(laden_ids) else "").strip()
                    entladen_id = (entladen_ids[idx] if idx < len(entladen_ids) else "").strip()
                    soc_id = (soc_ids[idx] if idx < len(soc_ids) else "").strip()
                    if not (laden_id or entladen_id or soc_id):
                        continue
                    rows.append({
                        "name": (names[idx] if idx < len(names) else "").strip(),
                        "laden_entity_id": laden_id,
                        "entladen_entity_id": entladen_id,
                        "soc_entity_id": soc_id,
                        # Kapazität: nur positiv, sonst „nicht angegeben“ (negativ würde den gewichteten Schnitt kippen).
                        "capacity_kwh": next(
                            (c for c in [_parse_float(capacities[idx] if idx < len(capacities) else "")]
                             if c is not None and c > 0), None,
                        ),
                        # Entität hat Vorrang vor dem festen Wert (siehe
                        # _resolve_speicher_capacity in compute_flow) —
                        # capacity_kwh bleibt trotzdem gespeichert, damit ein
                        # späteres Entfernen der Entität nicht auch den
                        # zuletzt eingetragenen festen Wert verwirft.
                        "capacity_entity_id": (
                            capacity_entity_ids[idx] if idx < len(capacity_entity_ids) else ""
                        ).strip() or None,
                    })
                return rows

            speicher = speicher_rows(
                speicher_name, speicher_laden_entity_id, speicher_entladen_entity_id,
                speicher_soc_entity_id, speicher_capacity_kwh, speicher_capacity_entity_id,
            )

            def _cent_to_euro(text: str) -> float | None:
                # Formular nimmt den festen Preis bewusst in Cent/kWh entgegen
                # (z. B. "29" statt "0,29") — gespeichert wird er trotzdem in
                # Euro/kWh, damit die Config durchgängig dieselbe Einheit wie
                # die Preis-Entitäten verwendet (siehe _bucket_cost).
                cent = _parse_float(text)
                return round(cent / 100.0, 6) if cent is not None else None

            kosten = None
            preis_netzbezug_fixed_val = _cent_to_euro(preis_netzbezug_fixed)
            preis_einspeisung_fixed_val = _cent_to_euro(preis_einspeisung_fixed)
            preis_eigenverbrauch_fixed_val = _cent_to_euro(preis_eigenverbrauch_fixed)
            # Der Grundpreis steht dagegen in der Währung selbst (€ je Monat), nicht in Cent.
            grundpreis_fixed_val = _parse_float(grundpreis_fixed)
            if (
                preis_netzbezug.strip() or preis_einspeisung.strip() or preis_eigenverbrauch.strip()
                or grundpreis.strip() or grundpreis_fixed_val is not None
                or preis_netzbezug_fixed_val is not None
                or preis_einspeisung_fixed_val is not None
                or preis_eigenverbrauch_fixed_val is not None
            ):
                kosten = {
                    "preis_netzbezug": preis_netzbezug.strip() or None,
                    "preis_einspeisung": preis_einspeisung.strip() or None,
                    "preis_eigenverbrauch": preis_eigenverbrauch.strip() or None,
                    "preis_netzbezug_fixed": preis_netzbezug_fixed_val,
                    "preis_einspeisung_fixed": preis_einspeisung_fixed_val,
                    "preis_eigenverbrauch_fixed": preis_eigenverbrauch_fixed_val,
                    "grundpreis": grundpreis.strip() or None,
                    "grundpreis_fixed": grundpreis_fixed_val,
                }

            # CO2-Faktor wird — anders als der Preis — direkt in g/kWh
            # eingegeben und auch so gespeichert; es gibt hier keine
            # Cent/Euro-artige Doppeleinheit, die eine Umrechnung bräuchte.
            co2 = None
            co2_faktor_netzbezug_fixed_val = _parse_float(co2_faktor_netzbezug_fixed)
            if co2_faktor_netzbezug_fixed_val is not None and co2_faktor_netzbezug_fixed_val < 0:
                co2_faktor_netzbezug_fixed_val = None  # ein negativer CO2-Faktor ist kein gültiger Wert
            if co2_faktor_netzbezug_entity.strip() or co2_faktor_netzbezug_fixed_val is not None:
                co2 = {
                    "faktor_netzbezug_entity": co2_faktor_netzbezug_entity.strip() or None,
                    "faktor_netzbezug_fixed": co2_faktor_netzbezug_fixed_val,
                }

            # Kein fester Fallback-Wert wie bei Kosten/CO2 — eine Prognose
            # lässt sich nicht sinnvoll als fixe Zahl eintragen, nur Entität.
            prognose = None
            if prognose_rest_heute_entity_id.strip() or prognose_morgen_entity_id.strip():
                prognose = {
                    "rest_heute_entity_id": prognose_rest_heute_entity_id.strip() or None,
                    "morgen_entity_id": prognose_morgen_entity_id.strip() or None,
                }

            verbraucher_rows = pairs(
                verbraucher_entity_id, verbraucher_name, verbraucher_gruppe, verbraucher_parent, belege=verbraucher_beleg,
            )
            _check_cascade(verbraucher_rows)
            config = {
                "hub_name": hub_name.strip() or None,
                "netzbezug": bezug_ids[0],
                "netzbezug_weitere": [{"entity_id": eid} for eid in bezug_ids[1:]],
                "netzbezug_name": netzbezug_name.strip() or None,
                "einspeisung": einspeise_ids[0] if einspeise_ids else None,
                "einspeisung_weitere": [{"entity_id": eid} for eid in einspeise_ids[1:]],
                "einspeisung_name": einspeisung_name.strip() or None,
                "erzeuger": pairs(erzeuger_entity_id, erzeuger_name, kwps=erzeuger_kwp),
                "speicher": speicher,
                "verbraucher": verbraucher_rows,
                # dict.fromkeys() statt set() — entfernt Duplikate (z. B. wenn
                # eine Gruppe angelegt, aber nie einem Verbraucher zugewiesen
                # wurde und trotzdem zusätzlich noch im Verwalten-Popup
                # erscheint), behält aber die Reihenfolge aus dem Formular bei.
                "verbraucher_gruppen": list(dict.fromkeys(g.strip() for g in verbraucher_gruppen if g.strip())),
                "kosten": kosten,
                "co2": co2,
                "prognose": prognose,
                "show_autarkie": show_autarkie == "on",
                "show_verbraucheranteile": show_verbraucheranteile == "on",
                "show_versorgungsanteile": show_versorgungsanteile == "on",
                "show_kostenanalyse": show_kostenanalyse == "on",
                "show_co2": show_co2 == "on",
                "show_tageslastprofil": show_tageslastprofil == "on",
                "show_tageskalender": show_tageskalender == "on",
                "show_bilanz_datenqualitaet": show_bilanz_datenqualitaet == "on",
                "show_sankey_legende": show_sankey_legende == "on",
                "bericht_kurzfazit": bericht_kurzfazit == "on",
                "bericht_detail": bericht_detail == "on",
                "bericht_tageskalender": bericht_tageskalender == "on",
                "bericht_rekordtage": bericht_rekordtage == "on",
                "bericht_auffaelligkeiten": bericht_auffaelligkeiten == "on",
                "bericht_speicher_detail": bericht_speicher_detail == "on",
                "bericht_kennzahlen": bericht_kennzahlen == "on",
                "bericht_speicher": bericht_speicher == "on",
                "bericht_kosten": bericht_kosten == "on",
                "bericht_co2": bericht_co2 == "on",
                "bericht_erzeuger": bericht_erzeuger == "on",
                "bericht_verbraucher": bericht_verbraucher == "on",
                "bericht_monatsverlauf": bericht_monatsverlauf == "on",
                "bericht_laufende_summe": bericht_laufende_summe == "on",
                "show_verbraucher_kosten": show_verbraucher_kosten == "on",
                "bericht_reihenfolge": _bericht_reihenfolge(bericht_reihenfolge),
                "bericht_vergleich": bericht_vergleich if bericht_vergleich in BERICHT_VERGLEICHE else "vormonat",
                "verbraucheranteile_gruppieren": verbraucheranteile_gruppieren == "on",
                "anomalie_schwelle": anomalie_schwelle,
                "kenntage": kenntage,
                "langzeit_ausblenden": langzeit_ausblenden,
                # Ohne Angabe (ältere Aufrufer) bleibt die bisherige Wahl.
                "col_highlight": col_highlight or _load_config(deps.index)["col_highlight"],
            }
            _save_config(deps.index, config)
            sync_hourly_rollup_flags(deps.index, [eid for eid, _ in self._config_entity_roles(config)])
            deps.index.invalidate_heatmap_weekday_snapshots()
            return deps.templates.TemplateResponse(
                request, "_energiedashboard_view.html",
                {
                    "configured": _is_configured(config),
                    "config": config,
                    **calendar_bounds(deps.index.list_entities(), deps.tz),
                    **deps.app_root_context(request),
                },
            )

        @router.get("/energiedashboard/data")
        def energiedashboard_data(range: str = "day", offset: int = 0) -> dict:  # noqa: A002
            config = _load_config(deps.index)
            if not _is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            # Ein Cache für alle drei compute_flow()-Aufrufe dieses Requests
            # (aktuell/rollierend-aktuell/rollierend-vorherig) — deren
            # Fenster überlappen oder grenzen direkt aneinander an, ohne
            # geteilten Cache läse jeder Aufruf dieselben Hot-Buffer-Dateien
            # unabhängig neu ein.
            read_cache = query_mod.QueryReadCache()
            current = self.compute_flow(config, range, offset, read_cache=read_cache)
            # Kalendarisch vs. rollierend — die Regel steht in
            # compute_period_comparison(), damit sie nicht in zwei Routen
            # auseinanderlaufen kann.
            current["kpi_compare"], _cur_kpi, _prev_kpi = self.compute_period_comparison(
                config, range, offset, current, read_cache,
            )
            current["compare_label"] = COMPARE_LABELS[range]
            return current

        @router.get("/energiedashboard/tile")
        def energiedashboard_tile(kpi: str, range: str = "day", offset: int = 0, resolution: str = "day") -> dict:  # noqa: A002
            # Beim ersten Öffnen eines Kachel-Popups geladen (wie /trends), nicht in /data mitgeschleppt.
            # Nur über den Ingress erreichbar: nginx.conf leitet dort alles weiter, der öffentliche Port
            # liefert 404 — bewusst KEIN Eintrag in PUBLIC_ENDPOINTS.
            # Eine unbekannte Kennzahl ist ein Fehler der Anfrage (400), unabhängig vom Stand der Einrichtung.
            if kpi not in TILE_KPIS:
                raise HTTPException(status_code=400, detail=tr("Ungültige Kennzahl"))
            config = _load_config(deps.index)
            if not _is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            if resolution not in ("day", "hour"):
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum"))
            return self.compute_tile(config, kpi, range, offset, resolution=resolution)

        @router.get("/energiedashboard/ladebeleg", response_class=HTMLResponse)
        def energiedashboard_ladebeleg(
            request: Request, entity_id: str = Query(...), offset: int = Query(0),
            from_range: str | None = None, from_offset: int | None = None,
        ):
            # Druckblatt wie der Energiebericht (eigene Seite ohne App-Rahmen), immer ein Kalendermonat.
            # from_range/from_offset: Ausgangsansicht des Dashboards, die der Bericht mitgibt; der Beleg reicht sie
            # nur weiter, damit „← Energiedashboard“ im Bericht danach noch dorthin zurückführt.
            report_back = (
                f"&from_range={from_range}&from_offset={from_offset}"
                if from_range in RANGE_KEYS and from_offset is not None else ""
            )
            config = _load_config(deps.index)
            if not _is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            row = next(
                (v for v in config.get("verbraucher") or [] if v.get("entity_id") == entity_id and v.get("ladebeleg")), None,
            )
            if row is None:
                raise HTTPException(status_code=404, detail=tr("Kein Ladebeleg für diesen Verbraucher eingerichtet"))
            offset = min(offset, 0)
            now = datetime.now(self.deps.tz)
            read_cache = query_mod.QueryReadCache()
            data = self.ladebeleg_data(config, row, offset, now, read_cache)
            window_start, window_end, natural_end = query_mod._window(  # noqa: SLF001 — siehe Modul-Docstring
                "month", now.astimezone(self.deps.tz), offset,
            )
            display_end = window_end if offset == 0 else natural_end - timedelta(days=1)
            month_name = tr(_MONTH_NAMES_DE[window_start.month - 1])
            return deps.templates.TemplateResponse(
                request, "_energiedashboard_ladebeleg.html",
                {
                    "row": row,
                    "beleg": row["ladebeleg"],
                    # Wortsatz nach Bezeichnung (Laden/Verbrauch), Platzhalter hier schon eingesetzt.
                    "texts": {
                        **{key: tr(text) for key, text in _ladebeleg_texts(row).items() if "{" not in text},
                        "titel": tr(
                            _ladebeleg_texts(row)["titel"], name=self._display_name(row["entity_id"], row.get("name", "")),
                            period=f"{month_name} {window_start.year}",
                        ),
                        "summe": tr(_ladebeleg_texts(row)["summe"], period=f"{month_name} {window_start.year}"),
                    },
                    "name": self._display_name(row["entity_id"], row.get("name", "")),
                    "offset": offset,
                    "report_back": report_back,
                    "period_title": f"{month_name} {window_start.year}",
                    "period_range_text": tr(
                        "1.–{day}. {month} {year}", day=display_end.day, month=month_name, year=window_start.year,
                    ),
                    "print_css": print_page_css(
                        tr(_ladebeleg_texts(row)["fuss"], name=self._display_name(row["entity_id"], row.get("name", "")),
                           period=f"{month_name} {window_start.year}"),
                    ),
                    "day_labels": {
                        d["date"]: formats.day_month_label(d["date"].day, tr(_MONTH_NAMES_DE[d["date"].month - 1])[:3])
                        for d in data["days"]
                    },
                    **data,
                    "generated_at": now,
                    "month_names": [tr(name) for name in _MONTH_NAMES_DE],
                    **deps.app_root_context(request),
                },
            )

        @router.get("/energiedashboard/report", response_class=HTMLResponse)
        def energiedashboard_report(
            request: Request, range: str = "year", offset: int = 0,  # noqa: A002
            from_range: str | None = None, from_offset: int | None = None,
        ) -> HTMLResponse:
            # Eigenständige, druckoptimierte Seite (kein Ingress-Rahmen/Topnav,
            # siehe _energiedashboard_report.html) statt einer neuen PDF-
            # Bibliothek als Abhängigkeit — "Drucken → Als PDF speichern" ist
            # bereits im Browser eingebaut (ROADMAP.md 1.7). Gerechnet wird nur
            # Monat/Jahr (REPORT_RANGE_KEYS), Stunde/Tag/Woche werden unten umgebogen.
            if range not in RANGE_KEYS:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum für den Energiebericht"))
            config = _load_config(deps.index)
            if not _is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            now = datetime.now(self.deps.tz)
            offset = min(offset, 0)
            # Rücksprung ins Dashboard: immer die Ansicht, aus der der Bericht geöffnet wurde, auch nachdem im
            # Bericht weitergeblättert wurde. Die Zeitraumleiste des Berichts reicht from_range/from_offset deshalb
            # unverändert weiter; fehlen sie (erster Aufruf aus dem Dashboard), ist es der aufgerufene Zeitraum.
            if from_range not in RANGE_KEYS or from_offset is None:
                from_range, from_offset = range, offset
            # Der Bericht-Knopf im Dashboard steht in jedem Zeitraum. Stunde/Tag/Woche öffnen den Monatsbericht des
            # Monats, in dem der Zeitraum endet (bei einer laufenden Woche: heute, nicht der künftige Sonntag).
            if range not in REPORT_RANGE_KEYS:
                try:
                    _start, window_end, _natural = query_mod._window(range, now, offset)  # noqa: SLF001 — siehe Modul-Docstring
                except query_mod.InvalidPeriodError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                ref = window_end - timedelta(microseconds=1)
                range, offset = "month", (ref.year * 12 + ref.month) - (now.year * 12 + now.month)
            read_cache = query_mod.QueryReadCache()
            current = self.compute_flow(config, range, offset, read_cache=read_cache)
            # Dieselbe Regel wie /energiedashboard/data (siehe
            # compute_period_comparison) — bei range=year ist die Vorperiode
            # damit exakt "Vorjahr".
            kpi_compare, rolling_current_kpi, rolling_previous_kpi = self.compute_period_comparison(
                config, range, offset, current, read_cache,
            )
            # Vergleiche der Kennzahlen (Einstellung „Vergleich“, nur Monatsbericht): Vormonat wie
            # bisher und/oder derselbe Monat im Vorjahr. Den Vorjahresmonat gibt es nur für
            # abgeschlossene Monate: der laufende Monat gegen einen vollen Vorjahresmonat wäre schief.
            vergleich = config["bericht_vergleich"]
            if range != "month" and vergleich != "kein":
                vergleich = "vormonat"
            comparisons = []
            year_ago = None
            if vergleich in ("vormonat", "beide"):
                comparisons.append(self._report_comparison(
                    config, range, offset, now, kpi_compare, rolling_current_kpi, rolling_previous_kpi,
                    label=tr(COMPARE_LABELS[range]), compare_offset=None,
                ))
            if vergleich in ("vorjahr", "beide") and offset < 0:
                year_ago = self.compute_flow(config, "month", offset - 12, skip_quality=True, read_cache=read_cache)
                comparisons.append(self._report_comparison(
                    config, range, offset, now, self._compare_kpi(current["kpi"], year_ago["kpi"]),
                    current["kpi"], year_ago["kpi"], label=None, compare_offset=offset - 12,
                ))
            if not comparisons and vergleich != "kein":
                # „Vorjahresmonat“ im laufenden Monat: lieber der Vormonat als gar kein Vergleich.
                comparisons.append(self._report_comparison(
                    config, range, offset, now, kpi_compare, rolling_current_kpi, rolling_previous_kpi,
                    label=tr(COMPARE_LABELS[range]), compare_offset=None,
                ))
            # Detail-Diagramme vergleichen mit der zuerst genannten Periode; „Kein“ ohne Vergleich.
            chart_compare = comparisons[0] if comparisons else None
            erzeuger_spez = self._report_specific_yield(config, current, year_ago)
            window_start, window_end, natural_end = query_mod._window(  # noqa: SLF001 — siehe Modul-Docstring
                range, now.astimezone(self.deps.tz), offset,
            )
            # Für die noch laufende (aktuelle) Periode ist window_end auf
            # "jetzt" gedeckelt (siehe _window()-Docstring), natural_end aber
            # weiterhin die volle Kalendergrenze (31.12./Monatsletzter) — ohne
            # diese Unterscheidung behauptete der Berichtstext Daten bis zum
            # Jahres-/Monatsende, obwohl current (compute_flow() oben) nur bis
            # heute reicht. Eine bereits abgeschlossene Periode (offset < 0)
            # ist davon nicht betroffen: dort ist window_end ohnehin schon
            # identisch mit natural_end (_cap() greift nur, wenn "jetzt" noch
            # innerhalb der Periode liegt).
            display_end = window_end if offset == 0 else natural_end - timedelta(days=1)
            if range == "year":
                period_title = tr("Jahr {year}", year=window_start.year)
                if offset == 0:
                    period_range_text = tr(
                        "1. Januar – {day}. {month} {year}",
                        day=display_end.day, month=tr(_MONTH_NAMES_DE[display_end.month - 1]), year=display_end.year,
                    )
                else:
                    period_range_text = tr("1. Januar – 31. Dezember {year}", year=window_start.year)
                monatsverlauf = (
                    self._monatsverlauf_for_year(config, window_start.year, now, read_cache)
                    if config["bericht_monatsverlauf"] else []
                )
                anomalien_report = self._anomalien_for_months(config, window_start.year, now, read_cache)
            else:
                period_title = f"{tr(_MONTH_NAMES_DE[window_start.month - 1])} {window_start.year}"
                period_range_text = tr(
                    "1.–{day}. {month} {year}",
                    day=display_end.day, month=tr(_MONTH_NAMES_DE[window_start.month - 1]), year=window_start.year,
                )
                monatsverlauf = []
                anomalien_report = [{"month": None, **a} for a in (current.get("anomalien") or [])]
            # Zeitraumleiste über dem Bericht (Monat | Jahr, ‹ Zeitraum ›), unabhängig vom Dashboard. Monat → Jahr
            # bleibt im Jahr des Monats; Jahr → Monat zeigt den Dezember, im laufenden Jahr den aktuellen Monat.
            period_nav = {
                "label": (period_title if range == "year" else f"{tr(_MONTH_NAMES_DE[window_start.month - 1])[:3]} {window_start.year}") + (
                    " · " + tr("bis {date}", date=formats.format_day_month(display_end)) if offset == 0 else ""
                ),
                "month_offset": offset if range == "month" else (
                    0 if offset == 0 else (window_start.year * 12 + 12) - (now.year * 12 + now.month)
                ),
                "year_offset": window_start.year - now.year,
                "from_range": from_range,
                "from_offset": from_offset,
            }
            abschnitte = _bericht_abschnitte(config)
            detail_charts = (
                self._report_detail_charts(
                    config, range, offset, now, read_cache,
                    chart_compare["compare_offset"] if chart_compare else None,
                    compare_complete=bool(chart_compare and chart_compare["coverage"]["complete"]),
                    with_compare=chart_compare is not None,
                    with_cumulative=config["bericht_laufende_summe"],
                )
                if "detail" in abschnitte else None
            )
            storage_detail = (
                self._report_storage_detail(config, current["kpi"], range, offset, now, read_cache)
                if "speicher" in abschnitte and config["bericht_speicher_detail"]
                and current["kpi"].get("speicher_entladen") is not None else None
            )
            day_calendar = (
                self._report_day_calendar(config, offset, now, read_cache)
                if range == "month" and "tageskalender" in abschnitte else []
            )
            staerkster_schwaechster = [] if "rekordtage" not in abschnitte else [
                row for row in self._staerkster_schwaechster_tag(config, range, offset, now, read_cache)
                # Autarkie/Eigenverbrauch nur, wenn die KPI-Kachel selbst
                # existiert (dieselbe Bedingung wie im KPI-Grid) — ein
                # System ohne Erzeuger hat schlicht keine dieser Quoten.
                if row["label"] != tr("Autarkie") or current["kpi"].get("autarkie") is not None
                if row["label"] != tr("Eigenverbrauch") or current["kpi"].get("eigenverbrauch") is not None
            ]
            return deps.templates.TemplateResponse(
                request, "_energiedashboard_report.html",
                {
                    "config": config,
                    "range": range,
                    "offset": offset,
                    "range_label": RANGE_LABELS[range],
                    "period_title": period_title,
                    "period_range_text": period_range_text,
                    "period_nav": period_nav,
                    "print_css": print_page_css(
                        tr("Energiebericht {period} · Zeitarchiv", period=period_title),
                    ),
                    "current": current,
                    "comparisons": comparisons,
                    "erzeuger_spez": erzeuger_spez,
                    "abschnitte": abschnitte,
                    "compare_label": chart_compare["label"] if chart_compare else "",
                    "compare_coverage": chart_compare["coverage"] if chart_compare else {"complete": True},
                    "monatsverlauf": monatsverlauf,
                    "anomalien_report": anomalien_report,
                    "detail_charts": detail_charts,
                    "day_calendar": day_calendar,
                    "storage_detail": storage_detail,
                    # Ladebelege nur im Monatsbericht verlinken (ein Beleg gilt immer für einen Monat).
                    "ladebelege": [
                        {
                            "entity_id": v["entity_id"],
                            "label": tr(_ladebeleg_texts(v)["link"], name=self._display_name(v["entity_id"], v.get("name", ""))),
                        }
                        for v in config.get("verbraucher") or [] if v.get("ladebeleg")
                    ] if range == "month" else [],
                    "staerkster_schwaechster": staerkster_schwaechster,
                    "generated_at": now,
                    "month_names": [tr(name) for name in _MONTH_NAMES_DE],
                    # app_root deckt auch diese Seite ab, obwohl sie eine Ebene
                    # tiefer liegt als die übrigen — genau dafür ist der Präfix
                    # absolut statt relativ (ZG-03).
                    **deps.app_root_context(request),
                },
            )

        @router.get("/energiedashboard/trends")
        def energiedashboard_trends() -> dict:
            # Bewusst ohne range/offset: die vier Ring-Trends gehen immer über
            # die letzten drei Kalenderjahre (siehe compute_trends()). Das
            # Frontend holt sie deshalb erst beim ersten Öffnen eines der
            # Trend-Popups und dann genau einmal je Seitenaufruf, statt sie
            # bei jedem Perioden-Wechsel mitzuschleppen.
            config = _load_config(deps.index)
            if not _is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            return self.compute_trends(config)

        @router.post("/energiedashboard/langzeit/table")
        def energiedashboard_langzeit_table(body: energie_langzeit.TableRequest) -> dict:
            # Reiter „Langzeit“: Vergleichstabelle Zeiträume gegen das Vorjahr, Rechnung in
            # energie_langzeit.py (nur Zählersummen, kein compute_flow je Spalte).
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            return self.langzeit.compute_table(config, body)

        @router.get("/energiedashboard/langzeit/months")
        def energiedashboard_langzeit_months() -> dict:
            # Monatswerte je Rolle über alle Jahre für Monatsvergleich und Matrix „Jahre × Monate“ (Reiter
            # „Langzeit“). Das Frontend holt sie genau einmal, wenn der Reiter zum ersten Mal geöffnet wird.
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            return self.langzeit.compute_months(config)

        @router.get("/energiedashboard/langzeit/years")
        def energiedashboard_langzeit_years() -> dict:
            # Jahressummen je Kalenderjahr für die Karte „Jahresbilanz“ (Reiter „Langzeit“), komplett und bis zum
            # selben Kalendertag wie heute. Das Frontend holt sie genau einmal beim ersten Öffnen des Reiters.
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            return self.langzeit.compute_years(config)

        @router.get("/energiedashboard/langzeit/records")
        def energiedashboard_langzeit_records(years: int = 0, from_year: int = Query(0, alias="from"), to_year: int = Query(0, alias="to")) -> dict:
            # Rekordtage und Kenntage je Jahr aus den Tageswerten aller Rollen (Reiter „Langzeit“); years > 0: Rekorde nur
            # über die neuesten so vielen Jahre mit Daten (Auswahl „Letzte N“ der Seite), 0 = alle.
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            if not wetter_routes.valid_year_span(from_year, to_year):
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            return self.langzeit.compute_records(config, years=max(0, min(years, 100)), from_year=from_year, to_year=to_year)

        @router.get("/energiedashboard/langzeit/kenntage")
        def energiedashboard_langzeit_kenntage(field: str, year: int) -> dict:
            # Die Tage eines Jahres für den Kalender eines Kenntags (Reiter „Langzeit“).
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            if field not in {key for key, _group, _needs in energie_langzeit.KENNTAGE}:
                raise HTTPException(status_code=422, detail=tr("Unbekannter Kenntag: {value}", value=field))
            return self.langzeit.compute_kenntage_days(config, field, year)

        @router.get("/energiedashboard/langzeit/days")
        def energiedashboard_langzeit_days(field: str = "erzeugung") -> dict:
            # „Jahre im Vergleich, Tag für Tag“ (Reiter „Langzeit“): Tageswerte einer Größe als Matrix Jahr × Kalendertag.
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            if field not in energie_langzeit.DAY_FIELDS:
                raise HTTPException(status_code=422, detail=tr("Unbekannte Größe: {value}", value=field))
            return self.langzeit.compute_day_matrix(config, field)

        @router.get("/energiedashboard/langzeit/weather")
        def energiedashboard_langzeit_weather() -> dict:
            # Karte „Ertrag und Wetter“ (Reiter „Langzeit“): Erzeugung je Sonnenstunde je Monat und Jahr und die Größen, die sich
            # gegen die Außentemperatur auftragen lassen. Helligkeit und Temperatur stammen aus dem Wetterdashboard.
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            return self.langzeit.compute_weather(config)

        @router.get("/energiedashboard/langzeit/temperature")
        def energiedashboard_langzeit_temperature(size: str) -> dict:
            # Tage mit Außentemperatur und Tageswert einer Größe (Streudiagramm „Verbrauch gegen Temperatur“).
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            try:
                return self.langzeit.compute_temperature_days(config, size)
            except ValueError:
                raise HTTPException(status_code=422, detail=tr("Unbekannte Größe: {value}", value=size)) from None

        @router.post("/energiedashboard/langzeit/changes")
        def energiedashboard_langzeit_changes(body: energie_langzeit.TableRequest) -> dict:
            # „Was hat sich verändert?“: Verbraucher mit der größten Änderung gegenüber dem Vorjahr.
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            return self.langzeit.compute_changes(config, body)

        @router.post("/energiedashboard/langzeit/consumers")
        def energiedashboard_langzeit_consumers(body: energie_langzeit.ConsumersRequest) -> dict:
            # Ansicht „Verbraucher“ im Reiter „Langzeit“: Rangliste zum Stichtag, mit months=True dazu Monatswerte
            # je Verbraucher über alle Jahre (Anteile je Jahr, Jahre × Monate je Verbraucher).
            config = _load_config(deps.index)
            if not energie_langzeit.is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            return self.langzeit.compute_consumers(config, body)

        @router.get("/energiedashboard/heatmap")
        def energiedashboard_heatmap(range: str = "day", offset: int = 0) -> dict:  # noqa: A002
            config = _load_config(deps.index)
            if not _is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            # Stunde/Tag: die letzten sieben Kalendertage (Kachel ist hier
            # bewusst vom Zeitraum-Umschalter entkoppelt). Woche: die sieben
            # Tage der gewählten Woche (bis 1.94 gab es den Zeitraum nicht,
            # der Vorgabewert "week" stand für die letzten sieben Tage und
            # heißt deshalb jetzt "day"). Monat/Jahr:
            # Wochentags-Mittel über den gesamten gewählten Zeitraum, siehe
            # compute_heatmap_weekday(). offset=0 kommt dabei nach Möglichkeit
            # aus dem täglich im Hintergrund berechneten Cache (siehe
            # refresh_heatmap_weekday_cache_if_stale()) statt bei jedem
            # Seitenaufruf neu über alle Rollen-Entitäten zu rechnen.
            if range in ("month", "year"):
                if offset == 0:
                    cached = deps.index.get_heatmap_weekday_snapshot(range)
                    if cached is not None:
                        return cached["grid"]
                return self.compute_heatmap_weekday(config, range, offset)
            # Woche: die sieben Tage der gewählten Woche; Stunde/Tag weiter die letzten sieben Tage.
            if range == "week":
                return self.compute_heatmap(config, week_offset=offset)
            return self.compute_heatmap(config)

        @router.get("/energiedashboard/day-calendar")
        def energiedashboard_day_calendar(range: str = "month", offset: int = 0) -> dict:  # noqa: A002
            # Karte „Tagesverlauf“: derselbe Tageskalender wie im Monatsbericht. Monat zeigt den
            # Monat selbst, Tag den Monat dieses Tages (der Tag kommt als selected_day mit);
            # Stunde und Jahr haben keinen Kalender.
            config = _load_config(deps.index)
            if not _is_configured(config):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            return self.compute_day_calendar(config, range, offset)

        return router

    def compute_day_calendar(self, config: dict, range_key: str, offset: int, now: datetime | None = None) -> dict:
        """Tageskalender fürs Dashboard (Karte „Tagesverlauf“): bei ``month`` der gewählte Monat,
        bei ``day`` der Monat dieses Tages mit ``selected_day``. Sonst und mit abgeschalteter
        Karte eine leere Liste."""
        empty = {"calendars": [], "selected_day": None, "month_offset": None, "title": ""}
        if range_key not in ("month", "day") or not config.get("show_tageskalender", True):
            return empty
        tz = self.deps.tz
        now = (now or datetime.now(tz)).astimezone(tz)
        selected_day = None
        if range_key == "day":
            day_start, _we, _ne = query_mod._window("day", now, offset)  # noqa: SLF001 — siehe Modul-Docstring
            month_offset = (day_start.year - now.year) * 12 + (day_start.month - now.month)
            selected_day = day_start.day
        else:
            month_offset = offset
        month_start, _we, _ne = query_mod._window("month", now, month_offset)  # noqa: SLF001
        calendars = self._report_day_calendar(config, month_offset, now, query_mod.QueryReadCache())
        return {
            "calendars": calendars,
            "selected_day": selected_day,
            "month_offset": month_offset,
            "year": month_start.year,
            "month": month_start.month,
            "title": f"{tr(_MONTH_NAMES_DE[month_start.month - 1])} {month_start.year}",
        }
