"""Zeitfenster und Gesamtzahlen der Bereinigungsseite.

Beides ohne jeden Routen-Bezug und ohne Zustand — hier statt in main.py, weil
es reine Analyse ist und weil die Datei unter einer Zeilengrenze steht
(tests/test_route_modules.py). Nicht in storage/cleanup.py: das darf
storage/query.py nicht importieren, weil query seinerseits cleanup importiert
(Zyklus). Dieses Modul liegt eine Ebene darüber und darf beide kennen.

Die Abhängigkeiten (Datenverzeichnis, Index, Zeitzone) kommen als Argumente
herein statt als Modul-Globals — dieselbe Form wie route_support.py.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import gap_recommendation, outlier_recommendation
from .limits import MAX_EVENT_TS, MIN_EVENT_TS
from .formatting import OUTLIER_THRESHOLD_LABELS, format_int, format_value
from .storage import cleanup
from .storage import query as query_mod
from .storage.hot_cache import CompactHotRows
from .storage.index import Index, effective_outlier_threshold, gap_method, value_filter_decimals

# Zeiträume der Bereinigungsseite — dieselben Perioden wie im Chart
# (entity_detail.html/query._window(), Konsistenz zwischen beiden Werkzeugen),
# nur ohne "decade" (bei Rohwert-Zeilen wenig sinnvoll) und dafür mit "all" als
# Bereinigungs-spezifischer Ergänzung ohne Chart-Entsprechung.
CLEANUP_RANGE_KEYS = ("hour", "day", "week", "month", "year", "all")

ALLTIME_STATS_MAX_AGE_SECONDS = 15 * 60

# Ab welcher Markierungsquote eine Entität in Housekeeping → Ausreißer
# auftaucht. Gemessen an der Testinstallation (34 Entitäten, komplette
# Historie, jeweils eingestellte Schwelle): die höchste Quote liegt bei 1,65 %
# (PV-Leistung, sehr zackiges Signal an einer engen Schwelle), alle übrigen bei
# 0,44 % oder darunter. Eine Marke bei 1 % trennt damit genau den Fall ab, der
# gemeint ist — eine Schwelle, die für ihr Signal zu eng steht —, ohne die
# ruhigen Sensoren mitzunehmen.
#
# Die Marke ist bewusst niedrig: Ausreißer sind per Definition selten. Wer
# jeden hundertsten Wert markiert, sucht keine Fehler mehr, sondern schneidet
# das Signal.
OUTLIER_RATE_NOTABLE_PERCENT = 1.0

# Wie alt eine gecachte Gesamt-Zählung werden darf, bevor der Wartungsplaner
# sie im Hintergrund erneuert. Deutlich länger als ALLTIME_STATS_MAX_AGE_
# SECONDS (das gilt für die gerade angesehene Entität): ein Vollscan kostete an
# der Testinstallation 37 s für alle 34 Entitäten, bei einer je 30-Sekunden-
# Takt also gut eine Viertelstunde für einen Durchgang. Sechs Stunden lassen
# genug Luft, dass der Planer nicht dauernd scannt, und halten die Liste
# trotzdem tagesaktuell. Erneuert wird ohnehin nur, wer seitdem neue Werte hat.
OUTLIER_RATE_REFRESH_AGE_SECONDS = 6 * 60 * 60

# Zeitbudget je Planer-Takt für die Messung: es werden so viele fällige
# Entitäten gemessen, bis es verbraucht ist, mindestens eine. Eine feste
# Stückzahl wäre bei 1000 Entitäten zu langsam (ein Durchgang über 8 Stunden),
# bei Entitäten mit großer Historie dagegen zu lang. Bei schwacher Hardware
# (Raspberry Pi) auf etwa 5 Sekunden senken.
OUTLIER_RATE_TICK_BUDGET_SECONDS = 10.0


def counter_decreases_flagged(entity) -> bool:
    """Ob Rückgänge dieser Entität als auffällig gelten: nur bei Zählern, und nur solange sie nicht
    als planmäßig zurücksetzend freigegeben sind (Konfiguration → „Zählerrückgänge“ = „Erlauben“)."""
    return entity["state_class"] == "total_increasing" and entity["counter_decreases"] != "allow"


def counter_resets_normal(entity) -> bool:
    """Ob Resets bei diesem Zähler als normal gelten (Konfiguration → „Zählerrückgänge“ = „Nur Fehlwerte melden“)."""
    return entity["counter_decreases"] == "resets"


def outlier_mode(entity) -> str:
    """Bezugsgröße der Ausreißer-Erkennung (siehe cleanup.OutlierDetector).

    Eine einzige Stelle, weil beide Zeilen-Pfade der Bereinigungsseite und die
    Gesamt-Statistik sie brauchen — zwei Kopien, die auseinanderlaufen, waren
    genau der Fehler, den die Vereinheitlichung der Regel beseitigt hat."""
    return "counter" if entity["aggregation_type"] == "counter" else "standard"


def rows_window(
    range_key: str, offset: int, now: datetime, first_ts: float | None, tz: ZoneInfo
) -> tuple[datetime, datetime]:
    """[Anfang, Ende) für die Bereinigungsseite. Kalendarische Zeiträume kommen
    1:1 aus query._window() — dieselbe Perioden-Logik wie im Chart (offset 0 =
    aktuelle, kalendarisch verankerte Periode bis "jetzt", -1 = eine Periode
    zurück, …). "all" hat dort keine Entsprechung: deckt stattdessen den
    kompletten Datenbestand der Entität ab (seit dem ersten Rohwert) und kennt
    keine Navigation (offset wird vom Aufrufer immer auf 0 gehalten)."""
    if range_key not in CLEANUP_RANGE_KEYS:
        range_key = "day"
    if range_key == "all":
        start = datetime.fromtimestamp(first_ts, tz) if first_ts and MIN_EVENT_TS <= first_ts <= MAX_EVENT_TS else now
        return start, now
    start, end, _period_end = query_mod._window(range_key, now, min(offset, 0), continuous=False)
    return start, end


_CLEANUP_ALLTIME_STATS_MAX_AGE_SECONDS = 15 * 60


def alltime_counts_or_invalidated(
    data_dir: Path, index: Index, tz: ZoneInfo, entity, now: datetime
) -> tuple[dict, bool]:
    """(Zahlen, veraltet) für die Zeile „Gesamter Zeitraum“ der Bereinigungsansicht.

    Markieren und Zurücknehmen entwerten den Eintrag (computed_at 0, siehe Index.invalidate_finding_caches).
    Die Zählung kostet dann eine volle Analyse der Historie (gemessen 7–22 s an Entitäten mit 1,5–3,9 Mio.
    Zeilen) und lief bisher synchron in der Antwort auf „Löschen“/„Rückgängig“, unter der Entitätssperre. Jetzt
    zeigt die Ansicht die alten Zahlen mit dem Hinweis, dass neu gezählt wird; der Wartungstakt misst die
    entwertete Entität als erste (due_entities_for_outlier_rate). Alles andere (kein Eintrag, nur abgelaufenes
    Alter) rechnet wie bisher sofort."""
    cached = index.get_cleanup_alltime_stats(entity["entity_id"])
    if cached is not None and cached.get("counts") is not None and not cached.get("computed_at"):
        return cached["counts"], True
    return alltime_counts(data_dir, index, tz, entity, now), False


def alltime_counts(
    data_dir: Path, index: Index, tz: ZoneInfo, entity, now: datetime, *, force: bool = False
) -> dict:
    """Ausreißer/Lücken/Duplikate/Wiederholungen/Zählerrückgänge über die
    KOMPLETTE Historie der Entität, nicht nur den gerade gewählten Zeitraum
    (Bereinigungsseite, Kachel-Zeile "Gesamter Zeitraum") — gecacht für
    15 Minuten (index.is_cleanup_alltime_stats_stale), weil ein Vollscan bei
    Entitäten mit Millionen Rohwerten sonst bei jedem Seitenaufruf bzw. jedem
    Filterklick teuer wäre. Nutzt denselben speicherbegrenzten Streaming-Pfad
    wie der Zeitraum "Gesamt" im Chip (analyze_raw_rows_page, zwei Durchläufe
    ohne Materialisierung aller Zeilen), page_size=1 weil hier nur die
    counts gebraucht werden, keine Zeilenliste."""
    entity_id = entity["entity_id"]
    if not force and not index.is_cleanup_alltime_stats_stale(
        entity_id, ALLTIME_STATS_MAX_AGE_SECONDS
    ):
        cached = index.get_cleanup_alltime_stats(entity_id)
        if cached is not None:
            return cached["counts"]

    generation = index.finding_generation(entity_id)
    window_start, window_end = rows_window("all", 0, now, entity["first_ts"], tz)
    gap_key = cleanup.gap_cache_key(entity)
    outlier_threshold = effective_outlier_threshold(
        entity["aggregation_type"], entity["outlier_threshold"]
    )
    # analyze_raw_rows_page() ruft rows_factory() womöglich zweimal auf: Die laufende
    # Monats-CSV wird einmal gelesen (PERFORMANCE.md, ZP-012) und platzsparend gehalten.
    hot_rows = CompactHotRows()

    def rows_factory():
        return cleanup.iter_raw_rows(
            data_dir, index, entity_id,
            window_start.timestamp(), window_end.timestamp(), tz, now=now,
            hot_window_loader=hot_rows.window,
        )

    analysis = cleanup.analyze_raw_rows_page(
        rows_factory,
        filter_="all",
        page=1,
        page_size=1,
        **cleanup.gap_options(index, entity, window_start.timestamp(), window_end.timestamp()),
        outlier_factor=None if outlier_threshold == "off" else float(outlier_threshold),
        tz=tz,
        decimals=value_filter_decimals(entity),
        counter_decrease_enabled=counter_decreases_flagged(entity),
        counter_resets_normal=counter_resets_normal(entity),
        outlier_mode=outlier_mode(entity),
        accepted_jumps=cleanup.accepted_jumps(index, entity_id),
        reasons=False,
        gap_tiers_since=now.timestamp() - gap_recommendation.WINDOW_DAYS * 86400,
        outlier_tiers_since=(
            None if outlier_threshold == "off" else now.timestamp() - outlier_recommendation.WINDOW_DAYS * 86400
        ),
    )
    counts = analysis["counts"]
    if index.finding_generation(entity_id) != generation:
        # Während des Scans wurde markiert oder zurückgeholt (der Hintergrundlauf hält keine
        # Entitätssperre): die Zahlen stammen von vor der Änderung. Nicht speichern, damit die
        # Invalidierung (computed_at 0) stehen bleibt und beim nächsten Takt neu gemessen wird.
        return counts
    index.set_cleanup_alltime_stats(
        entity_id, counts, outlier_threshold, cleanup.OUTLIER_RULE_VERSION,
        daily=analysis["daily"], gap_threshold=gap_key,
        gap_profile=analysis.get("gap_profile") if gap_method(entity) == "stored" else None,
        outlier_profile=analysis.get("outlier_profile"),
    )
    return counts


def outlier_rate(index: Index, entity) -> dict | None:
    """Markierungsquote der Ausreißer-Erkennung EINER Entität (Anzeige unter
    dem Schwellenfeld), oder None wenn keine belastbare Zahl vorliegt.

    None heißt hier ausdrücklich "noch nicht berechnet", nicht "null Prozent" —
    die Oberfläche bietet dann das Nachrechnen an, statt eine Zahl zu erfinden.
    Drei Gründe für None: der Typ kennt die Erkennung nicht bzw. sie steht auf
    "Aus", es gibt noch keinen Cache-Eintrag, oder der Eintrag wurde mit einer
    ANDEREN Schwelle gezählt als der jetzt eingestellten. Der letzte Fall ist
    der wichtige (siehe _rate_from_entry).

    Bewusst KEINE Altersgrenze: der Wert altert mit neuen Messwerten, aber
    langsam, und "vor 3 Stunden gerechnet" mit Zeitangabe ist ehrlicher als
    ein stiller Vollscan bei jedem Öffnen der Konfiguration."""
    return _rate_from_entry(entity, index.get_cleanup_alltime_stats(entity["entity_id"]))

def _rate_from_entry(entity, eintrag: dict | None) -> dict | None:
    """Gemeinsamer Kern von outlier_rate() und outlier_rate_overview(): aus
    einem Cache-Eintrag eine Quote machen — oder None, wenn er nicht zur
    aktuell eingestellten Schwelle gehört. Eine Zahl neben einer Schwelle
    anzuzeigen, zu der sie nicht gehört, wäre schlimmer als keine Zahl."""
    schwelle = effective_outlier_threshold(
        entity["aggregation_type"], entity["outlier_threshold"]
    )
    if schwelle == "off":
        return None
    if eintrag is None or eintrag.get("outlier_threshold") != schwelle:
        return None
    # Schwelle allein reicht nicht: die Umstellung von Prozent auf Vielfache
    # ließ "50" ein gültiger Wert bleiben, und ein damit gezähltes altes
    # Ergebnis sah danach aus wie ein aktuelles (siehe OUTLIER_RULE_VERSION).
    if eintrag.get("outlier_rule") != cleanup.OUTLIER_RULE_VERSION:
        return None
    counts = eintrag.get("counts") or {}
    gesamt = counts.get("all") or 0
    if not gesamt:
        return None
    markiert = counts.get("outliers") or 0
    return {
        "marked": markiert,
        "total": gesamt,
        "percent": markiert / gesamt * 100,
        "computed_at": eintrag.get("computed_at"),
        "threshold": schwelle,
    }


def gaps_measured(entity, eintrag: dict | None) -> bool:
    """Ob der Cache-Eintrag eine zur aktuellen Lücken-Schwelle passende Lücken-Zahl
    enthält. Bei ausgeschalteter Erkennung gibt es nichts zu messen (True: der
    Eintrag ist in diesem Punkt aktuell, die Zahl ist 0)."""
    if entity["gap_threshold"] == "off":
        return True
    if eintrag is None or eintrag.get("gap_threshold") != cleanup.gap_cache_key(entity):
        return False
    # Bei gespeicherten Werten gehört das Pausen-Profil der Schwellen-Empfehlung zur Messung: Einträge aus der Zeit
    # davor werden einmal neu gemessen.
    return gap_method(entity) != "stored" or "1" in ((eintrag.get("gap_profile") or {}).get("tiers") or {})


def outlier_profile_measured(entity, eintrag: dict | None) -> bool:
    """Ob der Cache-Eintrag ein zur aktuellen Regel passendes Stufen-Profil enthält. Ohne Erkennung (Aus, blinde
    Typen) gibt es keins und es wird keins gebraucht (True). Das Profil trägt seine Regelversion selbst: Einträge
    aus der Zeit davor oder einer älteren Regel werden einmal neu gemessen."""
    if effective_outlier_threshold(entity["aggregation_type"], entity["outlier_threshold"]) == "off":
        return True
    profil = (eintrag or {}).get("outlier_profile") or {}
    return profil.get("rule") == cleanup.OUTLIER_RULE_VERSION


def gaps_assessed(entity) -> bool:
    """Ob die Lücken-Zahl dieser Entität etwas aussagt: bei gespeicherten Werten immer, bei der Empfangs-Methode erst, wenn
    die Aufzeichnung begonnen hat (davor ist „0“ keine Bewertung, sondern ein leeres Feld). Nur für die Anzeige:
    ``gaps_measured`` bleibt davon unberührt, sonst würde der Wartungsplaner eine nie beginnende Entität endlos neu messen."""
    return gap_method(entity) == "stored" or entity["receive_gaps_since"] is not None


def rate_labels(rate: dict) -> dict:
    """Fertige Beschriftungen einer Quote für die Vorlagen — Prozent mit Komma,
    Zahlen mit Tausenderpunkt, Schwelle als "50×". Hier statt in jeder Vorlage,
    weil Jinja das nicht sprachrichtig kann, und hier statt zweimal, weil
    dieselbe Quote am Konfigurationsfeld UND in Housekeeping steht."""
    return dict(
        rate,
        percent_label=format_value(rate["percent"], 2),
        marked_label=format_int(rate["marked"]),
        total_label=format_int(rate["total"]),
        threshold_label=OUTLIER_THRESHOLD_LABELS.get(
            rate["threshold"], rate["threshold"]
        ),
    )


def outlier_rates_measured(index: Index) -> tuple[list[dict], int]:
    """Alle gemessenen Markierungsquoten (absteigend nach Quote) und die Zahl
    der Entitäten, die noch keine belastbare Messung haben — ohne den
    Auffälligkeits-Filter von outlier_rate_overview(). Gemeinsame Quelle für
    Housekeeping → Ausreißer und die Datenqualitäts-Übersicht, damit beide
    exakt dieselbe Messung zeigen.

    Die Quote braucht nur ``counts``, Schwelle und Regel, nicht die Tageszähler (``daily``): Ohne sie ist das Laden
    viermal schneller, und die Meldung läuft bei jedem Seitenaufruf."""
    eintraege = index.list_cleanup_alltime_stats(with_daily=False)
    gemessen: list[dict] = []
    offen = 0
    for entity in index.list_entities():
        if effective_outlier_threshold(
            entity["aggregation_type"], entity["outlier_threshold"]
        ) == "off":
            continue
        quote = _rate_from_entry(entity, eintraege.get(entity["entity_id"]))
        if quote is None:
            offen += 1
            continue
        gemessen.append(rate_labels({
            "entity_id": entity["entity_id"],
            "friendly_name": (
                entity["custom_name"] or entity["friendly_name"] or entity["entity_id"]
            ),
            **quote,
        }))
    gemessen.sort(key=lambda r: r["percent"], reverse=True)
    return gemessen, offen


def outlier_rate_overview(index: Index) -> dict:
    """Markierungsquoten ALLER Entitäten aus dem vorhandenen Cache — Grundlage
    für Housekeeping → Ausreißer und die zugehörige Meldung.

    Rechnet selbst nichts nach: die Zahlen sind exakt die, die auch am
    Konfigurationsfeld der jeweiligen Entität stehen (siehe outlier_rate()).
    Zwei Stellen mit zwei verschieden gemessenen "Markierungsquoten" wären
    genau die Verwirrung, die eine Übersicht auflösen soll.

    Gefüllt wird der Cache vom Wartungsplaner (je Takt im Zeitbudget, siehe
    background.py) und nebenbei von jedem Besuch der Bereinigungsseite.

    - ``rows``: auffällige Entitäten, absteigend nach Quote
    - ``highest``: die höchste gemessene Quote überhaupt, auch unauffällig —
      damit ein leerer Abschnitt belegen kann, dass gemessen wurde
    - ``measured``/``pending``: wie weit der Hintergrundlauf ist. Ohne diese
      Zahl sähe "nichts gefunden" genauso aus wie "noch nichts gemessen".
    """
    gemessen, offen = outlier_rates_measured(index)
    return {
        "rows": [r for r in gemessen if r["percent"] >= OUTLIER_RATE_NOTABLE_PERCENT],
        "highest": gemessen[0] if gemessen else None,
        "measured": len(gemessen),
        "pending": offen,
    }


def due_entities_for_outlier_rate(index: Index, now: float) -> list:
    """Alle Entitäten, deren Gesamt-Zählung der Wartungsplaner erneuern soll,
    in der Reihenfolge, in der sie drankommen — leer, wenn nichts ansteht.

    Reihenfolge: erst die nie gemessenen bzw. die mit veralteter Schwelle
    (deren Quote zeigt die Oberfläche gar nicht an), dann die ältesten. Gemessen
    werden alle Entitäten mit Daten, auch die ohne Ausreißer-Erkennung.

    Fällig ist eine Entität, wenn ihre Zählung fehlt oder ungültig ist
    (``computed_at`` leer, so setzen Duplikat-Entfernung und "Rückgängig" sie
    zurück), oder wenn sie seit der letzten Messung neue Werte bekommen hat
    (``last_ts``) und diese Messung mindestens ``OUTLIER_RATE_REFRESH_AGE_SECONDS``
    alt ist. Eine stille Entität (Konfigurationswert, abgeschaltetes Gerät)
    wird nach der Erstmessung nicht mehr angefasst: ihre Historie ändert sich
    nicht, ein erneuter Vollscan ergäbe dieselben Zahlen."""
    eintraege = index.list_cleanup_alltime_stats()
    faellig = []
    for entity in index.list_entities():
        if not entity["first_ts"]:
            continue
        eintrag = eintraege.get(entity["entity_id"])
        # Auch Entitäten ohne Ausreißer-Erkennung: ihre Zählung liefert
        # Duplikate und Zählerrückgänge für die Datenqualität. Nur die
        # Schwellen-Prüfung entfällt, sie gibt es dort nicht.
        ohne_erkennung = effective_outlier_threshold(
            entity["aggregation_type"], entity["outlier_threshold"]
        ) == "off"
        berechnet = (eintrag or {}).get("computed_at") or 0.0
        if (
            eintrag is None
            or not berechnet
            or (not ohne_erkennung and _rate_from_entry(entity, eintrag) is None)
            or not gaps_measured(entity, eintrag)
            or not outlier_profile_measured(entity, eintrag)
            or "daily" not in eintrag  # vor den Tageszählern gemessen: für die Heatmap neu rechnen
        ):
            faellig.append((0.0, entity))
            continue
        neue_daten = (entity["last_ts"] or 0.0) > berechnet
        if neue_daten and now - berechnet >= OUTLIER_RATE_REFRESH_AGE_SECONDS:
            faellig.append((berechnet, entity))
    faellig.sort(key=lambda paar: paar[0])
    return [entity for _berechnet, entity in faellig]


def next_entity_for_outlier_rate(index: Index, now: float):
    """Die erste fällige Entität (siehe due_entities_for_outlier_rate) oder None."""
    faellig = due_entities_for_outlier_rate(index, now)
    return faellig[0] if faellig else None
