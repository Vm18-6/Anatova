import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, errorMessage, setAccessToken, stream } from '../api/client'
import { Markdown } from '../components/Markdown'
import { QuestionCard } from '../components/Question'
import { Bar, Gate, pct } from '../components/ui'
import { ar, de, en, ru } from '../i18n/dictionary'
import { AuthProvider, UiProvider, useT } from '../state/app'
import type { Question } from '../api/types'

afterEach(() => { vi.restoreAllMocks(); setAccessToken(null); localStorage.clear() })

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

describe('i18n dictionaries', () => {
  it('every non-English key exists in English (no orphan translations)', () => {
    for (const [name, d] of Object.entries({ ar, ru, de })) {
      const orphans = Object.keys(d).filter((k) => !(k in en))
      expect(orphans, `${name} has keys missing from en`).toEqual([])
    }
  })
  it('translated strings keep the same {placeholders} as English', () => {
    const ph = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join(',')
    for (const [name, d] of Object.entries({ ar, ru, de })) {
      for (const [k, v] of Object.entries(d)) expect(ph(v as string), `${name}:${k}`).toBe(ph((en as Record<string, string>)[k]))
    }
  })
  it('all four languages cover the core navigation', () => {
    for (const d of [ar, ru, de]) for (const k of ['nav.dashboard', 'nav.tutor', 'nav.mcq', 'auth.login'] as const) expect(d[k]).toBeTruthy()
  })
  it('falls back to English for a missing key and interpolates variables', () => {
    localStorage.setItem('anatova-lang', 'de')
    function Probe() { const t = useT(); return <p>{t('dash.examIn', { days: 12, exam: 'USMLE' })}|{t('landing.f6d')}</p> }
    render(<UiProvider><Probe /></UiProvider>)
    expect(screen.getByText(/12/).textContent).toContain('USMLE')
  })
  it.each(['ar', 'de'])('falls back to English without overwriting a paused %s preference', (lang) => {
    localStorage.setItem('anatova-lang', lang)
    render(<UiProvider><span /></UiProvider>)
    expect(document.documentElement.dir).toBe('ltr')
    expect(document.documentElement.lang).toBe('en')
    expect(localStorage.getItem('anatova-lang')).toBe(lang)
  })
})

describe('Markdown citations', () => {
  it('turns [S#] markers into buttons that report the marker number', async () => {
    const onCite = vi.fn()
    render(<Markdown text={'Adrenaline is first line [S1]. Also see [S12].'} onCite={onCite} />)
    await userEvent.click(screen.getByRole('button', { name: 'source 12' }))
    expect(onCite).toHaveBeenCalledWith(12)
    expect(screen.getAllByRole('button')).toHaveLength(2)
  })
  it('never renders javascript: links from model output', () => {
    render(<Markdown text={'[click](javascript:alert(1)) and [ok](https://pubmed.ncbi.nlm.nih.gov/1/)'} />)
    const hrefs = screen.queryAllByRole('link').map((a) => a.getAttribute('href'))
    expect(hrefs.some((h) => h?.startsWith('javascript:'))).toBe(false)
    expect(hrefs).toContain('https://pubmed.ncbi.nlm.nih.gov/1/')
  })
  it('does not execute raw HTML in answers', () => {
    const { container } = render(<Markdown text={'hello <img src=x onerror=alert(1)> <script>alert(1)</script>'} />)
    expect(container.querySelector('img,script')).toBeNull()
  })
  it('external links open in a new tab safely', () => {
    render(<Markdown text="[guideline](https://example.org/g)" />)
    const a = screen.getByRole('link')
    expect(a).toHaveAttribute('target', '_blank')
    expect(a.getAttribute('rel')).toContain('noopener')
  })
})

describe('API client', () => {
  it('sends the bearer token and JSON body, and parses the response', async () => {
    setAccessToken('tok')
    const f = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ ok: 1 }))
    expect(await api.post('/x', { a: 1 })).toEqual({ ok: 1 })
    const [url, init] = f.mock.calls[0]
    expect(url).toBe('/api/x')
    expect((init!.headers as Record<string, string>).Authorization).toBe('Bearer tok')
    expect(init!.body).toBe('{"a":1}')
  })
  it('drops empty query params and encodes the rest', async () => {
    const f = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({}))
    await api.get('/q', { q: 'a b&c', empty: '', none: undefined, n: 0 })
    expect(f.mock.calls[0][0]).toBe('/api/q?q=a%20b%26c&n=0')
  })
  it('refreshes once on 401 and retries with the new token', async () => {
    setAccessToken('old')
    const f = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(json({ detail: 'expired' }, 401))
      .mockResolvedValueOnce(json({ access_token: 'new' }))
      .mockResolvedValueOnce(json({ ok: true }))
    expect(await api.get('/secure')).toEqual({ ok: true })
    expect(f.mock.calls[1][0]).toBe('/api/auth/refresh')
    expect((f.mock.calls[2][1]!.headers as Record<string, string>).Authorization).toBe('Bearer new')
  })
  it('surfaces structured errors (upgrade / quota) with a code', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ detail: { code: 'upgrade_required', message: 'Needs PRO' } }, 403))
    const err = (await api.get('/x').catch((e: unknown) => e)) as ApiError
    expect(err).toBeInstanceOf(ApiError)
    expect(err.code).toBe('upgrade_required')
    expect(errorMessage(err)).toBe('Needs PRO')
  })
  it('joins FastAPI validation errors and structured issues', () => {
    expect(errorMessage(new ApiError(422, [{ msg: 'field required' }, { msg: 'too short' }]))).toBe('field required too short')
    expect(errorMessage(new ApiError(422, { issues: ['stem too short', 'no correct answer'] }))).toBe('stem too short no correct answer')
  })
  it('parses server-sent events split across chunks', async () => {
    const enc = new TextEncoder()
    const body = new ReadableStream({ start(c) { c.enqueue(enc.encode('data: {"type":"token","text":"Hel')); c.enqueue(enc.encode('lo"}\n\ndata: {"type":"done"}\n\n')); c.close() } })
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(body, { status: 200 }))
    const events: unknown[] = []
    await stream('/chat/stream', { m: 1 }, (e) => events.push(e))
    expect(events).toEqual([{ type: 'token', text: 'Hello' }, { type: 'done' }])
  })
})

