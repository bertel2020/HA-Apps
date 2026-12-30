"""Zoom im Entitäts-Chart (dataZoom).

Der Zoom ist eine Lupe INNERHALB des geladenen Zeitraums, kein zweiter Weg,
den Zeitraum zu wechseln: `entity_detail.js` nagelt die x-Achse hart auf das
Abfragefenster fest (min/max aus windowStart/periodEnd), der Zoom wählt nur
einen Ausschnitt darin. Deshalb gibt es dazu weder eine Serveranfrage noch
einen URL- oder Optionszustand. Eine Ausnahme ist das Nachladen feinerer
Werte für den gezeigten Ausschnitt (zoom-refine.js, Roadmap 1.100; Tests unten
und in test_zoom_refine_js.py): die Zoom-Zusagen bleiben, nur die Daten der
Hauptserien wechseln.

Die Zusagen hier sind fast alle über die *Konfiguration*, nicht über die
Optik — und das mit Absicht: die Voreinstellungen von ECharts sind an jeder
einzelnen dieser Stellen die falschen, und wer sie versehentlich
zurückdreht, merkt es an keinem Test, der nur prüft, dass irgendein
dataZoom existiert.
"""

import json
import shutil
import subprocess

import pytest

from _paths import APP, page_text, template_text

# Der Zoom-Kern steht seit Roadmap 1.98 in static/js/chart-zoom.js (gemeinsam für
# Entitätsseite und, geplant, Chart-Seite); die Zusagen gelten für beides zusammen.
ZOOM_JS = (APP / "static/js/chart-zoom.js").read_text(encoding="utf-8")
# Der Kern steht vorn: Tests, die ab einer Stelle der Seite aufteilen, sehen ihn dann nicht.
ENTITY = ZOOM_JS + "\n" + page_text("entity_detail.html")
EDITOR = page_text("chart_editor.html")
ENERGIE = page_text("energiedashboard.html")
STATISTIK = page_text("statistik.html")
DASHBOARD = (APP / "static/js/dashboard-tiles.js").read_text(encoding="utf-8")
CHART_EDITOR_JS = (APP / "static/js/pages/chart_editor.js").read_text(encoding="utf-8")
APP_CSS = (APP / "static/css/app.css").read_text(encoding="utf-8")


def test_the_wheel_alone_still_scrolls_the_page() -> None:
    """Die wichtigste Zusage des ganzen Features.

    `zoomOnMouseWheel: true` (die naheliegende Fassung) lässt den Chart das
    Scrollrad kapern: wer nur an ihm vorbeiscrollen will, zoomt stattdessen.
    Beide Schalter zusammen halten das Rad bei der Seite — Strg macht daraus
    eine bewusste Geste, und ein Trackpad-Pinch erzeugt genau diese
    Kombination von sich aus.
    """
    assert "zoomOnMouseWheel: 'ctrl'" in ENTITY
    assert "moveOnMouseWheel: false" in ENTITY
    assert "zoomOnMouseWheel: true" not in ENTITY


def test_the_entity_page_leaves_the_wheel_and_the_swipe_to_the_page() -> None:
    """Die Schalter oben genügen ECharts nicht: es ruft preventDefault() auf, bevor es die Taste prüft."""
    assert "preventDefaultMouseMove: false," in ZOOM_JS
    assert "ChartZoom.keepPageScroll(chartInstance, () => this.zoomAvailable);" in ENTITY_JS
    assert "(zoomAvailable ? 'touch-action:pan-y;' : '')" in template_text("entity_detail.html")


def test_dragging_pans_only_with_ctrl_so_phones_keep_their_scroll() -> None:
    """zrender setzt eine Ein-Finger-Berührung in Mausereignisse um.

    Mit `moveOnMouseMove: true` würde deshalb auf dem Telefon jeder senkrechte
    Wisch über dem Chart als Schwenk gelten, und preventDefaultMouseMove
    (Voreinstellung true) hielte die Seite dabei an. 'ctrl' gibt es auf einem
    Touchscreen nicht — dort bleibt der Wisch der Seite, gezoomt wird mit zwei
    Fingern über den Pinch-Handler, den diese Schalter nicht berühren.
    """
    assert "moveOnMouseMove: 'ctrl'" in ENTITY
    assert "moveOnMouseMove: true" not in ENTITY


def test_the_zoom_follows_the_y_axis_setting_instead_of_fighting_it() -> None:
    """filterMode entscheidet, ob der Zoom die y-Achse mitskaliert.

    Die Seite hat mit "y-Achse fest/dynamisch" schon einen Schalter dafür. Ein
    fest verdrahtetes 'filter' würde die Achse auch dann nachziehen, wenn der
    Nutzer sie ausdrücklich an die Null gebunden hat; ein fest verdrahtetes
    'none' nähme der Einstellung "dynamisch" ihre Wirkung im Ausschnitt.
    """
    assert "(this.dynamicYAxis && this.chartType !== 'bar') ? 'filter' : 'none'" in ENTITY


