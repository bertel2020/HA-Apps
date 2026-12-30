    // Vom Kalender-Widget (static/js/calendar-picker.js) beim Klick auf einen
    // Tag mit Daten aufgerufen — anders als auf der Bereinigungs-Seite (ein
    // Tage-Block-Offset in einem versteckten Formularfeld) ist die Navigation
    // hier ein Alpine-Zustand (range/offset in entityChart()), deshalb über
    // Alpine.$data direkt an der Komponente gesetzt statt über ein DOM-Feld.
    // Rechnet den gewählten Tag in "wie viele Perioden der aktuell gewählten
    // Zeitraum-Auflösung liegt er hinter der jeweils laufenden Periode" um —
    // dieselbe Offset-Definition wie _window() in query.py (0 = aktuell,
    // -1 = eine Periode zurück, …), pro Zeitraum-Typ an dessen eigener
    // Kalendergrenze ausgerichtet (Kalenderwoche Mo–So bei "week", Kalendermonat
    // bei "month", …). 12 Uhr ist für Stunde/Tag ein stabiler Anker mitten im
    // gewählten Datum und vermeidet Randfälle an Sommerzeitwechseln.
    function jumpToDate(dateStr) {
      const root = Alpine.$data(document.querySelector('.page'));
      const [y, m, d] = dateStr.split('-').map(Number);
      root._rangeAnchorMs = PeriodNavigation.dayAnchor(y, m, d);
      root.offset = PeriodNavigation.offsetForRange(root.range, root._rangeAnchorMs);
      root.load();
    }

    // Anker eines Besuchs mit ?date=…, wie nach dem Kalender-Sprung oben: ein Wechsel der Auflösung bleibt bei
    // diesem Tag. Heute und die Stunde brauchen keinen, dort zählt "jetzt" bzw. das geladene Fenster.
    function initialAnchorMs() {
      if (!INITIAL_DATE || INITIAL_RANGE === 'hour' || INITIAL_DATE === PeriodNavigation.anchorDate(Date.now())) return null;
      return PeriodNavigation.dayAnchor(...INITIAL_DATE.split('-').map(Number));
    }

    // Jede Datumsformatierung in dieser Datei läuft über Intl mit dieser einen Konstante;
    // das Format kommt aus der Einstellung (window.ZA_FORMAT, siehe i18n.js).
    const LOCALE = window.ZA_FORMAT;
    // Zahlen dagegen über die Zahlen-Locale (für fr/es/pt de-DE, siehe i18n.js).
    const NUMBER_LOCALE = window.ZA_NUMBER_FORMAT;

    // Dieselbe Optionen-Menü-Auswahl (Dynamische Y-Achse/Statistik in
    // Legende) wie chart_editor.html, hier nur mit einem einzelnen
    // Legenden-Chip statt einer Serienliste.
    const LEGEND_METRIC_OPTIONS = [
      {value: 'last', label: t('Aktuell')},
      {value: 'min', label: t('Min')},
      {value: 'max', label: t('Max')},
      // Symbole statt Text, wo eines eindeutig etabliert ist — dieselben
      // Zeichen wie in der Legende selbst (Ø) und in chart_editor.js
      // (LEGEND_METRIC_OPTIONS, identische Begründung dort).
      {value: 'average', label: 'Ø'},
      {value: 'sum', label: 'Σ'},
    ];
    // Rohwerte kommen als JS-Floats mit Rauschen im letzten Bit (z. B. 0.0003999999998995918
    // statt 0.0004) — bei DECIMALS=null (Automatisch) auf 4 signifikante Stellen runden statt
    // fest auf 2 Nachkommastellen, sonst verschwinden kleine Zähler-Deltas (z. B. Wh-Bereich
    // bei einer kWh-Einheit) optisch komplett zu "0.00", obwohl echte Werte vorhanden sind.
    // Mit explizit gesetztem DECIMALS wird stattdessen immer auf genau diese Stellenzahl
    // gerundet, auch wenn das Nullen anhängt.
    // Zentral in static/js/number-format.js (window.NumberFormat) — dieselbe
    // Formatierung wie überall sonst in der Oberfläche, siehe Kommentar dort.
    function fmtValue(v) {
      if (DURATION_DISPLAY) return NumberFormat.fmtDuration(v);
      return NumberFormat.fmt(v, DECIMALS);
    }

    // Wandelt den gespeicherten decimals-String ("auto" oder eine Ziffer) in den
    // Parameter für NumberFormat.fmt() um — dieselbe Konvention wie
    // formatting.decimals_to_int() auf dem Server.
    function decimalsStringToInt(value) {
      if (value == null || value === 'auto') return null;
      const n = parseInt(value, 10);
      return Number.isNaN(n) ? null : n;
    }

    // Gesamt-Einschaltdauer aus rohen AN/AUS-Zeitstempeln — dieselbe Paar-
    // bildung (jeder Punkt gilt bis zum nächsten, letzter bis windowEnd) wie
    // renderTimeline() beim Zeichnen der Zeitstrahl-Balken, hier nur für die
    // Summe statt fürs Rendering. Im Rohwerte-/Zeitstrahl-Modus sind die
    // Punktwerte selbst nur 0/1-Zustände — deren Summe wäre bedeutungslos,
    // die tatsächliche Dauer ergibt sich erst aus den Intervalllängen.
    function switchOnDuration(points, windowEnd) {
      let total = 0;
      for (let i = 0; i < points.length; i++) {
        const start = points[i].ts;
        const end = i + 1 < points.length ? points[i + 1].ts : (windowEnd ?? start);
        if (points[i].value >= 0.5 && end > start) total += end - start;
      }
      return total;
    }

    // Beginnt ein rollierendes Fenster mitten im ersten Bucket, liegt dessen Anfang vor
    // dem Fenster: Die Achse rückt mit, damit der Balken ganz im Diagramm liegt.
    // Gleiche Funktion in chart_editor.js und chart-tile-render.js.
    function axisMinForBars(seriesList, windowStartMs) {
      if (windowStartMs == null) return undefined;
      let min = windowStartMs;
      seriesList.filter(s => s.type === 'bar' && s.data && s.data.length > 1).forEach(s => {
        const xs = s.data.map(p => p[0]).filter(Number.isFinite).sort((a, b) => a - b);
        if (xs.length < 2 || xs[0] >= windowStartMs) return;
        let step = Infinity;
        for (let i = 1; i < xs.length; i++) if (xs[i] > xs[i - 1]) step = Math.min(step, xs[i] - xs[i - 1]);
        if (Number.isFinite(step)) min = Math.min(min, xs[0] - step / 2);
      });
      return min;
    }

    // Eigenständige Funktion statt Alpine-Getter, damit sie sowohl für die
    // aktuelle Periode (Toolbar-Label) als auch für die Vorperiode (Legenden-
    // Beschriftung des Vergleichs-Serie in render()) genutzt werden kann.
    // skipRelative unterdrückt t("Heute")/t("Gestern") — für die Vorjahres-Vergleichslabel
    // wäre offset===-1 sonst als t("Gestern") missverständlich, obwohl der Zeitraum ein
    // ganzes Jahr zurückliegt und nur zufällig denselben rechnerischen offset teilt.
    function formatPeriodLabel(range, continuous, windowStart, windowEnd, offset, isCurrent, skipRelative = false) {
      if (windowStart == null || windowEnd == null) return '';
      const start = new Date(windowStart * 1000);
      // windowEnd ist exklusiv — für die Anzeige eine Sekunde zurück, sonst wirkt
      // z. B. ein Monat so, als würde er schon im Folgemonat enden.
      const end = new Date(windowEnd * 1000 - 1000);
      const fmtDay = d => d.toLocaleDateString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit', year: 'numeric'}));
      const fmtDayMonth = d => d.toLocaleDateString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit'}));
      // Abgekürzt („Dez. 2026“): die Zeitraum-Leiste ist schmal.
      const fmtMonthYear = d => d.toLocaleDateString(LOCALE, window.ServerTime.withZone({month: 'short', year: 'numeric'}));
      const fmtTime = d => d.toLocaleTimeString(LOCALE, window.ServerTime.withZone({hour: '2-digit', minute: '2-digit'}));
      const serverYear = d => window.ServerTime.parts(d.getTime() / 1000).year;
      switch (range) {
        case 'hour':
          return t('{range} Uhr',{range: `${fmtDay(start)} · ${fmtTime(start)}–${fmtTime(end)}`});
        case 'day':
          if (!continuous) {
            if (!skipRelative && offset === 0) return t('Heute');
            if (!skipRelative && offset === -1) return t('Gestern');
            return fmtDay(start);
          }
          return `${fmtDay(start)} – ${fmtDay(end)}`;
        case 'week':
          return `${fmtDayMonth(start)}–${fmtDayMonth(end)} ${serverYear(end)}`;
        case 'month':
          if (continuous) return `${fmtDay(start)} – ${fmtDay(end)}`;
          return isCurrent ? t('{period} (bis heute)', {period: fmtMonthYear(start)}) : fmtMonthYear(start);
        case 'year':
          if (continuous) return `${fmtMonthYear(start)} – ${fmtMonthYear(end)}`;
          return isCurrent ? t('{period} (bis heute)', {period: serverYear(start)}) : `${serverYear(start)}`;
        case 'decade':
          return `${serverYear(start)}–${serverYear(end)}`;
        default:
          return '';
      }
    }

    // Name der t("Vorperiode") beim Vergleich compareMode="previous" — welche
    // Periode genau eine zurückliegt, hängt vom Zeitraum-Typ ab (t("Vortag") bei
    // t("Tag"), t("Vormonat") bei t("Monat"), …). Genutzt für den Umschalt-Button
    // (Seg neben t("Vorjahr")) und die Legenden-Beschriftung der Vergleichs-Serie
    // in render() — beide sollen dasselbe Wort zeigen. Eigenständige Funktion
    // aus demselben Grund wie formatPeriodLabel oben (zwei Aufrufstellen,
    // eine davon außerhalb des Alpine-Objekts).
    function previousPeriodLabel(range) {
      const labels = {
        hour: t('Vorherige Stunde'), day: t('Vortag'), week: t('Vorwoche'),
        month: t('Vormonat'), year: t('Vorjahr'), decade: t('Vorherige Dekade'),
      };
      return labels[range] || t('Vorperiode');
    }

    // Gegenstück zu previousPeriodLabel für compareMode="year" — dieselbe
    // Periode, aber genau ein Jahr zurück statt eine Periode zurück (bei
    // t("Jahr") fallen beide Modi auf dasselbe Wort t("Vorjahr")).
    function previousYearPeriodLabel(range) {
      const labels = {
        hour: t('Vorjahresstunde'), day: t('Vorjahrestag'), week: t('Vorjahreswoche'),
        month: t('Vorjahresmonat'), year: t('Vorjahr'), decade: t('Vorjahresdekade'),
      };
      return labels[range] || t('Vorjahreszeitraum');
    }

    // Zwei Zeiträume bekommen keine zweite Vergleichszeile, aus zwei
    // verschiedenen Gründen (beide in tests/test_query.py gemessen):
    //
    //   t("Jahr")   — die Vorperiode IST das Vorjahr. Für jedes abgeschlossene
    //              Jahr liefern beide Modi buchstäblich dasselbe Fenster; im
    //              laufenden Jahr unterscheiden sie sich nur darin, dass der
    //              Vorjahresvergleich am selben TAG des Vorjahres endet statt
    //              am Jahresende. Das ist ein echter Unterschied — aber beide
    //              Zeilen trugen dafür dasselbe Wort t("Vorjahr"), und zwei
    //              Fenster unter einer Beschriftung kann niemand
    //              auseinanderhalten. Soll der faire Jahresvergleich zurück,
    //              braucht er ein eigenes Wort, keine zweite t("Vorjahr")-Zeile.
    //   t("Dekade") — dort ist der Modus schlicht falsch: er schiebt das
    //              Jahrzehnt um EIN Jahr zurück, das Ergebnis überlappt also
    //              genau den Zeitraum, gegen den es verglichen wird.
    const COMPARE_YEAR_RANGES = ['hour', 'day', 'week', 'month'];

    function compareYearAvailable(range) {
      return COMPARE_YEAR_RANGES.includes(range);
    }

    // Durchschnitt der GEZEICHNETEN Werte, oder null wenn es keine gibt.
    //
    // Bewusst selbst gerechnet statt ECharts' eigenem Durchschnitts-Typ für
    // markLine: der rechnet über die Daten, die die Serie im Moment führt — bei aktivem
    // dataZoom mit filterMode 'filter' also über den sichtbaren Ausschnitt.
    // Die Linie änderte damit ihre Bedeutung, sobald jemand hineinzoomt, und
    // zwar abhängig von einer ganz anderen Option ("Dynamische Y-Achse", die
    // den filterMode bestimmt). Ein fester yAxis-Wert kann das nicht.
    function averageOf(values) {
      const zahlen = values.filter(Number.isFinite);
      if (!zahlen.length) return null;
      return zahlen.reduce((summe, v) => summe + v, 0) / zahlen.length;
    }

    // Gleitender Durchschnitt wie im Chart-Editor (dort mit der Begründung für
    // die Fensterbreite): zentriertes Fenster, ein Zwölftel der Punkte, 3 bis 60.
    function movingAverageWindow(pointCount) {
      return Math.min(60, Math.max(3, Math.round(pointCount / 12)));
    }
    function movingAverage(points, windowPoints) {
      return points.map((p, i) => {
        const start = Math.max(0, i - Math.floor(windowPoints / 2));
        const end = Math.min(points.length, i + Math.ceil(windowPoints / 2));
        const slice = points.slice(start, end).map(q => q.value).filter(Number.isFinite);
        return {ts: p.ts, value: slice.length ? slice.reduce((s, v) => s + v, 0) / slice.length : null};
      });
    }

    // Median-Abstand aufeinanderfolgender Zeitstempel — dieselbe Funktion wie
    // in chart_editor.html, hier für den Tooltip-Zeitstempel-Formatter unten.
    function detectResolutionSeconds(points) {
      if (!points || points.length < 2) return null;
      const gaps = [];
      for (let i = 1; i < points.length; i++) {
        const gap = points[i].ts - points[i - 1].ts;
        if (gap > 0) gaps.push(gap);
      }
      if (!gaps.length) return null;
      gaps.sort((a, b) => a - b);
      return gaps[Math.floor(gaps.length / 2)];
    }

    // Zusatz zur mittleren Anzahl der Einschaltungen: je nach Bucket-Breite der Daten "je Stunde", "je Tag" …
    // Leer, wenn die Breite keine dieser Einheiten ist (Minuten-Buckets) — eine falsche Einheit wäre schlimmer als keine.
    function countPerLabel(points) {
      const seconds = detectResolutionSeconds(points);
      if (!seconds) return '';
      if (seconds >= 365 * 86400 * 0.9) return t('je Jahr');
      if (seconds >= 27 * 86400) return t('je Monat');
      if (seconds >= 86400 * 0.9) return t('je Tag');
      if (seconds >= 3600 * 0.9) return t('je Stunde');
      return '';
    }

    // Tooltip-Zeitstempel richten sich nach der TATSÄCHLICHEN Bucket-Breite der
    // Daten, nicht nach dem Zeitraum-Namen — die Uhrzeit ist bei Tages-Buckets
    // oder gröber ohnehin immer Mitternacht, also reine Information ohne Wert.
    // Durchgehend über Intl (LOCALE) statt handgebauter Strings, damit sich
    // Datum/Uhrzeit/Wochentag mit einer künftigen Sprachumschaltung automatisch
    // anpassen. Der abgeschnittene Punkt hinter dem Wochentagskürzel
    // (".replace") gleicht nur einen ICU-Unterschied zwischen Engines aus
    // ("Mo" vs. "Mo.") — die Sprache/Reihenfolge selbst bleibt Intl überlassen.
    function fmtTooltipTimestamp(ms, bucketSeconds) {
      const d = new Date(ms);
      // 0 = nachgeladene Rohwerte (Zoom): auf die Sekunde genau.
      if (bucketSeconds === 0) {
        return d.toLocaleString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit'}));
      }
      if (bucketSeconds == null || bucketSeconds < 86400) {
        return d.toLocaleString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit'}));
      }
      if (bucketSeconds < 86400 * 25) {
        const weekday = d.toLocaleDateString(LOCALE, window.ServerTime.withZone({weekday: 'short'})).replace(/\.$/, '');
        const date = d.toLocaleDateString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit', year: 'numeric'}));
        return `${weekday}, ${date}`;
      }
      if (bucketSeconds < 86400 * 200) {
        return d.toLocaleDateString(LOCALE, window.ServerTime.withZone({month: 'long', year: 'numeric'}));
      }
      return d.toLocaleDateString(LOCALE, window.ServerTime.withZone({year: 'numeric'}));
    }

    // Bewusst außerhalb des Alpine-x-data-Objekts: Alpine macht jede Eigenschaft
    // dort reaktiv, indem es sie in einen Proxy einwickelt. ECharts verlässt sich
    // intern (zrender-Eventsystem, WeakMap-Lookups per Objekt-Identität) darauf,
    // dass `this` innerhalb seiner Methoden das echte Objekt ist, nicht ein Proxy
    // — als `this.chart` reaktiv war, brach das lautlos (kein Fehler, aber
    // dispatchAction/Tooltip reagierten nie), plus ein zusätzlicher zrender-Crash
    // bei jedem Redraw. Ein normaler Closure-Variable reicht hier, weil es genau
    // eine Chart-Instanz pro Seite gibt.
    let chartInstance = null;
    // Beim stillen Nachladen (Chip) wird ohne Animation neu gezeichnet: setOption(…, true) ersetzt die Serien,
    // und ECharts würde den Chart sonst jede Minute neu einwachsen lassen. Ein Wrapper statt einer Option an
    // jedem Zeichenpfad (wie in chart_editor.js).
    let quietRender = false;
    function newChartInstance() {
      const instance = echarts.init(document.getElementById('chart'));
      TooltipHold.attach(instance);
      const rawSetOption = instance.setOption.bind(instance);
      instance.setOption = (option, ...rest) => rawSetOption(quietRender ? {...option, animation: false} : option, ...rest);
      return instance;
    }
    // Anklickbare Serien (chart-click.js), leer im Zeitstrahl. Zustände haben ihre eigenen Klicks.
    let clickSeries = [];
    // Abstand der Datumsangaben am Handy, wie labelGap() in chart-tile-render.js (hier nicht geladen).
    const labelGap = () => (window.matchMedia('(max-width: 640px)').matches ? {minMargin: 8} : {});
    // Takt des automatischen Nachladens, wie die Dashboard-Kacheln (dashboard-tiles.js).
    const REFRESH_INTERVAL_MS = 60000;
    // Schichten der verdichteten Spalten des Zeitstrahls, je Element der Serie
    // 'main' über den Index im sechsten Wert (-1 = ein einzelner Abschnitt).
    // Außerhalb der Daten, weil ECharts in Werten keine Listen führt.
    let timelineParts = [];
    // Abschnitte der Entität, nur neu gebildet wenn sich die Punkte ändern: bei
    // jedem Zoom-Schritt würde sonst die ganze Liste neu entstehen.
    let timelineSegs = {points: null, end: null, segs: []};

    // Zustands-Entitäten (Typ "state", ROADMAP 1.29): Farben, Abschnitte und
    // Buckets aus state-entities.js — Chart-Editor und Kacheln nutzen dieselben.
    const STATE_UNAVAILABLE = StateEntities.UNAVAILABLE;
    const stateColor = StateEntities.color;
    const stateSwatchStyle = StateEntities.swatchStyle;
    const unavailablePattern = StateEntities.unavailablePattern;
    const STATE_LOG_PAGE = 25;
    // Darstellung je Zeitraum, solange niemand umschaltet: bis zur Woche der
    // Zeitstrahl, ab dem Monat die Anteile (ROADMAP 1.29 — ein Jahr Zeitstrahl
    // wären zehntausende Rechtecke, und die Frage dort ist "wie lange", nicht
    // "wann genau").
    // Eine selbst gewählte Darstellung (chosen) bleibt beim Zeitraumwechsel
    // erhalten; nur die Heatmap gibt es erst ab dem Monat und fällt davor auf
    // den Standard zurück — wer danach wieder in einen langen Zeitraum wechselt,
    // bekommt sie zurück. Der Zeitstrahl ist ab dem Monat wählbar, weil er dort
    // verdichtet gezeichnet wird (StateEntities.condenseSegments); nur der
    // Standard bleibt Anteile.
    const stateModeFor = (range, chosen = null) => {
      const longRange = StateEntities.SERVER_SHARE_RANGES.includes(range);
      if (chosen && !(chosen === 'heatmap' && !longRange)) return chosen;
      return longRange ? 'shares' : 'timeline';
    };
    // Klick auf einen Balken öffnet den Zeitraum darunter.
    const STATE_DRILL = {week: 'day', month: 'day', year: 'month', decade: 'year', day: 'hour'};

    function entityChart() {
      return {
        ranges: [
          {key: 'hour', label: t('Stunde')}, {key: 'day', label: t('Tag')}, {key: 'week', label: t('Woche')},
          {key: 'month', label: t('Monat')}, {key: 'year', label: t('Jahr')}, {key: 'decade', label: t('Dekade')},
        ],
        range: INITIAL_RANGE || 'day',
        // chart_type "auto" (globaler Default) löst hier zum entitätstyp-
        // abhängigen DEFAULT_CHART_TYPE auf — "line"/"bar" (eigene Wahl,
        // global oder pro Entität übersteuert) gilt dagegen direkt.
        chartType: CHART_OPTIONS.chart_type === 'auto' ? DEFAULT_CHART_TYPE : CHART_OPTIONS.chart_type,
        showPoints: CHART_OPTIONS.show_points,
        showValues: CHART_OPTIONS.show_values,
        dynamicYAxis: CHART_OPTIONS.dynamic_y_axis,
        chartStats: CHART_OPTIONS.chart_stats,
        averageLine: CHART_OPTIONS.average_line,
        areaFill: CHART_OPTIONS.area_fill,
        averageStyle: CHART_OPTIONS.average_style,
        legendMetrics: [...CHART_OPTIONS.legend_metrics],
        legendStyle: CHART_OPTIONS.legend_style,
        // '' = folgt der globalen Legendengröße (Einstellungen → Darstellung), sonst 'normal' | 'small'.
        legendSize: CHART_OPTIONS.legend_size || '',
        get legendSizeShown() { return this.legendSize || document.documentElement.dataset.legendSize || 'normal'; },
        // 'off' blendet die Legende aus; Klick-Ausblendungen der Zustände gelten dann nicht mehr
        // (die Heatmap behält ihren gewählten Zustand, der ist keine Ausblendung).
        setLegendStyle(style) {
          this.legendStyle = style;
          if (style === 'off' && this.stateMode !== 'heatmap' && this.hiddenStates.length) {
            this.hiddenStates = [];
            this.render();
          }
          this.saveChartOptions();
        },
        setLegendSize(size) { this.legendSize = size; this.saveChartOptions(); },
        // Schalter ohne Rohwerte (ROADMAP 1.74): was die Balken zeigen — 'duration' | 'count' | 'both'. Ohne eigene
        // Wahl gilt der Anzeigemodus der Entität (SWITCH_METRIC_DEFAULT).
        switchMetric: CHART_OPTIONS.switch_metric || SWITCH_METRIC_DEFAULT,
        setSwitchMetric(metric) { this.switchMetric = metric; this.render(); this.saveChartOptions(); },
        decimals: CHART_OPTIONS.decimals,
        compare: false,
        compareMode: 'previous',
        optionsMenuOpen: false,
        legendMenuOpen: false,
        compareMenuOpen: false,
        raw: CHART_OPTIONS.raw,
        offset: INITIAL_OFFSET,
        // Ein Besuch mit ?date=… meint den Kalenderzeitraum, "Rollierend" ist
        // dafür aus. storedContinuous hält so lange die gespeicherte Einstellung,
        // bis der Nutzer den Schalter selbst bedient: saveChartOptions() schickt
        // immer den ganzen Stand und schaltete sie sonst mit jeder Option ab.
        continuous: INITIAL_DATE ? false : CHART_OPTIONS.continuous,
        storedContinuous: INITIAL_DATE ? CHART_OPTIONS.continuous : null,
        points: [],
        // Sichtbarer Ausschnitt innerhalb des geladenen Zeitraums ({start, end}
        // in ms) oder null für "ganzer Zeitraum". Bewusst NICHT in der URL und
        // nicht in den Chart-Optionen der Entität gespiegelt: "Rollierend",
        // "Rohwerte" und "Diagrammtyp" sind Aussagen über die Entität und
        // gehören dorthin, ein Ausschnitt ist eine Aussage über die letzten
        // dreißig Sekunden.
        zoomRange: null,
        // Nachladen beim Zoom (zoom-refine.js): '' | 'loading' | 'raw' | 'thinned' | 'toolarge' | 'error' | 'limit'.
        refineState: '',
        // Der Zeitstrahl zeigt gerade verdichtete Spalten statt einzelner Abschnitte.
        tlCondensed: false,
        // Spalten vom Server (query_state_columns) für Jahr und Dekade, nur im Zeitstrahl
        // geladen (null = nicht angefordert); gezeichnet werden sie, wenn die
        // Rohabschnitte fehlen, weil die Rohabfrage über der Grenze abbrach.
        stateColumns: null,
        stateColumnsDt: 0,
        tlServer: false,
        // Zur Löschung markierte Bereiche: die Werte selbst sind aus points
        // herausgefiltert, hier kommen die betroffenen Zeitabschnitte zurück.
        // markedTotal ist die WAHRE Zahl markierter Werte im Fenster, auch
        // wenn die Blockliste gekappt wurde (MAX_MARKED_RANGES) — der Chip
        // nennt sie, das Chart zeichnet nur, was es lesbar zeichnen kann.
        showMarked: INITIAL_MARKED || CHART_OPTIONS.show_marked,
        markedRanges: [],
        markedTotal: 0,
        markedMenuOpen: false,
        comparePoints: [],
        compareWindowStart: null,
        compareWindowEnd: null,
        aggregationType: null,
        isState: IS_STATE,
        // Zuordnung Index → Text aus /api/query ({idx, text, label}), nur bei
        // Zustands-Entitäten gefüllt; "nicht verfügbar" steht zuletzt.
        states: [],
        // Zeitstrahl, Anteile oder Wechsel je Bucket. Nicht gespeichert: der
        // Zeitraum bestimmt den Ausgangspunkt (stateModeFor), umgeschaltet
        // wird für den Moment. stateModeChosen merkt die eigene Wahl, damit sie
        // einen Zeitraumwechsel überlebt.
        stateMode: stateModeFor(INITIAL_RANGE || 'day'),
        stateModeChosen: null,
        // Anteile je Bucket vom Server (chart_type "shares"), nur ab dem Monat.
        // points bleiben die Rohwechsel — Protokoll und längster Abschnitt
        // brauchen sie in jedem Zeitraum.
        sharePoints: [],
        // Heatmap (Wochentag x Stunde) vom Server, nur in der Ansicht "Heatmap";
        // null = nicht geladen. Der gezeichnete Zustand ist nicht gespeichert:
        // ohne Wahl der mit der größten Streuung (heatmapActive).
        heatmapCells: null,
        heatmapState: null,
        // Per Klick auf die Legende ausgeblendete Zustände — bewusst nicht
        // gespeichert, wie das Ein-/Ausblenden von Serien im Chart-Editor.
        hiddenStates: [],
        stateLog: CHART_OPTIONS.state_log !== false,
        stateLogPage: 0,
        stateLogDays: {},
        // Zeile im Wechsel-Protokoll, deren Band gerade hervorgehoben ist.
        stateHot: null,
        // Handy: angetippter Zeitraum mit seinen Werten (_chart_pick.html) und seine Stelle auf der Achse.
        pick: null,
        _pickAt: null,
        windowStart: null,
        windowEnd: null,
        // Natürliches, NIE an "jetzt" gedeckeltes Periodenende (vom Server,
        // query._window()) — siehe derselbe Kommentar in chart_editor.html.
        periodEnd: null,
        // Zeitraum, der im Chart steht, für den eigenen Link: range wechselt schon beim Klick, die Fenster erst mit der Antwort.
        linkPeriod: null,
        isCurrent: true,
        loading: false,
        loadError: false,
        // Die Rohwerte-Abfrage hat die Grenze überschritten (413), kein allgemeiner Fehler.
        loadErrorTooMany: false,
        // Automatisches Nachladen (Chip neben dem Titel): Standard aus der Installation (Einstellungen,
        // Darstellung, data-page-refresh an <html>), der Schalter im Chip-Menü gilt nur für diese Seite.
        refreshOn: document.documentElement.dataset.pageRefresh !== 'off',
        refreshMenuOpen: false,
        refreshAge: 0,  // Sekunden seit dem letzten Laden, nur gepflegt, solange das Chip-Menü offen ist
        _lastRefresh: Date.now(),
        _requestId: 0,
        // Bleibt über mehrere reine Auflösungswechsel hinweg erhalten. Ohne
        // diesen separaten Anker würde z. B. der 22. eines laufenden Monats
        // beim Zwischenschritt t("Monat") zu offset=0 werden und beim Zurück-
        // wechseln auf t("Tag") fälschlich auf heute springen.
        _rangeAnchorMs: initialAnchorMs(),
        get total() { return this.points.reduce((sum, p) => sum + (p.value || 0), 0); },
        get legendMetricOptions() { return LEGEND_METRIC_OPTIONS; },
        // Min, Max und Ø sagen bei Schalter-Rohwerten (0/1) nichts: im Menü sperren.
        metricUnavailable(key) { return ['min', 'max', 'average'].includes(key) && this.raw && this.aggregationType === 'switch'; },
        // Min/Max/Ø/Summe für den Legenden-Chip (siehe Template) — dieselbe
        // Berechnung wie seriesStats() in chart_editor.html, hier nur für die
        // eine Serie dieser Seite statt für eine Liste. Summe bei Zählern
        // (Bucket-Werte sind dort bereits Deltas je Zeitfenster) UND bei
        // Schaltern sinnvoll — z. B. Summe = gesamte Anwesenheitsdauer im
        // Zeitraum. Bei Zählern nicht im Rohwerte-Modus (Einzelmesswerte
        // statt Deltas); bei Schaltern dagegen AUCH im Rohwerte-/Zeitstrahl-
        // Modus möglich — dort kommt die Summe nicht aus den Punktwerten
        // (die sind nur 0/1), sondern aus switchOnDuration() weiter oben.
        // Wofür die Bucket-Werte dieser Ansicht stehen. Nur Schalter in Balken/Linie ohne Rohwerte haben die Wahl; der
        // Zeitstrahl und die Rohwerte-Linie zeigen 0/1.
        get isSwitchBuckets() { return this.aggregationType === 'switch' && !this.raw && this.chartType !== 'timeline'; },
        get bucketMetric() { return this.isSwitchBuckets ? this.switchMetric : 'duration'; },
        // Anzahl gewählt, aber für den ganzen Zeitraum nicht erfasst (Rollup aus der Zeit vor der Zählung).
        get countsMissing() {
          return this.bucketMetric !== 'duration' && this.points.length > 0 && this.points.every(p => p.count == null);
        },
        // Eine Legenden-Zeile je gezeigter Kennzahl: bei "Beides" zwei (Dauer, Anzahl), sonst eine.
        get legendRows() {
          const metric = this.bucketMetric;
          const barColor = `var(--chart-${this.chartType === 'line' ? 'line' : 'bar'})`;
          const rows = [];
          if (metric !== 'count') {
            rows.push({key: 'duration', suffix: metric === 'both' ? t('Dauer') : '', color: barColor, stat: this.entityStat});
          }
          if (metric !== 'duration') {
            rows.push({key: 'count', suffix: metric === 'both' ? t('Anzahl') : '', color: metric === 'both' ? 'var(--accent-line)' : barColor, stat: this.countStat});
          }
          return rows;
        },
        // Kennzahlen der Einschaltungen. Summe und Mittel sind unbekannt ("—"), sobald ein Bucket keine Anzahl hat:
        // eine Teilsumme wäre falsch niedrig. Min, Max und Aktuell kommen aus den bekannten Buckets.
        get countStat() {
          const counts = this.points.map(p => p.count);
          const known = counts.filter(Number.isFinite);
          const complete = counts.length > 0 && known.length === counts.length;
          const whole = value => NumberFormat.fmt(value, 0);
          const total = complete ? known.reduce((sum, v) => sum + v, 0) : null;
          const per = countPerLabel(this.points);
          const lastCount = counts[counts.length - 1];
          return {
            last: Number.isFinite(lastCount) ? whole(lastCount) : '—',
            min: known.length ? whole(Math.min(...known)) : '—',
            max: known.length ? whole(Math.max(...known)) : '—',
            average: complete ? NumberFormat.fmt(total / counts.length, 1) + (per ? ' ' + per : '') : '—',
            sum: complete ? `${whole(total)} ${t.n('Einschaltung', 'Einschaltungen', total)}` : '—',
          };
        },
        get entityStat() {
          const values = this.points.map(p => p.value).filter(Number.isFinite);
          // Abschnitte ohne eigene Meldung (held) zählen nicht für Min/Max, außer es gibt keine anderen (legend-render.js).
          const reported = this.points.filter(p => !p.held);
          const measured = reported.length ? reported : this.points;
          const minima = measured.map(p => Number.isFinite(p.min) ? p.min : p.value).filter(Number.isFinite);
          const maxima = measured.map(p => Number.isFinite(p.max) ? p.max : p.value).filter(Number.isFinite);
          const isSwitch = this.aggregationType === 'switch';
          const hasSum = (this.aggregationType === 'counter' && !this.raw) || isSwitch;
          // Schalter-Rohwerte (Zeitstrahl, Rohwerte-Linie) sind 0/1: Min, Max und Ø sagen nichts, daher null.
          const noSpread = isSwitch && this.raw;
          // Schalter ohne Rohwerte: Bucket-Werte sind Sekunden (siehe render()).
          const asDuration = DURATION_DISPLAY || (isSwitch && !this.raw);
          const formatted = value => (asDuration ? NumberFormat.fmtDuration(value) : fmtValue(value)) + (!asDuration && UNIT ? ' ' + UNIT : '');
          const sumValue = this.raw && isSwitch ? switchOnDuration(this.points, this.windowEnd) : this.total;
          // Summe bei Schaltern ist immer eine Dauer in Sekunden (Bucket-
          // Summe der on_seconds bzw. switchOnDuration()) — unabhängig vom
          // Anzeigemodus (DURATION_DISPLAY/fmtValue greift nur, wenn die
          // Entität selbst auf "Zeit" steht) immer als h/m/s formatiert statt
          // über die generische 4-signifikante-Stellen-Rundung von
          // NumberFormat.fmt(), die bei größeren Sekundenwerten sichtbar
          // ungenau wird (z. B. 53624 → "53.620").
          const sumFormatted = isSwitch ? NumberFormat.fmtDuration(sumValue) : formatted(sumValue);
          return {
            last: values.length ? formatted(values[values.length - 1]) : '—',
            min: noSpread ? null : (minima.length ? formatted(Math.min(...minima)) : '—'),
            max: noSpread ? null : (maxima.length ? formatted(Math.max(...maxima)) : '—'),
            average: noSpread ? null : (values.length ? formatted(values.reduce((sum, v) => sum + v, 0) / values.length) : '—'),
            sum: hasSum ? (values.length ? sumFormatted : '—') : null,
          };
        },
        get canGoForward() { return this.offset < 0; },
        // "Als Chart speichern" (Optionen-Menü) — übergibt die aktuell
        // betrachtete Entität + Zeitraum-/Vergleichs-Einstellungen an
        // /charts/new, das sie als Startwerte in den (Mehrentitäten-)Chart-
        // Editor vorausfüllt statt dort blank zu starten. Auflösung gibt es
        // auf dieser Seite nicht (immer volle Auflösung) — /charts/new fällt
        // dafür serverseitig auf "Automatisch" zurück.
        get saveAsChartUrl() {
          const params = new URLSearchParams({
            entity_id: ENTITY_ID, name: DISPLAY_NAME,
            range: this.range, continuous: String(this.continuous),
            compare: String(this.compare), compare_mode: this.compareMode,
            // Darstellung mitnehmen: sonst fängt der Editor bei Null an und die
            // Wahl dieser Seite (Legende als Tabelle, Nachkommastellen …) ginge
            // beim Speichern verloren. Der Editor kennt "line" nicht: eine
            // Schalter-Entität ohne Zeitstrahl heißt dort "bar", alles andere
            // bestimmt "auto" je Serie selbst.
            chart_type: this.isState ? this.stateMode : (this.chartType === 'timeline' ? 'timeline' : (DEFAULT_CHART_TYPE === 'timeline' ? 'bar' : 'auto')),
            decimals: this.decimals,
            show_points: String(this.showPoints), show_values: String(this.showValues),
            dynamic_y_axis: String(this.dynamicYAxis), average_line: String(this.averageLine),
            area_fill: String(this.areaFill), average_style: this.averageStyle,
            chart_stats: String(this.chartStats), legend_metrics: this.legendMetrics.join(','),
            legend_style: this.legendStyle,
            ...(this.legendSize ? {legend_size: this.legendSize} : {}),
          });
          // Heatmap: auch der gezeichnete Zustand geht mit (als Rohtext, siehe
          // saved_charts.heatmap_states), sonst finge der Editor wieder bei der
          // Vorbelegung an.
          if (this.isState && this.stateMode === 'heatmap' && this.heatmapActive !== null) {
            params.set('heatmap_state', StateEntities.raw(this.states, this.heatmapActive));
          }
          // Eine vergangene Periode (z. B. 2025) geht als fester Zeitraum mit:
          // ein Tag darin (Mitte des Fensters) statt des Versatzes, siehe
          // saved_charts.period_anchor. Die laufende Periode bleibt "immer
          // aktuell". Diese Seite selbst merkt sich die Periode nicht.
          if (this.offset !== 0 && this.windowStart != null && this.windowEnd != null) {
            params.set('anchor', PeriodNavigation.anchorDate(PeriodNavigation.anchorForWindow(this.windowStart, this.windowEnd, false)));
          }
          return `${BASE}/charts/new?${params}`;
        },
        get comparePreviousLabel() {
          return previousPeriodLabel(this.range);
        },
        get compareYearLabel() {
          return previousYearPeriodLabel(this.range);
        },
        // Blendet die zweite Menüzeile aus, wo sie nichts Eigenes aussagt
        // (siehe COMPARE_YEAR_RANGES).
        get compareYearAvailable() {
          return compareYearAvailable(this.range);
        },
        // Zeigt im Button selbst, WELCHER Vergleich aktiv ist (statt nur
        // t("Vergleichen") + separatem Auswahl-Segment daneben) — passt sich wie
        // die beiden Label-Getter oben automatisch an den Zeitraum an.
        get compareButtonLabel() {
          if (!this.compare) return t('Vergleichen');
          return this.compareMode === 'year' ? this.compareYearLabel : this.comparePreviousLabel;
        },
        // Eigener Link der Entität (entity-link.js) für den gezeigten Zeitraum, null = kein Knopf.
        get ownLink() {
          return OWN_LINK && EntityLink.build(OWN_LINK.url, this.loadError ? null : this.linkPeriod, {entityId: ENTITY_ID, name: DISPLAY_NAME});
        },
        // Diese Seite mit dem gezeigten Zeitraum, für die Rückkehr aus Home Assistant (ha-link.js). Ohne „Rollierend“ als Datum
        // wie bei den Sprüngen aus Wetter und Energie; eine Stunde nennt erst der Versatz.
        returnUrl() {
          const url = new URL(location.href);
          const p = this.linkPeriod;
          if (!p) return url.href;
          const set = (key, value) => value == null ? url.searchParams.delete(key) : url.searchParams.set(key, value);
          const middle = PeriodNavigation.anchorForWindow(p.start, p.end, p.offset === 0);
          set('range', p.range);
          set('date', p.continuous ? null : PeriodNavigation.anchorDate(middle));
          set('offset', p.continuous || p.range === 'hour' ? p.offset : null);
          return url.href;
        },
        get periodLabel() {
          return formatPeriodLabel(this.range, this.continuous, this.windowStart, this.windowEnd, this.offset, this.isCurrent);
        },
        // Einzige Stelle, an der die Schwelle ausgewertet wird — render() liest
        // sie hier ab, statt die Bedingung ein zweites Mal hinzuschreiben.
        // Der Zeitstrahl ist ausgenommen: dort geht es nicht um Komfort,
        // sondern um Sichtbarkeit (Begründung bei seiner dataZoom-Angabe in
        // renderTimeline()), und die Zahl der Segmente sagt darüber nichts.
        // Meldung, wenn das Laden scheitert: bei Rohwerten ist die häufigste Ursache die Grenze von 100.000 Werten (413).
        get loadErrorText() {
          return this.loadErrorTooMany ? t('Zu viele Rohwerte für diesen Zeitraum. Wähle einen kürzeren Zeitraum oder schalte „Rohwerte“ aus.') : t('Die Daten konnten nicht geladen werden.');
        },
        get zoomAvailable() {
          if (this.isState) return this.stateMode === 'timeline';
          return this.chartType === 'timeline' || this.points.length > ChartZoom.minPoints || this.refineCapable;
        },
        // Feinere Werte beim Hineinzoomen (Roadmap 1.100): nur für eine Messwert-Linie in gruppierter Ansicht; Zähler und
        // Schalter behalten ihre Zeiträume (Deltas und Dauern neben Zählerständen wären eine andere Aussage), ebenso
        // Vergleich, Rohwerte (schon fein) und „Werte anzeigen“ (zu viele Beschriftungen).
        get refineCapable() {
          return !this.isState && this.aggregationType === 'standard' && this.chartType === 'line' && !this.raw
            && !this.compare && !this.showValues && ['hour', 'day', 'week', 'month'].includes(this.range)
            && this.points.length > 2;
        },
        get chartIsTimeline() {
          return this.isState ? this.stateMode === 'timeline' : this.chartType === 'timeline';
        },
        // Steht dauerhaft unter dem Chart, weil er zwei Dinge auf einmal sagt,
        // von denen das erste ein Datenzustand ist: WIE VIELE Punkte gerade
        // gezeichnet sind und ob sich daran etwas vergrößern lässt. Damit ist
        // er `hint-status` und kein erklärender Hinweis — er darf nicht hinter
        // den Info-Knopf (siehe "Hinweistexte: drei Rollen" in
        // docs/frontend.md). Ohne ihn bliebe der graue Ausschnitts-Chip in der
        // Werkzeugleiste unerklärt: dass er nicht anklickbar ist, hat einen
        // Grund, und der steht hier.
        get zoomHint() {
          const geste = ChartZoom.gestureHint({buttons: true});
          if (this.isState && this.stateMode === 'heatmap') {
            return t('Dunkler heißt: öfter in diesem Zustand. Blasse Zellen haben weniger als 3 Beobachtungen.');
          }
          if (this.isState && this.stateMode === 'donut') {
            return t('Anteile des gewählten Zeitraums.');
          }
          if (this.isState && this.stateMode !== 'timeline') {
            return t('Ein Klick auf einen Balken öffnet diesen Zeitraum.');
          }
          if (this.isState && this.tlServer) {
            return t('Jede Spalte zeigt die Anteile der Zustände in dieser Zeitspanne. Die Spalten sind für den ganzen Zeitraum vorgerechnet, Zoomen macht sie nur breiter.');
          }
          if (this.isState && this.tlCondensed) {
            return t('Jede Spalte zeigt die Anteile der Zustände in dieser Zeitspanne — {geste}, bis die einzelnen Abschnitte sichtbar werden.', {geste});
          }
          if (this.isState) {
            return t('Kurze Zustände sind schmaler als ein Bildpunkt — {geste}.', {geste});
          }
          if (this.chartType === 'timeline') {
            return t('Kurze Schaltvorgänge sind schmaler als ein Bildpunkt — {geste}.', {geste});
          }
          const einzeln = this.points.length === 1;
          const punkte = t.n('{count} Datenpunkt', '{count} Datenpunkte', this.points.length, {count: this.points.length.toLocaleString(NUMBER_LOCALE)});
          const stand = {
            loading: t('Lädt feinere Werte …'),
            raw: t('Im Ausschnitt: Rohwerte.'),
            thinned: t('Im Ausschnitt: Rohwerte, auf die Chartbreite ausgedünnt (kleinster und größter Wert je Bildpunkt).'),
            toolarge: t('Feinere Werte gibt es, wenn höchstens {days} Tage zu sehen sind.', {days: ZoomRefine.MAX_WINDOW_SECONDS / 86400}),
            error: t('Feinere Werte konnten nicht geladen werden.'),
            limit: t('Für einen Teil der Serien sind es zu viele Rohwerte, sie bleiben grob.'),
          }[this.refineState];
          if (stand && this.zoomRange) return stand;
          if (this.zoomAvailable && this.refineCapable) return t('{punkte} — {geste}; beim Hineinzoomen werden feinere Werte nachgeladen.', {punkte, geste});
          if (this.zoomAvailable) return t('{punkte} — {geste}.', {punkte, geste});
          // "alle einzeln sichtbar" passt nicht zu einem einzelnen Punkt, und
          // den gibt es wirklich: eine Stundenansicht einer selten meldenden
          // Entität hat oft genau einen.
          return einzeln
            ? t('{punkte} — Hineinzoomen ist hier nicht nötig.', {punkte})
            : t('{punkte}, alle einzeln sichtbar — Hineinzoomen ist hier nicht nötig.', {punkte});
        },
        // Ohne Zoom ein fester Text statt eines leeren Knopfes: der Chip bleibt
        // wie die Zeitraum-Knöpfe daneben immer im Layout stehen und wird nur
        // deaktiviert (siehe Kommentar zu .toolbars in entity_detail.css) —
        // dann braucht er auch ohne Ausschnitt eine Beschriftung.
        get zoomLabel() {
          return ChartZoom.rangeLabel(this.zoomRange);
        },
        get markedLabel() {
          if (!this.markedTotal) return t('Keine Markierungen');
          return t.n('{count} markiert', '{count} markiert', this.markedTotal);
        },
        // --- Zustands-Entitäten ---------------------------------------------
        // Abschnitte {s, e, idx, key} in Sekunden über den ganzen geladenen
        // Zeitraum. key ist der Beginn des Abschnitts und verbindet Band im
        // Zeitstrahl und Zeile im Protokoll. Der letzte Abschnitt reicht bis
        // zum Fensterende (bei der laufenden Periode: jetzt).
        // Gibt es etwas zu zeichnen? Bei Zuständen auch ohne Rohwechsel: in Jahr und
        // Dekade bricht die Rohabfrage über der Grenze ab, Anteile und Spalten
        // kommen trotzdem.
        get hasData() {
          return this.points.length > 0
            || (this.isState && (this.sharePoints.length > 0 || (this.stateColumns || []).length > 0));
        },
        get stateSegments() {
          if (!this.isState) return [];
          return StateEntities.segments(this.points, this.windowEnd);
        },
        // Buckets für Anteile/Wechsel: ab dem Monat vom Server (exakt aus den
        // Rollups, auch wo die Rohwerte gekappt wären), darunter aus den
        // Rohwechseln im Browser.
        get stateBuckets() {
          if (!this.isState) return [];
          if (StateEntities.SERVER_SHARE_RANGES.includes(this.range)) {
            return StateEntities.bucketsFromShares(this.sharePoints);
          }
          const [bucketStart, bucketNext] = StateEntities.RANGE_BUCKETS[this.range]();
          return StateEntities.bucketsFromSegments(this.stateSegments, bucketStart, bucketNext);
        },
        // Bezugsfenster für Legende, Kennzahlen und Protokoll: der gezoomte
        // Ausschnitt, sonst der ganze Zeitraum (ROADMAP 1.29: Zoom grenzt alles
        // unter dem Chart ein).
        get stateWindow() {
          if (this.zoomRange) return {a: this.zoomRange.start / 1000, b: this.zoomRange.end / 1000};
          return {a: this.windowStart ?? 0, b: this.windowEnd ?? 0};
        },
        get stateSummary() {
          // Ohne Zoom ab dem Monat aus den Server-Buckets: die Rohwechsel eines
          // Jahrzehnts können gekappt sein, die Rollups nicht. Der längste
          // Abschnitt kommt weiter aus den Rohwechseln, das Rollup kennt ihn nicht.
          if (this.sharePoints.length && !this.zoomRange) {
            const rows = StateEntities.totals(this.stateBuckets, this.states);
            let longest = null;
            for (const seg of this.stateSegments) {
              if (seg.idx !== STATE_UNAVAILABLE && (!longest || seg.e - seg.s > longest.seconds)) {
                longest = {idx: seg.idx, seconds: seg.e - seg.s};
              }
            }
            const na = rows.find(row => row.idx === STATE_UNAVAILABLE);
            return {
              rows,
              changes: rows.reduce((sum, row) => sum + row.entries, 0),
              longest,
              unavailable: na ? na.seconds : 0,
            };
          }
          const {a, b} = this.stateWindow;
          const total = Math.max(b - a, 1);
          const seconds = new Map();
          const entries = new Map();
          let changes = 0;
          let longest = null;
          for (const seg of this.stateSegments) {
            const s = Math.max(seg.s, a);
            const e = Math.min(seg.e, b);
            if (!(e > s)) continue;
            seconds.set(seg.idx, (seconds.get(seg.idx) || 0) + (e - s));
            if (seg.s >= a) {
              entries.set(seg.idx, (entries.get(seg.idx) || 0) + 1);
              changes += 1;
            }
            if (seg.idx !== STATE_UNAVAILABLE && (!longest || e - s > longest.seconds)) {
              longest = {idx: seg.idx, seconds: e - s};
            }
          }
          // Reihenfolge = Index, "nicht verfügbar" zuletzt (ROADMAP 1.29).
          const order = this.states.map(st => st.idx).filter(idx => seconds.has(idx));
          return {
            rows: order.map(idx => ({
              idx, seconds: seconds.get(idx), share: seconds.get(idx) / total * 100, entries: entries.get(idx) || 0,
            })),
            // Der erste Abschnitt im Fenster ist ein Zustand, kein Wechsel.
            changes: Math.max(changes - 1, 0),
            longest,
            unavailable: seconds.get(STATE_UNAVAILABLE) || 0,
          };
        },
        get stateLogRows() {
          const {a, b} = this.stateWindow;
          return this.stateSegments
            .filter(seg => !this.hiddenStates.includes(seg.idx) && seg.e > a && seg.s < b)
            .reverse();
        },
        // Protokoll nach Tagen gruppiert (ab einem Zeitraum über einen Tag), der
        // jüngste zuerst. Die beiden neuesten Tage sind offen, ältere zu, bis
        // man sie öffnet (stateLogDays hält nur die eigenen Umschaltungen).
        get stateLogGroups() {
          const rows = this.stateLogRows;
          if (['hour', 'day'].includes(this.range)) {
            // Kein Tag, den man zerschneiden könnte: einfach seitenweise.
            const groups = [];
            for (let i = 0; i < rows.length; i += STATE_LOG_PAGE) groups.push({key: `all${i}`, segs: rows.slice(i, i + STATE_LOG_PAGE), open: true});
            return {multiDay: false, groups: groups.length ? groups : [{key: 'all', segs: [], open: true}]};
          }
          const byDay = new Map();
          rows.forEach(seg => {
            const key = new Date(seg.s * 1000).toDateString();
            if (!byDay.has(key)) byDay.set(key, []);
            byDay.get(key).push(seg);
          });
          const groups = [...byDay].map(([key, segs], order) => ({
            key, segs, open: key in this.stateLogDays ? this.stateLogDays[key] : order < 2,
          }));
          return {multiDay: true, groups};
        },
        // Seiten zu je höchstens STATE_LOG_PAGE ausgeklappten Zeilen. Ein Tag
        // wird nie getrennt: er kommt ganz auf eine Seite, ein größerer Tag
        // bekommt eine eigene. Zugeklappte Tage kosten nichts.
        get stateLogPages() {
          const pages = [];
          let cur = null, used = 0;
          this.stateLogGroups.groups.forEach(g => {
            const cost = g.open ? g.segs.length : 0;
            if (!cur || (used > 0 && used + cost > STATE_LOG_PAGE)) {
              cur = [];
              used = 0;
              pages.push(cur);
            }
            cur.push(g);
            used += cost;
          });
          return pages;
        },
        get stateLogPageNo() {
          return Math.min(this.stateLogPage, Math.max(this.stateLogPages.length - 1, 0));
        },
        // Protokoll-Einträge: Tageskopf (mit Mini-Leiste der Zusammensetzung)
        // und darunter die Abschnitte als Zeitspanne mit Dauerbalken,
        // nur die aktuelle Seite.
        get stateLogItems() {
          const {multiDay} = this.stateLogGroups;
          const groups = this.stateLogPages[this.stateLogPageNo] || [];
          const longest = this.stateLogRows.reduce((m, seg) => Math.max(m, seg.e - seg.s), 1);
          const mkRow = seg => ({
            type: 'row', id: `r${seg.key}`, seg,
            span: `${this.fmtStateTime(seg.s)} – ${this.stateRunning(seg) ? t('jetzt') : this.fmtStateTime(seg.e)}`,
            bar: `width:${Math.max((seg.e - seg.s) / longest * 100, 1.5)}%;${stateSwatchStyle(seg.idx)}`,
          });
          const items = [];
          groups.forEach(g => {
            if (multiDay) {
              const total = g.segs.reduce((sum, seg) => sum + (seg.e - seg.s), 0) || 1;
              const count = g.segs.length;
              items.push({
                type: 'day', id: `d${g.key}`, key: g.key, open: g.open,
                label: new Date(g.segs[0].s * 1000).toLocaleDateString(LOCALE, {weekday: 'short', day: '2-digit', month: '2-digit'}),
                countLabel: t.n('{count} Abschnitt', '{count} Abschnitte', count),
                strip: [...g.segs].reverse().map(seg => ({key: seg.key, style: `width:${(seg.e - seg.s) / total * 100}%;${stateSwatchStyle(seg.idx)}`})),
              });
            }
            if (!g.open) return;
            g.segs.forEach(seg => items.push(mkRow(seg)));
          });
          return items;
        },
        toggleLogDay(key, open) { this.stateLogDays = {...this.stateLogDays, [key]: !open}; },
        get stateLogTitle() {
          const count = this.stateLogRows.length.toLocaleString(NUMBER_LOCALE);
          return this.zoomRange
            ? t('Wechsel-Protokoll · {count} im Ausschnitt', {count})
            : t('Wechsel-Protokoll · {count}', {count});
        },
        get stateKpiText() {
          const sum = this.stateSummary;
          const parts = [t.n('{count} Wechsel', '{count} Wechsel', sum.changes, {count: sum.changes.toLocaleString(NUMBER_LOCALE)})];
          if (sum.longest) {
            parts.push(t('längster Abschnitt {dauer} ({zustand})', {
              dauer: NumberFormat.fmtDuration(sum.longest.seconds), zustand: this.stateLabel(sum.longest.idx),
            }));
          }
          parts.push(t('nicht verfügbar {dauer}', {dauer: NumberFormat.fmtDuration(sum.unavailable)}));
          return parts.join(' · ');
        },
        stateLabel(idx) {
          if (idx === STATE_UNAVAILABLE) return t('nicht verfügbar');
          const st = this.states.find(x => x.idx === idx);
          return st ? (st.label || st.text) : String(idx);
        },
        stateRaw(idx) {
          const st = this.states.find(x => x.idx === idx);
          return st ? st.text : '';
        },
        stateSwatch(idx) { return stateSwatchStyle(idx); },
        stateShare(row) { return StateEntities.fmtShare(row.share); },
        setStateMode(mode) {
          this.stateModeChosen = mode;
          if (mode === this.stateMode) return;
          this.stateMode = mode;
          this.zoomRange = null;
          // Die Heatmap hat eigene Daten; die anderen Ansichten haben ihre
          // schon geladen.
          if (mode === 'heatmap' && this.heatmapCells === null) this.load();
          else if (mode === 'timeline' && this.stateColumns === null && StateEntities.COLUMN_RANGES.includes(this.range)) this.load();
          else this.render();
        },
        // Heatmap gibt es ab dem Monat (siehe stateModeFor).
        get heatmapAvailable() { return StateEntities.SERVER_SHARE_RANGES.includes(this.range); },
        // Gezeichneter Zustand: die Wahl, solange sie in den Zellen vorkommt,
        // sonst der mit der größten Streuung.
        get heatmapActive() {
          if (!this.heatmapCells) return null;
          if (this.heatmapState !== null && StateEntities.heatmapStates(this.heatmapCells).has(this.heatmapState)) {
            return this.heatmapState;
          }
          return StateEntities.heatmapDefault(this.heatmapCells);
        },
        // In der Heatmap wählt die Legende den gezeichneten Zustand (genau
        // einen, "nicht verfügbar" nicht), sonst blendet sie Zustände aus.
        chipInactive(idx) {
          return this.stateMode === 'heatmap' ? idx !== this.heatmapActive : this.hiddenStates.includes(idx);
        },
        chipPressed(idx) { return (!this.chipInactive(idx)).toString(); },
        stateChip(idx) {
          if (this.stateMode !== 'heatmap') return this.toggleState(idx);
          if (idx === STATE_UNAVAILABLE) return;
          this.heatmapState = idx;
          this.render();
        },
        fmtStateDuration(seconds) { return NumberFormat.fmtDuration(seconds); },
        fmtStateTime(ts) {
          return new Date(ts * 1000).toLocaleTimeString(LOCALE, {hour: '2-digit', minute: '2-digit'});
        },
        stateRunning(seg) { return this.isCurrent && seg.e >= (this.windowEnd ?? 0); },
        toggleState(idx) {
          const i = this.hiddenStates.indexOf(idx);
          if (i >= 0) this.hiddenStates.splice(i, 1);
          else this.hiddenStates.push(idx);
          this.render();
        },
        // Hover über eine Protokollzeile: Band im Zeitstrahl einrahmen.
        highlightState(key) {
          this.stateHot = key;
          if (!chartInstance || !this.chartIsTimeline) return;
          const seg = key == null ? null : this.stateSegments.find(x => x.key === key);
          chartInstance.setOption({series: [{id: 'main'}, {id: 'hl', data: seg ? [[0, seg.s * 1000, seg.e * 1000]] : []}]});
        },
        // Klick auf ein Band: zur Zeile springen (auf deren Seite blättern).
        focusStateRow(key) {
          if (!this.stateLog) this.stateLog = true;
          const group = this.stateLogGroups.groups.find(g => g.segs.some(seg => seg.key === key));
          if (!group) return;
          if (!group.open) this.stateLogDays = {...this.stateLogDays, [group.key]: true};
          const page = this.stateLogPages.findIndex(pg => pg.some(g => g.segs.some(seg => seg.key === key)));
          if (page >= 0) this.stateLogPage = page;
          this.stateHot = key;
          this.$nextTick(() => {
            const row = document.querySelector(`.state-log [data-key="${key}"]`);
            if (row) row.scrollIntoView({block: 'nearest', behavior: 'smooth'});
          });
        },
        toggleMarked() {
          this.showMarked = !this.showMarked;
          this.load();
          this.saveChartOptions();
        },
        resetZoom() {
          if (!chartInstance) return;
          ChartZoom.reset(chartInstance);
          this.zoomRange = null;
        },
        // Knöpfe − (factor 2) und + (0.5), siehe _zoom_buttons.html.
        zoomBy(factor) {
          const range = ChartZoom.scaled(this.zoomRange, factor, ...this.zoomLimits, Date.now());
          if (range) ChartZoom.select(chartInstance, range); else this.resetZoom();
        },
        get zoomLimits() { return [this._zoomFrom ?? null, this.periodEnd != null ? this.periodEnd * 1000 - 1000 : null]; },
        get canZoomIn() { return ChartZoom.canZoomIn(this.zoomRange, ...this.zoomLimits); },

        setRange(key) {
          // Zweitfunktion der schon aktiven Stufe: zurück auf die laufende
          // Periode. Sie ersetzt den früheren "Jetzt"-Knopf, der dauerhaft
          // Platz in der Leiste belegte und die meiste Zeit deaktiviert war —
          // dieselbe Geste kennt das Energiedashboard schon (setRange() in
          // energiedashboard.js). Steht die Ansicht bereits auf "jetzt",
          // passiert wie bisher nichts.
          if (key === this.range) {
            if (this.offset !== 0) this.goToNow();
            return;
          }
          // Nicht auf offset=0 ("jetzt") zurückspringen: Aus dem tatsächlich
          // angezeigten Serverfenster einen zeitlichen Anker bilden und diesen
          // in den Offset der neuen Auflösung übersetzen. So bleibt beim
          // Zoomen Tag→Stunde das Datum, Woche→Tag die Woche usw. erhalten.
          const anchorMs = this._rangeAnchorMs ?? PeriodNavigation.anchorForWindow(
            this.windowStart, this.windowEnd, this.isCurrent
          );
          this._rangeAnchorMs = anchorMs;
          const nextOffset = PeriodNavigation.offsetForRange(key, anchorMs);
          this.range = key;
          this.compare = false;
          // Sonst bliebe ein "Vorjahres…"-Modus an einem Zeitraum stehen, der
          // ihn gar nicht mehr anbietet — sichtbar würde das erst indirekt,
          // etwa in der Vorbelegung von saveAsChartUrl.
          if (!compareYearAvailable(key)) this.compareMode = 'previous';
          // Der Zeitstrahl zeichnet AN/AUS-Übergänge und braucht Rohwerte in
          // jedem Zeitraum — sonst kämen gebucketete Daten, bis man auf
          // Balken und zurück schaltet.
          this.raw = this.chartType === 'timeline';
          if (this.isState) this.stateMode = stateModeFor(key, this.stateModeChosen);
          this.offset = nextOffset;
          this.continuous = false;
          this.load();
        },
        goBack() { this._rangeAnchorMs = null; this.offset -= 1; this.load(); },
        goForward() {
          if (this.canGoForward) { this._rangeAnchorMs = null; this.offset += 1; this.load(); }
        },
        goToNow() { this._rangeAnchorMs = null; this.offset = 0; this.load(); },
        // Optionen-Menü (Konzept "Pro Entität speicherbare Chart-Optionen") —
        // kein Speichern-Button, jede Änderung im Menü sendet sofort den
        // gesamten aktuellen Options-Stand. Die Anzeige hat sich schon
        // (optimistisch, über die reaktiven Alpine-Felder) geändert und wird
        // bei einem Fehler nicht zurückgedreht — beim nächsten Laden der
        // Seite greift wieder der zuletzt tatsächlich gespeicherte Stand.
        // Gesagt wird es aber: vorher blieb ein 4xx/5xx (fetch() wirft dabei
        // nicht) wie ein Netzwerkfehler völlig stumm, die Einstellung sah
        // gespeichert aus und war beim nächsten Besuch weg.
        async saveChartOptions() {
          let response = null;
          try {
            response = await fetch(`${BASE}/entities/${ENTITY_ID}/chart-options`, {
              method: 'POST',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({
                continuous: this.storedContinuous ?? this.continuous, raw: this.raw, chart_type: this.chartType,
                show_points: this.showPoints, show_values: this.showValues,
                dynamic_y_axis: this.dynamicYAxis, chart_stats: this.chartStats,
                show_marked: this.showMarked,
                average_line: this.averageLine,
                legend_metrics: this.legendMetrics, legend_style: this.legendStyle, legend_size: this.legendSize,
                decimals: this.decimals, state_log: this.stateLog,
                area_fill: this.areaFill, average_style: this.averageStyle,
                // Nur eine eigene Wahl speichern: ohne sie folgt die Ansicht weiter dem Anzeigemodus der Entität.
                switch_metric: this.switchMetric === SWITCH_METRIC_DEFAULT ? '' : this.switchMetric,
              }),
            });
          } catch (e) {
            // Netzwerkfehler: wie ein Fehlerstatus, siehe unten.
          }
          if (!response || !response.ok) {
            appAlert(t('Chart-Optionen konnten nicht gespeichert werden'));
          }
        },
        // "Auf Standard zurücksetzen" (Optionen-Menü, Aktionen) — wirft die
        // individuelle Übersteuerung dieser Entität weg und lädt die Seite
        // neu, damit alle Felder wieder die (dann wieder live geltenden)
        // globalen Defaults zeigen, statt sie hier einzeln nachzubauen.
        async resetChartOptions() {
          let response = null;
          try {
            response = await fetch(`${BASE}/entities/${ENTITY_ID}/chart-options/reset`, {method: 'POST'});
          } catch (e) {
            // Netzwerkfehler: wie ein Fehlerstatus, siehe unten.
          }
          // Neu laden in jedem Fall — die Seite zeigt danach den tatsächlich
          // gespeicherten Stand. Ein Fehlschlag wird vorher gemeldet, sonst
          // sähe ein unverändertes Neuladen wie ein gelungenes Zurücksetzen aus.
          if (!response || !response.ok) {
            await appAlert(t('Chart-Optionen konnten nicht zurückgesetzt werden'));
          }
          location.reload();
        },
        // Vergleicht den aktuellen (reaktiven) Options-Stand gegen die
        // globalen Startwerte — chart_type dabei aufgelöst wie oben bei
        // chartType, da CHART_DEFAULTS.chart_type "auto" sein kann, this.
        // chartType aber nie.
        hasCustomOptions() {
          const defaultChartType = CHART_DEFAULTS.chart_type === 'auto' ? DEFAULT_CHART_TYPE : CHART_DEFAULTS.chart_type;
          return (
            (this.storedContinuous ?? this.continuous) !== CHART_DEFAULTS.continuous ||
            this.raw !== (defaultChartType === 'timeline' && this.chartType === 'timeline' ? true : CHART_DEFAULTS.raw) ||
            this.chartType !== defaultChartType ||
            this.showPoints !== CHART_DEFAULTS.show_points ||
            this.showValues !== CHART_DEFAULTS.show_values ||
            this.dynamicYAxis !== CHART_DEFAULTS.dynamic_y_axis ||
            this.chartStats !== CHART_DEFAULTS.chart_stats ||
            this.showMarked !== CHART_DEFAULTS.show_marked ||
            this.averageLine !== CHART_DEFAULTS.average_line ||
            this.areaFill !== CHART_DEFAULTS.area_fill ||
            this.averageStyle !== CHART_DEFAULTS.average_style ||
            this.legendStyle !== CHART_DEFAULTS.legend_style ||
            this.legendSize !== (CHART_DEFAULTS.legend_size || '') ||
            this.decimals !== CHART_DEFAULTS.decimals ||
            this.stateLog !== (CHART_DEFAULTS.state_log !== false) ||
            (this.aggregationType === 'switch' && this.switchMetric !== (CHART_DEFAULTS.switch_metric || SWITCH_METRIC_DEFAULT)) ||
            JSON.stringify([...this.legendMetrics].sort()) !== JSON.stringify([...CHART_DEFAULTS.legend_metrics].sort())
          );
        },
        // Nachkommastellen-Wahl (Optionen-Menü, Darstellung) — aktualisiert
        // DECIMALS (von fmtValue() gelesen) sofort mit, ein Neuladen reicht
        // sonst nicht: der Chart selbst braucht dafür kein neues /api/query
        // (nur die Formatierung ändert sich), deshalb render() statt load().
        setDecimals(value) {
          this.decimals = value;
          DECIMALS = decimalsStringToInt(value);
          this.render();
          this.saveChartOptions();
        },
        toggleContinuous() {
          this._rangeAnchorMs = null;
          this.storedContinuous = null;
          this.continuous = !this.continuous;
          this.load();
          this.saveChartOptions();
        },
        setCompareMode(mode) {
          this.compare = true;
          this.compareMode = mode;
          this.raw = false;
          this.compareMenuOpen = false;
          this.load();
        },
        disableCompare() {
          this.compare = false;
          this.compareMenuOpen = false;
          this.load();
        },
        // Raw-Modus (Konzept Abschnitt 06/10 "Hohe Dichte") zeigt Einzelmesswerte
        // statt Buckets — ein Periodenvergleich zweier Rohwert-Serien ergibt kaum
        // lesbaren Sinn, deshalb schließen sich beide Modi gegenseitig aus, und
        // Balken (eine Bucket-Summe pro Balken) weichen automatisch der Linie.
        toggleRaw() {
          this.raw = !this.raw;
          if (this.raw) { this.compare = false; this.chartType = 'line'; }
          this.load();
          this.saveChartOptions();
        },

        // Diagrammtyp-Wahl (Linie/Balken/Zeitstrahl) — eigene Methode statt
        // wie bisher direkt im Klick-Handler, weil "Zeitstrahl" zusätzlich
        // Rohwerte erzwingt (er zeichnet AN/AUS-Übergänge, keine Buckets) und
        // "Balken" Rohwerte ausschließt (Bucket-Summen ergeben nur gebuckelt
        // Sinn) — die drei Buttons bleiben dadurch IMMER klickbar (kein
        // :disabled="raw" mehr nötig, das Zeitstrahl↔Linie/Balken sonst
        // gegenseitig blockiert hätte), jeder Klick stellt raw/compare
        // selbst passend ein.
        setChartType(type) {
          this.chartType = type;
          if (type === 'timeline') {
            this.raw = true;
            this.compare = false;
          } else if (type === 'bar') {
            this.raw = false;
          }
          this.load();
          this.saveChartOptions();
        },

        // silent: Nachladen im Hintergrund (Chip) — keine "Lädt …"-Anzeige, ein Fehler lässt den Chart
        // stehen, und gezeichnet wird ohne Animation.
        async load({silent = false} = {}) {
          // Schutz gegen Race-Bedingungen: wenn schnell zwischen Zeiträumen geklickt
          // wird, kann eine ältere Anfrage nach einer neueren zurückkommen — ohne
          // diese Prüfung würde dann kurzzeitig der falsche Zeitraum gerendert
          // (Achsen-Skalierung/Daten aus zwei verschiedenen Anfragen gemischt).
          const requestId = ++this._requestId;
          if (!silent) {
            this.closePick();
            this.loading = true;
            this.loadError = false;
            this.loadErrorTooMany = false;
          }
          const params = new URLSearchParams({
            entity_id: ENTITY_ID, range: this.range, offset: String(this.offset),
            continuous: String(this.continuous), compare: String(this.compare),
            // /api/query kennt nur "line"/"bar" (siehe api_query in main.py) — im
            // Zeitstrahl-Modus wird ohnehin immer raw=true gesendet, wofür der
            // Server chart_type unbeachtet lässt, daher hier "line" als gültiger
            // Platzhalter statt des ungültigen Werts "timeline".
            compare_mode: this.compareMode, raw: String(this.raw),
            chart_type: this.chartType === 'timeline' ? 'line' : this.chartType,
          });
          // Nur anfordern, wenn die Anzeige auch eingeschaltet ist: die
          // Markierungen kosten serverseitig einen eigenen Lauf über Hot Buffer
          // und Archiv, und im Normalfall (Entität ohne offene Markierungen)
          // wäre der Ertrag eine leere Liste.
          if (this.showMarked) params.set('marked', 'true');
          // Zustände ab dem Monat: zusätzlich die Anteile je Bucket, parallel
          // zu den Rohwechseln (raw bleibt bei Zuständen immer true).
          const shareParams = new URLSearchParams(params);
          shareParams.set('raw', 'false');
          shareParams.delete('marked');
          const wantShares = this.isState && StateEntities.SERVER_SHARE_RANGES.includes(this.range);
          // Heatmap: zusätzlich Zeit je Wochentag und Stunde. Legende und
          // Kennzahlen kommen weiter aus den Anteilen.
          const wantHeatmap = wantShares && this.stateMode === 'heatmap';
          const heatmapParams = new URLSearchParams(shareParams);
          heatmapParams.set('heatmap', 'true');
          heatmapParams.set('compare', 'false');
          // Zeitstrahl in Jahr/Dekade: zusätzlich Spalten vom Server, so breit wie der Chart.
          const wantColumns = this.isState && this.stateMode === 'timeline' && StateEntities.COLUMN_RANGES.includes(this.range);
          const columnsParams = new URLSearchParams(shareParams);
          columnsParams.set('columns', 'true');
          columnsParams.set('compare', 'false');
          const chartEl = document.getElementById('chart');
          columnsParams.set('px', String(Math.max(60, Math.round((chartEl ? chartEl.clientWidth : 600) - 30))));
          let res, shareRes, heatmapRes, columnsRes, data, shareData, heatmapData, columnsData;
          try {
            [res, shareRes, heatmapRes, columnsRes] = await Promise.all([
              fetch(`${BASE}/api/query?${params}`),
              wantShares ? fetch(`${BASE}/api/query?${shareParams}`) : Promise.resolve(null),
              wantHeatmap ? fetch(`${BASE}/api/query?${heatmapParams}`) : Promise.resolve(null),
              wantColumns ? fetch(`${BASE}/api/query?${columnsParams}`) : Promise.resolve(null),
            ]);
            shareData = shareRes && shareRes.ok ? await shareRes.json() : null;
            heatmapData = heatmapRes && heatmapRes.ok ? await heatmapRes.json() : null;
            columnsData = columnsRes && columnsRes.ok ? await columnsRes.json() : null;
            // Die Rohabfrage bricht bei zu vielen Wechseln mit einem Fehler ab: dann ohne Punkte weiter, sofern Anteile
            // oder Spalten die Anzeige tragen. Sonst ist es ein Fehler (z. B. ein einzelnes 503 bei belegtem Index), kein
            // leerer Zeitraum: Weiterverarbeiten setzte Fenster und „aktuell“ auf undefined, das Chart leer und das
            // Nachladen dauerhaft auf „vergangen“ (Code-Review F-M1). Der Chart-Editor macht es genauso.
            if (!res.ok && !shareData && !columnsData) {
              if (requestId === this._requestId && (!silent || this.loading)) {
                this.loading = false;
                this.loadError = true;
                this.loadErrorTooMany = res.status === 413 && this.raw;
              }
              return;
            }
            data = res.ok ? await res.json() : {};
          } catch (error) {
            // Netzwerkfehler oder ein 502 vom Proxy mit HTML statt JSON: sonst bliebe "Lädt …" für immer stehen.
            if (requestId === this._requestId && (!silent || this.loading)) {
              this.loading = false;
              this.loadError = true;
            }
            return;
          }
          if (requestId !== this._requestId) return; // eine neuere Anfrage ist schon unterwegs/angekommen
          this.sharePoints = shareData && shareData.chart_type === 'shares' ? shareData.points : [];
          this.heatmapCells = heatmapData && heatmapData.chart_type === 'heatmap' ? heatmapData.cells || [] : null;
          this.stateColumns = columnsData && columnsData.chart_type === 'columns' ? columnsData.columns || [] : null;
          this.stateColumnsDt = columnsData ? columnsData.dt : 0;
          // Fenster und Zustandsliste vom Roh-Ergebnis, fehlt es (Abfrage abgebrochen), von den Anteilen oder Spalten.
          const meta = data.window_start != null ? data : (shareData || columnsData || data);
          this.points = data.points || [];
          // Neue Daten: nachgeladene Fenster gehören zu den alten.
          if (this._refine) this._refine.reset();
          this.comparePoints = data.compare_points || [];
          this.compareWindowStart = data.compare_window_start ?? null;
          this.compareWindowEnd = data.compare_window_end ?? null;
          this.aggregationType = meta.aggregation_type;
          this.states = meta.states || [];
          this.stateLogPage = 0;
          this.stateLogDays = {};
          this.windowStart = meta.window_start;
          this.windowEnd = meta.window_end;
          this.periodEnd = meta.period_end ?? meta.window_end;
          this.isCurrent = meta.is_current;
          this.linkPeriod = {range: this.range, continuous: this.continuous, start: this.windowStart, end: this.periodEnd, offset: this.offset};
          this.markedRanges = data.marked_ranges || [];
          this.markedTotal = data.marked_total || 0;
          this.loading = false;
          this._lastRefresh = Date.now();
          if (silent) this.refreshFacts();
          this.$nextTick(() => {
            quietRender = silent;
            try { this.render(); } finally { quietRender = false; }
          });
        },

        // Kennzahlen-Leiste über dem Verlauf (_entity_facts.html) mit erneuern: Letzter Wert, Datensätze und die
        // letzte Zelle. Ohne das stünde dort bis zum nächsten Seitenaufbau „vor 1 Std.“, während der Chart neue
        // Werte zeigt. Geänderte Felder leuchten kurz auf; ein Fehler lässt die Leiste einfach stehen.
        async refreshFacts() {
          let data;
          try {
            const res = await fetch(`${BASE}/entities/${encodeURIComponent(ENTITY_ID)}/facts`, {headers: {Accept: 'application/json'}});
            if (!res.ok) return;
            data = await res.json();
          } catch (error) {
            return;
          }
          const flash = (dd) => {
            const fact = dd.closest('.entity-fact');
            if (!fact) return;
            fact.classList.remove('fact-flash');
            void fact.offsetWidth;
            fact.classList.add('fact-flash');
            setTimeout(() => fact.classList.remove('fact-flash'), 1700);
          };
          const setSmall = (dd, small) => {
            let el = dd.querySelector('small');
            if (!small) { if (el) el.remove(); return; }
            if (!el) { el = document.createElement('small'); dd.appendChild(el); }
            el.textContent = small;
          };
          const fields = {
            last: {text: data.last_ts, small: [data.last_ts_time, data.last_ago].filter(Boolean).join(' · ')},
            count: {text: data.row_count, small: data.size},
          };
          for (const key of ['last', 'count']) {
            const dd = document.querySelector(`.entity-fact dd[data-fact="${key}"]`);
            const value = fields[key];
            if (!dd || !value) continue;
            const before = dd.textContent;
            dd.replaceChildren(document.createTextNode(value.text));
            setSmall(dd, value.small);
            if (dd.textContent !== before) flash(dd);
          }
          const extraDd = document.querySelector('.entity-fact dd[data-fact="extra"]');
          const extra = data.extra;
          // Min/Max ohne Zwischenspeicher: der alte Text bleibt stehen (siehe entity_facts_values in main.py).
          if (extraDd && extra && !extra.pending) {
            const target = extraDd.querySelector('.entity-fact-text');
            if (target && target.textContent !== extra.text) {
              target.textContent = extra.text;
              flash(extraDd);
            }
          }
        },

        // Grund, warum das Nachladen gerade ruht: null (läuft), 'off' (abgeschaltet), 'zoom' (ein Ausschnitt ist
        // gewählt, ein Neuzeichnen würde ihn verwerfen) oder 'past' (abgeschlossener Zeitraum, die Werte
        // ändern sich nicht mehr).
        refreshPause() {
          if (!this.refreshOn) return 'off';
          if (this.zoomRange) return 'zoom';
          if (!this.isCurrent) return 'past';
          return null;
        },
        refreshChipText() {
          const pause = this.refreshPause();
          if (pause === 'off') return t('Aus');
          if (pause === 'zoom') return t('Pausiert · gezoomt');
          if (pause === 'past') return t('Pausiert · vergangen');
          return t('Aktuell');
        },
        refreshChipTitle() {
          const pause = this.refreshPause();
          if (pause === 'off') return t('Die automatische Aktualisierung ist ausgeschaltet.');
          if (pause === 'zoom') return t('Beim Neuzeichnen ginge dein Zoom verloren. Setze ihn zurück, dann läuft es weiter.');
          if (pause === 'past') return t('Der Zeitraum ist abgeschlossen, die Werte ändern sich nicht mehr.');
          return t('Zuletzt aktualisiert vor {s} s', {s: this.refreshAge});
        },
        refreshInfo() {
          if (this.refreshPause()) return t('Keine automatische Aktualisierung.');
          return t('Zuletzt vor {s} s · nächste in {n} s', {s: this.refreshAge, n: Math.max(0, REFRESH_INTERVAL_MS / 1000 - this.refreshAge)});
        },
        async refreshNow() {
          this.refreshMenuOpen = false;
          await this.load({silent: true});
          this.refreshAge = 0;
        },
        // Einmal pro Sekunde geprüft, alle 60 s nachgeladen — nur bei sichtbarem Tab und ohne Pause. Kehrt man
        // nach längerer Zeit in den Tab zurück, lädt der nächste Takt sofort.
        refreshTick() {
          if (!this.$root.isConnected) { clearInterval(this._refreshTimer); return; }
          const age = Date.now() - this._lastRefresh;
          if (this.refreshMenuOpen) this.refreshAge = Math.round(age / 1000);
          if (age >= REFRESH_INTERVAL_MS && document.visibilityState === 'visible'
              && !this.refreshPause() && !this.loading) {
            this.refreshNow();
          }
        },

        // Gezeigte Spanne: der gewählte Ausschnitt, sonst der ganze Zeitraum.
        shownSpanMs() {
          if (this.zoomRange) return this.zoomRange.end - this.zoomRange.start;
          return (this.periodEnd - this.windowStart) * 1000;
        },
        // Hauptreihe, Vergleich und Anzahl-Linie sind anklickbar, der gleitende Durchschnitt nicht.
        setClickSeries(series, text) {
          const compare = this.compare && this.comparePoints.length ? 1 : -1;
          clickSeries = [];
          series.forEach((s, index) => {
            const isCompare = index === compare;
            if ((index && !isCompare && s.id !== 'count') || (s.lineStyle && s.lineStyle.opacity === 0)) return;
            const line = s.type === 'line';
            if (line) s.triggerLineEvent = true;
            const startSeconds = isCompare ? (this.compareWindowStart ?? this.windowStart) : this.windowStart;
            clickSeries.push({
              index, id: s.id, line, data: s.data, text, entityId: ENTITY_ID, entityName: DISPLAY_NAME, name: s.name, color: s.itemStyle.color,
              bucket: !line || s.id === 'count', seconds: PeriodJump.barSeconds(this.range),
              end: (startSeconds + this.periodEnd - this.windowStart) * 1000, shift: (this.windowStart - startSeconds) * 1000,
              shifter: isCompare ? window.ServerTime.compareShifter(this.comparePoints, this.windowStart, this.compareWindowStart) : null,
              // „Beides“: die Zeile der Balken nennt schon Dauer und Anzahl.
              listed: s.id !== 'count', visible: () => true,
            });
          });
        },
        // Öffnet einen Zeitraum auf dieser Seite, ohne Neuladen. „Rollierend“ ist dafür aus, bleibt aber gespeichert (siehe
        // storedContinuous).
        openPeriod(period, newTab) {
          if (newTab) { window.open(PeriodJump.href(BASE, ENTITY_ID, period), '_blank'); return; }
          this.storedContinuous ??= this.continuous;
          this._rangeAnchorMs = period.ms;
          this.setRange(period.range);
        },
        updatePick() {
          if (this._pickAt == null || !chartInstance) return;
          const selection = this.isState || this.range === 'hour' ? null : ChartClick.select(clickSeries, this._pickAt, this.shownSpanMs());
          if (!selection) { this.closePick(); return; }
          this.pick = ChartClick.describe(selection, BASE);
          ChartClick.mark(chartInstance, selection.band);
        },
        closePick() {
          if (this.pick && chartInstance) ChartClick.mark(chartInstance, null);
          this.pick = null;
          this._pickAt = null;
        },
        // Zeile unter dem Diagramm: ein echter Link, mit Zusatztaste öffnet ihn der Browser selbst.
        openPick(event, row) {
          if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          this.openPeriod(row.period, false);
        },

        render() {
          // Bei Schaltern sind die Bucket-Werte (Balken/Linie ohne Rohwerte) Einschalt-
          // sekunden, gleich welcher Anzeigemodus gewählt ist — ohne Einheit wären es
          // unlesbare Zahlen (266 = 4 Min. 26 s). Der Anzeigemodus gilt nur für die
          // 0/1-Rohwerte.
          const metric = this.bucketMetric;
          const countView = metric === 'count';
          const asDuration = !countView && (DURATION_DISPLAY || this.isSwitchBuckets);
          const fmtV = v => countView ? NumberFormat.fmt(v, 0) : (asDuration ? NumberFormat.fmtDuration(v) : fmtValue(v));
          // Der Wert, der auf der Hauptachse steht; "Beides" zeichnet die Dauer als Balken und die Anzahl als Linie.
          const yOf = p => countView ? p.count : p.value;
          // Tooltip einer Schalter-Ansicht: immer beides, auch wenn nur eines gezeichnet ist.
          const switchTip = (seconds, count) => {
            const parts = [];
            if (Number.isFinite(count)) parts.push(`${NumberFormat.fmt(count, 0)} ${t.n('Einschaltung', 'Einschaltungen', count)}`);
            else if (metric !== 'duration') parts.push(t('Anzahl nicht erfasst'));
            if (Number.isFinite(seconds)) parts.push(NumberFormat.fmtDuration(seconds));
            return parts.join(' · ');
          };
          if (!this.hasData) return;
          if (!chartInstance) {
            chartInstance = newChartInstance();
            AxisFit.attach(chartInstance);
            // Einmalig bei der Instanzerzeugung registriert, nicht bei jedem
            // Rendern — sonst stapeln sich mit jedem Neuzeichnen weitere
            // Handler auf derselben Instanz.
            chartInstance.on('click', (p) => {
              if (this.isState && p.seriesId === 'main' && p.value[4] != null) this.focusStateRow(p.value[4]);
              else if (this.isState && /^\d+:/.test(String(p.seriesId))) this.drillState(p.dataIndex);
            });
            chartInstance.on('mouseover', (p) => {
              if (this.isState && p.seriesId === 'main') this.stateHot = p.value[4];
            });
            chartInstance.on('mouseout', () => { if (this.isState) this.stateHot = null; });
            chartInstance.on('dataZoom', () => {
              const [zoom] = chartInstance.getOption().dataZoom || [];
              this.zoomRange = ChartZoom.visibleWindow(
                zoom,
                this._zoomFrom ?? null,
                this.periodEnd != null ? this.periodEnd * 1000 - 1000 : null,
              );
              this._refine.schedule();
              // Beim Zoomen und Schwenken neu verdichten (ein Bildpunkt ist jetzt
              // eine andere Zeitspanne); einmal je Bild, nicht je Ereignis.
              if (this.isState && this.stateMode === 'timeline' && !this._tlFrame) {
                this._tlFrame = requestAnimationFrame(() => { this._tlFrame = 0; this.updateStateTimeline(); });
              }
            });

            // Umschalt + Ziehen: Bereich aufziehen (chart-zoom.js).
            ChartZoom.attachGestures(chartInstance, () => this.zoomAvailable);
            ChartZoom.keepPageScroll(chartInstance, () => this.zoomAvailable);
            // Klick auf Balken und Punkte: die nächstfeinere Stufe (chart-click.js). Unter der Stunde gibt es keine.
            ChartClick.attach(chartInstance, {
              series: () => (this.isState ? null : clickSeries),
              // Während des Ladens steht noch das alte Diagramm da, der Zeitraum ist schon der neue.
              enabled: () => this.range !== 'hour' && !this.loading && !this.loadError,
              span: () => this.shownSpanMs(),
              open: (period, entry, newTab) => this.openPeriod(period, newTab),
              pick: x => { this._pickAt = x; this.updatePick(); this.$nextTick(() => ChartClick.reveal(this.$refs.chartPick)); },
            });
            // Feinere Werte beim Hineinzoomen (zoom-refine.js): die Seite sagt nur, wo was steht.
            this._refine = ZoomRefine.createController({
              ctx: () => this._refineCtx,
              visible: () => this.zoomRange,
              axis: () => [this._zoomFrom ?? null, this.periodEnd != null ? this.periodEnd * 1000 - 1000 : null],
              width: () => {
                const el = document.getElementById('chart');
                return Math.max(60, Math.round((el ? el.clientWidth : 600) - 30));
              },
              fetchWindow: async (params, signal) => {
                const res = await fetch(`${BASE}/api/query-multi?${new URLSearchParams(params)}`, {signal});
                if (!res.ok) throw new Error(String(res.status));
                return res.json();
              },
              // Nur die Daten der Hauptserie wechseln (setOption OHNE true): Achse und dataZoom bleiben.
              setData: (updates, refined) => {
                const ctx = this._refineCtx;
                if (!chartInstance || !ctx) return;
                // 0 = Rohwerte: der Tooltip nennt dann auch die Sekunde.
                ctx.setBucket(refined ? 0 : ctx.baseBucket);
                for (const u of updates) clickSeries.filter(c => c.id === u.series.id).forEach(c => { c.data = u.data; });
                chartInstance.setOption({animationDurationUpdate: 0, series: updates.map(u => ({id: u.series.id, data: u.data}))});
              },
              setState: state => { this.refineState = state; },
            });
          }
          // Der Zoom ist in absoluten Zeitstempeln eines Fensters ausgedrückt,
          // das sich beim Neuzeichnen geändert haben kann. setOption(…, true)
          // weiter unten wirft die dataZoom-Komponente ohnehin weg (notMerge),
          // hier zieht nur der Chip nach.
          this._zoomFrom = this.windowStart != null ? this.windowStart * 1000 : null;
          this.zoomRange = null;
          // Nachladen gehört zum alten Zeichnen: Kontext, Entprellung und laufende Anfrage verwerfen.
          this._refineCtx = null;
          this.refineState = '';
          this._refine.cancel();
          clickSeries = [];
          // Neu gezeichnet: der angetippte Zeitraum bleibt gewählt, seine Werte kommen aus den neuen Serien.
          if (this._pickAt != null) this.$nextTick(() => this.updatePick());
          const uiFontScale = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale')) || 1;
          // Kurze, zum Zeitraum passende Beschriftung statt immer Datum+Uhrzeit —
          // sonst überlappen sich die Achsenbeschriftungen bei vielen Punkten.
          const fmt = ts => {
            const d = new Date(ts * 1000);
            if (this.range === 'hour' || this.range === 'day') {
              return d.toLocaleTimeString(LOCALE, window.ServerTime.withZone({hour: '2-digit', minute: '2-digit'}));
            }
            if (this.range === 'week' || this.range === 'month') {
              return d.toLocaleDateString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit'}));
            }
            if (this.range === 'decade') {
              return d.toLocaleDateString(LOCALE, window.ServerTime.withZone({year: 'numeric'}));
            }
            return d.toLocaleDateString(LOCALE, window.ServerTime.withZone({month: 'short', year: 'numeric'}));
          };
          let tooltipBucketSeconds = detectResolutionSeconds(this.points);

          if (this.isState && this.stateMode === 'heatmap') {
            this.renderStateHeatmap();
            return;
          }
          if (this.isState && this.stateMode === 'donut') {
            this.renderStateDonut();
            return;
          }
          if (this.isState && this.stateMode !== 'timeline') {
            this.renderStateBars();
            return;
          }
          if (this.chartType === 'timeline') {
            this.renderTimeline(fmt);
            return;
          }

          // Drittes Element je Datenpunkt: die TATSÄCHLICHE Zeit (unverschoben) —
          // bei der Hauptreihe identisch zum x-Wert, bei der Vorperiode weiter unten
          // nicht (die wird zeitlich verschoben, um sie optisch zu überlagern). Das
          // Tooltip liest weiter unten bewusst dieses Feld statt des x-Werts, sonst
          // würde die Vorperiode im Tooltip die heutige statt ihre echte Zeit zeigen.
          const mainData = this.points.map(p => [p.ts * 1000, yOf(p), p.ts * 1000, p.value, p.count]);
          if (this.chartType === 'line' && mainData.length && this.windowEnd != null
              && mainData[mainData.length - 1][0] < this.windowEnd * 1000) {
            const last = mainData[mainData.length - 1];
            mainData.push([this.windowEnd * 1000, last[1], last[2], last[3], last[4]]);
          }
          const series = [{
            // Feste Kennung, damit das Nachladen beim Zoom nur die Daten dieser Serie ersetzen kann.
            id: 'val',
            name: DISPLAY_NAME,
            type: this.chartType,
            data: mainData,
            itemStyle: {color: getComputedStyle(document.body).getPropertyValue(this.chartType === 'bar' ? '--chart-bar' : '--chart-line')},
            lineStyle: {width: 1.5},
            smooth: this.chartType === 'line',
            // "Werte anzeigen" (Optionen-Menü) — Zahl direkt über jedem Balken/Punkt,
            // zusätzlich zum Tooltip. Ohne Einheit (die steht schon an der
            // Y-Achse) — hier reicht die reine Zahl.
            label: {
              show: this.showValues,
              position: 'top',
              fontSize: Math.round(10.5 * uiFontScale * 10) / 10,
              color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
              // Balken mit genau 0 bleiben ohne Zahl, siehe chart-tile-render.js.
              formatter: params => this.chartType === 'bar' && params.value[1] === 0 ? '' : fmtV(params.value[1]),
            },
            // Ohne Deckelung errechnet ECharts die Balkenbreite auf einer
            // Zeit-Achse aus dem Abstand zu benachbarten Punkten — bei nur
            // einem einzigen Punkt (z. B. t("Jahr") einer Entität, die erst
            // diesen Monat zu senden begann) fehlt dieser Bezugspunkt völlig,
            // wodurch der Balken einen Großteil der (jetzt bewusst bis zum
            // Fensterende reichenden, siehe xAxis min/max oben) Achse
            // einnimmt, statt nur die tatsächliche Bucket-Breite. barMaxWidth
            // greift nur in diesem Sparse-Fall, bei vielen Balken ist die
            // Auto-Breite ohnehin längst kleiner als das Limit.
            barMaxWidth: 48,
            // Ein Balken auf einer Zeit-Achse (kein boundaryGap, s. o.) sitzt
            // mit seiner Mitte GENAU auf dem Bucket-Zeitstempel — beim
            // ersten/letzten Bucket liegt die Hälfte der Balkenbreite dadurch
            // zwangsläufig knapp jenseits von min/max und würde ohne dies
            // hart am Diagrammrand abgeschnitten wirken.
            clip: this.chartType !== 'bar',
          }];
          // symbol nie explizit auf undefined setzen (nur weglassen oder auf 'none') —
          // ECharts' interne Options-Normalisierung stürzt bei einem explizit
          // undefined gesetzten Schlüssel ab (siehe Kommentar bei der Legende unten).
          if (this.chartType === 'line' && !this.showPoints) {
            series[0].symbol = 'none';
          }
          if (this.compare && this.comparePoints.length) {
            // Die Vorperiode um die exakte Differenz der beiden Fenster-Startzeiten
            // verschieben, NICHT per Array-Index auf die Hauptreihe mappen — Index-
            // Mapping brach, sobald die aktuelle Periode weniger Punkte hatte als die
            // Vorperiode (z. B. eine gerade erst begonnene Stunde vs. eine volle
            // Vorstunde): die überzähligen Punkte fielen auf ihre ursprünglichen,
            // unverschobenen Zeitstempel zurück, wodurch die Linie mitten im Chart
            // rückwärts auf der Zeitachse sprang — sichtbar als eine einzelne lange,
            // quer durchs Diagramm laufende Gerade. Ein fester Zeit-Offset bleibt
            // dagegen für beliebig unterschiedlich lange Punktreihen korrekt.
            // Monate und Jahre wandern dabei nach dem Kalender (compareShifter()).
            const {toAxis} = window.ServerTime.compareShifter(this.comparePoints, this.windowStart, this.compareWindowStart);
            // Label der Vorperiode aus ihrem eigenen, vom Server gelieferten Fenster
            // — NICHT aus der (evtl. noch unvollständigen) Dauer der aktuellen
            // Periode abgeleitet, sonst zeigt das Label bei einer gerade erst
            // begonnenen Stunde nur die paar verstrichenen Minuten der Vorstunde
            // statt der vollen Vorstunde. Bei compareMode="year" bleibt der offset
            // gegenüber der Hauptperiode gleich (nur das Fenster ist serverseitig
            // um ein Jahr verschoben) — offset-1 würde hier fälschlich t("Gestern")
            // statt des tatsächlichen Datums vor einem Jahr anzeigen, deshalb
            // skipRelative=true für diesen Modus.
            const compareOffset = this.compareMode === 'year' ? this.offset : this.offset - 1;
            const compareLabel = formatPeriodLabel(
              this.range, this.continuous, this.compareWindowStart, this.compareWindowEnd,
              compareOffset, false, this.compareMode === 'year'
            );
            const seriesLabel = this.compareMode === 'year' ? previousYearPeriodLabel(this.range) : previousPeriodLabel(this.range);
            const compareData = this.comparePoints.map(p => [toAxis(p.ts), yOf(p), p.ts * 1000, p.value, p.count]);
            if (this.chartType === 'line' && compareData.length && this.windowEnd != null
                && compareData[compareData.length - 1][0] < this.windowEnd * 1000) {
              const last = compareData[compareData.length - 1];
              compareData.push([this.windowEnd * 1000, last[1], last[2], last[3], last[4]]);
            }
            // Balken: Deckkraft in der Farbe statt über itemStyle.opacity, die der
            // Tooltip-Marker ignoriert (Begründung bei withOpacity() in chart_editor.js)
            // — beide Zeilen hätten sonst denselben Punkt. Linien unterscheiden sich
            // schon im Farbton und werden voll deckend gezeichnet.
            const compareColor = getComputedStyle(document.body).getPropertyValue('--chart-bar').trim();
            const withOpacity = (hex, opacity) => {
              const n = parseInt(hex.replace('#', ''), 16);
              return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${opacity})`;
            };
            const compareSeries = {
              name: compareLabel ? `${seriesLabel} (${compareLabel})` : seriesLabel, type: this.chartType,
              data: compareData,
              itemStyle: this.chartType === 'bar'
                ? {color: withOpacity(compareColor, 0.45)}
                : {opacity: 0.45, color: compareColor},
              lineStyle: {width: 1.5},
              barMaxWidth: 48,
              clip: this.chartType !== 'bar',
            };
            if (this.chartType === 'line' && !this.showPoints) {
              compareSeries.symbol = 'none';
            }
            if (this.chartType === 'line') compareSeries.smooth = true;
            if (this.showValues && this.chartType === 'bar') {
              compareSeries.compareLabel = true;
              compareSeries.label = {...series[0].label, opacity: 0.75};
            }
            series.push(compareSeries);
            NumberFormat.fitCompareLabels(series);
          }
          // "Beides": die Anzahl als Linie auf einer zweiten Achse rechts, die Dauer bleibt Balken (siehe yAxis unten).
          if (metric === 'both') {
            const accent = getComputedStyle(document.body).getPropertyValue('--accent-line');
            series.push({
              id: 'count', name: t('Anzahl'), type: 'line', yAxisIndex: 1,
              data: this.points.map(p => [p.ts * 1000, p.count, p.ts * 1000, p.value, p.count]),
              symbol: 'circle', symbolSize: 6, smooth: false,
              lineStyle: {width: 2, color: accent}, itemStyle: {color: accent}, z: 4,
            });
          }
          // Zur Löschung markierte Bereiche als senkrechte Bänder. markArea
          // und nicht eine zweite Serie: eine Serie bestimmte die
          // Achsenskalierung mit, verfälschte die Punkt-Schwelle des Zooms und
          // stünde in der Legende.
          //
          // Ein Band braucht nur die x-Achse und trifft damit keine Aussage
          // über den Wert — deshalb gilt es für JEDEN Entitätstyp. (Ein
          // Marker auf dem entfernten Wert hätte das nicht gekonnt: bei einem
          // Zähler sind Bucket-Werte Zuwächse und Rohwerte absolute Stände,
          // ein markierter Stand von 45.213 kWh in einem Chart mit
          // Tageszuwächsen um 12 kWh zerrisse die Achse.)
          if (this.showMarked && this.markedRanges.length) {
            const dangerSoft = getComputedStyle(document.body).getPropertyValue('--danger-soft');
            const danger = getComputedStyle(document.body).getPropertyValue('--danger');
            series[0].markArea = {
              // silent: das Band ist Beiwerk. Ohne dies fängt es die
              // Mauszeiger-Ereignisse ab und das Achsen-Tooltip der Kurve
              // bleibt ausgerechnet an den interessanten Stellen aus.
              silent: true,
              itemStyle: {color: dangerSoft, opacity: 0.85, borderColor: danger, borderWidth: 0},
              // Ein Block aus genau einer Markierung hat start == end und wäre
              // ohne Mindestbreite unsichtbar — ein Band von null Pixeln. Ein
              // Dreihundertstel des Fensters entspricht der Schwelle, mit der
              // der Server Blöcke zusammenfasst (siehe
              // marked_ranges_in_window()), also etwa drei Pixeln.
              data: this.markedRanges.map(b => {
                const mindest = (this.periodEnd - this.windowStart) / 300;
                const breite = Math.max(b.end - b.start, mindest);
                const mitte = (b.start + b.end) / 2;
                return [
                  {xAxis: (mitte - breite / 2) * 1000},
                  {xAxis: (mitte + breite / 2) * 1000},
                ];
              }),
            };
          }
          // Durchschnittslinie (Optionen-Menü, "Darstellung"). Sie sitzt auf der
          // Hauptserie, nicht zusätzlich auf der Vergleichsserie: die Legende
          // nennt genau einen Durchschnitt, nämlich den der gezeigten Periode
          // — zwei Linien für zwei Perioden wären eine zweite Aussage, die
          // dort niemand ablesen kann.
          //
          // Der Wert kommt aus denselben Punkten wie die Legende, Zahl und
          // Linie stimmen hier also immer überein.
          const rolling = this.averageLine && (this.averageStyle === 'rolling' || this.averageStyle === 'rolling_only') && this.chartType === 'line';
          const durchschnitt = this.averageLine && !rolling ? averageOf(this.points.map(yOf)) : null;
          if (this.chartType === 'line' && this.areaFill) {
            series[0].areaStyle = {color: getComputedStyle(document.body).getPropertyValue('--chart-line'), opacity: 0.08};
          }
          if (rolling && this.points.length) {
            // Eigene Serie wie im Chart-Editor, nicht über die Legende schaltbar.
            series.push({
              name: t('{name} (Ø gleitend)', {name: DISPLAY_NAME}),
              type: 'line',
              data: movingAverage(countView ? this.points.map(p => ({...p, value: p.count})) : this.points, movingAverageWindow(this.points.length))
                // Felder wie bei der Hauptserie: Zeitpunkt, dann bei Schaltern Dauer und Anzahl.
                .filter(p => p.value !== null).map(p => [p.ts * 1000, p.value, p.ts * 1000, countView ? undefined : p.value, countView ? p.value : undefined]),
              smooth: true,
              symbol: 'none',
              lineStyle: {width: 2.5, color: getComputedStyle(document.body).getPropertyValue('--chart-line')},
              itemStyle: {color: getComputedStyle(document.body).getPropertyValue('--chart-line')},
              z: 3,
            });
            if (this.averageStyle === 'rolling_only' && this.points.length >= 3) {
              // „Nur gleitend“: die Rohlinie bleibt für den Tooltip in den Daten, wird aber nicht gezeichnet.
              series[0].lineStyle = {...series[0].lineStyle, opacity: 0};
              series[0].symbol = 'none';
              delete series[0].areaStyle;
            }
          }
          if (durchschnitt !== null) {
            series[0].markLine = {
              // Wie beim Markierungs-Band: die Linie ist Beiwerk und darf das
              // Achsen-Tooltip der Kurve nicht abfangen.
              silent: true,
              symbol: 'none',
              lineStyle: {
                color: getComputedStyle(document.body).getPropertyValue('--accent-line'),
                type: 'dashed', width: 1,
              },
              // Rechts innen, weil oben links die Einheit der y-Achse steht.
              label: {
                position: 'insideEndTop',
                fontSize: Math.round(10.5 * uiFontScale * 10) / 10,
                color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
                formatter: () => `Ø ${fmtV(durchschnitt)}`,
              },
              data: [{yAxis: durchschnitt}],
            };
          }
          // Auch die Grenze beim Zoomen: Der Anfang kann bei Balken vor windowStart liegen.
          this._zoomFrom = axisMinForBars(series, this.windowStart != null ? this.windowStart * 1000 : null);
          const option = {
            textStyle: {
              fontFamily: getComputedStyle(document.body).getPropertyValue('--font-mono'),
              color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
              fontSize: Math.round(12 * uiFontScale * 10) / 10,
            },
            // containLabel: reserviert automatisch genug Platz für die Y-Achsen-
            // Beschriftung — ein fester left-Wert reichte bei längeren formatierten
            // Werten (z. B. "0.0347 kWh" bei kleinen Zähler-Deltas) nicht immer aus
            // und schnitt die führende Ziffer links ab, was wie eine falsche/
            // unplausible Skala aussah, obwohl nur die Beschriftung geclippt war.
            // containLabel misst die breiteste Beschriftung etwas zu knapp: bei „24,782 ct/kWh“ (drei
            // Nachkommastellen plus Einheit) fehlte links eine Ziffer. Deshalb setzt AxisFit (axis-fit.js) den
            // Rand nach dem Zeichnen aus der gemessenen Breite; 24 gilt nur für das erste Bild und für
            // Diagramme, die AxisFit nicht anfasst (mehrere Raster oder Achsen).
            grid: {left: 24, right: 20, top: (UNIT || asDuration || countView) ? 36 : 20, bottom: this.compare ? 64 : 40, containLabel: true},
            // min/max explizit auf das Abfragefenster fixiert, statt ECharts
            // per Default auf den tatsächlichen Datenbereich auto-fitten zu
            // lassen — sonst hört die Achse (und damit sichtbar der Chart) beim
            // letzten tatsächlichen Wert auf, z. B. bei einer Entität, die seit
            // Stunden nichts mehr gemeldet hat, statt konsistent bis zum
            // Fensterende (bei t("Heute") also bis zur aktuellen Uhrzeit) zu reichen.
            xAxis: {
              type: 'time',
              min: this._zoomFrom ?? undefined,
              // periodEnd statt windowEnd: eine laufende Periode (z. B. Woche)
              // zeigt so bis zur vollen Kalendergrenze (Sonntag), auch für die
              // noch datenlose Zukunft — windowEnd (an "jetzt" gedeckelt) bleibt
              // nur für den Linien-Haltepunkt maßgeblich (siehe periodEnd oben).
              // Eine Sekunde zurück, da periodEnd EXKLUSIV ist — sonst reicht die
              // Achse sichtbar bis zum Beginn der nächsten Periode (ein Achsen-Tick
              // "01.09." für einen Monat, der am 31.08. endet).
              max: this.periodEnd != null ? this.periodEnd * 1000 - 1000 : undefined,
              // ECharts polstert eine Zeit-Achse mit Balken-Serie sonst zusätzlich
              // über min/max hinaus (sichtbar z. B. bei t("Jahr")/t("Dekade") mit nur
              // einem Bucket: die Achse reichte weit über das eigentliche Fenster
              // hinaus) — boundaryGap:[0,0] unterbindet dieses Auto-Polster, min/max
              // bleiben dadurch die tatsächlichen Achsengrenzen.
              boundaryGap: [0, 0],
              // Woche/Monat bucketen tagesweise (siehe fmt() oben, "dd.mm."-
              // Beschriftung) — mit fest erzwungenem Tages-Interval statt
              // ECharts' automatischer "nice tick"-Berechnung, die trotz
              // explizitem max (s. o.) gelegentlich einen zusätzlichen Tick
              // (Gitternetz, nicht nur Label) jenseits der Periodengrenze
              // erzeugt — sichtbar als 8. statt 7. Einteilung bei t("Woche").
              // Nicht für Jahr/Dekade erzwungen: Monate/Jahre sind
              // unterschiedlich lang, ein fester Millisekunden-Interval
              // würde dort falsch ausgerichtete Ticks erzeugen.
              interval: ['week', 'month'].includes(this.range) ? 24 * 60 * 60 * 1000 : undefined,
              axisLabel: {
                // ECharts' "nice tick"-Berechnung polstert die Achse intern
                // minimal über max hinaus (trotz explizitem max oben) — ohne
                // diese Sperre erschiene sonst vereinzelt noch ein Tick jenseits
                // der Periodengrenze (z. B. "01.09." für einen Monat, der am
                // 31.08. endet). this.periodEnd (EXKLUSIV, Beginn der Folge-
                // periode) ist die Grenze, ab der die Beschriftung unterdrückt wird.
                formatter: v => (this.periodEnd != null && v >= this.periodEnd * 1000) ? '' : fmt(v / 1000),
                hideOverlap: true, ...labelGap(),
              },
            },
            yAxis: {
              type: 'value',
              name: asDuration ? t('Dauer') : (countView ? t('Anzahl') : (UNIT || undefined)),
              // Ganze Zahlen: bei kleinen Anzahlen sonst Teilungen wie 0,5, die auf "1" gerundet doppelt erscheinen.
              ...(countView ? {minInterval: 1} : {}),
              nameLocation: 'end',
              nameTextStyle: {align: 'left'},
              // "fest" bindet die Achse an 0, "dynamisch" lässt ECharts frei auf
              // den tatsächlichen Datenbereich skalieren (scale:true, sonst
              // erzwingt eine value-Achse per Default immer die Einbindung der
              // Null). Bei Balken NIE dynamisch, selbst wenn eingeschaltet: ein
              // Balken zeichnet immer von der Null-Basislinie zum Wert — liegt
              // die auto-skalierte Achse nicht bei 0 (z. B. min knapp unter dem
              // kleinsten Balkenwert), ragt der Balken optisch über den unteren
              // Achsenrand hinaus, statt sauber auf der x-Achse zu stehen.
              min: (this.dynamicYAxis && this.chartType !== 'bar') ? undefined : value => Math.min(0, value.min),
              max: (this.dynamicYAxis && this.chartType !== 'bar') ? undefined : value => Math.max(0, value.max),
              scale: this.dynamicYAxis && this.chartType !== 'bar',
              axisLabel: {formatter: v => UNIT ? `${fmtV(v)} ${UNIT}` : fmtV(v)},
            },
            tooltip: {
              trigger: 'axis',
              // Eigener Formatter statt valueFormatter: bei aktivem Vergleich teilen
              // sich beide Serien sonst einen gemeinsamen Zeit-Header (den x-Wert der
              // Achsenposition) — für die Vorperiode ist das aber der VERSCHOBENE,
              // nicht der tatsächliche Zeitpunkt (siehe Kommentar bei toAxis oben).
              // Jede Zeile bekommt hier stattdessen ihre eigene echte Zeit aus dem
              // dritten Datenfeld — nur wenn sie tatsächlich auseinanderfällt
              // (aktiver Vergleich, der Normalfall ohne Vergleich hat ohnehin nur
              // eine Zeile): sonst eine gemeinsame Kopfzeile statt das Datum je
              // Zeile zu wiederholen (dieselbe Logik wie chart_editor.html). Immer
              // einheitlich ÜBER dem Wert. Keine Serien-Bezeichnung (Farbpunkt vom
              // Marker reicht zur Unterscheidung zwischen Haupt- und Vorperiode).
              formatter: params => {
                // Die Anzahl-Linie von "Beides" hat keine eigene Zeile: die Zeile der Balken nennt schon beides.
                if (this.isSwitchBuckets) params = params.filter(p => p.seriesId !== 'count');
                const times = params.map(p => fmtTooltipTimestamp(p.data[2], tooltipBucketSeconds));
                const sameTime = times.every(t => t === times[0]);
                const row = p => {
                  const val = this.isSwitchBuckets ? switchTip(p.data[3], p.data[4])
                    : (UNIT ? `${fmtV(p.value[1])} ${escapeHtml(UNIT)}` : fmtV(p.value[1]));
                  return `<span style="display:flex;align-items:center;gap:5px;">${p.marker}<strong>${val}</strong></span>`;
                };
                if (sameTime) {
                  return `<div style="font-size:calc(11px * var(--font-scale, 1));color:var(--ink-faint);margin-bottom:4px;">${times[0]}</div>`
                       + params.map(p => `<div style="margin-bottom:2px;">${row(p)}</div>`).join('');
                }
                return params.map((p, i) =>
                  `<div style="display:flex;align-items:center;gap:5px;font-size:calc(11px * var(--font-scale, 1));color:var(--ink-faint);margin-bottom:2px;">${p.marker}${times[i]}</div>`
                  + `<strong style="display:block;margin-bottom:4px;">${this.isSwitchBuckets ? switchTip(p.data[3], p.data[4]) : (UNIT ? `${fmtV(p.value[1])} ${escapeHtml(UNIT)}` : fmtV(p.value[1]))}</strong>`
                ).join('');
              },
              // appendToBody: die Karte hat overflow:hidden (verhindert, dass die
              // Zeitraum-Buttons das Seitenlayout sprengen) — ohne appendToBody
              // würde das Tooltip an den Kartenrändern abgeschnitten statt sichtbar
              // über den Chart hinauszuragen.
              appendToBody: true,
            },
            series,
          };
          if (metric === 'both') {
            option.yAxis = [option.yAxis, {
              type: 'value', name: t('Anzahl'), nameLocation: 'end', nameTextStyle: {align: 'right'},
              position: 'right', min: 0, minInterval: 1, splitLine: {show: false},
              axisLabel: {formatter: v => NumberFormat.fmt(v, 0)},
            }];
          }
          // legend nur setzen, wenn wirklich gebraucht — ein explizit auf undefined
          // gesetzter Komponenten-Key (statt ihn wegzulassen) lässt ECharts beim
          // internen Normalisieren mit einer TypeError abstürzen, wodurch nicht nur
          // die Legende fehlt, sondern serverseitig auch das komplette Tooltip nie
          // rendert (der Fehler reißt den ganzen Render-Zyklus ab).
          if (this.compare) option.legend = {bottom: 0};
          // Bedingt zugewiesen statt "dataZoom: … : undefined" — aus demselben
          // Grund wie legend direkt darüber: ein explizit auf undefined
          // gesetzter Komponenten-Key reißt beim internen Normalisieren den
          // ganzen Render-Zyklus ab.
          //
          // Der Vergleichsmodus bleibt ausdrücklich eingeschlossen: die zweite
          // Serie liegt auf derselben Achse, der Zoom erfasst also beide — ein
          // Ausschnitt, in dem Vorperiode und aktuelle Periode gemeinsam
          // vergrößert sind, ist eher nützlicher als die Gesamtansicht.
          if (this.zoomAvailable) {
            option.dataZoom = [ChartZoom.config(
              (this.dynamicYAxis && this.chartType !== 'bar') ? 'filter' : 'none'
            )];
            option.brush = ChartZoom.brush();
            option.toolbox = {show: false};
          }
          this.setClickSeries(series, row => this.isSwitchBuckets ? switchTip(row[3], row[4]) : (UNIT ? `${fmtV(row[1])} ${UNIT}` : fmtV(row[1])));
          chartInstance.setOption(option, true);
          chartInstance.resize();
          if (this.refineCapable) {
            this._refineCtx = {
              series: [{
                id: 'val', entityId: ENTITY_ID, coarse: mainData.slice(), bucketSeconds: tooltipBucketSeconds, refined: false,
                mapRow: p => (p.value == null || !Number.isFinite(p.value)) ? null : [p.ts * 1000, p.value, p.ts * 1000, p.value, null],
              }],
              windowEnd: this.windowEnd, baseBucket: tooltipBucketSeconds,
              setBucket: v => { tooltipBucketSeconds = v; },
            };
          }
        },

        // Zeitstrahl: statt Bucket-Summen (Balken) oder einer geglätteten 0/1-Linie
        // ein durchgehendes Band mit genau den AN-Intervallen — aus den Rohpunkten
        // (this.points, hier per raw=true immer Einzelmesswerte) durch Paarung
        // aufeinanderfolgender Zeitstempel gebildet: Punkt i beginnt ein Intervall,
        // das beim nächsten Punkt endet (oder am Fensterende, falls i der letzte
        // Punkt ist) — dieselbe Paarungslogik, mit der rollup.py schon heute
        // on_seconds je Bucket berechnet, hier nur zum Zeichnen statt Aufsummieren.
        // AUS-Abschnitte werden bewusst NICHT gezeichnet (Lücke im Band) statt als
        // eigene, andersfarbige Segmente — reduziert auf die eigentliche Frage
        // "wann AN", ohne dass ein zusätzlicher Rahmen um den ganzen Zeitraum nötig
        // wäre, um "kein Wert" von "AUS" zu unterscheiden.
        renderTimeline(fmt) {
          let intervals = [];
          if (this.isState) {
            intervals = this.stateTimelineItems();
          } else {
            for (let i = 0; i < this.points.length; i++) {
              const start = this.points[i].ts;
              const end = i + 1 < this.points.length ? this.points[i + 1].ts : (this.windowEnd ?? start);
              if (this.points[i].value >= 0.5 && end > start) {
                intervals.push([0, start * 1000, end * 1000]);
              }
            }
          }
          const accent = getComputedStyle(document.body).getPropertyValue('--chart-bar');
          const naFill = this.isState ? unavailablePattern() : null;
          const fillFor = idx => (idx === STATE_UNAVAILABLE ? naFill : stateColor(idx));
          const uiFontScale = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale')) || 1;
          const option = {
            textStyle: {
              fontFamily: getComputedStyle(document.body).getPropertyValue('--font-mono'),
              color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
              fontSize: Math.round(12 * uiFontScale * 10) / 10,
            },
            grid: {left: 10, right: 20, top: 16, bottom: 40, containLabel: true},
            xAxis: {
              type: 'time',
              min: this.windowStart != null ? this.windowStart * 1000 : undefined,
              // Eine Sekunde zurück, siehe Kommentar bei der Linien-/Balken-
              // Chart-Achse oben (periodEnd ist exklusiv).
              max: this.periodEnd != null ? this.periodEnd * 1000 - 1000 : undefined,
              boundaryGap: [0, 0],
              // Siehe Kommentar bei der Linien-/Balken-Chart-Achse oben (dort
              // auch die Begründung für den erzwungenen Tages-Interval).
              interval: ['week', 'month'].includes(this.range) ? 24 * 60 * 60 * 1000 : undefined,
              // Siehe Kommentar bei der Linien-/Balken-Chart-Achse oben — ECharts
              // polstert die Achse trotz max intern minimal weiter, deshalb
              // zusätzlich die Beschriftung ab periodEnd unterdrücken.
              axisLabel: {
                formatter: v => (this.periodEnd != null && v >= this.periodEnd * 1000) ? '' : fmt(v / 1000),
                hideOverlap: true, ...labelGap(),
              },
            },
            // Eine einzelne Kategorie = eine Zeile — bewusst ohne Achsenlinie/
            // -beschriftung, das Band selbst macht klar, worum es geht (Legende/
            // Name steht bereits als Seitentitel über dem Chart).
            yAxis: {type: 'category', data: [''], axisLine: {show: false}, axisTick: {show: false}, splitLine: {show: false}},
            tooltip: {
              trigger: 'item',
              formatter: p => {
                const [, startMs, endMs] = p.value;
                const fmtTime = ms => new Date(ms).toLocaleTimeString('en-GB', window.ServerTime.withZone({hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'}));
                const span = `${fmtTime(startMs)}–${fmtTime(endMs)} · <strong>${NumberFormat.fmtDuration((endMs - startMs) / 1000)}</strong>`;
                if (!this.isState) return span;
                if (p.value[5] >= 0) return this.condensedTooltip(p.value[1], p.value[2], timelineParts[p.value[5]]);
                const idx = p.value[3];
                const raw = this.stateRaw(idx);
                const name = escapeHtml(this.stateLabel(idx));
                const rawPart = raw && raw !== this.stateLabel(idx) ? ` <span style="opacity:.6">${escapeHtml(raw)}</span>` : '';
                return `<strong>${name}</strong>${rawPart}<br>${span}`;
              },
              appendToBody: true,
            },
            series: [{
              id: 'main',
              type: 'custom',
              renderItem: (params, api) => {
                const categoryIndex = api.value(0);
                const start = api.coord([api.value(1), categoryIndex]);
                const end = api.coord([api.value(2), categoryIndex]);
                const height = api.size([0, 1])[1] * 0.6;
                const rectShape = echarts.graphic.clipRectByRect(
                  // Mindestens 1 px: ein Zustand von Sekunden soll als Strich
                  // sichtbar bleiben statt ganz zu verschwinden.
                  {x: start[0], y: start[1] - height / 2, width: Math.max(end[0] - start[0], this.isState ? 1 : 0), height},
                  {x: params.coordSys.x, y: params.coordSys.y, width: params.coordSys.width, height: params.coordSys.height}
                );
                // Verdichtete Spalte: die Anteile der Zustände als Schichten.
                const parts = this.isState && api.value(5) >= 0 ? timelineParts[api.value(5)] : null;
                if (rectShape && parts) return StateEntities.condensedShape(parts, rectShape, fillFor);
                return rectShape && {type: 'rect', shape: rectShape, style: {fill: this.isState ? fillFor(api.value(3)) : accent}};
              },
              encode: {x: [1, 2], y: 0},
              data: intervals,
            }, {
              // Rahmen um das Band der Protokollzeile unter dem Mauszeiger
              // (highlightState()); bei Schaltern bleibt die Reihe leer.
              id: 'hl',
              type: 'custom',
              silent: true,
              z: 10,
              renderItem: (params, api) => {
                const start = api.coord([api.value(1), api.value(0)]);
                const end = api.coord([api.value(2), api.value(0)]);
                const height = api.size([0, 1])[1] * 0.6 + 8;
                const rectShape = echarts.graphic.clipRectByRect(
                  {x: start[0] - 2, y: start[1] - height / 2, width: Math.max(end[0] - start[0], 1) + 4, height},
                  {x: params.coordSys.x - 3, y: params.coordSys.y, width: params.coordSys.width + 6, height: params.coordSys.height}
                );
                const ink = getComputedStyle(document.body).getPropertyValue('--ink').trim();
                return rectShape && {type: 'rect', shape: {...rectShape, r: 3}, style: {fill: 'transparent', stroke: ink, lineWidth: 2}};
              },
              encode: {x: [1, 2], y: 0},
              data: [],
            }, {
              // Zur Löschung markierte Bereiche als senkrechte Bänder hinter dem
              // Zeitstrahl, wie im Linien-/Balkenpfad (markArea in render()).
              // Eine eigene Reihe statt markArea: die custom-Reihe des Zeitstrahls
              // trägt keines. Ohne markierte Werte oder bei ausgeschaltetem
              // Schalter bleibt sie leer.
              id: 'marked',
              type: 'custom',
              silent: true,
              z: 1,
              renderItem: (params, api) => {
                const start = api.coord([api.value(1), 0]);
                const end = api.coord([api.value(2), 0]);
                const rectShape = echarts.graphic.clipRectByRect(
                  {x: start[0], y: params.coordSys.y, width: Math.max(end[0] - start[0], 3), height: params.coordSys.height},
                  {x: params.coordSys.x, y: params.coordSys.y, width: params.coordSys.width, height: params.coordSys.height}
                );
                const css = getComputedStyle(document.body);
                // Das Band des Zeitstrahls liegt davor und deckt die Mitte ab: der Rand
                // in Warnfarbe zeigt die Markierung oberhalb und unterhalb davon.
                return rectShape && {
                  type: 'rect', shape: rectShape,
                  style: {fill: css.getPropertyValue('--danger-soft').trim(), stroke: css.getPropertyValue('--danger').trim(), lineWidth: 1},
                };
              },
              encode: {x: [1, 2], y: 0},
              data: this.showMarked ? this.markedRanges.map(b => [0, b.start * 1000, b.end * 1000]) : [],
            }],
            // Der Zeitstrahl bekommt den Zoom IMMER, ohne die Punkt-Schwelle
            // der Linien-/Balken-Ansicht. Grund ist kein Komfort, sondern
            // Sichtbarkeit: ein Segment wird als Rechteck von seinem Anfang bis
            // zu seinem Ende gezeichnet, und bei Zeitraum t("Monat") auf rund
            // 900 px entspricht ein Pixel etwa 48 Minuten. Jedes kürzere
            // Schaltereignis ist damit schmaler als ein Pixel und praktisch
            // unsichtbar — Hineinzoomen ist die einzige Möglichkeit, überhaupt
            // hinzusehen. Die Zahl der Intervalle sagt darüber nichts aus: auch
            // drei Segmente können zu kurz zum Sehen sein.
            //
            // filterMode 'none': die y-Achse ist hier eine einzelne Kategorie
            // ("AN"), es gibt nichts nachzuskalieren.
            dataZoom: [ChartZoom.config('none')],
            brush: ChartZoom.brush(),
            toolbox: {show: false},
          };
          chartInstance.setOption(option, true);
          chartInstance.resize();
        },

        // Elemente der Serie 'main' für den Zeitstrahl einer Zustands-Entität:
        // [Zeile, Beginn ms, Ende ms, Zustandsindex, Schlüssel im Protokoll,
        // Index der Schichten oder -1]. Einzelne Abschnitte wie bisher, oder bei
        // zu vielen für die Breite verdichtete Spalten (StateEntities.shouldCondense).
        // Merkt sich in tlCondensed, welches von beiden gezeichnet wird.
        stateTimelineItems(skipRaw = false) {
          const zoom = this.zoomRange;
          const a = zoom ? zoom.start / 1000 : this.windowStart;
          const b = zoom ? zoom.end / 1000 : this.periodEnd;
          if (timelineSegs.points !== this.points || timelineSegs.end !== this.windowEnd) {
            timelineSegs = {points: this.points, end: this.windowEnd, segs: this.stateSegments};
          }
          const segs = timelineSegs.segs;
          // Gezeichnet wird die Fläche des Charts ohne Rand und Beschriftung, rund 30 px weniger.
          const width = Math.max(60, Math.round((chartInstance ? chartInstance.getWidth() : 600) - 30));
          timelineParts = [];
          const toItem = col => {
            timelineParts.push(col.parts);
            const main = col.parts.reduce((best, part) => (part[1] > best[1] ? part : best));
            return [0, col.s * 1000, col.e * 1000, main[0], null, timelineParts.length - 1];
          };
          // Keine Rohabschnitte (Rohabfrage abgebrochen), aber Spalten vom Server: die zeichnen.
          // Sie sind für den ganzen Zeitraum gerechnet, Zoomen macht sie nur breiter.
          this.tlServer = !segs.length && !!this.stateColumns && this.stateColumns.length > 0;
          if (this.tlServer) {
            this.tlCondensed = true;
            if (skipRaw) return null;
            return StateEntities.mergeColumns(this.stateColumns, this.stateColumnsDt, this.hiddenStates).map(toItem);
          }
          this.tlCondensed = a != null && b != null && b > a && StateEntities.shouldCondense(segs, a, b, width, this.hiddenStates);
          if (!this.tlCondensed && skipRaw) return null;
          if (this.tlCondensed) {
            return StateEntities.condenseSegments(segs, a, b, width, this.hiddenStates).items.map(toItem);
          }
          const items = [];
          for (const seg of segs) {
            if (!this.hiddenStates.includes(seg.idx)) items.push([0, seg.s * 1000, seg.e * 1000, seg.idx, seg.key, -1]);
          }
          return items;
        },
        // Nach Zoom oder Schwenk die Spalten für den neuen Ausschnitt rechnen. Wird
        // roh gezeichnet und bleibt es, ist nichts zu tun: ECharts zoomt die
        // Rechtecke selbst.
        updateStateTimeline() {
          if (!chartInstance || !this.isState || this.stateMode !== 'timeline' || this.tlServer) return;
          // Roh gezeichnet und weiter roh: die Rohabschnitte gar nicht erst neu bilden.
          const data = this.stateTimelineItems(!this.tlCondensed);
          if (!data) return;
          chartInstance.setOption({series: [{id: 'main', data}]});
        },
        // Tooltip über einer verdichteten Spalte: Zeitspanne, Anteile, Beginne.
        condensedTooltip(startMs, endMs, parts) {
          const stamp = ms => new Date(ms).toLocaleString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}));
          return StateEntities.condensedTooltip(parts, startMs, endMs, this.states, stamp);
        },

        // Bucket-Anfänge der gezeigten Periode — auch die ohne Daten, damit die
        // Achse den ganzen Monat bzw. das ganze Jahr zeigt.
        get stateBucketStarts() {
          if (this.windowStart == null || this.periodEnd == null) return [];
          return StateEntities.bucketStarts(this.range, this.windowStart, this.periodEnd);
        },
        // Klick auf einen Balken: diesen Tag/Monat/dieses Jahr öffnen.
        drillState(dataIndex) {
          const next = STATE_DRILL[this.range];
          const ts = this.stateBucketStarts[dataIndex];
          if (!next || ts == null) return;
          // setRange() übersetzt den Anker in den Offset der neuen Stufe; eine
          // Sekunde nach dem Bucket-Anfang, damit er sicher darin liegt.
          this._rangeAnchorMs = (ts + 1) * 1000;
          this.setRange(next);
        },
        // Anteile (gestapelt auf 100 %) oder Wechsel (Beginne je Zustand) je
        // Bucket. Ausgeblendete Zustände fehlen, die Anteile verteilen sich dann
        // auf die sichtbaren (ROADMAP 1.29). Gezeichnet wird in
        // state-entities.js, gemeinsam mit Chart-Editor und Kacheln.
        renderStateBars() {
          chartInstance.setOption(StateEntities.barPanels(
            [{name: DISPLAY_NAME, states: this.states, buckets: this.stateBuckets}],
            {mode: this.stateMode, range: this.range, windowStart: this.windowStart, periodEnd: this.periodEnd, hidden: this.hiddenStates}
          ), true);
          chartInstance.resize();
        },

        // Anteile des ganzen Zeitraums (bzw. des gezoomten Ausschnitts) als Ring:
        // dieselben Zahlen wie die Legende (stateSummary), ausgeblendete Zustände
        // fehlen, die Anteile verteilen sich dann auf die sichtbaren.
        renderStateDonut() {
          const css = getComputedStyle(document.body);
          const surface = css.getPropertyValue('--surface');
          const pattern = StateEntities.unavailablePattern();
          const rows = this.stateSummary.rows.filter(row => !this.hiddenStates.includes(row.idx));
          chartInstance.setOption({
            tooltip: {
              trigger: 'item',
              appendToBody: true,
              formatter: p => {
                const raw = this.stateRaw(p.data.idx);
                const rawPart = raw && raw !== p.name ? ` <span style="opacity:.6">${escapeHtml(raw)}</span>` : '';
                return `${p.marker} <strong>${escapeHtml(p.name)}</strong>${rawPart}<br>${NumberFormat.fmtDuration(p.value)} (${StateEntities.fmtShare(p.percent)})`;
              },
            },
            series: [{
              type: 'pie',
              radius: ['52%', '85%'],
              center: ['50%', '50%'],
              label: {show: false},
              labelLine: {show: false},
              itemStyle: {borderColor: surface, borderWidth: 2},
              data: rows.map(row => ({
                name: this.stateLabel(row.idx), value: row.seconds, idx: row.idx,
                itemStyle: {color: StateEntities.fill(row.idx, pattern)},
              })),
            }],
          }, true);
          chartInstance.resize();
        },

        renderStateHeatmap() {
          const idx = this.heatmapActive;
          if (idx === null) {
            chartInstance.clear();
            return;
          }
          chartInstance.setOption(StateEntities.heatmapPanels([{name: DISPLAY_NAME, states: this.states, cells: this.heatmapCells, idx}]), true);
          chartInstance.resize();
        },

        init() {
          // Verteidigt gegen eine widersprüchliche Kombination aus den
          // globalen Defaults (z. B. Rohwerte + Diagrammtyp Balken gleichzeitig
          // gesetzt) — dieselbe Vorrangregel wie toggleRaw()/setChartType()
          // schon zur Laufzeit durchsetzen: Rohwerte schließt Balken aus.
          if (this.raw && this.chartType === 'bar') this.chartType = 'line';
          // Der Zeitstrahl (Standard für Schalter) braucht immer Rohwerte.
          if (this.chartType === 'timeline') this.raw = true;
          this.load();
          this._refreshTimer = setInterval(() => this.refreshTick(), 1000);
          document.addEventListener('visibilitychange', () => this.refreshTick());
          window.addEventListener('resize', () => chartInstance && chartInstance.resize());
          // ResizeObserver zusätzlich zu window-resize: die Kartenbreite kann sich
          // auch ohne Fenster-Resize ändern (z. B. wenn die Toolbar umbricht).
          new ResizeObserver(() => chartInstance && chartInstance.resize()).observe(document.getElementById('chart'));
        },
      };
    }
