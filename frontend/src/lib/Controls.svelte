<script>
  import { onMount } from 'svelte';
  import { api } from './api.js';
  import {
    db, record, leads,
    leadSources, allSources, panels
  } from './stores.js';

  let dbList = [];
  let newLead = '';
  let panelIdCounter = 0;
  let configLoaded = false;
  let currentDataDir = '';
  let newDataDir = '';
  let configError = '';
  let configLoading = false;

  let recQuery = '';
  let recResults = [];
  let recTotal = 0;
  let recOpen = false;
  let recLoading = false;
  let recOffset = 0;
  let recTimer;
  const LIMIT = 50;

  $: if ($db) onDbChange();
  $: if ($record) onRecordChange();

  $: availableLeads = $leads.filter(l => !$panels.find(p => p.lead === l));
  $: pageStart = recTotal > 0 ? recOffset + 1 : 0;
  $: pageEnd = Math.min(recOffset + LIMIT, recTotal);

  onMount(() => { loadConfig(); });

  async function loadConfig() {
    try {
      const cfg = await api.config();
      currentDataDir = cfg.data_dir;
      configLoaded = true;
      if (cfg.dataset_count > 0) {
        await loadDbs();
      }
    } catch {
      configLoaded = true;
    }
  }

  async function loadDbs() {
    dbList = await api.dbs();
  }

  async function changeDataDir() {
    if (!newDataDir.trim()) return;
    configLoading = true;
    configError = '';
    try {
      const result = await api.setConfig(newDataDir.trim());
      currentDataDir = result.data_dir;
      newDataDir = '';
      $db = '';
      $record = '';
      dbList = [];
      if (result.dataset_count > 0) {
        await loadDbs();
      }
    } catch (e) {
      configError = String(e.message || e);
    }
    configLoading = false;
  }

  async function onDbChange() {
    if (!$db) return;
    recQuery = '';
    recResults = [];
    recTotal = 0;
    recOpen = false;
    recOffset = 0;
    $record = '';
    $leads = [];
    $leadSources = {};
  }

  async function onRecordChange() {
    if (!$record) return;
    const info = await api.leadsInfo($db, $record);
    $leads = info.leads || [];
    $leadSources = info.lead_sources || {};
    $allSources = info.annotation_sources || [];
  }

  function onRecInput() {
    clearTimeout(recTimer);
    recOffset = 0;
    if (!recQuery.trim()) {
      recResults = [];
      recTotal = 0;
      recOpen = false;
      return;
    }
    recTimer = setTimeout(doSearch, 300);
  }

  async function doSearch() {
    if (!$db || !recQuery.trim()) return;
    recLoading = true;
    const res = await api.records($db, recQuery.trim(), recOffset);
    recResults = res.records;
    recTotal = res.total;
    recLoading = false;
    recOpen = recResults.length > 0;
  }

  function selectRecord(r) {
    $record = r;
    recQuery = r;
    recOpen = false;
    recResults = [];
  }

  function prevPage() {
    recOffset = Math.max(0, recOffset - LIMIT);
    doSearch();
  }

  function nextPage() {
    recOffset += LIMIT;
    doSearch();
  }

  function addPanel() {
    if (!newLead) return;
    panelIdCounter++;
    $panels = [...$panels, { id: panelIdCounter, lead: newLead }];
    newLead = '';
  }
</script>

