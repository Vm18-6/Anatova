"""E-mail confirmation: sending, links, enforcement. No mail provider is contacted; sends are captured or the HTTP/SMTP layer is faked."""

from __future__ import annotations

import re
from datetime import timedelta

import jwt
import pytest

from app.core.config import Settings, production_problems, settings
from app.core.security import create_access_token, utcnow
from app.db import session as dbsession
from app.db.models import User
from app.services import mailer, verification
from tests.conftest import PASSWORD, make_user


@pytest.fixture
def mail(monkeypatch):
    """Mail 'configured' and captured instead of sent."""
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "EMAIL_API_KEY", "test-key")
    monkeypatch.setattr(settings, "EMAIL_FROM", "no-reply@example.org")
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://app.example.org")
    sent: list[dict] = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, text, html: sent.append({"to": to, "subject": subject, "text": text, "html": html}) or True)
    return sent


def register(client, email, language="en", name="Dr Test"):
    return client.post("/api/auth/register", json={"email": email, "password": PASSWORD, "full_name": name, "language": language, "level": "student"})


def token_from(message: dict) -> str:
    return re.search(r"token=([A-Za-z0-9._-]+)", message["text"]).group(1)


def is_verified(email: str) -> bool:
    with dbsession.SessionLocal() as s:
        return s.query(User).filter_by(email=email).one().email_verified


# ------------------------------------------------------------------ sending


def test_registration_sends_one_confirmation_mail_with_a_working_link(client, mail):
    r = register(client, "verify.me@example.com")
    assert r.status_code == 201 and r.json()["user"]["auth"]["email_verified"] is False
    assert len(mail) == 1 and mail[0]["to"] == "verify.me@example.com"
    assert mail[0]["text"].count("https://app.example.org/verify-email?token=") == 1
    assert client.post("/api/auth/verify-email", json={"token": token_from(mail[0])}).json() == {"ok": True, "email": "verify.me@example.com"}
    assert is_verified("verify.me@example.com")
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert me["auth"]["email_verified"] is True


@pytest.mark.parametrize("lang,marker", [("en", "Confirm"), ("ru", "Подтвердите"), ("ar", "أكّد"), ("de", "Bestätigen")])
def test_the_mail_is_written_in_the_account_language(client, mail, lang, marker):
    register(client, f"lang.{lang}@example.com", language=lang)
    assert marker in mail[0]["subject"]
    if lang == "ar":
        assert 'dir="rtl"' in mail[0]["html"]
    if lang != "en":
        assert "Confirm your" not in mail[0]["subject"] + mail[0]["text"]  # nothing left in English


def test_the_name_is_escaped_in_the_html_body(client, mail):
    register(client, "xss@example.com", name='<script>alert(1)</script>')
    assert "<script>" not in mail[0]["html"] and "&lt;script&gt;" in mail[0]["html"]


def test_registration_works_when_mail_is_off_or_failing(client, monkeypatch):
    assert register(client, "nomail@example.com").status_code == 201  # not configured
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "EMAIL_API_KEY", "k")
    monkeypatch.setattr(settings, "EMAIL_FROM", "a@b.org")
    monkeypatch.setattr("app.services.mailer.httpx.post", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("provider down")))
    assert register(client, "providerdown@example.com").status_code == 201  # the real mailer swallows provider errors


def test_config_reports_mail_and_whether_confirmation_is_required(client, mail, monkeypatch):
    c = client.get("/api/auth/config").json()
    assert c["email_enabled"] is True and c["email_verification_required"] is False
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    assert client.get("/api/auth/config").json()["email_verification_required"] is True
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "")
    assert client.get("/api/auth/config").json()["email_verification_required"] is False  # never lock people out when mail cannot work


# ------------------------------------------------------------------ links


