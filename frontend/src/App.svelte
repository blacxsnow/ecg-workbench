<script>
  import Controls from './lib/Controls.svelte';
  import LeadPanel from './lib/LeadPanel.svelte';
  import DiagnosisPanel from './lib/DiagnosisPanel.svelte';
  import { panels } from './lib/stores.js';

  let showDiagnosis = false;
</script>

<header>
  <h1>ECG Workbench</h1>
  <Controls />
</header>

<main>
  <div class="diag-toggle-row">
    <label class="diag-toggle">
      <input type="checkbox" bind:checked={showDiagnosis}>
      Show diagnosis
    </label>
  </div>

  {#if showDiagnosis}
    <DiagnosisPanel />
  {/if}

  <div class="panels">
    {#each $panels as p (p.id)}
      <LeadPanel panelId={p.id} leadName={p.lead} />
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
  .diag-toggle-row {
    margin-bottom: 8px;
    display: flex;
    justify-content: flex-start;
  }
  .diag-toggle {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    color: #444;
    background: white;
    border: 1px solid #d0d0d0;
    border-radius: 6px;
    padding: 5px 10px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.05);
    cursor: pointer;
    user-select: none;
  }
  .diag-toggle input { accent-color: #1f77b4; }
  .empty-state {
    text-align: center; padding: 40px 20px; color: #999; font-size: 14px;
    background: white; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.05);
    margin-bottom: 12px;
  }
</style>
