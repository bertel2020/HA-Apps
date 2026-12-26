"""Menschenlesbare Darstellung für die Entitäten-Tabelle (Konzept Abschnitt 03)."""

from __future__ import annotations

import math
from datetime import datetime
from zoneinfo import ZoneInfo

from . import formats
from .i18n import N_, tr, trn


def entity_display_name(entity_id: str, friendly_name: str | None, custom_name: str | None = None) -> str:
    """App-eigener Anzeigename: custom_name (falls gesetzt) > HA friendly_name >
    entity_id. Der HA friendly_name und die entity_id selbst bleiben unverändert
    abrufbar (z. B. für Tooltips) — diese Funktion bestimmt nur, was in Listen,
    Dropdowns und Kachel-/Legendenbeschriftungen als Name erscheint."""
    return custom_name or friendly_name or entity_id


def format_size(size_bytes: int) -> str:
    if size_bytes <= 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size_bytes)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{format_int(int(value))} {unit}"
            return f"{_localize_number_text(f'{value:.1f}')} {unit}"
        value /= 1024
    return f"{_localize_number_text(f'{value:.1f}')} TB"  # unreachable, beruhigt nur Type-Checker


def format_day_month_timestamp(ts: float | None, tz: ZoneInfo) -> str:
    """Tag und Monat im Format der Oberfläche (``07.10.`` / ``07/10`` / ``10/07``). Statt
    ``format_timestamp(...)[:6]``: das schnitt im englischen Format den Schrägstrich ab (``07/10/``)."""
    if ts is None:
        return "—"
    try:
        return formats.format_day_month(datetime.fromtimestamp(ts, tz))
    except (ValueError, OverflowError, OSError):  # unsinniger Zeitstempel: Strich statt Fehlerseite
        return "—"


def iso_day(ts: float | None, tz: ZoneInfo) -> str | None:
    """Kalendertag ``JJJJ-MM-TT`` zu einem Zeitstempel; ``None`` ohne Zeitstempel oder wenn er nicht darstellbar ist."""
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d")
    except (ValueError, OverflowError, OSError):
        return None


def format_datetime_ts(ts: float, tz: ZoneInfo, *, seconds: bool = False, comma: bool = False) -> str:
    """Datum und Uhrzeit zu einem Zeitstempel; „—“, wenn er nicht darstellbar ist."""
    try:
        return formats.format_datetime(datetime.fromtimestamp(ts, tz), seconds=seconds, comma=comma)
    except (ValueError, OverflowError, OSError):
        return "—"


def format_timestamp(ts: float | None, tz: ZoneInfo) -> str:
    """tz explizit statt UTC (time.gmtime) — sonst kann das angezeigte Datum bei
    Zeitstempeln nahe Mitternacht vom tatsächlichen lokalen Kalendertag abweichen
    (z. B. 00:32 Europe/Berlin ist noch der Vortag in UTC), inkonsistent zu allen
    anderen Kalendergrenzen in der App (Konzept Abschnitt 05), die konsequent die
    konfigurierte Zeitzone verwenden."""
    if ts is None:
        return "—"
    try:
        return formats.format_date(datetime.fromtimestamp(ts, tz))
    except (ValueError, OverflowError, OSError):  # unsinniger Zeitstempel: Strich statt Fehlerseite
        return "—"


def format_time(ts: float | None, tz: ZoneInfo) -> str:
    """Uhrzeit-Gegenstück zu format_timestamp — für die Entitäten-Übersicht
    (Konzept Abschnitt 03), die Datum und Uhrzeit getrennt darstellt (Uhrzeit
    kleiner, unter dem Datum) statt beides in einer Zeile."""
    if ts is None:
        return ""
    try:
        return formats.format_clock(datetime.fromtimestamp(ts, tz), seconds=True)
    except (ValueError, OverflowError, OSError):  # unsinniger Zeitstempel: leer statt Fehlerseite
        return ""


def format_time_short(ts: float | None, tz: ZoneInfo) -> str:
    """Uhrzeit ohne Sekunden im Format der Oberfläche (``08:41`` / ``8:41 AM``). Statt ``format_time(...)[:5]``: Das schnitt
    im englischen Format ``8:41 AM`` auf ``8:41 `` ab (Code-Review B-N16)."""
    if ts is None:
        return ""
    return formats.format_clock(datetime.fromtimestamp(ts, tz), seconds=False)


