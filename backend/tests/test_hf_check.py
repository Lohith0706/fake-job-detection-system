from __future__ import annotations

import asyncio

from checks import hf_check


def test_hf_check_reports_os_errors_without_exposing_raw_exception(monkeypatch) -> None:
    monkeypatch.setenv("HF_API_KEY", "unit-test-placeholder")

    class BusyClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_value, traceback):
            return False

        async def post(self, *args, **kwargs):
            raise OSError(16, "Device or resource busy")

    monkeypatch.setattr(hf_check.httpx, "AsyncClient", lambda **kwargs: BusyClient())

    result = asyncio.run(hf_check.check_job_scam_hf("x" * 60))

    assert result["status"] == "unknown"
    assert result["detail"].startswith(
        "Hugging Face request unavailable (temporary network/provider error)."
    )
    assert "Device or resource busy" not in result["detail"]
