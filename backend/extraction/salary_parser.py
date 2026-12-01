"""Parse salary text such as "₹3.6 LPA - ₹4.5 LPA" into JobPosting salary fields.

Conservative on purpose: returns None rather than guessing. A bare amount with no
currency, no lakh/LPA unit and no salary cue word ("Rs 500 registration fee") is
never treated as a salary. Weekly pay is converted to monthly because the
JobPosting period set is hour/day/month/year.

Imports jobguard.patterns only for text normalization; jobguard never imports this.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from jobguard.patterns import norm

_WEEKS_PER_MONTH = 52.0 / 12.0

_CUR = r"(?:₹|rs\.?|inr|rupees?|us\$|\$|usd|€|eur|£|gbp)"
_NUM = r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?"
_UNIT = r"(?:\s?(?:k|lakhs?|lacs?|lpa|crores?|cr)\b)?"


def _amount(i: int) -> str:
    return (
        rf"(?P<c{i}>{_CUR})?\s*(?P<n{i}>{_NUM})"
        rf"(?:\s?(?P<u{i}>k|lakhs?|lacs?|lpa|crores?|cr)\b)?"
    )


_MAIN = re.compile(
    r"(?<![a-z0-9.])"
    r"(?P<prefix>up\s*to|upto|maximum|max|from|starting(?:\s+at)?|minimum|min)?\s*"
    + _amount(1)
    + r"(?:\s*(?:-|to)\s*"
    + _amount(2)
    + r")?"
)

_PERIOD_PATTERNS = (
    ("year", re.compile(r"\s*(?:(?:/|per|a)\s*(?:year|yr|annum)\b|yearly\b|annually\b|p\.a\b)")),
    ("month", re.compile(r"\s*(?:(?:/|per|a)\s*(?:month|mo)\b|monthly\b)")),
    ("day", re.compile(r"\s*(?:(?:/|per|a)\s*day\b|daily\b)")),
    ("hour", re.compile(r"\s*(?:(?:/|per|an|a)\s*(?:hour|hr)\b|hourly\b)")),
    ("week", re.compile(r"\s*(?:(?:/|per|a)\s*week\b|weekly\b)")),
)
_CUE = re.compile(
    r"\b(?:salary|pay|ctc|package|compensation|stipend|earn|earning|earnings|income|remuneration|wages?|paid)\b"
)

_UNIT_MULT = {"k": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "lpa": 1e5,
              "crore": 1e7, "crores": 1e7, "cr": 1e7}
_CURRENCY = {"₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR", "rupee": "INR", "rupees": "INR",
             "$": "USD", "us$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP"}
_INDIAN_UNITS = {"lakh", "lakhs", "lac", "lacs", "lpa", "crore", "crores", "cr"}


@dataclass(frozen=True)
class ParsedSalary:
    salary_min: Optional[float]
    salary_max: Optional[float]
    salary_currency: str
    salary_period: Optional[str]  # hour | day | month | year | None

    def as_posting_fields(self) -> Dict[str, object]:
        return {
            "salary_min": self.salary_min,
            "salary_max": self.salary_max,
            "salary_currency": self.salary_currency,
            "salary_period": self.salary_period,
        }


def _value(num: str, unit: Optional[str]) -> float:
    return float(num.replace(",", "")) * (_UNIT_MULT[unit] if unit else 1.0)


def parse_salary(text: Optional[str]) -> Optional[ParsedSalary]:
    """Return the first plausible salary in `text`, preferring one with an explicit period."""
    if not text:
        return None
    t = norm(text)
    found: List[ParsedSalary] = []
    for m in _MAIN.finditer(t):
        u1, u2 = m.group("u1"), m.group("u2")
        c1, c2 = m.group("c1"), m.group("c2")
        if not (c1 or c2 or (u1 in _INDIAN_UNITS) or (u2 in _INDIAN_UNITS)):
            continue  # a bare number is not a salary
        if m.group("n2") is not None:  # share the unit across a range: "3-5 LPA", "40-60k"
            u1, u2 = u1 or u2, u2 or u1
        n1 = _value(m.group("n1"), u1)
        n2 = _value(m.group("n2"), u2) if m.group("n2") is not None else None
        if n1 <= 0 or (n2 is not None and n2 <= 0):
            continue

        period: Optional[str] = "year" if "lpa" in (u1, u2) else None
        if period is None:
            tail = t[m.end(): m.end() + 25]
            for name, rx in _PERIOD_PATTERNS:
                if rx.match(tail):
                    period = name
                    break
        if period is None and not _CUE.search(t[max(0, m.start() - 40): m.start()]):
            continue  # unlabeled amount with no salary cue: could be a fee or anything

        raw_cur = (c1 or c2 or "").strip()
        currency = _CURRENCY.get(raw_cur, "INR")  # lakh/LPA without a symbol means INR

        if n2 is not None:
            lo, hi = sorted((n1, n2))
        else:
            prefix = (m.group("prefix") or "").replace(" ", "")
            if prefix in ("upto", "maximum", "max"):
                lo, hi = None, n1
            elif prefix in ("from", "starting", "startingat", "minimum", "min"):
                lo, hi = n1, None
            else:
                lo, hi = n1, n1
        if period == "week":
            period = "month"
            lo = round(lo * _WEEKS_PER_MONTH, 2) if lo is not None else None
            hi = round(hi * _WEEKS_PER_MONTH, 2) if hi is not None else None
        found.append(ParsedSalary(lo, hi, currency, period))

    for item in found:
        if item.salary_period is not None:
            return item
    return found[0] if found else None
