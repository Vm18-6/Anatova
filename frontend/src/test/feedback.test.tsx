import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../components/ui'
import { BetaBanner } from '../components/BetaBanner'
import { resetGoogleCache } from '../api/google'
import Feedback from '../pages/Feedback'
import { FeedbackTab } from '../pages/AdminFeedback'
import { UiProvider } from '../state/app'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
interface Call { method: string; path: string; body: Record<string, unknown> }

function mock(routes: Record<string, (c: Call) => Response>) {
  const calls: Call[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = new URL(String(input), 'http://x').pathname.replace(/^\/api/, '')
    const c = { method: init?.method ?? 'GET', path, body: init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {} }
    calls.push(c)
    const h = routes[`${c.method} ${path}`] ?? routes[path]
    return h ? h(c) : json({ detail: 'not mocked' }, 404)
  })
  return calls
}
const wrap = (ui: React.ReactNode) => render(<UiProvider><ToastProvider>{ui}</ToastProvider></UiProvider>)

const MINE = [{ id: 'f1', kind: 'bug', message: 'The timer stops.', page: '/osce', status: 'fixed', admin_reply: 'Fixed in today’s update.', created_at: '2026-10-04T10:00:00Z', replied_at: '2026-10-05T10:00:00Z' }]
const ROAD = [
  { id: 'r1', title: 'More lessons', description: 'STEMI and heart failure.', status: 'planned', kind: 'feature', done_at: null },
  { id: 'r2', title: 'Four languages', description: '', status: 'done', kind: 'fix', done_at: '2026-10-03T10:00:00Z' },
  { id: 'r3', title: 'Lesson progress', description: '', status: 'in_progress', kind: 'improvement', done_at: null },
]

beforeEach(() => { localStorage.clear(); sessionStorage.clear(); resetGoogleCache() })
afterEach(() => { vi.restoreAllMocks(); localStorage.clear(); sessionStorage.clear() })

describe('learner feedback page', () => {
  it('sends a message with its type and the page the learner came from, and shows the answer', async () => {
    sessionStorage.setItem('anatova-last-page', '/osce')
    const calls = mock({ '/feedback/mine': () => json({ items: MINE }), 'POST /feedback': () => json({ id: 'f2' }, 201) })
    wrap(<Feedback />)
    expect(await screen.findByText('The timer stops.')).toBeInTheDocument()
    expect(screen.getByText('Fixed')).toBeInTheDocument()
    expect(screen.getByText(/Fixed in today’s update/)).toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText('Type'), 'bug')
    const send = screen.getByRole('button', { name: 'Send' })
    expect(send).toBeDisabled()  // nothing typed yet
    await userEvent.type(screen.getByLabelText(/Your message/), 'The page is blank on my phone.')
    await userEvent.click(send)
    await waitFor(() => expect(calls.find((c) => c.method === 'POST' && c.path === '/feedback')!.body).toEqual({ kind: 'bug', message: 'The page is blank on my phone.', page: '/osce' }))
    expect(await screen.findByText(/Your message was sent/)).toBeInTheDocument()
  })

  it('shows the daily limit in the learner’s language', async () => {
    localStorage.setItem('anatova-lang', 'ru')
    mock({ '/feedback/mine': () => json({ items: [] }), 'POST /feedback': () => json({ detail: 'You have sent many messages today. Please try again tomorrow.' }, 429) })
    wrap(<Feedback />)
    await userEvent.type(await screen.findByLabelText(/Ваше сообщение/), 'Привет, это сообщение.')
    await userEvent.click(screen.getByRole('button', { name: 'Отправить' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Вы отправили много сообщений')
  })

  it('the roadmap groups what is being worked on, planned and done', async () => {
    mock({ '/feedback/mine': () => json({ items: [] }), '/roadmap': () => json({ items: ROAD }) })
    wrap(<Feedback />)
    await userEvent.click(await screen.findByRole('tab', { name: 'Fixes and plans' }))
    const headings = (await screen.findAllByRole('heading', { level: 3 })).map((h) => h.textContent)
    expect(headings).toEqual(['Being worked on', 'Planned', 'Done'])
    expect(screen.getByText('More lessons')).toBeInTheDocument()
    expect(screen.getByText(/Done on/)).toBeInTheDocument()
  })
})

describe('open-beta banner', () => {
  it('appears only while the server grants a trial', async () => {
    mock({ '/auth/config': () => json({ google_client_id: '', registration_enabled: true, email_enabled: false, email_verification_required: false, trial_days: 30 }) })
    wrap(<BetaBanner />)
    expect(await screen.findByText('Open beta: every new account gets all features free for 30 days.')).toBeInTheDocument()
  })

  it('is absent without a trial', async () => {
    const calls = mock({ '/auth/config': () => json({ google_client_id: '', registration_enabled: true, email_enabled: false, email_verification_required: false, trial_days: 0 }) })
    const { container } = wrap(<BetaBanner />)
    await waitFor(() => expect(calls.some((c) => c.path === '/auth/config')).toBe(true))
    expect(container.textContent).toBe('')
  })
})

describe('admin feedback tab', () => {
  const MSG = { id: 'm1', email: 'learner@example.com', kind: 'complaint', message: 'Too slow at night.', page: '/tutor', status: 'new', admin_reply: '', created_at: '2026-10-05T08:00:00Z', replied_at: null }

  it('triages a message: status and reply are saved together, nothing is sent before Save', async () => {
    const calls = mock({ '/admin/feedback': () => json({ items: [MSG], total: 1, counts: { new: 1 } }), 'PATCH /admin/feedback/m1': () => json({ id: 'm1' }) })
    wrap(<FeedbackTab />)
    expect(await screen.findByText('Too slow at night.')).toBeInTheDocument()
    expect(screen.getByText('learner@example.com')).toBeInTheDocument()
    const save = screen.getByRole('button', { name: 'Save' })
    expect(save).toBeDisabled()
    await userEvent.type(screen.getByLabelText(/Reply to the learner/), 'We are adding capacity.')
    const card = screen.getByText('Too slow at night.').closest('article')!
    await userEvent.selectOptions(within(card).getByLabelText('Status'), 'in_progress')  // (the list filter above also has a Status control)
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false)
    await userEvent.click(save)
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ status: 'in_progress', admin_reply: 'We are adding capacity.' }))
  })

  it('manages the roadmap: add an item and change one', async () => {
    const calls = mock({
      '/admin/feedback': () => json({ items: [], total: 0, counts: {} }), '/admin/roadmap': () => json({ items: ROAD }),
      'POST /admin/roadmap': () => json({ id: 'new' }, 201), 'PATCH /admin/roadmap/r1': () => json({ id: 'r1' }),
    })
    wrap(<FeedbackTab />)
    await userEvent.click(await screen.findByRole('tab', { name: 'Roadmap' }))
    const add = (await screen.findByText('Add an item')).closest('article')!
    await userEvent.type(within(add).getByLabelText('Title'), 'Dark mode for lessons')
    await userEvent.click(within(add).getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')!.body).toEqual({ title: 'Dark mode for lessons', description: '', status: 'planned', kind: 'improvement' }))
    const row = (await screen.findAllByLabelText('Title')).map((el) => el.closest('article')!).find((a) => (within(a).queryByDisplayValue('More lessons')) !== null)!
    await userEvent.selectOptions(within(row).getByLabelText('Status'), 'in_progress')
    await userEvent.click(within(row).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')!.body).toMatchObject({ status: 'in_progress', title: 'More lessons' }))
  })
})
