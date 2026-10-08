# Open beta, feedback box and roadmap

## Open beta: everything available to every new account
`NEW_USER_TRIAL_PLAN` (default `PREMIUM`) and `NEW_USER_TRIAL_DAYS` (default `30`): every new account, whether it signs up with a password or with Google, starts with a time-limited subscription (`source = "trial"`). All features are unlocked; after the last day the account returns to FREE unless an administrator activates a plan. Set `NEW_USER_TRIAL_DAYS=0` to stop granting it.

What it does **not** remove, on purpose: the daily quotas of the plan (`services/entitlements.QUOTAS`: PREMIUM = 150 chat, 30 research, 20 AI generations a day) and the platform-wide budget `GLOBAL_DAILY_LLM_CALLS`. They are what keep a free AI key from being burnt by a burst of visitors. Existing accounts are not changed: grant them a plan in Admin > Users.

The sign-up page and the landing page show "Open beta: every new account gets all features free for N days" (`GET /api/auth/config` -> `trial_days`); the Subscription page explains the trial. Nothing is shown while the trial is off.

## Feedback box (learners)
Sidebar > Feedback & roadmap. A learner chooses the type (suggestion, complaint, something is broken, praise, other), writes up to 2000 characters, and the screen they came from is attached. They see their own messages with the status (new, in progress, fixed, not planned) and the administrator's answer. Limit: 10 messages a day per learner. The text is **never machine-translated**.

* `POST /api/feedback`, `GET /api/feedback/mine`.
* If `SUPPORT_EMAIL` is set and e-mail works, each new message is e-mailed to that address (the learner's text is HTML-escaped in the mail).
* Messages are stored with the account and removed when it is deleted (`user_feedback`, `ON DELETE CASCADE`); the privacy policy says so.

## Roadmap (everyone signed in)
The second tab lists what is being worked on, planned and done. It starts with a default list (`services/roadmap.py`, inserted once when the table is empty) and is then owned by the administrators. It is translated like other study content (cached in the database).

## Admin: Feedback tab
* **Messages:** filter by status, read, set the status, write a reply (saved together, visible to the learner), delete.
* **Roadmap:** add, edit (title, description, status, type) and delete items. Moving an item to "done" stamps the date.
* API: `GET/PATCH/DELETE /api/admin/feedback...`, `GET/POST/PATCH/DELETE /api/admin/roadmap...`; actions are written to the audit log.

## Render
Migration `0011` (tables `user_feedback`, `roadmap_items`) runs automatically at start-up on Render. Add `SUPPORT_EMAIL` in Render > Environment to receive the notifications.
