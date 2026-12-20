from __future__ import annotations

import asyncio
from types import SimpleNamespace

import analyzer


def test_primary_analysis_is_unavailable_without_groq_key(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    result = asyncio.run(analyzer.analyze_job_posting("sample posting", ""))

    assert result.available is False
    assert result.verdict == "UNAVAILABLE"
    assert result.summary == "Unavailable: GROQ_API_KEY is not configured"
    assert result.red_flags == []


def test_primary_analysis_uses_configured_model_and_hides_provider_error(
    monkeypatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("GROQ_MODEL", "test-model-id")
    received = {}

    class ModelNotFound(Exception):
        status_code = 404

    class FailingGroq:
        def __init__(self, api_key: str, **kwargs) -> None:
            received["client_kwargs"] = kwargs
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.fail)
            )

        async def fail(self, **kwargs):
            received["model"] = kwargs["model"]
            raise ModelNotFound("private provider details")

    monkeypatch.setattr(analyzer, "AsyncGroq", FailingGroq)

    result = asyncio.run(analyzer.analyze_job_posting("sample posting", ""))

    assert received["model"] == "test-model-id"
    assert received["client_kwargs"]["timeout"] == 4.0
    assert received["client_kwargs"]["max_retries"] == 0
    assert result.available is False
    assert result.summary == "Unavailable: configured model is unavailable"
    assert "private provider details" not in result.summary


def test_evidence_reanalysis_does_not_fall_back_to_primary(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")

    class FailingGroq:
        def __init__(self, api_key: str) -> None:
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.fail)
            )

        async def fail(self, **kwargs):
            raise RuntimeError("private provider details")

    async def primary_should_not_run(*args, **kwargs):
        raise AssertionError("evidence re-analysis must not silently fall back")

    monkeypatch.setattr(analyzer, "AsyncGroq", FailingGroq)
    monkeypatch.setattr(analyzer, "analyze_job_posting", primary_should_not_run)

    result = asyncio.run(
        analyzer.reanalyze_with_evidence("sample posting", "", {"role": "test"})
    )

    assert result.available is False
    assert result.summary == "Unavailable: provider request failed"


def test_absence_of_salary_or_recruiter_email_is_not_a_red_flag() -> None:
    flags = [
        "Salary not disclosed",
        "No recruiter email listed",
        "Requests Aadhaar and bank details before interview",
    ]

    assert analyzer._filter_absence_only_flags(flags) == [flags[2]]
