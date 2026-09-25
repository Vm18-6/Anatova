"""SSRF protection and safe outbound fetching for user-influenced or search-derived URLs."""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx

from app.core.config import settings
from app.research.source_ranking import is_authoritative

ALLOWED_PORTS = {80, 443, None}
ALLOWED_CONTENT = ("text/html", "text/plain", "application/xhtml+xml", "application/xml", "text/xml")
_TRANSPORT: httpx.BaseTransport | None = None


class UnsafeURL(ValueError):
    pass


def set_transport(t: httpx.BaseTransport | None) -> None:
    global _TRANSPORT
    _TRANSPORT = t


def _is_public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    return addr.is_global and not (addr.is_multicast or addr.is_reserved or addr.is_link_local or addr.is_loopback or addr.is_private)


def _egress_proxy() -> bool:
    """With an HTTP(S) egress proxy the proxy resolves names itself, so pinning an address would be meaningless (and breaks TLS)."""
    import urllib.request

    p = urllib.request.getproxies()
    return bool(p.get("http") or p.get("https"))


def resolve_public(host: str, port: int) -> str:
    """Resolve once and return a public address to connect to. Raises UnsafeURL if any answer is not public."""
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise UnsafeURL("host does not resolve") from e
    ips = [i[4][0] for i in infos]
    if not ips or not all(_is_public_ip(ip) for ip in ips):
        raise UnsafeURL("host resolves to a non-public address")
    return ips[0]


def validate_public_url(url: str, *, resolve: bool = True) -> str:
    """Raise UnsafeURL unless the URL is http(s) to a public host on a standard port."""
    if not url or len(url) > 2048:
        raise UnsafeURL("empty or oversized URL")
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https"):
        raise UnsafeURL("only http/https URLs are allowed")
    if p.username or p.password:
        raise UnsafeURL("credentials in URL are not allowed")
    host = p.hostname
    if not host:
        raise UnsafeURL("missing host")
    try:
        port = p.port
    except ValueError as e:
        raise UnsafeURL("invalid port") from e
    if port not in ALLOWED_PORTS:
        raise UnsafeURL("non-standard port")
    if host.lower() in ("localhost", "metadata.google.internal") or host.endswith((".local", ".internal", ".localhost")):
        raise UnsafeURL("internal host name")
    # literal IPs
    try:
        ipaddress.ip_address(host)
        is_literal = True
    except ValueError:
        is_literal = False
    if is_literal:  # (UnsafeURL is a ValueError: it must never be raised inside the try block above)
        if not _is_public_ip(host):
            raise UnsafeURL("non-public IP address")
        return url
    if resolve:
        try:
            infos = socket.getaddrinfo(host, port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        except socket.gaierror as e:
            raise UnsafeURL("host does not resolve") from e
        if not infos or not all(_is_public_ip(i[4][0]) for i in infos):
            raise UnsafeURL("host resolves to a non-public address")
    return url


@dataclass
class Fetched:
    url: str
    content_type: str
    text: str
    truncated: bool
    content: bytes = b""


def safe_fetch(url: str, *, max_bytes: int | None = None, require_authoritative: bool = True, max_redirects: int = 3, allow_pdf: bool = False) -> Fetched:
    """Fetch a page with redirect re-validation, size cap and content-type allow-list (PDF only when `allow_pdf`)."""
    max_bytes = max_bytes or settings.FETCH_MAX_BYTES
    current = url
    with httpx.Client(timeout=settings.SEARCH_TIMEOUT_SECONDS, follow_redirects=False, transport=_TRANSPORT,
                      headers={"User-Agent": "ANATOVA-Research/2.0 (+educational)"}) as client:
        for _ in range(max_redirects + 1):
            validate_public_url(current, resolve=False)
            if require_authoritative and not settings.ALLOW_UNTRUSTED_WEB_SOURCES and not is_authoritative(current):
                raise UnsafeURL("domain is not on the authoritative source list")
            if _TRANSPORT is None and _egress_proxy():
                validate_public_url(current, resolve=True)  # the proxy resolves names itself: validate a lookup of our own
            target, headers, ext = current, {}, {}
            if _TRANSPORT is None and not _egress_proxy():
                # DNS-rebinding defence: resolve ONCE, validate that answer, and connect to exactly that address (Host header + SNI/certificate
                # verification still use the original name), so a second lookup by the HTTP client can never return a private address.
                p = urlparse(current)
                port = p.port or (443 if p.scheme == "https" else 80)
                try:
                    ipaddress.ip_address(p.hostname or "")
                except ValueError:
                    ip = resolve_public(p.hostname or "", port)
                    netloc = (f"[{ip}]" if ":" in ip else ip) + (f":{p.port}" if p.port else "")
                    target, headers, ext = p._replace(netloc=netloc).geturl(), {"Host": p.netloc}, {"sni_hostname": p.hostname}
            with client.stream("GET", target, headers=headers, extensions=ext) as r:
                if r.is_redirect:
                    loc = r.headers.get("location")
                    if not loc:
                        raise UnsafeURL("redirect without location")
                    current = urljoin(current, loc)
                    continue
                r.raise_for_status()
                ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                if ctype and not ctype.startswith(ALLOWED_CONTENT + (("application/pdf",) if allow_pdf else ())):
                    raise UnsafeURL(f"content type '{ctype}' not allowed")
                buf = bytearray()
                truncated = False
                for chunk in r.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) > max_bytes:
                        truncated = True
                        break
                raw = bytes(buf[:max_bytes])
                is_pdf = ctype == "application/pdf"
                return Fetched(current, ctype, "" if is_pdf else raw.decode(r.encoding or "utf-8", errors="replace"), truncated, raw)
    raise UnsafeURL("too many redirects")
