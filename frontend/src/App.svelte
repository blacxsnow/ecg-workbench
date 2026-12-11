<script>
  import Controls from './lib/Controls.svelte';
  import LeadPanel from './lib/LeadPanel.svelte';
  import DiagnosisPanel from './lib/DiagnosisPanel.svelte';
  import ReviewQueue from './lib/ReviewQueue.svelte';
  import { panels, dataDir, showDiagnosis } from './lib/stores.js';
</script>

<header>
  <div class="header-meta">
    <div class="data-dir-line" title={$dataDir || 'No data folder selected'}>
      📁 {$dataDir || 'No data folder selected'}
    </div>
    <div class="nav-hint" title="Quick ◀/▶ record steps clear the current lead panels so rapid stepping stays responsive.">
      ◀ / ▶ quick steps start with a fresh lead layout
    </div>
  </div>
  <h1>ECG Workbench</h1>
  <Controls />
</header>

<ReviewQueue />

<main>
  {#if $showDiagnosis}
    <div class="diagnosis-card">
      <DiagnosisPanel />
    </div>
  {/if}

  <div class="panels">
    {#each $panels as p (p.id)}
      <LeadPanel panelId={p.id} leadName={p.lead} startSegment={p.startSegment ?? 0} />
    {/each}
  </div>

  {#if $panels.length === 0}
    <div class="empty-state">
      Select a database and record, then add a lead to view the ECG.
    </div>
  {/if}

</main>

<style>
  header {
    background: white; border-radius: 8px; padding: 16px; margin-bottom: 12px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
  }
  header h1 { font-size: 18px; margin-bottom: 12px; color: #1a1a2e; }
  .panels { margin-bottom: 8px; }
  .header-meta {
    display: flex; justify-content: space-between; align-items: baseline;
    gap: 12px; margin-bottom: 4px;
  }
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
