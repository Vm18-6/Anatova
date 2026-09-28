import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Admin from '../pages/Admin'
import Subscription from '../pages/Subscription'
import { AuthProvider, UiProvider } from '../state/app'
import { ToastProvider } from '../components/ui'

afterEach(() => { vi.restoreAllMocks(); localStorage.clear() })

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const PLANS = [
  { plan: 'FREE', price: '0', tagline: 'Start', highlights: ['Chat'], features: [] },
  { plan: 'PRO', price: '19', tagline: 'Exams', highlights: ['Search'], features: [] },
  { plan: 'PREMIUM', price: '39', tagline: 'Everything', highlights: ['Cases'], features: [{ key: 'cases', label: 'Clinical cases' }] },
]
const ME = { id: 'u1', email: 'a@b.c', role: 'student', profile: { language: 'en', theme: 'light' }, entitlements: { plan: 'FREE', features: ['chat'], planned: [], quotas: {} } }
const ADMIN_ME = { id: 'admin1', email: 'admin@b.c', role: 'admin', profile: { language: 'en', theme: 'light' }, entitlements: { plan: 'PREMIUM', features: [], planned: [], quotas: {} } }

function billingWithManual(manualBilling: Record<string, unknown>, manualRequest: unknown = null) {
  return {
    current: { plan: 'FREE', features: ['chat'], planned: [], quotas: { chat: { limit: 15, used: 2 } }, status: 'active', source: 'default' },
    billing: { status: 'none', plan: 'FREE', provider: null, renews_at: null, cancel_at_period_end: false, grace_until: null, manageable: false, provider_enabled: false, mode: 'unconfigured', provider_name: null },
    plans: PLANS, payments_mode: 'disabled', planned_features: [],
    manual_billing: { contacts: {}, prices_rub: { PRO: null, PREMIUM: null }, ...manualBilling }, manual_request: manualRequest,
  }
}

function setupSub(routes: Record<string, (init?: RequestInit) => Response>, initial = '/subscription') {
  const calls: { url: string; method: string; body?: string }[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    calls.push({ url, method: init?.method ?? 'GET', body: init?.body as string | undefined })
    if (url.includes('/auth/refresh')) return json({ access_token: 't' })
    if (url.includes('/auth/me')) return json(ME)
    for (const [k, fn] of Object.entries(routes)) if (url.includes(k)) return fn(init)
    return json({ detail: 'not mocked' }, 404)
  })
  const utils = render(<MemoryRouter initialEntries={[initial]}><UiProvider><AuthProvider><ToastProvider><Subscription /></ToastProvider></AuthProvider></UiProvider></MemoryRouter>)
  return { calls, ...utils }
}

function setupAdmin(routes: Record<string, (init?: RequestInit) => Response>) {
  const calls: { url: string; method: string; body?: string }[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    calls.push({ url, method: init?.method ?? 'GET', body: init?.body as string | undefined })
    if (url.includes('/auth/refresh')) return json({ access_token: 't' })
    if (url.includes('/auth/me')) return json(ADMIN_ME)
    for (const [k, fn] of Object.entries(routes)) if (url.includes(k)) return fn(init)
    return json({ detail: 'not mocked' }, 404)
  })
  const utils = render(<MemoryRouter initialEntries={['/admin']}><UiProvider><AuthProvider><ToastProvider><Admin /></ToastProvider></AuthProvider></UiProvider></MemoryRouter>)
  return { calls, ...utils }
}

