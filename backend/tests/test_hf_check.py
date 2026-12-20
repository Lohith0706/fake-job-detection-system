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
    assert "Hugging Face unavailable: request error" in result["detail"]
    assert "Device or resource busy" not in result["detail"]


def test_hf_check_uses_router_zero_shot_api_and_clears_error(monkeypatch) -> None:
    monkeypatch.setenv("HF_TOKEN", "unit-test-placeholder")
    monkeypatch.setattr(hf_check, "record_integration_error", lambda *args: None)
    successes = []
    monkeypatch.setattr(hf_check, "record_integration_success", lambda *args: successes.append(args))
    request = {}

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return [{
                "sequence": "job post",
                "labels": ["fraudulent job posting", "legitimate job posting"],
                "scores": [0.91, 0.09],
            }]

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_value, traceback):
            return False

        async def post(self, url, **kwargs):
            request["url"] = url
            request.update(kwargs)
            return Response()

    monkeypatch.setattr(hf_check.httpx, "AsyncClient", lambda **kwargs: Client())
    result = asyncio.run(hf_check.check_job_scam_hf("A" * 60))

    assert request["url"] == "https://router.huggingface.co/hf-inference/models/facebook/bart-large-mnli"
    assert request["json"]["parameters"]["candidate_labels"] == [
        "fraudulent job posting", "legitimate job posting"
    ]
    assert result["status"] == "fail"
    assert "91% fraud risk" in result["detail"]
    assert successes == [("hugging_face",)]
