"""Small curated directory of institution websites and published recruiting contacts."""

from urllib.parse import urlparse

# The university publishes this address on its current vacancies page.
# https://kahedu.edu.in/current-vacancies/
_INSTITUTIONS = {
    "karpagam academy of higher education": {
        "website": "https://kahedu.edu.in/",
        "recruitment_domain": "karpagam.com",
    },
}


def institution_website(name: str, email: str) -> str:
    entry = _INSTITUTIONS.get(" ".join((name or "").casefold().split()))
    if not entry or (email or "").rsplit("@", 1)[-1].casefold() != entry["recruitment_domain"]:
        return ""
    return entry["website"]


def matches_institution_contact(name: str, website: str, email_domain: str) -> bool:
    entry = _INSTITUTIONS.get(" ".join((name or "").casefold().split()))
    return bool(entry and urlparse(website).hostname == urlparse(entry["website"]).hostname
                and email_domain == entry["recruitment_domain"])
