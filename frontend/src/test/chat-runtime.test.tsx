import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Profile, User } from '../api/types'
import { ToastProvider } from '../components/ui'
import App from '../App'
import { AuthProvider, UiProvider } from '../state/app'

// The chat switch and the announcement that an administrator sets in Admin > Settings arrive in the public config; no rebuild is needed.

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const PROFILE: Profile = {
  full_name: 'Dr Test', level: 'student', specialty: '', language: 'en', learning_style: 'balanced', country: '', target_exam: '', exam_date: null, theme: 'light',
  daily_goal_minutes: 60, preferences: { onboarded: true }, university: '', avatar_url: '',
}
const ME: User = {
  id: 'u1', email: 'a@b.co', role: 'student', profile: PROFILE, auth: { has_password: true, google_linked: false, email_verified: true },
  entitlements: { plan: 'PREMIUM', features: ['chat', 'chat_history', 'question_bank', 'exams'], planned: [], quotas: { chat: { limit: 150, used: 3 } } },
}

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllEnvs(); localStorage.clear() })

describe('settings from the server', () => {
  it('the chat appears and the announcement shows although the build switch is off', async () => {
    vi.stubEnv('VITE_ENABLE_CHAT', 'false')
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const path = new URL(String(input), 'http://x').pathname.replace(/^\/api/, '')
      if (path === '/auth/config') return json({ google_client_id: '', registration_enabled: true, chat_enabled: true, announcement: { text: 'Maintenance tonight at 22:00', tone: 'warn' } })
      if (path === '/auth/refresh') return json({ access_token: 't' })
      if (path === '/auth/me') return json(ME)
      if (path === '/dashboard/summary') return json({ entitlements: ME.entitlements, recent_conversations: [] })
      return json({ items: [] })
    })
    render(<MemoryRouter initialEntries={['/dashboard']}><UiProvider><AuthProvider><ToastProvider><App /></ToastProvider></AuthProvider></UiProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getAllByRole('link', { name: 'AI Tutor' }).length).toBeGreaterThan(0), { timeout: 8000 })
    expect(screen.getByText('Maintenance tonight at 22:00')).toBeInTheDocument()
  })
})
