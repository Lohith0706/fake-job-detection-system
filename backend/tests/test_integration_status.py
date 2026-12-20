from __future__ import annotations

import integration_status


def test_integration_status_uses_configuration_without_exposing_values(
    monkeypatch,
) -> None:
    monkeypatch.setattr(integration_status, "_LAST_ERRORS", {})
    monkeypatch.setenv("GROQ_API_KEY", "do-not-return-this")
    monkeypatch.delenv("HF_API_KEY", raising=False)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.setenv("VT_API_KEY", "another-private-value")

    states = integration_status.get_integration_status()

    assert states == {
        "groq": {"status": "configured"},
        "hugging_face": {"status": "not_configured"},
        "local_ml": {"status": "configured"},
        "virus_total": {"status": "configured"},
        "whois": {"status": "configured"},
        "search": {"status": "configured"},
    }
    assert "do-not-return-this" not in repr(states)
    assert "another-private-value" not in repr(states)


def test_integration_status_reports_last_error_and_clears_after_success(
    monkeypatch,
) -> None:
    monkeypatch.setattr(integration_status, "_LAST_ERRORS", {})
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")

    integration_status.record_integration_error("groq", "model is unavailable")
    assert integration_status.get_integration_status()["groq"] == {
        "status": "last_error",
        "message": "model is unavailable",
    }

    integration_status.record_integration_success("groq")
    assert integration_status.get_integration_status()["groq"] == {
        "status": "configured"
    }
