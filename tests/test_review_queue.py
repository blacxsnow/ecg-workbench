"""Tests for the Workbench review queue."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

WORKBENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKBENCH))

from workbench import review  # noqa: E402


def _write_queue(path: Path) -> None:
    rows = [
        {
            "db": "chapman",
            "record": "WFDBRecords/01/014/JS00459",
            "lead": "V6",
            "lead_index": "11",
            "dataset": "cohort",
            "record_uid": "chapman:JS00459",
            "flags": "flatline",
            "priority": "1",
            "max_p2p": "3.5",
            "max_abs": "2.3",
            "rail_samples": "0",
            "nonfinite_samples": "0",
        },
        {
            "db": "mimic",
            "record": "files/p1000/p10000032/s40689238/40689238",
            "lead": "V1",
            "lead_index": "6",
            "dataset": "mimic",
            "record_uid": "mimic:40689238",
            "flags": "digital_rail|outlier_max_p2p",
            "priority": "1",
            "max_p2p": "10.0",
            "max_abs": "8.0",
            "rail_samples": "42",
            "nonfinite_samples": "0",
        },
        {
            "db": "ikem",
            "record": "100363",
            "lead": "V5",
            "lead_index": "4",
            "dataset": "ikem",
            "record_uid": "ikem:100363",
            "flags": "extreme_amplitude",
            "priority": "0",
            "max_p2p": "40.0",
            "max_abs": "21.0",
            "rail_samples": "0",
            "nonfinite_samples": "0",
        },
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def queue(tmp_path, monkeypatch):
    path = tmp_path / "queue.csv"
    status = tmp_path / "status.json"
    _write_queue(path)
    monkeypatch.setenv("ECG_REVIEW_QUEUE", str(path))
    monkeypatch.setenv("ECG_REVIEW_STATUS", str(status))
    review._QUEUE_CACHE.clear()
    yield path, status
    review._QUEUE_CACHE.clear()


def test_load_and_filter_queue(queue):
    path, _ = queue
    loaded_path, rows = review.load_queue()
    assert loaded_path == path
    assert len(rows) == 3
    assert rows[0]["flag_list"] == ["flatline"]
    assert rows[1]["priority"] is True
    assert rows[2]["lead_index"] == 4

    priority = review.filter_queue(rows, priority=True)
    assert [row["db"] for row in priority] == ["chapman", "mimic"]

    rail = review.filter_queue(rows, flag="digital_rail")
    assert [row["db"] for row in rail] == ["mimic"]

    search = review.filter_queue(rows, q="ikem")
    assert [row["record"] for row in search] == ["100363"]


def test_stats_and_status_roundtrip(queue):
    _, status_path = queue
    _, rows = review.load_queue()

    stats = review.queue_stats(rows)
    assert stats["total"] == 3
    assert stats["priority_total"] == 2
    assert stats["reviewed"] == 0

    review.set_review_status("mimic", "files/p1000/p10000032/s40689238/40689238", "reviewed")
    statuses = review.status_map()
    assert statuses["mimic::files/p1000/p10000032/s40689238/40689238"] == "reviewed"
    assert status_path.exists()

    stats = review.queue_stats(rows, statuses)
    assert stats["reviewed"] == 1
    assert stats["priority_done"] == 1

    unreviewed = review.filter_queue(rows, status="unreviewed", statuses=statuses)
    assert len(unreviewed) == 2

    review.set_review_status("mimic", "files/p1000/p10000032/s40689238/40689238", "pending")
    assert review.status_map() == {}


def test_status_rejects_unknown_value(queue):
    with pytest.raises(ValueError):
        review.set_review_status("ikem", "100363", "approved")


def test_missing_queue_is_not_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("ECG_REVIEW_QUEUE", str(tmp_path / "absent.csv"))
    monkeypatch.setenv("ECG_REVIEW_STATUS", str(tmp_path / "status.json"))
    review._QUEUE_CACHE.clear()
    path, rows = review.load_queue()
    assert path is not None
    assert rows == []