def test_the_charts_page_bar_axes_never_go_dynamic() -> None:
    """Dieselbe Regel wie oben (Balken + "Dynamische Y-Achse" vertragen sich
    nicht — eine Achse, die nicht bei 0 beginnt, verzerrt Balkenhöhen optisch),
    aber für die Charts-Seite (chart_editor.js), die mehrere Serien
    unterschiedlichen Typs auf derselben Achse mischen kann. Fehlte hier
    bisher, obwohl dashboard-tiles.js/entity_detail.js sie längst hatten —
    sichtbar an einer Balken-Achse, die bei z. B. 60 statt 0 kWh begann."""
    assert "const axisHasBar = new Set(" in CHART_EDITOR_JS
    assert "dynamicYAxis && !axisHasBar.has(u)" in CHART_EDITOR_JS


def test_zoom_appears_only_where_there_is_more_data_than_pixels() -> None:
    """Unterhalb der Schwelle verdeckt kein Punkt einen anderen.

    Die Schwelle liest die tatsächlich geladenen Punkte statt einer Liste
    erlaubter Zeiträume: derselbe Zeitraum braucht je nach Melderhythmus der
    Entität unterschiedliche Antworten.
    """
    assert "const ZOOM_MIN_POINTS = 200;" in ENTITY
    assert "this.points.length > ChartZoom.minPoints" in ENTITY
    # Genau einmal ausgewertet: der Hinweis unter dem Chart und die
    # dataZoom-Angabe müssen dieselbe Antwort geben. Stünde die Bedingung
    # zweimal da, könnte eine Änderung eine der beiden Stellen vergessen — und
    # der Chart böte einen Zoom an, den der Text darunter verneint.
    # Deklaration und Export im Kern, genau eine Auswertung auf der Seite.
    assert ZOOM_JS.count("ZOOM_MIN_POINTS") == 2
    assert ENTITY.count("ChartZoom.minPoints") == 1
    assert "if (this.zoomAvailable) {" in ENTITY


def test_the_hint_under_the_chart_says_whether_zooming_is_possible() -> None:
    """Ohne ihn gäbe es keinen Hinweis darauf, dass es den Zoom überhaupt gibt:
    der Ausschnitts-Chip erscheint erst, wenn schon gezoomt ist.

    Der Hinweis nennt deshalb beide Fälle: wo sich zoomen lässt, wie es geht;
    wo nicht, warum es nicht nötig ist. `hint-status` und nicht hinter dem
    Info-Knopf, weil die Punktzahl ein Datenzustand ist und keine Erklärung
    (siehe "Hinweistexte: drei Rollen" in docs/frontend.md).
    """
    assert 'class="hint hint-status zoom-hint" x-show="hasData" x-text="zoomHint"' in ENTITY
    assert "get zoomHint()" in ENTITY
    assert "alle einzeln sichtbar" in ENTITY
    assert "Strg + Mausrad" in ENTITY
    # Unter der Karte, nicht darin: er sagt etwas über das Bedienen der
    # Ansicht, während in der Karte die Legende steht, die die Werte selbst
    # beschreibt.
    # Über die Verschachtelungstiefe statt über die Textreihenfolge geprüft:
    # eine Stellungsangabe ("kommt nach diesem Schnipsel") bricht bei jeder
    # Umformatierung, die Tiefe nicht.
    _, ab_karte = ENTITY.split('<div class="card">', 1)
    bis_hinweis = ab_karte.split('class="hint hint-status zoom-hint"', 1)[0]
    tiefe = 1 + bis_hinweis.count("<div") - bis_hinweis.count("</div>")
    assert tiefe == 0, f"Hinweis steht in der Karte (Tiefe {tiefe}), nicht darunter"
    # "1 Datenpunkt, alle einzeln sichtbar" wäre falsches Deutsch, und den
    # einzelnen Punkt gibt es wirklich (Stundenansicht einer selten meldenden
    # Entität).
    assert "{punkte}, alle einzeln sichtbar" in ENTITY
    # Der Zeitstrahl darf nicht mit einer Punktzahl argumentieren: dort sind es
    # oft eine Handvoll Segmente, und "3 Datenpunkte — zoomen möglich" würde
    # der Regel widersprechen, die der Text daneben aufstellt.
    zeitstrahl_satz = ENTITY.split("if (this.chartType === 'timeline') {\n            return t('")[1][:120]
    assert "Datenpunkt" not in zeitstrahl_satz


