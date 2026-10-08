import { expect, test, type Page } from '@playwright/test'

// QA end-to-end coverage of the manual subscription MVP. Registers fresh, isolated qa-* users through the API (not the
// shared demo accounts) so this spec never leaves state on free@/pro@/premium@anatova.local. Requires E2E_ADMIN_EMAIL /
// E2E_ADMIN_PASSWORD for the admin half (a temporary local QA admin account, not a real credential - see the QA report).
const QA_PASSWORD = 'Qa-Test-Passw0rd!2026'

async function registerAndOpen(page: Page, path = '/subscription') {
  const email = `qa.e2e.${Date.now()}.${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await page.request.post('/api/auth/register', { data: { email, password: QA_PASSWORD, full_name: 'QA E2E', language: 'en', level: 'student' } })
  expect(res.ok(), `register failed: ${res.status()}`).toBeTruthy()
  await page.goto(path)
  return email
}

const adminEmail = process.env.E2E_ADMIN_EMAIL
const adminPassword = process.env.E2E_ADMIN_PASSWORD

test.describe('manual subscription MVP - user side', () => {
  test('PRO: subscribe CTA, submit request, confirmation, persists after reload', async ({ page }) => {
    await registerAndOpen(page)
    await expect(page.getByRole('heading', { name: 'PRO', exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'PREMIUM', exact: true })).toBeVisible()
    const proCard = page.locator('.plan-card', { has: page.getByRole('heading', { name: 'PRO', exact: true }) })
    await proCard.getByRole('button', { name: 'Subscribe' }).click()
    await expect(page.getByRole('heading', { name: 'Contact to subscribe' })).toBeVisible()
    await page.getByRole('textbox', { name: /Message/ }).fill('QA E2E test message')
    await page.getByRole('button', { name: 'Send request' }).click()
    await expect(page.getByText(/Request sent\. Contact us/)).toBeVisible()
    await expect(page.getByText(/plan is now active/i)).toHaveCount(0)
    await page.getByRole('button', { name: 'Close', exact: true }).click()

    await page.reload()
    await expect(page.getByText(/pending review/i).first()).toBeVisible()
  })

  test('PREMIUM: a second isolated user can request PREMIUM independently', async ({ page }) => {
    await registerAndOpen(page)
    const premiumCard = page.locator('.plan-card', { has: page.getByRole('heading', { name: 'PREMIUM', exact: true }) })
    await premiumCard.getByRole('button', { name: 'Subscribe' }).click()
    await expect(page.getByRole('heading', { name: 'Contact to subscribe' })).toBeVisible()
    await page.getByRole('button', { name: 'Send request' }).click()
    await expect(page.getByText(/Request sent\. Contact us/)).toBeVisible()
  })
})

test.describe('manual subscription MVP - admin side', () => {
  test.skip(!adminEmail || !adminPassword, 'set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD (a temporary local QA admin) to run admin checks')

  test('admin sees a pending request, activates it, and it moves out of the pending list', async ({ page, context }) => {
    const userPage = await context.newPage()
    const userEmail = await registerAndOpen(userPage)
    const proCard = userPage.locator('.plan-card', { has: userPage.getByRole('heading', { name: 'PRO', exact: true }) })
    await proCard.getByRole('button', { name: 'Subscribe' }).click()
    await userPage.getByRole('button', { name: 'Send request' }).click()
    await expect(userPage.getByText(/Request sent\. Contact us/)).toBeVisible()

    const res = await page.request.post('/api/auth/login', { data: { email: adminEmail, password: adminPassword } })
    expect(res.ok(), `admin login failed: ${res.status()}`).toBeTruthy()
    await page.goto('/admin')
    await expect(page.getByRole('heading', { name: 'Administration' })).toBeVisible()
    await page.getByRole('tab', { name: 'Subscriptions' }).click()
    await expect(page.getByText(userEmail)).toBeVisible()
    const row = page.locator('tr', { hasText: userEmail })
    await row.getByRole('button', { name: 'Contacted' }).click()
    await expect(row.getByText('contacted')).toBeVisible()
    await row.getByRole('button', { name: 'Approve' }).click()
    await expect(page.getByRole('heading', { name: /Activate subscription/ })).toBeVisible()
    await page.getByRole('button', { name: 'Confirm activation' }).click()
    await expect(page.getByText(/Activated: PRO until/)).toBeVisible()
    await page.getByRole('button', { name: 'Close', exact: true }).click()
    await expect(page.locator('tr', { hasText: userEmail })).toHaveCount(0)  // left the "pending" filtered list

    await userPage.reload()
    await expect(userPage.getByText('Active').first()).toBeVisible()
    await expect(userPage.getByText(/pending review/i)).toHaveCount(0)
    await userPage.close()
  })

  test('admin can reject a request with a reason', async ({ page, context }) => {
    const userPage = await context.newPage()
    const userEmail = await registerAndOpen(userPage)
    const proCard = userPage.locator('.plan-card', { has: userPage.getByRole('heading', { name: 'PRO', exact: true }) })
    await proCard.getByRole('button', { name: 'Subscribe' }).click()
    await userPage.getByRole('button', { name: 'Send request' }).click()
    await expect(userPage.getByText(/Request sent\. Contact us/)).toBeVisible()

    const res = await page.request.post('/api/auth/login', { data: { email: adminEmail, password: adminPassword } })
    expect(res.ok()).toBeTruthy()
    await page.goto('/admin')
    await page.getByRole('tab', { name: 'Subscriptions' }).click()
    const row = page.locator('tr', { hasText: userEmail })
    await row.getByRole('button', { name: 'Reject' }).click()
    await expect(page.getByRole('heading', { name: /Reject request/ })).toBeVisible()
    await page.getByRole('textbox', { name: /Reason/ }).fill('QA E2E rejection reason')
    await page.getByRole('dialog').getByRole('button', { name: 'Reject' }).click()
    await expect(page.locator('tr', { hasText: userEmail })).toHaveCount(0)

    await userPage.reload()
    await expect(userPage.getByRole('button', { name: 'Subscribe' }).first()).toBeVisible()  // user can be asked to try again
    await userPage.close()
  })
})