def test_a_link_cannot_be_forged_expired_or_borrowed_from_another_purpose(client, mail):
    u = make_user(client)
    now = utcnow()
    base = {"sub": u["id"], "email": u["email"], "purpose": "verify_email", "iss": settings.JWT_ISSUER}
    good = jwt.encode({**base, "exp": now + timedelta(hours=1)}, settings.SECRET_KEY, algorithm="HS256")
    bad = {
        "expired": jwt.encode({**base, "exp": now - timedelta(hours=1)}, settings.SECRET_KEY, algorithm="HS256"),
        "wrong key": jwt.encode({**base, "exp": now + timedelta(hours=1)}, "another-secret-" * 4, algorithm="HS256"),
        "wrong purpose": jwt.encode({**base, "purpose": "password_reset", "exp": now + timedelta(hours=1)}, settings.SECRET_KEY, algorithm="HS256"),
        "no purpose": jwt.encode({k: v for k, v in base.items() if k != "purpose"} | {"exp": now + timedelta(hours=1)}, settings.SECRET_KEY, algorithm="HS256"),
        "an access token": create_access_token(u["id"], "student", 0)[0],
        "garbage": "x" * 40,
    }
    for name, tok in bad.items():
        assert client.post("/api/auth/verify-email", json={"token": tok}).status_code == 400, name
    assert not is_verified(u["email"])
    assert client.post("/api/auth/verify-email", json={"token": good}).status_code == 200 and is_verified(u["email"])
    assert client.post("/api/auth/verify-email", json={"token": good}).status_code == 200  # repeating a click is harmless


def test_a_verification_link_is_not_an_access_token(client, mail):
    u = make_user(client)
    tok = verification.make_token(u["id"], u["email"])
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_a_link_for_an_address_that_changed_proves_nothing(client, mail):
    u = make_user(client)
    tok = verification.make_token(u["id"], u["email"])
    with dbsession.SessionLocal() as s:
        s.get(User, u["id"]).email = "changed." + u["email"]
        s.commit()
    assert client.post("/api/auth/verify-email", json={"token": tok}).status_code == 400


# ------------------------------------------------------------------ resend


def test_resend_has_a_cooldown_and_needs_a_signed_in_user(client, mail):
    assert client.post("/api/auth/resend-verification").status_code == 401
    u = make_user(client)
    mail.clear()  # sign-up itself sent one
    assert client.post("/api/auth/resend-verification", headers=u["headers"]).json() == {"sent": True}
    r = client.post("/api/auth/resend-verification", headers=u["headers"])
    assert r.status_code == 429 and r.headers["retry-after"] == "60"
    assert len(mail) == 1


def test_resend_for_a_verified_account_sends_nothing_and_without_mail_says_so(client, mail, monkeypatch):
    u = make_user(client)
    with dbsession.SessionLocal() as s:
        s.get(User, u["id"]).email_verified = True
        s.commit()
    mail.clear()
    assert client.post("/api/auth/resend-verification", headers=u["headers"]).json() == {"sent": False, "already_verified": True}
    assert mail == []
    other = make_user(client)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "")
    assert client.post("/api/auth/resend-verification", headers=other["headers"]).status_code == 503


# ------------------------------------------------------------------ enforcement


