# English/Russian release and curriculum outline

## Languages

The learner language switch, account settings, answer preferences, content localization, new exam sets, public glossary and new doctor-language stations currently use English and Russian. The default is English when a stored preference is paused. The stored preference, Arabic/German content and translations, and existing attempts are not removed. Administrators retain the full editing catalogue. Existing owned attempts remain available as history outside the active question pools.

To reopen a language, review the learner-facing copy and clinical translations, then use matching lists in `ANATOVA_LEARNER_LANGUAGES` (API runtime) and `VITE_LEARNER_LANGUAGES` (web build/Docker build argument). English is always available. Rebuild and test both before deploying.

## Data update

Alembic revision `0017` adds missing curriculum rows, corrects known seeded question variants in place and aligns the anaphylaxis OSCE and paediatric DKA case. It retains IDs, existing answer keys, exam tags, question statuses and attempt history. An edited question with conflicting values is skipped, rather than overwritten. The migration logs counts, never question text, usernames or learner data. A rollback of the web code should not remove curriculum rows or undo medical corrections. `0017` does not add or publish new questions.

The subject catalogue clearly distinguishes topics with questions from topics in progress. The linked Russian Ministry of Health and European/UK society directories are starting points, not per-question citations or a claim of equivalence across jurisdictions. The three corrected question families cite the exact named guidance used, including NIH for Pneumocystis; they are not labeled as Ministry of Health recommendations. This release is not a claim that the rest of the bank or the translations have been clinically reviewed.

## Content review before publication

Use an original question aimed at one competency and one best answer. Record topic, language, applicable region/exam, correct-answer and distractor reasoning, guideline issuer/version/date, exact section and link, and reviewer/date. Enter the source in **Guideline sources** in the question editor and leave new content in draft until the clinician checks the stem, answer, explanation and translation. Sources appear with explanations after grading, not before.

Next review: broaden coverage by supervised batches, reconcile the remaining audit items (hyperkalaemia calcium salt, imaging in pregnancy, thrombolytic agent), check related assistant/knowledge-base text, and test learner entitlements and supporting features with dedicated test accounts. Maintain separate security dependency review.

## Release checks

- `cd backend && alembic upgrade head && alembic check`
- `cd backend && ANATOVA_LEARNER_LANGUAGES=en,ru pytest tests/test_launch_batch_1.py`
- `cd frontend && npm run build && npm test`
- Check `/preview` signed out in both languages. Check `/subjects`, `/exams`, a reviewed question result and the admin question editor signed in. Keep live checks read-only unless using an isolated test account approved for the test.
