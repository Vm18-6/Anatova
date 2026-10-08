import { expect, type Page } from '@playwright/test'

// Development-only accounts created by `python -m app.seed --demo`.
export const DEMO_PASSWORD = 'Demo-Passw0rd!2026'
export const USERS = { free: 'free@anatova.local', pro: 'pro@anatova.local', premium: 'premium@anatova.local' } as const

/** Sign in through the API (sets the httpOnly refresh cookie), then open a page - the app restores the session from the cookie. */
export async function loginAs(page: Page, plan: keyof typeof USERS, path = '/dashboard') {
  const res = await page.request.post('/api/auth/login', { data: { email: USERS[plan], password: DEMO_PASSWORD } })
  expect(res.ok(), `login as ${plan} failed: ${res.status()}`).toBeTruthy()
  // The tests change the interface language and theme of these long-lived demo accounts: every test starts from the same profile, whatever the last run left behind.
  const token = (await res.json()).access_token as string
  await page.request.put('/api/profile', { data: { language: 'en', theme: 'light' }, headers: { Authorization: `Bearer ${token}` } })
  await page.goto(path)
}

export async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
}
