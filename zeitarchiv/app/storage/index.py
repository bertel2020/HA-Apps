"""SQLite-Index: ein Datensatz pro Entität — Typ, Auflösung, Aufbewahrung, Statistiken.

Genau die Felder, die die Entitäten-Tabelle (Konzept Abschnitt 03) braucht:
Datensätze, erster/letzter Wert, Größe — plus Typ-Ableitung nach derselben
Tabelle (state_class → Standard/Zähler, Domain → Schalter).
"""

from __future__ import annotations

from ..chart_types import chart_areas_clean
from ..i18n import N_, tr

import json
import math
import sqlite3
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from ..limits import MAX_EVENT_TS
from ..staleness import STALE_MODES
from . import timing
from .dashboard_link_store import MAX_LINKS, dump_links, is_target, parse_links
from .manual_reading import CAPTURE_MODES, READING_DAYS
from .paths import validate_entity_id
from .units import conversion_factor

# Muss mit custom_components/zeitarchiv/const.py übereinstimmen.
SWITCH_DOMAINS = {
    "binary_sensor",
    "switch",
    "input_boolean",
    "light",
    "fan",
    "automation",
    "script",
    "remote",
    "siren",
    "humidifier",
    "update",
    "calendar",
}
# Anwesenheits-Domains (device_tracker/person) — eigenes State-Vokabular
# ("home"/"not_home"/Zonenname), werden für den Zeitarchiv-Typ aber wie
# SWITCH_DOMAINS behandelt, siehe ha_import._parse_state()/events.build_event().
PRESENCE_DOMAINS = {"device_tracker", "person"}
COUNTER_STATE_CLASSES = {"total", "total_increasing"}

# Zustands-Entitäten (Typ "state", ROADMAP 1.29): Text-Zustände werden als
# Ganzzahl-Index im unveränderten Wert-Feld gespeichert, die Zuordnung
# Index → Text steht in entity_states. Ein Index wird nie umnummeriert und nie
# wiederverwendet — nur so bleiben bereits archivierte Monate richtig lesbar.
STATE_TYPE = "state"
# Fester Index für "unavailable"/"unknown": Ohne ihn liefe im Zeitstrahl der
# letzte Zustand über einen Ausfall hinweg weiter. Zählt nicht zur Obergrenze.
STATE_UNAVAILABLE_INDEX = -1
STATE_UNAVAILABLE_TEXTS = {"unavailable", "unknown"}
# Wie IGNORED_STATES der Integration, nur ohne die beiden oben.
STATE_IGNORED_TEXTS = {"none", ""}
# Schutz gegen Freitext-Sensoren (Adressen, Versionsnummern …): darüber
# werden neue Zustände verworfen statt die Zuordnung unbegrenzt wachsen zu
# lassen. Die brauchbaren Entitäten der Bestandsaufnahme hatten 2–7.
MAX_STATES_PER_ENTITY = 50

# Darstellungen einer Werte-Kachel mit Zustands-Entität (dashboard_pins.state_view).
STATE_TILE_VIEWS = ("strip", "donut")
# Verworfene Werte für die Repair-Hinweise (record_state_rejection()): Typ passt
# nicht (Zahl statt Text oder umgekehrt) bzw. Obergrenze an Zuständen erreicht.
STATE_REJECTION_TYPE_MISMATCH = "type_mismatch"
STATE_REJECTION_LIMIT = "state_limit"
# Einheiten-Schutz (ROADMAP 1.3): Einheit des Events weicht von der gespeicherten
# ab — umgerechnet bzw. nicht umrechenbar. Gleicher Speicher wie die Zustandsablehnungen.
UNIT_REJECTION_CONVERTED = "unit_converted"
UNIT_REJECTION_MISMATCH = "unit_mismatch"
SETTING_STATE_REJECTIONS = "state_rejections"


class StateTypeMismatch(ValueError):
    """Eine Entität liefert Text, obwohl sie als Zahl angelegt ist, oder
    umgekehrt. Der erste Wert legt den Typ fest; ein Wechsel würde die schon
    gespeicherten Werte umdeuten und wird deshalb abgelehnt statt migriert."""

DEFAULT_RESOLUTION = "raw"
DEFAULT_RETENTION = "unlimited"
# Fallback, solange kein "default_*"-Setting existiert (Einstellungen →
# Archivierung → Standards) — dieselbe Konvention wie DEFAULT_RESOLUTION/
# DEFAULT_RETENTION oben. Betrifft nur neu erkannte Entitäten, siehe
# INSERT INTO entities unten; bereits registrierte behalten ihre
# individuelle Einstellung aus der jeweiligen Konfigurationsseite.
DEFAULT_DECIMALS = "auto"
DEFAULT_VALUE_FILTER = "decimals"
DEFAULT_GAP_THRESHOLD = "15"
DEFAULT_OUTLIER_THRESHOLD = "50"
# "off": bewusst wirkungslos für neu erkannte Entitäten, anders als es ein
# konkretes Zeitraster hier wäre. Automatische Verdichtung ist zwar separat
# schon auf "aus" gesperrt (Housekeeping → Verdichten,
# DEFAULT_COMPACT_AUTO_ENABLED in formatting.py) — ein Standard-Ziel ≠ "off"
# würde aber trotzdem JEDE neue Entität automatisch für die Verdichtung
# vormerken, sobald die Automatik einmal eingeschaltet wird. Das widerspräche
# dem eigentlichen Zweck des Felds: gezielt einzelne Entitäten, nicht
# stillschweigend alle.
DEFAULT_COMPACT_TARGET = "off"
VALUE_FILTER_HEARTBEAT_SECONDS = 6 * 60 * 60
# Lebenszeichen des Wertänderungsfilters je Entität, in Minuten als Text
# (dieselbe Schreibweise wie gap_threshold, damit die Stufen deckungsgleich
# sind). Standard = bisheriger fester Wert von 6 Stunden.
DEFAULT_VALUE_FILTER_HEARTBEAT = str(VALUE_FILTER_HEARTBEAT_SECONDS // 60)

# Empfangs-Lücken (Lücken-Erkennung): Pausen zwischen zwei EMPFANGENEN Werten, beim Eintreffen festgehalten,
# unabhängig davon, ob der Wert gespeichert oder von Filter/Auflösung verworfen wurde. Kleinere Pausen wären bei
# sprunghaften Sensoren eine Flut (gemessen: rund 790 Einträge pro Tag bei 5 Minuten über 70 Entitäten); die
# Schwellen „1“ und „5 Minuten“ der Lücken-Erkennung gelten deshalb bei dieser Methode beide als 5 Minuten.
MIN_RECEIVE_GAP_SECONDS = 300
MAX_RECEIVE_GAPS_PER_ENTITY = 50_000
RECEIVE_GAPS_MAX_AGE_DAYS = 730
# Kürzere Ausfälle eines Messwerts (Sekunden) werden beim Schließen verworfen: Sie ändern ein Stundenmittel kaum, und
# ein flatternder Sensor füllte sonst die Tabelle.
MIN_VALUE_OUTAGE_SECONDS = 60


def gap_method(entity) -> str:
    """Wie die Lücken-Erkennung dieser Entität arbeitet: ``"stored"`` (Pausen zwischen gespeicherten Werten, wenn
    gespeichert gleich empfangen ist) oder ``"receive"`` (Pausen im Empfangsstrom, sobald Wertänderungsfilter oder
    Auflösung Werte verwerfen — dann sagt der Speicher nichts mehr über die Lieferung)."""
    return "receive" if entity["value_filter"] != "off" or entity["resolution"] != "raw" else "stored"


def heartbeat_seconds(heartbeat: str | int | None) -> int:
    """Lebenszeichen-Abstand in Sekunden aus dem gespeicherten Minutenwert;
    ein fehlender oder unlesbarer Wert fällt auf den Standard zurück, damit
    ein beschädigter Eintrag den Schreibpfad nicht lahmlegt."""
    try:
        minutes = int(heartbeat) if heartbeat is not None else 0
    except (TypeError, ValueError):
        minutes = 0
    return minutes * 60 if minutes > 0 else VALUE_FILTER_HEARTBEAT_SECONDS

# Zeitraum und Kennzahlen einer Werte-Kachel (dashboard_pins, siehe die
# Spaltenkommentare dort). Hier statt in query.py, weil der Setter unten
# dagegen prüft und query.py umgekehrt schon von index.py abhängt.
#
# Bewusst OHNE "decade": eine Kachel zeigt immer die laufende Periode, und
# zehn Jahre als Bezugsrahmen für einen Momentanwert ergeben keine Aussage,
# kosten aber den teuersten Scan, den die Abfrage kennt.
DASHBOARD_TILE_RANGES = ("hour", "day", "week", "month", "year")
# Reihenfolge = Anzeigereihenfolge in der Kennzahlen-Zeile, nicht die
# Eingabereihenfolge des Nutzers (siehe set_dashboard_entity_pin_metrics()).
# Die Schlüssel sind die von _table_aggregates() in api_routes.py, weil
# dieselbe Funktion die Werte berechnet.
DASHBOARD_TILE_STATS_METRICS = ("min", "avg", "max", "sum")
# "last" ist der aktuelle Wert und damit der einzige Hauptwert, der keine
# Aggregation über den Zeitraum ist — Standard, weil es das bisherige,
# einzige Verhalten der Kachel war.
DASHBOARD_TILE_PRIMARY_METRICS = ("last", *DASHBOARD_TILE_STATS_METRICS)

_RESOLUTION_SECONDS = {
    "30s": 30,
    "1min": 60,
    "5min": 5 * 60,
    "15min": 15 * 60,
    "1h": 60 * 60,
}

# Dashboards, Charts und Tabellen führen jeweils eindeutige Namen: die
# Oberfläche adressiert sie durchgehend über den Namen (Topnav-Dropdown,
# Kachel-Anheftdialog, Kachelüberschriften) — zwei gleich heißende Einträge
# sind dort nicht auseinanderzuhalten.
_NAME_UNIQUE_TABLES = {
    "dashboards": N_("Ein Dashboard"),
    "saved_charts": N_("Ein Chart"),
    "saved_tables": N_("Eine Tabelle"),
    "entity_categories": N_("Eine Kategorie"),
}


# Obergrenze für Dashboard-/Chart-/Tabellennamen. 50 Zeichen reichen für
# beschreibende Namen ("Wohnzimmer Temperatur und Luftfeuchte" = 36) und halten
# sie zugleich dort lesbar, wo sie ungekürzt erscheinen müssen: im
# Dashboard-Dropdown der Topnav, in Kachelüberschriften und vor allem auf den
# Übersichtskacheln, deren Titelhöhe auf genau diese Länge ausgelegt ist
# (siehe .chart-card h3 / .dash-card h3 in charts/tables/dashboards.html).
MAX_SAVED_NAME_LENGTH = 50

# Obergrenze für den app-eigenen Anzeigenamen einer Entität (custom_name) —
# kurz gehalten, damit er überall dort noch lesbar bleibt, wo sonst der
# HA-friendly_name steht: Entitätenliste, Dropdowns/Picker, Kachel- und
# Legendenbeschriftungen.
MAX_CUSTOM_NAME_LENGTH = 40

# Kategorien der Entitätenliste (ROADMAP 1.42): Name höchstens so lang wie ein
# Anzeigename, weil er als Pille in einer Tabellenspalte steht; die Anzahl ist
# begrenzt, damit das Auswahlmenü und die Verwaltung überschaubar bleiben.
MAX_CATEGORY_NAME_LENGTH = 40
MAX_CATEGORIES = 30
CATEGORY_COLOR_SLOTS = 8


class InvalidNameError(ValueError):
    """Oberklasse für abgelehnte Dashboard-/Chart-/Tabellennamen."""


class DuplicateNameError(InvalidNameError):
    """Der gewünschte Name ist innerhalb seiner Gattung schon vergeben."""


class NameTooLongError(InvalidNameError):
    """Der gewünschte Name überschreitet MAX_SAVED_NAME_LENGTH."""


def _normalized_name(name: str) -> str:
    """Vergleichsform eines Namens: ohne Randleerzeichen, ohne Groß-/
    Kleinschreibung. Bewusst casefold() in Python statt LOWER() in SQL —
    SQLite kennt (ohne ICU) nur ASCII und hielte "Küche" und "KÜCHE"
    deshalb für verschiedene Namen."""
    return name.strip().casefold()


def resolution_seconds(resolution: str) -> int | None:
    """Intervallgröße einer Auflösungsstufe in Sekunden, oder None bei
    ``raw``/unbekannten Werten. Öffentlicher Zugriff auf _RESOLUTION_SECONDS
    für ingestion.py/resolution.py, statt das private Dict direkt zu lesen."""
    return _RESOLUTION_SECONDS.get(resolution)


def should_accept_write(
    resolution: str,
    last_ts: float | None,
    new_ts: float,
) -> bool:
    """Prüft, ob new_ts in einem neuen Zeitraster-Fenster liegt als last_ts.

    ``raw`` speichert jedes Event. Unbekannte Werte werden ebenfalls wie
    ``raw`` behandelt, damit eine beschädigte oder zukünftige Einstellung
    nicht unbemerkt Messwerte verwirft. Feste Uhrzeit-Buckets
    (ceil(ts/interval)*interval) statt eines Abstands zum letzten
    akzeptierten Wert — sonst verschiebt sich das Raster nach jeder
    Unterbrechung (Neustart, Funkloch) auf einen neuen, zufälligen Phasenwert.
    Nur für Zähler/Switch relevant; Standard-Entitäten mit Auflösung ≠ raw
    laufen stattdessen über resolution.py (Ø/Min/Max je Fenster statt
    Verwerfen).
    """
    interval = resolution_seconds(resolution)
    if interval is None or last_ts is None:
        return True
    return math.ceil(new_ts / interval) != math.ceil(last_ts / interval)

def should_accept_value(
    value_filter: str,
    decimals: str,
    last_value: float | None,
    last_ts: float | None,
    new_value: float,
    new_ts: float,
    heartbeat: str | int | None = None,
) -> bool:
    """Prüft den optionalen Wertänderungsfilter einer Entität.

    ``decimals`` entspricht der sichtbaren Genauigkeit: ``auto`` zeigt höchstens
    drei Nachkommastellen und wird deshalb wie ``3`` behandelt (Energiezähler
    in MWh bekommen über ``value_filter_decimals`` mehr Stellen). Auch bei
    unverändertem gerundetem Wert wird spätestens nach ``heartbeat`` Minuten
    (Standard sechs Stunden, je Entität einstellbar) ein Lebenszeichen
    gespeichert, damit lange konstante Verläufe und ``last_ts`` nicht
    vollständig stehen bleiben.
    """
    if value_filter != "decimals" or last_value is None or last_ts is None:
        return True
    try:
        precision = 3 if decimals == "auto" else max(0, min(int(decimals), 12))
    except (TypeError, ValueError):
        precision = 3
    if round(last_value, precision) != round(new_value, precision):
        return True
    return new_ts - last_ts >= heartbeat_seconds(heartbeat)


#: Automatischer Wertfilter bei Energiezählern: Nachkommastellen, damit die Rundung nie gröber als 1 Wh ist. Wh und
#: kWh bleiben bei den drei Stellen von „auto“ (bei Wh feiner als nötig, wie bisher); bei MWh wären drei Stellen 1 kWh.
_ENERGY_COUNTER_AUTO_DECIMALS = {"Wh": 3, "kWh": 3, "MWh": 6}


def value_filter_decimals(entity) -> str:
    """Nachkommastellen, mit denen der Wertänderungsfilter (und die Suche nach gerundet gleichen Folgewerten) diese
    Entität vergleicht: die Einstellung ``decimals``; nur ``auto`` bei einem Energiezähler (``counter`` in Wh, kWh,
    MWh) wird so fein, dass die Rundung nie gröber als 1 Wh ist (MWh: ``"6"``). Eine vom Nutzer gesetzte Zahl gilt
    unverändert."""
    decimals = entity["decimals"]
    if decimals != "auto" or entity["aggregation_type"] != "counter":
        return decimals
    precision = _ENERGY_COUNTER_AUTO_DECIMALS.get((entity["unit"] or "").strip())
    return str(precision) if precision is not None and precision > 3 else decimals


MAX_IGNORE_VALUES = 10


class TooManyIgnoreValues(ValueError):
    """Mehr als MAX_IGNORE_VALUES Werte in der Liste."""


def parse_ignore_values(text: str) -> list[float]:
    """Zerlegt die Eingabe „0; -1; 0,5“ in Zahlen. Trenner ist das Semikolon,
    weil das Komma das deutsche Dezimalzeichen ist; ein Dezimalkomma wird wie
    ein Punkt gelesen. Leere Teile (``0;;1``, abschließendes ``;``) zählen
    nicht. Wirft ValueError mit dem Teil, der keine endliche Zahl ist, bzw.
    TooManyIgnoreValues bei mehr als MAX_IGNORE_VALUES Werten."""
    values: list[float] = []
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        try:
            number = float(part.replace(",", "."))
        except ValueError:
            raise ValueError(part) from None
        if not math.isfinite(number):
            raise ValueError(part)
        if number not in values:
            values.append(number)
    if len(values) > MAX_IGNORE_VALUES:
        raise TooManyIgnoreValues(len(values))
    return values


def normalize_ignore_values(values: list[float]) -> str:
    """Speicherform der Liste: ``0;-1;0.5`` (Punkt, ohne Leerzeichen, ``-0``
    als ``0``). Gegenstück zu parse_ignore_values()."""
    return ";".join(format(v + 0.0, "g") for v in values)


def should_ignore_value(enabled: int | bool, ignore_values: str, value: float) -> bool:
    """True, wenn der Wert beim Erfassen verworfen werden soll: Schalter an und
    der Wert steht (exakt) in der Liste. Gespeichert wird die Liste im
    normalisierten Text; ein unlesbarer Eintrag bricht den Schreibpfad nicht
    ab, sondern wird übersprungen."""
    if not enabled or not ignore_values:
        return False
    for part in ignore_values.split(";"):
        try:
            if float(part) == value:
                return True
        except ValueError:
            continue
    return False


def entity_last_seen(entity) -> float | None:
    """Zeitpunkt des zuletzt EMPFANGENEN Werts — auch wenn Wertänderungsfilter,
    Auflösung oder „Werte ignorieren“ ihn nicht gespeichert haben (``last_seen_ts``);
    ``last_ts`` dagegen ist der letzte gespeicherte Wert. Grundlage jeder
    Inaktivitäts-Erkennung: sonst verdeckt ein Filter eine tote Entität bis zum
    nächsten Lebenszeichen. Ohne ``last_seen_ts`` (Altbestand) gilt ``last_ts``."""
    seen, stored = entity["last_seen_ts"], entity["last_ts"]
    if seen is None or stored is None:
        return stored if seen is None else seen
    return max(seen, stored)


# Aggregationstypen, für die die Ausreißer-Erkennung strukturell nichts
# Sinnvolles liefern kann. Es liegt nicht an einer Kombination von
# Einstellungen, sondern an der Kennzahl selbst: die Regel misst, um welches VIELFACHE der üblichen Streuung
# ein Wert danebenliegt (cleanup.OutlierDetector).
#
# Bei 0/1-Werten gibt es diese übliche Streuung nicht. Der Median des Fensters
# ist immer die Mehrheitsklasse, ihre Mitglieder haben Abweichung 0, und da
# die Mehrheit definitionsgemäß über der Hälfte liegt, ist der Median der
# Abweichungen (MAD) zwangsläufig 0 — bei JEDEM Schaltmuster. Ein Vielfaches
# von 0 gibt es nicht, die Regel überspringt also grundsätzlich jeden Wert.
# Die Einstellung wäre für Schalter folgenlos und wird deshalb gar nicht erst
# angeboten: dieselbe Haltung wie bei 3.1.
#
# ZÄHLER standen hier zunächst ebenfalls, das war ein Fehlschluss. Sie haben
# mit dem Zuwachs eine tragfähige Bezugsgröße und werden deshalb erkannt —
# gemessen an einem echten Stromzähler trennen sechs Größenordnungen den
# größten normalen Zuwachs (10,1× Median) vom Ziffernfehler (56.941.875×).
_OUTLIER_BLIND_AGGREGATION_TYPES = {"switch", STATE_TYPE}


def outlier_detection_applies(aggregation_type: str) -> bool:
    """False, wenn die Ausreißer-Erkennung für diesen Typ strukturell blind
    oder strukturell dauerhaft ausgelöst ist (siehe Kommentar oben). Die
    Begründungstexte stehen in formatting.py — der Index kennt bewusst keine
    Anzeige-Labels."""
    return aggregation_type not in _OUTLIER_BLIND_AGGREGATION_TYPES


def effective_outlier_threshold(aggregation_type: str, outlier_threshold: str) -> str:
    """Die Schwelle, wie sie TATSÄCHLICH gilt — "off" für die blinden Typen,
    unabhängig vom gespeicherten Wert.

    Eine einzige Stelle dafür, damit Bereinigungsseite, Gesamt-Statistik,
    Entitätenliste und Formular nicht auseinanderlaufen können."""
    return outlier_threshold if outlier_detection_applies(aggregation_type) else "off"


# Allowlist für ORDER BY — Spaltennamen lassen sich in SQLite nicht parametrisieren,
# also nie direkt einen Request-Parameter in die Query interpolieren. Die Werte
# sind vollständige SQL-Ausdrücke (kein Freitext), deshalb auch "entity_id" hier
# als COALESCE-Ausdruck: die Tabelle zeigt primär den Anzeigenamen an, also soll
# die Sortierung "Entität" auch danach gehen, nicht nach der rohen entity_id.
_DISPLAY_NAME_EXPR = (
    "COALESCE(entities.custom_name, entities.friendly_name, entities.entity_id) COLLATE NOCASE"
)
SORTABLE_COLUMNS = {
    "entity_id": _DISPLAY_NAME_EXPR,
    "friendly_name": _DISPLAY_NAME_EXPR,
    "type": "aggregation_type",
    "resolution": "resolution",
    "retention": "retention",
    "unit": "unit",
    "rows": "MAX(row_count - deleted_count, 0)",
    "first_ts": "first_ts",
    "last_ts": "last_ts",
    "size": "size_bytes",
    "value_filter": "value_filter",
    # "off" sortiert bewusst ans Ende (aufsteigend) statt lexikografisch
    # zwischen die numerischen Werte zu rutschen ("15" < "30" < "5" als Text)
    # — CAST auf INTEGER für den natürlichen Größenvergleich.
    "gap_threshold": "CASE WHEN gap_threshold = 'off' THEN 999999 ELSE CAST(gap_threshold AS INTEGER) END",
    "outlier_threshold": "CASE WHEN outlier_threshold = 'off' THEN 999999 ELSE CAST(outlier_threshold AS INTEGER) END",
    # Nur Zähler haben die Einstellung; alle anderen („—“) ans Ende.
    "counter_decreases": "CASE WHEN aggregation_type = 'counter' THEN counter_decreases ELSE 'zz' END",
    "historic": "historic",
    # Reihenfolge der Kategorien (nicht alphabetisch); ohne Kategorie ans Ende.
    # Braucht den Join aus list_entities().
    "category": "COALESCE(cat.position, 999999)",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entities (
    entity_id TEXT PRIMARY KEY,
    aggregation_type TEXT NOT NULL,
    resolution TEXT NOT NULL DEFAULT 'raw',
    retention TEXT NOT NULL DEFAULT 'unlimited',
    decimals TEXT NOT NULL DEFAULT 'auto',
    value_filter TEXT NOT NULL DEFAULT 'off',
    value_filter_heartbeat TEXT NOT NULL DEFAULT '360',
    last_seen_ts REAL,
    receive_gaps_since REAL,
    outages_since REAL,
    ignore_values_enabled INTEGER NOT NULL DEFAULT 0,
    ignore_values TEXT NOT NULL DEFAULT '',
    gap_threshold TEXT NOT NULL DEFAULT '15',
    outlier_threshold TEXT NOT NULL DEFAULT '50',
    counter_decreases TEXT NOT NULL DEFAULT 'report',
    counter_auto_mark INTEGER NOT NULL DEFAULT 0,
    counter_auto_since REAL,
    counter_auto_halted_at REAL,
    capture_mode TEXT NOT NULL DEFAULT 'live',
    reading_days INTEGER NOT NULL DEFAULT 5,
    duplicates_auto TEXT NOT NULL DEFAULT 'inherit',
    duplicates_auto_halted_at REAL,
    unit TEXT,
    state_class TEXT,
    friendly_name TEXT,
    custom_name TEXT,
    link_label TEXT,
    link_url TEXT,
    hourly_rollup INTEGER NOT NULL DEFAULT 0,
    compact_target TEXT NOT NULL DEFAULT 'off',
    first_ts REAL,
    last_ts REAL,
    last_value REAL,
    row_count INTEGER NOT NULL DEFAULT 0,
    deleted_count INTEGER NOT NULL DEFAULT 0,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    is_favorite INTEGER NOT NULL DEFAULT 0,
    display_mode TEXT NOT NULL DEFAULT 'onoff',
    chart_options TEXT NOT NULL DEFAULT '{}',
    updated_at REAL NOT NULL
);

-- Soft-Delete für die Bereinigungs-GUI (Konzept Abschnitt 04): "nie destruktiv" —
-- Zeitstempel landen hier statt physisch aus Hot-Buffer/Parquet entfernt zu werden.
-- Eine Zeile pro gelöschtem VORKOMMEN, kein Set eindeutiger Zeitstempel: bei
-- einem Duplikat (zwei Rohwerte mit exakt demselben Zeitstempel) muss sich
-- gezielt nur eines der beiden Vorkommen entfernen lassen, ohne das andere
-- gleich mit zu löschen.
-- Zeitstempel, die bei einem Zähler mit Regel „Fehlwerte automatisch markieren“ zurückgenommen wurden:
-- sie gelten als bewusst behalten und werden von der Regel nicht erneut markiert (counter_auto.py).
CREATE TABLE IF NOT EXISTS counter_mark_ignored (
    entity_id TEXT NOT NULL,
    ts REAL NOT NULL,
    PRIMARY KEY (entity_id, ts)
);
-- Dasselbe für „Duplikate automatisch entfernen“ (duplicates_auto.py): zurückgenommene Zeitstempel
-- bleiben stehen, der stündliche Lauf nimmt sie nicht erneut mit.
CREATE TABLE IF NOT EXISTS duplicate_auto_ignored (
    entity_id TEXT NOT NULL,
    ts REAL NOT NULL,
    PRIMARY KEY (entity_id, ts)
);
CREATE TABLE IF NOT EXISTS deleted_points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_id TEXT NOT NULL,
    ts REAL NOT NULL,
    deleted_at REAL NOT NULL,
    value REAL
);
CREATE INDEX IF NOT EXISTS idx_deleted_points_entity_ts
    ON deleted_points(entity_id, ts);
CREATE INDEX IF NOT EXISTS idx_deleted_points_entity_deleted_at
    ON deleted_points(entity_id, deleted_at);

-- Merkt sich, WELCHE archivierten Monate bereits verdichtet wurden und AUF
-- WELCHES Zeitraster — zwei Zwecke: verhindert eine (je nach Typ unsichere,
-- siehe compact_raw_values()) doppelte Verdichtung, und verhindert, dass
-- rebuild_entity_rollups() das Rollup still aus den jetzt gröberen Daten neu
-- berechnet, statt den bestehenden, aus den vollen Rohdaten stammenden Stand
-- zu behalten.
-- Zuordnung Index → Text für Zustands-Entitäten (Typ "state"). text ist der
-- Rohwert aus Home Assistant und der eigentliche Schlüssel; label ist die
-- zuletzt gemeldete Übersetzung (leer, wenn HA keine kennt) und darf sich
-- ändern, ohne dass ein Archivwert angefasst werden muss.
CREATE TABLE IF NOT EXISTS entity_states (
    entity_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    text TEXT NOT NULL,
    label TEXT,
    first_seen REAL NOT NULL,
    PRIMARY KEY (entity_id, idx),
    UNIQUE (entity_id, text)
);

-- Kategorien für Entitäten (ROADMAP 1.42): eigene Ordnung der App, unabhängig
-- von Home-Assistant-Labels und vom Favoriten-Stern. position legt die
-- Sortierung in der Entitätenliste fest, color_slot (1–8) einen Platz der
-- Diagrammpalette (--chart-N). Die Zuordnung hängt bewusst nicht an der
-- Zeile in entities: So lässt sie sich auch für Entitäten vorbereiten, die
-- erst später ankommen, und beim Löschen einer Kategorie in einem Zug lösen.
CREATE TABLE IF NOT EXISTS entity_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    position INTEGER NOT NULL,
    color_slot INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS entity_category (
    entity_id TEXT PRIMARY KEY,
    category_id INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entity_category_category ON entity_category(category_id);

CREATE TABLE IF NOT EXISTS compacted_months (
    entity_id TEXT NOT NULL,
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    target_resolution TEXT NOT NULL,
    compacted_at REAL NOT NULL,
    PRIMARY KEY (entity_id, year, month)
);

-- Archiv-weite Schnappschüsse für die Statistik-Übersicht (Konzept Abschnitt 03,
-- "Verlaufs-Sparkline"/"Allgemeine Statistik-Übersicht"). Der interne
-- Wartungsplaner schreibt sie unabhängig von Seitenaufrufen stündlich fort.
CREATE TABLE IF NOT EXISTS stats_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    entity_count INTEGER NOT NULL,
    total_rows INTEGER NOT NULL,
    total_size_bytes INTEGER NOT NULL,
    extra_size_bytes INTEGER NOT NULL DEFAULT 0
);
-- extra_size_bytes: Rollups + Hot Buffer zum Zeitpunkt des Schnappschusses (0 bei
-- älteren Punkten, die nur das Archiv kannten). total_size_bytes bleibt das Archiv.

-- RAM-Verbrauch dieses Addon-Containers, stündlich über die Supervisor-API
-- abgefragt (Konzept "Über Zeitarchiv": RAM-Anzeige). Eigene Tabelle statt
-- Erweiterung von stats_snapshots, weil die Quelle eine andere ist (externer
-- Supervisor-Aufruf statt eigener Index-Aggregation) und optional bleibt —
-- ohne Supervisor (z. B. lokale Entwicklung) bleibt sie einfach leer, ohne
-- stats_snapshots zu beeinträchtigen.
CREATE TABLE IF NOT EXISTS memory_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    memory_usage_bytes INTEGER NOT NULL
);

-- App-eigene globale Einstellungen (Konzept Abschnitt 03, "Einstellungen"-
-- Bereich) — bewusst eine eigene Tabelle statt der Supervisor-options.json:
-- die schreibt/verwaltet der Supervisor selbst, ein Zugriff von hier aus würde
-- mit dessen eigener Zustandsverwaltung kollidieren. Aktuell genutzt für die
-- globalen Auflösungs-/Aufbewahrungs-Standardwerte neu erkannter Entitäten.
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Dauerhafte Historie manueller und geplanter Sicherungen. Im Gegensatz zu
-- einem reinen "last_run" bleibt damit auch nach einem Neustart sichtbar, ob
-- ein Lauf erfolgreich, fehlgeschlagen oder mitten im Schreiben abgebrochen ist.
CREATE TABLE IF NOT EXISTS backup_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger TEXT NOT NULL,
    scheduled_for REAL,
    started_at REAL,
    finished_at REAL,
    status TEXT NOT NULL,
    filename TEXT,
    size_bytes INTEGER,
    error TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_backup_jobs_created_at
    ON backup_jobs(created_at DESC);

-- Ausführungsverlauf der endgültigen Daten-Retention. Die gelöschten Mengen
-- werden mitgespeichert, damit ein automatischer Lauf später nachvollziehbar
-- bleibt und nicht nur als anonymer Zeitstempel erscheint.
CREATE TABLE IF NOT EXISTS retention_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger TEXT NOT NULL,
    scheduled_for REAL,
    started_at REAL,
    finished_at REAL,
    status TEXT NOT NULL,
    rows_deleted INTEGER,
    bytes_freed INTEGER,
    months_deleted INTEGER,
    entities_affected INTEGER,
    error TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_retention_jobs_created_at
    ON retention_jobs(created_at DESC);

-- Protokoll datensatz-verändernder Aktionen, die bisher keine Spur
-- hinterließen: Korrektur, Hinzufügen, Bereinigen, Verdichten (manuell und
-- automatisch) — Grundlage für Housekeeping → Aktivität. entity_id ist NULL
-- bei Aktionen über mehrere Entitäten hinweg (z. B. die globale Bereinigung).
-- detail ist ein freies JSON-Objekt statt einer Spalte je Aktionstyp
-- (Zeitraum/Ziel bei Verdichten, alter/neuer Wert bei Korrektur, …), damit
-- neue Aktionstypen kein Schema-Wachstum brauchen. retention_jobs/backup_jobs
-- bleiben bewusst eigene Tabellen (siehe deren Kommentare) — Housekeeping →
-- Aktivität vereint beide nur zur Anzeige, nicht im Schema.
CREATE TABLE IF NOT EXISTS entity_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_id TEXT,
    action TEXT NOT NULL,
    trigger TEXT NOT NULL,
    started_at REAL,
    finished_at REAL,
    status TEXT NOT NULL,
    rows_affected INTEGER,
    detail TEXT,
    error TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entity_actions_created_at
    ON entity_actions(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_entity_actions_entity
    ON entity_actions(entity_id, created_at DESC);

-- Persistente Idempotenz für den Live-Schreibpfad. "processing" wird vor
-- dem Dateianhang gespeichert; "done" wird gemeinsam mit den Entitäts-
-- Metadaten committed. Nach einem Crash lässt sich über die Event-ID in Hot-
-- CSV/Parquet eindeutig feststellen, ob nur der DB-Abschluss nachzuholen ist.
-- Pausen zwischen zwei empfangenen Werten (Lücken-Erkennung, Methode "receive"); abgeleitete Daten, werden beim
-- Wiederherstellen nicht übernommen. start_ts = zuletzt empfangener Wert davor, end_ts = der Wert, der die Pause
-- beendet hat.
CREATE TABLE IF NOT EXISTS receive_gaps (
    entity_id TEXT NOT NULL,
    start_ts REAL NOT NULL,
    end_ts REAL NOT NULL,
    PRIMARY KEY (entity_id, start_ts)
);
CREATE INDEX IF NOT EXISTS idx_receive_gaps_entity_end ON receive_gaps(entity_id, end_ts);

-- Zeiten, in denen ein Messwert in Home Assistant nicht verfügbar war (unavailable/unknown, Home Assistant aus, nicht
-- mehr ausgewählt); end_ts NULL = läuft noch. Anders als receive_gaps keine abgeleiteten Daten, sondern Teil des
-- Archivs: Mittelwerte nach Dauer lassen diese Zeit aus.
CREATE TABLE IF NOT EXISTS value_outages (
    entity_id TEXT NOT NULL,
    start_ts REAL NOT NULL,
    end_ts REAL,
    PRIMARY KEY (entity_id, start_ts)
);

-- Ausgeglichene Zählersprünge (counter_jump.py): Der Zuwachs des ersten Werts ab ts zählt um offset_value weniger. Die
-- Rohwerte bleiben, wie sie sind; Rückgängig löscht die Zeile. Wie value_outages Teil des Archivs, keine abgeleiteten Daten.
-- unit = Einheit von offset_value und den Werten; row_ts/row_value = der Wert, an dem ausgeglichen wurde (ts liegt davor,
-- wenn zwischen ihm und seinem Vorgänger markierte Werte liegen, die im Rollup noch mitzählen).
CREATE TABLE IF NOT EXISTS counter_jumps (
    entity_id TEXT NOT NULL,
    ts REAL NOT NULL,
    offset_value REAL NOT NULL,
    unit TEXT,
    row_ts REAL NOT NULL,
    row_value REAL NOT NULL,
    previous_ts REAL NOT NULL,
    previous_value REAL NOT NULL,
    consumed REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    PRIMARY KEY (entity_id, ts)
);

CREATE TABLE IF NOT EXISTS ingested_events (
    event_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    ts REAL NOT NULL,
    status TEXT NOT NULL,
    recorded INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    completed_at REAL
);
CREATE INDEX IF NOT EXISTS idx_ingested_events_status
    ON ingested_events(status);
CREATE INDEX IF NOT EXISTS idx_ingested_events_status_completed
    ON ingested_events(status, completed_at);
-- Entität löschen: DELETE ... WHERE entity_id = ? lief ohne diesen Index als Volldurchlauf über das ganze
-- Ereignisbuch (gemeldet: 20 bis 30 s je Entität auf einem Raspberry Pi 4).
CREATE INDEX IF NOT EXISTS idx_ingested_events_entity
    ON ingested_events(entity_id);

-- Abgelegte Charts (Konzept "Offene Punkte": eigener Bereich zum Erstellen und
-- "Ablegen" von Charts, inkl. Multi-Entitäts-Charts). entity_ids als
-- JSON-Array statt einer eigenen Verknüpfungstabelle — es gibt keine
-- Notwendigkeit, gespeicherte Charts nach einzelnen Entitäten zu durchsuchen,
-- eine eigene m:n-Tabelle wäre hier nur zusätzliche Komplexität ohne Nutzen.
-- Ein gespeichertes Chart ist eine gespeicherte ABFRAGE (Entitäten + Zeitraum-
-- Einstellungen), kein eingefrorener Schnappschuss — beim Aufruf werden die
-- Daten immer live neu geladen, wie bei der Entität-eigenen Chart-Seite auch.
CREATE TABLE IF NOT EXISTS saved_charts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    entity_ids TEXT NOT NULL,
    range_key TEXT NOT NULL DEFAULT 'day',
    continuous INTEGER NOT NULL DEFAULT 0,
    resolution_preset TEXT NOT NULL DEFAULT 'auto',
    dynamic_y_axis INTEGER NOT NULL DEFAULT 1,
    dashboard_animation INTEGER NOT NULL DEFAULT 1,
    chart_stats INTEGER NOT NULL DEFAULT 1,
    legend_metrics TEXT NOT NULL DEFAULT '["sum"]',
    legend_style TEXT NOT NULL DEFAULT 'chips',
    legend_size TEXT NOT NULL DEFAULT '',
    chart_type TEXT NOT NULL DEFAULT 'auto',
    is_favorite INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

-- Vergleichstabellen (Konzept "Offene Punkte": Vorbild Symcon-Archiv-
-- Vergleichstabellen — Zeilen = Größen, Spalten = Zeiträume). Wie
-- saved_charts eine gespeicherte ABFRAGE, kein eingefrorener Datenstand: die
-- Zellenwerte werden bei jedem Aufruf live über /api/query-multi neu gebildet
-- (table_editor.html), hier steht nur die STRUKTUR. Spalten und Zeilen als
-- eigene Tabellen statt JSON-Spalten auf saved_tables — anders als bei
-- saved_charts' entity_ids gibt es hier mehrere strukturierte Felder pro
-- Element (Zeile: Typ/Formel/fett, Spalte: Zeitraum/Offset/Vorjahr), die als
-- flaches JSON-Array unhandlich zu validieren/migrieren wären.
-- style_json: rein optische Darstellung (Zebra-Streifen, Rahmen, Dichte,
-- hervorgehobene Kopfzeile) — bewusst getrennt von Spalten/Zeilen (Struktur/
-- Berechnung), damit ein Layout-Wechsel nie die Abfrage-Definition berührt.
-- JSON statt eigener Spalten je Option: reine Präsentationsdaten, die das
-- Frontend unverändert durchreicht (main.py validiert nur grob, siehe
-- _validate_table_style()), kein Feld davon fließt in eine Berechnung ein.
CREATE TABLE IF NOT EXISTS saved_tables (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    style_json TEXT NOT NULL DEFAULT '{}',
    is_favorite INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    period_year INTEGER
);

-- Dashboard-Kacheln (Konzept "Offene Punkte", jetzt erweitert): eine einzige
-- Anheft-Tabelle für BEIDE anheftbaren Objekttypen (Charts und
-- Vergleichstabellen) statt je einer eigenen dashboard_position-Spalte auf
-- saved_charts/saved_tables — sonst wäre die Reihenfolge zwischen einem
-- Chart an Position 1 und einer Tabelle an Position 1 nicht eindeutig
-- vergleichbar. item_type/item_id statt einer Fremdschlüssel-Spalte pro Typ,
-- weil hier zwei unterschiedliche Quelltabellen gemeinsam sortiert werden.
-- links: verknüpfte Dashboards, Format siehe dashboard_link_store.py.
CREATE TABLE IF NOT EXISTS dashboards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    position INTEGER NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    locked INTEGER NOT NULL DEFAULT 0,
    is_favorite INTEGER NOT NULL DEFAULT 0,
    precise_mode INTEGER NOT NULL DEFAULT 0,
    fill_gaps INTEGER NOT NULL DEFAULT 0,
    legend_align INTEGER NOT NULL DEFAULT 0,
    period_nav INTEGER NOT NULL DEFAULT 0,
    grid_columns INTEGER NOT NULL DEFAULT 3,
    links TEXT NOT NULL DEFAULT '[]'
);

