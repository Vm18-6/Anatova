import { expect, test } from '@playwright/test'
import { DEMO_PASSWORD, USERS, loginAs, noHorizontalScroll } from './helpers'

test.describe('auth and access control', () => {
  test('rejects a wrong password and signs in with the right one', async ({ page }) => {
    await page.goto('/login')
    await page.getByLabel('Email').fill(USERS.premium)
    await page.getByLabel('Password').fill('not-the-password')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByRole('alert')).toContainText(/invalid email or password/i)
    await page.getByLabel('Password').fill(DEMO_PASSWORD)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.waitForURL('**/dashboard')
    await expect(page.getByRole('heading', { name: /Hello, Premium/ })).toBeVisible()
  })

  test('unauthenticated visitors are sent to the login page', async ({ page }) => {
    await page.goto('/mcq')
    await expect(page).toHaveURL(/\/login/)
  })

  test('FREE plan sees an upgrade gate instead of paid features', async ({ page }) => {
    await loginAs(page, 'free', '/cases')
    await expect(page.getByText(/part of PREMIUM/)).toBeVisible()
    await expect(page.locator('.gate').getByRole('link', { name: 'Upgrade' })).toBeVisible()
    await page.goto('/mcq')
    await expect(page.getByText(/part of PRO/)).toBeVisible()
  })

  test('non-admins cannot open the admin console', async ({ page }) => {
    await loginAs(page, 'premium', '/admin')
    await expect(page).toHaveURL(/\/dashboard/)
    await expect(page.getByRole('link', { name: 'Admin' })).toHaveCount(0)
  })

  test('subscription page lists the three plans', async ({ page }) => {
    await loginAs(page, 'pro', '/subscription')
    for (const plan of ['FREE', 'PRO', 'PREMIUM']) await expect(page.getByRole('heading', { level: 2, name: plan, exact: true })).toBeVisible()
  })
})

test.describe('internationalisation, theme and layout', () => {
  test('Arabic switches to RTL and back', async ({ page }) => {
    await loginAs(page, 'premium')
    await page.locator('select.input').first().selectOption('ar')
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
    await expect(page.locator('html')).toHaveAttribute('lang', 'ar')
    await expect(page.getByRole('link', { name: 'لوحة التحكم' })).toBeVisible()
    await page.locator('select.input').first().selectOption('en')
    await expect(page.locator('html')).toHaveAttribute('dir', 'ltr')
  })

  test('dark and light themes can be toggled', async ({ page }) => {
    await loginAs(page, 'premium')
    const html = page.locator('html')
    await page.getByRole('button', { name: /^Switch theme:/ }).click()
    const first = await html.getAttribute('data-theme')
    await page.getByRole('button', { name: /^Switch theme:/ }).click()
    expect(await html.getAttribute('data-theme')).not.toBe(first)
  })

  test('mobile layout has no horizontal scrolling and a working menu', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 })
    await loginAs(page, 'premium')
    await expect(page.getByRole('heading', { name: /Hello/ })).toBeVisible()
    await noHorizontalScroll(page)
    await page.locator('.burger').click()
    await expect(page.locator('.sidebar.open')).toBeVisible()
  })
})

