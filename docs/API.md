# ANATOVA 2.0 - HTTP API

Generated from the running application's OpenAPI schema (`scripts/gen_api_docs.py`). The interactive version is served at `/docs` when `ENVIRONMENT != production`.

All paths are prefixed with `/api`. Authenticated calls send `Authorization: Bearer <access token>`; the refresh token lives in an httpOnly cookie.
Feature-gated endpoints answer `403 {code: upgrade_required}` when the plan lacks the entitlement and `429 {code: quota_exceeded}` when a daily quota is used up.
Streaming endpoints (`/chat/stream`, `/chat/regenerate/stream`, `/search/stream`, `/research/stream`) return Server-Sent Events: `meta`, `status`, `sources`, `token`, `done`, `error`.

## admin

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/admin/ai/health` | admin | Ai Health |
| POST | `/admin/ai/validate` | admin | Ai Validate |
| GET | `/admin/analytics` | admin | Analytics |
| GET | `/admin/audit-logs` | admin | Audit Logs |
| GET | `/admin/billing/manual-requests` | admin | List Manual Requests |
| GET | `/admin/billing/manual-requests/{req_id}` | admin | Get Manual Request |
| POST | `/admin/billing/manual-requests/{req_id}/activate` | admin | Manual Request Activate |
| POST | `/admin/billing/manual-requests/{req_id}/reject` | admin | Manual Request Reject |
| POST | `/admin/billing/manual-requests/{req_id}/status` | admin | Manual Request Status |
| GET | `/admin/billing/overview` | admin | Billing Overview |
| POST | `/admin/cache/purge` | admin | Purge Cache |
| GET | `/admin/cases` | admin | Admin Cases |
| POST | `/admin/cases` | admin | Create Case |
| POST | `/admin/cases/generate` | admin | Generate Case |
| DELETE | `/admin/cases/{cid}` | admin | Delete Case |
| GET | `/admin/cases/{cid}` | admin | Admin Case |
| PUT | `/admin/cases/{cid}` | admin | Update Case |
| POST | `/admin/cases/{cid}/status` | admin | Case Status |
| GET | `/admin/community/challenge` | admin | Challenge |
| DELETE | `/admin/community/challenge/{entry_id}` | admin | Delete Entry |
| GET | `/admin/community/groups` | admin | Groups |
| DELETE | `/admin/community/groups/{group_id}` | admin | Delete Group |
| GET | `/admin/diagnostics/request` | admin | Request Diagnostics |
| GET | `/admin/documents` | admin | Admin Documents |
| POST | `/admin/documents` | admin | Upload Document |
| DELETE | `/admin/documents/{did}` | admin | Delete Document |
| GET | `/admin/drugs` | admin | Admin Drugs |
| POST | `/admin/drugs` | admin | Create Drug |
| DELETE | `/admin/drugs/{did}` | admin | Delete Drug |
| GET | `/admin/drugs/{did}` | admin | Admin Drug |
| PUT | `/admin/drugs/{did}` | admin | Update Drug |
| GET | `/admin/exams` | admin | Admin Exams |
| POST | `/admin/exams` | admin | Create Exam |
| DELETE | `/admin/exams/{eid}` | admin | Delete Exam |
| PUT | `/admin/exams/{eid}` | admin | Update Exam |
| POST | `/admin/exams/{eid}/questions` | admin | Assign Questions |
| GET | `/admin/feedback` | admin | Admin Feedback |
| DELETE | `/admin/feedback/{fid}` | admin | Delete Feedback |
| PATCH | `/admin/feedback/{fid}` | admin | Update Feedback |
| GET | `/admin/fsp/stations` | admin | List Stations |
| DELETE | `/admin/fsp/stations/{station_id}` | admin | Delete Station |
| GET | `/admin/fsp/stations/{station_id}` | admin | Read Station |
| PUT | `/admin/fsp/stations/{station_id}` | admin | Save Station |
| POST | `/admin/fsp/validate` | admin | Validate |
| GET | `/admin/glossary` | admin | List Terms |
| DELETE | `/admin/glossary/{slug}` | admin | Delete Term |
| GET | `/admin/glossary/{slug}` | admin | Read Term |
| PUT | `/admin/glossary/{slug}` | admin | Save Term |
| GET | `/admin/growth` | admin | Growth Report |
| POST | `/admin/knowledge/reindex` | admin | Reindex |
| GET | `/admin/lessons` | admin | List Lessons |
| DELETE | `/admin/lessons/{slug}` | admin | Delete Lesson |
| GET | `/admin/lessons/{slug}` | admin | Read Lesson |
| PUT | `/admin/lessons/{slug}` | admin | Save Lesson |
| GET | `/admin/osce` | admin | Admin Osce |
| POST | `/admin/osce` | admin | Create Station |
| POST | `/admin/osce/generate` | admin | Generate Station |
| DELETE | `/admin/osce/{sid}` | admin | Delete Station |
| GET | `/admin/osce/{sid}` | admin | Admin Station |
| PUT | `/admin/osce/{sid}` | admin | Update Station |
| POST | `/admin/osce/{sid}/status` | admin | Station Status |
| GET | `/admin/question-reports` | admin | Queue |
| PATCH | `/admin/question-reports/{rid}` | admin | Resolve |
| GET | `/admin/questions` | admin | Admin Questions |
| POST | `/admin/questions` | admin | Create Question |
| POST | `/admin/questions/generate` | admin | Admin Generate Questions |
| POST | `/admin/questions/import` | admin | Import Questions |
| GET | `/admin/questions/import/template` | admin | Question Import Template |
| DELETE | `/admin/questions/{qid}` | admin | Delete Question |
| PUT | `/admin/questions/{qid}` | admin | Update Question |
| POST | `/admin/questions/{qid}/status` | admin | Set Question Status |
| POST | `/admin/questions/{qid}/validate` | admin | Revalidate Question |
| GET | `/admin/roadmap` | admin | Admin Roadmap |
| POST | `/admin/roadmap` | admin | Add Roadmap |
| DELETE | `/admin/roadmap/{rid}` | admin | Delete Roadmap |
| PATCH | `/admin/roadmap/{rid}` | admin | Edit Roadmap |
| GET | `/admin/settings` | admin | Read |
| DELETE | `/admin/settings/plans/all` | admin | Reset Plans |
| PUT | `/admin/settings/plans/all` | admin | Save Plans |
| DELETE | `/admin/settings/{key}` | admin | Reset Value |
| PUT | `/admin/settings/{key}` | admin | Set Value |
| GET | `/admin/sources` | admin | Admin Sources |
| POST | `/admin/sources` | admin | Create Source |
| POST | `/admin/sources/import-url` | admin | Import Source Url |
| DELETE | `/admin/sources/{sid}` | admin | Delete Source |
| PUT | `/admin/sources/{sid}` | admin | Update Source |
| GET | `/admin/subjects` | admin | Admin Subjects |
| POST | `/admin/subjects` | admin | Create Subject |
| DELETE | `/admin/subjects/{sid}` | admin | Delete Subject |
| PUT | `/admin/subjects/{sid}` | admin | Update Subject |
| POST | `/admin/subjects/{sid}/topics` | admin | Create Topic |
| DELETE | `/admin/topics/{tid}` | admin | Delete Topic |
| PUT | `/admin/topics/{tid}` | admin | Update Topic |
| GET | `/admin/users` | admin | List Users |
| DELETE | `/admin/users/{uid}` | admin | Delete User |
| GET | `/admin/users/{uid}` | admin | Get User |
| PATCH | `/admin/users/{uid}` | admin | Patch User |
| POST | `/admin/users/{uid}/entitlements` | admin | Grant Entitlement |
| DELETE | `/admin/users/{uid}/entitlements/{feature}` | admin | Remove Entitlement |
| POST | `/admin/users/{uid}/revoke-sessions` | admin | Revoke Sessions |
| PUT | `/admin/users/{uid}/subscription` | admin | Set Plan |

## auth

| Method | Path | Access | Summary |
|---|---|---|---|
| POST | `/auth/change-password` | signed-in | Change Password |
| GET | `/auth/config` | signed-in | Public Config |
| POST | `/auth/delete-account` | signed-in | Delete My Account |
| GET | `/auth/export-data` | signed-in | Export My Data |
| DELETE | `/auth/google` | signed-in | Google Unlink |
| POST | `/auth/google` | signed-in | Google Sign In |
| POST | `/auth/google/link` | signed-in | Google Link |
| POST | `/auth/login` | public | Login |
| POST | `/auth/logout` | public | Logout |
| POST | `/auth/logout-all` | signed-in | Logout All |
| GET | `/auth/me` | signed-in | Me |
| POST | `/auth/password-reset/confirm` | signed-in | Password Reset Confirm |
| POST | `/auth/password-reset/request` | signed-in | Password Reset Request |
| POST | `/auth/refresh` | public | Refresh |
| POST | `/auth/register` | public | Register |
| POST | `/auth/resend-verification` | signed-in | Resend Verification |
| POST | `/auth/verify-email` | signed-in | Verify Email |

## billing

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/billing/config` | signed-in | Config |
| POST | `/billing/manual/request` | signed-in | Manual Request |
| POST | `/billing/manual/request/cancel` | signed-in | Manual Request Cancel |

