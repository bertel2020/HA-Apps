// Lade- und Fehlerhinweis für eine per htmx geladene Tabelle (Entitätenliste, CSV-Export). Ohne ihn blieb beim ersten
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
})();
