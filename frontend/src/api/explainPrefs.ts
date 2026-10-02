// The learner's explanation preferences: stored in the profile (learning_style column + preferences JSON) and applied by the server to every answer.
import type { Key } from '../i18n/dictionary'
import type { Profile } from './types'

export const DEPTH_CHOICES = ['', 'quick', 'exam', 'deep'] as const
export const STYLE_CHOICES = ['balanced', 'visual', 'concise', 'detailed', 'clinical'] as const
export const TONE_CHOICES = ['', 'friendly', 'professional', 'socratic'] as const
export const TOGGLES = ['analogies', 'mnemonics', 'clinical_examples', 'check_understanding'] as const

export interface ExplainValue {
  learning_style: (typeof STYLE_CHOICES)[number]
  answer_depth: (typeof DEPTH_CHOICES)[number]
  tone: (typeof TONE_CHOICES)[number]
  analogies: boolean; mnemonics: boolean; clinical_examples: boolean; check_understanding: boolean
}

export const EXPLAIN_DEFAULT: ExplainValue = { learning_style: 'balanced', answer_depth: '', tone: '', analogies: false, mnemonics: false, clinical_examples: false, check_understanding: false }

const pick = <T extends string>(allowed: readonly T[], v: unknown, fallback: T): T => (allowed.includes(v as T) ? (v as T) : fallback)

export function explainFromProfile(p: Pick<Profile, 'learning_style' | 'preferences'>): ExplainValue {
  const x = p.preferences ?? {}
  return {
    learning_style: pick(STYLE_CHOICES, p.learning_style, 'balanced'), answer_depth: pick(DEPTH_CHOICES, x.answer_depth, ''), tone: pick(TONE_CHOICES, x.tone, ''),
    analogies: x.analogies === true, mnemonics: x.mnemonics === true, clinical_examples: x.clinical_examples === true, check_understanding: x.check_understanding === true,
  }
}

/** Body fragment for PUT /profile. An empty depth/tone is sent as null so the server clears the saved choice. */
export function explainToBody(v: ExplainValue) {
  return {
    learning_style: v.learning_style,
    preferences: { answer_depth: v.answer_depth || null, tone: v.tone || null, analogies: v.analogies, mnemonics: v.mnemonics, clinical_examples: v.clinical_examples, check_understanding: v.check_understanding },
  }
}

export const explainIsSet = (v: ExplainValue) => v.answer_depth !== '' || v.tone !== '' || v.learning_style !== 'balanced' || TOGGLES.some((k) => v[k])

/** Share of the profile the learner has filled in, and the labels of what is still empty. */
export function completeness(p: Profile, ex: ExplainValue): { pct: number; missing: Key[] } {
  const checks: [Key, boolean][] = [
    ['auth.fullName', !!p.full_name.trim()], ['profile.specialty', !!p.specialty.trim()], ['profile.university', !!p.university.trim()], ['profile.country', !!p.country.trim()],
    ['plan.exam', !!p.target_exam.trim()], ['plan.date', !!p.exam_date], ['profile.tab.learning', explainIsSet(ex)],
  ]
  return { pct: Math.round((checks.filter(([, ok]) => ok).length / checks.length) * 100), missing: checks.filter(([, ok]) => !ok).map(([k]) => k) }
}
