import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetGoogleCache } from '../api/google'
import { ToastProvider } from '../components/ui'
import Lessons from '../pages/Lessons'
import { AuthProvider, UiProvider } from '../state/app'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const SOURCE = { title: 'Клинические рекомендации «ОКС без подъема ST» (2024)', url: 'https://example.org/kr', registry: 'https://cr.minzdrav.gov.ru/', year: 2024 }
const LESSON = {
  slug: 'nste-acs', title: 'NSTE-ACS', summary: 'Sort by risk and time the angiography.', minutes: 15, source: SOURCE,
  claims: {
    ecg: { text: 'Record a 12-lead ECG within 10 minutes of first contact.', quote: 'В течение 10 мин от начала первичного медицинского контакта', class: 'ЕОК IB (УУР C , УДД 4)' },
    risk: { text: 'Refractory pain means angiography in the first 2 hours.', quote: 'первые 2 часа' },
  },
  steps: [
    { id: 's1', title: '1. First ECG', kind: 'text', figure: { image_url: 'https://upload.wikimedia.org/x.jpg', alt: 'An example ECG', caption: 'Example ECG with ST depression.', credit: 'EKG World Encyclopedia', license: 'CC BY-SA 3.0', license_url: 'https://creativecommons.org/licenses/by-sa/3.0', page_url: 'https://commons.wikimedia.org/wiki/File:X.jpg' }, body: ['The ECG is recorded where the patient is first seen.'], cite: ['ecg'], checks: [{ id: 'q1', stem: 'Within how long is the ECG recorded?', options: [{ key: 'A', text: '10 minutes' }, { key: 'B', text: '2 hours' }], claim: 'ecg' }] },
    { id: 's2', title: '2. Risk', kind: 'algorithm', body: ['Walk the tree.'], cite: [], checks: [], algorithm: { start: 'n1', nodes: {
      n1: { q: 'Any very-high-risk criterion?', options: [{ label: 'Yes', next: 'r1' }, { label: 'No', next: 'r2' }] },
      r1: { result: 'Immediate invasive strategy.', claim: 'risk' }, r2: { result: 'Selective strategy.', claim: 'risk' } } } },
  ],
}

function setup(route: string, { empty = false, fail = false, features = [] as string[], sourcesFixture = LESSON } = {}) {
  const calls: { method: string; path: string; body: Record<string, unknown> }[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = new URL(String(input), 'http://x').pathname.replace(/^\/api/, '')
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {}
    calls.push({ method: init?.method ?? 'GET', path, body })
    if (path === '/auth/refresh') return json({ access_token: 't' })
    if (path === '/auth/me') return json({ id: 'u1', email: 'a@b.co', role: 'student', profile: { language: 'en', theme: 'light', preferences: {} }, auth: { has_password: true, google_linked: false, email_verified: true }, entitlements: { plan: features.length ? 'PREMIUM' : 'FREE', features, planned: [], quotas: {} } })
    if (path === '/lessons') return fail ? json({ detail: 'Unavailable' }, 500) : json({ items: empty ? [] : [{ slug: 'nste-acs', title: LESSON.title, summary: LESSON.summary, specialty: 'cardiology', minutes: 15, steps: 2, checks: 1, source: SOURCE }] })
    if (path === '/lessons/nste-acs') return json(sourcesFixture)
    if (path === '/lessons/nste-acs/check') return json({ check_id: 'q1', correct: body.choice === 'A', correct_key: 'A', explanation: 'The recommendation says 10 minutes.', claim: 'ecg' })
    return json({ detail: 'not mocked' }, 404)
  })
  render(
    <MemoryRouter initialEntries={[route]}><UiProvider><AuthProvider><ToastProvider>
      <Routes><Route path="/lessons" element={<Lessons />} /><Route path="/lessons/:slug" element={<Lessons />} /></Routes>
    </ToastProvider></AuthProvider></UiProvider></MemoryRouter>,
  )
  return calls
}

beforeEach(() => { localStorage.clear(); resetGoogleCache() })
afterEach(() => { vi.restoreAllMocks(); localStorage.clear() })

