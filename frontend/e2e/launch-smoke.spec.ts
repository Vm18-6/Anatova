import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

// Isolated launch rehearsal only. The runner captures generated mail locally instead of calling a provider.
test('new learner verifies email and receives paid access after admin activation', async ({ browser, baseURL }) => {
  const mailDir = process.env.E2E_CAPTURED_MAIL_DIR
  const adminEmail = process.env.E2E_ADMIN_EMAIL
  const adminPassword = process.env.E2E_ADMIN_PASSWORD
  test.skip(!mailDir || !adminEmail || !adminPassword || !baseURL || new URL(baseURL).hostname !== '127.0.0.1', 'requires an isolated localhost stack with captured mail and a test administrator')
  const learner = await browser.newContext({ baseURL, locale: 'en-US', viewport: { width: 390, height: 844 } })
  const staff = await browser.newContext({ baseURL, locale: 'en-US' })
  learner.setDefaultTimeout(10_000)
  staff.setDefaultTimeout(10_000)
  const email = `launch.${Date.now()}@example.com`
  const password = 'Launch-Qa-Passw0rd!'
  try {
    const page = await learner.newPage()
    await page.goto('/register')
    await page.getByLabel('Full name').fill('Launch QA')
    await page.getByLabel('Email', { exact: true }).fill(email)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: 'Create account' }).click()
    await expect(page.getByRole('heading', { name: 'Check your inbox' })).toBeVisible()
    if (process.env.E2E_SCREENSHOT_DIR) await page.screenshot({ path: join(process.env.E2E_SCREENSHOT_DIR, 'anatova-signup-verify.png'), fullPage: true })

    const mail = join(mailDir!, `${email}.txt`)
    await expect.poll(() => readFile(mail, 'utf8').catch(() => '')).toContain('/verify-email#token=')
    const text = await readFile(mail, 'utf8')
    const link = text.match(/http:\/\/127\.0\.0\.1:\d+\/verify-email#token=[A-Za-z0-9._-]+/)?.[0]
    expect(link).toBeTruthy()
    await page.goto(link!)
    await expect(page.getByText('Your email is confirmed. Thank you!')).toBeVisible()
    const secondTab = await learner.newPage()
    await Promise.all([page.goto('/lessons'), secondTab.goto('/subscription')])
    await expect(secondTab.getByRole('heading', { name: 'Subscription', level: 1 })).toBeVisible()
    await secondTab.close()
    await expect(page.getByRole('heading', { name: 'Interactive lessons', exact: true })).toBeVisible()
    await expect(page.getByText(/There is no lesson yet/)).toBeVisible()
    await expect(page.locator('a.lesson-card')).toHaveCount(0)
    await page.goto('/subjects')
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await page.goto('/cases')
    await expect(page.getByText('This feature is part of PREMIUM')).toBeVisible()

    await page.goto('/subscription')
    const card = page.locator('.plan-card').filter({ has: page.getByRole('heading', { name: 'PREMIUM', exact: true }) })
    await card.getByRole('button', { name: 'Subscribe' }).click()
    await expect(page.getByRole('radio', { name: 'Email' })).toBeChecked()
    if (process.env.DAILY_FX_PRICING === 'true') {
      await expect(page.getByRole('radio', { name: / RUB$/ })).toBeChecked()
      await page.getByRole('radio', { name: / EGP$/ }).check()
      if (process.env.E2E_SCREENSHOT_DIR) await page.getByRole('dialog').screenshot({ path: join(process.env.E2E_SCREENSHOT_DIR, 'anatova-fx-quote-390.png') })
    }
    await page.getByRole('button', { name: 'Send request' }).click()
    await expect(page.getByText('Request sent. Contact us to complete payment.')).toBeVisible()
    await expect(page.getByRole('dialog').getByRole('link', { name: 'Continue via Email' })).toHaveAttribute('href', 'mailto:billing@example.test')
    if (process.env.E2E_SCREENSHOT_DIR) await page.getByRole('dialog').screenshot({ path: join(process.env.E2E_SCREENSHOT_DIR, 'anatova-payment-handoff.png') })
    await page.reload()
    await expect(page.getByRole('link', { name: 'Continue via Email' })).toBeVisible()
    // Do not navigate to the external channel or make a payment. Approval below represents an already verified test payment.
    const admin = await staff.newPage()
    await admin.goto('/login')
    await admin.getByLabel('Email', { exact: true }).fill(adminEmail!)
    await admin.getByLabel('Password', { exact: true }).fill(adminPassword!)
    await admin.getByRole('button', { name: 'Sign in' }).click()
    await expect(admin).toHaveURL(/\/dashboard$/)
    await admin.goto('/admin')
    await admin.getByRole('tab', { name: 'Subscriptions' }).click()
    const req = admin.locator('tr', { hasText: email })
    await req.getByRole('button', { name: 'Approve' }).click()
    await admin.getByRole('button', { name: 'Confirm activation' }).click()
    await expect(admin.getByText(/Activated: PREMIUM until/)).toBeVisible()
    await page.reload()
    await expect(page.getByText(/Active until/)).toBeVisible()
    await expect(card.getByRole('button', { name: 'Renew plan' })).toBeEnabled()
    if (process.env.E2E_SCREENSHOT_DIR) await page.screenshot({ path: join(process.env.E2E_SCREENSHOT_DIR, 'anatova-paid-active.png'), fullPage: true })
    await page.goto('/cases')
    await expect(page.getByRole('heading', { name: 'Clinical cases', exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Start case' }).first()).toBeVisible()
    await expect(page.getByText('This feature is part of PREMIUM')).toHaveCount(0)
    await page.locator('select[aria-label="Language"]').selectOption('ar')
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
    await expect(page.locator(".sidebar")).not.toBeVisible()
    await expect(page.getByText('الواجهة متاحة بالعربية، لكن معظم المواد الدراسية بالإنجليزية أو الروسية.')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'الحالات السريرية', exact: true })).toBeVisible()
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    if (process.env.E2E_SCREENSHOT_DIR) await page.screenshot({ path: join(process.env.E2E_SCREENSHOT_DIR, 'anatova-arabic-cases-390.png'), fullPage: false })
    const publicRtl = await browser.newContext({ baseURL, locale: 'ar-EG', viewport: { width: 390, height: 844 } })
    const arabicRegister = await publicRtl.newPage()
    await arabicRegister.addInitScript(() => localStorage.setItem('anatova-lang', 'ar'))
    await arabicRegister.goto('/register')
    await expect(arabicRegister.locator('html')).toHaveAttribute('lang', 'ar')
    if (process.env.E2E_SCREENSHOT_DIR) await arabicRegister.screenshot({ path: join(process.env.E2E_SCREENSHOT_DIR, 'anatova-arabic-register-390.png'), fullPage: false })
    await publicRtl.close()
  } finally {
    await learner.close()
    await staff.close()
  }
})
