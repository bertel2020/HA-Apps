    const themeStyle = getComputedStyle(document.documentElement);
    const chartColor = number => themeStyle.getPropertyValue(`--chart-${number}`).trim();
    // Dieselbe schemaabhängige Farbfolge wie die Multi-Entitäts-Charts.
    const STORAGE_COLORS = {
      archive: chartColor(1), rollup: chartColor(2), hot: chartColor(3),
      backups: chartColor(4), import: chartColor(5), index: chartColor(8),
    };

    function fmtSize(bytes) {
      if (bytes <= 0) return '0 B';
      const units = ['B', 'KB', 'MB', 'GB', 'TB'];
      let value = bytes, i = 0;
      while (value >= 1024 && i < units.length - 1) { value /= 1024; i++; }
      return NumberFormat.fmt(value, i === 0 ? 0 : 1) + ' ' + units[i];
    }

    // Achsenbeschriftung in der Zeitzone des Servers, je Zeitraum so grob wie
    // nötig — dieselbe Abstufung wie fmtAxis in chart-tile-render.js.
    const AXIS_FORMAT = {
      day: {hour: '2-digit', minute: '2-digit'},
      month: {day: '2-digit', month: '2-digit'},
      year: {month: 'short', year: 'numeric'},
      all: {month: 'short', year: 'numeric'},
    };
    let growthAxisRange = 'month';
    const fmtGrowthAxis = v => new Date(v).toLocaleString(NumberFormat.LOCALE, window.ServerTime.withZone(AXIS_FORMAT[growthAxisRange] || AXIS_FORMAT.month));

    let growthChart = null;
    function renderGrowth(points) {
      if (points.length < 2) return;
      if (!growthChart) {
        growthChart = echarts.init(document.getElementById('growth-chart'));
        TooltipHold.attach(growthChart);
      }
      const rowsData = points.map(p => [p.ts * 1000, p.total_rows]);
      const sizeData = points.map(p => [p.ts * 1000, p.total_size_bytes]);
      const inkMuted = getComputedStyle(document.body).getPropertyValue('--ink-muted');
      const fontMono = getComputedStyle(document.body).getPropertyValue('--font-mono');
      const uiFontScale = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale')) || 1;
      growthChart.setOption({
        textStyle: {fontFamily: fontMono, color: inkMuted, fontSize: Math.round(12 * uiFontScale * 10) / 10},
        // Kein eigener yAxis-Titel (t("Datensätze")/t("Größe")) mehr — stand bei
        // wenig Platz über der Achse (Zeitraum-Auswahl direkt darüber) und war
        // ohnehin redundant zur Legende unten, die dieselbe Zuordnung schon
        // per Farbe herstellt.
        grid: {left: 10, right: 10, top: 16, bottom: 40, containLabel: true},
        xAxis: {type: 'time', axisLabel: {formatter: fmtGrowthAxis, hideOverlap: true}},
        yAxis: [
          {type: 'value', scale: true, axisLabel: {formatter: v => v.toLocaleString(NumberFormat.LOCALE)}},
          {type: 'value', scale: true, axisLabel: {formatter: fmtSize}, splitLine: {show: false}},
        ],
        legend: {bottom: 0, textStyle: {color: inkMuted}},
        tooltip: {
          trigger: 'axis',
          formatter: params => {
            // Uhrzeit in der Zeitzone des Servers und im eingestellten Zahlenformat,
            // wie in den Chart-Tooltips (chart-tile-render.js) — nicht in der des Browsers.
            const time = new Date(params[0].value[0]).toLocaleString(NumberFormat.LOCALE, window.ServerTime.withZone({
              day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
            }));
            return `${time}<br>` + params.map(p =>
              `${p.marker}${p.seriesName}: <strong>${p.seriesIndex === 0 ? p.value[1].toLocaleString(NumberFormat.LOCALE) : fmtSize(p.value[1])}</strong>`
            ).join('<br>');
          },
        },
        series: [
          {
            name: t('Datensätze'), type: 'line', yAxisIndex: 0, data: rowsData,
            itemStyle: {color: getComputedStyle(document.body).getPropertyValue('--chart-line')},
            lineStyle: {width: 1.5}, showSymbol: false,
          },
          {
            name: t('Größe'), type: 'line', yAxisIndex: 1, data: sizeData,
            itemStyle: {color: getComputedStyle(document.body).getPropertyValue('--chart-bar')},
            lineStyle: {width: 1.5}, showSymbol: false,
          },
        ],
      });
      growthChart.resize();
    }

    let growthRangeSeq = 0;
    let shownGrowthRange = ((document.querySelector('#growth-range-seg button.active') || {}).dataset || {}).range;
    function markGrowthRange(range) {
      document.querySelectorAll('#growth-range-seg button').forEach(b => b.classList.toggle('active', b.dataset.range === range));
    }
    async function setGrowthRange(range) {
      markGrowthRange(range);
      const requestId = ++growthRangeSeq;
      let data;
      try {
        const res = await fetch(`api/stats-snapshots?range=${range}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        data = await res.json();
      } catch (error) {
        // Der Knopf zeigt sonst einen Zeitraum, dessen Daten nie ankamen, und die Zusage hing unbehandelt.
        if (requestId === growthRangeSeq) {
          markGrowthRange(shownGrowthRange);
          if (window.appAlert) window.appAlert(t('Der Verlauf konnte nicht geladen werden.'));
        }
        return;
      }
      if (requestId !== growthRangeSeq) return;
      shownGrowthRange = range;
      const points = data.points || [];
      // Weniger als zwei Punkte ergeben keine Linie: Hinweis statt des Charts,
      // sonst bliebe der Verlauf des vorigen Zeitraums unter dem neuen Knopf stehen.
      const enough = points.length >= 2;
      document.getElementById('growth-chart').style.display = enough ? '' : 'none';
      const empty = document.getElementById('growth-range-empty');
      if (empty) empty.hidden = enough;
      if (enough) {
        growthAxisRange = range;
        renderGrowth(points);
      }
    }

    if (GROWTH_POINTS.length >= 2) {
      growthAxisRange = shownGrowthRange || 'month';
      renderGrowth(GROWTH_POINTS);
      // Der ResizeObserver deckt auch Fenstergrößen-Änderungen ab (der Chart
      // ist 100 % breit); ein zusätzlicher window-resize-Listener renderte doppelt.
      new ResizeObserver(() => growthChart && growthChart.resize()).observe(document.getElementById('growth-chart'));
    }

    if (STORAGE_BREAKDOWN.some(row => row.bytes > 0)) {
      document.querySelectorAll('.storage-dot').forEach(el => {
        el.style.background = STORAGE_COLORS[el.dataset.key] || 'var(--ink-faint)';
      });
      const pie = echarts.init(document.getElementById('storage-pie'));
      TooltipHold.attach(pie);
      const inkMuted = getComputedStyle(document.body).getPropertyValue('--ink-muted');
      const fontMono = getComputedStyle(document.body).getPropertyValue('--font-mono');
      const surface = getComputedStyle(document.body).getPropertyValue('--surface');
      const uiFontScale = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale')) || 1;
      // Kein eigenes Legende-Element — die Tabelle daneben zeigt bereits jede
      // Kategorie mit demselben Farbpunkt, vollständiger Größe und Anteil auf
      // einen Blick, ohne die Umbruch-/Scroll-Klemme, in die eine ECharts-
      // Legende bei sechs sehr ungleich großen Kategorien sonst gerät. Der
      // Donut bleibt damit rein visuell (Proportionen + Tooltip), die Tabelle
      // übernimmt die Rolle der Legende vollständig.
      pie.setOption({
        textStyle: {fontFamily: fontMono, color: inkMuted, fontSize: Math.round(12 * uiFontScale * 10) / 10},
        tooltip: {
          trigger: 'item',
          formatter: p => `${p.marker}${p.name}: <strong>${fmtSize(p.value)}</strong> (${p.percent}%)`,
        },
        series: [{
          type: 'pie',
          radius: ['52%', '85%'],
          center: ['50%', '50%'],
          avoidLabelOverlap: true,
          itemStyle: {borderColor: surface, borderWidth: 2},
          label: {show: false},
          labelLine: {show: false},
          emphasis: {
            scaleSize: 6,
            itemStyle: {shadowBlur: 12, shadowColor: 'rgba(0,0,0,0.25)'},
          },
          data: STORAGE_BREAKDOWN.filter(row => row.bytes > 0).map(row => ({
            name: row.label, value: row.bytes, itemStyle: {color: STORAGE_COLORS[row.key]},
          })),
        }],
      });
      // #storage-pie hat eine feste Größe; der Observer greift beim Umbruch auf
      // Smartphone-Breite (220px), ein window-resize-Listener wäre doppelt.
      new ResizeObserver(() => pie.resize()).observe(document.getElementById('storage-pie'));

      // Tabellenzeile übernimmt die Funktion einer Legende: Hover markiert das
      // zugehörige Segment im Donut (ECharts' highlight/downplay-Aktionen),
      // Klick öffnet den Tooltip an derselben Stelle — Tabelle und Chart
      // bleiben dadurch spürbar verbunden statt zwei getrennte Ansichten.
      document.querySelectorAll('.storage-dot').forEach(dot => {
        const row = dot.closest('tr');
        if (!row) return;
        const label = row.dataset.storageLabel;
        row.style.cursor = 'default';
        row.addEventListener('mouseenter', () => {
          pie.dispatchAction({type: 'highlight', seriesIndex: 0, name: label});
          pie.dispatchAction({type: 'showTip', seriesIndex: 0, name: label});
        });
        row.addEventListener('mouseleave', () => {
          pie.dispatchAction({type: 'downplay', seriesIndex: 0, name: label});
          pie.dispatchAction({type: 'hideTip'});
        });
      });
    }

    // Größte Entitäten: beide Listen stehen schon in der Seite, umgeschaltet
    // wird nur, welcher <tbody> sichtbar ist.
    function setTopEntitiesOrder(order) {
      document.querySelectorAll('#top-entities-seg button').forEach(b => b.classList.toggle('active', b.dataset.order === order));
      document.querySelectorAll('.top-entities-table tbody').forEach(body => { body.hidden = body.dataset.order !== order; });
    }
