"""Shared text preparation for training and ML signal inference."""
from __future__ import annotations

import html
import re
from typing import Mapping, Optional, Tuple

from .models import JobPosting

_MASKED_TOKEN_RE = re.compile(r"#(URL|EMAIL|PHONE)_[^#]*#", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")
_TRAINING_FIELDS: Tuple[str, ...] = ("title", "location", "description")


def clean_text(value: Optional[str]) -> str:
    """Unescape markup entities and replace sensitive placeholder tokens."""
    if not isinstance(value, str) or not value:
        return ""
    unescaped = html.unescape(value)

    def replace_token(match: re.Match[str]) -> str:
        return f"{match.group(1).upper()}TOKEN"

    masked = _MASKED_TOKEN_RE.sub(replace_token, unescaped)
    return _WHITESPACE_RE.sub(" ", masked).strip()


def training_text(row: Mapping[str, object]) -> str:
    """Build model text from fields also available on JobPosting.

    In particular, company_profile and the target label are never included.
    """
    parts = []
    for field in _TRAINING_FIELDS:
        value = row.get(field)
        if value is not None:
            cleaned = clean_text(str(value))
            if cleaned:
                parts.append(cleaned)
    return " ".join(parts)


def posting_text(posting: JobPosting) -> str:
    """Build inference text using the same fields as the training dataset."""
    return training_text(
        {
            "title": posting.title,
            "location": posting.location,
            "description": posting.description,
        }
    )
