// Verknüpfte Dashboards (_dashboard_links.html): Die Links nehmen den angezeigten Tag als ?date=… mit. Der Server trägt
// ihn beim Laden ein; hier folgen sie dem Blättern, das die Seite nicht neu lädt.
(function () {
  function apply(day) {
    document.querySelectorAll('[data-dash-link]').forEach(link => {
      const [path, query] = link.getAttribute('href').split('?');
      const params = new URLSearchParams(query || '');
      if (day) params.set('date', day); else params.delete('date');
      const next = params.toString();
      link.setAttribute('href', next ? `${path}?${next}` : path);
    });
  }

  // Ohne Zeitraum-Navigation gibt es keinen Stichtag; dann reicht die Seite den Tag aus ihrer Adresse weiter.
  function pageDay() {
    if (window.DashboardStichtag !== undefined) return window.DashboardStichtag;
    const value = new URLSearchParams(window.location.search).get('date');
    return /^\d{4}-\d{2}-\d{2}$/.test(value || '') ? value : null;
  }

  let day = pageDay();
  apply(day);
  window.addEventListener('dashboard-stichtag', () => { day = window.DashboardStichtag; apply(day); });
  // Energiedashboard: letzter Tag des gezeigten Zeitraums, null im laufenden.
  window.addEventListener('energie-window', event => { day = event.detail.at; apply(day); });
  document.addEventListener('htmx:afterSettle', () => apply(day));
})();
