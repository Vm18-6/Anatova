# Payments and subscriptions

ANATOVA sells two paid plans, **PRO** and **PREMIUM**, on top of **FREE**. Billing is **manual only**: there is no payment processor, no checkout and no webhook. A user requests a plan, pays the administrator outside ANATOVA (Telegram first, or WhatsApp/e-mail), and the administrator activates the plan for a number of days. Card numbers, CVV and bank details never touch ANATOVA.

> The Stripe, Paddle and CloudPayments integrations were removed in September 2026 (migration `0007_remove_payment_providers`). The last version that contains them is the commit "CloudPayments provider and manual subscription MVP (snapshot before payment simplification)" in git history, if they are ever needed again.

## Flow

```
User -> /subscription -> "Subscribe" on PRO or PREMIUM
   -> choose a contact channel (MANUAL_BILLING_*) and optionally enter a message
   -> POST /api/billing/manual/request {plan, preferred_contact, message}   -> ManualSubscriptionRequest, status "pending"
   -> the user is told "Request sent. Contact us to complete payment." - never that payment succeeded
   -> payment happens entirely outside ANATOVA; the admin verifies it themselves
   -> Admin -> Subscriptions -> Manual subscription requests -> Approve (plan, duration in days, optional payment reference/note)
   -> POST /api/admin/billing/manual-requests/{id}/activate writes the subscriptions row (plan, status=active, source="admin_manual", expires_at)
   -> the user's entitlements change immediately; on expires_at the plan lapses back to FREE
```

While each request is open, the user sees its plan and contact link and can withdraw that plan’s request (`POST /api/billing/manual/request/cancel?plan=PRO`, or `PREMIUM`). An active paid plan shows "Active until <date>" and a renewal button. After an approved same-plan renewal, the added days start at the existing expiry if it is still in the future. A change to a different plan starts at approval, so confirm the change with the learner first.

## Data model

* **`subscriptions` is the only source of truth for entitlements** (`app/services/entitlements.user_plan` -> `has_access`). Manual activation writes the same fields (`plan`, `status`, `source`, `started_at`, `expires_at`) as an admin grant (`PUT /api/admin/users/{uid}/subscription`, `source="admin"`), so quotas and expiry need no special-casing. `source="admin_manual"` only distinguishes the two in the Admin breakdown.
* **`ManualSubscriptionRequest`** (migration `0006`) is only the request/review trail; it never grants access and no entitlement check reads it. Statuses: `pending -> contacted / payment_pending -> approved | rejected`, or `cancelled` (by the user or the admin). A user can have at most one open request per plan (`409 request_pending`).
* It stores no contact details of the user: the channels shown are the admin's own; `message` is free text the user chose to type.

## Security

* Every admin endpoint requires `require_admin`. The target user of an activation is always the request's own `user_id`, never anything client-supplied.
* There is **no user-facing endpoint that takes a request id**: a user sees only their own open request (folded into `GET /api/subscription` -> `manual_requests`) and withdraws it by plan, never by another learner’s ID, so there is no IDOR surface.
* `admin_note`, `payment_reference` and `reviewed_by` are never returned to a normal user.
* Approval happens only through `/activate`, rejection only through `/reject`; the generic `/status` endpoint refuses `approved`. An already resolved request cannot activate again (HTTP 409); the subscription and audit event commit together.
* Every admin status change, activation and rejection is audited (`admin.manual_billing_status` / `_activated` / `_rejected`) with the admin, request, old/new status, and for activation the plan, duration and payment reference.
* `PAYMENTS_MODE=simulated` (development demos: switch plans without paying) is forced to `disabled` in production, where `POST /api/subscription/change` answers 501.

## Configuration

Names only - put the values in the git-ignored `.env` / `.env.deploy`, never in git or chat.

| Variable | Meaning |
|---|---|
| `MANUAL_BILLING_TELEGRAM_URL` | e.g. `https://t.me/Anatova_admin`. Also receives "forgot password" help unless `SUPPORT_TELEGRAM_URL` is set |
| `MANUAL_BILLING_WHATSAPP_URL`, `MANUAL_BILLING_EMAIL` | optional further channels; only the ones you set are shown |
| `MANUAL_PRICE_PRO`, `MANUAL_PRICE_PREMIUM` | display-only price for 30 days with its currency, e.g. `990 RUB` (the UI adds "/ 30 days"); blank hides the price. Plans do not renew or charge automatically. |
| `PAYMENTS_MODE` | `simulated` (development only) or `disabled` |

**Production refuses to start unless at least one `MANUAL_BILLING_*` channel is set** - otherwise nobody could subscribe.

## Operations

* **Admin -> Subscriptions** shows the configured contact channels (a red alert if none), subscription counts by source/plan/status, how many requests are waiting, and how many paid plans expire within 7 days, followed by the request list (filter by status/plan; Contacted, Payment pending, Approve, Reject).
* Check the "expire within 7 days" alert regularly and remind those users to renew.
* Administrators can also grant or extend a plan directly from Admin -> Users, without a request.

## Tests

`backend/tests/test_manual_billing.py` (requests, admin review, activation/expiry effects, security, audit trail, and a contract test that pins the JSON shape the frontend reads) and `frontend/src/test/manual-billing.test.tsx` (subscription page and admin billing tab).
