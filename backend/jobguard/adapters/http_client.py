"""SSRF-resistant HTTP GET adapter with bounded reads and an in-memory cache."""
from __future__ import annotations

import concurrent.futures
import http.client
import ipaddress
import socket
import ssl
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Mapping, Optional, Protocol, Tuple
from urllib.parse import urljoin, urlsplit, urlunsplit

from .. import config as cfg

DEFAULT_MAX_BYTES = 512 * 1024
DEFAULT_MAX_REDIRECTS = 5
_DNS_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
    max_workers=4, thread_name_prefix="jobguard-dns"
)


@dataclass(frozen=True)
class HttpResponse:
    url: str
    status_code: int
    text: str = ""
    error: Optional[str] = None
    timed_out: bool = False
    headers: Mapping[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return (
            self.error is None
            and not self.timed_out
            and 200 <= self.status_code < 300
        )


class HttpClient(Protocol):
    def get(self, url: str) -> HttpResponse: ...


Resolver = Callable[[str, int], list[str]]
Transport = Callable[[str, str, float, int], HttpResponse]


def _is_public_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return address.is_global


def _default_resolver(host: str, port: int) -> list[str]:
    records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(record[4][0] for record in records if record[4]))


def _validated_target(
    url: str,
    resolver: Resolver,
    timeout: float,
) -> Tuple[Optional[str], Optional[str], Optional[int], Optional[str], Optional[str], bool]:
    """Return canonical URL, host, port, pinned IP, error, and timeout status."""
    if not isinstance(url, str) or not url or any(ord(char) < 32 for char in url):
        return None, None, None, None, "invalid URL", False

    try:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme not in ("http", "https"):
            return None, None, None, None, "unsupported scheme", False
        if parts.username is not None or parts.password is not None:
            return None, None, None, None, "URL credentials are not allowed", False
        raw_host = parts.hostname
        if not raw_host or "%" in raw_host or "\\" in parts.netloc:
            return None, None, None, None, "invalid hostname", False
        explicit_port = parts.port
        port = explicit_port if explicit_port is not None else (
            443 if scheme == "https" else 80
        )
        if not 1 <= port <= 65535:
            return None, None, None, None, "invalid port", False
        try:
            literal = ipaddress.ip_address(raw_host)
            host = str(literal)
            addresses = [host]
        except ValueError:
            host = raw_host.encode("idna").decode("ascii").lower().rstrip(".")
            future = _DNS_EXECUTOR.submit(resolver, host, port)
            try:
                addresses = future.result(timeout=timeout)
            except concurrent.futures.TimeoutError:
                future.cancel()
                return None, None, None, None, "DNS resolution timed out", True
            except OSError:
                return None, None, None, None, "DNS resolution failed", False
        if not addresses:
            return None, None, None, None, "hostname did not resolve", False
        if any(not _is_public_ip(address) for address in addresses):
            return None, None, None, None, "blocked non-public destination", False
        pinned_ip = addresses[0]
        display_host = f"[{host}]" if ":" in host else host
        default_port = 443 if scheme == "https" else 80
        netloc = display_host if port == default_port else f"{display_host}:{port}"
        path = parts.path or "/"
        canonical_url = urlunsplit((scheme, netloc, path, parts.query, ""))
    except (UnicodeError, ValueError):
        return None, None, None, None, "invalid URL", False

    return canonical_url, host, port, pinned_ip, None, False


