    // Einklappbare Bereiche (details.sec-fold[id]) bleiben offen, wenn htmx das umgebende Formular austauscht:
    // Die Chart-Optionen speichern bei jeder Änderung und laden sich komplett neu, der Diagnose-Bereich pollt.
    let offeneFolds = [];
    document.addEventListener('htmx:beforeSwap', (evt) => {
      const ziel = evt.detail && evt.detail.target;
      offeneFolds = ziel && ziel.querySelectorAll
        ? Array.from(ziel.querySelectorAll('details.sec-fold[id][open]')).map((d) => d.id)
        : [];
    });
    document.addEventListener('htmx:afterSettle', () => {
      offeneFolds.forEach((id) => { const d = document.getElementById(id); if (d) d.open = true; });
      offeneFolds = [];
    });

    // Aus-/Einblenden des heutigen Tipps (im "Alle Tipps"-Dialog, siehe
    // _tips_list_body.html) wirkt sich auch auf das Glocken-Menü aus —
    // htmx:afterRequest bubbelt vom auslösenden Button bis hierher hoch,
    // ein einziger Listener auf dem Container reicht deshalb für beide
    // Buttons (Ausblenden/Wieder einblenden).
    document.getElementById('tips-list-body')?.addEventListener('htmx:afterRequest', () => {
      if (window.refreshNoticePanel) refreshNoticePanel();
    });

    async function unmuteNotice(evt) {
      const btn = evt.currentTarget;
      const row = btn.closest('.settings-compact-row');
      const noticeId = row ? row.dataset.noticeId : null;
      if (!noticeId) return;
      btn.disabled = true;
      try {
        const res = await fetch('notices/' + encodeURIComponent(noticeId) + '/unmute', {method: 'POST'});
        if (!res.ok) { btn.disabled = false; return; }
        if (row) row.remove();
        const list = document.getElementById('muted-notices-list');
        if (list && !list.querySelector('.settings-compact-row')) {
          list.outerHTML = '<div class="empty">' + escapeHtml(t('Keine stummgeschalteten Meldungen.')) + '</div>';
        }
        // Die zurückgeholte Meldung erscheint wieder im Glocken-Menü — ohne
        // diesen Refresh (definiert in _topnav.html, global verfügbar) blieb
        // sie dort bis zum manuellen Neuladen unsichtbar.
        refreshNoticePanel();
      } catch (e) {
        btn.disabled = false;
      }
    }
    function toggleTokenVisibility(btn, id = 'token-value') {
      const el = document.getElementById(id);
      const masked = el.dataset.masked === 'true';
      el.textContent = masked ? el.dataset.token : '••••••••••••••••';
      el.dataset.masked = masked ? 'false' : 'true';
      btn.textContent = masked ? t('Verbergen') : t('Anzeigen');
    }
    // Filterfeld über der Kästchenliste im Bereich "KI-Zugriff": blendet nur aus,
    // die Auswahl selbst bleibt erhalten und wird mit abgeschickt.
    function filterKiEntities(input) {
      const query = input.value.trim().toLowerCase();
      input.closest('.ki-entity-list').querySelectorAll('.ki-entity-row[data-search]').forEach((row) => {
        row.hidden = query !== '' && !row.dataset.search.includes(query);
      });
    }
    // Marke am Titel "Hinweise für das Modell": leer oder ausgefüllt, auch bei zugeklapptem Block.
    function kiNotesTag(textarea) {
      const tag = document.getElementById('ki-notes-tag');
      tag.textContent = textarea.value.trim() ? tag.dataset.filled : tag.dataset.empty;
    }
    // Auch für den Lesezugriff (Lese-Token, curl-Beispiel): id des Elements mit dem Text.
    function copyKiInstruction(button, id = 'ki-instruction') {
      const text = document.getElementById(id).textContent.trim();
      const done = () => {
        const label = button.textContent;
        button.textContent = button.dataset.done;
        setTimeout(() => { button.textContent = label; }, 2500);
      };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(done);
        return;
      }
      // Wie copyToken(): ohne HTTPS gibt es navigator.clipboard nicht.
      const temp = document.createElement('textarea');
      temp.value = text;
      document.body.appendChild(temp);
      temp.select();
      try { document.execCommand('copy'); done(); } catch (err) { /* markieren und manuell kopieren */ }
      document.body.removeChild(temp);
    }
    function copyToken(id = 'token-value', statusId = 'token-copy-status') {
      const el = document.getElementById(id);
      const status = document.getElementById(statusId);
      const text = el.dataset.token;
      const showStatus = (msg) => {
        status.textContent = msg;
        setTimeout(() => { status.textContent = ' '; }, 2500);
      };
      // navigator.clipboard existiert nur in sicheren Kontexten (HTTPS oder
      // localhost) — die App wird hier aber typischerweise über einfaches
      // HTTP im lokalen Netz erreicht (Home-Assistant-Add-on ohne eigenes
      // Zertifikat), wo navigator.clipboard schlicht undefined ist. Bisher
      // führte das zu einem stillen TypeError beim Aufruf von .writeText
      // (Button "tat nichts"). Fallback über ein unsichtbares Textfeld +
      // execCommand('copy') funktioniert auch dort noch.
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(
          () => showStatus(t('In Zwischenablage kopiert.')),
          () => showStatus(t('Kopieren fehlgeschlagen — Token bitte manuell markieren und kopieren.'))
        );
        return;
      }
      const temp = document.createElement('textarea');
      temp.value = text;
      temp.style.position = 'fixed';
      temp.style.opacity = '0';
      document.body.appendChild(temp);
      temp.focus();
      temp.select();
      let ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      document.body.removeChild(temp);
      showStatus(ok ? t('In Zwischenablage kopiert.') : t('Kopieren fehlgeschlagen — Token bitte manuell markieren und kopieren.'));
    }
