// Format der Oberfläche (de-DE / en-GB / en-US): der Server löst es pro Anfrage auf (Einstellung
// "Zahlen- und Datumsformat", sonst Browser) und trägt es als <html data-format> ein — dadurch
// formatieren Server und Skripte immer gleich. Siehe app/formats.py.
window.ZA_FORMAT = document.documentElement.dataset.format || 'de-DE';
// Locale für Zahlen über Intl (toLocaleString): meist dieselbe wie ZA_FORMAT; für fr-FR/es-ES/pt-PT de-DE,
// weil Intl dort andere Tausendertrenner nähme als der Server (siehe intl_number in app/formats.py).
// Datumsangaben bleiben bei ZA_FORMAT.
window.ZA_NUMBER_FORMAT = document.documentElement.dataset.numberFormat || window.ZA_FORMAT;
// Währung der Oberfläche (EUR / GBP / USD / CHF): der Server löst sie pro Anfrage auf (Einstellung
// "Währung", sonst Home Assistant) und trägt Symbol und Stellung als <html data-currency> (JSON) ein.
// Siehe app/currency.py.
window.ZA_CURRENCY = (() => {
  try { return JSON.parse(document.documentElement.dataset.currency); } catch (_) {
    return {code: 'EUR', symbol: '€', spaced: false, position: 'after', short: 'Ct'};
  }
})();
// Übersetzung für Skripte: der deutsche Text ist der Schlüssel, wie bei _() in den
// Templates (siehe app/i18n/__init__.py). Der Katalog (window.ZA_CATALOG) wird nur für
// Nicht-Deutsch inline in die Seite geschrieben; ohne Eintrag bleibt der Text deutsch.
// {name}-Platzhalter werden aus values gefüllt (zweites Argument, z. B. {n: 3}).
// Ein Katalogeintrag ist Text oder, bei Mehrzahl, {source_other, one, other} — ohne Zahl gilt "one".
window.t = (text, values) => {
  const catalog = window.ZA_CATALOG || {};
  let result = Object.prototype.hasOwnProperty.call(catalog, text) ? catalog[text] : text;
  if (result && typeof result === 'object') result = result.one;
  if (values) result = result.replace(/\{(\w+)\}/g, (match, key) => (key in values ? values[key] : match));
  return result;
};
// Pluralregeln wie app/locales.py (PLURAL_RULES); window.ZA_PLURAL nennt die der Seite.
window.ZA_PLURAL_RULES = {
  one_if_exactly_one: n => (n === 1 ? 'one' : 'other'),
  one_below_two: n => (n >= 0 && n < 2 ? 'one' : 'other'),
  polish: n => (n !== Math.trunc(n) ? 'other' : n === 1 ? 'one'
    : (n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14) ? 'few' : 'many')),
};
// Mehrzahl: t.n(einzahl, mehrzahl, n), etwa für „{count} Entität“/„{count} Entitäten“ — Schlüssel ist die deutsche Einzahl.
// {count} ist n, wenn values keinen eigenen Wert (etwa eine formatierte Zahl) mitbringt.
window.t.n = (one, other, n, values) => {
  const catalog = window.ZA_CATALOG || {};
  const entry = Object.prototype.hasOwnProperty.call(catalog, one) ? catalog[one] : null;
  const rule = window.ZA_PLURAL_RULES[window.ZA_PLURAL] || window.ZA_PLURAL_RULES.one_if_exactly_one;
  const form = rule(Math.abs(Number(n)));
  let result;
  // Der Katalog der Seite enthält auch englische Einträge (Fallback); ihnen fehlen few/many, dort gilt other.
  if (entry && typeof entry === 'object') result = entry[form] ?? entry.other;
  else result = Number(n) === 1 ? one : other;
  const filled = Object.assign({count: n}, values || {});
  return result.replace(/\{(\w+)\}/g, (match, key) => (key in filled ? filled[key] : match));
};
