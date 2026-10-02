import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetGoogleCache } from '../api/google'
import { EXPLAIN_DEFAULT, completeness, explainFromProfile, explainToBody } from '../api/explainPrefs'
import type { Profile, User } from '../api/types'
import { ToastProvider } from '../components/ui'
import Account from '../pages/Account'
import { Login, Register } from '../pages/Auth'
import Welcome from '../pages/Welcome'
import { AuthProvider, UiProvider } from '../state/app'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const PROFILE: Profile = {
  full_name: 'Dr Test', level: 'student', specialty: '', language: 'en', learning_style: 'balanced', country: '', target_exam: '', exam_date: null, theme: 'light',
  daily_goal_minutes: 60, preferences: {}, university: '', avatar_url: '',
}
const ME = (over: Partial<User> = {}, profile: Partial<Profile> = {}): User => ({
  id: 'u1', email: 'a@b.co', role: 'student', profile: { ...PROFILE, ...profile },
  auth: { has_password: true, google_linked: false, email_verified: false },
  entitlements: { plan: 'PREMIUM', features: ['chat'], planned: [], quotas: {} }, ...over,
})

interface Calls { method: string; path: string; body: Record<string, unknown> }
function setup(opts: { me?: User | null; google?: string; handler?: (c: Calls) => Response | undefined; route: string }) {
  const calls: Calls[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = new URL(String(input), 'http://x').pathname.replace(/^\/api/, '')
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {}
    const c = { method: init?.method ?? 'GET', path, body }
    calls.push(c)
    const custom = opts.handler?.(c)
    if (custom) return custom
    if (path === '/auth/config') return json({ google_client_id: opts.google ?? '', registration_enabled: true })
    if (path === '/auth/refresh') return opts.me ? json({ access_token: 't' }) : json({ detail: 'no' }, 401)
    if (path === '/auth/me') return json(opts.me)
    if (path === '/profile' && c.method === 'PUT') return json({})
    return json({ detail: 'not mocked' }, 404)
  })
  const utils = render(
    <MemoryRouter initialEntries={[opts.route]}>
      <UiProvider><AuthProvider><ToastProvider>
        <Routes>
          <Route path="/login" element={<Login />} /><Route path="/register" element={<Register />} />
          <Route path="/welcome" element={<Welcome />} /><Route path="/dashboard" element={<div>DASHBOARD</div>} />
          <Route path="/profile" element={<Account mode="profile" />} /><Route path="/settings" element={<Account mode="settings" />} />
        </Routes>
      </ToastProvider></AuthProvider></UiProvider>
    </MemoryRouter>,
  )
  return { calls, ...utils }
}

/** A stand-in for Google's script: records initialisation and lets a test "click" the button. */
function fakeGoogle() {
  const g = { init: null as null | { client_id: string; callback: (r: { credential?: string }) => void }, rendered: 0 }
  window.google = { accounts: { id: { initialize: (o) => { g.init = o }, renderButton: (el) => { g.rendered++; const b = document.createElement('button'); b.textContent = 'Google says continue'; el.appendChild(b) } } } }
  return g
}

beforeEach(() => { localStorage.clear(); resetGoogleCache(); delete window.google })
afterEach(() => { vi.restoreAllMocks(); localStorage.clear(); delete window.google })

