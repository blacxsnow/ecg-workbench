import { writable } from 'svelte/store';

export const db = writable('');
export const record = writable('');
export const dataDir = writable('');
export const showDiagnosis = writable(false);

// Fast overview renders a static, downsampled, annotation-free trace with an
// SVG renderer (no WebGL context) for quick scanning across many panels.
export const overviewMode = writable(false);

// Chart renderer: 'svg' avoids WebGL artifacts and is the persisted default;
// 'webgl' remains available for dense traces.
function _initialRenderer() {
  try {
    const saved = window.localStorage.getItem('ecg-workbench-renderer');
    if (saved === 'svg' || saved === 'webgl') return saved;
  } catch (e) {}
  return 'svg';
}
export const rendererMode = writable(_initialRenderer());
rendererMode.subscribe((value) => {
  try { window.localStorage.setItem('ecg-workbench-renderer', value); } catch (e) {}
});

// Shared segment position so every lead panel shows the same 10 s window.
export const segmentIndex = writable(0);

// Linked navigation: when enabled, time-axis zoom/pan, toolbar mode and reset
// are shared across all lead panels.
export const linkedPanels = writable(true);
export const sharedDragMode = writable('zoom');
export const sharedXRange = writable({ range: null, source: null, nonce: 0 });
export const sharedResetNonce = writable(0);

// Master annotation switch; per-panel switches are stored on panel objects.
export const annotationsEnabled = writable(true);

// Record-level QC flags, keyed by "<db>::<record>".
export const flags = writable({});

// A review-queue item to open. The token lets the controls distinguish a new
// request from repeated renders of the same target.
export const reviewTarget = writable(null);

// Active review queue metadata, shared by the header mode switch and the queue
// card so both show the same label and count after a queue change.
export const activeQueue = writable({ id: '', label: '', count: 0 });
export const queueAvailable = writable(null);

// Server capability: true when launched with --view-only. Validation and all
// write controls are hidden in that mode.
export const viewOnly = writable(false);

export const dbs = writable([]);
export const records = writable([]);
export const leads = writable([]);
export const leadSources = writable({});
export const allSources = writable([]);
export const enabledSources = writable({});

export const panels = writable([]);

// When true, existing lead panels are kept when the selected record changes.
// This is intended for comparing the same lead/panel layout across records.
export const keepPanels = writable(false);

// Auto-populate selected lead groups whenever a record is selected.
export const autoPopulate = writable(true);
export const autoLeads = writable({
  I: true,
  II: true,
  III: false,
  aVR: false,
  aVL: false,
  aVF: false,
  precordial: true,
});


// Workspace mode: "viewer" for clean browsing, "validation" for queue-driven
// review. Persisted in localStorage; the App also accepts ?mode=validation.
function _initialMode() {
  try {
    const fromUrl = new URLSearchParams(window.location.search).get('mode');
    if (fromUrl === 'viewer' || fromUrl === 'validation') return fromUrl;
    const saved = window.localStorage.getItem('ecg-workbench-mode');
    if (saved === 'viewer' || saved === 'validation') return saved;
  } catch (e) {}
  return 'viewer';
}

export const workspaceMode = writable(_initialMode());
workspaceMode.subscribe((value) => {
  try { window.localStorage.setItem('ecg-workbench-mode', value); } catch (e) {}
});