-- dashboard_id verweist auf dashboards.id — mehrere, unabhängige Dashboards
-- (Konzept "Dashboards"-Menüpunkt neben der festen Übersichtsseite), jedes
-- mit eigener Kachel-Reihenfolge/-Größe. UNIQUE erlaubt dasselbe Chart/dieselbe
-- Tabelle bewusst auf mehreren Dashboards gleichzeitig angeheftet.
CREATE TABLE IF NOT EXISTS dashboard_pins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dashboard_id INTEGER NOT NULL DEFAULT 1,
    item_type TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    -- Nur bei item_type='entity' befüllt (Werte-Kacheln, direkt angeheftete
    -- Entität ohne zugrundeliegendes Chart/Tabelle) — Entitäten haben eine
    -- entity_id (TEXT), keine eigene Integer-ID wie saved_charts/saved_tables.
    -- item_id trägt für diese Zeilen stattdessen die id der eigenen Zeile
    -- (siehe pin_entity_to_dashboard()) — dasselbe Identifikationsmuster wie
    -- bei Chart-/Tabellen-Pins, nötig damit dieselbe Entität mehrfach mit
    -- unterschiedlichen Einstellungen angeheftet werden kann (die UNIQUE-
    -- Beschränkung unten griffe sonst schon beim zweiten Pin derselben
    -- Entität, weil item_id für alle gleich wäre).
    item_entity_id TEXT,
    position INTEGER NOT NULL,
    grid_cols INTEGER NOT NULL DEFAULT 1,
    grid_rows INTEGER NOT NULL DEFAULT 1,
    show_legend INTEGER NOT NULL DEFAULT 0,
    -- Nur bei Werte-Kacheln (item_type='entity') nutzbar — kleiner
    -- Roh-Verlauf statt/neben dem reinen aktuellen Wert.
    show_sparkline INTEGER NOT NULL DEFAULT 1,
    -- Visuelle Verdichtung der 24-h-Sparkline. "raw" zeigt jeden im
    -- Zeitarchiv gespeicherten Punkt, alternativ ein Punkt je Zeit-Bucket.
    sparkline_resolution TEXT NOT NULL DEFAULT 'raw',
    -- Nur bei Werte-Kacheln: Nachkommastellen-Override für die Anzeige
    -- ("auto" = das entity-eigene Feld verwenden, sonst 0-3 wie dort).
    decimals TEXT NOT NULL DEFAULT 'auto',
    -- Nur bei Werte-Kacheln: eigener Kachel-Titel statt des entity-eigenen
    -- friendly_name — NULL/leer bedeutet "übernehmen".
    title TEXT,
    -- Nur bei Werte-Kacheln: "vor X"-Alter neben dem Wert ein-/ausblendbar —
    -- Standard an, da das bisherige (einzige) Verhalten.
    show_age INTEGER NOT NULL DEFAULT 1,
    -- Nur bei Werte-Kacheln: ab wann der Rahmen "veraltet" anzeigt (Stufen
    -- siehe staleness.py) — 'standard' ist das bisherige, einzige Verhalten.
    stale_mode TEXT NOT NULL DEFAULT 'standard',
    -- Nur bei Werte-Kacheln: das Zeitraum-Etikett ("Jahr" etc., sonst
    -- automatisch in Kennzahlen-Zeile oder Wert-Bereich platziert, siehe
    -- _tile_metric_context() in main.py) ein-/ausblendbar, unabhängig von
    -- Hauptwert/Kennzahlen — Standard an, da das bisherige (einzige)
    -- Verhalten.
    show_period INTEGER NOT NULL DEFAULT 1,
    -- Nur bei Werte-Kacheln: abgefragter Zeitraum für Sparkline UND
    -- Kennzahlen. Beides folgt bewusst demselben Fenster — zwei
    -- verschiedene Zeiträume in einer Kachel wären nicht erklärbar.
    -- 'day' ist das bisherige, fest verdrahtete Verhalten.
    range_key TEXT NOT NULL DEFAULT 'day',
    -- Nur bei Werte-Kacheln: rollierendes Fenster statt Kalendergrenze
    -- (siehe _window() in storage/query.py). 0 = "laufend", also die
    -- angefangene Kalenderperiode — das bisherige Verhalten: "Tag" meint
    -- damit ab Mitternacht, nicht die letzten 24 Stunden.
    continuous INTEGER NOT NULL DEFAULT 0,
    -- Nur bei Werte-Kacheln: welche Kennzahl die große Zahl der Kachel ist.
    -- 'last' (Standard) = aktueller Wert wie bisher, sonst eine Aggregation
    -- über range_key ('min'/'avg'/'max'/'sum'). Die Schlüssel sind die von
    -- _table_aggregates() in api_routes.py, weil dieselbe Funktion die Werte
    -- berechnet — NICHT die der Chart-Legende, die 'average' statt 'avg'
    -- schreibt (_ENTITY_LEGEND_METRIC_LABELS in main.py).
    primary_metric TEXT NOT NULL DEFAULT 'last',
    -- Nur bei Werte-Kacheln: zusätzliche Kennzahlen-Zeile unter dem Wert,
    -- als kommagetrennte Teilmenge von min/avg/max/sum in dieser
    -- Reihenfolge. Leer = keine Zeile, also das bisherige Verhalten.
    stats_metrics TEXT NOT NULL DEFAULT '',
    -- Nur bei Werte-Kacheln einer Zustands-Entität (ROADMAP 1.29): 'strip' =
    -- aktueller Zustand, "seit" und Streifen der letzten 24 h (ab zwei Spalten
    -- dazu die Anteile der letzten 7 Tage), 'donut' = Anteile im Zeitraum
    -- range_key mit dem aktuellen Zustand in der Mitte.
    state_view TEXT NOT NULL DEFAULT 'strip',
    UNIQUE(dashboard_id, item_type, item_id, item_entity_id)
);

-- Eine Spalte = ein Zeitraum ("2026", "Aug VJ", "Heute", …) — label ist frei
-- wählbarer Text (Konzept: deckt sich NICHT 1:1 mit range_key, "Aug VJ" ist
-- eine Beschriftung, keine Berechnungsvorschrift), range_key/offset/
-- year_over_year sind die tatsächliche Abfrage (dieselbe Perioden-Logik wie
-- Charts, query._window()).
CREATE TABLE IF NOT EXISTS table_columns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    label TEXT NOT NULL,
    range_key TEXT NOT NULL DEFAULT 'month',
    offset INTEGER NOT NULL DEFAULT 0,
    year_over_year INTEGER NOT NULL DEFAULT 0,
    decimals TEXT NOT NULL DEFAULT 'auto',
    hidden INTEGER NOT NULL DEFAULT 0,
    group_label TEXT NOT NULL DEFAULT '',
    heatmap INTEGER NOT NULL DEFAULT 0,
    width INTEGER,
    in_sum INTEGER NOT NULL DEFAULT 1
);

