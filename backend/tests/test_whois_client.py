from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from jobguard.adapters.http_client import HttpResponse
from jobguard.adapters.whois_client import DefaultWhoisClient


class FakeHttpClient:
    def __init__(self, responses: dict[str, HttpResponse]) -> None:
        self.responses = responses
        self.calls: list[str] = []

    def get(self, url: str) -> HttpResponse:
        self.calls.append(url)
        return self.responses[url]


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_extracts_registration_age_and_caches_for_ttl() -> None:
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    registered = now - timedelta(days=45)
    url = "https://rdap.org/domain/newsite.in"
    payload = json.dumps(
        {
            "events": [
                {
                    "eventAction": "registration",
                    "eventDate": registered.isoformat(),
                }
            ]
        }
    )
    http = FakeHttpClient(
        {url: HttpResponse(url=url, status_code=200, text=payload)}
    )
    clock = FakeClock()
    client = DefaultWhoisClient(
        http_client=http,
        cache_ttl=86400,
        clock=clock,
        now_utc=lambda: now,
    )

    first = client.lookup("NewSite.in")
    second = client.lookup("newsite.in")

    assert first.age_days == 45
    assert not first.timed_out
    assert second == first
    assert len(http.calls) == 1

    clock.now += 86401
    client.lookup("newsite.in")
    assert len(http.calls) == 2


def test_timeout_is_reported_and_not_cached() -> None:
    url = "https://rdap.org/domain/slow.in"
    http = FakeHttpClient(
        {
            url: HttpResponse(
                url=url,
                status_code=0,
                error="timeout",
                timed_out=True,
            )
        }
    )
    client = DefaultWhoisClient(http_client=http)

    first = client.lookup("slow.in")
    second = client.lookup("slow.in")

    assert first.timed_out and second.timed_out
    assert first.age_days is None
    assert len(http.calls) == 2


def test_invalid_domain_does_not_make_http_request() -> None:
    http = FakeHttpClient({})
    client = DefaultWhoisClient(http_client=http)

    result = client.lookup("example.com/../../private")

    assert result.age_days is None
    assert result.error is not None
    assert http.calls == []


def test_invalid_rdap_json_returns_error_without_raising() -> None:
    url = "https://rdap.org/domain/bad.in"
    http = FakeHttpClient(
        {url: HttpResponse(url=url, status_code=200, text="not-json")}
    )
    client = DefaultWhoisClient(http_client=http)

    result = client.lookup("bad.in")

    assert result.age_days is None
    assert not result.timed_out
    assert result.error is not None


def test_http_failure_returns_error_without_raising() -> None:
    url = "https://rdap.org/domain/missing.in"
    http = FakeHttpClient(
        {url: HttpResponse(url=url, status_code=404, error="http 404")}
    )
    client = DefaultWhoisClient(http_client=http)

    result = client.lookup("missing.in")

    assert result.age_days is None
    assert result.error == "http 404"
