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
_INSTITUTION = re.compile(
    r"^([\w &'’.-]{3,100}?\b(?:university|academy(?:\s+of\s+higher\s+education)?|"
    r"college(?:\s+of\s+[\w ]+)?|institute(?:\s+of\s+[\w ]+)?))"
    r"(?=\s*(?:\(|,|\n|$))", re.IGNORECASE
)
INDIAN_PIN = re.compile(r"(?<!\d)([1-9]\d{2})[ \t\u00a0\u202f]?(\d{3})(?!\d)")


def find_indian_pin(text: str) -> str:
    """Accept a six-digit PIN or its common three-plus-three print format."""
    match = INDIAN_PIN.search(text)
    return "".join(match.groups()) if match else ""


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
    # Recruitment advertisements often start with an institution masthead
    # instead of a Company: field. Restrict inference to the opening line.
    lines = [line.strip().strip("*# ") for line in text.splitlines() if line.strip()]
    if not fields.get("company_name") and lines:
        heading = _INSTITUTION.match(lines[0])
        if heading:
            fields["company_name"] = heading.group(1).strip()
    if not fields.get("location"):
        for line in lines[:5]:
            pin = find_indian_pin(line)
            if pin and re.search(r"\b(?:road|post|street|city|district|coimbatore|india|pincode|pin)\b", line, re.I):
                address = re.sub(r"(?<!\d)([1-9]\d{2})[ \t\u00a0\u202f]?(\d{3})(?!\d)", pin, line)
                address = re.split(r"\)\s*", address)[-1]
                fields["location"] = address.strip(" ,.-–")
                break
    return fields
