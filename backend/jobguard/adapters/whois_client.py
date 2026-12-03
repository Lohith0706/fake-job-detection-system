"""RDAP-backed domain-age lookup with an in-memory 24-hour cache."""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Dict, Optional, Protocol, Tuple

from .. import config as cfg
from .http_client import HttpClient, HttpResponse, UrllibHttpClient

RDAP_BASE_URL = "https://rdap.org/domain/"
_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


@dataclass(frozen=True)
class WhoisResult:
    domain: str
    age_days: Optional[int] = None
    timed_out: bool = False
    error: Optional[str] = None


class WhoisClient(Protocol):
    def lookup(self, domain: str) -> WhoisResult: ...


def _normalize_domain(domain: str) -> Optional[str]:
    if not isinstance(domain, str):
        return None
    value = domain.strip().lower().rstrip(".")
    if not value or any(char in value for char in "/:@\\%"):
        return None
    try:
        value = value.encode("idna").decode("ascii")
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        return None
    labels = value.split(".")
    if len(labels) < 2 or any(not _LABEL_RE.fullmatch(label) for label in labels):
        return None
    return value


def _parse_iso_datetime(value: str) -> Optional[datetime]:
    value = value.strip()
    if not value:
        return None
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _registration_date(payload: dict) -> Optional[datetime]:
    events = payload.get("events")
    if not isinstance(events, list):
        return None
    for event in events:
        if not isinstance(event, dict):
            continue
        if str(event.get("eventAction", "")).lower() != "registration":
            continue
        value = event.get("eventDate")
        if isinstance(value, str):
            parsed = _parse_iso_datetime(value)
            if parsed is not None:
                return parsed
    return None


class DefaultWhoisClient:
    """Fetch registration dates from RDAP through the SSRF-protected HTTP adapter."""

    def __init__(
        self,
        http_client: Optional[HttpClient] = None,
        cache_ttl: float = cfg.CACHE_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        now_utc: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        if cache_ttl < 0:
            raise ValueError("cache_ttl must not be negative")
        self._http = http_client or UrllibHttpClient()
        self._cache_ttl = cache_ttl
        self._clock = clock
        self._now_utc = now_utc
        self._cache: Dict[str, Tuple[float, WhoisResult]] = {}

    def lookup(self, domain: str) -> WhoisResult:
        normalized = _normalize_domain(domain)
        if normalized is None:
            return WhoisResult(domain=str(domain), error="invalid domain")

        now = self._clock()
        cached = self._cache.get(normalized)
        if cached is not None:
            expires_at, result = cached
            if now < expires_at:
                return result
            del self._cache[normalized]

        result = self._fetch_rdap(normalized)
        if (
            result.age_days is not None
            and not result.timed_out
            and self._cache_ttl > 0
        ):
            self._cache[normalized] = (self._clock() + self._cache_ttl, result)
        return result

    def _fetch_rdap(self, domain: str) -> WhoisResult:
        try:
            response: HttpResponse = self._http.get(f"{RDAP_BASE_URL}{domain}")
        except (TimeoutError, socket.timeout):
            return WhoisResult(domain=domain, timed_out=True, error="timeout")
        except OSError:
            return WhoisResult(domain=domain, error="RDAP request failed")

        if response.timed_out:
            return WhoisResult(domain=domain, timed_out=True, error="timeout")
        if not response.ok:
            return WhoisResult(
                domain=domain,
                error=response.error or f"http {response.status_code}",
            )
        try:
            payload = json.loads(response.text)
        except (TypeError, ValueError):
            return WhoisResult(domain=domain, error="invalid RDAP JSON")
        if not isinstance(payload, dict):
            return WhoisResult(domain=domain, error="unexpected RDAP payload")

        registered = _registration_date(payload)
        if registered is None:
            return WhoisResult(domain=domain, error="registration date not found")
        now = self._now_utc()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        age_days = max(0, (now.astimezone(timezone.utc) - registered).days)
        return WhoisResult(domain=domain, age_days=age_days)
