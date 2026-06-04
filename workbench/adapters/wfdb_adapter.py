"""WFDB-based dataset adapter — reads any PhysioNet/ WFDB-compatible dataset."""

import wfdb
import numpy as np
from pathlib import Path
from .base import DatasetAdapter, Annotation


_PTB_FIELDS = [
    'age', 'sex', 'ECG date', 'Diagnose', 'Reason for admission',
    'Acute infarction (localization)', 'Former infarction (localization)',
    'Additional diagnoses', 'Number of coronary vessels involved',
    'Infarction date (acute)',
]

_COMMON_ANN_EXTS = ['atr', 'man', 'q1c', 'q2c', 'pu0', 'pu1', 'pu', 'pwave', 'qrs']


def _parse_hea_diagnosis(comments):
    """Parse .hea comment lines into structured diagnosis dict."""
    diag = {}
    for line in comments:
        line = line.strip()
        if ':' in line:
            key, val = line.split(':', 1)
            key = key.strip().lower()
            val = val.strip()
            if val and val != 'n/a':
                diag[key] = val
    return diag if diag else None


class WFDBAdapter(DatasetAdapter):

    @classmethod
    def detect(cls, path):
        """Detect WFDB datasets by RECORDS file or .hea files.

        Does NOT match directories that have more specific format
        indicators handled by other adapters.
        """
        path = Path(path)
        if not path.is_dir():
            return False

        # Exclude directories handled by more specific adapters
        if (path / 'ConditionNames_SNOMED-CT.csv').exists():
            return False  # MatWFDBAdapter
        if (path / 'ptbxl_database.csv').exists():
            return False  # PTBXLAdapter
        if (path / 'train_isp_delineation_data.csv').exists():
            return False  # ISPAdapter
        if (path / 'test_isp_delineation_data.csv').exists():
            return False  # ISPAdapter

        files_dir = path / 'files'
        if files_dir.is_dir():
            for patient_dir in files_dir.iterdir():
                if patient_dir.is_dir() and (patient_dir / 'RECORDS').exists():
                    return False  # MIMICIVAdapter
                break

        if (path / 'RECORDS').exists():
            return True
        if len(list(path.glob('*.hea'))) > 0:
            return True
        if len(list(path.glob('**/*.hea'))) > 0:
            return True
        return False

    def list_records(self, query=None, limit=None, offset=0):
        rec_file = self.path / 'RECORDS'
        if rec_file.exists():
            with open(rec_file) as f:
                recs = [l.strip() for l in f if l.strip() and not l.startswith('#')]
        else:
            recs = []
            for sub in sorted(self.path.iterdir()):
                if sub.is_dir():
                    for f in sorted(sub.glob('*.dat')):
                        recs.append(f'{sub.name}/{f.stem}')
        return self._filter_records(recs, query, limit, offset)

    def load_signal(self, record):
        full_path = self.path / record
        if not full_path.with_suffix('.hea').exists():
            parent = full_path.parent
            stem = full_path.name
            for pad in [2, 3, 4]:
                candidate = parent / f'{str(int(stem)).zfill(pad)}'
                if candidate.with_suffix('.hea').exists():
                    full_path = candidate
                    break
        sig, fields = wfdb.rdsamp(str(full_path))
        return sig, fields

    def load_annotations(self, record):
        anns = {}
        sig_names = None
        try:
            _, fields = wfdb.rdsamp(str(self.path / record), sampto=1)
            sig_names = fields['sig_name']
        except Exception:
            pass

        if sig_names is not None:
            for lead_name in sig_names:
                try:
                    ann = wfdb.rdann(str(self.path / record), lead_name.lower())
                    if ann is not None and ann.sample is not None and len(ann.sample) > 0:
                        anns[lead_name.lower()] = ann
                except Exception:
                    pass

        for ext in _COMMON_ANN_EXTS:
            try:
                ann = wfdb.rdann(str(self.path / record), ext)
                if ann is not None and ann.sample is not None and len(ann.sample) > 0:
                    anns[ext] = ann
            except Exception:
                pass

        return anns

    def get_diagnosis(self, record):
        try:
            _, fields = wfdb.rdsamp(str(self.path / record), sampto=1)
            return _parse_hea_diagnosis(fields.get('comments', []))
        except Exception:
            return None
