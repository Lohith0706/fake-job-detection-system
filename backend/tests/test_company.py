from __future__ import annotations

from jobguard.adapters.http_client import HttpResponse
from jobguard.adapters.whois_client import WhoisResult
from jobguard.combiner import combine
from jobguard.models import JobPosting, SignalResult
from jobguard.signals.company import CompanySignal


class FakeHttpClient:
    def __init__(self, response: HttpResponse) -> None:
        self.response = response
        self.calls: list[str] = []

    def get(self, url: str) -> HttpResponse:
        self.calls.append(url)
        return self.response


class FakeWhoisClient:
    def __init__(self, result: WhoisResult) -> None:
        self.result = result
        self.calls: list[str] = []

    def lookup(self, domain: str) -> WhoisResult:
        self.calls.append(domain)
        return self.result


def make_signal(response: HttpResponse, whois: WhoisResult) -> CompanySignal:
    return CompanySignal(
        http_client=FakeHttpClient(response),
        whois_client=FakeWhoisClient(whois),
    )


def test_missing_website_without_contact_email_is_unavailable() -> None:
    result = make_signal(
        HttpResponse(url="", status_code=200),
        WhoisResult(domain="", age_days=1000),
    ).analyze(
        JobPosting(
            title="Analyst",
            description="Analyze data",
            company_name="Acme",
        )
    )

    assert result == SignalResult.unavailable()


def test_missing_website_with_contact_email_still_scores_missing_website() -> None:
    result = make_signal(
        HttpResponse(url="", status_code=200),
        WhoisResult(domain="", age_days=1000),
    ).analyze(
        JobPosting(
            title="Analyst",
            description="Analyze data",
            company_name="Acme",
            contact_email="jobs@gmail.com",
        )
    )

    assert result.score == 30.0
    assert [reason.code for reason in result.reasons] == [
        "NO_WEBSITE_OR_UNREACHABLE"
    ]


def test_established_https_company_with_matching_email_scores_zero() -> None:
    result = make_signal(
        HttpResponse(
            url="https://acme.co.in/",
            status_code=200,
            text="<html><body>Welcome to Acme Solutions Pvt Ltd</body></html>",
        ),
        WhoisResult(domain="acme.co.in", age_days=1500),
    ).analyze(
        JobPosting(
            title="Software Engineer",
            description="Build backend APIs",
            company_name="Acme Solutions Pvt Ltd",
            company_website="https://www.acme.co.in",
            contact_email="jobs@acme.co.in",
        )
    )

    assert result.score == 0.0
    assert result.reasons == ()


def test_company_signal_reports_all_applicable_company_reasons() -> None:
    result = make_signal(
        HttpResponse(
            url="http://scamjobs.xyz/",
            status_code=200,
            text="<html><body>Apply now for remote work</body></html>",
        ),
        WhoisResult(domain="scamjobs.xyz", age_days=25),
    ).analyze(
        JobPosting(
            title="Data Entry",
            description="Work from home",
            company_name="Apex Global",
            company_website="http://scamjobs.xyz",
            contact_email="hr@gmail.com",
        )
    )

    assert {reason.code for reason in result.reasons} == {
        "DOMAIN_UNDER_90_DAYS",
        "NO_HTTPS",
        "COMPANY_NAME_NOT_ON_SITE",
        "EMAIL_DOMAIN_MISMATCH",
    }
    assert result.score == 70.0


def test_domain_between_90_and_365_days_adds_configured_points() -> None:
    result = make_signal(
        HttpResponse(
            url="https://newcorp.in/",
            status_code=200,
            text="NewCorp India",
        ),
        WhoisResult(domain="newcorp.in", age_days=180),
    ).analyze(
        JobPosting(
            title="Developer",
            description="Write code",
            company_name="NewCorp",
            company_website="https://newcorp.in",
            contact_email="careers@newcorp.in",
        )
    )

    assert result.score == 15.0
    assert [reason.code for reason in result.reasons] == [
        "DOMAIN_90_TO_365_DAYS"
    ]


def test_http_status_failure_is_reported_as_unreachable() -> None:
    result = make_signal(
        HttpResponse(
            url="https://deadsite.in/",
            status_code=404,
            error="http 404",
        ),
        WhoisResult(domain="deadsite.in", age_days=500),
    ).analyze(
        JobPosting(
            title="Clerk",
            description="Office clerk",
            company_name="DeadSite",
            company_website="https://deadsite.in",
            contact_email="hr@yahoo.com",
        )
    )

    assert result.score == 45.0
    assert {reason.code for reason in result.reasons} == {
        "NO_WEBSITE_OR_UNREACHABLE",
        "EMAIL_DOMAIN_MISMATCH",
    }


def test_http_timeout_returns_unavailable() -> None:
    result = make_signal(
        HttpResponse(
            url="https://slow.in/",
            status_code=0,
            error="timeout",
            timed_out=True,
        ),
        WhoisResult(domain="slow.in", age_days=500),
    ).analyze(
        JobPosting(
            title="Clerk",
            description="Office clerk",
            company_website="https://slow.in",
        )
    )

    assert result == SignalResult.unavailable()


def test_spec_case_6_whois_timeout_returns_none_and_renormalizes_weights() -> None:
    company_result = make_signal(
        HttpResponse(
            url="https://acme.in/",
            status_code=200,
            text="Acme",
        ),
        WhoisResult(domain="acme.in", age_days=None, timed_out=True),
    ).analyze(
        JobPosting(
            title="Engineer",
            description="Build things",
            company_name="Acme",
            company_website="https://acme.in",
        )
    )
    assert company_result == SignalResult.unavailable()

    assessment = combine(
        {
            "rules": SignalResult(score=40.0),
            "company": company_result,
        }
    )

    assert assessment.components["company"] is None
    assert "company" not in assessment.weights_used
    assert assessment.weights_used["rules"] == 1.0
    assert assessment.risk_score == 40
