"""Query-Engine: Zeitraum → Bucket-Auflösung, Rollup+Live-Merge (Konzept Abschnitt 05).

Rollup-Dateien (rollup.py) enthalten nur abgeschlossene Perioden. Die aktuelle,
noch offene Periode wird hier live aus dem Hot Buffer berechnet und mit den
Rollup-Zeilen zusammengeführt (siehe Plan "Eine Lücke aus dem Konzept, die hier
geschlossen wird"). Kalendergrenzen (Tag/Monat/Jahr) richten sich nach der
konfigurierten Zeitzone (App-Option "timezone", Default Europe/Berlin).

Navigation (offset) und "kontinuierlich" (rollierend statt kalendarisch) wirken
ausschließlich über _window() — der Rollup/Live-Split darunter bleibt unverändert,
weil er sich immer an der TATSÄCHLICHEN aktuellen Periode orientiert (now_local),
nicht am angezeigten Fenster. Dadurch "funktioniert" das Navigieren in vergangene
Monate/Jahre automatisch korrekt, ohne dass die Split-Logik etwas davon wissen muss.
"""

from __future__ import annotations

from ..i18n import tr
from ..limits import MAX_EVENT_TS, MIN_EVENT_TS

import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from . import cleanup, hot_cache, rollup, thin
from . import counter_rule as counter_rule_mod
from .hotbuffer import find_stale_hot_files, hot_path, read_rows
from .index import STATE_TYPE, STATE_UNAVAILABLE_INDEX, Index, filter_deleted_occurrences, resolution_seconds
from .paths import entity_dir, is_empty_file, parquet_files
from ..limits import MAX_COMPARE_YEARS, MAX_RAW_QUERY_POINTS, MAX_RAW_SCAN_ROWS

# "quarter" bieten nur die Tabellen an (ROADMAP 1.85); Charts und Karte kennen es nicht.
RANGE_KEYS = ("hour", "day", "week", "month", "quarter", "year", "decade")

# Sub-Tages-Auflösungen (Stunde/Tag) werden nie persistiert — Konzept Abschnitt 02:
# ein einzelner Monat im Hot Buffer ist klein genug, um live zu aggregieren.
LIVE_BUCKET_SECONDS = {
    "counter": {"hour": 5 * 60, "day": 60 * 60},
    "standard": {"hour": 60, "day": 5 * 60},
    "switch": {"hour": 60, "day": 5 * 60},
}

FINE_LEVEL = {"counter": "tag", "standard": "stunde", "switch": "stunde"}


def _counter_rule(index: Index | None, entity_id: str, aggregation_type: str) -> str:
    """Zählerregel der Entität für die Live-Verdichtung (counter_rule.py); dieselbe wie in ihren Rollups."""
    if aggregation_type != "counter" or index is None:
        return counter_rule_mod.RULE_CLIP
    return counter_rule_mod.rule_for_entity(index.get_entity(entity_id))


def _counter_context(index: Index | None, entity_id: str, aggregation_type: str, boundary_ts: float | None) -> dict:
    """Was ``rollup.compute_fine_rollup_with_key`` für einen Zähler zusätzlich braucht: Regel, ausgeglichene Sprünge und
    der Zeitpunkt des Werts vor dem Fenster."""
    if aggregation_type != "counter" or index is None:
        return {}
    return {
        "counter_rule": _counter_rule(index, entity_id, aggregation_type),
        "boundary_ts": boundary_ts,
        "counter_offsets": index.counter_offsets(entity_id),
    }


# Gewünschte visuelle Dichte für Balkendiagramme. Linien behalten bewusst die
# bisherige feinere Auflösung; nur eine explizite bzw. vom Entitätstyp
# abgeleitete Balkenserie verwendet dieses Profil.
BAR_RESOLUTION = {
    "day": "stunde",
    "week": "tag",
    "month": "tag",
    "quarter": "monat",
    "year": "monat",
    "decade": "jahr",
}

# Rollup-Stufen, die ein Request vollständig im Speicher halten darf (siehe
# QueryReadCache.read_rollup_rows). Eine Monatsstufe hat zwölf Zeilen je Jahr,
# eine Jahresstufe eine — auch ein Jahrzehnt Historie bleibt winzig. Die feinen
# Stufen sind bewusst NICHT dabei: gemessen wiegen monat+jahr über 86 Entitäten
# zusammen 627 KiB, eine einzelne stunde.parquet dagegen 5,7 MiB. Dort ist der
# gefilterte Read mit Row-Group-Pushdown die richtige Antwort, nicht ein Cache.
CACHEABLE_ROLLUP_LEVELS = ("monat", "jahr")


class QueryReadCache:
    """Request-lokaler Cache für unveränderliche Lese-Snapshots.

    Eine Vergleichstabelle fragt dieselbe Entität für mehrere Zeitfenster ab.
    Ohne diesen Cache wird ihre laufende Monats-CSV für jede Spalte erneut
    vollständig geparst. Der Cache lebt absichtlich nur für einen Request;
    dadurch braucht der Append-Pfad keine globale Cache-Invalidierung.
    """

    def __init__(self, shared: hot_cache.HotRowsCache | None = None) -> None:
        # shared: prozessweiter Cache der Monats-CSV (hot_cache.py). Nur die Rohwert-Fenster-Abfrage setzt ihn.
        self.shared = shared
        self._hot_rows: dict[Path, list[tuple[float, float]]] = {}
        self._hot_rows_extremes: dict[Path, list[tuple[float, float, float | None, float | None]]] = {}
        # Schlüssel (entity_id, level) statt Pfad: rollup_path() geht über
        # entity_dir(), und das ruft für jeden Pfad Path.resolve() auf
        # (Symlink-Schutz) — ein realpath-Syscall. Bei einer Vergleichstabelle
        # war genau das der größte Restposten, nachdem die wiederholten
        # Dateizugriffe weg waren; ein Pfad-Schlüssel hätte ihn stehenlassen.
        self._rollup_rows: dict[tuple[str, str], list[rollup.FineRow]] = {}
        # Ablage für beliebige weitere request-lokale Zwischenergebnisse
        # AUFRUFENDER Module — der Hot-Row-Cache oben spart nur das erneute
        # Parsen einer Datei, nicht die darauf aufbauende Aggregation. Wer
        # dieselbe (Entität, Zeitraum, Offset)-Kombination innerhalb eines
        # Requests mehrfach braucht (siehe _entity_series() im
        # Energiedashboard), legt das fertige Ergebnis hier ab. Schlüssel
        # bitte mit einem Modul-Präfix versehen, damit sich zwei Nutzer
        # dieses Caches nicht gegenseitig überschreiben. Lebensdauer und
        # Invalidierung wie beim Hot-Row-Cache: genau ein Request, deshalb
        # keine.
        self.memo: dict = {}

    # Beide Sichten (mit und ohne Min/Max) kommen aus EINEM Parse der Datei: iter_records() liest ohnehin jede Zeile
    # vollständig, read_rows() wirft Min/Max danach nur weg. Zwei getrennte Caches parsten dieselbe Monats-CSV je Request
    # zweimal (einmal für die Reihe, einmal für den Randwert), und eine kaputte Zeile wurde zweimal gemeldet.
    def hot_window(self, path: Path, start_ts: float, end_ts: float, extremes: bool) -> list[tuple] | None:
        return self.shared.window(path, start_ts, end_ts, extremes) if self.shared is not None else None

    def read_hot_rows(self, path: Path) -> list[tuple[float, float]]:
        if path not in self._hot_rows:
            self._hot_rows[path] = [(row[0], row[1]) for row in self.read_hot_rows_with_extremes(path)]
        return self._hot_rows[path]

    def read_hot_rows_with_extremes(self, path: Path) -> list[tuple[float, float, float | None, float | None]]:
        if path not in self._hot_rows_extremes:
            self._hot_rows_extremes[path] = cleanup.read_rows_with_extremes(path)
        return self._hot_rows_extremes[path]

    def read_rollup_rows(self, data_dir: Path, entity_id: str, level: str) -> list[rollup.FineRow]:
        """Liefert eine grobe Rollup-Stufe VOLLSTÄNDIG und liest sie je Request
        höchstens einmal.

        Ohne das öffnet eine Dekaden-Ansicht dieselbe jahr.parquet bis zu elfmal
        (einmal je Kalenderjahr, siehe _query_year_level) — und eine
        Vergleichstabelle wiederholt das für jede Entität in jeder Spalte.
        Vollständig statt gefiltert, weil sich der Nutzen erst über mehrere
        Fenster einstellt: Jede Spalte fragt einen anderen Zeitraum ab, ein nach
        Fenstergrenzen geschlüsselter Cache träfe deshalb nie.
        """
        key = (entity_id, level)
        if key not in self._rollup_rows:
            path = rollup.rollup_path(data_dir, entity_id, level)
            self._rollup_rows[key] = (
                _rollup_rows_from_table(rollup.read_rollup_table(path)) if path.exists() else []
            )
        return self._rollup_rows[key]


def _hot_rows(path: Path, read_cache: QueryReadCache | None, extremes: bool = False) -> list[tuple]:
    if extremes:
        return read_cache.read_hot_rows_with_extremes(path) if read_cache is not None else cleanup.read_rows_with_extremes(path)
    return read_cache.read_hot_rows(path) if read_cache is not None else read_rows(path)


def _resolved_chart_type(aggregation_type: str, chart_type: str | None) -> str:
    if chart_type is not None:
        if chart_type not in ("line", "bar"):
            raise ValueError(tr("Unbekannter Diagrammtyp: {chart_type}", chart_type=chart_type))
        return chart_type
    return "bar" if aggregation_type in ("counter", "switch") else "line"


def _shift_year(dt: datetime, years: int) -> datetime:
    """Verschiebt dt um ganze Kalenderjahre — für den Vorjahresvergleich
    (Konzept Abschnitt 06/10: "Tag heute mit Tag vor einem Jahr, aktueller Monat
    mit Vorjahresmonat"). ZoneInfo berechnet den UTC-Offset lazy anhand des
    tatsächlichen Datums, ein einfaches replace(year=...) bleibt dadurch auch
    über Sommer-/Winterzeit-Grenzen hinweg korrekt (anders als bei pytz). Einzige
    Ausnahme: 29. Februar in einem Nicht-Schaltjahr weicht auf den 28. aus, statt
    einen ValueError zu werfen — eine bewusst einfache, eindeutige Definition."""
    try:
        return dt.replace(year=dt.year + years)
    except ValueError:
        return dt.replace(year=dt.year + years, day=28)


def _previous_year_window(
    range_key: str, start: datetime, end: datetime, period_end: datetime,
) -> tuple[datetime, datetime, datetime]:
    """Das Fenster ein Jahr früher. Tag und Woche behalten ihre Länge: Beide Enden einzeln zu verschieben ergäbe um
    den 29.2. einen Tag mit 0 oder 48 Stunden und Wochen mit sechs oder acht Tagen."""
    shifted = _shift_year(start, -1)
    if range_key in ("day", "week"):
        return shifted, shifted + (end - start), shifted + (period_end - start)
    return shifted, _shift_year(end, -1), _shift_year(period_end, -1)


class InvalidPeriodError(ValueError):
    """Ein Zeitraum, der nicht berechenbar ist (zu weit zurück): ein Eingabefehler, kein Serverfehler."""


_MAX_OFFSET = {"hour": 200_000, "day": 100_000, "week": 15_000, "month": 6_000, "quarter": 2_000, "year": 500, "decade": 50}


