<script>
  import { onMount, onDestroy } from 'svelte';
  import { api } from './api.js';
  import { db, record, reviewTarget } from './stores.js';

  const LIMIT = 50;

  let configured = null;
  let loading = false;
  let error = '';
  let rows = [];
  let total = 0;
  let offset = 0;
  let stats = {};
  let facets = { datasets: [], flags: [] };
  let dbFilter = '';
  let flagFilter = '';
  let priorityOnly = true;
  let hideReviewed = true;
  let query = '';
  let open = true;
  let loadSeq = 0;
  let queryTimer;
  let reviewToken = 0;

  $: currentKey = $db && $record ? `${$db}::${$record}` : '';
  $: currentIndex = rows.findIndex(row => `${row.db}::${row.record}` === currentKey);
  $: canPrev = rows.length > 0 && (currentIndex > 0 || offset > 0);
  $: canNext = rows.length > 0 && (
    currentIndex >= 0
      ? currentIndex < rows.length - 1 || offset + LIMIT < total
      : true
  );
  $: priorityTotal = stats.priority_total || 0;
  $: priorityDone = stats.priority_done || 0;
  $: progressPct = priorityTotal > 0
    ? Math.min(100, Math.round((priorityDone / priorityTotal) * 100))
    : 0;

  onMount(loadQueue);

  onDestroy(() => clearTimeout(queryTimer));

  async function loadQueue() {
    const seq = ++loadSeq;
    loading = true;
    error = '';
    try {
      const data = await api.review({
        db: dbFilter,
        flag: flagFilter,
        q: query,
        priority: priorityOnly ? '1' : '',
        status: hideReviewed ? 'unreviewed' : '',
        limit: LIMIT,
        offset,
      });
      if (seq !== loadSeq) return;
      configured = data.configured;
      rows = data.rows || [];
      total = data.total || 0;
      stats = data.stats || {};
      facets = data.facets || { datasets: [], flags: [] };
      if (configured && rows.length === 0 && total > 0 && offset >= total) {
        offset = Math.max(0, Math.floor((total - 1) / LIMIT) * LIMIT);
        await loadQueue();
      }
    } catch (e) {
      if (seq !== loadSeq) return;
      configured = false;
      error = String(e.message || e);
    } finally {
      if (seq === loadSeq) loading = false;
    }
  }

  function resetAndLoad() {
    offset = 0;
    loadQueue();
  }

  function onQueryInput() {
    clearTimeout(queryTimer);
    queryTimer = setTimeout(resetAndLoad, 250);
  }

  function openRow(row) {
    reviewToken += 1;
    $reviewTarget = {
      db: row.db,
      record: row.record,
      lead: row.lead,
      lead_index: row.lead_index,
      token: reviewToken,
    };
  }

  async function step(delta) {
    if (!rows.length) return;
    let index = currentIndex;
    if (index < 0) index = delta > 0 ? -1 : rows.length;
    const target = index + delta;
    if (target >= 0 && target < rows.length) {
      openRow(rows[target]);
      return;
    }
    if (target >= rows.length && offset + LIMIT < total) {
      offset += LIMIT;
      await loadQueue();
      if (rows.length) openRow(rows[0]);
      return;
    }
    if (target < 0 && offset > 0) {
      offset = Math.max(0, offset - LIMIT);
      await loadQueue();
      if (rows.length) openRow(rows[rows.length - 1]);
    }
  }

  function applyLocalStatus(status) {
    const value = status === 'pending' ? '' : status;
    rows = rows.map(row => (
      `${row.db}::${row.record}` === currentKey
        ? { ...row, review_status: value, reviewed: value === 'reviewed', skipped: value === 'skipped' }
        : row
    ));
  }

  async function markCurrent(status, advance) {
    const dbName = $db;
    const recordName = $record;
    if (!dbName || !recordName) return;
    try {
      await api.setReviewStatus(dbName, recordName, status);
      applyLocalStatus(status);
      const response = await api.reviewStats();
      if (response.configured) stats = response.stats;
      if (advance) await step(1);
    } catch (e) {
      error = String(e.message || e);
    }
  }

  function markAndStep(status) {
    markCurrent(status, true);
  }

  function onKeydown(event) {
    if (!open || !configured) return;
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    const tag = (event.target?.tagName || '').toLowerCase();
    if (['input', 'select', 'textarea'].includes(tag)) return;
    const key = event.key.toLowerCase();
    if (key === 'n') {
      event.preventDefault();
      step(1);
    } else if (key === 'p') {
      event.preventDefault();
      step(-1);
    } else if (key === 'r') {
      event.preventDefault();
      markAndStep('reviewed');
    } else if (key === 'x') {
      event.preventDefault();
      markAndStep('skipped');
    }
  }

  function shortRecord(name) {
    if (!name) return '';
    return name.length > 78 ? '…' + name.slice(-77) : name;
  }

  function metric(value) {
    if (value === '' || value === null || value === undefined) return '';
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(2) : String(value);
  }
