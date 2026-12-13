<script>
  import { onDestroy } from 'svelte';
  import { api } from './api.js';
  import { db, record, panels, segmentIndex } from './stores.js';
  import EcgChart from './EcgChart.svelte';

  export let panelId;
  export let leadName;

  let segmentData = null;
  let totalSegs = 0;
  let loading = false;
  let error = '';
  let loadedKey = '';
  let loadedIndex = -1;
  let sliderValue = 0;
  let requestSeq = 0;
  let panelHeight = 300;
  let resizing = false;
  let resizeStartY = 0;
  let resizeStartH = 0;

  $: panelAnnotations = ($panels.find(p => p.id === panelId)?.annotations) !== false;
  $: sliderValue = $segmentIndex;

  // Reload whenever the database, record, lead, or shared segment changes.
  $: {
    const key = `${$db}::${$record}::${leadName}`;
    if (key !== loadedKey) {
      loadedKey = key;
      loadedIndex = $segmentIndex;
      loadSegment();
    } else if ($segmentIndex !== loadedIndex) {
      loadedIndex = $segmentIndex;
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
      const data = await api.segment($db, $record, leadName, $segmentIndex);
      if (seq !== requestSeq) return;
      if (data.n_segments && $segmentIndex >= data.n_segments) {
        loadedIndex = 0;
        $segmentIndex = 0;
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

  function togglePanelAnnotations(event) {
    const checked = event.currentTarget.checked;
    $panels = $panels.map(p => p.id === panelId ? { ...p, annotations: checked } : p);
  }

  function startResize(event) {
    if (event.button !== 0) return;
    event.preventDefault();
    resizing = true;
    resizeStartY = event.clientY;
    resizeStartH = panelHeight;
    window.addEventListener('pointermove', resizeMove);
    window.addEventListener('pointerup', resizeEnd, { once: true });
    window.addEventListener('pointercancel', resizeEnd, { once: true });
  }

  function resizeMove(event) {
    if (!resizing) return;
    panelHeight = Math.max(220, Math.min(900, resizeStartH + event.clientY - resizeStartY));
  }

  function resizeEnd() {
    resizing = false;
    window.removeEventListener('pointermove', resizeMove);
    window.removeEventListener('pointerup', resizeEnd);
    window.removeEventListener('pointercancel', resizeEnd);
  }

  function resetPanelHeight() {
    panelHeight = 300;
  }

  onDestroy(resizeEnd);

  function setSegment(value) {
    const next = Number(value);
    if (!Number.isFinite(next)) return;
    $segmentIndex = Math.max(0, Math.min(Math.max(0, totalSegs - 1), Math.round(next)));
  }

  function prevSeg() {
    if ($segmentIndex > 0) setSegment($segmentIndex - 1);
  }

  function nextSeg() {
    if ($segmentIndex < totalSegs - 1) setSegment($segmentIndex + 1);
  }
</script>

<div class="panel" style="height:{panelHeight}px">
  <div class="panel-header">
    <div class="panel-controls">
      <span class="panel-label">{$db || '—'} : {$record || '—'} : {leadName}</span>
      <div class="segment-nav">
        <button class="seg-btn" on:click={prevSeg} disabled={$segmentIndex <= 0}>◀</button>
        <span class="seg-label">{totalSegs > 0 ? `${$segmentIndex + 1} / ${totalSegs}` : '—'}</span>
        <button class="seg-btn" on:click={nextSeg} disabled={$segmentIndex >= totalSegs - 1}>▶</button>
        <input class="seg-slider" type="range" bind:value={sliderValue}
          on:change={() => setSegment(sliderValue)}
          min="0" max={Math.max(0, totalSegs - 1)}>
      </div>
    </div>
    <label class="panel-ann-toggle" title="Toggle annotations for this panel">
      <input type="checkbox" checked={panelAnnotations} on:change={togglePanelAnnotations}>
      Annotations
    </label>
    <button class="close-btn" on:click={close} title="Remove panel">×</button>
  </div>
  <div class="panel-chart">
    {#if segmentData}
      <EcgChart data={segmentData} showAnnotations={panelAnnotations} chartId={panelId} />
    {/if}
    {#if loading}
      <div class="loading overlay">Loading…</div>
    {:else if error}
      <div class="loading error">{error}</div>
    {:else if !segmentData}
      <div class="loading">Select a lead to view ECG</div>
    {/if}
  </div>
  <div class="resize-handle" class:active={resizing}
    on:pointerdown={startResize} on:dblclick={resetPanelHeight}
    title="Drag to resize panel; double-click to reset" role="separator" aria-orientation="horizontal">
    <span class="resize-grip"></span>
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
    min-height: 220px;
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
  .panel-ann-toggle {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    font-size: 11px;
    color: #555;
    white-space: nowrap;
    user-select: none;
    cursor: pointer;
  }
  .panel-ann-toggle input { margin: 0; accent-color: #1f77b4; }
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
  .resize-handle {
    flex-shrink: 0;
    height: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: ns-resize;
    background: #f8f9fa;
    border-top: 1px solid #eee;
    touch-action: none;
    user-select: none;
  }
  .resize-handle:hover, .resize-handle.active { background: #eef6ff; }
  .resize-grip {
    width: 38px;
    height: 3px;
    border-radius: 2px;
    background: #c8c8c8;
  }
  .resize-handle:hover .resize-grip, .resize-handle.active .resize-grip { background: #1f77b4; }
</style>