def format_uptime(seconds: float) -> str:
    """Kompakte Laufzeit-Anzeige ("3 Tage 4 Std.", "45 Min.", "12 Sek.") für
    die Prozess-Laufzeit in "Über Zeitarchiv" — höchstens zwei Einheiten,
    dieselbe Kompakt-Idee wie NumberFormat.fmtDuration() auf der JS-Seite
    (static/js/number-format.js, dort für Schalter-Einschaltdauer), hier
    zusätzlich mit einer Tage-Stufe für mehrtägige Laufzeiten."""
    total = max(0, round(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        day_text = trn("{n} Tag", "{n} Tage", days, n=days)
        return f"{day_text} {tr('{n} Std.', n=hours)}" if hours else day_text
    if hours:
        return f"{tr('{n} Std.', n=hours)} {tr('{n} Min.', n=minutes)}" if minutes else tr("{n} Std.", n=hours)
    if minutes:
        return tr("{n} Min.", n=minutes)
    return tr("{n} Sek.", n=secs)


# Zahlenformat der Oberfläche: Trennzeichen kommen aus formats.FORMATS, das Format aus der
# laufenden Anfrage (formats.current_format — Einstellung "regional_format", sonst Browser).
# Dasselbe Prinzip wie auf der JS-Seite (static/js/number-format.js, window.ZA_FORMAT).


def _group_thousands(int_text: str, sep: str) -> str:
    negative = int_text.startswith("-")
    digits = int_text[1:] if negative else int_text
    groups = []
    while len(digits) > 3:
        groups.insert(0, digits[-3:])
        digits = digits[:-3]
    groups.insert(0, digits)
    grouped = sep.join(groups)
    return f"-{grouped}" if negative else grouped


def _localize_number_text(text: str, locale: str | None = None) -> str:
    """Wandelt einen Punkt-Dezimal-String (z. B. "1234.5") ins Oberflächen-
    format des angegebenen locale (Standard: das der laufenden Anfrage) um,
    inkl. Tausendergruppierung."""
    seps = formats.number_separators(locale)
    int_part, _, frac_part = text.partition(".")
    grouped = _group_thousands(int_part, seps["thousands"])
    return f"{grouped}{seps['decimal']}{frac_part}" if frac_part else grouped


def format_int(value: int, signed: bool = False) -> str:
    """Tausendergruppierte Ganzzahl im aktuellen Oberflächenformat
    (formats.current_format) — für Zeilen-/Datensatzzähler u. Ä. in der GUI.
    signed=True erzwingt ein führendes "+" bei positiven Werten (z. B. für
    eine Differenzanzeige "+42" / "-15"), wie Pythons eigenes "{:+}"."""
    value = int(value)
    text = _localize_number_text(str(value))
    if signed and value >= 0:
        text = f"+{text}"
    return text


def format_value(value: float, decimals: int | None = None) -> str:
    """decimals=None (Standard/"Automatisch"): bis zu 3 Nachkommastellen (bei Beträgen unter 0,1 vier
    signifikante Stellen, siehe unten), aber
    überflüssige Nullen abgeschnitten — ein ganzzahliger Rohwert (z. B. 4 W) zeigt
    "4" statt "4.000", während ein echter Nachkommawert (z. B. 21.437 °C oder ein
    Zähler-Rohwert wie 6403.06) lesbar bleibt statt auf eine feste
    Nachkommastellenzahl aufgefüllt zu werden. Mit explizitem decimals (pro
    Entität konfigurierbar, Konzept Abschnitt 03) wird stattdessen immer genau
    auf diese Anzahl gerundet/aufgefüllt — auch wenn das Nullen anhängt.
    Ergebnis im Oberflächenformat (formats.current_format), inkl. Tausendergruppierung."""
    if decimals is not None:
        text = f"{value:.{decimals}f}"
    else:
        # Unter 0,1 reichen drei Stellen nicht für eine lesbare Zahl (ein Preis von 0,0796 €/kWh
        # erschien als „0,08“): dort vier signifikante Stellen, höchstens sechs Nachkommastellen.
        digits = 3
        if value and abs(value) < 0.1:
            digits = min(6, 3 - math.floor(math.log10(abs(value))))
        text = f"{value:.{digits}f}".rstrip("0").rstrip(".")
        if not text or text in ("-", ""):
            text = "0"
    return _localize_number_text(text)


def parse_localized_number(text: str, locale: str | None = None) -> float:
    """Gegenstück zu format_value()/format_int() für Freitext-Zahleneingaben im
    Oberflächenformat (z. B. ein vom Nutzer getippter Umrechnungsfaktor beim
    Symcon-Import) — Dezimal-/Tausendertrennzeichen kommen aus formats.FORMATS
    (Format der laufenden Anfrage). Dasselbe Prinzip wie NumberFormat.parse() auf der JS-Seite
    (static/js/number-format.js)."""
    seps = formats.number_separators(locale)
    normalized = text.strip()
    if seps["thousands"]:
        normalized = normalized.replace(seps["thousands"], "")
    if seps["decimal"] != ".":
        normalized = normalized.replace(seps["decimal"], ".")
    return float(normalized)


def decimals_to_int(value: str | None) -> int | None:
    """Wandelt den gespeicherten decimals-String ("auto" oder eine Ziffer) in den
    Parameter für format_value um."""
    if value is None or value == "auto":
        return None
    try:
        return int(value)
    except ValueError:
        return None


# Anzeige-Übersetzungen für die intern (englisch) gespeicherten Werte — die
# gespeicherten Werte selbst bleiben stabile Schlüssel (Sortierung, Filter-URLs,
# interne Logik in rollup.py/query.py), nur die Darstellung wird eingedeutscht.
TYPE_LABELS = {"standard": N_("Standard"), "counter": N_("Zähler"), "switch": N_("Schalter"), "state": N_("Zustand")}
RESOLUTION_LABELS = {
    "raw": N_("Rohdaten"),
    "30s": N_("30 Sek."),
    "1min": N_("1 Min."),
    "5min": N_("5 Min."),
    "15min": N_("15 Min."),
    "1h": N_("1 Std."),
}
COMPACT_TARGET_LABELS = {
    "off": N_("Aus"),
    "30s": N_("30 Sek."),
    "1min": N_("1 Min."),
    "5min": N_("5 Min."),
    "15min": N_("15 Min."),
    "1h": N_("1 Std."),
}
# Housekeeping → Verdichten: globaler Schalter für die automatische
# (Wartungsplaner-)Verdichtung, standardmäßig AUS — anders als die manuelle
# Aktion (immer verfügbar) greift die Automatik erst nach bewusster Aktivierung
# in fremde, bereits archivierte Daten ein.
COMPACT_AUTO_LABELS = {"off": N_("Aus"), "on": N_("An")}
DEFAULT_COMPACT_AUTO_ENABLED = "off"
# Wie lange ein archivierter Monat unangetastet bleibt, bevor die Automatik
# ihn verdichtet — siehe compact_raw_values()/background.py.
COMPACT_MIN_AGE_MONTHS_LABELS = {"3": N_("3 Monate"), "6": N_("6 Monate"), "12": N_("12 Monate")}
DEFAULT_COMPACT_MIN_AGE_MONTHS = "3"
# Housekeeping → Speicherplatz: globaler Schalter für die automatische
# (Wartungsplaner-)Bereinigung, standardmäßig AUS — dasselbe Muster wie bei
# der Verdichten-Automatik oben.
PURGE_AUTO_LABELS = {"off": N_("Aus"), "on": "An"}
DEFAULT_PURGE_AUTO_ENABLED = "off"
# Housekeeping → Duplikate: Schalter „Duplikate automatisch entfernen“ (duplicates_auto.py), standardmäßig AUS.
# "identical" entfernt nur Zeilen mit gleichem Zeitstempel UND gleichem Wert, "all" lässt je Zeitstempel den
# größten Wert stehen (wie der Knopf auf der Bereinigungsseite).
DEFAULT_DUPLICATES_AUTO_ENABLED = "off"
DUPLICATES_AUTO_MODES = {"identical": N_("Nur bei gleichem Wert"), "all": N_("Auch bei abweichenden Werten")}
DEFAULT_DUPLICATES_AUTO_MODE = "identical"
# Wie lange eine Löschmarkierung (deleted_points.deleted_at) unangetastet
# bleibt, bevor die Automatik sie physisch entfernt — in Tagen statt Monaten
# wie beim Verdichten-Pendant, weil "Rückgängig" (undo_last_deleted_batch())
# nur die zuletzt markierte Charge zurückholen kann und dafür ein kurzes statt
# ein monatelanges Zeitfenster braucht. Siehe purge_hot_buffer()/
# purge_archived_months() (cleanup.py) und background.py.
PURGE_MIN_AGE_DAYS_LABELS = {"7": N_("1 Woche"), "14": N_("2 Wochen"), "30": N_("1 Monat"), "90": N_("3 Monate")}
DEFAULT_PURGE_MIN_AGE_DAYS = "30"
RETENTION_LABELS = {
    "unlimited": N_("Unbegrenzt"),
    "30d": N_("30 Tage"),
    "90d": N_("90 Tage"),
    "365d": N_("365 Tage"),
    "2y": N_("2 Jahre"),
    "5y": N_("5 Jahre"),
}
DECIMALS_LABELS = {
    "auto": N_("Automatisch"),
    "0": N_("0 Nachkommastellen"),
    "1": N_("1 Nachkommastelle"),
    "2": N_("2 Nachkommastellen"),
    "3": N_("3 Nachkommastellen"),
    "4": N_("4 Nachkommastellen"),
}
VALUE_FILTER_LABELS = {
    "off": N_("Aus"),
    "decimals": N_("Gleiche gerundete Werte filtern"),
}
# Art der Erfassung eines Zählers (storage/manual_reading.py).
CAPTURE_MODE_LABELS = {
    "live": N_("Laufend erfasst"),
    "manual": N_("Manuell abgelesen"),
}


def reading_days_label(days: int) -> str:
    """Frist, bis zu der eine Ablesung zum Vormonat zählt."""
    return tr("Bis zum {day}.", day=days)


# Lebenszeichen des Wertänderungsfilters: dieselben Schlüssel (Minuten) und
# Texte wie die Lücken-Erkennung, damit die Empfehlung genau auf einer Stufe landet.
VALUE_FILTER_HEARTBEAT_LABELS = {
    "60": N_("1 Stunde"),
    "180": N_("3 Stunden"),
    "360": N_("6 Stunden"),
    "720": N_("12 Stunden"),
    "1440": N_("24 Stunden"),
}
IGNORE_VALUES_LABELS = {
    "off": N_("Aus"),
    "on": N_("Ein"),
}
GAP_THRESHOLD_LABELS = {
    "1": N_("1 Minute"),
    "5": N_("5 Minuten"),
    "15": N_("15 Minuten"),
    "30": N_("30 Minuten"),
    "60": N_("1 Stunde"),
    "180": N_("3 Stunden"),
    "360": N_("6 Stunden"),
    "720": N_("12 Stunden"),
    "1440": N_("24 Stunden"),
    "off": N_("Aus"),
}
DISPLAY_MODE_LABELS = {
    "onoff": N_("AN/AUS (Rohwert)"),
    "time": N_("Zeit (Dauer)"),
    # Einschaltvorgänge (ROADMAP 1.74): Standard der Entitätsseite, des Chart-Editors, der Kacheln und der Karte.
    "count": N_("Anzahl (Einschaltvorgänge)"),
    "both": N_("Zeit und Anzahl"),
}
# Vielfache des für die Entität Üblichen, nicht Prozent eines Werts — die
# Begründung steht in storage/cleanup.py (OutlierDetector). Die Schlüssel sind
# zugleich die gespeicherten Werte; die alte Prozent-Leiter (5/10/25) wird
# beim Start einmalig darauf abgebildet (index._migrate()).
OUTLIER_THRESHOLD_LABELS = {
    "10": "10×",
    "20": "20×",
    "50": "50×",
    "100": "100×",
    "off": N_("Aus"),
}
# Warum die Ausreißer-Erkennung für diesen Typ nicht angeboten wird — die
# Bedingung selbst steht als outlier_detection_applies() in storage/index.py.
# Der Text nennt den Grund aus Nutzersicht, nicht die Formel: entscheidend ist,
# dass das Feld nicht ohne Erklärung ausgegraut dasteht.
OUTLIER_BLOCKED_REASONS = {
    "switch": (
        N_("Für Schalter nicht verfügbar: Bei Werten, die nur AN oder AUS sein können, gibt es keine übliche Schwankung, an der sich ein Vielfaches messen ließe — die Erkennung würde nie etwas markieren.")
    ),
    "state": (
        N_("Für Zustände nicht verfügbar: Ein Zustand wie „Heizen“ oder „Saugen“ ist kein Messwert, an dem sich ein Vielfaches messen ließe.")
    ),
}
# Warum die Auflösung für diesen Typ fest auf "Rohdaten" steht — die Bedingung
# selbst steht in main.py (update_entity_config). Anders als bei
# OUTLIER_BLOCKED_REASONS kein reines "würde nichts bringen": ein Zeitfenster
# könnte hier einen echten Zustandswechsel verwerfen, deshalb ist das Feld
# nicht nur wirkungslos, sondern potenziell irreführend.
RESOLUTION_BLOCKED_REASONS = {
    "switch": (
        N_("Für Schalter fest auf „Rohdaten“: Ein Zeitfenster könnte sonst einen echten Zustandswechsel (AN/AUS) verwerfen.")
    ),
    "state": (
        N_("Für Zustände fest auf „Rohdaten“: Ein Zeitfenster könnte sonst einen echten Zustandswechsel verwerfen.")
    ),
}
# Aus demselben Grund wie RESOLUTION_BLOCKED_REASONS: eine rückwirkende
# Verdichtung könnte einen echten Zustandswechsel wegkomprimieren.
COMPACT_TARGET_BLOCKED_REASONS = {
    "switch": (
        N_("Für Schalter nicht verfügbar: Eine rückwirkende Verdichtung könnte einen echten Zustandswechsel (AN/AUS) wegkomprimieren.")
    ),
    "state": (
        N_("Für Zustände nicht verfügbar: Eine rückwirkende Verdichtung könnte einen echten Zustandswechsel wegkomprimieren.")
    ),
}
BACKUP_SCHEDULE_LABELS = {
    "off": N_("Aus"),
    "daily": N_("Täglich"),
    "weekly": N_("Wöchentlich"),
}
# Demo-Modus (DEMO_MODUS_PLAN.md) — bewusst ein Intervall statt eines
# Kalendertermins wie bei BACKUP_SCHEDULE_LABELS: "alle 15 Minuten" statt
# "einmal nachts", siehe app.demo_mode.DEMO_APPEND_INTERVAL_SECONDS für die
# zugehörigen Sekundenwerte.
DEMO_APPEND_INTERVAL_LABELS = {
    "off": N_("Aus"),
    "5m": N_("Alle 5 Minuten"),
    "15m": N_("Alle 15 Minuten"),
    "30m": N_("Alle 30 Minuten"),
    "60m": N_("Stündlich"),
}
BACKUP_KEEP_COUNT_LABELS = {
    "unlimited": N_("Unbegrenzt"),
    "1": "1",
    "3": "3",
    "5": "5",
    "10": "10",
    "20": "20",
}
# Die Schlüssel bleiben stabil, damit gespeicherte Auswahlen ohne Datenmigration
# gültig bleiben. Die vormaligen Randstufen "0" (Kleiner) und "4" (Größer) sind
# entfallen; main.py bildet sie über LEGACY_FONT_SCALE auf die nächstgelegene
# verbliebene Stufe ab. Faktoren und Begründung siehe FONT_SCALE dort.
FONT_SCALE_LABELS = {
    "1": N_("Klein"),
    "2": N_("Normal"),
    "3": N_("Groß"),
}


def format_type(value: str) -> str:
    return TYPE_LABELS.get(value, value)


def format_resolution(value: str) -> str:
    return RESOLUTION_LABELS.get(value, value)


def format_retention(value: str) -> str:
    return RETENTION_LABELS.get(value, value)


def format_compact_target(value: str) -> str:
    return COMPACT_TARGET_LABELS.get(value, value)
