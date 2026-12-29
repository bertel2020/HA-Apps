"""Diagrammtypen gespeicherter Charts und der Entitätsseite.

Aus main.py herausgelöst: reine Regeln ohne Zugriff auf die App oder den Index —
sie bekommen die Aggregationstypen der Entitäten übergeben. Gespeichert ist je
Chart ein Typ aus CHART_EDITOR_CHART_TYPES, gezeichnet wird, was
effective_chart_type() daraus macht.
"""

from __future__ import annotations

import re

from .i18n import N_, tr
from .limits import BUCKET_SECONDS, MAX_BUCKET_POINTS, MAX_CHART_BUCKET_POINTS

# "timeline" nur clientseitig erzwingbar, wenn tatsächlich alle Serien
# Schalter oder Zustände sind (siehe allSwitch-Getter in chart_editor.js) — hier nur
# generell als gültiger Wert zugelassen, dieselbe Konvention wie
# ENTITY_CHART_TYPES unten. "donut" ist die dritte, chart-weite
# Darstellungsart (Optionen-Menü, "Darstellungsart") — ein Anteil je Serie
# statt eines Zeitverlaufs, siehe chart_editor.js renderDonut().
# "shares"/"changes": Anteile bzw. Wechsel je Zustands-Entität als gestapelte
# Balken (nur Charts aus lauter Zuständen), siehe state-entities.js barPanels().
# "heatmap": Zeit je Zustand nach Wochentag und Stunde, ebenfalls nur für
# Zustände und erst ab dem Zeitraum Monat, siehe state-entities.js heatmapPanels().
CHART_EDITOR_CHART_TYPES = {"auto", "bar", "timeline", "donut", "shares", "changes", "heatmap"}

# Anteile, Wechsel und Heatmap: die Darstellungen, die es nur für Zustände gibt.
STATE_VIEW_CHART_TYPES = ("shares", "changes", "heatmap")

# Entitätsseite (entity_detail.html): zusätzlich "line"/"bar" als ausdrückliche Wahl.
ENTITY_CHART_TYPES = {"auto", "line", "bar", "timeline"}

# Kennung -> Beschriftung. Die Kennung ist die Grundform, nicht das Label: sie
# trägt auf /charts zusätzlich die Kachel-Klasse für den Kopfstreifen je Typ
# (siehe .is-typ-* in pages/charts.css). Aus dem zusammengesetzten Label
# "Linie + Balken" im Template eine Klasse abzuleiten wäre der umgekehrte,
# brüchige Weg.
CHART_TYPE_LABELS = {
    "zeitstrahl": N_("Zeitstrahl"),
    "linie": N_("Linie"),
    "balken": N_("Balken"),
    "gemischt": N_("Linie + Balken"),
    "donut": N_("Donut"),
    "anteile": N_("Anteile"),
    "wechsel": N_("Wechsel"),
    "heatmap": N_("Heatmap"),
}


