"""Cloudflare Turnstile (a CAPTCHA that mostly runs without asking the person anything).

Off until both keys are set (`TURNSTILE_SITE_KEY` is public and goes to the browser, `TURNSTILE_SECRET_KEY` stays on the server). When on, sign-up and
"forgot password" need a token from the widget; the server checks it with Cloudflare. If Cloudflare cannot be reached the request is refused (a
CAPTCHA that opens when its provider is down protects nothing).
"""

from __future__ import annotations

import logging

import httpx
from fastapi import HTTPException

from app.core.config import settings

logger = logging.getLogger("anatova.captcha")
VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
_TRANSPORT: httpx.BaseTransport | None = None  # tests install a mock here


def enabled() -> bool:
    return bool(settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY)


def require(token: str | None, remote_ip: str = "") -> None:
    """Raise 400 unless the token proves a person solved the challenge. Does nothing while the CAPTCHA is off."""
    if not enabled():
        return
    if not token:
        raise HTTPException(400, "Please complete the verification and try again.")
    try:
        with httpx.Client(timeout=8, transport=_TRANSPORT) as c:
            r = c.post(VERIFY_URL, data={"secret": settings.TURNSTILE_SECRET_KEY, "response": token, "remoteip": remote_ip})
        ok = r.status_code == 200 and bool(r.json().get("success"))
    except (httpx.HTTPError, ValueError) as e:
        logger.warning("turnstile unreachable: %s", type(e).__name__)
        raise HTTPException(503, "The verification service could not be reached. Please try again in a moment.") from e
    if not ok:
        raise HTTPException(400, "The verification failed. Please try again.")
