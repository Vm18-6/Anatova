import type { Lang } from '../api/types'

// Publishing allowlist. Keep in step with backend/app/core/languages.py.
// The language dictionaries, admin tools and translations stay in place.
const configured = String(import.meta.env.VITE_LEARNER_LANGUAGES ?? 'en,ru,ar').toLowerCase().split(',').map((l) => l.trim())
export const ACTIVE_LANGUAGES: readonly Lang[] = (['en', 'ru', 'ar', 'de'] as const).filter((l) => l === 'en' || configured.includes(l))
export const isActiveLanguage = (value: string | null): value is Lang => ACTIVE_LANGUAGES.some((l) => l === value)
export const activeLanguage = (value: string | null): Lang => isActiveLanguage(value) ? value : 'en'

// Question pools and exam lists stay on the English bank for Arabic readers. The server still translates what it returns (X-Content-Language).
export const studyLanguage = (lang: Lang): Lang => lang === 'ar' ? 'en' : lang