def effective_chart_type(chart: dict, aggregation_types: dict[str, str]) -> str:
    """Löst "auto" zum tatsächlich gezeichneten Typ auf: Besteht das Chart nur
    aus Schaltern und Zuständen, ist der Zeitstrahl der Standard. "bar" ist die gespeicherte
    ausdrückliche Wahl "kein Zeitstrahl" (der Editor schreibt es, sobald ein
    reines Schalter-Chart den Zeitstrahl abwählt) und bleibt hier unverändert —
    sonst würde "auto" diese Wahl beim nächsten Laden wieder überstimmen."""
    stored = chart["chart_type"]
    # Anteile/Wechsel gibt es nur für Charts aus lauter Zuständen; ein Chart, in
    # das später etwas anderes kam, wird wie "auto" behandelt, statt Zahlen als
    # Zustandsbalken zu zeichnen.
    if stored in STATE_VIEW_CHART_TYPES and not all(aggregation_types.get(e) == "state" for e in chart["entity_ids"]):
        stored = "auto"
    ids = chart["entity_ids"]
    # Mehrere Bereiche teilen sich eine Zeitachse mit Werten: Schalter bleiben dort beim Zeitverlauf (wie load() in chart_editor.js).
    if len((chart.get("chart_areas") or {}).get("areas") or []) > 1 and any(aggregation_types.get(e) != "state" for e in ids):
        return stored
    # Nur Zustände und nichts gewählt: "auto" bleibt, die Ansicht hängt vom
    # Zeitraum ab (Zeitstrahl bis zur Woche, danach Anteile — Editor und Kachel
    # entscheiden das selbst, state-entities.js defaultMode()).
    if stored == "auto" and ids and all(aggregation_types.get(e) == "state" for e in ids):
        return "auto"
    if stored == "auto" and ids and all(
        aggregation_types.get(e) in ("switch", "state") for e in ids
    ):
        return "timeline"
    # Zustände gibt es sonst nur als Zeitstrahl oder Donut (chart_editor.js load()).
    if stored not in ("donut", *STATE_VIEW_CHART_TYPES) and any(aggregation_types.get(e) == "state" for e in chart["entity_ids"]) and all(
        aggregation_types.get(e) in ("switch", "state") for e in chart["entity_ids"]
    ):
        return "timeline"
    return stored


def chart_type_key(chart: dict, aggregation_types: dict[str, str]) -> str:
    """Wie das Chart tatsächlich gezeichnet wird, für die Übersichtskachel.

    Gespeichert ist "auto", "timeline" oder "donut" — bei "auto" entscheidet
    der Aggregationstyp JEDER Entität einzeln (Zähler/Schalter → Balken, sonst
    Linie, dieselbe Regel wie _resolved_chart_type() in storage/query.py).
    Ein Chart kann deshalb beides zugleich enthalten. Ein Chart ohne
    Entitäten hat keinen Typ — leere Kennung, Kachel ohne Streifen."""
    chart_type = effective_chart_type(chart, aggregation_types)
    if chart_type == "timeline" or (
        chart_type == "auto" and chart["entity_ids"] and all(aggregation_types.get(e) == "state" for e in chart["entity_ids"])
    ):
        return "zeitstrahl"
    if chart_type == "donut":
        return "donut"
    if chart_type in STATE_VIEW_CHART_TYPES:
        return {"shares": "anteile", "changes": "wechsel", "heatmap": "heatmap"}[chart_type]
    vorhanden = {
        "balken" if aggregation_types.get(entity_id) in ("counter", "switch") else "linie"
        for entity_id in chart["entity_ids"]
    }
    return "gemischt" if len(vorhanden) > 1 else next(iter(vorhanden), "")


def chart_type_label(chart: dict, aggregation_types: dict[str, str]) -> str:
    return CHART_TYPE_LABELS.get(chart_type_key(chart, aggregation_types), "")


_FLAGS = ("show_points", "show_values", "dynamic_y_axis", "average_line", "chart_stats", "area_fill")


def editor_display_prefill(params, metrics: set[str], styles: set[str], decimals: set[str]) -> dict:
    """Darstellungsoptionen, die "Als Chart speichern" von der Entitätsseite in
    den Editor mitgibt. Nur gültige Werte kommen durch: ein fehlender oder
    kaputter Parameter lässt den Editor bei seinem Standard, statt die Seite
    mit 400 abzulehnen — der Link ist nur eine Vorbelegung."""
    out: dict = {}
    if params.get("chart_type") in CHART_EDITOR_CHART_TYPES:
        out["chart_type"] = params["chart_type"]
    if params.get("decimals") in decimals:
        out["decimals"] = params["decimals"]
    if params.get("legend_style") in styles:
        out["legend_style"] = params["legend_style"]
    if params.get("legend_size") in ("normal", "small"):
        out["legend_size"] = params["legend_size"]
    if params.get("average_style") in ("flat", "rolling", "rolling_only"):
        out["average_style"] = params["average_style"]
    chosen = [m for m in params.get("legend_metrics", "").split(",") if m in metrics]
    if chosen:
        out["legend_metrics"] = chosen
    for flag in _FLAGS:
        if params.get(flag) in ("true", "false"):
            out[flag] = params[flag] == "true"
    # Gezeichneter Zustand der Heatmap von der Entitätsseite (nur für diese Entität).
    entity_id = params.get("entity_id", "")
    out["heatmap_states"] = heatmap_states_clean({entity_id: params.get("heatmap_state", "")}, [entity_id])
    return out


