# Payments and subscriptions

ANATOVA sells two paid plans, **PRO** and **PREMIUM**, on top of **FREE**. Payments are handled by a hosted provider (**CloudPayments** for the Russian market; Stripe or Paddle elsewhere) behind one interface; card numbers, CVV and bank details never touch ANATOVA. Until an automated provider is live for a given market, the **Manual Subscription MVP** (below) lets users request a plan and an admin activate it by hand.

## Verification status (read this first)

| Piece | Status |
|---|---|
| Webhook signature verification (Stripe, Paddle, CloudPayments), replay/idempotency, ordering, transaction safety | **Tested** (signatures generated with each provider's documented algorithm) |
| Event ordering: subscription events and invoice/transaction events are ordered independently; every delivery order of a new subscription converges to the paid plan | **Tested** (regression tests, checked to fail against the previous logic) |
| Subscription lifecycle -> entitlements (activate, renew, fail + grace, cancel, expire, upgrade, downgrade, refund) | **Tested** |
| Checkout / portal / change-plan / cancel / resume **request construction** | **Tested against a mock transport** (exact endpoints, form/JSON fields, headers) |
| Production start-up validation of the Stripe / CloudPayments configuration (keys, webhook secret, both prices; shapes; nothing echoed) | **Tested** |
| Real Stripe test-mode API calls, hosted checkout, customer portal, real webhook deliveries | **IMPLEMENTED - NOT LIVE TESTED.** No Stripe credentials existed in development. **Stripe sandbox: READY TO TEST** once you provide the settings listed in "Stripe sandbox: what to provide". `tests/test_live_payments.py` runs against Stripe test mode automatically when they are present. |
| Paddle | **IMPLEMENTED - NOT LIVE TESTED and NOT ready for a real checkout.** Paddle's hosted checkout returns a payment-link URL that must load Paddle.js; the web app does not include it yet (and the CSP would block it). Do not select `PAYMENT_PROVIDER=paddle` until that is built. |
| CloudPayments | **IMPLEMENTED - NOT LIVE TESTED.** No CloudPayments credentials exist yet. Request construction, HMAC verification, all 7 notification types, idempotency and the documented provider-adapter differences (see "CloudPayments" below) are covered by mocked-fixture tests in `tests/test_cloudpayments.py`; no real API call has been made because no `CLOUDPAYMENTS_PUBLIC_ID`/`CLOUDPAYMENTS_API_SECRET` were provided. |
| Manual Subscription MVP (request, admin review/activate/reject, entitlement effects, security, audit trail) | **Tested** - `tests/test_manual_billing.py`. Makes no provider API call by design: there is no provider involved. |

Test counts (last run): see `docs/TESTING.md` for the whole backend suite; CloudPayments-specific cases live in `tests/test_cloudpayments.py`; manual-billing cases live in `tests/test_manual_billing.py`.

Do not announce "payments work" until you have run the sandbox checklist below with your own accounts.

## Choosing a provider

Set `PAYMENT_PROVIDER=stripe`, `paddle` or `cloudpayments`. ANATOVA does not decide for you because the right choice depends on facts about your business that the code cannot know:

| | Stripe | Paddle Billing | CloudPayments |
|---|---|---|---|
| Role | you are the seller; Stripe is the processor | **merchant of record**: Paddle is the seller, collects and remits VAT/sales tax | you are the seller; CloudPayments is the processor |
| Availability | limited to [supported business countries](https://stripe.com/global) | requires approval of your product/website; supports many more seller countries | Russian legal entities/IP (Mir, Visa, Mastercard) - the market Stripe and Paddle do not serve |
| Tax compliance | your responsibility (Stripe Tax is an add-on) | included | your responsibility |
| Test environment | test mode, test keys, Stripe CLI | separate sandbox account and API host | same PublicId/ApiSecret as live; use CloudPayments' documented test cards |

Check business eligibility with each provider before committing. **CloudPayments is ANATOVA's primary provider for the Russian production market**; Stripe remains available as an optional, non-Russian provider (e.g. for customers billed outside Russia).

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

Out-of-order deliveries are handled with **two independent ordering markers** on the subscription row: `provider_updated_at` (newest applied *subscription* event, plus a full refund that revoked access) and `payment_event_at` (newest applied invoice/transaction event). A subscription event older than the newest applied subscription event is acknowledged and ignored; an invoice event can never make an unapplied subscription event look stale (earlier versions shared one marker, which could leave a paid customer stuck on `incomplete` when `invoice.paid` arrived before an older `customer.subscription.updated`). An older payment success cannot undo a newer failure, and an older failure cannot undo a newer success. An invoice that arrives before any event has linked its subscription or customer to a user is handled by the subscription metadata our checkout writes (`invoice.parent.subscription_details.metadata.user_id`, with the older `subscription_details` and line-item locations as fallbacks): if it names an existing user the delivery is acknowledged (HTTP 200, stored as `ignored` / `awaiting_subscription`) without applying anything, because the subscription events that follow carry the authoritative state; stored customer/subscription links always take precedence over the metadata. Only an invoice with no usable metadata and no stored link is answered 500 so Stripe redelivers it. A late event about a previous subscription cannot cancel the current one. A paying customer whose price cannot be mapped to a plan makes the event **fail** (visible in Admin -> Subscriptions, retried by the provider) instead of silently leaving them on FREE.

## Webhook security

* HMAC-SHA256 signature verified in constant time over the raw body; multiple signatures accepted (secret rotation).
* Timestamp must be within `WEBHOOK_TOLERANCE_SECONDS` (default 300) in both directions - replay protection.
* Idempotency: `(provider, event_id)` is unique in `payment_events`; duplicates are acknowledged without re-applying. Concurrent duplicates are resolved by the unique constraint.
* Transaction safety: the subscription change, audit rows and the event record commit together; on any error everything rolls back, the event is marked `failed`, HTTP 500 is returned and the provider retries.
* No secret configured -> the endpoint answers 503 (an unauthenticated webhook is never accepted). Invalid signatures answer 400, are audited (`billing.webhook_rejected`) and leave no event record.
* Start-up validation (production): with `PAYMENT_PROVIDER=stripe` the application refuses to start unless `STRIPE_SECRET_KEY` (`sk_`/`rk_`), `STRIPE_WEBHOOK_SECRET` (`whsec_`), `STRIPE_PRICE_PRO` and `STRIPE_PRICE_PREMIUM` (`price_`, different from each other) are present and well-formed; a misspelled `PAYMENT_PROVIDER` also stops start-up. Messages name the variable and the expected shape, never a value. `PAYMENTS_MODE=simulated` is forced to `disabled` in production and `POST /api/subscription/change` answers 501 there. Admins see the same check (names only) in `GET /api/admin/billing/overview` -> `config_problems`.
* Payload limit 1 MB; dedicated rate-limit bucket; no authentication cookie is needed or used on this route.
* Stored events contain the provider payload (customer email, ids) but never signatures, keys or card data.

## Stripe sandbox: what to provide

Environment variables (names only; put the values in the git-ignored `.env` or your secret store, never in chat or git):
`PAYMENT_PROVIDER=stripe`, `STRIPE_SECRET_KEY` (`sk_test_...`), `STRIPE_WEBHOOK_SECRET` (`whsec_...`), `STRIPE_PRICE_PRO`, `STRIPE_PRICE_PREMIUM`, `FRONTEND_URL`, `BACKEND_URL`. Hermetic tests ignore any payment values in `.env` (`tests/conftest.py`), so filling it in cannot change their results.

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

1. `ANATOVA_LIVE=1 pytest -m live tests/test_live_payments.py` with your sandbox settings passes (customer + a hosted checkout for PRO and for PREMIUM created; the test refuses to run against a live key).
2. Upgrade FREE -> PRO with a test card; the page shows "waiting" then "active"; Admin -> Subscriptions shows a `processed` event and the plan.
3. Replay the same webhook from the dashboard: event shows as duplicate, nothing changes.
4. Cancel in the portal: the page shows "cancels on ..."; access continues; after the period (use the provider's test clock) plan returns to FREE.
5. Failed renewal (test card / Paddle sandbox): status "Payment failed", access for the grace window, then FREE.
6. Refund the payment in the dashboard: access ends.
7. Send a webhook with a wrong signature (e.g. `curl -X POST -d '{}' <URL>`): HTTP 400 and an `billing.webhook_rejected` audit row.
8. Switch to live keys/prices and repeat 2 with a small real payment; then refund it.

## CloudPayments

CloudPayments' architecture differs from Stripe/Paddle in several concrete ways. ANATOVA adapts to each one explicitly (via capability flags on `PaymentProvider`, never by special-casing `provider.name` inside the shared billing state machine) instead of pretending the providers are equivalent:

| Difference | Stripe/Paddle | CloudPayments | ANATOVA's adaptation |
|---|---|---|---|
| Checkout | server creates a Checkout Session/transaction object | **Orders API** (`POST /orders/create`, "Pay by Link") returns a CloudPayments-hosted payment page URL; `SubscriptionBehavior=CreateMonthly` makes CloudPayments create the recurring subscription itself after the first payment | `create_checkout()` calls `/orders/create`; the frontend is unchanged (it only ever redirects to `url`) |
| Customer object | Stripe/Paddle customer id, created once and reused | none - `AccountId` (= ANATOVA's `user_id`) plays that role on every request and notification | `create_customer()` makes no API call and returns `user_id` directly |
| User resolution on webhooks | requires a metadata hint fallback (see "Lifecycle rules") because Stripe does not guarantee delivery order and has no direct user id on invoices | `AccountId` **is** the user id on every notification | no hint/fallback machinery needed; `_resolve_user` finds the user directly |
| Self-service billing portal | `create_portal()` returns a real management URL | **no such API** | `supports_portal = False`; `/api/subscription` reports `manageable: false` for these users so the frontend hides the button instead of offering one that would error |
| Cancel at period end + resume | `cancel_at_period_end=true` keeps access until the period ends; `resume()` undoes it | `subscriptions/cancel` is **immediate and irreversible** - there is no scheduled cancellation and no un-cancel | `supports_scheduled_cancellation = False`, `supports_resume = False`: cancelling a CloudPayments subscription revokes access immediately (not at the end of the paid period) and `resume()` refuses with a clear `409 resume_not_supported` instead of silently doing nothing |
| Plan/amount change confirmation | a later webhook (`customer.subscription.updated` / `subscription.updated`) is the only source of truth | `subscriptions/update`'s own synchronous, authenticated HTTPS response is the only signal CloudPayments ever gives for a bare amount change - no asynchronous notification follows | `confirms_plan_change_synchronously = True`: ANATOVA applies the new plan immediately from that authenticated response (the same trust level as a signed webhook), instead of waiting forever for a notification that never arrives |
| Webhook routing | one URL; the event kind is a `type` field inside the (signed) body | **one URL per notification type**, configured in Back Office; no kind field in the body | ANATOVA exposes `/api/billing/webhook/cloudpayments/{Check,Pay,Fail,Confirm,Refund,Recurrent,Cancel}` and passes the path segment through as `notification_type` |
| Webhook signature | `Stripe-Signature`/`Paddle-Signature` header, hex HMAC-SHA256 over `"<timestamp>.<body>"` or `"<timestamp>:<body>"` | `Content-HMAC` header, **base64** HMAC-SHA256 over the raw body alone (no timestamp is signed) | `verify_webhook()` checks `Content-HMAC`; replay protection comes from `(provider, event_id)` idempotency rather than a timestamp window, since none is signed |
| Webhook body / response | JSON in, `{"received": true, ...}` out (ignored by the provider) | `application/x-www-form-urlencoded` in (JSON is also accepted if configured), and the provider **acts on** the JSON reply: `{"code": 0}` accepts, a non-zero code rejects | `PaymentProvider.webhook_ack()` lets each provider format its own reply; CloudPayments returns `{"code": 0\|10\|11\|12\|13}` per the official response-code reference |
| Refund | inbound-only notification that pairs the refunded amount with the original charge amount (Stripe) or an explicit full/partial `type` (Paddle), so ANATOVA can tell full from partial | inbound-only `Refund` notification with **only** the refunded `Amount` - no paired "original amount" or full/partial flag is documented | refunds are still only reflected, never initiated, by ANATOVA; but a CloudPayments refund is always just **recorded** (audit row), never auto-revoking access, because the notification does not give ANATOVA enough information to tell full from partial - revoke access manually via Admin if warranted |
| Pre-payment validation | none (Stripe/Paddle only tell ANATOVA about payments that already happened) | **`Check`** notification, sent *before* money moves, asking the merchant to approve or reject | new `NormalizedEvent.kind == "check"`: `apply_event()` validates `AccountId` resolves to a real user and `Amount`/`Currency` match a configured plan, and returns without writing any `Subscription`/`PaymentEvent` row - there is nothing yet to record |
| DMS-only notifications (`Confirm`, `Cancel`) | no equivalent (Stripe/Paddle are single-message only) | fire only for a **two-stage** authorization ANATOVA's own checkout never starts (it never sets `RequireConfirmation`) | handled defensively rather than ignored outright: `Confirm` (capture confirmed) is treated as a successful payment; `Cancel` (authorization voided, no money ever taken) is acknowledged with no state change, since nothing was ever granted for it |

### Setup: CloudPayments

1. Back Office -> Settings -> API: copy the **Public ID** and **API Secret**.
2. Back Office -> Site settings -> Notifications: for **each** of `Check`, `Pay`, `Fail`, `Confirm`, `Refund`, `Recurrent`, `Cancel`, set the URL to `<BACKEND_URL>/api/billing/webhook/cloudpayments/<Name>` (exact case, e.g. `.../cloudpayments/Pay`). Notification format may stay at the default (`application/x-www-form-urlencoded`).
3. Decide the recurring monthly amount for PRO and PREMIUM (CloudPayments has no price-id catalogue - the amount you configure *is* the price).
4. `.env`: `PAYMENT_PROVIDER=cloudpayments`, `CLOUDPAYMENTS_PUBLIC_ID`, `CLOUDPAYMENTS_API_SECRET`, `CLOUDPAYMENTS_PRICE_PRO`, `CLOUDPAYMENTS_PRICE_PREMIUM`, `CLOUDPAYMENTS_CURRENCY` (default `RUB`), `FRONTEND_URL`, `BACKEND_URL`.
5. Test with CloudPayments' own documented test card numbers (Back Office / developer docs); there is no separate sandbox host or test API key - the same Public ID/API Secret answer both test and live cards.
6. Before announcing "CloudPayments works", run the same kind of sandbox checklist as the Stripe one above, substituting CloudPayments' test cards and Back Office tools for Stripe's test clocks/CLI (there is no CloudPayments CLI equivalent to replay a webhook locally; use a real test payment and, for signature-rejection testing, `curl -X POST -d 'x=1' <cloudpayments Pay URL>` with no `Content-HMAC` header).

## Manual Subscription MVP

This is ANATOVA's **initial MVP payment workflow**, independent of every automated provider above (Stripe/Paddle/CloudPayments are untouched by it, and it keeps working even when `PAYMENT_PROVIDER` is empty):

```
User -> /subscription -> "Оформить подписку" (Subscribe) on PRO or PREMIUM
   -> a dialog shows the admin's configured contact channels (Telegram/WhatsApp/email) and an optional message field
   -> POST /api/billing/manual/request {plan, preferred_contact, message}   -> a ManualSubscriptionRequest row, status "pending"
   -> the user is told plainly: "Request sent. Contact us to complete payment." - NEVER that payment succeeded
   -> payment happens entirely outside ANATOVA (bank transfer, cash, whatever the admin and user agree on)
   -> the admin verifies that payment themselves, outside ANATOVA - the software makes no claim about it
   -> Admin -> Subscriptions -> Manual subscription requests -> Approve -> confirms plan/duration/expiration, optional payment reference/note
   -> POST /api/admin/billing/manual-requests/{id}/activate writes the real `subscriptions` row (plan, status=active, source="admin_manual", expires_at)
   -> the user's entitlements update immediately, exactly as an automated activation would
```

**`subscriptions` stays the only source of truth for entitlements.** Manual activation writes the same fields (`plan`, `status`, `source`, `started_at`, `expires_at`) that Stripe/Paddle/CloudPayments webhooks and the admin's own `PUT /admin/users/{uid}/subscription` grant already use, through the same code paths (`app/services/entitlements.has_access` / `user_plan`), so quota enforcement and expiration need no special-casing: an expired manually-activated subscription loses access exactly like an expired admin grant does today. `source="admin_manual"` distinguishes a manual-MVP activation from a plain admin grant (`source="admin"`) in the Admin -> Subscriptions breakdown, without adding a second entitlement mechanism.

`ManualSubscriptionRequest` (`app/db/models.py`, migration `0006`) is **only the request/review trail** around that one activation action - it never grants access by itself, and it is not consulted by any entitlement check. It deliberately stores no contact details the *user* provided (the contact channels shown are the admin's own, from `MANUAL_BILLING_*`); the optional `message` field is free text the user chose to type. Statuses: `pending -> contacted / payment_pending -> approved | rejected`, or `cancelled`. A user can have at most one active (non-terminal) request per plan at a time - filing another for the same plan while one is pending is refused (`409 request_pending`); a different plan, or the same plan again after the previous request is resolved, is allowed.

**Security:** every admin endpoint requires `require_admin`; the target user of an activation is always the request's own `user_id`, never anything client-supplied. There is deliberately **no user-facing "read/act on request by id" endpoint** - a user only ever sees their own latest active request, folded into `GET /api/subscription`'s `manual_request` field - so the IDOR surface that would come from a parameterised endpoint does not exist at all rather than needing to be defended. `admin_note`, `payment_reference` and `reviewed_by` are never returned to a normal user. Approval only ever happens through `/activate` and rejection only through `/reject`; the generic `/status` endpoint refuses to set `approved` directly. Activation is idempotent: calling it again on an already-approved request re-applies the same deterministic state (one `Subscription` row per user, enforced by its existing unique constraint) rather than creating a duplicate or drifting. No card, CVV or bank account data is ever collected or stored - payment happens entirely outside ANATOVA, and `payment_reference` is whatever free-text identifier (e.g. a bank transfer note) the admin chooses to type, not a credential.

**Every status change, activation and rejection is audited** (`AuditLog`, actions `admin.manual_billing_status` / `admin.manual_billing_activated` / `admin.manual_billing_rejected`), recording the admin, the request id, old/new status, and for activation the plan, duration and payment reference.

Environment variables (names only - set the values yourself, never in chat or git):
`MANUAL_BILLING_TELEGRAM_URL`, `MANUAL_BILLING_WHATSAPP_URL`, `MANUAL_BILLING_EMAIL` (only the channels you set are shown to users - leave the rest blank), `MANUAL_PRICE_PRO_RUB`, `MANUAL_PRICE_PREMIUM_RUB` (shown to the user for information only; they never gate or grant anything by themselves).

This MVP is expected to be **replaced or supplemented** by automated Stripe/CloudPayments checkout as those go live for each market; nothing about it needs to change for that transition, since it shares the same `subscriptions` table and entitlement logic.

## Operations

* **Admin -> Subscriptions**: provider configuration (never shows secrets), subscription counts by source/plan/status, webhook events with a status filter; failed events can be **reprocessed** after the cause is fixed (e.g. a missing price mapping).
* Set `PAYMENTS_MODE=disabled` (forced in production) so nobody can switch plans without paying. Administrators can still grant plans (source `admin`).
* Stripe/Paddle retry failed webhooks with back-off for days; answer 2xx only after the event is durably recorded (that is what the handler does).
* Data protection: payment events contain customer e-mail and provider ids. Purge old `payment_events` rows according to your retention policy; ANATOVA keeps no card data.
