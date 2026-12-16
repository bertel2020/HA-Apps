// Wetterdashboard: Kacheln und Vergleichstabelle (Heute, Gestern, Monat, Vormonat, Jahr — jeweils
// mit Vorjahr). Der Server rechnet alle Kennzahlen (POST wetterdashboard/table); dieses Skript
// formatiert und zeichnet nur. Kalenderangaben laufen über ServerTime in der Zeitzone des Servers.
(function () {
  const COLUMN_KEYS = ['heute', 'gestern', 'monat', 'vormonat', 'jahr'];
  const STORE_KEY = 'zeitarchiv.wetter.table';
  const LOCALE = window.ZA_FORMAT;
  const ZT = window.ServerTime;

  const formats = {
    dm: new Intl.DateTimeFormat(LOCALE, ZT.withZone({day: '2-digit', month: '2-digit'})),
    dmy: new Intl.DateTimeFormat(LOCALE, ZT.withZone({day: '2-digit', month: '2-digit', year: 'numeric'})),
    month: new Intl.DateTimeFormat(LOCALE, ZT.withZone({month: 'long'})),
    hm: new Intl.DateTimeFormat(LOCALE, ZT.withZone({hour: '2-digit', minute: '2-digit', hourCycle: 'h23'})),
    weekday: new Intl.DateTimeFormat(LOCALE, ZT.withZone({weekday: 'long'})),
  };
  const fmtDate = (format, ts) => format.format(new Date(ts * 1000));
  const num = (value, decimals) => NumberFormat.fmt(value, decimals);
  // Die Einheit „min“ kommt vom Server und steuert Logik (Nachkommastellen, Skalen); angezeigt wird sie als „Min.“, damit sie
  // nicht mit „mm“ verwechselt wird.
  const unitLabel = (unit) => (unit === 'min' ? t('Min.') : unit);

  // Auswahl-Namen (relativ) — im Tabellenkopf steht stattdessen der konkrete Zeitraum.
  function columnName(key) {
    return {
      heute: t('Heute'), gestern: t('Gestern'), monat: t('Dieser Monat'),
      vormonat: t('Letzter Monat'), jahr: t('Dieses Jahr'),
    }[key];
  }

  // Vergleichstabelle und Gruppen: element-table-render.js (dieselbe Datei zeichnet die Tabelle in der Lovelace-Karte).
  const {weatherComparison: renderTable, inGroup} = window.ElementTableRender;
  const {weatherMonthly, weatherCourse, weatherMatrix, pastOpacity, legendEntry} = window.ElementChartRender;
  // Gruppen: „wind“ = Reiter „Wind & Sonne“, „klima“ = Zusatzsensoren (Schlüssel „temperature:N“) auf „Temperatur & Klima“,
  // alles andere steht in der Übersicht.
  // Tabellen und Kachelreihen je Gruppe: x-ref-Namen wie in _wetter_view.html (tiles<Gruppe>, table[Wrap]<Gruppe>, Übersicht ohne Gruppenname).
  const GROUPS = ['basis', 'wind', 'klima'];
  // Breite Darstellung (experimentell): höchstens sechs Kacheln pro Zeile, sonst würden es bei 1440 px acht schmale.
  const WIDE_TILE_MAX_COLUMNS = document.documentElement.dataset.pageLayout === 'wide' ? 6 : 0;
  // Heizperioden in der Monatstabelle: 3; mit breiter Darstellung ab 1200 px 4, ab 1440 px 5 (ab 1200 px passen auch fünf
  // ohne Scrollen, aber die Spalten würden eng).
  const WIDE_TABLE = window.matchMedia('(min-width:1200px)');
  const WIDER_TABLE = window.matchMedia('(min-width:1440px)');
  // Streudiagramm und Kacheln: 4 Perioden, mit breiter Darstellung ab 1440 px 5 (wie die Monatstabelle).
  const heatChartCount = () => (document.documentElement.dataset.pageLayout === 'wide' && WIDER_TABLE.matches ? 5 : 4);
  const heatSeasonCount = () => {
    if (document.documentElement.dataset.pageLayout !== 'wide' || !WIDE_TABLE.matches) return 3;
    return WIDER_TABLE.matches ? 5 : 4;
  };
  const refName = (prefix, group) => prefix + (group === 'basis' && prefix !== 'tiles' ? '' : group.charAt(0).toUpperCase() + group.slice(1));

  // ---- Diagramme (Phase 2) ------------------------------------------------------------------
  // ECharts-Instanzen liegen außerhalb des Alpine-Objekts: ECharts verlässt sich intern auf
  // Objekt-Identität, ein Alpine-Proxy bricht das lautlos (wie bei den anderen Seiten).
  const charts = {};

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  // Ein CSS-Farbausdruck (auch color-mix) als „rgb(…)“, weil ECharts nur klassische Farbwerte versteht.
  function resolveColor(expression) {
    try {
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 1;
      const context = canvas.getContext('2d');
      // Canvas kennt keine var(--…): zuerst durch den Wert der Variablen ersetzen, sonst bleibt die Farbe schwarz.
      context.fillStyle = String(expression).replace(/var\((--[\w-]+)\)/g, (_, name) => cssVar(name) || 'transparent');
      context.fillRect(0, 0, 1, 1);
      const [r, g, b] = context.getImageData(0, 0, 1, 1).data;
      return `rgb(${r}, ${g}, ${b})`;
    } catch (e) {
      return expression;
    }
  }

  // Raumfarbe 1–8: die Diagrammfarbe; 9–16 heller, 17–24 dunkler (gleicher Farbton, damit viele Räume nie dieselbe Farbe teilen).
  function roomColorCss(number) {
    const n = Number(number);
    if (!Number.isInteger(n) || n < 1 || n > 24) return '';
    const base = 'var(--chart-' + ((n - 1) % 8 + 1) + ')';
    if (n <= 8) return base;
    return 'color-mix(in srgb, ' + base + (n <= 16 ? ' 55%, white)' : ' 60%, black)');
  }

  function scaledFont(size) {
    return Math.round(size * (parseFloat(cssVar('--font-scale')) || 1) * 10) / 10;
  }

  // Bei jedem Zeichnen frisch gelesen: ein Wechsel von Farbschema oder Schriftgröße gilt sofort.
  function palette() {
    return {
      cur: cssVar('--chart-1'), prev: cssVar('--chart-2'), cold: cssVar('--chart-3'),
      text: cssVar('--ink-muted'), faint: cssVar('--ink-faint'), grid: cssVar('--border'),
      ink: cssVar('--ink'), surface: cssVar('--surface'),
      // Tagesklassen der Sonne, dieselben Töne wie die Pillen im Tagesbild.
      sun: resolveColor(`color-mix(in srgb, ${cssVar('--chart-7')} 70%, ${cssVar('--surface')})`),
      sunSoft: resolveColor(`color-mix(in srgb, ${cssVar('--chart-7')} 30%, ${cssVar('--surface')})`),
      overcast: resolveColor(`color-mix(in srgb, ${cssVar('--ink-faint')} 40%, ${cssVar('--surface')})`),
    };
  }

  // Ein Diagramm folgt der Breite seines Kastens auch ohne Fenster-Ereignis (Reiter eben erst sichtbar, Scrollleiste erscheint,
  // Karte ändert ihre Breite): sonst blieb es bei der Breite des Zeichnens stehen und ließ rechts Leerraum.
  const observers = {};
  // Abgewählte Legendeneinträge, je Diagramm; werden wie die übrigen Einstellungen im Browser gemerkt.
  const legendState = {...(readStore().legends || {})};
  const restoreLegend = (key, chart) => { if (legendState[key]) chart.setOption({legend: {selected: legendState[key]}}); };

  function chartFor(key, element) {
    if (charts[key] && charts[key].getDom() !== element) {
      charts[key].dispose();
      delete charts[key];
      if (observers[key]) observers[key].disconnect();
    }
    if (!charts[key]) {
      charts[key] = echarts.init(element);
      // Die Legendenauswahl überlebt das Neuzeichnen (z. B. nach geänderter Heizgrenze), sonst springt sie auf den Urzustand.
      charts[key].on('legendselectchanged', (event) => { legendState[key] = {...event.selected}; writeStore({legends: legendState}); });
      if (typeof ResizeObserver === 'function') {
        observers[key] = new ResizeObserver(() => { if (charts[key] && element.clientWidth) charts[key].resize(); });
        observers[key].observe(element);
      }
    }
    return charts[key];
  }

  window.addEventListener('resize', () => Object.values(charts).forEach((chart) => chart.resize()));

  const monthFormat = (style) => new Intl.DateTimeFormat(LOCALE, {month: style, timeZone: 'UTC'});
  const monthName = (month, style) => monthFormat(style).format(new Date(Date.UTC(2000, month - 1, 15)));
  const MONTH_LENGTHS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  const MONTH_STARTS = MONTH_LENGTHS.map((_len, index) => MONTH_LENGTHS.slice(0, index).reduce((a, b) => a + b, 0));

  // Platz 0..364 im Nicht-Schaltjahr -> {month 1..12, day}
  function slotDate(slot) {
    let month = 11;
    while (MONTH_STARTS[month] > slot) month--;
    return {month: month + 1, day: slot - MONTH_STARTS[month] + 1};
  }

  // Datum eines Platzes; in UTC formatiert, damit die Zeitzone des Browsers kein Datum verschiebt.
  const utcDayMonth = new Intl.DateTimeFormat(LOCALE, {day: '2-digit', month: '2-digit', timeZone: 'UTC'});
  const utcDate = new Intl.DateTimeFormat(LOCALE, {day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC'});
  const utcDateShort = new Intl.DateTimeFormat(LOCALE, {day: '2-digit', month: '2-digit', year: '2-digit', timeZone: 'UTC'});
  const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
  const MAX_TEMP_SPAN_DAYS = 3660;  // eigener Zeitraum: höchstens zehn Jahre (wie der Server)
  const MAX_PRECIP_HOURS_SPAN_DAYS = 92;  // Stundenchart des Niederschlags: höchstens drei Monate (wie der Server)
  const MAX_PV_SPAN_DAYS = 92;  // PV und Helligkeit: höchstens drei Monate (wie der Server)
  // Spalten der Jahr×Tag-Matrix: ein Schaltjahr, damit der 29.02. eine eigene Spalte hat.
  const slotLabel = (slot) => {
    const {month, day} = slotDate(slot);
    return utcDayMonth.format(new Date(Date.UTC(2025, month - 1, day)));
  };

  function axisStyle(colors) {
    return {
      axisLine: {lineStyle: {color: colors.grid}}, axisTick: {show: false},
      axisLabel: {color: colors.text, fontSize: scaledFont(11)},
      splitLine: {lineStyle: {color: colors.grid}},
    };
  }

  const gridBox = {left: 8, right: 16, top: 34, bottom: 8, containLabel: true};

  // Auf schmalen Bildschirmen bricht die Legende in zwei Zeilen um und braucht mehr Platz über dem Diagramm.
  const gridFor = (element, extra) => ({...gridBox, top: element.clientWidth < 520 ? 74 : 34, ...extra});

  // Viele Legendeneinträge brechen in mehrere Zeilen um (Handy, viele Räume): der Kopf über dem Diagramm
  // wächst mit, sonst läuft die Legende in die Linien. Breite je Eintrag grob geschätzt (Symbol + Text + Abstand).
  // Breite des Diagramms; ist es gerade verborgen (Reiter nicht aktiv), zählt die des Elternelements oder des Fensters,
  // sonst würde jeder Legendeneintrag als eigene Zeile gerechnet und das Diagramm riesig.
  function chartWidth(element) {
    let node = element;
    while (node && !node.clientWidth) node = node.parentElement;
    return (node && node.clientWidth) || Math.max(window.innerWidth - 48, 280);
  }

  // Die Höhe des Diagramms wächst um den Platz, den die Legende über das Mindestmaß hinaus braucht (Zeichenfläche bleibt gleich groß).
  function growForLegend(element, grid, minTop) {
    element.style.height = '';
    const base = element.clientHeight;
    const extra = Math.max(0, grid.top - minTop);
    if (base && extra) element.style.height = (base + extra) + 'px';
  }

  function gridForLegend(element, names, extra, minTop) {
    const font = scaledFont(12);
    const width = Math.max(chartWidth(element) - 16, 120);
    let rows = 1;
    let used = 0;
    names.forEach((name) => {
      const item = 18 + 5 + String(name).length * font * 0.58 + 10;
      if (used && used + item > width) { rows += 1; used = 0; }
      used += item;
    });
    return gridFor(element, {top: Math.max(minTop || (chartWidth(element) < 520 ? 74 : 34), rows * (font + 10) + 10), ...extra});
  }

  function legendBox(colors, data) {
    return {data, top: 0, textStyle: {color: colors.text, fontSize: scaledFont(12)}, itemWidth: 18, itemHeight: 8};
  }

  function tooltipBox(colors, formatter) {
    return {
      trigger: 'axis', confine: true, formatter,
      backgroundColor: colors.surface, borderColor: colors.grid,
      textStyle: {color: colors.ink, fontSize: scaledFont(12)},
    };
  }

  // Gerundete Schrittweite (1, 2, 5 mal Zehnerpotenz) für eine Achse; mindestens 0,1.
  function niceStep(raw) {
    if (!(raw > 0)) return 1;
    const power = Math.pow(10, Math.floor(Math.log10(raw)));
    const unit = raw / power;
    return Math.max(0.1, (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10) * power);
  }

  function nullable(values, scale) {
    return values.map((value) => (value == null ? null : value * scale));
  }

  // Zuletzt geladene Tabellendaten (außerhalb des Alpine-Objekts), damit das Umschalten der Differenz nicht neu lädt.
  let lastTable = null;

  function readStore() {
    try {
      return JSON.parse(localStorage.getItem(STORE_KEY) || '{}') || {};
    } catch (e) {
      return {};
    }
  }

  function writeStore(value) {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify({...readStore(), ...value}));
    } catch (e) {
      // Privatmodus o. Ä.: die Auswahl gilt dann nur bis zum Neuladen.
    }
  }

  // Symbole der Wetterlage: feste Zeichenfolgen ohne Nutzdaten, daher als HTML einsetzbar.
  const ICON_ATTR = 'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"';
  const LAGE_ICONS = {
    sun: `<svg viewBox="0 0 48 48" ${ICON_ATTR}><circle cx="24" cy="24" r="8.5" fill="currentColor" fill-opacity=".18"/><path d="M24 5v6M24 37v6M5 24h6M37 24h6M10.6 10.6l4.2 4.2M33.2 33.2l4.2 4.2M37.4 10.6l-4.2 4.2M14.8 33.2l-4.2 4.2"/></svg>`,
    part: `<svg viewBox="0 0 48 48" ${ICON_ATTR}><circle cx="19" cy="18" r="6.5" fill="currentColor" fill-opacity=".18"/><path d="M19 4.5v3M6.5 18h3M9.9 8.9l2.1 2.1M28.1 8.9L26 11M30.5 18h3"/><path d="M17 40h20a7 7 0 0 0 .8-13.9A9 9 0 0 0 20.6 28 6 6 0 0 0 17 40z" fill="var(--surface)" stroke="var(--ink-muted)"/></svg>`,
    cloud: `<svg viewBox="0 0 48 48" ${ICON_ATTR}><path d="M14 36h21a8 8 0 0 0 .9-15.9A11 11 0 0 0 15 22.5 7 7 0 0 0 14 36z" fill="currentColor" fill-opacity=".14"/></svg>`,
    rain: `<svg viewBox="0 0 48 48" ${ICON_ATTR}><path d="M14 30h21a8 8 0 0 0 .9-15.9A11 11 0 0 0 15 16.5 7 7 0 0 0 14 30z" fill="currentColor" fill-opacity=".14"/><path d="M17 35l-2 6M25 35l-2 6M33 35l-2 6"/></svg>`,
    moon: `<svg viewBox="0 0 48 48" ${ICON_ATTR}><path d="M38 28.5A15 15 0 0 1 19.5 10 15 15 0 1 0 38 28.5z" fill="currentColor" fill-opacity=".16"/><path d="M33 8v5M30.5 10.5h5"/></svg>`,
    dusk: `<svg viewBox="0 0 48 48" ${ICON_ATTR}><path d="M12 34a12 12 0 0 1 24 0z" fill="currentColor" fill-opacity=".18"/><path d="M5 34h38M24 12v4M10 18l3 3M38 18l-3 3M14 40h20"/></svg>`,
    wind: `<svg viewBox="0 0 24 24" ${ICON_ATTR}><path d="M3 9h10a2.5 2.5 0 1 0-2.4-3.2M3 14h14a2.8 2.8 0 1 1-2.6 3.8M3 19h6"/></svg>`,
    drop: `<svg viewBox="0 0 24 24" ${ICON_ATTR}><path d="M12 3.5c3.6 4.2 6 7.2 6 10.2a6 6 0 0 1-12 0c0-3 2.4-6 6-10.2z" fill="currentColor" fill-opacity=".16"/></svg>`,
    temp: `<svg viewBox="0 0 24 24" ${ICON_ATTR}><path d="M10 14.2V5a2 2 0 1 1 4 0v9.2a4 4 0 1 1-4 0z"/><path d="M12 9v7"/></svg>`,
    bright: `<svg viewBox="0 0 24 24" ${ICON_ATTR}><circle cx="12" cy="12" r="4" fill="currentColor" fill-opacity=".16"/><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M18.7 5.3l-1.8 1.8M7.1 16.9l-1.8 1.8"/></svg>`,
    humid: `<svg viewBox="0 0 24 24" ${ICON_ATTR}><path d="M12 3.5c3.6 4.2 6 7.2 6 10.2a6 6 0 0 1-12 0c0-3 2.4-6 6-10.2z" fill="currentColor" fill-opacity=".16"/><path d="M9.5 15.5l5-4M9.7 12.2h.01M14.3 15.3h.01"/></svg>`,
    gauge: `<svg viewBox="0 0 24 24" ${ICON_ATTR}><path d="M4.5 17a8.5 8.5 0 1 1 15 0"/><path d="M12 13.5l3.6-4.2"/><circle cx="12" cy="14" r="1.4" fill="currentColor"/></svg>`,
    clock: `<svg viewBox="0 0 24 24" ${ICON_ATTR}><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>`,
    flame: `<svg viewBox="0 0 24 24" ${ICON_ATTR}><path d="M12 3c.5 3-3.5 5-3.5 9.2a3.5 3.5 0 0 0 7 0c0-1.4-.6-2.4-1.3-3.3 2.4.9 4.3 3.3 4.3 6.1a6.5 6.5 0 0 1-13 0C5.5 9 12 7 12 3z" fill="currentColor" fill-opacity=".16"/></svg>`,
    calendar: `<svg viewBox="0 0 24 24" ${ICON_ATTR}><rect x="4" y="5.5" width="16" height="14.5" rx="2.5" fill="currentColor" fill-opacity=".12"/><path d="M8 3.5v4M16 3.5v4M4 10h16"/></svg>`,
  };

  window.wetterDashboard = function wetterDashboard(precipModes) {
    return {
      ...YearRange.mixin,
      tab: 'overview',
      precipModes: precipModes || [],
      precipMode: (precipModes && precipModes[0]) || 'mm',
      precip: null,
      precipError: '',
      precipHours: null,       // Stundenwerte des Niederschlags für den Stichtag (Reiter Niederschlag, unten)
      precipHoursError: '',
      pcmp: null,              // Niederschlag im Vergleich: Tageswerte eines Zeitraums gegen den Vorzeitraum (Reiter Niederschlag)
      pcmpDays: 30,
      pcmpRange: null,         // eigener Zeitraum {start, end} statt der festen Tage
      pcmpRangeOpen: false,
      pcmpDraftStart: '',
      pcmpDraftEnd: '',
      pcmpRangeError: '',
      pcmpCompare: 'previous', // previous, year oder '' (kein Vergleich)
      pcmpError: '',
      precipPast: '5',       // Vergleichsjahre des Niederschlags: '3', '5', '10' oder 'all'
      tempCmp: null,
      // Abgewählte Räume der Vergleichsdiagramme (Namen); neue Räume sind zunächst sichtbar.
      roomsOff: [],
      // Legende der Vergleichsdiagramme am Handy: ab fünf Linien eingeklappt (je Diagramm: offen?) und die Angaben für den Schalter.
      cmpLegendOpen: {temps: false, humid: false},
      cmpLegend: {temps: {toggle: false, count: 0}, humid: {toggle: false, count: 0}},
      // Eingeklappte Etagen in der Tabelle „Zeiträume im Vergleich“ (Namen).
      floorsClosed: [],
      roomsClosed: [],
      tempDays: 30,
      tempRange: null,         // eigener Zeitraum {start, end} (ISO-Tage) statt der festen Tage
      tempRangeOpen: '',
      draftStart: '',
      draftEnd: '',
      tempRangeError: '',
      tempError: '',
      monthly: null,
      monthlyLoaded: false,  // einmal erfolgreich geladen: erst dann bleibt die Karte nach einem Ladefehler sichtbar
      monthlyError: false,
      monthlyMetric: 'temperature',
      // Tagesverlauf im Vergleich (Roadmap 1.59)
      course: null,
      courseMetric: 'temperature',
      courseMetrics: [],
      courseDays: 7,
      courseRange: null,       // eigener Zeitraum {start, end} (ISO-Tage) statt der festen Tage
      courseRangeOpen: false,
      courseDraftStart: '',
      courseDraftEnd: '',
      courseRangeError: '',
      courseCompare: 'previous',  // previous, year oder '' (kein Vergleich)
      courseError: '',
      band: true,
      longterm: null,
      longError: '',
      yearSel: 'all',        // Jahre-Auswahl des Reiters Langzeit („Letzte 5“, „Letzte 10“, „Alle“ oder „2019-2023“): gilt für Rekorde, Kenntage, Jahres-Matrix und Monatswerte
      hasConditions: false,
      conditions: null,
      _conditionsSeq: 0,
      hasSunhours: false,
      sunhours: null,
      sunhoursError: '',
      daylength: null,
      daylengthPast: '5',    // Vergleichsjahre der Tageslänge: '3', '5', '10' oder 'all'
      hasPv: false,
      pv: null,
      pvError: '',
      daylightDays: 14,        // Länge der Tabelle „Die letzten Tage im Vergleich“
      pvSel: null,
      pvHourMode: 'day',       // Stundendiagramm: 'day' (gewählter Tag) oder 'avg' (Mittel im Zeitraum)
      pvDays: 14,
      pvRange: null,           // eigener Zeitraum {start, end} statt der festen Tage
      pvRangeOpen: false,
      pvDraftStart: '',
      pvDraftEnd: '',
      pvRangeError: '',
      _sunhoursSeq: 0,
      hasDayimage: false,
      dayimage: null,
      dayimageError: '',
      heatWide: false,       // kippt an den Breitengrenzen der Heiz-Tabelle und löst das Neuzeichnen der Kacheln aus
      dayDlg: null,          // Dialog zu einer Tagesbild-Kachel: {cell, loading, error, data}
      hasDaylight: false,
      daylight: null,
      daylightError: '',
      _daylightSeq: 0,
      matrixMetric: 'avg',
      heat: null,
      heatOn: [],
      heatRoom: '20',
      heatLimit: '15',
      heatSeason: '',
      heatShown: 'auto',     // Heizperioden in Streudiagramm, Kacheln und Tabelle: 'auto' (nach Fensterbreite), '3', '5', '10' oder 'all'
      heatBySun: false,
      heatMetric: 'energy',
      heatSource: '',        // '' = laufende Zähler, sonst entity_id eines von Hand abgelesenen Zählers (Roadmap 1.82)
      heatRaw: null,
      heatError: '',
      matrix: null,
      tempYears: null,
      tempYearsMetric: 'temperature',
      tempYearsError: '',
      matrixError: '',

      columnKeys: COLUMN_KEYS,
      columns: [...COLUMN_KEYS],
      // Spaltenhervorhebung: Modus aus der Einrichtung (off, pairs, main, custom), die markierten Zeiträume je Browser.
      hlMode: (['off', 'pairs', 'main', 'custom'].includes((document.querySelector('[data-col-highlight]') || {dataset: {}}).dataset.colHighlight)
        ? document.querySelector('[data-col-highlight]').dataset.colHighlight : 'pairs'),
      hlCols: [],
      tableKeys: [],
      yearKeys: [],  // wählbare einzelne Jahre (vom Server, neueste zuerst)
      vorjahr: true,
      diff: true,
      // Nur der Mittelwert je Sensor statt Max, Min und Ø (Tabelle „Temperatur & Klima“).
      avgOnly: false,
      mode: 'bis_jetzt',
      tiles: [],
      tilesLoaded: false,
      // Letzter Abruf der Kacheln gescheitert; tilesDay = Stichtag der Werte, die gerade gezeigt werden.
      tilesError: false,
      tilesDay: null,
      tileCols: {basis: 4, wind: 3, klima: 3},
      // Einstellung „Weitere Sensoren“ (Kachelstil): eine Kachel je Raum statt je Sensor.
      foldable: false,
      roomColors: (() => { try { return JSON.parse((document.querySelector('[data-room-colors]') || {dataset: {}}).dataset.roomColors || '{}') || {}; } catch (e) { return {}; } })(),
      floorsStart: (document.querySelector('[data-floors-start]') || {dataset: {}}).dataset.floorsStart || 'open',
      roomOrder: (() => { try { return JSON.parse((document.querySelector('[data-room-order]') || {dataset: {}}).dataset.roomOrder || '{}') || {}; } catch (e) { return {}; } })(),
      // „Automatisch“ nimmt auf dem Handy (schmaler Bildschirm) die kleine Kachelgröße, sonst würde die Übersicht sehr lang.
      klimaMinTile: (() => {
        const host = document.querySelector('[data-klima-size]');
        if (!host) return 0;
        const phone = typeof window.matchMedia === 'function' && window.matchMedia('(max-width: 640px)').matches;
        if (phone && host.dataset.klimaSize === 'auto') {
          host.dataset.klimaSize = 'small';
          host.style.setProperty('--wt-room-min', '150px');
        }
        return {small: 90, medium: 110, large: 180}[host.dataset.klimaSize] || 0;
      })(),
      klimaRooms: (document.querySelector('[data-klima-tiles]') || {dataset: {}}).dataset.klimaTiles === 'room',
      tilesStand: '',
      tilesAt: null,
      error: '',
      _seq: 0,
      _tilesSeq: 0,
      _monthlySeq: 0,
      _courseSeq: 0,
      _pvSeq: 0,
      _tempsSeq: 0,
      _precipSeq: 0,
      _precipHoursSeq: 0,
      _pcmpSeq: 0,
      _matrixSeq: 0,

      init() {
        const saved = readStore();
        if (Array.isArray(saved.columns)) this.columns = saved.columns.filter((key) => COLUMN_KEYS.includes(key) || /^j\d{4}$/.test(key));
        if (Array.isArray(saved.hlCols)) this.hlCols = saved.hlCols.map(String);
        if (typeof saved.vorjahr === 'boolean') this.vorjahr = saved.vorjahr;
        if (typeof saved.diff === 'boolean') this.diff = saved.diff;
        if (typeof saved.avgOnly === 'boolean') this.avgOnly = saved.avgOnly;
        if (['3', '5', '10', 'all'].includes(String(saved.precipPast))) this.precipPast = String(saved.precipPast);
        if (['auto', '3', '5', '10', 'all'].includes(String(saved.heatShown))) this.heatShown = String(saved.heatShown);
        if (['3', '5', '10', 'all'].includes(String(saved.daylengthPast))) this.daylengthPast = String(saved.daylengthPast);
        if (saved.tempRange && ISO_DAY.test(saved.tempRange.start || '') && ISO_DAY.test(saved.tempRange.end || '')) this.tempRange = {start: saved.tempRange.start, end: saved.tempRange.end};
        if ([7, 30, 365].includes(saved.courseDays)) this.courseDays = saved.courseDays;
        if ([7, 30, 365].includes(saved.pcmpDays)) this.pcmpDays = saved.pcmpDays;
        if (saved.pcmpRange && ISO_DAY.test(saved.pcmpRange.start || '') && ISO_DAY.test(saved.pcmpRange.end || '')) this.pcmpRange = {start: saved.pcmpRange.start, end: saved.pcmpRange.end};
        if (['previous', 'year', ''].includes(saved.pcmpCompare)) this.pcmpCompare = saved.pcmpCompare;
        if ([7, 14, 30].includes(saved.pvDays)) this.pvDays = saved.pvDays;
        if (['day', 'avg'].includes(saved.pvHourMode)) this.pvHourMode = saved.pvHourMode;
        if ([7, 14, 30].includes(saved.daylightDays)) this.daylightDays = saved.daylightDays;
        if (saved.pvRange && ISO_DAY.test(saved.pvRange.start || '') && ISO_DAY.test(saved.pvRange.end || '')) this.pvRange = {start: saved.pvRange.start, end: saved.pvRange.end};
        if (saved.courseRange && ISO_DAY.test(saved.courseRange.start || '') && ISO_DAY.test(saved.courseRange.end || '')) this.courseRange = {start: saved.courseRange.start, end: saved.courseRange.end};
        if (['previous', 'year', ''].includes(saved.courseCompare)) this.courseCompare = saved.courseCompare;
        if (Array.isArray(saved.roomsOff)) this.roomsOff = saved.roomsOff.filter((name) => typeof name === 'string');
        if (saved.cmpLegendOpen && typeof saved.cmpLegendOpen === 'object') this.cmpLegendOpen = {temps: !!saved.cmpLegendOpen.temps, humid: !!saved.cmpLegendOpen.humid};
        if (Array.isArray(saved.floorsClosed)) this.floorsClosed = saved.floorsClosed.filter((name) => typeof name === 'string');
        if (Array.isArray(saved.roomsClosed)) this.roomsClosed = saved.roomsClosed.filter((name) => typeof name === 'string');
        if (/^(5|10|all|\d{4}-\d{4})$/.test(String(saved.kenntageRange))) this.yearSel = String(saved.kenntageRange);  // alter Schlüssel: die Wahl bleibt erhalten
        if (saved.mode === 'bis_jetzt' || saved.mode === 'komplett') this.mode = saved.mode;
        // Ausgeblendete Karten fehlen im Dokument: der erste vorhandene Reiter ist der Start, Diagramme ohne Karte laden nicht.
        const firstTab = this.$root.querySelector('[role="tab"]');
        if (firstTab) this.tab = firstTab.id.replace('wt-tab-', '');
        // ?tab=klima (Rücklink von der Entitätsseite) öffnet gleich diesen Reiter, soweit er vorhanden ist.
        const wanted = new URLSearchParams(window.location.search).get('tab');
        if (wanted && /^[a-z]+$/.test(wanted) && this.$root.querySelector('#wt-tab-' + wanted)) this.tab = wanted;
        if (this.tab !== 'overview') this.$nextTick(() => this.showTab(this.tab));
        this.loadTiles();
        this.loadTable();
        if (this.$root.querySelector('[x-ref="monthlyChart"]')) this.loadMonthly();
        const courseCard = this.$root.querySelector('[data-course-metrics]');
        if (courseCard) {
          try { this.courseMetrics = JSON.parse(courseCard.dataset.courseMetrics); } catch (e) { this.courseMetrics = []; }
          this.courseMetric = this.courseMetrics.includes(saved.courseMetric) ? saved.courseMetric : (this.courseMetrics[0] || 'temperature');
          if (this.courseMetrics.length) this.loadCourse();
        }
        this.hasConditions = !!this.$root.querySelector('[data-wt-conditions]');
        if (this.hasConditions) this.startConditions();
        // Die Karte „Tageslicht“ gibt es nur mit zugeordneter Rolle; $refs sind in init() noch nicht angelegt.
        this.hasSunhours = !!this.$root.querySelector('[x-ref="sunChart"]');
        this.hasDayimage = !!this.$root.querySelector('[data-wt-dayimage]');
        if (this.hasDayimage) this.loadDayimage();
        this.hasDaylight = !!this.$root.querySelector('[x-ref="daylightChart"]');
        this.hasPv = !!this.$root.querySelector('[x-ref="pvChart"]');
        const observer = new ResizeObserver(() => { if (this.$root.isConnected) this.layoutTiles(); });
        // Breite Darstellung: mehr Heizperioden in der Monatstabelle, sobald das Fenster breit genug ist.
        const redrawTable = () => {
          this.heatWide = !this.heatWide;
          if (this.$root.isConnected && this.heat) { this.drawHeatTable(); this.drawHeatScatter(); }
          if (this.$root.isConnected && this.precip) this.drawPrecipTable(palette());
        };
        WIDE_TABLE.addEventListener('change', redrawTable);
        WIDER_TABLE.addEventListener('change', redrawTable);
        for (const group of GROUPS) {
          const ref = this.$refs[refName('tiles', group)];
          if (ref) observer.observe(ref);
        }
        // Stichtag-Leiste des App-Standards: bei jeder Änderung die Tabelle neu laden.
        window.addEventListener('dashboard-stichtag', () => {
          // Nach dem Austausch der Seite (Einrichtung gespeichert) darf das alte Objekt nicht mehr zeichnen.
          if (!this.$root.isConnected) return;
          this.loadTiles();
          this.loadTable();
          // Die Karte liegt im Reiter „Wind & Sonne“: dort sofort neu laden, sonst beim nächsten Öffnen.
          if (this.hasDaylight) { this.daylight = null; if (this.tab === 'wind') this.loadDaylight(); }
          if (this.hasSunhours) { this.sunhours = null; if (this.tab === 'wind') this.loadSunhours(); }
          if (this.hasConditions) { this.conditions = null; this.loadConditions(); }
          // Die Stundenwerte zeigen den Stichtag; im Reiter Niederschlag sofort neu laden, sonst beim nächsten Öffnen.
          this.precipHours = null;
          if (this.tab === 'precip') this.loadPrecipHours();
        });
      },

      columnName,

      isHl(key) {
        return this.hlCols.includes(key);
      },

      // Stern im Menü „Spalten“: Zeitraum hervorheben oder nicht (nur im Modus „Eigene Auswahl“); zeichnet ohne neu zu laden.
      toggleHl(key) {
        this.hlCols = this.isHl(key) ? this.hlCols.filter((k) => k !== key) : [...this.hlCols, key];
        writeStore({hlCols: this.hlCols});
        this.highlightTables();
      },

      highlightTables() {
        for (const group of GROUPS) {
          window.ElementTableRender.applyColumnHighlight(this.$refs[refName('table', group)], {
            mode: this.hlMode, keys: this.tableKeys || [], selected: this.hlCols, vorjahr: !!(lastTable && lastTable.vorjahr),
          });
        }
      },

      toggleColumn(key) {
        this.columns = this.columns.includes(key)
          ? this.columns.filter((k) => k !== key)
          : [...this.columns, key];
        this.saveAndLoad();
      },

      // Gewählter Stichtag (JJJJ-MM-TT) oder null für heute — vom Store der Stichtag-Leiste.
      stichtag() {
        return Alpine.store('dashStichtag').date;
      },

      // Vorjahresvergleich: 'off' oder der Modus ('bis_jetzt'/'komplett'); schließt das Popover.
      setYoy(choice) {
        if (choice === 'off') this.vorjahr = false;
        else {
          this.vorjahr = true;
          this.mode = choice;
        }
        document.querySelectorAll('.wt-yoy-popover').forEach((popover) => popover.classList.remove('open'));
        this.saveAndLoad();
      },

      yoyLabel() {
        if (!this.vorjahr) return t('Vorjahr: Aus ▾');
        return (this.mode === 'komplett' ? t('Vorjahr: komplett') : t('Vorjahr: bis jetzt')) + ' ▾';
      },

      setMode(mode) {
        this.mode = mode;
        this.saveAndLoad();
      },

      // Differenzzeile unter den Werten ein- oder ausblenden; die Daten bleiben, nur die Tabelle wird neu gezeichnet.
      toggleDiff() {
        this.diff = !this.diff;
        writeStore({diff: this.diff});
        if (lastTable) this.paintTables(lastTable);
      },

      // Klick oder Enter auf den Kopf einer Etage oder eines Raums klappt ihn ein oder aus; ein Handler je Tabelle genügt, sie wird neu gezeichnet.
      bindFloors(table) {
        if (table._floorsBound) return;
        table._floorsBound = true;
        const toggle = (event) => {
          const head = event.target.closest('[data-floor], [data-room]');
          if (!head) return;
          if (event.type === 'keydown') {
            if (event.key !== 'Enter' && event.key !== ' ') return;
            event.preventDefault();
          }
          if (head.dataset.room !== undefined) this.toggleTableRoom(head.dataset.room);
          else this.toggleFloor(head.dataset.floor);
        };
        table.addEventListener('click', toggle);
        table.addEventListener('keydown', toggle);
      },

      toggleTableRoom(name) {
        this.roomsClosed = this.roomsClosed.includes(name) ? this.roomsClosed.filter((n) => n !== name) : [...this.roomsClosed, name];
        writeStore({roomsClosed: this.roomsClosed});
        if (lastTable) this.paintTables(lastTable);
      },

      toggleFloor(name) {
        this.floorsClosed = this.floorsClosed.includes(name) ? this.floorsClosed.filter((n) => n !== name) : [...this.floorsClosed, name];
        writeStore({floorsClosed: this.floorsClosed});
        if (lastTable) this.paintTables(lastTable);
      },

      toggleAvg() {
        this.avgOnly = !this.avgOnly;
        writeStore({avgOnly: this.avgOnly});
        if (lastTable) this.paintTables(lastTable);
      },

      tableRoomColors() {
        const out = {};
        Object.keys(this.roomColorNumbers()).forEach((name) => { out[name] = this.roomColorOf(name); });
        return out;
      },

      // Etagen (ohne Etagen: Räume) der Vergleichstabelle, für die Stufen „Alles zu“ und „Etagen auf, Räume zu“ und den Start der Tabelle.
      collapseTargets(data) {
        const rows = ((data && data.rows) || []).filter((row) => row.room && /^temperature:/.test(row.key));
        const floors = [...new Set(rows.map((row) => row.floor || '').filter(Boolean))];
        if (rows.some((row) => !row.floor)) floors.push('');
        const hasFloors = rows.some((row) => row.floor);
        const rooms = [...new Set(rows.map((row) => row.room))];
        return {floors: hasFloors ? floors : [], rooms: hasFloors ? [] : rooms, allRooms: rooms, hasFloors};
      },

      // Drei Stufen: alles auf, Etagen auf und Räume zu, alles zu. Ohne Etagen gibt es nur auf und zu.
      foldTargets(stage, data) {
        const targets = this.collapseTargets(data);
        if (stage === 'closed') return {floors: targets.floors, rooms: targets.rooms};
        if (stage === 'rooms') return {floors: [], rooms: targets.allRooms};
        return {floors: [], rooms: []};
      },

      // Welche Stufe gerade gilt; leer bei einer Mischung (einzelne Etagen oder Räume von Hand geändert).
      foldStage() {
        if (!lastTable) return '';
        const same = (a, b) => a.length === b.length && a.every((name) => b.includes(name));
        const targets = this.collapseTargets(lastTable);
        const stages = targets.hasFloors ? ['open', 'rooms', 'closed'] : ['open', 'closed'];
        return stages.find((stage) => {
          const wanted = this.foldTargets(stage, lastTable);
          return same(this.floorsClosed, wanted.floors) && same(this.roomsClosed, wanted.rooms);
        }) || '';
      },

      foldHasFloors() {
        return lastTable ? this.collapseTargets(lastTable).hasFloors : false;
      },

      setFold(stage) {
        const wanted = this.foldTargets(stage, lastTable);
        this.floorsClosed = wanted.floors;
        this.roomsClosed = wanted.rooms;
        writeStore({floorsClosed: this.floorsClosed, roomsClosed: this.roomsClosed});
        if (lastTable) this.paintTables(lastTable);
      },

      paintTables(data) {
        // Erstes Öffnen ohne gemerkte Wahl: die Vorgabe aus dem Setup gilt („zugeklappt“ klappt alle Etagen zu).
        if (data) {
          const found = this.collapseTargets(data);
          this.foldable = found.floors.length > 0 || found.rooms.length > 0;
        }
        if (!this._floorsSeeded && data) {
          this._floorsSeeded = true;
          if (this.floorsStart !== 'open' && !('floorsClosed' in readStore())) {
            const wanted = this.foldTargets(this.floorsStart, data);
            this.floorsClosed = wanted.floors;
            this.roomsClosed = wanted.rooms;
          }
        }
        for (const group of GROUPS) {
          const table = this.$refs[refName('table', group)];
          const wrap = this.$refs[refName('tableWrap', group)];
          if (!table) continue;
          table.innerHTML = renderTable(data, group, this.diff, {avgOnly: this.avgOnly, closedFloors: this.floorsClosed, closedRooms: this.roomsClosed, roomColors: this.tableRoomColors(), floorOrder: this.roomOrder.floors, roomOrder: this.roomOrder.rooms, interactive: true});
          this.bindFloors(table);
          this.tableKeys = data.columns.map((col) => col.key);
          window.ElementTableRender.applyColumnHighlight(table, {mode: this.hlMode, keys: this.tableKeys, selected: this.hlCols, vorjahr: !!data.vorjahr});
          // Scroll-Hinweis des App-Standards (.tbl-wrap.is-scrollable), nur wenn die Tabelle wirklich breiter ist.
          wrap.classList.toggle('is-scrollable', wrap.scrollWidth > wrap.clientWidth + 1);
        }
      },

      saveAndLoad() {
        writeStore({columns: this.columns, vorjahr: this.vorjahr, mode: this.mode});
        this.loadTable();
      },

      modeHint() {
        const base = this.mode === 'bis_jetzt'
          ? t('Laufende Zeiträume werden mit demselben Stück des Vorjahres verglichen. Abgeschlossene Zeiträume (Gestern, Letzter Monat) sind in beiden Fällen gleich.')
          : t('Laufende Zeiträume stehen neben dem kompletten Vorjahreszeitraum. Das Vorjahr hat dadurch mehr Spannweite und mehr Niederschlag.');
        const stichtag = this.stichtag();
        if (!stichtag) return base;
        const date = fmtDate(formats.dmy, Date.parse(stichtag + 'T12:00:00Z') / 1000);
        return `${base} ${t('Kacheln und Tabelle zeigen die Zeiträume zum {date}.', {date})}`;
      },

      // Titel der Karte: der gewählte Tag, in der Vergangenheit „Gestern“ oder „Rückblick“.
      cardTitle() {
        const stichtag = this.stichtag();
        if (!stichtag) return t('Heute');
        // "Gestern" nach dem Kalender des Servers, nicht des Browsers: Der Stichtag kommt vom Server (Mittag als Anker,
        // damit eine Zeitumstellung das Datum nicht verschiebt).
        const today = ZT.parts(Date.now() / 1000);
        const yesterday = ZT.parts(ZT.toEpoch(today.year, today.month, today.day - 1, 12));
        const iso = `${yesterday.year}-${String(yesterday.month).padStart(2, '0')}-${String(yesterday.day).padStart(2, '0')}`;
        return stichtag === iso ? t('Gestern') : t('Rückblick');
      },

      // Zeile unter dem Titel: Stand (heute) bzw. Tagesende (früherer Tag) und was ▼ ▲ bedeuten.
      standText() {
        if (this.tilesAt) return t('Tagesende · Tiefstwert ▼ und Höchstwert ▲ des Tages');
        return t('Stand {time}', {time: this.tilesStand}) + ' · ' + t('Tiefstwert ▼ und Höchstwert ▲ von heute');
      },

      // Rolle einer Kachel für ihre Farbe: Weitere Sensoren heißen „temperature:N“; mit der Einheit „%“ sind sie Feuchte.
      tileRole(tile) {
        const key = String(tile.key);
        if (!key.startsWith('temperature:')) return key;
        return tile.unit === '%' ? 'humidity' : 'temperature';
      },

      // Icon einer Kachel nach ihrer Rolle (Zusatztemperaturen heißen „temperature:N“).
      tileIcon(tile) {
        const icons = {
          temperature: 'temp', precip_mm: 'drop', precip_dur: 'rain', humidity: 'humid', pressure: 'gauge',
          wind: 'wind', gust: 'wind', radiation: 'bright', illuminance: 'sun',
        };
        // Ein weiterer Sensor mit „%“ heißt zwar „temperature:N“, misst aber Feuchte.
        if (String(tile.key).startsWith('temperature:') && tile.unit === '%') return 'humid';
        return icons[String(tile.key).split(':')[0]] || 'temp';
      },

      tileValue(tile) {
        const unit = (text) => (text ? `<small>${escapeHtml(text)}</small>` : '');
        const decimals = tile.decimals != null ? tile.decimals : 1;
        if (tile.kind === 'standard') {
          return tile.last == null ? '–' : escapeHtml(num(tile.last, decimals)) + unit(tile.unit);
        }
        if (tile.kind === 'counter') {
          return tile.today ? escapeHtml(num(tile.today.sum, 1)) + unit(tile.unit) : '–';
        }
        if (tile.kind === 'sunshine') {
          return tile.today ? escapeHtml(num(tile.today.hours, 1)) + unit('h') : '–';
        }
        return tile.today ? escapeHtml(num(tile.today.minutes, 0)) + unit(t('Min.')) : '–';
      },

      tileSub(tile) {
        const decimals = tile.decimals != null ? tile.decimals : 1;
        if (tile.kind === 'standard') {
          if (!tile.today) return '';
          // Strahlung fällt nachts auf 0: nur der Höchstwert.
          return tile.key === 'radiation'
            ? `▲ ${num(tile.today.max, decimals)}`
            : `▼ ${num(tile.today.min, decimals)}  ▲ ${num(tile.today.max, decimals)}`;
        }
        if (!tile.yesterday) return '';
        if (tile.kind === 'counter') {
          const values = {value: num(tile.yesterday.sum, 1), unit: tile.unit || ''};
          return this.tilesAt ? t('Vortag {value} {unit}', values) : t('gestern {value} {unit}', values);
        }
        if (tile.kind === 'sunshine') {
          const hours = {value: num(tile.yesterday.hours, 1)};
          return this.tilesAt ? t('Vortag {value} h', hours) : t('gestern {value} h', hours);
        }
        const minutes = {value: num(tile.yesterday.minutes, 0)};
        return this.tilesAt ? t('Vortag {value} Min.', minutes) : t('gestern {value} Min.', minutes);
      },

      // Was die Zeile unter dem Wert bedeutet (Tooltip der Kachel).
      tileTitle(tile) {
        if (this.tilesAt) {
          return tile.kind === 'standard'
            ? t('Dieser Tag: Tiefstwert ▼ und Höchstwert ▲. Ein Klick öffnet die Entität.')
            : t('Dieser Tag, darunter der Vortag. Ein Klick öffnet die Entität.');
        }
        return tile.kind === 'standard'
          ? t('Heute: Tiefstwert ▼ und Höchstwert ▲. Ein Klick öffnet die Entität.')
          : t('Heute bisher, darunter der gestrige Tag. Ein Klick öffnet die Entität.');
      },

      // Spaltenzahl so wählen, dass keine einzelnen Kacheln allein in der letzten Reihe stehen.
      layoutTiles() {
        for (const group of GROUPS) {
          const element = this.$refs[refName('tiles', group)];
          const count = this.tilesFor(group).length;
          if (!element || !count || !element.clientWidth) continue;
          const klima = group === 'klima';
          const maxColumns = klima && this.klimaMinTile && this.klimaMinTile < 150 && WIDE_TILE_MAX_COLUMNS ? (this.klimaMinTile < 100 ? 10 : 8) : WIDE_TILE_MAX_COLUMNS;
          this.tileCols[group] = WetterLayout.tileColumns(count, element.clientWidth, maxColumns, klima ? this.klimaMinTile : 0);
        }
      },

      // Kennzahlen-Raster (Niederschlag, Rekorde): höchstens vier Spalten, ohne einzelne Kachel in der letzten Reihe
      // (sechs Rekorde: 3+3). Schmale Bildschirme übernimmt das Stylesheet.
      kpiCols(count) {
        return WetterLayout.tileColumns(count, 640);
      },

      // Kacheln der weiteren Sensoren je Raum: Temperatur vor Feuchte, Räume in der Reihenfolge ihres ersten Sensors,
      // Sensoren ohne Raum einzeln am Ende. Gibt es mehrere Sensoren derselben Art im Raum, tragen sie ihren Namen.
      roomTiles() {
        const kindOf = (tile) => (tile.unit === '%' ? 'humid' : 'temp');
        const rooms = new Map();
        const loose = [];
        this.tilesFor('klima').forEach((tile) => {
          if (!tile.room) { loose.push(tile); return; }
          if (!rooms.has(tile.room)) rooms.set(tile.room, []);
          rooms.get(tile.room).push(tile);
        });
        const part = (tile, label) => ({
          key: tile.key, kind: kindOf(tile), icon: kindOf(tile) === 'humid' ? 'humid' : 'temp', label,
          value: this.tileValue(tile), sub: this.tileSub(tile),
          href: this.entityHref(tile.entity_id), title: this.tileTitle(tile),
        });
        const out = [];
        rooms.forEach((list, name) => {
          const count = {temp: list.filter((tile) => kindOf(tile) === 'temp').length, humid: list.filter((tile) => kindOf(tile) === 'humid').length};
          const ordered = [...list.filter((tile) => kindOf(tile) === 'temp'), ...list.filter((tile) => kindOf(tile) === 'humid')];
          out.push({
            key: 'room:' + name, name, floor: list[0].floor || '', loose: false, color: this.roomColorOf(name),
            parts: ordered.map((tile) => part(tile, count[kindOf(tile)] > 1 ? tile.label : (kindOf(tile) === 'humid' ? t('Luftfeuchte') : t('Temperatur')))),
          });
        });
        const floorRank = (floor) => { const i = (this.roomOrder.floors || []).indexOf(floor); return i < 0 ? (this.roomOrder.floors || []).length : i; };
        const roomRank = (name) => { const i = (this.roomOrder.rooms || []).indexOf(name); return i < 0 ? (this.roomOrder.rooms || []).length : i; };
        if ((this.roomOrder.floors || []).length || (this.roomOrder.rooms || []).length) {
          const indexed = out.map((entry, index) => ({entry, index}));
          indexed.sort((a, b) => floorRank(a.entry.floor) - floorRank(b.entry.floor) || roomRank(a.entry.name) - roomRank(b.entry.name) || a.index - b.index);
          out.splice(0, out.length, ...indexed.map((item) => item.entry));
        }
        loose.forEach((tile) => out.push({key: tile.key, name: t('Ohne Raum'), floor: '', loose: true, parts: [part(tile, tile.label)]}));
        return out;
      },

      tilesFor(group) {
        return this.tiles.filter((tile) => inGroup(tile.key, group));
      },

      // Kacheln der Karte „Wetterlage“ (3 × 2): Temperatur, Regen, Wind, Helligkeit, Luftfeuchte, Luftdruck, dann die übrigen Kacheln der Gruppe. Temperatur und Regen stehen in beiden Quellen;
      // hier werden sie zu je einer Kachel zusammengeführt (Kurztext der Wetterlage plus Tief/Hoch bzw. Gestern-Vergleich).
      displayTiles() {
        const basis = this.tilesFor('basis');
        const byKey = (key) => basis.find((tile) => tile.key === key);
        const c = this.conditions;
        const live = !!c && c.mode !== 'day';
        const out = [];
        const link = (tile) => (tile ? this.entityHref(tile.entity_id) : '');

        const temp = byKey('temperature');
        if (temp) {
          const adjective = live && c.temp && c.temp.unit === '°C' ? this.tempAdjective(c.temp.value).toLowerCase() : '';
          out.push({
            key: 'temperature', role: 'temperature', icon: 'temp', label: temp.label, big: false, href: link(temp), title: '',
            value: this.tileValue(temp), sub: [adjective, this.tileSub(temp)].filter(Boolean).join('\n'),
            line: [adjective, this.tileSub(temp)].filter(Boolean).join(' · '),
          });
        }

        const mm = byKey('precip_mm');
        const dur = byKey('precip_dur');
        const rain = live ? this.conditionsRain() : null;
        if (mm || dur || rain) {
          const first = mm || dur;
          const today = [];
          // Heute noch nichts gefallen: keine „0,0 mm · 0 min“, die neben „zuletzt Regen am …“ wie dessen Menge aussehen.
          if (mm && mm.today && mm.today.sum && (rain || first !== mm)) today.push(t('{value} {unit} heute', {value: num(mm.today.sum, 1), unit: mm.unit || 'mm'}));
          if (dur && dur.today && dur.today.minutes && (rain || first !== dur)) today.push(t('{n} Min.', {n: num(dur.today.minutes, 0)}));
          const lines = [];
          if (rain && rain.sub) lines.push(rain.sub);
          if (today.length) lines.push(today.join(' · '));
          const before = [mm, dur].map((tile) => (tile ? this.tileSub(tile) : '')).filter(Boolean);
          if (before.length) lines.push(before.join(' · '));
          out.push({
            key: 'rain', role: 'precip_mm', icon: 'drop', label: t('Regen'), big: false, href: link(first), title: '',
            value: rain ? escapeHtml(rain.text) : this.tileValue(first), sub: lines.join('\n'),
            // Die Kachel zeigt nur „zuletzt“ und „heute“ in einer Zeile (so ist sie nicht höher als die anderen); „gestern“ steht im Tooltip.
            line: [rain && rain.sub, today.join(' · ')].filter(Boolean).join(' · '),
          });
        }

        // Helligkeit und Wind kennt nur die Wetterlage; die Kacheln dort sind keine Verweise auf eine Entität.
        const fromLage = {};
        if (c) {
          this.conditionsTiles().filter((tile) => tile.kind === 'sky' || tile.kind === 'wind').forEach((tile) => {
            // Der Wind der Wetterlage ersetzt die Wertekachel; deren Tief/Hoch von heute (▼ ▲) bleibt als letzte Zeile erhalten.
            const windTile = tile.kind === 'wind' ? this.tiles.find((x) => x.key === 'wind') : null;
            const span = windTile ? this.tileSub(windTile) : '';
            fromLage[tile.kind] = {
              key: tile.kind, role: tile.kind === 'sky' ? 'illuminance' : 'wind', icon: tile.icon, label: tile.label, big: false, href: '',
              title: '', value: escapeHtml(tile.value), sub: [tile.sub, tile.sub2, span].filter(Boolean).join('\n'),
              // Eine Zeile mit Stärke, Geschwindigkeit und Tief/Hoch; Richtung und Böen stehen im Tooltip (und im Satz oben).
              line: tile.kind === 'wind' ? [tile.sub, span].filter(Boolean).join(' · ') : '',
            };
          });
        }
        // Reihenfolge für 3 × 2: Was man draußen spürt (Temperatur, Regen, Wind), darunter Licht und Luft.
        if (fromLage.wind) out.push(fromLage.wind);
        if (fromLage.sky) out.push(fromLage.sky);
        // Wind und Helligkeit stehen schon als Kachel der Wetterlage da; dieselben Sensoren nicht noch einmal.
        const skip = ['temperature', 'precip_mm', 'precip_dur', ...(fromLage.wind ? ['wind'] : []), ...(fromLage.sky ? ['illuminance'] : [])];
        const rest = basis.filter((tile) => !skip.includes(tile.key));
        const lead = ['humidity', 'pressure'];
        [...rest.filter((tile) => lead.includes(tile.key)).sort((x, y) => lead.indexOf(x.key) - lead.indexOf(y.key)),
          ...rest.filter((tile) => !lead.includes(tile.key))].forEach((tile) => {
          out.push({
            key: tile.key, role: tile.key, icon: this.tileIcon(tile), label: tile.label, big: false, href: this.entityHref(tile.entity_id),
            title: '', value: this.tileValue(tile), sub: this.tileSub(tile),
          });
        });
        // Kurzfassung für die Leiste: nur die erste Zeile; die ganze Angabe steht im Tooltip (setzt title für alle Kacheln neu).
        out.forEach((tile) => {
          const lines = String(tile.sub || '').split('\n').filter(Boolean);
          tile.k = lines[0] || '';
          tile.title = lines.join(' · ');
        });
        return out;
      },

      // ---- Reiter und Diagramme (Phase 2) ----------------------------------------------------

      // Kachel-Link zur Entität; ?from_wetter trägt den Reiter, damit die Seite einen Weg zurück anbieten kann.
      entityHref(entityId) {
        return 'entities/' + encodeURIComponent(entityId) + '?from_wetter=' + (this.tab === 'klima' ? 'klima' : 'overview');
      },

      showTab(tab) {
        this.tab = tab;
        if (tab === 'precip' && !this.precip) this.loadPrecip();
        if (tab === 'precip' && !this.precipHours) this.loadPrecipHours();
        if (tab === 'precip' && !this.pcmp) this.loadPcmp();
        if (tab === 'klima') { if (!this.tempCmp) this.loadTemps(); else this.$nextTick(() => this.drawTemps()); }
        if (tab === 'long' && !this.longterm) this.loadLongterm();
        if (tab === 'long' && !this.matrix) this.loadMatrix();
        if (tab === 'long' && !this.tempYears) this.loadTempYears();
        if (tab === 'heat' && !this.heat) this.loadHeat();
        if (tab === 'wind' && this.hasSunhours) { if (!this.sunhours) this.loadSunhours(); else this.$nextTick(() => this.drawSunhours()); }
        if (tab === 'wind' && this.hasPv) { if (!this.pv) this.loadPv(); else this.$nextTick(() => this.drawPv()); }
        if (tab === 'wind' && this.hasDaylight) { if (!this.daylight) this.loadDaylight(); else this.$nextTick(() => this.drawDaylight()); this.loadDaylength(); }
        // Ein Diagramm in einem eben erst sichtbaren Reiter hat noch keine Größe.
        this.$nextTick(() => {
          this.layoutTiles();
          Object.values(charts).forEach((chart) => chart.resize());
        });
      },

      // Pfeiltasten, Pos1 und Ende wechseln wie bei jeder Reiterleiste zwischen den Reitern.
      tabKey(event) {
        const keys = ['ArrowLeft', 'ArrowRight', 'Home', 'End'];
        if (!keys.includes(event.key)) return;
        const tabs = [...event.currentTarget.parentElement.querySelectorAll('[role="tab"]')];
        const current = tabs.indexOf(event.currentTarget);
        const target = {
          ArrowLeft: (current + tabs.length - 1) % tabs.length, ArrowRight: (current + 1) % tabs.length,
          Home: 0, End: tabs.length - 1,
        }[event.key];
        event.preventDefault();
        tabs[target].click();
        tabs[target].focus();
      },

      async fetchJson(url) {
        const res = await fetch(url);
        if (!res.ok) throw new Error(String(res.status));
        return res.json();
      },

      // Monatsvergleich
      async loadMonthly() {
        const seq = ++this._monthlySeq;
        this.monthlyError = false;
        try {
          const data = await this.fetchJson(
            `wetterdashboard/monatsvergleich?metric=${this.monthlyMetric}&mode=${this.precipModes[0] || 'mm'}`,
          );
          if (seq !== this._monthlySeq) return;  // eine neuere Anfrage hat überholt
          this.monthly = data;
          this.monthlyLoaded = true;
          this.$nextTick(() => this.drawMonthly());
        } catch (e) {
          if (seq !== this._monthlySeq) return;
          this.monthly = null;
          // Nach einem Ladefehler bleibt die Karte samt Kennzahl-Auswahl stehen (sonst käme man nur per Neuladen zurück).
          this.monthlyError = this.monthlyLoaded;
        }
      },

      setMonthlyMetric(metric) {
        this.monthlyMetric = metric;
        this.loadMonthly();
      },

      headline() {
        const h = this.monthly && this.monthly.headline;
        if (!h) return '';
        const diff = h.current - h.reference;
        const values = {
          month: monthName(h.month, 'long'), value: num(h.current, 1), unit: this.monthly.unit,
          delta: num(Math.abs(diff), 1), from: h.first_year, to: h.last_year, n: h.n_years,
          range: h.last_day === 1 ? t('nur der 1.') : `1.–${h.last_day}.`,
        };
        if (Math.round(Math.abs(diff) * 10) === 0) {
          return t('{month} bisher Ø {value} {unit}, so warm wie der Ø {from}–{to} ({range}, aus {n} Jahren)', values);
        }
        return diff < 0
          ? t('{month} bisher Ø {value} {unit}, {delta} K kälter als der Ø {from}–{to} ({range}, aus {n} Jahren)', values)
          : t('{month} bisher Ø {value} {unit}, {delta} K wärmer als der Ø {from}–{to} ({range}, aus {n} Jahren)', values);
      },

      monthlyNote() {
        const m = this.monthly;
        if (!m) return '';
        const used = m.counts.filter((count) => count > 0);
        if (m.metric === 'sun' && !used.length) return t('Summe der Sonnenstunden je Monat (Stunden über der Sonnen-Schwelle). Die Helligkeit gibt es erst seit Kurzem im Archiv, ein Durchschnitt der Vorjahre erscheint nach dem ersten abgeschlossenen Vorjahr.');
        if (!used.length) return t('Noch kein abgeschlossenes Vorjahr mit genug Werten für einen Durchschnitt.');
        const n = Math.min(...used);
        return n === Math.max(...used)
          ? t('Ø aus {n} Jahren, ohne das laufende Jahr. Der laufende Monat zeigt nur den bisherigen Stand.', {n})
          : t('Ø aus 1 bis {n} Jahren je Monat, ohne das laufende Jahr. Der laufende Monat zeigt nur den bisherigen Stand.', {n: Math.max(...used)});
      },

      drawMonthly() {
        const m = this.monthly;
        const element = this.$refs.monthlyChart;
        if (!m || !element) return;
        const colors = palette();
        const chart = chartFor('monthly', element);
        chart.setOption(weatherMonthly(m, {colors, band: this.band, narrow: element.clientWidth < 520, font: scaledFont}), true);
        restoreLegend('monthly', chart);
        // Ein eben erst sichtbar gewordener Reiter hat beim Anlegen noch keine Breite gehabt.
        requestAnimationFrame(() => chart.resize());
      },

      // ---- Tagesverlauf im Vergleich: Tageswerte eines Zeitraums, optional gegen Vorzeitraum oder Vorjahr -------

      async loadCourse() {
        const seq = ++this._courseSeq;
        this.courseError = '';
        const range = this.courseRange ? `start=${this.courseRange.start}&end=${this.courseRange.end}` : `days=${this.courseDays}`;
        try {
          const data = await this.fetchJson(`wetterdashboard/tagesverlauf?metric=${this.courseMetric}&${range}&compare=${this.courseCompare}`);
          if (seq !== this._courseSeq) return;  // eine neuere Anfrage hat überholt
          this.course = data;
          this.$nextTick(() => this.drawCourse());
        } catch (e) {
          if (seq === this._courseSeq) this.courseError = t('Der Tagesverlauf konnte nicht geladen werden.');
        }
      },

      setCourseMetric(metric) {
        this.courseMetric = metric;
        writeStore({courseMetric: metric});
        this.loadCourse();
      },

      setCourseDays(days) {
        this.courseDays = days;
        this.courseRange = null;
        this.courseRangeOpen = false;
        writeStore({courseDays: days, courseRange: null});
        this.loadCourse();
      },

      setCourseCompare() {
        writeStore({courseCompare: this.courseCompare});
        this.loadCourse();
      },

      courseRangeLabel() {
        const r = this.courseRange;
        if (!r) return t('Eigener Zeitraum');
        const format = (iso) => utcDate.format(new Date(`${iso}T12:00:00Z`));
        return `${format(r.start)}–${format(r.end)}`;
      },

      openCourseRange() {
        if (this.courseRangeOpen) { this.courseRangeOpen = false; return; }
        const today = this.todayIso();
        this.courseDraftEnd = this.courseRange ? this.courseRange.end : today;
        this.courseDraftStart = this.courseRange ? this.courseRange.start : (this.course && this.course.from ? this.course.from : today);
        this.courseRangeError = '';
        this.courseRangeOpen = true;
      },

      applyCourseRange() {
        const start = this.courseDraftStart;
        const end = this.courseDraftEnd;
        if (!ISO_DAY.test(start) || !ISO_DAY.test(end)) { this.courseRangeError = t('Von und Bis wählen.'); return; }
        if (end < start) { this.courseRangeError = t('Das Ende liegt vor dem Anfang.'); return; }
        if (end > this.todayIso()) { this.courseRangeError = t('Das Ende liegt nach heute.'); return; }
        const days = Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86400000) + 1;
        if (days > MAX_TEMP_SPAN_DAYS) { this.courseRangeError = t('Der Zeitraum darf höchstens zehn Jahre lang sein.'); return; }
        this.courseRangeError = '';
        this.courseRangeOpen = false;
        this.courseRange = {start, end};
        writeStore({courseRange: this.courseRange});
        this.loadCourse();
      },

      courseCompareName() {
        return this.courseCompare === 'year' ? t('Vorjahreszeitraum') : t('Vorzeitraum');
      },

      // Satz über dem Diagramm: Ø bzw. Summe und der Unterschied zum Vergleich (nur über Tage, an denen beide Werte haben).
      courseSummary() {
        return this.courseSummaryOf(this.course, this.courseCompare);
      },

      courseSummaryOf(c, compare) {
        const s = c && c.summary;
        if (!s) return c ? t('Keine Werte in diesem Zeitraum.') : '';
        const unit = unitLabel(c.unit);
        const values = {value: num(s.value, c.unit === 'min' ? 0 : 1), unit, name: compare === 'year' ? t('Vorjahreszeitraum') : t('Vorzeitraum')};
        let text = s.kind === 'mean' ? t('Ø {value} {unit}', values) : t('Summe {value} {unit}', values);
        if (c.compare && s.compare != null) {
          const diff = s.value - s.compare;
          const delta = num(Math.abs(diff), c.unit === 'min' ? 0 : 1);
          if (Math.round(Math.abs(diff) * 10) === 0) text += ', ' + (compare === 'year' ? t('so viel wie im Vorjahreszeitraum') : t('so viel wie im Vorzeitraum'));
          else if (s.kind === 'mean') text += ', ' + (compare === 'year'
            ? (diff > 0 ? t('{delta} K wärmer als im Vorjahreszeitraum', {delta}) : t('{delta} K kälter als im Vorjahreszeitraum', {delta}))
            : (diff > 0 ? t('{delta} K wärmer als im Vorzeitraum', {delta}) : t('{delta} K kälter als im Vorzeitraum', {delta})));
          else text += ', ' + (compare === 'year'
            ? (diff > 0 ? t('{delta} {unit} mehr als im Vorjahreszeitraum', {delta, unit}) : t('{delta} {unit} weniger als im Vorjahreszeitraum', {delta, unit}))
            : (diff > 0 ? t('{delta} {unit} mehr als im Vorzeitraum', {delta, unit}) : t('{delta} {unit} weniger als im Vorzeitraum', {delta, unit})));
          if (s.days < c.days) text += ' ' + t('(an {n} von {total} Tagen mit Werten in beiden Zeiträumen)', {n: s.days, total: c.days});
        }
        return text;
      },

      drawCourse() {
        const d = this.course;
        const element = this.$refs.courseChart;
        if (!d || !element) return;
        const colors = palette();
        const chart = chartFor('course', element);
        const nowName = this.courseRange ? this.courseRangeLabel() : t('Gewählter Zeitraum');
        chart.setOption(weatherCourse(d, {colors, narrow: element.clientWidth < 520, font: scaledFont, nowName, compareName: this.courseCompareName()}), true);
        requestAnimationFrame(() => chart.resize());
      },

      // ---- Wetterlage: Satz aus Himmel, Wind, Regen und Temperatur (immer der aktuelle Stand) ---------

      // Lädt neu, solange die Seite offen ist; nach dem Austausch der Seite (Einrichtung gespeichert) hört das alte Objekt auf.
      startConditions() {
        this.loadConditions();
        const timer = setInterval(() => {
          if (!this.$root.isConnected) clearInterval(timer);
          else if (!document.hidden) this.loadConditions();
        }, 5 * 60 * 1000);
        document.addEventListener('visibilitychange', () => {
          if (!document.hidden && this.$root.isConnected) this.loadConditions();
        });
      },

      async loadConditions() {
        const stichtag = this.stichtag();
        const seq = ++this._conditionsSeq;
        try {
          const data = await this.fetchJson(`wetterdashboard/wetterlage${stichtag ? `?date=${encodeURIComponent(stichtag)}` : ''}`);
          if (seq === this._conditionsSeq) this.conditions = data.sky || data.wind || data.rain ? data : null;
        } catch (e) {
          // Die Zeile ist Beiwerk: ohne Antwort bleibt der letzte Stand stehen.
        }
      },

      skyName(kind) {
        return {
          night: t('Nacht'), dusk: t('Dämmerung'), day: t('Tag'), overcast: t('trüb'), cloudy: t('bewölkt'),
          fair: t('heiter'), sunny: t('sonnig'),
        }[kind] || kind;
      },

      beaufortName(stage) {
        return [
          t('Windstille'), t('leiser Zug'), t('leichte Brise'), t('schwache Brise'), t('mäßige Brise'), t('frische Brise'),
          t('starker Wind'), t('steifer Wind'), t('stürmischer Wind'), t('Sturm'), t('schwerer Sturm'),
          t('orkanartiger Sturm'), t('Orkan'),
        ][stage] || '';
      },

      // Art des Niederschlags für die Anzeige: aus dem Wetterzustand, sonst bei Frost neutral (siehe wetter-rain.js).
      rainKind(rain) {
        return WetterRain.kindOf(rain, WetterRain.isCold(this.conditions && this.conditions.temp));
      },

      rainSince(rain) {
        const parts = WetterRain.sinceParts(rain.minutes);
        if (parts.over != null) return t('mehr als {n} h', {n: parts.over});
        return parts.h == null ? t('{n} Min.', {n: parts.n}) : t('{h} h {m} Min.', {h: parts.h, m: parts.m});
      },

      rainLabel(kind) {
        if (kind === 'snow') return t('Schnee');
        if (kind === 'sleet') return t('Schneeregen');
        if (kind === 'hail') return t('Hagel');
        if (kind === 'precip') return t('Niederschlag');
        return t('Regen');
      },

      rainTileSince(kind, since) {
        if (kind === 'snow') return t('Schnee seit {since}', {since});
        if (kind === 'sleet') return t('Schneeregen seit {since}', {since});
        if (kind === 'hail') return t('Hagel seit {since}', {since});
        if (kind === 'precip') return t('Niederschlag seit {since}', {since});
        return t('Regen seit {since}', {since});
      },

      rainTileLast(kind, time, sameDay) {
        if (kind === 'snow') return sameDay ? t('zuletzt Schnee um {time}', {time}) : t('zuletzt Schnee am {time}', {time});
        if (kind === 'sleet') return sameDay ? t('zuletzt Schneeregen um {time}', {time}) : t('zuletzt Schneeregen am {time}', {time});
        if (kind === 'hail') return sameDay ? t('zuletzt Hagel um {time}', {time}) : t('zuletzt Hagel am {time}', {time});
        if (kind === 'precip') return sameDay ? t('zuletzt Niederschlag um {time}', {time}) : t('zuletzt Niederschlag am {time}', {time});
        return sameDay ? t('zuletzt Regen um {time}', {time}) : t('zuletzt Regen am {time}', {time});
      },

      rainSentence(kind, since) {
        if (kind === 'snow') return t('Es schneit seit {since}.', {since});
        if (kind === 'sleet') return t('Es fällt Schneeregen seit {since}.', {since});
        if (kind === 'hail') return t('Es hagelt seit {since}.', {since});
        if (kind === 'precip') return t('Es fällt Niederschlag seit {since}.', {since});
        return t('Es regnet seit {since}.', {since});
      },

      rainDrySentence(kind, time, sameDay) {
        if (kind === 'snow') return sameDay ? t('Aktuell trocken, zuletzt Schnee um {time}.', {time}) : t('Aktuell trocken, zuletzt Schnee am {time}.', {time});
        if (kind === 'sleet') return sameDay ? t('Aktuell trocken, zuletzt Schneeregen um {time}.', {time}) : t('Aktuell trocken, zuletzt Schneeregen am {time}.', {time});
        if (kind === 'hail') return sameDay ? t('Aktuell trocken, zuletzt Hagel um {time}.', {time}) : t('Aktuell trocken, zuletzt Hagel am {time}.', {time});
        if (kind === 'precip') return sameDay ? t('Aktuell trocken, zuletzt Niederschlag um {time}.', {time}) : t('Aktuell trocken, zuletzt Niederschlag am {time}.', {time});
        return sameDay ? t('Aktuell trocken, zuletzt Regen um {time}.', {time}) : t('Aktuell trocken, zuletzt Regen am {time}.', {time});
      },

      conditionsRain() {
        const rain = this.conditions && this.conditions.rain;
        if (!rain) return null;
        const mm = rain.mm_today ? ` · ${num(rain.mm_today, 1)} ${rain.mm_unit || 'mm'}` : '';
        const kind = this.rainKind(rain);
        if (rain.raining) {
          if (rain.minutes == null) return {text: this.rainLabel(kind) + mm, sub: t('seit mehr als {n} h', {n: 48})};
          return {text: this.rainTileSince(kind, this.rainSince(rain)) + mm, sub: t('Beginn {time}', {time: fmtDate(formats.hm, rain.since)})};
        }
        let sub = '';
        if (rain.raining === false) {
          if (rain.last == null) sub = WetterRain.isCold(this.conditions.temp) ? t('in den letzten {n} h kein Niederschlag', {n: 48}) : t('in den letzten {n} h kein Regen', {n: 48});
          else {
            const sameDay = fmtDate(formats.dm, rain.last) === fmtDate(formats.dm, this.conditions.now);
            const time = sameDay ? fmtDate(formats.hm, rain.last) : fmtDate(formats.dm, rain.last) + ' ' + fmtDate(formats.hm, rain.last);
            sub = this.rainTileLast(kind, time, sameDay);
          }
        }
        if (rain.raining == null && rain.mm_today) return {text: t('heute {value} {unit}', {value: num(rain.mm_today, 1), unit: rain.mm_unit || 'mm'}), sub};
        return {text: t('trocken'), sub};
      },

      conditionsTitle() {
        const c = this.conditions;
        if (c && c.mode === 'day') return t('Wetter am {date}', {date: utcDayMonth.format(new Date(`${c.date}T12:00:00Z`))});
        return t('Wetterlage');
      },

      // Rückblick auf einen Tag: Beschreibung der Teile (Himmel, Wind, Regen, Temperatur) als Zeile und als Kacheln.
      conditionsDayParts() {
        const c = this.conditions;
        const parts = {};
        if (c.sky && c.sky.class) {
          parts.sky = c.sky.sun_hours != null
            ? {value: t('{h} Sonnenstunden', {h: num(c.sky.sun_hours, 1)}), sub: t('von {n} hellen Stunden', {n: c.sky.day_hours})}
            : {value: t('{n} helle Stunden', {n: c.sky.day_hours}), sub: ''};
        }
        if (c.wind) {
          parts.wind = {
            value: this.beaufortName(c.wind.bft),
            sub: t('Maximum: Stärke {bft} · {kmh} km/h', {bft: c.wind.bft, kmh: num(c.wind.kmh, 0)}),
          };
        }
        if (c.rain) {
          const dry = !c.rain.mm && !c.rain.minutes;
          const mm = c.rain.mm ? `${num(c.rain.mm, 1)} ${c.rain.mm_unit || 'mm'}` : '';
          const minutes = c.rain.minutes ? t('{n} Min.', {n: num(c.rain.minutes, 0)}) : '';
          parts.rain = {value: dry ? t('trocken') : (mm || minutes), sub: dry ? '' : (mm && minutes ? minutes : '')};
        }
        if (c.temp) parts.temp = {value: this.conditionsTempText(), sub: ''};
        return parts;
      },

      // Große Zeile: die allgemeine Wetterlage in einem Wort (Regen vor Himmel, ohne Himmelsdaten „trocken“), bei
      // starkem Wind ergänzt; die Einzelheiten stehen in den Kacheln darunter und werden nicht wiederholt.
      conditionsLine() {
        const c = this.conditions;
        if (!c) return '';
        const day = c.mode === 'day';
        const rainy = day ? !!(c.rain && (c.rain.mm || c.rain.minutes)) : !!(c.rain && c.rain.raining);
        let main = '';
        if (rainy) main = day ? t('regnerisch') : t('Regen');
        else if (c.sky && c.sky.class) main = this.skyName(c.sky.class);
        else if (c.rain && (day || c.rain.raining === false)) main = t('trocken');
        main = main.charAt(0).toUpperCase() + main.slice(1);
        const windy = c.wind && c.wind.bft >= 8 ? t('stürmisch') : c.wind && c.wind.bft >= 6 ? t('windig') : '';
        const line = [main, windy].filter(Boolean).join(' · ');
        if (line) return line;
        const temp = this.conditionsTempText();
        return temp || '';
      },

      conditionsTempText() {
        const c = this.conditions;
        if (!c || !c.temp) return '';
        const dec = c.temp.decimals == null ? 1 : c.temp.decimals;
        if (c.mode === 'day') {
          return t('{min} bis {max} {unit}', {min: num(c.temp.min, dec), max: num(c.temp.max, dec), unit: c.temp.unit}).trim();
        }
        return `${num(c.temp.value, dec)} ${c.temp.unit}`.trim();
      },

      iconSvg: (name) => LAGE_ICONS[name] || '',

      // Symbol und Farbe über dem Wort: Regen vor Himmelsklasse, ohne Himmelsdaten das Regen- oder kein Symbol.
      conditionsHero() {
        const c = this.conditions;
        if (!c) return {icon: '', color: ''};
        const day = c.mode === 'day';
        const rainy = day ? !!(c.rain && (c.rain.mm || c.rain.minutes)) : !!(c.rain && c.rain.raining);
        if (rainy) return {icon: 'rain', color: 'var(--chart-3)'};
        const kind = c.sky && c.sky.class;
        const map = {
          night: ['moon', 'var(--chart-4)'], dusk: ['dusk', 'var(--chart-4)'], day: ['sun', 'var(--chart-7)'],
          sunny: ['sun', 'var(--chart-7)'], fair: ['part', 'var(--chart-7)'], cloudy: ['cloud', 'var(--ink-muted)'],
          overcast: ['cloud', 'var(--ink-muted)'],
        };
        const [icon, color] = map[kind] || ['', ''];
        return {icon, color};
      },

      // Ein bis zwei Sätze unter dem Wort, aus den Werten der Kacheln; fehlt ein Teil, fehlt sein Satz.
      // Der Satz als Liste ganzer Sätze: Die Karte bricht nur dazwischen um, nicht mitten in „3,4 °C“ oder einem Datum.
      conditionsSentence() {
        const c = this.conditions;
        if (!c) return [];
        const together = (text) => text
          .replace(/(\d) (°C|°F|km\/h|m\/s|mph|kn|%|mm|lx|h|min)(?![\p{L}])/gu, '$1\u00a0$2')
          .replace(/(\d{1,2}\.\d{1,2}\.) (\d{1,2}:\d{2})/g, '$1\u00a0$2');
        if (c.mode === 'day') {
          const p = this.conditionsDayParts();
          const line = ['sky', 'temp', 'wind', 'rain'].filter((key) => p[key]).map((key) => (key === 'wind'
            ? t('Wind bis Stärke {bft}', {bft: c.wind.bft}) : p[key].value)).join(' · ');
          return line ? [together(line)] : [];
        }
        const parts = [];
        const temp = c.temp ? this.conditionsTempText() : '';
        const wind = c.wind ? [this.windPhrase(c.wind.bft), this.windFrom(c.wind.dir_deg)].filter(Boolean).join(' ') : '';
        const adj = c.temp && c.temp.unit === '°C' ? this.tempAdjective(c.temp.value) : '';
        if (temp && wind && adj) parts.push(t('{adj} bei {temp}, {wind}.', {adj, temp, wind}));
        else if (temp && adj) parts.push(t('{adj} bei {temp}.', {adj, temp}));
        else if (temp && wind) parts.push(t('{temp}, {wind}.', {temp, wind}));
        else if (temp) parts.push(`${temp}.`);
        else if (wind) parts.push(t('{wind}.', {wind}));
        const rain = c.rain;
        if (rain && rain.raining) {
          parts.push(this.rainSentence(this.rainKind(rain), this.rainSince(rain)));
        } else if (rain && rain.raining === false) {
          const lastSameDay = rain.last != null && fmtDate(formats.dm, rain.last) === fmtDate(formats.dm, c.now);
          parts.push(rain.last == null
            ? t('Aktuell trocken.')
            : this.rainDrySentence(
              this.rainKind(rain),
              lastSameDay ? fmtDate(formats.hm, rain.last) : `${fmtDate(formats.dm, rain.last)} ${fmtDate(formats.hm, rain.last)}`,
              lastSameDay,
            ));
        }
        return parts.map(together);
      },

      tempAdjective(value) {
        if (value == null) return '';
        if (value < 0) return t('Frostig');
        if (value < 6) return t('Kalt');
        if (value < 12) return t('Kühl');
        if (value < 18) return t('Mild');
        if (value < 25) return t('Warm');
        return t('Heiß');
      },

      // Himmelsrichtung, aus der der Wind weht (acht Sektoren zu je 45°, Nord von 337,5° bis 22,5°).
      windFrom(degrees) {
        if (degrees == null) return '';
        const names = [t('aus Norden'), t('aus Nordosten'), t('aus Osten'), t('aus Südosten'), t('aus Süden'), t('aus Südwesten'), t('aus Westen'), t('aus Nordwesten')];
        return names[Math.floor(((degrees % 360) + 360 + 22.5) % 360 / 45)];
      },

      windPhrase(bft) {
        if (bft <= 1) return t('kaum Wind');
        if (bft <= 3) return t('schwacher Wind');
        if (bft === 4) return t('mäßiger Wind');
        if (bft === 5) return t('frischer Wind');
        if (bft <= 7) return t('starker Wind');
        return t('stürmischer Wind');
      },

      // Kleine Angaben unter dem Satz: Tagesbeginn oder Nachtbeginn und Sonnenstunden bis jetzt.
      conditionsChips() {
        const c = this.conditions;
        if (!c || c.mode === 'day') return [];
        const chips = [];
        const light = c.light;
        if (light) {
          if (light.to != null && c.now >= light.to) chips.push({icon: 'clock', text: t('Nacht seit {time}', {time: fmtDate(formats.hm, light.to)})});
          else chips.push({icon: 'clock', text: t('Tag seit {time}', {time: fmtDate(formats.hm, light.from)})});
          if (light.yesterday_to != null && !(light.to != null && c.now >= light.to)) chips.push({icon: 'dusk', text: t('Gestern hell bis {time}', {time: fmtDate(formats.hm, light.yesterday_to)})});
        }
        if (c.sky && c.sky.sun_hours) chips.push({icon: 'bright', text: t('{h} Sonnenstunden', {h: num(c.sky.sun_hours, 1)})});
        return chips;
      },

      conditionsTiles() {
        const c = this.conditions;
        if (!c) return [];
        if (c.mode === 'day') {
          const p = this.conditionsDayParts();
          const labels = {sky: t('Sonnenschein'), wind: t('Wind'), rain: t('Regen'), temp: t('Temperatur')};
          const icons = {sky: 'bright', wind: 'wind', rain: 'drop', temp: 'temp'};
          return ['sky', 'wind', 'rain', 'temp'].filter((key) => p[key]).map((key) => ({
            kind: key, icon: icons[key], label: labels[key], value: p[key].value, sub: p[key].sub, sub2: '',
          }));
        }
        const tiles = [];
        if (c.sky) {
          // Die Klasse steht in der Überschrift; die Kachel zeigt die Messwerte dahinter.
          const main = c.sky.value != null ? {n: c.sky.value, unit: c.sky.unit} : {n: c.sky.dawn, unit: 'lx'};
          const sub = c.sky.value != null && c.sky.dawn != null ? t('Dämmerung {n} lx', {n: num(c.sky.dawn, 0)}) : '';
          tiles.push({kind: 'sky', icon: 'bright', label: t('Helligkeit'), value: `${num(main.n, 0)} ${main.unit}`.trim(), sub, sub2: ''});
        }
        if (c.wind) {
          tiles.push({
            kind: 'wind', icon: 'wind', label: t('Wind'), value: this.beaufortName(c.wind.bft),
            sub: t('Stärke {bft} · {kmh} km/h', {bft: c.wind.bft, kmh: num(c.wind.kmh, 0)}),
            sub2: [this.windFrom(c.wind.dir_deg), c.wind.gust_kmh ? t('Böen bis {kmh} km/h', {kmh: num(c.wind.gust_kmh, 0)}) : ''].filter(Boolean).join(' · '),
          });
        }
        const rain = this.conditionsRain();
        if (rain) {
          const wet = c.rain && !c.rain.raining && c.rain.mm_today;
          tiles.push({
            kind: 'rain', icon: 'drop', label: t('Regen'), value: rain.text, sub: rain.sub,
            sub2: wet ? t('{value} {unit} heute', {value: num(c.rain.mm_today, 1), unit: c.rain.mm_unit || 'mm'}) : '',
          });
        }
        if (c.temp) {
          const dec = c.temp.decimals == null ? 1 : c.temp.decimals;
          const span = c.temp.min != null && c.temp.max != null
            ? t('heute {min} bis {max} {unit}', {min: num(c.temp.min, dec), max: num(c.temp.max, dec), unit: c.temp.unit}).trim() : '';
          tiles.push({kind: 'temp', icon: 'temp', label: t('Temperatur'), value: this.conditionsTempText(), sub: span, sub2: ''});
        }
        return tiles;
      },

      // ---- Tageslicht (Dämmerungssensor): Kurve mit Nacht-, Dämmerungs- und Tagband -----------------

      // ---- Sonnenstunden: Tagesverlauf der Süd-Helligkeit mit den Stunden über der Schwelle ----------

      async loadSunhours() {
        const stichtag = this.stichtag();
        const seq = ++this._sunhoursSeq;
        this.sunhoursError = '';
        try {
          const data = await this.fetchJson(`wetterdashboard/sonnenstunden${stichtag ? `?date=${encodeURIComponent(stichtag)}` : ''}`);
          if (seq !== this._sunhoursSeq) return;  // ein neuerer Tag hat überholt
          this.sunhours = data;
          this.$nextTick(() => this.drawSunhours());
        } catch (e) {
          if (seq === this._sunhoursSeq) this.sunhoursError = t('Die Sonnenstunden konnten nicht geladen werden.');
        }
      },

      sunhoursHead() {
        const data = this.sunhours;
        if (!data) return '';
        if (!data.hours.length) return escapeHtml(t('Für diesen Tag liegen keine Werte vor.'));
        let text = `<b>${escapeHtml(t('{h} Sonnenstunden', {h: num(data.sun_hours || 0, 1)}))}</b> ${escapeHtml(data.relative ? t('bei Schwelle {n} % des klaren Himmels', {n: num(data.threshold, 0)}) : t('bei Schwelle {n} lx', {n: num(data.threshold, 0)}))}`;
        const peak = data.peak;
        if (peak && peak.value > 0) {
          text += ` · ${escapeHtml(data.relative ? t('Spitze um {time} Uhr: {value} %', {time: fmtDate(formats.hm, peak.start), value: num(peak.value, 0)}) : t('Spitze um {time} Uhr: {value} lx', {time: fmtDate(formats.hm, peak.start), value: num(peak.value, 0)}))}`;
          if (data.saturation && peak.value >= data.saturation * 0.995) text += ` · ${escapeHtml(t('Süd mittags „ab {n} lx“ (Sensor sättigt)', {n: num(data.saturation, 0)}))}`;
        }
        return text;
      },

      // Ohne Argumente der Verlauf des Stichtags (Wind & Sonne); der Tagesbild-Dialog zeichnet seinen eigenen Tag.
      drawSunhours(data = this.sunhours, element = this.$refs.sunChart, key = 'sunhours') {
        if (!data || !element || !data.hours.length) return;
        const colors = palette();
        const byStart = new Map(data.hours.map((row) => [row[0], row]));
        const points = [];
        for (let stamp = data.start; stamp < Math.min(data.end, data.hours[data.hours.length - 1][0] + 3600); stamp += 3600) {
          const row = byStart.get(stamp);
          points.push([(stamp + 1800) * 1000, row ? row[1] : null]);
        }
        const peak = Math.max(data.threshold * 1.2, ...data.hours.map((row) => row[1]));
        const chart = chartFor(key, element);
        chart.setOption({
          animation: false, grid: gridFor(element, {top: 16, right: 12}),
          xAxis: {
            type: 'value', min: data.start * 1000, max: data.end * 1000, interval: 3 * 3600 * 1000, ...axisStyle(colors),
            splitLine: {show: false}, axisLabel: {color: colors.text, fontSize: scaledFont(11), formatter: (ms) => fmtDate(formats.hm, ms / 1000)},
          },
          yAxis: {
            type: 'value', min: 0, max: peak, name: data.relative ? '%' : 'klx', nameTextStyle: {color: colors.text}, ...axisStyle(colors),
            axisLabel: {color: colors.text, fontSize: scaledFont(11), formatter: (value) => num(data.relative ? value : value / 1000, 0)},
          },
          tooltip: {
            trigger: 'axis', confine: true, backgroundColor: colors.surface, borderColor: colors.grid,
            textStyle: {color: colors.ink, fontSize: scaledFont(12)},
            formatter: (params) => {
              const point = params[0].value;
              if (point[1] == null) return '';
              const stamp = point[0] / 1000 - 1800;
              const sunny = point[1] >= data.threshold;
              return `<b>${escapeHtml(fmtDate(formats.hm, stamp))}–${escapeHtml(fmtDate(formats.hm, stamp + 3600))}</b><br>${escapeHtml(num(point[1], 0))} ${data.relative ? '%' : 'lx'} · ${escapeHtml(sunny ? t('Sonne') : t('keine Sonne'))}`;
            },
          },
          series: [{
            type: 'line', data: points, symbol: 'circle', symbolSize: 5, connectNulls: false,
            lineStyle: {color: colors.cur, width: 2.4}, itemStyle: {color: colors.cur},
            markArea: {
              silent: true,
              data: data.hours.filter((row) => row[1] >= data.threshold).map((row) => [
                {xAxis: row[0] * 1000, itemStyle: {color: cssVar('--chart-7'), opacity: 0.22}}, {xAxis: (row[0] + 3600) * 1000},
              ]),
            },
            markLine: {
              silent: true, symbol: 'none',
              lineStyle: {color: colors.faint, type: 'dashed', width: 1},
              label: {color: colors.text, fontSize: scaledFont(11), position: 'insideEndTop', formatter: data.relative ? t('Schwelle {n} %', {n: num(data.threshold, 0)}) : t('Schwelle {n} lx', {n: num(data.threshold, 0)})},
              data: [{yAxis: data.threshold}],
            },
          }],
        }, true);
        requestAnimationFrame(() => chart.resize());
      },

      // ---- PV und Helligkeit (experimentell): Tagesertrag gegen die Erwartung aus der Süd-Helligkeit -------

      async loadPv() {
        const seq = ++this._pvSeq;
        this.pvError = '';
        try {
          const range = this.pvRange ? `start=${this.pvRange.start}&end=${this.pvRange.end}` : `days=${this.pvDays}`;
          const data = await this.fetchJson(`wetterdashboard/pv?${range}`);
          if (seq !== this._pvSeq) return;  // eine neuere Anfrage hat überholt
          for (const row of data.days) row.hours = row.hours || [];
          this.pv = data;
          this.pvSel = null;
          this.$nextTick(() => this.drawPv());
        } catch (e) {
          if (seq !== this._pvSeq) return;
          this.pv = null;  // kein veraltetes Diagramm unter der Fehlermeldung
          this.pvError = t('Der Vergleich von PV-Leistung und Helligkeit konnte nicht geladen werden.');
        }
      },

      setPvDays(days) {
        this.pvDays = days;
        this.pvRange = null;
        this.pvRangeOpen = false;
        writeStore({pvDays: days, pvRange: null});
        this.loadPv();
      },

      pvRangeLabel() {
        const r = this.pvRange;
        if (!r) return t('Eigener Zeitraum');
        const format = (iso) => utcDate.format(new Date(`${iso}T12:00:00Z`));
        return `${format(r.start)}–${format(r.end)}`;
      },

      openPvRange() {
        if (this.pvRangeOpen) { this.pvRangeOpen = false; return; }
        const today = this.todayIso();
        this.pvDraftEnd = this.pvRange ? this.pvRange.end : today;
        this.pvDraftStart = this.pvRange ? this.pvRange.start : (this.pv && this.pv.days.length ? this.pv.days[0].date : today);
        this.pvRangeError = '';
        this.pvRangeOpen = true;
      },

      applyPvRange() {
        const start = this.pvDraftStart;
        const end = this.pvDraftEnd;
        if (!ISO_DAY.test(start) || !ISO_DAY.test(end)) { this.pvRangeError = t('Von und Bis wählen.'); return; }
        if (end < start) { this.pvRangeError = t('Das Ende liegt vor dem Anfang.'); return; }
        if (end > this.todayIso()) { this.pvRangeError = t('Das Ende liegt nach heute.'); return; }
        const days = Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86400000) + 1;
        if (days > MAX_PV_SPAN_DAYS) { this.pvRangeError = t('Der Zeitraum darf höchstens drei Monate lang sein.'); return; }
        this.pvRangeError = '';
        this.pvRangeOpen = false;
        this.pvRange = {start, end};
        writeStore({pvRange: this.pvRange});
        this.loadPv();
      },

      // Der gewählte Tag der Karte; ohne Auswahl der letzte.
      pvDay() {
        const days = this.pv ? this.pv.days : [];
        if (!days.length) return null;
        return days[this.pvSel != null && days[this.pvSel] ? this.pvSel : days.length - 1];
      },

      // Gibt es Tage, die mehr als die Grenze unter (low) oder über (high) der Erwartung liegen?
      pvHas(kind) {
        return !!(this.pv && this.pv.days.some((row) => row.flagged && (kind === 'low' ? row.deviation < 0 : row.deviation > 0)));
      },

      pvDayLabel(row) {
        return new Intl.DateTimeFormat(LOCALE, {day: '2-digit', month: '2-digit', timeZone: 'UTC'}).format(new Date(`${row.date}T12:00:00Z`));
      },

      // Marke und Satz für den gewählten Tag: grün im Rahmen, bernsteinfarben darunter, blau darüber.
      pvStatus() {
        const data = this.pv;
        const row = this.pvDay();
        if (!data || !row) return {chip: '', text: '', kind: ''};
        const values = {day: this.pvDayLabel(row), percent: num(Math.abs(row.deviation), 0), actual: num(row.actual, 1), expected: num(row.expected, 1)};
        let chip;
        let text;
        let kind = 'ok';
        if (!row.flagged) {
          chip = t('{sign}{percent} % zur Erwartung', {sign: row.deviation > 0.5 ? '+' : row.deviation < -0.5 ? '−' : '±', percent: values.percent});
          text = t('{day}: {actual} kWh, im Rahmen der Erwartung ({expected} kWh)', values);
        } else if (row.deviation < 0) {
          kind = 'low';
          chip = t('{percent} % unter der Erwartung', values);
          text = t('{day}: {actual} kWh, {percent} % unter der Erwartung ({expected} kWh)', values);
        } else {
          kind = 'high';
          chip = t('{percent} % über der Erwartung', values);
          text = t('{day}: {actual} kWh, {percent} % über der Erwartung ({expected} kWh)', values);
        }
        const flagged = data.days.filter((entry) => entry.flagged).length;
        if (flagged) text += ` · ${t('{n} von {total} Tagen weichen um mehr als {limit} % ab', {n: flagged, total: data.days.length, limit: data.limit})}`;
        return {chip, text, kind};
      },

      // Das Mittel gibt es nur, wenn genug Tage je Stunde vorliegen; sonst bleibt es beim gewählten Tag.
      pvAvgMode() {
        return this.pvHourMode === 'avg' && !!this.pv && !!(this.pv.hours && this.pv.hours.length);
      },

      // Die Stunden des Diagramms: die des gewählten Tages oder das Mittel über die gezeigten Tage.
      pvHours() {
        if (!this.pv) return [];
        if (this.pvAvgMode()) return this.pv.hours || [];
        const row = this.pvDay();
        return row ? row.hours : [];
      },

      setPvHourMode(mode) {
        if (this.pvHourMode === mode) return;
        this.pvHourMode = mode;
        writeStore({pvHourMode: mode});
        this.$nextTick(() => this.drawPv());
      },

      pvHourTitle() {
        if (this.pvAvgMode()) return t('Typischer Verlauf: Ø der {n} Tage, je Stunde', {n: this.pv ? this.pv.days.length : 0});
        const row = this.pvDay();
        return row ? t('Ertrag gegenüber Erwartung am {day}, je Stunde', {day: this.pvDayLabel(row)}) : '';
      },

      pvHourNote() {
        const hours = this.pvHours();
        if (hours.length < 2) return '';
        const low = hours.reduce((a, b) => (b.ratio < a.ratio ? b : a));
        const high = hours.reduce((a, b) => (b.ratio > a.ratio ? b : a));
        if (this.pvAvgMode()) {
          return t('Im Mittel liegt die Anlage um {low} Uhr bei {lowPct} % der Erwartung, um {high} Uhr bei {highPct} %. Je Stunde zählen nur Tage mit Werten, mindestens fünf.', {
            low: low.hour, lowPct: num(low.ratio * 100, 0), high: high.hour, highPct: num(high.ratio * 100, 0),
          });
        }
        return t('Um {low} Uhr liefert die Anlage {lowPct} % der Erwartung, um {high} Uhr {highPct} %.', {
          low: low.hour, lowPct: num(low.ratio * 100, 0), high: high.hour, highPct: num(high.ratio * 100, 0),
        });
      },

      pvSelect(index) {
        if (this.pvHourMode === 'avg') this.pvHourMode = 'day';  // ein Klick auf einen Tag zeigt dessen Stunden (nicht gemerkt)
        if (this.pvSel === index) { this.drawPv(); return; }
        this.pvSel = index;
        this.drawPv();
      },

      drawPv() {
        const data = this.pv;
        if (!data) return;
        const colors = palette();
        const fmt = new Intl.DateTimeFormat(LOCALE, {day: '2-digit', month: '2-digit', timeZone: 'UTC'});
        const warn = cssVar('--warning');
        const good = cssVar('--positive');
        const picked = data.days.indexOf(this.pvDay());
        // Gleicher linker Rand in beiden Diagrammen, damit die Spalten untereinander liegen.
        const left = 58;
        const element = this.$refs.pvChart;
        if (element) {
          const labels = data.days.map((row) => fmt.format(new Date(`${row.date}T12:00:00Z`)));
          const chart = chartFor('pv', element);
          const barColor = (row) => (row.flagged ? (row.deviation < 0 ? warn : good) : colors.cur);
          chart.setOption({
            animation: false, grid: {left, right: 12, top: 26, bottom: 26, containLabel: false},
            xAxis: [
              {type: 'category', data: labels, ...axisStyle(colors), splitLine: {show: false}},
              {type: 'category', data: labels, show: false},
            ],
            yAxis: {type: 'value', min: 0, ...axisStyle(colors), axisLabel: {color: colors.text, fontSize: scaledFont(11), formatter: (value) => `${value} kWh`}},
            tooltip: tooltipBox(colors, (params) => {
              const row = data.days[params[0].dataIndex];
              return `<b>${escapeHtml(params[0].axisValue)}</b><br>${escapeHtml(t('Ertrag'))}: ${escapeHtml(num(row.actual, 1))} kWh`
                + `<br>${escapeHtml(t('Erwartet nach Helligkeit'))}: ${escapeHtml(num(row.expected, 1))} kWh<br>${escapeHtml(row.deviation >= 0 ? '+' : '−')}${escapeHtml(num(Math.abs(row.deviation), 0))} %`;
            }),
            series: [
              {
                name: t('Ertrag'), type: 'bar', barWidth: '46%', cursor: 'pointer', xAxisIndex: 0,
                markArea: picked >= 0 ? {silent: true, itemStyle: {color: colors.grid, opacity: 0.55}, data: [[{xAxis: labels[picked]}, {xAxis: labels[picked]}]]} : undefined,
                data: data.days.map((row, i) => ({
                  value: row.actual, itemStyle: {color: barColor(row)},
                  label: i === picked ? {
                    show: true, position: 'top', color: colors.ink, fontWeight: 600, fontSize: scaledFont(12),
                    // Nur die Abweichung: die kWh stehen in der Marke darüber, und mehr passt nicht in die Spalte.
                    formatter: () => `${row.deviation >= 0 ? '+' : '−'}${num(Math.abs(row.deviation), 0)} %`,
                  } : {show: false},
                })),
              },
              {
                // Die Erwartung als gestrichelter Rahmen, etwas breiter als der Ertrag; so sieht man, was fehlt oder darüber liegt.
                name: t('Erwartet nach Helligkeit'), type: 'bar', barWidth: '62%', xAxisIndex: 1, silent: true, z: 5,
                itemStyle: {color: 'transparent', borderColor: colors.text, borderWidth: 1.5, borderType: 'dashed'},
                data: data.days.map((row) => row.expected),
              },
            ],
          }, true);
          // Klick irgendwo in die Spalte eines Tages wählt ihn, nicht nur auf den Balken.
          const zr = chart.getZr();
          zr.off('click');
          zr.on('click', (event) => {
            const point = [event.offsetX, event.offsetY];
            if (!chart.containPixel({gridIndex: 0}, point)) return;
            const index = Math.round(chart.convertFromPixel({gridIndex: 0}, point)[0]);
            if (index >= 0 && index < data.days.length) this.pvSelect(index);
          });
          requestAnimationFrame(() => chart.resize());
        }
        const hourElement = this.$refs.pvHourChart;
        const hours = this.pvHours();
        const averaged = this.pvAvgMode();
        if (hourElement && hours.length) {
          const limit = data.limit;
          const chart = chartFor('pvHour', hourElement);
          // Abweichung von 100 % als Balken um die Nulllinie; die Achse trägt wieder Prozent.
          chart.setOption({
            animation: false, grid: {left, right: 12, top: 12, bottom: 26, containLabel: false},
            xAxis: {type: 'category', data: hours.map((row) => t('{hour} Uhr', {hour: row.hour})), ...axisStyle(colors), splitLine: {show: false}, axisLabel: {color: colors.text, fontSize: scaledFont(11), hideOverlap: true}, axisPointer: {type: 'none'}},
            yAxis: {type: 'value', min: -50, max: 50, interval: 25, ...axisStyle(colors), axisLabel: {color: colors.text, fontSize: scaledFont(11), formatter: (value) => `${value + 100} %`}},
            tooltip: {
              trigger: 'axis', confine: true, backgroundColor: colors.surface, borderColor: colors.grid,
              textStyle: {color: colors.ink, fontSize: scaledFont(12)},
              formatter: (params) => {
                const row = hours[params[0].dataIndex];
                const lines = [`<b>${escapeHtml(t('{hour} Uhr', {hour: row.hour}))}</b>`, `${escapeHtml(num(row.ratio * 100, 0))} % ${escapeHtml(t('der Erwartung'))}`];
                if (row.actual != null && row.expected != null) {
                  const kwh = {actual: num(row.actual, 1), expected: num(row.expected, 1)};
                  lines.push(escapeHtml(averaged ? t('Ø Ertrag {actual} kWh · Ø erwartet {expected} kWh', kwh) : t('Ertrag {actual} kWh · erwartet {expected} kWh', kwh)));
                }
                if (averaged && row.days != null) lines.push(escapeHtml(t('an {n} Tagen', {n: row.days})));
                return lines.join('<br>');
              },
            },
            series: [{
              type: 'bar', barMaxWidth: 26,
              data: hours.map((row) => {
                const deviation = Math.round(row.ratio * 100) - 100;
                return {
                  value: deviation,
                  itemStyle: {color: deviation < -limit ? warn : colors.cur},
                  label: Math.abs(deviation) >= limit * 0.4
                    ? {show: true, position: deviation >= 0 ? 'top' : 'bottom', color: colors.text, fontSize: scaledFont(11), formatter: () => `${deviation + 100} %`}
                    : {show: false},
                };
              }),
              markArea: {silent: true, itemStyle: {color: good, opacity: 0.12}, data: [[{yAxis: -limit}, {yAxis: limit}]]},
              markLine: {silent: true, symbol: 'none', lineStyle: {color: good, type: 'solid', width: 1.5}, label: {show: false}, data: [{yAxis: 0}]},
            }],
          }, true);
          requestAnimationFrame(() => chart.resize());
        }
      },

      // ---- Tagesbild: ein Streifen mit der Klasse je Tag --------------------------------------------

      async loadDayimage() {
        this.dayimageError = '';
        try {
          this.dayimage = await this.fetchJson('wetterdashboard/tagesbild');
        } catch (e) {
          this.dayimage = null;
          this.dayimageError = t('Das Tagesbild konnte nicht geladen werden.');
        }
      },

      dayimageKindName(kind) {
        return {sunny: t('sonnig'), mixed: t('wechselhaft'), overcast: t('trüb')}[kind] || '';
      },

      dayimageCells() {
        const data = this.dayimage;
        if (!data) return [];
        const picked = this.stichtag();
        return data.days.slice().reverse().map((day) => {
          const label = utcDayMonth.format(new Date(`${day.date}T12:00:00Z`));
          const has = !!day.class;
          const sub = has
            ? t('{sun} h Sonne von {bright} h Tageslicht', {sun: num(day.sun_hours, 1), bright: num(day.bright_hours, 0)})
            : t('keine Klasse');
          const title = has
            ? t('{day}: {kind} · {sun} h Sonne von {bright} h Tageslicht', {
              day: day.today ? t('{day} (bisher)', {day: label}) : label, kind: this.dayimageKindName(day.class),
              sun: num(day.sun_hours, 1), bright: num(day.bright_hours, 1),
            })
            : t('{day}: keine Klasse (zu wenig helle Stunden oder keine Werte)', {day: label});
          return {
            ...day, picked: picked === day.date, title, sub, label: day.today ? t('{day} (bisher)', {day: label}) : label,
            kindName: has ? this.dayimageKindName(day.class) : '–', percent: has ? Math.round(day.share * 100) : 0,
          };
        });
      },

      dayimageHead() {
        const data = this.dayimage;
        if (!data) return '';
        const names = {sunny: t('sonnig'), mixed: t('wechselhaft'), overcast: t('trüb')};
        const parts = ['sunny', 'mixed', 'overcast'].filter((kind) => data.counts[kind]).map((kind) => `${data.counts[kind]} ${names[kind]}`);
        return parts.length ? t('Die letzten {n} Tage: {parts}', {n: data.days.length, parts: parts.join(' · ')}) : '';
      },

      // Ein Klick auf die Kachel öffnet den Dialog zum Tag; der Stichtag wird erst dort gesetzt.
      async openDay(cell) {
        this.dayDlg = {cell, loading: true, error: '', data: null};
        this.$nextTick(() => this.$refs.dayDlg.showModal());
        try {
          const data = await this.fetchJson(`wetterdashboard/tagesbild/tag?date=${encodeURIComponent(cell.date)}`);
          if (!this.dayDlg || this.dayDlg.cell.date !== cell.date) return;  // inzwischen geschlossen oder ein anderer Tag
          this.dayDlg = {cell, loading: false, error: '', data};
          this.$nextTick(() => this.drawSunhours(data.sun, this.$refs.dayChart, 'dayimage'));
        } catch (e) {
          if (this.dayDlg && this.dayDlg.cell.date === cell.date) {
            this.dayDlg = {cell, loading: false, error: t('Der Tag konnte nicht geladen werden.'), data: null};
          }
        }
      },

      closeDay() {
        if (this.$refs.dayDlg.open) this.$refs.dayDlg.close();
      },

      onDayClose() {
        if (charts.dayimage) { charts.dayimage.dispose(); delete charts.dayimage; }
        if (observers.dayimage) { observers.dayimage.disconnect(); delete observers.dayimage; }
        this.dayDlg = null;
      },

      // Der Stichtag-Knopf des Dialogs: gewählt ist der Tag, wenn er der Stichtag ist (heute: kein Stichtag gesetzt).
      dayDlgAction() {
        const cell = this.dayDlg && this.dayDlg.cell;
        if (!cell) return null;
        if (cell.picked) return cell.today ? null : {label: t('Zurück zu heute'), today: true};
        return {label: cell.today ? t('Zurück zu heute') : t('Als Stichtag setzen'), today: cell.today};
      },

      applyDay() {
        const cell = this.dayDlg.cell;
        Alpine.store('dashStichtag').set(cell.today ? null : cell.date);
        this.closeDay();
      },

      dayDlgTitle() {
        const cell = this.dayDlg && this.dayDlg.cell;
        return cell ? cell.label : '';
      },

      // Eckwerte des Tages: nur, was die belegten Rollen liefern.
      dayDlgFacts() {
        const c = this.dayDlg && this.dayDlg.data && this.dayDlg.data.conditions;
        if (!c) return [];
        const facts = [];
        if (c.temp) {
          const d = c.temp.decimals;
          facts.push({label: t('Temperatur'), value: `${num(c.temp.min, d)} … ${num(c.temp.max, d)} ${c.temp.unit}`.trim(), sub: t('Tiefst- und Höchstwert')});
        }
        if (c.rain) {
          const mm = c.rain.mm != null ? `${num(c.rain.mm, 1)} ${c.rain.mm_unit}`.trim() : null;
          const minutes = c.rain.minutes != null ? t('{n} Min.', {n: num(c.rain.minutes, 0)}) : null;
          facts.push({label: t('Niederschlag'), value: mm || minutes, sub: mm && minutes ? minutes : ''});
        }
        if (c.wind) facts.push({label: t('Wind'), value: `${num(c.wind.kmh, 0)} km/h`, sub: t('Maximum, Stärke {bft}', {bft: c.wind.bft})});
        // Vierte Kachel: die erste Größe, die zugeordnet ist (Luftdruck, Luftfeuchte, Spitzenhelligkeit).
        if (c.pressure) {
          const p = c.pressure;
          const trend = {rising: t('Tendenz: steigend'), falling: t('Tendenz: fallend'), steady: t('Tendenz: stabil')}[p.trend];
          facts.push({label: t('Luftdruck'), value: `${num(p.avg, p.decimals)} ${p.unit}`.trim(), sub: trend || ''});
        } else if (c.humidity) {
          const h = c.humidity;
          facts.push({
            label: t('Luftfeuchte'), value: `Ø ${num(h.avg, h.decimals)} ${h.unit}`.trim(),
            sub: `${num(h.min, h.decimals)} – ${num(h.max, h.decimals)} ${h.unit}`.trim(),
          });
        } else if (c.light) {
          const l = c.light;
          facts.push({
            label: t('Spitzenhelligkeit'), value: `${num(l.max, 0)} ${l.unit}`.trim(),
            sub: t('um {time}', {time: fmtDate(formats.hm, l.max_ts)}),
          });
        }
        return facts;
      },

      setDaylightDays(days) {
        if (this.daylightDays === days) return;
        this.daylightDays = days;
        writeStore({daylightDays: days});
        this.loadDaylight();
      },

      async loadDaylight() {
        const stichtag = this.stichtag();
        const seq = ++this._daylightSeq;
        this.daylightError = '';
        try {
          const data = await this.fetchJson(`wetterdashboard/tageslicht?days=${this.daylightDays}${stichtag ? `&date=${encodeURIComponent(stichtag)}` : ''}`);
          if (seq !== this._daylightSeq) return;  // ein neuerer Tag hat überholt
          this.daylight = data;
          this.$nextTick(() => this.drawDaylight());
          if (!this.daylength) this.loadDaylength();
        } catch (e) {
          if (seq === this._daylightSeq) this.daylightError = t('Das Tageslicht konnte nicht geladen werden.');
        }
      },

      daylightClock(stamp) {
        return stamp == null ? '–' : fmtDate(formats.hm, stamp);
      },

      daylightDuration(seconds, approx) {
        if (seconds == null) return '–';
        const minutes = Math.round(seconds / 60);
        const text = t('{h} h {m} Min.', {h: Math.floor(minutes / 60), m: String(minutes % 60).padStart(2, '0')});
        return (approx ? '≈ ' : '') + text;
      },

      daylightMinutes(seconds, approx) {
        return seconds == null ? '–' : (approx ? '≈ ' : '') + t('{n} Min.', {n: num(seconds / 60, 0)});
      },

      daylightSpan(day) {
        if (day.from == null) return '–';
        if (day.ongoing) return t('ab {time}', {time: this.daylightClock(day.from)});
        return day.to == null ? this.daylightClock(day.from) : `${this.daylightClock(day.from)}–${this.daylightClock(day.to)}`;
      },

      daylightHead() {
        const day = this.daylight && this.daylight.day;
        if (!day) return '';
        if (!day.resolution) return t('Für diesen Tag liegen keine Werte vor.');
        if (this.daylightStartedBright()) {
          const start = this.daylightClock(day.points[0][0]);
          return day.to == null
            ? t('Hell seit Beginn der Aufzeichnung um {start} Uhr; der Tagesbeginn davor fehlt.', {start})
            : t('Hell bis {to} Uhr; die Aufzeichnung setzt erst um {start} Uhr ein, der Tagesbeginn fehlt.', {to: this.daylightClock(day.to), start});
        }
        if (day.from == null) return t('Der Sensor erreichte an diesem Tag {n} lx nicht.', {n: num(this.daylight.day_lx, 0)});
        const values = {span: this.daylightSpan(day), length: this.daylightDuration(day.length, day.approx)};
        return day.ongoing ? t('Hell {span}, bisher {length} Tageslicht', values) : t('Hell {span} Uhr, {length} Tageslicht', values);
      },

      // Die Aufzeichnung setzt schon über der Tag-Schwelle ein (Sensor erst seit Kurzem im Archiv): kein Anstieg
      // sichtbar, der Tagesbeginn ist unbekannt, nicht „nie erreicht“.
      daylightStartedBright() {
        const data = this.daylight;
        const day = data && data.day;
        return !!(day && day.resolution === 'fine' && day.from == null && day.points && day.points.length
          && day.points[0][1] >= data.day_lx);
      },

      daylightStats() {
        const data = this.daylight;
        if (!data || !data.day.resolution) return [];
        const day = data.day;
        const basis = day.approx ? t('Stundenraster, auf eine Stunde genau') : t('Minutenwerte');
        return [
          {
            kind: 'day', icon: 'sun', label: t('Tag ab / bis'),
            value: day.from == null ? (day.to != null && this.daylightStartedBright() ? `– / ${this.daylightClock(day.to)}` : '–') : (day.to == null ? this.daylightClock(day.from) : `${this.daylightClock(day.from)} / ${this.daylightClock(day.to)}`),
            sub: this.daylightStartedBright() ? t('Aufzeichnung ab {time}', {time: this.daylightClock(day.points[0][0])}) : basis,
          },
          {kind: 'length', icon: 'clock', label: t('Tageslänge'), value: this.daylightDuration(day.length, day.approx), sub: t('über {n} lx', {n: num(data.day_lx, 0)})},
          {
            kind: 'dawn', icon: 'dusk', label: t('Dämmerung morgens'), value: this.daylightMinutes(day.morning, day.approx),
            sub: day.dawn != null ? t('ab {time} (über {n} lx)', {time: this.daylightClock(day.dawn), n: num(data.night_lx, 0)}) : '',
          },
          {
            kind: 'dusk', icon: 'dusk', label: t('Dämmerung abends'), value: this.daylightMinutes(day.evening, day.approx),
            sub: day.dusk != null ? t('bis {time} (unter {n} lx)', {time: this.daylightClock(day.dusk), n: num(data.night_lx, 0)}) : '',
          },
        ];
      },

      daylightNote() {
        const day = this.daylight && this.daylight.day;
        if (!day || day.resolution !== 'hour') return '';
        return t('Für diesen Tag liegen nur Stundenwerte vor. Eine Stunde zählt als Tag, wenn ihr Mittel die Tag-Schwelle erreicht; die Zeiten sind auf eine Stunde genau.');
      },

      // Tage ohne Werte stehen nicht in der Tabelle, ein Satz nennt stattdessen, seit wann es Daten gibt.
      daylightHistoryNote() {
        const data = this.daylight;
        if (!data) return '';
        const empty = data.compare.filter((row) => !row.resolution).length;
        if (!empty) return '';
        const known = data.compare.filter((row) => row.resolution);
        const since = known.length ? utcDayMonth.format(new Date(`${known[known.length - 1].date}T12:00:00Z`)) : '';
        return since
          ? t('Für {n} frühere Tage liegen keine Werte vor: Der Sensor wird erst seit dem {date} archiviert.', {n: empty, date: since})
          : t('Für die letzten Tage liegen keine Werte vor.');
      },

      daylightRows() {
        const data = this.daylight;
        if (!data) return [];
        const rows = data.compare.filter((row) => row.resolution);
        return rows.map((row, i) => {
          const running = !!row.ongoing;
          // Änderung zum Vortag nur bei minutengenauen Tagen, auf Stundenwerten wäre sie nur Rauschen.
          const prev = rows[i + 1];
          let delta = '';
          if (!running && !row.approx && row.length != null && prev && !prev.ongoing && !prev.approx && prev.length != null) {
            const minutes = Math.round((row.length - prev.length) / 60);
            delta = (minutes > 0 ? '+' : minutes < 0 ? '−' : '±') + t('{n} Min.', {n: num(Math.abs(minutes), 0)});
          }
          return {
            date: row.date, current: row.date === data.day.date, running, delta,
            day: utcDayMonth.format(new Date(`${row.date}T12:00:00Z`)),
            span: this.daylightSpan(row),
            length: running ? t('läuft') : this.daylightDuration(row.length, row.approx),
            morning: this.daylightMinutes(row.morning, row.approx),
            evening: this.daylightMinutes(row.evening, row.approx),
            sunFrom: row.sun_from == null ? '–' : `${num(row.sun_from, 1)}°`,
            sunTo: row.sun_to == null ? '–' : `${num(row.sun_to, 1)}°`,
          };
        });
      },

      // Jahresverlauf der Tageslänge: eine Linie je Jahr über denselben Kalendertagen, stundengenau.
      async loadDaylength(force = false) {
        if (this.daylength && !force) { this.$nextTick(() => this.drawDaylength()); return; }
        const seq = this._daylengthSeq = (this._daylengthSeq || 0) + 1;  // Laufnummer (Code-Review F-N2)
        try {
          const daylength = await this.fetchJson(`wetterdashboard/tageslaenge?past_years=${this.daylengthPast === 'all' ? 0 : Number(this.daylengthPast)}`);
          if (seq !== this._daylengthSeq) return;
          this.daylength = daylength;
          this.$nextTick(() => this.drawDaylength());
        } catch (e) {
          if (seq === this._daylengthSeq) this.daylength = null;
        }
      },

      // Auswahl „Vergleichsjahre“ wie beim Niederschlag: 3, 5 und 10, soweit das Archiv mehr frühere Jahre hat, dazu „Alle (n)“.
      daylengthPastOptions() {
        const count = this.daylength ? this.daylength.past_available || 0 : 0;
        if (count <= 3) return [];
        return [
          ...[3, 5, 10].filter((n) => count > n).map((n) => ({value: String(n), label: String(n)})),
          {value: 'all', label: t('Alle ({n})', {n: count})},
        ];
      },

      shownDaylengthPast() {
        const count = this.daylength ? this.daylength.past_available || 0 : 0;
        return this.daylengthPast !== 'all' && Number(this.daylengthPast) < count ? this.daylengthPast : 'all';
      },

      setDaylengthPast(value) {
        this.daylengthPast = value;
        writeStore({daylengthPast: value});
        this.loadDaylength(true);  // die alte Kurve bleibt stehen, bis die neue da ist
      },

      daylengthNote() {
        const data = this.daylength;
        if (!data || !data.days.length) return '';
        const years = [...new Set(data.days.map((row) => row[0].slice(0, 4)))];
        const longest = data.days.reduce((a, b) => (b[1] > a[1] ? b : a));
        const full = new Intl.DateTimeFormat(LOCALE, {day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC'});
        const at = (iso) => full.format(new Date(`${iso}T12:00:00Z`));
        const text = t('Der Sensor zeigt von {first} bis {last} Tage mit Werten, am längsten {hours} h am {day}.', {
          first: at(data.days[0][0]), last: at(data.days[data.days.length - 1][0]), hours: num(longest[1], 0), day: at(longest[0]),
        });
        return years.length > 1 ? text : `${text} ${t('Ein Vorjahr zum Vergleichen gibt es noch nicht.')}`;
      },

      drawDaylength() {
        const data = this.daylength;
        const element = this.$refs.daylengthChart;
        if (!data || !element) return;
        const colors = palette();
        // Alle Jahre auf ein Schaltjahr (2000) abbilden, damit gleiche Kalendertage übereinander liegen.
        const byYear = new Map();
        for (const [iso, hours] of data.days) {
          const year = iso.slice(0, 4);
          if (!byYear.has(year)) byYear.set(year, []);
          byYear.get(year).push([Date.UTC(2000, Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))), hours, iso]);
        }
        // Neuestes Jahr zuerst, wie in den anderen Jahresdiagrammen: Legende und Farben (das neueste in der ersten Farbe).
        const years = [...byYear.keys()].sort().reverse();
        const latest = years[0];
        // Achse ab dem nächsten Vielfachen von 3 h unter der kürzesten Tageslänge: im Winter bei uns ab 6 h,
        // weiter im Norden bleibt Platz bis 0 h.
        const shortest = Math.min(...data.days.map((row) => row[1]));
        const floor = Math.max(0, Math.floor((shortest - 1) / 3) * 3);
        const grid = gridForLegend(element, years, {right: 12}, 28);
        growForLegend(element, grid, 28);
        const chart = chartFor('daylength', element);
        chart.setOption({
          animation: false, grid, legend: legendBox(colors, years),
          xAxis: {
            type: 'time', min: Date.UTC(2000, 0, 1), max: Date.UTC(2000, 11, 31), ...axisStyle(colors), splitLine: {show: false},
            axisLabel: {color: colors.text, fontSize: scaledFont(11), formatter: (ms) => monthName(new Date(ms).getUTCMonth() + 1, 'short')},
          },
          yAxis: {type: 'value', min: floor, max: 18, interval: 3, ...axisStyle(colors), axisLabel: {color: colors.text, fontSize: scaledFont(11), formatter: (value) => `${value} h`}},
          tooltip: {
            trigger: 'item', confine: true, backgroundColor: colors.surface, borderColor: colors.grid,
            textStyle: {color: colors.ink, fontSize: scaledFont(12)},
            formatter: (param) => `<b>${escapeHtml(utcDayMonth.format(new Date(`${param.data[2]}T12:00:00Z`)))}.${escapeHtml(param.data[2].slice(0, 4))}</b><br>${escapeHtml(this.daylightDuration(param.data[1] * 3600, true))}`,
          },
          series: years.map((year, index) => ({
            name: year, type: 'line', symbol: 'none', data: byYear.get(year), connectNulls: false,
            lineStyle: {width: year === latest ? 2.6 : 1.6, opacity: year === latest ? 1 : 0.6},
            itemStyle: {color: this.heatColor(index)},
          })),
        }, true);
        requestAnimationFrame(() => chart.resize());
      },

      drawDaylight() {
        const data = this.daylight;
        const element = this.$refs.daylightChart;
        if (!data || !element) return;
        const day = data.day;
        const colors = palette();
        const kindName = (value) => (value >= data.day_lx ? t('Tag') : value >= data.night_lx ? t('Dämmerung') : t('Nacht'));
        const bandColor = {
          night: {color: colors.ink, opacity: 0.14},
          dusk: {color: cssVar('--chart-3'), opacity: 0.2},
          day: {color: cssVar('--chart-7'), opacity: 0.22},
        };
        const peak = Math.max(1000, ...day.points.map((point) => point[1]));
        const chart = chartFor('daylight', element);
        chart.setOption({
          animation: false, grid: gridFor(element, {top: 16, right: 12}),
          xAxis: {
            type: 'value', min: day.start * 1000, max: day.end * 1000, interval: 3 * 3600 * 1000, ...axisStyle(colors),
            splitLine: {show: false}, axisLabel: {color: colors.text, fontSize: scaledFont(11), formatter: (ms) => fmtDate(formats.hm, ms / 1000)},
          },
          yAxis: {type: 'value', min: 0, max: peak, name: 'lx', nameTextStyle: {color: colors.text}, ...axisStyle(colors)},
          tooltip: {
            trigger: 'axis', confine: true, backgroundColor: colors.surface, borderColor: colors.grid,
            textStyle: {color: colors.ink, fontSize: scaledFont(12)},
            formatter: (params) => {
              const point = params[0].value;
              let html = `<b>${escapeHtml(fmtDate(formats.hm, point[0] / 1000))}</b><br>${escapeHtml(num(point[1], 0))} lx · ${escapeHtml(kindName(point[1]))}`;
              const hour = (day.hours || []).find((row) => row[0] * 1000 + 1800000 === point[0]);
              if (hour) html += `<br>${escapeHtml(t('Max {n} lx', {n: num(hour[2], 0)}))}`;
              return html;
            },
          },
          series: [{
            type: 'line', data: day.points.map((point) => [point[0] * 1000, point[1]]), symbol: day.resolution === 'hour' ? 'circle' : 'none',
            symbolSize: 5, lineStyle: {color: colors.cur, width: 2.4}, itemStyle: {color: colors.cur},
            markArea: {
              silent: true,
              data: day.bands.map(([from, to, kind]) => [
                {xAxis: from * 1000, itemStyle: bandColor[kind]}, {xAxis: to * 1000},
              ]),
            },
            markLine: {
              silent: true, symbol: 'none',
              lineStyle: {color: colors.faint, type: 'dashed', width: 1},
              label: {color: colors.text, fontSize: scaledFont(11), position: 'insideEndTop'},
              data: [
                {yAxis: data.night_lx, label: {formatter: t('Nacht unter {n} lx', {n: num(data.night_lx, 0)})}},
                {yAxis: data.day_lx, label: {formatter: t('Tag ab {n} lx', {n: num(data.day_lx, 0)})}},
              ],
            },
          }],
        }, true);
        requestAnimationFrame(() => chart.resize());
      },

      // Temperaturen im Vergleich (Reiter „Temperatur & Klima“)
      async loadTemps() {
        this.tempError = '';
        const seq = ++this._tempsSeq;
        try {
          const range = this.tempRange ? `start=${this.tempRange.start}&end=${this.tempRange.end}` : `days=${this.tempDays}`;
          const data = await this.fetchJson(`wetterdashboard/temperaturen?${range}`);
          if (seq !== this._tempsSeq) return;  // eine neuere Anfrage hat überholt
          this.tempCmp = data;
          this.$nextTick(() => this.drawTemps());
        } catch (e) {
          if (seq === this._tempsSeq) this.tempError = t('Die Temperaturen konnten nicht geladen werden.');
        }
      },

      setTempDays(days) {
        this.tempDays = days;
        this.tempRange = null;
        this.tempRangeOpen = '';
        writeStore({tempRange: null});
        this.loadTemps();
      },

      // Eigener Zeitraum der Temperaturen: Tag von … bis …, höchstens zehn Jahre, nicht über heute hinaus.
      todayIso() {
        const p = window.ServerTime.parts(Date.now() / 1000);
        return `${p.year}-${String(p.month).padStart(2, '0')}-${String(p.day).padStart(2, '0')}`;
      },

      tempRangeLabel() {
        const r = this.tempRange;
        if (!r) return t('Eigener Zeitraum');
        const format = (iso) => utcDate.format(new Date(`${iso}T12:00:00Z`));
        return `${format(r.start)}–${format(r.end)}`;
      },

      // `where` nennt die Karte (temp oder humid), von der aus das Fenster aufgeht: beide teilen sich die Auswahl, aber nur ein Fenster ist offen.
      openTempRange(where) {
        if (this.tempRangeOpen === where) { this.tempRangeOpen = ''; return; }
        const today = this.todayIso();
        this.draftEnd = this.tempRange ? this.tempRange.end : today;
        this.draftStart = this.tempRange ? this.tempRange.start : (this.tempCmp && this.tempCmp.dates.length ? this.tempCmp.dates[0] : today);
        this.tempRangeError = '';
        this.tempRangeOpen = where;
      },

      applyTempRange() {
        const start = this.draftStart;
        const end = this.draftEnd;
        if (!ISO_DAY.test(start) || !ISO_DAY.test(end)) { this.tempRangeError = t('Von und Bis wählen.'); return; }
        if (end < start) { this.tempRangeError = t('Das Ende liegt vor dem Anfang.'); return; }
        if (end > this.todayIso()) { this.tempRangeError = t('Das Ende liegt nach heute.'); return; }
        const days = Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86400000) + 1;
        if (days > MAX_TEMP_SPAN_DAYS) { this.tempRangeError = t('Der Zeitraum darf höchstens zehn Jahre lang sein.'); return; }
        this.tempRangeError = '';
        this.tempRangeOpen = '';
        this.tempRange = {start, end};
        writeStore({tempRange: this.tempRange});
        this.loadTemps();
      },

      drawTemps() {
        const data = this.tempCmp;
        if (!data) return;
        const off = this.roomsOff;
        if (data.series.length) this.drawComparison('temps', this.$refs.tempChart, data, WetterRooms.visible(data.series, off), '°C', 1);
        if (data.humidity && data.humidity.length) this.drawComparison('humid', this.$refs.humidChart, data, WetterRooms.visible(data.humidity, off), '%', 0);
      },

      // Räume der weiteren Sensoren für die Auswahl über den Diagrammen; ab zwei Räumen sichtbar.
      // Farbe eines Raums aus dem Setup: die Diagrammfarbe als CSS-Wert, leer ohne Auswahl.
      roomColorOf(room) {
        const number = room ? this.roomColorNumbers()[room] : '';
        return roomColorCss(number);
      },

      // Gespeicherte Farben; Räume ohne Eintrag (etwa frisch hinzugefügt) bekommen wie in der Einrichtung die nächste freie, danach reihum.
      roomColorNumbers() {
        const next = {...this.roomColors};
        const rooms = this.tempCmp ? WetterRooms.roomsOf(this.tempCmp, {}).filter(Boolean) : [];
        const used = new Set(Object.values(next));
        let turn = Object.keys(next).length;
        rooms.forEach((room) => {
          if (next[room]) return;
          // Nach den acht Diagrammfarben folgen aufgehellte (9–16) und abgedunkelte (17–24) Abwandlungen: so gleicht keine Raumfarbe der anderen.
          const free = Array.from({length: 24}, (_, k) => String(k + 1)).find((n) => !used.has(n));
          next[room] = free || String(turn % 24 + 1);
          used.add(next[room]);
          turn += 1;
        });
        return next;
      },

      roomChips() {
        const rooms = this.tempCmp ? WetterRooms.roomsOf(this.tempCmp, this.roomOrder) : [];
        if (rooms.length < 2) return [];
        // Mit Etagen aus Home Assistant stehen die Räume gruppiert, vor der ersten eines Etagenblocks der Name der Etage.
        const floors = WetterRooms.floorsOf(this.tempCmp, this.roomOrder);
        const grouped = floors.some((entry) => entry.floor);
        const order = grouped ? floors.flatMap((entry) => entry.rooms.map((room) => ({room, floor: entry.floor}))) : rooms.map((room) => ({room, floor: ''}));
        const seen = new Set();
        let last = null;
        const chips = [];
        for (const {room, floor} of order) {
          if (seen.has(room)) continue;
          seen.add(room);
          const head = grouped && floor !== last;
          const rooms = head ? (floors.find((entry) => entry.floor === floor) || {rooms: []}).rooms : [];
          const state = head ? WetterRooms.floorState(rooms, this.roomsOff) : '';
          chips.push({
            name: room, label: room || t('Ohne Raum'), floor, color: this.roomColorOf(room), floorLabel: head ? (floor || t('Ohne Etage')) : '',
            floorState: state, floorMark: {on: '●', part: '◐', off: '○'}[state] || '', on: !this.roomsOff.includes(room),
          });
          last = floor;
        }
        return chips;
      },

      // Die Chips je Etage: der Etagenname steht links neben den Chips; ohne Etagen gibt es eine Gruppe ohne Namen.
      roomGroups() {
        const groups = [];
        this.roomChips().forEach((chip) => {
          if (!groups.length || chip.floorLabel) {
            groups.push({key: chip.floorLabel || '-', floor: chip.floor, floorLabel: chip.floorLabel, floorState: chip.floorState, floorMark: chip.floorMark, chips: []});
          }
          groups[groups.length - 1].chips.push(chip);
        });
        return groups;
      },

      toggleRoom(name) {
        this.roomsOff = this.roomsOff.includes(name) ? this.roomsOff.filter((n) => n !== name) : [...this.roomsOff, name];
        writeStore({roomsOff: this.roomsOff});
        this.drawTemps();
      },

      // Klick auf eine Etage: alle ihre Räume aus- oder einblenden.
      toggleFloorRooms(floor) {
        const entry = WetterRooms.floorsOf(this.tempCmp, this.roomOrder).find((e) => e.floor === floor);
        if (!entry) return;
        this.roomsOff = WetterRooms.toggleFloor(entry.rooms, this.roomsOff);
        writeStore({roomsOff: this.roomsOff});
        this.drawTemps();
      },

      showAllRooms() {
        this.roomsOff = [];
        writeStore({roomsOff: []});
        this.drawTemps();
      },

      toggleCmpLegend(name) {
        this.cmpLegendOpen = {...this.cmpLegendOpen, [name]: !this.cmpLegendOpen[name]};
        writeStore({cmpLegendOpen: this.cmpLegendOpen});
        this.drawTemps();
      },

      // Linien je Sensor über die letzten Tage; die Einheit steht an der Achse (Temperatur und Feuchte nie gemischt).
      drawComparison(name, element, data, series, fallbackUnit, decimals) {
        if (!element) return;
        const colors = palette();
        // Über ein Jahr hinaus braucht der Tag die Jahreszahl (sonst wäre der 1.5. nicht von dem des Vorjahres zu unterscheiden).
        const dayFormat = data.dates.length > 366 ? utcDateShort : utcDayMonth;
        const labels = data.dates.map((iso) => dayFormat.format(new Date(`${iso}T00:00:00Z`)));
        const unit = (series[0] && series[0].unit) || fallbackUnit;
        // Die Farbe richtet sich nach der Stelle in der ganzen Liste (_i), nicht nach der in der Auswahl.
        // Zusatzsensoren mit Raum tragen die Raumfarbe (wie Auswahl, Kachel und Tabelle); weitere Linien desselben Raums gestrichelt.
        const roomNumbers = this.roomColorNumbers();
        const roomColorLine = (row) => (String(row.key).startsWith('temperature:') && row.room && roomNumbers[row.room]) ? resolveColor(roomColorCss(roomNumbers[row.room])) : '';
        const colorOf = (row, index) => roomColorLine(row) || this.heatColor(row._i != null ? row._i : index);
        const seenRooms = new Set();
        const dashOf = (row) => {
          if (!roomColorLine(row)) return 'solid';
          const again = seenRooms.has(row.room);
          seenRooms.add(row.room);
          return again ? 'dashed' : 'solid';
        };
        const names = series.map((row) => row.label);
        // Am Handy ist die Legende ab fünf Linien eingeklappt (Schalter über dem Diagramm); sonst bekommt sie zusätzliche Höhe,
        // die Zeichenfläche bleibt gleich groß.
        const narrow = chartWidth(element) < 520;
        const collapsible = narrow && names.length > 4;
        const legendHidden = collapsible && !this.cmpLegendOpen[name];
        this.cmpLegend = {...this.cmpLegend, [name]: {toggle: collapsible, count: names.length}};
        const grid = legendHidden ? gridFor(element, {right: 8, top: 30}) : gridForLegend(element, names, {right: 8});
        element.style.height = ((narrow ? 260 : 340) + grid.top) + 'px';
        const chart = chartFor(name, element);
        chart.setOption({
          animation: false, grid, legend: {...legendBox(colors, names), show: !legendHidden},
          xAxis: {type: 'category', data: labels, boundaryGap: false, ...axisStyle(colors), splitLine: {show: false}},
          yAxis: {type: 'value', scale: true, name: unitLabel(unit), nameTextStyle: {color: colors.text}, ...axisStyle(colors)},
          tooltip: tooltipBox(colors, (params) => {
            let html = `<b>${escapeHtml(labels[params[0].dataIndex])}</b>`;
            for (const param of params) {
              const value = param.value == null ? '–' : `${num(param.value, decimals)} ${unitLabel(unit)}`;
              html += `<br>${param.marker}${escapeHtml(param.seriesName)}: ${escapeHtml(value)}`;
            }
            return html;
          }),
          series: series.map((row, index) => ({
            name: row.label, type: 'line', data: row.values, symbol: 'none', connectNulls: false,
            z: index === 0 ? 5 : 2,
            lineStyle: {color: colorOf(row, index), width: index === 0 ? 3 : 2, type: dashOf(row)},
            itemStyle: {color: colorOf(row, index)},
          })),
        }, true);
        chart.resize();
      },

      // Niederschlag
      async loadPrecip() {
        this.precipError = '';
        const seq = ++this._precipSeq;
        try {
          const data = await this.fetchJson(`wetterdashboard/niederschlag?mode=${this.precipMode}&past_years=${this.precipPast === 'all' ? 0 : Number(this.precipPast)}`);
          if (seq !== this._precipSeq) return;  // eine neuere Anfrage hat überholt
          this.precip = data;
          this.$nextTick(() => this.drawPrecip());
        } catch (e) {
          if (seq === this._precipSeq) this.precipError = t('Der Niederschlag konnte nicht geladen werden.');
        }
      },

      // Auswahl „Vergleichsjahre“: 3, 5 und 10, soweit das Archiv mehr frühere Jahre hat, dazu „Alle (n)“; bei höchstens drei Jahren entfällt sie.
      precipPastOptions() {
        const count = this.precip ? this.precip.past_available || 0 : 0;
        if (count <= 3) return [];
        return [
          ...[3, 5, 10].filter((n) => count > n).map((n) => ({value: String(n), label: String(n)})),
          {value: 'all', label: t('Alle ({n})', {n: count})},
        ];
      },

      // Ein gemerkter Wert, der nichts mehr kürzt, zeigt „Alle“.
      shownPrecipPast() {
        const count = this.precip ? this.precip.past_available || 0 : 0;
        return this.precipPast !== 'all' && Number(this.precipPast) < count ? this.precipPast : 'all';
      },

      setPrecipPast(value) {
        this.precipPast = value;
        writeStore({precipPast: value});
        this.loadPrecip();
      },

      setPrecipMode(mode) {
        this.precipMode = mode;
        this.precip = null;
        this.precipHours = null;
        this.pcmp = null;
        this.loadPrecip();
        this.loadPrecipHours();
        this.loadPcmp();
      },

      // ---- Stundenwerte: Niederschlag je Stunde des Stichtags (heute, wenn keiner gewählt ist) ----

      async loadPrecipHours() {
        const seq = ++this._precipHoursSeq;
        this.precipHoursError = '';
        const stichtag = this.stichtag();
        try {
          const data = await this.fetchJson(`wetterdashboard/niederschlag-stunden?mode=${this.precipMode}${stichtag ? `&date=${encodeURIComponent(stichtag)}` : ''}`);
          if (seq !== this._precipHoursSeq) return;  // eine neuere Anfrage hat überholt
          this.precipHours = data;
          this.$nextTick(() => this.drawPrecipHours());
        } catch (e) {
          if (seq === this._precipHoursSeq) this.precipHoursError = t('Die Stundenwerte konnten nicht geladen werden.');
        }
      },

      // Satz über dem Chart: Tag, Summe und stärkste Stunde; ohne Werte der Hinweis, ab wann es Stundenwerte gibt.
      precipHoursHeadline() {
        const h = this.precipHours;
        if (!h) return '';
        const unit = h.unit;
        const decimals = unit === 'min' ? 0 : 1;
        if (h.total == null) {
          return h.available_from == null
            ? t('Noch keine Stundenwerte.')
            : t('Stundenwerte gibt es erst ab {date}.', {date: fmtDate(formats.dmy, h.available_from)});
        }
        // Minuten ab einer Stunde als „4 h 35 min“, wie die Karte darüber in Stunden rechnet.
        const total = unit === 'min' && h.total >= 60
          ? {value: t('{hours} h {minutes} Min.', {hours: Math.floor(h.total / 60), minutes: Math.round(h.total % 60)}), unit: ''}
          : {value: num(h.total, decimals), unit: unitLabel(unit)};
        let text = t('{value} {unit} an diesem Tag', total);
        if (h.peak) {
          const from = fmtDate(formats.hm, h.peak.start);
          const to = fmtDate(formats.hm, h.peak.start + 3600);
          text += ' · ' + t('stärkste Stunde {from}–{to} Uhr mit {value} {unit}', {from, to, value: num(h.peak.value, decimals), unit: unitLabel(unit)});
        }
        return text.replace(/\s+/g, ' ').trim();
      },

      // Beginnt der Tag vor dem ersten Stundenwert, steht der Hinweis darunter.
      precipHoursNote() {
        const h = this.precipHours;
        if (!h || h.total == null || h.available_from == null) return '';
        return h.hours.length && h.hours[0][0] < h.available_from
          ? t('Stundenwerte gibt es erst ab {date}.', {date: fmtDate(formats.dmy, h.available_from)})
          : '';
      },

      drawPrecipHours() {
        const h = this.precipHours;
        const element = this.$refs.precipHoursChart;
        if (!h || !element || h.total == null) return;
        const colors = palette();
        const unit = h.unit;
        const decimals = unit === 'min' ? 0 : 1;
        const narrow = element.clientWidth < 520;
        const stamps = h.hours.map((row) => row[0]);
        const values = h.hours.map((row) => row[1]);
        // Runde Schritte und Zahlen im Format der Seite (Komma statt Punkt); Minuten laufen fest bis 60.
        const top = Math.max(0, ...values.filter((value) => value != null));
        const step = unit === 'min' ? 15 : niceStep(top / 4);
        const axisMax = unit === 'min' ? 60 : Math.max(step, Math.ceil(top / step - 1e-9) * step);
        const axisDecimals = step < 1 ? 1 : 0;
        const chart = chartFor('precipHours', element);
        chart.setOption({
          animation: false, grid: gridFor(element, {top: 30, right: 16}),
          xAxis: {
            type: 'category', data: stamps, ...axisStyle(colors), splitLine: {show: false},
            axisLabel: {
              color: colors.text, fontSize: scaledFont(11), hideOverlap: true,
              interval: (index) => index % (narrow ? 6 : 3) === 0,
              formatter: (stamp) => fmtDate(formats.hm, stamp).slice(0, 2),
            },
          },
          yAxis: {
            type: 'value', min: 0, max: axisMax, interval: step, name: unitLabel(unit), nameTextStyle: {color: colors.text}, ...axisStyle(colors),
            axisLabel: {color: colors.text, fontSize: scaledFont(11), formatter: (value) => num(value, axisDecimals)},
          },
          tooltip: tooltipBox(colors, (params) => {
            const i = params[0].dataIndex;
            const stamp = stamps[i];
            const value = values[i];
            const head = `<b>${escapeHtml(fmtDate(formats.hm, stamp))}–${escapeHtml(fmtDate(formats.hm, stamp + 3600))}</b>`;
            return `${head}<br>${value == null ? '–' : `${escapeHtml(num(value, decimals))} ${escapeHtml(unitLabel(unit))}`}`;
          }),
          series: [{
            type: 'bar', data: values, barCategoryGap: '30%', barMinWidth: 2,
            itemStyle: {color: colors.cur},
            label: {show: true, position: 'top', color: colors.ink, fontSize: scaledFont(11), formatter: (point) => (point.value > 0 ? num(point.value, decimals) : '')},
          }],
        }, true);
        requestAnimationFrame(() => chart.resize());
      },

      // ---- Niederschlag im Vergleich: Tageswerte gegen den Vorzeitraum (dieselbe Berechnung wie der Tagesverlauf der Übersicht) ----

      async loadPcmp() {
        const seq = ++this._pcmpSeq;
        this.pcmpError = '';
        const range = this.pcmpRange ? `start=${this.pcmpRange.start}&end=${this.pcmpRange.end}` : `days=${this.pcmpDays}`;
        try {
          const data = await this.fetchJson(`wetterdashboard/tagesverlauf?metric=precip&mode=${this.precipMode}&${range}&compare=${this.pcmpCompare}`);
          if (seq !== this._pcmpSeq) return;  // eine neuere Anfrage hat überholt
          this.pcmp = data;
          this.$nextTick(() => this.drawPcmp());
        } catch (e) {
          if (seq === this._pcmpSeq) this.pcmpError = t('Der Tagesverlauf konnte nicht geladen werden.');
        }
      },

      setPcmpDays(days) {
        this.pcmpDays = days;
        this.pcmpRange = null;
        this.pcmpRangeOpen = false;
        writeStore({pcmpDays: days, pcmpRange: null});
        this.loadPcmp();
      },

      setPcmpCompare() {
        writeStore({pcmpCompare: this.pcmpCompare});
        this.loadPcmp();
      },

      pcmpRangeLabel() {
        const r = this.pcmpRange;
        if (!r) return t('Eigener Zeitraum');
        const format = (iso) => utcDate.format(new Date(`${iso}T12:00:00Z`));
        return `${format(r.start)}–${format(r.end)}`;
      },

      openPcmpRange() {
        if (this.pcmpRangeOpen) { this.pcmpRangeOpen = false; return; }
        const today = this.todayIso();
        this.pcmpDraftEnd = this.pcmpRange ? this.pcmpRange.end : today;
        this.pcmpDraftStart = this.pcmpRange ? this.pcmpRange.start : (this.pcmp && this.pcmp.from ? this.pcmp.from : today);
        this.pcmpRangeError = '';
        this.pcmpRangeOpen = true;
      },

      applyPcmpRange() {
        const start = this.pcmpDraftStart;
        const end = this.pcmpDraftEnd;
        if (!ISO_DAY.test(start) || !ISO_DAY.test(end)) { this.pcmpRangeError = t('Von und Bis wählen.'); return; }
        if (end < start) { this.pcmpRangeError = t('Das Ende liegt vor dem Anfang.'); return; }
        if (end > this.todayIso()) { this.pcmpRangeError = t('Das Ende liegt nach heute.'); return; }
        const days = Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86400000) + 1;
        if (days > MAX_TEMP_SPAN_DAYS) { this.pcmpRangeError = t('Der Zeitraum darf höchstens zehn Jahre lang sein.'); return; }
        this.pcmpRangeError = '';
        this.pcmpRangeOpen = false;
        this.pcmpRange = {start, end};
        writeStore({pcmpRange: this.pcmpRange});
        this.loadPcmp();
      },

      pcmpCompareName() {
        return this.pcmpCompare === 'year' ? t('Vorjahreszeitraum') : t('Vorzeitraum');
      },

      pcmpSummary() {
        return this.courseSummaryOf(this.pcmp, this.pcmpCompare);
      },

      drawPcmp() {
        const d = this.pcmp;
        const element = this.$refs.pcmpChart;
        if (!d || !element) return;
        const colors = palette();
        const chart = chartFor('pcmp', element);
        const nowName = this.pcmpRange ? this.pcmpRangeLabel() : t('Gewählter Zeitraum');
        chart.setOption(weatherCourse(d, {colors, narrow: element.clientWidth < 520, font: scaledFont, nowName, compareName: this.pcmpCompareName()}), true);
        requestAnimationFrame(() => chart.resize());
      },

      // ---- Kacheln „Heute“ im Reiter Niederschlag (Stichtag der Leiste) ----

      precipStand() {
        if (this.tilesAt) return t('Tagesende');
        return t('Stand {time}', {time: this.tilesStand}) + ' · ' + t('Summe seit Mitternacht');
      },

      // Spalten der Kacheln nach der Breite des Reiters (wie bei den anderen Gruppen): auf dem Handy zwei statt drei in einer Reihe.
      precipTileCols() {
        const width = (this.$root && this.$root.clientWidth) || window.innerWidth;
        return WetterLayout.tileColumns(this.precipTodayTiles().length, width - 48, 4, 0);
      },

      // Niederschlag und Regen (Dauer) wie in der Übersicht, dazu die stärkste Stunde des Tages und, solange es um heute geht, der aktuelle Zustand.
      precipTodayTiles() {
        const out = [];
        const tile = (key, role, icon, label, value, sub, source) => out.push({
          key, role, icon, label, value, sub, href: source ? this.entityHref(source.entity_id) : '', title: sub,
        });
        const mm = this.tilesFor('basis').find((x) => x.key === 'precip_mm');
        const dur = this.tilesFor('basis').find((x) => x.key === 'precip_dur');
        if (mm) tile('precip_mm', 'precip_mm', 'drop', mm.label, this.tileValue(mm), this.tileSub(mm), mm);
        if (dur) tile('precip_dur', 'precip_dur', 'rain', dur.label, this.tileValue(dur), this.tileSub(dur), dur);
        const h = this.precipHours;
        if (h && h.peak) {
          const decimals = h.unit === 'min' ? 0 : 1;
          tile('peak', 'precip_mm', 'clock', t('Stärkste Stunde'),
            `${escapeHtml(num(h.peak.value, decimals))}<small>${escapeHtml(unitLabel(h.unit))}</small>`,
            `${fmtDate(formats.hm, h.peak.start)}–${fmtDate(formats.hm, h.peak.start + 3600)} ${t('Uhr')}`, null);
        }
        const rain = !this.stichtag() ? this.conditionsRain() : null;
        if (rain) tile('now', 'precip_mm', 'sun', t('Aktuell'), escapeHtml(rain.text), rain.sub || '', null);
        return out;
      },

      // Stunden statt Minuten, wenn der Niederschlag aus einem Regensensor stammt (Plan: „in Stunden“).
      precipScale() {
        return this.precip && this.precip.mode === 'dur' ? 1 / 60 : 1;
      },

      precipUnit() {
        return this.precip && this.precip.mode === 'dur' ? 'h' : (this.precip ? this.precip.unit : '');
      },

      precipAmount(value) {
        return value == null ? '–' : `${num(value * this.precipScale(), 1)} ${this.precipUnit()}`;
      },

      precipDateText() {
        const p = this.precip;
        return p ? utcDayMonth.format(new Date(Date.UTC(2025, slotDate(p.today_slot).month - 1, slotDate(p.today_slot).day))) : '';
      },

      precipHeadline() {
        const p = this.precip;
        if (!p || p.total == null) return p ? t('Seit Jahresbeginn liegen noch keine Werte vor.') : '';
        const values = {value: this.precipAmount(p.total), date: this.precipDateText()};
        if (p.avg_to_date == null || p.avg_to_date === 0) {
          return p.previous_to_date == null
            ? t('{value} bis {date}', values)
            : t('{value} bis {date}, Vorjahr {previous}', {...values, previous: this.precipAmount(p.previous_to_date)});
        }
        const percent = (p.total - p.avg_to_date) / p.avg_to_date * 100;
        const full = {
          ...values, percent: num(Math.abs(percent), 0), avg: this.precipAmount(p.avg_to_date), n: p.avg_years.length,
        };
        if (Math.round(Math.abs(percent)) === 0) return t('{value} bis {date}, so viel wie im Ø ({avg}, aus {n} Jahren)', full);
        return percent < 0
          ? t('{value} bis {date}, {percent} % unter dem Ø ({avg}, aus {n} Jahren)', full)
          : t('{value} bis {date}, {percent} % über dem Ø ({avg}, aus {n} Jahren)', full);
      },

      precipKpis() {
        const p = this.precip;
        if (!p) return [];
        const kpis = [];
        const asDate = (iso) => utcDayMonth.format(new Date(iso + 'T12:00:00Z'));
        if (p.mode === 'dur') {
          kpis.push({icon: 'rain', label: t('Regenminuten'), value: escapeHtml(num(p.total, 0)) + '<small>min</small>', sub: ''});
        }
        kpis.push({
          icon: 'drop', label: p.mode === 'dur' ? t('Regentage (ab {n} Min.)', {n: num(p.threshold, 0)}) : t('Regentage (ab {n} mm)', {n: num(p.threshold, 1)}),
          value: escapeHtml(String(p.wet_days)), sub: t('seit Jahresbeginn'),
        });
        if (p.wettest) {
          kpis.push({
            icon: 'rain', label: p.mode === 'dur' ? t('Regenreichster Tag') : t('Nassester Tag'),
            value: escapeHtml(num(p.wettest.value * this.precipScale(), 1)) + `<small>${escapeHtml(this.precipUnit())}</small>`,
            sub: asDate(p.wettest.date),
          });
        }
        kpis.push({
          icon: 'sun', label: t('Längste Trockenphase'),
          value: escapeHtml(String(p.longest_dry_days)) + `<small>${escapeHtml(t('Tage'))}</small>`,
          sub: p.longest_dry_end ? t('bis {date}', {date: asDate(p.longest_dry_end)}) : '',
        });
        if (p.current_dry_days > 0) {
          kpis.push({icon: 'sun', label: t('Aktuell trocken'), value: escapeHtml(String(p.current_dry_days)) + `<small>${escapeHtml(t('Tage'))}</small>`, sub: ''});
        }
        return kpis;
      },

      drawPrecip() {
        const p = this.precip;
        const element = this.$refs.precipChart;
        if (!p) return;
        // Ohne Chart (beide Teile ausgeblendet) gibt es trotzdem die Monatstabelle.
        if (!element) { this.drawPrecipTable(palette()); return; }
        const colors = palette();
        const scale = this.precipScale();
        const unit = this.precipUnit();
        const labels = Array.from({length: 365}, (_x, slot) => slotLabel(slot));
        const cumulative = nullable(p.cumulative, scale);
        const previous = p.previous ? nullable(p.previous, scale) : null;
        const avg = nullable(p.avg, scale);
        const low = nullable(p.low, scale);
        const high = nullable(p.high, scale);
        const hasAvg = p.avg_years.length >= 2;
        const dailyMax = Math.max(0, ...p.daily.filter((v) => v != null)) * scale;
        // Zwei Teilcharts mit gemeinsamer Zeitachse: oben die Summen (laufendes Jahr, Vorjahre, Ø), unten die Tageswerte
        // über die volle Höhe ihres Teils. Früher teilten sich beide eine Fläche, die Balken bekamen über eine rechte Achse
        // nur das untere Drittel und blieben dadurch klein.
        const dayStep = niceStep(dailyMax / 3);
        const dayTop = Math.max(dayStep, Math.ceil(dailyMax / dayStep) * dayStep);
        const bandName = t('Spanne {from}–{to}', {from: p.avg_years[0], to: p.avg_years[p.avg_years.length - 1]});
        const series = [];
        const legend = [String(p.year)];
        if (hasAvg) {
          series.push({
            name: 'low', type: 'line', stack: 'band', data: low, symbol: 'none', silent: true,
            lineStyle: {opacity: 0}, tooltip: {show: false},
          }, {
            name: bandName, type: 'line', stack: 'band', symbol: 'none', silent: true, lineStyle: {opacity: 0},
            itemStyle: {color: colors.prev, opacity: 0.35},
            data: high.map((h, i) => (h == null || low[i] == null ? null : h - low[i])),
            areaStyle: {color: colors.prev, opacity: 0.16},
          }, {
            name: 'Ø', type: 'line', data: avg, symbol: 'none',
            lineStyle: {color: colors.text, width: 2, type: 'dashed'}, itemStyle: {color: colors.text},
          });
        }
        // Ältere Jahre in immer blasseren Tönen, alle in der Legende (neueste zuerst: Vorjahr, dann ältere).
        const olderYears = Object.keys(p.older || {}).sort().reverse();
        olderYears.slice().reverse().forEach((year) => {
          series.push({
            name: year, type: 'line', data: nullable(p.older[year], scale), symbol: 'none', silent: true,
            lineStyle: {color: colors.prev, width: 1.2, opacity: pastOpacity(olderYears.indexOf(year) + 1)},
            itemStyle: {color: colors.prev}, tooltip: {show: false},
          });
        });
        if (previous) {
          series.push({
            name: String(p.previous_year), type: 'line', data: previous, symbol: 'none',
            lineStyle: {color: colors.prev, width: 2}, itemStyle: {color: colors.prev},
          });
          legend.push(String(p.previous_year));
        }
        olderYears.forEach((year, index) => legend.push(legendEntry(year, colors.prev, pastOpacity(index + 1))));
        // Reihenfolge der Legende wie im Monatsvergleich: laufendes Jahr, Vorjahr, ältere Jahre, Ø.
        if (hasAvg) legend.push('Ø', {...legendEntry(bandName, colors.prev, 0.35), icon: 'rect'});
        // Welche Teile die Einrichtung zeigt (Summe oben, Tageswerte unten); fehlt einer, behält der andere seine Höhe
        // und der Chart wird entsprechend flacher. „Tageswert“ steht nicht in der Legende: Ausgeblendet bliebe nur
        // ein leerer Teil stehen.
        const parts = (element.dataset.parts || 'sum daily').split(' ');
        const showSum = parts.includes('sum');
        const showDaily = parts.includes('daily');
        series.push({
          name: String(p.year), type: 'line', data: cumulative, symbol: 'none', z: 5,
          lineStyle: {color: colors.cur, width: 3}, itemStyle: {color: colors.cur},
        });
        const sumSeries = showSum ? series : [];
        const dayIndex = showSum ? 1 : 0;
        const daySeries = showDaily ? [{
          name: t('Tageswert'), type: 'bar', xAxisIndex: dayIndex, yAxisIndex: dayIndex, data: nullable(p.daily, scale),
          barMaxWidth: 6, barMinWidth: 3, itemStyle: {color: colors.cur, opacity: 0.85},
        }] : [];
        const precipMin = chartWidth(element) < 520 ? 100 : 34;
        const grid = gridForLegend(element, showSum ? legend.map((entry) => (typeof entry === 'string' ? entry : entry.name)) : [], {}, precipMin);
        const fontPx = scaledFont(11);
        // Zeichenfläche aus der Höhe laut Stylesheet (auch bei verborgenem Reiter lesbar), ohne Legende, Monatsnamen und
        // die Lücke, in der die Einheit der Tageswerte steht: 60 % für die Summen, 40 % für die Tageswerte. Eine
        // mehrzeilige Legende kommt oben dazu und nimmt keinem Teil Höhe weg.
        element.style.height = '';
        const base = element.clientHeight || parseFloat(getComputedStyle(element).height) || 400;
        const bottom = grid.bottom + fontPx + 12;
        const gap = fontPx + 20;
        const plot = Math.max(120, base - precipMin - bottom - gap);
        const sumHeight = Math.round(plot * 0.6);
        const dayHeight = plot - sumHeight;
        const nameTop = fontPx + 14;  // Platz für die Einheit, wenn die Tageswerte allein stehen
        // Summenachse mit fester Schrittweite und Zahlen wie in der App; ECharts wählte sonst bei kleinen Summen
        // Zwischenmarken wie 0.5, die breiter waren als der geschätzte Rand.
        const sumMax = Math.max(0, ...[p.cumulative, p.previous, p.high, ...Object.values(p.older || {})]
          .filter(Boolean).flat().filter((v) => v != null)) * scale;
        const sumStep = niceStep(sumMax / 4);
        const sumTop = Math.max(sumStep, Math.ceil(sumMax / sumStep) * sumStep);
        const sumLabel = (value) => num(value, sumStep < 1 ? 1 : 0);
        const dayLabel = (value) => num(value, dayStep < 1 ? 1 : 0);
        // Beide Teile brauchen denselben linken Rand, sonst stehen Balken und Linien nicht über demselben Tag:
        // containLabel würde jeden Teil nach seinen eigenen Beschriftungen einrücken. Der Rand folgt der längsten Marke.
        const labelChars = Math.max(showSum ? sumLabel(sumTop).length : 1, showDaily ? dayLabel(dayTop).length : 1);
        const left = Math.round(grid.left + labelChars * fontPx * 0.62 + 8);
        const grids = [];
        if (showSum) grids.push({left, right: grid.right, top: grid.top, height: sumHeight});
        if (showDaily) grids.push({left, right: grid.right, top: showSum ? grid.top + sumHeight + gap : nameTop, height: dayHeight});
        const last = grids[grids.length - 1];
        element.style.height = (last.top + last.height + bottom) + 'px';
        // Die Höhe steht jetzt fest im Element: Wechselt die Breite über einen Breakpoint (Handy gedreht, Fenster
        // aufgezogen), zeichnet der Chart neu, statt mit der alten Höhe und Legendenhöhe stehen zu bleiben.
        this._precipNarrow = chartWidth(element) < 520;
        if (!this._precipWatch) {
          this._precipWatch = true;
          const redraw = () => { if (this.precip && this.$refs.precipChart) this.drawPrecip(); };
          ['(max-width:640px)', '(min-width:1500px)'].forEach((query) => window.matchMedia(query).addEventListener('change', redraw));
          window.addEventListener('resize', () => {
            const el = this.$refs.precipChart;
            if (el && el.clientWidth && (chartWidth(el) < 520) !== this._precipNarrow) redraw();
          });
        }
        const monthLines = {show: true, interval: (index) => index > 0 && MONTH_STARTS.includes(index), lineStyle: {color: colors.grid, opacity: 0.6}};
        const monthLabels = {
          color: colors.text, fontSize: fontPx,
          interval: (index) => MONTH_STARTS.includes(index),
          formatter: (_value, index) => monthName(slotDate(index).month, element.clientWidth < 520 ? 'narrow' : 'short'),
        };
        // Monatsnamen nur unter dem untersten Teil.
        const xAxis = grids.map((_g, index) => ({
          type: 'category', data: labels, boundaryGap: false, ...axisStyle(colors), splitLine: monthLines, gridIndex: index,
          axisLabel: index === grids.length - 1 ? monthLabels : {show: false},
        }));
        const yAxis = [];
        if (showSum) {
          yAxis.push({
            gridIndex: 0, type: 'value', min: 0, max: sumTop, interval: sumStep, name: unit, nameTextStyle: {color: colors.text},
            ...axisStyle(colors), axisLabel: {color: colors.text, fontSize: fontPx, formatter: sumLabel},
          });
        }
        if (showDaily) {
          yAxis.push({
            gridIndex: dayIndex, type: 'value', min: 0, max: dayTop, interval: dayStep,
            name: t('{unit}/Tag', {unit}), nameTextStyle: {color: colors.text, align: 'left', padding: [0, 0, 0, -(left - 4)]},
            ...axisStyle(colors),
            axisLabel: {color: colors.text, fontSize: fontPx, formatter: dayLabel},
          });
        }
        const chart = chartFor('precip', element);
        chart.setOption({
          animation: false, grid: grids, legend: showSum ? legendBox(colors, legend) : {show: false},
          axisPointer: {link: [{xAxisIndex: 'all'}]},
          xAxis,
          yAxis,
          tooltip: tooltipBox(colors, (params) => {
            const i = params[0].dataIndex;
            const cell = (value) => (value == null ? '–' : `${num(value, 1)} ${escapeHtml(unit)}`);
            let html = `<b>${escapeHtml(labels[i])}</b>`;
            html += `<br>${escapeHtml(t('Tageswert'))}: ${cell(p.daily[i] == null ? null : p.daily[i] * scale)}`;
            html += `<br>${p.year}: ${cell(cumulative[i])}`;
            if (previous) html += `<br>${p.previous_year}: ${cell(previous[i])}`;
            if (hasAvg && avg[i] != null) html += `<br>Ø (${p.avg_years.length}): ${cell(avg[i])}`;
            return html;
          }),
          series: [...sumSeries, ...daySeries],
        }, true);
        // Ein eben erst sichtbar gewordener Reiter hat beim Anlegen noch keine Breite gehabt.
        requestAnimationFrame(() => chart.resize());
        this.drawPrecipTable(colors);
      },

      // Tabelle „Niederschlag je Monat“: laufendes Jahr und Vorjahre, Ø und Abweichung, dazu die Regentage.
      // Jahresspalten wie beim Heizen: 4, mit breiter Darstellung ab 1440 px 5 (das laufende Jahr zählt mit).
      drawPrecipTable(colors) {
        const table = this.$refs.precipTable;
        const p = this.precip;
        if (!table || !p || !p.months) return;
        const scale = this.precipScale();
        const amount = (value) => (value == null ? '–' : escapeHtml(num(value * scale, 1)));
        const base = cssVar('--surface-alt');
        const first = p.avg_years.length >= 2 ? p.avg_years[0] : null;
        const last = p.avg_years[p.avg_years.length - 1];
        // Vorjahre, die es gibt (neueste zuerst); eine leere Spalte zeigen wir nie.
        const past = [...new Set(p.months.flatMap((row) => Object.keys(row.past || {})))]
          .sort().reverse().slice(0, this.precipPast === '5' ? heatChartCount() - 1 : undefined);
        const head = [
          t('Monat'), String(p.year), ...past,
          first == null ? t('Ø') : t('Ø {from}–{to}', {from: first, to: last}), t('Abweichung'), t('Regentage'),
        ];
        // Abweichung vom Ø in Prozent, gefärbt wie die Monatsmatrix (Niederschlag: nass blau, trocken ocker).
        const deviation = (value, ref) => {
          if (value == null || ref == null || ref === 0) return '<td></td>';
          const diff = (value - ref) / ref;
          const rounded = Math.round(Math.abs(diff) * 100);
          const share = Math.round(Math.min(1, Math.abs(diff) / 0.6) * 80);
          const sign = rounded === 0 ? '±' : (diff > 0 ? '+' : '−');
          const style = ` style="background:color-mix(in srgb, ${diff < 0 ? colors.prev : colors.cold} ${share}%, ${base})"`;
          return `<td class="wt-pm-dev"><span${style}>${sign}${rounded} %</span></td>`;
        };
        let html = `<thead><tr>${head.map((label, i) => `<th${i ? ' class="wt-pm-n"' : ''}>${escapeHtml(label)}</th>`).join('')}</tr></thead><tbody>`;
        let sumCur = 0;
        let sumAvg = 0;
        let sumWet = 0;
        let sumComplete = true;
        const sumPast = Object.fromEntries(past.map((year) => [year, 0]));
        const pastComplete = Object.fromEntries(past.map((year) => [year, true]));
        for (const row of p.months) {
          const known = row.current != null;
          const tag = row.running
            ? ` <span class="wt-pm-tag">${escapeHtml(t('läuft, bis {date}', {date: this.precipDateText()}))}</span>` : '';
          html += `<tr class="${row.running ? 'wt-pm-run' : (known ? '' : 'wt-pm-off')}"><td>${escapeHtml(monthName(row.month, 'long'))}${tag}</td>`
            + `<td class="wt-pm-n">${amount(row.current)}</td>`
            + past.map((year) => `<td class="wt-pm-n">${amount((row.past || {})[year])}</td>`).join('')
            + `<td class="wt-pm-n">${amount(row.avg)}</td>`
            + `${deviation(row.current, row.avg)}<td class="wt-pm-n">${row.wet_days == null ? '' : row.wet_days}</td></tr>`;
          if (!known) continue;
          sumCur += row.current;
          sumWet += row.wet_days;
          if (row.avg == null) sumComplete = false; else sumAvg += row.avg;
          for (const year of past) {
            const value = (row.past || {})[year];
            if (value == null) pastComplete[year] = false; else sumPast[year] += value;
          }
        }
        // Summe bis heute; ein Jahr oder der Ø nur, wenn für jeden Monat davor ein Wert vorliegt (sonst wäre die Summe zu niedrig).
        html += `<tr class="wt-pm-sum"><td>${escapeHtml(t('Summe bis {date}', {date: this.precipDateText()}))}</td>`
          + `<td class="wt-pm-n">${amount(sumCur)}</td>`
          + past.map((year) => `<td class="wt-pm-n">${pastComplete[year] ? amount(sumPast[year]) : '–'}</td>`).join('')
          + `<td class="wt-pm-n">${amount(sumComplete ? sumAvg : p.avg_to_date)}</td>${deviation(sumCur, sumComplete ? sumAvg : p.avg_to_date)}`
          + `<td class="wt-pm-n">${sumWet}</td></tr></tbody>`;
        table.innerHTML = html;
      },

      // Erläuterung unter der Tabelle: Vergleichszeitraum und Schwelle der Regentage.
      precipTableNote() {
        const p = this.precip;
        if (!p) return '';
        const threshold = p.mode === 'dur' ? t('{n} Min.', {n: num(p.threshold, 0)}) : `${num(p.threshold, 1)} mm`;
        return t('Farbe: Abweichung vom Ø. Stand {date}: Laufender Monat und Summe zählen bis dahin, Vorjahr und Ø gelten für denselben Zeitraum. Regentage: ab {threshold}.', {date: this.precipDateText(), threshold});
      },

      // Langzeit
      async loadLongterm() {
        this.longError = '';
        const seq = this._longtermSeq = (this._longtermSeq || 0) + 1;  // Laufnummer (Code-Review F-N2)
        try {
          const longterm = await this.fetchJson(`wetterdashboard/langzeit?${YearRange.query(this.shownYearSel())}`);
          if (seq !== this._longtermSeq) return;
          this.longterm = longterm;
          this.$nextTick(() => this.drawKenntage());
        } catch (e) {
          if (seq === this._longtermSeq) this.longError = t('Die Langzeitwerte konnten nicht geladen werden.');
        }
      },

      // Jahre der Karte „Kenntage je Jahr“: nach der Jahre-Auswahl des Reiters (aufsteigend).
      kenntageYears() {
        const years = this.longterm ? Object.keys(this.longterm.kenntage).sort() : [];
        return YearRange.filter(years, this.shownYearSel(), true);
      },

      // Jahre mit Daten für die Jahre-Auswahl (Baustein YearRange.mixin): die Jahre der Kenntage, sobald geladen.
      availableYears() {
        return this.longterm ? Object.keys(this.longterm.kenntage).map(Number) : [];
      },

      // Übernimmt die Auswahl; die Rekorde zählen nur die gewählten Jahre und kommen deshalb neu vom Server.
      setYearSel(value) {
        this.yearSel = value;
        writeStore({kenntageRange: value});
        this.drawKenntage();
        this.drawMatrix();
        this.drawTempYears();
        this.loadLongterm();
      },

      // Die Matrix nur mit den gewählten (neuesten) Jahren; die Zeilen stehen neuestes Jahr zuerst.
      limitedMatrix(m) {
        // Die Zeilen sind die Jahre, neuestes zuerst; bei einem Bereich beginnt die Auswahl nicht unbedingt oben.
        const selection = YearRange.parse(this.shownYearSel());
        if (selection.kind === 'all') return m;
        const inSelection = (index) => (selection.kind === 'last' ? index < selection.n : YearRange.filter([m.years[index]], this.shownYearSel()).length > 0);
        const kept = m.years.map((year, index) => index).filter(inSelection);
        if (kept.length >= m.years.length) return m;
        const position = new Map(kept.map((index, i) => [index, i]));
        const remap = (cell) => [cell[0], position.get(cell[1]), ...cell.slice(2)];
        return {
          ...m, years: kept.map((index) => m.years[index]),
          cells: m.cells.filter((cell) => position.has(cell[1])).map(remap),
          missing: m.missing.filter((cell) => position.has(cell[1])).map(remap),
        };
      },

      kenntageNote() {
        const all = this.longterm ? this.longterm.kenntage : {};
        const days = Object.values(all).reduce((sum, year) => sum + year.days.reduce((a, b) => a + b, 0), 0);
        if (!days) return t('Noch keine Tage mit ausreichend Werten (mindestens 18 Stunden je Tag).');
        return t('Frosttag: Tiefstwert unter 0 °C, Eistag: Höchstwert unter 0 °C, Sommertag: Höchstwert ab 25 °C, heißer Tag: ab 30 °C. Gezählt sind {days} abgeschlossene Tage mit mindestens 18 Stunden Werten; der laufende Tag zählt nicht. Sonnentage und trübe Tage richten sich nach dem Sonnenanteil des Tages wie im Tagesbild.', {days})
          + (this.longterm.snow_kenntage ? ' ' + t('Schneefalltage: Tage mit mindestens {minutes} Minuten Schnee oder Schneeregen laut Wetterzustand.', {minutes: this.longterm.snow_min_minutes}) : '');
      },

      // Kurzdatum der Schnee-Saisons („12. Nov.“) aus einem ISO-Datum.
      snowDate(iso) {
        return new Intl.DateTimeFormat(LOCALE, {day: 'numeric', month: 'short', timeZone: 'UTC'}).format(new Date(iso + 'T12:00:00Z'));
      },

      snowLongest(season) {
        return season.longest ? t('{n} Tage', {n: season.longest.value}) : '–';
      },

      // Niederschlag an den Schneefalltagen einer Saison (mm oder Regenstunden); „≥“, wenn an einem Schneefalltag der Wert fehlt.
      snowPrecip(season) {
        const info = this.longterm && this.longterm.snow_precip;
        if (!info || season.precip == null) return '–';
        const value = `${num(season.precip, 1)} ${info.unit}`;
        return season.precip_days < season.snow_days ? `≥ ${value}` : value;
      },

      // Satz unter der Saisontabelle: seit wann der Wetterzustand archiviert wird (frühere Winter fehlen) und woher er stammt.
      snowFoot() {
        const l = this.longterm;
        if (!l || !l.snow_since) return '';
        const since = new Intl.DateTimeFormat(LOCALE, {day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC'})
          .format(new Date(l.snow_since + 'T12:00:00Z'));
        let text = t('Archiviert seit {date}, frühere Winter fehlen. Angaben deiner Wetterquelle.', {date: since});
        if (l.snow_rain_sensor) text += ' ' + t('Schnee zählt nur, solange der Regensensor an ist.');
        if (l.snow_precip) text += ' ' + t('Niederschlag: Wasseräquivalent der ganzen Tage, keine Schneehöhe; Regen am selben Tag zählt mit.');
        return text;
      },

      // Solange noch kein Tag abgeschlossen ist, gibt es keine Saison; der Satz sagt, wann es losgeht.
      snowEmpty() {
        return t('Die Auswertung beginnt mit dem ersten abgeschlossenen Tag.');
      },

      // Fußnote zum laufenden Jahr (mit „*“ an der Jahreszahl markiert).
      kenntageFoot() {
        const years = this.kenntageYears();
        if (!this.longterm || !years.includes(String(this.longterm.current_year))) return '';
        const today = this.longterm.today.split('-');
        return t('* laufendes Jahr, bis {date}', {date: `${today[2]}.${today[1]}.`});
      },

      // Frost, Eis, Sommer, heiß: je ein kleines Diagramm mit eigener Achse (Eis- und heiße Tage gingen neben den Frosttagen unter).
      kenntageKinds() {
        const colors = palette();
        return [
          {key: 'frost', name: t('Frosttage'), color: colors.cold},
          {key: 'eis', name: t('Eistage'), color: cssVar('--chart-4')},
          {key: 'sommer', name: t('Sommertage'), color: cssVar('--chart-7')},
          {key: 'heiss', name: t('Heiße Tage'), color: cssVar('--chart-5')},
          {key: 'sunny', name: t('Sonnentage'), color: cssVar('--chart-7'), sun: true},
          {key: 'overcast', name: t('Trübe Tage'), color: cssVar('--ink-faint'), sun: true},
          {key: 'snow', name: t('Schneefalltage'), color: cssVar('--chart-1'), snow: true},
        ];
      },

      // Zähltabelle einer Art: Temperatur-Kenntage, die der Sonne (dort fehlen Jahre vor dem Archivbeginn der Helligkeit)
      // oder die Schneefalltage (ab Archivbeginn des Wetterzustands).
      kenntageSource(key) {
        const l = this.longterm;
        if (!l) return {};
        const sun = key === 'sunny' || key === 'overcast';
        return (key === 'snow' ? l.snow_kenntage : sun ? l.sun_kenntage : l.kenntage) || {};
      },

      // Ø je Jahr über die abgeschlossenen Jahre der Auswahl (das laufende Jahr zählt nicht).
      kenntageAverage(key) {
        if (!this.longterm) return null;
        const current = String(this.longterm.current_year);
        const source = this.kenntageSource(key);
        const past = this.kenntageYears().filter((year) => year !== current && source[year]);
        if (!past.length) return null;
        const sum = (list) => list.reduce((a, b) => a + b, 0);
        return sum(past.map((year) => sum(source[year][key]))) / past.length;
      },

      kenntageAvg(key) {
        const average = this.kenntageAverage(key);
        return average == null ? '' : t('Ø {n} je Jahr', {n: num(average, 0)});
      },

      drawKenntage() {
        const years = this.kenntageYears();
        const colors = palette();
        const current = this.longterm ? String(this.longterm.current_year) : '';
        const sum = (list) => list.reduce((a, b) => a + b, 0);
        for (const kind of this.kenntageKinds()) {
          const data = this.kenntageSource(kind.key);
          const empty = {[kind.key]: Array(12).fill(0), days: Array(12).fill(0)};
          const element = this.$refs[`kenntageChart${kind.key.charAt(0).toUpperCase()}${kind.key.slice(1)}`];
          if (!element) continue;
          if (!years.length) {
            if (charts[`kenntage-${kind.key}`]) charts[`kenntage-${kind.key}`].clear();
            continue;
          }
          const labels = years.map((year) => (year === current ? `${year}*` : year));
          const average = this.kenntageAverage(kind.key);
          const chart = chartFor(`kenntage-${kind.key}`, element);
          // Schmale Diagramme (Telefon) kürzen die Jahreszahl auf die letzten Ziffern; wird bei jedem Zeichnen und Größenwechsel neu ausgewertet.
          const narrow = () => chart.getWidth() < 300;
          chart.setOption({
            animation: false, grid: {left: 4, right: 8, top: 14, bottom: 4, containLabel: true},
            xAxis: {
              type: 'category', data: labels, ...axisStyle(colors), splitLine: {show: false},
              axisLabel: {color: colors.text, fontSize: scaledFont(10), rotate: 0, hideOverlap: true, formatter: (value) => (narrow() ? value.replace(/^\d\d/, '') : value)},
            },
            yAxis: {type: 'value', min: 0, max: (value) => Math.max(value.max, 3), minInterval: 1, ...axisStyle(colors), axisLine: {show: false}, splitNumber: 3, axisLabel: {color: colors.text, fontSize: scaledFont(10)}},
            // Je Balken: Summe des Jahres, darunter die Verteilung auf die Monate.
            tooltip: {...tooltipBox(colors, (param) => {
              const year = years[param.dataIndex];
              const counts = data[year] || empty;
              const months = counts[kind.key].map((count, i) => (count ? `${monthName(i + 1, 'short')} ${count}` : '')).filter(Boolean);
              const lines = [];
              for (let i = 0; i < months.length; i += 4) lines.push(escapeHtml(months.slice(i, i + 4).join(' · ')));
              return `<b>${escapeHtml(kind.name)} ${escapeHtml(year)}</b><br>${escapeHtml(t('{n} Tage', {n: sum(counts[kind.key])}))}`
                + (lines.length ? `<br>${lines.join('<br>')}` : '')
                + `<br>${escapeHtml(t('{days} Tage ausgewertet', {days: sum(counts.days)}))}`;
            }), trigger: 'item'},
            series: [{
              name: kind.name, type: 'bar', barMaxWidth: 28,
              itemStyle: {color: kind.color, borderRadius: [3, 3, 0, 0]},
              data: years.map((year) => ({value: sum((data[year] || empty)[kind.key]), itemStyle: year === current ? {opacity: 0.55} : {}})),
              markLine: average == null ? undefined : {
                silent: true, symbol: 'none', label: {show: false},
                lineStyle: {color: colors.text, type: 'dashed', width: 1}, data: [{yAxis: Math.round(average * 10) / 10}],
              },
            }],
          }, true);
          // Ein eben erst sichtbar gewordener Reiter hat beim Anlegen noch keine Breite gehabt.
          requestAnimationFrame(() => chart.resize());
        }
      },

      // Monatswerte je Jahr (Tabelle, Farbe = Abweichung vom Mittel dieses Monats über die abgeschlossenen Jahre).
      // Temperatur ist ein Mittel (Abweichung in K), Niederschlag und Sonne sind Summen (Abweichung in Prozent).
      async loadTempYears() {
        const metric = this.tempYearsMetric;
        this.tempYearsError = '';
        try {
          const data = await this.fetchJson(
            `wetterdashboard/monatsvergleich?metric=${metric}&mode=${this.precipModes[0] || 'mm'}`,
          );
          if (metric !== this.tempYearsMetric) return;
          this.tempYears = data;
          this.$nextTick(() => this.drawTempYears());
        } catch (e) {
          if (metric !== this.tempYearsMetric) return;
          // Fehlt die Temperatur, entfällt die Kachel wie bisher; bei den anderen Kennzahlen bleibt die Auswahl bedienbar.
          if (metric === 'temperature') this.tempYears = null;
          else this.tempYearsError = t('Die Monatswerte konnten nicht geladen werden.');
        }
      },

      setTempYearsMetric(metric) {
        if (metric === this.tempYearsMetric) return;
        this.tempYearsMetric = metric;
        this.loadTempYears();
      },

      tempYearsNote() {
        const m = this.tempYears;
        if (!m || m.metric === 'temperature') {
          return t('Oben die Mitteltemperatur, darunter die Abweichung vom Mittel dieses Monats über alle abgeschlossenen Jahre im Archiv (in Kelvin). Die letzte Zeile ist das Mittel.');
        }
        if (m.metric === 'sun') {
          return t('Oben die Sonnenstunden des Monats (Stunden über der Sonnen-Schwelle), darunter die Abweichung vom Mittel dieses Monats über alle abgeschlossenen Jahre im Archiv (in Prozent). Leer sind Monate mit zu wenig Werten; der laufende Monat (*) zeigt nur den bisherigen Stand, ohne Vergleich. Die letzte Spalte ist die Summe kompletter Jahre, die letzte Zeile das Mittel.');
        }
        return m.unit === 'min'
          ? t('Oben die Regenstunden des Monats, darunter die Abweichung vom Mittel dieses Monats über alle abgeschlossenen Jahre im Archiv (in Prozent). Der laufende Monat (*) zeigt nur den bisherigen Stand, ohne Vergleich. Die letzte Spalte ist die Summe kompletter Jahre, die letzte Zeile das Mittel.')
          : t('Oben die Niederschlagssumme des Monats, darunter die Abweichung vom Mittel dieses Monats über alle abgeschlossenen Jahre im Archiv (in Prozent). Leer sind Monate mit zu wenig Werten; der laufende Monat (*) zeigt nur den bisherigen Stand, ohne Vergleich. Die letzte Spalte ist die Summe kompletter Jahre, die letzte Zeile das Mittel.');
      },

      tempYearsLegend() {
        const metric = this.tempYearsMetric;
        if (metric === 'precip') return {low: t('trockener'), high: t('nasser als im Mittel der Jahre im Archiv')};
        if (metric === 'sun') return {low: t('weniger Sonne'), high: t('mehr Sonne als im Mittel der Jahre im Archiv')};
        return {low: t('kälter'), high: t('wärmer als im Mittel der Jahre im Archiv')};
      },

      drawTempYears() {
        const data = this.tempYears;
        const table = this.$refs.tempYearsTable;
        if (!data || !table) return;
        const colors = palette();
        const current = String(data.current_year);
        const isSum = data.metric !== 'temperature';
        // Regensensor ein/aus liefert Minuten; als Monatswert sind Stunden lesbarer.
        const factor = isSum && data.unit === 'min' ? 1 / 60 : 1;
        const unit = factor !== 1 ? 'h' : (data.unit || '°C');
        const decimals = !isSum || factor !== 1 ? 1 : 0;
        const scaled = (value) => (value == null ? null : value * factor);
        const rows = {};
        for (const [year, values] of Object.entries(data.years)) rows[year] = values.map(scaled);
        const avg = data.avg.map(scaled);
        const years = YearRange.filter(Object.keys(rows).sort(), this.shownYearSel(), true);
        const mean = (values) => values.reduce((a, b) => a + b, 0) / values.length;
        const present = (list) => list.filter((value) => value != null);
        // Temperatur: Jahres-Ø nur aus vorhandenen Monaten und erst ab sechs davon. Summen: nur kompletter, abgeschlossener
        // Jahre (sonst wäre die Summe zu niedrig). Als Vergleich zählen jeweils nur komplette, abgeschlossene Jahre.
        const yearValue = (year) => {
          const values = present(rows[year]);
          if (isSum) return year < current && values.length === 12 ? values.reduce((a, b) => a + b, 0) : null;
          return values.length >= 6 ? mean(values) : null;
        };
        const reference = (() => {
          const full = Object.keys(rows).filter((y) => y < current && present(rows[y]).length === 12);
          return full.length >= 2 ? mean(full.map(yearValue)) : null;
        })();
        const factorLimit = data.metric === 'sun' ? 0.4 : 0.6;
        const round = Math.pow(10, decimals);
        const zero = (value) => Math.round(Math.abs(value) * round) === 0;
        const sign = (value) => (zero(value) ? '±' : (value > 0 ? '+' : '−')) + num(Math.abs(value), decimals);
        // Abweichung: Kelvin bei der Temperatur, sonst Prozent des Mittels.
        const signRel = (value) => (Math.round(Math.abs(value) * 100) === 0 ? '±' : (value > 0 ? '+' : '−')) + num(Math.abs(value) * 100, 0) + ' %';
        // Mittelwerte ohne „-0,0“: ein Wert, der auf null rundet, heißt 0,0.
        const plain = (value) => num(zero(value) ? 0 : value, decimals);
        const low = data.metric === 'sun' ? colors.overcast : (data.metric === 'precip' ? colors.prev : colors.cold);
        const high = data.metric === 'sun' ? colors.sun : (data.metric === 'precip' ? colors.cold : colors.prev);
        const base = cssVar('--surface-alt');
        const deltaOf = (value, ref) => (isSum ? (value - ref) / ref : value - ref);
        const cell = (value, ref, title, strong) => {
          if (value == null) return `<td class="wt-tm-na">–</td>`;
          const tip = title ? ` data-tooltip-fixed="${escapeHtml(title)}"` : '';
          // Ohne Vergleichswert (weniger als zwei abgeschlossene Jahre für diesen Monat, Mittel null) bleibt die Zelle ungefärbt und einzeilig.
          if (ref == null || (isSum && ref === 0)) return `<td class="wt-tm-plain${strong ? ' wt-tm-year' : ''}"${tip}>${escapeHtml(plain(value))}</td>`;
          const diff = deltaOf(value, ref);
          const share = Math.round(Math.min(1, Math.abs(diff) / (isSum ? factorLimit : 3.2)) * 80);
          const style = ` style="background:color-mix(in srgb, ${diff < 0 ? low : high} ${share}%, ${base})"`;
          return `<td${style}${tip}${strong ? ' class="wt-tm-year"' : ''}><span class="wt-tm-v">${escapeHtml(plain(value))}</span><span class="wt-tm-d">${escapeHtml(isSum ? signRel(diff) : sign(diff))}</span></td>`;
        };
        let html = `<thead><tr><th></th>${Array.from({length: 12}, (_x, i) => `<th>${escapeHtml(monthName(i + 1, 'short'))}</th>`).join('')}`
          + `<th class="wt-tm-year">${escapeHtml(isSum ? t('Jahr Σ') : t('Jahr Ø'))}</th></tr></thead><tbody>`;
        for (const year of years.slice().reverse()) {
          const running = year === current;
          html += `<tr><th>${escapeHtml(year)}${running ? '*' : ''}</th>`;
          rows[year].forEach((value, i) => {
            const month = monthName(i + 1, 'short');
            // Der laufende Monat einer Summe ist ein Teilwert und wird nicht gegen volle Monate verglichen.
            const partial = isSum && running && i + 1 === data.current_month;
            const ref = !partial && data.counts[i] >= 2 ? avg[i] : null;
            const title = value == null ? '' : (partial
              ? t('{month} {year}: {value} {unit} bisher', {month, year, value: num(value, decimals), unit})
              : (ref == null || (isSum && ref === 0)
                ? t('{month} {year}: {value} {unit}', {month, year, value: num(value, decimals), unit})
                : (isSum
                  ? t('{month} {year}: {value} {unit} ({delta} zum Mittel)', {month, year, value: num(value, decimals), unit, delta: signRel(deltaOf(value, ref))})
                  : t('{month} {year}: {value} {unit} ({delta} K zum Mittel)', {month, year, value: num(value, decimals), unit, delta: sign(value - ref)}))));
            html += cell(value, ref, title, false);
          });
          const yv = yearValue(year);
          const complete = !running && present(rows[year]).length === 12;
          const yearTitle = yv == null ? '' : (isSum
            ? t('Jahressumme {year}: {value} {unit}', {year, value: num(yv, decimals), unit})
            : t('Jahresmittel {year}: {value} {unit}', {year, value: num(yv, decimals), unit}));
          html += cell(yv, complete ? reference : null, yearTitle, true);
          html += '</tr>';
        }
        html += `<tr class="wt-tm-avg"><th>Ø</th>${avg.map((value, i) => `<td>${value == null || data.counts[i] < 2 ? '–' : escapeHtml(plain(value))}</td>`).join('')}`
          + `<td class="wt-tm-year">${reference == null ? '–' : escapeHtml(plain(reference))}</td></tr></tbody>`;
        table.innerHTML = html;
        const scale = this.$refs.tempYearsScale;
        if (scale) scale.style.background = `linear-gradient(90deg, ${low}, ${base}, ${high})`;
      },

      // Jahr×Tag-Matrix
      async loadMatrix() {
        this.matrixError = '';
        const seq = ++this._matrixSeq;
        try {
          const data = await this.fetchJson(
            `wetterdashboard/matrix?metric=${this.matrixMetric}&mode=${this.precipModes[0] || 'mm'}`,
          );
          if (seq !== this._matrixSeq) return;  // eine neuere Anfrage hat überholt
          this.matrix = data;
          this.$nextTick(() => this.drawMatrix());
        } catch (e) {
          if (seq === this._matrixSeq) this.matrixError = t('Die Jahresübersicht konnte nicht geladen werden.');
        }
      },

      setMatrixMetric(metric) {
        this.matrixMetric = metric;
        this.matrix = null;
        this.loadMatrix();
      },

      // Eine Zeile je Jahr: 20 Pixel plus Platz für Achse und Farbskala.
      matrixHeight() {
        const years = this.matrix ? this.limitedMatrix(this.matrix).years.length : 3;
        return `height: ${Math.max(160, years * 20 + 90)}px`;
      },

      matrixNote() {
        const m = this.matrix;
        if (!m) return '';
        if (!m.years.length) return t('Noch keine Tageswerte.');
        if (m.metric === 'sun') return t('Neuestes Jahr oben, eine Spalte je Kalendertag, gefärbt nach der Tagesklasse (sonnig, wechselhaft, trüb) wie im Tagesbild. Graue Felder sind Tage ohne Klasse (zu wenig helle Stunden oder keine Werte), leer ist es vor dem Archivbeginn und ab heute. Ein Klick öffnet den Tag in der Entität.');
        return t('Neuestes Jahr oben, eine Spalte je Kalendertag. Graue Felder sind Tage ohne ausreichende Werte (mindestens 18 Stunden), leer ist es vor dem Archivbeginn und ab heute. Ein Klick öffnet den Tag in der Entität.');
      },

      drawMatrix() {
        const m = this.matrix ? this.limitedMatrix(this.matrix) : null;
        const element = this.$refs.matrixChart;
        if (!m || !element) return;
        if (!m.years.length || m.min == null) {
          if (charts.matrix) charts.matrix.clear();
          return;
        }
        const colors = palette();
        const chart = chartFor('matrix', element);
        chart.setOption(weatherMatrix(m, {colors, narrow: element.clientWidth < 520, font: scaledFont}), true);
        chart.off('click');
        chart.on('click', (param) => {
          if (param.seriesIndex !== 1) return;
          const [slot, row] = param.data;
          window.location.href = this.matrixLink(m, m.years[row], slot);
        });
        requestAnimationFrame(() => chart.resize());
      },

      // Kalendertag einer Spalte als UTC-Datum (Spalte 59 ist der 29.02. eines Schaltjahres).
      matrixDate(year, slot) {
        const leapDay = new Date(Date.UTC(2024, 0, 1 + slot));
        return new Date(Date.UTC(year, leapDay.getUTCMonth(), leapDay.getUTCDate()));
      },

      matrixLink(m, year, slot) {
        const day = this.matrixDate(year, slot);
        const [ty, tm, td] = m.today.split('-').map(Number);
        const offset = Math.round((day.getTime() - Date.UTC(ty, tm - 1, td)) / 86400000);
        return `entities/${encodeURIComponent(m.entity_id)}?range=day&offset=${offset}`;
      },

      // ---- Heizen (Phase 3) ------------------------------------------------------------------

      async loadHeat() {
        this.heatError = '';
        try {
          const data = await this.fetchJson('wetterdashboard/heizen');
          const saved = readStore().heat || {};
          data.manual = data.manual || [];
          this.heatRaw = data;
          this.heatRoom = String(saved.room || data.room).replace('.', ',');
          this.heatLimit = String(saved.limit || data.limit).replace('.', ',');
          this.heatBySun = !!saved.bySun;
          this.heatMetric = saved.metric === 'flow' && (data.flow_days || []).length ? 'flow' : 'energy';
          const keys = this.heatSources().map((source) => source.key);
          this.applyHeatSource(keys.includes(saved.source) ? saved.source : (keys[0] || ''), saved.on);
          this.$nextTick(() => this.drawHeat());
        } catch (e) {
          this.heatError = t('Die Heizwerte konnten nicht geladen werden.');
        }
      },

      // Laufende Zähler (zusammen) und jeder von Hand abgelesene Zähler sind eigene Quellen: Tageswerte und Monatssummen
      // ließen sich nicht addieren. Die gewählte Quelle steht in this.heat in derselben Form wie die laufenden Zähler.
      heatSources() {
        const data = this.heatRaw;
        if (!data) return [];
        const list = data.counters.length ? [{key: '', label: data.counters.length > 1 ? t('Laufende Zähler') : data.counters[0].name}] : [];
        return list.concat(data.manual.map((m) => ({key: m.entity_id, label: `${m.name} · ${t('abgelesen')}`})));
      },

      applyHeatSource(key, savedOn) {
        const data = this.heatRaw;
        const manual = data.manual.find((m) => m.entity_id === key);
        this.heatSource = manual ? key : '';
        this.heat = manual
          ? {...data, counters: [{entity_id: manual.entity_id, name: manual.name}], days: manual.records, sun: {}, isManual: true}
          : {...data, isManual: false};
        const count = this.heat.counters.length;
        this.heatOn = this.heat.counters.map((_c, i) => (!manual && Array.isArray(savedOn) && savedOn.length === count ? !!savedOn[i] : true));
        if (manual) this.heatBySun = false;
        const periods = this.heatPeriods();
        this.heatSeason = periods.map(String).includes(this.heatSeason) ? this.heatSeason : String(periods[0] || '');
      },

      setHeatSource(key) {
        if (key === this.heatSource) return;
        this.applyHeatSource(key);
        this.drawHeat();
      },

      heatOpts() {
        const read = (text, fallback) => {
          const value = NumberFormat.parse(String(text));
          return Number.isFinite(value) ? value : fallback;
        };
        return {room: read(this.heatRoom, 20), limit: read(this.heatLimit, 15), on: this.heatOn};
      },

      // Zähler in einer Einheit, die der Reiter nicht rechnet, bleiben draußen; der Hinweis nennt sie.
      heatSkippedText() {
        const list = this.heat ? this.heat.skipped.map((c) => `${c.name} (${c.unit})`).join(', ') : '';
        return t('Nicht berücksichtigt (Einheit nicht verwendbar): {list}. Der Reiter rechnet mit Wh, kWh und MWh, oder nur mit m³-Zählern, wenn kein kWh-Zähler dabei ist.', {list});
      },

      // Einheit der Zähler im Reiter: kWh, bei reinen Gaszählern m³. Die Texte stehen mit „kWh“ im
      // Katalog; heatU setzt die Einheit nach der Übersetzung ein, damit nicht jeder Text doppelt vorliegen muss.
      heatUnit() {
        return (this.heat && this.heat.unit) || 'kWh';
      },

      heatU(text) {
        return this.heatUnit() === 'kWh' ? text : text.replaceAll('kWh', this.heatUnit());
      },

      heatColor(index) {
        const colors = palette();
        return [colors.cur, colors.prev, colors.cold, cssVar('--chart-4'), cssVar('--chart-5'), cssVar('--chart-6')][index % 6];
      },

      heatLabel: (period) => WetterHeating.label(Number(period)),

      heatPeriods() {
        return this.heat ? WetterHeating.periods(this.heat.days) : [];
      },

      heatTag() {
        const o = this.heatOpts();
        return `G${num(o.room, 0)}/${num(o.limit, 0)}`;
      },

      toggleHeatCounter(index) {
        this.heatOn = this.heatOn.map((value, i) => (i === index ? !value : value));
        this.heatMetric = 'energy';
        this.drawHeat();
      },

      // Vorlauftemperatur (Heizkurve): ein Chip neben den Zählern schaltet das Streudiagramm von kWh je Tag auf den
      // Tages-Ø des Vorlaufs um. Die Außentemperatur bleibt waagerecht.
      heatHasFlow() {
        return !!(this.heat && this.heat.flow_days && this.heat.flow_days.length);
      },

      heatIsFlow() {
        return this.heatMetric === 'flow' && this.heatHasFlow();
      },

      leaveHeatFlow() {
        this.heatMetric = 'energy';
        this.drawHeat();
      },

      setHeatFlow() {
        this.heatMetric = 'flow';
        this.drawHeat();
      },

      // Tage und Optionen des Streudiagramms. Die Vorlauftage haben dieselbe Form wie die Verbrauchstage
      // ([Datum, Außen-Ø, [Wert]]), damit Periodenzuordnung, Glättung und Ausgleichsgerade dieselben bleiben.
      heatChartDays() {
        return this.heatIsFlow() ? this.heat.flow_days.map((day) => [day[0], day[1], [day[2]]]) : this.heat.days;
      },

      heatChartOpts() {
        const o = this.heatOpts();
        return this.heatIsFlow() ? {...o, on: [true]} : o;
      },

      heatChartUnit() {
        return this.heatIsFlow() ? '°C' : this.heatUnit();
      },

      // Wärmste und kälteste Periode für die Tabelle: running = die laufende Heizperiode.
      heatPeriodInfo() {
        const periods = this.heatPeriods();
        const current = WetterHeating.currentPeriod(this.heat.today);
        const month = Number(this.heat.today.slice(5, 7));
        const running = WetterHeating.MONTHS.includes(month);
        const complete = periods.filter((p) => !running || p !== current);
        return {periods, current, running, complete};
      },

      // Kacheln über dem Streudiagramm: Verbrauch, kWh je Gradtag, Gradtagzahl und Heiztage der gewählten Heizperiode.
      // Eine laufende Periode zählt bis gestern und wird mit demselben Ausschnitt der Vorperiode verglichen, sonst wäre
      // jede laufende Periode gegen eine ganze automatisch „viel weniger“.
      heatKpis() {
        if (!this.heat || !this.heatSeason) return [];
        const o = this.heatOpts();
        const period = Number(this.heatSeason);
        const {now, before} = WetterHeating.summary(this.heat.days, o, period, this.heat.today);
        if (!now.n) return [];
        const other = WetterHeating.label(period - 1);
        const change = (a, b) => {
          if (a == null || b == null || !(b > 0)) return '';
          const percent = (a / b - 1) * 100;
          const sign = Math.round(Math.abs(percent)) === 0 ? '±' : (percent > 0 ? '+' : '−');
          return t('{delta} % zu {other}', {delta: sign + num(Math.abs(percent), 0), other});
        };
        const active = this.heat.counters.map((c, i) => ({c, i})).filter(({i}) => this.heatOn[i]);
        const parts = active.length > 1 ? active.map(({c, i}) => `${c.name} ${num(now.perCounter[i] || 0, 0)}`).join(' · ') : '';
        const last = this.heat.isManual
          ? {
            icon: 'calendar', accent: 'var(--chart-8)', label: t('Ablesungen'),
            value: escapeHtml(String(now.n)), sub: t('{n} Tage abgedeckt', {n: num(this.heatRecordDays(period), 0)}),
          }
          : {
            icon: 'calendar', accent: 'var(--chart-8)', label: t('Heiztage'),
            value: escapeHtml(String(now.heatDays)), sub: t('unter {limit} °C Heizgrenze', {limit: num(o.limit, 0)}),
          };
        return [
          {
            icon: 'flame', accent: 'var(--chart-2)', label: active.length > 1 ? t('Verbrauch gesamt') : t('Verbrauch'),
            value: escapeHtml(num(now.kwh, 0)) + `<small>${escapeHtml(this.heatUnit())}</small>`, sub: parts || change(now.kwh, before && before.kwh),
          },
          {
            icon: 'gauge', accent: 'var(--chart-3)', label: this.heatU(t('kWh je Gradtag')),
            value: escapeHtml(now.q == null ? '–' : num(now.q, 2)), sub: change(now.q, before && before.q),
          },
          {
            icon: 'temp', accent: 'var(--chart-1)', label: t('Gradtagzahl'),
            value: escapeHtml(num(now.gt, 0)) + '<small>Kd</small>', sub: change(now.gt, before && before.gt),
          },
          last,
        ];
      },

      // Tage mit Temperatur, die die Ablesezeiträume einer Heizperiode abdecken (Kachel „Ablesungen“). Die laufende Periode
      // zählt wie die anderen Kacheln bis gestern.
      heatRecordDays(period) {
        let [from, to] = WetterHeating.periodRange(period);
        if (WetterHeating.MONTHS.includes(Number(this.heat.today.slice(5, 7))) && period === WetterHeating.currentPeriod(this.heat.today)) {
          ({from, to} = WetterHeating.cutRange(period, this.heat.today));
        }
        return this.heat.days.filter((day) => day[0] >= from && day[0] <= to).reduce((sum, day) => sum + WetterHeating.rowDays(day), 0);
      },

      // Ablesezeiträume einer Zelle der Monatstabelle als Tooltip („1.11.–30.11.2025 · 30 Tage“).
      heatRecordTitle(from, to) {
        if (!this.heat.isManual) return '';
        const fmt = (iso, year) => new Intl.DateTimeFormat(LOCALE, {day: 'numeric', month: 'numeric', ...(year ? {year: 'numeric'} : {}), timeZone: 'UTC'})
          .format(new Date(iso + 'T12:00:00Z'));
        return this.heat.days
          .filter((day) => day[0] >= from && day[0] <= to)
          .map((day) => `${fmt(day[4][0], false)}–${fmt(day[4][1], true)} · ${t('{n} Tage', {n: day[4][2]})}`
            + (day[4][2] > WetterHeating.LONG_GAP_DAYS ? ` · ${t('lange Lücke')}` : ''))
          .join('\n');
      },

      // Hinweis unter der Monatstabelle: Ablesezeiträume über zwei Monate (höchstens drei genannt, die neuesten zuerst).
      heatLongGapText() {
        if (!this.heat || !this.heat.isManual) return '';
        const gaps = WetterHeating.longGaps(this.heat.days).reverse();
        if (!gaps.length) return '';
        const fmt = (iso) => new Intl.DateTimeFormat(LOCALE, {day: 'numeric', month: 'numeric', year: 'numeric', timeZone: 'UTC'})
          .format(new Date(iso + 'T12:00:00Z'));
        const list = gaps.slice(0, 3).map((day) => `${fmt(day[4][0])}–${fmt(day[4][1])} (${t('{n} Tage', {n: day[4][2]})})`).join(', ')
          + (gaps.length > 3 ? ` ${t('und {n} weitere', {n: gaps.length - 3})}` : '');
        return t('Lange Lücke zwischen zwei Ablesungen: {list}. Der Verbrauch gilt dort für den ganzen Zeitraum und zählt zu einem einzigen Monat, die Monatswerte sind entsprechend grob.', {list});
      },

      // Eine Zeile je Heizperiode unter dem Streudiagramm: Anstieg in kWh je Kelvin, Tage, R² im Tooltip.
      // Liest heatWide, damit Alpine die Kacheln neu zeichnet, wenn das Fenster die 1440-px-Grenze überschreitet.
      heatChartSeasons() {
        return this.heatShownCount(this.heatWide === undefined ? 4 : heatChartCount());
      },

      // Wie viele Heizperioden gezeigt werden: nach Fensterbreite („Automatisch“, übergeben als auto) oder nach der Auswahl.
      heatShownCount(auto) {
        if (this.heatShown === 'auto') return auto;
        return this.heatShown === 'all' ? Infinity : Number(this.heatShown);
      },

      // Auswahl „Heizperioden“: Automatisch, 3, 5 und 10, soweit es mehr Perioden gibt, dazu „Alle (n)“; bis drei Perioden entfällt sie.
      heatShownOptions() {
        const count = this.heatPeriods().length;
        if (count <= 3) return [];
        return [
          {value: 'auto', label: t('Automatisch')},
          ...[3, 5, 10].filter((n) => count > n).map((n) => ({value: String(n), label: String(n)})),
          {value: 'all', label: t('Alle ({n})', {n: count})},
        ];
      },

      // Ein gemerkter Wert, der nichts mehr kürzt, zeigt „Alle“.
      shownHeatShown() {
        const count = this.heatPeriods().length;
        return this.heatShown !== 'auto' && this.heatShown !== 'all' && Number(this.heatShown) >= count ? 'all' : this.heatShown;
      },

      setHeatShown(value) {
        this.heatShown = value;
        writeStore({heatShown: value});
        this.drawHeat();
      },

      heatSlopes() {
        if (!this.heat) return [];
        const o = this.heatChartOpts();
        const days = this.heatChartDays();
        const flow = this.heatIsFlow();
        const info = this.heatPeriodInfo();
        const rows = [];
        this.heatPeriods().slice(0, this.heatChartSeasons()).forEach((period, index) => {
          const line = WetterHeating.fit(days, o, period, this.heatFitFrom(o));
          if (!line) return;
          const running = info.running && period === info.current;
          rows.push({
            period, label: WetterHeating.label(period), color: this.heatColor(index), value: flow ? `${num(line.slope, 2)} K/K` : `${num(-line.slope, 2)} ${this.heatUnit()}/K`,
            sub: (() => {
              const count = this.heat.isManual && !flow ? t('{n} Ablesungen', {n: line.n}) : t('{n} Tage', {n: line.n});
              return running ? `${count} · ${t('bisher')}` : count;
            })(),
            title: `R² ${num(line.r2, 2)}`,
          });
        });
        return rows;
      },

      // Die Kennzahl kWh je Kelvin gilt nur im Bereich, in dem der Verbrauch ungefähr linear fällt (ab 0 °C bis zur
      // Heizgrenze). Liegt die Heizgrenze selbst bei 5 °C oder darunter, bleibt es bei allen Tagen darunter.
      heatFitFrom(o) {
        // Ablesezeiträume mitteln über Wochen: Ein Monat mit Ø unter 0 °C ist kein Frosttag, die Gerade nimmt alle.
        if (this.heat && this.heat.isManual && !this.heatIsFlow()) return -Infinity;
        return o.limit > 5 ? 0 : -Infinity;
      },

      heatReadout() {
        if (!this.heatSlopes().length) return '';
        const o = this.heatOpts();
        if (this.heatIsFlow()) {
          return t('Ein Punkt je Tag (Tages-Ø des Vorlaufs). Der Tages-Ø ist verwässert, wenn die Heizung zeitweise steht oder Warmwasser bereitet; die Kurve wird dann flacher und verrauscht. K/K gilt für 0 bis {limit} °C.', {limit: num(o.limit, 0)});
        }
        if (this.heat.isManual) {
          return this.heatU(t('Ein Punkt je Ablesezeitraum (kWh pro Tag im Zeitraum, Größe nach Zahl der Tage). Die Linien sind Ausgleichsgeraden; kWh je Kelvin gilt für Zeiträume mit Ø unter der Heizgrenze.'));
        }
        return this.heatFitFrom(o) === 0
          ? this.heatU(t('Ein Punkt je Tag (kWh pro Tag). Die Linien zeigen den geglätteten Verlauf; kWh je Kelvin gilt für 0 bis {limit} °C, darunter verläuft der Verbrauch oft flacher.', {limit: num(o.limit, 0)}))
          : this.heatU(t('Ein Punkt je Tag (kWh pro Tag). Die Linien zeigen den geglätteten Verlauf; kWh je Kelvin gilt für Tage unter der Heizgrenze.'));
      },

      drawHeat() {
        if (!this.heat) return;
        writeStore({heat: {on: this.heatOn, room: this.heatRoom, limit: this.heatLimit, bySun: this.heatBySun, metric: this.heatMetric, source: this.heatSource}});
        this.drawHeatScatter();
        this.drawHeatSun();
        this.drawHeatTable();
        this.drawHeatShare();
      },

      heatHasSun() {
        return !!(this.heat && !this.heat.isManual && this.heat.sun && Object.keys(this.heat.sun).length);
      },

      heatSunNames() {
        return {sunny: t('sonnig'), mixed: t('wechselhaft'), overcast: t('trüb')};
      },

      // Punkte nach Tagesklasse statt nach Heizperiode: Farbe und Form je Klasse, damit es auch ohne Farbe lesbar bleibt.
      heatSunSeries(o, colors) {
        const names = this.heatSunNames();
        const style = {
          sunny: {color: colors.sun, symbol: 'circle'},
          mixed: {color: cssVar('--chart-4'), symbol: 'diamond'},
          overcast: {color: colors.cold, symbol: 'rect'},
        };
        const groups = {sunny: [], mixed: [], overcast: [], none: []};
        for (const day of this.heat.days) {
          const kind = this.heat.sun[day[0]] || 'none';
          groups[kind].push([day[1], Math.round(WetterHeating.dayKwh(day, o.on) * 100) / 100, day[0]]);
        }
        const series = WetterHeating.SUN_CLASSES.map((kind) => ({
          name: names[kind], type: 'scatter', data: groups[kind], symbolSize: 8, symbol: style[kind].symbol,
          itemStyle: {color: style[kind].color, opacity: 0.9},
        }));
        series.push({
          name: t('ohne Klasse'), type: 'scatter', data: groups.none, symbolSize: 4, itemStyle: {color: colors.faint, opacity: 0.4},
        });
        return {series, legend: [...WetterHeating.SUN_CLASSES.map((kind) => names[kind]), t('ohne Klasse')]};
      },

      // Urteil über sonnige gegen trübe Tage: kurze Marke (Chip) plus ein Satz mit den Tagezahlen.
      heatSunVerdict() {
        if (!this.heatHasSun()) return {chip: '', text: '', status: ''};
        const stats = WetterHeating.classStats(this.heat.days, this.heatOpts(), this.heat.sun);
        const base = stats.overcast;
        const sunny = stats.sunny;
        const min = WetterHeating.MIN_CLASS_DAYS;
        const result = WetterHeating.compare(sunny, base);
        const days = {a: sunny.n, b: base.n};
        if (result.status === 'few') {
          return {status: 'few', chip: t('Zu wenig Tage'),
            text: t('Zu wenig Tage für einen Vergleich (mindestens {min} sonnige und trübe Heiztage, jetzt {a} und {b}).', {...days, min})};
        }
        if (result.status === 'unclear') {
          return {status: 'unclear', chip: t('Kein klarer Unterschied'),
            text: t('Sonnige und trübe Tage brauchen je Gradtag etwa gleich viel ({a} gegen {b} Tage).', days)};
        }
        const values = {...days, percent: num(Math.abs(result.percent), 0)};
        return {
          status: 'clear',
          chip: `${result.percent < 0 ? '−' : '+'}${num(Math.abs(result.percent), 0)} % ${t('gegen trüb')}`,
          text: result.percent < 0
            ? t('An sonnigen Tagen braucht das Haus {percent} % weniger je Gradtag als an trüben ({a} gegen {b} Tage).', values)
            : t('An sonnigen Tagen braucht das Haus {percent} % mehr je Gradtag als an trüben ({a} gegen {b} Tage).', values),
        };
      },

      // Anteilsleiste über alle Heiztage, darunter eine Kachel je Klasse mit kWh/Gt als Hauptzahl.
      drawHeatSun() {
        const box = this.$refs.heatSunTiles;
        if (!box || !this.heatHasSun()) return;
        const stats = WetterHeating.classStats(this.heat.days, this.heatOpts(), this.heat.sun);
        const names = this.heatSunNames();
        const kinds = WetterHeating.SUN_CLASSES;
        const total = kinds.reduce((sum, kind) => sum + stats[kind].n, 0);
        const percent = (n) => (total ? Math.round(n / total * 100) : 0);
        let html = '';
        if (total) {
          html += `<div class="wt-ts-share" aria-hidden="true">${kinds.map((kind) => (stats[kind].n
            ? `<i data-kind="${kind}" style="flex:${stats[kind].n}"></i>` : '')).join('')}</div>`
            + `<div class="wt-ts-sharelab"><span>${escapeHtml(t('Verteilung der {n} Heiztage', {n: num(total, 0)}))}</span>`
            + `<span>${escapeHtml(kinds.map((kind) => `${percent(stats[kind].n)} %`).join(' · '))}</span></div>`;
        }
        html += '<div class="wt-ts-tiles">';
        for (const kind of kinds) {
          const g = stats[kind];
          const sub = g.n
            ? this.heatU(t('{n} Tage · Ø {temp} °C · {kwh} kWh/Tag', {n: g.n, temp: g.temp == null ? '–' : num(g.temp, 1), kwh: g.kwh == null ? '–' : num(g.kwh, 1)}))
            : t('Keine Tage');
          html += `<div class="wt-ts${g.n && g.n < 30 ? ' is-thin' : ''}" data-kind="${kind}">`
            + `<span class="wt-ts-k"><i></i>${escapeHtml(names[kind])}</span>`
            + `<span class="wt-ts-v">${g.q == null ? '–' : escapeHtml(num(g.q, 2))}<small>${escapeHtml(this.heatUnit())}/Gt</small></span>`
            + `<span class="wt-ts-s">${escapeHtml(sub)}</span>`
            + (g.n && g.n < 30 ? `<span class="wt-ts-warn">${escapeHtml(t('wenig Tage, kaum aussagekräftig'))}</span>` : '')
            + '</div>';
        }
        box.innerHTML = html + '</div>';
      },

      drawHeatScatter() {
        const element = this.$refs.heatChart;
        if (!element) return;
        const o = this.heatChartOpts();
        const days = this.heatChartDays();
        const flow = this.heatIsFlow();
        const colors = palette();
        const periods = this.heatPeriods().slice(0, this.heatChartSeasons());
        const sunMode = this.heatBySun && this.heatHasSun() && !flow;
        const series = [];
        let legend = [];
        if (sunMode) {
          const built = this.heatSunSeries(o, colors);
          series.push(...built.series);
          legend = built.legend;
          series[0].markLine = {
            silent: true, symbol: 'none', lineStyle: {color: colors.faint, type: 'dashed'},
            label: {formatter: () => `${t('Heizgrenze')} ${num(o.limit, 0)} °C`, color: colors.text, fontSize: scaledFont(11)},
            data: [{xAxis: o.limit}],
          };
        }
        (sunMode ? [] : periods).forEach((period, index) => {
          const color = this.heatColor(index);
          const name = WetterHeating.label(period);
          // Das Legendenzeichen in voller Deckkraft: die Punkte älterer Perioden sind blass, ihre Farbe soll lesbar bleiben.
          legend.push(legendEntry(name, color));
          const records = this.heat.isManual && !flow;
          const points = days
            .filter((day) => WetterHeating.periodOf(day[0]) === period)
            .map((day) => [day[1], Math.round(WetterHeating.perDay(day, o.on) * 100) / 100, day[0], records ? day[4] : null, records ? WetterHeating.dayKwh(day, o.on) : null]);
          series.push({
            // Die aktuelle Heizperiode kräftig, ältere deutlich dezenter: sonst verschwindet sie im Brei der Vorjahre.
            // Ablesezeiträume: ein Punkt je Zeitraum, die Größe zeigt seine Länge.
            name, type: 'scatter', data: points,
            symbolSize: records ? (value) => Math.max(6, Math.sqrt(value[3][2]) * (index === 0 ? 2.4 : 1.8)) : (index === 0 ? 7 : 4),
            itemStyle: {color, opacity: index === 0 ? 0.9 : 0.3},
            markLine: index === 0 ? {
              silent: true, symbol: 'none', lineStyle: {color: colors.faint, type: 'dashed'},
              label: {formatter: () => `${t('Heizgrenze')} ${num(o.limit, 0)} °C`, color: colors.text, fontSize: scaledFont(11)},
              data: [{xAxis: o.limit}],
            } : undefined,
          });
          // Geglättete Kurve; ohne genug Tage (laufende Periode, Frühherbst) die Ausgleichsgerade über den Datenbereich.
          const curve = WetterHeating.smooth(days, o, period);
          let data = curve;
          if (!data) {
            const line = WetterHeating.fit(days, o, period);
            if (line) {
              const below = points.filter((p) => p[0] < o.limit).map((p) => p[0]);
              const from = Math.min(...below);
              const to = Math.max(...below);
              data = [[from, line.intercept + line.slope * from], [to, line.intercept + line.slope * to]];
            }
          }
          if (data) {
            series.push({
              // Gleicher Name wie die Punkte: Ein Klick auf die Legende blendet Punkte und Kurve zusammen aus.
              name, type: 'line', symbol: 'none', silent: true, z: 4, data,
              lineStyle: {color, width: index === 0 ? 2.4 : 1.3, opacity: index === 0 ? 1 : 0.7}, tooltip: {show: false},
            });
          }
        });
        const chart = chartFor('heat', element);
        chart.setOption({
          animation: false, grid: gridFor(element, {right: 20, bottom: 24}), legend: legendBox(colors, legend),
          xAxis: {
            type: 'value', name: t('Tages-Ø Außentemperatur (°C)'), nameLocation: 'middle', nameGap: 26,
            nameTextStyle: {color: colors.text}, ...axisStyle(colors),
            // Auf die Daten zugeschnitten (in 2-°C-Schritten) statt fester Fünferschritte: sonst bleibt links und rechts viel leere Fläche.
            // Teilstriche in 2-°C-Schritten wie die Grenzen, sonst stehen -8 und 16 neben Fünferschritten.
            min: (value) => Math.floor(value.min / 2) * 2, max: (value) => Math.ceil(value.max / 2) * 2, interval: 2,
          },
          // Einheit an den Teilstrichen statt als Achsenname: der Name landete in diesem Diagramm mitten in der Legende.
          yAxis: {
            type: 'value', ...(flow ? {scale: true} : {min: 0}), ...axisStyle(colors),
            axisLabel: {color: colors.text, fontSize: scaledFont(11), formatter: (value) => `${value} ${this.heatChartUnit()}`},
          },
          tooltip: {
            trigger: 'item', confine: true, backgroundColor: colors.surface, borderColor: colors.grid,
            textStyle: {color: colors.ink, fontSize: scaledFont(12)},
            formatter: (param) => (param.data && param.data[3]
              ? `<b>${escapeHtml(this.heatRecordTitle(param.data[2], param.data[2]))}</b>`
                + `<br>Ø ${escapeHtml(num(param.data[0], 1))} °C · ${escapeHtml(num(param.data[4], 0))} ${escapeHtml(this.heatChartUnit())}`
                + `<br>${escapeHtml(num(param.data[1], 1))} ${escapeHtml(this.heatChartUnit())}/${escapeHtml(t('Tag'))}`
              : param.data && param.data[2]
              ? `<b>${escapeHtml(new Intl.DateTimeFormat(LOCALE, {day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC'}).format(new Date(param.data[2] + 'T12:00:00Z')))}</b>`
                + `<br>${escapeHtml(num(param.data[0], 1))} °C<br>${escapeHtml(num(param.data[1], 1))} ${escapeHtml(this.heatChartUnit())}`
              : ''),
          },
          series,
        }, true);
        restoreLegend('heat', chart);
        requestAnimationFrame(() => chart.resize());
      },

      drawHeatTable() {
        const table = this.$refs.heatTable;
        if (!table || !this.heat) return;
        const o = this.heatOpts();
        const days = this.heat.days;
        const info = this.heatPeriodInfo();
        const shown = info.periods.slice(0, this.heatShownCount(heatSeasonCount()));
        if (!shown.length) {
          table.innerHTML = `<tbody><tr><td>${escapeHtml(t('Noch keine Heiztage.'))}</td></tr></tbody>`;
          return;
        }
        const tag = this.heatTag();
        const isRun = (p) => info.running && p === info.current;
        // Eine Zelle je Periode: kWh/Gt als Hauptzahl, darunter gedämpft Gradtage und kWh.
        const cell = (st, p) => (st && st.n
          ? `<td${isRun(p) ? ' class="wt-run"' : ''}${st.title ? ` title="${escapeHtml(st.title)}"` : ''}><span class="wt-hv">${st.q == null ? '–' : escapeHtml(num(st.q, 2))}</span>`
            + `<span class="wt-hs">${escapeHtml(num(st.gt, 0))} Gt · ${escapeHtml(num(st.kwh, 0))} ${escapeHtml(this.heatUnit())}</span></td>`
          : `<td class="wt-na${isRun(p) ? ' wt-run' : ''}">–</td>`);
        const cells = (list) => list.map((st, i) => cell(st, shown[i])).join('');
        // Veränderung als Pille: unter 1,5 % neutral, weniger kWh/Gt grün, mehr kWh/Gt rot.
        const change = (a, b) => {
          if (!(a && b && a.q && b.q)) return '<td class="wt-na">–</td>';
          const pct = (a.q / b.q - 1) * 100;
          const abs = Math.abs(pct);
          const kind = abs < 1.5 ? 'wt-pill-n' : (pct > 0 ? 'wt-pill-bad' : 'wt-pill-good');
          const text = abs < 0.5 ? '±0 %' : `${pct > 0 ? '+' : '−'}${num(abs, 0)} %`;
          return `<td><span class="wt-pill ${kind}">${escapeHtml(text)}</span></td>`;
        };
        // Spalte Δ: die zwei letzten abgeschlossenen Heizperioden; in der Zeile „bis gestern“ die laufende gegen die letzte.
        const [newer, older] = [info.complete[0], info.complete[1]];
        // Die Spalte Δ gibt es nur, wenn zwei abgeschlossene Heizperioden zum Vergleichen da sind.
        const delta = newer != null && older != null && shown.includes(newer) && shown.includes(older);
        let html = '<thead><tr><th></th>'
          + shown.map((p) => `<th${isRun(p) ? ' class="wt-run"' : ''}>${escapeHtml(WetterHeating.label(p))}${isRun(p) ? ' · ' + escapeHtml(t('läuft')) : ''}`
            + `<span class="wt-sb">${escapeHtml(this.heatUnit())}/Gt</span></th>`).join('')
          + (delta ? `<th class="wt-dh">Δ<span class="wt-sb">${escapeHtml(this.heatU(t('kWh/Gt {a} gegenüber {b}', {a: WetterHeating.label(newer), b: WetterHeating.label(older)})))}</span></th>` : '')
          + '</tr></thead><tbody>';
        const deltaCell = (a, b) => (delta ? change(a, b) : '');
        // Monate, in denen keine der gezeigten Heizperioden Werte hat (noch nicht erreicht), bleiben weg.
        for (const month of WetterHeating.MONTHS) {
          const stats = shown.map((p) => {
            const range = WetterHeating.monthRange(p, month);
            return {...WetterHeating.stat(days, o, ...range), title: this.heatRecordTitle(...range)};
          });
          if (!stats.some((st) => st && st.n)) continue;
          const byPeriod = (p) => stats[shown.indexOf(p)];
          const current = info.running ? stats[shown.indexOf(info.current)] : null;
          const future = info.running && shown.includes(info.current) && !(current && current.n);
          html += `<tr${future ? ' class="wt-future"' : ''}><th scope="row">${escapeHtml(monthName(month, 'short'))}</th>${cells(stats)}${deltaCell(byPeriod(newer), byPeriod(older))}</tr>`;
        }
        const totals = shown.map((p) => WetterHeating.stat(days, o, ...WetterHeating.periodRange(p)));
        const totalOf = (p) => totals[shown.indexOf(p)];
        html += `<tr class="wt-sum"><th scope="row">${escapeHtml(t('Heizperiode'))}</th>${cells(totals)}${deltaCell(totalOf(newer), totalOf(older))}</tr>`;
        // Die Zeile „1.10. bis heute“ ist ohne zweite Heizperiode nur eine Wiederholung der Summe.
        if (info.running && shown.length > 1) {
          const cutOf = (p) => WetterHeating.cutRange(p, this.heat.today);
          const cuts = shown.map((p) => WetterHeating.stat(days, o, cutOf(p).from, cutOf(p).to));
          const label = cutOf(info.current).label;
          const first = info.current === shown[0] ? cuts[0] : null;
          const previous = info.complete[0] != null && shown.includes(info.complete[0]) ? cuts[shown.indexOf(info.complete[0])] : null;
          if (label) {
            html += `<tr class="wt-cut"><th scope="row">${escapeHtml(t('Gleicher Zeitraum'))}`
              + `<span class="wt-sb">${escapeHtml(t('1.10.–{day}.{month}.', {day: label.day, month: label.month}))}</span></th>${cells(cuts)}${deltaCell(first, previous)}</tr>`;
          }
        }
        table.innerHTML = html + '</tbody>';
      },

      heatShareTotals() {
        const period = Number(this.heatSeason);
        return WetterHeating.shares(this.heat.days, this.heat.counters, period);
      },

      heatShareText() {
        if (!this.heat) return '';
        const totals = this.heatShareTotals();
        const sums = this.heat.counters.map((_c, i) => totals.reduce((a, row) => a + row[i], 0));
        const all = sums.reduce((a, v) => a + v, 0);
        if (!all) return t('Keine Werte in dieser Heizperiode.');
        return this.heat.counters
          .map((counter, i) => `${counter.name} ${num(sums[i], 0)} ${this.heatUnit()} (${num(sums[i] / all * 100, 0)} %)`).join(' · ');
      },

      drawHeatShare() {
        const element = this.$refs.heatShareChart;
        if (!element || !this.heat || this.heat.counters.length < 2 || !this.heatSeason) return;
        const colors = palette();
        const totals = this.heatShareTotals();
        const labels = WetterHeating.MONTHS.map((month) => monthName(month, 'short'));
        const series = this.heat.counters.map((counter, i) => ({
          name: counter.name, type: 'bar', stack: 'kwh', barMaxWidth: 48,
          data: totals.map((row) => Math.round(row[i] * 10) / 10),
          itemStyle: {color: this.heatColor(i)},
        }));
        const chart = chartFor('heatShare', element);
        chart.setOption({
          animation: false, grid: gridFor(element), legend: legendBox(colors, this.heat.counters.map((c) => c.name)),
          xAxis: {type: 'category', data: labels, ...axisStyle(colors), splitLine: {show: false}},
          yAxis: {type: 'value', name: this.heatUnit(), nameTextStyle: {color: colors.text}, ...axisStyle(colors)},
          tooltip: tooltipBox(colors, (params) => {
            const total = params.reduce((a, p) => a + (p.value || 0), 0);
            return `<b>${escapeHtml(params[0].axisValue)}</b>` + params
              .filter((p) => p.value)
              .map((p) => `<br>${escapeHtml(p.seriesName)}: ${escapeHtml(num(p.value, 1))} ${escapeHtml(this.heatUnit())} (${escapeHtml(num(total ? p.value / total * 100 : 0, 0))} %)`).join('')
              + `<br>${escapeHtml(t('Summe'))}: ${escapeHtml(num(total, 1))} ${escapeHtml(this.heatUnit())}`;
          }),
          series,
        }, true);
        requestAnimationFrame(() => chart.resize());
      },

      recordLabel(key) {
        return {
          warmest_day: t('Wärmster Tag (Ø)'), coldest_day: t('Kältester Tag (Ø)'), highest: t('Höchster Wert'),
          lowest: t('Tiefster Wert'), strongest_gust: t('Stärkste Böe'), wettest_day: t('Nassester Tag'),
          rainiest_day: t('Regenreichster Tag'), sunniest_day: t('Sonnigster Tag'), sunniest_month: t('Sonnigster Monat'),
          longest_sunny_streak: t('Längste sonnige Folge'), longest_overcast_streak: t('Längste trübe Folge'),
          longest_snow_streak: t('Längste Schneefolge'), earliest_first_snow: t('Frühester erster Schnee'),
          latest_last_snow: t('Spätester letzter Schnee'),
        }[key] || key;
      },

      recordValue(record) {
        if (record.season) return escapeHtml(this.snowDate(record.date));
        if (record.key.endsWith('_streak')) return escapeHtml(num(record.value, 0)) + `<small>${escapeHtml(t('Tage'))}</small>`;
        return escapeHtml(num(record.value, 1)) + (record.unit ? `<small>${escapeHtml(record.unit)}</small>` : '');
      },

      recordDate(record) {
        const fmt = (options) => new Intl.DateTimeFormat(LOCALE, {...options, timeZone: 'UTC'});
        const at = (iso) => new Date(iso + 'T12:00:00Z');
        const full = (iso) => fmt({day: '2-digit', month: '2-digit', year: 'numeric'}).format(at(iso));
        if (record.key === 'sunniest_month') return fmt({month: 'long', year: 'numeric'}).format(at(record.date));
        if (record.season) return t('Saison {season}', {season: record.season});
        if (record.end) {
          // Läuft die Folge noch, endet sie heute; im selben Jahr genügt beim Beginn Tag und Monat.
          if (record.ongoing) return t('{from} bis heute', {from: full(record.date)});
          const sameYear = record.date.slice(0, 4) === record.end.slice(0, 4);
          return t('{from} bis {to}', {from: sameYear ? fmt({day: '2-digit', month: '2-digit'}).format(at(record.date)) : full(record.date), to: full(record.end)});
        }
        return full(record.date);
      },

      // Rekorde in drei Gruppen: große Kennzahlen (heroes) und kompakte Zeilen (rows). Ein Rekord, der in der Antwort fehlt,
      // fehlt auch hier; fehlt eine ganze Gruppe, entfällt sie.
      recordGroups() {
        const records = this.longterm ? this.longterm.records : [];
        const pick = (keys) => keys.map((k) => records.find((r) => r.key === k)).filter(Boolean);
        const groups = [
          ['temperature', ['highest', 'lowest'], ['warmest_day', 'coldest_day']],
          ['wind', ['strongest_gust', 'wettest_day', 'rainiest_day'], ['longest_snow_streak', 'earliest_first_snow', 'latest_last_snow']],
          ['sun', ['sunniest_day', 'sunniest_month'], ['longest_sunny_streak', 'longest_overcast_streak']],
        ];
        return groups
          .map(([key, heroes, rows]) => ({key, heroes: pick(heroes), rows: pick(rows)}))
          .filter((group) => group.heroes.length || group.rows.length);
      },

      // Ton eines Rekords: Wärme rot, Kälte blau, alles andere in der Gruppenfarbe.
      recordTone(key) {
        return {highest: 'hot', warmest_day: 'hot', lowest: 'cold', coldest_day: 'cold'}[key] || '';
      },

      // Die beiden Folgen als Balken im Verhältnis zur längeren; sonst kein Balken.
      recordBar(record) {
        if (!record.key.endsWith('_streak')) return null;
        // Die Folgen der Sonne und die des Schnees stehen in verschiedenen Gruppen und werden nicht aneinander gemessen.
        const snow = record.key.includes('snow');
        const streaks = (this.longterm ? this.longterm.records : []).filter((r) => r.key.endsWith('_streak') && r.key.includes('snow') === snow);
        const longest = Math.max(...streaks.map((r) => r.value), 0);
        return longest ? Math.max(4, Math.round(record.value / longest * 100)) : null;
      },

      recordHasLink(record) {
        return record.key !== 'sunniest_month';
      },

      recordLink(record) {
        return `entities/${encodeURIComponent(record.entity_id)}?range=day&offset=${record.offset_days}`;
      },

      // Kurzer Zusatz zum Titel „Rekorde“: ab wann gezählt wird (hängt an der Jahresauswahl).
      recordsScope() {
        const l = this.longterm;
        if (!l || !l.records_since) return '';
        const selection = YearRange.parse(this.shownYearSel());
        if (selection.kind === 'range') return `${selection.from}–${selection.to}`;
        return t('seit {year}', {year: l.records_since.slice(0, 4)});
      },

      recordsNote() {
        const l = this.longterm;
        if (!l || !l.records_since) return '';
        const since = new Intl.DateTimeFormat(LOCALE, {day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC'})
          .format(new Date(l.records_since + 'T12:00:00Z'));
        return t('Gezählt ab {date} ({days} Tage), passend zur Jahresauswahl oben. Ein einzelner Messfehler kann einen Rekord setzen; über „Tag öffnen“ lässt sich der Tag prüfen.', {date: since, days: l.records_days});
      },

      async loadTiles() {
        const stichtag = this.stichtag();
        const seq = ++this._tilesSeq;
        try {
          const res = await fetch(`wetterdashboard/tiles${stichtag ? `?date=${encodeURIComponent(stichtag)}` : ''}`);
          if (!res.ok) throw new Error(String(res.status));
          const data = await res.json();
          if (seq !== this._tilesSeq) return;  // ein neuerer Tag hat überholt
          this.tiles = data.tiles;
          this.tilesAt = data.at;
          this.tilesStand = new Intl.DateTimeFormat(LOCALE, {hour: '2-digit', minute: '2-digit', timeZone: data.tz}).format(new Date());
          this.tilesDay = stichtag;
          this.tilesError = false;
        } catch (e) {
          if (seq !== this._tilesSeq) return;
          // Werte eines anderen Tages dürfen nicht unter dem neuen Titel stehen bleiben; beim stillen Nachladen
          // desselben Tages bleiben sie, mit ihrem Stand darüber.
          if (this.tilesDay !== stichtag) {
            this.tiles = [];
            this.tilesStand = '';
          }
          this.tilesError = true;
        }
        this.tilesLoaded = true;
        this.$nextTick(() => this.layoutTiles());
      },

      async loadTable() {
        const seq = ++this._seq;
        this.error = '';
        try {
          const res = await fetch('wetterdashboard/table', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({columns: this.columns, vorjahr: this.vorjahr, mode: this.mode, at: this.stichtag()}),
          });
          if (!res.ok) throw new Error(String(res.status));
          const data = await res.json();
          if (seq !== this._seq) return;  // eine neuere Anfrage hat überholt
          lastTable = data;
          this.yearKeys = (data.years || []).map((year) => `j${year}`);
          this.paintTables(data);
        } catch (e) {
          if (seq === this._seq) this.error = t('Die Tabelle konnte nicht geladen werden.');
        }
      },
    };
  };
})();
