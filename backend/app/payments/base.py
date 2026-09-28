"""Payment provider abstraction. ANATOVA never depends on one processor: Stripe and Paddle implement the same interface.

Card numbers, CVV and bank details never reach this application - checkout and the billing portal are hosted by the provider.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx

from app.ai.providers import redact
from app.core.config import settings

PAID_PLANS = ("PRO", "PREMIUM")


class BillingError(Exception):
    """A billing operation failed. `status_code` is what the API should answer with; messages never contain credentials."""

    def __init__(self, message: str, status_code: int = 502, code: str = "billing_error") -> None:
        super().__init__(redact(message))
        self.status_code = status_code
        self.code = code


class WebhookError(Exception):
    """The webhook could not be authenticated (bad or missing signature, stale timestamp, malformed body)."""


@dataclass
class CheckoutSession:
    id: str
    url: str


@dataclass
class NormalizedEvent:
    """Provider-neutral view of a webhook event."""

    provider: str
    event_id: str
    event_type: str
    created_at: datetime
    kind: str  # subscription | payment_failed | payment_succeeded | refund | customer_link | check | ignored
    # "check" is a pre-payment validation probe (CloudPayments' Check notification): apply_event() only validates and never
    # mutates the database for it. `status` doubles as the validation verdict for this kind: "valid" | "unknown_account" | "amount_mismatch".
    user_id: str | None = None
    user_hint: str | None = None  # weaker than user_id: only used when no stored subscription/customer link identifies the user
    customer_id: str | None = None
    subscription_id: str | None = None
    email: str = ""
    plan: str | None = None
    price_id: str | None = None
    status: str | None = None  # active | trialing | past_due | canceled | unpaid | incomplete | paused | expired
    period_start: datetime | None = None
    period_end: datetime | None = None
    cancel_at_period_end: bool | None = None
    canceled_at: datetime | None = None
    refund_full: bool = False
    raw: dict = field(default_factory=dict)


def from_unix(value) -> datetime | None:  # noqa: ANN001
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc) if value else None
    except (TypeError, ValueError, OverflowError):
        return None


def from_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def constant_time_any(expected: str, candidates: list[str]) -> bool:
    return any(hmac.compare_digest(expected, c) for c in candidates)


def hmac_sha256_hex(secret: str, message: str) -> str:
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


def check_timestamp(ts: int, now: float | None = None) -> None:
    """Replay protection: reject signatures whose timestamp is outside the tolerance window (either direction)."""
    if abs((now if now is not None else time.time()) - ts) > settings.WEBHOOK_TOLERANCE_SECONDS:
        raise WebhookError("timestamp outside the tolerance window")


class PaymentProvider(ABC):
    name: str = ""
    _transport: httpx.BaseTransport | None = None

    # Capability flags. Defaults match Stripe/Paddle's actual behaviour so adding a provider that differs (see CloudPaymentsProvider)
    # never changes existing providers. The billing service and API read these instead of branching on `provider.name`.
    supports_scheduled_cancellation: bool = True  # cancel(at_period_end=True) keeps access until the paid period ends, not immediately
    supports_resume: bool = True  # a scheduled cancellation can be undone with resume() before it takes effect
    supports_portal: bool = True  # create_portal() returns a real self-service billing management URL
    confirms_plan_change_synchronously: bool = False  # change_plan()'s own HTTP response (not a later webhook) is authoritative

    @classmethod
    def set_transport(cls, t: httpx.BaseTransport | None) -> None:
        cls._transport = t

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=settings.PAYMENT_TIMEOUT_SECONDS, transport=self._transport, headers={"User-Agent": "ANATOVA/2.0"})

    # ------------------------------------------------------------------ configuration
    @abstractmethod
    def configured(self) -> bool: ...

    @abstractmethod
    def webhook_configured(self) -> bool: ...

    @abstractmethod
    def mode(self) -> str:
        """'test' (sandbox) | 'live' | 'unconfigured'."""

    @abstractmethod
    def price_id(self, plan: str) -> str: ...

    @abstractmethod
    def plan_for_price(self, price_id: str | None) -> str | None: ...

    # ------------------------------------------------------------------ API operations
    @abstractmethod
    def create_customer(self, *, user_id: str, email: str, name: str) -> str: ...

    @abstractmethod
    def create_checkout(self, *, user_id: str, customer_id: str, plan: str, success_url: str, cancel_url: str) -> CheckoutSession: ...

    @abstractmethod
    def create_portal(self, *, customer_id: str, return_url: str, subscription_id: str | None = None) -> str: ...

    @abstractmethod
    def change_plan(self, *, subscription_id: str, plan: str, upgrade: bool) -> None: ...

    @abstractmethod
    def cancel(self, *, subscription_id: str, at_period_end: bool = True) -> None: ...

    @abstractmethod
    def resume(self, *, subscription_id: str) -> None: ...

    # ------------------------------------------------------------------ webhooks
    @abstractmethod
    def verify_webhook(self, payload: bytes, headers: Mapping[str, str], now: float | None = None, notification_type: str | None = None) -> dict:
        """Authenticate the request (signature + timestamp) and return the decoded event. Raises WebhookError.

        `notification_type` is only meaningful for providers whose webhook URL itself carries the event kind (CloudPayments
        configures one URL per notification type in its Back Office, unlike Stripe/Paddle which put a `type` field in the body).
        """

    @abstractmethod
    def normalize(self, event: dict) -> NormalizedEvent: ...

    def webhook_ack(self, result: dict) -> dict:
        """JSON body returned to the provider once a webhook delivery has been processed (or ignored).

        Default matches Stripe/Paddle's existing contract, which is purely informational: neither inspects the response body,
        only the HTTP status. Override when the provider's own retry/accept logic depends on the body (see CloudPaymentsProvider).
        """
        return {"received": True, **{k: v for k, v in result.items() if k in ("status", "outcome", "event_id")}}
