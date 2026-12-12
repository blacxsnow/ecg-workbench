<script>
  import { api } from './api.js';
  import { db, record } from './stores.js';

  let diagnosis = null;
  let loading = false;
  let loadSeq = 0;

  $: if ($db && $record) load($db, $record);
  $: if (!$db || !$record) {
    loadSeq += 1;
    diagnosis = null;
    loading = false;
  }

  function hasValue(value) {
    if (value === null || value === undefined) return false;
    if (typeof value === 'string') return value.trim() !== '';
    if (Array.isArray(value)) return value.length > 0;
    if (typeof value === 'object') return Object.values(value).some(hasValue);
    return true;
  }

  $: hasContent = !!diagnosis && typeof diagnosis === 'object'
    && Object.values(diagnosis).some(hasValue);

  async function load(dbName, recordName) {
    const seq = ++loadSeq;
    loading = true;
    diagnosis = null;
    try {
      const resp = await api.diagnosis(dbName, recordName);
      if (seq !== loadSeq) return;
      diagnosis = resp.diagnosis || null;
    } catch {
      if (seq !== loadSeq) return;
      diagnosis = null;
    } finally {
      if (seq === loadSeq) loading = false;
    }
  }
</script>

{#if !$db || !$record}
  <div class="diag-panel empty"><span>No diagnostic data in the record/lead</span></div>
{:else if loading}
  <div class="diag-panel empty"><span class="loading">Loading diagnosis…</span></div>
{:else if !hasContent}
  <div class="diag-panel empty"><span>No diagnostic data in the record/lead</span></div>
{:else}
  <div class="diag-panel">
    <h4>Diagnosis</h4>

    {#if Array.isArray(diagnosis.scp_codes) && diagnosis.scp_codes.length > 0}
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
    {:else if Array.isArray(diagnosis.dx_codes) && diagnosis.dx_codes.length > 0}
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
        {#if hasValue(val)}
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
  .diag-panel.empty {
    box-sizing: border-box;
    height: 100%;
    margin-bottom: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: none;
    color: #999;
    font-style: italic;
    text-align: center;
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
