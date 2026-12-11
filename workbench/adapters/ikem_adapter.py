"""IKEM 1.0.0 adapter — lazy HDF5 reader.

IKEM ships three HDF5 parts with ``tracings`` of shape ``(N, 4096, 8)`` int16
and a scale of 4.88 µV/LSB.  The eight stored leads are, in file order:

    V1, V2, V3, V4, V5, V6, II, I

There are no beat or boundary annotations and no diagnostic labels.
"""

from __future__ import annotations

import csv
from pathlib import Path

import h5py
import numpy as np

from .base import DatasetAdapter

IKEM_LEADS = ["V1", "V2", "V3", "V4", "V5", "V6", "II", "I"]
IKEM_FS = 500
IKEM_UV_PER_LSB = 4.88
IKEM_MV_PER_LSB = IKEM_UV_PER_LSB / 1000.0

_INDEX_CACHE: dict[Path, dict[int, tuple[str, int, int]]] = {}
_METADATA_CACHE: dict[Path, dict[int, dict]] = {}


def _build_index(root: Path) -> dict[int, tuple[str, int, int]]:
    if root in _INDEX_CACHE:
        return _INDEX_CACHE[root]
    index: dict[int, tuple[str, int, int]] = {}
    for path in sorted(root.glob("exams_part_*.hdf5")):
        with h5py.File(path, "r") as handle:
            exam_ids = np.asarray(handle["exam_id"][:], dtype=np.int64)
            lengths = np.asarray(handle["real_lengths"][:], dtype=np.int32)
        for position, exam_id in enumerate(exam_ids):
            index[int(exam_id)] = (
                path.name,
                position,
                int(lengths[position]) if position < len(lengths) else 0,
            )
    _INDEX_CACHE[root] = index
    return index


def _load_metadata(root: Path) -> dict[int, dict]:
    if root in _METADATA_CACHE:
        return _METADATA_CACHE[root]
    metadata: dict[int, dict] = {}
    path = root / "exams.csv"
    if path.exists():
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                try:
                    exam_id = int(row["exam_id"])
                except (KeyError, TypeError, ValueError):
                    continue
                metadata[exam_id] = row
    _METADATA_CACHE[root] = metadata
    return metadata


class IKEMAdapter(DatasetAdapter):
    @classmethod
    def detect(cls, path) -> bool:
        path = Path(path)
        return path.is_dir() and any(path.glob("exams_part_*.hdf5")) and (path / "exams.csv").exists()

    def list_records(self, query=None, limit=None, offset=0):
        index = _build_index(self.path)
        records = [str(exam_id) for exam_id in sorted(index)]
        return self._filter_records(records, query, limit, offset)

    def count_records(self, query=None):
        return len(_build_index(self.path))

    def load_signal(self, record):
        try:
            exam_id = int(record)
        except (TypeError, ValueError):
            raise ValueError(f"IKEM record must be an integer exam_id, got {record!r}")
        index = _build_index(self.path)
        if exam_id not in index:
            raise KeyError(f"IKEM exam_id not found: {exam_id}")
        filename, position, real_length = index[exam_id]
        with h5py.File(self.path / filename, "r") as handle:
            raw = np.asarray(handle["tracings"][position], dtype=np.float64)
        length = real_length if 0 < real_length <= raw.shape[0] else raw.shape[0]
        signal_mv = raw[:length] * IKEM_MV_PER_LSB

        fields = {
            "fs": IKEM_FS,
            "sig_len": int(length),
            "n_sig": len(IKEM_LEADS),
            "sig_name": list(IKEM_LEADS),
            "units": ["mV"] * len(IKEM_LEADS),
            "comments": [
                "IKEM 1.0.0",
                "8 reduced leads: V1-V6, II, I",
                "int16 scale: 4.88 uV/LSB; displayed values converted to mV",
            ],
            "record_name": str(exam_id),
        }
        return signal_mv, fields

    def load_annotations(self, record):
        # IKEM 1.0.0 contains no beat or boundary annotations.
        return {}

    def get_diagnosis(self, record):
        metadata = _load_metadata(self.path)
        try:
            row = metadata.get(int(record))
        except (TypeError, ValueError):
            row = None
        if not row:
            return None
        result = {}
        for key, label in [
            ("acquisition_date", "Acquisition date"),
            ("age", "Age"),
            ("is_male", "Sex"),
            ("weight", "Weight"),
            ("height", "Height"),
            ("ventricular_rate", "Ventricular rate"),
            ("atrial_rate", "Atrial rate"),
        ]:
            value = row.get(key)
            if value in (None, "", "-1"):
                continue
            if key == "is_male":
                value = "M" if str(value) == "1" else "F"
            result[label] = value
        return result or None