test.describe('learning modules', () => {
  test('MCQ practice: answer, feedback, finish, results', async ({ page }) => {
    await loginAs(page, 'premium', '/mcq')
    await page.getByLabel('Number of questions').fill('2')
    await page.getByRole('button', { name: 'Start session' }).click()
    await page.waitForURL('**/mcq/session/**')
    for (let i = 0; i < 2; i++) {
      await page.getByRole('radio').first().click()
      await page.getByRole('button', { name: 'Confirm answer' }).click()
      await expect(page.getByText('Explanation:')).toBeVisible()
      if (i === 0) await page.getByRole('button', { name: 'Next' }).click()
    }
    await page.getByRole('button', { name: 'Finish' }).last().click()
    await expect(page.getByRole('heading', { name: 'Results' })).toBeVisible()
    await expect(page.getByText('Correct').first()).toBeVisible()
  })

  test('timed exam hides answers until the block is finished', async ({ page }) => {
    await loginAs(page, 'premium', '/exams')
    await page.locator('button:enabled', { hasText: 'Start timed block' }).first().click() // an exam with no question in the learner's language is disabled
    await page.getByLabel('Number of questions').fill('2')
    await page.getByRole('button', { name: 'Start', exact: true }).click()
    await page.waitForURL('**/mcq/session/**')
    await expect(page.getByText(/Time left/)).toBeVisible()
    await page.getByRole('radio').first().click()
    await page.getByRole('button', { name: 'Confirm answer' }).click()
    await expect(page.getByText('Explanation:')).toHaveCount(0)
    page.once('dialog', (d) => void d.accept())
    await page.getByRole('button', { name: 'Finish exam' }).click()
    await expect(page.getByRole('heading', { name: 'Results' })).toBeVisible()
  })

  test('clinical case: start, take history, examine, progress through stages', async ({ page }) => {
    await loginAs(page, 'premium', '/cases')
    await page.getByRole('button', { name: 'Start case' }).first().click()
    await expect(page.locator('.stepper')).toBeVisible()
    await page.getByRole('button', { name: 'Continue to next stage' }).click()
    await page.getByPlaceholder('Ask the patient').fill('Can you describe the pain?')
    await page.getByRole('button', { name: 'Send' }).first().click()
    await expect(page.locator('.source').first()).toBeVisible()
    await page.getByRole('button', { name: 'Continue to next stage' }).click()
    await page.locator('.card button.btn.sm').first().click()
    await expect(page.locator('.source').first()).toBeVisible()
  })

  test('OSCE: start a station and see instructions and timer', async ({ page }) => {
    await loginAs(page, 'premium', '/osce')
    await page.getByRole('button', { name: 'Start station' }).first().click()
    await expect(page.getByText('Candidate instructions')).toBeVisible()
    await expect(page.getByText(/Time left/)).toBeVisible()
    await expect(page.getByRole('button', { name: 'Finish & mark' })).toBeVisible()
  })

  test('OSCE by choosing: pick what to ask, get the authored answer, finish and see what the choices were worth', async ({ page }) => {
    await loginAs(page, 'premium', '/osce')
    await page.getByRole('button', { name: 'Start station' }).first().click()
    await page.getByRole('button', { name: /Would you like me to tell you everything in detail/ }).click()
    await expect(page.getByText("Yes, please tell me everything. I'd rather know.")).toBeVisible()
    await expect(page.getByRole('button', { name: /Would you like me to tell you everything in detail/ })).toBeDisabled()  // asked once
    await page.getByRole('button', { name: /You probably have about six months/ }).click()  // a poor pick
    await expect(page.getByRole('note').filter({ hasText: 'Not a good choice' })).toContainText(/Guessing a figure/)  // practice mode names the mistake at once
    await page.getByRole('button', { name: 'Finish & mark' }).click()
    await expect(page.getByRole('heading', { name: 'Your choices' })).toBeVisible()
    await expect(page.getByText(/Guessing a figure before the diagnosis is confirmed is wrong/).last()).toBeVisible()
    await expect(page.getByText(/Marks lost for poor choices/)).toBeVisible()
  })

  test('flashcards: create a card, then review it', async ({ page }) => {
    const front = `E2E front ${Date.now()}`
    await loginAs(page, 'premium', '/flashcards')
    await page.getByRole('button', { name: 'New card' }).click()
    await page.getByLabel('Front').fill(front)
    await page.getByLabel('Back').fill('E2E back')
    await page.getByRole('button', { name: 'Save' }).click()
    await page.getByRole('tab', { name: /Review/ }).click()
    await expect(page.getByText(front).first()).toBeVisible()
    await page.getByRole('button', { name: 'Show answer' }).first().click()
    await page.getByRole('button', { name: /Good/ }).click()
    await page.getByRole('tab', { name: 'Library' }).click()
    await expect(page.getByText(front)).toBeVisible()
    page.once('dialog', (d) => void d.accept())
    await page.locator('.card.tight', { hasText: front }).getByRole('button', { name: 'Delete' }).click()
    await expect(page.getByText(front)).toHaveCount(0)
  })

  test('study plan can be generated and a task ticked off', async ({ page }) => {
    await loginAs(page, 'premium', '/plan')
    await page.getByRole('button', { name: /^(Adjust plan|Generate plan)$/ }).first().waitFor()
    if (await page.getByRole('button', { name: 'Adjust plan' }).count()) {
      page.once('dialog', (d) => void d.accept())
      await page.getByRole('button', { name: 'Delete' }).click()
    }
    const d = new Date(Date.now() + 45 * 86400000)
    const date = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    await page.getByLabel('Exam name').fill('E2E Exam')
    await page.getByLabel('Exam date').fill(date)
    await page.getByRole('button', { name: 'Cardiology' }).click()
    await page.getByRole('button', { name: 'Generate plan' }).click()
    await expect(page.getByRole('heading', { name: 'E2E Exam' })).toBeVisible()
    const box = page.getByRole('checkbox').first()
    await box.check()
    await expect(box).toBeChecked()
    page.once('dialog', (d) => void d.accept())
    await page.getByRole('button', { name: 'Delete' }).click()
  })

  test('progress dashboard and drug reference load', async ({ page }) => {
    await loginAs(page, 'premium', '/progress')
    await expect(page.getByRole('heading', { name: 'Mastery by subject' })).toBeVisible()
    await page.goto('/drugs')
    await page.getByPlaceholder('Search by generic or brand name').fill('metformin')
    await page.getByRole('button', { name: 'Search' }).click()
    await page.getByText(/metformin/i).first().click()
    await expect(page.getByText(/Dosing is shown only when/).first()).toBeVisible()
  })
})

