import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { resetGoogleCache } from '../api/google'
import { AuthProvider, UiProvider } from '../state/app'

function open(path: string, lang = 'en', trialDays = 7) {
  localStorage.setItem('anatova-lang', lang)
  localStorage.setItem('anatova.session', '0')
  const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => Response.json({
    chat_enabled: false, google_client_id: '', email_verification_required: false, trial_days: trialDays,
  }))
  render(<MemoryRouter initialEntries={[path]}><UiProvider><AuthProvider><App /></AuthProvider></UiProvider></MemoryRouter>)
  return fetchSpy
}

beforeEach(() => { localStorage.clear(); resetGoogleCache() })
afterEach(() => { vi.restoreAllMocks(); localStorage.clear() })

describe('public question preview', () => {
  it('takes a signed-out landing visitor from a sample question to registration without creating an attempt', async () => {
    const fetchSpy = open('/')
    await userEvent.click(screen.getByRole('link', { name: 'Try a sample question' }))
    expect(await screen.findByRole('heading', { name: 'Sample clinical question' })).toBeInTheDocument()
    const confirm = screen.getByRole('button', { name: 'Confirm answer' })
    expect(confirm).toBeDisabled()
    expect(screen.queryByRole('link', { name: /NIDDK/ })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: 'Crohn disease' }))
    await userEvent.click(confirm)
    expect(screen.getByRole('region')).toHaveTextContent('Not quite. Acute appendicitis')
    expect(screen.getByRole('region')).toHaveTextContent('Loss of appetite')
    expect(screen.getByRole('heading', { name: 'Not quite. Acute appendicitis' })).toHaveFocus()
    expect(screen.getByRole('link', { name: /NIDDK/ })).toHaveAttribute('href', expect.stringContaining('niddk.nih.gov'))
    expect(fetchSpy.mock.calls.map(([url]) => String(url))).toEqual(['/api/auth/config'])
    await userEvent.click(screen.getByRole('link', { name: 'Create an account to keep practicing' }))
    expect(await screen.findByRole('button', { name: 'Create account' })).toBeInTheDocument()
  })

  it('supports direct entry and a correct answer in Arabic RTL', async () => {
    open('/preview', 'ar')
    expect(await screen.findByRole('heading', { name: 'سؤال سريري تجريبي' })).toBeInTheDocument()
    expect(document.documentElement).toHaveAttribute('dir', 'rtl')
    await userEvent.click(screen.getByRole('radio', { name: 'التهاب الزائدة الدودية الحاد' }))
    await userEvent.click(screen.getByRole('button', { name: 'تأكيد الإجابة' }))
    expect(screen.getByRole('region')).toHaveTextContent('صحيح')
    expect(screen.getByRole('link', { name: 'أنشئ حسابًا لمواصلة التدريب' })).toHaveAttribute('href', '/register')
  })

  it.each([[7, '7 أيام'], [30, '30 يومًا']])('uses a natural Arabic trial duration for %i days on signup', async (days, duration) => {
    open('/register', 'ar', days)
    expect(await screen.findByText(/خلال الفترة التجريبية المفتوحة/)).toHaveTextContent(`لمدة ${duration}`)
    expect(screen.getByRole('combobox', { name: 'مرحلتك الدراسية أو المهنية' })).toBeInTheDocument()
  })
})
