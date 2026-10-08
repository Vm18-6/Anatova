import { expect, test } from '@playwright/test'

// Privacy pages, the feedback box and account deletion, with a fresh account per test (never the shared demo users).
const PASSWORD = 'Qa-Test-Passw0rd!2026'

async function newUser(page: import('@playwright/test').Page, path: string) {
  const email = `qa.acct.${Date.now()}.${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await page.request.post('/api/auth/register', { data: { email, password: PASSWORD, full_name: 'QA Account', language: 'en', level: 'student' } })
  expect(res.ok(), `register failed: ${res.status()}`).toBeTruthy()
  await page.goto(path)
  return email
}

test.describe('privacy, feedback and account deletion', () => {
  test('privacy policy and terms are public and name the hosting providers', async ({ page }) => {
    await page.goto('/privacy')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await expect(page.getByText(/Render/).first()).toBeVisible()
    await page.goto('/terms')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  })

  test('sign-in links to the password reset page, unknown pages are real 404s, robots and sitemap are files', async ({ page, request }) => {
    await page.goto('/login')
    await page.getByRole('link', { name: 'Forgot your password?' }).click()
    await expect(page.getByRole('heading', { name: 'Reset your password' })).toBeVisible()
    const robots = await request.get('/robots.txt')
    expect(robots.headers()['content-type']).toContain('text/plain')
    expect(await robots.text()).toContain('Sitemap:')
    expect(await (await request.get('/sitemap.xml')).text()).toContain('/privacy')
    const missing = await request.get('/no-such-page')
    expect(missing.status()).toBe(404)
    await page.goto('/no-such-page')
    await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible()
  })

  test('a message sent through the feedback box shows up in the learner\'s own list', async ({ page }) => {
    await newUser(page, '/feedback')
    await page.locator('textarea').fill('The OSCE timer is hard to read on my phone.')
    await page.getByRole('button', { name: 'Send', exact: true }).click()
    await expect(page.getByText(/Your message was sent/)).toBeVisible()
    await expect(page.getByText('The OSCE timer is hard to read on my phone.')).toBeVisible()
  })

  test('the roadmap tab lists fixes and plans', async ({ page }) => {
    await newUser(page, '/feedback')
    await page.getByRole('tab', { name: 'Fixes and plans' }).click()
    await expect(page.getByRole('heading', { name: 'Planned' })).toBeVisible()
  })

  test('deleting the account needs the e-mail address and the password, then the sign-in stops working', async ({ page }) => {
    const email = await newUser(page, '/settings')
    await page.getByRole('button', { name: /Delete my account/ }).click()
    const confirm = page.getByRole('button', { name: 'Delete permanently' })
    await expect(confirm).toBeDisabled()
    await page.getByLabel('Type your email address to confirm').fill(email)
    await page.getByLabel('Password', { exact: true }).fill(PASSWORD)
    await expect(confirm).toBeEnabled()
    await confirm.click()
    await page.waitForURL((url) => !url.pathname.startsWith('/settings'))
    const login = await page.request.post('/api/auth/login', { data: { email, password: PASSWORD } })
    expect(login.status()).toBe(401)
  })
})
