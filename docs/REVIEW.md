# Medical review of the study material

Everything a learner reads in ANATOVA that is not a quotation from a source was written with the help of AI and has **not been signed off by a physician**. The site says so (the notice on the lessons, the educational disclaimer, the content note). This file is how that changes: it hands the material to a reviewer and brings their corrections back, without anyone editing JSON by hand.

What a program can and cannot do here:

* A second model already read every seed question, drug card and OSCE station (see "Automated second opinion" below). That finds slips; it is **not** a review, and it shares the blind spots of AI.
* Only a clinician can confirm that a keyed answer is the single best answer today, that a dose is safe, that a marking scheme matches what examiners expect in your country. Nothing in the program can replace that signature, and the platform never claims one.

## 1. Export the review files

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.seed.review_pack export ..\review
```

Writes, into `review\`:

| File | For | What the reviewer does |
|---|---|---|
| `questions.md` | a physician | for each question: tick **Correct** or write what must change (keyed answer, explanation, currency) |
| `drugs.md` | a physician or clinical pharmacist | check every line: class, mechanism, indications, contraindications, adverse effects, interactions, special populations, monitoring |
| `cases.md` | a physician | history, findings, investigations, the right answers, teaching points |
| `osce.md` | an examiner | checklist items, which are critical, common mistakes, model approach |
| `translations_ar.csv`, `translations_ru.csv`, `translations_de.csv` | a clinician who is a native speaker | the English text, the shipped translation, who made it (`machine` or `curated`) and an empty **Corrected translation** column |

The CSV files open in Excel (UTF-8). Fill **Corrected translation** only where the shipped text is wrong or unnatural; leave the rest empty.

## 2. Take the corrections back

For translations:

```powershell
.\.venv\Scripts\python.exe -m app.seed.review_pack import ..\review\translations_ar.csv ar
```

Each correction is checked like every machine translation (every number, dose and date must survive, and the text must be in the language), then stored as `"by": "curated"` in `backend/app/seed/translations/ar.json`. A curated entry overrides the machine one when the server starts (`translate.load_bundle`), also in a database that already has the machine text. Rejected rows are listed with the reason; fix them in the sheet and import again. Commit the changed JSON and push: the live site picks it up at the next start.

For questions, drugs, cases and stations the corrections are changes to the English source: edit `backend/app/seed/questions.py`, `drugs.py`, `cases.py` or `osce.py`, run the tests (`scripts\test.ps1`), commit and push.

To bring the change into a database that already holds the material, run the seed against it (`python -m app.seed`; for Neon see `deploy/gcp.sh migrate`, which seeds). A question is matched by its stem: a corrected keyed answer, option, explanation or difficulty **replaces** the stored one, but only while the row still holds what the seed last wrote (the seed records a hash of it); a question an administrator edited or wrote in **Admin → Content review** is never overwritten. A changed *stem* is a new question: remove the old one in Admin. Drug cards, cases and stations are still only inserted when missing: change them in the Admin console as well.

## 3. Record the review

When a reviewer has gone through a file, write it down in this table in a commit, with their name or initials, the date and the commit that contains what they reviewed. Only then may the site say "reviewed" for that material, and only for what is in this table.

| Material | Reviewer | Date | Commit reviewed |
|---|---|---|---|
| (none yet) | | | |

## Automated second opinion (2026-10-08)

Every seed question, drug card and OSCE station was sent to two different Groq models (`gpt-oss-120b` and `qwen3.8-27b`) with the instruction to act as a strict consultant checking against ESC, AHA/ACC, NICE, BTS, IDSA, WHO, KDIGO and ADA. The result and what was done about it is in `docs/AUDIT_REPORT_2026-10-08.md`, section "Part 2".

## The emergency dose table needs a physician (2026-10-09)

`backend/app/ai/reference.py` holds the doses the platform answers from a fixed table instead of from a model (adrenaline in anaphylaxis, aspirin in ACS, amiodarone in VF, GTN, insulin in DKA, calcium in hyperkalaemia, dantrolene, naloxone), the chest-pain emergency card, and the emergency numbers. A model answer that states an amount the table does not allow is corrected from the table. Every entry carries its source, but **no physician has checked the table against the current local guideline**; answers show that. A physician should read `DOSES` and `CHEST_CARD` line by line, edit them, and only then clear `NOT_REVIEWED`.
Questions drafted by `python -m app.seed.generate_drafts` are `pending_review` and must be read in Admin > Content review before they count.

The table also refuses children (adult doses only, the learner is sent to the paediatric formulary), keeps the arrest/loading doses out of other situations (amiodarone only in arrest, aspirin 300 mg only for the acute case), and each entry has `review.open_questions` for the physician: adrenaline range (UK/ERC give 0.5 mg), the DKA potassium threshold (3.3 or 3.5), and the calcium gluconate volume. Tests: `backend/tests/test_emergency_doses.py`.