def test_the_timeline_gets_the_zoom_regardless_of_how_few_segments_it_has() -> None:
    """Beim Zeitstrahl geht es nicht um Komfort, sondern um Sichtbarkeit.

    Ein Segment wird von seinem Anfang bis zu seinem Ende als Rechteck
    gezeichnet. Bei Zeitraum "Monat" auf rund 900 px entspricht ein Pixel etwa
    48 Minuten — jedes kürzere Schaltereignis ist schmaler als ein Pixel und
    praktisch unsichtbar. Drei Segmente können also genauso zoombedürftig sein
    wie dreitausend, die Punktzahl sagt darüber nichts.
    """
    # Auf die Methodendefinition aufgeteilt, nicht auf den Aufruf weiter oben
    # (`this.renderTimeline(fmt);`) — sonst prüft der Test den Linien-/Balken-
    # Zweig und ginge stillschweigend durch.
    zeitstrahl = ENTITY.split("\n        renderTimeline(fmt) {")[1]
    assert "dataZoom: [ChartZoom.config('none')]" in zeitstrahl
    assert "ZOOM_MIN_POINTS" not in zeitstrahl


def test_the_zoom_component_is_assigned_conditionally_never_set_to_undefined() -> None:
    """Ein explizit auf undefined gesetzter Komponenten-Key reißt beim internen
    Normalisieren den ganzen Render-Zyklus ab — nicht nur die Komponente fehlt
    dann, auch das Tooltip rendert nie mehr. Dieselbe Falle ist bei `legend`
    direkt daneben schon einmal zugeschnappt."""
    assert "dataZoom: zoomEnabled ? " not in ENTITY
    assert ": undefined,\n" not in ENTITY.split("option.dataZoom = [")[1][:200]


def test_the_zoom_is_not_persisted_anywhere() -> None:
    """Ein Ausschnitt ist eine Aussage über die letzten dreißig Sekunden.

    "Rollierend", "Rohwerte" und "Diagrammtyp" beschreiben dagegen die
    Entität und werden deshalb gespeichert. Landete zoomRange in
    saveChartOptions() oder in der URL, müsste es htmx-Swaps und die
    Zurück-Links überleben — viel Mechanik für einen flüchtigen Blick.
    """
    optionen = ENTITY.split("saveChartOptions(")[1][:1200]
    assert "zoomRange" not in optionen
    # Nur die Seite selbst: der Kern steht vorn in ENTITY und heißt selbst „Zoom“.
    assert "zoom" not in page_text("entity_detail.html").split("_syncUrl")[-1][:600].lower()


def test_a_region_can_be_dragged_open_with_shift() -> None:
    """Die Geste war noch frei: schlichtes Ziehen ist unbelegt, Schwenken liegt
    auf Strg+Ziehen, Zoomen auf Strg+Rad. Umschalt fügt sich in dieselbe Regel
    ein — Taste halten heißt „ich meine den Chart" — und es gibt sie auf einem
    Touchscreen nicht, dort bleibt der Wisch also der Seite, ohne dass es dafür
    eine Sonderregel bräuchte."""
    assert "key: 'brush'," in ENTITY
    assert "brushType: 'lineX', brushMode: 'single'" in ENTITY
    # Ausschalten braucht brushType:false — ein fehlendes brushOption ließe den
    # Modus stehen.
    assert "{brushType: false}" in ENTITY
    assert "e.key !== 'Shift'" in ENTITY


def test_the_selection_goes_through_brush_not_through_the_toolbox() -> None:
    """Am laufenden Chart gemessen: `toolbox.feature.dataZoom` mit
    `show: false` ist wirkungslos — ohne sichtbare Werkzeugleiste legt ECharts
    deren View nicht an, `takeGlobalCursor` mit `dataZoomSelect` läuft ins
    Leere. Über die brush-Komponente ist der Modus dagegen nachweislich scharf.
    """
    # Der Name darf im ERKLÄRENDEN Kommentar stehen — nur benutzt werden darf
    # er nicht, sonst wäre der gemessene Fehlweg wieder eingebaut.
    assert "key: 'dataZoomSelect'" not in ENTITY
    assert "function selectBrush()" in ENTITY
    assert "brushType: 'lineX'" in ENTITY


def test_the_foreign_toolbox_icons_are_switched_off_twice() -> None:
    """Die zweite Stelle ist am laufenden Chart aufgefallen und war nicht
    naheliegend: `toolbox: []` in der brush-Konfiguration sagt nur, welche
    brush-Knöpfe die Werkzeugleiste zeigt. Die Werkzeugleiste selbst legt
    ECharts trotzdem an — sie erschien mit vier fremden Icons genau dort, wo
    der Ausschnitts-Chip sitzt."""
    assert "toolbox: []," in ENTITY
    assert "option.toolbox = {show: false};" in ENTITY
    assert "toolbox: {show: false}," in ENTITY


def test_a_click_without_dragging_does_not_zoom_to_nothing() -> None:
    """Und die gezogene Fläche verschwindet sofort wieder — sonst bliebe das
    Rechteck als graue Fläche über dem Chart liegen, obwohl es seine Aufgabe
    erfüllt hat."""
    handler = ENTITY.split("instance.on('brushEnd'")[1][:900]
    assert "type: 'brush', areas: []" in handler
    assert "if (!spanne || !(spanne[1] > spanne[0])) return;" in handler
    assert "type: 'dataZoom', startValue: spanne[0], endValue: spanne[1]" in handler


