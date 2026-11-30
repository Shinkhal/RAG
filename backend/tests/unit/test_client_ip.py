"""Client IP resolution with and without trusted proxy headers."""

from starlette.requests import Request

from app.utils.client_ip import client_ip


def make_request(xff: str | None = None, real_ip: str | None = None, peer=("198.51.100.4", 4000)):
    headers = []
    if xff is not None:
        headers.append((b"x-forwarded-for", xff.encode()))
    if real_ip is not None:
        headers.append((b"x-real-ip", real_ip.encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": peer,
        "server": ("testserver", 443),
    }
    return Request(scope)


def test_uses_socket_peer_by_default(monkeypatch):
    monkeypatch.delenv("TRUST_PROXY_HEADERS", raising=False)
    request = make_request(xff="203.0.113.7")
    assert client_ip(request) == "198.51.100.4"


def test_uses_first_forwarded_entry_when_trusted(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    request = make_request(xff="203.0.113.7, 70.41.3.18, 150.172.238.178")
    assert client_ip(request) == "203.0.113.7"


def test_skips_malformed_forwarded_entries(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    request = make_request(xff="not-an-ip, 203.0.113.7")
    assert client_ip(request) == "203.0.113.7"


def test_strips_port_from_forwarded_address(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    request = make_request(xff="203.0.113.7:5555")
    assert client_ip(request) == "203.0.113.7"


def test_falls_back_to_real_ip(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    request = make_request(real_ip="203.0.113.9")
    assert client_ip(request) == "203.0.113.9"


def test_falls_back_to_peer_without_headers(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    assert client_ip(make_request()) == "198.51.100.4"


def test_unknown_without_peer(monkeypatch):
    monkeypatch.delenv("TRUST_PROXY_HEADERS", raising=False)
    assert client_ip(make_request(peer=None)) == "unknown"
