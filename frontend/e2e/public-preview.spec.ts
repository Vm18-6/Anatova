import { join } from 'node:path'
import { expect, test } from '@playwright/test'

test('public preview at mobile width does not solicit an account or a payment', async ({ browser, baseURL }) => {
  test.skip(process.env.PUBLIC_PREVIEW_ONLY !== 'true' || !baseURL || new URL(baseURL).hostname !== '127.0.0.1', 'requires local preview deployment')
  const ctx = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 } })
  try {
    const page = await ctx.newPage()
    await page.goto('/')
    await expect(page.getByText(/free public preview/)).toBeVisible()
    await expect(page.locator('a[href="/register"]')).toHaveCount(0)
    if (process.env.E2E_SCREENSHOT_DIR) await page.screenshot({ path: join(process.env.E2E_SCREENSHOT_DIR, 'anatova-preview-home-390.png'), fullPage: true })
    await page.goto('/register')
    await expect(page).toHaveURL(/\/preview$/)
    await page.locator('input[value="b"]').check()
    await page.locator('form button[type=submit]').click()
    await expect(page.locator('#preview-result')).toContainText('Acute appendicitis')
    await expect(page.locator('a[href="/register"]')).toHaveCount(0)
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    if (process.env.E2E_SCREENSHOT_DIR) await page.screenshot({ path: join(process.env.E2E_SCREENSHOT_DIR, 'anatova-preview-answer-390.png'), fullPage: true })
    await page.goto('/login')
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible()
    await expect(page.locator('a[href="/register"]')).toHaveCount(0)
  } finally { await ctx.close() }
})
