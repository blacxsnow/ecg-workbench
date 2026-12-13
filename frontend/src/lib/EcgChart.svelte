<script>
  import { onDestroy } from 'svelte';
  import Plotly from 'plotly.js-dist-min';
  import { SYMBOL_MAP, ANNOTATION_LABELS } from './api.js';
  import { enabledSources, overviewMode, rendererMode, annotationsEnabled,
    linkedPanels, sharedDragMode, sharedXRange, sharedResetNonce } from './stores.js';

  export let data = null;
  export let showAnnotations = true;
  export let chartId = 0;

  let chartEl;
  let resizeObserver;
  let resizeFrame;
  let renderedMode = '';
  let dragMode = 'zoom';
  let wheelAttached = false;
  let relayoutAttached = false;
  let topAxisActive = false;
  let topAxisOffset = 0;
  let syncingTopAxis = false;
  let rangeKey = '';
  let savedXRange = null;
  let savedYRange = null;
  let syncingLinked = false;
  let lastResetNonce = 0;

  const SYMBOL_LABELS = {
    'N': 'Normal Beat', 'V': 'PVC', 'A': 'APC',
    'L': 'LBBB', 'r': 'RBBB', 'B': 'BBBB', 'E': 'VEB',
    '/': 'Paced', 'f': 'Fusion', 'Q': 'Unknown',
    '~': 'Noise', '|': 'Isolated QRS',
    'p': 'P-wave', 't': 'T-wave',
    '(': 'Onset', ')': 'Offset',
    '[': 'QRS-onset', ']': 'QRS-offset',
    '<': 'T-onset', '>': 'T-offset',
  };

  const PALETTE = [
    '#1f77b4','#d62728','#2ca02c','#ff7f0e','#9467bd',
    '#8c564b','#e377c2','#7f7f7f','#bcbd22','#17becf',
    '#aec7e8','#ffbb78','#98df8a','#ff9896','#c5b0d5',
    '#c49c94','#f7b6d2','#c7c7c7','#dbdb8d','#9edae5',
  ];

  let colorMap = {};
  let colorIdx = 0;

  $: if (chartEl && data) {
    renderChart(data, $overviewMode, $enabledSources, $annotationsEnabled, $rendererMode, showAnnotations);
  }

  $: if (chartEl && $linkedPanels && $sharedDragMode !== dragMode) {
    dragMode = $sharedDragMode;
    if (chartEl._fullLayout) Plotly.relayout(chartEl, { dragmode: dragMode });
  }

  $: if (chartEl && $linkedPanels && $sharedXRange.range && $sharedXRange.key === rangeKey && $sharedXRange.source !== chartId) {
    applyLinkedRange($sharedXRange.range);
  }

  $: if (chartEl && $linkedPanels && $sharedResetNonce !== lastResetNonce) {
    lastResetNonce = $sharedResetNonce;
    resetLocal(true);
  }

  onDestroy(() => {
    if (resizeFrame) cancelAnimationFrame(resizeFrame);
    if (resizeObserver) resizeObserver.disconnect();
    if (chartEl) chartEl.removeEventListener('wheel', onWheelZoom);
    removeRelayoutListener();
    if (chartEl && chartEl._fullLayout) Plotly.purge(chartEl);
  });

  function colorFor(sym) {
    if (!colorMap[sym]) {
      colorMap[sym] = PALETTE[colorIdx % PALETTE.length];
      colorIdx++;
    }
    return colorMap[sym];
  }

  function getSymbol(sym) {
    return SYMBOL_MAP[sym] || 'circle';
  }

  // One min and one max point per bucket keeps spikes visible while reducing
  // a 10 s segment from thousands of samples to about two points per pixel.
  function minMaxDecimate(x, y, maxPoints) {
    const n = Math.min(x.length, y.length);
    if (n <= maxPoints) return { x: x.slice(0, n), y: y.slice(0, n) };

    const buckets = Math.max(1, Math.floor(maxPoints / 2));
    const step = n / buckets;
    const ox = [];
    const oy = [];

    for (let b = 0; b < buckets; b++) {
      const start = Math.floor(b * step);
      const end = b === buckets - 1 ? n : Math.min(n, Math.floor((b + 1) * step));
      if (end <= start) continue;

      let imin = -1;
      let imax = -1;
      let vmin = Infinity;
      let vmax = -Infinity;
      for (let i = start; i < end; i++) {
        const v = y[i];
        if (v == null || !Number.isFinite(v)) continue;
        if (v < vmin) { vmin = v; imin = i; }
        if (v > vmax) { vmax = v; imax = i; }
      }

      if (imin === -1) {
        ox.push(x[start]);
        oy.push(null);
      } else if (imin <= imax) {
        ox.push(x[imin], x[imax]);
        oy.push(vmin, vmax);
      } else {
        ox.push(x[imax], x[imin]);
        oy.push(vmax, vmin);
      }
    }

    return { x: ox, y: oy };
  }

  function attachResizeObserver() {
    if (resizeObserver || !chartEl) return;
    resizeObserver = new ResizeObserver(() => {
      if (resizeFrame) cancelAnimationFrame(resizeFrame);
      resizeFrame = requestAnimationFrame(() => {
        resizeFrame = null;
        if (chartEl && chartEl._fullLayout) Plotly.Plots.resize(chartEl);
      });
    });
    resizeObserver.observe(chartEl);
  }

  function chooseTickStep(span, maxLabels) {
    const steps = [
      0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5,
      1, 2, 5, 10, 20, 30, 60, 120, 300, 600, 1800, 3600,
    ];
    for (const step of steps) {
      if (span / step <= maxLabels) return step;
    }
    return steps[steps.length - 1];
  }

  function attachWheelZoom() {
    if (!chartEl || wheelAttached) return;
    chartEl.addEventListener('wheel', onWheelZoom, { passive: false });
    wheelAttached = true;
  }

  function attachRelayoutListener() {
    if (!chartEl || relayoutAttached) return;
    chartEl.on('plotly_relayout', onRelayout);
    relayoutAttached = true;
  }

  function removeRelayoutListener() {
    if (chartEl && relayoutAttached) {
      chartEl.removeListener('plotly_relayout', onRelayout);
    }
    relayoutAttached = false;
  }

  function onRelayout(event) {
    if (syncingTopAxis || !chartEl || !chartEl._fullLayout) return;
    const xa = chartEl._fullLayout.xaxis;
    const xb = chartEl._fullLayout.xaxis2;
    if (!xa || !xa.range) return;

    const keys = Object.keys(event || {});
    const xChanged = keys.some(k => k.startsWith('xaxis.range') || k === 'xaxis.autorange');
    if (!xChanged) return;

    savedXRange = xa.range.slice();
    const ya = chartEl._fullLayout.yaxis;
    if (ya && ya.range) savedYRange = ya.range.slice();

    if (topAxisActive && xb) {
      const target = [topAxisOffset + xa.range[0], topAxisOffset + xa.range[1]];
      const current = xb.range;
      const spanNow = Math.max(0.001, xa.range[1] - xa.range[0]);
      const mainStep = chooseTickStep(spanNow, 40);
      const topStep = chooseTickStep(spanNow, 8);
      const updates = {};

      if (!current || Math.abs(current[0] - target[0]) >= 1e-9 || Math.abs(current[1] - target[1]) >= 1e-9) {
        updates['xaxis2.range'] = target;
      }
      if (!xa.dtick || Math.abs(xa.dtick - mainStep) > 1e-12) updates['xaxis.dtick'] = mainStep;
      if (!xb.dtick || Math.abs(xb.dtick - topStep) > 1e-12) updates['xaxis2.dtick'] = topStep;

      if (Object.keys(updates).length) {
        syncingTopAxis = true;
        Promise.resolve(Plotly.relayout(chartEl, updates))
          .finally(() => { syncingTopAxis = false; });
      }
    }

    if ($linkedPanels && !syncingLinked) {
      $sharedXRange = {
        range: xa.range.slice(),
        source: chartId,
        key: rangeKey,
        nonce: ($sharedXRange.nonce || 0) + 1,
      };
    }
  }

  function onWheelZoom(event) {
    if (!event.ctrlKey || !chartEl || !chartEl._fullLayout || $overviewMode) return;
    event.preventDefault();

    const full = chartEl._fullLayout;
    const xa = full.xaxis;
    const ya = full.yaxis;
    if (!xa || !ya || !xa.range || !ya.range) return;

    const rect = chartEl.getBoundingClientRect();
    const xfrac = Math.min(1, Math.max(0, (event.clientX - rect.left - xa._offset) / xa._length));
    const yfrac = Math.min(1, Math.max(0, (event.clientY - rect.top - ya._offset) / ya._length));
    if (!Number.isFinite(xfrac) || !Number.isFinite(yfrac)) return;

    const factor = event.deltaY > 0 ? 1.2 : 1 / 1.2;
    const [x0, x1] = xa.range;
    const [y0, y1] = ya.range;
    const x = x0 + (x1 - x0) * xfrac;
    const y = y1 - (y1 - y0) * yfrac;

    Plotly.relayout(chartEl, {
      'xaxis.range': [x - (x - x0) * factor, x + (x1 - x) * factor],
      'yaxis.range': [y - (y - y0) * factor, y + (y1 - y) * factor],
    });
  }

  function setDragMode(mode) {
    dragMode = mode;
    if (chartEl && chartEl._fullLayout) Plotly.relayout(chartEl, { dragmode: mode });
    if ($linkedPanels) $sharedDragMode = mode;
  }

  function applyLinkedRange(range) {
    if (syncingLinked || !chartEl || !chartEl._fullLayout || !range) return;
    syncingLinked = true;
    Promise.resolve(Plotly.relayout(chartEl, { 'xaxis.range': [range[0], range[1]] }))
      .finally(() => { syncingLinked = false; });
  }

  function resetLocal(includeY) {
    if (!chartEl || !chartEl._fullLayout) return;
    const update = { 'xaxis.autorange': true };
    if (includeY) update['yaxis.autorange'] = true;
    syncingLinked = true;
    Promise.resolve(Plotly.relayout(chartEl, update))
      .finally(() => { syncingLinked = false; });
  }

  function resetAxes() {
    resetLocal(true);
    if ($linkedPanels) {
      lastResetNonce = $sharedResetNonce + 1;
      $sharedResetNonce = lastResetNonce;
    }
  }

  function renderChart(d, overview, sources, annotationsOn, renderer, panelAnnotations) {
    if (!chartEl) return;
    const useSvg = overview || renderer === 'svg';
    const mode = `${overview ? 'overview' : 'detail'}:${useSvg ? 'svg' : 'gl'}`;
    if (renderedMode && renderedMode !== mode) {
      removeRelayoutListener();
      Plotly.purge(chartEl);
      rangeKey = '';
      savedXRange = null;
      savedYRange = null;
    }
    renderedMode = mode;

    colorMap = {};
    colorIdx = 0;
    const units = d.units || 'amplitude';
    const traceType = useSvg ? 'scatter' : 'scattergl';
    const traces = [];

    const fs = Number(d.fs) || 1;
    const startSample = Number(d.segment_start) || 0;
    const endSample = Number(d.segment_end) || (startSample + (Array.isArray(d.signal) ? d.signal.length : 0));
    const startSec = startSample / fs;
    const endSec = endSample / fs;
    const span = Math.max(0.001, endSec - startSec);
    const isLongRecord = !overview && (Number(d.n_segments) > 1 || span > 10.5);
    topAxisActive = isLongRecord;
    topAxisOffset = startSec;
    const nextRangeKey = `${startSample}:${span}:${isLongRecord ? 1 : 0}`;
    const applyRange = nextRangeKey !== rangeKey;
    rangeKey = nextRangeKey;
    if (applyRange) {
      savedXRange = [0, span];
      savedYRange = null;
    }
    const xRange = savedXRange || [0, span];
    const yRange = savedYRange;

    if (overview) {
      const width = chartEl.clientWidth || 900;
      const target = Math.max(400, Math.min(2000, Math.round(width * 1.5)));
      const line = minMaxDecimate(d.time, d.signal, target);
      traces.push({
        x: line.x,
        y: line.y,
        type: 'scatter',
        mode: 'lines',
        line: { color: '#1f77b4', width: 0.9 },
        name: 'ECG',
        hoverinfo: 'skip',
      });
    } else {
      traces.push({
        x: d.time,
        y: d.signal,
        type: traceType,
        mode: 'lines',
        line: { color: '#1f77b4', width: useSvg ? 1 : 0.8 },
        name: 'ECG',
        connectgaps: false,
        hovertemplate: `Time: %{x:.3f}s<br>${units}: %{y:.3f}<extra></extra>`,
      });

      if (annotationsOn && panelAnnotations) {
        for (const [source, ann] of Object.entries(d.annotations || {})) {
          if (sources[source] === false) continue;

          const groups = {};
          for (let i = 0; i < ann.sample.length; i++) {
            const sym = ann.symbol[i] || '?';
            if (!groups[sym]) groups[sym] = { sample: [], time: [], symbol: [], chan: [] };
            groups[sym].sample.push(ann.sample[i]);
            groups[sym].time.push(ann.time[i]);
            groups[sym].symbol.push(sym);
            groups[sym].chan.push(ann.chan ? ann.chan[i] : 0);
          }

          for (const [sym, g] of Object.entries(groups)) {
            const y = g.sample.map(s => {
              const idx = s - d.segment_start;
              return idx >= 0 && idx < d.signal.length ? d.signal[idx] : null;
            });
            const label = source.startsWith('queue_')
              ? (ANNOTATION_LABELS[source] || source)
              : (SYMBOL_LABELS[sym] || sym);
            traces.push({
              x: g.time,
              y,
              type: traceType,
              mode: 'markers',
              marker: {
                color: colorFor(sym), symbol: getSymbol(sym), size: 8,
                line: { width: 1, color: 'white' },
              },
              name: label,
              customdata: g.symbol.map(s => [s, source]),
              hovertemplate: `t=%{x:.3f}s<br>${units}=%{y:.3f}<br>%{customdata[0]}<extra>%{customdata[1]}</extra>`,
            });
          }
        }
      }
    }

    if (isLongRecord) {
      // A zero-opacity trace forces Plotly to instantiate the overlaying top
      // record-time axis; otherwise unused xaxis2 definitions are pruned.
      traces.push({
        x: [startSec, endSec],
        y: [0, 0],
        type: 'scatter',
        mode: 'lines',
        line: { width: 0, color: 'rgba(0,0,0,0)' },
        xaxis: 'x2',
        yaxis: 'y',
        showlegend: false,
        hoverinfo: 'skip',
        opacity: 0,
      });
    }

    const layout = overview
      ? {
          dragmode: false,
          hovermode: false,
          margin: { t: 4, r: 8, b: 24, l: 46 },
          xaxis: {
            title: '', zeroline: false, showgrid: false, showline: false,
            ticks: 'outside', tickfont: { size: 9 }, nticks: 5,
          },
          yaxis: {
            title: '', zeroline: true, zerolinecolor: '#dcdcdc', zerolinewidth: 1,
            showgrid: false, showline: false, tickfont: { size: 9 }, nticks: 3,
          },
          xaxis2: { visible: false },
          showlegend: false,
          plot_bgcolor: 'white',
          paper_bgcolor: 'white',
        }
      : {
          dragmode: dragMode,
          hovermode: 'closest',
          uirevision: `seg:${startSample}`,
          margin: { t: isLongRecord ? 38 : 5, r: 10, b: 30, l: 50 },
          xaxis: {
            title: 'Time (s)', zeroline: false, showgrid: true, gridcolor: '#eee',
            range: xRange, autorange: false,
            tick0: 0,
            dtick: chooseTickStep(span, 40),
            nticks: span <= 10 ? 20 : 10,
          },
          xaxis2: isLongRecord
            ? {
                title: { text: 'Record time (s)', font: { size: 10 } },
                side: 'top',
                overlaying: 'x',
                anchor: 'y',
                fixedrange: true,
                range: [startSec + xRange[0], startSec + xRange[1]],
                tick0: startSec,
                dtick: chooseTickStep(span, 8),
                nticks: 8,
                showgrid: false,
                zeroline: false,
                showline: true,
                linecolor: '#ddd',
                tickfont: { size: 9 },
              }
            : { visible: false },
          yaxis: {
            title: units === 'amplitude' ? 'Amplitude' : `Amplitude (${units})`,
            zeroline: true, zerolinecolor: '#cccccc', zerolinewidth: 1,
            showgrid: true, gridcolor: '#eee',
            ...(yRange ? { range: yRange, autorange: false } : {}),
          },
          showlegend: true,
          legend: { orientation: 'v', x: 1.02, y: 1, font: { size: 11 } },
          plot_bgcolor: '#fafafa',
          paper_bgcolor: 'white',
        };

    const config = overview
      ? { responsive: false, scrollZoom: false, displayModeBar: false, staticPlot: true }
      : {
          responsive: false,
          scrollZoom: false,
          doubleClick: 'reset',
          modeBarButtonsToRemove: ['sendDataToCloud'],
          displayModeBar: false,
        };

    if (!chartEl._fullLayout) {
      Plotly.newPlot(chartEl, traces, layout, config);
    } else {
      Plotly.react(chartEl, traces, layout, config);
    }
    attachWheelZoom();
    attachRelayoutListener();
    attachResizeObserver();

    if ($linkedPanels && $sharedXRange.range && $sharedXRange.key === rangeKey && $sharedXRange.source !== chartId) {
      applyLinkedRange($sharedXRange.range);
    }
  }

  export function renderIt(d) {
    renderChart(d, $overviewMode, $enabledSources, $annotationsEnabled, $rendererMode, showAnnotations);
  }
