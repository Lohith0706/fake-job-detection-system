"""All tunable values live here (spec section 7).

Starting values from new-algorithm.md v1; to be tuned on labeled data
(spec section 9). When tuned, record the final values and the date in
TUNING_NOTE.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping, Optional, Tuple

TUNING_NOTE = "v1 starting values, untuned"


def _frozen(d: dict) -> Mapping:
    return MappingProxyType(dict(d))


# ---- Per-signal tables (consumed by later modules) -------------------------

# Points per rule code (spec 4.1). Regexes live in signals/rules.py.
RULE_POINTS: Mapping[str, int] = _frozen(
    {
        "UPFRONT_FEE": 40,
        "OFF_PLATFORM_CHAT": 20,
        "FREE_EMAIL_DOMAIN": 15,
        "EMAIL_DOMAIN_MISMATCH": 15,
        "URGENCY_LANGUAGE": 10,
        "NO_EXPERIENCE_HIGH_PAY": 15,
        "VAGUE_DUTIES": 10,
        "SENSITIVE_DATA_REQUEST": 35,
        "GUARANTEED_JOB": 15,
        "SHORTENED_LINKS": 10,
        "MISSING_COMPANY": 10,
        "EXCESSIVE_CAPS_PUNCT": 5,
    }
)

# Risk added by company checks (spec 4.3).
COMPANY_POINTS: Mapping[str, int] = _frozen(
    {
        "NO_WEBSITE_OR_UNREACHABLE": 30,
        "DOMAIN_UNDER_90_DAYS": 35,
        "DOMAIN_90_TO_365_DAYS": 15,
        "NO_HTTPS": 10,
        "EMAIL_DOMAIN_MISMATCH": 15,
        "COMPANY_NAME_NOT_ON_SITE": 10,
    }
)

# Salary ratio bands (spec 4.4): (max ratio inclusive, score). Last band is open-ended.
SALARY_RATIO_BANDS: Tuple[Tuple[float, float], ...] = (
    (1.5, 0.0),
    (2.5, 40.0),
    (4.0, 70.0),
)
SALARY_RATIO_TOP_SCORE = 100.0

# Period -> multiplier to monthly (decisions P8, P14).
PERIODS_PER_MONTH: Mapping[str, float] = _frozen(
    {"hour": 160.0, "day": 26.0, "month": 1.0, "year": 1.0 / 12.0}
)

# Network (spec 4.3).
LOOKUP_TIMEOUT_SECONDS = 3.0
CACHE_TTL_SECONDS = 24 * 60 * 60

# Optional Groq signal. It is disabled unless explicitly enabled in the
# environment; credentials are read at request time and are never configured
# as source-code values.
LLM_ENABLE_ENV = "JOBGUARD_LLM_ENABLED"
GROQ_API_KEY_ENV = "GROQ_API_KEY"
GROQ_MODEL = "llama-3.3-70b-versatile"
LLM_TIMEOUT_SECONDS = 3.0


def llm_signal_enabled() -> bool:
    return os.environ.get(LLM_ENABLE_ENV, "").strip().casefold() in {
        "1",
        "true",
        "yes",
    }


def groq_api_key() -> Optional[str]:
    value = os.environ.get(GROQ_API_KEY_ENV, "").strip()
    return value or None


# ---- Shared lookup data (rules and company signals) ------------------------

# Contact emails on these domains are personal mailboxes, not company ones.
FREE_EMAIL_DOMAINS = frozenset(
    {
        "gmail.com", "googlemail.com", "yahoo.com", "yahoo.in", "yahoo.co.in",
        "ymail.com", "outlook.com", "hotmail.com", "live.com", "msn.com",
        "rediffmail.com", "icloud.com", "me.com", "aol.com", "proton.me",
        "protonmail.com", "mail.com", "zoho.in", "gmx.com",
    }
)

# Link shorteners hide the real destination (SHORTENED_LINKS).
URL_SHORTENER_DOMAINS = frozenset(
    {
        "bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy",
        "shorturl.at", "ow.ly", "buff.ly", "tiny.cc", "rebrand.ly", "bl.ink",
        "t.ly", "s.id", "shorte.st", "adf.ly", "v.gd", "clck.ru",
    }
)

# Two-label public suffixes, so "acme.co.in" is the registrable domain rather
# than "co.in". Deliberately small (decision P16); extend when a miss shows up.
MULTI_PART_SUFFIXES = frozenset(
    {
        "co.in", "org.in", "net.in", "gov.in", "ac.in", "edu.in", "res.in",
        "nic.in", "firm.in", "gen.in", "ind.in",
        "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk",
        "com.au", "net.au", "org.au", "edu.au", "co.nz", "co.za", "com.sg",
        "com.my", "com.pk", "com.bd", "com.np", "co.jp", "com.br", "com.mx",
        "co.id", "com.ph", "com.hk", "co.ke", "com.ng", "ae.org",
    }
)

# ---- Salary-signal experience mapping (gap G8) ------------------------------
# Years of experience asked for -> level: <= ENTRY_MAX is entry, >= SENIOR_MIN is senior, else mid.
SALARY_ENTRY_MAX_YEARS = 2
SALARY_SENIOR_MIN_YEARS = 7

# ---- Rules-signal thresholds (spec 4.1) ------------------------------------

VAGUE_MIN_WORDS = 40  # descriptions shorter than this are "vague"
# "High pay" for a role that asks for no experience, in INR per month.
HIGH_PAY_NO_EXPERIENCE_MONTHLY_INR = 40000.0
# EXCESSIVE_CAPS_PUNCT: fires on any one of these.
CAPS_MIN_WORDS = 5  # ALL-CAPS words of 4+ letters ...
CAPS_MIN_RATIO = 0.15  # ... making up at least this share of 4+ letter words
EMOJI_MIN = 5


# ---- Combiner config -------------------------------------------------------

@dataclass(frozen=True)
class Config:
    # Base weights keyed by signal name. "llm" is optional and only applies when
    # that signal is passed to assess(); it is off by default (decision D2).
    weights: Mapping[str, float] = field(
        default_factory=lambda: _frozen(
            {"rules": 0.35, "ml": 0.30, "company": 0.25, "salary": 0.10, "llm": 0.05}
        )
    )

    # Verdict thresholds on the rounded integer score (spec 5).
    safe_max: int = 34  # 0..34 SAFE
    suspicious_max: int = 64  # 35..64 SUSPICIOUS, 65..100 LIKELY_SCAM

    # Hard floor (spec 5, step 1).
    floor_codes: Tuple[str, ...] = ("UPFRONT_FEE", "SENSITIVE_DATA_REQUEST")
    floor_score: float = 70.0

    # Agreement bonus (spec 5, step 2).
    agreement_threshold: float = 70.0
    agreement_min_signals: int = 2
    agreement_bonus: float = 10.0

    # Confidence: scores >= this are "scam side" (spec 5).
    side_split: float = 50.0

    # Reasons returned (spec 6).
    max_reasons: int = 6

    # Used only when no signal produced a score. The spec is silent here (gap G7);
    # a missing signal must not mean "safe", so this lands in SUSPICIOUS.
    no_signal_score: int = 50

    def __post_init__(self) -> None:
        if not self.weights:
            raise ValueError("weights must not be empty")
        for name, w in self.weights.items():
            if not (w > 0):
                raise ValueError(f"weight for {name!r} must be > 0, got {w!r}")
        if not (0 <= self.safe_max < self.suspicious_max < 100):
            raise ValueError("require 0 <= safe_max < suspicious_max < 100")
        if self.max_reasons < 1:
            raise ValueError("max_reasons must be >= 1")
        if self.agreement_min_signals < 1:
            raise ValueError("agreement_min_signals must be >= 1")
        if not (0 <= self.no_signal_score <= 100):
            raise ValueError("no_signal_score must be within 0-100")


DEFAULT_CONFIG = Config()
