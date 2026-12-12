<script>
  import { onDestroy } from 'svelte';
  import Plotly from 'plotly.js-dist-min';
  import { SYMBOL_MAP, ANNOTATION_LABELS } from './api.js';
  import { enabledSources, overviewMode } from './stores.js';

  export let data = null;

  let chartEl;
  let resizeObserver;
  let resizeFrame;
  let renderedMode = '';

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

  // Detail mode asks Plotly for GL traces only while a panel is interactive.
  // Overview mode uses SVG traces with a min/max envelope so no WebGL context
  // is created at all, which keeps iGPU GTT memory flat while scanning.
  $: if (chartEl && data) renderChart(data, $overviewMode, $enabledSources);

  onDestroy(() => {
    if (resizeFrame) cancelAnimationFrame(resizeFrame);
    if (resizeObserver) resizeObserver.disconnect();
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

  function renderChart(d, overview, sources) {
    if (!chartEl) return;
    const mode = overview ? 'overview' : 'detail';
    if (renderedMode && renderedMode !== mode) Plotly.purge(chartEl);
    renderedMode = mode;

    colorMap = {};
    colorIdx = 0;
    const units = d.units || 'amplitude';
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
        type: 'scattergl',
        mode: 'lines',
        line: { color: '#1f77b4', width: 0.8 },
        name: 'ECG',
        hovertemplate: `Time: %{x:.3f}s<br>${units}: %{y:.3f}<extra></extra>`,
      });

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
            type: 'scattergl',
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
          dragmode: 'zoom',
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
      : { responsive: false, scrollZoom: true, modeBarButtonsToRemove: ['sendDataToCloud'], displayModeBar: false };

    if (renderedMode && !chartEl._fullLayout) {
      Plotly.newPlot(chartEl, traces, layout, config);
    } else {
      Plotly.react(chartEl, traces, layout, config);
    }
    attachResizeObserver();
  }

  export function renderIt(d) {
    renderChart(d, $overviewMode, $enabledSources);
  }
</script>

<div bind:this={chartEl} class="ecg-chart"></div>

<style>
  .ecg-chart {
    flex: 1;
    min-height: 200px;
    background: white;
    border-radius: 4px;
    overflow: hidden;
  }
</style>
