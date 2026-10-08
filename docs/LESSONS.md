# Interactive lessons

Short lessons (Learn > Lessons) in which **every statement can be traced to a sentence of an official source**, with decision-path explorers, checkpoint questions with immediate feedback, and illustrations that always carry their author and licence. The first lesson is *Acute coronary syndrome without ST elevation* (cardiology), built from the Russian Ministry of Health clinical recommendation (2024, rubricator ID 154, revision due 2026).

> **Status (2026-10-08): the first lesson is unpublished** (`"published": false` in `app/seed/lessons/nste_acs.json`): it is not listed or served, the Lessons page is empty, and the lesson stays in the repository and in the test suite. Delete the flag (and the test `test_an_unpublished_lesson_is_neither_listed_nor_served`) to publish it again; a lesson without the flag is published.

## Why this design
A medical learning product is only as good as its facts. Instead of asking people to trust the author, each statement is stored next to **the exact words it rests on**, and a program checks that the words are really in the published document.

| Layer | What it proves | Where |
|---|---|---|
| `claims` in `app/seed/lessons/<slug>.json` | each statement = our English text + verbatim `quote` in the source's language + the recommendation `class` (e.g. `ЕОК IIaA`) | the lesson file |
| `check_offline` | structure is sound; **every number in a statement also occurs in its quote**; every checkpoint cites a claim; every figure has author, licence and page; images only from `upload.wikimedia.org` | `services/lessons.py`, run by the test suite |
| `python -m app.seed.verify_lessons` | **every quote occurs in the published document** (downloaded live) and its class label stands beside it | run before shipping a lesson and when the source is revised |
| Learner view | the answers of the checkpoints stay on the server until the learner answers; the page shows the official wording under each statement | `GET /api/lessons/{slug}`, `POST .../check` |

What this does **not** prove: that the recommendation is still current, or that a statement is clinically well framed. That needs a physician; until one has reviewed a lesson the page says so ("written with AI help and checked by a program against the official text... a physician has not reviewed it").

The first draft of the lesson showed why the check matters: from memory the "high risk -> angiography within 24 hours (class I)" rule looks right (that is the European wording), but the Russian text says *before discharge* is class I A and *within 24 hours* is class IIa A. The lesson follows the Russian text and shows both.

## Sources (policy)
Use documents that are **official and freely reusable**: the clinical recommendations of the Russian Ministry of Health (cr.minzdrav.gov.ru; official documents of a state body are not subject to copyright, Civil Code art. 1259), WHO IRIS, open-access PubMed Central / Europe PMC. The text of a recommendation is read from a mirror of the official text (legalacts.ru, garant.ru) because the rubricator itself is a script-driven page; always compare the year and ID.

Not used as sources: commercial or advertising sites (meduniver.com, krasotaimedicina.ru: their text is under ordinary copyright and they are not authorities; a link to them as further reading is fine), and paywalled libraries (eLIBRARY: its licence forbids bulk copying and it cannot be fetched without a subscription session).

## Adding a lesson
1. Read the source text (see `app/seed/verify_lessons.py: page_text`) and pick **sentences**, copying them exactly (the checker ignores line breaks and the `**` marks the source puts after drug names).
2. Write `app/seed/lessons/<slug>.json`: `claims` (text, quote, class), `steps` (`cite` = claim ids, optional `figure`, `algorithm`, `checks`). Statements must not say more than their quote does; do not add numbers that are not in the quote (write "once daily" in the statement if the quote says "1 раз в сутки"... the number check compares digits).
3. `python -m app.seed.verify_lessons` until it says OK.
4. Write the translations `app/seed/lessons/<slug_with_underscores>.i18n.json` (one list per language in the order of `lessons.strings_for(lesson)`), using the terminology of the source for Russian, then `python -m app.seed.apply_lesson_translations`. The tests refuse a lesson whose translations are missing, misaligned, machine-made, or spell a drug name wrongly: the machine translation of the first lesson wrote "тикарелор" for ticagrelor and "زرع شرايين صماء" for coronary stenting, which is why lesson text is hand-translated.
5. `pytest tests/test_lessons.py`.

## Images and video
* **Images:** only real, freely licensed illustrations from Wikimedia Commons, shown with author, licence link and source page (`figure` in a step). They are loaded from `upload.wikimedia.org` (allowed in the page security policy, mentioned in the privacy policy). AI-generated anatomy or ECGs are deliberately not used: a plausible but wrong drawing is worse than none in medical teaching.
* **Video:** not generated. AI video has no free tier and the same accuracy problem. The practical options are (a) animated step-by-step diagrams drawn from the lesson's own decision paths (what the decision explorer already does), or (b) embedding a video you choose from a trustworthy channel: that needs `frame-src https://www.youtube-nocookie.com` in `build_csp` and a line in the privacy policy, and is a decision for the owner.

## Not built yet
Per-learner lesson progress (the score is kept in the page only), an admin editor for lessons, more lessons (STEMI, heart failure, ...), spaced-repetition cards generated from the checkpoints.
