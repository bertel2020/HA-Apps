    const DEFAULT_STYLE = {
      zebra: false, borders: 'horizontal', density: 'comfortable', header_accent: false,
      first_col_accent: false, first_col_bold: false,
      sticky_first_col: false, sticky_header: false, comparison_columns: false,
      show_deviation: false, explicit_missing: false, show_units: true, align_units: false,
      small_units: false, align_numbers: false, label_col_width: null,
      header_align: 'right', value_align: 'right', equal_value_cols: false,
      show_row_sum: false, row_sum_label: 'Σ', row_sum_position: 'left', transpose: false,
    };
    const ENTITY_LABEL_BY_ID = Object.fromEntries(ENTITY_OPTIONS.map(o => [o.entity_id, o.label]));

    let _uidSeq = 0;
    function uid() { return `u${++_uidSeq}`; }

    // Namensvorschläge für Spalten (Zeitraum-Typ + Versatz) — dieselbe
    // Wortwahl wie compareLabel/comparePreviousLabel auf der Entität-eigenen
    // Chart-Seite (entity_detail.html), hier nur als Platzhalter/Default
    // statt als Button-Beschriftung. Werden nur verwendet, wenn die Spalte
    // keine eigene Beschriftung hat (Platzhalter im Feld UND Fallback beim
    // Speichern).
    // Dieselben Bezeichnungen wie das entity-eigene "Nachkommastellen"-Feld
    // (formatting.DECIMALS_LABELS, siehe _entity_config_form.html) — hier nur
    // als JS-Konstante dupliziert, weil die Optionsliste (5 feste Werte) sich
    // praktisch nie ändert und die anderen Picker in dieser Datei (BORDER_
    // OPTIONS, DENSITY_OPTIONS, …) genauso lokal statt aus Jinja befüllt sind.
    const DECIMALS_LABELS = {auto: t('Automatisch'), '0': t('0 Nachkommastellen'), '1': t('1 Nachkommastelle'), '2': t('2 Nachkommastellen'), '3': t('3 Nachkommastellen'), '4': t('4 Nachkommastellen')};
    // Takt des automatischen Nachladens, wie die Dashboard-Kacheln (dashboard-tiles.js).
    const REFRESH_INTERVAL_MS = 60000;
    const RANGE_LABELS = {hour: t('Stunde'), day: t('Tag'), week: t('Woche'), month: t('Monat'), quarter: t('Quartal'), year: t('Jahr'), decade: t('Dekade')};
    const PREVIOUS_LABELS = {hour: t('Vorherige Stunde'), day: t('Vortag'), week: t('Vorwoche'), month: t('Vormonat'), quarter: t('Vorquartal'), year: t('Vorjahr'), decade: t('Vorherige Dekade')};
    const PLURAL_UNITS = {hour: t('Stunden'), day: t('Tagen'), week: t('Wochen'), month: t('Monaten'), quarter: t('Quartalen'), year: t('Jahren'), decade: t('Dekaden')};
    // Einheit für die Versatz-Feldbeschriftung ("Versatz (Wochen)") — Plural
    // ohne Dativ-"n", anders als PLURAL_UNITS oben (für Fließtext wie
    // "Vor 3 Monaten" gedacht). Statisch je Zeitraum-Typ, unabhängig vom
    // aktuellen Zahlenwert — deshalb an der Feldbeschriftung statt im Feld
    // selbst, das bleibt dadurch ein normales, unverändertes Zahlenfeld
    // (Spinner-Pfeile bleiben rechtsbündig wie bei jedem anderen Zahlenfeld).
    const UNIT_PLURAL_SIMPLE = {hour: t('Stunden'), day: t('Tage'), week: t('Wochen'), month: t('Monate'), quarter: t('Quartale'), year: t('Jahre'), decade: t('Dekaden')};
    // Dieselbe Wortwahl wie previousYearPeriodLabel() in entity_detail.html
    // (Chart-Vorjahresvergleich) — hier als Vorschlag statt Umschalt-Label,
    // damit "Tag, Versatz 0, Vorjahresvergleich" ohne eigene Beschriftung
    // t("Vorjahrestag") statt nur t("Tag") vorschlägt.
    const YEAR_OVER_YEAR_LABELS = {hour: t('Vorjahresstunde'), day: t('Vorjahrestag'), week: t('Vorjahreswoche'), month: t('Vorjahresmonat'), quarter: t('Vorjahresquartal'), year: t('Vorjahr'), decade: t('Vorjahresdekade')};
    // Einfügehilfe für Beschriftungs-Platzhalter (siehe TableCompute.resolveLabel) —
    // Token + Anzeigename kommen aus table-compute.js, damit Editor und die
    // Ersetzungs-Logik nie auseinanderlaufen können.
    const LABEL_VARIABLES = TableCompute.LABEL_VARIABLES;

    // Platzhalter in der Sprache, in der ihn auch das Einfüge-Menü einsetzt ({monat_kurz} bzw. {month_short}).
    const labelToken = (name) => {
      const index = ['jahr', 'jahr_kurz', 'quartal', 'monat', 'monat_kurz'].indexOf(name);
      return `{${LABEL_VARIABLES[index][0]}}`;
    };

    function suggestColumnLabel(col, periodYear = null) {
      const offset = col.offset || 0;
      // Kalenderjahr: Monats- und Quartalsspalten heißen nach ihrem Zeitraum, die Vorjahresspalte mit Jahr.
      if (periodYear !== null && (col.range_key === 'month' || col.range_key === 'quarter')) {
        const name = col.range_key === 'month' ? labelToken('monat_kurz') : `Q${labelToken('quartal')}`;
        return col.year_over_year ? `${name} ${labelToken('jahr')}` : name;
      }
      if (col.year_over_year) {
        if (offset === 0) return YEAR_OVER_YEAR_LABELS[col.range_key] || t('Vorjahreszeitraum');
        if (offset === -1) return t('{base} (Vorjahr)', {base: PREVIOUS_LABELS[col.range_key] || t('Vorperiode')});
        const unit = PLURAL_UNITS[col.range_key] || t('Perioden');
        const base = offset < 0 ? t('Vor {count} {unit}', {count: Math.abs(offset), unit}) : t('In {count} {unit}', {count: offset, unit});
        return t('{base} (Vorjahr)', {base});
      }
      if (offset === 0) return RANGE_LABELS[col.range_key] || t('Zeitraum');
      if (offset === -1) return PREVIOUS_LABELS[col.range_key] || t('Vorperiode');
      const unit = PLURAL_UNITS[col.range_key] || t('Perioden');
      return offset < 0 ? t('Vor {count} {unit}', {count: Math.abs(offset), unit}) : t('In {count} {unit}', {count: offset, unit});
    }

    // Fügt einen Beschriftungs-Platzhalter ("{jahr}" etc.) an der aktuellen
    // Cursor-Position im Beschriftungsfeld ein, statt ihn einfach anzuhängen —
    // das Feld bleibt dadurch frei weiter editierbar (z. B. "Ist {jahr}" durch
    // Klick zwischen "Ist " und dem Cursor). inputEl kommt als $refs.input aus
    // dem lokalen x-data-Scope der Spaltenkarte (siehe Markup), nicht aus
    // Alpines flachem $refs-Register, das innerhalb von x-for sonst nur den
    // zuletzt gerenderten Treffer behielte.
    function insertColumnVariable(col, token, inputEl) {
      const text = col.label || '';
      const start = inputEl ? (inputEl.selectionStart ?? text.length) : text.length;
      const end = inputEl ? (inputEl.selectionEnd ?? text.length) : text.length;
      const insertText = `{${token}}`;
      col.label = text.slice(0, start) + insertText + text.slice(end);
      if (!inputEl) return;
      const pos = start + insertText.length;
      Alpine.nextTick(() => {
        inputEl.focus();
        inputEl.setSelectionRange(pos, pos);
      });
    }

    function versatzUnit(col) {
      return UNIT_PLURAL_SIMPLE[col.range_key] || t('Perioden');
    }

    // Beschriftung nennt einen Zeitraum (Stunde, Tag, …), der Zeitraum-Typ ist ein anderer:
    // liefert den Schlüssel, den die Beschriftung meint, sonst null. Rein ein Hinweis im Editor,
    // gespeichert und berechnet wird die Spalte wie eingestellt.
    function rangeLabelMismatch(col) {
      const label = (col.label || '').trim().toLowerCase();
      if (!label) return null;
      const hit = Object.entries(RANGE_LABELS).find(([, name]) => name.toLowerCase() === label);
      return hit && hit[0] !== col.range_key ? hit[0] : null;
    }

    // Namensvorschlag für eine Entität-Zeile ohne eigene Beschriftung — der
    // friendly_name der gewählten Entität. Gruppen/Formeln haben keine
    // einzelne Entität, die dafür herhalten könnte, deshalb dort kein
    // Vorschlag (leerer String, Aufrufer fällt dann auf "Beschriftung …"
    // bzw. t("(ohne Namen)") zurück).
    function suggestRowLabel(row) {
      if (row.row_type === 'entity' && row.entity_ids.length === 1) {
        return ENTITY_LABEL_BY_ID[row.entity_ids[0]] || '';
      }
      if (row.row_type === 'summary') return row.aggregation === 'avg' ? t('Durchschnitt') : t('Summe');
      return '';
    }

    // Spalten per Drag & Drop neu anordnen. Anders als bei den Dashboard-
    // Kacheln (dashboard-tiles.js, setupDragAndDrop() — dort reines DOM ohne
    // konkurrierendes Framework) werden die Karten hier von Alpines x-for
    // gerendert. Während des Ziehens per insertBefore direkt im DOM zu
    // verschieben (die ursprüngliche Fassung) gerät mit Alpines eigener,
    // keyed x-for-Verwaltung derselben Elemente in Konflikt: die Vorschau-
    // Tabelle (die NIE manuell angefasst wird) aktualisiert sich sofort
    // korrekt, aber die manuell verschobene Karte selbst hinkt hinterher und
    // "springt" erst beim nächsten x-for-Durchlauf (z. B. der übernächste
    // Drag) an ihre neue Position — Alpines interne Zuordnung Key→Knoten
    // verliert durch das externe insertBefore den Bezug zur tatsächlichen
    // DOM-Reihenfolge. Deshalb hier stattdessen: WÄHREND des Ziehens direkt
    // das reaktive Array (this.columns) umsortieren und dem DOM die
    // Neupositionierung vollständig überlassen — Alpine bleibt die einzige
    // Instanz, die diese Knoten je bewegt.
    function setupColumnDrag() {
      const container = document.querySelector('.tbl-columns');
      if (!container || container.dataset.dragBound) return;
      container.dataset.dragBound = '1';
      let draggedUid = null;
      let draggedEl = null;
      // dragstart selbst kann nicht prüfen, ob der Griff angefasst wurde —
      // event.target ist dort laut Spec immer das draggable-Element (die
      // ganze Karte), nicht der tatsächlich angeklickte Kindknoten. Deshalb
      // hier per mousedown merken, dort ist event.target noch der reale
      // Klick-Zielknoten wie bei jedem anderen Maus-Event.
      let handleGrabbed = false;
      container.addEventListener('mousedown', e => {
        handleGrabbed = !!e.target.closest('.drag-handle');
      });
      container.addEventListener('dragstart', e => {
        const card = e.target.closest('.tbl-col-card');
        if (!card) return;
        // Nur vom Ziehgriff aus starten — sonst interpretiert der Browser
        // einen Drag-Start auf einem input/select als Textauswahl/Fokus
        // statt als natives Drag (siehe Kommentar bei .drag-handle oben).
        if (!handleGrabbed) { e.preventDefault(); return; }
        draggedEl = card;
        draggedUid = card.dataset.colUid;
        card.classList.add('dragging');
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', draggedUid || '');
      });
      container.addEventListener('dragover', e => {
        if (!draggedUid) return;
        e.preventDefault();
        const card = e.target.closest('.tbl-col-card');
        if (!card || card.dataset.colUid === draggedUid) return;
        const pageData = Alpine.$data(document.querySelector('.page'));
        const fromIdx = pageData.columns.findIndex(c => c.uid === draggedUid);
        const overIdx = pageData.columns.findIndex(c => c.uid === card.dataset.colUid);
        if (fromIdx === -1 || overIdx === -1) return;
        const rect = card.getBoundingClientRect();
        const before = (e.clientX - rect.left) < rect.width / 2;
        let targetIdx = overIdx + (before ? 0 : 1);
        if (targetIdx > fromIdx) targetIdx -= 1;
        if (targetIdx === fromIdx) return;
        const [col] = pageData.columns.splice(fromIdx, 1);
        pageData.columns.splice(targetIdx, 0, col);
      });
      container.addEventListener('dragend', () => {
        if (draggedEl) draggedEl.classList.remove('dragging');
        draggedEl = null;
        draggedUid = null;
      });
    }

    // Zeilen per Drag & Drop neu anordnen — dasselbe Muster wie
    // setupColumnDrag() oben (Array live während des Ziehens umsortieren,
    // kein manuelles insertBefore), nur vertikal (Zeilen untereinander statt
    // Karten nebeneinander): Reihenfolge-Vergleich per rect.top/height-
    // Mittelpunkt statt rect.left/width. Anders als bei Spalten wird beim
    // Loslassen zusätzlich correctFormulaLetters() aufgerufen — sie
    // korrigiert die Buchstaben-Referenzen in Formel-Zeilen anhand der beim
    // Start des Ziehens gemerkten alten Zuordnung, genau wie moveRow() per
    // Pfeil-Buttons — und danach neu geladen.
    function setupRowDrag() {
      const container = document.getElementById('tbl-rows');
      if (!container || container.dataset.dragBound) return;
      container.dataset.dragBound = '1';
      let draggedUid = null;
      let draggedEl = null;
      let oldLetterToUid = null;
      // Siehe Kommentar zu handleGrabbed in setupColumnDrag() oben —
      // event.target ist bei dragstart selbst nicht der angeklickte
      // Kindknoten, deshalb per mousedown vormerken.
      let handleGrabbed = false;
      container.addEventListener('mousedown', e => {
        handleGrabbed = !!e.target.closest('.drag-handle');
      });
      container.addEventListener('dragstart', e => {
        const card = e.target.closest('.tbl-row-card');
        if (!card) return;
        // Nur vom Ziehgriff aus starten — siehe derselbe Kommentar in
        // setupColumnDrag() oben.
        if (!handleGrabbed) { e.preventDefault(); return; }
        draggedEl = card;
        draggedUid = card.dataset.rowUid;
        card.classList.add('dragging');
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', draggedUid || '');
        const pageData = Alpine.$data(document.querySelector('.page'));
        oldLetterToUid = pageData.snapshotRowLetters();
      });
      container.addEventListener('dragover', e => {
        if (!draggedUid) return;
        e.preventDefault();
        const card = e.target.closest('.tbl-row-card');
        if (!card || card.dataset.rowUid === draggedUid) return;
        const pageData = Alpine.$data(document.querySelector('.page'));
        const fromIdx = pageData.rows.findIndex(r => r.uid === draggedUid);
        const overIdx = pageData.rows.findIndex(r => r.uid === card.dataset.rowUid);
        if (fromIdx === -1 || overIdx === -1) return;
        const rect = card.getBoundingClientRect();
        const before = (e.clientY - rect.top) < rect.height / 2;
        let targetIdx = overIdx + (before ? 0 : 1);
        if (targetIdx > fromIdx) targetIdx -= 1;
        if (targetIdx === fromIdx) return;
        const [row] = pageData.rows.splice(fromIdx, 1);
        pageData.rows.splice(targetIdx, 0, row);
      });
      container.addEventListener('dragend', () => {
        if (draggedEl) draggedEl.classList.remove('dragging');
        if (draggedUid && oldLetterToUid) {
          const pageData = Alpine.$data(document.querySelector('.page'));
          pageData.correctFormulaLetters(oldLetterToUid);
          pageData.load();
        }
        draggedEl = null;
        draggedUid = null;
        oldLetterToUid = null;
      });
    }

    // Options-Listen für die drei Dropdown-Picker unten (Zeilentyp, Rahmen,
    // Zeilenabstand) — dasselbe .dd-picker-Muster wie im Rest der App, hier
    // aber Alpine-gebunden statt static/js/dd-picker.js: der Zeilentyp-Picker
    // existiert pro Zeile (x-for), ein modulweites Öffnen/Schließen über
    // IDs wie bei dd-picker.js würde bei mehreren gleichzeitig gerenderten
    // Zeilen kollidieren. row.typePickerOpen (analog zu row.pickerOpen beim
    // bestehenden Gruppen-Picker) hält den Zustand deshalb pro Zeile.
    // Dieselbe Zahl wie main.py MAX_TABLE_ROW_LABEL_LENGTH (dort zusätzlich
    // serverseitig durchgesetzt, ein Request kann das Feld-maxlength umgehen).
    const MAX_ROW_LABEL_LENGTH = 30;
    const ROW_TYPE_OPTIONS = [['entity', t('Entität')], ['group', t('Gruppe')], ['formula', t('Formel')], ['summary', t('Summenzeile')], ['separator', t('Trennlinie')]];
    const ROW_TYPE_LABELS = Object.fromEntries(ROW_TYPE_OPTIONS);
    // Aggregation je Entität/Gruppen-Zeile — "auto" ist das bisherige,
    // implizite Verhalten (Zähler/Schalter -> Summe, sonst Durchschnitt),
    // siehe TableCompute.computeValues()/memberValueFor(). Kurze
    // Button-Labels (siehe .tbl-agg-picker-Kommentar oben im CSS), volle
    // Bezeichnung im Popover UND als title-Tooltip auf dem Button.
    const AGG_OPTIONS = [['auto', t('Automatisch')], ['avg', t('Ø Durchschnitt')], ['min', t('Min')], ['max', t('Max')], ['sum', t('Σ Summe')], ['last', t('Aktueller Wert')]];
    // Summenzeile kennt nur Summe/Durchschnitt — t("Automatisch")/"Min"/"Max"
    // ergeben für eine Summenzeile keinen Sinn (die bezieht sich immer auf
    // MEHRERE bereits aggregierte Zeilen, nicht auf einzelne Rohwerte).
    const SUMMARY_AGG_OPTIONS = [['sum', t('Σ Summe')], ['avg', t('Ø Durchschnitt')]];
    // Nur für Zeilen mit einem Schalter (ROADMAP 1.74): wie oft er im Zeitraum eingeschaltet wurde.
    const COUNT_AGG_OPTION = ['count_sum', t('Σ Einschaltungen')];
    const ENTITY_TYPE_BY_ID = Object.fromEntries(ENTITY_OPTIONS.map(o => [o.entity_id, o.aggregation_type]));
    const AGG_SHORT_LABELS = {auto: t('Auto'), avg: 'Ø', min: t('Min'), max: t('Max'), sum: 'Σ', last: t('Akt'), count_sum: 'Σ×'};
    const AGG_TITLES = {
      auto: t('Automatisch (Zähler/Schalter → Summe, sonst Durchschnitt)'),
      avg: t('Durchschnitt'), min: t('Minimum'), max: t('Maximum'), sum: t('Summe'), last: t('Zuletzt erfasster Wert im Zeitraum'),
      count_sum: t('Wie oft eingeschaltet wurde (Summe der Einschaltungen)'),
    };
    const BORDER_OPTIONS = [['horizontal', t('Horizontal')], ['grid', t('Gitter')], ['none', t('Ohne Rahmen')]];
    const BORDER_LABELS = Object.fromEntries(BORDER_OPTIONS);
    const DENSITY_OPTIONS = [['comfortable', t('Komfortabel')], ['compact', t('Kompakt')]];
    const DENSITY_LABELS = Object.fromEntries(DENSITY_OPTIONS);
    const ALIGN_OPTIONS = [['left', t('Linksbündig')], ['center', t('Zentriert')], ['right', t('Rechtsbündig')]];
    const ALIGN_LABELS = Object.fromEntries(ALIGN_OPTIONS);

    function tableEditor() {
      return {
        // Die Aggregationen, die diese Zeile anbietet: "Σ Einschaltungen" nur, wenn ein Schalter dabei ist (oder schon gewählt).
        aggOptionsFor(row) {
          const hasSwitch = (row.entity_ids || []).some(id => ENTITY_TYPE_BY_ID[id] === 'switch');
          return hasSwitch || row.aggregation === 'count_sum' ? [...AGG_OPTIONS, COUNT_AGG_OPTION] : AGG_OPTIONS;
        },
        tableId: TABLE_ID,
        name: TABLE_NAME,
        // Der "Bearbeiten"-Button auf der Tabellen-Übersicht verlinkt mit
        // ?edit=1 hierher, um direkt im Bearbeiten-Modus zu starten statt
        // erst über "Anpassen" umschalten zu müssen.
        editing: !TABLE_ID || new URLSearchParams(location.search).has('edit'),
        popup: new URLSearchParams(location.search).get('popup') === '1',
        periodYear: INITIAL_PERIOD_YEAR,
        viewYear: null,
        calendarYear: null,  // das angezeigte Jahr laut Server
        thisYear: window.ServerTime.parts(Date.now() / 1000).year,
        columns: INITIAL_COLUMNS.map(c => ({decimals: 'auto', year_over_year: false, hidden: false, group_label: '', heatmap: false, width: null, in_sum: true, ...c, uid: uid(), offset: Math.min(c.offset || 0, 0)})),
        // Entitäten der zuletzt gespeicherten Zeilen (wie table_entity_ids() in entity_usage.py): der Hinweis auf
        // fehlende Entitäten (_missing_entities.html, note live) richtet sich danach, denn Speichern lädt nicht neu.
        savedEntityIds: INITIAL_ROWS.flatMap(r => r.entity_ids || []),
        rows: INITIAL_ROWS.map(r => ({
          formula_unit: '', aggregation: 'auto', hidden: false, show_label: false, accent: false,
          percent_of_total: false, hide_if_empty: false, hide_line: false, sum_mode: 'auto', display_format: 'auto',
          ...r, uid: uid(), pickerOpen: false, typePickerOpen: false, aggPickerOpen: false, optsPickerOpen: false, search: '',
        })),
        style: {...DEFAULT_STYLE, ...INITIAL_STYLE},
        rowSums: {},  // row.uid -> Σ-Zelle {value, unit} | null (siehe recomputeRowSums)
        sumOverlapping: false,
        // Werte je Spalten-uid: Nach Verschieben oder Entfernen einer Spalte stimmt ihre Position nicht mehr.
        _computedByUid: null,
        _summable: null,
        values: {},  // col.uid -> row.uid -> {value, unit, error} | null
        windowStarts: {},  // col.uid -> tatsächlich aufgelöster Fensterbeginn (Sekunden) | null
        windowEnds: {},  // col.uid -> tatsächlich aufgelöstes (ggf. gedecktes) Fensterende (Sekunden) | null
        isCurrent: {},  // col.uid -> offset===0 (siehe currentPeriodNote() in table-compute.js)
        jumpPeriods: {},  // col.uid -> fester Zeitraum für die Links der Werte (PeriodJump) | null
        elapsedSeconds: {},  // col.uid -> same_elapsed-Kappung ab windowStarts[uid] (Sekunden) | null
        loading: false,
        loadError: false,
        // Automatisches Nachladen (Chip neben "CSV"): Standard aus der Installation (Einstellungen,
        // Darstellung, data-page-refresh an <html>), der Schalter im Chip-Menü gilt nur für diese Seite.
        refreshOn: document.documentElement.dataset.pageRefresh !== 'off',
        refreshMenuOpen: false,
        refreshAge: 0,  // Sekunden seit dem letzten Laden, nur gepflegt, solange das Chip-Menü offen ist
        _lastRefresh: Date.now(),
        flashed: {},  // "col.uid:row.uid" -> true, kurz nach einem Nachladen für geänderte Zellen
        saving: false,
        _navigating: false,
        savedMessage: '',
        _loadSeq: 0,
        bordersPickerOpen: false,
        densityPickerOpen: false,
        headerAlignPickerOpen: false,
        valueAlignPickerOpen: false,
        letterPositions: {},  // row.uid -> {top, height} in px, aus der echten Tabelle gemessen
        gutterHeight: 0,
        colNumberPositions: {},  // col.uid -> {left, width} in px, aus der echten Tabelle gemessen
        numbersTrackWidth: 0,
        // Getauschte Vorschau: gemessene Kreise über den Spalten (Buchstaben) und links der Zeilen (Nummern).
        tTopSlots: [], tLeftSlots: [], tTrackWidth: 0, tGutterHeight: 0,  // Gesamtbreite der Tabelle — Breite von .tbl-numbers-track

        // Buchstaben-Zuordnung bewusst über ALLE Zeilen (auch ausgeblendete)
        // — sonst würde eine Formel, die auf eine versteckte Hilfszeile
        // verweist, bei jedem Ausblenden ihre Referenz verlieren.
        get rowLetters() {
          const m = {};
          let dataIndex = 0;
          this.rows.forEach(r => {
            // Ab der 27. Datenzeile kein Buchstabe mehr (siehe rowLetters in table-compute.js, Code-Review F-M2).
            const index = r.row_type === 'separator' ? -1 : dataIndex++;
            m[r.uid] = index >= 0 && index < 26 ? String.fromCharCode(65 + index) : null;
          });
          return m;
        },

        get visibleColumnCount() {
          return this.columns.filter(c => !c.hidden).length;
        },

        // Beschriftungsspalte + sichtbare Zeitspalten (+ Σ-Spalte) — für
        // Trennlinien und die Leerzeile, die die ganze Tabellenbreite füllen.
        get tableColspan() {
          return this.visibleColumnCount + 1 + (this.style.show_row_sum ? 1 : 0);
        },

        // Der Menü-Button selbst wird aktiv, sobald irgendeine enthaltene
        // Option an ist — sonst müsste man das Menü öffnen, um das zu sehen.
        rowOptionsActive(row) {
          return !!(row.bold || row.show_label || row.accent || row.percent_of_total || row.hide_if_empty || row.hide_line || (row.sum_mode && row.sum_mode !== 'auto') || TableCompute.isDurationFormat(row.display_format));
        },

        // Manuelle Spaltenbreite (col.width/style.label_col_width, per
        // Ziehgriff gesetzt) — leer/null heißt automatische Breite (Standard-
        // Tabellenlayout, richtet sich nach dem Inhalt). Nur bei gesetzter
        // Breite wird der Text abgeschnitten (Ellipsis) statt umzubrechen
        // oder die Nachbarspalte zu verdrängen — ohne gesetzte Breite bleibt
        // das bisherige Verhalten (voll, nichts abgeschnitten).
        colWidthStyle(col) {
          if (!col.width) return '';
          return `width:${col.width}px;max-width:${col.width}px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;`;
        },
        // Effektive Breite der Beschriftungsspalte: eine per Ziehgriff gesetzte
        // Breite gilt wörtlich. Ohne sie wird sie nur bei "Spalten
        // gleichmäßig" (table-layout:fixed, braucht eine Breite) aus dem
        // längsten Label berechnet — dieselbe Formel wie auf der Kachel
        // (autoLabelWidth in table-tile-render.js). Ohne die Option bleibt das
        // automatische Tabellenlayout.
        effectiveLabelWidth() {
          const w = this.style.label_col_width;
          if (w) return w;
          if (!this.style.equal_value_cols) return null;
          const longest = this.rows.reduce((n, r) => (r.row_type === 'separator' || !this.rowVisible(r))
            ? n : Math.max(n, String(this.resolvedRowLabel(r) || '').length), 0);
          return Math.max(120, Math.min(320, longest * 8 + 24));
        },
        labelColStyle() {
          const w = this.effectiveLabelWidth();
          if (!w) return '';
          return `width:${w}px;max-width:${w}px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;`;
        },
        // Ziehen am rechten Rand einer Spaltenkopfzelle — Doppelklick auf den
        // Griff setzt col.width wieder auf null (automatische Breite) statt
        // hier ein zweites Reset-Steuerelement zu brauchen.
        startColResize(event, col) {
          const th = event.currentTarget.closest('th');
          const startX = event.clientX;
          const startWidth = col.width || th.getBoundingClientRect().width;
          const onMove = (e) => {
            col.width = Math.max(40, Math.min(800, Math.round(startWidth + (e.clientX - startX))));
          };
          const onUp = () => {
            document.removeEventListener('mousemove', onMove);
            document.removeEventListener('mouseup', onUp);
          };
          document.addEventListener('mousemove', onMove);
          document.addEventListener('mouseup', onUp);
        },
        startLabelColResize(event) {
          const th = event.currentTarget.closest('th');
          const startX = event.clientX;
          const startWidth = this.style.label_col_width || th.getBoundingClientRect().width;
          const onMove = (e) => {
            this.style.label_col_width = Math.max(40, Math.min(800, Math.round(startWidth + (e.clientX - startX))));
          };
          const onUp = () => {
            document.removeEventListener('mousemove', onMove);
            document.removeEventListener('mouseup', onUp);
          };
          document.addEventListener('mousemove', onMove);
          document.addEventListener('mouseup', onUp);
        },
        // Die Beschriftungsbreite wird nicht mehr beim Einschalten eingefroren
        // (zu schmal, sobald die Labels länger werden) — siehe effectiveLabelWidth().
        toggleEqualValueCols() {
          this.style.equal_value_cols = !this.style.equal_value_cols;
        },


        // Mehrstufige Kopfzeile (col.group_label, z. B. "2025" über mehreren
        // Monatsspalten) — nur sichtbare Spalten, aufeinanderfolgende Spalten
        // mit demselben (nicht-leeren) group_label bekommen EINE gemeinsame,
        // überspannende Zelle; eine leere group_label bleibt eine eigene
        // 1-Spalten-Lücke, damit die zweite Kopfzeile darunter (Zeiträume)
        // spaltengenau ausgerichtet bleibt.
        groupHeaderCells() {
          const visible = this.columns.filter(c => !c.hidden);
          const cells = [];
          let i = 0;
          while (i < visible.length) {
            const label = (visible[i].group_label || '').trim();
            let span = 1;
            while (label && i + span < visible.length && (visible[i + span].group_label || '').trim() === label) span++;
            cells.push({label, span});
            i += span;
          }
          return cells;
        },
        hasColumnGroups() {
          return this.columns.some(c => !c.hidden && (c.group_label || '').trim());
        },

        // CSV-Export der aktuell berechneten (nicht der rohen) Tabelle —
        // dieselben sichtbaren Spalten/Zeilen wie die Vorschau, inkl.
        // Anteils-/Summenzeilen-Transformation und Dezimal-/Einheiten-
        // Einstellungen. Semikolon statt Komma als Trennzeichen, da das
        // deutsche Dezimaltrennzeichen (siehe NumberFormat) sonst mit dem
        // CSV-Trennzeichen kollidieren würde — Excel (de) erkennt Semikolon-
        // CSVs automatisch.
        // Getauschte Vorschau (style.transpose, ROADMAP 1.86): dieselbe Funktion wie Kachel und Karte
        // (TableTileRender.buildTransposedHtml), hier aus den uid-Objekten des Editors in deren Index-Form
        // gebracht. Beim Bearbeiten mit Zeilen-Buchstaben im Spaltenkopf und Nummern vor den Zeiträumen.
        transposedArgs() {
          const cols = this.columns.filter(c => !c.hidden);
          const allRows = this.rows.map(r => ({...r, label: this.resolvedRowLabel(r)}));
          const visibleRowIndexes = this.rows.map((r, i) => (r.hidden ? -1 : i)).filter(i => i >= 0);
          const allValues = cols.map(c => this.rows.map(r => (this.values[c.uid] && this.values[c.uid][r.uid]) || null));
          return {
            visibleCols: cols.map(c => ({...c, label: c.label.trim() || TableCompute.resolveLabel(suggestColumnLabel(c, this.effectivePeriodYear), this.labelStart(c))})), periodYear: this.effectivePeriodYear, calendarYear: this.calendarYear,
            allRows, visibleRowIndexes, visibleRows: visibleRowIndexes.map(i => allRows[i]),
            allValues, values: allValues.map(colValues => visibleRowIndexes.map(i => colValues[i])),
            windowStarts: cols.map(c => this.windowStarts[c.uid] ?? null),
            windowEnds: cols.map(c => this.windowEnds[c.uid] ?? null),
            isCurrent: cols.map(c => !!this.isCurrent[c.uid]),
            elapsedSeconds: cols.map(c => this.elapsedSeconds[c.uid] ?? null),
            rowSums: this.rows.map(r => this.rowSums[r.uid] || null),
            sumOverlapping: !!this.sumOverlapping,
            style: this.style,
            editor: {
              letters: this.editing ? TableCompute.rowLetters(this.rows) : null,
              numbers: this.editing ? cols.map(c => this.columns.indexOf(c) + 1) : null,
              linkBase: BASE,
              valueLink: (row, col) => this.valueLink(row, col),
            },
          };
        },
        // Setzt die getauschte Tabelle ein. Das Nachladen im Hintergrund baut sie neu auf, der Tastaturfokus bleibt dabei
        // auf seinem Wert.
        renderTransposed(el) {
          const focused = el.contains(document.activeElement) ? document.activeElement.dataset.jump : null;
          el.innerHTML = this.transposedHtml();
          const link = focused && Array.from(el.querySelectorAll('[data-jump]')).find(a => a.dataset.jump === focused);
          if (link) link.focus({preventScroll: true});
        },
        // Link eines Werts zu seiner Entität im Zeitraum der Spalte (ROADMAP 1.104): {href, key} oder null. Nur Zeilen mit
        // einer Entität; Anteile, Gruppen, Formeln und Summen gehören zu keinem einzelnen Verlauf.
        valueLink(row, col) {
          if (this.editing || row.row_type !== 'entity' || row.entity_ids.length !== 1 || row.percent_of_total) return null;
          const cell = this.values[col.uid] && this.values[col.uid][row.uid];
          const period = this.jumpPeriods[col.uid];
          if (!cell || cell.error || cell.value == null || !period) return null;
          return {href: PeriodJump.href(BASE, row.entity_ids[0], period), key: `${col.uid}:${row.uid}`};
        },
        jumpPeriod(col) {
          const start = this.windowStarts[col.uid];
          return start == null ? null : PeriodJump.forPeriod(col.range_key, start * 1000);
        },
        // Klick, mittlere Taste und Kontextmenü auf einem Wert. Den Weg geht der Browser selbst, nur im Kachel-Popup
        // wechselt der Rahmen die Seite, damit sein Kopf mitzieht (tile-popup.js).
        openValue(event) {
          const link = event.target.closest('a[data-jump]');
          if (!link) return;
          const [colUid, rowUid] = link.dataset.jump.split(':');
          const row = this.rows.find(r => r.uid === rowUid);
          const col = this.columns.find(c => c.uid === colUid);
          const period = row && col && this.jumpPeriod(col);
          if (!period) return;
          // Der Versatz einer Stunde zählt ab jetzt, auf einer länger offenen Seite wäre er veraltet.
          const href = PeriodJump.href(BASE, row.entity_ids[0], period);
          link.setAttribute('href', href);
          if (event.type !== 'click' || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
          if (!this.popup || window.parent === window) return;
          event.preventDefault();
          // Der Name der Entität, nicht der Zeile: die heißt oft nur „Max“.
          const title = ENTITY_LABEL_BY_ID[row.entity_ids[0]] || this.resolvedRowLabel(row);
          window.parent.postMessage({zaPopupOpen: {href, title}}, location.origin);
        },
        // Misst die Kopfzellen mit data-t-letter und die Zeilen mit data-t-number der getauschten Tabelle und
        // legt die Kreise genauso außerhalb der Tabelle ab wie syncLetterPositions()/syncColumnNumberPositions()
        // in der normalen Ausrichtung — nur gedreht.
        syncTransposedMarks() {
          const wrap = this.$refs.transposedWrap;
          const table = wrap && wrap.querySelector('table');
          if (!table || !this.editing || !this.style.transpose) { this.tTopSlots = []; this.tLeftSlots = []; return; }
          const tableRect = table.getBoundingClientRect();
          this.tTopSlots = Array.from(table.querySelectorAll('th[data-t-letter]')).map(th => {
            const r = th.getBoundingClientRect();
            return {label: th.dataset.tLetter, left: r.left - tableRect.left, width: r.width};
          });
          this.tLeftSlots = Array.from(table.querySelectorAll('tr[data-t-number]')).map(tr => {
            const r = tr.getBoundingClientRect();
            return {label: tr.dataset.tNumber, top: r.top - tableRect.top, height: r.height};
          });
          this.tTrackWidth = tableRect.width;
          this.tGutterHeight = tableRect.height;
          this.onTransposedScroll();
        },
        onTransposedScroll() {
          const wrap = this.$refs.transposedWrap;
          const track = this.$refs.tTopTrack;
          if (wrap && track) track.style.transform = `translateX(${-wrap.scrollLeft}px)`;
        },
        transposedHtml() {
          if (!this.style.transpose || !this.columns.length || !this.rows.length) return '';
          return TableTileRender.buildTransposedHtml(this.transposedArgs());
        },

        exportCsv() {
          const cols = this.columns.filter(c => !c.hidden);
          const csvEscape = s => `"${String(s).replace(/"/g, '""')}"`;
          const lines = [];
          const withSum = !!this.style.show_row_sum;
          const sumLeft = withSum && this.style.row_sum_position === 'left';
          const sumRight = withSum && !sumLeft;
          lines.push([this.calendarYear ? csvEscape(this.calendarYear) : '', ...(sumLeft ? [csvEscape(this.sumLabel())] : []), ...cols.map(c => csvEscape(this.columnExportLabel(c))), ...(sumRight ? [csvEscape(this.sumLabel())] : [])]);
          this.rows.forEach(row => {
            if (row.row_type === 'separator' || !this.rowVisible(row)) return;
            const cells = cols.map(col => {
              const parts = this.cellNumberParts(row, col);
              const unit = this.cellUnit(row, col);
              const number = `${parts.whole}${parts.separator}${parts.fraction}`;
              return csvEscape(unit ? `${number} ${unit}` : number);
            });
            const sumParts = this.sumNumberParts(row);
            const sumUnit = this.sumUnit(row);
            const sumNumber = `${sumParts.whole}${sumParts.separator}${sumParts.fraction}`;
            const sumText = csvEscape(sumUnit ? `${sumNumber} ${sumUnit}` : sumNumber);
            lines.push([csvEscape(this.resolvedRowLabel(row)), ...(sumLeft ? [sumText] : []), ...cells, ...(sumRight ? [sumText] : [])]);
          });
          // „Achsen tauschen“: die Datei hat dieselbe Ausrichtung wie die Anzeige (ROADMAP 1.86, Entscheidung 4).
          const matrix = this.style.transpose ? lines[0].map((_, ci) => lines.map(line => line[ci])) : lines;
          const blob = new Blob(['﻿' + matrix.map(line => line.join(';')).join('\r\n')], {type: 'text/csv;charset=utf-8;'});
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = `${(this.name || 'tabelle').trim() || 'tabelle'}${this.calendarYear ? `-${this.calendarYear}` : ''}.csv`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          URL.revokeObjectURL(url);
        },

        get hasVisibleDataRow() {
          return this.rows.some(r => r.row_type !== 'separator' && this.rowVisible(r));
        },

        // Zebra-Parität nur über inhaltliche, SICHTBARE Zeilen bestimmen:
        // eine Trennlinie ist reine Gliederung und darf den Streifenwechsel
        // nicht verschieben, eine ausgeblendete (manuell oder automatisch
        // wegen hide_if_empty) Zeile wird gar nicht gerendert und darf ihn
        // ebenfalls nicht verschieben.
        isAlternateDataRow(rowUid) {
          let dataIndex = 0;
          for (const row of this.rows) {
            if (row.row_type === 'separator' || !this.rowVisible(row)) continue;
            if (row.uid === rowUid) return dataIndex % 2 === 1;
            dataIndex += 1;
          }
          return false;
        },

        // Das Jahr, das die Ansicht gerade zeigt, auch bevor der Server geantwortet hat.
        get shownYear() { return this.effectivePeriodYear || this.thisYear; },
        // Beim Bearbeiten gilt der gespeicherte Zeitbezug, beim Ansehen darf man im Jahr blättern (nicht gespeichert).
        get effectivePeriodYear() {
          if (this.editing || this.periodYear === null) return this.periodYear;
          return this.viewYear ?? this.periodYear;
        },
        // Beginn des Spaltenzeitraums für Platzhalter. Ohne Abfrage (noch keine Zeile mit Entität) lassen sich
        // Monate und Quartale eines Kalenderjahres selbst berechnen; der 15. liegt in jeder Zeitzone im Monat.
        labelStart(col) {
          if (this.windowStarts[col.uid] != null) return this.windowStarts[col.uid];
          if (this.effectivePeriodYear === null || (col.range_key !== 'month' && col.range_key !== 'quarter')) return undefined;
          const months = col.range_key === 'month' ? 1 : 3;
          const back = (Math.min(col.offset || 0, 0) - (col.year_over_year ? 12 / months : 0)) * months;
          return Date.UTC(this.effectivePeriodYear || this.thisYear, 12 - months + back, 15) / 1000;
        },
        stepViewYear(step) {
          const next = Math.min(Math.max(this.shownYear + step, 2000), this.thisYear);
          this.viewYear = next === this.thisYear ? 0 : next;
          this.load();
        },
        stepPeriodYear(step) {
          const next = Math.max((this.periodYear || this.thisYear) + step, 2000);
          this.setPeriodYear(next >= this.thisYear ? 0 : next);
        },
        setPeriodYear(value) {
          // Spaltennamen, die nur dem bisherigen Vorschlag entsprechen, gehen mit dem Zeitbezug mit.
          this.columns.forEach(col => {
            if (col.label.trim() === suggestColumnLabel(col, this.periodYear)) col.label = '';
          });
          this.periodYear = value;
          this.load();
        },
        async addMonthColumns() {
          // Vorhandene Monats- und Quartalsspalten bekommen im Kalenderjahr eine andere Bedeutung: erst fragen.
          if (this.columns.some(c => c.range_key === 'month' || c.range_key === 'quarter')
              && !await appConfirm(t('Vorhandene Monats- und Quartalsspalten gelten dann für das Kalenderjahr und können doppelt erscheinen. 12 Monatsspalten anlegen?'))) return;
          if (this.periodYear === null) this.setPeriodYear(0);
          for (let offset = -11; offset <= 0; offset += 1) {
            this.addColumn();
            this.columns[this.columns.length - 1].offset = offset;
          }
          this.load();
        },
        addColumn() {
          this.columns.push({uid: uid(), label: '', range_key: 'month', offset: 0, year_over_year: false, decimals: 'auto', hidden: false, group_label: '', heatmap: false, width: null, in_sum: true});
        },
        // Kopie mit neuer uid direkt nach dem Original — dieselbe Idee wie
        // "Tabelle duplizieren" auf der Übersichtsseite, nur für eine
        // einzelne Spalte/Zeile statt der ganzen Tabelle.
        duplicateColumn(colUid) {
          const index = this.columns.findIndex(c => c.uid === colUid);
          if (index < 0) return;
          this.columns.splice(index + 1, 0, {...this.columns[index], uid: uid()});
          this.load();
        },
        duplicateRow(rowUid) {
          const index = this.rows.findIndex(r => r.uid === rowUid);
          if (index < 0) return;
          const oldLetterToUid = this.snapshotRowLetters();
          this.rows.splice(index + 1, 0, {...this.rows[index], uid: uid(), entity_ids: [...this.rows[index].entity_ids]});
          this.correctFormulaLetters(oldLetterToUid);
          this.load();
        },
        // Verschiebt eine Spalte um eine Position nach links (-1) oder rechts
        // (+1) — dieselbe Splice-Logik wie moveRow() unten, als Alternative
        // zum Ziehen (setupColumnDrag()) für Tastatur-/Klickbedienung. Kein
        // load() nötig — reine Anzeigereihenfolge, dieselben bereits
        // geladenen Werte (values ist über col.uid indiziert, siehe unten).
        moveColumn(colUid, direction) {
          const index = this.columns.findIndex(c => c.uid === colUid);
          const target = index + direction;
          if (index < 0 || target < 0 || target >= this.columns.length) return;
          const [col] = this.columns.splice(index, 1);
          this.columns.splice(target, 0, col);
        },
        removeColumn(colUid) {
          this.columns = this.columns.filter(c => c.uid !== colUid);
          this.load();
        },
        // Leerzeile: eine Trennlinie mit ausgeblendeter Linie (extra = {hide_line: true}).
        addRow(type, extra) {
          this.rows.push({
            uid: uid(), label: '', row_type: type, entity_ids: [], formula: '', formula_unit: '',
            aggregation: type === 'summary' ? 'sum' : 'auto', bold: false, hidden: false, show_label: false,
            accent: false, percent_of_total: false, hide_if_empty: false, hide_line: false, sum_mode: 'auto', display_format: 'auto', ...(extra || {}),
            pickerOpen: false, typePickerOpen: false, aggPickerOpen: false, optsPickerOpen: false, search: '',
          });
          this.load();
        },
        setRowType(row, type) {
          // Trennlinien haben keinen Buchstaben: Wechsel von/zu „Trennlinie“ verschiebt die Buchstaben der Zeilen darunter.
          const oldLetterToUid = this.snapshotRowLetters();
          row.row_type = type;
          if (type === 'entity') row.entity_ids = row.entity_ids.slice(0, 1);
          if (type === 'separator') {
            row.label = '';
            row.entity_ids = [];
            row.formula = '';
            row.formula_unit = '';
            row.bold = false;
          }
          if (type === 'summary') {
            row.entity_ids = [];
            row.formula = '';
            row.formula_unit = '';
            if (row.aggregation !== 'sum' && row.aggregation !== 'avg') row.aggregation = 'sum';
          }
          this.correctFormulaLetters(oldLetterToUid);
          this.load();
        },
        moveRow(rowUid, direction) {
          const index = this.rows.findIndex(r => r.uid === rowUid);
          const target = index + direction;
          if (index < 0 || target < 0 || target >= this.rows.length) return;
          const oldLetterToUid = this.snapshotRowLetters();
          const [row] = this.rows.splice(index, 1);
          this.rows.splice(target, 0, row);
          this.correctFormulaLetters(oldLetterToUid);
          this.load();
        },
        // Buchstabe→UID-Momentaufnahme der aktuellen Reihenfolge, vor einer
        // Umsortierung zu ziehen (von moveRow() per Pfeil-Button UND von
        // setupRowDrag() bei dragstart genutzt) — Grundlage für
        // correctFormulaLetters() danach.
        snapshotRowLetters() {
          const letterToUid = {};
          Object.entries(this.rowLetters).forEach(([rowUid, letter]) => {
            if (letter) letterToUid[letter] = rowUid;
          });
          return letterToUid;
        },
        // Korrigiert die Buchstaben-Referenzen (A/B/C …) in Formel-Zeilen
        // nach einer Umsortierung von this.rows: die Buchstaben sind rein
        // positionsabhängig (rowLetters-Getter), eine Formel wie "A/B"
        // speichert aber nur den Buchstaben, nicht die referenzierte Zeile
        // selbst — ohne diese Korrektur würde eine Formel nach dem
        // Umsortieren stillschweigend eine ANDERE Zeile referenzieren als
        // vorher gemeint. oldLetterToUid ist die vor der Umsortierung per
        // snapshotRowLetters() gezogene Momentaufnahme.
        correctFormulaLetters(oldLetterToUid) {
          const newLetterOfUid = this.rowLetters;
          this.rows.forEach(r => {
            if (r.row_type !== 'formula' || !r.formula) return;
            r.formula = r.formula.replace(/[A-Za-z]/g, ch => {
              const referencedUid = oldLetterToUid[ch.toUpperCase()];
              if (!referencedUid) return ch;
              // Die referenzierte Zeile gibt es nicht mehr (gelöscht, zur Trennlinie gemacht): „?“ statt des alten
              // Buchstabens, der jetzt eine andere Zeile meinte — die Formel zeigt dann einen Fehler statt eines falschen Werts.
              return newLetterOfUid[referencedUid] || '?';
            });
          });
        },
        removeRow(rowUid) {
          const oldLetterToUid = this.snapshotRowLetters();
          this.rows = this.rows.filter(r => r.uid !== rowUid);
          this.correctFormulaLetters(oldLetterToUid);
          this.load();
        },
        toggleGroupEntity(row, entityId) {
          const i = row.entity_ids.indexOf(entityId);
          if (i === -1) row.entity_ids.push(entityId); else row.entity_ids.splice(i, 1);
          this.load();
        },

        suggestRowLabel(row) { return suggestRowLabel(row); },
        columnPlaceholder(col) { return TableCompute.resolveLabel(suggestColumnLabel(col, this.periodYear), this.labelStart(col)); },
        // Tatsächlich angezeigter Spaltenname: eigene Beschriftung (mit
        // aufgelösten Platzhaltern) oder sonst der Vorschlag — dasselbe
        // Fallback-Prinzip wie resolvedRowLabel() unten.
        renderedColumnLabel(col) {
          const raw = col.label.trim();
          return TableCompute.resolveLabel(raw || suggestColumnLabel(col, this.effectivePeriodYear), this.labelStart(col));
        },
        // Tooltip für die Kopfzelle einer noch laufenden (unvollständigen)
        // Woche/Monat/Jahr-Spalte — z. B. "im laufenden Jahr · bis 21.09."
        // statt stillschweigend t("Jahr") zu zeigen, obwohl erst ein Teil des
        // Jahres vorliegt (Konzept "laufendes Jahr"). null (kein Tooltip)
        // bei einer abgeschlossenen Vor-Spalte oder bei Stunde/Tag.
        columnPeriodTooltip(col) {
          return TableCompute.currentPeriodNote(col, this.isCurrent[col.uid], this.windowEnds[col.uid]);
        },
        // Dieselbe Kennzeichnung wie columnPeriodTooltip(), aber als
        // Klartext-Zusatz für den CSV-Export (kein Hover verfügbar).
        columnExportLabel(col) {
          return this.renderedColumnLabel(col) + TableCompute.currentPeriodShortSuffix(col, this.isCurrent[col.uid], this.windowEnds[col.uid]);
        },
        suggestFormulaUnit(row) {
          for (const col of this.columns) {
            const cell = this.values[col.uid] && this.values[col.uid][row.uid];
            if (cell && cell.unit) return cell.unit;
          }
          return '';
        },
        versatzUnit(col) { return versatzUnit(col); },
        rangeLabelMismatch(col) { return rangeLabelMismatch(col); },
        insertColumnVariable(col, token, inputEl) { insertColumnVariable(col, token, inputEl); },
        clampOffset(col) { if (col.offset > 0) col.offset = 0; },
        // Tatsächlich angezeigter/gespeicherter Name — eigene Beschriftung,
        // sonst der Vorschlag (friendly_name der Entität), sonst zuletzt
        // t("(ohne Namen)"). Eine Methode statt zweier getrennter Stellen, damit
        // Vorschau-Tabelle und save() garantiert denselben Namen verwenden.
        // Sowohl die eigene Beschriftung (bei einer VOR MAX_ROW_LABEL_LENGTH
        // gespeicherten Tabelle länger als das jetzige maxlength auf dem
        // Feld) als auch der Vorschlag (1:1 der Entitäts-friendly_name, nie
        // durch maxlength begrenzt) werden hier gekappt — sonst würde eine
        // unangetastete alte Zeile beim nächsten Speichern an
        // MAX_TABLE_ROW_LABEL_LENGTH (main.py) scheitern, obwohl der Nutzer
        // an genau dieser Zeile nichts geändert hat.
        resolvedRowLabel(row) {
          const cap = s => s.length > MAX_ROW_LABEL_LENGTH ? s.slice(0, MAX_ROW_LABEL_LENGTH - 1) + '…' : s;
          if (row.row_type === 'separator') return cap(row.label.trim());
          const own = row.label.trim();
          if (own) return cap(own);
          const suggested = suggestRowLabel(row);
          return suggested ? cap(suggested) : t('(ohne Namen)');
        },

        // Alle Entität-/Gruppen-Zellen DERSELBEN Spalte im selben Abschnitt
        // (zwischen zwei Trennlinien) wie row — Grundlage für row.percent_of_total
        // (TableCompute.percentOfTotalCell rechnet nur noch, sucht sich die
        // Mitglieder aber nicht selbst, siehe Kommentar dort).
        sectionMemberCells(row, col) {
          const idx = this.rows.findIndex(r => r.uid === row.uid);
          if (idx < 0) return [];
          let start = 0;
          for (let j = idx - 1; j >= 0; j--) { if (this.rows[j].row_type === 'separator') { start = j + 1; break; } }
          let end = this.rows.length;
          for (let j = idx + 1; j < this.rows.length; j++) { if (this.rows[j].row_type === 'separator') { end = j; break; } }
          const cells = [];
          for (let j = start; j < end; j++) {
            const r = this.rows[j];
            if (r.row_type !== 'entity' && r.row_type !== 'group') continue;
            cells.push(this.values[col.uid] && this.values[col.uid][r.uid]);
          }
          return cells;
        },
        // Einziger Ort, an dem row.percent_of_total den rohen Zellwert durch
        // den Anteilswert ersetzt — cellNumberParts/cellUnit lesen beide von
        // hier, damit Zahl und Einheit (bzw. "%") nie auseinanderlaufen.
        displayCell(row, col) {
          const cell = this.values[col.uid] && this.values[col.uid][row.uid];
          if (row.percent_of_total) return TableCompute.percentOfTotalCell(cell, this.sectionMemberCells(row, col));
          return TableCompute.durationCell(cell, row);
        },
        // Dauerformat nur anbieten, wenn die Zeile Stunden liefert (oder schon darauf steht, damit man es zurücksetzen kann).
        canShowDuration(row) {
          if (TableCompute.isDurationFormat(row.display_format)) return true;
          return this.columns.some(col => {
            const cell = this.values[col.uid] && this.values[col.uid][row.uid];
            return !!cell && cell.value != null && cell.unit === 'h';
          });
        },
        cellNumberParts(row, col) {
          const cell = this.displayCell(row, col);
          // Anteil bewusst immer mit fester 1 Nachkommastelle statt der
          // spaltenweiten Einstellung — "23,4 %" ist unabhängig davon
          // sinnvoll lesbar, wie die Spalte sonst gerundet wird.
          return TableCompute.cellNumberParts(cell, row.percent_of_total ? '1' : col.decimals, this.style.explicit_missing);
        },
        cellUnit(row, col) {
          return TableCompute.cellUnit(this.displayCell(row, col));
        },
        cellError(row, col) {
          const cell = this.values[col.uid] && this.values[col.uid][row.uid];
          return !!(cell && cell.error);
        },
        // Minimum/Maximum DERSELBEN Spalte über alle Entität-/Gruppen-Zeilen
        // im selben Abschnitt (zwischen zwei Trennlinien) — bewusst
        // spaltenweise statt zeilenweise: eine Zeile enthält hier oft sehr
        // unterschiedliche Größenordnungen nebeneinander (Tag vs. Jahr
        // desselben Werts), ein Vergleich über die eigene Zeile hinweg wäre
        // daher irreführend (t("Jahr") sticht immer heraus, nur weil es ein
        // längerer Zeitraum ist). Sinnvoll ist stattdessen der Vergleich
        // MEHRERER Zeilen INNERHALB derselben Spalte (z. B. welches Gerät
        // verbraucht diesen Monat am meisten). Bewusst NUR Entität-/
        // Gruppen-Zeilen (nicht Formel/Summenzeile): eine Summenzeile ist
        // fast immer das Maximum ihres Abschnitts, rein weil sie andere
        // Zeilen aufaddiert — würde sie mitzählen, würde sie die Skala
        // verzerren UND selbst immer "heiß" erscheinen, ohne dass das
        // etwas über tatsächliches Verbrauchsverhalten aussagt.
        columnHeatmapRange(row, col) {
          const idx = this.rows.findIndex(r => r.uid === row.uid);
          if (idx < 0) return null;
          let start = 0;
          for (let j = idx - 1; j >= 0; j--) { if (this.rows[j].row_type === 'separator') { start = j + 1; break; } }
          let end = this.rows.length;
          for (let j = idx + 1; j < this.rows.length; j++) { if (this.rows[j].row_type === 'separator') { end = j; break; } }
          const vals = [];
          for (let j = start; j < end; j++) {
            if (this.rows[j].row_type !== 'entity' && this.rows[j].row_type !== 'group') continue;
            const cell = this.values[col.uid] && this.values[col.uid][this.rows[j].uid];
            if (cell && !cell.error && cell.value != null) vals.push(cell.value);
          }
          if (!vals.length) return null;
          return {min: Math.min(...vals), max: Math.max(...vals)};
        },
        heatmapStyleFor(row, col) {
          if (!col.heatmap || (row.row_type !== 'entity' && row.row_type !== 'group')) return '';
          const cell = this.values[col.uid] && this.values[col.uid][row.uid];
          return TableCompute.heatmapStyle(cell, this.columnHeatmapRange(row, col));
        },
        // row.hide_if_empty: automatisch ausblenden, wenn in JEDER sichtbaren
        // Spalte entweder kein Wert oder 0 steht (z. B. ein stillgelegtes
        // Gerät) — zusätzlich zum manuellen row.hidden-Toggle, nicht anstelle
        // davon (beide zusammen in rowVisible() unten geprüft).
        rowIsEmpty(row) {
          if (!row.hide_if_empty) return false;
          return this.columns.filter(c => !c.hidden).every(c => {
            const cell = this.values[c.uid] && this.values[c.uid][row.uid];
            return !cell || cell.value == null || cell.value === 0;
          });
        },
        rowVisible(row) {
          return !row.hidden && !this.rowIsEmpty(row);
        },
        isComparisonColumn(col) { return TableCompute.isComparisonColumn(col, this.effectivePeriodYear); },
        // Abweichung und „Vergleichsspalten zurücknehmen“ brauchen mindestens eine Spalte mit Versatz oder
        // Vorjahresvergleich — ohne sie bleibt die Tabelle gleich, die Chips sind dann gesperrt.
        get hasComparisonColumn() { return this.columns.some(col => TableCompute.isComparisonColumn(col, this.effectivePeriodYear)); },
        deviationText(row, col) {
          const baseIndex = this.columns.findIndex(candidate => candidate.uid === col.uid);
          const comparisonIndex = TableCompute.comparisonIndexForBase(this.columns, baseIndex, this.effectivePeriodYear);
          if (comparisonIndex < 0) return '';
          const baseCell = this.values[col.uid] && this.values[col.uid][row.uid];
          const comparisonCol = this.columns[comparisonIndex];
          const comparisonCell = this.values[comparisonCol.uid] && this.values[comparisonCol.uid][row.uid];
          return TableCompute.deviationText(baseCell, comparisonCell);
        },
        deviationTitle(row, col) {
          const baseIndex = this.columns.findIndex(candidate => candidate.uid === col.uid);
          const comparisonIndex = TableCompute.comparisonIndexForBase(this.columns, baseIndex, this.effectivePeriodYear);
          if (comparisonIndex < 0) return '';
          const comparisonCol = this.columns[comparisonIndex];
          const comparisonCell = this.values[comparisonCol.uid] && this.values[comparisonCol.uid][row.uid];
          const comparisonLabel = this.renderedColumnLabel(comparisonCol);
          // Zusatzhinweis samt Vergleichswert wie in dashboard-tiles.js: die
          // Zelle selbst zeigt weiterhin den vollständigen Zeitraum, nur der
          // Prozent-Vergleich ist auf "bisher vergangen" gekappt
          // (comparisonValue, siehe TableCompute.deviationText()). Nur für
          // Entität-/Gruppenzeilen vorhanden, siehe computeValues() in
          // table-compute.js. Statt einer vagen Phrase ("...zum aktuellen
          // Zeitpunkt") die tatsächliche Uhrzeit des Vergleichs-Cutoffs
          // (windowStart + elapsedSeconds derselben Spalte).
          const comparisonValueStr = TableCompute.comparisonValueText(comparisonCell, comparisonCol.decimals, row);
          if (!comparisonValueStr) return t('Gegenüber {label}', {label: comparisonLabel});
          const comparisonTimeStr = TableCompute.comparisonElapsedTimeText(
            this.windowStarts[comparisonCol.uid], this.elapsedSeconds[comparisonCol.uid], comparisonCol.range_key);
          return (comparisonTimeStr
            ? t('Gegenüber {label} bis {time}: {value}', {label: comparisonLabel, time: comparisonTimeStr, value: comparisonValueStr})
            : t('Gegenüber {label}: {value}', {label: comparisonLabel, value: comparisonValueStr}));
        },

        // Rechenkern in static/js/table-compute.js (TableCompute.computeValues) —
        // von der Dashboard-Kachel für dieselbe Tabelle genutzt, damit beide
        // garantiert dieselben Werte zeigen. Das arbeitet auf einfachen,
        // Index-basierten Arrays statt der hier üblichen uid-Objekte, deshalb
        // hier nur die Umwandlung dorthin und die Ergebnisse zurück in
        // this.values[col.uid][row.uid].
        // silent: Nachladen im Hintergrund (Chip) — keine "Lädt …"-Zeile, ein Fehler lässt die
        // alten Werte stehen, geänderte Zellen leuchten kurz auf.
        async load({silent = false} = {}) {
          if (!this.columns.length || !this.rows.length) {
            this.values = {}; this.windowStarts = {}; this.windowEnds = {}; this.isCurrent = {}; this.elapsedSeconds = {}; this.jumpPeriods = {};
            this.calendarYear = null;
            return;
          }
          const requestId = ++this._loadSeq;
          if (!silent) {
            this.loading = true;
            this.loadError = false;
          }
          const plainColumns = this.columns.map(c => ({
            range_key: c.range_key, offset: c.offset, year_over_year: c.year_over_year,
            hidden: !!c.hidden, in_sum: c.in_sum !== false,
          }));
          const plainRows = this.rows.map(r => ({
            row_type: r.row_type, entity_ids: r.entity_ids, formula: r.formula,
            formula_unit: r.formula_unit || '', aggregation: r.aggregation || 'auto',
            percent_of_total: !!r.percent_of_total, sum_mode: r.sum_mode || 'auto',
          }));
          let result;
          try {
            result = await TableCompute.computeValues(BASE, plainColumns, plainRows, {periodYear: this.effectivePeriodYear});
          } catch (error) {
            // Abfragefehler (HTTP-Status, Netz): als Fehler anzeigen, nicht als leere Tabelle.
            if (requestId === this._loadSeq && !silent) { this.loading = false; this.loadError = true; }
            return;
          }
          if (requestId !== this._loadSeq) return;  // überholt von einer neueren Anfrage
          const {values: computed, windowStarts, windowEnds, isCurrent, elapsedSeconds, summable, calendarYear} = result;
          this.calendarYear = calendarYear;
          const newValues = {};
          const newWindowStarts = {};
          const newWindowEnds = {};
          const newIsCurrent = {};
          const newElapsedSeconds = {};
          this.columns.forEach((col, ci) => {
            newValues[col.uid] = {};
            this.rows.forEach((row, ri) => { newValues[col.uid][row.uid] = computed[ci][ri]; });
            newWindowStarts[col.uid] = windowStarts[ci];
            newWindowEnds[col.uid] = windowEnds[ci];
            newIsCurrent[col.uid] = isCurrent[ci];
            newElapsedSeconds[col.uid] = elapsedSeconds[ci];
          });
          // Rohdaten für die Σ-Spalte merken, damit ein Umschalten von
          // "in Σ"/"ausgeblendet" ohne neue Serverabfrage neu summiert (siehe
          // recomputeRowSums()).
          if (silent) this.markChangedCells(newValues);
          this._computedByUid = Object.fromEntries(this.columns.map((col, ci) => [col.uid, computed[ci]]));
          this._summable = summable;
          this.values = newValues;
          this.windowStarts = newWindowStarts;
          this.windowEnds = newWindowEnds;
          this.isCurrent = newIsCurrent;
          this.elapsedSeconds = newElapsedSeconds;
          this.jumpPeriods = Object.fromEntries(this.columns.map(col => [col.uid, this.jumpPeriod(col)]));
          this.recomputeRowSums();
          this.loading = false;
          this._lastRefresh = Date.now();
        },

        // Zellen, deren Wert sich gegenüber dem bisherigen geändert hat, für ~1,5 s markieren.
        markChangedCells(newValues) {
          const changed = {};
          this.columns.forEach(col => {
            this.rows.forEach(row => {
              const before = this.values[col.uid] && this.values[col.uid][row.uid];
              const after = newValues[col.uid] && newValues[col.uid][row.uid];
              if (before && after && before.value !== after.value) changed[col.uid + ':' + row.uid] = true;
            });
          });
          this.flashed = changed;
          if (Object.keys(changed).length) setTimeout(() => { this.flashed = {}; }, 1500);
        },

        // Grund, warum das Nachladen gerade ruht: null (läuft), 'off' (abgeschaltet), 'edit' (Editor offen)
        // oder 'past' (alle Spalten vergangene Zeiträume, die sich nicht mehr ändern).
        refreshPause() {
          if (!this.refreshOn) return 'off';
          if (this.editing) return 'edit';
          const flags = Object.values(this.isCurrent);
          if (flags.length && !flags.some(Boolean)) return 'past';
          return null;
        },
        refreshChipText() {
          const pause = this.refreshPause();
          if (pause === 'off') return t('Aus');
          if (pause === 'edit') return t('Pausiert · Editor');
          if (pause === 'past') return t('Pausiert · vergangen');
          return t('Aktuell');
        },
        refreshChipTitle() {
          const pause = this.refreshPause();
          if (pause === 'off') return t('Die automatische Aktualisierung ist ausgeschaltet.');
          if (pause === 'edit') return t('Im Editor würde ein Nachladen deine Eingaben stören. Nach dem Speichern geht es weiter.');
          if (pause === 'past') return t('Die Zeiträume sind abgeschlossen, die Werte ändern sich nicht mehr.');
          return t('Zuletzt aktualisiert vor {s} s', {s: this.refreshAge});
        },
        refreshInfo() {
          if (this.refreshPause()) return t('Keine automatische Aktualisierung.');
          return t('Zuletzt vor {s} s · nächste in {n} s', {s: this.refreshAge, n: Math.max(0, REFRESH_INTERVAL_MS / 1000 - this.refreshAge)});
        },
        async refreshNow() {
          this.refreshMenuOpen = false;
          await this.load({silent: true});
          this.refreshAge = 0;
        },
        // Einmal pro Sekunde geprüft, alle 60 s nachgeladen — nur bei sichtbarem Tab und ohne Pause. Kehrt man
        // nach längerer Zeit in den Tab zurück, lädt der nächste Takt sofort.
        refreshTick() {
          if (!this.$root.isConnected) { clearInterval(this._refreshTimer); return; }
          const age = Date.now() - this._lastRefresh;
          if (this.refreshMenuOpen) this.refreshAge = Math.round(age / 1000);
          if (age >= REFRESH_INTERVAL_MS && document.visibilityState === 'visible'
              && !this.refreshPause() && !this.loading && !this.saving) {
            this.refreshNow();
          }
        },

        // Σ-Spalte (style.show_row_sum): reine Client-Rechnung auf den schon
        // geladenen Werten, siehe TableCompute.computeRowSums().
        recomputeRowSums() {
          if (!this._computedByUid) { this.rowSums = {}; this.sumOverlapping = false; return; }
          const values = this.columns.map(c => this._computedByUid[c.uid] || []);
          const cols = this.columns.map(c => ({hidden: !!c.hidden, in_sum: c.in_sum !== false}));
          const rows = this.rows.map(r => ({
            row_type: r.row_type, formula: r.formula, formula_unit: r.formula_unit || '',
            aggregation: r.aggregation || 'auto', percent_of_total: !!r.percent_of_total, sum_mode: r.sum_mode || 'auto',
          }));
          const sums = TableCompute.computeRowSums(cols, rows, values, this._summable);
          const bySums = {};
          this.rows.forEach((row, ri) => { bySums[row.uid] = sums[ri]; });
          this.rowSums = bySums;
          this.$nextTick(() => this.syncColumnNumberPositions());
          this.sumOverlapping = TableCompute.sumOverlap(
            cols, this.columns.map(c => (this.windowStarts[c.uid] ?? null)), this.columns.map(c => (this.windowEnds[c.uid] ?? null)));
        },
        // Nachkommastellen der Σ-Zelle: die der ersten einbezogenen Spalte.
        sumDecimals(row) {
          if (row.percent_of_total) return '1';
          const col = this.columns.find(c => !c.hidden && c.in_sum !== false);
          return col ? col.decimals : 'auto';
        },
        sumCell(row) { return TableCompute.durationCell(this.rowSums[row.uid] || null, row); },
        sumNumberParts(row) {
          return TableCompute.cellNumberParts(this.sumCell(row), this.sumDecimals(row), this.style.explicit_missing);
        },
        sumUnit(row) { return TableCompute.cellUnit(this.sumCell(row)); },
        sumLabel() { return (this.style.row_sum_label || '').trim() || 'Σ'; },
        // Nach Summierbarkeit: warum die Σ-Zelle leer ist (Tooltip).
        sumEmptyTitle(row) {
          if (this.sumCell(row)) return '';
          if (row.row_type === 'formula') return t('Die Formel verweist auf eine Zeile ohne Summe');
          if (row.row_type === 'summary') return t('Enthält Zeilen ohne Summe');
          return t('Für diese Zeile ergibt eine Summe über die Zeiträume keinen Sinn (Durchschnitt, Minimum, Maximum oder Zustand)');
        },
        sumSkippedColumns() { return this.columns.filter(c => !c.hidden && c.in_sum === false); },

        async save() {
          // Enter im Namensfeld ruft save() direkt auf, am gesperrten Knopf vorbei: ohne diesen Wächter entstanden bei
          // Doppel-Enter oder Enter plus Klick zwei Einträge.
          if (this.saving) return;
          if (!this.name.trim()) { appAlert(t('Bitte einen Namen für die Tabelle angeben.')); return; }
          if (!this.columns.length) { appAlert(t('Bitte mindestens eine Spalte anlegen.')); return; }
          if (!this.rows.length) { appAlert(t('Bitte mindestens eine Zeile anlegen.')); return; }
          for (const row of this.rows) {
            if ((row.row_type === 'entity' || row.row_type === 'group') && !row.entity_ids.length) {
              appAlert(t('Zeile "{label}" braucht mindestens eine Entität.', {label: this.resolvedRowLabel(row)}));
              return;
            }
            if (row.row_type === 'formula' && !row.formula.trim()) {
              appAlert(t('Zeile "{label}" braucht eine Formel.', {label: this.resolvedRowLabel(row)}));
              return;
            }
          }
          this.saving = true;
          this.savedMessage = '';
          const body = {
            name: this.name.trim(),
            columns: this.columns.map(c => ({
              label: c.label.trim() || suggestColumnLabel(c, this.periodYear), range_key: c.range_key, offset: c.offset || 0,
              year_over_year: !!c.year_over_year, decimals: c.decimals || 'auto', hidden: !!c.hidden,
              group_label: (c.group_label || '').trim(), heatmap: !!c.heatmap,
              width: c.width || null, in_sum: c.in_sum !== false,
            })),
            rows: this.rows.map(r => ({
              label: this.resolvedRowLabel(r), row_type: r.row_type,
              entity_ids: (r.row_type === 'separator' || r.row_type === 'summary') ? [] : r.entity_ids,
              formula: (r.row_type === 'separator' || r.row_type === 'summary') ? '' : r.formula,
              formula_unit: r.row_type === 'formula' ? (r.formula_unit || '').trim() : '',
              aggregation: r.row_type === 'summary'
                ? (r.aggregation === 'avg' ? 'avg' : 'sum')
                : ((r.row_type === 'entity' || r.row_type === 'group') ? (r.aggregation || 'auto') : 'auto'),
              bold: !!r.bold,
              hidden: !!r.hidden,
              show_label: r.row_type === 'separator' ? !!r.show_label : false,
              hide_line: r.row_type === 'separator' ? !!r.hide_line : false,
              accent: r.row_type === 'formula' ? !!r.accent : false,
              percent_of_total: (r.row_type === 'entity' || r.row_type === 'group') ? !!r.percent_of_total : false,
              hide_if_empty: (r.row_type === 'entity' || r.row_type === 'group') ? !!r.hide_if_empty : false,
              sum_mode: (r.row_type === 'entity' || r.row_type === 'group' || r.row_type === 'formula') ? (r.sum_mode || 'auto') : 'auto',
              display_format: (r.row_type === 'entity' || r.row_type === 'group' || r.row_type === 'formula') ? (TableCompute.isDurationFormat(r.display_format) ? r.display_format : 'auto') : 'auto',
            })),
            style: this.style,
            period_year: this.periodYear,
          };
          try {
            const url = TABLE_ID ? `${BASE}/tables/${TABLE_ID}` : `${BASE}/tables`;
            const res = await fetch(url, {
              method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
            });
            if (!res.ok) {
              const err = await res.json().catch(() => ({}));
              appAlert(err.detail || t('Speichern fehlgeschlagen.'));
              return;
            }
            const data = await res.json();
            // Nach dem Anlegen bleibt der Speichern-Knopf bis zum Seitenwechsel gesperrt: Sonst wurde er im finally wieder
            // frei, und ein zweiter Klick legte das Objekt doppelt an (Code-Review F-N6).
            if (!TABLE_ID) {
              this._navigating = true;
              window.location.href = `${BASE}/tables/${data.id}`;
              return;
            }
            this.savedEntityIds = body.rows.flatMap(r => r.entity_ids);
            this.savedMessage = t('✓ Gespeichert');
            this.editing = false;
            setTimeout(() => { this.savedMessage = ''; }, 2000);
          } catch (error) {
            // Netzwerkfehler: fetch() wirft nur dann; sonst bliebe nur der wieder freigegebene Knopf als Hinweis.
            appAlert(t('Speichern fehlgeschlagen.'));
          } finally {
            if (!this._navigating) this.saving = false;
          }
        },

        async deleteTable() {
          if (!await appConfirm(t('Diese Tabelle wirklich löschen?'), {danger: true})) return;
          // fetch() wirft bei 4xx/5xx nicht — ohne Prüfung führte ein
          // fehlgeschlagenes Löschen kommentarlos zur Liste, die Tabelle
          // stand dort weiter. Dieselbe Meldung wie in tables.js.
          let response;
          try {
            response = await fetch(`${BASE}/tables/${TABLE_ID}/delete`, {method: 'POST'});
          } catch (e) {
            response = null;
          }
          if (!response || !response.ok) {
            appAlert(t('Löschen fehlgeschlagen.'));
            return;
          }
          window.location.href = `${BASE}/tables`;
        },

        // Verwirft unsaved Änderungen — dieselbe Begründung wie cancelEdit()
        // in chart_editor.js: ohne TABLE_ID gibt es keinen gespeicherten
        // Stand, sonst neu laden statt jedes reaktive Feld einzeln
        // zurückzusetzen.
        cancelEdit() {
          if (!TABLE_ID) { window.location.href = `${BASE}/tables`; return; }
          window.location.reload();
        },

        // Position/Höhe EINES Buchstaben-Badges in .tbl-letters-gutter — aus
        // letterPositions (von syncLetterPositions() gemessen), nicht
        // errechnet. Ohne Eintrag (z. B. bevor die erste Messung lief) bleibt
        // der Slot unsichtbar statt bei 0/0 zu "kleben".
        letterSlotStyle(rowUid) {
          const p = this.letterPositions[rowUid];
          if (!p) return 'display:none;';
          return `top:${p.top}px;height:${p.height}px;`;
        },
        // Liest die TATSÄCHLICH gerenderten Zeilen-Positionen der echten
        // Tabelle (x-ref="previewTable") aus und überträgt sie unverändert
        // auf die Badges nebenan — siehe ausführlichen Kommentar bei
        // .tbl-letters-gutter im CSS oben, warum eine Messung statt eines
        // per CSS nachgebauten Zwillings die robuste Wahl ist. Läuft über
        // getBoundingClientRect()-Differenzen (nicht offsetTop), weil
        // offsetTop vom nächsten POSITIONIERTEN Vorfahren abhängt, der hier
        // nicht zuverlässig die Tabelle selbst ist.
        syncLetterPositions() {
          const table = this.$refs.previewTable;
          if (!table || !table.isConnected) return;
          const tableRect = table.getBoundingClientRect();
          const positions = {};
          table.querySelectorAll('tr[data-row-uid]').forEach(tr => {
            // Ausgeblendete Zeilen (x-show="!row.hidden") stehen weiter im
            // DOM (display:none), liefern aber ein Nullrechteck — ohne
            // diesen Filter würde ihr Badge fälschlich oben an der Tabelle
            // "kleben" statt (über letterSlotStyle()) unsichtbar zu bleiben.
            if (tr.offsetParent === null) return;
            const r = tr.getBoundingClientRect();
            positions[tr.dataset.rowUid] = {top: r.top - tableRect.top, height: r.height};
          });
          this.letterPositions = positions;
          this.gutterHeight = tableRect.height;
          // Höhe der Gruppen-Kopfzeile für die zweite (Zeitraum-)Kopfzeile
          // bei "Header fixieren" — siehe Kommentar bei
          // .tbl-style-sticky-header tr.tbl-header-row th oben.
          const groupRow = table.querySelector('tr.tbl-group-header-row');
          const groupH = (groupRow && groupRow.offsetParent !== null) ? groupRow.getBoundingClientRect().height : 0;
          table.style.setProperty('--tbl-group-header-h', groupH + 'px');
        },

        // Position/Breite EINES Zahlen-Badges in .tbl-numbers-track — aus
        // colNumberPositions (von syncColumnNumberPositions() gemessen).
        // Kein top/height wie bei letterSlotStyle() (die Zeile ist immer
        // gleich hoch), sondern left/width, da Spalten unterschiedlich
        // breit sind. Ohne Eintrag bleibt der Slot unsichtbar statt bei 0/0
        // zu "kleben" — dieselbe Begründung wie letterSlotStyle().
        colNumberSlotStyle(colUid) {
          const p = this.colNumberPositions[colUid];
          if (!p) return 'display:none;';
          return `left:${p.left}px;width:${p.width}px;`;
        },
        // Liest die TATSÄCHLICH gerenderten Spalten-Positionen der echten
        // Tabelle aus (analog zu syncLetterPositions() oben, nur horizontal
        // statt vertikal — der Kopfzeilen-th trägt dafür data-col-uid).
        // left ist relativ zum linken Tabellenrand, bleibt also unabhängig
        // vom aktuellen Scroll-Stand korrekt (Tabelle UND th verschieben
        // sich beim Scrollen um denselben Betrag, die Differenz ändert sich
        // nicht) — nur das SICHTBARE Fenster (.tbl-numbers-gutter,
        // overflow:hidden) muss dem Scrollen folgen, siehe
        // onPreviewScroll() unten.
        syncColumnNumberPositions() {
          const table = this.$refs.previewTable;
          if (!table || !table.isConnected) return;
          const tableRect = table.getBoundingClientRect();
          const headerRow = Array.from(table.querySelectorAll('tr.tbl-header-row'))
            .find(tr => !tr.classList.contains('tbl-group-header-row'));
          if (!headerRow) return;
          const positions = {};
          headerRow.querySelectorAll('th[data-col-uid]').forEach(th => {
            if (th.offsetParent === null) return;
            const r = th.getBoundingClientRect();
            positions[th.dataset.colUid] = {left: r.left - tableRect.left, width: r.width};
          });
          this.colNumberPositions = positions;
          this.numbersTrackWidth = tableRect.width;
          this.onPreviewScroll();
        },
        // .tbl-numbers-gutter clippt (overflow:hidden) auf die sichtbare
        // Breite von .tbl-wrap — ihr Inhalt (.tbl-numbers-track, dieselbe
        // Gesamtbreite wie die echte Tabelle) folgt per transform exakt
        // demselben scrollLeft, statt selbst zu scrollen. Dieselbe Technik
        // wie ein "eingefrorener" Tabellenkopf, ohne die echte Tabelle
        // anzufassen.
        onPreviewScroll() {
          const wrap = this.$refs.previewWrap;
          const track = this.$refs.numbersTrack;
          if (wrap && track) track.style.transform = `translateX(${-wrap.scrollLeft}px)`;
        },

        init() {
          this.load();
          if (TABLE_ID) {
            this._refreshTimer = setInterval(() => this.refreshTick(), 1000);
            document.addEventListener('visibilitychange', () => this.refreshTick());
          }
          // .tbl-columns/.tbl-rows stecken in einem x-if="editing" — bei
          // jedem Wechsel auf "editing" wird der Container neu erzeugt (der
          // dragBound-Marker geht dabei verloren), deshalb hier neu binden,
          // nicht nur einmalig beim ersten Laden.
          // Die Σ-Spalte verschiebt die Zeitspalten, ohne die Tabellenbreite zu
          // ändern — der ResizeObserver unten meldet dann nichts, die
          // Nummern über den Spalten (1, 2, 3 …) müssen also ausdrücklich
          // neu gemessen werden.
          ['style.show_row_sum', 'style.row_sum_position', 'style.row_sum_label'].forEach(path => {
            this.$watch(path, () => this.$nextTick(() => this.syncColumnNumberPositions()));
          });
          this.$watch('editing', v => {
            // Ein geblättertes Jahr gehört nur zur Ansicht, der Editor zeigt den gespeicherten Zeitbezug.
            if (this.periodYear !== null) { this.viewYear = null; this.load(); }
            if (v) this.$nextTick(() => { setupColumnDrag(); setupRowDrag(); this.syncLetterPositions(); this.syncColumnNumberPositions(); });
          });
          if (this.editing) this.$nextTick(() => { setupColumnDrag(); setupRowDrag(); });
          // ResizeObserver statt einzelner Watcher auf rows/columns/style —
          // jede Änderung, die die Zeilenhöhen der echten Tabelle beeinflussen
          // könnte (Zeile hinzugefügt/entfernt, Dichte/Rahmen umgeschaltet,
          // geladene Werte ändern die Zellenbreite/Umbruch, Schriftgrößen-
          // Skalierung), ändert zwangsläufig auch deren Gesamthöhe — genau
          // das beobachtet der ResizeObserver, ganz ohne jede einzelne
          // mögliche Ursache selbst auflisten zu müssen. Dieselbe Größen-
          // änderung kann auch Spaltenbreiten verschieben (z. B. Spalte
          // hinzugefügt/entfernt/versteckt), deshalb hier auch die
          // Spalten-Positionen neu messen.
          this.$nextTick(() => {
            const table = this.$refs.previewTable;
            if (table && window.ResizeObserver) {
              new ResizeObserver(() => { this.syncLetterPositions(); this.syncColumnNumberPositions(); }).observe(table);
            }
            this.syncLetterPositions();
            this.syncColumnNumberPositions();
            const transposed = this.$refs.transposedWrap;
            if (transposed && window.ResizeObserver) new ResizeObserver(() => this.syncTransposedMarks()).observe(transposed);
          });
        },
      };
    }