# Länge eines Zustandstextes, wie ihn Home Assistant liefert (255 Zeichen
# Zustandslänge) — darüber ist es kein Zustand.
_HEATMAP_STATE_MAX_LENGTH = 255


def heatmap_states_clean(value: dict | None, entity_ids: list[str]) -> dict[str, str]:
    """Gezeichneter Zustand je Entität der Heatmap (saved_charts.heatmap_states).

    Nur Einträge zu Entitäten, die im Chart stehen, mit nichtleerem Text: ein
    Eintrag ohne Entsprechung bliebe sonst stumm mitgespeichert, bis die
    Entität irgendwann wieder auftaucht. Kein Fehler bei Unpassendem — die
    Heatmap fällt dann auf ihre Vorbelegung zurück, es geht nichts verloren."""
    allowed = set(entity_ids)
    return {
        entity_id: text
        for entity_id, text in (value or {}).items()
        if entity_id in allowed and isinstance(text, str) and 0 < len(text) <= _HEATMAP_STATE_MAX_LENGTH
    }


# Palettenfarben --chart-1 … --chart-8 (siehe app.css); mit Absicht 8, nicht
# aus dem CSS gelesen — die Zahl steht auch in PALETTE (dashboard-tiles.js).
_PALETTE_SIZE = 8
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


#: „Fläche“ ist eine Linie mit Füllung: nur die Anzeige kennt sie.
SERIES_STYLE_KINDS = ("bar", "line", "area")
#: Was die Abfrage je Serie kennt (``kinds`` von /api/query-multi): Zeitabschnitte oder Punkte.
SERIES_QUERY_KINDS = ("bar", "line")


def query_kind(kind: str) -> str:
    """Darstellung je Serie als Wert für die Abfrage, wie queryKind() in static/js/chart-tile-render.js."""
    return "line" if kind == "area" else kind


#: Aggregationsarten, für die „Darstellung“ je Serie gilt: Schalter bleiben Balken, Zustände haben ihren Zeitstrahl.
SERIES_STYLE_TYPES = ("counter", "standard")
#: Schalter: Anzeige der Einschaltungen (ROADMAP 1.74), siehe switch_counts.py. Ohne Eintrag gilt der Anzeigemodus der Entität; "duration" ist die ausdrückliche Wahl gegen einen anderen Standard.
SERIES_STYLE_METRICS = ("duration", "count", "both")


