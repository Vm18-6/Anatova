from __future__ import annotations

import logging
import secrets
from datetime import timedelta

import jwt
from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.languages import ACTIVE_LANGUAGE_PATTERN, active_language
from app.core.config import settings
from app.core.netutil import client_ip
from app.core import captcha
from app.core.deps import audit, get_current_user
from app.core.ratelimit import limiter
from app.core.google import GoogleAuthError, GoogleIdentity, verify_google_id_token
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    utcnow,
    validate_password_strength,
    verify_password,
)
from app.db.models import Profile, RefreshToken, User
from app.db.session import get_db
from app.services import runtime_settings
from app.services import account as account_delete
from app.services import entitlements as ent
from app.services import mailer, password_reset, verification

logger = logging.getLogger("anatova.auth")
router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "anatova_rt"
_DUMMY_HASH = hash_password("dummy-password-for-timing")


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    full_name: str = Field(default="", max_length=120)
    language: str = Field(default="en", pattern=ACTIVE_LANGUAGE_PATTERN)
    level: str = Field(default="student", pattern="^(premed|student|intern|resident|doctor)$")
    captcha_token: str | None = Field(default=None, max_length=4096)  # only when the CAPTCHA is on


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)  # not EmailStr: seeded/admin accounts may use reserved domains such as .local
    password: str = Field(min_length=1, max_length=256)
    captcha_token: str | None = Field(default=None, max_length=4096)


class RefreshIn(BaseModel):
    refresh_token: str | None = None


class ChangePasswordIn(BaseModel):
    current_password: str = Field(default="", max_length=256)  # not needed to set a first password on an account created through Google
    new_password: str = Field(max_length=256)


class VerifyEmailIn(BaseModel):
    token: str = Field(min_length=20, max_length=2000)


class PasswordResetRequestIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    captcha_token: str | None = Field(default=None, max_length=4096)


class PasswordResetConfirmIn(BaseModel):
    token: str = Field(min_length=20, max_length=2000)
    password: str = Field(min_length=1, max_length=256)


class DeleteAccountIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)  # must equal the account's address
    password: str = Field(default="", max_length=256)  # required when the account has a password (not for Google-only accounts)


class GoogleIn(BaseModel):
    credential: str = Field(min_length=20, max_length=4096)  # the ID token from Google Identity Services
    language: str = Field(default="en", pattern=ACTIVE_LANGUAGE_PATTERN)  # only used when the sign-in creates a new account


def user_out(db: Session, user: User) -> dict:
    p = db.get(Profile, user.id)
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "created_at": user.created_at,
        "profile": profile_out(p) if p else None,
        "auth": auth_out(user),
        "entitlements": ent.entitlement_summary(db, user),
    }


def auth_out(user: User) -> dict:
    return {"has_password": bool(user.password_set), "google_linked": bool(user.google_sub), "email_verified": bool(user.email_verified)}


def profile_out(p: Profile) -> dict:
    return {
        "full_name": p.full_name, "level": p.level, "specialty": p.specialty, "language": p.language,
        "learning_style": p.learning_style, "country": p.country, "target_exam": p.target_exam,
        "exam_date": p.exam_date.isoformat() if p.exam_date else None, "theme": p.theme,
        "daily_goal_minutes": p.daily_goal_minutes, "preferences": p.preferences or {},
        "university": p.university, "avatar_url": p.avatar_url,
    }


