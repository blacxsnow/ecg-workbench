"""PTB-XL adapter — loads diagnosis from ptbxl_database.csv + scp_statements.csv."""

import csv
import ast
from pathlib import Path
from .base import DatasetAdapter, Annotation


_CSV_CACHES = {}
_SCP_CACHES = {}


def _load_ptbxl_csv(path):
    path = Path(path)
    if path in _CSV_CACHES:
        return _CSV_CACHES[path]
    db = {}
    csv_path = path / 'ptbxl_database.csv'
    if not csv_path.exists():
        return db
    with open(csv_path) as f:
        for row in csv.DictReader(f):
            lr_key = row['filename_lr']
            hr_key = row['filename_hr']
            entry = {k: v for k, v in row.items() if k not in ('filename_lr', 'filename_hr')}
            entry['scp_codes'] = ast.literal_eval(row['scp_codes'])
            db[lr_key] = entry
            db[hr_key] = entry
    _CSV_CACHES[path] = db
    return db


def _load_scp_statements(path):
    path = Path(path)
    if path in _SCP_CACHES:
        return _SCP_CACHES[path]
    mapping = {}
    csv_path = path / 'scp_statements.csv'
    if not csv_path.exists():
        return mapping
    with open(csv_path) as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            code = row[0].strip() if len(row) > 0 else ''
            if not code:
                continue
            mapping[code] = {
                'description': row[1].strip() if len(row) > 1 else '',
                'diagnostic_class': row[5].strip() if len(row) > 5 else '',
                'diagnostic_subclass': row[6].strip() if len(row) > 6 else '',
            }
    _SCP_CACHES[path] = mapping
    return mapping


class PTBXLAdapter(DatasetAdapter):

    def __init__(self, path):
        super().__init__(path)
        self._csv = _load_ptbxl_csv(self.path)
        self._scp = _load_scp_statements(self.path)

    @classmethod
    def detect(cls, path):
        path = Path(path)
        if not path.is_dir():
            return False
        if (path / 'ptbxl_database.csv').exists() and (path / 'scp_statements.csv').exists():
            return True
        return False

    def list_records(self, query=None, limit=None, offset=0):
        rec_file = self.path / 'RECORDS'
        if not rec_file.exists():
            return [], 0
        with open(rec_file) as f:
            recs = [l.strip() for l in f if l.strip() and not l.startswith('#')]
        return self._filter_records(recs, query, limit, offset)

    def load_signal(self, record):
        import wfdb
        sig, fields = wfdb.rdsamp(str(self.path / record))
        return sig, fields

    def load_annotations(self, record):
        return {}

    def get_diagnosis(self, record):
        row = self._csv.get(record)
        if not row:
            return None
        scp = row.get('scp_codes', {})
        resolved = []
        for code, confidence in sorted(scp.items(), key=lambda x: -x[1]):
            info = self._scp.get(code, {})
            resolved.append({
                'code': code,
                'confidence': confidence,
                'diagnostic_class': info.get('diagnostic_class', ''),
                'description': info.get('description', ''),
            })
        return {
            'age': row.get('age'),
            'sex': row.get('sex'),
            'report': row.get('report', ''),
            'scp_codes': resolved,
            'strat_fold': row.get('strat_fold'),
        }
