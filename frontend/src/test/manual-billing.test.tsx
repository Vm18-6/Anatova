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

// mirrors GET /api/subscription (app/api/profile.py + entitlements.billing_summary + manual_billing.config_for_user)
function billingWithManual(manualBilling: Record<string, unknown>, manualRequest: unknown = null, billing: Record<string, unknown> = {}, paymentsMode = 'disabled') {
  return {
    current: { plan: billing.plan ?? 'FREE', features: ['chat'], planned: [], quotas: { chat: { limit: 15, used: 2 } }, status: 'active', source: 'default' },
    billing: { status: 'none', plan: 'FREE', source: 'default', expires_at: null, started_at: null, ...billing },
    plans: PLANS, payments_mode: paymentsMode, planned_features: [],
    manual_billing: { contacts: {}, prices: { PRO: null, PREMIUM: null }, ...manualBilling }, manual_request: manualRequest,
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
    expect(await screen.findByText(/No contact method is configured/)).toBeInTheDocument()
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
    expect(screen.getByText(/no automatic renewal/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: 'Email' }))
    expect(screen.queryByRole('link', { name: 'Continue via Email' })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Send request' }))
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/billing/manual/request'))).toBe(true))
    const post = calls.find((c) => c.url.endsWith('/billing/manual/request'))!
    expect(JSON.parse(post.body!)).toMatchObject({ plan: 'PRO', preferred_contact: 'email' })
    expect(await screen.findByRole('link', { name: 'Continue via Email' })).toHaveAttribute('href', 'mailto:billing@anatova.example')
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

  it('a user can withdraw their own pending request', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    let withdrawn = false
    const pendingReq = { id: 'req1', plan: 'PRO', status: 'pending', contact_channel: 'telegram', created_at: new Date().toISOString() }
    const { calls } = setupSub({
      '/billing/manual/request/cancel': () => { withdrawn = true; return json({ ...pendingReq, status: 'cancelled' }) },
      '/subscription': () => json(billingWithManual({ contacts: { telegram: 'https://t.me/anatova' } }, withdrawn ? null : pendingReq)),
    })
    await userEvent.click(await screen.findByRole('button', { name: 'Withdraw request' }))
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/billing/manual/request/cancel?plan=PRO') && c.method === 'POST')).toBe(true))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Withdraw request' })).toBeNull())
    expect(screen.getAllByRole('button', { name: 'Subscribe' }).length).toBeGreaterThan(0)
  })

  it('an admin-activated plan shows its end date and how to renew; no processor controls exist', async () => {
    const until = new Date(Date.now() + 20 * 86400000).toISOString()
    setupSub({ '/subscription': () => json(billingWithManual({ contacts: { telegram: 'https://t.me/anatova' } }, null, { status: 'active', plan: 'PRO', source: 'manual', expires_at: until })) })
    expect(await screen.findByText(/Active until/)).toBeInTheDocument()
    expect(screen.getByText(/send a new request before this date/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Renew plan' })).toBeEnabled()
    for (const name of ['Manage billing', 'Cancel subscription', 'Keep my subscription', 'Switch to this plan']) expect(screen.queryByRole('button', { name })).toBeNull()
  })

  it('shows the admin-configured price as written (currency included) in the request dialog', async () => {
    setupSub({ '/subscription': () => json(billingWithManual({ contacts: { telegram: 'https://t.me/anatova' }, prices: { PRO: '990 ₽', PREMIUM: null } })) })
    await userEvent.click((await screen.findAllByRole('button', { name: 'Subscribe' }))[0])
    expect(await screen.findByText(/990 ₽ \/ 30 days, paid manually/)).toBeInTheDocument()
  })

  it('development-only simulated mode is clearly labelled and uses the simulated endpoint', async () => {
    const { calls } = setupSub({ '/subscription/change': () => json({}), '/subscription': () => json(billingWithManual({}, null, {}, 'simulated')) })
    expect(await screen.findByText(/plan changes are simulated/)).toBeInTheDocument()
    await userEvent.click(screen.getAllByRole('button', { name: 'Upgrade' })[0])
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/subscription/change'))).toBe(true))
  })
})