def _request_once(
    url: str,
    address: str,
    timeout: float,
    max_bytes: int,
) -> HttpResponse:
    """Fetch one URL while connecting to the already-validated numeric address."""
    parts = urlsplit(url)
    scheme = parts.scheme
    host = parts.hostname
    port = parts.port or (443 if scheme == "https" else 80)
    if host is None:
        return HttpResponse(url=url, status_code=0, error="missing hostname")

    context = ssl.create_default_context() if scheme == "https" else None
    if context is not None:
        connection: http.client.HTTPConnection = http.client.HTTPSConnection(
            host,
            port,
            timeout=timeout,
            context=context,
        )
    else:
        connection = http.client.HTTPConnection(host, port, timeout=timeout)

    raw_socket = socket.create_connection((address, port), timeout=timeout)
    try:
        if context is not None:
            secure_socket = context.wrap_socket(
                raw_socket,
                server_hostname=host,
            )
            connection.sock = secure_socket
        else:
            connection.sock = raw_socket

        request_target = urlunsplit(("", "", parts.path or "/", parts.query, ""))
        default_port = 443 if scheme == "https" else 80
        display_host = f"[{host}]" if ":" in host else host
        host_header = (
            display_host if port == default_port else f"{display_host}:{port}"
        )
        connection.request(
            "GET",
            request_target,
            headers={
                "Host": host_header,
                "User-Agent": "JobGuard/1.0",
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )
        response = connection.getresponse()
        headers = {key.lower(): value for key, value in response.getheaders()}
        if 300 <= response.status < 400:
            return HttpResponse(
                url=url,
                status_code=response.status,
                headers=headers,
            )

        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            text = body[:max_bytes].decode("utf-8", errors="replace")
            return HttpResponse(
                url=url,
                status_code=response.status,
                text=text,
                error="response exceeds size cap",
                headers=headers,
            )
        return HttpResponse(
            url=url,
            status_code=response.status,
            text=body.decode("utf-8", errors="replace"),
            headers=headers,
        )
    finally:
        connection.close()


class UrllibHttpClient:
    """HTTP(S) client that validates DNS and pins each request to a public IP."""

    def __init__(
        self,
        timeout: float = cfg.LOOKUP_TIMEOUT_SECONDS,
        cache_ttl: float = cfg.CACHE_TTL_SECONDS,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
        clock: Callable[[], float] = time.monotonic,
        resolver: Resolver = _default_resolver,
        transport: Optional[Transport] = None,
    ) -> None:
        if timeout <= 0 or cache_ttl < 0 or max_bytes < 1 or max_redirects < 0:
            raise ValueError("invalid HTTP client limits")
        self._timeout = timeout
        self._cache_ttl = cache_ttl
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects
        self._clock = clock
        self._resolver = resolver
        self._transport = transport if transport is not None else _request_once
        self._cache: Dict[str, Tuple[float, HttpResponse]] = {}
        self._cache_lock = threading.RLock()

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    def get(self, url: str) -> HttpResponse:
        now = self._clock()
        with self._cache_lock:
            cached = self._cache.get(url)
            if cached is not None:
                expires_at, response = cached
                if now < expires_at:
                    return response
                del self._cache[url]

        response = self._fetch_with_redirects(url)
        if response.ok and self._cache_ttl > 0:
            with self._cache_lock:
                self._cache[url] = (self._clock() + self._cache_ttl, response)
        return response

    def _fetch_with_redirects(self, start_url: str) -> HttpResponse:
        current_url = start_url
        for redirect_count in range(self._max_redirects + 1):
            target, _host, _port, address, error, timed_out = _validated_target(
                current_url,
                self._resolver,
                self._timeout,
            )
            if error is not None:
                return HttpResponse(
                    url=current_url,
                    status_code=0,
                    error=error,
                    timed_out=timed_out,
                )
            assert target is not None and address is not None
            try:
                response = self._transport(
                    target,
                    address,
                    self._timeout,
                    self._max_bytes,
                )
            except (TimeoutError, socket.timeout):
                return HttpResponse(
                    url=target,
                    status_code=0,
                    error="request timed out",
                    timed_out=True,
                )
            except (OSError, ssl.SSLError, http.client.HTTPException):
                return HttpResponse(
                    url=target,
                    status_code=0,
                    error="request failed",
                )

            if response.timed_out:
                return HttpResponse(
                    url=target,
                    status_code=response.status_code,
                    error=response.error or "request timed out",
                    timed_out=True,
                )
            if response.status_code in (301, 302, 303, 307, 308):
                location = next(
                    (
                        value
                        for key, value in response.headers.items()
                        if key.lower() == "location"
                    ),
                    None,
                )
                if not location:
                    return HttpResponse(
                        url=target,
                        status_code=response.status_code,
                        error="redirect without location",
                    )
                if redirect_count >= self._max_redirects:
                    return HttpResponse(
                        url=target,
                        status_code=0,
                        error="too many redirects",
                    )
                current_url = urljoin(target, location)
                continue

            body = response.text.encode("utf-8")
            if len(body) > self._max_bytes:
                return HttpResponse(
                    url=target,
                    status_code=response.status_code,
                    text=body[: self._max_bytes].decode("utf-8", errors="replace"),
                    error="response exceeds size cap",
                    headers=response.headers,
                )
            if response.error is not None:
                return HttpResponse(
                    url=target,
                    status_code=response.status_code,
                    text=response.text,
                    error=response.error,
                    headers=response.headers,
                )
            if not 200 <= response.status_code < 300:
                return HttpResponse(
                    url=target,
                    status_code=response.status_code,
                    text=response.text,
                    error=f"http {response.status_code}",
                    headers=response.headers,
                )
            return HttpResponse(
                url=target,
                status_code=response.status_code,
                text=response.text,
                headers=response.headers,
            )

        return HttpResponse(
            url=current_url,
            status_code=0,
            error="too many redirects",
        )
