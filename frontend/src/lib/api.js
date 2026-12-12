const API_BASE = '';

async function get(path) {
  const res = await fetch(API_BASE + path);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

export const api = {
  config: () => get('/api/config'),
  setConfig: (dataDir) => fetch('/api/config', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({data_dir: dataDir}),
  }).then(r => { if (!r.ok) throw new Error(r.statusText); return r.json(); }),
  dbs: () => get('/api/dbs'),
  records: (db, q, offset=0) =>
    get(`/api/records?db=${encodeURIComponent(db)}&q=${encodeURIComponent(q)}&limit=50&offset=${offset}`),
  recordInfo: (db, record) => get(`/api/record_info?db=${encodeURIComponent(db)}&record=${encodeURIComponent(record)}`),
  leadsInfo: (db, record) => get(`/api/leads_info?db=${encodeURIComponent(db)}&record=${encodeURIComponent(record)}`),
  segment: (db, record, lead, segment) =>
    get(`/api/segment?db=${encodeURIComponent(db)}&record=${encodeURIComponent(record)}&lead=${encodeURIComponent(lead)}&segment=${segment}`),
  diagnosis: (db, record) => get(`/api/diagnosis?db=${encodeURIComponent(db)}&record=${encodeURIComponent(record)}`),
  flags: () => get('/api/flags'),
  setFlag: (db, record, flagged) => fetch('/api/flags', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({db, record, flagged}),
  }).then(r => { if (!r.ok) throw new Error(`${r.status} ${r.statusText}`); return r.json(); }),
  review: ({
    db = '', flag = '', q = '', priority = '', status = '',
    leadStatus = '', special = '', limit = 50, offset = 0,
  } = {}) => {
    const params = new URLSearchParams({limit: String(limit), offset: String(offset)});
    if (db) params.set('db', db);
    if (flag) params.set('flag', flag);
    if (q) params.set('q', q);
    if (priority !== '') params.set('priority', priority ? '1' : '0');
    if (status) params.set('status', status);
    if (leadStatus) params.set('lead_status', leadStatus);
    if (special) params.set('special', special);
    return get(`/api/review?${params.toString()}`);
  },
  reviewStats: () => get('/api/review/stats'),
  reviewQueues: () => get('/api/review/queues'),
  setReviewQueue: (id) => fetch('/api/review/queue', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({id}),
  }).then(async r => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json(); }),
  setReviewNote: (payload) => fetch('/api/review/note', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  }).then(async r => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json(); }),
  setReviewStatus: (db, record, status) => fetch('/api/review/status', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({db, record, status}),
  }).then(r => { if (!r.ok) throw new Error(`${r.status} ${r.statusText}`); return r.json(); }),
  setLeadDecision: (payload) => fetch('/api/review/lead', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  }).then(async r => {
    if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
    return r.json();
  }),
};

export const ANNOTATION_LABELS = {
  atr: 'Beat Annotations',
  man: 'Manual Annotations',
  q1c: 'QRS Onsets',
  q2c: 'QRS Offsets',
  pu0: 'P-onset',
  pu1: 'P-offset',
  pu: 'P-wave',
  delineation: 'Delineation',
  user: 'User Annotations',
  queue_consensus2: 'Queue consensus ≥2',
  queue_xqrs: 'Queue XQRS',
  queue_neurokit2: 'Queue NeuroKit2',
  queue_openecg_rpeak: 'Queue OpenECG R-peak',
  queue_openecg_est: 'Queue OpenECG QRS',
  queue_yolo_est: 'Queue YOLO-1D',
  queue_semiseg_est: 'Queue SemiSeg',
};

export const COLORS = {
  atr: '#1f77b4', man: '#d62728', q1c: '#2ca02c',
  q2c: '#ff7f0e', pu0: '#9467bd', pu1: '#8c564b',
  pu: '#7f7f7f', delineation: '#17becf', user: '#ff6347',
};

export const SYMBOL_MAP = {
  '(': 'triangle-left', 'p': 'star', ')': 'triangle-right',
  'N': 'circle', 't': 'diamond', 'u': 'hexagram', '|': 'x',
  'C': 'circle', 'X': 'x', 'K': 'diamond', 'O': 'star',
  'E': 'hexagram', 'Y': 'triangle-left', 'S': 'triangle-right',
};