test.describe('AI tutor with real retrieval', () => {
  test('streams a cited answer and never leaks provider secrets', async ({ page }) => {
    test.skip(process.env.E2E_CHAT !== 'on', 'the AI chat is hidden unless the web app was built with VITE_ENABLE_CHAT=true: run with E2E_CHAT=on against such a build')
    await loginAs(page, 'premium', '/tutor')
    await page.getByPlaceholder('Ask a medical question...').fill('What is the first-line treatment for anaphylaxis?')
    await page.keyboard.press('Enter')
    const answer = page.locator('.msg.assistant .bubble').last()
    await expect(answer).toContainText(/adrenaline|epinephrine/i, { timeout: 90_000 })
    await expect(page.locator('.msg.assistant .actions')).toBeVisible({ timeout: 90_000 })
    await expect(page.locator('.msg.assistant .cite').first()).toBeVisible()
    const html = await page.content()
    expect(html).not.toMatch(/gsk_[A-Za-z0-9]{10,}|xai-[A-Za-z0-9]{10,}|sk-[A-Za-z0-9]{20,}/)
    await page.getByRole('button', { name: /Sources$/ }).click()
    await expect(page.getByText('Sources for this answer')).toBeVisible()
  })

  test('Arabic question gets an Arabic answer', async ({ page }) => {
    test.skip(process.env.E2E_CHAT !== 'on', 'the AI chat is hidden unless the web app was built with VITE_ENABLE_CHAT=true: run with E2E_CHAT=on against such a build')
    await loginAs(page, 'premium', '/tutor')
    await page.getByPlaceholder('Ask a medical question...').fill('ما هي أعراض السكري من النوع الأول؟')
    await page.keyboard.press('Enter')
    await expect(page.locator('.msg.assistant .actions')).toBeVisible({ timeout: 90_000 })
    const text = await page.locator('.msg.assistant .bubble').last().innerText()
    const arabic = (text.match(/[؀-ۿ]/g) ?? []).length
    expect(arabic).toBeGreaterThan(text.replace(/\s/g, '').length * 0.4)
  })

  test('medical search returns ranked, inspectable sources', async ({ page }) => {
    test.setTimeout(300_000) // live PubMed/Europe PMC + LLM; local CPU embeddings (bge-m3) make a cold search slow
    await loginAs(page, 'pro', '/search')
    await page.getByPlaceholder('e.g. Acute appendicitis diagnosis').fill('acute appendicitis diagnosis')
    await page.getByRole('button', { name: 'Search' }).first().click()
    await expect(page.getByRole('heading', { name: 'AI summary' })).toBeVisible({ timeout: 240_000 })
    await expect(page.locator('.source').first()).toBeVisible()
  })
})

test.describe('admin console', () => {
  const email = process.env.E2E_ADMIN_EMAIL
  const password = process.env.E2E_ADMIN_PASSWORD
  test.skip(!email || !password, 'set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD to run admin checks')

  test('admin can review content, see analytics, audit log and AI health without any key being shown', async ({ page }) => {
    const res = await page.request.post('/api/auth/login', { data: { email, password } })
    expect(res.ok()).toBeTruthy()
    await page.goto('/admin')
    await expect(page.getByRole('heading', { name: 'Administration' })).toBeVisible()
    await expect(page.getByRole('cell', { name: /premium@anatova.local/ })).toBeVisible()
    await page.getByRole('tab', { name: 'Content review' }).click()
    await expect(page.getByRole('heading', { name: /^Questions/ })).toBeVisible()
    await page.getByRole('tab', { name: 'Analytics' }).click()
    await expect(page.getByText('users', { exact: true })).toBeVisible()
    await page.getByRole('tab', { name: 'Audit log' }).click()
    await expect(page.getByRole('cell', { name: /auth\.login/ }).first()).toBeVisible()
    await page.getByRole('tab', { name: 'AI health' }).click()
    await expect(page.getByRole('heading', { name: 'Providers' })).toBeVisible()
    await expect(page.getByRole('heading', { name: /Model routing/ })).toBeVisible()
    const html = await page.content()
    expect(html).not.toMatch(/gsk_[A-Za-z0-9]{10,}|xai-[A-Za-z0-9]{10,}|sk-[A-Za-z0-9]{20,}/)
  })
})
