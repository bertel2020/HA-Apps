// Links auf einen Zeitraum, von außen über Home Assistant:
//   /<Panel der App>/energiedashboard[/2025 | /2025-11 | /2025-11-03]
//   /<Panel der App>/energiedashboard/report/2025 (oder /2025-11)
//
// Home Assistant lädt die App immer über ihre Startseite und lässt den Rest der Adresse nur in der eigenen
// Adresszeile stehen. Ingress liegt auf demselben Ursprung, deshalb ist sie hier lesbar. Der Zeitraum steht als
// Datum im Link statt als Versatz, damit ein gespeicherter Link auch nächstes Jahr dasselbe zeigt.
//
// Gefolgt wird nur EINMAL je Rahmen (Merker am iframe-Element): Danach blättert der Nutzer in der App, während die
// Adresse von Home Assistant stehen bleibt, und jede weitere Seite spränge sonst zurück zum Link.
// Nur die Ziele oben, alles andere bleibt ohne Wirkung.
(() => {
  const LINK = /\/(?:[^/]+_)?zeitarchiv\/energiedashboard(\/report)?(?:\/(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?)?\/?$/;
  const {root = '', report = ''} = document.currentScript.dataset;

  // Zeitraum und Versatz zu heute (Server-Zeitzone); '' bei einem Datum, das es nicht gibt.
  function period(year, month, day) {
    const [y, m, d] = [year, month, day].map(Number);
    if (!year || y < 1970) return '';
    const date = new Date(Date.UTC(y, (m || 1) - 1, d || 1));
    if (month && (date.getUTCMonth() !== m - 1 || (day && date.getUTCDate() !== d))) return '';
    const now = window.ServerTime.parts(Date.now() / 1000);
    const [range, offset] = day
      ? ['day', Math.round((date.getTime() - Date.UTC(now.year, now.month - 1, now.day)) / 86400000)]
      : month ? ['month', (y - now.year) * 12 + m - now.month] : ['year', y - now.year];
    return `?range=${range}&offset=${Math.min(0, offset)}`;
  }

  // ---- Sprung nach Home Assistant und zurück (ROADMAP 1.104) ----
  //
  // Home Assistant wechselt die Seite ohne Neuladen, wenn der Rahmen der App ihm home-assistant/navigate schickt
  // (ha-panel-app, seit 2026.2). Dabei baut es den Rahmen ab und öffnet ihn später wieder mit der Startseite. Der
  // Merker im sessionStorage führt dann einmal zu der Seite, von der man kam.
  const KEY = 'za-return';
  const MAX_AGE_MS = 30 * 60 * 1000;
  const REACTION_MS = 500;
  const START = /^\/(?:uebersicht|energiedashboard|wetterdashboard)$/;  // STARTSEITE_LABELS in main.py
  const panelOf = path => path.split('/')[1] || '';
  // Welche App oder Seite: Unter /app/… und /hassio/ingress/… teilen sich alle Apps den ersten Abschnitt.
  const appOf = path => {
    const [, first = '', second = '', third = ''] = path.split('/');
    if (first === 'hassio' && second === 'ingress') return `${first}/${second}/${third}`;
    return first === 'app' ? `${first}/${second}` : first;
  };
  const homeAssistant = () => window.parent !== window && window.parent.document.querySelector('home-assistant');
  let waiting = false;

  function forget() {
    try { sessionStorage.removeItem(KEY); } catch (e) { /* ohne Speicher: kein Merker */ }
  }

  // Seite ohne Ingress-Präfix, das ändert sich mit einer Neuinstallation. panel: Seite von Home Assistant, auf der die App liegt.
  function remember(href) {
    forget();
    const url = new URL(href, location.href);
    if (!url.pathname.startsWith(root + '/')) return;
    const state = {path: url.pathname.slice(root.length) + url.search, panel: appOf(window.parent.location.pathname), ts: Date.now()};
    try { sessionStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* s. o. */ }
  }

  // Beginn der laufenden Stunde in der Serverzone (nicht überall zur vollen UTC-Stunde).
  function hourStart(ms) {
    return Math.floor(ms / 60000) - window.ServerTime.parts(ms / 1000).minute;
  }

  // Gemerkte Adresse oder null, der Merker ist danach verbraucht.
  function take() {
    try {
      if (!homeAssistant()) return null;
      const {path, panel, ts} = JSON.parse(sessionStorage.getItem(KEY)) || {};
      // Eine eingebettete App an anderer Stelle in Home Assistant (Webseiten-Karte) geht der Merker nichts an.
      if (panel !== undefined && panel !== appOf(window.parent.location.pathname)) return null;
      forget();
      const now = Date.now();
      if (!(now >= ts && now - ts < MAX_AGE_MS)) return null;
      // Der Speicher ist nicht vertrauenswürdig: nur Pfade dieser App.
      if (typeof path !== 'string' || !/^\/(?![\/\\])/.test(path) || /[\\\u0000-\u001f]/.test(path)) return null;
      const url = new URL(root + path, location.href);
      if (url.origin !== location.origin || !url.pathname.startsWith(root + '/')) return null;
      // Der Versatz einer Stunde zählt ab jetzt: seit dem Sprung begonnene Stunden abziehen.
      if (url.searchParams.get('range') === 'hour' && url.searchParams.has('date')) {
        const passed = Math.round((hourStart(now) - hourStart(ts)) / 60);
        if (passed) url.searchParams.set('offset', (Number(url.searchParams.get('offset')) || 0) - passed);
      }
      return url.href;
    } catch (e) {
      return null;
    }
  }

  // href: geprüfter Pfad mit "/" (EntityLink), page: Adresse für die Rückkehr, sonst die Seite dieses Fensters.
  // Läuft immer im Fenster der App, auch beim Aufruf aus dem Kachel-Popup: Home Assistant nimmt die Nachricht nur von dort.
  function go(href, page) {
    if (waiting) return;
    const ha = window.parent;
    const load = () => { window.top.location.href = href; };
    const target = panelOf(new URL(href, location.href).pathname);
    // Ziel ist die App selbst: Home Assistant ließe den Rahmen stehen, nur neu geladen folgt sie dem Link.
    if (appOf(new URL(href, location.href).pathname) === appOf(ha.location.pathname)) {
      forget();
      load();
      return;
    }
    remember(page || location.href);
    // Zurück aus dem Zwischenspeicher des Browsers: Die Seite steht schon da.
    window.addEventListener('pageshow', e => { if (e.persisted) forget(); });
    // Keine Seite von Home Assistant (/local/…, /api/…): Es zeigte stattdessen sein Standard-Dashboard.
    const panels = homeAssistant()?.hass?.panels;
    if (target && panels && !Object.hasOwn(panels, target)) {
      load();
      return;
    }
    const before = ha.location.href;
    waiting = true;
    ha.postMessage({type: 'home-assistant/navigate', path: href}, location.origin);
    // Reagiert Home Assistant, ist dieser Rahmen samt Zeitgeber weg.
    setTimeout(() => {
      waiting = false;
      if (ha.location.href === before) load();
    }, REACTION_MS);
  }
  window.HaLink = {go};

  try {
    const frame = window.frameElement;
    if (!frame) return;
    const first = !frame.zaLinkDone;
    frame.zaLinkDone = true;
    const back = take();  // jede Seite verbraucht den Merker, nur die Startseite eines neuen Rahmens folgt ihm
    if (!first) return;
    const hit = LINK.exec(window.parent.location.pathname);
    if (hit) {
      // Ohne eingeschaltetes Energiedashboard gibt es keinen Bericht; das Dashboard bietet dann die Einrichtung an.
      window.location.replace(`${root}/energiedashboard${hit[1] && report ? '/report' : ''}${period(hit[2], hit[3], hit[4])}`);
    } else if (back && !location.search && START.test(location.pathname.slice(root.length))) {
      window.zaReturning = true;  // page-memory.js: Durchgangsstation, nicht merken
      // Ebenso für den Rücklink: ohne Referrer gilt dort die Seite aus page-memory.js.
      const meta = document.createElement('meta');
      meta.name = 'referrer';
      meta.content = 'no-referrer';
      document.head.append(meta);
      window.location.replace(back);
    }
  } catch (e) { /* fremder Ursprung: kein Link, normale Startseite */ }
})();
