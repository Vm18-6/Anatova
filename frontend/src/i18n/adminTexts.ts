// Texts of the admin console, keyed by their English wording: ta('Cancel'). The translations (العربية, Русский, Deutsch) live in adminTable.ts.
// A text without an entry is shown in English, so a new admin screen can never break; src/test/i18n.test.ts fails if a ta('...') text has no entry.
import type { Lang } from '../api/types'
import { ADMIN_TABLE } from './adminTable'

let current: Lang = 'en'
/** Called by the UI provider on every render: the admin pages remount when the language changes, so they always read the current one. */
export const setTextLang = (l: Lang) => { current = l }

const INDEX = { ar: 0, ru: 1, de: 2 } as const

export function ta(text: string, vars?: Record<string, string | number>): string {
  const lang = current
  const row = lang === 'en' ? undefined : ADMIN_TABLE[text]
  let s = row && lang !== 'en' ? row[INDEX[lang]] : text
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, String(v))
  return s
}
