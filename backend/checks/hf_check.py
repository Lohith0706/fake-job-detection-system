import asyncio
import logging
import os

import httpx

from integration_status import record_integration_error, record_integration_success


HF_ROUTER_URL = "https://router.huggingface.co/hf-inference/models/{}"
DEFAULT_MODEL_ID = "facebook/bart-large-mnli"


def check_local_ml(local_ml: dict | None) -> dict:
    """Return the packaged classifier result without a network or credit dependency."""
    if local_ml is None:
        return {
            "name": "Local ML Classifier",
            "status": "unknown",
            "detail": "Local text model is not available.",
        }
    probability = float(local_ml["probability"])
    top_terms = local_ml.get("top_terms") or []
    status = "fail" if probability >= 70 else "unknown" if probability >= 40 else "pass"
    return {
        "name": "Local ML Classifier",
        "status": status,
        "detail": (
            f"Offline text model estimates {probability:.0f}% fraud risk. "
            f"Top terms: {', '.join(top_terms[:3]) or 'no specific terms'}."
        ),
    }


def _unavailable(reason: str, local_ml: dict | None) -> dict:
    if local_ml is not None:
        probability = local_ml["probability"]
        top_terms = local_ml["top_terms"]
        detail = (
            f"Local ML model: {probability:.0f}% likelihood of fake. "
            f"Top terms: {', '.join(top_terms[:3]) or 'n/a'}. "
            f"(Hugging Face unavailable: {reason})"
        )
        status = "fail" if probability >= 70 else "unknown" if probability >= 40 else "pass"
    else:
        detail = f"Hugging Face text classification unavailable: {reason}."
        status = "unknown"
    return {"name": "Ensemble AI Classifier", "status": status, "detail": detail}


async def check_job_scam_hf(job_text: str, local_ml: dict | None = None) -> dict:
    if not job_text or len(job_text) < 50:
        return {
            "name": "Ensemble AI Classifier",
            "status": "unknown",
            "detail": "Insufficient content for specialized ML analysis.",
        }

    api_key = (os.environ.get("HF_TOKEN") or os.environ.get("HF_API_KEY") or "").strip()
    if not api_key:
        return _unavailable("no API key configured", local_ml)

    model_id = os.environ.get("HF_MODEL", DEFAULT_MODEL_ID).strip() or DEFAULT_MODEL_ID
    url = HF_ROUTER_URL.format(model_id)
    payload = {
        "inputs": job_text[:4000],
        "parameters": {
            "candidate_labels": ["fraudulent job posting", "legitimate job posting"],
            "multi_label": False,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0)) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
            )

        if response.status_code != 200:
            reason = f"HTTP {response.status_code}"
            record_integration_error("hugging_face", f"Hugging Face returned {reason}.")
            return _unavailable(reason, local_ml)

        result = response.json()
        # Zero-shot classification returns [{labels: [...], scores: [...]}].
        if isinstance(result, list) and result and isinstance(result[0], dict):
            result = result[0]
        if not isinstance(result, dict):
            raise ValueError("unexpected classification response")

        labels = result.get("labels")
        scores = result.get("scores")
        if not isinstance(labels, list) or not isinstance(scores, list) or len(labels) != len(scores):
            raise ValueError("unexpected classification response")
        probabilities = {str(label).casefold(): float(score) for label, score in zip(labels, scores)}
        scam_score = probabilities.get("fraudulent job posting")
        if scam_score is None or not 0 <= scam_score <= 1:
            raise ValueError("fraud label missing from classification response")

        record_integration_success("hugging_face")
        status = "fail" if scam_score >= 0.70 else "unknown" if scam_score >= 0.40 else "pass"
        detail = (
            f"Hugging Face zero-shot model estimates {scam_score * 100:.0f}% fraud risk. "
            "This is an AI signal and should be reviewed with the other checks."
        )
        return {"name": "Ensemble AI Classifier", "status": status, "detail": detail}

    except (httpx.RequestError, OSError) as error:
        record_integration_error(
            "hugging_face", "Hugging Face request unavailable (temporary network/provider error)."
        )
        logging.getLogger(__name__).warning(
            "Hugging Face inference request failed (%s)", type(error).__name__
        )
        reason = "timeout" if isinstance(error, (httpx.TimeoutException, asyncio.TimeoutError)) else "request error"
        return _unavailable(reason, local_ml)
    except (ValueError, TypeError, KeyError) as error:
        record_integration_error("hugging_face", "Hugging Face response could not be processed.")
        logging.getLogger(__name__).warning(
            "Hugging Face inference response failed (%s)", type(error).__name__
        )
        return _unavailable("bad response", local_ml)
