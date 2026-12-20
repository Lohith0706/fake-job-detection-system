from __future__ import annotations

from types import SimpleNamespace

import groq
from fastapi.testclient import TestClient

import main


client = TestClient(main.app)


def test_chat_returns_friendly_reply_when_groq_key_is_missing(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    response = client.post("/chat", json={"message": "Hello", "history": []})

    assert response.status_code == 200
    assert response.json()["reply"] == main.CHAT_UNAVAILABLE_REPLY


def test_chat_uses_configured_groq_model(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")
    monkeypatch.setenv("GROQ_MODEL", "test-model-id")
    received = {}

    class FakeGroq:
        def __init__(self, api_key: str) -> None:
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.create)
            )

        async def create(self, **kwargs):
            received["model"] = kwargs["model"]
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Hello"))]
            )

    monkeypatch.setattr(groq, "AsyncGroq", FakeGroq)

    response = client.post("/chat", json={"message": "Hello", "history": []})

    assert response.status_code == 200
    assert response.json()["reply"] == "Hello"
    assert received["model"] == "test-model-id"


def test_chat_uses_current_default_model_when_not_configured(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    received = {}

    class FakeGroq:
        def __init__(self, api_key: str) -> None:
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.create)
            )

        async def create(self, **kwargs):
            received["model"] = kwargs["model"]
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Hello"))]
            )

    monkeypatch.setattr(groq, "AsyncGroq", FakeGroq)

    response = client.post("/chat", json={"message": "Hello", "history": []})

    assert response.status_code == 200
    assert received["model"] == main.DEFAULT_GROQ_MODEL


def test_chat_system_prompt_warns_against_sharing_sensitive_data(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")
    received = {}

    class FakeGroq:
        def __init__(self, api_key: str) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        async def create(self, **kwargs):
            received["messages"] = kwargs["messages"]
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Redact sensitive data."))]
            )

    monkeypatch.setattr(groq, "AsyncGroq", FakeGroq)
    response = client.post("/chat", json={"message": "How do I report a scam?", "history": []})

    assert response.status_code == 200
    system_prompt = received["messages"][0]["content"].casefold()
    assert "never advise a user to share or attach identity numbers" in system_prompt
    assert "redact sensitive information" in system_prompt


def test_job_scam_reporting_question_gets_safe_guidance_without_model(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    response = client.post(
        "/chat", json={"message": "How do I report a suspected job scam?", "history": []}
    )

    assert response.status_code == 200
    reply = response.json()["reply"].casefold()
    assert "redact identity numbers" in reply
    assert "never send those" in reply
    assert "include them" in reply


def test_chat_does_not_expose_provider_error(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "unit-test-placeholder")

    class FailingGroq:
        def __init__(self, api_key: str) -> None:
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.fail)
            )

        async def fail(self, **kwargs):
            raise RuntimeError("private provider error details")

    monkeypatch.setattr(groq, "AsyncGroq", FailingGroq)

    response = client.post("/chat", json={"message": "Hello", "history": []})

    assert response.status_code == 200
    assert response.json()["reply"] == main.CHAT_UNAVAILABLE_REPLY
    assert "private provider error details" not in response.text
