"""Extract explicitly labeled fields from a pasted job posting."""
from __future__ import annotations

import re
from typing import Dict

_FIELD_LABELS = {
    "title": re.compile(r"^(?:job\s+title|title|role|position)$", re.IGNORECASE),
    "company_name": re.compile(r"^(?:company|employer|organization|organisation)$", re.IGNORECASE),
    "location": re.compile(r"^(?:job\s+location|work\s+location|location)$", re.IGNORECASE),
    "salary": re.compile(r"^(?:salary|pay|compensation|package)$", re.IGNORECASE),
}
_UNDISCLOSED = frozenset({"", "n/a", "na", "not listed", "not disclosed", "not provided", "unknown"})


def extract_job_fields(text: str) -> Dict[str, str]:
    """Read simple `LABEL: value` lines without guessing from free prose."""
    fields: Dict[str, str] = {}
    for line in text.splitlines():
        label, separator, value = line.partition(":")
        if not separator:
            continue
        value = value.strip()
        if value.casefold() in _UNDISCLOSED:
            continue
        for field, pattern in _FIELD_LABELS.items():
            if pattern.fullmatch(label.strip()):
                fields.setdefault(field, value)
                break
    return fields
