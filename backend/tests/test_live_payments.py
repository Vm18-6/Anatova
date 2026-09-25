"""SANDBOX payment tests against the real Stripe (test mode) and Paddle (sandbox) APIs.

They run only when sandbox credentials are present in the environment and are skipped otherwise, so a green run without credentials
proves nothing about the live integration. Run with:
    ANATOVA_LIVE=1 STRIPE_SECRET_KEY=sk_test_... STRIPE_PRICE_PRO=price_... pytest -m live tests/test_live_payments.py -s
    ANATOVA_LIVE=1 PADDLE_API_KEY=... PADDLE_ENVIRONMENT=sandbox PADDLE_PRICE_PRO=pri_... pytest -m live tests/test_live_payments.py -s
No card is charged: the tests only create a customer and a hosted checkout session/transaction.
"""

from __future__ import annotations

import os

import pytest

from app.core.config import settings
from app.payments import PROVIDERS
from app.payments.base import PaymentProvider

pytestmark = pytest.mark.live


@pytest.fixture(autouse=True)
def _real_transport():
    PaymentProvider.set_transport(None)


def _need(name: str, *vars_: str):
    missing = [v for v in vars_ if not (os.environ.get(v) or getattr(settings, v, ""))]  # shell environment or the git-ignored .env
    if missing:
        pytest.skip(f"{name} sandbox not tested: set {', '.join(missing)}")


def test_stripe_test_mode_customer_and_checkout_session():
    _need("Stripe", "STRIPE_SECRET_KEY", "STRIPE_PRICE_PRO", "STRIPE_PRICE_PREMIUM")
    p = PROVIDERS["stripe"]
    assert p.configured() and p.mode() == "test", "refusing to run against a live Stripe key"
    cid = p.create_customer(user_id="live-test-user", email="anatova-live-test@example.com", name="ANATOVA Live Test")
    assert cid.startswith("cus_")
    s = p.create_checkout(user_id="live-test-user", customer_id=cid, plan="PRO", success_url="https://example.com/ok", cancel_url="https://example.com/cancel")
    assert s.id.startswith("cs_test_") and s.url.startswith("https://checkout.stripe.com/")
    s2 = p.create_checkout(user_id="live-test-user", customer_id=cid, plan="PREMIUM", success_url="https://example.com/ok", cancel_url="https://example.com/cancel")
    assert s2.id.startswith("cs_test_") and s2.id != s.id  # both configured prices are valid recurring prices of this Stripe account


def test_paddle_sandbox_customer_and_transaction():
    _need("Paddle", "PADDLE_API_KEY", "PADDLE_PRICE_PRO")
    assert settings.PADDLE_ENVIRONMENT == "sandbox", "refusing to run against production Paddle"
    p = PROVIDERS["paddle"]
    cid = p.create_customer(user_id="live-test-user", email=f"anatova-live-{os.urandom(3).hex()}@example.com", name="ANATOVA Live Test")
    assert cid.startswith("ctm_")
    s = p.create_checkout(user_id="live-test-user", customer_id=cid, plan="PRO", success_url="https://example.com/ok", cancel_url="https://example.com/cancel")
    assert s.id.startswith("txn_") and s.url.startswith("https://")