def _issue_tokens(db: Session, user: User, request: Request, response: Response) -> dict:
    access, exp = create_access_token(user.id, user.role, user.token_version or 0)
    raw, hashed = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id, token_hash=hashed, expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_DAYS),
            user_agent=request.headers.get("user-agent", "")[:200],
        )
    )
    db.commit()
    samesite = settings.REFRESH_COOKIE_SAMESITE.lower()
    response.set_cookie(
        COOKIE, raw, max_age=settings.REFRESH_TOKEN_DAYS * 86400, httponly=True, samesite=samesite, secure=settings.is_production or samesite == "none",
        path="/api/auth", domain=settings.COOKIE_DOMAIN or None,
    )
    out = {"access_token": access, "token_type": "bearer", "expires_at": exp, "user": user_out(db, user)}
    if settings.REFRESH_TOKEN_IN_BODY:
        out["refresh_token"] = raw
    return out


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response, background: BackgroundTasks, db: Session = Depends(get_db)):
    if settings.PUBLIC_PREVIEW_ONLY or not settings.ALLOW_REGISTRATION:
        raise HTTPException(403, "Registration is disabled")
    captcha.require(body.captcha_token, client_ip(request))
    err = validate_password_strength(body.password)
    if err:
        raise HTTPException(422, err)
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password), role="student")
    db.add(user)
    db.flush()
    db.add(Profile(user_id=user.id, full_name=body.full_name.strip(), language=body.language, level=body.level))
    db.add(ent.new_user_subscription(user.id))
    db.commit()
    audit(db, request, user.id, "auth.register", "user", user.id)
    if mailer.configured():  # after the response: a slow or failing mail provider never delays or breaks sign-up
        background.add_task(verification.send_verification, user.id, user.email, body.full_name.strip(), body.language)
    return _issue_tokens(db, user, request, response)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    ip = client_ip(request)
    # Attempts are counted, never a stored "locked" flag on the account: a stranger who types a victim's address ten times must not lock the victim out.
    #  - per address AND client: the lock a person guessing hits (their own device only; the account owner on another connection is not affected)
    #  - per client: someone cycling through many addresses
    #  - per address (any client), generous: a slow, distributed guess is still slowed down
    # Counted for addresses that do not exist too, so the limit says nothing about who has an account. A successful sign-in gives its attempt back.
    checks = (
        (f"login-pair:{email}|{ip}", settings.MAX_FAILED_LOGINS, settings.LOCKOUT_MINUTES * 60),
        (f"login-ip:{ip}", settings.LOGIN_ATTEMPTS_PER_IP, 900),
        (f"login-email:{email}", settings.LOGIN_ATTEMPTS_PER_EMAIL, 3600),
    )
    taken: list[str] = []
    captcha.require(body.captcha_token, ip)
    for key, limit, window in checks:
        allowed, retry = limiter.allow(key, limit, window)
        if not allowed:
            for k in taken:
                limiter.refund(k)
            audit(db, request, None, "auth.login_throttled", "user", "")
            raise HTTPException(429, "Too many sign-in attempts. Please wait a few minutes and try again.", headers={"Retry-After": str(max(1, retry))})
        taken.append(key)
    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok or not user.is_active:
        audit(db, request, user.id if user else None, "auth.login_failed", "user", user.id if user else "")
        raise HTTPException(401, "Invalid email or password")
    checked_hash, checked_version = user.password_hash, user.token_version
    user = db.get(User, user.id, populate_existing=True, with_for_update=True)
    if not user or not user.is_active or user.password_hash != checked_hash or user.token_version != checked_version:
        raise HTTPException(401, "Invalid email or password")
    for k in taken:
        limiter.refund(k)
    user.last_login_at = utcnow()
    # Persist the login and its refresh token together under the same account lock.
    tokens = _issue_tokens(db, user, request, response)
    audit(db, request, user.id, "auth.login", "user", user.id)
    return tokens


@router.get("/config")
def public_config(db: Session = Depends(get_db)):
    """What the sign-in screens need before anyone is logged in. The Google client ID is public by design."""
    runtime_settings.maybe_refresh(db)
    return {
        "chat_enabled": settings.CHAT_ENABLED, "announcement": {"text": settings.ANNOUNCEMENT_TEXT, "tone": settings.ANNOUNCEMENT_TONE} if settings.ANNOUNCEMENT_TEXT else None,
        "google_client_id": settings.GOOGLE_CLIENT_ID, "registration_enabled": settings.ALLOW_REGISTRATION and not settings.PUBLIC_PREVIEW_ONLY,
        "preview_only": settings.PUBLIC_PREVIEW_ONLY,
        "email_enabled": mailer.configured(), "email_verification_required": settings.REQUIRE_EMAIL_VERIFICATION and mailer.configured(),
        "support_email": settings.SUPPORT_EMAIL, "captcha_site_key": settings.TURNSTILE_SITE_KEY if captcha.enabled() else "",
        "trial_days": settings.NEW_USER_TRIAL_DAYS if settings.NEW_USER_TRIAL_PLAN.upper() != "FREE" else 0,
    }