-- Eine Zeile ist eine von drei Arten (Konzept: v1 entity, v2 group, v3
-- formula — hier direkt alle drei gemeinsam umgesetzt, nicht nacheinander):
-- "entity" (eine einzelne Entität, entity_ids hat genau 1 Element),
-- "group" (mehrere Entitäten zu einer Summen-Zeile zusammengefasst,
-- entity_ids beliebig viele Elemente — dieselbe Bedeutung wie "group" bei
-- entity_ids, nur ohne eigene entity_groups-Tabelle: eine Gruppe ist hier
-- nur innerhalb EINER Tabellenzeile gültig, kein eigenständiges,
-- wiederverwendbares Objekt, siehe Kommentar dazu in main.py),
-- "formula" (formula referenziert andere Zeilen dieser Tabelle über deren
-- Buchstaben-Kürzel, z. B. "A / B * 100", ausgewertet client-seitig).
-- bold hebt eine Zeile optisch hervor (Konzept: "fett hervorgehobene
-- Summen-Zeilen").
CREATE TABLE IF NOT EXISTS table_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    label TEXT NOT NULL,
    row_type TEXT NOT NULL DEFAULT 'entity',
    entity_ids TEXT NOT NULL DEFAULT '[]',
    formula TEXT NOT NULL DEFAULT '',
    formula_unit TEXT NOT NULL DEFAULT '',
    bold INTEGER NOT NULL DEFAULT 0,
    aggregation TEXT NOT NULL DEFAULT 'auto',
    hidden INTEGER NOT NULL DEFAULT 0,
    show_label INTEGER NOT NULL DEFAULT 0,
    accent INTEGER NOT NULL DEFAULT 0,
    percent_of_total INTEGER NOT NULL DEFAULT 0,
    sum_mode TEXT NOT NULL DEFAULT 'auto',
    hide_if_empty INTEGER NOT NULL DEFAULT 0,
    hide_line INTEGER NOT NULL DEFAULT 0,
    display_format TEXT NOT NULL DEFAULT 'auto'
);
"""


class DeletedCounts(dict):
    """Zeitstempel → Anzahl der als gelöscht markierten Vorkommen (wie bisher ein dict[float, int]) und dazu
    ``values_by_ts``: Zeitstempel → Werte jener Markierungen, die den Wert der markierten Zeile kennen (in der
    Reihenfolge des Markierens). Beides zusammen sagt filter_deleted_occurrences(), WELCHE Zeile bei mehreren mit
    demselben Zeitstempel gemeint ist; ohne Werte gilt die Reihenfolge (Zeitstempel, Wert)."""

    def __init__(self, counts=(), values_by_ts: dict[float, list[float]] | None = None):
        super().__init__(counts)
        self.values_by_ts: dict[float, list[float]] = dict(values_by_ts or {})

    def subset(self, keep) -> "DeletedCounts":
        """Nur die Zeitstempel, für die keep(ts) gilt (z. B. ein Monat), samt ihrer Werte."""
        return DeletedCounts(
            ((ts, count) for ts, count in self.items() if keep(ts)),
            {ts: values for ts, values in self.values_by_ts.items() if keep(ts)},
        )


def deleted_values_of(deleted: dict) -> dict[float, list[float]]:
    return getattr(deleted, "values_by_ts", None) or {}


def marked_positions(values: list[float], count: int, marked_values: list[float]) -> set[int]:
    """Welche Zeilen eines Zeitstempels markiert sind. ``values``: die Werte seiner Zeilen in der Anzeigereihenfolge,
    ``count``: wie viele Vorkommen markiert sind, ``marked_values``: Werte der Markierungen, die ihre Zeile kennen.
    Zuerst fällt je bekanntem Wert die erste Zeile mit genau diesem Wert weg (hat sie sich inzwischen geändert, zählt
    die Markierung wie eine ohne Wert), danach vom Rest die ersten Zeilen, bis ``count`` erreicht ist."""
    picked: set[int] = set()
    for wanted in marked_values:
        if len(picked) >= count:
            break
        for position, value in enumerate(values):
            if position not in picked and value == wanted:
                picked.add(position)
                break
    for position in range(len(values)):
        if len(picked) >= count:
            break
        picked.add(position)
    return picked


def filter_deleted_occurrences(rows: list[tuple], deleted_counts: dict[float, int]) -> list[tuple]:
    """Entfernt aus rows genau so viele Vorkommen je Zeitstempel wie in
    deleted_counts hinterlegt — NICHT pauschal alle Zeilen mit diesem
    Zeitstempel. rows muss in einer stabilen, deterministischen Reihenfolge
    vorliegen (z. B. sortiert), sonst würde bei einem Duplikat mal die eine,
    mal die andere Zeile verschwinden. Gemeinsam von cleanup.py und query.py
    genutzt, damit Bereinigungs-Tabelle und Chart-Anzeige nach dem Löschen
    einer einzelnen Duplikat-Zeile konsistent bleiben.

    Trägt deleted_counts Werte (DeletedCounts.values_by_ts), fällt je Markierung die Zeile mit diesem Wert weg,
    siehe marked_positions(); sonst die ersten n Vorkommen in der Reihenfolge von rows.

    Tupel-Form-neutral (liest nur row[0] als Zeitstempel und row[1] als Wert, gibt die Zeile
    unverändert zurück) — cleanup.py reicht beim Archiv-Purge auch
    (ts, value, min_value, max_value)-Zeilen durch, query.py weiterhin
    (ts, value)."""
    marked_values = deleted_values_of(deleted_counts)
    if marked_values:
        by_ts: dict[float, list[int]] = {}
        for position, row in enumerate(rows):
            if row[0] in deleted_counts:
                by_ts.setdefault(row[0], []).append(position)
        drop: set[int] = set()
        for ts, positions in by_ts.items():
            picked = marked_positions(
                [rows[position][1] for position in positions], deleted_counts[ts], marked_values.get(ts, [])
            )
            drop.update(positions[i] for i in picked)
        return [row for position, row in enumerate(rows) if position not in drop]
    remaining = dict(deleted_counts)
    kept: list[tuple] = []
    for row in rows:
        ts = row[0]
        skip = remaining.get(ts, 0)
        if skip > 0:
            remaining[ts] = skip - 1
            continue
        kept.append(row)
    return kept


def derive_type(domain: str, state_class: str | None) -> str:
    """Leitet den Zeitarchiv-Typ aus Domain/state_class ab (Konzept Abschnitt 03)."""
    if domain in SWITCH_DOMAINS or domain in PRESENCE_DOMAINS:
        return "switch"
    if state_class in COUNTER_STATE_CLASSES:
        return "counter"
    return "standard"


def _ts_ok(ts: float | None) -> bool:
    """Ein Zeitstempel, den der Index als Grenze übernehmen darf: keiner (NULL), oder endlich und nicht nach 2100.
    Ein Unsinnswert in ``first_ts``/``last_ts`` ließ Seiten mit einem 500 scheitern und bliebe durch MAX() stehen."""
    return ts is None or (math.isfinite(ts) and ts <= MAX_EVENT_TS)


def _jump_unit_factor(stored: str | None, current: str | None) -> float:
    """Faktor vom gespeicherten Versatz auf die heutige Einheit der Entität; 1, wenn nichts umzurechnen ist."""
    factor = conversion_factor(stored, current)
    return 1.0 if factor is None else factor


class IndexBusy(RuntimeError):
    """Das Index-Lock wurde nicht innerhalb von INDEX_LOCK_TIMEOUT_SECONDS
    erhalten — z. B. weil eine andere Operation (VACUUM, ein sehr großer
    Import) es gerade legitim lange hält, oder im schlimmsten Fall ein
    Programmierfehler denselben Thread erneut darauf warten lässt."""


INDEX_LOCK_TIMEOUT_SECONDS = 8.0
# Fenster, über das IndexBusy-Vorkommen für die Meldung "kurzzeitige
# Datenbank-Überlastung" gezählt werden (siehe notices.py).
_BUSY_EVENTS_WINDOW_SECONDS = 24 * 60 * 60


class _TimeoutLock:
    """threading.Lock mit Timeout beim Erwerb statt endlosem Blockieren.

    Dieselbe with-Schnittstelle wie ein normales Lock, deshalb an jeder der
    ~110 bestehenden "with self._lock, self._conn:"-Stellen einsetzbar, ohne
    sie einzeln anzufassen — nur das Lock-Objekt selbst wird ausgetauscht.

    Heilt insbesondere einen Self-Deadlock (derselbe Thread versucht, ein
    von ihm selbst bereits gehaltenes Lock erneut zu erwerben, z. B. ein
    on_type_change-Callback, der intern eine weitere Index-Methode aufruft):
    die IndexBusy-Exception verlässt den äußeren with-Block, dessen
    __exit__ gibt das ursprünglich erworbene Lock frei — statt für immer zu
    hängen, scheitert die Operation nach INDEX_LOCK_TIMEOUT_SECONDS sichtbar
    und die App bleibt für alle anderen Anfragen weiter benutzbar."""

    def __init__(self, timeout: float = INDEX_LOCK_TIMEOUT_SECONDS) -> None:
        self._lock = threading.Lock()
        self._timeout = timeout
        self._busy_events: deque[float] = deque()

    def __enter__(self) -> None:
        timing.enter("index_lock")
        try:
            acquired = self._lock.acquire(timeout=self._timeout)
        finally:
            timing.leave()
        if not acquired:
            now = time.time()
            self._busy_events.append(now)
            while self._busy_events and now - self._busy_events[0] > _BUSY_EVENTS_WINDOW_SECONDS:
                self._busy_events.popleft()
            raise IndexBusy(
                tr("Index-Lock nicht innerhalb von {_timeout:g}s erhalten", _timeout=self._timeout)
            )
        # Bis zur Freigabe arbeitet die Datenbank, das Festschreiben eingeschlossen ("with self._lock, self._conn").
        timing.enter("index")

    def __exit__(self, *exc_info: object) -> None:
        timing.leave()
        self._lock.release()

    def recent_busy_events(self, window_seconds: float = _BUSY_EVENTS_WINDOW_SECONDS) -> int:
        """Anzahl IndexBusy-Vorkommen innerhalb der letzten window_seconds —
        für die Meldung "kurzzeitige Datenbank-Überlastung" (notices.py)."""
        cutoff = time.time() - window_seconds
        return sum(1 for ts in self._busy_events if ts >= cutoff)


class Index:
    """Dünner Wrapper um die SQLite-Datenbank. Ein Lock für alle schreibenden
    und die meisten lesenden Zugriffe, weil sqlite3 hier aus mehreren
    FastAPI-Requests parallel angesprochen werden kann.

    Ausnahme (Phase 2 von ROADMAP.md 1.14): die häufigsten reinen
    Lesepfade — get_entity()/get_setting()/list_entities() — laufen über
    _read_conn() auf einer eigenen, kurzlebigen Connection statt über
    self._lock/self._conn. Unter WAL (Phase 1) blockieren sie dadurch
    weder einen laufenden Schreibvorgang noch werden sie von ihm blockiert.
    Bewusst nur diese drei, nicht alle ~117 Methoden: jede Umstellung
    braucht die Zusicherung, dass die Methode WIRKLICH nichts schreibt
    (auch keinen Cache) — siehe _read_conn()."""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db_path = db_path
        self._lock = _TimeoutLock()
        # Zähler je Entität, der bei jeder Markierung/Rücknahme steigt (siehe finding_generation()).
        self._finding_generations: dict[str, int] = {}
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._read_local = threading.local()
        self._read_conns: list[tuple[threading.Thread, sqlite3.Connection]] = []
        self._read_conns_registry_lock = threading.Lock()
        # Phase 1 von ROADMAP.md 1.14 (Index/Storage-Lock-Umbau): WAL statt
        # des SQLite-Standard-Rollback-Journals — Leser blockieren Schreiber
        # nicht mehr und umgekehrt. Ändert für sich allein noch NICHTS an der
        # Nebenläufigkeit (self._lock bleibt bestehen, weiterhin eine
        # geteilte Connection für alle ~117 Aufrufstellen), legt aber die
        # Grundlage für spätere Phasen (eigene Lese-Connections). synchronous
        # NORMAL ist die mit WAL übliche Paarung — FULL wäre unnötig
        # vorsichtig, sobald WAL selbst schon Konsistenz nach einem Absturz
        # garantiert. Backups sind davon unberührt: sie laufen ausschließlich
        # über SQLites eigene Backup-API (_copy_sqlite_database() in
        # storage/backup.py), die WAL-Inhalte korrekt mit einliest, nie über
        # eine rohe Kopie der Datei allein — siehe auch
        # apply_pending_restore() dort für den Restore-seitigen Teil
        # (Aufräumen alter index.sqlite-wal/-shm-Reste).
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)
            self._migrate()

    def _read_conn(self) -> sqlite3.Connection:
        """Eigene, langlebige Lese-Connection je Thread (uvicorn bedient
        synchrone Routen über einen Thread-Pool — kein Verbindungsaufbau pro
        Request nötig). mode=ro statt einer normalen Connection: eine rein
        lesende Absicht, die SQLite selbst durchsetzt, nicht nur Konvention.
        Unter WAL (Phase 1) braucht auch eine mode=ro-Connection Schreib-
        zugriff auf die -shm-Datei (SQLite-Eigenheit, keine echte
        Schreibabsicht auf die Hauptdatei) — im Datenverzeichnis der App
        gegeben.

        KEIN self._lock: genau das ist der Zweck dieser Methode. Nur für
        Methoden geeignet, die nachweislich ausschließlich lesen — siehe
        Klassen-Docstring.

        check_same_thread=False trotz strikter Ein-Thread-Nutzung über
        threading.local(): close() muss alle je Thread geöffneten
        Lese-Connections einsammeln können, meist vom AUFRUFER-Thread aus,
        nicht von dem, der sie ursprünglich geöffnet hat — ohne das Flag
        wirft schon dieser abschließende close() einen ProgrammingError."""
        conn = getattr(self._read_local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(f"file:{self._db_path}?mode=ro", uri=True, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            self._read_local.conn = conn
            with self._read_conns_registry_lock:
                # The anyio thread pool retires idle workers after 10 s, so
                # threads come and go all the time. Close the connections of
                # threads that no longer exist; otherwise the registry keeps
                # them alive and each one holds two file descriptors
                # (index.sqlite + -wal) until the process runs out of them.
                alive = []
                for thread, stale in self._read_conns:
                    if thread.is_alive():
                        alive.append((thread, stale))
                    else:
                        stale.close()
                alive.append((threading.current_thread(), conn))
                self._read_conns = alive
        return conn

    def _migrate(self) -> None:
        """Fügt Spalten nach, die es in einer schon laufenden Datenbank noch nicht gibt
        (z. B. friendly_name, nachträglich in Phase 2 ergänzt) — CREATE TABLE IF NOT EXISTS
        allein reicht dafür nicht, das legt nur neue Tabellen an."""
        # Externes Backup-Ziel (BACKUP_EXTERN_KONZEPT.md): Übertragungsstatus je
        # Backup-Lauf. NULL = nie übertragen (Backups von vor der Einrichtung).
        bj_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(backup_jobs)")}
        for column, ddl in (
            ("external_status", "TEXT"),
            ("external_target", "TEXT"),
            ("external_finished_at", "REAL"),
            ("external_error", "TEXT"),
        ):
            if column not in bj_columns:
                self._conn.execute(f"ALTER TABLE backup_jobs ADD COLUMN {column} {ddl}")
        ss_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(stats_snapshots)")}
        if "extra_size_bytes" not in ss_columns:
            self._conn.execute("ALTER TABLE stats_snapshots ADD COLUMN extra_size_bytes INTEGER NOT NULL DEFAULT 0")
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(entities)")}
        if "friendly_name" not in columns:
            self._conn.execute("ALTER TABLE entities ADD COLUMN friendly_name TEXT")
        if "decimals" not in columns:
            self._conn.execute("ALTER TABLE entities ADD COLUMN decimals TEXT NOT NULL DEFAULT 'auto'")
        if "value_filter" not in columns:
            self._conn.execute("ALTER TABLE entities ADD COLUMN value_filter TEXT NOT NULL DEFAULT 'off'")
        if "receive_gaps_since" not in columns:
            # Ab wann Empfangs-Lücken festgehalten werden (erster Wert nach dem Einbau); davor gibt es keine.
            self._conn.execute("ALTER TABLE entities ADD COLUMN receive_gaps_since REAL")
        if "outages_since" not in columns:
            # Ab wann die Integration Ausfälle dieser Entität meldet; davor ist unbekannt, ob Stille ein Ausfall war.
            self._conn.execute("ALTER TABLE entities ADD COLUMN outages_since REAL")
        if "last_seen_ts" not in columns:
            # Zuletzt EMPFANGEN (auch wenn der Wert verworfen wurde); ohne Eintrag gilt last_ts.
            self._conn.execute("ALTER TABLE entities ADD COLUMN last_seen_ts REAL")
        if "value_filter_heartbeat" not in columns:
            self._conn.execute(
                "ALTER TABLE entities ADD COLUMN value_filter_heartbeat TEXT NOT NULL DEFAULT '360'"
            )
        if "ignore_values_enabled" not in columns:
            self._conn.execute("ALTER TABLE entities ADD COLUMN ignore_values_enabled INTEGER NOT NULL DEFAULT 0")
        if "ignore_values" not in columns:
            self._conn.execute("ALTER TABLE entities ADD COLUMN ignore_values TEXT NOT NULL DEFAULT ''")
        if "last_value" not in columns:
            self._conn.execute("ALTER TABLE entities ADD COLUMN last_value REAL")
        if "gap_threshold" not in columns:
            self._conn.execute("ALTER TABLE entities ADD COLUMN gap_threshold TEXT NOT NULL DEFAULT '15'")
        if "outlier_threshold" not in columns:
            self._conn.execute("ALTER TABLE entities ADD COLUMN outlier_threshold TEXT NOT NULL DEFAULT '50'")
        if "counter_decreases" not in columns:
            # "report" = Rückgänge eines Zählers werden markiert/gemeldet (Standard),
            # "allow" = der Zähler setzt sich planmäßig zurück (siehe counter_bulk.py).
            self._conn.execute("ALTER TABLE entities ADD COLUMN counter_decreases TEXT NOT NULL DEFAULT 'report'")
        for column, ddl in (
            ("counter_auto_mark", "INTEGER NOT NULL DEFAULT 0"),
            ("counter_auto_since", "REAL"),
            ("counter_auto_halted_at", "REAL"),
            # „manual“ = von Hand abgelesen, bis zum Tag reading_days zählt der Stand zum Vormonat (manual_reading.py)
            ("capture_mode", "TEXT NOT NULL DEFAULT 'live'"),
            ("reading_days", "INTEGER NOT NULL DEFAULT 5"),
            # „inherit“ = folgt dem globalen Schalter, „off“ = Ausnahme (duplicates_auto.py)
            ("duplicates_auto", "TEXT NOT NULL DEFAULT 'inherit'"),
            ("duplicates_auto_halted_at", "REAL"),
        ):
            if column not in columns:
                self._conn.execute(f"ALTER TABLE entities ADD COLUMN {column} {ddl}")
        if "is_favorite" not in columns:
            # Favoriten (Konzept-Erweiterung) — Entitäten lassen sich markieren,
            # um sie in der Übersicht/Liste immer oben zu finden.
            self._conn.execute("ALTER TABLE entities ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0")
        if "display_mode" not in columns:
            # Nur für aggregation_type "switch" relevant (binary_sensor/switch/
            # input_boolean): steuert, ob Charts die Bucket-Werte (on_seconds)
            # als Dauer (h/m) oder als Rohwert/AN-Anteil anzeigen. 'onoff' erhält
            # das bisherige Verhalten für alle bestehenden Entitäten bei.
            self._conn.execute("ALTER TABLE entities ADD COLUMN display_mode TEXT NOT NULL DEFAULT 'onoff'")
        if "historic" not in columns:
            # „Historisch“: die Entität bekommt bewusst keine neuen Werte mehr
            # (archivierte Zähler, stillgelegte Geräte). Sie zählt dann nicht
            # mehr als inaktiv (Housekeeping-Liste, Status-Kachel, Meldung).
            # Daten, Charts und Rotation bleiben unberührt. Default 0 = bisheriges
            # Verhalten.
            self._conn.execute("ALTER TABLE entities ADD COLUMN historic INTEGER NOT NULL DEFAULT 0")
        if "historic_since" not in columns:
            # Zeitpunkt der Markierung und Zeilenzahl dazu: Grundlage der Warnung
            # „liefert noch Werte“ (Housekeeping → Historische Entitäten). Die
            # Markierung selbst bleibt trotz neuer Werte bestehen, damit eine
            # zu Unrecht markierte, laufende Entität auffällt statt stillschweigend
            # wieder in der Inaktiv-Liste zu landen. NULL bei Markierungen aus der
            # Zeit davor: dort gibt es keinen Bezugspunkt, also keine Warnung.
            self._conn.execute("ALTER TABLE entities ADD COLUMN historic_since REAL")
            self._conn.execute("ALTER TABLE entities ADD COLUMN historic_rows INTEGER")
        if "chart_options" not in columns:
            # Individuelle Übersteuerung der Chart-Optionen (Optionen-Menü auf
            # der Entität-eigenen Chart-Seite, entity_detail.html) — ein
            # JSON-Objekt mit dem VOLLSTÄNDIGEN Options-Stand dieser Entität.
            # Leer ('{}'), solange niemand etwas geändert hat: dann gelten die
            # globalen Standardwerte (Setting "entity_chart_defaults", siehe
            # main.py). Sobald die Entität zum ersten Mal eine Option ändert,
            # wird der gesamte aktuelle Stand hier gespeichert ("forkt" von
            # den Defaults ab) — spätere Änderungen an den globalen Defaults
            # wirken sich auf bereits individualisierte Entitäten dann nicht
            # mehr aus, bis sie über "Auf Standard zurücksetzen" wieder auf
            # '{}' zurückgesetzt werden.
            self._conn.execute("ALTER TABLE entities ADD COLUMN chart_options TEXT NOT NULL DEFAULT '{}'")
        if "custom_name" not in columns:
            # App-eigener Anzeigename je Entität (Konzept-Erweiterung, unabhängig
            # von HA): überschreibt friendly_name nur in der Darstellung, NICHT
            # in der Datenbank/HA selbst. HA-Syncs (get_or_create_entity) fassen
            # diese Spalte nie an, ein gesetzter Wert übersteht also jeden
            # Reimport unverändert. NULL/leer bedeutet "kein Override" — dann
            # gilt weiterhin friendly_name, siehe _DISPLAY_NAME_EXPR.
            self._conn.execute("ALTER TABLE entities ADD COLUMN custom_name TEXT")
        # Eigener Link (ROADMAP 1.104): Beschriftung und Adresse des Knopfs im Verlauf. NULL = kein Link.
        for column in ("link_label", "link_url"):
            if column not in columns:
                self._conn.execute(f"ALTER TABLE entities ADD COLUMN {column} TEXT")
        if "hourly_rollup" not in columns:
            # Zähler-Entitäten, die im Energiedashboard als Rolle (Netzbezug,
            # Einspeisung, Erzeuger, Verbraucher, Speicher) zugeordnet sind,
            # bekommen zusätzlich zur normalen Tages-Rollup-Stufe (FINE_LEVEL
            # in rollup.py) eine feinere Stunden-Rollup-Stufe persistiert —
            # Grundlage für die wochentagsweise Aggregation im Tageslastprofil
            # über Monats-/Jahreszeiträume. Wird beim Speichern der
            # Energiedashboard-Konfiguration automatisch gesetzt/entfernt
            # (siehe energiedashboard_routes.py), nicht manuell editierbar.
            self._conn.execute("ALTER TABLE entities ADD COLUMN hourly_rollup INTEGER NOT NULL DEFAULT 0")
        if "compact_target" not in columns:
            # Ziel-Zeitraster für die rückwirkende Verdichtung archivierter
            # Monate (Roadmap "Verdichten") — 'off' erhält das bisherige
            # Verhalten (keine automatische/manuelle Verdichtung) für alle
            # bestehenden Entitäten bei.
            self._conn.execute("ALTER TABLE entities ADD COLUMN compact_target TEXT NOT NULL DEFAULT 'off'")

        dp_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(deleted_points)")}
        if "id" not in dp_columns:
            # Ältere Version hatte PRIMARY KEY (entity_id, ts) und konnte deshalb nur
            # EINEN gelöschten Zustand pro Zeitstempel abbilden — bei Duplikaten
            # (zwei Rohwerte mit demselben Zeitstempel) ließ sich so nie nur eines
            # der beiden Vorkommen entfernen. ALTER TABLE kann in SQLite keine
            # PRIMARY-KEY-Beschränkung entfernen, deshalb Tabelle neu aufbauen.
            self._conn.execute("ALTER TABLE deleted_points RENAME TO deleted_points_old")
            self._conn.execute(
                """CREATE TABLE deleted_points (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    entity_id TEXT NOT NULL,
                    ts REAL NOT NULL,
                    deleted_at REAL NOT NULL
                )"""
            )
            self._conn.execute(
                "INSERT INTO deleted_points (entity_id, ts, deleted_at) "
                "SELECT entity_id, ts, deleted_at FROM deleted_points_old"
            )
            self._conn.execute("DROP TABLE deleted_points_old")
            dp_columns = {"id", "entity_id", "ts", "deleted_at"}
        if "value" not in dp_columns:
            # Der Wert der markierten Zeile (nur wenn beim Markieren bekannt): bei einem Zeitstempel mit mehreren
            # Zeilen trifft die Markierung genau diese statt „die erste“. Ältere Markierungen bleiben NULL.
            self._conn.execute("ALTER TABLE deleted_points ADD COLUMN value REAL")

        # Beim Neuaufbau der alten deleted_points-Tabelle werden deren Indizes
        # zusammen mit der umbenannten Alttabelle entfernt. Deshalb hier nach
        # sämtlichen Schema-Migrationen idempotent erneut sicherstellen.
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_deleted_points_entity_ts "
            "ON deleted_points(entity_id, ts)"
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_deleted_points_entity_deleted_at "
            "ON deleted_points(entity_id, deleted_at)"
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ingested_events_status_completed "
            "ON ingested_events(status, completed_at)"
        )

        if "deleted_count" not in columns:
            # Vorher wurde die Anzahl gelöschter Vorkommen je Entität bei jedem
            # Aufruf frisch aus deleted_points aggregiert (LEFT JOIN, ZP-003 in
            # PERFORMANCE.md) — bei 1,5 Mio. Löschmarkierungen ~75-78 ms pro
            # Seitenaufruf/Tastendruck in der Entitätenliste. deleted_count wird
            # jetzt als gepflegte Spalte geführt (siehe mark_deleted(),
            # undo_last_deleted_batch(), remove_deleted_points(),
            # clear_entity_data()) und einmalig aus dem bisherigen Bestand
            # zurückgerechnet, damit bereits markierte Löschungen nicht auf 0
            # zurückfallen.
            self._conn.execute("ALTER TABLE entities ADD COLUMN deleted_count INTEGER NOT NULL DEFAULT 0")
            self._conn.execute(
                """UPDATE entities SET deleted_count = (
                    SELECT COUNT(*) FROM deleted_points dp WHERE dp.entity_id = entities.entity_id
                )"""
            )

        sc_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(saved_charts)")}
        if "entity_names" not in sc_columns:
            # Optionale, individuelle Anzeigenamen je Entität innerhalb eines
            # Charts (Konzept "Offene Punkte") — JSON-Objekt {entity_id: name},
            # nur Einträge mit tatsächlicher Überschreibung, fehlende Entitäten
            # fallen weiterhin auf ihren friendly_name zurück.
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN entity_names TEXT NOT NULL DEFAULT '{}'")
        if "hidden_entity_ids" not in sc_columns:
            # Ausgeblendete Serien — JSON-Liste von entity_ids. Die Entität
            # bleibt in entity_ids und behält damit Reihenfolge und Farbe (die
            # hängt an der Position, siehe colorIndexFor() in
            # chart_editor.js), wird aber nicht abgefragt und nicht
            # gezeichnet. Eigene Spalte statt eines Markers in entity_ids,
            # damit alter Code, der nur entity_ids liest, unverändert die
            # vollständige Auswahl sieht.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN hidden_entity_ids TEXT NOT NULL DEFAULT '[]'"
            )
        if "dashboard_position" not in sc_columns:
            # Historische Zwischenlösung (siehe Migration unten) — Dashboard-
            # Kacheln leben inzwischen in der typübergreifenden dashboard_pins-
            # Tabelle, diese Spalte wird nur noch für eine einmalige
            # Übernahme alter Daten gebraucht, dann nie wieder beschrieben.
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN dashboard_position INTEGER")
        if "is_favorite" not in sc_columns:
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0")
        if "resolution_preset" not in sc_columns:
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN resolution_preset TEXT NOT NULL DEFAULT 'auto'"
            )
        if "dynamic_y_axis" not in sc_columns:
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN dynamic_y_axis INTEGER NOT NULL DEFAULT 1"
            )
        if "dashboard_animation" not in sc_columns:
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN dashboard_animation INTEGER NOT NULL DEFAULT 1"
            )
        if "chart_stats" not in sc_columns:
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN chart_stats INTEGER NOT NULL DEFAULT 1"
            )
        if "legend_metrics" not in sc_columns:
            # Welche Kennzahlen die Legenden-Chips zeigen (Min/Max/Ø/Summe,
            # siehe chart-legend-item im Template) — jetzt pro Chart
            # konfigurierbar, standardmäßig nur Summe aktiv.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN legend_metrics TEXT NOT NULL DEFAULT "
                "'[\"sum\"]'"
            )
        if "legend_style" not in sc_columns:
            # Chips oder Tabelle (Optionen-Menü, "Legenden-Stil") — siehe
            # legend_metrics oben, dieselbe Konfigurierbarkeit pro Chart.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN legend_style TEXT NOT NULL DEFAULT 'chips'"
            )
        if "legend_size" not in sc_columns:
            # Legendengröße je Chart (ROADMAP 1.52): leer = folgt der globalen
            # Einstellung "Legendengröße", sonst "normal" oder "small".
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN legend_size TEXT NOT NULL DEFAULT ''"
            )
        if "chart_type" not in sc_columns:
            # "auto" (Linie/Balken je Serie automatisch, siehe query.py) oder
            # "timeline" (AN-Intervalle, nur wählbar wenn alle Serien Schalter
            # sind) — dieselbe Konvention wie entities.chart_options auf der
            # Entität-eigenen Chart-Seite (dort zusätzlich "line"/"bar" als
            # explizite Wahl, hier nicht nötig, da Linie/Balken pro Serie
            # ohnehin automatisch feststehen).
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN chart_type TEXT NOT NULL DEFAULT 'auto'"
            )
        if "show_values" not in sc_columns:
            # "Werte anzeigen" (Optionen-Menü, "Darstellung") — bislang nur ein
            # Laufzeit-Alpine-Feld ohne Persistenz (chart_editor.html setzte es
            # bei jedem Laden stumm auf false zurück); jetzt wie chart_stats/
            # dynamic_y_axis ein gespeichertes Chart-Feld, damit auch die
            # Dashboard-Kachel-Vorschau (main.py _dashboard_tiles_context())
            # dieselbe Einstellung übernehmen kann.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN show_values INTEGER NOT NULL DEFAULT 0"
            )
        if "average_line" not in sc_columns:
            # "Durchschnittslinie" (Optionen-Menü, "Darstellung") — eine
            # waagerechte markLine je Serie beim Durchschnitt der GEZEICHNETEN
            # Punkte. Bewusst ein eigenes Chart-Feld statt einer Ableitung aus
            # legend_metrics: die Legende beantwortet "wie hoch ist der
            # Durchschnitt", die Linie "wo liegt er im Bild" — das eine will
            # man oft ohne das andere.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN average_line INTEGER NOT NULL DEFAULT 0"
            )
        if "area_fill" not in sc_columns:
            # "Fläche" (Optionen-Menü, "Darstellung") — dezente Füllfläche unter
            # Linien-Serien. War auf der Dashboard-Kachel (dashboard-tiles.js)
            # schon immer fest an, auf der Chart-Seite selbst (chart_editor.js)
            # dagegen bislang gar nicht vorhanden — dieselbe Inkonsistenz wie
            # seinerzeit bei show_values. Default AN (nicht 0 wie show_values/
            # average_line): das entspricht dem bisherigen, unveränderten
            # Verhalten der Dashboard-Kachel, bestehende Charts sehen dort mit
            # der neuen Spalte also unverändert aus.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN area_fill INTEGER NOT NULL DEFAULT 1"
            )
        if "raw" not in sc_columns:
            # "Rohwerte" (Optionen-Menü, "Daten") — Einzelwerte statt Buckets.
            # Wurde bislang nur im Editor-Zustand gehalten (fest false beim
            # Öffnen) und beim Speichern verworfen, der Schalter sprang bei
            # jedem Aufruf zurück. Default AUS: das entspricht dem bisherigen
            # Verhalten bestehender Charts.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN raw INTEGER NOT NULL DEFAULT 0"
            )
        if "show_points" not in sc_columns:
            # "Punkte" (Optionen-Menü, "Darstellung") — Datenpunkte auf der
            # Linie markieren. Wurde bislang nur im Editor-Zustand gehalten und
            # beim Speichern verworfen; die Dashboard-Kachel zeichnete deshalb
            # nie Punkte. Default AUS: das entspricht dem bisherigen Aussehen.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN show_points INTEGER NOT NULL DEFAULT 0"
            )
        if "decimals" not in sc_columns:
            # Nachkommastellen-Übersteuerung (Optionen-Menü, "Darstellung") —
            # "auto" übernimmt weiterhin je Serie deren eigene entities.decimals-
            # Einstellung, sonst gilt dieser Wert für ALLE Serien des Charts
            # einheitlich (main.py chart_editor.html render()). Dieselbe
            # Konvention wie entities.decimals/dashboard_pins.decimals.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN decimals TEXT NOT NULL DEFAULT 'auto'"
            )
        if "stacked" not in sc_columns:
            # "Gestapelt" (Optionen-Menü, "Darstellung") — Balken-Serien
            # derselben Einheit als gestapelte statt nebeneinander gruppierte
            # Balken (chart_editor.js render(): stack = 'bar-' + axisKey(s),
            # nur für Serien mit chart_type 'bar'). Nur anwählbar ab zwei
            # Balken-Serien im Chart (canStack-Getter), Default aus.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN stacked INTEGER NOT NULL DEFAULT 0"
            )
        if "normalize" not in sc_columns:
            # "Anteile (%)" statt Absolutwerte, nur innerhalb gestapelter
            # Balken sichtbar/wirksam (chart_editor.html: verschachtelt unter
            # "Gestapelt", wie "Legenden-Stil" unter "Statistik in Legende").
            # Default aus (Absolutwerte), damit ein gerade erst gestapeltes
            # Chart nicht überraschend auf Prozent statt der bisher gewohnten
            # Einheit steht.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN normalize INTEGER NOT NULL DEFAULT 0"
            )
        if "average_style" not in sc_columns:
            # "Flach"/"Gleitend" (Optionen-Menü, verschachtelt unter
            # "Durchschnittslinie") — "flach" ist die bisherige waagerechte
            # markLine, unveränderter Default; "rolling" zeichnet stattdessen
            # eine gleitende Trendlinie über Linien-Serien (chart_editor.js
            # render(), movingAverage()). Wirkt nur, solange average_line an
            # ist; ohne das bleibt der Wert gespeichert, aber ungenutzt.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN average_style TEXT NOT NULL DEFAULT 'flat'"
            )
        if "horizontal" not in sc_columns:
            # "Ausrichtung" (Optionen-Menü, nur bei Auflösung "Voll" sichtbar)
            # — horizontale statt vertikale Balken im Ranking-Vergleich
            # (chart_editor.js render(), canGoHorizontal-Getter). Default
            # aus (vertikal), das bisherige Aussehen bleibt unverändert.
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN horizontal INTEGER NOT NULL DEFAULT 0"
            )
        if "donut_aggregation" not in sc_columns:
            # "Aggregation" (Optionen-Menü, nur bei Darstellungsart "Donut"
            # sichtbar) — bestimmt, welcher Einzelwert je Serie deren Anteil
            # am Donut bildet (chart_editor.js renderDonut(): sum/average/
            # last derselben Punkte, die seriesStats() für die Legende schon
            # berechnet). Default "sum": bei den naheliegendsten Donut-
            # Kandidaten (Verbrauch/Kosten über einen Zeitraum) beantwortet
            # die Summe die Frage "wie groß ist der Anteil dieser Serie".
            self._conn.execute(
                "ALTER TABLE saved_charts ADD COLUMN donut_aggregation TEXT NOT NULL DEFAULT 'sum'"
            )
        if "period_anchor" not in sc_columns:
            # Fester Zeitraum: ein Tag (JJJJ-MM-TT) in der gespeicherten
            # Periode, z. B. 2025-07-02 für "Jahr 2025". NULL = wie bisher immer
            # die laufende Periode. Ein Datum statt eines Versatzes, weil "ein
            # Jahr zurück" mit der Zeit weiterwandern würde (siehe
            # periodAnchorForSave in chart_editor.js).
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN period_anchor TEXT")
        if "compare_settings" not in sc_columns:
            # Vergleich des Charts (Vorjahr/Langzeit samt Laufsumme, Soll,
            # Jahren, Ø-Linie) als JSON — bis dahin eine reine Ansicht, die
            # beim nächsten Öffnen wieder "Aus" war. Aufbau siehe
            # compare_settings_or_400() in chart_period.py; '{}' = kein Vergleich.
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN compare_settings TEXT NOT NULL DEFAULT '{}'")
        if "heatmap_states" not in sc_columns:
            # Gezeichneter Zustand je Zustands-Entität der Heatmap (ROADMAP
            # 1.29) als JSON {entity_id: Rohtext des Zustands}. Der Text statt
            # des Index: der Index ist nur innerhalb der Zuordnung einer
            # Entität gültig und verschiebt sich, wenn sie neu zugeordnet
            # wird. '{}' = überall die Vorbelegung (größte Streuung).
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN heatmap_states TEXT NOT NULL DEFAULT '{}'")
        if "series_colors" not in sc_columns:
            # Eigene Farbe je Serie als JSON {entity_id: "palette:N" | "#rrggbb"}.
            # Nur Überschreibungen; fehlt ein Eintrag, gilt wie bisher die
            # Palettenfarbe nach Position in entity_ids ("Auto"). "palette:N"
            # statt des aufgelösten Hex-Werts, damit die Farbe beim Wechsel
            # des Themes mitgeht. Siehe series_colors_clean() in chart_types.py.
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN series_colors TEXT NOT NULL DEFAULT '{}'")
        if "stack_groups" not in sc_columns:
            # Mehrere Stapel je Chart als JSON {"groups": [{"id","name"}], "members": {entity_id: id}}.
            # '{}' = wie bisher ein einziger Stapel je Achse. Siehe stack_groups_clean() in chart_types.py.
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN stack_groups TEXT NOT NULL DEFAULT '{}'")
        if "series_style" not in sc_columns:
            # Darstellung je Serie als JSON {entity_id: {"kind": "bar"|"line", "axis": "own"}}. '{}' = überall
            # die Entitätsart und die Achse je Einheit. Siehe series_style_clean() in chart_types.py.
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN series_style TEXT NOT NULL DEFAULT '{}'")
        if "thresholds" not in sc_columns:
            # Schwellen je Serie als JSON {entity_id: {"items": [...], "above": ..., "curve": ...}} (ROADMAP 1.80).
            # '{}' = keine Schwellen. Siehe thresholds_clean() in chart_types.py.
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN thresholds TEXT NOT NULL DEFAULT '{}'")
        if "chart_areas" not in sc_columns:
            # Bereiche als JSON {"areas": [{"id","title","height"}], "members": {entity_id: id}}.
            # '{}' = eine Zeichenfläche wie bisher. Siehe chart_areas_clean() in chart_types.py.
            self._conn.execute("ALTER TABLE saved_charts ADD COLUMN chart_areas TEXT NOT NULL DEFAULT '{}'")

        if self._conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='saved_tables'").fetchone()[0]:
            st_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(saved_tables)")}
            if "style_json" not in st_columns:
                # Rein optische Darstellung (Zebra-Streifen/Rahmen/Dichte/Kopfzeile,
                # siehe CREATE TABLE-Kommentar oben) — nachträglich für
                # Vergleichstabellen ergänzt, die schon vor dieser Option
                # angelegt wurden.
                self._conn.execute("ALTER TABLE saved_tables ADD COLUMN style_json TEXT NOT NULL DEFAULT '{}'")
            if "is_favorite" not in st_columns:
                self._conn.execute("ALTER TABLE saved_tables ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0")
            if "period_year" not in st_columns:
                # Zeitbezug (ROADMAP 1.111): NULL relativ zu heute, 0 laufendes Jahr, sonst das Jahr.
                self._conn.execute("ALTER TABLE saved_tables ADD COLUMN period_year INTEGER")

        # Leer bedeutet: Einheit automatisch von den referenzierten
        # Ausgangswerten übernehmen. Bestehende Tabellen bleiben dadurch
        # kompatibel; bei Bedarf kann eine Formel eine eigene Einheit tragen.
        table_row_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(table_rows)")}
        if "formula_unit" not in table_row_columns:
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN formula_unit TEXT NOT NULL DEFAULT ''")
        if "aggregation" not in table_row_columns:
            # Aggregation je Entität/Gruppen-Zeile (Ø/Min/Max/Summe) — "auto"
            # ist das bisherige, implizite Verhalten (Zähler/Schalter -> Summe,
            # sonst Durchschnitt), siehe TableCompute.computeValues().
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN aggregation TEXT NOT NULL DEFAULT 'auto'")
        if "hidden" not in table_row_columns:
            # Ausblenden einer Zeile in Vorschau/Kachel — die Zeile bleibt
            # Teil der Berechnung/Buchstaben-Zuordnung, siehe main.py
            # _TableRowBody.hidden.
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
        if "show_label" not in table_row_columns:
            # Löst den früheren GLOBALEN Schalter saved_tables.style_json.
            # separator_labels ab (main.py _TableStyleBody hatte das Feld,
            # jetzt lebt es pro Trennlinie als _TableRowBody.show_label).
            # Bestehende Trennlinien MIT Abschnittsname bleiben dabei
            # sichtbar (nutzerbestätigter Default) — sonst müsste jede
            # vorhandene Beschriftung nach dem Umstieg einzeln neu
            # aktiviert werden.
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN show_label INTEGER NOT NULL DEFAULT 0")
            self._conn.execute(
                "UPDATE table_rows SET show_label = 1 WHERE row_type = 'separator' AND label != ''"
            )
        if "accent" not in table_row_columns:
            # Löst den früheren globalen Schalter style_json.formula_row_accent
            # ab — jetzt pro Formelzeile einstellbar statt für alle gleichzeitig.
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN accent INTEGER NOT NULL DEFAULT 0")
        if "sum_mode" not in table_row_columns:
            # Beitrag der Zeile zur Σ-Spalte: auto (bisher) / yes / no, siehe main.py _TableRowBody.sum_mode.
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN sum_mode TEXT NOT NULL DEFAULT 'auto'")
        if "percent_of_total" not in table_row_columns:
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN percent_of_total INTEGER NOT NULL DEFAULT 0")
        if "hide_if_empty" not in table_row_columns:
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN hide_if_empty INTEGER NOT NULL DEFAULT 0")
        if "hide_line" not in table_row_columns:
            # Leerzeile: eine Trennlinie ohne sichtbare Linie (main.py _TableRowBody.hide_line).
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN hide_line INTEGER NOT NULL DEFAULT 0")
        if "display_format" not in table_row_columns:
            # Zeilenweises Anzeigeformat: auto / duration (main.py _TableRowBody.display_format).
            self._conn.execute("ALTER TABLE table_rows ADD COLUMN display_format TEXT NOT NULL DEFAULT 'auto'")

        table_column_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(table_columns)")}
        if "decimals" not in table_column_columns:
            # Dieselbe Konvention wie das entity-eigene "Nachkommastellen"-Feld
            # (formatting.DECIMALS_LABELS) — rein für die Anzeige dieser Spalte.
            self._conn.execute("ALTER TABLE table_columns ADD COLUMN decimals TEXT NOT NULL DEFAULT 'auto'")
        if "hidden" not in table_column_columns:
            self._conn.execute("ALTER TABLE table_columns ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
        if "group_label" not in table_column_columns:
            self._conn.execute("ALTER TABLE table_columns ADD COLUMN group_label TEXT NOT NULL DEFAULT ''")
        if "heatmap" not in table_column_columns:
            # War ursprünglich table_rows.heatmap (zeilenweise), jetzt
            # spaltenweise — siehe main.py _TableColumnBody.heatmap.
            self._conn.execute("ALTER TABLE table_columns ADD COLUMN heatmap INTEGER NOT NULL DEFAULT 0")
        if "width" not in table_column_columns:
            # NULL = automatische Breite (Standard-Tabellenlayout, siehe
            # main.py _TableColumnBody.width) — kein DEFAULT 0 o.ä., damit
            # bestehende Spalten unverändert automatisch breit bleiben.
            self._conn.execute("ALTER TABLE table_columns ADD COLUMN width INTEGER")
        if "in_sum" not in table_column_columns:
            # DEFAULT 1: bestehende Spalten zählen zur Σ-Spalte, sobald diese
            # eingeschaltet wird (siehe main.py _TableColumnBody.in_sum).
            self._conn.execute("ALTER TABLE table_columns ADD COLUMN in_sum INTEGER NOT NULL DEFAULT 1")

        dashboard_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(dashboard_pins)")}
        if "grid_cols" not in dashboard_columns:
            self._conn.execute("ALTER TABLE dashboard_pins ADD COLUMN grid_cols INTEGER NOT NULL DEFAULT 1")
        if "grid_rows" not in dashboard_columns:
            self._conn.execute("ALTER TABLE dashboard_pins ADD COLUMN grid_rows INTEGER NOT NULL DEFAULT 1")
        if "show_legend" not in dashboard_columns:
            # Legende unter dem Chart einer Dashboard-Kachel (Kachelmenü) — nur
            # ab 2×2 sinnvoll darstellbar, siehe Template/dashboard-tiles.js.
            self._conn.execute("ALTER TABLE dashboard_pins ADD COLUMN show_legend INTEGER NOT NULL DEFAULT 0")
        if "dashboard_id" not in dashboard_columns:
            # UNIQUE(item_type, item_id) muss zu UNIQUE(dashboard_id, item_type,
            # item_id) werden (Konzept "Dashboards": dasselbe Chart darf auf
            # mehreren Dashboards angeheftet sein) — SQLite kann eine
            # UNIQUE-Beschränkung nicht per ALTER TABLE ändern, deshalb Tabelle
            # neu aufbauen (wie schon bei deleted_points oben). Alle
            # bestehenden Pins wandern dabei ins migrierte Default-Dashboard.
            self._conn.execute("ALTER TABLE dashboard_pins RENAME TO dashboard_pins_old")
            self._conn.execute(
                """CREATE TABLE dashboard_pins (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dashboard_id INTEGER NOT NULL DEFAULT 1,
                    item_type TEXT NOT NULL,
                    item_id INTEGER NOT NULL,
                    position INTEGER NOT NULL,
                    grid_cols INTEGER NOT NULL DEFAULT 1,
                    grid_rows INTEGER NOT NULL DEFAULT 1,
                    show_legend INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(dashboard_id, item_type, item_id)
                )"""
            )
            self._conn.execute(
                "INSERT INTO dashboard_pins "
                "(dashboard_id, item_type, item_id, position, grid_cols, grid_rows, show_legend) "
                "SELECT 1, item_type, item_id, position, grid_cols, grid_rows, show_legend "
                "FROM dashboard_pins_old"
            )
            self._conn.execute("DROP TABLE dashboard_pins_old")

        dashboard_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(dashboard_pins)")}
        if "item_entity_id" not in dashboard_columns:
            # Werte-Kacheln: eine Entität direkt anheften, ohne zuerst ein
            # Chart/eine Tabelle anzulegen. Entitäten haben aber keine
            # Integer-ID wie saved_charts/saved_tables — zusätzliche Spalte,
            # bei Chart-/Tabellen-Pins ungenutzt (NULL). Die UNIQUE-Beschränkung
            # muss sie mit einschließen (sonst dürfte pro Dashboard nur eine
            # einzige Werte-Kachel existieren, weil item_id für alle den
            # Platzhalter 0 trägt) — SQLite kann eine UNIQUE-Beschränkung nicht
            # per ALTER TABLE ändern, deshalb wieder Tabelle neu aufbauen (wie
            # beim dashboard_id-Umbau oben).
            self._conn.execute("ALTER TABLE dashboard_pins RENAME TO dashboard_pins_old")
            self._conn.execute(
                """CREATE TABLE dashboard_pins (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dashboard_id INTEGER NOT NULL DEFAULT 1,
                    item_type TEXT NOT NULL,
                    item_id INTEGER NOT NULL,
                    item_entity_id TEXT,
                    position INTEGER NOT NULL,
                    grid_cols INTEGER NOT NULL DEFAULT 1,
                    grid_rows INTEGER NOT NULL DEFAULT 1,
                    show_legend INTEGER NOT NULL DEFAULT 0,
                    show_sparkline INTEGER NOT NULL DEFAULT 1,
                    UNIQUE(dashboard_id, item_type, item_id, item_entity_id)
                )"""
            )
            self._conn.execute(
                "INSERT INTO dashboard_pins (dashboard_id, item_type, item_id, position, grid_cols, grid_rows, show_legend) "
                "SELECT dashboard_id, item_type, item_id, position, grid_cols, grid_rows, show_legend FROM dashboard_pins_old"
            )
            self._conn.execute("DROP TABLE dashboard_pins_old")

        dashboard_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(dashboard_pins)")}
        if "decimals" not in dashboard_columns:
            # Nachkommastellen-Override für Werte-Kacheln — reine ALTER TABLE-
            # Ergänzung, nicht Teil der UNIQUE-Beschränkung, deshalb ohne den
            # Tabellen-Neuaufbau wie oben.
            self._conn.execute("ALTER TABLE dashboard_pins ADD COLUMN decimals TEXT NOT NULL DEFAULT 'auto'")
        if "title" not in dashboard_columns:
            # Eigener Kachel-Titel für Werte-Kacheln statt des entity-eigenen
            # friendly_name — NULL (Standard) bedeutet "übernehmen".
            self._conn.execute("ALTER TABLE dashboard_pins ADD COLUMN title TEXT")
        if "show_age" not in dashboard_columns:
            # "vor X"-Alter neben dem Wert ein-/ausblendbar — Standard an
            # (bisheriges, einziges Verhalten).
            self._conn.execute("ALTER TABLE dashboard_pins ADD COLUMN show_age INTEGER NOT NULL DEFAULT 1")
        if "stale_mode" not in dashboard_columns:
            # Veraltet-Schwelle je Kachel — 'standard' (15 Min./1 Std.) ist
            # das bisherige Verhalten, bestehende Kacheln ändern sich nicht.
            self._conn.execute("ALTER TABLE dashboard_pins ADD COLUMN stale_mode TEXT NOT NULL DEFAULT 'standard'")
        if "show_period" not in dashboard_columns:
            # Zeitraum-Etikett ein-/ausblendbar — Standard an (bisheriges,
            # einziges Verhalten).
            self._conn.execute("ALTER TABLE dashboard_pins ADD COLUMN show_period INTEGER NOT NULL DEFAULT 1")
        if "sparkline_resolution" not in dashboard_columns:
            self._conn.execute(
                "ALTER TABLE dashboard_pins ADD COLUMN sparkline_resolution TEXT NOT NULL DEFAULT 'raw'"
            )
        # Zeitraum + Kennzahlen der Werte-Kacheln (siehe Spaltenkommentare im
        # CREATE TABLE oben). Alle vier Defaults ergeben zusammen genau die
        # Kachel, wie sie vor dieser Erweiterung aussah: Kalendertag,
        # aktueller Wert, keine Kennzahlen-Zeile — bestehende Dashboards
        # ändern sich durch die Migration also nicht sichtbar. Wie die vier
        # Ergänzungen darüber je Spalte einzeln geprüft, nicht gesammelt an
        # einer: die vier gehören zwar zu einer Version, aber eine abgebrochene
        # Migration soll beim nächsten Start genau die fehlenden nachziehen.
        if "range_key" not in dashboard_columns:
            self._conn.execute(
                "ALTER TABLE dashboard_pins ADD COLUMN range_key TEXT NOT NULL DEFAULT 'day'"
            )
        if "continuous" not in dashboard_columns:
            self._conn.execute(
                "ALTER TABLE dashboard_pins ADD COLUMN continuous INTEGER NOT NULL DEFAULT 0"
            )
        if "primary_metric" not in dashboard_columns:
            self._conn.execute(
                "ALTER TABLE dashboard_pins ADD COLUMN primary_metric TEXT NOT NULL DEFAULT 'last'"
            )
        if "stats_metrics" not in dashboard_columns:
            self._conn.execute(
                "ALTER TABLE dashboard_pins ADD COLUMN stats_metrics TEXT NOT NULL DEFAULT ''"
            )
        if "state_view" not in dashboard_columns:
            # Darstellung einer Zustands-Kachel (ROADMAP 1.29) — 'strip' ist
            # die Kachel, wie sie eine Zustands-Entität ohne Wahl bekommt.
            self._conn.execute(
                "ALTER TABLE dashboard_pins ADD COLUMN state_view TEXT NOT NULL DEFAULT 'strip'"
            )

        # Werte-Kacheln: dieselbe Entität sollte bisher nur EIN Mal pro
        # Dashboard angeheftet werden können — item_id trug für sie immer den
        # Platzhalter 0, und genau der (zusammen mit item_entity_id) machte
        # die UNIQUE-Beschränkung oben zur "eine Kachel pro Entität"-Regel.
        # Nutzer-Wunsch: dieselbe Entität mehrfach mit unterschiedlichen
        # Einstellungen (Hauptwert/Zeitraum) zeigen können. Ein Tabellen-
        # Neuaufbau wie bei den beiden UNIQUE-Umbauten oben ist dafür NICHT
        # nötig: item_id bekommt stattdessen die eigene id der Zeile (wie bei
        # Chart-/Tabellen-Pins, deren item_id schon immer die echte ID des
        # jeweiligen Charts/der Tabelle ist) — die UNIQUE-Tupel zweier Pins
        # derselben Entität unterscheiden sich dann automatisch in item_id
        # und blockieren sich nicht mehr gegenseitig. Idempotent von selbst:
        # bereits migrierte Zeilen haben item_id = id ≠ 0 (AUTOINCREMENT
        # startet bei 1), die WHERE-Bedingung greift dann nie wieder.
        self._conn.execute(
            "UPDATE dashboard_pins SET item_id = id WHERE item_type = 'entity' AND item_id = 0"
        )

        dashboards_columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(dashboards)")}
        if "locked" not in dashboards_columns:
            # Fixieren (Konzept "Dashboard sperren"): verhindert versehentliche
            # Layout-Änderungen (Kachelgröße, Entfernen, Umsortieren) beim
            # normalen Ansehen — Umbenennen/Löschen bleiben im Dashboard-Editor
            # unabhängig vom Sperrstatus möglich, betrifft also nur die
            # Kachel-Aktionen auf der Dashboard-Ansichtsseite selbst.
            self._conn.execute("ALTER TABLE dashboards ADD COLUMN locked INTEGER NOT NULL DEFAULT 0")
        if "is_favorite" not in dashboards_columns:
            # Favorit (dieselbe Konvention wie saved_charts/saved_tables) —
            # bestimmt sowohl die Sortierung auf /dashboards als auch im
            # Topnav-Dropdown, da beide dieselbe list_dashboards() nutzen.
            self._conn.execute("ALTER TABLE dashboards ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0")
        if "precise_mode" not in dashboards_columns:
            # Präziser Modus: Gitter/Zeilenhöhe halbiert sich (3->6 Spalten,
            # siehe .dashboard-grid.is-precise in dashboard_detail.html/
            # entities.html) — set_dashboard_precise_mode() passt beim
            # Umschalten die gespeicherten Kachelgrößen entsprechend an.
            self._conn.execute("ALTER TABLE dashboards ADD COLUMN precise_mode INTEGER NOT NULL DEFAULT 0")
        if "fill_gaps" not in dashboards_columns:
            # "Lücken auffüllen" (grid-auto-flow: dense, siehe .dashboard-grid.
            # is-dense) — Standard aus, damit bestehende Dashboards ihre
            # heutige strikte Reihenfolge-Anordnung nicht ungefragt ändern.
            self._conn.execute("ALTER TABLE dashboards ADD COLUMN fill_gaps INTEGER NOT NULL DEFAULT 0")
        if "legend_align" not in dashboards_columns:
            # "Legenden angleichen": Karten in einer Rasterzeile bekommen gleich hohe Legenden, damit die Charts
            # gleich weit enden (siehe alignLegends() in dashboard-tiles.js). Standard aus: Nur neu angelegte
            # Dashboards starten mit an (create_dashboard), bestehende ändern ihr Aussehen nicht ungefragt.
            self._conn.execute("ALTER TABLE dashboards ADD COLUMN legend_align INTEGER NOT NULL DEFAULT 0")
        if "period_nav" not in dashboards_columns:
            # Zeitraum-Navigation (Stichtag-Leiste über den Kacheln) — Standard
            # aus, damit kein bestehendes Dashboard ungefragt eine Leiste bekommt.
            self._conn.execute("ALTER TABLE dashboards ADD COLUMN period_nav INTEGER NOT NULL DEFAULT 0")
        if "grid_columns" not in dashboards_columns:
            # Kacheln pro Zeile (3 oder 4, breite Darstellung): nur die Anzeige ab großer
            # Fensterbreite richtet sich danach; Standard 3 lässt jedes Dashboard wie bisher.
            self._conn.execute("ALTER TABLE dashboards ADD COLUMN grid_columns INTEGER NOT NULL DEFAULT 3")
        if "links" not in dashboards_columns:
            # Verknüpfte Dashboards (Links neben dem Titel): ohne Auswahl erscheint nichts.
            self._conn.execute("ALTER TABLE dashboards ADD COLUMN links TEXT NOT NULL DEFAULT '[]'")

        # Einmalige Anlage des migrierten Default-Dashboards ("Übersicht", fest
        # verankert an id=1, siehe dashboard_pins-Migration oben) — nur beim
        # allerersten Start nach diesem Feature nötig, danach ist dashboards
        # nie mehr leer. is_default markiert es als nicht löschbar, umbenennbar
        # bleibt es trotzdem.
        if self._conn.execute("SELECT COUNT(*) FROM dashboards").fetchone()[0] == 0:
            self._conn.execute(
                "INSERT INTO dashboards (id, name, position, is_default) VALUES (1, 'Übersicht', 0, 1)"
            )

        # Einmalige Übernahme alter Dashboard-Kacheln (saved_charts.dashboard_
        # position) in die neue, typübergreifende dashboard_pins-Tabelle — nur
        # nötig, wenn dashboard_pins noch komplett leer ist UND es tatsächlich
        # etwas zu übernehmen gibt; ein zweiter Programmstart überschreibt hier
        # nichts mehr (dashboard_pins ist dann nicht mehr leer).
        pins_count = self._conn.execute("SELECT COUNT(*) FROM dashboard_pins").fetchone()[0]
        if pins_count == 0:
            old_pins = self._conn.execute(
                "SELECT id, dashboard_position FROM saved_charts WHERE dashboard_position IS NOT NULL ORDER BY dashboard_position ASC"
            ).fetchall()
            if old_pins:
                self._conn.executemany(
                    "INSERT INTO dashboard_pins (item_type, item_id, position) VALUES ('chart', ?, ?)",
                    [(row["id"], row["dashboard_position"]) for row in old_pins],
                )

        # Ausreißer-Schwelle: von Prozent auf Vielfache. Die alte Leiter
        # (5/10/25/50/100 %) bezog sich auf einen Wert, die neue auf das für
        # diese Entität Übliche (siehe cleanup.OutlierDetector) — die Zahlen
        # bedeuten also etwas anderes und werden nach ihrem PLATZ auf der
        # Leiter übernommen, nicht nach ihrem Zahlenwert: die empfindlichste
        # alte Stufe wird die empfindlichste neue. "50" und "100" bleiben
        # zufällig auf ihrer Zahl stehen, "off" bleibt aus.
        #
        # Idempotent: nach dem Lauf existieren "5"/"25" nicht mehr, und die
        # verbliebenen Werte sind auch neu wählbar, treffen also nichts.
        for alt, neu in (("5", "10"), ("25", "20")):
            self._conn.execute(
                "UPDATE entities SET outlier_threshold = ? WHERE outlier_threshold = ?",
                (neu, alt),
            )
            self._conn.execute(
                "UPDATE settings SET value = ? "
                "WHERE key = 'default_outlier_threshold' AND value = ?",
                (neu, alt),
            )

    def get_or_create_entity(
        self,
        entity_id: str,
        domain: str,
        state_class: str | None,
        unit: str | None,
        friendly_name: str | None = None,
        on_type_change: Callable[[str, str, bool], None] | None = None,
        *,
        state: bool = False,
    ) -> str:
        """Gibt den Aggregationstyp zurück; legt die Entität bei Bedarf neu an.

        ``state=True`` heißt: das Event trägt einen Text-Zustand. Zustands-
        Entitäten leiten ihren Typ nicht aus Domain/state_class ab, sondern
        behalten ihn; ein Wechsel zwischen Zahl und Text in beide Richtungen
        wirft ``StateTypeMismatch`` (der erste Wert legt den Typ fest).

        Metadaten werden bei jedem Aufruf nachgezogen. Ändert sich der daraus
        abgeleitete Aggregationstyp, muss ``on_type_change`` zuerst die
        persistierten Rollups migrieren; ohne Handler wird der potenziell
        inkonsistente Typwechsel bewusst abgelehnt.

        ``on_type_change`` bekommt das bereits geladene ``hourly_rollup``-Flag
        als dritten Parameter mit, statt es selbst nachzuladen: ``self._lock``
        ist nicht reentrant, ein Callback-interner Aufruf von z. B.
        ``get_entity()`` würde hier deadlocken (siehe CHANGELOG_INTERNAL.md).
        """
        validate_entity_id(entity_id)
        aggregation_type = STATE_TYPE if state else derive_type(domain, state_class)
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT aggregation_type, state_class, friendly_name, unit, hourly_rollup "
                "FROM entities WHERE entity_id = ?",
                (entity_id,),
            ).fetchone()
            if row is not None:
                old_type = row["aggregation_type"]
                if STATE_TYPE in (aggregation_type, old_type) and aggregation_type != old_type:
                    raise StateTypeMismatch(entity_id)
                if aggregation_type != old_type:
                    if on_type_change is None:
                        raise ValueError(
                            tr("Aggregationstyp von {entity_id} änderte sich von {old_type} zu {aggregation_type}; Rollup-Migration erforderlich", entity_id=entity_id, old_type=old_type, aggregation_type=aggregation_type)
                        )
                    on_type_change(old_type, aggregation_type, bool(row["hourly_rollup"]))
                # Umrechenbare Einheit (Wh statt kWh): die gespeicherte bleibt
                # maßgeblich, der Wert wird beim Aufnehmen umgerechnet (units.py).
                if conversion_factor(unit, row["unit"]) is not None:
                    unit = None
                self._conn.execute(
                    """UPDATE entities
                       SET aggregation_type = ?, state_class = ?,
                           friendly_name = CASE WHEN ? IS NOT NULL AND ? != '' THEN ? ELSE friendly_name END,
                           unit = CASE WHEN ? IS NOT NULL AND ? != '' THEN ? ELSE unit END,
                           updated_at = ?
                       WHERE entity_id = ?""",
                    (
                        aggregation_type,
                        state_class,
                        friendly_name,
                        friendly_name,
                        friendly_name,
                        unit,
                        unit,
                        unit,
                        time.time(),
                        entity_id,
                    ),
                )
                return aggregation_type

            # Globale Standardwerte kommen aus der settings-Tabelle (Einstellungen-
            # Bereich, "Archivierung") statt den Modulkonstanten — self.get_setting()
            # kann hier nicht aufgerufen werden, self._lock ist nicht reentrant.
            default_rows = dict(
                self._conn.execute(
                    "SELECT key, value FROM settings WHERE key IN "
                    "('default_resolution', 'default_retention', 'default_decimals', "
                    "'default_value_filter', 'default_value_filter_heartbeat', 'default_gap_threshold', 'default_outlier_threshold', "
                    "'default_compact_target')"
                ).fetchall()
            )
            resolution = default_rows.get("default_resolution", DEFAULT_RESOLUTION)
            retention = default_rows.get("default_retention", DEFAULT_RETENTION)
            decimals = default_rows.get("default_decimals", DEFAULT_DECIMALS)
            value_filter = default_rows.get("default_value_filter", DEFAULT_VALUE_FILTER)
            value_filter_heartbeat = default_rows.get(
                "default_value_filter_heartbeat", DEFAULT_VALUE_FILTER_HEARTBEAT
            )
            gap_threshold = default_rows.get("default_gap_threshold", DEFAULT_GAP_THRESHOLD)
            outlier_threshold = default_rows.get("default_outlier_threshold", DEFAULT_OUTLIER_THRESHOLD)
            compact_target = default_rows.get("default_compact_target", DEFAULT_COMPACT_TARGET)
            if aggregation_type == STATE_TYPE:
                # Auflösung, Verdichtung und Wertfilter rechnen mit Zahlen
                # (Mittelwert, Raster, Schwelle) — für einen Zustandsindex
                # ergäben sie Unsinn. Gesperrt wie bei Schaltern, siehe
                # formatting.*_BLOCKED_REASONS.
                resolution, compact_target, value_filter = "raw", "off", "off"
            self._conn.execute(
                """
                INSERT INTO entities
                    (entity_id, aggregation_type, resolution, retention, decimals, value_filter,
                     value_filter_heartbeat, gap_threshold, outlier_threshold, compact_target,
                     unit, state_class, friendly_name, row_count, size_bytes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
                """,
                (
                    entity_id,
                    aggregation_type,
                    resolution,
                    retention,
                    decimals,
                    value_filter,
                    value_filter_heartbeat,
                    gap_threshold,
                    outlier_threshold,
                    compact_target,
                    unit,
                    state_class,
                    friendly_name,
                    time.time(),
                ),
            )
            return aggregation_type

    def record_write(self, entity_id: str, ts: float, value: float | None = None) -> None:
        """Aktualisiert Datensatzanzahl sowie ersten/letzten Zeitstempel nach einem Schreibvorgang."""
        with self._lock, self._conn:
            self._conn.execute(
                """
                UPDATE entities
                SET row_count = row_count + 1,
                    first_ts = COALESCE(first_ts, ?),
                    last_ts = ?,
                    last_value = COALESCE(?, last_value),
                    updated_at = ?
                WHERE entity_id = ?
                """,
                (ts, ts, value, time.time(), entity_id),
            )

    def claim_ingest_event(self, event_id: str, entity_id: str, ts: float) -> dict:
        """Reserviert eine Event-ID oder liefert ihren bestehenden Zustand."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "INSERT OR IGNORE INTO ingested_events "
                "(event_id, entity_id, ts, status, created_at) VALUES (?, ?, ?, 'processing', ?)",
                (event_id, entity_id, ts, time.time()),
            )
            row = self._conn.execute(
                "SELECT entity_id, ts, status, recorded FROM ingested_events WHERE event_id = ?",
                (event_id,),
            ).fetchone()
            return {**dict(row), "is_new": cursor.rowcount == 1}

    def completed_ingest_events(self, event_ids: list[str]) -> dict[str, tuple[str, float]]:
        """{Event-ID: (Entität, Zeitpunkt)} der schon abgeschlossenen unter ``event_ids``, ohne Schreibsperre.

        Ein eben erst abgeschlossenes darf fehlen: Der normale Weg über claim_ingest_event() erkennt es dann."""
        found: dict[str, tuple[str, float]] = {}
        for start in range(0, len(event_ids), 500):
            part = event_ids[start:start + 500]
            rows = self._read_conn().execute(
                "SELECT event_id, entity_id, ts FROM ingested_events "
                f"WHERE status = 'done' AND event_id IN ({','.join('?' * len(part))})",
                part,
            ).fetchall()
            found.update((row["event_id"], (row["entity_id"], row["ts"])) for row in rows)
        return found

    def list_processing_ingest_events(self) -> list[dict]:
        """Offene Event-Claims für die Crash-Recovery beim App-Start."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT event_id, entity_id, ts, created_at FROM ingested_events "
                "WHERE status = 'processing' ORDER BY created_at"
            ).fetchall()
            return [dict(row) for row in rows]

    def discard_stale_ingest_claims(self, created_before: float) -> list[str]:
        """Verwirft offene Claims, die vor ``created_before`` angelegt wurden, und gibt die betroffenen Entitäten
        zurück. Ein Claim ohne zugehörigen Datensatz entspricht keinem Claim: eine späte Wiederholung wird dann
        ganz normal geschrieben statt als Duplikat verworfen."""
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT DISTINCT entity_id FROM ingested_events WHERE status = 'processing' AND created_at < ?",
                (created_before,),
            ).fetchall()
            self._conn.execute(
                "DELETE FROM ingested_events WHERE status = 'processing' AND created_at < ?",
                (created_before,),
            )
            return sorted(row["entity_id"] for row in rows)

    def prune_ingested_events(self, completed_before: float) -> int:
        """Begrenzt die Idempotenz-Tabelle auf das relevante Retry-Fenster."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "DELETE FROM ingested_events WHERE status = 'done' AND completed_at < ?",
                (completed_before,),
            )
            return cursor.rowcount

    def list_receive_gaps(
        self, entity_id: str, from_ts: float | None = None, to_ts: float | None = None,
        min_seconds: float = MIN_RECEIVE_GAP_SECONDS,
    ) -> list[tuple[float, float]]:
        """Empfangs-Pausen einer Entität als (Start, Ende), nach Ende aufsteigend, die länger als ``min_seconds`` dauern
        und deren Ende im Fenster [from_ts, to_ts] liegt."""
        query = "SELECT start_ts, end_ts FROM receive_gaps WHERE entity_id = ? AND end_ts - start_ts > ?"
        params: list = [entity_id, min_seconds]
        if from_ts is not None:
            query += " AND end_ts >= ?"
            params.append(from_ts)
        if to_ts is not None:
            query += " AND end_ts <= ?"
            params.append(to_ts)
        with self._lock:
            return [(row["start_ts"], row["end_ts"]) for row in self._conn.execute(query + " ORDER BY end_ts", params)]

    def open_value_outage(self, entity_id: str, start_ts: float) -> bool:
        """Beginn eines Ausfalls festhalten; gibt zurück, ob einer angelegt wurde.

        Nur bei bekannten Messwert-Entitäten (Zähler und Schalter rechnen nicht mit gehaltenen Mittelwerten). Ein schon
        offener Ausfall läuft weiter. Wurde danach schon ein Wert empfangen, ist die Meldung eine Wiederholung oder ein
        Nachzügler und der Ausfall längst beendet."""
        with self._lock, self._conn:
            entity = self._conn.execute(
                "SELECT aggregation_type, last_seen_ts, last_ts FROM entities WHERE entity_id = ?", (entity_id,)
            ).fetchone()
            if entity is None or entity["aggregation_type"] != "standard":
                return False
            last_received = entity["last_seen_ts"] if entity["last_seen_ts"] is not None else entity["last_ts"]
            if last_received is not None and last_received > start_ts:
                return False
            if self._conn.execute(
                "SELECT 1 FROM value_outages WHERE entity_id = ? AND end_ts IS NULL", (entity_id,)
            ).fetchone():
                return False
            return self._conn.execute(
                "INSERT OR IGNORE INTO value_outages (entity_id, start_ts) VALUES (?, ?)", (entity_id, start_ts)
            ).rowcount == 1

    def list_counter_jumps(self, entity_id: str | None = None) -> list[dict[str, Any]]:
        """Ausgeglichene Zählersprünge, einer Entität oder aller, nach Zeitpunkt; Werte in der Einheit ``unit`` des Eintrags."""
        query = (
            "SELECT entity_id, ts, offset_value AS offset, unit, row_ts, row_value AS value, previous_ts, previous_value, "
            "consumed, created_at FROM counter_jumps"
        )
        if entity_id is None:
            rows = self._read_conn().execute(query + " ORDER BY entity_id, ts").fetchall()
        else:
            rows = self._read_conn().execute(query + " WHERE entity_id = ? ORDER BY ts", (entity_id,)).fetchall()
        return [dict(row) for row in rows]

    def counter_offsets(self, entity_id: str) -> tuple[tuple[float, float], ...]:
        """(Zeitpunkt, Versatz) der ausgeglichenen Sprünge in der heutigen Einheit der Entität, für
        ``counter_rule.counter_deltas``. Lässt sich die Einheit nicht umrechnen, gilt der gespeicherte Versatz."""
        rows = self._read_conn().execute(
            "SELECT j.ts, j.offset_value, j.unit AS stored, e.unit AS current FROM counter_jumps j "
            "LEFT JOIN entities e ON e.entity_id = j.entity_id WHERE j.entity_id = ? ORDER BY j.ts", (entity_id,),
        ).fetchall()
        return tuple(
            (row["ts"], row["offset_value"] * _jump_unit_factor(row["stored"], row["current"])) for row in rows
        )

    def add_counter_jumps(self, entity_id: str, jumps: Iterable[Mapping[str, Any]]) -> list[float]:
        """Legt Einträge an (Felder wie ``list_counter_jumps``); ein vorhandener am selben Zeitpunkt bleibt. Gibt die
        Zeitpunkte der neuen zurück."""
        added = []
        with self._lock, self._conn:
            for jump in jumps:
                cur = self._conn.execute(
                    "INSERT OR IGNORE INTO counter_jumps (entity_id, ts, offset_value, unit, row_ts, row_value, "
                    "previous_ts, previous_value, consumed, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (entity_id, jump["ts"], jump["offset"], jump["unit"], jump["row_ts"], jump["value"],
                     jump["previous_ts"], jump["previous_value"], jump["consumed"], jump["created_at"]),
                )
                if cur.rowcount:
                    added.append(jump["ts"])
        return added

    def delete_counter_jumps(self, entity_id: str, timestamps: Iterable[float]) -> int:
        with self._lock, self._conn:
            return sum(
                self._conn.execute("DELETE FROM counter_jumps WHERE entity_id = ? AND ts = ?", (entity_id, ts)).rowcount
                for ts in timestamps
            )

    def list_value_outages(
        self, entity_id: str, from_ts: float | None = None, to_ts: float | None = None,
    ) -> list[tuple[float, float | None]]:
        """Ausfälle einer Entität als (Beginn, Ende), aufsteigend, die das Fenster [from_ts, to_ts) berühren.
        Ende None heißt, dass der Ausfall noch läuft."""
        query = "SELECT start_ts, end_ts FROM value_outages WHERE entity_id = ?"
        params: list = [entity_id]
        if from_ts is not None:
            query += " AND (end_ts IS NULL OR end_ts > ?)"
            params.append(from_ts)
        if to_ts is not None:
            query += " AND start_ts < ?"
            params.append(to_ts)
        with self._lock:
            return [(row["start_ts"], row["end_ts"]) for row in self._conn.execute(query + " ORDER BY start_ts", params)]

    def replace_value_outages(self, entity_id: str, remaining: dict[float, list[tuple[float, float | None]]]) -> None:
        """Ersetzt Ausfälle (Schlüssel: ihr Beginn) durch das, was von ihnen übrig bleibt, alle in einer Transaktion."""
        with self._lock, self._conn:
            for start in remaining:
                self._conn.execute("DELETE FROM value_outages WHERE entity_id = ? AND start_ts = ?", (entity_id, start))
            self._conn.executemany(
                "INSERT OR REPLACE INTO value_outages (entity_id, start_ts, end_ts) VALUES (?, ?, ?)",
                [(entity_id, start, end) for rest in remaining.values() for start, end in rest],
            )

    def reset_outage_reporting(self) -> None:
        """Nach dem Einspielen eines Backups: Zwischen Backup und jetzt fehlen Werte und Ausfälle. Bis die Integration
        wieder meldet, gilt die feste Haltegrenze und nicht „Stille heißt unverändert“."""
        with self._lock, self._conn:
            self._conn.execute("UPDATE entities SET outages_since = NULL")

    def prune_value_outages(self, now: float, retention_days: dict[str, float | None]) -> int:
        """Räumt Ausfälle auf, die älter sind als die Aufbewahrung ihrer Entität. Ohne Aufbewahrungsgrenze bleiben sie:
        Solange es Rohwerte gibt, kann ein Monat neu gerechnet werden."""
        removed = 0
        with self._lock, self._conn:
            for row in self._conn.execute("SELECT entity_id, retention FROM entities").fetchall():
                days = retention_days.get(row["retention"])
                if days:
                    removed += self._conn.execute(
                        "DELETE FROM value_outages WHERE entity_id = ? AND end_ts < ?",
                        (row["entity_id"], now - days * 86400),
                    ).rowcount
        return removed

    def _close_value_outage(self, entity_id: str, ts: float) -> None:
        """Der erste empfangene Wert nach dem Beginn beendet den offenen Ausfall (innerhalb der Transaktion des
        Aufrufers). Ein Nachzügler von davor beendet ihn nicht."""
        row = self._conn.execute(
            "SELECT start_ts FROM value_outages WHERE entity_id = ? AND end_ts IS NULL AND start_ts < ?", (entity_id, ts)
        ).fetchone()
        if row is None:
            return
        if ts - row["start_ts"] < MIN_VALUE_OUTAGE_SECONDS:
            self._conn.execute(
                "DELETE FROM value_outages WHERE entity_id = ? AND start_ts = ?", (entity_id, row["start_ts"])
            )
        else:
            self._conn.execute(
                "UPDATE value_outages SET end_ts = ? WHERE entity_id = ? AND start_ts = ?",
                (ts, entity_id, row["start_ts"]),
            )

    def receive_gap_tier_counts(
        self, tiers: tuple[int, ...], from_ts: float, entity_id: str | None = None
    ) -> dict[str, dict[int, int]]:
        """Je Entität, wie viele Empfangs-Pausen seit ``from_ts`` (und seit Beginn ihrer Aufzeichnung) länger waren als
        jede der Stufen (Minuten); Entitäten ohne Pause fehlen. Eine Abfrage für alle, oder nur für ``entity_id``
        (Konfigurationsseite: dort genügt der Index über Entität und Ende, gemessen 1 statt rund 100 ms)."""
        columns = ", ".join(f"SUM(CASE WHEN g.end_ts - g.start_ts > {int(tier) * 60} THEN 1 ELSE 0 END)" for tier in tiers)
        query = (  # noqa: S608 — Stufen sind ganze Zahlen aus einer festen Liste
            f"SELECT g.entity_id, {columns} FROM receive_gaps g JOIN entities e ON e.entity_id = g.entity_id "
            "WHERE g.end_ts >= ? AND g.end_ts >= COALESCE(e.receive_gaps_since, 0)"
            + (" AND g.entity_id = ?" if entity_id is not None else "") + " GROUP BY g.entity_id"
        )
        params = (from_ts,) if entity_id is None else (from_ts, entity_id)
        with self._lock:
            return {row[0]: {tier: row[i + 1] for i, tier in enumerate(tiers)} for row in self._conn.execute(query, params)}

    def prune_receive_gaps(self, now: float, retention_days: dict[str, float | None]) -> int:
        """Räumt Empfangs-Pausen auf: älter als die Aufbewahrung der Entität (``retention_days``: Stufe → Tage,
        ``None`` = unbegrenzt) bzw. höchstens zwei Jahre, dazu höchstens ``MAX_RECEIVE_GAPS_PER_ENTITY`` je Entität
        (die ältesten gehen zuerst). Gibt die Zahl der gelöschten Einträge zurück."""
        removed = 0
        with self._lock, self._conn:
            cutoff = now - RECEIVE_GAPS_MAX_AGE_DAYS * 86400
            removed += self._conn.execute("DELETE FROM receive_gaps WHERE end_ts < ?", (cutoff,)).rowcount
            for row in self._conn.execute("SELECT entity_id, retention FROM entities").fetchall():
                days = retention_days.get(row["retention"])
                if days:
                    removed += self._conn.execute(
                        "DELETE FROM receive_gaps WHERE entity_id = ? AND end_ts < ?",
                        (row["entity_id"], now - days * 86400),
                    ).rowcount
            for row in self._conn.execute(
                "SELECT entity_id FROM receive_gaps GROUP BY entity_id HAVING COUNT(*) > ?",
                (MAX_RECEIVE_GAPS_PER_ENTITY,),
            ).fetchall():
                removed += self._conn.execute(
                    """DELETE FROM receive_gaps WHERE entity_id = ? AND end_ts <= (
                           SELECT end_ts FROM receive_gaps WHERE entity_id = ?
                           ORDER BY end_ts DESC LIMIT 1 OFFSET ?)""",
                    (row["entity_id"], row["entity_id"], MAX_RECEIVE_GAPS_PER_ENTITY),
                ).rowcount
        return removed

    def complete_ingest_event(
        self, event_id: str, entity_id: str, ts: float, *, recorded: bool,
        value: float | None = None, received: bool = True, ends_outage: bool = True, outages_reported: bool = False,
        stored_ts: float | None = None,
    ) -> None:
        """Committed Event-Abschluss und Metadaten atomar in SQLite.

        received=False: der Wert wurde von der App selbst nachgeschrieben (Lebenszeichen-Job), nichts wurde
        empfangen. Dann rücken last_seen_ts und die Empfangs-Pausen nicht vor — die „Keine neuen Werte“-Meldung und
        die Lücken-Erkennung zeigen weiter den echten Empfang.

        ends_outage=False: ein ignorierter Wert (Ignorier-Liste) ist kein Messwert und beendet keinen Ausfall.
        outages_reported: die Integration meldet Ausfälle; ab hier heißt Stille „unverändert“.

        stored_ts: abweichender Zeitpunkt des gespeicherten Werts (zurückdatierte Ablesung, manual_reading.py);
        ``ts`` bleibt der Zeitpunkt des Empfangs."""
        saved_ts = ts if stored_ts is None else stored_ts
        with self._lock, self._conn:
            state = self._conn.execute(
                "SELECT status FROM ingested_events WHERE event_id = ?", (event_id,)
            ).fetchone()
            if state is None:
                raise ValueError(tr("Unbekannte Event-ID kann nicht abgeschlossen werden"))
            if state["status"] == "done":
                return
            # Empfangs-Pause festhalten, bevor last_seen_ts vorrückt. Ohne bekannten Vorgänger (erster Wert nach dem
            # Einbau) gibt es keine Pause; Nachzügler (ts <= last_seen_ts) erzeugen keine.
            seen = self._conn.execute(
                "SELECT last_seen_ts, receive_gaps_since, outages_since FROM entities WHERE entity_id = ?", (entity_id,)
            ).fetchone()
            if seen is not None and received:
                if ends_outage:
                    self._close_value_outage(entity_id, ts)
                if outages_reported and seen["outages_since"] is None:
                    self._conn.execute("UPDATE entities SET outages_since = ? WHERE entity_id = ?", (ts, entity_id))
                previous = seen["last_seen_ts"]
                if previous is not None and ts - previous > MIN_RECEIVE_GAP_SECONDS:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO receive_gaps (entity_id, start_ts, end_ts) VALUES (?, ?, ?)",
                        (entity_id, previous, ts),
                    )
                if seen["receive_gaps_since"] is None:
                    self._conn.execute(
                        "UPDATE entities SET receive_gaps_since = ? WHERE entity_id = ?",
                        (previous if previous is not None else ts, entity_id),
                    )
            if recorded:
                self._conn.execute(
                    """
                    UPDATE entities
                    SET row_count = row_count + 1,
                        first_ts = MIN(COALESCE(first_ts, ?), ?),
                        last_value = CASE
                            WHEN ? IS NOT NULL AND (last_ts IS NULL OR ? >= last_ts) THEN ?
                            ELSE last_value
                        END,
                        last_ts = MAX(COALESCE(last_ts, ?), ?),
                        last_seen_ts = CASE WHEN ? THEN MAX(COALESCE(last_seen_ts, ?), ?) ELSE last_seen_ts END,
                        updated_at = ?
                    WHERE entity_id = ?
                    """,
                    (saved_ts, saved_ts, value, saved_ts, value, saved_ts, saved_ts, int(received), ts, ts, time.time(), entity_id),
                )
            elif received:
                # Verworfen (Filter, Auflösung, ignorierter Wert): empfangen wurde er trotzdem.
                self._conn.execute(
                    "UPDATE entities SET last_seen_ts = MAX(COALESCE(last_seen_ts, ?), ?) WHERE entity_id = ?",
                    (ts, ts, entity_id),
                )
            self._conn.execute(
                "UPDATE ingested_events SET status = 'done', recorded = ?, completed_at = ? "
                "WHERE event_id = ? AND status = 'processing'",
                (int(recorded), time.time(), event_id),
            )

    def set_first_ts_and_add_rows(self, entity_id: str, first_ts: float, additional_rows: int) -> None:
        """Für den Symcon-Import (Konzept Abschnitt 03): setzt first_ts explizit
        auf einen älteren Wert (statt nur COALESCE wie record_write, das den
        vorhandenen first_ts nie überschreibt) und zählt die importierten
        Datensätze dazu — last_ts bleibt unangetastet, der Import bringt nie
        neuere Werte als der laufende Live-Betrieb. Ein unsinniger first_ts wird nicht übernommen (nur die Zeilen
        zählen)."""
        if not _ts_ok(first_ts):
            self.add_row_count(entity_id, additional_rows)
            return
        with self._lock, self._conn:
            self._conn.execute(
                """
                UPDATE entities
                SET row_count = row_count + ?, first_ts = ?, updated_at = ?
                WHERE entity_id = ?
                """,
                (additional_rows, first_ts, time.time(), entity_id),
            )

    def add_row_count(self, entity_id: str, additional_rows: int) -> None:
        """Für den Symcon-Import: zählt importierte Datensätze dazu, ohne
        first_ts/last_ts anzufassen (Import lag komplett innerhalb des
        ohnehin schon bekannten Zeitraums)."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE entities SET row_count = row_count + ?, updated_at = ? WHERE entity_id = ?",
                (additional_rows, time.time(), entity_id),
            )

    def set_config(
        self,
        entity_id: str,
        resolution: str | None = None,
        retention: str | None = None,
        decimals: str | None = None,
        value_filter: str | None = None,
        value_filter_heartbeat: str | None = None,
        gap_threshold: str | None = None,
        outlier_threshold: str | None = None,
        display_mode: str | None = None,
        custom_name: str | None = None,
        compact_target: str | None = None,
        ignore_values_enabled: bool | None = None,
        ignore_values: str | None = None,
        link_label: str | None = None,
        link_url: str | None = None,
    ) -> None:
        """Ändert Auflösung, Aufbewahrung, Nachkommastellen und/oder die Lücken-/
        Ausreißer-Schwellwerte einer Entität (Konzept Abschnitt 03/04). Alle
        Parameter optional, damit ein Aufrufer auch nur eines davon ändern kann.
        Gültigkeitsprüfung der Werte liegt bewusst beim Aufrufer (main.py) — der
        Index ist hier bewusst dünn und kennt die Anzeige-Labels nicht."""
        updates: list[str] = []
        params: list[str | int] = []
        if resolution is not None:
            updates.append("resolution = ?")
            params.append(resolution)
        if retention is not None:
            updates.append("retention = ?")
            params.append(retention)
        if decimals is not None:
            updates.append("decimals = ?")
            params.append(decimals)
        if value_filter is not None:
            updates.append("value_filter = ?")
            params.append(value_filter)
        if value_filter_heartbeat is not None:
            updates.append("value_filter_heartbeat = ?")
            params.append(value_filter_heartbeat)
        if ignore_values_enabled is not None:
            updates.append("ignore_values_enabled = ?")
            params.append(int(ignore_values_enabled))
        if ignore_values is not None:
            updates.append("ignore_values = ?")
            params.append(ignore_values)
        if gap_threshold is not None:
            updates.append("gap_threshold = ?")
            params.append(gap_threshold)
        if outlier_threshold is not None:
            updates.append("outlier_threshold = ?")
            params.append(outlier_threshold)
        if compact_target is not None:
            updates.append("compact_target = ?")
            params.append(compact_target)
        if display_mode is not None:
            updates.append("display_mode = ?")
            params.append(display_mode)
        if custom_name is not None:
            # Leerstring löscht den Override bewusst (zurück auf friendly_name/
            # entity_id), anders als bei den übrigen Feldern oben gibt es hier
            # keinen "leer aber gültig"-Wert.
            updates.append("custom_name = ?")
            params.append(custom_name or None)
        if link_label is not None:
            updates.append("link_label = ?")
            params.append(link_label or None)
        if link_url is not None:
            updates.append("link_url = ?")
            params.append(link_url or None)
        if not updates:
            return
        updates.append("updated_at = ?")
        params.append(time.time())
        params.append(entity_id)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE entities SET {', '.join(updates)} WHERE entity_id = ?", params
            )

    def add_size_bytes(self, entity_id: str, delta: int) -> None:
        """Zählt Bytes auf die Größe der Entität — aufgerufen nach jeder Parquet-Rotation."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE entities SET size_bytes = size_bytes + ?, updated_at = ? WHERE entity_id = ?",
                (delta, time.time(), entity_id),
            )

    def replace_entity_storage_stats(self, rows: list[dict]) -> None:
        """Ersetzt abgeleitete Dateikennzahlen für mehrere Entitäten atomar."""
        if not rows:
            return
        now = time.time()
        values = []
        for row in rows:
            entity_id = validate_entity_id(row["entity_id"])
            first, last = row["actual_first_ts"], row["actual_last_ts"]
            # Ein unsinniger Wert ersetzt die bisherige Grenze nicht (der Abgleich filtert ihn schon, das hier ist die
            # letzte Linie): lieber die alte stehen lassen als Seiten mit einem 500 scheitern zu lassen.
            values.append((
                int(row["actual_row_count"]),
                int(row["actual_size_bytes"]),
                int(_ts_ok(first)), first,
                int(_ts_ok(last)), last,
                now,
                entity_id,
            ))
        with self._lock, self._conn:
            self._conn.executemany(
                """UPDATE entities
                   SET row_count = ?, size_bytes = ?,
                       first_ts = CASE WHEN ? THEN ? ELSE first_ts END,
                       last_ts = CASE WHEN ? THEN ? ELSE last_ts END,
                       updated_at = ?
                   WHERE entity_id = ?""",
                values,
            )

    def set_first_ts(self, entity_id: str, first_ts: float | None) -> None:
        """Setzt first_ts explizit (anders als record_write()'s COALESCE, das einen
        vorhandenen Wert nie überschreibt) — für storage/retention.py: nach dem
        Löschen der ältesten Archiv-Monate zeigt first_ts sonst weiter auf
        längst entfernte Daten."""
        if not _ts_ok(first_ts):
            return
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE entities SET first_ts = ?, updated_at = ? WHERE entity_id = ?",
                (first_ts, time.time(), entity_id),
            )

    def bump_ts_bounds(self, entity_id: str, ts: float, value: float | None = None) -> None:
        """Erweitert first_ts/last_ts, falls ts außerhalb des bisher bekannten
        Bereichs liegt — für den Bearbeitungsbereich (nachträglich hinzugefügte
        Werte, Konzept-Erweiterung): anders als ein regulärer Live-Write über
        record_write() (der ausschließlich ans Ende anfügt) kann ein manuell
        eingefügter Wert vor first_ts oder zwischen first_ts und last_ts liegen.
        MIN/MAX hier sind SQLites 2-argumentige Skalarfunktionen (kleinerer/
        größerer der beiden Werte), nicht die 1-spaltigen Aggregatfunktionen. Ein unsinniger Zeitstempel (nach 2100)
        bleibt außen vor: MAX() hielte ihn sonst für immer fest."""
        if not _ts_ok(ts):
            return
        with self._lock, self._conn:
            self._conn.execute(
                """UPDATE entities
                   SET first_ts = MIN(COALESCE(first_ts, ?), ?),
                       last_value = CASE
                           WHEN ? IS NOT NULL AND (last_ts IS NULL OR ? >= last_ts) THEN ?
                           ELSE last_value
                       END,
                       last_ts = MAX(COALESCE(last_ts, ?), ?),
                       updated_at = ?
                   WHERE entity_id = ?""",
                (ts, ts, value, ts, value, ts, ts, time.time(), entity_id),
            )

    @staticmethod
    def _entity_filter_conditions(
        search: str | None,
        type_filter: str | list[str] | None,
        unit_filter: str | None,
        favorites_only: bool,
        category_filter: list[str] | None = None,
        area_filter: tuple[list[str], list[str] | None] | None = None,
    ) -> tuple[list[str], list[str]]:
        if isinstance(type_filter, str):
            type_filter = [type_filter]
        types = [t for t in (type_filter or []) if t and t != "all"]

        conditions: list[str] = []
        params: list[str] = []
        if search:
            conditions.append(
                "(entities.entity_id LIKE ? OR entities.friendly_name LIKE ? OR entities.custom_name LIKE ?)"
            )
            like = f"%{search}%"
            params += [like, like, like]
        if types:
            placeholders = ", ".join("?" for _ in types)
            conditions.append(f"entities.aggregation_type IN ({placeholders})")
            params += types
        if unit_filter and unit_filter != "all":
            if unit_filter == "__none__":
                conditions.append("entities.unit IS NULL")
            else:
                conditions.append("entities.unit = ?")
                params.append(unit_filter)
        if favorites_only:
            conditions.append("entities.is_favorite = 1")
        # Kategorie: Kategorie-IDs und/oder „none“ (ohne Kategorie), ODER-verknüpft;
        # „all“, leer oder nichts Brauchbares heißt: kein Filter.
        category_ids = [int(c) for c in (category_filter or []) if c.isdigit()]
        without = "none" in (category_filter or [])
        if category_ids or without:
            parts: list[str] = []
            if category_ids:
                placeholders = ", ".join("?" for _ in category_ids)
                parts.append(
                    "entities.entity_id IN (SELECT entity_id FROM entity_category "
                    f"WHERE category_id IN ({placeholders}))"
                )
                params += category_ids
            if without:
                parts.append("entities.entity_id NOT IN (SELECT entity_id FROM entity_category)")
            conditions.append("(" + " OR ".join(parts) + ")")
        # Raum: (Entitäten in den gewählten Räumen, Entitäten mit irgendeinem Raum oder None).
        # Die Räume liegen nicht in der Datenbank (Katalog der Integration, siehe
        # entity_areas.py), die Entitätslisten kommen deshalb als JSON-Parameter — ohne
        # Obergrenze für die Zahl der Platzhalter.
        if area_filter is not None:
            include, with_area = area_filter
            parts = []
            if include:
                parts.append("entities.entity_id IN (SELECT value FROM json_each(?))")
                params.append(json.dumps(include))
            if with_area is not None:
                parts.append("entities.entity_id NOT IN (SELECT value FROM json_each(?))")
                params.append(json.dumps(with_area))
            # Nur „Raum ohne Treffer“ gewählt (z. B. ein Raum ohne Entitäten): nichts passt.
            conditions.append("(" + " OR ".join(parts) + ")" if parts else "0")
        return conditions, params

    def list_entities(
        self,
        search: str | None = None,
        type_filter: str | list[str] | None = None,
        unit_filter: str | None = None,
        sort: str = "entity_id",
        direction: str = "asc",
        favorites_only: bool = False,
        limit: int | None = None,
        offset: int = 0,
        category_filter: list[str] | None = None,
        area_filter: tuple[list[str], list[str] | None] | None = None,
    ) -> list[sqlite3.Row]:
        """search filtert per LIKE auf entity_id/friendly_name, type_filter auf
        aggregation_type — ein einzelner Typ (Rückwärtskompatibilität), eine Liste
        von Typen (Mehrfachauswahl, ODER-verknüpft) oder "all"/None/leere Liste für
        "kein Filter". unit_filter filtert exakt auf unit — der Sentinel "__none__"
        steht für Entitäten ohne Einheit (unit IS NULL), None/"all" für "kein Filter".
        sort kommt aus SORTABLE_COLUMNS (Allowlist statt direkter Interpolation —
        Spaltennamen lassen sich in SQLite nicht parametrisieren). Anders als bei
        Charts/Tabellen stehen Favoriten hier NICHT automatisch zuerst — die Liste
        bleibt beim gewählten sort (i. d. R. alphabetisch), favorites_only blendet
        stattdessen den Rest ganz aus (eigene Ansicht statt Umsortierung).

        limit/offset (ZP-004 in PERFORMANCE.md) grenzen das Ergebnis bereits in
        SQL ein, statt die komplette gefilterte Menge zu laden und erst in Python
        zu paginieren — limit=None (Standard) liefert weiterhin alle Treffer, für
        Aufrufer, die die volle Liste brauchen (Wartungsjobs, Exporte, interne
        Iterationen).

        deleted_count ist eine normale, gepflegte Spalte auf entities (siehe
        mark_deleted()/undo_last_deleted_batch()/remove_deleted_points()/
        clear_entity_data()) und kommt daher mit entities.* praktisch gratis
        mit — früher aggregierte hier bei JEDEM Aufruf ein LEFT JOIN die
        komplette deleted_points-Tabelle neu (ZP-003 in PERFORMANCE.md, bei
        1,5 Mio. Löschmarkierungen ~75-78 ms pro Seitenaufruf/Tastendruck in
        der Entitätenliste)."""
        column = SORTABLE_COLUMNS.get(sort, "entity_id")
        direction_sql = "DESC" if direction == "desc" else "ASC"

        conditions, params = self._entity_filter_conditions(
            search, type_filter, unit_filter, favorites_only, category_filter, area_filter
        )

        query = "SELECT entities.* FROM entities"
        if sort == "category":
            query += (
                " LEFT JOIN entity_category AS ec ON ec.entity_id = entities.entity_id"
                " LEFT JOIN entity_categories AS cat ON cat.id = ec.category_id"
            )
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += f" ORDER BY {column} {direction_sql}, entities.entity_id ASC"
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params = [*params, limit, offset]

        return self._read_conn().execute(query, params).fetchall()

    def count_entities(
        self,
        search: str | None = None,
        type_filter: str | list[str] | None = None,
        unit_filter: str | None = None,
        favorites_only: bool = False,
        category_filter: list[str] | None = None,
        area_filter: tuple[list[str], list[str] | None] | None = None,
    ) -> int:
        """Gesamtzahl der Treffer für dieselben Filter wie list_entities() —
        Grundlage für die Seiteninfo bei SQL-seitiger Pagination (ZP-004)."""
        conditions, params = self._entity_filter_conditions(
            search, type_filter, unit_filter, favorites_only, category_filter, area_filter
        )
        query = "SELECT COUNT(*) AS total FROM entities"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        with self._lock, self._conn:
            row = self._conn.execute(query, params).fetchone()
            return int(row["total"])

    # ---- Kategorien (ROADMAP 1.42) ---------------------------------------------------------

    def list_entity_categories(self) -> list[dict]:
        """Alle Kategorien in der Reihenfolge der Sortierung, je mit der Zahl
        der zugeordneten Entitäten."""
        rows = self._read_conn().execute(
            "SELECT c.id, c.name, c.position, c.color_slot, "
            "(SELECT COUNT(*) FROM entity_category ec WHERE ec.category_id = c.id) AS entity_count "
            "FROM entity_categories c ORDER BY c.position ASC, c.id ASC"
        ).fetchall()
        return [dict(row) for row in rows]

    def category_map_for(self, entity_ids: list[str]) -> dict[str, int]:
        """entity_id → category_id für die genannten Entitäten (ohne Kategorie
        fehlt der Schlüssel) — ein Aufruf je Seite der Liste statt einer
        Abfrage je Zeile."""
        if not entity_ids:
            return {}
        placeholders = ", ".join("?" for _ in entity_ids)
        rows = self._read_conn().execute(
            f"SELECT entity_id, category_id FROM entity_category WHERE entity_id IN ({placeholders})",  # noqa: S608 — nur Platzhalter
            entity_ids,
        ).fetchall()
        return {row["entity_id"]: row["category_id"] for row in rows}

    def get_entity_category_id(self, entity_id: str) -> int | None:
        row = self._read_conn().execute(
            "SELECT category_id FROM entity_category WHERE entity_id = ?", (entity_id,)
        ).fetchone()
        return int(row["category_id"]) if row else None

    def _validate_category_name_locked(self, name: str, exclude_id: int | None = None) -> str:
        trimmed = name.strip()
        if not trimmed:
            raise InvalidNameError(tr("Bitte einen Namen eingeben."))
        if len(trimmed) > MAX_CATEGORY_NAME_LENGTH:
            raise NameTooLongError(
                tr("Der Name darf höchstens {MAX_SAVED_NAME_LENGTH} Zeichen lang sein (aktuell {len}).",
                   MAX_SAVED_NAME_LENGTH=MAX_CATEGORY_NAME_LENGTH, len=len(trimmed))
            )
        if _normalized_name(trimmed) in self._taken_names_locked("entity_categories", exclude_id):
            raise DuplicateNameError(
                tr("{v} mit dem Namen \"{trimmed}\" gibt es bereits. Bitte einen anderen Namen wählen.",
                   v=tr(_NAME_UNIQUE_TABLES["entity_categories"]), trimmed=trimmed)
            )
        return trimmed

    def validate_new_category_name(self, name: str) -> str:
        """Prüft Länge, Eindeutigkeit und die Obergrenze, ohne etwas anzulegen —
        für Aufrufer, die erst nach einem anderen Schritt anlegen."""
        with self._lock:
            trimmed = self._validate_category_name_locked(name)
            count = self._conn.execute("SELECT COUNT(*) FROM entity_categories").fetchone()[0]
            if count >= MAX_CATEGORIES:
                raise InvalidNameError(tr("Es sind höchstens {n} Kategorien möglich.", n=MAX_CATEGORIES))
            return trimmed

    def _create_category_locked(self, name: str, color_slot: int | None) -> int:
        trimmed = self._validate_category_name_locked(name)
        count, max_pos = self._conn.execute(
            "SELECT COUNT(*), MAX(position) FROM entity_categories"
        ).fetchone()
        if count >= MAX_CATEGORIES:
            raise InvalidNameError(
                tr("Es sind höchstens {n} Kategorien möglich.", n=MAX_CATEGORIES)
            )
        if color_slot is None or not 1 <= color_slot <= CATEGORY_COLOR_SLOTS:
            # Reihum vergeben: die ersten acht Kategorien unterscheiden sich,
            # danach wiederholen sich die Farben (bewusst erlaubt).
            color_slot = count % CATEGORY_COLOR_SLOTS + 1
        cursor = self._conn.execute(
            "INSERT INTO entity_categories (name, position, color_slot) VALUES (?, ?, ?)",
            (trimmed, (max_pos or 0) + 1, color_slot),
        )
        return int(cursor.lastrowid)

    def create_entity_category(self, name: str, color_slot: int | None = None) -> int:
        with self._lock, self._conn:
            return self._create_category_locked(name, color_slot)

    def create_entity_categories(self, names: list[str]) -> list[int]:
        """Mehrere Kategorien in einem Zug (die Vorschläge aus dem Leer-
        Zustand): alles oder nichts, eine bereits vorhandene oder doppelte
        Namensangabe bricht das Ganze ab."""
        with self._lock, self._conn:
            return [self._create_category_locked(name, None) for name in names]

    def rename_entity_category(self, category_id: int, name: str) -> bool:
        with self._lock, self._conn:
            trimmed = self._validate_category_name_locked(name, exclude_id=category_id)
            cursor = self._conn.execute(
                "UPDATE entity_categories SET name = ? WHERE id = ?", (trimmed, category_id)
            )
            return cursor.rowcount > 0

    def set_entity_category_color(self, category_id: int, color_slot: int) -> bool:
        if not 1 <= color_slot <= CATEGORY_COLOR_SLOTS:
            return False
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE entity_categories SET color_slot = ? WHERE id = ?", (color_slot, category_id)
            )
            return cursor.rowcount > 0

    def reorder_entity_categories(self, ordered_ids: list[int]) -> None:
        """Legt die Reihenfolge fest; nicht genannte Kategorien rücken ans Ende
        (in ihrer bisherigen Reihenfolge), damit nichts durch einen veralteten
        Aufruf verloren geht oder doppelt positioniert wird."""
        with self._lock, self._conn:
            existing = [
                row["id"] for row in self._conn.execute(
                    "SELECT id FROM entity_categories ORDER BY position ASC, id ASC"
                ).fetchall()
            ]
            seen: set[int] = set()
            final: list[int] = []
            for category_id in [*ordered_ids, *existing]:
                if category_id in existing and category_id not in seen:
                    seen.add(category_id)
                    final.append(category_id)
            for position, category_id in enumerate(final, start=1):
                self._conn.execute(
                    "UPDATE entity_categories SET position = ? WHERE id = ?", (position, category_id)
                )

    def delete_entity_category(self, category_id: int) -> int:
        """Löscht die Kategorie; ihre Entitäten stehen danach ohne Kategorie da
        (die Entitäten selbst bleiben unberührt). Gibt die Zahl der gelösten
        Zuordnungen zurück, -1 wenn es die Kategorie nicht gibt."""
        with self._lock, self._conn:
            cursor = self._conn.execute("DELETE FROM entity_categories WHERE id = ?", (category_id,))
            if cursor.rowcount == 0:
                return -1
            released = self._conn.execute(
                "DELETE FROM entity_category WHERE category_id = ?", (category_id,)
            )
            return released.rowcount

    def set_entities_category(
        self, entity_ids: list[str], category_id: int | None, *,
        only_known: bool = True, keep_existing: bool = False,
    ) -> int:
        """Ordnet die Entitäten einer Kategorie zu; category_id=None löst die
        Zuordnung. Unbekannte Entitäten werden übersprungen (eine Auswahl kann
        zwischen Markieren und Absenden gelöscht worden sein). Gibt die Zahl der
        tatsächlich geänderten Entitäten zurück. Eine unbekannte Kategorie
        führt zu ValueError, damit keine Zuordnung ins Leere zeigt.

        only_known=False ordnet auch Entitäten zu, die es noch nicht gibt (der
        Auswahl-Assistent setzt die Kategorie, bevor der erste Wert ankommt);
        keep_existing=True lässt Entitäten mit Kategorie unverändert."""
        with self._lock, self._conn:
            if category_id is not None:
                known = self._conn.execute(
                    "SELECT 1 FROM entity_categories WHERE id = ?", (category_id,)
                ).fetchone()
                if known is None:
                    raise ValueError(tr("Kategorie nicht gefunden"))
            changed = 0
            for entity_id in dict.fromkeys(entity_ids):
                if only_known:
                    exists = self._conn.execute(
                        "SELECT 1 FROM entities WHERE entity_id = ?", (entity_id,)
                    ).fetchone()
                    if exists is None:
                        continue
                if keep_existing and category_id is not None and self._conn.execute(
                    "SELECT 1 FROM entity_category WHERE entity_id = ?", (entity_id,)
                ).fetchone():
                    continue
                if category_id is None:
                    cursor = self._conn.execute("DELETE FROM entity_category WHERE entity_id = ?", (entity_id,))
                else:
                    cursor = self._conn.execute(
                        "INSERT INTO entity_category (entity_id, category_id) VALUES (?, ?) "
                        "ON CONFLICT(entity_id) DO UPDATE SET category_id = excluded.category_id "
                        "WHERE category_id != excluded.category_id",
                        (entity_id, category_id),
                    )
                changed += cursor.rowcount
            return changed

    def set_entity_favorite(self, entity_id: str, favorite: bool) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE entities SET is_favorite = ?, updated_at = ? WHERE entity_id = ?",
                (int(favorite), time.time(), entity_id),
            )

    def set_entity_hourly_rollup(self, entity_id: str, enabled: bool) -> None:
        """Setzt/löscht das hourly_rollup-Flag (siehe Schema-Kommentar) — von
        energiedashboard_routes.py beim Speichern der Rollen-Konfiguration
        aufgerufen, nie direkt vom Nutzer."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE entities SET hourly_rollup = ?, updated_at = ? WHERE entity_id = ?",
                (int(enabled), time.time(), entity_id),
            )

    def list_hourly_rollup_entity_ids(self) -> list[str]:
        """Alle Entitäten mit gesetztem hourly_rollup-Flag — Grundlage für den
        rückwirkenden Backfill bereits archivierter Monate."""
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT entity_id FROM entities WHERE hourly_rollup = 1"
            ).fetchall()
            return [row["entity_id"] for row in rows]

    def set_entity_historic(self, entity_id: str, historic: bool) -> None:
        """Markiert eine Entität als „historisch“ bzw. nimmt die Markierung zurück
        (siehe Spalten-Migration oben). Berührt updated_at nicht: das ist keine
        Änderung an der Entität selbst, sondern an der Inaktiv-Erkennung."""
        with self._lock, self._conn:
            if historic:
                self._conn.execute(
                    "UPDATE entities SET historic = 1, historic_since = ?, historic_rows = row_count WHERE entity_id = ?",
                    (time.time(), entity_id),
                )
            else:
                self._conn.execute(
                    "UPDATE entities SET historic = 0, historic_since = NULL, historic_rows = NULL WHERE entity_id = ?",
                    (entity_id,),
                )

    def set_entity_chart_options(self, entity_id: str, options: dict) -> None:
        """Speichert den vollständigen Chart-Optionen-Stand einer Entität
        (Optionen-Menü, entity_detail.html) — {} setzt sie wieder auf die
        globalen Standardwerte zurück ("Auf Standard zurücksetzen"), siehe
        Kommentar bei der Spalten-Migration oben."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE entities SET chart_options = ?, updated_at = ? WHERE entity_id = ?",
                (json.dumps(options), time.time(), entity_id),
            )

    def list_distinct_units(self) -> list[str | None]:
        """Alle tatsächlich vorkommenden Einheiten (inkl. None für "ohne Einheit"),
        sortiert — Grundlage für den Einheit-Filter im CSV-Export (Konzept
        Abschnitt 09)."""
        with self._lock, self._conn:
            rows = self._conn.execute("SELECT DISTINCT unit FROM entities ORDER BY unit ASC").fetchall()
        return [row["unit"] for row in rows]

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        """Bewusst über self._conn statt _read_conn(): dieser Wert entscheidet
        u. a. über ensure_api_token() bei jeder einzelnen API-Anfrage
        (api_routes.py::check_auth) — ein verpasster, momentan leerer Read
        würde dort sofort einen neuen Token erzeugen und den echten
        überschreiben. Das rechtfertigt hier die Lock-Wartezeit, die
        _read_conn() für die anderen, unkritischen Reads gerade vermeidet."""
        with self._lock, self._conn:
            row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def set_settings(self, values: dict[str, str]) -> None:
        """Mehrere Einstellungen in einer Transaktion: entweder alle oder keine."""
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                list(values.items()),
            )

    def create_backup_job(self, trigger: str, scheduled_for: float | None = None) -> int:
        now = time.time()
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO backup_jobs (trigger, scheduled_for, status, created_at) "
                "VALUES (?, ?, 'queued', ?)",
                (trigger, scheduled_for, now),
            )
            return int(cur.lastrowid)

    def update_backup_job(self, job_id: int, **values) -> None:
        allowed = {
            "started_at", "finished_at", "status", "filename", "size_bytes", "error",
            "external_status", "external_target", "external_finished_at", "external_error",
        }
        updates = {key: value for key, value in values.items() if key in allowed}
        if not updates:
            return
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE backup_jobs SET {assignments} WHERE id = ?",
                [*updates.values(), job_id],
            )

    def list_backup_jobs(self, limit: int = 20) -> list[sqlite3.Row]:
        safe_limit = max(1, min(int(limit), 100))
        with self._lock, self._conn:
            return self._conn.execute(
                "SELECT * FROM backup_jobs ORDER BY created_at DESC, id DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()

    def get_last_successful_backup_job(self) -> sqlite3.Row | None:
        """Letzter ERFOLGREICHER Backup-Lauf — im Unterschied zu
        list_backup_jobs() (jeder Status, für die Verlaufsanzeige) hier
        gezielt nur 'success': ein fehlgeschlagener oder noch laufender Job
        hat keine reale, kopierbare Datei. Grundlage für /api/notices'
        "latest_backup"-Feld (siehe notices.latest_backup_info())."""
        with self._lock, self._conn:
            return self._conn.execute(
                "SELECT * FROM backup_jobs WHERE status = 'success' "
                "ORDER BY created_at DESC, id DESC LIMIT 1",
            ).fetchone()

    def get_backup_job(self, job_id: int) -> sqlite3.Row | None:
        with self._lock, self._conn:
            return self._conn.execute(
                "SELECT * FROM backup_jobs WHERE id = ?", (job_id,),
            ).fetchone()

    def get_backup_job_by_filename(self, filename: str) -> sqlite3.Row | None:
        """Jüngster erfolgreicher Lauf zu einer Backup-Datei (Übertragungsstatus)."""
        with self._lock, self._conn:
            return self._conn.execute(
                "SELECT * FROM backup_jobs WHERE filename = ? AND status = 'success' "
                "ORDER BY created_at DESC, id DESC LIMIT 1",
                (filename,),
            ).fetchone()

    def list_backup_external_states(self) -> dict[str, sqlite3.Row]:
        """Dateiname → Job-Zeile (jüngste je Datei) für die Spalte „Extern“ und
        die Aufbewahrung. Nur erfolgreiche Läufe haben einen Dateinamen."""
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT * FROM backup_jobs WHERE status = 'success' AND filename IS NOT NULL "
                "ORDER BY created_at ASC, id ASC"
            ).fetchall()
        return {row["filename"]: row for row in rows}

    def recover_interrupted_backup_jobs(self, now: float | None = None) -> int:
        finished_at = time.time() if now is None else now
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE backup_jobs SET status = 'interrupted', finished_at = ?, "
                "error = COALESCE(error, 'App wurde während der Sicherung beendet') "
                "WHERE status IN ('queued', 'running')",
                (finished_at,),
            )
            count = cur.rowcount
            # Eine beim Beenden laufende Übertragung auf das externe Ziel gilt
            # als fehlgeschlagen, sonst bliebe sie ewig „wird übertragen“.
            self._conn.execute(
                "UPDATE backup_jobs SET external_status = 'failed', external_finished_at = ?, "
                "external_error = COALESCE(external_error, 'App wurde während der Übertragung beendet') "
                "WHERE external_status = 'running'",
                (finished_at,),
            )
            return count

    def create_retention_job(self, trigger: str, scheduled_for: float | None = None) -> int:
        now = time.time()
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO retention_jobs (trigger, scheduled_for, status, created_at) "
                "VALUES (?, ?, 'queued', ?)",
                (trigger, scheduled_for, now),
            )
            return int(cur.lastrowid)

    def update_retention_job(self, job_id: int, **values) -> None:
        allowed = {
            "started_at", "finished_at", "status", "rows_deleted", "bytes_freed",
            "months_deleted", "entities_affected", "error",
        }
        updates = {key: value for key, value in values.items() if key in allowed}
        if not updates:
            return
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE retention_jobs SET {assignments} WHERE id = ?",
                [*updates.values(), job_id],
            )

    def list_retention_jobs(self, limit: int = 10) -> list[sqlite3.Row]:
        safe_limit = max(1, min(int(limit), 100))
        with self._lock, self._conn:
            return self._conn.execute(
                "SELECT * FROM retention_jobs ORDER BY created_at DESC, id DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()

    def get_retention_job_totals(self, since_ts: float = 0.0) -> dict:
        """Aggregiert erfolgreiche, endgültige Retention-Löschungen."""
        with self._lock, self._conn:
            row = self._conn.execute(
                """
                SELECT COUNT(*) AS job_count,
                       COALESCE(SUM(rows_deleted), 0) AS rows_deleted,
                       COALESCE(SUM(bytes_freed), 0) AS bytes_freed,
                       COALESCE(SUM(months_deleted), 0) AS months_deleted,
                       COALESCE(SUM(entities_affected), 0) AS entities_affected
                FROM retention_jobs
                WHERE status = 'success'
                  AND COALESCE(finished_at, created_at) >= ?
                """,
                (since_ts,),
            ).fetchone()
            return dict(row)

    def recover_interrupted_retention_jobs(self, now: float | None = None) -> int:
        finished_at = time.time() if now is None else now
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE retention_jobs SET status = 'interrupted', finished_at = ?, "
                "error = COALESCE(error, 'App wurde während der Retention beendet') "
                "WHERE status IN ('queued', 'running')",
                (finished_at,),
            )
            return cur.rowcount

    def log_entity_action(
        self,
        entity_id: str | None,
        action: str,
        trigger: str,
        started_at: float,
        finished_at: float,
        status: str,
        rows_affected: int | None = None,
        detail: str | None = None,
        error: str | None = None,
    ) -> None:
        """Ein Eintrag in Housekeeping → Aktivität — Korrektur/Hinzufügen/
        Bereinigen/Verdichten hatten bisher keine eigene Spur (anders als
        Backup/Retention mit ihren jeweiligen Job-Tabellen). `detail` ist
        vom Aufrufer bereits als JSON-String übergeben, nicht hier serialisiert
        — der Index kennt die Struktur der einzelnen Aktionstypen nicht."""
        with self._lock, self._conn:
            self._conn.execute(
                """INSERT INTO entity_actions
                    (entity_id, action, trigger, started_at, finished_at, status,
                     rows_affected, detail, error, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (entity_id, action, trigger, started_at, finished_at, status,
                 rows_affected, detail, error, time.time()),
            )

    def list_entity_actions(self, limit: int = 100) -> list[sqlite3.Row]:
        safe_limit = max(1, min(int(limit), 500))
        with self._lock, self._conn:
            return self._conn.execute(
                "SELECT * FROM entity_actions ORDER BY created_at DESC, id DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()

    def list_entity_actions_by_action(self, action: str, *, since_ts: float | None = None, limit: int = 200) -> list[sqlite3.Row]:
        """Protokolleinträge EINER Aktionsart über alle Entitäten, neueste zuerst (z. B. die Läufe von
        „Duplikate automatisch entfernen“, die keiner einzelnen Entität gehören)."""
        sql = "SELECT * FROM entity_actions WHERE action = ?"
        params: list = [action]
        if since_ts is not None:
            sql += " AND created_at >= ?"
            params.append(since_ts)
        sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(max(1, min(int(limit), 500)))
        with self._lock, self._conn:
            return self._conn.execute(sql, params).fetchall()

    def list_entity_actions_for_entity(
        self,
        entity_id: str,
        *,
        since_ts: float | None = None,
        actions: tuple[str, ...] = (),
        limit: int = 500,
    ) -> list[sqlite3.Row]:
        """Verlauf EINER Entität (Reiter „Verlauf“) — dieselbe Tabelle wie die
        globale Aktivität, nur gefiltert. Läufe ohne Entität (z. B. die globale
        Aufbewahrung) gehören nicht dazu."""
        where = ["entity_id = ?"]
        params: list = [entity_id]
        if since_ts is not None:
            where.append("created_at >= ?")
            params.append(since_ts)
        if actions:
            where.append(f"action IN ({','.join('?' * len(actions))})")
            params.extend(actions)
        params.append(max(1, min(int(limit), 1000)))
        with self._lock, self._conn:
            return self._conn.execute(
                f"SELECT * FROM entity_actions WHERE {' AND '.join(where)} "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                params,
            ).fetchall()

    # -- Eindeutige Namen (Dashboards/Charts/Tabellen) -------------------------
    # Die drei folgenden Helfer setzen voraus, dass der Aufrufer self._lock
    # bereits hält (threading.Lock ist nicht reentrant) — sie laufen deshalb
    # innerhalb derselben Transaktion wie das INSERT/UPDATE, das sie absichern,
    # und können nicht mit einem parallelen Schreibvorgang um die Wette prüfen.

    def _taken_names_locked(self, table: str, exclude_id: int | None) -> set[str]:
        # table stammt ausschließlich aus _NAME_UNIQUE_TABLES (feste Literale
        # der Aufrufer), nie aus Nutzereingaben — die f-String-Interpolation
        # eines Tabellennamens ist hier deshalb unbedenklich; Platzhalter sind
        # für Tabellennamen in SQLite ohnehin nicht zulässig. Bewusst eine
        # echte Prüfung statt assert: die fällt unter "python -O" weg und
        # damit genau die Absicherung der Interpolation.
        if table not in _NAME_UNIQUE_TABLES:
            raise ValueError(tr("Keine Namenstabelle: {table}", table=table))
        rows = self._conn.execute(f"SELECT id, name FROM {table}").fetchall()
        return {
            _normalized_name(row["name"]) for row in rows if row["id"] != exclude_id
        }

    def _ensure_valid_name_locked(
        self, table: str, name: str, exclude_id: int | None = None
    ) -> None:
        trimmed = name.strip()
        if len(trimmed) > MAX_SAVED_NAME_LENGTH:
            raise NameTooLongError(
                tr("Der Name darf höchstens {MAX_SAVED_NAME_LENGTH} Zeichen lang sein (aktuell {len}).", MAX_SAVED_NAME_LENGTH=MAX_SAVED_NAME_LENGTH, len=len(trimmed))
            )
        if _normalized_name(trimmed) in self._taken_names_locked(table, exclude_id):
            raise DuplicateNameError(
                tr("{v} mit dem Namen \"{trimmed}\" gibt es bereits. Bitte einen anderen Namen wählen.", v=tr(_NAME_UNIQUE_TABLES[table]), trimmed=trimmed)
            )

    def _unused_name_locked(
        self, table: str, first: str, following: Callable[[int], str]
    ) -> str:
        """Erster freier Name: zuerst `first`, danach `following(2)`,
        `following(3)`, … — für automatisch vergebene Namen, die nicht an der
        Eindeutigkeitsprüfung scheitern dürfen."""
        taken = self._taken_names_locked(table, None)
        candidate = first
        counter = 2
        while _normalized_name(candidate) in taken:
            candidate = following(counter)
            counter += 1
        return candidate

    def _copy_name_locked(self, table: str, name: str) -> str:
        """"X (Kopie)", danach "X (Kopie 2)" usw. — sonst liefe schon das
        zweite Duplizieren desselben Eintrags in die Eindeutigkeitsprüfung.

        Der Ursprungsname wird so weit gekürzt, dass Name + Zusatz die
        Längengrenze einhalten: sonst ließe sich ein Eintrag mit bereits
        maximal langem Namen überhaupt nicht mehr duplizieren, weil das
        create_*() darunter an der eigenen Längenprüfung scheiterte."""
        stem = name.strip()

        def mit_zusatz(zusatz: str) -> str:
            return f"{stem[:MAX_SAVED_NAME_LENGTH - len(zusatz)].rstrip()}{zusatz}"

        return self._unused_name_locked(
            table, mit_zusatz(" (Kopie)"), lambda n: mit_zusatz(f" (Kopie {n})")
        )

    def copy_name_for(self, table: str, name: str) -> str:
        """Öffentliche Variante von _copy_name_locked() für die Duplizieren-
        Routen, die den Namen VOR dem eigentlichen create_*() brauchen."""
        with self._lock, self._conn:
            return self._copy_name_locked(table, name)

    def free_name_for(self, table: str, base: str) -> str:
        """Freier Vorgabename ("Neues Dashboard", "Neues Dashboard 2", …) für
        den Fall, dass beim Anlegen gar kein Name eingegeben wurde."""
        with self._lock, self._conn:
            return self._unused_name_locked(table, base, lambda n: f"{base} {n}")

    def create_saved_chart(
        self,
        name: str,
        entity_ids: list[str],
        range_key: str,
        continuous: bool,
        entity_names: dict[str, str] | None = None,
        hidden_entity_ids: list[str] | None = None,
        resolution_preset: str = "auto",
        dynamic_y_axis: bool = True,
        dashboard_animation: bool = True,
        chart_stats: bool = True,
        legend_metrics: list[str] | None = None,
        legend_style: str = "chips",
        legend_size: str = "",
        chart_type: str = "auto",
        decimals: str = "auto",
        show_values: bool = False,
        average_line: bool = False,
        area_fill: bool = True,
        show_points: bool = False,
        raw: bool = False,
        stacked: bool = False,
        normalize: bool = False,
        average_style: str = "flat",
        horizontal: bool = False,
        donut_aggregation: str = "sum",
        period_anchor: str | None = None,
        compare_settings: dict | None = None,
        heatmap_states: dict | None = None,
        series_colors: dict | None = None,
        stack_groups: dict | None = None,
        series_style: dict | None = None,
        thresholds: dict | None = None,
        chart_areas: dict | None = None,
    ) -> int:
        now = time.time()
        with self._lock, self._conn:
            self._ensure_valid_name_locked("saved_charts", name)
            cur = self._conn.execute(
                "INSERT INTO saved_charts "
                "(name, entity_ids, range_key, continuous, entity_names, hidden_entity_ids, "
                "resolution_preset, "
                "dynamic_y_axis, dashboard_animation, chart_stats, legend_metrics, legend_style, legend_size, "
                "chart_type, decimals, show_values, average_line, area_fill, show_points, raw, stacked, normalize, "
                "average_style, horizontal, donut_aggregation, period_anchor, compare_settings, "
                "heatmap_states, series_colors, stack_groups, series_style, thresholds, chart_areas, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    name, json.dumps(entity_ids), range_key, int(continuous),
                    json.dumps(entity_names or {}), json.dumps(hidden_entity_ids or []),
                    resolution_preset,
                    int(dynamic_y_axis), int(dashboard_animation), int(chart_stats),
                    json.dumps(legend_metrics if legend_metrics is not None else ["sum"]),
                    legend_style, legend_size, chart_type, decimals, int(show_values),
                    int(average_line), int(area_fill), int(show_points), int(raw), int(stacked), int(normalize),
                    average_style, int(horizontal), donut_aggregation, period_anchor,
                    json.dumps(compare_settings or {}), json.dumps(heatmap_states or {}),
                    json.dumps(series_colors or {}), json.dumps(stack_groups or {}), json.dumps(series_style or {}),
                    json.dumps(thresholds or {}), json.dumps(chart_areas or {}), now, now,
                ),
            )
            return cur.lastrowid

    def update_saved_chart(
        self,
        chart_id: int,
        name: str,
        entity_ids: list[str],
        range_key: str,
        continuous: bool,
        entity_names: dict[str, str] | None = None,
        hidden_entity_ids: list[str] | None = None,
        resolution_preset: str = "auto",
        dynamic_y_axis: bool = True,
        dashboard_animation: bool = True,
        chart_stats: bool = True,
        legend_metrics: list[str] | None = None,
        legend_style: str = "chips",
        legend_size: str = "",
        chart_type: str = "auto",
        decimals: str = "auto",
        show_values: bool = False,
        average_line: bool = False,
        area_fill: bool = True,
        show_points: bool = False,
        raw: bool = False,
        stacked: bool = False,
        normalize: bool = False,
        average_style: str = "flat",
        horizontal: bool = False,
        donut_aggregation: str = "sum",
        period_anchor: str | None = None,
        compare_settings: dict | None = None,
        heatmap_states: dict | None = None,
        series_colors: dict | None = None,
        stack_groups: dict | None = None,
        series_style: dict | None = None,
        thresholds: dict | None = None,
        chart_areas: dict | None = None,
    ) -> None:
        with self._lock, self._conn:
            self._ensure_valid_name_locked("saved_charts", name, exclude_id=chart_id)
            self._conn.execute(
                "UPDATE saved_charts SET name = ?, entity_ids = ?, range_key = ?, continuous = ?, "
                "entity_names = ?, hidden_entity_ids = ?, resolution_preset = ?, "
                "dynamic_y_axis = ?, dashboard_animation = ?, "
                "chart_stats = ?, legend_metrics = ?, legend_style = ?, legend_size = ?, chart_type = ?, decimals = ?, "
                "show_values = ?, average_line = ?, area_fill = ?, show_points = ?, raw = ?, stacked = ?, normalize = ?, "
                "average_style = ?, horizontal = ?, donut_aggregation = ?, period_anchor = ?, "
                "compare_settings = ?, heatmap_states = ?, series_colors = ?, stack_groups = ?, series_style = ?, thresholds = ?, chart_areas = ?, updated_at = ? WHERE id = ?",
                (
                    name, json.dumps(entity_ids), range_key, int(continuous),
                    json.dumps(entity_names or {}), json.dumps(hidden_entity_ids or []),
                    resolution_preset,
                    int(dynamic_y_axis), int(dashboard_animation), int(chart_stats),
                    json.dumps(legend_metrics if legend_metrics is not None else ["sum"]),
                    legend_style, legend_size, chart_type, decimals, int(show_values),
                    int(average_line), int(area_fill), int(show_points), int(raw), int(stacked), int(normalize),
                    average_style, int(horizontal), donut_aggregation, period_anchor,
                    json.dumps(compare_settings or {}), json.dumps(heatmap_states or {}),
                    json.dumps(series_colors or {}), json.dumps(stack_groups or {}), json.dumps(series_style or {}),
                    json.dumps(thresholds or {}), json.dumps(chart_areas or {}), time.time(), chart_id,
                ),
            )

    def _row_to_saved_chart(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        d["entity_ids"] = json.loads(d["entity_ids"])
        d["continuous"] = bool(d["continuous"])
        d["dynamic_y_axis"] = bool(d.get("dynamic_y_axis", 1))
        d["dashboard_animation"] = bool(d.get("dashboard_animation", 1))
        d["chart_stats"] = bool(d.get("chart_stats", 1))
        d["legend_metrics"] = json.loads(d["legend_metrics"]) if d.get("legend_metrics") else ["sum"]
        d["legend_style"] = d.get("legend_style") or "chips"
        d["legend_size"] = d.get("legend_size") or ""
        d["chart_type"] = d.get("chart_type") or "auto"
        d["decimals"] = d.get("decimals") or "auto"
        d["show_values"] = bool(d.get("show_values", 0))
        d["average_line"] = bool(d.get("average_line", 0))
        d["area_fill"] = bool(d.get("area_fill", 1))
        d["show_points"] = bool(d.get("show_points", 0))
        d["raw"] = bool(d.get("raw", 0))
        d["stacked"] = bool(d.get("stacked", 0))
        d["normalize"] = bool(d.get("normalize", 0))
        d["average_style"] = d.get("average_style") or "flat"
        d["horizontal"] = bool(d.get("horizontal", 0))
        d["donut_aggregation"] = d.get("donut_aggregation") or "sum"
        d["period_anchor"] = d.get("period_anchor") or None
        d["compare_settings"] = json.loads(d["compare_settings"]) if d.get("compare_settings") else {}
        d["heatmap_states"] = json.loads(d["heatmap_states"]) if d.get("heatmap_states") else {}
        d["series_colors"] = json.loads(d["series_colors"]) if d.get("series_colors") else {}
        d["stack_groups"] = json.loads(d["stack_groups"]) if d.get("stack_groups") else {}
        d["series_style"] = json.loads(d["series_style"]) if d.get("series_style") else {}
        d["thresholds"] = json.loads(d["thresholds"]) if d.get("thresholds") else {}
        # Beim Lesen bereinigt: ein kaputter Eintrag darf nicht die ganze Chart-Liste scheitern lassen.
        try:
            areas = json.loads(d.get("chart_areas") or "{}")
        except ValueError:
            areas = {}
        d["chart_areas"] = chart_areas_clean(areas, d["entity_ids"])
        d["entity_names"] = json.loads(d["entity_names"]) if d.get("entity_names") else {}
        d["hidden_entity_ids"] = (
            json.loads(d["hidden_entity_ids"]) if d.get("hidden_entity_ids") else []
        )
        d["is_favorite"] = bool(d["is_favorite"])
        return d

    def list_saved_charts(self) -> list[dict]:
        # Favoriten zuerst, sonst neueste zuerst — dieselbe Konvention wie
        # list_entities() (is_favorite DESC vor dem eigentlichen Sortierkriterium).
        with self._lock, self._conn:
            rows = self._conn.execute("SELECT * FROM saved_charts ORDER BY is_favorite DESC, created_at DESC").fetchall()
            return [self._row_to_saved_chart(row) for row in rows]

    def count_saved_charts(self) -> int:
        with self._lock, self._conn:
            return self._conn.execute("SELECT COUNT(*) FROM saved_charts").fetchone()[0]

    def list_unused_saved_charts(self) -> list[dict]:
        """Gespeicherte Charts, die auf KEINEM Dashboard angeheftet sind — für
        den Housekeeping-Bereich. dashboard_pins ist typübergreifend
        (item_type/item_id, siehe list_item_dashboards()), ein NOT IN über alle
        Pins genügt deshalb, statt je Dashboard einzeln zu prüfen."""
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT * FROM saved_charts WHERE id NOT IN "
                "(SELECT item_id FROM dashboard_pins WHERE item_type = 'chart') "
                "ORDER BY is_favorite DESC, created_at DESC"
            ).fetchall()
            return [self._row_to_saved_chart(row) for row in rows]

    def get_saved_chart(self, chart_id: int) -> dict | None:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT * FROM saved_charts WHERE id = ?", (chart_id,)).fetchone()
            return self._row_to_saved_chart(row) if row else None

    def set_chart_favorite(self, chart_id: int, favorite: bool) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE saved_charts SET is_favorite = ?, updated_at = ? WHERE id = ?",
                (int(favorite), time.time(), chart_id),
            )

    def delete_saved_chart(self, chart_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM saved_charts WHERE id = ?", (chart_id,))
            self._conn.execute("DELETE FROM dashboard_pins WHERE item_type = 'chart' AND item_id = ?", (chart_id,))

    # -- Dashboards (Konzept "Dashboards"-Menüpunkt: mehrere, unabhängige
    # Dashboards zusätzlich zur festen Übersichtsseite, id=1 ist das beim
    # Feature-Rollout migrierte Default-Dashboard "Übersicht", is_default
    # macht es umbenennbar, aber nicht löschbar). ------------------------------

    def list_dashboards(self) -> list[dict]:
        # Das Standard-Dashboard bleibt immer an erster Stelle, unabhängig von
        # Favoriten — danach Favoriten, sonst die bisherige manuelle Reihenfolge
        # (dieselbe Konvention wie list_saved_charts()/list_saved_tables()).
        # Wirkt sowohl auf /dashboards als auch auf das Topnav-Dropdown, da
        # beide dieselbe Methode nutzen (main.py _template_globals()).
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT * FROM dashboards ORDER BY is_default DESC, is_favorite DESC, position ASC, id ASC"
            ).fetchall()
            return [dict(row) for row in rows]

    def get_default_dashboard_id(self) -> int:
        """Liefert die id des aktuellen Standard-Dashboards — Fallback 1, falls
        (sollte praktisch nie vorkommen) keine Zeile is_default gesetzt hat."""
        with self._lock, self._conn:
            row = self._conn.execute("SELECT id FROM dashboards WHERE is_default = 1 LIMIT 1").fetchone()
            return row["id"] if row else 1

    def set_default_dashboard(self, dashboard_id: int) -> bool:
        """Verschiebt is_default auf ein anderes Dashboard — genau eine Zeile
        trägt es je zu jeder Zeit, deshalb erst das alte Standard-Dashboard
        zurücksetzen, dann das neue setzen, beides in derselben Transaktion."""
        with self._lock, self._conn:
            exists = self._conn.execute(
                "SELECT 1 FROM dashboards WHERE id = ?", (dashboard_id,)
            ).fetchone()
            if exists is None:
                return False
            self._conn.execute("UPDATE dashboards SET is_default = 0 WHERE is_default = 1")
            self._conn.execute("UPDATE dashboards SET is_default = 1 WHERE id = ?", (dashboard_id,))
            return True

    def get_dashboard(self, dashboard_id: int) -> dict | None:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT * FROM dashboards WHERE id = ?", (dashboard_id,)).fetchone()
            return dict(row) if row else None

    def create_dashboard(self, name: str) -> int:
        with self._lock, self._conn:
            self._ensure_valid_name_locked("dashboards", name)
            max_pos = self._conn.execute("SELECT MAX(position) FROM dashboards").fetchone()[0]
            cursor = self._conn.execute(
                "INSERT INTO dashboards (name, position, legend_align) VALUES (?, ?, 1)", (name, (max_pos or 0) + 1)
            )
            return cursor.lastrowid

    def rename_dashboard(self, dashboard_id: int, name: str) -> bool:
        with self._lock, self._conn:
            self._ensure_valid_name_locked("dashboards", name, exclude_id=dashboard_id)
            cursor = self._conn.execute(
                "UPDATE dashboards SET name = ? WHERE id = ?", (name, dashboard_id)
            )
            return cursor.rowcount > 0

    def set_dashboard_locked(self, dashboard_id: int, locked: bool) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboards SET locked = ? WHERE id = ?", (1 if locked else 0, dashboard_id)
            )
            return cursor.rowcount > 0

    def set_dashboard_favorite(self, dashboard_id: int, favorite: bool) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboards SET is_favorite = ? WHERE id = ?", (1 if favorite else 0, dashboard_id)
            )
            return cursor.rowcount > 0

    def set_dashboard_precise_mode(self, dashboard_id: int, precise: bool) -> bool:
        """Verdoppelt beim Einschalten die gespeicherte Größe jeder
        angehefteten Kachel (Gitter/Zeilenhöhe halbieren sich gleichzeitig,
        siehe .dashboard-grid.is-precise) — ohne das würden alle Kacheln beim
        Umschalten plötzlich nur noch halb so groß wirken. Beim Ausschalten
        umgekehrt auf die alte Obergrenze (Spaltenzahl des Dashboards, 3 oder 4; Zeilen 3) gekappt statt rechnerisch
        halbiert — eine im Präzisen Modus z. B. auf 5 gesetzte Kachel hat
        kein eindeutiges "halbes" Äquivalent im gröberen Gitter.

        Verdoppelt wird nur bei einem tatsächlichen Wechsel aus->an: ein
        wiederholter Aufruf mit precise=True, während der Modus schon an ist
        (z. B. Doppelklick/doppelter Request), darf die Kacheln nicht ein
        zweites Mal verdoppeln — sonst wachsen sie unbegrenzt (z. B. 4->8->16)
        und sprengen das auf 6 Spalten begrenzte Grid (.dashboard-grid.is-
        precise), was zu 0px-breiten Spalten und überlappenden Kacheln führt.
        MIN(..., 6) danach zusätzlich als Sicherheitsnetz, falls doch einmal
        ein Wert außer der Reihe zustande kommt."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT precise_mode, grid_columns FROM dashboards WHERE id = ?", (dashboard_id,)
            ).fetchone()
            if row is None:
                return False
            was_precise = bool(row["precise_mode"])
            self._conn.execute(
                "UPDATE dashboards SET precise_mode = ? WHERE id = ?", (1 if precise else 0, dashboard_id)
            )
            columns = int(row["grid_columns"])
            if precise and not was_precise:
                self._conn.execute(
                    "UPDATE dashboard_pins SET "
                    "grid_cols = MIN(grid_cols * 2, ?), grid_rows = MIN(grid_rows * 2, 6) "
                    "WHERE dashboard_id = ?", (columns * 2, dashboard_id),
                )
            elif not precise:
                self._conn.execute(
                    "UPDATE dashboard_pins SET grid_cols = MIN(grid_cols, ?), grid_rows = MIN(grid_rows, 3) "
                    "WHERE dashboard_id = ?", (columns, dashboard_id),
                )
            return True

    def set_dashboard_grid_columns(self, dashboard_id: int, columns: int) -> bool:
        """Kacheln pro Zeile (3 oder 4). Die gespeicherten Kachelgrößen bleiben unberührt: Bei 3 Spalten
        kappt die Anzeige eine zu breite Kachel nur, damit sie bei 4 wieder ihre Breite hat."""
        if columns not in (3, 4):
            raise ValueError(tr("Ungültige Spaltenzahl"))
        with self._lock, self._conn:
            cursor = self._conn.execute("UPDATE dashboards SET grid_columns = ? WHERE id = ?", (columns, dashboard_id))
            return cursor.rowcount > 0

    def set_dashboard_fill_gaps(self, dashboard_id: int, fill_gaps: bool) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboards SET fill_gaps = ? WHERE id = ?", (1 if fill_gaps else 0, dashboard_id)
            )
            return cursor.rowcount > 0

    def set_dashboard_legend_align(self, dashboard_id: int, legend_align: bool) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboards SET legend_align = ? WHERE id = ?", (1 if legend_align else 0, dashboard_id)
            )
            return cursor.rowcount > 0

    def set_dashboard_period_nav(self, dashboard_id: int, period_nav: bool) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboards SET period_nav = ? WHERE id = ?", (1 if period_nav else 0, dashboard_id)
            )
            return cursor.rowcount > 0

    def set_dashboard_links(self, dashboard_id: int, links: list[int | str]) -> bool:
        """Verknüpfte Dashboards in dieser Reihenfolge. Doppelte, das Dashboard selbst und inzwischen gelöschte
        entfallen still; unbekannte Schlüssel und mehr als MAX_LINKS lehnt sie ab."""
        if not all(is_target(link) for link in links):
            raise ValueError(tr("Ungültiges Dashboard"))
        with self._lock, self._conn:
            known = {row["id"] for row in self._conn.execute("SELECT id FROM dashboards")}
            chosen = [k for k in dict.fromkeys(links) if isinstance(k, str) or (k in known and k != dashboard_id)]
            if len(chosen) > MAX_LINKS:
                raise ValueError(tr("Höchstens {max} verknüpfte Dashboards", max=MAX_LINKS))
            cursor = self._conn.execute("UPDATE dashboards SET links = ? WHERE id = ?", (dump_links(chosen), dashboard_id))
            return cursor.rowcount > 0

    def duplicate_dashboard(self, dashboard_id: int) -> int | None:
        """Kopiert Name UND angeheftete Kacheln (dashboard_pins) auf ein neues
        Dashboard. Weder is_default noch locked noch is_favorite werden
        übernommen — die Kopie ist ein ganz normales, neues Dashboard, das
        genauso wenig automatisch gesperrt oder favorisiert startet wie ein
        frisch angelegtes."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT name, precise_mode, fill_gaps, legend_align, period_nav, grid_columns, links FROM dashboards WHERE id = ?",
                (dashboard_id,),
            ).fetchone()
            if row is None:
                return None
            max_pos = self._conn.execute("SELECT MAX(position) FROM dashboards").fetchone()[0]
            # Die Kachelgrößen unten sind im Präzisen Modus verdoppelt und reichen bis zur Spaltenzahl;
            # die Kopie braucht dieselben Modi, sonst stünden Spannen bis 6 in einem 3-Spalten-Raster.
            cursor = self._conn.execute(
                "INSERT INTO dashboards (name, position, precise_mode, fill_gaps, legend_align, period_nav, grid_columns, links) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (self._copy_name_locked("dashboards", row["name"]), (max_pos or 0) + 1,
                 row["precise_mode"], row["fill_gaps"], row["legend_align"], row["period_nav"], row["grid_columns"], row["links"]),
            )
            new_id = cursor.lastrowid
            pins = self._conn.execute(
                "SELECT item_type, item_id, item_entity_id, position, grid_cols, grid_rows, show_legend, "
                "show_sparkline, sparkline_resolution, decimals, title, show_age, stale_mode, show_period, "
                "range_key, continuous, primary_metric, stats_metrics, state_view "
                "FROM dashboard_pins WHERE dashboard_id = ? ORDER BY position ASC",
                (dashboard_id,),
            ).fetchall()
            self._conn.executemany(
                "INSERT INTO dashboard_pins "
                "(dashboard_id, item_type, item_id, item_entity_id, position, grid_cols, grid_rows, show_legend, "
                "show_sparkline, sparkline_resolution, decimals, title, show_age, stale_mode, show_period, "
                "range_key, continuous, primary_metric, stats_metrics, state_view) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        new_id, p["item_type"], p["item_id"], p["item_entity_id"], p["position"],
                        p["grid_cols"], p["grid_rows"], p["show_legend"], p["show_sparkline"],
                        p["sparkline_resolution"],
                        p["decimals"], p["title"], p["show_age"], p["stale_mode"], p["show_period"],
                        p["range_key"], p["continuous"], p["primary_metric"], p["stats_metrics"],
                        p["state_view"],
                    )
                    for p in pins
                ],
            )
            return new_id

    def delete_dashboard(self, dashboard_id: int) -> bool:
        """False bei unbekannter id ODER beim Default-Dashboard (is_default) —
        letzteres ist der feste Ankerpunkt für "/" und darf nicht verschwinden."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT is_default FROM dashboards WHERE id = ?", (dashboard_id,)
            ).fetchone()
            if row is None or row["is_default"]:
                return False
            self._conn.execute("DELETE FROM dashboards WHERE id = ?", (dashboard_id,))
            self._conn.execute("DELETE FROM dashboard_pins WHERE dashboard_id = ?", (dashboard_id,))
            for other in self._conn.execute("SELECT id, links FROM dashboards WHERE links != '[]'").fetchall():
                links = parse_links(other["links"])
                if dashboard_id in links:
                    links.remove(dashboard_id)
                    self._conn.execute("UPDATE dashboards SET links = ? WHERE id = ?", (dump_links(links), other["id"]))
            return True

    # -- Dashboard-Kacheln (Konzept "Offene Punkte", typübergreifend: Charts
    # UND Vergleichstabellen teilen sich dieselbe dashboard_pins-Tabelle und
    # damit denselben Kachel-Grenzwert, siehe DASHBOARD_TILE_LIMIT — jeweils
    # pro Dashboard gezählt). ---------------------------------------------

    DASHBOARD_TILE_LIMIT = 30

    def list_dashboard_pins(self, dashboard_id: int) -> list[dict]:
        """Angeheftete Kacheln eines Dashboards in Reihenfolge — item_type ist
        'chart' oder 'table', der Aufrufer (main.py _dashboard_tiles_context())
        löst jeden Eintrag dann gegen die passende Tabelle auf. Liefert auch
        verwaiste Einträge zurück (sollte durch die Bereinigung in
        delete_saved_chart()/delete_saved_table() praktisch nie vorkommen) —
        das Herausfiltern macht main.py, da nur dort bekannt ist, wie ein
        Chart von einer Tabelle unterschieden und geladen wird."""
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT * FROM dashboard_pins WHERE dashboard_id = ? ORDER BY position ASC", (dashboard_id,)
            ).fetchall()
            return [dict(row) for row in rows]

    def count_dashboard_pins(self, dashboard_id: int | None = None) -> int:
        """Ohne dashboard_id: Gesamtzahl über alle Dashboards (Statistik-Seite).
        Mit dashboard_id: Belegung des Kachel-Limits eines einzelnen Dashboards.
        Sektions-Trenner (item_type='section') zählen bewusst nicht mit — sie
        rendern weder Chart noch Tabelle noch Live-Fetch, tragen also nichts zu
        der Rendering-Last bei, die DASHBOARD_TILE_LIMIT eigentlich begrenzt."""
        with self._lock, self._conn:
            if dashboard_id is None:
                return self._conn.execute(
                    "SELECT COUNT(*) FROM dashboard_pins WHERE item_type != 'section'"
                ).fetchone()[0]
            return self._conn.execute(
                "SELECT COUNT(*) FROM dashboard_pins WHERE dashboard_id = ? AND item_type != 'section'",
                (dashboard_id,),
            ).fetchone()[0]

    def is_pinned(self, dashboard_id: int, item_type: str, item_id: int) -> bool:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT 1 FROM dashboard_pins WHERE dashboard_id = ? AND item_type = ? AND item_id = ?",
                (dashboard_id, item_type, item_id),
            ).fetchone()
            return row is not None

    def list_item_dashboards(self, item_type: str, item_id: int) -> list[dict]:
        """Dashboards, auf denen ein gespeichertes Chart/eine Tabelle liegt.

        Das Standard-Dashboard steht wie in allen Dashboard-Auswahlen zuerst;
        die übrigen Namen folgen alphabetisch. Eine gemeinsame JOIN-Abfrage
        vermeidet getrennte Pin- und Dashboard-Lookups in den Editor-Routen.
        """
        if item_type not in {"chart", "table"}:
            raise ValueError(tr("Ungültiger Dashboard-Kacheltyp"))
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT d.id, d.name, d.is_default "
                "FROM dashboard_pins p JOIN dashboards d ON d.id = p.dashboard_id "
                "WHERE p.item_type = ? AND p.item_id = ? "
                "ORDER BY d.is_default DESC, d.name COLLATE NOCASE ASC, d.id ASC",
                (item_type, item_id),
            ).fetchall()
            return [dict(row) for row in rows]

    def pin_item_to_dashboard(self, dashboard_id: int, item_type: str, item_id: int) -> bool:
        """Heftet ein Chart oder eine Vergleichstabelle als neue letzte Kachel
        eines Dashboards an — False, wenn das Limit von DASHBOARD_TILE_LIMIT
        gleichzeitigen Kacheln (Konzept "Offene Punkte": Performance, viele
        ECharts-Instanzen/Tabellen auf einer Seite) für DIESES Dashboard schon
        erreicht ist, dann bleibt alles unverändert. Sektions-Trenner zählen
        nicht mit, siehe count_dashboard_pins(). UNIQUE(dashboard_id, item_type,
        item_id) verhindert nebenbei ein doppeltes Anheften auf demselben
        Dashboard — dasselbe Objekt auf einem ANDEREN Dashboard ist dagegen
        erlaubt."""
        with self._lock, self._conn:
            count = self._conn.execute(
                "SELECT COUNT(*) FROM dashboard_pins WHERE dashboard_id = ? AND item_type != 'section'",
                (dashboard_id,),
            ).fetchone()[0]
            if count >= self.DASHBOARD_TILE_LIMIT:
                return False
            if self._conn.execute(
                "SELECT 1 FROM dashboard_pins WHERE dashboard_id = ? AND item_type = ? AND item_id = ?",
                (dashboard_id, item_type, item_id),
            ).fetchone():
                return True  # schon angeheftet — kein Fehler, einfach nichts weiter tun
            max_pos = self._conn.execute(
                "SELECT MAX(position) FROM dashboard_pins WHERE dashboard_id = ?", (dashboard_id,)
            ).fetchone()[0]
            self._conn.execute(
                "INSERT INTO dashboard_pins (dashboard_id, item_type, item_id, position) VALUES (?, ?, ?, ?)",
                (dashboard_id, item_type, item_id, (max_pos or 0) + 1),
            )
            return True

    def set_dashboard_pin_size(
        self, dashboard_id: int, item_type: str, item_id: int, grid_cols: int, grid_rows: int,
        max_cols: int = 3, max_rows: int = 3,
    ) -> bool:
        """Speichert die Rastergröße einer angehefteten Dashboard-Kachel.

        Die Validierung lebt zusätzlich zur API auch hier, damit kein anderer
        Aufrufer ungültige CSS-Grid-Spannen persistieren kann. Die Grenzen
        richten sich nach dem Dashboard (dashboard_grid.size_limits(): Spalten
        3 oder 4, Zeilen 3, im Präzisen Modus je das Doppelte) — der Picker in
        _dashboard_tile_menu.html geht entsprechend weit. False bedeutet: Die
        angegebene Kachel ist nicht (mehr) angeheftet.
        """
        if item_type not in {"chart", "table"}:
            raise ValueError(tr("Ungültiger Dashboard-Kacheltyp"))
        if not 1 <= int(grid_cols) <= max_cols or not 1 <= int(grid_rows) <= max_rows:
            raise ValueError(tr("Dashboard-Kachelgröße muss zwischen 1 und {max_size} liegen", max_size=max(max_cols, max_rows)))
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET grid_cols = ?, grid_rows = ? "
                "WHERE dashboard_id = ? AND item_type = ? AND item_id = ?",
                (int(grid_cols), int(grid_rows), dashboard_id, item_type, item_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_pin_legend(
        self, dashboard_id: int, item_type: str, item_id: int, show_legend: bool
    ) -> bool:
        """Speichert, ob eine angeheftete Dashboard-Kachel ihre Chart-Legende
        zeigt (nur bei Charts sinnvoll — Vergleichstabellen haben keine
        Legende, siehe Aufrufer). Nur ab 2×2 Kachelgröße überhaupt sichtbar
        (dashboard-tiles.js prüft das zusätzlich zur Laufzeit anhand der
        aktuellen Größe), der gespeicherte Wert bleibt aber auch beim
        Verkleinern unter 2×2 erhalten, damit er beim erneuten Vergrößern
        nicht verloren geht.
        """
        if item_type != "chart":
            raise ValueError(tr("Legende ist nur für Charts verfügbar"))
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET show_legend = ? "
                "WHERE dashboard_id = ? AND item_type = ? AND item_id = ?",
                (int(show_legend), dashboard_id, item_type, item_id),
            )
            return cursor.rowcount > 0

    def unpin_item_from_dashboard(self, dashboard_id: int, item_type: str, item_id: int) -> None:
        # Absichtlich keine Neu-Nummerierung der verbleibenden Kacheln — die
        # Reihenfolge über position bleibt stabil, eine Lücke stört dabei
        # nicht (list_dashboard_pins() sortiert nur nach dem Wert, nicht nach
        # Lückenlosigkeit).
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM dashboard_pins WHERE dashboard_id = ? AND item_type = ? AND item_id = ?",
                (dashboard_id, item_type, item_id),
            )

    # -- Sektionen (item_type='section') — benannte Trenner zur Gliederung
    # gepinnter Kacheln, selbst ein weiterer Eintrag in derselben Reihenfolge
    # wie Charts/Tabellen/Werte-Kacheln, kein eigenes Datenmodell. Eine Kachel
    # "gehört" zu dem Trenner, der ihr in list_dashboard_pins() (sortiert nach
    # position) zuletzt vorausgeht — main.py leitet die Gruppierung beim
    # Rendern rein aus dieser Reihenfolge ab, hier wird nichts dergleichen
    # gespeichert. item_id trägt hier die eigene Zeilen-id (zweistufig
    # eingesetzt, siehe add_dashboard_section()) statt wie bei Charts/Tabellen
    # auf ein anderes Objekt zu verweisen — nötig, damit
    # UNIQUE(dashboard_id, item_type, item_id, item_entity_id) mehrere
    # Sektionen desselben Dashboards zulässt (item_entity_id bleibt NULL,
    # gleichnamige Sektionen sind erlaubt). -------------------------------

    def add_dashboard_section(self, dashboard_id: int, name: str) -> int | None:
        """Fügt einen Sektions-Trenner als neue letzte Zeile an. None bei
        leerem Namen (Aufrufer validiert zusätzlich, das hier ist die letzte
        Absicherung)."""
        name = name.strip()[:MAX_CUSTOM_NAME_LENGTH]
        if not name:
            return None
        with self._lock, self._conn:
            max_pos = self._conn.execute(
                "SELECT MAX(position) FROM dashboard_pins WHERE dashboard_id = ?", (dashboard_id,)
            ).fetchone()[0]
            cursor = self._conn.execute(
                "INSERT INTO dashboard_pins (dashboard_id, item_type, item_id, position, title) "
                "VALUES (?, 'section', 0, ?, ?)",
                (dashboard_id, (max_pos or 0) + 1, name),
            )
            new_id = cursor.lastrowid
            # item_id=0 war nur ein Platzhalter für den INSERT (item_id steht
            # erst danach fest) — auf die eigene id nachgezogen, siehe
            # Erklärung oben. Eine zweite Sektion böte sonst mit demselben
            # item_id=0/item_entity_id=NULL ein Duplikat der UNIQUE-Tupel.
            self._conn.execute("UPDATE dashboard_pins SET item_id = ? WHERE id = ?", (new_id, new_id))
            return new_id

    def rename_dashboard_section(self, dashboard_id: int, section_id: int, name: str) -> bool:
        name = name.strip()[:MAX_CUSTOM_NAME_LENGTH]
        if not name:
            return False
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET title = ? WHERE id = ? AND dashboard_id = ? AND item_type = 'section'",
                (name, section_id, dashboard_id),
            )
            return cursor.rowcount > 0

    def remove_dashboard_section(self, dashboard_id: int, section_id: int) -> bool:
        """Löst die Sektion auf: nur der Trenner verschwindet, die Kacheln
        bleiben unangetastet an ihrer position stehen und rutschen dadurch von
        selbst in die vorausgehende Sektion (oder werden "ohne Sektion", falls
        es die erste war) — siehe Kommentar oben, keine Nachbearbeitung nötig."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "DELETE FROM dashboard_pins WHERE id = ? AND dashboard_id = ? AND item_type = 'section'",
                (section_id, dashboard_id),
            )
            return cursor.rowcount > 0

    # -- Werte-Kacheln (item_type='entity') — eine Entität direkt angeheftet,
    # ohne zuerst ein Chart/eine Tabelle anzulegen (Konzept-Erweiterung).
    # Eigene Methoden statt die obigen chart/table-Funktionen um item_entity_id
    # zu erweitern: deren item_id-basierte Signatur bleibt dadurch unverändert
    # für alle bestehenden Aufrufer (charts_pin/tables_pin/dashboard_size/…). --

    def pin_entity_to_dashboard(self, dashboard_id: int, entity_id: str) -> int | None:
        """Wie pin_item_to_dashboard(), nur über entity_id statt einer
        Integer-item_id. item_id trägt bei Entitäts-Pins keine vom Nutzer
        gewählte Identität (anders als bei Chart/Tabelle), bekommt aber nach
        dem Einfügen die eigene id der Zeile — das macht jeden Pin einzeln
        identifizierbar, auch mehrere derselben Entität auf einem Dashboard
        (Nutzer-Wunsch: dieselbe Entität mit unterschiedlichem Hauptwert/
        Zeitraum mehrfach zeigen können — anders als früher ist ein erneutes
        Anheften deshalb kein No-op mehr, sondern legt bewusst eine weitere,
        unabhängig konfigurierbare Kachel an). Gibt die neue Pin-ID zurück,
        oder None, wenn DASHBOARD_TILE_LIMIT erreicht ist."""
        with self._lock, self._conn:
            count = self._conn.execute(
                "SELECT COUNT(*) FROM dashboard_pins WHERE dashboard_id = ? AND item_type != 'section'",
                (dashboard_id,),
            ).fetchone()[0]
            if count >= self.DASHBOARD_TILE_LIMIT:
                return None
            max_pos = self._conn.execute(
                "SELECT MAX(position) FROM dashboard_pins WHERE dashboard_id = ?", (dashboard_id,)
            ).fetchone()[0]
            # Zähler starten mit der Summe als Hauptwert, alles andere mit
            # dem aktuellen Wert (Spalten-Default 'last'). Der Zählerstand
            # eines PV-Ertrags ("30.550 kWh seit Inbetriebnahme") ist die
            # einzige Zahl auf so einer Kachel, die man praktisch nie sucht —
            # gefragt ist der Zuwachs im Zeitraum, und genau den liefert die
            # Summe der Bucket-Deltas. Umstellbar bleibt es im Kachelmenü;
            # bestehende Kacheln fasst das hier nicht an.
            zaehler = self._conn.execute(
                "SELECT 1 FROM entities WHERE entity_id = ? AND aggregation_type = 'counter'",
                (entity_id,),
            ).fetchone() is not None
            cursor = self._conn.execute(
                "INSERT INTO dashboard_pins "
                "(dashboard_id, item_type, item_id, item_entity_id, position, show_sparkline, primary_metric) "
                "VALUES (?, 'entity', 0, ?, ?, 1, ?)",
                (dashboard_id, entity_id, (max_pos or 0) + 1, "sum" if zaehler else "last"),
            )
            pin_id = cursor.lastrowid
            self._conn.execute("UPDATE dashboard_pins SET item_id = ? WHERE id = ?", (pin_id, pin_id))
            return pin_id

    def pin_cleanup_to_dashboard(self, dashboard_id: int) -> int | None:
        """Heftet die Kachel „Bereinigung“ an (cleanup_tile.py) — höchstens eine je Dashboard. Gibt die
        Pin-ID zurück (Größe 2×2: drei Zeilen passen in 2×1 nicht), bei einer schon vorhandenen deren ID, oder None, wenn DASHBOARD_TILE_LIMIT erreicht
        ist. Wie bei Werte-Kacheln trägt item_id die eigene Zeilen-ID, damit Umsortieren sie findet."""
        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT item_id FROM dashboard_pins WHERE dashboard_id = ? AND item_type = 'cleanup'", (dashboard_id,)
            ).fetchone()
            if existing:
                return existing["item_id"]
            count = self._conn.execute(
                "SELECT COUNT(*) FROM dashboard_pins WHERE dashboard_id = ? AND item_type != 'section'", (dashboard_id,)
            ).fetchone()[0]
            if count >= self.DASHBOARD_TILE_LIMIT:
                return None
            max_pos = self._conn.execute(
                "SELECT MAX(position) FROM dashboard_pins WHERE dashboard_id = ?", (dashboard_id,)
            ).fetchone()[0]
            cursor = self._conn.execute(
                "INSERT INTO dashboard_pins (dashboard_id, item_type, item_id, position, grid_cols, grid_rows) "
                "VALUES (?, 'cleanup', 0, ?, 2, 2)",
                (dashboard_id, (max_pos or 0) + 1),
            )
            self._conn.execute("UPDATE dashboard_pins SET item_id = ? WHERE id = ?", (cursor.lastrowid, cursor.lastrowid))
            return cursor.lastrowid

    def count_marked_values(self) -> int:
        """Alle zur Löschung markierten, noch nicht endgültig entfernten Werte (über alle Entitäten)."""
        return self._read_conn().execute("SELECT COUNT(*) FROM deleted_points").fetchone()[0]

    def unpin_entity_from_dashboard(self, dashboard_id: int, pin_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM dashboard_pins WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (dashboard_id, pin_id),
            )

    # Alle Einstellungen, die an einer Werte-Kachel hängen — dieselbe Liste wie in duplicate_dashboard().
    _PIN_SETTING_COLUMNS = (
        "grid_cols", "grid_rows", "show_legend", "show_sparkline", "sparkline_resolution", "decimals", "title",
        "show_age", "stale_mode", "show_period", "range_key", "continuous", "primary_metric", "stats_metrics",
        "state_view",
    )

    def transfer_entity_pin(
        self, dashboard_id: int, pin_id: int, target_dashboard_id: int, section_id: int | None, move: bool
    ) -> int:
        """Kopiert (move=False) oder verschiebt (move=True) eine Werte-Kachel mit all ihren Einstellungen an
        das Ende einer Sektion des Ziel-Dashboards (section_id None = „ohne Sektion“, also vor der ersten
        Sektion). Gibt die ID der neuen Kachel zurück.

        Verschoben wird als „neue Zeile einfügen, alte löschen“ und nicht per UPDATE der dashboard_id: in einem
        Dashboard, das duplicate_dashboard() erzeugt hat, trägt item_id noch die Zeilen-ID des Originals, und ein
        UPDATE liefe in UNIQUE(dashboard_id, item_type, item_id, item_entity_id).

        Die Größe wird beim Wechsel zwischen normalem und Präzisem Modus umgerechnet (verdoppelt bzw. halbiert,
        aufgerundet) und auf das Maximum des Ziels gekappt. Ausnahmen: LookupError (Quelle/Ziel/Sektion
        unbekannt), PermissionError (Ziel oder, beim Verschieben, Quelle fixiert), OverflowError (Ziel voll)."""
        columns = ", ".join(self._PIN_SETTING_COLUMNS)
        with self._lock, self._conn:
            src = self._conn.execute(
                f"SELECT item_entity_id, {columns} FROM dashboard_pins "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (dashboard_id, pin_id),
            ).fetchone()
            source_dash = self._conn.execute("SELECT * FROM dashboards WHERE id = ?", (dashboard_id,)).fetchone()
            target_dash = self._conn.execute("SELECT * FROM dashboards WHERE id = ?", (target_dashboard_id,)).fetchone()
            if src is None or source_dash is None:
                raise LookupError("tile not found")
            if target_dash is None:
                raise LookupError("target not found")
            if target_dash["locked"] or (move and source_dash["locked"]):
                raise PermissionError("dashboard locked")
            same_place = move and dashboard_id == target_dashboard_id
            count = self._conn.execute(
                "SELECT COUNT(*) FROM dashboard_pins WHERE dashboard_id = ? AND item_type != 'section'",
                (target_dashboard_id,),
            ).fetchone()[0]
            if count >= self.DASHBOARD_TILE_LIMIT and not same_place:
                raise OverflowError("dashboard full")

            # Einfügeposition: direkt vor dem nächsten Trenner nach der Ziel-Sektion, sonst ans Ende.
            if section_id is None:
                start = -1
            else:
                section = self._conn.execute(
                    "SELECT position FROM dashboard_pins WHERE id = ? AND dashboard_id = ? AND item_type = 'section'",
                    (section_id, target_dashboard_id),
                ).fetchone()
                if section is None:
                    raise LookupError("target not found")
                start = section["position"]
            nxt = self._conn.execute(
                "SELECT MIN(position) FROM dashboard_pins WHERE dashboard_id = ? AND item_type = 'section' AND position > ?",
                (target_dashboard_id, start),
            ).fetchone()[0]
            if nxt is None:
                nxt = (self._conn.execute(
                    "SELECT MAX(position) FROM dashboard_pins WHERE dashboard_id = ?", (target_dashboard_id,)
                ).fetchone()[0] or 0) + 1
            else:
                self._conn.execute(
                    "UPDATE dashboard_pins SET position = position + 1 WHERE dashboard_id = ? AND position >= ?",
                    (target_dashboard_id, nxt),
                )

            values = {name: src[name] for name in self._PIN_SETTING_COLUMNS}
            if bool(source_dash["precise_mode"]) != bool(target_dash["precise_mode"]):
                for key in ("grid_cols", "grid_rows"):
                    if values[key] is not None:
                        values[key] = values[key] * 2 if target_dash["precise_mode"] else -(-values[key] // 2)
            if values["grid_cols"] is not None:
                precise = 2 if target_dash["precise_mode"] else 1
                values["grid_cols"] = min(values["grid_cols"], int(target_dash["grid_columns"]) * precise)
                values["grid_rows"] = min(values["grid_rows"], 3 * precise)

            cursor = self._conn.execute(
                f"INSERT INTO dashboard_pins (dashboard_id, item_type, item_id, item_entity_id, position, {columns}) "
                f"VALUES (?, 'entity', 0, ?, ?, {', '.join('?' for _ in values)})",
                (target_dashboard_id, src["item_entity_id"], nxt, *values.values()),
            )
            new_id = cursor.lastrowid
            self._conn.execute("UPDATE dashboard_pins SET item_id = ? WHERE id = ?", (new_id, new_id))
            if move:
                self._conn.execute(
                    "DELETE FROM dashboard_pins WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                    (dashboard_id, pin_id),
                )
            return new_id

    def list_entity_pin_dashboards(self, entity_id: str) -> list[dict]:
        """Dashboards, auf denen eine Werte-Kachel dieser Entität liegt — wie
        list_item_dashboards() für Chart/Tabelle, aber über item_entity_id
        (siehe pin_entity_to_dashboard()). Von entity_migration.py genutzt, um
        beim Verschieben jede gefundene Kachel auf die Ziel-Entität
        umzuhängen — pin_id (item_id) ist dabei die konkrete Kachel, gegen
        die set_dashboard_entity_pin_entity() aufgerufen wird. Absichtlich
        ohne DISTINCT/GROUP BY: sind mehrere Kacheln derselben Entität auf
        einem Dashboard angeheftet, liefert das eine Zeile je Kachel, nicht
        je Dashboard — jede muss einzeln umgehängt werden."""
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT d.id, d.name, d.is_default, p.item_id AS pin_id "
                "FROM dashboard_pins p JOIN dashboards d ON d.id = p.dashboard_id "
                "WHERE p.item_type = 'entity' AND p.item_entity_id = ? "
                "ORDER BY d.is_default DESC, d.name COLLATE NOCASE ASC, d.id ASC",
                (entity_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def set_dashboard_entity_pin_size(
        self, dashboard_id: int, pin_id: int, grid_cols: int, grid_rows: int, max_cols: int = 6, max_rows: int = 6
    ) -> bool:
        if not 1 <= int(grid_cols) <= max_cols or not 1 <= int(grid_rows) <= max_rows:
            raise ValueError(tr("Dashboard-Kachelgröße muss zwischen 1 und {max_size} liegen", max_size=max(max_cols, max_rows)))
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET grid_cols = ?, grid_rows = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (int(grid_cols), int(grid_rows), dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_cleanup_size(self, dashboard_id: int, pin_id: int, grid_cols: int, grid_rows: int) -> bool:
        """Größe der Kachel „Bereinigung“ (cleanup_tile.py): 2×2 mit den drei Zeilen oder 1×1 mit der Summe."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET grid_cols = ?, grid_rows = ? "
                "WHERE dashboard_id = ? AND item_type = 'cleanup' AND item_id = ?",
                (int(grid_cols), int(grid_rows), dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_entity_pin_sparkline(
        self, dashboard_id: int, pin_id: int, show_sparkline: bool
    ) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET show_sparkline = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (int(show_sparkline), dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_entity_pin_sparkline_resolution(
        self, dashboard_id: int, pin_id: int, resolution: str
    ) -> bool:
        if resolution not in ("raw", "5min", "15min", "30min", "1h"):
            raise ValueError(tr("Ungültige Sparkline-Auflösung"))
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET sparkline_resolution = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (resolution, dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_entity_pin_entity(
        self, dashboard_id: int, pin_id: int, new_entity_id: str
    ) -> bool:
        """Wechselt die Entität einer Werte-Kachel, ohne Position und
        Darstellungsoptionen der Kachel zu verlieren. Die Zielentität darf
        auf dem Dashboard bereits (auch mehrfach) angeheftet sein — das ist
        seit dem Mehrfach-Anheften-Feature kein Fehlerfall mehr, sondern der
        Zweck: eine weitere, unabhängig konfigurierte Kachel derselben
        Entität."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET item_entity_id = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (new_entity_id, dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_entity_pin_show_age(self, dashboard_id: int, pin_id: int, show_age: bool) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET show_age = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (int(show_age), dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def record_state_rejection(self, entity_id: str, reason: str, ts: float) -> None:
        """Merkt, dass ein Wert einer Zustands-Entität verworfen wurde —
        reason ist STATE_REJECTION_TYPE_MISMATCH oder STATE_REJECTION_LIMIT.
        Grundlage der Repair-Hinweise (notices.state_rejection_notices()).
        Der Aufrufer drosselt (IngestionService), hier wird jedes Mal
        geschrieben."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = ?", (SETTING_STATE_REJECTIONS,)
            ).fetchone()
            try:
                entries = json.loads(row["value"]) if row else {}
            except (TypeError, ValueError):
                entries = {}
            key = f"{reason}:{entity_id}"
            entry = entries.get(key) or {"entity_id": entity_id, "reason": reason, "first": ts}
            entry["last"] = ts
            entries[key] = entry
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (SETTING_STATE_REJECTIONS, json.dumps(entries)),
            )

    def state_rejections(self, since: float) -> list[dict]:
        """Verworfene Zustandswerte, deren letztes Vorkommen nach ``since``
        liegt, nur für noch vorhandene Entitäten — ältere fallen von selbst
        heraus, sobald die Entität wieder passt."""
        try:
            entries = json.loads(self.get_setting(SETTING_STATE_REJECTIONS, "{}") or "{}")
        except (TypeError, ValueError):
            return []
        return [
            entry for entry in entries.values()
            if isinstance(entry, dict) and (entry.get("last") or 0) >= since
            and self.get_entity(entry.get("entity_id", "")) is not None
        ]

    def set_dashboard_entity_pin_state_view(self, dashboard_id: int, pin_id: int, state_view: str) -> bool:
        if state_view not in STATE_TILE_VIEWS:
            raise ValueError(tr("Ungültige Darstellung"))
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET state_view = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (state_view, dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_entity_pin_stale_mode(self, dashboard_id: int, pin_id: int, stale_mode: str) -> bool:
        if stale_mode not in STALE_MODES:
            raise ValueError(tr("Ungültige Veraltet-Stufe"))
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET stale_mode = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (stale_mode, dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_entity_pin_show_period(self, dashboard_id: int, pin_id: int, show_period: bool) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET show_period = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (int(show_period), dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_entity_pin_decimals(self, dashboard_id: int, pin_id: int, decimals: str) -> bool:
        if decimals not in ("auto", "0", "1", "2", "3", "4"):
            raise ValueError(tr("Ungültige Nachkommastellen"))
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET decimals = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (decimals, dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_entity_pin_metrics(
        self,
        dashboard_id: int,
        pin_id: int,
        *,
        range_key: str | None = None,
        continuous: bool | None = None,
        primary_metric: str | None = None,
        stats_metrics: list[str] | None = None,
    ) -> bool:
        """Zeitraum und Kennzahlen einer Werte-Kachel — anders als die übrigen
        Kachel-Einstellungen bewusst ein gemeinsamer Setter statt vier
        einzelner: die vier Werte hängen voneinander ab (der als Hauptwert
        gewählte Eintrag fällt aus der Kennzahlen-Zeile heraus, und ein
        Zeitraum-Wechsel kann eine unpassende Kennzahl mitnehmen), und vier
        getrennte Aufrufe würden dafür zwei Schreibrunden brauchen. None
        bedeutet je Feld "unverändert lassen".

        stats_metrics wird auf die gültigen Kennzahlen gefiltert, dedupliziert
        und in eine feste Reihenfolge gebracht — die Anzeige liest die Liste
        unbesehen, die Reihenfolge auf der Kachel soll aber nicht davon
        abhängen, in welcher Reihenfolge der Nutzer die Knöpfe gedrückt hat."""
        fields: list[str] = []
        values: list[object] = []
        if range_key is not None:
            if range_key not in DASHBOARD_TILE_RANGES:
                raise ValueError(tr("Ungültiger Zeitraum"))
            fields.append("range_key = ?")
            values.append(range_key)
        if continuous is not None:
            fields.append("continuous = ?")
            values.append(int(continuous))
        if primary_metric is not None:
            if primary_metric not in DASHBOARD_TILE_PRIMARY_METRICS:
                raise ValueError(tr("Ungültiger Hauptwert"))
            fields.append("primary_metric = ?")
            values.append(primary_metric)
        if stats_metrics is not None:
            unknown = set(stats_metrics) - set(DASHBOARD_TILE_STATS_METRICS)
            if unknown:
                raise ValueError(tr("Ungültige Kennzahl"))
            ordered = [m for m in DASHBOARD_TILE_STATS_METRICS if m in stats_metrics]
            fields.append("stats_metrics = ?")
            values.append(",".join(ordered))
        if not fields:
            return False
        with self._lock, self._conn:
            cursor = self._conn.execute(
                f"UPDATE dashboard_pins SET {', '.join(fields)} "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (*values, dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def set_dashboard_entity_pin_title(self, dashboard_id: int, pin_id: int, title: str | None) -> bool:
        """title=None/leer setzt auf "übernehmen" zurück (entity-eigener
        friendly_name statt eines eigenen Kachel-Titels, siehe
        _dashboard_tiles_context() in main.py)."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE dashboard_pins SET title = ? "
                "WHERE dashboard_id = ? AND item_type = 'entity' AND item_id = ?",
                (title or None, dashboard_id, pin_id),
            )
            return cursor.rowcount > 0

    def reorder_dashboard_pins(self, dashboard_id: int, pins: list[tuple[str, int, str | None]]) -> None:
        """Setzt position neu, komplett durchnummeriert nach der übergebenen
        Reihenfolge (Drag&Drop auf einer Dashboard-Seite, funktioniert über
        Charts, Tabellen UND Werte-Kacheln hinweg gemischt). pins ist eine
        Liste aus (item_type, item_id, item_entity_id) — item_entity_id ist
        bei Werte-Kacheln nötig, da deren item_id für alle den Platzhalter 0
        trägt und sie sonst nicht voneinander unterscheidbar wären ("IS" statt
        "=" für den NULL-sicheren Vergleich bei Chart-/Tabellen-Pins). Der
        UPDATE trifft nur tatsächlich vorhandene Pins DIESES Dashboards, ein
        veralteter/manipulierter Eintrag fügt nie einen neuen hinzu (das
        bleibt pin_item_to_dashboard()/pin_entity_to_dashboard() vorbehalten)."""
        with self._lock, self._conn:
            self._conn.executemany(
                "UPDATE dashboard_pins SET position = ? "
                "WHERE dashboard_id = ? AND item_type = ? AND item_id = ? AND item_entity_id IS ?",
                [
                    (position, dashboard_id, item_type, item_id, item_entity_id)
                    for position, (item_type, item_id, item_entity_id) in enumerate(pins, start=1)
                ],
            )

    # -- Vergleichstabellen (Konzept "Offene Punkte") --------------------------

    def _write_table_columns(self, table_id: int, columns: list[dict]) -> None:
        # Kein eigenes with self._lock hier — wird ausschließlich aus
        # create_saved_table()/update_saved_table() heraus aufgerufen, die
        # den Lock bereits halten (threading.Lock ist nicht reentrant, ein
        # zweites with self._lock hier würde deadlocken).
        self._conn.executemany(
            "INSERT INTO table_columns "
            "(table_id, position, label, range_key, offset, year_over_year, decimals, hidden, group_label, heatmap, width, in_sum) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    table_id, i, c["label"], c["range_key"], c["offset"], int(c["year_over_year"]),
                    c.get("decimals", "auto"), int(c.get("hidden", False)), c.get("group_label", ""),
                    int(c.get("heatmap", False)), c.get("width"), int(c.get("in_sum", True)),
                )
                for i, c in enumerate(columns)
            ],
        )

    def _write_table_rows(self, table_id: int, rows: list[dict]) -> None:
        self._conn.executemany(
            "INSERT INTO table_rows "
            "(table_id, position, label, row_type, entity_ids, formula, formula_unit, bold, aggregation, hidden, "
            "show_label, accent, percent_of_total, hide_if_empty, hide_line, sum_mode, display_format) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    table_id, i, r["label"], r["row_type"], json.dumps(r["entity_ids"]),
                    r["formula"], r.get("formula_unit", ""), int(r["bold"]), r.get("aggregation", "auto"),
                    int(r.get("hidden", False)), int(r.get("show_label", False)), int(r.get("accent", False)),
                    int(r.get("percent_of_total", False)),
                    int(r.get("hide_if_empty", False)), int(r.get("hide_line", False)), r.get("sum_mode", "auto"),
                    r.get("display_format", "auto"),
                )
                for i, r in enumerate(rows)
            ],
        )

    def create_saved_table(
        self, name: str, columns: list[dict], rows: list[dict], style: dict | None = None,
        period_year: int | None = None,
    ) -> int:
        now = time.time()
        with self._lock, self._conn:
            self._ensure_valid_name_locked("saved_tables", name)
            cur = self._conn.execute(
                "INSERT INTO saved_tables (name, style_json, period_year, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (name, json.dumps(style or {}), period_year, now, now),
            )
            table_id = cur.lastrowid
            self._write_table_columns(table_id, columns)
            self._write_table_rows(table_id, rows)
            return table_id

    def update_saved_table(
        self, table_id: int, name: str, columns: list[dict], rows: list[dict], style: dict | None = None,
        period_year: int | None = None,
    ) -> None:
        # Spalten/Zeilen komplett ersetzen statt einzeln zu diffen — dieselbe
        # Konvention wie update_saved_chart() (eine gespeicherte Tabelle ist
        # eine Abfrage-Definition, jedes Speichern schreibt den kompletten,
        # aktuellen Bearbeitungsstand fest).
        with self._lock, self._conn:
            self._ensure_valid_name_locked("saved_tables", name, exclude_id=table_id)
            self._conn.execute(
                "UPDATE saved_tables SET name = ?, style_json = ?, period_year = ?, updated_at = ? WHERE id = ?",
                (name, json.dumps(style or {}), period_year, time.time(), table_id),
            )
            self._conn.execute("DELETE FROM table_columns WHERE table_id = ?", (table_id,))
            self._conn.execute("DELETE FROM table_rows WHERE table_id = ?", (table_id,))
            self._write_table_columns(table_id, columns)
            self._write_table_rows(table_id, rows)

    def list_saved_tables(self) -> list[dict]:
        with self._lock, self._conn:
            rows = self._conn.execute(
                """SELECT t.*,
                          (SELECT COUNT(*) FROM table_columns c WHERE c.table_id = t.id) AS column_count,
                          (SELECT COUNT(*) FROM table_rows r WHERE r.table_id = t.id) AS row_count
                   FROM saved_tables t ORDER BY t.is_favorite DESC, t.created_at DESC"""
            ).fetchall()
            return [dict(row) for row in rows]

    def count_saved_tables(self) -> int:
        with self._lock, self._conn:
            return self._conn.execute("SELECT COUNT(*) FROM saved_tables").fetchone()[0]

    def list_unused_saved_tables(self) -> list[dict]:
        """Analogon zu list_unused_saved_charts() für Vergleichstabellen."""
        with self._lock, self._conn:
            rows = self._conn.execute(
                """SELECT t.*,
                          (SELECT COUNT(*) FROM table_columns c WHERE c.table_id = t.id) AS column_count,
                          (SELECT COUNT(*) FROM table_rows r WHERE r.table_id = t.id) AS row_count
                   FROM saved_tables t
                   WHERE t.id NOT IN (SELECT item_id FROM dashboard_pins WHERE item_type = 'table')
                   ORDER BY t.is_favorite DESC, t.created_at DESC"""
            ).fetchall()
            return [dict(row) for row in rows]

    def set_table_favorite(self, table_id: int, favorite: bool) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE saved_tables SET is_favorite = ?, updated_at = ? WHERE id = ?",
                (int(favorite), time.time(), table_id),
            )

    def get_saved_table(self, table_id: int) -> dict | None:
        with self._lock, self._conn:
            t = self._conn.execute("SELECT * FROM saved_tables WHERE id = ?", (table_id,)).fetchone()
            if t is None:
                return None
            column_rows = self._conn.execute(
                "SELECT * FROM table_columns WHERE table_id = ? ORDER BY position ASC", (table_id,)
            ).fetchall()
            row_rows = self._conn.execute(
                "SELECT * FROM table_rows WHERE table_id = ? ORDER BY position ASC", (table_id,)
            ).fetchall()
            result = dict(t)
            result["is_favorite"] = bool(result["is_favorite"])
            result["style"] = json.loads(result["style_json"]) if result.get("style_json") else {}
            result["columns"] = [
                {
                    "label": c["label"], "range_key": c["range_key"], "offset": c["offset"],
                    "year_over_year": bool(c["year_over_year"]), "decimals": c["decimals"],
                    "hidden": bool(c["hidden"]), "group_label": c["group_label"], "heatmap": bool(c["heatmap"]),
                    "in_sum": bool(c["in_sum"]), "width": c["width"],
                }
                for c in column_rows
            ]
            result["rows"] = [
                {
                    "label": r["label"], "row_type": r["row_type"],
                    "entity_ids": json.loads(r["entity_ids"]), "formula": r["formula"],
                    "formula_unit": r["formula_unit"], "bold": bool(r["bold"]),
                    "aggregation": r["aggregation"], "hidden": bool(r["hidden"]),
                    "show_label": bool(r["show_label"]), "accent": bool(r["accent"]),
                    "percent_of_total": bool(r["percent_of_total"]),
                    "hide_if_empty": bool(r["hide_if_empty"]), "hide_line": bool(r["hide_line"]),
                    "sum_mode": r["sum_mode"], "display_format": r["display_format"],
                }
                for r in row_rows
            ]
            return result

    def delete_saved_table(self, table_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM table_columns WHERE table_id = ?", (table_id,))
            self._conn.execute("DELETE FROM table_rows WHERE table_id = ?", (table_id,))
            self._conn.execute("DELETE FROM saved_tables WHERE id = ?", (table_id,))
            self._conn.execute("DELETE FROM dashboard_pins WHERE item_type = 'table' AND item_id = ?", (table_id,))

    def get_overview(self) -> dict:
        with self._lock, self._conn:
            row = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS entity_count,
                    COALESCE(SUM(MAX(row_count - deleted_count, 0)), 0) AS total_rows,
                    COALESCE(SUM(size_bytes), 0) AS total_size_bytes
                FROM entities
                """
            ).fetchone()
            return dict(row)

    def get_database_table_stats(self) -> list[dict]:
        """Liefert Eintragszahl und belegte SQLite-Seiten je Fachtabelle.

        ``dbstat`` ist Teil der üblichen SQLite-Builds, aber nicht zwingend
        einkompiliert. Fehlt es, bleiben die Größen ``None``; die inhaltliche
        Aufschlüsselung und Zeilenzahlen funktionieren weiterhin. Die Seiten
        zugehöriger SQLite-Indizes werden der jeweiligen Fachtabelle
        zugerechnet und zusätzlich separat ausgewiesen. Tabellen- und
        Indexnamen stammen ausschließlich aus ``sqlite_master``; Tabellennamen
        werden vor der COUNT-Abfrage als Identifier escaped und kommen nie aus
        Request-Parametern.
        """
        with self._lock, self._conn:
            table_names = [
                row["name"]
                for row in self._conn.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
            ]
            index_owners = {
                row["name"]: row["tbl_name"]
                for row in self._conn.execute(
                    "SELECT name, tbl_name FROM sqlite_master "
                    "WHERE type = 'index' AND name IS NOT NULL"
                ).fetchall()
                if row["tbl_name"] in table_names
            }
            sizes: dict[str, int] = {}
            sizes_available = False
            try:
                sizes = {
                    row["name"]: int(row["bytes"] or 0)
                    for row in self._conn.execute(
                        "SELECT name, SUM(pgsize) AS bytes FROM dbstat GROUP BY name"
                    ).fetchall()
                }
                sizes_available = True
            except sqlite3.OperationalError:
                # Manche Python-Builds (insbesondere die lokale macOS-
                # Entwicklung) binden SQLite ohne dbstat ein, obwohl das
                # installierte sqlite3-Werkzeug die Erweiterung bereitstellt.
                # Der read-only CLI-Fallback liefert dieselben Seitendaten und
                # vermeidet bewusst ungenaue Schätzungen.
                try:
                    completed = subprocess.run(
                        [
                            "sqlite3", "-readonly", "-json", str(self._db_path),
                            "SELECT name, SUM(pgsize) AS bytes FROM dbstat GROUP BY name",
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    sizes = {
                        str(row["name"]): int(row["bytes"] or 0)
                        for row in json.loads(completed.stdout or "[]")
                    }
                    sizes_available = True
                except (
                    FileNotFoundError,
                    subprocess.SubprocessError,
                    json.JSONDecodeError,
                    KeyError,
                    TypeError,
                    ValueError,
                ):
                    pass
            result = []
            for table_name in table_names:
                quoted = table_name.replace('"', '""')
                count = self._conn.execute(
                    f'SELECT COUNT(*) FROM "{quoted}"'
                ).fetchone()[0]
                table_index_names = [
                    name for name, owner in index_owners.items() if owner == table_name
                ]
                data_bytes = sizes.get(table_name, 0) if sizes_available else None
                index_bytes = (
                    sum(sizes.get(name, 0) for name in table_index_names)
                    if sizes_available else None
                )
                result.append({
                    "table": table_name,
                    "rows": int(count),
                    "data_bytes": data_bytes,
                    "index_bytes": index_bytes,
                    "bytes": (
                        int(data_bytes or 0) + int(index_bytes or 0)
                        if sizes_available else None
                    ),
                    "index_count": len(table_index_names),
                })
            return result

    def get_database_maintenance_stats(self) -> dict:
        """Liefert die sicher freigebbaren Seiten der SQLite-Datei.

        ``freelist_count`` umfasst ausschließlich vollständig freie Seiten.
        Teilweise leere B-Tree-Seiten werden bewusst nicht als garantiert
        reclaimbar ausgewiesen, auch wenn VACUUM sie eventuell verdichten
        könnte.
        """
        with self._lock:
            page_size = int(self._conn.execute("PRAGMA page_size").fetchone()[0])
            page_count = int(self._conn.execute("PRAGMA page_count").fetchone()[0])
            freelist_count = int(
                self._conn.execute("PRAGMA freelist_count").fetchone()[0]
            )
        return {
            "page_size": page_size,
            "page_count": page_count,
            "freelist_count": freelist_count,
            "database_bytes": page_size * page_count,
            "reclaimable_bytes": page_size * freelist_count,
        }

    def vacuum_database(self) -> dict:
        """Verdichtet den Index synchron auf self._conn, unter self._lock.

        Frühere Version (ab 2a29ab4, 15.9.) baute die verdichtete Kopie
        stattdessen lock-frei über SQLite's Backup-API auf einer separaten
        mode=ro-Connection, um andere Index-Zugriffe (u. a. das
        Energiedashboard) während der potenziell langen Kompaktierung nicht
        zu blockieren. Eine Stunde später stellte 3e3575a den Index auf
        WAL-Modus um, ohne diesen lock-freien Kopiervorgang darauf
        nachzuziehen: storage_coordinator.exclusive() (Aufrufer in
        index_optimization.py) pausiert nur Archiv-/Rollup-/Hot-Dateizugriffe,
        nicht reine Index-Schreibzugriffe — der 30-Sekunden-Wartungsplaner in
        background.py schreibt z. B. laufend per set_setting() unabhängig
        davon weiter. Ein solcher Schreibzugriff bzw. der dadurch ausgelöste
        WAL-Checkpoint konnte mit dem unlocked Lesezugriff der Kopie
        kollidieren; zusätzlich blieben die separaten, langlebigen
        _read_conn()-Lesezugriffe je Thread (ebenfalls aus 3e3575a) nach dem
        Datei-Swap auf die ausgehängte alte Datei zeigen. Beides zusammen hat
        am 22.09.2026 eine echte index.sqlite korrumpiert (siehe
        CHANGELOG_INTERNAL.md) — beim nächsten Start ließ sich die Datenbank
        nicht mehr öffnen ("malformed database schema").

        Korrektheit geht vor der Lock-Contention-Optimierung: kein
        Datei-Swap, keine zweite Connection, keine Race-Fenster mehr — dafür
        blockieren andere Index-Zugriffe wieder für die Dauer des VACUUMs.
        Das betrifft nur den seltenen Fall, dass eine Optimierung überhaupt
        empfohlen wird (Datei ≥ 50 MB, ≥ 25 % reclaimable, siehe
        index_optimization.py), und ist dort inzwischen im UI sichtbar
        gemacht (htmx-Button mit Ladezustand statt einer stillen
        Seitennavigation)."""
        with self._lock:
            self._conn.commit()
            before = self._get_database_maintenance_stats_unlocked()
            self._conn.execute("VACUUM")
            # VACUUM schreibt unter WAL wie jeder andere Schreibzugriff zunächst
            # nur in die WAL-Datei — ohne den expliziten Checkpoint bliebe die
            # Hauptdatei auf der alten (unkomprimierten) Größe stehen, und der
            # eigentliche Zweck der Optimierung (Plattenplatz freigeben) bliebe
            # unsichtbar. TRUNCATE statt PASSIVE/FULL: schreibt alle WAL-Frames
            # zurück UND kappt die WAL-Datei danach auf 0 Bytes, statt sie nur
            # zurückzusetzen — sonst läge die Datenmenge nur verschoben in
            # index.sqlite-wal statt in index.sqlite.
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            quick_check = str(
                self._conn.execute("PRAGMA quick_check").fetchone()[0]
            )
            if quick_check != "ok":
                raise sqlite3.DatabaseError(
                    tr("SQLite quick_check nach VACUUM: {quick_check}", quick_check=quick_check)
                )
            after = self._get_database_maintenance_stats_unlocked()
        return {"before": before, "after": after, "quick_check": quick_check}

    def _get_database_maintenance_stats_unlocked(self) -> dict:
        """Interne Variante für Aufrufer, die ``self._lock`` schon halten."""
        page_size = int(self._conn.execute("PRAGMA page_size").fetchone()[0])
        page_count = int(self._conn.execute("PRAGMA page_count").fetchone()[0])
        freelist_count = int(
            self._conn.execute("PRAGMA freelist_count").fetchone()[0]
        )
        return {
            "page_size": page_size,
            "page_count": page_count,
            "freelist_count": freelist_count,
            "database_bytes": page_size * page_count,
            "reclaimable_bytes": page_size * freelist_count,
        }

    def get_last_write_ts(self) -> float | None:
        """Zeitpunkt des zuletzt AKZEPTIERTEN Werts über alle Entitäten hinweg
        (MAX(last_ts), von record_write() gepflegt) — für die Einstellungen,
        Bereich "Verbindung": lässt erkennen, ob überhaupt noch aktuell Daten
        ankommen, unabhängig davon, welche einzelne Entität zuletzt gesendet hat."""
        with self._lock, self._conn:
            row = self._conn.execute("SELECT MAX(last_ts) AS last_ts FROM entities").fetchone()
            return row["last_ts"] if row and row["last_ts"] is not None else None

    def get_last_received_ts(self) -> float | None:
        """Zeitpunkt des zuletzt von Home Assistant EMPFANGENEN Werts über alle Entitäten (MAX(last_seen_ts)). Anders
        als get_last_write_ts() zählen von der App selbst nachgeschriebene Werte (heartbeat_auto.py) nicht mit: Der
        Wert belegt, dass die Verbindung zur Integration bis dahin stand (Export-API, ``complete_until``)."""
        with self._lock, self._conn:
            row = self._conn.execute("SELECT MAX(last_seen_ts) AS seen FROM entities").fetchone()
            return row["seen"] if row and row["seen"] is not None else None

    def record_stats_snapshot_if_stale(self, min_interval_seconds: float = 3600, extra_size_bytes: int = 0) -> bool:
        """Schreibt einen neuen Übersichts-Schnappschuss, aber nur wenn der
        letzte mindestens min_interval_seconds zurückliegt (Konzept Abschnitt
        03). Gibt zurück, ob tatsächlich ein Punkt geschrieben wurde. Fragt die
        Summen direkt ab statt über get_overview() zu gehen, weil self._lock
        nicht reentrant ist. extra_size_bytes: Rollups + Hot Buffer, damit der
        Verlauf dieselbe Größe zeigt wie die "Größe"-Kachel der Übersicht."""
        now = time.time()
        with self._lock, self._conn:
            latest_row = self._conn.execute("SELECT MAX(ts) AS latest FROM stats_snapshots").fetchone()
            latest = latest_row["latest"] if latest_row else None
            if latest is not None and now - latest < min_interval_seconds:
                return False
            overview = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS entity_count,
                    COALESCE(SUM(MAX(row_count - deleted_count, 0)), 0) AS total_rows,
                    COALESCE(SUM(size_bytes), 0) AS total_size_bytes
                FROM entities
                """
            ).fetchone()
            self._conn.execute(
                "INSERT INTO stats_snapshots (ts, entity_count, total_rows, total_size_bytes, extra_size_bytes) "
                "VALUES (?, ?, ?, ?, ?)",
                (now, overview["entity_count"], overview["total_rows"], overview["total_size_bytes"],
                 max(int(extra_size_bytes), 0)),
            )
            return True

    def get_stats_snapshots(self, since_ts: float) -> list[dict]:
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT ts, entity_count, total_rows, total_size_bytes + extra_size_bytes AS total_size_bytes "
                "FROM stats_snapshots "
                "WHERE ts >= ? ORDER BY ts",
                (since_ts,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_latest_stats_snapshot_ts(self) -> float | None:
        """Zeitpunkt des letzten Statistik-Schnappschusses — für die
        Hintergrundprozesse-Übersicht (Einstellungen → Diagnose), sonst gibt
        es außer record_stats_snapshot_if_stale() keinen Konsumenten, der nur
        DIESEN einen Wert statt der ganzen Verlaufsliste braucht."""
        with self._lock, self._conn:
            row = self._conn.execute("SELECT MAX(ts) AS latest FROM stats_snapshots").fetchone()
            return row["latest"] if row else None

    _DUPLICATE_SNAPSHOT_KEY = "duplicate_snapshot_cache"

    def is_duplicate_snapshot_stale(self, min_interval_seconds: float = 3600) -> bool:
        """Ob die im Wartungsplaner zwischengespeicherte Duplikat-Zählung der
        Statistik-Seite (ZP-002 in PERFORMANCE.md) neu berechnet werden sollte.
        Die eigentliche Zählung braucht den Storage-Layer (cleanup.py) und
        bleibt deshalb Sache des Aufrufers — Index kennt nur den Cache-Stand."""
        raw = self.get_setting(self._DUPLICATE_SNAPSHOT_KEY)
        if raw is None:
            return True
        try:
            checked_at = json.loads(raw).get("checked_at")
        except (json.JSONDecodeError, AttributeError):
            return True
        return checked_at is None or time.time() - checked_at >= min_interval_seconds

    def set_duplicate_snapshot(self, rows: list[dict]) -> None:
        payload = json.dumps({"checked_at": time.time(), "rows": rows})
        self.set_setting(self._DUPLICATE_SNAPSHOT_KEY, payload)

    def get_duplicate_snapshot(self) -> dict | None:
        """{"checked_at": ..., "rows": [...]} des letzten Wartungsplaner-Laufs,
        oder None vor dem allerersten Lauf nach einer frischen Installation."""
        raw = self.get_setting(self._DUPLICATE_SNAPSHOT_KEY)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    _COUNTER_DECREASE_SNAPSHOT_KEY = "counter_decrease_snapshot_cache"
    # Hochzählen, sobald sich die Regeln der Erkennung ändern: ein Schnappschuss nach
    # alten Regeln gilt dann sofort als veraltet statt bis zu einer Stunde weiterzuwirken.
    _COUNTER_DECREASE_RULES = 7

    def is_counter_decrease_snapshot_stale(self, min_interval_seconds: float = 3600) -> bool:
        """Wie is_duplicate_snapshot_stale(): die Zählung braucht den Storage-Layer und bleibt
        Sache des Aufrufers, der Index kennt nur den Cache-Stand."""
        raw = self.get_setting(self._COUNTER_DECREASE_SNAPSHOT_KEY)
        if raw is None:
            return True
        try:
            snapshot = json.loads(raw)
            checked_at = snapshot.get("checked_at")
            rules = snapshot.get("rules")
        except (json.JSONDecodeError, AttributeError):
            return True
        if rules != self._COUNTER_DECREASE_RULES:
            return True
        return checked_at is None or time.time() - checked_at >= min_interval_seconds

    def set_counter_decrease_snapshot(self, rows: list[dict]) -> None:
        payload = json.dumps({"checked_at": time.time(), "rules": self._COUNTER_DECREASE_RULES, "rows": rows})
        self.set_setting(self._COUNTER_DECREASE_SNAPSHOT_KEY, payload)

    def get_counter_decrease_snapshot(self) -> dict | None:
        raw = self.get_setting(self._COUNTER_DECREASE_SNAPSHOT_KEY)
        if raw is None:
            return None
        try:
            snapshot = json.loads(raw)
        except json.JSONDecodeError:
            return None
        # Nach anderen Regeln berechnet: lieber keine Zahlen als falsche, bis der nächste Lauf neu rechnet.
        return snapshot if snapshot.get("rules") == self._COUNTER_DECREASE_RULES else None

    VALUE_RANGE_KEY_PREFIX = "value_range:"

    def invalidate_value_range(self, entity_id: str) -> None:
        """Verwirft das zwischengespeicherte Minimum/Maximum (value_range.py), wenn ein Rohwert
        hinzugefügt oder korrigiert wurde: anders als beim Markieren ändert sich dabei nicht
        deleted_count, das Alter allein ließe den alten Wert bis zu eine Stunde stehen."""
        key = self.VALUE_RANGE_KEY_PREFIX + entity_id
        if self.get_setting(key) is not None:
            self.set_setting(key, json.dumps({"computed_at": 0}))

    def finding_generation(self, entity_id: str) -> int:
        """Wie oft Werte dieser Entität seit dem Start markiert oder zurückgeholt wurden. Eine Messung
        der Gesamt-Zählung, die ohne Entitätssperre läuft, merkt sich den Stand vorher und verwirft
        ihr Ergebnis, wenn er sich bis zum Schreiben geändert hat — sonst überschriebe sie die
        Invalidierung mit Zahlen von vor dem Markieren."""
        with self._lock:
            return self._finding_generations.get(entity_id, 0)

    def invalidate_finding_caches(self, entity_id: str) -> None:
        """Nach dem Markieren oder Zurückholen von Werten: die zwischengespeicherten Befunde
        (globale Duplikat-Zählung, Gesamt-Zählung dieser Entität) gelten nicht mehr. Ohne das
        stünden Meldungen wie „Duplikate gefunden“ oder „Ausreißer-Erkennung markiert auffällig
        viel“ bis zu eine Stunde weiter da, obwohl die Ursache behoben ist. Der nächste
        Wartungstakt rechnet neu; die alten Zahlen bleiben bis dahin stehen (Ausreißer) bzw. die
        Duplikat-Liste ist leer (wie beim Zählerrückgang-Schnappschuss)."""
        with self._lock:
            self._finding_generations[entity_id] = self._finding_generations.get(entity_id, 0) + 1
        if self.get_setting(self._DUPLICATE_SNAPSHOT_KEY) is not None:
            self.set_setting(self._DUPLICATE_SNAPSHOT_KEY, json.dumps({"checked_at": 0, "rows": []}))
        key = self._CLEANUP_ALLTIME_STATS_PREFIX + entity_id
        raw = self.get_setting(key)
        if raw is not None:
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                return
            if isinstance(entry, dict):
                entry["computed_at"] = 0
                self.set_setting(key, json.dumps(entry))

    def request_alltime_remeasure(self, entity_ids) -> int:
        """Fordert die Gesamt-Zählung dieser Entitäten neu an (Datenqualität → „Neu messen“): der Eintrag gilt als
        ungültig (computed_at 0), der nächste Wartungstakt misst sie als erste neu (cleanup_stats.
        due_entities_for_outlier_rate). Die alten Zahlen bleiben bis dahin stehen. Anders als
        invalidate_finding_caches rührt das die globale Duplikat-Zählung nicht an. Entitäten ohne Eintrag sind
        ohnehin fällig. Gibt zurück, wie viele Einträge entwertet wurden."""
        angefordert = 0
        for entity_id in entity_ids:
            key = self._CLEANUP_ALLTIME_STATS_PREFIX + entity_id
            raw = self.get_setting(key)
            if raw is None:
                continue
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and entry.get("computed_at"):
                entry["computed_at"] = 0
                self.set_setting(key, json.dumps(entry))
                angefordert += 1
        return angefordert

    def invalidate_counter_decrease_snapshot(self) -> None:
        """Nach dem Markieren: die Meldung soll nicht eine Stunde lang auf einen Rückgang
        zeigen, den man gerade zur Löschung markiert hat. Der nächste Wartungstakt rechnet neu."""
        if self.get_setting(self._COUNTER_DECREASE_SNAPSHOT_KEY) is not None:
            self.set_setting(self._COUNTER_DECREASE_SNAPSHOT_KEY, json.dumps({"checked_at": 0, "rules": self._COUNTER_DECREASE_RULES, "rows": []}))

    def invalidate_counter_decrease_snapshot_for(self, entity_id: str) -> None:
        """Wie invalidate_counter_decrease_snapshot(), aber nur, wenn die Entität überhaupt im
        Schnappschuss vorkommen kann (state_class total_increasing). Das Markieren eines
        Temperatur-Ausreißers ließ sonst den nächsten Wartungstakt alle Zähler über 30 Tage
        neu scannen, obwohl sich an keinem Zählerrückgang etwas geändert hat."""
        entity = self.get_entity(entity_id)
        if entity is not None and entity["state_class"] == "total_increasing":
            self.invalidate_counter_decrease_snapshot()

    _HEATMAP_WEEKDAY_CACHE_KEY = "energiedashboard_heatmap_weekday_cache"

    def is_heatmap_weekday_stale(self, range_key: str, min_interval_seconds: float = 86400) -> bool:
        """Ob das im Wartungsplaner zwischengespeicherte wochentagsweise
        Tageslastprofil (Energiedashboard, Monat/Jahr) neu berechnet werden
        sollte — Analogon zu is_duplicate_snapshot_stale(), aber "month" und
        "year" unabhängig voneinander in einem gemeinsamen JSON-Blob, weil
        beide getrennt veralten bzw. invalidiert werden."""
        raw = self.get_setting(self._HEATMAP_WEEKDAY_CACHE_KEY)
        if raw is None:
            return True
        try:
            entry = json.loads(raw).get(range_key)
        except (json.JSONDecodeError, AttributeError):
            return True
        if entry is None:
            return True
        checked_at = entry.get("checked_at")
        return checked_at is None or time.time() - checked_at >= min_interval_seconds

    def set_heatmap_weekday_snapshot(self, range_key: str, grid: dict) -> None:
        try:
            data = json.loads(self.get_setting(self._HEATMAP_WEEKDAY_CACHE_KEY) or "{}")
        except json.JSONDecodeError:
            data = {}
        data[range_key] = {"checked_at": time.time(), "grid": grid}
        self.set_setting(self._HEATMAP_WEEKDAY_CACHE_KEY, json.dumps(data))

    def get_heatmap_weekday_snapshot(self, range_key: str) -> dict | None:
        """{"checked_at": ..., "grid": {...}} des letzten Wartungsplaner-Laufs
        für range_key, oder None vor dem ersten Lauf/nach einer Invalidierung."""
        raw = self.get_setting(self._HEATMAP_WEEKDAY_CACHE_KEY)
        if raw is None:
            return None
        try:
            return json.loads(raw).get(range_key)
        except (json.JSONDecodeError, AttributeError):
            return None

    def invalidate_heatmap_weekday_snapshots(self) -> None:
        """Verwirft den kompletten Cache (beide range_keys) — bei jeder
        Änderung der Energiedashboard-Rollenzuordnung aufgerufen (siehe
        energiedashboard_routes.sync_hourly_rollup_flags()), damit eine
        geänderte Konfiguration nicht bis zu 24h lang eine veraltete Ansicht zeigt."""
        self.set_setting(self._HEATMAP_WEEKDAY_CACHE_KEY, "{}")

    _CLEANUP_ALLTIME_STATS_PREFIX = "cleanup_alltime_stats:"

    def is_cleanup_alltime_stats_stale(self, entity_id: str, min_interval_seconds: float = 900) -> bool:
        """Ob die je Entität gecachten Ausreißer/Lücken/Duplikate/Wiederholungen-
        Zählungen über die GESAMTE Historie (Bereinigungsseite, "Gesamter
        Zeitraum") neu berechnet werden sollten — ein Vollscan wäre bei
        Entitäten mit Millionen Rohwerten sonst bei jedem Seitenaufruf teuer.
        Anders als der globale Duplikat-Snapshot (ein Wartungsplaner-Lauf für
        alle Entitäten) wird hier bewusst nur je aufgerufener Entität und on
        demand neu gerechnet, statt im Hintergrund für jede Entität im Archiv."""
        raw = self.get_setting(self._CLEANUP_ALLTIME_STATS_PREFIX + entity_id)
        if raw is None:
            return True
        try:
            computed_at = json.loads(raw).get("computed_at")
        except (json.JSONDecodeError, AttributeError):
            return True
        return computed_at is None or time.time() - computed_at >= min_interval_seconds

    def set_cleanup_alltime_stats(
        self,
        entity_id: str,
        counts: dict,
        outlier_threshold: str | None = None,
        outlier_rule: int | None = None,
        daily: dict | None = None,
        gap_threshold: str | None = None,
        gap_profile: dict | None = None,
        outlier_profile: dict | None = None,
    ) -> None:
        """`daily` sind die Befunde je Kalendertag ({"JJJJ-MM-TT": {Kategorie:
        Anzahl}}, nur Tage mit Befund), aus demselben Durchlauf wie `counts`.
        `gap_threshold` ist die Lücken-Schwelle, MIT DER gezählt wurde (wie
        `outlier_threshold`: eine Lücken-Zahl gehört nur zu genau dieser Schwelle).
        Ohne sie (None) fehlt der Schlüssel: der Eintrag stammt dann aus einem
        Pfad, der keine Tageszahlen liefert, und gilt für Tagesansichten als
        nicht gemessen — nicht als "keine Befunde". `outlier_threshold` ist die Schwelle, MIT DER gezählt wurde, und
        `outlier_rule` die Regel (cleanup.OUTLIER_RULE_VERSION). Ohne beides
        ließe sich die gespeicherte Ausreißer-Zahl später keiner Einstellung
        zuordnen: wer die Schwelle ändert, bekäme eine Quote der alten zu sehen
        — und wer die App aktualisiert, eine der alten Regel, obwohl die
        Schwelle unverändert dasteht. Alte Einträge ohne die Felder gelten
        deshalb als 'unbekannt' (siehe outlier_rate() in cleanup_stats.py)."""
        entry = {
            "computed_at": time.time(),
            "counts": counts,
            "outlier_threshold": outlier_threshold,
            "outlier_rule": outlier_rule,
            "gap_threshold": gap_threshold,
        }
        if daily is not None:
            entry["daily"] = daily
        if gap_profile is not None:
            # Pausen-Zähler je Stufe der letzten Wochen (gespeicherte Werte), Grundlage der Schwellen-Empfehlung.
            entry["gap_profile"] = gap_profile
        if outlier_profile is not None:
            # Treffer je Schwellen-Stufe der letzten Wochen (Regelversion im Profil), Grundlage der Schwellen-Empfehlung.
            entry["outlier_profile"] = outlier_profile
        self.set_setting(self._CLEANUP_ALLTIME_STATS_PREFIX + entity_id, json.dumps(entry))

    def list_cleanup_alltime_stats(self, with_daily: bool = True) -> dict[str, dict]:
        """Alle gecachten Gesamt-Zählungen auf einmal, {entity_id: Eintrag}.

        Für Housekeeping → Ausreißer und die zugehörige Meldung: beide brauchen
        den Stand ALLER Entitäten. Einzeln nachgeschlagen wären das je Aufruf
        so viele SELECTs wie Entitäten; hier ist es eines. Defekte Einträge
        werden übersprungen statt zu werfen — ein kaputter JSON-Wert darf die
        Housekeeping-Seite nicht unbenutzbar machen.

        ``with_daily=False`` lässt das Feld ``daily`` weg: Es sind die Tageszähler seit Beginn der Messung und damit
        über 99 % der Bytes (gemessen 4,5 MB bei 171 Einträgen, bis 85 KB je Entität). Wer nur ``counts`` und die
        Schwellen braucht (die Quote, die Meldung), spart das Parsen: etwa 10 statt 37 ms. Die Einträge enthalten dann
        den Schlüssel ``daily`` nicht, auch wenn er gespeichert ist; wer ihn oder sein Fehlen auswertet, ruft ohne
        den Schalter auf."""
        vorsatz = self._CLEANUP_ALLTIME_STATS_PREFIX
        rows = None
        with self._lock, self._conn:
            if not with_daily:
                try:
                    rows = self._conn.execute(
                        "SELECT key, json_remove(value, '$.daily') AS value FROM settings WHERE key LIKE ? || '%'",
                        (vorsatz,),
                    ).fetchall()
                except sqlite3.OperationalError:
                    # SQLite ohne JSON-Funktionen, oder ein Wert ist kein gültiges JSON (json_remove wirft dann für die
                    # ganze Abfrage): zurück auf den Weg unten, der defekte Einträge einzeln überspringt.
                    rows = None
            if rows is None:
                rows = self._conn.execute(
                    "SELECT key, value FROM settings WHERE key LIKE ? || '%'", (vorsatz,)
                ).fetchall()
        eintraege: dict[str, dict] = {}
        for row in rows:
            try:
                eintraege[row["key"][len(vorsatz):]] = json.loads(row["value"])
            except (json.JSONDecodeError, TypeError):
                continue
        return eintraege

    def get_cleanup_alltime_stats(self, entity_id: str) -> dict | None:
        """{"computed_at": ..., "counts": {...}} oder None vor der ersten
        Berechnung für diese Entität."""
        raw = self.get_setting(self._CLEANUP_ALLTIME_STATS_PREFIX + entity_id)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def is_memory_snapshot_due(self, min_interval_seconds: float = 3600) -> bool:
        """Ob der nächste stündliche RAM-Schnappschuss fällig ist — getrennt
        vom eigentlichen Schreiben (record_memory_snapshot), weil das
        Auslesen des Werts selbst ein externer Netzwerkaufruf an den
        Supervisor ist (background.BackgroundService._maintenance_scheduler_loop),
        der nicht bei
        jedem 30s-Planer-Tick unnötig wiederholt werden soll."""
        with self._lock, self._conn:
            latest_row = self._conn.execute("SELECT MAX(ts) AS latest FROM memory_snapshots").fetchone()
            latest = latest_row["latest"] if latest_row else None
            return latest is None or time.time() - latest >= min_interval_seconds

    def record_memory_snapshot(self, memory_usage_bytes: int) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO memory_snapshots (ts, memory_usage_bytes) VALUES (?, ?)",
                (time.time(), memory_usage_bytes),
            )

    def get_memory_snapshots(self, since_ts: float) -> list[dict]:
        """Für eine künftige RAM-Verlaufsanzeige (noch ungenutzt) — Gegenstück
        zu get_stats_snapshots()."""
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT ts, memory_usage_bytes FROM memory_snapshots WHERE ts >= ? ORDER BY ts",
                (since_ts,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_latest_memory_snapshot_ts(self) -> float | None:
        """Zeitpunkt des letzten RAM-Schnappschusses — Gegenstück zu
        get_latest_stats_snapshot_ts(), für dieselbe Hintergrundprozesse-
        Übersicht."""
        with self._lock, self._conn:
            row = self._conn.execute("SELECT MAX(ts) AS latest FROM memory_snapshots").fetchone()
            return row["latest"] if row else None

    def get_stats_by_type(self) -> list[dict]:
        with self._lock, self._conn:
            rows = self._conn.execute(
                """
                SELECT aggregation_type, COUNT(*) AS entity_count,
                       COALESCE(SUM(MAX(row_count - deleted_count, 0)), 0) AS total_rows,
                       COALESCE(SUM(size_bytes), 0) AS total_size_bytes
                FROM entities
                GROUP BY aggregation_type ORDER BY total_size_bytes DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    #: Sortierschlüssel für get_top_entities(): Größe im Archiv oder Datensätze
    #: (dieselbe Zählung wie get_stats_by_type, ohne gelöschte Zeilen).
    _TOP_ENTITY_ORDER = {"bytes": "size_bytes", "rows": "MAX(row_count - deleted_count, 0)"}

    def get_top_entities(self, order_by: str, limit: int = 10) -> list[dict]:
        """Die `limit` Entitäten mit der größten Archivgröße bzw. den meisten
        Datensätzen (Statistik-Seite, „Größte Entitäten“)."""
        order = self._TOP_ENTITY_ORDER[order_by]
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT entity_id, friendly_name, custom_name, aggregation_type, "
                "MAX(row_count - deleted_count, 0) AS rows, size_bytes "
                f"FROM entities ORDER BY {order} DESC, entity_id LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_stats_by_resolution(self) -> list[dict]:
        with self._lock, self._conn:
            rows = self._conn.execute(
                """
                SELECT resolution, COUNT(*) AS entity_count,
                       COALESCE(SUM(MAX(row_count - deleted_count, 0)), 0) AS total_rows,
                       COALESCE(SUM(size_bytes), 0) AS total_size_bytes
                FROM entities
                GROUP BY resolution ORDER BY total_size_bytes DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def get_stats_by_retention(self) -> list[dict]:
        with self._lock, self._conn:
            rows = self._conn.execute(
                """
                SELECT retention, COUNT(*) AS entity_count,
                       COALESCE(SUM(MAX(row_count - deleted_count, 0)), 0) AS total_rows,
                       COALESCE(SUM(size_bytes), 0) AS total_size_bytes
                FROM entities
                GROUP BY retention ORDER BY total_size_bytes DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def has_counter_entities(self) -> bool:
        return self._read_conn().execute(
            "SELECT 1 FROM entities WHERE aggregation_type = 'counter' LIMIT 1",
        ).fetchone() is not None

    def get_entity(self, entity_id: str) -> sqlite3.Row | None:
        with timing.phase("index"):
            return self._read_conn().execute(
                "SELECT * FROM entities WHERE entity_id = ?",
                (entity_id,),
            ).fetchone()

    def get_entities(self, entity_ids: list[str]) -> dict[str, sqlite3.Row]:
        """Mehrere Entitäten in einer Abfrage, nach ID; fehlende fehlen im Ergebnis."""
        if not entity_ids:
            return {}
        rows = self._read_conn().execute(
            "SELECT * FROM entities WHERE entity_id IN (SELECT value FROM json_each(?))",
            (json.dumps(entity_ids),),
        ).fetchall()
        return {row["entity_id"]: row for row in rows}

    def state_index(
        self, entity_id: str, text: str, label: str | None, ts: float
    ) -> int | None:
        """Index des Zustands ``text``; ein neuer Text bekommt den nächsten
        freien. None, wenn die Entität schon MAX_STATES_PER_ENTITY Zustände
        hat. Vergabe und Prüfung in einer Transaktion, damit zwei gleichzeitige
        Events desselben neuen Textes nicht zwei Indizes erzeugen.

        ``label`` (HA-Übersetzung) wird bei jedem Aufruf nachgezogen, wenn es
        sich geändert hat — etwa nach einem Sprachwechsel in HA."""
        validate_entity_id(entity_id)
        label = label or None
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT idx, label FROM entity_states WHERE entity_id = ? AND text = ?",
                (entity_id, text),
            ).fetchone()
            if row is not None:
                if label is not None and label != row["label"]:
                    self._conn.execute(
                        "UPDATE entity_states SET label = ? WHERE entity_id = ? AND idx = ?",
                        (label, entity_id, row["idx"]),
                    )
                return int(row["idx"])
            count, highest = self._conn.execute(
                "SELECT COUNT(*), MAX(idx) FROM entity_states WHERE entity_id = ? AND idx >= 0",
                (entity_id,),
            ).fetchone()
            if count >= MAX_STATES_PER_ENTITY:
                return None
            idx = 0 if highest is None else int(highest) + 1
            self._conn.execute(
                "INSERT INTO entity_states (entity_id, idx, text, label, first_seen) "
                "VALUES (?, ?, ?, ?, ?)",
                (entity_id, idx, text, label, ts),
            )
            return idx

    def get_state_map(self, entity_id: str) -> list[dict]:
        """Zuordnung der Entität, nach Index sortiert: ``{idx, text, label}``.
        "nicht verfügbar" (STATE_UNAVAILABLE_INDEX) steht nicht in der Tabelle,
        die Anzeige ergänzt es selbst."""
        rows = self._read_conn().execute(
            "SELECT idx, text, label FROM entity_states WHERE entity_id = ? ORDER BY idx",
            (entity_id,),
        ).fetchall()
        return [{"idx": int(r["idx"]), "text": r["text"], "label": r["label"]} for r in rows]

    def set_capture_mode(self, entity_id: str, mode: str, days: int) -> None:
        """Art der Erfassung eines Zählers: "live" oder "manual" (von Hand abgelesen, siehe manual_reading.py)."""
        if mode not in CAPTURE_MODES or days not in READING_DAYS:
            raise ValueError((mode, days))
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE entities SET capture_mode = ?, reading_days = ? WHERE entity_id = ?", (mode, days, entity_id)
            )

    def set_counter_decreases(self, entity_id: str, mode: str) -> None:
        """"report", "resets" (Resets gelten als normal, Fehlwerte werden weiter gemeldet) oder "allow"
        (alle Rückgänge gelten als normal)."""
        if mode not in ("report", "resets", "allow"):
            raise ValueError(mode)
        with self._lock, self._conn:
            self._conn.execute("UPDATE entities SET counter_decreases = ? WHERE entity_id = ?", (mode, entity_id))
            if mode == "allow":  # erlaubte Rückgänge: die Regel „Fehlwerte markieren“ gibt es dann nicht
                self._conn.execute(
                    "UPDATE entities SET counter_auto_mark = 0, counter_auto_since = NULL, counter_auto_halted_at = NULL "
                    "WHERE entity_id = ?", (entity_id,),
                )

    def set_counter_auto_mark(self, entity_id: str, enabled: bool, now: float) -> None:
        """Regel „Fehlwerte automatisch markieren“ (counter_auto.py) ein-/ausschalten. Eingeschaltet gilt sie
        nur für Rückgänge ab ``now``; ein Wiedereinschalten hebt auch ein „angehalten“ auf."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE entities SET counter_auto_mark = ?, counter_auto_since = ?, counter_auto_halted_at = NULL "
                "WHERE entity_id = ?", (int(enabled), now if enabled else None, entity_id),
            )

    def set_counter_auto_halted(self, entity_id: str, now: float) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE entities SET counter_auto_halted_at = ? WHERE entity_id = ?", (now, entity_id))

    def list_counter_auto_entities(self) -> list[sqlite3.Row]:
        return self._read_conn().execute(
            "SELECT * FROM entities WHERE counter_auto_mark = 1 AND counter_decreases != 'allow' "
            "AND state_class = 'total_increasing'"
        ).fetchall()

    def set_duplicates_auto(self, entity_id: str, mode: str) -> None:
        """"inherit" (folgt dem globalen Schalter) oder "off" (Ausnahme). Eine Rückkehr zu "inherit" hebt
        auch ein „angehalten“ auf."""
        if mode not in ("inherit", "off"):
            raise ValueError(mode)
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE entities SET duplicates_auto = ?, duplicates_auto_halted_at = NULL WHERE entity_id = ?",
                (mode, entity_id),
            )

    def set_duplicates_auto_halted(self, entity_id: str, now: float | None) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE entities SET duplicates_auto_halted_at = ? WHERE entity_id = ?", (now, entity_id))

    def list_duplicates_auto_halted(self) -> list[sqlite3.Row]:
        return self._read_conn().execute(
            "SELECT * FROM entities WHERE duplicates_auto_halted_at IS NOT NULL"
        ).fetchall()

    def remember_duplicate_auto_ignored(self, entity_id: str, deleted_at: float) -> None:
        """Die Zeitstempel einer Charge als „bewusst behalten“ vermerken (vor dem Zurücknehmen eines Automatik-Laufs)."""
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO duplicate_auto_ignored (entity_id, ts) "
                "SELECT entity_id, ts FROM deleted_points WHERE entity_id = ? AND deleted_at = ?",
                (entity_id, deleted_at),
            )

    def list_duplicate_auto_ignored(self, entity_id: str) -> set[float]:
        rows = self._read_conn().execute("SELECT ts FROM duplicate_auto_ignored WHERE entity_id = ?", (entity_id,)).fetchall()
        return {row["ts"] for row in rows}

    def list_counter_mark_ignored(self, entity_id: str) -> set[float]:
        rows = self._read_conn().execute("SELECT ts FROM counter_mark_ignored WHERE entity_id = ?", (entity_id,)).fetchall()
        return {row["ts"] for row in rows}

    def set_counter_mark_ignored(self, entity_id: str, timestamps: list[float], ignored: bool) -> None:
        """Werte, die jemand als echt bestätigt hat (incidents.keep): „Fehlwerte automatisch markieren“ lässt sie stehen."""
        sql = (
            "INSERT OR IGNORE INTO counter_mark_ignored (entity_id, ts) VALUES (?, ?)" if ignored
            else "DELETE FROM counter_mark_ignored WHERE entity_id = ? AND ts = ?"
        )
        with self._lock, self._conn:
            self._conn.executemany(sql, [(entity_id, ts) for ts in timestamps])

    def _remember_undone(self, entity_id: str, where: str, params: tuple) -> None:
        """Merkt sich die Zeitstempel zurückgenommener Markierungen, wenn der Zähler die Regel nutzt —
        sonst käme derselbe Rückgang beim nächsten Lauf sofort wieder. Läuft in der Transaktion des Aufrufers."""
        self._conn.execute(
            "INSERT OR IGNORE INTO counter_mark_ignored (entity_id, ts) "
            f"SELECT entity_id, ts FROM deleted_points WHERE entity_id = ? AND {where} "
            "AND EXISTS (SELECT 1 FROM entities WHERE entity_id = ? AND counter_auto_mark = 1)",
            (entity_id, *params, entity_id),
        )
        # Dasselbe für „Duplikate automatisch entfernen“: wer eine Markierung zurücknimmt, will den Wert
        # behalten, solange der Schalter an ist (sonst käme er beim nächsten Lauf sofort wieder).
        enabled = self._conn.execute("SELECT value FROM settings WHERE key = 'duplicates_auto_enabled'").fetchone()
        if enabled is not None and enabled["value"] == "on":
            self._conn.execute(
                "INSERT OR IGNORE INTO duplicate_auto_ignored (entity_id, ts) "
                f"SELECT entity_id, ts FROM deleted_points WHERE entity_id = ? AND {where}",
                (entity_id, *params),
            )

    def list_counter_decreases_allowed(self) -> list[sqlite3.Row]:
        return self._read_conn().execute(
            "SELECT entity_id, custom_name, friendly_name FROM entities "
            "WHERE counter_decreases = 'allow' ORDER BY COALESCE(custom_name, friendly_name, entity_id)"
        ).fetchall()

    def list_counter_decreases_resets(self) -> list[sqlite3.Row]:
        return self._read_conn().execute(
            "SELECT entity_id, custom_name, friendly_name FROM entities "
            "WHERE counter_decreases = 'resets' ORDER BY COALESCE(custom_name, friendly_name, entity_id)"
        ).fetchall()

    def clear_entity_data(self, entity_id: str) -> None:
        """Setzt eine Entität auf leer zurück, behält aber ihre Konfiguration."""
        validate_entity_id(entity_id)
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM deleted_points WHERE entity_id = ?", (entity_id,)
            )
            self._conn.execute(
                "DELETE FROM ingested_events WHERE entity_id = ?", (entity_id,)
            )
            self._conn.execute("DELETE FROM receive_gaps WHERE entity_id = ?", (entity_id,))
            self._conn.execute("DELETE FROM value_outages WHERE entity_id = ?", (entity_id,))
            self._conn.execute("DELETE FROM counter_jumps WHERE entity_id = ?", (entity_id,))
            self._conn.execute(
                """UPDATE entities
                   SET first_ts = NULL, last_ts = NULL, last_value = NULL, row_count = 0,
                       last_seen_ts = NULL, receive_gaps_since = NULL, outages_since = NULL,
                       deleted_count = 0, size_bytes = 0, updated_at = ?
                   WHERE entity_id = ?""",
                (time.time(), entity_id),
            )

    def clear_all_values(self) -> None:
        """Wie clear_entity_data(), aber für alle Entitäten in einem Zug —
        Konfiguration, Dashboards und Einstellungen bleiben."""
        with self._lock, self._conn:
            for table in (
                "deleted_points", "ingested_events", "counter_mark_ignored", "duplicate_auto_ignored",
                "compacted_months", "stats_snapshots", "receive_gaps", "value_outages",
                "counter_jumps",
            ):
                self._conn.execute(f"DELETE FROM {table}")  # noqa: S608 — feste Namen
            self._conn.execute(
                """UPDATE entities
                   SET first_ts = NULL, last_ts = NULL, last_value = NULL, row_count = 0,
                       last_seen_ts = NULL, receive_gaps_since = NULL, outages_since = NULL,
                       deleted_count = 0, size_bytes = 0, counter_auto_since = NULL,
                       counter_auto_halted_at = NULL, duplicates_auto_halted_at = NULL, updated_at = ?""",
                (time.time(),),
            )

    def reset_everything(self, keep_setting_prefixes: tuple[str, ...] = ()) -> None:
        """Setzt den Index auf den Zustand einer frischen Installation zurück:
        Werte, Entitäten, Charts, Tabellen, Dashboards, Aktivitätslog und
        Einstellungen. Das Schema bleibt, die Verbindung bleibt offen (die
        Datei selbst wird bewusst nicht gelöscht, die laufende Instanz hält sie).

        Einstellungen, deren Schlüssel mit einem der keep_setting_prefixes
        beginnt, bleiben erhalten — der Aufrufer nennt dort Token und
        Backup-Konfiguration. backup_jobs bleibt unangetastet, weil die
        Backup-Dateien selbst auch bleiben."""
        self.clear_all_values()
        with self._lock, self._conn:
            for table in (
                "dashboard_pins", "table_rows", "table_columns", "saved_tables",
                "saved_charts", "entity_actions", "retention_jobs",
                "memory_snapshots", "entities", "entity_states",
                "entity_category", "entity_categories",
            ):
                self._conn.execute(f"DELETE FROM {table}")  # noqa: S608 — feste Namen
            # Das Default-Dashboard (id 1) ist fest verankert und nicht
            # löschbar — es wird auf Auslieferungszustand zurückgesetzt.
            self._conn.execute("DELETE FROM dashboards WHERE id != 1")
            self._conn.execute(
                "UPDATE dashboards SET name = 'Übersicht', position = 0, is_default = 1, "
                "locked = 0, is_favorite = 0, precise_mode = 0, fill_gaps = 0, legend_align = 0, period_nav = 0, grid_columns = 3, links = '[]' WHERE id = 1"
            )
            if keep_setting_prefixes:
                clause = " AND ".join("key NOT LIKE ?" for _ in keep_setting_prefixes)
                self._conn.execute(
                    f"DELETE FROM settings WHERE {clause}",  # noqa: S608 — nur Platzhalter
                    tuple(f"{prefix}%" for prefix in keep_setting_prefixes),
                )
            else:
                self._conn.execute("DELETE FROM settings")

    def delete_entity(self, entity_id: str) -> None:
        """Entfernt die Entität und alle direkt zugehörigen Indexdaten."""
        validate_entity_id(entity_id)
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM deleted_points WHERE entity_id = ?", (entity_id,)
            )
            self._conn.execute("DELETE FROM duplicate_auto_ignored WHERE entity_id = ?", (entity_id,))
            self._conn.execute("DELETE FROM receive_gaps WHERE entity_id = ?", (entity_id,))
            self._conn.execute("DELETE FROM value_outages WHERE entity_id = ?", (entity_id,))
            self._conn.execute("DELETE FROM counter_jumps WHERE entity_id = ?", (entity_id,))
            self._conn.execute(
                "DELETE FROM ingested_events WHERE entity_id = ?", (entity_id,)
            )
            self._conn.execute(
                "DELETE FROM entities WHERE entity_id = ?", (entity_id,)
            )
            self._conn.execute(
                "DELETE FROM entity_states WHERE entity_id = ?", (entity_id,)
            )
            self._conn.execute(
                "DELETE FROM entity_category WHERE entity_id = ?", (entity_id,)
            )
            # Werte-Kacheln referenzieren die Entität direkt (kein Chart/keine
            # Tabelle dazwischen) — ohne diese Bereinigung bliebe ein
            # verwaister Pin zurück, siehe dieselbe Aufräumlogik in
            # delete_saved_chart()/delete_saved_table().
            self._conn.execute(
                "DELETE FROM dashboard_pins WHERE item_type = 'entity' AND item_entity_id = ?", (entity_id,)
            )

    def mark_deleted(
        self, entity_id: str, timestamps: list[float], *, deleted_at: float | None = None,
        values: list[float | None] | None = None,
    ) -> None:
        """Markiert jedes Vorkommen in timestamps einzeln als gelöscht — kommt ein
        Zeitstempel darin mehrfach vor (z. B. weil zwei Duplikat-Zeilen mit
        demselben Zeitstempel einzeln ausgewählt wurden), wird entsprechend
        mehrfach vermerkt. get_deleted_counts() liest das als Anzahl zurück, statt
        pauschal "dieser Zeitstempel ist komplett gelöscht" zu markieren.

        ``values`` (parallel zu timestamps, einzelne Einträge None): der Wert der markierten Zeile. Er entscheidet bei
        mehreren Zeilen mit demselben Zeitstempel, welche gemeint ist (siehe filter_deleted_occurrences)."""
        now = time.time() if deleted_at is None else deleted_at
        if values is None:
            values = [None] * len(timestamps)
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT INTO deleted_points (entity_id, ts, deleted_at, value) VALUES (?, ?, ?, ?)",
                [(entity_id, ts, now, value) for ts, value in zip(timestamps, values, strict=True)],
            )
            self._conn.execute(
                "UPDATE entities SET deleted_count = deleted_count + ? WHERE entity_id = ?",
                (len(timestamps), entity_id),
            )
        if timestamps:
            self.invalidate_finding_caches(entity_id)

    def oldest_deleted_at(self, entity_id: str | None = None) -> float | None:
        """Zeitpunkt der ältesten noch bestehenden Markierung (einer Entität oder insgesamt) — für die
        Hinweise zur automatischen Bereinigung, die ab diesem Zeitpunkt zählt."""
        sql = "SELECT MIN(deleted_at) AS oldest FROM deleted_points"
        params: tuple = ()
        if entity_id is not None:
            sql += " WHERE entity_id = ?"
            params = (entity_id,)
        with self._lock, self._conn:
            row = self._conn.execute(sql, params).fetchone()
        return row["oldest"] if row and row["oldest"] is not None else None

    def undo_last_deleted_batch(self, entity_id: str) -> int:
        """Macht die zuletzt gelöschte Charge (gleicher deleted_at-Zeitstempel) rückgängig."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT MAX(deleted_at) AS latest FROM deleted_points WHERE entity_id = ?",
                (entity_id,),
            ).fetchone()
            latest = row["latest"] if row else None
            if latest is None:
                return 0
            self._remember_undone(entity_id, "deleted_at = ?", (latest,))
            cursor = self._conn.execute(
                "DELETE FROM deleted_points WHERE entity_id = ? AND deleted_at = ?",
                (entity_id, latest),
            )
            self._conn.execute(
                "UPDATE entities SET deleted_count = deleted_count - ? WHERE entity_id = ?",
                (cursor.rowcount, entity_id),
            )
            restored = cursor.rowcount
        if restored:
            self.invalidate_finding_caches(entity_id)
        return restored

    def _undo_deleted_where(self, entity_id: str, where: str, params: tuple) -> int:
        """Nimmt Markierungen zurück, die `where` trifft, und führt deleted_count
        im selben Schritt nach — dieselbe Buchführung wie undo_last_deleted_batch()."""
        with self._lock, self._conn:
            self._remember_undone(entity_id, where, params)
            cursor = self._conn.execute(
                f"DELETE FROM deleted_points WHERE entity_id = ? AND {where}", (entity_id, *params)
            )
            self._conn.execute(
                "UPDATE entities SET deleted_count = deleted_count - ? WHERE entity_id = ?",
                (cursor.rowcount, entity_id),
            )
            restored = cursor.rowcount
        if restored:
            self.invalidate_finding_caches(entity_id)
        return restored

    def undo_deleted_ids(self, entity_id: str, ids: list[int]) -> int:
        """Nimmt einzelne Markierungen zurück (deleted_points.id, nicht der
        Zeitstempel: bei Duplikaten mit gleichem Zeitstempel trifft das genau die
        gewählte Markierung). In Stücken, damit die Zahl der Platzhalter nie an
        eine SQLite-Grenze stößt."""
        restored = 0
        for start in range(0, len(ids), 500):
            chunk = [int(i) for i in ids[start:start + 500]]
            restored += self._undo_deleted_where(
                entity_id, f"id IN ({','.join('?' * len(chunk))})", tuple(chunk)
            )
        return restored

    def undo_deleted_batch(self, entity_id: str, deleted_at: float) -> int:
        """Nimmt EINE bestimmte Charge zurück (gleicher deleted_at-Wert), nicht nur
        die jüngste wie undo_last_deleted_batch()."""
        return self._undo_deleted_where(entity_id, "deleted_at = ?", (deleted_at,))

    def undo_all_deleted(self, entity_id: str) -> int:
        """Nimmt alle Markierungen einer Entität zurück."""
        return self._undo_deleted_where(entity_id, "1 = 1", ())

    def count_deleted_by_batch(self, entity_id: str, deleted_ats: list[float]) -> dict[float, int]:
        """Größe der angegebenen Chargen (deleted_at -> Anzahl Markierungen) — nur
        für die Chargen, die eine Seite der Markiert-Ansicht gerade zeigt."""
        if not deleted_ats:
            return {}
        with self._lock, self._conn:
            rows = self._conn.execute(
                f"SELECT deleted_at, COUNT(*) AS n FROM deleted_points WHERE entity_id = ? "
                f"AND deleted_at IN ({','.join('?' * len(deleted_ats))}) GROUP BY deleted_at",
                (entity_id, *deleted_ats),
            ).fetchall()
            return {row["deleted_at"]: row["n"] for row in rows}

    def last_deleted_batch_size(self, entity_id: str) -> int:
        """Größe der zuletzt gelöschten Charge — für den Knopf „Letzte Löschung rückgängig (N Werte)“. Zählt in SQL
        statt alle Zeitstempel der Charge zu laden (eine Sammelaktion markiert Zehntausende)."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM deleted_points WHERE entity_id = ? AND deleted_at = "
                "(SELECT MAX(deleted_at) FROM deleted_points WHERE entity_id = ?)",
                (entity_id, entity_id),
            ).fetchone()
        return int(row["n"]) if row else 0

    def last_deleted_at(self, entity_id: str) -> float | None:
        """deleted_at der jüngsten Charge (None, wenn nichts markiert ist) — die
        Kennung, die die "Rückgängig"-Vorschau dem Bestätigen mitgibt, damit
        genau diese Charge zurückgenommen wird."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT MAX(deleted_at) AS latest FROM deleted_points WHERE entity_id = ?",
                (entity_id,),
            ).fetchone()
        return row["latest"] if row else None

    def get_last_deleted_batch(self, entity_id: str) -> list[float]:
        """Zeitstempel der zuletzt gelöschten Charge (gleicher deleted_at-Wert),
        OHNE etwas zu ändern — für die "Rückgängig"-Vorschau (zeigt, was der
        Undo-Button wiederherstellen würde) und um den Button nur zu aktivieren,
        wenn es überhaupt etwas rückgängig zu machen gibt."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT MAX(deleted_at) AS latest FROM deleted_points WHERE entity_id = ?",
                (entity_id,),
            ).fetchone()
            latest = row["latest"] if row else None
            if latest is None:
                return []
            rows = self._conn.execute(
                "SELECT ts FROM deleted_points WHERE entity_id = ? AND deleted_at = ?",
                (entity_id, latest),
            ).fetchall()
            return [r["ts"] for r in rows]

    def get_deleted_counts(self, entity_id: str, start_ts: float, end_ts: float) -> DeletedCounts:
        """Wie viele Vorkommen je Zeitstempel als gelöscht markiert sind — bei
        einem normalen (nicht doppelten) Zeitstempel ist das 0 oder 1, bei einem
        Duplikat kann es 1 sein (nur eines der beiden Vorkommen gelöscht) oder 2
        (beide). filter_deleted_occurrences() nutzt das, um gezielt nur so viele
        Zeilen wie markiert auszufiltern, nicht automatisch alle."""
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT ts, COUNT(*) AS n, COUNT(value) AS known FROM deleted_points "
                "WHERE entity_id = ? AND ts >= ? AND ts < ? GROUP BY ts",
                (entity_id, start_ts, end_ts),
            ).fetchall()
            values = self._values_of_marks(rows, "AND ts >= ? AND ts < ?", (entity_id, start_ts, end_ts))
            return DeletedCounts(((row["ts"], row["n"]) for row in rows), values)

    def _values_of_marks(self, grouped, extra_where: str, params: tuple) -> dict[float, list[float]]:
        """Werte der Markierungen, die ihn kennen — nur gelesen, wenn es überhaupt welche gibt (der Regelfall
        sind Markierungen ohne Wert, dann bleibt es bei der einen Abfrage)."""
        if not any(row["known"] for row in grouped):
            return {}
        result: dict[float, list[float]] = {}
        for row in self._conn.execute(
            f"SELECT ts, value FROM deleted_points WHERE entity_id = ? {extra_where} AND value IS NOT NULL ORDER BY id",
            params,
        ):
            result.setdefault(row["ts"], []).append(row["value"])
        return result

    def get_deleted_points_count(self) -> int:
        """Gesamtzahl weich gelöschter Vorkommen über alle Entitäten — für die
        Speicherplatz-Einstellung (Konzept, "Offene Punkte": kein Purge-Job)."""
        with self._lock, self._conn:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM deleted_points").fetchone()
            return row["n"]

    def get_deleted_points_by_entity(self, search: str = "") -> list[dict]:
        """Aufschlüsselung der zur Löschung markierten Vorkommen je Entität
        (nur Entitäten mit mindestens einem markierten Vorkommen) — für die
        Statistik-Übersicht, damit sichtbar wird WELCHE Entitäten betroffen
        sind, nicht nur die archiv-weite Summe (siehe get_deleted_points_count),
        UND für die erste Ebene der "Markierte Datensätze"-Detailansicht
        (Housekeeping → Speicherplatz), deren Suchfeld hier landet. Die zweite
        Ebene (einzelne Markierungen EINER Entität) liefert
        list_deleted_points_for_entity()."""
        search = search.strip().lower()
        pattern = f"%{search}%"
        where = """
            WHERE (? = '' OR lower(d.entity_id) LIKE ?
                   OR lower(COALESCE(e.friendly_name, '')) LIKE ?
                   OR lower(COALESCE(e.custom_name, '')) LIKE ?)
        """
        with self._lock, self._conn:
            rows = self._conn.execute(
                f"""
                SELECT d.entity_id AS entity_id,
                       COALESCE(e.custom_name, e.friendly_name) AS friendly_name,
                       COUNT(*) AS n,
                       MAX(d.deleted_at) AS last_deleted_at
                FROM deleted_points d
                LEFT JOIN entities e ON e.entity_id = d.entity_id
                {where}
                GROUP BY d.entity_id
                ORDER BY n DESC, d.entity_id ASC
                """,
                (search, pattern, pattern, pattern),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_deleted_points_for_entity(
        self, entity_id: str, *, page: int = 1, page_size: int = 50
    ) -> dict:
        """Wie list_deleted_points(), aber auf eine einzelne Entität
        eingeschränkt (kein Suchfeld nötig) — die zweite Ebene der "Markierte
        Datensätze"-Detailansicht, aufgerufen nach einem Klick auf eine
        Entität aus get_deleted_points_by_entity()."""
        page_size = max(10, min(int(page_size), 200))
        with self._lock, self._conn:
            total = self._conn.execute(
                "SELECT COUNT(*) AS n FROM deleted_points WHERE entity_id = ?", (entity_id,)
            ).fetchone()["n"]
            total_pages = max(1, -(-total // page_size))
            page = max(1, min(int(page), total_pages))
            offset = (page - 1) * page_size
            rows = self._conn.execute(
                """
                SELECT id, ts, deleted_at FROM deleted_points
                WHERE entity_id = ?
                ORDER BY deleted_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (entity_id, page_size, offset),
            ).fetchall()
        return {
            "rows": [dict(row) for row in rows],
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total": total,
                "total_pages": total_pages,
                "start": offset + 1 if total else 0,
                "end": min(offset + page_size, total),
            },
        }

    def get_deleted_counts_for_entity(self, entity_id: str, older_than: float | None = None) -> DeletedCounts:
        """Wie get_deleted_counts(), aber ohne Zeitfenster — für den Purge, der
        alle gelöschten Vorkommen einer Entität sehen muss, nicht nur die in
        einem bestimmten Anzeige-Zeitraum.

        ``older_than`` filtert zusätzlich auf deleted_at (wann eine Zeile zur
        Löschung markiert wurde, nicht ihr eigener Zeitstempel) — für die
        automatische Bereinigung (background.py), die nur Markierungen
        anfasst, die das eingestellte Mindestalter schon erreicht haben. Der
        manuelle Purge lässt older_than weg und sieht wie bisher alles."""
        with self._lock, self._conn:
            if older_than is None:
                rows = self._conn.execute(
                    "SELECT ts, COUNT(*) AS n, COUNT(value) AS known FROM deleted_points WHERE entity_id = ? "
                    "GROUP BY ts",
                    (entity_id,),
                ).fetchall()
                values = self._values_of_marks(rows, "", (entity_id,))
            else:
                rows = self._conn.execute(
                    "SELECT ts, COUNT(*) AS n, COUNT(value) AS known FROM deleted_points "
                    "WHERE entity_id = ? AND deleted_at <= ? GROUP BY ts",
                    (entity_id, older_than),
                ).fetchall()
                values = self._values_of_marks(rows, "AND deleted_at <= ?", (entity_id, older_than))
            return DeletedCounts(((row["ts"], row["n"]) for row in rows), values)

    def remove_deleted_points(
        self, entity_id: str, timestamps: list[float], *, older_than: float | None = None
    ) -> None:
        """Entfernt je einen deleted_points-Eintrag pro Zeitstempel in timestamps
        (mehrfaches Vorkommen in der Liste entfernt entsprechend mehrere Einträge)
        — aufgerufen NACHDEM diese Vorkommen tatsächlich physisch aus dem Hot
        Buffer entfernt wurden (purge_hot_buffer() in cleanup.py), sie brauchen
        dann keine Soft-Delete-Filterung mehr.

        ``older_than`` (siehe get_deleted_counts_for_entity()) trifft mit
        ORDER BY deleted_at ASC gezielt die ÄLTESTE noch offene Markierung
        dieses Zeitstempels — kommt derselbe ts mehrfach vor (Duplikate,
        unterschiedlich alt markiert), bleiben die jüngeren bis zum nächsten
        Lauf unangetastet, statt dass eine willkürliche von ihnen mitgeht."""
        with self._lock, self._conn:
            self._remove_deleted_points_in_transaction(entity_id, timestamps, older_than)

    def _remove_deleted_points_in_transaction(
        self, entity_id: str, timestamps: list[float], older_than: float | None
    ) -> None:
        removed = 0
        for ts in timestamps:
            if older_than is None:
                row = self._conn.execute(
                    "SELECT id FROM deleted_points WHERE entity_id = ? AND ts = ? LIMIT 1",
                    (entity_id, ts),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT id FROM deleted_points WHERE entity_id = ? AND ts = ? AND deleted_at <= ? "
                    "ORDER BY deleted_at ASC LIMIT 1",
                    (entity_id, ts, older_than),
                ).fetchone()
            if row:
                self._conn.execute("DELETE FROM deleted_points WHERE id = ?", (row["id"],))
                removed += 1
        if removed:
            self._conn.execute(
                "UPDATE entities SET deleted_count = deleted_count - ? WHERE entity_id = ?",
                (removed, entity_id),
            )

    def apply_archive_purge(
        self, entity_id: str, rows_removed: int, size_delta: int, timestamps: list[float],
        older_than: float | None, token: str,
    ) -> bool:
        """Zieht nach dem Ersetzen einer Archivdatei Zeilenzahl, Größe und Markierungen in EINER Transaktion nach
        und hält ``token`` fest. Gibt False zurück, wenn dieser Purge schon verbucht ist (Wiederholung nach einem
        Absturz, siehe cleanup.finish_interrupted_purges)."""
        key = f"archive_purge_applied:{token}"
        with self._lock, self._conn:
            if self._conn.execute("SELECT 1 FROM settings WHERE key = ?", (key,)).fetchone():
                return False
            self._conn.execute(
                "UPDATE entities SET row_count = row_count + ?, size_bytes = size_bytes + ?, updated_at = ? "
                "WHERE entity_id = ?",
                (-rows_removed, size_delta, time.time(), entity_id),
            )
            self._remove_deleted_points_in_transaction(entity_id, timestamps, older_than)
            self._conn.execute("INSERT INTO settings (key, value) VALUES (?, '1')", (key,))
        return True

    def forget_archive_purge(self, token: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM settings WHERE key = ?", (f"archive_purge_applied:{token}",))

    def get_compacted_month(self, entity_id: str, year: int, month: int) -> sqlite3.Row | None:
        """Marker eines bereits verdichteten Monats, oder None. Grundlage für
        den Schutz vor doppelter Verdichtung (siehe compact_raw_values()) und
        dafür, dass rebuild_entity_rollups() diesen Monat nicht still aus den
        jetzt gröberen Rohdaten neu berechnet."""
        with self._lock, self._conn:
            return self._conn.execute(
                "SELECT * FROM compacted_months WHERE entity_id = ? AND year = ? AND month = ?",
                (entity_id, year, month),
            ).fetchone()

    def set_compacted_month(self, entity_id: str, year: int, month: int, target_resolution: str, compacted_at: float) -> None:
        """Setzt/überschreibt den Verdichtet-Marker eines Monats — ein
        UPSERT, weil Zähler-Monate (anders als Standard) erneut auf ein
        gröberes Ziel verdichtet werden dürfen (siehe compact_raw_values())."""
        with self._lock, self._conn:
            self._conn.execute(
                """INSERT INTO compacted_months (entity_id, year, month, target_resolution, compacted_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT (entity_id, year, month)
                   DO UPDATE SET target_resolution = excluded.target_resolution, compacted_at = excluded.compacted_at""",
                (entity_id, year, month, target_resolution, compacted_at),
            )

    def list_all_compacted_months(self) -> list[sqlite3.Row]:
        """Alle Verdichtet-Marker über alle Entitäten — für den einmaligen
        Nachzieh-Lauf, der bei bereits verdichteten Monaten verwaiste
        deleted_points-Markierungen aufräumt (siehe cleanup.
        remove_deleted_points_for_already_compacted_months())."""
        with self._lock, self._conn:
            return self._conn.execute("SELECT * FROM compacted_months").fetchall()

    def recent_lock_busy_events(self, window_seconds: float = _BUSY_EVENTS_WINDOW_SECONDS) -> int:
        """Anzahl IndexBusy-Vorkommen (Lock-Timeout) innerhalb der letzten
        window_seconds — für die Meldung "kurzzeitige Datenbank-Überlastung"
        (notices.py). Kein eigenes Lock nötig: liest nur self._lock's
        eigene, threadsichere deque, fasst self._conn nicht an."""
        return self._lock.recent_busy_events(window_seconds)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        # Alle je Thread über _read_conn() geöffneten Lese-Connections
        # mitschließen — sonst blieben sie als offene Dateihandles auf
        # index.sqlite zurück, unsichtbar für den Aufrufer dieser Methode.
        with self._read_conns_registry_lock:
            for _thread, conn in self._read_conns:
                conn.close()
            self._read_conns.clear()
