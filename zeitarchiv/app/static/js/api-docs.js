// Swagger-Seite der Export-API (templates/api_docs.html, ROADMAP 1.65 B3).
//
// Die Beschreibung wird selbst geladen statt über SwaggerUIBundle({url}): So lassen sich 404 (Lesezugriff aus) und
// 503 (Demo-Modus) als Hinweis zeigen, und die Server-Adresse wird auf das Ingress-Präfix gesetzt. Ohne sie gingen
// die Abfragen von „Try it out“ an die Wurzel von Home Assistant statt an die App.
(function () {
  var root = document.getElementById('swagger-ui');
  var status = document.getElementById('api-docs-status');
  if (!root || !status) return;

  // Swagger UI hat einen eigenen Dunkelmodus (html.dark-mode). Er folgt hier dem Farbmodus der App: fest hell oder
  // dunkel aus data-color-mode, bei „auto“ dem System. Ohne ihn stünde dunkler Swagger-Text auf dunklem App-Grund.
  var html = document.documentElement;
  var system = window.matchMedia('(prefers-color-scheme: dark)');
  function followColorMode() {
    var mode = html.dataset.colorMode;
    html.classList.toggle('dark-mode', mode === 'dark' || (mode !== 'light' && system.matches));
  }
  followColorMode();
  system.addEventListener('change', followColorMode);

  function show(key) {
    status.textContent = status.dataset[key];
    status.hidden = false;
  }

  fetch(root.dataset.spec, { credentials: 'same-origin' })
    .then(function (response) {
      if (response.status === 404) { show('off'); return null; }
      if (response.status === 503) { show('demo'); return null; }
      if (!response.ok) { show('failed'); return null; }
      return response.json();
    })
    .then(function (spec) {
      if (!spec) return;
      spec.servers = [{ url: location.origin + root.dataset.root }];
      window.SwaggerUIBundle({
        spec: spec,
        domNode: root,
        deepLinking: false,
        validatorUrl: null,          // sonst lädt Swagger ein Prüfbild von validator.swagger.io
        persistAuthorization: false, // den Lese-Token nicht im Browser speichern
        supportedSubmitMethods: ['get'],
        defaultModelsExpandDepth: -1,
      });
    })
    .catch(function () { show('failed'); });
})();
