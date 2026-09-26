"""Deployment helpers: deploy/stripe_webhook.py and the cost guard rails of deploy/gcp.sh. No network, no cloud."""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "gcp.sh"
_spec = importlib.util.spec_from_file_location("stripe_webhook", ROOT / "deploy" / "stripe_webhook.py")
sw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sw)

URL = "https://anatova-123456789.us-central1.run.app/api/billing/webhook/stripe"
KEY = "sk_test_" + "K" * 24


class FakeStripe:
    def __init__(self, existing=()):
        self.calls, self.existing = [], list(existing)

    def __call__(self, key, method, path, data=None):
        self.calls.append((method, path, data))
        if method == "GET":
            return {"data": self.existing}
        if method == "DELETE":
            return {"deleted": True}
        return {"id": "we_new", "secret": "whsec_" + "S" * 24}


def test_it_creates_an_endpoint_and_returns_only_the_signing_secret(capsys):
    fake = FakeStripe()
    secret = sw.create(URL, KEY, call=fake)
    assert secret.startswith("whsec_")
    method, path, data = fake.calls[-1]
    assert (method, path) == ("POST", "/webhook_endpoints") and ("url", URL) in data
    assert {v for k, v in data if k == "enabled_events[]"} >= {"invoice.paid", "customer.subscription.updated", "checkout.session.completed", "charge.refunded"}
    err = capsys.readouterr().err
    assert secret not in err and KEY not in err  # neither the secret nor the key reaches a log line


def test_live_keys_and_non_public_urls_are_refused():
    for bad in ("sk_live_" + "K" * 24, "rk_live_" + "K" * 24, "pk_test_" + "K" * 24, ""):
        with pytest.raises(sw.StripeError, match="TEST-mode"):
            sw.create(URL, bad, call=FakeStripe())
    for bad in ("http://x.run.app/api/billing/webhook/stripe", "https://localhost:8010/api/billing/webhook/stripe"):
        with pytest.raises(sw.StripeError, match="public https"):
            sw.create(bad, KEY, call=FakeStripe())


def test_dry_run_contacts_nothing():
    fake = FakeStripe()
    assert sw.create(URL, KEY, dry_run=True, call=fake) == "" and fake.calls == []


def test_an_existing_endpoint_is_not_duplicated_unless_replace_is_given():
    fake = FakeStripe(existing=[{"id": "we_old", "url": URL}])
    with pytest.raises(sw.StripeError, match="already exists"):
        sw.create(URL, KEY, call=fake)
    assert [c[0] for c in fake.calls] == ["GET"]  # nothing was changed
    fake = FakeStripe(existing=[{"id": "we_old", "url": URL}, {"id": "we_other", "url": "https://elsewhere.example/hook"}])
    assert sw.create(URL, KEY, replace=True, call=fake).startswith("whsec_")
    assert ("DELETE", "/webhook_endpoints/we_old", None) in fake.calls and not any("we_other" in c[1] for c in fake.calls)


def test_a_stripe_error_never_leaks_the_key(monkeypatch):
    import io
    import urllib.error

    def boom(req, timeout=30):
        raise urllib.error.HTTPError(req.full_url, 401, "x", {}, io.BytesIO(b'{"error":{"message":"Invalid API Key provided: ' + KEY.encode() + b'"}}'))

    monkeypatch.setattr(sw.urllib.request, "urlopen", boom)
    with pytest.raises(sw.StripeError) as e:
        sw.request(KEY, "GET", "/webhook_endpoints")
    assert KEY not in str(e.value) and "401" in str(e.value)


# ----------------------------------------------------------------------------- gcp.sh guard rails (static checks of the script text)


def _script() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_the_script_is_valid_bash():
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash not available")
    assert subprocess.run([bash, "-n", str(SCRIPT)], capture_output=True, text=True).returncode == 0


def test_the_script_keeps_the_service_inside_the_free_tier():
    s = _script()
    assert re.search(r"^MIN_INSTANCES=0$", s, re.M) and re.search(r"^MAX_INSTANCES=1$", s, re.M)
    assert '--min-instances "$MIN_INSTANCES"' in s and '--max-instances "$MAX_INSTANCES"' in s and "--cpu-throttling" in s
    assert "--no-cpu-throttling" not in s and "--cpu-boost" not in s and "min-instances 1" not in s
    assert re.search(r'REGION="\$\{REGION:-us-central1\}"', s)


def test_the_script_creates_no_paid_infrastructure():
    s = _script()
    executable = "\n".join(line for line in s.splitlines() if not line.lstrip().startswith("#"))
    for forbidden in ("gcloud sql", "sqladmin", "cloudsql", "firebase", "domain-mappings", "gcloud run jobs", "compute instances"):
        assert forbidden not in executable, forbidden


def test_the_script_holds_no_secret_values_and_keeps_exactly_six_secrets():
    s = _script()
    assert not re.search(r"(sk_(test|live)_|whsec_|gsk_|xai-)[A-Za-z0-9]{8,}", s)
    ids = re.findall(r"=(anatova-[a-z-]+)", s.split("declare -A SECRET_ID=(")[1].split(")")[0])
    assert len(ids) == 6 == len(set(ids))  # Secret Manager's free allowance is 6 active versions


