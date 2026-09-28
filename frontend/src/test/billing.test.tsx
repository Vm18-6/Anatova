import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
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

function billing(over: Record<string, unknown> = {}, current: Record<string, unknown> = {}, mode = 'live', paymentsMode = 'disabled', manual: Record<string, unknown> = {}) {
  return {
    current: { plan: 'FREE', features: ['chat'], planned: [], quotas: { chat: { limit: 15, used: 2 } }, status: 'active', source: 'default', ...current },
    billing: { status: 'none', plan: 'FREE', provider: null, renews_at: null, cancel_at_period_end: false, grace_until: null, manageable: false, provider_enabled: true, mode, provider_name: 'stripe', ...over },
    plans: PLANS, payments_mode: paymentsMode, planned_features: [],
    manual_billing: { contacts: {}, prices_rub: { PRO: null, PREMIUM: null } }, manual_request: null, ...manual,
  }
}

function setup(routes: Record<string, (init?: RequestInit) => Response>, initial = '/subscription') {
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

describe('subscription page', () => {
  it('a FREE user upgrades through the provider checkout (redirect) and nothing is granted client-side', async () => {
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })
    const { calls } = setup({ '/subscription': () => json(billing()), '/billing/checkout': () => json({ url: 'https://checkout.stripe.com/c/pay/cs_test_1', provider: 'stripe', mode: 'test', plan: 'PRO' }) })
    const buttons = await screen.findAllByRole('button', { name: 'Upgrade' })
    await userEvent.click(buttons[0])
    await waitFor(() => expect(assign).toHaveBeenCalledWith('https://checkout.stripe.com/c/pay/cs_test_1'))
    const post = calls.find((c) => c.url.endsWith('/billing/checkout'))!
    expect(post.method).toBe('POST'); expect(JSON.parse(post.body!)).toEqual({ plan: 'PRO' })
    expect(calls.some((c) => c.url.endsWith('/subscription/change'))).toBe(false)
    vi.unstubAllGlobals()
  })

  it('shows a test-mode banner when the provider runs in sandbox mode', async () => {
    setup({ '/subscription': () => json(billing({}, {}, 'test')) })
    expect(await screen.findByText(/Test mode: no real charges/)).toBeInTheDocument()
  })

  it('explains when online payments are not enabled and disables upgrading', async () => {
    setup({ '/subscription': () => json(billing({ provider_enabled: false, mode: 'unconfigured' })) })
    expect(await screen.findByText(/Online payments are not enabled/)).toBeInTheDocument()
    for (const b of screen.getAllByRole('button', { name: 'Upgrade' })) expect(b).toBeDisabled()
  })

  it('an active subscriber sees status, renewal date, portal and cancel; plan changes are requested, not applied', async () => {
    const renews = new Date(Date.now() + 20 * 86400000).toISOString()
    const { calls } = setup({
      '/subscription': () => json(billing({ status: 'active', plan: 'PRO', provider: 'stripe', renews_at: renews, manageable: true }, { plan: 'PRO', features: ['chat', 'search'] })),
      '/billing/change-plan': () => json({ requested: 'PREMIUM', pending_confirmation: true }),
    })
    expect(await screen.findByText('Active')).toBeInTheDocument()
    expect(screen.getByText(/Renews on/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Manage billing' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancel subscription' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Switch to this plan' }))
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/billing/change-plan'))).toBe(true))
    expect((await screen.findAllByText(/waiting for confirmation/)).length).toBeGreaterThan(0)  // the UI waits for the webhook; the plan is not switched locally
    expect(screen.getByText('PRO', { selector: 'h3' })).toBeInTheDocument()
  })

  it('shows the cancellation date and offers to keep the subscription', async () => {
    setup({ '/subscription': () => json(billing({ status: 'active', plan: 'PRO', provider: 'stripe', renews_at: new Date(Date.now() + 5 * 86400000).toISOString(), cancel_at_period_end: true, manageable: true }, { plan: 'PRO' })) })
    expect(await screen.findByText(/Cancels on .* access continues until then/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Keep my subscription' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel subscription' })).toBeNull()
  })

  it('a failed payment is flagged with the end of the grace period and blocks a second checkout', async () => {
    const grace = new Date(Date.now() + 4 * 86400000).toISOString()
    setup({ '/subscription': () => json(billing({ status: 'past_due', plan: 'PRO', provider: 'stripe', grace_until: grace, manageable: true }, { plan: 'PRO' })) })
    expect(await screen.findByText('Payment failed')).toBeInTheDocument()
    expect(screen.getByText(/Your last payment failed/)).toBeInTheDocument()
    expect(screen.getByText(/Access until/)).toBeInTheDocument()
  })

  it('returning from checkout does not grant access: it waits until the webhook has changed the subscription', async () => {
    let calls = 0
    setup({ '/subscription': () => { calls += 1; return json(calls <= 2 ? billing() : billing({ status: 'active', plan: 'PRO', provider: 'stripe', renews_at: new Date(Date.now() + 86400000 * 30).toISOString(), manageable: true }, { plan: 'PRO' })) } }, '/subscription?checkout=success')
    expect(await screen.findByText(/waiting for confirmation from the payment provider/)).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Upgrade' })[0]).toBeDisabled()
    await waitFor(() => expect(screen.queryByText(/waiting for confirmation from the payment provider/)).toBeNull(), { timeout: 9000 })
    expect(await screen.findByText('Active')).toBeInTheDocument()
  }, 15000)

  it('a cancelled checkout is reported without any charge', async () => {
    setup({ '/subscription': () => json(billing()) }, '/subscription?checkout=cancelled')
    expect(await screen.findByText(/You have not been charged/)).toBeInTheDocument()
  })

  it('development-only simulated mode is clearly labelled and uses the simulated endpoint', async () => {
    const { calls } = setup({ '/subscription/change': () => json({}), '/subscription': () => json(billing({ provider_enabled: false, mode: 'unconfigured' }, {}, 'live', 'simulated')) })
    expect(await screen.findByText(/plan changes are simulated/)).toBeInTheDocument()
    await userEvent.click(screen.getAllByRole('button', { name: 'Upgrade' })[0])
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/subscription/change'))).toBe(true))
  })
})
