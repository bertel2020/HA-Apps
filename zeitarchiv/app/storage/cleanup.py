"""Bereinigungs-Werkzeug: Rohdaten lesen, Ausreißer/Lücken/Duplikate/Wiederholungen/
Zählerrückgänge markieren,
nie destruktiv löschen (Konzept Abschnitt 04).

Löschen ist ein Soft-Delete über index.deleted_points — Zeitstempel werden aus
allen Ansichten rausgefiltert. Ein Purge (purge_hot_buffer() für den
laufenden Monat, purge_archived_months() für bereits archivierte Monate)
entfernt sie danach auch physisch — per Klick in den Einstellungen, oder
automatisch im Hintergrund ab einem eingestellten Mindestalter der Markierung
(``older_than``, standardmäßig aus, siehe background.py).
"""

from __future__ import annotations

from ..i18n import tr

import heapq
import itertools
import json
import math
import uuid
import statistics
import time
from collections import deque
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .. import formats
from ..formatting import decimals_to_int, format_value
from .. import gap_recommendation
from . import hotbuffer, rollup, timing, write_priority
from . import resolution as resolution_mod
from .hot_cache import CompactHotRows
from .hotbuffer import append as hot_append
from .hotbuffer import hot_path, iter_records, month_key, read_rows
from .atomic import write_archive_table, write_file_atomically
from .rotate import archive_is_sorted
from .index import (
    MIN_RECEIVE_GAP_SECONDS,
    gap_method,
    DeletedCounts, Index, deleted_values_of, filter_deleted_occurrences, marked_positions, resolution_seconds,
    should_accept_value,
)
from .paths import entity_dir, parquet_files


def _format_val(value: float, decimals: str) -> str:
    return format_value(value, decimals_to_int(decimals))


def _format_ts(ts: float, tz: ZoneInfo) -> str:
    return formats.format_datetime(datetime.fromtimestamp(ts, tz))


def _months_between(start_ts: float, end_ts: float, tz: ZoneInfo) -> list[tuple[int, int]]:
    start = datetime.fromtimestamp(start_ts, tz).replace(day=1)
    end = datetime.fromtimestamp(end_ts, tz)
    months = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def list_raw_rows(
    data_dir: Path,
    index: Index,
    entity_id: str,
    start_ts: float,
    end_ts: float,
    tz: ZoneInfo,
    now: datetime | None = None,
    max_rows: int | None = None,
) -> list[tuple[float, float]]:
    """Liest alle Rohwerte im Zeitfenster aus Hot Buffer + Archiv, ohne soft-gelöschte.

    `now` ist injizierbar (wie in query.py) statt datetime.now() fest zu verdrahten —
    hält die Funktion ohne Zeitreise-Tricks testbar."""
    return list(
        iter_raw_rows(
            data_dir, index, entity_id, start_ts, end_ts, tz,
            now=now, max_rows=max_rows
        )
    )


#: So viele Zeilen vor einem Zeitraum gehen in die Erkennung ein, höchstens aus diesen Tagen davor.
CONTEXT_MAX_ROWS = 200
CONTEXT_LOOKBACK_SECONDS = 3 * 86400


