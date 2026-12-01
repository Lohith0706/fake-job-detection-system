"""Small, dependency-free helpers for hosts, emails and registrable domains.

Shared by the rules and company signals so neither has to import the other.
"""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlsplit

from .config import MULTI_PART_SUFFIXES

_IPV4 = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}")


def host_of(value: Optional[str]) -> Optional[str]:
    """Hostname of a URL or bare domain, lowercased, without a leading 'www.'."""
    if not value or not isinstance(value, str):
        return None
    v = value.strip()
    if not v:
        return None
    if "://" not in v:
        v = "//" + v
    try:
        host = urlsplit(v).hostname
    except ValueError:
        return None
    if not host:
        return None
    host = host.lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host or None


def email_domain(email: Optional[str]) -> Optional[str]:
    """Domain part of an email address, lowercased, or None."""
    if not email or not isinstance(email, str) or "@" not in email:
        return None
    domain = email.rsplit("@", 1)[1].strip().lower().strip(".<>()[]\"' ,;")
    return domain or None


def registrable_domain(host: Optional[str]) -> Optional[str]:
    """'mail.acme.co.in' -> 'acme.co.in'; 'www.example.com' -> 'example.com'.

    Uses the small suffix list in config. Not a full public-suffix lookup.
    """
    if not host:
        return None
    host = host.lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return None
    if _IPV4.fullmatch(host):
        return host
    labels = host.split(".")
    if len(labels) < 2:
        return host
    last_two = ".".join(labels[-2:])
    if last_two in MULTI_PART_SUFFIXES and len(labels) >= 3:
        return ".".join(labels[-3:])
    return last_two
