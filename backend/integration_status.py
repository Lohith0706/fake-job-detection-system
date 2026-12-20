"""Best-effort integration state for health reporting without provider probes."""
from __future__ import annotations

import os
from threading import RLock
from typing import Dict

_LOCK = RLock()
_LAST_ERRORS: Dict[str, str] = {}
_INTEGRATIONS = ("groq", "hugging_face", "local_ml", "virus_total", "whois", "search")


def record_integration_error(name: str, message: str) -> None:
    if name not in _INTEGRATIONS:
        raise ValueError(f"unknown integration: {name}")
    safe_message = " ".join(message.split())[:160]
    with _LOCK:
        _LAST_ERRORS[name] = safe_message or "Integration request failed."


def record_integration_success(name: str) -> None:
    if name not in _INTEGRATIONS:
        raise ValueError(f"unknown integration: {name}")
    with _LOCK:
        _LAST_ERRORS.pop(name, None)


def get_integration_status() -> Dict[str, dict]:
    groq_configured = bool(os.environ.get("GROQ_API_KEY", "").strip())
    configured = {
        "groq": groq_configured,
        # Hosted Hugging Face inference is no longer used by job analysis.
        "hugging_face": False,
        "local_ml": True,
        "virus_total": bool(os.environ.get("VT_API_KEY", "").strip()),
        "whois": True,
        "search": groq_configured,
    }
    with _LOCK:
        last_errors = dict(_LAST_ERRORS)

    states: Dict[str, dict] = {}
    for name in _INTEGRATIONS:
        if name in last_errors:
            states[name] = {
                "status": "last_error",
                "message": last_errors[name],
            }
        else:
            states[name] = {
                "status": "configured" if configured[name] else "not_configured"
            }
    return states
