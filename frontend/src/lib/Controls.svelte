<script>
  import { onMount, tick } from 'svelte';
  import { api } from './api.js';
  import {
    db, record, leads,
    leadSources, allSources, panels, enabledSources,
    keepPanels, autoPopulate, autoLeads, dataDir, showDiagnosis, overviewMode, flags,
    workspaceMode,
    reviewTarget
  } from './stores.js';

  let dbList = [];
  let newLead = '';
  let panelIdCounter = 0;
  let configLoaded = false;
  let newDataDir = '';
  let configError = '';
  let configLoading = false;

  let recQuery = '';
  let recFilter = '';
  let recResults = [];
  let recTotal = 0;
  let recOpen = false;
  let recLoading = false;
  let recOffset = 0;
  let recTimer;
  let recBlurTimer;
  let recLoadSeq = 0;
  let recStepping = false;
  let recInputEl;
  let recWidthPx = 240;
  let recWidthByDb = {};
  let flagSaving = false;
  const REC_WIDTH_MIN = 240;
  const REC_WIDTH_MAX = 560;
  const REC_WIDTH_PADDING = 30;
  let flagError = '';
  let recordRequestSeq = 0;
  let autoOpen = false;
  let autoMenuEl;
  let handledReviewToken = 0;
  let pendingReview = null;
  let pendingLead = null;
  const LIMIT = 50;

  $: onDbChange($db);
  $: if ($record) onRecordChange();
  $: if ($reviewTarget && $reviewTarget.token !== handledReviewToken) {
    handledReviewToken = $reviewTarget.token;
    openReviewTarget($reviewTarget);
  }

  $: availableLeads = $keepPanels
    ? $leads
    : $leads.filter(l => !$panels.find(p => p.lead === l));
  const AUTO_LEAD_KEYS = ['I', 'II', 'III', 'aVR', 'aVL', 'aVF', 'precordial'];
  $: allAutoLeads = AUTO_LEAD_KEYS.every(key => $autoLeads[key]);
  $: pageStart = recTotal > 0 ? recOffset + 1 : 0;
  $: pageEnd = Math.min(recOffset + LIMIT, recTotal);
  $: recordIndex = recResults.indexOf($record);
  $: canPrev = recResults.length > 0 && (
    recordIndex >= 0
      ? recordIndex > 0 || recOffset > 0
      : recOffset > 0
  );
  $: canNext = recResults.length > 0 && (
    recordIndex >= 0
      ? recordIndex < recResults.length - 1 || recOffset + LIMIT < recTotal
      : true
  );
  $: flagKey = $db && $record ? `${$db}::${$record}` : '';
  $: recordFlagged = !!(flagKey && $flags[flagKey]?.flagged);
  $: recPosition = recordIndex >= 0 ? recOffset + recordIndex + 1 : null;
  $: recPositionLabel = `${recPosition === null ? '—' : recPosition.toLocaleString()} / ${recTotal.toLocaleString()}`;

  onMount(() => { loadFlags(); loadConfig(); });

  async function loadFlags() {
    try {
      const data = await api.flags();
      $flags = data.records || {};
    } catch {
      $flags = {};
    }
  }

  async function loadConfig() {
    try {
      const cfg = await api.config();
      $dataDir = cfg.data_dir;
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
      $dataDir = result.data_dir;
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

  async function onDbChange(dbName) {
    clearTimeout(recTimer);
    clearTimeout(recBlurTimer);
    recTimer = null;
    recBlurTimer = null;
    recWidthPx = dbName ? (recWidthByDb[dbName] || REC_WIDTH_MIN) : REC_WIDTH_MIN;
    recQuery = '';
    recFilter = '';
    recResults = [];
    recTotal = 0;
    recOpen = false;
    recOffset = 0;
    $record = '';
    recordRequestSeq++;
    $leads = [];
    $leadSources = {};
    $panels = [];
    $enabledSources = {};
    newLead = '';

    if (!dbName) return;

    if (pendingReview && pendingReview.db === dbName) {
      const target = pendingReview;
      pendingReview = null;
      recResults = [target.record];
      recTotal = 1;
      recOffset = 0;
      recFilter = '';
      recOpen = false;
      openReviewRecord(target);
      return;
    }

    await loadRecords();
    recOpen = recResults.length > 0;
  }

  async function onRecordChange() {
    if (!$record) return;
    const seq = ++recordRequestSeq;
    if (!$keepPanels) $panels = [];
    const info = await api.leadsInfo($db, $record);
    if (seq !== recordRequestSeq) return;
    $leads = info.leads || [];
    $leadSources = info.lead_sources || {};
    $allSources = info.annotation_sources || [];
    applyAutoPopulate($leads);
    if (pendingLead && pendingLead.db === $db && pendingLead.record === $record) {
      const target = pendingLead;
      pendingLead = null;
      applyReviewLead($leads, target);
    }
  }

  function openReviewTarget(target) {
    if (!target || !target.db || !target.record) return;
    if ($db === target.db) {
      recResults = [target.record];
      recTotal = 1;
      recOffset = 0;
      recFilter = '';
      recOpen = false;
      openReviewRecord(target);
      return;
    }
    pendingReview = target;
    $db = target.db;
  }

  function openReviewRecord(target) {
    recQuery = target.record;
    recOpen = false;
    clearTimeout(recBlurTimer);
    if ($record === target.record) {
      applyReviewLead($leads, target);
    } else {
      pendingLead = target;
      $record = target.record;
    }
    tick().then(showRecordTail);
  }

  function applyReviewLead(available, target) {
    if (!available.length) return;
    let lead = '';
    if (target.lead) {
      lead = findLead(available, target.lead) || '';
    }
    const rawIndex = target.lead_index;
    if (!lead && rawIndex !== null && rawIndex !== undefined && rawIndex !== '') {
      const index = Number(rawIndex);
      if (Number.isInteger(index) && index >= 0 && index < available.length) {
        lead = available[index];
      }
    }
    if (!lead) lead = findLead(available, 'II') || available[0];
    if (!lead) return;
    panelIdCounter++;
    $panels = [{
      id: panelIdCounter,
      lead,
      startSegment: Number(target.segment) || 0,
    }];
  }

  function onKeepPanelsChange(event) {
    $keepPanels = event.currentTarget.checked;
  }

  function onAutoPopulateChange(event) {
    $autoPopulate = event.currentTarget.checked;
    if ($autoPopulate) applyAutoPopulate($leads);
  }

  function onAutoLeadChange(key, checked) {
    $autoLeads = { ...$autoLeads, [key]: checked };
    if ($autoPopulate) applyAutoPopulate($leads);
  }

  function onAllAutoLeadsChange(event) {
    const checked = event.currentTarget.checked;
    $autoLeads = Object.fromEntries(AUTO_LEAD_KEYS.map(key => [key, checked]));
    if ($autoPopulate) applyAutoPopulate($leads);
  }

  function closeAutoMenu(event) {
    if (!autoOpen) return;
    const target = event.target;
    if (target instanceof Element && target.closest('.auto-dropdown')) return;
    autoOpen = false;
  }

  function findLead(available, name) {
    const target = name.toLowerCase();
    return available.find(lead => lead.toLowerCase() === target) || null;
  }

  function applyAutoPopulate(available) {
    if (!$autoPopulate || !available.length) return;
    const selected = [];
    const add = (name) => {
      const found = findLead(available, name);
      if (found) selected.push(found);
    };
    if ($autoLeads.I) add('I');
    if ($autoLeads.II) add('II');
    if ($autoLeads.III) add('III');
    if ($autoLeads.aVR) add('aVR');
    if ($autoLeads.aVL) add('aVL');
    if ($autoLeads.aVF) add('aVF');
    if ($autoLeads.precordial) {
      for (let i = 1; i <= 6; i++) add(`V${i}`);
    }

    const existing = new Set($panels.map(p => p.lead));
    const next = [...$panels];
    for (const lead of selected) {
      if (existing.has(lead)) continue;
      panelIdCounter++;
      next.push({ id: panelIdCounter, lead });
      existing.add(lead);
    }
    $panels = next;
  }

  function onRecInput() {
    clearTimeout(recTimer);
    recOffset = 0;
    recTimer = setTimeout(() => {
      recTimer = null;
      loadRecords(recQuery);
    }, 250);
  }

  async function loadRecords(query = recFilter) {
    if (!$db) return;
    const seq = ++recLoadSeq;
    const q = query.trim();
    recLoading = true;
    try {
      const res = await api.records($db, q, recOffset);
      if (seq !== recLoadSeq) return;
      recFilter = q;
      recResults = res.records;
      recTotal = res.total;
      recOpen = recResults.length > 0;
      updateRecWidth(recResults);
    } finally {
      if (seq === recLoadSeq) recLoading = false;
    }
  }

  function updateRecWidth(names) {
    if (!$db || !names || !names.length) return;
    let longest = 'Search or browse records…';
    for (const name of names) {
      if (name && name.length > longest.length) longest = name;
    }

    let textWidth;
    if (recInputEl) {
      const style = getComputedStyle(recInputEl);
      const ctx = document.createElement('canvas').getContext('2d');
      ctx.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      textWidth = ctx.measureText(longest).width;
    } else {
      textWidth = longest.length * 8;
    }

    const measured = Math.max(
      REC_WIDTH_MIN,
      Math.min(REC_WIDTH_MAX, Math.ceil(textWidth) + REC_WIDTH_PADDING)
    );
    const cached = recWidthByDb[$db] || 0;
    if (measured > cached) {
      recWidthByDb = { ...recWidthByDb, [$db]: measured };
      recWidthPx = measured;
    }
  }

  function onRecFocus() {
    clearTimeout(recBlurTimer);
    if (recResults.length) {
      recOpen = true;
    } else {
      loadRecords();
    }
    if ($record && recQuery === $record) showRecordTail();
  }

  function onRecBlur() {
    clearTimeout(recBlurTimer);
    recBlurTimer = setTimeout(() => { recOpen = false; }, 200);
  }

  async function stepRecord(delta) {
    if (!$db || recStepping) return;
    recStepping = true;
    try {
      if (recTimer) {
        clearTimeout(recTimer);
        recTimer = null;
        recOffset = 0;
        await loadRecords(recQuery);
      }
      if (!recResults.length) await loadRecords();
      if (!recResults.length) return;
      const current = recResults.indexOf($record);
      if (current === -1) {
        if (delta > 0) {
          quickSelectRecord(recResults[0]);
        } else if (recOffset > 0) {
          recOffset = Math.max(0, recOffset - LIMIT);
          await loadRecords();
          if (recResults.length) quickSelectRecord(recResults[recResults.length - 1]);
        }
        return;
      }
      const next = current + delta;
      if (next < 0) {
        if (recOffset <= 0) return;
        recOffset = Math.max(0, recOffset - LIMIT);
        await loadRecords();
        if (recResults.length) quickSelectRecord(recResults[recResults.length - 1]);
      } else if (next >= recResults.length) {
        if (recOffset + LIMIT >= recTotal) return;
        recOffset += LIMIT;
        await loadRecords();
        if (recResults.length) quickSelectRecord(recResults[0]);
      } else {
        quickSelectRecord(recResults[next]);
      }
    } finally {
      recStepping = false;
    }
  }

  function selectRecord(r) {
    $record = r;
    recQuery = r;
    recOpen = false;
    clearTimeout(recBlurTimer);
    tick().then(showRecordTail);
  }

  function showRecordTail() {
    if (!recInputEl) return;
    const end = recInputEl.value.length;
    recInputEl.setSelectionRange(end, end);
    recInputEl.scrollLeft = recInputEl.scrollWidth;
  }

  function displayName(name) {
    return name.length > 60 ? '…' + name.slice(-59) : name;
  }

  async function toggleFlag() {
    if (!$db || !$record || flagSaving) return;
    const dbName = $db;
    const recordName = $record;
    const key = flagKey;
    const next = !recordFlagged;
    flagSaving = true;
    flagError = '';
    try {
      const result = await api.setFlag(dbName, recordName, next);
      const updated = { ...$flags };
      if (next) {
        updated[key] = {
          db: dbName,
          record: recordName,
          flagged: true,
          updated_at: result.updated_at || new Date().toISOString(),
        };
      } else {
        delete updated[key];
      }
      $flags = updated;
    } catch (e) {
      flagError = String(e.message || e);
    }
    flagSaving = false;
  }

  function quickSelectRecord(r) {
    // ◀/▶ stepping always starts with a fresh lead layout. Keeping a full
    // panel set across rapid steps would reload every lead for every record.
    $panels = [];
    selectRecord(r);
  }

  function prevPage() {
    recOffset = Math.max(0, recOffset - LIMIT);
    loadRecords();
  }

  function nextPage() {
    recOffset += LIMIT;
    loadRecords();
  }

  function addPanel() {
    if (!newLead) return;
    panelIdCounter++;
    $panels = [...$panels, { id: panelIdCounter, lead: newLead }];
    newLead = '';
  }
</script>

<svelte:window on:click={closeAutoMenu} />

{#if !configLoaded}
  <div class="loading-msg">Loading configuration…</div>
{:else if dbList.length === 0}
  <div class="no-data">
    <div class="no-data-icon">📂</div>
    <h3>No ECG datasets found</h3>
    <p class="no-data-dir">Current folder: <code>{$dataDir || '(not set)'}</code></p>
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
    <div class="ctrl-group db-ctrl">
      <label for="db-select">Database</label>
      <select id="db-select" bind:value={$db}>
        <option value="">— Select —</option>
        {#each dbList as d}
          <option value={d.name}>{d.name}{d.record_count > 0 ? '  (' + d.record_count.toLocaleString() + ' records)' : ''}</option>
        {/each}
      </select>
    </div>

    <div class="ctrl-group record-ctrl">
      <label for="rec-search">Record
        <span class="rec-position" title="Position in the current record list">{recPositionLabel}</span>
      </label>
      <div class="rec-search-wrap">
        <button class="rec-step" on:click={() => stepRecord(-1)} disabled={!canPrev}
          title="Previous record" aria-label="Previous record">◀</button>
        <input id="rec-search" type="text" placeholder="Search or browse records…"
          bind:this={recInputEl} bind:value={recQuery} title={recQuery}
          style="max-width:{recWidthPx}px"
          on:input={onRecInput}
          on:blur={onRecBlur}
          on:focus={onRecFocus}>
        <button class="rec-step" on:click={() => stepRecord(1)} disabled={!canNext}
          title="Next record" aria-label="Next record">▶</button>
        {#if recLoading}
          <span class="rec-spinner">⌛</span>
        {/if}
      </div>
      {#if recOpen}
        <div class="rec-dropdown">
          <div class="rec-header">
            <span class="rec-count">{pageStart}–{pageEnd} of {recTotal.toLocaleString()}</span>
            <div class="rec-pages">
              <button class="page-btn" on:mousedown={(e) => e.preventDefault()}
                on:click={prevPage} disabled={recOffset <= 0}>◀</button>
              <button class="page-btn" on:mousedown={(e) => e.preventDefault()}
                on:click={nextPage} disabled={recOffset + LIMIT >= recTotal}>▶</button>
            </div>
          </div>
          {#each recResults as r}
            <button class="rec-item" class:flagged={!!$flags[`${$db}::${r}`]} title={r}
              on:mousedown={(e) => { e.preventDefault(); selectRecord(r); }}>
              {#if $flags[`${$db}::${r}`]}<span class="rec-flag-mark">⚑</span>{/if}{displayName(r)}
            </button>
          {/each}
        </div>
      {/if}
    </div>

    <div class="ctrl-group lead-ctrl">
      <label for="add-lead-select">Add Lead</label>
      <select id="add-lead-select" bind:value={newLead} on:change={addPanel}>
        <option value="">— Select —</option>
        {#each availableLeads as l}
          <option value={l}>{l}</option>
        {/each}
      </select>
    </div>

    <div class="ctrl-group auto-dropdown auto-ctrl">
      <span class="ctrl-label">Auto-populate</span>
      <button type="button" class="auto-summary" class:active={$autoPopulate}
        on:click={() => autoOpen = !autoOpen} aria-expanded={autoOpen}>
        <span>{$autoPopulate ? 'On' : 'Off'}</span>
        <span class="auto-caret">▾</span>
      </button>
      {#if autoOpen}
        <div class="auto-menu" bind:this={autoMenuEl}>
          <label class="toggle auto-enable">
            <input type="checkbox" checked={$autoPopulate} on:change={onAutoPopulateChange}>
            Enable auto-populate
          </label>
          <div class="menu-sep"></div>
          <label class="lead-check lead-all">
            <input type="checkbox" checked={allAutoLeads} on:change={onAllAutoLeadsChange}>
            All
          </label>
          <div class="lead-checks">
            {#each [['I', 'I'], ['II', 'II'], ['III', 'III'], ['aVR', 'aVR'], ['aVL', 'aVL'], ['aVF', 'aVF'], ['precordial', 'V1–V6']] as [key, label]}
              <label class="lead-check">
                <input type="checkbox" checked={$autoLeads[key]}
                  on:change={(e) => onAutoLeadChange(key, e.currentTarget.checked)}>
                {label}
              </label>
            {/each}
          </div>
        </div>
      {/if}
    </div>

    <div class="ctrl-group perf-ctrl">
      <span class="ctrl-label">Performance</span>
      <label class="toggle" title="Static, downsampled, annotation-free charts. Disables zoom and hover, and avoids creating WebGL contexts while you scan many leads.">
        <input type="checkbox" bind:checked={$overviewMode}>
        Fast overview
      </label>
    </div>

    <div class="ctrl-group compare-ctrl nav-ctrl">
      <span class="ctrl-label">Record navigation</span>
      <label class="toggle" title="Keep existing lead panels when a record is selected from the list. Quick ◀/▶ steps always start with a fresh lead layout.">
        <input type="checkbox" checked={$keepPanels} on:change={onKeepPanelsChange}>
        Keep leads across record changes
      </label>
    </div>

    <div class="ctrl-group diag-ctrl">
      <span class="ctrl-label">Diagnosis</span>
      <label class="toggle" title="Show or hide the diagnosis panel">
        <input type="checkbox" bind:checked={$showDiagnosis}>
        Show diagnosis
      </label>
    </div>

    {#if $workspaceMode === 'validation'}
      <div class="ctrl-group flag-ctrl">
        <span class="ctrl-label">Record flag</span>
        <div class="flag-row">
          <button class="flag-btn" class:active={recordFlagged} on:click={toggleFlag}
            disabled={!$record || flagSaving}
            title={recordFlagged ? 'Clear the flag on this record' : 'Flag this record for exclusion review'}>
            <span class="flag-icon">⚑</span>{recordFlagged ? 'FLAGGED' : 'Flag'}
          </button>
          <a class="flag-export" href="/api/flags/export" download title="Download all flags as JSON">JSON</a>
          <a class="flag-export" href="/api/flags/export?format=csv" download title="Download all flags as CSV">CSV</a>
        </div>
        {#if flagError}<span class="flag-error">{flagError}</span>{/if}
      </div>
    {/if}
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
  .controls {
    display: grid;
    grid-template-columns:
      minmax(170px, 1.1fr) minmax(320px, 1.8fr)
      minmax(120px, 0.7fr) minmax(140px, 0.8fr);
    grid-template-areas:
      "db record lead auto"
      "perf nav diag flag";
    gap: 10px 16px;
    align-items: start;
    margin-bottom: 8px;
  }
  .db-ctrl { grid-area: db; }
  .record-ctrl { grid-area: record; min-width: 0; }
  .lead-ctrl { grid-area: lead; }
  .auto-ctrl { grid-area: auto; }
  .perf-ctrl { grid-area: perf; }
  .nav-ctrl { grid-area: nav; }
  .diag-ctrl { grid-area: diag; }
  .flag-ctrl { grid-area: flag; }
  .ctrl-group { display: flex; flex-direction: column; gap: 3px; position: relative; min-width: 0; }
  .ctrl-group label, .ctrl-group .ctrl-label { font-size: 11px; font-weight: 600; color: #666; text-transform: uppercase; letter-spacing: 0.5px; }
  .ctrl-group select, .ctrl-group input:not([type="checkbox"]) {
    padding: 5px 8px; border: 1px solid #ccc; border-radius: 4px;
    font-size: 13px; min-width: 0; width: 100%; background: white;
  }
  .ctrl-group input[type="checkbox"] {
    min-width: 0; width: auto; padding: 0; margin: 0;
    border: none; background: transparent; accent-color: #1f77b4;
  }
  .ctrl-group select { min-width: 0; }
  .rec-search-wrap { display: flex; align-items: center; gap: 4px; min-width: 0; }
  .ctrl-group .rec-search-wrap input {
    flex: 1 1 auto; min-width: 120px; width: 100%;
  }
  @media (max-width: 1100px) {
    .controls {
      grid-template-columns: minmax(160px, 1fr) minmax(280px, 1.6fr);
      grid-template-areas:
        "db record"
        "lead auto"
        "perf nav"
        "diag flag";
    }
  }
  @media (max-width: 720px) {
    .controls {
      grid-template-columns: minmax(0, 1fr);
      grid-template-areas:
        "db"
        "record"
        "lead"
        "auto"
        "perf"
        "nav"
        "diag"
        "flag";
    }
  }
  .rec-position {
    margin-left: 6px;
    font-weight: 500;
    color: #888;
    letter-spacing: 0;
    text-transform: none;
  }
  .rec-step {
    padding: 5px 8px; border: 1px solid #ccc; border-radius: 4px;
    background: white; color: #333; cursor: pointer; font-size: 12px;
    line-height: 1.2;
  }
  .rec-step:hover:not(:disabled) { background: #eef6ff; border-color: #1f77b4; }
  .rec-step:disabled { opacity: 0.35; cursor: default; }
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
    display: block; width: 100%; text-align: left; border: none; background: white;
    padding: 5px 10px; font-size: 11px; font-family: monospace; cursor: pointer;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .rec-item:hover { background: #eef6ff; }
  .rec-item.flagged { background: #fff6f5; }
  .rec-item.flagged:hover { background: #fdecea; }
  .rec-flag-mark { color: #c62828; margin-right: 4px; }
  .flag-row { display: flex; align-items: center; gap: 6px; }
  .flag-btn {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 5px 10px; border: 1px solid #ccc; border-radius: 4px;
    background: white; color: #333; font-size: 13px; cursor: pointer;
  }
  .flag-btn:hover:not(:disabled) { background: #fff5f5; border-color: #c62828; }
  .flag-btn.active { background: #fdecea; border-color: #c62828; color: #c62828; font-weight: 600; }
  .flag-btn:disabled { opacity: 0.5; cursor: default; }
  .flag-icon { font-size: 14px; line-height: 1; }
  .flag-export { font-size: 11px; color: #1f77b4; text-decoration: none; }
  .flag-export:hover { text-decoration: underline; }
  .flag-error { color: #c62828; font-size: 11px; }
  .toggle, .lead-check {
    display: inline-flex; align-items: center; gap: 4px;
    font-size: 12px; color: #444; white-space: nowrap;
  }
  .compare-ctrl .toggle { padding: 5px 0; }
  .auto-dropdown { position: relative; }
  .auto-summary {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    min-width: 92px; padding: 5px 8px; border: 1px solid #ccc; border-radius: 4px;
    background: white; color: #333; font-size: 13px; cursor: pointer;
  }
  .auto-summary.active { border-color: #1f77b4; background: #f0f7ff; color: #1f77b4; }
  .auto-caret { font-size: 10px; color: #777; }
  .auto-menu {
    position: absolute; top: 100%; left: 0; z-index: 200;
    margin-top: 3px; padding: 9px; min-width: 250px;
    background: white; border: 1px solid #ccc; border-radius: 4px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.15);
  }
  .auto-enable { padding-bottom: 6px; font-weight: 600; }
  .menu-sep { border-top: 1px solid #eee; margin: 4px 0 7px; }
  .lead-all { display: flex; padding-bottom: 5px; font-weight: 600; }
  .lead-checks {
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 6px 10px;
  }
  .lead-check { font-size: 11px; }
  .lead-check input, .toggle input { margin: 0; }
</style>
