import { describe, expect, it } from 'vitest'
import { ADMIN_TABLE } from '../i18n/adminTable'
import { setTextLang, ta } from '../i18n/adminTexts'
import { ar, de, en, ru } from '../i18n/dictionary'
import { MODE_EXAMPLES, EXAMPLES } from '../i18n/examples'
import { labelFor } from '../i18n/labels'

const dicts = { ar, ru, de } as const
const entries = (d: Record<string, string | undefined>) => Object.entries(d) as [string, string][]

// Words that stay in Latin letters in Russian/Arabic text: product and organisation names, standards, units.
const KEEP = ['ANATOVA', 'JSON', 'PubMed', 'NIDDK', 'Europe', 'PMC', 'FDA', 'USMLE', 'OSCE', 'Google', 'DOI', 'PMID', 'RTL', 'CURB', 'PSI', 'Tier', 'MCQ', 'MCQs', 'IMPP', 'DE', 'EN', 'RU', 'AR', 'ABCDE', 'SGLT', 'ACE', 'HIV', 'Hb', 'MCV', 'ng', 'mL', 'fL', 'dL', 'Pseudomonas', 'Hammerexamen', 'Physikum', 'PRO', 'FREE', 'PREMIUM', 'Free', 'Pro', 'Premium', 'AI', 'Admin', 'ECG', 'HMG', 'CoA', 'SABA', 'NSAID', 'Telegram', 'Anki', 'WhatsApp', 'Email', 'email', 'PDF', 'Ärztliche', 'Prüfung', 'M1', 'M2', 'RCT', 'CT', 'g', 'dl']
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

describe('admin console texts', () => {
  const files = import.meta.glob('../pages/Admin*.tsx', { query: '?raw', import: 'default', eager: true }) as Record<string, string>
  const source = Object.values(files).join('\n')
  const used = [...new Set([...source.matchAll(/\bta\('((?:[^'\\]|\\.)*)'/g)].map((m) => m[1].replace(/\\'/g, "'")))]
  const NAMES = new Set(['Email', 'URL', 'PRO', 'PREMIUM', 'pubmed', 'europepmc', 'openalex', 'who_iris'])  // identifiers that stay as they are

  it('every text of the admin pages has an Arabic, Russian and German translation', () => {
    const missing = used.filter((t) => !NAMES.has(t) && !(t in ADMIN_TABLE))
    expect(missing).toEqual([])
    expect(used.length).toBeGreaterThan(200)
  })

  it('translations keep the placeholders and use the right script', () => {
    const ph = (s: string) => (s.match(/\{[a-zA-Z]+\}/g) ?? []).sort().join()
    const bad: string[] = []
    for (const [en, [ar, ru, de]] of Object.entries(ADMIN_TABLE)) {
      for (const tr of [ar, ru, de]) if (ph(tr) !== ph(en)) bad.push(`placeholder: ${en}`)
      if (/[\u0400-\u04FF]/.test(ar) || /[\u0400-\u04FF]/.test(de)) bad.push(`cyrillic outside ru: ${en}`)
      if (/[\u0600-\u06FF]/.test(ru) || /[\u0600-\u06FF]/.test(de)) bad.push(`arabic outside ar: ${en}`)
      if (/[A-Za-z]{4,}/.test(en.replace(/\{[a-zA-Z]+\}|[A-Z][A-Z0-9_]{3,}/g, '')) && !/[\u0400-\u04FF]/.test(ru)) bad.push(`ru not translated: ${en}`)
    }
    expect(bad).toEqual([])
  })

  it('ta() translates by language, fills placeholders and falls back to English', () => {
    setTextLang('ru')
    expect(ta('Cancel')).toBe(ADMIN_TABLE['Cancel'][1])
    expect(ta('{n} session(s) revoked', { n: 3 })).toContain('3')
    expect(ta('A text that has no entry')).toBe('A text that has no entry')
    setTextLang('en')
    expect(ta('Cancel')).toBe('Cancel')
    setTextLang('de')
    expect(ta('Cancel')).toBe(ADMIN_TABLE['Cancel'][2])
    setTextLang('en')
  })
})

it('localizes the postpartum OSCE specialty badge without changing the English label', () => {
  expect(labelFor('Obstetrics and gynaecology', 'ru')).toBe('Акушерство и гинекология')
  expect(labelFor('Obstetrics and gynaecology', 'en')).toBe('Obstetrics and gynaecology')
})