describe('admin users tab - setting a plan', () => {
  const USER = { id: 'u7', email: 'gift@example.com', role: 'student', is_active: true, plan: 'FREE', plan_expires_at: null, name: '', last_login_at: null }
  const putBodies = (calls: { url: string; method: string; body?: string }[]) => calls.filter((c) => c.method === 'PUT' && c.url.endsWith('/admin/users/u7/subscription')).map((c) => JSON.parse(c.body!))

  it('a paid plan asks for a duration (default 30 days) before anything is saved', async () => {
    const { calls } = setupAdmin({ '/admin/users/u7/subscription': () => json({}), '/admin/users': () => json({ items: [USER], total: 1 }) })
    await userEvent.selectOptions(await screen.findByLabelText('plan of gift@example.com'), 'PRO')
    expect(await screen.findByText('Set plan - gift@example.com')).toBeInTheDocument()
    expect(putBodies(calls)).toEqual([])  // nothing granted by just picking from the list
    await userEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    await waitFor(() => expect(putBodies(calls)).toEqual([{ plan: 'PRO', days: 30 }]))
  })

  it('"no end date" grants the plan without a duration', async () => {
    const { calls } = setupAdmin({ '/admin/users/u7/subscription': () => json({}), '/admin/users': () => json({ items: [USER], total: 1 }) })
    await userEvent.selectOptions(await screen.findByLabelText('plan of gift@example.com'), 'PREMIUM')
    await userEvent.click(await screen.findByRole('checkbox', { name: /No end date/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    await waitFor(() => expect(putBodies(calls)).toEqual([{ plan: 'PREMIUM' }]))
  })

  it('shows when a paid plan ends', async () => {
    setupAdmin({ '/admin/users': () => json({ items: [{ ...USER, plan: 'PRO', plan_expires_at: '2030-01-15T00:00:00Z' }], total: 1 }) })
    expect(await screen.findByText(/^until /)).toBeInTheDocument()
  })

  it('deleting an account asks first, then deletes only that account', async () => {
    const { calls } = setupAdmin({ '/admin/users/u7': () => json({ ok: true }), '/admin/users': () => json({ items: [USER, { ...USER, id: 'u8', email: 'boss@example.com', role: 'admin' }], total: 2 }) })
    const buttons = await screen.findAllByRole('button', { name: 'Delete' })
    expect(buttons[1]).toBeDisabled()  // another administrator is demoted first, never deleted directly
    await userEvent.click(buttons[0])
    expect(await screen.findByText('Delete account - gift@example.com')).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)  // opening the dialog deletes nothing
    await userEvent.click(screen.getByRole('button', { name: 'Delete account' }))
    await waitFor(() => expect(calls.filter((c) => c.method === 'DELETE').map((c) => c.url.replace(/^.*\/api/, ''))).toEqual(['/admin/users/u7']))
  })
})

describe('manual subscription - admin side', () => {
  const ROW = {
    id: 'req1', user_id: 'u1', email: 'student@example.com', requested_plan: 'PRO', status: 'pending', contact_channel: 'telegram', message: 'please help',
    created_at: new Date().toISOString(), reviewed_at: null, reviewed_by: null, admin_note: '', payment_reference: '', activated_at: null, activated_plan: null, expires_at: null,
  }

  it('the admin billing tab lists pending manual requests', async () => {
    setupAdmin({
      '/admin/billing/overview': () => json({ contacts: { telegram: 'https://t.me/anatova_admin' }, subscriptions: [], manual_requests_pending: 1, expiring_within_7_days: 0 }),
      '/admin/billing/manual-requests': () => json({ items: [ROW], total: 1 }),
    })
    await userEvent.click(await screen.findByRole('tab', { name: 'Subscriptions' }))
    expect(await screen.findByText('student@example.com')).toBeInTheDocument()
    expect(screen.getByText('please help')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Approve' })).toBeInTheDocument()
  })

  it('activating a request confirms the plan/duration and shows a clear success result, never a broken silent action', async () => {
    const { calls } = setupAdmin({
      '/admin/billing/overview': () => json({ contacts: { telegram: 'https://t.me/anatova_admin' }, subscriptions: [], manual_requests_pending: 1, expiring_within_7_days: 0 }),
      '/activate': () => json({ request: { ...ROW, status: 'approved', activated_plan: 'PRO', expires_at: '2030-10-15T14:00:00Z' }, entitlements: { plan: 'PRO' } }),
      '/admin/billing/manual-requests': () => json({ items: [ROW], total: 1 }),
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
      '/admin/billing/overview': () => json({ contacts: { telegram: 'https://t.me/anatova_admin' }, subscriptions: [], manual_requests_pending: 1, expiring_within_7_days: 0 }),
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
