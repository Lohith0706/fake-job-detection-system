from __future__ import annotations

from unittest.mock import patch

import pytest

from jobguard.adapters.http_client import HttpResponse, UrllibHttpClient


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeTransport:
    def __init__(self, responses: dict[str, HttpResponse]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, float, int]] = []

    def __call__(self, url: str, ip: str, timeout: float, max_bytes: int) -> HttpResponse:
        self.calls.append((url, ip, timeout, max_bytes))
        response = self.responses[url]
        if response.timed_out:
            raise TimeoutError("request timed out")
        return response


@pytest.mark.parametrize(
    "ip",
    ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1"],
)
def test_blocks_non_public_resolved_addresses(ip: str) -> None:
    client = UrllibHttpClient(
        resolver=lambda _host, _port: [ip],
        transport=FakeTransport({}),
    )

    response = client.get("https://internal.example/")

    assert response.status_code == 0
    assert response.error is not None
    assert "blocked" in response.error


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file",
        "https://user:pass@example.com/",
        "https://example.com:bad/",
    ],
)
def test_blocks_unsafe_url_forms(url: str) -> None:
    resolver_calls = []
    client = UrllibHttpClient(
        resolver=lambda host, port: resolver_calls.append((host, port)) or ["93.184.216.34"],
        transport=FakeTransport({}),
    )

    response = client.get(url)

    assert not response.ok
    assert resolver_calls == []


def test_blocks_a_hostname_with_any_non_public_answer() -> None:
    transport = FakeTransport({})
    client = UrllibHttpClient(
        resolver=lambda _host, _port: ["93.184.216.34", "127.0.0.1"],
        transport=transport,
    )

    response = client.get("https://mixed.example/")

    assert not response.ok
    assert transport.calls == []


def test_dns_resolution_error_returns_failure_without_transport_call() -> None:
    transport = FakeTransport({})

    def failed_resolver(_host: str, _port: int) -> list[str]:
        raise OSError("resolver failed")

    client = UrllibHttpClient(resolver=failed_resolver, transport=transport)

    response = client.get("https://unresolved.example/")

    assert not response.ok
    assert response.error == "DNS resolution failed"
    assert transport.calls == []


def test_revalidates_redirect_target_before_requesting_it() -> None:
    start = "https://public.example/"
    internal = "http://127.0.0.1/admin"
    transport = FakeTransport(
        {
            start: HttpResponse(
                url=start,
                status_code=302,
                headers={"Location": internal},
            )
        }
    )
    client = UrllibHttpClient(
        resolver=lambda host, _port: (
            ["93.184.216.34"] if host == "public.example" else ["127.0.0.1"]
        ),
        transport=transport,
    )

    response = client.get(start)

    assert not response.ok
    assert "blocked" in (response.error or "")
    assert [call[0] for call in transport.calls] == [start]


def test_limits_response_body_size() -> None:
    url = "https://public.example/"
    transport = FakeTransport(
        {url: HttpResponse(url=url, status_code=200, text="0123456789ABCDEF")}
    )
    client = UrllibHttpClient(
        max_bytes=10,
        resolver=lambda _host, _port: ["93.184.216.34"],
        transport=transport,
    )

    response = client.get(url)

    assert response.text == "0123456789"
    assert response.error == "response exceeds size cap"
    assert transport.calls[0][3] == 10


def test_successful_response_is_cached_until_ttl_expires() -> None:
    clock = FakeClock()
    url = "https://public.example/"
    transport = FakeTransport(
        {url: HttpResponse(url=url, status_code=200, text="hello")}
    )
    client = UrllibHttpClient(
        cache_ttl=86400,
        clock=clock,
        resolver=lambda _host, _port: ["93.184.216.34"],
        transport=transport,
    )

    first = client.get(url)
    second = client.get(url)
    assert first == second
    assert len(transport.calls) == 1

    clock.now += 86401
    assert client.get(url).ok
    assert len(transport.calls) == 2


def test_timeout_is_not_cached_and_uses_configured_timeout() -> None:
    url = "https://slow.example/"
    transport = FakeTransport(
        {url: HttpResponse(url=url, status_code=0, timed_out=True, error="timeout")}
    )
    client = UrllibHttpClient(
        timeout=3.0,
        resolver=lambda _host, _port: ["93.184.216.34"],
        transport=transport,
    )

    first = client.get(url)
    second = client.get(url)

    assert first.timed_out and second.timed_out
    assert len(transport.calls) == 2
    assert all(call[2] == 3.0 for call in transport.calls)


def test_default_transport_receives_the_validated_ip() -> None:
    url = "https://public.example/path"
    observed = {}

    def fake_request(request_url, address, timeout, max_bytes):
        observed.update(
            url=request_url,
            address=address,
            timeout=timeout,
            max_bytes=max_bytes,
        )
        return HttpResponse(url=request_url, status_code=200, text="ok")

    with patch("jobguard.adapters.http_client._request_once", fake_request):
        client = UrllibHttpClient(
            resolver=lambda _host, _port: ["93.184.216.34"],
        )
        response = client.get(url)

    assert response.ok
    assert observed == {
        "url": url,
        "address": "93.184.216.34",
        "timeout": 3.0,
        "max_bytes": client.max_bytes,
    }
