"""API tests for the Workbench review queue."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

WORKBENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKBENCH))

from workbench import review  # noqa: E402
from workbench.app import app  # noqa: E402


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
        },
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def client(tmp_path, monkeypatch):
    queue = tmp_path / "queue.csv"
    status = tmp_path / "status.json"
    _write_queue(queue)
    monkeypatch.setenv("ECG_REVIEW_QUEUE", str(queue))
    monkeypatch.setenv("ECG_REVIEW_STATUS", str(status))
    review._QUEUE_CACHE.clear()
    with app.test_client() as test_client:
        yield test_client
    review._QUEUE_CACHE.clear()


def test_review_endpoint_filters_and_marks(client):
    response = client.get("/api/review?priority=1&limit=10")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["configured"] is True
    assert payload["total"] == 1
    assert payload["rows"][0]["db"] == "chapman"
    assert payload["stats"]["priority_total"] == 1

    response = client.post(
        "/api/review/status",
        json={
            "db": "chapman",
            "record": "WFDBRecords/01/014/JS00459",
            "status": "reviewed",
        },
    )
    assert response.status_code == 200
    assert response.get_json()["status"] == "reviewed"

    response = client.get("/api/review?priority=1&status=unreviewed")
    payload = response.get_json()
    assert payload["total"] == 0
    assert payload["stats"]["reviewed"] == 1

    response = client.get("/api/review/export")
    assert response.status_code == 200
    assert "reviewed" in response.get_data(as_text=True)


def test_review_status_validation(client):
    response = client.post(
        "/api/review/status",
        json={"db": "ikem", "record": "100363", "status": "approved"},
    )
    assert response.status_code == 400
