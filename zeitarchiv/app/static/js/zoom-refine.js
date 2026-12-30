// Nachladen beim Zoom (Roadmap 1.100): reine Hilfsfunktionen, ohne DOM und ohne ECharts, damit sie unter node
// getestet werden können. Was wo gezeichnet wird, wissen nur die Seiten (host).
(function (root) {
  'use strict';

  // Größtes Fenster, das der Server als Rohwerte liefert (limits.py: MAX_RAW_WINDOW_SECONDS).
  const MAX_WINDOW_SECONDS = 8 * 86400;
  // Das angefragte Fenster ist der gezeigte Ausschnitt plus die Hälfte seiner Spanne zu jeder Seite, damit ein
  // leichtes Verschieben ohne neue Anfrage auskommt; es wird auf ein Zwanzigstel der Spanne gerundet, damit
  // gleiche Ausschnitte denselben Cache-Schlüssel ergeben.
  const GRID = 20;

  // Fenster [from, to) in Unix-Sekunden für den Server, oder null, wenn kein Ausschnitt gewählt ist oder er
  // größer ist als maxSeconds (Rohwerte-Grenze). visible = {start, end} in ms; axisMin/axisMax = Grenzen der x-Achse in ms.
  function requestWindow(visible, axisMin, axisMax, maxSeconds = MAX_WINDOW_SECONDS) {
    if (!visible || axisMin == null || axisMax == null) return null;
    const span = visible.end - visible.start;
    if (!(span > 0)) return null;
    const step = span / GRID;
    // Erst auf die Achse klemmen, dann nach außen runden, dann noch einmal klemmen (die Rundung schiebt über den Rand).
    const a = Math.max(axisMin, Math.floor(Math.max(axisMin, visible.start - span / 2) / step) * step);
    const b = Math.min(axisMax, Math.ceil(Math.min(axisMax, visible.end + span / 2) / step) * step);
    // Das Ende ist beim Server ausgeschlossen: eine Sekunde mehr, damit ein Wert genau auf dem Rand dazugehört.
    const from = Math.floor(a / 1000);
    const to = Math.ceil(b / 1000) + 1;
    if (to - from > maxSeconds || to <= from) return null;
    return {from, to};
  }

  // Lohnt es sich, für diesen Ausschnitt feiner nachzuladen? Ja, wenn ein Bucket der gezeigten Daten breiter als
  // zwei Bildpunkte ist. bucketSeconds: Auflösung der geladenen Daten (null = zu wenige Punkte, dann nichts zu tun).
  function needsRefine(bucketSeconds, visibleSpanMs, widthPx) {
    if (!(bucketSeconds > 0) || !(visibleSpanMs > 0) || !(widthPx > 0)) return false;
    return bucketSeconds * 1000 > 2 * visibleSpanMs / widthPx;
  }

  // Grobe Punkte außerhalb von [fromMs, toMs) bleiben, im Fenster stehen die feinen Zeilen (mapRow macht aus
  // einer Zeile des Servers einen Datenpunkt des Charts). Endete die Reihe vor holdEndMs (Haltelinie bis zum
  // Fensterende, wie beim ersten Zeichnen), wird der letzte Wert dorthin gehalten.
  function merge(coarse, fineRows, fromMs, toMs, holdEndMs, mapRow) {
    const out = coarse.filter(d => d[0] < fromMs || d[0] >= toMs);
    for (const row of fineRows) {
      const point = mapRow(row);
      if (point) out.push(point);
    }
    out.sort((p, q) => p[0] - q[0]);
    if (holdEndMs != null && out.length && out[out.length - 1][0] < holdEndMs) {
      const last = out[out.length - 1];
      out.push([holdEndMs, last[1], last[2], last[3], last[4], last[5]]);
    }
    return out;
  }

  // Kleiner LRU-Cache für Antworten je Fenster.
  function createCache(max) {
    const map = new Map();
    return {
      get(key) {
        if (!map.has(key)) return undefined;
        const value = map.get(key);
        map.delete(key);
        map.set(key, value);
        return value;
      },
      set(key, value) {
        map.delete(key);
        map.set(key, value);
        while (map.size > max) map.delete(map.keys().next().value);
      },
      get size() { return map.size; },
    };
  }

  // Der Ablauf hinter beiden Steuerungen unten: Entprellen, höchstens eine Anfrage zugleich, Cache und Fehlersperre.
  //
  // host: ctx() aktueller Kontext oder null; ein neuer (neues Zeichnen) macht laufende Anfragen ungültig.
  //       fetchWindow(params, signal) -> Promise der geparsten Antwort von /api/query-multi (wirft bei Fehlern);
  //       incomplete: ein Teil der Serien wurde nicht geladen (series-loader.js). setState(state).
  // plan(ctx) -> {idle: Zustand} (nichts zu laden) oder {parts: [{key, params}], …}, restore(ctx) setzt die groben Daten
  // wieder ein, apply(ctx, answers, job) die feinen; answers in der Reihenfolge von parts.
  function createRunner(host, options, {plan, restore, apply}) {
    const delay = options && options.delayMs != null ? options.delayMs : 300;
    const failureHoldMs = options && options.failureHoldMs != null ? options.failureHoldMs : 30000;
    let timer = null;
    let abort = null;
    let busy = false;
    let pending = false;
    let cache = null;
    let failed = null;

    async function fetchPart(part, signal) {
      const known = cache.get(part.key);
      if (known) return known;
      const data = await host.fetchWindow(part.params, signal);
      // Fehlt ein Teil der Serien, holt der nächste Zoomschritt ihn neu.
      if (!data.incomplete && cache) cache.set(part.key, data);
      return data;
    }

    async function run() {
      const ctx = host.ctx();
      if (!ctx) return;
      // Höchstens eine Anfrage zugleich; was währenddessen gezoomt wird, kommt danach in einem Zug.
      if (busy) { pending = true; return; }
      const job = plan(ctx);
      if (!job.parts) {
        restore(ctx);
        host.setState(job.idle);
        return;
      }
      const key = job.parts.map(part => part.key).join('|');
      if (failed && failed.key === key && Date.now() < failed.until) { host.setState('error'); return; }
      cache = cache || createCache(8);
      let answers = job.parts.map(part => cache.get(part.key));
      if (answers.some(answer => !answer)) {
        busy = true;
        host.setState('loading');
        abort = typeof AbortController !== 'undefined' ? new AbortController() : null;
        try {
          const signal = abort ? abort.signal : undefined;
          answers = await Promise.all(job.parts.map(part => fetchPart(part, signal)));
        } catch (error) {
          if (error && error.name === 'AbortError') return;
          if (ctx === host.ctx()) {
            failed = {key, until: Date.now() + failureHoldMs};
            host.setState('error');
          }
          return;
        } finally {
          busy = false;
          abort = null;
          if (pending && ctx === host.ctx()) { pending = false; schedule(); }
        }
      }
      // Inzwischen neu gezeichnet oder neu geladen: die Antwort gehört zum alten Chart.
      if (ctx !== host.ctx()) return;
      apply(ctx, answers, job);
    }

    function schedule() {
      if (!host.ctx()) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => { timer = null; run(); }, delay);
    }

    return {
      schedule,
      // Neu gezeichnet: Entprellung, laufende Anfrage und Wartendes verwerfen (der Cache bleibt, siehe reset()).
      cancel() {
        if (timer) { clearTimeout(timer); timer = null; }
        if (abort) { abort.abort(); abort = null; }
        pending = false;
      },
      // Neue Daten geladen: nachgeladene Fenster und gemerkte Fehler gehören zu den alten.
      reset() { cache = null; failed = null; },
      run,
    };
  }

  const byEntity = data => new Map((data.series || []).map(x => [x.entity_id, x]));

  // „Zoom → feinere Werte holen → in die Serien einsetzen“ für Linien, als Rohwerte. Die Seite liefert über `host` nur, was
  // sie weiß; das Zusammensetzen der Daten steht hier und ist unter node getestet.
  //
  // host wie in createRunner(), dazu:
  // host.ctx()          {series: [...], windowEnd}. Je Serie: {id, entityId, coarse, bucketSeconds, mapRow, refined}.
  // host.visible()      gezeigter Ausschnitt {start, end} in ms oder null (kein Zoom)
  // host.axis()         [min, max] der x-Achse in ms
  // host.width()        Breite der Zeichenfläche in Pixeln
  // host.setData(updates, refined)    updates = [{series, data}]; refined = irgendeine Serie zeigt Rohwerte
  // host.setState(state)              '' | 'loading' | 'raw' | 'thinned' | 'toolarge' | 'error' | 'limit'
  function createController(host, options) {
    function restore(ctx) {
      const updates = [];
      for (const x of ctx.series) {
        if (!x.refined) continue;
        x.refined = false;
        updates.push({series: x, data: x.coarse});
      }
      if (updates.length) host.setData(updates, false);
    }

    function plan(ctx) {
      const visible = host.visible();
      const width = host.width();
      const span = visible ? visible.end - visible.start : 0;
      const wanted = visible ? ctx.series.filter(x => needsRefine(x.bucketSeconds, span, width)) : [];
      const axis = host.axis();
      const win = wanted.length ? requestWindow(visible, axis[0], axis[1]) : null;
      // Kein Ausschnitt, nichts zu verfeinern oder Ausschnitt über der Rohwerte-Grenze: grobe Daten zurück.
      if (!win) return {idle: visible && wanted.length ? 'toolarge' : ''};
      const ids = wanted.map(x => x.entityId).join(',');
      return {
        win,
        parts: [{
          key: `${ids}|${win.from}|${win.to}|${width}`,
          params: {entity_ids: ids, raw: 'true', from_ts: String(win.from), to_ts: String(win.to), px: String(width)},
        }],
      };
    }

    function apply(ctx, [data], {win}) {
      const rows = byEntity(data);
      const updates = [];
      let anyRaw = false, anyThinned = false, anyLimit = false;
      for (const x of ctx.series) {
        const entry = rows.get(x.entityId);
        if (entry && entry.limit_exceeded) anyLimit = true;
        if (!entry || entry.limit_exceeded) {
          // Nicht der feine Stand eines früheren Ausschnitts: sonst wäre die Serie uneinheitlich dicht.
          if (x.refined) { x.refined = false; updates.push({series: x, data: x.coarse}); }
          continue;
        }
        const merged = merge(
          x.coarse, entry.points || [], win.from * 1000, win.to * 1000,
          ctx.windowEnd != null ? ctx.windowEnd * 1000 : null, x.mapRow,
        );
        x.refined = true;
        anyRaw = true;
        if (entry.thinned) anyThinned = true;
        updates.push({series: x, data: merged});
      }
      if (updates.length) host.setData(updates, ctx.series.some(x => x.refined));
      host.setState(data.incomplete ? 'error' : anyLimit ? 'limit' : (anyThinned ? 'thinned' : (anyRaw ? 'raw' : '')));
    }

    return createRunner(host, options, {plan, restore, apply});
  }

  const DAY = 86400;

  // Dasselbe für die Balken eines Charts mit Bereichen: kürzere Abschnitte, je weiter hineingezoomt ist
  // (ChartAreas.barStep()). Rohwerte helfen hier nicht, ein Balken braucht einen Zeitabschnitt.
  //
  // Ersetzt werden nur ganze Balken: Das Fenster wächst bis an die Ränder aller, die es berührt. Sonst stünde neben den feinen
  // ein Balken, der einen Teil ihrer Werte noch einmal enthält. Mitglieder eines Stapels wechseln nur gemeinsam; fehlt eins,
  // bleibt der ganze Stapel grob.
  //
  // host wie in createRunner(), dazu visible() und axis() wie oben und:
  // host.ctx()          {bars: [...], windowStart, periodEnd} in Sekunden. Je Serie: {id, entityId, coarse: Punkte, step,
  //                     origin, stackKey, factor: Umrechnung der Einheit}
  // host.small()        schmale Zeichenfläche: Stunden erst bei kürzeren Ausschnitten
  // host.setBars(points, step)        points: Map id -> Punkte aller Serien, step: Sekunden der feinen Balken oder null
  // host.setState(state)              '' | 'loading' | 'bars' | 'error' | 'limit'
  function createBarController(host, options) {
    const areas = () => root.ChartAreas;
    let refined = false;

    function restore(ctx) {
      if (refined) host.setBars(new Map(ctx.bars.map(x => [x.id, x.coarse])), null);
      refined = false;
    }

    function plan(ctx) {
      const {barStep, wholeBars, stepSeconds, stepOf} = areas();
      const visible = host.visible();
      const span = visible ? visible.end - visible.start : 0;
      const wanted = visible ? ctx.bars.filter(x => barStep(span, x.step, host.small())) : [];
      const axis = host.axis();
      const shown = wanted.length ? requestWindow(visible, axis[0], axis[1], Infinity) : null;
      if (!shown) return {idle: ''};
      const step = barStep(span, wanted[0].step, host.small());
      const limit = [ctx.windowStart, ctx.periodEnd];
      const outer = wholeBars(wanted.map(x => ({points: x.coarse, step: x.step, origin: x.origin})), shown, limit);
      const windows = [{step, win: outer}];
      // Monats- und Jahresbalken: Ein ganzer Monat in Minuten wären 44.640 Balken je Serie. Der Rest des Balkens kommt in Tagen.
      if (step < DAY && wanted.some(x => stepSeconds(x.step) > DAY)) {
        const days = [{points: [{ts: shown.from}, {ts: shown.to - 1}], step: stepOf(DAY), origin: ctx.windowStart}];
        windows.splice(0, 1, {step: DAY, win: outer}, {step, win: wholeBars(days, shown, outer.from < outer.to ? [outer.from, outer.to] : limit)});
      }
      const ids = wanted.map(x => x.entityId).join(',');
      return {
        step, windows, wanted: new Set(wanted),
        parts: windows.map(({step: bucket, win}) => ({
          key: `${ids}|${bucket}|${win.from}|${win.to}`,
          params: {entity_ids: ids, bucket: String(bucket), from_ts: String(win.from), to_ts: String(win.to)},
        })),
      };
    }

    function apply(ctx, answers, job) {
      const {replaceBars, stepOf} = areas();
      const rows = answers.map(byEntity);
      let anyLimit = false, anyMissing = answers.some(data => data.incomplete), anyFine = false;
      // Punkte einer Serie mit den feinen Abschnitten, null = sie sind nicht vollständig da.
      const finer = x => {
        if (!job.wanted.has(x)) return x.coarse;
        let points = x.coarse;
        for (let i = 0; i < job.windows.length; i++) {
          const entry = rows[i].get(x.entityId);
          if (!entry) { anyMissing = true; return null; }
          if (entry.limit_exceeded) { anyLimit = true; return null; }
          const step = stepOf(job.windows[i].step);
          const fine = (entry.points || []).map(p => ({...p, step, value: Number.isFinite(p.value) ? p.value * (x.factor || 1) : null}));
          points = replaceBars({points, step: x.step, origin: x.origin}, fine, job.windows[i].win);
        }
        return points;
      };
      const groups = new Map();
      for (const x of ctx.bars) {
        const key = x.stackKey == null ? x : x.stackKey;
        groups.set(key, [...(groups.get(key) || []), x]);
      }
      const next = new Map();
      for (const members of groups.values()) {
        const points = members.map(finer);
        const whole = points.every(Boolean);
        if (whole && members.some(x => job.wanted.has(x))) anyFine = true;
        members.forEach((x, i) => next.set(x.id, whole ? points[i] : x.coarse));
      }
      if (anyFine || refined) host.setBars(next, anyFine ? job.step : null);
      refined = anyFine;
      host.setState(anyMissing ? 'error' : anyLimit ? 'limit' : (anyFine ? 'bars' : ''));
    }

    const runner = createRunner(host, options, {plan, restore, apply});
    // Neu gezeichnet: Die Seite hat die groben Balken schon eingesetzt.
    return {...runner, cancel() { refined = false; runner.cancel(); }};
  }

  const api = {MAX_WINDOW_SECONDS, requestWindow, needsRefine, merge, createCache, createController, createBarController};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.ZoomRefine = api;
})(typeof window !== 'undefined' ? window : globalThis);
