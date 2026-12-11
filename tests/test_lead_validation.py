"""Tests for window-aware lead decision validation."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

WORKBENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKBENCH))

from workbench import app as app_module  # noqa: E402


def _fields(fs=100, n_leads=12):
    names = ["I", "II", "III", "aVR", "aVL", "aVF",
             "V1", "V2", "V3", "V4", "V5", "V6"]
    return {
        "fs": fs,
        "sig_name": names[:n_leads],
        "units": ["mV"] * n_leads,
    }


def test_flatline_validation_uses_the_requested_window(monkeypatch):
    signal = np.zeros((2000, 12), dtype=float)
    signal[0:1000, 2] = np.linspace(-0.5, 0.5, 1000)
    # lead III is flat in the centre/second 10 s window only
    fields = _fields()
    monkeypatch.setattr(
        app_module, "_cached_signal",
        lambda db, record: (signal, fields, {}),
    )

    first = app_module._validate_lead_decision(
        "x", "y", "III", 2, "flatline", segment=0
    )
    second = app_module._validate_lead_decision(
        "x", "y", "III", 2, "flatline", segment=1
    )

    assert first["auto_status"] == "not_reproduced"
    assert second["auto_status"] == "confirmed"
    assert second["checks"]["flatline"] is True


def test_amplitude_validation_uses_the_full_record(monkeypatch):
    signal = np.zeros((2000, 12), dtype=float)
    # Full-record p2p is 21 mV, but no 10 s segment reaches 20 mV.
    signal[0:1000, 1] = np.linspace(0.0, 10.0, 1000)
    signal[1000:2000, 1] = np.linspace(11.0, 21.0, 1000)
    fields = _fields()
    monkeypatch.setattr(
        app_module, "_cached_signal",
        lambda db, record: (signal, fields, {}),
    )

    result = app_module._validate_lead_decision(
        "x", "y", "II", 1, "extreme_amplitude", segment=0
    )
    assert result["auto_status"] == "confirmed"
    assert result["checks"]["extreme_amplitude"] is True


def test_rail_validation_uses_the_audit_rail_value(monkeypatch):
    signal = np.zeros((1000, 12), dtype=float)
    signal[:, 1] = np.linspace(-1.0, 1.0, 1000)
    signal[500:505, 1] = 5.12
    fields = _fields()
    monkeypatch.setattr(
        app_module, "_cached_signal",
        lambda db, record: (signal, fields, {}),
    )

    result = app_module._validate_lead_decision(
        "x", "y", "II", 1, "digital_rail", segment=0,
        rail_samples=5, max_abs_hint=5.12,
    )
    assert result["auto_status"] == "confirmed"
    assert result["checks"]["digital_rail"] is True
