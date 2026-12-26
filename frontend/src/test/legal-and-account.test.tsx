import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetGoogleCache } from '../api/google'
import { isServerSlow } from '../api/client'
import type { Lang, Profile, User } from '../api/types'
import { SlowNotice } from '../components/SlowNotice'
import { ToastProvider } from '../components/ui'
import { LEGAL } from '../i18n/legal'
import Account from '../pages/Account'
import { Register } from '../pages/Auth'
import Legal from '../pages/Legal'
import { AuthProvider, UiProvider } from '../state/app'

vi.mock('../legal-public', () => ({ LEGAL_PUBLIC: true }))

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const PROFILE: Profile = {
  full_name: 'Dr Test', level: 'student', specialty: '', language: 'en', learning_style: 'balanced', country: '', target_exam: '', exam_date: null, theme: 'light',
  daily_goal_minutes: 60, preferences: {}, university: '', avatar_url: '',
}
const ME = (over: Partial<User> = {}, hasPassword = true): User => ({
  id: 'u1', email: 'a@b.co', role: 'student', profile: PROFILE,
  auth: { has_password: hasPassword, google_linked: false, email_verified: true },
  entitlements: { plan: 'PREMIUM', features: ['chat'], planned: [], quotas: {} }, ...over,
})

interface Call { method: string; path: string; body: Record<string, unknown> }
function mount(route: string, opts: { me?: User | null; support?: string; lang?: Lang; handler?: (c: Call) => Response | undefined } = {}) {
  if (opts.lang) localStorage.setItem('anatova-lang', opts.lang)
  const calls: Call[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = new URL(String(input), 'http://x').pathname.replace(/^\/api/, '')
    const c = { method: init?.method ?? 'GET', path, body: init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {} }
    calls.push(c)
    const custom = opts.handler?.(c)
    if (custom) return custom
    if (path === '/auth/config') return json({ google_client_id: '', registration_enabled: true, email_enabled: false, email_verification_required: false, support_email: opts.support ?? '' })
    if (path === '/auth/refresh') return opts.me ? json({ access_token: 't' }) : json({ detail: 'no' }, 401)
    if (path === '/auth/me') return json(opts.me)
    if (path === '/auth/logout' || path === '/auth/delete-account') return json({ ok: true })
    return json({ detail: 'not mocked' }, 404)
  })
  render(
    <MemoryRouter initialEntries={[route]}>
      <UiProvider><AuthProvider><ToastProvider>
        <Routes>
          <Route path="/" element={<div>HOME</div>} />
          <Route path="/privacy" element={<Legal kind="privacy" />} /><Route path="/terms" element={<Legal kind="terms" />} />
          <Route path="/register" element={<Register />} /><Route path="/settings" element={<Account mode="settings" />} />
        </Routes>
        <SlowNotice />
      </ToastProvider></AuthProvider></UiProvider>
    </MemoryRouter>,
  )
  return calls
}

beforeEach(() => { localStorage.clear(); resetGoogleCache() })
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); localStorage.clear() })

