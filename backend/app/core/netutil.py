"""Client address resolution behind reverse proxies."""

from __future__ import annotations

import ipaddress

from starlette.requests import Request

from app.core.config import settings


def _valid(ip: str) -> bool:
    try:
        ipaddress.ip_address(ip.strip())
        return True
    except ValueError:
        return False


def client_ip(request: Request) -> str:
    """The caller's address.

    With TRUSTED_PROXY_COUNT=0 forwarding headers are ignored entirely (they are trivially spoofable). With N > 0 the address is taken
    from X-Forwarded-For counting N entries from the RIGHT: the entries a proxy you control appended cannot be forged by the client,
    whereas anything to their left can.
    """
    peer = request.client.host if request.client else ""
    n = settings.TRUSTED_PROXY_COUNT
    if n <= 0:
        return peer
    parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if len(parts) >= n and _valid(parts[-n]):
        return parts[-n]
    return peer
