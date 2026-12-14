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

  try {
    const frame = window.frameElement;
    if (!frame || frame.zaLinkDone) return;
    frame.zaLinkDone = true;
    const hit = LINK.exec(window.parent.location.pathname);
    if (!hit) return;
    // Ohne eingeschaltetes Energiedashboard gibt es keinen Bericht; das Dashboard bietet dann die Einrichtung an.
    window.location.replace(`${root}/energiedashboard${hit[1] && report ? '/report' : ''}${period(hit[2], hit[3], hit[4])}`);
  } catch (e) { /* fremder Ursprung: kein Link, normale Startseite */ }
})();
