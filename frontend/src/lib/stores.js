import { writable } from 'svelte/store';

export const db = writable('');
export const record = writable('');
export const dataDir = writable('');
export const showDiagnosis = writable(false);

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
export const autoPopulate = writable(false);
export const autoLeads = writable({
  I: true,
  II: true,
  III: false,
  aVR: false,
  aVL: false,
  aVF: false,
  precordial: true,
});
