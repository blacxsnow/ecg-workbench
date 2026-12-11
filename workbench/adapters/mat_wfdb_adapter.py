"""MAT-WFDB hybrid adapter for databases with .hea + .mat files (chapman, cpsc2020)."""

import csv
import wfdb
from pathlib import Path
from .base import DatasetAdapter, Annotation


_SNOMED_CACHE = {}


def _load_snomed_map(path):
    path = Path(path)
    if path in _SNOMED_CACHE:
        return _SNOMED_CACHE[path]
    mapping = {}
    csv_path = path / 'ConditionNames_SNOMED-CT.csv'
    if csv_path.exists():
        with open(csv_path, encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            reader.fieldnames = [n.strip().lstrip('\ufeff').rstrip('\r') for n in reader.fieldnames]
            for row in reader:
                row = {k.strip().lstrip('\ufeff').rstrip('\r'): v.strip() for k, v in row.items()}
                mapping[row['Snomed_CT']] = {
                    'acronym': row['Acronym Name'],
                    'name': row['Full Name'],
                }
    _SNOMED_CACHE[path] = mapping
    return mapping


def _parse_dx_comments(comments, snomed_map):
    diag = {}
    for line in comments:
        line = line.strip()
        if ':' not in line:
            continue
        key, val = line.split(':', 1)
        key = key.strip().lower()
        val = val.strip()
        if not val:
            continue
        if key == 'dx':
            codes = [c.strip() for c in val.split(',') if c.strip()]
            resolved = []
            for code in codes:
                info = snomed_map.get(code, {})
                resolved.append({
                    'code': code,
                    'acronym': info.get('acronym', ''),
                    'name': info.get('name', ''),
                })
            diag['dx_codes'] = resolved
        elif key in ('age', 'sex'):
            diag[key] = val
    return diag if diag.get('dx_codes') else None


class MatWFDBAdapter(DatasetAdapter):

    def __init__(self, path):
        super().__init__(path)
        self._snomed_map = _load_snomed_map(self.path)

    @classmethod
    def detect(cls, path):
        path = Path(path)
        if not path.is_dir():
            return False
        return (path / 'ConditionNames_SNOMED-CT.csv').exists()

    def list_records(self, query=None, limit=None, offset=0):
        rec_file = self.path / 'RECORDS'
        if not rec_file.exists():
            return [], 0
        records = []
        with open(rec_file) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                target = self.path / line
                if line.endswith('/') or target.is_dir():
                    # Chapman/CPSC-style RECORDS entries are directory prefixes.
                    for hea in sorted(target.rglob('*.hea')):
                        records.append(str(hea.relative_to(self.path)).removesuffix('.hea'))
                else:
                    records.append(line)
        return self._filter_records(records, query, limit, offset)

    def load_signal(self, record):
        sig, fields = wfdb.rdsamp(str(self.path / record))
        return sig, fields

    def load_annotations(self, record):
        return {}

    def get_diagnosis(self, record):
        try:
            _, fields = wfdb.rdsamp(str(self.path / record), sampto=1)
            return _parse_dx_comments(fields.get('comments', []), self._snomed_map)
        except Exception:
            return None