def test_releasing_shift_mid_drag_does_not_cut_the_rectangle() -> None:
    """Wer die Taste vor der Maustaste loslässt, hinterließe sonst einen halb
    gezogenen Rahmen. Und ein Fensterwechsel bei gedrückter Taste bekommt nie
    ein keyup — der Chart bliebe dauerhaft im Auswahlmodus."""
    assert "const nachziehen = () => { if (!zieht) setzeAuswahl(taste); };" in ENTITY
    assert "getZr().on('mouseup'" in ENTITY
    assert "window.addEventListener('blur'" in ENTITY


def test_the_hint_names_the_new_gesture() -> None:
    """Ohne Hinweis ist eine Tastenkombination unauffindbar."""
    assert "Umschalt + Ziehen vergrößert den markierten Bereich" in ENTITY


def test_the_reset_chip_sits_in_the_chart_not_in_the_toolbar() -> None:
    """Gemessen, nicht gefühlt: in der Werkzeugleiste brauchte sie mit dem Chip
    1003 von 952 verfügbaren Pixeln und brach um, ohne ihn 843. Er war dabei
    das Element mit dem seltensten Anlass — sichtbar immer, gemeint nur während
    eines Zooms.

    Im Chart überdeckt er am Rechner keine Daten: er liegt im oberen
    Kartenrand, mittig zwischen den Achsenbeschriftungen.
    """
    template = template_text("entity_detail.html")
    leiste = template.split('<div class="toolbar">')[1].split('<div class="card">')[0]
    assert "chip-zoom" not in leiste, "der Chip gehört nicht mehr in die Werkzeugleiste"
    assert 'class="chip chip-zoom active"' in template
    # Die Regeln stehen seit 1.98 in app.css, weil auch die Chart-Seite den Chip zeigt.
    assert ".chart-wrap{position:relative;}" in APP_CSS
    # Ohne eigene Zeile: die Leiste liegt im oberen Kartenrand.
    assert ".chart-tools{position:absolute;" in APP_CSS


def test_the_chip_only_exists_while_something_is_zoomed() -> None:
    """Kein deaktivierter Zustand mehr: er wäre unerreichbar, weil der Chip
    ohne Ausschnitt gar nicht erscheint. Und ohne Nachbarn braucht die
    wechselnde Beschriftung keine feste Mindestbreite mehr — die gab es nur,
    damit sie die Leiste nicht bei jeder Radbewegung neu umbrechen lässt."""
    chip = ENTITY.split('class="chip chip-zoom active"')[1][:300]
    assert 'x-show="zoomRange"' in chip
    assert "x-cloak" in chip, "sonst blitzt er vor Alpines Initialisierung auf"
    assert ":disabled" not in chip
    assert "min-width:152px" not in ENTITY


def test_no_other_chart_in_the_app_gets_a_zoom() -> None:
    """Die Abgrenzung ist Teil des Vorschlags, nicht ein noch nicht erledigter
    Rest: eine Kachel ist ein Blickfang und kein Werkzeug (ein Mini-Chart, den
    man beim Vorbeiscrollen verstellt, wäre ein Defekt), Sankey und Donut haben
    keine Zeitachse, die Tag-mal-Stunde-Heatmap ist kategorial, und der
    Monatsverlauf im Bericht hat zwölf Balken."""
    for name, quelle in (
        ("dashboard-tiles.js", DASHBOARD),
        ("chart-tile-render.js", (APP / "static/js/chart-tile-render.js").read_text(encoding="utf-8")),
        ("energiedashboard", ENERGIE),
        ("statistik", STATISTIK),
    ):
        assert "dataZoom" not in quelle, name


# --- Chart-Seite (Roadmap 1.98, P1) ---------------------------------------------------------


def test_the_chart_page_zooms_only_on_the_general_time_axis() -> None:
    """Die Option gibt es nur im allgemeinen Zeitachsen-Pfad von render().

    Kategorieachsen („Voll“, horizontal), Jahre-Vergleich, Langzeit, Zustands-
    balken, Heatmap, Zeitstrahl und Donut haben vorher ein eigenes `return`;
    ein dritter Aufruf von `ChartZoom.config(` hieße, dass einer dieser Pfade
    einen Zoom bekommen hat, dem keine Zeitachse zugrunde liegt.
    """
    # Allgemeine Zeitachse und Zeitstrahl (P4); alle anderen Pfade haben vorher ein eigenes return.
    assert CHART_EDITOR_JS.count("ChartZoom.config(") == 2
    assert "const zoomOn = !singleBucket && (this.zoomPointCount > ChartZoom.minPoints || refineSeries.length > 0 || refineBars.length > 0);" in CHART_EDITOR_JS
    # Mit mehreren Bereichen immer „none“, alle Zeitachsen und ohne brush (Verhalten: test_chart_areas_page.py). Ohne Bereiche
    # ist die Achsenliste leer und die Option dieselbe wie zuvor (Fingerabdrücke dort).
    assert ("...(zoomOn ? {dataZoom: [ChartZoom.config(!areas.length && dynamicYAxis && !axisHasBar.size ? 'filter' : 'none', "
            "areas.map((_area, i) => i))]} : {}),\n            ...(zoomOn && !areas.length ? {brush: ChartZoom.brush()} : {}),") in CHART_EDITOR_JS