{#if !configLoaded}
  <div class="loading-msg">Loading configuration…</div>
{:else if dbList.length === 0}
  <div class="no-data">
    <div class="no-data-icon">📂</div>
    <h3>No ECG datasets found</h3>
    <p class="no-data-dir">Current folder: <code>{currentDataDir || '(not set)'}</code></p>
    <p>Enter the path to a folder containing ECG datasets:</p>
    <div class="dir-input-row">
      <input type="text" placeholder="/path/to/ecg_data"
        bind:value={newDataDir}
        on:keydown={(e) => { if (e.key === 'Enter') changeDataDir(); }}>
      <button on:click={changeDataDir} disabled={configLoading || !newDataDir.trim()}>
        {configLoading ? 'Scanning…' : 'Select Folder'}
      </button>
    </div>
    {#if configError}
      <p class="config-error">{configError}</p>
    {/if}
    <details class="dir-help">
      <summary>Expected folder layout</summary>
      <pre>ecg_data/
├── mitdb/
├── ptbxl/
├── mimic-iv-ecg/
└── …</pre>
      <p>Or launch with: <code>python -m workbench.app -d /path/to/ecg_data</code></p>
    </details>
  </div>
{:else}
  <div class="controls">
    <div class="ctrl-group">
      <label for="db-select">Database</label>
      <select id="db-select" bind:value={$db}>
        <option value="">— Select —</option>
        {#each dbList as d}
          <option value={d.name}>{d.name}{d.record_count > 0 ? '  (' + d.record_count.toLocaleString() + ' records)' : ''}</option>
        {/each}
      </select>
    </div>

    <div class="ctrl-group">
      <label for="rec-search">Record</label>
      <div class="rec-search-wrap">
        <input id="rec-search" type="text" placeholder="Search records…"
          bind:value={recQuery} on:input={onRecInput}
          on:blur={() => setTimeout(() => recOpen = false, 200)}
          on:focus={() => { if (recResults.length) recOpen = true; }}>
        {#if recLoading}
          <span class="rec-spinner">⌛</span>
        {/if}
      </div>
      {#if recOpen}
        <div class="rec-dropdown">
          <div class="rec-header">
            <span class="rec-count">{pageStart}–{pageEnd} of {recTotal.toLocaleString()}</span>
            <div class="rec-pages">
              <button class="page-btn" on:click={prevPage} disabled={recOffset <= 0}>◀</button>
              <button class="page-btn" on:click={nextPage} disabled={recOffset + LIMIT >= recTotal}>▶</button>
            </div>
          </div>
          {#each recResults as r}
            <button class="rec-item" on:mousedown={(e) => { e.preventDefault(); selectRecord(r); }}>{r}</button>
          {/each}
        </div>
      {/if}
    </div>

    <div class="ctrl-group">
      <label for="add-lead-select">Add Lead</label>
      <select id="add-lead-select" bind:value={newLead} on:change={addPanel}>
        <option value="">— Select —</option>
        {#each availableLeads as l}
          <option value={l}>{l}</option>
        {/each}
      </select>
    </div>

    <div class="ctrl-group dir-ctrl">
      <label>Data Folder</label>
      <span class="dir-display" title={currentDataDir}>{currentDataDir}</span>
    </div>
  </div>
{/if}

<style>
  .loading-msg {
    text-align: center; padding: 20px; color: #999; font-size: 13px; font-style: italic;
  }
  .no-data {
    text-align: center; padding: 40px 20px; background: white;
    border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin-bottom: 12px;
  }
  .no-data-icon { font-size: 40px; margin-bottom: 8px; }
  .no-data h3 { font-size: 16px; color: #333; margin-bottom: 6px; }
  .no-data p { font-size: 13px; color: #666; margin: 6px 0; }
  .no-data-dir code {
    background: #f0f0f0; padding: 2px 6px; border-radius: 3px; font-size: 12px;
  }
  .dir-input-row {
    display: flex; gap: 6px; justify-content: center; margin: 12px 0;
  }
  .dir-input-row input {
    padding: 6px 10px; border: 1px solid #ccc; border-radius: 4px;
    font-size: 13px; min-width: 300px; font-family: monospace;
  }
  .dir-input-row button {
    padding: 6px 16px; border: 1px solid #1f77b4; background: #1f77b4;
    color: white; border-radius: 4px; cursor: pointer; font-size: 13px; font-weight: 600;
  }
  .dir-input-row button:disabled { opacity: 0.5; cursor: default; }
  .dir-input-row button:hover:not(:disabled) { background: #1a65a0; }
  .config-error { color: #c62828; font-size: 12px; }
  .dir-help {
    margin-top: 16px; text-align: left; max-width: 400px;
    display: inline-block; font-size: 12px; color: #666;
  }
  .dir-help summary { cursor: pointer; font-weight: 600; }
  .dir-help pre {
    background: #f5f5f5; padding: 8px 12px; border-radius: 4px;
    font-size: 11px; margin: 8px 0;
  }
  .dir-help code {
    background: #f0f0f0; padding: 1px 4px; border-radius: 3px; font-size: 11px;
  }
  .controls { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; margin-bottom: 8px; }
  .ctrl-group { display: flex; flex-direction: column; gap: 3px; position: relative; }
  .ctrl-group label { font-size: 11px; font-weight: 600; color: #666; text-transform: uppercase; letter-spacing: 0.5px; }
  .ctrl-group select, .ctrl-group input {
    padding: 5px 8px; border: 1px solid #ccc; border-radius: 4px;
    font-size: 13px; min-width: 220px; background: white;
  }
  .ctrl-group select { min-width: 100px; }
  .dir-ctrl { margin-left: auto; }
  .dir-display {
    font-size: 11px; color: #888; font-family: monospace;
    max-width: 250px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    padding: 5px 0;
  }
  .rec-search-wrap { display: flex; align-items: center; gap: 4px; }
  .rec-search-wrap input { min-width: 280px; }
  .rec-spinner { font-size: 14px; }
  .rec-dropdown {
    position: absolute; top: 100%; left: 0; right: 0; z-index: 100;
    background: white; border: 1px solid #ccc; border-radius: 0 0 4px 4px;
    max-height: 400px; overflow-y: auto; box-shadow: 0 4px 8px rgba(0,0,0,0.15);
  }
  .rec-header {
    display: flex; justify-content: space-between; align-items: center;
    padding: 5px 10px; background: #f8f9fa; border-bottom: 1px solid #eee;
    font-size: 11px; color: #666;
  }
  .rec-count { font-weight: 600; }
  .rec-pages { display: flex; gap: 2px; }
  .page-btn {
    padding: 1px 8px; border: 1px solid #ccc; border-radius: 3px;
    background: white; cursor: pointer; font-size: 11px;
  }
  .page-btn:hover { background: #eee; }
  .page-btn:disabled { opacity: 0.3; cursor: default; }
  .rec-item {
    display: block; width: 100%; text-align: left; padding: 5px 10px;
    border: none; background: none; cursor: pointer; font-size: 12px;
    font-family: monospace;
  }
  .rec-item:hover { background: #f0f7ff; }
</style>