def series_style_clean(value: dict | None, entity_ids: list[str], aggregation_types: dict[str, str] | None = None) -> dict:
    """Darstellung je Serie (saved_charts.series_style).

    Form: ``{entity_id: {"kind": "bar" | "line" | "area", "axis": "own", "metric": "count" | "both", "legend": False}}``. Alle Schlüssel sind optional: fehlt ``kind``,
    gilt die Entitätsart (Zähler Balken, Messwert Linie), fehlt ``axis``, teilt die Serie die Achse ihrer Einheit.
    ``legend: False`` nimmt die Serie aus der Legende (Zeile und Kennzahlen), gezeichnet wird sie weiter; es gilt für
    jede Entitätsart, ``kind`` und ``axis`` nur für Zähler und Messwerte.
    ``axis`` gilt nur für Linien, bleibt aber gespeichert, wenn die Serie wieder Balken wird. Entitäten außerhalb des
    Charts, unbekannte Schlüssel oder Werte und (mit ``aggregation_types``) Schalter und Zustände fallen still weg;
    ein leerer Eintrag ebenso."""
    allowed = set(entity_ids)
    out: dict[str, dict[str, str | bool]] = {}
    for entity_id, style in (value if isinstance(value, dict) else {}).items():
        if entity_id not in allowed or not isinstance(style, dict):
            continue
        styleable = aggregation_types is None or aggregation_types.get(entity_id) in SERIES_STYLE_TYPES
        clean: dict[str, str | bool] = {}
        if styleable and style.get("kind") in SERIES_STYLE_KINDS:
            clean["kind"] = style["kind"]
        if styleable and style.get("axis") == "own":
            clean["axis"] = "own"
        if style.get("metric") in SERIES_STYLE_METRICS and (aggregation_types is None or aggregation_types.get(entity_id) == "switch"):
            clean["metric"] = style["metric"]
        if style.get("legend") is False:
            clean["legend"] = False
        if clean:
            out[entity_id] = clean
    return out


def stack_groups_clean(value: dict | None, entity_ids: list[str]) -> dict:
    """Stapel eines Charts (saved_charts.stack_groups).

    Form: ``{"groups": [{"id": "g1", "name": "Geräte"}], "members": {entity_id: "g1"}}``.
    Mitglieder fremder Entitäten, unbekannte Stapel, doppelte Namen-IDs und leere Stapel
    fallen still weg. Stapel mit nur einem Mitglied bleiben stehen (sie wirken wie ein
    Einzelbalken, der Nutzer kann ihnen weitere Einträge zuordnen). Ohne gültigen
    Stapel kommt ``{}`` zurück: dann gilt wie bisher ein einziger Stapel je Achse."""
    allowed = set(entity_ids)
    raw = value if isinstance(value, dict) else {}
    groups: list[dict[str, str]] = []
    seen: set[str] = set()
    for group in raw.get("groups") or []:
        if not isinstance(group, dict):
            continue
        gid = group.get("id")
        if not isinstance(gid, str) or not re.fullmatch(r"g[0-9]{1,3}", gid) or gid in seen:
            continue
        name = group.get("name")
        name = name.strip()[:60] if isinstance(name, str) else ""
        seen.add(gid)
        groups.append({"id": gid, "name": name})
    members = {
        entity_id: gid for entity_id, gid in (raw.get("members") or {}).items()
        if entity_id in allowed and isinstance(gid, str) and gid in seen
    }
    used = set(members.values())
    groups = [g for g in groups if g["id"] in used]
    return {"groups": groups, "members": members} if groups else {}


#: Bereiche eines Charts: höchstens so viele, Titel höchstens so lang, Höhe klein/mittel/groß.
CHART_AREAS_MAX = 8
CHART_AREA_HEIGHTS = ("s", "m", "l")
_CHART_AREA_TITLE_MAX = 60
_CHART_AREA_ID = re.compile(r"a[1-9][0-9]{0,2}")