## cases

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/case-attempts` | signed-in; `cases` | My Attempts |
| GET | `/case-attempts/{aid}` | signed-in; `cases` | Get Attempt |
| POST | `/case-attempts/{aid}/advance` | signed-in; `cases` | Advance |
| POST | `/case-attempts/{aid}/diagnosis` | signed-in; `cases` | Diagnosis |
| POST | `/case-attempts/{aid}/differential` | signed-in; `cases` | Differential |
| POST | `/case-attempts/{aid}/examination` | signed-in; `cases` | Examine |
| POST | `/case-attempts/{aid}/finish` | signed-in; `cases` | Finish |
| POST | `/case-attempts/{aid}/history` | signed-in; `cases` | Ask History |
| POST | `/case-attempts/{aid}/investigations` | signed-in; `cases` | Investigate |
| POST | `/case-attempts/{aid}/management` | signed-in; `cases` | Management |
| POST | `/case-attempts/{aid}/tutor` | signed-in; `cases` | Tutor |
| GET | `/cases` | signed-in; `cases` | List Cases |
| POST | `/cases/{case_id}/start` | signed-in; `cases` | Start Case |

## challenge

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/challenge/current` | signed-in | Current |
| GET | `/challenge/leaderboard` | signed-in | Leaderboard |
| POST | `/challenge/start` | signed-in | Start |
| POST | `/challenge/submit` | signed-in | Submit |

