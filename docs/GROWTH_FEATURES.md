# Three features that set ANATOVA apart (2026-10-16)

| Feature | Who | Plan | Where |
|---|---|---|---|
| **German for doctors**: practise the conversations of the German medical language examination by choosing the best German sentence, with English/Arabic glosses and a reason for every choice | doctors and students aiming at Germany | first station free for everyone, all stations **PREMIUM** (`fsp`) | `/fsp`, `app/seed/fsp.py`, `app/services/fsp.py`, `app/api/fsp.py` |
| **Mistake notebook**: the questions you got wrong until you answer them right twice in a row, the topics where you lose points, a practice session made of them (topped up from the same topics) | every student | **PRO** (`notebook`) | `/notebook`, `app/api/notebook.py` |
| **Weekly challenge**: ten questions, the same for everyone, one attempt, ranked by score then time, a nickname on the board | every student (acquisition) | **FREE** (`challenge`) | `/challenge`, `app/api/challenge.py` |

## German for doctors: what it is and what it is not
* Three stations (9, 9 and 7 steps): history taking for chest pain (the free preview), history taking for abdominal pain, and a doctor-to-doctor handover for pneumonia. Each is a script: the patient or colleague speaks, the learner chooses among three or four German sentences (one best, others acceptable or poor), the other person's next line follows the model conversation. Score = share of best sentences.
* Practice mode (on by default) explains each choice at once; off, the reasons appear only in the step-by-step review. The learner can hide the translation.
* **The German is a draft.** It was written for practice, not by a native-speaking physician: the page says so, and `app/seed/fsp.py` marks `REVIEW = language_review_required`. Before the stations are sold, a German-speaking physician or teacher must read `docs/review_packets/FSP_german_review.md` (every sentence numbered; regenerate with `python -m app.seed.fsp_review_pack`). It is practice in the style of the examination, not the examination's own content, and the page does not say otherwise.
* Not built yet: writing the doctor's letter (Arztbrief), more stations, free-text answers.
* The route is a plain one (no content translation): German must never be machine-translated into another language. Glosses are authored in English and Arabic; Russian and German interfaces show the English gloss.

## Mistake notebook
A question is **open** when it was answered wrong at least once and the last two answers are not both right. Answers of a timed/exam block that is still running are not shown (they would reveal the answers). `POST /api/notebook/practice` starts a normal review session (`/mcq/session/{id}`), filled with the open mistakes (optionally of one subject or topic) and, when there are fewer than asked, unseen approved questions of the same topics.

## Weekly challenge
The ten questions of an ISO week are fixed when the first learner of the week opens it (`challenge_weeks`), so everyone answers the same; correct answers are sent only after the attempt is submitted; the server measures the time (start to submit, capped at 30 minutes); one attempt per learner per week; the leaderboard shows only the nickname the learner chose (2-24 characters, no addresses or links) and never the name or the e-mail address. Answers also feed the progress and the notebook. It needs at least five approved English questions.

## Release notes
* New tables (migration `0012`: `fsp_attempts`, `challenge_weeks`, `challenge_entries`). On Render the migration runs at start-up; no seed step is needed (the stations are static).
* New features in the plans: `challenge` (FREE), `notebook` (PRO), `fsp` (PREMIUM, first station free). Prices stay manual.
* Tests: `tests/test_fsp.py`, `tests/test_challenge_and_notebook.py`, `frontend/e2e/growth-features.spec.ts`.
* Cost: none of the three calls a model, so none uses the Groq budget.

## Administrator: add or edit the German stations
Admin console > **German stations** (`/admin`, tab "German stations"; API `/api/admin/fsp/...`):
* **Edit** a script (JSON editor with a *Check* button that lists every problem: exactly one best sentence per step, 3-4 options, a reason and a gloss in English and Arabic for each weaker sentence, a glossary). **Hide / Publish** a station. **Copy** a station to start a new one (the id must be lower-case letters, digits and dashes). There is no delete: a hidden station is simply not shown, and attempts keep their station.
* The three shipped stations are copied into the table `fsp_stations` the first time they are needed (no seed step); a change by an administrator is never overwritten by the shipped text.
* **Review:** a station is a *draft* until an administrator saves it with "Save and mark as reviewed" and the name of the German-speaking reviewer; learners then see "Reviewed by a physician" on that station, and the draft notice disappears when every station is reviewed. **Any edit makes the station a draft again.**
* Every save is written to the audit log (`admin.fsp_station_saved` / `admin.fsp_station_created`).
* New table (migration `0013`, `fsp_stations`); on Render it runs at start-up. Tests: `tests/test_fsp_admin.py`.

