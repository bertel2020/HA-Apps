// Zoom der Diagramme (ECharts dataZoom): Konfiguration, Ausschnitt, Chip-Text und
// Bereich-Aufziehen. Gemeinsam für die Entitäts-Detailseite und die Chart-Seite
// (und damit das Kachel-Popup). Die Seiten bringen den Zustand mit (zoomRange,
// Verfügbarkeit, filterMode, Zeitstrahl), hier steht, was an jedem Chart gleich ist.
window.ChartZoom = (() => {
  // Ab wie vielen Punkten ein Zoom überhaupt etwas aufdecken kann: der Chart
  // ist am Desktop rund 900 px breit, bei 200 Punkten hat jeder davon noch
  // gut 4 px für sich — darunter verdeckt kein Punkt einen anderen, es gibt
  // nichts zu vergrößern.
  //
  // Bewusst eine Schwelle über die tatsächlich geladenen Punkte statt einer
  // Liste erlaubter Zeiträume: dieselbe Zeitraum-Stufe braucht je nach
  // Melderhythmus der Entität unterschiedliche Antworten. Ein Sensor mit zwei
  // Werten am Tag hat im Monat 60 Punkte und nichts zu zoomen, einer im
  // 10-Sekunden-Takt am Tag 8.640 und dringend etwas davon.
  const ZOOM_MIN_POINTS = 200;

  // Gemeinsam für Chart und Zeitstrahl. Die Voreinstellungen von ECharts sind
  // hier durchweg die falschen, deshalb steht jede Zeile bewusst so:
  //
  // - zoomOnMouseWheel:'ctrl' statt true — sonst kapert der Chart das
  //   Scrollrad, und wer nur an ihm vorbeiscrollen will, zoomt versehentlich.
  //   Strg+Rad ist außerdem das, was Browser selbst mit Zoom belegen. Ein
  //   Trackpad-Pinch erzeugt genau diese Kombination nativ, die Geste
  //   funktioniert dadurch ohne eine einzige Zeile Touch-Code.
  // - moveOnMouseWheel:false — dasselbe Argument: das Rad allein gehört der
  //   Seite, nicht dem Chart.
  // - moveOnMouseMove:'ctrl' statt true, und das ist eine Mobil-Entscheidung:
  //   zrender setzt eine Ein-Finger-Berührung in Mausereignisse um, ein
  //   schlichtes true würde also auf dem Telefon jeden senkrechten Wisch über
  //   dem Chart als Schwenk verstehen — und weil preventDefaultMouseMove per
  //   Voreinstellung true ist, bliebe die Seite dabei stehen statt zu
  //   scrollen. Mit 'ctrl' greift der Schwenk nur bei gedrückter Taste, die es
  //   auf einem Touchscreen nicht gibt: dort bleibt der Wisch der Seite, und
  //   gezoomt wird mit zwei Fingern (den Pinch erkennt ECharts selbst; ein
  //   zrender-Pinch-Ereignis zoomt den Chart, die Schalter oben betreffen ihn
  //   nicht). Nebenbei ergibt sich
  //   dadurch am Rechner eine einzige Regel statt zweier: Strg gedrückt
  //   halten heißt "ich meine den Chart, nicht die Seite".
  // - filterMode entscheidet, ob der Zoom die y-Achse mitskaliert. 'filter'
  //   wirft Punkte außerhalb des Ausschnitts weg und lässt die Achse damit
  //   nachziehen; 'none' behält alles. Die Seite hat mit "y-Achse
  //   fest/dynamisch" schon einen Schalter dafür — ein Zoom, der die Achse
  //   eigenmächtig nachskaliert, würde gegen diese Option arbeiten statt sie
  //   zu bedienen. Deshalb wird sie hier durchgereicht, nicht neu entschieden.
  //
  // areaAxes: Zeitachsen aller Bereiche eines Charts mit mehreren Bereichen (chart-areas.js), sie zoomen gemeinsam. Dort
  // gibt ECharts außerdem den Ein-Finger-Wisch frei, zusammen mit `touch-action: pan-y` an der Zeichenfläche.
  function zoomConfig(filterMode, areaAxes) {
    return {
      type: 'inside',
      zoomOnMouseWheel: 'ctrl',
      moveOnMouseWheel: false,
      moveOnMouseMove: 'ctrl',
      filterMode,
      ...(areaAxes && areaAxes.length ? {xAxisIndex: areaAxes, preventDefaultMouseMove: false} : {}),
    };
  }

  // Aufziehen eines Bereichs mit gedrückter Umschalttaste.
  //
  // Über die `brush`-Komponente, NICHT über `toolbox.feature.dataZoom`. Der
  // naheliegende Weg wäre eine toolbox mit `show: false` gewesen, damit die
  // fremden ECharts-Icons draußen bleiben — der ist aber am laufenden Chart
  // gemessen wirkungslos: ohne sichtbare toolbox legt ECharts deren View nicht
  // an, und `takeGlobalCursor` mit `dataZoomSelect` läuft dann ins Leere (die
  // brush-Komponente bleibt leer, `getModel().getComponent('brush')` null).
  // Über `brush` direkt ist der Modus dagegen nachweislich scharf
  // (`brushOption.brushType === 'lineX'`), und die Auswahl gehört uns: aus dem
  // brushEnd-Ereignis wird selbst ein dataZoom, statt sich auf die Umsetzung
  // der toolbox zu verlassen.
  //
  // brushType 'lineX' beschränkt das Rechteck auf die Zeitachse: senkrecht
  // hineinzuzoomen ergäbe hier keinen Sinn — die y-Achse folgt der Einstellung
  // "fest/dynamisch" und nicht einem gezogenen Rahmen.
  //
  // Die Knopfleiste muss an ZWEI Stellen abbestellt werden, und die zweite ist
  // am laufenden Chart aufgefallen: `toolbox: []` hier sagt nur, welche
  // brush-Knöpfe die Werkzeugleiste zeigen soll — die Werkzeugleiste selbst legt
  // ECharts trotzdem an, und sie erschien mit vier fremden Icons genau dort, wo
  // der Ausschnitts-Chip sitzt. Erst `toolbox: {show: false}` in der Option
  // (siehe unten, neben brush) hält sie draußen.
  function selectBrush() {
    return {
      xAxisIndex: 0,
      toolbox: [],
      throttleType: 'debounce',
      throttleDelay: 80,
      brushStyle: {
        color: getComputedStyle(document.body).getPropertyValue('--accent-line-soft'),
        borderColor: getComputedStyle(document.body).getPropertyValue('--accent-line'),
        borderWidth: 1,
      },
    };
  }

  // Der sichtbare Ausschnitt in echten Zeitstempeln (ms). ECharts drückt den
  // Zoom je nach Auslöser mal als Prozentbereich (start/end), mal als
  // Wertebereich (startValue/endValue) aus — deshalb beide Wege, statt sich
  // auf einen zu verlassen. null bedeutet "voller Zeitraum", also kein Zoom.
  function visibleWindow(zoom, fromMs, toMs) {
    if (zoom == null || fromMs == null || toMs == null) return null;
    let start = zoom.startValue;
    let end = zoom.endValue;
    if (start == null || end == null) {
      const span = toMs - fromMs;
      start = fromMs + span * (zoom.start ?? 0) / 100;
      end = fromMs + span * (zoom.end ?? 100) / 100;
    }
    // Ein Promille Toleranz: eine Radbewegung bis an den Anschlag landet
    // nicht immer exakt auf 0/100, und ein Chip, der bei voller Ansicht noch
    // "aktiv" aussieht, wäre schlicht falsch.
    const tolerance = (toMs - fromMs) / 1000;
    if (start <= fromMs + tolerance && end >= toMs - tolerance) return null;
    return {start, end};
  }

  // Beschriftung des Ausschnitts-Chips. Ohne Zoom ein fester Text statt eines
  // leeren Knopfes: der Chip bleibt wie die Zeitraum-Knöpfe daneben immer im
  // Layout stehen und wird nur deaktiviert (siehe Kommentar zu .toolbars in
  // entity_detail.css) — dann braucht er auch ohne Ausschnitt eine Beschriftung.
  function rangeLabel(range) {
    if (!range) return t('Ausschnitt');
    const LOCALE = window.ZA_FORMAT;
    const from = new Date(range.start);
    const to = new Date(range.end);
    const span = range.end - range.start;
    // Dieselbe Staffelung wie fmt() im Chart: ein Ausschnitt von zwei
    // Stunden wird über die Uhrzeit benannt, einer von zwei Monaten über
    // das Datum. Die Grenzen liegen bewusst über 24 Stunden bzw. einem
    // Jahr, damit ein knapp darunter liegender Ausschnitt nicht zwischen
    // zwei Formaten hin und her springt.
    if (span < 36 * 3600 * 1000) {
      const opts = {hour: '2-digit', minute: '2-digit'};
      return `${from.toLocaleTimeString(LOCALE, window.ServerTime.withZone(opts))} – ${to.toLocaleTimeString(LOCALE, window.ServerTime.withZone(opts))}`;
    }
    if (span < 400 * 86400 * 1000) {
      const opts = {day: '2-digit', month: '2-digit'};
      return `${from.toLocaleDateString(LOCALE, window.ServerTime.withZone(opts))} – ${to.toLocaleDateString(LOCALE, window.ServerTime.withZone(opts))}`;
    }
    const opts = {year: 'numeric'};
    return `${from.toLocaleDateString(LOCALE, window.ServerTime.withZone(opts))} – ${to.toLocaleDateString(LOCALE, window.ServerTime.withZone(opts))}`;
  }

  // Zurück auf den vollen Zeitraum.
  function reset(instance) {
    instance.dispatchAction({type: 'dataZoom', start: 0, end: 100});
  }

  // Gesten, die über den bloßen dataZoom hinausgehen: Umschalt + Ziehen zieht
  // einen Bereich auf. isAvailable() sagt, ob die Seite den Zoom gerade anbietet.
  function attachGestures(instance, isAvailable) {
    // Umschalt gedrückt = Bereich aufziehen. Die Taste statt eines
    // Modus-Knopfes, weil das schlichte Ziehen ohnehin unbelegt ist
    // (Schwenken liegt auf Strg+Ziehen, Zoomen auf Strg+Rad) und weil
    // es auf einem Touchscreen keine Umschalttaste gibt — dort bleibt
    // der Wisch der Seite, ohne dass es dafür eine Sonderregel
    // bräuchte. Dieselbe Regel wie beim Rest: Taste halten heißt "ich
    // meine den Chart".
    let scharf = false;
    const setzeAuswahl = (an) => {
      if (an === scharf) return;
      scharf = an;
      instance.dispatchAction({
        type: 'takeGlobalCursor',
        key: 'brush',
        // brushType:false ist das dokumentierte Ausschalten — ein
        // fehlendes brushOption ließe den Modus stehen.
        brushOption: an ? {brushType: 'lineX', brushMode: 'single'} : {brushType: false},
      });
    };
    instance.on('brushEnd', (params) => {
      const spanne = ((params.areas || [])[0] || {}).coordRange;
      // Die Auswahl sofort wieder aufheben: sonst bleibt das gezogene
      // Rechteck als graue Fläche über dem Chart liegen, obwohl es
      // seine Aufgabe erfüllt hat.
      instance.dispatchAction({type: 'brush', areas: []});
      // Ein Klick ohne Ziehen liefert eine Spanne von null Breite —
      // daraus einen Zoom zu machen hieße, auf nichts zu zoomen.
      if (!spanne || !(spanne[1] > spanne[0])) return;
      instance.dispatchAction({
        type: 'dataZoom', startValue: spanne[0], endValue: spanne[1],
      });
    });
    // Ein gerade laufendes Ziehen darf nicht mitten im Rechteck
    // abgeschaltet werden — wer die Taste vor der Maustaste loslässt,
    // hinterließe sonst einen halb gezogenen Rahmen. Der Zustand wird
    // deshalb gemerkt und erst beim Loslassen der Maus nachgezogen.
    let zieht = false;
    let taste = false;
    const nachziehen = () => { if (!zieht) setzeAuswahl(taste); };
    instance.getZr().on('mousedown', () => { zieht = true; });
    instance.getZr().on('mouseup', () => { zieht = false; nachziehen(); });
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Shift' || !isAvailable()) return;
      taste = true;
      nachziehen();
    });
    document.addEventListener('keyup', (e) => {
      if (e.key !== 'Shift') return;
      taste = false;
      nachziehen();
    });
    // Fensterwechsel bei gedrückter Taste: das keyup kommt dann nie an,
    // und der Chart bliebe dauerhaft im Auswahlmodus.
    window.addEventListener('blur', () => { taste = false; zieht = false; nachziehen(); });
  }

  // Gesten eines Charts mit mehreren Bereichen: Umschalt + Ziehen zeichnet ein eigenes Rechteck über alle Bereiche (die
  // brush-Komponente zeichnet es nur in dem, in dem man begonnen hat), und das Rad ohne Strg bleibt bei der Seite.
  // active() sagt, ob das Chart gerade Bereiche und einen Zoom hat; select({start, end}) bekommt den Ausschnitt in ms.
  function attachAreaGestures(instance, {active, select}) {
    const MIN_DRAG = 4;  // Pixel, darunter ist es ein Klick
    const el = instance.getDom();
    let drag = null;  // {id, from, to, plot} in Pixeln der Zeichenfläche
    let box = null;
    const plotRect = () => {
      const rects = instance.getModel().queryComponents({mainType: 'grid'}).map(grid => grid.coordinateSystem.getRect());
      const last = rects[rects.length - 1];
      return {left: rects[0].x, right: rects[0].x + rects[0].width, top: rects[0].y, bottom: last.y + last.height};
    };
    const showBox = () => {
      if (!box) {
        box = document.createElement('div');
        box.className = 'chart-zoom-box';
        el.parentNode.appendChild(box);
      }
      Object.assign(box.style, {
        display: 'block', left: `${el.offsetLeft + Math.min(drag.from, drag.to)}px`, width: `${Math.abs(drag.to - drag.from)}px`,
        top: `${el.offsetTop + drag.plot.top}px`, height: `${drag.plot.bottom - drag.plot.top}px`,
      });
    };

    // ECharts ruft für jedes Rad über dem Chart preventDefault() auf und prüft erst danach, ob Strg gedrückt ist. Deshalb
    // bekommt es (Capture-Phase) nur die Ereignisse mit Strg zu sehen.
    el.addEventListener('wheel', e => { if (!e.ctrlKey && active()) e.stopPropagation(); }, {capture: true, passive: true});
    el.addEventListener('pointerdown', e => {
      if (e.pointerType !== 'mouse' || e.button !== 0 || !e.shiftKey || !active()) return;
      const rect = el.getBoundingClientRect();
      const x = e.clientX - rect.left, y = e.clientY - rect.top;
      const plot = plotRect();
      if (x < plot.left || x > plot.right || y < plot.top || y > plot.bottom) return;
      drag = {id: e.pointerId, from: x, to: x, plot, moved: false};
      el.setPointerCapture(e.pointerId);
    }, true);
    // Umschalt + Ziehen markierte sonst den Text der Seite.
    el.addEventListener('mousedown', e => { if (drag) e.preventDefault(); }, true);
    el.addEventListener('pointermove', e => {
      if (!drag || e.pointerId !== drag.id) return;
      e.stopPropagation();
      const x = e.clientX - el.getBoundingClientRect().left;
      drag.to = Math.min(drag.plot.right, Math.max(drag.plot.left, x));
      if (!drag.moved && Math.abs(drag.to - drag.from) < MIN_DRAG) return;
      if (!drag.moved) instance.dispatchAction({type: 'hideTip'});
      drag.moved = true;
      showBox();
    }, true);
    // ECharts hört je nach Browser auf Maus- oder auf Zeigerereignisse.
    el.addEventListener('mousemove', e => { if (drag) e.stopPropagation(); }, true);
    const finish = e => {
      if (!drag || e.pointerId !== drag.id) return;
      const {from, to} = drag;
      drag = null;
      if (box) box.style.display = 'none';
      if (e.type !== 'pointerup' || Math.abs(to - from) < MIN_DRAG || !active()) return;
      const [start, end] = [Math.min(from, to), Math.max(from, to)].map(x => instance.convertFromPixel({xAxisIndex: 0}, x));
      select({start, end});
    };
    el.addEventListener('pointerup', finish, true);
    el.addEventListener('pointercancel', finish, true);
  }

  return {
    minPoints: ZOOM_MIN_POINTS, config: zoomConfig, brush: selectBrush, visibleWindow, rangeLabel, reset, attachGestures, attachAreaGestures,
  };
})();