## chat

| Method | Path | Access | Summary |
|---|---|---|---|
| DELETE | `/bookmarks` | signed-in | Remove Bookmark |
| GET | `/bookmarks` | signed-in | List Bookmarks |
| POST | `/bookmarks` | signed-in | Add Bookmark |
| POST | `/chat` | signed-in | Chat |
| GET | `/chat/modes` | signed-in | Chat Modes |
| POST | `/chat/regenerate/stream` | signed-in | Regenerate Stream |
| POST | `/chat/stream` | signed-in | Chat Stream |
| GET | `/conversations` | signed-in | List Conversations |
| DELETE | `/conversations/{conv_id}` | signed-in | Delete Conversation |
| GET | `/conversations/{conv_id}` | signed-in | Get Conversation |
| PATCH | `/conversations/{conv_id}` | signed-in | Patch Conversation |
| POST | `/messages/{message_id}/feedback` | signed-in | Message Feedback |
| GET | `/messages/{message_id}/sources` | signed-in | Message Sources |

## daily

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/daily` | signed-in | Get Today |
| POST | `/daily/answer` | signed-in | Answer |

## drugs

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/drugs` | signed-in; `sources` | Search |
| POST | `/drugs/import` | signed-in; `sources` | Import From Label |
| GET | `/drugs/{drug_id}` | signed-in; `sources` | Get Drug |

## feedback

| Method | Path | Access | Summary |
|---|---|---|---|
| POST | `/feedback` | signed-in | Send Feedback |
| GET | `/feedback/mine` | signed-in | My Feedback |

## flashcards

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/flashcards` | signed-in; `flashcards` | List Cards |
| POST | `/flashcards` | signed-in; `flashcards` | Create Card |
| POST | `/flashcards/generate` | signed-in; `flashcards` | Generate |
| GET | `/flashcards/review/queue` | signed-in; `flashcards` | Review Queue |
| GET | `/flashcards/stats` | signed-in; `flashcards` | Stats |
| DELETE | `/flashcards/{cid}` | signed-in; `flashcards` | Delete Card |
| PUT | `/flashcards/{cid}` | signed-in; `flashcards` | Edit Card |
| POST | `/flashcards/{cid}/bookmark` | signed-in; `flashcards` | Toggle Bookmark |
| POST | `/flashcards/{cid}/review` | signed-in; `flashcards` | Review |

## fsp

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/fsp/attempts/{aid}` | signed-in | Get Attempt |
| POST | `/fsp/attempts/{aid}/answer` | signed-in | Answer |
| POST | `/fsp/attempts/{aid}/finish` | signed-in | Finish |
| GET | `/fsp/stations` | signed-in | Stations |
| POST | `/fsp/stations/{station_id}/start` | signed-in | Start |

## groups

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/groups` | signed-in | My Groups |
| POST | `/groups` | signed-in | Create |
| POST | `/groups/join` | signed-in | Join |
| DELETE | `/groups/{gid}` | signed-in | Remove |
| GET | `/groups/{gid}/leaderboard` | signed-in | Leaderboard |
| POST | `/groups/{gid}/leave` | signed-in | Leave |

## lessons

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/lessons` | signed-in | List Lessons |
| GET | `/lessons/{slug}` | signed-in | Get Lesson |
| POST | `/lessons/{slug}/check` | signed-in | Check Answer |