## Round two (2026-10-16)

* **Plans re-cut** ("Start / Study / Clinical", see README): `mcq`, `flashcards`, `study_plan` and `progress` moved from PREMIUM to PRO, so PRO is a complete written-exam package; new FREE features `groups` and `daily`. PREMIUM keeps cases, OSCE, `fsp`, AI-generated questions, advanced AI, voice, personalization. Existing PREMIUM and PRO subscribers lose nothing; a PRO subscriber gains four features. Prices stay manual (`MANUAL_PRICE_*`): the owner decides whether PRO should now cost more.
* **Study groups** (`/groups`, FREE): create a group (a code of 6 characters, at most 3 owned, 10 joined, 200 members), share it on WhatsApp/Telegram or by link (`/groups?join=CODE`), and see the weekly ranking of the members under their nicknames. A stranger gets 404; leaving is always possible; the oldest member takes over an abandoned group. The challenge result has "Share my result" buttons.
* **Case of the day** (`/daily`, FREE): one approved clinical question per UTC day, the same for everyone, no model, no quota; one answer a day; the streak counts consecutive days (it survives until the end of the next day); a wrong answer goes to the mistake notebook.
* **Mistake notebook to flashcards** (`POST /api/notebook/cards`, PRO): one card per open mistake (question and options on the front, the right answer and the explanation on the back), made once.
* **Physician editors**: a user with role `editor` (set in Admin > Users) can open **Editor tools** (`/editor`): write, correct and review the doctor-language conversations, and nothing else of the console. A station they mark as reviewed shows their typed name (and the audit log records the account); any later edit makes it a draft again. This is the way to get the German and Russian texts reviewed and to grow the content with outside physicians.
* **Russian**: a station can teach `ru` as well as `de` (field `lang`; its texts are stored under the key `ru`, the web app receives them under `de`). One free Russian station (history of a headache, with the red flags of meningitis) is shipped as a draft; `python -m app.seed.fsp_review_pack` writes the German and the Russian review copies.
* New tables (migration `0014`: `daily_answers`, `study_groups`, `group_members`). Tests: `tests/test_daily_and_groups.py`, additions in `tests/test_fsp*.py`, `tests/test_challenge_and_notebook.py`, `frontend/e2e/growth-features.spec.ts`.


## Round three (2026-10-17)
* **Growth dashboard** (Admin > Growth, `GET /api/admin/growth?days=`): active users today / 7 / 30 days, a funnel for the sign-ups of the period (confirmed the e-mail, did something, came back on another day, active in days 7-14, asked for a paid plan, has a paid plan; a trial or a referral is not "paid"), which features are used and by how many accounts, sign-ups per day, plans now. Counts of accounts only, computed from existing tables; nothing identifies a person.
* **Case of the day on Telegram**: see `docs/OPERATIONS.md`. The web answer and the button answer use the same function (`api/daily.record`), so a learner cannot answer twice.
* **Invite a friend** (`/invite`, FREE): a code and a link (`/register?ref=CODE`; the web app keeps the code and claims it after the first sign-in, so Google sign-ups count too). When the friend has confirmed the e-mail address (if the platform asks for it) and answered 10 questions, both get 7 days of PRO (more days for someone who already has access, never a downgrade). An inviter is rewarded for at most 10 friends; a code can be claimed only by an account at most 3 days old and never by its owner.
* **Report a problem with a question**: a button under every answered question (practice, case of the day, challenge review, notebook). Editors and administrators work through the queue in Editor tools > Question reports (accept, reject, mark fixed, with a note); an administrator corrects the question in the content console. One open report per learner per question, 20 a day.
* **Export the mistake notebook**: Anki (tab-separated text with HTML line breaks and the topic as a tag), CSV (opens in a spreadsheet, Arabic included) and Print / PDF (the browser's print dialog, menus hidden).
* **Public glossary** (`/glossary`, `/glossary/<term>`): 45 medical terms in English, Arabic, German and Russian with a short definition, server-rendered for search engines, in the sitemap, linked from the landing page. A **draft**: the pages say it has not been checked by a physician. Add a term in `app/seed/terms.py`.
* New tables (migration `0015`): `question_reports`, `referral_codes`, `referrals`, `telegram_links`, `telegram_link_codes`. Tests: `test_growth.py`, `test_reports.py`, `test_referrals.py`, `test_telegram.py`, `test_public_glossary.py`, additions in `test_challenge_and_notebook.py`.
