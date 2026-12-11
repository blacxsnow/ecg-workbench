<script>
  import { api, COLORS, ANNOTATION_LABELS } from './api.js';
  import { db, record, panels, allSources, enabledSources } from './stores.js';
  import EcgChart from './EcgChart.svelte';

  export let panelId;
  export let leadName;
  export let startSegment = 0;

  let segmentData = null;
  let segIndex = Number(startSegment) || 0;
  let totalSegs = 0;
  let loading = false;
  let error = '';
  let loadedKey = '';
  let requestSeq = 0;

  // Reload whenever the database, record, or panel lead changes.
  $: {
    const key = `${$db}::${$record}::${leadName}`;
    if (key !== loadedKey) {
      loadedKey = key;
      segIndex = Number(startSegment) || 0;
      loadSegment();
    }
  }

  function formatError(e) {
    const message = String(e);
    if (/lead .* not in/i.test(message)) {
      return `Lead ${leadName} is not available in this record.`;
    }
    return message;
  }

  async function loadSegment() {
    if (!$db || !$record || !leadName) return;
    const seq = ++requestSeq;
    loading = true;
    error = '';
    try {
      const data = await api.segment($db, $record, leadName, segIndex);
      if (seq !== requestSeq) return;
      if (data.n_segments && segIndex >= data.n_segments) {
        segIndex = 0;
        return loadSegment();
      }
      segmentData = data;
      totalSegs = data.n_segments || 0;
    } catch (e) {
      if (seq !== requestSeq) return;
      segmentData = null;
      error = formatError(e);
    }
    if (seq === requestSeq) loading = false;
  }

  function close() {
    $panels = $panels.filter(p => p.id !== panelId);
  }

  function toggleSource(source) {
    $enabledSources = { ...$enabledSources, [source]: !($enabledSources[source] ?? true) };
  }

  function prevSeg() {
    if (segIndex > 0) { segIndex--; loadSegment(); }
  }

  function nextSeg() {
    if (segIndex < totalSegs - 1) { segIndex++; loadSegment(); }
  }
</script>

<div class="panel">
  <div class="panel-header">
    <div class="panel-controls">
      <span class="panel-label">{$db || '—'} : {$record || '—'} : {leadName}</span>
      <div class="segment-nav">
        <button class="seg-btn" on:click={prevSeg} disabled={segIndex <= 0}>◀</button>
        <span class="seg-label">{totalSegs > 0 ? `${segIndex + 1} / ${totalSegs}` : '—'}</span>
        <button class="seg-btn" on:click={nextSeg} disabled={segIndex >= totalSegs - 1}>▶</button>
        <input class="seg-slider" type="range" bind:value={segIndex} on:change={loadSegment}
          min="0" max={Math.max(0, totalSegs - 1)}>
      </div>
    </div>
    <div class="panel-anns">
      {#each $allSources as source}
        <label class="ann-tag" class:active={$enabledSources[source] !== false}>
          <input type="checkbox" checked={$enabledSources[source] !== false} on:change={() => toggleSource(source)}>
          <span class="ann-dot" style="background:{COLORS[source] || '#17becf'}"></span>
          {ANNOTATION_LABELS[source] || source}
        </label>
      {/each}
    </div>
    <button class="close-btn" on:click={close} title="Remove panel">×</button>
  </div>
  <div class="panel-chart">
    {#if segmentData}
      <EcgChart data={segmentData} />
    {/if}
    {#if loading}
      <div class="loading overlay">Loading…</div>
    {:else if error}
      <div class="loading error">{error}</div>
    {:else if !segmentData}
      <div class="loading">Select a lead to view ECG</div>
    {/if}
  </div>
</div>

<style>
  .panel {
    background: white;
    border: 1px solid #d0d0d0;
    border-radius: 6px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.08);
    margin-bottom: 8px;
    overflow: hidden;
    resize: vertical;
    min-height: 280px;
    display: flex;
    flex-direction: column;
  }
  .panel-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 6px 10px;
    background: #f8f9fa;
    border-bottom: 1px solid #eee;
    gap: 8px;
    flex-shrink: 0;
  }
  .panel-controls {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .panel-label {
    font-size: 12px;
    font-weight: 600;
    color: #555;
    font-family: monospace;
    letter-spacing: 0.3px;
  }
  .segment-nav {
    display: flex;
    align-items: center;
    gap: 4px;
    margin-left: 4px;
  }
  .seg-btn {
    padding: 2px 8px;
    border: 1px solid #ccc;
    border-radius: 3px;
    background: white;
    cursor: pointer;
    font-size: 12px;
  }
  .seg-btn:hover { background: #eee; }
  .seg-btn:disabled { opacity: 0.3; cursor: default; }
  .seg-label { font-size: 11px; color: #666; min-width: 50px; text-align: center; }
  .seg-slider { width: 260px; min-width: 240px; }
  .close-btn {
    border: none;
    background: none;
    color: #999;
    cursor: pointer;
    font-size: 18px;
    padding: 0 4px;
    line-height: 1;
  }
  .close-btn:hover { color: #c62828; }
  .panel-anns {
    display: flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
  }
  .ann-tag {
    display: flex;
    align-items: center;
    gap: 2px;
    font-size: 10px;
    padding: 1px 5px;
    border-radius: 3px;
    border: 1px solid #ddd;
    cursor: pointer;
    white-space: nowrap;
    user-select: none;
    background: white;
    transition: background 0.15s;
  }
  .ann-tag input { display: none; }
  .ann-tag.active { background: #f0f7ff; border-color: #1f77b4; }
  .ann-dot { width: 6px; height: 6px; border-radius: 50%; display: inline-block; }
  .panel-chart {
    flex: 1;
    min-height: 0;
    display: flex;
    padding: 4px;
    position: relative;
  }
  .panel-chart > .loading {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 200px;
    color: #999;
    font-size: 13px;
    font-style: italic;
  }
  .panel-chart > .loading.overlay {
    position: absolute;
    inset: 0;
    min-height: 0;
    background: rgba(255, 255, 255, 0.82);
    border-radius: 4px;
  }
  .panel-chart > .error {
    color: #c62828;
    font-style: normal;
    font-size: 12px;
    padding: 10px;
    word-break: break-all;
  }
</style>
