"""Plain data types shared by every module in jobguard.

Stdlib only. Everything is immutable so signals cannot mutate each other's
inputs or outputs.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping, Optional, Protocol, Tuple, runtime_checkable

SALARY_PERIODS = ("hour", "day", "month", "year")


class Verdict(str, Enum):
    SAFE = "SAFE"
    SUSPICIOUS = "SUSPICIOUS"
    LIKELY_SCAM = "LIKELY_SCAM"


class Confidence(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass(frozen=True)
class JobPosting:
    """Input to the algorithm. Only title and description are required.

    Missing optional fields must never crash a signal. Empty strings for the
    required fields are allowed (the rules signal flags them as vague).
    """

    title: str
    description: str
    company_name: Optional[str] = None
    company_website: Optional[str] = None
    contact_email: Optional[str] = None
    contact_links: Tuple[str, ...] = ()
    location: Optional[str] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_currency: Optional[str] = None  # None means INR
    salary_period: Optional[str] = None  # one of SALARY_PERIODS
    source_url: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.title, str) or not isinstance(self.description, str):
            raise TypeError("title and description must be strings")
        # Accept any iterable of links, store as a tuple (frozen dataclass).
        links = self.contact_links
        if isinstance(links, str):
            links = (links,)
        object.__setattr__(self, "contact_links", tuple(links or ()))
        if self.salary_period is not None and self.salary_period not in SALARY_PERIODS:
            raise ValueError(
                f"salary_period must be one of {SALARY_PERIODS} or None, got {self.salary_period!r}"
            )


@dataclass(frozen=True)
class Reason:
    """One human-readable finding. `code` is stable and machine-readable."""

    signal: str
    code: str
    message: str
    points: float = 0.0
    evidence: str = ""


@dataclass(frozen=True)
class SignalResult:
    """What every signal returns.

    score is 0-100 (higher = riskier) or None, meaning "this signal could not
    produce a score". None is never treated as safe.
    """

    score: Optional[float]
    reasons: Tuple[Reason, ...] = ()

    def __post_init__(self) -> None:
        if self.score is not None:
            if isinstance(self.score, bool) or not isinstance(self.score, (int, float)):
                raise TypeError(f"score must be a number or None, got {type(self.score).__name__}")
            if math.isnan(self.score) or not (0.0 <= self.score <= 100.0):
                raise ValueError(f"score must be within 0-100, got {self.score!r}")
        object.__setattr__(self, "reasons", tuple(self.reasons))

    @classmethod
    def unavailable(cls) -> "SignalResult":
        return cls(score=None)


@runtime_checkable
class Signal(Protocol):
    """A signal turns a posting into a SignalResult. It must not import other signals."""

    name: str

    def analyze(self, posting: JobPosting) -> SignalResult: ...


@dataclass(frozen=True)
class Assessment:
    """Final output of assess()."""

    risk_score: int
    verdict: Verdict
    confidence: Confidence
    reasons: Tuple[Reason, ...]
    # signal name -> raw score, or None if unavailable. Includes every signal that ran.
    components: Mapping[str, Optional[float]] = field(default_factory=dict)
    # signal name -> renormalized weight actually applied (available signals only).
    weights_used: Mapping[str, float] = field(default_factory=dict)
