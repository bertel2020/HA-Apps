// Seite „Zählerstände“: Stichtag wechseln (die Seite wird dafür neu geladen), Liste bearbeiten, Stände kopieren.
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

  return {
    meters: [], dates: [], error: '', status: '', busy: false,

    // Die klebende Stichtagsleiste (Handy) sitzt unter der Kopfzeile, deren Höhe mit Demo-Banner abweicht.
    init() {
      const header = document.querySelector('.page-sticky-header');
      if (header) this.$el.style.setProperty('--meter-top', header.offsetHeight + 'px');
    },

    // Die Uhrzeit bleibt beim Tageswechsel über den Kalender bewusst nicht stehen: neuer Tag, wieder Tagesende.
    openDay(day) { go({date: day}); },
    openTime(day, input) { if (input.value !== input.defaultValue) go({pick, date: day, time: input.value}); },

    openEditor(withDate = false) {
      this.meters = config.meters.map(meter => ({...meter}));
      this.dates = config.dates.map(entry => ({
        name: entry.name,
        yearly: entry.day.length === 5,
        // Jährliche Stichtage brauchen fürs Datumsfeld ein Jahr; 2024 kennt auch den 29. Februar.
        date: entry.day.length === 5 ? '2024-' + entry.day : entry.day,
      }));
      this.error = '';
      this.$refs.editor.showModal();
      if (withDate) this.addDate();
    },
    label(entityId) { return (options.find(o => o.entity_id === entityId) || {}).label || entityId; },
    warning(entityId) { return (options.find(o => o.entity_id === entityId) || {}).warning || ''; },
    available() { return options.filter(o => !this.meters.some(meter => meter.entity_id === o.entity_id)); },
    add(entityId) { if (entityId) this.meters.push({entity_id: entityId, number: ''}); },
    move(i, direction) { this.meters.splice(i + direction, 0, this.meters.splice(i, 1)[0]); },
    addDate() {
      this.dates.push({name: '', date: '', yearly: true});
      this.$nextTick(() => {
        const inputs = this.$refs.editor.querySelectorAll('.meter-date-list input[type=text]');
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
        dates: this.dates.map(entry => ({name: entry.name, day: entry.yearly ? entry.date.slice(5) : entry.date})),
      }));
    },
    fromEnergy() { this.post('/zaehlerstaende/from-energy'); },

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
      const label = button.dataset.done ? button.textContent : '';
      if (label) button.textContent = button.dataset.done;
      else this.status = t('In Zwischenablage kopiert.');
      setTimeout(() => {
        button.classList.remove('is-copied');
        if (label) button.textContent = label;
        this.status = '';
      }, 2000);
    },
    // Einzeln nur die Zahl: Sie soll in das Eingabefeld beim Versorger passen.
    copyOne(button) { this.copy(button.closest('.meter-row').dataset.value, button); },
    copyAll(button) {
      const lines = [...document.querySelectorAll('.meter-list .meter-row[data-value]')]
        .filter(row => row.dataset.value)
        .map(row => ['name', 'number', 'value', 'unit', 'measured'].map(key => row.dataset[key]).join('\t'));
      this.copy(lines.join('\n'), button);
    },
  };
}
