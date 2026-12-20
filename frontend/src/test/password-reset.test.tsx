import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { refreshSession } from '../api/client'
import { resetGoogleCache } from '../api/google'
import { ToastProvider } from '../components/ui'
import { ForgotPassword, Login, ResetPassword } from '../pages/Auth'
import NotFound from '../pages/NotFound'
import { AuthProvider, UiProvider } from '../state/app'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function mount(route: string, handler: (path: string, body: Record<string, unknown>) => Response | undefined = () => undefined) {
  const calls: { path: string; body: Record<string, unknown> }[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = new URL(String(input), 'http://x').pathname.replace(/^\/api/, '')
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {}
    calls.push({ path, body })
    const custom = handler(path, body)
    if (custom) return custom
    if (path === '/auth/config') return json({ google_client_id: '', registration_enabled: true, email_enabled: true, email_verification_required: false, support_email: '' })
    if (path === '/auth/refresh') return json({ detail: 'no' }, 401)
    return json({ detail: 'not mocked' }, 404)
  })
  render(
    <MemoryRouter initialEntries={[route]}>
      <UiProvider><AuthProvider><ToastProvider>
        <Routes>
          <Route path="/login" element={<Login />} /><Route path="/forgot-password" element={<ForgotPassword />} /><Route path="/reset-password" element={<ResetPassword />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </ToastProvider></AuthProvider></UiProvider>
    </MemoryRouter>,
  )
  return calls
}

afterEach(() => { vi.restoreAllMocks(); localStorage.clear(); resetGoogleCache() })

describe('forgotten password', () => {
  it('the sign-in page links to it', async () => {
    mount('/login')
    expect(await screen.findByRole('link', { name: 'Forgot your password?' })).toHaveAttribute('href', '/forgot-password')
  })

  it('asks for the link and then says the same thing whatever the answer was', async () => {
    const calls = mount('/forgot-password', (path) => (path === '/auth/password-reset/request' ? json({ ok: true }) : undefined))
    await userEvent.type(await screen.findByLabelText('Email'), 'a@b.co')
    await userEvent.click(screen.getByRole('button', { name: 'Send the link' }))
    expect(await screen.findByText(/If an account with this address exists/)).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/auth/password-reset/request')?.body).toEqual({ email: 'a@b.co' })
  })

  it('sets the new password with the token from the link and offers the sign-in', async () => {
    const calls = mount('/reset-password#token=abc.def.ghi', (path) => (path === '/auth/password-reset/confirm' ? json({ ok: true }) : undefined))
    await userEvent.type(await screen.findByLabelText(/New password/), 'Brand-New-Passw0rd!')
    await userEvent.click(screen.getByRole('button', { name: 'Choose a new password' }))
    expect(await screen.findByText('Your password was changed. You can sign in now.')).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/auth/password-reset/confirm')?.body).toEqual({ token: 'abc.def.ghi', password: 'Brand-New-Passw0rd!' })
  })

  it('shows the server\'s refusal for an expired link and a missing token', async () => {
    mount('/reset-password?token=old.old.old', (path) => (path === '/auth/password-reset/confirm' ? json({ detail: 'This link is invalid or has expired. Ask for a new one.' }, 400) : undefined))
    await userEvent.type(await screen.findByLabelText(/New password/), 'Brand-New-Passw0rd!')
    await userEvent.click(screen.getByRole('button', { name: 'Choose a new password' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid or has expired/)
  })

  it('a page without a token says so', async () => {
    mount('/reset-password')
    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid or has expired/)
  })
})

describe('page not found', () => {
  it('says so and leads home', async () => {
    mount('/no-such-page')
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go to the home page' })).toHaveAttribute('href', '/')
  })
})

describe('the signed-out hint', () => {
  it('a visitor who ended signed out is not sent to /auth/refresh again', async () => {
    const calls = mount('/no-such-page')
    await waitFor(() => expect(calls.some((c) => c.path === '/auth/refresh')).toBe(true))  // first visit: try once, get the 401
    const before = calls.filter((c) => c.path === '/auth/refresh').length
    expect(localStorage.getItem('anatova.session')).toBe('0')
    expect(await refreshSession()).toBe(false)
    expect(calls.filter((c) => c.path === '/auth/refresh').length).toBe(before)
  })
})

describe('the CAPTCHA', () => {
  it('holds the sign-up button until the widget gives a token, and sends the token', async () => {
    resetGoogleCache()  // the public config is fetched once per page: this test needs its own answer
    let callback: (t: string) => void = () => undefined
    ;(window as unknown as { turnstile: unknown }).turnstile = { render: (_el: HTMLElement, o: { callback: (t: string) => void }) => { callback = o.callback; return 'w1' }, reset: vi.fn(), remove: vi.fn() }
    const calls: { path: string; body: Record<string, unknown> }[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const path = new URL(String(input), 'http://x').pathname.replace(/^\/api/, '')
      calls.push({ path, body: init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {} })
      if (path === '/auth/config') return json({ google_client_id: '', registration_enabled: true, email_enabled: false, email_verification_required: false, support_email: '', captcha_site_key: 'site-key' })
      if (path === '/auth/refresh') return json({ detail: 'no' }, 401)
      if (path === '/auth/register') return json({ detail: 'stop' }, 400)
      return json({}, 404)
    })
    const { Register } = await import('../pages/Auth')
    render(<MemoryRouter initialEntries={['/register']}><UiProvider><AuthProvider><ToastProvider><Routes><Route path="/register" element={<Register />} /></Routes></ToastProvider></AuthProvider></UiProvider></MemoryRouter>)
    const submit = await screen.findByRole('button', { name: 'Create account' })
    await waitFor(() => expect(submit).toBeDisabled())
    await userEvent.type(screen.getByLabelText('Full name'), 'Dr C')
    await userEvent.type(screen.getByLabelText('Email'), 'c@x.co')
    await userEvent.type(screen.getByLabelText(/^Password/), 'Captcha-Passw0rd!2026')
    expect(submit).toBeDisabled()
    callback('solved-token')
    await waitFor(() => expect(submit).toBeEnabled())
    await userEvent.click(submit)
    await waitFor(() => expect(calls.find((c) => c.path === '/auth/register')?.body.captcha_token).toBe('solved-token'))
    delete (window as unknown as { turnstile?: unknown }).turnstile
    resetGoogleCache()
  })
})
