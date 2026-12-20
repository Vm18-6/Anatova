import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetGoogleCache } from '../api/google'
import type { User } from '../api/types'
import { VerifyBanner } from '../components/VerifyBanner'
import { ToastProvider } from '../components/ui'
import VerifyEmail, { VerifyPending } from '../pages/VerifyEmail'
import { AuthProvider, UiProvider } from '../state/app'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const ME = (verified: boolean, lang = 'en'): User => ({
  id: 'u1', email: 'a@b.co', role: 'student', auth: { has_password: true, google_linked: false, email_verified: verified },
  profile: { full_name: 'Dr Test', level: 'student', specialty: '', language: lang as 'en', learning_style: 'balanced', country: '', target_exam: '', exam_date: null, theme: 'light', daily_goal_minutes: 60, preferences: {}, university: '', avatar_url: '' },
  entitlements: { plan: 'FREE', features: ['chat'], planned: [], quotas: {} },
})

interface Call { method: string; path: string; body: Record<string, unknown> }
function setup(opts: { route: string; me?: User | null; emailEnabled?: boolean; handler?: (c: Call) => Response | undefined; ui: React.ReactNode }) {
  const calls: Call[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = new URL(String(input), 'http://x').pathname.replace(/^\/api/, '')
    const call = { method: init?.method ?? 'GET', path, body: init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {} }
    calls.push(call)
    const custom = opts.handler?.(call)
    if (custom) return custom
    if (path === '/auth/config') return json({ google_client_id: '', registration_enabled: true, email_enabled: opts.emailEnabled ?? true, email_verification_required: true })
    if (path === '/auth/refresh') return opts.me ? json({ access_token: 't' }) : json({ detail: 'no' }, 401)
    if (path === '/auth/me') return json(opts.me)
    return json({ detail: 'not mocked' }, 404)
  })
  render(
    <MemoryRouter initialEntries={[opts.route]}><UiProvider><AuthProvider><ToastProvider>
      <Routes><Route path="/verify-email" element={<VerifyEmail />} /><Route path="/dashboard" element={<div>DASHBOARD</div>} /><Route path="*" element={opts.ui} /></Routes>
    </ToastProvider></AuthProvider></UiProvider></MemoryRouter>,
  )
  return calls
}

beforeEach(() => { localStorage.clear(); resetGoogleCache() })
afterEach(() => { vi.restoreAllMocks(); localStorage.clear() })