def test_the_chart_page_counts_drawn_points_not_raw_ones() -> None:
    """Die Schwelle zählt, was gezeichnet wird (nach dem Resampling), bei mehreren
    Serien das Maximum — `resamplePoints()` rechnet bei manueller Auflösung
    gröber, die Rohpunkte wären dann mehr als Pixel da sind."""
    assert "this.zoomPointCount = Math.max(0, ...echartsSeries.map(s => (s.data || []).length))" in CHART_EDITOR_JS


def test_the_chart_page_zoom_bounds_are_the_real_axis_bounds() -> None:
    """Das Minimum der x-Achse kann bei Balken eine halbe Bucket-Breite VOR
    windowStart liegen (axisMinForBars). Mit windowStart als Grenze hielte
    visibleWindow() den vollen Zeitraum für einen Ausschnitt."""
    assert "this._zoomFrom = axisMinForBars(echartsSeries," in CHART_EDITOR_JS
    assert "ChartZoom.visibleWindow(zoom, this._zoomFrom, this._zoomTo)" in CHART_EDITOR_JS


def test_the_entity_page_starts_its_axis_before_a_bar_that_begins_earlier() -> None:
    """Der angeschnittene erste Monat eines rollierenden Jahres beginnt vor dem Fenster; dort werden Balken nicht
    beschnitten und lägen sonst über der y-Achse. Der Zoom rechnet mit derselben Grenze."""
    js = (APP / "static/js/pages/entity_detail.js").read_text(encoding="utf-8")
    assert "this._zoomFrom = axisMinForBars(series," in js and "min: this._zoomFrom ?? undefined," in js
    start = js.index("    function axisMinForBars(")
    fn = js[start:js.index("\n    }\n", start) + 7]
    assert fn in CHART_EDITOR_JS
    assert js.index("this._zoomFrom = this.windowStart") < js.index("this._zoomFrom = axisMinForBars(")


def test_a_redraw_drops_the_chart_page_zoom_before_any_early_return() -> None:
    """setOption(…, true) wirft die dataZoom-Komponente ohnehin weg; der Chip
    muss mit, und zwar auch dann, wenn ein früher Zweig (Donut, Zeitstrahl, …)
    zeichnet und die allgemeine Zeitachse gar nicht erreicht wird."""
    render = CHART_EDITOR_JS.split("\n        render() {")[1]
    reset = render.index("this.zoomRange = null;")
    assert reset < render.index("if (!this.hasData) { chartInstance.clear(); return; }")
    assert reset < render.index("this.renderMultiYear();")


def test_the_chart_page_pauses_the_reload_while_zoomed() -> None:
    """Sonst verwirft das 60-s-Nachladen den Ausschnitt jede Minute. Das Popup
    liest refreshChipText()/refreshPause() generisch aus der Seite und zeigt
    „Pausiert · gezoomt“ damit von selbst."""
    pause = CHART_EDITOR_JS.split("        refreshPause() {")[1].split("        },")[0]
    assert "if (this.zoomRange) return 'zoom';" in pause
    assert pause.index("'edit'") < pause.index("'zoom'") < pause.index("'past'")
    assert "if (pause === 'zoom') return t('Pausiert · gezoomt');" in CHART_EDITOR_JS


def test_the_chart_page_chip_and_hint() -> None:
    chip = EDITOR.split('class="chip chip-zoom active"')[1][:300]
    assert 'x-show="zoomRange"' in chip
    assert "x-cloak" in chip
    assert ":disabled" not in chip
    assert 'class="hint hint-status zoom-hint" x-show="hasData && zoomHint"' in EDITOR
    assert EDITOR.index("js/chart-zoom.js") < EDITOR.index("js/pages/chart_editor.js")


def test_the_chart_page_zoom_is_not_saved() -> None:
    """Ein Ausschnitt ist ein flüchtiger Blick (wie auf der Entitätsseite)."""
    save = CHART_EDITOR_JS.split("        async save() {")[1][:4000]
    assert "zoom" not in save.lower()


def test_the_filter_mode_is_only_used_without_bar_axes() -> None:
    """Ein dataZoom hat nur einen filterMode. „filter“ lässt die y-Achsen dem
    Ausschnitt folgen; bei einer Balkenachse würde sie dabei springen (Balken
    beginnen bei 0), deshalb dann „none“ — wie die Dashboard-Kacheln."""
    assert "dynamicYAxis && !axisHasBar.size ? 'filter' : 'none'" in CHART_EDITOR_JS


