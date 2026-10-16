import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Profile, User } from '../api/types'
import { ToastProvider } from '../components/ui'
import App from '../App'
import { AuthProvider, UiProvider } from '../state/app'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const PROFILE: Profile = {
  full_name: 'Dr Test', level: 'student', specialty: '', language: 'en', learning_style: 'balanced', country: '', target_exam: '', exam_date: null, theme: 'light',
  daily_goal_minutes: 60, preferences: { onboarded: true }, university: '', avatar_url: '',
}
const ME: User = {
  id: 'u1', email: 'a@b.co', role: 'student', profile: PROFILE, auth: { has_password: true, google_linked: false, email_verified: true },
  entitlements: { plan: 'PREMIUM', features: ['chat', 'chat_history', 'question_bank', 'exams', 'cases', 'search'], planned: [], quotas: { chat: { limit: 150, used: 3 } } },
}

/** The real App for a signed-in learner; every request the browser would make is recorded. */
function openApp(route: string) {
  const paths: string[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const path = new URL(String(input), 'http://x').pathname.replace(/^\/api/, '')
    paths.push(path)
    if (path === '/auth/config') return json({ google_client_id: '', registration_enabled: true })
    if (path === '/auth/refresh') return json({ access_token: 't' })
    if (path === '/auth/me') return json(ME)
    if (path === '/dashboard/summary') return json({ entitlements: ME.entitlements, recent_conversations: [{ id: 'c1', title: 'An old chat', updated_at: '2026-10-01T00:00:00Z' }] })
    if (path === '/conversations' || path.startsWith('/conversations/')) return json({ items: [], total: 0, messages: [] })
    return json({ items: [] })
  })
  render(<MemoryRouter initialEntries={[route]}><UiProvider><AuthProvider><ToastProvider><App /></ToastProvider></AuthProvider></UiProvider></MemoryRouter>)
  return paths
}

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllEnvs(); localStorage.clear() })

describe('the AI chat switch (VITE_ENABLE_CHAT)', () => {
  it('off: the menu has no chat entry, /tutor goes to the dashboard, and no chat request is made', async () => {
    vi.stubEnv('VITE_ENABLE_CHAT', 'false')
    const paths = openApp('/tutor/c1')
    await waitFor(() => expect(screen.getByRole('heading', { name: /Hello/ })).toBeInTheDocument(), { timeout: 8000 })
    expect(screen.queryByRole('link', { name: 'AI Tutor' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Conversations' })).toBeNull()
    expect(screen.queryByText('Recent conversations')).toBeNull()
    expect(screen.queryByText('An old chat')).toBeNull()
    expect(screen.getAllByRole('link', { name: 'MCQs' }).length).toBeGreaterThan(0)  // the other features stay
    expect(paths.some((p) => p.startsWith('/chat') || p.startsWith('/conversations'))).toBe(false)
  })

  it('off: /conversations also goes to the dashboard', async () => {
    vi.stubEnv('VITE_ENABLE_CHAT', 'false')
    const paths = openApp('/conversations')
    await waitFor(() => expect(screen.getByRole('heading', { name: /Hello/ })).toBeInTheDocument(), { timeout: 8000 })
    expect(paths.some((p) => p.startsWith('/conversations'))).toBe(false)
  })

  it('on: the same app shows the chat entries and the recent conversations', async () => {
    vi.stubEnv('VITE_ENABLE_CHAT', 'true')
    openApp('/dashboard')
    await waitFor(() => expect(screen.getByText('An old chat')).toBeInTheDocument())
    expect(screen.getAllByRole('link', { name: 'AI Tutor' }).length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: 'Conversations', exact: true })).toBeInTheDocument()
  })
})

describe('the landing page with the switch off', () => {
  it('the landing copy does not mention the chat', async () => {
    vi.stubEnv('VITE_ENABLE_CHAT', 'false')
    openApp('/')
    await waitFor(() => expect(screen.getByRole('heading', { level: 1 }).textContent).toContain('Medical exam preparation'))
    expect(screen.queryByText('Cited answers')).toBeNull()
    expect(document.body.textContent).not.toMatch(/Ask anything|medical tutor/i)
  })
})