</script>

<div class="chart-wrap">
  {#if !$overviewMode}
    <div class="chart-toolbar">
      <button class:active={dragMode === 'zoom'} on:click={() => setDragMode('zoom')}
        title="Box zoom: drag on the plot">Zoom</button>
      <button class:active={dragMode === 'pan'} on:click={() => setDragMode('pan')}
        title="Pan: click-drag on the plot">Pan</button>
      <button on:click={resetAxes} title="Reset axes">Reset</button>
    </div>
  {/if}
  <div bind:this={chartEl} class="ecg-chart"></div>
</div>

<style>
  .chart-wrap {
    position: relative;
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  .ecg-chart {
    flex: 1;
    min-height: 160px;
    background: white;
    border-radius: 4px;
    overflow: hidden;
  }
  .chart-toolbar {
    display: flex;
    justify-content: flex-end;
    gap: 2px;
    padding: 0 4px 3px;
    flex-shrink: 0;
    opacity: 0.9;
  }
  .chart-toolbar:hover { opacity: 1; }
  .chart-toolbar button {
    padding: 2px 7px;
    border: 1px solid #ccc;
    border-radius: 3px;
    background: white;
    color: #555;
    font-size: 10px;
    cursor: pointer;
  }
  .chart-toolbar button:hover { background: #eef6ff; border-color: #1f77b4; }
  .chart-toolbar button.active { background: #eef6ff; border-color: #1f77b4; color: #1f77b4; font-weight: 600; }
</style>
