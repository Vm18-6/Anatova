import { describe, expect, it } from 'vitest'
import { ar, de, en, ru } from '../i18n/dictionary'
import { MODE_EXAMPLES, EXAMPLES } from '../i18n/examples'
import { labelFor } from '../i18n/labels'

const dicts = { ar, ru, de } as const
const entries = (d: Record<string, string | undefined>) => Object.entries(d) as [string, string][]

// Words that stay in Latin letters in Russian/Arabic text: product and organisation names, standards, units.
const KEEP = ['ANATOVA', 'PubMed', 'Europe', 'PMC', 'FDA', 'USMLE', 'OSCE', 'Google', 'DOI', 'PMID', 'RTL', 'CURB', 'PSI', 'Tier', 'MCQ', 'MCQs', 'IMPP', 'DE', 'EN', 'RU', 'AR', 'ABCDE', 'SGLT', 'ACE', 'HIV', 'Hb', 'MCV', 'ng', 'mL', 'fL', 'dL', 'Pseudomonas', 'Hammerexamen', 'Physikum', 'PRO', 'FREE', 'PREMIUM', 'Free', 'Pro', 'Premium', 'AI', 'Admin', 'ECG', 'HMG', 'CoA', 'SABA', 'NSAID', 'Telegram', 'WhatsApp', 'Email', 'email', 'PDF', 'Ärztliche', 'Prüfung', 'M1', 'M2', 'RCT', 'CT', 'g', 'dl']
const latinWords = (s: string) => (s.replace(/\{[a-zA-Z]+\}/g, ' ').match(/[A-Za-z][A-Za-z-]{2,}/g) ?? []).filter((w) => !KEEP.includes(w))

describe('interface dictionaries', () => {
  it('every English key exists in Arabic, Russian and German', () => {
    for (const [lang, d] of Object.entries(dicts)) {
      const missing = Object.keys(en).filter((k) => k !== 'app.name' && !(k in d))  // the brand name is the same in every language
      expect(missing, `${lang} is missing ${missing.length} keys`).toEqual([])
    }
  })

  it('no placeholder is lost in translation', () => {
    for (const [lang, d] of Object.entries(dicts)) {
      for (const [k, v] of entries(d)) {
        const want = ((en as Record<string, string>)[k] ?? '').match(/\{[a-zA-Z]+\}/g)?.sort().join() ?? ''
        const got = v.match(/\{[a-zA-Z]+\}/g)?.sort().join() ?? ''
        expect(got, `${lang}.${k}`).toBe(want)
      }
    }
  })

  it('Russian shows no Arabic and no stray English words', () => {
    const bad = entries(ru).flatMap(([k, v]) => [/[؀-ۿ]/.test(v) ? `${k}: Arabic` : '', ...latinWords(v).map((w) => `${k}: "${w}"`)]).filter(Boolean)
    expect(bad).toEqual([])
  })

  it('Arabic shows no Cyrillic and no stray English words', () => {
    const bad = entries(ar).flatMap(([k, v]) => [/[Ѐ-ӿ]/.test(v) ? `${k}: Cyrillic` : '', ...latinWords(v).map((w) => `${k}: "${w}"`)]).filter(Boolean)
    expect(bad).toEqual([])
  })

  it('German shows no Arabic or Cyrillic', () => {
    const bad = entries(de).filter(([, v]) => /[؀-ۿЀ-ӿ]/.test(v)).map(([k]) => k)
    expect(bad).toEqual([])
  })

  it('English shows no Arabic or Cyrillic', () => {
    expect(entries(en as Record<string, string>).filter(([, v]) => /[؀-ۿЀ-ӿ]/.test(v)).map(([k]) => k)).toEqual([])
  })
})

describe('tutor examples and content labels', () => {
  it('starter questions are written in their own language', () => {
    for (const q of EXAMPLES.ru) expect(q).toMatch(/[Ѐ-ӿ]/)
    for (const q of EXAMPLES.ar) expect(q).toMatch(/[؀-ۿ]/)
    for (const q of EXAMPLES.de.concat(EXAMPLES.en)) expect(q).not.toMatch(/[؀-ۿЀ-ӿ]/)
    expect(EXAMPLES.ru.some((q) => /[؀-ۿ]/.test(q))).toBe(false)
  })

  it('every mode has examples in every language', () => {
    for (const mode of Object.keys(MODE_EXAMPLES.en)) for (const lang of ['ar', 'ru', 'de'] as const) expect(MODE_EXAMPLES[lang][mode as keyof typeof MODE_EXAMPLES.en]?.length, `${lang}/${mode}`).toBeGreaterThan(0)
    for (const q of Object.values(MODE_EXAMPLES.ru).flat()) expect(q).not.toMatch(/[؀-ۿ]/)
  })

  it('built-in content titles are translated and unknown text is untouched', () => {
    expect(labelFor('Heart failure', 'ru')).toBe('Сердечная недостаточность')
    expect(labelFor('Cardiology', 'ar')).toBe('أمراض القلب')
    expect(labelFor('amlodipine', 'de')).toBe('Amlodipin')
    expect(labelFor('Heart failure', 'en')).toBe('Heart failure')
    expect(labelFor('A teacher-made station', 'ru')).toBe('A teacher-made station')
  })
})
