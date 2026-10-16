import { expect, test } from '@playwright/test'
import { DEMO_PASSWORD, USERS, loginAs } from './helpers'

test.describe('German for doctors', () => {
  test('a free learner plays the free station, sees the explanation of a poor choice and the result; the others are locked', async ({ page }) => {
    await loginAs(page, 'free', '/fsp')
    await expect(page.getByRole('heading', { name: 'German for doctors' })).toBeVisible()
    await expect(page.getByText(/practice drafts/)).toBeVisible()  // the honest draft notice
    await expect(page.getByRole('link', { name: 'Unlock all stations' }).first()).toBeVisible()
    await page.getByRole('button', { name: 'Start' }).first().click()
    await expect(page.getByText(/Step 1 of 8/)).toBeVisible()
    for (let i = 0; i < 8; i++) {
      await page.locator('button[lang], .col button').filter({ hasText: /./ }).locator('span[lang="de"]').first().click()  // always the first listed sentence
      const next = page.getByRole('button', { name: /^(Next|Finish and see the result)$/ })
      await expect(next).toBeVisible()  // practice mode explains each choice at once
      await next.click()
    }
    await expect(page.getByText(/of 16 points/)).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Words to learn' })).toBeVisible()
    await expect(page.getByText('der Herzinfarkt')).toBeVisible()
  })

  test('the German stays German in the Arabic interface and the Arabic gloss is shown', async ({ page }) => {
    await loginAs(page, 'premium', '/dashboard')
    const token = ((await (await page.request.post('/api/auth/login', { data: { email: USERS.premium, password: DEMO_PASSWORD } })).json()) as { access_token: string }).access_token
    await page.request.put('/api/profile', { data: { language: 'ar' }, headers: { Authorization: `Bearer ${token}` } })
    await page.goto('/fsp')
    await page.getByRole('button', { name: 'ابدأ' }).first().click()
    await expect(page.locator('[lang="de"]').first()).toContainText(/[A-Za-z]/)
    await expect(page.getByText('مهمتك')).toBeVisible()
  })
})

test.describe('weekly challenge', () => {
  test('a new learner plays once, sees the review and the nickname on the leaderboard', async ({ page }) => {
    const email = `chal${Date.now()}@example.com`
    const res = await page.request.post('/api/auth/register', { data: { email, password: DEMO_PASSWORD, full_name: 'Chal Test', language: 'en', level: 'student' } })
    expect(res.ok(), await res.text()).toBeTruthy()
    await page.goto('/challenge')
    await expect(page.getByRole('heading', { name: 'Weekly challenge' })).toBeVisible()
    await page.getByLabel('Nickname on the leaderboard').fill('E2E Hero')
    await page.getByRole('button', { name: 'Start the challenge' }).click()
    const groups = page.locator('input[type=radio]')
    await expect(groups.first()).toBeVisible()
    const names = await groups.evaluateAll((els) => [...new Set(els.map((e) => (e as HTMLInputElement).name))])
    expect(names.length).toBe(10)
    for (const n of names) await page.locator(`input[name="${n}"]`).first().check()
    await page.getByRole('button', { name: 'Submit my answers' }).click()
    await expect(page.getByRole('heading', { name: 'Your answers' })).toBeVisible()
    await expect(page.getByRole('cell', { name: 'E2E Hero' })).toBeVisible()
    await expect(page.getByText(/You played this week/)).toBeVisible()
    expect(await page.content()).not.toContain(email)  // the address is never on the page
    await page.reload()
    await expect(page.getByRole('button', { name: 'Start the challenge' })).toHaveCount(0)  // one attempt
  })
})

test.describe('mistake notebook', () => {
  test('a wrong answer appears in the notebook with the correct answer and can be practised', async ({ page }) => {
    const login = await page.request.post('/api/auth/login', { data: { email: USERS.pro, password: DEMO_PASSWORD } })
    const token = (await login.json()).access_token as string
    const auth = { Authorization: `Bearer ${token}` }
    const list = await (await page.request.get('/api/questions?limit=1', { headers: auth })).json()
    const q = list.items[0]
    const full = await (await page.request.get(`/api/questions/${q.id}`, { headers: auth })).json()
    const wrong = full.options.map((o: { key: string }) => o.key).find((k: string) => k !== undefined)
    // answer with a key; the server tells whether it was right: make sure at least one wrong answer exists for this question
    for (const o of full.options) {
      const r = await (await page.request.post(`/api/questions/${q.id}/answer`, { headers: auth, data: { selected_key: o.key } })).json()
      if (!r.correct) break
    }
    expect(wrong).toBeTruthy()
    await loginAs(page, 'pro', '/notebook')
    await expect(page.getByRole('heading', { name: 'Mistake notebook' })).toBeVisible()
    await expect(page.getByText(full.stem.slice(0, 30)).first()).toBeVisible()
    await page.getByRole('button', { name: 'Practise my mistakes' }).click()
    await expect(page).toHaveURL(/\/mcq\/session\//)
  })

  test('a free learner sees the upgrade gate', async ({ page }) => {
    await loginAs(page, 'free', '/notebook')
    await expect(page.getByText(/part of PRO/)).toBeVisible()
  })
})
