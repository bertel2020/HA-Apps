"""Demo-Daten-Generator — Simulationskern.

Erzeugt eine realistische, in sich konsistente Haushalts-Historie
(Innen-/Außentemperatur, Luftfeuchte, Wind, Regensensor, Gesamtwirkleistung,
einzelne Verbraucher inkl. Wallbox, PV, Balkonkraftwerk mit Speicher,
Strom-/Wasserzähler, Präsenz) direkt im Zeitarchiv-Speicherformat — über
denselben Import-Kern, den auch der CSV-/Symcon-Import der App selbst
verwendet (app/storage/symcon_import.py), nicht über eigene Datei-Formate.

Lebt bewusst in app/, nicht (mehr) in scripts/: run_generation() wird sowohl
von der CLI (scripts/generate_demo_data.py, ein dünner argparse-Wrapper um
diese Funktion) als auch von der App selbst gebraucht (Housekeeping →
Demo-Daten im Demo-Modus, siehe DEMO_MODUS_PLAN.md im
Projekt-Wurzelverzeichnis) — scripts/ importiert regulär aus app/, nie
umgekehrt, ein Import in die andere Richtung wäre der falsche Weg gewesen.
"""

from __future__ import annotations

import contextvars
import math
import random
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
import bisect
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from .i18n import LANGUAGES, SOURCE_LANGUAGE, N_, translate
from .storage import hotbuffer, reconcile
from .storage.entity_removal import delete_all_values, delete_entity
from .storage.index import STATE_UNAVAILABLE_INDEX, Index
from .storage.paths import entity_dir, storage_area_dir
from .storage.symcon_import import import_rows

CONTINUOUS_STEP_MINUTES = 5
COUNTER_STEP_MINUTES = 30
PRESENCE_STEP_MINUTES = 15
# Wie viele Kontinuierlich-Schritte zwischen zwei Zählerstands-Zeilen liegen
# — Zähler werden aus derselben Simulation abgeleitet statt neu gewürfelt,
# nur seltener aufgezeichnet als die Leistungswerte selbst.
COUNTER_EVERY_N = COUNTER_STEP_MINUTES // CONTINUOUS_STEP_MINUTES

Row = tuple[float, float]


@dataclass
class DemoEntity:
    entity_id: str
    friendly_name: str
    domain: str
    state_class: str | None
    unit: str | None
    # Zustands-Entität (Typ "state", ROADMAP 1.29): (Rohwert, Anzeigename) je
    # Zustand, in der Reihenfolge der Indizes. Die Zeilen tragen dann den
    # Index als Wert, STATE_UNAVAILABLE_INDEX für einen Ausfall.
    states: tuple[tuple[str, str], ...] | None = None


#: Entitäten, die für das Wetterdashboard dazukamen (am Ende von DEMO_ENTITIES). Eine ältere Demo
#: hat sie nicht, und ein --append kann ihre Historie nicht nachträglich erzeugen.
WETTER_ENTITY_IDS = (
    "sensor.demo_luftdruck", "sensor.demo_boe", "sensor.demo_strahlung", "sensor.demo_niederschlag",
    "sensor.demo_aussentemperatur_nord", "sensor.demo_waermepumpe_energie", "sensor.demo_heizstab_energie",
    "sensor.demo_konvektoren_energie", "sensor.demo_helligkeit_sued", "sensor.demo_helligkeit_daemmerung",
    "sensor.demo_windrichtung", "sensor.demo_sonnenhoehe", "sensor.demo_heizung_vorlauftemperatur",
)
#: Der Wetterzustand ist eine Zustands-Entität und steht bei den übrigen (nicht am Ende von DEMO_ENTITIES). Er wird aus den
#: Wetter-Reihen abgeleitet und hat eigene Zufallszahlen, damit die Folge der übrigen Reihen unverändert bleibt.
WETTERZUSTAND_ENTITY_ID = "weather.demo_wetterzustand"

#: Historie der Wetter-Reihen in Monaten (5 Jahre). Die Auswertungen über mehrere Jahre (Monatstabelle, Jahresmatrix,
#: Kenntage, Rekorde, Heizen über mehrere Winter) brauchen mehr als die Sechs Monate des CLI-Standards.
WEATHER_HISTORY_MONTHS = 60

#: Reihen, die das Wetterdashboard liest und die deshalb die lange Historie bekommen: Entität -> Schlüssel in
#: ``simulate_household()``. Alles andere der Demo behält den Zeitraum aus ``months``.
WEATHER_HISTORY_KEYS = {
    "sensor.demo_aussentemperatur": "outdoor_temp", "sensor.demo_luftfeuchte": "humidity", "sensor.demo_wind": "wind",
    "sensor.demo_pv_leistung": "pv_power", "binary_sensor.demo_regensensor": "regensensor",
    "sensor.demo_luftdruck": "luftdruck", "sensor.demo_boe": "boe", "sensor.demo_strahlung": "strahlung",
    "sensor.demo_niederschlag": "niederschlag", "sensor.demo_aussentemperatur_nord": "outdoor_temp_nord",
    "sensor.demo_waermepumpe_energie": "waermepumpe_energie", "sensor.demo_heizstab_energie": "heizstab_energie",
    "sensor.demo_konvektoren_energie": "konvektoren_energie", "sensor.demo_helligkeit_sued": "helligkeit_sued",
    "sensor.demo_helligkeit_daemmerung": "helligkeit_daemmerung", "sensor.demo_windrichtung": "windrichtung",
    "sensor.demo_sonnenhoehe": "sonnenhoehe", "sensor.demo_heizung_vorlauftemperatur": "heizung_vorlauf",
}
#: Räume für „Temperatur & Klima“ im Wetterdashboard (ROADMAP 1.51): je Raum ein Temperatur- und ein Feuchtesensor, zusätzlich zum
#: Wohnzimmer. Schlüssel -> deutsche Raumnamen für die Anzeigenamen. Die Entitäten stehen am Ende von DEMO_ENTITIES.
ROOM_NAMES = {"schlafzimmer": "Schlafzimmer", "kueche": "Küche", "bad": "Bad", "keller": "Keller"}
ROOM_ENTITY_IDS = tuple(
    f"sensor.demo_{room}_{kind}" for room in ROOM_NAMES for kind in ("temperatur", "luftfeuchte")
)
#: Entität -> Schlüssel in ``simulate_rooms()``.
ROOM_SERIES_KEYS = {
    f"sensor.demo_{room}_{kind}": f"{room}_{'temp' if kind == 'temperatur' else 'feuchte'}"
    for room in ROOM_NAMES for kind in ("temperatur", "luftfeuchte")
}
#: Historie der Raum-Sensoren in Monaten, wenn sie in einer bestehenden Demo fehlen: ``--append`` trägt sie so weit zurück
#: nach (mindestens drei Jahre; die Auswertungen über mehrere Jahre brauchen mehr als die Zeit seit dem letzten Lauf).
#: Bei voller Erzeugung gilt wie für die übrigen Wetter-Reihen ``weather_months``.
ROOM_HISTORY_MONTHS = 36

#: Zähler, die an der Nahtstelle zwischen langer Vorgeschichte und normalem Zeitraum nahtlos weiterlaufen müssen.
_WEATHER_SEAM_COUNTERS = ("niederschlag", "waermepumpe_energie", "heizstab_energie", "konvektoren_energie")


# Zustände der Demo-Zustands-Entitäten. Rohwerte wie Home Assistant sie
# liefern würde (englisch), Anzeigenamen deutsch als Übersetzung — so zeigt
# die Demo beides, Text und Rohwert im Tooltip.
SAUGROBOTER_STATES = (
    ("docked", "Angedockt"), ("cleaning", "Saugen"), ("mopping", "Wischen"),
    ("returning", "Rückkehr zur Station"), ("paused", "Pausiert"), ("error", "Fehler"),
)
WASCHPROGRAMM_STATES = (
    ("off", "Aus"), ("cotton_60", "Baumwolle 60"), ("eco_40_60", "Eco 40-60"),
    ("easy_care", "Pflegeleicht"), ("quick_30", "Kurz 30"), ("finished", "Fertig"),
)
HEIZUNG_BETRIEB_STATES = (("off", "Aus"), ("idle", "Leerlauf"), ("heating", "Heizen"))
# Wetterzustand wie eine Wetter-Entität von Home Assistant ihn meldet (Schlüssel der Standardliste, englisch).
# Die Reihenfolge legt die Indizes fest; gen_wetterzustand() liest sie über WETTERZUSTAND_INDEX.
WETTERZUSTAND_STATES = (
    ("clear-night", "Klare Nacht"), ("cloudy", "Bewölkt"), ("fog", "Nebel"), ("hail", "Hagel"),
    ("lightning-rainy", "Gewitter mit Regen"), ("partlycloudy", "Teils bewölkt"), ("pouring", "Starkregen"),
    ("rainy", "Regen"), ("snowy", "Schnee"), ("snowy-rainy", "Schneeregen"), ("sunny", "Sonnig"),
)
WETTERZUSTAND_INDEX = {raw: position for position, (raw, _label) in enumerate(WETTERZUSTAND_STATES)}


