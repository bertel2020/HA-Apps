// Nachladen beim Zoom (Roadmap 1.100): reine Hilfsfunktionen, ohne DOM und ohne ECharts, damit sie unter node
// getestet werden können. Der Ablauf (Entprellen, Anfrage, Anwenden) steht in pages/chart_editor.js.
(function (root) {
  'use strict';

  // Größtes Fenster, das der Server als Rohwerte liefert (limits.py: MAX_RAW_WINDOW_SECONDS).
  const MAX_WINDOW_SECONDS = 8 * 86400;
  // Das angefragte Fenster ist der gezeigte Ausschnitt plus die Hälfte seiner Spanne zu jeder Seite, damit ein
  // leichtes Verschieben ohne neue Anfrage auskommt; es wird auf ein Zwanzigstel der Spanne gerundet, damit
  // gleiche Ausschnitte denselben Cache-Schlüssel ergeben.
  const GRID = 20;

  // Fenster [from, to) in Unix-Sekunden für den Server, oder null, wenn kein Ausschnitt gewählt ist oder er
  // größer ist als die Rohwerte-Grenze. visible = {start, end} in ms; axisMin/axisMax = Grenzen der x-Achse in ms.
  function requestWindow(visible, axisMin, axisMax) {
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
    if (to - from > MAX_WINDOW_SECONDS || to <= from) return null;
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

  // Der Ablauf „Zoom → feinere Werte holen → in die Serien einsetzen“ für Seiten mit einer einfachen Serienstruktur
  // (Entitätsseite). Die Seite liefert über `host` nur, was sie weiß; Entprellen, höchstens eine Anfrage zugleich,
  // Cache, Fehlersperre und das Zusammensetzen der Daten stehen hier und sind unter node getestet.
  //
  // host.ctx()          aktueller Kontext {series: [...], windowEnd} oder null; ein neuer Kontext (neues Zeichnen) macht
  //                     laufende Anfragen ungültig. Je Serie: {id, entityId, coarse, bucketSeconds, mapRow, refined}.
  // host.visible()      gezeigter Ausschnitt {start, end} in ms oder null (kein Zoom)
  // host.axis()         [min, max] der x-Achse in ms
  // host.width()        Breite der Zeichenfläche in Pixeln
  // host.fetchWindow(params, signal)  -> Promise der geparsten Antwort von /api/query-multi (wirft bei Fehlern);
  //                     incomplete: ein Teil der Serien wurde nicht geladen (series-loader.js)
  // host.setData(updates, refined)    updates = [{series, data}]; refined = irgendeine Serie zeigt Rohwerte
  // host.setState(state)              '' | 'loading' | 'raw' | 'thinned' | 'toolarge' | 'error' | 'limit'
  function createController(host, options) {
    const delay = options && options.delayMs != null ? options.delayMs : 300;
    const failureHoldMs = options && options.failureHoldMs != null ? options.failureHoldMs : 30000;
    let timer = null;
    let abort = null;
    let busy = false;
    let pending = false;
    let cache = null;
    let failed = null;

    function restore(ctx) {
      const updates = [];
      for (const x of ctx.series) {
        if (!x.refined) continue;
        x.refined = false;
        updates.push({series: x, data: x.coarse});
      }
      if (updates.length) host.setData(updates, false);
    }

    function apply(ctx, rows, win, incomplete) {
      const updates = [];
      let anyRaw = false, anyThinned = false, anyLimit = false;
      for (const x of ctx.series) {
        const entry = rows.get(x.entityId);
        if (!entry) continue;
        if (entry.limit_exceeded) { anyLimit = true; continue; }
        const data = merge(
          x.coarse, entry.points || [], win.from * 1000, win.to * 1000,
          ctx.windowEnd != null ? ctx.windowEnd * 1000 : null, x.mapRow,
        );
        x.refined = true;
        anyRaw = true;
        if (entry.thinned) anyThinned = true;
        updates.push({series: x, data});
      }
      if (updates.length) host.setData(updates, ctx.series.some(x => x.refined));
      host.setState(incomplete ? 'error' : anyLimit ? 'limit' : (anyThinned ? 'thinned' : (anyRaw ? 'raw' : '')));
    }

    async function run() {
      const ctx = host.ctx();
      if (!ctx) return;
      // Höchstens eine Anfrage zugleich; was währenddessen gezoomt wird, kommt danach in einem Zug.
      if (busy) { pending = true; return; }
      const visible = host.visible();
      const width = host.width();
      const span = visible ? visible.end - visible.start : 0;
      const wanted = visible ? ctx.series.filter(x => needsRefine(x.bucketSeconds, span, width)) : [];
      const axis = host.axis();
      const win = wanted.length ? requestWindow(visible, axis[0], axis[1]) : null;
      if (!win) {
        // Kein Ausschnitt, nichts zu verfeinern oder Ausschnitt über der Rohwerte-Grenze: grobe Daten zurück.
        restore(ctx);
        host.setState(visible && wanted.length ? 'toolarge' : '');
        return;
      }
      const key = `${wanted.map(x => x.entityId).join(',')}|${win.from}|${win.to}|${width}`;
      if (failed && failed.key === key && Date.now() < failed.until) { host.setState('error'); return; }
      cache = cache || createCache(8);
      let data = cache.get(key);
      if (!data) {
        busy = true;
        host.setState('loading');
        abort = typeof AbortController !== 'undefined' ? new AbortController() : null;
        try {
          data = await host.fetchWindow({
            entity_ids: wanted.map(x => x.entityId).join(','), raw: 'true',
            from_ts: String(win.from), to_ts: String(win.to), px: String(width),
          }, abort ? abort.signal : undefined);
          // Fehlt ein Teil der Serien, holt der nächste Zoomschritt ihn neu.
          if (!data.incomplete) cache.set(key, data);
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
      apply(ctx, new Map((data.series || []).map(x => [x.entity_id, x])), win, !!data.incomplete);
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

  const api = {MAX_WINDOW_SECONDS, requestWindow, needsRefine, merge, createCache, createController};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.ZoomRefine = api;
})(typeof window !== 'undefined' ? window : globalThis);
