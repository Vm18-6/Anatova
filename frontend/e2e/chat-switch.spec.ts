import { expect, test } from '@playwright/test'
import { loginAs } from './helpers'

// The AI chat is switched by VITE_ENABLE_CHAT when the web app is built (src/features.ts). E2E_CHAT=on says the build under test has it on.
const ON = process.env.E2E_CHAT === 'on'

test.describe(ON ? 'AI chat switched on' : 'AI chat switched off', () => {
  test('the menu, the dashboard and the subjects page', async ({ page }) => {
    await loginAs(page, 'premium', '/dashboard')
    const tutor = page.getByRole('link', { name: 'AI Tutor', exact: true })
    const history = page.getByRole('link', { name: 'Conversations', exact: true })
    if (ON) { await expect(tutor.first()).toBeVisible(); await expect(history).toBeVisible(); return }
    await expect(page.getByRole('heading', { name: /Hello, Premium/ })).toBeVisible()
    await expect(tutor).toHaveCount(0)
    await expect(history).toHaveCount(0)
    await expect(page.getByText('Recent conversations')).toHaveCount(0)
    await expect(page.getByText('AI chat')).toHaveCount(0)  // the daily-usage row
    await page.goto('/subjects')
    await expect(page.getByRole('link', { name: 'Ask the tutor' })).toHaveCount(0)
    await expect(page.getByRole('link', { name: /Practice/ }).first()).toBeVisible()
  })

  test('the landing page and the plans do not talk about the chat', async ({ page }) => {
    test.skip(ON, 'only meaningful with the chat off')
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1 })).toContainText('Medical exam preparation')
    await expect(page.getByText('Cited answers')).toHaveCount(0)
    await loginAs(page, 'free', '/subscription')
    await expect(page.getByText('AI medical chat')).toHaveCount(0)
    await expect(page.getByText('Chat history')).toHaveCount(0)
  })

  test('/tutor, /tutor/:id and /conversations go to the dashboard, without a chat request', async ({ page }) => {
    test.skip(ON, 'only meaningful with the chat off')
    const chatCalls: string[] = []
    page.on('request', (r) => { if (/\/api\/(chat|conversations)/.test(r.url())) chatCalls.push(r.url()) })
    await loginAs(page, 'premium', '/tutor')
    await expect(page).toHaveURL(/\/dashboard$/)
    await page.goto('/tutor/some-id')
    await expect(page).toHaveURL(/\/dashboard$/)
    await page.goto('/conversations')
    await expect(page).toHaveURL(/\/dashboard$/)
    await expect(page.getByRole('heading', { name: /Hello, Premium/ })).toBeVisible()
    expect(chatCalls).toEqual([])
  })

  test('the question bank, exams and clinical cases still open', async ({ page }) => {
    await loginAs(page, 'premium', '/mcq')
    await expect(page.getByRole('tab', { name: /Practice|Start/i }).first()).toBeVisible()
    await page.goto('/exams')
    await expect(page.getByRole('heading', { name: /Exam/i }).first()).toBeVisible()
    await page.goto('/cases')
    await expect(page.getByRole('heading', { name: /Clinical cases|Cases/i }).first()).toBeVisible()
  })
})