def chart_areas_clean(value: object, entity_ids: list[str], *, drop_empty: bool = False) -> dict:
    """Bereiche eines Charts (saved_charts.chart_areas): Zeichenflächen untereinander mit einer Zeitachse.

    Form: ``{"areas": [{"id": "a1", "title": "Temperatur", "height": "m"}], "members": {entity_id: "a1"}}``.
    Die Reihenfolge der Liste ist die Reihenfolge im Chart. Jede Serie wird ausdrücklich zugeordnet, ohne
    gültige Angabe dem ersten Bereich: So verschiebt sich später nichts, wenn der erste aufgelöst wird.
    Fremde Entitäten, ungültige und doppelte IDs, unbekannte Schlüssel und alles ab dem neunten Bereich
    fallen still weg; eine unbekannte Höhe wird mittel.

    Anders als bei stack_groups_clean() zählt „ohne Eintrag“ nicht als leer. Wirklich leere Bereiche
    entfernt nur ``drop_empty`` (beim Speichern), nach der Zuordnung. Unter zwei Bereichen kommt ``{}``
    zurück: dann ist es ein normales Chart.

    ``"bucket"`` ist die feste Gruppierung: „raw“ oder Sekunden aus BUCKET_SECONDS. Der Schlüssel fehlt bei
    „Automatisch“ und bei allem Ungültigen."""
    raw = value if isinstance(value, dict) else {}
    raw_areas, raw_members = raw.get("areas"), raw.get("members")
    areas: list[dict[str, str]] = []
    seen: set[str] = set()
    for area in raw_areas if isinstance(raw_areas, list) else []:
        aid = area.get("id") if isinstance(area, dict) else None
        if not isinstance(aid, str) or not _CHART_AREA_ID.fullmatch(aid) or aid in seen:
            continue
        title, height = area.get("title"), area.get("height")
        seen.add(aid)
        areas.append({
            "id": aid,
            "title": title.strip()[:_CHART_AREA_TITLE_MAX] if isinstance(title, str) else "",
            "height": height if height in CHART_AREA_HEIGHTS else "m",
        })
        if len(areas) == CHART_AREAS_MAX:
            break
    if len(areas) < 2:
        return {}
    wanted = raw_members if isinstance(raw_members, dict) else {}
    members: dict[str, str] = {}
    for entity_id in entity_ids:
        aid = wanted.get(entity_id)
        members[entity_id] = aid if isinstance(aid, str) and aid in seen else areas[0]["id"]
    if drop_empty:
        used = set(members.values())
        areas = [a for a in areas if a["id"] in used]
    if len(areas) < 2:
        return {}
    bucket = raw.get("bucket")
    fixed = bucket == "raw" or (type(bucket) is int and bucket in BUCKET_SECONDS)
    return {"areas": areas, "members": members, **({"bucket": bucket} if fixed else {})}


#: Längster Fall je Zeitraum in Sekunden, wie RANGE_SECONDS in static/js/chart-areas.js.
_RANGE_SECONDS = {"hour": 3600, "day": 86400, "week": 7 * 86400, "month": 31 * 86400, "year": 366 * 86400, "decade": 3653 * 86400}


def chart_grouping(chart: dict, chart_type: str, range_key: str, series: int, compare: bool) -> str | None:
    """Wirksame feste Gruppierung eines Charts als Wert für ``bucket`` von /api/query-multi, None = „Automatisch“.

    Dieselbe Regel wie groupingOf() in static/js/chart-tile-render.js, sonst passten auf der Karte Daten und Balkenbreite
    nicht zusammen. Eine für den Zeitraum zu feine Stufe gilt als „Automatisch“ (ChartAreas.groupingLock())."""
    step = (chart.get("chart_areas") or {}).get("bucket")
    if step is None or compare or chart.get("resolution_preset") == "full" or chart_type in ("timeline", "donut", *STATE_VIEW_CHART_TYPES):
        return None
    if step == "raw":
        return "raw" if range_key in ("hour", "day", "week") else None
    points = _RANGE_SECONDS[range_key] // step
    return None if points > MAX_BUCKET_POINTS or points * series > MAX_CHART_BUCKET_POINTS else str(step)


#: Optionen, die nicht neben mehreren Bereichen gehen, mit ihrem Namen in der Oberfläche. Kennungen wie in
#: ChartAreas.conflicts() (static/js/chart-areas.js); „full“ und „states“ haben eigene Texte.
_AREA_OPTION_NAMES = {
    "longterm": N_("Langzeit"), "yearsCompare": N_("Vorjahr mit Laufsumme oder Soll"), "horizontal": N_("Horizontal"),
    "timeline": N_("Zeitstrahl"), "donut": N_("Donut"),
}
#: Name der Auflösung „Voll“ in der Auswahl des Editors (RESOLUTION_LABELS in chart_editor.js).
_FULL_RESOLUTION_NAMES = {"day": N_("Tag"), "week": N_("Woche"), "month": N_("Monat"), "year": N_("Jahr")}