@router.post("/verify-email")
def verify_email(body: VerifyEmailIn, request: Request, db: Session = Depends(get_db)):
    """Open the link from the confirmation e-mail. Public on purpose (the link is opened from a mail client, possibly on another device)."""
    try:
        user_id, email = verification.read_token(body.token)
    except jwt.PyJWTError:
        raise HTTPException(400, "This confirmation link is invalid or has expired") from None
    user = db.get(User, user_id)
    if not user or user.email != email or not user.is_active:  # the address was changed or the account is gone: the link no longer proves anything
        raise HTTPException(400, "This confirmation link is invalid or has expired")
    if not user.email_verified:
        user.email_verified = True
        db.commit()
        audit(db, request, user.id, "auth.email_verified", "user", user.id)
    return {"ok": True, "email": user.email}


@router.post("/resend-verification")
def resend_verification(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.email_verified:
        return {"sent": False, "already_verified": True}
    if not mailer.configured():
        raise HTTPException(503, "E-mail is not available right now")
    if not limiter.allow(f"verify-min:{user.id}", 1, 60)[0] or not limiter.allow(f"verify-hour:{user.id}", 5, 3600)[0]:
        raise HTTPException(429, "A confirmation e-mail was sent recently. Please wait a minute before asking for another.", headers={"Retry-After": "60"})
    p = db.get(Profile, user.id)
    # sent before answering (unlike at sign-up): this is the person asking "did it work?", so the answer must be the truth, not "queued"
    if not verification.send_verification(user.id, user.email, p.full_name if p else "", active_language(p.language if p else None)):
        limiter.refund(f"verify-min:{user.id}")  # a refused message is not the learner's doing: let them try again at once
        raise HTTPException(502, "The confirmation e-mail could not be sent right now. Please try again in a few minutes.")
    return {"sent": True}


@router.post("/password-reset/request")
def password_reset_request(body: PasswordResetRequestIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Send a reset link to the address if an account has it. The answer is the same whether or not it does, so this cannot be used to find out who is registered."""
    captcha.require(body.captcha_token, client_ip(request))
    email = body.email.strip().lower()
    reply = {"ok": True}
    if not mailer.configured():
        raise HTTPException(503, "E-mail is not available right now, so a reset link cannot be sent. Please contact support.")
    if not limiter.allow(f"reset-min:{email}", 1, 60)[0] or not limiter.allow(f"reset-hour:{email}", 5, 3600)[0]:
        return reply  # silent: the limit itself must not reveal anything either
    user = db.scalar(select(User).where(User.email == email))
    if user and user.is_active:
        p = db.get(Profile, user.id)
        background.add_task(password_reset.send_reset, user.id, user.email, user.password_hash, p.full_name if p else "", active_language(p.language if p else None))
    return reply


@router.post("/password-reset/confirm")
def password_reset_confirm(body: PasswordResetConfirmIn, request: Request, db: Session = Depends(get_db)):
    try:
        user_id, fp = password_reset.read_token(body.token)
    except jwt.PyJWTError as e:
        raise HTTPException(400, "This link is invalid or has expired. Ask for a new one.") from e
    user = db.get(User, user_id, with_for_update=True)
    if not user or not user.is_active or not password_reset.still_valid(fp, user.password_hash):  # already used, or the password changed since
        raise HTTPException(400, "This link is invalid or has expired. Ask for a new one.")
    err = validate_password_strength(body.password)
    if err:
        raise HTTPException(422, err)
    user.password_hash = hash_password(body.password)
    user.password_set = True
    user.email_verified = True  # the link reached the mailbox of this address
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))
    user.token_version = (user.token_version or 0) + 1  # every session signed in with the old password ends
    db.commit()
    audit(db, request, user.id, "auth.password_reset", "user", user.id)
    return {"ok": True}


def _identity(credential: str) -> GoogleIdentity:
    try:
        return verify_google_id_token(credential)
    except GoogleAuthError as e:
        raise HTTPException(401, str(e)) from e


def _adopt_picture(db: Session, user: User, ident: GoogleIdentity) -> None:
    p = db.get(Profile, user.id)
    if p and ident.picture and p.avatar_url != ident.picture:
        p.avatar_url = ident.picture


@router.post("/google")
def google_sign_in(body: GoogleIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Sign in with Google, creating the account on first use. An existing password account is never taken over silently: Google
    cannot prove the person who registered that address with a password is the same one, so they must connect Google from Settings."""
    ident = _identity(body.credential)
    user = db.scalar(select(User).where(User.google_sub == ident.sub))
    created = False
    if user is None:
        if db.scalar(select(User).where(User.email == ident.email)):
            raise HTTPException(409, "An account with this email already exists. Sign in with your password, then connect Google in Settings.")
        if settings.PUBLIC_PREVIEW_ONLY or not settings.ALLOW_REGISTRATION:
            raise HTTPException(403, "Registration is disabled")
        user = User(email=ident.email, password_hash=hash_password(secrets.token_urlsafe(48)), password_set=False, role="student", google_sub=ident.sub, email_verified=True)
        db.add(user)
        db.flush()
        db.add(Profile(user_id=user.id, full_name=ident.name, language=body.language, avatar_url=ident.picture, preferences={"onboarded": False}))
        db.add(ent.new_user_subscription(user.id))
        db.commit()
        created = True
    elif not user.is_active:
        audit(db, request, user.id, "auth.google_login_failed", "user", user.id)
        raise HTTPException(401, "Account not found or disabled")
    else:
        _adopt_picture(db, user, ident)
    user.last_login_at = utcnow()
    db.commit()
    audit(db, request, user.id, "auth.google_register" if created else "auth.google_login", "user", user.id)
    return _issue_tokens(db, user, request, response)


@router.post("/google/link")
def google_link(body: GoogleIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ident = _identity(body.credential)
    if user.google_sub:
        raise HTTPException(409, "A Google account is already connected")
    other = db.scalar(select(User).where(User.google_sub == ident.sub))
    if other:
        raise HTTPException(409, "This Google account is already connected to another ANATOVA account")
    user.google_sub = ident.sub
    if ident.email == user.email:
        user.email_verified = True
    _adopt_picture(db, user, ident)
    db.commit()
    audit(db, request, user.id, "auth.google_linked", "user", user.id)
    return user_out(db, user)


@router.delete("/google")
def google_unlink(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.google_sub:
        raise HTTPException(404, "No Google account is connected")
    if not user.password_set:
        raise HTTPException(400, "Set a password first: Google is currently your only way to sign in")
    user.google_sub = None
    db.commit()
    audit(db, request, user.id, "auth.google_unlinked", "user", user.id)
    return user_out(db, user)


def enforce_origin(request: Request) -> None:
    """CSRF defence in depth for the cookie-authenticated endpoints (SameSite already blocks cross-site cookies in modern browsers).

    Browsers always send `Origin` on cross-origin POSTs; a request that names an origin we do not serve is refused. Requests without an
    Origin header (non-browser clients, same-origin navigations) are not affected.
    """
    origin = request.headers.get("origin")
    if not origin:
        return
    allowed = {o.rstrip("/") for o in settings.cors_origin_list}
    if settings.frontend_url:
        allowed.add(settings.frontend_url)
    host = request.headers.get("host", "")
    allowed.update({f"http://{host}", f"https://{host}"} if not settings.is_production else {f"https://{host}"})
    if origin.rstrip("/") not in allowed:
        raise HTTPException(status_code=403, detail="Origin not allowed")


@router.post("/refresh")
def refresh(request: Request, response: Response, body: RefreshIn | None = None, cookie: str | None = Cookie(default=None, alias=COOKIE), db: Session = Depends(get_db)):
    if cookie and not (body and body.refresh_token):
        enforce_origin(request)
    raw = (body.refresh_token if body and body.refresh_token else None) or cookie
    if not raw:
        raise HTTPException(401, "No refresh token")
    token_hash = hash_token(raw)
    user_id = db.scalar(select(RefreshToken.user_id).where(RefreshToken.token_hash == token_hash))
    if not user_id:
        raise HTTPException(401, "Invalid or expired refresh token")
    # Lock the owner first (same order as password changes) and rotate in one transaction.
    user = db.get(User, user_id, with_for_update=True)
    tok = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update())
    if not tok or tok.expires_at < utcnow():
        raise HTTPException(401, "Invalid or expired refresh token")
    if tok.revoked_at:
        # reuse of a rotated token: assume theft and revoke the whole family
        db.execute(update(RefreshToken).where(RefreshToken.user_id == tok.user_id, RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))
        db.commit()
        audit(db, request, tok.user_id, "auth.refresh_reuse_detected", "user", tok.user_id)
        raise HTTPException(401, "Refresh token reuse detected; please sign in again")
    if not user or not user.is_active:
        raise HTTPException(401, "Account not found or disabled")
    tok.revoked_at = utcnow()
    return _issue_tokens(db, user, request, response)


@router.post("/logout")
def logout(request: Request, response: Response, body: RefreshIn | None = None, cookie: str | None = Cookie(default=None, alias=COOKIE), db: Session = Depends(get_db)):
    if cookie and not (body and body.refresh_token):
        enforce_origin(request)
    raw = (body.refresh_token if body and body.refresh_token else None) or cookie
    if raw:
        tok = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
        if tok and not tok.revoked_at:
            tok.revoked_at = utcnow()
            db.commit()
            audit(db, request, tok.user_id, "auth.logout", "user", tok.user_id)
    response.delete_cookie(COOKIE, path="/api/auth", domain=settings.COOKIE_DOMAIN or None)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_out(db, user)


@router.post("/change-password")
def change_password(body: ChangePasswordIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    version = user.token_version
    user = db.get(User, user.id, populate_existing=True, with_for_update=True)
    if not user or not user.is_active or user.token_version != version:
        raise HTTPException(401, "Session revoked")
    if user.password_set and not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    err = validate_password_strength(body.new_password)
    if err:
        raise HTTPException(422, err)
    user.password_hash = hash_password(body.new_password)
    user.password_set = True
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))
    user.token_version = (user.token_version or 0) + 1  # every access token issued before the change stops working immediately
    db.commit()
    audit(db, request, user.id, "auth.password_changed", "user", user.id)
    return {"ok": True}


@router.get("/export-data")
def export_my_data(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Download everything the platform holds about the signed-in learner as one JSON file."""
    if not limiter.allow(f"export:{user.id}", 5, 3600)[0]:
        raise HTTPException(429, "You can download your data five times an hour.", headers={"Retry-After": "600"})
    return JSONResponse(account_delete.export_account(db, user), headers={"Content-Disposition": 'attachment; filename="anatova-my-data.json"', "Cache-Control": "no-store"})


@router.post("/delete-account")
def delete_my_account(body: DeleteAccountIn, request: Request, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Permanently delete the signed-in account and everything it created. The learner must type their e-mail address (and, when the account has a
    password, the password), so a stolen session or an accidental click cannot erase an account."""
    if user.role == "admin":
        raise HTTPException(403, "Administrator accounts cannot be deleted here")
    if body.email.strip().lower() != user.email:
        raise HTTPException(400, "The e-mail address you typed does not match this account")
    if user.password_set and not verify_password(body.password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user_id = user.id
    account_delete.delete_account(db, user)
    audit(db, None, None, "auth.account_deleted", "user", "")  # no identity, IP or browser is kept: only the fact that an account was deleted
    response.delete_cookie(COOKIE, path="/api/auth", domain=settings.COOKIE_DOMAIN or None)
    logger.info("account %s deleted by its owner", user_id[:8])
    return {"ok": True}


@router.post("/logout-all")
def logout_all(request: Request, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Sign out everywhere: every refresh token is revoked and every access token issued so far stops working."""
    version = user.token_version
    user = db.get(User, user.id, populate_existing=True, with_for_update=True)
    if not user or not user.is_active or user.token_version != version:
        raise HTTPException(401, "Session revoked")
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    audit(db, request, user.id, "auth.logout_all", "user", user.id)
    response.delete_cookie(COOKIE, path="/api/auth", domain=settings.COOKIE_DOMAIN or None)
    return {"ok": True}
