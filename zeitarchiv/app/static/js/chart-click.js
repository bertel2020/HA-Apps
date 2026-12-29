// Klick auf einen Balken oder Punkt öffnet den Zeitraum (ROADMAP 1.104). Gemeinsam für Chart-Seite und Entitätsseite; die
// Seiten nennen nur ihre anklickbaren Serien und öffnen selbst. Die Zuordnung zum Zeitraum steht in period-jump.js.
//
// Eine Serie: {index (in ECharts), id, entityId, entityName, name, color, data, text(row), visible(),
//   line: gezeichnete Linie, bucket: Werte gelten je Balken der Breite seconds (sonst je Zeitpunkt),
//   end: Ende ihres Zeitraums (ms), shift: Verschiebung einer Vergleichsserie auf der Achse (ms), shifter: ihre Umrechnung
//   (ServerTime.compareShifter(), bei Monaten nach dem Kalender),
//   range: fester Zeitraum statt der Rechnung (Monatsvergleich), full: ein Wert für den ganzen Zeitraum,
//   listed: false = keine Zeile auf dem Handy,
//   area: Nummer ihrer Zeichenfläche (ohne Angabe die erste), slot(row): [Beginn, Ende] eines Balkens in ms. Nur mit mehreren
//   Bereichen (chart-areas.js): dort deckt ein Balken seinen Zeitabschnitt ab, sonst steht er mittig auf seinem Beginn}.
// data: Zeilen [Achsenwert, Wert, echter Zeitpunkt in ms, …].
window.ChartClick = (() => {
  const MOVE = 4;   // ab so vielen Pixeln ist es ein Ziehen (wie in zrender)
  const NEAR = 10;  // so weit darf ein Klick neben einer Linie liegen

  // Mit dem Finger ist ein Tag wenige Pixel breit, ein direkter Sprung träfe eine zufällige Entität.
  const isCoarse = () => !!window.matchMedia && window.matchMedia('(pointer: coarse)').matches;

  const hasValue = row => !!row && Number.isFinite(row[1]);

  // Erste Stelle mit Achsenwert >= x (data ist aufsteigend sortiert).
  function lowerBound(data, x) {
    let lo = 0;
    let hi = data.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (data[mid][0] < x) lo = mid + 1; else hi = mid;
    }
    return lo;
  }

  function nearestRow(data, x) {
    let best = null;
    const i = lowerBound(data, x);
    for (let step = -1; step <= 1; step += 2) {
      let k = step < 0 ? i - 1 : i;
      while (data[k] && !hasValue(data[k])) k += step;
      if (data[k] && (!best || Math.abs(data[k][0] - x) < Math.abs(best[0] - x))) best = data[k];
    }
    return best;
  }

  function lastAtOrBefore(data, x) {
    let i = lowerBound(data, x);
    if (!data[i] || data[i][0] > x) i -= 1;
    while (i >= 0 && !hasValue(data[i])) i -= 1;
    return i >= 0 ? data[i] : null;
  }

  // Abschnitt auf der Zeitachse. slot() nennt den echten, eine Vergleichsserie liegt verschoben.
  const axisSlot = (entry, row) => (entry.shift ? entry.slot(row).map(ms => entry.shifter.toAxis(ms / 1000)) : entry.slot(row));

  // Zeile, in deren Abschnitt x liegt, sonst die nächste. Nur für Balken mit slot().
  function slotRow(entry, x) {
    const row = lastAtOrBefore(entry.data, x);
    return row && x < axisSlot(entry, row)[1] ? row : nearestRow(entry.data, x);
  }

  // Zeichenfläche unter dem Zeiger, -1 = keine (Titel, Zwischenraum, Achsen).
  const grids = chart => chart.getModel().queryComponents({mainType: 'grid'});
  const gridAt = (chart, point) => grids(chart).findIndex((_grid, i) => chart.containPixel({gridIndex: i}, point));

  // Zeitraum hinter einer Zeile. spanMs: gezeigte Spanne, sie entscheidet bei Linien.
  function periodOf(entry, row, spanMs) {
    if (!row || !Number.isFinite(row[2])) return null;
    if (entry.range) return window.PeriodJump.at(row[2], entry.range);
    if (entry.slot) {
      const [begin, end] = entry.slot(row);
      return window.PeriodJump.forBar(begin, (end - begin) / 1000, {endMs: entry.end});
    }
    if (entry.bucket) return window.PeriodJump.forBar(row[2], entry.seconds, {endMs: entry.end});
    return window.PeriodJump.at(row[2], window.PeriodJump.rangeForSpan(spanMs / 1000));
  }

  function distance([ax, ay], [bx, by], x, y) {
    const dx = bx - ax;
    const dy = by - ay;
    const len = dx * dx + dy * dy;
    const f = len ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / len)) : 0;
    return Math.hypot(ax + f * dx - x, ay + f * dy - y);
  }

  // Abstand des Zeigers zur gezeichneten Linie, Infinity außerhalb der Reichweite.
  function lineDistance(chart, entry, x, y) {
    const finder = {seriesIndex: entry.index};
    const from = Math.max(0, lowerBound(entry.data, chart.convertFromPixel(finder, [x - NEAR, y])[0]) - 1);
    const to = Math.min(entry.data.length - 1, lowerBound(entry.data, chart.convertFromPixel(finder, [x + NEAR, y])[0]));
    let best = Infinity;
    let last = null;
    for (let i = from; i <= to; i++) {
      const point = hasValue(entry.data[i]) ? chart.convertToPixel(finder, entry.data[i].slice(0, 2)) : null;
      if (point) best = Math.min(best, distance(last || point, point, x, y));
      last = point;
    }
    return best;
  }

  // Gezeichneter Balken unter dem Zeiger. Nur nötig, wo die Fläche einer Linie darüber liegt und das Ereignis bekommt.
  function barAt(chart, entries, x, y) {
    for (const entry of entries) {
      if (entry.line || !entry.visible()) continue;
      const data = chart.getModel().getSeriesByIndex(entry.index).getData();
      for (let i = 0; i < data.count(); i++) {
        const el = data.getItemGraphicEl(i);
        if (!el || !el.getBoundingRect().contain(x, y)) continue;
        return {entry, row: entry.slot ? barRow(entry, data.getRawDataItem(i)) : entry.data[data.getRawIndex(i)]};
      }
    }
    return null;
  }

  // Zeile zum Rechteck [Beginn, Ende, …] eines selbst gezeichneten Balkens.
  const barRow = (entry, rect) => lastAtOrBefore(entry.data, rect[1] - 1);

  // Was liegt unter dem Zeiger? item: Ereignis von ECharts zur selben Mausbewegung (oder null).
  function hitTest(chart, entries, event, item) {
    const {offsetX: x, offsetY: y} = event;
    const rowAt = entry => ({entry, row: nearestRow(entry.data, chart.convertFromPixel({seriesIndex: entry.index}, [x, y])[0])});
    // Die Fläche unter einer Linie meldet sich wie die Linie selbst, dort zählt der Abstand.
    if (item && item.componentType === 'series' && !(event.target && event.target.type === 'ec-polygon')) {
      const entry = entries.find(e => e.index === item.seriesIndex);
      if (!entry) return null;  // Summe, gleitender Durchschnitt, Sollwerte
      if (item.dataIndex == null) return rowAt(entry);
      if (entry.slot && !entry.line) return {entry, row: barRow(entry, item.data)};
      return {entry, row: Array.isArray(item.data) ? item.data : entry.data[item.dataIndex]};
    }
    const area = gridAt(chart, [x, y]);
    if (area === -1) return null;
    const bar = barAt(chart, entries, x, y);
    if (bar) return bar;
    let best = null;
    for (const entry of entries) {
      if ((entry.area || 0) !== area || !entry.line || entry.full || !entry.data.length || !entry.visible()) continue;
      const d = lineDistance(chart, entry, x, y);
      if (d <= NEAR && (!best || d < best.d)) best = {entry, d};
    }
    return best && rowAt(best.entry);
  }

  // Handy: der Zeitraum an der Achsenstelle x samt den Werten aller sichtbaren Serien. Balken geben den Zeitraum vor, sonst
  // der nächste Punkt. Ein leerer Balkenplatz nimmt den Nachbarn mit, liegt auch dort nichts, bleiben die Zeilen leer.
  function select(entries, x, spanMs) {
    const shown = entries.filter(e => e.visible());
    const full = shown.filter(e => e.full);
    if (full.length) {
      const rows = full.map(entry => ({entry, row: entry.data.find(hasValue)})).filter(r => r.row)
        .map(r => ({...r, period: periodOf(r.entry, r.row, spanMs)}));
      return rows.length && rows[0].period ? {period: rows[0].period, rows, band: null} : null;
    }
    const step = e => (e.range ? 1 : e.seconds * 1000);
    const buckets = shown.filter(e => e.bucket);
    // Abstand zu einem Balken mit slot(): 0 darin, sonst bis zu seinem Rand.
    const away = (e, row) => {
      if (!e.slot) return Math.abs(row[0] - x);
      const [begin, end] = axisSlot(e, row);
      return Math.max(0, begin - x, x - end);
    };
    const nearest = list => {
      let best = null;
      list.forEach(entry => {
        const row = entry.slot ? slotRow(entry, x) : nearestRow(entry.data, x);
        if (row && (!best || away(entry, row) < away(best.entry, best.row))) best = {entry, row};
      });
      return best;
    };
    const isMain = e => !e.shift;
    const real = (e, ms) => (e.shift ? e.shifter.toReal(ms) : ms);
    let pick;
    let period;
    let band = null;
    let upTo;
    if (buckets.length) {
      pick = nearest(buckets.filter(isMain)) || nearest(buckets);
      const slot = pick && pick.entry.slot && axisSlot(pick.entry, pick.row);
      const width = slot ? slot[1] - slot[0] : step(buckets[0]);
      if (!pick || away(pick.entry, pick.row) > (slot ? 1 : 1.5) * width) {
        if (buckets[0].range) return null;
        period = window.PeriodJump.at(x, window.PeriodJump.rangeForBar(buckets[0].seconds));
        return period && {period, rows: [], band: null};
      }
      period = periodOf(pick.entry, pick.row, spanMs);
      const begin = slot ? slot[0] : pick.row[0];
      upTo = Math.min(Math.max(x, begin), begin + width - 1);
      if (slot) band = slot;
      else if (!pick.entry.range) band = [pick.row[0] - width / 2, pick.row[0] + width / 2];
    } else {
      pick = nearest(shown.filter(isMain)) || nearest(shown);
      if (!pick) return null;
      upTo = pick.row[0];
      period = window.PeriodJump.at(real(pick.entry, upTo), window.PeriodJump.rangeForSpan(spanMs / 1000));
      if (period) band = window.PeriodJump.bounds(period).map(ms => (pick.entry.shift ? pick.entry.shifter.toAxis(ms / 1000) : ms));
    }
    if (!period) return null;
    const rows = [];
    shown.filter(e => e.listed !== false).forEach(entry => {
      if (entry.slot) {
        const row = lastAtOrBefore(entry.data, upTo);
        if (row && upTo < axisSlot(entry, row)[1]) rows.push({entry, row, period: periodOf(entry, row, spanMs)});
        return;
      }
      if (entry.bucket) {
        const row = nearestRow(entry.data, pick.row[0]);
        // Halbe Breite Spielraum: Vergleichsserien liegen über eine Zeitumstellung hinweg eine Stunde daneben.
        if (row && Math.abs(row[0] - pick.row[0]) < step(entry) / 2) rows.push({entry, row, period: periodOf(entry, row, spanMs)});
        return;
      }
      const row = lastAtOrBefore(entry.data, upTo);
      // Eine Linie gehört zum gewählten Zeitraum, auch wenn ihr letzter Wert älter ist; der Vergleich zu seinem eigenen.
      if (row) rows.push({entry, row, period: entry.shift ? window.PeriodJump.at(real(entry, upTo), period.range) : period});
    });
    return {period, rows: rows.filter(r => r.period), band};
  }

  // Zusatz unter dem Wert, wo er nicht für genau den genannten Zeitraum steht.
  function noteFor({entry, row, period}, title) {
    const PJ = window.PeriodJump;
    const label = PJ.label(period);
    if (label !== title) return label;
    if (entry.range) return '';
    const [start, end] = PJ.bounds(period);
    if (!entry.bucket) {
      return PJ.fmtDate(row[2]) === PJ.fmtDate(start) && end - start <= 90000e3 ? PJ.fmtTime(row[2]) : `${PJ.fmtDate(row[2])}, ${PJ.fmtTime(row[2])}`;
    }
    const [from, to] = entry.slot ? entry.slot(row) : [row[2], row[2] + entry.seconds * 1000];
    // Volle Tage, Monate und Jahre stimmen bis auf die Zeitumstellung und die gerundete Monatslänge überein.
    const slack = {month: 6 * 86400e3, year: 2 * 86400e3, decade: 4 * 86400e3}[period.range] || 2 * 3600e3;
    if (period.range !== 'hour' && Math.abs(from - start) <= slack && Math.abs(to - end) <= slack) return '';
    if (period.range === 'hour' && to - from === 3600e3) return '';
    return PJ.spanLabel(from, Math.min(to, entry.end ?? Infinity));
  }

  // Auswahl als Daten für _chart_pick.html.
  function describe(selection, base) {
    const title = window.PeriodJump.label(selection.period);
    const rows = selection.rows.map((r, i) => ({
      key: `${i}:${r.entry.name}`, name: r.entry.name, color: r.entry.color, value: r.entry.text(r.row), note: noteFor(r, title),
      entityId: r.entry.entityId, entityName: r.entry.entityName, period: r.period, href: window.PeriodJump.href(base, r.entry.entityId, r.period),
    }));
    const count = rows.length ? t.n('{count} Wert', '{count} Werte', rows.length) : t('Keine Daten für diesen Zeitraum.');
    return {title, rows, status: `${title}: ${count}`};
  }

  // Hebt die gewählte Stelle hervor (band null: nichts), mit mehreren Bereichen in jedem. Eigene leere Serie je Zeichenfläche am
  // Ende, die Indizes der anderen bleiben.
  function mark(chart, band) {
    const areas = grids(chart);
    const axes = chart.getModel().queryComponents({mainType: 'yAxis'});
    const place = i => (areas.length > 1
      ? {id: `pick${i}`, xAxisIndex: i, yAxisIndex: axes.findIndex(axis => axis.get('gridIndex') === i)} : {id: 'pick'});
    chart.setOption({series: (areas.length ? areas : [null]).map((_grid, i) => ({
      ...place(i), type: 'line', data: [], silent: true, animation: false, tooltip: {show: false}, z: 0,
      markArea: {
        silent: true, animation: false,
        itemStyle: {color: getComputedStyle(document.body).getPropertyValue('--accent-line-soft').trim()},
        data: band ? [[{xAxis: band[0]}, {xAxis: band[1]}]] : [],
      },
    }))});
  }

  // Der Bereich unter dem Diagramm soll nach dem Antippen zu sehen sein, das Diagramm aber möglichst auch.
  function reveal(el) {
    const box = el && el.getBoundingClientRect();
    if (!box || !box.height) return;
    const missing = Math.min(box.bottom, box.top + 150) - document.documentElement.clientHeight;
    if (missing > 0) window.scrollBy({top: missing + 8});
  }

  // host: series() Serien (null: Klicks gehören der Seite, nichts anfassen), enabled(), span() gezeigte Spanne in ms,
  // open(period, entry, newTab), pick(x) mit der Achsenstelle eines Antippens. pickAll(): Der Tooltip nennt nicht alle Serien,
  // dann wählt auch ein Klick mit der Maus auf eine freie Stelle den Zeitpunkt und listet alle.
  function attach(chart, host) {
    const zr = chart.getZr();
    const last = {};
    // ECharts nennt Serie und Datenpunkt erst nach den Handlern hier. Der Treffer wird deshalb am Ende desselben Ereignisses
    // bestimmt (Microtask): früh genug für preventDefault(), den Mauszeiger und ein neues Fenster.
    ['mousemove', 'mousedown', 'mouseup', 'click'].forEach(name => chart.on(name, item => { last[name] = item; }));
    const locate = (name, e, done) => Promise.resolve().then(() => done(find(e, last[name] && last[name].event === e ? last[name] : null)));
    let start = null;
    let gesture = false;  // seit dem Drücken gezogen, gezoomt oder ein zweiter Finger
    chart.on('dataZoom', () => { gesture = true; });
    chart.on('zoomdrag', () => { gesture = true; });  // Verschieben mit mehreren Bereichen (chart-zoom.js)

    const find = (e, item) => {
      const entries = host.series();
      if (!entries || !entries.length || !host.enabled()) return null;
      const hit = hitTest(chart, entries, e, item);
      const period = hit && hasValue(hit.row) ? periodOf(hit.entry, hit.row, host.span()) : null;
      return period && {period, entry: hit.entry};
    };
    const blocked = native => gesture || native.shiftKey || native.altKey;

    zr.on('mousedown', e => {
      const native = e.event || {};
      start = [e.offsetX, e.offsetY];
      // Mit mehreren Bereichen sieht ECharts vom Aufziehen (chart-zoom.js) keine Bewegung, Umschalt beim Drücken genügt.
      gesture = !!(native.touches && native.touches.length > 1) || (native.shiftKey && grids(chart).length > 1);
      // Mittlere Taste auf einem Ziel: sonst begönne unter Windows das automatische Scrollen.
      if (native.button === 1 && !isCoarse()) locate('mousedown', e, hit => { if (hit) native.preventDefault(); });
    });
    zr.on('mousemove', e => {
      const native = e.event || {};
      if (start) {
        if (Math.hypot(e.offsetX - start[0], e.offsetY - start[1]) > MOVE || (native.touches && native.touches.length > 1)) gesture = true;
        return;
      }
      // Umschalt: der Zeiger gehört dem Aufziehen eines Bereichs (chart-zoom.js).
      if (native.shiftKey || isCoarse() || !host.series()) return;
      locate('mousemove', e, hit => zr.setCursorStyle(hit ? 'pointer' : 'default'));
    });
    zr.on('mouseup', e => {
      const native = e.event || {};
      const pressed = start;
      start = null;
      if (native.button !== 1 || !pressed || blocked(native) || isCoarse()) return;
      locate('mouseup', e, hit => { if (hit) host.open(hit.period, hit.entry, true); });
    });
    zr.on('globalout', () => { if (start) gesture = true; start = null; });
    zr.on('click', e => {
      const native = e.event || {};
      if (blocked(native)) return;
      if (isCoarse()) {
        const entries = host.series();
        if (!entries || !entries.length || !host.enabled() || gridAt(chart, [e.offsetX, e.offsetY]) === -1) return;
        host.pick(chart.convertFromPixel({xAxisIndex: 0}, e.offsetX));
        return;
      }
      locate('click', e, hit => {
        if (hit) host.open(hit.period, hit.entry, !!(native.ctrlKey || native.metaKey));
        else if (host.pickAll && host.pickAll() && host.enabled() && gridAt(chart, [e.offsetX, e.offsetY]) !== -1) {
          host.pick(chart.convertFromPixel({xAxisIndex: 0}, e.offsetX));
        }
      });
    });
  }

  return {attach, select, describe, mark, reveal, hitTest, periodOf, isCoarse};
})();