def chart_area_conflicts(chart: dict, aggregation_types: dict[str, str]) -> list[str]:
    """Eingeschaltete Optionen, die sich mit mehreren Bereichen nicht vertragen, als Kennungen.

    Gleiche Regel wie ChartAreas.conflicts() im Editor, sonst lehnte der Server ein Chart ab, das der Editor
    erlaubt. Es zählt, was wirkt: „Horizontal“ nur bei der Auflösung „Voll“, nur sichtbare Serien."""
    ids = [e for e in dict.fromkeys(chart["entity_ids"]) if e not in chart["hidden_entity_ids"]]
    known = {aggregation_types[e] for e in ids if e in aggregation_types}
    full = chart["resolution_preset"] == "full"
    compare = chart["compare_settings"] if chart["compare_settings"].get("compare") else {}
    longterm = compare.get("mode") == "longterm"
    active = {
        "longterm": longterm,
        # Monatspaare statt einer Zeitachse; „Vorjahr“ gibt es beim Zeitraum Jahr nur als Vorperiode.
        "yearsCompare": bool(compare) and not longterm and chart["range_key"] == "year"
        and (bool(compare.get("cumsum")) or compare.get("target") in ids),
        "horizontal": chart["horizontal"] and full,
        "full": full,
        "states": known == {"state"},  # neben anderen Serien fallen Zustände im Editor heraus
        chart["chart_type"]: chart["chart_type"] in ("timeline", "donut", *STATE_VIEW_CHART_TYPES),
    }
    return [option for option, on in active.items() if on]


def chart_areas_problem(chart: dict, aggregation_types: dict[str, str]) -> str | None:
    """Meldung, wenn ein Chart mit mehreren Bereichen eine unverträgliche Option trägt, sonst None."""
    if not chart_areas_clean(chart["chart_areas"], chart["entity_ids"], drop_empty=True):
        return None
    conflicts = chart_area_conflicts(chart, aggregation_types)
    if not conflicts:
        return None
    if "states" in conflicts:
        return tr("Zustände lassen sich nicht auf mehrere Bereiche aufteilen.")
    names = [
        tr("Auflösung „{name}“", name=_FULL_RESOLUTION_NAMES.get(chart["range_key"], N_("Voll"))) if option == "full"
        else tr(_AREA_OPTION_NAMES[option])
        for option in conflicts if option == "full" or option in _AREA_OPTION_NAMES
    ]
    return tr("Nicht zusammen mit mehreren Bereichen: {options}. Bitte ausschalten oder die Bereiche auflösen.", options=", ".join(names))


def series_colors_clean(value: dict | None, entity_ids: list[str]) -> dict[str, str]:
    """Eigene Serienfarbe je Entität (saved_charts.series_colors).

    Erlaubt sind "palette:N" (N = 0…7, themefähig) und "#rrggbb" (fest).
    Einträge zu Entitäten, die nicht im Chart stehen, und Unpassendes fallen
    still weg — die Serie nimmt dann wieder die Palettenfarbe nach Position."""
    allowed = set(entity_ids)
    out: dict[str, str] = {}
    for entity_id, color in (value or {}).items():
        if entity_id not in allowed or not isinstance(color, str):
            continue
        if color.startswith("palette:") and color[8:].isdigit() and int(color[8:]) < _PALETTE_SIZE:
            out[entity_id] = color
        elif _HEX_COLOR.match(color):
            out[entity_id] = color.lower()
    return out


