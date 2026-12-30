// Linker Rand eines Charts aus der tatsächlich gemessenen Breite der Y-Achsen-Beschriftungen.
//
// containLabel von ECharts misst die breiteste Beschriftung etwas zu knapp: bei langen Werten mit
// Einheit („36,8 ct/kWh“) fehlte links eine Ziffer, ein fester Zusatzrand (left: 24) war nur eine
// Notlösung für genau die Länge, an der es zuletzt auffiel. Hier wird stattdessen nach jedem setOption()
// die Breite der wirklich angezeigten Beschriftungen mit der tatsächlichen Schrift gemessen und der Rand
// daraus gesetzt. Nach dem Laden der Schriften wird nochmals gemessen, denn davor stimmt die Breite
// nicht zwingend.
//
// Greift nur bei einem Diagramm mit genau einem Raster und genau einer linken Werte-Achse (höchstens eine
// rechte, deren Rand dann ebenfalls gemessen wird); alles andere (mehrere Raster wie die Zustands-Panels,
// zwei Achsen auf einer Seite) bleibt bei containLabel.
window.AxisFit = (() => {
  const ctx = document.createElement('canvas').getContext('2d');
  // Abstand Beschriftung–Achse (8, ECharts-Standard) plus etwas Luft.
  const EXTRA = 12;
  // Breiter als dieser Anteil der Diagrammbreite ergibt keinen sinnvollen Rand mehr.
  const MAX_SHARE = 0.4;

  // Breiteste gezeichnete Beschriftung einer Achse, ohne den Abstand zur Achse. Auch für Charts mit mehreren Bereichen
  // (chart_editor.js), deren Ränder chart-areas.js rechnet.
  function labelWidth(axisModel) {
    ctx.font = axisModel.getModel('axisLabel').getFont();
    return Math.max(0, ...axisModel.axis.getViewLabels().map(label => ctx.measureText(label.formattedLabel).width));
  }

  function neededMargins(chart) {
    const widths = {left: 0, right: 0};
    const counts = {left: 0, right: 0};
    for (const axisModel of chart.getModel().queryComponents({mainType: 'yAxis'})) {
      const axis = axisModel.axis;
      // Überzählige Achsen am Handy (ChartTileRender.axisFrame()) sind ausgeblendet und brauchen keinen Rand.
      if (!axis || !(axis.position in widths) || axisModel.option?.surplus) continue;
      counts[axis.position] += 1;
      const labelModel = axisModel.getModel('axisLabel');
      if (axisModel.get('show') === false || labelModel.get('show') === false) continue;
      widths[axis.position] = Math.max(widths[axis.position], labelWidth(axisModel));
    }
    // Mehrere Achsen auf einer Seite (versetzt) bleiben bei containLabel.
    if (counts.left !== 1 || counts.right > 1) return null;
    // Rechts nur mit Beschriftung vergrößern: ohne rechte Achse bleibt der bisherige Rand.
    return {left: Math.ceil(widths.left) + EXTRA, right: counts.right === 1 ? Math.ceil(widths.right) + EXTRA : null};
  }

  function fit(chart) {
    if (!chart || chart.isDisposed()) return;
    // Mehrere Zeichenflächen gleich hier: getOption() kopiert alle Daten, das kostet beim Zoomen je Bild zu viel.
    if (chart.getModel().queryComponents({mainType: 'grid'}).length > 1) return;
    const grid = chart.getOption().grid;
    if (!grid || grid.length !== 1) return;
    const margins = neededMargins(chart);
    if (margins == null) return;
    // Ohne linke Beschriftung (Zeitstrahl: leere Kategorien) bleibt der Rand der Seite: er trägt die erste Zeitbeschriftung.
    if (margins.left === EXTRA) return;
    const need = margins.left;
    // Breite des Behälters statt der des Diagramms: beim ersten Zeichnen kennt ECharts oft nur
    // seine 100-px-Vorgabe, und Breite 0 heißt, dass der Behälter noch verborgen ist.
    const width = chart.getDom().clientWidth;
    if (width > 0 && (need > width * MAX_SHARE || (margins.right ?? 0) > width * MAX_SHARE)) return;
    const rightSame = margins.right == null || Math.abs(grid[0].right - margins.right) < 1;
    if (grid[0].containLabel === false && Math.abs(grid[0].left - need) < 1 && rightSame) return;
    // containLabel:false schaltet auch den Platz für rechte Beschriftungen ab — dann wird er hier gesetzt,
    // sonst werden die Werte einer zweiten (rechten) Achse abgeschnitten.
    chart.setOption({grid: margins.right == null ? {left: need, containLabel: false} : {left: need, right: margins.right, containLabel: false}});
  }

  // Misst direkt nach jedem setOption() statt auf das 'finished'-Ereignis zu warten: das kommt erst
  // nach dem Zeichnen (ein Bild mit zu knappem Rand wäre kurz sichtbar) und bleibt aus, solange der
  // Browser nicht zeichnet (versteckter Tab).
  function attach(chart) {
    const original = chart.setOption.bind(chart);
    let fitting = false;
    chart.setOption = (...args) => {
      const result = original(...args);
      if (!fitting) {
        fitting = true;
        try { fit(chart); } finally { fitting = false; }
      }
      return result;
    };
    // Beim ersten Zeichnen hat der Behälter oft noch nicht seine endgültige Breite (ECharts rechnet dann mit
    // 100 px und der Rand erschiene unverhältnismäßig); die Größenänderung danach misst deshalb neu.
    const originalResize = chart.resize.bind(chart);
    chart.resize = (...args) => {
      const result = originalResize(...args);
      fit(chart);
      return result;
    };
    // Die Legende schaltet Serien über dispatchAction() um, also an setOption() vorbei. Die Skala richtet sich danach
    // nach den übrigen Serien und kann breitere Beschriftungen brauchen („23,5 °C“ statt „24 °C“).
    ['legendselected', 'legendunselected', 'legendselectchanged'].forEach(type => chart.on(type, () => fit(chart)));
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => fit(chart));
  }

  return {attach, fit, labelWidth};
})();
