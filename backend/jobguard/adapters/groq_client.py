"""Groq chat-completion adapter."""
from __future__ import annotations

from typing import Protocol

from .. import config as cfg


class LLMClientError(Exception):
    """A Groq SDK request failed or returned an unusable response."""


class ChatClient(Protocol):
    def complete(self, *, system_prompt: str, user_prompt: str) -> str: ...


class GroqChatClient:
    """Small adapter boundary around the synchronous Groq SDK."""

    def __init__(
        self,
        api_key: str,
        model: str = cfg.GROQ_MODEL,
        timeout: float = cfg.LLM_TIMEOUT_SECONDS,
        sdk_client=None,
    ) -> None:
        if sdk_client is None:
            from groq import Groq

            sdk_client = Groq(api_key=api_key, timeout=timeout)
        self._client = sdk_client
        self._model = model

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        from groq import APIError

        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=256,
            )
            content = response.choices[0].message.content
        except (
            APIError,
            TimeoutError,
            OSError,
            AttributeError,
            IndexError,
            TypeError,
        ) as exc:
            raise LLMClientError("Groq request failed") from exc

        if not isinstance(content, str) or not content.strip():
            raise LLMClientError("Groq returned an empty response")
        return content
