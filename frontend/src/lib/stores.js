import { writable } from 'svelte/store';

export const db = writable('');
export const record = writable('');

export const dbs = writable([]);
export const records = writable([]);
export const leads = writable([]);
export const leadSources = writable({});
export const allSources = writable([]);
export const enabledSources = writable({});

export const panels = writable([]);
