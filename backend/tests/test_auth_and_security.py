from __future__ import annotations

import httpx
import jwt
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.core.ssrf import UnsafeURL, safe_fetch, set_transport, validate_public_url
from app.db.models import AuditLog, RefreshToken, User
from tests.conftest import PASSWORD, make_user


def _register(client, email="alice@example.com", password=PASSWORD):
    return client.post("/api/auth/register", json={"email": email, "password": password, "full_name": "Alice", "language": "ar", "level": "intern"})


def test_register_login_me_flow(client):
    r = _register(client, "flow@example.com")
    assert r.status_code == 201
    assert r.json()["user"]["profile"]["language"] == "ar" and r.json()["user"]["entitlements"]["plan"] == "FREE"
    login = client.post("/api/auth/login", json={"email": "FLOW@example.com", "password": PASSWORD})  # case-insensitive email
    assert login.status_code == 200
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "flow@example.com"


def test_duplicate_and_weak_passwords_rejected(client):
    assert _register(client, "dup@example.com").status_code == 201
    assert _register(client, "dup@example.com").status_code == 409
    for pw in ("short1A!", "alllowercase12345", "ALLUPPERCASEHERE!!"):  # <10 chars, or fewer than 3 of the 4 character classes
        assert _register(client, f"weak{len(pw)}@example.com", pw).status_code == 422


def test_passwords_are_hashed_never_plaintext(client, db):
    _register(client, "hash@example.com")
    u = db.scalar(select(User).where(User.email == "hash@example.com"))
    assert PASSWORD not in u.password_hash and u.password_hash.startswith("$2")
    assert verify_password(PASSWORD, u.password_hash) and not verify_password("wrong", u.password_hash)
    long_pw = "A1!" + "x" * 200  # longer than bcrypt's 72-byte limit must still be fully significant
    h = hash_password(long_pw)
    assert verify_password(long_pw, h) and not verify_password(long_pw[:-1] + "y", h)


def test_wrong_password_is_generic_and_audited(client, db):
    _register(client, "gen@example.com")
    r1 = client.post("/api/auth/login", json={"email": "gen@example.com", "password": "Wrong-Passw0rd!"})
    r2 = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "Wrong-Passw0rd!"})
    assert r1.status_code == r2.status_code == 401 and r1.json() == r2.json()
    assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.login_failed"))


def test_lockout_after_repeated_failures(client, monkeypatch):
    monkeypatch.setattr(settings, "MAX_FAILED_LOGINS", 3)
    _register(client, "lock@example.com")
    for _ in range(3):
        client.post("/api/auth/login", json={"email": "lock@example.com", "password": "Wrong-Passw0rd!"})
    assert client.post("/api/auth/login", json={"email": "lock@example.com", "password": PASSWORD}).status_code == 429


def test_refresh_rotation_and_reuse_detection(client):
    tokens = _register(client, "rot@example.com").json()
    first = tokens["refresh_token"]
    second = client.post("/api/auth/refresh", json={"refresh_token": first})
    assert second.status_code == 200 and second.json()["refresh_token"] != first
    reuse = client.post("/api/auth/refresh", json={"refresh_token": first})  # stolen/replayed token
    assert reuse.status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": second.json()["refresh_token"]}).status_code == 401  # whole family revoked