describe('privacy policy and terms of use', () => {
  it.each(['en', 'ar', 'ru', 'de'] as const)('are written in %s, with every section filled', (lang) => {
    for (const kind of ['privacy', 'terms'] as const) {
      const doc = LEGAL[kind][lang]
      expect(doc.sections.length).toBe(9)
      for (const s of doc.sections) expect(s.p.join(' ').length).toBeGreaterThan(60)
      const all = [doc.title, ...doc.sections.flatMap((s) => [s.h, ...s.p])].join(' ')
      if (lang === 'ru') expect(all).not.toMatch(/[؀-ۿ]/)
      if (lang === 'ar') expect(all).not.toMatch(/[Ѐ-ӿ]/)
      if (lang === 'en' || lang === 'de') expect(all).not.toMatch(/[؀-ۿЀ-ӿ]/)
    }
  })

  it('describe what the service really does with data: the AI provider, hosting, deletion', () => {
    for (const lang of ['en', 'ar', 'ru', 'de'] as const) {
      const text = LEGAL.privacy[lang].sections.map((s) => s.p.join(' ')).join(' ')
      expect(text).toMatch(/Render/); expect(text).toMatch(/Neon/); expect(text).toMatch(/Google/); expect(text).toMatch(/PubMed/)
    }
  })

  it('open without signing in and follow the interface language', async () => {
    mount('/privacy')
    expect(await screen.findByRole('heading', { level: 1, name: 'Privacy Policy' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Terms of Use' })).toHaveAttribute('href', '/terms')
  })

  it('show the Russian text and the contact address when the server has one', async () => {
    mount('/terms', { lang: 'ru', support: 'help@example.org' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Условия использования' })).toBeInTheDocument()
    expect(await screen.findByText(/help@example\.org/)).toBeInTheDocument()
    expect(screen.queryByText(/Terms of Use/)).toBeNull()
  })

  it('are linked from the sign-up form', async () => {
    mount('/register')
    const terms = await screen.findByRole('link', { name: 'Terms of Use' })
    expect(terms).toHaveAttribute('href', '/terms')
    expect(screen.getByRole('link', { name: 'Privacy Policy' })).toHaveAttribute('href', '/privacy')
  })
})

describe('delete account', () => {
  it('needs the address and the password, then deletes and leaves', async () => {
    const calls = mount('/settings', { me: ME() })
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Delete my account…' }))
    const confirm = screen.getByRole('button', { name: 'Delete permanently' })
    expect(confirm).toBeDisabled()
    await user.type(screen.getByLabelText('Type your email address to confirm'), 'a@b.co')
    expect(confirm).toBeDisabled()  // the password is still missing
    await user.type(screen.getByLabelText('Password'), 'Correct-horse-1')
    expect(confirm).toBeEnabled()
    await user.click(confirm)
    await waitFor(() => expect(calls.find((c) => c.path === '/auth/delete-account')?.body).toEqual({ email: 'a@b.co', password: 'Correct-horse-1' }))
    expect(await screen.findByText('HOME')).toBeInTheDocument()
  })

  it('a Google-only account confirms with its address alone', async () => {
    const calls = mount('/settings', { me: ME({}, false) })
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Delete my account…' }))
    expect(screen.queryByLabelText('Password')).toBeNull()
    await user.type(screen.getByLabelText('Type your email address to confirm'), 'A@B.co')
    await user.click(screen.getByRole('button', { name: 'Delete permanently' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/auth/delete-account')).toBe(true))
  })

  it('shows the server’s refusal and stays on the page', async () => {
    mount('/settings', { me: ME(), handler: (c) => (c.path === '/auth/delete-account' ? json({ detail: 'Current password is incorrect' }, 400) : undefined) })
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Delete my account…' }))
    await user.type(screen.getByLabelText('Type your email address to confirm'), 'a@b.co')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Delete permanently' }))
    expect(await screen.findByText(/password is incorrect/i)).toBeInTheDocument()
    expect(screen.queryByText('HOME')).toBeNull()
  })

  it('is not offered to administrators', async () => {
    mount('/settings', { me: ME({ role: 'admin' }) })
    await screen.findByText('Sessions')
    expect(screen.queryByRole('button', { name: 'Delete my account…' })).toBeNull()
  })
})

describe('slow server notice', () => {
  it('appears when a request waits for several seconds and goes away when it is answered', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let answer: (r: Response) => void = () => {}
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => new Promise<Response>((resolve) => { answer = resolve }))
    const { request } = await import('../api/client')
    render(<UiProvider><SlowNotice /></UiProvider>)
    const pending = request('/auth/config')
    expect(screen.queryByRole('status')).toBeNull()
    await act(async () => { vi.advanceTimersByTime(9000) })
    expect(isServerSlow()).toBe(true)
    expect(screen.getByRole('status')).toHaveTextContent('taking longer than usual')
    await act(async () => { answer(json({ ok: true })); await pending })
    expect(isServerSlow()).toBe(false)
    expect(screen.queryByRole('status')).toBeNull()
  })
})