def rows_around(
    data_dir: Path, index: Index, entity_id: str, start_ts: float, end_ts: float, tz: ZoneInfo,
    now: datetime | None = None,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """(Zeilen vor, Zeilen nach) einem Zeitraum als Bezug für Ausreißer und Rückgänge: ohne sie hinge ein Befund am
    Rand davon ab, welcher Zeitraum gewählt ist. Danach reichen die Zeilen so weit wie der längste Aussetzer."""
    now = now or datetime.now(tz)
    before = deque(
        iter_raw_rows(data_dir, index, entity_id, start_ts - CONTEXT_LOOKBACK_SECONDS, start_ts, tz, now=now),
        maxlen=CONTEXT_MAX_ROWS,
    )
    until = min(end_ts + COUNTER_OUTAGE_SECONDS, now.timestamp())
    after = list(iter_raw_rows(data_dir, index, entity_id, end_ts, until, tz, now=now)) if until > end_ts else []
    return list(before), after


# Kennung der Ausreißer-REGEL, nicht der Schwelle. Sie steht in jedem
# gespeicherten Zählergebnis (index.set_cleanup_alltime_stats) und muss
# hochgezählt werden, sobald OutlierDetector anders rechnet.
#
# Der Anlass war ein echter Fehlanzeige: Die Umstellung von Prozent auf
# Vielfache hat die Schwellen "10", "50" und "100" auf ihrem Schlüssel gelassen
# (aus "50 %" wurde "50×"). Ein vor der Umstellung berechnetes Ergebnis passte
# damit weiterhin zur eingestellten Schwelle, und Housekeeping zeigte es als
# aktuelle Quote — gemessen: 2.406 von 52.194 markierten Werten an einer
# Entität, an der die neue Regel 0 findet. Die Schwelle allein kann eine
# Zählung also nicht ausweisen; erst Schwelle UND Regel zusammen tun das.
OUTLIER_RULE_VERSION = 5

# Ausreißer-Erkennung: Fenstergrößen der beiden Regeln (Begründung und
# Messwerte siehe OutlierDetector).
OUTLIER_WINDOW = 15
OUTLIER_MIN_VALUES = 5
# Stufen, die für die Empfehlung der Schwelle mitgezählt werden: genau die wählbaren Vielfachen
# (formatting.OUTLIER_THRESHOLD_LABELS ohne „Aus“), von fein nach grob.
OUTLIER_TIERS = (10.0, 20.0, 50.0, 100.0)
COUNTER_OUTLIER_WINDOW = 50
COUNTER_OUTLIER_MIN_STEPS = 5
# Nach einem Rückgang bleibt der Stand davor so lange die Bezugsgröße für den nächsten Zuwachs
# (ein Fehlwert 10123 → 0 → 10124 ist kein Zuwachs von 10124). Bleibt der Zähler länger niedrig,
# war es ein Reset und der niedrige Wert wird zur neuen Bezugsgröße.
COUNTER_OUTLIER_HOLD_VALUES = 10
# Ein Abstand zum Vorwert, der mehr als das Doppelte des üblichen beträgt, zählt als Lücke: der Zuwachs
# darf dann entsprechend größer sein (Pause von Home Assistant, Sender offline), sonst wäre jeder korrekte
# Wert nach einer Pause ein „Ausreißer“. Ein Ziffernfehler liegt um Größenordnungen darüber und fällt weiter auf.
COUNTER_OUTLIER_GAP_SCALE_FROM = 2.0
# Derselbe Fehlwert mehrmals hintereinander (−127 °C, viermal): bis zu so vielen gleichen Werten, danach wieder ein
# üblicher, gilt jeder als Ausreißer. Mehr als die Hälfte des Fensters wäre ein neues Niveau.
OUTLIER_REPEAT_MAX = OUTLIER_WINDOW // 2
# So viele Folgezeilen braucht check() dafür: die Wiederholungen und den ersten Wert danach.
OUTLIER_LOOKAHEAD = OUTLIER_REPEAT_MAX


def _format_factor(factor: float) -> str:
    """Vielfaches für den Markierungsgrund. Unter 10 mit einer Nachkommastelle,
    darüber gerundet mit Tausenderpunkten — ein Ziffernfehler ergibt schnell
    siebenstellige Vielfache, und "56941875,0×" liest niemand."""
    separators = formats.number_separators()
    if factor < 10:
        return f"{factor:.1f}".replace(".", separators["decimal"]) + "×"
    return f"{factor:,.0f}".replace(",", separators["thousands"]) + "×"


class OutlierDetector:
    """Die EINZIGE Ausreißer-Regel der App — beide Seitenpfade der
    Bereinigungs-/Korrektur-Ansicht und die Gesamt-Statistik speisen ihre
    Werte hier hinein (siehe analyze_raw_rows_page und detect_outliers).

    Gesucht sind unplausible Werte: Übertragungsfehler, Sensoraussetzer,
    verrutschte Ziffern. Die Schwelle ist deshalb ein VIELFACHES des für diese
    Entität Üblichen, kein Prozentsatz eines Werts. Ein Prozentsatz war die
    Vorgängerfassung und ist an derselben Stelle gescheitert: 5 % sind bei
    einem frischen Zähler (Stand 12) 0,6 und bei einem alten (Stand 1.200.000)
    60.000 — dieselbe Einstellung bedeutet auf zwei Zählern etwas völlig
    anderes, obwohl beide dasselbe messen.

    ``"counter"`` — Zähler (Verbrauch, Erzeugung, alles stetig steigende)
        Bezug ist der ZUWACHS, nicht der Stand: Δ > Faktor × Median der
        letzten ``COUNTER_OUTLIER_WINDOW`` positiven Zuwächse.

        Gemessen an einem echten Stromzähler (3.890 Zuwächse, 30 Tage): der
        größte ECHTE Zuwachs liegt beim 10,1-fachen des Medians, ein
        Ziffernfehler 10.123 → 101.230 beim 56.941.875-fachen. Zwischen beidem
        liegen sechs Größenordnungen, in denen jede Schwelle sitzen kann; 50×
        und 100× markierten auf gesunden Daten nichts und den eingebauten
        Fehler zuverlässig. Und der Punkt, um den es geht: derselbe Fehler bei
        den Ständen 12, 10.123 und 1.200.000 ergibt jeweils dasselbe Ergebnis.

        Negative Zuwächse gehen weder in den Bezug ein noch werden sie
        markiert — dafür gibt es die eigene Markierung "Zählerrückgang".
        Nach einem Rückgang bleibt der Stand davor die Bezugsgröße (bis zu
        COUNTER_OUTLIER_HOLD_VALUES Werte lang): bei 10123 → 0 → 10124 ist
        der letzte Wert kein Zuwachs von 10124. Dauert ein Aussetzer länger,
        zählt für den Sprung zurück der Zuwachs seit dem alten Stand. Nach einer Pause (Abstand über
        dem Doppelten des üblichen) darf der Zuwachs im selben Verhältnis
        größer sein; solche Zuwächse gehen nicht in den Bezug ein.

    ``"standard"`` — alle übrigen Sensoren
        Werte sind hier additiv und dürfen negativ sein, ein Vielfaches des
        Werts trägt also nicht. Bezug ist der robuste Abstand:
        |Wert − Median| > Faktor × MAD (Median der absoluten Abweichungen)
        über die letzten ``OUTLIER_WINDOW`` Werte.

        Ein Niveauwechsel zählt einmal: Werte, die nahe am zuletzt markierten
        Wert liegen, setzen denselben Sprung nur fort und werden nicht erneut
        markiert, bis ein Wert wieder im üblichen Bereich liegt. Ausnahme ist
        ein Sensorfehler: derselbe Wert höchstens OUTLIER_REPEAT_MAX-mal
        hintereinander und danach wieder ein üblicher. Dann ist jeder davon ein
        Ausreißer, sonst käme nach jedem Markieren der nächste zum Vorschein.

        Das ist skalen- UND nullpunktunabhängig: dieselbe Kurve in °C, in
        Kelvin und um null herum ergibt exakt dieselben Markierungen — was
        die Prozentfassung nicht konnte (ein Sprung 20 → 60 sind in °C 200 %,
        in Kelvin 13,6 %).

    Was die Regel NICHT kann: ist der MAD null, gibt es kein "üblich", an dem
    sich ein Vielfaches messen ließe — dann wird übersprungen statt geraten.
    Das ist schon der Fall, wenn mehr als die Hälfte der letzten 15 Werte
    identisch ist (nicht erst bei 15 identischen), bei groben Sensoren also
    öfter, als man erwartet (gemessen an echten Daten: Windgeschwindigkeit
    57 %, Außentemperatur im Winter 23 %, Leistungssensoren praktisch nie).
    Eine Untergrenze für die Streuung (Auflösung oder kleinster Wertsprung)
    änderte an diesen Daten keine einzige Markierung, siehe
    CHANGELOG_INTERNAL.md; deshalb gibt es sie nicht. Dasselbe gilt für einen
    stillstehenden Zähler.
    """

    def __init__(
        self, *, factor: float | None, mode: str, decimals: str, tz: ZoneInfo, reasons: bool = True,
        tiers: tuple[float, ...] = (), accepted_jumps: Sequence[float] = (),
    ) -> None:
        self.factor = factor
        # Zeitpunkte ausgeglichener Zählersprünge (counter_jump.py): Der Schritt über einen davon ist kein Ausreißer mehr.
        self._accepted_jumps = tuple(accepted_jumps)
        self._checked_ts: float | None = None
        # Stufen, die zusätzlich mitgezählt werden (Empfehlung der Schwelle): Median und MAD des Fensters
        # (bzw. der übliche Zuwachs) hängen nicht vom Faktor ab, je Stufe fehlt nur der eigene Zustand der
        # Fortsetzungsregel. So genügt ein Durchlauf statt einer je Stufe. Die eigene Schwelle bleibt unberührt.
        self._tiers = tuple(tiers)
        self._tier_far: dict[float, float | None] = {t: None for t in self._tiers}
        # Ergebnis des letzten check(): welche Stufen den Wert markiert hätten, und ob er beurteilbar war
        # (True), mangels Streuung übersprungen wurde (False) oder gar nicht zur Prüfung stand (None).
        self.tier_hits: dict[float, bool] = {}
        self.judged: bool | None = None
        # False: nur zählen. Statt der Begründung kommt ein Platzhalter (nicht None), der Text wird nicht gebaut.
        self.reasons = reasons
        self.mode = "counter" if mode == "counter" else "standard"
        self.decimals = decimals
        self.tz = tz
        self._values: deque[float] = deque(maxlen=OUTLIER_WINDOW)
        self._steps: deque[float] = deque(maxlen=COUNTER_OUTLIER_WINDOW)
        self._step_seconds: deque[float] = deque(maxlen=COUNTER_OUTLIER_WINDOW)
        self._previous: float | None = None
        self._previous_ts: float | None = None
        self._low_seen = 0
        # Letzter Wert, der weit vom Üblichen lag (Regel „standard“): Folgewerte auf demselben neuen Niveau
        # sind keine weiteren Ausreißer, siehe _check_standard().
        self._last_far: float | None = None
        # So viele Wiederholungen des zuletzt markierten Fehlwerts folgen noch (siehe _error_repeats).
        self._repeats_left = 0
        # Stand vor einem Rückgang, der inzwischen als Reset gilt: (Zeitstempel, Wert), siehe _check_counter().
        self._before_drop: tuple[float, float] | None = None

    def check(
        self, ts: float, value: float, following: tuple[float, float] | None = None,
        ahead: Sequence[tuple[float, float]] = (),
    ) -> str | None:
        """Begründung, wenn `value` ein Ausreißer ist — sonst None. Muss für
        JEDEN Wert in zeitlicher Reihenfolge aufgerufen werden, auch wenn die
        Erkennung aus ist: die Aufrufe bilden den Bezug.

        ``following`` ist die nächste Zeile (Zeitstempel, Wert) oder None. Sie ändert nichts an der Erkennung, nur der
        Begründung hängt sie den Folgewert an: ob der Stand danach wieder üblich ist (Fehlwert) oder oben bleibt (Sprung).
        ``ahead`` sind die nächsten Zeilen (mindestens OUTLIER_LOOKAHEAD, soweit vorhanden): damit wird ein mehrmals
        gemeldeter Fehlwert als Ganzes erkannt."""
        self.tier_hits = {}
        self.judged = None
        if self.mode == "counter":
            # Der Zähler führt seine Bezugsgröße selbst (siehe _check_counter).
            grund = self._check_counter(ts, value)
        else:
            grund = self._check_standard(value, ahead)
            self._previous = value
            self._previous_ts = ts
        if self._accepted_jumps:
            if self._checked_ts is not None and any(self._checked_ts < at <= ts for at in self._accepted_jumps):
                grund, self.tier_hits = None, {}
            self._checked_ts = ts
        if grund and grund != _NO_REASON and following is not None and following[0] > ts:
            grund += tr(
                ", Folgewert {value} um {when}",
                value=_format_val(following[1], self.decimals), when=_format_ts(following[0], self.tz),
            )
        return grund

    def _vorwert(self) -> str:
        """Der unmittelbar vorhergehende Wert mit Zeitpunkt, als Nachsatz jeder
        Begründung. Die Kennzahl bezieht sich auf ein Fenster, nicht auf den
        Vorwert — aber die erste Frage vor der Zeile lautet trotzdem "und was
        stand vorher da?", und ohne ihn muss man dafür die Markierung
        wegklicken und in der Liste nachsehen. Derselbe Aufbau wie bei Lücken
        und Wiederholungen ("… Vorwert X um TT.MM.JJJJ hh:mm:ss")."""
        if self._previous is None or self._previous_ts is None:
            return ""
        return tr(
            " — Vorwert {value} um {when}",
            value=_format_val(self._previous, self.decimals), when=_format_ts(self._previous_ts, self.tz),
        )

    def _check_counter(self, ts: float, value: float) -> str | None:
        if self._previous is None:
            self._previous, self._previous_ts = value, ts
            return None
        if _dropped(self._previous, value):
            # Rückgang (eigene Markierung „Zählerrückgang“): kein Zuwachs, und der Stand davor bleibt Bezug,
            # damit der Wert nach einem Fehlwert nicht als riesiger Zuwachs gilt. Erst ein länger
            # anhaltender niedriger Stand (Reset, Zählerwechsel) wird zur neuen Bezugsgröße.
            self._low_seen += 1
            if self._low_seen > COUNTER_OUTLIER_HOLD_VALUES:
                # War es doch nur ein langer Aussetzer, braucht der Sprung zurück den Stand davor.
                if (
                    self._before_drop is None or self._previous >= self._before_drop[1]
                    or ts - self._before_drop[0] > COUNTER_OUTAGE_SECONDS
                ):
                    self._before_drop = (self._previous_ts, self._previous)
                self._previous, self._previous_ts, self._low_seen = value, ts, 0
            return None
        self._low_seen = 0
        zuwachs = value - self._previous
        dauer = ts - self._previous_ts if self._previous_ts is not None else 0.0
        zurueck = False
        if self._before_drop is not None and not _dropped(self._before_drop[1], value):
            # Der alte Stand ist wieder erreicht. Nach einem Aussetzer zählt der Zuwachs seit damals, nicht der
            # Sprung vom Fehlwert: sonst gälte der richtige Wert als Ausreißer.
            damals, stand = self._before_drop
            self._before_drop = None
            if ts - damals <= COUNTER_OUTAGE_SECONDS and value - stand < zuwachs:
                zurueck, zuwachs, dauer = True, value - stand, ts - damals
        grund = None
        # Pause: der Abstand ist deutlich größer als üblich, der Zuwachs darf es auch sein.
        spreizung = 1.0
        if len(self._step_seconds) >= COUNTER_OUTLIER_MIN_STEPS:
            ueblich_dauer = statistics.median(self._step_seconds)
            if ueblich_dauer > 0 and dauer / ueblich_dauer > COUNTER_OUTLIER_GAP_SCALE_FROM:
                spreizung = dauer / ueblich_dauer
        if zuwachs > 0:
            if (self.factor is not None or self._tiers) and len(self._steps) >= COUNTER_OUTLIER_MIN_STEPS:
                ueblich = statistics.median(self._steps)
                self.judged = ueblich > 0
                if ueblich > 0:
                    for t in self._tiers:
                        self.tier_hits[t] = zuwachs > t * ueblich * spreizung
                if self.factor is not None and ueblich > 0 and zuwachs > self.factor * ueblich * spreizung:
                    grund = _NO_REASON if not self.reasons else (
                        tr("Zuwachs {_format_val} ist das {_format_factor} des üblichen Zuwachses ({_format_val2}, Median der letzten {len}){_vorwert}", _format_val=_format_val(zuwachs, self.decimals), _format_factor=_format_factor(zuwachs / ueblich), _format_val2=_format_val(ueblich, self.decimals), len=len(self._steps), _vorwert=self._vorwert())
                    )
            # Zuwächse über eine Pause gehen nicht in den Bezug ein: sie wären größer als üblich und
            # zögen den Median hoch.
            if spreizung == 1.0 and not zurueck:
                self._steps.append(zuwachs)
                self._step_seconds.append(dauer)
        # Erst nach der Prüfung weiterziehen: _vorwert() nennt in der Begründung den Vorwert.
        self._previous, self._previous_ts = value, ts
        return grund

    def _error_repeats(self, value: float, ahead: Sequence[tuple[float, float]], mitte: float, streuung: float) -> int:
        """Wie oft der Ausreißer ``value`` unverändert folgt, wenn danach wieder ein üblicher Wert kommt; sonst 0.

        Nur bei exakt gleichem Wert: So sieht der Ersatzwert eines Sensors aus (−127, 85, 65535). Schwankende Werte
        auf dem neuen Niveau sind meist ein eingeschaltetes Gerät, dort bleibt es bei einer Markierung."""
        repeats = 0
        for _ts, later in ahead:
            if later != value:
                return repeats if abs(later - mitte) <= self.factor * streuung else 0
            repeats += 1
            if repeats >= OUTLIER_REPEAT_MAX:
                return 0
        return 0

    def _check_standard(self, value: float, ahead: Sequence[tuple[float, float]] = ()) -> str | None:
        grund = None
        if (self.factor is not None or self._tiers) and len(self._values) >= OUTLIER_MIN_VALUES:
            mitte = statistics.median(self._values)
            streuung = statistics.median([abs(v - mitte) for v in self._values])
            abstand = abs(value - mitte)
            self.judged = streuung > 0
            for t in self._tiers:
                weit_t = streuung > 0 and abstand > t * streuung
                fort_t = weit_t and self._tier_far[t] is not None and abs(value - self._tier_far[t]) <= t * streuung
                self._tier_far[t] = value if weit_t else None
                self.tier_hits[t] = weit_t and not fort_t
            if self.factor is not None:
                weit = streuung > 0 and abstand > self.factor * streuung
                # Ein dauerhafter Niveauwechsel (Wolke über der Anlage, ein Gerät schaltet) ist EIN Sprung: der
                # markierte Wert geht ins Fenster, der Median zieht erst nach etwa der Hälfte der Werte nach, und
                # jeder Folgewert auf dem neuen Niveau wäre wieder „weit“ vom alten Median. Liegt er nahe am
                # zuletzt weit entfernten Wert, ist das die Fortsetzung desselben Sprungs und keine neue Markierung.
                # Gemessen an echten Leistungssensoren lagen 70–80 % der Markierungen in solchen Läufen.
                fortsetzung = (
                    weit and self._last_far is not None
                    and abs(value - self._last_far) <= self.factor * streuung
                )
                self._last_far = value if weit else None
                wiederholung = self._repeats_left > 0
                if wiederholung:
                    self._repeats_left -= 1
                elif weit and not fortsetzung:
                    self._repeats_left = self._error_repeats(value, ahead, mitte, streuung)
                if weit and (wiederholung or not fortsetzung):
                    grund = _NO_REASON if not self.reasons else (
                        tr("{_format_val} liegt {_format_factor} weiter vom Median der letzten {len} Werte ({_format_val2}) entfernt als üblich (±{_format_val3}){_vorwert}", _format_val=_format_val(value, self.decimals), _format_factor=_format_factor(abstand / streuung), len=len(self._values), _format_val2=_format_val(mitte, self.decimals), _format_val3=_format_val(streuung, self.decimals), _vorwert=self._vorwert())
                    )
        self._values.append(value)
        return grund


# Platzhalter für „Befund ohne Text“ (reasons=False): die Prüfungen fragen nur `is not None` ab.
_NO_REASON = ""

# So viele Treffer hält analyze_raw_rows_page höchstens gleichzeitig als Zeilen im Speicher, bevor es für
# tiefe Seiten auf zwei Durchläufe mit Fenster umschaltet (5.000 Wörterbücher sind rund 2 MB).
MAX_RETAINED_MATCHES = 5000

#: Sortierungen der Werte-Tabelle (ohne: neueste zuerst): nach Wert, älteste zuerst und nach der Zahl der Befunde einer Zeile
#: (``status_desc``: mit Befund zuerst, ``status_asc``: ohne Befund zuerst). Bei Jahr/Gesamt reicht der Speicher nur für die
#: ersten MAX_RETAINED_MATCHES Treffer der Reihenfolge; das sind die Extremwerte, um die es beim Sortieren geht.
ROW_SORT_KEYS: dict[str, Callable[[dict], float]] = {
    "value_desc": lambda row: row["value"],
    "value_asc": lambda row: -row["value"],
    "time_asc": lambda row: -row["ts"],
    "status_desc": lambda row: float(len(row.get("flags") or ())),
    "status_asc": lambda row: -float(len(row.get("flags") or ())),
}
def sort_rows(rows: list[tuple[float, float]], sort: str, flag_sources: Iterable[Collection[float]]) -> list[tuple[float, float]]:
    """Sortierte (Zeitstempel, Wert)-Zeilen für den Speicherpfad (Stunde bis Monat) mit denselben Schlüsseln wie das
    Streaming (ROW_SORT_KEYS); ``flag_sources`` sind die Befund-Wörterbücher je Zeitstempel für die Sortierung nach Status."""
    sources = tuple(flag_sources)
    keys = {
        "value_desc": lambda row: row[1],
        "value_asc": lambda row: -row[1],
        "time_asc": lambda row: -row[0],
        "status_desc": lambda row: sum(row[0] in source for source in sources),
        "status_asc": lambda row: -sum(row[0] in source for source in sources),
    }
    return sorted(rows, key=lambda row: (keys[sort](row), row[0]), reverse=True)


ROW_SORTS = ("value_desc", "value_asc", "time_asc", "status_desc", "status_asc")


class GapDetector:
    """Entscheidet je Zeile, ob davor eine Lücke liegt — für beide Wege der Lücken-Erkennung.

    * Gespeicherte Werte (``stored_until`` leer oder größer als die Zeit der Zeile): Abstand zur vorigen Zeile größer
      als die Schwelle. Gilt für Entitäten, bei denen gespeichert gleich empfangen ist.
    * Empfangs-Pausen (``receive_gaps``, aufsteigend nach Ende): eine Pause gehört zur ersten gespeicherten Zeile,
      die zu ihrem Ende oder danach steht. Gespeicherte Abstände zählen dann nicht, ``stored_until`` ist 0. Damit
      hängt das Ergebnis nicht davon ab, was Wertänderungsfilter, Auflösung oder Lebenszeichen gespeichert haben.
    """

    def __init__(
        self, threshold_minutes: float | None, receive_gaps: list[tuple[float, float]] | None = None,
        stored_until: float | None = None, *, decimals: str = "auto", tz: ZoneInfo, reasons: bool = True,
    ) -> None:
        self.seconds = None if threshold_minutes is None else threshold_minutes * 60
        self.gaps = receive_gaps or []
        self.stored_until = stored_until
        self.decimals = decimals
        self.tz = tz
        self.reasons = reasons
        self._next = 0

    def check(self, ts: float, previous_ts: float | None, previous_value: float | None) -> str | None:
        if self.seconds is None:
            return None
        found: tuple[float, float] | None = None
        while self._next < len(self.gaps) and self.gaps[self._next][1] <= ts:
            start, end = self.gaps[self._next]
            self._next += 1
            if end - start > self.seconds and (found is None or end - start > found[1] - found[0]):
                found = (start, end)
        if found is not None:
            if not self.reasons:
                return _NO_REASON
            return tr(
                "{_format_duration} ohne empfangenen Wert seit {_format_ts} (Schwellwert: {_format_duration2})",
                _format_duration=_format_duration(found[1] - found[0]), _format_ts=_format_ts(found[0], self.tz),
                _format_duration2=_format_duration(self.seconds),
            )
        if previous_ts is not None and (self.stored_until is None or ts < self.stored_until):
            delta = ts - previous_ts
            if delta > self.seconds:
                if not self.reasons:
                    return _NO_REASON
                return tr(
                    "{_format_duration} seit vorherigem Wert {_format_val} um {_format_ts} (Schwellwert: {_format_duration2})",
                    _format_duration=_format_duration(delta), _format_val=_format_val(previous_value, self.decimals),
                    _format_ts=_format_ts(previous_ts, self.tz), _format_duration2=_format_duration(self.seconds),
                )
        return None


#: So weit (in Tagen) wird vor einem Fenster nach der letzten gespeicherten Zeile gesucht, schrittweise 1, 7, 35 Tage.
PREVIOUS_ROW_LOOKBACK_DAYS = (1, 7, 35)


def previous_stored_ts(
    data_dir: Path, index: Index, entity_id: str, before_ts: float, tz: ZoneInfo, now: datetime | None = None
) -> float | None:
    """Zeitstempel der letzten gespeicherten Zeile vor ``before_ts`` (innerhalb der letzten 35 Tage), sonst ``None``."""
    for days in PREVIOUS_ROW_LOOKBACK_DAYS:
        last = None
        for ts, _value in iter_raw_rows(data_dir, index, entity_id, before_ts - days * 86400, before_ts, tz, now=now):
            last = ts
        if last is not None:
            return last
    return None


def gap_options(
    index, entity, from_ts: float | None = None, to_ts: float | None = None, *,
    data_dir: Path | None = None, tz: ZoneInfo | None = None, now: datetime | None = None,
) -> dict:
    """Parameter der Lücken-Erkennung für ``analyze_raw_rows_page`` und ``detect_gaps``: Schwelle in Minuten und, bei
    Entitäten mit Filter oder Auflösung (``gap_method`` = receive), die Empfangs-Pausen im Fenster. Vor dem Beginn der
    Aufzeichnung (``receive_gaps_since``) gibt es dort keine Bewertung; die Schwellen „1“ und „5 Minuten“ gelten beide
    als 5 Minuten, weil kleinere Pausen nicht festgehalten werden."""
    threshold = entity["gap_threshold"]
    if threshold == "off":
        return {"gap_threshold_minutes": None}
    if gap_method(entity) == "stored":
        return {"gap_threshold_minutes": float(threshold)}
    minutes = max(float(threshold), MIN_RECEIVE_GAP_SECONDS / 60)
    since = entity["receive_gaps_since"]
    lower = from_ts
    if from_ts is not None and data_dir is not None and tz is not None and from_ts > (entity["first_ts"] or 0):
        # Eine Pause gehört zur ersten gespeicherten Zeile ab ihrem Ende. Beginnt das Fenster mitten in einer Ruhephase,
        # gehört deshalb auch eine Pause dazu, die schon VOR dem Fenster endete, solange danach keine Zeile mehr kam:
        # ab der letzten Zeile vor dem Fenster (ausschließlich) zählen, sonst fehlt sie in diesem und im vorigen Fenster.
        previous = previous_stored_ts(data_dir, index, entity["entity_id"], from_ts, tz, now)
        lower = math.nextafter(previous, math.inf) if previous is not None else from_ts - PREVIOUS_ROW_LOOKBACK_DAYS[-1] * 86400
    gaps = (
        index.list_receive_gaps(
            entity["entity_id"], from_ts=since if lower is None else max(lower, since), to_ts=to_ts,
            min_seconds=minutes * 60,
        )
        if since is not None else []
    )
    return {"gap_threshold_minutes": minutes, "receive_gaps": gaps, "gap_stored_until": 0.0}


def gap_cache_key(entity) -> str:
    """Schlüssel, zu dem eine gezählte Lücken-Zahl gehört: Die Zahl gilt nur für genau diese Schwelle UND Methode."""
    threshold = entity["gap_threshold"]
    if threshold == "off" or gap_method(entity) == "stored":
        return threshold
    return f"r{max(float(threshold), MIN_RECEIVE_GAP_SECONDS / 60):g}"


def accepted_jumps(index: Index, entity_id: str) -> tuple[float, ...]:
    """Zeitpunkte der ausgeglichenen Zählersprünge, für OutlierDetector: dort ist nichts mehr auffällig."""
    return tuple(ts for ts, _offset in index.counter_offsets(entity_id))


class ResultLimitExceeded(ValueError):
    """Eine Abfrage würde mehr Zeilen als erlaubt materialisieren."""


def analyze_raw_rows_page(
    rows_factory: Callable[[], Iterator[tuple[float, float]]],
    *,
    filter_: str,
    page: int,
    page_size: int,
    gap_threshold_minutes: float | None,
    outlier_factor: float | None,
    tz: ZoneInfo,
    decimals: str = "auto",
    counter_decrease_enabled: bool = False,
    counter_resets_normal: bool = False,
    outlier_mode: str = "standard",
    match_window: tuple[int, int] | None = None,
    collect: dict[str, int] | None = None,
    reasons: bool = True,
    receive_gaps: list[tuple[float, float]] | None = None,
    gap_stored_until: float | None = None,
    gap_tiers_since: float | None = None,
    outlier_tiers_since: float | None = None,
    sort: str = "",
    accepted_jumps: Sequence[float] = (),
) -> dict:
    """Analysiert beliebig viele sortierte Rohwerte mit begrenztem Speicher.

    Der erste Durchlauf bestimmt die Anzahl. Der zweite berechnet Markierungen
    und behält nur so viele der neuesten Treffer, wie für die angeforderte
    Seite nötig sind. Damit funktioniert insbesondere der Zeitraum "Gesamt"
    auch oberhalb des UI-Materialisierungslimits.

    Liegt die angeforderte Seite so tief, dass "die neuesten Seite × Seitengröße
    Treffer" nicht mehr klein wäre (die letzte Seite von Millionen Treffern hielte
    sonst alle als Wörterbücher im Speicher), rechnet die Funktion zweimal: erst
    nur zum Zählen, dann mit ``match_window`` — den chronologischen Indizes
    [von, bis) der Treffer, die die Seite zeigt. Behalten wird dann nur dieses Fenster.

    ``collect`` ({Filter: Höchstzahl}) sammelt in DEMSELBEN Durchlauf für mehrere Filter zugleich die jeweils
    neuesten Treffer (Ergebnis unter ``"collected"``: {Filter: {"rows": neueste zuerst, "total": Treffer}}). Die
    aufgeklappte Zeile der Datenqualität brauchte dafür je Kategorie einen eigenen Durchlauf, gemessen 18–80 s
    an Entitäten mit 1,5–3,9 Mio. Zeilen. Mit ``filter_="none"`` wird daneben nichts für die Seite behalten.

    ``outlier_factor`` ist ein VIELFACHES des für diese Entität Üblichen (nicht
    mehr ein Prozentsatz), ``outlier_mode`` wählt die Bezugsgröße dafür —
    beides steckt vollständig in OutlierDetector, siehe dort.

    ``reasons=False`` zählt nur: Begründungstexte und ``flags`` werden nicht gebaut (für Aufrufer, die nur
    ``counts``/``daily``/``pagination`` lesen). Die Zahlen sind mit ``reasons=True`` identisch.
    """
    page_size = max(1, min(int(page_size), 1000))
    # ``sort`` ("value_desc"/"value_asc", siehe ROW_SORTS): die Treffer stehen nach Wert statt nach Zeit. Behalten werden
    # dann die ersten ``Seite × Seitengröße`` der Reihenfolge in einem Heap, und die Seiten reichen höchstens bis
    # MAX_RETAINED_MATCHES (``pagination["capped"]``): ein vollständiges Sortieren von Millionen Zeilen bliebe nicht im Speicher.
    sort = sort if sort in ROW_SORTS else ""
    sort_pages = max(1, MAX_RETAINED_MATCHES // page_size)
    if int(page) <= 1:
        # Seite 1 gibt es immer (auch ohne Treffer): die Gesamtzahl wird für die Begrenzung nicht gebraucht und
        # im Hauptlauf mitgezählt. Das spart einen kompletten Lesedurchgang (bei den Archiven je Monat
        # Parquet-Lesen und Sortieren; gemessen ~17 % der Laufzeit bei 3,8 Mio. Zeilen).
        requested_page = 1
    else:
        total_rows = 0
        for _ts, _value in rows_factory():
            total_rows += 1
        upper_page = max(1, -(-total_rows // page_size))
        requested_page = max(1, min(int(page), upper_page))
    if sort:
        requested_page = min(requested_page, sort_pages)
    if not sort and match_window is None and requested_page * page_size > MAX_RETAINED_MATCHES:
        options = dict(
            filter_=filter_, gap_threshold_minutes=gap_threshold_minutes, outlier_factor=outlier_factor,
            tz=tz, decimals=decimals, counter_decrease_enabled=counter_decrease_enabled,
            counter_resets_normal=counter_resets_normal, outlier_mode=outlier_mode, receive_gaps=receive_gaps, gap_stored_until=gap_stored_until,
            gap_tiers_since=gap_tiers_since, accepted_jumps=accepted_jumps,
        )
        probe = analyze_raw_rows_page(rows_factory, page=1, page_size=1, reasons=False, **options)
        matches = probe["pagination"]["total"]
        actual = max(1, min(requested_page, -(-matches // page_size)))
        # Seiten zeigen neueste zuerst: Seite n ist das Fenster n Seiten vor dem Ende.
        upper = matches - (actual - 1) * page_size
        return analyze_raw_rows_page(
            rows_factory, page=actual, page_size=page_size,
            match_window=(max(0, upper - page_size), upper), reasons=reasons, **options,
        )
    retained: deque[dict] = deque(maxlen=requested_page * page_size)
    # Mit ``sort``: Heap der bisher besten Treffer als (Schlüssel, Zeitstempel, Zähler, Zeile); der kleinste Schlüssel
    # liegt oben und fliegt zuerst heraus. Je Sortierung steht der Schlüssel in ROW_SORT_KEYS (größer = weiter vorn).
    ranked: list[tuple[float, float, int, dict]] = []
    ranked_size = requested_page * page_size
    collected = {name: deque(maxlen=limit) for name, limit in (collect or {}).items()}
    collected_totals = dict.fromkeys(collected, 0)
    gap_detector = GapDetector(
        gap_threshold_minutes, receive_gaps, gap_stored_until, decimals=decimals, tz=tz, reasons=reasons,
    )

    counts = {
        "all": 0,  # wird nach dem Hauptlauf gesetzt (dort mitgezählt)
        "outliers": 0,
        "gaps": 0,
        "duplicates": 0,
        "repetitions": 0,
        "counter_decreases": 0,
    }
    # Befunde je Kalendertag (nur Tage mit Befund): dieselben Einheiten wie
    # ``counts``, damit die Tagessummen genau die Gesamtzahl ergeben.
    daily: dict[str, dict[str, int]] = {}

    # Die Zeilen kommen aufsteigend: der Tag wird nur beim Tageswechsel neu berechnet.
    day_span: list = [0.0, 0.0, ""]  # [von, bis), Tag

    def count_day(ts: float, key: str, amount: int = 1) -> None:
        if day_span[0] <= ts < day_span[1]:
            day = day_span[2]
        else:
            local = datetime.fromtimestamp(ts, tz)
            day = local.strftime("%Y-%m-%d")
            start = datetime(local.year, local.month, local.day, tzinfo=tz).timestamp()
            end = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), tzinfo=tz).timestamp()
            if start <= ts < end:
                day_span[:] = [start, end, day]
        bucket = daily.setdefault(day, {})
        bucket[key] = bucket.get(key, 0) + amount

    total_matches = 0
    previous_ts: float | None = None
    previous_value: float | None = None
    group_ts: float | None = None
    group_rows: list[dict] = []
    group_outlier: str | None = None
    group_gap: str | None = None
    last_kept_ts: float | None = None
    last_kept_value: float | None = None
    counter_previous_ts: float | None = None
    counter_previous_value: float | None = None
    # Ausreißer-Erkennung, zwei Regeln je nach Entitätstyp — dieselbe Klasse,
    # die auch der nicht-streamende Pfad über detect_outliers() benutzt.
    outlier_detector = OutlierDetector(
        factor=outlier_factor, mode=outlier_mode, decimals=decimals, tz=tz, reasons=reasons,
        tiers=OUTLIER_TIERS if outlier_tiers_since is not None else (), accepted_jumps=accepted_jumps,
    )
    # Treffer je Stufe seit ``outlier_tiers_since`` (Grundlage der Schwellen-Empfehlung): je Zeitstempel einmal
    # (wie group_outlier), beurteilte und mangels Streuung übersprungene Werte je Zeile.
    tier_hits_total = dict.fromkeys(OUTLIER_TIERS, 0)
    tier_group_hits: set[float] = set()
    tier_judged = 0
    tier_blind = 0
    tier_span: list[float] = []

    selected_filter = filter_ if filter_ in {
        "all", "outliers", "gaps", "duplicates", "repetitions", "counter_decreases", "none"
    } else "all"

    def flush_group() -> None:
        nonlocal total_matches, group_rows
        if not group_rows:
            return
        duplicate_reason = None
        if len(group_rows) > 1:
            formatted_values = "" if not reasons else " / ".join(
                _format_val(row["value"], decimals) for row in group_rows
            )
            duplicate_reason = _NO_REASON if not reasons else tr("{len}× derselbe Zeitstempel — Werte: {formatted_values}", len=len(group_rows), formatted_values=formatted_values)
        for tier in tier_group_hits:
            tier_hits_total[tier] += 1
        if group_outlier is not None:
            counts["outliers"] += 1
            count_day(group_ts, "outliers")
        if group_gap is not None:
            counts["gaps"] += 1
            count_day(group_ts, "gaps")
        if duplicate_reason is not None:
            counts["duplicates"] += len(group_rows)
            count_day(group_ts, "duplicates", len(group_rows))

        def hits(name: str, repetition_reason: str | None, counter_decrease_reason: str | None) -> bool:
            return (
                name == "all"
                or (name == "outliers" and group_outlier is not None)
                or (name == "gaps" and group_gap is not None)
                or (name == "duplicates" and duplicate_reason is not None)
                or (name == "repetitions" and repetition_reason is not None)
                or (name == "counter_decreases" and counter_decrease_reason is not None)
            )

        for row in group_rows:
            repetition_reason = row.pop("repetition_reason")
            counter_decrease_reason = row.pop("counter_decrease_reason")
            if repetition_reason is not None:
                counts["repetitions"] += 1
                count_day(group_ts, "repetitions")
            if counter_decrease_reason is not None:
                counts["counter_decreases"] += 1
                count_day(group_ts, "counter_decreases")
            row_matches = hits(selected_filter, repetition_reason, counter_decrease_reason)
            wanted = [name for name in collected if hits(name, repetition_reason, counter_decrease_reason)]
            if row_matches or wanted:
                row["flags"] = [] if not reasons else [
                    {"label": tr(label), "reason": reason}
                    for label, reason in (
                        ("Ausreißer", group_outlier),
                        ("Lücke", group_gap),
                        ("Duplikat", duplicate_reason),
                        ("Wiederholung", repetition_reason),
                        ("Zählerrückgang", counter_decrease_reason),
                    )
                    if reason is not None
                ]
                for name in wanted:
                    collected_totals[name] += 1
                    collected[name].append(row)
            if row_matches:
                if sort:
                    entry = (ROW_SORT_KEYS[sort](row), row["ts"], total_matches, row)
                    if len(ranked) < ranked_size:
                        heapq.heappush(ranked, entry)
                    else:
                        heapq.heappushpop(ranked, entry)
                elif match_window is None or match_window[0] <= total_matches < match_window[1]:
                    retained.append(row)
                total_matches += 1
        group_rows = []

    # Pausen-Zähler je Stufe seit ``gap_tiers_since`` (Grundlage der Schwellen-Empfehlung, gespeicherte Werte)
    tier_counts = gap_recommendation.empty_tiers("stored")
    tier_events = 0
    tier_first: float | None = None
    tier_last: float | None = None

    # Modus „Nur Fehlwerte melden“: Resets zählen nicht als Rückgang. Ein eigener Durchlauf, weil die Einordnung
    # Folgewerte braucht.
    reset_stamps = (
        counter_reset_timestamps(rows_factory(), tz) if counter_decrease_enabled and counter_resets_normal else set()
    )
    seen_rows = 0
    for ts, value, ahead, planned in _with_lookahead(rows_factory(), tz if counter_decrease_enabled else None):
        following = ahead[0] if ahead else None
        seen_rows += 1
        if gap_tiers_since is not None and ts >= gap_tiers_since:
            if tier_first is None:
                tier_first = ts
            elif previous_ts is not None and ts > previous_ts and previous_ts >= gap_tiers_since:
                tier_events += 1
                gap_recommendation.count_tiers(ts - previous_ts, tier_counts)
            tier_last = ts
        if group_ts is None or ts != group_ts:
            flush_group()
            group_ts = ts
            group_outlier = None
            group_gap = None
            tier_group_hits = set()

        gap_reason = gap_detector.check(ts, previous_ts, previous_value)
        if gap_reason is not None:
            group_gap = gap_reason
        # Immer aufrufen, auch bei ausgeschalteter Erkennung: der Detektor baut
        # dabei seinen Bezug auf. Ein bereits markierter Zeitstempel bleibt
        # markiert — bei mehreren Werten auf derselben Sekunde genügt einer.
        outlier_reason = outlier_detector.check(ts, value, following, ahead)
        if outlier_reason is not None and group_outlier is None:
            group_outlier = outlier_reason
        if outlier_tiers_since is not None and ts >= outlier_tiers_since:
            tier_span[:] = [tier_span[0] if tier_span else ts, ts]
            if outlier_detector.judged is True:
                tier_judged += 1
            elif outlier_detector.judged is False:
                tier_blind += 1
            tier_group_hits.update(t for t, hit in outlier_detector.tier_hits.items() if hit)

        if should_accept_value(
            "decimals", decimals, last_kept_value, last_kept_ts, value, ts
        ):
            last_kept_ts, last_kept_value = ts, value
            repetition_reason = None
        else:
            repetition_reason = _NO_REASON if not reasons else _repetition_reason(decimals, last_kept_ts, last_kept_value, tz)

        counter_decrease_reason = None
        if counter_decrease_enabled:
            if (
                counter_previous_ts is not None
                and counter_previous_value is not None
                and ts > counter_previous_ts
                and _dropped(counter_previous_value, value)
                and not planned
                and ts not in reset_stamps
            ):
                counter_decrease_reason = _NO_REASON if not reasons else _counter_decrease_reason(
                    counter_previous_value, value
                )
            # Bei identischem Zeitstempel bleibt das erste Vorkommen die
            # Referenz; weitere Vorkommen behandelt bereits der Duplikatfilter.
            if counter_previous_ts is None or ts > counter_previous_ts:
                counter_previous_ts, counter_previous_value = ts, value

        group_rows.append({
            "ts": ts,
            "value": value,
            "repetition_reason": repetition_reason,
            "counter_decrease_reason": counter_decrease_reason,
        })
        previous_ts = ts
        previous_value = value
    flush_group()
    counts["all"] = seen_rows

    total_pages = max(1, -(-total_matches // page_size))
    if sort:
        total_pages = min(total_pages, sort_pages)
    actual_page = max(1, min(requested_page, total_pages))
    start_index = (actual_page - 1) * page_size
    if sort:
        in_order = [entry[3] for entry in sorted(ranked, key=lambda entry: entry[:2], reverse=True)]
        page_rows = in_order[start_index : start_index + page_size]
    else:
        newest_first = list(reversed(retained))
        # Mit match_window besteht ``retained`` schon aus genau dieser Seite.
        page_rows = newest_first if match_window is not None else newest_first[start_index : start_index + page_size]
    extra = {
        "collected": {
            name: {"rows": list(reversed(found)), "total": collected_totals[name]} for name, found in collected.items()
        }
    } if collect else {}
    if gap_tiers_since is not None:
        extra["gap_profile"] = {
            "method": "stored",
            "days": (tier_last - tier_first) / 86400 if tier_first is not None and tier_last is not None else 0.0,
            "events": tier_events,
            "tiers": {str(tier): count for tier, count in tier_counts.items()},
        }
    if outlier_tiers_since is not None:
        extra["outlier_profile"] = {
            "rule": OUTLIER_RULE_VERSION,
            "days": (tier_span[1] - tier_span[0]) / 86400 if tier_span else 0.0,
            "judged": tier_judged,
            "blind": tier_blind,
            "tiers": {format(tier, "g"): count for tier, count in tier_hits_total.items()},
        }
    pagination = {
        "page": actual_page,
        "page_size": page_size,
        "total": total_matches,
        "total_pages": total_pages,
        "start": start_index + 1 if total_matches else 0,
        "end": min(start_index + page_size, total_matches),
    }
    if sort:
        pagination["capped"] = total_matches > sort_pages * page_size
    return {**extra, "rows": page_rows, "counts": counts, "daily": daily, "pagination": pagination}


def _ts_and_value(row: tuple) -> tuple[float, float]:
    """Sortierschlüssel der Rohzeilen; Min/Max dürfen None sein und taugen nicht zum Vergleichen."""
    return row[0], row[1]


def read_rows_with_extremes(path: Path) -> list[tuple[float, float, float | None, float | None]]:
    """Zeilen einer Hot-Datei als (ts, value, min_value, max_value)."""
    return [(ts, value, low, high) for ts, value, _event_id, low, high in iter_records(path)]


def _raw_columns(names: list[str], extremes: bool) -> list[str]:
    """Spalten einer Archivdatei, die iter_raw_rows() liest; ältere Dateien haben kein Min/Max."""
    with_extremes = extremes and "min_value" in names and "max_value" in names
    return ["ts", "value", "min_value", "max_value"] if with_extremes else ["ts", "value"]


def _raw_rows(table, extremes: bool) -> Iterator[tuple]:
    columns = [table.column(name).to_pylist() for name in _raw_columns(table.schema.names, extremes)]
    if extremes and len(columns) == 2:
        return zip(*columns, itertools.repeat(None), itertools.repeat(None))
    return zip(*columns)


def _sorted_within_timestamp(rows: Iterable[tuple]) -> Iterator[tuple]:
    """Gibt rows (nach Zeitstempel aufsteigend) unverändert zurück, sortiert aber
    die Vorkommen DESSELBEN Zeitstempels nach Wert. Streaming: gehalten wird
    immer nur die Gruppe eines Zeitstempels. Ergibt dieselbe Reihenfolge wie
    sorted(rows) auf (ts, value)-Tupeln — die gemeinsame Reihenfolge, nach der
    jeder Lese- und Purge-Pfad die ersten n Vorkommen eines Zeitstempels als
    gelöscht behandelt (siehe filter_deleted_occurrences())."""
    group_ts: float | None = None
    group: list[tuple[float, float]] = []
    for row in rows:
        if row[0] != group_ts:
            yield from sorted(group, key=_ts_and_value)
            group = []
            group_ts = row[0]
        group.append(row)
    yield from sorted(group, key=_ts_and_value)


def _overlapping_row_groups(metadata, start_ts: float, end_ts: float) -> list[int]:
    """Zeilengruppen einer Archivdatei, die Zeitstempel in [start_ts, end_ts) enthalten können.

    Parquet merkt sich je Zeilengruppe den kleinsten und größten `ts`; eine Gruppe ganz außerhalb des Fensters wird
    nicht gelesen. Das gilt unabhängig davon, ob die Datei sortiert ist. Fehlen die Angaben (andere Schreiber, ältere
    Dateien), wird die Gruppe gelesen — dann ist nur das Überspringen weg, nie ein Ergebnis falsch."""
    ts_index = metadata.schema.names.index("ts")
    groups = []
    for i in range(metadata.num_row_groups):
        stats = metadata.row_group(i).column(ts_index).statistics
        if stats is not None and stats.has_min_max and (stats.max < start_ts or stats.min >= end_ts):
            continue
        groups.append(i)
    return groups


def _in_window(table, start_ts: float, end_ts: float):
    """Nur die Zeilen mit start_ts <= ts < end_ts (Tabelle oder Stapel), noch in Arrow statt zeilenweise in Python."""
    ts = table.column("ts")
    return table.filter(pc.and_(pc.greater_equal(ts, start_ts), pc.less(ts, end_ts)))


def _archive_batches(archive_path: Path, start_ts: float, end_ts: float, extremes: bool) -> list:
    """Zeilen eines archivierten Monats im Fenster, nach (ts, Wert) geordnet.

    Gelesen werden nur die Zeilengruppen, die das Fenster berühren (_overlapping_row_groups). Das Fenster ist oft
    winzig gegenüber dem Monat (Zoom auf eine Stunde): vorher wurde jedes Mal der ganze Monat gelesen und erst danach
    gefiltert (Messung 18. Dezember 2026: 862 ms für eine Stunde eines Sekundentakt-Monats, 4,3 s für 25 Entitäten)."""
    archive = pq.ParquetFile(archive_path)
    columns = _raw_columns(archive.schema_arrow.names, extremes)
    groups = _overlapping_row_groups(archive.metadata, start_ts, end_ts)
    if not groups:
        return [iter(())]
    # Ob die gelesenen Gruppen zeitlich aufsteigend stehen, entscheidet nur über ihre eigenen Zeilen — nur die
    # kommen im Ergebnis vor. Das Archiv ist seit der sortierten Rotation immer sortiert.
    if archive_is_sorted(archive.read_row_groups(groups, columns=["ts"]).column("ts")):
        # Innerhalb eines Zeitstempels nach Wert sortieren (wie der Hot Buffer oben und wie
        # filter_deleted_occurrences() es voraussetzt), sonst blendet die Dateireihenfolge ein anderes Duplikat aus als
        # alle anderen Lesepfade. Gestreamt: gehalten wird immer nur ein Stapel.
        return [_sorted_within_timestamp(
            row
            for batch in timing.timed_iter(
                "archive", archive.iter_batches(batch_size=8192, row_groups=groups, columns=columns)
            )
            for row in _raw_rows(_in_window(batch, start_ts, end_ts), extremes)
        )]
    # Archiv aus der Zeit vor der sortierten Rotation (siehe rotate.sort_archive_table): die gelesenen Gruppen nach
    # (ts, Wert) ordnen, sonst rechnen Tages-/Stundenansicht und Lückenerkennung auf falscher Nachbarschaft.
    table = _in_window(archive.read_row_groups(groups, columns=columns), start_ts, end_ts)
    return [_raw_rows(table.sort_by([("ts", "ascending"), ("value", "ascending")]), extremes)]


def iter_raw_rows(
    data_dir: Path,
    index: Index,
    entity_id: str,
    start_ts: float,
    end_ts: float,
    tz: ZoneInfo,
    now: datetime | None = None,
    max_rows: int | None = None,
    hot_rows_loader: Callable[[Path], list[tuple]] | None = None,
    extremes: bool = False,
    hot_window_loader: Callable[[Path, float, float, bool], Iterable[tuple] | None] | None = None,
):
    """Streamt Rohwerte monatsweise und wendet Soft-Deletes je Partition an.

    extremes=True liefert (ts, value, min_value, max_value) statt (ts, value); ein hot_rows_loader muss dann ebenfalls
    solche Zeilen liefern.

    ``hot_window_loader(path, start_ts, end_ts, extremes)`` darf die Zeilen der Hot-Datei in [start_ts, end_ts) fertig
    sortiert liefern (hot_cache.py) oder None, dann wird die ganze Datei wie bisher gelesen und sortiert. Ohne beide
    Lader kommen die Zeilen platzsparend aus CompactHotRows."""
    if hot_rows_loader is None:
        hot_rows_loader = read_rows_with_extremes if extremes else read_rows
        if hot_window_loader is None:
            hot_window_loader = CompactHotRows().window

    def hot_batch(hot_file: Path) -> Iterable[tuple]:
        if hot_window_loader is not None:
            rows = hot_window_loader(hot_file, start_ts, end_ts, extremes)
            if rows is not None:
                return rows
        return sorted(hot_rows_loader(hot_file), key=_ts_and_value)
    now_month_key = (now or datetime.now(tz)).strftime("%Y-%m")
    emitted = groups = 0

    for year, month in _months_between(start_ts, end_ts, tz):
        month_key = f"{year:04d}-{month:02d}"
        month_start = datetime(year, month, 1, tzinfo=tz).timestamp()
        next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
        month_end = datetime(next_year, next_month, 1, tzinfo=tz).timestamp()
        deleted = index.get_deleted_counts(
            entity_id, max(start_ts, month_start), min(end_ts, month_end)
        )
        if month_key == now_month_key:
            path = hot_path(data_dir, entity_id, datetime(year, month, 15, tzinfo=tz).timestamp(), tz)
            batches = [hot_batch(path)]
        else:
            archive_path = entity_dir(data_dir, "archive", entity_id) / f"{month_key}.parquet"
            if not archive_path.exists():
                # Ein abgeschlossener Monat, dessen Hot-Datei noch nicht rotiert ist (typisch in den ersten Tagen
                # eines Monats), steht nur dort. Ohne diesen Fall fehlte er in Export, Vorschau und Migration —
                # und „Quelle löschen“ vernichtete ihn (Code-Review S11). Existiert das Archiv, gilt es allein:
                # eine unterbrochene Rotation lässt die Hot-Datei zurück, ihre Zeilen stehen schon im Archiv.
                stale_hot = hot_path(data_dir, entity_id, datetime(year, month, 15, tzinfo=tz).timestamp(), tz)
                if not stale_hot.exists():
                    continue
                batches = [hot_batch(stale_hot)]
            else:
                with timing.phase("archive"):
                    batches = _archive_batches(archive_path, start_ts, end_ts, extremes)
        marked_values = deleted_values_of(deleted)
        for batch in batches:
            # Die Zeilen eines Zeitstempels liegen hintereinander (nach (ts, Wert) sortiert); welche davon markiert
            # ist, entscheidet marked_positions() für die ganze Gruppe.
            for ts, group in itertools.groupby((row for row in batch if start_ts <= row[0] < end_ts), key=lambda row: row[0]):
                groups += 1
                if groups % write_priority.ROWS_PER_BREATH == 0:
                    write_priority.breathe()
                group_rows = list(group)
                marked = (
                    marked_positions([row[1] for row in group_rows], deleted[ts], marked_values.get(ts, []))
                    if deleted.get(ts, 0) > 0 else set()
                )
                for position, row in enumerate(group_rows):
                    if position in marked:
                        continue
                    emitted += 1
                    if max_rows is not None and emitted > max_rows:
                        raise ResultLimitExceeded(
                            tr("Ergebnis überschreitet {max_rows} Rohwerte", max_rows=max_rows)
                        )
                    yield row


def get_raw_values_for_timestamps(
    data_dir: Path, entity_id: str, timestamps: list[float], tz: ZoneInfo, now: datetime | None = None
) -> list[tuple[float, float]]:
    """Liest die Rohwerte zu bestimmten Zeitstempeln — unabhängig davon, ob sie
    im Hot Buffer oder einem bereits archivierten Monat liegen, und bewusst
    OHNE die Soft-Delete-Filterung von list_raw_rows(): für die "Rückgängig"-
    Vorschau, die genau die weich gelöschten Zeilen zeigen soll, nicht die
    gefilterte Sicht ohne sie. `now` injizierbar wie überall sonst in diesem
    Modul, statt datetime.now() fest zu verdrahten."""
    if not timestamps:
        return []
    wanted = set(timestamps)
    now_month_key = (now or datetime.now(tz)).strftime("%Y-%m")
    found: dict[float, float] = {}
    for year, month in _months_between(min(timestamps), max(timestamps) + 1, tz):
        month_key = f"{year:04d}-{month:02d}"
        if month_key == now_month_key:
            path = hot_path(data_dir, entity_id, datetime(year, month, 15, tzinfo=tz).timestamp(), tz)
            month_rows = read_rows(path)
        else:
            archive_path = entity_dir(data_dir, "archive", entity_id) / f"{month_key}.parquet"
            if not archive_path.exists():
                continue
            table = pq.read_table(archive_path, columns=["ts", "value"])
            month_rows = list(zip(table.column("ts").to_pylist(), table.column("value").to_pylist()))
        for ts, value in month_rows:
            if ts in wanted:
                found[ts] = value
    return sorted(found.items())


def _format_duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return tr("{seconds} Sek.", seconds=seconds)
    minutes = seconds // 60
    if minutes < 60:
        return tr("{minutes} Min.", minutes=minutes)
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return tr("{hours} Std. {minutes} Min.", hours=hours, minutes=minutes) if minutes else tr("{hours} Std.", hours=hours)
    days, hours = divmod(hours, 24)
    return tr("{days} Tage {hours} Std.", days=days, hours=hours) if hours else tr("{days} Tage", days=days)


def detect_duplicates(
    rows: list[tuple[float, float]], decimals: str = "auto"
) -> dict[float, str]:
    """Gibt je doppelt vorkommendem Zeitstempel eine Begründung zurück (Anzahl der
    Vorkommen plus alle betroffenen Werte) — die Rückgabe verhält sich wie ein Set
    (Mitgliedschaft/Iteration über die Keys), liefert für die Anzeige aber
    zusätzlich den Grund."""
    values_by_ts: dict[float, list[float]] = {}
    for ts, value in rows:
        values_by_ts.setdefault(ts, []).append(value)
    return {
        ts: (
            tr("{len}× derselbe Zeitstempel — Werte: ", len=len(values))
            + " / ".join(_format_val(v, decimals) for v in values)
        )
        for ts, values in values_by_ts.items()
        if len(values) > 1
    }


def _repetition_reason(
    decimals: str, last_kept_ts: float, last_kept_value: float, tz: ZoneInfo
) -> str:
    precision = tr("3 (Automatisch)") if decimals == "auto" else decimals
    return (
        tr("Gleicher gerundeter Folgewert bei {precision} Nachkommastellen — wie Vorwert {_format_val} um {_format_ts}", precision=precision, _format_val=_format_val(last_kept_value, decimals), _format_ts=_format_ts(last_kept_ts, tz))
    )


def iter_repeated_rows(
    rows: Iterable[tuple[float, float]], decimals: str
) -> Iterator[tuple[float, float]]:
    """Findet aufeinanderfolgende Werte, die nach der Anzeige-Rundung gleich sind.

    Dieselbe Sechs-Stunden-Lebenszeichenregel wie im Live-Schreibpfad bleibt
    erhalten. Dadurch wird eine lange konstante Phase stark verdichtet, ohne
    vollständig aus dem Zeitverlauf zu verschwinden.
    """
    last_kept_ts: float | None = None
    last_kept_value: float | None = None
    for ts, value in rows:
        if should_accept_value(
            "decimals", decimals, last_kept_value, last_kept_ts, value, ts
        ):
            last_kept_ts, last_kept_value = ts, value
        else:
            yield ts, value


def repeated_rows_to_delete(
    rows: Iterable[tuple[float, float]], decimals: str
) -> list[tuple[float, float]]:
    """Materialisierte Variante für begrenzte Zeitfenster und Tests."""
    return list(iter_repeated_rows(rows, decimals))


def detect_repetitions(
    rows: list[tuple[float, float]], decimals: str, tz: ZoneInfo
) -> dict[float, str]:
    """Markiert die von ``repeated_rows_to_delete`` erkannten Zeilen, inkl. Bezug
    auf den beibehaltenen Vorwert, gegen den gerundet verglichen wurde."""
    reasons: dict[float, str] = {}
    last_kept_ts: float | None = None
    last_kept_value: float | None = None
    for ts, value in rows:
        if should_accept_value(
            "decimals", decimals, last_kept_value, last_kept_ts, value, ts
        ):
            last_kept_ts, last_kept_value = ts, value
        else:
            reasons[ts] = _repetition_reason(decimals, last_kept_ts, last_kept_value, tz)
    return reasons


def _counter_decrease_reason(previous_value: float, value: float) -> str:
    difference = previous_value - value
    if previous_value:
        percentage = difference / abs(previous_value) * 100
        return (
            tr("Vorwert {previous_value:.12g} → {value:.12g}; Rückgang um {difference:.12g} ({percentage:.1f} %)", previous_value=previous_value, value=value, difference=difference, percentage=percentage)
        )
    return (
        tr("Vorwert {previous_value:.12g} → {value:.12g}; Rückgang um {difference:.12g}", previous_value=previous_value, value=value, difference=difference)
    )


def _dropped(previous: float, value: float) -> bool:
    """``value`` liegt unter ``previous`` — mit einer Toleranz für Gleitkommarauschen (123,45000000001 → 123,45)."""
    return value < previous - abs(previous) * COUNTER_DROP_TOLERANCE


def _with_lookahead(
    rows: Iterable[tuple[float, float]], tz: ZoneInfo | None = None,
) -> Iterator[tuple[float, float, deque[tuple[float, float]], bool]]:
    """(Zeitstempel, Wert, nächste Zeilen, planmäßiger Rücksetzer) je Zeile, im Streaming.

    Die nächsten Zeilen (mindestens OUTLIER_LOOKAHEAD, soweit vorhanden) sind der laufende Puffer: nur lesen, nicht
    behalten. Mit ``tz`` ist die letzte Angabe True, wenn ein Zähler sich hier planmäßig um Mitternacht zurücksetzt
    (siehe _is_periodic_reset) und nicht bloß aussetzt. Nur dafür wird bis zu COUNTER_OUTAGE_SECONDS vorausgelesen;
    ohne ``tz`` ist sie immer False."""
    iterator = iter(rows)
    buffer: deque[tuple[float, float]] = deque(itertools.islice(iterator, OUTLIER_LOOKAHEAD + 1))
    previous: tuple[float, float] | None = None
    steps: deque[float] = deque(maxlen=COUNTER_STEP_SAMPLES)
    while buffer:
        ts, value = buffer.popleft()
        if len(buffer) < OUTLIER_LOOKAHEAD:
            buffer.extend(itertools.islice(iterator, OUTLIER_LOOKAHEAD - len(buffer)))
        planned = False
        if tz is not None and (previous is None or ts > previous[0]):
            if previous is not None:
                if value > previous[1]:
                    steps.append(value - previous[1])
                elif _dropped(previous[1], value) and _is_periodic_reset(previous[0], ts, previous[1], value, tz):
                    planned = not _outage_ahead(buffer, iterator, ts, previous[1], value, _typical_step(steps))
            previous = (ts, value)
        yield ts, value, buffer, planned


def _outage_ahead(
    buffer: deque[tuple[float, float]], iterator: Iterator[tuple[float, float]],
    ts: float, previous: float, value: float, typical: float | None,
) -> bool:
    """Springt der Stand nach dem Rückgang ``previous`` → ``value`` wieder zurück? Liest dafür in den Puffer voraus."""
    watch = _DropWatch(ts, previous, value, typical)
    position = 0
    while watch.active:
        if position == len(buffer):
            row = next(iterator, None)
            if row is None:
                break
            buffer.append(row)
        watch.follow(*buffer[position])
        position += 1
    return watch.returns is True


def detect_counter_decreases(
    rows: Iterable[tuple[float, float]], tz: ZoneInfo | None = None
) -> dict[float, str]:
    """Markiert den ersten niedrigeren Wert nach einem höheren Zählerstand.

    Ein Rückgang beginnt eine neue mögliche Zählerperiode. Deshalb wird nur
    die Rückgangskante markiert; anschließend steigende Werte werden nicht
    gegen das historische Maximum geprüft. Bei Zeitstempel-Duplikaten bleibt
    das erste Vorkommen die Referenz, passend zur Duplikatbereinigung.

    Mit ``tz`` werden planmäßige Rücksetzer um Mitternacht (siehe _with_lookahead) nicht
    markiert, wie in classify_counter_decreases(). Ohne bleibt es bei jedem Rückgang — so
    die Verdichtung, die jeden Reset-Zeitpunkt als Rohzeile behalten muss.
    """
    decreases: dict[float, str] = {}
    previous_ts: float | None = None
    previous_value: float | None = None
    for ts, value, _ahead, planned in _with_lookahead(rows, tz):
        if previous_ts is not None and ts > previous_ts:
            if previous_value is not None and _dropped(previous_value, value) and not planned:
                decreases[ts] = _counter_decrease_reason(previous_value, value)
            previous_ts, previous_value = ts, value
        elif previous_ts is None:
            previous_ts, previous_value = ts, value
    return decreases


def iter_duplicate_rows_to_delete(
    rows: Iterable[tuple[float, float]],
) -> Iterator[tuple[float, float]]:
    """Streaming-Variante von duplicate_rows_to_delete() mit konstantem statt mit
    der Zeilenzahl wachsendem Speicherbedarf: da rows nach (Zeitstempel, Wert)
    sortiert sind (iter_raw_rows), liegen alle Vorkommen desselben Zeitstempels
    direkt hintereinander — gehalten wird nur das jeweils letzte Vorkommen."""
    pending: tuple[float, float] | None = None
    for row in rows:
        if pending is not None and row[0] == pending[0]:
            yield pending
        pending = row


def iter_identical_duplicate_rows(rows: Iterable[tuple[float, float]]) -> Iterator[tuple[float, float]]:
    """Zeilen, die eine vorangehende Zeile mit GENAU demselben Zeitstempel und Wert wiederholen (für die
    Automatik im Modus „Nur bei gleichem Wert“). rows ist nach (Zeitstempel, Wert) sortiert, gleiche Zeilen
    liegen also direkt hintereinander; eine bleibt je Gruppe erhalten, beim Löschen geht keine Information verloren."""
    previous: tuple[float, float] | None = None
    for row in rows:
        if previous is not None and row[0] == previous[0] and row[1] == previous[1]:
            yield row
        previous = row


def count_duplicates(rows: Iterable[tuple[float, float]]) -> tuple[int, int]:
    """(alle überzähligen Zeilen je Zeitstempel, davon wertgleiche) in EINEM Durchlauf, ohne die Zeilen zu halten."""
    total = identical = 0
    previous: tuple[float, float] | None = None
    for row in rows:
        if previous is not None and row[0] == previous[0]:
            total += 1
            if row[1] == previous[1]:
                identical += 1
        previous = row
    return total, identical


def duplicate_rows_to_delete(rows: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    """Für "Duplikate automatisch entfernen" (Konzept Abschnitt 04): bei jedem
    mehrfach vorkommenden Zeitstempel bleibt genau EIN Vorkommen erhalten — das
    LETZTE in der Reihenfolge (Zeitstempel, Wert), also der größte Wert —,
    alle davor werden zum Löschen vorgeschlagen.

    Das ist genau die Zeile, die nach dem Markieren tatsächlich verschwindet:
    gespeichert wird nur der Zeitstempel samt Anzahl, und
    filter_deleted_occurrences() blendet in derselben Reihenfolge die ersten n
    Vorkommen aus. Vorschau und Wirkung stimmen damit überein. rows muss nach
    (Zeitstempel, Wert) sortiert sein (iter_raw_rows liefert das)."""
    return list(iter_duplicate_rows_to_delete(rows))


def duplicate_rows_in_window(
    data_dir: Path, index: Index, entity_id: str, start_ts: float, end_ts: float, tz: ZoneInfo,
    now: datetime | None = None,
) -> list[tuple[float, float]]:
    """Die Zeilen, die "Duplikate entfernen" im Zeitraum markieren würde. Aufrufer
    hält den Entitäts-Lock. Gemeinsam von der Vorschau und vom Löschen genutzt:
    gelöscht wird, was jetzt gefunden wird, nicht was die Vorschau zeigte.

    iter_raw_rows() statt list_raw_rows(max_rows=...): Duplikate müssen über den
    ganzen gewählten Zeitraum gesucht werden, auch wenn der weit über
    MAX_UI_ANALYSIS_ROWS liegt (z. B. "Gesamt" bei Millionen Rohwerten) — das Cap
    gilt nur für Pfade, die wirklich alle Zeilen materialisieren müssten. Hier hält
    iter_duplicate_rows_to_delete() den Speicherbedarf konstant, da Duplikate dank
    Sortierung immer direkt aufeinanderfolgen."""
    return duplicate_rows_to_delete(iter_raw_rows(data_dir, index, entity_id, start_ts, end_ts, tz, now=now))


def count_duplicate_rows_by_entity(
    data_dir: Path,
    index: Index,
    tz: ZoneInfo,
    window_days: int = 30,
    now: datetime | None = None,
) -> list[dict]:
    """Aufschlüsselung erkannter Duplikate je Entität für die Statistik-
    Übersicht — bewusst auf ein Zeitfenster begrenzt (Standard: letzte 30
    Tage), nicht auf die komplette Historie: anders als weich gelöschte
    Vorkommen (eigene Tabelle, billig abzufragen) sind Duplikate nirgends
    persistiert, eine archiv-weite Suche über Jahre an Rohdaten für jede
    Entität wäre bei mehreren Millionen Zeilen pro Entität spürbar langsam.

    Zählt im Streaming (iter_raw_rows + iter_duplicate_rows_to_delete) statt
    die Zeilen in eine Liste zu lesen: Speicherbedarf und Dauer hängen nicht
    an der Zeilenzahl, und es gibt bewusst KEIN Zeilenlimit. Das frühere
    max_rows_per_entity (MAX_UI_ANALYSIS_ROWS, 500.000) war ein Schutz für
    die Oberfläche; im Hintergrundlauf ließ eine einzige dichte Entität
    (ein Wert alle ~5 s über 30 Tage) ResultLimitExceeded fliegen und den
    ganzen Wartungsplaner-Durchlauf scheitern.

    Gibt nur Entitäten mit mindestens einem gefundenen Duplikat zurück,
    sortiert nach Anzahl absteigend."""
    now = now or datetime.now(tz)
    window_start = (now - timedelta(days=window_days)).timestamp()
    window_end = now.timestamp()
    results: list[dict] = []
    for entity in index.list_entities():
        entity_id = entity["entity_id"]
        rows = iter_raw_rows(data_dir, index, entity_id, window_start, window_end, tz, now=now)
        count, identical = count_duplicates(rows)
        if count:
            results.append({
                "entity_id": entity_id,
                "friendly_name": entity["custom_name"] or entity["friendly_name"],
                "count": count,
                # davon wertgleich: das erledigt die Automatik im Standardmodus (duplicates_auto.py)
                "identical": identical,
            })
    results.sort(key=lambda r: r["count"], reverse=True)
    return results


COUNTER_WINDOW_DAYS = 30
# Fehlwert-Häufung (Meldung): an so vielen verschiedenen Tagen der letzten 14 Tage kehrte ein Rückgang zurück.
COUNTER_PATTERN_DAYS = 14
COUNTER_PATTERN_MIN_DAYS = 3
#: Kleine Rückgänge (der Stand bleibt über COUNTER_RESTART_RATIO des Vorwerts) gelten als Fehlwert, wenn der Vorwert
#: innerhalb dieser Zeit wieder erreicht wird. Bei großen entscheidet der Sprung zurück, siehe _DropWatch.
COUNTER_RETURN_SECONDS = 1800
#: So lange darf ein Aussetzer dauern: Springt der Stand später zurück, bleibt der Rückgang ein Reset.
COUNTER_OUTAGE_SECONDS = 86400
#: Steigt der Stand währenddessen um mehr als diesen Anteil des Rückgangs, zählt der Zähler wieder: ein Reset.
COUNTER_OUTAGE_MAX_RISE = 0.1
#: Fällt der Stand unter diesen Anteil des Vorwerts, kann der Zähler neu begonnen haben (wie counter_rule.RESET_RATIO).
COUNTER_RESTART_RATIO = 0.9
#: Nach einem kleinen Rückgang ist kein Neubeginn zu befürchten. Der Stand darf während des Aussetzers bis zu diesem
#: Anteil weiterzählen: ein Versatz von 1,7 kWh läuft mit, wenn der Boiler gerade heizt.
COUNTER_OUTAGE_MAX_RISE_SMALL = 0.5
#: Rückgänge um weniger als dieses Verhältnis zum Vorwert sind Rauschen der Gleitkommadarstellung, kein Rückgang.
COUNTER_DROP_TOLERANCE = 1e-9


# Zähler mit planmäßigem Rücksetzen (Tages-, Monatsertrag: „… heute“) fallen jede Nacht auf
# nahe 0. Das ist kein Fehler und würde die Meldung dauerhaft füllen.
PERIODIC_RESET_MAX_RATIO = 0.1


def _is_periodic_reset(previous_ts: float, ts: float, previous: float, value: float, tz: ZoneInfo) -> bool:
    """Der Rückgang liegt über einem Kalendertagwechsel und fällt auf höchstens ein Zehntel
    des Vorwerts — so setzt sich ein Tages-, Wochen- oder Monatszähler selbst zurück."""
    if datetime.fromtimestamp(previous_ts, tz).date() == datetime.fromtimestamp(ts, tz).date():
        return False
    return previous > 0 and value <= previous * PERIODIC_RESET_MAX_RATIO


#: „Spitze davor“ aus mehreren Werten: Vor einem Rückgang auf V lagen höchstens so viele Werte über V, und sie
#: reichen höchstens so weit zurück. Danach wieder ein Wert bis V: die Werte dazwischen waren zu hoch, nicht V zu niedrig.
COUNTER_SPIKE_MAX_VALUES = 50
COUNTER_SPIKE_MAX_SECONDS = 86400
#: Bis hierhin zurück wird ein passender Wert gesucht. Liegt er jenseits der Spitzen-Grenze, aber in diesem Fenster,
#: lag der Stand „lange zu hoch“; liegt er noch weiter zurück, bleibt es ein Reset oder Zählertausch.
COUNTER_HIGH_LOOKBACK_SECONDS = 3 * 86400
#: Eine Spitze beginnt mit einem Sprung nach oben: vom letzten passenden Wert zum ersten zu hohen mindestens dieser
#: Anteil des Rückgangs. Ohne die Bedingung fände jeder normal zählende Zähler Stunden vorher einen Wert bis V, und
#: jeder kleine Reset hieße „Spitze davor“ (Demo-Boiler auf der Testinstanz: 122 von 126 Rückgängen).
COUNTER_SPIKE_MIN_JUMP_RATIO = 0.5
#: … und mindestens dieses Vielfache des üblichen Anstiegs (Median der letzten COUNTER_STEP_SAMPLES positiven
#: Schritte). Eine Wallbox steigt beim Laden normal um 5 kWh je Wert; ein Reset um 5 kWh danach ist keine Spitze.
COUNTER_SPIKE_MIN_JUMP_STEPS = 3
COUNTER_STEP_SAMPLES = 100
COUNTER_STEP_MIN_SAMPLES = 10


def _typical_step(steps: Collection[float]) -> float | None:
    """Üblicher Anstieg je Wert: Median der letzten positiven Schritte. None bei weniger als
    COUNTER_STEP_MIN_SAMPLES, sonst bestimmt der Sprung selbst den Median mit."""
    return statistics.median(steps) if len(steps) >= COUNTER_STEP_MIN_SAMPLES else None


class _DropWatch:
    """Beobachtet einen Rückgang, bis feststeht, ob es ein Fehlwert (``returns`` True) oder ein Reset (False) war.

    Entscheidend ist, WIE der Zähler den Vorwert wieder erreicht: Nach einem Aussetzer springt er in einem Schritt
    zurück, nach einem Reset zählt er sich hoch. Ein Sprung ist mindestens COUNTER_SPIKE_MIN_JUMP_RATIO des Rückgangs
    und COUNTER_SPIKE_MIN_JUMP_STEPS des üblichen Anstiegs. Die Uhr allein irrte in beide Richtungen: ein Aussetzer
    von 40 Minuten hieß Reset, ein Sitzungszähler, der seinen alten Stand in 10 Minuten überholt, Fehlwert.

    * Bis COUNTER_RETURN_SECONDS (oder beim ersten Folgewert): Sprung zurück ist ein Fehlwert. Ist der übliche Anstieg
      noch unbekannt, genügt der Anteil am Rückgang. Ein kleiner Rückgang (kein Neubeginn, siehe
      COUNTER_RESTART_RATIO) braucht keinen Sprung.
    * Danach gilt der Rückgang vorläufig als Reset. Ein Sprung zurück binnen COUNTER_OUTAGE_SECONDS macht ihn zum
      Fehlwert, aber nur bei bekanntem üblichen Anstieg und solange der Zähler nicht selbst weitergezählt hat (um
      mehr als COUNTER_OUTAGE_MAX_RISE des Rückgangs, bei kleinen COUNTER_OUTAGE_MAX_RISE_SMALL).
    * Ein kleiner Rückgang ist oft kürzer als drei übliche Schritte, der Sprung zurück hebt sich dann nicht ab. Kehrt
      der Stand in einem Schritt exakt auf den Vorwert zurück, ist es trotzdem ein Fehlwert."""

    def __init__(self, ts: float, previous: float, value: float, typical: float | None) -> None:
        self.ts, self.previous, self.value, self.typical = ts, previous, value, typical
        self.returns: bool | None = None
        self.active = True
        self.marks = [ts]
        self.recovered_value: float | None = None
        self.recovered_after: float | None = None
        self._seen = 0
        self._last = value
        self._rise = 0.0
        self._peak = value
        self._last_ts = ts
        #: Der Stand bleibt nahe am Vorwert: kein Neubeginn (siehe COUNTER_RESTART_RATIO).
        self._small = value >= previous * COUNTER_RESTART_RATIO

    def follow(self, ts: float, value: float) -> None:
        """Nächste Zeile. Weitere Zeilen mit demselben Zeitstempel sind Duplikate und zählen nicht."""
        if ts <= self._last_ts:
            return
        self._seen += 1
        self._rise = max(self._rise, value - self._last)
        self._last, self._last_ts = value, ts
        elapsed = ts - self.ts
        if _dropped(self.previous, value):
            self._peak = max(self._peak, value)
        quick = self._seen == 1 or elapsed <= COUNTER_RETURN_SECONDS
        if not quick:
            self.returns = False
        if not _dropped(self.previous, value):
            self.returns, self.active = self._came_back(quick), False
            self.recovered_value, self.recovered_after = value, elapsed
        elif elapsed > COUNTER_OUTAGE_SECONDS or (not quick and self._counted_on()):
            self.returns, self.active = False, False
        else:
            self.marks.append(ts)

    def _came_back(self, quick: bool) -> bool:
        min_jump = (self.previous - self.value) * COUNTER_SPIKE_MIN_JUMP_RATIO
        jumped = self._rise >= max(min_jump, (self.typical or 0.0) * COUNTER_SPIKE_MIN_JUMP_STEPS)
        if quick:
            return jumped or self._small
        if self._counted_on():
            return False
        exact = self._last - self.previous <= abs(self.previous) * COUNTER_DROP_TOLERANCE
        return (jumped and self.typical is not None) or (self._small and exact and self._rise >= min_jump)

    def _counted_on(self) -> bool:
        share = COUNTER_OUTAGE_MAX_RISE_SMALL if self._small else COUNTER_OUTAGE_MAX_RISE
        return self._peak - self.value > (self.previous - self.value) * share


class _PriorLevels:
    """Die Werte der letzten COUNTER_HIGH_LOOKBACK_SECONDS, so gehalten, dass „letzter Wert bis V“ ohne Durchlaufen
    der ganzen Historie zu finden ist: ein monotoner Stapel (Werte steigend). Ein Wert, auf den später ein gleich hoher
    oder niedrigerer folgt, kann nie der letzte Wert bis V sein und fällt heraus. Für einen steigenden Zähler bleibt der
    Stapel so lang wie das Fenster, deshalb schneidet die Zeitgrenze ihn unten ab."""

    def __init__(self) -> None:
        # [laufende Nummer, Zeitstempel, Wert, Wert der Zeile danach] — der letzte für den Sprung (siehe higher_run)
        self._stack: list[list] = []
        self._head = 0
        self._recent: deque[float] = deque(maxlen=COUNTER_SPIKE_MAX_VALUES)
        self._count = 0
        self._last: list | None = None
        self._steps: deque[float] = deque(maxlen=COUNTER_STEP_SAMPLES)

    def typical_step(self) -> float | None:
        return _typical_step(self._steps)

    def add(self, ts: float, value: float) -> None:
        stack = self._stack
        if self._last is not None:
            self._last[3] = value
            if value > self._last[2]:
                self._steps.append(value - self._last[2])
        while len(stack) > self._head and stack[-1][2] >= value:
            stack.pop()
        self._last = [self._count, ts, value, None]
        stack.append(self._last)
        self._recent.append(ts)
        self._count += 1
        while self._head < len(stack) and ts - stack[self._head][1] > COUNTER_HIGH_LOOKBACK_SECONDS:
            self._head += 1
        if self._head > 1024 and self._head * 2 > len(stack):
            del stack[: self._head]
            self._head = 0

    def higher_run(self, value: float) -> tuple[float, float, float, int, list[float]] | None:
        """Der letzte Wert bis ``value`` im Fenster: (Zeitstempel, Wert, Wert der Zeile danach, Anzahl der Werte danach,
        deren Zeitstempel, sofern höchstens COUNTER_SPIKE_MAX_VALUES). None, wenn es im Fenster keinen gibt."""
        stack, lo, hi = self._stack, self._head, len(self._stack)
        while lo < hi:  # erster Eintrag, der über ``value`` liegt
            mid = (lo + hi) // 2
            if _dropped(stack[mid][2], value):
                hi = mid
            else:
                lo = mid + 1
        if lo == self._head:
            return None
        number, ts, level, after = stack[lo - 1]
        higher = self._count - 1 - number
        stamps = list(self._recent)[-higher:] if 0 < higher <= COUNTER_SPIKE_MAX_VALUES else []
        return ts, level, after, higher, stamps


def classify_counter_decreases(
    rows: Iterable[tuple[float, float]], tz: ZoneInfo | None = None
) -> list[dict]:
    """Rückgänge eines Zählers samt Einordnung — im Streaming, ohne die Zeilen zu halten.

    Ein Rückgang ist wie in detect_counter_decreases() die erste niedrigere Zeile nach einem
    höheren Stand; danach gilt der niedrige Wert als neue Bezugsgröße. ``returns`` ist
    True, wenn der Stand auf den Vorwert zurückspringt (Fehlwert), False, wenn er niedrig bleibt oder sich
    wieder hochzählt (Zählerwechsel oder Rücksetzer), und None, solange die Daten enden, bevor sich das
    entscheiden lässt. Die Regel steht in _DropWatch.

    ``marks`` sind die Zeitstempel, die zu diesem Fehlwert gehören: der Rückgang selbst und alle
    weiteren Zeilen unter dem Vorwert bis zur Rückkehr (100, 0, 0, 0, 100 ergibt drei). Nur bei
    ``returns`` True aussagekräftig, siehe marked_timestamps().

    Mit ``tz`` werden planmäßige Rücksetzer um Mitternacht (siehe _with_lookahead) nicht
    mitgezählt; ohne bleibt es bei jedem Rückgang.

    Bleibt der Stand niedrig, sucht die Einordnung rückwärts den letzten Wert bis zum neuen Wert. Zählt nur, wenn
    es danach mit einem Sprung nach oben weiterging (COUNTER_SPIKE_MIN_JUMP_RATIO des Rückgangs und
    COUNTER_SPIKE_MIN_JUMP_STEPS des üblichen Anstiegs):
    - ``level_before`` und ``spike_marks``: Er liegt nah genug (COUNTER_SPIKE_MAX_VALUES Werte,
      COUNTER_SPIKE_MAX_SECONDS): Die Werte dazwischen waren eine Spitze (einer oder mehrere), der neue Wert ist
      der gute. ``spike_marks`` sind die Zeitstempel der zu hohen Werte, ``level_before`` der Stand davor.
    - ``high_since`` und ``high_level``: Er liegt weiter zurück, aber in COUNTER_HIGH_LOOKBACK_SECONDS: Der Stand
      lag lange zu hoch, ab dem Wert nach ``high_since``. Zu viele Werte für eine Spitze.
    - Sonst ein Reset oder Zählertausch. Was vor dem Anfang der gelesenen Zeilen liegt, sieht die Suche nicht."""
    found: list[dict] = []
    watches: list[_DropWatch] = []
    pending: list[_DropWatch] = []
    previous_ts: float | None = None
    previous_value: float | None = None
    prior = _PriorLevels()
    for ts, value, _ahead, planned in _with_lookahead(rows, tz):
        if previous_ts is None:
            previous_ts, previous_value = ts, value
            prior.add(ts, value)
            continue
        if ts <= previous_ts:
            continue
        for watch in pending:
            watch.follow(ts, value)
        pending = [watch for watch in pending if watch.active]
        if previous_value is not None and _dropped(previous_value, value) and not planned:
            typical = prior.typical_step()
            item = {
                "ts": ts, "previous": previous_value, "value": value,
                "returns": None, "recovered_value": None, "recovered_after": None,
                "marks": [ts],
                "level_before": None, "spike_marks": [], "high_since": None, "high_level": None,
            }
            run = prior.higher_run(value)
            # Mehrere Werte nur mit einem Sprung nach oben am Anfang, groß gegen den Rückgang und gegen den üblichen
            # Anstieg: sonst ist der Zähler normal gestiegen, und es bleibt ein Reset. Bei einem einzelnen Wert (480 →
            # 999.999 → 480,1) zählt nur der übliche Anstieg: Ein normaler Schritt vor einem Aussetzer ist richtig.
            min_jump = (typical or 0.0) * COUNTER_SPIKE_MIN_JUMP_STEPS
            if run is not None and run[3] > 1:
                min_jump = max(min_jump, (previous_value - value) * COUNTER_SPIKE_MIN_JUMP_RATIO)
            if run is not None and run[2] - run[1] >= min_jump:
                level_ts, level, _after, higher, stamps = run
                if stamps and ts - stamps[0] <= COUNTER_SPIKE_MAX_SECONDS:
                    item.update(level_before=level, spike_marks=stamps)  # 480 → 999.999 (→ 999.999) → 480,1
                else:
                    item.update(high_since=level_ts, high_level=level)
            found.append(item)
            watch = _DropWatch(ts, previous_value, value, typical)
            watches.append(watch)
            pending.append(watch)
        prior.add(ts, value)
        previous_ts, previous_value = ts, value
    for item, watch in zip(found, watches):
        item.update(returns=watch.returns, marks=watch.marks)
        # Kehrt der Stand auf den Vorwert zurück, war der niedrige Wert der Fehlwert und keine Spitze davor.
        if item["returns"]:
            item.update(
                recovered_value=watch.recovered_value, recovered_after=watch.recovered_after,
                level_before=None, spike_marks=[], high_since=None, high_level=None,
            )
    return found


def marked_timestamps(decreases: Iterable[dict]) -> list[float]:
    """Alle Zeitstempel, die zu den zurückkehrenden Rückgängen gehören (Rückgang plus weitere niedrige Werte bis
    zur Rückkehr), aufsteigend und ohne Doppelte. Einzige Quelle für Sammelmarkierung und Regel."""
    return sorted({ts for item in decreases if item["returns"] for ts in item["marks"]})


COUNTER_MODE_RESETS = "resets"


def is_plain_reset(item: dict) -> bool:
    """Ein Rückgang, der niedrig bleibt und keine Spitze davor hat, auch keine lange: ein Reset oder Zählerwechsel."""
    return item["returns"] is False and item["level_before"] is None and item.get("high_since") is None


def without_resets(decreases: list[dict]) -> list[dict]:
    """Die Rückgänge ohne die Resets. Gilt für Zähler im Modus „Nur Fehlwerte melden“ (``resets``): ein Reset
    ist dort normal, Fehlwert, Spitze und „noch offen“ bleiben gemeldet. Einzige Stelle für diese Auswahl."""
    return [item for item in decreases if not is_plain_reset(item)]


def counter_reset_timestamps(rows: Iterable[tuple[float, float]], tz: ZoneInfo) -> set[float]:
    """Zeitstempel der Resets eines Zählers (siehe is_plain_reset), für die Zählung der Bereinigungsansicht
    und der Datenqualität im Modus ``resets``."""
    return {item["ts"] for item in classify_counter_decreases(rows, tz) if is_plain_reset(item)}


def scan_counter_decreases(
    data_dir: Path,
    index: Index,
    tz: ZoneInfo,
    window_days: int = COUNTER_WINDOW_DAYS,
    now: datetime | None = None,
    entity_ids: Collection[str] | None = None,
) -> list[dict]:
    """Zählerrückgänge der letzten Tage je Zähler (state_class total_increasing) für die Meldung
    und den Housekeeping-Abschnitt. Dasselbe Streaming und dieselbe Fensterbegrenzung wie
    count_duplicate_rows_by_entity(): eine Suche über die ganze Historie wäre bei Millionen
    Zeilen spürbar langsam, und ein Rückgang von vor Monaten ist längst entschieden."""
    now = now or datetime.now(tz)
    window_start = (now - timedelta(days=window_days)).timestamp()
    window_end = now.timestamp()
    results: list[dict] = []
    for entity in index.list_entities():
        if entity["state_class"] != "total_increasing" or entity["counter_decreases"] == "allow":
            continue
        entity_id = entity["entity_id"]
        if entity_ids is not None and entity_id not in entity_ids:
            continue
        decreases = classify_counter_decreases(
            iter_raw_rows(data_dir, index, entity_id, window_start, window_end, tz, now=now), tz
        )
        if entity["counter_decreases"] == COUNTER_MODE_RESETS:
            decreases = without_resets(decreases)
        if not decreases:
            continue
        last = decreases[-1]
        results.append({
            "entity_id": entity_id,
            "friendly_name": entity["custom_name"] or entity["friendly_name"],
            "unit": entity["unit"],
            "decimals": entity["decimals"],
            "count": len(decreases),
            # Rückgänge, nicht Werte: ein Aussetzer aus 31 Nullen ist ein Rückgang (Meldung „Bei {count} davon“).
            "returning": sum(1 for item in decreases if item["returns"]),
            "returning_days": sorted({
                datetime.fromtimestamp(item["ts"], tz).date().isoformat()
                for item in decreases
                if item["returns"] and item["ts"] >= now.timestamp() - COUNTER_PATTERN_DAYS * 86400
            }),
            "last": {
                **{
                    key: last[key]
                    for key in (
                        "ts", "previous", "value", "returns", "recovered_value", "recovered_after", "level_before",
                        "high_since", "high_level",
                    )
                },
                "spike_count": len(last["spike_marks"]),
            },
        })
    results.sort(key=lambda r: r["last"]["ts"], reverse=True)
    return results


def detect_gaps(
    rows: list[tuple[float, float]],
    threshold_minutes: float | None,
    decimals: str,
    tz: ZoneInfo,
    receive_gaps: list[tuple[float, float]] | None = None,
    stored_until: float | None = None,
) -> dict[float, str]:
    """Markiert den Zeitstempel NACH einer Lücke, die den je Entität konfigurierten
    Minuten-Schwellwert überschreitet (Konfigurationsseite der Entität) — bewusst
    ein fester, vom Nutzer gewählter Schwellwert statt einer automatisch aus dem
    Median abgeleiteten Heuristik: der Nutzer kennt das erwartete Sendeintervall
    seiner Entität besser als ein Median, der bei vielen Nachzüglern selbst schon
    verzerrt sein kann. threshold_minutes=None ("Aus" in der Konfiguration)
    liefert immer {} (keine Lücken-Erkennung).

    Mit ``receive_gaps`` (Entitäten mit Filter oder Auflösung, siehe ``gap_options``) zählen die Pausen zwischen
    empfangenen Werten, nicht die zwischen gespeicherten."""
    if threshold_minutes is None or len(rows) < 2 and not receive_gaps:
        return {}
    detector = GapDetector(threshold_minutes, receive_gaps, stored_until, decimals=decimals, tz=tz)
    flagged: dict[float, str] = {}
    previous: tuple[float, float] | None = None
    for ts, value in rows:
        reason = detector.check(ts, previous[0] if previous else None, previous[1] if previous else None)
        if reason is not None:
            flagged[ts] = reason
        previous = (ts, value)
    return flagged


def detect_outliers(
    rows: list[tuple[float, float]],
    factor: float | None,
    decimals: str,
    tz: ZoneInfo,
    mode: str = "standard",
    accepted_jumps: Sequence[float] = (),
) -> dict[float, str]:
    """Ausreißer einer bereits materialisierten Zeilenliste (kurze Zeiträume der
    Bereinigungs-/Korrektur-Ansicht, die nicht über den Streaming-Pfad laufen).

    Bewusst nur eine Hülle um OutlierDetector: hier stand früher eine ZWEITE,
    anders rechnende Regel, wodurch dieselbe Entität je nach gewähltem Zeitraum
    unterschiedlich viele Ausreißer zeigte (kurze Zeiträume: Sprung zum Vorwert,
    gemessen am Mittelwert der Beträge — "Jahr"/"Gesamt": die Regel von
    analyze_raw_rows_page). Es gibt jetzt genau eine Regel; die beiden Pfade
    unterscheiden sich nur noch darin, ob alle Zeilen im Speicher stehen.

    factor=None ("Aus" in der Konfiguration) liefert immer {}."""
    if factor is None or len(rows) < 2:
        return {}
    detector = OutlierDetector(factor=factor, mode=mode, decimals=decimals, tz=tz, accepted_jumps=accepted_jumps)
    flagged: dict[float, str] = {}
    for ts, value, ahead, _planned in _with_lookahead(rows):
        reason = detector.check(ts, value, ahead[0] if ahead else None, ahead)
        if reason is not None and ts not in flagged:
            flagged[ts] = reason
    return flagged


def window_findings(
    data_dir: Path, index: Index, entity_id: str, rows: list[tuple[float, float]], start_ts: float, end_ts: float,
    tz: ZoneInfo, *, now: datetime, factor: float | None, decimals: str, mode: str, counter: bool, resets_normal: bool,
) -> tuple[dict[float, str], dict[float, str]]:
    """(Ausreißer, Zählerrückgänge) der Zeilen ``rows`` eines Zeitraums, erkannt mit den Werten davor und danach
    (siehe rows_around): Zeitstempel → Begründung. ``counter``/``resets_normal`` wie in analyze_raw_rows_page()."""
    before, after = rows_around(data_dir, index, entity_id, start_ts, end_ts, tz, now=now)
    context = [*before, *rows, *after]
    own = {ts for ts, _value in rows}
    if counter:
        resets = counter_reset_timestamps(context, tz) if resets_normal else set()
        reported = own - resets
        decreases = {ts: why for ts, why in detect_counter_decreases(context, tz).items() if ts in reported}
    else:
        decreases = {}
    outliers = detect_outliers(
        context, factor, decimals, tz, mode=mode, accepted_jumps=accepted_jumps(index, entity_id) if mode == "counter" else (),
    )
    return {ts: why for ts, why in outliers.items() if ts in own}, decreases


#: Herkunft einer Markierung (Reiter „Markiert“, „Verlauf“): was die Chargen auslöste.
MARK_SOURCES = (
    "manual", "duplicates", "repetitions", "counter_bulk", "counter_rule", "counter_spike", "duplicates_auto", "incident",
)


def soft_delete(
    index: Index, entity_id: str, timestamps: list[float], deleted_at: float | None = None,
    source: str = "manual", trigger: str = "manual", values: list[float | None] | None = None,
) -> None:
    """``values`` (parallel zu timestamps): die Werte der markierten Zeilen, wo bekannt. Nur sie unterscheiden bei
    mehreren Zeilen mit demselben Zeitstempel, welche gemeint ist; ohne Wert trifft es die erste in der Reihenfolge
    (Zeitstempel, Wert)."""
    started_at = time.time()
    deleted_at = started_at if deleted_at is None else deleted_at
    index.mark_deleted(entity_id, timestamps, deleted_at=deleted_at, values=values)
    if timestamps:
        index.invalidate_counter_decrease_snapshot_for(entity_id)
        index.log_entity_action(
            entity_id, "mark", trigger, started_at, time.time(), "success",
            rows_affected=len(timestamps),
            detail=json.dumps({"source": source if source in MARK_SOURCES else "manual", "batch": deleted_at}),
        )


def undo_last_delete(index: Index, entity_id: str) -> int:
    """Macht die zuletzt gelöschte Charge rückgängig (ein Klick = ein 'Löschen'-Vorgang
    rückgängig, wie im Konzept-Mockup "Rückgängig" beschrieben)."""
    started_at = time.time()
    count = index.undo_last_deleted_batch(entity_id)
    if count:
        index.log_entity_action(
            entity_id, "undo", "manual", started_at, time.time(), "success",
            rows_affected=count, detail=json.dumps({"mode": "last"}),
        )
    return count


def undo_delete_batch(index: Index, entity_id: str, deleted_at: float) -> int:
    """Macht GENAU die Charge mit diesem deleted_at rückgängig, nicht die jüngste.
    Zwischen "Löschen" und "Rückgängig" kann eine andere Charge entstanden sein
    (Zählerregel im Hintergrund, zweiter Tab); undo_last_delete() würde dann
    deren Markierungen zurücknehmen. Wiederholtes Absenden ist harmlos: die
    Charge ist beim zweiten Mal weg, es wird nichts weiter zurückgenommen."""
    started_at = time.time()
    count = index.undo_deleted_batch(entity_id, deleted_at)
    if count:
        index.log_entity_action(
            entity_id, "undo", "manual", started_at, time.time(), "success",
            rows_affected=count, detail=json.dumps({"mode": "batch", "batch": deleted_at}),
        )
    return count


def _group_by_month(ts_counts: dict[float, int], tz: ZoneInfo) -> dict[str, DeletedCounts]:
    """Gruppiert EINMAL nach Kalendermonat (dieselbe "YYYY-MM"-Zuordnung wie
    hotbuffer.month_key()/die Archiv-Dateinamen "YYYY-MM.parquet") — Grundlage
    für einen O(1)-Nachschlag je Archiv-Monat (path.stem direkt als Schlüssel)
    statt eines erneuten linearen Scans über ALLE markierten Zeitstempel für
    JEDEN einzelnen Archiv-Monat. Bei einer Entität mit sehr vielen markierten
    Löschungen UND vielen Archiv-Monaten (z. B. 620.000 Zeilen × 151 Monate)
    summierte sich das bisher zu zig Millionen Vergleichen und machte allein
    die (rein lesende!) Einstellungen-Vorschau mehrere Sekunden langsam."""
    by_month: dict[str, DeletedCounts] = {}
    marked_values = deleted_values_of(ts_counts)
    for ts, count in ts_counts.items():
        month = by_month.setdefault(month_key(ts, tz), DeletedCounts())
        month[ts] = count
        if ts in marked_values:
            month.values_by_ts[ts] = marked_values[ts]
    return by_month


def preview_purge(
    data_dir: Path, index: Index, tz: ZoneInfo, now: datetime | None = None,
    entity_ids: list[str] | None = None,
) -> dict:
    """Ermittelt exakt, welche Soft-Deletes der manuelle Purge entfernen kann.

    Es werden nur Zeitstempelspalten und der aktuelle Hot Buffer gelesen. Archiv,
    Rollups, Indexzähler und Löschmarkierungen bleiben unverändert.

    ``entity_ids`` beschränkt auf diese Entitäten (Reiter „Markiert“ einer
    einzelnen Entität); None = alle.
    """
    now = now or datetime.now(tz)
    rows: list[dict] = []
    totals = {
        "marked_rows": 0,
        "removable_rows": 0,
        "hot_rows": 0,
        "archive_rows": 0,
        "archive_months": 0,
        "entities_affected": 0,
        "not_removable_rows": 0,
    }

    def consume(timestamps: list[float], remaining: dict[float, int]) -> int:
        removed = 0
        for ts in timestamps:
            if remaining.get(ts, 0) > 0:
                remaining[ts] -= 1
                removed += 1
        return removed

    for entity in _entities_in_scope(index, entity_ids):
        entity_id = entity["entity_id"]
        deleted = index.get_deleted_counts_for_entity(entity_id)
        marked = sum(deleted.values())
        if not marked:
            continue
        remaining = dict(deleted)
        hot_rows = 0
        archive_rows = 0
        archive_months = 0

        hot_file = hot_path(data_dir, entity_id, now.timestamp(), tz)
        if hot_file.exists():
            hot_rows = consume([ts for ts, _ in read_rows(hot_file)], remaining)

        archive_dir = entity_dir(data_dir, "archive", entity_id)
        if archive_dir.exists():
            # Nur Monate öffnen, die überhaupt eine markierte Zeile enthalten
            # können (wie purge_archived_months()) — sonst würde jede
            # Vorschau alle Archiv-Monate der Entität vollständig lesen, auch
            # wenn nur ein einzelner Monat betroffen ist (ZP-005 in
            # PERFORMANCE.md). Einmal gruppiert statt pro Monat neu gescannt,
            # siehe _group_by_month().
            remaining_by_month = _group_by_month(remaining, tz)
            for path in parquet_files(archive_dir):
                if path.stem not in remaining_by_month:
                    continue
                table = pq.read_table(path, columns=["ts"])
                removed = consume(table.column("ts").to_pylist(), remaining)
                if removed:
                    archive_rows += removed
                    archive_months += 1

        removable = hot_rows + archive_rows
        not_removable = max(0, marked - removable)
        if removable:
            totals["entities_affected"] += 1
        totals["marked_rows"] += marked
        totals["removable_rows"] += removable
        totals["hot_rows"] += hot_rows
        totals["archive_rows"] += archive_rows
        totals["archive_months"] += archive_months
        totals["not_removable_rows"] += not_removable
        rows.append({
            "entity_id": entity_id,
            "friendly_name": entity["friendly_name"],
            "marked_rows": marked,
            "removable_rows": removable,
            "hot_rows": hot_rows,
            "archive_rows": archive_rows,
            "archive_months": archive_months,
            "not_removable_rows": not_removable,
        })

    rows.sort(key=lambda row: (-row["removable_rows"], row["entity_id"]))
    return {"totals": totals, "rows": rows}


def _entities_in_scope(index: Index, entity_ids: list[str] | None):
    """Alle Entitäten, oder nur die genannten (Purge einer einzelnen Entität)."""
    entities = index.list_entities()
    if entity_ids is None:
        return entities
    wanted = set(entity_ids)
    return [entity for entity in entities if entity["entity_id"] in wanted]


def purge_hot_buffer(
    data_dir: Path, index: Index, tz: ZoneInfo, now: datetime | None = None, older_than: float | None = None,
    entity_ids: list[str] | None = None,
) -> int:
    """Entfernt weich gelöschte Vorkommen physisch aus dem Hot Buffer (laufender
    Monat, unkomprimiertes CSV) — der laufende Monat hat keine Rollup-Datei,
    seine Aggregation wird bei jeder Abfrage ohnehin live aus dem Hot Buffer
    berechnet (siehe query.py), ein Purge hier ist deshalb ein reiner
    CSV-Rewrite ohne Rollup-Folgeaufwand. Für bereits archivierte Monate siehe
    purge_archived_months() (Parquet-Rewrite + Rollup-Neuberechnung).

    ``older_than`` (siehe Index.get_deleted_counts_for_entity()) beschränkt auf
    Markierungen, die mindestens so alt sind — für die automatische
    Bereinigung (background.py). Der manuelle Purge lässt es weg.

    ``entity_ids`` beschränkt auf diese Entitäten, None = alle.

    Gibt die Anzahl tatsächlich physisch entfernter Zeilen zurück."""
    now = now or datetime.now(tz)
    current_month_start = datetime(now.year, now.month, 1, tzinfo=tz).timestamp()
    purged_total = 0
    for entity in _entities_in_scope(index, entity_ids):
        entity_id = entity["entity_id"]
        deleted = index.get_deleted_counts_for_entity(entity_id, older_than=older_than)
        relevant = deleted.subset(lambda ts: ts >= current_month_start)
        if not relevant:
            continue
        path = hot_path(data_dir, entity_id, now.timestamp(), tz)
        records = hotbuffer.read_full_rows(path)
        if not records:
            continue
        # Je Zeitstempel fallen die ersten n Vorkommen in der Reihenfolge
        # (Zeitstempel, Wert) weg — dieselbe wie in der Anzeige. Die Dateireihenfolge
        # würde bei Duplikaten mit verschiedenen Werten die andere Zeile treffen.
        positions: dict[float, list[int]] = {}
        for position, record in enumerate(records):
            if record[0] in relevant:
                positions.setdefault(record[0], []).append(position)
        drop: set[int] = set()
        removed_timestamps: list[float] = []
        marked_values = deleted_values_of(relevant)
        for ts, found in positions.items():
            found.sort(key=lambda position: records[position][1])
            for index_in_found in sorted(marked_positions(
                [records[position][1] for position in found], relevant[ts], marked_values.get(ts, [])
            )):
                drop.add(found[index_in_found])
                removed_timestamps.append(ts)
        kept_records: list[hotbuffer.HotRecord] = [
            record for position, record in enumerate(records) if position not in drop
        ]
        if not removed_timestamps:
            continue
        hotbuffer.write_records(path, kept_records)
        index.remove_deleted_points(entity_id, removed_timestamps, older_than=older_than)
        index.add_row_count(entity_id, -len(removed_timestamps))
        purged_total += len(removed_timestamps)
    return purged_total


def _update_first_ts_after_archive_purge(data_dir: Path, index: Index, entity_id: str, tz: ZoneInfo, now: datetime) -> None:
    """Nur relevant, wenn ein Archiv-Purge den ältesten Monat einer Entität
    komplett geleert hat (jeder Rohwert des Monats war weich gelöscht) — dann
    zeigt first_ts sonst weiter auf eine nicht mehr existierende Datei."""
    archive_dir = entity_dir(data_dir, "archive", entity_id)
    remaining = parquet_files(archive_dir)
    new_first_ts: float | None = None
    if remaining:
        table = pq.read_table(remaining[0], columns=["ts"])
        if table.num_rows:
            new_first_ts = min(table.column("ts").to_pylist())
    else:
        hot_file = hot_path(data_dir, entity_id, now.timestamp(), tz)
        rows = read_rows(hot_file) if hot_file.exists() else []
        if rows:
            new_first_ts = min(ts for ts, _ in rows)
    index.set_first_ts(entity_id, new_first_ts)


def purge_archived_months(
    data_dir: Path,
    index: Index,
    tz: ZoneInfo,
    now: datetime | None = None,
    on_month: Callable[[int, str], None] | None = None,
    older_than: float | None = None,
    entity_ids: list[str] | None = None,
) -> dict:
    """Entfernt weich gelöschte Vorkommen physisch aus bereits archivierten
    Monaten — schreibt die betroffene Parquet-Datei ohne die gelöschten
    Zeilen neu (Rest des Monats unverändert) und berechnet die zugehörigen
    Rollup-Zeilen (fein/Monat, bei Zähler-Entitäten ggf. ein bereits
    berechnetes Jahr) über rollup.replace_month() passend neu. Ergänzt
    purge_hot_buffer() um den bisher fehlenden Teil (Konzept, "Offene
    Punkte") — eine echte Archivdatei wird angefasst, deshalb läuft das immer
    unter der globalen Sperre (coordinator.exclusive()), egal ob der Aufrufer
    der manuelle Button oder die automatische Bereinigung (background.py) ist.

    ``older_than`` (siehe Index.get_deleted_counts_for_entity()) beschränkt auf
    Markierungen, die mindestens so alt sind — nur von der Automatik gesetzt,
    damit "Rückgängig" für eine gerade erst markierte Charge nicht ins Leere
    läuft. Der manuelle Purge lässt es weg und sieht wie bisher alles.

    ``on_month`` wird nach jedem tatsächlich neu geschriebenen Monat mit
    (Anzahl bisher, "entity_id 2024-03") gerufen — die Fortschrittsanzeige der
    Einstellungen hängt daran. Gemessen an einem echten Bestand entfallen von
    rund 20 Sekunden Gesamtdauer 15,6 auf die Rollup-Neuberechnung über 163
    Monate, der Zähler läuft also fein genug, um überhaupt etwas zu zeigen.
    Bewusst nur hier und nicht in purge_hot_buffer(): der Hot Buffer ist eine
    CSV je Entität für den laufenden Monat und in Bruchteilen einer Sekunde
    durch.

    ``entity_ids`` beschränkt auf diese Entitäten, None = alle.

    Gibt eine Zusammenfassung zurück (rows_purged, months_purged)."""
    now = now or datetime.now(tz)
    rows_purged = 0
    months_purged = 0
    for entity in _entities_in_scope(index, entity_ids):
        entity_id = entity["entity_id"]
        aggregation_type = entity["aggregation_type"]
        hourly_rollup = bool(entity["hourly_rollup"])
        deleted = index.get_deleted_counts_for_entity(entity_id, older_than=older_than)
        if not deleted:
            continue
        archive_dir = entity_dir(data_dir, "archive", entity_id)
        if not archive_dir.exists():
            continue
        entity_had_emptied_month = False
        # Einmal gruppiert statt für jeden Archiv-Monat erneut über ALLE
        # markierten Zeitstempel dieser Entität zu scannen, siehe
        # _group_by_month().
        deleted_by_month = _group_by_month(deleted, tz)
        for path in parquet_files(archive_dir):
            relevant = deleted_by_month.get(path.stem)
            if not relevant:
                continue
            year_str, month_str = path.stem.split("-")
            year, month = int(year_str), int(month_str)

            rows = sorted(_read_archive_month_full(path), key=lambda r: (r[0], r[1]))
            kept = filter_deleted_occurrences(rows, relevant)
            removed = len(rows) - len(kept)
            if removed == 0:
                continue

            old_size = path.stat().st_size
            removed_timestamps = [ts for ts, count in relevant.items() for _ in range(count)]
            # Der Marker hält fest, was nach dem Ersetzen der Datei noch zu tun ist (Zähler, Größe, Markierungen):
            # Stürzt der Vorgang dazwischen ab, holt finish_interrupted_purges das beim Start nach.
            token = uuid.uuid4().hex
            purge_note = {
                "purge": {
                    "entity_id": entity_id, "old_rows": len(rows), "removed": removed, "old_size": old_size,
                    "timestamps": removed_timestamps, "older_than": older_than, "token": token,
                }
            }
            with rollup.pending(path, purge_note) as marker, rollup.following_month_current(
                data_dir, entity_id, aggregation_type, year, month, tz, index
            ):
                if kept:
                    kept_table = _archive_month_table(path, kept)
                    rollup.write_archive_pending(marker, lambda path=path, table=kept_table: write_file_atomically(
                        path, lambda tmp: write_archive_table(table, tmp)
                    ))
                    rollup.replace_month(
                        data_dir, entity_id, aggregation_type, kept_table, year, month, tz,
                        hourly_rollup=hourly_rollup, index=index,
                    )
                    new_size = path.stat().st_size
                else:
                    # Jeder Rohwert dieses Monats war weich gelöscht — Archivdatei
                    # und zugehörige Rollup-Zeilen komplett entfernen statt eine
                    # leere Parquet-Datei/eine Monats-Zeile ohne Grundlage zu behalten.
                    path.unlink()
                    rollup.remove_month(
                        data_dir, entity_id, aggregation_type, year, month, tz, hourly_rollup=hourly_rollup
                    )
                    new_size = 0
                    entity_had_emptied_month = True
                # Noch unter dem Marker: erst danach gilt der Purge als vollständig (eine Transaktion, siehe
                # Index.apply_archive_purge).
                index.apply_archive_purge(
                    entity_id, removed, new_size - old_size, removed_timestamps, older_than, token
                )
            index.forget_archive_purge(token)

            rows_purged += removed
            months_purged += 1
            if on_month is not None:
                on_month(months_purged, f"{entity_id} {path.stem}")

        if entity_had_emptied_month:
            _update_first_ts_after_archive_purge(data_dir, index, entity_id, tz, now)

    return {"rows_purged": rows_purged, "months_purged": months_purged}


def finish_interrupted_purges(data_dir: Path, index: Index, tz: ZoneInfo, now: datetime | None = None) -> int:
    """Zieht beim Start nach, was ein abgestürzter Archiv-Purge nicht mehr verbucht hat: Stand der Archivdatei prüfen
    (Zeilenzahl; fehlt die Datei, war der Monat ganz geleert). Ist sie ersetzt, werden Zeilenzahl, Größe und
    Markierungen nachgezogen (einmalig, über das Token); ist sie unverändert, bleiben die Markierungen stehen und der
    nächste Purge entfernt die Zeilen. Der Marker bleibt liegen, rollup.repair_pending() rechnet danach das Rollup.
    Gibt die Zahl nachgezogener Monate zurück."""
    now = now or datetime.now(tz)
    finished = 0
    for marker in sorted((data_dir / "archive").glob(f"*/*{rollup.PENDING_SUFFIX}")):
        try:
            note = json.loads(marker.read_text(encoding="utf-8")).get("purge")
        except (OSError, ValueError, AttributeError):
            continue
        if not note:
            continue
        archive_path = marker.with_suffix(".parquet")
        entity_id = note["entity_id"]
        if index.get_entity(entity_id) is None:
            continue
        if archive_path.exists():
            if pq.ParquetFile(archive_path).metadata.num_rows != note["old_rows"] - note["removed"]:
                continue  # Datei wurde nicht ersetzt
            new_size = archive_path.stat().st_size
        else:
            new_size = 0
        if index.apply_archive_purge(
            entity_id, note["removed"], new_size - note["old_size"], note["timestamps"], note["older_than"],
            note["token"],
        ):
            finished += 1
        if new_size == 0:
            _update_first_ts_after_archive_purge(data_dir, index, entity_id, tz, now)
        index.forget_archive_purge(note["token"])
        marker.write_text("", encoding="utf-8")  # nichts mehr nachzuziehen; das Rollup folgt in repair_pending
    return finished


def read_values_for_timestamps(
    data_dir: Path, entity_id: str, timestamps: list[float], tz: ZoneInfo, now: datetime | None = None
) -> dict[float, float]:
    """Liest den Rohwert zu einer Menge bestimmter Zeitstempel einer Entität —
    rein lesend, für die Detailansicht markierter Datensätze (Housekeeping →
    Speicherplatz → "Markierte Datensätze anzeigen"): ein weich gelöschter
    Zeitstempel wird aus allen normalen Ansichten rausgefiltert (siehe
    Modul-Docstring), sein Wert steht sonst nirgends mehr. Liest NUR die
    Monate, die unter den übergebenen Zeitstempeln tatsächlich vorkommen —
    bei einer paginierten Detailseite (20-200 Zeilen) sind das meist nur eine
    Handvoll Dateien, nie die komplette Historie einer Entität.

    Ein Zeitstempel ohne Treffer (Rohdaten inzwischen anderweitig entfernt,
    z. B. durch einen bereits erfolgten Purge) fehlt im Ergebnis-dict statt
    mit None aufzutauchen — der Aufrufer zeigt dafür „—"."""
    now = now or datetime.now(tz)
    by_month = _group_by_month({ts: 1 for ts in timestamps}, tz)
    current_month = month_key(now.timestamp(), tz)
    values: dict[float, float] = {}
    for month, wanted in by_month.items():
        if month == current_month:
            path = hot_path(data_dir, entity_id, now.timestamp(), tz)
            if not path.exists():
                continue
            for ts, value in read_rows(path):
                if ts in wanted:
                    values[ts] = value
        else:
            archive_path = entity_dir(data_dir, "archive", entity_id) / f"{month}.parquet"
            if not archive_path.exists():
                continue
            table = pq.read_table(archive_path, columns=["ts", "value"])
            for ts, value in zip(table.column("ts").to_pylist(), table.column("value").to_pylist()):
                if ts in wanted:
                    values[ts] = value
    return values


# -- Bearbeitungsbereich: nachträgliches Hinzufügen/Korrigieren von Rohwerten --
#
# Ergänzt die reine Löschung oben um die beiden fehlenden Bausteine eines
# "richtigen" Editors (Konzept-Erweiterung "Bearbeitungsbereich") — z. B. um
# eine Lücke zu schließen, die ein Sensor-Aussetzer hinterlassen hat, oder um
# einen einzelnen, offensichtlich falschen Messwert zu korrigieren, ohne ihn
# erst löschen und den richtigen Wert separat nachtragen zu müssen. Beide
# respektieren dieselbe Zwei-Speicherorte-Aufteilung wie alles andere in
# diesem Modul: der laufende Monat (Hot Buffer, reines CSV) wird direkt
# angefasst, ein bereits archivierter Monat (Parquet, unveränderlich) wird
# komplett neu geschrieben plus die zugehörigen Rollup-Zeilen neu berechnet
# (derselbe Ablauf wie purge_archived_months() oben).


def _archive_month_table(archive_path: Path, rows: list[tuple]) -> pa.Table:
    """Die Zeilen (ts, value, min, max) als Tabelle, mit den Event-IDs aus der bisherigen Datei. Ohne sie wäre ein
    empfangener Wert oder ein Lebenszeichen später nicht mehr von einem importierten zu unterscheiden."""
    columns = {
        "ts": [r[0] for r in rows],
        "value": [r[1] for r in rows],
        "min_value": [r[2] for r in rows],
        "max_value": [r[3] for r in rows],
    }
    if archive_path.exists() and "event_id" in pq.read_schema(archive_path).names:
        old = pq.read_table(archive_path, columns=["ts", "value", "event_id"])
        exact: dict[tuple[float, float], list[str | None]] = {}
        for ts, value, event_id in zip(*(old.column(name).to_pylist() for name in ("ts", "value", "event_id")), strict=True):
            exact.setdefault((ts, value), []).append(event_id)
        event_ids = [ids.pop(0) if (ids := exact.get((r[0], r[1]))) and r[2] is None else None for r in rows]
        # Ein korrigierter Wert behält die ID seiner Zeile, wie im laufenden Monat.
        left = {ts: ids for (ts, _value), ids in exact.items() if ids}
        for position, row in enumerate(rows):
            if event_ids[position] is None and row[2] is None and left.get(row[0]) and (row[0], row[1]) not in exact:
                event_ids[position] = left[row[0]].pop(0)
        columns["event_id"] = pa.array(event_ids, type=pa.string())
    return pa.table(columns)


def _rewrite_archive_month(
    data_dir: Path, index: Index, entity_id: str, aggregation_type: str,
    rows: list[tuple[float, float, float | None, float | None]],
    year: int, month: int, tz: ZoneInfo, hourly_rollup: bool = False,
) -> None:
    """Schreibt einen archivierten Monat komplett neu aus `rows` (ts, value,
    min_value, max_value — bereits sortiert, inkl. der Änderung) und
    berechnet die Rollup-Zeilen dieses Monats neu — gemeinsam von
    add_raw_value()/correct_raw_value() genutzt, dieselbe atomare
    tmp-Datei-plus-rename-Technik wie überall sonst in diesem Modul, damit
    ein Absturz mittendrin nie eine halb geschriebene Archivdatei
    hinterlässt. min_value/max_value müssen mitgeführt werden, sonst würde
    jede Korrektur/jedes Hinzufügen in einem Monat, der Standard-
    Auflösungs-Zeilen (Ø je Zeitfenster) enthält, deren Min/Max-Spalten für
    alle unberührten Zeilen des Monats stillschweigend löschen."""
    archive_path = entity_dir(data_dir, "archive", entity_id) / f"{year:04d}-{month:02d}.parquet"
    old_size = archive_path.stat().st_size if archive_path.exists() else 0
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    table = _archive_month_table(archive_path, rows)
    with rollup.pending(archive_path) as marker, rollup.following_month_current(
        data_dir, entity_id, aggregation_type, year, month, tz, index
    ):
        # Wie die Rotation: eindeutiger Temp-Name, fsync vor dem Umbenennen, Aufräumen bei Fehler
        # (z. B. Platte voll) — ein fester „.tmp“-Name blieb bei einem Abbruch als Rest liegen.
        rollup.write_archive_pending(
            marker, lambda: write_file_atomically(archive_path, lambda tmp: write_archive_table(table, tmp))
        )
        rollup.replace_month(
            data_dir, entity_id, aggregation_type, table, year, month, tz, hourly_rollup=hourly_rollup, index=index
        )
    new_size = archive_path.stat().st_size
    index.add_size_bytes(entity_id, new_size - old_size)


def _read_archive_month_full(
    archive_path: Path,
) -> list[tuple[float, float, float | None, float | None]]:
    """Liest einen archivierten Monat als (ts, value, min_value, max_value).
    Ältere Archivdateien (vor der Standard-Auflösung) kennen die beiden
    letzten Spalten noch nicht — dann werden sie als None aufgefüllt, statt
    dass das Lesen mit KeyError abbricht."""
    table = pq.read_table(archive_path)
    ts_col = table.column("ts").to_pylist()
    value_col = table.column("value").to_pylist()
    min_col = (
        table.column("min_value").to_pylist()
        if "min_value" in table.column_names
        else [None] * len(ts_col)
    )
    max_col = (
        table.column("max_value").to_pylist()
        if "max_value" in table.column_names
        else [None] * len(ts_col)
    )
    return list(zip(ts_col, value_col, min_col, max_col))


def add_raw_value(
    data_dir: Path, index: Index, entity_id: str, ts: float, value: float, tz: ZoneInfo, now: datetime | None = None
) -> None:
    """Fügt einen einzelnen Rohwert nachträglich ein. Landet je nach Zeitpunkt
    entweder im Hot Buffer (laufender Monat, reiner CSV-Anhang — die Zeile
    muss dafür nicht einmal chronologisch letzte sein, list_raw_rows() sortiert
    beim Lesen ohnehin) oder in einem bereits archivierten Monat (Parquet
    komplett neu geschrieben, siehe _rewrite_archive_month()). Wirft
    ValueError bei unbekannter Entität — der Aufrufer (main.py) prüft das
    zwar meist schon vorher, hier trotzdem defensiv, weil aggregation_type
    für den Archiv-Zweig gebraucht wird."""
    now = now or datetime.now(tz)
    entity = index.get_entity(entity_id)
    if entity is None:
        raise ValueError(tr("Unbekannte Entität: {entity_id}", entity_id=entity_id))
    now_month_key = now.strftime("%Y-%m")
    ts_dt = datetime.fromtimestamp(ts, tz)
    ts_month_key = ts_dt.strftime("%Y-%m")

    if ts_month_key == now_month_key:
        hot_append(data_dir, entity_id, ts, value, tz)
    else:
        archive_path = entity_dir(data_dir, "archive", entity_id) / f"{ts_month_key}.parquet"
        rows = _read_archive_month_full(archive_path) if archive_path.exists() else []
        # Manuell nachgetragener Wert ist kein Ø aus mehreren Rohwerten.
        rows.append((ts, value, None, None))
        # Nur nach (ts, value) sortieren, nicht per Tupel-Vergleich über alle
        # vier Felder — bei exakten (ts, value)-Duplikaten würde das sonst
        # None mit einem float vergleichen (TypeError) statt einfach die
        # bestehende Reihenfolge der Duplikate beizubehalten.
        rows.sort(key=lambda r: (r[0], r[1]))
        _rewrite_archive_month(
            data_dir, index, entity_id, entity["aggregation_type"], rows, ts_dt.year, ts_dt.month, tz,
            hourly_rollup=bool(entity["hourly_rollup"]),
        )

    index.add_row_count(entity_id, 1)
    index.bump_ts_bounds(entity_id, ts, value)
    _invalidate_after_edit(index, entity_id)


def correct_raw_value(
    data_dir: Path, index: Index, entity_id: str, ts: float, old_value: float, new_value: float, tz: ZoneInfo,
    now: datetime | None = None,
) -> bool:
    """Ändert den Wert EINES vorhandenen Rohwerts, ohne dessen Zeitstempel zu
    verschieben. Bei mehreren Vorkommen desselben Zeitstempels (Duplikate)
    trifft es gezielt das erste Vorkommen mit exakt old_value, alle anderen
    bleiben unangetastet — dieselbe Zeile, die die Bereinigungs-Tabelle dem
    Nutzer als (ts, formatted_value) anzeigt, ist damit eindeutig
    identifiziert. Gibt False zurück, wenn keine passende Zeile gefunden
    wurde (nichts geändert, kein Fehler — z. B. wenn der Wert zwischen Laden
    der Seite und Klick anderweitig schon geändert wurde)."""
    now = now or datetime.now(tz)
    entity = index.get_entity(entity_id)
    if entity is None:
        raise ValueError(tr("Unbekannte Entität: {entity_id}", entity_id=entity_id))
    now_month_key = now.strftime("%Y-%m")
    ts_dt = datetime.fromtimestamp(ts, tz)
    ts_month_key = ts_dt.strftime("%Y-%m")

    # Trifft der Vergleich die Zeile, die gerade korrigiert wird, werden
    # min_value/max_value mitgelöscht: sie gehörten zum alten (Ø-)Wert, der
    # jetzt durch eine bewusste manuelle Korrektur ersetzt wird — der neue
    # Wert ist kein Ø aus mehreren Rohwerten mehr.
    def _replace_first_match_full(
        rows: list[tuple[float, float, float | None, float | None]],
    ) -> tuple[list[tuple[float, float, float | None, float | None]], bool]:
        changed = False
        result = []
        for row_ts, row_value, min_value, max_value in rows:
            if not changed and row_ts == ts and row_value == old_value:
                result.append((row_ts, new_value, None, None))
                changed = True
            else:
                result.append((row_ts, row_value, min_value, max_value))
        return result, changed

    if ts_month_key == now_month_key:
        path = hot_path(data_dir, entity_id, ts, tz)
        records = hotbuffer.read_full_rows(path)
        changed = False
        new_records: list[hotbuffer.HotRecord] = []
        for row_ts, row_value, event_id, min_value, max_value in records:
            if not changed and row_ts == ts and row_value == old_value:
                new_records.append((row_ts, new_value, event_id, None, None))
                changed = True
            else:
                new_records.append((row_ts, row_value, event_id, min_value, max_value))
        if not changed:
            return False
        hotbuffer.write_records(path, new_records)
    else:
        archive_path = entity_dir(data_dir, "archive", entity_id) / f"{ts_month_key}.parquet"
        if not archive_path.exists():
            return False
        rows = sorted(_read_archive_month_full(archive_path), key=lambda r: (r[0], r[1]))
        new_rows, changed = _replace_first_match_full(rows)
        if not changed:
            return False
        _rewrite_archive_month(
            data_dir, index, entity_id, entity["aggregation_type"], new_rows, ts_dt.year, ts_dt.month, tz,
            hourly_rollup=bool(entity["hourly_rollup"]),
        )

    # Die jüngste Zeile korrigiert: last_value im Index nachziehen (bump_ts_bounds überschreibt es
    # nur, wenn ts nicht vor last_ts liegt, verschiebt also keine Grenzen).
    index.bump_ts_bounds(entity_id, ts, new_value)
    _invalidate_after_edit(index, entity_id)
    return True


def _invalidate_after_edit(index: Index, entity_id: str) -> None:
    """Nach dem Hinzufügen/Korrigieren eines Rohwerts gelten die zwischengespeicherten Befunde
    (Gesamt-Zählung, Duplikat-Liste), der Zählerrückgang-Schnappschuss und das Minimum/Maximum
    nicht mehr. Ein Ausreißer, den man korrigiert statt gelöscht hat, stünde sonst noch bis zu
    eine Stunde in Zählung und Kennzahlen."""
    index.invalidate_finding_caches(entity_id)
    index.invalidate_counter_decrease_snapshot_for(entity_id)
    index.invalidate_value_range(entity_id)


# -- Verdichten: rückwirkende Reduktion bereits archivierter Monate --
#
# Ergänzt die Live-Auflösung (resolution.py) um die rückwirkende Variante für
# Monate, die schon in voller Auflösung archiviert wurden, bevor eine
# Auflösungs-Entscheidung getroffen wurde — oder für Fälle, in denen die
# Live-Auflösung bewusst auf "raw" bleibt, alte Daten aber trotzdem
# irgendwann reduziert werden sollen. Nutzt denselben Zeitraster-Begriff wie
# resolution.py (bucket_end(): Bucket-ENDE statt -Anfang), damit rückwirkend
# und live verdichtete Zeitstempel gleich interpretierbar sind.


class CompactionError(ValueError):
    """Verdichtung abgelehnt (Schalter, kein Verdichtungsziel, bereits
    verdichteter Monat) — main.py wandelt das in einen HTTP 400 um."""


def _compacted_rows_for_month(
    rows: list[tuple[float, float, float | None, float | None]],
    aggregation_type: str,
    interval: int,
    month_end: float | None = None,
    boundary: tuple[float, float] | None = None,
    outages: list[tuple[float, float | None]] | None = None,
    outages_known_from: float | None = None,
    configured_window: float | None = None,
) -> list[tuple[float, float, float | None, float | None]]:
    """Bucketet einen sortierten Monat auf `interval` und aggregiert je
    Bucket typabhängig. Gemeinsam von compact_raw_values() und
    preview_compact_raw_values() genutzt, damit die Vorschau exakt
    vorhersagt, was der tatsächliche Lauf schreibt.

    Zähler: letzter Wert je Bucket (Teleskopsumme bleibt exakt korrekt).
    Zusätzlich bleiben Reset-Zeitpunkte (detect_counter_decreases) als eigene
    Rohzeilen erhalten, unabhängig vom Raster — sonst würde ein echter
    Zählerrücksprung im Bucket-Mittendrin verschluckt.

    Standard: siehe _compacted_standard_rows(); boundary (letzter Wert vor dem Monat) und die Ausfälle braucht nur
    dieser Zweig."""
    if aggregation_type != "counter":
        return _compacted_standard_rows(
            rows, interval, math.inf if month_end is None else month_end, boundary, outages, outages_known_from,
            configured_window,
        )
    buckets: dict[float, list[tuple[float, float, float | None, float | None]]] = {}
    for row in rows:
        key = resolution_mod.bucket_end(interval, row[0])
        # Letztes Fenster eines Monats: Bucket-Ende wäre der Beginn des Folgemonats, die Zeile bleibt aber in
        # der Datei dieses Monats (Tagesansicht/Korrigieren fänden sie nicht) → auf month_end - 1 s begrenzen.
        if month_end is not None and key >= month_end:
            key = month_end - 1
        buckets.setdefault(key, []).append(row)

    decreases = detect_counter_decreases([(r[0], r[1]) for r in rows])
    # Der Zeitstempel ist der des letzten ROHWERTS im Bucket, nicht das Bucket-Ende: Die Rollups (Tag/Stunde)
    # ordnen den Zuwachs über den Zeitstempel zu. Mit dem Bucket-Ende wanderte der Verbrauch des letzten Fensters
    # (z. B. 23–24 Uhr) in den Folgetag bzw. die Folgestunde, und die Verteilung änderte sich dauerhaft.
    new_rows = [
        (bucket_rows[-1][0], bucket_rows[-1][1], None, None)
        for bucket_rows in buckets.values()
    ]
    kept_ts = {row[0] for row in new_rows}
    # Zu jedem Rückgang bleibt auch die Zeile DAVOR: Sie trägt den Zuwachs bis zum Reset. Fiele sie in dasselbe Fenster
    # wie der Rücksprung, ginge er verloren (25 → 0 → 5 ergab 5 statt 25 + 5; Code-Review S7).
    keep_before = {rows[i - 1][0] for i in range(1, len(rows)) if rows[i][0] in decreases}
    new_rows.extend(
        (r[0], r[1], None, None) for r in rows
        if (r[0] in decreases or r[0] in keep_before) and r[0] not in kept_ts
    )
    new_rows.sort(key=lambda r: (r[0], r[1]))
    return new_rows


def _compacted_standard_rows(
    rows: list[tuple[float, float, float | None, float | None]],
    interval: int,
    month_end: float,
    boundary: tuple[float, float] | None,
    outages: list[tuple[float, float | None]] | None,
    outages_known_from: float | None,
    configured_window: float | None = None,
) -> list[tuple[float, float, float | None, float | None]]:
    """Messwerte je Fenster nach Dauer gemittelt, mit derselben Rechnung wie die Stundenmittel. Liegen die Fenster
    innerhalb einer Stunde, ändert Verdichten die Stundenmittel deshalb nicht.

    Min/Max kommen aus den Meldungen des Fensters (auch aus bereits gespeicherten Min/Max). Ein Fenster ohne Meldung
    bekommt keine Zeile; stattdessen hält die Haltezeile hinter dem letzten Fenster den letzten Rohwert, siehe
    resolution.py. Am Monatsende steht sie immer, wenn Mittel und letzter Wert verschieden sind: Der Folgemonat
    beginnt mit diesem Wert."""
    def start_of(ts: float) -> datetime:
        return datetime.fromtimestamp(math.floor(ts / interval) * interval, timezone.utc)

    last_row_ts = rows[-1][0] if rows else 0.0
    windows = rollup.compute_duration_rollup(
        rows, boundary, start_of, lambda start: start + timedelta(seconds=interval),
        rows[0][0] - interval if rows else 0.0,
        month_end if math.isfinite(month_end) else (math.floor(last_row_ts / interval) + 1) * interval,
        outages, outages_known_from, reported_only=True, configured_window=configured_window,
    )
    new_rows: list[tuple[float, float, float | None, float | None]] = []
    position = 0
    last = None
    for number, window in enumerate(windows):
        window_end = window.bucket_start + interval
        # Der letzte Wert des Fensters. Ein Rohwert genau auf dem Ende gehört schon zum nächsten, eine zusammengefasste
        # Zeile und ihre Haltezeile auf dem Ende gehören noch dazu.
        while position < len(rows) and (
            rows[position][0] < window_end
            or rows[position][0] == window_end and rows[position][2] is not None
            or rollup.is_carry(rows[position]) and rows[position][0] < window_end + 1
        ):
            last = rows[position][1]
            position += 1
        # Letztes Fenster eines Monats: Das Ende wäre der Beginn des Folgemonats, siehe _compacted_rows_for_month().
        stamp = window_end if window_end < month_end else month_end - 1
        new_rows.append((stamp, window.value, window.min_value, window.max_value))
        if number + 1 < len(windows) and windows[number + 1].bucket_start == window_end:
            continue
        carry = resolution_mod.carry_row(stamp, window.value, window.value if last is None else last)
        if carry is not None:
            new_rows.append((*carry, None, None))
    # Unverändert lassen, wenn nichts gespart wird: Meldet ein Sensor seltener als das Raster, ergäbe jede Meldung ein
    # Fenster und eine Haltezeile. Ein Monat ganz im Ausfall (nur nachgeschriebene Lebenszeichen) hat gar kein Fenster.
    return new_rows if new_rows and len(new_rows) < len(rows) else rows


def _month_end_ts(year: int, month: int, tz: ZoneInfo) -> float:
    """Beginn des Folgemonats als Zeitstempel."""
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    return datetime(next_year, next_month, 1, tzinfo=tz).timestamp()


def _month_target(entity: dict, rows: list[tuple], target_resolution: str) -> str:
    """Das Verdichtungsziel eines Monats, aber nie feiner als seine schon live zusammengefassten Zeilen: 1-Stunden-Zeilen
    auf 5 Minuten zu verdichten ergäbe zwölfmal so viele."""
    live = resolution_seconds(entity["resolution"])
    if entity["aggregation_type"] == "standard" and live is not None and live > resolution_seconds(target_resolution) and any(
        row[2] is not None for row in rows
    ):
        return entity["resolution"]
    return target_resolution


def _compacted_month(
    data_dir: Path, index: Index, entity_id: str, aggregation_type: str, rows: list[tuple], interval: int,
    year: int, month: int, tz: ZoneInfo,
) -> list[tuple[float, float, float | None, float | None]]:
    """_compacted_rows_for_month() mit dem, was ein Messwert dafür von außen braucht: Vormonatswert und Ausfälle."""
    month_end = _month_end_ts(year, month, tz)
    if aggregation_type != "standard":
        return _compacted_rows_for_month(rows, aggregation_type, interval, month_end)
    month_start = datetime(year, month, 1, tzinfo=tz).timestamp()
    return _compacted_rows_for_month(
        rows, aggregation_type, interval, month_end, rollup.last_point_before_month(data_dir, entity_id, year, month),
        *rollup.outage_context(index, entity_id, month_start, month_end),
        configured_window=rollup.configured_window(index, entity_id, year, month),
    )


def _compactable_months(
    index: Index,
    entity_id: str,
    aggregation_type: str,
    target_resolution: str,
    interval: int,
    archive_dir: Path,
    start_ts: float,
    end_ts: float,
    current_month_start: float,
    tz: ZoneInfo,
) -> list[tuple[int, int, Path]]:
    """Archivierte Monate im Zeitraum, die tatsächlich verdichtet werden
    dürfen — gemeinsam von compact_raw_values() und
    preview_compact_raw_values() genutzt, damit beide exakt dieselben Monate
    berücksichtigen. Siehe compact_raw_values() für die Schutzregeln."""
    result = []
    for year, month in _months_between(start_ts, end_ts, tz):
        month_start = datetime(year, month, 1, tzinfo=tz).timestamp()
        if month_start >= current_month_start:
            continue
        archive_path = archive_dir / f"{year:04d}-{month:02d}.parquet"
        if not archive_path.exists():
            continue
        existing_marker = index.get_compacted_month(entity_id, year, month)
        if existing_marker is not None:
            if aggregation_type != "counter":
                continue
            existing_interval = resolution_seconds(existing_marker["target_resolution"])
            if existing_interval is None or interval <= existing_interval:
                continue
        result.append((year, month, archive_path))
    return result


def _validate_compaction_target(entity: dict, target_resolution: str) -> int:
    if entity["aggregation_type"] == "switch":
        raise CompactionError(tr("Verdichten ist für Schalter nicht verfügbar"))
    if entity["aggregation_type"] == "state":
        raise CompactionError(tr("Verdichten ist für Zustände nicht verfügbar"))
    interval = resolution_seconds(target_resolution)
    if interval is None:
        raise CompactionError(tr("Ungültiges Verdichtungsziel: {target_resolution}", target_resolution=target_resolution))
    return interval


def _month_rows_without_marked(
    index: Index, entity_id: str, archive_path: Path, year: int, month: int, tz: ZoneInfo
) -> tuple[list[tuple[float, float, float | None, float | None]], int]:
    """Ein Archivmonat für das Verdichten: sortiert nach (ts, value) und OHNE die
    weich gelöschten Vorkommen. Ohne diesen Filter flössen markierte Fehlwerte/
    Ausreißer in die Mittelwerte bzw. als letzter Wert in die Zähler-Buckets ein,
    und remove_deleted_points_for_month() räumte danach die Markierungen ab —
    der Wert wäre dauerhaft wieder aktiv und ließe sich nicht mehr zurückholen.
    Wie bei purge_archived_months() fallen die markierten Zeilen damit physisch
    weg; ihre Markierungen räumt der Aufrufer anschließend ab."""
    rows = sorted(_read_archive_month_full(archive_path), key=lambda r: (r[0], r[1]))
    month_start = datetime(year, month, 1, tzinfo=tz).timestamp()
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    month_end = datetime(next_year, next_month, 1, tzinfo=tz).timestamp()
    deleted = index.get_deleted_counts(entity_id, month_start, month_end)
    if not deleted:
        return rows, 0
    kept = filter_deleted_occurrences(rows, deleted)
    return kept, len(rows) - len(kept)


def preview_compact_raw_values(
    data_dir: Path, index: Index, entity_id: str, start_ts: float, end_ts: float, target_resolution: str,
    tz: ZoneInfo, now: datetime | None = None,
) -> dict:
    """Zeilenzahl vorher/geschätzt danach, OHNE etwas zu schreiben — für die
    Vorschau im Bearbeitungsbereich, Reiter "Verdichten", bevor der Nutzer
    bestätigt."""
    now = now or datetime.now(tz)
    entity = index.get_entity(entity_id)
    if entity is None:
        raise ValueError(tr("Unbekannte Entität: {entity_id}", entity_id=entity_id))
    interval = _validate_compaction_target(entity, target_resolution)
    aggregation_type = entity["aggregation_type"]
    current_month_start = datetime(now.year, now.month, 1, tzinfo=tz).timestamp()
    archive_dir = entity_dir(data_dir, "archive", entity_id)

    rows_before = 0
    rows_after = 0
    months = _compactable_months(
        index, entity_id, aggregation_type, target_resolution, interval, archive_dir,
        start_ts, end_ts, current_month_start, tz,
    )
    for year, month, archive_path in months:
        rows, filtered_out = _month_rows_without_marked(index, entity_id, archive_path, year, month, tz)
        if not rows:
            continue
        rows_before += len(rows) + filtered_out
        month_interval = resolution_seconds(_month_target(entity, rows, target_resolution))
        rows_after += len(
            _compacted_month(data_dir, index, entity_id, aggregation_type, rows, month_interval, year, month, tz)
        )
    return {"rows_before": rows_before, "rows_after": rows_after, "months": len(months)}


def remove_deleted_points_for_month(index: Index, entity_id: str, year: int, month: int, tz: ZoneInfo) -> int:
    """Entfernt alle deleted_points-Markierungen einer Entität, deren
    Zeitstempel in den angegebenen Kalendermonat fallen — für Vorgänge, die
    einen kompletten Monat ersetzen oder entfernen (compact_raw_values(),
    siehe dort, sowie retention.enforce_retention_for_entity() für per
    Aufbewahrung gelöschte Monate): danach existieren die ursprünglichen
    Rohzeitstempel des Monats nirgends mehr, eine Markierung dafür wäre
    sonst dauerhaft verwaist ("Löschmarkierungen ohne passende
    Rohdatenzeile" in der Bereinigungsvorschau). Auch von
    remove_deleted_points_for_already_compacted_months() genutzt, für Monate,
    die VOR diesem Fix verdichtet wurden. Gibt die Anzahl entfernter
    Markierungen zurück."""
    deleted = index.get_deleted_counts_for_entity(entity_id)
    if not deleted:
        return 0
    target_month_key = f"{year:04d}-{month:02d}"
    relevant = {ts: count for ts, count in deleted.items() if month_key(ts, tz) == target_month_key}
    if not relevant:
        return 0
    timestamps = [ts for ts, count in relevant.items() for _ in range(count)]
    index.remove_deleted_points(entity_id, timestamps)
    return len(timestamps)


def remove_deleted_points_for_already_compacted_months(index: Index, tz: ZoneInfo) -> int:
    """Einmaliger Nachzieh-Lauf beim Start (siehe background.py
    BackgroundService.start()): compact_raw_values() räumte deleted_points
    bisher nicht auf (Fund vom 18.09.2026, Housekeeping → Speicherplatz →
    "Löschmarkierungen ohne passende Rohdatenzeile") — für jeden VOR diesem
    Fix bereits verdichteten Monat (compacted_months) können deshalb noch
    verwaiste Markierungen übrig sein. Idempotent: findet bei jedem weiteren
    Lauf nichts mehr, kostet dann nur einen Tabellen-Scan. Gibt die Anzahl
    insgesamt entfernter Markierungen zurück."""
    total = 0
    for row in index.list_all_compacted_months():
        total += remove_deleted_points_for_month(index, row["entity_id"], row["year"], row["month"], tz)
    return total


def repair_compacted_month_boundary_rows(data_dir: Path, index: Index, tz: ZoneInfo) -> int:
    """Einmaliger Nachzieh-Lauf beim Start: Das Verdichten stempelte das letzte Fenster eines Monats mit dem
    Beginn des Folgemonats (z. B. 01.01. 00:00), ließ die Zeile aber in der Datei des alten Monats. Dort
    fanden Tagesansicht und Korrigieren sie nicht. Setzt solche Zeilen in jedem verdichteten Monat auf
    Monatsende - 1 s (23:59:59) zurück. Idempotent: findet danach nichts mehr. Gibt die Anzahl
    korrigierter Zeilen zurück."""
    total = 0
    for row in index.list_all_compacted_months():
        entity_id, year, month = row["entity_id"], row["year"], row["month"]
        entity = index.get_entity(entity_id)
        if entity is None:
            continue
        archive_path = entity_dir(data_dir, "archive", entity_id) / f"{year:04d}-{month:02d}.parquet"
        if not archive_path.exists():
            continue
        month_end = _month_end_ts(year, month, tz)
        rows = _read_archive_month_full(archive_path)
        if not any(r[0] >= month_end for r in rows):
            continue
        fixed = [(month_end - 1 if r[0] >= month_end else r[0], r[1], r[2], r[3]) for r in rows]
        total += sum(1 for r in rows if r[0] >= month_end)
        fixed.sort(key=lambda r: (r[0], r[1]))
        _rewrite_archive_month(
            data_dir, index, entity_id, entity["aggregation_type"], fixed, year, month, tz,
            hourly_rollup=bool(entity["hourly_rollup"]),
        )
        index.invalidate_finding_caches(entity_id)
    return total


def remove_deleted_points_with_no_matching_row(
    data_dir: Path, index: Index, tz: ZoneInfo, now: datetime | None = None
) -> int:
    """Einmaliger Nachzieh-Lauf beim Start (siehe background.py
    BackgroundService.start()): retention.enforce_retention_for_entity()
    räumte deleted_points bisher nicht auf, wenn die Aufbewahrungsfrist einen
    kompletten Archiv-Monat löschte (Fund vom 18.09.2026, derselbe Befund wie
    bei compact_raw_values() oben) — anders als dort gibt es für bereits VOR
    diesem Fix per Aufbewahrung gelöschte Monate aber keine Tabelle, die
    festhält, welche Monate das waren. Prüft deshalb stattdessen direkt gegen
    die Realität, mit derselben Abgleichslogik wie preview_purge() (siehe
    dort) — nur, dass hier tatsächlich entfernt statt nur gezählt wird, was
    nirgends mehr eine passende Rohdatenzeile hat. Fängt dadurch nebenbei
    jede andere, noch unbekannte Ursache für verwaiste Markierungen mit auf.
    Idempotent: findet bei jedem weiteren Lauf nichts mehr. Gibt die Anzahl
    insgesamt entfernter Markierungen zurück."""
    now = now or datetime.now(tz)
    total_removed = 0

    def consume(timestamps: Iterable[float], remaining: dict[float, int]) -> None:
        for ts in timestamps:
            if remaining.get(ts, 0) > 0:
                remaining[ts] -= 1

    for entity in index.list_entities():
        entity_id = entity["entity_id"]
        deleted = index.get_deleted_counts_for_entity(entity_id)
        if not deleted:
            continue
        remaining = dict(deleted)

        hot_file = hot_path(data_dir, entity_id, now.timestamp(), tz)
        if hot_file.exists():
            consume((ts for ts, _ in read_rows(hot_file)), remaining)

        archive_dir = entity_dir(data_dir, "archive", entity_id)
        if archive_dir.exists():
            remaining_by_month = _group_by_month(remaining, tz)
            for path in parquet_files(archive_dir):
                if path.stem not in remaining_by_month:
                    continue
                table = pq.read_table(path, columns=["ts"])
                consume(table.column("ts").to_pylist(), remaining)

        orphaned = [ts for ts, count in remaining.items() for _ in range(count)]
        if orphaned:
            index.remove_deleted_points(entity_id, orphaned)
            total_removed += len(orphaned)
    return total_removed


def compact_raw_values(
    data_dir: Path, index: Index, entity_id: str, start_ts: float, end_ts: float, target_resolution: str,
    tz: ZoneInfo, now: datetime | None = None,
) -> dict:
    """Verdichtet bereits archivierte Monate im Zeitraum [start_ts, end_ts]
    auf target_resolution — rückwirkend, im Gegensatz zur Live-Auflösung
    (resolution.py). Nur Zähler und Standard (siehe CompactionError bei
    Schalter); nur Monate, für die schon eine Archivdatei existiert — der
    laufende, noch nicht rotierte Monat wird stillschweigend übersprungen,
    nicht abgelehnt, sonst würde ein bis "heute" reichender Zeitraum komplett
    scheitern statt die bereits archivierten Monate darin zu verdichten.

    Schutz vor doppelter Verdichtung (compacted_months-Tabelle): Zähler
    dürfen erneut auf ein GRÖBERES Ziel verdichtet werden (mathematisch
    exakt — der letzte Wert im großen Bucket ist zwangsläufig auch der
    letzte unter den bereits verdichteten kleineren Buckets), Standard-Monate
    dagegen nie erneut (Ø aus bereits gemittelten Ø-Werten wäre ohne
    mitgeführte Stichprobenanzahl verzerrt, siehe _compacted_rows_for_month()).

    Locking ist Sache des Aufrufers (main.py, wie bei correct_raw_value()/
    add_raw_value()/purge_*): diese Funktion nimmt selbst keine Sperre.

    Weich gelöschte Zeilen werden dabei NICHT mitverdichtet, sondern fallen
    physisch weg (wie beim Purge) — sonst wäre ein markierter Fehlwert nach dem
    Verdichten wieder aktiv, ohne dass sich das zurückholen ließe.

    Räumt außerdem deleted_points-Markierungen im verdichteten Monat auf
    (siehe remove_deleted_points_for_month()) — deren ursprüngliche
    Rohzeitstempel existieren danach nicht mehr, sie blieben sonst dauerhaft
    als "Löschmarkierungen ohne passende Rohdatenzeile" liegen.

    Gibt rows_before/rows_after/months_compacted/stale_markers_removed zurück."""
    now = now or datetime.now(tz)
    entity = index.get_entity(entity_id)
    if entity is None:
        raise ValueError(tr("Unbekannte Entität: {entity_id}", entity_id=entity_id))
    interval = _validate_compaction_target(entity, target_resolution)
    aggregation_type = entity["aggregation_type"]
    hourly_rollup = bool(entity["hourly_rollup"])
    current_month_start = datetime(now.year, now.month, 1, tzinfo=tz).timestamp()
    archive_dir = entity_dir(data_dir, "archive", entity_id)

    rows_before = 0
    rows_after = 0
    stale_markers_removed = 0
    months_compacted: list[str] = []
    months = _compactable_months(
        index, entity_id, aggregation_type, target_resolution, interval, archive_dir,
        start_ts, end_ts, current_month_start, tz,
    )
    for year, month, archive_path in months:
        rows, filtered_out = _month_rows_without_marked(index, entity_id, archive_path, year, month, tz)
        if not rows:
            continue
        month_target = _month_target(entity, rows, target_resolution)
        new_rows = _compacted_month(
            data_dir, index, entity_id, aggregation_type, rows, resolution_seconds(month_target), year, month, tz
        )
        rows_before += len(rows) + filtered_out
        rows_after += len(new_rows)
        _rewrite_archive_month(
            data_dir, index, entity_id, aggregation_type, new_rows, year, month, tz,
            hourly_rollup=hourly_rollup,
        )
        index.add_row_count(entity_id, len(new_rows) - len(rows) - filtered_out)
        index.set_compacted_month(entity_id, year, month, month_target, now.timestamp())
        months_compacted.append(f"{year:04d}-{month:02d}")
        stale_markers_removed += remove_deleted_points_for_month(index, entity_id, year, month, tz)

    if months_compacted:
        # Verdichten ändert Duplikate, Lücken und Ausreißer. Ohne das zeigt die Übersicht der Datenqualität noch
        # die alten Zahlen (zwischengespeicherte Gesamt-Zählung), während die Detailansicht schon neu rechnet.
        index.invalidate_finding_caches(entity_id)

    return {
        "rows_before": rows_before,
        "rows_after": rows_after,
        "months_compacted": months_compacted,
        "stale_markers_removed": stale_markers_removed,
    }
