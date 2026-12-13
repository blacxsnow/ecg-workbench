<script>
  import { allSources, leads, enabledSources, annotationsEnabled } from './stores.js';
  import { COLORS, ANNOTATION_LABELS } from './api.js';

  $: leadNames = new Set(($leads || []).map(l => l.toLowerCase()));
  $: sourceList = Array.isArray($allSources) ? $allSources : [];
  $: globalSources = sourceList.filter(s => !leadNames.has(s.toLowerCase()));
  $: hasLeadSources = globalSources.length < sourceList.length;

  function toggleSource(source) {
    $enabledSources = { ...$enabledSources, [source]: !($enabledSources[source] ?? true) };
  }
</script>

{#if sourceList.length}
  <div class="annotation-bar">
    <label class="master" title="Master switch for all annotation overlays">
      <input type="checkbox" bind:checked={$annotationsEnabled}>
      Annotations
    </label>
    {#each globalSources as source}
      <label class="ann-tag" class:active={$enabledSources[source] !== false}
        title="Toggle {ANNOTATION_LABELS[source] || source} annotations">
        <input type="checkbox" checked={$enabledSources[source] !== false}
          on:change={() => toggleSource(source)}>
        <span class="ann-dot" style="background:{COLORS[source] || '#17becf'}"></span>
        {ANNOTATION_LABELS[source] || source}
      </label>
    {/each}
    {#if hasLeadSources}
      <span class="ann-note">Per-lead annotations follow each panel’s lead</span>
    {/if}
  </div>
{/if}

<style>
  .annotation-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-bottom: 8px;
    padding: 5px 10px;
    background: white;
    border-radius: 6px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.06);
    font-size: 11px;
  }
  .master {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-weight: 600;
    color: #444;
    white-space: nowrap;
  }
  .master input { margin: 0; accent-color: #1f77b4; }
  .ann-tag {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 1px 6px;
    border: 1px solid #ddd;
    border-radius: 3px;
    cursor: pointer;
    white-space: nowrap;
    user-select: none;
    background: white;
  }
  .ann-tag input { display: none; }
  .ann-tag.active { background: #f0f7ff; border-color: #1f77b4; }
  .ann-dot { width: 6px; height: 6px; border-radius: 50%; display: inline-block; }
  .ann-note { color: #888; font-style: italic; }
</style>
