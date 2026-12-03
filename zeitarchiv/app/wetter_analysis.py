"""Auswertungen des Wetterdashboards über Tageswerte (ROADMAP 1.43, Phase 2).

Reine Funktionen über ``DailyPoint``-Listen (``storage.query.query_daily_series``), ohne Zugriff
auf den Speicher: Laufsummen des Niederschlags, Monatswerte, Kenntage, Rekorde und der Kopfsatz.
Die Routen in ``wetter_routes.py`` holen die Tagesreihen und reichen sie hierher.

Gemeinsame Regeln:
- Ein Tag trägt das Datum der lokalen Zeitzone (``DailyPoint.day_start`` ist Mitternacht dort).
- Der 29. Februar zählt zum 28. Februar (wie ``_shift_year`` im Vorjahresvergleich).
- Fehlende Tage sind kein 0. Eine Laufsumme hält bei einer Lücke ihren Stand und ist nach dem
  letzten echten Wert ``None``, nie in die Zukunft fortgeschrieben.
- Kenntage, Rekorde und Monatsmittel zählen nur Tage mit ausreichender Abdeckung (``covered``);
  der laufende Tag zählt bei Kenntagen nie, weil sein Min/Max noch wandern kann.
"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .storage.query import DailyPoint

SLOTS = 365  # Kalendertage eines Nicht-Schaltjahres
#: Ein Jahr gilt als vollständig, wenn so viele Tage Werte haben (Archiv muss dort schon laufen).
COMPLETE_YEAR_MIN_DAYS = 350
#: Frühere Jahre, die ein Jahresdiagramm als eigene Linie zeigt (Ø und Band gelten für alle vollständigen Jahre).
SHOWN_PAST_YEARS = 5
#: Ein abgeschlossener Monat braucht für Mittelwerte mindestens so viel Abdeckung.
MONTH_MIN_COVERAGE = 0.7

#: DWD-Kenntage: (Schlüssel, Grenzwert, Vergleichsfeld, Richtung)
KENNTAGE = (
    ("frost", 0.0, "min_value", "below"),  # Frosttag: Min unter 0 °C
    ("eis", 0.0, "max_value", "below"),  # Eistag: Max unter 0 °C
    ("sommer", 25.0, "max_value", "atleast"),  # Sommertag: Max ab 25 °C
    ("heiss", 30.0, "max_value", "atleast"),  # Heißer Tag: Max ab 30 °C
)


_FAHRENHEIT = {"°F", "℉"}
_INCH = {"in", "inch", "inches"}


def celsius_to_unit(value: float, unit: str | None) -> float:
    """Ein Grenzwert in °C in der Einheit der Temperatur-Entität. Fahrenheit und Kelvin werden umgerechnet,
    alles andere (°C, keine Einheit) bleibt wie es ist. Ohne das zählte ein °F-Sensor fast jeden Tag als
    Sommertag (ab 25 °F) und einen Frosttag erst bei −18 °C, ein Kelvin-Sensor jeden Tag als heißen Tag."""
    unit = (unit or "").strip()
    if unit in _FAHRENHEIT:
        return value * 9 / 5 + 32
    if unit == "K":
        return value + 273.15
    return value


def unit_to_celsius(value: float, unit: str | None) -> float:
    """Gegenstück zu celsius_to_unit(): ein Messwert in °F oder K nach °C, alles andere bleibt."""
    unit = (unit or "").strip()
    if unit in _FAHRENHEIT:
        return (value - 32) * 5 / 9
    if unit == "K":
        return value - 273.15
    return value


def series_to_celsius(points: list, unit: str | None) -> list:
    """Tagesreihe einer Temperatur-Entität in °C. Der Reiter „Heizen“ rechnet mit Grenzen in °C (Heizgrenze,
    Raumtemperatur); ein °F-Sensor ergab sonst eine Gradtagzahl von 0 statt 15 K (Code-Review D-M6)."""
    if (unit or "").strip() not in _FAHRENHEIT | {"K"}:
        return points
    return [
        replace(
            point,
            value=None if point.value is None else unit_to_celsius(point.value, unit),
            min_value=None if point.min_value is None else unit_to_celsius(point.min_value, unit),
            max_value=None if point.max_value is None else unit_to_celsius(point.max_value, unit),
        )
        for point in points
    ]


def mm_to_unit(value: float, unit: str | None) -> float:
    """Eine Menge in mm in der Einheit der Niederschlags-Entität (Zoll werden umgerechnet)."""
    if (unit or "").strip().lower() in _INCH:
        return value / 25.4
    return value


def _kenntage_limits(unit: str | None) -> list[tuple[str, float, str, str]]:
    return [(key, celsius_to_unit(limit, unit), field, direction) for key, limit, field, direction in KENNTAGE]


def slot_of(day: date) -> int:
    """Index 0..364 im Nicht-Schaltjahr; der 29.02. fällt auf den 28.02."""
    capped = day.day if not (day.month == 2 and day.day == 29) else 28
    return date(2025, day.month, capped).timetuple().tm_yday - 1


def day_of(point: DailyPoint, tz: ZoneInfo) -> date:
    return datetime.fromtimestamp(point.day_start, tz).date()


def _cumulative(values: dict[int, float], last_slot: int, hold_to_end: bool = False) -> list[float | None]:
    """Laufsumme über die 365 Plätze. Lücken halten den Stand, nach dem letzten echten Wert (oder
    nach ``last_slot``) steht None; ohne jeden Wert ist die ganze Reihe None."""
    if not values:
        return [None] * SLOTS
    stop = last_slot if hold_to_end else min(max(values), last_slot)
    result: list[float | None] = [None] * SLOTS
    running = 0.0
    for slot in range(stop + 1):
        running += values.get(slot, 0.0)
        result[slot] = round(running, 3)
    return result


def _current_dry_run(
    daily: dict[date, float], today: date, wet_threshold: float, hold_to_end: bool, archive_start: date | None,
) -> int:
    """Wie viele Tage bis heute (oder gestern) in Folge trocken waren — über den Jahreswechsel hinweg.

    Eine Trockenphase ist ein Stück Wetter, kein Kalenderjahr: Die Kennzahl „Aktuell trocken“ begann am 1.1. neu und
    zählte eine Phase seit Mitte Dezember nur ab Neujahr (Code-Review D-N11). Die Kennzahlen „längste Phase“ und
    „Regentage“ bleiben beim laufenden Jahr. Sie gilt nur, wenn der letzte Tag mit Wert heute oder gestern ist. Bei
    einem Regensensor ein/aus (``hold_to_end``) sind Tage ohne Zeile trocken, ab Archivbeginn."""
    days = dict(daily)
    if hold_to_end and archive_start is not None:
        for offset in range((today - archive_start).days + 1):
            days.setdefault(archive_start + timedelta(days=offset), 0.0)
    if not days:
        return 0
    last = max(days)
    if (today - last).days > 1:
        return 0
    run, day = 0, last
    while day in days and days[day] < wet_threshold:
        run += 1
        day -= timedelta(days=1)
    return run


def precipitation(
    daily: dict[date, float], today: date, wet_threshold: float, hold_to_end: bool = False,
    archive_start: date | None = None, past_years: int = SHOWN_PAST_YEARS,
) -> dict:
    """Laufsummen je Jahr, Spanne der Vorjahre und Kennzahlen des laufenden Jahres.

    daily: Tageswert (mm oder Minuten) je lokalem Datum, nur Tage mit Zeile.
    today: lokales Datum von „jetzt“; der heutige Tag ist enthalten, aber unvollständig.
    wet_threshold: ab dieser Tagesmenge zählt ein Tag als Regentag (und darunter als trocken).
    hold_to_end: Die Laufsumme hält ihren Stand bis heute (bzw. Jahresende) auch hinter dem letzten Tag
    mit Zeile. Nötig bei einem Regensensor ein/aus: ein Tag ohne Wechsel hat keine Zeile und ist
    trocken, nicht unbekannt. Beim Zähler fehlt ein Tag nur, wenn der Sensor ausgefallen ist.
    Dann gilt auch ein Jahr als vollständig, wenn das Archiv in dessen ersten Tagen begann
    (archive_start), und Tage ohne Zeile zählen in der Trockenphase als trocken.

    past_years: wie viele frühere Jahre Diagramm und Monatstabelle zeigen (das Vorjahr eingerechnet); 0 = alle."""
    by_year: dict[int, dict[int, float]] = {}
    for day, value in daily.items():
        slot = slot_of(day)
        year_values = by_year.setdefault(day.year, {})
        year_values[slot] = year_values.get(slot, 0.0) + value  # 29.02. zählt zum 28.02.
    current_year = today.year
    today_slot = slot_of(today)
    cumulative = {
        year: _cumulative(values, today_slot if year == current_year else SLOTS - 1, hold_to_end)
        for year, values in by_year.items()
    }
    def is_complete(year: int, values: dict[int, float]) -> bool:
        if year >= current_year:
            return False
        if len(values) >= COMPLETE_YEAR_MIN_DAYS:
            return True
        return bool(hold_to_end and archive_start and archive_start <= date(year, 1, 7))

    complete = sorted(year for year, values in by_year.items() if is_complete(year, values))
    avg: list[float | None] = [None] * SLOTS
    low: list[float | None] = [None] * SLOTS
    high: list[float | None] = [None] * SLOTS
    for slot in range(SLOTS):
        column = [cumulative[year][slot] for year in complete if cumulative[year][slot] is not None]
        if len(column) == len(complete) and column:
            avg[slot] = round(sum(column) / len(column), 3)
            low[slot], high[slot] = min(column), max(column)
    previous = cumulative.get(current_year - 1)
    current_values = by_year.get(current_year, {})
    current_days = {day: value for day, value in daily.items() if day.year == current_year}
    if hold_to_end and archive_start is not None:
        # Tage ohne Wechsel sind trocken, nicht unbekannt: lückenlos von Jahresbeginn (oder Archivbeginn) bis heute.
        first = max(date(current_year, 1, 1), archive_start)
        for offset in range((today - first).days + 1):
            current_days.setdefault(first + timedelta(days=offset), 0.0)
    wettest = max(current_days.items(), key=lambda item: (item[1], -item[0].toordinal()), default=None)

    longest_run, longest_end, running_run = 0, None, 0
    previous_day: date | None = None
    for day in sorted(current_days):
        dry = current_days[day] < wet_threshold
        contiguous = previous_day is not None and (day - previous_day).days == 1
        running_run = running_run + 1 if (dry and contiguous and running_run) else (1 if dry else 0)
        if running_run > longest_run:
            longest_run, longest_end = running_run, day
        previous_day = day
    current_run = _current_dry_run(daily, today, wet_threshold, hold_to_end, archive_start)

    return {
        "year": current_year,
        "today_slot": today_slot,
        "months": _precipitation_months(
            daily, today, wet_threshold, complete, current_days, past_years,
            hold_to_end=hold_to_end, archive_start=archive_start,
        ),
        # Frühere Jahre im Archiv (Vorjahre bis zum ersten Jahr mit Werten): Grundlage der Auswahl „Vergleichsjahre“.
        "past_available": max(0, current_year - min(by_year)) if by_year else 0,
        "daily": [round(current_values[slot], 3) if slot in current_values else None for slot in range(SLOTS)],
        "cumulative": cumulative.get(current_year, [None] * SLOTS),
        "previous": previous if previous and any(v is not None for v in previous) else None,
        "previous_year": current_year - 1,
        # Die älteren Jahre davor als schwache Linien: insgesamt SHOWN_PAST_YEARS frühere Jahre, das Vorjahr eingerechnet.
        "older": {
            str(year): cumulative[year]
            for year in sorted((y for y in complete if y < current_year - 1), reverse=True)[: (past_years - 1 if past_years else None)]
        },
        "avg": avg, "low": low, "high": high,
        "avg_years": complete,
        # Stand bis heute: der letzte echte Wert, auch wenn heute noch keine Zeile da ist.
        "total": next((v for v in reversed(cumulative.get(current_year, [None] * SLOTS)[: today_slot + 1]) if v is not None), None),
        "previous_to_date": previous[today_slot] if previous else None,
        "avg_to_date": avg[today_slot] if len(complete) >= 2 else None,
        "wet_days": sum(1 for value in current_days.values() if value >= wet_threshold),
        "wettest": {"value": wettest[1], "date": wettest[0].isoformat()} if wettest and wettest[1] > 0 else None,
        "longest_dry_days": longest_run,
        "longest_dry_end": longest_end.isoformat() if longest_end else None,
        "current_dry_days": current_run,
    }


def _precipitation_months(
    daily: dict[date, float], today: date, wet_threshold: float, complete: list[int], current_days: dict[date, float],
    past_years: int = SHOWN_PAST_YEARS, hold_to_end: bool = False, archive_start: date | None = None,
) -> list[dict]:
    """Tabelle „Niederschlag je Monat“: laufendes Jahr, die Vorjahre (``past``, höchstens SHOWN_PAST_YEARS) und Ø der kompletten
    Vorjahre samt Regentagen.

    Der laufende Monat zählt nur bis heute, und Vorjahr und Ø werden dann auf denselben Ausschnitt begrenzt
    (gleicher Zeitraum). Spätere Monate haben nur Vorjahr und Ø, jeweils der ganze Monat. Das Mittel braucht,
    wie die Linie im Diagramm, mindestens zwei komplette Jahre."""
    def month_sum(year: int, month: int, last_day: int) -> float | None:
        last_day = min(last_day, calendar.monthrange(year, month)[1])
        values = [daily[day] for d in range(1, last_day + 1) if (day := date(year, month, d)) in daily]
        if not values and hold_to_end and archive_start is not None and date(year, month, last_day) >= archive_start:
            # Regensensor ein/aus: Ein Abschnitt ohne Wechsel hat keine Zeile und war trocken (0), nicht unbekannt
            # (Code-Review D-M5). Davor, vor Beginn des Archivs, bleibt es unbekannt.
            return 0.0
        return sum(values) if values else None

    first_year = min(daily, default=today).year
    out = []
    for month in range(1, 13):
        running = month == today.month
        future = month > today.month
        last = today.day if running else 31
        wet = [value for day, value in current_days.items() if day.month == month]
        previous = month_sum(today.year - 1, month, last)
        past = {
            str(year): round(value, 3)
            for year in range(today.year - 1, today.year - 1 - (past_years or max(0, today.year - first_year)), -1)
            if (value := month_sum(year, month, last)) is not None
        }
        column = [month_sum(year, month, last) for year in complete]
        column = [value for value in column if value is not None]
        out.append({
            "month": month,
            "running": running,
            "current": None if future or not wet else round(sum(wet), 3),
            "previous": None if previous is None else round(previous, 3),
            "past": past,
            "avg": round(sum(column) / len(column), 3) if len(complete) >= 2 and column else None,
            "wet_days": None if future or not wet else sum(1 for value in wet if value >= wet_threshold),
        })
    return out


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def monthly(
    points: list[DailyPoint], tz: ZoneInfo, today: date, kind: str, dry_start: date | None = None,
) -> dict:
    """Monatswerte je Jahr (12 Plätze) und Spanne der abgeschlossenen Vorjahre.

    kind ``mean``: Mittel der Tages-Ø (Messwerte), nur abgedeckte Tage. ``sum``: Summe der
    Tageswerte (Niederschlag). Ein abgeschlossener Monat braucht MONTH_MIN_COVERAGE seiner Tage;
    der laufende Monat zeigt, was bisher da ist (Teilwert, deshalb nicht im Mittel der Vorjahre).
    dry_start (nur ``sum``, Regensensor ein/aus): Monate ab diesem Datum ohne Zeile sind 0 statt unbekannt,
    und ein Monat braucht keine Abdeckung, weil Tage ohne Wechsel trocken sind."""
    per_month: dict[tuple[int, int], list[float]] = {}
    for point in points:
        if kind == "mean" and (not point.covered or point.value is None):
            continue
        day = day_of(point, tz)
        per_month.setdefault((day.year, day.month), []).append(point.value or 0.0)
    if dry_start is not None:
        year, month = dry_start.year, dry_start.month
        while (year, month) <= (today.year, today.month):
            if date(year, month, 1) + timedelta(days=7) >= dry_start:
                per_month.setdefault((year, month), [0.0])
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    years: dict[int, list[float | None]] = {}
    for (year, month), values in per_month.items():
        running = (year, month) == (today.year, today.month)
        needed = 1 if (running or dry_start is not None) else calendar.monthrange(year, month)[1] * MONTH_MIN_COVERAGE
        if len(values) < needed:
            continue
        years.setdefault(year, [None] * 12)[month - 1] = round(
            _mean(values) if kind == "mean" else sum(values), 3
        )
    past = sorted(year for year in years if year < today.year)
    avg: list[float | None] = []
    low: list[float | None] = []
    high: list[float | None] = []
    counts: list[int] = []
    for month in range(12):
        column = [years[year][month] for year in past if years[year][month] is not None]
        counts.append(len(column))
        avg.append(round(sum(column) / len(column), 3) if column else None)
        low.append(min(column) if column else None)
        high.append(max(column) if column else None)
    return {
        "years": {str(year): values for year, values in sorted(years.items())},
        "current_year": today.year, "current_month": today.month,
        "avg": avg, "low": low, "high": high, "counts": counts,
    }


def headline(points: list[DailyPoint], tz: ZoneInfo, today: date) -> dict | None:
    """Kopfsatz: laufender Monat bis gestern gegen dasselbe Stück der Vorjahre (gleicher Ausschnitt).

    Am Monatsersten gibt es noch keinen abgeschlossenen Tag, dann zählt der ganze Vormonat.
    Erst ab zwei Vorjahren mit ausreichender Abdeckung; None, wenn die Grundlage fehlt."""
    if today.day == 1:
        month_year, month = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        last_day = calendar.monthrange(month_year, month)[1]
    else:
        month_year, month, last_day = today.year, today.month, today.day - 1
    means: dict[int, float] = {}
    for year in range(month_year - 12, month_year + 1):
        values = [
            point.value for point in points
            if point.covered and point.value is not None
            and (day := day_of(point, tz)).year == year and day.month == month and day.day <= last_day
        ]
        if len(values) >= max(1, last_day * 0.8):
            means[year] = sum(values) / len(values)
    current = means.pop(month_year, None)
    reference = [value for year, value in sorted(means.items()) if year < month_year]
    if current is None or len(reference) < 2:
        return None
    years = sorted(year for year in means if year < month_year)
    return {
        "month": month, "year": month_year, "last_day": last_day,
        "current": round(current, 2), "reference": round(sum(reference) / len(reference), 2),
        "first_year": years[0], "last_year": years[-1], "n_years": len(reference),
    }


def kenntage(points: list[DailyPoint], tz: ZoneInfo, today: date, unit: str | None = None) -> dict:
    """Kenntage je Jahr und Monat. Der laufende Tag zählt nie, Tage ohne Abdeckung auch nicht.

    Rückgabe: {Jahr: {"frost": [12], "eis": [12], "sommer": [12], "heiss": [12], "days": [12]}} mit
    "days" als Zahl der gezählten Tage je Monat (Grundlage für „n von m Tagen“). ``unit`` ist die Einheit der
    Temperatur-Entität; die Grenzwerte sind °C und werden dorthin umgerechnet."""
    limits = _kenntage_limits(unit)
    result: dict[int, dict[str, list[int]]] = {}
    for point in points:
        day = day_of(point, tz)
        if day >= today or not point.covered or point.min_value is None or point.max_value is None:
            continue
        year = result.setdefault(day.year, {key: [0] * 12 for key, *_rest in KENNTAGE} | {"days": [0] * 12})
        year["days"][day.month - 1] += 1
        for key, limit, field, direction in limits:
            value = getattr(point, field)
            if (value < limit) if direction == "below" else (value >= limit):
                year[key][day.month - 1] += 1
    return {str(year): counts for year, counts in sorted(result.items())}


def count_kenntage(
    points: list[DailyPoint], tz: ZoneInfo, window_start: float, window_end: float, today: date,
    unit: str | None = None,
) -> dict | None:
    """Kenntage über ein Fenster (Tabellenzeilen). None ohne belegten Tag. ``unit`` wie bei kenntage()."""
    limits = _kenntage_limits(unit)
    counts = {key: 0 for key, *_rest in KENNTAGE}
    days = 0
    for point in points:
        if not (window_start <= point.day_start < window_end):
            continue
        if day_of(point, tz) >= today or not point.covered or point.min_value is None or point.max_value is None:
            continue
        days += 1
        for key, limit, field, direction in limits:
            value = getattr(point, field)
            if (value < limit) if direction == "below" else (value >= limit):
                counts[key] += 1
    return {**counts, "days": days} if days else None


def records(points: list[DailyPoint], tz: ZoneInfo, today: date) -> dict | None:
    """Wärmster/kältester Tag, höchster/tiefster Wert aus einer Temperaturreihe.

    Gezählt werden nur abgedeckte, abgeschlossene Tage; ab dem ersten solchen Tag. Wie lange das Archiv reicht, nennt
    ``since``; die Oberfläche schreibt es zu den Rekorden."""
    usable = [
        point for point in points
        if point.covered and point.value is not None and point.min_value is not None
        and point.max_value is not None and day_of(point, tz) < today
    ]
    if not usable:
        return None

    def entry(point: DailyPoint, value: float) -> dict:
        return {"value": round(value, 2), "date": day_of(point, tz).isoformat()}

    warmest = max(usable, key=lambda p: (p.value, -p.day_start))
    coldest = min(usable, key=lambda p: (p.value, p.day_start))
    highest = max(usable, key=lambda p: (p.max_value, -p.day_start))
    lowest = min(usable, key=lambda p: (p.min_value, p.day_start))
    return {
        "warmest_day": entry(warmest, warmest.value), "coldest_day": entry(coldest, coldest.value),
        "highest": entry(highest, highest.max_value), "lowest": entry(lowest, lowest.min_value),
        "days": len(usable), "since": day_of(usable[0], tz).isoformat(),
    }


# -- Sonne (Langzeit) -----------------------------------------------------------------------------

#: Tagesklassen der Sonne als Zahl in der Jahr×Tag-Matrix (Farbstufen von trüb bis sonnig).
SUN_CLASS_CODES = {"overcast": 0, "mixed": 1, "sunny": 2}


def sun_points(days: list[dict], tz: ZoneInfo, field: str) -> list[DailyPoint]:
    """Tageswerte aus den Sonnentagen (``WetterService._sun_days``), damit Monatswerte und Matrix dieselben Regeln
    nutzen wie die Temperatur. ``field`` ``hours``: Sonnenstunden jedes Tages mit Werten; ``class``: Klassenzahl,
    nur für Tage mit Klasse (die anderen fehlen in der Matrix)."""
    points = []
    for entry in days:
        value = entry["hours"] if field == "hours" else (
            SUN_CLASS_CODES[entry["class"]] if entry["class"] else None
        )
        if value is None:
            continue
        stamp = datetime(entry["date"].year, entry["date"].month, entry["date"].day, tzinfo=tz).timestamp()
        points.append(DailyPoint(day_start=stamp, value=float(value)))
    return points


def sun_kenntage(days: list[dict]) -> dict:
    """Sonnentage und trübe Tage je Jahr und Monat (Form wie ``kenntage``): ``sunny`` und ``overcast`` zählen Tage der
    Klasse sonnig beziehungsweise trüb, ``days`` die Tage mit Klasse. Wechselhafte Tage zählen nur in ``days``."""
    result: dict[int, dict[str, list[int]]] = {}
    for entry in days:
        if entry["class"] is None:
            continue
        year = result.setdefault(entry["date"].year, {"sunny": [0] * 12, "overcast": [0] * 12, "days": [0] * 12})
        month = entry["date"].month - 1
        year["days"][month] += 1
        if entry["class"] == "sunny":
            year["sunny"][month] += 1
        elif entry["class"] == "overcast":
            year["overcast"][month] += 1
    return {str(year): counts for year, counts in sorted(result.items())}


def _longest_run(days: list[dict], matches: Callable[[dict], bool]) -> dict | None:
    """Längste Folge aufeinanderfolgender Tage, für die ``matches`` gilt; bei Gleichstand die früheste."""
    best: tuple[int, date, date] | None = None
    start: date | None = None
    previous: date | None = None
    length = 0
    for entry in days:
        if not matches(entry):
            start = None
        else:
            if start is None or previous is None or (entry["date"] - previous).days != 1:
                start, length = entry["date"], 0
            length += 1
            if best is None or length > best[0]:
                best = (length, start, entry["date"])
        previous = entry["date"]
    if best is None:
        return None
    return {"value": best[0], "date": best[1].isoformat(), "end": best[2].isoformat()}


def sun_records(days: list[dict], monthly_hours: dict, today: date) -> dict | None:
    """Rekorde der Sonne: sonnigster Tag, sonnigster Monat (nur abgeschlossene Monate aus ``monthly``) und die
    längste Folge sonniger beziehungsweise trüber Tage, ab dem ersten Tag mit Werten."""
    with_hours = [entry for entry in days if entry["hours"] is not None]
    if not with_hours:
        return None
    top = max(with_hours, key=lambda entry: (entry["hours"], -entry["date"].toordinal()))
    out: dict = {
        "sunniest_day": {"value": round(top["hours"], 2), "date": top["date"].isoformat()},
        "since": with_hours[0]["date"].isoformat(), "days": len(with_hours),
    }
    best_month: tuple[float, int, int] | None = None
    for year, values in monthly_hours["years"].items():
        for month, value in enumerate(values, start=1):
            if value is None or (int(year), month) == (today.year, today.month):
                continue
            if best_month is None or value > best_month[0]:
                best_month = (value, int(year), month)
    if best_month is not None:
        out["sunniest_month"] = {"value": round(best_month[0], 1), "date": date(best_month[1], best_month[2], 1).isoformat()}
    for key, kind in (("longest_sunny_streak", "sunny"), ("longest_overcast_streak", "overcast")):
        run = _longest_run(days, lambda entry, kind=kind: entry["class"] == kind)
        if run:
            out[key] = run
    return out


# -- Schnee (Langzeit, ROADMAP 1.75) --------------------------------------------------------------

def snow_day_totals(
    hours: dict[float, dict[int, float]], snow_idx: set[int], unavailable_idx: int, tz: ZoneInfo,
    rain_on: dict[float, float] | None = None, rain_from: float = 0.0,
) -> list[dict]:
    """Sekunden mit Schnee und bekannter Zustand je Ortstag aus Stunden-Zeilen einer Zustands-Entität.

    ``hours`` ist ``{Stundenbeginn: {idx: Sekunden}}`` (``query_state_hours``), ``snow_idx`` die Indizes der Zustände
    mit Schnee oder Schneeregen. Rückgabe, nach Datum sortiert: ``{"date", "snow_s", "known_s"}``; ``known_s`` zählt alles
    außer „nicht verfügbar“. Der Tag ist der der Ortszeit am Stundenbeginn; die Stunden der Zeitumstellung gehören so
    vollständig zu einem Tag.

    Mit ``rain_on`` (Einschaltsekunden eines Regen-Ein/Aus-Sensors je Stunde) zählt der Schnee einer Stunde höchstens so
    lange, wie der Sensor an war: Meldet der Wetterdienst Schnee, ohne dass etwas fällt, gibt das keinen Schneefalltag. Das
    ist je Stunde die obere Grenze der Überschneidung (Zustand und Sensor liegen meist im selben Teil der Stunde und eine
    Verzögerung des Anbieters von Minuten verschwindet so). Für Stunden vor ``rain_from`` (Beginn des Sensors im Archiv)
    gilt der Zustand allein."""
    days: dict[date, list[float]] = {}
    for start, states in hours.items():
        entry = days.setdefault(datetime.fromtimestamp(start, tz).date(), [0.0, 0.0])
        snow = 0.0
        for idx, seconds in states.items():
            if idx == unavailable_idx:
                continue
            entry[1] += seconds
            if idx in snow_idx:
                snow += seconds
        if rain_on is not None and start >= rain_from:
            snow = min(snow, rain_on.get(start, 0.0))
        entry[0] += snow
    return [{"date": day, "snow_s": values[0], "known_s": values[1]} for day, values in sorted(days.items())]


#: Ein Tag zählt als Tag mit Daten, wenn der Zustand mindestens so lange bekannt war (sonst nur mit Schnee).
SNOW_MIN_KNOWN_S = 18 * 3600.0


def _snow_seasoned(days: list[dict], min_snow_s: float) -> list[dict]:
    """Tage mit Daten und der Angabe, ob Schnee fiel: ``{"date", "snow"}``. Ein Tag mit genug Schnee zählt immer
    (der Beleg ist positiv), einer ohne nur, wenn der Zustand mindestens ``SNOW_MIN_KNOWN_S`` bekannt war."""
    out = []
    for entry in days:
        snow = entry["snow_s"] >= min_snow_s > 0
        if snow or entry["known_s"] >= SNOW_MIN_KNOWN_S:
            out.append({"date": entry["date"], "snow": snow})
    return out


def snow_season(day: date) -> int:
    """Startjahr der Saison, zu der ein Tag gehört: 1. Juli bis 30. Juni (2025/26 hat das Startjahr 2025)."""
    return day.year if day.month >= 7 else day.year - 1


def snow_kenntage(days: list[dict], min_snow_s: float) -> dict:
    """Schneefalltage je Jahr und Monat (Form wie ``sun_kenntage``): ``snow`` zählt Tage mit mindestens ``min_snow_s``
    Sekunden Schnee oder Schneeregen, ``days`` die Tage mit Daten (Grundlage für „n von m Tagen“)."""
    result: dict[int, dict[str, list[int]]] = {}
    for entry in _snow_seasoned(days, min_snow_s):
        year = result.setdefault(entry["date"].year, {"snow": [0] * 12, "days": [0] * 12})
        month = entry["date"].month - 1
        year["days"][month] += 1
        if entry["snow"]:
            year["snow"][month] += 1
    return {str(year): counts for year, counts in sorted(result.items())}


def snow_seasons(
    days: list[dict], min_snow_s: float, today: date, precip: dict[date, float] | None = None,
) -> list[dict]:
    """Je Saison (1. Juli bis 30. Juni), neueste zuerst: erster und letzter Schneefalltag, Zahl der Schneefalltage und
    der Tage mit Daten, längste Folge. ``running`` ist die Saison, in der ``today`` liegt; ohne Schnee sind ``first``
    und ``last`` None.

    Mit ``precip`` (Niederschlag je Tag) kommen ``precip`` (Summe an den Schneefalltagen, ganze Tage, also mit Regen vom
    selben Tag) und ``precip_days`` (Schneefalltage mit Wert) hinzu; fehlt der Wert an einem Schneefalltag, ist die
    Summe nur ein Mindestwert."""
    by_season: dict[int, list[dict]] = {}
    for entry in _snow_seasoned(days, min_snow_s):
        by_season.setdefault(snow_season(entry["date"]), []).append(entry)
    out = []
    for start_year, entries in sorted(by_season.items(), reverse=True):
        snowy = [entry for entry in entries if entry["snow"]]
        season = {
            "season": f"{start_year}/{(start_year + 1) % 100:02d}", "start_year": start_year,
            "first": snowy[0]["date"].isoformat() if snowy else None,
            "last": snowy[-1]["date"].isoformat() if snowy else None,
            "snow_days": len(snowy), "days": len(entries),
            "longest": _longest_run(entries, lambda entry: entry["snow"]),
            "running": snow_season(today) == start_year,
        }
        if precip is not None:
            with_value = [entry["date"] for entry in snowy if entry["date"] in precip]
            season["precip"] = round(sum(precip[day] for day in with_value), 2) if with_value else None
            season["precip_days"] = len(with_value)
        out.append(season)
    return out


def snow_records(days: list[dict], min_snow_s: float, today: date) -> dict | None:
    """Rekorde des Schnees: längste Folge von Schneefalltagen (``ongoing``, wenn sie gestern endet), frühester erster
    und spätester letzter Schnee einer Saison (gemessen am Kalender ab dem 1. Juli; der letzte Schnee der laufenden
    Saison steht noch nicht fest und zählt nicht). None ohne einen Schneefalltag."""
    seasons = [season for season in snow_seasons(days, min_snow_s, today) if season["first"]]
    if not seasons:
        return None

    def offset(season: dict, key: str) -> int:
        return (date.fromisoformat(season[key]) - date(season["start_year"], 7, 1)).days

    def pick(season: dict, key: str) -> dict:
        return {"season": season["season"], "date": season[key]}

    out: dict = {}
    streaks = [season["longest"] for season in seasons if season["longest"]]
    best = max(streaks, key=lambda run: (run["value"], -date.fromisoformat(run["date"]).toordinal()))
    out["longest_snow_streak"] = {
        **best, "ongoing": best["end"] == (today - timedelta(days=1)).isoformat(),
    }
    earliest = min(seasons, key=lambda season: (offset(season, "first"), season["start_year"]))
    out["earliest_first_snow"] = pick(earliest, "first")
    finished = [season for season in seasons if not season["running"]]
    if finished:
        latest = max(finished, key=lambda season: (offset(season, "last"), -season["start_year"]))
        out["latest_last_snow"] = pick(latest, "last")
    return out


LEAP_SLOTS = 366  # Plätze der Jahr×Tag-Matrix: ein Schaltjahr, damit der 29.02. eine eigene Spalte hat


def matrix_slot(day: date) -> int:
    """Spalte 0..365 in der Jahr×Tag-Matrix (Bezugsjahr 2024, der 29.02. hat Platz 59)."""
    return date(2024, day.month, day.day).timetuple().tm_yday - 1


def matrix(
    points: list[DailyPoint], tz: ZoneInfo, today: date, field: str, scale: float = 1.0,
    archive_start: date | None = None, dry_fill: bool = False, require_coverage: bool = True,
) -> dict:
    """Jahr×Tag-Matrix: eine Zeile je Jahr (neuestes oben), eine Spalte je Kalendertag.

    field: Feld des Tageswerts (``value``, ``min_value``, ``max_value``). ``cells`` sind
    ``[Spalte, Zeile, Wert]``. ``missing`` sind Tage zwischen Archivbeginn und gestern ohne Wert
    (grau gezeichnet, nie als 0); Tage vor dem Archiv und in der Zukunft bleiben leer.
    dry_fill (Regensensor ein/aus): ein Tag ohne Zeile ist trocken (0), nicht fehlend.
    Der laufende Tag fehlt immer, sein Wert wandert noch."""
    values: dict[date, float] = {}
    for point in points:
        day = day_of(point, tz)
        raw = getattr(point, field)
        if day >= today or raw is None or (require_coverage and not point.covered):
            continue
        values[day] = raw * scale
    first = archive_start or (min(values) if values else None)
    if first is None:
        return {"years": [], "cells": [], "missing": [], "min": None, "max": None}
    years = list(range(today.year, first.year - 1, -1))
    cells: list[list[float]] = []
    missing: list[list[int]] = []
    for row, year in enumerate(years):
        day = max(date(year, 1, 1), first)
        stop = min(date(year, 12, 31), today - timedelta(days=1))
        while day <= stop:
            value = values.get(day)
            if value is None and dry_fill:
                value = 0.0
            if value is None:
                missing.append([matrix_slot(day), row])
            else:
                cells.append([matrix_slot(day), row, round(value, 2)])
            day += timedelta(days=1)
    numbers = [cell[2] for cell in cells]
    return {
        "years": years, "cells": cells, "missing": missing,
        "min": min(numbers) if numbers else None, "max": max(numbers) if numbers else None,
    }


# -- Heizen (Phase 3) ---------------------------------------------------------------------------

HEATING_MONTHS = (10, 11, 12, 1, 2, 3, 4)  # Heizperiode fest vom 1. Oktober bis 30. April


def heating_days(
    temperature: list[DailyPoint], counters: list[list[DailyPoint]], scales: list[float],
    tz: ZoneInfo, today: date,
) -> list[list]:
    """Tage der Heizperiode für das Streudiagramm und die Gradtagzahl: ``[Datum, Tages-Ø, [kWh je Zähler]]``.

    Gezählt wird nur ein abgeschlossener Tag (nicht heute) in den Monaten Oktober bis April mit
    ausreichender Temperaturabdeckung und mindestens einem Zähler mit Wert. Ein Zähler ohne Zeile an
    einem solchen Tag steuert 0 bei (er hat nichts gemessen); fehlt jeder Zähler, fehlt der Tag.
    ``scales`` rechnet die Zählereinheit in kWh um (Wh: 0,001, MWh: 1000)."""
    kwh: list[dict[date, float]] = [
        {day_of(point, tz): (point.value or 0.0) * scale for point in series}
        for series, scale in zip(counters, scales, strict=True)
    ]
    days: list[list] = []
    for point in temperature:
        day = day_of(point, tz)
        if day >= today or day.month not in HEATING_MONTHS or not point.covered or point.value is None:
            continue
        per_counter = [values.get(day) for values in kwh]
        if all(value is None for value in per_counter):
            continue
        days.append([day.isoformat(), round(point.value, 2), [round(v or 0.0, 3) for v in per_counter]])
    return days


def heating_readings(
    temperature: list[DailyPoint], counter: list[DailyPoint], scale: float, tz: ZoneInfo, today: date,
    late: set[date] | frozenset[date] = frozenset(),
) -> list[list]:
    """Ablesezeiträume eines von Hand abgelesenen Heizzählers als Zeilen für den Reiter Heizen:
    ``[Stichtag, Ø °C, [kWh], [Tages-Ø je Tag], [von, bis, Tage]]``.

    Ein Zählertag mit Verbrauch über 0 ist eine Ablesung. Sie deckt die Tage vom Tag der vorigen Ablesung bis zum Tag
    davor ab (die Ablesung vom 1.12. also den 1.11. bis 30.11.). Zeilen mit 0 (gleicher Stand, etwa nach einem Neustart)
    sind keine Ablesung, ihr Zeitraum läuft weiter. Die erste Zeile setzt nur den Anfang.

    ``late`` sind Ablesetage, an denen erst ab Mittag abgelesen wurde (aus den Rohwerten, Issue 67: CSV-Historie mit Stand
    am Monatsletzten um 23:59). Ein solcher Tag gehört noch zu seinem Zeitraum, der nächste beginnt am Folgetag; sonst
    verschob sich jeder Zeitraum um einen Tag. Ohne Rohwerte bleibt es bei der Regel oben.

    Gezählt werden die Tage des Zeitraums in der Heizperiode mit ausreichend Temperaturwerten; der Verbrauch wird
    anteilig nach diesen Tagen gekürzt (Zeitraum über den 30.4. hinaus, Lücken der Außentemperatur). Der Stichtag ist
    der 15. des Monats mit den meisten dieser Tage: Darüber ordnet der Browser den Zeitraum Monat, Heizperiode und
    „gleicher Zeitraum“ zu, ohne den Verbrauch auf Tage zu verteilen. Ein Zeitraum ohne solche Tage fällt weg."""
    temps = {day_of(point, tz): point.value for point in temperature if point.covered and point.value is not None}
    rows: list[list] = []
    start: date | None = None
    for point in sorted(counter, key=lambda p: p.day_start):
        day = day_of(point, tz)
        if day > today:
            break
        value = (point.value or 0.0) * scale
        if start is None:
            start = day + timedelta(days=1) if day in late else day
            continue
        if value <= 0:
            continue
        end = day if day in late else day - timedelta(days=1)
        total = (end - start).days + 1
        inside = [
            (start + timedelta(days=i), temps[start + timedelta(days=i)])
            for i in range(total)
            if (start + timedelta(days=i)).month in HEATING_MONTHS and (start + timedelta(days=i)) in temps
        ]
        if total > 0 and inside:
            months: dict[tuple[int, int], int] = {}
            for d, _t in inside:
                months[(d.year, d.month)] = months.get((d.year, d.month), 0) + 1
            year, month = max(months, key=lambda key: (months[key], key))
            values = [t for _d, t in inside]
            rows.append([
                date(year, month, 15).isoformat(), round(sum(values) / len(values), 2),
                [round(value * len(inside) / total, 3)], [round(t, 2) for t in values],
                [start.isoformat(), end.isoformat(), total],
            ])
        start = end + timedelta(days=1)
    return rows


def heating_flow_days(
    temperature: list[DailyPoint], flow: list[DailyPoint], tz: ZoneInfo, today: date,
) -> list[list]:
    """Tage der Heizperiode für die Heizkurve: ``[Datum, Tages-Ø Außentemperatur, Tages-Ø Vorlauf]``.

    Dieselben Tage wie in :func:`heating_days` (abgeschlossen, Oktober bis April, Außentemperatur ausreichend
    abgedeckt), dazu ein Vorlauf-Tagesmittel mit ausreichender Abdeckung. Der Tages-Ø ist verwässert, wenn die
    Heizung zeitweise steht oder Warmwasser bereitet; die Kurve wird dann flacher."""
    flow_by_day = {day_of(point, tz): point for point in flow if point.covered and point.value is not None}
    days: list[list] = []
    for point in temperature:
        day = day_of(point, tz)
        if day >= today or day.month not in HEATING_MONTHS or not point.covered or point.value is None:
            continue
        flow_point = flow_by_day.get(day)
        if flow_point is None:
            continue
        days.append([day.isoformat(), round(point.value, 2), round(flow_point.value, 2)])
    return days
