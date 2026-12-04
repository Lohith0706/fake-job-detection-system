"""Extract contact email addresses and explicit URLs from pasted job text."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Tuple

_EMAIL = re.compile(
    r"(?<![\w.+-])[\w.+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}(?![\w-]|\.[A-Za-z0-9-])",
    re.IGNORECASE,
)
_URL = re.compile(r"""(?i)\b(?:https?://|www\.)[^\s<>"']+""")
_URL_TRAILING_PUNCTUATION = ".,;:!?)]}"


@dataclass(frozen=True)
class ExtractedContactDetails:
    emails: Tuple[str, ...]
    urls: Tuple[str, ...]


def extract_contact_details(text: str) -> ExtractedContactDetails:
    emails = tuple(dict.fromkeys(match.group(0) for match in _EMAIL.finditer(text)))
    urls = []
    for match in _URL.finditer(text):
        url = match.group(0).rstrip(_URL_TRAILING_PUNCTUATION)
        if url.lower().startswith("www."):
            url = f"https://{url}"
        if url and url not in urls:
            urls.append(url)
    return ExtractedContactDetails(emails=emails, urls=tuple(urls))
