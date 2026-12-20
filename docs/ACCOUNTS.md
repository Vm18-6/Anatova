# Accounts, Google sign-in, profile and explanation preferences

## Sign-in methods

| Method | How |
|---|---|
| Email + password | `POST /api/auth/register`, `/login` (unchanged) |
| Continue with Google | `POST /api/auth/google {credential}`; the button is Google's own (Google Identity Services) |

Both end in the same ANATOVA session: a short-lived access token plus the rotating httpOnly refresh cookie. Google is only used to prove who the person is.

### Enabling Google sign-in (one-time, done by you)

1. Google Cloud Console > **APIs & Services > OAuth consent screen**: create it (External), app name ANATOVA, your support email. While it is in *Testing* only the test users you list can sign in; publish it for everyone.
2. **Credentials > Create credentials > OAuth client ID > Web application**.
   * *Authorised JavaScript origins*: `http://localhost:5174`, `http://127.0.0.1:5174` for local work, plus your public `https://...` URL once deployed. No redirect URI is needed.
3. Put the client ID in `.env`: `GOOGLE_CLIENT_ID=1234-abc.apps.googleusercontent.com`. There is **no client secret** in this flow.
4. Restart the backend. `GET /api/auth/config` now returns the id and the login/register pages show the button. With the variable empty nothing about Google appears and no Google script is loaded.

### What the server checks (`app/core/google.py`)

RS256 signature against Google's published keys (cached 1 h, refetched at most every 10 s), `aud` equals your client ID, issuer is Google, not expired, `email_verified` is true. Only the claims of a verified token are used. The picture is kept only if it is served from `*.googleusercontent.com`; nobody can set an avatar URL through the profile API. HS256/`none` tokens and tokens signed by another key are rejected (tested).

### Account rules