def _window(
    range_key: str, now_local: datetime, offset: int = 0, continuous: bool = False,
    elapsed: timedelta | None = None,
) -> tuple[datetime, datetime, datetime]:
    """Berechnet [Anfang, Ende) für einen Zeitraum, sowie das ungekappte
    natürliche Periodenende (drittes Rückgabeelement).

    offset verschiebt um ganze Perioden (0 = aktuell, -1 = eine Periode zurück, …).
    Vorwärts über "jetzt" hinaus ergibt keinen Sinn, deshalb hart auf 0 gedeckelt.

    Jeder Zeitraum kennt zwei Modi (einheitlich für alle sechs Bereiche, nicht nur
    Tag/Monat/Jahr): standardmäßig kalendarisch/"komplett" (an der jeweiligen
    natürlichen Grenze ausgerichtet — volle Stunde/Kalenderwoche Mo–So/Mitternacht/
    Monatserster/1. Januar/Dekadengrenze, am aktuellen "jetzt" gedeckelt), mit
    continuous=True stattdessen ein rollierendes Fenster gleicher Länge, das genau
    bei "jetzt" (bzw. bei offset Perioden davor) endet statt an der Kalendergrenze.

    Das zweite Rückgabeelement (Ende) ist weiterhin bei "jetzt" gedeckelt — es
    steuert, welche Daten tatsächlich abgefragt werden (siehe Modul-Kommentar
    oben, Rollup/Live-Split). Das dritte Element (natürliches Ende) ist NIE
    gedeckelt und dient nur der Anzeige: eine laufende Woche/Monat/… soll auch
    ohne Daten in der Zukunft bis zur vollen Kalendergrenze angezeigt werden
    (z. B. Woche bis Sonntag), nicht nur bis "jetzt". Bei continuous ist es
    identisch zum gedeckelten Ende, da ein rollierendes Fenster keine
    Kalendergrenze hat, die es überschreiten könnte.

    elapsed: für den "Gleicher Zeitpunkt"-Vergleich einer Vergleichstabelle
    (Konzept-Erweiterung) — eine bereits VERGANGENE Periode (offset<0) wird
    normalerweise bis zu ihrem eigenen natürlichen Ende gefüllt (sie liegt ja
    schon ganz in der Vergangenheit, "jetzt" deckelt sie nicht). elapsed
    deckelt sie stattdessen auf denselben Abstand vom Periodenanfang wie die
    laufende Periode gerade hat (z. B. "gestern bis 14 Uhr" statt "gestern
    ganz"), damit ein Vergleich mit der noch laufenden aktuellen Periode fair
    bleibt. None = bisheriges Verhalten (Deckel bei "jetzt")."""
    offset = min(offset, 0)
    # Weit zurück liegende Perioden gibt es nicht: ein absurder offset lief in OverflowError/ValueError (HTTP 500, Code-
    # Review B-N8/D-N3). Die Grenzen reichen je Zeitraum gut hundert Jahre und mehr zurück.
    if offset < -_MAX_OFFSET.get(range_key, 1_000_000):
        raise InvalidPeriodError(tr("Zeitraum außerhalb des gültigen Bereichs"))
    midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)

    def _cap(start: datetime, natural_end: datetime) -> datetime:
        limit = start + elapsed if elapsed is not None else now_local
        return min(natural_end, limit)

    if range_key == "hour":
        if continuous:
            anchor = now_local + timedelta(hours=offset)
            return anchor - timedelta(hours=1), anchor, anchor
        hour_start = now_local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=offset)
        natural_end = hour_start + timedelta(hours=1)
        return hour_start, _cap(hour_start, natural_end), natural_end

    if range_key == "day":
        if continuous:
            anchor = now_local + timedelta(days=offset)
            return anchor - timedelta(days=1), anchor, anchor
        start = midnight + timedelta(days=offset)
        natural_end = start + timedelta(days=1)
        return start, _cap(start, natural_end), natural_end

    if range_key == "week":
        if continuous:
            anchor = now_local + timedelta(days=7 * offset)
            return anchor - timedelta(days=7), anchor, anchor
        # Kalenderwoche Montag–Sonntag (ISO), nicht die rollierenden letzten 7 Tage.
        week_start = midnight - timedelta(days=midnight.weekday()) + timedelta(days=7 * offset)
        natural_end = week_start + timedelta(days=7)
        return week_start, _cap(week_start, natural_end), natural_end

    if range_key == "month":
        if continuous:
            # Kalendarisch "ein Monat zurück" ist an Monatsenden mehrdeutig
            # (was ist ein Monat vor dem 31. Januar?) — 30 Tage sind eine bewusst
            # einfache, eindeutige Definition für die rollierende Variante.
            anchor = now_local + timedelta(days=30 * offset)
            return anchor - timedelta(days=30), anchor, anchor
        total_months = (now_local.year * 12 + (now_local.month - 1)) + offset
        year, month = divmod(total_months, 12)
        month += 1
        start = midnight.replace(year=year, month=month, day=1)
        end_year, end_month = (year + 1, 1) if month == 12 else (year, month + 1)
        natural_end = start.replace(year=end_year, month=end_month)
        return start, _cap(start, natural_end), natural_end

    if range_key == "quarter":
        if continuous:
            # Wie beim Monat (30 Tage): eine einfache, eindeutige Länge statt kalendarischer Mehrdeutigkeit.
            anchor = now_local + timedelta(days=91 * offset)
            return anchor - timedelta(days=91), anchor, anchor
        total_quarters = now_local.year * 4 + (now_local.month - 1) // 3 + offset
        year, quarter = divmod(total_quarters, 4)
        start = midnight.replace(year=year, month=quarter * 3 + 1, day=1)
        end_year, end_month = (year + 1, 1) if quarter == 3 else (year, quarter * 3 + 4)
        natural_end = start.replace(year=end_year, month=end_month)
        return start, _cap(start, natural_end), natural_end

    if range_key == "year":
        if continuous:
            # _shift_year statt replace(year=…): am 29. Februar (oder dem Anker eines Schaltjahrs)
            # wirft replace einen ValueError und die Abfrage endete als HTTP 500 (Code-Review B-M4).
            anchor = _shift_year(now_local, offset)
            return _shift_year(anchor, -1), anchor, anchor
        year = now_local.year + offset
        start = midnight.replace(year=year, month=1, day=1)
        natural_end = start.replace(year=year + 1)
        return start, _cap(start, natural_end), natural_end

    if range_key == "decade":
        if continuous:
            anchor = _shift_year(now_local, 10 * offset)
            return _shift_year(anchor, -10), anchor, anchor
        decade_start_year = (now_local.year // 10) * 10 + 10 * offset
        start = midnight.replace(year=decade_start_year, month=1, day=1)
        natural_end = start.replace(year=decade_start_year + 10)
        return start, _cap(start, natural_end), natural_end

    raise ValueError(tr("Unbekannter Zeitraum: {range_key}", range_key=range_key))


def period_window(range_key: str, anchor: datetime, tz: ZoneInfo, offset: int = 0, continuous: bool = False) -> tuple[float, float]:
    """Beginn und ungekapptes Ende eines Zeitraums in Unix-Sekunden."""
    if range_key not in RANGE_KEYS:
        raise ValueError(tr("Unbekannter Zeitraum: {range_key}", range_key=range_key))
    start, _end, period_end = _window(range_key, anchor.astimezone(tz), offset, continuous)
    return start.timestamp(), period_end.timestamp()


def _read_hot_rows_filtered(
    data_dir: Path, entity_id: str, index: Index, anchor_ts: float, start_ts: float, end_ts: float, tz: ZoneInfo,
    read_cache: QueryReadCache | None = None, extremes: bool = False,
) -> list[tuple]:
    """extremes=True liefert (ts, value, min_value, max_value) für die Min/Max-Rechnung der Standard-Entitäten:
    ohne die Extremwerte wurde im laufenden Monat "Min/Max der Mittelwerte" gerechnet (ein kurzer Frost ginge verloren)."""
    rows = _hot_rows(hot_path(data_dir, entity_id, anchor_ts, tz), read_cache, extremes)
    in_range = sorted((row for row in rows if start_ts <= row[0] < end_ts), key=lambda row: (row[0], row[1]))
    deleted_counts = index.get_deleted_counts(entity_id, start_ts, end_ts)
    return filter_deleted_occurrences(in_range, deleted_counts)


def marked_ranges_in_window(
    index: Index,
    entity_id: str,
    start_ts: float,
    end_ts: float,
    limit: int,
) -> tuple[list[dict], int]:
    """Zusammenhängende Blöcke zur Löschung markierter Werte in einem Fenster.

    Gegenstück zur Filterung, die sonst überall greift: markierte Zeilen werden
    aus jeder Antwort entfernt, damit ein Chart nach dem Markieren sofort ohne
    sie aussieht. Sie sind damit aber auch aus jeder Ansicht verschwunden,
    obwohl sie bis zum Purge noch da und noch zu retten sind — nachsehen ließ
    sich das nur in einer Zeitstempel-Tabelle unter Housekeeping ->
    Speicherplatz. Hier kommt die Information zurück, damit der Chart die
    betroffenen Stellen als Band markieren kann.

    Gelesen wird ausschließlich der Index; Hot Buffer und Archiv werden nicht
    angefasst. Die WERTE der markierten Zeilen bräuchte es dafür nicht — und
    genau das macht diese Auskunft billig genug, um sie bei jeder Abfrage
    mitzuliefern.

    Benachbarte Markierungen werden zu EINEM Block zusammengefasst — 163
    aufeinanderfolgende Messungen sind ein Vorgang, kein
    Hundertdreiundsechzigfaches. Die Schwelle dafür ist an der ANZEIGE
    hergeleitet, nicht an den Daten: ein Chart ist rund 900 px breit, zwei
    Bänder näher als ein Hundertstel des Fensters (etwa neun Pixel) sind als
    getrennte Streifen nicht mehr zu unterscheiden.

    Der Wert ist gemessen, nicht geraten. Der erste Versuch stand bei einem
    Dreihundertstel (drei Pixel) und ist an echten Daten gescheitert: eine
    Tagesansicht ergibt damit 4,8 Minuten, ein Sensor im 5-Minuten-Takt liegt
    also um zwölf Sekunden darüber — aus einem zusammenhängenden Block wurden
    147 getrennte Bänder. Ein Hundertstel lässt für einen Tag 14,4 Minuten zu
    und fasst damit alle üblichen Melderhythmen zusammen, hält aber
    stündliche oder weiter entfernte Markierungen auseinander, die auf dem
    Schirm ohnehin klar getrennt liegen.

    Bewusst NICHT aus den Daten abgeleitet (etwa dem Median der Abstände):
    bei genau zwei Markierungen ist der Median ihr eigener Abstand, sie
    verschmelzen dann immer — egal wie weit sie auseinanderliegen.

    Aus 44.000 Einzelmarkierungen einer Jahresansicht werden so eine Handvoll
    Bänder — und zwar VOLLSTÄNDIG, während ein Kappen der Zeitstempel nur die
    frühesten gezeigt und damit den Eindruck erweckt hätte, der Rest des
    Jahres sei unberührt.

    Rückgabe ist ein Paar aus (höchstens ``limit`` Blöcken, tatsächlicher
    Gesamtzahl markierter Werte). Die Gesamtzahl ist auch dann richtig, wenn
    die Blockliste gekappt wurde.
    """
    counts = index.get_deleted_counts(entity_id, start_ts, end_ts)
    if not counts:
        return [], 0
    gesamt = sum(counts.values())
    luecke = max((end_ts - start_ts) / 100.0, 1.0)
    bloecke: list[dict] = []
    for ts in sorted(counts):
        if bloecke and ts - bloecke[-1]["end"] <= luecke:
            bloecke[-1]["end"] = ts
            bloecke[-1]["count"] += counts[ts]
            continue
        if len(bloecke) >= limit:
            break
        bloecke.append({"start": ts, "end": ts, "count": counts[ts]})
    return bloecke, gesamt


def _last_point_before(
    path: Path, before_ts: float, deleted: dict[float, int] | None = None,
) -> tuple[float, float] | None:
    """Letztes (ts, value) einer einzelnen Archiv-Monatsdatei mit ``ts < before_ts``.

    Liest pro Row-Group zuerst nur die Parquet-Statistik (min/max von ``ts``,
    ohne die eigentlichen Datenseiten zu laden) — eine Row-Group, die
    komplett auf oder nach ``before_ts`` liegt, wird so übersprungen, ohne
    ihre Werte einzulesen (ZP-001 in PERFORMANCE.md). Row-Groups ohne
    verwertbare Statistik (z. B. sehr alte/fremde Parquet-Dateien) werden wie
    bisher vollständig gelesen. Anders als zuvor wird nicht mehr die
    komplette Tabelle sortiert, bevor gefiltert wird — nur die tatsächlich
    infrage kommenden Kandidaten.

    ``deleted``: als gelöscht markierte Vorkommen je Zeitstempel (``Index.get_deleted_counts``) dieses Monats; sie
    zählen nicht als letzter Wert, wie in jeder anderen Abfrage der Rohwerte (``cleanup.iter_raw_rows``). Gibt es
    in einer Row-Group nach dem Filtern keinen Kandidaten mehr, gilt die davor. Dasselbe Zeitstempel-Vorkommen über
    zwei Row-Groups hinweg (ein Duplikat an der Grenze) würde die Zählung in jeder Gruppe anwenden; dieser Fall ist
    im Archiv nicht vorgesehen (Zeilen sind nach Zeit geschrieben)."""
    parquet_file = pq.ParquetFile(path)
    metadata = parquet_file.metadata
    ts_index = parquet_file.schema_arrow.get_field_index("ts")
    for group_index in range(metadata.num_row_groups - 1, -1, -1):
        row_group = metadata.row_group(group_index)
        stats = row_group.column(ts_index).statistics if ts_index >= 0 else None
        if stats is not None and stats.has_min_max and stats.min >= before_ts:
            continue
        table = parquet_file.read_row_group(group_index, columns=["ts", "value"])
        table = table.filter(pc.less(table.column("ts"), before_ts))
        if table.num_rows == 0:
            continue
        if not deleted:
            # Spaltenweise statt Zeile für Zeile: Bei doppeltem Zeitstempel gilt wie unten der spätere in der Datei.
            latest = pc.indices_nonzero(pc.equal(table.column("ts"), pc.max(table.column("ts"))))[-1].as_py()
            return table.column("ts")[latest].as_py(), table.column("value")[latest].as_py()
        candidates = list(zip(table.column("ts").to_pylist(), table.column("value").to_pylist()))
        if deleted and candidates:
            candidates = filter_deleted_occurrences(candidates, deleted)
        if candidates:
            # Stabil nur nach ts sortieren (wie zuvor table.sort_by("ts")) —
            # bei doppelten Zeitstempeln bleibt so dieselbe Reihenfolge wie
            # in der Originaldatei maßgeblich für die Auswahl des letzten
            # Kandidaten.
            candidates.sort(key=lambda candidate: candidate[0])
            return candidates[-1]
    return None


def _boundary_value(
    data_dir: Path, entity_id: str, before_ts: float, tz: ZoneInfo,
    read_cache: QueryReadCache | None = None, index: Index | None = None,
) -> float | None:
    """Nur der Wert aus _boundary_point()."""
    point = _boundary_point(data_dir, entity_id, before_ts, tz, read_cache, index=index)
    return None if point is None else point[1]


def _last_hot_point(
    hot_file: Path, before_ts: float, deleted: dict[float, int], read_cache: QueryReadCache | None,
) -> tuple[float, float] | None:
    """Letztes (ts, value) einer Hot-Datei mit ``ts < before_ts``, ohne die als gelöscht markierten Vorkommen."""
    shared_prior = False
    if read_cache is not None and read_cache.shared is not None and not deleted:
        shared_prior = read_cache.shared.last_before(hot_file, before_ts)
    if shared_prior is not False:
        # Aus dem prozessweiten Cache (hot_cache.py), ohne die Monatsdatei zu lesen.
        prior = shared_prior
    elif deleted:
        rows = _hot_rows(hot_file, read_cache)
        candidates = ((ts, value) for ts, value in rows if ts < before_ts)
        # Wie _read_hot_rows_filtered: nach (ts, value) sortiert, dann die ersten markierten Vorkommen je Zeitstempel weg.
        kept = filter_deleted_occurrences(sorted(candidates), deleted)
        prior = kept[-1] if kept else None
    else:
        # Der letzte Wert vor dem Fenster: das größte (ts, value)-Paar, ohne die ganze Datei dafür zu sortieren.
        rows = _hot_rows(hot_file, read_cache)
        prior = max(((ts, value) for ts, value in rows if ts < before_ts), default=None)
    return None if prior is None else (prior[0], prior[1])


def _boundary_point(
    data_dir: Path, entity_id: str, before_ts: float, tz: ZoneInfo,
    read_cache: QueryReadCache | None = None, index: Index | None = None,
) -> tuple[float, float] | None:
    """Letzter Rohwert (ts, value) vor ``before_ts`` aus Hot Buffer oder Monatsarchiv.

    Mit ``index`` zählen als gelöscht markierte Vorkommen nicht: Jede andere Abfrage der Rohwerte lässt sie weg
    (``_read_hot_rows_filtered``, ``cleanup.iter_raw_rows``), und als Randwert (Start eines Zählerfensters, Zustand
    vor dem Fenster) würde ein markierter Ausreißer sonst das ganze Fenster verfälschen: ein Zählerrückgang auf 0, den
    man gerade markiert hat, ließe die nächste Differenz als Tagesverbrauch erscheinen. Ohne ``index`` bleibt es beim
    ungefilterten Lesen (Aufrufer ohne Zugriff auf den Index)."""
    archive_dir = entity_dir(data_dir, "archive", entity_id)
    # Der Monat unmittelbar VOR before_ts: Liegt die Grenze auf einem Monatsersten, kann dessen Datei nichts davor enthalten.
    current_month = datetime.fromtimestamp(before_ts - 0.002, tz).strftime("%Y-%m")

    def point_in(month: str) -> tuple[float, float] | None:
        year, number = int(month[:4]), int(month[5:7])
        following = (year + 1, 1) if number == 12 else (year, number + 1)
        deleted: dict[float, int] = {}
        if index is not None:
            deleted = index.get_deleted_counts(
                entity_id, datetime(year, number, 1, tzinfo=tz).timestamp(),
                min(before_ts, datetime(*following, 1, tzinfo=tz).timestamp()),
            )
        # Erst die Hot-Datei, dann das Archiv: Die Rotation schreibt das Archiv, bevor sie die Hot-Datei entfernt, so geht
        # der Monat auch dann nicht verloren, wenn sie gerade dazwischen läuft.
        try:
            hot = _last_hot_point(hot_path(data_dir, entity_id, datetime(year, number, 15, tzinfo=tz).timestamp(), tz),
                                  before_ts, deleted, read_cache)
        except FileNotFoundError:
            hot = None
        archive = archive_dir / f"{month}.parquet"
        archived = None
        if archive.is_file() and not is_empty_file(archive):
            archived = _last_point_before(archive, before_ts, deleted)
        # Beides gibt es nach einer unterbrochenen Rotation und bei nachgetragenen Werten eines schon archivierten Monats:
        # Der spätere Wert gilt, bei gleichem Zeitstempel das Archiv.
        if hot is None or (archived is not None and archived[0] >= hot[0]):
            return archived
        return hot

    point = point_in(current_month)
    if point is not None:
        return point

    # Rückwärts weiter, damit der letzte bekannte Wert selbst bei einem oder mehreren Monaten ohne Messpunkt gilt. Ein
    # abgeschlossener Monat, dessen Hot-Datei noch nicht rotiert ist, steht nur dort; erst die Hot-Dateien auflisten, dann
    # das Archiv (Reihenfolge wie oben).
    months = {path.stem[len(entity_id) + 1:] for path in find_stale_hot_files(data_dir, entity_id, before_ts, tz)}
    months.update(path.stem for path in parquet_files(archive_dir, "????-??.parquet"))
    for month in sorted((month for month in months if month < current_month), reverse=True):
        point = point_in(month)
        if point is not None:
            return point
    return None


#: Längstes Fenster der Auflösungsstufen: So weit hinter dem Ende kann eine Fensterzeile stehen, die noch davor gilt.
_LONGEST_RESOLVED_WINDOW = 3600.0


def _raw_standard_rows(
    data_dir: Path, index: Index, entity_id: str, start_ts: float, end_ts: float, tz: ZoneInfo, now_local: datetime,
    read_cache: QueryReadCache | None, budget: RowBudget | None = None,
) -> list[tuple]:
    """Rohzeilen eines Messwerts in [start_ts, end_ts) als (ts, value, min_value, max_value). Mit ``budget`` gilt dessen
    Grenze statt MAX_RAW_QUERY_POINTS (feste Gruppierung: durchlaufen, nicht ausliefern).

    Eine zusammengefasste Zeile trägt das Ende ihres Fensters. Sind die Zeilen zusammengefasst, kommt deshalb die erste
    Fensterzeile ab end_ts dazu; compute_duration_rollup() zählt davon nur den Teil vor dem Ende."""
    def read(from_ts: float, to_ts: float):
        rows = cleanup.iter_raw_rows(
            data_dir, index, entity_id, from_ts, to_ts, tz, now=now_local,
            max_rows=MAX_RAW_QUERY_POINTS if budget is None else min(MAX_RAW_SCAN_ROWS, max(0, budget.left)),
            hot_rows_loader=read_cache.read_hot_rows_with_extremes if read_cache is not None else None, extremes=True,
            hot_window_loader=read_cache.hot_window if read_cache is not None else None,
        )
        return rows if budget is None else budget.count(rows)

    rows = list(read(start_ts, end_ts))
    if end_ts < now_local.timestamp() and (not rows or any(row[2] is not None for row in rows)):
        following = next(iter(read(end_ts, end_ts + _LONGEST_RESOLVED_WINDOW + 1.0)), None)
        if following is not None and following[2] is not None:
            rows.append(following)
    return rows


def configured_window(index: Index, entity_id: str, rows: list[tuple], start_ts: float, tz: ZoneInfo) -> int | None:
    """Eingestellte Fensterlänge zusammengefasster Zeilen im Monat von start_ts; None ohne solche Zeilen."""
    if not any(len(row) > 2 and row[2] is not None for row in rows):
        return None
    start = datetime.fromtimestamp(start_ts, tz)
    compacted = index.get_compacted_month(entity_id, start.year, start.month)
    entity = index.get_entity(entity_id)
    return resolution_seconds(
        compacted["target_resolution"] if compacted is not None else entity["resolution"] if entity is not None else "raw"
    )


def _standard_duration_rows(
    data_dir: Path, index: Index, entity_id: str, rows: list[tuple], key_fn, next_fn, start_ts: float, end_ts: float,
    tz: ZoneInfo, now_local: datetime, read_cache: QueryReadCache | None,
) -> list[rollup.FineRow]:
    """Messwert-Buckets nach Dauer für [start_ts, end_ts), höchstens bis jetzt (rollup.compute_duration_rollup)."""
    hold_end = min(end_ts, now_local.timestamp())
    if hold_end <= start_ts:
        return []
    outages, known_from = rollup.outage_context(index, entity_id, start_ts, hold_end)
    resolved_window = configured_window(index, entity_id, rows, start_ts, tz)
    return rollup.compute_duration_rollup(
        rows, _boundary_point(data_dir, entity_id, start_ts, tz, read_cache, index=index), key_fn, next_fn,
        start_ts, hold_end, outages, known_from, resolved_window,
    )


def _query_live_fine(
    data_dir: Path,
    index: Index,
    entity_id: str,
    aggregation_type: str,
    range_key: str,
    chart_type: str,
    window_start: datetime,
    window_end: datetime,
    tz: ZoneInfo,
    now_local: datetime,
    read_cache: QueryReadCache | None = None,
    only_reported: bool = False,
    bucket_seconds: int | None = None,
) -> list[rollup.FineRow]:
    """bucket_seconds: feste Abschnittslänge statt der aus range_key (Export-API, ``minute_rows``).

    only_reported: Messwert-Buckets nur aus den Meldungen darin, nach Anzahl gemittelt und ohne gehaltenen Wert.
    Das Wetterdashboard braucht das, wo es Stille selbst deutet (Nacht beim Tageslicht, Mittel der letzten Minuten).

    Stunde/Tag lesen IMMER Rohdaten, nie Rollups (Konzept Abschnitt 02) — über
    cleanup.iter_raw_rows, damit auch das Navigieren in einen bereits archivierten
    Vormonat funktioniert (liest dann aus dem Archiv statt aus dem Hot Buffer)."""
    if bucket_seconds is None:
        bucket_seconds = (
            3600
            if chart_type == "bar" and BAR_RESOLUTION.get(range_key) == "stunde"
            else LIVE_BUCKET_SECONDS[aggregation_type][range_key]
        )
    key_fn = rollup.seconds_bucket_key(tz, bucket_seconds)
    next_fn = rollup.seconds_bucket_next(bucket_seconds)
    if aggregation_type == "standard" and not only_reported:
        rows = _raw_standard_rows(
            data_dir, index, entity_id, window_start.timestamp(), window_end.timestamp(), tz, now_local, read_cache
        )
        return _standard_duration_rows(
            data_dir, index, entity_id, rows, key_fn, next_fn, window_start.timestamp(), window_end.timestamp(),
            tz, now_local, read_cache,
        )
    rows = list(
        cleanup.iter_raw_rows(
            data_dir,
            index,
            entity_id,
            window_start.timestamp(),
            window_end.timestamp(),
            tz,
            now=now_local,
            max_rows=MAX_RAW_QUERY_POINTS,
            hot_rows_loader=read_cache.read_hot_rows if read_cache is not None else read_rows,
        )
    )
    if aggregation_type == "standard":
        rows = [row for row in rows if not rollup.is_carry(row)]  # nur Meldungen
    boundary_ts, boundary = (
        (_boundary_point(data_dir, entity_id, window_start.timestamp(), tz, read_cache, index=index) or (None, None))
        if aggregation_type in ("counter", "switch")
        else (None, None)
    )
    fine, _ = rollup.compute_fine_rollup_with_key(
        rows, aggregation_type, key_fn, boundary, window_end.timestamp(), bucket_next_fn=next_fn,
        window_start_ts=window_start.timestamp(), **_counter_context(index, entity_id, aggregation_type, boundary_ts),
    )
    return fine


def _rollup_rows_from_table(table) -> list[rollup.FineRow]:
    """Baut FineRow-Zeilen aus einer gelesenen Rollup-Tabelle.

    to_pylist() statt .column(col)[i].as_py() pro Zelle (siehe PERFORMANCE.md,
    ZP-007) — eine vektorisierte Konvertierung je Spalte statt table.num_rows
    einzelner Zugriffe je Spalte, analog zum bestehenden Muster in
    rollup.append_completed_month().
    """
    columns = table.column_names
    if "idx" in columns:
        return _state_rows_from_table(table)
    present = [col for col in ("value", "min_value", "max_value", "covered_seconds", "reports", "on_seconds", "on_count") if col in columns]
    bucket_starts = table.column("bucket_start").to_pylist()
    values_by_col = {col: table.column(col).to_pylist() for col in present}
    # Die Formen, die es in Wirklichkeit gibt (Messwert mit und ohne abgedeckte Zeit, Zähler), ohne je Zeile ein Wörterbuch für
    # FineRow(**kwargs) zu bauen: In der Vergleichstabelle sind das hunderttausende Zeilen je Aufruf.
    if present == ["value", "min_value", "max_value"]:
        fine_row = rollup.FineRow
        return [
            fine_row(bucket_start, value, low, high)
            for bucket_start, value, low, high in zip(
                bucket_starts, values_by_col["value"], values_by_col["min_value"], values_by_col["max_value"], strict=True,
            )
        ]
    if present == ["value", "min_value", "max_value", "covered_seconds", "reports"]:
        fine_row = rollup.FineRow
        return [
            fine_row(bucket_start, value, low, high, None, None, None, covered, reports)
            for bucket_start, value, low, high, covered, reports in zip(
                bucket_starts, *(values_by_col[col] for col in present), strict=True,
            )
        ]
    if present == ["value"]:
        fine_row = rollup.FineRow
        return [fine_row(bucket_start, value) for bucket_start, value in zip(bucket_starts, values_by_col["value"], strict=True)]
    rows = []
    for i, bucket_start in enumerate(bucket_starts):
        kwargs = {"bucket_start": bucket_start}
        for col in present:
            kwargs[col] = values_by_col[col][i]
        rows.append(rollup.FineRow(**kwargs))
    return rows


def _state_rows_from_table(table) -> list[rollup.FineRow]:
    """Langformat der Zustands-Rollups (eine Zeile je Bucket und Zustand)
    zurück zu einer FineRow je Bucket."""
    grouped: dict[float, dict[int, tuple[float, int]]] = {}
    for bucket_start, idx, seconds, entries in zip(
        table.column("bucket_start").to_pylist(),
        table.column("idx").to_pylist(),
        table.column("seconds").to_pylist(),
        table.column("entries").to_pylist(),
    ):
        grouped.setdefault(bucket_start, {})[idx] = (seconds or 0.0, entries or 0)
    return [
        rollup.FineRow(bucket_start=bucket_start, states=states)
        for bucket_start, states in sorted(grouped.items())
    ]


# Prozessweiter Cache für die Tabellen feiner Rollup-Stufen (tag/stunde). Die Vergleichstabellen von Energie- und
# Wetterdashboard lesen bei jedem Aufruf dieselben, sich überlappenden Zeiträume (Monat, Vormonat, Jahr, Vorjahr) je Entität
# neu aus der Parquet-Datei; gemessen gingen etwa drei Viertel der Wetter-Tabelle (2,5 s) in diese Lesungen. Ein Cache über
# fertige Ausschnitte (FineRow-Listen) hat nicht getragen: Die Ausschnitte überlappen, belegten zusammen ein Vielfaches der
# Datei und verdrängten sich gegenseitig. Deshalb liegt die Tabelle einer Datei als Arrow-Tabelle im Speicher (spaltenweise,
# gemessen 61 MB für alle 115 stunde-Dateien der Testdaten gegenüber 2,2 Mio. Python-Objekten) und der Ausschnitt wird daraus
# gefiltert. Gültigkeit: Änderungszeit und Größe der Datei. Rollup, Import, Restore und Löschen schreiben die Datei neu, ein
# Fingerabdruck erspart jede Invalidierung an den Schreibstellen. Begrenzt nach Bytes, die ältesten fliegen zuerst.
_FINE_TABLE_CACHE: "OrderedDict[str, tuple[tuple, object]]" = OrderedDict()
_FINE_TABLE_CACHE_LOCK = threading.Lock()
_FINE_TABLE_CACHE_MAX_BYTES = 80 * 1024 * 1024
_fine_table_cache_bytes = 0


def _fine_table_cached(path: Path):
    """Gesamte Tabelle einer feinen Rollup-Datei (aus dem Cache, sonst gelesen); None, wenn es die Datei nicht gibt."""
    global _fine_table_cache_bytes
    try:
        stat = path.stat()
    except OSError:
        return None
    fingerprint = (stat.st_mtime_ns, stat.st_size)
    key = str(path)
    with _FINE_TABLE_CACHE_LOCK:
        cached = _FINE_TABLE_CACHE.get(key)
        if cached is not None and cached[0] == fingerprint:
            _FINE_TABLE_CACHE.move_to_end(key)
            return cached[1]
    table = rollup.read_rollup_table(path)
    size = table.nbytes
    if size > _FINE_TABLE_CACHE_MAX_BYTES // 4:
        return table  # eine einzelne Datei soll den Cache nicht allein füllen
    with _FINE_TABLE_CACHE_LOCK:
        old = _FINE_TABLE_CACHE.pop(key, None)
        if old is not None:
            _fine_table_cache_bytes -= old[1].nbytes
        _FINE_TABLE_CACHE[key] = (fingerprint, table)
        _fine_table_cache_bytes += size
        while _fine_table_cache_bytes > _FINE_TABLE_CACHE_MAX_BYTES and _FINE_TABLE_CACHE:
            _key, (_fp, dropped) = _FINE_TABLE_CACHE.popitem(last=False)
            _fine_table_cache_bytes -= dropped.nbytes
    return table


def _read_rollup_rows(
    data_dir: Path, entity_id: str, level: str, start_ts: float, end_ts: float,
    read_cache: QueryReadCache | None = None,
) -> list[rollup.FineRow]:
    """Liest einen Zeitausschnitt einer Rollup-Stufe.

    Die Stufenprüfung steht hier und nicht bei den Aufrufern: Ein Cache über
    eine feine Stufe wäre ein Speicherproblem (siehe CACHEABLE_ROLLUP_LEVELS),
    und eine solche Entscheidung soll nicht an jeder Aufrufstelle erneut
    richtig getroffen werden müssen.
    """
    if read_cache is not None and level in CACHEABLE_ROLLUP_LEVELS:
        return [
            row for row in read_cache.read_rollup_rows(data_dir, entity_id, level)
            if start_ts <= row.bucket_start < end_ts
        ]
    path = rollup.rollup_path(data_dir, entity_id, level)
    table = _fine_table_cached(path)
    if table is None:
        return []
    bucket = table.column("bucket_start")
    table = table.filter(pc.and_(pc.greater_equal(bucket, start_ts), pc.less(bucket, end_ts)))
    return _rollup_rows_from_table(table)


def _aggregate_rollup_rows(
    rows: list[rollup.FineRow], aggregation_type: str, level: str, tz: ZoneInfo
) -> list[rollup.FineRow]:
    """Verdichtet vorhandene feinere Rollups auf eine gröbere Anzeigestufe."""
    key_fn = rollup.named_bucket_key(tz, level)
    grouped: dict[float, list[rollup.FineRow]] = {}
    for row in rows:
        bucket_start = key_fn(row.bucket_start).timestamp()
        grouped.setdefault(bucket_start, []).append(row)

    result: list[rollup.FineRow] = []
    for bucket_start, bucket_rows in sorted(grouped.items()):
        if aggregation_type == "counter":
            result.append(
                rollup.FineRow(
                    bucket_start=bucket_start,
                    value=sum(row.value or 0.0 for row in bucket_rows),
                )
            )
        elif aggregation_type == "switch":
            result.append(
                rollup.FineRow(
                    bucket_start=bucket_start,
                    on_seconds=sum(row.on_seconds or 0.0 for row in bucket_rows),
                    on_count=rollup.sum_counts(bucket_rows),
                )
            )
        else:
            result.append(rollup.merge_standard_rows(bucket_rows, bucket_start))
    return result


def _with_silent_months(
    rows: list[rollup.FineRow], data_dir: Path, index: Index, entity_id: str, level: str, start: datetime, end: datetime,
    tz: ZoneInfo, now_local: datetime, read_cache: QueryReadCache | None,
) -> list[rollup.FineRow]:
    """Ergänzt abgeschlossene Monate eines Messwerts, in denen gar nichts gemeldet wurde (Stufe stunde oder monat).

    Ein Archivmonat und damit sein Rollup entsteht nur durch eine Meldung. Seit Ausfälle gemeldet werden, heißt Stille
    aber „unverändert“: Ohne diese Ergänzung verschwände der Wert eines ruhigen Monats, sobald der Monat vorbei ist."""
    known_from = rollup.outage_context(index, entity_id, start.timestamp(), end.timestamp())[1]
    if known_from is None or known_from >= end.timestamp():
        return rows
    month_key, month_next = rollup.named_bucket_key(tz, "monat"), rollup.named_bucket_next(tz, "monat")
    present = {month_key(row.bucket_start) for row in rows}
    archive = entity_dir(data_dir, "archive", entity_id)
    added: list[rollup.FineRow] = []
    cursor = month_key(max(start.timestamp(), known_from))
    while cursor < end:
        following = month_next(cursor)
        if cursor not in present and not (archive / f"{cursor:%Y-%m}.parquet").exists():
            # Eine noch nicht rotierte Hot-Datei des Monats liefert iter_raw_rows() mit.
            month_rows = _raw_standard_rows(
                data_dir, index, entity_id, cursor.timestamp(), following.timestamp(), tz, now_local, read_cache
            )
            hours = [
                row for row in _standard_duration_rows(
                    data_dir, index, entity_id, month_rows, rollup.named_bucket_key(tz, "stunde"),
                    rollup.named_bucket_next(tz, "stunde"), cursor.timestamp(), min(following, end).timestamp(),
                    tz, now_local, read_cache,
                )
                if row.bucket_start >= start.timestamp()
            ]
            if hours:
                added += [rollup.merge_standard_rows(hours, cursor.timestamp())] if level == "monat" else hours
        cursor = following
    return sorted(rows + added, key=lambda row: row.bucket_start) if added else rows


def _with_silent_switch_months(
    rows: list[rollup.FineRow], data_dir: Path, index: Index, entity_id: str, level: str, start: datetime, end: datetime,
    tz: ZoneInfo, now_local: datetime, read_cache: QueryReadCache | None,
) -> list[rollup.FineRow]:
    """Ergänzt abgeschlossene Monate, in denen ein Schalter nicht gewechselt hat (Stufe stunde oder monat).

    Wie bei _with_silent_months() gibt es für sie weder Archiv noch Rollup; war er vorher an, blieb er es aber den ganzen
    Monat. Ein Monat mit Rollup, aber ohne Archivdatei (Rohwerte entfernt), behält seine Zahl, auch wenn sie null ist."""
    month_key, month_next = rollup.named_bucket_key(tz, "monat"), rollup.named_bucket_next(tz, "monat")
    key_fn, next_fn = rollup.named_bucket_key(tz, level), rollup.named_bucket_next(tz, level)
    archive = entity_dir(data_dir, "archive", entity_id)
    loader = read_cache.read_hot_rows if read_cache is not None else read_rows
    added: list[rollup.FineRow] = []
    state: float | None = None
    state_known = False  # gilt von einem stillen Monat zum nächsten weiter, statt ihn jedes Mal neu zu suchen
    entity = index.get_entity(entity_id)
    first_ts = entity["first_ts"] if entity is not None else None
    cursor = month_key(max(start.timestamp(), first_ts or 0.0))  # vor dem ersten Wert gibt es keinen Zustand
    while cursor < end:
        following = month_next(cursor)
        if (archive / f"{cursor:%Y-%m}.parquet").exists() or _read_rollup_rows(
            data_dir, entity_id, "monat", cursor.timestamp(), following.timestamp(), read_cache
        ):
            state_known = False
        else:
            lo, hi = max(cursor.timestamp(), start.timestamp()), min(following.timestamp(), end.timestamp())
            if not state_known:
                state, state_known = _boundary_value(data_dir, entity_id, lo, tz, read_cache, index=index), True
            # Leer, außer die Hot-Datei des Monats ist noch nicht archiviert.
            month_rows = list(cleanup.iter_raw_rows(
                data_dir, index, entity_id, lo, hi, tz, now=now_local, max_rows=MAX_RAW_SCAN_ROWS, hot_rows_loader=loader,
            ))
            added += rollup.compute_fine_rollup_with_key(
                month_rows, "switch", key_fn, state, hi, bucket_next_fn=next_fn, window_start_ts=lo,
            )[0]
            if month_rows:
                state = month_rows[-1][1]
        cursor = following
    return sorted(rows + added, key=lambda row: row.bucket_start) if added else rows


def _fine_rows_until(
    data_dir: Path,
    index: Index,
    entity_id: str,
    aggregation_type: str,
    level: str,
    start: datetime,
    end: datetime,
    tz: ZoneInfo,
    now_local: datetime,
    read_cache: QueryReadCache | None = None,
) -> list[rollup.FineRow]:
    """Feine Rollup-Zeilen (tag/stunde) für [start, end) — auch dann exakt, wenn
    ``start`` oder ``end`` MITTEN in einem Bucket liegt.

    Ein Rollup kennt nur ganze Buckets: ein Fenster, das um 17:51 Uhr des 6.
    Oktobers endet, würde mit ``bucket_start < end`` den GANZEN 6. Oktober
    mitzählen. Das trifft jede Abfrage, deren Ende nicht auf einer Bucket-Grenze
    liegt und in einem abgeschlossenen Monat (also im Rollup) liegt: den
    Vorjahresvergleich ("2025 YTD bis 06.10.") und den "Gleichen Zeitpunkt"-
    Vergleich einer Vorperiode. Der angeschnittene letzte Bucket wird deshalb
    aus den Rohdaten bis ``end`` neu berechnet, alle davor kommen weiter aus dem
    Rollup. Liegt ``end`` auf einer Grenze, bleibt es beim reinen Rollup-Lesen.

    Ebenso der Anfang (rollierende Zeiträume): Der Bucket, in dem ``start`` liegt, beginnt
    davor und fehlte mit ``bucket_start >= start`` ganz. Er kommt ab ``start`` aus den
    Rohdaten und trägt wie jeder andere seinen eigenen Beginn, auch wenn der vor ``start``
    liegt. Verglichen wird die absolute Zeit, siehe _bucket_rows()."""
    start_ts, end_ts = start.timestamp(), end.timestamp()
    if start_ts >= end_ts:
        return []
    key_fn, next_fn = rollup.named_bucket_key(tz, level), rollup.named_bucket_next(tz, level)
    rows: list[rollup.FineRow] = []
    first = key_fn(start_ts)
    if first.timestamp() < start_ts:
        following = next_fn(first).astimezone(tz)
        head_end = following if following.timestamp() < end_ts else end
        # Zeilengrenze wie bei fester Gruppierung: Ein dichter erster Tag darf mehr Werte haben, als die Rohansicht zeigt.
        rows += _raw_sections(
            data_dir, index, entity_id, aggregation_type, start.astimezone(tz), head_end, tz, now_local, key_fn, next_fn,
            read_cache or QueryReadCache(), RowBudget(MAX_RAW_SCAN_ROWS),
        )
        if head_end is end:
            return rows
        start = following
    tail_start = key_fn(end_ts)
    cut_end = tail_start.timestamp() < end_ts
    whole_end = tail_start if cut_end else end
    whole = _read_rollup_rows(
        data_dir, entity_id, level, start.timestamp(), whole_end.timestamp(), read_cache
    )
    if aggregation_type == "standard":
        whole = _with_silent_months(
            whole, data_dir, index, entity_id, level, start, whole_end, tz, now_local, read_cache
        )
    elif aggregation_type == "switch":
        whole = _with_silent_switch_months(
            whole, data_dir, index, entity_id, level, start, whole_end, tz, now_local, read_cache
        )
    rows += whole
    if not cut_end:
        return rows
    raw_start = tail_start
    if aggregation_type == "standard":
        raw = _raw_standard_rows(
            data_dir, index, entity_id, raw_start.timestamp(), end.timestamp(), tz, now_local, read_cache
        )
        return rows + _standard_duration_rows(
            data_dir, index, entity_id, raw, key_fn, rollup.named_bucket_next(tz, level),
            raw_start.timestamp(), end.timestamp(), tz, now_local, read_cache,
        )
    raw = list(
        cleanup.iter_raw_rows(
            data_dir,
            index,
            entity_id,
            raw_start.timestamp(),
            end.timestamp(),
            tz,
            now=now_local,
            max_rows=MAX_RAW_QUERY_POINTS,
            hot_rows_loader=read_cache.read_hot_rows if read_cache is not None else read_rows,
        )
    )
    boundary_ts, boundary = (
        (_boundary_point(data_dir, entity_id, raw_start.timestamp(), tz, read_cache, index=index) or (None, None))
        if aggregation_type in ("counter", "switch")
        else (None, None)
    )
    tail, _ = rollup.compute_fine_rollup_with_key(
        raw, aggregation_type, key_fn, boundary, end.timestamp(),
        bucket_next_fn=rollup.named_bucket_next(tz, level), window_start_ts=raw_start.timestamp(),
        **_counter_context(index, entity_id, aggregation_type, boundary_ts),
    )
    return rows + tail


def _month_rows_until(
    data_dir: Path,
    index: Index,
    entity_id: str,
    aggregation_type: str,
    start: datetime,
    end: datetime,
    tz: ZoneInfo,
    now_local: datetime,
    read_cache: QueryReadCache | None = None,
) -> list[rollup.FineRow]:
    """Monats-Rollup-Zeilen für [start, end) — ein angeschnittener erster oder
    letzter Monat wird aus feineren Daten zusammengesetzt, statt zu fehlen bzw. als
    GANZER Monat zu zählen (siehe _fine_rows_until). Er entsteht aus denselben Tages-/
    Stunden-Zeilen und derselben Verdichtung wie die Monatszeile im Rollup selbst und
    trägt wie sie den Monatsanfang als Zeitstempel, auch wenn der vor ``start`` liegt."""
    if start >= end:
        return []
    month_key = rollup.named_bucket_key(tz, "monat")

    def partial_month(month: datetime, part_start: datetime, part_end: datetime) -> list[rollup.FineRow]:
        fine = _fine_rows_until(
            data_dir, index, entity_id, aggregation_type, FINE_LEVEL[aggregation_type],
            part_start, part_end, tz, now_local, read_cache,
        )
        return [rollup.aggregate_fine_to_month(fine, aggregation_type, month.timestamp())] if fine else []

    head_month, tail_month = month_key(start.timestamp()), month_key(end.timestamp())
    rows: list[rollup.FineRow] = []
    whole_start = start
    if head_month < start:
        whole_start = rollup.named_bucket_next(tz, "monat")(head_month)
        rows += partial_month(head_month, start, min(whole_start, end))
        if whole_start >= end:
            return rows
    if whole_start < tail_month:
        whole = _read_rollup_rows(
            data_dir, entity_id, "monat", whole_start.timestamp(), tail_month.timestamp(), read_cache
        )
        if aggregation_type == "standard":
            whole = _with_silent_months(
                whole, data_dir, index, entity_id, "monat", whole_start, tail_month, tz, now_local, read_cache
            )
        elif aggregation_type == "switch":
            whole = _with_silent_switch_months(
                whole, data_dir, index, entity_id, "monat", whole_start, tail_month, tz, now_local, read_cache
            )
        rows += whole
    if tail_month < end:
        rows += partial_month(tail_month, tail_month, end)
    return rows


def _live_standard_hours(
    data_dir: Path, index: Index, entity_id: str, start: datetime, end: datetime, tz: ZoneInfo, now_local: datetime,
    read_cache: QueryReadCache | None,
) -> list[rollup.FineRow]:
    """Stundenzeilen eines Messwerts im laufenden Monat, nach Dauer wie beim Archivieren."""
    rows = _read_hot_rows_filtered(
        data_dir, entity_id, index, now_local.timestamp(), start.timestamp(),
        end.timestamp() + _LONGEST_RESOLVED_WINDOW + 1.0, tz, read_cache, extremes=True,
    )
    # Hinter dem Ende zählt nur die erste Fensterzeile (siehe _raw_standard_rows).
    inside = [row for row in rows if row[0] < end.timestamp()]
    following = rows[len(inside)] if len(rows) > len(inside) else None
    if following is not None and following[2] is not None:
        inside.append(following)
    return _standard_duration_rows(
        data_dir, index, entity_id, inside, rollup.named_bucket_key(tz, "stunde"), rollup.named_bucket_next(tz, "stunde"),
        start.timestamp(), end.timestamp(), tz, now_local, read_cache,
    )


def _query_completed_plus_live_fine(
    data_dir: Path,
    index: Index,
    entity_id: str,
    aggregation_type: str,
    chart_type: str,
    window_start: datetime,
    window_end: datetime,
    tz: ZoneInfo,
    now_local: datetime,
    read_cache: QueryReadCache | None = None,
) -> list[rollup.FineRow]:
    """Für week/month: abgeschlossene Tage/Stunden aus dem Rollup + laufender
    Monat live aus dem Hot Buffer, an derselben Bucket-Größe (tag/stunde).

    current_month_start kommt bewusst aus now_local (der tatsächlichen Uhrzeit),
    nicht aus window_end — sonst würde eine Navigation in einen vergangenen Monat
    fälschlich versuchen, dessen (längst rotierten) Hot Buffer zu lesen."""
    level = (
        BAR_RESOLUTION["week"]
        if chart_type == "bar"
        else FINE_LEVEL[aggregation_type]
    )
    current_month_start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    completed_end = min(window_end, current_month_start)
    source_level = FINE_LEVEL[aggregation_type]
    completed = _fine_rows_until(
        data_dir, index, entity_id, aggregation_type, source_level,
        window_start, completed_end, tz, now_local, read_cache,
    )
    if level != source_level:
        completed = _aggregate_rollup_rows(completed, aggregation_type, level, tz)

    live_start = max(window_start, current_month_start)
    live: list[rollup.FineRow] = []
    if live_start < window_end and aggregation_type == "standard":
        # Erst Stunden, dann gröber: derselbe Weg wie bei abgeschlossenen Monaten, sonst wichen die Werte voneinander ab.
        live = _live_standard_hours(data_dir, index, entity_id, live_start, window_end, tz, now_local, read_cache)
        if level != source_level:
            live = _aggregate_rollup_rows(live, aggregation_type, level, tz)
    elif live_start < window_end:
        rows = _read_hot_rows_filtered(
            data_dir, entity_id, index, now_local.timestamp(), live_start.timestamp(), window_end.timestamp(), tz,
            read_cache,
        )
        boundary_ts, boundary = (
            (_boundary_point(data_dir, entity_id, live_start.timestamp(), tz, read_cache, index=index) or (None, None))
            if aggregation_type in ("counter", "switch")
            else (None, None)
        )
        key_fn = rollup.named_bucket_key(tz, level)
        next_fn = rollup.named_bucket_next(tz, level)
        live, _ = rollup.compute_fine_rollup_with_key(
            rows, aggregation_type, key_fn, boundary, window_end.timestamp(), bucket_next_fn=next_fn,
            window_start_ts=live_start.timestamp(), **_counter_context(index, entity_id, aggregation_type, boundary_ts),
        )

    return sorted(completed + live, key=lambda r: r.bucket_start)


def _hourly_rows(
    data_dir: Path, index: Index, entity_id: str, aggregation_type: str, window_start: datetime, window_end: datetime,
    tz: ZoneInfo, now_local: datetime, read_cache: QueryReadCache | None,
) -> list[rollup.FineRow]:
    """Stundenzeilen über ein beliebig langes Fenster, siehe query_hourly_counter_series()."""
    current_month_start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    completed_end = min(window_end, current_month_start)
    completed = _read_rollup_rows(
        data_dir, entity_id, "stunde", window_start.timestamp(), completed_end.timestamp()
    )
    if aggregation_type == "standard" and window_start < completed_end:
        completed = _with_silent_months(
            completed, data_dir, index, entity_id, "stunde", window_start, completed_end, tz, now_local, read_cache
        )

    live_start = max(window_start, current_month_start)
    live: list[rollup.FineRow] = []
    if live_start < window_end and aggregation_type == "standard":
        live = _live_standard_hours(data_dir, index, entity_id, live_start, window_end, tz, now_local, read_cache)
    elif live_start < window_end:
        rows = _read_hot_rows_filtered(
            data_dir, entity_id, index, now_local.timestamp(), live_start.timestamp(), window_end.timestamp(), tz,
            read_cache,
        )
        boundary_ts, boundary = (
            _boundary_point(data_dir, entity_id, live_start.timestamp(), tz, read_cache, index=index) or (None, None)
        )
        key_fn = rollup.named_bucket_key(tz, "stunde")
        next_fn = rollup.named_bucket_next(tz, "stunde")
        live, _ = rollup.compute_fine_rollup_with_key(
            rows, aggregation_type, key_fn, boundary, window_end.timestamp(), bucket_next_fn=next_fn,
            **_counter_context(index, entity_id, aggregation_type, boundary_ts),
        )
    return completed + live


def hourly_rows(
    data_dir: Path, index: Index, entity_id: str, aggregation_type: str, window_start: datetime, window_end: datetime,
    tz: ZoneInfo, now_local: datetime, read_cache: QueryReadCache | None = None,
) -> list[rollup.FineRow]:
    """Stundenzeilen eines Messwerts (Ø, Min, Max) oder Schalters (Einschaltdauer) über ein freies Fenster, für die
    Export-API (export_api.py). Derselbe Weg wie die Tageswerte (``_daily_points``): Schalter zählen im laufenden
    Monat ab dem Zustand, der zu Monatsbeginn galt (``_hourly_rows`` ließe diese erste Strecke weg)."""
    if aggregation_type not in ("standard", "switch"):
        raise ValueError(aggregation_type)
    return _query_completed_plus_live_fine(
        data_dir, index, entity_id, aggregation_type, "line", window_start, window_end, tz, now_local, read_cache,
    )


def minute_rows(
    data_dir: Path, index: Index, entity_id: str, aggregation_type: str, window_start: datetime, window_end: datetime,
    tz: ZoneInfo, now_local: datetime, bucket_seconds: int, read_cache: QueryReadCache | None = None,
) -> list[rollup.FineRow]:
    """Abschnitte von ``bucket_seconds`` (1, 5 oder 15 Minuten) eines Messwerts (nach Dauer, Ø, Min, Max) oder Schalters
    (Einschaltdauer) über ein freies Fenster, für die Export-API (export_api.py). Derselbe Weg wie die Charts in der
    Ansicht Stunde und Tag (immer aus den Rohwerten, auch in archivierten Monaten)."""
    if aggregation_type not in ("standard", "switch"):
        raise ValueError(aggregation_type)
    return _query_live_fine(
        data_dir, index, entity_id, aggregation_type, "hour", "line", window_start, window_end, tz, now_local,
        read_cache, bucket_seconds=bucket_seconds,
    )


def monthly_rows(
    data_dir: Path, index: Index, entity_id: str, aggregation_type: str, window_start: datetime, window_end: datetime,
    tz: ZoneInfo, now_local: datetime, read_cache: QueryReadCache | None = None,
) -> list[rollup.FineRow]:
    """Monatszeilen eines Messwerts (Ø, Min, Max) oder Schalters (Einschaltdauer) über ein freies Fenster, für die
    Export-API (export_api.py). Derselbe Weg wie die Linien der Jahresansicht: abgeschlossene Monate aus dem Rollup,
    der laufende live. Monate in ``tz`` (der App-Zone, in der die Rollups liegen)."""
    if aggregation_type not in ("standard", "switch"):
        raise ValueError(aggregation_type)
    return _query_year_level(
        data_dir, index, entity_id, aggregation_type, "year", "line", window_start, window_end, tz, now_local,
        read_cache,
    )


def silent_hours(
    data_dir: Path, index: Index, entity_id: str, window_start: datetime, window_end: datetime, tz: ZoneInfo,
    now_local: datetime, read_cache: QueryReadCache | None = None,
) -> set[float]:
    """Stundenanfänge, in denen ein Messwert nichts gemeldet hat und nur sein letzter Wert weiter angenommen wird.

    Seit die Integration Ausfälle meldet, heißt Stille „unverändert“; solche Stunden zählen hier nicht mehr."""
    entity = index.get_entity(entity_id)
    if entity is None or entity["aggregation_type"] != "standard":
        return set()
    known_from = entity["outages_since"]
    return {
        row.bucket_start
        for row in _hourly_rows(data_dir, index, entity_id, "standard", window_start, window_end, tz, now_local, read_cache)
        if row.reports == 0 and (known_from is None or row.bucket_start < known_from)
    }


def points_for_extremes(points: list[dict]) -> list[dict]:
    """Die Punkte einer Serie, aus denen Tiefst- und Höchstwert kommen; dieselbe Regel wie rollup.rows_for_extremes().
    Für die Legende im Browser steht sie noch einmal in static/js/legend-render.js."""
    return [point for point in points if not point.get("held")] or points


def query_hourly_counter_series(
    data_dir: Path,
    index: Index,
    entity_id: str,
    window_start: datetime,
    window_end: datetime,
    tz: ZoneInfo,
    now_local: datetime,
    read_cache: QueryReadCache | None = None,
    aggregation_type: str = "counter",
) -> dict[float, float]:
    """(Bucket-Zeitstempel -> Stunden-Delta) einer Zähler-Entität über ein
    beliebig langes Fenster (mehrere Monate/ein Jahr), aus der zusätzlichen
    Stunden-Rollup-Stufe (rollup/<entity>/stunde.parquet, siehe
    rollup.append_completed_month hourly_rollup) für abgeschlossene Monate +
    live aus dem Hot Buffer für den laufenden Monat — dieselbe
    Rollup/Live-Aufteilung wie _query_completed_plus_live_fine(), aber fest
    auf Stunden-Buckets und ohne dessen Beschränkung auf ein Fenster
    innerhalb des laufenden/vorherigen Monats.

    Nur für Zähler mit gesetztem entities.hourly_rollup sinnvoll — ohne
    Rollup-Datei liefert der abgeschlossene Teil einfach nichts (kein
    Fehler), Aufrufer (energiedashboard_routes.py) filtert die Rolle
    entsprechend vorher.

    aggregation_type="standard": Stundenmittel eines Messwerts (z. B. Strompreis);
    die Stufe stunde.parquet gibt es dort ohnehin für jede Entität (FINE_LEVEL)."""
    rows = _hourly_rows(
        data_dir, index, entity_id, aggregation_type, window_start, window_end, tz, now_local, read_cache
    )
    if aggregation_type != "counter":
        # Eine Stunde ohne Messwert ist kein Wert 0 (bei einem Preis wäre das gratis).
        return {row.bucket_start: row.value for row in rows if row.value is not None}
    return {row.bucket_start: (row.value or 0.0) for row in rows}


#: Ein Tag mit Messwerten (Standard, Schalter) gilt nur bei so vielen Stunden mit Werten als belegt.
#: Sonst entstünden Frosttage, Rekorde und Tagesmittel aus Lückentagen (ROADMAP 1.43).
DAILY_MIN_HOURS = 18

#: Messwerte werden nur bei Änderung gespeichert: Bleibt der Wert (etwa bei Frost um 0 °C und ganzen
#: Grad) stundenlang gleich, gibt es für diese Stunden keine Zeile, obwohl er galt. Für die Tageswerte
#: gilt ein Wert deshalb höchstens so viele Stunden über seine eigene hinaus weiter. Längere Stille
#: bleibt Lücke, damit ein Ausfall nicht als gleichbleibende Temperatur erscheint.
DAILY_CARRY_HOURS = 12


def _carry_forward_hours(
    rows: list[rollup.FineRow], window_end_ts: float, now_ts: float, max_hours: int = DAILY_CARRY_HOURS,
) -> list[rollup.FineRow]:
    """Ergänzt Stundenzeilen ohne Änderung um den zuletzt bekannten Wert (höchstens ``max_hours`` Stunden).

    Es wird nie über die nächste echte Zeile, das Fensterende oder die aktuelle Stunde hinaus ergänzt.
    Angenommen wird der Stunden-Ø der letzten Zeile (der letzte Rohwert steckt nicht im Rollup); Min und
    Max der ergänzten Stunde sind dieser Wert.

    Nur nach Zeilen ohne ``covered_seconds``: Die nach Dauer gerechneten Stunden enthalten den gehaltenen Wert schon, und
    wo er dort endet (Ausfall, Haltegrenze), darf ihn hier nichts verlängern."""
    filled: list[rollup.FineRow] = []
    last: rollup.FineRow | None = None
    for row in sorted(rows, key=lambda r: r.bucket_start):
        if row.value is None:
            continue
        if last is not None and last.covered_seconds is None:
            for step in range(1, max_hours + 1):
                slot = last.bucket_start + step * 3600.0
                if slot >= row.bucket_start:
                    break
                filled.append(rollup.FineRow(bucket_start=slot, value=last.value, min_value=last.value, max_value=last.value))
        filled.append(row)
        last = row
    if last is not None and last.covered_seconds is None:
        for step in range(1, max_hours + 1):
            slot = last.bucket_start + step * 3600.0
            if slot >= window_end_ts or slot > now_ts:
                break
            filled.append(rollup.FineRow(bucket_start=slot, value=last.value, min_value=last.value, max_value=last.value))
    return filled


@dataclass(frozen=True)
class DailyPoint:
    day_start: float  # Unix-Timestamp (UTC) von Mitternacht des lokalen Tages
    value: float | None  # Standard: Ø der Stunden-Ø; Zähler: Tagessumme; Schalter: Einschaltdauer in Sekunden
    min_value: float | None = None  # nur Standard: kleinster Rohwert des Tages
    max_value: float | None = None  # nur Standard: größter Rohwert des Tages
    hours: int = 24  # Stunden mit Werten (Standard, Schalter); beim Zähler nicht ermittelt
    covered: bool = True  # genug Stunden mit Werten (>= DAILY_MIN_HOURS); beim Zähler immer True
    count: int | None = None  # nur Schalter: Einschaltvorgänge des Tages; None = nicht erfasst


def _daily_points(
    data_dir: Path,
    index: Index,
    entity_id: str,
    aggregation_type: str,
    window_start: datetime,
    window_end: datetime,
    tz: ZoneInfo,
    now_local: datetime,
    read_cache: QueryReadCache | None = None,
) -> list[DailyPoint]:
    """Tageswerte einer Entität über ein Fenster, ohne Cache (siehe query_daily_series()).

    Messwerte kommen aus den Stundenzeilen und werden je lokalem Kalendertag verdichtet: Ø ist das
    ungewichtete Mittel der Stunden-Ø, Min/Max sind die echten Rohwert-Extreme. Zähler kommen
    direkt aus ``tag.parquet`` (plus laufender Monat), Schalter liefern die Einschaltdauer je Tag.
    Tage ohne jede Zeile fehlen in der Antwort; Tage mit zu wenigen Stunden sind ``covered=False``
    und gehören nicht in Kenntage oder Rekorde. Zustands-Entitäten haben keine Tagesreihe (leer).
    Der laufende Tag ist enthalten, aber meist unvollständig: der Aufrufer entscheidet.
    """
    # Ein Wert, der seit dem Vorabend gilt, soll auch die Stunden am Anfang des Fensters füllen: Die Fortschreibung
    # braucht deshalb die letzte Zeile VOR dem Fenster (höchstens DAILY_CARRY_HOURS davor). Ohne sie hing das Ergebnis
    # des ersten Tages davon ab, wo das Fenster beginnt (1. Januar, Monatsanfang der Kenntage).
    carries = aggregation_type not in ("counter", "switch")
    read_start = (
        datetime.fromtimestamp(window_start.timestamp() - DAILY_CARRY_HOURS * 3600.0, tz) if carries else window_start
    )
    rows = _query_completed_plus_live_fine(
        data_dir, index, entity_id, aggregation_type, "line",
        read_start, window_end, tz, now_local, read_cache,
    )
    if aggregation_type == "counter":
        return [DailyPoint(day_start=row.bucket_start, value=row.value or 0.0) for row in rows]

    # Ein Durchlauf: der Tagesschlüssel (Zeitzonen-Umrechnung) ist der teure Teil bei 87.600 Zeilen
    # je zehn Jahre, deshalb nicht zweimal berechnen (einmal zum Zählen, einmal in der Verdichtung).
    key_fn = rollup.named_bucket_key(tz, "tag")
    is_switch = aggregation_type == "switch"
    if not is_switch:
        rows = _carry_forward_hours(rows, window_end.timestamp(), now_local.timestamp())
        rows = [row for row in rows if row.bucket_start >= window_start.timestamp()]  # der Vorlauf gehört nicht zum Fenster
    grouped: dict[float, list[rollup.FineRow]] = {}
    for row in rows:
        if (row.on_seconds is None) if is_switch else (row.value is None):
            continue
        grouped.setdefault(key_fn(row.bucket_start).timestamp(), []).append(row)
    points: list[DailyPoint] = []
    for day_start in sorted(grouped):
        day_rows = grouped[day_start]
        hours = len(day_rows)
        if is_switch:
            points.append(DailyPoint(
                day_start=day_start, value=sum(row.on_seconds for row in day_rows),
                hours=hours, covered=hours >= DAILY_MIN_HOURS, count=rollup.sum_counts(day_rows),
            ))
            continue
        measured = rollup.rows_for_extremes(day_rows)
        minima = [row.min_value for row in measured if row.min_value is not None]
        maxima = [row.max_value for row in measured if row.max_value is not None]
        points.append(DailyPoint(
            day_start=day_start, value=sum(row.value for row in day_rows) / hours,
            min_value=min(minima) if minima else None, max_value=max(maxima) if maxima else None,
            hours=hours, covered=hours >= DAILY_MIN_HOURS,
        ))
    return points


#: Fertige Kalenderjahre je (Datenverzeichnis, Entität, Jahr, Zeitzone) -> (Fingerabdruck der
#: Rollup-Segmente, Tagesreihe). Nur im Speicher: nach einem Neustart zahlt der erste Aufruf einmal.
_DAILY_YEAR_CACHE: "OrderedDict[tuple, tuple[tuple, list[DailyPoint]]]" = OrderedDict()
_DAILY_YEAR_CACHE_LOCK = threading.Lock()
_DAILY_YEAR_CACHE_MAX = 256  # je Eintrag etwa 366 Tage; 256 Einträge sind weit unter 20 MB


def _rollup_year_fingerprint(
    data_dir: Path, entity_id: str, aggregation_type: str, year: int
) -> tuple | None:
    """Name, Änderungszeit und Größe der zwölf Monatssegmente des feinen Rollups eines Jahres.

    Jede Änderung an diesen Dateien (Löschen markierter Werte, Neuberechnung, Import, Typwechsel)
    schreibt ein Segment neu und ändert damit den Fingerabdruck; der Cache braucht deshalb keine
    Haken in diesen Pfaden. None = nicht zwischenspeichern: Der Dezember muss als Segment vorliegen,
    sonst könnte er noch im Hot Buffer stehen (Rotation steht aus), und ein einzelnes
    Legacy-Rollup ohne Segmente hat keinen Jahresausschnitt, den man prüfen könnte."""
    directory = rollup.rollup_path(data_dir, entity_id, FINE_LEVEL[aggregation_type])
    if not directory.is_dir():
        return None
    # Der Dezember des Vorjahres steht mit drin: Die Fortschreibung am 1. Januar liest den Wert vom Vorabend.
    names = [rollup.segment_name(year - 1, 12)] + [rollup.segment_name(year, month) for month in range(1, 13)] + ["legacy.parquet"]
    parts = []
    for name in names:
        try:
            info = (directory / name).stat()
        except FileNotFoundError:
            continue
        parts.append((name, info.st_mtime_ns, info.st_size))
    if not any(name == rollup.segment_name(year, 12) for name, _mtime, _size in parts):
        return None
    return tuple(parts)


def query_daily_series(
    data_dir: Path,
    index: Index,
    entity_id: str,
    window_start: datetime,
    window_end: datetime,
    tz: ZoneInfo,
    now_local: datetime,
    read_cache: QueryReadCache | None = None,
) -> list[DailyPoint]:
    """Tageswerte einer Entität über ein beliebig langes Fenster (Wetterdashboard, ROADMAP 1.43).

    Messwerte kommen aus den Stundenzeilen und werden je lokalem Kalendertag verdichtet: Ø ist das
    ungewichtete Mittel der Stunden-Ø, Min/Max sind die echten Rohwert-Extreme. Zähler kommen
    direkt aus ``tag.parquet`` (plus laufender Monat), Schalter liefern die Einschaltdauer je Tag.
    Tage ohne jede Zeile fehlen in der Antwort; Tage mit zu wenigen Stunden sind ``covered=False``
    und gehören nicht in Kenntage oder Rekorde. Zustands-Entitäten haben keine Tagesreihe (leer).
    Der laufende Tag ist enthalten, aber meist unvollständig: der Aufrufer entscheidet.

    Das Fenster wird je Kalenderjahr gerechnet. Ein vollständig enthaltenes, abgeschlossenes Jahr
    wird im Speicher gehalten, solange der Fingerabdruck seiner Rollup-Segmente gleich bleibt
    (_rollup_year_fingerprint()); alles andere wird jedes Mal frisch gelesen.
    """
    entity = index.get_entity(entity_id)
    if entity is None or entity["aggregation_type"] == STATE_TYPE or window_end <= window_start:
        return []
    aggregation_type = entity["aggregation_type"]
    points: list[DailyPoint] = []
    for year in range(window_start.year, window_end.year + 1):
        year_start = datetime(year, 1, 1, tzinfo=tz)
        year_end = datetime(year + 1, 1, 1, tzinfo=tz)
        segment_start, segment_end = max(window_start, year_start), min(window_end, year_end)
        if segment_end <= segment_start:
            continue
        fingerprint = None
        if segment_start == year_start and segment_end == year_end and year < now_local.year:
            fingerprint = _rollup_year_fingerprint(data_dir, entity_id, aggregation_type, year)
            if fingerprint is not None and aggregation_type == "standard":
                # Monate ohne Meldung haben kein Segment; ihr gehaltener Wert hängt an den gemeldeten Ausfällen.
                fingerprint += (
                    entity["outages_since"],
                    *index.list_value_outages(entity_id, segment_start.timestamp(), segment_end.timestamp()),
                )
        if fingerprint is None:
            points.extend(_daily_points(
                data_dir, index, entity_id, aggregation_type, segment_start, segment_end, tz, now_local, read_cache,
            ))
            continue
        key = (str(data_dir), entity_id, year, str(tz))
        with _DAILY_YEAR_CACHE_LOCK:
            cached = _DAILY_YEAR_CACHE.get(key)
            if cached is not None and cached[0] == fingerprint:
                _DAILY_YEAR_CACHE.move_to_end(key)
                points.extend(cached[1])
                continue
        year_points = _daily_points(
            data_dir, index, entity_id, aggregation_type, segment_start, segment_end, tz, now_local, read_cache,
        )
        with _DAILY_YEAR_CACHE_LOCK:
            _DAILY_YEAR_CACHE[key] = (fingerprint, year_points)
            _DAILY_YEAR_CACHE.move_to_end(key)
            while len(_DAILY_YEAR_CACHE) > _DAILY_YEAR_CACHE_MAX:
                _DAILY_YEAR_CACHE.popitem(last=False)
        points.extend(year_points)
    return points


# --- Feste Gruppierung (bucket) ---------------------------------------------------------------------------------------
#
# Charts mit Bereichen gruppieren in festen Abschnitten (limits.BUCKET_SECONDS), und die Summe darf nicht davon abhängen,
# welche Stufe gewählt ist. Deshalb rechnet dieser Weg jeden Monat für sich: ganze Stunden und Tage kommen aus dem Rollup,
# wenn er dasselbe ergibt wie die Rohwerte (_rollup_matches_raw), alles andere aus den Rohwerten, auch der Anfang und das
# Ende eines Fensters, die einen Abschnitt anschneiden.


def _bucket_functions(tz: ZoneInfo, bucket_seconds: int) -> tuple[Callable, Callable]:
    """(Beginn des Abschnitts eines Zeitpunkts, Beginn des nächsten). Tag und Stunde folgen dem Kalender in ``tz``."""
    level = {86400: "tag", 3600: "stunde"}.get(bucket_seconds)
    if level is not None:
        return rollup.named_bucket_key(tz, level), rollup.named_bucket_next(tz, level)
    return rollup.seconds_bucket_key(tz, bucket_seconds), rollup.seconds_bucket_next(bucket_seconds)


def bucket_window(start_ts: float, end_ts: float, bucket_seconds: int, tz: ZoneInfo) -> tuple[float, float]:
    """[start_ts, end_ts) nach außen auf Abschnittsgrenzen erweitert: Jeder gezeigte Abschnitt ist ganz."""
    key_fn, next_fn = _bucket_functions(tz, bucket_seconds)
    end = key_fn(end_ts)
    return key_fn(start_ts).timestamp(), (end if end.timestamp() >= end_ts else next_fn(end)).timestamp()


def _rollup_matches_raw(data_dir: Path, index: Index, entity, start: datetime, following: datetime, tz: ZoneInfo) -> bool:
    """Ergibt das Rollup dieses abgeschlossenen Monats dasselbe wie die Rohwerte? Nicht mit einer liegen gebliebenen
    Hot-Datei (verspätete Werte), nicht mit Löschmarken und nicht nach einer alten Zählerregel (wie energy_series.py)."""
    entity_id = entity["entity_id"]
    return (
        (entity_dir(data_dir, "archive", entity_id) / f"{start:%Y-%m}.parquet").exists()
        and not hot_path(data_dir, entity_id, start.timestamp(), tz).exists()
        and not index.get_deleted_counts(entity_id, start.timestamp(), following.timestamp())
        and counter_rule_mod.rollup_is_current(data_dir, entity)
    )


def _counter_sections(
    data_dir: Path, index: Index, entity_id: str, start: datetime, end: datetime, tz: ZoneInfo, now_local: datetime,
    key_fn: Callable, read_cache: QueryReadCache, budget: RowBudget,
) -> list[rollup.FineRow]:
    """Zuwachs je Abschnitt in [start, end) innerhalb eines Monats, aus den Rohwerten.

    Archivmonate ohne Löschmarken rechnet Arrow spaltenweise und zählen deshalb nicht zum Zeilenbudget: Ein Jahr eines
    dichten Zählers in Stunden (ohne Stunden-Rollup) hat Millionen Zeilen."""
    start_ts, end_ts = start.timestamp(), end.timestamp()
    archive = entity_dir(data_dir, "archive", entity_id) / f"{start:%Y-%m}.parquet"
    current = (start.year, start.month) == (now_local.year, now_local.month)
    if not current and archive.exists() and not index.get_deleted_counts(entity_id, start_ts, end_ts):
        table = pq.read_table(archive, columns=["ts", "value"], filters=[("ts", ">=", start_ts), ("ts", "<", end_ts)])
        table = table.filter(pc.is_valid(table.column("value"))).sort_by([("ts", "ascending"), ("value", "ascending")])
        ts, values = table.column("ts").combine_chunks(), table.column("value").combine_chunks()
    else:
        rows = list(budget.count(cleanup.iter_raw_rows(
            data_dir, index, entity_id, start_ts, end_ts, tz, now=now_local,
            max_rows=min(MAX_RAW_SCAN_ROWS, max(0, budget.left)),
            hot_rows_loader=read_cache.read_hot_rows, hot_window_loader=read_cache.hot_window,
        )))
        ts, values = pa.array([row[0] for row in rows], pa.float64()), pa.array([row[1] for row in rows], pa.float64())
    if len(ts) == 0:
        return []
    before_ts, before = _boundary_point(data_dir, entity_id, start_ts, tz, read_cache, index=index) or (None, None)
    context = _counter_context(index, entity_id, "counter", before_ts)
    deltas = counter_rule_mod.counter_deltas(
        values, before, context["counter_rule"], ts=ts, previous_ts=before_ts, offsets=context["counter_offsets"],
    )
    # Erst feste Schritte (alle Abschnitte beginnen auf einer UTC-Minute), dann der Kalender: So läuft die teure
    # Zeitzonenrechnung einmal je Schritt statt einmal je Wert.
    step = 60.0
    slots = pc.multiply(pc.floor(pc.divide(ts, step)), step)
    grouped = pa.table({"slot": slots, "delta": deltas}).group_by("slot").aggregate([("delta", "sum")])
    sums: dict[float, float] = {}
    for slot, total in zip(grouped.column("slot").to_pylist(), grouped.column("delta_sum").to_pylist(), strict=True):
        key = key_fn(slot).timestamp()
        sums[key] = sums.get(key, 0.0) + total
    return [rollup.FineRow(bucket_start=key, value=total) for key, total in sorted(sums.items())]


def _raw_sections(
    data_dir: Path, index: Index, entity_id: str, aggregation_type: str, start: datetime, end: datetime, tz: ZoneInfo,
    now_local: datetime, key_fn: Callable, next_fn: Callable, read_cache: QueryReadCache, budget: RowBudget,
) -> list[rollup.FineRow]:
    """Abschnitte von [start, end) innerhalb eines Monats aus den Rohwerten."""
    start_ts, end_ts = start.timestamp(), end.timestamp()
    if start_ts >= end_ts:  # über die absolute Zeit, siehe _bucket_rows()
        return []
    if aggregation_type == "counter":
        return _counter_sections(data_dir, index, entity_id, start, end, tz, now_local, key_fn, read_cache, budget)
    if aggregation_type == "standard":
        rows = _raw_standard_rows(data_dir, index, entity_id, start_ts, end_ts, tz, now_local, read_cache, budget)
        return _standard_duration_rows(
            data_dir, index, entity_id, rows, key_fn, next_fn, start_ts, end_ts, tz, now_local, read_cache,
        )
    rows = list(budget.count(cleanup.iter_raw_rows(
        data_dir, index, entity_id, start_ts, end_ts, tz, now=now_local,
        max_rows=min(MAX_RAW_SCAN_ROWS, max(0, budget.left)),
        hot_rows_loader=read_cache.read_hot_rows, hot_window_loader=read_cache.hot_window,
    )))
    fine, _ = rollup.compute_fine_rollup_with_key(
        rows, aggregation_type, key_fn, _boundary_value(data_dir, entity_id, start_ts, tz, read_cache, index), end_ts,
        bucket_next_fn=next_fn, window_start_ts=start_ts,
    )
    return fine


def _bucket_rows(
    data_dir: Path, index: Index, entity, bucket_seconds: int, start: datetime, end: datetime, tz: ZoneInfo,
    now_local: datetime, read_cache: QueryReadCache, budget: RowBudget,
) -> list[rollup.FineRow]:
    """Abschnitte von ``bucket_seconds`` für genau [start, end). Schneidet ein Rand einen Abschnitt an, zählt nur der Teil
    im Fenster; die Summe ist dadurch bei jeder Stufe dieselbe."""
    entity_id, aggregation_type = entity["entity_id"], entity["aggregation_type"]
    # Stufe, in der gerechnet wird: Tage eines Messwerts oder Schalters entstehen aus Stunden, wie im Rollup.
    level = {86400: FINE_LEVEL[aggregation_type], 3600: "stunde"}.get(bucket_seconds)
    key_fn, next_fn = _bucket_functions(tz, bucket_seconds if level is None else {"tag": 86400, "stunde": 3600}[level])
    month_key, month_next = rollup.named_bucket_key(tz, "monat"), rollup.named_bucket_next(tz, "monat")
    current_month = month_key(now_local.timestamp())

    def raw(lo: datetime, hi: datetime) -> list[rollup.FineRow]:
        return _raw_sections(
            data_dir, index, entity_id, aggregation_type, lo, hi, tz, now_local, key_fn, next_fn, read_cache, budget,
        )

    def local(moment: datetime) -> datetime:
        return moment.astimezone(tz)

    fine: list[rollup.FineRow] = []
    month = month_key(start.timestamp())
    while month < end:
        following = month_next(month)
        # Vergleiche über die absolute Zeit: Zwei Ortszeiten derselben Zone vergleicht Python ohne die doppelte Stunde.
        lo = start if start.timestamp() > month.timestamp() else month
        hi = end if end.timestamp() < following.timestamp() else following
        rows = None
        if level is not None and month < current_month and _rollup_matches_raw(data_dir, index, entity, month, following, tz):
            first, last = key_fn(lo.timestamp()), key_fn(hi.timestamp())
            if first.timestamp() < lo.timestamp():
                first = next_fn(first)
            if first.timestamp() < last.timestamp():
                # Leer: keine Stunden-Stufe für diesen Monat (Zähler ohne Rolle im Energiedashboard, Neuaufbau offen).
                rows = _read_rollup_rows(
                    data_dir, entity_id, level, first.timestamp(), last.timestamp(), read_cache,
                ) or None
            if rows is not None:
                rows = raw(lo, local(first)) + rows + raw(local(last), hi)
        fine += raw(lo, hi) if rows is None else rows
        month = following
    if bucket_seconds == 86400 and level != "tag":
        return _aggregate_rollup_rows(fine, aggregation_type, "tag", tz)
    return sorted(fine, key=lambda row: row.bucket_start)


def bucket_limit_result(
    index: Index, entity_id: str, range_key: str, bucket_seconds: int, tz: ZoneInfo, now: datetime, offset: int = 0,
    continuous: bool = False, anchor: datetime | None = None, window: tuple[float, float] | None = None,
) -> dict:
    """Leeres Ergebnis (mit Fenster) einer Entität, die es nicht gibt oder deren Rohwerte nicht in die Abfrage passen."""
    result = _missing_entity_result(entity_id, range_key, tz, now, offset, continuous, anchor=anchor)
    if window is not None:
        start_ts, end_ts = bucket_window(*window, bucket_seconds, tz)
        result.update(
            window_start=start_ts, window_end=max(start_ts, min(end_ts, now.timestamp())), period_end=end_ts,
            is_current=end_ts > now.timestamp(),
        )
    entity = index.get_entity(entity_id)
    if entity is not None:
        result.update(
            aggregation_type=entity["aggregation_type"], chart_type=_resolved_chart_type(entity["aggregation_type"], None),
        )
    return result


def query_bucket_series(
    data_dir: Path,
    index: Index,
    entity_id: str,
    range_key: str,
    bucket_seconds: int,
    tz: ZoneInfo,
    now: datetime,
    offset: int = 0,
    continuous: bool = False,
    anchor: datetime | None = None,
    window: tuple[float, float] | None = None,
    chart_type: str | None = None,
    budget: RowBudget | None = None,
) -> dict:
    """Wie query_series(), aber in festen Abschnitten (``limits.BUCKET_SECONDS``) statt der des Zeitraums.

    ``window``: freies Fenster [Beginn, Ende) statt Zeitraum und Versatz (Zoom). Es wird auf ganze Abschnitte erweitert
    und bei „jetzt“ gekappt. Ein Abschnitt, der über das Fenster hinausreicht (der laufende, oder der erste eines
    rollierenden Zeitraums), trägt ``partial``: Sein Wert zählt nur den Teil im Fenster.

    Zustände haben keine Abschnitte, sie kommen als einzelne Wechsel wie immer."""
    entity = index.get_entity(entity_id)
    if entity is None:
        return bucket_limit_result(index, entity_id, range_key, bucket_seconds, tz, now, offset, continuous, anchor, window)
    aggregation_type = entity["aggregation_type"]
    if aggregation_type == STATE_TYPE:
        if window is not None:
            return query_raw_window(data_dir, index, entity_id, *window, tz, now, budget=budget)
        return query_series(data_dir, index, entity_id, range_key, tz, now, offset, continuous, anchor=anchor)
    result = bucket_limit_result(
        index, entity_id, range_key, bucket_seconds, tz, now, offset, continuous, anchor, window,
    )
    start_ts, end_ts = result["window_start"], result["window_end"]
    result["chart_type"] = resolved = _resolved_chart_type(aggregation_type, chart_type)
    # Der gemeinsame Zwischenspeicher der Monatsdatei: Jeder Zoomschritt fragt neu.
    read_cache = QueryReadCache(hot_cache.SHARED)
    fine = _bucket_rows(
        data_dir, index, entity, bucket_seconds, datetime.fromtimestamp(start_ts, tz), datetime.fromtimestamp(end_ts, tz),
        tz, now.astimezone(tz), read_cache, budget or RowBudget(MAX_RAW_SCAN_ROWS),
    ) if start_ts < end_ts else []
    points = _points_of(fine, aggregation_type)
    next_fn = _bucket_functions(tz, bucket_seconds)[1]
    # Nur der erste und der letzte Abschnitt können über das Fenster hinausreichen.
    for point in {id(p): p for p in (*points[:1], *points[-1:])}.values():
        if point["ts"] < start_ts or next_fn(datetime.fromtimestamp(point["ts"], tz)).timestamp() > end_ts:
            point["partial"] = True
    if resolved == "line" and aggregation_type == "standard":
        points = _held_from_start(points, _boundary_value(data_dir, entity_id, start_ts, tz, read_cache, index), start_ts)
    result["points"] = points
    return result


def _month_live_row(
    data_dir: Path,
    index: Index,
    entity_id: str,
    aggregation_type: str,
    month_start: datetime,
    window_end: datetime,
    now_local: datetime,
    tz: ZoneInfo,
    read_cache: QueryReadCache | None = None,
) -> rollup.FineRow | None:
    if aggregation_type == "standard":
        hours = _live_standard_hours(data_dir, index, entity_id, month_start, window_end, tz, now_local, read_cache)
        bucket = rollup.named_bucket_key(tz, "monat")(month_start.timestamp()).timestamp()
        return rollup.merge_standard_rows(hours, bucket) if hours else None
    rows = _read_hot_rows_filtered(
        data_dir, entity_id, index, now_local.timestamp(), month_start.timestamp(), window_end.timestamp(), tz,
        read_cache,
    )
    # Ein Schalter, der seit dem Vormonat durchgehend „an“ ist, hat keine Zeile im Monat und trotzdem Dauer.
    if not rows and aggregation_type != "switch":
        return None
    boundary_ts, boundary = (
        (_boundary_point(data_dir, entity_id, month_start.timestamp(), tz, read_cache, index=index) or (None, None))
        if aggregation_type in ("counter", "switch")
        else (None, None)
    )
    if not rows and (boundary is None or boundary < 0.5):
        return None
    key_fn = rollup.named_bucket_key(tz, "monat")
    next_fn = rollup.named_bucket_next(tz, "monat")
    fine, _ = rollup.compute_fine_rollup_with_key(
        rows, aggregation_type, key_fn, boundary, window_end.timestamp(), bucket_next_fn=next_fn,
        window_start_ts=month_start.timestamp(), **_counter_context(index, entity_id, aggregation_type, boundary_ts),
    )
    return fine[0] if fine else None


#: Gewicht einer Monatszeile ohne abgedeckte Zeit neben solchen mit: ein durchschnittlicher Monat.
_MONTH_SECONDS = 365.25 / 12 * 86400.0


def _query_year_level(
    data_dir: Path,
    index: Index,
    entity_id: str,
    aggregation_type: str,
    range_key: str,
    chart_type: str,
    window_start: datetime,
    window_end: datetime,
    tz: ZoneInfo,
    now_local: datetime,
    read_cache: QueryReadCache | None = None,
) -> list[rollup.FineRow]:
    """Für quarter (nur Tabellen) wie year, nur mit kürzerem Fenster.

    Für year: immer Monatswerte aus monat.parquet + der laufende Monat live
    aus dem Hot Buffer — jahr.parquet wird hier NIE konsultiert, auch nicht für
    Monate aus einem vorherigen Kalenderjahr. Grund: "Rollierend" liefert ein
    rollierendes Fenster, das über eine Jahresgrenze hinausreichen kann (z. B.
    Aug 2025–Aug 2026) — jahr.parquet kennt aber nur GANZE Kalenderjahre und
    kann so ein angeschnittenes Vorjahr nicht liefern, die betroffenen Monate
    wären sonst spurlos verschwunden.

    Für decade-Balken sowie decade-Zähler ein Wert pro Kalenderjahr: ein Jahr, das VOLLSTÄNDIG
    im Fenster liegt, kommt aus jahr.parquet (schneller Pfad für abgeschlossene
    Jahre). Ein nur teilweise abgedecktes Jahr — das laufende Jahr am aktuellen
    Ende des Fensters, oder bei "Rollierend" auch ein angeschnittenes Jahr am
    Fenster-Anfang — wird stattdessen aus den vorhandenen Monats-Rollups (+ live
    laufender Monat) zu einem einzigen Jahres-Balken aufsummiert, statt als
    mehrere schmale Monats-Balken neben den jahresbreiten Balken zu stehen (sah
    vorher "unsauber" aus). Standard/Schalter werden für Balken beim Lesen aus
    ihren Monatswerten auf Jahre verdichtet; Linien behalten ihre bisherige
    Monats-Granularität."""
    current_month_start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    completed_month_end = min(window_end, current_month_start)

    live_row = None
    if current_month_start < window_end:
        live_row = _month_live_row(
            data_dir,
            index,
            entity_id,
            aggregation_type,
            max(window_start, current_month_start),
            window_end,
            now_local,
            tz,
            read_cache,
        )

    resolution = (
        BAR_RESOLUTION[range_key]
        if chart_type == "bar"
        else ("jahr" if range_key == "decade" and aggregation_type == "counter" else "monat")
    )
    if resolution == "monat":
        completed = _month_rows_until(
            data_dir, index, entity_id, aggregation_type, window_start, completed_month_end,
            tz, now_local, read_cache,
        )
        if live_row is not None:
            completed.append(live_row)
        return sorted(completed, key=lambda r: r.bucket_start)

    completed: list[rollup.FineRow] = []
    year = window_start.year
    while True:
        year_start = window_start.replace(year=year, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        if year_start >= window_end:
            break
        year_end = year_start.replace(year=year + 1)
        clip_start = max(window_start, year_start)
        clip_end = min(window_end, year_end)

        row = None
        if aggregation_type == "counter" and clip_start == year_start and clip_end == year_end:
            jahr_rows = _read_rollup_rows(
                data_dir, entity_id, "jahr", year_start.timestamp(), year_end.timestamp(), read_cache
            )
            if jahr_rows:
                row = jahr_rows[0]

        if row is None:
            monat_rows = _month_rows_until(
                data_dir, index, entity_id, aggregation_type, clip_start,
                min(clip_end, completed_month_end), tz, now_local, read_cache,
            )
            year_rows = list(monat_rows)
            if live_row is not None and clip_start.timestamp() <= live_row.bucket_start < clip_end.timestamp():
                year_rows.append(live_row)
            if year_rows:
                if aggregation_type == "counter":
                    row = rollup.FineRow(
                        bucket_start=year_start.timestamp(),
                        value=sum(r.value or 0.0 for r in year_rows),
                    )
                elif aggregation_type == "switch":
                    row = rollup.FineRow(
                        bucket_start=year_start.timestamp(),
                        on_seconds=sum(r.on_seconds or 0.0 for r in year_rows),
                        on_count=rollup.sum_counts(year_rows),
                    )
                else:
                    # Ältere Monatszeilen kennen ihre abgedeckte Zeit nicht und zählen als ganzer Monat.
                    row = rollup.merge_standard_rows(year_rows, year_start.timestamp(), full_seconds=_MONTH_SECONDS)

        if row is not None:
            completed.append(row)
        year += 1

    return sorted(completed, key=lambda r: r.bucket_start)


def _missing_entity_result(
    entity_id: str,
    range_key: str,
    tz: ZoneInfo,
    now: datetime,
    offset: int,
    continuous: bool,
    year_over_year: bool = False,
    cap_to: timedelta | None = None,
    anchor: datetime | None = None,
) -> dict:
    """Antwort für eine Entität, die es nicht (mehr) gibt — z. B. weil sie gelöscht wurde, das
    gespeicherte Diagramm sie aber noch nennt. Gleiche Form wie eine normale Antwort (inkl.
    Zeitfenster), nur ohne Punkte: Aufrufer lesen ``window_start`` & Co. unbedingt, ein
    verkürztes Ergebnis endete dort als KeyError (HTTP 500) und das Diagramm hing auf „Lädt …"."""
    window_start, window_end, period_end = _window(range_key, (anchor or now).astimezone(tz), offset, continuous, elapsed=cap_to)
    if year_over_year:
        window_start, window_end, period_end = _previous_year_window(range_key, window_start, window_end, period_end)
    return {
        "entity_id": entity_id,
        "aggregation_type": None,
        "chart_type": "line",
        "points": [],
        "window_start": window_start.timestamp(),
        "window_end": window_end.timestamp(),
        "period_end": period_end.timestamp(),
        "is_current": offset == 0,
        "elapsed_seconds": None,
    }


def _points_of(fine: list[rollup.FineRow], aggregation_type: str, with_coverage: bool = False) -> list[dict]:
    """Rollup-Zeilen als Punkte der Antwort."""
    points = [
        {
            "ts": row.bucket_start,
            "value": row.value if aggregation_type != "switch" else row.on_seconds,
            "min": row.min_value,
            "max": row.max_value,
        }
        for row in fine
    ]
    if aggregation_type == "standard" and with_coverage:
        # Abgedeckte Zeit je Bucket: das Gewicht für den Durchschnitt einer Tabellenzelle.
        for point, row in zip(points, fine, strict=True):
            if row.covered_seconds is not None:
                point["covered"] = row.covered_seconds
    if aggregation_type == "standard":
        # Nur gehalten, nichts gemeldet: zählt für das Mittel, aber nicht für Min/Max (points_for_extremes).
        for point, row in zip(points, fine, strict=True):
            if row.reports == 0:
                point["held"] = True
    if aggregation_type == "switch":
        # Einschaltvorgänge je Bucket; None heißt "nicht erfasst" (Rollup aus der Zeit vor der Zählung), nicht 0.
        for point, row in zip(points, fine, strict=True):
            point["count"] = row.on_count
    return points


def _held_from_start(points: list[dict], boundary_value: float | None, start_ts: float) -> list[dict]:
    """Punkte einer Linie, vorn mit dem gehaltenen Wert ab ``start_ts``, wenn der erste Punkt später liegt."""
    if boundary_value is None or (points and points[0]["ts"] <= start_ts):
        return points
    held = {"ts": start_ts, "value": boundary_value, "min": boundary_value, "max": boundary_value, "held": True}
    return [held, *points]


def query_series(
    data_dir: Path,
    index: Index,
    entity_id: str,
    range_key: str,
    tz: ZoneInfo,
    now: datetime,
    offset: int = 0,
    continuous: bool = False,
    year_over_year: bool = False,
    chart_type: str | None = None,
    read_cache: QueryReadCache | None = None,
    same_elapsed: bool = False,
    cap_to: timedelta | None = None,
    full_period: bool = False,
    anchor: datetime | None = None,
    with_coverage: bool = False,
) -> dict:
    """anchor: Bezugszeitpunkt des Fensters, wenn er nicht "jetzt" ist (rollierendes Fenster mit Stichtag, siehe
    chart_period.stichtag_window()). ``now`` bleibt immer die tatsächliche Uhrzeit: aus ihr folgt, welcher Monat noch im
    Hot Buffer liegt. Ein vergangenes ``now`` suchte die Werte eines längst archivierten Monats dort und fand nichts.

    full_period: nur mit year_over_year — das Vorjahresfenster läuft bis zum Ende
    der Vorjahresperiode statt nur bis zum Abstand, den die laufende Periode gerade
    hat. Für die Vergleichsreihe im Chart (zeigt den ganzen Vergleichszeitraum); der
    faire Vergleichswert der Tabellen bleibt beim gekappten Fenster.

    cap_to: deckelt eine bereits vergangene Periode (offset<0) auf diesen
    Abstand vom Periodenanfang — nur für den fairen "Gleicher Zeitpunkt"-
    Vergleichswert (siehe unten), nicht für die Anzeige der Periode selbst."""
    if range_key not in RANGE_KEYS:
        raise ValueError(tr("Unbekannter Zeitraum: {range_key}", range_key=range_key))

    entity = index.get_entity(entity_id)
    if entity is None:
        return _missing_entity_result(
            entity_id, range_key, tz, now, offset, continuous, year_over_year, cap_to, anchor=anchor,
        )

    aggregation_type = entity["aggregation_type"]
    if aggregation_type == STATE_TYPE:
        # Ein Mittelwert oder eine Summe über Zustandsindizes ergäbe keinen
        # Sinn. Bis zur Woche zeichnet die Oberfläche die einzelnen Wechsel als
        # Zeitstrahl, ab dem Monat die Dauer je Zustand als Anteile
        # (ROADMAP 1.29: ein Jahr Zeitstrahl wären zehntausende Rechtecke).
        if range_key in STATE_TIMELINE_RANGES:
            return query_raw_series(data_dir, index, entity_id, range_key, tz, now, offset, continuous, anchor)
        return query_state_shares(
            data_dir, index, entity_id, range_key, tz, now, offset, continuous, read_cache, anchor
        )
    resolved_chart_type = _resolved_chart_type(aggregation_type, chart_type)
    now_local = now.astimezone(tz)
    # "Gleicher Zeitpunkt"-Vergleich (Vergleichstabelle): wie viel von der
    # laufenden aktuellen Periode bereits vergangen ist — z. B. "Tag" steht
    # gerade bei 14:32 Uhr. Kappt NICHT mehr das Fenster/die Punkte einer
    # vergangenen Periode (offset<0): "Vortag" zeigt immer den vollständigen
    # Zeitraum, der Wert selbst darf nicht stillschweigend verkürzt werden.
    # elapsed_seconds fließt stattdessen nur noch in die Antwort ein, für
    # einen separat berechneten, fairen Vergleichswert (siehe
    # _table_aggregates()/"comparison" in api_routes.py) — "Tag bisher"
    # gegen "Vortag bis zur selben Uhrzeit" statt gegen den ganzen Vortag.
    # Nur für offset<0 ohne year_over_year: eine year_over_year-Spalte
    # bekommt einen fairen Vergleich bereits automatisch, da sie dieselbe
    # (für offset=0 schon gedeckelte) Fensterberechnung nur um ein Jahr
    # zurückschiebt.
    elapsed = None
    if same_elapsed and offset < 0 and not year_over_year:
        current_start, _current_end, _current_natural = _window(range_key, now_local, 0, continuous)
        elapsed = now_local - current_start
    window_start, window_end, period_end = _window(range_key, (anchor or now).astimezone(tz), offset, continuous, elapsed=cap_to)
    if year_over_year:
        # Vorjahresvergleich verschiebt nur das Fenster um ein Jahr zurück, NICHT
        # now_local — der Rollup/Live-Split (Datei-Modulgrenze in diesem Modul,
        # siehe Kopf-Kommentar) bleibt so unverändert an der tatsächlichen
        # aktuellen Periode orientiert, das verschobene Fenster liegt für offset<=0
        # immer schon vollständig in der Vergangenheit.
        window_start, window_end, period_end = _previous_year_window(range_key, window_start, window_end, period_end)
        if full_period:
            window_end = period_end

    if range_key in ("hour", "day"):
        fine = _query_live_fine(
            data_dir, index, entity_id, aggregation_type, range_key, resolved_chart_type,
            window_start, window_end, tz, now_local, read_cache
        )
    elif range_key in ("week", "month"):
        fine = _query_completed_plus_live_fine(
            data_dir, index, entity_id, aggregation_type, resolved_chart_type,
            window_start, window_end, tz, now_local, read_cache
        )
    else:
        fine = _query_year_level(
            data_dir, index, entity_id, aggregation_type, range_key, resolved_chart_type,
            window_start, window_end, tz, now_local, read_cache
        )
        if resolved_chart_type == "line" and aggregation_type == "standard":
            # Der angeschnittene erste Monat trägt den Monatsanfang. Ein Balken darf davor beginnen (die Achse
            # rückt mit), die Linie eines Messwerts beginnt am Fensteranfang. Summen (Zähler, Schalter) bleiben am
            # Monatsanfang: Der kleine Teilwert ergäbe am Rand einen fast senkrechten Anstieg.
            fine = [
                replace(row, bucket_start=max(row.bucket_start, window_start.timestamp())) for row in fine
            ]

    points = _points_of(fine, aggregation_type, with_coverage)

    # Standard-Linien stellen einen Zustand dar: der letzte bekannte Rohwert
    # gilt bis zum naechsten Messpunkt. Ein Randpunkt am Fensteranfang verhindert
    # daher eine kuenstliche Luecke bis zum ersten Wert innerhalb des Fensters.
    if resolved_chart_type == "line" and aggregation_type == "standard":
        boundary_value = _boundary_value(
            data_dir, entity_id, window_start.timestamp(), tz, read_cache, index=index
        )
        points = _held_from_start(points, boundary_value, window_start.timestamp())

    result = {
        "entity_id": entity_id,
        "aggregation_type": aggregation_type,
        "chart_type": resolved_chart_type,
        "points": points,
        "window_start": window_start.timestamp(),
        "window_end": window_end.timestamp(),
        "period_end": period_end.timestamp(),
        "is_current": offset == 0,
        "elapsed_seconds": elapsed.total_seconds() if elapsed is not None else None,
    }
    if elapsed is not None:
        # Fairer Vergleichswert: dieselbe Periode, aber WIRKLICH nur bis zum
        # selben Abstand vom Periodenanfang abgefragt. Früher wurden hier die
        # fertigen Buckets nach bucket_start gekappt — ein angeschnittener
        # Bucket (der 6. Oktober um 17:51 Uhr, der Oktober eines Jahresvergleichs)
        # zählte dann komplett mit.
        result["comparison_points"] = query_series(
            data_dir, index, entity_id, range_key, tz, now, offset=offset, continuous=continuous,
            chart_type=chart_type, read_cache=read_cache, cap_to=elapsed, with_coverage=with_coverage,
        )["points"]
    return result


def query_compare_cut(
    data_dir: Path,
    index: Index,
    entity_id: str,
    range_key: str,
    tz: ZoneInfo,
    now: datetime,
    *,
    offset: int,
    continuous: bool,
    year_over_year: bool,
    chart_type: str | None = None,
    read_cache: QueryReadCache | None = None,
) -> dict | None:
    """Die Vergleichsperiode einer LAUFENDEN Periode, nur bis zum selben Abstand vom
    Periodenanfang — für die Summe „bis zum gleichen Tag“ in der Chart-Legende.

    Die Vergleichsreihe des Charts zeigt bewusst die ganze Vorperiode (bzw. beim Vorjahr
    ein Fenster, dessen letzter Bucket meist angeschnitten ist), und deren Summe steht
    neben der des laufenden, unvollständigen Zeitraums. Diese Abfrage liefert die faire
    Gegenzahl: dieselbe Kappung wie der Vergleichswert der Tabelle (comparison_points),
    der letzte Bucket also aus den Rohwerten bis zum Schnittpunkt.

    None, wenn es nichts zu kappen gibt: der Zeitraum ist schon abgeschlossen (offset<0)
    oder rollierend (continuous, immer volle Länge)."""
    if offset != 0 or continuous:
        return None
    now_local = now.astimezone(tz)
    current_start, _current_end, _current_natural = _window(range_key, now_local, 0, continuous)
    result = query_series(
        data_dir, index, entity_id, range_key, tz, now,
        offset=0 if year_over_year else -1, continuous=continuous, year_over_year=year_over_year,
        chart_type=chart_type, read_cache=read_cache, cap_to=now_local - current_start,
    )
    return {"points": result["points"], "window_end": result["window_end"]}


def query_previous_years(
    data_dir: Path,
    index: Index,
    entity_id: str,
    tz: ZoneInfo,
    now: datetime,
    *,
    offset: int,
    years: int,
    read_cache: QueryReadCache | None = None,
) -> list[dict]:
    """Die Kalenderjahre VOR dem angezeigten Jahr, jedes für sich als Zeitraum
    "Jahr" abgefragt — für den Mehrjahresvergleich im Chart-Editor ("Jahre"
    neben Laufsumme/Soll). years=0 heißt "alle", sonst die Zahl der Vorjahre.

    Neuestes Vorjahr zuerst. Jahre ohne einen einzigen Wert fehlen ganz (Lücken
    werden ausgeblendet, nicht als leere Linie gezeigt), und vor dem Jahr von
    first_ts wird gar nicht erst gesucht. Läuft das angezeigte Jahr noch
    (offset 0), bekommt jedes Vorjahr zusätzlich cut_points: dasselbe Jahr nur
    bis zum selben Abstand vom 1. Januar, wie query_compare_cut() es für das
    eine Vorjahr tut — die Gegenzahl für "bis zum gleichen Tag".

    Bewusst über query_series() statt über eine eigene Lesefunktion: so zeigen
    Mehrjahresvergleich und bestehender Vorjahresvergleich für dasselbe Jahr
    dieselben Monatswerte. monat.parquet liest der read_cache nur einmal.
    chart_type="bar" für alle Typen: Beim Zeitraum "Jahr" liest Linie wie
    Balken dieselbe Monatsstufe, nur hängt die Linie einer Standard-Entität
    einen Randpunkt am 1. Januar an (_boundary_value) — ein Jahr ganz ohne
    Messwerte sähe dadurch aus, als hätte es einen Januar, und fiele nicht
    als Lücke heraus."""
    entity = index.get_entity(entity_id)
    if entity is None or entity["first_ts"] is None or not MIN_EVENT_TS <= entity["first_ts"] <= MAX_EVENT_TS:
        return []
    now_local = now.astimezone(tz)
    shown_start, _shown_end, _shown_natural = _window("year", now_local, offset, False)
    first_year = datetime.fromtimestamp(entity["first_ts"], tz).year
    count = MAX_COMPARE_YEARS if years <= 0 else min(years, MAX_COMPARE_YEARS)
    cap_to = now_local - shown_start if min(offset, 0) == 0 else None
    out = []
    for back in range(1, count + 1):
        year = shown_start.year - back
        if year < first_year:
            break
        result = query_series(
            data_dir, index, entity_id, "year", tz, now,
            offset=offset - back, chart_type="bar", read_cache=read_cache,
        )
        if not any(p["value"] is not None for p in result["points"]):
            continue
        entry = {"year": year, "points": result["points"], "cut_points": None}
        if cap_to is not None:
            entry["cut_points"] = query_series(
                data_dir, index, entity_id, "year", tz, now,
                offset=offset - back, chart_type="bar", read_cache=read_cache, cap_to=cap_to,
            )["points"]
        out.append(entry)
    return out


# Zeiträume, in denen eine Zustands-Entität ihre einzelnen Wechsel bekommt;
# darüber Anteile je Bucket (query_state_shares).
STATE_TIMELINE_RANGES = ("hour", "day", "week")

# Bucket der Anteils-Balken je Zeitraum: ein Balken je Tag, Monat bzw. Jahr.
STATE_SHARE_LEVEL = {"hour": "stunde", "day": "stunde", "week": "tag", "month": "tag", "quarter": "tag", "year": "monat", "decade": "jahr"}


def _state_completed_rows(
    data_dir: Path, entity_id: str, start: datetime, end: datetime, tz: ZoneInfo,
    use_month_level: bool, read_cache: QueryReadCache | None,
) -> list[rollup.FineRow]:
    """Abgeschlossene Zustands-Rollups für [start, end).

    Ganze Monate kommen bei Jahr/Dekade aus monat.parquet, angeschnittene
    (rollierendes Fenster) und alle übrigen Zeiträume aus den Stunden — ein
    Jahrzehnt aus Stunden wären rund 90.000 Buckets je Zustand."""
    if end <= start:
        return []
    if not use_month_level:
        return _read_rollup_rows(data_dir, entity_id, "stunde", start.timestamp(), end.timestamp(), read_cache)
    month_key = rollup.named_bucket_key(tz, "monat")
    month_next = rollup.named_bucket_next(tz, "monat")
    first_full = month_key(start.timestamp())
    if first_full < start:
        first_full = month_next(first_full)
    last_full_end = month_key(end.timestamp())
    if last_full_end <= first_full:
        return _read_rollup_rows(data_dir, entity_id, "stunde", start.timestamp(), end.timestamp(), read_cache)
    return (
        _read_rollup_rows(data_dir, entity_id, "stunde", start.timestamp(), first_full.timestamp(), read_cache)
        + _read_rollup_rows(data_dir, entity_id, "monat", first_full.timestamp(), last_full_end.timestamp(), read_cache)
        + _read_rollup_rows(data_dir, entity_id, "stunde", last_full_end.timestamp(), end.timestamp(), read_cache)
    )


def query_state_shares(
    data_dir: Path,
    index: Index,
    entity_id: str,
    range_key: str,
    tz: ZoneInfo,
    now: datetime,
    offset: int = 0,
    continuous: bool = False,
    read_cache: QueryReadCache | None = None,
    anchor: datetime | None = None,
) -> dict:
    """Dauer je Zustand und Bucket für die Anteils-Balken einer Zustands-Entität.

    Abgeschlossene Monate aus den Rollups, der laufende Monat live aus dem Hot
    Buffer — dieselbe Aufteilung wie bei den übrigen Typen, nur mit eigener
    Verdichtung, weil ein Bucket hier eine Verteilung ist und kein Wert.

    Jeder Punkt trägt ``states`` als Liste ``[idx, sekunden, beginne]``;
    ``value`` ist die erfasste Zeit des Buckets (Summe der Sekunden). Ein
    Bucket, aus dem gar nichts vorliegt, obwohl die Entität vorher schon einen
    Zustand hatte, bekommt diesen Zustand über die volle Länge: dort gab es
    einfach keinen Wechsel, und ohne Wechsel entsteht kein Archivmonat.
    """
    if range_key not in RANGE_KEYS:
        raise ValueError(tr("Unbekannter Zeitraum: {range_key}", range_key=range_key))
    entity = index.get_entity(entity_id)
    if entity is None:
        return _missing_entity_result(
            entity_id, range_key, tz, now, offset, continuous, anchor=anchor,
        )
    now_local = now.astimezone(tz)
    window_start, window_end, period_end = _window(range_key, (anchor or now).astimezone(tz), offset, continuous)
    level = STATE_SHARE_LEVEL[range_key]
    key_fn = rollup.named_bucket_key(tz, level)
    next_fn = rollup.named_bucket_next(tz, level)
    current_month_start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    completed_end = min(window_end, current_month_start)
    rows = _state_completed_rows(
        data_dir, entity_id, window_start, completed_end, tz, range_key in ("year", "decade"), read_cache
    )
    live_start = max(window_start, current_month_start)
    if live_start < window_end:
        hot = _read_hot_rows_filtered(
            data_dir, entity_id, index, now_local.timestamp(), live_start.timestamp(), window_end.timestamp(), tz,
            read_cache,
        )
        boundary = _boundary_value(data_dir, entity_id, live_start.timestamp(), tz, read_cache, index=index)
        live, _ = rollup.compute_fine_rollup_with_key(
            hot, STATE_TYPE, key_fn, boundary, window_end.timestamp(),
            bucket_next_fn=next_fn, window_start_ts=live_start.timestamp(),
        )
        rows += live

    grouped: dict[float, list[rollup.FineRow]] = {}
    for row in rows:
        grouped.setdefault(key_fn(row.bucket_start).timestamp(), []).append(row)
    buckets = {start: rollup.merge_state_rows(group, start) for start, group in grouped.items()}

    # Lücken ohne jeden Rollup füllen (siehe Docstring) — nur im
    # abgeschlossenen Teil und erst ab dem ersten Wert der Entität. Der
    # laufende Monat hat keine: dort trägt der Randwert bis zum ersten Wechsel.
    first_ts = entity["first_ts"]
    if first_ts is not None:
        carried: float | None = None
        cursor = key_fn(max(window_start.timestamp(), first_ts))
        limit = completed_end
        while cursor < limit:
            bucket_end = next_fn(cursor)
            start_ts = cursor.timestamp()
            if start_ts in buckets:
                carried = None
            else:
                if carried is None:
                    carried = _boundary_value(data_dir, entity_id, max(start_ts, first_ts), tz, read_cache, index=index)
                if carried is not None:
                    span_start = max(start_ts, window_start.timestamp(), first_ts)
                    span_end = min(bucket_end.timestamp(), limit.timestamp())
                    if span_end > span_start:
                        buckets[start_ts] = rollup.FineRow(
                            bucket_start=start_ts, states={int(round(carried)): (span_end - span_start, 0)}
                        )
            cursor = bucket_end

    points = []
    for start_ts in sorted(buckets):
        states = buckets[start_ts].states or {}
        points.append({
            "ts": start_ts,
            "value": sum(seconds for seconds, _entries in states.values()),
            "min": None,
            "max": None,
            "states": [[idx, seconds, entries] for idx, (seconds, entries) in sorted(states.items())],
        })
    return {
        "entity_id": entity_id,
        "aggregation_type": STATE_TYPE,
        "chart_type": "shares",
        "bucket": level,
        "points": points,
        "window_start": window_start.timestamp(),
        "window_end": window_end.timestamp(),
        "period_end": period_end.timestamp(),
        "is_current": offset == 0,
        "elapsed_seconds": None,
        "states": state_legend(index, entity_id),
    }


# Zeiträume der Zustands-Heatmap. In einer Woche gäbe es je Zelle nur eine
# Beobachtung (ein Wochentag kommt einmal vor), in einem Tag gar keine Wochentage.
STATE_HEATMAP_RANGES = ("month", "year", "decade")

# Eine Stunde zählt als Beobachtung, wenn mindestens so viele Sekunden davon
# in einem verfügbaren Zustand liegen. Sonst zählte die angebrochene Stunde am
# Fensterende (oder eine fast ganz ausgefallene) wie eine volle.
HEATMAP_MIN_COVERAGE_SECONDS = 1800.0


def _state_hour_rows(
    data_dir: Path, index: Index, first_ts: float | None, entity_id: str, tz: ZoneInfo, now_local: datetime,
    window_start: datetime, window_end: datetime, read_cache: QueryReadCache | None,
) -> list[rollup.FineRow]:
    """Eine Zeile je Stunde und Zustand für [window_start, window_end).

    Abgeschlossene Monate aus stunde.parquet, der laufende live aus dem Hot
    Buffer. Ein Archivmonat entsteht nur durch einen Wechsel: Monate dazwischen
    ohne jeden bekommen den vorher geltenden Zustand für jede ihrer Stunden —
    dieselbe Regel wie bei den Anteilen, nur eben stundenweise. Innerhalb eines
    Archivmonats verteilt der Rollup einen langen Zustand schon selbst auf alle
    Stunden, dort ist nichts aufzufüllen.
    """
    key_fn = rollup.named_bucket_key(tz, "stunde")
    next_fn = rollup.named_bucket_next(tz, "stunde")
    month_key = rollup.named_bucket_key(tz, "monat")
    month_next = rollup.named_bucket_next(tz, "monat")
    current_month_start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    completed_end = min(window_end, current_month_start)

    rows: list[rollup.FineRow] = []
    if window_start < completed_end:
        rows += _read_rollup_rows(
            data_dir, entity_id, "stunde", window_start.timestamp(), completed_end.timestamp(), read_cache
        )
    live_start = max(window_start, current_month_start)
    if live_start < window_end:
        hot = _read_hot_rows_filtered(
            data_dir, entity_id, index, now_local.timestamp(), live_start.timestamp(), window_end.timestamp(), tz,
            read_cache,
        )
        boundary = _boundary_value(data_dir, entity_id, live_start.timestamp(), tz, read_cache, index=index)
        live, _ = rollup.compute_fine_rollup_with_key(
            hot, STATE_TYPE, key_fn, boundary, window_end.timestamp(),
            bucket_next_fn=next_fn, window_start_ts=live_start.timestamp(),
        )
        rows += live

    if first_ts is None:
        return rows
    covered = {month_key(row.bucket_start).timestamp() for row in rows}
    carried: float | None = None
    cursor = month_key(max(window_start.timestamp(), first_ts))
    while cursor < completed_end:
        month_end = month_next(cursor)
        if cursor.timestamp() in covered:
            carried = None
        else:
            span_start = max(cursor.timestamp(), window_start.timestamp(), first_ts)
            span_end = min(month_end.timestamp(), completed_end.timestamp())
            if carried is None:
                carried = _boundary_value(data_dir, entity_id, span_start, tz, read_cache, index=index)
            if carried is not None and span_end > span_start:
                idx = int(round(carried))
                hour = key_fn(span_start)
                while hour.timestamp() < span_end:
                    hour_end = next_fn(hour)
                    seconds = min(hour_end.timestamp(), span_end) - max(hour.timestamp(), span_start)
                    rows.append(rollup.FineRow(bucket_start=hour.timestamp(), states={idx: (seconds, 0)}))
                    hour = hour_end
        cursor = month_end
    return rows


def query_state_hours(
    data_dir: Path, index: Index, entity_id: str, window_start: datetime, window_end: datetime,
    tz: ZoneInfo, now: datetime, read_cache: QueryReadCache | None = None,
) -> dict[float, dict[int, float]]:
    """Sekunden je Zustand für jede Stunde in [window_start, window_end), als ``{Stundenbeginn: {idx: Sekunden}}``.

    Dieselben Zeilen wie unter der Zustands-Heatmap (abgeschlossene Monate aus ``stunde.parquet``, der laufende live,
    Monate ohne Wechsel mit dem vorher geltenden Zustand aufgefüllt); für Auswertungen, die Zustände nach Tagen zählen.
    Eine unbekannte Entität ergibt ein leeres Ergebnis."""
    entity = index.get_entity(entity_id)
    if entity is None:
        return {}
    rows = _state_hour_rows(
        data_dir, index, entity["first_ts"], entity_id, tz, now.astimezone(tz), window_start, window_end, read_cache
    )
    out: dict[float, dict[int, float]] = {}
    for row in rows:
        hour = out.setdefault(row.bucket_start, {})
        for idx, (seconds, _entries) in (row.states or {}).items():
            hour[idx] = hour.get(idx, 0.0) + seconds
    return out


def query_state_heatmap(
    data_dir: Path,
    index: Index,
    entity_id: str,
    range_key: str,
    tz: ZoneInfo,
    now: datetime,
    offset: int = 0,
    continuous: bool = False,
    read_cache: QueryReadCache | None = None,
    anchor: datetime | None = None,
) -> dict:
    """Zeit je Zustand nach Wochentag und Stunde (Ortszeit) für die Heatmap
    einer Zustands-Entität (ROADMAP 1.29, Phase 3).

    Kein eigener Rollup: stunde.parquet hat Sekunden je Stunde und Zustand,
    Wochentag und Stunde ergeben sich beim Abfragen. ``cells`` ist eine Liste
    ``[wochentag, stunde, beobachtungen, verfügbare_sekunden, [[idx, sekunden], …]]``
    (Montag = 0), nur für Zellen mit Daten. Der Anteil eines Zustands in einer
    Zelle ist ``sekunden / verfügbare_sekunden``: "nicht verfügbar" steht in
    der Liste, zählt aber nicht in den Nenner — ein Ausfall soll keine falsche
    Ruhe vortäuschen.

    Sommer-/Winterzeit: die doppelte Stunde im Herbst zählt doppelt in
    derselben Zelle, die fehlende im Frühjahr gar nicht; der Nenner folgt den
    tatsächlich vorhandenen Sekunden. Ein rollierendes Fenster beginnt mitten
    in einer Stunde; deren angebrochener Anfang fehlt.
    """
    if range_key not in STATE_HEATMAP_RANGES:
        raise ValueError(tr("Unbekannter Zeitraum: {range_key}", range_key=range_key))
    entity = index.get_entity(entity_id)
    if entity is None:
        return _missing_entity_result(
            entity_id, range_key, tz, now, offset, continuous, anchor=anchor,
        )
    now_local = now.astimezone(tz)
    window_start, window_end, period_end = _window(range_key, (anchor or now).astimezone(tz), offset, continuous)
    rows = _state_hour_rows(
        data_dir, index, entity["first_ts"], entity_id, tz, now_local, window_start, window_end, read_cache
    )

    by_hour: dict[float, list[rollup.FineRow]] = {}
    for row in rows:
        by_hour.setdefault(row.bucket_start, []).append(row)
    cells: dict[tuple[int, int], dict] = {}
    for start_ts, group in by_hour.items():
        local = datetime.fromtimestamp(start_ts, tz)
        cell = cells.setdefault((local.weekday(), local.hour), {"seconds": {}, "available": 0.0, "n": 0})
        available = 0.0
        for idx, (seconds, _entries) in rollup.merge_state_rows(group, start_ts).states.items():
            cell["seconds"][idx] = cell["seconds"].get(idx, 0.0) + seconds
            if idx != STATE_UNAVAILABLE_INDEX:
                available += seconds
        cell["available"] += available
        if available >= HEATMAP_MIN_COVERAGE_SECONDS:
            # Der Rollup-Bucket der Herbst-Umstellung rechnet in Wanduhrzeit
            # und fasst die beiden 2-Uhr-Stunden zu einem Bucket mit 7200 s
            # zusammen — der Anteil stimmt, die Zahl der Beobachtungen
            # folgt deshalb den Sekunden.
            cell["n"] += max(1, int(available // 3600))

    return {
        "entity_id": entity_id,
        "aggregation_type": STATE_TYPE,
        "chart_type": "heatmap",
        "bucket": "stunde",
        "cells": [
            [weekday, hour, cell["n"], round(cell["available"], 1),
             [[idx, round(seconds, 1)] for idx, seconds in sorted(cell["seconds"].items())]]
            for (weekday, hour), cell in sorted(cells.items())
        ],
        "points": [],
        "window_start": window_start.timestamp(),
        "window_end": window_end.timestamp(),
        "period_end": period_end.timestamp(),
        "is_current": offset == 0,
        "elapsed_seconds": None,
        "states": state_legend(index, entity_id),
    }


# Zeiträume, für die der Server den Zeitstrahl einer Zustands-Entität in Spalten
# vorrechnet (Pixelverdichtung, ROADMAP 1.29 Schritt 2): dort können die
# Rohwechsel über MAX_RAW_QUERY_POINTS liegen, und die Rohabfrage bricht dann ab.
STATE_COLUMNS_RANGES = ("year", "decade")
STATE_COLUMNS_MIN = 50
STATE_COLUMNS_MAX = 2000


def query_state_columns(
    data_dir: Path,
    index: Index,
    entity_id: str,
    range_key: str,
    tz: ZoneInfo,
    now: datetime,
    px: int,
    offset: int = 0,
    continuous: bool = False,
    read_cache: QueryReadCache | None = None,
    anchor: datetime | None = None,
) -> dict:
    """Spalten für den Zeitstrahl einer Zustands-Entität über ein Jahr oder eine
    Dekade: das Fenster ``[window_start, period_end)`` in ``px`` gleich breite
    Spalten geteilt, je Spalte die Sekunden und Beginne je Zustand.

    Quelle sind die Stunden-Rollups (wie bei der Heatmap), also höchstens eine
    Stunde fein: eine Stunde, die über eine Spaltengrenze reicht, wird nach
    Zeitanteilen auf beide verteilt, ihre Beginne zählen in der Spalte, in der
    sie anfängt. Schmaler als eine Stunde wird eine Spalte damit nicht genauer,
    das reicht für Jahr (eine Spalte bei 900 Bildpunkten rund 10 Stunden) und
    Dekade (rund 4 Tage).

    ``columns`` ist eine Liste ``[beginn, [[idx, sekunden, beginne], …]]``,
    nur für Spalten mit Daten; ``dt`` die Breite einer Spalte in Sekunden.
    """
    if range_key not in STATE_COLUMNS_RANGES:
        raise ValueError(tr("Unbekannter Zeitraum: {range_key}", range_key=range_key))
    entity = index.get_entity(entity_id)
    if entity is None:
        return _missing_entity_result(
            entity_id, range_key, tz, now, offset, continuous, anchor=anchor,
        )
    px = max(STATE_COLUMNS_MIN, min(STATE_COLUMNS_MAX, int(px)))
    now_local = now.astimezone(tz)
    window_start, window_end, period_end = _window(range_key, (anchor or now).astimezone(tz), offset, continuous)
    rows = _state_hour_rows(
        data_dir, index, entity["first_ts"], entity_id, tz, now_local, window_start, window_end, read_cache
    )

    next_fn = rollup.named_bucket_next(tz, "stunde")
    start_ts = window_start.timestamp()
    dt = (period_end.timestamp() - start_ts) / px
    by_hour: dict[float, list[rollup.FineRow]] = {}
    for row in rows:
        by_hour.setdefault(row.bucket_start, []).append(row)

    columns: dict[int, dict[int, list[float]]] = {}

    def add(column: int, idx: int, seconds: float, begins: int) -> None:
        cell = columns.setdefault(column, {}).setdefault(idx, [0.0, 0])
        cell[0] += seconds
        cell[1] += begins

    for hour_start, group in by_hour.items():
        hour_end = next_fn(datetime.fromtimestamp(hour_start, tz)).timestamp()
        first = min(px - 1, max(0, int((hour_start - start_ts) // dt)))
        last = min(px - 1, max(first, int((hour_end - start_ts - 1e-6) // dt)))
        span = max(hour_end - hour_start, 1.0)
        for idx, (seconds, entries) in rollup.merge_state_rows(group, hour_start).states.items():
            if first == last:
                add(first, idx, seconds, entries)
                continue
            for column in range(first, last + 1):
                overlap = min(hour_end, start_ts + (column + 1) * dt) - max(hour_start, start_ts + column * dt)
                if overlap > 0:
                    add(column, idx, seconds * overlap / span, entries if column == first else 0)

    return {
        "entity_id": entity_id,
        "aggregation_type": STATE_TYPE,
        "chart_type": "columns",
        "bucket": "stunde",
        "dt": dt,
        "columns": [
            [start_ts + column * dt, [[idx, round(cell[0], 1), cell[1]] for idx, cell in sorted(states.items())]]
            for column, states in sorted(columns.items())
        ],
        "points": [],
        "window_start": start_ts,
        "window_end": window_end.timestamp(),
        "period_end": period_end.timestamp(),
        "is_current": offset == 0,
        "elapsed_seconds": None,
        "states": state_legend(index, entity_id),
    }


def state_durations(result: dict) -> dict[int, float]:
    """Sekunden je Zustand aus einer Antwort von query_series() — egal ob sie
    Rohwechsel (bis zur Woche) oder Anteile je Bucket (ab dem Monat) trägt."""
    totals: dict[int, float] = {}
    points = result.get("points") or []
    if result.get("chart_type") == "shares":
        for point in points:
            for idx, seconds, _entries in point["states"]:
                totals[idx] = totals.get(idx, 0.0) + seconds
        return totals
    end = result.get("window_end") or 0.0
    for i, point in enumerate(points):
        if point["value"] is None:
            continue
        stop = points[i + 1]["ts"] if i + 1 < len(points) else end
        if stop > point["ts"]:
            idx = int(round(point["value"]))
            totals[idx] = totals.get(idx, 0.0) + (stop - point["ts"])
    return totals


def state_since(
    data_dir: Path, index: Index, entity_id: str, tz: ZoneInfo, now: datetime, anchor: datetime | None = None,
) -> float | None:
    """Seit wann der aktuelle Zustand gilt — für "seit 2 h 14 min" auf der
    Kachel. Gesucht wird in wachsenden Fenstern rückwärts, weil der letzte
    Wechsel meist Minuten, manchmal aber Wochen zurückliegt; ohne Wechsel im
    größten Fenster gilt der älteste gelesene Wert."""
    entity = index.get_entity(entity_id)
    if entity is None or entity["first_ts"] is None:
        return None
    now_ts = (anchor or now).timestamp()
    earliest = None
    for days in (1, 7, 31, 366):
        start_ts = max(now_ts - days * 86400, entity["first_ts"])
        rows = list(cleanup.iter_raw_rows(
            data_dir, index, entity_id, start_ts, now_ts, tz, now=now.astimezone(tz), max_rows=MAX_RAW_QUERY_POINTS,
        ))
        if rows:
            current = int(round(rows[-1][1]))
            since = rows[-1][0]
            for ts, value in reversed(rows):
                if int(round(value)) != current:
                    return since
                since = ts
            earliest = since
        if start_ts <= entity["first_ts"]:
            break
    return earliest


class RowBudget:
    """Gemeinsame Grenze für die Rohzeilen einer Abfrage über mehrere Entitäten (MAX_RAW_REQUEST_ROWS).

    Jede gelesene Zeile zählt, auch die einer Entität, die am Ende doch nicht passt: Begrenzt wird die Arbeit unter der
    Sperre, nicht nur die Antwort."""

    def __init__(self, rows: int) -> None:
        self.left = rows

    def count(self, rows: Iterable[tuple]) -> Iterator[tuple]:
        for row in rows:
            self.left -= 1
            yield row


def by_density(index: Index, entity_ids: list[str]) -> list[str]:
    """Entitäten nach Werten je Zeit, die mit den wenigsten zuerst: Reicht das Zeilenbudget nicht für alle, fallen die
    dichtesten heraus und nicht die, die zufällig hinten stehen."""

    def density(entity_id: str) -> float:
        entity = index.get_entity(entity_id)
        if entity is None or entity["first_ts"] is None or entity["last_ts"] is None:
            return 0.0
        return (entity["row_count"] or 0) / max(entity["last_ts"] - entity["first_ts"], 1.0)

    return sorted(entity_ids, key=density)


def raw_limit_result(index: Index, entity_id: str) -> dict:
    """Leeres Ergebnis einer Entität, deren Rohwerte nicht mehr in die Abfrage passen."""
    entity = index.get_entity(entity_id)
    aggregation_type = entity["aggregation_type"] if entity else None
    result = {
        "entity_id": entity_id, "aggregation_type": aggregation_type, "chart_type": "line", "points": [],
        "raw_count": 0, "thinned": False, "limit_exceeded": True,
    }
    if aggregation_type == STATE_TYPE:
        result.update(chart_type="timeline", states=state_legend(index, entity_id))
    return result


def query_raw_series(
    data_dir: Path,
    index: Index,
    entity_id: str,
    range_key: str,
    tz: ZoneInfo,
    now: datetime,
    offset: int = 0,
    continuous: bool = False,
    anchor: datetime | None = None,
    budget: RowBudget | None = None,
) -> dict:
    """Ungebucketes Gegenstück zu query_series() — "Hohe Dichte (raw)" (Konzept
    Abschnitt 06/10): liefert jeden einzelnen Rohwert im Fenster statt ihn in
    Buckets zu verdichten. Nutzt dieselbe Fenster-Berechnung (Navigation/
    Rollierend-Modus verhalten sich identisch zur gebucketen Ansicht), aber
    immer als Linie — Balken pro Rohwert würden bei tausenden Punkten nur noch
    als flächige Masse erscheinen, nicht als lesbares Diagramm."""
    if range_key not in RANGE_KEYS:
        raise ValueError(tr("Unbekannter Zeitraum: {range_key}", range_key=range_key))

    entity = index.get_entity(entity_id)
    if entity is None:
        return _missing_entity_result(
            entity_id, range_key, tz, now, offset, continuous, anchor=anchor,
        )

    aggregation_type = entity["aggregation_type"]
    now_local = now.astimezone(tz)
    window_start, window_end, period_end = _window(range_key, (anchor or now).astimezone(tz), offset, continuous)

    points, _thinned = _raw_window_points(
        data_dir, index, entity_id, window_start.timestamp(), window_end.timestamp(), tz, now_local,
        MAX_RAW_QUERY_POINTS, QueryReadCache(hot_cache.SHARED), budget=budget,
    )
    result = {
        "entity_id": entity_id,
        "aggregation_type": aggregation_type,
        "chart_type": "line",
        "points": points,
        "window_start": window_start.timestamp(),
        "window_end": window_end.timestamp(),
        "period_end": period_end.timestamp(),
        "is_current": offset == 0,
    }
    if aggregation_type == STATE_TYPE:
        result["chart_type"] = "timeline"
        result["states"] = state_legend(index, entity_id)
    return result


def _raw_window_points(
    data_dir: Path, index: Index, entity_id: str, start_ts: float, end_ts: float, tz: ZoneInfo,
    now_local: datetime, max_rows: int, read_cache: QueryReadCache, px: int = 0, budget: RowBudget | None = None,
) -> tuple[list[dict], bool]:
    """Rohwerte in [start_ts, end_ts) als Punkte, vorn ein Haltepunkt (``held``), falls der erste Wert nach dem Beginn
    liegt. Gemeinsam für das Zeitraum-Fenster (query_raw_series) und das freie Fenster (query_raw_window).

    Der Cache hält die geparste Hot-CSV des laufenden Monats: Reihe und Randwert lesen sie sonst je einmal, bei jedem
    Zoomschritt und jeder Entität."""
    rows = cleanup.iter_raw_rows(
        data_dir, index, entity_id, start_ts, end_ts, tz,
        now=now_local, max_rows=max_rows if budget is None else min(max_rows, budget.left),
        hot_rows_loader=read_cache.read_hot_rows, hot_window_loader=read_cache.hot_window,
    )
    if budget is not None:
        rows = budget.count(rows)
    thinned = False
    if px > 0:
        pairs, thinned = thin.thin_for_pixels(rows, start_ts, end_ts, px)
    else:
        pairs = list(rows)
    points = [{"ts": ts, "value": value, "min": None, "max": None} for ts, value in pairs]
    boundary_value = _boundary_value(data_dir, entity_id, start_ts, tz, read_cache, index)
    if boundary_value is not None and (not points or points[0]["ts"] > start_ts):
        points.insert(0, {"ts": start_ts, "value": boundary_value, "min": None, "max": None, "held": True})
    return points, thinned


def query_raw_window(
    data_dir: Path,
    index: Index,
    entity_id: str,
    start_ts: float,
    end_ts: float,
    tz: ZoneInfo,
    now: datetime,
    px: int = 0,
    budget: RowBudget | None = None,
) -> dict:
    """Rohwerte in einem frei gewählten Fenster [start_ts, end_ts) (Zoom auf der Chart-Seite, Roadmap 1.100).

    Mit ``px`` > 0 wird auf die Chartbreite ausgedünnt (thin.thin_for_pixels) und es gibt keinen Abbruch bei
    MAX_RAW_QUERY_POINTS: durchlaufen werden bis zu MAX_RAW_SCAN_ROWS Zeilen, darüber ist die Serie leer und trägt
    ``limit_exceeded``. Ohne ``px`` gilt wie bei query_raw_series() die Grenze MAX_RAW_QUERY_POINTS (ResultLimitExceeded).
    Zustände werden nie ausgedünnt.

    Gleiche Form wie query_raw_series(), aber das Fenster kommt vom Aufrufer statt aus Zeitraum und Versatz. Das
    Ende wird bei „jetzt“ gekappt (``window_end``, wie dort), ``period_end`` ist das angefragte Ende."""
    entity = index.get_entity(entity_id)
    now_local = now.astimezone(tz)
    now_ts = now_local.timestamp()
    window_end = max(start_ts, min(end_ts, now_ts))
    result = {
        "entity_id": entity_id,
        "aggregation_type": None,
        "chart_type": "line",
        "points": [],
        "window_start": start_ts,
        "window_end": window_end,
        "period_end": end_ts,
        "is_current": end_ts > now_ts,
        "raw_count": 0,
        "thinned": False,
        "limit_exceeded": False,
    }
    if entity is None:
        return result
    result["aggregation_type"] = entity["aggregation_type"]
    is_state = entity["aggregation_type"] == STATE_TYPE
    thin_px = 0 if is_state else px
    try:
        points, thinned = _raw_window_points(
            data_dir, index, entity_id, start_ts, window_end, tz, now_local,
            MAX_RAW_SCAN_ROWS if thin_px else MAX_RAW_QUERY_POINTS, QueryReadCache(hot_cache.SHARED), thin_px, budget,
        )
    except cleanup.ResultLimitExceeded:
        if not thin_px:
            raise
        result["limit_exceeded"] = True
        return result
    result["points"] = points
    result["thinned"] = thinned
    result["raw_count"] = sum(1 for p in points if not p.get("held"))
    if is_state:
        result["chart_type"] = "timeline"
        result["states"] = state_legend(index, entity_id)
    return result


def state_text(index: Index, entity_id: str, value: float) -> str:
    """Anzeigetext eines Zustandsindex: HA-Übersetzung, sonst Rohwert."""
    idx = int(round(value))
    if idx == STATE_UNAVAILABLE_INDEX:
        return tr("nicht verfügbar")
    for row in index.get_state_map(entity_id):
        if row["idx"] == idx:
            return row["label"] or row["text"]
    return str(idx)


def state_legend(index: Index, entity_id: str) -> list[dict]:
    """Zuordnung Index → Text einer Zustands-Entität für die Anzeige, nach
    Index sortiert, "nicht verfügbar" immer zuletzt. ``label`` ist die
    HA-Übersetzung oder None; die Oberfläche fällt dann auf ``text`` zurück."""
    legend = index.get_state_map(entity_id)
    legend.append({"idx": STATE_UNAVAILABLE_INDEX, "text": "unavailable", "label": None})
    return legend
