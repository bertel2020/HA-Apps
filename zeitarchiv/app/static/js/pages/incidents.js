// Auffällige Werte: Filter, Aufklappen (Einzelansicht per htmx) und der Verlauf des aufgeklappten Ereignisses.
// Alle Texte kommen fertig übersetzt aus der Seite bzw. aus data-chart.
(function () {
  const root = document.getElementById('incidents');
  if (!root) return;
  const HEIGHT = 250;
  let filter = root.dataset.filterStart;

  function shown(kind) { return kind === filter || (filter === 'open' && (kind === 'bad' || kind === 'ask')); }

  function applyFilter() {
    if (root.querySelector('.inc-measure')) return;  // ein längerer Zeitraum wird noch gemessen
    // „Erledigt“ gibt es nur, solange etwas erledigt ist
    if (!root.querySelector('[data-filter="' + filter + '"]')) filter = 'open';
    let visible = 0;
    root.querySelectorAll('.inc-item').forEach(function (item) {
      item.hidden = !shown(item.dataset.kind);
      if (!item.hidden) visible += 1;
    });
    root.querySelectorAll('[data-filter]').forEach(function (button) {
      const active = button.dataset.filter === filter;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    root.querySelector('.inc-empty').hidden = visible > 0;
    drawAll();
  }

  function setOpen(head, open) {
    const body = document.getElementById(head.getAttribute('aria-controls'));
    head.setAttribute('aria-expanded', String(open));
    body.hidden = !open;
    if (open && !head.dataset.loaded) {
      head.dataset.loaded = '1';
      htmx.trigger(head, 'inc-load');
    } else if (open) {
      drawAll();
    }
  }

  function showError(head) {
    const body = document.getElementById(head.getAttribute('aria-controls'));
    body.replaceChildren(document.getElementById('inc-error').content.cloneNode(true));
    delete head.dataset.loaded;
  }

  root.addEventListener('change', function (event) {
    if (!event.target.matches('[data-period]')) return;
    window.location.href = root.dataset.url + '?days=' + event.target.value + '&filter=' + encodeURIComponent(filter);
  });
  root.addEventListener('click', function (event) {
    const chip = event.target.closest('[data-filter]');
    if (chip) { filter = chip.dataset.filter; applyFilter(); return; }
    const retry = event.target.closest('[data-retry]');
    if (retry) { setOpen(retry.closest('.inc-item').querySelector('.inc-head'), true); return; }
    const jump = event.target.closest('[data-jump-ts]');
    if (jump) {
      CounterJump.open({
        entity: jump.dataset.entity, ts: jump.dataset.jumpTs, until: jump.dataset.jumpUntil, name: jump.dataset.name, trigger: jump,
        done: function (entry) {
          filter = 'done';  // dort steht der Fall jetzt, aufgeklappt
          htmx.ajax('POST', root.dataset.url + '/ausgeglichen', {
            source: root, target: root, swap: 'innerHTML', values: { entity_id: jump.dataset.entity, ts: entry.ts },
          });
        },
      });
      return;
    }
    const head = event.target.closest('.inc-head');
    if (head) setOpen(head, head.getAttribute('aria-expanded') !== 'true');
  });
  ['htmx:responseError', 'htmx:sendError', 'htmx:timeout'].forEach(function (name) {
    root.addEventListener(name, function (event) {
      if (event.target.classList.contains('inc-head')) showError(event.target);
      if (event.target === root) window.location.reload();  // ausgeglichen, nur die neue Liste fehlt
      const measuring = event.target;
      if (measuring.classList.contains('inc-measure')) setTimeout(function () { htmx.trigger(measuring, 'inc-again'); }, 5000);
    });
  });
  root.addEventListener('htmx:afterSettle', function (event) {
    if (event.target !== root) { drawAll(); return; }
    if (root.querySelector('.inc-measure')) return;
    applyFilter();
    const opened = root.querySelector('.inc-head[data-open]');
    if (opened && !opened.closest('.inc-item').hidden) setOpen(opened, true);
    const notice = root.querySelector('.inc-notice');
    if (notice) notice.focus({ preventScroll: true });  // der gedrückte Knopf ist weg, der Fokus soll nicht verloren gehen
  });

  // --- Verlauf ---

  function drawAll() {
    root.querySelectorAll('.inc-plot').forEach(function (plot) { if (plot.offsetWidth) draw(plot); });
  }

  function mean(values) { return values.reduce(function (sum, v) { return sum + v; }, 0) / values.length; }

  function draw(plot) {
    const svg = plot.querySelector('svg');
    const chart = JSON.parse(plot.dataset.chart);
    const points = chart.points;
    if (!points.length) { plot.hidden = true; return; }
    plot.classList.toggle('is-done', chart.done);
    const width = svg.clientWidth;
    const plain = points.filter(function (p) { return p.role !== 'bad'; });
    const base = plain.length ? plain : points;
    const values = base.map(function (p) { return p.value; });
    const low = Math.min.apply(null, values);
    const high = Math.max.apply(null, values);
    const span = high - low || Math.abs(high) * 0.02 || 1;
    const bottom = low - span * 0.45;
    const top = high + span * 0.45;
    const last = points[points.length - 1];
    // Der letzte Wert steht rechts neben der Linie und braucht seinen Platz auch am Handy („11.843,07 kWh“).
    const left = 14, right = Math.min(width * 0.45, 24 + last.label.length * 7), head = 34, foot = 26;
    const start = points[0].ts;
    const duration = last.ts - start || 1;
    const x = function (ts) { return left + 6 + (ts - start) / duration * (width - left - right - 6); };
    const y = function (v) {
      if (v > top) return head - 14;
      if (v < bottom) return HEIGHT - foot - 8;
      return head + (top - v) / (top - bottom) * (HEIGHT - head - foot - 20);
    };
    const path = function (list) { return 'M' + list.map(function (p) { return p[0].toFixed(1) + ' ' + p[1].toFixed(1); }).join('L'); };
    const text = function (px, py, label, attributes) {
      return '<text x="' + px.toFixed(1) + '" y="' + py.toFixed(1) + '" ' + (attributes || '') + '>' + escapeHtml(label) + '</text>';
    };
    let out = '';

    const bad = points.filter(function (p) { return p.role === 'bad'; });
    if (bad.length && plain.length) {
      // Erwartet: Zähler zwischen den richtigen Nachbarn weitergeführt, Messwerte um ihre Mitte
      const half = span * (chart.counter ? 0.16 : 0.8);
      const middle = mean(values);
      const course = chart.counter ? plain.map(function (p) { return [p.ts, p.value]; }) : [[start, middle], [last.ts, middle]];
      const edge = function (sign) { return course.map(function (c) { return [x(c[0]), y(Math.max(bottom, Math.min(top, c[1] + sign * half)))]; }); };
      out += '<path class="inc-band" d="' + path(edge(1).concat(edge(-1).reverse())) + 'Z"/>';
    }
    const runs = [];
    points.forEach(function (p, i) {
      const type = p.role === 'bad';
      if (!i || type !== runs[runs.length - 1].bad) runs.push({ bad: type, points: [] });
      runs[runs.length - 1].points.push(p);
    });
    const good = runs.filter(function (run) { return !run.bad; });
    runs.filter(function (run) { return run.bad; }).forEach(function (run) {
      const from = x(run.points[0].ts) - 10, to = x(run.points[run.points.length - 1].ts) + 10;
      // Zu dicht für einzelne Rauten: ein durchgehender Balken
      run.solid = run.points.length > 1 && (to - from - 20) / (run.points.length - 1) < 13;
      if (run.solid) out += '<path class="inc-solid" d="' + path(run.points.map(function (p) { return [x(p.ts), y(p.value)]; })) + '"/>';
      run.points.forEach(function (p) { p.solid = run.solid; });
      out += '<rect class="inc-zone" x="' + from + '" y="8" width="' + (to - from) + '" height="' + (HEIGHT - foot - 8) + '" rx="4"/>';
    });
    out += '<line class="inc-axis" x1="' + left + '" x2="' + (width - right + 8) + '" y1="' + (HEIGHT - foot) + '" y2="' + (HEIGHT - foot) + '"/>';
    good.forEach(function (run, i) {
      out += '<path class="inc-line" d="' + path(run.points.map(function (p) { return [x(p.ts), y(p.value)]; })) + '"/>';
      if (!i) return;
      const previous = good[i - 1].points[good[i - 1].points.length - 1];
      out += '<path class="inc-line is-bridge" d="' + path([[x(previous.ts), y(previous.value)], [x(run.points[0].ts), y(run.points[0].value)]]) + '"/>';
    });
    const dense = points.length > 70;
    points.forEach(function (p) {
      const px = x(p.ts), py = y(p.value);
      if (p.role === 'bad') {
        if (!p.solid) out += '<path class="inc-bad" d="M' + px + ' ' + (py - 7) + 'l7 7l-7 7l-7 -7Z"/>';
        return;
      }
      if (!dense || p.role !== 'good') out += '<circle class="inc-good" cx="' + px + '" cy="' + py + '" r="4"/>';
      if (p.role !== 'good') out += '<circle class="inc-ring" cx="' + px + '" cy="' + py + '" r="9"/>';
    });

    // Beschriftet werden nur der letzte falsche bzw. gemeinte Wert und der letzte Wert überhaupt.
    const named = bad.length ? bad[bad.length - 1] : points.filter(function (p) { return p.role === 'mark'; }).pop();
    if (named) {
      const px = x(named.ts), py = y(named.value);
      const arrow = named.value > top ? '↑ ' : named.value < bottom ? '↓ ' : '';
      const label = bad.length ? arrow + named.label : named.note;
      const flip = px + 16 + label.length * 7.5 > width - right;
      const before = points[points.indexOf(named) - 1];
      // Nach links gespiegelt stünde die Beschriftung auf den falschen Werten davor: dann über sie, am oberen Rand darunter.
      const reach = px - 16 - label.length * 7.5;
      const covers = flip && bad.some(function (p) { return p !== named && x(p.ts) + 7 > reach && Math.abs(y(p.value) - py) < 14; });
      const beside = covers ? (py < 40 ? py + 24 : py - 14) : py + 5;
      // Über oder unter dem Punkt: Läuft die Linie dort durch die Beschriftung, kommt sie auf die andere Seite.
      const above = py - 14, below = py + 22;
      // Am Handy ist links vom Punkt oft kein Platz für den ganzen Text: Er beginnt dann am Rand und steht über dem Punkt.
      const end = bad.length ? px - 16 : Math.max(px - 16, label.length * 7.5 + 4);
      const from = flip ? end - label.length * 7.5 : px + 16, to = flip ? end : px + 16 + label.length * 7.5;
      const crossed = function (textY) {
        return points.some(function (p, i) {
          if (!i) return false;
          const q = points[i - 1], x1 = x(q.ts), x2 = x(p.ts), y1 = y(q.value), y2 = y(p.value);
          const a = Math.max(from, x1), b = Math.min(to, x2);
          if (a > b) return false;
          const at = function (v) { return x2 === x1 ? y2 : y1 + (y2 - y1) * (v - x1) / (x2 - x1); };
          return Math.min(at(a), at(b)) < textY + 6 && Math.max(at(a), at(b)) > textY - 14;
        });
      };
      const usual = before && before.value > named.value ? below : above, other = usual === above ? below : above;
      const labelY = bad.length ? beside : crossed(usual) && !crossed(other) ? other : usual;
      out += text(flip ? end : px + 16, labelY, label, 'class="inc-value" text-anchor="' + (flip ? 'end' : 'start') + '"');
    }
    if (last !== named) out += text(x(last.ts) + 12, y(last.value) + 5, last.label);
    const middle = points[Math.round((points.length - 1) / 2)];
    out += text(left, HEIGHT - 6, points[0].time, 'text-anchor="start"');
    if (width >= 480) out += text(x(middle.ts), HEIGHT - 6, middle.time, 'text-anchor="middle"');
    out += text(width - right + 8, HEIGHT - 6, last.time, 'text-anchor="end"');
    svg.innerHTML = out;

    const tip = plot.querySelector('.inc-tip');
    svg.onpointermove = svg.onpointerdown = function (event) {
      const at = event.clientX - svg.getBoundingClientRect().left;
      const near = points.reduce(function (best, p) { return Math.abs(x(p.ts) - at) < Math.abs(x(best.ts) - at) ? p : best; });
      tip.textContent = near.time + ' · ' + near.label + ' · ' + near.note;
      tip.hidden = false;
      const py = y(near.value);
      tip.style.top = (py < 90 ? py + 16 : py - 16 - tip.offsetHeight) + 'px';
      tip.style.left = Math.max(0, Math.min(x(near.ts) - tip.offsetWidth / 2, width - tip.offsetWidth)) + 'px';
    };
    svg.onpointerleave = function () { tip.hidden = true; };
  }

  let resizeTimer = null;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(drawAll, 100);
  });
  if (document.fonts) document.fonts.ready.then(drawAll);
})();