describe('UI components', () => {
  const q: Question = { id: 'q1', stem: 'Which drug?', options: [{ key: 'A', text: 'Alpha' }, { key: 'B', text: 'Beta' }], difficulty: 3, subject_id: null, topic_id: null, specialty: '', language: 'en', status: 'approved', origin: 'seed' }
  it('QuestionCard: selecting an option calls back; feedback marks the right answer', async () => {
    const onSelect = vi.fn()
    const { rerender } = render(<UiProvider><QuestionCard q={q} selected={null} onSelect={onSelect} /></UiProvider>)
    await userEvent.click(screen.getByRole('radio', { name: /Beta/ }))
    expect(onSelect).toHaveBeenCalledWith('B')
    rerender(<UiProvider><QuestionCard q={q} selected="B" onSelect={onSelect} feedback={{ correct: false, correct_key: 'A', explanation: 'Because alpha.' }} /></UiProvider>)
    expect(screen.getByText(/Because alpha/)).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /Alpha/ }).className).toContain('right')
    expect(screen.getByRole('radio', { name: /Beta/ }).className).toContain('wrong')
    expect(screen.getByRole('radio', { name: /Alpha/ })).toBeDisabled()
  })
  it('AI-generated questions are labelled and their review status is disclosed', () => {
    render(<UiProvider><QuestionCard q={{ ...q, origin: 'ai', status: 'validated' }} selected={null} onSelect={() => undefined} /></UiProvider>)
    expect(screen.getByText('AI')).toBeInTheDocument()
    expect(screen.getByText(/visible to you only/)).toBeInTheDocument()
  })
  it('Bar clamps values and exposes progressbar semantics', () => {
    render(<Bar value={1.7} />)
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '100')
  })
  it('pct formats ratios and missing values', () => { expect(pct(0.756)).toBe('76%'); expect(pct(null)).toBe('-') })
  it('Gate shows an upgrade prompt when the entitlement is missing', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({}, 401))
    render(<MemoryRouter><UiProvider><AuthProvider><Gate feature="cases" plan="PREMIUM" label="Clinical cases"><p>secret</p></Gate></AuthProvider></UiProvider></MemoryRouter>)
    expect(await screen.findByText(/part of PREMIUM/)).toBeInTheDocument()
    expect(screen.queryByText('secret')).toBeNull()
    fireEvent.click(screen.getByRole('link', { name: 'Upgrade' }))
  })
})

describe('multilingual sources and provenance', () => {
  const src = { id: 's1', title: 'S3-Leitlinie Appendizitis', source_type: 'guideline', evidence_label: 'Guideline / consensus', evidence_rank: 7, authority_tier: 1, authority_score: 1, publisher: 'AWMF', journal: '', authors: [], published_date: '2023', url: 'https://register.awmf.org/x', doi: '', pmid: '', origin: 'import', is_trusted: true, marker: 1, language: 'de', source_kind: 'guideline_body', country: 'DE', retrieved_at: '2026-09-25T10:00:00Z', updated_date: '2024-01-01', citation_id: 'c1' }
  it('shows the source language, publisher type and dates, and resolves provenance on demand', async () => {
    const chain = { answer: { kind: 'message', id: 'm1', sentences: ['Die Therapie ist operativ [S1].'] }, citation: { id: 'c1', marker: 1, quote: '', relevance: 0.9, cited_in_text: true, validated: true }, passage: { chunk_id: 'k1', ordinal: 0, section: 'Therapie', text: 'Appendektomie ist Standard.' }, document: { id: 'd1', title: 'S3-Leitlinie', filename: '', language: 'de', char_count: 1200, text_hash: 'abcdef1234567890', ingested_at: '2026-09-25' }, source: { ...src, links: { original: 'https://register.awmf.org/x', pubmed: '', doi: '', pmc: '' } } }
    const f = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(chain))
    const { SourceCard } = await import('../components/Sources')
    render(<UiProvider><SourceCard s={src} prov={{ messageId: 'm1' }} open /></UiProvider>)
    expect(screen.getByText('Deutsch')).toBeInTheDocument()
    expect(screen.getByText(/Publisher type: guideline body/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Provenance' }))
    expect(await screen.findByText(/Appendektomie ist Standard/)).toBeInTheDocument()
    expect(screen.getByText(/Die Therapie ist operativ/)).toBeInTheDocument()
    expect(f.mock.calls[0][0]).toBe('/api/provenance/c1')
  })
  it('does not show a language badge for English sources', async () => {
    const { SourceCard } = await import('../components/Sources')
    render(<UiProvider><SourceCard s={{ ...src, language: 'en' }} /></UiProvider>)
    expect(screen.queryByText('English')).toBeNull()
  })
})
