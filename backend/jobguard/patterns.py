"""Text helpers and regexes shared by more than one signal.

Lives outside the signals so they never import each other. Stdlib only.
"""
from __future__ import annotations

import html
import re
import unicodedata
from typing import Optional

_QUOTES = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"}
)


def clean(s: Optional[str]) -> str:
    """Unescape HTML entities, NFKC-normalize, straighten quotes. Keeps case."""
    s = html.unescape(s or "")
    s = unicodedata.normalize("NFKC", s)
    return s.translate(_QUOTES)


def norm(s: Optional[str]) -> str:
    """Case-folded text with horizontal whitespace collapsed (newlines kept)."""
    return re.sub(r"[ \t\r\f\v]+", " ", clean(s).casefold())


# "No experience needed" style phrases (applied to normalized text).
NO_EXPERIENCE_RE = re.compile(
    r"\bno\s+(?:prior\s+|previous\s+|formal\s+|specific\s+)?(?:work\s+)?(?:experience|qualifications?)\b"
    r"|\bno\s+(?:degree|skills?|education)\s+(?:is\s+|are\s+)?(?:required|needed|necessary)\b"
    r"|\b(?:experience|qualifications?|degree)\s+(?:is\s+|are\s+)?not\s+(?:required|needed|necessary)\b"
    r"|\bwithout\s+(?:any\s+)?(?:experience|qualifications?)\b"
    r"|\bfreshers?\s+(?:can\s+apply|(?:are\s+)?welcome)\b"
)
