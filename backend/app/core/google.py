"""Verification of Google Sign-In ID tokens (Google Identity Services "credential").

The browser obtains a signed JWT from Google; the server never trusts it until the RS256 signature is checked against Google's
published keys and the audience is this application's own client ID. Only the claims of a verified token are used.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import httpx
import jwt

from app.core.config import settings

logger = logging.getLogger("anatova")

GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")
_CERTS_TTL = 3600.0
_CLOCK_SKEW_SECONDS = 30

_lock = threading.Lock()
_cache: dict = {"keys": {}, "at": float("-inf")}


class GoogleAuthError(Exception):
    """The credential is missing, malformed, expired, for another application, or has an unverified email."""


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    email_verified: bool
    name: str
    picture: str


def fetch_certs() -> dict[str, dict]:
    """Google's current signing keys as {kid: jwk}. Isolated so tests can substitute their own keys."""
    r = httpx.get(GOOGLE_CERTS_URL, timeout=10.0)
    r.raise_for_status()
    return {k["kid"]: k for k in r.json().get("keys", []) if k.get("kid")}


def _key_for(kid: str):
    now = time.monotonic()
    with _lock:
        stale = now - _cache["at"] > _CERTS_TTL
        if (stale or kid not in _cache["keys"]) and now - _cache["at"] > 10:  # at most one refetch per 10 s, even for unknown key ids
            try:
                _cache["keys"], _cache["at"] = fetch_certs(), now
            except Exception as e:  # noqa: BLE001
                logger.warning("could not fetch Google signing keys: %s", type(e).__name__)
                if not _cache["keys"]:
                    raise GoogleAuthError("Google sign-in is temporarily unavailable") from e
        jwk = _cache["keys"].get(kid)
    if not jwk:
        raise GoogleAuthError("Unknown signing key")
    return jwt.PyJWK.from_dict(jwk).key


def reset_cache() -> None:
    with _lock:
        _cache["keys"], _cache["at"] = {}, float("-inf")


def _safe_picture(url: object) -> str:
    """Only Google's own image host is accepted, so a profile can never point at an arbitrary tracking URL."""
    if isinstance(url, str) and url.startswith("https://") and url.split("/")[2].endswith(".googleusercontent.com") and len(url) <= 500:
        return url
    return ""


def verify_google_id_token(credential: str) -> GoogleIdentity:
    client_id = settings.GOOGLE_CLIENT_ID
    if not client_id:
        raise GoogleAuthError("Google sign-in is not configured")
    if not credential or len(credential) > 4096:
        raise GoogleAuthError("Invalid credential")
    try:
        header = jwt.get_unverified_header(credential)
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise GoogleAuthError("Unsupported token")
        claims = jwt.decode(
            credential, _key_for(header["kid"]), algorithms=["RS256"], audience=client_id, leeway=_CLOCK_SKEW_SECONDS,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except GoogleAuthError:
        raise
    except jwt.PyJWTError as e:
        raise GoogleAuthError("Invalid or expired Google credential") from e
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise GoogleAuthError("Invalid issuer")
    email = str(claims.get("email") or "").strip().lower()
    if not email or claims.get("email_verified") is not True:
        raise GoogleAuthError("Your Google email address is not verified")
    return GoogleIdentity(
        sub=str(claims["sub"]), email=email, email_verified=True, name=str(claims.get("name") or "").strip()[:120], picture=_safe_picture(claims.get("picture")),
    )
