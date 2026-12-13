<script>
  import { onDestroy } from 'svelte';
  import Plotly from 'plotly.js-dist-min';
  import { SYMBOL_MAP, ANNOTATION_LABELS } from './api.js';
  import { enabledSources, overviewMode, rendererMode, annotationsEnabled } from './stores.js';

  export let data = null;
  export let showAnnotations = true;

  let chartEl;
  let resizeObserver;
  let resizeFrame;
  let renderedMode = '';
  let dragMode = 'zoom';
  let wheelAttached = false;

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

  onDestroy(() => {
    if (resizeFrame) cancelAnimationFrame(resizeFrame);
    if (resizeObserver) resizeObserver.disconnect();
    if (chartEl) chartEl.removeEventListener('wheel', onWheelZoom);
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

  function attachWheelZoom() {
    if (!chartEl || wheelAttached) return;
    chartEl.addEventListener('wheel', onWheelZoom, { passive: false });
    wheelAttached = true;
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
  }

  function resetAxes() {
    if (chartEl && chartEl._fullLayout) {
      Plotly.relayout(chartEl, { 'xaxis.autorange': true, 'yaxis.autorange': true });
    }
  }

  function renderChart(d, overview, sources, annotationsOn, renderer, panelAnnotations) {
    if (!chartEl) return;
    const useSvg = overview || renderer === 'svg';
    const mode = `${overview ? 'overview' : 'detail'}:${useSvg ? 'svg' : 'gl'}`;
    if (renderedMode && renderedMode !== mode) Plotly.purge(chartEl);
    renderedMode = mode;

    colorMap = {};
    colorIdx = 0;
    const units = d.units || 'amplitude';
    const traceType = useSvg ? 'scatter' : 'scattergl';
    const traces = [];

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
          showlegend: false,
          plot_bgcolor: 'white',
          paper_bgcolor: 'white',
        }
      : {
          dragmode: dragMode,
          hovermode: 'closest',
          margin: { t: 5, r: 10, b: 30, l: 50 },
          xaxis: { title: 'Time (s)', zeroline: false, showgrid: true, gridcolor: '#eee' },
          yaxis: { title: units === 'amplitude' ? 'Amplitude' : `Amplitude (${units})`, zeroline: true, zerolinecolor: '#cccccc', zerolinewidth: 1, showgrid: true, gridcolor: '#eee' },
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
    attachResizeObserver();
  }

  export function renderIt(d) {
    renderChart(d, $overviewMode, $enabledSources, $annotationsEnabled, $rendererMode, showAnnotations);
  }
</script>

<div class="chart-wrap">
  <div bind:this={chartEl} class="ecg-chart"></div>
  {#if !$overviewMode}
    <div class="chart-toolbar">
      <button class:active={dragMode === 'zoom'} on:click={() => setDragMode('zoom')}
        title="Box zoom: drag on the plot">Zoom</button>
      <button class:active={dragMode === 'pan'} on:click={() => setDragMode('pan')}
        title="Pan: click-drag on the plot">Pan</button>
      <button on:click={resetAxes} title="Reset axes">Reset</button>
    </div>
  {/if}
</div>

<style>
  .chart-wrap {
    position: relative;
    flex: 1;
    min-height: 0;
    display: flex;
  }
  .ecg-chart {
    flex: 1;
    min-height: 200px;
    background: white;
    border-radius: 4px;
    overflow: hidden;
  }
  .chart-toolbar {
    position: absolute;
    top: 6px;
    right: 8px;
    display: flex;
    gap: 2px;
    opacity: 0.82;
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
