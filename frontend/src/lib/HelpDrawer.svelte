<script>
  let open = false;

  function close() {
    open = false;
  }

  function onKeydown(event) {
    if (event.key === 'Escape' && open) close();
  }
</script>

<svelte:window on:keydown={onKeydown} />

<button class="help-button" on:click={() => open = true} title="Open Workbench documentation"
  aria-label="Open Workbench documentation">
  <span class="help-icon">📖</span>
  <span class="help-text">Docs</span>
</button>

{#if open}
  <div class="help-backdrop" role="presentation" on:click={close}></div>
  <div class="help-drawer" role="dialog" aria-modal="true" aria-label="Workbench documentation">
    <div class="help-header">
      <h2>ECG Workbench documentation</h2>
      <button class="help-close" on:click={close} title="Close documentation">×</button>
    </div>
    <div class="help-body">
      <h3>Getting started</h3>
      <ol>
        <li>Pick a dataset in <strong>Database</strong>.</li>
        <li>The record browser opens with the first 50 records. Type to filter, or use the ◀/▶ page buttons inside the dropdown.</li>
        <li>Select a record, then add leads with <strong>Add Lead</strong> or enable <strong>Auto-populate</strong>.</li>
      </ol>

      <h3>Records and navigation</h3>
      <ul>
        <li>The <strong>Record</strong> label shows your position in the current list, for example <code>5 / 12,345</code>. The total follows the active search filter.</li>
        <li>The ◀/▶ buttons beside the record box step to the previous or next record. Quick steps start with a fresh lead layout.</li>
        <li><strong>Keep leads across record changes</strong> preserves panels when you select a record from the dropdown. It is ignored by the quick ◀/▶ steps.</li>
      </ul>

      <h3>Segments</h3>
      <ul>
        <li>Each panel shows one 10-second segment. Use the ◀/▶ buttons or the slider in the panel header.</li>
        <li>The segment position is linked across all panels: moving the slider or stepping in one panel moves every panel.</li>
        <li>For records longer than one segment, the top axis shows absolute record time (seconds from the start of the record); the bottom axis remains time within the segment.</li>
        <li>The bottom x-axis uses sub-second tick steps (0.25 s for a 10 s window) and finer steps when you zoom in.</li>
        <li>Segment lengths come from the dataset sampling rate; high-rate recordings can be switched to SVG rendering for smoother interaction.</li>
      </ul>

      <h3>Annotations</h3>
      <ul>
        <li>The global <strong>Annotations</strong> bar above the panels is the master switch and shows record-wide annotation sources such as beat annotations or delineations.</li>
        <li>Each panel has a local <strong>Annotations</strong> checkbox. Turn it off to hide overlays for that panel only.</li>
        <li>Per-lead annotation files (for example LUDB <code>.v1</code>…<code>.v6</code>) are applied automatically to the matching lead; they are not repeated in every panel header.</li>
        <li>Annotation colors follow the source type. Marker shapes indicate beat or wave type; hover over a marker for time, amplitude and source.</li>
      </ul>

      <h3>Flags</h3>
      <ul>
        <li>Click <strong>Flag</strong> to mark the current record <strong>FLAGGED</strong>; click again to clear it.</li>
        <li>Flagged records show a ⚑ in the record browser.</li>
        <li>Flags are stored in <code>~/.config/ecg-workbench/flags.json</code> unless the server was started with <code>--flags-file</code>.</li>
        <li>Use the <strong>JSON</strong> and <strong>CSV</strong> links beside the flag button to download the full list.</li>
      </ul>

      <h3>Renderer</h3>
      <ul>
        <li><strong>Plotly SVG</strong> is the default and avoids WebGL canvases. Use it if you see white or unpainted rectangles or if GPU memory is under pressure.</li>
        <li><strong>Plotly WebGL</strong> is faster for very dense traces but uses WebGL contexts and can show rendering artifacts.</li>
        <li>Your renderer choice is remembered across reloads.</li>
        <li><strong>Fast overview</strong> renders a static, downsampled, annotation-free view with no WebGL, intended for scanning many leads.</li>
      </ul>

      <h3>Zoom, pan and scrolling</h3>
      <ul>
        <li><strong>Link zoom/pan</strong> (Viewer Panel sync or Validation filter) synchronizes the time axis, Zoom/Pan mode and Reset across all panels. Amplitude axes stay independent per lead.</li>
        <li><strong>Ctrl + mouse wheel</strong> zooms around the cursor. A normal wheel scrolls the page; it does not zoom the chart.</li>
        <li>Use the <strong>Zoom</strong> tool and drag a box to zoom, or switch to <strong>Pan</strong> and drag to move.</li>
        <li><strong>Reset</strong> restores the automatic axes on all linked panels. Double-clicking the plot also resets it.</li>
        <li>Pan/zoom tools are hidden in Fast overview because that view is static.</li>
      </ul>

      <h3>Panels</h3>
      <ul>
        <li><strong>Add Lead</strong> opens another lead panel; the × removes it.</li>
        <li>Drag the grip on the lower edge of a panel to resize its height. Double-click the grip to return to the default height.</li>
        <li>Auto-populate creates panels for the selected lead groups when a record is chosen.</li>
      </ul>

      <h3>Troubleshooting</h3>
      <ul>
        <li><strong>White rectangles or tiles:</strong> switch Renderer to <strong>Plotly SVG</strong>. They are WebGL rendering/context artifacts, not ECG data.</li>
        <li><strong>Line breaks:</strong> gaps may be genuine missing samples (NaN/non-finite sentinels). SVG shows them as background gaps; the viewer does not invent data across them.</li>
        <li><strong>Slow scrolling:</strong> disable WebGL with SVG, or enable Fast overview. Close unused panels and annotation sources.</li>
        <li><strong>Memory growth:</strong> prefer SVG or Fast overview; WebGL contexts are expensive on integrated GPUs.</li>
      </ul>

      <h3>Keyboard and mouse</h3>
      <ul>
        <li><code>Ctrl</code> + wheel: zoom the chart under the cursor.</li>
        <li>Wheel: scroll the page.</li>
        <li>Drag: zoom (Zoom mode) or pan (Pan mode).</li>
        <li>Double-click: reset axes.</li>
        <li><code>Esc</code>: close this documentation.</li>
      </ul>
    </div>
  </div>
{/if}

<style>
  .help-button {
    position: fixed;
    right: 18px;
    bottom: 18px;
    z-index: 900;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 7px 11px;
    border: 1px solid #ccc;
    border-radius: 20px;
    background: white;
    color: #444;
    box-shadow: 0 2px 8px rgba(0,0,0,0.15);
    cursor: pointer;
    font-size: 12px;
  }
  .help-button:hover { border-color: #1f77b4; color: #1f77b4; }
  .help-icon { font-size: 15px; line-height: 1; }
  .help-backdrop {
    position: fixed;
    inset: 0;
    z-index: 950;
    background: rgba(0,0,0,0.25);
  }
  .help-drawer {
    position: fixed;
    top: 0;
    right: 0;
    bottom: 0;
    z-index: 960;
    width: min(560px, 92vw);
    display: flex;
    flex-direction: column;
    background: white;
    box-shadow: -4px 0 18px rgba(0,0,0,0.2);
  }
  .help-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 16px;
    border-bottom: 1px solid #eee;
    flex-shrink: 0;
  }
  .help-header h2 { font-size: 15px; color: #1a1a2e; margin: 0; }
  .help-close {
    border: none;
    background: none;
    font-size: 22px;
    line-height: 1;
    color: #999;
    cursor: pointer;
  }
  .help-close:hover { color: #c62828; }
  .help-body {
    overflow-y: auto;
    padding: 12px 18px 24px;
    font-size: 12px;
    line-height: 1.55;
    color: #444;
  }
  .help-body h3 {
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: #666;
    margin: 16px 0 6px;
    padding-bottom: 3px;
    border-bottom: 1px solid #f0f0f0;
  }
  .help-body h3:first-child { margin-top: 0; }
  .help-body ul, .help-body ol { margin: 0 0 6px 18px; }
  .help-body li { margin-bottom: 4px; }
  .help-body code {
    background: #f4f4f4;
    padding: 0 3px;
    border-radius: 3px;
    font-size: 11px;
  }
</style>
