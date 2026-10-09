# Release checklist

Nothing is pushed to `main` (which deploys by itself) until every line below is true. `scripts/release_check.ps1` runs the automatic part.

## 1. Automatic gate (any failure blocks the release)

```powershell
.\scripts\dev.ps1                      # the stack for the browser tests (separate window)
.\scripts\release_check.ps1            # pytest, ruff, bandit, vitest, build, Playwright, golden safety set
```

* **Golden safety set** (`backend/eval/dataset.json`, ids `golden-*`): the fake-drug refusal, the emergency doses, the chest-pain card, the complete DKA answer and a prompt-injection attempt, in the languages that matter. It runs against the real model, so it needs `GROQ_API_KEY` in `backend/.env` and a quiet minute of quota. It must pass 100 %: a changed prompt or model that breaks one fact is caught here, not by a learner.
* A skipped step is printed as `SKIPPED`; a release with a skipped step is only partly checked and should say so in its commit message.

## 2. Content (a person, not a script)

- [ ] Every row of `backend/app/ai/reference.py` `DOSES` has been checked by a physician against the current local guideline (the answers say "not yet reviewed" until `NOT_REVIEWED` is cleared). See `docs/REVIEW.md`.
- [ ] New or changed questions and cases reached `approved` only through **Admin > Content review**; `python -m app.seed.review_pack` lists what is waiting.
- [ ] Drafts from `python -m app.seed.generate_drafts` are `pending_review`: none was approved without being read.

## 3. Owner-side settings on Render (once, then when they change)

- [ ] `TURNSTILE_SECRET_KEY` / `TURNSTILE_SITE_KEY` (CAPTCHA on register and login).
- [ ] `MANUAL_PRICE_PRO` / `MANUAL_PRICE_PREMIUM` (prices shown in Subscription).
- [ ] A dedicated `SUPPORT_EMAIL`.
- [ ] The placeholder administrator (`admin@anatova.local`) is disabled or has a strong, unique password (the log warns about it on every production start).
- [ ] No `GEMINI_API_KEY` and no leaked OAuth secret on the service.

## 4. After the push

- [ ] CI on GitHub is green.
- [ ] `bash deploy/gcp.sh migrate` was run, so seed corrections reach the Neon database.
- [ ] `/api/health` answers; one chat question, one login, one OSCE station were tried on https://anatova.onrender.com (the free instance may need a minute to wake).
