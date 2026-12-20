import os
import json
import logging
from groq import AsyncGroq
from pydantic import BaseModel, ValidationError
from integration_status import (
    record_integration_error,
    record_integration_success,
)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


class CorporateIntelLookupError(Exception):
    """A safe, user-facing reason that intelligence lookup could not complete."""


class CorporateIntel(BaseModel):
    name: str
    official_domain: str
    official_hq: str
    email_pattern: str
    is_verified: bool
    description: str
    verification_note: str = "AI-generated suggestion; not independently verified."

async def get_corporate_intelligence(query: str) -> CorporateIntel:
    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        raise CorporateIntelLookupError("GROQ_API_KEY is not configured.")
    
    prompt = f"""You are an OSINT Corporate Intelligence Analyst.
Provide a cautious, unverified company information suggestion for the company: "{query}"
Do not claim that anything is verified. Do not invent a domain, headquarters, or email convention.
If you do not know a field with high confidence, return "Unknown" for that field.
All output is an AI estimate and has not been checked against an authoritative registry or website.

Respond ONLY in valid JSON format. Do not include markdown or explanations.
JSON Schema:
{{
  "name": "<official company name>",
  "official_domain": "<possible domain or Unknown>",
  "official_hq": "<possible headquarters or Unknown>",
  "email_pattern": "<possible email convention or Unknown>",
  "is_verified": false,
  "description": "<1 sentence company summary>"
}}
"""

    try:
        client = AsyncGroq(api_key=api_key)
        model = os.environ.get("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip()
        if not model:
            model = DEFAULT_GROQ_MODEL
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=500
        )
        
        # Strip potential markdown backticks
        content = response.choices[0].message.content.strip()
        if content.startswith("```json"):
            content = content[7:-3]
        elif content.startswith("```"):
            content = content[3:-3]
        
        data = json.loads(content)
        # Model output is not an authoritative registry or ownership check.
        data["is_verified"] = False
        result = CorporateIntel(**data)
        record_integration_success("groq")
        record_integration_success("search")
        return result
    except Exception as error:
        status_code = getattr(error, "status_code", None)
        if status_code in (401, 403):
            reason = "Groq rejected the API key or model access."
        elif status_code == 404:
            reason = "The configured Groq model is unavailable."
        elif status_code == 429:
            reason = "Groq rate limit or quota reached."
        elif isinstance(error, (json.JSONDecodeError, ValidationError)):
            reason = "Groq returned invalid company data."
        elif "timeout" in type(error).__name__.casefold():
            reason = "Groq request timed out."
        elif "connection" in type(error).__name__.casefold():
            reason = "Could not connect to Groq."
        else:
            reason = "Groq intelligence request failed."

        logging.getLogger(__name__).warning(
            "Corporate intelligence lookup failed: %s (%s)",
            reason,
            type(error).__name__,
        )
        record_integration_error("groq", reason)
        record_integration_error("search", reason)
        raise CorporateIntelLookupError(reason) from None
