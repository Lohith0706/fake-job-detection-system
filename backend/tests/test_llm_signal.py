from __future__ import annotations

import json

import pytest

from jobguard import config
from jobguard.adapters.groq_client import GroqChatClient, LLMClientError
from jobguard.models import JobPosting, SignalResult
from jobguard.signals.llm import LLMSignal


class FakeChatClient:
    def __init__(self, response: str | Exception) -> None:
        self.response = response
        self.calls = 0

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_llm_signal_is_unavailable_by_default(monkeypatch) -> None:
    monkeypatch.setattr(config, "llm_signal_enabled", lambda: False)
    client = FakeChatClient('{"fraud_probability": 99, "reason": "fee"}')
    signal = LLMSignal(client=client)

    result = signal.analyze(JobPosting(title="Engineer", description="Apply"))

    assert result == SignalResult.unavailable()
    assert client.calls == 0


def test_llm_signal_scores_fake_response_when_enabled(monkeypatch) -> None:
    monkeypatch.setattr(config, "llm_signal_enabled", lambda: True)
    client = FakeChatClient(
        json.dumps({"fraud_probability": 82, "reason": "Requests a payment"})
    )
    result = LLMSignal(client=client).analyze(
        JobPosting(title="Engineer", description="Pay to apply")
    )

    assert result.score == 82.0
    assert result.reasons[0].signal == "llm"
    assert result.reasons[0].code == "LLM_FRAUD_RISK"


@pytest.mark.parametrize(
    "response",
    [
        TimeoutError("simulated timeout"),
        LLMClientError("simulated request failure"),
        "not-json",
        '{"fraud_probability": 101, "reason": "invalid range"}',
    ],
)
def test_llm_signal_returns_unavailable_on_failures(monkeypatch, response) -> None:
    monkeypatch.setattr(config, "llm_signal_enabled", lambda: True)
    client = FakeChatClient(response)

    assert LLMSignal(client=client).analyze(
        JobPosting(title="Engineer", description="Build software")
    ) == SignalResult.unavailable()


def test_llm_signal_requires_groq_key_before_creating_client(monkeypatch) -> None:
    monkeypatch.setattr(config, "llm_signal_enabled", lambda: True)
    monkeypatch.setattr(config, "groq_api_key", lambda: None)
    signal = LLMSignal()

    assert signal.analyze(
        JobPosting(title="Engineer", description="Build software")
    ) == SignalResult.unavailable()


def test_llm_settings_read_environment(monkeypatch) -> None:
    monkeypatch.delenv(config.LLM_ENABLE_ENV, raising=False)
    monkeypatch.delenv(config.GROQ_API_KEY_ENV, raising=False)
    assert config.llm_signal_enabled() is False
    assert config.groq_api_key() is None

    monkeypatch.setenv(config.LLM_ENABLE_ENV, "true")
    monkeypatch.setenv(config.GROQ_API_KEY_ENV, "unit-test-placeholder")
    assert config.llm_signal_enabled() is True
    assert config.groq_api_key() == "unit-test-placeholder"
    monkeypatch.setenv(config.GROQ_API_KEY_ENV, "   ")
    assert config.groq_api_key() is None


def test_groq_adapter_uses_sdk_without_making_a_network_call() -> None:
    class FakeCompletions:
        def create(self, **kwargs):
            self.kwargs = kwargs
            return type(
                "Response",
                (),
                {
                    "choices": [
                        type(
                            "Choice",
                            (),
                            {
                                "message": type(
                                    "Message",
                                    (),
                                    {"content": '{"fraud_probability": 25}'},
                                )()
                            },
                        )()
                    ]
                },
            )()

    completions = FakeCompletions()
    sdk_client = type(
        "SDKClient",
        (),
        {
            "chat": type(
                "Chat",
                (),
                {"completions": completions},
            )()
        },
    )()

    adapter = GroqChatClient(api_key="", sdk_client=sdk_client)

    assert adapter.complete(system_prompt="system", user_prompt="job") == (
        '{"fraud_probability": 25}'
    )
    assert completions.kwargs["response_format"] == {"type": "json_object"}