def test_the_cloud_run_environment_matches_the_free_architecture():
    s = _script()
    for expected in ("EMBEDDING_PROVIDER=local", "STORE_UPLOADED_FILES=false", "OLLAMA_BASE_URL=", "AI_FALLBACK_ORDER=groq", "PAYMENT_PROVIDER=stripe", "AUTO_CREATE_TABLES=false", "ENVIRONMENT=production"):
        assert expected in s, expected
    assert "FRONTEND_URL=$url;BACKEND_URL=$url;CORS_ORIGINS=$url" in s  # one origin: the web app is served by the API


def test_migrations_run_locally_against_the_direct_neon_endpoint_before_the_deploy():
    s = _script()
    assert "-pooler" in s and "alembic upgrade head" in s and "alembic check" in s
    order = next(m for m in re.findall(r"all\) (.*?) ;;", s) if "cmd_migrate" in m)  # the command sequence, not the PROJECT check
    assert order.index("cmd_migrate") < order.index("cmd_deploy") and order.index("cmd_webhook") < order.index("cmd_secrets")


def test_the_deploy_env_file_loader_reads_only_known_names_and_never_evaluates_anything(tmp_path):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash not available")
    (tmp_path / ".env.deploy").write_bytes(
        b'NEON_DATABASE_URL="postgresql://u:p@ep-x.neon.tech/db?sslmode=require"\r\n# comment\r\nGROQ_API_KEY=gsk_x\r\nSTRIPE_PRICE_PRO=\'price_q\'\r\n'
        b"EVIL=$(touch pwned)\r\nADMIN_EMAIL=ops@example.com\r\n"
    )
    script = (
        f'source <(sed -n "/^load_deploy_env() {{/,/^}}/p" "{SCRIPT.as_posix()}"); load_deploy_env; '
        'echo "$NEON_DATABASE_URL|$GROQ_API_KEY|$STRIPE_PRICE_PRO|$ADMIN_EMAIL|${EVIL:-unset}"'
    )
    env = {k: v for k, v in __import__("os").environ.items() if k not in ("NEON_DATABASE_URL", "GROQ_API_KEY", "STRIPE_PRICE_PRO", "ADMIN_EMAIL")}
    r = subprocess.run([bash, "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert r.stdout.strip() == "postgresql://u:p@ep-x.neon.tech/db?sslmode=require|gsk_x|price_q|ops@example.com|unset", r.stderr
    assert not (tmp_path / "pwned").exists()
    r = subprocess.run([bash, "-c", script], cwd=tmp_path, env={**env, "GROQ_API_KEY": "from_env"}, capture_output=True, text=True)
    assert r.stdout.split("|")[1] == "from_env"  # an exported value wins over the file


def test_the_database_commands_need_no_google_project_but_the_cloud_commands_do(tmp_path):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash not available")
    import os

    env = {k: v for k, v in os.environ.items() if k not in ("PROJECT", "NEON_DATABASE_URL")}
    for cmd in ("setup", "webhook", "secrets", "build", "deploy", "budget", "verify", "all"):
        r = subprocess.run([bash, str(SCRIPT), cmd], cwd=tmp_path, env=env, capture_output=True, text=True)
        assert r.returncode != 0 and "PROJECT" in r.stderr, cmd
    for cmd in ("neon", "neon-verify", "migrate"):  # these stop at the missing database URL, not at a missing Google project
        r = subprocess.run([bash, str(SCRIPT), cmd], cwd=tmp_path, env=env, capture_output=True, text=True)
        assert r.returncode != 0 and "NEON_DATABASE_URL" in r.stderr and "PROJECT" not in r.stderr, cmd


def test_the_migration_verifies_the_result_and_the_pooled_endpoint_is_rejected_first(tmp_path):
    s = _script()
    assert "neon_check.py --after-migration" in s and "cmd_neon_verify" in s
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash not available")
    import os

    env = {**os.environ, "NEON_DATABASE_URL": "postgresql://u:pw-secret@ep-x-pooler.us-east-2.aws.neon.tech/db?sslmode=require"}
    for cmd in ("neon", "neon-verify", "migrate"):
        r = subprocess.run([bash, str(SCRIPT), cmd], cwd=tmp_path, env=env, capture_output=True, text=True)
        assert r.returncode != 0 and "pooled" in r.stderr, cmd
        assert "pw-secret" not in r.stdout + r.stderr and "ep-x-pooler" not in r.stdout + r.stderr  # neither password nor host is ever echoed


def test_neon_check_needs_a_url_and_never_prints_one():
    import os
    import sys

    env = {k: v for k, v in os.environ.items() if k != "NEON_DATABASE_URL"}
    r = subprocess.run([sys.executable, str(ROOT / "deploy" / "neon_check.py")], env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "NEON_DATABASE_URL" in (r.stdout + r.stderr)