def test_when_required_an_unconfirmed_password_account_can_only_use_the_account_screens(client, mail, monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    u = make_user(client)
    r = client.get("/api/subjects", headers=u["headers"])
    assert r.status_code == 403 and r.json()["detail"]["code"] == "email_not_verified"
    assert client.post("/api/chat", headers=u["headers"], json={"message": "hello doctor"}).status_code == 403
    assert client.get("/api/auth/me", headers=u["headers"]).status_code == 200
    assert client.post("/api/auth/resend-verification", headers=u["headers"]).status_code == 200
    tok = token_from(mail[-1])
    assert client.post("/api/auth/verify-email", json={"token": tok}).status_code == 200
    assert client.get("/api/subjects", headers=u["headers"]).status_code == 200


def test_administrators_and_google_verified_accounts_are_exempt(client, mail, monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    admin = make_user(client, role="admin")
    assert client.get("/api/subjects", headers=admin["headers"]).status_code == 200
    verified = make_user(client)
    with dbsession.SessionLocal() as s:
        s.get(User, verified["id"]).email_verified = True
        s.commit()
    assert client.get("/api/subjects", headers=verified["headers"]).status_code == 200


def test_nothing_is_enforced_by_default(client):
    u = make_user(client)
    assert client.get("/api/subjects", headers=u["headers"]).status_code == 200


# ------------------------------------------------------------------ startup validation


def base_prod(**kw):
    env = dict(
        ENVIRONMENT="production", SECRET_KEY="k" * 48, DATABASE_URL="postgresql://u:pw@ep-x.neon.tech/db", FRONTEND_URL="https://a.example.org", CORS_ORIGINS="https://a.example.org",
        MANUAL_BILLING_TELEGRAM_URL="https://t.me/x", ADMIN_EMAIL="", ADMIN_PASSWORD="", _env_file=None,
    )
    return Settings(**{**env, **kw})


def test_requiring_confirmation_without_working_mail_is_refused_at_startup():
    assert any("REQUIRE_EMAIL_VERIFICATION" in p for p in production_problems(base_prod(REQUIRE_EMAIL_VERIFICATION=True)))
    ok = base_prod(REQUIRE_EMAIL_VERIFICATION=True, EMAIL_PROVIDER="resend", EMAIL_API_KEY="k", EMAIL_FROM="a@b.org")
    assert not any("EMAIL" in p for p in production_problems(ok))
    assert any("EMAIL_PROVIDER" in p for p in production_problems(base_prod(EMAIL_PROVIDER="sendgrid")))


# ------------------------------------------------------------------ providers (HTTP and SMTP are faked)


class Resp:
    def __init__(self, code):
        self.status_code = code


def test_brevo_request_shape_and_failure_handling(monkeypatch):
    calls = []
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "EMAIL_API_KEY", "secret-brevo")
    monkeypatch.setattr(settings, "EMAIL_FROM", "no-reply@example.org")
    monkeypatch.setattr("app.services.mailer.httpx.post", lambda url, **kw: calls.append((url, kw)) or Resp(201))
    assert mailer.send("to@example.com", "Subj", "text", "<b>html</b>") is True
    url, kw = calls[0]
    assert url == "https://api.brevo.com/v3/smtp/email" and kw["headers"]["api-key"] == "secret-brevo"
    assert kw["json"]["to"] == [{"email": "to@example.com"}] and kw["json"]["sender"]["email"] == "no-reply@example.org" and kw["timeout"] <= 20
    monkeypatch.setattr("app.services.mailer.httpx.post", lambda url, **kw: Resp(401))
    assert mailer.send("to@example.com", "S", "t", "h") is False
    monkeypatch.setattr("app.services.mailer.httpx.post", lambda url, **kw: (_ for _ in ()).throw(TimeoutError()))
    assert mailer.send("to@example.com", "S", "t", "h") is False  # never raises


def test_resend_request_shape(monkeypatch):
    calls = []
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "EMAIL_API_KEY", "re_secret")
    monkeypatch.setattr(settings, "EMAIL_FROM", "hi@example.org")
    monkeypatch.setattr("app.services.mailer.httpx.post", lambda url, **kw: calls.append((url, kw)) or Resp(200))
    assert mailer.send("to@example.com", "Subj", "text", "<b>html</b>") is True
    url, kw = calls[0]
    assert url == "https://api.resend.com/emails" and kw["headers"]["Authorization"] == "Bearer re_secret"
    assert kw["json"]["from"] == "ANATOVA <hi@example.org>" and kw["json"]["to"] == ["to@example.com"]


def test_smtp_uses_starttls_and_login(monkeypatch):
    log = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            log.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context=None):
            log.append(("starttls",))

        def login(self, u, p):
            log.append(("login", u))

        def send_message(self, msg):
            log.append(("send", msg["To"], msg["Subject"]))

    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(settings, "SMTP_USER", "user")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "pw")
    monkeypatch.setattr(settings, "EMAIL_FROM", "hi@example.org")
    monkeypatch.setattr("app.services.mailer.smtplib.SMTP", FakeSMTP)
    assert mailer.send("to@example.com", "Subj", "text", "<b>x</b>") is True
    assert [x[0] for x in log] == ["connect", "starttls", "login", "send"] and log[-1][1:] == ("to@example.com", "Subj")


def test_unconfigured_mailer_sends_nothing(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "")
    assert mailer.configured() is False and mailer.send("a@b.co", "s", "t", "h") is False


def test_resend_tells_the_truth_when_the_provider_refuses_and_lets_the_learner_retry_at_once(client, mail, monkeypatch):
    u = make_user(client)
    mail.clear()
    monkeypatch.setattr(mailer, "send", lambda *a, **k: False)  # the provider rejects every message
    r = client.post("/api/auth/resend-verification", headers=u["headers"])
    assert r.status_code == 502 and "could not be sent" in r.json()["detail"]
    r = client.post("/api/auth/resend-verification", headers=u["headers"])
    assert r.status_code == 502  # still the truth, not a 429 cooldown that would hide it
    monkeypatch.setattr(mailer, "send", lambda to, subject, text, html: mail.append({"to": to, "text": text}) or True)
    assert client.post("/api/auth/resend-verification", headers=u["headers"]).json() == {"sent": True}
    assert len(mail) == 1
