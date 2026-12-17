"""Wetterdashboard: Rollen (Außentemperatur, Niederschlag, …) zuordnen, daraus Kacheln
und eine Vergleichstabelle (Heute, Gestern, Monat, Vormonat, Jahr — jeweils mit Vorjahr).

Modul-Muster wie energiedashboard_routes.py: Konfiguration als JSON-Blob in der
``settings``-Tabelle mit ``schema_version``, ein Aktivierungsschalter, Routen im
Dienstobjekt. Die Rolle legt die Aggregation fest, nicht der Nutzer; das Setup prüft den
Typ der Entität und warnt, statt falsch zu rechnen (ROADMAP 1.43).

Die Tabelle rechnet ihre Kennzahlen selbst aus den Stundenzeilen (Messwerte, Schalter) bzw.
Tageszeilen (Zähler) und nimmt, anders als ``/api/query-table``, keinen Randpunkt in
Ø/Min/Max auf. Das Datum eines Extremums leitet sich aus ``bucket_start`` ab (stundengenau).

Private Funktionen aus ``storage.query`` (``_window``, ``_shift_year``,
``_query_completed_plus_live_fine``) werden wie im Energiedashboard bewusst direkt genutzt.
"""

from __future__ import annotations

from .i18n import N_, tr

import bisect
import json
import math
import re
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from . import period_columns, selection_catalog
from . import wetter_analysis as analysis
from . import wetter_autofill
from . import wetter_conditions as conditions
from . import wetter_daylight as daylight
from . import wetter_pv as pv_mod
from . import wetter_rooms
from .chart_period import calendar_bounds
from .formatting import decimals_to_int, entity_display_name
from .period_columns import MODES, parse_stichtag
from .storage import cleanup as cleanup_mod
from .storage import query as query_mod
from .storage import rollup as rollup_mod
from .storage.index import STATE_UNAVAILABLE_INDEX, Index

SETTING_ENABLED = "wetterdashboard_enabled"
SETTING_CONFIG = "wetterdashboard_config"
CONFIG_SCHEMA_VERSION = 1

#: Rollen mit festem Typ: (Schlüssel, Beschriftung, erlaubte Aggregationstypen). Die
#: Außentemperatur ist Pflicht, alles andere optional. ``extra_temperatures`` (weitere
#: Thermometer als eigene Zeilen) steht daneben, weil es eine Liste ist.
ROLES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("temperature", N_("Außentemperatur"), ("standard",)),
    ("precip_mm", N_("Niederschlag (Menge)"), ("counter",)),
    ("precip_dur", N_("Regen (ein/aus)"), ("switch",)),
    ("weather_state", N_("Wetterzustand"), ("state",)),
    ("humidity", N_("Luftfeuchte"), ("standard",)),
    ("pressure", N_("Luftdruck"), ("standard",)),
    ("wind", N_("Wind"), ("standard",)),
    ("gust", N_("Böe"), ("standard",)),
    ("radiation", N_("Strahlung"), ("standard",)),
    ("illuminance", N_("Helligkeit"), ("standard",)),
    ("illuminance_dawn", N_("Helligkeit Dämmerung"), ("standard",)),
    ("wind_direction", N_("Windrichtung"), ("standard",)),
    ("sun_elevation", N_("Sonnenhöhe"), ("standard",)),
    ("pv_power", N_("PV-Leistung"), ("standard",)),
    ("heating_flow", N_("Vorlauftemperatur"), ("standard",)),
)
#: Erwartete Einheiten je Rolle: Entitäten damit stehen in der Auswahl zuerst (kein harter Filter,
#: weil eine Einheit fehlen oder ungewöhnlich geschrieben sein kann).
ROLE_UNITS = {
    "temperature": ["°C", "°F", "K"],
    "precip_mm": ["mm", "in"],
    "humidity": ["%"],
    "pressure": ["hPa", "mbar", "Pa", "kPa", "inHg"],
    "wind": ["km/h", "m/s", "mph", "kn"],
    "gust": ["km/h", "m/s", "mph", "kn"],
    "radiation": ["W/m²"],
    "illuminance": ["lx"],
    "illuminance_dawn": ["lx"],
    "wind_direction": ["°"],
    "sun_elevation": ["°"],
    "pv_power": ["kW", "W", "MW"],
    "heating_flow": ["°C", "°F", "K"],
    "extra": ["°C", "°F", "K", "%"],
    "heating": ["kWh", "Wh", "MWh", "m³"],
}
#: Kurzhilfe je Rolle im Auswahldialog: was gemeint ist, mit Beispielen. Bei „Niederschlag (Menge)“
#: steht der Typ-Grund dabei, weil dort Sensoren mit Momentanwert (state_class „measurement“) fehlen.
ROLE_HELP = {
    "temperature": N_("Ein Außenthermometer, zum Beispiel „Station Temperatur“ in °C."),
    "precip_mm": N_("Braucht einen Zähler: eine Regenmenge, die über den Tag oder insgesamt hochzählt (state_class „total“ oder „total_increasing“), zum Beispiel „Regenmenge (täglich)“ oder „Regen gesamt“. Ein Momentanwert (state_class „measurement“), etwa eine Regenrate oder eine Menge je Intervall, steht hier nicht zur Wahl."),
    "precip_dur": N_("Ein Ein/Aus-Sensor, der meldet, ob es regnet, zum Beispiel „Regen“ oder „Regensensor“. Stunden, in denen er mehr als 30 Minuten an war, zählen nicht als Sonne."),
    "humidity": N_("Relative Luftfeuchte in %, zum Beispiel „Außen Luftfeuchtigkeit“."),
    "pressure": N_("Luftdruck, zum Beispiel „Luftdruck relativ“ in hPa."),
    "wind": N_("Mittlere Windgeschwindigkeit, zum Beispiel „Windgeschwindigkeit“ in km/h."),
    "gust": N_("Windböe, zum Beispiel „Windböen“ in km/h."),
    "radiation": N_("Sonneneinstrahlung in W/m², zum Beispiel „Sonneneinstrahlung“."),
    "illuminance": N_("Helligkeit in lx, am besten vom Süd-Sensor, zum Beispiel „Helligkeit Süd“."),
    "illuminance_dawn": N_("Ein Helligkeitssensor für Tag und Nacht in lx, zum Beispiel ein Dämmerungs- oder Lichtsensor."),
    "wind_direction": N_("Windrichtung in Grad, zum Beispiel „Windrichtung“."),
    "sun_elevation": N_("Höhe der Sonne in Grad, zum Beispiel der Sensor „Solare Elevation“ der Integration Sun (sensor.sun_solar_elevation, in den Entitäten der Integration zu aktivieren) oder ein Template-Sensor aus dem Attribut „elevation“ von sun.sun."),
    "pv_power": N_("Aktuelle Leistung der PV-Anlage in W oder kW, zum Beispiel „Solarleistung“."),
    "weather_state": N_("Zustand der Wetterlage, zum Beispiel eine Wetter-Entität (weather.*) oder der Sensor „Wetterzustand“ der DWD. Er erscheint nicht als eigene Anzeige: Mit ihm sagt die Wetterlage, ob es regnet, schneit oder hagelt („Es schneit seit …“), allerdings nur mit zugeordnetem Regensensor (Ein/Aus) und solange es regnet. Die Langzeit-Seite zählt mit ihm die Schneefalltage. Die Entität muss im Archiv einzeln ausgewählt sein; Sensoren mit übersetztem Text oder Zahlencode passen nicht."),
    "heating_flow": N_("Vorlauftemperatur der Heizung in °C, zum Beispiel „Vorlauftemperatur“ der Wärmepumpe. Der Reiter „Heizen“ zeigt sie als Heizkurve gegen die Außentemperatur."),
}
ROLE_KEYS = tuple(key for key, _label, _types in ROLES)
ROLE_TYPES = {key: types for key, _label, types in ROLES}
ROLE_LABELS = {key: label for key, label, _types in ROLES}

MAX_EXTRA_TEMPERATURES = 100
#: Blöcke der Vergleichstabelle, die sich in der Einrichtung ausblenden lassen (die Außentemperatur
#: und Zusatzsensoren bleiben immer sichtbar).
#: Zeiträume (Tage) des Temperaturvergleichs auf dem Reiter „Temperatur & Klima“; 365 heißt in der Oberfläche „12 Monate“
#: wie bei den Kacheln (rollierend, nach dem tatsächlichen Fenster benannt).
TEMPERATURE_DAYS = (7, 30, 365)
MAX_TEMPERATURE_SPAN_DAYS = 3660  # eigener Zeitraum: höchstens zehn Jahre
DAILY_COURSE_METRICS = ("temperature", "precip", "sun")
DAILY_COURSE_COMPARES = ("", "previous", "year")
DAILY_COURSE_WEEKLY_FROM = 61  # Zeiträume ab 61 Tagen zeigen Wochenwerte statt Tageswerte
BLOCK_KEYS = ("kenntage", "precip_mm", "precip_dur", "humidity", "pressure", "wind", "gust", "radiation", "illuminance")
#: Karten, die sich in der Einrichtung ein- und ausblenden lassen: (Schlüssel, Name, Rollen, von denen mindestens
#: eine zugeordnet sein muss; „@extras“ und „@heating“ stehen für die Listen weiterer Sensoren und Heizzähler).
CARD_OPTIONS = (
    ("basis", N_("Wetterlage"), ("temperature", "precip_mm", "precip_dur", "humidity", "pressure", "wind", "gust", "radiation", "illuminance", "illuminance_dawn")),
    ("compare", N_("Zeiträume im Vergleich"), ("temperature", "precip_mm", "precip_dur", "humidity", "pressure", "wind", "gust", "radiation", "illuminance")),
    ("monthly", N_("Monatsvergleich"), ("temperature", "precip_mm", "precip_dur")),
    ("course", N_("Tagesverlauf im Vergleich"), ("temperature", "precip_mm", "precip_dur", "illuminance")),
    ("precip", N_("Niederschlag"), ("precip_mm", "precip_dur")),
    # Die beiden Teile des Charts „Niederschlag seit Jahresbeginn“; wirken nur, solange „precip“ sichtbar ist
    # (die Einrichtung zeigt sie als abhängige Unterpunkte, siehe CARD_PARENTS).
    ("precip_sum", N_("Summe seit Jahresbeginn"), ("precip_mm", "precip_dur")),
    ("precip_daily", N_("Tageswerte seit Jahresbeginn"), ("precip_mm", "precip_dur")),
    ("precip_months", N_("Niederschlag je Monat"), ("precip_mm", "precip_dur")),
    ("klima", N_("Temperatur & Klima"), ("@extras",)),
    ("tempcmp", N_("Temperaturen im Vergleich"), ("@extras",)),
    ("humidcmp", N_("Luftfeuchte im Vergleich"), ("@extras",)),
    ("wind", N_("Wind & Sonne"), ("wind", "gust", "radiation", "illuminance")),
    ("sunhours", N_("Sonnenstunden"), ("illuminance",)),
    ("daylight", N_("Tageslicht"), ("illuminance_dawn",)),
    ("daylight_days", N_("Die letzten Tage im Vergleich"), ("illuminance_dawn",)),
    ("daylength", N_("Tageslänge im Jahresverlauf"), ("illuminance_dawn",)),
    ("dayimage", N_("Tagesbild"), ("illuminance",)),
    ("pvlight", N_("PV und Helligkeit"), ("@pv",)),
    ("records", N_("Rekorde"), ("temperature", "precip_mm", "precip_dur")),
    ("kenntage", N_("Kenntage je Jahr"), ("temperature", "precip_mm", "precip_dur")),
    ("monthyears", N_("Monatswerte je Jahr"), ("temperature", "precip_mm", "precip_dur")),
    ("yearmatrix", N_("Jahre im Vergleich, Tag für Tag"), ("temperature", "precip_mm", "precip_dur")),
    ("heating", N_("Heizen"), ("@heating",)),
)
CARD_KEYS = tuple(key for key, _label, _needs in CARD_OPTIONS)
#: Karten, die nur innerhalb einer anderen Karte etwas zeigen; die Einrichtung graut sie aus, solange die
#: übergeordnete Karte abgewählt ist.
CARD_PARENTS = {"precip_sum": "precip", "precip_daily": "precip"}
#: Karten, die früher mehrere Blöcke zugleich ein- und ausgeblendet haben. Wer die Karte ausgeblendet hatte,
#: behält alle ihre Blöcke ausgeblendet, bis er sie einzeln einschaltet (siehe „cards_detail“ in _load_config).
CARD_SPLIT_CHILDREN = {
    "precip": ("precip_months",),
    "klima": ("tempcmp", "humidcmp"),
    "daylight": ("daylight_days", "daylength"),
    "longterm": ("records", "kenntage", "monthyears", "yearmatrix"),
}
#: Gliederung der Kartenauswahl nach Reiter des Dashboards (Reitername, Karten). „heating“ fehlt hier
#: absichtlich: Der Reiter „Heizen“ ist experimentell und steht in der Einrichtung in einem eigenen Block.
CARD_GROUPS = (
    (N_("Übersicht"), ("basis", "compare", "dayimage", "monthly", "course")),
    (N_("Niederschlag"), ("precip", "precip_sum", "precip_daily", "precip_months")),
    (N_("Temperatur & Klima"), ("klima", "tempcmp", "humidcmp")),
    (N_("Wind & Sonne"), ("wind", "sunhours", "daylight", "daylight_days", "daylength", "pvlight")),
    (N_("Langzeit"), ("records", "kenntage", "monthyears", "yearmatrix")),
)
#: Nachkommastellen, wenn die Entität „automatisch“ eingestellt ist: Strahlung in ganzen W/m².
ROLE_DEFAULT_DECIMALS = {"radiation": 0}
#: Kurze Namen für die Kacheln (in der Tabelle stehen die ausführlichen Rollennamen).
TILE_LABELS = {
    "temperature": N_("Temperatur"), "precip_mm": N_("Niederschlag"), "precip_dur": N_("Regen"),
    "illuminance": N_("Sonnenschein"),
}
#: PV und Helligkeit: Leistungseinheiten (Faktor nach kW) und Anzahl der verglichenen Tage.
#: Heizzähler: Energieeinheiten mit Faktor nach kWh; Gaszähler in m³ rechnet der Reiter Heizen nur allein (in m³).
HEATING_UNIT_SCALE = {"Wh": 0.001, "kWh": 1.0, "MWh": 1000.0}
HEATING_GAS_UNITS = {"m³", "m3"}
HEATING_GAS_UNIT = "m³"
PV_UNIT_KW = {"W": 0.001, "kW": 1.0, "MW": 1000.0}


def daylength_start(archive_start: date, today: date, past_years: int = 0) -> date:
    """Erster Tag des Jahresverlaufs der Tageslänge: Archivbeginn, frühestens der 1. Januar vor ``past_years`` Jahren
    (Vorgabe DAYLENGTH_PAST_YEARS); ``past_years`` < 0 heißt alle Jahre ab Archivbeginn."""
    if past_years < 0:
        return archive_start
    return max(archive_start, date(today.year - (past_years or DAYLENGTH_PAST_YEARS), 1, 1))


def pv_scale_kw(unit: str | None) -> float | None:
    """Faktor nach kW. Die genaue Schreibweise gilt zuerst; „w“ und „kw“ in beliebiger Groß-/Kleinschreibung zählen auch.
    „mW“ (Milliwatt) und „MW“ (Megawatt) unterscheiden sich nur durch die Schreibweise, deshalb gilt nur das genaue „MW“."""
    unit = (unit or "").strip()
    if unit in PV_UNIT_KW:
        return PV_UNIT_KW[unit]
    return {"w": PV_UNIT_KW["W"], "kw": PV_UNIT_KW["kW"]}.get(unit.lower())
PV_DAYS = 14
PV_DAY_OPTIONS = (7, 14, 30)  # feste Zeiträume der Karte „PV und Helligkeit“
PV_MAX_SPAN_DAYS = 92  # eigener Zeitraum: höchstens drei Monate (je Tag wird ein 28-Tage-Lernfenster gerechnet)
#: Luftdruck: Faktor nach hPa und Schwelle, unter der die Tagestendenz als „stabil“ gilt.
PRESSURE_UNIT_HPA = {"hPa": 1.0, "mbar": 1.0, "Pa": 0.01, "kPa": 10.0, "inHg": 33.8639}
PRESSURE_STEADY_HPA = 1.0
#: Tagesbild: Anzahl Tage im Streifen; Tage mit weniger hellen Stunden bekommen keine Klasse.
DAYIMAGE_DAYS = 14
DAYIMAGE_MIN_BRIGHT_HOURS = 3
MAX_HEATING_COUNTERS = 6
DEFAULT_HEATING_ROOM = 20.0  # Raumtemperatur der Gradtagzahl (G20/15, VDI 3807)
DEFAULT_HEATING_LIMIT = 15.0  # Heizgrenze: darüber wird nicht geheizt
COLUMN_KEYS = ("heute", "gestern", "monat", "vormonat", "jahr")
#: Spalte -> (Zeitraum für query_mod._window, Versatz)
COLUMN_WINDOWS = {
    "heute": ("day", 0),
    "gestern": ("day", -1),
    "monat": ("month", 0),
    "vormonat": ("month", -1),
    "jahr": ("year", 0),
}
#: Einzelne abgeschlossene Jahre als Spalten: „j2024“ (frühestens dieses Jahr im Archiv, nie das laufende Jahr).
YEAR_COLUMN = re.compile(r"^j(\d{4})$")
#: Sonnenschein zählt, wenn die Süd-Helligkeit im Stundenmittel über dieser Schwelle liegt (lx). Kein
#: offizieller DWD-Wert (der zählt ab 120 W/m² direkter Strahlung): die Station trennt direktes und diffuses
#: Licht nicht. Startwert aus den Oktoberdaten des Nutzers: trübe Tage mittags bis etwa 15.000 lx, klare ab 50.000 lx.
DEFAULT_SUN_THRESHOLD_LX = 25000.0
SUN_THRESHOLD_RANGE_LX = (1000.0, 100000.0)
SUN_SHARE_RANGE_PCT = (10.0, 100.0)
SUN_SCALE_RANGE_PCT = (20.0, 200.0)  # Abgleich der Klarhimmel-Kurve an den Sensor
#: Tageslichtkurve: Der Dämmerungssensor der Eltako-Station misst 0 bis 1.000 lx. „Nacht“ liegt unter der unteren
#: Schwelle (ungefähr das Ende der bürgerlichen Dämmerung), „Tag“ ab der oberen (ungefähr Sonnenauf- und -untergang).
DEFAULT_DAYLIGHT_NIGHT_LX = 5.0
DEFAULT_DAYLIGHT_DAY_LX = 400.0
DAYLIGHT_NIGHT_RANGE_LX = (1.0, 200.0)
DAYLIGHT_DAY_RANGE_LX = (50.0, 990.0)
DAYLIGHT_COMPARE_DAYS = 14  # Tage in der Vergleichstabelle unter der Kurve (wie Tagesbild und PV)
DAYLIGHT_COMPARE_OPTIONS = (7, 14, 30)
DAYLENGTH_MIN_HOURS = 12  # Stunden mit Werten, ab denen ein Tag für den Jahresverlauf zählt
DAYLENGTH_PAST_YEARS = 5  # so viele frühere Jahre zeigt der Jahresverlauf höchstens (wie die anderen Jahresdiagramme)
#: Süd-Helligkeit der Eltako-Station sättigt hier; darüber steht „ab“ statt eines Messwerts.
SUN_SENSOR_SATURATION_LX = 98800
SUN_MAX_GAP_HOURS = 6  # längste Lücke ohne Zeilen, die zwischen zwei sonnigen Stunden als sonnig gilt
#: Eine Stunde ist nass, wenn der Regen-Sensor (Ein/Aus) darin länger als so viele Sekunden an war (genau 30 Minuten
#: zählt noch nicht); nasse Stunden zählen nicht als Sonnenstunde, auch wenn sie hell sind.
SUN_WET_SECONDS = 1800.0

#: Abgeschlossene Monate der Sonnentage (sun_history) je (Datenverzeichnis, Einstellungen, Monat, Archivbeginn) ->
#: (Fingerabdruck der Rollup-Segmente, Tageseinträge). Nur im Speicher: nach einem Neustart zahlt der erste Aufruf einmal.
#: Gleiches Prinzip wie _DAILY_YEAR_CACHE in storage/query.py: Jede Änderung an den Daten schreibt ein Segment neu und
#: ändert damit den Fingerabdruck, der Cache braucht keine Haken in den Schreibpfaden.
_SUN_MONTH_CACHE: "OrderedDict[tuple, tuple[tuple, list[dict]]]" = OrderedDict()
_SUN_MONTH_CACHE_LOCK = threading.Lock()
_SUN_MONTH_CACHE_MAX = 512  # je Eintrag etwa 30 kleine Tageseinträge; auch 40 Jahre Archiv bleiben weit unter 20 MB
#: Einstellungen, die das Ergebnis der Sonnentage bestimmen (Schlüssel des Monats-Caches).
SUN_CACHE_CONFIG_KEYS = (
    "illuminance", "illuminance_dawn", "sun_elevation", "sun_relative", "sun_share_pct", "sun_scale_pct",
    "sun_threshold_lx", "daylight_night_lx", "daylight_day_lx", "precip_dur",
)
#: Darstellung der Karte Wetterlage: ``large`` (zentrierter Kopf, vier Kacheln), ``compact`` (Kopf in einer Zeile,
#: niedrigere Kacheln), ``strip`` (Kopf in einer Zeile, Kacheln als eine Leiste). Dieselben Angaben, nur anders gesetzt.
LAGE_LAYOUTS = ("large", "compact", "strip")
DEFAULT_LAGE_LAYOUT = "strip"
#: Stil der Kacheln auf den Wetterseiten: ``plate`` (Icon in getönter Plakette) oder ``tint`` (Fläche in der Rollenfarbe).
# Spaltenhervorhebung der Vergleichstabelle (siehe app.css, data-col-hl): aus, Paare abwechselnd, nur Zeitraum-Spalten,
# eigene Auswahl (die Zeiträume markiert man im Menü „Spalten“, gemerkt je Browser).
COL_HIGHLIGHT_MODES = ("off", "pairs", "main", "custom")
DEFAULT_COL_HIGHLIGHT = "pairs"
TILE_STYLES = ("plate", "tint")
DEFAULT_TILE_STYLE = "plate"
#: Kacheln der weiteren Sensoren auf dem Reiter „Temperatur & Klima“: „single“ je Sensor, „room“ je Raum.
KLIMA_TILES = ("single", "room")
DEFAULT_KLIMA_TILES = "single"
KLIMA_SIZES = ("auto", "small", "medium", "large")
DEFAULT_KLIMA_SIZE = "auto"
FLOORS_START = ("open", "rooms", "closed")
DEFAULT_FLOORS_START = "open"
MAX_ORDER_NAMES = 200
ROOM_COLORS = tuple(str(number) for number in range(1, 9))  # Nummer der Diagrammfarbe (--chart-1 bis --chart-8)
DEFAULT_RAIN_DAY_MM = 1.0  # DWD: Niederschlagstag ab 1 mm
DEFAULT_RAIN_DAY_MINUTES = 10
RAIN_DAY_MAX = 1000.0  # obere Grenze der Regentag-Schwelle (mm bzw. Minuten); gespeichert wird nichts darüber


