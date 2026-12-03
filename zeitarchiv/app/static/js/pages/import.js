    function showImportTab(name) {
      const url = new URL(window.location.href);
      // "reports" lädt serverseitig gefiltert/paginiert — braucht deshalb
      // einen vollen Reload statt des rein clientseitigen Umschaltens wie bei
      // Symcon/CSV/Home Assistant (deren Inhalt schon beim ersten Laden der
      // Seite mitgerendert wird).
      if (name === 'reports' && url.searchParams.get('tab') !== 'reports') {
        url.searchParams.set('tab', 'reports');
        window.location.href = url;
        return;
      }
      document.getElementById('tab-symcon').style.display = name === 'symcon' ? '' : 'none';
      document.getElementById('tab-csv').style.display = name === 'csv' ? '' : 'none';
      document.getElementById('tab-ha').style.display = name === 'ha' ? '' : 'none';
      document.getElementById('tab-vm').style.display = name === 'vm' ? '' : 'none';
      document.getElementById('tab-influxdb').style.display = name === 'influxdb' ? '' : 'none';
      document.getElementById('tab-reports').style.display = name === 'reports' ? '' : 'none';
      document.getElementById('tab-btn-symcon').classList.toggle('active', name === 'symcon');
      document.getElementById('tab-btn-csv').classList.toggle('active', name === 'csv');
      document.getElementById('tab-btn-ha').classList.toggle('active', name === 'ha');
      document.getElementById('tab-btn-vm').classList.toggle('active', name === 'vm');
      document.getElementById('tab-btn-influxdb').classList.toggle('active', name === 'influxdb');
      document.getElementById('tab-btn-reports').classList.toggle('active', name === 'reports');
      if (name === 'ha') url.searchParams.delete('tab');  // Standardreiter
      else url.searchParams.set('tab', name);
      history.replaceState(null, '', url);
    }

    function stepReportsPage(delta) {
      const form = document.getElementById('report-filter');
      const page = document.getElementById('report-page');
      if (!form || !page) return;
      page.value = Math.max(1, REPORTS_PAGE + delta);
      form.submit();
    }

    function jumpReportsPage(v) {
      const form = document.getElementById('report-filter');
      const page = document.getElementById('report-page');
      if (!form || !page) return;
      page.value = v;
      form.submit();
    }

    function goToReportsPage(input) {
      const total = parseInt(input.max || '1', 10);
      let v = parseInt(input.value, 10);
      if (!Number.isFinite(v)) v = 1;
      v = Math.min(Math.max(1, v), total);
      input.value = v;
      jumpReportsPage(v);
    }

    function resetReportsPage() {
      const form = document.getElementById('report-filter');
      const page = document.getElementById('report-page');
      if (!form || !page) return;
      page.value = 1;
      form.submit();
    }

    // Quelle-/Status-Dropdowns nutzen das gemeinsame static/js/dd-picker.js
    // (toggleDDPicker/selectDDOption) — hier nur noch resetReportsPage() als
    // zusätzlicher Effekt bei der Auswahl, siehe onclick in _reports_panel.html.

    async function confirmReportsDelete(event, form) {
      event.preventDefault();
      const confirmed = await appConfirm(
        t('Alle Import-Reports endgültig löschen? Diese Aktion lässt sich nicht rückgängig machen.'),
        {danger: true, confirmLabel: t('Alle Reports löschen')}
      );
      if (confirmed) form.submit();
    }

    function toggleCustomTsPattern(value) {
      const field = document.getElementById('custom-ts-pattern-field');
      if (field) field.style.display = value === 'custom' ? '' : 'none';
    }

    function selectMappingValue(input) {
      if (input.value) input.select();
    }

    function clearMapping(button) {
      const input = button.closest('.map-picker').querySelector('.map-input');
      input.value = '';
      input.dispatchEvent(new Event('input', {bubbles: true}));
      input.dispatchEvent(new Event('change', {bubbles: true}));
      input.focus();
      if (typeof input.showPicker === 'function') {
        try { input.showPicker(); } catch (e) {}
      }
    }

    function normalizeUnit(unit) {
      return String(unit || '').trim().toLocaleLowerCase('de-DE').replace(/\s+/g, '');
    }

    const UNIT_SCALES = {
      'lx': ['illuminance', 1], 'klx': ['illuminance', 1000],
      'w': ['power', 1], 'kw': ['power', 1000],
      'wh': ['energy', 1], 'kwh': ['energy', 1000], 'mwh': ['energy', 1000000],
      'v': ['voltage', 1], 'kv': ['voltage', 1000],
      'a': ['current', 1], 'ma': ['current', 0.001],
      'l': ['volume', 1], 'liter': ['volume', 1], 'm³': ['volume', 1000]
    };

    function suggestedFactor(sourceUnit, targetUnit) {
      const source = UNIT_SCALES[normalizeUnit(sourceUnit)];
      const target = UNIT_SCALES[normalizeUnit(targetUnit)];
      if (!source || !target || source[0] !== target[0]) return 1;
      return source[1] / target[1];
    }

    // Tooltip (Friendly Name + Entitäts-ID) über der HA-Zuordnung — dieselbe
    // .entity-tooltip-Optik wie überall sonst in der App, aber erst nach
    // Auswahl per JS befüllt statt fix beim Rendern, weil map-input erst zur
    // Laufzeit einen Wert bekommt. textContent statt innerHTML-Strings, damit
    // Friendly Names mit Sonderzeichen nicht als Markup interpretiert werden;
    // ein leer gelassener Tooltip bleibt dank .entity-tooltip:empty (app.css)
    // unsichtbar, solange keine Entität gewählt ist.
    function updateMapTooltip(input, option) {
      const tooltip = input.closest('.map-picker')?.querySelector('.entity-tooltip');
      if (!tooltip) return;
      tooltip.innerHTML = '';
      if (option && input.value && input.value !== '__ignore__') {
        const strong = document.createElement('strong');
        strong.textContent = option.textContent;
        const code = document.createElement('code');
        code.textContent = input.value;
        tooltip.append(strong, code);
      }
    }

    function updateUnitCheck(input) {
      const row = input.closest('tr[data-variable-id]');
      if (!row) return;
      // Nur die Zähler der Filterleiste mitführen; die Sichtbarkeit ändert sich erst beim nächsten
      // Filterklick, sonst verschwindet die Zeile, während man die Entität noch auswählt.
      if (symconFilter) setTimeout(() => symconFilter.render(), 0);
      const panel = row.querySelector('.unit-conversion');
      const factor = row.querySelector('.factor-input');
      const option = Array.from(document.querySelectorAll('#entity-datalist option'))
        .find(candidate => candidate.value === input.value);
      updateMapTooltip(input, option);
      const sourceUnit = row.dataset.symconUnit || '';
      const targetUnit = option ? option.dataset.unit || '' : '';
      const mismatch = sourceUnit && targetUnit && normalizeUnit(sourceUnit) !== normalizeUnit(targetUnit);
      const targetChanged = factor.dataset.target !== input.value;
      if (targetChanged) {
        factor.dataset.target = input.value;
        delete factor.dataset.userEdited;
        factor.value = mismatch ? String(suggestedFactor(sourceUnit, targetUnit)) : '1';
      }
      panel.hidden = !mismatch;
      if (mismatch) {
        panel.querySelector('.unit-warning').textContent =
          t('Einheiten stimmen nicht überein: {source} → {target}', {source: sourceUnit, target: targetUnit});
      } else if (!factor.dataset.userEdited) {
        factor.value = '1';
      }
    }

    async function confirmSymconDelete(event, form) {
      event.preventDefault();
      const confirmed = await appConfirm(
        t('Hochgeladene Symcon-Quelldaten einschließlich der optionalen settings.json wirklich löschen? Bereits importierte Zeitarchiv-Daten bleiben erhalten.'),
        {danger: true, confirmLabel: t('Quelldaten löschen')}
      );
      if (confirmed) form.submit();
    }

    // Beide Uploadfelder sind echte Tastaturziele. Delegiert binden, damit
    // auch die per htmx neu eingesetzte CSV-Dropzone weiter funktioniert.
    document.addEventListener('keydown', (e) => {
      const zone = e.target.closest && e.target.closest('.dropzone');
      if (!zone || (e.key !== 'Enter' && e.key !== ' ')) return;
      const input = zone.querySelector('input[type="file"]');
      if (!input) return;
      e.preventDefault();
      input.click();
    });

    // CSV-Dropzone: delegierte Events auf document statt direkter Bindung ans
    // Element — #csv-section wird nach jedem Upload/Löschen/Vorschau-Wechsel
    // per htmx neu ins DOM geswapped, eine direkte addEventListener-Bindung
    // wäre nach dem ersten Swap tot. Der eigentliche Upload läuft komplett über
    // htmx (hx-post mit hx-encoding="multipart/form-data" auf dem File-Input,
    // siehe _csv_import_section.html) — hier wird nur die gedroppte Datei ins
    // Input geschrieben und ein change-Event ausgelöst, damit htmx die Datei
    // aufnimmt; die reine Klick-Auswahl deckt das umschließende <label> nativ ab.
    ['dragover', 'dragleave', 'drop'].forEach(evt => {
      document.addEventListener(evt, (e) => {
        const zone = e.target.closest && e.target.closest('#csv-dropzone');
        if (!zone) return;
        e.preventDefault();
        if (evt === 'dragover') zone.classList.add('dragging');
        if (evt === 'dragleave') zone.classList.remove('dragging');
        if (evt === 'drop') {
          zone.classList.remove('dragging');
          const input = document.getElementById('csv-file-input');
          if (input && e.dataTransfer.files.length) {
            input.files = e.dataTransfer.files;
            input.dispatchEvent(new Event('change', { bubbles: true }));
          }
        }
      });
    });

    // Drag & Drop + Klick-Auswahl fürs Upload-Feld — reines <input type="file">
    // in einem <label> deckt "klicken zum Auswählen" schon ab, die Events hier
    // sind nur für den Drop-Fall und die visuelle Rückmeldung nötig. Der
    // eigentliche Upload läuft über XMLHttpRequest statt eines normalen
    // Formular-Submits, weil nur XHR (nicht fetch) Fortschritts-Events beim
    // Hochladen liefert — bei ZIPs mit mehreren hundert MB sonst ein "hängt
    // das jetzt?"-Moment ohne jede Rückmeldung.
    // uploadArea/pollUploadProgress bewusst außerhalb von "if (dropzone)": beim
    // Aufruf von /import auf einen bereits entpackten, aber noch nicht
    // gescannten Ordner (z. B. nach einem Server-Neustart) rendert die Seite
    // direkt die Scan-Fortschrittsanzeige ohne Dropzone — braucht das Polling
    // trotzdem, nur ohne den Upload-Teil davor.
    const uploadArea = document.getElementById('upload-area');

    function appendUploadError(container, message, fullWidth = false) {
      const error = document.createElement('div');
      error.className = 'upload-error';
      if (fullWidth) error.style.width = '100%';
      error.textContent = String(message);
      container.appendChild(error);
    }

    function renderUploadProgress(container, labelText, percent, detailText, uploadMode = false) {
      container.replaceChildren();
      const box = document.createElement('div');
      box.className = 'upload-progress';
      const label = document.createElement('div');
      label.className = 'label';
      const labelSpan = document.createElement('span');
      labelSpan.textContent = labelText;
      const percentLabel = document.createElement('strong');
      percentLabel.textContent = percent === null ? '' : percent + '%';
      if (uploadMode) percentLabel.id = 'upload-percent';
      label.append(labelSpan, percentLabel);
      const bar = document.createElement('div');
      bar.className = 'bar';
      const fill = document.createElement('div');
      fill.className = 'bar-fill';
      if (uploadMode) fill.id = 'upload-bar';
      fill.style.width = (percent === null ? 100 : percent) + '%';
      if (percent === null) fill.style.opacity = '.4';
      bar.appendChild(fill);
      box.append(label, bar);
      if (detailText) {
        const detail = document.createElement('p');
        detail.className = 'filename';
        detail.textContent = detailText;
        box.appendChild(detail);
      }
      container.appendChild(box);
      return { fill, percentLabel };
    }

    // Nach dem reinen Byte-Upload läuft Entpacken + Scannen serverseitig im
    // Hintergrund weiter (bei tausenden Dateien nicht mehr trivial schnell) —
    // hier per fetch()-Polling verfolgt, mit eigenem Schritt-Label je Phase,
    // statt die Fortschrittsanzeige nach dem Upload einfach einfrieren zu lassen.
    const PHASE_LABELS = { extracting: t('Wird entpackt'), scanning: t('Scanne Variablen') };
    // Ein einzelner Aussetzer (Netz, 502 vom Proxy) beendete das Abfragen früher still, und die Leiste fror ein.
    // Jetzt wird mit wachsendem Abstand weiter gefragt und erst nach mehreren Fehlschlägen eine Meldung gezeigt;
    // das Entpacken läuft auf dem Server ohnehin weiter.
    const MAX_POLL_FAILURES = 6;
    function pollUploadProgress(failures = 0) {
      fetch('import/upload-progress').then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      }).then(state => {
        if (state.phase === 'done') {
          location.reload();
          return;
        }
        if (state.phase === 'error') {
          appendUploadError(uploadArea, state.error);
          return;
        }
        const label = PHASE_LABELS[state.phase] || t('Wird verarbeitet');
        const pct = state.total ? Math.round((state.done / state.total) * 100) : null;
        const stepNum = state.phase === 'scanning' ? '2/2' : '1/2';
        renderUploadProgress(
          uploadArea,
          t('Schritt {step} · {label}…', {step: stepNum, label}),
          pct,
          state.total ? t('{done} von {total}', {done: state.done, total: state.total}) : ''
        );
        setTimeout(pollUploadProgress, 400);
      }).catch(() => {
        if (failures + 1 >= MAX_POLL_FAILURES) {
          appendUploadError(uploadArea, t('Der Fortschritt lässt sich nicht mehr abrufen. Das Entpacken läuft im Hintergrund weiter; lade die Seite in einer Weile neu.'));
          return;
        }
        setTimeout(() => pollUploadProgress(failures + 1), Math.min(400 * 2 ** failures, 5000));
      });
    }

    const dropzone = document.getElementById('dropzone');
    if (dropzone) {
      const input = document.getElementById('zip-input');

      let uploading = false;

      function uploadZip(file) {
        // Eine zweite Datei während des Uploads startete einen parallelen Upload auf denselben Fortschrittsstand.
        if (uploading) return;
        uploading = true;
        input.disabled = true;
        const progress = renderUploadProgress(
          uploadArea,
          t('Wird hochgeladen…'),
          0,
          `${file.name} · ${NumberFormat.fmt(file.size / 1024 / 1024, 1)} MB`,
          true
        );
        const bar = progress.fill;
        const percentLabel = progress.percentLabel;

        const formData = new FormData();
        formData.append('file', file);
        const xhr = new XMLHttpRequest();
        xhr.open('POST', 'import/upload');
        xhr.upload.addEventListener('progress', (e) => {
          if (!e.lengthComputable) return;
          const pct = Math.round((e.loaded / e.total) * 100);
          bar.style.width = pct + '%';
          percentLabel.textContent = pct + '%';
        });
        xhr.onload = () => {
          if (xhr.status === 200) {
            pollUploadProgress();
          } else {
            // Ohne JSON-"detail" (z. B. 413/502 von einem Proxy) wäre der Statuscode
            // sonst der einzige Hinweis auf die Ursache.
            let message = `${t('ZIP konnte nicht verarbeitet werden.')} (HTTP ${xhr.status}${xhr.statusText ? ' ' + xhr.statusText : ''})`;
            try { message = JSON.parse(xhr.responseText).detail || message; } catch (e) {}
            uploading = false;
            input.disabled = false;
            appendUploadError(uploadArea, message);
          }
        };
        xhr.onerror = () => {
          uploading = false;
          input.disabled = false;
          appendUploadError(uploadArea, t('Upload fehlgeschlagen — Verbindung unterbrochen.'));
        };
        xhr.send(formData);
      }

      input.addEventListener('change', () => { if (input.files.length) uploadZip(input.files[0]); });
      ['dragover', 'dragleave', 'drop'].forEach(evt => dropzone.addEventListener(evt, e => e.preventDefault()));
      dropzone.addEventListener('dragover', () => dropzone.classList.add('dragging'));
      dropzone.addEventListener('dragleave', () => dropzone.classList.remove('dragging'));
      dropzone.addEventListener('drop', (e) => {
        dropzone.classList.remove('dragging');
        if (e.dataTransfer.files.length) uploadZip(e.dataTransfer.files[0]);
      });
    }

    // CSV-Upload — dieselbe XHR-Mechanik wie der ZIP-Upload oben, aus
    // demselben Grund: nur XMLHttpRequest liefert Fortschritts-Events beim
    // Hochladen. Bis 0.84.0 hing hier ein hx-post direkt am Dateifeld; eine
    // CSV-Datei darf aber bis 256 MiB groß sein (MAX_CSV_UPLOAD_BYTES), und
    // die Dropzone stand währenddessen völlig unverändert da.
    //
    // Unterschied zum ZIP: Danach folgt keine serverseitige Hintergrundarbeit,
    // die noch zu verfolgen wäre — die Antwort IST bereits der fertige
    // Konfigurationsabschnitt. Deshalb kein Polling, sondern der Austausch von
    // #csv-section, wie ihn vorher htmx erledigt hat.
    //
    // Delegation an document statt fester Listener: #csv-section wird von htmx
    // bei jeder Änderung an Trennzeichen/Spalten komplett ersetzt, angeheftete
    // Listener wären danach weg.
    function csvUploadArea() {
      return document.getElementById('csv-upload-area');
    }

    function uploadCsv(file) {
      const area = csvUploadArea();
      if (!area) return;
      const progress = renderUploadProgress(
        area,
        t('Wird hochgeladen…'),
        0,
        `${file.name} · ${NumberFormat.fmt(file.size / 1024 / 1024, 1)} MB`,
        true
      );
      const formData = new FormData();
      formData.append('file', file);
      const xhr = new XMLHttpRequest();
      xhr.open('POST', 'import/csv/upload');
      xhr.upload.addEventListener('progress', (e) => {
        if (!e.lengthComputable) return;
        const pct = Math.round((e.loaded / e.total) * 100);
        progress.fill.style.width = pct + '%';
        progress.percentLabel.textContent = pct + '%';
      });
      xhr.onload = () => {
        const section = document.getElementById('csv-section');
        if (xhr.status === 200 && section) {
          // Genau der Austausch, den vorher hx-target/hx-swap gemacht haben.
          // htmx.process() ist dabei Pflicht: Die eingesetzte Antwort enthält
          // selbst wieder hx-*-Attribute (Vorschau, Dry Run, Import), die
          // sonst tote Buttons wären.
          section.outerHTML = xhr.responseText;
          const neu = document.getElementById('csv-section');
          if (neu && window.htmx) window.htmx.process(neu);
          return;
        }
        let message = t('Bitte eine CSV-Datei hochladen.');
        try { message = JSON.parse(xhr.responseText).detail || message; } catch (e) {}
        if (window.appAlert) window.appAlert(message);
        renderCsvDropzoneFallback(area);
      };
      xhr.onerror = () => {
        if (window.appAlert) window.appAlert(t('Upload fehlgeschlagen — Verbindung unterbrochen.'));
        renderCsvDropzoneFallback(area);
      };
      xhr.send(formData);
    }

    // Nach einem Fehlschlag muss die Dropzone zurück — die Fortschrittsanzeige
    // hat sie ersetzt, und ein Seitenreload nur wegen einer falschen Datei wäre
    // unverhältnismäßig. Serverseitig gerendert wird sie beim nächsten
    // regulären Aufruf ohnehin wieder.
    function renderCsvDropzoneFallback(area) {
      area.replaceChildren();
      const label = document.createElement('label');
      label.className = 'dropzone';
      label.id = 'csv-dropzone';
      label.setAttribute('for', 'csv-file-input');
      label.setAttribute('role', 'button');
      label.tabIndex = 0;
      const zeile = document.createElement('p');
      zeile.textContent = t('CSV-Datei hierher ziehen oder klicken zum Auswählen');
      const feld = document.createElement('input');
      feld.type = 'file';
      feld.name = 'file';
      feld.id = 'csv-file-input';
      feld.accept = '.csv';
      feld.style.display = 'none';
      label.append(zeile, feld);
      area.appendChild(label);
    }

    document.addEventListener('change', (event) => {
      const feld = event.target.closest && event.target.closest('#csv-file-input');
      if (feld && feld.files && feld.files.length) uploadCsv(feld.files[0]);
    });

    ['dragover', 'dragleave', 'drop'].forEach((name) => {
      document.addEventListener(name, (event) => {
        const zone = event.target.closest && event.target.closest('#csv-dropzone');
        if (!zone) return;
        event.preventDefault();
        if (name === 'dragover') zone.classList.add('dragging');
        else zone.classList.remove('dragging');
        if (name === 'drop' && event.dataTransfer.files.length) uploadCsv(event.dataTransfer.files[0]);
      });
    });

    // settings.json-Zusatz-Upload: anders als der ZIP-Upload synchron ohne
    // eigene Fortschrittsanzeige (reiner JSON-Text, Parsen dauert Millisekunden)
    // — bei Erfolg lädt die Seite neu, damit die Namensspalte + der Wegfall
    // dieses Hinweises serverseitig gerendert erscheinen statt es hier per JS
    // nachzubauen.
    function uploadSettingsJson(file) {
      const hint = document.getElementById('settings-hint');
      const formData = new FormData();
      formData.append('file', file);
      fetch('import/settings-upload', { method: 'POST', body: formData }).then(async (r) => {
        if (r.ok) {
          location.reload();
          return;
        }
        let message = t('settings.json konnte nicht verarbeitet werden.');
        try { message = (await r.json()).detail || message; } catch (e) {}
        appendUploadError(hint, message, true);
      }).catch(() => {
        appendUploadError(hint, t('Upload fehlgeschlagen — Verbindung unterbrochen.'), true);
      });
    }

    // Markieren-Checkbox: sortiert die Zeile rein clientseitig an den
    // Tabellenanfang (bzw. zurück in die ID-Reihenfolge beim Entmarkieren) —
    // reine Navigationshilfe bei vielen erkannten Variablen, entscheidet nicht
    // über den Import (das macht weiterhin die Zuordnung in der letzten Spalte).
    function onMarkChange(checkbox) {
      checkbox.closest('tr').classList.toggle('marked', checkbox.checked);
      refreshMarkedRows();
    }

    // Header-Checkbox markiert/entmarkiert alle Zeilen der aktuell sichtbaren
    // Seite (clientseitiges Paging hier, Abschnitt 04/10 — anders als bei
    // Bereinigung bleiben ausgeblendete Zeilen im DOM, deshalb nur die
    // tatsächlich sichtbaren umschalten, nicht den ganzen Datensatz).
    function toggleAllImportRows(headerCheckbox) {
      const table = document.getElementById('import-table');
      if (!table) return;
      Array.from(table.querySelectorAll('tr[data-variable-id]')).forEach(row => {
        if (row.style.display === 'none') return;
        const cb = row.querySelector('.mark-checkbox');
        if (!cb) return;
        cb.checked = headerCheckbox.checked;
        row.classList.toggle('marked', headerCheckbox.checked);
      });
      refreshMarkedRows();
    }

    function refreshMarkedRows() {
      const table = document.getElementById('import-table');
      const rows = Array.from(table.querySelectorAll('tr[data-variable-id]'));
      rows.sort((a, b) => {
        const aMarked = a.classList.contains('marked');
        const bMarked = b.classList.contains('marked');
        if (aMarked !== bMarked) return aMarked ? -1 : 1;
        return Number(a.dataset.variableId) - Number(b.dataset.variableId);
      });
      rows.forEach(r => r.parentNode.appendChild(r));
      const markedCount = table.querySelectorAll('tr.marked').length;
      if (symconFilter) symconFilter.render();  // Zähler „Markiert“
      const chip = document.getElementById('marked-count');
      chip.classList.toggle('active', markedCount > 0);
      chip.textContent = t('{count} markiert',{count: markedCount});
      applyImportPaging();  // Markieren ändert die Zeilenreihenfolge -> sichtbaren Bereich neu berechnen
    }

    // Client-seitige Paginierung (siehe Kommentar bei der Pager-Markup oben):
    // blendet nur Zeilen aus, entfernt nie etwas aus dem Formular. hideUnreadable
    // und importSearch filtern zusätzlich VOR der Seitenberechnung heraus, damit
    // "50/Seite" sich auf die tatsächlich relevanten Zeilen bezieht statt auf
    // ausgeblendete Zeilen mitzuzählen.
    let importPageSize = 50;
    let importPage = 1;
    let hideUnreadable = true;  // Standard: nicht lesbare Zeilen erstmal ausblenden (Chip startet "aktiv")
    let importSearch = '';
    let importSortKey = null;
    let importSortDir = 'asc';
    function toggleHideUnreadable(btn) {
      hideUnreadable = !hideUnreadable;
      btn.classList.toggle('active', hideUnreadable);
      importPage = 1;
      applyImportPaging();
    }
    function onImportSearch(value) {
      importSearch = value.trim().toLowerCase();
      importPage = 1;
      applyImportPaging();
    }
    // Bricht eine laufende Prüfung im Browser ab (htmx:abort). Die Prüfungen lesen nur; der
    // Server-Thread läuft bis zum Zeitlimit aus (30 s VictoriaMetrics, 60 s InfluxDB) und
    // schreibt nichts. Wer sich bei der Adresse vertippt hat, muss darauf nicht warten.
    function cancelImportRequest(button) {
      const trigger = document.getElementById(button.dataset.requestButton);
      if (trigger) htmx.trigger(trigger, 'htmx:abort');
      const result = button.dataset.result
        ? document.getElementById(button.dataset.result)
        : document.querySelector(button.dataset.resultSelector);
      if (result) result.textContent = button.dataset.cancelled;
    }
    window.cancelImportRequest = cancelImportRequest;
    function sortImportTable(key) {
      if (importSortKey === key) {
        importSortDir = importSortDir === 'asc' ? 'desc' : 'asc';
      } else {
        importSortKey = key;
        importSortDir = 'asc';
      }
      importPage = 1;
      applyImportPaging();
    }
    window.sortImportTable = sortImportTable;
    // Filterleiste: Was an der Zuordnung noch fehlt. Die Zuordnung steht nur im Eingabefeld und die
    // Einheiten-Warnung im aufgeklappten Faktor-Feld, deshalb lesen die Tests die Zeile selbst.
    const symconFilterRoot = document.getElementById('symcon-filter');
    const symconFilter = symconFilterRoot ? window.importFilter.create({
      root: symconFilterRoot,
      getRows: () => Array.from(document.querySelectorAll('#import-table tr[data-variable-id]')).filter((row) => !row.classList.contains('unreadable')),
      onChange: () => { importPage = 1; applyImportPaging(); },
      tests: {
        unmapped: (row) => !(row.querySelector('.map-input') && row.querySelector('.map-input').value.trim()),
        mapped: (row) => !!(row.querySelector('.map-input') && row.querySelector('.map-input').value.trim()),
        unitdiff: (row) => { const panel = row.querySelector('.unit-conversion'); return !!panel && !panel.hidden; },
        unnamed: (row) => row.dataset.named !== '1',
        marked: (row) => row.classList.contains('marked'),
      },
    }) : null;
    function applyImportPaging() {
      const table = document.getElementById('import-table');
      if (!table) return;
      let allRows = Array.from(table.querySelectorAll('tr[data-variable-id]'));
      if (importSortKey) {
        // Die gewählte HA-Entität steht nur im Eingabefeld, nicht in einem data-Attribut.
        allRows = window.importSort.sortRows(allRows, importSortKey, importSortDir, {
          getValue: (row, key) => (key === 'entity' ? (row.querySelector('.map-input')?.value || '') : undefined),
        });
        allRows.forEach((row) => row.parentNode.appendChild(row));
      }
      window.importSort.updateArrows(table, importSortKey, importSortDir);
      const isFilteredOut = row =>
        (hideUnreadable && row.classList.contains('unreadable')) ||
        (symconFilter && !symconFilter.matches(row)) ||
        (importSearch &&
          !row.dataset.variableId.toLowerCase().includes(importSearch) &&
          !(row.dataset.search || '').includes(importSearch));
      const filteredOut = allRows.filter(isFilteredOut);
      filteredOut.forEach(row => { row.style.display = 'none'; });
      const rows = allRows.filter(row => !isFilteredOut(row));

      const total = rows.length;
      const size = importPageSize;
      const totalPages = Math.max(1, Math.ceil(total / size));
      importPage = Math.max(1, Math.min(importPage, totalPages));
      const start = (importPage - 1) * size;
      const end = Math.min(start + size, total);
      rows.forEach((row, i) => { row.style.display = (i >= start && i < end) ? '' : 'none'; });

      const range = document.getElementById('import-pager-range');
      if (range) range.textContent = total ? t('{start}–{end} von {total}', {start: start + 1, end, total}) : t('0 von 0');
      const pageLabel = document.getElementById('import-pager-page');
      if (pageLabel) pageLabel.textContent = t('Seite {page} / {pages}', {page: importPage, pages: totalPages});
      const prevBtn = document.getElementById('import-pager-prev');
      if (prevBtn) prevBtn.disabled = importPage <= 1;
      const nextBtn = document.getElementById('import-pager-next');
      if (nextBtn) nextBtn.disabled = importPage >= totalPages;
    }
    function setImportPageSize(value) {
      const parsed = parseInt(value, 10);
      importPageSize = Number.isFinite(parsed) && parsed > 0 ? Math.min(parsed, 1000) : 50;
      importPage = 1;
      applyImportPaging();
    }
    function stepImportPage(delta) {
      importPage += delta;
      applyImportPaging();
    }
    if (symconFilter) symconFilter.render();
    applyImportPaging();

    if (SCANNING) document.addEventListener('DOMContentLoaded', () => pollUploadProgress());

    // Die drei „So funktioniert …“-Anleitungen sind auf dem Telefon
    // eingeklappt (Standard: zu, Titel ist der Schalter). Gemessen bei 375px
    // nimmt die Symcon-Anleitung 660 px zwischen Reiterzeile und Formular —
    // 81 % einer Telefonhöhe für einen Text, der eine EINMALIGE Migration
    // erklärt.
    //
    // Dieselbe Mechanik wie bei der Protokollierungs-Karte der Log-Seite
    // (static/js/pages/logs.js): die Klasse wird nur unterhalb des
    // Breakpoints gesetzt, am Schreibtisch bleibt der Block ohne
    // Zustandslogik immer offen. Beim Wechsel schmal→breit (Tablet drehen)
    // fällt sie weg, damit sie beim Zurückdrehen wieder im Standard „zu“
    // beginnt.
    (function () {
      const bloecke = Array.from(document.querySelectorAll('.callout[data-collapsible]'));
      if (!bloecke.length) return;
      const schmal = window.matchMedia('(max-width:700px)');

      function setze(block, zu) {
        block.classList.toggle('is-collapsed', zu);
        block.querySelector('.callout-title')?.setAttribute('aria-expanded', String(!zu));
      }

      function anwenden() {
        bloecke.forEach(block => {
          const titel = block.querySelector('.callout-title');
          if (!titel) return;
          if (schmal.matches) {
            titel.setAttribute('role', 'button');
            titel.setAttribute('tabindex', '0');
            setze(block, true);
          } else {
            titel.removeAttribute('role');
            titel.removeAttribute('tabindex');
            titel.removeAttribute('aria-expanded');
            block.classList.remove('is-collapsed');
          }
        });
      }

      document.addEventListener('click', (e) => {
        const titel = e.target.closest('.callout[data-collapsible] .callout-title');
        if (!titel || !schmal.matches) return;
        const block = titel.parentElement;
        setze(block, !block.classList.contains('is-collapsed'));
      });
      document.addEventListener('keydown', (e) => {
        if (!schmal.matches) return;
        const titel = e.target.closest('.callout[data-collapsible] .callout-title');
        if (!titel) return;
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); titel.click(); }
      });
      schmal.addEventListener('change', anwenden);
      anwenden();
    })();
