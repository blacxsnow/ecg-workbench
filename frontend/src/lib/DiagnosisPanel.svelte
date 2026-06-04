<script>
  import { api } from './api.js';
  import { db, record } from './stores.js';

  let diagnosis = null;
  let loading = false;

  $: if ($db && $record) load();
  $: if (!$db || !$record) diagnosis = null;

  async function load() {
    loading = true;
    try {
      const resp = await api.diagnosis($db, $record);
      diagnosis = resp.diagnosis || null;
    } catch {
      diagnosis = null;
    }
    loading = false;
  }
</script>

{#if loading}
  <div class="diag-panel"><span class="loading">Loading diagnosis…</span></div>
{:else if diagnosis}
  <div class="diag-panel">
    <h4>Diagnosis</h4>

    {#if diagnosis.scp_codes}
      <div class="diag-section">
        <span class="label">Report</span>
        <span class="value">{diagnosis.report || '—'}</span>
      </div>
      {#if diagnosis.age}
        <div class="diag-section">
          <span class="label">Age / Sex</span>
          <span class="value">{diagnosis.age}{diagnosis.sex === '1' ? 'M' : diagnosis.sex === '0' ? 'F' : ''}</span>
        </div>
      {/if}
      <div class="diag-section">
        <span class="label">SCP Codes</span>
        <div class="code-list">
          {#each diagnosis.scp_codes as scp}
            <span class="scp-badge" title="{scp.description}">{scp.code}</span>
          {/each}
        </div>
      </div>
    {:else if diagnosis.dx_codes}
      {#if diagnosis.age}
        <div class="diag-section">
          <span class="label">Age / Sex</span>
          <span class="value">{diagnosis.age} / {diagnosis.sex || '—'}</span>
        </div>
      {/if}
      <div class="diag-section">
        <span class="label">Diagnosis</span>
        <div class="code-list">
          {#each diagnosis.dx_codes as dx}
            <span class="dx-badge" title="SNOMED: {dx.code}">{dx.acronym || dx.name || dx.code}</span>
          {/each}
        </div>
      </div>
    {:else}
      {#each Object.entries(diagnosis) as [key, val]}
        {#if val}
          <div class="diag-section">
            <span class="label">{key}</span>
            <span class="value">{val}</span>
          </div>
        {/if}
      {/each}
    {/if}
  </div>
{/if}

<style>
  .diag-panel {
    background: white;
    border-radius: 8px;
    padding: 10px 12px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
    margin-bottom: 8px;
    font-size: 12px;
  }
  h4 { font-size: 13px; color: #333; margin-bottom: 6px; }
  .loading { color: #999; font-style: italic; }
  .diag-section {
    display: flex;
    gap: 8px;
    padding: 3px 0;
    border-bottom: 1px solid #f0f0f0;
  }
  .diag-section:last-child { border-bottom: none; }
  .label { color: #888; font-weight: 600; min-width: 80px; flex-shrink: 0; }
  .value { color: #333; }
  .code-list { display: flex; flex-wrap: wrap; gap: 4px; }
  .scp-badge, .dx-badge {
    padding: 1px 6px;
    border-radius: 3px;
    font-size: 10px;
    font-weight: 600;
  }
  .scp-badge { background: #e3f2fd; color: #1565c0; }
  .dx-badge { background: #fce4ec; color: #c62828; }
</style>
