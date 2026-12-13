<script>
  import { onMount } from 'svelte';
  import Controls from './lib/Controls.svelte';
  import LeadPanel from './lib/LeadPanel.svelte';
  import DiagnosisPanel from './lib/DiagnosisPanel.svelte';
  import ReviewQueue from './lib/ReviewQueue.svelte';
  import AnnotationBar from './lib/AnnotationBar.svelte';
  import HelpDrawer from './lib/HelpDrawer.svelte';
  import { api } from './lib/api.js';
  import {
    panels, dataDir, showDiagnosis, workspaceMode, activeQueue, queueAvailable,
    record, leads, leadSources, allSources, enabledSources, reviewTarget,
    viewOnly,
  } from './lib/stores.js';

  let workspaceReset = 0;
  let capsReady = false;

  onMount(async () => {
    let readOnly = false;
    try {
      const config = await api.config();
      readOnly = !!config.view_only;
      $viewOnly = readOnly;
    } catch (e) {
      $viewOnly = false;
    }
    capsReady = true;

    if (readOnly) {
      $queueAvailable = false;
      workspaceMode.set('viewer');
      try {
        const url = new URL(window.location.href);
        if (url.searchParams.get('mode') === 'validation') {
          url.searchParams.set('mode', 'viewer');
          window.history.replaceState({}, '', url);
        }
      } catch (e) {}
      return;
    }

    try {
      const data = await api.reviewQueues();
      const queues = data.queues || [];
      $queueAvailable = queues.length > 0;
      const active = queues.find(item => item.id === data.active_id) || queues[0];
      if (active) {
        $activeQueue = {
          id: active.id,
          label: active.label || active.id,
          count: Number(active.count || 0),
        };
      }
    } catch (e) {
      $queueAvailable = false;
    }
  });

  function setMode(mode) {
    if (mode === $workspaceMode) return;
    if (mode === 'validation' && $queueAvailable === false) return;

    // Viewer and Validation are separate workspaces. Keep the dataset choice,
    // but drop the record, lead panels and queue target so state cannot leak
    // from one tab into the other.
    $record = '';
    $leads = [];
    $leadSources = {};
    $allSources = [];
    $enabledSources = {};
    $panels = [];
    $reviewTarget = null;
    workspaceReset += 1;

    workspaceMode.set(mode);
    try {
      const url = new URL(window.location.href);
      url.searchParams.set('mode', mode);
      window.history.replaceState({}, '', url);
    } catch (e) {}
  }
</script>

<header>
  <div class="header-top">
    <div class="brand-line">
      <h1>ECG Workbench</h1>
      <div class="data-dir-line" title={$dataDir || 'No data folder selected'}>
        📁 {$dataDir || 'No data folder selected'}
      </div>
    </div>
    <div class="header-right">
      {#if $workspaceMode === 'viewer'}
        <div class="nav-hint" title="Quick ◀/▶ record steps clear the current lead panels so rapid stepping stays responsive.">
          ◀ / ▶ quick steps start with a fresh lead layout
        </div>
      {/if}
      {#if $viewOnly}
        <span class="view-only-badge" title="This server disables Validation and all write actions">View-only</span>
      {:else if capsReady}
        <nav class="mode-tabs" aria-label="Workspace mode">
          <button class="mode-tab" class:active={$workspaceMode === 'viewer'}
            on:click={() => setMode('viewer')}>Viewer</button>
          <button class="mode-tab" class:active={$workspaceMode === 'validation'}
            disabled={$queueAvailable === false}
            title={$queueAvailable === false ? 'No review queue configured' : 'Queue-driven validation workspace'}
            on:click={() => setMode('validation')}>
            Validation{$activeQueue.count ? ` (${$activeQueue.count.toLocaleString()})` : ''}
          </button>
        </nav>
      {/if}
    </div>
  </div>
  <Controls resetToken={workspaceReset} />
</header>

{#if capsReady && !$viewOnly && $workspaceMode === 'validation'}
  <ReviewQueue />
{/if}

<AnnotationBar />

<main>
  {#if $showDiagnosis}
    <div class="diagnosis-card">
      <DiagnosisPanel />
    </div>
  {/if}

  <div class="panels">
    {#each $panels as p (p.id)}
      <LeadPanel panelId={p.id} leadName={p.lead} />
    {/each}
  </div>

  {#if $panels.length === 0}
    <div class="empty-state">
      {$workspaceMode === 'validation'
        ? 'Select a queue row above to open its ECG.'
        : 'Select a database and record, then add a lead to view the ECG.'}
    </div>
  {/if}

</main>

<HelpDrawer />

<style>
  header {
    background: white; border-radius: 8px; padding: 12px 16px; margin-bottom: 12px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
  }
  header h1 { font-size: 18px; margin: 0; color: #1a1a2e; white-space: nowrap; }
  .header-top {
    display: flex; justify-content: space-between; align-items: center;
    gap: 12px; margin-bottom: 8px; flex-wrap: wrap;
  }
  .brand-line {
    display: flex; align-items: baseline; gap: 12px;
    min-width: 0; flex: 1 1 auto;
  }
  .header-right {
    display: flex; align-items: center; justify-content: flex-end;
    gap: 10px; flex-wrap: wrap;
  }
  .mode-tabs { display: inline-flex; background: #eef1f4; border-radius: 6px; padding: 2px; gap: 2px; }
  .view-only-badge {
    font-size: 11px; font-weight: 600; color: #1565c0; background: #e3f2fd;
    border: 1px solid #bbdefb; border-radius: 10px; padding: 3px 10px;
    white-space: nowrap;
  }
  .mode-tab { border: none; background: transparent; color: #555; font-size: 12px; padding: 5px 12px; border-radius: 4px; cursor: pointer; }
  .mode-tab.active { background: white; color: #1a1a2e; box-shadow: 0 1px 2px rgba(0,0,0,0.12); font-weight: 600; }
  .mode-tab:disabled { color: #aaa; cursor: not-allowed; }
  .mode-tab:not(.active):hover:enabled { color: #1f77b4; }
  .panels { margin-bottom: 8px; }
  .data-dir-line {
    font-size: 11px;
    color: #888;
    font-family: monospace;
    min-width: 0;
    flex: 1 1 auto;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .nav-hint {
    font-size: 10px;
    color: #999;
    flex: 0 1 auto;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  @media (max-width: 1200px) {
    .nav-hint { display: none; }
  }
  .diagnosis-card {
    width: 460px;
    max-width: 100%;
    height: 180px;
    overflow-y: auto;
    margin-left: auto;
    margin-bottom: 8px;
    background: white;
    border-radius: 8px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
  }
  .empty-state {
    text-align: center; padding: 40px 20px; color: #999; font-size: 14px;
    background: white; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.05);
    margin-bottom: 12px;
  }
</style>