def valid_year_span(from_year: int, to_year: int) -> bool:
    """Von-/Bis-Jahr der Langzeit-Auswahl (0 = offen): vernünftige Jahreszahlen, Von nicht nach Bis."""
    given = [year for year in (from_year, to_year) if year]
    if any(not 1900 <= year <= 2200 for year in given):
        return False
    return not (from_year and to_year and from_year > to_year)


def _clean_order(value) -> list[str]:
    """Reihenfolge von Etagen oder Räumen: Namen ohne Leerzeichen am Rand, ohne Doppelte und leere Einträge."""
    names: list[str] = []
    for name in value if isinstance(value, list) else []:
        text = str(name).strip()[:60]
        if text and text not in names:
            names.append(text)
    return names[:MAX_ORDER_NAMES]


WETTER_BACK_TABS = ("overview", "klima")


def back_wetter(from_wetter: str | None) -> dict | None:
    """Rücklink zum Reiter des Wetterdashboards, von dem aus eine Kachel geöffnet wurde (?from_wetter=…).

    Serverseitig aus demselben Grund wie ``_back_dashboard`` in main.py: unter HA-Ingress fehlt der Referrer oft,
    und er trüge ohnehin nicht den Reiter. Nur die Reiter mit Kacheln sind gültig, alles andere ergibt keinen Link."""
    if from_wetter not in WETTER_BACK_TABS:
        return None
    if from_wetter == "klima":
        return {"path": "/wetterdashboard?tab=klima", "label": tr("← zurück zum Wetterdashboard, Temperatur & Klima")}
    return {"path": "/wetterdashboard", "label": tr("← zurück zum Wetterdashboard")}


def _clean_room_colors(value) -> dict[str, str]:
    """Farbe je Raumname: nur Raumnamen mit einer der acht Diagrammfarben, gespeichert als Nummer."""
    colors: dict[str, str] = {}
    for name, number in (value.items() if isinstance(value, dict) else []):
        text = str(name).strip()[:60]
        if text and str(number) in ROOM_COLORS:
            colors[text] = str(number)
    return dict(list(colors.items())[:MAX_ORDER_NAMES])


def _empty_config() -> dict:
    return {
        **{key: "" for key in ROLE_KEYS},
        "extra_temperatures": [],
        "heating": [],
        "heating_room": DEFAULT_HEATING_ROOM,
        "heating_limit": DEFAULT_HEATING_LIMIT,
        "rain_day_mm": DEFAULT_RAIN_DAY_MM,
        "rain_day_minutes": DEFAULT_RAIN_DAY_MINUTES,
        "sun_threshold_lx": DEFAULT_SUN_THRESHOLD_LX,
        "sun_relative": True,  # wirkt nur mit belegter Rolle „Sonnenhöhe“ (siehe _sun_relative)
        "sun_share_pct": conditions.DEFAULT_SUN_SHARE_PCT,
        "sun_scale_pct": 100.0,
        "daylight_night_lx": DEFAULT_DAYLIGHT_NIGHT_LX,
        "daylight_day_lx": DEFAULT_DAYLIGHT_DAY_LX,
        "sky_cuts_lx": [],
        "hidden_blocks": [],
        "hidden_cards": [],
        "cards_split": False,
        "cards_detail": False,
        "lage_layout": DEFAULT_LAGE_LAYOUT,
        "tile_style": DEFAULT_TILE_STYLE,
        "col_highlight": DEFAULT_COL_HIGHLIGHT,
        "klima_tiles": DEFAULT_KLIMA_TILES,
        "klima_size": DEFAULT_KLIMA_SIZE,
        "floors_start": DEFAULT_FLOORS_START,
        "floor_order": [],
        "room_order": [],
        "room_colors": {},
    }


def card_available(key: str, config: dict) -> bool:
    """Ob die Karte etwas zeigen kann: mindestens eine ihrer Rollen (oder Listen) ist belegt."""
    needs = next((roles for card, _label, roles in CARD_OPTIONS if card == key), ())
    for token in needs:
        if token == "@extras":
            if config["extra_temperatures"]:
                return True
        elif token == "@heating":
            if config["heating"]:
                return True
        elif token == "@pv":
            if config["pv_power"] and config["illuminance"]:
                return True
        elif config.get(token):
            return True
    return False


def _load_config(index: Index) -> dict:
    config = _empty_config()
    raw = index.get_setting(SETTING_CONFIG, "")
    if not raw:
        return config
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return config
    if not isinstance(data, dict):
        return config
    for key in ROLE_KEYS:
        if isinstance(data.get(key), str):
            config[key] = data[key]
    extras = data.get("extra_temperatures")
    if isinstance(extras, list):
        config["extra_temperatures"] = [
            wetter_rooms.entry(
                str(row.get("entity_id") or ""), str(row.get("name") or ""), str(row.get("room") or ""), row.get("tile") is not False,
            )
            for row in extras
            if isinstance(row, dict) and row.get("entity_id")
        ][:MAX_EXTRA_TEMPERATURES]
    heating = data.get("heating")
    if isinstance(heating, list):
        config["heating"] = [
            # „mode“ steht nur bei von Hand abgelesenen Zählern (Roadmap 1.82); laufende behalten ihre bisherige Form.
            {"entity_id": str(row.get("entity_id") or ""), "name": str(row.get("name") or "")}
            | ({"mode": "manual"} if row.get("mode") == "manual" else {})
            for row in heating
            if isinstance(row, dict) and row.get("entity_id")
        ][:MAX_HEATING_COUNTERS]
    hidden = data.get("hidden_blocks")
    if isinstance(hidden, list):
        config["hidden_blocks"] = [key for key in BLOCK_KEYS if key in hidden]
    hidden_cards = data.get("hidden_cards")
    if isinstance(hidden_cards, list):
        # Bis 1.31 hieß die Karte „Heute und Vergleichstabelle“ (basis): Wer sie ausgeblendet hatte, hatte auch die Tabelle weg.
        # Die Wetterlage (conditions) ist seither Teil der Karte „Wetterlage“ (basis).
        if "basis" in hidden_cards and "compare" not in hidden_cards and not data.get("cards_split"):
            hidden_cards = [*hidden_cards, "compare"]
        # Bis 1.4x schaltete eine Karte mehrere Blöcke zugleich (z. B. „Langzeit“): Die Teile erben ihre Wahl.
        if not data.get("cards_detail"):
            hidden_cards = [
                *hidden_cards,
                *(child for parent, children in CARD_SPLIT_CHILDREN.items() if parent in hidden_cards for child in children),
            ]
        config["hidden_cards"] = [key for key in CARD_KEYS if key in hidden_cards]
        config["cards_split"] = True
        config["cards_detail"] = True
    if data.get("lage_layout") in LAGE_LAYOUTS:
        config["lage_layout"] = data["lage_layout"]
    if data.get("tile_style") in TILE_STYLES:
        config["tile_style"] = data["tile_style"]
    if data.get("col_highlight") in COL_HIGHLIGHT_MODES:
        config["col_highlight"] = data["col_highlight"]
    if data.get("klima_tiles") in KLIMA_TILES:
        config["klima_tiles"] = data["klima_tiles"]
    if data.get("klima_size") in KLIMA_SIZES:
        config["klima_size"] = data["klima_size"]
    if data.get("floors_start") in FLOORS_START:
        config["floors_start"] = data["floors_start"]
    for key in ("floor_order", "room_order"):
        config[key] = _clean_order(data.get(key))
    config["room_colors"] = _clean_room_colors(data.get("room_colors"))
    for key in ("heating_room", "heating_limit"):
        value = data.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 40:
            config[key] = float(value)
    for key in ("rain_day_mm", "rain_day_minutes"):
        value = data.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value <= RAIN_DAY_MAX:
            config[key] = value
    value = data.get("sun_threshold_lx")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and SUN_THRESHOLD_RANGE_LX[0] <= value <= SUN_THRESHOLD_RANGE_LX[1]:
        config["sun_threshold_lx"] = float(value)
    config["sun_relative"] = data.get("sun_relative") is not False  # fehlt der Schlüssel (ältere Speicherung): an
    for key, bounds in (("sun_share_pct", SUN_SHARE_RANGE_PCT), ("sun_scale_pct", SUN_SCALE_RANGE_PCT)):
        value = data.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and bounds[0] <= value <= bounds[1]:
            config[key] = float(value)
    cuts = data.get("sky_cuts_lx")
    if (
        isinstance(cuts, list) and len(cuts) == 3
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in cuts)
        and all(SUN_THRESHOLD_RANGE_LX[0] <= v <= SUN_THRESHOLD_RANGE_LX[1] for v in cuts)
        and cuts[0] < cuts[1] < cuts[2]
    ):
        config["sky_cuts_lx"] = [float(v) for v in cuts]
    night, day = data.get("daylight_night_lx"), data.get("daylight_day_lx")
    if (
        all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (night, day))
        and DAYLIGHT_NIGHT_RANGE_LX[0] <= night <= DAYLIGHT_NIGHT_RANGE_LX[1]
        and DAYLIGHT_DAY_RANGE_LX[0] <= day <= DAYLIGHT_DAY_RANGE_LX[1]
        and night < day
    ):
        config["daylight_night_lx"], config["daylight_day_lx"] = float(night), float(day)
    return config


def sky_cuts(config: dict) -> tuple[float, float, float]:
    """Untergrenzen von bewölkt, heiter und sonnig in lx: die eigenen, sonst Vielfache der Sonnen-Schwelle."""
    own = config.get("sky_cuts_lx")
    if own:
        return (own[0], own[1], own[2])
    return conditions.lx_cuts(config["sun_threshold_lx"])


def _save_config(index: Index, config: dict) -> None:
    index.set_setting(
        SETTING_CONFIG,
        json.dumps({**config, "schema_version": CONFIG_SCHEMA_VERSION}, ensure_ascii=False),
    )


def _is_enabled(index: Index) -> bool:
    return index.get_setting(SETTING_ENABLED, "0") == "1"


def _is_configured(config: dict) -> bool:
    return bool(config.get("temperature"))


def wetter_role_count(index: Index) -> int:
    """Anzahl zugeordneter Rollen (Kachel auf der Dashboards-Seite)."""
    config = _load_config(index)
    return (
        sum(1 for key in ROLE_KEYS if config.get(key))
        + len(config.get("extra_temperatures") or []) + len(config.get("heating") or [])
    )


def temperature_entity(index: Index) -> str:
    """Entität der Außentemperatur oder leer (auch bei ausgeschaltetem Wetterdashboard); das Energiedashboard braucht sie für
    „Verbrauch gegen Temperatur“ in der Karte „Ertrag und Wetter“."""
    return (_load_config(index).get("temperature") or "") if _is_enabled(index) else ""


def active_role_config(index: Index) -> dict | None:
    """Rollenbelegung des Wetterdashboards oder ``None``, wenn es ausgeschaltet ist (der Auswahl-Assistent bietet
    dann keine Rollen an)."""
    return _load_config(index) if _is_enabled(index) else None


def radiation_entity(index: Index) -> str:
    """Entität der Strahlung (W/m²) oder leer; das Energiedashboard braucht sie für den Ertrag je Einstrahlung."""
    return _load_config(index).get("radiation") or ""


def is_wetter_configured(index: Index) -> bool:
    return _is_configured(_load_config(index))


def _role_warning(index: Index, role_key: str, entity_id: str) -> str | None:
    """Passt die Entität zum Typ der Rolle? None = in Ordnung."""
    if not entity_id:
        return None
    entity = index.get_entity(entity_id)
    if entity is None:
        return tr("Entität ist nicht im Archiv.")
    if entity["aggregation_type"] not in ROLE_TYPES.get(role_key, ("standard",)):
        return tr("Typ „{type}“ passt nicht zu dieser Rolle.", type=entity["aggregation_type"])
    return None


def _parse_bounded(raw: str, default: float, bounds: tuple[float, float]) -> float:
    """Zahl aus einem Formularfeld (leer = Standard); außerhalb der Grenzen oder keine Zahl: HTTP 400."""
    try:
        value = float(raw.replace(",", ".").replace(" ", "")) if raw.strip() else default
    except ValueError:
        raise HTTPException(status_code=400, detail=tr("Ungültige Zahl: {value}", value=raw)) from None
    low, high = bounds
    if not low <= value <= high:
        raise HTTPException(
            status_code=400,
            detail=tr("Wert außerhalb von {low} bis {high}: {value}", low=f"{low:g}", high=f"{high:g}", value=raw),
        )
    return value


def _decimals(entity, role_key: str) -> int | None:
    """Einstellung der Entität; bei „automatisch“ der Standard der Rolle (None = der Browser wählt)."""
    configured = decimals_to_int(entity["decimals"])
    return configured if configured is not None else ROLE_DEFAULT_DECIMALS.get(role_key.split(":")[0])


class TableRequest(BaseModel):
    columns: list[str] = Field(default_factory=lambda: list(COLUMN_KEYS))
    vorjahr: bool = True
    mode: str = "bis_jetzt"
    #: Stichtag (JJJJ-MM-TT): die Tabelle zeigt dann die Zeiträume zu diesem Tag statt zu „jetzt“.
    at: str | None = None


@dataclass
class WetterDependencies:
    data_dir: Path
    index: Index
    tz: ZoneInfo
    templates: Jinja2Templates
    app_root_context: Callable[[Request], dict]


