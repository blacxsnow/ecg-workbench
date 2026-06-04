"""MIMIC-IV ECG adapter — reads per-patient RECORDS files from deep directory tree."""

import wfdb
from pathlib import Path
from .base import DatasetAdapter, Annotation


class MIMICIVAdapter(DatasetAdapter):

    @classmethod
    def detect(cls, path):
        path = Path(path)
        if not path.is_dir():
            return False
        files_dir = path / 'files'
        if not files_dir.is_dir():
            return False
        for patient_dir in files_dir.iterdir():
            if patient_dir.is_dir() and (patient_dir / 'RECORDS').exists():
                return True
        return False

    def _iter(self, query=None):
        files_dir = self.path / 'files'
        if not files_dir.is_dir():
            return
        q = query.lower() if query else ''
        for patient_dir in sorted(files_dir.iterdir()):
            if not patient_dir.is_dir():
                continue
            rec_file = patient_dir / 'RECORDS'
            if not rec_file.exists():
                continue
            with open(rec_file) as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    full = f'files/{patient_dir.name}/{line}'
                    if q and q not in full.lower():
                        continue
                    yield full

    def list_records(self, query=None, limit=None, offset=0):
        records = []
        total = 0
        for full in self._iter(query):
            total += 1
            if offset > 0 and total <= offset:
                continue
            if limit and len(records) >= limit:
                continue
            records.append(full)
        return records, total

    def count_records(self, query=None):
        total = 0
        for _ in self._iter(query):
            total += 1
        return total

    def load_signal(self, record):
        sig, fields = wfdb.rdsamp(str(self.path / record))
        return sig, fields

    def load_annotations(self, record):
        return {}
