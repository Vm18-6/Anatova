# Medical Answer Engine

The chat adapts its answer to what the learner asks: a disease overview, a drug, a clinical vignette, an emergency, an oral exam, an OSCE station, lab values, an evidence question, a mind map or a quiz. It reuses the existing provider router, RAG, citation validation, safety layer and profile; nothing in it replaces them.

## How a chat turn flows

```
POST /api/chat[/stream] {message, conversation_id?, language?, mode?, depth?, learning_format?}
  -> services/chat.chat_events
       plan_answer(question, mode, depth, format, profile.preferences)      app/ai/answer_engine/orchestrator.py
         classify()  explicit mode wins, otherwise rule-based intent        app/ai/answer_engine/intents.py   (no model call)
         registry    versioned PromptTemplate(s) -> privileged prompt text   app/ai/answer_engine/registry.py
       SSE: meta, answer_plan, status..., sources, token..., answer, done
  -> research/engine.research_events (unchanged RAG pipeline)
       retrieval (local KB first; EBM mode forces a live PubMed/Europe PMC attempt)
       system prompt = role + injection guard + safety + learner profile + language + citation rules + TEMPLATE (instead of the generic structure)
       citation validation ([S#] must map to a retrieved source; fake DOIs/PMIDs/URLs removed)
       validate_answer()  deterministic quality notices                    app/ai/answer_engine/validator.py
  -> Message.meta.answer / .quality (mode, intent, template ids, prompt version, depth)  -- no migration, JSON columns
```

A request with no new fields behaves as before, except that recognised questions now get the matching framework. A question the classifier cannot place (`general_medical_question`) keeps the original generic structure.

## Modes

| Selector id | Intent | Template | Notes |
|---|---|---|---|
| `auto` | classified | - | default |
| `disease` | `disease_explanation` | `disease_explanation.v1` | only relevant sections |
| `pharmacology` | `pharmacology` | `pharmacology.v1` | absolute / relative contraindication, precaution, interaction kept apart; antimicrobial rules; strongest model |
| `clinical_case` | `clinical_case` | `clinical_case.v1` | 10-step solver, never invents findings; strongest model |
| `emergency` | `emergency` | `emergency.v1` | stabilisation first, ABCDE; strongest model |
| `oral_exam` | `oral_exam` | `oral_exam.v1` | model answer + examiner follow-ups |
| `osce` | `osce` | `osce.v1` | no model answer before an attempt, itemised marking |
| `lab_interpretation` | `lab_interpretation` | `lab_interpretation.v1` | patterns, critical values; asks for the values if none given |
| `evidence_based_medicine` | `evidence_based_medicine` | `evidence_based_medicine.v1` | forces a live search attempt; says so when evidence is unverified |
| `mind_map` | `mind_map` | `mind_map.v1` | outlines, tables, algorithms |
| `active_recall` | `active_recall` | `active_recall.v1` | answers hidden until the learner attempts |

Mixed requests (for example "mind map of the adverse effects of ACE inhibitors") get the primary template plus at most one secondary. Languages: en, ar, ru, de for classification keywords, notices and output language. Depth: `quick` (Quick Review), `exam` (Exam Ready), `deep` (Deep Academic Explanation). Format reuses the learning styles (`balanced`, `visual`, `concise`, `detailed`, `clinical`).

Precedence for depth/format: the current request, then the saved profile (`PUT /api/profile` with `{"preferences": {"answer_depth": "deep"}}`), then no instruction. The selector bar in the chat remembers its choices per browser.

## API additions (backward compatible)

* `ChatIn` / `RegenerateIn` accept optional `mode`, `depth`, `learning_format` (422 on an unknown value). Regenerate keeps the original answer's mode unless overridden.
* `GET /api/chat/modes` - mode ids, template ids, depths, formats, `prompt_version` (no prompt text).
* SSE `answer_plan` event after `meta`; `Message.meta.answer` and `.quality` on stored messages.

## Safety and quality design

* **Privileged text only from the registry.** The user's words, retrieved sources and uploads are never placed in the system prompt (tested with a canary string).
* **Deterministic validator** (no model call, so no self-review pretending to be proof): a dose without a source marker, a contraindication claim without a source marker, and an evidence answer with no retrieved source each append a short localized notice and are recorded in `meta.quality.warnings`.
* **Existing layers stay in force:** prompt-injection sanitising, citation validation, personal-emergency banner, advice notice, quota and entitlement checks, ownership checks on conversations.
* Software tests prove routing, composition and the checks above. They do not prove that a model's medical content is correct.

## Running it locally

```
cd backend && .venv\Scripts\python -m pytest tests/test_answer_engine.py -q
cd frontend && npx vitest run src/test/answer-modes.test.tsx && npm run build
.\scripts\dev.ps1            # then open http://127.0.0.1:5174/tutor and use the selector bar above the message box
```

## Adding a new answer mode

1. `intents.py`: add the intent to `INTENTS`, the selector id to `MODE_TO_INTENT`, classifier rules to `_RULES` (all four languages) and the intent to `_PRIORITY`.
2. `registry.py`: add a `PromptTemplate` via `_t(...)`; bump `PROMPT_VERSION`.
3. `api/chat.py`: add the id to the `_MODE` pattern. Frontend: `ANSWER_MODES` and `INTENT_TO_MODE` in `src/api/answerPrefs.ts`, `mode.<id>` keys in `i18n/dictionary.ts`.
4. Add cases to `tests/test_answer_engine.py` (the registry-integrity tests fail if an intent has no template).

## Known limitations

* The classifier is keyword/regex based: it is fast and testable but can misroute unusual phrasing; the selector is the fix. A model-assisted classifier could be added behind the same `classify()` interface.
* Source priority (guidelines, WHO/NICE/CDC, Cochrane...) is expressed in prompts and by the existing source ranking; there is no per-jurisdiction guideline registry yet.
* Dose and contraindication checks are textual (marker-based), not a drug database.
* The default depth, tone and extras are saved in the profile (Profile > How I learn, see ACCOUNTS.md); the chat selector bar is remembered per browser and overrides them for one question.
* Expandable "supplementary explanation" sections are not implemented (Markdown is rendered without raw HTML by design).
* No live end-to-end run against a real model was part of the automated tests.
