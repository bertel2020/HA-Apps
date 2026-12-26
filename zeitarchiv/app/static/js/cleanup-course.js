// Verlauf über der Werteliste in „Bereinigen“ (Daten: cleanup_course.py). Er folgt Zeitraum und Filter der Liste und
// wird nur neu geladen, wenn sich daran oder an den Werten etwas ändert, nicht beim Blättern oder Sortieren.
// Im Verlauf Gewähltes steckt in `selected`; was davon nicht auf der gezeigten Seite steht, liegt als verstecktes Feld
// in #rows-picked, damit „Löschen“ es mitschickt.
(function () {
  const root = document.getElementById('rows-course');
  const pickedBox = document.getElementById('rows-picked');
  const table = document.getElementById('rows-table');
  if (!root || !table) return;
  const field = id => document.getElementById(id + '-field');
  const filterField = document.getElementById('rows-filter-input');
  const HEIGHT = 210;
  const FILTERS = ['all', 'outliers', 'counter_decreases'];

  let course = null;        // Antwort der Route
  let loadedKey = '';       // Zeitraum, Filter und Stand der Werte dazu
  let request = 0;
  let selected = new Map(); // Zeitstempel → Wert
  let focus = null;         // angeklickte Gruppe
  let box = null;           // aufgezogener Bereich [von, bis]
  let info = '';            // Zeile unter dem Verlauf (HTML)
  let dragMode = false;     // Touch: Ziehen wählt aus, statt zu blättern
  let pendingPick = null;   // nach „Tag öffnen“ wieder zu wählender Wert
  let scrollToRow = false;

  // --- Texte ---

  const when = (ts, options) => new Date(ts * 1000).toLocaleString(window.ZA_FORMAT, ServerTime.withZone(options));
  const day = ts => when(ts, {day: '2-digit', month: '2-digit'});
  const clock = ts => when(ts, {hour: '2-digit', minute: '2-digit'});
  const int = n => NumberFormat.fmt(n, 0);
  const isBad = group => group.role === 'bad' || group.role === 'warn';

  // Wie format_value(): bis zu drei Nachkommastellen, unter 0,1 vier signifikante.
  function number(value) {
    if (course.decimals != null) return NumberFormat.fmt(value, course.decimals);
    const digits = value && Math.abs(value) < 0.1 ? Math.min(6, 3 - Math.floor(Math.log10(Math.abs(value)))) : 3;
    return value.toLocaleString(window.ZA_NUMBER_FORMAT, {maximumFractionDigits: digits});
  }
  const valueLabel = value => number(value) + (course.unit ? '\u00a0' + course.unit : '');

  function findings(counts) {
    const parts = [];
    if (counts.outliers != null) parts.push(t.n('{count} Ausreißer', '{count} Ausreißer', counts.outliers, {count: int(counts.outliers)}));
    if (counts.decreases != null) parts.push(t.n('{count} Zählerrückgang', '{count} Zählerrückgänge', counts.decreases, {count: int(counts.decreases)}));
    return parts.join(', ');
  }

  function headline() {
    const total = int(course.n);
    const found = findings(course);
    if (!found) return escapeHtml(t.n('{count} Wert', '{count} Werte', course.n, {count: total}));
    if (course.many) {
      const nth = Math.max(2, Math.round(course.n / course.outliers));
      return escapeHtml(t('{findings} in {total} Werten, etwa jeder {nth}. Wert', {findings: found, total, nth}));
    }
    return escapeHtml(t.n('{findings} in {count} Wert', '{findings} in {count} Werten', course.n, {findings: found, count: total}));
  }

  function barText(bar) {
    const parts = [];
    if (bar.bad) parts.push(t.n('{count} Fehlwert oder Spitze', '{count} Fehlwerte oder Spitzen', bar.bad, {count: int(bar.bad)}));
    if (bar.warn || !(bar.bad || bar.reset)) parts.push(course.outliers == null
      ? t.n('{count} Zählerrückgang', '{count} Zählerrückgänge', 0)
      : t.n('{count} Ausreißer', '{count} Ausreißer', bar.warn, {count: int(bar.warn)}));
    if (bar.reset) parts.push(t.n('{count} Reset oder offen', '{count} Resets oder offen', bar.reset, {count: int(bar.reset)}));
    const found = parts.join(', ');
    return bar.n == null ? found
      : t.n('{findings} in {count} Wert', '{findings} in {count} Werten', bar.n, {findings: found, count: int(bar.n)});
  }

  const STEPS = {
    month: {
      title: () => t('Treffer je Monat'), hint: () => t('Balken anklicken öffnet den Monat'), opens: 'month',
      label: ts => when(ts, {month: 'long', year: 'numeric'}),
      tick: (ts, bars) => {
        const {month, year} = ServerTime.parts(ts);
        return bars.length <= 14 ? when(ts, {month: 'short'}) : month === 1 ? String(year) : '';
      },
    },
    day: {
      title: () => t('Treffer je Tag'), hint: () => t('Balken anklicken öffnet den Tag'), opens: 'day',
      label: ts => when(ts, {weekday: 'short', day: '2-digit', month: '2-digit'}), tick: ts => ServerTime.parts(ts).day + '.',
    },
    hour: {
      title: () => t('Treffer je Stunde'), hint: () => t('Balken anklicken öffnet die Stunde'), opens: 'hour',
      label: ts => clock(ts) + ' – ' + clock(ts + 3600), tick: ts => clock(ts),
    },
  };
  const ROLE_NAMES = {
    bad: () => t('Falscher Wert'), warn: () => t('Ausreißer'), reset: () => t('Vermutlich Reset'),
    open: () => t('Rückgang, noch offen'), follow: () => t('Richtiger Wert nach der Spitze'),
  };

  // --- Bausteine der Zeichnung ---

  const textAt = (x, y, label, anchor) => '<text x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" text-anchor="' + (anchor || 'end') + '">' + escapeHtml(label) + '</text>';
  const lineAt = (cls, x1, y1, x2, y2) => '<line class="' + cls + '" x1="' + x1 + '" x2="' + x2 + '" y1="' + y1 + '" y2="' + y2 + '"/>';
  const circle = (cls, x, y, r) => '<circle class="' + cls + '" cx="' + x + '" cy="' + y + '" r="' + r + '"/>';
  const diamond = (x, y, r) => '<path class="inc-bad" d="M' + x + ' ' + (y - r) + 'l' + r + ' ' + r + 'l-' + r + ' ' + r + 'l-' + r + ' -' + r + 'Z"/>';
  const legend = (shape, label) => '<span><svg viewBox="0 0 16 16" aria-hidden="true">' + shape + '</svg>' + escapeHtml(label) + '</span>';
  const square = cls => '<rect class="' + cls + '" x="2" y="2" width="12" height="12" rx="2"/>';
  const LEGEND = {
    line: () => legend('<path class="inc-line" d="M1 8H15"/>', t('Messwert')),
    bad: () => legend(diamond(8, 8, 7), ROLE_NAMES.bad()),
    warn: () => legend(circle('vl-dot is-warn', 8, 8, 6), ROLE_NAMES.warn()),
    reset: () => legend(circle('inc-good', 8, 8, 3) + circle('inc-ring is-reset', 8, 8, 6.5), ROLE_NAMES.reset()),
    open: () => legend(circle('inc-good', 8, 8, 3) + circle('inc-ring', 8, 8, 6.5), ROLE_NAMES.open()),
  };
  const pointLegend = groups => '<div class="inc-key">' + LEGEND.line()
    + ['bad', 'warn', 'reset', 'open'].filter(role => groups.some(g => g.role === role)).map(role => LEGEND[role]()).join('') + '</div>';
  const plot = (id, label, interactive) => '<div class="inc-plot"><svg id="' + id + '" ' + (interactive ? 'tabindex="0" role="application"' : 'role="img"')
    + ' aria-label="' + escapeHtml(label) + '"></svg><div class="inc-tip" aria-live="polite" hidden></div></div>';

  function placeTip(tip, x, width) {
    tip.style.left = Math.max(0, Math.min(x - tip.offsetWidth / 2, width - tip.offsetWidth)) + 'px';
  }

  // --- Balken je Monat, Tag oder Stunde ---

  function drawBars(svg) {
    const width = svg.clientWidth;
    const bars = course.bars, step = STEPS[course.step];
    const highest = Math.max(1, ...bars.map(b => b.bad + b.warn + b.reset));
    let tick = 1;
    while (highest / tick > 3) tick *= String(tick)[0] === '2' ? 2.5 : 2;  // 1, 2, 5, 10, 20, 50 …
    const top = Math.ceil(highest / tick) * tick;
    const left = 16 + int(top).length * 8, foot = 26, head = 10;
    const slot = (width - left) / bars.length;
    const y = v => HEIGHT - foot - v / top * (HEIGHT - foot - head);
    let out = '';
    for (let v = 0; v <= top; v += tick) out += lineAt(v ? 'vl-grid' : 'inc-axis', left, y(v), width, y(v)) + textAt(left - 8, y(v) + 4, int(v));
    const barWidth = Math.max(2, Math.min(22, slot - 2));
    let lastTick = -99;
    bars.forEach((bar, i) => {
      const x = left + slot * (i + 0.5);
      let base = 0;
      [['bad', 'vl-bad'], ['warn', 'vl-warn'], ['reset', 'vl-reset']].forEach(([key, cls]) => {
        if (!bar[key]) return;
        const from = y(base) - (base ? 2 : 0), to = y(base + bar[key]);
        out += '<rect class="' + cls + '" x="' + (x - barWidth / 2) + '" width="' + barWidth + '" y="' + Math.min(to, from - 1) + '" height="' + Math.max(1, from - to) + '"/>';
        base += bar[key];
      });
      const label = step.tick(bar.from, bars);
      if (label && x - lastTick > 46 && x < width - 14) { out += textAt(x, HEIGHT - 7, label, 'middle'); lastTick = x; }
      out += '<rect class="vl-hit" data-bar="' + i + '" x="' + (left + slot * i) + '" width="' + slot + '" y="0" height="' + (HEIGHT - foot) + '"/>';
    });
    svg.innerHTML = out;

    const tip = svg.parentNode.querySelector('.inc-tip');
    const hits = svg.querySelectorAll('.vl-hit');
    let at = -1;
    const mark = i => hits.forEach((hit, j) => hit.classList.toggle('is-on', j === i));
    const show = i => {
      at = i;
      mark(i);
      tip.textContent = step.label(bars[i].from) + ' · ' + barText(bars[i]);
      tip.hidden = false;
      tip.style.top = '4px';
      placeTip(tip, left + slot * (i + 0.5), width);
    };
    const open = i => openPeriod(step.opens, (bars[i].from + Math.min(bars[i].to, course.to)) / 2);
    const barOf = event => { const hit = event.target.closest('.vl-hit'); return hit ? Number(hit.dataset.bar) : -1; };
    svg.onpointermove = event => { const i = barOf(event); if (i >= 0) show(i); };
    svg.onpointerleave = () => { tip.hidden = true; mark(-1); };
    svg.onblur = svg.onpointerleave;
    svg.onclick = event => { const i = barOf(event); if (i >= 0) open(i); };
    svg.onkeydown = event => {
      const move = {ArrowRight: 1, ArrowLeft: -1}[event.key];
      if (move) {
        event.preventDefault();
        show(Math.max(0, Math.min(bars.length - 1, (at < 0 ? bars.length : at) + move)));
      } else if (event.key === 'Enter' && at >= 0) open(at);
    };
  }

  // --- Einzelne Werte ---

  function drawPoints(svg, data, interactive) {
    const points = data.points, groups = data.groups;
    if (!points.length) return;
    const width = svg.clientWidth;
    const values = points.map(p => p[1]);
    const low = Math.min(...values), high = Math.max(...values), span = high - low || Math.abs(high) * 0.1 || 1;
    // Messwerte, die nahe an 0 reichen (Leistung), stehen auf der Nulllinie; Zähler und Temperaturen nutzen die Höhe.
    const fromZero = !course.counter && low >= 0 && low < high * 0.3;
    const bottom = fromZero ? 0 : low - span * 0.1, top = high + span * 0.14;
    const digits = Math.max(0, Math.min(4, 1 - Math.floor(Math.log10(span / 2))));
    const labels = (fromZero ? [0, high / 2, high] : low === high ? [low] : [low, (low + high) / 2, high])
      .map(v => ({v, text: v.toLocaleString(window.ZA_NUMBER_FORMAT, {maximumFractionDigits: digits})}));
    const left = 16 + Math.max(...labels.map(l => l.text.length)) * 7.2, right = 14, foot = 26, head = 16;
    const first = points[0][0], last = points[points.length - 1][0];
    const pad = (last - first) * 0.01 || 60;
    const from = first - pad, to = last + pad;
    const x = ts => left + (ts - from) / (to - from) * (width - left - right);
    const y = v => head + (top - v) / (top - bottom) * (HEIGHT - foot - head);
    const timeAt = px => from + (px - left) / (width - left - right) * (to - from);
    const zone = (a, b, cls) => '<rect class="' + cls + '" x="' + a + '" width="' + Math.max(2, b - a) + '" y="6" height="' + (HEIGHT - foot - 6) + '"/>';
    const roleOf = p => p.length > 3 ? 'follow' : p.length > 2 ? groups[p[2]].role : '';
    const perPoint = (width - left - right) / points.length;

    let out = labels.map(l => lineAt('vl-grid', left, y(l.v), width - right, y(l.v)) + textAt(left - 8, y(l.v) + 4, l.text)).join('');
    out += lineAt('inc-axis', left, HEIGHT - foot, width - right, HEIGHT - foot);
    const ticks = width < 480 || !interactive ? 2 : 4;
    for (let i = 0; i <= ticks; i++) {
      const ts = first + (last - first) * i / ticks;
      out += textAt(x(ts), HEIGHT - 7, last - first > 86400 * 1.5 ? day(ts) : clock(ts), i === 0 ? 'start' : i === ticks ? 'end' : 'middle');
    }
    if (interactive && focus) out += zone(x(focus.from) - 12, x(focus.to) + 12, 'inc-zone');
    if (interactive && box) out += zone(x(Math.max(box[0], from)), x(Math.min(box[1], to)), 'vl-sel');
    out += '<path class="inc-line" d="M' + points.map(p => x(p[0]).toFixed(1) + ' ' + y(p[1]).toFixed(1)).join('L') + '"/>';
    // Falsche Werte zuletzt, damit kein Ring sie verdeckt.
    const order = [...points.filter(p => roleOf(p) !== 'bad'), ...points.filter(p => roleOf(p) === 'bad')];
    order.forEach(p => {
      const role = roleOf(p), px = +x(p[0]).toFixed(1), py = +y(p[1]).toFixed(1);
      if (role === 'bad') out += diamond(px, py, perPoint < 3 ? 5 : 7);
      else if (role === 'warn') out += circle('vl-dot is-warn', px, py, perPoint > 4 ? 6 : 4);
      else if (role === 'reset' || role === 'open' || (role === 'follow' && perPoint > 9)) {
        out += circle('inc-good', px, py, 3.5) + circle('inc-ring' + (role === 'open' ? '' : ' is-reset'), px, py, 8);
      } else if (perPoint > 9) out += circle('vl-dot', px, py, 2.5);
      if (interactive && selected.has(p[0])) out += circle('inc-ring is-sel', px, py, perPoint > 4 ? 11 : 7);
    });
    svg.innerHTML = out + '<g class="vl-over"></g>';

    const tip = svg.parentNode.querySelector('.inc-tip'), over = svg.querySelector('.vl-over');
    const marked = points.filter(p => p.length > 2);
    const near = (px, list) => list.reduce((best, p) => !best || Math.abs(x(p[0]) - px) < Math.abs(x(best[0]) - px) ? p : best, null);
    const show = p => {
      const px = x(p[0]), py = y(p[1]), role = roleOf(p);
      over.innerHTML = lineAt('vl-cur', px, 6, px, HEIGHT - foot);
      tip.textContent = day(p[0]) + ' ' + clock(p[0]) + ' · ' + valueLabel(p[1]) + (role ? ' · ' + ROLE_NAMES[role]() : '');
      tip.hidden = false;
      tip.style.top = (py < 70 ? py + 16 : py - 14 - tip.offsetHeight) + 'px';
      placeTip(tip, px, width);
    };
    const leave = () => { tip.hidden = true; over.innerHTML = ''; };
    const position = event => event.clientX - svg.getBoundingClientRect().left;
    svg.onpointerleave = leave;
    if (!interactive) { svg.onpointermove = event => show(near(position(event), points)); return; }

    let down = null;
    svg.onpointerdown = event => {
      if (event.button || (event.pointerType === 'touch' && !dragMode)) return;
      down = position(event);
      svg.setPointerCapture(event.pointerId);
    };
    svg.onpointermove = event => {
      const px = position(event);
      if (down != null && Math.abs(px - down) > 5) {
        over.innerHTML = zone(Math.max(left, Math.min(down, px)), Math.min(width - right, Math.max(down, px)), 'vl-sel');
        tip.hidden = true;
      } else show(near(px, points));
    };
    svg.onpointercancel = () => { down = null; leave(); };
    svg.onpointerleave = () => { if (down == null) leave(); };
    svg.onpointerup = event => {
      if (event.button) return;
      const px = position(event), start = down;
      down = null;
      if (start != null && Math.abs(px - start) > 5) {
        chooseRange(Math.max(from, timeAt(Math.min(start, px))), Math.min(to, timeAt(Math.max(start, px))));
        return;
      }
      const p = near(px, marked);
      if (p && Math.abs(x(p[0]) - px) < 24) pick(p[0]);
    };
    let at = marked.findIndex(p => data.groups[p[2]] === focus);  // nach Eingabe dort weitermachen
    svg.onblur = leave;
    svg.onkeydown = event => {
      const move = {ArrowRight: 1, ArrowLeft: -1}[event.key];
      if (move && marked.length) {
        event.preventDefault();
        at = Math.max(0, Math.min(marked.length - 1, (at < 0 ? marked.length : at) + move));
        show(marked[at]);
      } else if (event.key === 'Enter' && at >= 0) {
        pick(marked[at][0]);
        document.getElementById('vl-points').focus({preventScroll: true});
      }
    };
  }

  // --- Auswahl ---

  function clearSelection() {
    selected = new Map();
    focus = box = null;
    info = '';
    dragMode = false;
  }

  // Die Liste neu holen; Seite 0 ist die Seite mit dem gewählten Wert (cleanup_course.page_for).
  function reloadList(pickValue) {
    field('pick').value = pickValue;
    field('page').value = pickValue ? '0' : '1';
    scrollToRow = !!pickValue;
    field('page').dispatchEvent(new Event('change', {bubbles: true}));
  }

  function pick(ts) {
    const point = course.points.find(p => p[0] === ts && p.length > 2);
    if (!point) return;
    clearSelection();
    focus = course.groups[point[2]];
    const g = focus, sameDay = day(g.from) === day(g.to);
    const period = day(g.from) + ' ' + clock(g.from) + (g.n > 1 ? ' – ' + (sameDay ? '' : day(g.to) + ' ') + clock(g.to) : '');
    const change = g.before == null ? valueLabel(g.value) : number(g.before) + ' → ' + valueLabel(g.value);
    const range = field('range').value;
    info = '<p><strong>' + escapeHtml(g.label) + '</strong> · ' + escapeHtml(period + ' · ' + change) + '<br>' + escapeHtml(g.note) + '</p>'
      + '<button type="button" class="btn" data-take>' + escapeHtml(t.n('Diesen Wert auswählen', 'Diese {count} Werte auswählen', g.n, {count: int(g.n)})) + '</button>'
      + (range === 'week' || range === 'month' ? '<button type="button" class="btn" data-day>' + escapeHtml(t('Tag öffnen')) + '</button>' : '');
    render();
    reloadList(g.from + ':' + g.to + ':' + ts);
  }

  // Aufgezogener Bereich: nur falsche Werte und Ausreißer darin; Resets und richtige Werte bleiben unberührt.
  function chooseRange(from, to) {
    const hadPick = field('pick').value !== '';
    clearSelection();
    from = Math.max(from, course.points[0][0]);
    to = Math.min(to, course.points[course.points.length - 1][0]);
    box = [from, to];
    const hits = course.points.filter(p => p.length === 3 && p[0] >= from && p[0] <= to && isBad(course.groups[p[2]]));
    hits.forEach(p => selected.set(p[0], p[1]));
    const period = day(from) + ' ' + clock(from) + ' – ' + day(to) + ' ' + clock(to);
    info = '<p>' + (hits.length
      ? '<strong>' + escapeHtml(t.n('{count} auffälliger Wert ausgewählt', '{count} auffällige Werte ausgewählt', hits.length, {count: int(hits.length)})) + '</strong> · '
        + escapeHtml(period) + '<br>' + escapeHtml(course.counter ? t('Alle anderen Werte und Resets bleiben unberührt.') : t('Alle anderen Werte bleiben unberührt.'))
      : escapeHtml(t('In diesem Bereich gibt es keine auffälligen Werte.'))) + '</p>'
      + '<button type="button" class="btn" data-clear>' + escapeHtml(t('Auswahl aufheben')) + '</button>';
    render();
    if (hits.length) reloadList(hits[0][0] + ':' + hits[hits.length - 1][0] + ':' + hits[hits.length - 1][0]);
    else if (hadPick) reloadList('');
    else syncList();
  }

  function openPeriod(range, ts) {
    Alpine.$data(document.querySelector('.page')).rangeAnchorMs = ts * 1000;
    setRange(range);
  }

  const rowStamp = input => parseFloat(input.value);

  // Auswahl und Hervorhebung auf die gezeigte Seite übertragen; der Rest geht in die versteckten Felder.
  function syncList() {
    const shown = new Set();
    table.querySelectorAll('input[name=ts]').forEach(input => {
      const ts = rowStamp(input);
      shown.add(ts);
      if (selected.has(ts)) input.checked = true;
      input.closest('tr').classList.toggle('is-target', !!focus && ts >= focus.from && ts <= focus.to && course.points.some(p => p[0] === ts && p.length === 3));
    });
    pickedBox.replaceChildren(...[...selected].filter(([ts]) => !shown.has(ts)).map(([ts, value]) => {
      const input = document.createElement('input');
      input.type = 'hidden';
      input.name = 'ts';
      input.value = ts + ':' + value;
      return input;
    }));
    updateSelectedCount();
  }

  // Die gewählte Zeile ins Bild holen, den Verlauf dabei möglichst sichtbar lassen.
  function showRow() {
    const row = table.querySelector('tr.is-target');
    if (!row) return;
    const need = row.getBoundingClientRect().bottom - (window.innerHeight - 60);
    const spare = root.getBoundingClientRect().top - 70;
    if (need > 0) window.scrollBy({top: Math.min(need, Math.max(0, spare)), behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
  }

  // --- Aufbau ---

  function render() {
    if (!course) return;
    const lines = course.mode === 'points', bars = course.mode === 'bars';
    if (lines && !course.points.length) { root.hidden = true; return; }  // die Liste sagt schon, dass nichts da ist
    root.hidden = false;
    const selectable = lines && course.groups.some(isBad);
    let html = '<div class="vl-head"><p>' + headline() + '</p>' + (selectable
      ? '<button type="button" class="btn btn-sm" data-drag aria-pressed="' + dragMode + '">' + escapeHtml(dragMode ? t('Über den Verlauf ziehen …') : t('Bereich auswählen')) + '</button>' : '') + '</div>';
    if (course.many) {
      html += '<div class="vl-hint"><p><strong>' + escapeHtml(t('Das sieht nicht nach Messfehlern aus.')) + '</strong> '
        + escapeHtml(t('Bei so vielen Treffern passt die Ausreißer-Erkennung vermutlich nicht zu diesem Sensor.')) + '</p>'
        + '<a class="btn" href="' + escapeHtml(BASE + '/entities/' + encodeURIComponent(ENTITY_ID)) + '/config#outlier-threshold-btn">' + escapeHtml(t('Erkennung anpassen')) + '</a></div>';
    }
    if (bars) {
      const step = STEPS[course.step], sample = course.sample;
      const kinds = [['bad', 'vl-bad', t('Fehlwert oder Spitze')], ['warn', 'vl-warn', t('Ausreißer')], ['reset', 'vl-reset', t('Reset oder noch offen')]]
        .filter(([key]) => course.bars.some(bar => bar[key]));
      html += '<div class="vl-cols"><div><h3>' + escapeHtml(step.title()) + '</h3>'
        + plot('vl-bars', step.title() + '. ' + t('Pfeiltasten wählen einen Balken, Eingabe öffnet ihn.'), true)
        + '<div class="inc-key">' + kinds.map(([, cls, label]) => legend(square(cls), label)).join('') + '<span>' + escapeHtml(step.hint()) + '</span></div></div>';
      if (sample) {
        const title = sample.groups.some(g => g.role === 'bad')
          ? t('Letzter Fehlwert, {date}', {date: when(sample.at, {day: '2-digit', month: '2-digit', year: 'numeric'})})
          : t('Die letzten Treffer, {date}', {date: when(sample.at, {day: '2-digit', month: '2-digit', year: 'numeric'})});
        html += '<div><h3>' + escapeHtml(title) + '</h3>' + plot('vl-sample', title, false) + pointLegend(sample.groups) + '</div>';
      }
      html += '</div>';
    } else if (lines) {
      html += '<div class="vl-one">' + plot('vl-points', t('Verlauf der Werte. Pfeiltasten springen zu den auffälligen Werten, Eingabe zeigt sie in der Liste.'), true)
        + pointLegend(course.groups) + '</div>';
      if (course.groups.length) {
        html += '<div class="vl-info" role="status">' + (info || '<p class="hint">' + escapeHtml(selectable
          ? t('Einen markierten Wert anklicken zeigt ihn in der Liste. Einen Bereich aufziehen wählt die auffälligen Werte darin aus.')
          : t('Einen markierten Wert anklicken zeigt ihn in der Liste.')) + '</p>') + '</div>';
      }
    }
    root.innerHTML = html;
    draw();
  }

  function draw() {
    if (!course || !root.offsetWidth) return;
    const bars = document.getElementById('vl-bars'), sample = document.getElementById('vl-sample'), points = document.getElementById('vl-points');
    if (bars) drawBars(bars);
    if (sample) drawPoints(sample, course.sample, false);
    if (points) {
      points.style.touchAction = dragMode ? 'none' : 'pan-y';
      drawPoints(points, course, true);
    }
  }

  async function load() {
    const mine = ++request;
    if (!course) {
      root.hidden = false;
      root.innerHTML = '<p class="vl-wait">' + escapeHtml(t('Verlauf wird geladen …')) + '</p>';
    }
    root.setAttribute('aria-busy', 'true');
    const query = new URLSearchParams({filter: filterField.value, range: field('range').value, offset: field('offset').value});
    try {
      const response = await fetch(BASE + '/entities/' + encodeURIComponent(ENTITY_ID) + '/rows/course?' + query);
      if (!response.ok) throw new Error(String(response.status));
      const answer = await response.json();
      if (mine !== request) return;
      course = answer;
      root.hidden = !course;
      if (!course) { root.replaceChildren(); return; }
      render();
      const again = pendingPick;
      pendingPick = null;
      if (again != null && course.mode === 'points') pick(again);
    } catch (error) {
      if (mine !== request) return;
      course = null;
      root.innerHTML = '<div class="vl-head"><p>' + escapeHtml(t('Der Verlauf konnte nicht geladen werden.')) + '</p><button type="button" class="btn btn-sm" data-retry>'
        + escapeHtml(t('Erneut versuchen')) + '</button></div>';
    } finally {
      if (mine === request) root.removeAttribute('aria-busy');
    }
  }

  // --- Ereignisse ---

  root.addEventListener('click', event => {
    const on = name => event.target.closest('[data-' + name + ']');
    if (on('drag')) { dragMode = !dragMode; render(); root.querySelector('[data-drag]').focus(); }
    else if (on('take')) {
      const index = course.groups.indexOf(focus);
      course.points.forEach(p => { if (p.length === 3 && p[2] === index) selected.set(p[0], p[1]); });
      draw();
      syncList();
    } else if (on('day')) { pendingPick = focus.from; openPeriod('day', focus.from); }
    else if (on('clear')) { clearSelection(); render(); reloadList(''); }
    else if (on('retry')) load();
  });

  // Vor htmx (Capture): ein anderer Zeitraum oder Filter hat mit der bisherigen Wahl nichts mehr zu tun.
  document.addEventListener('change', event => {
    if (['range-field', 'offset-field', 'rows-filter-input'].includes(event.target.id)) field('pick').value = '';
  }, true);

  // Häkchen in der Liste zurückgenommen: auch im Verlauf nicht mehr gewählt.
  table.addEventListener('change', () => {
    let changed = false;
    table.querySelectorAll('input[name=ts]').forEach(input => { if (!input.checked && selected.delete(rowStamp(input))) changed = true; });
    if (changed) draw();
  });

  document.body.addEventListener('htmx:afterSwap', event => {
    if (!event.target || event.target.id !== 'rows-table') return;
    const bar = table.querySelector('.rows-actionbar[data-generation]');
    if (!bar) return;  // Vorschau einer Sammelaktion
    field('page').value = bar.dataset.page;
    const key = [filterField.value, field('range').value, field('offset').value, bar.dataset.generation].join('|');
    if (key !== loadedKey) {
      loadedKey = key;
      clearSelection();
      pickedBox.replaceChildren();
      updateSelectedCount();
      if (FILTERS.includes(filterField.value)) load();
      else { request += 1; course = null; root.hidden = true; root.removeAttribute('aria-busy'); }
    } else {
      syncList();
      if (scrollToRow) showRow();
      scrollToRow = false;
    }
  });

  // Breite geändert oder Reiter wieder sichtbar.
  let width = 0;
  new ResizeObserver(() => {
    if (root.offsetWidth && root.offsetWidth !== width) { width = root.offsetWidth; draw(); }
  }).observe(root);
  if (document.fonts) document.fonts.ready.then(draw);
})();
