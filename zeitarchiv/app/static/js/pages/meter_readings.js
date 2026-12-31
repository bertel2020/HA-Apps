// Seite „Zählerstände“: Stichtag wechseln (die Seite wird dafür neu geladen), Liste bearbeiten, Stände kopieren.
// Lage einer schwebenden Liste an ihrem Knopf: darunter, sonst darüber, sonst so hoch wie der größere Platz.
function meterListPlace(anchor, height, view, min = 160) {
  const gap = 4, edge = 8;
  const below = view.height - anchor.bottom - gap - edge;
  const above = anchor.top - gap - edge;
  const up = height > below && above > below;
  const maxHeight = Math.min(height, up ? above : below);
  const width = Math.min(Math.max(anchor.width, min), view.width - 2 * edge);
  return {
    top: up ? anchor.top - gap - maxHeight : anchor.bottom + gap,
    left: Math.max(edge, Math.min(anchor.left, view.width - width - edge)),
    width,
    maxHeight,
  };
}

function meterReadings(base, config, options, pick) {
  const go = params => {
    const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value)).toString();
    location.search = query ? '?' + query : '';
  };
  // navigator.clipboard gibt es nur über HTTPS; die App läuft meist über HTTP im Heimnetz.
  const writeText = async text => {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    if (!ok) throw new Error('copy');
  };

  const monthDay = entry => `${String(entry.month).padStart(2, '0')}-${String(entry.day).padStart(2, '0')}`;

  return {
    meters: [], dates: [], error: '', status: '', busy: false,
    groups: [], extras: [], picked: [], intoEditor: false, loading: false, tab: 'meters', unfolded: [], opened: [], dragFrom: null, dragOver: null,
    months: [t('Januar'), t('Februar'), t('März'), t('April'), t('Mai'), t('Juni'),
      t('Juli'), t('August'), t('September'), t('Oktober'), t('November'), t('Dezember')],

    // Die Liste schwebt über dem Dialog (position: fixed), damit er nicht wächst und nichts abschneidet.
    placeList(button, list, cap = Infinity, min = 160) {
      list.style.maxHeight = 'none';
      const place = meterListPlace(button.getBoundingClientRect(), Math.min(list.scrollHeight + 2, cap),
        {width: window.innerWidth, height: window.innerHeight}, min);
      Object.entries(place).forEach(([name, value]) => { list.style[name] = `${value}px`; });
    },

    init() {
      // Die Startkarte zeigt die Netzzähler mit Stand.
      if (this.$root.querySelector('.meter-select')) this.loadGroups();
    },

    // Die Uhrzeit bleibt beim Tageswechsel über den Kalender bewusst nicht stehen: neuer Tag, wieder Tagesende.
    openDay(day) { go({date: day}); },
    openTime(day, input) { if (input.value !== input.defaultValue) go({pick, date: day, time: input.value}); },

    openEditor() {
      this.meters = config.meters.map(meter => ({...meter}));
      // Gespeichert bleibt „MM-TT“ (jährlich) oder das volle Datum (einmalig).
      this.dates = config.dates.map(({name, day}) => {
        const yearly = day.length === 5;
        return {name, yearly, day: String(Number(day.slice(-2))), month: Number(day.slice(-5, -3)), date: yearly ? '' : day};
      });
      this.tab = 'meters';
      this.error = '';
      this.$refs.editor.showModal();
    },
    label(entityId) { return (options.find(o => o.entity_id === entityId) || {}).label || entityId; },
    warning(entityId) { return (options.find(o => o.entity_id === entityId) || {}).warning || ''; },
    available() { return options.filter(o => !this.meters.some(meter => meter.entity_id === o.entity_id)); },
    add(entityId) { if (entityId) this.meters.push({entity_id: entityId, number: ''}); },
    move(i, direction) { this.meters.splice(i + direction, 0, this.meters.splice(i, 1)[0]); },
    setYearly(entry, yearly) {
      if (entry.yearly === yearly) return;
      entry.yearly = yearly;
      if (yearly) {
        if (entry.date) Object.assign(entry, {day: String(Number(entry.date.slice(8))), month: Number(entry.date.slice(5, 7))});
      } else if (entry.day) {
        const year = entry.date ? entry.date.slice(0, 4) : new Date().getFullYear();
        entry.date = `${year}-${monthDay(entry)}`;
      }
    },
    // Klick auf die Zeile; Links und Knöpfe darin behalten ihre eigene Wirkung.
    toggleRow(event, entityId) {
      if (event && event.target.closest('a, button')) return;
      this.opened = this.opened.includes(entityId) ? this.opened.filter(id => id !== entityId) : [...this.opened, entityId];
    },
    // Ziehen am Griff; am Handy gibt es das nicht, dafür sind die Pfeile da.
    dragStart(i, event) {
      this.dragFrom = i;
      event.dataTransfer.setData('text/plain', String(i));  // Firefox zieht sonst nicht
      const row = event.target.closest && event.target.closest('.meter-row');
      if (row) event.dataTransfer.setDragImage(row, 12, 12);
    },
    dropOn(i) {
      if (this.dragFrom !== null) this.meters.splice(i, 0, this.meters.splice(this.dragFrom, 1)[0]);
      this.dragFrom = this.dragOver = null;
    },
    addDate() {
      this.dates.push({name: '', yearly: true, day: '', month: 12, date: ''});
      this.$nextTick(() => {
        const inputs = this.$refs.editor.querySelectorAll('.meter-date-name');
        if (inputs.length) inputs[inputs.length - 1].focus();
      });
    },

    async post(url, body) {
      this.busy = true;
      this.error = '';
      try {
        const response = await fetch(base + url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body});
        if (!response.ok) {
          const detail = (await response.json().catch(() => ({}))).detail;
          throw new Error(typeof detail === 'string' ? detail : t('Speichern fehlgeschlagen.'));
        }
        // Ohne Schnellwahl in der Adresse: ein entfernter Stichtag verschöbe sonst die Nummern.
        location.search = '';
      } catch (error) {
        this.error = error.message;
        this.busy = false;
      }
    },
    save() {
      this.post('/zaehlerstaende/config', JSON.stringify({
        meters: this.meters,
        dates: this.dates.map(entry => ({name: entry.name, day: entry.yearly ? monthDay(entry) : entry.date})),
      }));
    },

    // Auswahl nach Gruppen: aus der Startkarte wird sofort gespeichert, aus dem Bearbeiten-Dialog erst mit dessen „Speichern“.
    async loadGroups() {
      this.groups = [];
      this.extras = [];
      this.picked = [];
      this.error = '';
      this.busy = false;
      this.loading = true;
      try {
        const response = await fetch(base + '/zaehlerstaende/energy');
        if (!response.ok) throw new Error(String(response.status));
        this.groups = (await response.json()).groups;
      } catch (error) {
        this.error = t('Laden fehlgeschlagen.');
        return;
      } finally {
        this.loading = false;
      }
      // Nur eine Gruppe steht offen, sonst wird der Dialog zur langen Liste.
      this.unfolded = this.groups.length ? [(this.groups.find(group => group.key === 'netz') || this.groups[0]).key] : [];
      // Vorausgewählt ist nur das Netz: Diese Stände fragt der Versorger ab.
      const grid = this.groups.find(group => group.key === 'netz');
      if (grid) this.free(grid).forEach(meter => this.toggle(meter.entity_id, true));
      this.extras = this.extras.filter(extra => !this.inGroups(extra.entity_id));
    },
    openEnergy(intoEditor) {
      this.intoEditor = intoEditor;
      this.$refs.energy.showModal();
      return this.loadGroups();
    },
    // Aus der Startkarte: Die Gruppen sind schon geladen, Häkchen bleiben beim Schließen erhalten.
    openSelection() {
      this.intoEditor = false;
      this.$refs.energy.showModal();
      if (this.error) return this.loadGroups();
    },
    get gridMeters() { return (this.groups.find(group => group.key === 'netz') || {}).meters || []; },
    takeGrid() {
      const meters = this.gridMeters.map(meter => ({entity_id: meter.entity_id, number: ''}));
      return this.post('/zaehlerstaende/config', JSON.stringify({meters, dates: config.dates}));
    },
    get shownGroups() {
      return this.extras.length ? [...this.groups, {key: 'weitere', label: t('Weitere'), meters: this.extras}] : this.groups;
    },
    isOpen(group) { return this.unfolded.includes(group.key); },
    toggleFold(key) { this.unfolded = this.unfolded.includes(key) ? this.unfolded.filter(k => k !== key) : [...this.unfolded, key]; },
    inGroups(entityId) { return this.groups.some(group => group.meters.some(meter => meter.entity_id === entityId)); },
    pickable() { return options.filter(o => !this.picked.includes(o.entity_id)); },
    addExtra(entityId) {
      if (!entityId) return;
      if (!this.inGroups(entityId) && !this.extras.some(extra => extra.entity_id === entityId)) {
        this.extras.push({entity_id: entityId, name: this.label(entityId), role: '', value: null, unit: ''});
      }
      this.toggle(entityId, true);
      // Die Gruppe des Treffers aufklappen, sonst sieht man nicht, was passiert ist.
      const hit = this.shownGroups.find(group => group.meters.some(meter => meter.entity_id === entityId));
      if (hit && !this.isOpen(hit)) this.toggleFold(hit.key);
    },
    isListed(entityId) { return (this.intoEditor ? this.meters : config.meters).some(meter => meter.entity_id === entityId); },
    free(group) { return group.meters.filter(meter => !this.isListed(meter.entity_id)); },
    countIn(group) { return group.meters.filter(meter => this.isListed(meter.entity_id) || this.picked.includes(meter.entity_id)).length; },
    groupState(group) {
      const count = this.countIn(group);
      return count === group.meters.length ? 'all' : count ? 'some' : 'none';
    },
    toggle(entityId, on) {
      this.picked = this.picked.filter(id => id !== entityId);
      if (on) this.picked.push(entityId);
    },
    toggleGroup(group, on) { this.free(group).forEach(meter => this.toggle(meter.entity_id, on)); },
    takeOver() {
      // Reihenfolge wie in der Tabelle, nicht wie angeklickt.
      const added = this.shownGroups.flatMap(group => group.meters).map(meter => meter.entity_id)
        .filter(id => this.picked.includes(id)).map(id => ({entity_id: id, number: ''}));
      if (this.intoEditor) {
        this.meters.push(...added);
        this.$refs.energy.close();
        return;
      }
      this.post('/zaehlerstaende/config', JSON.stringify({meters: [...config.meters, ...added], dates: config.dates}));
    },

    async copy(text, button) {
      try {
        await writeText(text);
      } catch (error) {
        this.status = t('Kopieren fehlgeschlagen.');
        return;
      }
      this.status = '';
      button.classList.add('is-copied');
      // Knöpfe mit Text sagen es selbst; der Symbolknopf wird nur eingefärbt und meldet es in der Statuszeile.
      const label = button.dataset.done ? (button.dataset.label ||= button.textContent) : '';
      if (label) button.textContent = button.dataset.done;
      else this.status = t('In Zwischenablage kopiert.');
      clearTimeout(button.copyTimer);
      button.copyTimer = setTimeout(() => {
        button.classList.remove('is-copied');
        if (label) button.textContent = label;
        this.status = '';
      }, 2000);
    },
    // Einzeln nur die Zahl: Sie soll in das Eingabefeld beim Versorger passen.
    copyOne(button) { this.copy(button.closest('tr').dataset.value, button); },
    copyAll(button) {
      const lines = [...document.querySelectorAll('.meter-dt tr[data-value]')]
        .filter(row => row.dataset.value)
        .map(row => ['name', 'number', 'value', 'unit', 'measured'].map(key => row.dataset[key]).join('\t'));
      this.copy(lines.join('\n'), button);
    },
  };
}
