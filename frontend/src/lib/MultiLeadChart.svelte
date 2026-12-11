<script>
  import { onMount } from 'svelte';
  import Plotly from 'plotly.js-dist-min';
  import { api, COLORS, SYMBOL_MAP } from './api.js';
  import { db, record, segment, activeLeads, enabledSources } from './stores.js';

  export let containerId = 'multi-ecg-chart';

  let chartEl;
  let segmentCache = {};

  $: if ($db && $record && $activeLeads.length > 0 && $segment !== undefined) loadAllSegments();

  async function loadAllSegments() {
    const promises = $activeLeads.map(lead =>
      api.segment($db, $record, lead, $segment)
        .then(data => ({ lead, data }))
        .catch(() => ({ lead, data: null }))
    );
    const results = await Promise.all(promises);
    const newCache = {};
    for (const { lead, data } of results) {
      if (data) newCache[lead] = data;
    }
    segmentCache = newCache;
    renderChart();
  }

  const LEAD_COLORS = ['#1f77b4', '#d62728', '#2ca02c', '#9467bd', '#ff7f0e', '#17becf'];

  function renderChart() {
    if (!chartEl) return;
    const entries = Object.entries(segmentCache);
    if (entries.length === 0) {
      Plotly.purge(chartEl);
      chartEl.innerHTML = '<div class="placeholder">No data</div>';
      return;
    }

    const n = entries.length;
    const rows = n <= 3 ? n : Math.ceil(n / 2);
    const cols = n <= 3 ? 1 : 2;

    const traces = [];
    const annotations = [];

    entries.forEach(([lead, data], idx) => {
      const row = Math.floor(idx / cols) + 1;
      const col = (idx % cols) + 1;
      const domainY = [(rows - row) / rows, (rows - row + 1) / rows];
      const domainX = [(col - 1) / cols, col / cols];

      traces.push({
        x: data.time,
        y: data.signal,
        type: 'scattergl',
        mode: 'lines',
        line: { color: LEAD_COLORS[idx % LEAD_COLORS.length], width: 0.8 },
        name: lead,
        xaxis: `x${idx + 1}`,
        yaxis: `y${idx + 1}`,
        hovertemplate: `%{x:.3f}s<br>%{y:.3f} mV<extra>${lead}</extra>`,
      });

      for (const [source, ann] of Object.entries(data.annotations || {})) {
        if ($enabledSources[source] === false) continue;
        const yVals = ann.sample.map(s => {
          const i = s - data.segment_start;
          return i >= 0 && i < data.signal.length ? data.signal[i] : null;
        });
        traces.push({
          x: ann.time,
          y: yVals,
          type: 'scattergl',
          mode: 'markers',
          marker: {
            color: COLORS[source] || '#17becf',
            symbol: ann.symbol.map(s => SYMBOL_MAP[s] || 'circle'),
            size: 6,
            line: { width: 1, color: 'white' },
          },
          name: `${lead} ${source}`,
          xaxis: `x${idx + 1}`,
          yaxis: `y${idx + 1}`,
          showlegend: false,
          hovertemplate: `%{x:.3f}s<extra>${source}</extra>`,
        });
      }

      annotations.push({
        xref: `x${idx + 1} domain`,
        yref: `y${idx + 1} domain`,
        x: 0.02,
        y: 0.95,
        text: `<b>${lead}</b>`,
        showarrow: false,
        font: { size: 11, color: LEAD_COLORS[idx % LEAD_COLORS.length] },
        xanchor: 'left',
        yanchor: 'top',
      });
    });

    const axisLayout = { margin: { t: 20, r: 20, b: 40, l: 50 } };
    for (let i = 0; i < entries.length; i++) {
      const suffix = i === 0 ? '' : i + 1;
      axisLayout[`xaxis${suffix}`] = {
        domain: [(i % cols) / cols, ((i % cols) + 1) / cols],
        anchor: `y${suffix}`,
        title: i >= entries.length - cols ? 'Time (s)' : '',
        zeroline: false,
        showgrid: true,
        gridcolor: '#eee',
        matches: 'x',
      };
      axisLayout[`yaxis${suffix}`] = {
        domain: [(rows - Math.floor(i / cols) - 1) / rows, (rows - Math.floor(i / cols)) / rows],
        anchor: `x${suffix}`,
        title: '',
        zeroline: true,
        zerolinecolor: '#cccccc',
        zerolinewidth: 1,
        showgrid: true,
        gridcolor: '#eee',
      };
    }

    const layout = {
      ...axisLayout,
      hovermode: 'closest',
      showlegend: false,
      plot_bgcolor: '#fafafa',
      paper_bgcolor: 'white',
    };

    const config = {
      responsive: true,
      scrollZoom: true,
      modeBarButtonsToRemove: ['sendDataToCloud', 'lasso2d', 'select2d'],
      displayModeBar: true,
    };

    Plotly.newPlot(chartEl, traces, layout, config);
  }

  onMount(() => {
    if (!chartEl) return;
    Plotly.purge(chartEl);
    chartEl.innerHTML = '<div class="placeholder">Select leads to display</div>';
  });
</script>

<div id={containerId} bind:this={chartEl} class="multi-ecg-chart"></div>

<style>
  .multi-ecg-chart {
    background: white;
    border-radius: 8px;
    min-height: 300px;
    height: 500px;
    resize: vertical;
    overflow: hidden;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
    margin-bottom: 8px;
  }
  .multi-ecg-chart :global(.placeholder) {
    display: flex;
    align-items: center;
    justify-content: center;
    height: 300px;
    color: #999;
    font-size: 14px;
  }
</style>