* **First Google sign-in creates the account** (FREE plan, email marked verified, no password, `preferences.onboarded = false` so the UI shows the 2-step welcome screen). Respects `ALLOW_REGISTRATION`.
* **An existing email/password account is never taken over.** If the Google email already exists without a Google link the answer is `409` asking the person to sign in with their password and connect Google in Settings. (Otherwise anyone could pre-register someone else's address with a password they know.)
* **Connect / disconnect** in Settings: `POST /api/auth/google/link`, `DELETE /api/auth/google`. Disconnecting is refused while Google is the only way in.
* **Google-only accounts can add a password** in Settings (no current password asked); until then the password login simply cannot succeed.
* **Sign out on all devices**: `POST /api/auth/logout-all` revokes every refresh token and every access token issued so far.
* Rate limits for the Google endpoints are the same as for login.
* `GET /api/auth/me` now also returns `auth: {has_password, google_linked, email_verified}`; the profile has `university` and `avatar_url`.

Security headers: while `GOOGLE_CLIENT_ID` is set the page CSP additionally allows `https://accounts.google.com/gsi/` (script, frame, style, connect) and images from `*.googleusercontent.com`; the opener policy for app pages is relaxed to `same-origin-allow-popups` (Google's popup needs it). API responses keep `same-origin`.

## E-mail confirmation

A password sign-up gets an e-mail with a link (`/verify-email#token=...`) in the account's language (en/ar/ru/de). New confirmation and reset links keep tokens in the URL fragment so the browser sends them only in the intended POST body. Older links still work until expiry. The token is signed with `SECRET_KEY`, expires after `EMAIL_VERIFY_HOURS` (48), is bound to the user **and** the address, and cannot be used as an access token. Google sign-ups are verified by Google and never get a mail. Sending happens after the response, so a slow or failing provider never breaks registration.

* `POST /api/auth/verify-email {token}` (public), `POST /api/auth/resend-verification` (signed in; one per minute, five per hour).
* The web app shows a reminder banner while the address is unconfirmed (when e-mail works) and a "check your inbox" screen when confirmation is **required**.
* `REQUIRE_EMAIL_VERIFICATION=true` makes the server refuse everything except `/api/auth/*` with `403 email_not_verified` until confirmed. Administrators are exempt. Startup refuses this setting without working e-mail. It is `false` by default.

### Providers
Render's free plan **blocks outbound SMTP**, so use an HTTPS provider:

| `EMAIL_PROVIDER` | Needs | Notes |
|---|---|---|
| `brevo` | `EMAIL_API_KEY`, `EMAIL_FROM` | free 300 mails/day; `EMAIL_FROM` must be a verified *sender* in Brevo (a single address is enough, no domain needed). Mail from a free address such as gmail.com may land in spam; a domain you own with SPF/DKIM is better |
| `resend` | `EMAIL_API_KEY`, `EMAIL_FROM` | free tier; sending to arbitrary users needs a verified domain |
| `smtp` | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` | only where outbound SMTP is allowed |

Roll-out: set the provider variables, register a real test account, check the mail arrives (and the spam folder), then set `REQUIRE_EMAIL_VERIFICATION=true`.

## Profile page

Header (photo or initials, name, email, plan, level, verified / Google badges, completeness meter) and three tabs: **Personal** (name, level, university, specialty, country), **How I learn** (explanation preferences, below), **Goals** (exam, exam date, daily minutes). Settings holds language/theme/voice, connected accounts, password and sessions.

## Explanation preferences ("how ANATOVA explains to me")

Stored in `Profile.preferences` (JSON) and `Profile.learning_style`; validated by `app/services/learner_prefs.py` (unknown keys and values are rejected with 422, `null` clears one).

| Preference | Values | Effect on every answer |
|---|---|---|
| `answer_depth` | `quick` / `exam` / `deep` | depth instruction of the answer engine (Quick Review, Exam Ready, Deep Academic) |
| `learning_style` | balanced, visual, concise, detailed, clinical | existing style guidance |
| `tone` | friendly, professional, socratic | fixed tone sentence |
| `analogies`, `mnemonics`, `clinical_examples`, `check_understanding` | true/false | one fixed sentence each |

They are turned into text only through the fixed sentences in `app/ai/prompts.py` (`TEACHING_GUIDANCE`), never by inserting user text, and they apply on every plan. A setting chosen in the chat bar for a single question beats the saved one; the prompt tells the model that the answer mode's own rules win over the preferences (e.g. OSCE still withholds the model answer); that is an instruction, not a guarantee.

## Database

Migration `0008`: `users.google_sub` (unique), `users.password_set`, `users.email_verified`, `profiles.university`, `profiles.avatar_url`. Existing users keep `password_set = true`, `email_verified = false`. Verified on PostgreSQL (upgrade, downgrade, upgrade).

## Not included (on purpose, listed honestly)

* Changing the e-mail address of an account is not possible yet, so there is no re-confirmation flow; no two-factor sign-in either.
* No Apple/Microsoft sign-in, no 2-factor authentication, no list of individual sessions, no account deletion/export screen. Each is a separate piece of work.
* Google sign-in could not be exercised against Google itself without your client ID: the server side is tested with locally signed tokens and the browser side with a stand-in for Google's script. The first real sign-in is the final check.

## Deleting an account

Settings > "Delete my account" (or `POST /api/auth/delete-account {email, password}`). The person must type their e-mail address and, when the account has a password, the password; a Google-only account confirms with the address alone. Administrator accounts cannot be deleted through the API (another administrator removes them).

What is removed (`app/services/account.py`): the profile, subscription and plan requests, conversations and messages, bookmarks, question/exam/case/OSCE attempts, flashcards, study plans, progress, usage counters and sessions (database `ON DELETE CASCADE` from `users.id`), plus what does not cascade: private documents the person uploaded (with their chunks and vectors) and questions the person generated. The audit trail is kept as a security record but stripped: `user_id`, IP, browser and any `entity_id` pointing at the person are cleared, and the deletion itself is logged with no identity. A test (`tests/test_account_and_budget.py`) scans every text column of every table for the id and e-mail of a deleted account.

## Forgotten password and your data

* **Forgotten password** (`/forgot-password`, `POST /api/auth/password-reset/request` and `/confirm`). The request always answers the same thing, whether or not an address has an account (nobody can find out who is registered), and sends one message a minute per address at most. The link in the message carries a signed token (purpose `reset_password`, one hour) bound to the password hash at that moment, so it works **once**, and also stops working if the password changes in any other way. Confirming sets the new password, marks the address as confirmed (the link reached that mailbox), revokes every refresh token and invalidates every access token. It needs mail to work (`EMAIL_*`); without it the request answers 503 and the page says so.
* **Download my data** (Settings, `GET /api/auth/export-data`): one JSON file with the account, the profile and every table that holds rows of the learner (conversations, attempts, flashcards, plans, progress, feedback, document metadata...). Password hash, session tokens and vectors are never in it. Five downloads an hour.
* **Search engines and shares**: `/robots.txt`, `/sitemap.xml` (public pages only) and a real 404 status for pages the app does not have are served by the backend; `index.html` carries the canonical address and Open Graph tags (`frontend/public/og.png`, `manifest.webmanifest`). The list of pages in `backend/app/main.py` (`SPA_ROOTS`) is checked against `frontend/src/App.tsx` by a test.
