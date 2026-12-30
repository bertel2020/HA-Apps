// Vom Balken oder Punkt zum festen Zeitraum der Entitätsseite (ROADMAP 1.104): entities/<id>?range=…&date=JJJJ-MM-TT, bei
// der Stunde zusätzlich offset, denn ein Datum nennt keine Stunde (entity_start_period() in chart_period.py).
// Gemeinsam für Diagramme (chart-click.js) und Tabellen. Alles in der Zeitzone des Servers (ServerTime, PeriodNavigation).
//
// Ein Zeitraum ist hier {range, date, offset?, ms}: ms ist ein Zeitpunkt darin, im laufenden Zeitraum "jetzt".
window.PeriodJump = (() => {
  const HOUR = 3600;
  const DAY = 86400;
  const SKEW_MS = 5 * 60 * 1000;  // so weit darf die Uhr des Browsers hinter der des Servers liegen
  // Obergrenzen mit einer Stunde Luft für die Zeitumstellung. Was dazwischen liegt, öffnet den nächstgrößeren Zeitraum.
  const LIMITS = [['hour', HOUR], ['day', DAY + HOUR], ['week', 7 * DAY + HOUR], ['month', 31 * DAY + HOUR], ['year', 366 * DAY + HOUR]];
  const FINER = {hour: 'hour', day: 'hour', week: 'day', month: 'day', year: 'month', decade: 'year'};
  // Balkenbreite ohne eigene Auflösung, wie der Server sie liefert (BAR_RESOLUTION in query.py).
  const BAR_SECONDS = {hour: 300, day: HOUR, week: DAY, month: DAY, quarter: 30 * DAY, year: 30 * DAY, decade: 365 * DAY};

  // Länge der Spalten einer Tabelle, gerundet: es zählt nur, dass die Mitte im Zeitraum liegt.
  const PERIOD_SECONDS = {hour: HOUR, day: DAY, week: 7 * DAY, month: 30 * DAY, quarter: 90 * DAY, year: 365 * DAY, decade: 3650 * DAY};

  // Zeitraum, der einen Balken dieser Breite (Sekunden) aufnimmt.
  function rangeForBar(seconds) {
    const hit = LIMITS.find(([, limit]) => seconds <= limit);
    return hit ? hit[0] : 'decade';
  }

  // Linien und Rohwerte haben keine Breite: eine Stufe feiner als die gezeigte Spanne (Sekunden).
  function rangeForSpan(seconds) {
    return FINER[rangeForBar(seconds)];
  }

  // Kalenderzeitraum um den Zeitpunkt ms; null in der Zukunft und vor 1970 (dort nimmt die Seite kein Datum an).
  function at(ms, range, now = Date.now()) {
    if (!Number.isFinite(ms) || ms > now + SKEW_MS || ms < 0) return null;
    const period = {range, ms: Math.min(ms, now)};
    const [start, end] = bounds(period);
    if (start <= now && now < end) period.ms = now;
    period.date = window.PeriodNavigation.anchorDate(period.ms);
    if (range === 'hour') period.offset = window.PeriodNavigation.offsetForRange('hour', period.ms, now);
    return period;
  }

  // Balken ab startMs mit dieser Breite. Es zählt seine Mitte, denn die Breite ist bei Monat, Quartal und
  // Jahr nur ungefähr (30, 90, 365 Tage). endMs: Ende des gezeigten Zeitraums, über das der letzte Balken hinausragt.
  function forBar(startMs, seconds, {endMs = null, now = Date.now()} = {}) {
    if (startMs > now + SKEW_MS) return null;
    let end = startMs + seconds * 1000;
    if (endMs != null && endMs > startMs) end = Math.min(end, endMs);
    return at(Math.min(now, startMs + (end - startMs) / 2), rangeForBar(seconds), now);
  }

  // Tabellenspalte dieser Art ab startMs. Nur der Beginn zählt, das Ende ist im laufenden Zeitraum gekappt. Die Vorjahreswoche
  // beginnt nicht an einem Montag, ihre Mitte trifft trotzdem die Kalenderwoche, in der die meisten ihrer Tage liegen.
  function forPeriod(key, startMs, now = Date.now()) {
    if (!Object.hasOwn(PERIOD_SECONDS, key) || !Number.isFinite(startMs)) return null;
    return forBar(startMs, PERIOD_SECONDS[key], {now});
  }

  // Adresse der Entitätsseite. Virtuelle Serien ("sensor.x#count") führen zu ihrer Entität.
  function href(base, entityId, period) {
    const query = new URLSearchParams({range: period.range, date: period.date});
    if (period.offset != null) query.set('offset', String(period.offset));
    return `${base}/entities/${encodeURIComponent(String(entityId).split('#')[0])}?${query}`;
  }

  // Anfang und Ende (ausschließlich) in ms.
  function bounds({range, ms}) {
    const p = window.ServerTime.parts(ms / 1000);
    const day = (y, m, d) => window.ServerTime.toEpoch(y, m, d) * 1000;
    switch (range) {
      case 'hour': {
        const start = (Math.floor(ms / 60000) - p.minute) * 60000;
        return [start, start + HOUR * 1000];
      }
      case 'day': return [day(p.year, p.month, p.day), day(p.year, p.month, p.day + 1)];
      case 'week': {
        const monday = p.day - (p.weekday + 6) % 7;
        return [day(p.year, p.month, monday), day(p.year, p.month, monday + 7)];
      }
      case 'month': return [day(p.year, p.month, 1), day(p.year, p.month + 1, 1)];
      case 'year': return [day(p.year, 1, 1), day(p.year + 1, 1, 1)];
      default: {
        const first = Math.floor(p.year / 10) * 10;
        return [day(first, 1, 1), day(first + 10, 1, 1)];
      }
    }
  }

  const format = (ms, options) => new Date(ms).toLocaleString(window.ZA_FORMAT, window.ServerTime.withZone(options));
  const fmtDate = ms => format(ms, {day: '2-digit', month: '2-digit', year: 'numeric'});
  const fmtTime = ms => format(ms, {hour: '2-digit', minute: '2-digit'});

  // Spanne von–bis (Ende ausschließlich): Uhrzeiten unter einem Tag, sonst Daten.
  function spanLabel(startMs, endMs) {
    return endMs - startMs < DAY * 1000 - HOUR * 1000
      ? `${fmtTime(startMs)}–${fmtTime(endMs)}` : `${fmtDate(startMs)}–${fmtDate(endMs - 1000)}`;
  }

  function label(period) {
    const [start, end] = bounds(period);
    switch (period.range) {
      // Die doppelte Stunde am Ende der Sommerzeit hieße sonst „02:00–02:00“.
      case 'hour': return `${fmtDate(start)}, ${spanLabel(start, fmtTime(start) === fmtTime(end) ? end + HOUR * 1000 : end)}`;
      case 'day': return `${format(start, {weekday: 'short'}).replace(/\.$/, '')}, ${fmtDate(start)}`;
      case 'week': return spanLabel(start, end);
      case 'month': return format(start, {month: 'long', year: 'numeric'});
      case 'year': return format(start, {year: 'numeric'});
      default: return `${format(start, {year: 'numeric'})}–${format(end - 1000, {year: 'numeric'})}`;
    }
  }

  return {rangeForBar, rangeForSpan, barSeconds: range => BAR_SECONDS[range], at, forBar, forPeriod, href, bounds, label, spanLabel, fmtDate, fmtTime};
})();
