#!/usr/bin/env python3
"""Create the Stripe TEST-mode webhook endpoint for a deployed ANATOVA and print ONLY its signing secret on stdout.

    STRIPE_SECRET_KEY=sk_test_... python deploy/stripe_webhook.py create --url https://<service>.run.app/api/billing/webhook/stripe
    ... --dry-run     shows what would be sent, without contacting Stripe
    ... --replace     deletes an existing endpoint with the same URL first (Stripe shows a signing secret only when the endpoint is created)

The key is read from the environment, is never printed, and live keys (sk_live_/rk_live_) are refused. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.stripe.com/v1"
EVENTS = [
    "checkout.session.completed", "customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted",
    "customer.subscription.paused", "customer.subscription.resumed", "invoice.paid", "invoice.payment_succeeded", "invoice.payment_failed", "charge.refunded",
]


class StripeError(RuntimeError):
    pass


def request(key: str, method: str, path: str, data: list[tuple[str, str]] | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(f"{API}{path}", data=body, method=method, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - fixed https URL
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", {}).get("message", "")
        except ValueError:
            msg = ""
        raise StripeError(f"Stripe answered HTTP {e.code}: {msg}".replace(key, "***")) from None
    except urllib.error.URLError as e:
        raise StripeError(f"could not reach Stripe ({type(e.reason).__name__})") from None


def form(url: str) -> list[tuple[str, str]]:
    return [("url", url), ("description", "ANATOVA (test mode)")] + [("enabled_events[]", e) for e in EVENTS]


def create(url: str, key: str, *, replace: bool = False, dry_run: bool = False, call=request) -> str:
    if not key.startswith(("sk_test_", "rk_test_")):
        raise StripeError("refusing: STRIPE_SECRET_KEY must be a TEST-mode key (sk_test_... or rk_test_...)")
    if not url.startswith("https://") or "localhost" in url or "127.0.0.1" in url:
        raise StripeError("the webhook URL must be a public https URL")
    if dry_run:
        print(f"[dry run] would create a webhook endpoint for {url} listening to {len(EVENTS)} events; nothing was sent", file=sys.stderr)
        return ""
    existing = [e for e in call(key, "GET", "/webhook_endpoints?limit=100").get("data", []) if e.get("url") == url]
    if existing and not replace:
        raise StripeError(f"an endpoint for this URL already exists ({existing[0]['id']}); its signing secret cannot be read again. Use --replace to recreate it.")
    for e in existing:
        call(key, "DELETE", f"/webhook_endpoints/{e['id']}")
        print(f"deleted old endpoint {e['id']}", file=sys.stderr)
    created = call(key, "POST", "/webhook_endpoints", form(url))
    secret = created.get("secret", "")
    if not secret.startswith("whsec_"):
        raise StripeError("Stripe did not return a signing secret")
    print(f"created endpoint {created.get('id')} (test mode) for {url}", file=sys.stderr)
    return secret


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("--url", required=True)
    c.add_argument("--replace", action="store_true")
    c.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    key = os.environ.get("STRIPE_SECRET_KEY", "")
    try:
        secret = create(args.url, key, replace=args.replace, dry_run=args.dry_run)
    except StripeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    if secret:
        print(secret)  # stdout only: meant to be piped into Secret Manager, never shown
    return 0


if __name__ == "__main__":
    sys.exit(main())
