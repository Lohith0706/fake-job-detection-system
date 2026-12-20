from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

import main
import integration_status
from jobguard import config
import jobguard.assess as assess_module
from jobguard.models import Assessment, Confidence, Reason, Verdict


client = TestClient(main.app)


def test_health_endpoint_remains_available(monkeypatch) -> None:
    monkeypatch.setattr(integration_status, "_LAST_ERRORS", {})
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")
    monkeypatch.delenv("HF_API_KEY", raising=False)
    monkeypatch.delenv("VT_API_KEY", raising=False)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "jobguard-api",
        "integrations": {
            "groq": {"status": "configured"},
            "hugging_face": {"status": "not_configured"},
            "local_ml": {"status": "configured"},
            "virus_total": {"status": "not_configured"},
            "whois": {"status": "configured"},
            "search": {"status": "configured"},
        },
    }


def test_assess_endpoint_returns_json_assessment(monkeypatch) -> None:
    expected = Assessment(
        risk_score=70,
        verdict=Verdict.LIKELY_SCAM,
        confidence=Confidence.LOW,
        reasons=(
            Reason(
                signal="rules",
                code="UPFRONT_FEE",
                message="Requests a fee",
                points=40.0,
            ),
        ),
        components={"rules": 70.0, "ml": None},
        weights_used={"rules": 1.0},
    )
    monkeypatch.setattr(main, "assess", lambda posting: expected)

    response = client.post(
        "/assess",
        json={
            "title": "Engineer",
            "description": "Pay a fee to apply",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "risk_score": 70,
        "verdict": "LIKELY_SCAM",
        "confidence": "LOW",
        "reasons": [
            {
                "signal": "rules",
                "code": "UPFRONT_FEE",
                "message": "Requests a fee",
                "points": 40.0,
                "evidence": "",
            }
        ],
        "components": {"rules": 70.0, "ml": None},
        "weights_used": {"rules": 1.0},
    }


def test_assess_endpoint_runs_core_signals_without_network(monkeypatch) -> None:
    monkeypatch.setattr(config, "llm_signal_enabled", lambda: False)
    assess_module._get_signals.cache_clear()
    try:
        response = client.post(
            "/assess",
            json={
                "title": "Software Engineer",
                "description": "Build and maintain software systems.",
            },
        )
    finally:
        assess_module._get_signals.cache_clear()

    assert response.status_code == 200
    body = response.json()
    assert set(body["components"]) == {"rules", "ml", "company", "salary"}
    assert body["components"]["company"] is None
    assert body["components"]["salary"] is None
    assert body["components"]["ml"] is not None
    assert "company" not in body["weights_used"]


def test_assess_extracts_email_and_website_only_when_not_provided(monkeypatch) -> None:
    expected = Assessment(
        risk_score=10,
        verdict=Verdict.SAFE,
        confidence=Confidence.HIGH,
        reasons=(),
        components={},
        weights_used={},
    )
    received = {}

    def capture_posting(posting):
        received["posting"] = posting
        return expected

    monkeypatch.setattr(main, "assess", capture_posting)

    response = client.post(
        "/assess",
        json={
            "title": "Engineer",
            "description": (
                "Apply using hiring@example.org at https://example.org/careers."
            ),
        },
    )

    assert response.status_code == 200
    assert received["posting"].contact_email == "hiring@example.org"
    assert received["posting"].company_website == "https://example.org/careers"


def test_assess_extracts_labeled_job_fields_from_single_text_box(monkeypatch) -> None:
    expected = Assessment(
        risk_score=10,
        verdict=Verdict.SAFE,
        confidence=Confidence.HIGH,
        reasons=(),
        components={},
        weights_used={},
    )
    received = {}
    monkeypatch.setattr(main, "assess", lambda posting: (received.setdefault("posting", posting), expected)[1])

    response = client.post(
        "/assess",
        json={
            "title": "",
            "description": (
                "COMPANY: Example Systems Pvt Ltd\n"
                "JOB TITLE: Financial Analyst\n"
                "LOCATION: Pune, Maharashtra 411001\n"
                "SALARY: INR 12-16 LPA"
            ),
        },
    )

    assert response.status_code == 200
    assert received["posting"].company_name == "Example Systems Pvt Ltd"
    assert received["posting"].title == "Financial Analyst"
    assert received["posting"].location == "Pune, Maharashtra 411001"


def test_vercel_mount_exposes_health_and_assess_under_api(monkeypatch) -> None:
    expected = Assessment(
        risk_score=25,
        verdict=Verdict.SAFE,
        confidence=Confidence.LOW,
        reasons=(),
        components={"rules": 25.0},
        weights_used={"rules": 1.0},
    )
    monkeypatch.setattr(main, "assess", lambda posting: expected)
    entry_path = Path(__file__).resolve().parents[2] / "api" / "index.py"
    spec = importlib.util.spec_from_file_location("jobguard_vercel_api", entry_path)
    assert spec is not None and spec.loader is not None
    vercel_api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vercel_api)
    vercel_client = TestClient(vercel_api.app)

    assert vercel_client.get("/api/health").status_code == 200
    response = vercel_client.post(
        "/api/assess",
        json={"title": "Engineer", "description": "Build software"},
    )

    assert response.status_code == 200
    assert response.json()["risk_score"] == 25
