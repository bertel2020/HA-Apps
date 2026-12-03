// Zustand rund um das Neuladen einer per htmx geladenen Tabelle (Entitätenliste, CSV-Export): Lade- und Fehlerhinweis
// sowie der Tastaturfokus. Ohne Hinweis blieb beim ersten
// Laden und nach einem gescheiterten Abruf nur eine leere Fläche. Die Texte kommen übersetzt aus der Seite
// (<template id="table-load-error" data-target="…">), der Ladehinweis steht als .table-loading direkt vor dem Ziel.
(function () {
  const template = document.getElementById('table-load-error');
  const target = template && document.getElementById(template.dataset.target);
  if (!target) return;
  const loading = target.parentNode.querySelector(':scope > .table-loading');

  function clearError() {
    target.parentNode.querySelectorAll(':scope > .table-load-error').forEach(function (box) { box.remove(); });
  }

  ['htmx:responseError', 'htmx:sendError', 'htmx:timeout'].forEach(function (name) {
    document.body.addEventListener(name, function (evt) {
      if (evt.detail.target !== target) return;
      clearError();
      if (loading) loading.hidden = true;
      const box = template.content.firstElementChild.cloneNode(true);
      box.querySelector('button').addEventListener('click', function () {
        clearError();
        if (loading && !target.childElementCount) loading.hidden = false;
        // #controls hört auf "change" und lädt die Tabelle mit dem aktuellen Stand der Felder neu.
        htmx.trigger(document.getElementById('controls'), 'change');
      });
      target.parentNode.insertBefore(box, target);
    });
  });

  document.body.addEventListener('htmx:afterSwap', function (evt) {
    if (evt.detail.target !== target) return;
    clearError();
    if (loading) loading.hidden = true;
  });

  // Der Tausch ersetzt die ganze Tabelle samt Blätterleiste. Hatte darin etwas den Fokus (Sortierkopf, Blätterknopf,
  // Zeile), fiele er an den Seitenanfang; er wandert deshalb auf das entsprechende neue Element.
  const FOCUSABLE = 'a[href], button, input, select, [tabindex]';
  let remembered = null;

  function list(root) {
    return root ? Array.from(root.querySelectorAll(FOCUSABLE)) : [];
  }

  function rowKey(row) {
    const box = row.querySelector('input[type="checkbox"][value]');
    return box ? box.value : null;
  }

  function describe(el) {
    const sort = el.matches('th a[href]') && new URL(el.href).searchParams.get('sort');
    if (sort) return {sort: sort};
    const pager = el.closest('.pager');
    if (pager) return {pager: list(pager).indexOf(el)};
    const row = el.closest('tr');
    if (row && rowKey(row)) return {row: rowKey(row), index: list(row).indexOf(el)};
    return {index: list(target).indexOf(el)};
  }

  function find(d) {
    if (d.sort) {
      return Array.from(target.querySelectorAll('th a[href]')).find(function (a) { return new URL(a.href).searchParams.get('sort') === d.sort; });
    }
    if (d.pager !== undefined) {
      const items = list(target.querySelector('.pager'));
      // Auf der ersten oder letzten Seite ist der benutzte Knopf gesperrt: dann der nächste bedienbare daneben.
      const buttons = items.filter(function (el) { return el.tagName === 'BUTTON' && !el.disabled; });
      const own = items[d.pager];
      if (own && !own.disabled) return own;
      buttons.sort(function (a, b) { return Math.abs(items.indexOf(a) - d.pager) - Math.abs(items.indexOf(b) - d.pager); });
      return buttons[0] || items.find(function (el) { return !el.disabled; });
    }
    if (d.row) {
      const row = Array.from(target.querySelectorAll('tr')).find(function (tr) { return rowKey(tr) === d.row; });
      return row && list(row)[d.index];
    }
    return list(target)[d.index];
  }

  document.body.addEventListener('htmx:beforeSwap', function (evt) {
    if (evt.detail.target !== target) return;
    const el = document.activeElement;
    remembered = target.contains(el) && el !== target ? describe(el) : null;
  });

  document.body.addEventListener('htmx:afterSettle', function (evt) {
    if (evt.detail.target !== target || !remembered) return;
    const d = remembered;
    remembered = null;
    if (document.activeElement !== document.body) return;
    const el = find(d);
    if (el) el.focus({preventScroll: true});
  });
})();
