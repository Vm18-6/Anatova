import { expect, type Page } from '@playwright/test'

// Development-only accounts created by `python -m app.seed --demo`.
export const DEMO_PASSWORD = 'Demo-Passw0rd!2026'
export const USERS = { free: 'free@anatova.local', pro: 'pro@anatova.local', premium: 'premium@anatova.local' } as const

/** Sign in through the API (sets the httpOnly refresh cookie), then open a page - the app restores the session from the cookie. */
export async function loginAs(page: Page, plan: keyof typeof USERS, path = '/dashboard') {
  const res = await page.request.post('/api/auth/login', { data: { email: USERS[plan], password: DEMO_PASSWORD } })
  expect(res.ok(), `login as ${plan} failed: ${res.status()}`).toBeTruthy()
  await page.goto(path)
}

export async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
}