describe('confirmation link page', () => {
  it('confirms the address from the token in the link', async () => {
    const calls = setup({ route: '/verify-email#token=abc.def.ghi-token-1234567', ui: null, handler: (c) => (c.path === '/auth/verify-email' ? json({ ok: true, email: 'a@b.co' }) : undefined) })
    expect(await screen.findByText('Your email is confirmed. Thank you!')).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/auth/verify-email')!.body).toEqual({ token: 'abc.def.ghi-token-1234567' })
    expect(screen.getByRole('link', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('shows the failure (in the interface language) for an expired or invalid link', async () => {
    setup({ route: '/verify-email?token=expired-token-xxxxxxxxxxx', ui: null, handler: (c) => (c.path === '/auth/verify-email' ? json({ detail: 'This confirmation link is invalid or has expired' }, 400) : undefined) })
    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid or has expired/i)
  })

  it('a link without a token fails without calling the server', async () => {
    const calls = setup({ route: '/verify-email', ui: null })
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/auth/verify-email')).toBe(false)
  })

  it('a signed-in person is sent on to the dashboard afterwards', async () => {
    setup({ route: '/verify-email?token=ok-token-xxxxxxxxxxxxxxxx', me: ME(false), ui: null, handler: (c) => (c.path === '/auth/verify-email' ? json({ ok: true, email: 'a@b.co' }) : undefined) })
    expect(await screen.findByRole('link', { name: 'Go to the dashboard' })).toHaveAttribute('href', '/dashboard')
  })
})

describe('inbox screen and reminder banner', () => {
  it('"check your inbox" can resend the link and shows the cooldown message from the server', async () => {
    let n = 0
    const calls = setup({
      route: '/pending', me: ME(false), ui: <VerifyPending />,
      handler: (c) => (c.path === '/auth/resend-verification' ? (++n === 1 ? json({ sent: true }) : json({ detail: 'A confirmation e-mail was sent recently. Please wait a minute before asking for another.' }, 429)) : undefined),
    })
    expect(await screen.findByRole('heading', { name: 'Check your inbox' })).toBeInTheDocument()
    expect(screen.getByText(/a@b\.co/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Send the link again' }))
    expect(await screen.findByText(/Link sent/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Send the link again' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/sent recently/)
    expect(calls.filter((c) => c.path === '/auth/resend-verification')).toHaveLength(2)
  })

  it('does not show a failure message after the account has been confirmed elsewhere', async () => {
    let confirmed = false
    const calls = setup({ route: '/pending', me: ME(false), ui: <VerifyPending />, handler: (c) => c.path === '/auth/me' && confirmed ? json(ME(true)) : undefined })
    const check = await screen.findByRole('button', { name: 'I have confirmed' })
    confirmed = true
    await userEvent.click(check)
    await waitFor(() => expect(calls.filter((c) => c.path === '/auth/me')).toHaveLength(2))
    expect(screen.queryByText(/not confirmed yet/i)).not.toBeInTheDocument()
  })

  it('the inbox screen is in Russian for a Russian account', async () => {
    setup({ route: '/pending', me: ME(false, 'ru'), ui: <VerifyPending /> })
    expect(await screen.findByRole('heading', { name: 'Проверьте почту' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Отправить ссылку ещё раз' })).toBeInTheDocument()
    expect(document.querySelector('.card')?.textContent ?? '').not.toMatch(/[؀-ۿ]|Check your|inbox/)  // (the language picker itself lists every language by its own name)
  })

  it('a Russian rate-limit error replaces the English server text', async () => {
    setup({ route: '/pending', me: ME(false, 'ru'), ui: <VerifyPending />, handler: (c) => (c.path === '/auth/resend-verification' ? json({ detail: 'Too many requests' }, 429) : undefined) })
    await userEvent.click(await screen.findByRole('button', { name: 'Отправить ссылку ещё раз' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Слишком много запросов')
  })

  it('a refused message is reported (in the learner’s language) instead of "sent"', async () => {
    setup({ route: '/pending', me: ME(false, 'ru'), ui: <VerifyPending />, handler: (c) => (c.path === '/auth/resend-verification' ? json({ detail: 'The confirmation e-mail could not be sent right now. Please try again in a few minutes.' }, 502) : undefined) })
    await userEvent.click(await screen.findByRole('button', { name: 'Отправить ссылку ещё раз' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Не удалось отправить письмо')
    expect(screen.queryByText(/Link sent|Ссылка отправлена/)).toBeNull()
  })

  it('the banner shows for an unconfirmed account when e-mail exists, and offers a resend', async () => {
    const calls = setup({ route: '/x', me: ME(false), ui: <VerifyBanner />, handler: (c) => (c.path === '/auth/resend-verification' ? json({ sent: true }) : undefined) })
    expect(await screen.findByText(/Please confirm your email address a@b\.co/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Send the link again' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/auth/resend-verification')).toBe(true))
    expect(await screen.findByText(/Link sent/)).toBeInTheDocument()
  })

  it('no banner for a confirmed account or when the server cannot send e-mail', async () => {
    setup({ route: '/x', me: ME(true), ui: <div><VerifyBanner /><p>PAGE</p></div> })
    await screen.findByText('PAGE')
    expect(screen.queryByText(/confirm your email/i)).toBeNull()
  })

  it('no banner when e-mail sending is not configured', async () => {
    setup({ route: '/x', me: ME(false), emailEnabled: false, ui: <div><VerifyBanner /><p>PAGE2</p></div> })
    await screen.findByText('PAGE2')
    await waitFor(() => expect(screen.queryByText(/confirm your email/i)).toBeNull())
  })
})
