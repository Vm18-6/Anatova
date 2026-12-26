# Privacy policy, terms of use and what they rest on

The texts are in `frontend/src/i18n/legal.ts` (English, Arabic, Russian, German), The legal routes and links are excluded from the ordinary production bundle. To publish the owner-approved copies, build and redeploy with `VITE_LEGAL_PUBLIC=true` (Docker build argument or Render build environment), then verify both pages and the links from a signed-out session. Do not set the flag while the text is a template. This does not remove copies already distributed or stored in repository history. They are a **general template for an educational service: have a lawyer review them for the country you operate from** (and the countries your learners live in) before relying on them. Change `LEGAL_UPDATED` whenever the text changes in a way that matters.

## Facts the texts must keep true

| Statement | Where it is true in the code |
|---|---|
| Passwords are stored as one-way hashes | `core/security.py` (`hash_password`) |
| Learners' questions are sent to the AI provider (and search terms to PubMed / Europe PMC) | `ai/router.py`, `research/` |
| Only one provider sees the text | production setting `AI_PROVIDER=groq`, `AI_FALLBACK_ORDER=groq`, `EMBEDDING_PROVIDER=local` (`render.yaml`); remove `GEMINI_API_KEY` from Render |
| Hosting Render (US), database Neon (US) | `render.yaml`, Neon project in us-east-1 |
| One sign-in cookie, no advertising or tracking | `api/auth.py` (`anatova_rt`, httpOnly); no analytics script in `frontend/index.html` |
| Language, theme and answer style stay in the browser | `localStorage`: `anatova-lang`, `anatova-theme`, answer prefs |
| Account deletion removes everything; the audit log is anonymised | `services/account.py`, `docs/ACCOUNTS.md` |
| The security log keeps IP and browser for sign-in and account events | `core/deps.audit`, `AuditLog` |
| Lesson illustrations load from Wikimedia Commons (their servers see the IP) | `Lessons.tsx` figures, `build_csp` img-src, privacy text section 4 |
| Feedback messages are stored with the account, read by the administrator (and e-mailed to SUPPORT_EMAIL when set) and deleted with the account | `api/feedback.py`, `user_feedback` (ON DELETE CASCADE), privacy text section 2 |
| Not for children under 16, educational use only, no patient data | terms 1-2, `PatientDataNotice` in the tutor, cases and OSCE |

If you add an analytics tool, a new AI or mail provider, file storage or advertising, update the texts first.

## Settings
* `SUPPORT_EMAIL` - the contact shown at the bottom of both pages (data requests). Without it the pages tell people to use the account settings or contact the operator.
* `GLOBAL_DAILY_LLM_CALLS` - see `docs/DEPLOYMENT_RENDER.md`.

## Not done (needs the owner or a lawyer)
* Legal review of the texts and of the governing law clause (terms, section 9).
* A data-processing agreement with each provider if the learners are in the EU/UK and the operator is subject to GDPR.
* Recording consent at sign-up (today: a notice with links under the forms, no checkbox).
* A retention policy for the security log (kept until the account is deleted, then anonymised, never purged).