def test_the_x_axis_labels_follow_the_zoomed_span() -> None:
    """Im Monat beschriftet die Achse nur Tage; ein Ausschnitt von vier Tagen
    zeigte dasselbe Datum mehrfach. Die Beschriftung richtet sich im Ausschnitt
    nach der Spanne, und der dataZoom-Handler zwingt die Achse zum Neuberechnen."""
    assert "zoomTickLabel(ms) {" in CHART_EDITOR_JS
    assert "this.zoomTickLabel(v) ?? fmt(v / 1000)" in CHART_EDITOR_JS
    handler = CHART_EDITOR_JS.split("chartInstance.on('dataZoom'")[1][:900]
    assert "axisLabel: {formatter" in handler
    assert "this.updateThresholdOutside(this._thresholdAxes)" in handler


def test_the_timeline_zooms_and_rebuilds_its_columns() -> None:
    """Zeitstrahl (P4): immer zoombar, ohne y-Achse also filterMode 'none'. Ein
    Bildpunkt ist im Ausschnitt eine andere Zeitspanne, deshalb bildet der
    dataZoom-Handler die verdichteten Spalten neu (wie updateStateTimeline der
    Entitätsseite) — sonst würde der Zeitstrahl nur breiter statt genauer."""
    zeitstrahl = CHART_EDITOR_JS.split("        renderTimelineMulti(fmt) {")[1].split("\n        renderYearsCompare()")[0]
    assert "...(zoomOn ? {dataZoom: [ChartZoom.config('none')], brush: ChartZoom.brush()} : {})" in zeitstrahl
    assert "if (zoomOn) document.getElementById('chart').style.touchAction = 'pan-y';" in zeitstrahl
    assert "id: 'main'," in zeitstrahl
    items = CHART_EDITOR_JS.split("        timelineItems(pattern) {")[1].split("        renderTimelineMulti(fmt) {")[0]
    assert "zoom ? zoom.start / 1000 : this.windowStart, zoom ? zoom.end / 1000 : this.periodEnd" in items
    handler = CHART_EDITOR_JS.split("chartInstance.on('dataZoom'")[1][:1500]
    assert "this._timelineActive && !this._tlFrame" in handler
    assert "this.updateTimeline()" in handler


def test_a_redraw_cancels_a_pending_timeline_rebuild() -> None:
    render = CHART_EDITOR_JS.split("\n        render() {")[1]
    assert "cancelAnimationFrame(this._tlFrame)" in render[:render.index("this.renderMultiYear();")]


REFINE_JS = (APP / "static/js/zoom-refine.js").read_text(encoding="utf-8")


def _method(name: str, until: str) -> str:
    start = CHART_EDITOR_JS.index(name)
    return CHART_EDITOR_JS[start:CHART_EDITOR_JS.index(until, start)]


def test_refining_hangs_off_the_zoom_event_and_is_loaded_before_the_page() -> None:
    assert "this._refine.schedule();" in CHART_EDITOR_JS.split("chartInstance.on('dataZoom'")[1].split("ChartZoom.attachGestures")[0]
    html = template_text("chart_editor.html")
    assert html.index("js/zoom-refine.js") < html.index("js/pages/chart_editor.js")
    assert html.index("js/chart-zoom.js") < html.index("js/zoom-refine.js")


def test_refined_data_replaces_only_the_series_data_never_the_whole_option() -> None:
    """Ein setOption mit `true` würde dataZoom und damit den gewählten Ausschnitt wegwerfen."""
    body = CHART_EDITOR_JS.split("setData: (updates, refined) => {")[1].split("setState:")[0]
    assert "chartInstance.setOption({animationDurationUpdate: 0, series: updates.map(u => ({id: u.series.id, data: u.data}))});" in body
    assert ", true)" not in body
    assert "u.series.holdEntry.data = u.data;" in body, "der Tooltip-Halter braucht die neuen Daten"
    assert "ctx.setBucket(refined);" in body


def test_main_series_have_a_stable_id_and_only_plain_lines_are_refined() -> None:
    assert "id: 'm:' + s.entity_id," in CHART_EDITOR_JS
    cond = CHART_EDITOR_JS.split("if (refineBase && chartType === 'line'")[1].split("{")[0]
    assert "!s.source_type" in cond and "s.aggregation_type === 'standard'" in cond and "!isStackedBar" in cond
    base = CHART_EDITOR_JS.split("const refineBase = ")[1].split(";")[0]
    for needed in ("!this.raw", "!this.timeline", "!this.compare", "!this.showValues", "this.resolutionPreset === 'auto'"):
        assert needed in base


