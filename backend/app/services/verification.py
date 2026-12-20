"""E-mail address confirmation: a signed, expiring link sent to the address that was entered at sign-up.

The token is stateless (signed with SECRET_KEY, purpose "verify_email", bound to the user id AND the address), so it needs no table.
It cannot be used as an access token: those carry type "access" and a different purpose is rejected, and vice versa.
"""

from __future__ import annotations

import html
from datetime import timedelta

import jwt

from app.core.config import settings
from app.core.security import utcnow
from app.services import mailer

PURPOSE = "verify_email"

# subject, greeting, line, button, ignore-note, fallback-link line (the user's own language; the account language, not the browser's)
TEXTS = {
    "en": ("Confirm your e-mail address", "Hello {name},", "Please confirm your e-mail address to finish setting up your ANATOVA account.", "Confirm e-mail", "If you did not create an account, you can ignore this message.", "Or open this link:"),
    "ar": ("أكّد بريدك الإلكتروني", "مرحباً {name}،", "يرجى تأكيد بريدك الإلكتروني لإكمال إعداد حسابك في أناتوفا.", "تأكيد البريد", "إذا لم تنشئ حساباً فتجاهل هذه الرسالة.", "أو افتح هذا الرابط:"),
    "ru": ("Подтвердите адрес электронной почты", "Здравствуйте, {name}!", "Подтвердите адрес электронной почты, чтобы завершить настройку аккаунта ANATOVA.", "Подтвердить почту", "Если вы не создавали аккаунт, просто проигнорируйте это письмо.", "Или откройте ссылку:"),
    "de": ("Bestätigen Sie Ihre E-Mail-Adresse", "Hallo {name},", "Bitte bestätigen Sie Ihre E-Mail-Adresse, um die Einrichtung Ihres ANATOVA-Kontos abzuschließen.", "E-Mail bestätigen", "Wenn Sie kein Konto erstellt haben, ignorieren Sie diese Nachricht.", "Oder öffnen Sie diesen Link:"),
}


def make_token(user_id: str, email: str) -> str:
    exp = utcnow() + timedelta(hours=settings.EMAIL_VERIFY_HOURS)
    return jwt.encode({"sub": user_id, "email": email, "purpose": PURPOSE, "exp": exp, "iss": settings.JWT_ISSUER}, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def read_token(token: str) -> tuple[str, str]:
    """(user_id, email) of a valid verification token; jwt.PyJWTError for anything else (expired, forged, wrong purpose)."""
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], issuer=settings.JWT_ISSUER, options={"require": ["exp", "sub", "email", "purpose"]})
    if payload.get("purpose") != PURPOSE:
        raise jwt.InvalidTokenError("wrong purpose")
    return str(payload["sub"]), str(payload["email"])


def link_for(user_id: str, email: str) -> str:
    return f"{settings.frontend_url}/verify-email#token={make_token(user_id, email)}"


def send_verification(user_id: str, email: str, name: str, language: str) -> bool:
    """Send the confirmation e-mail in the account's language. Takes plain values so it can run after the request has finished."""
    subject, hello, line, button, ignore, fallback = TEXTS.get(language, TEXTS["en"])
    link = link_for(user_id, email)
    who = (name or email.split("@")[0]).strip()
    text = f"{hello.format(name=who)}\n\n{line}\n\n{link}\n\n{ignore}\n"
    body = (
        f'<div style="font-family:Segoe UI,Arial,sans-serif;max-width:520px;margin:auto;color:#0d1f26;line-height:1.55">'
        f'<h2 style="color:#0f766e;margin:0 0 12px">ANATOVA</h2><p>{html.escape(hello.format(name=who))}</p><p>{html.escape(line)}</p>'
        f'<p><a href="{html.escape(link)}" style="display:inline-block;background:#0f766e;color:#fff;text-decoration:none;padding:10px 18px;border-radius:8px;font-weight:600">{html.escape(button)}</a></p>'
        f'<p style="font-size:13px;color:#52666e">{html.escape(fallback)}<br><a href="{html.escape(link)}">{html.escape(link)}</a></p>'
        f'<p style="font-size:13px;color:#52666e">{html.escape(ignore)}</p></div>'
    )
    if language in ("ar",):
        body = body.replace('<div style="', '<div dir="rtl" style="', 1)
    return mailer.send(email, subject, text, body)
