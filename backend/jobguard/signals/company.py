"""Company website and domain verification signal."""
from __future__ import annotations

import http.client
import re
import socket
import ssl
from typing import List, Optional

from .. import config as cfg
from ..adapters.http_client import HttpClient, HttpResponse, UrllibHttpClient
from ..adapters.whois_client import DefaultWhoisClient, WhoisClient
from ..domains import email_domain, host_of, registrable_domain
from ..models import JobPosting, Reason, SignalResult
from ..patterns import norm
from integration_status import record_integration_error, record_integration_success
from extraction.institution_directory import matches_institution_contact

SIGNAL_NAME = "company"
_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(
    r"<(?:script|style)\b[^>]*>.*?</(?:script|style)>",
    re.IGNORECASE | re.DOTALL,
)
_EMAIL_RE = re.compile(
    r"[a-z0-9][a-z0-9._%+\-]*@[a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.[a-z]{2,}",
    re.IGNORECASE,
)
_GENERIC_COMPANY_NAMES = frozenset(
    {
        "mnc",
        "confidential",
        "n/a",
        "na",
        "none",
        "null",
        "unknown",
        "unknown entity",
        "unspecified",
        "not specified",
        "not disclosed",
        "undisclosed",
        "hidden",
        "company",
        "private company",
        "a company",
    }
)
_CORPORATE_SUFFIXES = re.compile(
    r"\b(?:pvt\.?|ltd\.?|llp|inc\.?|corp\.?|limited|private|solutions|"
    r"technologies|services)\b"
)


def _website_url(website: str) -> str:
    value = website.strip()
    return value if "://" in value else f"https://{value}"


def _visible_text(html_text: str) -> str:
    without_code = _SCRIPT_STYLE_RE.sub(" ", html_text)
    return norm(_TAG_RE.sub(" ", without_code))


def _company_name_present(company_name: Optional[str], page_text: str) -> bool:
    if not company_name or not company_name.strip():
        return True
    normalized = re.sub(r"[\s_]+", " ", norm(company_name)).strip(" .,:;-")
    if not normalized or normalized in _GENERIC_COMPANY_NAMES:
        return True
    if normalized in page_text:
        return True
    shorter = _CORPORATE_SUFFIXES.sub("", normalized)
    shorter = re.sub(r"\s+", " ", shorter).strip(" .,:;-")
    return len(shorter) >= 3 and shorter in page_text


def _email_domains(posting: JobPosting) -> List[str]:
    candidates: List[str] = []
    if posting.contact_email:
        candidates.append(posting.contact_email)
    for link in posting.contact_links:
        candidates.extend(_EMAIL_RE.findall(str(link)))
    domains: List[str] = []
    for candidate in candidates:
        domain = registrable_domain(email_domain(candidate))
        if domain and domain not in domains:
            domains.append(domain)
    return domains


class CompanySignal:
    """Check company website, domain age, HTTPS, and contact-domain consistency."""

    name = SIGNAL_NAME

    def __init__(
        self,
        http_client: Optional[HttpClient] = None,
        whois_client: Optional[WhoisClient] = None,
    ) -> None:
        self._http = http_client or UrllibHttpClient()
        self._whois = whois_client or DefaultWhoisClient(http_client=self._http)

    def analyze(self, posting: JobPosting) -> SignalResult:
        reasons: List[Reason] = []
        total = 0.0

        def add_reason(code: str, message: str) -> None:
            nonlocal total
            points = float(cfg.COMPANY_POINTS[code])
            reasons.append(
                Reason(
                    signal=SIGNAL_NAME,
                    code=code,
                    message=message,
                    points=points,
                )
            )
            total += points

        host = host_of(posting.company_website)
        site_domain = registrable_domain(host)
        if not host or not site_domain:
            website_provided = bool(
                posting.company_website and posting.company_website.strip()
            )
            if not website_provided:
                return SignalResult.unavailable()
            add_reason(
                "NO_WEBSITE_OR_UNREACHABLE",
                "Company website is missing or invalid",
            )
            return SignalResult(score=min(100.0, total), reasons=tuple(reasons))

        try:
            whois_result = self._whois.lookup(site_domain)
        except (TimeoutError, socket.timeout, OSError):
            record_integration_error("whois", "RDAP registration lookup failed.")
            return SignalResult.unavailable()
        if whois_result.timed_out or whois_result.error:
            record_integration_error("whois", "RDAP registration lookup failed.")
            return SignalResult.unavailable()
        record_integration_success("whois")
        age_days = whois_result.age_days
        if age_days is not None:
            if (
                isinstance(age_days, bool)
                or not isinstance(age_days, int)
                or age_days < 0
            ):
                return SignalResult.unavailable()
            if age_days < 90:
                add_reason(
                    "DOMAIN_UNDER_90_DAYS",
                    "Company domain was registered less than 90 days ago",
                )
            elif age_days <= 365:
                add_reason(
                    "DOMAIN_90_TO_365_DAYS",
                    "Company domain was registered 90 to 365 days ago",
                )

        try:
            response: HttpResponse = self._http.get(
                _website_url(posting.company_website or "")
            )
        except (TimeoutError, socket.timeout, OSError, ssl.SSLError, http.client.HTTPException):
            return SignalResult.unavailable()
        if response.timed_out:
            return SignalResult.unavailable()
        if not response.ok:
            if response.status_code < 400:
                return SignalResult.unavailable()
            reasons.append(Reason(signal=SIGNAL_NAME, code="WEBSITE_UNREACHABLE",
                                  message="Company website could not be reached; employer verification is incomplete.", points=0.0))
        else:
            final_url = response.url or posting.company_website or ""
            if final_url.lower().startswith("http://"):
                add_reason(
                    "NO_HTTPS",
                    "Company website does not use HTTPS",
                )
            if not _company_name_present(
                posting.company_name,
                _visible_text(response.text),
            ):
                add_reason(
                    "COMPANY_NAME_NOT_ON_SITE",
                    "Company name does not appear on the website",
                )

        contact_domains = _email_domains(posting)
        if (contact_domains and site_domain not in contact_domains
                and not all(matches_institution_contact(
                    posting.company_name or "", posting.company_website or "", domain
                ) for domain in contact_domains)):
            add_reason(
                "EMAIL_DOMAIN_MISMATCH",
                "Contact email domain does not match the company website",
            )

        if not response.ok and total == 0:
            return SignalResult(score=None, reasons=tuple(reasons))
        return SignalResult(score=min(100.0, total), reasons=tuple(reasons))
