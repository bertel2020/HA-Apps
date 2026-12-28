// Dialog „Sprung ausgleichen“ (_counter_jump_dialog.html), gemeinsam für „Zu prüfen“ und „Bereinigen“.
// CounterJump.open({entity, ts, until, name, trigger, done}): until ist der letzte Wert eines Anstiegs über mehrere Werte, done(Eintrag) nach dem Ausgleichen, sonst geht der Fokus zurück an trigger.
// CounterJump.undo(entity, ts): Promise mit true, wenn der Ausgleich zurückgenommen ist.
window.CounterJump = (function () {
  const dialog = document.getElementById('jump-dialog');
  if (!dialog) return null;
  const info = document.getElementById('jump-info');
  const form = dialog.querySelector('form');
  const input = document.getElementById('jump-consumed');
  const invalid = document.getElementById('jump-invalid');
  const submit = form.querySelector('[type=submit]');
  const part = name => dialog.querySelector('[data-jump="' + name + '"]');
  let current = null;  // {entity, ts, trigger, done, shown}
  let infoTrigger = null;
  let opening = false;
  let saving = false;
  let asked = 0;  // laufende Nummer der Vorschau: nur die Antwort auf die letzte Eingabe zählt
  let timer = null;

  const url = entity => dialog.dataset.root + '/entities/' + encodeURIComponent(entity) + '/counter-jump';

  const query = options => '?ts=' + options.ts + (options.until ? '&until=' + options.until : '');

  // Antwort als {ok, data, code}; ohne Verbindung ist code „offline“, bei belegtem Speicher „busy“.
  async function request(address, body) {
    try {
      const response = await fetch(address, body && {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
      });
      const data = await response.json().catch(() => ({}));
      return {ok: response.ok, data, code: response.status === 503 ? 'busy' : data.error || 'failed'};
    } catch (_) {
      return {ok: false, data: {}, code: 'offline'};
    }
  }

  function message(code) {
    switch (code) {
      case 'already_balanced': return t('Dieser Sprung ist schon ausgeglichen. Mit „Rückgängig“ in der Zeile nimmst du das zurück.');
      case 'not_risen': return t('Der Zähler ist an diesem Wert nicht gestiegen. Wähle den ersten Wert nach dem Sprung.');
      case 'no_previous': return t('Vor diesem Wert gibt es keinen weiteren. Wähle den ersten Wert nach dem Sprung.');
      case 'not_a_counter': return t('Ausgleichen lassen sich nur Sprünge von Zählern.');
      case 'changed': case 'not_found': return t('Die Werte haben sich inzwischen geändert. Bitte die Seite neu laden.');
      case 'busy': return t('Der Speicher ist gerade belegt (Sicherung oder Import). Bitte gleich noch einmal versuchen.');
      default: return t('Die Aktion ist fehlgeschlagen. Bitte die Seite neu laden und den Stand prüfen.');
    }
  }

  function focusBack(trigger) {
    if (trigger && trigger.isConnected && !trigger.disabled) trigger.focus();
  }

  function tell(code, trigger) {
    const nothing = ['already_balanced', 'not_risen', 'no_previous', 'not_a_counter'].includes(code);
    document.getElementById('jump-info-title').textContent = nothing
      ? t('Hier gibt es nichts auszugleichen') : t('Das hat nicht geklappt');
    document.getElementById('jump-info-text').textContent = message(code);
    infoTrigger = trigger;
    info.showModal();
  }

  // Nach dem Schließen, ob über Knopf, Escape oder nach dem Speichern. Das Ereignis „close“ kommt erst mit dem nächsten
  // Bild und fehlt in einem verdeckten Fenster ganz; deshalb rufen die Knöpfe das selbst auf.
  function closed(box) {
    if (box.open) return;
    if (box === info) {
      focusBack(infoTrigger);
      infoTrigger = null;
      return;
    }
    clearTimeout(timer);
    asked += 1;
    const last = current;
    current = null;
    if (!last) return;
    if (last.saved) last.done(last.saved); else focusBack(last.trigger);
  }

  function close(box) {
    box.close();
    closed(box);
  }

  // Eingabe als Zahl; ein leeres Feld heißt 0. Sonst steht der Grund in reason.
  function read() {
    const text = input.value.trim();
    const value = text === '' ? 0 : NumberFormat.parseStrict(text);
    if (Number.isNaN(value) || value < 0) {
      return {reason: t('Bitte eine Zahl ab 0 eingeben, zum Beispiel {example}.', {example: NumberFormat.fmt(2.5, 1)})};
    }
    if (value >= current.shown.jump) {
      return {reason: t('Der Wert muss kleiner sein als der Sprung ({value}).', {value: current.shown.labels.jump})};
    }
    return {value};
  }

  function drawPreview(shown) {
    form.querySelector('.jump-preview tbody').replaceChildren(...['day', 'month', 'year'].map(name => {
      const row = document.createElement('tr');
      const head = document.createElement('th');
      head.scope = 'row';
      head.textContent = current.shown.times.periods[name];
      const cells = [shown ? shown.periods[name].before_label : current.shown.periods[name].before_label,
        shown ? shown.periods[name].after_label : '–'].map(text => {
        const cell = document.createElement('td');
        cell.textContent = text;
        return cell;
      });
      row.append(head, ...cells);
      return row;
    }));
  }

  function fail(code) {
    part('failed').textContent = code ? message(code) : '';
    part('failed').hidden = !code;
  }

  function check() {
    const entered = read();
    invalid.textContent = entered.reason || '';
    invalid.hidden = !entered.reason;
    input.setAttribute('aria-invalid', String(Boolean(entered.reason)));
    submit.disabled = saving || Boolean(entered.reason);
    return entered;
  }

  // Der Server rechnet: Er kennt Zählerregel, markierte Werte und die Nachkommastellen der Entität.
  function changed() {
    clearTimeout(timer);
    const number = ++asked;
    fail('');
    const entered = check();
    if (entered.reason) { drawPreview(null); return; }
    timer = setTimeout(async () => {
      const answer = await request(url(current.entity) + query(current) + '&consumed=' + entered.value);
      if (number !== asked || !dialog.open) return;
      if (answer.ok) drawPreview(answer.data); else { drawPreview(null); fail(answer.code); }
    }, 200);
  }

  async function open(options) {
    if (opening || dialog.open || info.open) return;
    opening = true;
    const answer = await request(url(options.entity) + query(options));
    opening = false;
    if (!answer.ok) { tell(answer.code, options.trigger); return; }
    const shown = answer.data;
    current = {...options, ts: Number(options.ts), shown, saved: null};
    asked += 1;
    saving = false;
    part('about').textContent = [options.name, shown.times.day].filter(Boolean).join(' · ');
    part('previous-when').textContent = t('Letzter Wert davor, {when}', {when: shown.times.previous});
    const several = shown.steps > 1;
    part('row-when').textContent = several
      ? t('Letzter Wert des Sprungs, {when}', {when: shown.times.row}) : t('Erster Wert danach, {when}', {when: shown.times.row});
    part('previous').textContent = shown.labels.previous_value;
    part('row').textContent = shown.labels.value;
    part('size').textContent = shown.labels.jump;
    part('unit').textContent = shown.unit;
    document.getElementById('jump-hint').textContent = (several
      ? t('Der Sprung verteilt sich auf mehrere Messwerte und wird als Ganzes ausgeglichen.') + ' ' : '') + (shown.times.pause
      ? t('Zwischen {from} und {to} gibt es keine Werte.', {from: shown.times.previous, to: shown.times.row}) + ' ' : '')
      + t('Ist der Verbrauch nicht bekannt, bleibt es bei 0.');
    input.value = '0';
    fail('');
    check();
    drawPreview(shown);
    dialog.showModal();
    input.focus();
    input.select();
  }

  async function undo(entity, ts) {
    const answer = await request(url(entity) + '/undo', {ts});
    if (!answer.ok) tell(answer.code, null);
    return answer.ok;
  }

  input.addEventListener('input', changed);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (saving) return;
    const entered = check();
    if (entered.reason) { input.focus(); return; }
    clearTimeout(timer);
    asked += 1;
    saving = true;
    submit.disabled = true;
    fail('');
    const active = current;
    const answer = await request(url(active.entity), {
      ts: active.ts, consumed: entered.value, jump: active.shown.jump, ...(active.until ? {until: Number(active.until)} : {}),
    });
    saving = false;
    submit.disabled = false;
    const open = current === active;  // ein zweites Escape schließt den Dialog trotz „cancel“
    if (!answer.ok) { if (open) fail(answer.code); else tell(answer.code, active.trigger); return; }
    active.saved = answer.data;
    if (open) close(dialog); else active.done(active.saved);
  });
  // Während des Speicherns bleibt der Dialog offen, sonst ginge das Ergebnis unbemerkt durch.
  dialog.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
  [dialog, info].forEach(box => {
    box.addEventListener('close', () => closed(box));
    box.querySelector('[data-jump-close]').addEventListener('click', () => { if (!saving) close(box); });
  });

  return {open, undo};
})();
