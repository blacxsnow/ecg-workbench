"""Abstract base class for all dataset adapters."""

from abc import ABC, abstractmethod
from pathlib import Path
import numpy as np


class Annotation:
    """Lightweight annotation container compatible with WFDB annotation objects."""

    def __init__(self, sample, symbol, chan=None, aux_note=None, fs=None):
        self.sample = np.asarray(sample, dtype=int)
        self.symbol = list(symbol) if isinstance(symbol, (list, np.ndarray)) else [symbol]
        self.chan = np.asarray(chan or [0] * len(self.sample), dtype=int)
        self.aux_note = list(aux_note or [''] * len(self.sample))
        self.fs = fs or 0


def _json_signal(values):
    """Convert a numeric array to JSON-safe values (NaN/inf -> null)."""

    array = np.asarray(values, dtype=float)
    return [None if not np.isfinite(value) else float(value) for value in array]


class DatasetAdapter(ABC):
    """Abstract base for ECG dataset adapters.

    Subclasses must implement the abstract methods and provide a *detect*
    classmethod so the application can auto-discover datasets.
    """

    def __init__(self, path):
        self.path = Path(path)

    @classmethod
    def detect(cls, path):
        """Return True if *path* contains data this adapter can read."""
        raise NotImplementedError

    @abstractmethod
    def list_records(self, query=None, limit=None, offset=0):
        """Return (records_subset, total_count) tuple.

        *query* — case-insensitive substring filter (optional)
        *limit* — max records to return (optional)
        *offset* — starting index for pagination (optional)
        """

    def count_records(self, query=None):
        """Return total number of records matching *query*."""
        records, total = self.list_records(query=query)
        return total

    @abstractmethod
    def load_signal(self, record):
        """Return (signal_ndarray, fields_dict). signal: shape (n_samples, n_leads)."""

    @abstractmethod
    def load_annotations(self, record):
        """Return dict of {source_name: Annotation}."""

    def _filter_records(self, records, query, limit=None, offset=0):
        if query:
            q = query.lower()
            records = [r for r in records if q in r.lower()]
        total = len(records)
        records = records[offset:]
        if limit is not None:
            records = records[:limit]
        return records, total

    def get_metadata(self, record):
        """Return dict with record-level metadata."""
        sig, fields = self.load_signal(record)
        fs = fields['fs']
        sig_names = fields['sig_name']
        seg_samples = int(fs * 10)
        n_segments = (sig.shape[0] + seg_samples - 1) // seg_samples
        anns = self.load_annotations(record)
        return {
            'leads': list(sig_names),
            'fs': int(fs),
            'n_samples': int(sig.shape[0]),
            'duration_min': float(sig.shape[0] / fs / 60),
            'n_segments': int(n_segments),
            'annotation_sources': list(anns.keys()),
        }

    def get_diagnosis(self, record):
        """Return structured diagnosis/label dict or None if unavailable."""
        return None

    def get_segment(self, record, lead_idx, seg_idx, seg_sec=10):
        """Return signal segment + filtered annotations for one lead + segment."""
        sig, fields = self.load_signal(record)
        fs = fields['fs']
        seg_samples = int(fs * seg_sec)
        total = sig.shape[0]
        seg_start = seg_idx * seg_samples
        seg_end = min(seg_start + seg_samples, total)

        lead_sig = sig[:, lead_idx][seg_start:seg_end]
        time_axis = np.arange(len(lead_sig)) / fs

        anns = self.load_annotations(record)
        lead_names = {str(name).lower() for name in fields['sig_name']}
        current_lead = str(fields['sig_name'][lead_idx]).lower()
        seg_anns = {}
        for source, ann in anns.items():
            # Per-lead annotation files (e.g. LUDB .v1...v6) belong to one
            # lead only; global sources such as atr/man stay on every lead.
            if source.lower() in lead_names and source.lower() != current_lead:
                continue
            has_chan = ann.chan is not None and len(np.unique(ann.chan)) > 1
            filtered = self._filter_annotations(ann, seg_start, seg_end, lead_idx if has_chan else None)
            if filtered is not None and len(filtered.sample) > 0:
                seg_anns[source] = {
                    'sample': [int(s) for s in filtered.sample],
                    'time': [(s - seg_start) / fs for s in filtered.sample],
                    'symbol': filtered.symbol,
                    'chan': [int(c) for c in filtered.chan],
                }

        units = fields.get('units', '')
        if isinstance(units, (list, tuple, np.ndarray)):
            units = units[lead_idx] if lead_idx < len(units) else ''
        return {
            'signal': _json_signal(lead_sig),
            'time': time_axis.tolist(),
            'segment_start': int(seg_start),
            'segment_end': int(seg_end),
            'annotations': seg_anns,
            'fs': int(fs),
            'units': str(units or ''),
        }

    def _filter_annotations(self, ann, seg_start, seg_end, lead_idx=None):
        if ann is None or len(ann.sample) == 0:
            return None
        mask = (ann.sample >= seg_start) & (ann.sample < seg_end)
        if lead_idx is not None and ann.chan is not None:
            mask = mask & (ann.chan == lead_idx)
        if not np.any(mask):
            return None
        idx = np.where(mask)[0]
        filtered = Annotation([], [])
        filtered.sample = ann.sample[idx]
        filtered.symbol = [ann.symbol[i] for i in idx]
        filtered.chan = ann.chan[idx] if ann.chan is not None else np.zeros(len(idx), int)
        filtered.aux_note = [ann.aux_note[i] if ann.aux_note else '' for i in idx]
        filtered.fs = ann.fs
        return filtered
