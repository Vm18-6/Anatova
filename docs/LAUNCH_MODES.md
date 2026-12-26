# Launch mode switch

Do not change production mode until the operator approves the reviewed launch path.

- **Public preview:** Set server environment `PUBLIC_PREVIEW_ONLY=true`. The public page and sample remain available without an account; the sample answer is graded in the browser. New password and Google registrations are blocked on the server, and new manual subscription requests or demo plan changes are blocked. Sign-in and administration for existing accounts are unchanged. Existing requests may be withdrawn; prior payments and entitlements are not edited. Keep `VITE_LEGAL_PUBLIC=false` while any legal text is a draft. Ordinary hosting traffic and logs still exist; this is not a statement that no data is processed.
- **Full account launch:** `PUBLIC_PREVIEW_ONLY=false` and `ALLOW_REGISTRATION=true` allow signup if the remaining launch gates are satisfied. Set `VITE_LEGAL_PUBLIC=true` at build only after reviewing the actual privacy and terms copy. Confirm real inbox and reset delivery, business-only payment contact and refund handling, approved pricing, and counsel's advice before inviting new customers or taking money.

After switching mode, test the homepage, direct `/register` and `/preview` navigation while signed out. In preview mode, verify that new registration and new paid requests are turned down by the server on a disposable deployment. Do not use production users to test charges. Preserve a rollback revision and do not migrate production data as part of switching modes.