describe('manual subscription - user side', () => {
  it('shows the manual subscribe CTA when no automated provider is enabled and a contact channel is configured', async () => {
    setupSub({ '/subscription': () => json(billingWithManual({ contacts: { telegram: 'https://t.me/anatova' } })) })
    const buttons = await screen.findAllByRole('button', { name: 'Subscribe' })
    expect(buttons.length).toBeGreaterThan(0)
  })

  it('falls back to a disabled Upgrade button when no contact channel is configured at all', async () => {
    setupSub({ '/subscription': () => json(billingWithManual({})) })
    expect(await screen.findByText(/Online payments are not enabled/)).toBeInTheDocument()
    for (const b of screen.getAllByRole('button', { name: 'Upgrade' })) expect(b).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Subscribe' })).toBeNull()
  })

  it('submits a manual request through the contact dialog and shows the confirmation, never claiming payment succeeded', async () => {
    const { calls } = setupSub({
      '/subscription': () => json(billingWithManual({ contacts: { telegram: 'https://t.me/anatova', email: 'billing@anatova.example' } })),
      '/billing/manual/request': () => json({ id: 'req1', plan: 'PRO', status: 'pending', contact_channel: 'telegram', created_at: new Date().toISOString() }, 201),
    })
    const buttons = await screen.findAllByRole('button', { name: 'Subscribe' })
    await userEvent.click(buttons[0])
    expect(await screen.findByText('Contact to subscribe')).toBeInTheDocument()
    expect(screen.getByText(/activated manually/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Telegram' })).toHaveAttribute('href', 'https://t.me/anatova')
    expect(screen.getByRole('link', { name: 'Email' })).toHaveAttribute('href', 'mailto:billing@anatova.example')
    await userEvent.click(screen.getByRole('button', { name: 'Send request' }))
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/billing/manual/request'))).toBe(true))
    const post = calls.find((c) => c.url.endsWith('/billing/manual/request'))!
    expect(JSON.parse(post.body!)).toMatchObject({ plan: 'PRO', preferred_contact: 'telegram' })
    expect(await screen.findByText(/Request sent\. Contact us/)).toBeInTheDocument()
    expect(screen.queryByText(/plan is now active/i)).toBeNull()  // never claims payment succeeded
  })

  it('shows the persistent pending state and disables re-requesting the same plan', async () => {
    setupSub({
      '/subscription': () => json(billingWithManual({ contacts: { telegram: 'https://t.me/anatova' } }, { id: 'req1', plan: 'PRO', status: 'pending', contact_channel: 'telegram', created_at: new Date().toISOString() })),
    })
    expect((await screen.findAllByText(/pending review/i)).length).toBe(2)  // the page banner and the disabled plan-card button
    const proCard = screen.getByText('PRO', { selector: 'h2' }).closest('.plan-card') as HTMLElement
    expect(within(proCard).getByRole('button', { name: /pending review/i })).toBeDisabled()
  })
})

describe('manual subscription - admin side', () => {
  const ROW = {
    id: 'req1', user_id: 'u1', email: 'student@example.com', requested_plan: 'PRO', status: 'pending', contact_channel: 'telegram', message: 'please help',
    created_at: new Date().toISOString(), reviewed_at: null, reviewed_by: null, admin_note: '', payment_reference: '', activated_at: null, activated_plan: null, expires_at: null,
  }

  it('the admin billing tab lists pending manual requests', async () => {
    setupAdmin({
      '/admin/billing/overview': () => json({ providers: {}, active_provider: null, subscriptions: [], events: {}, manual_requests_pending: 1 }),
      '/admin/billing/events': () => json({ items: [], total: 0 }),
      '/admin/billing/manual-requests': () => json({ items: [ROW], total: 1 }),
    })
    await userEvent.click(await screen.findByRole('tab', { name: 'Subscriptions' }))
    expect(await screen.findByText('student@example.com')).toBeInTheDocument()
    expect(screen.getByText('please help')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Approve' })).toBeInTheDocument()
  })

  it('activating a request confirms the plan/duration and shows a clear success result, never a broken silent action', async () => {
    const { calls } = setupAdmin({
      '/admin/billing/overview': () => json({ providers: {}, active_provider: null, subscriptions: [], events: {}, manual_requests_pending: 1 }),
      '/admin/billing/events': () => json({ items: [], total: 0 }),
      '/admin/billing/manual-requests': () => json({ items: [ROW], total: 1 }),
      '/activate': () => json({ request: { ...ROW, status: 'approved', activated_plan: 'PRO' }, entitlements: { plan: 'PRO' } }),
    })
    await userEvent.click(await screen.findByRole('tab', { name: 'Subscriptions' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(await screen.findByText(/Activate subscription/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm activation' }))
    await waitFor(() => expect(calls.some((c) => c.url.includes('/activate') && c.method === 'POST')).toBe(true))
    expect(await screen.findByText(/Activated: PRO until/)).toBeInTheDocument()
  })

  it('rejecting a request requires going through the reject dialog', async () => {
    const { calls } = setupAdmin({
      '/admin/billing/overview': () => json({ providers: {}, active_provider: null, subscriptions: [], events: {}, manual_requests_pending: 1 }),
      '/admin/billing/events': () => json({ items: [], total: 0 }),
      '/admin/billing/manual-requests': () => json({ items: [ROW], total: 1 }),
      '/reject': () => json({ ...ROW, status: 'rejected' }),
    })
    await userEvent.click(await screen.findByRole('tab', { name: 'Subscriptions' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Reject' }))
    expect(await screen.findByText(/Reject request/)).toBeInTheDocument()
    const rejectButtons = screen.getAllByRole('button', { name: 'Reject' })
    await userEvent.click(rejectButtons[rejectButtons.length - 1])  // the confirm button inside the dialog, not the row action
    await waitFor(() => expect(calls.some((c) => c.url.includes('/reject') && c.method === 'POST')).toBe(true))
  })
})
