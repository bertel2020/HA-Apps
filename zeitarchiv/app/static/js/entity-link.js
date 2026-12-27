// Eigener Link an der Entität (ROADMAP 1.104): setzt den angezeigten Zeitraum in die hinterlegte Adresse ein.
// Der Server prüft beim Speichern und Ausliefern (entity_link.py). Hier gelten dieselben Regeln noch einmal für die
// fertige Adresse: Nie darf etwas anderes als http(s) oder ein Pfad des eigenen Ursprungs herauskommen.
window.EntityLink = (() => {
  // Neuer Platzhalter: hier und in TOKENS (entity_link.py) eintragen.
  const TOKENS = {
    '{start:YYYY-MM-DD}': v => isoDate(v.start),
    '{end:YYYY-MM-DD}': v => endDate(v.end),
    // Einzeln und ohne führende Null, wie im Medienbrowser von Home Assistant (…|2026|9|5).
    '{start:YYYY}': v => window.ServerTime.parts(v.start).year,
    '{start:M}': v => window.ServerTime.parts(v.start).month,
    '{start:D}': v => window.ServerTime.parts(v.start).day,
    '{start:unix}': v => Math.floor(v.start),
    '{end:unix}': v => Math.ceil(v.end),
    '{start:ms}': v => Math.floor(v.start * 1000),
    '{end:ms}': v => Math.ceil(v.end * 1000),
    '{entity_id}': v => v.entityId,
    '{name}': v => v.name,
  };
  const TOKEN = /\{[^{}]*\}/g;
  const ALLOWED = /^(?:\/(?!\/)|https?:\/\/[^\/?#{}\s]+(?:[\/?#]|$))/i;
  const FORBIDDEN = /[\\\u0000-\u001f\u007f-\u009f]/;

  // Kalendertag in der Serverzone.
  function isoDate(epochSeconds) {
    const p = window.ServerTime.parts(epochSeconds);
    return [p.year, String(p.month).padStart(2, '0'), String(p.day).padStart(2, '0')].join('-');
  }

  // Das Ende ist der Beginn des nächsten Zeitraums. Liegt es mitten am Tag (Stunde, „Rollierend“), zählt der
  // folgende Tag, sonst fehlte der angebrochene.
  function endDate(epochSeconds) {
    const p = window.ServerTime.parts(epochSeconds);
    const midnight = window.ServerTime.toEpoch(p.year, p.month, p.day);
    return isoDate(epochSeconds > midnight ? window.ServerTime.toEpoch(p.year, p.month, p.day + 1) : midnight);
  }

  function valid(url) {
    if (FORBIDDEN.test(url) || !ALLOWED.test(url)) return false;
    try {
      const target = new URL(url, location.href);
      return url[0] === '/' ? target.origin === location.origin : /^https?:$/.test(target.protocol);
    } catch (e) {
      return false;
    }
  }

  // Fertige Adresse oder null. period: {start, end} in Sekunden, end = Beginn des nächsten Zeitraums.
  function fill(url, period, {entityId, name}) {
    const known = token => Object.hasOwn(TOKENS, token);
    if (!ALLOWED.test(url) || !(url.match(TOKEN) || []).every(known) || /[{}]/.test(url.replace(TOKEN, ''))) return null;
    try {
      const values = {...period, entityId, name};
      const href = url.replace(TOKEN, token => encodeURIComponent(TOKENS[token](values)));
      return valid(href) ? href : null;
    } catch (e) {
      return null;  // nicht kodierbarer Name
    }
  }

  // Fenster der App, wenn sie in Home Assistant läuft, sonst null. Das Kachel-Popup ist ein eigener Rahmen in der App,
  // deshalb geht es so weit hoch, bis der Rahmen darüber Home Assistant ist.
  function appWindow() {
    try {
      for (let w = window; w.parent && w.parent !== w; w = w.parent) {
        if (w.parent.document.querySelector('home-assistant')) return w;
      }
    } catch (e) { /* fremder Ursprung: nicht über Home Assistant geöffnet */ }
    return null;
  }

  // Knopf für den angezeigten Zeitraum {range, continuous, start, end} oder null, wenn er nicht passt.
  function build(url, period, who) {
    const time = /\{(?:start|end):/.test(url);
    if (time) {
      if (!period || period.start == null || period.end == null) return null;
      // Ohne Ende öffnete die Adresse in der Monatsansicht nur den Ersten.
      if (!url.includes('{end:') && (period.continuous || !['hour', 'day'].includes(period.range))) return null;
    }
    const href = fill(url, period, who);
    if (!href) return null;
    if (href[0] !== '/') return {href, external: true, target: '_blank', rel: 'noopener noreferrer'};
    // Im Direktzugriff zeigte ein Pfad auf Zeitarchiv selbst.
    return appWindow() ? {href, external: false, target: '_top', rel: null} : null;
  }

  // Sprung zu einer Seite in Home Assistant über das Fenster der App (ha-link.js), ohne Neuladen. page: Adresse für die
  // Rückkehr; aus dem Kachel-Popup zählt stattdessen die Seite darunter. Fremde Seiten und Klicks mit Zusatztaste macht
  // der Browser selbst.
  function jump(event, link, page) {
    if (link.external || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const app = appWindow();
    // Bis Home Assistant 2026.1 liegt noch ein fremder Rahmen dazwischen, der die Nachricht nicht kennt.
    if (app && app.HaLink) app.HaLink.go(link.href, app === window ? page : undefined);
    else window.top.location.href = link.href;
  }

  return {build, fill, jump, appWindow};
})();
