import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Admin from '../pages/Admin'
import { AuthProvider, UiProvider } from '../state/app'
import { ToastProvider } from '../components/ui'

afterEach(() => { vi.restoreAllMocks(); localStorage.clear() })

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const ADMIN_ME = { id: 'admin1', email: 'admin@b.c', role: 'admin', profile: { language: 'en', theme: 'light' }, entitlements: { plan: 'PREMIUM', features: [], planned: [], quotas: {} } }
type Call = { url: string; method: string; body?: BodyInit | null }

const OVERVIEW = {
  groups: [{ name: 'Contact and prices', items: [
    { key: 'MANUAL_PRICE_PRO', label: 'Price of the Study plan', kind: 'str', help: 'Shown on the subscription page', min: null, max: null, maxlen: 120, choices: [], value: '', default: '', overridden: false, updated_at: null },
    { key: 'ALLOW_REGISTRATION', label: 'Allow new registrations', kind: 'bool', help: '', min: null, max: null, maxlen: 200, choices: [], value: true, default: true, overridden: false, updated_at: null },
  ] }],
  plans: { names: ['FREE', 'PRO', 'PREMIUM'], features: { flashcards: 'PRO', cases: 'PREMIUM' }, default_features: { flashcards: 'PRO', cases: 'PREMIUM' }, labels: { flashcards: 'Flashcards', cases: 'Clinical cases' },
    quotas: { FREE: { chat: 10 }, PRO: { chat: 60 }, PREMIUM: { chat: null } }, default_quotas: { FREE: { chat: 10 }, PRO: { chat: 60 }, PREMIUM: { chat: null } }, overridden: { features: false, quotas: false } },
}

function setup(routes: Record<string, (init?: RequestInit) => Response>) {
  const calls: Call[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    calls.push({ url, method: init?.method ?? 'GET', body: init?.body })
    if (url.includes('/auth/refresh')) return json({ access_token: 't' })
    if (url.includes('/auth/me')) return json(ADMIN_ME)
    for (const [k, fn] of Object.entries(routes)) if (url.includes(k)) return fn(init)
    if (url.includes('/admin/users')) return json({ items: [], total: 0 })
    return json({ detail: 'not mocked' }, 404)
  })
  render(<MemoryRouter initialEntries={['/admin']}><UiProvider><AuthProvider><ToastProvider><Admin /></ToastProvider></AuthProvider></UiProvider></MemoryRouter>)
  return calls
}

describe('the admin settings tab', () => {
  it('shows the settings and the plans, saves one changed value and nothing else', async () => {
    const user = userEvent.setup()
    const calls = setup({ '/admin/settings/MANUAL_PRICE_PRO': () => json({ key: 'MANUAL_PRICE_PRO', value: '300 EGP' }), '/admin/settings': () => json(OVERVIEW) })
    await user.click(await screen.findByRole('tab', { name: 'Settings' }))
    expect(await screen.findByText('Price of the Study plan')).toBeInTheDocument()
    expect(screen.getByText('Clinical cases')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save the plans' })).toBeDisabled()  // nothing changed yet
    const box = screen.getAllByRole('textbox')[0]
    await user.type(box, '300 EGP')
    await user.click(screen.getAllByRole('button', { name: 'Save' })[0])
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT' && c.url.endsWith('/admin/settings/MANUAL_PRICE_PRO'))).toBe(true))
    expect(JSON.parse(String(calls.find((c) => c.method === 'PUT')!.body))).toEqual({ value: '300 EGP' })
  })

  it('moving a feature to another plan enables saving the plans and sends the whole table', async () => {
    const user = userEvent.setup()
    const calls = setup({ '/admin/settings/plans/all': () => json(OVERVIEW.plans), '/admin/settings': () => json(OVERVIEW) })
    await user.click(await screen.findByRole('tab', { name: 'Settings' }))
    await screen.findByText('Flashcards')
    await user.selectOptions(screen.getAllByRole('combobox')[0], 'PREMIUM')
    await user.click(screen.getByRole('button', { name: 'Save the plans' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT' && c.url.endsWith('/plans/all'))).toBe(true))
    const sent = JSON.parse(String(calls.find((c) => c.method === 'PUT')!.body)) as { features: Record<string, string> }
    expect(Object.values(sent.features).sort()).toEqual(['PREMIUM', 'PREMIUM'])
  })
})

describe('the admin library tab', () => {
  const LESSONS = { items: [{ slug: 'nste-acs', title: 'NSTE-ACS', specialty: 'Cardiology', steps: 6, checks: 8, published: false, origin: 'seed', problems: 0 }] }
  it('lists the lessons and deletes one only after confirmation', async () => {
    const user = userEvent.setup()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    const calls = setup({ '/admin/lessons/nste-acs': () => new Response(null, { status: 204 }), '/admin/lessons': () => json(LESSONS) })
    await user.click(await screen.findByRole('tab', { name: 'Library' }))
    expect(await screen.findByText('NSTE-ACS')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Delete' }))
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)  // declined: nothing is deleted
    await user.click(screen.getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.url.endsWith('/admin/lessons/nste-acs'))).toBe(true))
    expect(confirm).toHaveBeenCalledTimes(2)
  })

  it('a lesson the server refuses is shown with each problem', async () => {
    const user = userEvent.setup()
    setup({ '/admin/lessons/new-lesson': () => json({ detail: { message: 'The content has problems', problems: ['claim c1: the numbers [\'999\'] are in the statement but not in the quoted source'] } }, 422), '/admin/lessons': () => json(LESSONS) })
    await user.click(await screen.findByRole('tab', { name: 'Library' }))
    await user.click(await screen.findByRole('button', { name: '+ New lesson' }))
    const id = await screen.findByLabelText(/Lesson id/)
    await user.clear(id)
    await user.type(id, 'new-lesson')
    await user.click(screen.getByRole('checkbox', { name: /Published/ }))
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText(/1 problem\(s\)/)).toBeInTheDocument()
    expect(screen.getByText(/not in the quoted source/)).toBeInTheDocument()
  })
})
