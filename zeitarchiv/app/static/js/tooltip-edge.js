// Sprechblasen ([data-tooltip] und .entity-tooltip) beginnen am linken Rand ihres Hosts. Steht der weit rechts, ragte die
// Blase aus dem Fenster: nicht lesbar, und die Seite bekam eine Querleiste. Beim Zeigen (Maus oder Tastaturfokus) wird
// sie deshalb so weit nach links geschoben, wie nötig (--tip-shift, siehe app.css).
(function () {
  const GAP = 8;

  function fit(carrier, host, style) {
    if (style.display === 'none' || style.position !== 'absolute') return;
    const width = parseFloat(style.width) + (style.boxSizing === 'border-box' ? 0 : parseFloat(style.paddingLeft) + parseFloat(style.paddingRight));
    const offset = parseFloat(style.left);
    const left = host.getBoundingClientRect().left + host.clientLeft + offset;
    const overflow = left + width - (document.documentElement.clientWidth - GAP);
    if (overflow > 0) carrier.style.setProperty('--tip-shift', (offset - Math.min(overflow, Math.max(0, left - GAP))) + 'px');
  }

  function place(evt) {
    const start = evt.target;
    if (!start || !start.closest) return;
    const host = start.closest('[data-tooltip]');
    if (host) {
      host.style.removeProperty('--tip-shift');
      fit(host, host, getComputedStyle(host, '::after'));
    }
    const entityHost = start.closest('.entity-tooltip-host');
    const tip = entityHost && entityHost.querySelector(':scope > .entity-tooltip');
    if (tip) {
      tip.style.removeProperty('--tip-shift');
      fit(tip, entityHost, getComputedStyle(tip));
    }
  }

  document.addEventListener('mouseover', place);
  document.addEventListener('focusin', place);
})();
