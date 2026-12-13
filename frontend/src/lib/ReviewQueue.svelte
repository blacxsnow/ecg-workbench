<script>
  import { onMount, onDestroy, tick } from 'svelte';
  import { api } from './api.js';
  import {
    db, record, reviewTarget, panels, leads, activeQueue, queueAvailable,
    flags, showDiagnosis, overviewMode, linkedPanels,
  } from './stores.js';

  const LIMIT = 50;

  let configured = null;
  let loading = false;
  let busy = false;
  let error = '';
  let rows = [];
  let total = 0;
  let offset = 0;
  let stats = {};
  let leadStats = {};
  let facets = { datasets: [], flags: [] };
  let dbFilter = '';
  let flagFilter = '';
  let leadStatus = '';
  let special = '';
  let priorityOnly = true;
  let hideReviewed = true;
  let query = '';
  let open = true;
  let loadSeq = 0;
  let queryTimer;
  let reviewToken = 0;
  let validationMessage = '';
  let validationOk = true;
  let listEl;
  let decisionsPath = '';
  let queues = [];
  let queueId = '';
  let queueLabel = '';
  let queueCreated = '';
  let queueTotal = 0;
  let noteDraft = '';
  let noteStatus = '';
  let noteFor = '';
  let switching = false;
  let flagSaving = false;
  let flagError = '';

  function queueName(label) {
    return String(label || '').replace(/\s*·\s*[\d,]+\s*$/, '').trim();
  }

  function publishActiveQueue() {
    $activeQueue = {
      id: queueId,
      label: queueLabel || queueId,
      count: Number(queueTotal || total || 0),
    };
  }

  function rowKey(row) {
    return `${row.db}::${row.record}::${row.review_segment ?? 0}::${row.lead || ''}`;
  }

  $: targetKey = $reviewTarget
    ? `${$reviewTarget.db}::${$reviewTarget.record}::${$reviewTarget.segment ?? 0}::${$reviewTarget.lead || ''}`
    : '';
  $: recordCandidates = rows.filter(
    row => `${row.db}::${row.record}` === `${$db}::${$record}`
  );
  $: currentRow = recordCandidates.find(row => rowKey(row) === targetKey) || recordCandidates[0];
  $: currentKey = currentRow ? rowKey(currentRow) : (targetKey || ($db && $record ? `${$db}::${$record}` : ''));
  $: currentFlagKey = currentRow ? `${currentRow.db}::${currentRow.record}` : '';
  $: currentFlagged = !!(currentFlagKey && $flags[currentFlagKey]?.flagged);
  $: activeLead = $panels[0]?.lead || currentRow?.lead || '';
  $: activeLeadIndex = (() => {
    if (!activeLead) return currentRow?.lead_index ?? null;
    const index = $leads.findIndex(name => name.toLowerCase() === activeLead.toLowerCase());
    return index >= 0 ? index : (currentRow?.lead_index ?? null);
  })();
  $: currentIndex = rows.findIndex(row => rowKey(row) === currentKey);
  $: if (currentRow && currentKey !== noteFor) {
    noteFor = currentKey;
    noteDraft = currentRow.note || '';
    noteStatus = '';
  }
  $: canPrev = rows.length > 0 && (currentIndex > 0 || offset > 0);
  $: canNext = rows.length > 0 && (
    currentIndex >= 0
      ? currentIndex < rows.length - 1 || offset + LIMIT < total
      : true
  );
  $: activeDecision = currentRow?.lead_decision || '';
  $: activeConfirmed = !!currentRow?.lead_confirmed;
  $: activeAugmented = !!currentRow?.lead_augmented;
  $: needsConfirm = activeDecision === 'exclude' && !activeConfirmed;
  $: augmentable = (() => {
    const leadName = (activeLead || '').toUpperCase();
    if (!['III', 'AVR', 'AVL', 'AVF'].includes(leadName)) return false;
    const available = $leads.map(name => name.toUpperCase());
    if (!['I', 'II'].every(name => available.includes(name))) return false;
    const flagged = (currentRow?.flagged_leads || []).map(name => name.toUpperCase());
    return !['I', 'II'].some(name => flagged.includes(name));
  })();
  $: progressDone = priorityOnly
    ? (leadStats.priority_decided || 0)
    : (leadStats.decided || 0);
  $: progressTotal = priorityOnly
    ? (leadStats.priority_total || 0)
    : (leadStats.total || 0);
  $: progressPct = progressTotal > 0
    ? Math.min(100, Math.round((progressDone / progressTotal) * 100))
    : 0;

  $: if (currentKey) {
    tick().then(scrollCurrentIntoView);
  }

  function scrollCurrentIntoView() {
    if (!listEl) return;
    const row = listEl.querySelector('.review-item.current');
    if (!row) return;
    const listRect = listEl.getBoundingClientRect();
    const rowRect = row.getBoundingClientRect();
    const margin = 4;
    if (rowRect.top < listRect.top + margin) {
      listEl.scrollTop -= (listRect.top + margin) - rowRect.top;
    } else if (rowRect.bottom > listRect.bottom - margin) {
      listEl.scrollTop += rowRect.bottom - (listRect.bottom - margin);
    }
  }

  onMount(async () => {
    await loadQueues();
    await loadQueue();
  });

  onDestroy(() => clearTimeout(queryTimer));

  async function loadQueues() {
    try {
      const data = await api.reviewQueues();
      queues = data.queues || [];
      $queueAvailable = queues.length > 0;
      if (!queueId) queueId = data.active_id || queues[0]?.id || '';
      const active = queues.find(item => item.id === queueId) || queues[0];
      if (active) {
        queueLabel = active.label || active.id;
        queueTotal = Number(active.count || 0);
        publishActiveQueue();
      }
    } catch (e) {
      queues = [];
      $queueAvailable = false;
    }
  }

  async function onQueueChange(event) {
    const id = event.target.value;
    if (!id || id === queueId || switching) return;

    const previous = {
      id: queueId,
      label: queueLabel,
      total: queueTotal,
    };
    const selected = queues.find(item => item.id === id);

    switching = true;
    busy = true;
    error = '';

    // Update the selector, heading and header count immediately. Switching a
    // large queue can take a moment, and the old queue's label must not remain
    // beside the new selection.
    queueId = id;
    queueLabel = selected?.label || id;
    queueTotal = Number(selected?.count || 0);
    offset = 0;
    rows = [];
    total = 0;
    dbFilter = '';
    flagFilter = '';
    leadStatus = '';
    special = '';
    query = '';
    clearTimeout(queryTimer);
    publishActiveQueue();

    try {
      try {
        await api.setReviewQueue(id);
      } catch (e) {
        queueId = previous.id;
        queueLabel = previous.label;
        queueTotal = previous.total;
        publishActiveQueue();
        error = String(e.message || e);
        await loadQueue();
        return;
      }
      await loadQueue();
    } finally {
      switching = false;
      busy = false;
    }
  }

  async function saveNote() {
    if (!currentRow || !queueId || busy) return;
    noteStatus = 'saving…';
    try {
      const data = await api.setReviewNote({
        queue_id: queueId,
        db: currentRow.db,
        record: currentRow.record,
        lead: currentRow.lead || '',
        note: noteDraft,
      });
      noteStatus = 'saved';
      rows = rows.map(row => (
        rowKey(row) === currentKey ? {...row, note: data.note} : row
      ));
    } catch (e) {
      noteStatus = 'save failed';
    }
  }

  function noteKeydown(event) {
    if (event.key === 'Enter') {
      event.preventDefault();
      event.target.blur();
    }
  }

  async function toggleFlag() {
    if (!currentRow || flagSaving) return;
    const dbName = currentRow.db;
    const recordName = currentRow.record;
    const key = `${dbName}::${recordName}`;
    const next = !currentFlagged;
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
    } finally {
      flagSaving = false;
    }
  }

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
        leadStatus,
        special,
        limit: LIMIT,
        offset,
      });
      if (seq !== loadSeq) return;
      configured = data.configured;
      rows = data.rows || [];
      total = data.total || 0;
      stats = data.stats || {};
      leadStats = data.lead_stats || {};
      decisionsPath = data.lead_decisions_path || decisionsPath;
      queueId = data.queue_id || queueId;
      queueLabel = data.queue_label || queueLabel;
      queueCreated = data.queue_created || queueCreated;
      queueTotal = data.queue_total || total;
      facets = data.facets || { datasets: [], flags: [] };
      publishActiveQueue();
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
    validationMessage = '';
    validationOk = true;
    $reviewTarget = {
      db: row.db,
      record: row.record,
      lead: row.lead,
      lead_index: row.lead_index,
      segment: row.review_segment ?? 0,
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

  function applyLocalDecision(decision, confirmed, entry) {
    const value = decision === 'pending' ? '' : decision;
    rows = rows.map(row => (
      rowKey(row) === currentKey
        ? {
            ...row,
            lead_decision: value,
            lead_confirmed: decision === 'pending' ? false : !!confirmed,
            lead_augmented: decision === 'pending' ? false : !!entry.augmented,
            lead_augment_reason: entry.augment_reason || '',
            lead_auto_status: entry.auto_status || '',
            lead_auto_detail: entry.auto_detail || '',
            review_status: decision === 'pending' || (decision === 'exclude' && !confirmed)
              ? ''
              : 'reviewed',
          }
        : row
    ));
  }

  async function markLead(decision, confirm = false) {
    if (busy) return;
    const dbName = $db;
    const recordName = $record;
    if (!dbName || !recordName || !activeLead) return;
    busy = true;
    error = '';
    try {
      const response = await api.setLeadDecision({
        db: dbName,
        record: recordName,
        lead: activeLead,
        lead_index: activeLeadIndex,
        segment: currentRow?.review_segment ?? 0,
        flags: currentRow?.flags || '',
        rail_samples: currentRow?.rail_samples || 0,
        max_abs: currentRow?.max_abs || '',
        record_uid: currentRow?.record_uid || '',
        dataset: currentRow?.dataset || '',
        available_leads: $leads,
        flagged_leads: currentRow?.flagged_leads || [],
        decision,
        confirm,
        mark_reviewed: true,
      });
      const entry = response.entry || {};
      if (response.lead_decisions_path) decisionsPath = response.lead_decisions_path;
      applyLocalDecision(response.decision, response.confirmed, entry);
      const statsResponse = await api.reviewStats();
      if (statsResponse.configured) {
        leadStats = statsResponse.lead_stats || {};
        stats = statsResponse.stats || {};
      }
      if (response.decision === 'exclude') {
        validationMessage = response.auto_detail || '';
        validationOk = response.auto_status === 'confirmed';
      } else {
        validationMessage = '';
        validationOk = true;
      }

      if (response.requires_confirmation) {
        return;
      }
      if (response.decision !== 'pending') {
        await step(1);
      }
    } catch (e) {
      error = String(e.message || e);
    } finally {
      busy = false;
    }
  }

  function confirmExclude() {
    markLead('exclude', true);
  }

  function undoDecision() {
    markLead('pending');
  }

  function onKeydown(event) {
    if (!open || !configured || busy) return;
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
    } else if (key === 'i') {
      event.preventDefault();
      markLead('include');
    } else if (key === 'e') {
      event.preventDefault();
      if (needsConfirm) confirmExclude();
      else markLead('exclude');
    } else if (key === 'u') {
      event.preventDefault();
      undoDecision();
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
      {#if queues.length > 1}
        <label class="queue-picker" title="Queue directory">
          <span>Queue</span>
          <select value={queueId} on:change={onQueueChange} disabled={switching}>
            {#each queues as item}
              <option value={item.id}>{queueName(item.label)}</option>
            {/each}
          </select>
        </label>
      {/if}
      <button class="review-title" on:click={() => open = !open} aria-expanded={open}>
        <span class="caret">{open ? '▾' : '▸'}</span>
        <span>{queueName(queueLabel) || 'Review queue'}</span>
        {#if queueTotal}<span class="queue-size">· {queueTotal.toLocaleString()}</span>{/if}
        <span class="review-count">{total.toLocaleString()} matching</span>
      </button>
      <div class="review-progress" title="Priority leads decided">
        <span class="progress-label">{progressDone.toLocaleString()} / {progressTotal.toLocaleString()} decided</span>
        <div class="progress-track"><div class="progress-bar" style="width:{progressPct}%"></div></div>
      </div>
      <div class="review-totals">
        <span class="total include">Inc {(leadStats.include || 0).toLocaleString()}</span>
        <span class="total exclude">Exc {(leadStats.exclude || 0).toLocaleString()}</span>
        {#if leadStats.proposed}<span class="total proposed">Prop {(leadStats.proposed || 0).toLocaleString()}</span>{/if}
        {#if leadStats.augmented}<span class="total augmented">Aug {(leadStats.augmented || 0).toLocaleString()}</span>{/if}
        {#if leadStats.auto_screened}<span class="total auto">Auto {(leadStats.auto_screened || 0).toLocaleString()}</span>{/if}
      </div>
      <span class="policy-note" title="Training is opt-in: a queue record is used only after an explicit INCLUDE; undecided records stay evaluation-only.">INCLUDE-only training</span>
      <span class="save-status" title={decisionsPath ? `Written immediately to ${decisionsPath}` : 'Decisions are written immediately'}>auto-saved</span>
      <a class="review-export" href="/api/review/leads/export" download title="Download lead decisions as CSV">Export leads</a>
      <a class="review-export" href="/api/review/export" download title="Download reviewed/skipped state as CSV">Status</a>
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
        <label>
          <span>Lead decision</span>
          <select bind:value={leadStatus} on:change={resetAndLoad}>
            <option value="">All</option>
            <option value="undecided">Undecided</option>
            <option value="include">Included</option>
            <option value="exclude">Excluded</option>
          </select>
        </label>
        <label>
          <span>Special</span>
          <select bind:value={special} on:change={resetAndLoad}>
            <option value="">All</option>
            <option value="augmented">Augmented</option>
            <option value="truncated">Truncated</option>
            <option value="proposed">Proposed exclusion</option>
            <option value="training_dropped">Training dropped</option>
          </select>
        </label>
        <label class="review-search">
          <span>Search</span>
          <input type="text" bind:value={query} on:input={onQueryInput}
            placeholder="record, db, lead or flag…">
        </label>
        <label class="review-toggle" title="Only include structural/high-confidence flags">
          <input type="checkbox" bind:checked={priorityOnly} on:change={resetAndLoad}>
          Priority only
        </label>
        <label class="review-toggle" title="Hide records already decided">
          <input type="checkbox" bind:checked={hideReviewed} on:change={resetAndLoad}>
          Hide done
        </label>
        <label class="review-toggle" title="Static, downsampled charts without annotations while scanning many records">
          <input type="checkbox" bind:checked={$overviewMode}>
          Fast overview
        </label>
        <label class="review-toggle" title="Link time-axis zoom, pan mode and reset across all lead panels">
          <input type="checkbox" bind:checked={$linkedPanels}>
          Link panels
        </label>
        <label class="review-toggle" title="Show or hide the diagnosis card">
          <input type="checkbox" bind:checked={$showDiagnosis}>
          Show diagnosis
        </label>
        {#if loading}<span class="review-spinner">⌛</span>{/if}
      </div>

      {#if currentRow}
        <div class="queue-note-row">
          <label>
            <span>Queue note</span>
            <input type="text" bind:value={noteDraft} on:blur={saveNote}
              on:keydown={noteKeydown}
              placeholder="Queue-specific context; saved separately from flags">
          </label>
          <span class="note-status">{noteStatus}</span>
          <div class="queue-flags">
            <button class="flag-btn" class:active={currentFlagged} on:click={toggleFlag}
              disabled={flagSaving}
              title={currentFlagged ? 'Clear the flag on this record' : 'Flag this record for exclusion review'}>
              <span class="flag-icon">⚑</span>{currentFlagged ? 'FLAGGED' : 'Flag'}
            </button>
            <a class="flag-export" href="/api/flags/export" download title="Download all flags as JSON">JSON</a>
            <a class="flag-export" href="/api/flags/export?format=csv" download title="Download all flags as CSV">CSV</a>
          </div>
          {#if flagError}<span class="flag-error">{flagError}</span>{/if}
        </div>
      {/if}

      {#if error}<div class="review-error">{error}</div>{/if}
      {#if validationMessage}
        <div class="validation" class:bad={!validationOk}>{validationMessage}</div>
      {/if}

      <div class="review-list" bind:this={listEl}>
        {#each rows as row (rowKey(row))}
          <button class="review-item"
            class:current={rowKey(row) === currentKey}
            class:done={row.lead_decision && row.lead_confirmed}
            on:click={() => openRow(row)}
            title={`${row.db}/${row.record}`}>
            <span class="review-db">{row.db}</span>
            <span class="review-rec">{shortRecord(row.record)}</span>
            <span class="review-flags">
              {#each row.flag_list as item}<span class="flag-chip">{item}</span>{/each}
            </span>
            <span class="review-metrics">
              {#if row.max_p2p !== ''}<span>P2P {metric(row.max_p2p)}{row.units ? ` ${row.units}` : ''}</span>{/if}
              {#if row.lead}<span>lead {row.lead}</span>{/if}
              {#if row.rail_run_max}<span>run {row.rail_run_max}{row.rail_position_s ? ` @ ${row.rail_position_s}s` : ''}</span>{/if}
              {#if Number(row.review_segment) > 0}<span>seg {row.review_segment} ({row.window_start_s}s)</span>{/if}
              {#if row.note}<span class="note-chip" title={row.note}>note</span>{/if}
            </span>
            <span class="review-state">
              {#if row.lead_decision === 'include'}
                <span class="decision-chip include">INCLUDE</span>
              {:else if row.lead_decision === 'exclude'}
                <span class="decision-chip exclude" class:proposed={!row.lead_confirmed}>
                  {row.lead_confirmed ? 'EXCLUDE' : 'PROPOSED'}
                </span>
              {/if}
              {#if row.lead_augmented}
                <span class="decision-chip augmented">AUGMENTED</span>
              {/if}
            </span>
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
        <span class="active-lead" title="The lead currently shown in the panel">
          {activeLead ? `Lead ${activeLead}` : 'No lead selected'}
          {#if currentRow?.audit_window}<span class="audit-window">{currentRow.audit_window}{currentRow.review_segment > 0 ? ` · seg ${currentRow.review_segment}` : ''}</span>{/if}
          {#if activeAugmented}<span class="decision-chip augmented">AUGMENTED</span>{/if}
          {#if augmentable && activeDecision !== 'include'}<span class="augment-hint">reconstructable</span>{/if}
        </span>
        <button class="review-action include" on:click={() => markLead('include')}
          disabled={!activeLead || busy}>✓ INCLUDE + next</button>
        {#if needsConfirm}
          <button class="review-action exclude" on:click={confirmExclude}
            disabled={!activeLead || busy}>✗ CONFIRM EXCLUDE + next</button>
        {:else}
          <button class="review-action exclude" on:click={() => markLead('exclude')}
            disabled={!activeLead || busy}>✗ EXCLUDE + next</button>
        {/if}
        <button class="review-action" on:click={undoDecision}
          disabled={!activeLead || busy || !activeDecision}>Undo</button>
        <span class="review-hint">i / e / u · n / p</span>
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
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px;
    padding: 8px 12px; background: #f8f9fa; border-bottom: 1px solid #eee;
  }
  .review-title {
    display: inline-flex; flex: 0 0 auto; align-items: center; gap: 6px;
    padding: 0; border: none; background: transparent; cursor: pointer;
    font-size: 13px; font-weight: 700; color: #1a1a2e; white-space: nowrap;
  }
  .caret { color: #777; font-size: 11px; }
  .review-count {
    font-size: 11px; font-weight: 500; color: #888;
    padding-left: 2px; letter-spacing: 0;
  }
  .queue-size { font-size: 11px; font-weight: 600; color: #666; }
  .review-progress { display: flex; align-items: center; gap: 8px; margin-left: auto; min-width: 220px; }
  .progress-label { font-size: 11px; color: #666; white-space: nowrap; }
  .progress-track {
    flex: 1 1 auto; height: 6px; background: #e6e6e6; border-radius: 3px; overflow: hidden;
  }
  .progress-bar { height: 100%; background: #1f77b4; transition: width 0.2s ease; }
  .queue-picker { display: flex; align-items: center; gap: 4px; font-size: 10px; color: #555; }
  .queue-picker select { max-width: 280px; font-size: 11px; padding: 2px 4px; border: 1px solid #ccc; border-radius: 4px; }
  .queue-note-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 5px 12px; border-bottom: 1px solid #eee; background: #fafbfc; }
  .queue-note-row label { display: flex; align-items: center; gap: 6px; flex: 1; min-width: 220px; font-size: 10px; color: #666; text-transform: uppercase; letter-spacing: 0.4px; }
  .queue-note-row input { flex: 1; min-width: 160px; padding: 4px 7px; border: 1px solid #ccc; border-radius: 4px; font-size: 12px; text-transform: none; letter-spacing: 0; }
  .note-status { font-size: 10px; color: #2e7d32; min-width: 55px; }
  .queue-flags { display: flex; align-items: center; gap: 6px; margin-left: auto; }
  .flag-btn {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 4px 9px; border: 1px solid #ccc; border-radius: 4px;
    background: white; color: #333; font-size: 12px; cursor: pointer;
  }
  .flag-btn:hover:not(:disabled) { background: #fff5f5; border-color: #c62828; }
  .flag-btn.active { background: #fdecea; border-color: #c62828; color: #c62828; font-weight: 600; }
  .flag-btn:disabled { opacity: 0.5; cursor: default; }
  .flag-icon { font-size: 13px; line-height: 1; }
  .flag-export { font-size: 11px; color: #1f77b4; text-decoration: none; }
  .flag-export:hover { text-decoration: underline; }
  .flag-error { color: #c62828; font-size: 11px; }
  .note-chip { padding: 0 5px; border-radius: 8px; background: #fff8e1; color: #8a5a00; font-size: 9px; line-height: 15px; }
  .review-totals { display: flex; gap: 5px; font-size: 10px; white-space: nowrap; }
  .total { padding: 1px 5px; border-radius: 8px; background: #eef1f4; color: #555; }
  .total.include { background: #e8f5e9; color: #2e7d32; }
  .total.exclude { background: #fdecea; color: #c62828; }
  .total.proposed { background: #fff8e1; color: #a66a00; }
  .total.augmented { background: #e3f2fd; color: #1565c0; }
  .total.auto { background: #eceff1; color: #37474f; }
  .policy-note {
    font-size: 10px; color: #8a5a00; background: #fff8e1;
    border: 1px solid #f0e0b0; padding: 1px 6px; border-radius: 8px;
    white-space: nowrap;
  }
  .save-status {
    font-size: 10px; color: #2e7d32; background: #e8f5e9;
    padding: 1px 6px; border-radius: 8px; white-space: nowrap;
  }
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
  .review-filters select { min-width: 130px; max-width: 220px; }
  .review-search input { min-width: 170px; }
  .review-filters .review-toggle {
    flex-direction: row; align-items: center; gap: 4px;
    font-size: 12px; color: #444; padding-bottom: 5px;
  }
  .review-toggle input { accent-color: #1f77b4; }
  .review-spinner { font-size: 13px; padding-bottom: 5px; }
  .review-error { color: #c62828; font-size: 12px; padding: 6px 12px; }
  .validation {
    padding: 5px 12px; font-size: 11px; color: #2e7d32;
    background: #f1f8f2; border-bottom: 1px solid #e3efe4;
  }
  .validation.bad { color: #8a5a00; background: #fff8e1; border-color: #f0e0b0; }
  .review-list { max-height: 320px; overflow-y: auto; }
  .review-item {
    display: grid;
    grid-template-columns: 100px minmax(170px, 1fr) minmax(140px, auto) auto auto;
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
  .review-state { display: flex; gap: 3px; justify-content: flex-end; }
  .decision-chip {
    padding: 0 6px; border-radius: 8px; font-size: 9px; line-height: 15px;
    white-space: nowrap; font-weight: 700;
  }
  .decision-chip.include { background: #e8f5e9; color: #2e7d32; }
  .decision-chip.exclude { background: #fdecea; color: #c62828; }
  .decision-chip.exclude.proposed { background: #fff8e1; color: #a66a00; }
  .decision-chip.augmented { background: #e3f2fd; color: #1565c0; }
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
  .review-action.include { border-color: #2e7d32; color: #2e7d32; }
  .review-action.include:hover:not(:disabled) { background: #e8f5e9; border-color: #2e7d32; }
  .review-action.exclude { border-color: #c62828; color: #c62828; }
  .review-action.exclude:hover:not(:disabled) { background: #fdecea; border-color: #c62828; }
  .review-range { font-size: 11px; color: #777; }
  .review-sep { width: 1px; height: 18px; background: #ddd; margin: 0 2px; }
  .active-lead { display: inline-flex; align-items: center; gap: 5px; font-size: 11px; color: #555; }
  .audit-window { font-size: 10px; color: #777; }
  .augment-hint { font-size: 10px; color: #1565c0; }
  .review-hint { margin-left: auto; font-size: 10px; color: #999; }
  @media (max-width: 1100px) {
    .review-totals { display: none; }
  }
  @media (max-width: 900px) {
    .review-item { grid-template-columns: 90px minmax(140px, 1fr) auto; }
    .review-flags, .review-metrics { display: none; }
    .review-progress { min-width: 150px; }
  }
</style>
