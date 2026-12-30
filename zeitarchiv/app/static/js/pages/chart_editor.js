    // Jede Datumsformatierung in dieser Datei läuft über Intl mit dieser einen Konstante;
    // das Format kommt aus der Einstellung (window.ZA_FORMAT, siehe i18n.js).
    const LOCALE = window.ZA_FORMAT;
    const ENTITY_LABELS = Object.fromEntries(
      ENTITY_OPTIONS.map(opt => [opt.entity_id, opt.label])
    );
    const ENTITY_UNITS = Object.fromEntries(
      ENTITY_OPTIONS.map(opt => [opt.entity_id, opt.unit || ''])
    );
    // Reihenfolge bestimmt sowohl die Checkbox-Liste im Optionen-Menü als auch
    // die Reihenfolge der Werte im Legenden-Chip (siehe Template).
    const LEGEND_METRIC_OPTIONS = [
      {value: 'last', label: t('Aktuell')},
      {value: 'min', label: t('Min')},
      {value: 'max', label: t('Max')},
      // Symbole statt Text, wo eines eindeutig etabliert ist — dieselben
      // Zeichen, mit denen Durchschnitt/Summe schon überall sonst in der App
      // beschriftet sind (Ø in der Legende selbst, s. u.; Ø auch in der
      // Durchschnittslinie, siehe averageOf()-Verwendung). t("Aktuell")/"Min"/
      // "Max" bleiben Text — dafür gibt es kein vergleichbar etabliertes,
      // eindeutiges Zeichen in dieser App.
      {value: 'average', label: 'Ø'},
      {value: 'sum', label: 'Σ'},
    ];

    // Feste Farbfolge statt ECharts' Auto-Zuordnung — nur so lässt sich bei
    // aktivem Vergleich (siehe render()) die Vorperiode-Serie jeder Entität
    // eindeutig ihrer Hauptserie zuordnen. Gedeckte, erdige Töne passend zum
    // --accent-line/--accent-bar-Paar der Oberfläche, nicht die grellen
    // ECharts-Standardfarben.
    const PALETTE = Array.from({length: 8}, (_, i) =>
      getComputedStyle(document.documentElement).getPropertyValue(`--chart-${i + 1}`).trim()
    );
    const UI_FONT_SCALE = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale')) || 1;
    // Blasse Vorperiode-/Vorjahr-Nebenserien blendeten bisher per
    // itemStyle/lineStyle.opacity ab, statt die Deckkraft in die Farbe selbst
    // einzurechnen — der Tooltip-Marker (sowohl ECharts' eigener bei
    // trigger:'axis' ohne Formatter als auch p.marker im eigenen HTML-
    // Formatter unten) übernimmt NUR itemStyle/lineStyle.color, ignoriert
    // opacity dabei komplett. Ergebnis: Haupt- und Vorperiode-Zeile zeigten
    // im Tooltip denselben satten Farbpunkt, obwohl der Balken/die Linie im
    // Chart selbst sichtbar blasser ist (gemessen). Eine echte rgba-Farbe
    // löst das an der Wurzel, für Canvas-Rendering UND Marker identisch —
    // alpha-Multiplikation ist in beiden Fällen dieselbe Rechnung.
    const withOpacity = (hex, opacity) => {
      const n = parseInt(hex.replace('#', ''), 16);
      return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${opacity})`;
    };

    // Zentral in static/js/number-format.js (window.NumberFormat) — dieselbe
    // Formatierung wie überall sonst in der Oberfläche, siehe Kommentar dort.
    const fmtNum = NumberFormat.fmt;

    // Ziel des Kalender-Sprungs (calendar-picker.js ruft diese globale
    // Funktion auf) — dieselbe Übersetzung "Datum → Perioden-Offset des
    // gewählten Zeitraums" wie jumpToDate() in entity_detail.js.
    function jumpToDate(dateStr) {
      const root = Alpine.$data(document.querySelector('.page'));
      const [y, m, d] = dateStr.split('-').map(Number);
      root._rangeAnchorMs = PeriodNavigation.dayAnchor(y, m, d);
      root.offset = PeriodNavigation.offsetForRange(root.range, root._rangeAnchorMs);
      root.load();
    }
    window.jumpToDate = jumpToDate;

    // Fester Zeitraum eines Charts (saved_charts.period_anchor): ein Tag als
    // JJJJ-MM-TT. Mittags statt Mitternacht, damit eine Zeitumstellung den
    // Tag nicht verschiebt — dieselbe Wahl wie jumpToDate().
    function anchorDateToMs(dateStr) {
      const [y, m, d] = dateStr.split('-').map(Number);
      return PeriodNavigation.dayAnchor(y, m, d);
    }
    function msToAnchorDate(ms) {
      return PeriodNavigation.anchorDate(ms);
    }

    // Auf Modulebene statt lokal in formatPeriodLabel() (wie bis hierhin) —
    // formatPeriodForFilename() weiter unten braucht dieselben Formatierer.
    const fmtDay = d => d.toLocaleDateString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit', year: 'numeric'}));
    const fmtDayMonth = d => d.toLocaleDateString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit'}));
    const fmtMonthYear = d => d.toLocaleDateString(LOCALE, window.ServerTime.withZone({month: 'long', year: 'numeric'}));
    const fmtTime = d => d.toLocaleTimeString(LOCALE, window.ServerTime.withZone({hour: '2-digit', minute: '2-digit'}));
    // Für die Zeitraum-Leiste abgekürzt; Dateinamen (unten) behalten den vollen Monat.
    const fmtMonthShort = d => d.toLocaleDateString(LOCALE, window.ServerTime.withZone({month: 'short', year: 'numeric'}));
    const serverYear = d => window.ServerTime.parts(d.getTime() / 1000).year;

    // Dieselbe Perioden-Beschriftungslogik wie auf der Entität-eigenen Chart-
    // Seite (entity_detail.html) — hier bewusst ohne Vorperiode/Offset-
    // Navigation, ein abgelegtes Chart zeigt beim Ansehen immer die aktuelle
    // Periode (offset bleibt fest bei 0, siehe load()).
    function formatPeriodLabel(range, continuous, windowStart, windowEnd, isCurrent) {
      if (windowStart == null || windowEnd == null) return '';
      const start = new Date(windowStart * 1000);
      const end = new Date(windowEnd * 1000 - 1000);
      switch (range) {
        case 'hour': return t('{range} Uhr',{range: `${fmtDay(start)} · ${fmtTime(start)}–${fmtTime(end)}`});
        case 'day': return continuous ? `${fmtDay(start)} – ${fmtDay(end)}` : (isCurrent ? t('Heute') : fmtDay(start));
        case 'week': return `${fmtDayMonth(start)}–${fmtDayMonth(end)} ${serverYear(end)}`;
        case 'month': return continuous ? `${fmtDay(start)} – ${fmtDay(end)}` : (isCurrent ? t('{period} (bis heute)', {period: fmtMonthShort(start)}) : fmtMonthShort(start));
        case 'year': return continuous ? `${fmtMonthShort(start)} – ${fmtMonthShort(end)}` : (isCurrent ? t('{period} (bis heute)', {period: serverYear(start)}) : `${serverYear(start)}`);
        case 'decade': return `${serverYear(start)}–${serverYear(end)}`;
        default: return '';
      }
    }

    // Wie formatPeriodLabel(), aber fürs Dateinamensfeld beim CSV-/Bild-
    // Export (exportFilename-Getter weiter unten): "Heute"/"(bis heute)" löst
    // sich auf das tatsächliche Datum auf (windowEnd, exklusiv, daher -1s)
    // statt das relative Wort stehen zu lassen — ein heute heruntergeladener
    // Export bliebe sonst beim erneuten Ansehen (z. B. nächste Woche) nicht
    // mehr erkennbar, ab wann er galt. Trennzeichen ("-"/"_" statt "–"/"·")
    // bewusst dateinamentauglich statt der Lesetypografie aus
    // formatPeriodLabel(); die eigentliche Zeichen-Bereinigung (Leerzeichen,
    // verbotene Zeichen) übernimmt sanitizeFilename().
    function formatPeriodForFilename(range, continuous, windowStart, windowEnd, isCurrent) {
      if (windowStart == null || windowEnd == null) return '';
      const start = new Date(windowStart * 1000);
      const end = new Date(windowEnd * 1000 - 1000);
      switch (range) {
        case 'hour': return `${fmtDay(start)}_${fmtTime(start).replace(':', '-')}-${fmtTime(end).replace(':', '-')}`;
        case 'day': return continuous ? `${fmtDay(start)}-${fmtDay(end)}` : fmtDay(isCurrent ? end : start);
        case 'week': return `${fmtDayMonth(start)}-${fmtDayMonth(end)}_${serverYear(end)}`;
        case 'month': return continuous ? `${fmtDay(start)}-${fmtDay(end)}` : (isCurrent ? `${fmtMonthYear(start)}_bis_${fmtDay(end)}` : fmtMonthYear(start));
        case 'year': return continuous ? `${fmtMonthYear(start)}-${fmtMonthYear(end)}` : (isCurrent ? `${serverYear(start)}_bis_${fmtDay(end)}` : `${serverYear(start)}`);
        case 'decade': return `${serverYear(start)}-${serverYear(end)}`;
        default: return '';
      }
    }

    // Entfernt Dateisystem-kritische Zeichen und macht Leerzeichen zu "_" —
    // gemeinsam für Chart-Namen und formatPeriodForFilename()-Ergebnis
    // genutzt (exportFilename-Getter weiter unten).
    function sanitizeFilename(s) {
      return String(s)
        .replace(/[\\/:*?"<>|]/g, '')
        .replace(/[(),]/g, '')
        .trim()
        .replace(/\s+/g, '_');
    }

    // Kein "Als Bild speichern"-Icon mehr (toolbox.feature.saveAsImage): Es lag oben rechts über der
    // obersten Beschriftung der rechten Achse, sobald ein Chart zwei Achsen hat (Forum-Feedback, 5. November
    // 2026). Zentral statt an den Aufrufen aller Renderpfade (render()/renderTimelineMulti()/renderDonut()).
    function toolboxOption() {
      return {show: false};
    }

    function previousPeriodLabel(range) {
      return ({
        hour: t('Vorherige Stunde'), day: t('Vortag'), week: t('Vorwoche'),
        month: t('Vormonat'), year: t('Vorjahr'), decade: t('Vorherige Dekade'),
      })[range] || t('Vorperiode');
    }

    function previousYearPeriodLabel(range) {
      return ({
        hour: t('Vorjahresstunde'), day: t('Vorjahrestag'), week: t('Vorjahreswoche'),
        month: t('Vorjahresmonat'), year: t('Vorjahr'), decade: t('Vorjahresdekade'),
      })[range] || t('Vorjahreszeitraum');
    }

    // Zwei Zeiträume bekommen keine zweite Vergleichszeile, aus zwei
    // verschiedenen Gründen (beide in tests/test_query.py gemessen):
    //
    //   "Jahr"   — die Vorperiode IST das Vorjahr. Für jedes abgeschlossene
    //              Jahr liefern beide Modi buchstäblich dasselbe Fenster; im
    //              laufenden Jahr unterscheiden sie sich nur darin, dass der
    //              Vorjahresvergleich am selben TAG des Vorjahres endet statt
    //              am Jahresende. Das ist ein echter Unterschied — aber beide
    //              Zeilen trugen dafür dasselbe Wort "Vorjahr", und zwei
    //              Fenster unter einer Beschriftung kann niemand
    //              auseinanderhalten. Soll der faire Jahresvergleich zurück,
    //              braucht er ein eigenes Wort, keine zweite "Vorjahr"-Zeile.
    //   "Dekade" — dort ist der Modus schlicht falsch: er schiebt das
    //              Jahrzehnt um EIN Jahr zurück, das Ergebnis überlappt also
    //              genau den Zeitraum, gegen den es verglichen wird.
    const COMPARE_YEAR_RANGES = ['hour', 'day', 'week', 'month'];

    function compareYearAvailable(range) {
      return COMPARE_YEAR_RANGES.includes(range);
    }

    // Feld "Jahre" beim Vergleich "Langzeit" (Mehrjahresvergleich): Zahl der
    // Vorjahre zusätzlich zum angezeigten Jahr, 0 = alle Jahre mit Daten. Ein
    // einzelnes Vorjahr gibt es hier nicht — das ist "Vorjahr".
    const COMPARE_YEARS_OPTIONS = [
      {value: 2, label: '2'},
      {value: 5, label: '5'},
      {value: 10, label: '10'},
      {value: 0, label: t('Alle')},
    ];

    // Durchschnitt der GEZEICHNETEN Werte, oder null wenn es keine gibt.
    // Selbst gerechnet statt ECharts' eigenem Durchschnitts-Typ für markLine
    // — Begründung in entity_detail.js (dort steht dieselbe Funktion).
    function averageOf(values) {
      const zahlen = values.filter(Number.isFinite);
      if (!zahlen.length) return null;
      return zahlen.reduce((summe, v) => summe + v, 0) / zahlen.length;
    }

    // Gleitender Durchschnitt (Optionen-Menü, "Durchschnittslinie" →
    // "Gleitend") — zentriertes Fenster über die tatsächlich gezeichneten
    // Punkte (mainPoints), nicht über s.points, aus demselben Grund wie beim
    // flachen Durchschnitt: resamplePoints() fasst Zähler/Schalter per SUMME
    // zusammen, Rohpunkte lägen sonst auf einer anderen Skala.
    //
    // Fensterbreite als fester ANTEIL der gezeichneten Punkte (1/12,
    // zwischen 3 und 60 Punkten gekappt) statt einer festen Anzahl Tage —
    // dadurch funktioniert dieselbe Formel unverändert bei jeder Auflösung
    // (Auto/Medium/Coarse) und jedem Zeitraum, ohne RESOLUTION_SECONDS hier
    // ein zweites Mal auszuwerten. Die Note im Menü zeigt die sich daraus
    // ergebende ungefähre Zeitspanne an (siehe render()).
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

    const RESOLUTION_SECONDS = {
      hour: {medium: 5 * 60, coarse: 15 * 60},
      // full: die komplette Periode als EIN Balken — z. B. "Tag" bei
      // Zeitraum "Tag", um mehrere Entitäten als jeweils einen einzigen
      // Gesamtwert der Periode miteinander zu vergleichen (Ranking, siehe
      // render()), statt als vielteilige Zeitreihe. Bei Woche/Monat/Jahr
      // bewusst großzügig gerundete, aber sichere Obergrenzen (nie kürzer
      // als die tatsächliche Fensterlänge) statt exakter Kalenderlängen —
      // resamplePoints() braucht nur "groß genug, dass alle Punkte in
      // Bucket 0 fallen", keine exakte Sekundenzahl.
      day: {medium: 30 * 60, coarse: 60 * 60, full: 24 * 60 * 60},
      week: {medium: 6 * 60 * 60, coarse: 24 * 60 * 60, full: 7 * 24 * 60 * 60},
      month: {medium: 24 * 60 * 60, coarse: 7 * 24 * 60 * 60, full: 31 * 24 * 60 * 60},
      year: {medium: 30 * 24 * 60 * 60, coarse: 90 * 24 * 60 * 60, full: 366 * 24 * 60 * 60},
      decade: {medium: 365 * 24 * 60 * 60, coarse: 2 * 365 * 24 * 60 * 60},
    };
    // Ab einem Tag zählt der Kalender statt fester Sekunden: 30-Tage-Abschnitte legten Februar und März in einen Balken,
    // 24-Stunden-Abschnitte bei der Zeitumstellung zwei Tage. RESOLUTION_SECONDS gibt dort nur noch die ungefähre Breite an.
    // Gleiche Tabelle in chart-tile-render.js.
    const CALENDAR_STEPS = {
      week: {coarse: {days: 1}},
      month: {medium: {days: 1}, coarse: {days: 7}},
      year: {medium: {months: 1}, coarse: {months: 3}},
      decade: {medium: {months: 12}, coarse: {months: 24}},
    };
    const RESOLUTION_LABELS = {
      hour: {medium: t('5 Minuten'), coarse: t('15 Minuten')},
      day: {medium: t('30 Minuten'), coarse: t('1 Stunde'), full: t('Tag')},
      week: {medium: t('6 Stunden'), coarse: t('1 Tag'), full: t('Woche')},
      month: {medium: t('1 Tag'), coarse: t('1 Woche'), full: t('Monat')},
      year: {medium: t('1 Monat'), coarse: t('3 Monate'), full: t('Jahr')},
      decade: {medium: t('1 Jahr'), coarse: t('2 Jahre')},
    };

    // Zeigt bei "Automatisch" die tatsächlich vom Server gelieferte Auflösung
    // an (Konzept "Auto-Auflösung anzeigen") — statt die Server-Logik hier zu
    // duplizieren (die je nach Zähler/Standard/Schalter UND pro Entität
    // unterschiedlich ausfällt, siehe FINE_LEVEL/BAR_RESOLUTION in query.py),
    // wird die Auflösung direkt aus dem Abstand der tatsächlich gelieferten
    // Punkte abgelesen — datengetrieben, also immer korrekt, unabhängig von
    // Aggregationstyp und ohne eigene Kopie der Backend-Logik. Median statt
    // Minimum/Durchschnitt, damit einzelne Lücken (z. B. eine Pause in den
    // Messwerten) das Ergebnis nicht verzerren.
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

    // Gesamt-Einschaltdauer aus rohen AN/AUS-Zeitstempeln — dieselbe Paar-
    // bildung (jeder Punkt gilt bis zum nächsten, letzter bis windowEnd) wie
    // renderTimelineMulti() beim Zeichnen der Zeitstrahl-Balken, hier nur für
    // die Summe statt fürs Rendering. Im Rohwerte-/Zeitstrahl-Modus sind die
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

    const DURATION_UNITS = [
      [365 * 24 * 3600, n => t.n('{count} Jahr', '{count} Jahre', n)],
      [30 * 24 * 3600, n => t.n('{count} Monat', '{count} Monate', n)],
      [7 * 24 * 3600, n => t.n('{count} Woche', '{count} Wochen', n)],
      [24 * 3600, n => t.n('{count} Tag', '{count} Tage', n)],
      [3600, n => t.n('{count} Stunde', '{count} Stunden', n)],
      [60, n => t.n('{count} Minute', '{count} Minuten', n)],
      [1, n => t.n('{count} Sekunde', '{count} Sekunden', n)],
    ];
    function fmtDurationLabel(seconds) {
      if (seconds == null) return '';
      for (const [unitSeconds, label] of DURATION_UNITS) {
        if (seconds >= unitSeconds * 0.9) {
          return label(Math.max(1, Math.round(seconds / unitSeconds)));
        }
      }
      return t('{n} Sekunden',{n: Math.round(seconds)});
    }

    // Tooltip-Zeitstempel richten sich nach der TATSÄCHLICHEN Bucket-Breite der
    // Daten (detectResolutionSeconds), nicht nach dem Zeitraum-Namen — die
    // Auflösung kann pro Zeitraum manuell überschrieben werden (Auflösung:
    // Automatisch/medium/coarse), und die Uhrzeit ist bei Tages-Buckets oder
    // gröber ohnehin immer Mitternacht, also reine Information ohne Wert.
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

    // ECharts stapelt auf einer Zeit-Achse nach INDEX in den Daten, nicht nach
    // Zeitstempel (nachgemessen mit ECharts 5.6: Serie B mit Beginn im April
    // landete auf Serie A vom Januar). Der Server liefert Buckets aber erst ab
    // dem ersten vorhandenen Wert — beginnen gestapelte Serien in
    // verschiedenen Perioden, rutscht die spätere nach links. Deshalb werden
    // alle Serien eines Stapels vor dem Zeichnen auf die Vereinigung ihrer
    // Zeitstempel gebracht; fehlende Stellen bekommen einen null-Wert (kein
    // Balken, keine erfundene "0"). Tooltips lassen null-Zeilen weg.
    // Gleiche Funktion in dashboard-tiles.js bzw. chart_editor.js.
    function padStackedSeries(seriesList) {
      const groups = new Map();
      seriesList.forEach(s => {
        if (!s.stack) return;
        if (!groups.has(s.stack)) groups.set(s.stack, []);
        groups.get(s.stack).push(s);
      });
      groups.forEach(list => {
        if (list.length < 2) return;
        const xs = new Set();
        list.forEach(s => s.data.forEach(p => xs.add(p[0])));
        const sorted = [...xs].sort((a, b) => a - b);
        list.forEach(s => {
          if (s.data.length === sorted.length) return;
          const byX = new Map(s.data.map(p => [p[0], p]));
          s.data = sorted.map(x => byX.get(x) || [x, null]);
        });
      });
    }

    // Ein rollierendes Fenster beginnt nicht an einer Tagesgrenze (z. B. 14:39).
    // Stunden- und Tagesbuckets, die daran hingen, lägen neben den Achsen-Ticks
    // (lokale Mitternacht). Deshalb auf die lokale Mitternacht abrunden, sofern
    // die Bucket-Breite den Tag teilt; "full" bleibt am Fensteranfang, damit alle
    // Punkte in Bucket 0 fallen. Gleiche Funktion in dashboard-tiles.js.
    function bucketAnchor(windowStart, seconds, preset) {
      if (preset === 'full' || seconds < 3600 || 86400 % seconds !== 0) return windowStart;
      const midnight = new Date(windowStart * 1000);
      midnight.setHours(0, 0, 0, 0);
      return midnight.getTime() / 1000;
    }

    // Beginnt ein rollierendes Fenster mitten im Tag, liegt der erste Bucket
    // (Mitternacht) vor dem Achsenanfang: der Balken ragt über die y-Achse und
    // verdeckt deren Beschriftung. Die Achse beginnt dann eine halbe
    // Bucket-Breite vor dem ersten Balken, sodass er ganz im Diagramm liegt.
    // Gleiche Funktion in dashboard-tiles.js.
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

    function resamplePoints(points, range, preset, aggregationType, windowStart) {
      const seconds = RESOLUTION_SECONDS[range] && RESOLUTION_SECONDS[range][preset];
      if (!seconds || !points.length || windowStart == null) return points;
      const step = CALENDAR_STEPS[range] && CALENDAR_STEPS[range][preset];
      const anchor = step ? 0 : bucketAnchor(windowStart, seconds, preset);
      let span = [0, 0];  // letzter Kalenderabschnitt: die Punkte sind sortiert, das spart je Punkt eine Datumsrechnung
      const bucketStart = ts => {
        if (!step) return anchor + Math.floor((ts - anchor) / seconds) * seconds;
        if (ts < span[0] || ts >= span[1]) span = window.ServerTime.calendarSpan(ts, step, windowStart);
        return span[0];
      };
      const groups = new Map();
      points.forEach(point => {
        const bucket = bucketStart(point.ts);
        const entry = groups.get(bucket) || {values: [], minima: [], maxima: []};
        if (Number.isFinite(point.value)) entry.values.push(point.value);
        if (Number.isFinite(point.min)) entry.minima.push(point.min);
        if (Number.isFinite(point.max)) entry.maxima.push(point.max);
        groups.set(bucket, entry);
      });
      return Array.from(groups.entries()).sort((a, b) => a[0] - b[0]).map(([bucket, entry]) => {
        const value = aggregationType === 'standard'
          ? entry.values.reduce((sum, v) => sum + v, 0) / entry.values.length
          : entry.values.reduce((sum, v) => sum + v, 0);
        return {
          ts: bucket,
          value,
          min: entry.minima.length ? Math.min(...entry.minima) : value,
          max: entry.maxima.length ? Math.max(...entry.maxima) : value,
        };
      }).filter(point => Number.isFinite(point.value));
    }

    // Zeitabschnitt eines Balkens für ChartAreas.barLayout(): die Breite, die der Server liefert (BAR_RESOLUTION und
    // LIVE_BUCKET_SECONDS in query.py), oder die gröbere aus der gewählten Auflösung. preset 'auto' heißt: die Punkte bleiben,
    // wie sie sind.
    function barResolution(range, preset, aggregationType) {
      const auto = {
        hour: {seconds: aggregationType === 'counter' ? 300 : 60}, day: {seconds: 3600},
        week: {days: 1}, month: {days: 1}, year: {months: 1}, decade: {months: 12},
      }[range];
      const seconds = (RESOLUTION_SECONDS[range] || {})[preset];
      const chosen = (CALENDAR_STEPS[range] || {})[preset] || {seconds};
      const length = step => step.seconds || (step.days || step.months * 30) * 86400;
      return seconds && length(chosen) > length(auto) ? {step: chosen, preset} : {step: auto, preset: 'auto'};
    }

    // Zeitraum im Satz „Zu fein für …“.
    const PERIOD_NAMES = {
      hour: t('eine Stunde'), day: t('einen Tag'), week: t('eine Woche'), month: t('einen Monat'), year: t('ein Jahr'), decade: t('eine Dekade'),
    };

    // Handy: niedrigere Bereiche. Dieselbe Grenze wie in app.css.
    const narrowScreen = () => window.matchMedia('(max-width: 640px)').matches;

    // Gruppiert Punkte EINES Kalenderjahres nach tatsächlichem Kalendermonat
    // (0=Jan…11=Dez) statt nach fortlaufender Bucket-Breite wie
    // resamplePoints() — für renderYearsCompare() müssen aktuelles Jahr und
    // Vorjahr je Monat an DERSELBEN Kategorie-Position landen, damit Balken
    // nebeneinander stehen. Dieselbe Aggregation wie dort (Durchschnitt bei "standard", sonst Summe).
    function monthlyBuckets(points, aggregationType) {
      const groups = Array.from({length: 12}, () => []);
      points.forEach(point => {
        if (!Number.isFinite(point.value)) return;
        groups[window.ServerTime.parts(point.ts).month - 1].push(point.value);  // Kalendermonat des Servers, nicht des Browsers
      });
      return groups.map(values => {
        if (!values.length) return null;
        const sum = values.reduce((total, v) => total + v, 0);
        return aggregationType === 'standard' ? sum / values.length : sum;
      });
    }

    // Laufsumme über monthlyBuckets()-Werte. Zwei verschiedene Sorten Lücke,
    // zwei verschiedene Antworten: eine Lücke MITTEN im Jahr (Sensor kurz
    // offline) hält die bisherige Summe und läuft mit den nächsten echten
    // Monaten weiter — ein einzelner fehlender Monat soll den Rest des
    // Jahres nicht auf 0 zurückwerfen. Monate NACH dem letzten echten Wert
    // (das laufende, noch nicht abgeschlossene Jahr) geben dagegen null
    // zurück: dieselbe Zusage wie überall sonst im Chart, nie in die Zukunft
    // fortzuschreiben (siehe windowEnd-Kommentar bei load()) — die Balken
    // brechen dort ohnehin ab, eine bis Dezember flach weiterlaufende Linie
    // daneben sähe wie ein Widerspruch auf demselben Chart aus.
    function cumulate(values) {
      let lastReal = -1;
      values.forEach((v, i) => { if (v != null) lastReal = i; });
      let sum = 0;
      return values.map((v, i) => {
        if (i > lastReal) return null;
        if (v != null) sum += v;
        return sum;
      });
    }

    // Bewusst außerhalb von x-data (siehe entity_detail.html: ECharts verlässt
    // sich auf `this` als echtes Objekt, nicht Alpines reaktiven Proxy).
    let chartInstance = null;
    // Beim stillen Nachladen (Chip) wird ohne Animation neu gezeichnet: setOption(…, true) ersetzt die Serien,
    // und ECharts würde den Chart sonst jede Minute neu einwachsen lassen. Ein Wrapper statt einer Option an
    // jedem der vielen setOption-Aufrufe der Zeichenpfade.
    let quietRender = false;
    function newChartInstance() {
      const instance = echarts.init(document.getElementById('chart'));
      TooltipHold.attach(instance);
      const rawSetOption = instance.setOption.bind(instance);
      instance.setOption = (option, ...rest) => rawSetOption(quietRender ? {...option, animation: false} : option, ...rest);
      return instance;
    }
    // Anklickbare Serien des gezeichneten Diagramms (chart-click.js). Zeichenpfade ohne Sprung (Zeitstrahl, Donut, Heatmap,
    // Anteile) lassen die Liste leer, Hilfsserien stehen nicht darin.
    let clickSeries = [];
    // Der zuletzt gezeigte Tooltip nannte nur den Bereich unter dem Zeiger.
    let shortTooltip = false;
    // Gezeichnete Bereiche: {areas, mobile, height, bars, rows (Serienindex -> Rechtecke), axisAreas (Bereich je Y-Achse)},
    // null = ungeteiltes Chart. Wie chartInstance außerhalb von x-data: ECharts bekäme sonst Alpines Proxys als Daten.
    let areaCtx = null;
    // Achsen und Ränder eines ungeteilten Charts mit mehr als zwei Einheiten (ChartTileRender.axisFrame()), sonst null.
    let axisCtx = null;

    // Zeitraum aus der Adresse, den rememberPeriod() vor einem Sprung hineingeschrieben hat: der Rückweg zeigt wieder ihn.
    // Eine Stunde steht als Uhrzeit darin, ein Versatz ab jetzt wäre nach der nächsten vollen Stunde ein anderer.
    function periodFromUrl() {
      const query = new URLSearchParams(location.search);
      const range = query.get('range');
      if (!CHART_ID || query.has('edit') || !['hour', 'day', 'week', 'month', 'year', 'decade'].includes(range)) return null;
      if (query.get('continuous') === 'true') {
        return {range, continuous: true, offset: Math.min(0, parseInt(query.get('offset'), 10) || 0)};
      }
      const date = query.get('date') || '';
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return null;
      const [y, m, d] = date.split('-').map(Number);
      const hour = /^\d{1,2}$/.test(query.get('hour') || '') ? Math.min(23, Number(query.get('hour'))) : 12;
      const anchorMs = range === 'hour' ? ServerTime.toEpoch(y, m, d, hour, 30) * 1000 : PeriodNavigation.dayAnchor(y, m, d);
      if (PeriodNavigation.anchorDate(anchorMs) !== date) return null;
      return {range, continuous: false, anchorMs, offset: PeriodNavigation.offsetForRange(range, anchorMs)};
    }
    // Takt des automatischen Nachladens, wie die Dashboard-Kacheln (dashboard-tiles.js).
    const REFRESH_INTERVAL_MS = 60000;
    // Legendenname der Hauptserie -> Namen ihrer Begleitserien (Vorjahr/Vorperiode,
    // gleitender Ø). Sie folgen dem Legenden-Umschalter der Hauptserie, siehe
    // toggleLegendItem() und render().
    let legendCompanions = {};
    // Schichten der verdichteten Spalten im Zeitstrahl, je Element über den Index im sechsten Wert
    // (ECharts führt in Werten keine Listen), siehe renderTimelineMulti().
    let timelineParts = [];

    // Ziehen zum Umsortieren der "Angezeigte Namen"-Liste. Anders als bei den
    // Dashboard-Kacheln (dashboard-tiles.js, setupDragAndDrop() — dort reines
    // DOM ohne konkurrierendes Framework) werden die Zeilen hier von Alpines
    // x-for gerendert. Während des Ziehens per insertBefore direkt im DOM zu
    // verschieben (die ursprüngliche Fassung) gerät mit Alpines eigener,
    // keyed x-for-Verwaltung derselben Elemente in Konflikt: die Statistik-
    // Kacheln (die NIE manuell angefasst werden) aktualisieren sich sofort
    // korrekt, aber die manuell verschobene Zeile selbst hinkt hinterher und
    // "springt" erst beim nächsten x-for-Durchlauf an ihre neue Position.
    // Deshalb hier stattdessen: WÄHREND des Ziehens direkt das reaktive Array
    // (selectedEntityIds) umsortieren und dem DOM die Neupositionierung
    // vollständig überlassen — Alpine bleibt die einzige Instanz, die diese
    // Knoten je bewegt.
    function setupEntityDrag(component) {
      const container = document.getElementById('entity-names-list');
      if (!container || container.dataset.dragBound) return;
      container.dataset.dragBound = '1';
      let draggedId = null;
      let draggedEl = null;
      // dragstart selbst kann nicht prüfen, ob der Griff angefasst wurde —
      // event.target ist dort laut Spec immer das draggable-Element (die
      // ganze Zeile), nicht der tatsächlich angeklickte Kindknoten. Deshalb
      // hier per mousedown merken, dort ist event.target noch der reale
      // Klick-Zielknoten wie bei jedem anderen Maus-Event.
      let handleGrabbed = false;
      container.addEventListener('mousedown', e => {
        handleGrabbed = !!e.target.closest('.drag-handle');
      });
      container.addEventListener('dragstart', e => {
        const row = e.target.closest('.entity-name-row');
        if (!row) return;
        // Nur vom Ziehgriff aus starten — sonst interpretiert der Browser
        // einen Drag-Start auf dem input als Textauswahl/Fokus statt als
        // natives Drag (siehe Kommentar bei .drag-handle oben).
        if (!handleGrabbed) { e.preventDefault(); return; }
        draggedEl = row;
        draggedId = row.dataset.entityId;
        component.draggingEntityId = draggedId;
        // Reihenfolge vor dem Ziehen: der Weg zu einem Stapel führt über andere Zeilen und würde sie sonst umsortieren.
        component.dragOrderSnapshot = [...component.selectedEntityIds];
        row.classList.add('dragging');
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', draggedId || '');
      });
      container.addEventListener('dragover', e => {
        if (!draggedId) return;
        e.preventDefault();
        const row = e.target.closest('.entity-name-row');
        if (!row || row.dataset.entityId === draggedId) return;
        const fromIdx = component.selectedEntityIds.indexOf(draggedId);
        const overIdx = component.selectedEntityIds.indexOf(row.dataset.entityId);
        if (fromIdx === -1 || overIdx === -1) return;
        const rect = row.getBoundingClientRect();
        const before = (e.clientY - rect.top) < rect.height / 2;
        let targetIdx = overIdx + (before ? 0 : 1);
        if (targetIdx > fromIdx) targetIdx -= 1;
        if (targetIdx === fromIdx) return;
        const [id] = component.selectedEntityIds.splice(fromIdx, 1);
        component.selectedEntityIds.splice(targetIdx, 0, id);
      });
      container.addEventListener('dragend', () => {
        if (draggedEl) draggedEl.classList.remove('dragging');
        if (draggedId) component.load();
        component.draggingEntityId = null;
        component.dragOrderSnapshot = null;
        component.stackOver = null;
        component.areaOver = null;
        draggedEl = null;
        draggedId = null;
      });
    }

    // Darstellung der Zustände bei gewähltem chosen (null = keine Wahl: der
    // Standard je Zeitraum). Die Heatmap gibt es erst ab dem Monat, davor fällt
    // sie auf den Standard zurück.
    const stateModeFor = (range, chosen = null) => {
      if (chosen === 'heatmap') {
        return StateEntities.SERVER_SHARE_RANGES.includes(range) ? 'heatmap' : StateEntities.defaultMode(range);
      }
      return chosen || StateEntities.defaultMode(range);
    };

    function chartEditor() {
      return {
        chartId: CHART_ID,
        range: RANGE_KEY,
        continuous: CONTINUOUS,
        // Array statt Set — die Reihenfolge ist hier bedeutungsvoll (bestimmt
        // Legenden-/Statistik-Reihenfolge und Farbzuordnung) und muss per
        // Auf/Ab-Buttons in der "Angezeigte Namen"-Liste änderbar sein, was ein
        // Set nicht abbilden kann.
        selectedEntityIds: [...SELECTED_ENTITY_IDS],
        // Zuletzt gespeicherte Auswahl: der Hinweis auf fehlende Entitäten (_missing_entities.html,
        // note live) richtet sich danach, denn Speichern lädt die Seite nicht neu.
        savedEntityIds: [...SELECTED_ENTITY_IDS],
        // Ausgeblendete Serien — eigene Liste statt eines Flags je Eintrag,
        // weil selectedEntityIds bewusst ein flaches Array von IDs ist (siehe
        // Kommentar oben). Die Entität bleibt ausgewählt und behält ihren
        // Platz in der Reihenfolge, sie wird nur nicht abgefragt und nicht
        // gezeichnet — dieselbe Bedeutung wie hidden bei Spalten und Zeilen
        // im Tabellen-Editor.
        hiddenEntityIds: [...HIDDEN_ENTITY_IDS],
        seriesColors: {...SERIES_COLORS},
        // Mehrere Stapel: {groups: [{id, name}], members: {entity_id: id}}, {} = ein Stapel je Achse.
        stackGroups: JSON.parse(JSON.stringify(STACK_GROUPS || {})),
        // Bereiche untereinander (chart-areas.js): {areas: [{id, title, height}], members: {entity_id: id}}, {} = einer.
        chartAreas: JSON.parse(JSON.stringify(CHART_AREAS || {})),
        // In der Legende eingeklappte Bereiche, nur für diesen Besuch.
        legendClosedAreas: [],
        // Darstellung je Serie: {entity_id: {kind: 'bar'|'line', axis: 'own'}}; ohne Eintrag gilt die Entitätsart.
        seriesStyle: JSON.parse(JSON.stringify(SERIES_STYLE || {})),
        // Schwellen je Serie (ROADMAP 1.80): {entity_id: {items: [{value, color, line, label, band, hidden}], above, curve}},
        // siehe thresholds_clean() in chart_types.py. Aufgeklappte Zeilen und offenes „Farbe und Linie“ nur im Editor.
        thresholds: JSON.parse(JSON.stringify(THRESHOLDS || {})),
        thresholdsOpen: [],
        thresholdPickerFor: null,
        thresholdOutside: '',
        // Zahl der Einheiten, deren Achse am Handy keinen Platz hat.
        surplusAxes: 0,
        thresholdLineOptions: [
          {value: 'dashed', label: t('gestrichelt')},
          {value: 'dotted', label: t('gepunktet')},
          {value: 'solid', label: t('durchgezogen')},
          {value: 'none', label: t('aus')},
        ],
        draggingEntityId: null,
        dragOrderSnapshot: null,
        stackOver: null,
        areaOver: null,
        colorPickerFor: null,
        name: CHART_NAME,
        entityNames: {...ENTITY_NAMES},
        series: [],
        windowStart: null,
        windowEnd: null,
        // Natürliches, NIE an "jetzt" gedeckeltes Periodenende (vom Server,
        // query._window()) — bestimmt die X-Achsen-Ausdehnung, damit eine
        // laufende Woche/Monat/… immer bis zur vollen Kalendergrenze
        // angezeigt wird (z. B. bis Sonntag), auch ohne Daten in der Zukunft.
        // windowEnd (an "jetzt" gedeckelt) bleibt weiterhin maßgeblich dafür,
        // bis wohin der letzte bekannte Linienwert gehalten wird — dort wird
        // bewusst NICHT in die Zukunft fortgeschrieben.
        periodEnd: null,
        // Zeitraum-Navigation (‹ › und Kalender an der Zeitraumanzeige, nur
        // beim Anpassen) wie auf der Entitätsseite: 0 = laufende Periode,
        // -1 = eine davor usw. Ein Chart mit festem Zeitraum (PERIOD_ANCHOR)
        // startet in seiner Periode; beim Speichern wird die angezeigte
        // Periode übernommen (periodAnchorForSave).
        offset: PERIOD_ANCHOR ? PeriodNavigation.offsetForRange(RANGE_KEY, anchorDateToMs(PERIOD_ANCHOR)) : 0,
        // Zeitlicher Anker beim Wechsel des Zeitraums (siehe setRange()), wie
        // _rangeAnchorMs in entity_detail.js. Bei festem Zeitraum von Anfang an
        // gesetzt, damit ein Zeitraumwechsel vor dem ersten Laden ihn behält.
        _rangeAnchorMs: PERIOD_ANCHOR ? anchorDateToMs(PERIOD_ANCHOR) : null,
        isCurrent: true,
        // Zoom (chart-zoom.js): gewählter Ausschnitt in ms (null = voller Zeitraum), ob der Zoom gerade
        // angeboten wird, und wie viele Punkte gezeichnet sind (0 = dieser Zeichenpfad kennt keinen Zoom).
        // Alle drei setzt render(); ein Neuzeichnen verwirft den Ausschnitt.
        zoomRange: null,
        zoomAvailable: false,
        zoomPointCount: 0,
        // Nachladen beim Zoom (zoom-refine.js): '' | 'loading' | 'raw' | 'thinned' | 'toolarge' | 'error' | 'limit'.
        refineState: '',
        // Dasselbe für die Balken der Bereiche: '' | 'loading' | 'bars' | 'error' | 'limit', und die Stufe, die sie zeigen.
        refineBarState: '',
        barStepLabel: '',
        refineAvailable: false,
        // Explizit in load() gesetzt statt als Getter über this.series
        // berechnet — ein Getter, der this.series nur verschachtelt über
        // detectResolutionSeconds() liest, wurde von Alpines
        // Abhängigkeits-Tracking nach dem asynchronen Neuladen nicht
        // zuverlässig neu ausgewertet (zeigte den Badge z. B. erst nach
        // manuellem Umschalten von resolutionPreset, nie automatisch nach
        // load()). Eine direkt zugewiesene Property umgeht das vollständig.
        autoResolutionLabel: '',
        compare: COMPARE,
        // Ein gespeichertes Chart kann compare_mode="year" mit einem Zeitraum
        // tragen, der den Vorjahresvergleich nicht (mehr) anbietet — dann wäre
        // im Menü keine Zeile aktiv und der Knopf zeigte ein Wort, das nirgends
        // mehr auswählbar ist. "longterm" gibt es nur bei "Jahr"; passt der
        // Rest nicht (Rollierend, mehrere Entitäten), fällt load() auf
        // "Vorjahr" zurück.
        compareMode: COMPARE_MODE === 'longterm'
          ? (RANGE_KEY === 'year' ? 'longterm' : 'previous')
          : (compareYearAvailable(RANGE_KEY) ? COMPARE_MODE : 'previous'),
        // Laufsumme/Soll — Erweiterungen von "Vorjahr" bei range='year',
        // keine eigene Vergleichsoption (siehe render()). Wie der Vergleich
        // selbst mit dem Chart gespeichert (compare_settings, siehe save()).
        // compareSollEntityId braucht KEINE eigene Backend-Anbindung: die
        // Soll-Entität ist ganz normal Teil von selectedEntityIds (wird über
        // denselben entityPicker() ausgewählt, der sie bei Bedarf mit
        // toggleEntity() hinzufügt) und läuft durch dieselbe /api/query-multi-
        // Abfrage wie jede andere Entität — renderYearsCompare() zeichnet nur
        // GENAU DIESE eine als gepunktete Ziel-Linie statt als Balkenpaar.
        // '' bedeutet "keine Soll-Entität gewählt" — render() wechselt für
        // range='year' von der gewohnten Vorjahres-Schattenlinie auf die
        // Balkenpaare mit eigener Legende (siehe dort), sobald Soll ODER
        // Laufsumme aktiv ist (yearsCompareActive) — die kalendermonatsweise
        // Kumulierung (monthlyBuckets()/cumulate()) läuft ohnehin nur dort,
        // die Schattenlinie kennt keine Monats-Buckets.
        // Eine gespeicherte Soll-Entität gilt nur, solange sie noch zur
        // Auswahl des Charts gehört; sie steckt dort schon (wurde mit
        // gespeichert), deshalb sollAutoAdded false — Leeren entfernt sie nicht.
        compareSollEntityId: (COMPARE_SETTINGS.target && SELECTED_ENTITY_IDS.includes(COMPARE_SETTINGS.target)) ? COMPARE_SETTINGS.target : '',
        compareCumsum: !!COMPARE_SETTINGS.cumsum,
        // true, solange die aktuelle compareSollEntityId NUR deshalb in
        // selectedEntityIds steckt, weil setSollEntity() sie dort hinein
        // genommen hat (nicht, weil sie schon vorher regulär gewählt war)
        // — entscheidet, ob clearSollEntity() sie beim Leeren des Feldes
        // wieder entfernen darf (siehe dort).
        sollAutoAdded: false,
        // Mehrjahresvergleich (compareMode 'longterm', "Jahre" siehe
        // COMPARE_YEARS_OPTIONS) — wie Laufsumme/Soll mit dem Chart
        // gespeichert (compare_settings).
        compareYearsOptions: COMPARE_YEARS_OPTIONS,
        compareYears: COMPARE_SETTINGS.years ?? 5,
        multiYearAverage: COMPARE_SETTINGS.average ?? true,
        multiYearTableMode: 'values',
        multiYearMonths: [t('Jan'), t('Feb'), t('Mär'), t('Apr'), t('Mai'), t('Jun'), t('Jul'), t('Aug'), t('Sep'), t('Okt'), t('Nov'), t('Dez')],
        showPoints: SHOW_POINTS,
        showValues: SHOW_VALUES,
        averageLine: AVERAGE_LINE,
        areaFill: AREA_FILL,
        stacked: STACKED,
        normalize: NORMALIZE,
        averageStyle: AVERAGE_STYLE,
        horizontal: HORIZONTAL,
        // Gespeicherte Wahl, aber nur wo Rohwerte überhaupt möglich sind: bis
        // Woche und nicht zusammen mit Periodenvergleich (Vergleich hat Vorrang,
        // siehe toggleRaw()). Sonst bliebe ein unsichtbar aktives raw=true.
        raw: RAW && !COMPARE && ['hour', 'day', 'week'].includes(RANGE_KEY),
        // Zeitstrahl (AN-Intervalle statt Linie/Balken) — wie auf der
        // Entität-eigenen Chart-Seite, hier nur sinnvoll/anwählbar, wenn ALLE
        // geladenen Serien Schalter sind (siehe allSwitch-Getter); bei
        // gemischten Charts bliebe unklar, was eine gemeinsame Zeitstrahl-
        // Achse für eine Standard-/Zähler-Serie bedeuten sollte. Aus
        // CHART_TYPE vorbelegt (persistiert über save(), siehe dort) statt
        // fest false — sonst würde jeder Seitenaufruf die zuletzt für dieses
        // Chart gespeicherte Wahl verwerfen.
        timeline: ['timeline', 'shares', 'changes', 'heatmap'].includes(CHART_TYPE),
        // Zustands-Charts: Zeitstrahl, Anteile oder Wechsel je Zustands-Entität
        // (die Balken-Ansichten laufen über dieselbe timeline-Weiche, damit die
        // Zeitverlauf-Optionen im Menü ausgeblendet bleiben). Gespeichert als
        // chart_type "timeline", "shares" oder "changes".
        // Ohne gewählte Ansicht ("auto") gilt je Zeitraum der Standard
        // (StateEntities.defaultMode); eine Wahl (stateChosen) bleibt, auch über
        // einen Zeitraumwechsel, und wird als chart_type gespeichert.
        // Die Heatmap gibt es erst ab dem Monat. heatmapWanted merkt den Wunsch
        // (gespeichert oder per Klick), auch wenn der Zeitraum gerade zu kurz
        // ist und stateMode deshalb auf den Standard zurückfällt — beim
        // Zurückwechseln kommt sie wieder (stateModeFor()).
        heatmapWanted: CHART_TYPE === 'heatmap',
        stateMode: stateModeFor(RANGE_KEY, ['timeline', 'shares', 'changes', 'heatmap'].includes(CHART_TYPE) ? CHART_TYPE : null),
        stateChosen: ['timeline', 'shares', 'changes', 'heatmap'].includes(CHART_TYPE),
        // Gezeichneter Zustand je Zustands-Entität der Heatmap: Rohtext, nicht
        // der Index (siehe saved_charts.heatmap_states). Fehlt er, gilt die
        // Vorbelegung (StateEntities.heatmapIndexFor()).
        heatmapStates: {...HEATMAP_STATES},
        // Ob die Darstellungsart schon feststeht (gespeichert oder per Klick
        // gewählt). Solange nicht, wird ein reines Schalter-Chart nach dem
        // Laden automatisch zum Zeitstrahl (Standard) — siehe load().
        typeChosen: CHART_TYPE !== 'auto',
        // Donut statt Zeitverlauf — ein Anteil je Serie (Summe/Durchschnitt/
        // Letzter Wert, siehe donutAggregation) statt einer Zeitachse.
        // Eigenes Feld statt eines dritten timeline-artigen Strings, weil
        // beide Darstellungsarten im Menü als ZWEI verschiedene Zeilen
        // auftreten (Darstellungsart oben, Zeitstrahl darunter, nur bei
        // Zeitverlauf sichtbar) — siehe setDisplayMode()/render() unten.
        donut: CHART_TYPE === 'donut',
        donutAggregation: DONUT_AGGREGATION,
        resolutionPreset: RESOLUTION_PRESET,
        dynamicYAxis: DYNAMIC_Y_AXIS,
        // Min/Max/Ø in der Legende statt einer separaten Kachel-Reihe (siehe
        // render(): die Legende wird komplett selbst gebaut statt ECharts'
        // eigene zu zeigen, damit Statistik und Serien-Umschalter ein
        // einziges Element sind). legendHiddenIds statt eines Set — direkte
        // .includes()-Aufrufe in Template-Ausdrücken sind bei Alpine
        // zuverlässig reaktiv, ein Set (oder ein Getter, der verschachtelt
        // darauf zugreift) war es an anderer Stelle in dieser Datei
        // nachweislich nicht (siehe autoResolutionLabel-Kommentar oben).
        chartStats: CHART_STATS,
        legendMetrics: [...LEGEND_METRICS],
        // Welche der beiden "Statistik in Legende"-Darstellungen gezeigt
        // wird — wie legendMetrics ein gespeichertes Chart-Feld (siehe
        // save()), damit sie beim erneuten Öffnen erhalten bleibt.
        legendStyle: LEGEND_STYLE,
        // '' = folgt der globalen Legendengröße (Einstellungen → Darstellung), sonst 'normal' | 'small'.
        legendSize: LEGEND_SIZE || '',
        get legendSizeShown() { return this.legendSize || document.documentElement.dataset.legendSize || 'normal'; },
        // Bei 'off' fällt der Serien-Umschalter der Legende weg: Ausblendungen per Klick
        // (nur Ansicht) werden zurückgesetzt, die im Chart gespeicherte Ausblendung bleibt.
        setLegendStyle(style) {
          this.legendStyle = style;
          if (style === 'off' && this.legendHiddenIds.length) {
            this.legendHiddenIds = [];
            this.render();
          }
        },
        decimals: DECIMALS,
        legendHiddenIds: [],
        optionsMenuOpen: false,
        legendMenuOpen: false,
        compareMenuOpen: false,
        // Hinweis unter der Leiste, wenn die gewählte Gruppierung nicht mehr passte und auf „Automatisch“ gesprungen ist.
        groupingNotice: '',
        // Ein bereits gespeichertes Chart öffnet sich im reinen Anzeige-Modus
        // (nur Chart + Zeitraum/Vergleich) — der "Anpassen"-Button schaltet
        // erst dann Entitäts-Auswahl und Speichern/Löschen sichtbar. Ein noch
        // ungespeichertes neues Chart hat nichts anzuzeigen, startet also
        // direkt im Bearbeiten-Modus. Der "Bearbeiten"-Button auf der
        // Charts-Übersicht verlinkt mit ?edit=1 hierher, um direkt im
        // Bearbeiten-Modus zu starten statt erst über "Anpassen" umschalten
        // zu müssen.
        editing: !CHART_ID || new URLSearchParams(location.search).has('edit'),
        // Eingebettet im Kachel-Popup des Dashboards: nur ansehen, aber mit Zeitraum/Vergleichen.
        popup: new URLSearchParams(location.search).get('popup') === '1',
        // Zustands-Entitäten, die wegen gemischter Zahlen-Entitäten nicht
        // gezeichnet werden (siehe load()).
        droppedStateIds: [],
        loading: false,
        loadError: false,
        // Die Rohwerte-Abfrage hat die Grenze überschritten (413), kein allgemeiner Fehler.
        loadErrorTooMany: false,
        // Teilausfall: Serien, deren Block nicht geladen wurde, und Serien mit zu vielen Rohwerten (series-loader.js).
        missingIds: [],
        limitedIds: [],
        retrying: false,
        // Automatisches Nachladen (Chip neben "CSV"): Standard aus der Installation (Einstellungen,
        // Darstellung, data-page-refresh an <html>), der Schalter im Chip-Menü gilt nur für diese Seite.
        refreshOn: document.documentElement.dataset.pageRefresh !== 'off',
        refreshMenuOpen: false,
        refreshAge: 0,  // Sekunden seit dem letzten Laden, nur gepflegt, solange das Chip-Menü offen ist
        _lastRefresh: Date.now(),
        saving: false,
        _navigating: false,
        savedMessage: '',
        _requestId: 0,
        // Handy: angetippter Zeitraum mit den Werten darunter (_chart_pick.html) und seine Stelle auf der Achse.
        pick: null,
        _pickAt: null,

        get selectedCount() { return this.selectedEntityIds.length; },
        get legendMetricOptions() { return LEGEND_METRIC_OPTIONS; },
        labelFor(entityId) { return ENTITY_LABELS[entityId] || entityId; },
        unitFor(entityId) { return ENTITY_UNITS[entityId] || ''; },
        get visibleEntityIds() {
          return this.selectedEntityIds.filter(id => !this.hiddenEntityIds.includes(id));
        },
        // Farbe hängt an der Position in der GESAMTEN Liste, nicht am Index
        // der geladenen Serien: sonst rutschten beim Ausblenden einer Serie
        // alle folgenden eine Farbe weiter, und ein kurzes Ein-/Ausblenden
        // färbte das halbe Chart um.
        colorIndexFor(entityId) {
          const idx = this.selectedEntityIds.indexOf(entityId);
          return idx === -1 ? 0 : idx;
        },
        // Eigene Farbe je Serie ("palette:N" oder "#rrggbb", siehe
        // saved_charts.series_colors), sonst Palettenfarbe nach Position.
        // Gleiche Regel wie colorFor() in dashboard-tiles.js.
        colorFor(entityId) {
          // Die Anzahl-Linie neben der Dauer ("Beides") hat keinen eigenen Eintrag in der Liste: feste Linienfarbe.
          if (entityId.endsWith('#count')) return getComputedStyle(document.body).getPropertyValue('--accent-line').trim() || '#006787';
          const own = this.seriesColors[entityId];
          if (typeof own === 'string') {
            if (own.startsWith('palette:') && PALETTE[+own.slice(8)]) return PALETTE[+own.slice(8)];
            if (/^#[0-9a-f]{6}$/i.test(own)) return own;
          }
          return PALETTE[this.colorIndexFor(entityId) % PALETTE.length];
        },
        // null = zurück auf Auto. Neues Objekt statt Mutation, damit Alpine
        // die Änderung sicher bemerkt (wie bei heatmapStates).
        setSeriesColor(entityId, value) {
          const next = {...this.seriesColors};
          if (value) next[entityId] = value;
          else delete next[entityId];
          this.seriesColors = next;
          this.render();
        },
        toggleEntityHidden(entityId) {
          const idx = this.hiddenEntityIds.indexOf(entityId);
          if (idx === -1) this.hiddenEntityIds.push(entityId);
          else this.hiddenEntityIds.splice(idx, 1);
          this.load();
        },
        get hasData() { return this.series.some(s => s.points.length > 0 || (s.columns && s.columns.length > 0)); },
        // "Punkte" markiert einzelne Datenpunkte auf einer Linie — für
        // Balken-Serien (Zähler/Schalter, siehe chart_type-Kommentar bei
        // render()) ohne jede Wirkung, deshalb nur sichtbar, wenn mindestens
        // eine der aktuell geladenen Serien tatsächlich als Linie gerendert wird.
        get hasLineSeries() { return this.series.some(s => s.chart_type === 'line'); },
        // Gegenstück für "Werte anzeigen": eine Zahl je Balken bleibt lesbar,
        // dieselbe Beschriftung an jedem Punkt einer Linie (oft hunderte je
        // Serie) überdeckt dagegen die Kurve — deshalb nur bei mindestens
        // einer Balken-Serie angeboten. Im Zeitstrahl-/Rohwerte-Modus liefert
        // der Server ausschließlich chart_type 'line', die Zeile verschwindet
        // dort also automatisch (früher: :disabled="timeline").
        get hasBarSeries() { return this.series.some(s => s.chart_type === 'bar'); },
        // Auflösung "Voll" (Tag/Woche/Monat/Jahr, je nach Zeitraum — siehe
        // RESOLUTION_LABELS[range].full) fasst den kompletten Zeitraum zu
        // GENAU EINEM Wert je Entität zusammen, jede Entität bekommt dabei
        // eine eigene Kategorie auf der Achse (Ranking-Vergleich, s.
        // render()). Eigener Getter statt der lokalen Konstante in render():
        // wird auch im Template gebraucht (Ausrichtung/Gestapelt-Sichtbarkeit).
        get singleBucket() { return this.resolutionPreset === 'full'; },
        // "Gestapelt" (Optionen-Menü) nur ab zwei Balken-Serien UND außerhalb
        // von Auflösung "Voll" sinnvoll/anwählbar — mit nur einer Balken-
        // Serie wäre die Fläche identisch zur normalen Balken-Darstellung,
        // und bei "Voll" hat jede Entität bereits ihre eigene Kategorie
        // (Ranking-Vergleich); eine Kombination aus "alle Entitäten in eine
        // Kategorie stapeln" UND "jede Entität ihre eigene Kategorie" wäre
        // ein Widerspruch, deshalb schließen sich beide aus — dieselbe
        // Konvention wie "Gestapelt" + "Vergleichen".
        get canStack() { return this.series.filter(s => s.chart_type === 'bar').length >= 2; },
        get hasStackMembers() { return Object.keys((this.stackGroups && this.stackGroups.members) || {}).length > 0; },
        // Stapeln wirkt tatsächlich: bei Auflösung „Voll“ nur mit eigenen Stapeln (jeder Stapel eine Kategorie).
        get stackActive() { return this.stacked && this.canStack && (!this.singleBucket || this.hasStackMembers); },
        // "Ausrichtung" (Vertikal/Horizontal, Optionen-Menü) — setHorizontal()
        // weiter unten, statt eines eigenen canGoHorizontal-Getters: die Zeile
        // ist jetzt immer sichtbar, "Horizontal" schaltet den dafür nötigen
        // Ranking-Vergleich (Auflösung "Voll") selbst mit ein.
        // Nur wenn ALLE geladenen Serien Schalter oder Zustände sind, macht ein
        // gemeinsamer Zeitstrahl (eine Zeile je Entität) Sinn — siehe
        // timeline-Kommentar oben.
        get allSwitch() { return this.series.length > 0 && this.series.every(s => ['switch', 'state'].includes(s.aggregation_type)); },
        // Zustands-Entitäten (ROADMAP 1.29) gibt es nur als Zeitstrahl oder
        // Donut — eine Linie aus Zustandsindizes hätte keine Aussage.
        get hasState() { return this.series.some(s => s.aggregation_type === 'state'); },
        // Vor dem ersten Laden ist noch nicht bekannt, ob Zustände im Chart
        // sind — die Heatmap wird dann trotzdem mit angefragt (der Server
        // liefert Zellen nur für Zustände, sonst nichts).
        get heatmapAvailable() { return StateEntities.SERVER_SHARE_RANGES.includes(this.range); },
        // Ein Donut vergleicht Anteile zwischen Serien: mit nur einer Zahl- oder
        // Schalter-Serie ist er ein voller Ring ohne Aussage. Zustands-Entitäten
        // teilen den Ring nach Zuständen auf (renderStateDonuts()), dort genügt
        // eine. Vor dem ersten Laden gilt er als verfügbar, damit der Knopf nicht
        // kurz gesperrt aufblitzt (wie hasStateOrUnknown).
        // Dauer-Serien (Schalter im Anzeigemodus „Zeit“) formatiert NumberFormat.fmtDuration
        // als „2h 33m“ — Nachkommastellen werden dort nicht gelesen. Gilt für den ganzen
        // Chart nur, wenn jede Serie eine Dauer-Serie ist (wie isDurationSeries() in render()).
        // Min, Max und Ø sagen bei Schalter-Rohwerten (0/1) nichts: im Menü sperren, wenn kein Chart-Eintrag sie braucht.
        metricUnavailable(key) {
          return ['min', 'max', 'average'].includes(key) && this.raw && this.series.length > 0
            && this.series.every(s => s.aggregation_type === 'switch');
        },
        get allDuration() { return this.series.length > 0 && this.series.every(s => this.isDurationSeries(s)); },
        // Bei Schaltern sind die Bucket-Werte (Balken/Linie ohne Rohwerte) Einschaltsekunden,
        // gleich welcher Anzeigemodus gewählt ist — ohne Einheit wären es unlesbare Zahlen
        // (266 = 4 Min. 26 s). Der Anzeigemodus gilt nur für die 0/1-Rohwerte (wie auf der
        // Entitätsseite, entity_detail.js).
        isDurationSeries(s) { return s.aggregation_type === 'switch' && (s.display_mode === 'time' || !this.raw); },
        // Ein einzelner Schalter teilt den Ring in „An“ und „Aus“ (StateEntities.onOffRows()).
        get singleSwitch() { return this.series.length === 1 && this.series[0].aggregation_type === 'switch'; },
        get donutAvailable() { return this.hasStateOrUnknown || this.series.length >= 2 || this.singleSwitch; },
        // Einschaltdauer in Sekunden und das gelaufene Fenster, aus dem der Donut „An“/„Aus“ bildet.
        singleSwitchRows() {
          const s = this.series[0];
          return StateEntities.onOffRows(s.points.map(p => p.value).filter(Number.isFinite).reduce((sum, v) => sum + v, 0), this.windowStart, this.windowEnd);
        },
        get hasStateOrUnknown() { return this.hasState || !this.series.length; },
        // Balken-Ansicht der Zustände gewünscht — solange noch keine Serien
        // geladen sind, gilt der gespeicherte Wunsch (load() prüft ihn danach).
        get wantsStateBars() { return this.stateMode !== 'timeline' && (this.hasState || !this.series.length); },
        // Zustände stehen nie neben anderen Serien (load() wirft sie sonst
        // heraus): die Legende trägt dann immer Dauer und Anteil, wie auf der
        // Entitätsseite — der Schalter "Statistik in Legende" entfällt,
        // statsShown ersetzt chartStats in der Legende.
        get statsShown() { return this.chartStats || this.hasState; },
        get resolutionOptions() {
          const labels = RESOLUTION_LABELS[this.range] || RESOLUTION_LABELS.day;
          const options = [
            {value: 'auto', label: t('Automatisch')},
            {value: 'medium', label: labels.medium},
            {value: 'coarse', label: labels.coarse},
          ];
          // Optionale dritte, noch gröbere Stufe je Zeitraum (aktuell nur
          // "Tag" bei Zeitraum "Tag", siehe RESOLUTION_SECONDS/-LABELS oben)
          // — nur angeboten, wenn für den aktuellen Zeitraum definiert.
          if (labels.full) options.push({value: 'full', label: labels.full});
          return options;
        },
        // Ermittelt, welche Auflösung "Automatisch" gerade tatsächlich bedeutet
        // (siehe detectResolutionSeconds oben) — aus der ersten Serie mit genug
        // Rohpunkten, da die Server-Auflösung je nach Aggregationstyp zwischen
        // Entitäten derselben Serie ohnehin variieren kann. Von load() nach
        // jedem Neuladen in this.autoResolutionLabel geschrieben (siehe
        // Kommentar dort zum Grund, warum kein Getter).
        computeAutoResolutionLabel() {
          for (const s of this.series) {
            const seconds = detectResolutionSeconds(s.points);
            if (seconds != null) return fmtDurationLabel(seconds);
          }
          return '';
        },
        // Nachkommastellen-Override (Optionen-Menü, "Nachkommastellen") — bei
        // "Auto" behält jede Serie ihre eigene entities.decimals-Einstellung
        // (s.decimals, vom Server je Entität geliefert), sonst gilt dieser
        // Wert für ALLE Serien einheitlich statt individuell.
        effectiveDecimals(s) {
          return this.decimals === 'auto' ? s.decimals : parseInt(this.decimals, 10);
        },
        // Gemeinsame Kennzahlen-Berechnung für seriesStats — als eigene
        // Funktion statt inline, damit dieselbe Rechnung sowohl auf die
        // Hauptperiode (s.points) als auch auf die Vergleichsperiode
        // (s.compare_points) angewendet werden kann, siehe seriesStats.compare
        // unten. windowEnd ist Parameter statt fest this.windowEnd, weil die
        // Vergleichsperiode ihr eigenes Fensterende hat (s.compare_window_end)
        // — relevant für switchOnDuration() im Rohwerte-Modus.
        seriesStatsFor(s, points, windowEnd) {
          const values = points.map(p => p.value).filter(Number.isFinite);
          // Abschnitte ohne eigene Meldung (held) zählen nicht für Min/Max, außer es gibt keine anderen (legend-render.js).
          const reported = points.filter(p => !p.held);
          const measured = reported.length ? reported : points;
          const minima = measured.map(p => Number.isFinite(p.min) ? p.min : p.value).filter(Number.isFinite);
          const maxima = measured.map(p => Number.isFinite(p.max) ? p.max : p.value).filter(Number.isFinite);
          const isDuration = this.isDurationSeries(s);
          const formatted = value => {
            if (isDuration) return NumberFormat.fmtDuration(value);
            // Einschaltungen (Zähler-Serie eines Schalters): Einheit nach der Pluralregel der Sprache.
            const unit = s.source_type === 'switch' ? t.n('Einschaltung', 'Einschaltungen', value) : s.unit;
            return `${fmtNum(value, this.effectiveDecimals(s))}${unit ? ' ' + unit : ''}`;
          };
          // Summe bei Zählern sinnvoll — Bucket-Werte sind dort bereits
          // Deltas je Zeitfenster (siehe query.py), deren Summe den
          // Gesamtverbrauch im Zeitraum ergibt — UND bei Schaltern, deren
          // Bucket-Werte bereits Einschaltsekunden sind (z. B. Summe =
          // gesamte Anwesenheitsdauer im Zeitraum). Bei Zählern nicht im
          // Rohwerte-Modus (Einzelmesswerte statt Deltas); bei Schaltern
          // dagegen AUCH im Rohwerte-/Zeitstrahl-Modus möglich — dort kommt
          // die Summe nicht aus den (nur 0/1-wertigen) Punktwerten, sondern
          // aus switchOnDuration() oben.
          const isSwitch = s.aggregation_type === 'switch';
          const hasSum = (s.aggregation_type === 'counter' && !this.raw) || isSwitch;
          const sumValue = this.raw && isSwitch ? switchOnDuration(points, windowEnd) : values.reduce((sum, v) => sum + v, 0);
          // Summe bei Schaltern ist immer eine Dauer in Sekunden — anders
          // als "last"/"min"/"max"/"average" (die bei Rohwert-Anzeigemodus
          // echte 0/1-Zustände sind) unabhängig vom Anzeigemodus
          // (display_mode) immer als h/m/s formatiert statt über
          // fmtNum()s generische 4-signifikante-Stellen-Rundung, die bei
          // größeren Sekundenwerten sichtbar ungenau wird.
          const sumFormatted = isSwitch ? NumberFormat.fmtDuration(sumValue) : formatted(sumValue);
          // Schalter-Rohwerte (Zeitstrahl, Rohwerte-Linie) sind 0/1: Min und Max wären immer 0 und 1, Ø ein
          // Anteil ohne Einheit — keine Aussage, deshalb null ("nicht angeboten", wie bei der Summe).
          const noSpread = isSwitch && this.raw;
          return {
            // Rohwerte und Formatierer für die Summe über einen Stapel (legendEntries).
            lastRaw: values.length ? values[values.length - 1] : null,
            sumRaw: hasSum && values.length ? sumValue : null,
            fmtValue: formatted,
            fmtSum: isSwitch ? NumberFormat.fmtDuration : formatted,
            last: values.length ? formatted(values[values.length - 1]) : '—',
            min: noSpread ? null : (minima.length ? formatted(Math.min(...minima)) : '—'),
            max: noSpread ? null : (maxima.length ? formatted(Math.max(...maxima)) : '—'),
            average: noSpread ? null : (values.length ? formatted(values.reduce((sum, v) => sum + v, 0) / values.length) : '—'),
            sum: hasSum ? (values.length ? sumFormatted : '—') : null,
          };
        },
        // Legende nach Stapeln gruppiert (Parität zu groupByStack() in legend-render.js): die Mitglieder eines
        // Stapels stehen an der Stelle des ersten beisammen, Aktuell und Σ des Stapels sind die Summen der Mitglieder.
        get legendEntries() {
          const entries = [];
          const byKey = new Map();
          this.seriesStats.filter(stat => this.inLegend(stat.entityId)).forEach(stat => {
            if (!stat.stack || !stat.stackKey || stat.isState) { entries.push({group: false, key: stat.entityId, areaId: stat.areaId, members: [stat]}); return; }
            let entry = byKey.get(stat.stackKey);
            if (!entry) { entry = {group: true, key: 'stack:' + stat.stackKey, areaId: stat.areaId, name: stat.stack, members: []}; byKey.set(stat.stackKey, entry); entries.push(entry); }
            entry.members.push(stat);
          });
          entries.forEach(entry => {
            if (!entry.group) return;
            const first = entry.members[0];
            const total = key => (entry.members.every(m => Number.isFinite(m[key])) ? entry.members.reduce((sum, m) => sum + m[key], 0) : null);
            const last = total('lastRaw');
            const sum = total('sumRaw');
            entry.last = last === null ? null : first.fmtValue(last);
            entry.sum = sum === null ? null : first.fmtSum(sum);
          });
          return entries;
        },
        // Bereiche, nach denen sich die Legende gliedert; leer, wo das Chart ungeteilt gezeichnet wird.
        legendAreas() { return this.donut || this.timeline || this.hasState ? [] : this.drawnAreas(); },
        // legendEntries mit einer Kopfzeile je Bereich, ohne die Einträge eingeklappter Bereiche. „Nur diese Serie“
        // (soloLegendItem) rechnet weiter mit allen Einträgen.
        get legendRows() { return ChartAreas.legendRows(this.legendAreas(), this.legendEntries, this.legendClosedAreas); },
        toggleLegendArea(areaId) {
          this.legendClosedAreas = this.legendClosedAreas.includes(areaId)
            ? this.legendClosedAreas.filter(id => id !== areaId) : [...this.legendClosedAreas, areaId];
        },
        legendCountText(count) { return t.n('{count} Serie', '{count} Serien', count); },
        // Tabellen-Legende bei Zuständen: eine Zeile je Entität und Zustand.
        get stateTableRows() {
          return this.seriesStats.filter(st => st.isState).flatMap(st => st.stateRows.map(row => ({
            key: `${st.entityId}:${row.idx}`,
            name: st.name,
            label: row.label,
            raw: row.raw,
            swatch: row.swatch,
            duration: NumberFormat.fmtDuration(row.seconds),
            share: StateEntities.fmtShare(row.share),
            entries: row.entries.toLocaleString(window.ZA_NUMBER_FORMAT),
          })));
        },
        // Dauer und Anteil je Zustand einer Zustands-Serie im Zeitraum — für die
        // Legende je Zeile und den Donut. Rohwechsel (Zeitstrahl, bis zur
        // Woche) und Server-Anteile (ab dem Monat) ergeben dieselbe Form.
        stateRowsFor(s) {
          // Ohne Rohwechsel (Rohabfrage über der Grenze) aus den Spalten vom Server.
          const buckets = s.chart_type === 'shares'
            ? StateEntities.bucketsFromShares(s.points)
            : (!s.points.length && s.columns
              ? StateEntities.bucketsFromShares(s.columns.map(([ts, states]) => ({ts, states})))
              : StateEntities.bucketsFromSegments(StateEntities.segments(s.points, this.windowEnd), () => 0, () => Infinity));
          return StateEntities.totals(buckets, s.states).map(row => ({
            ...row,
            label: StateEntities.label(s.states, row.idx),
            raw: StateEntities.raw(s.states, row.idx),
            swatch: StateEntities.swatchStyle(row.idx),
            text: `${NumberFormat.fmtDuration(row.seconds)} · ${StateEntities.fmtShare(row.share)}`,
          }));
        },
        // Summe der Vergleichsperiode „bis zum gleichen Tag“ (bzw. zur gleichen Uhrzeit), solange
        // die aktuelle Periode läuft. Nur wenn sie sich von der Gesamtsumme daneben unterscheidet —
        // beim Vorjahr ist das Fenster ohnehin schon gekappt, und zwei gleiche Zahlen wären Lärm.
        compareCutFor(s) {
          if (!s.compare_cut_points) return null;
          const full = this.seriesStatsFor(s, s.compare_points, s.compare_window_end).sum;
          const cut = this.seriesStatsFor(s, s.compare_cut_points, s.compare_cut_end).sum;
          if (cut === null || cut === full) return null;
          const end = new Date(s.compare_cut_end * 1000);
          const where = ['hour', 'day'].includes(this.range) ? fmtTime(end) : fmtDayMonth(end);
          return {label: t('bis {cut}', {cut: where}), sum: cut};
        },
        get seriesStats() {
          const areas = this.legendAreas();
          return this.series.flatMap((s, i) => {
            const areaId = (areas.find(area => area.members.includes(this.areaOwner(s))) || {id: ''}).id;
            const stack = this.stackLabelFor(s.entity_id);
            // Vergleichs-Nebenserie (Vorjahr/Vorperiode, siehe render()) taucht
            // sonst in keiner Legende auf — dieselbe Rechnung wie die Hauptserie,
            // nur auf s.compare_points angewendet, damit Chip- und Tabellen-
            // Legende sie als gedämpfte Unterzeile je Entität zeigen können.
            const compare = (this.compare && s.compare_points && s.compare_points.length)
              ? {
                  seriesLabel: this.compareMode === 'year' ? t('Vorjahr') : t('Vorperiode'),
                  period: formatPeriodLabel(this.range, this.continuous, s.compare_window_start, s.compare_window_end, false),
                  ...this.seriesStatsFor(s, s.compare_points, s.compare_window_end),
                  cut: this.compareCutFor(s),
                }
              : null;
            const main = {
              entityId: s.entity_id,
              name: this.entityNames[s.entity_id] || s.friendly_name,
              isState: s.aggregation_type === 'state',
              stateRows: s.aggregation_type === 'state' ? this.stateRowsFor(s) : [],
              // „Kurve einfärben“ (Schwellen, ROADMAP 1.80): Verlauf der Schwellenfarben statt der Serienfarbe.
              color: ChartTileRender.thresholdLegendColor({thresholds: this.thresholds, timeline: this.timeline, stacked: this.stacked}, s)
                || this.colorFor(s.entity_id),
              areaId,
              stack,
              // Mit der Bereichs-ID: Derselbe Stapel in zwei Bereichen sind zwei Gruppen.
              stackKey: stack ? `${areaId}|${this.stackGroups.members[s.entity_id]}|${this.isDurationSeries(s) ? ' duration' : s.unit}` : '',
              ...this.seriesStatsFor(s, s.points, this.windowEnd),
              // Min/Max/Ø über Zustandsindizes sind keine Aussage.
              ...(s.aggregation_type === 'state' ? {last: '—', min: '—', max: '—', average: '—', sum: null} : {}),
              compare,
            };
            // Schalter mit "Anzahl, Dauer in der Legende": eine Zeile darunter mit Ø und Σ der Dauer, ohne eigene Serie im Chart.
            if (!s.duration_points) return [main];
            const durationSeries = {aggregation_type: 'switch', display_mode: 'time', unit: '', decimals: null};
            return [main, {
              ...this.seriesStatsFor(durationSeries, s.duration_points, this.windowEnd),
              entityId: `${s.entity_id}#duration`, name: `${main.name} · ${t('Dauer')}`, color: main.color,
              isState: false, stateRows: [], areaId, stack: '', stackKey: '', compare: null, extra: true,
            }];
          });
        },
        // Eigene, nicht umschaltbare Legende für den Balken-Renderpfad bei
        // "Vorjahr" + range='year' + gewählter Soll-Entität (chart_editor.html,
        // eigener Block neben der normalen .chart-legend) — anders als
        // seriesStats oben (ein Eintrag je Entität) liefert dieser Getter für
        // jede "echte" Entität ZWEI (aktuelles Jahr + Vorjahr), weil
        // renderYearsCompare() daraus echte, unabhängig benannte Serien
        // macht statt einer gedämpften Vergleichs-Nebenserie. Die Jahreszahl
        // selbst kommt nicht vom Server (anders als beim früheren, inzwischen
        // wieder entfernten "Jahre"-Modus mit frei wählbaren Kalenderjahren)
        // — bei "Vorjahr" ist es immer "das Kalenderjahr von windowStart" und
        // exakt ein Jahr davor. toggleLegendItem() (Serien-Ausblenden) ist
        // hier bewusst nicht angebunden — "welches Jahr einer Entität"
        // bräuchte eine eigene Ausblend-ID-Konvention, für den ersten Wurf
        // dieser Funktion nicht eingebaut (siehe CHANGELOG_INTERNAL.md).
        get yearsSeriesStats() {
          const out = [];
          const currentYear = serverYear(this.windowStart ? new Date(this.windowStart * 1000) : new Date());
          const previousYear = currentYear - 1;
          this.series.forEach(s => {
            if (!s.compare_points) return;
            const color = this.colorFor(s.entity_id);
            const name = this.entityNames[s.entity_id] || s.friendly_name;
            // Die Soll-Entität bekommt EINEN Eintrag ohne Jahreszahl (siehe
            // renderYearsCompare(): sie ist eine einzelne Ziel-Linie, kein
            // Jahresvergleich mit sich selbst) — das aktuelle Jahr, dasselbe,
            // das dort auch gezeichnet wird.
            if (s.entity_id === this.compareSollEntityId) {
              out.push({key: s.entity_id, color, name, ...this.seriesStatsFor(s, s.points, this.windowEnd)});
              return;
            }
            out.push({
              key: `${s.entity_id}-${previousYear}`,
              color,
              name: `${name} (${previousYear})`,
              // Bis zum selben Tag wie das laufende Jahr (compare_cut_points, nur Zähler/Schalter), nicht das ganze Vorjahr.
              ...(s.compare_cut_points
                ? this.seriesStatsFor(s, s.compare_cut_points, s.compare_cut_end)
                : this.seriesStatsFor(s, s.compare_points, s.compare_window_end)),
            });
            out.push({
              key: `${s.entity_id}-${currentYear}`,
              color,
              name: `${name} (${currentYear})`,
              ...this.seriesStatsFor(s, s.points, this.windowEnd),
            });
          });
          return out;
        },
        get periodLabel() {
          return formatPeriodLabel(this.range, this.continuous, this.windowStart, this.windowEnd, this.isCurrent);
        },
        // Gemeinsamer Dateiname für CSV- und Bild-Export (exportCsv()/
        // toolbox.feature.saveAsImage in render()/renderTimelineMulti()/
        // renderDonut()) — Chart-Name + aufgelöster Zeitraum, siehe
        // formatPeriodForFilename()/sanitizeFilename().
        get exportFilename() {
          const namePart = sanitizeFilename(this.name || 'chart') || 'chart';
          const periodPart = sanitizeFilename(
            formatPeriodForFilename(this.range, this.continuous, this.windowStart, this.windowEnd, this.isCurrent)
          );
          return periodPart ? `${namePart}_${periodPart}` : namePart;
        },
        get comparePreviousLabel() { return previousPeriodLabel(this.range); },
        get compareYearLabel() { return previousYearPeriodLabel(this.range); },
        // Blendet die zweite Menüzeile aus, wo sie nichts Eigenes aussagt
        // (siehe COMPARE_YEAR_RANGES).
        get compareYearAvailable() { return compareYearAvailable(this.range); },
        // Zeigt im Button selbst, WELCHER Vergleich aktiv ist (statt nur
        // "Vergleichen" + separatem Auswahl-Segment daneben) — passt sich wie
        // die beiden Label-Getter oben automatisch an den Zeitraum an.
        get compareButtonLabel() {
          if (!this.compare) return t('Vergleichen');
          if (this.compareMode === 'longterm') return t('Langzeit');
          return this.compareMode === 'year' ? this.compareYearLabel : this.comparePreviousLabel;
        },
        // EIN Ort für "zeichnet render() gerade über renderYearsCompare()"
        // (siehe dort) statt derselben Bedingung an mehreren Stellen in
        // chart_editor.html — sonst driftet eine Kopie irgendwann auseinander
        // (z. B. eine vergessene compareCumsum-Prüfung). Soll ODER Laufsumme
        // reicht schon aus: beide brauchen die Kalendermonats-Buckets aus
        // renderYearsCompare() (monthlyBuckets()/cumulate()), die gewohnte
        // Schattenlinie kennt keine Monats-Buckets. Laufsumme allein zeichnet
        // dann Balkenpaare ohne Ziel-Linie, aber MIT der kumulierten Achse.
        get yearsCompareActive() {
          return this.compare && this.compareMode === 'previous' && this.range === 'year'
            && (this.compareCumsum || !!this.compareSollEntityId);
        },
        // Wann der Menüeintrag "Langzeit" erscheint: Zeitraum "Jahr",
        // kalendarisch, genau eine Entität (eine Soll-Entität zählt nicht mit,
        // setLongterm() entfernt sie). Dieselben Bedingungen prüft
        // api_query_multi() auf dem Server.
        get longtermAvailable() {
          return this.range === 'year' && !this.continuous && this.orderableEntityIds.length === 1;
        },
        // "Langzeit" gewählt und möglich — dann fragt load() die Vorjahre mit ab.
        get multiYearRequested() {
          return this.compare && this.compareMode === 'longterm' && this.longtermAvailable;
        },
        // ... und die Antwort ist da: render() zeichnet über renderMultiYear().
        get multiYearActive() {
          return this.multiYearRequested && this.series.length === 1 && Array.isArray(this.series[0].years);
        },
        // Gemeinsame Rechengrundlage für Chart, Legende und Tabelle des
        // Mehrjahresvergleichs: je Jahr zwölf Kalendermonatswerte (dieselben
        // monthlyBuckets() wie renderYearsCompare()), der Jahreswert, und der
        // Ø je Monat über die Vorjahre — das angezeigte Jahr zählt nicht mit,
        // sonst mittelte es sich selbst. Läuft das Jahr noch, kommen die
        // Vergleichswerte "bis zum gleichen Tag" aus den cut_points jedes
        // Vorjahres (siehe query_previous_years()) statt aus ganzen Monaten.
        get multiYear() {
          if (!this.multiYearActive) return null;
          const s = this.series[0];
          const agg = s.aggregation_type;
          const mean = values => values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
          const yearValue = monthly => {
            const values = monthly.filter(v => v != null);
            if (!values.length) return null;
            return agg === 'standard' ? mean(values) : values.reduce((a, b) => a + b, 0);
          };
          const monthlyMean = rows => Array.from({length: 12}, (_, m) => mean(rows.map(r => r[m]).filter(v => v != null)));
          const currentYear = serverYear(this.windowStart ? new Date(this.windowStart * 1000) : new Date());
          const running = this.isCurrent && this.windowEnd != null;
          const cutMonth = running ? window.ServerTime.parts(this.windowEnd - 1).month - 1 : null;
          const cutLabel = running ? fmtDayMonth(new Date(this.windowEnd * 1000)) : null;
          const current = {year: currentYear, points: s.points, monthly: monthlyBuckets(s.points, agg), isCurrent: true};
          const previous = s.years.map(y => ({
            year: y.year,
            points: y.points,
            monthly: monthlyBuckets(y.points, agg),
            cutMonthly: y.cut_points ? monthlyBuckets(y.cut_points, agg) : null,
            isCurrent: false,
          }));
          previous.forEach(y => { y.value = yearValue(y.monthly); });
          current.value = yearValue(current.monthly);
          const average = previous.length ? monthlyMean(previous.map(y => y.monthly)) : null;
          const cutAverage = running && previous.length ? monthlyMean(previous.filter(y => y.cutMonthly).map(y => y.cutMonthly)) : null;
          return {
            entity: s,
            agg,
            isDuration: agg === 'switch',
            years: [current, ...previous],
            previous,
            average,
            averageValue: average ? yearValue(average) : null,
            averageFrom: previous.length ? previous[previous.length - 1].year : null,
            averageTo: previous.length ? previous[0].year : null,
            cutMonth,
            cutLabel,
            // Vergleichsbasis des angezeigten Jahres: je Monat der Ø, im
            // angeschnittenen laufenden Monat der Ø "bis zum gleichen Tag".
            currentReference: average
              ? average.map((v, m) => (m === cutMonth && cutAverage ? cutAverage[m] : v))
              : null,
            // Je Monat gemittelt und dann aufaddiert (bzw. gemittelt), nicht
            // je Jahr: ein angeschnittenes erstes Archivjahr (Daten erst ab
            // Dezember) hätte "bis heute" sonst als 0 mitgezählt und den Ø
            // nach unten gezogen — gemessen mit einer PV-Anlage ab 21.12.2013.
            currentAverageToDate: running ? (cutAverage ? yearValue(cutAverage) : null) : (average ? yearValue(average) : null),
          };
        },
        // Abweichung zum Ø als Text: Zähler/Schalter in Prozent, Messwerte als
        // Differenz in ihrer Einheit — 2 °C über dem Ø sind keine "+18 %".
        multiYearDelta(value, reference) {
          const my = this.multiYear;
          if (!my || value == null || reference == null) return '';
          if (my.agg === 'standard') {
            const diff = value - reference;
            const unit = my.entity.unit ? ` ${my.entity.unit}` : '';
            return `${diff >= 0 ? '+' : '−'}${fmtNum(Math.abs(diff), this.effectiveDecimals(my.entity))}${unit}`;
          }
          if (!reference) return '';
          const pct = (value / reference - 1) * 100;
          return `${pct >= 0 ? '+' : '−'}${fmtNum(Math.abs(pct), 0)} %`;
        },
        multiYearFormat(value) {
          const my = this.multiYear;
          if (!my || value == null) return '—';
          return my.isDuration ? NumberFormat.fmtDuration(value) : fmtNum(value, this.effectiveDecimals(my.entity));
        },
        // Ältere Jahre blasser, das angezeigte Jahr in voller Farbe — eine
        // Farbe je Entität wie überall im Editor, nach Alter abgestuft, damit
        // auch "Alle" mit vielen Linien lesbar bleibt.
        multiYearColor(index, total) {
          const color = this.colorFor(this.series[0].entity_id);
          if (index === 0) return color;
          const steps = Math.max(total - 1, 1);
          return withOpacity(color, total === 2 ? 0.55 : 0.75 - 0.5 * (index - 1) / Math.max(steps - 1, 1));
        },
        // Legende (Chips wie Tabelle, je nach "Legenden-Stil"): ein Eintrag je
        // Jahr, neuestes zuerst, plus der Ø — dieselben Kennzahlen wie jede
        // andere Legende über seriesStatsFor().
        get multiYearSeriesStats() {
          const my = this.multiYear;
          if (!my) return [];
          const s = my.entity;
          const out = my.years.map((y, i) => {
            const entry = {
              key: `${s.entity_id}-${y.year}`,
              color: this.multiYearColor(i, my.years.length),
              name: String(y.year),
              ...this.seriesStatsFor(s, y.points, null),
              delta: null,
            };
            if (y.isCurrent && my.currentAverageToDate != null) {
              const delta = this.multiYearDelta(y.value, my.currentAverageToDate);
              if (delta) {
                entry.delta = my.cutLabel
                  ? t('bis {cut}: {delta} zum Ø', {cut: my.cutLabel, delta})
                  : t('{delta} zum Ø', {delta});
              }
            }
            return entry;
          });
          if (my.average && this.multiYearAverage) {
            out.push({
              key: `${s.entity_id}-average`,
              color: getComputedStyle(document.body).getPropertyValue('--ink-muted').trim(),
              name: t('Ø {from}–{to}', {from: my.averageFrom, to: my.averageTo}),
              ...this.seriesStatsFor(s, my.average.filter(v => v != null).map(v => ({value: v})), null),
              delta: null,
              isAverage: true,
            });
          }
          return out;
        },
        // Tabelle Jahr × Monat unter dem Chart. Zellen dezent nach Abweichung
        // vom Monats-Ø eingefärbt — zwei neutrale Akzentfarben statt grün/rot,
        // weil "mehr" je nach Entität gut (PV-Ertrag) oder schlecht
        // (Stromverbrauch) ist.
        get multiYearTable() {
          const my = this.multiYear;
          if (!my) return null;
          const showDelta = this.multiYearTableMode === 'delta';
          const shade = (value, reference) => {
            if (value == null || reference == null) return '';
            const ratio = my.agg === 'standard'
              ? (value - reference) / Math.max(Math.abs(reference), 5)
              : (reference ? value / reference - 1 : 0);
            const pct = Math.round(Math.min(Math.abs(ratio) / 0.25, 1) * 30);
            if (!pct) return '';
            return `background:color-mix(in srgb, var(${ratio >= 0 ? '--accent-bar' : '--accent-line'}) ${pct}%, transparent);`;
          };
          const rows = my.years.map(y => {
            const reference = y.isCurrent ? my.currentReference : my.average;
            const cells = y.monthly.map((value, m) => {
              const ref = reference ? reference[m] : null;
              const partial = y.isCurrent && m === my.cutMonth;
              if (value == null) return {text: '–', style: '', cls: 'empty', title: ''};
              return {
                text: (showDelta ? (this.multiYearDelta(value, ref) || '–') : this.multiYearFormat(value)) + (partial ? '*' : ''),
                style: shade(value, ref),
                cls: partial ? 'partial' : '',
                title: ref != null ? t('Ø {value}', {value: this.multiYearFormat(ref)}) : '',
              };
            });
            const totalReference = y.isCurrent ? my.currentAverageToDate : my.averageValue;
            return {
              year: y.year,
              isCurrent: y.isCurrent,
              cells,
              total: this.multiYearFormat(y.value) + (y.isCurrent && my.cutMonth != null ? '*' : ''),
              delta: my.average ? this.multiYearDelta(y.value, totalReference) : '',
            };
          });
          return {
            rows,
            average: my.average ? {
              label: t('Ø {from}–{to}', {from: my.averageFrom, to: my.averageTo}),
              cells: my.average.map(v => this.multiYearFormat(v)),
              total: this.multiYearFormat(my.averageValue),
            } : null,
            totalLabel: my.agg === 'standard' ? t('Ø Jahr') : t('Summe'),
            cutNote: my.cutMonth != null
              ? t('* {year} bis {cut}; „Δ zum Ø“ vergleicht mit dem Ø bis zum gleichen Tag.', {year: my.years[0].year, cut: my.cutLabel})
              : '',
          };
        },

        toggleEntity(entityId, checked) {
          const idx = this.selectedEntityIds.indexOf(entityId);
          if (checked && idx === -1 && this.selectedEntityIds.length >= MAX_ENTITIES) {
            appAlert(t('Maximal {max} Entitäten pro Chart.', {max: MAX_ENTITIES}));
            return;
          }
          if (checked) { if (idx === -1) this.selectedEntityIds.push(entityId); }
          else if (idx !== -1) this.selectedEntityIds.splice(idx, 1);
          // Eine abgewählte Entität bleibt sonst als tote Referenz im
          // Soll-Feld stehen — ohne Daten zu render, aber weiter mit Namen
          // im Knopf sichtbar.
          if (!checked && entityId === this.compareSollEntityId) {
            this.compareSollEntityId = '';
            this.sollAutoAdded = false;
          }
          this.load();
        },
        // Callback des Soll-Entität-Felds (entityPicker() in chart_editor.html)
        // — sowohl für eine neue Wahl als auch fürs Leeren (id === '', Klick
        // auf die ✕). Anders als schlichtes toggleEntity(id, true) beim Wählen
        // + Stehenlassen beim Leeren: eine per Soll NEU hinzugefügte Entität
        // (sollAutoAdded) wird beim Leeren wieder ENTFERNT statt als
        // gewöhnliche Balkenpaar-Serie (inkl. eigener Kumuliert-Achse) im
        // Chart hängen zu bleiben — gemessen mit Außentemperatur als Soll:
        // nach dem Leeren tauchte sie plötzlich als eigenes Balkenpaar samt
        // "°C"/"°C kumuliert"-Achsen auf, obwohl sie nur als Ziel-Linie
        // gedacht war. War die Entität dagegen schon VOR der Soll-Wahl reguär
        // ausgewählt, bleibt sie beim Leeren unangetastet — sie gehört dann
        // nicht dem Soll-Feld, sondern der normalen Auswahl.
        setSollEntity(id) {
          if (id) {
            this.compareSollEntityId = id;
            if (!this.selectedEntityIds.includes(id)) {
              this.sollAutoAdded = true;
              this.toggleEntity(id, true);
            } else {
              this.sollAutoAdded = false;
              this.render();
            }
            return;
          }
          const previous = this.compareSollEntityId;
          const autoAdded = this.sollAutoAdded;
          this.compareSollEntityId = '';
          this.sollAutoAdded = false;
          if (autoAdded && previous) this.toggleEntity(previous, false);
          else this.render();
        },
        setCompareYears(value) {
          this.compareYears = value;
          this.load();
        },
        // Menüeintrag "Langzeit". Laufsumme und Soll-Linie gehören zu "Vorjahr"
        // und werden zurückgesetzt statt unsichtbar weiterzuwirken. Eine nur
        // fürs Soll-Feld hinzugefügte Entität fliegt dabei wieder raus, wie
        // beim Leeren des Felds (setSollEntity('')), aber ohne dessen eigenes
        // load()/render() — setCompareMode() lädt ohnehin genau einmal.
        setLongterm() {
          if (this.areaLocks('longterm')) return;
          this.compareCumsum = false;
          if (this.compareSollEntityId) {
            const previous = this.compareSollEntityId;
            if (this.sollAutoAdded) {
              const idx = this.selectedEntityIds.indexOf(previous);
              if (idx !== -1) this.selectedEntityIds.splice(idx, 1);
            }
            this.compareSollEntityId = '';
            this.sollAutoAdded = false;
          }
          this.setCompareMode('longterm');
        },
        // Für "Angezeigte Namen & Reihenfolge" (Template): die Soll-Entität
        // ist dort keine Zeile zum Umbenennen/Verschieben/Ausblenden — sie
        // hat keine eigene Legendenzeile/Reihenfolge, nur die eine gepunktete
        // Ziel-Linie (siehe renderYearsCompare()), da gibt es nichts zu
        // sortieren. Bleibt trotzdem ganz normal Teil von selectedEntityIds
        // (Abfrage/Farbzuordnung, siehe compareSollEntityId-Kommentar).
        get orderableEntityIds() {
          return this.compareSollEntityId
            ? this.selectedEntityIds.filter(id => id !== this.compareSollEntityId)
            : this.selectedEntityIds;
        },
        // Verschiebt eine Entität in der Anzeige-/Abfragereihenfolge (bestimmt
        // Legenden-, Statistik- und Farbreihenfolge sowie die gespeicherte
        // Reihenfolge) um eine Position nach oben (-1) oder unten (+1) —
        // innerhalb von orderableEntityIds (s. o.) ermittelt, NICHT per
        // rohem Index+Delta in selectedEntityIds wie früher: sonst würde ein
        // "Runter" ausgerechnet an der (unsichtbaren) Soll-Entität vorbei-
        // bzw. mit ihr vertauschen, sobald sie irgendwo dazwischen im rohen
        // Array steht, statt mit der visuell nächsten Zeile zu tauschen.
        moveEntity(entityId, delta) {
          const order = this.orderableEntityIds;
          const orderIdx = order.indexOf(entityId);
          const targetOrderIdx = orderIdx + delta;
          if (orderIdx === -1 || targetOrderIdx < 0 || targetOrderIdx >= order.length) return;
          const neighborId = order[targetOrderIdx];
          const idxA = this.selectedEntityIds.indexOf(entityId);
          const idxB = this.selectedEntityIds.indexOf(neighborId);
          [this.selectedEntityIds[idxA], this.selectedEntityIds[idxB]] = [this.selectedEntityIds[idxB], this.selectedEntityIds[idxA]];
          this.load();
        },
        get canGoForward() { return this.offset < 0; },
        // Was beim Speichern als fester Zeitraum mitgeht: in der laufenden
        // Periode nichts (das Chart bleibt "immer aktuell"), sonst ein Tag in
        // der angezeigten Periode — deren Mitte, wie PeriodNavigation sie als
        // Anker nimmt. Ein Datum statt des Versatzes, weil "ein Jahr zurück"
        // nächstes Jahr ein anderes Jahr wäre.
        get periodAnchorForSave() {
          if (this.offset === 0 || this.windowStart == null || this.windowEnd == null) return null;
          return msToAnchorDate(PeriodNavigation.anchorForWindow(this.windowStart, this.windowEnd, false));
        },
        goBack() { this._rangeAnchorMs = null; this.offset -= 1; this.load(); },
        goForward() {
          if (this.canGoForward) { this._rangeAnchorMs = null; this.offset += 1; this.load(); }
        },
        goToNow() { this._rangeAnchorMs = null; this.offset = 0; this.load(); },
        setRange(key) {
          // Erneuter Klick auf den aktiven Zeitraum: zurück zur laufenden
          // Periode, dieselbe Geste wie auf der Entitätsseite. Steht die
          // Ansicht schon dort, passiert nichts.
          if (key === this.range) {
            if (this.offset !== 0) this.goToNow();
            return;
          }
          // Den angezeigten Zeitpunkt beim Wechsel des Zeitraums behalten
          // (aus 2025 wird bei "Monat" der Dezember 2025), statt auf die
          // laufende Periode zurückzuspringen — wie in entity_detail.js.
          const anchorMs = this._rangeAnchorMs ?? PeriodNavigation.anchorForWindow(
            this.windowStart, this.windowEnd, this.isCurrent
          );
          this._rangeAnchorMs = anchorMs;
          this.offset = PeriodNavigation.offsetForRange(key, anchorMs);
          this.applyRange(key);
          this.load();
        },
        // Was ein anderer Zeitraum an den übrigen Einstellungen nach sich zieht, ohne zu laden.
        applyRange(key) {
          this.range = key;
          this.stateMode = stateModeFor(key, this.stateChosen ? (this.heatmapWanted ? 'heatmap' : this.stateMode) : null);
          // Anders als auf der Entitätsseite bleibt der Vergleich beim
          // Zeitraumwechsel eingeschaltet — ein stehengebliebener
          // "Vorjahres…"-Modus liefe hier also direkt in die nächste Abfrage.
          if (!compareYearAvailable(key)) this.compareMode = 'previous';
          // Rohwerte gibt es (wie auf der Entität-eigenen Chart-Seite) nur für
          // die kleineren Zeiträume — ohne diesen Reset bliebe raw bei einem
          // Wechsel z. B. zu "Jahr" unsichtbar aktiv (Chip ausgegraut/disabled,
          // aber der Zustand dahinter noch true) und load() würde weiter raw=true
          // an einen Zeitraum senden, für den die Umschaltfläche gar nicht mehr
          // erreichbar ist. Zeitstrahl ist die eine Ausnahme: der erzwingt raw
          // IMMER, unabhängig vom Zeitraum (siehe toggleTimeline()) — sonst
          // würde z. B. "Monat" hier still auf Bucket-Werte zurückfallen, die
          // renderTimelineMulti() fälschlich als durchgehende AN-Intervalle
          // statt als echte Rohübergänge zeichnet.
          if (!this.timeline && !['hour', 'day', 'week'].includes(key)) this.raw = false;
          // "Tag"-Auflösung (RESOLUTION_LABELS.full) gibt es aktuell nur bei
          // Zeitraum "Tag" — ohne diesen Reset bliebe resolutionPreset beim
          // Wechsel z. B. zu "Woche" auf einem Wert stehen, den die dortige
          // Auswahlliste gar nicht mehr anbietet.
          if (this.resolutionPreset === 'full' && !(RESOLUTION_LABELS[key] || {}).full) this.resolutionPreset = 'auto';
          this.groupingNotice = '';
          this.dropYearsCompare();
        },
        toggleContinuous() { this.continuous = !this.continuous; this.load(); },
        // "Tag"-Auflösung (ein Balken je Entität, s. render()/singleBucket)
        // und Periodenvergleich (zeitversetzte Zweitserie) schließen sich
        // aus derselben Begründung wie raw+compare aus (siehe toggleRaw()) —
        // ein Vergleich zweier Einzelwerte auf einer Kategorie-Achse ergäbe
        // keinen sinnvoll darstellbaren zweiten Zeitpunkt. Vergleich hat
        // Vorrang (siehe setCompareMode()): die "Voll"-Option im Auflösung-
        // Dropdown und der "Horizontal"-Knopf (setHorizontal() setzt
        // resolutionPreset ebenfalls auf 'full') sind disabled, solange
        // compare true ist — 'full' ist von dort aus also gar nicht mehr
        // erreichbar, kein this.compare = false hier mehr nötig.
        onResolutionChange() {
          if (this.resolutionPreset === 'full') {
            this.dynamicYAxis = false;
            // continuous ist (anders als compare/dynamicYAxis) ein
            // Server-Query-Parameter (verschiebt windowStart/windowEnd) —
            // ein bloßes render() würde den Chart weiter mit dem zuvor
            // geladenen rollierenden Fenster zeigen, deshalb load() statt
            // render(), wenn sich der Wert dadurch tatsächlich ändert.
            if (this.continuous) { this.continuous = false; this.load(); return; }
          }
          this.render();
        },
        // "Ausrichtung" (Vertikal/Horizontal, Optionen-Menü) — kehrt die
        // frühere Abhängigkeit um: nicht mehr "Auflösung: Voll" schaltet
        // diese Zeile erst frei, sondern "Horizontal" schaltet selbst in den
        // dafür nötigen Ranking-Vergleich (Auflösung "Voll", s. singleBucket).
        // Zurück auf "Vertikal" setzt die Auflösung auf "Automatisch" —
        // bewusst nicht auf den vorherigen Wert: der müsste sonst extra
        // gemerkt werden, nur um ihn beim nächsten Wechsel wieder zu
        // verwerfen. onResolutionChange() übernimmt dieselben Folgeschritte
        // wie bei manueller Auswahl im Auflösung-Dropdown (Dynamische Y-Achse
        // abschalten, rollierendes Fenster ggf. neu laden).
        setHorizontal(value) {
          if (value === this.horizontal || (value && this.areaLocks('horizontal'))) return;
          this.horizontal = value;
          this.resolutionPreset = value ? 'full' : 'auto';
          this.onResolutionChange();
        },
        // Vergleich hat Vorrang vor den Optionen, mit denen er sich
        // ausschließt (Rohwerte, Zeitstrahl, Gestapelt, Donut) — umgekehrt zur
        // früheren Richtung, in der AKTIVIEREN einer dieser Optionen den
        // Vergleich stillschweigend abschaltete. Ihre Bedienelemente sind
        // jetzt disabled, solange compare true ist (siehe chart_editor.html);
        // das Zurücksetzen hier ist zusätzliche Absicherung für einen älteren
        // gespeicherten Chart, der noch beide Zustände gleichzeitig trägt.
        setCompareMode(mode) {
          this.compare = true;
          this.compareMode = mode;
          this.dropYearsCompare();
          // Popover bleibt reine Auswahl (Aus/Vorjahr/Jahre) und schließt bei
          // jeder Wahl sofort, wie die übrigen Menüs auch — Jahr A/B stehen
          // als eigene Zeile unter der Toolbar (siehe chart_editor.html),
          // nicht mehr als weitere Popover-Zeilen, und sind dadurch dauerhaft
          // sichtbar statt an ein offengehaltenes Menü gebunden.
          this.compareMenuOpen = false;
          this.raw = false;
          this.timeline = false;
          this.donut = false;
          // Ein Vergleich (Vorjahr, Langzeit, …) bezieht sich immer auf die
          // laufende Periode — wer vorher z. B. auf 2024 geblättert hatte,
          // landet wieder bei "jetzt", statt 2024 mit 2023 zu vergleichen.
          this.offset = 0;
          this._rangeAnchorMs = null;
          this.load();
        },
        // Laufsumme und Soll gehen nicht mit mehreren Bereichen. Ihre Felder sind dann ausgeblendet, eine Wahl von vorher
        // machte das Chart beim Wechsel auf „Jahr“ sonst wieder ungeteilt.
        dropYearsCompare() {
          if (!this.areaLocks('yearsCompare') || this.range !== 'year') return;
          this.compareCumsum = false;
          this.compareSollEntityId = '';
          this.sollAutoAdded = false;
        },
        disableCompare() {
          this.compare = false;
          this.compareMenuOpen = false;
          this.adoptGrouping();
          this.load();
        },
        // Serien-Umschalter der eigenen Legende (siehe render(): ECharts'
        // eigene Legende ist stummgeschaltet, legend.selected wird stattdessen
        // aus legendHiddenIds gebaut) — legendToggleSelect wirkt sofort auf
        // den bestehenden Chart, ohne auf den nächsten render() zu warten;
        // legendHiddenIds hält den Zustand für genau diesen nächsten render()
        // fest (setOption(..., true) baut die Optionen sonst komplett neu auf
        // und würde die Auswahl sofort wieder verwerfen).
        toggleLegendItem(entityId, seriesName, event) {
          if (event && window.LegendSolo.wantsSolo(event)) { this.soloLegendItem(entityId); return; }
          // Die Dauer-Zeile einer Schalter-Serie ("Anzahl, Dauer in der Legende") ist keine Serie im Chart.
          if (entityId.endsWith('#duration')) return;
          const idx = this.legendHiddenIds.indexOf(entityId);
          if (idx === -1) this.legendHiddenIds.push(entityId);
          else this.legendHiddenIds.splice(idx, 1);
          if (!chartInstance) return;
          // Begleitserien (Vorjahr/Vorperiode, gleitender Ø) folgen der Hauptserie —
          // wer eine Serie ausblendet, will deren Vergleichswerte nicht mehr sehen.
          const type = idx === -1 ? 'legendUnSelect' : 'legendSelect';
          [seriesName, ...(legendCompanions[seriesName] || [])].forEach(name => {
            chartInstance.dispatchAction({type, name});
          });
          this.updateAreaBars();
        },
        // Doppelklick: Die zwei Klicks davor heben sich gegenseitig auf. Mit Strg/⌘ hat schon der Klick gehandelt, und
        // in der Heatmap wählt ein Klick auf einen Zustand diesen aus, statt die Serie umzuschalten.
        onLegendDblclick(entityId, event) {
          if (window.LegendSolo.wantsSolo(event) || event.target.closest('.state-legend-values')) return;
          this.soloLegendItem(entityId);
        },
        // Nur diese Serie zeigen, noch einmal: wieder alle (legend-solo.js).
        soloLegendItem(entityId) {
          const stats = this.legendEntries.flatMap(entry => entry.members).filter(stat => !stat.entityId.endsWith('#duration'));
          const listed = stats.map(stat => stat.entityId);
          if (!listed.includes(entityId)) return;
          this.legendHiddenIds = window.LegendSolo.nextHidden([...this.legendHiddenIds], listed, entityId);
          if (!chartInstance) return;
          window.LegendSolo.applyVisibility(chartInstance, stats.flatMap(stat => {
            const visible = !this.legendHiddenIds.includes(stat.entityId);
            return [stat.name, ...(legendCompanions[stat.name] || [])].map(name => ({name, visible}));
          }));
          this.updateAreaBars();
        },
        // Hover auf eine Legendenzeile hebt bei aktivem Donut den zugehörigen
        // Slice hervor — dasselbe highlight/showTip- bzw. downplay/hideTip-
        // Aktionspaar wie #storage-pie (statistik.js) und .edash-share-donut
        // (energiedashboard.js), dort mit derselben Begründung: Tabelle/
        // Legende übernimmt die Funktion einer echten Legende, Hover soll sie
        // spürbar mit dem Ring verbinden. Nur bei Donut aktiv (sonst kein
        // "seriesIndex: 0"-Kreisdiagramm zum Hervorheben) und nur wenn schon
        // gerendert wurde (chartInstance existiert erst nach dem ersten load()).
        highlightDonutSlice(name) {
          if (!this.donut || !chartInstance) return;
          chartInstance.dispatchAction({type: 'highlight', seriesIndex: 0, name});
          chartInstance.dispatchAction({type: 'showTip', seriesIndex: 0, name});
        },
        unhighlightDonutSlice(name) {
          if (!this.donut || !chartInstance) return;
          chartInstance.dispatchAction({type: 'downplay', seriesIndex: 0, name});
          chartInstance.dispatchAction({type: 'hideTip'});
        },
        // Raw-Modus (Rohwerte) und Periodenvergleich schließen sich gegenseitig
        // aus — dieselbe Begründung wie auf der Entität-eigenen Chart-Seite:
        // ein Vergleich zweier Rohwert-Serien ergibt kaum lesbaren Sinn.
        // Vergleich hat dabei Vorrang (siehe setCompareMode()): das Rohwerte-
        // Kontrollelement ist disabled, solange compare true ist, statt dass
        // ein Klick hier den Vergleich stillschweigend abschaltet.
        toggleRaw() {
          this.raw = !this.raw;
          this.load();
        },
        // Gestapelt + Periodenvergleich zusammen wären eine ungeklärte
        // Kombination (die Vorperiode-Nebenserie müsste dann entweder
        // mitgestapelt — acht statt vier Segmente in einem Balken — oder
        // gesondert behandelt werden) und wurde nie entworfen. Vergleich hat
        // Vorrang (siehe setCompareMode()) — das Gestapelt-Kontrollelement
        // ist disabled, solange compare true ist. Reines render() statt
        // load(): Stapelung ändert nur, WIE die bereits geladenen Daten
        // gezeichnet werden, keinen Server-Query-Parameter.
        // ---- Stapel (Auswahlfeld je Zeile in „Ausgewählt“) ----------------------
        isBarId(id) {
          const s = this.series.find(x => x.entity_id === id);
          return !!s && s.chart_type === 'bar';
        },
        // 'implicit' = noch keine Stapel angelegt, alle Balken einer Achse stehen in einem Stapel.
        stackValue(id) {
          const groups = (this.stackGroups && this.stackGroups.groups) || [];
          if (!groups.length) return 'implicit';
          return (this.stackGroups.members || {})[id] || 'none';
        },
        stackGroupList() { return (this.stackGroups && this.stackGroups.groups) || []; },
        // ---- Darstellung je Serie (Felder „Darstellung“ und „Eigene Achse“ in „Ausgewählt“) ----------
        // Nur Zähler und Messwerte lassen die Wahl; Schalter bleiben Balken, Zustände haben ihren Zeitstrahl.
        canChooseKind(id) {
          const s = this.series.find(x => x.entity_id === id);
          // Die Anzahl eines Schalters ist eine Zähler-Serie, bleibt aber Balken (Server: nur Zähler und Messwerte).
          return !!s && !s.source_type && !this.donut && !this.timeline && ['counter', 'standard'].includes(s.aggregation_type);
        },
        // Schalter-Serien (auch als Anzahl) haben die Wahl Dauer / Anzahl / Beides (ROADMAP 1.74). Zeitstrahl und
        // Rohwerte zeigen 0/1 und kennen sie nicht.
        canChooseMetric(id) {
          const s = this.series.find(x => x.entity_id === id);
          return !!s && !this.donut && !this.timeline && !this.raw && (s.aggregation_type === 'switch' || s.source_type === 'switch');
        },
        // Ohne eigene Wahl gilt der Anzeigemodus der Entität (der Server liefert ihn als default_metric mit).
        defaultMetricFor(id) {
          const s = this.series.find(x => x.entity_id === id);
          return (s && s.default_metric) || 'duration';
        },
        metricValue(id) { return (this.seriesStyle[id] && this.seriesStyle[id].metric) || this.defaultMetricFor(id); },
        setSeriesMetric(id, value) {
          const style = {...(this.seriesStyle[id] || {})};
          // Eine Wahl, die dem Standard der Entität entspricht, wird nicht gespeichert: das Chart folgt ihm weiter.
          if (value === this.defaultMetricFor(id)) delete style.metric; else style.metric = value;
          this.writeSeriesStyle(id, style);
          // Die Antwort enthält je nach Wahl andere Serien: neu laden.
          this.load({silent: true});
        },
        // Für die Abfrage: nur ausdrückliche Wahlen („entity:count,entity:both“).
        metricsParam(ids) {
          return ids.filter(id => this.seriesStyle[id] && this.seriesStyle[id].metric)
            .map(id => `${id}:${this.seriesStyle[id].metric}`).join(',');
        },
        // Was „Auto“ aus der Serie macht: Zähler Balken, Messwert Linie.
        autoKindFor(id) {
          const s = this.series.find(x => x.entity_id === id);
          return s && s.aggregation_type === 'counter' ? 'bar' : 'line';
        },
        kindValue(id) { return (this.seriesStyle[id] && this.seriesStyle[id].kind) || 'auto'; },
        isLineId(id) {
          const s = this.series.find(x => x.entity_id === id);
          return !!s && s.chart_type === 'line';
        },
        // „Eigene Achse“ hat nur Sinn, wo die Linie sich sonst eine Achse teilen würde: mit einer anderen Serie
        // gleicher Einheit, bei mehreren Bereichen im selben. Eine Linie mit eigener Einheit (W neben kWh) hat ihre Achse
        // ohnehin für sich.
        canOwnAxis(id) {
          if (!this.canChooseKind(id) || !this.isLineId(id)) return false;
          if (this.ownAxisOn(id)) return true;
          const mine = this.series.find(x => x.entity_id === id);
          const areas = this.drawnAreas();
          const areaOf = s => areas.find(area => area.members.includes(this.areaOwner(s)));
          return this.series.some(o => o.entity_id !== id && o.unit === mine.unit && o.aggregation_type !== 'state' && areaOf(o) === areaOf(mine));
        },
        inLegend(id) { return !(this.seriesStyle[id] && this.seriesStyle[id].legend === false); },
        setInLegend(id, on) {
          const style = {...(this.seriesStyle[id] || {})};
          if (on) delete style.legend; else style.legend = false;
          this.writeSeriesStyle(id, style);
        },
        ownAxisOn(id) { return !!(this.seriesStyle[id] && this.seriesStyle[id].axis === 'own'); },
        setSeriesKind(id, value) {
          const style = {...(this.seriesStyle[id] || {})};
          if (['bar', 'line', 'area'].includes(value)) style.kind = value; else delete style.kind;
          this.writeSeriesStyle(id, style);
          // Die Server-Abfrage liefert je Serie Zeitabschnittswerte (Balken) oder Punkte (Linie): neu laden.
          this.load({silent: true});
        },
        setSeriesAxis(id, own) {
          const style = {...(this.seriesStyle[id] || {})};
          if (own) style.axis = 'own'; else delete style.axis;
          this.writeSeriesStyle(id, style);
          this.render();
        },
        writeSeriesStyle(id, style) {
          const next = {...this.seriesStyle};
          if (Object.keys(style).length) next[id] = style; else delete next[id];
          this.seriesStyle = next;
        },
        // ---- Schwellen je Serie (Knopf „Schwellen“ in „Ausgewählt“, ROADMAP 1.80) --------------------------
        // Nur Zähler und Messwerte im Zeitverlauf; Zustände, Schalter, Kreis und Zeitstrahl haben keine Werteachse dafür.
        canThreshold(id) {
          const s = this.series.find(x => x.entity_id === id);
          return !!s && !this.donut && !this.timeline && ChartTileRender.thresholdsAllowed(s, this.timeline);
        },
        thresholdItems(id) { return (this.thresholds[id] && this.thresholds[id].items) || []; },
        thresholdsOpenFor(id) { return this.thresholdsOpen.includes(id); },
        toggleThresholdsOpen(id) {
          this.thresholdsOpen = this.thresholdsOpenFor(id) ? this.thresholdsOpen.filter(x => x !== id) : [...this.thresholdsOpen, id];
          this.thresholdPickerFor = null;
        },
        thresholdCountText(id) {
          const items = this.thresholdItems(id);
          const off = items.filter(x => x.hidden).length;
          return off ? t('{n} · {off} aus', {n: items.length, off}) : String(items.length);
        },
        thresholdColorCss(color) {
          const m = /^palette:(\d)$/.exec(color || '');
          return `var(--chart-${m ? +m[1] + 1 : 8})`;
        },
        thresholdValueText(value) {
          return value.toLocaleString(NumberFormat.LOCALE, {maximumFractionDigits: 6, useGrouping: false});
        },
        // Schreibt die Schwellen einer Serie zurück: absteigend nach Wert (wie gespeichert), ohne leere Einträge.
        // „Bereich über der höchsten“ folgt immer der Farbe der höchsten Schwelle: Sonst blieb nach einer Farbänderung,
        // einer neuen höheren oder dem Entfernen der höchsten Schwelle die alte Farbe stehen.
        writeThresholds(id, cfg) {
          const next = {...this.thresholds};
          if (cfg && cfg.items && cfg.items.length) {
            const items = [...cfg.items].sort((a, b) => b.value - a.value);
            next[id] = {...cfg, items, ...(cfg.above ? {above: items[0].color} : {})};
          } else {
            delete next[id];
          }
          this.thresholds = next;
          this.render();
        },
        thresholdCopy(id) { return JSON.parse(JSON.stringify(this.thresholds[id] || {items: []})); },
        setThreshold(id, index, patch) {
          const cfg = this.thresholdCopy(id);
          const item = cfg.items[index];
          if (!item) return;
          Object.assign(item, patch);
          if ('label' in patch) item.label = String(patch.label || '').replace(/[{}]/g, '').trim().slice(0, 12);
          ['band', 'hidden'].forEach(k => { if (!item[k]) delete item[k]; });
          if (!item.label) delete item.label;
          if (item.line === 'dashed') delete item.line;
          if ('color' in patch || 'line' in patch) this.thresholdPickerFor = null;
          this.writeThresholds(id, cfg);
        },
        // Wert aus dem Eingabefeld: ungültig oder schon vorhanden bleibt beim alten Wert.
        setThresholdValue(id, index, text, input) {
          const value = NumberFormat.parseStrict(text);
          const items = this.thresholdItems(id);
          if (!Number.isFinite(value) || items.some((x, i) => i !== index && x.value === value)) {
            if (input) input.value = this.thresholdValueText(items[index].value);
            return;
          }
          this.setThreshold(id, index, {value});
        },
        // Neue Schwelle: unter der niedrigsten (Abstand eine Einheit) oder beim Mittelwert der Serie, in einer
        // Palettenfarbe, die weder die Serie noch eine andere Schwelle trägt.
        addThreshold(id) {
          const cfg = this.thresholdCopy(id);
          if (cfg.items.length >= 6) return;
          const s = this.series.find(x => x.entity_id === id);
          const values = ((s && s.points) || []).map(p => p.value).filter(Number.isFinite);
          const mean = values.length ? values.reduce((a, b) => a + b, 0) / values.length : 0;
          const lowest = cfg.items.length ? Math.min(...cfg.items.map(x => x.value)) : null;
          let value = lowest != null ? lowest - 1 : Number(mean.toPrecision(3));
          while (cfg.items.some(x => x.value === value)) value -= 1;
          const used = new Set(cfg.items.map(x => x.color));
          const own = this.seriesColors[id] || `palette:${this.colorIndexFor(id) % 8}`;
          const color = [2, 6, 4, 1, 3, 5, 7, 0].map(n => `palette:${n}`).find(c => !used.has(c) && c !== own) || 'palette:7';
          cfg.items.push({value, color});
          this.writeThresholds(id, cfg);
        },
        removeThreshold(id, index) {
          const cfg = this.thresholdCopy(id);
          cfg.items.splice(index, 1);
          if (!cfg.items.length) { delete cfg.above; delete cfg.curve; }
          this.thresholdPickerFor = null;
          this.writeThresholds(id, cfg);
        },
        // „Bereich über der höchsten“: in der Farbe der höchsten Schwelle.
        toggleThresholdAbove(id) {
          const cfg = this.thresholdCopy(id);
          if (cfg.above) delete cfg.above;
          else if (cfg.items.length) cfg.above = true;  // die Farbe setzt writeThresholds()
          this.writeThresholds(id, cfg);
        },
        toggleThresholdCurve(id) {
          const cfg = this.thresholdCopy(id);
          if (cfg.curve) delete cfg.curve; else cfg.curve = true;
          this.writeThresholds(id, cfg);
        },
        // Hinweis unter dem Chart: Schwellen, die außerhalb der gezeichneten Achse liegen (die Achse wird für sie
        // nicht erweitert). axes: [{axisIndex, horizontal, values}] aus render().
        updateThresholdOutside(axes) {
          let total = 0;
          const outside = [];
          (axes || []).forEach(a => {
            const axis = chartInstance.getModel().getComponent(a.horizontal ? 'xAxis' : 'yAxis', a.axisIndex);
            if (!axis || !axis.axis) return;
            const [lo, hi] = axis.axis.scale.getExtent();
            a.values.forEach(v => { total += 1; if (v < lo || v > hi) outside.push(v); });
          });
          this.thresholdOutside = outside.length
            ? t('{n} von {total} Schwellen liegen außerhalb des sichtbaren Bereichs.', {n: outside.length, total})
            : '';
        },
        // Für die Abfrage: nur ausdrückliche Wahlen („entity:bar,entity:line“).
        kindsParam(ids) {
          return ids.filter(id => this.seriesStyle[id] && this.seriesStyle[id].kind)
            .map(id => `${id}:${ChartTileRender.queryKind(this.seriesStyle[id].kind)}`).join(',');
        },
        setStack(id, value) {
          const groups = this.stackGroupList().map(g => ({...g}));
          const members = {...((this.stackGroups && this.stackGroups.members) || {})};
          const barIds = this.series.filter(s => s.chart_type === 'bar').map(s => s.entity_id);
          const nextId = () => 'g' + (groups.reduce((m, g) => Math.max(m, +g.id.slice(1)), 0) + 1);
          if (!groups.length) {
            // Der erste Stapel nimmt alle anderen Balken mit, damit sich die Ansicht nicht verändert.
            const first = {id: nextId(), name: t('Stapel {n}', {n: 1})};
            groups.push(first);
            barIds.forEach(b => { if (b !== id) members[b] = first.id; });
          }
          if (value === 'new') {
            const g = {id: nextId(), name: t('Stapel {n}', {n: groups.length + 1})};
            groups.push(g);
            members[id] = g.id;
          } else if (value === 'none') {
            delete members[id];
          } else {
            members[id] = value;
          }
          // Leere Stapel bleiben stehen (frisch angelegt, wartet auf Einträge); der Server räumt sie beim Speichern auf.
          this.stackGroups = {groups, members};
          // Wer einen Eintrag einem Stapel zuordnet, will ihn gestapelt sehen: „Gestapelt“ schaltet sich ein
          // (nicht bei Vergleich, der Vorrang hat und Stapeln ausschließt).
          if (value !== 'none' && !this.stacked && this.canStack) this.stacked = true;
          this.render();
        },
        // Stapelname für die Legende, nur bei wirksamen Stapeln (gleiche Regel wie ChartTileRender.stackLabels); mit mehreren
        // Bereichen zählen nur Mitglieder im selben.
        stackLabelFor(id) {
          const members = (this.stackGroups && this.stackGroups.members) || {};
          const gid = members[id];
          if (!gid || !this.stackActive || !this.isBarId(id)) return '';
          const unitOf = s => this.isDurationSeries(s) ? ' duration' : s.unit;
          const mine = this.series.find(s => s.entity_id === id);
          const areas = this.legendAreas();
          const areaOf = s => areas.find(area => area.members.includes(this.areaOwner(s)));
          const same = this.series.filter(s => s.chart_type === 'bar' && members[s.entity_id] === gid && unitOf(s) === unitOf(mine) && areaOf(s) === areaOf(mine));
          if (same.length < 2) return '';
          return (this.stackGroupList().find(g => g.id === gid) || {}).name || t('Stapel');
        },
        // Anteile (%) wirken nur, wenn jeder Balken einer Achse in einem Stapel liegt (siehe barOnlyAxis in render()).
        get stackPercentBlocked() {
          if (!this.stackActive || !this.normalize) return false;
          const members = (this.stackGroups && this.stackGroups.members) || {};
          if (!Object.keys(members).length) return false;
          // Mit mehreren Bereichen zählt jede Achse für sich: Ein Balken allein in seinem Bereich stört die Stapel der anderen nicht.
          const areas = this.legendAreas();
          const axisOf = s => `${this.isDurationSeries(s) ? ' duration' : s.unit}|${areas.findIndex(area => area.members.includes(this.areaOwner(s)))}`;
          const bars = this.series.filter(s => s.chart_type === 'bar');
          return bars.some(s => !this.stackLabelFor(s.entity_id)
            && (!areas.length || bars.some(o => axisOf(o) === axisOf(s) && this.stackLabelFor(o.entity_id))));
        },
        stackMembersOf(gid) {
          const members = (this.stackGroups && this.stackGroups.members) || {};
          return this.orderableEntityIds.filter(id => members[id] === gid && this.isBarId(id));
        },
        // Ein neuer, leerer Stapel; es wird nichts verschoben (ein leerer Stapel ändert die Ansicht nicht).
        // Reihenfolge im Stapel (links = unten, rechts = oben). Es gibt nur eine Reihenfolge für Legende,
        // Statistik und Stapel: die beiden Serien tauschen in der Liste „Ausgewählt“ ihren Platz. Ihre bisherige
        // Palettenfarbe wird dabei als eigene Farbe festgeschrieben, damit sich beim Umsortieren keine Farbe ändert.
        moveInStack(entityId, delta) {
          const gid = ((this.stackGroups && this.stackGroups.members) || {})[entityId];
          if (!gid) return;
          const members = this.stackMembersOf(gid);
          const at = members.indexOf(entityId);
          const to = at + delta;
          if (at === -1 || to < 0 || to >= members.length) return;
          const neighbor = members[to];
          const pinned = {...this.seriesColors};
          [entityId, neighbor].forEach(id => {
            if (!pinned[id]) pinned[id] = 'palette:' + (this.colorIndexFor(id) % PALETTE.length);
          });
          this.seriesColors = pinned;
          const idxA = this.selectedEntityIds.indexOf(entityId);
          const idxB = this.selectedEntityIds.indexOf(neighbor);
          [this.selectedEntityIds[idxA], this.selectedEntityIds[idxB]] = [this.selectedEntityIds[idxB], this.selectedEntityIds[idxA]];
          this.load();
        },
        addStack() {
          const groups = this.stackGroupList().map(g => ({...g}));
          const members = {...((this.stackGroups && this.stackGroups.members) || {})};
          const id = 'g' + (groups.reduce((m, g) => Math.max(m, +g.id.slice(1)), 0) + 1);
          groups.push({id, name: t('Stapel {n}', {n: groups.length + 1})});
          this.stackGroups = {groups, members};
          // Wer einen Stapel anlegt, will stapeln: „Gestapelt“ schaltet sich ein (nicht bei Vergleich, der Vorrang hat).
          if (!this.stacked && this.canStack) this.stacked = true;
          this.render();
        },
        renameStack(gid, name) {
          const groups = this.stackGroupList().map(g => (g.id === gid ? {...g, name} : g));
          this.stackGroups = {groups, members: {...(this.stackGroups.members || {})}};
        },
        dissolveStack(gid) {
          const groups = this.stackGroupList().filter(g => g.id !== gid);
          const members = {};
          Object.entries((this.stackGroups && this.stackGroups.members) || {}).forEach(([id, g]) => { if (g !== gid) members[id] = g; });
          this.stackGroups = groups.length ? {groups, members} : {};
          // Der letzte aufgelöste Stapel schaltet „Gestapelt“ wieder aus (so wie das Anlegen es einschaltet);
          // bleiben andere Stapel stehen, bleiben sie gestapelt.
          if (!groups.length) this.stacked = false;
          this.render();
        },
        stackDragOver(event, gid) {
          if (!this.draggingEntityId || !this.isBarId(this.draggingEntityId)) return;
          event.preventDefault();
          this.stackOver = gid;
        },
        stackDrop(event, gid) {
          event.preventDefault();
          const id = this.draggingEntityId;
          this.stackOver = null;
          // Das Ablegen auf einen Stapel ordnet nur zu: die Reihenfolge (und damit die Farben) bleibt wie vor dem Ziehen.
          if (this.dragOrderSnapshot) this.selectedEntityIds = [...this.dragOrderSnapshot];
          if (id && this.isBarId(id)) this.setStack(id, gid);
        },
        // ---- Bereiche (Karten und Auswahlfeld je Zeile in „Ausgewählt“, Roadmap 1.100) ----------------------
        // Alle angelegten Bereiche, auch leere; ohne Bereiche leer. Die Rechnung dazu steht in chart-areas.js.
        get areaCards() {
          return ChartAreas.active(this.chartAreas) ? ChartAreas.resolve(this.chartAreas, this.orderableEntityIds) : [];
        },
        // Ohne leere Bereiche, so wie gespeichert und gezeichnet: Der erste „+ Bereich“ legt zwei an, von denen einer leer
        // ist, und ändert die Ansicht deshalb nicht. Ausgeblendete Serien zählen mit, sonst spränge die Darstellung.
        get filledAreas() { return ChartAreas.forSave(this.chartAreas, this.selectedEntityIds); },
        areaValue(id) { return (this.areaCards.find(area => area.members.includes(id)) || {id: ''}).id; },
        areaName(areaId) {
          const at = this.areaCards.findIndex(area => area.id === areaId);
          return at === -1 ? '' : this.areaCards[at].title.trim() || t('Bereich {n}', {n: at + 1});
        },
        // Was sich mit den angelegten Bereichen nicht verträgt, in beiden Richtungen (chart-areas.js). Gezählt wird, was wirkt,
        // sonst sperrte eine Option, deren Schalter ausgeblendet ist.
        get compareConflicts() {
          return {longterm: this.compare && this.compareMode === 'longterm', yearsCompare: this.yearsCompareActive};
        },
        get areaConflicts() {
          return ChartAreas.conflicts({
            areas: this.chartAreas, ...this.compareConflicts, horizontal: this.horizontal, resolutionPreset: this.resolutionPreset, hasState: this.hasState,
            chartType: this.donut ? 'donut' : (this.timeline ? 'timeline' : 'auto'),
          });
        },
        get addAreaLocked() { return !!this.areaConflicts.add; },
        // Option mit mehreren Bereichen gesperrt: nur das Einschalten, ausschalten geht immer.
        areaLocks(option) { return !!this.areaConflicts.locked[option]; },
        // Warum „+ Bereich“ gesperrt ist; leer bei acht Bereichen, das sagt schon „8 von 8“ daneben.
        get areaBlockedText() {
          const {blocking} = this.areaConflicts;
          if (blocking.includes('states')) return AREA_OPTION_NAMES.states;
          const names = blocking.map(option => (option === 'full'
            ? t('Auflösung „{name}“', {name: this.fullResolutionLabel}) : AREA_OPTION_NAMES[option]));
          return names.length ? t('Nicht zusammen mit mehreren Bereichen: {options}. Zuerst ausschalten.', {options: names.join(', ')}) : '';
        },
        get fullResolutionLabel() { return (RESOLUTION_LABELS[this.range] || {}).full || ''; },
        // ---- Feste Gruppierung (nur mit mehreren Bereichen, saved_charts.chart_areas.bucket) -----------------
        get groupingActive() {
          return ChartAreas.active(this.filledAreas) && !this.timeline && !this.donut && !this.compare && this.resolutionPreset !== 'full';
        },
        // Wirksame Stufe: 'auto', 'raw' oder Sekunden.
        get grouping() { return this.groupingActive ? ChartAreas.grouping(this.chartAreas) : 'auto'; },
        // Zeilen des Menüs: {step, label, note, locked}. note = Erklärung oder der Grund der Sperre.
        get groupingRows() {
          const notes = {auto: t('Passt sich Zeitraum und Zoom an'), raw: t('Jeder einzelne Messwert')};
          return ['auto', 'raw', ...ChartAreas.BUCKETS].map(step => {
            const lock = this.groupingLock(step);
            return {step, label: ChartTileRender.stepLabel(step), locked: !!lock, note: lock ? this.groupingLockText(lock) : (notes[step] || '')};
          });
        },
        // Unter der Auswahl: was die gewählte Stufe tut, und warum feinere gesperrt sind.
        get groupingNote() { return (this.groupingRows.find(r => r.step === this.grouping) || {}).note || ''; },
        get groupingLockNote() { return (this.groupingRows.find(r => r.locked) || {}).note || ''; },
        groupingLock(step) { return ChartAreas.groupingLock(step, {range: this.range, series: this.visibleEntityIds.length}); },
        groupingLockText({reason, points, count}) {
          if (reason === 'raw') return t('Jeden einzelnen Messwert gibt es nur bis {days} Tage.', {days: ZoomRefine.MAX_WINDOW_SECONDS / 86400});
          const values = {points: fmtNum(points, 0), max: fmtNum(reason === 'series' ? ChartAreas.MAX_POINTS : ChartAreas.MAX_CHART_POINTS, 0)};
          return reason === 'series'
            ? t('Zu fein für {period}: {points} Werte je Entität, möglich sind {max}.', {...values, period: PERIOD_NAMES[this.range]})
            : t('Zu fein für {count} Entitäten: zusammen {points} Werte, möglich sind {max}.', {...values, count});
        },
        setGrouping(step) {
          this.groupingNotice = '';
          if (step === this.grouping || this.groupingLock(step)) return;
          this.chartAreas = ChartAreas.withGrouping(this.chartAreas, step);
          this.load();
        },
        // „Auflösung“ und „Rohwerte“ gibt es mit Bereichen nicht. Eine Wahl von vorher geht in die gleiche Stufe über.
        adoptGrouping() {
          if (!this.groupingActive || (!this.raw && this.resolutionPreset === 'auto')) return;
          const same = {
            hour: {medium: 300, coarse: 900}, day: {coarse: 3600}, week: {coarse: 86400}, month: {medium: 86400},
          }[this.range] || {};
          const step = this.raw ? 'raw' : same[this.resolutionPreset];
          if (step && this.grouping === 'auto') this.chartAreas = ChartAreas.withGrouping(this.chartAreas, step);
          this.raw = false;
          this.resolutionPreset = 'auto';
        },
        // Passt die Stufe nicht (mehr) zu Zeitraum oder Zahl der Entitäten, gilt „Automatisch“. Beim Zurückwechseln bleibt es dabei.
        checkGrouping() {
          const lock = this.groupingLock(this.grouping);
          if (!lock) return;
          const step = ChartTileRender.stepLabel(this.grouping);
          this.chartAreas = ChartAreas.withGrouping(this.chartAreas, 'auto');
          this.groupingNotice = lock.reason === 'chart'
            ? t('„{step}“ ist für {count} Entitäten zu fein. Die Gruppierung steht jetzt auf „Automatisch“.', {step, count: lock.count})
            : t('„{step}“ ist für {period} zu fein. Die Gruppierung steht jetzt auf „Automatisch“.', {step, period: PERIOD_NAMES[this.range]});
        },
        get groupingHint() {
          if (this.groupingNotice) return this.groupingNotice;
          return this.grouping === 'raw' && this.series.some(s => s.chart_type === 'bar')
            ? t('Die Linien zeigen jeden Messwert. Balken brauchen einen Abschnitt und stehen auf der feinsten Stufe, {step}.', {step: ChartTileRender.stepLabel(ChartAreas.BUCKETS[0])}) : '';
        },
        writeAreas(next) {
          const divided = ChartAreas.active(this.filledAreas);
          const before = `${this.grouping}|${this.raw}`;
          this.chartAreas = next;
          this.adoptGrouping();
          if (`${this.grouping}|${this.raw}` !== before) { this.load({silent: true}); return; }
          // Reine Schalter-Charts sind ungeteilt ein Zeitstrahl mit Rohwerten und geteilt ein Zeitverlauf, siehe load().
          if (this.allSwitch && divided !== ChartAreas.active(this.filledAreas)) this.load({silent: true}); else this.render();
        },
        addArea() {
          if (this.addAreaLocked) return;
          const used = this.areaCards.map(area => this.areaName(area.id));
          this.writeAreas(ChartAreas.add(this.chartAreas, this.selectedEntityIds, n => {
            while (used.includes(t('Bereich {n}', {n}))) n += 1;
            return t('Bereich {n}', {n});
          }));
        },
        setArea(id, areaId) { this.writeAreas(ChartAreas.assign(this.chartAreas, this.selectedEntityIds, id, areaId)); },
        moveArea(areaId, delta) { this.writeAreas(ChartAreas.move(this.chartAreas, this.selectedEntityIds, areaId, delta)); },
        dissolveArea(areaId) { this.writeAreas(ChartAreas.dissolve(this.chartAreas, this.selectedEntityIds, areaId)); },
        // patch: {title} oder {height}
        changeArea(areaId, patch) {
          const change = 'title' in patch ? {title: patch.title.slice(0, 60)} : patch;
          this.writeAreas({...this.chartAreas, areas: this.chartAreas.areas.map(area => (area.id === areaId ? {...area, ...change} : area))});
        },
        areaDragOver(event, areaId) {
          if (!this.draggingEntityId) return;
          event.preventDefault();
          this.areaOver = areaId;
        },
        areaDrop(event, areaId) {
          event.preventDefault();
          const id = this.draggingEntityId;
          this.areaOver = null;
          // Wie bei den Stapeln: Ablegen ordnet nur zu, die Reihenfolge bleibt wie vor dem Ziehen.
          if (this.dragOrderSnapshot) this.selectedEntityIds = [...this.dragOrderSnapshot];
          if (id) this.setArea(id, areaId);
        },
        toggleStacked() {
          this.stacked = !this.stacked;
          this.render();
        },
        setNormalize(value) {
          this.normalize = value;
          this.render();
        },
        setShowValues(value) {
          this.showValues = value;
          this.render();
        },
        // Zeitstrahl erzwingt Rohwerte (er zeichnet AN/AUS-Übergänge, keine
        // Bucket-Summen) und schließt Vergleich aus — dieselbe Logik wie
        // setChartType('timeline') auf der Entität-eigenen Chart-Seite.
        // Vergleich hat Vorrang (siehe setCompareMode()) — das Zeitstrahl-
        // Kontrollelement ist disabled, solange compare true ist. Beim
        // Ausschalten wird raw wieder zurückgesetzt: anders als ein manuell
        // gesetztes "Rohwerte" darf es hier nicht stehen bleiben, sonst
        // liefert der Server laut query_raw_series() weiterhin chart_type
        // "line" für JEDE Entität (Balken ergäben bei vielen Rohpunkten nur
        // eine Fläche) — sichtbar als plötzliche Linie statt der eigentlich
        // erwarteten automatischen Balken für Zähler/Schalter.
        toggleTimeline() {
          this.typeChosen = true;
          this.timeline = !this.timeline;
          if (this.timeline) { this.raw = true; }
          else { this.raw = false; }
          this.load();
        },
        // "Diagrammtyp" (Optionen-Menü, oberste Zeile unter "Darstellung") —
        // Zeitverlauf (Linie/Balken je Serie), Zeitstrahl (nur wenn alle
        // Serien Schalter sind, dieselbe Auswahl wie auf der Entitätsseite)
        // oder Donut (renderDonut()). Donut braucht keine neue Serverabfrage,
        // solange keine Rohwerte geladen sind (wie toggleStacked()); Zeitstrahl
        // und der Rückweg aus ihm schon, denn er erzwingt Rohwerte (siehe
        // toggleTimeline() für die Begründung). Zeitstrahl und Donut sind
        // disabled, solange compare true ist (Vergleich hat Vorrang, siehe
        // setCompareMode()) — eine Vorperiode-Nebenserie ergibt dort keinen
        // sinnvoll darstellbaren zweiten Wert.
        setDisplayMode(mode) {
          if (this.areaLocks(mode)) return;
          const wasTimeline = this.timeline && !this.donut;
          const current = this.donut ? 'donut' : (this.hasState ? this.stateMode : (wasTimeline ? 'timeline' : 'timeseries'));
          // Auch ein Klick auf die schon gezeigte Ansicht ist eine Wahl: sie soll
          // den Zeitraumwechsel überstehen und wird mitgespeichert.
          if (this.hasState && ['timeline', 'shares', 'changes', 'heatmap'].includes(mode)) this.stateChosen = true;
          this.heatmapWanted = mode === 'heatmap';
          if (mode === current) return;
          this.typeChosen = true;
          // Zustände: Zeitstrahl braucht die Rohwechsel, Anteile und Wechsel
          // kommen ab dem Monat fertig vom Server — beides neu laden.
          if (this.hasState && ['timeline', 'shares', 'changes', 'heatmap'].includes(mode)) {
            this.donut = false;
            this.stateMode = mode;
            this.timeline = true;
            this.raw = mode === 'timeline';
            this.load();
            return;
          }
          this.donut = mode === 'donut';
          if (mode === 'donut') {
            // render() prüft this.timeline VOR this.donut — ein noch aktiver
            // Zeitstrahl bliebe sonst trotz gewähltem Donut sichtbar.
            this.timeline = false;
            // renderDonut() summiert/mittelt/liest den letzten Wert der
            // bereits geladenen Punkte direkt — bei Rohwerten (raw=true)
            // wären das bei Zählern kumulierte Zählerstände statt Bucket-
            // Deltas, ihre Summe damit bedeutungslos. load() statt render(),
            // falls raw noch aktiv war: this.series enthält dann noch die
            // alten Rohpunkte, nicht die passenden Bucket-Werte.
            if (this.raw) { this.raw = false; this.load(); return; }
          } else if (mode === 'timeline') {
            this.timeline = true;
            this.raw = true;
            this.load();
            return;
          } else if (this.hasState) {
            // Zurück zum Zeitverlauf: bei Zuständen ist das der Zeitstrahl
            // (Rohübergänge). Ein bloßes render() fiele auf Linie/Balken über
            // Zustandsindizes zurück und bliebe leer — load() setzt
            // timeline/raw selbst (siehe dort) und holt die Rohdaten neu.
            this.load();
            return;
          } else if (wasTimeline) {
            this.timeline = false;
            this.raw = false;
            this.load();
            return;
          }
          this.render();
        },

        // silent: Nachladen im Hintergrund (Chip) — keine "Lädt …"-Anzeige, ein Fehler lässt den Chart
        // stehen, und gezeichnet wird ohne Animation.
        async load({silent = false} = {}) {
          // Ausgeblendete Serien werden gar nicht erst geholt — sie sollen
          // weder gezeichnet noch in der Statistik gezählt werden, und eine
          // Abfrage für Daten, die niemand sieht, wäre reine Last.
          if (this.visibleEntityIds.length === 0) {
            // Eine noch laufende Abfrage gilt nicht mehr: sonst schreibt sie ihre Daten nach dem Leeren zurück.
            this._requestId += 1;
            if (this._loadAbort) this._loadAbort.abort();
            this.loading = false;
            this.loadError = false;
            this.loadErrorTooMany = false;
            this.missingIds = [];
            this.limitedIds = [];
            this.series = [];
            this.autoResolutionLabel = '';
            this.$nextTick(() => this.render());
            return;
          }
          // Zweite, robustere Absicherung neben setRange()/toggleTimeline():
          // Zeitstrahl braucht IMMER echte Rohübergänge, nie Bucket-Werte,
          // unabhängig davon, über welchen Code-Pfad load() gerade ausgelöst
          // wurde — Bucket-Werte würde renderTimelineMulti() sonst fälschlich
          // als durchgehende AN-Intervalle statt echter Übergänge zeichnen.
          if (this.timeline) this.raw = !this.wantsStateBars;
          // "Langzeit" gibt es nur bei Zeitraum "Jahr", kalendarisch und mit
          // genau einer Entität. Ändert sich eins davon (Zeitraum, Rollierend,
          // Entitätenauswahl — alles endet hier in load()), fällt der Vergleich
          // auf "Vorjahr" zurück, statt einen nicht mehr möglichen Modus
          // weiterzutragen. Ein Ort statt je einer Prüfung in jedem Umschalter.
          if (this.compare && this.compareMode === 'longterm' && !this.longtermAvailable) this.compareMode = 'previous';
          this.checkGrouping();
          const requestId = ++this._requestId;
          if (!silent) {
            this.closePick();
            this.loading = true;
            this.loadError = false;
            this.loadErrorTooMany = false;
            this.missingIds = [];
            this.limitedIds = [];
          }
          // Eine ältere Abfrage gilt nicht mehr, auch ihre noch ausstehenden Blöcke.
          if (this._loadAbort) this._loadAbort.abort();
          this._loadAbort = new AbortController();
          const ids = [...this.visibleEntityIds];
          const urls = this.seriesUrls();
          let result;
          try {
            result = await SeriesLoader.load({ids, urls, rolling: this.continuous, signal: this._loadAbort.signal});
          } catch (error) {
            // Abgebrochen (dann gilt die neuere Abfrage) oder ein unerwarteter Fehler: sonst bliebe „Lädt …“ stehen.
            result = {data: null, status: 0};
          }
          if (requestId !== this._requestId) return;
          if (!result.data) {
            // Nichts geladen: ein Fehler, kein leerer Bestand (sonst „Keine Daten“ ohne Wiederholen).
            if (!silent || this.loading) {
              this.loading = false;
              this.loadError = true;
              this.loadErrorTooMany = result.status === 413 && this.raw;
            }
            return;
          }
          let data = result.data;
          const query = urls.main(ids);
          // Stilles Nachladen, und ein Block fällt aus: Seine Serien behalten ihre bisherigen Werte, solange der Zeitraum
          // derselbe ist. Der Hinweis nennt sie trotzdem.
          const before = this._loaded;
          if (silent && result.failed.length && before && before.query === query
              && (this.continuous || before.data.window_start === data.window_start)) {
            const kept = (before.data.series || []).filter(x => result.failed.includes(x.entity_id));
            if (kept.length) data = SeriesLoader.join(ids, [data, {...before.data, series: kept}]);
          }
          this._loaded = {ids, query, data};
          this.missingIds = result.failed;
          this.limitedIds = result.limited;
          return this.showData(data, silent);
        },

        // Adressen der Abfragen für eine Auswahl von Entitäten (series-loader.js fragt je Block).
        seriesUrls() {
          const url = (ids, extra = {}) => {
            const params = new URLSearchParams({
              entity_ids: ids.join(','),
              range: this.range, offset: String(this.offset), continuous: String(this.continuous),
              compare: String(this.compare), compare_mode: this.compareMode,
              raw: String(this.raw),
            });
            if (this.grouping !== 'auto') params.set('bucket', String(this.grouping));
            const kinds = this.kindsParam(ids);
            if (kinds) params.set('kinds', kinds);
            const metrics = this.metricsParam(ids);
            if (metrics) params.set('metrics', metrics);
            if (this.multiYearRequested) params.set('previous_years', String(this.compareYears));
            for (const [key, value] of Object.entries(extra)) params.set(key, value);
            return `${BASE}/api/query-multi?${params}`;
          };
          const urls = {main: ids => url(ids)};
          // Heatmap: zusätzlich die Zellen (Wochentag x Stunde); Legende und
          // Kennzahlen kommen weiter aus den Anteilen derselben Abfrage.
          if (this.stateMode === 'heatmap' && this.hasStateOrUnknown) urls.heatmap = ids => url(ids, {heatmap: 'true', compare: 'false'});
          // Zeitstrahl der Zustände in Jahr/Dekade: zusätzlich Spalten vom Server, so breit
          // wie der Chart. Sie ersetzen die Rohabschnitte, wenn deren Abfrage über der
          // Grenze abbricht (sonst bleibt die Verdichtung im Browser exakt).
          if (this.stateMode === 'timeline' && this.raw && this.hasStateOrUnknown && StateEntities.COLUMN_RANGES.includes(this.range)) {
            const chartEl = document.getElementById('chart');
            const px = String(Math.max(60, Math.round((chartEl ? chartEl.clientWidth : 600) - 30)));
            urls.columns = ids => url(ids, {columns: 'true', compare: 'false', px});
          }
          return urls;
        },

        // Nur die ausgefallenen Serien noch einmal holen und einsetzen.
        async retryMissing() {
          if (this.retrying || !this.missingIds.length || !this._loaded) return;
          const requestId = this._requestId;
          const loaded = this._loaded;
          this.retrying = true;
          let result = null;
          try {
            result = await SeriesLoader.load({
              ids: this.missingIds, urls: this.seriesUrls(), rolling: this.continuous, signal: this._loadAbort.signal,
            });
          } catch (error) {
            // Abgebrochen: Inzwischen lädt der ganze Chart neu.
          } finally {
            this.retrying = false;
          }
          if (!result || requestId !== this._requestId) return;
          this.missingIds = result.failed;
          this.limitedIds = [...this.limitedIds, ...result.limited];
          if (!result.data) return;
          // Inzwischen hat ein neuer Tag begonnen: Alt und neu passen nicht auf eine Achse.
          if (!this.continuous && result.data.window_start !== loaded.data.window_start) return this.load();
          loaded.data = SeriesLoader.join(loaded.ids, [result.data, loaded.data]);
          return this.showData(loaded.data, true);
        },
        get missingText() {
          return t('{count} von {total} Serien nicht geladen', {count: this.missingIds.length, total: this.visibleEntityIds.length});
        },
        get limitedText() {
          if (this.grouping !== 'auto') {
            return t('{count} von {total} Serien fehlen: zu viele Rohwerte. Wähle einen kürzeren Zeitraum oder eine gröbere Gruppierung.', {
              count: this.limitedIds.length, total: this.visibleEntityIds.length,
            });
          }
          return t('{count} von {total} Serien fehlen: zu viele Rohwerte. Wähle einen kürzeren Zeitraum oder schalte „Rohwerte“ aus.', {
            count: this.limitedIds.length, total: this.visibleEntityIds.length,
          });
        },

        // Geladene Reihen übernehmen und zeichnen.
        showData(data, silent) {
          // Neue Daten: nachgeladene Fenster gehören zu den alten.
          if (this._refine) this._refine.reset();
          // Zustände lassen sich nur unter sich darstellen, auch nicht mit
          // Schaltern (ROADMAP 1.29): sobald etwas anderes im Chart ist, fallen
          // die Zustände heraus und ein Hinweis nennt sie, statt Indizes als
          // Linie zu zeichnen.
          const loaded = data.series || [];
          const foreign = loaded.some(s => s.aggregation_type && s.aggregation_type !== 'state');
          this.droppedStateIds = foreign ? loaded.filter(s => s.aggregation_type === 'state').map(s => s.entity_id) : [];
          this.series = loaded.filter(s => !this.droppedStateIds.includes(s.entity_id));
          // Entitäten-Auswahl kann sich geändert haben, seit "Zeitstrahl"
          // aktiviert wurde (z. B. eine Nicht-Schalter-Entität ergänzt) —
          // dann fällt die Ansicht automatisch auf Linie/Balken zurück statt
          // einen inzwischen unpassenden Zeitstrahl weiterzuzeigen.
          if (this.timeline && !this.allSwitch) this.timeline = false;
          // Anteile/Wechsel gibt es nur für Zustände: war das Chart anders
          // gespeichert (andere Entitäten), zurück zum Zeitstrahl — mit Rohwerten.
          if (!this.hasState && this.stateMode !== 'timeline') {
            this.stateMode = 'timeline';
            if (this.timeline && !this.raw) {
              this.raw = true;
              this.loading = false;
              return this.load({silent});
            }
          }
          // Mit Zustands-Entitäten gibt es außer dem Donut nur den Zeitstrahl.
          if (this.hasState && !this.timeline && !this.donut) {
            this.timeline = true;
            this.raw = this.stateMode === 'timeline';
            this.loading = false;
            return this.load({silent});
          }
          // Standard für reine Schalter-Charts: Zeitstrahl. Die Serien kamen
          // ohne Rohwerte, deshalb einmal neu laden. Mit mehreren Bereichen bleibt es beim Zeitverlauf.
          if (!ChartAreas.active(this.filledAreas) && !this.typeChosen && !this.timeline && !this.donut && this.allSwitch) {
            this.typeChosen = true;
            this.timeline = true;
            this.raw = true;
            this.loading = false;
            return this.load({silent});
          }
          this.autoResolutionLabel = this.computeAutoResolutionLabel();
          this.windowStart = data.window_start ?? null;
          this.windowEnd = data.window_end ?? null;
          this.periodEnd = data.period_end ?? null;
          this.isCurrent = data.is_current ?? true;
          this.loading = false;
          this._lastRefresh = Date.now();
          this.$nextTick(() => {
            quietRender = silent;
            try { this.render(); } finally { quietRender = false; }
          });
        },

        get zoomLabel() {
          return ChartZoom.rangeLabel(this.zoomRange);
        },
        // Statuszeile unter dem Chart (hint-status): wie viele Punkte gezeichnet sind und ob sich daran etwas
        // vergrößern lässt. Leer, wo der Zeichenpfad keinen Zoom kennt.
        get zoomHint() {
          const n = this.zoomPointCount;
          if (!n) return '';
          // Die Leiste mit den Knöpfen steht nur beim Anpassen und im Kachel-Popup.
          const geste = ChartZoom.gestureHint({buttons: this.editing || this.popup, drag: ChartAreas.active(this.filledAreas) && !!areaCtx});
          const punkte = t.n('{count} Datenpunkt', '{count} Datenpunkte', n, {count: n.toLocaleString(window.ZA_NUMBER_FORMAT)});
          const stand = {
            loading: t('Lädt feinere Werte …'),
            raw: t('Im Ausschnitt: Rohwerte.'),
            thinned: t('Im Ausschnitt: Rohwerte, auf die Chartbreite ausgedünnt (kleinster und größter Wert je Bildpunkt).'),
            toolarge: t('Feinere Werte gibt es, wenn höchstens {days} Tage zu sehen sind.', {days: ZoomRefine.MAX_WINDOW_SECONDS / 86400}),
            error: t('Feinere Werte konnten nicht geladen werden.'),
            limit: t('Für einen Teil der Serien sind es zu viele Rohwerte, sie bleiben grob.'),
          }[this.refineState];
          const bars = {
            loading: t('Lädt feinere Werte …'),
            bars: t('Im Ausschnitt: ein Balken je {step}.', {step: this.barStepLabel}),
            error: t('Feinere Werte konnten nicht geladen werden.'),
            limit: t('Für einen Teil der Serien sind es zu viele Rohwerte, sie bleiben grob.'),
          }[this.refineBarState];
          // Linien und Balken laden getrennt nach. Feinere Balken gibt es auch in längeren Ausschnitten als Rohwerte.
          if (stand || bars) {
            const both = this.refineBarState === 'bars' && this.refineState === 'toolarge' ? [bars] : [stand, bars];
            return [...new Set(both.filter(Boolean))].join(' ');
          }
          if (this.zoomAvailable && this.refineAvailable) return t('{punkte} — {geste}; beim Hineinzoomen werden feinere Werte nachgeladen.', {punkte, geste});
          if (this.zoomAvailable) return t('{punkte} — {geste}.', {punkte, geste});
          return n === 1
            ? t('{punkte} — Hineinzoomen ist hier nicht nötig.', {punkte})
            : t('{punkte}, alle einzeln sichtbar — Hineinzoomen ist hier nicht nötig.', {punkte});
        },
        // Beschriftung der x-Achse im Ausschnitt: richtet sich nach der gezeigten Spanne, nicht nach dem
        // Zeitraum. Ein Monat beschriftet sonst nur Tage, im Ausschnitt von vier Tagen stünde dasselbe Datum
        // mehrfach nebeneinander. null = ohne Ausschnitt oder Spanne passt (dann gilt die Zeitraum-Form).
        zoomTickLabel(ms) {
          const r = this.zoomRange;
          if (!r) return null;
          const span = r.end - r.start;
          const d = new Date(ms);
          const zeit = {hour: '2-digit', minute: '2-digit'};
          if (span <= 36 * 3600e3) return d.toLocaleTimeString(LOCALE, window.ServerTime.withZone(zeit));
          if (span <= 10 * 864e5) return d.toLocaleDateString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit'})) + ' ' + d.toLocaleTimeString(LOCALE, window.ServerTime.withZone(zeit));
          return null;
        },
        // Spalten des Zeitstrahls für den gezeigten Ausschnitt neu bilden; Option und Achse bleiben.
        updateTimeline() {
          if (!chartInstance || !this._timelineActive) return;
          chartInstance.setOption({series: [{id: 'main', data: this.timelineItems(StateEntities.unavailablePattern())}]});
        },
        // Meldung, wenn das Laden scheitert: bei Rohwerten ist die häufigste Ursache die Grenze von 100.000 Werten (413).
        get loadErrorText() {
          return this.loadErrorTooMany ? t('Zu viele Rohwerte für diesen Zeitraum. Wähle einen kürzeren Zeitraum oder schalte „Rohwerte“ aus.') : t('Die Daten konnten nicht geladen werden.');
        },
        resetZoom() {
          if (!chartInstance) return;
          if (areaCtx) { this.zoomAreas(null); return; }
          ChartZoom.reset(chartInstance);
          this.zoomRange = null;
        },
        // Knöpfe − (factor 2) und + (0.5), siehe _zoom_buttons.html.
        zoomBy(factor) {
          const range = ChartZoom.scaled(this.zoomRange, factor, this._zoomFrom, this._zoomTo, Date.now());
          if (!range) this.resetZoom();
          else if (areaCtx) this.zoomAreas(range);
          else ChartZoom.select(chartInstance, range);
        },
        get canZoomIn() { return ChartZoom.canZoomIn(this.zoomRange, this._zoomFrom, this._zoomTo); },
        // Nachladen beim Zoom (Roadmap 1.100): Ablauf und Zusammensetzen stehen in ZoomRefine.createController()
        // (zoom-refine.js), die Seite sagt ihm nur, wo Ausschnitt, Achse und Serien liegen und wie Daten ersetzt werden.
        createRefineController() {
          const lines = this.createLineController();
          const bars = this.createBarController();
          return {
            schedule() { lines.schedule(); bars.schedule(); },
            run() { lines.run(); bars.run(); },
            cancel() { lines.cancel(); bars.cancel(); },
            reset() { lines.reset(); bars.reset(); },
          };
        },
        async fetchRefined(params, signal) {
          const main = ids => {
            const query = new URLSearchParams({...params, entity_ids: ids.join(',')});
            // Ob eine Serie ein Balken ist und was ein Schalter zählt, entscheidet über die Abschnitte.
            const kinds = params.bucket && this.kindsParam(ids);
            if (kinds) query.set('kinds', kinds);
            const metrics = params.bucket && this.metricsParam(ids);
            if (metrics) query.set('metrics', metrics);
            return `${BASE}/api/query-multi?${query}`;
          };
          const result = await SeriesLoader.load({ids: params.entity_ids.split(','), urls: {main}, rolling: true, signal});
          if (!result.data) throw new Error(String(result.status));
          return {...result.data, incomplete: result.failed.length > 0};
        },
        // Kürzere Balken im Ausschnitt, nur mit mehreren Bereichen und „Automatisch“ (Kontext aus render()).
        createBarController() {
          return ZoomRefine.createBarController({
            ctx: () => this._barCtx,
            visible: () => this.zoomRange,
            axis: () => [this._zoomFrom, this._zoomTo],
            small: () => narrowScreen(),
            fetchWindow: (params, signal) => this.fetchRefined(params, signal),
            setBars: (points, step) => {
              const ctx = this._barCtx;
              if (!chartInstance || !areaCtx || !ctx) return;
              ctx.bars.forEach(bar => bar.show(points.get(bar.id), step));
              ctx.setBucket(step);
              this.updateAreaBars();
              if (this._pickAt != null) this.updatePick();
            },
            setState: state => {
              this.barStepLabel = state === 'bars' ? ChartTileRender.stepLabel(this._barCtx.step()) : '';
              this.refineBarState = state;
            },
          });
        },
        createLineController() {
          return ZoomRefine.createController({
            ctx: () => this._refineCtx,
            visible: () => this.zoomRange,
            axis: () => [this._zoomFrom, this._zoomTo],
            width: () => {
              const chartEl = document.getElementById('chart');
              return Math.max(60, Math.round((chartEl ? chartEl.clientWidth : 600) - 30));
            },
            fetchWindow: (params, signal) => this.fetchRefined(params, signal),
            // Nur die Daten der Hauptserien wechseln (setOption OHNE true): Achse und dataZoom bleiben.
            setData: (updates, refined) => {
              const ctx = this._refineCtx;
              if (!chartInstance || !ctx) return;
              for (const u of updates) {
                u.series.holdEntry.data = u.data;
                const entry = clickSeries.find(c => c.id === u.series.id);
                if (entry) entry.data = u.data;
              }
              ctx.setBucket(refined);
              chartInstance.setOption({animationDurationUpdate: 0, series: updates.map(u => ({id: u.series.id, data: u.data}))});
              // Rohwerte haben andere Höchstwerte als die Mittelwerte davor.
              if (areaCtx) { chartInstance.setOption({yAxis: this.areaScales()}); this.fitAreas(); }
              this.updateThresholdOutside(this._thresholdAxes);
            },
            setState: state => { this.refineState = state; },
          });
        },
        // Grund, warum das Nachladen gerade ruht: null (läuft), 'off' (abgeschaltet), 'edit' (Editor offen),
        // 'zoom' (ein Ausschnitt ist gewählt, ein Neuzeichnen würde ihn verwerfen) oder 'past' (ein
        // abgeschlossener Zeitraum, dessen Werte sich nicht mehr ändern).
        refreshPause() {
          if (!this.refreshOn) return 'off';
          if (this.editing) return 'edit';
          if (this.zoomRange) return 'zoom';
          if (!this.isCurrent) return 'past';
          return null;
        },
        refreshChipText() {
          const pause = this.refreshPause();
          if (pause === 'off') return t('Aus');
          if (pause === 'edit') return t('Pausiert · Editor');
          if (pause === 'zoom') return t('Pausiert · gezoomt');
          if (pause === 'past') return t('Pausiert · vergangen');
          return t('Aktuell');
        },
        refreshChipTitle() {
          const pause = this.refreshPause();
          if (pause === 'off') return t('Die automatische Aktualisierung ist ausgeschaltet.');
          if (pause === 'edit') return t('Im Editor würde ein Nachladen deine Eingaben stören. Nach dem Speichern geht es weiter.');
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
              && !this.refreshPause() && !this.loading && !this.saving) {
            this.refreshNow();
          }
        },

        // Gezeigte Spanne: der gewählte Ausschnitt, sonst der ganze Zeitraum.
        shownSpanMs() {
          if (this.zoomRange) return this.zoomRange.end - this.zoomRange.start;
          return ((this.periodEnd ?? this.windowEnd) - this.windowStart) * 1000;
        },
        updatePick() {
          if (this._pickAt == null || !chartInstance) return;
          const selection = this.editing ? null : ChartClick.select(clickSeries, this._pickAt, this.shownSpanMs());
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
          this.openEntity(row.period, row, false);
        },
        openEntity(period, {entityId, entityName}, newTab) {
          const href = PeriodJump.href(BASE, entityId, period);
          if (newTab) { window.open(href, '_blank'); return; }
          this.rememberPeriod();
          // Im Kachel-Popup wechselt der Rahmen die Seite, damit sein Kopf mitzieht (tile-popup.js).
          if (this.popup && window.parent !== window) window.parent.postMessage({zaPopupOpen: {href, title: entityName}}, location.origin);
          else window.location.href = href;
        },
        // Schreibt den gezeigten Zeitraum in die Adresse, wenn er vom gespeicherten abweicht (siehe periodFromUrl()).
        rememberPeriod() {
          const url = new URL(location.href);
          ['range', 'date', 'hour', 'offset', 'continuous'].forEach(key => url.searchParams.delete(key));
          const saved = PERIOD_ANCHOR ? PeriodNavigation.offsetForRange(RANGE_KEY, anchorDateToMs(PERIOD_ANCHOR)) : 0;
          if (this.range !== RANGE_KEY || this.offset !== saved || this.continuous !== CONTINUOUS) {
            url.searchParams.set('range', this.range);
            if (this.continuous) {
              url.searchParams.set('continuous', 'true');
              url.searchParams.set('offset', String(this.offset));
            } else {
              const anchorMs = PeriodNavigation.anchorForWindow(this.windowStart, this.periodEnd ?? this.windowEnd, this.offset === 0);
              url.searchParams.set('date', msToAnchorDate(anchorMs));
              if (this.range === 'hour') url.searchParams.set('hour', String(ServerTime.parts(anchorMs / 1000).hour));
            }
          }
          if (url.href === location.href) return;
          history.replaceState(history.state, '', url);
          if (!this.popup && window.zaPageMoved) window.zaPageMoved();
        },

        resizeChart() {
          if (!chartInstance) return;
          chartInstance.resize();
          this.refitAxes();
          if (!areaCtx) return;
          // Über die Handy-Grenze hinweg ändert sich die Höhe der Bereiche, sonst nur ihre Ränder.
          if (areaCtx.mobile === narrowScreen()) { this.fitAreas(); return; }
          // Ein gedrehtes Handy behält den Ausschnitt.
          const zoom = this.zoomRange;
          this.render();
          if (zoom && areaCtx) this.zoomAreas(zoom);
        },
        // Gedrehtes Handy, geänderte Fensterbreite: je Seite eine oder alle Achsen; Ausschnitt und Legende bleiben.
        refitAxes() {
          if (!axisCtx) return;
          const width = chartInstance.getDom().clientWidth;
          const surplus = ChartTileRender.surplusAxes(axisCtx.yAxis.length, width);
          if (surplus === this.surplusAxes) return;
          this.surplusAxes = surplus;
          chartInstance.setOption(ChartTileRender.axisFrame(axisCtx, width));
        },
        get surplusAxesText() {
          return t.n('{count} weitere Einheit ohne Achse', '{count} weitere Einheiten ohne Achse', this.surplusAxes);
        },
        // Gezeichnete Bereiche mit ihren Serien, leer = ein Chart wie immer. Optionen, die sich mit Bereichen nicht vertragen
        // (ChartAreas.conflicts()), gehen vor: ein so gespeichertes Chart erscheint ungeteilt statt falsch.
        drawnAreas() {
          const areas = this.filledAreas;
          const {blocking} = ChartAreas.conflicts({
            areas, ...this.compareConflicts, horizontal: this.horizontal, resolutionPreset: this.resolutionPreset,
          });
          if (!ChartAreas.active(areas) || blocking.length) return [];
          return ChartAreas.resolve(areas, [...new Set(this.series.map(s => this.areaOwner(s)))]).filter(area => !area.empty);
        },
        // Die Anzahl-Linie eines Schalters liegt im Bereich ihrer Dauer.
        areaOwner(s) { return s.base_entity_id || s.entity_id; },
        // Stapel und Nebeneinander der Balken aus den in der Legende sichtbaren Serien. Bei eigenen Balken (custom) rechnet
        // ECharts das nicht selbst, eine ausgeblendete Serie ließe sonst eine Lücke im Stapel.
        layoutAreaBars() {
          const {bars, rows} = areaCtx;
          const shown = bars.filter(bar => !this.legendHiddenIds.includes(bar.entityId));
          const layout = ChartAreas.barLayout(shown.map(bar => bar.item), shown.map(bar => bar.stackKey));
          bars.forEach(bar => rows.set(bar.index, layout[shown.indexOf(bar)] || []));
          ChartAreas.fitLabels(bars, bar => rows.get(bar.index));
        },
        updateAreaBars() {
          if (!areaCtx) return;
          const {bars, rows} = areaCtx;
          if (bars.length) this.layoutAreaBars();
          // Im Ausschnitt stehen die Y-Skalen fest und müssen den sichtbaren Serien von Hand folgen.
          chartInstance.setOption({
            series: bars.map(bar => ({id: bar.id, data: rows.get(bar.index), ...(bar.markLine ? {markLine: bar.markLine} : {})})),
            ...(this.zoomRange || bars.some(bar => bar.label) ? {yAxis: this.areaScales()} : {}),
          });
          this.fitAreas();
          this.updateThresholdOutside(this._thresholdAxes);
        },
        // Ausschnitt mit mehreren Bereichen setzen (null = ganzer Zeitraum).
        zoomAreas(range) {
          const zoom = range ? {startValue: range.start, endValue: range.end} : {start: 0, end: 100};
          this.followAreaZoom(zoom, {dataZoom: [zoom]});
        },
        // Alles, was dem Ausschnitt folgt. Zeitfenster (`option`), Beschriftung und Y-Skalen stehen in EINEM setOption(), das
        // spart einen Zeichendurchgang. Bei den Gesten von ECharts (Strg + Rad, Strg + Ziehen, zwei Finger) hat es das
        // Fenster schon selbst gesetzt. Ohne Animation, sonst liefen Linien den Balken hinterher.
        followAreaZoom(zoom, option = {}) {
          this.zoomRange = ChartZoom.visibleWindow(zoom, this._zoomFrom, this._zoomTo);
          // Ein neues Formatter-Objekt zwingt ECharts zum Neuberechnen; beschriftet ist nur die unterste Achse.
          const formatter = v => this.zoomTickLabel(v) ?? this._tickBase(v);
          chartInstance.setOption({
            ...option, animationDurationUpdate: 0,
            xAxis: areaCtx.areas.map((_area, i, all) => (i === all.length - 1 ? {axisLabel: {formatter}} : {})),
            yAxis: this.areaScales(),
          });
          this.fitAreas();
          this.updateThresholdOutside(this._thresholdAxes);
          this._refine.schedule();
        },
        // Y-Skalen aller Bereiche für den Ausschnitt. filterMode ist dort 'none' (sonst verschwänden Balken, die am Rand
        // beginnen), ECharts skaliert also nicht selbst. Ohne Ausschnitt oder bei „Y-Achse fest“ gelten die alten Grenzen.
        // Achsen mit feineren Balken folgen immer: Ein Stundenbalken wäre auf der Achse der Tagesbalken kaum zu sehen.
        areaScales() {
          const {y, follow, hold, rows, bars} = areaCtx;
          const finer = new Set(bars.filter(bar => bar.finer && !this.legendHiddenIds.includes(bar.entityId)).map(bar => bar.axis));
          const gaps = this.areaGaps();
          const percent = ChartAreas.PERCENT_AXIS;
          const zoom = this.zoomRange;
          return y.map(({min, max, scale, splitNumber, minInterval}, i) => {
            const extent = (follow || finer.has(i)) && zoom && max !== percent.max && ChartAreas.visibleExtent(
              hold.filter(h => h.axis === i && !this.legendHiddenIds.includes(h.entityId))
                .map(h => (h.bucket ? {bars: rows.get(h.seriesIndex) || []} : {data: h.data})),
              zoom.start, zoom.end,
            );
            const boundaryGap = max === percent.max ? undefined : gaps[i];
            if (!extent) return {min, max, interval: undefined, boundaryGap: boundaryGap || [0, 0]};
            // Dieselbe Rundung wie ohne Ausschnitt; scale: false (Balken, Anzahl) schließt die Null ein.
            const nice = echarts.helper.createScale([extent.min, extent.max + (boundaryGap ? boundaryGap[1] * (extent.max - extent.min) : 0)], {type: 'value', scale, splitNumber, minInterval});
            const [low, high] = nice.getExtent();
            return {min: low, max: high, interval: nice.getInterval()};
          });
        },
        // Platz über den Balken für ihre Zahlen, je Y-Achse (ChartAreas.labelGap()).
        areaGaps() {
          const {bars, axisAreas, areas, plan} = areaCtx;
          if (!bars.some(bar => bar.label)) return [];
          const chartEl = document.getElementById('chart');
          const {start, end} = this.zoomRange || {start: this._zoomFrom ?? this.windowStart * 1000, end: this._zoomTo ?? this.windowEnd * 1000};
          const pxPerMs = Math.max(0, (chartEl ? chartEl.clientWidth : 0) - plan.left - plan.right) / (end - start);
          return axisAreas.map((areaId, i) => ChartAreas.labelGap(
            bars.filter(bar => bar.label && bar.axis === i).map(bar => bar.label), plan.grids[areas.findIndex(area => area.id === areaId)].height, pxPerMs));
        },
        // Ränder und Achsenplätze nach der Breite der wirklich gezeichneten Beschriftungen; in allen Bereichen dieselben.
        areaLayout(widths) {
          const {areas, axisAreas, height, margins} = areaCtx;
          const chartEl = document.getElementById('chart');
          return ChartAreas.layout({
            // Im Ausschnitt nur breiter, nie schmaler: sonst rückt das Chart beim Zoomen hin und her.
            ...(this.zoomRange && margins ? {minLeft: margins.left, minRight: margins.right} : {}),
            areas, height, width: chartEl ? chartEl.clientWidth : 0, measure: width => width,
            axes: axisAreas.map((areaId, i) => ({areaId, labels: [widths[i]]})),
          });
        },
        fitAreas() {
          if (!areaCtx) return;
          const widths = chartInstance.getModel().queryComponents({mainType: 'yAxis'}).map(axis => AxisFit.labelWidth(axis));
          const plan = this.areaLayout(widths);
          const {left, right} = plan;
          areaCtx.margins = {left, right};
          areaCtx.plan = plan;
          // Beim Zoomen ändert sich hier meist nichts, dann ist es nur ein Zeichendurchgang.
          const fitted = [chartInstance.getDom().clientWidth, left, right, ...plan.axes.map(axis => axis.offset), ...this.areaNotes()].join();
          if (areaCtx.fitted === fitted) return;
          areaCtx.fitted = fitted;
          chartInstance.setOption({
            grid: plan.grids.map(({left, right}) => ({left, right})),
            title: this.areaTitles(plan),
            yAxis: plan.axes.map(({offset}) => ({offset})),
          });
        },
        // Hinter dem Namen eines Bereichs steht, wofür ein Balken gerade steht („Σ je 1 Tag“).
        areaNotes() { return ChartTileRender.barNotes(areaCtx.areas, areaCtx.bars); },
        areaTitles(plan) {
          const css = getComputedStyle(document.body);
          const chartEl = document.getElementById('chart');
          const fontSize = Math.round(12 * UI_FONT_SCALE * 10) / 10;
          const fontFamily = css.getPropertyValue('--font-display');
          return ChartAreas.titles({
            areas: areaCtx.areas, plan, notes: this.areaNotes(), width: chartEl ? chartEl.clientWidth : 0, fontSize, fontFamily,
            ink: css.getPropertyValue('--ink').trim(), muted: css.getPropertyValue('--ink-muted').trim(),
            measure: text => echarts.format.getTextRect(text, `600 ${fontSize}px ${fontFamily}`).width,
          });
        },
        // Macht aus der Option eines ungeteilten Charts die mehrerer Bereiche: je Bereich Zeichenfläche, Zeitachse und
        // eigene Y-Achsen. Alle Zeitachsen haben dieselben Grenzen, beschriftet ist nur die unterste.
        applyAreas(option) {
          const {areas, axisAreas, rows} = areaCtx;
          const plan = this.areaLayout(axisAreas.map(() => 50));
          areaCtx.plan = plan;
          const starts = [...rows.values()].filter(list => list.length).map(list => list[0][0]);
          // Der erste Balken eines rollierenden Zeitraums beginnt davor. Bei fester Gruppierung wird er abgeschnitten: „1 Tag“ zöge
          // eine Stunde sonst auf einen Tag auseinander.
          const min = option.xAxis.min;
          const time = {...option.xAxis, min: min == null ? undefined : (this.grouping === 'auto' ? Math.min(min, ...starts) : min)};
          option.grid = plan.grids.map(({left, right, top, height, containLabel}) => ({left, right, top, height, containLabel}));
          option.title = this.areaTitles(plan);
          this._zoomFrom = time.min ?? null;
          option.xAxis = areas.map((_area, i) => {
            const last = i === areas.length - 1;
            return {
              ...time, gridIndex: i, axisLabel: {...time.axisLabel, show: last}, axisTick: {show: last},
              // Unten statt an der Null: negative Balken schöben die Achse sonst mitten in den Bereich.
              axisLine: {onZero: false},
              // snap: false, sonst springt das Fadenkreuz auf den Beginn des nächsten Balkens.
              axisPointer: {show: true, snap: false, label: {show: false}},
            };
          });
          const gaps = this.areaGaps();
          option.yAxis = option.yAxis.map((axis, i) => {
            const {gridIndex, position, offset, splitLine} = plan.axes[i];
            return {
              ...axis, gridIndex, position, offset,
              // Ohne feste Grenzen rundet ECharts selbst; scale: false schließt die Null weiter ein. Der genaue Höchstwert
              // stünde in einem niedrigen Bereich sonst über der letzten runden Zahl. Eine Prozentachse (max: 100) bleibt fest.
              ...(axis.max === 100 ? ChartAreas.PERCENT_AXIS : {min: undefined, max: undefined, ...(gaps[i] ? {boundaryGap: gaps[i]} : {})}),
              splitNumber: ChartAreas.tickCount(plan.grids[gridIndex].height, axis.max === 100),
              splitLine: {...axis.splitLine, show: splitLine},
              axisLabel: {...axis.axisLabel, hideOverlap: true},
              // Die Einheit steht an jeder Beschriftung, darüber ist nur Platz für den Titel.
              name: undefined,
            };
          });
          areaCtx.y = option.yAxis;
          option.axisPointer = {link: [{xAxisIndex: 'all'}]};
        },

        render() {
          // Mehrere Bereiche: Ein offener Tooltip muss vor dem Ersetzen der Option zu sein, sonst greift sein Zeitgeber ins Leere.
          if (areaCtx && chartInstance) chartInstance.dispatchAction({type: 'hideTip'});
          areaCtx = null;
          axisCtx = null;
          this.surplusAxes = 0;
          // Gilt nur für den Zeitverlauf; render-Pfade ohne Schwellen (Kreis, Zeitstrahl, …) lassen ihn leer.
          this.thresholdOutside = '';
          if (!chartInstance) {
            chartInstance = newChartInstance();
            AxisFit.attach(chartInstance);
            // Vorher misst fitAreas() noch mit der Ersatzschrift.
            if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => this.fitAreas());
            this._refine = this.createRefineController();
            chartInstance.on('dataZoom', () => {
              if (areaCtx) { this.followAreaZoom(chartInstance.getModel().getComponent('dataZoom', 0).option); return; }
              const [zoom] = chartInstance.getOption().dataZoom || [];
              this.zoomRange = ChartZoom.visibleWindow(zoom, this._zoomFrom, this._zoomTo);
              // Die Achse beschriftet sich nach der gezeigten Spanne; ein neues Formatter-Objekt zwingt ECharts
              // zum Neuberechnen der Beschriftung, die sonst noch die alte Spanne zeigte.
              chartInstance.setOption({xAxis: {axisLabel: {formatter: v => this.zoomTickLabel(v) ?? this._tickBase(v)}}});
              this.updateThresholdOutside(this._thresholdAxes);
              this._refine.schedule();
              // Zeitstrahl: ein Bildpunkt ist jetzt eine andere Zeitspanne, die Spalten neu bilden (einmal je Bild).
              if (this._timelineActive && !this._tlFrame) {
                this._tlFrame = requestAnimationFrame(() => { this._tlFrame = 0; this.updateTimeline(); });
              }
            });
            // Umschalt + Ziehen: Bereich aufziehen (chart-zoom.js).
            ChartZoom.attachGestures(chartInstance, () => this.zoomAvailable && !areaCtx);
            ChartZoom.keepPageScroll(chartInstance, () => this.zoomAvailable);
            ChartZoom.attachAreaGestures(chartInstance, {
              active: () => !!areaCtx && this.zoomAvailable,
              view: () => ({range: this.zoomRange, from: this._zoomFrom, to: this._zoomTo}),
              select: range => this.zoomAreas(range),
            });
            // Klick auf Balken und Punkte (chart-click.js), beim Anpassen aus.
            ChartClick.attach(chartInstance, {
              series: () => clickSeries,
              // Während des Ladens steht noch das alte Diagramm da, der Zeitraum ist schon der neue.
              enabled: () => !this.editing && !this.loading && !this.loadError,
              span: () => this.shownSpanMs(),
              open: (period, entry, newTab) => this.openEntity(period, entry, newTab),
              pickAll: () => shortTooltip,
              pick: x => { this._pickAt = x; this.updatePick(); this.$nextTick(() => ChartClick.reveal(this.$refs.chartPick)); },
            });
          }
          clickSeries = [];
          // Neu gezeichnet: der angetippte Zeitraum bleibt gewählt, seine Werte kommen aus den neuen Serien.
          if (this._pickAt != null) this.$nextTick(() => this.updatePick());
          // Der Ausschnitt gilt für das Fenster, das gerade gezeichnet wird; setOption(…, true) wirft die
          // dataZoom-Komponente ohnehin weg, hier zieht nur der Chip nach. Der Zeichenpfad setzt den Zoom,
          // wo er einen kennt (nur die allgemeine Zeitachse, s. u.).
          this.zoomRange = null;
          this.zoomAvailable = false;
          this.zoomPointCount = 0;
          this._timelineActive = false;
          // Nachladen beim Zoom gehört zum alten Zeichnen: Kontext, Entprellung und laufende Anfrage verwerfen.
          this._refineCtx = null;
          this._barCtx = null;
          this.refineState = '';
          this.refineBarState = '';
          this.refineAvailable = false;
          this._refine.cancel();
          // Ein noch ausstehendes Neuverdichten gehört zum alten Ausschnitt.
          if (this._tlFrame) { cancelAnimationFrame(this._tlFrame); this._tlFrame = 0; }
          // Name der Anzahl-Linie neben der Dauer folgt dem (umbenennbaren) Namen der Dauer-Serie.
          this.series.forEach(s => {
            if (s.base_entity_id) s.friendly_name = `${this.entityNames[s.base_entity_id] || s.base_name} · ${t('Anzahl')}`;
          });
          document.getElementById('chart').style.touchAction = '';
          if (!this.hasData) { chartInstance.clear(); return; }
          // Nur die Zustands-Balken brauchen mehr Höhe (ein Diagramm je Entität).
          if (!(this.timeline && this.hasState && this.stateMode !== 'timeline')) document.getElementById('chart').style.height = '';
          // Vorjahresvergleich bei range='year' MIT Soll-Entität ODER
          // Laufsumme bekommt einen eigenen Renderpfad wie Donut/Zeitstrahl
          // (siehe timeline/donut-Zweige unten) statt eines weiteren Zweigs
          // in der allgemeinen Zeitachsen-Logik hier — Stacking, Prozent-
          // Normierung, gleitender Durchschnitt und singleBucket setzen alle
          // GENAU EINE Serie je Entität voraus, dieser Pfad macht daraus zwei
          // gleichwertige (aktuelles Jahr + Vorjahr als Balkenpaare statt der
          // gewohnten Schattenlinie), gebucketet auf echte Kalendermonate
          // (monthlyBuckets()) statt der Bucket-Sekunden-Logik unten — genau
          // das braucht auch die Laufsumme (cumulate()), unabhängig von Soll.
          // OHNE beides bleibt "Vorjahr" für JEDEN Zeitraum — auch 'year' —
          // die gewohnte Schattenlinie unten in render().
          // Mehrjahresvergleich ("Langzeit") vor allem anderen. yearsCompareActive
          // verlangt compareMode 'previous' und kann daneben gar nicht wahr
          // sein; die Reihenfolge sichert es zusätzlich ab.
          if (this.multiYearActive) {
            this.renderMultiYear();
            return;
          }
          if (this.yearsCompareActive) {
            this.renderYearsCompare();
            return;
          }
          // Aus den TATSÄCHLICH ANGEZEIGTEN (resamplePoints()-) Punkten
          // ermittelt, nicht aus den rohen Server-Punkten wie
          // computeAutoResolutionLabel(): bei manuell gesetzter Auflösung
          // (medium/coarse) resampelt resamplePoints() clientseitig gröber,
          // die rohen Punkte wären dann feiner als das, was im Tooltip
          // tatsächlich zu sehen ist (z. B. "00:00" statt "Mo, 04.08.2026"
          // bei Tages-Buckets aus stündlichen Rohpunkten). Erst innerhalb der
          // Schleife unten gesetzt (dort liegen die resampelten mainPoints
          // vor), hier nur deklariert.
          let tooltipBucketSeconds = null;
          // Gemeinsamer Werte-Formatter für Tooltip UND "Werte anzeigen"-Labels
          // (data[1]=Wert, data[3]=Einheit, data[4]=Nachkommastellen, data[5]=
          // Dauer-Anzeige) — dieselben Indizes wie beim Aufbau von mainData/
          // compareData unten. noUnit für die Labels über den Balken/Punkten —
          // dort reicht die reine Zahl, die Einheit steht schon an der Y-Achse.
          // data[6] (nur bei 100%-Normierung gesetzt, s. mainData unten) wird
          // hier NICHT gelesen — der Original-Absolutwert erscheint nur im
          // Tooltip, dort eigens angehängt (siehe row() weiter unten).
          const formatPointValue = (data, noUnit) => {
            const [, value, , unit, decimals, isDuration] = data;
            return isDuration ? NumberFormat.fmtDuration(value) : (unit && !noUnit ? `${fmtNum(value, decimals)} ${unit}` : fmtNum(value, decimals));
          };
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

          if (this.timeline && this.hasState && this.stateMode === 'heatmap') {
            this.renderStateHeatmapPanels();
            return;
          }
          if (this.timeline && this.hasState && this.stateMode !== 'timeline') {
            this.renderStateBarPanels();
            return;
          }
          if (this.timeline) {
            this.renderTimelineMulti(fmt);
            return;
          }
          if (this.donut) {
            this.renderDonut();
            return;
          }

          // Auflösung "Voll" (Tag/Woche/Monat/Jahr — RESOLUTION_LABELS[range].
          // full) bucketet den kompletten Zeitraum zu genau EINEM Wert je
          // Entität — ein Ranking-Vergleich, kein Zeitverlauf. Jede Entität
          // bekommt dafür eine EIGENE Kategorie auf der Achse (ihr
          // Anzeigename), statt auf der sonst üblichen Zeit-Achse einen
          // einzelnen, trotz barMaxWidth-Deckelung winzigen Balken exakt auf
          // windowStart zu zeigen. Eine Kategorie-Achse mit einer Kategorie
          // je Entität liest sich außerdem als Ranking natürlicher als
          // mehrere in eine Kategorie gruppierte Balken.
          //
          // "Gestapelt" wirkt hier nur mit eigenen Stapeln: jeder Stapel bekommt eine
          // eigene Kategorie, übrige Entitäten bleiben je eine (Ranking-Vergleich). Ohne
          // Stapel gäbe es zwei widersprüchliche Antworten auf "wie viele Kategorien".
          const singleBucket = this.singleBucket;
          const horizontalActive = singleBucket && this.horizontal;
          // Anzeigename je Entität, in Auswahlreihenfolge — dieselbe Quelle
          // wie die Legende (this.entityNames[entity_id] || friendly_name),
          // damit Kategorie-Beschriftung und Legende nie auseinanderlaufen.
          // Wh- und kWh-Serien teilen sich eine Achse (Kopien in der größten
          // Einheit); die Kennzahlen-Tabelle liest weiter this.series.
          const chartSeries = NumberFormat.harmonizeUnits(this.series);

          // Eine Y-Achse je unterschiedlicher Einheit (wie die Wachstums-Chart auf
          // der Statistik-Seite mit zwei Achsen, hier verallgemeinert auf N) —
          // wechselseitig links/rechts, weitere Achsen pro Seite nach außen versetzt.
          // Schalter-Entitäten im Anzeigemodus "Zeit" (Dauer statt Rohsekunden)
          // bekommen dafür einen eigenen synthetischen Achsen-Schlüssel statt
          // ihrer echten (meist leeren) unit — sonst würden sie sich fälschlich
          // eine Achse mit unitlosen Standard-Entitäten teilen und in Rohsekunden
          // statt als Dauer beschriftet.
          const isDurationSeries = s => this.isDurationSeries(s);
          // Linie mit „Eigene Achse“: Schlüssel mit Entität hinter einem Trennzeichen, die Achse zeigt davon
          // nur die Einheit (Parität mit chart-tile-render.js).
          const ownAxis = s => s.chart_type === 'line' && this.ownAxisOn(s.entity_id);
          // Mit mehreren Bereichen steht hinter einem zweiten Trennzeichen der Bereich: Achsen und Stapel zählen je Bereich.
          const areas = this.drawnAreas();
          const areaIds = new Map(areas.flatMap(area => area.members.map(id => [id, area.id])));
          const areaOf = s => areaIds.get(this.areaOwner(s));
          const areaIndex = s => (areas.length ? areas.findIndex(area => area.id === areaOf(s)) : undefined);
          const unitKey = s => isDurationSeries(s) ? ' duration' : (ownAxis(s) ? `${s.unit}\u0001${s.entity_id}` : s.unit);
          const axisKey = s => areas.length ? `${unitKey(s) ?? ''}\u0002${areaOf(s)}` : unitKey(s);
          const axisUnitText = u => String(u == null ? '' : u).split(/[\u0001\u0002]/)[0];
          const isDurationAxis = u => axisUnitText(u) === ' duration';
          const units = [...new Set(chartSeries.map(axisKey))];
          // Balken-Serien stapeln je Einheit statt in einem globalen "total"-
          // Topf — sonst würden z. B. kWh- und Dauer-Serien auf derselben
          // Achse zusammenaddiert, sobald ein Chart mehrere Einheiten
          // kombiniert (siehe yAxis unten, eine Achse je axisKey).
          // stackedActive/normalizeActive gelten deshalb nicht global,
          // sondern je Achse.
          const stackedActive = this.stackActive;
          // Stapelschlüssel je Serie (Parität zu chart-tile-render.js): ohne Stapel-Einstellung
          // ein Stapel je Achse, mit Stapeln nur die zugeordneten Balken je Stapel; ein Stapel
          // mit nur einer Balken-Serie wirkt wie ein Einzelbalken.
          const stackMembers = (this.stackGroups && this.stackGroups.members) || {};
          const hasStackGroups = Object.keys(stackMembers).length > 0 || (((this.stackGroups && this.stackGroups.groups) || []).length > 0);
          const stackKeys = chartSeries.map(s => {
            if (!stackedActive || s.chart_type !== 'bar') return null;
            if (!hasStackGroups) return 'bar-' + axisKey(s);
            const gid = stackMembers[s.entity_id];
            return gid ? 'bar-' + axisKey(s) + '-' + gid : null;
          });
          // Mit mehreren Bereichen steht ein Balken oft allein: Er ist dann ein Einzelbalken, seine Anteile wären immer 100 %.
          if (hasStackGroups || areas.length) {
            const keyCounts = new Map();
            stackKeys.forEach(k => { if (k) keyCounts.set(k, (keyCounts.get(k) || 0) + 1); });
            stackKeys.forEach((k, i) => { if (k && keyCounts.get(k) < 2) stackKeys[i] = null; });
          }
          const stackNameByKey = new Map();
          chartSeries.forEach((s, i) => {
            if (stackKeys[i] && hasStackGroups) {
              stackNameByKey.set(stackKeys[i], (this.stackGroupList().find(g => g.id === stackMembers[s.entity_id]) || {}).name || t('Stapel'));
            }
          });
          // Kategorie je Serie bei „Voll“: Mitglieder eines Stapels teilen sich eine Kategorie (Name
          // des Stapels), jede übrige Serie hat ihre eigene (Anzeigename wie in der Legende).
          const slotOf = [];
          const slotLabels = [];
          const slotForKey = new Map();
          chartSeries.forEach((s, i) => {
            const key = stackKeys[i];
            if (singleBucket && key) {
              if (!slotForKey.has(key)) { slotForKey.set(key, slotLabels.length); slotLabels.push(stackNameByKey.get(key) || ''); }
              slotOf[i] = slotForKey.get(key);
            } else {
              slotOf[i] = slotLabels.length;
              slotLabels.push(this.entityNames[s.entity_id] || s.friendly_name);
            }
          });
          const normalizeActive = stackedActive && this.normalize;
          // Nur Achsen, auf denen AUSSCHLIESSLICH Balken-Serien liegen, dürfen
          // auf Prozent umgestellt werden — eine mitgezeichnete Linien-Serie
          // derselben Einheit stünde sonst auf derselben 0–100%-Skala, die für
          // die gestapelten Balken gemeint ist, und zeigte ihre eigenen (nicht
          // normierten) Werte dadurch verzerrt.
          const barOnlyAxis = new Set(
            units.filter(u => chartSeries.every((s, i) => axisKey(s) !== u || (s.chart_type === 'bar' && stackKeys[i])))
          );
          // Trägt eine Achse neben gestapelten Balken auch Balken ohne Stapel oder Linien, bleibt sie absolut
          // ("Balkenhöhe nach der Summe"): die Segmente zeigen ihren Anteil in %, die Summe steht über dem Balken.
          const shareAxis = new Set(normalizeActive
            ? units.filter(u => !barOnlyAxis.has(u) && chartSeries.some((s, i) => axisKey(s) === u && s.chart_type === 'bar' && stackKeys[i]))
            : []);
          // Achsen mit MINDESTENS einer Balken-Serie (nicht nur reine
          // Balken-Achsen wie barOnlyAxis oben) dürfen "Dynamische Y-Achse"
          // nie übernehmen — sonst startet die Achse nicht bei 0 und
          // Balkenhöhen wirken optisch verzerrt (ein Balken, der nur "ein
          // bisschen kürzer" aussieht, kann bei einer bei 60 statt 0
          // beginnenden Achse tatsächlich nur ein Zehntel des Werts sein).
          // Dieselbe Regel gilt bereits für Dashboard-Kacheln
          // (dashboard-tiles.js, axisHasBar) und Einzel-Entitäts-Charts
          // (entity_detail.js, chartType !== 'bar') — hier bisher gefehlt.
          const axisHasBar = new Set(
            units.filter(u => chartSeries.some(s => axisKey(s) === u && s.chart_type === 'bar'))
          );
          // Resampelte Punkte je Serie einmal vorab berechnen (statt weiter
          // unten im Haupt-Loop) — die Prozent-Normierung braucht die Werte
          // ALLER Serien einer Achse zum selben Bucket-Zeitpunkt, bevor die
          // erste Serie fertig gebaut werden kann.
          const grouping = this.grouping;
          // Eine Anzahl kommt je Abschnitt des Schalters, auch wenn sie sonst ein Zähler ist.
          const resolutionOf = s => (grouping === 'auto' ? barResolution(this.range, this.resolutionPreset, s.source_type || s.aggregation_type)
            : {step: ChartAreas.stepOf(grouping), preset: 'auto'});
          const areaBarStep = s => (areas.length && s.chart_type === 'bar' ? resolutionOf(s) : null);
          const preparedPoints = chartSeries.map(s => resamplePoints(
            s.points, this.range, (areaBarStep(s) || {preset: this.resolutionPreset}).preset, s.aggregation_type, this.windowStart
          ));
          // ts -> Summe je Achse, nur für tatsächlich normierte reine
          // Balken-Achsen.
          const axisTotals = new Map();
          // Stapel auf einer absoluten Achse (shareAxis): ihre Summen beschriften nur, die Höhe bleibt.
          const shareTotals = new Map();
          // Mit mehreren Bereichen rechnet ChartAreas.barLayout() die Anteile, und zwar aus den gezeigten Serien.
          if (normalizeActive && !areas.length) {
            chartSeries.forEach((s, i) => {
              const u = axisKey(s);
              if (!stackKeys[i] || s.chart_type !== 'bar' || !(barOnlyAxis.has(u) || shareAxis.has(u))) return;
              if (!axisTotals.has(stackKeys[i])) axisTotals.set(stackKeys[i], new Map());
              if (shareAxis.has(u)) shareTotals.set(stackKeys[i], axisTotals.get(stackKeys[i]));
              const totals = axisTotals.get(stackKeys[i]);
              preparedPoints[i].forEach(p => totals.set(p.ts, (totals.get(p.ts) || 0) + p.value));
            });
          }
          // Eine Achse kann mehrere Entitäten mit gleicher Einheit aber
          // unterschiedlicher Nachkommastellen-Einstellung bündeln — dann gilt
          // die "strengste" (kleinste) Rundung aller beteiligten Entitäten, damit
          // kein Wert unpassend abgeschnitten wirkt.
          const unitDecimals = new Map();
          chartSeries.forEach(s => {
            const d = this.effectiveDecimals(s);
            if (d == null) return;
            const current = unitDecimals.get(axisKey(s));
            if (current == null || d < current) unitDecimals.set(axisKey(s), d);
          });
          // singleBucket erzwingt eine bei 0 startende Y-Achse, unabhängig
          // vom gespeicherten Schalter-Zustand — bei einem bereits vor
          // diesem Fix gespeicherten Chart könnte sonst weiterhin
          // dynamic_y_axis:true UND resolution_preset:"full" gemeinsam
          // vorliegen (siehe onResolutionChange()/Optionen-Menü, die das nur
          // clientseitig ab jetzt verhindern).
          const dynamicYAxis = this.dynamicYAxis && !singleBucket;
          // Abstand der Achsen nach der Breite ihrer Beschriftung (Zahl samt Einheit, am größten Wert der Achse
          // geschätzt): Eine feste Schrittweite ließ Achsen mit „2,756 kWh“ unter die der Nachbarachse laufen.
          const axisMaxAbs = new Map();
          chartSeries.forEach((s, i) => {
            const peak = Math.max(0, ...preparedPoints[i].map(p => Math.abs(p.value)).filter(Number.isFinite));
            axisMaxAbs.set(axisKey(s), Math.max(axisMaxAbs.get(axisKey(s)) || 0, peak));
          });
          const axisWidths = units.map(u => {
            const text = isDurationAxis(u) ? '00:00:00' : (normalizeActive && barOnlyAxis.has(u) ? '100 %' : `${fmtNum(axisMaxAbs.get(u) || 0, unitDecimals.get(u))} ${axisUnitText(u)}`);
            return Math.max(55, Math.round(text.length * 7.5 + 22));
          });
          const axisOffset = i => { let sum = 0; for (let j = i - 2; j >= 0; j -= 2) sum += axisWidths[j]; return sum; };
          const sideAxes = side => units.map((_u, i) => i).filter(i => (i % 2 === 0) === (side === 'left'));
          const sideWidth = side => sideAxes(side).reduce((sum, i) => sum + axisWidths[i], 0);
          // Mehrere Achsen auf einer Seite: AxisFit misst nur eine je Seite, containLabel schneidet die äußere ab;
          // dann gilt der geschätzte Platz aller Achsen der Seite als Rand.
          const multiAxisSide = sideAxes('left').length > 1 || sideAxes('right').length > 1;
          const yAxis = units.map((u, i) => {
            const decimals = unitDecimals.get(u);
            const isDuration = isDurationAxis(u);
            // Prozent-Achse (100%-Normierung, Optionen-Menü "Anteile (%)") —
            // immer fest 0–100, unabhängig von "Dynamische Y-Achse": eine
            // Anteils-Achse, die nicht bei 0 beginnt oder über 100 hinausgeht,
            // würde die Prozentwerte selbst verzerrt darstellen.
            const isPercentAxis = normalizeActive && barOnlyAxis.has(u);
            // Eine Anzahl beginnt immer bei 0: ein Ausschnitt von 1 bis 2 ließe aus einer Einschaltung eine Grundlinie werden.
            const isCountAxis = chartSeries.some(s => s.source_type && axisKey(s) === u);
            const axisDynamic = dynamicYAxis && !axisHasBar.has(u) && !isCountAxis;
            const unitText = axisUnitText(u);
            // Eigene Achse einer Linie: Beschriftung in der Serienfarbe.
            const ownSeries = chartSeries.find(s => ownAxis(s) && axisKey(s) === u);
            const axisInk = ownSeries ? this.colorFor(ownSeries.entity_id) : undefined;
            return {
              type: 'value',
              name: isPercentAxis ? t('Anteil') : (isDuration ? t('Dauer') : (unitText || undefined)),
              nameTextStyle: axisInk ? {color: axisInk} : undefined,
              nameLocation: 'end',
              position: i % 2 === 0 ? 'left' : 'right',
              offset: axisOffset(i),
              min: isPercentAxis ? 0 : (axisDynamic ? undefined : value => Math.min(0, value.min)),
              max: isPercentAxis ? 100 : (axisDynamic ? undefined : value => Math.max(0, value.max)),
              // ECharts erzwingt bei einer value-Achse standardmäßig (scale:
              // false) IMMER die Einbindung der Null, auch wenn min/max
              // undefined sind — ohne scale:true hätte "Dynamische Y-Achse"
              // also keine sichtbare Wirkung gegenüber der festen Variante.
              scale: isPercentAxis ? false : axisDynamic,
              // Achse der Einschaltungen: nur ganze Zahlen als Teilung.
              ...(isCountAxis ? {minInterval: 1} : {}),
              axisLabel: {color: axisInk, formatter: v => isPercentAxis ? `${fmtNum(v, 0)} %` : (isDuration ? NumberFormat.fmtDuration(v) : (unitText ? `${fmtNum(v, decimals)} ${unitText}` : fmtNum(v, decimals)))},
              // Gitterlinien nur von der ersten Achse und gestrichelt in Rahmenfarbe wie in der Dashboard-
              // Kachel: ECharts' Standard zeichnet je Achse eine durchgezogene helle Linie, bei zwei Achsen
              // (andere Teilung) lag ein zweites Gitter darüber und die Skala war nicht mehr ablesbar.
              splitLine: {show: i === 0, lineStyle: {color: getComputedStyle(document.body).getPropertyValue('--border').trim() || '#ccc', type: 'dashed'}},
            };
          });
          // "Ausrichtung: Horizontal" tauscht Kategorie- und Werte-Achse —
          // dieselben Werte-Achsen-Konfigurationen wie yAxis oben (inklusive
          // Prozent-Achse, Dauer, Dynamische Y-Achse), nur mit xAxis-
          // typischen Positionen (oben/unten statt links/rechts). Bewusst
          // ein reines position-Remapping statt einer zweiten, eigenen
          // Achsen-Berechnung — sonst müssten Prozent-/Dauer-/Dynamische-
          // Y-Achse-Logik an zwei Stellen synchron gehalten werden.
          const xAxisForHorizontal = horizontalActive
            ? yAxis.map((axis, i) => ({...axis, position: i % 2 === 0 ? 'bottom' : 'top'}))
            : null;
          // Kategorie-Achse für singleBucket — Entitätsnamen statt Zeit-
          // Ticks. rotate/width nur relevant, wenn sie tatsächlich als
          // x-Achse dient (vertikale Balken): horizontal liest sich die
          // volle Beschriftung ohnehin unrotiert von links nach rechts
          // (s. yAxis unten), rotate:0 dort ist deshalb kein Sonderfall,
          // sondern derselbe Ausdruck wie für die x-Achsen-Rolle.
          const categoryAxisObj = singleBucket ? {
            type: 'category',
            data: slotLabels,
            axisTick: {show: false},
            // Ohne dies versucht ECharts (Default: onZero:true), die Achsen-
            // Linie an der Y-Position von y=0 auszurichten — bei aktiver
            // "Dynamischer Y-Achse" (Y-Achse startet dann NICHT bei 0,
            // sondern knapp unter dem kleinsten Wert) landet diese
            // Ausrichtung mitten in den Balken statt am unteren Rand, sie
            // wirken dadurch "versenkt". false verankert die Achse immer
            // am unteren/linken Diagrammrand, unabhängig vom Werte-Minimum.
            axisLine: {onZero: false},
            axisLabel: {
              color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
              width: horizontalActive ? 190 : 90,
              overflow: 'truncate',
              rotate: horizontalActive ? 0 : 28,
            },
          } : null;
          // Ab der neunten Serie wiederholt sich die Palette: Eine schon vergebene Farbe wird im selben Bereich gestrichelt.
          const dashed = ChartAreas.dashed(this.filledAreas, this.selectedEntityIds, PALETTE.length, id => this.colorFor(id), id => !!this.seriesColors[id]);
          // Feste Farbe je Entität (statt ECharts' Auto-Zuordnung) — nur so lässt
          // sich bei aktivem Vergleich die Vorperiode-Serie einer Entität optisch
          // eindeutig ihrer Hauptserie zuordnen (dieselbe Farbe, nur blasser +
          // gestrichelt), auch wenn mehrere Entitäten gleichzeitig überlagert sind.
          // Balken statt Linie für Zähler/Schalter — dieselbe Regel wie auf der
          // Entität-eigenen Chart-Seite (entity_detail.html, DEFAULT_CHART_TYPE):
          // Zähler zeigen Bucket-Summen, ein Schalter eine Einschaltdauer je
          // Bucket — beides liest sich als Balken natürlicher als als Linie.
          const echartsSeries = [];
          // Klick öffnet den Zeitraum: Kennwerte je Haupt- und Vergleichsserie, die Daten kommen nach dem Auffüllen dazu.
          const clickable = [];
          const windowMs = (this.periodEnd ?? this.windowEnd) * 1000 - this.windowStart * 1000;
          const barSeconds = grouping !== 'auto' ? ChartAreas.stepSeconds(ChartAreas.stepOf(grouping)) : Math.max(PeriodJump.barSeconds(this.range), (RESOLUTION_SECONDS[this.range] || {})[this.resolutionPreset] || 0);
          const clickText = row => formatPointValue(row[6] != null ? [row[0], row[6], row[2], row[7], row[8], false] : row);
          const clickEntry = (s, line, name, color, startSeconds) => ({
            index: echartsSeries.length, entityId: s.entity_id, name, color, line, full: singleBucket,
            entityName: this.entityNames[s.base_entity_id || s.entity_id] || s.base_name || s.friendly_name,
            // Die Anzahl der Einschaltungen (source_type) gilt je Zeitfenster wie ein Balken.
            bucket: !line || !!s.source_type || singleBucket, seconds: barSeconds, end: startSeconds * 1000 + windowMs,
            text: clickText, visible: () => !this.legendHiddenIds.includes(s.entity_id),
            ...(areas.length ? {area: areaIndex(s), ...(!line || s.source_type ? {slot: barSlot(s, startSeconds)} : {})} : {}),
          });
          // Mit mehreren Bereichen deckt ein Balken seinen Zeitabschnitt ab, die Anzahl eines Schalters gilt für denselben.
          // fineSteps: Schrittweite der beim Zoom nachgeladenen Balken je Serie und Beginn.
          const fineSteps = new Map();
          const barSlot = (s, origin) => {
            const span = ChartAreas.pointSpanner({step: resolutionOf(s).step, origin});
            return row => {
              const ts = row[2] / 1000;
              return span({ts, step: (fineSteps.get(s.entity_id) || new Map()).get(ts)}).map(edge => edge * 1000);
            };
          };
          // Linien- und Balken-Serien, deren Tooltip-Zeile auch dann erscheint,
          // wenn die Serie am Cursor keinen eigenen Punkt hat (tooltip-hold.js).
          const holdSeries = [];
          // Serien, die beim Zoom feiner nachgeladen werden dürfen (s. u.).
          const refineSeries = [];
          const refineBars = [];
          const refineBase = grouping === 'auto' && !singleBucket && !horizontalActive && !this.raw && !this.timeline && !this.compare
            && !this.showValues && this.resolutionPreset === 'auto' && ['hour', 'day', 'week', 'month'].includes(this.range);
          // Schwellen (ROADMAP 1.80): „Kurve einfärben“ je Serie ein visualMap-Eintrag; thresholdAxes merkt sich,
          // welche Schwellen auf welcher Achse liegen, für den Hinweis „außerhalb des sichtbaren Bereichs“.
          const visualMaps = [];
          const thresholdAxes = [];
          // Balken der Bereiche, siehe layoutAreaBars().
          const areaBars = [];
          // Zahlen an diesen Balken, undefined ohne. Bei Anteilen (%) der Anteil, sehr schmale Segmente bleiben auch hier ohne.
          const areaBarLabel = (s, {stacked, share, pale}) => {
            if (!this.showValues && share !== 'label') return undefined;
            const css = getComputedStyle(document.body);
            const fontSize = Math.round(10.5 * UI_FONT_SCALE * 10) / 10;
            const fontFamily = css.getPropertyValue('--font-mono');
            const valueText = value => formatPointValue([0, value, 0, s.unit, this.effectiveDecimals(s), isDurationSeries(s)], true);
            return {
              stacked, pale, outline: share === 'label', fontSize, fontFamily, color: css.getPropertyValue('--ink-muted').trim(),
              text: row => (!share ? valueText(row[4]) : Math.abs(row[7]) < 4 ? '' : `${fmtNum(row[7], 0)} %`), sum: share === 'label' ? valueText : undefined,
              measure: text => echarts.format.getTextRect(text, `${fontSize}px ${fontFamily}`).width,
            };
          };
          const areaBarSeries = label => ({
            type: 'custom', name: undefined, stack: undefined, label: undefined, clip: true, emphasis: {disabled: true},
            renderItem: label ? ChartAreas.barRenderer(label) : ChartAreas.renderBar, encode: {x: [0, 1], y: [2, 3], tooltip: 4},
          });
          // Für legend.selected unten — nur die Hauptserie ist über die
          // eigene Legende (siehe HTML-Template) umschaltbar; Vergleichs-
          // Nebenserie und gleitender Ø folgen ihr (addCompanion()).
          const legendSelected = {};
          legendCompanions = {};
          const addCompanion = (owner, name) => {
            (legendCompanions[owner] ||= []).push(name);
            legendSelected[name] = legendSelected[owner];
          };
          // Vorperiode/Vorjahr gestapelter Balken: je Stapel ein eigener, blasser Stapel daneben
          // ('<Stapelschlüssel>-cmp') mit denselben Segmenten und derselben Reihenfolge. Bei
          // Anteilen (%) wird der Vergleichsstapel auf seine eigene Summe normiert.
          const compareShiftMs = s => ((s.compare_window_start != null && this.windowStart != null)
            ? (this.windowStart - s.compare_window_start) * 1000 : 0);
          const compareResampled = s => resamplePoints(
            s.compare_points, this.range, (areaBarStep(s) || {preset: this.resolutionPreset}).preset, s.aggregation_type, s.compare_window_start
          );
          const compareStackKey = (s, i) => (this.compare && stackKeys[i] && s.chart_type === 'bar' && s.compare_points && s.compare_points.length)
            ? stackKeys[i] + '-cmp' : null;
          const compareTotals = new Map();
          const lastCompareIndex = new Map();
          chartSeries.forEach((s, i) => {
            const key = compareStackKey(s, i);
            if (!key) return;
            lastCompareIndex.set(key, i);
            if (!normalizeActive || !barOnlyAxis.has(axisKey(s))) return;
            if (!compareTotals.has(key)) compareTotals.set(key, new Map());
            const totals = compareTotals.get(key);
            const points = compareResampled(s);
            const {toAxis} = window.ServerTime.compareShifter(points, this.windowStart, s.compare_window_start);
            points.forEach(p => { const x = toAxis(p.ts); totals.set(x, (totals.get(x) || 0) + p.value); });
          });
          chartSeries.forEach((s, i) => {
            const color = this.colorFor(s.entity_id);
            // chart_type kommt vom Server (query.py: "bar" für Zähler/Schalter,
            // sonst "line", im Raw-Modus immer "line") statt hier redundant aus
            // aggregation_type neu abgeleitet zu werden — sonst würde z. B. ein
            // Zähler im Raw-Modus fälschlich weiter als Balken gerendert, obwohl
            // der Server für Rohwerte (ungebuckelte Einzelmesswerte) immer Linie
            // liefert.
            const chartType = s.chart_type;
            const seriesDecimals = this.effectiveDecimals(s);
            const displayName = this.entityNames[s.entity_id] || s.friendly_name;
            legendSelected[displayName] = !this.legendHiddenIds.includes(s.entity_id);
            const mainPoints = preparedPoints[i];
            if (tooltipBucketSeconds == null) {
              tooltipBucketSeconds = detectResolutionSeconds(mainPoints);
            } else if (areas.length) {
              // Ein gemeinsamer Tooltip für alle Bereiche: die feinste Serie bestimmt, wie genau er die Zeit nennt.
              tooltipBucketSeconds = Math.min(tooltipBucketSeconds, detectResolutionSeconds(mainPoints) ?? Infinity);
            }
            // 100%-Normierung (Optionen-Menü, "Anteile (%)") nur auf reinen
            // Balken-Achsen (barOnlyAxis, s. o.) und nur für Balken-Serien —
            // eine überlagerte Linie derselben Einheit bliebe unverändert in
            // Absolutwerten (axisNormalized bleibt dann false für sie, weil
            // ihre Achse nicht in barOnlyAxis steht).
            const axisNormalized = normalizeActive && !!stackKeys[i] && barOnlyAxis.has(axisKey(s));
            // Bei singleBucket (Kategorie-Achse, s. o.) ist die X-Position die
            // EIGENE Kategorie dieser Entität (ihre Position in chartSeries,
            // s. slotOf) statt eines Zeitstempels — der Halte-Punkt
            // bis windowEnd (nächster Block) ergibt bei einer einzelnen
            // Kategorie je Entität ohnehin keinen Sinn und entfällt deshalb
            // hier.
            const shareStack = normalizeActive && !!stackKeys[i] && shareAxis.has(axisKey(s));
            const mainData = mainPoints.map(p => {
              if (shareStack && !areas.length) {
                // Höhe bleibt absolut; Feld 9 trägt den Anteil am Stapel für Beschriftung und Tooltip.
                const total = axisTotals.get(stackKeys[i]).get(p.ts) || 0;
                return [singleBucket ? slotOf[i] : p.ts * 1000, p.value, p.ts * 1000, s.unit, seriesDecimals, isDurationSeries(s), null, null, null, total ? (p.value / total) * 100 : 0];
              }
              if (!axisNormalized || areas.length) return [singleBucket ? slotOf[i] : p.ts * 1000, p.value, p.ts * 1000, s.unit, seriesDecimals, isDurationSeries(s)];
              // Felder 7–9: Originalwert/-einheit/-Nachkommastellen, nur für
              // den Tooltip (formatPointValue() liest sie nicht, siehe dort)
              // — sonst verliert der Tooltip genau die Zahl, die die
              // Normierung aus dem Balken selbst entfernt.
              const total = axisTotals.get(stackKeys[i]).get(p.ts) || 0;
              const pct = total ? (p.value / total) * 100 : 0;
              return [singleBucket ? slotOf[i] : p.ts * 1000, pct, p.ts * 1000, '%', 0, false, p.value, s.unit, seriesDecimals];
            });
            // Kein Haltepunkt bis zum Fensterende bei der Anzahl (source_type): sie gilt nur je Zeitfenster.
            if (!singleBucket && chartType === 'line' && !s.source_type && mainData.length && this.windowEnd != null
                && mainData[mainData.length - 1][0] < this.windowEnd * 1000) {
              const last = mainData[mainData.length - 1];
              mainData.push([this.windowEnd * 1000, last[1], last[2], last[3], last[4], last[5]]);
            }
            // Gestapelt nur für Balken-Serien und je Achse ein eigener Stapel-
            // Schlüssel (nicht ein globales "total") — sonst würden Serien
            // unterschiedlicher Einheit (z. B. kWh und Dauer) fälschlich in
            // denselben Balken aufsummiert, sobald ein Chart mehrere Achsen
            // kombiniert.
            const isStackedBar = !!stackKeys[i];
            const unitIndex = units.indexOf(axisKey(s));
            // Gleitender Durchschnitt (Optionen-Menü, "Durchschnittslinie" →
            // "Gleitend") nur für Linien-Serien — bei einer Balken-Serie
            // (Bucket-SUMME) ergäbe ein "gleitender Durchschnitt der Summen"
            // keine klar lesbare Aussage, deshalb dort schlicht keine
            // Zusatzlinie statt einer verwirrenden.
            const showRollingAverage = this.averageLine && !isStackedBar && (this.averageStyle === 'rolling' || this.averageStyle === 'rolling_only')
              && chartType === 'line' && mainPoints.length >= 3;
            // „Nur gleitend“: die Rohlinie bleibt für den Tooltip in den Daten, wird aber nicht gezeichnet.
            const rollingOnly = showRollingAverage && this.averageStyle === 'rolling_only';
            const main = {
              // Feste Kennung, damit das Nachladen beim Zoom nur die Daten dieser Serie ersetzen kann.
              id: 'm:' + s.entity_id,
              name: displayName,
              type: chartType,
              // Horizontal tauschen Kategorie- und Werte-Achse die Plätze
              // (s. xAxisForHorizontal oben) — die Serie muss dann ihre
              // Werte-Achse über xAxisIndex ansprechen und die (einzige)
              // Kategorie-Achse über yAxisIndex:0, statt umgekehrt.
              xAxisIndex: horizontalActive ? unitIndex : areaIndex(s),
              yAxisIndex: horizontalActive ? 0 : unitIndex,
              data: mainData,
              // mainData bleibt IMMER [Kategorie-Index, Wert, ...] — ohne
              // encode würde ECharts das Tupel positionell als [x, y]
              // lesen, was bei getauschten Achsen (horizontalActive) die
              // Kategorie als Werte-Achsen-Position UND den Wert als
              // Kategorie-Index missverstehen würde (Balken verschwinden,
              // Werte-Achse skaliert auf die Kategorie-Indizes 0/1/2 statt
              // auf die echten Werte — so gefunden). encode sagt ECharts
              // stattdessen explizit, welche Tupel-Position zu welcher
              // Achse gehört, unabhängig von deren Reihenfolge im Array —
              // Tooltip/Label-Formatter lesen ohnehin per festem Index
              // (data[1]=Wert), bleiben also unverändert korrekt.
              encode: horizontalActive ? {x: 1, y: 0} : undefined,
              stack: stackKeys[i] || undefined,
              // Bei aktiver Trendlinie tritt die rohe (verrauschte) Kurve
              // zurück, bleibt aber sichtbar — die Trendlinie ist die
              // Ergänzung, nicht der Ersatz.
              lineStyle: {width: 1.5, color, opacity: rollingOnly ? 0 : (showRollingAverage ? 0.45 : 1), ...(dashed.has(s.entity_id) ? {type: 'dashed'} : {})},
              itemStyle: {color},
              // "Werte anzeigen" (Optionen-Menü) — Zahl direkt über jedem Balken/
              // Punkt, zusätzlich zum Tooltip. Die Vergleichs-Nebenserie (siehe
              // cmp weiter unten) bekommt sie nur bei Balken und nur, wenn die
              // Zahlen nebeneinander passen (NumberFormat.fitCompareLabels()).
              // Gestapelt liegt das Label INNERHALB des Segments (weiß) statt
              // darüber — "darüber" wäre bei gestapelten Segmenten meist ein
              // fremdes Segment oder Whitespace, nicht das eigene.
              label: {
                show: this.showValues || shareStack,
                position: isStackedBar ? 'inside' : (horizontalActive ? 'right' : 'top'),
                fontSize: Math.round(10.5 * UI_FONT_SCALE * 10) / 10,
                color: isStackedBar ? '#fff' : getComputedStyle(document.body).getPropertyValue('--ink-muted'),
                // Schmale Balken: die Zahl ragt über den Rand, die Umrandung in der Segmentfarbe hält sie lesbar.
                textBorderColor: shareStack ? color : undefined,
                textBorderWidth: shareStack ? 2 : 0,
                // Anteil am Stapel; sehr schmale Segmente bleiben ohne Zahl, sie passt nicht hinein.
                formatter: params => params.data[9] != null
                  ? (params.data[9] < 4 ? '' : `${fmtNum(params.data[9], 0)} %`)
                  // Balken mit genau 0 bleiben ohne Zahl, siehe chart-tile-render.js.
                  : chartType === 'bar' && params.data[1] === 0 ? '' : formatPointValue(params.data, true),
              },
              // Deckelt die Balkenbreite auf einer Zeit-Achse — ohne diese
              // fehlt ECharts bei sehr wenigen Punkten (z. B. "Jahr" einer
              // gerade erst begonnenen Entität, ein einziger Balken) der
              // Bezugspunkt für eine sinnvolle Auto-Breite, wodurch der Balken
              // einen Großteil der (bewusst bis zum Fensterende reichenden)
              // Achse einnehmen kann. Bei vielen Balken liegt die Auto-Breite
              // ohnehin längst unter dem Limit. Gilt jetzt auch für
              // singleBucket: seit jede Entität ihre eigene Kategorie hat
              // (statt mehrerer Balken in einer gemeinsamen Kategorie), ist
              // das genau der Normalfall eines Kategorie-Achsen-Balkens, kein
              // Sonderfall mehr.
              barMaxWidth: 48,
              // Ein Balken auf einer Zeit-Achse (kein boundaryGap, s. o.)
              // sitzt mit seiner Mitte GENAU auf dem Bucket-Zeitstempel —
              // beim ersten/letzten Bucket liegt die Hälfte der Balkenbreite
              // dadurch zwangsläufig knapp jenseits von min/max und würde
              // ohne dies hart am Diagrammrand abgeschnitten wirken. Bei
              // singleBucket (echte Kategorie-Achse mit eigener Bandbreite je
              // Kategorie, kein boundaryGap-Sonderfall) besteht dieses
              // Problem nicht.
              clip: singleBucket ? undefined : chartType !== 'bar',
            };
            if (chartType === 'line') {
              // Die Anzahl der Einschaltungen (source_type) sind ganze Zahlen je Zeitfenster: Punkte statt Glättung und
              // Fläche, sonst läuft die Kurve zwischen die Werte.
              main.smooth = !s.source_type;
              // symbol nie explizit auf undefined setzen (nur weglassen oder auf
              // 'none') — siehe entity_detail.html, ECharts' interne Options-
              // Normalisierung stürzt sonst ab.
              if (!this.showPoints && !s.source_type) main.symbol = 'none';
              // Dezente Füllfläche unter der Linie (Optionen-Menü, "Fläche") —
              // dieselbe Opacity wie auf der Dashboard-Kachel (dashboard-
              // tiles.js), damit ein angeheftetes Chart nicht anders aussieht
              // als auf seiner eigenen Seite.
              // „Fläche“ je Serie gilt unabhängig davon und ist kräftiger, sonst wäre sie daneben nicht zu erkennen.
              const filled = this.kindValue(s.entity_id) === 'area';
              if ((filled || this.areaFill) && !rollingOnly && !s.source_type) main.areaStyle = {color, opacity: filled ? 0.2 : 0.08};
              if (rollingOnly) main.symbol = 'none';
            }
            // Durchschnittslinie (Optionen-Menü, "Darstellung") — je Serie eine,
            // in deren eigener Farbe und auf deren eigener y-Achse
            // (yAxisIndex oben), sonst läge die Linie einer °C-Serie auf der
            // kWh-Skala.
            //
            // Gerechnet wird über mainPoints, also über das, was TATSÄCHLICH
            // gezeichnet wird — nicht über s.points wie die Legende. Bei
            // gewählter Auflösung fasst resamplePoints() Zähler und Schalter
            // per SUMME zusammen (Standard-Entitäten per Mittelwert); der
            // Durchschnitt der Rohpunkte läge dort um den Faktor der
            // Bucketbreite unter den gezeichneten Balken, die Linie klebte
            // sichtbar an der Nulllinie. Legende und Linie können dadurch bei
            // Zählern mit gewählter Auflösung verschiedene Zahlen nennen — sie
            // beantworten dann auch verschiedene Fragen.
            // Entschieden: im gestapelten Modus keine Durchschnittslinie —
            // eine Serie beginnt darin nicht mehr bei 0, ihr Durchschnitt
            // läge mitten in einem fremden Segment und würde als
            // Segmentgrenze missverstanden statt als Mittelwert erkannt
            // (siehe :disabled an der Menü-Zeile in chart_editor.html).
            const durchschnitt = this.averageLine && !isStackedBar && this.averageStyle === 'flat'
              ? averageOf(mainPoints.map(p => p.value))
              : null;
            const averageText = value => `Ø ${fmtNum(value, seriesDecimals)}${s.unit ? ' ' + s.unit : ''}`;
            if (durchschnitt !== null) {
              main.markLine = {
                silent: true,
                symbol: 'none',
                lineStyle: {color, type: 'dashed', width: 1},
                label: {
                  position: 'insideEndTop',
                  fontSize: Math.round(10.5 * UI_FONT_SCALE * 10) / 10,
                  color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
                  formatter: () => averageText(durchschnitt),
                },
                // Horizontal ist die Werte-Achse die x-Achse (s. o.) — der
                // Durchschnitt liegt dann bei einem x-, nicht y-Wert.
                data: [horizontalActive ? {xAxis: durchschnitt} : {yAxis: durchschnitt}],
              };
            }
            // Schwellen je Serie (ROADMAP 1.80, saved_charts.thresholds): Linien mit Beschriftung, Bänder, „Kurve
            // einfärben“ — dieselbe Funktion wie Kachel und Karte (chart-tile-render.js). Nicht bei Anteilen (%).
            if (ChartTileRender.thresholdsAllowed(s, this.timeline) && !shareStack && !axisNormalized) {
              const decor = ChartTileRender.thresholdDecor(this.thresholds[s.entity_id], {
                unit: s.unit, decimals: seriesDecimals, factor: s.unit_factor, horizontal: horizontalActive,
                labels: true, stacked: isStackedBar, surface: getComputedStyle(document.body).getPropertyValue('--surface').trim(),
              });
              ChartTileRender.applyThresholds(main, decor, echartsSeries.length, visualMaps, areas.length && chartType === 'bar' ? 4 : 1);
              if (decor && decor.lines.length && !this.hiddenEntityIds.includes(s.entity_id)) {
                thresholdAxes.push({axisIndex: unitIndex, horizontal: horizontalActive, values: decor.lines.map(l => l[horizontalActive ? 'xAxis' : 'yAxis'])});
              }
            }
            if (!singleBucket && !horizontalActive) {
              const holdEntry = {seriesIndex: echartsSeries.length, name: displayName, color, data: mainData, bucket: chartType === 'bar', axis: unitIndex, entityId: s.entity_id};
              holdSeries.push(holdEntry);
              // Feinere Werte beim Hineinzoomen: nur für gruppierte Messwert-Linien, nie für Zähler, Schalter, Anzahl,
              // Stapel, Rohwerte (schon fein), Vergleich, „Werte anzeigen“ oder eine gewählte Auflösung.
              if (refineBase && chartType === 'line' && !s.source_type && s.aggregation_type === 'standard' && !isStackedBar) {
                refineSeries.push({
                  id: 'm:' + s.entity_id, entityId: s.entity_id, coarse: mainData.slice(), holdEntry,
                  bucketSeconds: detectResolutionSeconds(mainPoints), unit: s.unit, factor: s.unit_factor || 1,
                  decimals: seriesDecimals, isDuration: isDurationSeries(s), refined: false,
                  mapRow: p => (p.value == null || !Number.isFinite(p.value)) ? null
                    : [p.ts * 1000, p.value * (s.unit_factor || 1), p.ts * 1000, s.unit, seriesDecimals, isDurationSeries(s)],
                });
              }
            }
            // „Nur gleitend“ zeichnet die Linie nicht, dort gibt es nichts zu treffen.
            if (!rollingOnly) {
              main.triggerLineEvent = chartType === 'line';
              clickable.push({...clickEntry(s, chartType === 'line', displayName, color, this.windowStart), id: main.id});
            }
            if (areas.length && chartType === 'bar') {
              const {step} = areaBarStep(s);
              const share = axisNormalized ? 'axis' : shareStack ? 'label' : undefined;
              const label = areaBarLabel(s, {stacked: isStackedBar, share});
              const bar = {
                axis: unitIndex, label,
                index: echartsSeries.length, id: main.id, entityId: s.entity_id, stackKey: stackKeys[i], step, mean: s.aggregation_type === 'standard',
                item: {areaId: areaOf(s), points: mainPoints, step, origin: this.windowStart, share},
              };
              areaBars.push(bar);
              // Feinere Balken beim Hineinzoomen: ChartAreas.barStep() wählt die Stufe, bei fester Gruppierung wechselt sie nie.
              if (grouping === 'auto' && !this.compare && !this.showValues && this.resolutionPreset === 'auto' && ChartAreas.barStep(ChartZoom.minSpan, step, false)) {
                const holdEntry = holdSeries[holdSeries.length - 1];
                const slot = barSlot(s, this.windowStart);
                // Hinter dem Durchschnitt stehen die Schwellen, sie bleiben.
                const otherLines = durchschnitt !== null ? main.markLine.data.slice(1) : [];
                refineBars.push({
                  id: main.id, entityId: s.entity_id, coarse: mainPoints, step, origin: this.windowStart, stackKey: stackKeys[i], factor: s.unit_factor || 1,
                  show: (points, seconds) => {
                    const fine = points.filter(p => p.step);
                    fineSteps.set(s.entity_id, new Map(fine.map(p => [p.ts, p.step])));
                    bar.item.points = points;
                    bar.finer = fine.length > 0 && !!seconds;
                    bar.step = bar.finer ? ChartAreas.stepOf(seconds) : step;
                    if (durchschnitt !== null) {
                      // Feinere Balken: Durchschnitt der sichtbaren. Daneben stehen noch grobe, mit ihnen hätte er keinen Sinn.
                      const zoom = this.zoomRange;
                      const average = !bar.finer || !zoom ? durchschnitt : averageOf(fine.filter(p => {
                        const [begin, end] = slot([null, null, p.ts * 1000]);
                        return end > zoom.start && begin < zoom.end;
                      }).map(p => p.value));
                      bar.markLine = {
                        data: [...(average === null ? [] : [{yAxis: average}]), ...otherLines],
                        label: {formatter: () => averageText(average)},
                      };
                    }
                    holdEntry.data = points.map(p => [p.ts * 1000, p.value, p.ts * 1000, s.unit, seriesDecimals, isDurationSeries(s)]);
                    const entry = clickSeries.find(c => c.id === main.id);
                    if (entry) entry.data = holdEntry.data;
                  },
                });
              }
              // Eigene Rechtecke statt type 'bar': ECharts verschöbe die Zeitachse dieses Bereichs um die Balkenbreite. Die
              // Daten kommen aus layoutAreaBars(), gestapelt ist dort schon. Ohne Namen, damit die Legende von ECharts sie nicht
              // ausblendet: ausgeblendete haben keine Daten, und beides zusammen bringt ECharts beim Einblenden zum Absturz.
              Object.assign(main, areaBarSeries(label));
            }
            echartsSeries.push(main);
            if (showRollingAverage) {
              const windowPoints = movingAverageWindow(mainPoints.length);
              const rollingData = movingAverage(mainPoints, windowPoints)
                .filter(p => p.value !== null)
                .map(p => [p.ts * 1000, p.value, p.ts * 1000, s.unit, seriesDecimals, isDurationSeries(s)]);
              // Eigene, zusätzliche Serie statt eines markLine/Umbaus der
              // Hauptserie — dieselbe Technik wie die Vorperiode-Nebenserie
              // (cmp weiter unten): eine sichtbar mit der Hauptserie
              // verbundene, aber eigenständige Linie. Nicht über die Legende
              // einzeln umschaltbar (wie cmp auch nicht) — sie gehört
              // sichtbar zur Hauptserie, kein eigener Umschalt-Anspruch.
              const rollingName = t('{name} (Ø gleitend)',{name: displayName});
              addCompanion(displayName, rollingName);
              // Der Tooltip der Bereiche nennt nur, was hier steht; sonst kommt die Zeile von ECharts.
              if (areas.length) holdSeries.push({seriesIndex: echartsSeries.length, name: rollingName, color, data: rollingData, bucket: false, axis: unitIndex, entityId: s.entity_id});
              echartsSeries.push({
                name: rollingName,
                type: 'line',
                xAxisIndex: areaIndex(s),
                yAxisIndex: units.indexOf(axisKey(s)),
                data: rollingData,
                smooth: true,
                symbol: 'none',
                lineStyle: {width: 2.5, color},
                itemStyle: {color},
                z: 3,
              });
            }
            // Gestapelte Balken: die Vorperiode bekommt einen eigenen Stapel (cmpStackKey, s. o.).
            if (this.compare && s.compare_points && s.compare_points.length) {
              // Vorperiode um die exakte Fensterdifferenz verschieben, nicht per
              // Array-Index mappen — siehe derselbe Kommentar/Grund in
              // entity_detail.html (unterschiedlich lange Punktreihen).
              const shiftMs = compareShiftMs(s);
              const cmpStackKey = compareStackKey(s, i);
              const compareOffset = this.compareMode === 'year' ? 0 : -1;
              const compareLabel = formatPeriodLabel(
                this.range, this.continuous, s.compare_window_start, s.compare_window_end, false
              );
              const seriesLabel = this.compareMode === 'year' ? t('Vorjahr') : t('Vorperiode');
              let comparePoints = compareResampled(s);
              const shifter = window.ServerTime.compareShifter(comparePoints, this.windowStart, s.compare_window_start);
              // Bereiche: Tage, die es im gezeigten Zeitraum nicht gibt (31. Januar im Februar), zählen auch für die Skala nicht.
              const periodEndMs = (this.periodEnd ?? this.windowEnd) * 1000;
              if (areas.length) comparePoints = comparePoints.filter(p => shifter.toAxis(p.ts) < periodEndMs);
              const cmpNormalized = !!cmpStackKey && normalizeActive && barOnlyAxis.has(axisKey(s));
              const compareData = comparePoints.map(p => {
                const x = shifter.toAxis(p.ts);
                if (!cmpNormalized || areas.length) return [x, p.value, p.ts * 1000, s.unit, seriesDecimals, isDurationSeries(s)];
                const total = compareTotals.get(cmpStackKey).get(x) || 0;
                return [x, total ? (p.value / total) * 100 : 0, p.ts * 1000, '%', 0, false, p.value, s.unit, seriesDecimals];
              });
              // Mit mehreren Bereichen endet die Linie mit ihrem eigenen Zeitraum: 28 Tage Februar reichen nicht bis zum 31. März.
              const compareEndMs = Math.min(this.windowEnd * 1000, areas.length && s.compare_window_end != null ? shifter.toAxis(s.compare_window_end) : Infinity);
              if (chartType === 'line' && !s.source_type && compareData.length && this.windowEnd != null
                  && compareData[compareData.length - 1][0] < compareEndMs) {
                const last = compareData[compareData.length - 1];
                compareData.push([compareEndMs, last[1], last[2], last[3], last[4], last[5]]);
              }
              const cmpName = `${displayName} (${seriesLabel}${compareLabel ? ', ' + compareLabel : ''})`;
              addCompanion(displayName, cmpName);
              const cmp = {
                name: cmpName,
                type: chartType,
                ...(areas.length ? {xAxisIndex: areaIndex(s)} : {}),
                yAxisIndex: units.indexOf(axisKey(s)),
                data: compareData,
                lineStyle: {width: 1.5, color: withOpacity(color, 0.5), type: 'dashed'},
                itemStyle: {color: withOpacity(color, 0.5)},
                barMaxWidth: 48,
                clip: chartType !== 'bar',
              };
              if (cmpStackKey) {
                cmp.stack = cmpStackKey;
                stackNameByKey.set(cmpStackKey, `${stackNameByKey.get(stackKeys[i]) || ''}${hasStackGroups ? ' ' : ''}(${seriesLabel})`.trim());
                if (lastCompareIndex.get(cmpStackKey) === i) cmp.itemStyle.borderRadius = [3, 3, 0, 0];
              }
              if (chartType === 'line') {
                cmp.smooth = true;
                if (!this.showPoints) cmp.symbol = 'none';
                // Niedrigere Deckkraft als die Hauptserie (main, s. o.) — die
                // Vergleichs-Nebenserie ist ohnehin schon gestrichelt/blasser
                // (withOpacity(color, 0.5) oben), zwei überlagerte Flächen in
                // gleicher Stärke würden sich sonst gegenseitig zumatschen.
                const filled = this.kindValue(s.entity_id) === 'area';
                if (filled || this.areaFill) cmp.areaStyle = {color, opacity: filled ? 0.1 : 0.05};
              }
              if (this.showValues && chartType === 'bar' && !cmpStackKey) {
                cmp.compareLabel = true;
                cmp.label = {...main.label, opacity: 0.75};
              }
              cmp.triggerLineEvent = chartType === 'line';
              clickable.push({...clickEntry(s, chartType === 'line', cmpName, withOpacity(color, 0.5), s.compare_window_start ?? this.windowStart), shift: shiftMs, shifter});
              if (areas.length) {
                holdSeries.push({
                  seriesIndex: echartsSeries.length, name: cmpName, color: withOpacity(color, 0.5), data: compareData,
                  bucket: chartType === 'bar', axis: unitIndex, entityId: s.entity_id, compareOf: displayName, ownIndex: echartsSeries.indexOf(main),
                });
                if (chartType === 'bar') {
                  // Gleich hinter dem eigenen Balken: Er bekommt den Platz daneben.
                  const {step} = areaBarStep(s);
                  cmp.id = 'c:' + s.entity_id;
                  // Der gestapelte Vergleich bleibt wie im ungeteilten Chart ohne Zahlen.
                  const label = cmpStackKey ? undefined : areaBarLabel(s, {pale: true});
                  areaBars.push({
                    axis: unitIndex, label,
                    index: echartsSeries.length, id: cmp.id, entityId: s.entity_id, stackKey: cmpStackKey, step, mean: s.aggregation_type === 'standard',
                    item: {
                      areaId: areaOf(s), points: comparePoints.map(p => ({ts: shifter.toAxis(p.ts) / 1000, value: p.value})), step,
                      origin: this.windowStart, share: cmpNormalized ? 'axis' : undefined,
                    },
                  });
                  Object.assign(cmp, areaBarSeries(label));
                }
              }
              echartsSeries.push(cmp);
            }
          });
          NumberFormat.fitCompareLabels(echartsSeries);
          // Summe über jedem Stapel einer absoluten Achse: ein unsichtbares, leeres Segment obenauf, dessen
          // Beschriftung die Summe zeigt. Es liegt im selben Stapel und sitzt deshalb genau über dem Balken.
          shareTotals.forEach((totals, key) => {
            let lastIndex = -1;
            stackKeys.forEach((k, i) => { if (k === key) lastIndex = i; });
            const last = chartSeries[lastIndex];
            const decimals = this.effectiveDecimals(last);
            echartsSeries.push({
              name: `Σ ${stackNameByKey.get(key) || ''}`.trim(),
              type: 'bar',
              isTotalHelper: true,
              silent: true,
              tooltip: {show: false},
              stack: key,
              xAxisIndex: horizontalActive ? units.indexOf(axisKey(last)) : undefined,
              yAxisIndex: horizontalActive ? 0 : units.indexOf(axisKey(last)),
              encode: horizontalActive ? {x: 1, y: 0} : undefined,
              data: [...totals.entries()].sort((a, b) => a[0] - b[0])
                .map(([ts, total]) => [singleBucket ? slotOf[lastIndex] : ts * 1000, 0, ts * 1000, last.unit, decimals, isDurationSeries(last), null, null, null, null, total]),
              barMaxWidth: 48,
              itemStyle: {color: 'transparent'},
              label: {
                show: true,
                position: horizontalActive ? 'right' : 'top',
                fontSize: Math.round(10.5 * UI_FONT_SCALE * 10) / 10,
                color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
                formatter: params => formatPointValue([params.data[0], params.data[10], params.data[2], params.data[3], params.data[4], params.data[5]], true),
              },
            });
          });
          padStackedSeries(echartsSeries);
          clickSeries = clickable.map(entry => ({...entry, data: echartsSeries[entry.index].data}));
          // Zoom (chart-zoom.js): nur auf der allgemeinen Zeitachse, nicht bei der Kategorieachse von „Voll“,
          // und nur, wo mehr Punkte als Pixel da sind. Gezählt werden die GEZEICHNETEN Punkte (nach dem
          // Resampling), bei mehreren Serien das Maximum. Die Grenzen sind die der x-Achse unten: das
          // Minimum kann bei Balken eine halbe Bucket-Breite vor windowStart liegen (axisMinForBars).
          this._zoomFrom = axisMinForBars(echartsSeries, this.windowStart != null ? this.windowStart * 1000 : null);
          this._zoomTo = (this.periodEnd ?? this.windowEnd) != null ? (this.periodEnd ?? this.windowEnd) * 1000 - 1000 : null;
          if (!singleBucket) this.zoomPointCount = Math.max(0, ...echartsSeries.map(s => (s.data || []).length));
          const zoomOn = !singleBucket && (this.zoomPointCount > ChartZoom.minPoints || refineSeries.length > 0 || refineBars.length > 0);
          this.zoomAvailable = zoomOn;
          const stackOfParam = p => (areas.length ? (areaBars.find(bar => bar.index === p.seriesIndex) || {}).stackKey : (echartsSeries[p.seriesIndex] || {}).stack);
          // Zeilen des Tooltips über alle Bereiche. ECharts rundet auf den nächsten Datenpunkt und nimmt bei eigenen Balken den
          // mit dem nächsten Beginn, also oft den falschen. Der Zeitpunkt kommt deshalb vom Fadenkreuz, die Werte aus holdSeries.
          shortTooltip = false;
          // Anteile (%) stehen im Rechteck, die Zeile bekommt sie wie ohne Bereiche (mainData oben).
          const withShare = ({seriesIndex, data}, rect) => {
            const {share} = areaBars.find(bar => bar.index === seriesIndex).item;
            if (!share) return data;
            const [x, value, ts, unit, decimals] = data;
            return share === 'axis' ? [x, rect[7], ts, '%', 0, false, value, unit, decimals] : [...data.slice(0, 6), null, null, null, rect[7]];
          };
          const areaParams = (allParams, visible) => {
            const pointer = chartInstance.getModel().getComponent('xAxis', 0).axis.model.get(['axisPointer', 'value']) ?? allParams[0].axisValue;
            return ChartAreas.tooltipRows({
              pointer, now: this.windowEnd != null ? this.windowEnd * 1000 : Infinity, hold: holdSeries, visible, withShare,
              bars: index => areaCtx.rows.get(index) || [],
            });
          };
          const option = {
            toolbox: toolboxOption(
              this.exportFilename,
              getComputedStyle(document.body).getPropertyValue('--surface'),
              getComputedStyle(document.body).getPropertyValue('--ink-faint')
            ),
            textStyle: {
              fontFamily: getComputedStyle(document.body).getPropertyValue('--font-mono'),
              color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
              fontSize: Math.round(12 * UI_FONT_SCALE * 10) / 10,
            },
            // bottom nur noch für die X-Achsen-Beschriftung reserviert — die
            // Legende lebt jetzt als eigenes HTML-Element unterhalb der Karte
            // (siehe legend weiter unten), nicht mehr im Chart selbst. top um
            // 8px erhöht (20→28), damit das toolbox-Icon (oben rechts, s. o.)
            // nicht mit der obersten Y-Achsen-Beschriftung kollidiert.
            // left 24 statt 10: containLabel misst die breiteste Beschriftung etwas zu knapp, bei langen
            // Werten (z. B. „25,000 ct/kWh“) fehlte links eine Ziffer. AxisFit (axis-fit.js) setzt den Rand
            // nach dem Zeichnen aus der gemessenen Breite; 24 ist der Wert fürs erste Bild.
            grid: {left: multiAxisSide ? Math.max(24, sideWidth('left')) : 24, right: multiAxisSide ? Math.max(10, sideWidth('right')) : (shareAxis.size > 0 && horizontalActive ? 40 : 10), top: 28, bottom: 40, containLabel: !multiAxisSide},
            // min/max explizit auf das Abfragefenster fixiert, statt ECharts
            // per Default auf den tatsächlichen Datenbereich auto-fitten zu
            // lassen — sonst hört die Achse (und damit sichtbar der Chart) beim
            // letzten tatsächlichen Wert auf, z. B. bei einer Entität, die seit
            // Stunden nichts mehr gemeldet hat, statt konsistent bis zum
            // Fensterende (bei "Heute" also bis zur aktuellen Uhrzeit) zu reichen.
            xAxis: singleBucket ? (horizontalActive ? xAxisForHorizontal : categoryAxisObj) : {
              type: 'time',
              min: axisMinForBars(echartsSeries, this.windowStart != null ? this.windowStart * 1000 : null),
              // periodEnd statt windowEnd: eine laufende Periode (z. B. Woche)
              // zeigt so bis zur vollen Kalendergrenze (Sonntag), auch für die
              // noch datenlose Zukunft — windowEnd (an "jetzt" gedeckelt) bleibt
              // nur für den Linien-Haltepunkt maßgeblich (siehe periodEnd oben).
              // Eine Sekunde zurück, da periodEnd/windowEnd EXKLUSIV sind — sonst
              // reicht die Achse sichtbar bis zum Beginn der nächsten Periode (ein
              // Achsen-Tick "01.09." für einen Monat, der am 31.08. endet).
              max: (this.periodEnd ?? this.windowEnd) != null ? (this.periodEnd ?? this.windowEnd) * 1000 - 1000 : undefined,
              // ECharts polstert eine Zeit-Achse mit Balken-Serie sonst zusätzlich
              // über min/max hinaus (sichtbar z. B. bei "Jahr"/"Dekade" mit nur
              // einem Bucket) — boundaryGap:[0,0] unterbindet dieses Auto-Polster,
              // min/max bleiben dadurch die tatsächlichen Achsengrenzen.
              boundaryGap: [0, 0],
              // Woche/Monat bucketen tagesweise (siehe fmt() oben, "dd.mm."-
              // Beschriftung) — mit fest erzwungenem Tages-Interval statt
              // ECharts' automatischer "nice tick"-Berechnung, die trotz
              // explizitem max (s. o.) gelegentlich einen zusätzlichen Tick
              // GITTERNETZ (nicht nur Label) jenseits der Periodengrenze
              // erzeugt — sichtbar als 8. statt 7. Einteilung bei "Woche".
              // Nicht für Jahr/Dekade erzwungen: Monate/Jahre sind
              // unterschiedlich lang, ein fester Millisekunden-Interval
              // würde dort falsch ausgerichtete Ticks erzeugen.
              interval: ['week', 'month'].includes(this.range) ? 24 * 60 * 60 * 1000 : undefined,
              axisLabel: {
                // ECharts' "nice tick"-Berechnung polstert die Achse intern
                // minimal über max hinaus (trotz explizitem max oben) — ohne
                // diese Sperre erschiene sonst vereinzelt noch ein Tick jenseits
                // der Periodengrenze (z. B. "01.09." für einen Monat, der am
                // 31.08. endet). periodEnd/windowEnd (EXKLUSIV, Beginn der
                // Folgeperiode) ist die Grenze, ab der die Beschriftung
                // unterdrückt wird.
                formatter: v => {
                  const rawEnd = this.periodEnd ?? this.windowEnd;
                  if (rawEnd != null && v >= rawEnd * 1000) return '';
                  return this.zoomTickLabel(v) ?? fmt(v / 1000);
                },
                hideOverlap: true, ...ChartTileRender.labelGap(chartInstance.getWidth()),
              },
            },
            yAxis: horizontalActive ? {...categoryAxisObj, inverse: true} : yAxis,
            // ECharts' eigene Legende ist unsichtbar (show:false) — die
            // sichtbare Legende ist das eigene HTML-Element unterhalb der
            // Karte (siehe Template, .chart-legend), das gleichzeitig Serien-
            // Umschalter UND Min/Max/Ø-Anzeige ist. legendToggleSelect-
            // Actions (toggleLegendItem()) wirken trotzdem auf diese
            // unsichtbare Legendeninstanz, deshalb braucht es sie weiterhin
            // (nur eben nicht gerendert) — data explizit, sonst kennt sie die
            // Vergleichs-Nebenserien nicht, deren Namen nicht in selected
            // vorkommen.
            legend: {show: false, data: echartsSeries.map(s => s.name).filter(name => name !== undefined), selected: legendSelected},
            tooltip: {
              trigger: 'axis',
              // Eigener Formatter statt valueFormatter, aus demselben Grund wie in
              // entity_detail.html: bei aktivem Vergleich hat jede Zeile ihre eigene
              // tatsächliche Zeit im dritten Datenfeld, nicht die (bei der
              // Vorperiode verschobene) Achsenposition. Ohne Vergleich (der
              // Normalfall) teilen sich alle Serien denselben Zeitpunkt — dann
              // eine gemeinsame Kopfzeile statt das Datum bei jeder Serie zu
              // wiederholen; nur wenn die Zeiten tatsächlich auseinanderfallen
              // (Vergleich aktiv), bekommt jede Zeile ihr eigenes Datum, aber
              // weiterhin einheitlich ÜBER dem Wert (wie überall sonst in der
              // App, siehe dashboard-tiles.js/entity_detail.html).
              formatter: allParams => {
                // Auffüll-Punkte gestapelter Serien (padStackedSeries) haben keinen Wert.
                // Danach jede sichtbare Linien-Serie mit ihrem letzten bekannten Wert
                // (tooltip-hold.js) — auch wenn sie am Cursor keinen eigenen Punkt hat.
                const legendState = chartInstance.getOption().legend?.[0]?.selected || {};
                const params = areas.length ? areaParams(allParams, name => legendState[name] !== false) : TooltipHold.complete(
                  allParams.filter(p => p.data[1] != null && !(echartsSeries[p.seriesIndex] || {}).isTotalHelper),
                  holdSeries,
                  name => legendState[name] !== false
                );
                if (!params.length) return '';
                const times = params.map(p => fmtTooltipTimestamp(p.data[2], tooltipBucketSeconds));
                const freshIndexes = TooltipHold.headingRows(params);
                const sameTime = freshIndexes.every(i => times[i] === times[freshIndexes[0]]);
                // 100%-Normierung: zeigt IMMER beides — Anteil und
                // Original-Absolutwert in Klammern (data[6]/[7]/[8], siehe
                // mainData oben) — sonst verliert der Tooltip genau die Zahl,
                // die die Normierung aus dem Balken selbst entfernt.
                const faint = 'var(--ink-faint)';
                const row = (p, withStamp) => {
                  const [, , , , , , absValue, absUnit, absDecimals] = p.data;
                  // Absolute Achse mit Anteilen (Feld 9): der Wert steht vorn, der Anteil in Klammern.
                  const extra = absValue != null
                    ? ` <span style="color:${faint};">(${fmtNum(absValue, absDecimals)}${absUnit ? ' ' + escapeHtml(absUnit) : ''})</span>`
                    : (p.data[9] != null ? ` <span style="color:${faint};">(${fmtNum(p.data[9], 0)} %)</span>` : '');
                  return `<div style="display:flex;justify-content:space-between;gap:18px;margin-bottom:4px;">`
                       + `<span>${p.marker}${escapeHtml(p.seriesName)}</span>`
                       + `<span style="margin-left:8px;text-align:right;white-space:nowrap;"><strong>${escapeHtml(formatPointValue(p.data))}${extra}</strong>`
                       + `${p.compare ? `<span style="display:block;font-size:0.85em;color:${faint};">${fmtTooltipTimestamp(p.data[2], tooltipBucketSeconds)}</span>`
                         : TooltipHold.note(p, faint, withStamp ? ms => fmtTooltipTimestamp(ms, tooltipBucketSeconds) : null)}</span></div>`;
                };
                // Summe je Stapel (nur mit eigenen Stapeln): bei Anteilen (%) die Summe der Absolutwerte.
                const sums = new Map();
                if (hasStackGroups) {
                  params.forEach(p => {
                    const key = stackOfParam(p);
                    if (!key) return;
                    const abs = p.data[6];
                    const entry = sums.get(key) || {n: 0, sum: 0, unit: abs != null ? p.data[7] : p.data[3], decimals: abs != null ? p.data[8] : p.data[4], duration: !!p.data[5]};
                    entry.n += 1;
                    entry.sum += abs != null ? abs : p.data[1];
                    sums.set(key, entry);
                  });
                }
                const sumRowFor = (key, e, last) => {
                  const value = e.duration ? NumberFormat.fmtDuration(e.sum) : `${fmtNum(e.sum, e.decimals)}${e.unit ? ' ' + e.unit : ''}`;
                  return `<div style="display:flex;justify-content:space-between;gap:18px;margin-top:4px;padding-top:4px;border-top:1px solid var(--border);${last ? '' : 'margin-bottom:6px;'}">`
                       + `<span>Σ ${escapeHtml(stackNameByKey.get(key) || '')}</span><span style="margin-left:8px;text-align:right;white-space:nowrap;"><strong>${escapeHtml(value)}</strong></span></div>`;
                };
                const sumRows = [...sums.entries()].filter(([, e]) => e.n >= 2).map(([key, e]) => sumRowFor(key, e, true)).join('');
                // Mitglieder eines Stapels stehen eingerückt beisammen (an der Stelle des ersten) mit der Summe darunter,
                // übrige Zeilen in Reihenfolge (Parität zu stackedRows in chart-tile-render.js).
                const stackedRows = (renderRow, list = params) => {
                  const out = [];
                  const done = new Set();
                  list.forEach(p => {
                    const key = stackOfParam(p);
                    const e = key && sums.get(key);
                    if (!e || e.n < 2) { out.push(renderRow(p)); return; }
                    if (done.has(key)) return;
                    done.add(key);
                    list.filter(q => stackOfParam(q) === key).forEach(q => out.push(`<div style="padding-left:10px;border-left:2px solid var(--border);">${renderRow(q)}</div>`));
                    out.push(sumRowFor(key, e, false));
                  });
                  return out.join('');
                };
                if (areas.length) {
                  const areaOf = p => echartsSeries[p.seriesIndex].xAxisIndex;
                  // Viele Serien: nur der Bereich unter dem Zeiger, ein Klick auf eine freie Stelle nennt alle (chart-click.js).
                  const short = TooltipHold.short(chartInstance, params, areaOf);
                  shortTooltip = short.more > 0;
                  const more = !shortTooltip ? '' : `<div style="margin-top:6px;font-size:calc(11px * var(--font-scale, 1));color:${faint};">`
                    + `${this.editing ? t('+{count} in anderen Bereichen', {count: short.more}) : t('+{count} in anderen Bereichen — Klick auf eine freie Stelle: Alle anzeigen', {count: short.more})}</div>`;
                  const stamp = ChartAreas.tooltipTime(params, p => p.data[2]);
                  return `<div style="font-size:calc(11px * var(--font-scale, 1));color:${faint};">${fmtTooltipTimestamp(stamp, tooltipBucketSeconds)}</div>`
                       + areas.map((area, i) => {
                         const list = short.params.filter(p => areaOf(p) === i);
                         if (!list.length) return '';
                         return `<div style="margin:6px 0 4px;font-size:calc(11px * var(--font-scale, 1));font-weight:600;color:var(--ink);${area.title ? '' : 'border-top:1px solid var(--border);'}">${escapeHtml(area.title)}</div>`
                              + stackedRows(p => row(p, true), list);
                       }).join('') + more;
                }
                if (sameTime) {
                  const header = freshIndexes.length ? times[freshIndexes[0]] : times[0];
                  return `<div style="font-size:calc(11px * var(--font-scale, 1));color:${faint};margin-bottom:4px;">${header}</div>`
                       + stackedRows(p => row(p, true));
                }
                return params.map((p, i) =>
                  `<div style="font-size:calc(11px * var(--font-scale, 1));color:${faint};margin-bottom:2px;">${times[i]}</div>${row(p, false)}`
                ).join('') + sumRows;
              },
              appendToBody: true,
            },
            series: echartsSeries,
            visualMap: visualMaps,
            // Mit mehreren Bereichen setzt areaScales() die Y-Skalen, und aufgezogen wird ohne brush (chart-zoom.js).
            ...(zoomOn ? {dataZoom: [ChartZoom.config(!areas.length && dynamicYAxis && !axisHasBar.size ? 'filter' : 'none', areas.map((_area, i) => i))]} : {}),
            ...(zoomOn && !areas.length ? {brush: ChartZoom.brush()} : {}),
          };
          // Ein Finger scrollt die Seite, zwei zoomen das Chart (ECharts).
          if (zoomOn) document.getElementById('chart').style.touchAction = 'pan-y';
          if (areas.length) {
            const mobile = narrowScreen();
            const height = ChartAreas.chartHeight(areas, {mobile});
            const chartEl = document.getElementById('chart');
            chartEl.style.height = `${height}px`;
            areaCtx = {
              areas, mobile, height, bars: areaBars, rows: new Map(), axisAreas: units.map(u => u.split('\u0002')[1]),
              hold: holdSeries, follow: dynamicYAxis,
            };
            this.layoutAreaBars();
            areaBars.forEach(bar => { echartsSeries[bar.index].data = areaCtx.rows.get(bar.index); });
            this.applyAreas(option);
          } else if (multiAxisSide && !horizontalActive) {
            const {left, right, containLabel} = option.grid;
            axisCtx = {yAxis, wide: {left, right, containLabel}, narrow: {left: 24, right: 10, containLabel: true}};
            this.surplusAxes = ChartTileRender.fitAxes(option, axisCtx, chartInstance.getDom().clientWidth);
          }
          chartInstance.setOption(option, true);
          chartInstance.resize();
          this.fitAreas();
          this._thresholdAxes = thresholdAxes;
          this._tickBase = v => {
            const rawEnd = this.periodEnd ?? this.windowEnd;
            return (rawEnd != null && v >= rawEnd * 1000) ? '' : fmt(v / 1000);
          };
          this.updateThresholdOutside(thresholdAxes);
          // Der Tooltip nennt die Zeit so genau wie die feinste Serie; 0 = Rohwerte, dann auch die Sekunde.
          const baseBucket = tooltipBucketSeconds;
          let rawShown = false;
          let barSecondsShown = null;
          const showBucket = () => { tooltipBucketSeconds = rawShown ? 0 : Math.min(barSecondsShown ?? Infinity, baseBucket ?? Infinity); };
          if (zoomOn && refineSeries.length) {
            this._refineCtx = {series: refineSeries, windowEnd: this.windowEnd, setBucket: raw => { rawShown = raw; showBucket(); }};
          }
          if (zoomOn && refineBars.length) {
            this._barCtx = {
              bars: refineBars, windowStart: this.windowStart, periodEnd: this.periodEnd ?? this.windowEnd,
              setBucket: seconds => { barSecondsShown = seconds; showBucket(); }, step: () => barSecondsShown,
            };
          }
          this.refineAvailable = !!(this._refineCtx || this._barCtx);
        },

        // Mehrspuriger Zeitstrahl — eine Kategorie-Zeile je Entität, sonst
        // dieselbe Balken-Technik wie renderTimeline() auf der Entität-
        // eigenen Chart-Seite (entity_detail.html), hier nur auf N Zeilen
        // statt einer verallgemeinert. Nutzt bewusst die rohen, nicht
        // resampelten Punkte jeder Serie — Zeitstrahl zeigt AN/AUS-
        // Übergänge, kein gebuckeltes Resampling ergäbe hier Sinn.
        // Zeilen des Zeitstrahls (Zustände als Bänder bzw. verdichtete Spalten, Schalter als AN-Intervalle).
        // Eigene Methode, damit der Zoom die Spalten ohne neues Zeichnen des ganzen Charts neu bilden kann.
        timelineItems(pattern) {
          const data = [];
          // Zustände: ein Band je Abschnitt, Farbe nach Zustand — jede Zeile mit ihrer
          // eigenen Farbfolge ab --chart-1 (ROADMAP 1.29), also dieselben Farben wie auf
          // der Entitätsseite. Fünftes/sechstes Element: Zustandsindex und Index der
          // Schichten einer verdichteten Spalte (-1 = ein einzelner Abschnitt). Wo mehr
          // Abschnitte liegen als der Chart Bildpunkte breit ist, zeichnet der Zeitstrahl
          // je Bildpunkt eine Spalte mit den Anteilen (StateEntities.stateTimelineItems).
          const stateRows = this.series
            .map((s, catIndex) => ({catIndex, points: s.points, columns: s.columns, dt: s.dt, aggregation_type: s.aggregation_type}))
            .filter(row => row.aggregation_type === 'state');
          const width = Math.max(60, Math.round(chartInstance.getWidth() - 30));
          // Im Ausschnitt zählt dessen Spanne: ein Bildpunkt ist dann eine andere Zeitspanne, und die Spalten
          // werden neu gebildet (wie auf der Entitätsseite, updateStateTimeline).
          const zoom = this.zoomRange;
          const stateTimeline = StateEntities.stateTimelineItems(
            stateRows, zoom ? zoom.start / 1000 : this.windowStart, zoom ? zoom.end / 1000 : this.periodEnd, this.windowEnd, width, pattern
          );
          timelineParts = stateTimeline.parts;
          data.push(...stateTimeline.items);
          this.series.forEach((s, catIndex) => {
            if (s.aggregation_type === 'state') return;
            const color = this.colorFor(s.entity_id);
            const points = s.points;
            for (let i = 0; i < points.length; i++) {
              const start = points[i].ts;
              const end = i + 1 < points.length ? points[i + 1].ts : (this.windowEnd ?? start);
              if (points[i].value >= 0.5 && end > start) {
                data.push([catIndex, start * 1000, end * 1000, color]);
              }
            }
          });
          return data;
        },
        renderTimelineMulti(fmt) {
          const categories = this.series.map(s => this.entityNames[s.entity_id] || s.friendly_name);
          const uiFontScale = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale')) || 1;
          const pattern = StateEntities.unavailablePattern();
          const data = this.timelineItems(pattern);
          // Zoom: im Zeitstrahl immer angeboten (Zustände von Sekunden sind sonst nur Striche), ohne y-Achse,
          // deshalb filterMode 'none'. Die Spalten bildet der dataZoom-Handler neu (updateTimeline).
          this._zoomFrom = this.windowStart != null ? this.windowStart * 1000 : null;
          this._zoomTo = this.periodEnd != null ? this.periodEnd * 1000 - 1000 : null;
          this._tickBase = v => (this.periodEnd != null && v >= this.periodEnd * 1000) ? '' : fmt(v / 1000);
          this._thresholdAxes = [];
          this._timelineActive = true;
          this.zoomPointCount = data.length;
          const zoomOn = data.length > 0;
          this.zoomAvailable = zoomOn;
          if (zoomOn) document.getElementById('chart').style.touchAction = 'pan-y';
          const option = {
            toolbox: toolboxOption(
              this.exportFilename,
              getComputedStyle(document.body).getPropertyValue('--surface'),
              getComputedStyle(document.body).getPropertyValue('--ink-faint')
            ),
            textStyle: {
              fontFamily: getComputedStyle(document.body).getPropertyValue('--font-mono'),
              color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
              fontSize: Math.round(12 * uiFontScale * 10) / 10,
            },
            // top um 8px erhöht (16→24), Begründung wie in render().
            grid: {left: 24, right: 20, top: 24, bottom: 40, containLabel: true},
            xAxis: {
              type: 'time',
              min: this.windowStart != null ? this.windowStart * 1000 : undefined,
              max: this.periodEnd != null ? this.periodEnd * 1000 - 1000 : undefined,
              boundaryGap: [0, 0],
              // Siehe Kommentar bei der Linien-/Balken-Chart-Achse in render()
              // oben (dort auch die Begründung für den erzwungenen Tages-
              // Interval bei Woche/Monat).
              interval: ['week', 'month'].includes(this.range) ? 24 * 60 * 60 * 1000 : undefined,
              axisLabel: {
                formatter: v => (this.periodEnd != null && v >= this.periodEnd * 1000) ? '' : (this.zoomTickLabel(v) ?? fmt(v / 1000)),
                hideOverlap: true, ...ChartTileRender.labelGap(chartInstance.getWidth()),
              },
            },
            // Ohne Beschriftung — der Name steht bereits in der Legende
            // darunter und im Tooltip beim Hovern (siehe categories-Lookup
            // dort); ein zusätzliches Label je Zeile wäre nur Redundanz und
            // kostet bei langen Namen unnötig Platz.
            yAxis: {
              type: 'category', data: categories.map(() => ''), inverse: true,
              axisLine: {show: false}, axisTick: {show: false}, splitLine: {show: false},
            },
            tooltip: {
              trigger: 'item',
              formatter: p => {
                const [catIndex, startMs, endMs, , idx, partsIndex] = p.value;
                const fmtTime = ms => new Date(ms).toLocaleTimeString('en-GB', window.ServerTime.withZone({hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'}));
                const span = `${fmtTime(startMs)}–${fmtTime(endMs)} · <strong>${NumberFormat.fmtDuration((endMs - startMs) / 1000)}</strong>`;
                const s = this.series[catIndex];
                if (!s || s.aggregation_type !== 'state') return `${escapeHtml(categories[catIndex])}<br>${span}`;
                if (partsIndex >= 0) {
                  const stamp = ms => new Date(ms).toLocaleString(LOCALE, window.ServerTime.withZone({day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}));
                  return StateEntities.condensedTooltip(timelineParts[partsIndex], startMs, endMs, s.states, stamp, escapeHtml(categories[catIndex]));
                }
                // Angezeigt wird die Übersetzung, der Rohwert steht daneben.
                const name = StateEntities.label(s.states, idx);
                const raw = StateEntities.raw(s.states, idx);
                const rawPart = raw && raw !== name ? ` <span style="opacity:.6">${escapeHtml(raw)}</span>` : '';
                return `${escapeHtml(categories[catIndex])}<br><strong>${escapeHtml(name)}</strong>${rawPart}<br>${span}`;
              },
              appendToBody: true,
            },
            ...(zoomOn ? {dataZoom: [ChartZoom.config('none')], brush: ChartZoom.brush()} : {}),
            series: [{
              id: 'main',
              type: 'custom',
              renderItem: (params, api) => {
                const categoryIndex = api.value(0);
                const start = api.coord([api.value(1), categoryIndex]);
                const end = api.coord([api.value(2), categoryIndex]);
                const height = api.size([0, 1])[1] * 0.6;
                const rectShape = echarts.graphic.clipRectByRect(
                  // Zustände mindestens 1 px breit, wie auf der Entitätsseite:
                  // ein Zustand von Sekunden bleibt als Strich sichtbar.
                  {x: start[0], y: start[1] - height / 2, width: Math.max(end[0] - start[0], api.value(4) != null ? 1 : 0), height},
                  {x: params.coordSys.x, y: params.coordSys.y, width: params.coordSys.width, height: params.coordSys.height}
                );
                // Farbe als eigenes Datenfeld statt itemStyle je Datenpunkt —
                // api.style() im renderItem einer Custom-Serie liest nur die
                // serienweite itemStyle-Option, nicht das itemStyle jedes
                // einzelnen Datenpunkts, deshalb hier stattdessen ein
                // zusätzlicher Wert je Intervall (siehe data-Aufbau oben).
                // Verdichtete Spalte: die Anteile der Zustände als Schichten.
                if (rectShape && api.value(5) >= 0) {
                  return StateEntities.condensedShape(timelineParts[api.value(5)], rectShape, idx => StateEntities.fill(idx, pattern));
                }
                return rectShape && {type: 'rect', shape: rectShape, style: {fill: api.value(3)}};
              },
              encode: {x: [1, 2], y: 0},
              data,
            }],
          };
          chartInstance.setOption(option, true);
          chartInstance.resize();
        },

        // "Jahre" (Vergleichen-Menü, nur bei range='year') — zwei frei
        // wählbare Kalenderjahre als gleichwertige Balkenserien je Entität,
        // Monat für Monat nebeneinander (entry.years, siehe api_query_multi()
        // in api_routes.py). Eigener Renderpfad statt eines Zweigs im
        // normalen render() (Begründung dort): eine feste 12-Kategorien-
        // Achse statt einer Zeitachse, keine Stacking-/Prozent-/gleitender-
        // Durchschnitt-Fälle — für "Jahre" ohnehin nicht erreichbar.
        renderYearsCompare() {
          const MONTHS = [t('Jan'), t('Feb'), t('Mär'), t('Apr'), t('Mai'), t('Jun'), t('Jul'), t('Aug'), t('Sep'), t('Okt'), t('Nov'), t('Dez')];
          const isDurationSeries = s => this.isDurationSeries(s);
          const axisUnit = s => isDurationSeries(s) ? ' duration' : s.unit;
          const hasCompare = s => !!s.compare_points;
          const isSoll = s => !!this.compareSollEntityId && s.entity_id === this.compareSollEntityId;
          // Anders als beim früheren, frei wählbaren "Jahre"-Modus kommt die
          // Jahreszahl nicht mehr vom Server (kein compare_years mehr) —
          // "Vorjahr" meint immer "das Kalenderjahr von windowStart" gegen
          // exakt ein Jahr davor (year_over_year=false, offset-1, siehe
          // api_query_multi()).
          const currentYear = serverYear(this.windowStart ? new Date(this.windowStart * 1000) : new Date());
          const previousYear = currentYear - 1;
          const units = [...new Set(this.series.filter(hasCompare).map(axisUnit))];
          const unitDecimals = new Map();
          this.series.forEach(s => {
            const d = this.effectiveDecimals(s);
            if (d == null) return;
            const current = unitDecimals.get(axisUnit(s));
            if (current == null || d < current) unitDecimals.set(axisUnit(s), d);
          });
          // Laufsumme bekommt eine EIGENE Y-Achse je Einheit ("kWh kumuliert"
          // statt "kWh") statt sich die Skala mit den Monatsbalken zu teilen
          // — eine Jahressumme liegt um ein Vielfaches über dem größten
          // Monatswert, beide auf einer Achse hätten die Balken auf einen
          // schmalen Streifen am unteren Rand gequetscht (siehe Mockup,
          // "Laufsumme, zweite Achse"). Nur für echte Entitäten, nicht die
          // Soll-Linie (siehe unten) — ein Ziel kumuliert sich nicht selbst.
          const cumUnits = this.compareCumsum
            ? [...new Set(this.series.filter(s => hasCompare(s) && !isSoll(s)).map(axisUnit))]
            : [];
          // Nur Einheiten, die WIRKLICH als Balken gezeichnet werden (also
          // nicht ausschließlich von der Soll-Linie genutzt werden) brauchen
          // eine sichtbare Achse — Soll teilt sich zwar per unitIndex (s. u.)
          // die Achse einer bereits vorhandenen Balken-Einheit, hat aber bei
          // einer eigenen, sonst ungenutzten Einheit sonst KEINE Balken, an
          // denen sich die Achse ablesen ließe.
          const barUnits = new Set(this.series.filter(s => hasCompare(s) && !isSoll(s)).map(axisUnit));
          // Eine Y-Achse je Einheit, dieselbe Zuordnung wie im normalen
          // Zeitverlauf (render(), units/axisKey dort) — nur ohne dessen
          // Stacking-/Normierungs-/Dynamische-Y-Achse-Verzweigung. Kumulierte
          // Achsen hängen HINTEN an.
          const axisUnits = [...units, ...cumUnits];
          // Laufsumme UND eine reine Soll-Achse bleiben unsichtbar (show:
          // false) — beides sind Ableitungen, keine eigenständig ablesbaren
          // Größen (eine "kumulierte °C"-Achse ergäbe ohnehin keinen Sinn,
          // eine reine Soll-Achse zeigte nur die Ziel-Linie einer einzelnen
          // Entität). ECharts benutzt eine ausgeblendete Achse trotzdem
          // weiter zum Skalieren der Serien, die auf sie zeigen (yAxisIndex),
          // reserviert dafür aber keinen Rand — deshalb links/rechts/offset
          // NUR über die sichtbaren Achsen hochzählen, sonst bliebe für eine
          // unsichtbare Achse unnötig Platz frei (gemessen: zwei "kWh"-
          // Achsenbeschriftungen liefen bei EINER Einheit + Laufsumme, aber
          // ohne Soll, ineinander, weil beide denselben Offset 0 bekamen,
          // statt dass die zweite (unsichtbare) einfach entfällt).
          let visiblePos = 0;
          const yAxis = axisUnits.map((u, i) => {
            const isCum = i >= units.length;
            const hidden = isCum || !barUnits.has(u);
            const pos = hidden ? 0 : visiblePos++;
            const decimals = unitDecimals.get(u);
            const isDuration = u === ' duration';
            return {
              type: 'value',
              // show:false ALLEIN reichte nicht — containLabel (grid, s. u.)
              // reservierte trotzdem Rand für die ausgeblendete Achse (Name +
              // Beschriftungsbreite fließen in dessen Berechnung ein,
              // unabhängig von show), sichtbar als unbegründeter Leerraum
              // links vom sichtbaren "kWh" links neben den Balken (gemessen).
              // axisLine/axisTick/axisLabel/splitLine/name einzeln
              // abzuschalten nimmt der Achse jeden Platzanspruch, show:false
              // bleibt zusätzlich als Absicherung stehen.
              show: !hidden,
              name: hidden ? '' : (isDuration ? t('Dauer') : u || '') + (isCum ? t(' kumuliert') : '') || undefined,
              nameLocation: 'end',
              position: pos % 2 === 0 ? 'left' : 'right',
              offset: Math.floor(pos / 2) * 55,
              min: value => Math.min(0, value.min),
              max: value => Math.max(0, value.max),
              axisLine: {show: !hidden},
              axisTick: {show: !hidden},
              splitLine: {show: !hidden},
              axisLabel: {
                show: !hidden,
                formatter: v => isDuration ? NumberFormat.fmtDuration(v) : (u ? `${fmtNum(v, decimals)} ${u}` : fmtNum(v, decimals)),
              },
            };
          });
          const visibleAxisCount = visiblePos;
          const cumAxisIndex = u => { const i = cumUnits.indexOf(u); return i === -1 ? -1 : units.length + i; };
          // Eine Farbe je Entität (nicht je Jahr) — bleibt so auch bei
          // mehreren gleichzeitig gewählten Entitäten eindeutig zuordenbar,
          // statt mit einem zweiten Farbschema um dieselben Paletten-Farben
          // zu konkurrieren. Das aktuelle Jahr bekommt volle Deckkraft, das
          // Vorjahr ist gedimmt — dieselbe Idee wie die bestehende
          // Vorjahres-Schattenserie (render()), nur beide diesmal mit
          // eigenem Namen und eigener Legende.
          const echartsSeries = [];
          // Rollierend mischen sich zwei Kalenderjahre in einem Monatsbalken, dort springt kein Klick.
          const clickYear = start => (this.continuous || start == null ? null : ServerTime.parts(start).year);
          this.series.forEach(s => {
            if (!hasCompare(s)) return;
            const color = this.colorFor(s.entity_id);
            const displayName = this.entityNames[s.entity_id] || s.friendly_name;
            const decimals = unitDecimals.get(axisUnit(s));
            const unitIndex = units.indexOf(axisUnit(s));
            const valueFormatter = v => v == null
              ? '—'
              : (isDurationSeries(s) ? NumberFormat.fmtDuration(v) : `${fmtNum(v, decimals)}${s.unit ? ' ' + s.unit : ''}`);
            // Die Soll-Entität ist kein Jahresvergleich mit sich selbst,
            // sondern eine einzelne Ziel-Linie fürs aktuelle Jahr — teilt
            // sich aber die Achse ihrer EIGENEN Einheit wie jede andere
            // Entität auch (unitIndex oben), statt fest auf einer fremden zu
            // landen: eine Soll-Entität mit abweichender Einheit (z. B. °C
            // gegen eine m³-Entität) hätte auf einer geteilten Achse ihre
            // rohen Werte in die falsche Skala gemischt und die eigentliche
            // Entität auf einen schmalen Streifen gequetscht — gemessen mit
            // Außentemperatur als Soll neben dem Wasserzähler. Gepunktet
            // statt gestrichelt hält sie optisch von der Laufsumme
            // (gestrichelt, siehe unten) auseinander.
            if (isSoll(s)) {
              echartsSeries.push({
                name: displayName,
                type: 'line',
                yAxisIndex: unitIndex,
                data: monthlyBuckets(s.points, s.aggregation_type),
                lineStyle: {type: 'dotted', width: 2, color},
                itemStyle: {color},
                symbol: 'none',
                z: 3,
                tooltip: {valueFormatter},
              });
              return;
            }
            // Aktuelles Jahr ZUERST (siehe Reihenfolge unten) — ECharts
            // ordnet gruppierte Balken einer Kategorie in Serien-Reihenfolge
            // an, das zuerst gepushte Jahr steht also links. Ohne Radius
            // (anders als ein früherer Stand hier): die übrigen Balken
            // dieser Seite (render() oben, chartType 'bar') sind ebenfalls
            // eckig, dieselbe Optik bleibt auch im Jahresvergleich erhalten.
            [
              {year: currentYear, points: s.points, opacity: 1},
              {year: previousYear, points: s.compare_points, opacity: 0.55},
            ].forEach(({year, points, opacity}) => {
              const monthly = monthlyBuckets(points, s.aggregation_type);
              // withOpacity() statt itemStyle.opacity — der Tooltip-Marker
              // (ECharts' eigener, s. o.) ignoriert itemStyle/lineStyle.opacity
              // und zeigte Vorjahr/aktuelles Jahr dadurch mit demselben
              // satten Farbpunkt an, obwohl der Balken im Chart sichtbar
              // blasser ist (gemessen).
              const realYear = clickYear(points === s.points ? this.windowStart : s.compare_window_start);
              if (realYear != null) {
                clickSeries.push(this.monthClickEntry(s, realYear, monthly, {
                  index: echartsSeries.length, name: `${displayName} (${year})`, entityName: displayName,
                  color: withOpacity(color, opacity), text: row => valueFormatter(row[1]),
                }));
              }
              echartsSeries.push({
                name: `${displayName} (${year})`,
                type: 'bar',
                yAxisIndex: unitIndex,
                barGap: '20%',
                data: monthly,
                itemStyle: {color: withOpacity(color, opacity)},
                tooltip: {valueFormatter},
              });
              if (this.compareCumsum) {
                echartsSeries.push({
                  name: t('{name} ({year}) kumuliert',{name: displayName, year}),
                  type: 'line',
                  yAxisIndex: cumAxisIndex(axisUnit(s)),
                  data: cumulate(monthly),
                  lineStyle: {type: 'dashed', width: 2, color: withOpacity(color, opacity)},
                  itemStyle: {color: withOpacity(color, opacity)},
                  symbol: 'none',
                  z: 4,
                  tooltip: {valueFormatter},
                });
              }
            });
          });
          const uiFontScale = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale')) || 1;
          chartInstance.setOption({
            toolbox: toolboxOption(
              this.exportFilename,
              getComputedStyle(document.body).getPropertyValue('--surface'),
              getComputedStyle(document.body).getPropertyValue('--ink-faint')
            ),
            textStyle: {
              fontFamily: getComputedStyle(document.body).getPropertyValue('--font-mono'),
              color: getComputedStyle(document.body).getPropertyValue('--ink-muted'),
              fontSize: Math.round(12 * uiFontScale * 10) / 10,
            },
            // top/left/right deutlich großzügiger als die 24/10/20 der
            // übrigen Renderpfade: eine zweite, rechte Achse mit langem
            // Namen ("… kumuliert") saß dort mit dem Toolbox-Download-Icon
            // (top:0, siehe toolboxOption()) buchstäblich übereinander und
            // wurde am Kartenrand abgeschnitten — gemessen mit aktiver
            // Laufsumme bei zwei Einheiten gleichzeitig.
            grid: {
              left: visibleAxisCount > 1 ? 34 : 24,
              right: visibleAxisCount > 1 ? 40 : 24,
              top: 36, bottom: 40, containLabel: true,
            },
            xAxis: {type: 'category', data: MONTHS},
            yAxis,
            tooltip: {trigger: 'axis'},
            series: echartsSeries,
          }, true);
          chartInstance.resize();
        },

        // Serie über Jan–Dez für chart-click.js: jeder Punkt ist ein Kalendermonat eines festen Jahres.
        monthClickEntry(s, year, monthly, rest) {
          return {
            entityId: s.entity_id, bucket: true, range: 'month', visible: () => true, ...rest,
            data: monthly.map((v, m) => [m, v, ServerTime.toEpoch(year, m + 1, 15, 12) * 1000]),
          };
        },

        // Mehrjahresvergleich: eine Linie je Jahr über Jan–Dez (immer Linien,
        // auch für Zähler — zehn und mehr Balken je Monat wären nicht mehr
        // lesbar), das angezeigte Jahr kräftig, ältere blasser, dazu der Ø
        // der Vorjahre gestrichelt. Eigener Renderpfad wie renderYearsCompare(),
        // der bestehende Vorjahresvergleich bleibt davon unberührt.
        renderMultiYear() {
          const my = this.multiYear;
          const MONTHS = [t('Jan'), t('Feb'), t('Mär'), t('Apr'), t('Mai'), t('Jun'), t('Jul'), t('Aug'), t('Sep'), t('Okt'), t('Nov'), t('Dez')];
          const s = my.entity;
          const unit = s.unit ? ` ${s.unit}` : '';
          const format = v => v == null ? '—' : (my.isDuration ? NumberFormat.fmtDuration(v) : `${fmtNum(v, this.effectiveDecimals(s))}${unit}`);
          const style = getComputedStyle(document.body);
          const averageColor = style.getPropertyValue('--ink-muted').trim();
          const total = my.years.length;
          // Älteste Jahre zuerst, damit das angezeigte Jahr obenauf liegt.
          const echartsSeries = my.years.map((y, i) => {
            const color = this.multiYearColor(i, total);
            return {
              name: String(y.year),
              type: 'line',
              data: y.monthly.map((v, m) => (y.isCurrent && m === my.cutMonth && v != null
                ? {value: v, symbol: 'emptyCircle', symbolSize: 8}
                : v)),
              lineStyle: {color, width: y.isCurrent ? 3 : 1.5},
              itemStyle: {color},
              symbol: y.isCurrent ? 'circle' : 'none',
              symbolSize: 5,
              z: y.isCurrent ? 4 : 2,
              emphasis: {focus: 'series'},
              triggerLineEvent: true,
            };
          }).reverse();
          clickSeries = my.years.map((y, i) => this.monthClickEntry(s, y.year, y.monthly, {
            index: total - 1 - i, line: true, name: String(y.year), entityName: this.entityNames[s.entity_id] || s.friendly_name,
            color: this.multiYearColor(i, total), text: row => format(row[1]),
          }));
          if (my.average && this.multiYearAverage) {
            echartsSeries.push({
              name: t('Ø {from}–{to}', {from: my.averageFrom, to: my.averageTo}),
              type: 'line',
              data: my.average,
              lineStyle: {color: averageColor, type: 'dashed', width: 2},
              itemStyle: {color: averageColor},
              symbol: 'emptyCircle',
              symbolSize: 6,
              z: 5,
            });
          }
          const uiFontScale = parseFloat(style.getPropertyValue('--font-scale')) || 1;
          chartInstance.setOption({
            toolbox: toolboxOption(this.exportFilename, style.getPropertyValue('--surface'), style.getPropertyValue('--ink-faint')),
            textStyle: {
              fontFamily: style.getPropertyValue('--font-mono'),
              color: style.getPropertyValue('--ink-muted'),
              fontSize: Math.round(12 * uiFontScale * 10) / 10,
            },
            grid: {left: 24, right: 24, top: 36, bottom: 40, containLabel: true},
            xAxis: {type: 'category', data: MONTHS},
            yAxis: {
              type: 'value',
              name: my.isDuration ? t('Dauer') : (s.unit || undefined),
              nameLocation: 'end',
              scale: my.agg === 'standard',
              min: my.agg === 'standard' ? undefined : 0,
              axisLabel: {formatter: v => my.isDuration ? NumberFormat.fmtDuration(v) : fmtNum(v, this.effectiveDecimals(s))},
            },
            tooltip: {
              trigger: 'axis',
              formatter: params => {
                const m = params[0].dataIndex;
                const rows = params
                  .filter(p => p.value != null && p.value !== '-')
                  // Neuestes Jahr oben, der Ø (letzte Serie) ganz unten.
                  .sort((a, b) => (a.seriesIndex === total) - (b.seriesIndex === total) || b.seriesIndex - a.seriesIndex)
                  .map(p => {
                    const value = typeof p.value === 'object' ? p.value.value : p.value;
                    const partial = p.seriesName === String(my.years[0].year) && m === my.cutMonth
                      ? ` (${t('bis {cut}', {cut: my.cutLabel})})` : '';
                    return `${p.marker}${escapeHtml(p.seriesName)}: <strong>${escapeHtml(format(value))}</strong>${partial}`;
                  });
                const reference = my.currentReference ? my.currentReference[m] : null;
                const delta = this.multiYearDelta(my.years[0].monthly[m], reference);
                const deltaRow = delta ? `<br>${t('{year} zum Ø: {delta}', {year: my.years[0].year, delta})}` : '';
                return `<strong>${MONTHS[m]}</strong><br>${rows.join('<br>')}${deltaRow}`;
              },
            },
            series: echartsSeries,
          }, true);
          chartInstance.resize();
        },

        // Donut statt Zeitverlauf ("Darstellungsart") — ein Anteil je Serie
        // aus GENAU EINEM aggregierten Wert (donutAggregation: Summe/
        // Durchschnitt/Letzter Wert), keine Zeitachse. Nutzt this.series
        // direkt (dieselben rohen, ungebuckelten Punkte wie seriesStats()
        // für die Legende) statt der resampelten preparedPoints aus render()
        // — eine Bucket-Verfeinerung ergibt für einen einzigen Werte je
        // Serie keinen Sinn. Dieselbe Radius-/Emphasis-/Tooltip-Konfiguration
        // wie #storage-pie (statistik.js) und .edash-share-donut
        // (energiedashboard.js), damit ein Donut in der ganzen App gleich
        // aussieht — inklusive label:show:false: die Namen stehen bereits in
        // der Legende darunter (chart-legend/chart-legend-table, unverändert
        // wiederverwendet), eine zweite Beschriftung im Ring selbst wäre
        // Redundanz.
        // Ausgelagert aus renderDonut(), damit exportCsv() im Donut-Modus
        // GENAU denselben Wert exportiert, der im Ring steckt — seriesStats()
        // (Legende) wäre hier keine verlässliche Quelle: deren sum-Feld ist
        // bei Nicht-Zähler-/Nicht-Schalter-Entitäten bewusst null (siehe dort),
        // während der Donut trotzdem einen Summenwert zeichnet.
        donutValueFor(s) {
          const values = s.points.map(p => p.value).filter(Number.isFinite);
          if (!values.length) return 0;
          if (this.donutAggregation === 'average') return values.reduce((sum, v) => sum + v, 0) / values.length;
          if (this.donutAggregation === 'last') return values[values.length - 1];
          return values.reduce((sum, v) => sum + v, 0);
        },
        // Zustände: ein Donut je Entität nebeneinander, Anteile je Zustand
        // (Mockup "Chart-Editor mit mehreren Zustands-Entitäten"). Schalter
        // daneben fallen hier heraus — ihr Donut ist ein Anteil am Ganzen
        // über Entitäten, das lässt sich nicht in dieselbe Reihe stellen.
        // Anteile oder Wechsel je Zustands-Entität (state-entities.js barPanels()).
        renderStateBarPanels() {
          if (!chartInstance) chartInstance = newChartInstance();
          const css = getComputedStyle(document.body);
          const rows = this.series
            .filter(s => s.aggregation_type === 'state' && !this.legendHiddenIds.includes(s.entity_id))
            .map(s => ({
              name: this.entityNames[s.entity_id] || s.friendly_name,
              states: s.states,
              buckets: StateEntities.bucketsForSeries(s, this.range, this.windowEnd),
            }));
          // Ab zwei Entitäten wächst die Höhe mit: sonst wären die Diagramme
          // zu flach für ihre Achsenbeschriftung.
          document.getElementById('chart').style.height = rows.length > 1 ? `${Math.max(420, rows.length * 190)}px` : '';
          chartInstance.resize();
          chartInstance.setOption({
            ...StateEntities.barPanels(rows, {
              mode: this.stateMode, range: this.range, windowStart: this.windowStart, periodEnd: this.periodEnd,
            }),
            toolbox: toolboxOption(this.exportFilename, css.getPropertyValue('--surface'), css.getPropertyValue('--ink-faint')),
          }, true);
          chartInstance.resize();
        },
        // Heatmap: eine je Zustands-Entität (state-entities.js heatmapPanels()).
        renderStateHeatmapPanels() {
          if (!chartInstance) chartInstance = newChartInstance();
          const css = getComputedStyle(document.body);
          const rows = this.heatmapRows;
          // Ab zwei Entitäten wächst die Höhe mit, wie bei Anteilen/Wechsel.
          document.getElementById('chart').style.height = rows.length > 1 ? `${Math.max(420, rows.length * 260)}px` : '';
          chartInstance.resize();
          chartInstance.setOption({
            ...StateEntities.heatmapPanels(rows),
            toolbox: toolboxOption(this.exportFilename, css.getPropertyValue('--surface'), css.getPropertyValue('--ink-faint')),
          }, true);
          chartInstance.resize();
        },
        // Sichtbare Zustands-Entitäten mit Zellen und gezeichnetem Zustand.
        get heatmapRows() {
          return this.series
            .filter(s => s.aggregation_type === 'state' && s.cells && !this.legendHiddenIds.includes(s.entity_id))
            .map(s => ({
              name: this.entityNames[s.entity_id] || s.friendly_name,
              states: s.states,
              cells: s.cells,
              idx: StateEntities.heatmapIndexFor(s.cells, s.states, this.heatmapStates[s.entity_id]),
            }))
            .filter(row => row.idx !== null);
        },
        // Ob ein Zustand in der Legende der gezeichnete ist (nur in der Heatmap
        // gibt es überhaupt einen; "nicht verfügbar" ist keiner).
        heatmapChipActive(entityId, idx) {
          const s = this.series.find(x => x.entity_id === entityId);
          if (!s || !s.cells) return false;
          return StateEntities.heatmapIndexFor(s.cells, s.states, this.heatmapStates[entityId]) === idx;
        },
        // Klick auf einen Zustand in der Legende wählt ihn für diese Entität.
        pickHeatmapState(entityId, idx) {
          if (this.stateMode !== 'heatmap' || idx === StateEntities.UNAVAILABLE) return;
          const s = this.series.find(x => x.entity_id === entityId);
          if (!s) return;
          this.heatmapStates = {...this.heatmapStates, [entityId]: StateEntities.raw(s.states, idx)};
          this.render();
        },
        renderStateDonuts() {
          const css = getComputedStyle(document.body);
          const surface = css.getPropertyValue('--surface');
          const inkFaint = css.getPropertyValue('--ink-faint');
          const pattern = StateEntities.unavailablePattern();
          const rows = this.series.filter(s => s.aggregation_type === 'state' && !this.legendHiddenIds.includes(s.entity_id));
          const width = 100 / Math.max(rows.length, 1);
          // Mitte: größter Zustand in Ruhe, beim Überfahren der Wert der Scheibe (StateEntities.stateCenter()).
          const centers = rows.map(s => StateEntities.stateCenter(this.stateRowsFor(s)));
          const showCenter = StateEntities.centerFits(chartInstance, 38);
          const centerCss = getComputedStyle(document.body);
          chartInstance.setOption({
            graphic: StateEntities.centerGraphicAt(
              rows.map((s, k) => ({x: chartInstance.getWidth() * (width * k + width / 2) / 100, y: chartInstance.getHeight() * (rows.length > 1 ? 0.45 : 0.5)})),
              centers.map(c => showCenter ? c.resting : null),
              centerCss.getPropertyValue('--ink').trim(), centerCss.getPropertyValue('--ink-muted').trim(),
              rows.length > 1 ? {main: 16, sub: 11} : undefined),
            toolbox: toolboxOption(this.exportFilename, surface, inkFaint),
            tooltip: {trigger: 'item', appendToBody: true},
            series: rows.map((s, k) => ({
              type: 'pie',
              radius: ['38%', '62%'],
              center: [`${width * k + width / 2}%`, rows.length > 1 ? '45%' : '50%'],
              avoidLabelOverlap: true,
              label: {show: false},
              labelLine: {show: false},
              itemStyle: {borderColor: surface, borderWidth: 2},
              tooltip: {
                formatter: p => {
                  const raw = StateEntities.raw(s.states, p.data.idx);
                  const rawPart = raw && raw !== p.name ? ` <span style="opacity:.6">${escapeHtml(raw)}</span>` : '';
                  const name = escapeHtml(this.entityNames[s.entity_id] || s.friendly_name);
                  return `${name}<br>${p.marker} <strong>${escapeHtml(p.name)}</strong>${rawPart}<br>${NumberFormat.fmtDuration(p.value)} (${fmtNum(p.percent, 1)} %)`;
                },
              },
              data: this.stateRowsFor(s).map(row => ({
                name: row.label, value: row.seconds, idx: row.idx,
                itemStyle: {color: StateEntities.fill(row.idx, pattern)},
              })),
            })),
            // Name unter dem Donut nur, wenn mehrere nebeneinander stehen.
            // title statt graphic: textAlign 'center' zentriert den Text auf
            // left, bei graphic setzt left die linke Kante.
            title: rows.length > 1 ? rows.map((s, k) => ({
              text: this.entityNames[s.entity_id] || s.friendly_name,
              left: `${width * k + width / 2}%`,
              top: '86%',
              textAlign: 'center',
              textStyle: {
                color: css.getPropertyValue('--ink-muted').trim(),
                fontFamily: css.getPropertyValue('--font-sans').trim() || 'sans-serif',
                fontSize: 12,
                fontWeight: 'normal',
              },
            })) : [],
          }, true);
          StateEntities.bindCenterAt(chartInstance, showCenter ? centers.map(c => c.items) : [], showCenter ? centers.map(c => c.resting) : []);
          chartInstance.resize();
        },
        // Text in der Ringmitte (Mockup „Donut“): in Ruhe die Summe bzw. bei einem Schalter die Einschaltdauer,
        // beim Überfahren einer Scheibe deren Wert. items[i] = {main, sub} je Scheibe, resting = {main, sub} oder null.
        donutCenterGraphic(text) {
          const css = getComputedStyle(document.body);
          return StateEntities.centerGraphic(text, css.getPropertyValue('--ink').trim(), css.getPropertyValue('--ink-muted').trim());
        },
        bindDonutCenter(items, resting) { StateEntities.bindCenter(chartInstance, items, resting); },
        renderDonut() {
          if (!chartInstance) chartInstance = newChartInstance();
          if (this.hasState) { this.renderStateDonuts(); return; }
          const surface = getComputedStyle(document.body).getPropertyValue('--surface');
          const inkFaint = getComputedStyle(document.body).getPropertyValue('--ink-faint');
          if (this.singleSwitch) {
            const rows = this.singleSwitchRows();
            const total = rows.reduce((sum, row) => sum + row.seconds, 0);
            const items = rows.map(row => ({main: NumberFormat.fmtDuration(row.seconds), sub: `${row.label} · ${fmtNum(total ? row.seconds / total * 100 : 0, 1)} %`}));
            chartInstance.setOption({
              toolbox: toolboxOption(this.exportFilename, surface, inkFaint),
              legend: {show: false},
              tooltip: {trigger: 'item', formatter: StateEntities.onOffTooltip, appendToBody: true},
              series: [StateEntities.onOffSeries(rows, this.colorFor(this.series[0].entity_id), surface, inkFaint.trim())],
              graphic: this.donutCenterGraphic(items[0]),
            }, true);
            this.bindDonutCenter(items, items[0]);
            chartInstance.resize();
            return;
          }
          const data = this.series.map(s => ({
            name: this.entityNames[s.entity_id] || s.friendly_name,
            value: Math.max(0, this.donutValueFor(s)),
            itemStyle: {color: this.colorFor(s.entity_id)},
          }));
          // Serien-Umschalter der Legende (toggleLegendItem()/legendHiddenIds)
          // wirkt bei type:'pie' auf einzelne DATENPUNKTE statt auf ganze
          // Serien — ECharts behandelt jeden data-Eintrag wie einen eigenen
          // Legendeneintrag (per name), legendToggleSelect trifft darüber
          // trotzdem genau den richtigen Slice. Ohne dieses (unsichtbare,
          // show:false — wie im Zeitverlauf-Zweig oben) legend-Objekt hätte
          // die Aktion nichts zum Umschalten: die Legendenzeile blendete sich
          // dann selbst ab, ohne den Ring zu ändern.
          const legendSelected = {};
          this.series.forEach(s => {
            legendSelected[this.entityNames[s.entity_id] || s.friendly_name] = !this.legendHiddenIds.includes(s.entity_id);
          });
          // Mitte: Wert und Anteil der überfahrenen Scheibe; in Ruhe die Summe, aber nur, wenn sie etwas
          // bedeutet (Aggregation „Summe“ und alle Serien in derselben Einheit bzw. alle Dauern).
          const valueText = (s, v) => this.isDurationSeries(s) ? NumberFormat.fmtDuration(v) : `${fmtNum(v, this.effectiveDecimals(s))}${s.unit ? ` ${s.unit}` : ''}`;
          const sum = data.reduce((acc, d) => acc + d.value, 0);
          const items = data.map((d, i) => ({main: valueText(this.series[i], d.value), sub: `${d.name} · ${fmtNum(sum ? d.value / sum * 100 : 0, 1)} %`}));
          const sameUnit = this.series.every(s => this.isDurationSeries(s)) || (this.series.every(s => !this.isDurationSeries(s)) && new Set(this.series.map(s => s.unit || '')).size === 1);
          const resting = this.donutAggregation === 'sum' && sameUnit ? {main: valueText(this.series[0], sum), sub: t('Summe')} : null;
          chartInstance.setOption({
            graphic: this.donutCenterGraphic(resting),
            toolbox: toolboxOption(this.exportFilename, surface, inkFaint),
            legend: {show: false, data: data.map(d => d.name), selected: legendSelected},
            tooltip: {
              trigger: 'item',
              formatter: p => {
                const s = this.series[p.dataIndex];
                if (!s) return '';  // verschwindende Scheibe (Legende): ohne Datenindex
                const unitHtml = s.unit ? ` ${escapeHtml(s.unit)}` : '';
                return `${p.marker} ${escapeHtml(p.name)}: <strong>${fmtNum(p.value, this.effectiveDecimals(s))}${unitHtml}</strong> (${fmtNum(p.percent, 1)} %)`;
              },
              appendToBody: true,
            },
            series: [{
              type: 'pie',
              radius: ['52%', '85%'],
              center: ['50%', '50%'],
              avoidLabelOverlap: true,
              label: {show: false},
              labelLine: {show: false},
              itemStyle: {borderColor: surface, borderWidth: 2},
              emphasis: {scaleSize: 6, itemStyle: {shadowBlur: 12, shadowColor: 'rgba(0,0,0,0.25)'}},
              data,
            }],
          }, true);
          this.bindDonutCenter(items, resting);
          chartInstance.resize();
        },

        // "CSV" (Titelzeile) — dieselbe Blob-Download-Technik wie
        // exportCsv() in table_editor.js (Semikolon-Trennzeichen, BOM,
        // Anführungszeichen je Zelle), hier zwei Formen statt eines festen
        // Zeilen/Spalten-Rasters: im Donut GENAU der Wert, der im Ring
        // steckt (donutValueFor(), eine Zeile je Entität) — Zeitstempel gäbe
        // es dort nicht, jede Serie ist ja schon auf einen Wert reduziert.
        // Sonst (Zeitverlauf UND Zeitstrahl) ein Zeitstempel-Raster über die
        // Vereinigung aller Serien-Zeitstempel, eine Spalte je Entität.
        exportCsv() {
          const csvEscape = s => `"${String(s).replace(/"/g, '""')}"`;
          const lines = [];
          if (this.donut && this.hasState) {
            // Zustände: eine Zeile je Entität und Zustand, mit Text statt Index.
            lines.push([t('Entität'), t('Zustand'), t('Dauer'), t('Anteil')].map(csvEscape).join(';'));
            this.series.filter(s => s.aggregation_type === 'state').forEach(s => {
              const name = this.entityNames[s.entity_id] || s.friendly_name;
              this.stateRowsFor(s).forEach(row => {
                lines.push([name, row.label, NumberFormat.fmtDuration(row.seconds), StateEntities.fmtShare(row.share)].map(csvEscape).join(';'));
              });
            });
          } else if (this.donut && this.singleSwitch) {
            const name = this.entityNames[this.series[0].entity_id] || this.series[0].friendly_name;
            lines.push([t('Entität'), t('Zustand'), t('Dauer'), t('Anteil')].map(csvEscape).join(';'));
            const rows = this.singleSwitchRows();
            const total = rows.reduce((sum, row) => sum + row.seconds, 0);
            rows.forEach(row => {
              lines.push([name, row.label, NumberFormat.fmtDuration(row.seconds), StateEntities.fmtShare(total ? row.seconds / total * 100 : 0)].map(csvEscape).join(';'));
            });
          } else if (this.donut) {
            lines.push([t('Entität'), t('Wert')].map(csvEscape).join(';'));
            this.series.forEach(s => {
              const name = this.entityNames[s.entity_id] || s.friendly_name;
              const value = fmtNum(this.donutValueFor(s), this.effectiveDecimals(s)) + (s.unit ? ` ${s.unit}` : '');
              lines.push([name, value].map(csvEscape).join(';'));
            });
          } else {
            const tsSet = new Set();
            this.series.forEach(s => s.points.forEach(p => tsSet.add(p.ts)));
            const timestamps = [...tsSet].sort((a, b) => a - b);
            const names = this.series.map(s => this.entityNames[s.entity_id] || s.friendly_name);
            lines.push([t('Zeit'), ...names].map(csvEscape).join(';'));
            // Je Serie einmal nachschlagbar: eine Suche je Zeitstempel fror den Tab bei Minutenwerten minutenlang ein.
            const byTs = this.series.map(s => new Map(s.points.map(p => [p.ts, p])));
            timestamps.forEach(ts => {
              const row = [new Date(ts * 1000).toLocaleString(LOCALE)];
              this.series.forEach((s, i) => {
                const p = byTs[i].get(ts);
                if (s.aggregation_type === 'state') {
                  row.push(p && Number.isFinite(p.value) ? StateEntities.label(s.states, Math.round(p.value)) : '');
                  return;
                }
                row.push(p && Number.isFinite(p.value) ? fmtNum(p.value, this.effectiveDecimals(s)) : '');
              });
              lines.push(row.map(csvEscape).join(';'));
            });
          }
          const blob = new Blob(['﻿' + lines.join('\r\n')], {type: 'text/csv;charset=utf-8;'});
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = `${this.exportFilename}.csv`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          URL.revokeObjectURL(url);
        },

        async save() {
          // Enter im Namensfeld ruft save() direkt auf, am gesperrten Knopf vorbei: ohne diesen Wächter entstanden bei
          // Doppel-Enter oder Enter plus Klick zwei Einträge.
          if (this.saving) return;
          if (!this.name.trim()) { appAlert(t('Bitte einen Namen für das Chart angeben.')); return; }
          if (this.selectedEntityIds.length === 0) { appAlert(t('Bitte mindestens eine Entität auswählen.')); return; }
          // Ein bestehendes, zu großes Chart bleibt bearbeitbar: hier wird nur das Speichern mit klarer Meldung gesperrt.
          if (this.selectedEntityIds.length > MAX_ENTITIES) {
            appAlert(t('Maximal {max} Entitäten pro Chart. Bitte Entitäten entfernen, bevor du speicherst.', {max: MAX_ENTITIES}));
            return;
          }
          this.saving = true;
          this.savedMessage = '';
          // Nur Namen tatsächlich ausgewählter Entitäten mitschicken — eine
          // abgewählte Entität soll ihren früher gesetzten Anzeigenamen nicht
          // stumm für den Fall aufheben, dass sie später wieder angehakt wird.
          const entityNames = {};
          this.selectedEntityIds.forEach(id => {
            if (this.entityNames[id] && this.entityNames[id].trim()) entityNames[id] = this.entityNames[id].trim();
          });
          const body = {
            name: this.name.trim(),
            entity_ids: this.selectedEntityIds,
            range_key: this.range,
            continuous: this.continuous,
            period_anchor: this.periodAnchorForSave,
            // Vergleich samt Langzeit-/Vorjahr-Erweiterungen, siehe
            // compare_settings_or_400() in chart_period.py.
            compare_settings: {
              compare: this.compare, mode: this.compareMode,
              years: this.compareYears, average: this.multiYearAverage,
              cumsum: this.compareCumsum, target: this.compareSollEntityId || null,
            },
            entity_names: entityNames,
            // Nur ausgeblendete IDs mitschicken, die überhaupt noch ausgewählt
            // sind — sonst hielte eine abgewählte Entität ihren Ausblend-Zustand
            // stumm fest, bis sie irgendwann wieder angehakt wird.
            hidden_entity_ids: this.hiddenEntityIds.filter(id => this.selectedEntityIds.includes(id)),
            resolution_preset: this.resolutionPreset,
            dynamic_y_axis: this.dynamicYAxis,
            chart_stats: this.chartStats,
            legend_metrics: this.legendMetrics,
            legend_style: this.legendStyle,
            legend_size: this.legendSize,
            chart_type: this.donut ? 'donut' : (this.timeline ? (this.hasState ? (this.heatmapWanted ? 'heatmap' : (this.stateChosen ? this.stateMode : 'auto')) : 'timeline') : (this.allSwitch ? 'bar' : 'auto')),
            heatmap_states: this.heatmapStates,
            series_colors: this.seriesColors,
            stack_groups: this.stackGroups,
            chart_areas: this.filledAreas,
            series_style: this.seriesStyle,
            // Nur Schwellen ausgewählter Serien; der Server bereinigt ohnehin (thresholds_clean()).
            thresholds: Object.fromEntries(Object.entries(this.thresholds).filter(([id]) => this.selectedEntityIds.includes(id))),
            decimals: this.decimals,
            show_values: this.showValues,
            average_line: this.averageLine,
            area_fill: this.areaFill,
            show_points: this.showPoints,
            raw: this.raw,
            stacked: this.stacked,
            normalize: this.normalize,
            average_style: this.averageStyle,
            horizontal: this.horizontal,
            donut_aggregation: this.donutAggregation,
          };
          try {
            const url = CHART_ID ? `${BASE}/charts/${CHART_ID}` : `${BASE}/charts`;
            const res = await fetch(url, {
              method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
            });
            if (!res.ok) {
              const err = await res.json().catch(() => ({}));
              appAlert(err.detail || t('Speichern fehlgeschlagen.'));
              return;
            }
            const data = await res.json();
            // Nach dem Anlegen bleibt der Speichern-Knopf bis zum Seitenwechsel gesperrt: Sonst wurde er im finally wieder
            // frei, und ein zweiter Klick legte das Objekt doppelt an (Code-Review F-N6).
            if (!CHART_ID) {
              this._navigating = true;
              window.location.href = `${BASE}/charts/${data.id}`;
              return;
            }
            this.savedEntityIds = [...this.selectedEntityIds];
            this.chartAreas = this.filledAreas;
            this.savedMessage = t('✓ Gespeichert');
            this.editing = false;
            setTimeout(() => { this.savedMessage = ''; }, 2000);
          } catch (error) {
            // Netzwerkfehler: fetch() wirft nur dann; sonst bliebe nur der wieder freigegebene Knopf als Hinweis.
            appAlert(t('Speichern fehlgeschlagen.'));
          } finally {
            if (!this._navigating) this.saving = false;
          }
        },

        async deleteChart() {
          if (!await appConfirm(t('Dieses Chart wirklich löschen?'), {danger: true})) return;
          // Wie deleteTable() in table_editor.js: bei einem Fehler auf der
          // Seite bleiben, statt zur Liste zu springen, in der das Chart steht.
          let response;
          try {
            response = await fetch(`${BASE}/charts/${CHART_ID}/delete`, {method: 'POST'});
          } catch (e) {
            response = null;
          }
          if (!response || !response.ok) {
            appAlert(t('Löschen fehlgeschlagen.'));
            return;
          }
          window.location.href = `${BASE}/charts`;
        },

        // Verwirft unsaved Änderungen. Ohne CHART_ID gibt es keinen
        // gespeicherten Stand, zu dem zurückgekehrt werden könnte — dann
        // direkt zur Chart-Liste. Mit CHART_ID: neu laden statt jedes
        // reaktive Feld (Entitäten, Reihenfolge, Auflösung, Darstellung,
        // Vergleich, Legende, …) einzeln zurückzusetzen, garantiert exakt
        // den zuletzt gespeicherten Stand.
        cancelEdit() {
          if (!CHART_ID) { window.location.href = `${BASE}/charts`; return; }
          window.location.reload();
        },

        init() {
          // Ein vor diesem Fix gespeichertes Chart könnte noch
          // resolution_preset:"full" UND continuous:true gemeinsam tragen
          // (siehe onResolutionChange()/Optionen-Menü, die das ab jetzt nur
          // clientseitig verhindern) — hier einmalig vor dem ersten load()
          // bereinigen, statt das bei jedem Rendern erneut zu maskieren.
          if (this.resolutionPreset === 'full' && this.continuous) this.continuous = false;
          this.adoptGrouping();
          const shown = periodFromUrl();
          if (shown) {
            this.continuous = shown.continuous;
            this._rangeAnchorMs = shown.anchorMs ?? null;
            this.offset = shown.offset;
            if (shown.range !== this.range) this.applyRange(shown.range);
          }
          this.load();
          // Ausgeblendete Serien verschwinden auch aus der Liste unter dem Diagramm, beim Anpassen die ganze Liste.
          this.$watch('legendHiddenIds', () => this.updatePick());
          this.$watch('editing', () => this.updatePick());
          if (CHART_ID) {
            this._refreshTimer = setInterval(() => this.refreshTick(), 1000);
            document.addEventListener('visibilitychange', () => this.refreshTick());
          }
          window.addEventListener('resize', () => this.resizeChart());
          new ResizeObserver(() => this.resizeChart()).observe(document.getElementById('chart'));
          window.LegendSolo.bindGestures(this.$root, '[data-legend-entity]', item => this.soloLegendItem(item.dataset.legendEntity));
          this.$nextTick(() => setupEntityDrag(this));
        },
      };
    }