def test_the_chart_page_refines_through_the_shared_controller() -> None:
    """Anfrage (raw, from_ts, to_ts, px), eine Anfrage zugleich und das Verwerfen alter Antworten prüft der Controller selbst (node-Tests)."""
    body = _method("createRefineController() {", "// Grund, warum das Nachladen gerade ruht")
    assert "return ZoomRefine.createController({" in body
    # Viele Serien kommen auch hier in Blöcken (test_series_loader_js.py).
    assert "new URLSearchParams({...params, entity_ids: ids.join(',')})" in body and "`${BASE}/api/query-multi?${query}`" in body
    assert "SeriesLoader.load({ids: params.entity_ids.split(','), urls: {main}, rolling: true, signal})" in body
    for forbidden in ("_refineBusy", "_refinePending", "_refineTimer", "_refineCache"):
        assert forbidden not in CHART_EDITOR_JS
    for needed in ("raw: 'true'", "from_ts: String(win.from)", "to_ts: String(win.to)", "px: String(width)",
                   "if (busy) { pending = true; return; }", "if (ctx !== host.ctx()) return;"):
        assert needed in REFINE_JS


def test_a_redraw_and_a_reload_drop_the_refine_state() -> None:
    render = CHART_EDITOR_JS.split("        render() {")[1]
    reset = render.split("this._timelineActive = false;")[1].split("this._tlFrame")[0]
    for needed in ("this._refineCtx = null;", "this._refine.cancel();"):
        assert needed in reset
    # Alle drei stehen vor dem ersten frühen return von render().
    assert render.index("this._refineCtx = null;") < render.index("if (!this.hasData)")
    assert "// Neue Daten: nachgeladene Fenster gehören zu den alten.\n          if (this._refine) this._refine.reset();" in CHART_EDITOR_JS


def test_refining_is_never_saved() -> None:
    save = CHART_EDITOR_JS.split("async save(")[1].split("\n        },\n")[0]
    assert "refine" not in save.lower() and "from_ts" not in save


def test_the_refine_module_has_no_dom_or_echarts_dependency() -> None:
    for forbidden in ("document.", "chartInstance", "echarts", "fetch("):
        assert forbidden not in REFINE_JS
    assert "MAX_WINDOW_SECONDS = 8 * 86400" in REFINE_JS


ENTITY_JS = (APP / "static/js/pages/entity_detail.js").read_text(encoding="utf-8")


def test_the_entity_page_refines_through_the_shared_controller() -> None:
    html = template_text("entity_detail.html")
    assert html.index("js/chart-zoom.js") < html.index("js/zoom-refine.js") < html.index("js/pages/entity_detail.js")
    assert "this._refine = ZoomRefine.createController({" in ENTITY_JS
    handler = ENTITY_JS.split("chartInstance.on('dataZoom'")[1].split("ChartZoom.attachGestures")[0]
    assert "this._refine.schedule();" in handler


def test_the_entity_page_only_replaces_series_data_never_the_whole_option() -> None:
    host = ENTITY_JS.split("setData: (updates, refined) => {")[1].split("setState:")[0]
    assert "chartInstance.setOption({animationDurationUpdate: 0, series: updates.map(u => ({id: u.series.id, data: u.data}))});" in host
    assert ", true)" not in host
    assert "ctx.setBucket(refined ? 0 : ctx.baseBucket);" in host


def test_the_entity_page_refines_only_plain_measurement_lines() -> None:
    getter = ENTITY_JS.split("get refineCapable() {")[1].split("},")[0]
    for needed in ("!this.isState", "this.aggregationType === 'standard'", "this.chartType === 'line'", "!this.raw",
                   "!this.compare", "!this.showValues"):
        assert needed in getter
    assert "|| this.refineCapable;" in ENTITY_JS.split("get zoomAvailable() {")[1].split("},")[0]
    assert "id: 'val'," in ENTITY_JS


def test_the_entity_page_drops_the_refine_state_on_redraw_and_reload() -> None:
    render = ENTITY_JS.split("this.zoomRange = null;\n          // Nachladen gehört zum alten Zeichnen")[1][:300]
    assert "this._refineCtx = null;" in render and "this._refine.cancel();" in render
    assert "// Neue Daten: nachgeladene Fenster gehören zu den alten.\n          if (this._refine) this._refine.reset();" in ENTITY_JS


def test_raw_limit_errors_get_their_own_message_on_both_pages() -> None:
    """Eine 413 der Rohwerte-Abfrage heißt „zu viele Werte“, nicht „Daten konnten nicht geladen werden“."""
    for js, answer in ((CHART_EDITOR_JS, "result"), (ENTITY_JS, "res")):
        assert f"this.loadErrorTooMany = {answer}.status === 413 && this.raw;" in js
        assert "get loadErrorText() {" in js
        assert js.count("this.loadErrorTooMany = false;") >= 1
    assert "loadError ? loadErrorText :" in template_text("chart_editor.html")
    assert "loadError ? loadErrorText :" in template_text("entity_detail.html")


# --- Zoom-Knöpfe und Verschieben (Roadmap 1.100, Paket 1.8) -----------------------------------------------------------

MIN = 60_000
HOUR = 60 * MIN
DAY = 24 * HOUR


