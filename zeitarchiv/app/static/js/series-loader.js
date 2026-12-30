// Lädt die Reihen eines Charts von /api/query-multi, bei vielen Serien in Blöcken. Ohne DOM, damit es unter node getestet
// werden kann (test_series_loader_js.py). Genutzt von der Chart-Seite, dem Nachladen beim Zoom und den Kacheln; die
// Karte teilt auf dem Server (card_routes.py, dieselben Regeln).
//
// Jede Abfrage sperrt ihre Entitäten, bis sie fertig ist. Kleine Blöcke und höchstens zwei Anfragen zugleich lassen die
// Aufnahme neuer Werte dazwischen, und ein ausgefallener Block kostet nur seine Serien.
(function (root) {
  'use strict';

  const BLOCK_SIZE = 10;  // limits.py: CHART_BLOCK_ENTITIES
  const PARALLEL = 2;

  function blocks(ids, size) {
    const out = [];
    for (let i = 0; i < ids.length; i += size) out.push(ids.slice(i, i + size));
    return out;
  }

  // Holt eine Antwort: {data} oder {status}; status 0 = keine Verbindung oder kein JSON. Ein Abbruch wirft.
  async function get(url, signal) {
    try {
      const res = await fetch(url, {signal});
      return res.ok ? {data: await res.json()} : {status: res.status};
    } catch (error) {
      if (signal && signal.aborted) throw error;
      return {status: 0};
    }
  }

  // Zustände: Zellen der Heatmap und Spalten des Zeitstrahls gehören zu den Reihen der Hauptabfrage.
  function addExtras(data, heatmap, columns) {
    const byId = source => new Map(((source && source.series) || []).map(x => [x.entity_id, x]));
    const cells = byId(heatmap);
    const cols = byId(columns);
    for (const entry of data.series || []) {
      const cell = cells.get(entry.entity_id);
      if (cell && cell.cells) entry.cells = cell.cells;
      const col = cols.get(entry.entity_id);
      if (col && col.columns) { entry.columns = col.columns; entry.dt = col.dt; }
    }
    return data;
  }

  // Mehrere Antworten zu einer, in der Reihenfolge von ids. Steht eine Entität in mehreren, gilt die erste.
  // Jede Antwort hat ihr eigenes „jetzt“: Bei fortlaufenden Zeiträumen weichen Beginn und Ende um Sekunden ab. Es gilt
  // das Fenster, das alle umfasst; Werte genau auf dem eigenen Beginn (gehaltener Wert davor) rücken mit.
  function join(ids, parts) {
    if (parts.length === 1) return parts[0];
    const known = parts.filter(part => part.window_start != null);
    const edge = (key, pick) => {
      const values = known.map(part => part[key]).filter(value => value != null);
      return values.length ? pick(...values) : null;
    };
    const start = edge('window_start', Math.min);
    const byId = new Map();
    for (const part of parts) {
      const seen = new Set();
      for (const entry of part.series || []) {
        if (byId.has(entry.entity_id) && !seen.has(entry.entity_id)) continue;
        if (!seen.has(entry.entity_id)) { seen.add(entry.entity_id); byId.set(entry.entity_id, []); }
        byId.get(entry.entity_id).push(moved(entry, part.window_start, start));
      }
    }
    return {
      ...parts[0], series: ids.flatMap(id => byId.get(id) || []),
      window_start: start, window_end: edge('window_end', Math.max), period_end: edge('period_end', Math.max),
    };
  }

  function moved(entry, from, to) {
    if (from == null || from === to) return entry;
    const out = {...entry, points: (entry.points || []).map(p => (p.ts === from ? {...p, ts: to} : p))};
    // Der Abstand zur Vergleichsperiode bleibt gleich.
    if (entry.compare_window_start != null) {
      out.compare_window_start = entry.compare_window_start + (to - from);
      out.compare_points = (entry.compare_points || [])
        .map(p => (p.ts === entry.compare_window_start ? {...p, ts: out.compare_window_start} : p));
    }
    return out;
  }

  // Ist die Entität wegen zu vieler Rohwerte leer geblieben? Mit Spalten (Zeitstrahl) ist sie trotzdem gezeichnet.
  const isLimited = entry => !!entry.limit_exceeded && !entry.columns;

  // Lädt ids. urls: {main, heatmap, columns}, je eine Funktion (ids eines Blocks) -> Adresse; heatmap und columns nur bei
  // Bedarf. rolling: fortlaufender Zeitraum. signal: bricht alles ab (dann wirft load()).
  // Ergebnis: data (null = nichts geladen), failed = Entitäten, bei denen ein neuer Versuch lohnt, limited = Entitäten mit
  // zu vielen Rohwerten, status = HTTP-Status des ersten Fehlers (0 = keine Verbindung).
  async function load({ids, urls, rolling = false, signal, size = BLOCK_SIZE, parallel = PARALLEL}) {
    const parts = blocks(ids, size).map(block => ({ids: block, answers: {}}));
    const kinds = ['main', 'heatmap', 'columns'].filter(kind => urls[kind]);

    async function fetchParts(wanted) {
      const queue = wanted.flatMap(part => kinds.map(kind => ({part, kind})));
      const worker = async () => {
        while (queue.length) {
          const {part, kind} = queue.shift();
          part.answers[kind] = await get(urls[kind](part.ids), signal);
          if (signal && signal.aborted) throw abortError();
        }
      };
      await Promise.all(Array.from({length: Math.min(parallel, queue.length)}, worker));
      for (const part of wanted) {
        const {main, heatmap, columns} = part.answers;
        // Bricht die Rohabfrage eines Zeitstrahls ab, tragen die Spalten ihn allein.
        part.data = main.data ? addExtras(main.data, heatmap && heatmap.data, columns && columns.data) : ((columns && columns.data) || null);
        part.status = part.data ? null : main.status;
      }
    }

    await fetchParts(parts);
    if (!rolling && parts.length > 1) {
      // Über Mitternacht hinweg geladen: Die ersten Blöcke zeigen noch den alten Tag, einmal neu holen.
      const starts = parts.filter(part => part.data).map(part => part.data.window_start);
      const latest = Math.max(...starts);
      const old = parts.filter(part => part.data && part.data.window_start < latest);
      if (old.length) await fetchParts(old);
    }
    const loaded = parts.filter(part => part.data);
    const missing = parts.filter(part => !part.data);
    const over = new Set(missing.filter(part => part.status === 413).flatMap(part => part.ids));
    for (const part of loaded) for (const entry of part.data.series || []) if (isLimited(entry)) over.add(entry.entity_id);
    return {
      data: loaded.length ? join(ids, loaded.map(part => part.data)) : null,
      failed: missing.filter(part => part.status !== 413).flatMap(part => part.ids),
      limited: ids.filter(id => over.has(id)),
      status: missing.length ? missing[0].status : null,
    };
  }

  function abortError() {
    const error = new Error('aborted');
    error.name = 'AbortError';
    return error;
  }

  // Für das stille Nachladen: Ausgefallene Serien behalten ihren letzten Stand, solange er auf dieselbe Achse passt
  // (fortlaufende Zeiträume rücken dabei nur wenig weiter). failed bleibt, der Hinweis und der neue Versuch auch.
  function keep(data, previous, ids) {
    if (!previous || !data.failed || !data.failed.length || previous.window_start == null) return data;
    if (Math.abs(previous.window_start - data.window_start) > (data.window_end - data.window_start) / 20) return data;
    const loaded = new Set((data.series || []).map(x => x.entity_id));
    const old = (previous.series || []).filter(x => data.failed.includes(x.entity_id) && !loaded.has(x.entity_id));
    if (!old.length) return data;
    const all = [...(data.series || []), ...old];
    return {...data, series: ids.flatMap(id => all.filter(x => x.entity_id === id))};
  }

  const api = {BLOCK_SIZE, PARALLEL, load, join, keep};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.SeriesLoader = api;
})(typeof window !== 'undefined' ? window : globalThis);
