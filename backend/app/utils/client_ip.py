"""Resolve the caller's IP address, honouring proxy headers when allowed.

Behind a reverse proxy (Vercel, Cloud Run, a load balancer) ``request.client.host``
is the proxy's address for every user, which would collapse per-client rate limits
into one shared bucket. When ``TRUST_PROXY_HEADERS=true`` the forwarded headers are
used instead.

Only enable it when the app is reachable *exclusively* through a proxy that
overwrites ``X-Forwarded-For``. Otherwise a client can spoof the header and dodge
rate limits.
"""

import ipaddress

from fastapi import Request

from app.config.env_config import get_settings


def _parse_ip(raw: str | None) -> str | None:
    """Return a normalised IP address, or ``None`` when the value is not an IP."""
    if not raw:
        return None

    candidate = raw.strip()
    if not candidate:
        return None

    if candidate.startswith("["):
        # Bracketed IPv6, optionally followed by a port: [2001:db8::1]:443
        end = candidate.find("]")
        if end != -1:
            candidate = candidate[1:end]
    elif candidate.count(":") == 1:
        # IPv4 with a port: 203.0.113.7:51234
        candidate = candidate.split(":", 1)[0]

    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def client_ip(request: Request) -> str:
    """Return the originating client IP, falling back to the socket peer."""
    if get_settings().trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            # The left-most entry is the original client when the proxy overwrites
            # the header; skip malformed entries instead of trusting them.
            for part in forwarded.split(","):
                parsed = _parse_ip(part)
                if parsed:
                    return parsed

        real_ip = _parse_ip(request.headers.get("x-real-ip"))
        if real_ip:
            return real_ip

    return request.client.host if request.client else "unknown"