def _windows(*calls: tuple, to: int = DAY) -> list:
    """Ruft die reinen Funktionen für neue Ausschnitte auf: (Name, *Argumente). Der Zeitraum ist ein Tag ab 0."""
    if shutil.which("node") is None:
        pytest.skip("node nicht installiert")
    script = f"""globalThis.window = globalThis; eval({json.dumps(ZOOM_JS)});
      const pair = r => r && [r.start, r.end];
      console.log(JSON.stringify({json.dumps(calls)}.map(([name, range, by]) => {{
        const out = ChartZoom[name](range && {{start: range[0], end: range[1]}}, by, 0, {to});
        return typeof out === 'boolean' ? out : pair(out);
      }})));"""
    run = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_the_buttons_halve_and_double_around_the_middle() -> None:
    assert _windows(("scaled", None, 0.5), ("scaled", [8 * HOUR, 12 * HOUR], 0.5), ("scaled", [8 * HOUR, 12 * HOUR], 2)) == [
        [6 * HOUR, 18 * HOUR], [9 * HOUR, 11 * HOUR], [6 * HOUR, 14 * HOUR]]


def test_a_wider_window_stops_at_the_edge_and_keeps_its_width() -> None:
    assert _windows(("scaled", [HOUR, 5 * HOUR], 2), ("scaled", [20 * HOUR, 23 * HOUR], 2)) == [[0, 8 * HOUR], [18 * HOUR, DAY]]
    # Ganz sichtbar heißt: kein Ausschnitt mehr.
    assert _windows(("scaled", [2 * HOUR, 14 * HOUR], 2), ("scaled", [0, 20 * HOUR], 2), ("scaled", None, 2)) == [None] * 3


def test_the_plus_button_stops_at_ten_minutes() -> None:
    noon = 12 * HOUR
    assert _windows(("scaled", [noon, noon + 16 * MIN], 0.5)) == [[noon + 3 * MIN, noon + 13 * MIN]]
    # Mit Strg und Mausrad geht es enger. Der Knopf macht den Ausschnitt dann nicht wieder größer.
    tight = [noon, noon + 4 * MIN]
    assert _windows(("scaled", tight, 0.5), ("scaled", tight, 2)) == [tight, [noon - 2 * MIN, noon + 6 * MIN]]


def test_the_first_plus_in_a_running_period_aims_at_the_middle_of_the_data() -> None:
    """Laufende Woche: die Daten reichen nur bis jetzt, die Mitte des ganzen Zeitraums läge in der leeren Zukunft."""
    if shutil.which("node") is None:
        pytest.skip("node nicht installiert")
    week = 7 * DAY
    script = f"""globalThis.window = globalThis; eval({json.dumps(ZOOM_JS)});
      const pair = r => r && [r.start, r.end];
      console.log(JSON.stringify([
        pair(ChartZoom.scaled(null, 0.5, 0, {week}, 1 * {DAY})),              // Daten nur am Anfang
        pair(ChartZoom.scaled(null, 0.5, 0, {week}, 8 * {DAY})),              // alles schon vorbei: wie bisher
        pair(ChartZoom.scaled(null, 0.5, 0, {week}, null)),                   // unbekannt: wie bisher
        pair(ChartZoom.scaled({{start: 0, end: 2 * {DAY}}}, 0.5, 0, {week}, 1 * {DAY})),  // schon gezoomt: Mitte des Ausschnitts
      ]));"""
    run = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out[0] == [0, int(3.5 * DAY)]  # Mitte bei einem halben Tag, vorn am Rand festgehalten
    assert out[1] == out[2] == [int(1.75 * DAY), int(5.25 * DAY)]
    assert out[3] == [DAY // 2, int(1.5 * DAY)]


def test_a_day_that_ends_a_second_early_is_halved_to_full_minutes() -> None:
    # Bis 23:59:59, wie die Seiten ihren Zeitraum angeben.
    assert _windows(("scaled", None, 0.5), to=DAY - 1000) == [[6 * HOUR, 18 * HOUR]]


def test_moving_a_window_stops_at_both_edges() -> None:
    view = [8 * HOUR, 12 * HOUR]
    assert _windows(("moved", view, 3 * HOUR), ("moved", view, -10 * HOUR), ("moved", view, 40 * HOUR)) == [
        [11 * HOUR, 15 * HOUR], [0, 4 * HOUR], [20 * HOUR, DAY]]


def test_the_buttons_sit_above_the_chart_on_both_pages() -> None:
    for name in ("chart_editor.html", "entity_detail.html"):
        tools = template_text(name).split('<div class="chart-tools"')[1].split('<div id="chart"')[0]
        assert '{% include "_zoom_buttons.html" %}' in tools, name
    buttons = template_text("_zoom_buttons.html")
    assert buttons.count("<button") == buttons.count("aria-label=") == 3
    assert 'x-show="hasData && zoomAvailable"' in buttons
    assert "width:40px;height:40px" in APP_CSS.split(".zoom-buttons .navbtn{")[1][:60]
