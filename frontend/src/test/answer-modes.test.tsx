import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DEFAULT_PREFS, INTENT_TO_MODE, loadPrefs, prefsBody, savePrefs } from '../api/answerPrefs'
import { Markdown } from '../components/Markdown'
import Tutor from '../pages/Tutor'
import { AuthProvider, UiProvider } from '../state/app'
import { ToastProvider } from '../components/ui'

beforeEach(() => { localStorage.clear(); Element.prototype.scrollIntoView = vi.fn() })
afterEach(() => { vi.restoreAllMocks(); localStorage.clear() })

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const ME = { id: 'u1', email: 'a@b.c', role: 'student', profile: { language: 'en', theme: 'light' }, entitlements: { plan: 'PREMIUM', features: ['chat', 'chat_history'], planned: [], quotas: {} } }
const sse = (...events: unknown[]) => new Response(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(''), { status: 200, headers: { 'Content-Type': 'text/event-stream' } })

function done(intent: string, content = 'Answer text') {
  return { type: 'done', conversation_id: 'c1', message: { id: 'm1', conversation_id: 'c1', role: 'assistant', content, provider: 'p', model: 'fake', created_at: new Date().toISOString(), citations: [], meta: { source_verified: true, answer: { requested_mode: 'auto', intent, prompt_version: 'v' } } } }
}

function setup(chat: (body: Record<string, unknown>) => Response) {
  const bodies: Record<string, unknown>[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    if (url.includes('/auth/refresh')) return json({ access_token: 't' })
    if (url.includes('/auth/me')) return json(ME)
    if (url.includes('/chat/stream')) { const b = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>; bodies.push(b); return chat(b) }
    return json({ detail: 'not mocked' }, 404)
  })
  const utils = render(<MemoryRouter initialEntries={['/tutor']}><UiProvider><AuthProvider><ToastProvider><Tutor /></ToastProvider></AuthProvider></UiProvider></MemoryRouter>)
  return { bodies, ...utils }
}

const ask = async (text: string) => {
  await userEvent.type(await screen.findByPlaceholderText('Ask a medical question...'), text)
  await userEvent.click(screen.getByRole('button', { name: /send/i }))
}

describe('answer preferences helpers', () => {
  it('sends only what the user explicitly chose (auto/default are omitted)', () => {
    expect(prefsBody(DEFAULT_PREFS)).toEqual({})
    expect(prefsBody({ mode: 'pharmacology', depth: 'quick', lang: 'ru', format: 'visual' })).toEqual({ mode: 'pharmacology', depth: 'quick', language: 'ru', learning_format: 'visual' })
  })
  it('persists choices and ignores corrupt or hostile stored values', () => {
    savePrefs({ mode: 'osce', depth: 'deep', lang: 'ru', format: '' })
    expect(loadPrefs()).toEqual({ mode: 'osce', depth: 'deep', lang: 'ru', format: '' })
    localStorage.setItem('anatova.answerPrefs', JSON.stringify({ mode: '<script>', depth: 'infinite', lang: 'xx', format: 5 }))
    expect(loadPrefs()).toEqual(DEFAULT_PREFS)
    localStorage.setItem('anatova.answerPrefs', '{not json')
    expect(loadPrefs()).toEqual(DEFAULT_PREFS)
  })
  it('maps every backend intent that has a template to a selector mode', () => {
    expect(Object.keys(INTENT_TO_MODE)).toHaveLength(10)
  })
})

describe('answer mode selector in the chat', () => {
  it('offers Auto plus all ten answer modes, depths, languages and formats', async () => {
    setup(() => sse(done('general_medical_question')))
    const mode = await screen.findByRole('combobox', { name: 'Answer mode' })
    const labels = within(mode).getAllByRole('option').map((o) => o.textContent)
    expect(labels).toEqual(['Auto', 'Disease', 'Pharmacology', 'Clinical case', 'Emergency', 'Oral exam', 'OSCE', 'Lab interpretation', 'Evidence-based medicine', 'Mind map', 'Active recall'])
    expect(within(screen.getByRole('combobox', { name: 'Depth' })).getAllByRole('option')).toHaveLength(4)
    expect(within(screen.getByRole('combobox', { name: 'Answer language' })).getAllByRole('option')).toHaveLength(4)
    expect(within(screen.getByRole('combobox', { name: 'Format' })).getAllByRole('option')).toHaveLength(6)
  })

  it('Auto mode sends no mode so the server classifies the question', async () => {
    const { bodies } = setup(() => sse({ type: 'meta', conversation_id: 'c1' }, done('disease_explanation')))
    await ask('Explain heart failure')
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toMatchObject({ message: 'Explain heart failure' })
    expect(bodies[0]).not.toHaveProperty('mode')
    expect(bodies[0]).not.toHaveProperty('depth')
  })

  it('an explicit mode, depth, language and format are sent with the request and remembered', async () => {
    const { bodies, unmount } = setup(() => sse({ type: 'meta', conversation_id: 'c1' }, done('pharmacology')))
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Answer mode' }), 'pharmacology')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Depth' }), 'quick')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Answer language' }), 'ru')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Format' }), 'visual')
    await ask('amiodarone')
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toMatchObject({ message: 'amiodarone', mode: 'pharmacology', depth: 'quick', language: 'ru', learning_format: 'visual' })
    unmount()
    setup(() => sse(done('pharmacology')))
    expect(await screen.findByRole('combobox', { name: 'Answer mode' })).toHaveValue('pharmacology')  // choice survives a reload
  })

  it('shows the mode the answer was produced in', async () => {
    setup(() => sse({ type: 'meta', conversation_id: 'c1' }, { type: 'answer_plan', answer: { intent: 'mind_map' } }, done('mind_map', '- Heart failure\n  - Causes')))
    await ask('Make a mind map of heart failure')
    expect(await screen.findByText('Mind map', { selector: '.badge' })).toBeInTheDocument()
  })

  it('shows an API error with a Retry that re-sends the same question', async () => {
    let n = 0
    const { bodies } = setup(() => (++n === 1 ? json({ detail: { message: 'Model overloaded' } }, 503) : sse({ type: 'meta', conversation_id: 'c1' }, done('general_medical_question'))))
    await ask('hello doctor')
    expect(await screen.findByText(/Model overloaded/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(bodies).toHaveLength(2))
    expect(bodies[1]).toMatchObject({ message: 'hello doctor' })
    await waitFor(() => expect(screen.queryByText(/Model overloaded/)).toBeNull())
  })

  it('mode-specific example prompts replace the generic ones', async () => {
    setup(() => sse(done('x')))
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Answer mode' }), 'lab_interpretation')
    expect(await screen.findByRole('button', { name: /Hb 9\.1 g\/dL/ })).toBeInTheDocument()
  })
})

describe('answer rendering', () => {
  it('renders Markdown tables and turns [S#] markers into clickable citation chips', async () => {
    const onCite = vi.fn()
    render(<Markdown text={'| Drug | Class |\n|---|---|\n| Metformin | Biguanide |\n\nFirst-line therapy [S2].'} onCite={onCite} />)
    expect(screen.getByRole('table')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Drug' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: 'Biguanide' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'source 2' }))
    expect(onCite).toHaveBeenCalledWith(2)
  })
  it('never renders raw HTML from a model answer', () => {
    render(<Markdown text={'ok <img src=x onerror=alert(1)> <script>alert(1)</script>'} />)
    expect(document.querySelector('img')).toBeNull()
    expect(document.querySelector('script')).toBeNull()
  })
})
