# Deploying on GitHub + Render (database on Neon)

One Render **web service** runs the Docker image from this repository. It serves the API and the built web app from the same address, so there are no cross-site cookies, no CORS setup and chat streaming works normally. The database stays on Neon (already created, seeded, direct endpoint, region us-east-1; the service is placed in Render's Virginia region next to it). Vercel is not needed: a second host for the web app would add cross-site cookies and proxy buffering of the chat stream for no benefit.

## What you do yourself (accounts and secrets)
1. A GitHub account and an empty **private** repository (e.g. `anatova`). Do not tick "add README/.gitignore".
2. A Render account (https://render.com), signed in with GitHub, allowed to read that repository.
3. Have ready: the Neon **direct** connection string, `GROQ_API_KEY`, the admin e-mail and a strong admin password, your Telegram link. You type them into Render's dashboard, never into chat or git. (Gemini is not needed at run time: see "Who sees what learners type" below.)

## Steps
| # | Step | Who |
|---|---|---|
| 1 | Create the GitHub repo and push `main` (the repository contains no secrets: `.env*` is ignored, history scanned) | assistant, after your OK |
| 2 | Render > **New > Blueprint** > pick the repo. It reads `render.yaml`, shows the service and asks for the 6 secret values | you |
| 3 | First deploy: Render builds the image (about 5-8 min). The service runs `alembic upgrade head` on Neon itself before it serves traffic (on Render this is automatic: Render sets `RENDER=true`). The admin account is created from `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Render |
| 4 | Open `https://<service>.onrender.com`, check `/api/health/ready`, log in as admin | you / assistant |
| 5 | Optional: put the Render URL into your Google OAuth client's *Authorised JavaScript origins*, set `GOOGLE_CLIENT_ID` in Render > Environment | you |

Updates: every push to `main` redeploys (`autoDeploy`). New migrations are applied at start-up on Render with no setting to remember (`AUTO_MIGRATE=true` does the same on other hosts); a failing migration stops the start so the error is visible in the log. The other env vars of `render.yaml` are only created by the Blueprint: a service created by hand needs them typed in Environment.

## Who sees what learners type
A learner's questions go to **one** AI provider. Set `AI_PROVIDER=groq` and `AI_FALLBACK_ORDER=groq` and `EMBEDDING_PROVIDER=local` (all in `render.yaml`) and remove `GEMINI_API_KEY` from Render if it is there: no other provider is then called, and the embeddings are computed inside the service. `GLOBAL_DAILY_LLM_CALLS` (default 1500 in `render.yaml`) is the most AI calls the platform makes per UTC day; set it to match your Groq limits. Past it, answers are summaries of the retrieved sources. To translate more study material with Gemini, run the pre-warm CLI on your own machine (`AI_PROVIDER=gemini python -m app.seed.translate_content ...`): that content is not learner text.

## Free plan facts
* The service **sleeps after 15 minutes** without requests; the next visitor waits about a minute while it wakes (and Neon wakes in 4-7 s). Paid "Starter" keeps it awake.
* 512 MB RAM (the app measured about 110-135 MB). 750 free instance-hours a month.
* Render may ask for a payment card when you sign up even though this service is on the free plan; it is only charged if you pick a paid plan. Neon Free needs no card.
* Uploaded files are not kept on disk (`STORE_UPLOADED_FILES=false`; text and embeddings live in the database).

## Settings worth knowing
`RENDER_EXTERNAL_URL` is provided by Render; `FRONTEND_URL`, `BACKEND_URL` and `CORS_ORIGINS` default to it, so nothing has to be typed after the service gets its address. Set them explicitly only for a custom domain. `TRUSTED_PROXY_COUNT=1` (Render's load balancer) keeps rate limits and audit IPs correct.

## Status
Live at https://anatova.onrender.com since 2026-10-03: built from the Dockerfile by Render, CI green on GitHub. Not verified: e-mail delivery through Brevo (configure, send one real sign-up mail, then set `REQUIRE_EMAIL_VERIFICATION=true`), and Groq's current free-tier limits (read them in the Groq console before choosing `GLOBAL_DAILY_LLM_CALLS`).

## Restoring versus bootstrapping a database

Use a verified backup when recovering an existing deployment. A fresh schema plus the repository's seed content does **not** restore accounts, attempts, subscriptions, admin edits, or the exact production question-to-exam assignments. Do not test a blank rebuild by replacing the live database.

Migration-only startup on a blank database can finish while omitting both USMLE exams and part of the older content. Some historical content migrations need the curriculum subjects and exam codes before they run. To rehearse a clean seed rebuild in **an isolated, empty SQLite database** from `backend/`, do the following in order:

1. Point `DATABASE_URL` at a new local SQLite file and run `python -m alembic upgrade 0016`.
2. In that same environment call `app.seed.run.seed_curriculum(db)` using `app.db.session.SessionLocal()`.
3. Run `python -m alembic upgrade head`; check the Alembic head and inspect the actual catalogue and links, not just the exit code.
4. Seed the base question, case and OSCE records using `app.seed.run.seed_questions(db, subjects)`, `seed_cases(db, subjects)` and `seed_osce(db)` in the same isolated environment. `subjects` is the dictionary returned by `seed_curriculum(db)`. This is a study-content rehearsal, not a substitute for inspecting production, provisioning an operator account, or validating every subsystem.

At revision 0171 this rehearsal produced 1,496 question rows, 47 clinical cases, 50 OSCE stations and 70 Step 1 / 436 Step 2 CK links. Those are local, raw row counts. Display totals can differ by locale, status or account access, and other exam links need not match an older production database. A fresh PostgreSQL rehearsal and a tested backup restore remain separate checks before any production database move.
