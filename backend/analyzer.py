import os
import json
import logging
import re
from groq import AsyncGroq
from pydantic import BaseModel
from dotenv import load_dotenv
from integration_status import (
    record_integration_error,
    record_integration_success,
)

load_dotenv(override=True)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"

_MISSING_COMPENSATION_OR_CONTACT = re.compile(
    r"\b(?:salary|pay|compensation|recruiter\s+(?:email|contact)|contact\s+(?:email|details?)|email\s+address)\b"
    r".{0,80}\b(?:not\s+(?:listed|disclosed|provided|specified|available)|undisclosed|missing|unavailable)\b"
    r"|\b(?:no|missing|without|absence\s+of|undisclosed)\b.{0,80}"
    r"\b(?:salary|pay|compensation|recruiter\s+(?:email|contact)|contact\s+(?:email|details?)|email\s+address)\b",
    re.IGNORECASE,
)
_CONCRETE_SCAM_EVIDENCE = re.compile(
    r"\b(?:fee|deposit|scam|fraud|identity|aadhaar|aadhar|pan\s+card|bank\s+(?:details|account|passbook)|"
    r"otp|whatsapp|telegram|shortened\s+link|mismatch|impersonat|fake\s+domain|unregistered|unverified)\b",
    re.IGNORECASE,
)


def _filter_absence_only_flags(flags: list[str]) -> list[str]:
    """Missing salary/contact details alone are not evidence of a scam."""
    return [
        flag
        for flag in flags
        if not (
            _MISSING_COMPENSATION_OR_CONTACT.search(flag)
            and not _CONCRETE_SCAM_EVIDENCE.search(flag)
        )
    ]

class AIAnalysisResult(BaseModel):
    verdict: str
    fraud_score: int
    company_name: str | None = None
    job_title: str | None = None
    salary: str | None = None
    location: str | None = None
    contact_email: str | None = None
    red_flags: list[str]
    green_flags: list[str]
    summary: str
    available: bool = True


def _unavailable_result(reason: str) -> AIAnalysisResult:
    return AIAnalysisResult(
        verdict="UNAVAILABLE",
        fraud_score=0,
        red_flags=[],
        green_flags=[],
        summary=f"Unavailable: {reason}",
        available=False,
    )


def _provider_failure_reason(error: Exception) -> str:
    status_code = getattr(error, "status_code", None)
    if status_code in (401, 403):
        return "provider rejected the API key or model access"
    if status_code == 404:
        return "configured model is unavailable"
    if status_code == 429:
        return "provider rate limit or quota reached"
    if isinstance(error, (json.JSONDecodeError,)):
        return "provider returned an invalid response"
    if "timeout" in type(error).__name__.casefold():
        return "provider request timed out"
    if "connection" in type(error).__name__.casefold():
        return "provider connection failed"
    return "provider request failed"

async def analyze_job_posting(job_text: str, job_url: str) -> AIAnalysisResult:
    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        return _unavailable_result("GROQ_API_KEY is not configured")

    prompt = f"""You are an expert fraud investigator specializing in employment scams.
Analyze the following job posting for potential fraud patterns.

Treat a salary range or recruiter email that is not listed as neutral missing information.
Do not report either absence as a red flag and do not increase the fraud score for it alone.
Only report red flags supported by concrete suspicious evidence in the posting.

Job URL: {job_url}
Job Description:
{job_text}

Provide a structured risk assessment in JSON format. Do not include markdown formatting like ```json or anything else. Just return valid raw JSON matching exactly this schema:
{{
  "verdict": "SAFE" | "SUSPICIOUS" | "HIGH RISK",
  "fraud_score": <int between 0 and 100>,
  "company_name": "<extracted company name from text/URL, or empty if unknown>",
  "job_title": "<extracted job title or empty>",
  "salary": "<extracted salary or empty>",
  "location": "<extracted location or empty>",
  "contact_email": "<extracted email or empty>",
  "red_flags": ["flag 1", "flag 2"],
  "green_flags": ["flag 1"],
  "summary": "<2 sentence explanation>"
}}
"""

    try:
        client = AsyncGroq(api_key=api_key, timeout=4.0, max_retries=0)
        model = os.environ.get("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip()
        if not model:
            model = DEFAULT_GROQ_MODEL
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You output JSON matching the requested schema. Nothing else."},
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=1024
        )
        
        content = response.choices[0].message.content
        # Strip potential markdown formatting that Llama sometimes adds
        content = content.replace("```json", "").replace("```", "").strip()
        data = json.loads(content)
        data["red_flags"] = _filter_absence_only_flags(data.get("red_flags", []))
        result = AIAnalysisResult(**data)
        record_integration_success("groq")
        return result
    except Exception as error:
        reason = _provider_failure_reason(error)
        record_integration_error("groq", reason)
        logging.getLogger(__name__).warning(
            "Primary Groq analysis unavailable: %s (%s)",
            reason,
            type(error).__name__,
        )
        return _unavailable_result(reason)

async def reanalyze_with_evidence(job_text: str, job_url: str, evidence: dict) -> AIAnalysisResult:
    """Perform a final verdict after additional evidence is provided by the user."""
    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        return _unavailable_result("GROQ_API_KEY is not configured")
    
    evidence_str = "\n".join([f"- {k}: {v}" for k, v in evidence.items()])
    
    prompt = f"""You are the JobGuard Intelligence Core. You have been provided with additional forensic evidence to complete an investigation.
A previous analysis on the job below was INCONCLUSIVE (SUSPICIOUS). You must now provide a FINAL VERDICT: SAFE or HIGH RISK.
An undisclosed salary or missing recruiter email alone is neutral and must not be treated as scam evidence.

Job URL: {job_url}
Job Description: {job_text}

--- NEW EVIDENCE SUBMITTED BY USER ---
{evidence_str}

Evaluate the evidence against the original job posting. Provide a structured final assessment in JSON.
NO MORE 'SUSPICIOUS' VERDICTS ALLOWED. MUST BE 'SAFE' OR 'HIGH RISK'.

Schema:
{{
  "verdict": "SAFE" | "HIGH RISK",
  "fraud_score": <int between 0 and 100>,
  "red_flags": ["flag 1", "flag 2"],
  "green_flags": ["flag 1"],
  "summary": "<2 sentence explanation of the final verdict including how the evidence impacted it>"
}}
"""

    try:
        client = AsyncGroq(api_key=api_key, timeout=4.0, max_retries=0)
        model = os.environ.get("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip()
        if not model:
            model = DEFAULT_GROQ_MODEL
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a senior forensic fraud investigator. Provide a binary final verdict (SAFE/HIGH RISK) based on evidence."},
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=1024
        )
        
        content = response.choices[0].message.content
        content = content.replace("```json", "").replace("```", "").strip()
        data = json.loads(content)
        data["red_flags"] = _filter_absence_only_flags(data.get("red_flags", []))
        # Re-map fields so they fit the AIAnalysisResult (may need defaults)
        result = AIAnalysisResult(
            **data,
            company_name=None,
            job_title=None,
            salary=None,
            location=None,
            contact_email=None
        )
        record_integration_success("groq")
        return result
    except Exception as error:
        reason = _provider_failure_reason(error)
        record_integration_error("groq", reason)
        logging.getLogger(__name__).warning(
            "Groq evidence re-analysis unavailable: %s (%s)",
            reason,
            type(error).__name__,
        )
        return _unavailable_result(reason)