## mcq

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/exams` | signed-in | List Exams |
| POST | `/mcq/generate` | signed-in; `mcq_generate` | Generate |
| GET | `/practice/sessions` | signed-in | List Sessions |
| POST | `/practice/sessions` | signed-in | Create Session |
| GET | `/practice/sessions/{sid}` | signed-in | Get Session |
| POST | `/practice/sessions/{sid}/finish` | signed-in | Finish Session |
| GET | `/questions` | signed-in; `question_bank` | List Questions |
| GET | `/questions/{qid}` | signed-in; `question_bank` | Get Question |
| POST | `/questions/{qid}/answer` | signed-in; `question_bank` | Answer Question |

## notebook

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/notebook` | signed-in | Notebook |
| POST | `/notebook/cards` | signed-in | Make Cards |
| GET | `/notebook/export` | signed-in | Export |
| POST | `/notebook/practice` | signed-in | Practice |

## ops

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/health/live` | signed-in | Live |
| GET | `/health/ready` | signed-in | Ready |
| GET | `/metrics` | signed-in | Metrics Endpoint |

## osce

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/osce/attempts` | signed-in; `osce` | Attempts |
| GET | `/osce/attempts/{aid}` | signed-in; `osce` | Get Attempt |
| POST | `/osce/attempts/{aid}/choose` | signed-in; `osce` | Choose |
| POST | `/osce/attempts/{aid}/finish` | signed-in; `osce` | Finish |
| GET | `/osce/attempts/{aid}/menu` | signed-in; `osce` | Menu |
| POST | `/osce/attempts/{aid}/message` | signed-in; `osce` | Message |
| GET | `/osce/stations` | signed-in; `osce` | List Stations |
| POST | `/osce/stations/{sid}/start` | signed-in; `osce` | Start |

## profile

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/ai/status` | signed-in | Ai Status |
| GET | `/dashboard/summary` | signed-in | Dashboard Summary |
| GET | `/health` | public | Health |
| GET | `/profile` | signed-in | Get Profile |
| PUT | `/profile` | signed-in | Update Profile |
| GET | `/progress/dashboard` | signed-in; `progress` | Progress Dashboard |
| GET | `/progress/recommendations` | signed-in; `personalization` | Recommendations |
| GET | `/subjects` | signed-in | Subjects |
| GET | `/subscription` | signed-in | Subscription |
| POST | `/subscription/change` | signed-in | Change Plan |

## provenance

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/provenance` | signed-in | By Marker |
| GET | `/provenance/{citation_id}` | signed-in | By Citation |

## referrals

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/referrals` | signed-in | Mine |
| POST | `/referrals/claim` | signed-in | Claim |

## reports

| Method | Path | Access | Summary |
|---|---|---|---|
| POST | `/questions/{qid}/report` | signed-in; `question_bank` | Report Question |

## research

| Method | Path | Access | Summary |
|---|---|---|---|
| POST | `/research` | signed-in; `research` | Research |
| DELETE | `/research/history` | signed-in; `research` | Clear History |
| GET | `/research/history` | signed-in; `research` | History |
| POST | `/research/stream` | signed-in; `research` | Research Stream |
| GET | `/research/{run_id}` | signed-in; `research` | Get Run |
| POST | `/search` | signed-in; `search` | Medical Search |
| POST | `/search/stream` | signed-in; `search` | Medical Search Stream |

## roadmap

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/roadmap` | signed-in | Roadmap |

## sources

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/sources` | signed-in; `sources` | List Sources |
| GET | `/sources/{source_id}` | signed-in; `sources` | Get Source |

## study

| Method | Path | Access | Summary |
|---|---|---|---|
| GET | `/goals` | signed-in; `study_plan` | List Goals |
| POST | `/goals` | signed-in; `study_plan` | Add Goal |
| DELETE | `/goals/{gid}` | signed-in; `study_plan` | Delete Goal |
| GET | `/study-plan` | signed-in; `study_plan` | Current |
| POST | `/study-plan` | signed-in; `study_plan` | Create |
| PATCH | `/study-plan/tasks/{tid}` | signed-in; `study_plan` | Patch Task |
| DELETE | `/study-plan/{pid}` | signed-in; `study_plan` | Delete |
| POST | `/study-plan/{pid}/adjust` | signed-in; `study_plan` | Adjust |
| POST | `/study-sessions` | signed-in; `study_plan` | Log Session |

## telegram

| Method | Path | Access | Summary |
|---|---|---|---|
| POST | `/telegram/admin/set-webhook` | signed-in | Set Webhook |
| POST | `/telegram/cron/{secret}` | signed-in | Cron |
| POST | `/telegram/link-code` | signed-in | Link Code |
| POST | `/telegram/notify` | signed-in | Notify |
| GET | `/telegram/status` | signed-in | Status |
| POST | `/telegram/unlink` | signed-in | Unlink |
| POST | `/telegram/webhook/{secret}` | signed-in | Webhook |
