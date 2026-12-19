import os
import httpx
import asyncio
import logging
from integration_status import record_integration_error, record_integration_success

async def check_job_scam_hf(
    job_text: str, local_ml: dict | None = None
) -> dict:
    def unavailable(reason: str, detail: str) -> dict:
        if local_ml is not None:
            probability = local_ml["probability"]
            top_terms = local_ml["top_terms"]
            return {
                "name": "Ensemble AI Classifier",
                "status": (
                    "fail" if probability >= 70
                    else "unknown" if probability >= 40
                    else "pass"
                ),
                "detail": (
                    f"Local ML model: {probability:.0f}% likelihood of fake. "
                    f"Top terms: {', '.join(top_terms[:3]) or 'n/a'}. "
                    f"(Hugging Face unavailable: {reason})"
                )
            }
        return {
            "name": "Ensemble AI Classifier",
            "status": "unknown",
            "detail": f"{detail} (Hugging Face unavailable: {reason})"
        }

    if not job_text or len(job_text) < 50:
        return {
            "name": "Ensemble AI Classifier",
            "status": "unknown",
            "detail": "Insufficient content for specialized ML analysis."
        }

    api_key = os.environ.get("HF_API_KEY", "")
    if not api_key:
        return unavailable("no API key", "HuggingFace API key missing. Secondary AI analysis skipped.")

    # Model: elise-pfeiffer/job-posting-scam-detection (Stable and high-accuracy)
    model_id = "elise-pfeiffer/job-posting-scam-detection"
    # Legacy endpoint being redirected or router endpoint
    hf_url = f"https://api-inference.huggingface.co/models/{model_id}"

    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            headers = {"Authorization": f"Bearer {api_key}"}
            # The model expects raw text and returns classification labels
            payload = {"inputs": job_text[:1000]} # Limit text for speed
            response = await client.post(hf_url, headers=headers, json=payload)

        if response.status_code == 503:
            record_integration_error("hugging_face", "Hugging Face model is warming up.")
            return unavailable("HTTP 503", "HuggingFace model is warming up. Please re-run the scan in 20 seconds.")

        if response.status_code in [404, 410]:
            record_integration_error("hugging_face", "Hugging Face model is unavailable.")
            if local_ml is not None:
                return unavailable(f"HTTP {response.status_code}", "")
            # HACKATHON SAFE: Fallback to local heuristic engine if HF is deprecated/missing
            scam_keywords = ["whatsapp", "daily pay", "no experience", "tg link", "telegram", "crypto"]
            matches = [kw for kw in scam_keywords if kw in job_text.lower()]
            if len(matches) > 0:
                return {
                    "name": "Ensemble AI Classifier",
                    "status": "fail",
                    "detail": f"INTERNAL_HEURISTIC: Identified suspicious scam patterns: {', '.join(matches[:2])}. (Hugging Face unavailable: HTTP {response.status_code})"
                }
            return {
                "name": "Ensemble AI Classifier",
                "status": "pass",
                "detail": f"INTERNAL_HEURISTIC: No high-risk textual patterns detected in description. (Hugging Face unavailable: HTTP {response.status_code})"
            }

        if response.status_code != 200:
            record_integration_error(
                "hugging_face",
                f"Hugging Face returned HTTP {response.status_code}.",
            )
            return unavailable(f"HTTP {response.status_code}", f"Model Offline (Status: {response.status_code}).")

        result = response.json()
        
        # Output format is usually [[{"label": "LABEL_0", "score": 0.99}, {"label": "LABEL_1", "score": 0.01}]]
        # LABEL_0 is typically non-scam, LABEL_1 is scam (depending on the model's training)
        # For this specific model: LABEL_0 is Real, LABEL_1 is Fake
        
        # Let's handle the list structure
        if isinstance(result, list) and len(result) > 0:
            predictions = result[0]
            scam_pred = next((p for p in predictions if p["label"] == "LABEL_1"), None)
            real_pred = next((p for p in predictions if p["label"] == "LABEL_0"), None)

            if scam_pred:
                record_integration_success("hugging_face")
                score = scam_pred["score"]
                if score > 0.7:
                    if not real_pred:
                        record_integration_error(
                            "hugging_face", "Hugging Face returned unexpected prediction data."
                        )
                        return unavailable("bad format", "Model returned unexpected data format.")

                    record_integration_success("hugging_face")
                    return {
                        "name": "Ensemble AI Classifier",
                        "status": "fail",
                        "detail": f"DISTILBERT model reports high confidence ({int(score*100)}%) that this text matches scam templates."
                    }
                elif score > 0.4:
                    record_integration_error(
                        "hugging_face", "Hugging Face returned unexpected prediction data."
                    )
                    return {
                        "name": "Ensemble AI Classifier",
                        "status": "unknown",
                        "detail": f"Secondary AI reports moderate suspicion ({int(score*100)}%)."
                    }

            return {
                "name": "Ensemble AI Classifier",
                "status": "pass",
                "detail": f"Validated by secondary ML model (Real score: {int(real_pred['score']*100)}%)."
            }

        return unavailable("bad format", "Model returned unexpected data format.")

    except (httpx.RequestError, OSError) as error:
        record_integration_error(
            "hugging_face", "Hugging Face request unavailable (temporary network/provider error)."
        )
        logging.getLogger(__name__).warning(
            "Hugging Face inference request failed (%s)", type(error).__name__
        )
        reason = "timeout" if isinstance(error, (httpx.TimeoutException, asyncio.TimeoutError)) else "request error"
        return unavailable(reason, "Hugging Face request unavailable (temporary network/provider error).")
    except Exception as error:
        record_integration_error(
            "hugging_face", "Hugging Face response could not be processed."
        )
        logging.getLogger(__name__).warning(
            "Hugging Face inference response failed (%s)", type(error).__name__
        )
        return unavailable("bad response", "Hugging Face response could not be processed.")

if __name__ == "__main__":
    async def run_test():
        if not os.environ.get("HF_API_KEY"):
            print("ERROR: Set HF_API_KEY environment variable before running test.")
            return
        print(await check_job_scam_hf("Looking for data entry clerk, earn 5000 dollars daily..."))

    asyncio.run(run_test())
