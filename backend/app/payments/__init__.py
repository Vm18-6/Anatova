from __future__ import annotations

from app.core.config import settings
from app.payments.base import BillingError, PaymentProvider
from app.payments.cloudpayments_provider import CloudPaymentsProvider
from app.payments.paddle_provider import PaddleProvider
from app.payments.stripe_provider import StripeProvider

PROVIDERS: dict[str, PaymentProvider] = {"stripe": StripeProvider(), "paddle": PaddleProvider(), "cloudpayments": CloudPaymentsProvider()}


def get_provider(name: str | None = None) -> PaymentProvider:
    """The configured provider (PAYMENT_PROVIDER), or a specific one by name (used by the webhook route)."""
    key = (name or settings.payment_provider_name).lower()
    if key not in PROVIDERS:
        raise BillingError("No payment provider is configured (set PAYMENT_PROVIDER to 'stripe', 'paddle' or 'cloudpayments').", 503, "billing_not_configured")
    return PROVIDERS[key]


def billing_enabled() -> bool:
    name = settings.payment_provider_name
    return bool(name) and PROVIDERS[name].configured()


__all__ = ["PROVIDERS", "get_provider", "billing_enabled", "BillingError", "PaymentProvider"]
