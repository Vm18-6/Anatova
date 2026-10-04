"""Outgoing e-mail. One function, three providers, never raises: a failed e-mail must not break sign-up.

brevo / resend talk HTTPS (outbound SMTP ports are blocked on free hosts such as Render's free plan); smtp is for hosts that allow it.
The API endpoints are fixed constants, so nothing a user types can steer a request to another host.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

import httpx

from app.core.config import settings

logger = logging.getLogger("anatova.mail")

BREVO_URL = "https://api.brevo.com/v3/smtp/email"
RESEND_URL = "https://api.resend.com/emails"
TIMEOUT = 15.0


def configured() -> bool:
    return settings.email_enabled


def _why(r: httpx.Response) -> str:
    """The provider's own explanation of a refusal (e.g. "sender not valid", "key not found"): it names no secret and no address."""
    try:
        body = r.json()
        return str(body.get("message") or body.get("error") or body)[:200] if isinstance(body, dict) else str(body)[:200]
    except Exception:  # noqa: BLE001 - a fake or empty response: nothing more to say
        return ""


def _brevo(to: str, subject: str, text: str, html: str) -> bool:
    r = httpx.post(
        BREVO_URL, timeout=TIMEOUT, headers={"api-key": settings.EMAIL_API_KEY, "accept": "application/json"},
        json={"sender": {"email": settings.EMAIL_FROM, "name": settings.EMAIL_FROM_NAME}, "to": [{"email": to}], "subject": subject, "htmlContent": html, "textContent": text},
    )
    if r.status_code >= 300:
        logger.warning("brevo rejected the message: HTTP %s %s", r.status_code, _why(r))
    return r.status_code < 300


def _resend(to: str, subject: str, text: str, html: str) -> bool:
    sender = f"{settings.EMAIL_FROM_NAME} <{settings.EMAIL_FROM}>" if settings.EMAIL_FROM_NAME else settings.EMAIL_FROM
    r = httpx.post(RESEND_URL, timeout=TIMEOUT, headers={"Authorization": f"Bearer {settings.EMAIL_API_KEY}"}, json={"from": sender, "to": [to], "subject": subject, "html": html, "text": text})
    if r.status_code >= 300:
        logger.warning("resend rejected the message: HTTP %s %s", r.status_code, _why(r))
    return r.status_code < 300


def _smtp(to: str, subject: str, text: str, html: str) -> bool:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = f"{settings.EMAIL_FROM_NAME} <{settings.EMAIL_FROM}>", to, subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    ctx = ssl.create_default_context()
    if settings.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=TIMEOUT, context=ctx) as s:
            if settings.SMTP_USER:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    else:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=TIMEOUT) as s:
            s.starttls(context=ctx)
            if settings.SMTP_USER:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    return True


def send(to: str, subject: str, text: str, html: str) -> bool:
    """Send one message. Returns True when the provider accepted it; False (and a log line without secrets or addresses) otherwise."""
    if not configured():
        return False
    send_via = {"brevo": _brevo, "resend": _resend, "smtp": _smtp}[settings.EMAIL_PROVIDER.lower()]
    try:
        return send_via(to, subject, text, html)
    except Exception as e:  # noqa: BLE001 - network, TLS, auth: all mean "not sent"
        logger.warning("e-mail not sent via %s: %s %s", settings.EMAIL_PROVIDER, type(e).__name__, str(e)[:120])
        return False
