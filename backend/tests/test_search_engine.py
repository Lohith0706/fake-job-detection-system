from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
import search_engine
from fastapi.testclient import TestClient

import main


client = TestClient(main.app)


def test_search_reports_missing_groq_key(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(search_engine.CorporateIntelLookupError) as error:
        asyncio.run(search_engine.get_corporate_intelligence("Tata Motors"))

    assert str(error.value) == "GROQ_API_KEY is not configured."


def test_search_uses_configured_model_and_explains_model_not_found(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("GROQ_MODEL", "test-model-id")
    received = {}

    class ModelNotFound(Exception):
        status_code = 404

    class FailingGroq:
        def __init__(self, api_key: str) -> None:
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.fail)
            )

        async def fail(self, **kwargs):
            received["model"] = kwargs["model"]
            raise ModelNotFound("private provider details")

    monkeypatch.setattr(search_engine, "AsyncGroq", FailingGroq)

    with pytest.raises(search_engine.CorporateIntelLookupError) as error:
        asyncio.run(search_engine.get_corporate_intelligence("Tata Motors"))

    assert received["model"] == "test-model-id"
    assert str(error.value) == "The configured Groq model is unavailable."
    assert "private provider details" not in str(error.value)


def test_search_route_returns_safe_failure_reason(monkeypatch) -> None:
    async def fail_lookup(query: str):
        raise search_engine.CorporateIntelLookupError(
            "The configured Groq model is unavailable."
        )

    monkeypatch.setattr(search_engine, "get_corporate_intelligence", fail_lookup)

    response = client.post("/search/intelligence", json={"query": "Tata Motors"})

    assert response.status_code == 200
    assert response.json() == {
        "status": "error",
        "message": "The configured Groq model is unavailable.",
    }


def test_search_never_marks_language_model_output_as_verified(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")

    class FakeGroq:
        def __init__(self, api_key: str) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        async def create(self, **kwargs):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='''{
              "name": "Invented Company",
              "official_domain": "invented.example",
              "official_hq": "Unknown",
              "email_pattern": "Unknown",
              "is_verified": true,
              "description": "Unverified generated description."
            }'''))])

    monkeypatch.setattr(search_engine, "AsyncGroq", FakeGroq)
    result = asyncio.run(search_engine.get_corporate_intelligence("Invented Company"))

    assert result.is_verified is False
    assert "not independently verified" in result.verification_note
