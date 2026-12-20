import { ACTIVE_LANGUAGES } from '../i18n/active'
import type { AnswerDepth, AnswerFormat, AnswerMode, Lang } from '../api/types'

export const ANSWER_MODES: AnswerMode[] = ['auto', 'disease', 'pharmacology', 'clinical_case', 'emergency', 'oral_exam', 'osce', 'lab_interpretation', 'evidence_based_medicine', 'mind_map', 'active_recall']
export const DEPTHS: AnswerDepth[] = ['quick', 'exam', 'deep']
export const FORMATS: AnswerFormat[] = ['balanced', 'visual', 'concise', 'detailed', 'clinical']

export const LANGS = ACTIVE_LANGUAGES
export const LANG_NAMES: Record<Lang, string> = { en: 'English', ar: 'العربية', ru: 'Русский', de: 'Deutsch' }

/** The backend reports the resolved intent; the selector speaks in mode ids. */
export const INTENT_TO_MODE: Record<string, AnswerMode> = {
  disease_explanation: 'disease', pharmacology: 'pharmacology', clinical_case: 'clinical_case', emergency: 'emergency', oral_exam: 'oral_exam', osce: 'osce',
  lab_interpretation: 'lab_interpretation', evidence_based_medicine: 'evidence_based_medicine', mind_map: 'mind_map', active_recall: 'active_recall',
}

/** The language a question is written in when its script says so (Arabic or Cyrillic letters); null when it cannot tell (Latin script is English or German). */
export const detectScriptLang = (text: string): Lang | null => {
  const ar = (text.match(/[\u0600-\u06FF]/g) ?? []).length
  const ru = (text.match(/[\u0400-\u04FF]/g) ?? []).length
  if (ar >= 4 && ar >= ru) return 'ar'
  if (ru >= 4) return 'ru'
  return null
}

export interface AnswerPrefs { mode: AnswerMode; depth: AnswerDepth | ''; lang: Lang | ''; format: AnswerFormat | '' }
export const DEFAULT_PREFS: AnswerPrefs = { mode: 'auto', depth: '', lang: '', format: '' }
const STORE = 'anatova.answerPrefs'

const pick = <T extends string>(v: unknown, allowed: readonly T[], fallback: T): T => (typeof v === 'string' && (allowed as readonly string[]).includes(v) ? (v as T) : fallback)

/** Remembered per browser only (a convenience); a storage failure just means the defaults are used. */
export function loadPrefs(): AnswerPrefs {
  try {
    const raw = JSON.parse(localStorage.getItem(STORE) ?? '{}') as Record<string, unknown>
    return { mode: pick(raw.mode, ANSWER_MODES, 'auto'), depth: pick(raw.depth, ['', ...DEPTHS] as const, ''), lang: pick(raw.lang, ['', ...LANGS] as const, ''), format: pick(raw.format, ['', ...FORMATS] as const, '') }
  } catch { return DEFAULT_PREFS }
}
export function savePrefs(p: AnswerPrefs) { try { localStorage.setItem(STORE, JSON.stringify(p)) } catch { /* storage may be unavailable */ } }

/** Request fields: only what the user explicitly chose. Auto/default are omitted so the server classifies and applies saved profile preferences. */
export function prefsBody(p: AnswerPrefs): Record<string, string> {
  const b: Record<string, string> = {}
  if (p.mode !== 'auto') b.mode = p.mode
  if (p.depth) b.depth = p.depth
  if (p.lang) b.language = p.lang
  if (p.format) b.learning_format = p.format
  return b
}
