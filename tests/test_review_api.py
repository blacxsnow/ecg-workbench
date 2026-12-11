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
    monkeypatch.setenv("ECG_LEAD_DECISIONS", str(tmp_path / "leads.json"))
    review._QUEUE_CACHE.clear()
    review._DECISION_CACHE.clear()
    with app.test_client() as test_client:
        yield test_client
    review._QUEUE_CACHE.clear()
    review._DECISION_CACHE.clear()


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


def test_lead_decision_requires_confirmation_without_signal(client):
    payload = {
        "db": "chapman",
        "record": "WFDBRecords/01/014/JS00459",
        "lead": "V6",
        "lead_index": 11,
        "flags": "flatline",
        "available_leads": [
            "I", "II", "III", "aVR", "aVL", "aVF",
            "V1", "V2", "V3", "V4", "V5", "V6",
        ],
        "flagged_leads": ["V6"],
        "decision": "exclude",
    }
    response = client.post("/api/review/lead", json=payload)
    assert response.status_code == 200
    result = response.get_json()
    assert result["requires_confirmation"] is True
    assert result["confirmed"] is False
    assert result["auto_status"] == "unknown"

    response = client.post("/api/review/lead", json={**payload, "confirm": True})
    assert response.status_code == 200
    result = response.get_json()
    assert result["requires_confirmation"] is False
    assert result["confirmed"] is True

    queue = client.get("/api/review?priority=1").get_json()
    assert queue["rows"][0]["lead_decision"] == "exclude"
    assert queue["rows"][0]["lead_confirmed"] is True
    assert queue["lead_stats"]["training_dropped"] == 1

    export = client.get("/api/review/leads/export")
    assert export.status_code == 200
    assert "WFDBRecords/01/014/JS00459" in export.get_data(as_text=True)
    assert "true" in export.get_data(as_text=True)


def test_lead_decision_validation(client):
    response = client.post(
        "/api/review/lead",
        json={"db": "chapman", "record": "x", "lead": "V6", "decision": "approved"},
    )
    assert response.status_code == 400


def test_default_review_lead_finds_saved_lead_decision(tmp_path, monkeypatch):
    queue = tmp_path / "queue.csv"
    status = tmp_path / "status.json"
    leads = tmp_path / "leads.json"
    rows = [
        {
            "db": "georgia",
            "record": "g1/E00001",
            "lead": "II",
            "lead_index": "1",
            "lead_default": "true",
            "dataset": "cohort",
            "record_uid": "challenge:georgia/g1/E00001",
            "flags": "outlier_median_rms",
            "priority": "0",
        },
    ]
    with queue.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    monkeypatch.setenv("ECG_REVIEW_QUEUE", str(queue))
    monkeypatch.setenv("ECG_REVIEW_STATUS", str(status))
    monkeypatch.setenv("ECG_LEAD_DECISIONS", str(leads))
    review._QUEUE_CACHE.clear()
    review._DECISION_CACHE.clear()

    with app.test_client() as test_client:
        response = test_client.post(
            "/api/review/lead",
            json={
                "db": "georgia",
                "record": "g1/E00001",
                "lead": "I",
                "lead_index": 0,
                "flags": "outlier_median_rms",
                "decision": "include",
            },
        )
        assert response.status_code == 200

        payload = test_client.get("/api/review?db=georgia&limit=10").get_json()
        row = payload["rows"][0]
        assert row["lead_decision"] == "include"
        assert row["lead"] == "I"
        assert row["lead_index"] == 0

    review._QUEUE_CACHE.clear()
    review._DECISION_CACHE.clear()