#: Schwellen je Serie (ROADMAP 1.80): höchstens so viele je Serie.
THRESHOLDS_MAX = 6
#: Linienart einer Schwelle; "dashed" ist der Standard und wird nicht gespeichert.
THRESHOLD_LINES = ("dashed", "dotted", "solid", "none")
_THRESHOLD_LABEL_MAX = 12


def _palette_color(value: object) -> str | None:
    """"palette:N" (N = 0…7) oder None: Schwellen nehmen nur Palettenfarben, damit sie mit dem Theme mitgehen."""
    if isinstance(value, str) and value.startswith("palette:") and value[8:].isdigit() and int(value[8:]) < _PALETTE_SIZE:
        return value
    return None


def thresholds_clean(value: dict | None, entity_ids: list[str], aggregation_types: dict[str, str] | None = None) -> dict:
    """Schwellen je Serie (saved_charts.thresholds, ROADMAP 1.80).

    Form: ``{entity_id: {"items": [{"value": 20.5, "color": "palette:2", "line": "dotted", "label": "Ziel",
    "band": True, "hidden": True}], "above": "palette:2", "curve": True}}``.

    - ``value`` ist eine endliche Zahl in der Einheit der Serie; doppelte Werte fallen weg (der erste bleibt).
    - ``color`` ist eine Palettenfarbe; fehlt sie oder passt sie nicht, gilt ``palette:7``.
    - ``line`` fehlt bei „gestrichelt“; ``label`` ist höchstens 12 Zeichen lang (ohne ``{}``, die ECharts als
      Platzhalter liest); ``band`` färbt den Bereich bis zur nächst niedrigeren Schwelle in ``color``;
      ``hidden`` blendet die Schwelle aus, sie bleibt gespeichert.
    - ``above`` färbt den Bereich über der höchsten Schwelle, ``curve`` zeichnet die Kurve je Wertebereich in
      der Farbe der Schwelle darüber.

    Höchstens sechs Schwellen je Serie, gespeichert absteigend nach Wert (so stehen sie auch im Editor).
    Nur Zähler und Messwerte; Entitäten außerhalb des Charts, (mit ``aggregation_types``) Schalter und
    Zustände, Unpassendes und leere Einträge fallen still weg."""
    allowed = set(entity_ids)
    out: dict[str, dict] = {}
    for entity_id, cfg in (value if isinstance(value, dict) else {}).items():
        if entity_id not in allowed or not isinstance(cfg, dict):
            continue
        if aggregation_types is not None and aggregation_types.get(entity_id) not in SERIES_STYLE_TYPES:
            continue
        items: list[dict] = []
        seen: set[float] = set()
        for item in cfg.get("items") or []:
            if not isinstance(item, dict) or len(items) >= THRESHOLDS_MAX:
                continue
            number = item.get("value")
            if isinstance(number, bool) or not isinstance(number, (int, float)) or number != number or number in (float("inf"), float("-inf")):
                continue
            number = float(number)
            if number in seen:
                continue
            seen.add(number)
            clean: dict = {"value": number, "color": _palette_color(item.get("color")) or f"palette:{_PALETTE_SIZE - 1}"}
            if item.get("line") in THRESHOLD_LINES and item["line"] != "dashed":
                clean["line"] = item["line"]
            label = item.get("label")
            if isinstance(label, str):
                label = re.sub(r"[{}]", "", label).strip()[:_THRESHOLD_LABEL_MAX]
                if label:
                    clean["label"] = label
            if item.get("band") is True:
                clean["band"] = True
            if item.get("hidden") is True:
                clean["hidden"] = True
            items.append(clean)
        if not items:
            continue
        items.sort(key=lambda t: t["value"], reverse=True)
        entry: dict = {"items": items}
        above = _palette_color(cfg.get("above"))
        if above:
            entry["above"] = above
        if cfg.get("curve") is True:
            entry["curve"] = True
        out[entity_id] = entry
    return out
