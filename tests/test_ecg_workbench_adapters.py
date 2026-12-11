"""Tests for the workbench dataset adapters."""

from __future__ import annotations

import sys
from pathlib import Path

import h5py
import numpy as np

WORKBENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKBENCH))

from workbench.adapters.ikem_adapter import IKEMAdapter  # noqa: E402


def test_ikem_adapter_reads_hdf5_and_converts_to_mv(tmp_path) -> None:
    root = tmp_path / "ikem"
    root.mkdir()
    (root / "exams.csv").write_text(
        "exam_id,acquisition_date,patient_id,age,is_male,weight,height,"
        "ventricular_rate,atrial_rate\n"
        "1,2020-01-01,hashed-patient,50,1,-1,-1,60,60\n",
        encoding="utf-8",
    )
    with h5py.File(root / "exams_part_1.hdf5", "w") as handle:
        handle.create_dataset("exam_id", data=np.array([1], dtype=np.int32))
        handle.create_dataset("real_lengths", data=np.array([4], dtype=np.int16))
        handle.create_dataset(
            "tracings",
            data=np.full((1, 4, 8), 100, dtype=np.int16),
        )

    assert IKEMAdapter.detect(root)
    adapter = IKEMAdapter(root)
    assert adapter.count_records() == 1
    assert adapter.list_records()[0] == ["1"]

    signal, fields = adapter.load_signal("1")
    assert signal.shape == (4, 8)
    assert fields["fs"] == 500
    assert fields["units"] == ["mV"] * 8
    assert fields["sig_name"] == ["V1", "V2", "V3", "V4", "V5", "V6", "II", "I"]
    assert np.isclose(signal[0, 0], 100 * 4.88 / 1000.0)
    assert adapter.load_annotations("1") == {}
    assert adapter.get_diagnosis("1")["Age"] == "50"