describe('interactive lessons', () => {
  it('lists the lessons with their source and the not-yet-reviewed notice', async () => {
    setup('/lessons')
    expect(await screen.findByRole('heading', { name: 'NSTE-ACS' })).toBeInTheDocument()
    expect(screen.getByText(/A physician has not reviewed it yet/)).toBeInTheDocument()
    expect(screen.getByText(/Клинические рекомендации/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /NSTE-ACS/ })).toHaveAttribute('href', '/lessons/nste-acs')
  })

  it('points learners to active practice when there are no published lessons', async () => {
    setup('/lessons', { empty: true, features: ['cases', 'question_bank'] })
    expect(await screen.findByText('Coming soon')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Clinical Cases' })).toHaveAttribute('href', '/cases')
    expect(screen.getByRole('link', { name: 'MCQ practice' })).toHaveAttribute('href', '/mcq')
  })

  it('offers the public question if the learner has neither practice feature', async () => {
    setup('/lessons', { empty: true })
    expect(await screen.findByRole('link', { name: 'Try a sample question' })).toHaveAttribute('href', '/preview')
    expect(screen.queryByRole('link', { name: 'Clinical Cases' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'MCQ practice' })).not.toBeInTheDocument()
  })

  it('does not confuse a loading failure with an empty catalog', async () => {
    setup('/lessons', { fail: true })
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.queryByText('Coming soon')).not.toBeInTheDocument()
  })

  it('shows the official wording behind a statement, with its class and a link to the document', async () => {
    setup('/lessons/nste-acs')
    expect(await screen.findByText('Record a 12-lead ECG within 10 minutes of first contact.')).toBeInTheDocument()
    const quote = screen.getByText('В течение 10 мин от начала первичного медицинского контакта')
    expect(quote.closest('blockquote')).toHaveAttribute('lang', 'ru')
    expect(screen.getByText('ESC I-B')).toHaveAttribute('title', 'ЕОК IB (УУР C , УДД 4)')
    expect(screen.getAllByRole('link', { name: /Open the document/ })[0]).toHaveAttribute('href', 'https://example.org/kr')
  })

  it('lists each used guideline once and shows the exact section on the corresponding claim', async () => {
    const uk = { title: 'NICE test guideline', url: 'https://www.nice.org.uk/guidance/ng123', language: 'en' }
    const mixed = { ...LESSON,
      sources: { ecg: { ...uk, section: '1.1: initial ECG' }, risk: { ...uk, url: uk.url + '/risk', section: '1.2: risks' } },
      claims: { ...LESSON.claims,
        ecg: { ...LESSON.claims.ecg, source_id: 'ecg', quote: 'Within 10 minutes of first medical contact' },
        secondUk: { ...LESSON.claims.risk, source_id: 'risk' },
      },
    }
    setup('/lessons/nste-acs', { sourcesFixture: mixed })
    const summary = (await screen.findByText('Guideline sources:', { exact: false })).closest('p')!
    expect(within(summary).getAllByRole('link')).toHaveLength(2)
    expect(within(summary).getByRole('link', { name: 'NICE test guideline' })).toHaveAttribute('href', uk.url)
    expect(within(summary).getByRole('link', { name: SOURCE.title })).toHaveAttribute('href', SOURCE.url)
    expect(screen.getByText('1.1: initial ECG')).toBeInTheDocument()
    expect(screen.getByText('Within 10 minutes of first medical contact').closest('blockquote')).toHaveAttribute('lang', 'en')
  })

  it('an illustration always carries its author, licence and source page', async () => {
    setup('/lessons/nste-acs')
    const img = await screen.findByRole('img', { name: 'An example ECG' })
    expect(img).toHaveAttribute('src', 'https://upload.wikimedia.org/x.jpg')
    expect(img).toHaveAttribute('referrerpolicy', 'no-referrer')
    expect(screen.getByText(/EKG World Encyclopedia/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'CC BY-SA 3.0' })).toHaveAttribute('href', 'https://creativecommons.org/licenses/by-sa/3.0')
    expect(screen.getByRole('link', { name: 'Wikimedia Commons' })).toHaveAttribute('href', 'https://commons.wikimedia.org/wiki/File:X.jpg')
  })

  it('a checkpoint asks the server, shows the verdict with the reason and the official wording, and counts the score', async () => {
    const calls = setup('/lessons/nste-acs')
    await userEvent.click(await screen.findByRole('button', { name: /B\s+2 hours/ }))
    expect(await screen.findByText('Not quite.')).toBeInTheDocument()
    expect(screen.getByText(/The recommendation says 10 minutes/)).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/lessons/nste-acs/check')!.body).toEqual({ check_id: 'q1', choice: 'B' })
    expect(screen.getByRole('button', { name: /A\s+10 minutes/ })).toHaveClass('right')
    expect(screen.getByRole('button', { name: /B\s+2 hours/ })).toHaveClass('wrong')
    expect(screen.getByText('Correct answers: 0 / 1')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /A\s+10 minutes/ }))  // answers are final: no second try inside the step
    expect(calls.filter((c) => c.path === '/lessons/nste-acs/check')).toHaveLength(1)
  })

  it('the decision path walks to a result that cites its source, and can be restarted', async () => {
    setup('/lessons/nste-acs')
    await userEvent.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByText('Any very-high-risk criterion?')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Yes' }))
    expect(await screen.findByText('Immediate invasive strategy.')).toBeInTheDocument()
    expect(screen.getByText('первые 2 часа')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Start again' }))
    expect(screen.getByRole('button', { name: 'No' })).toBeInTheDocument()
  })

  it('finishing shows the score and offers a retry', async () => {
    setup('/lessons/nste-acs')
    await userEvent.click(await screen.findByRole('button', { name: /A\s+10 minutes/ }))
    await waitFor(() => expect(screen.getByText('Correct.')).toBeInTheDocument())
    await userEvent.click(screen.getByRole('button', { name: 'Next' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Finish' }))
    const card = (await screen.findByRole('heading', { name: 'Finish' })).closest('section')!
    expect(within(card).getByText('Correct answers: 1 / 1')).toBeInTheDocument()
    await userEvent.click(within(card).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Step 1 of 2')).toBeInTheDocument()
  })
})
