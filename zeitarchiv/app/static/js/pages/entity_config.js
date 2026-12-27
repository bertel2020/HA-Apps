    // Kategorie der Entität (ROADMAP 1.42): speichert sofort und passt nur die Beschriftung an,
    // das Formular wird nicht neu geladen.
    async function setEntityCategory(row) {
      document.getElementById('category-popover').classList.remove('open');
      const form = new FormData();
      form.append('entity_id', ENTITY_ID);
      form.append('category_id', row.dataset.category);
      try {
        const response = await fetch(`${BASE}/entities/set-category`, {method: 'POST', body: form});
        if (!response.ok) throw new Error('set-category failed');
      } catch (error) {
        appAlert(t('Die Kategorie konnte nicht gesetzt werden.'), {danger: true});
        return;
      }
      document.getElementById('category-btn').textContent = row.dataset.label + ' ▾';
      document.querySelectorAll('#category-popover .dd-picker-row').forEach(el => el.classList.toggle('active', el === row));
    }

    async function deleteAllValues() {
      const confirmed = await window.appConfirm(
        t('Wirklich ALLE archivierten Werte von {entity} endgültig löschen? Hot Buffer, Monatsarchive, Rollups und Löschmarkierungen werden entfernt. Die Entität und ihre Konfiguration bleiben bestehen. Dies kann nicht rückgängig gemacht werden.', {entity: ENTITY_ID}),
        {danger: true, confirmLabel: t('Alle Werte löschen')}
      );
      if (!confirmed) return;
      const button = document.getElementById('delete-all-values-btn');
      button.disabled = true;
      try {
        const response = await fetch(`${BASE}/entities/${ENTITY_ID}/values/delete-all`, {method: 'POST'});
        if (!response.ok) throw new Error('delete failed');
        window.location.reload();
      } catch (error) {
        button.disabled = false;
        appAlert(t('Die Werte konnten nicht gelöscht werden.'));
      }
    }

    async function deleteEntity() {
      const confirmed = await window.appConfirm(
        t('Entität {entity} vollständig aus Zeitarchiv entfernen? Alle Werte und ihre individuelle Zeitarchiv-Konfiguration werden endgültig gelöscht. Wenn die Home-Assistant-Integration diese Entität weiter sendet, wird sie automatisch neu angelegt. Dies kann nicht rückgängig gemacht werden.', {entity: ENTITY_ID}),
        {danger: true, confirmLabel: t('Entität entfernen')}
      );
      if (!confirmed) return;
      const button = document.getElementById('delete-entity-btn');
      button.disabled = true;
      try {
        const response = await fetch(`${BASE}/entities/${ENTITY_ID}/delete`, {method: 'POST'});
        if (!response.ok) throw new Error('delete failed');
        window.location.href = `${BASE}/entities`;
      } catch (error) {
        button.disabled = false;
        appAlert(t('Die Entität konnte nicht entfernt werden.'));
      }
    }

    // Eigener Link (ROADMAP 1.104): Vorschau für heute, Platzhalter einfügen, Meldung des Servers. Alles delegiert, weil
    // htmx das Formular nach jedem Speichern austauscht.
    (() => {
      const form = document.getElementById('config-form');
      const field = () => document.getElementById('link-url');

      function show(text, kind = '') {
        const box = document.getElementById('link-preview');
        box.textContent = text;
        box.className = `cfg-link-preview ${kind}`;
      }

      function preview() {
        const url = field().value.trimEnd();
        field().removeAttribute('aria-invalid');
        if (!url) { show(t('Kein Link hinterlegt'), 'is-note'); return; }
        const {entity, name} = document.getElementById('link-preview').dataset;
        const now = ServerTime.parts(Date.now() / 1000);
        const day = {start: ServerTime.toEpoch(now.year, now.month, now.day), end: ServerTime.toEpoch(now.year, now.month, now.day + 1)};
        const href = EntityLink.fill(url, day, {entityId: entity, name});
        if (href) show(href); else show(t('Die Adresse ist so noch nicht gültig.'), 'is-note');
      }

      // Eingefügter Text löst beim Verlassen des Felds kein change aus; gespeichert wird dann von Hand.
      let inserted = false;
      form.addEventListener('mousedown', e => { if (e.target.closest('[data-token]')) e.preventDefault(); });  // Fokus bleibt im Feld
      form.addEventListener('click', e => {
        const button = e.target.closest('[data-token]');
        if (!button) return;
        const input = field();
        const at = document.activeElement === input ? [input.selectionStart, input.selectionEnd] : [input.value.length, input.value.length];
        input.focus();
        input.setRangeText(button.dataset.token, ...at, 'end');
        inserted = true;
        preview();
      });
      form.addEventListener('input', e => { if (e.target === field()) preview(); });
      form.addEventListener('change', e => { if (e.target === field()) inserted = false; });
      form.addEventListener('focusout', e => {
        if (e.target === field() && inserted) e.target.dispatchEvent(new Event('change', {bubbles: true}));
      });
      // Nicht schon nach dem Tausch: htmx setzt bis zum Settle die Attribute gleichnamiger Elemente zurück.
      form.addEventListener('htmx:afterSettle', () => { inserted = false; preview(); });
      ['htmx:responseError', 'htmx:sendError'].forEach(name => form.addEventListener(name, e => {
        if (!e.detail.elt.matches('[name="link_url"], [name="link_label"]')) return;
        e.detail.elt.setAttribute('aria-invalid', 'true');
        let detail = '';
        try { detail = JSON.parse(e.detail.xhr.responseText).detail; } catch (error) { /* keine JSON-Antwort */ }
        show(typeof detail === 'string' && detail ? detail : t('Speichern fehlgeschlagen.'), 'is-bad');
      }));
      preview();
    })();