def test_logout_revokes_refresh_token(client, db):
    t = _register(client, "out@example.com").json()
    assert client.post("/api/auth/logout", json={"refresh_token": t["refresh_token"]}).status_code == 200
    assert client.post("/api/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401
    assert db.scalar(select(RefreshToken).where(RefreshToken.revoked_at.is_not(None)))


def test_refresh_cookie_is_httponly(client):
    r = _register(client, "cookie@example.com")
    cookie = r.headers.get("set-cookie", "")
    assert "anatova_rt=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/api/auth" in cookie


def test_protected_routes_require_valid_token(client):
    for path in ("/api/auth/me", "/api/profile", "/api/conversations", "/api/questions", "/api/admin/users"):
        assert client.get(path).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401
    forged = jwt.encode({"sub": "x", "role": "admin", "type": "access", "exp": 9999999999}, "another-secret-key-that-is-long-enough-1234", algorithm="HS256")
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_expired_and_wrong_type_tokens_rejected(client, student):
    expired = jwt.encode({"sub": student["id"], "role": "student", "type": "access", "exp": 1000}, settings.SECRET_KEY, algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    refresh_like = jwt.encode({"sub": student["id"], "type": "refresh", "exp": 9999999999}, settings.SECRET_KEY, algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {refresh_like}"}).status_code == 401


def test_deactivated_user_loses_access(client, admin, student):
    assert client.patch(f"/api/admin/users/{student['id']}", headers=admin["headers"], json={"is_active": False}).status_code == 200
    assert client.get("/api/auth/me", headers=student["headers"]).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": student["refresh"]}).status_code == 401


def test_role_and_ownership_enforced_server_side(client, student, admin, premium):
    assert client.get("/api/admin/users", headers=student["headers"]).status_code == 403
    assert client.get("/api/admin/analytics", headers=student["headers"]).status_code == 403
    assert client.post("/api/admin/exams", headers=student["headers"], json={"code": "x-test", "name": "X test"}).status_code == 403
    # a student cannot escalate themselves through the profile API
    r = client.put("/api/profile", headers=student["headers"], json={"role": "admin", "full_name": "Hacker"})
    assert r.status_code == 200
    assert client.get("/api/admin/users", headers=student["headers"]).status_code == 403
    # ownership: another user's resources are invisible (404, not 403, to avoid leaking existence)
    card = client.post("/api/flashcards", headers=premium["headers"], json={"front": "a", "back": "b"}).json()
    other = make_user(client, "PREMIUM")
    assert client.put(f"/api/flashcards/{card['id']}", headers=other["headers"], json={"front": "hacked"}).status_code == 404
    assert client.delete(f"/api/flashcards/{card['id']}", headers=other["headers"]).status_code == 404


def test_admin_cannot_demote_self(client, admin):
    assert client.patch(f"/api/admin/users/{admin['id']}", headers=admin["headers"], json={"role": "student"}).status_code == 400
    assert client.patch(f"/api/admin/users/{admin['id']}", headers=admin["headers"], json={"is_active": False}).status_code == 400


def test_change_password_revokes_sessions(client):
    t = _register(client, "chg@example.com").json()
    h = {"Authorization": f"Bearer {t['access_token']}"}
    assert client.post("/api/auth/change-password", headers=h, json={"current_password": "bad", "new_password": "N3w-Passw0rd!!"}).status_code == 400
    assert client.post("/api/auth/change-password", headers=h, json={"current_password": PASSWORD, "new_password": "N3w-Passw0rd!!"}).status_code == 200
    assert client.post("/api/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "chg@example.com", "password": "N3w-Passw0rd!!"}).status_code == 200


# --------------------------------------------------------------------------- HTTP hardening


def test_security_headers_and_cors(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173" and r.headers["access-control-allow-credentials"] == "true"
    evil = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in evil.headers
    assert client.get("/api/health").headers["cache-control"] == "no-store"


def test_rate_limiting_on_auth_endpoints(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_PER_MIN", 5)
    codes = [client.post("/api/auth/login", json={"email": "x@example.com", "password": "nope"}).status_code for _ in range(8)]
    assert codes.count(429) >= 3 and "Retry-After" in client.post("/api/auth/login", json={"email": "x@example.com", "password": "nope"}).headers


def test_sql_injection_strings_are_inert(client, premium):
    for payload in ("' OR '1'='1", "1; DROP TABLE users;--", "%' UNION SELECT password_hash FROM users--"):
        assert client.get("/api/questions", headers=premium["headers"], params={"q": payload}).status_code == 200
        assert client.post("/api/auth/login", json={"email": payload, "password": payload}).status_code == 401
    assert client.get("/api/auth/me", headers=premium["headers"]).status_code == 200


def test_input_validation_rejects_bad_payloads(client, premium):
    h = premium["headers"]
    assert client.post("/api/chat", headers=h, json={"message": ""}).status_code == 422
    assert client.post("/api/chat", headers=h, json={"message": "x" * 9000}).status_code == 422
    assert client.post("/api/chat", headers=h, json={"message": "hi", "language": "xx"}).status_code == 422
    assert client.post("/api/flashcards", headers=h, json={"front": "", "back": "b"}).status_code == 422


def test_ssrf_validation_blocks_internal_targets():
    for bad in ("http://127.0.0.1/admin", "http://localhost:8000", "http://169.254.169.254/latest/meta-data", "http://10.0.0.5", "http://[::1]/", "file:///etc/passwd", "ftp://example.com", "http://user:pw@example.com", "http://example.com:22", "http://metadata.google.internal/", "http://192.168.1.1"):
        with pytest.raises(UnsafeURL):
            validate_public_url(bad)
    validate_public_url("https://8.8.8.8/path")


def test_safe_fetch_blocks_redirect_to_internal_and_untrusted_domains():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.who.int":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})
        return httpx.Response(200, text="<html>ok</html>", headers={"content-type": "text/html"})

    set_transport(httpx.MockTransport(handler))
    try:
        with pytest.raises(UnsafeURL):
            safe_fetch("https://www.who.int/x")  # authoritative host, but redirects to a metadata IP
        with pytest.raises(UnsafeURL):
            safe_fetch("https://random-blog.example.com/x")  # not on the authoritative allow-list
        assert safe_fetch("https://www.cdc.gov/page").text == "<html>ok</html>"
    finally:
        set_transport(None)


def test_safe_fetch_rejects_binary_content_and_caps_size():
    set_transport(httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 5000, headers={"content-type": "application/zip"})))
    try:
        with pytest.raises(UnsafeURL):
            safe_fetch("https://www.nih.gov/a.zip")
    finally:
        set_transport(httpx.MockTransport(lambda r: httpx.Response(200, content=b"y" * 5000, headers={"content-type": "text/plain"})))
    try:
        assert safe_fetch("https://www.nih.gov/a.txt", max_bytes=1000).truncated
    finally:
        set_transport(None)


def test_access_token_lifetime_is_short():
    tok, exp = create_access_token("u1", "student")
    assert jwt.decode(tok, settings.SECRET_KEY, algorithms=["HS256"])["sub"] == "u1"
    assert settings.ACCESS_TOKEN_MINUTES <= 60