describe('Continue with Google', () => {
  it('shows nothing when the server has no Google client id', async () => {
    const { calls } = setup({ me: null, route: '/login' })
    await screen.findByRole('button', { name: 'Sign in' })
    await waitFor(() => expect(calls.some((c) => c.path === '/auth/config')).toBe(true))
    expect(screen.queryByTestId('google-button')).toBeNull()
    expect(screen.queryByRole('separator')).toBeNull()
    expect(document.querySelector('script[src*="accounts.google.com"]')).toBeNull()
  })

  it('renders Google’s button on the login page and signs in with the credential', async () => {
    const g = fakeGoogle()
    const { calls } = setup({
      me: null, google: 'cid.apps.googleusercontent.com', route: '/login',
      handler: (c) => (c.path === '/auth/google' ? json({ access_token: 'tok', user: ME() }) : undefined),
    })
    expect(await screen.findByText('Google says continue')).toBeInTheDocument()
    expect(g.init?.client_id).toBe('cid.apps.googleusercontent.com')
    expect(screen.getByRole('separator')).toHaveTextContent('or')
    g.init!.callback({ credential: 'google-id-token-123' })
    expect(await screen.findByText('DASHBOARD')).toBeInTheDocument()
    const post = calls.find((c) => c.path === '/auth/google')!
    expect(post.body).toEqual({ credential: 'google-id-token-123', language: 'en' })
  })

  it('shows the server message when an email/password account already exists', async () => {
    const g = fakeGoogle()
    setup({
      me: null, google: 'cid.apps.googleusercontent.com', route: '/register',
      handler: (c) => (c.path === '/auth/google' ? json({ detail: 'An account with this email already exists. Sign in with your password, then connect Google in Settings.' }, 409) : undefined),
    })
    await screen.findByText('Google says continue')
    g.init!.callback({ credential: 'tok-409-xxxxxxxxxxxx' })
    expect(await screen.findByRole('alert')).toHaveTextContent(/connect Google in Settings/)
    expect(screen.queryByText('DASHBOARD')).toBeNull()
  })

  it('falls back to email and password with a notice when Google’s script cannot load', async () => {
    const append = vi.spyOn(document.head, 'appendChild').mockImplementation((node) => { queueMicrotask(() => (node as HTMLScriptElement).onerror?.(new Event('error'))); return node })
    setup({ me: null, google: 'cid.apps.googleusercontent.com', route: '/login' })
    expect(await screen.findByText(/Google sign-in could not be loaded/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    append.mockRestore()
  })
})

describe('explanation preference helpers', () => {
  it('maps a stored profile to the form and back to a PUT body', () => {
    const v = explainFromProfile({ learning_style: 'visual', preferences: { answer_depth: 'exam', tone: 'socratic', analogies: true, voice: false } })
    expect(v).toEqual({ ...EXPLAIN_DEFAULT, learning_style: 'visual', answer_depth: 'exam', tone: 'socratic', analogies: true })
    expect(explainToBody(v)).toEqual({ learning_style: 'visual', preferences: { answer_depth: 'exam', tone: 'socratic', analogies: true, mnemonics: false, clinical_examples: false, check_understanding: false } })
    expect(explainToBody(EXPLAIN_DEFAULT).preferences).toMatchObject({ answer_depth: null, tone: null })  // null clears a saved choice
  })
  it('ignores corrupt stored values instead of crashing', () => {
    expect(explainFromProfile({ learning_style: 'x', preferences: { answer_depth: 'infinite', tone: 5, analogies: 'yes' } })).toEqual(EXPLAIN_DEFAULT)
  })
  it('reports profile completeness and what is missing', () => {
    expect(completeness(PROFILE, EXPLAIN_DEFAULT)).toMatchObject({ pct: 14 })
    const full = { ...PROFILE, specialty: 'x', university: 'y', country: 'z', target_exam: 'USMLE', exam_date: '2027-01-01' }
    expect(completeness(full, { ...EXPLAIN_DEFAULT, tone: 'friendly' })).toEqual({ pct: 100, missing: [] })
  })
})

describe('profile page', () => {
  it('shows the identity header with badges and completeness', async () => {
    setup({ me: ME({ auth: { has_password: false, google_linked: true, email_verified: true } }, { avatar_url: '' }), route: '/profile' })
    expect(await screen.findByRole('heading', { name: 'Dr Test' })).toBeInTheDocument()
    expect(screen.getByText('Google')).toBeInTheDocument()
    expect(screen.getByText('Verified email')).toBeInTheDocument()
    expect(screen.getByText('Profile 14% complete')).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '14')
  })

  it('lets the learner choose how answers are explained and saves it', async () => {
    const { calls } = setup({ me: ME(), route: '/profile' })
    await userEvent.click(await screen.findByRole('tab', { name: 'How I learn' }))
    const save = screen.getByRole('button', { name: 'Save' })
    expect(save).toBeDisabled()  // nothing changed yet
    await userEvent.click(screen.getByRole('radio', { name: /Exam ready/ }))
    await userEvent.click(screen.getByRole('radio', { name: /Socratic/ }))
    await userEvent.click(screen.getByRole('radio', { name: /Tables & lists/ }))
    await userEvent.click(screen.getByRole('checkbox', { name: /Mnemonics/ }))
    expect(screen.getByText(/Your answers will be: exam ready · tables & lists · socratic · mnemonics\./)).toBeInTheDocument()
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument()
    await userEvent.click(save)
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT' && c.path === '/profile')).toBe(true))
    const put = calls.find((c) => c.method === 'PUT' && c.path === '/profile')!
    expect(put.body).toMatchObject({ learning_style: 'visual', preferences: { answer_depth: 'exam', tone: 'socratic', mnemonics: true, analogies: false } })
  })

  it('saves personal details including university', async () => {
    const { calls } = setup({ me: ME(), route: '/profile' })
    await userEvent.type(await screen.findByLabelText('University / institution'), 'Cairo University')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')!.body).toMatchObject({ university: 'Cairo University', full_name: 'Dr Test' })
  })

  it('shows a server error when saving fails', async () => {
    setup({ me: ME(), route: '/profile', handler: (c) => (c.method === 'PUT' ? json({ detail: 'Invalid value for tone' }, 422) : undefined) })
    await userEvent.click(await screen.findByRole('tab', { name: 'How I learn' }))
    await userEvent.click(screen.getByRole('radio', { name: /Friendly/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid value for tone')
  })
})

describe('onboarding for new Google accounts', () => {
  const NEW = () => ME({ auth: { has_password: false, google_linked: true, email_verified: true } }, { preferences: { onboarded: false } })

  it('walks through two steps and saves the choices with onboarded=true', async () => {
    const { calls } = setup({ me: NEW(), route: '/welcome' })
    expect(await screen.findByRole('heading', { name: 'Welcome to ANATOVA' })).toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText('Training level'), 'resident')
    await userEvent.type(screen.getByLabelText('University / institution'), 'Charité')
    await userEvent.click(screen.getByRole('button', { name: 'Next' }))
    await userEvent.click(screen.getByRole('radio', { name: /Deep academic/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Start learning' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')!.body).toMatchObject({ level: 'resident', university: 'Charité', preferences: { answer_depth: 'deep', onboarded: true } })
  })

  it('can be skipped, which only records that onboarding is done', async () => {
    const { calls } = setup({ me: NEW(), route: '/welcome' })
    await userEvent.click(await screen.findByRole('button', { name: 'Skip for now' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')!.body).toEqual({ preferences: { onboarded: true } })
  })

  it('sends people who already finished it straight to the dashboard', async () => {
    setup({ me: ME(), route: '/welcome' })
    expect(await screen.findByText('DASHBOARD')).toBeInTheDocument()
  })
})

describe('settings: connected accounts and security', () => {
  it('a Google-only account must set a password (no current password asked) and cannot disconnect Google yet', async () => {
    const { calls } = setup({
      me: ME({ auth: { has_password: false, google_linked: true, email_verified: true } }), route: '/settings',
      handler: (c) => (c.path === '/auth/change-password' || c.path === '/auth/logout' ? json({ ok: true }) : undefined),
    })
    expect(await screen.findByRole('heading', { name: 'Set a password' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Current password')).toBeNull()
    expect(screen.getByRole('button', { name: 'Disconnect' })).toBeDisabled()
    expect(screen.getByText(/Set a password below first/)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText(/^New password/), 'Str0ng-Passw0rd!')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/auth/change-password')).toBe(true))
    expect(calls.find((c) => c.path === '/auth/change-password')!.body).toEqual({ current_password: '', new_password: 'Str0ng-Passw0rd!' })
  })

  it('connects Google for a password account', async () => {
    const g = fakeGoogle()
    const { calls } = setup({
      me: ME(), google: 'cid.apps.googleusercontent.com', route: '/settings',
      handler: (c) => (c.path === '/auth/google/link' ? json(ME({ auth: { has_password: true, google_linked: true, email_verified: true } })) : undefined),
    })
    await screen.findByText('Google says continue')
    expect(screen.getByText('Not connected')).toBeInTheDocument()
    g.init!.callback({ credential: 'link-credential-xxxxxxxx' })
    await waitFor(() => expect(calls.some((c) => c.path === '/auth/google/link')).toBe(true))
    expect(calls.find((c) => c.path === '/auth/google/link')!.body).toEqual({ credential: 'link-credential-xxxxxxxx' })
  })

  it('disconnects Google when a password exists', async () => {
    const { calls } = setup({
      me: ME({ auth: { has_password: true, google_linked: true, email_verified: true } }), route: '/settings',
      handler: (c) => (c.method === 'DELETE' ? json(ME()) : undefined),
    })
    await userEvent.click(await screen.findByRole('button', { name: 'Disconnect' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/auth/google')).toBe(true))
  })

  it('signs out on every device', async () => {
    const { calls } = setup({
      me: ME(), route: '/settings',
      handler: (c) => (c.path === '/auth/logout-all' || c.path === '/auth/logout' ? json({ ok: true }) : undefined),
    })
    const section = (await screen.findByRole('heading', { name: 'Sessions' })).closest('section')!
    await userEvent.click(within(section).getByRole('button', { name: 'Sign out on all devices' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/auth/logout-all')).toBe(true))
  })
})
