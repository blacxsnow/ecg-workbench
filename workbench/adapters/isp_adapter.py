"""ISP Delineation Dataset adapter — loads annotations from CSV tuples."""

import ast
import csv
import wfdb
import numpy as np
from pathlib import Path
from .base import DatasetAdapter, Annotation


_isp_ann_caches = {}


def _load_isp_csv(path):
    path = Path(path)
    if path in _isp_ann_caches:
        return _isp_ann_caches[path]
    cache = {}
    for split in ['train', 'test']:
        csv_path = path / f'{split}_isp_delineation_data.csv'
        if not csv_path.exists():
            continue
        with open(csv_path) as f:
            for row in csv.DictReader(f):
                key = f'{split}_data/{row["file_name"]}'
                cache[key] = ast.literal_eval(row['target'])
    _isp_ann_caches[path] = cache
    return cache


class ISPAdapter(DatasetAdapter):

    @classmethod
    def detect(cls, path):
        path = Path(path)
        if not path.is_dir():
            return False
        for split in ['train', 'test']:
            if (path / f'{split}_isp_delineation_data.csv').exists():
                return True
        return False

    def list_records(self, query=None, limit=None, offset=0):
        recs = []
        for sub in ['train_data', 'test_data']:
            d = self.path / sub
            if d.exists():
                for f in sorted(d.glob('*.dat')):
                    recs.append(f'{sub}/{f.stem}')
        return self._filter_records(recs, query, limit, offset)

    def load_signal(self, record):
        sig, fields = wfdb.rdsamp(str(self.path / record))
        units = list(fields.get('units') or [])
        if units and str(units[0]).strip().lower() == 'mkv':
            # ISP stores microvolts under the non-standard label "mkv".
            # Normalise to millivolts for display and downstream use.
            sig = np.asarray(sig, dtype=np.float64) / 1000.0
            fields = dict(fields)
            fields['units'] = ['mV'] * len(units)
            comments = list(fields.get('comments') or [])
            comments.append('ISP mkv converted to mV (1 mkv = 1 uV)')
            fields['comments'] = comments
        return sig, fields

    def load_annotations(self, record):
        cache = _load_isp_csv(self.path)
        target = cache.get(record)
        if not target:
            return {}
        samples, symbols, chans = [], [], []
        wave_map = {0: 'p', 1: 'N', 2: 't'}
        for typ, onset, offset in target:
            mid = (onset + offset) // 2
            samples.extend([onset, mid, offset])
            symbols.extend(['(', wave_map.get(typ, 'u'), ')'])
            chans.extend([0, 0, 0])
        ann = Annotation(samples, symbols, chans, fs=1000)
        return {'delineation': ann}
