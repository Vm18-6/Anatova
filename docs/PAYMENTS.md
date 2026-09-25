# Payments and subscriptions

ANATOVA sells two paid plans, **PRO** and **PREMIUM**, on top of **FREE**. Payments are handled by a hosted provider (Stripe or Paddle) behind one interface; card numbers, CVV and bank details never touch ANATOVA.

## Verification status (read this first)

| Piece | Status |
|---|---|
| Webhook signature verification (Stripe + Paddle), timestamp/replay protection, idempotency, ordering, transaction safety | **Tested** (64 backend tests; signatures generated with each provider's documented algorithm) |
| Subscription lifecycle -> entitlements (activate, renew, fail + grace, cancel-at-period-end, expire, upgrade, downgrade, refund) | **Tested** |
| Checkout / portal / change-plan / cancel / resume **request construction** | **Tested against a mock transport** (exact endpoints, form/JSON fields, headers) |
| Real Stripe test-mode and Paddle sandbox API calls | **IMPLEMENTED - NOT LIVE TESTED.** No Stripe/Paddle credentials existed in development. `tests/test_live_payments.py` runs them automatically when credentials are present. |
| Hosted checkout, customer portal, real webhook deliveries from the providers | **IMPLEMENTED - NOT LIVE TESTED** |

Do not announce "payments work" until you have run the sandbox checklist below with your own accounts.

## Choosing a provider

Set `PAYMENT_PROVIDER=stripe` or `paddle`. Both are implemented; ANATOVA does not decide for you because the right choice depends on facts about your business that the code cannot know:

| | Stripe | Paddle Billing |
|---|---|---|
| Role | you are the seller; Stripe is the processor | **merchant of record**: Paddle is the seller, collects and remits VAT/sales tax, handles invoices and chargebacks |
| Availability | limited to [supported business countries](https://stripe.com/global) | requires approval of your product/website; supports many more seller countries |
| Tax compliance | your responsibility (Stripe Tax is an add-on) | included |
| Test environment | test mode, test keys, Stripe CLI | separate sandbox account and API host |

Check business eligibility with each provider before committing.

## Flow

```
User -> /subscription -> Upgrade
   -> POST /api/billing/checkout {plan}      (server creates the customer + a hosted checkout, returns its URL)
   -> provider checkout (user pays)          (redirect back to /subscription?checkout=success proves NOTHING)
   -> provider webhook -> POST /api/billing/webhook/<provider>
        verify signature + timestamp -> record event (idempotent) -> update Subscription -> entitlements change
   -> the page polls /api/subscription until the webhook has changed the plan, then shows "plan active"
```

`Subscription` is the single source of truth for entitlements (`services/entitlements.user_plan` -> `has_access`). Every protected endpoint checks entitlements server-side; the frontend only mirrors them.

## Lifecycle rules

| Provider event (normalised) | Effect |
|---|---|
| subscription created / activated / updated | plan from the **price id** (never from client data or metadata when the price is known), status, period start/end, cancel-at-period-end |
| status `active` / `trialing` | access until `current_period_end` + `BILLING_PERIOD_SLACK_DAYS` (covers a delayed renewal webhook) |
| invoice / transaction **payment failed** | status `past_due`; access continues for `BILLING_GRACE_DAYS` (default 7) then lapses |
| payment succeeded after a failure | back to `active`, grace cleared, period extended |
| **cancel-at-period-end** requested | `cancel_at_period_end=true`, plan stays until the period ends, then the provider sends canceled |
| canceled / deleted / expired / unpaid / paused / incomplete | plan set to FREE |
| **full refund** | access revoked at once (`REFUND_REVOKES_ACCESS=false` to only record it); partial refunds are recorded only |
| upgrade / downgrade | requested through the API (`/api/billing/change-plan`) or the portal; the plan changes **only** when the provider's webhook confirms. Upgrades are prorated; Stripe downgrades take effect immediately without proration |

Out-of-order deliveries are handled: an event older than the newest applied one for the same subscription is acknowledged and ignored. A late event about a previous subscription cannot cancel the current one. A paying customer whose price cannot be mapped to a plan makes the event **fail** (visible in Admin -> Subscriptions, retried by the provider) instead of silently leaving them on FREE.

## Webhook security

* HMAC-SHA256 signature verified in constant time over the raw body; multiple signatures accepted (secret rotation).
* Timestamp must be within `WEBHOOK_TOLERANCE_SECONDS` (default 300) in both directions - replay protection.
* Idempotency: `(provider, event_id)` is unique in `payment_events`; duplicates are acknowledged without re-applying. Concurrent duplicates are resolved by the unique constraint.
* Transaction safety: the subscription change, audit rows and the event record commit together; on any error everything rolls back, the event is marked `failed`, HTTP 500 is returned and the provider retries.
* No secret configured -> the endpoint answers 503 (an unauthenticated webhook is never accepted). Invalid signatures answer 400, are audited (`billing.webhook_rejected`) and leave no event record.
* Payload limit 1 MB; dedicated rate-limit bucket; no authentication cookie is needed or used on this route.
* Stored events contain the provider payload (customer email, ids) but never signatures, keys or card data.

## Setup: Stripe

1. Dashboard (test mode): create two products with **recurring monthly** prices (PRO, PREMIUM); copy the `price_...` ids.
2. Developers -> Webhooks -> add endpoint `<BACKEND_URL>/api/billing/webhook/stripe` with events: `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`, `customer.subscription.paused`, `customer.subscription.resumed`, `invoice.paid`, `invoice.payment_succeeded`, `invoice.payment_failed`, `charge.refunded`. Copy the signing secret (`whsec_...`).
3. Settings -> Billing -> Customer portal: enable it (needed for **Manage billing**); allow cancellation, payment-method updates and plan switching between your two prices.
4. `.env`: `PAYMENT_PROVIDER=stripe`, `STRIPE_SECRET_KEY=sk_test_...`, `STRIPE_WEBHOOK_SECRET=whsec_...`, `STRIPE_PRICE_PRO`, `STRIPE_PRICE_PREMIUM`, `FRONTEND_URL`, `BACKEND_URL`.
5. Local testing: `stripe listen --forward-to http://127.0.0.1:8010/api/billing/webhook/stripe` prints a `whsec_...` for the local endpoint; test card `4242 4242 4242 4242`; failed renewal: `4000 0000 0000 0341`.

## Setup: Paddle Billing

1. Create a **sandbox** account; add two products with recurring monthly prices; copy the `pri_...` ids.
2. Checkout settings: set a **default payment link** and approve your `FRONTEND_URL` domain (Paddle rejects transactions otherwise).
3. Developer tools -> Notifications: add a destination `<BACKEND_URL>/api/billing/webhook/paddle` with events: `subscription.created`, `.activated`, `.updated`, `.canceled`, `.paused`, `.resumed`, `.past_due`, `.trialing`, `transaction.completed`, `transaction.payment_failed`, `transaction.past_due`, `adjustment.created`, `adjustment.updated`. Copy the endpoint secret key.
4. Developer tools -> Authentication: create an API key with write access to customers, transactions, subscriptions.
5. `.env`: `PAYMENT_PROVIDER=paddle`, `PADDLE_API_KEY`, `PADDLE_WEBHOOK_SECRET`, `PADDLE_PRICE_PRO`, `PADDLE_PRICE_PREMIUM`, `PADDLE_ENVIRONMENT=sandbox`.
6. Webhooks need a public URL: use a tunnel (e.g. `cloudflared`, `ngrok`) for local sandbox tests.

## Sandbox acceptance checklist (do this before going live)

1. `pytest -m live tests/test_live_payments.py` with your sandbox keys passes (customer + hosted checkout created).
2. Upgrade FREE -> PRO with a test card; the page shows "waiting" then "active"; Admin -> Subscriptions shows a `processed` event and the plan.
3. Replay the same webhook from the dashboard: event shows as duplicate, nothing changes.
4. Cancel in the portal: the page shows "cancels on ..."; access continues; after the period (use the provider's test clock) plan returns to FREE.
5. Failed renewal (test card / Paddle sandbox): status "Payment failed", access for the grace window, then FREE.
6. Refund the payment in the dashboard: access ends.
7. Send a webhook with a wrong signature (e.g. `curl -X POST -d '{}' <URL>`): HTTP 400 and an `billing.webhook_rejected` audit row.
8. Switch to live keys/prices and repeat 2 with a small real payment; then refund it.

## Operations

* **Admin -> Subscriptions**: provider configuration (never shows secrets), subscription counts by source/plan/status, webhook events with a status filter; failed events can be **reprocessed** after the cause is fixed (e.g. a missing price mapping).
* Set `PAYMENTS_MODE=disabled` (forced in production) so nobody can switch plans without paying. Administrators can still grant plans (source `admin`).
* Stripe/Paddle retry failed webhooks with back-off for days; answer 2xx only after the event is durably recorded (that is what the handler does).
* Data protection: payment events contain customer e-mail and provider ids. Purge old `payment_events` rows according to your retention policy; ANATOVA keeps no card data.
