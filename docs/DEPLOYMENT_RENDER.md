# Deploying on GitHub + Render (database on Neon)

One Render **web service** runs the Docker image from this repository. It serves the API and the built web app from the same address, so there are no cross-site cookies, no CORS setup and chat streaming works normally. The database stays on Neon (already created, seeded, direct endpoint, region us-east-1; the service is placed in Render's Virginia region next to it). Vercel is not needed: a second host for the web app would add cross-site cookies and proxy buffering of the chat stream for no benefit.

## What you do yourself (accounts and secrets)
1. A GitHub account and an empty **private** repository (e.g. `anatova`). Do not tick "add README/.gitignore".
2. A Render account (https://render.com), signed in with GitHub, allowed to read that repository.
3. Have ready: the Neon **direct** connection string, `GROQ_API_KEY`, `GEMINI_API_KEY`, the admin e-mail and a strong admin password, your Telegram link. You type them into Render's dashboard, never into chat or git.

## Steps
| # | Step | Who |
|---|---|---|
| 1 | Create the GitHub repo and push `main` (the repository contains no secrets: `.env*` is ignored, history scanned) | assistant, after your OK |
| 2 | Render > **New > Blueprint** > pick the repo. It reads `render.yaml`, shows the service and asks for the 6 secret values | you |
| 3 | First deploy: Render builds the image (about 5-8 min). With `AUTO_MIGRATE=true` the service runs `alembic upgrade head` on Neon itself before it serves traffic. The admin account is created from `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Render |
| 4 | Open `https://<service>.onrender.com`, check `/api/health/ready`, log in as admin | you / assistant |
| 5 | Optional: put the Render URL into your Google OAuth client's *Authorised JavaScript origins*, set `GOOGLE_CLIENT_ID` in Render > Environment | you |

Updates: every push to `main` redeploys (`autoDeploy`). `AUTO_MIGRATE=true` (add it in Environment if the service was not created from the Blueprint) applies new migrations at start-up; a failing migration stops the start so the error is visible in the log. Without it, run `bash deploy/gcp.sh migrate` from your machine before deploying a release that adds a migration.

## Free plan facts
* The service **sleeps after 15 minutes** without requests; the next visitor waits about a minute while it wakes (and Neon wakes in 4-7 s). Paid "Starter" keeps it awake.
* 512 MB RAM (the app measured about 110-135 MB). 750 free instance-hours a month.
* Render may ask for a payment card when you sign up even though this service is on the free plan; it is only charged if you pick a paid plan. Neon Free needs no card.
* Uploaded files are not kept on disk (`STORE_UPLOADED_FILES=false`; text and embeddings live in the database).

## Settings worth knowing
`RENDER_EXTERNAL_URL` is provided by Render; `FRONTEND_URL`, `BACKEND_URL` and `CORS_ORIGINS` default to it, so nothing has to be typed after the service gets its address. Set them explicitly only for a custom domain. `TRUSTED_PROXY_COUNT=1` (Render's load balancer) keeps rate limits and audit IPs correct.

## Not verified yet
The Docker image was not built here (no Docker on this machine); the same Dockerfile and start command are what Render will run. The first Render build is the real test. If it fails the log shows why; nothing in Neon changes before the container starts.
