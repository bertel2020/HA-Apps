    // Mobil einklappbare Protokollierungs-Karte (CSS: @media(max-width:700px)
    // oben). Die Klasse wird nur gesetzt, wenn der schmale Breakpoint gilt —
    // am Desktop hat sie ohnehin keine Wirkung, so bleibt die Karte dort
    // ohne Zustandslogik immer offen. Beim Wechsel schmal→breit (z. B.
    // Tablet drehen) wird die Klasse entfernt, sonst käme sie beim Zurück-
    // drehen im zuletzt gewählten Zustand wieder — gewollt: Standard zu.
    (function () {
      const section = document.getElementById('log-settings-section');
      const toggle = document.getElementById('log-settings-toggle');
      if (!section || !toggle) return;
      const narrow = window.matchMedia('(max-width:700px)');
      const setCollapsed = (collapsed) => {
        section.classList.toggle('is-collapsed', collapsed);
        toggle.setAttribute('aria-expanded', String(!collapsed));
      };
      const applyMode = () => {
        if (narrow.matches) {
          toggle.setAttribute('role', 'button');
          toggle.setAttribute('tabindex', '0');
          setCollapsed(true);
        } else {
          toggle.removeAttribute('role');
          toggle.removeAttribute('tabindex');
          toggle.removeAttribute('aria-expanded');
          section.classList.remove('is-collapsed');
        }
      };
      toggle.addEventListener('click', () => {
        if (narrow.matches) setCollapsed(!section.classList.contains('is-collapsed'));
      });
      toggle.addEventListener('keydown', (e) => {
        if (!narrow.matches) return;
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle.click(); }
      });
      narrow.addEventListener('change', applyMode);
      applyMode();
    })();
    (() => {
      const output = document.getElementById('log-output');
      const source = document.getElementById('log-source');
      const status = document.getElementById('log-status');
      const sourceMode = document.getElementById('log-source-mode');
      const level = document.getElementById('log-filter-input');
      const area = document.getElementById('log-area-input');
      const search = document.getElementById('log-search');
      const auto = document.getElementById('log-auto');
      const download = document.getElementById('log-download');
      let sequence = 0;
      let searchTimer = null;

      function params() {
        const query = new URLSearchParams({level: level.value, area: area.value, search: search.value, source: sourceMode.value});
        return query;
      }

      async function refreshLogs() {
        const requestId = ++sequence;
        status.textContent = t('Wird aktualisiert …');
        try {
          const response = await fetch(`api/logs?${params()}&limit=500`);
          if (!response.ok) throw new Error('HTTP ' + response.status);
          const data = await response.json();
          if (requestId !== sequence) return;
          const wasNearBottom = output.scrollHeight - output.scrollTop - output.clientHeight < 80;
          // Nur bei geändertem Inhalt ersetzen: Sonst verlöre eine gerade markierte Zeile alle 15 s ihre Markierung.
          const text = data.lines.length ? data.lines.join('\n') : t('Keine passenden Protokolleinträge.');
          if (output.textContent !== text) output.textContent = text;
          const fallback = data.notice ? t(' (Fallback: {reason})', {reason: data.notice}) : t(' (Fallback)');
          source.textContent = t('Quelle: {source}',{source: data.source}) + (data.fallback ? fallback : '');
          status.textContent = t('{count} Zeilen · {time}', {count: data.count, time: new Date(data.generated_at * 1000).toLocaleTimeString(window.ZA_FORMAT, window.ServerTime.withZone({}))});
          download.href = `logs/download?${params()}`;
          if (wasNearBottom) output.scrollTop = output.scrollHeight;
        } catch (error) {
          if (requestId !== sequence) return;
          status.textContent = t('Aktualisierung fehlgeschlagen');
          output.textContent = t('Protokoll konnte nicht geladen werden.');
        }
      }

      document.getElementById('log-refresh').addEventListener('click', refreshLogs);
      sourceMode.addEventListener('change', refreshLogs);
      level.addEventListener('change', refreshLogs);
      area.addEventListener('change', refreshLogs);
      search.addEventListener('input', () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(refreshLogs, 250);
      });
      // Im versteckten Tab pausieren, beim Zurückkehren sofort nachladen statt bis zu 15 s alten Stand zu zeigen.
      setInterval(() => { if (auto.checked && !document.hidden) refreshLogs(); }, 15000);
      document.addEventListener('visibilitychange', () => { if (!document.hidden && auto.checked) refreshLogs(); });
      refreshLogs();
    })();
