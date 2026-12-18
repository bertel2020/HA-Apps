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

  const api = {MAX_WINDOW_SECONDS, requestWindow, needsRefine, merge, createCache};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.ZoomRefine = api;
})(typeof window !== 'undefined' ? window : globalThis);
