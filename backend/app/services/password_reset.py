"""Forgotten password: a signed link, valid for one hour, that works exactly once.

Like the e-mail confirmation link the token is stateless (signed with SECRET_KEY, purpose "reset_password", bound to the user id). It also carries
a fingerprint of the password hash that was current when it was issued, so the moment the password changes (by this link or any other way) every
link issued before stops working: nobody can reuse an old message from a mailbox.
"""

from __future__ import annotations

import hashlib
import html
from datetime import timedelta

import jwt

from app.core.config import settings
from app.core.security import utcnow
from app.services import mailer

PURPOSE = "reset_password"
HOURS = 1

TEXTS = {
    "en": ("Reset your ANATOVA password", "Hello {name},", "Someone asked to reset the password of your ANATOVA account. If it was you, choose a new password with the button below (the link works once and for one hour).", "Choose a new password", "If you did not ask for this, ignore this message: your password has not changed.", "Or open this link:"),
    "ar": ("إعادة تعيين كلمة مرور أناتوفا", "مرحباً {name}،", "طلب أحدهم إعادة تعيين كلمة مرور حسابك في أناتوفا. إن كنت أنت فاختر كلمة مرور جديدة بالزر أدناه (الرابط يعمل مرة واحدة ولمدة ساعة).", "اختيار كلمة مرور جديدة", "إن لم تطلب ذلك فتجاهل هذه الرسالة: كلمة مرورك لم تتغير.", "أو افتح هذا الرابط:"),
    "ru": ("Сброс пароля ANATOVA", "Здравствуйте, {name}!", "Кто-то запросил сброс пароля вашего аккаунта ANATOVA. Если это были вы, выберите новый пароль по кнопке ниже (ссылка действует один раз и один час).", "Выбрать новый пароль", "Если вы этого не запрашивали, проигнорируйте письмо: пароль не изменён.", "Или откройте ссылку:"),
    "de": ("ANATOVA-Passwort zurücksetzen", "Hallo {name},", "Jemand hat das Zurücksetzen des Passworts Ihres ANATOVA-Kontos angefordert. Wenn Sie das waren, wählen Sie mit der Schaltfläche ein neues Passwort (der Link gilt einmal und eine Stunde lang).", "Neues Passwort wählen", "Wenn Sie das nicht angefordert haben, ignorieren Sie diese Nachricht: Ihr Passwort hat sich nicht geändert.", "Oder öffnen Sie diesen Link:"),
}


def _fingerprint(password_hash: str | None) -> str:
    return hashlib.sha256((password_hash or "").encode("utf-8")).hexdigest()[:16]


def make_token(user_id: str, password_hash: str | None) -> str:
    exp = utcnow() + timedelta(hours=HOURS)
    return jwt.encode({"sub": user_id, "fp": _fingerprint(password_hash), "purpose": PURPOSE, "exp": exp, "iss": settings.JWT_ISSUER}, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def read_token(token: str) -> tuple[str, str]:
    """(user_id, password fingerprint) of a valid reset token; jwt.PyJWTError for anything else (expired, forged, wrong purpose)."""
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], issuer=settings.JWT_ISSUER, options={"require": ["exp", "sub", "fp", "purpose"]})
    if payload.get("purpose") != PURPOSE:
        raise jwt.InvalidTokenError("wrong purpose")
    return str(payload["sub"]), str(payload["fp"])


def still_valid(fingerprint: str, password_hash: str | None) -> bool:
    return fingerprint == _fingerprint(password_hash)


def send_reset(user_id: str, email: str, password_hash: str | None, name: str, language: str) -> bool:
    subject, hello, line, button, ignore, fallback = TEXTS.get(language, TEXTS["en"])
    link = f"{settings.frontend_url}/reset-password?token={make_token(user_id, password_hash)}"
    who = (name or email.split("@")[0]).strip()
    text = f"{hello.format(name=who)}\n\n{line}\n\n{link}\n\n{ignore}\n"
    body = (
        f'<div style="font-family:Segoe UI,Arial,sans-serif;max-width:520px;margin:auto;color:#0d1f26;line-height:1.55">'
        f'<h2 style="color:#0f766e;margin:0 0 12px">ANATOVA</h2><p>{html.escape(hello.format(name=who))}</p><p>{html.escape(line)}</p>'
        f'<p><a href="{html.escape(link)}" style="display:inline-block;background:#0f766e;color:#fff;text-decoration:none;padding:10px 18px;border-radius:8px;font-weight:600">{html.escape(button)}</a></p>'
        f'<p style="font-size:13px;color:#52666e">{html.escape(fallback)}<br><a href="{html.escape(link)}">{html.escape(link)}</a></p>'
        f'<p style="font-size:13px;color:#52666e">{html.escape(ignore)}</p></div>'
    )
    if language == "ar":
        body = body.replace('<div style="', '<div dir="rtl" style="', 1)
    return mailer.send(email, subject, text, body)
