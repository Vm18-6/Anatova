import { afterEach, describe, expect, it } from 'vitest'
import { ApiError, errorMessage, setErrorTranslator } from '../api/client'
import { ar, de, en, ru } from '../i18n/dictionary'
import type { Key } from '../i18n/dictionary'

// Every learner-facing message the server can send (backend/app/api/*.py, admin excluded), in English as the server words it.
const SERVER: [number, string][] = [
  [401, 'Account not found or disabled'], [409, 'A Google account is already connected'], [409, 'This Google account is already connected to another ANATOVA account'],
  [404, 'No Google account is connected'], [400, 'Set a password first: Google is currently your only way to sign in'], [401, 'No refresh token'],
  [401, 'Invalid or expired refresh token'], [401, 'Refresh token reuse detected; please sign in again'], [404, 'Attempt not found'], [404, 'Case no longer exists'],
  [404, 'Case not found'], [404, 'Conversation not found'], [500, 'No response generated'], [404, 'Message not found'], [404, 'Drug not found'],
  [502, 'openFDA is unavailable: ConnectError'], [404, 'No FDA label found for that name'], [404, 'Card not found'],
  [503, 'The AI model could not generate cards right now. Please try again or create cards manually.'], [404, 'Subject not found'], [404, 'Lesson not found'],
  [404, 'Checkpoint not found'], [404, 'Exam not found'], [404, 'Question not found'], [422, 'Selected option does not exist'], [404, 'Session not found'],
  [409, 'Session already finished'], [422, 'Question is not part of this session'], [409, 'Time is over for this session'], [409, 'Question already answered in this session'],
  [404, 'No questions match these filters'], [404, 'Station no longer exists'], [404, 'Station not found'], [409, 'This attempt is finished'],
  [409, 'This station has no interactive patient; submit a written response instead'], [501, 'Plans are activated by an administrator after payment: send a subscription request from the subscription page.'],
  [404, 'Citation not found'], [422, 'Provide exactly one of message_id or run_id'], [500, 'No result'], [404, 'Not found'], [404, 'Source not found'],
  [404, 'Plan not found'], [404, 'Task not found'], [404, 'Goal not found'], [400, 'Invalid email or password'], [403, 'You do not have the required privileges'],
]
const DICTS = { ru, ar, de } as const
// names that stay in Latin letters inside translated text
const LATIN_OK = new Set(['Google', 'FDA', 'ANATOVA', 'OSCE', 'PubMed', 'email'])
const stray = (s: string) => (s.match(/[A-Za-z]{4,}/g) ?? []).filter((w) => !LATIN_OK.has(w))

afterEach(() => setErrorTranslator(null))

describe('server messages reach the learner in the interface language', () => {
  for (const [lang, d] of Object.entries(DICTS)) {
    it(`${lang}: no server message is shown in English`, () => {
      setErrorTranslator((k: Key, vars) => { let s = (d as Record<string, string>)[k] ?? (en as Record<string, string>)[k] ?? k; for (const [n, v] of Object.entries(vars ?? {})) s = s.replaceAll(`{${n}}`, String(v)); return s }, lang)
      // Russian and Arabic use another script, so a Latin word is a leftover; German shares the script, so there the message must simply have been replaced
      const bad = SERVER.map(([status, msg]) => [msg, errorMessage(new ApiError(status, msg))] as const).filter(([msg, out]) => (lang === 'de' ? out === msg : stray(out).length > 0))
      expect(bad).toEqual([])
    })
  }

  it('the specific refusals keep their meaning (not just a generic line)', () => {
    setErrorTranslator((k: Key) => (ru as Record<string, string>)[k] ?? k, 'ru')
    expect(errorMessage(new ApiError(409, 'Time is over for this session'))).toBe('Время этой сессии истекло.')
    expect(errorMessage(new ApiError(404, 'No questions match these filters'))).toBe('Нет вопросов, подходящих под эти фильтры.')
    expect(errorMessage(new ApiError(404, 'Something nobody wrote a translation for'))).toBe(ru['err.notFound'])  // unknown: still Russian, by kind of refusal
    expect(errorMessage(new ApiError(409, 'Another unknown conflict'))).toBe(ru['err.conflict'])
  })

  it('English readers keep the server’s own wording for what the list does not know', () => {
    setErrorTranslator((k: Key) => (en as Record<string, string>)[k] ?? k, 'en')
    expect(errorMessage(new ApiError(404, 'Lesson not found'))).toBe('Lesson not found')
    expect(errorMessage(new ApiError(409, 'Time is over for this session'))).toBe('Time is over for this session.')
  })
})
