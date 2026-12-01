import pytest

from jobguard.domains import email_domain, host_of, registrable_domain


@pytest.mark.parametrize(
    "value,expected",
    [
        ("https://www.Acme.com/careers?x=1", "acme.com"),
        ("acme.com", "acme.com"),
        ("www.acme.co.in/jobs", "acme.co.in"),
        ("http://acme.com:8080/x", "acme.com"),
        ("bit.ly/abc", "bit.ly"),
        ("", None),
        (None, None),
        ("   ", None),
    ],
)
def test_host_of(value, expected):
    assert host_of(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("hr@Acme.com", "acme.com"),
        ("a@b.co.in", "b.co.in"),
        ("<hr@acme.com>", "acme.com"),
        ("not-an-email", None),
        (None, None),
    ],
)
def test_email_domain(value, expected):
    assert email_domain(value) == expected


@pytest.mark.parametrize(
    "host,expected",
    [
        ("mail.acme.com", "acme.com"),
        ("acme.com", "acme.com"),
        ("mail.acme.co.in", "acme.co.in"),
        ("acme.co.in", "acme.co.in"),
        ("careers.infosys.com", "infosys.com"),
        ("www.example.co.uk", "example.co.uk"),
        ("localhost", "localhost"),
        ("10.0.0.1", "10.0.0.1"),
        (None, None),
    ],
)
def test_registrable_domain(host, expected):
    assert registrable_domain(host) == expected