class WetterService:
    def __init__(self, deps: WetterDependencies) -> None:
        self.deps = deps

    # -- Zeilen ------------------------------------------------------------------------

    def _row_specs(self, config: dict) -> list[dict]:
        """Zeilengruppen der Tabelle in fester Reihenfolge; nur zugeordnete Rollen."""
        index = self.deps.index
        specs: list[dict] = []

        def add(key: str, entity_id: str, label: str, kind: str) -> None:
            entity = index.get_entity(entity_id)
            if entity is None or entity["aggregation_type"] not in ROLE_TYPES.get(key.split(":")[0], ("standard",)):
                return
            specs.append({
                "key": key,
                "entity_id": entity_id,
                "label": label,
                "kind": kind,
                "unit": entity["unit"] or "",
                "decimals": 0 if kind == "switch" else _decimals(entity, key),
            })

        def role_label(key: str) -> str:
            return tr(ROLE_LABELS[key])

        # Anzeigename statt Rollenname: Kacheln und Tabellengruppen stehen in Großbuchstaben, und aus
        # „Außentemperatur“ würde „AUSSENTEMPERATUR“, was wie ein Tippfehler aussieht.
        add("temperature", config["temperature"], tr("Temperatur außen"), "standard")
        known = wetter_rooms.places(self.deps.data_dir)
        for position, extra in enumerate(config["extra_temperatures"]):
            entity = index.get_entity(extra["entity_id"])
            name = extra["name"] or (
                entity_display_name(extra["entity_id"], entity["friendly_name"], entity["custom_name"])
                if entity else extra["entity_id"]
            )
            add(f"temperature:{position}", extra["entity_id"], name, "standard")
            # Raum und Etage nur zur Darstellung: Schlüssel und Reihenfolge bleiben die der Einträge.
            if specs and specs[-1]["key"] == f"temperature:{position}":
                specs[-1]["room"] = wetter_rooms.room_of(extra, known)
                specs[-1]["floor"] = wetter_rooms.floor_of(extra, known)
                # Nur die Kachel der Übersicht; Tabelle und Diagramme zeigen den Sensor weiter.
                specs[-1]["tile"] = extra.get("tile") is not False
        add("precip_mm", config["precip_mm"], role_label("precip_mm"), "counter")
        add("precip_dur", config["precip_dur"], role_label("precip_dur"), "switch")
        for key in ("humidity", "pressure", "wind", "gust", "radiation"):
            add(key, config[key], role_label(key), "standard")
        # Die Helligkeit erscheint als Sonnenscheindauer (Stunden), nicht als lx-Kennzahlen.
        add("illuminance", config["illuminance"], tr("Sonnenscheindauer"), "sunshine")
        return specs

    def _rows(
        self, entity_id: str, aggregation_type: str, start: datetime, end: datetime,
        now_local: datetime, read_cache: query_mod.QueryReadCache,
    ) -> list[rollup_mod.FineRow]:
        if end <= start:
            return []
        return query_mod._query_completed_plus_live_fine(  # noqa: SLF001 — siehe Modul-Docstring
            self.deps.data_dir, self.deps.index, entity_id, aggregation_type, "line",
            start, end, self.deps.tz, now_local, read_cache,
        )

    def _reported_rows(
        self, entity_id: str, start: datetime, end: datetime, now_local: datetime, read_cache: query_mod.QueryReadCache,
    ) -> list[rollup_mod.FineRow]:
        """Nur die Stunden eines Messwerts, in denen er gemeldet hat, ohne die mit dem gehaltenen Wert.

        Für alles, was aus Licht abgeleitet wird (Sonnenstunden, Tageslicht, PV-Erwartung): Diese Auswertungen deuten
        fehlende Stunden selbst und vorsichtiger. Ein Lichtsensor, der mittags ausfällt, hätte sonst bis Mitternacht Sonne."""
        return [
            row for row in self._rows(entity_id, "standard", start, end, now_local, read_cache)
            if row.value is not None and row.reports != 0
        ]

    def summarize(
        self, kind: str, rows: list[rollup_mod.FineRow], config: dict, held_off: bool = False,
        unit: str | None = None, until: float | None = None,
    ) -> dict | None:
        """Kennzahlen einer Zeilenmenge; None, wenn es keine Werte gibt (nie 0 vortäuschen).

        held_off (nur Schalter): Das Fenster liegt hinter dem ersten Wert und enthält keine Zeile, weil
        kein Wechsel stattfand. Ein Schalter hält seinen Zustand, hier „aus“: 0 Minuten statt „–“."""
        if kind == "standard":
            values = [row.value for row in rows if row.value is not None]
            if not values:
                return None
            # Gleichstand: erstes Auftreten, also die frühere Zeit. Höchstwert über (Wert, −Zeit): der größte Wert, bei
            # Gleichstand die kleinste Zeit; Tiefstwert über (Wert, Zeit). Ohne Zwischenlisten und Schlüsselfunktion: bei
            # einem Jahr Stundenzeilen je Zelle sind das sonst hunderttausende Aufrufe.
            measured = rollup_mod.rows_for_extremes([row for row in rows if row.value is not None])
            high = max(
                (row.max_value if row.max_value is not None else row.value, -row.bucket_start)
                for row in measured
            )
            low = min(
                (row.min_value if row.min_value is not None else row.value, row.bucket_start)
                for row in measured
            )
            return {
                "avg": sum(values) / len(values),
                "max": high[0], "max_ts": -high[1],
                "min": low[0], "min_ts": low[1],
            }
        if kind == "sunshine":
            return self._summarize_sunshine(rows, config, until)
        if kind == "counter":
            days = [(row.value or 0.0, row.bucket_start) for row in rows]
            if not days:
                return None
            # Die Schwelle steht in mm; ein Zähler in Zoll braucht sie in Zoll.
            wet = analysis.mm_to_unit(float(config["rain_day_mm"]), unit)
            top = max(days, key=lambda pair: (pair[0], -pair[1]))
            return {
                "sum": sum(value for value, _ts in days),
                "days": sum(1 for value, _ts in days if value >= wet),
                "top": top[0] if top[0] > 0 else None, "top_ts": top[1] if top[0] > 0 else None,
            }
        # Schalter: Einschaltdauer je Stunde -> Minuten je lokalem Kalendertag
        tz = self.deps.tz
        if held_off and not rows:
            return {"minutes": 0.0, "days": 0, "top": None, "top_ts": None}
        per_day: dict[date, float] = {}
        first_ts: dict[date, float] = {}
        for row in rows:
            day = datetime.fromtimestamp(row.bucket_start, tz).date()
            per_day[day] = per_day.get(day, 0.0) + (row.on_seconds or 0.0) / 60.0
            first_ts.setdefault(day, row.bucket_start)
        if not per_day:
            return None
        wet = float(config["rain_day_minutes"])
        top_day = max(per_day, key=lambda day: (per_day[day], -day.toordinal()))
        return {
            "minutes": sum(per_day.values()),
            "days": sum(1 for minutes in per_day.values() if minutes >= wet),
            "top": per_day[top_day] if per_day[top_day] > 0 else None,
            "top_ts": first_ts[top_day] if per_day[top_day] > 0 else None,
        }

    def _sun_relative(self, config: dict) -> bool:
        """Sonnenschein und Himmelsklasse nach Sonnenstand: Schalter an und die Rolle „Sonnenhöhe“ belegt und bekannt."""
        entity_id = config.get("sun_elevation")
        return bool(config.get("sun_relative") and entity_id and self.deps.index.get_entity(entity_id) is not None)

    def _sun_threshold(self, config: dict) -> float:
        """Schwelle für Sonnenschein: Prozent der Klarhimmel-Helligkeit (Modus nach Sonnenstand) oder lx."""
        if self._sun_relative(config):
            return float(config["sun_share_pct"])
        return float(config["sun_threshold_lx"])

    def _to_relative(
        self, rows: list[rollup_mod.FineRow], config: dict, now_local: datetime, read_cache: query_mod.QueryReadCache | None = None,
    ) -> list[rollup_mod.FineRow]:
        """Stundenzeilen der Helligkeit als Prozent der Klarhimmel-Helligkeit zur Sonnenhöhe der Stunde.

        Stunden ohne bekannte Sonnenhöhe entfallen (nichts raten, die Lückenregel der Sonnenstunden greift wie bei fehlenden
        Zeilen); steht die Sonne unter ``MIN_ELEVATION_DEG``, zählt die Stunde mit 0 %."""
        if not rows:
            return []
        read_cache = read_cache or query_mod.QueryReadCache()
        tz = self.deps.tz
        first = datetime.fromtimestamp(min(row.bucket_start for row in rows), tz) - timedelta(hours=3)
        last = datetime.fromtimestamp(max(row.bucket_start for row in rows), tz) + timedelta(hours=4)
        elevations = sorted(
            (row.bucket_start + 1800.0, row.value)
            for row in self._reported_rows(config["sun_elevation"], first, min(last, now_local), now_local, read_cache)
        )
        stamps = [stamp for stamp, _value in elevations]
        scale = float(config["sun_scale_pct"]) / 100.0

        def elevation_at(moment: float) -> float | None:
            after = bisect.bisect_left(stamps, moment)
            if after < len(stamps) and stamps[after] == moment:
                return elevations[after][1]
            if after == 0 or after >= len(stamps) or stamps[after] - stamps[after - 1] > 3 * 3600:
                return None
            (t0, v0), (t1, v1) = elevations[after - 1], elevations[after]
            return v0 + (v1 - v0) * (moment - t0) / (t1 - t0)

        def pct(value: float | None, elevation: float) -> float | None:
            if value is None:
                return None
            share = conditions.share_of_clear_pct(value, elevation, scale)
            return 0.0 if share is None else share

        out = []
        for row in rows:
            elevation = elevation_at(row.bucket_start + 1800.0)
            if elevation is None:
                continue
            # Wie dataclasses.replace(row, value=…, min_value=…, max_value=…), nur ohne dessen Umweg über die Felderliste:
            # bei Jahren von Stundenzeilen sind das zehntausende Aufrufe je Tabellenzelle.
            out.append(rollup_mod.FineRow(
                row.bucket_start, pct(row.value, elevation), pct(row.min_value, elevation), pct(row.max_value, elevation),
                row.on_seconds, row.states,
            ))
        return out

    def _wet_hours(
        self, config: dict, start: datetime, end: datetime, now_local: datetime,
        read_cache: query_mod.QueryReadCache | None = None,
    ) -> set[float] | None:
        """Stundenanfänge im Fenster, in denen der Regen-Sensor (Ein/Aus) länger als ``SUN_WET_SECONDS`` an war; ``None``
        ohne zugeordneten Ein/Aus-Sensor (dann entscheidet das Licht allein, ein Zähler zählt nicht).

        Die laufende Stunde wird erst nach ihrem Ende nass, bis dahin zählt sie nach Licht allein. Stunden vor dem
        Archivbeginn des Sensors sind nie nass."""
        rain_id = self._snow_rain_sensor(config)
        if rain_id is None:
            return None
        rain_from = float(self.deps.index.get_entity(rain_id)["first_ts"] // 3600 * 3600)
        now_ts = now_local.timestamp()
        rows = self._rows(rain_id, "switch", start, end, now_local, read_cache or query_mod.QueryReadCache())
        return {
            row.bucket_start for row in rows
            if (row.on_seconds or 0.0) > SUN_WET_SECONDS and row.bucket_start >= rain_from and row.bucket_start + 3600.0 <= now_ts
        }

    def _sunshine_per_day(
        self, values: list[rollup_mod.FineRow], threshold: float, until: float | None,
        held: list[tuple[float, float]] | None = None, wet: set[float] | None = None,
    ) -> dict[date, float]:
        """Sonnensekunden je lokalem Kalendertag aus den nach Zeit sortierten Stundenzeilen (Regeln siehe
        ``_summarize_sunshine``). Stunden in ``wet`` (siehe ``_wet_hours``) zählen nicht, auch nicht als aufgefüllte Lücke."""
        tz = self.deps.tz
        per_day: dict[date, float] = {}

        def count(bucket_start: float, bright: bool) -> None:
            day = datetime.fromtimestamp(bucket_start, tz).date()
            seconds = 3600.0
            if until is not None:
                seconds = max(0.0, min(3600.0, until - bucket_start))
            per_day[day] = per_day.get(day, 0.0) + (seconds if bright else 0.0)

        for position, row in enumerate(values):
            count(row.bucket_start, row.value >= threshold and (wet is None or row.bucket_start not in wet))
            following = values[position + 1] if position + 1 < len(values) else None
            if following is None or row.value < threshold or following.value < threshold:
                continue
            missing = round((following.bucket_start - row.bucket_start) / 3600.0) - 1
            if 0 < missing <= SUN_MAX_GAP_HOURS:
                for step in range(1, missing + 1):
                    count(row.bucket_start + step * 3600.0, wet is None or row.bucket_start + step * 3600.0 not in wet)
                    if held is not None:
                        held.append((row.bucket_start + step * 3600.0, row.value))
        return per_day

    def _summarize_sunshine(self, rows: list[rollup_mod.FineRow], config: dict, until: float | None) -> dict | None:
        """Sonnenstunden: Stundenzeilen, deren Mittel die Schwelle erreicht, je lokalem Kalendertag.

        Eine angeschnittene Stunde (laufende Stunde, Ende des Fensters) zählt nur mit ihrem Anteil bis
        ``until``, sonst würde „bis 14:32“ bis zu eine Stunde zu viel zeigen. Ohne Werte ``None``, nie 0:
        ein Tag ohne Daten hatte nicht null Sonne. Genauigkeit: eine Stunde (die Mittel der Stunden entscheiden).

        Lücken: Ein Sensor, der stundenlang denselben Wert hält (die Süd-Helligkeit klebt mittags bei
        98.800 lx), löst in HA kein neues Ereignis aus, dann fehlen genau an den sonnigsten Stunden die
        Zeilen. Eine Lücke von höchstens ``SUN_MAX_GAP_HOURS`` Stunden zählt als sonnig, wenn die Zeile davor
        und die danach die Schwelle erreichen; an Rändern und neben dunklen Stunden zählt sie nicht."""
        # Stunden ohne Meldung tragen nur den gehaltenen Wert und zählen als Lücke (siehe _reported_rows).
        values = sorted((row for row in rows if row.value is not None and row.reports != 0), key=lambda row: row.bucket_start)
        if not values:
            return None
        tz = self.deps.tz
        if self._sun_relative(config):
            values = self._to_relative(values, config, datetime.now(tz))
            if not values:
                return None
        wet = self._wet_hours(
            config, datetime.fromtimestamp(values[0].bucket_start, tz),
            datetime.fromtimestamp(values[-1].bucket_start + 3600.0, tz), datetime.now(tz),
        )
        per_day = self._sunshine_per_day(values, self._sun_threshold(config), until, wet=wet)
        hours = {day: seconds / 3600.0 for day, seconds in per_day.items()}
        top_day = max(hours, key=lambda day: (hours[day], -day.toordinal()))
        top_start = min(row.bucket_start for row in values if datetime.fromtimestamp(row.bucket_start, tz).date() == top_day)
        return {
            "hours": sum(hours.values()),
            "top": hours[top_day] if hours[top_day] > 0 else None,
            "top_ts": top_start if hours[top_day] > 0 else None,
        }

    # -- Spalten -----------------------------------------------------------------------

    def column_windows(self, key: str, now_local: datetime, mode: str, anchor: datetime | None = None) -> dict:
        """Zeitfenster einer Spalte und ihres Vorjahrespartners (Rechnung in period_columns)."""
        match = YEAR_COLUMN.match(key)
        if match:
            # Ein einzelnes Jahr: Versatz zum laufenden Jahr (bzw. dem des Stichtags), das Vorjahr ist das Jahr davor.
            offset = int(match.group(1)) - (anchor or now_local).year
            return period_columns.column_windows({key: ("year", offset)}, key, now_local, mode, anchor)
        return period_columns.column_windows(COLUMN_WINDOWS, key, now_local, mode, anchor)

    def table_years(self, config: dict, now_local: datetime, anchor: datetime | None) -> list[int]:
        """Abgeschlossene Jahre, die als einzelne Spalten wählbar sind: ab dem ersten Jahr der Außentemperatur im
        Archiv bis zum Jahr vor dem laufenden (bzw. dem des Stichtags), neueste zuerst."""
        entity = self.deps.index.get_entity(config["temperature"]) if config.get("temperature") else None
        if not entity or not entity["first_ts"]:
            return []
        first = datetime.fromtimestamp(entity["first_ts"], self.deps.tz).year
        return list(range((anchor or now_local).year - 1, first - 1, -1))

    def _rows_for_windows(
        self, entity_id: str, aggregation_type: str, spans: list[tuple[datetime, datetime]], now_local: datetime,
        read_cache: query_mod.QueryReadCache,
    ) -> list[list[rollup_mod.FineRow]]:
        """Die Zeilen mehrerer Fenster derselben Entität, je Fenster wie ``_rows(start, end)``.

        Die Spalten der Tabelle überlappen sich: Heute, Gestern und Monat liegen im Jahr, beim Vorjahr gilt dasselbe.
        Statt jedes Fenster einzeln zu lesen, zu verdichten und aus Parquet in Python-Zeilen zu wandeln, wird je Gruppe
        überlappender Fenster einmal das Gesamtfenster gelesen und daraus je Fenster der Ausschnitt nach Bucket-Beginn
        geschnitten.

        Das ist bei Messwerten und Zählern genau dasselbe wie die Einzelabfrage, wenn zwei Bedingungen gelten (und nur
        dann wird gruppiert): Ein Bucket hängt nur von den Zeilen in ihm und vom Wert davor ab (im Gesamtfenster derselbe
        wie der Randwert des Ausschnitts), also muss jedes Fenster auf einer Bucket-Grenze beginnen.
        Und endet ein Fenster MITTEN in einem Bucket (jetzt, bzw. dasselbe Datum im Vorjahr), wird dieser letzte Bucket
        aus Rohdaten bis zum Ende neu berechnet (siehe ``_fine_rows_until``); dann darf es nur mit Fenstern gruppiert
        werden, die am selben Zeitpunkt enden, sonst käme der ganze Bucket aus dem Rollup. Bei Schaltern gilt das alles
        nicht: Eine Einschaltdauer reicht über den Fensteranfang hinweg (der Zustand von davor zählt im Gesamtfenster mit,
        im Ausschnitt nicht); sie werden weiter je Fenster gelesen."""
        out: list[list[rollup_mod.FineRow]] = [[] for _ in spans]
        if aggregation_type == "switch":
            return [self._rows(entity_id, aggregation_type, start, end, now_local, read_cache) for start, end in spans]
        key_fn = rollup_mod.named_bucket_key(self.deps.tz, rollup_mod.FINE_LEVEL[aggregation_type])

        def aligned(moment: datetime) -> bool:
            return key_fn(moment.timestamp()) >= moment

        singles: list[int] = []
        whole_end: list[int] = []  # Ende auf einer Bucket-Grenze: untereinander gruppierbar
        by_cut: dict[float, list[int]] = {}  # Ende mitten im Bucket: nur Fenster mit demselben Ende
        for i, (start, end) in enumerate(spans):
            if not start < end or not aligned(start):
                singles.append(i)
            elif aligned(end):
                whole_end.append(i)
            else:
                by_cut.setdefault(end.timestamp(), []).append(i)

        merged: list[list[int]] = []  # überlappende Fenster mit Ende auf einer Bucket-Grenze
        merged_end = None
        for i in sorted(whole_end, key=lambda i: spans[i][0]):
            if merged and merged_end is not None and spans[i][0] < merged_end:
                merged[-1].append(i)
                merged_end = max(merged_end, spans[i][1])
            else:
                merged.append([i])
                merged_end = spans[i][1]
        groups = [[i] for i in singles] + merged + list(by_cut.values())

        for group in groups:
            if len(group) == 1:
                start, end = spans[group[0]]
                out[group[0]] = self._rows(entity_id, aggregation_type, start, end, now_local, read_cache)
                continue
            total = self._rows(
                entity_id, aggregation_type, min(spans[i][0] for i in group), max(spans[i][1] for i in group),
                now_local, read_cache,
            )
            stamps = [row.bucket_start for row in total]
            for i in group:
                start, end = spans[i]
                out[i] = total[bisect.bisect_left(stamps, start.timestamp()):bisect.bisect_left(stamps, end.timestamp())]
        return out

    def compute_table(self, body: TableRequest, now_local: datetime | None = None) -> dict:
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        mode = body.mode if body.mode in MODES else "bis_jetzt"
        stichtag = parse_stichtag(body.at, now_local.date())
        anchor = datetime(stichtag.year, stichtag.month, stichtag.day, 12, tzinfo=self.deps.tz) if stichtag else None
        years = self.table_years(config, now_local, anchor)
        columns = [key for key in COLUMN_KEYS if key in body.columns]
        columns += [f"j{year}" for year in years if f"j{year}" in body.columns]
        windows = [self.column_windows(key, now_local, mode, anchor) for key in columns]
        read_cache = query_mod.QueryReadCache()
        rows_out = []
        hidden = set(config["hidden_blocks"])
        for spec in self._row_specs(config):
            if spec["key"] in hidden:
                continue
            entity = self.deps.index.get_entity(spec["entity_id"])
            first_ts = entity["first_ts"] if entity else None
            cells: dict[str, dict] = {}
            # Die Sonnenscheindauer liest die Stundenmittel eines Messwerts (kind „sunshine“ ist nur die Anzeigeart).
            aggregation = "standard" if spec["kind"] == "sunshine" else spec["kind"]
            jobs = [
                (win, side, start, end)
                for win in windows
                for side, start, end in (
                    ("cur", win["start"], win["end"]),
                    *((("vj", win["vj_start"], win["vj_end"]),) if body.vorjahr else ()),
                )
            ]
            # Heute, gestern, Monat und Jahr überlappen sich (ebenso die Vorjahrespartner): ein Lesen je Gruppe statt je Zelle.
            window_rows = self._rows_for_windows(
                spec["entity_id"], aggregation, [(start, end) for _win, _side, start, end in jobs], now_local, read_cache,
            )
            cell_of: dict[str, dict] = {}
            for (win, side, start, end), rows in zip(jobs, window_rows, strict=True):
                cell = cell_of.setdefault(win["key"], {})
                cell[side] = self.summarize(
                    spec["kind"], rows, config, held_off=bool(first_ts and first_ts < start.timestamp()),
                    unit=spec["unit"], until=min(end.timestamp(), now_local.timestamp()),
                )
                # Fehlende Daten sind kein 0: Beginn des Archivs mitgeben, wenn er im Fenster liegt.
                if cell[side] is None and first_ts and first_ts > start.timestamp():
                    cell[f"{side}_from"] = first_ts
            for win in windows:
                cells[win["key"]] = cell_of.get(win["key"], {})
            rows_out.append({**spec, "cells": cells})
            if spec["key"] == "temperature" and "kenntage" not in hidden:
                rows_out.append(self._kenntage_row(spec, windows, body.vorjahr, now_local, read_cache))
        return {
            "tz": str(self.deps.tz),
            "now": now_local.timestamp(),
            "mode": mode,
            "at": stichtag.isoformat() if stichtag else None,
            "today": now_local.date().isoformat(),
            "years": years,
            "vorjahr": body.vorjahr,
            "rain_day_mm": config["rain_day_mm"],
            "rain_day_minutes": config["rain_day_minutes"],
            "sun_threshold_lx": config["sun_threshold_lx"],
            "sun_relative": self._sun_relative(config),
            "sun_share_pct": config["sun_share_pct"],
            "columns": [
                {
                    "key": win["key"], "range": win["range"], "partial": win["partial"],
                    "cur": {"start": win["start"].timestamp(), "end": win["end"].timestamp()},
                    "vj": {"start": win["vj_start"].timestamp(), "end": win["vj_end"].timestamp()},
                }
                for win in windows
            ],
            "rows": rows_out,
        }

    def _kenntage_row(
        self, spec: dict, windows: list[dict], with_vorjahr: bool, now_local: datetime,
        read_cache: query_mod.QueryReadCache,
    ) -> dict:
        """Frost-, Eis-, Sommer- und heiße Tage als Zeilen unter der Außentemperatur. Nur Monats- und
        Jahresspalten (an einem einzelnen Tag ist das keine Kennzahl); der laufende Tag zählt nie."""
        tz, today = self.deps.tz, now_local.date()
        cells: dict[str, dict] = {}
        for win in windows:
            if win["range"] == "day":
                cells[win["key"]] = {}
                continue
            cell: dict = {}
            for side, start, end in (
                ("cur", win["start"], win["end"]),
                *((("vj", win["vj_start"], win["vj_end"]),) if with_vorjahr else ()),
            ):
                points = query_mod.query_daily_series(
                    self.deps.data_dir, self.deps.index, spec["entity_id"], start, end, tz, now_local, read_cache,
                )
                cell[side] = analysis.count_kenntage(
                    points, tz, start.timestamp(), end.timestamp(),
                    period_columns.vj_today(win, today) if side == "vj" else today, unit=spec["unit"],
                )
            cells[win["key"]] = cell
        return {
            "key": "kenntage", "entity_id": spec["entity_id"], "label": tr("Kenntage"), "kind": "kenntage",
            "unit": "", "decimals": 0, "cells": cells,
        }

    # -- Auswertungen über viele Jahre (Phase 2) ----------------------------------------

    def _precip_role(self, config: dict, mode: str) -> tuple[str, str] | None:
        """(Entität, Art) der Niederschlagsrolle; ``mm`` = Zähler, ``dur`` = Regensensor. Fehlt die
        gewünschte Art, gilt die andere; ohne beide None."""
        roles = {"mm": "precip_mm", "dur": "precip_dur"}
        if mode not in roles:
            return None  # ungültiger Modus aus der Adresse: wie „nicht zugeordnet“, nicht ein KeyError/HTTP 500 (Code-Review D-N9)
        for kind in (mode, "dur" if mode == "mm" else "mm"):
            entity_id = config.get(roles[kind])
            entity = self.deps.index.get_entity(entity_id) if entity_id else None
            if entity is not None and entity["aggregation_type"] in ROLE_TYPES[roles[kind]]:
                return entity_id, kind
        return None

    def _daily(self, entity_id: str, now_local: datetime, since: date | None = None, until: date | None = None) -> list:
        """Tagesreihe ab dem 1. Januar des ersten Archivjahres; mit ``since`` erst ab Mitternacht dieses Tages, mit ``until``
        (einschließlich) nur bis zum Ende dieses Tages; ohne ``until`` bis jetzt.

        Ein Aufrufer, der nur die letzten Tage braucht, soll nicht die ganze Historie lesen: Das laufende Jahr
        wird nie zwischengespeichert, die Kosten wuchsen also mit jedem Tag seit dem 1. Januar und mit jedem Sensor."""
        entity = self.deps.index.get_entity(entity_id)
        first = entity["first_ts"] if entity else None
        if first is None:
            return []
        start = datetime.fromtimestamp(first, self.deps.tz).replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        if since is not None:
            start = max(start, datetime(since.year, since.month, since.day, tzinfo=self.deps.tz))
        end = now_local
        if until is not None and until < now_local.date():
            end = datetime(until.year, until.month, until.day, tzinfo=self.deps.tz) + timedelta(days=1) - timedelta(seconds=1)
        return query_mod.query_daily_series(
            self.deps.data_dir, self.deps.index, entity_id, start, end, self.deps.tz, now_local,
            query_mod.QueryReadCache(),
        )

    def _amount_unit(self, entity_id: str) -> str:
        """Beschriftung der Niederschlagsmenge: die Einheit der Entität (mm oder in), „mm“ ohne Angabe. Ein Zoll-Zähler stand
        sonst mit der Beschriftung „mm“ da (Code-Review D-N10)."""
        entity = self.deps.index.get_entity(entity_id) if entity_id else None
        return (entity["unit"] if entity is not None else None) or "mm"

    def available_precip(self) -> list[str]:
        """Zugeordnete Niederschlagsarten in fester Reihenfolge (Menge zuerst)."""
        config = _load_config(self.deps.index)
        return [kind for kind in ("mm", "dur") if (self._precip_role(config, kind) or ("", ""))[1] == kind]

    def compute_precip(self, mode: str, now_local: datetime | None = None, past_years: int = analysis.SHOWN_PAST_YEARS) -> dict | None:
        config = _load_config(self.deps.index)
        role = self._precip_role(config, mode)
        if role is None:
            return None
        entity_id, kind = role
        now_local = now_local or datetime.now(self.deps.tz)
        factor = 1.0 / 60.0 if kind == "dur" else 1.0  # Schalter liefern Sekunden, gezeigt werden Minuten
        daily = {
            analysis.day_of(point, self.deps.tz): (point.value or 0.0) * factor
            for point in self._daily(entity_id, now_local)
        }
        threshold = float(config["rain_day_minutes"] if kind == "dur" else config["rain_day_mm"])
        entity = self.deps.index.get_entity(entity_id)
        # Verglichen wird in der Einheit der Entität; angezeigt (threshold unten) bleibt der eingestellte Wert in mm.
        wet_threshold = threshold if kind == "dur" else analysis.mm_to_unit(threshold, entity["unit"] if entity else None)
        archive_start = (
            datetime.fromtimestamp(entity["first_ts"], self.deps.tz).date() if entity and entity["first_ts"] else None
        )
        result = analysis.precipitation(
            daily, now_local.date(), wet_threshold, hold_to_end=kind == "dur", archive_start=archive_start, past_years=past_years,
        )
        return {
            **result, "mode": kind, "unit": "min" if kind == "dur" else (entity["unit"] or "mm"),
            "threshold": threshold, "entity_id": entity_id, "tz": str(self.deps.tz),
            "available": self.available_precip(),
        }

    def compute_precip_hours(
        self, mode: str, days: int = 1, start: date | None = None, end: date | None = None,
        now_local: datetime | None = None,
    ) -> dict | None:
        """Niederschlag je Stunde der letzten ``days`` Tage (Standard: heute) oder von ``start`` bis ``end``; die Karte fragt
        einen einzelnen Tag, den Stichtag.

        ``hours`` enthält je Stunde ``[Beginn, Wert]``; ``None`` heißt „keine Angabe“ (Stunde in der Zukunft oder vor dem
        Zeitpunkt, ab dem es Stundenwerte gibt), 0 heißt trocken. Zähler (mm) liefern Stundenwerte aus der Stundenstufe,
        die es nur für Entitäten mit ``hourly_rollup`` auch für abgeschlossene Monate gibt; sonst reichen sie bis zum
        Anfang des laufenden Monats zurück (``available_from``). Ein Regensensor (Dauer) hat Stundenzeilen schon immer;
        seine Werte sind Minuten."""
        config = _load_config(self.deps.index)
        role = self._precip_role(config, mode)
        if role is None:
            return None
        entity_id, kind = role
        entity = self.deps.index.get_entity(entity_id)
        if entity is None:
            return None
        tz = self.deps.tz
        now_local = now_local or datetime.now(tz)
        today = now_local.date()
        if start is not None:
            last = min(end or today, today)
            first = min(start, last)
        else:
            last = today
            first = today - timedelta(days=days - 1)
        window_start = datetime(first.year, first.month, first.day, tzinfo=tz)
        following = last + timedelta(days=1)
        window_end = datetime(following.year, following.month, following.day, tzinfo=tz)
        until = min(window_end, now_local)
        first_entity_ts = entity["first_ts"]
        if first_entity_ts is None:
            available_from = None
        elif kind == "dur" or entity["hourly_rollup"]:
            available_from = datetime.fromtimestamp(first_entity_ts, tz).replace(minute=0, second=0, microsecond=0).timestamp()
        else:
            month_start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
            available_from = max(month_start, first_entity_ts)
        values: dict[float, float] = {}
        if available_from is not None and until > window_start:
            read_cache = query_mod.QueryReadCache()
            if kind == "dur":
                values = {
                    row.bucket_start: (row.on_seconds or 0.0) / 60.0
                    for row in self._rows(entity_id, entity["aggregation_type"], window_start, until, now_local, read_cache)
                }
            else:
                values = query_mod.query_hourly_counter_series(
                    self.deps.data_dir, self.deps.index, entity_id, window_start, until, tz, now_local, read_cache,
                )
        hours: list[list] = []
        stamp = window_start.timestamp()
        end_ts = window_end.timestamp()
        until_ts = until.timestamp()
        per_day: dict[date, float] = {}
        peak: dict | None = None
        while stamp < end_ts:
            known = available_from is not None and available_from <= stamp < until_ts
            value = round(values.get(stamp, 0.0), 3) if known else None
            hours.append([stamp, value])
            if value is not None:
                day = datetime.fromtimestamp(stamp, tz).date()
                per_day[day] = per_day.get(day, 0.0) + value
                if value > 0 and (peak is None or value > peak["value"]):
                    peak = {"start": stamp, "value": value}
            stamp += 3600.0
        threshold = float(config["rain_day_minutes"] if kind == "dur" else config["rain_day_mm"])
        wet_threshold = threshold if kind == "dur" else analysis.mm_to_unit(threshold, entity["unit"])
        known_values = [value for _stamp, value in hours if value is not None]
        return {
            "mode": kind, "unit": "min" if kind == "dur" else (entity["unit"] or "mm"), "entity_id": entity_id,
            "from": first.isoformat(), "to": last.isoformat(), "days": (last - first).days + 1,
            "custom": start is not None, "hours": hours,
            "total": round(sum(known_values), 3) if known_values else None,
            "wet_days": sum(1 for total in per_day.values() if total >= wet_threshold) if per_day else None,
            "peak": peak, "available_from": available_from, "live": until < window_end,
            "available": self.available_precip(), "tz": str(tz),
        }

    def compute_monthly(self, metric: str, mode: str = "mm", now_local: datetime | None = None) -> dict | None:
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        if metric == "sun":
            return self._monthly_sun(config, now_local)
        if metric == "temperature":
            entity_id, kind, unit = config["temperature"], "mean", ""
        else:
            role = self._precip_role(config, mode)
            if role is None:
                return None
            entity_id, mode_kind = role
            kind, unit = "sum", ("min" if mode_kind == "dur" else self._amount_unit(entity_id))
        entity = self.deps.index.get_entity(entity_id) if entity_id else None
        if entity is None:
            return None
        points = self._daily(entity_id, now_local)
        if metric != "temperature" and unit == "min":
            points = [replace(point, value=(point.value or 0.0) / 60.0) for point in points]
        today = now_local.date()
        dry_start = None
        if metric != "temperature" and unit == "min" and entity["first_ts"]:
            dry_start = datetime.fromtimestamp(entity["first_ts"], self.deps.tz).date()
        result = analysis.monthly(points, self.deps.tz, today, kind, dry_start)
        result.update(metric=metric, unit=unit or entity["unit"] or "", entity_id=entity_id, tz=str(self.deps.tz))
        result["headline"] = analysis.headline(points, self.deps.tz, today) if metric == "temperature" else None
        return result

    def _monthly_sun(self, config: dict, now_local: datetime, days: list[dict] | None = None) -> dict | None:
        """Sonnenstunden je Monat und Jahr (Form wie beim Monatsvergleich), Summe der Tage mit Werten."""
        entity_id = config["illuminance"]
        if not entity_id or self.deps.index.get_entity(entity_id) is None:
            return None
        days = self.sun_history(config, now_local) if days is None else days
        result = analysis.monthly(analysis.sun_points(days, self.deps.tz, "hours"), self.deps.tz, now_local.date(), "sum")
        result.update(metric="sun", unit="h", entity_id=entity_id, tz=str(self.deps.tz), headline=None)
        return result

    def _heating_rows(self, config: dict) -> list[tuple[dict, dict, str]]:
        """Heizzähler der Konfiguration, die es im Archiv als Zähler gibt: (Zeile, Entität, Einheit)."""
        rows = []
        for row in config.get("heating") or []:
            entity = self.deps.index.get_entity(row["entity_id"])
            if entity is None or entity["aggregation_type"] != "counter":
                continue
            rows.append((row, entity, entity["unit"] or "kWh"))
        return rows

    @staticmethod
    def _heating_name(row: dict, entity: dict) -> str:
        return row["name"] or entity_display_name(row["entity_id"], entity["friendly_name"], entity["custom_name"])

    def _heating_split(self, config: dict) -> tuple[list[dict], list[dict], str]:
        """Heizzähler aufgeteilt in (gerechnete, übersprungene, Einheit des Reiters).

        Energiezähler (Wh, kWh, MWh) rechnen in kWh. Gibt es keinen, rechnen Gaszähler in m³ unverändert, ohne
        Brennwert wäre jede Umrechnung geraten. Mit beiden Arten bleiben die Gaszähler draußen: m³ und kWh
        ließen sich nicht addieren. Jede andere Einheit bleibt immer draußen."""
        energy, gas, other = [], [], []
        for row, entity, unit in self._heating_rows(config):
            name = self._heating_name(row, entity)
            if unit in HEATING_UNIT_SCALE:
                energy.append({
                    "entity_id": row["entity_id"], "unit": unit, "name": name, "scale": HEATING_UNIT_SCALE[unit],
                    "manual": row.get("mode") == "manual",
                })
            elif unit in HEATING_GAS_UNITS:
                gas.append({
                    "entity_id": row["entity_id"], "unit": HEATING_GAS_UNIT, "name": name, "scale": 1.0,
                    "manual": row.get("mode") == "manual",
                })
            else:
                other.append({"entity_id": row["entity_id"], "name": name, "unit": unit})
        skipped = [{k: c[k] for k in ("entity_id", "name", "unit")} for c in (gas if energy else [])] + other
        if energy:
            return energy, skipped, "kWh"
        return gas, skipped, HEATING_GAS_UNIT if gas else "kWh"

    def heating_counters(self, config: dict) -> list[dict]:
        """Heizzähler, die der Reiter Heizen rechnet (Name, Einheit, Faktor in die Einheit des Reiters)."""
        return self._heating_split(config)[0]

    def heating_skipped(self, config: dict) -> list[dict]:
        """Heizzähler, die der Reiter Heizen wegen ihrer Einheit nicht rechnet (Name, Einheit)."""
        return self._heating_split(config)[1]

    def compute_heating(self, now_local: datetime | None = None) -> dict | None:
        """Tage der Heizperiode mit Außentemperatur und kWh je Heizzähler. Gradtagzahl, Ausgleichsgerade
        und Monatstabelle rechnet der Browser daraus, damit Heizgrenze und Raumtemperatur ohne Rundlauf
        änderbar sind (siehe static/js/wetter-heating.js)."""
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        counters, skipped, unit = self._heating_split(config)
        temperature = config["temperature"]
        if not (counters or skipped) or not temperature or self.deps.index.get_entity(temperature) is None:
            return None
        # Grenzen und Raumtemperatur stehen in °C; die Tagesmittel kommen in der Einheit des Sensors (°F, K) und
        # werden hier umgerechnet (Code-Review D-M6).
        temperature_days = analysis.series_to_celsius(
            self._daily(temperature, now_local), self.deps.index.get_entity(temperature)["unit"],
        )
        # Von Hand abgelesene Zähler rechnen in Ablesezeiträumen und stehen für sich (Roadmap 1.82): Tageswerte
        # laufender Zähler und Monatssummen ließen sich nicht sinnvoll addieren.
        running = [c for c in counters if not c["manual"]]
        manual = [c for c in counters if c["manual"]]
        days = analysis.heating_days(
            temperature_days, [self._daily(c["entity_id"], now_local) for c in running],
            [c["scale"] for c in running], self.deps.tz, now_local.date(),
        ) if running else []
        readings = []
        for c in manual:
            series = self._daily(c["entity_id"], now_local)
            readings.append({
                "entity_id": c["entity_id"], "name": c["name"],
                "records": analysis.heating_readings(
                    temperature_days, series, c["scale"], self.deps.tz, now_local.date(),
                    self._late_readings(c["entity_id"], series, now_local),
                ),
            })
        flow = config["heating_flow"]
        flow_entity = self.deps.index.get_entity(flow) if flow else None
        flow_days = analysis.heating_flow_days(
            temperature_days, analysis.series_to_celsius(self._daily(flow, now_local), flow_entity["unit"]),
            self.deps.tz, now_local.date(),
        ) if flow_entity is not None else []
        return {
            "counters": [{"entity_id": c["entity_id"], "name": c["name"]} for c in running],
            "manual": readings, "skipped": skipped, "unit": unit,
            "days": days, "flow_days": flow_days, "room": config["heating_room"], "limit": config["heating_limit"],
            "sun": self._heating_sun(days, config, now_local),
            "today": now_local.date().isoformat(), "tz": str(self.deps.tz),
        }

    def _late_readings(self, entity_id: str, series: list, now_local: datetime) -> set[date]:
        """Tage eines abgelesenen Zählers, an denen erst ab 12 Uhr abgelesen wurde (siehe analysis.heating_readings).

        Die Tagesreihe kennt keine Uhrzeit; sie steht in den Rohwerten. Gelesen werden nur die Tage mit einer Zeile
        (Ablesungen und die erste Zeile), je Tag die Uhrzeit des höchsten Standes. Fehlen die Rohwerte (Aufbewahrung
        abgelaufen), zählt der Tag als Ablesung am Morgen."""
        late: set[date] = set()
        tz = self.deps.tz
        for index, point in enumerate(sorted(series, key=lambda p: p.day_start)):
            if index and not (point.value or 0.0) > 0:
                continue
            start = point.day_start
            day = analysis.day_of(point, tz)
            end = datetime(day.year, day.month, day.day, tzinfo=tz) + timedelta(days=1)
            best: tuple[float, float] | None = None
            for ts, value in cleanup_mod.iter_raw_rows(
                self.deps.data_dir, self.deps.index, entity_id, start, end.timestamp(), tz, now=now_local,
            ):
                if best is None or value > best[1]:
                    best = (ts, value)
            if best is not None and datetime.fromtimestamp(best[0], tz).hour >= 12:
                late.add(day)
        return late

    def _heating_sun(self, days: list[list], config: dict, now_local: datetime) -> dict[str, str]:
        """Tagesklasse (``sunny``/``mixed``/``overcast``) der Heiztage, soweit die Helligkeit sie hergibt.

        Dieselbe Regel wie beim Tagesbild (``_sun_days``); Tage ohne Klasse fehlen. Ohne Rolle Helligkeit oder
        ohne Heiztage ist das Ergebnis leer, der Reiter Heizen bleibt dann unverändert."""
        entity = self.deps.index.get_entity(config["illuminance"]) if config["illuminance"] else None
        if entity is None or not entity["first_ts"] or not days:
            return {}
        archive_start = datetime.fromtimestamp(entity["first_ts"], self.deps.tz).date()
        first = max(date.fromisoformat(days[0][0]), archive_start)
        last = date.fromisoformat(days[-1][0])
        if first > last:
            return {}
        wanted = {day[0] for day in days}
        return {
            entry["date"].isoformat(): entry["class"]
            for entry in self._sun_days(first, last, config, now_local)
            if entry["class"] and entry["date"].isoformat() in wanted
        }

    def compute_matrix(self, metric: str, mode: str = "mm", now_local: datetime | None = None) -> dict | None:
        """Jahr×Tag-Matrix. metric: ``avg``/``max``/``min`` (Außentemperatur) oder ``precip``."""
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        today = now_local.date()
        if metric == "sun":
            return self._matrix_sun(config, now_local)
        if metric == "precip":
            role = self._precip_role(config, mode)
            if role is None:
                return None
            entity_id, kind = role
            entity = self.deps.index.get_entity(entity_id)
            start = datetime.fromtimestamp(entity["first_ts"], self.deps.tz).date() if entity["first_ts"] else None
            result = analysis.matrix(
                self._daily(entity_id, now_local), self.deps.tz, today, "value",
                scale=1.0 / 60.0 if kind == "dur" else 1.0, archive_start=start,
                dry_fill=kind == "dur", require_coverage=False,
            )
            unit = "min" if kind == "dur" else (entity["unit"] or "mm")
        else:
            entity_id = config["temperature"]
            entity = self.deps.index.get_entity(entity_id) if entity_id else None
            if entity is None:
                return None
            field = {"avg": "value", "max": "max_value", "min": "min_value"}.get(metric)
            if field is None:
                raise ValueError(metric)
            start = datetime.fromtimestamp(entity["first_ts"], self.deps.tz).date() if entity["first_ts"] else None
            result = analysis.matrix(
                self._daily(entity_id, now_local), self.deps.tz, today, field, archive_start=start,
            )
            unit = entity["unit"] or "°C"
        return {**result, "metric": metric, "unit": unit, "entity_id": entity_id, "today": today.isoformat(), "tz": str(self.deps.tz)}

    def _matrix_sun(self, config: dict, now_local: datetime) -> dict | None:
        """Jahr×Tag-Matrix der Tagesklassen (0 trüb, 1 wechselhaft, 2 sonnig); ``hours`` nennt die Sonnenstunden je Tag."""
        entity_id = config["illuminance"]
        entity = self.deps.index.get_entity(entity_id) if entity_id else None
        if entity is None:
            return None
        days = self.sun_history(config, now_local)
        today = now_local.date()
        start = datetime.fromtimestamp(entity["first_ts"], self.deps.tz).date() if entity["first_ts"] else None
        result = analysis.matrix(
            analysis.sun_points(days, self.deps.tz, "class"), self.deps.tz, today, "value", archive_start=start,
        )
        hours = {entry["date"].isoformat(): round(entry["hours"], 1) for entry in days if entry["class"]}
        return {
            **result, "metric": "sun", "unit": "", "entity_id": entity_id, "today": today.isoformat(),
            "tz": str(self.deps.tz), "hours": hours,
        }

    def compute_temperatures(self, days: int, now_local: datetime | None = None, start: date | None = None, end: date | None = None) -> dict | None:
        """Tagesmittel der Außentemperatur und aller weiteren Sensoren für die letzten ``days`` Tage; mit ``start``
        (und ``end``, sonst heute) für einen eigenen Zeitraum. Ein Start vor dem Archivbeginn rückt auf den ersten Tag mit Daten."""
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        all_specs = self._row_specs(config)
        # Ein weiterer Sensor mit „%“ ist ein Feuchtesensor: Er bekommt eine eigene Achse, nicht die der Temperaturen.
        specs = [spec for spec in all_specs if spec["key"].split(":")[0] == "temperature" and spec["unit"] != "%"]
        humidity_specs = [
            spec for spec in all_specs
            if (spec["key"].split(":")[0] == "temperature" and spec["unit"] == "%")
        ]
        if not specs and not humidity_specs:
            return None
        if humidity_specs:
            humidity_specs = [spec for spec in all_specs if spec["key"] == "humidity"] + humidity_specs
        today = now_local.date()
        if start is not None:
            end = min(end or today, today)
            firsts = [entity["first_ts"] for spec in all_specs if (entity := self.deps.index.get_entity(spec["entity_id"])) and entity["first_ts"]]
            if firsts:
                start = max(start, datetime.fromtimestamp(min(firsts), self.deps.tz).date())
            start = min(start, end)
            days = (end - start).days + 1
            dates = [start + timedelta(days=offset) for offset in range(days)]
        else:
            end = None
            dates = [today - timedelta(days=offset) for offset in range(days - 1, -1, -1)]

        def build(chosen: list[dict]) -> list[dict]:
            series = []
            for spec in chosen:
                by_day = {
                    analysis.day_of(point, self.deps.tz): point.value
                    for point in self._daily(spec["entity_id"], now_local, since=dates[0], until=dates[-1])
                    if point.covered and point.value is not None
                }
                series.append({
                    "key": spec["key"], "entity_id": spec["entity_id"],
                    # Die Außenreihen heißen im Diagramm wie in der Tabelle („Temperatur außen“), nicht wie die Kacheln:
                    # Neben den Räumen wäre „Temperatur“ oder „Luftfeuchte“ allein nicht als Außenwert erkennbar.
                    "label": tr("Luftfeuchte außen") if spec["key"] == "humidity" else spec["label"],
                    "unit": spec["unit"],
                    # Raum und Etage der weiteren Sensoren für die Auswahl im Diagramm (die Außenwerte haben keinen).
                    "room": spec.get("room", ""), "floor": spec.get("floor", ""),
                    "values": [round(by_day[day], 1) if day in by_day else None for day in dates],
                })
            return series

        return {
            "days": days, "custom": start is not None, "dates": [day.isoformat() for day in dates], "series": build(specs),
            "humidity": build(humidity_specs) if humidity_specs else [],
        }

    def _course_day_values(
        self, metric: str, config: dict, dates: list[date], now_local: datetime, precip_mode: str = "mm",
    ) -> tuple[list[float | None], str, str] | None:
        """Tageswerte von ``metric`` für ``dates`` (zusammenhängende Tage): (Werte, Einheit, Entität) oder None, wenn die
        Größe nicht zugeordnet ist. Ein Tag ohne Wert ist None, nie 0 (Ausnahme: Regensensor ab Archivbeginn)."""
        first, last = dates[0], dates[-1]
        if metric == "sun":
            entity_id = config["illuminance"]
            if not entity_id or self.deps.index.get_entity(entity_id) is None:
                return None
            by_day = {
                entry["date"]: entry["hours"]
                for entry in self._sun_days_cached(first, last, config, now_local) if entry["hours"] is not None
            }
            return [round(by_day[day], 1) if day in by_day else None for day in dates], "h", entity_id
        dry_start = None
        factor = 1.0
        if metric == "temperature":
            entity_id, unit = config["temperature"], ""
        else:
            role = self._precip_role(config, precip_mode)
            if role is None:
                return None
            entity_id, kind = role
            unit = "min" if kind == "dur" else ""
            factor = 1.0 / 60.0 if kind == "dur" else 1.0
        entity = self.deps.index.get_entity(entity_id) if entity_id else None
        if entity is None:
            return None
        if metric == "precip" and unit == "min" and entity["first_ts"]:
            dry_start = datetime.fromtimestamp(entity["first_ts"], self.deps.tz).date()
        by_day = {
            analysis.day_of(point, self.deps.tz): point.value
            for point in self._daily(entity_id, now_local, since=first, until=last)
            if point.value is not None and (metric != "temperature" or point.covered)
        }
        values: list[float | None] = []
        for day in dates:
            if day in by_day:
                values.append(round(by_day[day] * factor, 1))
            else:
                values.append(0.0 if dry_start is not None and day >= dry_start else None)
        return values, unit or entity["unit"] or "", entity_id

    @staticmethod
    def _course_buckets(values: list[float | None], dates: list[date], weekly: bool, mean: bool) -> tuple[list[date], list[float | None]]:
        """Tageswerte unverändert oder zu Wochenblöcken ab dem ersten Tag (Mittel bzw. Summe der Tage mit Wert; ein Block
        ohne Wert bleibt None)."""
        if not weekly:
            return dates, values
        out_dates, out = [], []
        for offset in range(0, len(values), 7):
            block = [value for value in values[offset:offset + 7] if value is not None]
            out_dates.append(dates[offset])
            out.append(round(sum(block) / len(block) if mean else sum(block), 1) if block else None)
        return out_dates, out

    def compute_daily_course(
        self, metric: str, days: int = 7, start: date | None = None, end: date | None = None, compare: str = "previous",
        now_local: datetime | None = None, precip_mode: str = "mm",
    ) -> dict | None:
        """Tagesverlauf von Temperatur (Tagesmittel), Niederschlag oder Sonnenstunden (Tagessummen) der letzten ``days``
        Tage oder von ``start`` bis ``end`` (sonst heute), optional mit einem Vergleichszeitraum gleicher Länge:
        ``previous`` direkt davor, ``year`` dieselben Tage ein Jahr früher. Tag ``k`` des Vergleichs gehört zu Tag ``k`` des
        Zeitraums. Ab ``DAILY_COURSE_WEEKLY_FROM`` Tagen kommen Wochenblöcke. ``summary`` fasst die Tage zusammen, an
        denen beide Zeiträume einen Wert haben (ohne Vergleich: alle Tage des Zeitraums)."""
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        today = now_local.date()
        if start is not None:
            last = min(end or today, today)
            first = min(start, last)
            dates = [first + timedelta(days=offset) for offset in range((last - first).days + 1)]
        else:
            dates = [today - timedelta(days=offset) for offset in range(days - 1, -1, -1)]
        found = self._course_day_values(metric, config, dates, now_local, precip_mode)
        if found is None:
            return None
        values, unit, entity_id = found
        weekly = len(dates) >= DAILY_COURSE_WEEKLY_FROM
        mean = metric == "temperature"
        bucket_dates, bucket_values = self._course_buckets(values, dates, weekly, mean)
        compare_out = None
        compare_values: list[float | None] | None = None
        if compare:
            if compare == "year":
                try:
                    shifted = dates[0].replace(year=dates[0].year - 1)
                except ValueError:  # 29. Februar
                    shifted = dates[0].replace(year=dates[0].year - 1, day=28)
            else:
                shifted = dates[0] - timedelta(days=len(dates))
            compare_dates = [shifted + timedelta(days=offset) for offset in range(len(dates))]
            other = self._course_day_values(metric, config, compare_dates, now_local, precip_mode)
            compare_values = other[0] if other else [None] * len(dates)
            c_dates, c_values = self._course_buckets(compare_values, compare_dates, weekly, mean)
            compare_out = {
                "kind": compare, "dates": [day.isoformat() for day in c_dates], "values": c_values,
                "from": compare_dates[0].isoformat(), "to": compare_dates[-1].isoformat(),
            }
        # Mit Vergleich zählt der angefangene heutige Tag nicht: Seine Summe oder sein Mittel liegt neben einem ganzen
        # Vergleichstag (Code-Review D-N11). Ohne Vergleich bleibt er in der Zusammenfassung.
        pairs = [
            (value, compare_values[position] if compare_values is not None else None)
            for position, value in enumerate(values)
            if value is not None and (compare_values is None or (compare_values[position] is not None and dates[position] < today))
        ]
        summary = None
        if pairs:
            current = [pair[0] for pair in pairs]
            summary = {
                "kind": "mean" if mean else "sum", "days": len(pairs),
                "value": round(sum(current) / len(current) if mean else sum(current), 1),
                "compare": None if compare_values is None else round(
                    sum(pair[1] for pair in pairs) / len(pairs) if mean else sum(pair[1] for pair in pairs), 1
                ),
            }
        return {
            "metric": metric, "unit": unit, "entity_id": entity_id, "granularity": "week" if weekly else "day",
            "custom": start is not None, "days": len(dates), "from": dates[0].isoformat(), "to": dates[-1].isoformat(),
            "dates": [day.isoformat() for day in bucket_dates], "values": bucket_values,
            "compare": compare_out, "summary": summary, "tz": str(self.deps.tz),
        }

    def compute_longterm(self, now_local: datetime | None = None, years: int = 0, from_year: int = 0, to_year: int = 0) -> dict | None:
        """Kenntage und Rekorde der Langzeit-Seite. ``years`` > 0 beschränkt die Rekorde auf die neuesten so vielen Jahre
        mit Daten (wie die Auswahl „Letzte 5“ der Seite); 0 heißt alle. ``from_year``/``to_year`` (je 0 = offen) wählen
        stattdessen die Jahre von … bis …. Die Kenntage liefern immer alle Jahre."""
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        if not config["temperature"] or self.deps.index.get_entity(config["temperature"]) is None:
            return None
        today = now_local.date()
        points = self._daily(config["temperature"], now_local)
        temperature_unit = self.deps.index.get_entity(config["temperature"])["unit"]
        tz = self.deps.tz
        with_data = sorted({analysis.day_of(point, tz).year for point in points})
        first_year = with_data[-years] if 0 < years < len(with_data) else None  # None: alle Jahre
        last_year = None
        if from_year or to_year:
            first_year, last_year = from_year or None, to_year or None
        in_range = (lambda day: (first_year is None or day.year >= first_year) and (last_year is None or day.year <= last_year))  # noqa: E731
        found = analysis.records([p for p in points if in_range(analysis.day_of(p, tz))], tz, today)
        entries: list[dict] = []
        if found:
            for key in ("warmest_day", "coldest_day", "highest", "lowest"):
                entries.append({"key": key, "entity_id": config["temperature"], **found[key]})
            gust_id = config.get("gust")
            if gust_id and self.deps.index.get_entity(gust_id) is not None:
                gusts = [
                    p for p in self._daily(gust_id, now_local)
                    if p.covered and p.max_value is not None and analysis.day_of(p, self.deps.tz) < today
                    and in_range(analysis.day_of(p, self.deps.tz))
                ]
                if gusts:
                    top = max(gusts, key=lambda p: (p.max_value, -p.day_start))
                    entries.append({
                        "key": "strongest_gust", "entity_id": gust_id,
                        "value": round(top.max_value, 2), "date": analysis.day_of(top, self.deps.tz).isoformat(),
                    })
            precip = self._precip_role(config, "mm")
            if precip is not None:
                factor = 1.0 / 60.0 if precip[1] == "dur" else 1.0
                days = [
                    p for p in self._daily(precip[0], now_local)
                    if analysis.day_of(p, self.deps.tz) < today and in_range(analysis.day_of(p, self.deps.tz))
                ]
                if days:
                    top = max(days, key=lambda p: ((p.value or 0.0), -p.day_start))
                    entries.append({
                        "key": "wettest_day" if precip[1] == "mm" else "rainiest_day", "entity_id": precip[0],
                        "unit": self._amount_unit(precip[0]) if precip[1] == "mm" else "min",
                        "value": round((top.value or 0.0) * factor, 2), "date": analysis.day_of(top, self.deps.tz).isoformat(),
                    })
            for entry in entries:
                entry["offset_days"] = (date.fromisoformat(entry["date"]) - today).days
                if "unit" not in entry:
                    source = self.deps.index.get_entity(entry["entity_id"])
                    entry["unit"] = (source["unit"] if source else "") or ""
        entity = self.deps.index.get_entity(config["temperature"])
        sun_days = self.sun_history(config, now_local)
        sun_kenntage = analysis.sun_kenntage(sun_days) if sun_days else None
        if sun_days:
            recent_sun = [entry for entry in sun_days if in_range(entry["date"])]
            found_sun = analysis.sun_records(recent_sun, self._monthly_sun(config, now_local, recent_sun) or {"years": {}}, today)
            if found_sun:
                for key in ("sunniest_day", "sunniest_month", "longest_sunny_streak", "longest_overcast_streak"):
                    if key in found_sun:
                        entry = {
                            "key": key, "entity_id": config["illuminance"], **found_sun[key],
                            "unit": {"sunniest_day": "h", "sunniest_month": "h"}.get(key, ""),
                        }
                        entry["offset_days"] = (date.fromisoformat(entry["date"]) - today).days
                        # Die Tage reichen bis gestern: endet die Folge dort, läuft sie noch.
                        entry["ongoing"] = key.endswith("_streak") and entry.get("end") == (today - timedelta(days=1)).isoformat()
                        entries.append(entry)
        snow = self._snow_longterm(config, now_local, in_range)
        entries += snow.pop("entries")
        return {
            "kenntage": analysis.kenntage(points, self.deps.tz, today, temperature_unit),
            "sun_kenntage": sun_kenntage,
            **snow,
            "records": entries, "records_since": found["since"] if found else None,
            "records_days": found["days"] if found else 0,
            "unit": entity["unit"] or "°C", "tz": str(self.deps.tz), "today": today.isoformat(),
            "current_year": today.year,
        }

    def _snow_longterm(self, config: dict, now_local: datetime, in_range: Callable[[date], bool]) -> dict:
        """Schneefalltage, Saisons und Rekordzeilen der Langzeit-Seite (ROADMAP 1.75); ``entries`` sind die Rekordzeilen.

        Ohne Rolle „Wetterzustand“ oder ohne Entität ist ``snow_enabled`` falsch und der Rest leer. Mit Rolle, aber ohne
        abgeschlossenen Tag steht nur ``snow_since`` (Archivbeginn des Zustands) fest, damit die Seite „seit …“ sagen kann.
        Kenntage und Saisons zeigen alle Jahre, die Rekorde nur die gewählten (wie die übrigen Rekorde)."""
        entity_id = config.get("weather_state")
        entity = self.deps.index.get_entity(entity_id) if entity_id else None
        empty = {
            "snow_enabled": False, "snow_since": None, "snow_kenntage": None, "snow_seasons": [], "snow_precip": None,
            "snow_rain_sensor": False, "entries": [],
        }
        if entity is None or entity["aggregation_type"] != "state":
            return empty
        since = datetime.fromtimestamp(entity["first_ts"], self.deps.tz).date().isoformat() if entity["first_ts"] else None
        days = self.snow_history(config, now_local)
        if not days:
            return {**empty, "snow_enabled": True, "snow_since": since}
        min_s = float(config["rain_day_minutes"]) * 60.0
        today = now_local.date()
        entries = []
        found = analysis.snow_records([day for day in days if in_range(day["date"])], min_s, today)
        for key in ("longest_snow_streak", "earliest_first_snow", "latest_last_snow"):
            if found and key in found:
                entry = {"key": key, "entity_id": entity_id, "unit": "", **found[key]}
                entry["offset_days"] = (date.fromisoformat(entry["date"]) - today).days
                entries.append(entry)
        precip_role = self._precip_role(config, "mm")
        precip: dict[date, float] | None = None
        precip_info = None
        if precip_role is not None:
            # Menge in mm, Dauer des Regensensors in Stunden: derselbe Tageswert wie bei den Rekorden, nur in anderer Einheit.
            factor, unit = (1.0, self._amount_unit(precip_role[0])) if precip_role[1] == "mm" else (1.0 / 3600.0, "h")
            precip = {
                analysis.day_of(point, self.deps.tz): (point.value or 0.0) * factor
                for point in self._daily(precip_role[0], now_local) if analysis.day_of(point, self.deps.tz) < today
            }
            precip_info = {"unit": unit, "mode": precip_role[1]}
        return {
            "snow_enabled": True, "snow_since": since, "snow_min_minutes": config["rain_day_minutes"],
            "snow_kenntage": analysis.snow_kenntage(days, min_s), "snow_precip": precip_info,
            "snow_rain_sensor": self._snow_rain_sensor(config) is not None,
            "snow_seasons": analysis.snow_seasons(days, min_s, today, precip), "entries": entries,
        }

    # -- Kacheln -----------------------------------------------------------------------

    def compute_tiles(self, now_local: datetime | None = None, at: str | None = None, overview: bool = False) -> list[dict]:
        """Kacheln für heute oder, mit ``at`` (Stichtag vor heute), für diesen Tag: Wert am Tagesende, Tiefst-
        und Höchstwert des Tages, bei Zählern der Tag und der Vortag. ``overview`` lässt die weiteren Sensoren weg, deren
        Kachel in der Einrichtung abgeschaltet ist; die Lovelace-Karte wählt ihre Werte selbst und fragt ohne das Flag."""
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        stichtag = parse_stichtag(at, now_local.date())
        anchor = datetime(stichtag.year, stichtag.month, stichtag.day, 12, tzinfo=self.deps.tz) if stichtag else None
        read_cache = query_mod.QueryReadCache()
        today = self.column_windows("heute", now_local, "bis_jetzt", anchor)
        yesterday = self.column_windows("gestern", now_local, "bis_jetzt", anchor)
        tiles = []
        for spec in self._row_specs(config):
            if overview and spec.get("tile") is False:
                continue
            entity = self.deps.index.get_entity(spec["entity_id"])
            # Die Sonnenscheindauer liest die Stundenmittel eines Messwerts („sunshine“ ist nur die Anzeigeart).
            aggregation_type = "standard" if spec["kind"] == "sunshine" else spec["kind"]  # "standard"/"counter"/"switch" sind zugleich die Aggregationstypen
            now_summary = self.summarize(
                spec["kind"],
                self._rows(spec["entity_id"], aggregation_type, today["start"], today["end"], now_local, read_cache),
                config, held_off=bool(entity and entity["first_ts"] and entity["first_ts"] < today["start"].timestamp()),
                unit=spec["unit"], until=min(today["end"].timestamp(), now_local.timestamp()),
            )
            yesterday_summary = None
            if spec["kind"] != "standard":
                yesterday_summary = self.summarize(
                    spec["kind"],
                    self._rows(spec["entity_id"], aggregation_type, yesterday["start"], yesterday["end"], now_local, read_cache),
                    config, held_off=bool(entity and entity["first_ts"] and entity["first_ts"] < yesterday["start"].timestamp()),
                    unit=spec["unit"], until=min(yesterday["end"].timestamp(), now_local.timestamp()),
                )
            tiles.append({
                "key": spec["key"], "entity_id": spec["entity_id"], "kind": spec["kind"],
                "label": tr(TILE_LABELS[spec["key"]]) if spec["key"] in TILE_LABELS else spec["label"],
                "unit": spec["unit"], "decimals": spec["decimals"],
                # Raum und Etage der weiteren Sensoren für die Kachel je Raum (Außenwerte und Rollen haben keinen).
                "room": spec.get("room", ""), "floor": spec.get("floor", ""),
                # Nicht entities.last_value: das ist bei vielen Sensoren leer (siehe Energiedashboard).
                "last": query_mod._boundary_value(  # noqa: SLF001 — siehe Modul-Docstring
                    self.deps.data_dir, spec["entity_id"], today["end"].timestamp(), self.deps.tz, read_cache, index=self.deps.index
                ),
                "last_ts": entity["last_ts"] if entity else None,
                "today": now_summary, "yesterday": yesterday_summary,
            })
        return tiles

    # -- Sonnenstunden -------------------------------------------------------------------

    def compute_sunhours(self, at: str | None = None, now_local: datetime | None = None) -> dict | None:
        """Tagesverlauf der Helligkeit (Stundenmittel) mit den Stunden über der Sonnen-Schwelle; None ohne Rolle."""
        config = _load_config(self.deps.index)
        entity_id = config["illuminance"]
        if not entity_id or self.deps.index.get_entity(entity_id) is None:
            return None
        now_local = now_local or datetime.now(self.deps.tz)
        tz = self.deps.tz
        stichtag = parse_stichtag(at, now_local.date())
        day = stichtag or now_local.date()
        start = datetime(day.year, day.month, day.day, tzinfo=tz)
        following = day + timedelta(days=1)
        end = datetime(following.year, following.month, following.day, tzinfo=tz)
        until = min(end, now_local)
        relative = self._sun_relative(config)
        threshold = self._sun_threshold(config)
        base = {
            "tz": str(tz), "date": day.isoformat(), "start": start.timestamp(), "end": end.timestamp(),
            "live": start <= now_local < end, "threshold": threshold, "relative": relative,
            "unit": "%" if relative else (self.deps.index.get_entity(entity_id)["unit"] or "lx"),
            "saturation": None if relative else SUN_SENSOR_SATURATION_LX,
        }
        if until <= start:
            return {**base, "hours": [], "sun_hours": None, "peak": None}
        rows = sorted(
            self._reported_rows(entity_id, start, until, now_local, query_mod.QueryReadCache()),
            key=lambda row: row.bucket_start,
        )
        if relative:
            rows = self._to_relative(rows, config, now_local)
        if not rows:
            return {**base, "hours": [], "sun_hours": None, "peak": None}
        held: list[tuple[float, float]] = []
        wet = self._wet_hours(config, start, until, now_local)
        per_day = self._sunshine_per_day(rows, threshold, until.timestamp(), held, wet)
        by_hour: dict[float, list] = {
            row.bucket_start: [row.bucket_start, row.value, row.max_value if row.max_value is not None else row.value, False]
            for row in rows
        }
        for stamp, value in held:
            by_hour.setdefault(stamp, [stamp, value, value, True])
        hours = [by_hour[stamp] for stamp in sorted(by_hour)]
        top = max(hours, key=lambda row: (row[1], -row[0]))
        return {
            **base, "hours": hours, "sun_hours": per_day.get(day, 0.0) / 3600.0,
            "peak": {"start": top[0], "value": top[2]},
        }

    # -- Tagesbild -----------------------------------------------------------------------

    def _sun_days(
        self, first: date, last: date, config: dict, now_local: datetime, read_until: datetime | None = None,
    ) -> list[dict]:
        """Sonnentage ``first`` bis ``last`` (einschließlich): je Tag ``class`` (sunny, mixed, overcast oder None),
        ``share`` (Sonnenanteil), ``hours`` (Sonnenstunden, auch ohne Klasse; None ohne Werte) und ``bright``
        (helle Stunden). Der Sonnenanteil ist Sonnenstunden geteilt durch die hellen Stunden; hell ist eine Stunde laut
        Dämmerungssensor (sonst nach der Helligkeit selbst) ab der Tag-Schwelle. Ein Tag mit weniger als
        ``DAYIMAGE_MIN_BRIGHT_HOURS`` hellen Stunden (oder ohne Werte) bekommt keine Klasse. Gemeinsame Grundlage von
        Tagesbild, Langzeit-Kenntagen, Monatsvergleich, Jahresmatrix und Rekorden.

        ``read_until``: Die Stundenzeilen werden nur bis dahin gelesen (sonst bis jetzt). Wer nur einen Ausschnitt
        braucht (der Monats-Cache der Sonnentage), liest so nicht die ganze Zeit bis heute mit."""
        entity_id = config["illuminance"]
        tz = self.deps.tz
        read_cache = query_mod.QueryReadCache()
        start = datetime(first.year, first.month, first.day, tzinfo=tz)
        read_end = now_local if read_until is None else min(read_until, now_local)
        main_rows = sorted(
            self._reported_rows(entity_id, start, read_end, now_local, read_cache),
            key=lambda row: row.bucket_start,
        )
        sun_rows = self._to_relative(main_rows, config, now_local, read_cache) if self._sun_relative(config) else main_rows
        wet = self._wet_hours(config, start, read_end, now_local, read_cache)
        sun_seconds = self._sunshine_per_day(sun_rows, self._sun_threshold(config), now_local.timestamp(), wet=wet)
        night_lx, day_lx = config["daylight_night_lx"], config["daylight_day_lx"]
        light_rows = main_rows
        dawn_id = config["illuminance_dawn"]
        if dawn_id and self.deps.index.get_entity(dawn_id) is not None:
            light_rows = self._reported_rows(dawn_id, start, read_end, now_local, read_cache)

        def stats_of(rows: list) -> dict[float, tuple[float, float]]:
            return {row.bucket_start: (row.value, row.max_value if row.max_value is not None else row.value) for row in rows}

        stats = stats_of(light_rows)
        main_stats = stats_of(main_rows)
        dawn_days = {datetime.fromtimestamp(stamp, tz).date() for stamp in stats}
        out = []
        for offset in range((last - first).days + 1):
            day = first + timedelta(days=offset)
            midnight = datetime(day.year, day.month, day.day, tzinfo=tz)
            following = day + timedelta(days=1)
            end = min(datetime(following.year, following.month, following.day, tzinfo=tz), now_local)
            hour_starts = []
            moment = midnight.timestamp()
            while moment < end.timestamp():
                hour_starts.append(moment)
                moment += 3600.0
            # Hat der Dämmerungssensor an diesem Tag keine Zeilen (erst später im Archiv), zählt die Helligkeit selbst.
            classes = daylight.hour_classes(hour_starts, stats if day in dawn_days else main_stats, night_lx, day_lx)
            bright = sum(1 for kind in classes if kind == daylight.DAY)
            kind = None
            share = None
            hours = sun_seconds[day] / 3600.0 if day in sun_seconds else None
            if bright >= DAYIMAGE_MIN_BRIGHT_HOURS and hours is not None:
                share = min(1.0, hours / bright)
                kind = "sunny" if share >= 0.5 else "mixed" if share >= 0.2 else "overcast"
            out.append({"date": day, "class": kind, "share": share, "hours": hours, "bright": bright})
        return out

    def compute_dayimage(self, now_local: datetime | None = None, days: int = DAYIMAGE_DAYS) -> dict | None:
        """Klasse je Tag (sonnig, wechselhaft, trüb) der letzten Tage, Regeln siehe ``_sun_days``."""
        config = _load_config(self.deps.index)
        entity_id = config["illuminance"]
        if not entity_id or self.deps.index.get_entity(entity_id) is None:
            return None
        now_local = now_local or datetime.now(self.deps.tz)
        today = now_local.date()
        counts = {"sunny": 0, "mixed": 0, "overcast": 0, "none": 0}
        out = []
        for entry in self._sun_days(today - timedelta(days=days - 1), today, config, now_local):
            kind = entry["class"]
            counts[kind or "none"] += 1
            out.append({
                "date": entry["date"].isoformat(), "class": kind, "share": entry["share"],
                "sun_hours": entry["hours"] if kind else None, "bright_hours": float(entry["bright"]) if kind else None,
                "today": entry["date"] == today,
            })
        if counts["none"] == days:
            return None
        return {"tz": str(self.deps.tz), "days": out, "counts": counts, "threshold": config["sun_threshold_lx"]}

    def compute_dayimage_detail(self, at: str, now_local: datetime | None = None) -> dict | None:
        """Einzelner Tag aus dem Tagesbild für den Dialog: Helligkeitsverlauf mit den Stunden über der Sonnen-Schwelle
        (wie „Sonnenstunden“) und die Eckwerte des Tages (Temperatur, Regen, Wind, soweit Rollen belegt sind)."""
        now_local = now_local or datetime.now(self.deps.tz)
        sun = self.compute_sunhours(at, now_local)
        if sun is None:
            return None
        conditions = self.compute_conditions_day(sun["date"], now_local, include_today=True)
        return {"sun": sun, "conditions": conditions}

    def compute_pv(
        self, now_local: datetime | None = None, days: int = PV_DAYS, start: date | None = None, end: date | None = None,
    ) -> dict | None:
        """PV-Ertrag gegen Helligkeit der letzten abgeschlossenen Tage (Regeln siehe ``wetter_pv``); ``None`` ohne beide Rollen.

        Ein Süd-Sensor, der sättigt, schreibt bei unverändertem Wert keine Zeile; genau die sonnigsten Stunden
        fehlen dann. Eine Lücke bis ``SUN_MAX_GAP_HOURS`` füllt deshalb der niedrigere der beiden Nachbarwerte
        (wie bei der Sonnenscheindauer, aber vorsichtiger: ein Lückenwert wird nie höher als beide Ränder)."""
        config = _load_config(self.deps.index)
        lux_id, pv_id = config["illuminance"], config["pv_power"]
        lux_entity = self.deps.index.get_entity(lux_id) if lux_id else None
        pv_entity = self.deps.index.get_entity(pv_id) if pv_id else None
        if lux_entity is None or pv_entity is None:
            return None
        scale = pv_scale_kw(pv_entity["unit"])
        if scale is None:
            return None
        tz = self.deps.tz
        now_local = now_local or datetime.now(tz)
        today = now_local.date()
        # Gezeigt werden nur abgeschlossene Tage; ein eigener Zeitraum endet spätestens gestern.
        last_shown = min(end, today - timedelta(days=1)) if start is not None and end is not None else today - timedelta(days=1)
        first_shown = start if start is not None else last_shown - timedelta(days=days - 1)
        if first_shown > last_shown:
            return None
        first = first_shown - timedelta(days=pv_mod.WINDOW_DAYS)
        read_from = datetime(first.year, first.month, first.day, tzinfo=tz)
        read_to = min(now_local, datetime(last_shown.year, last_shown.month, last_shown.day, tzinfo=tz) + timedelta(days=1))
        read_cache = query_mod.QueryReadCache()
        lux_rows = sorted(
            self._reported_rows(lux_id, read_from, read_to, now_local, read_cache),
            key=lambda row: row.bucket_start,
        )
        pv_rows = self._reported_rows(pv_id, read_from, read_to, now_local, read_cache)
        stamps = [row.bucket_start for row in lux_rows]
        lux_at = {row.bucket_start: row.value for row in lux_rows}
        pairs = []
        for row in pv_rows:
            moment = datetime.fromtimestamp(row.bucket_start, tz)
            if moment.date() >= today:
                continue  # nur abgeschlossene Tage
            lux = lux_at.get(row.bucket_start)
            if lux is None:
                after = bisect.bisect_left(stamps, row.bucket_start)
                if 0 < after < len(stamps) and (stamps[after] - stamps[after - 1]) / 3600.0 <= SUN_MAX_GAP_HOURS:
                    lux = min(lux_rows[after - 1].value, lux_rows[after].value)
            if lux is None:
                continue
            pairs.append((moment.date(), moment.hour, float(lux), max(0.0, row.value * scale)))
        shown = [first_shown + timedelta(days=offset) for offset in range((last_shown - first_shown).days + 1)]
        result = pv_mod.evaluate(pairs, shown)
        if result is None:
            return None
        return {
            "tz": str(tz), **result, "window": pv_mod.WINDOW_DAYS, "limit": round(pv_mod.DEVIATION_LIMIT * 100),
            "unit": "kWh", "pv_entity_id": pv_id,
        }

    def archive_sun_days(self, now_local: datetime) -> list[dict] | None:
        """Sonnentage aller abgeschlossenen Tage seit Archivbeginn der Helligkeit (siehe ``sun_history``) für die Karte „Ertrag
        und Wetter“ des Energiedashboards; None, wenn das Wetterdashboard aus ist oder keine Helligkeit zugeordnet ist."""
        if not _is_enabled(self.deps.index):
            return None
        config = _load_config(self.deps.index)
        entity_id = config["illuminance"]
        if not entity_id or self.deps.index.get_entity(entity_id) is None:
            return None
        return self.sun_history(config, now_local)

    def sun_history(self, config: dict, now_local: datetime) -> list[dict]:
        """Alle abgeschlossenen Tage seit Archivbeginn der Helligkeit (Einträge wie ``_sun_days``); leer ohne Rolle."""
        entity = self.deps.index.get_entity(config["illuminance"]) if config["illuminance"] else None
        if entity is None or not entity["first_ts"]:
            return []
        first = datetime.fromtimestamp(entity["first_ts"], self.deps.tz).date()
        yesterday = now_local.date() - timedelta(days=1)
        return self._sun_days_cached(first, yesterday, config, now_local) if first <= yesterday else []

    def snow_history(self, config: dict, now_local: datetime) -> list[dict]:
        """Alle abgeschlossenen Tage seit Archivbeginn des Wetterzustands: ``{"date", "snow_s", "known_s"}``.

        Schnee ist ``snowy`` oder ``snowy-rainy`` (nach dem Rohschlüssel, nie nach der Übersetzung). Leer ohne Rolle
        „Wetterzustand“, ohne Entität, ohne Archivbeginn und für den laufenden Tag (er zählt nie). Kennt die Entität
        noch keinen Schnee-Zustand, haben alle Tage ``snow_s`` 0: sie belegen dann Tage ohne Schnee."""
        entity_id = config.get("weather_state")
        entity = self.deps.index.get_entity(entity_id) if entity_id else None
        if entity is None or entity["aggregation_type"] != "state" or not entity["first_ts"]:
            return []
        today_start = datetime.combine(now_local.date(), datetime.min.time(), tzinfo=self.deps.tz)
        first = datetime.fromtimestamp(entity["first_ts"], self.deps.tz)
        window_start = datetime.combine(first.date(), datetime.min.time(), tzinfo=self.deps.tz)
        if window_start >= today_start:
            return []
        snow_idx = {
            row["idx"] for row in self.deps.index.get_state_map(entity_id)
            if conditions.precip_kind(row["text"]) in conditions.SNOW_KINDS
        }
        read_cache = query_mod.QueryReadCache()
        hours = query_mod.query_state_hours(
            self.deps.data_dir, self.deps.index, entity_id, window_start, today_start, self.deps.tz, now_local, read_cache,
        )
        rain_on: dict[float, float] | None = None
        rain_from = 0.0
        rain_id = self._snow_rain_sensor(config)
        if rain_id is not None:
            rain_entity = self.deps.index.get_entity(rain_id)
            rain_from = float(rain_entity["first_ts"] // 3600 * 3600)
            rain_on = {
                row.bucket_start: row.on_seconds or 0.0
                for row in self._rows(rain_id, "switch", window_start, today_start, now_local, read_cache)
            }
        return analysis.snow_day_totals(hours, snow_idx, STATE_UNAVAILABLE_INDEX, self.deps.tz, rain_on, rain_from)

    def _snow_rain_sensor(self, config: dict) -> str | None:
        """Der Regen-Ein/Aus-Sensor, der die Schneefalltage schärft, oder None (dann zählt der Wetterzustand allein).

        Schnee zählt nur, solange der Sensor an ist. Ein Zähler (Menge) wird dafür nicht herangezogen."""
        entity_id = config.get("precip_dur")
        entity = self.deps.index.get_entity(entity_id) if entity_id else None
        if entity is None or entity["aggregation_type"] != "switch" or not entity["first_ts"]:
            return None
        return entity_id

    def _sun_segment_stats(self, config: dict) -> dict[str, dict[str, tuple[int, int]]]:
        """Name, Änderungszeit und Größe aller Stundensegmente der Entitäten, die in die Sonnentage eingehen."""
        ids = [config["illuminance"]]
        dawn_id = config["illuminance_dawn"]
        if dawn_id and self.deps.index.get_entity(dawn_id) is not None:
            ids.append(dawn_id)
        if self._sun_relative(config):
            ids.append(config["sun_elevation"])
        rain_id = self._snow_rain_sensor(config)
        if rain_id is not None:
            ids.append(rain_id)  # Schalter und Messwerte liegen beide im Stundenlevel, derselbe Pfad
        stats: dict[str, dict[str, tuple[int, int]]] = {}
        for entity_id in ids:
            directory = rollup_mod.rollup_path(self.deps.data_dir, entity_id, rollup_mod.FINE_LEVEL["standard"])
            found: dict[str, tuple[int, int]] = {}
            if directory.is_dir():
                for path in directory.glob("*.parquet"):
                    try:
                        info = path.stat()
                    except FileNotFoundError:
                        continue
                    found[path.name] = (info.st_mtime_ns, info.st_size)
            stats[entity_id] = found
        return stats

    @staticmethod
    def _sun_month_fingerprint(
        stats: dict[str, dict[str, tuple[int, int]]], config: dict, year: int, month: int,
    ) -> tuple | None:
        """Fingerabdruck der Segmente, aus denen die Sonnentage eines Monats entstehen; None = nicht zwischenspeichern.

        Eingang sind der Monat und seine beiden Nachbarn: Eine Lücke bis ``SUN_MAX_GAP_HOURS`` und die Interpolation der
        Sonnenhöhe reichen über den Monatswechsel. Der Folgemonat muss als Segment vorliegen (sonst steht er womöglich
        noch im Hot Buffer und ändert sich laufend), ebenso der Monat selbst."""
        before = (year - 1, 12) if month == 1 else (year, month - 1)
        after = (year + 1, 1) if month == 12 else (year, month + 1)
        names = [rollup_mod.segment_name(*before), rollup_mod.segment_name(year, month), rollup_mod.segment_name(*after), "legacy.parquet"]
        main = stats[config["illuminance"]]
        if names[1] not in main or names[2] not in main:
            return None
        return tuple((entity_id, name, *found[name]) for entity_id, found in stats.items() for name in names if name in found)

    def _sun_days_cached(self, first: date, last: date, config: dict, now_local: datetime) -> list[dict]:
        """Wie ``_sun_days(first, last)``, aber abgeschlossene Monate kommen aus dem Speicher, solange die Segmente
        unverändert sind.

        Vorher las und rechnete jeder Aufruf die ganze Historie neu (alle Stundenzeilen seit Archivbeginn, davon die Hälfte
        der Zeit in der Umrechnung auf Prozent der Klarhimmel-Helligkeit), obwohl sich abgeschlossene Tage nicht mehr
        ändern. Gerechnet wird nur, was nicht im Cache liegt: das zuletzt abgeschlossene und das laufende Monat (ihre
        Segmente stehen womöglich noch im Hot Buffer) sowie jeder Monat mit geändertem Fingerabdruck. Ein Ausschnitt wird
        mit einem Tag Vorlauf gerechnet und der Vorlauf verworfen, damit Lückenregel und Sonnenhöhe am Rand gleich bleiben."""
        stats = self._sun_segment_stats(config)
        # Der tatsächliche Modus gehört in den Schlüssel, nicht nur der Schalter: Ob relativ gerechnet wird, hängt auch davon ab,
        # ob die Sonnenhöhen-Entität im Index steht. Für Monate ohne Segment der Sonnenhöhe ist der Fingerabdruck gleich,
        # egal ob sie dort steht; wird sie gelöscht oder später angelegt, käme sonst das Ergebnis des anderen Modus.
        config_key = (
            str(self.deps.data_dir), str(self.deps.tz), *(config.get(name) for name in SUN_CACHE_CONFIG_KEYS),
            self._sun_relative(config),
        )
        current = (now_local.year, now_local.month)
        months: list[tuple[int, int]] = []
        year, month = first.year, first.month
        while (year, month) <= (last.year, last.month):
            months.append((year, month))
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)

        by_day: dict[date, dict] = {}
        pending: list[tuple[tuple[int, int], tuple | None, tuple]] = []  # (Monat, Fingerabdruck, Cache-Schlüssel)
        for ym in months:
            nxt = (ym[0] + 1, 1) if ym[1] == 12 else (ym[0], ym[1] + 1)
            fingerprint = self._sun_month_fingerprint(stats, config, *ym) if nxt < current else None
            key = (config_key, ym, first if (first.year, first.month) == ym else None)
            if fingerprint is not None:
                with _SUN_MONTH_CACHE_LOCK:
                    cached = _SUN_MONTH_CACHE.get(key)
                    if cached is not None and cached[0] == fingerprint:
                        _SUN_MONTH_CACHE.move_to_end(key)
                        by_day.update((entry["date"], entry) for entry in cached[1])
                        continue
            pending.append((ym, fingerprint, key))

        # Lückenlose Folgen fehlender Monate in einem Durchgang rechnen.
        runs: list[list[tuple[tuple[int, int], tuple | None, tuple]]] = []
        for item in pending:
            ym = item[0]
            if runs and ((runs[-1][-1][0][0] * 12 + runs[-1][-1][0][1]) + 1) == ym[0] * 12 + ym[1]:
                runs[-1].append(item)
            else:
                runs.append([item])
        for run in runs:
            (y0, m0), (y1, m1) = run[0][0], run[-1][0]
            run_first = max(first, date(y0, m0, 1))
            run_last = min(last, (date(y1 + 1, 1, 1) if m1 == 12 else date(y1, m1 + 1, 1)) - timedelta(days=1))
            read_until = datetime.combine(run_last + timedelta(days=2), datetime.min.time(), tzinfo=self.deps.tz)
            entries = self._sun_days(run_first - timedelta(days=1), run_last, config, now_local, read_until)[1:]
            computed = {entry["date"]: entry for entry in entries}
            by_day.update(computed)
            for ym, fingerprint, key in run:
                if fingerprint is None:
                    continue
                month_entries = [entry for entry in entries if (entry["date"].year, entry["date"].month) == ym]
                with _SUN_MONTH_CACHE_LOCK:
                    _SUN_MONTH_CACHE[key] = (fingerprint, month_entries)
                    _SUN_MONTH_CACHE.move_to_end(key)
                    while len(_SUN_MONTH_CACHE) > _SUN_MONTH_CACHE_MAX:
                        _SUN_MONTH_CACHE.popitem(last=False)
        # Kopien: Aufrufer dürfen die Einträge verändern, ohne den Cache mitzuändern.
        return [dict(by_day[first + timedelta(days=offset)]) for offset in range((last - first).days + 1)]

    # -- Tageslicht ----------------------------------------------------------------------

    def _daylight_day(
        self, entity_id: str, day: date, config: dict, now_local: datetime, read_cache: query_mod.QueryReadCache,
    ) -> dict:
        """Auswertung eines Tages: feine Kurve aus den Rohdaten, sonst aus den Stundenzeilen."""
        tz = self.deps.tz
        night_lx, day_lx = config["daylight_night_lx"], config["daylight_day_lx"]
        start = datetime(day.year, day.month, day.day, tzinfo=tz)
        following = day + timedelta(days=1)
        end = datetime(following.year, following.month, following.day, tzinfo=tz)
        live = start <= now_local < end
        until = min(end, now_local)
        base: dict = {"date": day.isoformat(), "start": start.timestamp(), "end": end.timestamp(), "live": live}
        if until <= start:
            return {**base, "resolution": None, "points": [], **daylight.summarize_hours([], [])}
        fine = query_mod._query_live_fine(  # noqa: SLF001 — siehe Modul-Docstring
            self.deps.data_dir, self.deps.index, entity_id, "standard", "day", "line",
            start, until, tz, now_local, read_cache, only_reported=True,
        )
        points = [(row.bucket_start + 150, row.value) for row in fine if row.value is not None]
        if points:
            held = daylight.hold_points(points, start.timestamp(), until.timestamp(), night_lx)
            summary = daylight.summarize_fine(held, night_lx, day_lx, until.timestamp(), live)
            return {**base, "resolution": "fine", "points": [[round(t), round(v, 1)] for t, v in held], **summary}
        rows = self._reported_rows(entity_id, start, until, now_local, read_cache)
        hour_starts = [start.timestamp() + 3600.0 * i for i in range(round((end - start).total_seconds() / 3600))]
        by_hour = {
            round(row.bucket_start): (row.value, row.max_value if row.max_value is not None else row.value)
            for row in rows if row.value is not None
        }
        measured = {hour: by_hour[round(hour)] for hour in hour_starts if round(hour) in by_hour}
        if not measured:
            return {**base, "resolution": None, "points": [], **daylight.summarize_hours(hour_starts, [None] * len(hour_starts))}
        classes = daylight.hour_classes(hour_starts, measured, night_lx, day_lx)
        summary = daylight.summarize_hours(hour_starts, classes)
        return {
            **base, "resolution": "hour",
            "points": [[round(hour + 1800), round(mean, 1)] for hour, (mean, _peak) in measured.items()],
            "hours": [[round(hour), round(mean, 1), round(peak, 1)] for hour, (mean, peak) in measured.items()],
            **summary,
        }

    def compute_daylight(
        self, at: str | None = None, now_local: datetime | None = None, days: int = DAYLIGHT_COMPARE_DAYS,
    ) -> dict | None:
        """Kurve und Kennzahlen für einen Tag (Standard heute) plus ein Vergleich der letzten Tage; None ohne Rolle."""
        config = _load_config(self.deps.index)
        entity_id = config["illuminance_dawn"]
        if not entity_id or self.deps.index.get_entity(entity_id) is None:
            return None
        now_local = now_local or datetime.now(self.deps.tz)
        selected = parse_stichtag(at, now_local.date()) or now_local.date()
        read_cache = query_mod.QueryReadCache()
        shown = [selected - timedelta(days=offset) for offset in range(days)]
        results = [self._daylight_day(entity_id, day, config, now_local, read_cache) for day in shown]
        compare_keys = ("date", "resolution", "from", "to", "length", "morning", "evening", "approx", "ongoing")
        compare = [{key: row[key] for key in compare_keys} for row in results]
        has_elevation = self._add_sun_elevation(compare, config, shown[-1], now_local, read_cache)
        return {
            "tz": str(self.deps.tz),
            "unit": "lx",
            "night_lx": config["daylight_night_lx"],
            "day_lx": config["daylight_day_lx"],
            "now": now_local.timestamp(),
            "day": results[0],
            "compare": compare,
            "has_elevation": has_elevation,
        }

    def _add_sun_elevation(
        self, compare: list[dict], config: dict, first: date, now_local: datetime, read_cache: query_mod.QueryReadCache,
    ) -> bool:
        """Sonnenhöhe (Grad) zum Tagesbeginn und -ende jedes Vergleichstags, wenn die Rolle ``sun_elevation`` belegt ist.

        Sie zeigt, was der Sensor „Tag“ nennt, gemessen am Sonnenstand: Steht die Sonne beim Tagesbeginn erst hoch, ist
        der Sensor beschattet oder wolkenverhangen; ungefähr null Grad wäre Sonnenaufgang. Zwischen den Stundenmitteln
        wird linear interpoliert (die Höhe ändert sich am Horizont um rund 10 Grad je Stunde)."""
        entity_id = config["sun_elevation"]
        if not entity_id or self.deps.index.get_entity(entity_id) is None:
            return False
        tz = self.deps.tz
        start = datetime(first.year, first.month, first.day, tzinfo=tz) - timedelta(hours=2)
        rows = sorted(
            self._reported_rows(entity_id, start, now_local, now_local, read_cache),
            key=lambda row: row.bucket_start,
        )
        points = [(row.bucket_start + 1800.0, row.value) for row in rows]

        def elevation_at(moment: float | None) -> float | None:
            if moment is None or len(points) < 2:
                return None
            after = bisect.bisect_left([point[0] for point in points], moment)
            if after == 0 or after >= len(points):
                return None
            (t0, v0), (t1, v1) = points[after - 1], points[after]
            if t1 - t0 > 3 * 3600:
                return None  # Lücke in den Werten: nichts raten
            return round(v0 + (v1 - v0) * (moment - t0) / (t1 - t0), 1)

        for row in compare:
            row["sun_from"] = elevation_at(row["from"])
            row["sun_to"] = elevation_at(None if row["ongoing"] else row["to"])
        return True

    def compute_daylength(self, now_local: datetime | None = None, past_years: int = DAYLENGTH_PAST_YEARS) -> dict | None:
        """Tageslänge je abgeschlossenem Tag laut Dämmerungssensor (Stunden), für den Jahresverlauf.

        Die Archivwerte sind Stundenmittel; der Übergang über die Tag-Schwelle wird zwischen zwei Stunden
        interpoliert. Fehlt ein Übergang (der Sensor beginnt mitten am Tag), zählt die Zahl heller Stunden.

        Ein Tag zählt nur mit mindestens ``DAYLENGTH_MIN_HOURS`` Stunden Werten; die Archive der Dämmerungssensoren
        sind oft jung, Tage davor fehlen einfach. ``None`` ohne Rolle oder ohne auswertbaren Tag.

        ``past_years``: so viele frühere Jahre zeigt der Verlauf (Vorgabe DAYLENGTH_PAST_YEARS); 0 = alle ab Archivbeginn."""
        config = _load_config(self.deps.index)
        entity_id = config["illuminance_dawn"]
        entity = self.deps.index.get_entity(entity_id) if entity_id else None
        if entity is None or not entity["first_ts"]:
            return None
        tz = self.deps.tz
        now_local = now_local or datetime.now(tz)
        today = now_local.date()
        archive_start = datetime.fromtimestamp(entity["first_ts"], tz).date()
        first = daylength_start(archive_start, today, past_years if past_years else -1)
        start = datetime(first.year, first.month, first.day, tzinfo=tz)
        rows = self._reported_rows(entity_id, start, now_local, now_local, query_mod.QueryReadCache())
        by_hour = {
            round(row.bucket_start): (row.value, row.max_value if row.max_value is not None else row.value)
            for row in rows if row.value is not None
        }
        night_lx, day_lx = config["daylight_night_lx"], config["daylight_day_lx"]
        out = []
        for offset in range((today - first).days):
            day = first + timedelta(days=offset)
            following = day + timedelta(days=1)
            midnight = datetime(day.year, day.month, day.day, tzinfo=tz).timestamp()
            end = datetime(following.year, following.month, following.day, tzinfo=tz).timestamp()
            hour_starts = [midnight + 3600.0 * i for i in range(round((end - midnight) / 3600))]
            measured = {hour: by_hour[round(hour)] for hour in hour_starts if round(hour) in by_hour}
            if len(measured) < DAYLENGTH_MIN_HOURS:
                continue
            summary = daylight.summarize_hours(hour_starts, daylight.hour_classes(hour_starts, measured, night_lx, day_lx))
            if summary["length"] is not None:
                # Stundenmittel als Punkte in der Stundenmitte; der Schwellenübergang wird zwischen zwei Stunden
                # interpoliert, statt auf volle Stunden zu springen (sonst bildet die Kurve Treppen).
                points = [(hour + 1800.0, measured[hour][0]) for hour in hour_starts if hour in measured]
                up, down = daylight.crossings(points, day_lx)
                length = down - up if up is not None and down is not None and down > up else summary["length"]
                out.append([day.isoformat(), round(length / 3600.0, 2)])
        if not out:
            return None
        return {
            "tz": str(tz), "days": out, "today": today.isoformat(), "approx": True,
            # Frühere Jahre im Archiv des Sensors: Grundlage der Auswahl „Vergleichsjahre“.
            "past_available": max(0, today.year - archive_start.year),
        }

    # -- Wetterlage ----------------------------------------------------------------------

    def _recent(
        self, entity_id: str, now_local: datetime, read_cache: query_mod.QueryReadCache, minutes: int = 10,
    ) -> dict | None:
        """Mittel, Maximum und letzter Wert der letzten Minuten; ein Sensor ohne neue Zeile hält seinen Wert."""
        if not entity_id or self.deps.index.get_entity(entity_id) is None:
            return None
        rows = query_mod._query_live_fine(  # noqa: SLF001 — siehe Modul-Docstring
            self.deps.data_dir, self.deps.index, entity_id, "standard", "hour", "line",
            now_local - timedelta(minutes=minutes), now_local, self.deps.tz, now_local, read_cache, only_reported=True,
        )
        rows = [row for row in rows if row.value is not None]
        if not rows:
            held = query_mod._boundary_value(  # noqa: SLF001
                self.deps.data_dir, entity_id, now_local.timestamp(), self.deps.tz, read_cache, index=self.deps.index,
            )
            return None if held is None else {"mean": held, "max": held, "last": held}
        highs = [row.max_value if row.max_value is not None else row.value for row in rows]
        return {"mean": sum(row.value for row in rows) / len(rows), "max": max(highs), "last": rows[-1].value}

    def _rain_timeline(
        self, entity_id: str, now_local: datetime, read_cache: query_mod.QueryReadCache,
    ) -> list[tuple[float, bool]]:
        start = (now_local - timedelta(hours=conditions.RAIN_LOOKBACK_HOURS)).timestamp()
        rows = list(query_mod.cleanup.iter_raw_rows(
            self.deps.data_dir, self.deps.index, entity_id, start, now_local.timestamp(), self.deps.tz,
            now=now_local, max_rows=query_mod.MAX_RAW_QUERY_POINTS,
            hot_rows_loader=read_cache.read_hot_rows,
        ))
        timeline = [(ts, value >= 0.5) for ts, value in rows]
        initial = query_mod._boundary_value(self.deps.data_dir, entity_id, start, self.deps.tz, read_cache, index=self.deps.index)  # noqa: SLF001
        if initial is not None:
            timeline.insert(0, (start, initial >= 0.5))
        elif timeline:
            # Die erste Zeile des Sensors überhaupt: davor gab es keinen Regen, den wir kennen.
            timeline.insert(0, (start, False))
        return timeline

    def _state_timeline(
        self, entity_id: str, now_local: datetime, read_cache: query_mod.QueryReadCache,
    ) -> list[tuple[float, str | None]]:
        """Wechsel einer Zustands-Entität im Rückblick der Regenauswertung als ``(Zeit, Text)``.

        Maßgeblich ist der Rohwert (englischer Schlüssel), nie die Übersetzung. „Nicht verfügbar“ und unbekannte
        Indizes ergeben None. Der erste Eintrag ist der Zustand am Anfang des Fensters, falls einer bekannt ist."""
        texts = {row["idx"]: row["text"] for row in self.deps.index.get_state_map(entity_id)}
        start = (now_local - timedelta(hours=conditions.RAIN_LOOKBACK_HOURS)).timestamp()
        rows = list(query_mod.cleanup.iter_raw_rows(
            self.deps.data_dir, self.deps.index, entity_id, start, now_local.timestamp(), self.deps.tz,
            now=now_local, max_rows=query_mod.MAX_RAW_QUERY_POINTS,
            hot_rows_loader=read_cache.read_hot_rows,
        ))
        timeline = [(ts, texts.get(int(round(value)))) for ts, value in rows]
        initial = query_mod._boundary_value(self.deps.data_dir, entity_id, start, self.deps.tz, read_cache, index=self.deps.index)  # noqa: SLF001
        if initial is not None:
            timeline.insert(0, (start, texts.get(int(round(initial)))))
        return timeline

    def compute_conditions(self, now_local: datetime | None = None) -> dict | None:
        """Wetterlage jetzt: Himmelsklasse, Wind, Regen und Temperatur; fehlt eine Rolle, fehlt ihr Teil (nie „unbekannt“)."""
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        read_cache = query_mod.QueryReadCache()
        index = self.deps.index
        night_lx, day_lx = config["daylight_night_lx"], config["daylight_day_lx"]

        def unit_of(entity_id: str) -> str:
            entity = index.get_entity(entity_id)
            return (entity["unit"] or "") if entity else ""

        sky = None
        # Quelle der Klasse: die Helligkeit, sonst die Strahlung.
        main_role = "illuminance"
        main = self._recent(config["illuminance"], now_local, read_cache)
        if main is None:
            main_role, main = "radiation", self._recent(config["radiation"], now_local, read_cache)
        dawn = self._recent(config["illuminance_dawn"], now_local, read_cache)
        if main is not None or dawn is not None:
            sky_value = main["mean"] if main is not None else None
            if main_role == "illuminance" and main is not None:
                cuts, unit = sky_cuts(config), "lx"
                if self._sun_relative(config):
                    elevation = self._recent(config["sun_elevation"], now_local, read_cache)
                    share = conditions.share_of_clear_pct(main["mean"], elevation["mean"], config["sun_scale_pct"] / 100.0) if elevation else None
                    if share is not None:
                        cuts, unit, sky_value = conditions.CLASS_CUTS_PCT, "%", share
                    elif elevation is not None:
                        cuts, unit, sky_value = conditions.CLASS_CUTS_PCT, "%", 0.0  # Sonne zu tief: kein Anteil, also trüb
            else:
                cuts, unit = conditions.CLASS_CUTS_WM2, unit_of(config["radiation"]) or "W/m²"
            if dawn is not None:
                kind = conditions.NIGHT if dawn["mean"] < night_lx else conditions.DUSK if dawn["mean"] < day_lx else None
            elif main is not None and unit == "lx":
                kind = conditions.NIGHT if main["mean"] < night_lx else conditions.DUSK if main["mean"] < day_lx else None
            else:
                kind = conditions.NIGHT if main is not None and main["mean"] < conditions.NIGHT_WM2 else None
            if kind is None:
                kind = conditions.sky_class(sky_value, cuts) if main is not None else conditions.DAY
            sky = {
                "class": kind, "value": sky_value, "unit": unit,
                "source": main_role if main else None, "dawn": dawn["mean"] if dawn else None,
            }

        wind = None
        recent = self._recent(config["wind"], now_local, read_cache)
        if recent is not None:
            kmh = conditions.to_kmh(recent["max"], unit_of(config["wind"]))
            if kmh is not None:
                wind = {"kmh": kmh, "bft": conditions.beaufort(kmh)}
                gust = self._recent(config["gust"], now_local, read_cache)
                gust_kmh = conditions.to_kmh(gust["max"], unit_of(config["gust"])) if gust is not None else None
                if gust_kmh is not None and gust_kmh > kmh:
                    wind["gust_kmh"] = gust_kmh
                direction = self._recent(config["wind_direction"], now_local, read_cache) if config["wind_direction"] else None
                if direction is not None and direction["last"] is not None and kmh >= 1:
                    wind["dir_deg"] = float(direction["last"]) % 360.0  # bei Flaute sagt die Richtung nichts

        rain = None
        if config["precip_dur"] and index.get_entity(config["precip_dur"]) is not None:
            rain = conditions.rain_state(self._rain_timeline(config["precip_dur"], now_local, read_cache), now_local.timestamp())
        # Wetterzustand: sagt, welche Art Niederschlag der Ein/Aus-Sensor meldet. Fehlt er oder nennt er keine Art
        # (cloudy, nicht verfügbar), fehlen die Felder, und die Anzeige fällt auf den neutralen Text zurück.
        state_entity = index.get_entity(config["weather_state"]) if config["weather_state"] else None
        if rain is not None and state_entity is not None and state_entity["aggregation_type"] == "state":
            if rain["raining"]:
                kind = conditions.kind_at(self._state_timeline(config["weather_state"], now_local, read_cache), now_local.timestamp())
                if kind:
                    rain["kind"] = kind
            elif rain["raining"] is False and rain["last"] is not None:
                last_kind = conditions.last_precip_kind(
                    self._state_timeline(config["weather_state"], now_local, read_cache), rain["last"],
                )
                if last_kind:
                    rain["last_kind"] = last_kind
        if config["precip_mm"] and index.get_entity(config["precip_mm"]) is not None:
            midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
            today = self.summarize(
                "counter", self._rows(config["precip_mm"], "counter", midnight, now_local, now_local, read_cache),
                config, unit=unit_of(config["precip_mm"]),
            )
            mm = {"mm_today": today["sum"] if today else None, "mm_unit": unit_of(config["precip_mm"])}
            rain = {**(rain or {"raining": None, "since": None, "last": None, "minutes": None}), **mm}

        temp = None
        recent = self._recent(config["temperature"], now_local, read_cache)
        entity = index.get_entity(config["temperature"]) if config["temperature"] else None
        if recent is not None and entity is not None:
            temp = {"value": recent["last"], "unit": entity["unit"] or "", "decimals": _decimals(entity, "temperature")}
            midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
            span = self.summarize("standard", self._rows(config["temperature"], "standard", midnight, now_local, now_local, read_cache), config)
            if span is not None:
                temp.update(min=span["min"], max=span["max"])

        # Beiwerk für die Zeile unter dem Wort: Sonnenstunden heute und Tagesbeginn laut Dämmerungssensor.
        if sky is not None and config["illuminance"] and index.get_entity(config["illuminance"]) is not None:
            midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
            lux_rows = self._reported_rows(config["illuminance"], midnight, now_local, now_local, read_cache)
            sun = self._summarize_sunshine(lux_rows, config, now_local.timestamp()) if lux_rows else None
            if sun is not None:
                sky["sun_hours"] = sun["hours"]
        light = None
        if config["illuminance_dawn"] and index.get_entity(config["illuminance_dawn"]) is not None:
            today = self._daylight_day(config["illuminance_dawn"], now_local.date(), config, now_local, read_cache)
            if today.get("from") is not None:
                light = {"from": today["from"], "to": None if today.get("ongoing") else today.get("to")}
            # Das Tagesende des laufenden Tages kennt der Sensor erst danach; gestern ist die beste Näherung.
            yesterday = self._daylight_day(
                config["illuminance_dawn"], now_local.date() - timedelta(days=1), config, now_local, read_cache,
            )
            if light is not None and yesterday.get("to") is not None and not yesterday.get("ongoing"):
                light["yesterday_to"] = yesterday["to"]

        if sky is None and wind is None and rain is None:
            return None
        return {
            "tz": str(self.deps.tz), "now": now_local.timestamp(), "sky": sky, "wind": wind, "rain": rain, "temp": temp,
            "light": light,
        }

    def compute_conditions_day(self, at: str, now_local: datetime | None = None, include_today: bool = False) -> dict | None:
        """Wetter eines vergangenen Tages als Zusammenfassung: häufigste Himmelsklasse und Sonnenstunden, stärkster
        Wind, Regenmenge und -dauer, Tiefst- und Höchstwert. Ein „Jetzt“ gibt es dort nicht (am Tagesende ist
        immer Nacht); fehlt eine Rolle oder haben ihre Werte keine Zeilen, fehlt ihr Teil. Mit ``include_today`` gilt
        auch der heutige Tag (bisher) als Tag statt als „jetzt“."""
        config = _load_config(self.deps.index)
        now_local = now_local or datetime.now(self.deps.tz)
        stichtag = parse_stichtag(at, now_local.date() + timedelta(days=1) if include_today else now_local.date())
        if stichtag is None:
            return None
        tz = self.deps.tz
        start = datetime(stichtag.year, stichtag.month, stichtag.day, tzinfo=tz)
        following = stichtag + timedelta(days=1)
        end = min(datetime(following.year, following.month, following.day, tzinfo=tz), now_local)
        if end <= start:
            return None
        read_cache = query_mod.QueryReadCache()
        index = self.deps.index
        night_lx, day_lx = config["daylight_night_lx"], config["daylight_day_lx"]

        def unit_of(entity_id: str) -> str:
            entity = index.get_entity(entity_id)
            return (entity["unit"] or "") if entity else ""

        def rows_of(entity_id: str, kind: str = "standard") -> list:
            if not entity_id or index.get_entity(entity_id) is None:
                return []
            return self._rows(entity_id, kind, start, end, now_local, read_cache)

        sky = None
        main_role = "illuminance" if config["illuminance"] else "radiation"
        main_rows = [row for row in rows_of(config[main_role]) if row.value is not None and row.reports != 0]
        if main_rows:
            lux = main_role == "illuminance"
            cuts = sky_cuts(config) if lux else conditions.CLASS_CUTS_WM2
            shares = None
            if lux and self._sun_relative(config):
                cuts = conditions.CLASS_CUTS_PCT
                shares = {row.bucket_start: row.value for row in self._to_relative(main_rows, config, now_local, read_cache)}
            dawn = {
                row.bucket_start: row.value for row in rows_of(config["illuminance_dawn"])
                if row.value is not None and row.reports != 0
            }
            counts: dict[str, int] = {}
            for row in main_rows:
                if dawn:
                    bright = dawn.get(row.bucket_start, -1.0) >= day_lx
                else:
                    bright = row.value >= (night_lx if lux else conditions.NIGHT_WM2)
                if bright:
                    value = row.value if shares is None else shares.get(row.bucket_start)
                    if value is None:
                        continue  # Sonnenhöhe dieser Stunde unbekannt: keine Klasse raten
                    kind = conditions.sky_class(value, cuts)
                    counts[kind] = counts.get(kind, 0) + 1
            order = (conditions.OVERCAST, conditions.CLOUDY, conditions.FAIR, conditions.SUNNY)
            dominant = max(counts, key=lambda kind: (counts[kind], order.index(kind))) if counts else None
            sun = self._summarize_sunshine(main_rows, config, None) if lux else None
            sky = {
                "class": dominant, "day_hours": sum(counts.values()),
                "sun_hours": sun["hours"] if sun else None,
            }

        wind = None
        wind_rows = [row for row in rows_of(config["wind"]) if row.value is not None]
        if wind_rows:
            peak = max(row.max_value if row.max_value is not None else row.value for row in rollup_mod.rows_for_extremes(wind_rows))
            kmh = conditions.to_kmh(peak, unit_of(config["wind"]))
            if kmh is not None:
                wind = {"kmh": kmh, "bft": conditions.beaufort(kmh)}

        rain = None
        if config["precip_mm"] and index.get_entity(config["precip_mm"]) is not None:
            total = self.summarize("counter", rows_of(config["precip_mm"], "counter"), config, unit=unit_of(config["precip_mm"]))
            if total is not None:
                rain = {"mm": total["sum"], "mm_unit": unit_of(config["precip_mm"]), "minutes": None}
        if config["precip_dur"] and index.get_entity(config["precip_dur"]) is not None:
            entity = index.get_entity(config["precip_dur"])
            wet = self.summarize(
                "switch", rows_of(config["precip_dur"], "switch"), config,
                held_off=bool(entity and entity["first_ts"] and entity["first_ts"] < start.timestamp()),
            )
            if wet is not None:
                rain = {**(rain or {"mm": None, "mm_unit": ""}), "minutes": wet["minutes"]}

        temp = None
        entity = index.get_entity(config["temperature"]) if config["temperature"] else None
        if entity is not None:
            summary = self.summarize("standard", rows_of(config["temperature"]), config)
            if summary is not None:
                temp = {
                    "min": summary["min"], "max": summary["max"], "unit": entity["unit"] or "",
                    "decimals": _decimals(entity, "temperature"),
                }

        pressure = None
        entity = index.get_entity(config["pressure"]) if config["pressure"] else None
        if entity is not None:
            press_rows = sorted(
                (row for row in rows_of(config["pressure"]) if row.value is not None), key=lambda row: row.bucket_start,
            )
            summary = self.summarize("standard", press_rows, config)
            if summary is not None:
                unit = entity["unit"] or ""
                # Tendenz über den Tag in hPa; „stabil“ innerhalb von ±1 hPa (andere Einheiten umgerechnet).
                # Eine fehlende Einheit gilt als hPa; eine andere, unbekannte (bar, mmHg …) gibt keine Tendenz statt einer geratenen.
                factor = {key.lower(): value for key, value in PRESSURE_UNIT_HPA.items()}.get(unit.strip().lower() or "hpa")
                trend = None
                if factor is not None:
                    change = (press_rows[-1].value - press_rows[0].value) * factor
                    trend = "steady" if abs(change) < PRESSURE_STEADY_HPA else ("rising" if change > 0 else "falling")
                pressure = {
                    "avg": summary["avg"], "min": summary["min"], "max": summary["max"], "unit": unit,
                    "decimals": _decimals(entity, "pressure"), "trend": trend,
                }

        humidity = None
        entity = index.get_entity(config["humidity"]) if config["humidity"] else None
        if entity is not None:
            summary = self.summarize("standard", rows_of(config["humidity"]), config)
            if summary is not None:
                humidity = {
                    "avg": summary["avg"], "min": summary["min"], "max": summary["max"], "unit": entity["unit"] or "",
                    "decimals": _decimals(entity, "humidity"),
                }

        # Spitzenhelligkeit: höchstes Stundenmittel, passend zur Kurve im Dialog.
        light = None
        if config["illuminance"] and index.get_entity(config["illuminance"]) is not None:
            lux_rows = [row for row in main_rows if main_role == "illuminance"]
            if lux_rows:
                top = max(lux_rows, key=lambda row: (row.value, -row.bucket_start))
                light = {"max": top.value, "max_ts": top.bucket_start, "unit": unit_of(config["illuminance"])}

        if sky is None and wind is None and rain is None and temp is None and pressure is None and humidity is None and light is None:
            return None
        return {
            "mode": "day", "date": stichtag.isoformat(), "tz": str(tz), "sky": sky, "wind": wind, "rain": rain, "temp": temp,
            "pressure": pressure, "humidity": humidity, "light": light,
        }

    # -- Seite -------------------------------------------------------------------------

    def _assignments(self, config: dict, values: list[str]) -> dict[str, str]:
        """Zuordnungen „Rolle:Entität“ aus dem Auswahl-Assistenten (ROADMAP 1.54): nur bekannte Rollen, die noch
        leer sind, mit einer archivierten Entität, jede Entität höchstens einmal. Alles andere fällt still weg."""
        known = {option["entity_id"] for option in self._entity_options()}
        picked: dict[str, str] = {}
        for value in values[:len(ROLE_KEYS)]:
            role, _sep, entity_id = value.partition(":")
            if role in ROLE_KEYS and not config.get(role) and role not in picked \
                    and entity_id in known and entity_id not in picked.values():
                picked[role] = entity_id
        return picked

    def _page_context(self, request: Request, assign: list[str] | None = None) -> dict:
        config = _load_config(self.deps.index)
        assignments = self._assignments(config, assign or [])
        return {
            "assign_query": urlencode([("assign", f"{role}:{entity_id}") for role, entity_id in assignments.items()]),
            "configured": _is_configured(config),
            "precip_modes": self.available_precip(),
            "has_heating": bool(self.heating_counters(config) or self.heating_skipped(config)),
            "has_windtiles": any(config[key] for key in ("wind", "gust", "radiation", "illuminance")),
            "has_windsun": any(config[key] for key in ("wind", "gust", "radiation", "illuminance", "illuminance_dawn")),
            "has_daylight": bool(config["illuminance_dawn"]),
            "has_dayimage": bool(config["illuminance"]),
            "has_pv": card_available("pvlight", config),
            "hidden_cards": config["hidden_cards"],
            "has_conditions": any(
                config[key] for key in ("illuminance", "illuminance_dawn", "radiation", "wind", "precip_dur", "precip_mm")
            ),
            "has_klima": any(extra["entity_id"] for extra in config["extra_temperatures"]),
            **calendar_bounds(self.deps.index.list_entities(), self.deps.tz),
            "enabled": _is_enabled(self.deps.index),
            "config": config,
            **self.deps.app_root_context(request),
        }

    def _entity_options(self) -> list[dict]:
        known = wetter_rooms.places(self.deps.data_dir)
        return [
            {
                "entity_id": row["entity_id"],
                "label": entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"]),
                "ha_name": row["friendly_name"] or row["entity_id"],
                "is_custom": bool(row["custom_name"]),
                "unit": row["unit"],
                "aggregation_type": row["aggregation_type"],
                "last_value": row["last_value"],
                "area": known.get(row["entity_id"], {}).get("area") or "",
                "floor": known.get(row["entity_id"], {}).get("floor") or "",
                "device_class": known.get(row["entity_id"], {}).get("device_class"),
            }
            for row in self.deps.index.list_entities()
        ]

    def router(self) -> APIRouter:
        router = APIRouter()
        deps = self.deps

        @router.get("/wetterdashboard", response_class=HTMLResponse)
        def wetterdashboard_page(request: Request, assign: list[str] = Query(default=[])) -> HTMLResponse:
            return deps.templates.TemplateResponse(request, "wetterdashboard.html", self._page_context(request, assign))

        @router.post("/wetterdashboard/enable")
        def wetterdashboard_enable() -> dict:
            deps.index.set_setting(SETTING_ENABLED, "1")
            return {"enabled": True}

        @router.post("/wetterdashboard/disable")
        def wetterdashboard_disable() -> dict:
            # Konfiguration bleibt erhalten, Deaktivieren blendet nur aus.
            deps.index.set_setting(SETTING_ENABLED, "0")
            return {"enabled": False}

        @router.get("/wetterdashboard/setup", response_class=HTMLResponse)
        def wetterdashboard_setup_form(request: Request, assign: list[str] = Query(default=[])) -> HTMLResponse:
            config = _load_config(deps.index)
            prefill = self._assignments(config, assign)
            warnings = {key: _role_warning(deps.index, key, config[key]) for key in ROLE_KEYS}
            return deps.templates.TemplateResponse(
                request, "_wetter_setup.html",
                {
                    "config": config, "entity_options": self._entity_options(), "prefill": prefill,
                    "light_defaults": {
                        "values": {
                            "wt-sun-share": int(conditions.DEFAULT_SUN_SHARE_PCT), "wt-sun-scale": 100,
                            "wt-sun-lx": int(DEFAULT_SUN_THRESHOLD_LX), "wt-night-lx": int(DEFAULT_DAYLIGHT_NIGHT_LX),
                            "wt-day-lx": int(DEFAULT_DAYLIGHT_DAY_LX),
                            "wt-sky-cloudy": "", "wt-sky-fair": "", "wt-sky-sunny": "",
                        },
                        # Grau hinterlegte Vorschläge der Himmelsklassen: folgen der Sonnen-Schwelle, hier der Standard.
                        "placeholders": dict(zip(
                            ("wt-sky-cloudy", "wt-sky-fair", "wt-sky-sunny"),
                            (int(cut) for cut in conditions.lx_cuts(DEFAULT_SUN_THRESHOLD_LX)),
                        )),
                    },
                    "roles": [(key, label, types) for key, label, types in ROLES],
                    "role_types": {key: list(types) for key, _label, types in ROLES},
                    "role_units": ROLE_UNITS,
                    "role_help": {key: tr(text) for key, text in ROLE_HELP.items()},
                    "card_groups": [
                        (tr(tab), [(key, tr(labels[key])) for key in keys])
                        for tab, keys in CARD_GROUPS
                        for labels in [{key: label for key, label, _needs in CARD_OPTIONS}]
                    ],
                    "card_needs": {key: list(needs) for key, _label, needs in CARD_OPTIONS},
                    "card_parents": CARD_PARENTS,
                    "block_options": [("kenntage", tr("Kenntage"))] + [
                        (key, tr("Sonnenscheindauer") if key == "illuminance" else tr(ROLE_LABELS[key]))
                        for key in BLOCK_KEYS if key != "kenntage"
                    ],
                    "counter_options": [o for o in self._entity_options() if o["aggregation_type"] == "counter"],
                    "max_heating": MAX_HEATING_COUNTERS,
                    "warnings": warnings, "max_extra": MAX_EXTRA_TEMPERATURES,
                    **deps.app_root_context(request),
                },
            )

        @router.get("/wetterdashboard/setup/vorschlaege")
        def wetterdashboard_setup_suggestions() -> dict:
            """Rollenvorschläge für die Einrichtung (nichts wird gespeichert)."""
            catalog = selection_catalog.load(deps.data_dir)
            labels = {
                row["entity_id"]: entity_display_name(row["entity_id"], row["friendly_name"], row["custom_name"])
                for row in deps.index.list_entities()
            }
            archived = [dict(row) for row in deps.index.list_entities()]
            for row in archived:
                if row["aggregation_type"] == "state":  # Rohtexte der Zustände, für den Vorschlag „Wetterzustand“
                    row["state_texts"] = [item["text"] for item in deps.index.get_state_map(row["entity_id"])]
            return wetter_autofill.suggest(archived, labels, catalog["entities"] if catalog else None)

        @router.post("/wetterdashboard/setup", response_class=HTMLResponse)
        def wetterdashboard_setup_save(
            request: Request,
            temperature: str = Form(""),
            precip_mm: str = Form(""),
            precip_dur: str = Form(""),
            weather_state: str = Form(""),
            humidity: str = Form(""),
            pressure: str = Form(""),
            wind: str = Form(""),
            gust: str = Form(""),
            radiation: str = Form(""),
            illuminance: str = Form(""),
            illuminance_dawn: str = Form(""),
            pv_power: str = Form(""),
            heating_flow: str = Form(""),
            wind_direction: str = Form(""),
            sun_elevation: str = Form(""),
            extra_entity_id: list[str] = Form([]),
            extra_name: list[str] = Form([]),
            extra_room: list[str] = Form([]),
            extra_tile: list[str] = Form([]),
            blocks_submitted: str = Form(""),
            show_block: list[str] = Form([]),
            cards_submitted: str = Form(""),
            show_card: list[str] = Form([]),
            heating_entity_id: list[str] = Form([]),
            heating_name: list[str] = Form([]),
            heating_mode: list[str] = Form([]),
            heating_room: str = Form(""),
            heating_limit: str = Form(""),
            rain_day_mm: str = Form(""),
            rain_day_minutes: str = Form(""),
            sun_threshold_lx: str = Form(""),
            sun_relative: str = Form(""),
            sun_share_pct: str = Form(""),
            sun_scale_pct: str = Form(""),
            daylight_night_lx: str = Form(""),
            daylight_day_lx: str = Form(""),
            sky_cloudy_lx: str = Form(""),
            sky_fair_lx: str = Form(""),
            sky_sunny_lx: str = Form(""),
            lage_layout: str = Form(""),
            tile_style: str = Form(""),
            col_highlight: str = Form(""),
            klima_tiles: str = Form(""),
            klima_size: str = Form(""),
            floors_start: str = Form(""),
            floor_order: list[str] = Form([]),
            room_order: list[str] = Form([]),
            room_color_name: list[str] = Form([]),
            room_color_value: list[str] = Form([]),
        ) -> HTMLResponse:
            submitted = {
                "temperature": temperature, "precip_mm": precip_mm, "precip_dur": precip_dur, "weather_state": weather_state,
                "humidity": humidity, "pressure": pressure, "wind": wind, "gust": gust, "radiation": radiation,
                "illuminance": illuminance, "illuminance_dawn": illuminance_dawn, "pv_power": pv_power, "heating_flow": heating_flow, "wind_direction": wind_direction, "sun_elevation": sun_elevation,
            }
            config = _empty_config()
            for key, value in submitted.items():
                entity_id = value.strip()
                if entity_id:
                    entity = deps.index.get_entity(entity_id)
                    if entity is None:
                        raise HTTPException(status_code=400, detail=tr("Unbekannte Entität: {entity_id}", entity_id=entity_id))
                    if entity["aggregation_type"] not in ROLE_TYPES[key]:
                        raise HTTPException(
                            status_code=400,
                            detail=tr("{entity_id}: Typ „{type}“ passt nicht zur Rolle „{role}“.",
                                      entity_id=entity_id, type=entity["aggregation_type"], role=tr(ROLE_LABELS[key])),
                        )
                config[key] = entity_id
            extras = []
            for position, entity_id in enumerate(extra_entity_id):
                entity_id = entity_id.strip()
                if not entity_id:
                    continue
                entity = deps.index.get_entity(entity_id)
                if entity is None or entity["aggregation_type"] != "standard":
                    raise HTTPException(status_code=400, detail=tr("Unbekannte Entität: {entity_id}", entity_id=entity_id))
                name = extra_name[position].strip() if position < len(extra_name) else ""
                room = extra_room[position].strip() if position < len(extra_room) else ""
                tile = extra_tile[position] != "0" if position < len(extra_tile) else True
                extras.append(wetter_rooms.entry(entity_id, name[:60], room, tile))
            config["extra_temperatures"] = extras[:MAX_EXTRA_TEMPERATURES]
            # Ohne das Marker-Feld (ältere Aufrufer) bleibt die bisherige Auswahl erhalten.
            if blocks_submitted:
                config["hidden_blocks"] = [key for key in BLOCK_KEYS if key not in show_block]
            else:
                config["hidden_blocks"] = _load_config(deps.index)["hidden_blocks"]
            # Karten, die nach den gesendeten Rollen nichts zeigen könnten, bieten die Einrichtung nicht an; ihre
            # frühere Wahl bleibt erhalten, bis eine Rolle sie wieder aktiviert.
            previous_cards = _load_config(deps.index)["hidden_cards"]
            heating_rows = [entity_id.strip() for entity_id in heating_entity_id if entity_id.strip()]
            probe = {**config, "heating": heating_rows}
            if cards_submitted:
                config["hidden_cards"] = [
                    key for key in CARD_KEYS
                    if (key not in show_card if card_available(key, probe) else key in previous_cards)
                ]
            else:
                config["hidden_cards"] = previous_cards
            config["cards_detail"] = True  # die Blöcke der Reiter sind einzeln wählbar (siehe CARD_SPLIT_CHILDREN)
            config["cards_split"] = True  # die Karten „Wetterlage“ und „Zeiträume im Vergleich“ sind getrennt (siehe _load_config)
            # Ohne Angabe (ältere Aufrufer) bleibt die bisherige Darstellung.
            layout = lage_layout.strip()
            if layout and layout not in LAGE_LAYOUTS:
                raise HTTPException(status_code=400, detail=tr("Ungültige Darstellung: {value}", value=layout))
            config["lage_layout"] = layout or _load_config(deps.index)["lage_layout"]
            style = tile_style.strip()
            if style and style not in TILE_STYLES:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Kachelstil: {value}", value=style))
            config["tile_style"] = style or _load_config(deps.index)["tile_style"]
            highlight = col_highlight.strip()
            if highlight and highlight not in COL_HIGHLIGHT_MODES:
                raise HTTPException(status_code=400, detail=tr("Ungültige Spaltenhervorhebung: {value}", value=highlight))
            config["col_highlight"] = highlight or _load_config(deps.index)["col_highlight"]
            klima = klima_tiles.strip()
            if klima and klima not in KLIMA_TILES:
                raise HTTPException(status_code=400, detail=tr("Ungültige Darstellung: {value}", value=klima))
            config["klima_tiles"] = klima or _load_config(deps.index)["klima_tiles"]
            size = klima_size.strip()
            if size and size not in KLIMA_SIZES:
                raise HTTPException(status_code=400, detail=tr("Ungültige Kachelgröße: {value}", value=size))
            config["klima_size"] = size or _load_config(deps.index)["klima_size"]
            start = floors_start.strip()
            if start and start not in FLOORS_START:
                raise HTTPException(status_code=400, detail=tr("Ungültige Vorgabe: {value}", value=start))
            config["floors_start"] = start or _load_config(deps.index)["floors_start"]
            config["floor_order"] = _clean_order(floor_order)
            config["room_order"] = _clean_order(room_order)
            config["room_colors"] = _clean_room_colors(dict(zip(room_color_name, room_color_value)))
            heating = []
            for position, entity_id in enumerate(heating_entity_id):
                entity_id = entity_id.strip()
                if not entity_id:
                    continue
                entity = deps.index.get_entity(entity_id)
                if entity is None or entity["aggregation_type"] != "counter":
                    raise HTTPException(
                        status_code=400,
                        detail=tr("{entity_id}: Heizenergie braucht einen Zähler.", entity_id=entity_id),
                    )
                name = heating_name[position].strip() if position < len(heating_name) else ""
                mode = heating_mode[position].strip() if position < len(heating_mode) else ""
                heating.append({"entity_id": entity_id, "name": name[:60]} | ({"mode": "manual"} if mode == "manual" else {}))
            config["heating"] = heating[:MAX_HEATING_COUNTERS]
            for key, raw, default, low, high in (
                ("heating_room", heating_room, DEFAULT_HEATING_ROOM, 15.0, 25.0),
                ("heating_limit", heating_limit, DEFAULT_HEATING_LIMIT, 5.0, 22.0),
            ):
                try:
                    number = float(raw.replace(",", ".")) if raw.strip() else default
                except ValueError:
                    raise HTTPException(status_code=400, detail=tr("Ungültige Zahl: {value}", value=raw)) from None
                if not low <= number <= high:
                    raise HTTPException(
                        status_code=400,
                        detail=tr("Wert außerhalb von {low} bis {high}: {value}", low=f"{low:g}", high=f"{high:g}", value=raw),
                    )
                config[key] = number
            for key, raw, default in (
                ("rain_day_mm", rain_day_mm, DEFAULT_RAIN_DAY_MM),
                ("rain_day_minutes", rain_day_minutes, DEFAULT_RAIN_DAY_MINUTES),
            ):
                try:
                    value = float(raw.replace(",", ".")) if raw.strip() else default
                except ValueError:
                    raise HTTPException(status_code=400, detail=tr("Ungültige Zahl: {value}", value=raw)) from None
                # Endlich und begrenzt: „inf“ oder 1e9 machte jeden Tag trocken bzw. die Auswertung unbrauchbar (Code-Review D-N9).
                config[key] = value if 0 < value <= RAIN_DAY_MAX and math.isfinite(value) else default
            try:
                threshold = float(sun_threshold_lx.replace(",", ".").replace(" ", "")) if sun_threshold_lx.strip() else DEFAULT_SUN_THRESHOLD_LX
            except ValueError:
                raise HTTPException(status_code=400, detail=tr("Ungültige Zahl: {value}", value=sun_threshold_lx)) from None
            low, high = SUN_THRESHOLD_RANGE_LX
            if not low <= threshold <= high:
                raise HTTPException(
                    status_code=400,
                    detail=tr("Wert außerhalb von {low} bis {high}: {value}", low=f"{low:g}", high=f"{high:g}", value=sun_threshold_lx),
                )
            config["sun_threshold_lx"] = threshold
            config["sun_relative"] = bool(sun_relative.strip())
            config["sun_share_pct"] = _parse_bounded(sun_share_pct, conditions.DEFAULT_SUN_SHARE_PCT, SUN_SHARE_RANGE_PCT)
            config["sun_scale_pct"] = _parse_bounded(sun_scale_pct, 100.0, SUN_SCALE_RANGE_PCT)
            night = _parse_bounded(daylight_night_lx, DEFAULT_DAYLIGHT_NIGHT_LX, DAYLIGHT_NIGHT_RANGE_LX)
            day = _parse_bounded(daylight_day_lx, DEFAULT_DAYLIGHT_DAY_LX, DAYLIGHT_DAY_RANGE_LX)
            if night >= day:
                raise HTTPException(
                    status_code=400,
                    detail=tr("Die Nacht-Schwelle muss unter der Tag-Schwelle liegen."),
                )
            config["daylight_night_lx"], config["daylight_day_lx"] = night, day
            own = [sky_cloudy_lx, sky_fair_lx, sky_sunny_lx]
            if any(raw.strip() for raw in own):
                automatic = conditions.lx_cuts(threshold)
                # Ein leeres Feld nimmt den automatischen Wert, in den erlaubten Bereich gezogen: Bei einer niedrigen oder hohen
                # Sonnenschwelle läge er sonst außerhalb, und die Ablehnung nennte einen leeren Wert.
                bounds = SUN_THRESHOLD_RANGE_LX
                cuts = [_parse_bounded(raw, min(max(automatic[i], bounds[0]), bounds[1]), bounds) for i, raw in enumerate(own)]
                if not cuts[0] < cuts[1] < cuts[2]:
                    raise HTTPException(status_code=400, detail=tr("Die Grenzen der Himmelsklassen müssen von unten nach oben ansteigen."))
                config["sky_cuts_lx"] = cuts
            else:
                config["sky_cuts_lx"] = []
            _save_config(deps.index, config)
            context = self._page_context(request)
            return deps.templates.TemplateResponse(request, "_wetter_view.html", context)

        @router.post("/wetterdashboard/table")
        def wetterdashboard_table(body: TableRequest) -> dict:
            if not _is_configured(_load_config(deps.index)):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            return self.compute_table(body)

        def _require_configured() -> None:
            if not _is_configured(_load_config(deps.index)):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))

        @router.get("/wetterdashboard/niederschlag")
        def wetterdashboard_precip(mode: str = "mm", past_years: int = analysis.SHOWN_PAST_YEARS) -> dict:
            _require_configured()
            if not 0 <= past_years <= 100:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            result = self.compute_precip(mode, past_years=past_years)
            if result is None:
                raise HTTPException(status_code=404, detail=tr("Kein Niederschlag zugeordnet."))
            return result

        @router.get("/wetterdashboard/niederschlag-stunden")
        def wetterdashboard_precip_hours(mode: str = "mm", date: str = "") -> dict:
            _require_configured()
            day = None
            if date:
                today = datetime.now(self.deps.tz).date()
                try:
                    day = datetime.strptime(date, "%Y-%m-%d").date()
                except ValueError:
                    raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum.")) from None
                if day > today:
                    raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            result = self.compute_precip_hours(mode, start=day, end=day)
            if result is None:
                raise HTTPException(status_code=404, detail=tr("Kein Niederschlag zugeordnet."))
            return result

        @router.get("/wetterdashboard/monatsvergleich")
        def wetterdashboard_monthly(metric: str = "temperature", mode: str = "mm") -> dict:
            _require_configured()
            if metric not in ("temperature", "precip", "sun"):
                raise HTTPException(status_code=400, detail=tr("Ungültige Kennzahl."))
            result = self.compute_monthly(metric, mode)
            if result is None:
                # Der Text nannte immer den Niederschlag, auch bei Temperatur und Sonne (Code-Review D-N12).
                raise HTTPException(
                    status_code=404, detail=tr("Kein Niederschlag zugeordnet.") if metric == "precip" else tr("Noch nicht eingerichtet"),
                )
            return result

        @router.get("/wetterdashboard/heizen")
        def wetterdashboard_heating() -> dict:
            _require_configured()
            result = self.compute_heating()
            if result is None:
                raise HTTPException(status_code=404, detail=tr("Keine Heizzähler zugeordnet."))
            return result

        @router.get("/wetterdashboard/matrix")
        def wetterdashboard_matrix(metric: str = "avg", mode: str = "mm") -> dict:
            _require_configured()
            if metric not in ("avg", "max", "min", "precip", "sun"):
                raise HTTPException(status_code=400, detail=tr("Ungültige Kennzahl."))
            result = self.compute_matrix(metric, mode)
            if result is None:
                raise HTTPException(
                    status_code=404, detail=tr("Kein Niederschlag zugeordnet.") if metric == "precip" else tr("Noch nicht eingerichtet"),
                )
            return result

        @router.get("/wetterdashboard/temperaturen")
        def wetterdashboard_temperatures(days: int = 30, start: str = "", end: str = "") -> dict:
            _require_configured()
            first = last = None
            if start:
                today = datetime.now(self.deps.tz).date()
                try:
                    first = date.fromisoformat(start)
                    last = date.fromisoformat(end) if end else today
                except ValueError:
                    raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum.")) from None
                if last > today or first > last or (last - first).days + 1 > MAX_TEMPERATURE_SPAN_DAYS:
                    raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            elif days not in TEMPERATURE_DAYS:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            result = self.compute_temperatures(days, start=first, end=last)
            if result is None:
                raise HTTPException(status_code=404, detail=tr("Noch nicht eingerichtet"))
            return result

        @router.get("/wetterdashboard/tagesverlauf")
        def wetterdashboard_daily_course(
            metric: str = "temperature", days: int = 7, start: str = "", end: str = "", compare: str = "previous",
            mode: str = "mm",
        ) -> dict:
            _require_configured()
            if metric not in DAILY_COURSE_METRICS or compare not in DAILY_COURSE_COMPARES:
                raise HTTPException(status_code=400, detail=tr("Ungültige Kennzahl."))
            first = last = None
            if start:
                today = datetime.now(self.deps.tz).date()
                try:
                    first = date.fromisoformat(start)
                    last = date.fromisoformat(end) if end else today
                except ValueError:
                    raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum.")) from None
                if last > today or first > last or (last - first).days + 1 > MAX_TEMPERATURE_SPAN_DAYS:
                    raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            elif days not in TEMPERATURE_DAYS:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            result = self.compute_daily_course(metric, days, start=first, end=last, compare=compare, precip_mode=mode if mode in ("mm", "dur") else "mm")
            if result is None:
                raise HTTPException(status_code=404, detail=tr("Kein Niederschlag zugeordnet.") if metric == "precip" else tr("Noch nicht eingerichtet"))
            return result

        @router.get("/wetterdashboard/langzeit")
        def wetterdashboard_longterm(years: int = 0, from_year: int = Query(0, alias="from"), to_year: int = Query(0, alias="to")) -> dict:
            _require_configured()
            if not valid_year_span(from_year, to_year):
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            result = self.compute_longterm(years=max(0, min(years, 100)), from_year=from_year, to_year=to_year)
            if result is None:
                raise HTTPException(status_code=404, detail=tr("Noch nicht eingerichtet"))
            return result

        @router.get("/wetterdashboard/tageslicht")
        def wetterdashboard_daylight(date: str | None = None, days: int = DAYLIGHT_COMPARE_DAYS) -> dict:
            _require_configured()
            if days not in DAYLIGHT_COMPARE_OPTIONS:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            data = self.compute_daylight(date, days=days)
            if data is None:
                raise HTTPException(status_code=409, detail=tr("Keine Entität für „Helligkeit Dämmerung“ zugeordnet."))
            return data

        @router.get("/wetterdashboard/sonnenstunden")
        def wetterdashboard_sunhours(date: str | None = None) -> dict:
            _require_configured()
            data = self.compute_sunhours(date)
            if data is None:
                raise HTTPException(status_code=409, detail=tr("Keine Entität für „Helligkeit“ zugeordnet."))
            return data

        @router.get("/wetterdashboard/tagesbild")
        def wetterdashboard_dayimage() -> dict:
            _require_configured()
            data = self.compute_dayimage()
            if data is None:
                raise HTTPException(status_code=409, detail=tr("Keine Helligkeitswerte für das Tagesbild vorhanden."))
            return data

        @router.get("/wetterdashboard/tagesbild/tag")
        def wetterdashboard_dayimage_day(date: str) -> dict:
            _require_configured()
            data = self.compute_dayimage_detail(date)
            if data is None:
                raise HTTPException(status_code=409, detail=tr("Keine Helligkeitswerte für das Tagesbild vorhanden."))
            return data

        @router.get("/wetterdashboard/tageslaenge")
        def wetterdashboard_daylength(past_years: int = DAYLENGTH_PAST_YEARS) -> dict:
            _require_configured()
            if not 0 <= past_years <= 100:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            data = self.compute_daylength(past_years=past_years)
            if data is None:
                raise HTTPException(status_code=409, detail=tr("Noch keine Tageslänge aus dem Dämmerungssensor vorhanden."))
            return data

        @router.get("/wetterdashboard/pv")
        def wetterdashboard_pv(days: int = PV_DAYS, start: str = "", end: str = "") -> dict:
            _require_configured()
            first = last = None
            if start:
                today = datetime.now(self.deps.tz).date()
                try:
                    first = date.fromisoformat(start)
                    last = date.fromisoformat(end) if end else today
                except ValueError:
                    raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum.")) from None
                if last > today or first > last or (last - first).days + 1 > PV_MAX_SPAN_DAYS:
                    raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            elif days not in PV_DAY_OPTIONS:
                raise HTTPException(status_code=400, detail=tr("Ungültiger Zeitraum."))
            data = self.compute_pv(days=days, start=first, end=last)
            if data is None:
                raise HTTPException(status_code=409, detail=tr("Noch keine PV-Leistung mit Helligkeit zum Vergleichen vorhanden."))
            return data

        @router.get("/wetterdashboard/wetterlage")
        def wetterdashboard_conditions(date: str | None = None) -> dict:
            _require_configured()
            stichtag = parse_stichtag(date, datetime.now(deps.tz).date())
            data = self.compute_conditions_day(date) if stichtag else self.compute_conditions()
            return data or {"sky": None, "wind": None, "rain": None, "temp": None}

        @router.get("/wetterdashboard/tiles")
        def wetterdashboard_tiles(date: str | None = None) -> dict:
            if not _is_configured(_load_config(deps.index)):
                raise HTTPException(status_code=409, detail=tr("Noch nicht eingerichtet"))
            stichtag = parse_stichtag(date, datetime.now(deps.tz).date())
            return {"tz": str(deps.tz), "at": stichtag.isoformat() if stichtag else None, "tiles": self.compute_tiles(at=date, overview=True)}

        return router
