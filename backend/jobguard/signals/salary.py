"""Salary anomaly signal (spec 4.4).

Compares the offered monthly INR pay with a reference median for the role
(data/salary_reference.csv). Returns score None (never an exception) when the
salary is missing, not in INR, has no period, or the role is not in the table.

Experience level (gap G8): "no experience" means entry (spec); a senior/junior
word in the title or a "N years" requirement picks a level; otherwise the
highest median for the role is used, which is the least likely to accuse a real
employer.
"""
from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .. import config as cfg
from ..models import JobPosting, Reason, SignalResult
from ..patterns import NO_EXPERIENCE_RE, norm

SIGNAL_NAME = "salary"
LEVELS = ("entry", "mid", "senior")
REASON_CODE = "SALARY_ABOVE_MARKET"

# backend/jobguard/signals/salary.py -> backend/data/salary_reference.csv
DEFAULT_REFERENCE_PATH = Path(__file__).resolve().parents[2] / "data" / "salary_reference.csv"


@dataclass(frozen=True)
class SalaryReference:
    category: str
    level: str
    median_monthly: float
    keywords: Tuple[str, ...]


def load_reference(path: Path) -> List[SalaryReference]:
    """Read the reference CSV. A missing file gives an empty list (signal returns None).

    A malformed file raises ValueError, so bad data fails loudly at startup rather
    than silently producing wrong scores.
    """
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        lines = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    rows: List[SalaryReference] = []
    seen = set()
    for i, rec in enumerate(csv.DictReader(lines), start=1):
        try:
            category = rec["category"].strip().lower()
            level = rec["experience_level"].strip().lower()
            median = float(rec["median_monthly"])
            keywords = tuple(k.strip().lower() for k in rec["keywords"].split("|") if k.strip())
        except (KeyError, AttributeError, ValueError) as exc:
            raise ValueError(f"{path.name}: bad row {i}: {exc!r}") from exc
        if not category or level not in LEVELS:
            raise ValueError(f"{path.name}: row {i}: bad category or experience_level {level!r}")
        if not (median > 0) or math.isinf(median):
            raise ValueError(f"{path.name}: row {i}: median_monthly must be > 0")
        if not keywords:
            raise ValueError(f"{path.name}: row {i}: keywords must not be empty")
        if (category, level) in seen:
            raise ValueError(f"{path.name}: duplicate row for {category!r}/{level!r}")
        seen.add((category, level))
        rows.append(SalaryReference(category, level, median, keywords))
    return rows


# ---- experience level ------------------------------------------------------

_SENIOR_TITLE = re.compile(r"\b(?:senior|sr|lead|principal|head|director|architect)\b")
_ENTRY_TITLE = re.compile(r"\b(?:fresher|freshers|trainee|intern|internship|entry[\s-]level|junior|jr)\b")
_YEARS = (
    re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|to)\s*\d{1,2}\s*)?(?:years?|yrs?)\b(?:\s+of)?\s+"
               r"(?:relevant\s+|work\s+|professional\s+|total\s+)?experience"),
    re.compile(r"experience\s*(?:of|:)?\s*(?:minimum\s+|min\.?\s+|at\s+least\s+)?(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b"),
    re.compile(r"(?:minimum|min\.?|at\s+least)\s+(\d{1,2})\s*(?:years?|yrs?)\b"),
)


def _experience_level(title: str, text: str) -> Optional[str]:
    if NO_EXPERIENCE_RE.search(text):
        return "entry"
    if _SENIOR_TITLE.search(title):
        return "senior"
    if _ENTRY_TITLE.search(title):
        return "entry"
    years = [int(m.group(1)) for rx in _YEARS for m in rx.finditer(text)]
    if years:
        n = min(years)
        if n <= cfg.SALARY_ENTRY_MAX_YEARS:
            return "entry"
        if n >= cfg.SALARY_SENIOR_MIN_YEARS:
            return "senior"
        return "mid"
    return None


# ---- offered pay -------------------------------------------------------------

def _offered_monthly_inr(p: JobPosting) -> Optional[float]:
    cur = (p.salary_currency or "INR").strip().upper()
    if cur not in ("INR", "RS", "\u20b9"):
        return None
    mult = cfg.PERIODS_PER_MONTH.get(p.salary_period or "")
    if mult is None:
        return None
    offered = p.salary_max if p.salary_max is not None else p.salary_min
    if isinstance(offered, bool) or not isinstance(offered, (int, float)):
        return None
    if math.isnan(offered) or math.isinf(offered) or offered <= 0:
        return None
    return float(offered) * mult


def score_for_ratio(ratio: float) -> float:
    """Spec 4.4 bands: <=1.5 -> 0, <=2.5 -> 40, <=4 -> 70, above -> 100."""
    for upper, score in cfg.SALARY_RATIO_BANDS:
        if ratio <= upper:
            return score
    return cfg.SALARY_RATIO_TOP_SCORE


class SalarySignal:
    """Salary anomaly signal. Implements the Signal protocol."""

    name = SIGNAL_NAME

    def __init__(self, reference: Optional[Iterable[SalaryReference]] = None) -> None:
        by_cat: Dict[str, Dict[str, float]] = {}
        kw: Dict[str, Tuple[str, ...]] = {}
        for ref in reference or ():
            by_cat.setdefault(ref.category, {})[ref.level] = ref.median_monthly
            kw[ref.category] = tuple(sorted(set(kw.get(ref.category, ()) + ref.keywords)))
        self._medians = by_cat
        # (compiled pattern, keyword length, category), longest keyword first
        pats = []
        for category, words in kw.items():
            for w in words:
                rx = re.compile(r"(?<![a-z0-9])" + re.escape(w) + r"(?:s|es)?(?![a-z0-9])")
                pats.append((len(w), category, rx))
        pats.sort(key=lambda t: (-t[0], t[1]))
        self._patterns = pats

    @classmethod
    def from_csv(cls, path: Path = DEFAULT_REFERENCE_PATH) -> "SalarySignal":
        return cls(load_reference(path))

    def _category_for(self, title: str) -> Optional[str]:
        t = norm(title)
        for _, category, rx in self._patterns:
            if rx.search(t):
                return category
        return None

    def analyze(self, posting: JobPosting) -> SignalResult:
        offered = _offered_monthly_inr(posting)
        if offered is None:
            return SignalResult.unavailable()
        category = self._category_for(posting.title)
        if category is None:
            return SignalResult.unavailable()
        medians = self._medians[category]
        level = _experience_level(norm(posting.title), norm(posting.title + "\n" + posting.description))
        if level is None:
            median = max(medians.values())
        elif level in medians:
            median = medians[level]
        else:
            return SignalResult.unavailable()
        ratio = offered / median
        score = float(score_for_ratio(ratio))
        reasons: Tuple[Reason, ...] = ()
        if score > 0:
            reasons = (
                Reason(
                    signal=SIGNAL_NAME,
                    code=REASON_CODE,
                    message=f"Offered pay is about {ratio:.1f}x the typical pay for {category} roles",
                    points=score,
                ),
            )
        return SignalResult(score=score, reasons=reasons)
