    // Reiter-Umschalter (Konzept-Erweiterung "Bearbeitungsbereich") — "tab"
    // steuert nur die Sichtbarkeit (x-show), "mode-field" ist zusätzlich die
    // tatsächlich an den Server geschickte Zeilen-Aktion für "Bereinigen"
    // ("cleanup") vs. "Korrigieren" ("correct"); "Hinzufügen" braucht kein
    // mode, weil es #controls/#rows-table gar nicht anspricht (eigenständiges
    // Formular, siehe submitAddValue()).
    function setTab(tab) {
      const pageData = Alpine.$data(document.querySelector('.page'));
      pageData.tab = tab;
      const modeField = document.getElementById('mode-field');
      const newMode = tab === 'correct' ? 'correct' : 'cleanup';
      if (modeField.value !== newMode) {
        modeField.value = newMode;
        modeField.dispatchEvent(new Event('change', {bubbles: true}));
      }
      // "Markiert" lädt seine Liste bei JEDEM Öffnen frisch: dort wird zurückgenommen,
      // und die Zahlen sollen stimmen, wenn man aus "Bereinigen" hierher wechselt.
      if (tab === 'marked') htmx.trigger(document.getElementById('marked-panel'), 'load-marked');
      // "Verlauf" ebenso: jedes Öffnen zeigt den aktuellen Stand der Protokolleinträge.
      if (tab === 'history') htmx.trigger(document.getElementById('history-panel'), 'load-history');
    }

    // Auswahl-Zähler im Reiter "Markiert": die Zeilen kommen per htmx (immer
    // wieder neu), deshalb ein delegierter Listener statt Handlern an den Kästchen.
    document.addEventListener('change', (e) => {
      if (!e.target.classList || !e.target.classList.contains('marked-sel')) return;
      const n = document.querySelectorAll('.marked-sel:checked').length;
      document.getElementById('marked-sel-count').textContent = String(n);
      document.getElementById('marked-undo-selection').disabled = n === 0;
    });

    // Direkteinstieg …/cleanup?tab=marked (z. B. aus dem Link "Alle markierten Werte
    // ansehen"): den Reiter gleich öffnen.
    const directTab = new URLSearchParams(location.search).get('tab');
    if (directTab === 'marked' || directTab === 'history') {
      document.addEventListener('DOMContentLoaded', () => setTab(directTab));
    }

    // Meldung des Servers, wenn sie ein Text ist. Bei einer Validierungsfehler-Antwort (422) ist "detail"
    // eine Liste von Objekten und würde als "[object Object]" erscheinen.
    function serverMessage(err, fallback) {
      return err && typeof err.detail === 'string' && err.detail ? err.detail : fallback;
    }

    async function submitAddValue() {
      const statusEl = document.getElementById('add-value-status');
      const dtStr = document.getElementById('add-datetime').value;
      const valueStr = document.getElementById('add-value').value;
      statusEl.className = 'add-value-status';
      statusEl.textContent = '';
      if (!dtStr || valueStr === '') {
        statusEl.className = 'add-value-status err';
        statusEl.textContent = t('Bitte Datum/Uhrzeit und Wert angeben.');
        return;
      }
      // Die Uhrzeit des Feldes gilt in der Zeitzone des Servers, nicht des Browsers.
      const [, y, mo, d, h, mi, sec] = dtStr.match(/^(\d+)-(\d+)-(\d+)T(\d+):(\d+)(?::(\d+))?/).map(Number);
      const ts = ServerTime.toEpoch(y, mo, d, h, mi, sec || 0);
      const value = NumberFormat.parseStrict(valueStr);
      if (Number.isNaN(value)) {
        statusEl.className = 'add-value-status err';
        statusEl.textContent = t('Ungültiger Wert.');
        return;
      }
      try {
        const res = await fetch(`${BASE}/entities/${ENTITY_ID}/rows/add`, {
          method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ts, value}),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          statusEl.className = 'add-value-status err';
          statusEl.textContent = serverMessage(err, t('Hinzufügen fehlgeschlagen.'));
          return;
        }
        statusEl.className = 'add-value-status ok';
        // Der gespeicherte Wert im Format der Oberfläche: wer "1.234" schrieb und 1,234 meinte, sieht es sofort.
        statusEl.textContent = t('✓ Wert hinzugefügt: {value}', {value: value.toLocaleString(NumberFormat.LOCALE, {maximumFractionDigits: 10})});
        document.getElementById('add-value').value = '';
      } catch (e) {
        statusEl.className = 'add-value-status err';
        statusEl.textContent = t('Hinzufügen fehlgeschlagen.');
      }
    }

    // <input type="month"> liefert "2026-11". Browser ohne Monatsauswahl zeigen dort ein Textfeld, in das man auch
    // "11/2026" oder "11.2026" tippt. Ergebnis [Jahr, Monat] oder null, wenn sich kein Monat erkennen lässt.
    function parseMonth(text) {
      const value = text.trim();
      const yearFirst = value.match(/^(\d{4})[-/.](\d{1,2})$/);
      const monthFirst = value.match(/^(\d{1,2})[-/.](\d{4})$/);
      if (!yearFirst && !monthFirst) return null;
      const [year, month] = yearFirst ? [+yearFirst[1], +yearFirst[2]] : [+monthFirst[2], +monthFirst[1]];
      return month >= 1 && month <= 12 ? [year, month] : null;
    }

    // Verdichten: zweistufig wie die "Jetzt anwenden"-Aktionen unter
    // Housekeeping — erst eine rein lesende Vorschau (Zeilenzahl vorher/
    // geschätzt danach, siehe cleanup.preview_compact_raw_values()), der
    // eigentliche, nicht umkehrbare Lauf erscheint erst danach als eigener
    // Knopf, zusätzlich mit appConfirm() abgesichert.
    async function previewCompact(button) {
      const statusEl = document.getElementById('compact-value-status');
      const previewEl = document.getElementById('compact-preview');
      const startStr = document.getElementById('compact-start').value;
      const endStr = document.getElementById('compact-end').value;
      const target = document.getElementById('compact-target').value;
      statusEl.className = 'add-value-status';
      statusEl.textContent = '';
      previewEl.innerHTML = '';
      if (!startStr || !endStr) {
        statusEl.className = 'add-value-status err';
        statusEl.textContent = t('Bitte Zeitraum angeben.');
        return;
      }
      // Verdichtung arbeitet ausschließlich auf ganzen Kalendermonaten
      // (siehe _months_between() in cleanup.py) — die Felder sind deshalb
      // <input type="month">, nicht type="date"; ein Tag innerhalb des
      // Monats hätte ohnehin keinen Einfluss darauf, welche Archivdatei(en)
      // verdichtet werden.
      const start = parseMonth(startStr);
      const end = parseMonth(endStr);
      if (!start || !end) {
        statusEl.className = 'add-value-status err';
        statusEl.textContent = t('Monat nicht erkannt. Bitte als JJJJ-MM eingeben, z. B. 2026-11.');
        return;
      }
      const [startYear, startMonth] = start;
      const [endYear, endMonth] = end;
      // Monatsgrenzen in der Serverzone — dort liegen auch die Monatsarchive.
      const startTs = ServerTime.toEpoch(startYear, startMonth, 1);
      const endTs = ServerTime.toEpoch(endYear, endMonth + 1, 0, 23, 59, 59);
      if (endTs <= startTs) {
        statusEl.className = 'add-value-status err';
        statusEl.textContent = t('"Bis" muss nach "Von" liegen.');
        return;
      }
      // Bei dichten Sensoren rechnet der Server je Monat einige Sekunden: ohne Hinweis sieht das nach „passiert nichts“ aus.
      if (button) button.disabled = true;
      statusEl.textContent = t('Vorschau wird berechnet…');
      try {
        const res = await fetch(`${BASE}/entities/${ENTITY_ID}/rows/compact/preview`, {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({start_ts: startTs, end_ts: endTs, target_resolution: target}),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          statusEl.className = 'add-value-status err';
          statusEl.textContent = serverMessage(err, t('Vorschau fehlgeschlagen.'));
          return;
        }
        const data = await res.json();
        statusEl.textContent = '';
        if (data.months === 0) {
          previewEl.innerHTML =
            '<p class="hint" style="margin-top:12px;">' + t('Keine bereits archivierten, noch nicht (bzw. bei Zählern: nicht gröber) verdichteten Monate in diesem Zeitraum.') + '</p>';
          return;
        }
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn btn-danger';
        btn.textContent = t('Verdichten — nicht umkehrbar');
        btn.onclick = () => submitCompact(startTs, endTs, target, btn);
        previewEl.innerHTML =
          '<div class="stat-row" style="margin:12px 0;">' +
          `<div class="stat"><div class="label">${t('Zeilen aktuell')}</div><div class="value">${data.rows_before}</div></div>` +
          `<div class="stat"><div class="label">${t('Zeilen danach (geschätzt)')}</div><div class="value">${data.rows_after}</div></div>` +
          `<div class="stat"><div class="label">${t('Monate')}</div><div class="value">${data.months}</div></div>` +
          '</div>';
        previewEl.appendChild(btn);
      } catch (e) {
        statusEl.className = 'add-value-status err';
        statusEl.textContent = t('Vorschau fehlgeschlagen.');
      } finally {
        if (button) button.disabled = false;
      }
    }

    async function submitCompact(startTs, endTs, target, button) {
      const statusEl = document.getElementById('compact-value-status');
      const ok = await appConfirm(
        t('Werte im gewählten Zeitraum jetzt verdichten? Das lässt sich nicht rückgängig machen.'),
        {danger: true}
      );
      if (!ok) return;
      // Der Lauf dauert bei mehreren Monaten Sekunden und ist nicht umkehrbar: ohne Rückmeldung klickte man erneut
      // und bestätigte einen zweiten Lauf.
      if (button) button.disabled = true;
      statusEl.className = 'add-value-status';
      statusEl.textContent = t('Wird verdichtet …');
      try {
        const res = await fetch(`${BASE}/entities/${ENTITY_ID}/rows/compact`, {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({start_ts: startTs, end_ts: endTs, target_resolution: target}),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          statusEl.className = 'add-value-status err';
          statusEl.textContent = serverMessage(err, t('Verdichten fehlgeschlagen.'));
          return;
        }
        const data = await res.json();
        statusEl.className = 'add-value-status ok';
        statusEl.textContent =
          t('✓ {months} Monat(e) verdichtet, {before} → {after} Zeilen.', {months: data.months_compacted.length, before: data.rows_before, after: data.rows_after});
        document.getElementById('compact-preview').innerHTML = '';
      } catch (e) {
        statusEl.className = 'add-value-status err';
        statusEl.textContent = t('Verdichten fehlgeschlagen.');
      } finally {
        if (button) button.disabled = false;
      }
    }

    // Korrigieren: die Wert-Zelle einer Zeile wird per Klick auf den
    // Stift-Button zu einem Inline-Formular (Zahl-Feld + ✓/✗) — dieselbe
    // Zelle, kein separater Dialog, damit Zeitstempel/aktueller Wert der
    // Zeile beim Bearbeiten sichtbar bleiben. Bei Erfolg wird die ganze
    // Tabelle über #controls neu geladen (htmx.trigger), nicht nur die eine
    // Zeile lokal aktualisiert — einfacher, und Korrekturen sind kein
    // Vorgang, bei dem es auf jede Millisekunde ankäme.
    function startCorrect(btn) {
      // btn (Stift) sitzt in der ersten Spalte, .correct-value-cell (Wert)
      // in der dritten — closest() findet nur Vorfahren, deshalb hier über
      // die Zeile zur Geschwister-Zelle statt über eine (nicht vorhandene)
      // gemeinsame Elternschaft.
      const cell = btn.closest('tr').querySelector('.correct-value-cell');
      startCorrectCell(cell);
    }

    function startCorrectCell(cell) {
      if (cell.dataset.editing === 'true') {
        const open = cell.querySelector('input, select');
        open.focus();
        if (open.select) open.select();
        return;
      }
      const oldValue = cell.dataset.oldValue;
      cell._unit = cell.querySelector('.value-unit')?.cloneNode(true) ?? null;
      cell.dataset.editing = 'true';
      cell.replaceChildren();
      const wrapper = document.createElement('span');
      wrapper.className = 'correct-inline';
      // Zustands-Entitäten (ROADMAP 1.29): Auswahl aus den bekannten Zuständen
      // statt einer Zahl — der gespeicherte Wert ist ihr Index.
      const stateOptions = cell.closest('table').dataset.stateOptions;
      let input;
      if (stateOptions) {
        input = document.createElement('select');
        input.setAttribute('aria-label', t('Neuer Zustand'));
        for (const option of JSON.parse(stateOptions)) {
          const el = document.createElement('option');
          el.value = String(option.idx);
          el.textContent = option.label === option.text ? option.label : `${option.label} (${option.text})`;
          el.selected = Number(option.idx) === Math.round(Number(oldValue));
          input.append(el);
        }
      } else {
        input = document.createElement('input');
        input.type = 'number';
        input.step = 'any';
        input.value = oldValue;
      }
      const confirm = document.createElement('button');
      confirm.type = 'button';
      confirm.className = 'correct-confirm';
      confirm.title = t('Speichern');
      confirm.textContent = '✓';
      confirm.addEventListener('click', () => confirmCorrect(confirm));
      const cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.className = 'correct-cancel';
      cancel.title = t('Abbrechen');
      cancel.textContent = '✗';
      cancel.addEventListener('click', () => cancelCorrect(cell));
      wrapper.append(input, confirm, cancel);
      cell.append(wrapper);
      input.focus();
      // Beim Anklicken ist der alte Wert markiert: Tippen überschreibt ihn.
      if (input.select) input.select();
      updateCorrectBar();
    }

    // Mehrere Zeilen können gleichzeitig offen sein. Neu geladen wird erst,
    // wenn keine mehr offen ist — ein Neuladen würde sonst alle noch nicht
    // gespeicherten Eingaben der anderen Zeilen verwerfen.
    function openCorrectCells() {
      return [...document.querySelectorAll('.correct-value-cell[data-editing="true"]')];
    }

    function updateCorrectBar() {
      const bulk = document.getElementById('correct-bulk');
      if (!bulk) return;
      const n = openCorrectCells().length;
      bulk.hidden = n === 0;
      document.getElementById('correct-hint').hidden = n > 0;
      document.getElementById('correct-bulk-count').textContent = t('{count} in Bearbeitung', {count: n});
      document.getElementById('correct-save-all').textContent = t('Alle speichern ({count})', {count: n});
    }

    function cancelCorrect(cell) {
      if (openCorrectCells().length <= 1) { htmx.trigger('#controls', 'change'); return; }
      finishCorrectCell(cell, null);
    }

    function cancelAllCorrect() {
      htmx.trigger('#controls', 'change');
    }

    // Zelle ohne Neuladen zurück in die Anzeige: mit dem neuen Wert nach dem
    // Speichern, mit dem alten (newValue null) nach Abbrechen.
    function finishCorrectCell(cell, newValue) {
      const input = cell.querySelector('input, select');
      let text;
      if (newValue === null) {
        text = Number(cell.dataset.oldValue).toLocaleString(undefined, {maximumFractionDigits: 6});
      } else if (input.tagName === 'SELECT') {
        text = input.selectedOptions[0].textContent;
        cell.dataset.oldValue = String(newValue);
      } else {
        text = newValue.toLocaleString(undefined, {maximumFractionDigits: 6});
        cell.dataset.oldValue = String(newValue);
      }
      cell.replaceChildren(text);
      if (cell._unit) cell.append(' ', cell._unit);
      delete cell.dataset.editing;
      updateCorrectBar();
    }

    async function postCorrect(cell) {
      const input = cell.querySelector('input, select');
      const newValue = parseFloat(input.value);
      if (Number.isNaN(newValue)) { input.focus(); return false; }
      try {
        const res = await fetch(`${BASE}/entities/${ENTITY_ID}/rows/correct`, {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ts: parseFloat(cell.dataset.ts), old_value: parseFloat(cell.dataset.oldValue), new_value: newValue}),
        });
        if (!res.ok) {
          // Die Meldung des Servers (z. B. "Kein passender Rohwert gefunden") nicht verwerfen.
          postCorrect.message = serverMessage(await res.json().catch(() => ({})), '');
          return false;
        }
      } catch (e) {
        postCorrect.message = '';
        return false;
      }
      finishCorrectCell(cell, newValue);
      return true;
    }

    async function saveAllCorrect(btn) {
      btn.disabled = true;
      let failed = 0;
      for (const cell of openCorrectCells()) {
        if (!(await postCorrect(cell))) failed++;
      }
      btn.disabled = false;
      if (failed) { appAlert(postCorrect.message || t('Korrigieren fehlgeschlagen.')); return; }
      htmx.trigger('#controls', 'change');
    }

    async function confirmCorrect(btn) {
      const cell = btn.closest('.correct-value-cell');
      btn.disabled = true;
      if (!(await postCorrect(cell))) {
        if (cell.dataset.editing === 'true') appAlert(postCorrect.message || t('Korrigieren fehlgeschlagen.'));
        btn.disabled = false;
        return;
      }
      if (openCorrectCells().length === 0) htmx.trigger('#controls', 'change');
    }

    // range-field/offset-field (in #controls) sind die einzige Quelle der
    // Wahrheit für die Zeitraum-Navigation — setRange()/setOffset() schreiben
    // hinein und lösen "change" aus, wodurch #controls' bestehender
    // hx-trigger="change" den Reload übernimmt. Kein weiterer Zustand nötig:
    // beide Felder leben außerhalb des per htmx ausgetauschten Fragments und
    // bleiben darum über Swaps hinweg erhalten.
    //
    // Der Zeitraum-TYP (range) lebt zusätzlich noch reaktiv im .page-x-data
    // (siehe cleanup.html-Markup oben) — nicht als Ersatz für das Formularfeld
    // (das bleibt die Quelle der Wahrheit für den htmx-Request), sondern weil
    // _calendar_popover.html seine Sichtbarkeit (Monat-Auswahl/Pfeile/
    // Tage-Raster) per Alpine-Scope-Kette daraus liest (siehe dortiger
    // Kommentar) und calendarPicker()s pickerMode-Getter ebenfalls darauf
    // zugreift.
    function setRange(key) {
      const field = document.getElementById('range-field');
      // Zweitfunktion der schon aktiven Stufe: zurück auf die laufende
      // Periode — dieselbe Geste wie im übergeordneten Verlauf (setRange() in
      // entity_detail.js) und im Energiedashboard. Sie ersetzt den früheren
      // "Jetzt"-Knopf, der dauerhaft Platz in der Leiste belegte und die
      // meiste Zeit deaktiviert war. Steht die Ansicht schon auf "jetzt",
      // passiert wie bisher nichts.
      if (key === field.value) {
        if (parseInt(document.getElementById('offset-field').value || '0', 10) !== 0) setOffset(0);
        return;
      }
      resetPage();
      const pageData = Alpine.$data(document.querySelector('.page'));
      // Dieselbe stabile Zoom-Logik wie im übergeordneten Verlauf: Als Anker
      // dient das tatsächlich angezeigte Fenster. Der Anker bleibt auch über
      // grobe Zwischenstufen und "Gesamt" erhalten, damit z. B.
      // Tag→Monat→Stunde weiterhin zum ursprünglich gewählten Datum führt.
      const anchorMs = pageData.rangeAnchorMs ?? PeriodNavigation.anchorForWindow(
        pageData.windowStart, pageData.windowEnd, pageData.isCurrent
      );
      pageData.rangeAnchorMs = anchorMs;
      const nextOffset = key === 'all' ? 0 : PeriodNavigation.offsetForRange(key, anchorMs);
      document.getElementById('offset-field').value = String(nextOffset);
      document.querySelectorAll('#range-seg button').forEach(b => b.classList.toggle('active', b.dataset.range === key));
      pageData.range = key;
      field.value = key;
      field.dispatchEvent(new Event('change', {bubbles: true}));
    }
    function setOffset(v, preserveAnchor = false) {
      resetPage();  // ein anderes Zeitfenster hat eine andere Zeilenmenge
      if (!preserveAnchor) {
        const pageData = Alpine.$data(document.querySelector('.page'));
        pageData.rangeAnchorMs = null;
      }
      const field = document.getElementById('offset-field');
      field.value = Math.min(v, 0);
      field.dispatchEvent(new Event('change', {bubbles: true}));
    }
    function stepOffset(delta) {
      const current = parseInt(document.getElementById('offset-field').value || '0', 10);
      setOffset(current + delta);
    }
    // page-field analog zu offset-field: die Pager-Buttons im rows-table-Fragment
    // schreiben nur hierhin. Jeder andere Control, der die zugrunde liegende
    // Zeilenmenge ändert (Zeitraum, Filter, Zeilen/Seite), setzt page auf 1 zurück
    // — sonst könnte z. B. "Duplikate" mit nur 2 Treffern auf einer Seite 5 landen,
    // die es für diesen Filter gar nicht gibt.
    function resetPage() {
      document.getElementById('page-field').value = '1';
    }
    // Klick auf eine Spaltenüberschrift. Zeitstempel: neueste zuerst ↔ älteste zuerst. Wert: absteigend (findet verrutschte
    // Ziffern) → aufsteigend (findet Nullen) → wieder nach Zeit. Status: mit Befund zuerst → ohne Befund zuerst → nach Zeit.
    // Das Feld liegt wie page-field außerhalb des Fragments und bleibt über Swaps erhalten.
    const SORT_CYCLES = {
      time: {'': 'time_asc', time_asc: ''},
      value: {'': 'value_desc', value_desc: 'value_asc', value_asc: ''},
      status: {'': 'status_desc', status_desc: 'status_asc', status_asc: ''},
    };
    function toggleSort(column) {
      const field = document.getElementById('sort-field');
      // Eine Sortierung einer anderen Spalte beginnt bei dieser Spalte mit der ersten Stufe, bei der Zeit mit „neueste zuerst“.
      field.value = SORT_CYCLES[column][field.value] ?? (column === 'time' ? '' : SORT_CYCLES[column]['']);
      resetPage();
      field.dispatchEvent(new Event('change', {bubbles: true}));
    }
    function setPage(v) {
      document.getElementById('page-field').value = Math.max(1, v);
      document.getElementById('page-field').dispatchEvent(new Event('change', {bubbles: true}));
    }
    function stepPage(delta) {
      const current = parseInt(document.getElementById('page-field').value || '1', 10);
      setPage(current + delta);
    }
    function goToPage(input) {
      const total = parseInt(input.max || '1', 10);
      let v = parseInt(input.value, 10);
      if (!Number.isFinite(v)) v = 1;
      v = Math.min(Math.max(1, v), total);
      input.value = v;
      setPage(v);
    }
    // Vom Kalender-Widget (static/js/calendar-picker.js) beim Klick auf einen
    // Tag mit Daten aufgerufen — rechnet den gewählten Tag in "wie viele
    // Perioden des aktuell gewählten Zeitraum-Typs liegt er hinter der
    // jeweils laufenden Periode" um, dieselbe Offset-Definition wie
    // query._window() in query.py (0 = aktuell, -1 = eine Periode zurück, …),
    // pro Zeitraum-Typ an dessen eigener Kalendergrenze ausgerichtet
    // (Kalenderwoche Mo–So bei "week", Kalendermonat bei "month", …) —
    // inhaltlich identisch zu jumpToDate() in entity_detail.html. 12 Uhr ist
    // für Stunde/Tag ein stabiler Anker mitten im gewählten Datum und vermeidet
    // Randfälle an Sommerzeitwechseln.
    function jumpToDate(dateStr) {
      if (!dateStr) return;
      const rangeKey = document.getElementById('range-field').value;
      const [y, m, d] = dateStr.split('-').map(Number);
      const pageData = Alpine.$data(document.querySelector('.page'));
      pageData.rangeAnchorMs = PeriodNavigation.dayAnchor(y, m, d);
      const offset = rangeKey === 'all' ? 0 : PeriodNavigation.offsetForRange(rangeKey, pageData.rangeAnchorMs);
      setOffset(offset, true);
    }
    function updateSelectedCount() {
      // #rows-picked: im Verlauf gewählte Werte, die auf einer anderen Seite stehen (cleanup-course.js).
      const count = document.querySelectorAll('[name=ts]:checked, #rows-picked [name=ts]').length;
      const el = document.getElementById('selected-count');
      if (el) el.textContent = count;
      document.querySelectorAll('.needs-selection').forEach(btn => btn.disabled = count === 0);
      document.querySelectorAll('.needs-single').forEach(btn => btn.disabled = count !== 1);
      // Der Zählstand steht ohne Auswahl blass da (siehe .rows-actionbar in
      // pages/cleanup.css) — die Leiste bleibt, damit die Tabelle darunter
      // beim ersten Kreuz nicht wegrutscht, soll aber auch nicht so aussehen,
      // als läge dort etwas an.
      document.querySelectorAll('.rows-actionbar').forEach(bar => bar.classList.toggle('has-selection', count > 0));
    }
    // Header-Checkbox markiert/entmarkiert alle Zeilen der aktuell angezeigten
    // Seite (serverseitiges Paging hier, Abschnitt 04/10 — im DOM stehen ohnehin
    // nur die Zeilen der aktuellen Seite, "alle" und "alle dieser Seite" sind
    // hier also dasselbe).
    function toggleAllRows(headerCheckbox) {
      document.querySelectorAll('#rows-table [name=ts]').forEach(cb => { cb.checked = headerCheckbox.checked; });
      updateSelectedCount();
    }
    document.body.addEventListener('change', e => { if (e.target.name === 'ts') updateSelectedCount(); });
    document.body.addEventListener('htmx:afterSwap', updateSelectedCount);

    // Zählersprung ausgleichen (counter-jump.js): am Ausreißer, über die Auswahl in der Aktionsleiste, und „Rückgängig“.
    // Nach dem Neuladen der Liste: Meldung darüber und Fokus auf „Rückgängig“ bzw. die Zeile des Sprungs.
    let jumpNotice = null;
    function reloadAfterJump(text, ts, balanced) {
      jumpNotice = {text, ts, balanced};
      const list = document.getElementById('rows-table');
      list.querySelectorAll('[name=ts]:checked').forEach(box => { box.checked = false; box.dispatchEvent(new Event('change', {bubbles: true})); });
      htmx.trigger('#controls', 'change');
    }
    document.body.addEventListener('htmx:afterSwap', event => {
      if (!jumpNotice || !event.target || event.target.id !== 'rows-table') return;
      const {text, ts, balanced} = jumpNotice;
      jumpNotice = null;
      const table = event.target;
      const flash = document.createElement('p');
      flash.className = 'rows-flash';
      flash.setAttribute('role', 'status');
      flash.tabIndex = -1;
      flash.textContent = text;
      table.querySelector('.rows-actionbar').before(flash);
      let undo = [...table.querySelectorAll('[data-jump-undo]')].find(button => Number(button.dataset.jumpUndo) === ts);
      if (balanced && !undo) {
        // Der Filter zeigt die Zeile nicht mehr (kein Ausreißer mehr): „Rückgängig“ steht dann hier.
        undo = document.createElement('button');
        undo.type = 'button';
        undo.className = 'flag-link';
        undo.dataset.jumpUndo = ts;
        undo.textContent = t('Rückgängig');
        flash.append(' ', undo);
      }
      (balanced ? undo : flash).focus({preventScroll: true});
    });
    document.body.addEventListener('click', async event => {
      const undo = event.target.closest('[data-jump-undo]');
      if (undo) {
        undo.disabled = true;
        const ts = Number(undo.dataset.jumpUndo);
        if (await CounterJump.undo(ENTITY_ID, ts)) reloadAfterJump(t('Ausgleich zurückgenommen.'), ts, false);
        else undo.disabled = false;
        return;
      }
      const button = event.target.closest('[data-jump-ts], [data-jump-picked]');
      if (!button) return;
      const picked = document.querySelector('[name=ts]:checked, #rows-picked [name=ts]');
      CounterJump.open({
        entity: ENTITY_ID, ts: button.dataset.jumpTs || picked.value.split(':')[0], trigger: button,
        name: document.querySelector('.h1-row h1').textContent.trim(),
        done: entry => reloadAfterJump(
          t('Sprung ausgeglichen. {value} zählen nicht mehr als Verbrauch.', {value: entry.labels.offset}), entry.ts, true),
      });
    });

    // Scheitert eine Aktion, die in die Zeilentabelle schreibt (400 bei zu vielen Feldern, 503 bei
    // gesperrtem Speicher, 404, Verbindungsabbruch), tauscht htmx nichts aus: der Klick blieb ohne
    // Rückmeldung. Der Hinweis steht über der Tabelle und verschwindet beim nächsten erfolgreichen Laden.
    function showRowsError(event) {
      const target = event.detail && event.detail.target;
      if (!target || target.id !== 'rows-table') return;
      let box = document.getElementById('rows-error');
      if (!box) {
        box = document.createElement('p');
        box.id = 'rows-error';
        box.className = 'add-value-status err';
        box.setAttribute('role', 'alert');
        target.parentNode.insertBefore(box, target);
      }
      const status = event.detail.xhr && event.detail.xhr.status;
      box.textContent = status === 503
        ? t('Der Speicher ist gerade belegt (Sicherung oder Import). Bitte gleich noch einmal versuchen.')
        : t('Die Aktion ist fehlgeschlagen. Bitte die Seite neu laden und den Stand prüfen.');
    }
    ['htmx:responseError', 'htmx:sendError', 'htmx:timeout'].forEach(name => document.body.addEventListener(name, showRowsError));
    document.body.addEventListener('htmx:afterSwap', event => {
      const box = document.getElementById('rows-error');
      if (box && event.target && event.target.id === 'rows-table') box.remove();
    });

    // Die Kennzahl-Spalten (je Kennzahl, NICHT das Tag-Feld — das hat eine
    // feste CSS-Breite, siehe .entity-stats-tag) sollen zwischen "Gesamter
    // Zeitraum" und der ausgewählten Periode exakt fluchten, obwohl beide
    // Zeilen eigene, unabhängig breite Boxen sind (kein <table>, das Spalten
    // automatisch über Zeilen hinweg ausrichten würde). Deshalb hier per JS:
    // Inline-Breiten zurücksetzen, dann je Spaltenindex die breitere der
    // beiden Zellen messen und beiden dieselbe Breite geben.
    function alignEntityStatsColumns() {
      const container = document.getElementById('rows-summary');
      if (!container) return;
      const rows = Array.from(container.children).filter(el => el.classList.contains('entity-stats'));
      if (rows.length < 2) return;
      // erstes Kind je Zeile ist .entity-stats-tag (feste Breite) — ab Index 1.
      const cellRows = rows.map(row => Array.from(row.children).slice(1));
      const colCount = Math.min(...cellRows.map(cells => cells.length));
      cellRows.forEach(cells => cells.forEach(cell => { cell.style.width = ''; }));
      for (let i = 0; i < colCount; i++) {
        const widest = Math.max(...cellRows.map(cells => cells[i].getBoundingClientRect().width));
        cellRows.forEach(cells => { cells[i].style.width = Math.ceil(widest) + 'px'; });
      }
    }
    document.body.addEventListener('htmx:afterSwap', alignEntityStatsColumns);

    // Status-Badge-Tooltips: siehe Kommentar bei .js-tooltip oben — ein an
    // <body> gehängtes fixed-Element statt des CSS-::after, damit lange
    // Begründungstexte (Vorwert, betroffene Werte) nicht von der scrollbaren
    // Rohwert-Tabelle abgeschnitten werden. Event-Delegation auf document,
    // weil #rows-table bei jeder Filter-/Seiten-Änderung per htmx neu
    // eingesetzt wird.
    (function () {
      let tip = null;
      let tipTimer = null;
      function ensureTip() {
        if (!tip) {
          tip = document.createElement('div');
          tip.className = 'js-tooltip';
          document.body.appendChild(tip);
        }
        return tip;
      }
      function showTip(badge) {
        const text = badge.getAttribute('data-tooltip');
        if (!text) return;
        const el = ensureTip();
        el.textContent = text;
        el.classList.add('open');
        const anchor = badge.getBoundingClientRect();
        const box = el.getBoundingClientRect();
        let left = Math.min(anchor.left, window.innerWidth - box.width - 8);
        left = Math.max(8, left);
        let top = anchor.top - box.height - 6;
        if (top < 8) top = anchor.bottom + 6;
        el.style.left = left + 'px';
        el.style.top = top + 'px';
      }
      function hideTip() {
        if (tipTimer) {
          clearTimeout(tipTimer);
          tipTimer = null;
        }
        if (tip) tip.classList.remove('open');
      }
      document.addEventListener('mouseover', e => {
        const badge = e.target.closest('.flag-badge[data-tooltip]');
        if (badge) {
          if (tipTimer) clearTimeout(tipTimer);
          tipTimer = setTimeout(() => {
            tipTimer = null;
            showTip(badge);
          }, 600);
        }
      });
      document.addEventListener('mouseout', e => {
        const badge = e.target.closest('.flag-badge[data-tooltip]');
        if (badge) hideTip();
      });
      document.addEventListener('scroll', hideTip, true);
    })();

    // Direkteinstieg aus dem Markierungs-Menü des Entitäts-Charts
    // (…/cleanup?undo=1): die Rückgängig-Vorschau gleich aufklappen, statt den
    // Nutzer den Knopf suchen zu lassen. Genau dafür verweist das Menü
    // hierher — die Vorschau zeigt die betroffenen Zeilen, bevor irgendetwas
    // passiert, während eine Rückfrage im Menü nur eine Zahl nennen könnte
    // (und die letzte Charge kann sechsstellig sein).
    //
    // Warum ein Warteschritt und nicht einfach der erste htmx-Austausch: die
    // Zeilentabelle wird beim Seitenaufbau ZWEIMAL geholt. Erst durch
    // hx-trigger="load" auf #controls, und gleich darauf noch einmal, weil das
    // frisch eingesetzte Fragment das Seitengrößen-Feld schreibt und damit ein
    // "change" auslöst — sichtbar an den beiden /rows-Anfragen, von denen nur
    // die zweite page_size trägt. Wer die Vorschau nach dem ERSTEN Austausch
    // öffnet, sieht sie vom zweiten sofort wieder überschrieben; am laufenden
    // Stand war genau das der Fall, und es sah aus, als hätte der Klick nie
    // stattgefunden. Deshalb erst öffnen, wenn kurz kein Austausch mehr kam.
    if (new URLSearchParams(location.search).get('undo') === '1') {
      let warte = null;
      const versuche = () => {
        const knopf = document.getElementById('undo-preview-btn');
        if (!knopf) return;
        // Deaktiviert heißt: es gibt gar keine Löschung zum Rückgängigmachen.
        // Dann ist der Direkteinstieg gegenstandslos, aber erledigt.
        if (!knopf.disabled) knopf.click();
        document.body.removeEventListener('htmx:afterSwap', beobachte);
      };
      const beobachte = (e) => {
        if (!e.target || e.target.id !== 'rows-table') return;
        clearTimeout(warte);
        warte = setTimeout(versuche, 300);
      };
      document.body.addEventListener('htmx:afterSwap', beobachte);
      // Falls die Tabelle schon steht, bevor diese Datei ausgeführt wird.
      if (document.getElementById('undo-preview-btn')) warte = setTimeout(versuche, 300);
    }
