<script>
  import { onMount } from 'svelte';
  import Plotly from 'plotly.js-dist-min';
  import { SYMBOL_MAP, ANNOTATION_LABELS } from './api.js';
  import { enabledSources } from './stores.js';

  export let data = null;

  let chartEl;
  let resizeObserver;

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

  function colorFor(sym) {
    if (!colorMap[sym]) {
      colorMap[sym] = PALETTE[colorIdx % PALETTE.length];
      colorIdx++;
    }
    return colorMap[sym];
  }

  onMount(() => {
    if (data) renderIt(data);
    return () => { if (resizeObserver) resizeObserver.disconnect(); };
  });

  function getSymbol(sym) {
    return SYMBOL_MAP[sym] || 'circle';
  }

  export function renderIt(d) {
    if (!chartEl) return;
    colorMap = {};
    colorIdx = 0;
    const units = d.units || 'amplitude';
    const traces = [];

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
      if ($enabledSources[source] === false) continue;

      const groups = {};
      for (let i = 0; i < ann.sample.length; i++) {
        const sym = ann.symbol[i] || '?';
        if (!groups[sym]) groups[sym] = { sample: [], time: [], symbol: [], chan: [] };
        const idx = ann.sample[i] - d.segment_start;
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
        const label = SYMBOL_LABELS[sym] || sym;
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

    const layout = {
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

    const config = {
      responsive: true,
      scrollZoom: true,
      modeBarButtonsToRemove: ['sendDataToCloud'],
      displayModeBar: false,
    };

    Plotly.newPlot(chartEl, traces, layout, config);

    if (resizeObserver) resizeObserver.disconnect();
    resizeObserver = new ResizeObserver(() => {
      Plotly.Plots.resize(chartEl);
    });
    resizeObserver.observe(chartEl);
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