</script>

<svelte:window on:keydown={onKeydown} />

{#if configured}
  <section class="review-card" aria-label="Review queue">
    <div class="review-head">
      <button class="review-title" on:click={() => open = !open} aria-expanded={open}>
        <span class="caret">{open ? '▾' : '▸'}</span>
        <span>Review queue</span>
        <span class="review-count">{total.toLocaleString()} matching</span>
      </button>
      <div class="review-progress" title="Priority records reviewed or skipped">
        <span class="progress-label">{priorityDone.toLocaleString()} / {priorityTotal.toLocaleString()} priority done</span>
        <div class="progress-track"><div class="progress-bar" style="width:{progressPct}%"></div></div>
      </div>
      <a class="review-export" href="/api/review/export" download title="Download reviewed/skipped state as CSV">Export status</a>
    </div>

    {#if open}
      <div class="review-filters">
        <label>
          <span>Dataset</span>
          <select bind:value={dbFilter} on:change={resetAndLoad}>
            <option value="">All datasets</option>
            {#each facets.datasets as item}
              <option value={item.name}>{item.name} ({item.count.toLocaleString()})</option>
            {/each}
          </select>
        </label>
        <label>
          <span>Flag</span>
          <select bind:value={flagFilter} on:change={resetAndLoad}>
            <option value="">All flags</option>
            {#each facets.flags as item}
              <option value={item.name}>{item.name} ({item.count.toLocaleString()})</option>
            {/each}
          </select>
        </label>
        <label class="review-search">
          <span>Search</span>
          <input type="text" bind:value={query} on:input={onQueryInput}
            placeholder="record, db or flag…">
        </label>
        <label class="review-toggle" title="Only include structural/high-confidence flags">
          <input type="checkbox" bind:checked={priorityOnly} on:change={resetAndLoad}>
          Priority only
        </label>
        <label class="review-toggle" title="Hide records already marked reviewed or skipped">
          <input type="checkbox" bind:checked={hideReviewed} on:change={resetAndLoad}>
          Hide done
        </label>
        {#if loading}<span class="review-spinner">⌛</span>{/if}
      </div>

      {#if error}<div class="review-error">{error}</div>{/if}

      <div class="review-list">
        {#each rows as row (row.db + '::' + row.record)}
          <button class="review-item"
            class:current={`${row.db}::${row.record}` === currentKey}
            class:done={!!row.review_status}
            on:click={() => openRow(row)}
            title={`${row.db}/${row.record}`}>
            <span class="review-db">{row.db}</span>
            <span class="review-rec">{shortRecord(row.record)}</span>
            <span class="review-flags">
              {#each row.flag_list as item}<span class="flag-chip">{item}</span>{/each}
            </span>
            <span class="review-metrics">
              {#if row.max_p2p !== ''}<span>P2P {metric(row.max_p2p)}</span>{/if}
              {#if row.lead}<span>lead {row.lead}</span>{/if}
            </span>
            {#if row.review_status}
              <span class="review-state">{row.review_status}</span>
            {/if}
          </button>
        {/each}
        {#if !rows.length && !loading}
          <div class="review-empty">No records match these filters.</div>
        {/if}
      </div>

      <div class="review-foot">
        <button class="review-step" on:click={() => step(-1)} disabled={!canPrev}>◀ Previous</button>
        <span class="review-range">
          {total === 0 ? '0' : (offset + 1).toLocaleString()}–{Math.min(offset + LIMIT, total).toLocaleString()} of {total.toLocaleString()}
        </span>
        <button class="review-step" on:click={() => step(1)} disabled={!canNext}>Next ▶</button>
        <span class="review-sep"></span>
        <button class="review-action reviewed" on:click={() => markAndStep('reviewed')}
          disabled={!currentKey}>✓ Reviewed + next</button>
        <button class="review-action" on:click={() => markAndStep('skipped')}
          disabled={!currentKey}>Skip + next</button>
        <span class="review-hint">n / p next · r reviewed · x skip</span>
      </div>
    {/if}
  </section>
{/if}

<style>
  .review-card {
    background: white; border-radius: 8px; margin-bottom: 12px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1); overflow: hidden;
  }
  .review-head {
    display: flex; align-items: center; gap: 14px;
    padding: 8px 12px; background: #f8f9fa; border-bottom: 1px solid #eee;
  }
  .review-title {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 0; border: none; background: transparent; cursor: pointer;
    font-size: 13px; font-weight: 700; color: #1a1a2e;
  }
  .caret { color: #777; font-size: 11px; }
  .review-count {
    font-size: 11px; font-weight: 500; color: #888;
    padding-left: 2px; letter-spacing: 0;
  }
  .review-progress { display: flex; align-items: center; gap: 8px; margin-left: auto; min-width: 240px; }
  .progress-label { font-size: 11px; color: #666; white-space: nowrap; }
  .progress-track {
    flex: 1 1 auto; height: 6px; background: #e6e6e6; border-radius: 3px; overflow: hidden;
  }
  .progress-bar { height: 100%; background: #1f77b4; transition: width 0.2s ease; }
  .review-export { font-size: 11px; color: #1f77b4; text-decoration: none; }
  .review-export:hover { text-decoration: underline; }
  .review-filters {
    display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px;
    padding: 9px 12px; border-bottom: 1px solid #eee;
  }
  .review-filters label { display: flex; flex-direction: column; gap: 2px; }
  .review-filters label > span {
    font-size: 10px; font-weight: 600; color: #666;
    text-transform: uppercase; letter-spacing: 0.5px;
  }
  .review-filters select, .review-filters input[type="text"] {
    padding: 4px 7px; border: 1px solid #ccc; border-radius: 4px;
    font-size: 12px; background: white;
  }
  .review-filters select { min-width: 140px; max-width: 230px; }
  .review-search input { min-width: 180px; }
  .review-filters .review-toggle {
    flex-direction: row; align-items: center; gap: 4px;
    font-size: 12px; color: #444; padding-bottom: 5px;
  }
  .review-toggle input { accent-color: #1f77b4; }
  .review-spinner { font-size: 13px; padding-bottom: 5px; }
  .review-error { color: #c62828; font-size: 12px; padding: 6px 12px; }
  .review-list { max-height: 320px; overflow-y: auto; }
  .review-item {
    display: grid;
    grid-template-columns: 110px minmax(180px, 1fr) minmax(150px, auto) auto auto;
    align-items: center; gap: 10px; width: 100%;
    padding: 4px 12px; border: none; border-bottom: 1px solid #f2f2f2;
    background: white; text-align: left; cursor: pointer;
    font-size: 11px; font-family: inherit;
  }
  .review-item:hover { background: #eef6ff; }
  .review-item.current { background: #e3f0ff; box-shadow: inset 3px 0 0 #1f77b4; }
  .review-item.done { color: #999; }
  .review-item.done .review-rec { text-decoration: line-through; }
  .review-db {
    font-family: monospace; font-size: 10px; color: #1f77b4;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .review-rec {
    font-family: monospace; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .review-flags { display: flex; flex-wrap: wrap; gap: 3px; }
  .flag-chip {
    padding: 0 5px; border-radius: 8px; background: #fdecea;
    color: #c62828; font-size: 9px; line-height: 15px; white-space: nowrap;
  }
  .review-metrics { display: flex; gap: 8px; color: #777; white-space: nowrap; }
  .review-state {
    padding: 0 6px; border-radius: 8px; background: #e8f5e9;
    color: #2e7d32; font-size: 9px; line-height: 15px; white-space: nowrap;
  }
  .review-empty { padding: 18px 12px; text-align: center; color: #999; font-size: 12px; }
  .review-foot {
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    padding: 7px 12px; background: #fafafa; border-top: 1px solid #eee;
  }
  .review-step, .review-action {
    padding: 4px 9px; border: 1px solid #ccc; border-radius: 4px;
    background: white; color: #333; font-size: 12px; cursor: pointer;
  }
  .review-step:hover:not(:disabled), .review-action:hover:not(:disabled) {
    background: #eef6ff; border-color: #1f77b4;
  }
  .review-step:disabled, .review-action:disabled { opacity: 0.35; cursor: default; }
  .review-action.reviewed { border-color: #2e7d32; color: #2e7d32; }
  .review-action.reviewed:hover:not(:disabled) { background: #e8f5e9; border-color: #2e7d32; }
  .review-range { font-size: 11px; color: #777; }
  .review-sep { width: 1px; height: 18px; background: #ddd; margin: 0 2px; }
  .review-hint { margin-left: auto; font-size: 10px; color: #999; }
  @media (max-width: 900px) {
    .review-item { grid-template-columns: 90px minmax(140px, 1fr) auto; }
    .review-flags, .review-metrics { display: none; }
    .review-progress { min-width: 160px; }
  }
</style>