DEMO_ENTITIES = [
    DemoEntity("sensor.demo_wohnzimmer_temperatur", "Demo Wohnzimmer Temperatur",
               "sensor", "measurement", "°C"),
    DemoEntity("sensor.demo_aussentemperatur", "Demo Außentemperatur",
               "sensor", "measurement", "°C"),
    DemoEntity("sensor.demo_luftfeuchte", "Demo Luftfeuchte Außen",
               "sensor", "measurement", "%"),
    DemoEntity("sensor.demo_wohnzimmer_luftfeuchte", "Demo Wohnzimmer Luftfeuchte",
               "sensor", "measurement", "%"),
    DemoEntity("sensor.demo_wind", "Demo Wind",
               "sensor", "measurement", "km/h"),
    DemoEntity("sensor.demo_gesamtwirkleistung", "Demo Gesamtwirkleistung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_heizung", "Demo Heizung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_waschmaschine", "Demo Waschmaschine",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_waschmaschine_energie", "Demo Waschmaschine Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("binary_sensor.demo_waschmaschine_an", "Demo Waschmaschine An",
               "binary_sensor", None, None),
    DemoEntity("sensor.demo_spuelmaschine", "Demo Spülmaschine",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_spuelmaschine_energie", "Demo Spülmaschine Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("binary_sensor.demo_spuelmaschine_an", "Demo Spülmaschine An",
               "binary_sensor", None, None),
    DemoEntity("sensor.demo_trockner", "Demo Trockner",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_trockner_energie", "Demo Trockner Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("binary_sensor.demo_trockner_an", "Demo Trockner An",
               "binary_sensor", None, None),
    DemoEntity("sensor.demo_wallbox_leistung", "Demo Wallbox Leistung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_wallbox_energie", "Demo Wallbox Energie",
               "sensor", "total_increasing", "kWh"),
    # Sechs weitere Verbraucher (Nutzerwunsch: mehr Testdaten für die
    # Verbraucheranteile-Kachel, insbesondere deren 8er-Anzeigegrenze/
    # "weitere anzeigen") — bewusst ohne eigenen binary_sensor "_an" wie
    # Waschmaschine/Spülmaschine/Trockner, sondern wie Wallbox nur
    # Leistung+Energie: ein An/Aus-Schalter bringt fürs Energiedashboard
    # (das nur den Energie-Zähler als Verbraucher braucht) keinen
    # zusätzlichen Nutzen, nur mehr Code je Gerät.
    DemoEntity("sensor.demo_kuehlschrank", "Demo Kühlschrank",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_kuehlschrank_energie", "Demo Kühlschrank Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_herd", "Demo Herd",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_herd_energie", "Demo Herd Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_homeoffice", "Demo Homeoffice",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_homeoffice_energie", "Demo Homeoffice Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_entertainment", "Demo Entertainment",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_entertainment_energie", "Demo Entertainment Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_boiler", "Demo Boiler",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_boiler_energie", "Demo Boiler Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_wallbox2_leistung", "Demo Wallbox 2 Leistung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_wallbox2_energie", "Demo Wallbox 2 Energie",
               "sensor", "total_increasing", "kWh"),
    # Zwischenzähler-Kaskade (Energiedashboard → „Hängt hinter Zwischenzähler“):
    # Der Werkstatt-Zähler misst die drei Geräte dahinter plus einen kleinen
    # eigenen Rest (Standby, Steckdosen, gelegentliche Werkbank) — so zeigt
    # das Dashboard auch den Eintrag „übrige Verbraucher“.
    DemoEntity("sensor.demo_werkstatt_energie", "Demo Werkstatt Zwischenzähler",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_werkstatt_kompressor_energie", "Demo Werkstatt Kompressor Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_werkstatt_licht_energie", "Demo Werkstatt Licht Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_werkstatt_ladestation_energie", "Demo Werkstatt Ladestation Energie",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_pv_leistung", "Demo PV-Leistung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_pv_ertrag", "Demo PV-Ertrag",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_pv_prognose_rest_heute", "Demo PV-Prognose Rest Heute",
               "sensor", "measurement", "kWh"),
    DemoEntity("sensor.demo_pv_prognose_morgen", "Demo PV-Prognose Morgen",
               "sensor", "measurement", "kWh"),
    DemoEntity("sensor.demo_co2_intensitaet", "Demo CO2-Intensität Netz",
               "sensor", "measurement", "g/kWh"),
    DemoEntity("sensor.demo_strompreis_dynamisch", "Demo Strompreis dynamisch",
               "sensor", "measurement", "EUR/kWh"),
    DemoEntity("sensor.demo_stromzaehler_bezug", "Demo Stromzähler Bezug",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_stromzaehler_einspeisung", "Demo Stromzähler Einspeisung",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_balkonkraftwerk_pv_leistung", "Demo Balkonkraftwerk PV-Leistung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_balkonkraftwerk_ladeleistung", "Demo Balkonkraftwerk Ladeleistung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_balkonkraftwerk_entladeleistung", "Demo Balkonkraftwerk Entladeleistung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_balkonkraftwerk_speicher_soc", "Demo Balkonkraftwerk Speicher SoC",
               "sensor", "measurement", "%"),
    DemoEntity("sensor.demo_balkonkraftwerk_speicher_stand", "Demo Balkonkraftwerk Speicherstand",
               "sensor", "measurement", "kWh"),
    DemoEntity("sensor.demo_balkonkraftwerk_speicher_kapazitaet", "Demo Balkonkraftwerk Speicherkapazität",
               "sensor", "measurement", "Wh"),
    DemoEntity("sensor.demo_balkonkraftwerk_hausabgabe", "Demo Balkonkraftwerk Hausabgabe",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_balkonkraftwerk_ertrag_heute", "Demo Balkonkraftwerk Ertrag Heute",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_balkonkraftwerk_ertrag_gesamt", "Demo Balkonkraftwerk Ertrag Gesamt",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_balkonkraftwerk_geladen_heute", "Demo Balkonkraftwerk Geladen Heute",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_balkonkraftwerk_geladen_gesamt", "Demo Balkonkraftwerk Geladen Gesamt",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_balkonkraftwerk_entladen_heute", "Demo Balkonkraftwerk Entladen Heute",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_balkonkraftwerk_entladen_gesamt", "Demo Balkonkraftwerk Entladen Gesamt",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("binary_sensor.demo_balkonkraftwerk_online", "Demo Balkonkraftwerk Online",
               "binary_sensor", None, None),
    DemoEntity("sensor.demo_heimspeicher_kapazitaet", "Demo Heimspeicher Kapazität",
               "sensor", "measurement", "kWh"),
    DemoEntity("sensor.demo_heimspeicher_ladeleistung", "Demo Heimspeicher Ladeleistung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_heimspeicher_entladeleistung", "Demo Heimspeicher Entladeleistung",
               "sensor", "measurement", "W"),
    DemoEntity("sensor.demo_heimspeicher_speicher_soc", "Demo Heimspeicher Speicher SoC",
               "sensor", "measurement", "%"),
    DemoEntity("sensor.demo_heimspeicher_speicher_stand", "Demo Heimspeicher Speicherstand",
               "sensor", "measurement", "kWh"),
    DemoEntity("sensor.demo_heimspeicher_geladen_heute", "Demo Heimspeicher Geladen Heute",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_heimspeicher_geladen_gesamt", "Demo Heimspeicher Geladen Gesamt",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_heimspeicher_entladen_heute", "Demo Heimspeicher Entladen Heute",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_heimspeicher_entladen_gesamt", "Demo Heimspeicher Entladen Gesamt",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("binary_sensor.demo_heimspeicher_online", "Demo Heimspeicher Online",
               "binary_sensor", None, None),
    DemoEntity("sensor.demo_wasserzaehler", "Demo Wasserzähler",
               "sensor", "total_increasing", "m³"),
    DemoEntity("binary_sensor.demo_praesenz_wohnzimmer", "Demo Präsenz Wohnzimmer",
               "binary_sensor", None, None),
    DemoEntity("device_tracker.demo_smartphone", "Demo Smartphone",
               "device_tracker", None, None),
    DemoEntity("binary_sensor.demo_regensensor", "Demo Regensensor",
               "binary_sensor", None, None),
    # Zustands-Entitäten (Typ "state") — Text-Zustände statt Zahlen, siehe
    # gen_saugroboter_status()/gen_waschmaschine_programm()/gen_heizung_betrieb().
    DemoEntity("sensor.demo_saugroboter_status", "Demo Saugroboter Status",
               "sensor", None, None, states=SAUGROBOTER_STATES),
    DemoEntity("sensor.demo_waschmaschine_programm", "Demo Waschmaschine Programm",
               "sensor", None, None, states=WASCHPROGRAMM_STATES),
    DemoEntity("sensor.demo_heizung_betrieb", "Demo Heizung Betrieb",
               "sensor", None, None, states=HEIZUNG_BETRIEB_STATES),
    # Wetterzustand (Rolle „Wetterzustand“ im Wetterdashboard, ROADMAP 1.73): wie eine Wetter-Entität, abgeleitet aus
    # Regensensor, Außentemperatur, Strahlung und Luftfeuchte, siehe gen_wetterzustand().
    DemoEntity("weather.demo_wetterzustand", "Demo Wetterzustand",
               "weather", None, None, states=WETTERZUSTAND_STATES),
    # Migrationstest-Paar (Konzept-Erweiterung "Datensätze migrieren",
    # entity_migration.py) — kein Teil der eigentlichen Haushaltssimulation,
    # sondern gezielt für diese Funktion: eine "alte" Entität, die vor einigen
    # Wochen aufgehört hat zu senden, und eine "neue" mit identischem Typ und
    # Einheit, die kurz davor zu senden begonnen hat — der typische Auslöser
    # (Home Assistant hat ein Gerät ersetzt). Siehe gen_migration_old_counter()/
    # gen_migration_new_counter() für das bewusste Überlappungsfenster.
    DemoEntity("sensor.demo_migration_alt_stromverbrauch", "Demo Migrationstest (alt) Stromverbrauch",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_migration_stromverbrauch", "Demo Migrationstest Stromverbrauch",
               "sensor", "total_increasing", "kWh"),
    # Zweites Migrationstest-Paar, diesmal MIT Einheiten-Unterschied (kWh vs.
    # Wh) — testet den Umrechnungsfaktor im Migrations-Assistenten (Schritt
    # 2, nur sichtbar bei plan.unit_mismatch), den das erste Paar (beide kWh)
    # nie zeigt. Sonst identischer Aufbau/Zeitversatz wie oben, siehe
    # gen_migration2_old_counter()/gen_migration2_new_counter().
    DemoEntity("sensor.demo_migration2_alt_stromverbrauch", "Demo Migrationstest 2 (alt) Stromverbrauch",
               "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_migration2_stromverbrauch", "Demo Migrationstest 2 Stromverbrauch",
               "sensor", "total_increasing", "Wh"),
    # Wetterdashboard (ROADMAP 1.43): Rollen, die der Haushalt oben noch nicht hatte. Bewusst am
    # ENDE der Liste, damit die Zufallsfolge (Datenqualitäts-Einstreuungen) der früheren Entitäten
    # unverändert bleibt.
    DemoEntity("sensor.demo_luftdruck", "Demo Luftdruck", "sensor", "measurement", "hPa"),
    DemoEntity("sensor.demo_boe", "Demo Böe", "sensor", "measurement", "km/h"),
    DemoEntity("sensor.demo_strahlung", "Demo Sonneneinstrahlung", "sensor", "measurement", "W/m²"),
    DemoEntity("sensor.demo_niederschlag", "Demo Niederschlag", "sensor", "total_increasing", "mm"),
    DemoEntity("sensor.demo_aussentemperatur_nord", "Demo Außentemperatur Nord", "sensor", "measurement", "°C"),
    # Heizenergie in drei Zählern (Summe = demo_heizung): Wärmepumpe, Heizstab bei Frost, Konvektoren.
    DemoEntity("sensor.demo_waermepumpe_energie", "Demo Wärmepumpe Energie", "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_heizstab_energie", "Demo Heizstab Energie", "sensor", "total_increasing", "kWh"),
    DemoEntity("sensor.demo_konvektoren_energie", "Demo Konvektoren Energie", "sensor", "total_increasing", "kWh"),
    # Helligkeit wie bei einer Eltako-Wetterstation: Süd (Sonnenschein, Wetterlage) und Dämmerung (Tageslichtkurve).
    DemoEntity("sensor.demo_helligkeit_sued", "Demo Helligkeit Süd", "sensor", "measurement", "lx"),
    DemoEntity("sensor.demo_helligkeit_daemmerung", "Demo Helligkeit Dämmerung", "sensor", "measurement", "lx"),
    # Windrichtung (Wetterlage) und Sonnenhöhe (Tageslicht, Sonnenstand beim Tagesbeginn); die PV-Leistung für
    # „PV und Helligkeit“ ist die vorhandene sensor.demo_pv_leistung.
    DemoEntity("sensor.demo_windrichtung", "Demo Windrichtung", "sensor", "measurement", "°"),
    DemoEntity("sensor.demo_sonnenhoehe", "Demo Sonnenhöhe", "sensor", "measurement", "°"),
    # Räume für „Temperatur & Klima“ (ROADMAP 1.51), wieder am Ende: Die Zufallsfolge der früheren Entitäten bleibt gleich.
    DemoEntity("sensor.demo_schlafzimmer_temperatur", "Demo Schlafzimmer Temperatur", "sensor", "measurement", "°C"),
    DemoEntity("sensor.demo_schlafzimmer_luftfeuchte", "Demo Schlafzimmer Luftfeuchte", "sensor", "measurement", "%"),
    DemoEntity("sensor.demo_kueche_temperatur", "Demo Küche Temperatur", "sensor", "measurement", "°C"),
    DemoEntity("sensor.demo_kueche_luftfeuchte", "Demo Küche Luftfeuchte", "sensor", "measurement", "%"),
    DemoEntity("sensor.demo_bad_temperatur", "Demo Bad Temperatur", "sensor", "measurement", "°C"),
    DemoEntity("sensor.demo_bad_luftfeuchte", "Demo Bad Luftfeuchte", "sensor", "measurement", "%"),
    DemoEntity("sensor.demo_keller_temperatur", "Demo Keller Temperatur", "sensor", "measurement", "°C"),
    DemoEntity("sensor.demo_keller_luftfeuchte", "Demo Keller Luftfeuchte", "sensor", "measurement", "%"),
    # Vorlauftemperatur der Heizung (Wetterdashboard, Reiter Heizen: Heizkurve). Am Ende, damit die Zufallsfolge der früheren
    # Entitäten unverändert bleibt.
    DemoEntity("sensor.demo_heizung_vorlauftemperatur", "Demo Heizung Vorlauftemperatur", "sensor", "measurement", "°C"),
]


# --- Wetter-Kontext ---------------------------------------------------------
#
# Ein Tageswert für Bewölkung/Temperaturabweichung wird EINMAL pro Kalendertag
# berechnet und über einen einfachen AR(1)-Prozess an den Vortag gekoppelt
# (heute hängt zu 70% vom Vortag ab) — sonst sähen PV-Leistung, Außentemperatur
# und Luftfeuchte an aufeinanderfolgenden Tagen unabhängig-zufällig statt wie
# zusammenhängendes Wetter aus.
WEATHER_WARMUP_DAYS = 60


class WeatherContext:
    def __init__(self, start: datetime, end: datetime, rng: random.Random) -> None:
        self._cloud: dict[str, float] = {}
        self._temp_offset: dict[str, float] = {}
        self._wind_base: dict[str, float] = {}
        cloud = 0.7
        offset = 0.0
        wind = 10.0
        # Das Rauschen eines Tages ist aus dem Kalendertag abgeleitet, nicht aus dem Zufallsgenerator des Laufs, und die
        # AR(1)-Kette läuft schon WEATHER_WARMUP_DAYS vor dem Start an (ihr Gedächtnis ist dann abgeklungen): „Ergänzen“
        # würfelte sonst das Wetter des laufenden Tages bei jedem Lauf neu und widersprach den schon gespeicherten Werten
        # (Code-Review D-M9). Der Parameter rng bleibt der Signatur wegen.
        day = start.date() - timedelta(days=WEATHER_WARMUP_DAYS)
        while day <= end.date():
            key = day.isoformat()
            day_rng = random.Random(f"demo-weather:{key}")
            cloud = max(0.15, min(1.0, 0.7 * cloud + 0.3 * day_rng.uniform(0.15, 1.0)))
            offset = max(-6.0, min(6.0, 0.75 * offset + day_rng.uniform(-2.5, 2.5)))
            # Windigere Tage korrelieren lose mit mehr Bewölkung (stürmisches
            # statt strahlend klares Wetter), plus eigenes AR(1)-Rauschen.
            wind = max(2.0, min(45.0, 0.6 * wind + 0.4 * (day_rng.uniform(4, 22) + (1.0 - cloud) * 10)))
            if day >= start.date():
                self._cloud[key] = cloud
                self._temp_offset[key] = offset
                self._wind_base[key] = wind
            day += timedelta(days=1)

    def cloud_factor(self, dt: datetime) -> float:
        return self._cloud[dt.date().isoformat()]

    def temp_offset(self, dt: datetime) -> float:
        return self._temp_offset[dt.date().isoformat()]

    def wind_base(self, dt: datetime) -> float:
        return self._wind_base[dt.date().isoformat()]


def _seasonal_outdoor_base(day_of_year: int) -> float:
    # Grobes Mitteleuropa-Profil: ~ -1°C im Winter, ~19°C im Sommer. Peak
    # bewusst auf Tag 200 (~19. Juli) statt der astronomischen Sonnwende
    # (Tag 172) — realer Temperaturhöhepunkt hängt der Tageslichtlänge
    # üblicherweise einige Wochen hinterher.
    frac = 2 * math.pi * (day_of_year - 200) / 365
    return 9.0 + 10.0 * math.cos(frac)


def _outdoor_temp_at(dt: datetime, weather: WeatherContext) -> float:
    """Ohne Anzeige-Rauschen — von der Heizungssteuerung UND dem angezeigten
    Außentemperatur-Sensor genutzt, damit beide auf demselben Wert basieren."""
    hour = dt.hour + dt.minute / 60
    base = _seasonal_outdoor_base(dt.timetuple().tm_yday)
    daily_cycle = 4.5 * math.sin(2 * math.pi * (hour - 15) / 24)
    return base + daily_cycle + weather.temp_offset(dt)


def _daylight_hours(day_of_year: int) -> float:
    frac = 2 * math.pi * (day_of_year - 172) / 365
    return 12.0 + 4.0 * math.cos(frac)


def _time_range(start: datetime, end: datetime, step_minutes: int):
    # Absichtlich in UTC-Sekunden statt per timedelta-Addition auf dem
    # tz-aware datetime selbst gezählt: Letzteres läuft an der DST-Umstellung
    # (in Europe/Berlin z. B. Ende März) auf eine lokal nicht existierende
    # Stunde und erzeugt dabei doppelte/rückwärts laufende Zeitstempel — bei
    # Zählern sichtbar als "Zählerrückgang" und Duplikat zugleich. Schritte
    # in echten verstrichenen Sekunden sind dagegen immer streng monoton;
    # datetime.fromtimestamp() liefert trotzdem die korrekte lokale Uhrzeit
    # für die Tagesmuster (dt.hour usw.).
    step_seconds = step_minutes * 60
    ts = start.timestamp()
    end_ts = end.timestamp()
    tz = start.tzinfo
    while ts <= end_ts:
        yield datetime.fromtimestamp(ts, tz)
        ts += step_seconds


# --- Verbraucher-Zeitpläne ---------------------------------------------------
#
# Waschmaschine/Spülmaschine/Trockner laufen nicht dauerhaft, sondern in
# einzelnen Zyklen — Start-/Endzeiten werden EINMAL für den ganzen Zeitraum
# gewürfelt (statt bei jedem Zeitschritt neu zu entscheiden), pro Kalendertag
# in einem Dict abgelegt, damit die Zuordnung "läuft dieses Gerät gerade"
# beim eigentlichen Erzeugen der Werte nur die paar Zyklen DIESES Tages
# durchsuchen muss statt aller Zyklen im gesamten Zeitraum.
@dataclass
class ApplianceCycle:
    start: datetime
    end: datetime


def build_appliance_schedules(
    start: datetime, end: datetime, rng: random.Random
) -> dict[str, dict[str, list[ApplianceCycle]]]:
    schedules: dict[str, dict[str, list[ApplianceCycle]]] = {
        "waschmaschine": {}, "spuelmaschine": {}, "trockner": {}, "wallbox": {},
        "herd": {}, "entertainment": {}, "wallbox2": {},
    }
    day = start.date()
    while day <= end.date():
        key = day.isoformat()
        base = datetime(day.year, day.month, day.day, tzinfo=start.tzinfo)
        # Je Kalendertag eigener Zufall (siehe WeatherContext): Die Zyklen des laufenden Tages ändern sich bei „Ergänzen“
        # nicht mehr mit jedem Lauf (Code-Review D-M9).
        rng = random.Random(f"demo-appliance:{key}")

        washer_cycle = None
        if rng.random() < 0.35:
            begin = base + timedelta(hours=rng.uniform(8, 20))
            washer_cycle = ApplianceCycle(begin, begin + timedelta(minutes=rng.uniform(95, 120)))
            schedules["waschmaschine"].setdefault(key, []).append(washer_cycle)

        if rng.random() < 0.55:
            begin = base + timedelta(hours=rng.uniform(18, 22.5))
            schedules["spuelmaschine"].setdefault(key, []).append(
                ApplianceCycle(begin, begin + timedelta(minutes=rng.uniform(115, 140)))
            )

        if washer_cycle is not None and rng.random() < 0.65:
            begin = washer_cycle.end + timedelta(minutes=rng.uniform(15, 90))
            schedules["trockner"].setdefault(key, []).append(
                ApplianceCycle(begin, begin + timedelta(minutes=rng.uniform(75, 95)))
            )

        if rng.random() < 0.3:
            begin = base + timedelta(hours=rng.uniform(17, 23))
            schedules["wallbox"].setdefault(key, []).append(
                ApplianceCycle(begin, begin + timedelta(minutes=rng.uniform(120, 300)))
            )

        if rng.random() < 0.85:
            begin = base + timedelta(hours=rng.uniform(17.5, 20))
            schedules["herd"].setdefault(key, []).append(
                ApplianceCycle(begin, begin + timedelta(minutes=rng.uniform(25, 45)))
            )

        if rng.random() < 0.9:
            begin = base + timedelta(hours=rng.uniform(19, 21))
            schedules["entertainment"].setdefault(key, []).append(
                ApplianceCycle(begin, begin + timedelta(minutes=rng.uniform(150, 240)))
            )

        # Zweite, kleinere Ladeeinheit (E-Bike/Zweitwagen) — seltener als die
        # Haupt-Wallbox, eigener (etwas früherer) Zeitraum statt derselben
        # Verteilung, sonst liefen beide de facto wie ein einziges,
        # zufällig verdoppeltes Gerät.
        if rng.random() < 0.18:
            begin = base + timedelta(hours=rng.uniform(17, 22))
            schedules["wallbox2"].setdefault(key, []).append(
                ApplianceCycle(begin, begin + timedelta(minutes=rng.uniform(60, 150)))
            )

        day += timedelta(days=1)
    return schedules


def build_rain_schedule(
    start: datetime, end: datetime, weather: WeatherContext, rng: random.Random
) -> dict[str, list[ApplianceCycle]]:
    """Regenfenster pro Kalendertag — Wahrscheinlichkeit steigt mit sinkendem
    cloud_factor (mehr Bewölkung an diesem Tag, siehe WeatherContext)."""
    schedule: dict[str, list[ApplianceCycle]] = {}
    day = start.date()
    while day <= end.date():
        key = day.isoformat()
        base = datetime(day.year, day.month, day.day, tzinfo=start.tzinfo)
        rng = random.Random(f"demo-rain:{key}")  # je Kalendertag, siehe build_appliance_schedules
        rain_chance = max(0.0, min(0.55, (1.0 - weather.cloud_factor(base)) * 0.65))
        if rng.random() < rain_chance:
            windows = []
            for _ in range(1 if rng.random() < 0.7 else 2):
                begin = base + timedelta(hours=rng.uniform(0, 22))
                windows.append(ApplianceCycle(begin, begin + timedelta(minutes=rng.uniform(20, 180))))
            schedule[key] = windows
        day += timedelta(days=1)
    return schedule


def _cycle_power(cycle: ApplianceCycle, dt: datetime, profile: list[tuple[float, float]]) -> float:
    """profile: [(Anteil des Zyklus bis wohin, Leistung in W), ...], aufsteigend sortiert."""
    duration = (cycle.end - cycle.start).total_seconds()
    if duration <= 0:
        return 0.0
    position = (dt - cycle.start).total_seconds() / duration
    if not (0.0 <= position <= 1.0):
        return 0.0
    for threshold, watts in profile:
        if position <= threshold:
            return watts
    return 0.0


WASCHMASCHINE_PROFILE = [(0.18, 350.0), (0.32, 2000.0), (0.82, 300.0), (0.92, 550.0), (1.0, 700.0)]
SPUELMASCHINE_PROFILE = [(0.12, 100.0), (0.28, 1900.0), (0.85, 150.0), (1.0, 90.0)]
TROCKNER_PROFILE = [(0.78, 2400.0), (1.0, 300.0)]
WALLBOX_PROFILE = [(0.06, 4000.0), (0.85, 7400.0), (1.0, 2500.0)]  # Anlaufen, Laden, Taper
HERD_PROFILE = [(0.15, 1200.0), (0.75, 2500.0), (1.0, 800.0)]  # Ankochen, Kochen, Nachwärme
ENTERTAINMENT_PROFILE = [(0.05, 180.0), (0.95, 150.0), (1.0, 40.0)]  # Einschalten, Betrieb, Standby
WALLBOX2_PROFILE = [(0.1, 1800.0), (0.9, 2200.0), (1.0, 500.0)]


def _rain_active(schedule_for_day: list[ApplianceCycle], dt: datetime) -> bool:
    return any(cycle.start <= dt <= cycle.end for cycle in schedule_for_day)


def _appliance_power_at(
    schedules: dict[str, list[ApplianceCycle]], profile: list[tuple[float, float]], dt: datetime, rng: random.Random
) -> float:
    for cycle in schedules.get(dt.date().isoformat(), ()):
        power = _cycle_power(cycle, dt, profile)
        if power > 0:
            return power + rng.uniform(-20, 20)
    return 0.0


def _heating_power_at(dt: datetime, weather: WeatherContext, rng: random.Random) -> float:
    outdoor = _outdoor_temp_at(dt, weather)
    # 18 °C als Referenz, ab der nicht mehr geheizt wird; je kälter, desto
    # größer der Anteil eines 30-Minuten-Fensters, in dem die Heizung läuft.
    duty = max(0.0, min(0.85, (18.0 - outdoor) / 22.0))
    if duty <= 0:
        return 0.0
    window_steps = COUNTER_STEP_MINUTES // CONTINUOUS_STEP_MINUTES
    step_index = (dt.hour * 60 + dt.minute) // CONTINUOUS_STEP_MINUTES % window_steps
    if step_index < round(duty * window_steps):
        return 1800.0 + rng.uniform(-150, 250)
    return 0.0


def _flow_temp_at(previous: float, heating_w: float, outdoor: float, rng: random.Random) -> float:
    """Vorlauftemperatur einer Wärmepumpe mit Heizkurve: läuft die Heizung, folgt sie der Außentemperatur (etwa 26 °C bei
    15 °C draußen, 0,7 K mehr je Kelvin kälter, höchstens 45 °C); steht sie, kühlt der Vorlauf auf etwa 24 °C ab. Dadurch
    ist der Tages-Ø verwässert wie bei einer echten Anlage."""
    if heating_w > 0:
        target = min(45.0, 26.0 + 0.7 * max(0.0, 15.0 - outdoor))
        return target + rng.uniform(-0.8, 0.8)
    return previous + (24.0 - previous) * 0.25 + rng.uniform(-0.2, 0.2)


KUEHLSCHRANK_CYCLE_MINUTES = 35
KUEHLSCHRANK_DUTY = 0.4


def _kuehlschrank_power_at(dt: datetime, rng: random.Random) -> float:
    """Kompressor-Kühlschrank: kurze, konstant wiederkehrende Ein/Aus-Takte —
    anders als _heating_power_at() (deren Duty-Anteil von der Außentemperatur
    abhängt) ist der Takt hier unabhängig von Tageszeit/Wetter immer gleich,
    dieselbe Fensterlogik (Minute-des-Tages modulo Zykluslänge) wie dort."""
    window_steps = KUEHLSCHRANK_CYCLE_MINUTES // CONTINUOUS_STEP_MINUTES
    step_index = (dt.hour * 60 + dt.minute) // CONTINUOUS_STEP_MINUTES % window_steps
    if step_index < round(KUEHLSCHRANK_DUTY * window_steps):
        return 118.0 + rng.uniform(-15, 15)
    return 3.0 + rng.uniform(-1.0, 1.0)  # Steuerung/Innenbeleuchtung im Leerlauf


def _homeoffice_power_at(dt: datetime, rng: random.Random) -> float:
    """Neues Muster gegenüber den übrigen Verbrauchern: wochentagsabhängig
    (Mo–Fr) statt einer täglichen Zufallschance — PC+Monitor laufen während
    der Bürozeit durchgehend, nicht in Zyklen."""
    if dt.weekday() >= 5:  # Sa/So
        return 0.0
    hour = dt.hour + dt.minute / 60
    if not (9.0 <= hour < 17.0):
        return 0.0
    return 150.0 + rng.uniform(-30, 30)


def _boiler_power_at(dt: datetime, rng: random.Random) -> float:
    """Warmwasserboiler: zwei feste Taktfenster (morgens/abends, typischer
    Warmwasserbedarf) statt eines einzelnen Zyklus — innerhalb der Fenster
    dieselbe Duty-Cycle-Logik wie _heating_power_at(), hier aber an feste
    Uhrzeiten statt an die Außentemperatur gekoppelt."""
    hour = dt.hour + dt.minute / 60
    if not ((6.0 <= hour < 8.0) or (18.0 <= hour < 20.0)):
        return 0.0
    window_steps = COUNTER_STEP_MINUTES // CONTINUOUS_STEP_MINUTES
    step_index = (dt.hour * 60 + dt.minute) // CONTINUOUS_STEP_MINUTES % window_steps
    if step_index < round(0.5 * window_steps):
        return 1750.0 + rng.uniform(-200, 250)
    return 0.0


def _werkstatt_kompressor_w(dt: datetime, rng: random.Random) -> float:
    """Druckluftkompressor: Werktags nachmittags, am Wochenende vormittags,
    jeweils im Takt (8 von 20 Minuten Lauf)."""
    hour = dt.hour + dt.minute / 60
    active = (dt.weekday() < 5 and 16.0 <= hour < 18.0) or (dt.weekday() >= 5 and 9.0 <= hour < 13.0)
    if active and (dt.hour * 60 + dt.minute) % 20 < 8:
        return 1100.0 + rng.uniform(-80, 80)
    return 0.0


def _werkstatt_licht_w(dt: datetime, rng: random.Random) -> float:
    hour = dt.hour + dt.minute / 60
    if 16.0 <= hour < 21.0 or (dt.weekday() >= 5 and 9.0 <= hour < 13.0):
        return 58.0 + rng.uniform(-3, 3)
    return 0.0


def _werkstatt_ladestation_w(dt: datetime, rng: random.Random) -> float:
    """Akku-Ladestation für Werkzeug, läuft nachts."""
    if 0.0 <= dt.hour + dt.minute / 60 < 5.0:
        return 85.0 + rng.uniform(-8, 8)
    return 0.0


def _werkstatt_rest_w(dt: datetime, rng: random.Random) -> float:
    """Was der Zwischenzähler zusätzlich misst, ohne dass ein Gerät dahinter
    erfasst ist: Standby und Steckdosen, am Wochenende gelegentlich Werkbank."""
    value = 12.0 + rng.uniform(-2, 3)
    if dt.weekday() >= 5 and 10.0 <= dt.hour + dt.minute / 60 < 12.0:
        value += 350.0 + rng.uniform(-50, 50)
    return value


def _baseline_load_at(dt: datetime, rng: random.Random) -> float:
    hour = dt.hour + dt.minute / 60
    morning = 180 * math.exp(-((hour - 7.3) ** 2) / (2 * 1.1 ** 2))
    evening = 350 * math.exp(-((hour - 19.5) ** 2) / (2 * 1.8 ** 2))
    value = 130 + morning + evening + rng.uniform(-20, 35)
    if rng.random() < 0.015:  # Wasserkocher, Toaster & Co.
        value += rng.uniform(600, 1600)
    return max(45.0, value)


def gen_indoor_temp(dt: datetime, rng: random.Random) -> float:
    hour = dt.hour + dt.minute / 60
    return round(21.0 + 1.1 * math.sin(2 * math.pi * (hour - 15) / 24) + rng.uniform(-0.25, 0.25), 2)


def gen_humidity(dt: datetime, weather: WeatherContext, rng: random.Random) -> float:
    hour = dt.hour + dt.minute / 60
    outdoor = _outdoor_temp_at(dt, weather)
    value = 68.0 - 0.9 * (outdoor - 9.0) + 7.0 * math.cos(2 * math.pi * (hour - 5) / 24)
    value += (1.0 - weather.cloud_factor(dt)) * 8.0 + rng.uniform(-2.5, 2.5)
    return round(max(28.0, min(97.0, value)), 1)


def gen_indoor_humidity(dt: datetime, outdoor_humidity: float, rng: random.Random) -> float:
    # Innenraumluft ist gedämpfter als draußen (Heizung/Lüftungsverhalten),
    # bleibt aber lose an die Außenluftfeuchte gekoppelt.
    value = 44.0 + 0.18 * (outdoor_humidity - 60.0) + rng.uniform(-2.0, 2.0)
    return round(max(28.0, min(68.0, value)), 1)


def gen_wind(dt: datetime, weather: WeatherContext, rng: random.Random) -> float:
    hour = dt.hour + dt.minute / 60
    daily_cycle = 1.0 + 0.4 * math.sin(2 * math.pi * (hour - 14) / 24)  # nachmittags etwas böiger
    value = weather.wind_base(dt) * daily_cycle + rng.uniform(-2.5, 2.5)
    if rng.random() < 0.03:  # kurze Böen
        value += rng.uniform(5, 18)
    return round(max(0.0, value), 1)


def _smooth_cloud(dt: datetime, weather: WeatherContext) -> float:
    """Bewölkungsfaktor ohne Sprung um Mitternacht: mittags der Tageswert, zu den Tagesgrenzen hin
    ein gleitender Übergang zum Nachbartag (Luftdruck ändert sich stetig, nicht tageweise)."""
    x = dt.hour / 24 + dt.minute / 1440
    today = weather.cloud_factor(dt)
    try:
        other = weather.cloud_factor(dt + timedelta(days=1) if x >= 0.5 else dt - timedelta(days=1))
    except KeyError:
        other = today
    weight = abs(x - 0.5)
    return today * (1 - weight) + other * weight


def gen_pressure(dt: datetime, weather: WeatherContext, rng: random.Random) -> float:
    """Luftdruck auf Meereshöhe: klares Wetter (hoher Bewölkungsfaktor) heißt Hochdruck, dazu eine
    langsame Welle (durchziehende Tiefs, rund 9,5 Tage) und die kleine halbtägige Gezeit."""
    day = dt.timetuple().tm_yday + dt.hour / 24
    value = 1014.0 + 9.0 * (_smooth_cloud(dt, weather) - 0.6) / 0.4
    value += 5.0 * math.sin(2 * math.pi * day / 9.5) + 0.5 * math.sin(2 * math.pi * (dt.hour - 4) / 12)
    return round(max(985.0, min(1040.0, value + rng.uniform(-0.15, 0.15))), 1)


def gen_gust(wind_kmh: float, rng: random.Random) -> float:
    """Böe zum Windmittel: immer mindestens so stark, im Schnitt rund ein Drittel darüber."""
    return round(wind_kmh + rng.uniform(1.5, 5.0) + wind_kmh * rng.uniform(0.15, 0.45), 1)


def gen_radiation(pv_power_w: float, rng: random.Random) -> float:
    """Globalstrahlung in W/m²: dieselbe Glockenkurve und Bewölkung wie die Dach-PV (Peak etwa
    1000 W/m² bei voller PV-Leistung), damit beide Reihen zusammenpassen."""
    if pv_power_w <= 0:
        return 0.0
    return round(max(0.0, pv_power_w / PV_PEAK_W * 1000.0 * rng.uniform(0.97, 1.03)), 0)


#: Der Süd-Sensor einer Eltako-Station sättigt bei 98.824 lx und meldet grob gestuft (etwa 590 lx je Schritt).
SUED_LUX_MAX = 98824.0
SUED_LUX_STEP = 590.0
#: Etwa 110 lx je W/m² (Tageslicht), dieselbe Umrechnung wie die Strahlungsklassen der Wetterlage.
LUX_PER_WM2 = 110.0


def gen_south_lux(radiation_wm2: float, rng: random.Random) -> float:
    """Helligkeit Süd in lx aus der Globalstrahlung: dieselbe Bewölkung und Tageskurve, gestuft und gekappt wie
    der echte Sensor. Mittags im Sommer liegt sie an der Sättigung, trübe Tage bleiben unter 15.000 lx."""
    if radiation_wm2 <= 0:
        return 0.0
    # Dünne Strahlung ergibt überproportional wenig Licht (Schleier, tiefer Sonnenstand): So gibt es trübe, heitere und
    # sonnige Tage statt fast nur sonniger.
    lux = radiation_wm2 * LUX_PER_WM2 * (0.35 + 0.65 * min(1.0, radiation_wm2 / 700.0)) * rng.uniform(0.9, 1.1)
    return min(SUED_LUX_MAX, round(lux / SUED_LUX_STEP) * SUED_LUX_STEP)


def gen_wind_direction(dt: datetime, rng: random.Random) -> float:
    """Windrichtung in Grad (Herkunft): meist Südwest bis West, je Tag ein anderer Schwerpunkt, tagsüber eine
    langsame Drehung, ganzzahlig wie bei einer Wetterstation."""
    day = dt.toordinal()
    base = 240.0 + 55.0 * math.sin(day * 1.7) + 35.0 * math.sin(day * 0.43)
    drift = 15.0 * math.sin(2 * math.pi * (dt.hour + dt.minute / 60) / 24)
    return float(round((base + drift + rng.uniform(-8, 8)) % 360.0))


#: Breite des Demo-Standorts (Mitteleuropa) für die Sonnenhöhe; die Sonne steht wie bei den anderen Reihen um 12:00 am höchsten.
DEMO_LATITUDE = 48.0


def gen_sun_elevation(dt: datetime) -> float:
    """Sonnenhöhe in Grad über dem Horizont (negativ in der Nacht), aus Tag im Jahr und Uhrzeit."""
    declination = math.radians(23.44 * math.sin(2 * math.pi * (dt.timetuple().tm_yday - 81) / 365))
    hour_angle = math.radians((dt.hour + dt.minute / 60 - 12.0) * 15.0)
    latitude = math.radians(DEMO_LATITUDE)
    value = math.sin(latitude) * math.sin(declination) + math.cos(latitude) * math.cos(declination) * math.cos(hour_angle)
    return round(math.degrees(math.asin(max(-1.0, min(1.0, value)))), 1)


def gen_dawn_lux(dt: datetime, weather: WeatherContext, rng: random.Random) -> float:
    """Dämmerungssensor in lx (0 bis 1.000, Stufen von 4): Rampe über etwa 80 Minuten um Sonnenauf- und
    -untergang. Dichte Bewölkung dämpft sie, deshalb beginnt „Tag ab 400 lx“ an trüben Tagen später."""
    daylight = _daylight_hours(dt.timetuple().tm_yday)
    sunrise, sunset = 12.0 - daylight / 2, 12.0 + daylight / 2
    hour = dt.hour + dt.minute / 60
    ramp = max(0.0, min(1.0, (min(hour - sunrise, sunset - hour) + 0.75) / 1.35))
    value = 1000.0 * ramp * ramp * (0.4 + 0.6 * weather.cloud_factor(dt)) * rng.uniform(0.97, 1.03)
    return 0.0 if value < 4 else min(1000.0, round(value / 4) * 4)


def _rain_intensity_mm_h(schedule_for_day: list[ApplianceCycle], dt: datetime) -> float:
    """Regenrate im gerade laufenden Regenfenster (0,4 bis 6 mm/h), je Fenster fest aus dessen Beginn
    abgeleitet. So ist die Menge eine Funktion derselben Fenster, die der Regensensor schaltet."""
    for cycle in schedule_for_day:
        if cycle.start <= dt <= cycle.end:
            return 0.4 + ((int(cycle.start.timestamp()) // 60) % 23) / 22 * 5.6
    return 0.0


PV_PEAK_W = 5200.0
# ∫₀¹ sin(πx) dx — die analytische Fläche unter der Glockenkurvenform aus
# gen_pv_power(), zur Tagesertrags-SCHÄTZUNG in pv_forecast_kwh() genutzt,
# ohne die Kurve minutenweise nachsimulieren zu müssen.
PV_SHAPE_INTEGRAL = 2 / math.pi


def gen_pv_power(dt: datetime, weather: WeatherContext, rng: random.Random) -> float:
    day_of_year = dt.timetuple().tm_yday
    daylight = _daylight_hours(day_of_year)
    sunrise, sunset = 12.0 - daylight / 2, 12.0 + daylight / 2
    hour = dt.hour + dt.minute / 60
    if hour <= sunrise or hour >= sunset:
        return 0.0
    position = (hour - sunrise) / (sunset - sunrise)
    shape = math.sin(math.pi * position)
    value = PV_PEAK_W * shape * weather.cloud_factor(dt) + rng.uniform(-40, 40)
    return round(max(0.0, value), 1)


def pv_forecast_kwh(day_of_year: int, cloud_estimate: float) -> float:
    """Grobe Tagesertrags-Schätzung der Dachanlage aus einer (ggf.
    fehlerbehafteten) Bewölkungs-Schätzung — dieselbe Glockenkurvenform wie
    gen_pv_power(), aber über den ganzen Tag integriert statt an einem
    einzelnen Zeitpunkt ausgewertet, für die Prognose-Sensoren."""
    daylight = _daylight_hours(day_of_year)
    return round(max(0.0, PV_PEAK_W * PV_SHAPE_INTEGRAL * cloud_estimate * daylight / 1000), 3)


def gen_co2_intensity(dt: datetime, weather: WeatherContext, rng: random.Random) -> float:
    """Angelehnt an reale CO2-Signal-/ElectricityMap-Sensoren: Grundlast-
    Niveau nachts, Einbruch mittags durch PV-Einspeisung ins Netz, leichter
    Anstieg zur Abendspitze; an sonnigen/windigen Tagen (mehr Erneuerbare im
    Netzmix, dieselbe WeatherContext wie bei den PV-/Wind-Sensoren) zusätzlich
    niedriger als an trüben, windstillen Tagen."""
    hour = dt.hour + dt.minute / 60
    base = 340.0
    midday_dip = -70.0 * math.exp(-((hour - 13) ** 2) / (2 * 3.0 ** 2))
    evening_peak = 45.0 * math.exp(-((hour - 19) ** 2) / (2 * 2.0 ** 2))
    renewables_effect = -55.0 * (weather.cloud_factor(dt) - 0.5) - 1.3 * (weather.wind_base(dt) - 10.0)
    value = base + midday_dip + evening_peak + renewables_effect + rng.uniform(-12, 12)
    return round(max(80.0, min(650.0, value)), 1)


# --- Dynamischer Strompreis ---------------------------------------------------
#
# Wie ein Tibber-/aWATTar-/Tarif-Helfer: alle 15 Minuten ein neuer Endpreis in
# EUR/kWh (Börsenanteil plus Netzentgelte und Abgaben). Der Wert hängt nur an
# der Uhrzeit, dem Kalendertag und dem Zeitstempel (jeweils eigener, fest
# gesetzter Zufallsgenerator), nicht an der laufenden Simulation. Dadurch lässt
# sich die Reihe jederzeit für beliebige Zeiträume erzeugen, auch rückwirkend für
# eine Demo, die ohne diese Entität gestartet wurde, und alte wie neue Abschnitte
# passen aneinander.
DYNAMIC_PRICE_ENTITY_ID = "sensor.demo_strompreis_dynamisch"
DYNAMIC_PRICE_SLOT_SECONDS = 15 * 60
DYNAMIC_PRICE_SURCHARGE = 0.17  # Netzentgelte, Steuern, Umlagen


def dynamic_price_at(ts: float, tz: ZoneInfo) -> float:
    dt = datetime.fromtimestamp(ts, tz)
    hour = dt.hour + dt.minute / 60

    def bump(center: float, width: float) -> float:
        return math.exp(-((hour - center) ** 2) / (2 * width ** 2))

    day_rng = random.Random(dt.date().toordinal() * 7919)
    season = 0.03 * math.cos(2 * math.pi * (dt.timetuple().tm_yday - 15) / 365)  # Winter teurer
    level = day_rng.uniform(-0.04, 0.05) + season
    if day_rng.random() < 0.05:
        level += 0.12  # windstille Dunkelflaute
    if dt.weekday() >= 5:
        level -= 0.015
    shape = 0.05 * bump(8, 1.5) + 0.09 * bump(19, 2.0) - 0.07 * bump(13, 3.0) - 0.03 * bump(3, 2.5)
    noise = random.Random(int(ts)).uniform(-0.012, 0.012)
    return round(max(0.12, 0.10 + level + shape + noise + DYNAMIC_PRICE_SURCHARGE), 4)


def gen_dynamic_price(start: datetime, end: datetime, tz: ZoneInfo) -> list[Row]:
    """Ein Wert je 15-Minuten-Raster zwischen start (einschließlich) und end."""
    first = math.ceil(start.timestamp() / DYNAMIC_PRICE_SLOT_SECONDS) * DYNAMIC_PRICE_SLOT_SECONDS
    rows: list[Row] = []
    ts = float(first)
    while ts < end.timestamp():
        rows.append((ts, dynamic_price_at(ts, tz)))
        ts += DYNAMIC_PRICE_SLOT_SECONDS
    return rows


# --- Balkonkraftwerk mit Speicher --------------------------------------------
#
# Eigenständiges Zweitsystem neben der großen Dachanlage (sensor.demo_pv_*):
# kleinere Modulleistung mit fester Wechselrichter-Kappung (reale Steckersolar-
# Geräte drosseln auf einen festen Ausgangswert, unabhängig davon wie viel die
# Module bei voller Sonne tatsächlich liefern könnten) und ein kleiner Speicher
# davor, der tagsüber priorisiert geladen wird und nachts mit konstanter
# Leistung entlädt statt den Übertag erzeugten Strom ungenutzt einzuspeisen.
BALKON_CAPACITY_KWH = 2.0
BALKON_MODULE_PEAK_W = 950.0  # vor Wechselrichter-Kappung, daher > Nennleistung
BALKON_INVERTER_CAP_W = 800.0
BALKON_DISCHARGE_TARGET_W = 220.0
BALKON_MIN_SOC = 0.05
# Round-Trip ~92 % (0.97 × 0.95) statt der bisherigen 100 % — ohne Verlust
# konnte geladen_gesamt/entladen_gesamt über die simulierte Historie nahezu
# gleichauf liegen bzw. sogar knapp unterschritten werden, ein rechnerischer
# Wirkungsgrad >100 % ist aber physikalisch unmöglich. Werte grob an reale
# Li-Ion-Heimspeicher + Wechselrichter angelehnt, keine Messung zugrunde.
BALKON_CHARGE_EFFICIENCY = 0.97
BALKON_DISCHARGE_EFFICIENCY = 0.95


def gen_balkon_pv_power(dt: datetime, weather: WeatherContext, rng: random.Random) -> float:
    """Wie gen_pv_power(), aber mit eigenem (etwas morgenärmerem, auf Südwest-
    Ausrichtung hindeutendem) Tagesfenster und fester Wechselrichter-Kappung
    bei BALKON_INVERTER_CAP_W statt der Modul-Rohleistung."""
    day_of_year = dt.timetuple().tm_yday
    daylight = _daylight_hours(day_of_year)
    sunrise, sunset = 12.0 - daylight / 2 + 0.6, 12.0 + daylight / 2
    hour = dt.hour + dt.minute / 60
    if hour <= sunrise or hour >= sunset:
        return 0.0
    position = (hour - sunrise) / (sunset - sunrise)
    shape = math.sin(math.pi * position) ** 1.2
    raw = BALKON_MODULE_PEAK_W * shape * weather.cloud_factor(dt) + rng.uniform(-15, 15)
    return round(max(0.0, min(BALKON_INVERTER_CAP_W, raw)), 1)


# --- Heimspeicher --------------------------------------------------------
#
# Zweiter, deutlich größerer Speicher — anders als das unabhängige
# Balkonkraftwerk direkt an die Dachanlage gekoppelt (typisch für ein
# Hybrid-Wechselrichter-Setup): lädt aus dem PV-Überschuss, der sonst
# eingespeist würde, und deckt bei PV-Defizit einen Teil des Netzbezugs,
# statt eigene PV-Leistung zu erzeugen.
HEIM_CAPACITY_KWH = 10.0
HEIM_MAX_CHARGE_W = 3000.0
HEIM_MAX_DISCHARGE_W = 3000.0
HEIM_MIN_SOC = 0.05
# Gleiche Begründung wie BALKON_CHARGE_EFFICIENCY/BALKON_DISCHARGE_EFFICIENCY oben.
HEIM_CHARGE_EFFICIENCY = 0.97
HEIM_DISCHARGE_EFFICIENCY = 0.95


def join_prehistory(prehistory: list[Row], rows: list[Row]) -> list[Row]:
    """Hängt die Vorgeschichte vor die Reihe. Beide Abschnitte erzeugen den Zeitstempel der Nahtstelle (die Zeitschleife
    schließt Anfang und Ende ein); dort gilt der Wert der Reihe, die Vorgeschichte endet davor."""
    if not rows:
        return list(prehistory)
    seam = rows[0][0]
    return [row for row in prehistory if row[0] < seam] + rows


def simulate_household(
    start: datetime, end: datetime, tz: ZoneInfo, rng: random.Random,
    weather: WeatherContext, schedules: dict[str, dict[str, list[ApplianceCycle]]],
    rain_schedule: dict[str, list[ApplianceCycle]],
    counter_seed: dict[str, float] | None = None,
    appliance_seed: dict[str, float] | None = None,
    rain_seed: float = 0.0,
    balkon_seed: dict[str, float] | None = None,
    balkon_heute_seed: tuple[str | None, dict[str, float]] | None = None,
    balkon_online_seed: float = 0.0,
    heim_seed: dict[str, float] | None = None,
    heim_heute_seed: tuple[str | None, dict[str, float]] | None = None,
    heim_online_seed: float = 0.0,
) -> dict[str, list[Row]]:
    """Ein einziger Durchlauf durch den gesamten Zeitraum, der alle
    Leistungs-/Zähler-Entitäten konsistent zueinander erzeugt: die
    Zählerstände integrieren exakt dieselben Werte, die auch als
    Leistungs-Sensoren geschrieben werden, statt unabhängig neu gewürfelt zu
    werden.

    counter_seed/appliance_seed/rain_seed knüpfen beim Fortsetzen einer
    bestehenden Demo-Instanz (--append) an die zuletzt gespeicherten Werte
    an, statt bei jedem Lauf neue Zufalls-Startwerte zu würfeln — sonst
    sähe man beim Fortsetzen einen Zählersprung/-rücksetzer an der
    Anschlussstelle. Fehlt ein Schlüssel (Erstlauf ohne vorhandene Demo-
    Daten), gilt weiterhin der bisherige Zufalls-Startwert."""
    series: dict[str, list[Row]] = {
        "indoor_temp": [], "outdoor_temp": [], "humidity": [], "indoor_humidity": [], "wind": [],
        "load_power": [], "heizung": [], "waschmaschine": [], "spuelmaschine": [], "trockner": [], "wallbox": [],
        "waschmaschine_energie": [], "spuelmaschine_energie": [], "trockner_energie": [], "wallbox_energie": [],
        "waschmaschine_an": [], "spuelmaschine_an": [], "trockner_an": [], "regensensor": [],
        "kuehlschrank": [], "kuehlschrank_energie": [], "herd": [], "herd_energie": [],
        "homeoffice": [], "homeoffice_energie": [], "entertainment": [], "entertainment_energie": [],
        "boiler": [], "boiler_energie": [], "wallbox2": [], "wallbox2_energie": [],
        "werkstatt_energie": [], "werkstatt_kompressor_energie": [],
        "werkstatt_licht_energie": [], "werkstatt_ladestation_energie": [],
        "pv_power": [], "pv_ertrag": [], "stromzaehler_bezug": [], "stromzaehler_einspeisung": [],
        "pv_prognose_rest_heute": [], "pv_prognose_morgen": [], "co2_intensitaet": [],
        "luftdruck": [], "boe": [], "strahlung": [], "niederschlag": [], "outdoor_temp_nord": [],
        "helligkeit_sued": [], "helligkeit_daemmerung": [], "windrichtung": [], "sonnenhoehe": [],
        "heizung_vorlauf": [],
        "waermepumpe_energie": [], "heizstab_energie": [], "konvektoren_energie": [],
        "balkon_pv": [], "balkon_ladeleistung": [], "balkon_entladeleistung": [],
        "balkon_soc_pct": [], "balkon_speicher_stand": [], "balkon_hausabgabe": [],
        "balkon_ertrag_heute": [], "balkon_ertrag_gesamt": [],
        "balkon_geladen_heute": [], "balkon_geladen_gesamt": [],
        "balkon_entladen_heute": [], "balkon_entladen_gesamt": [], "balkon_online": [],
        "heim_ladeleistung": [], "heim_entladeleistung": [], "heim_soc_pct": [], "heim_speicher_stand": [],
        "heim_geladen_heute": [], "heim_geladen_gesamt": [],
        "heim_entladen_heute": [], "heim_entladen_gesamt": [], "heim_online": [],
    }
    counter_seed = counter_seed or {}
    appliance_seed = appliance_seed or {}
    balkon_seed = balkon_seed or {}
    balkon_heute_seed_day, balkon_heute_seed_values = balkon_heute_seed or (None, {})
    heim_seed = heim_seed or {}
    heim_heute_seed_day, heim_heute_seed_values = heim_heute_seed or (None, {})
    step_hours = CONTINUOUS_STEP_MINUTES / 60
    pv_ertrag_total = counter_seed.get("pv_ertrag", rng.uniform(3000, 15000))
    bezug_total = counter_seed.get("bezug", rng.uniform(6000, 20000))
    einspeisung_total = counter_seed.get("einspeisung", rng.uniform(500, 6000))
    waschmaschine_energie_total = counter_seed.get("waschmaschine_energie", rng.uniform(50, 400))
    spuelmaschine_energie_total = counter_seed.get("spuelmaschine_energie", rng.uniform(50, 400))
    trockner_energie_total = counter_seed.get("trockner_energie", rng.uniform(50, 400))
    wallbox_energie_total = counter_seed.get("wallbox_energie", rng.uniform(200, 2500))
    kuehlschrank_energie_total = counter_seed.get("kuehlschrank_energie", rng.uniform(300, 900))
    herd_energie_total = counter_seed.get("herd_energie", rng.uniform(80, 400))
    homeoffice_energie_total = counter_seed.get("homeoffice_energie", rng.uniform(80, 500))
    entertainment_energie_total = counter_seed.get("entertainment_energie", rng.uniform(80, 400))
    boiler_energie_total = counter_seed.get("boiler_energie", rng.uniform(200, 700))
    wallbox2_energie_total = counter_seed.get("wallbox2_energie", rng.uniform(100, 1200))
    werkstatt_kompressor_total = counter_seed.get("werkstatt_kompressor_energie", rng.uniform(20, 120))
    werkstatt_licht_total = counter_seed.get("werkstatt_licht_energie", rng.uniform(20, 120))
    werkstatt_ladestation_total = counter_seed.get("werkstatt_ladestation_energie", rng.uniform(20, 120))
    # Der Zwischenzähler startet über der Summe seiner Geräte, damit sein
    # Stand nie unter deren Stand liegt.
    werkstatt_energie_total = counter_seed.get(
        "werkstatt_energie",
        werkstatt_kompressor_total + werkstatt_licht_total + werkstatt_ladestation_total + rng.uniform(5, 40),
    )
    # Wetterdashboard-Reihen: eigene Zufallsfolge und feste Startwerte (kein rng-Zug), damit die
    # Werte aller früheren Entitäten für denselben Seed unverändert bleiben.
    wetter_rng = random.Random(int(start.timestamp()))
    # Eigener Zufallsstrom für die Helligkeit: die Werte der übrigen Wetterreihen bleiben dadurch unverändert.
    licht_rng = random.Random(int(start.timestamp()) + 1)
    richtung_rng = random.Random(int(start.timestamp()) + 2)
    vorlauf_rng = random.Random(int(start.timestamp()) + 4)  # +3 gehört den Räumen (backfill_rooms)
    vorlauf_c = 24.0  # Vorlauf im Stillstand pendelt um diese Temperatur
    niederschlag_total = counter_seed.get("niederschlag", 842.3)
    waermepumpe_total = counter_seed.get("waermepumpe_energie", 1480.0)
    heizstab_total = counter_seed.get("heizstab_energie", 160.0)
    konvektoren_total = counter_seed.get("konvektoren_energie", 240.0)
    on_state = {
        "waschmaschine": appliance_seed.get("waschmaschine", 0.0),
        "spuelmaschine": appliance_seed.get("spuelmaschine", 0.0),
        "trockner": appliance_seed.get("trockner", 0.0),
    }
    rain_state = rain_seed

    balkon_soc_kwh = balkon_seed.get("soc_kwh", rng.uniform(0.3, 1.6))
    balkon_ertrag_gesamt_total = balkon_seed.get("ertrag_gesamt", rng.uniform(50, 800))
    balkon_geladen_gesamt_total = balkon_seed.get("geladen_gesamt", rng.uniform(60, 900))
    # entladen_gesamt NICHT unabhängig würfeln (früherer Bug): der Startwert
    # lag dadurch teils höher als geladen_gesamt und täuschte rechnerisch
    # einen Wirkungsgrad über 100 % vor. Stattdessen aus dem ableiten, was
    # laut geladen_gesamt und Wirkungsgrad jemals im Speicher war, abzüglich
    # dessen, was aktuell noch drin ist (soc_kwh minus Leerlauf-Reserve).
    balkon_min_kwh = BALKON_CAPACITY_KWH * BALKON_MIN_SOC
    balkon_entladen_gesamt_default = max(0.0, (
        balkon_geladen_gesamt_total * BALKON_CHARGE_EFFICIENCY - (balkon_soc_kwh - balkon_min_kwh)
    ) * BALKON_DISCHARGE_EFFICIENCY)
    balkon_entladen_gesamt_total = balkon_seed.get("entladen_gesamt", balkon_entladen_gesamt_default)
    # Tages-Reset-Zähler knüpfen nur an, wenn der letzte Lauf am selben
    # Kalendertag endete — sonst startet der neue Tag ohnehin bei 0.
    balkon_day = start.date().isoformat()
    if balkon_heute_seed_day == balkon_day:
        balkon_ertrag_heute_total = balkon_heute_seed_values.get("ertrag_heute", 0.0)
        balkon_geladen_heute_total = balkon_heute_seed_values.get("geladen_heute", 0.0)
        balkon_entladen_heute_total = balkon_heute_seed_values.get("entladen_heute", 0.0)
    else:
        balkon_ertrag_heute_total = 0.0
        balkon_geladen_heute_total = 0.0
        balkon_entladen_heute_total = 0.0
    balkon_online_state = balkon_online_seed

    heim_soc_kwh = heim_seed.get("soc_kwh", rng.uniform(2.0, 8.0))
    heim_geladen_gesamt_total = heim_seed.get("geladen_gesamt", rng.uniform(200, 3000))
    # Gleiche Ableitung wie beim Balkonkraftwerk-Speicher oben, statt eines
    # von geladen_gesamt/soc_kwh unabhängigen Zufallswerts.
    heim_min_kwh = HEIM_CAPACITY_KWH * HEIM_MIN_SOC
    heim_entladen_gesamt_default = max(0.0, (
        heim_geladen_gesamt_total * HEIM_CHARGE_EFFICIENCY - (heim_soc_kwh - heim_min_kwh)
    ) * HEIM_DISCHARGE_EFFICIENCY)
    heim_entladen_gesamt_total = heim_seed.get("entladen_gesamt", heim_entladen_gesamt_default)
    heim_day = start.date().isoformat()
    if heim_heute_seed_day == heim_day:
        heim_geladen_heute_total = heim_heute_seed_values.get("geladen_heute", 0.0)
        heim_entladen_heute_total = heim_heute_seed_values.get("entladen_heute", 0.0)
    else:
        heim_geladen_heute_total = 0.0
        heim_entladen_heute_total = 0.0
    heim_online_state = heim_online_seed

    # PV-Prognose: pro Kalendertag einmal geschätzt statt bei jedem Schritt
    # neu — reale Forecast-Sensoren aktualisieren sich auch nur wenige Male
    # am Tag. pv_forecast_next_total (am Vortag für "morgen" geschätzt) wird
    # beim Tageswechsel zu pv_forecast_today_total — die Prognose von gestern
    # für heute ist ja bereits die Prognose, die heute gilt, ohne dass "heute
    # Morgen" nochmal neu geschätzt werden müsste. Bewusst nicht über
    # --append hinweg fortgeführt (siehe docs/demo-data.md, Grenzen): anders
    # als bei Zählern ist ein "Reset" auf einen frischen Tageswert für einen
    # reinen measurement-Sensor unkritisch.
    pv_forecast_today_total = None
    pv_forecast_next_total = None
    pv_forecast_day = None
    pv_actual_today_kwh = 0.0

    for index, dt in enumerate(_time_range(start, end, CONTINUOUS_STEP_MINUTES)):
        ts = dt.timestamp()
        series["indoor_temp"].append((ts, gen_indoor_temp(dt, rng)))
        outdoor_display = round(_outdoor_temp_at(dt, weather) + rng.uniform(-0.4, 0.4), 2)
        series["outdoor_temp"].append((ts, outdoor_display))
        outdoor_humidity = gen_humidity(dt, weather, rng)
        series["humidity"].append((ts, outdoor_humidity))
        series["indoor_humidity"].append((ts, gen_indoor_humidity(dt, outdoor_humidity, rng)))
        wind_now = gen_wind(dt, weather, rng)
        series["wind"].append((ts, wind_now))
        series["boe"].append((ts, gen_gust(wind_now, wetter_rng)))
        series["luftdruck"].append((ts, gen_pressure(dt, weather, wetter_rng)))
        # Zweites Thermometer auf der Nordseite: im Mittel kühler, nachmittags weniger Spitze.
        outdoor_raw = _outdoor_temp_at(dt, weather)
        north_shade = 0.9 + 0.9 * max(0.0, math.sin(2 * math.pi * (dt.hour + dt.minute / 60 - 9) / 24))
        series["outdoor_temp_nord"].append((ts, round(outdoor_raw - north_shade + wetter_rng.uniform(-0.3, 0.3), 2)))

        heizung_w = _heating_power_at(dt, weather, rng)
        vorlauf_c = _flow_temp_at(vorlauf_c, heizung_w, outdoor_raw, vorlauf_rng)
        series["heizung_vorlauf"].append((ts, round(vorlauf_c, 1)))
        waschmaschine_w = _appliance_power_at(schedules["waschmaschine"], WASCHMASCHINE_PROFILE, dt, rng)
        spuelmaschine_w = _appliance_power_at(schedules["spuelmaschine"], SPUELMASCHINE_PROFILE, dt, rng)
        trockner_w = _appliance_power_at(schedules["trockner"], TROCKNER_PROFILE, dt, rng)
        wallbox_w = _appliance_power_at(schedules["wallbox"], WALLBOX_PROFILE, dt, rng)
        kuehlschrank_w = _kuehlschrank_power_at(dt, rng)
        herd_w = _appliance_power_at(schedules["herd"], HERD_PROFILE, dt, rng)
        homeoffice_w = _homeoffice_power_at(dt, rng)
        entertainment_w = _appliance_power_at(schedules["entertainment"], ENTERTAINMENT_PROFILE, dt, rng)
        boiler_w = _boiler_power_at(dt, rng)
        wallbox2_w = _appliance_power_at(schedules["wallbox2"], WALLBOX2_PROFILE, dt, rng)
        werkstatt_kompressor_w = _werkstatt_kompressor_w(dt, rng)
        werkstatt_licht_w = _werkstatt_licht_w(dt, rng)
        werkstatt_ladestation_w = _werkstatt_ladestation_w(dt, rng)
        werkstatt_w = (
            werkstatt_kompressor_w + werkstatt_licht_w + werkstatt_ladestation_w + _werkstatt_rest_w(dt, rng)
        )
        baseline_w = _baseline_load_at(dt, rng)
        load_w = (
            baseline_w + heizung_w + waschmaschine_w + spuelmaschine_w + trockner_w + wallbox_w
            + kuehlschrank_w + herd_w + homeoffice_w + entertainment_w + boiler_w + wallbox2_w
            + werkstatt_w
        )
        pv_w = gen_pv_power(dt, weather, rng)

        series["heizung"].append((ts, round(heizung_w, 1)))
        series["waschmaschine"].append((ts, round(waschmaschine_w, 1)))
        series["spuelmaschine"].append((ts, round(spuelmaschine_w, 1)))
        series["trockner"].append((ts, round(trockner_w, 1)))
        series["wallbox"].append((ts, round(wallbox_w, 1)))
        series["kuehlschrank"].append((ts, round(kuehlschrank_w, 1)))
        series["herd"].append((ts, round(herd_w, 1)))
        series["homeoffice"].append((ts, round(homeoffice_w, 1)))
        series["entertainment"].append((ts, round(entertainment_w, 1)))
        series["boiler"].append((ts, round(boiler_w, 1)))
        series["wallbox2"].append((ts, round(wallbox2_w, 1)))
        series["load_power"].append((ts, round(load_w, 1)))
        series["pv_power"].append((ts, pv_w))
        radiation_now = gen_radiation(pv_w, wetter_rng)
        series["strahlung"].append((ts, radiation_now))
        series["helligkeit_sued"].append((ts, gen_south_lux(radiation_now, licht_rng)))
        series["helligkeit_daemmerung"].append((ts, gen_dawn_lux(dt, weather, licht_rng)))
        series["windrichtung"].append((ts, gen_wind_direction(dt, richtung_rng)))
        series["sonnenhoehe"].append((ts, gen_sun_elevation(dt)))

        series["co2_intensitaet"].append((ts, gen_co2_intensity(dt, weather, rng)))

        day_key = dt.date().isoformat()
        if day_key != pv_forecast_day:
            pv_forecast_day = day_key
            pv_actual_today_kwh = 0.0
            today_cloud = weather.cloud_factor(dt)
            if pv_forecast_next_total is not None:
                pv_forecast_today_total = pv_forecast_next_total
            else:
                today_estimate = max(0.1, min(1.0, today_cloud * rng.uniform(0.85, 1.15)))
                pv_forecast_today_total = pv_forecast_kwh(dt.timetuple().tm_yday, today_estimate)
            tomorrow_ar = max(0.15, min(1.0, 0.7 * today_cloud + 0.3 * rng.uniform(0.15, 1.0)))
            tomorrow_estimate = max(0.1, min(1.0, tomorrow_ar * rng.uniform(0.8, 1.2)))
            tomorrow_doy = (dt + timedelta(days=1)).timetuple().tm_yday
            pv_forecast_next_total = pv_forecast_kwh(tomorrow_doy, tomorrow_estimate)
        pv_actual_today_kwh += (pv_w / 1000) * step_hours
        pv_rest_heute = round(max(0.0, pv_forecast_today_total - pv_actual_today_kwh), 3)

        balkon_pv_w = gen_balkon_pv_power(dt, weather, rng)
        if day_key != balkon_day:
            balkon_day = day_key
            balkon_ertrag_heute_total = 0.0
            balkon_geladen_heute_total = 0.0
            balkon_entladen_heute_total = 0.0

        charge_kwh = 0.0
        discharge_kwh = 0.0
        if balkon_pv_w > 0:
            # geladen_*/entladen_* bilden die gemessene Lade-/Entladeleistung
            # ab, wie ein reales Gerät sie meldet — VOR dem jeweiligen
            # Wirkungsgrad. Der interne Füllstand (balkon_soc_kwh) ändert sich
            # deshalb um weniger (Laden) bzw. mehr (Entladen) als die
            # gemeldete Leistung, sonst würde der Speicher bei vollem
            # Füllstand mehr melden, als noch reinpasst, bzw. beim Entladen
            # mehr rausgeben, als er tatsächlich verliert.
            capacity_left_kwh = max(0.0, BALKON_CAPACITY_KWH - balkon_soc_kwh)
            max_metered_charge_kwh = capacity_left_kwh / BALKON_CHARGE_EFFICIENCY
            charge_kwh = min((balkon_pv_w / 1000) * step_hours, max_metered_charge_kwh)
            balkon_charge_w = charge_kwh / step_hours
            balkon_soc_kwh += charge_kwh * BALKON_CHARGE_EFFICIENCY
            balkon_discharge_w = 0.0
            # Überschuss, sobald der Speicher voll ist, geht direkt raus statt
            # verworfen zu werden — wie bei einem realen Gerät ohne Abregelung.
            balkon_hausabgabe_w = balkon_pv_w - balkon_charge_w
        else:
            balkon_charge_w = 0.0
            min_kwh = BALKON_CAPACITY_KWH * BALKON_MIN_SOC
            if balkon_soc_kwh > min_kwh:
                target_w = max(0.0, BALKON_DISCHARGE_TARGET_W + rng.uniform(-8, 8))
                max_metered_kwh_from_capacity = (balkon_soc_kwh - min_kwh) * BALKON_DISCHARGE_EFFICIENCY
                max_w_from_capacity = max_metered_kwh_from_capacity / step_hours * 1000
                balkon_discharge_w = min(target_w, max_w_from_capacity)
                discharge_kwh = (balkon_discharge_w / 1000) * step_hours
                balkon_soc_kwh -= discharge_kwh / BALKON_DISCHARGE_EFFICIENCY
            else:
                balkon_discharge_w = 0.0
            balkon_hausabgabe_w = balkon_discharge_w

        balkon_ertrag_kwh = (balkon_pv_w / 1000) * step_hours
        balkon_ertrag_gesamt_total += balkon_ertrag_kwh
        balkon_ertrag_heute_total += balkon_ertrag_kwh
        balkon_geladen_gesamt_total += charge_kwh
        balkon_geladen_heute_total += charge_kwh
        balkon_entladen_gesamt_total += discharge_kwh
        balkon_entladen_heute_total += discharge_kwh
        balkon_soc_pct = round(balkon_soc_kwh / BALKON_CAPACITY_KWH * 100, 1)

        series["balkon_pv"].append((ts, round(balkon_pv_w, 1)))
        series["balkon_ladeleistung"].append((ts, round(balkon_charge_w, 1)))
        series["balkon_entladeleistung"].append((ts, round(balkon_discharge_w, 1)))
        series["balkon_hausabgabe"].append((ts, round(balkon_hausabgabe_w, 1)))
        series["balkon_soc_pct"].append((ts, balkon_soc_pct))
        series["balkon_speicher_stand"].append((ts, round(balkon_soc_kwh, 3)))

        balkon_online_now = 1.0 if (balkon_pv_w > 0 or balkon_discharge_w > 0) else 0.0
        if balkon_online_now != balkon_online_state:
            balkon_online_state = balkon_online_now
            series["balkon_online"].append((ts, balkon_online_now))

        if day_key != heim_day:
            heim_day = day_key
            heim_geladen_heute_total = 0.0
            heim_entladen_heute_total = 0.0

        # Anders als das Balkonkraftwerk hat der Heimspeicher keine eigene
        # PV — er hängt am Hybrid-Wechselrichter der Dachanlage und lädt aus
        # deren Überschuss (Restlast nach Abzug der Balkonkraftwerk-
        # Hausabgabe), statt den Rest sofort einzuspeisen.
        net_remaining_load_w = load_w - balkon_hausabgabe_w
        heim_geladen_kwh = 0.0
        heim_entladen_kwh = 0.0
        if pv_w > net_remaining_load_w:
            # Wirkungsgrad-Aufteilung wie beim Balkonkraftwerk-Speicher oben:
            # heim_geladen_kwh ist die gemeldete (Vor-Wirkungsgrad-)
            # Ladeleistung, heim_soc_kwh die tatsächliche Füllstandsänderung.
            surplus_w = pv_w - net_remaining_load_w
            heim_capacity_left_kwh = max(0.0, HEIM_CAPACITY_KWH - heim_soc_kwh)
            heim_max_metered_charge_kwh = heim_capacity_left_kwh / HEIM_CHARGE_EFFICIENCY
            heim_charge_w = min(surplus_w, HEIM_MAX_CHARGE_W, heim_max_metered_charge_kwh / step_hours * 1000)
            heim_geladen_kwh = (heim_charge_w / 1000) * step_hours
            heim_soc_kwh += heim_geladen_kwh * HEIM_CHARGE_EFFICIENCY
            heim_discharge_w = 0.0
        else:
            deficit_w = net_remaining_load_w - pv_w
            heim_charge_w = 0.0
            heim_min_kwh = HEIM_CAPACITY_KWH * HEIM_MIN_SOC
            heim_available_metered_kwh = max(0.0, heim_soc_kwh - heim_min_kwh) * HEIM_DISCHARGE_EFFICIENCY
            heim_discharge_w = min(deficit_w, HEIM_MAX_DISCHARGE_W, heim_available_metered_kwh / step_hours * 1000)
            heim_entladen_kwh = (heim_discharge_w / 1000) * step_hours
            heim_soc_kwh -= heim_entladen_kwh / HEIM_DISCHARGE_EFFICIENCY

        heim_geladen_gesamt_total += heim_geladen_kwh
        heim_geladen_heute_total += heim_geladen_kwh
        heim_entladen_gesamt_total += heim_entladen_kwh
        heim_entladen_heute_total += heim_entladen_kwh
        heim_soc_pct = round(heim_soc_kwh / HEIM_CAPACITY_KWH * 100, 1)

        series["heim_ladeleistung"].append((ts, round(heim_charge_w, 1)))
        series["heim_entladeleistung"].append((ts, round(heim_discharge_w, 1)))
        series["heim_soc_pct"].append((ts, heim_soc_pct))
        series["heim_speicher_stand"].append((ts, round(heim_soc_kwh, 3)))

        heim_online_now = 1.0 if (heim_charge_w > 0 or heim_discharge_w > 0) else 0.0
        if heim_online_now != heim_online_state:
            heim_online_state = heim_online_now
            series["heim_online"].append((ts, heim_online_now))

        # Bool-Sensoren als reine Übergänge (wie ein reales binary_sensor,
        # das nur bei Zustandswechsel meldet) statt eines Werts pro Schritt.
        for key, watts in (("waschmaschine", waschmaschine_w), ("spuelmaschine", spuelmaschine_w), ("trockner", trockner_w)):
            new_state = 1.0 if watts > 0 else 0.0
            if new_state != on_state[key]:
                on_state[key] = new_state
                series[f"{key}_an"].append((ts, new_state))
        rain_now = 1.0 if _rain_active(rain_schedule.get(dt.date().isoformat(), ()), dt) else 0.0
        if rain_now != rain_state:
            rain_state = rain_now
            series["regensensor"].append((ts, rain_now))

        niederschlag_total += _rain_intensity_mm_h(rain_schedule.get(dt.date().isoformat(), ()), dt) * step_hours
        # Heizung auf drei Zähler verteilt: Wärmepumpe trägt den Großteil, der Heizstab springt nur
        # bei Frost ein, die Konvektoren (Bad, Übergangszeit) bekommen den Rest.
        stab_share = 0.18 if outdoor_raw < 0.0 else 0.0
        waermepumpe_total += (heizung_w * 0.72 / 1000) * step_hours
        heizstab_total += (heizung_w * stab_share / 1000) * step_hours
        konvektoren_total += (heizung_w * (0.28 - stab_share) / 1000) * step_hours
        pv_ertrag_total += (pv_w / 1000) * step_hours
        # Balkonkraftwerk-Hausabgabe mindert wie im echten Netzanschluss den
        # Bezug, ohne eigenen Zähler/eigene Einspeisevergütung zu haben. Der
        # Heimspeicher hängt dagegen direkt am Hauptzähler: Laden entzieht
        # dem Netz Überschuss, der sonst eingespeist würde (erhöht grid_flow
        # Richtung Bezug/weniger Einspeisung), Entladen deckt Bezug ab
        # (senkt grid_flow) — beides bereits in heim_charge_w/heim_discharge_w
        # berücksichtigt, siehe deren Herleitung aus net_remaining_load_w oben.
        grid_flow_w = load_w - pv_w - balkon_hausabgabe_w + heim_charge_w - heim_discharge_w
        if grid_flow_w > 0:
            bezug_total += (grid_flow_w / 1000) * step_hours
        else:
            einspeisung_total += (-grid_flow_w / 1000) * step_hours
        waschmaschine_energie_total += (waschmaschine_w / 1000) * step_hours
        spuelmaschine_energie_total += (spuelmaschine_w / 1000) * step_hours
        trockner_energie_total += (trockner_w / 1000) * step_hours
        wallbox_energie_total += (wallbox_w / 1000) * step_hours
        kuehlschrank_energie_total += (kuehlschrank_w / 1000) * step_hours
        herd_energie_total += (herd_w / 1000) * step_hours
        homeoffice_energie_total += (homeoffice_w / 1000) * step_hours
        entertainment_energie_total += (entertainment_w / 1000) * step_hours
        boiler_energie_total += (boiler_w / 1000) * step_hours
        wallbox2_energie_total += (wallbox2_w / 1000) * step_hours
        werkstatt_kompressor_total += (werkstatt_kompressor_w / 1000) * step_hours
        werkstatt_licht_total += (werkstatt_licht_w / 1000) * step_hours
        werkstatt_ladestation_total += (werkstatt_ladestation_w / 1000) * step_hours
        werkstatt_energie_total += (werkstatt_w / 1000) * step_hours

        if index % COUNTER_EVERY_N == 0:
            series["niederschlag"].append((ts, round(niederschlag_total, 1)))
            series["waermepumpe_energie"].append((ts, round(waermepumpe_total, 3)))
            series["heizstab_energie"].append((ts, round(heizstab_total, 3)))
            series["konvektoren_energie"].append((ts, round(konvektoren_total, 3)))
            series["pv_ertrag"].append((ts, round(pv_ertrag_total, 3)))
            series["stromzaehler_bezug"].append((ts, round(bezug_total, 3)))
            series["stromzaehler_einspeisung"].append((ts, round(einspeisung_total, 3)))
            series["waschmaschine_energie"].append((ts, round(waschmaschine_energie_total, 3)))
            series["spuelmaschine_energie"].append((ts, round(spuelmaschine_energie_total, 3)))
            series["trockner_energie"].append((ts, round(trockner_energie_total, 3)))
            series["wallbox_energie"].append((ts, round(wallbox_energie_total, 3)))
            series["kuehlschrank_energie"].append((ts, round(kuehlschrank_energie_total, 3)))
            series["herd_energie"].append((ts, round(herd_energie_total, 3)))
            series["homeoffice_energie"].append((ts, round(homeoffice_energie_total, 3)))
            series["entertainment_energie"].append((ts, round(entertainment_energie_total, 3)))
            series["boiler_energie"].append((ts, round(boiler_energie_total, 3)))
            series["wallbox2_energie"].append((ts, round(wallbox2_energie_total, 3)))
            series["werkstatt_energie"].append((ts, round(werkstatt_energie_total, 3)))
            series["werkstatt_kompressor_energie"].append((ts, round(werkstatt_kompressor_total, 3)))
            series["werkstatt_licht_energie"].append((ts, round(werkstatt_licht_total, 3)))
            series["werkstatt_ladestation_energie"].append((ts, round(werkstatt_ladestation_total, 3)))
            series["balkon_ertrag_gesamt"].append((ts, round(balkon_ertrag_gesamt_total, 3)))
            series["balkon_ertrag_heute"].append((ts, round(balkon_ertrag_heute_total, 3)))
            series["balkon_geladen_gesamt"].append((ts, round(balkon_geladen_gesamt_total, 3)))
            series["balkon_geladen_heute"].append((ts, round(balkon_geladen_heute_total, 3)))
            series["balkon_entladen_gesamt"].append((ts, round(balkon_entladen_gesamt_total, 3)))
            series["balkon_entladen_heute"].append((ts, round(balkon_entladen_heute_total, 3)))
            series["pv_prognose_rest_heute"].append((ts, pv_rest_heute))
            series["pv_prognose_morgen"].append((ts, round(pv_forecast_next_total, 3)))
            series["heim_geladen_gesamt"].append((ts, round(heim_geladen_gesamt_total, 3)))
            series["heim_geladen_heute"].append((ts, round(heim_geladen_heute_total, 3)))
            series["heim_entladen_gesamt"].append((ts, round(heim_entladen_gesamt_total, 3)))
            series["heim_entladen_heute"].append((ts, round(heim_entladen_heute_total, 3)))

    return series


def gen_constant_series(start: datetime, end: datetime, step_minutes: int, value: float) -> list[Row]:
    """Für reine Konfigurations-/Kennzahl-Sensoren wie Speicherkapazitäten,
    die sich nicht über die Zeit ändern, aber wie alle anderen Demo-
    Entitäten trotzdem eine durchgehende Historie erhalten sollen."""
    return [(dt.timestamp(), value) for dt in _time_range(start, end, step_minutes)]


def gen_water_counter(start: datetime, end: datetime, rng: random.Random, start_total: float | None = None) -> list[Row]:
    rows: list[Row] = []
    total = start_total if start_total is not None else rng.uniform(120, 600)
    for dt in _time_range(start, end, COUNTER_STEP_MINUTES):
        hour = dt.hour
        active_hours = 6 <= hour <= 23
        if active_hours and rng.random() < 0.35:
            total += rng.uniform(0.004, 0.045)
        rows.append((dt.timestamp(), round(total, 3)))
    return rows


# Bewusst relativ zu "jetzt" statt zu einem festen Kalenderdatum — bei jedem
# Neuaufbau (auch Monate später) soll die Alt-Entität weiterhin "vor kurzem
# aufgehört" wirken, nicht irgendwann in der fernen Vergangenheit stecken
# bleiben. 15 Tage Überlappung, damit die Migrations-Vorschau ("bereits im
# Ziel vorhanden") an einer frischen Demo-Instanz sofort etwas zu zeigen hat.
MIGRATION_OLD_STOP_DAYS_BEFORE_NOW = 45
MIGRATION_NEW_START_DAYS_BEFORE_NOW = 60

# Nachträgliches Befüllen bei --append: run_generation() übergibt den
# Generatoren unten normalerweise den knappen Ergänzungszeitraum (start liegt
# dann selbst schon nahe "jetzt") — zu knapp für die Migrationstest-Paare,
# die einige Jahre Vorgeschichte zeigen sollen. run_generation() übergibt
# ihnen deshalb bei JEDEM --append-Lauf stattdessen diesen weit
# zurückliegenden Start (siehe dort: die Paare werden davor komplett
# zurückgesetzt, kein einmaliger Sonderfall mehr, sondern jedes Mal).
MIGRATION_BACKFILL_DAYS = 1095

# Beide Migrationstest-Paare (siehe DEMO_ENTITIES) — run_generation() setzt
# genau diese Entitäten bei jedem --append-Lauf komplett zurück, statt sie
# (wie den Rest der Demo-Daten) nur zu ergänzen; siehe dort für den Grund
# (wiederholtes Testen der Migrations-Funktion, ohne einen vollen --clean-
# Lauf zu brauchen).
MIGRATION_TEST_ENTITY_IDS = (
    "sensor.demo_migration_alt_stromverbrauch",
    "sensor.demo_migration_stromverbrauch",
    "sensor.demo_migration2_alt_stromverbrauch",
    "sensor.demo_migration2_stromverbrauch",
)


def gen_migration_old_counter(start: datetime, now: datetime, rng: random.Random) -> list[Row]:
    """Zählerstand der "alten" Migrationstest-Entität — läuft von start bis
    MIGRATION_OLD_STOP_DAYS_BEFORE_NOW vor now, dann nie wieder. Braucht keinen
    Startwert-Seed wie gen_water_counter(): bei einem --append-Lauf liegt der
    übergebene start bereits nach diesem Stichtag, die Funktion liefert dann
    von selbst eine leere Liste — genau das gewünschte Verhalten für ein Gerät,
    das aufgehört hat zu senden."""
    stop = now - timedelta(days=MIGRATION_OLD_STOP_DAYS_BEFORE_NOW)
    if stop <= start:
        return []
    rows: list[Row] = []
    total = 0.0
    for dt in _time_range(start, stop, COUNTER_STEP_MINUTES):
        total += rng.uniform(0.05, 0.35)
        rows.append((dt.timestamp(), round(total, 3)))
    return rows


def gen_migration_new_counter(
    start: datetime, now: datetime, rng: random.Random, start_total: float | None = None
) -> list[Row]:
    """Zählerstand der "neuen" Migrationstest-Entität — beginnt
    MIGRATION_NEW_START_DAYS_BEFORE_NOW vor now (überlappt die alte Entität
    bewusst um 15 Tage) und läuft seither durchgehend bis now weiter."""
    activation = now - timedelta(days=MIGRATION_NEW_START_DAYS_BEFORE_NOW)
    range_start = max(start, activation)
    if range_start >= now:
        return []
    rows: list[Row] = []
    total = start_total if start_total is not None else 0.0
    for dt in _time_range(range_start, now, COUNTER_STEP_MINUTES):
        total += rng.uniform(0.05, 0.35)
        rows.append((dt.timestamp(), round(total, 3)))
    return rows


def gen_migration2_old_counter(start: datetime, now: datetime, rng: random.Random) -> list[Row]:
    """Wie gen_migration_old_counter(), für das zweite Migrationstest-Paar
    (kWh vs. Wh, siehe DEMO_ENTITIES) — dieselbe Zeitlogik in eigener
    Funktion statt eines Parameters an der bestehenden, weil künftige
    Anpassungen an einem der beiden Paare (z. B. andere Werte-Größenordnung)
    sonst leicht versehentlich auch das jeweils andere träfen."""
    stop = now - timedelta(days=MIGRATION_OLD_STOP_DAYS_BEFORE_NOW)
    if stop <= start:
        return []
    rows: list[Row] = []
    total = 0.0
    for dt in _time_range(start, stop, COUNTER_STEP_MINUTES):
        total += rng.uniform(0.05, 0.35)
        rows.append((dt.timestamp(), round(total, 3)))
    return rows


def gen_migration2_new_counter(
    start: datetime, now: datetime, rng: random.Random, start_total: float | None = None
) -> list[Row]:
    """Wie gen_migration_new_counter(), aber in Wh statt kWh — ×1000 größere
    Schrittweite, damit die Zahlen zur deklarierten Einheit passen (ein
    Zähler zeigt in Wh vierstellige, nicht einstellige Werte), nicht nur ein
    anderes Einheiten-Label an identischen kleinen Zahlen. Genau dieses
    Verhältnis macht den Umrechnungsfaktor beim Migrieren dieses Paars
    testbar (kWh → Wh entspricht Faktor 1000, siehe migrate-factor-input in
    _entity_migrate_preview.html)."""
    activation = now - timedelta(days=MIGRATION_NEW_START_DAYS_BEFORE_NOW)
    range_start = max(start, activation)
    if range_start >= now:
        return []
    rows: list[Row] = []
    total = start_total if start_total is not None else 0.0
    for dt in _time_range(range_start, now, COUNTER_STEP_MINUTES):
        total += rng.uniform(50.0, 350.0)
        rows.append((dt.timestamp(), round(total, 1)))
    return rows


def gen_presence(start: datetime, end: datetime, rng: random.Random, start_state: float | None = None) -> list[Row]:
    def prob_home(hour: int) -> float:
        if 0 <= hour < 7:
            return 0.95
        if 7 <= hour < 8:
            return 0.6
        if 8 <= hour < 16:
            return 0.15
        if 16 <= hour < 17:
            return 0.5
        return 0.9

    rows: list[Row] = []
    state = start_state if start_state is not None else 1.0
    recheck_prob = 0.12  # pro Schritt geprüft, nicht bei jedem Schritt neu gewürfelt
    for dt in _time_range(start, end, PRESENCE_STEP_MINUTES):
        if rng.random() < recheck_prob:
            state = 1.0 if rng.random() < prob_home(dt.hour) else 0.0
        if not rows or rows[-1][1] != state:
            rows.append((dt.timestamp(), state))
    return rows


# --- Zustands-Entitäten -------------------------------------------------------
#
# Werte sind Zustandsindizes (Position in DemoEntity.states), geschrieben nur
# bei einem Wechsel — wie die Integration Text-Zustände überträgt.


def _state_rows(events: list[Row], start: datetime, end: datetime) -> list[Row]:
    """Sortiert, kappt auf [start, end) und lässt Wiederholungen desselben
    Zustands weg."""
    rows: list[Row] = []
    for ts, value in sorted(events):
        if not start.timestamp() <= ts < end.timestamp():
            continue
        if rows and rows[-1][1] == value:
            continue
        rows.append((ts, value))
    return rows


def gen_saugroboter_status(start: datetime, end: datetime, rng: random.Random) -> list[Row]:
    """Saugroboter: an Werktagen ein Lauf am Vormittag (niemand zu Hause),
    samstags manchmal; Saugen, oft Wischen, ab und zu ein Fehler mit Pause,
    dann Rückkehr zur Station. Selten nachts kurz nicht verfügbar (WLAN)."""
    docked, cleaning, mopping, returning, paused, error = range(6)
    events: list[Row] = [(start.timestamp(), float(docked))]
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end:
        weekday = day.weekday()
        if rng.random() < 0.04:
            t = (day + timedelta(hours=1 + rng.random() * 4)).timestamp()
            events += [(t, float(STATE_UNAVAILABLE_INDEX)), (t + (10 + rng.random() * 30) * 60, float(docked))]
        if weekday < 5 or (weekday == 5 and rng.random() < 0.4):
            t = (day + timedelta(hours=9.5 + rng.random() * 1.5)).timestamp()
            events.append((t, float(cleaning)))
            t += (35 + rng.random() * 35) * 60
            if rng.random() < 0.12:
                events.append((t, float(error)))
                t += (3 + rng.random() * 10) * 60
                events.append((t, float(paused)))
                t += (5 + rng.random() * 20) * 60
                events.append((t, float(cleaning)))
                t += (5 + rng.random() * 15) * 60
            if rng.random() < 0.6:
                events.append((t, float(mopping)))
                t += (15 + rng.random() * 20) * 60
            events.append((t, float(returning)))
            events.append((t + (2 + rng.random() * 4) * 60, float(docked)))
        day += timedelta(days=1)
    return _state_rows(events, start, end)


def gen_waschmaschine_programm(
    start: datetime, end: datetime, an_rows: list[Row], rng: random.Random
) -> list[Row]:
    """Aus den Waschzyklen der Haushaltssimulation (binary_sensor ..._an)
    abgeleitet: beim Start ein Programm, beim Ende "Fertig", bis jemand die
    Tür öffnet (20–120 min) "Aus"."""
    off, finished = 0, 5
    programs = (1, 1, 2, 2, 2, 3, 4)  # Baumwolle 60, Eco 40-60, Pflegeleicht, Kurz 30
    events: list[Row] = [(start.timestamp(), float(off))]
    next_on = [ts for ts, value in an_rows if value >= 0.5]
    for ts, value in an_rows:
        if value >= 0.5:
            events.append((ts, float(rng.choice(programs))))
        else:
            events.append((ts, float(finished)))
            door = ts + (20 + rng.random() * 100) * 60
            if not any(ts < on <= door for on in next_on):
                events.append((door, float(off)))
    return _state_rows(events, start, end)


def gen_heizung_betrieb(start: datetime, end: datetime, heizung_rows: list[Row]) -> list[Row]:
    """Aus der simulierten Heizleistung abgeleitet: Mai bis September "Aus",
    sonst "Heizen" bei Leistung, "Leerlauf" ohne."""
    off, idle, heating = 0, 1, 2
    events: list[Row] = []
    for ts, watts in heizung_rows:
        month = datetime.fromtimestamp(ts, start.tzinfo).month
        state = off if 5 <= month <= 9 else (heating if watts > 50 else idle)
        events.append((ts, float(state)))
    return _state_rows(events, start, end)


def _value_at(times: list[float], values: list[float], ts: float, default: float) -> float:
    """Letzter Wert bis ``ts`` einer sortierten Reihe; davor ``default``."""
    position = bisect.bisect_right(times, ts) - 1
    return values[position] if position >= 0 else default


def _rain_intervals(rain_rows: list[Row], end_ts: float) -> list[tuple[float, float]]:
    """Zeiträume, in denen der Regensensor an war, aus seinen Wechseln."""
    intervals: list[tuple[float, float]] = []
    began: float | None = None
    for ts, value in sorted(rain_rows):
        if value >= 0.5 and began is None:
            began = ts
        elif value < 0.5 and began is not None:
            intervals.append((began, ts))
            began = None
    if began is not None:
        intervals.append((began, end_ts))
    return intervals


def gen_wetterzustand(
    temp_rows: list[Row], rain_rows: list[Row], radiation_rows: list[Row], humidity_rows: list[Row],
    start: datetime, end: datetime, rng: random.Random,
) -> list[Row]:
    """Wetterzustand wie eine Wetter-Entität, abgeleitet aus der Simulation (nur bei einem Wechsel geschrieben).

    Niederschlag: Während der Regensensor an ist, nennt der Zustand die Art nach der Außentemperatur (Schnee bis
    −0,5 °C, dazwischen Schneeregen, darüber Regen; selten Hagel oder Gewitter bei Wärme, Starkregen bei langem Regen).
    Er hinkt dem Sensor wie bei echten Anbietern hinterher (meist ein paar Minuten, manchmal eine halbe Stunde), damit
    auch der Rückfall der Wetterlage vorkommt. Ohne Niederschlag stündlich nach Strahlung und Luftfeuchte: sonnig,
    teils bewölkt, bewölkt, Nebel, nachts klar. Selten nicht verfügbar (Ausfall des Anbieters)."""
    if not temp_rows:
        return []
    start_ts, end_ts = start.timestamp(), end.timestamp()
    temp_t, temp_v = [r[0] for r in temp_rows], [r[1] for r in temp_rows]
    rad_t, rad_v = [r[0] for r in radiation_rows], [r[1] for r in radiation_rows]
    hum_t, hum_v = [r[0] for r in humidity_rows], [r[1] for r in humidity_rows]

    precipitation: list[tuple[float, float, int]] = []
    for began, ended in _rain_intervals(rain_rows, end_ts):
        lag = (25 + rng.random() * 20) * 60 if rng.random() < 0.15 else (2 + rng.random() * 10) * 60
        shifted_start = began + lag
        shifted_end = max(shifted_start + 300, ended + rng.random() * 20 * 60)
        temperature = _value_at(temp_t, temp_v, (began + ended) / 2, 8.0)
        hours = (ended - began) / 3600
        if temperature <= -0.5:
            kind = "snowy"
        elif temperature <= 1.5:
            kind = rng.choices(("snowy-rainy", "snowy", "rainy"), (0.7, 0.2, 0.1))[0]
        elif temperature <= 4:
            kind = rng.choices(("rainy", "snowy-rainy"), (0.85, 0.15))[0]
        elif temperature >= 12 and hours < 0.7 and rng.random() < 0.25:
            kind = rng.choice(("hail", "lightning-rainy", "lightning-rainy"))
        elif hours > 2 and rng.random() < 0.3:
            kind = "pouring"
        else:
            kind = "rainy"
        precipitation.append((shifted_start, shifted_end, WETTERZUSTAND_INDEX[kind]))
    precipitation.sort()

    # Sonnenauf- und -untergang je Tag aus der Strahlung: Grundlage für die Bewölkung nach Tageszeit.
    daylight: dict[str, list[float]] = {}
    for ts, value in radiation_rows:
        if value > 5:
            day = datetime.fromtimestamp(ts, start.tzinfo).strftime("%Y-%m-%d")
            span = daylight.setdefault(day, [ts, ts])
            span[1] = ts

    def sky(ts: float) -> int:
        local = datetime.fromtimestamp(ts, start.tzinfo)
        radiation = _value_at(rad_t, rad_v, ts, 0.0)
        humidity = _value_at(hum_t, hum_v, ts, 70.0)
        span = daylight.get(local.strftime("%Y-%m-%d"))
        if radiation <= 5 or span is None or span[1] <= span[0]:
            if humidity >= 96:
                return WETTERZUSTAND_INDEX["fog"]
            return WETTERZUSTAND_INDEX["clear-night" if humidity < 82 else "cloudy"]
        if humidity >= 98 and radiation < 120:
            return WETTERZUSTAND_INDEX["fog"]
        clear_max = 575 + 275 * math.cos(2 * math.pi * (local.timetuple().tm_yday - 172) / 365)
        shape = max(0.2, math.sin(math.pi * (ts - span[0]) / (span[1] - span[0])))
        share = radiation / (clear_max * shape)
        if share >= 0.6:
            return WETTERZUSTAND_INDEX["sunny"]
        return WETTERZUSTAND_INDEX["partlycloudy" if share >= 0.3 else "cloudy"]

    marks = set()
    hour = start.replace(minute=0, second=0, microsecond=0)
    while hour.timestamp() < end_ts:
        marks.add(hour.timestamp())
        hour += timedelta(hours=1)
    for began, ended, _kind in precipitation:
        marks.update((began, ended))
    outages: list[tuple[float, float]] = []
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end:
        if rng.random() < 0.015:
            began = (day + timedelta(hours=rng.random() * 23)).timestamp()
            outages.append((began, began + (20 + rng.random() * 60) * 60))
        day += timedelta(days=1)
    for began, ended in outages:
        marks.update((began, ended))

    events: list[Row] = [(start_ts, float(sky(start_ts)))]
    for ts in sorted(marks):
        if not start_ts <= ts < end_ts:
            continue
        if any(began <= ts < ended for began, ended in outages):
            events.append((ts, float(STATE_UNAVAILABLE_INDEX)))
            continue
        kind = next((index for began, ended, index in precipitation if began <= ts < ended), None)
        events.append((ts, float(kind if kind is not None else sky(ts))))
    return _state_rows(events, start, end)


def month_start(dt: datetime) -> datetime:
    return dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


# --- Sporadische Datenqualitätsprobleme --------------------------------------
#
# Ohne diese Nachbearbeitung liefert simulate_household() so gut wie nie
# exakte Zeitstempel-Duplikate oder eine längere Folge gerundet gleicher
# Werte (Rauschterme sorgen fast immer für minimale Abweichungen) — eine
# frische Demo-Instanz hätte für die "Bereinigen"-Werkzeuge im Reiter "Werte
# bearbeiten" (Duplikate entfernen, Wiederholungen verdichten) damit so gut
# wie nie etwas zu tun. Bewusst GERINGE, pro Entität geprüfte
# Wahrscheinlichkeiten (nicht pro Zeile): beide Werkzeuge sollen an einer
# typischen Demo-Instanz etwas zu tun bekommen, ohne dass die Historie
# insgesamt unrealistisch fehlerhaft wirkt.
DUPLICATE_CHANCE = 0.12
DUPLICATE_BURST_RANGE = (1, 3)
STUCK_CHANCE = 0.18
STUCK_RUN_STEPS_RANGE = (3, 14)  # bei 5-Minuten-Schritten ~15-70 Minuten "eingefroren"
STUCK_BURST_RANGE = (1, 2)


def inject_data_quality_issues(
    entity: DemoEntity, rows: list[Row], rng: random.Random, month_boundary_ts: float
) -> list[Row]:
    """Streut sporadisch Zeitstempel-Duplikate und "eingefrorene" (gerundet
    gleiche) Folgewert-Serien in eine bereits fertig simulierte Zeitreihe ein.

    Bewusst als Nachbearbeitung der fertigen (ts, value)-Liste, NICHT in
    simulate_household() selbst: die dort laufenden Zählerstände/
    Speicherfüllstände dürfen durch rein auf der Anzeige sichtbare
    Duplikate/Einfrierungen nicht beeinflusst werden — sonst zeigte z. B. ein
    eingefrorener Zählerwert beim nächsten Schritt einen Sprung zurück auf
    den "eigentlich" simulierten Wert. Als Post-Processing bleibt die
    zugrunde liegende Simulation unverändert, nur die AUSGABE bekommt
    zusätzliche Zeilen bzw. an einzelnen Stellen abweichende Werte.

    Wirkt nur auf sensor-Entitäten: binary_sensor/device_tracker schreiben
    in simulate_household()/gen_presence() ohnehin nur bei Zustandswechsel
    (siehe dortiger Kommentar) — ein künstliches Duplikat oder ein
    "eingefrorener" Folgewert wäre dort kein realistisches Sensor-Verhalten,
    sondern nur ein Bruch der eigenen Transitions-Logik.
    """
    if entity.domain != "sensor" or entity.states is not None or len(rows) < 20:
        return rows
    if entity.entity_id == DYNAMIC_PRICE_ENTITY_ID:
        return rows  # ein Tarif-Helfer liefert keine Duplikate und kein Einfrieren

    result = list(rows)

    # Zeitstempel-Duplikate NUR vor dem laufenden Kalendermonat einfügen:
    # import_rows() (symcon_import.py) zieht innerhalb EINES Imports mehrere
    # Zeilen mit gleichem Zeitstempel zusammen, sobald der betroffene Monat
    # schon Daten hat (_new_rows_for_merge()/_new_rows_for_archive(), wegen
    # überlappender --append-Läufe nötig) — nur ein brandneuer, noch
    # unbeschriebener Monat (to_import-Zweig in import_rows()) übernimmt
    # beide Vorkommen unverändert. Der laufende Monat hat (außer bei einer
    # brandneuen Instanz) praktisch immer schon Daten, ein hier eingefügtes
    # Duplikat käme dort also nie tatsächlich an.
    duplicate_eligible_end = sum(1 for ts, _value in result if ts < month_boundary_ts)
    if duplicate_eligible_end >= 2 and rng.random() < DUPLICATE_CHANCE:
        for _ in range(rng.randint(*DUPLICATE_BURST_RANGE)):
            idx = rng.randrange(1, duplicate_eligible_end)
            result.insert(idx + 1, result[idx])
            duplicate_eligible_end += 1

    # "Eingefrorene" Folgewerte sind von der obigen Einschränkung NICHT
    # betroffen: jede Zeile behält ihren eigenen, echten (weiterhin
    # eindeutigen) Zeitstempel, nur ihr Wert wird überschrieben — die
    # Zeitstempel-Deduplizierung oben greift hier nicht. Funktioniert daher
    # überall, auch im laufenden Monat bzw. bei --append.
    if len(result) >= 20 and rng.random() < STUCK_CHANCE:
        for _ in range(rng.randint(*STUCK_BURST_RANGE)):
            run_len = rng.randint(*STUCK_RUN_STEPS_RANGE)
            if len(result) < run_len + 2:
                continue
            start = rng.randrange(0, len(result) - run_len)
            frozen_value = result[start][1]
            for offset in range(1, run_len + 1):
                ts, _value = result[start + offset]
                result[start + offset] = (ts, frozen_value)

    return result


# Ungewollte Zählerrückgänge (Testfall für Reset-/Rückgang-Erkennung), je
# Entität alle ``every_days`` Tage. Zwei Muster:
#   "glitch": der Zählerstand fällt für ``steps`` Messpunkte um ``depth``
#     unter den simulierten Wert und springt danach auf die korrekte Linie
#     zurück (typischer Sensor-Aussetzer → "Vermutlich Fehlwert").
#   "reset":  der Zählerstand fällt um ``depth`` und BLEIBT niedriger (alle
#     Folgewerte verschoben, wie nach Zählertausch/Reset → "Vermutlich Reset
#     oder Zählertausch"). Bei --append läuft die Simulation vom gespeicherten
#     (bereits niedrigeren) Endwert weiter, der Versatz bleibt also erhalten.
# Zeitpunkt, Tiefe und Dauer leiten sich allein aus der Tagesnummer ab — kein
# rng-Verbrauch, damit alle übrigen Demo-Daten unverändert bleiben, und
# --append-Läufe erzeugen dieselben Rückgänge. Die Intervalle sind teilerfremd,
# damit die Rückgänge der Entitäten nicht am selben Tag auftreten.
@dataclass(frozen=True)
class CounterDipSpec:
    every_days: int
    depth: tuple[float, float]
    mode: str  # "glitch" | "reset"
    steps: tuple[int, int] = (2, 4)


COUNTER_DIPS: dict[str, CounterDipSpec] = {
    "sensor.demo_boiler_energie": CounterDipSpec(9, (0.4, 2.5), "glitch"),
    "sensor.demo_wallbox_energie": CounterDipSpec(25, (5.0, 30.0), "reset"),
    "sensor.demo_wasserzaehler": CounterDipSpec(17, (0.01, 0.05), "glitch"),
}


def inject_counter_dips(entity: DemoEntity, rows: list[Row]) -> list[Row]:
    spec = COUNTER_DIPS.get(entity.entity_id)
    if spec is None or len(rows) < 20:
        return rows
    result = list(rows)
    offset = 0.0
    last_day = None
    for i, (ts, _value) in enumerate(rows):
        day = int(ts // 86400)
        if day != last_day and day % spec.every_days == 0 and (ts % 86400) >= (8 + day % 13) * 3600:
            last_day = day
            depth = spec.depth[0] + (day * 7 % 100) / 100 * (spec.depth[1] - spec.depth[0])
            if spec.mode == "reset":
                offset += depth
            else:
                steps = spec.steps[0] + day % (spec.steps[1] - spec.steps[0] + 1)
                for j in range(i, min(i + steps, len(rows))):
                    result[j] = (rows[j][0], round(max(rows[j][1] - depth, 0.0), 3))
        if offset:
            ts_i, value_i = result[i]
            result[i] = (ts_i, round(max(value_i - offset, 0.0), 3))
    return result


# Sprache der laufenden Erzeugung für die Lesehelfer unten (sie bekommen nur die deutschen IDs).
_run_language: contextvars.ContextVar[str] = contextvars.ContextVar("demo_language", default=SOURCE_LANGUAGE)


def localized_id(entity_id: str, language: str = SOURCE_LANGUAGE) -> str:
    """entity_id in der Sprache des Demo-Datensatzes: Deutsch wie im Code, sonst der Slug des übersetzten
    Namens (``sensor.demo_living_room_temperature``) — die Domain bleibt."""
    if language == SOURCE_LANGUAGE:
        return entity_id
    domain = entity_id.split(".", 1)[0]
    name = next(e.friendly_name for e in DEMO_ENTITIES if e.entity_id == entity_id)
    # Akzente abbauen statt verwerfen: „Démo Réfrigérateur“ → demo_refrigerateur, nicht d_mo_r_frig_rateur.
    plain = "".join(c for c in unicodedata.normalize("NFKD", translate(name, language)) if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")
    return f"{domain}.{slug}"


def write_entity(
    data_dir: Path, index: Index, tz: ZoneInfo, entity: DemoEntity, rows: list[Row], language: str = SOURCE_LANGUAGE,
) -> None:
    entity_id = localized_id(entity.entity_id, language)
    index.get_or_create_entity(
        entity_id, entity.domain, entity.state_class, entity.unit,
        friendly_name=translate(entity.friendly_name, language),
        state=entity.states is not None,
    )
    if entity.states is not None:
        # Zuordnung vor den Werten anlegen, in der Reihenfolge von
        # entity.states — die Zeilen tragen genau diese Indizes.
        first_seen = rows[0][0] if rows else datetime.now(tz).timestamp()
        for raw, label in entity.states:
            index.state_index(entity_id, raw, translate(label, language), first_seen)
    current_month_start = month_start(datetime.now(tz)).timestamp()
    past_rows = [r for r in rows if r[0] < current_month_start]
    current_rows = [r for r in rows if r[0] >= current_month_start]

    # Zwei Aufrufe statt einem: import_rows() legt den laufenden Monat nur
    # dann im Hot Buffer statt als Archivdatei an, wenn die Entität zu diesem
    # Zeitpunkt bereits einen ersten Wert (first_ts) hat (siehe
    # symcon_import._classify_months). Für eine brandneue Entität stimmt das
    # erst NACH dem ersten Aufruf — deshalb erst die abgeschlossenen Monate,
    # dann getrennt der laufende.
    # include_existing_months: Holt das Ergänzen nach dem Monatswechsel Werte des Vormonats nach (Rechner schlief über
    # Mitternacht), hat die Rotation diesen Monat oft schon archiviert. Ohne die Option landete er in to_skip und die
    # nachgeholten Werte gingen verloren; das Energiedashboard zeigte dann am Monatsletzten eine fehlende letzte Stunde
    # und die erste Stunde des neuen Monats doppelt. Ergänzt werden nur unbekannte Zeitstempel, Vorhandenes bleibt.
    if past_rows:
        import_rows(
            data_dir, index, past_rows, entity_id, tz, source_label="demo", accepts_state=True,
            include_existing_months=True,
        )
    if current_rows:
        import_rows(data_dir, index, current_rows, entity_id, tz, source_label="demo", accepts_state=True)


def _hour_gap(hour: float, center: float) -> float:
    """Abstand zweier Uhrzeiten über Mitternacht hinweg, in Stunden (negativ = vor der Mitte)."""
    return (hour - center + 12) % 24 - 12


def _peak(hour: float, center: float, width: float, tail: float | None = None) -> float:
    """Spitze um ``center``: glockenförmig, mit ``tail`` fällt sie nach der Mitte langsamer ab (Dampf zieht nur langsam ab)."""
    gap = _hour_gap(hour, center)
    if tail is not None and gap > 0:
        return math.exp(-gap / tail)
    return math.exp(-0.5 * (gap / width) ** 2)


def gen_room_values(room: str, dt: datetime, outdoor: float, rng: random.Random) -> tuple[float, float]:
    """Temperatur und relative Feuchte eines Raums zum Zeitpunkt ``dt``. ``outdoor`` ist die Außentemperatur ohne Rauschen.

    Schlafzimmer: kühl, nachts etwas feuchter. Küche: Spitzen zu den Mahlzeiten. Bad: Duschspitzen morgens (am Wochenende
    später) und abends, Feuchte bis über 80 %. Keller: träge Jahreskurve, im Sommer feuchter."""
    hour = dt.hour + dt.minute / 60
    doy = dt.timetuple().tm_yday
    weekend = dt.weekday() >= 5
    summer = math.cos(2 * math.pi * (doy - 200) / 365)
    damp = 0.18 * (outdoor - 9.0)  # lose Kopplung an das Wetter: im Winter trockener
    if room == "schlafzimmer":
        temp = 18.2 + 0.9 * summer + 0.7 * math.cos(2 * math.pi * (hour - 21) / 24) + rng.uniform(-0.2, 0.2)
        humidity = 51.0 + 4.0 * summer + damp + 4.5 * _peak(hour, 3.0, 3.5) + rng.uniform(-1.5, 1.5)
    elif room == "kueche":
        morning = 9.0 if weekend else 7.6
        cooking = 1.8 * _peak(hour, morning, 0.5, 0.8) + 1.2 * _peak(hour, 12.4, 0.5, 0.8) + 2.4 * _peak(hour, 18.3, 0.6, 1.0)
        steam = 8.0 * _peak(hour, morning, 0.4, 0.8) + 6.0 * _peak(hour, 12.4, 0.4, 0.8) + 13.0 * _peak(hour, 18.3, 0.5, 1.0)
        temp = 21.4 + 0.8 * summer + cooking + rng.uniform(-0.2, 0.2)
        humidity = 49.0 + 3.0 * summer + damp + steam + rng.uniform(-1.5, 1.5)
    elif room == "bad":
        shower = 8.3 if weekend else 6.9
        temp = 22.0 + 0.7 * summer + 2.6 * _peak(hour, shower, 0.45, 0.9) + 2.2 * _peak(hour, 21.0, 0.6, 1.0) + rng.uniform(-0.2, 0.2)
        humidity = (
            56.0 + 3.0 * summer + damp + 27.0 * _peak(hour, shower, 0.4, 1.2) + 22.0 * _peak(hour, 21.0, 0.5, 1.2)
            + rng.uniform(-1.5, 1.5)
        )
    else:  # keller
        season = math.cos(2 * math.pi * (doy - 215) / 365)  # hinkt dem Sommer hinterher
        temp = 14.0 + 3.6 * season + rng.uniform(-0.08, 0.08)
        humidity = 63.0 + 9.0 * season + 0.1 * (outdoor - 9.0) + rng.uniform(-0.8, 0.8)
    return round(temp, 2), round(max(25.0, min(95.0, humidity)), 1)


def simulate_rooms(start: datetime, end: datetime, weather: WeatherContext, rng: random.Random) -> dict[str, list[Row]]:
    """Alle Raum-Reihen für ``start`` bis ``end`` in einem Durchlauf (Schlüssel ``<raum>_temp`` und ``<raum>_feuchte``).

    Bewusst unabhängig von ``simulate_household()``: eigener Zufallsstrom, damit die Werte der übrigen Entitäten für
    denselben Seed unverändert bleiben. ``weather`` muss die Tage von ``start`` bis ``end`` kennen."""
    series: dict[str, list[Row]] = {f"{room}_{part}": [] for room in ROOM_NAMES for part in ("temp", "feuchte")}
    for dt in _time_range(start, end, CONTINUOUS_STEP_MINUTES):
        ts = dt.timestamp()
        outdoor = _outdoor_temp_at(dt, weather)
        for room in ROOM_NAMES:
            temp, humidity = gen_room_values(room, dt, outdoor, rng)
            series[f"{room}_temp"].append((ts, temp))
            series[f"{room}_feuchte"].append((ts, humidity))
    return series


def room_rows_for(
    ids: Sequence[str], start: datetime, now: datetime, weather: WeatherContext | None, weather_from: datetime | None,
) -> dict[str, list[Row]]:
    """Zeilen der gewünschten Raum-Entitäten von ``start`` bis ``now``. Reicht der Wetterkontext der Demo (``weather``,
    gültig ab ``weather_from``) so weit zurück, läuft das Wetter durch; sonst bekommt der Zeitraum einen eigenen."""
    if not ids:
        return {}
    if weather is None or weather_from is None or weather_from > start:
        weather = WeatherContext(start, now, random.Random(int(start.timestamp()) + 11))
    series = simulate_rooms(start, now, weather, random.Random(int(start.timestamp()) + 3))
    return {entity_id: series[ROOM_SERIES_KEYS[entity_id]] for entity_id in ids}


def missing_room_ids(index: Index, language: str) -> list[str]:
    """Raum-Entitäten, die in dieser Demo noch keine Werte haben (eine ältere Demo kennt sie nicht)."""
    missing = []
    for entity_id in ROOM_ENTITY_IDS:
        entity = index.get_entity(localized_id(entity_id, language))
        if entity is None or entity["last_ts"] is None:
            missing.append(entity_id)
    return missing


def backfill_rooms(
    data_dir: Path, index: Index, tz: ZoneInfo, now: datetime, language: str, rng: random.Random, missing: Sequence[str],
) -> int:
    """Schreibt die fehlenden Raum-Entitäten mit ihrer Historie (``ROOM_HISTORY_MONTHS``), wenn sonst nichts zu ergänzen ist.
    Gibt die Zahl der Zeilen zurück."""
    rows_by_id = room_rows_for(missing, now - timedelta(days=ROOM_HISTORY_MONTHS * 30), now, None, None)
    boundary = month_start(now).timestamp()
    total = 0
    for entity in DEMO_ENTITIES:
        if entity.entity_id in rows_by_id:
            rows = inject_data_quality_issues(entity, rows_by_id[entity.entity_id], rng, boundary)
            write_entity(data_dir, index, tz, entity, rows, language)
            total += len(rows)
    return total


# Kategorien der Demo (ROADMAP 1.42), in der Reihenfolge der Liste. Zugeordnet wird
# nach dem Namensteil der Entitäts-ID, ohne Domain; was keine Regel trifft (Heizung,
# Wasserzähler, Anwesenheit, Migrationspaare), bleibt ohne Kategorie.
DEMO_CATEGORIES = (N_("Solar"), N_("Batterie"), N_("E-Auto"), N_("Netz"), N_("Verbraucher"), N_("Wetter"))
_DEMO_CATEGORY_RULES = (
    (0, ("pv_", "balkonkraftwerk_pv_", "balkonkraftwerk_ertrag_")),
    (1, ("balkonkraftwerk_lade", "balkonkraftwerk_entlade", "balkonkraftwerk_speicher_", "balkonkraftwerk_geladen_",
         "balkonkraftwerk_entladen_", "heimspeicher_")),
    (2, ("wallbox",)),
    (3, ("stromzaehler_", "strompreis_", "co2_")),
    (4, ("gesamtwirkleistung", "waschmaschine", "spuelmaschine", "trockner", "kuehlschrank", "herd", "homeoffice",
         "entertainment", "boiler", "werkstatt", "waermepumpe", "heizstab", "konvektoren")),
    (5, ("aussentemperatur", "luftfeuchte", "wind", "regensensor", "luftdruck", "boe", "strahlung", "niederschlag",
         "helligkeit", "sonnenhoehe", "heizung_vorlauf")),
)


def demo_category_index(entity_id: str) -> int | None:
    """Position in DEMO_CATEGORIES oder None (keine Kategorie)."""
    name = entity_id.split(".", 1)[1].removeprefix("demo_")
    for position, prefixes in _DEMO_CATEGORY_RULES:
        if name.startswith(prefixes):
            return position
    return None


def assign_demo_categories(index: Index, language: str) -> None:
    """Legt die Demo-Kategorien an (fehlende; vorhandene gleichnamige bleiben) und ordnet
    Entitäten ohne Kategorie zu — eigene Zuordnungen bleiben unangetastet."""
    ids: dict[int, int] = {}
    existing = {c["name"].casefold(): c["id"] for c in index.list_entity_categories()}
    for position, label in enumerate(DEMO_CATEGORIES):
        name = translate(str(label), language)
        ids[position] = existing.get(name.casefold()) or index.create_entity_category(name)
    groups: dict[int, list[str]] = {}
    for entity in DEMO_ENTITIES:
        position = demo_category_index(entity.entity_id)
        if position is not None:
            groups.setdefault(position, []).append(localized_id(entity.entity_id, language))
    for position, entity_ids in groups.items():
        index.set_entities_category(entity_ids, ids[position], keep_existing=True)


# Entity-ID -> Schlüssel in simulate_household()s counter_seed-Dict (siehe
# dortiger Kommentar) — beim Fortsetzen (--append) wird hierüber der aktuell
# gespeicherte Zählerstand jeder Entität als neuer Startwert übernommen.
COUNTER_SEED_ENTITY_KEYS = {
    "sensor.demo_pv_ertrag": "pv_ertrag",
    "sensor.demo_stromzaehler_bezug": "bezug",
    "sensor.demo_stromzaehler_einspeisung": "einspeisung",
    "sensor.demo_waschmaschine_energie": "waschmaschine_energie",
    "sensor.demo_kuehlschrank_energie": "kuehlschrank_energie",
    "sensor.demo_herd_energie": "herd_energie",
    "sensor.demo_homeoffice_energie": "homeoffice_energie",
    "sensor.demo_entertainment_energie": "entertainment_energie",
    "sensor.demo_boiler_energie": "boiler_energie",
    "sensor.demo_wallbox2_energie": "wallbox2_energie",
    "sensor.demo_werkstatt_energie": "werkstatt_energie",
    "sensor.demo_werkstatt_kompressor_energie": "werkstatt_kompressor_energie",
    "sensor.demo_werkstatt_licht_energie": "werkstatt_licht_energie",
    "sensor.demo_werkstatt_ladestation_energie": "werkstatt_ladestation_energie",
    "sensor.demo_spuelmaschine_energie": "spuelmaschine_energie",
    "sensor.demo_trockner_energie": "trockner_energie",
    "sensor.demo_wallbox_energie": "wallbox_energie",
    "sensor.demo_niederschlag": "niederschlag",
    "sensor.demo_waermepumpe_energie": "waermepumpe_energie",
    "sensor.demo_heizstab_energie": "heizstab_energie",
    "sensor.demo_konvektoren_energie": "konvektoren_energie",
}
APPLIANCE_SEED_ENTITY_KEYS = {
    "binary_sensor.demo_waschmaschine_an": "waschmaschine",
    "binary_sensor.demo_spuelmaschine_an": "spuelmaschine",
    "binary_sensor.demo_trockner_an": "trockner",
}
# Repräsentative, bei JEDEM Simulationsschritt geschriebene Entität — ihr
# last_ts dient als Anker dafür, "bis wohin wurde die Demo-Instanz zuletzt
# simuliert" (anders als Schalter/Zähler, die absichtlich nur sporadisch
# schreiben und deshalb kein verlässliches Lückenmaß wären).
APPEND_ANCHOR_ENTITY_ID = "sensor.demo_gesamtwirkleistung"


def _last_actual_point(data_dir: Path, entity_id: str) -> Row | None:
    """Letzter tatsächlich gespeicherter (ts, value)-Punkt einer Entität,
    direkt aus Hot Buffer/Archiv gelesen statt über entities.last_value —
    Letzteres wird nur vom echten Ingestion-Pfad gepflegt (complete_ingest_event())
    und bleibt für per import_rows() geschriebene Daten (Demo, CSV-/Symcon-
    Import) dauerhaft NULL, siehe derselbe Bug/Workaround in
    _dashboard_tiles_context() (main.py)/dashboard-tiles.js. Dieselbe Datei-
    Fundlogik wie reconcile._entity_storage_stats(), hier zusätzlich mit dem
    Wert statt nur dem Zeitstempel."""
    entity_id = localized_id(entity_id, _run_language.get())
    best: Row | None = None
    hot_dir = storage_area_dir(data_dir, "hot")
    for path in sorted(hot_dir.glob(f"{entity_id}-*.csv")) if hot_dir.exists() else []:
        for ts, value, _event_id, _min_value, _max_value in hotbuffer.iter_records(path):
            if best is None or ts > best[0]:
                best = (ts, value)
    if best is not None:
        return best
    archive_dir = entity_dir(data_dir, "archive", entity_id)
    archive_files = sorted(archive_dir.glob("*.parquet")) if archive_dir.exists() else []
    if not archive_files:
        return None
    table = pq.read_table(archive_files[-1])
    if table.num_rows == 0:
        return None
    ts_col = table.column("ts").to_pylist()
    value_col = table.column("value").to_pylist()
    last_index = max(range(len(ts_col)), key=lambda i: ts_col[i])
    return (ts_col[last_index], value_col[last_index])


def _read_counter_seed(data_dir: Path) -> dict[str, float]:
    seed: dict[str, float] = {}
    for entity_id, key in COUNTER_SEED_ENTITY_KEYS.items():
        point = _last_actual_point(data_dir, entity_id)
        if point is not None:
            seed[key] = point[1]
    return seed


def _read_appliance_seed(data_dir: Path) -> dict[str, float]:
    seed: dict[str, float] = {}
    for entity_id, key in APPLIANCE_SEED_ENTITY_KEYS.items():
        point = _last_actual_point(data_dir, entity_id)
        if point is not None:
            seed[key] = point[1]
    return seed


def _read_last_value(data_dir: Path, entity_id: str) -> float | None:
    point = _last_actual_point(data_dir, entity_id)
    return point[1] if point is not None else None


BALKON_COUNTER_SEED_ENTITY_KEYS = {
    "sensor.demo_balkonkraftwerk_speicher_stand": "soc_kwh",
    "sensor.demo_balkonkraftwerk_ertrag_gesamt": "ertrag_gesamt",
    "sensor.demo_balkonkraftwerk_geladen_gesamt": "geladen_gesamt",
    "sensor.demo_balkonkraftwerk_entladen_gesamt": "entladen_gesamt",
}


def _read_balkon_counter_seed(data_dir: Path) -> dict[str, float]:
    seed: dict[str, float] = {}
    for entity_id, key in BALKON_COUNTER_SEED_ENTITY_KEYS.items():
        point = _last_actual_point(data_dir, entity_id)
        if point is not None:
            seed[key] = point[1]
    return seed


def _read_balkon_heute_seed(data_dir: Path, tz: ZoneInfo) -> tuple[str | None, dict[str, float]]:
    """Tag der letzten Aufzeichnung plus die drei "_heute"-Zählerstände zu
    diesem Zeitpunkt — nur bei gleichem Kalendertag beim Fortsetzen relevant,
    siehe Kommentar zu balkon_day in simulate_household()."""
    anchor = _last_actual_point(data_dir, "sensor.demo_balkonkraftwerk_ertrag_heute")
    if anchor is None:
        return None, {}
    day = datetime.fromtimestamp(anchor[0], tz).date().isoformat()
    values: dict[str, float] = {"ertrag_heute": anchor[1]}
    for entity_id, key in (
        ("sensor.demo_balkonkraftwerk_geladen_heute", "geladen_heute"),
        ("sensor.demo_balkonkraftwerk_entladen_heute", "entladen_heute"),
    ):
        point = _last_actual_point(data_dir, entity_id)
        if point is not None:
            values[key] = point[1]
    return day, values


HEIM_COUNTER_SEED_ENTITY_KEYS = {
    "sensor.demo_heimspeicher_speicher_stand": "soc_kwh",
    "sensor.demo_heimspeicher_geladen_gesamt": "geladen_gesamt",
    "sensor.demo_heimspeicher_entladen_gesamt": "entladen_gesamt",
}


def _read_heim_counter_seed(data_dir: Path) -> dict[str, float]:
    seed: dict[str, float] = {}
    for entity_id, key in HEIM_COUNTER_SEED_ENTITY_KEYS.items():
        point = _last_actual_point(data_dir, entity_id)
        if point is not None:
            seed[key] = point[1]
    return seed


def _read_heim_heute_seed(data_dir: Path, tz: ZoneInfo) -> tuple[str | None, dict[str, float]]:
    """Analog zu _read_balkon_heute_seed(), nur ohne "ertrag_heute" — der
    Heimspeicher hat keine eigene PV, daher dient hier
    sensor.demo_heimspeicher_geladen_heute als Tages-Anker."""
    anchor = _last_actual_point(data_dir, "sensor.demo_heimspeicher_geladen_heute")
    if anchor is None:
        return None, {}
    day = datetime.fromtimestamp(anchor[0], tz).date().isoformat()
    values: dict[str, float] = {"geladen_heute": anchor[1]}
    point = _last_actual_point(data_dir, "sensor.demo_heimspeicher_entladen_heute")
    if point is not None:
        values["entladen_heute"] = point[1]
    return day, values


@dataclass
class GenerationResult:
    """Rückgabe von run_generation() — main() (CLI) baut daraus ihre
    gewohnten print()-Zeilen nach, ein künftiger In-App-Aufrufer (Housekeeping
    → Demo-Daten, siehe ../DEMO_MODUS_PLAN.md) liest daraus den Ergebnistext
    für die Fortschrittsanzeige (_job_progress.html)."""

    entity_count: int
    rows_written: int
    cleaned_count: int = 0
    skipped: bool = False
    skip_reason: str = ""
    fell_back_to_full_history: bool = False
    start: datetime | None = None
    now: datetime | None = None
    mismatches_repaired: int = 0
    entities_checked: int = 0


def run_generation(
    data_dir: Path,
    index: Index,
    tz: ZoneInfo,
    rng: random.Random,
    *,
    months: int = 36,
    weather_months: int = 0,
    append: bool = False,
    clean: bool = False,
    on_entity: Callable[[int, str, int], None] | None = None,
    on_status: Callable[[str], None] | None = None,
    language: str = SOURCE_LANGUAGE,
) -> GenerationResult:
    """Erzeugt (volle Historie), ergänzt (append=True) oder bereinigt+erzeugt
    neu (clean=True) die komplette Demo-Historie — der gemeinsame Kern von
    main() (CLI, unten) und der geplanten In-App-Auslösung (Housekeeping →
    Demo-Daten, siehe ../DEMO_MODUS_PLAN.md Abschnitt 6/9). append und clean
    schließen sich gegenseitig aus (vom Aufrufer sicherzustellen, wie bisher
    schon in main()).

    on_entity(reihenfolge, entity_id, zeilen_anzahl) wird nach jeder
    geschriebenen Entität aufgerufen — reicht sowohl für eine reine
    Fortschrittszählung (JobProgress.advance()) als auch für main()s
    unverändertes "{entity_id}: {n} Werte geschrieben" je Zeile.

    on_status(text) wird an genau den zwei Stellen aufgerufen, an denen main()
    bisher VOR der (ggf. langen) Haupterzeugung eine Statuszeile ausgab
    (Bereinigung abgeschlossen, Ergänzungszeitraum) — als Rückgabewert allein
    kämen diese Meldungen bei main() erst NACH allen Entitäten-Zeilen an,
    stünden in der Konsole also am falschen Ende.

    language bestimmt die Sprache der friendly_names und der entity_ids (Katalog
    ``app/i18n/en.json``; die ID ist der Slug des übersetzten Namens). Ein Lauf in der anderen
    Sprache ersetzt den vorhandenen Datensatz (Entitäten der anderen Sprache werden entfernt,
    Dashboards darauf zeigen dann ins Leere)."""
    now = datetime.now(tz)
    cleaned_count = 0

    if clean:
        existing = {e["entity_id"] for e in index.list_entities()}
        wanted = {localized_id(e.entity_id, language) for e in DEMO_ENTITIES}
        # delete_all_values() statt delete_entity(): entfernt nur die Werte,
        # behält die Entität (Konfiguration, first_ts=NULL für den
        # anschließenden Neuaufbau) durchgehend im Index — Dashboards/Charts/
        # Tabellen, die auf diese Entity-IDs verweisen, verlieren dadurch nie
        # kurzzeitig ihre Referenz.
        for entity_id in existing & wanted:
            delete_all_values(data_dir, index, entity_id)
        cleaned_count = len(existing & wanted)
        if on_status is not None:
            on_status(f"{cleaned_count} vorhandene Demo-Entität(en) bereinigt.")

    _run_language.set(language)
    counter_seed: dict[str, float] = {}
    appliance_seed: dict[str, float] = {}
    rain_seed = 0.0
    water_seed: float | None = None
    presence_seed: float | None = None
    device_presence_seed: float | None = None
    balkon_seed: dict[str, float] = {}
    balkon_heute_seed: tuple[str | None, dict[str, float]] = (None, {})
    balkon_online_seed = 0.0
    heim_seed: dict[str, float] = {}
    heim_heute_seed: tuple[str | None, dict[str, float]] = (None, {})
    heim_online_seed = 0.0

    fell_back_to_full_history = False
    price_backfill_start: datetime | None = None
    missing_rooms: list[str] = []
    if append:
        anchor = index.get_entity(localized_id(APPEND_ANCHOR_ENTITY_ID, language))
        if anchor is None or anchor["last_ts"] is None:
            fell_back_to_full_history = True
            start = now - timedelta(days=months * 30)
            if on_status is not None:
                on_status(
                    "Keine vorhandenen Demo-Daten gefunden — erzeuge stattdessen die volle "
                    f"Historie ({months} Monate)."
                )
        else:
            # Einen Schritt nach dem letzten bekannten Wert statt genau darauf —
            # Überlappung wäre ohnehin unkritisch (import_rows() dedupliziert
            # nach Zeitstempel), so entsteht aber gar nicht erst unnötig viel
            # verworfene Redundanz.
            start = datetime.fromtimestamp(anchor["last_ts"], tz) + timedelta(minutes=CONTINUOUS_STEP_MINUTES)
            # Eine Demo, die vor dieser Entität angelegt wurde, bekommt ihren Preisverlauf
            # rückwirkend ab dem Beginn der übrigen Historie. Die übrigen Reihen laufen
            # unverändert weiter (sie hängen an Zählerständen und Füllständen).
            price_entity = index.get_entity(localized_id(DYNAMIC_PRICE_ENTITY_ID, language))
            if price_entity is None or price_entity["last_ts"] is None:
                price_backfill_start = (
                    datetime.fromtimestamp(anchor["first_ts"], tz) if anchor["first_ts"] is not None
                    else now - timedelta(days=months * 30)
                )
            # Raum-Sensoren, die eine ältere Demo noch nicht kennt: sie bekommen ihre Historie nachgetragen.
            missing_rooms = missing_room_ids(index, language)
            if start >= now and price_backfill_start is not None:
                price_entity_def = next(e for e in DEMO_ENTITIES if e.entity_id == DYNAMIC_PRICE_ENTITY_ID)
                price_rows = gen_dynamic_price(price_backfill_start, now, tz)
                write_entity(data_dir, index, tz, price_entity_def, price_rows, language)
                room_row_count = backfill_rooms(data_dir, index, tz, now, language, rng, missing_rooms)
                audited = [localized_id(DYNAMIC_PRICE_ENTITY_ID, language)] + [localized_id(i, language) for i in missing_rooms]
                report = reconcile.audit_storage_metadata(data_dir, index, tz, entity_ids=audited, repair=True)
                if on_entity is not None:
                    on_entity(1, localized_id(DYNAMIC_PRICE_ENTITY_ID, language), len(price_rows))
                return GenerationResult(
                    entity_count=1 + len(missing_rooms), rows_written=len(price_rows) + room_row_count,
                    cleaned_count=cleaned_count, start=price_backfill_start, now=now,
                    mismatches_repaired=len(report["mismatches"]), entities_checked=report["entities_checked"],
                )
            if start >= now and missing_rooms:
                if on_status is not None:
                    on_status(f"Die Raum-Sensoren fehlen in dieser Demo: trage {ROOM_HISTORY_MONTHS} Monate Historie nach.")
                room_row_count = backfill_rooms(data_dir, index, tz, now, language, rng, missing_rooms)
                report = reconcile.audit_storage_metadata(
                    data_dir, index, tz, entity_ids=[localized_id(i, language) for i in missing_rooms], repair=True,
                )
                return GenerationResult(
                    entity_count=len(missing_rooms), rows_written=room_row_count, cleaned_count=cleaned_count,
                    start=now - timedelta(days=ROOM_HISTORY_MONTHS * 30), now=now,
                    mismatches_repaired=len(report["mismatches"]), entities_checked=report["entities_checked"],
                )
            if start >= now:
                return GenerationResult(
                    entity_count=0, rows_written=0, cleaned_count=cleaned_count,
                    skipped=True, skip_reason="Demo-Daten sind bereits aktuell — nichts zu ergänzen.",
                )
            counter_seed = _read_counter_seed(data_dir)
            appliance_seed = _read_appliance_seed(data_dir)
            rain_seed = _read_last_value(data_dir, "binary_sensor.demo_regensensor") or 0.0
            water_seed = _read_last_value(data_dir, "sensor.demo_wasserzaehler")
            presence_seed = _read_last_value(data_dir, "binary_sensor.demo_praesenz_wohnzimmer")
            device_presence_seed = _read_last_value(data_dir, "device_tracker.demo_smartphone")
            balkon_seed = _read_balkon_counter_seed(data_dir)
            balkon_heute_seed = _read_balkon_heute_seed(data_dir, tz)
            balkon_online_seed = _read_last_value(data_dir, "binary_sensor.demo_balkonkraftwerk_online") or 0.0
            heim_seed = _read_heim_counter_seed(data_dir)
            heim_heute_seed = _read_heim_heute_seed(data_dir, tz)
            heim_online_seed = _read_last_value(data_dir, "binary_sensor.demo_heimspeicher_online") or 0.0
            if on_status is not None:
                on_status(f"Ergänze Demo-Daten ab {start.isoformat()} bis {now.isoformat()}.")
                if any(
                    index.get_entity(localized_id(entity_id, language)) is None
                    for entity_id in (*WETTER_ENTITY_IDS, WETTERZUSTAND_ENTITY_ID)
                ):
                    on_status(
                        "Die Wetter-Entitäten für das Wetterdashboard fehlen in dieser Demo und starten nur ab jetzt; "
                        "für ihre Historie die Demo-Daten neu erzeugen (--clean)."
                    )
                if missing_rooms:
                    on_status(f"Die Raum-Sensoren fehlen in dieser Demo: trage {ROOM_HISTORY_MONTHS} Monate Historie nach.")
    else:
        start = now - timedelta(days=months * 30)

    # Migrationstest-Entitäten (siehe DEMO_ENTITIES-Kommentar) sind reine
    # Testvorrichtung für "Datensätze migrieren" (entity_migration.py), kein
    # Teil der Haushaltssimulation — anders als der Rest der Demo-Daten
    # sollen sie bei JEDEM --append-Lauf komplett neu aufgesetzt werden statt
    # nur ergänzt. Ohne diesen Reset würde ein ausprobierter post_action=
    # "delete" die Alt-Entität dauerhaft verschwinden lassen, und jeder
    # weitere --append-Klick würde das Überlappungsfenster mit zusätzlichen,
    # leicht verschobenen Zeitstempeln verwässern statt ein sauberes, immer
    # gleich aussehendes Testszenario zu liefern — beides macht wiederholtes
    # Testen der Funktion unbrauchbar, ohne einen kompletten "Neu erzeugen"-
    # Lauf (--clean). Ein normaler Vollaufbau (append=False, z. B. Erststart
    # oder --months ohne --append) respektiert dagegen weiterhin den
    # gewünschten start unverändert — kein vorgesehener Pfad läuft append=False
    # wiederholt gegen ein bereits befülltes Verzeichnis (dafür gibt es
    # --append bzw. --clean), ein Reset ist dort also nicht nötig.
    if append:
        for entity_id in (localized_id(i, language) for i in MIGRATION_TEST_ENTITY_IDS):
            if index.get_entity(entity_id) is not None:
                delete_all_values(data_dir, index, entity_id)
    migration_start = now - timedelta(days=MIGRATION_BACKFILL_DAYS) if append else start

    # Längere Vorgeschichte nur der Wetter-Reihen (siehe WEATHER_HISTORY_KEYS), nur bei voller Erzeugung: ein --append
    # kann nichts nachträglich vor den vorhandenen Anfang legen. Das Wetter (Bewölkung, Temperatur, Wind) läuft über
    # beide Abschnitte durch, die Zähler setzen an der Nahtstelle fort.
    weather_start: datetime | None = None
    if (not append or fell_back_to_full_history) and weather_months * 30 > months * 30:
        weather_start = now - timedelta(days=weather_months * 30)
    weather = WeatherContext(weather_start or start, now, rng)
    prehistory: dict[str, list[Row]] = {}
    if weather_start is not None:
        if on_status is not None:
            on_status(f"Wetter-Reihen: {weather_months} Monate Historie statt {months}.")
        rain_schedule = build_rain_schedule(weather_start, now, weather, rng)
        prehistory = simulate_household(
            weather_start, start, tz, rng, weather, build_appliance_schedules(weather_start, start, rng), rain_schedule,
        )
        counter_seed = {**counter_seed, **{
            key: prehistory[key][-1][1] for key in _WEATHER_SEAM_COUNTERS if prehistory[key]
        }}
        if prehistory["regensensor"]:
            rain_seed = prehistory["regensensor"][-1][1]
    else:
        rain_schedule = build_rain_schedule(start, now, weather, rng)
    schedules = build_appliance_schedules(start, now, rng)
    household = simulate_household(
        start, now, tz, rng, weather, schedules, rain_schedule,
        counter_seed=counter_seed, appliance_seed=appliance_seed, rain_seed=rain_seed,
        balkon_seed=balkon_seed, balkon_heute_seed=balkon_heute_seed,
        balkon_online_seed=balkon_online_seed,
        heim_seed=heim_seed, heim_heute_seed=heim_heute_seed,
        heim_online_seed=heim_online_seed,
    )

    # Raum-Sensoren: bei voller Erzeugung wie die übrigen Wetter-Reihen (Standard 60 Monate, das Wetter läuft durch); bei
    # --append laufen vorhandene weiter, fehlende bekommen ihre Historie von mindestens ROOM_HISTORY_MONTHS.
    backfill_start = now - timedelta(days=ROOM_HISTORY_MONTHS * 30)
    weather_from = weather_start or start
    if not append or fell_back_to_full_history:
        room_rows = room_rows_for(ROOM_ENTITY_IDS, weather_from, now, weather, weather_from)
    else:
        present_rooms = [i for i in ROOM_ENTITY_IDS if i not in missing_rooms]
        room_rows = room_rows_for(present_rooms, start, now, weather, weather_from)
        room_rows.update(room_rows_for(missing_rooms, backfill_start, now, weather, weather_from))

    rows_by_key = {
        "sensor.demo_wohnzimmer_temperatur": household["indoor_temp"],
        "sensor.demo_aussentemperatur": household["outdoor_temp"],
        "sensor.demo_luftfeuchte": household["humidity"],
        "sensor.demo_wohnzimmer_luftfeuchte": household["indoor_humidity"],
        "sensor.demo_wind": household["wind"],
        "sensor.demo_gesamtwirkleistung": household["load_power"],
        "sensor.demo_heizung": household["heizung"],
        "sensor.demo_waschmaschine": household["waschmaschine"],
        "sensor.demo_waschmaschine_energie": household["waschmaschine_energie"],
        "binary_sensor.demo_waschmaschine_an": household["waschmaschine_an"],
        "sensor.demo_spuelmaschine": household["spuelmaschine"],
        "sensor.demo_spuelmaschine_energie": household["spuelmaschine_energie"],
        "binary_sensor.demo_spuelmaschine_an": household["spuelmaschine_an"],
        "sensor.demo_trockner": household["trockner"],
        "sensor.demo_trockner_energie": household["trockner_energie"],
        "binary_sensor.demo_trockner_an": household["trockner_an"],
        "sensor.demo_wallbox_leistung": household["wallbox"],
        "sensor.demo_wallbox_energie": household["wallbox_energie"],
        "sensor.demo_kuehlschrank": household["kuehlschrank"],
        "sensor.demo_kuehlschrank_energie": household["kuehlschrank_energie"],
        "sensor.demo_herd": household["herd"],
        "sensor.demo_herd_energie": household["herd_energie"],
        "sensor.demo_homeoffice": household["homeoffice"],
        "sensor.demo_homeoffice_energie": household["homeoffice_energie"],
        "sensor.demo_entertainment": household["entertainment"],
        "sensor.demo_entertainment_energie": household["entertainment_energie"],
        "sensor.demo_boiler": household["boiler"],
        "sensor.demo_boiler_energie": household["boiler_energie"],
        "sensor.demo_wallbox2_leistung": household["wallbox2"],
        "sensor.demo_wallbox2_energie": household["wallbox2_energie"],
        "sensor.demo_werkstatt_energie": household["werkstatt_energie"],
        "sensor.demo_werkstatt_kompressor_energie": household["werkstatt_kompressor_energie"],
        "sensor.demo_werkstatt_licht_energie": household["werkstatt_licht_energie"],
        "sensor.demo_werkstatt_ladestation_energie": household["werkstatt_ladestation_energie"],
        "sensor.demo_pv_leistung": household["pv_power"],
        "sensor.demo_pv_ertrag": household["pv_ertrag"],
        "sensor.demo_pv_prognose_rest_heute": household["pv_prognose_rest_heute"],
        "sensor.demo_pv_prognose_morgen": household["pv_prognose_morgen"],
        "sensor.demo_co2_intensitaet": household["co2_intensitaet"],
        DYNAMIC_PRICE_ENTITY_ID: gen_dynamic_price(price_backfill_start or start, now, tz),
        "sensor.demo_stromzaehler_bezug": household["stromzaehler_bezug"],
        "sensor.demo_stromzaehler_einspeisung": household["stromzaehler_einspeisung"],
        "sensor.demo_balkonkraftwerk_pv_leistung": household["balkon_pv"],
        "sensor.demo_balkonkraftwerk_ladeleistung": household["balkon_ladeleistung"],
        "sensor.demo_balkonkraftwerk_entladeleistung": household["balkon_entladeleistung"],
        "sensor.demo_balkonkraftwerk_speicher_soc": household["balkon_soc_pct"],
        "sensor.demo_balkonkraftwerk_speicher_stand": household["balkon_speicher_stand"],
        "sensor.demo_balkonkraftwerk_speicher_kapazitaet": gen_constant_series(
            start, now, COUNTER_STEP_MINUTES, BALKON_CAPACITY_KWH * 1000,
        ),
        "sensor.demo_balkonkraftwerk_hausabgabe": household["balkon_hausabgabe"],
        "sensor.demo_balkonkraftwerk_ertrag_heute": household["balkon_ertrag_heute"],
        "sensor.demo_balkonkraftwerk_ertrag_gesamt": household["balkon_ertrag_gesamt"],
        "sensor.demo_balkonkraftwerk_geladen_heute": household["balkon_geladen_heute"],
        "sensor.demo_balkonkraftwerk_geladen_gesamt": household["balkon_geladen_gesamt"],
        "sensor.demo_balkonkraftwerk_entladen_heute": household["balkon_entladen_heute"],
        "sensor.demo_balkonkraftwerk_entladen_gesamt": household["balkon_entladen_gesamt"],
        "binary_sensor.demo_balkonkraftwerk_online": household["balkon_online"],
        "sensor.demo_heimspeicher_kapazitaet": gen_constant_series(start, now, COUNTER_STEP_MINUTES, HEIM_CAPACITY_KWH),
        "sensor.demo_heimspeicher_ladeleistung": household["heim_ladeleistung"],
        "sensor.demo_heimspeicher_entladeleistung": household["heim_entladeleistung"],
        "sensor.demo_heimspeicher_speicher_soc": household["heim_soc_pct"],
        "sensor.demo_heimspeicher_speicher_stand": household["heim_speicher_stand"],
        "sensor.demo_heimspeicher_geladen_heute": household["heim_geladen_heute"],
        "sensor.demo_heimspeicher_geladen_gesamt": household["heim_geladen_gesamt"],
        "sensor.demo_heimspeicher_entladen_heute": household["heim_entladen_heute"],
        "sensor.demo_heimspeicher_entladen_gesamt": household["heim_entladen_gesamt"],
        "binary_sensor.demo_heimspeicher_online": household["heim_online"],
        "sensor.demo_wasserzaehler": gen_water_counter(start, now, rng, start_total=water_seed),
        "binary_sensor.demo_praesenz_wohnzimmer": gen_presence(start, now, rng, start_state=presence_seed),
        "device_tracker.demo_smartphone": gen_presence(start, now, rng, start_state=device_presence_seed),
        "binary_sensor.demo_regensensor": household["regensensor"],
        "sensor.demo_luftdruck": household["luftdruck"],
        "sensor.demo_boe": household["boe"],
        "sensor.demo_strahlung": household["strahlung"],
        "sensor.demo_niederschlag": household["niederschlag"],
        "sensor.demo_aussentemperatur_nord": household["outdoor_temp_nord"],
        "sensor.demo_waermepumpe_energie": household["waermepumpe_energie"],
        "sensor.demo_heizstab_energie": household["heizstab_energie"],
        "sensor.demo_konvektoren_energie": household["konvektoren_energie"],
        "sensor.demo_heizung_vorlauftemperatur": household["heizung_vorlauf"],
        "sensor.demo_helligkeit_sued": household["helligkeit_sued"],
        "sensor.demo_helligkeit_daemmerung": household["helligkeit_daemmerung"],
        "sensor.demo_windrichtung": household["windrichtung"],
        "sensor.demo_sonnenhoehe": household["sonnenhoehe"],
        **room_rows,
        "sensor.demo_saugroboter_status": gen_saugroboter_status(start, now, rng),
        "sensor.demo_waschmaschine_programm": gen_waschmaschine_programm(
            start, now, household["waschmaschine_an"], rng,
        ),
        "sensor.demo_heizung_betrieb": gen_heizung_betrieb(start, now, household["heizung"]),
        # Kein start_total-Seed für die Neu-Entitäten beider Paare — anders
        # als beim Rest der Demo-Daten werden diese vier Entitäten bei jedem
        # --append-Lauf komplett zurückgesetzt (siehe MIGRATION_TEST_ENTITY_IDS
        # oben), es gibt also nie einen fortzusetzenden Vorwert.
        "sensor.demo_migration_alt_stromverbrauch": gen_migration_old_counter(migration_start, now, rng),
        "sensor.demo_migration_stromverbrauch": gen_migration_new_counter(migration_start, now, rng),
        "sensor.demo_migration2_alt_stromverbrauch": gen_migration2_old_counter(migration_start, now, rng),
        "sensor.demo_migration2_stromverbrauch": gen_migration2_new_counter(migration_start, now, rng),
    }

    for entity_id, key in WEATHER_HISTORY_KEYS.items():
        if prehistory.get(key):
            rows_by_key[entity_id] = join_prehistory(prehistory[key], rows_by_key[entity_id])

    rows_by_key[WETTERZUSTAND_ENTITY_ID] = gen_wetterzustand(
        rows_by_key["sensor.demo_aussentemperatur"], rows_by_key["binary_sensor.demo_regensensor"],
        rows_by_key["sensor.demo_strahlung"], rows_by_key["sensor.demo_luftfeuchte"],
        datetime.fromtimestamp(rows_by_key["sensor.demo_aussentemperatur"][0][0], tz) if rows_by_key["sensor.demo_aussentemperatur"] else start,
        now, random.Random(f"wetterzustand:{int(start.timestamp())}"),
    )

    if not append or fell_back_to_full_history:
        # Ein Sprachwechsel soll den Datensatz ersetzen, nicht verdoppeln: IDs der anderen Sprache entfernen.
        for other in LANGUAGES:
            if other == language:
                continue
            for entity in DEMO_ENTITIES:
                other_id = localized_id(entity.entity_id, other)
                if index.get_entity(other_id) is not None:
                    delete_entity(data_dir, index, other_id)

    month_boundary_ts = month_start(now).timestamp()
    total_rows = 0
    for index_in_list, entity in enumerate(DEMO_ENTITIES, start=1):
        rows = inject_data_quality_issues(entity, rows_by_key[entity.entity_id], rng, month_boundary_ts)
        rows = inject_counter_dips(entity, rows)
        write_entity(data_dir, index, tz, entity, rows, language)
        total_rows += len(rows)
        if on_entity is not None:
            on_entity(index_in_list, localized_id(entity.entity_id, language), len(rows))

    assign_demo_categories(index, language)

    report = reconcile.audit_storage_metadata(
        data_dir, index, tz,
        entity_ids=[localized_id(e.entity_id, language) for e in DEMO_ENTITIES],
        repair=True,
    )

    return GenerationResult(
        entity_count=len(DEMO_ENTITIES),
        rows_written=total_rows,
        cleaned_count=cleaned_count,
        fell_back_to_full_history=fell_back_to_full_history,
        start=start,
        now=now,
        mismatches_repaired=len(report["mismatches"]),
        entities_checked=report["entities_checked"],
    )
