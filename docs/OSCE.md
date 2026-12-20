# OSCE stations: choosing instead of typing

A station that has a **menu** lets the learner pick what to ask, examine, say or do. Typing stays available behind "Ask in your own words instead" (the AI patient as before); a station without a menu (one an administrator created or generated) is typed only.

## Why choices

* **No model in the loop.** A picked option is answered by the authored line (`facts[].reveal` or the option's own `reply`). Nothing can leak, nothing is invented, no AI quota is used, and the answer is the same in every language (the lines are translated like all study material).
* **Marking is deterministic** and does not depend on translating what the learner typed.
* The learner sees what a good consultation covers. To keep this from becoming "click everything", the menu holds **distractors** (low-value or harmful options), a distractor costs 4 % (a wrong conclusion option 3 %, together at most 30 %), a picked distractor is **never credited** even when it contains a checklist keyword, and the feedback says why each poor pick was poor.

## The data (`backend/app/seed/osce_menus.py`)

`MENUS[station title] = {"groups": [...], "conclusion": [...]}`, joined to `patient_state["menu"]` when the stations are seeded.

* `Q(id, text, fact)`: reveals an authored fact (and so its checklist topic).
* `S(id, text, reply)`: a statement the candidate makes, answered in character; its words count for the keyword items (introduction, summary, explanation...).
* `X(id, text, reply, why)`: a distractor.
* `conclusion`: groups chosen once at the end (working diagnosis, differential, plan). The chosen texts become the written answer the checklist keywords look at. `C(id, text, good, why)`.

`validate_station_schema` checks the menu: unique ids, facts that exist, a `why` for every distractor and every wrong conclusion option, at least one good option per conclusion group. `tests/test_osce_menu.py` plays every station twice, picking all the sound options (must score at least 90 % with nothing critical missed) and only the poor ones (must fail), so a change to a checklist keyword or a menu text that breaks the match is caught.

## API

* `GET /api/osce/attempts/{id}/menu`: groups and options (id, text, asked) and the conclusion groups. Never says which option reveals a fact, which is a distractor or which conclusion is right; the order inside a group is shuffled per attempt.
* `POST /api/osce/attempts/{id}/choose {option_id}`: `{reply, revealed_topics_count}`. Picking the same option again returns the same answer and counts once.
* `POST /api/osce/attempts/{id}/finish {choices: {group id: [option ids]}, submission?, language?}`: results add `choices_review` (poor picks with the reason; per conclusion group what was chosen, whether it was sound, what was missed) and `choice_penalty`.

## Adding or changing a menu

Edit `osce_menus.py`, keep the words the checklist keywords look for in the sound options, run `tests/test_osce_menu.py`, then translate the new lines: `python -m app.seed.translate_content ru ar de` (needs an AI key; resumable) and have a native-speaking clinician review them (`docs/REVIEW.md`). Corrections reach a database that already holds the station by re-running the seed (`python -m app.seed`): a station nobody edited is refreshed.

## In the station (2026-10-09)

* The station ends when its time ends: what was chosen or written so far is marked, as in the real examination.
* The page shows how many options have been chosen (not which ones matter).
* The result page has "Try this station again", which starts a new attempt of the same station.
* A question typed in two parts ("Do you smoke, and what medicines do you take?") is answered in both parts.
* More stations need authored clinical content (checklist, patient facts, menu, distractors with reasons) and a physician's review; they are not generated automatically.

## Answering by choosing only; practice mode (2026-10-09)

* A station with a menu has no typing box: the patient speaks (the opening line, then the authored answer to each pick) and the candidate replies by choosing. Typing remains only for a station without a menu.
* **Practice mode** (a checkbox above the menu, on by default, remembered in the browser): a poor choice is explained under the patient's answer at once ("Not a good choice: ..."). `POST /attempts/{id}/choose` takes `coach: true` for it and answers `{mistake}` only then, so with it off the examination stays silent and the reasons appear only in "Your choices" at the end.

## Elective consent and shared decision making (2026-12-20)

This authored simulation is staged as a draft by migration 0066. Use the ordinary admin approval flow only after checking the exact draft, including its answer key and both learner languages. Russian delivery uses curated translations of the same station, so both learners see equivalent choices and receive the same deterministic marks. Direction for this release is source-based editorial review under the site owner's explicit instruction, not a physician's sign-off or a replacement for independent examiner review. The candidate instructions retain that distinction. No other station's review status changes.

- Opening and patient priorities: [NICE NG197](https://www.nice.org.uk/guidance/ng197/chapter/Recommendations), 1.2.7 to 1.2.9.
- Accessible explanation of purpose, options, risks and consequences: [Russian Federal Law 323-FZ, Article 20](https://www.consultant.ru/document/cons_doc_LAW_121895/0b1cadf39ebeb0f1fed2ef0b8ebab5973197d7f1/); [Minzdrav order 1051n](https://www.consultant.ru/document/cons_doc_LAW_401231/69a96aae9ca30c9e8ce3c3db1706cefca9238c0e/), point 4 within the order's scope; NICE NG197, 1.2.10.
- Teach-back, time to decide and agreement on the next discussion: NICE NG197, 1.2.11 to 1.2.13. The case is elective, with deferral reasonable by design. No exception to the need for consent in a real emergency is tested.

## Suspected acute stroke: first assessment and escalation (2026-12-20)

Migration 0069 stages a second bilingual, authored station as a draft. It tests activating the local stroke team, focused signs, observed onset or last known well, glucose, swallowing safety, urgent imaging and handover. It does not test a drug choice or provide a patient-specific treatment plan. See the Russian Ministry's stroke sections 2.1 and 2.4.1 and NICE NG128 sections 1.1, 1.3 and 1.6. The station carries the same guideline-based editorial review and no-physician-sign-off disclosure as the elective consent simulation.

## Primary postpartum haemorrhage: first response and handover (2026-12-20)

Migration 0073 stages this authored station without enabling learner access. The simulated vaginal-birth case tests measuring blood loss and recognising haemodynamic change, calling senior help, allocating roles, stabilising circulation while checking the four cause categories, initiating the local first-response bundle, and escalating with a structured handover. It does not test drug doses. See the Russian Ministry of Health 2025 guideline section 3.1; WHO/FIGO/ICM 2025 recommendations 22 and 29; and NICE NG235's illustrated team roles and four-cause assessment (not its drug sequence). This station follows the owner's explicit direction to use source-based editorial review. It has not had independent physician review and is not guidance for treating a patient.

## Adult blackout: focused history and cardiac red flags (2026-12-20)

Migration 0078 stages a bilingual adult blackout simulation as a draft. It tests taking a patient and witness history, identifying exertional onset and a family history of early sudden death, checking current stability, requesting an ECG, and urgently handing over a high-risk presentation. NICE CG109 sections 1.1.1.2, 1.1.2.1–1.1.2.2 and 1.1.4.1–1.1.4.3 govern the assessment and referral. The Russian Ministry of Health syncope guideline section 2.4.5.1 is cited only for the role of active standing in the assessment of suspected orthostatic disorders. The referral review window is not a reason to delay emergency assessment or treatment. This station follows the owner's explicit instruction to use guideline-based editorial review; there has been no independent physician review.
