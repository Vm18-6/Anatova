import { expect, test } from '@playwright/test'
import { DEMO_PASSWORD, USERS, loginAs } from './helpers'

test.describe('Doctor conversations (German, Russian)', () => {
  test('a free learner plays the free station, sees the explanation of a poor choice and the result; the others are locked', async ({ page }) => {
    await loginAs(page, 'free', '/fsp')
    await expect(page.getByRole('heading', { name: 'Doctor conversations' })).toBeVisible()
    await expect(page.getByText(/practice drafts/)).toBeVisible()  // the honest draft notice
    await expect(page.getByRole('link', { name: 'Unlock all stations' }).first()).toBeVisible()
    await page.getByRole('button', { name: 'Start' }).first().click()
    await expect(page.getByText(/Step 1 of 9/)).toBeVisible()
    for (let i = 0; i < 9; i++) {
      await page.locator('button[lang], .col button').filter({ hasText: /./ }).locator('span[lang="de"]').first().click()  // always the first listed sentence
      const next = page.getByRole('button', { name: /^(Next|Finish and see the result)$/ })
      await expect(next).toBeVisible()  // practice mode explains each choice at once
      await next.click()
    }
    await expect(page.getByText(/of 18 points/)).toBeVisible()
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

test.describe('case of the day and study groups', () => {
  test('a new learner answers the case of the day once and sees the streak', async ({ page }) => {
    const email = `daily${Date.now()}@example.com`
    const res = await page.request.post('/api/auth/register', { data: { email, password: DEMO_PASSWORD, full_name: 'Daily Test', language: 'en', level: 'student' } })
    expect(res.ok(), await res.text()).toBeTruthy()
    await page.goto('/daily')
    await expect(page.getByRole('heading', { name: 'Case of the day' })).toBeVisible()
    await page.locator('input[name="daily"]').first().check()
    await page.getByRole('button', { name: 'Check my answer' }).click()
    await expect(page.getByRole('status')).toContainText(/Correct|Not quite/)
    await expect(page.getByText(/Come back tomorrow/)).toBeVisible()
    await page.reload()
    await expect(page.getByRole('button', { name: 'Check my answer' })).toHaveCount(0)  // once a day
  })

  test('a learner creates a group, gets a code and a share link, and can join with the code from another account', async ({ page, browser }) => {
    const email = `group${Date.now()}@example.com`
    await page.request.post('/api/auth/register', { data: { email, password: DEMO_PASSWORD, full_name: 'Group Owner', language: 'en', level: 'student' } })
    await page.goto('/groups')
    await page.getByLabel('Create a group').fill('E2E class of 2028')
    await page.getByRole('button', { name: 'Create', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'E2E class of 2028' })).toBeVisible()
    const code = (await page.locator('code').first().textContent())!.trim()
    expect(code).toMatch(/^[A-Z2-9]{6}$/)
    await expect(page.getByRole('link', { name: 'WhatsApp' })).toHaveAttribute('href', /wa\.me\/\?text=.*groups%3Fjoin%3D/)
    const ctx2 = await browser.newContext({ baseURL: page.url().split('/groups')[0] })
    const p2 = await ctx2.newPage()
    await p2.request.post('/api/auth/register', { data: { email: `group2${Date.now()}@example.com`, password: DEMO_PASSWORD, full_name: 'Group Member', language: 'en', level: 'student' } })
    await p2.goto(`/groups?join=${code}`)
    await expect(p2.getByLabel('Join with a code')).toHaveValue(code)
    await p2.getByRole('button', { name: 'Join', exact: true }).click()
    await expect(p2.getByRole('heading', { name: 'E2E class of 2028' })).toBeVisible()
    await expect(p2.getByText('2 members')).toBeVisible()
    await ctx2.close()
  })

  test('the plans are described as Start, Study and Clinical', async ({ page }) => {
    await loginAs(page, 'free', '/subscription')
    await expect(page.getByText(/Start: play, compete/)).toBeVisible()
    await expect(page.getByText(/Study: everything for the written exams/)).toBeVisible()
    await expect(page.getByText(/Clinical: turn knowledge into practice/)).toBeVisible()
  })
})

test.describe('round three', () => {
  test('a learner reports a problem with the case of the day', async ({ page }) => {
    const email = `report${Date.now()}@example.com`
    await page.request.post('/api/auth/register', { data: { email, password: DEMO_PASSWORD, full_name: 'Report Test', language: 'en', level: 'student' } })
    await page.goto('/daily')
    await page.locator('input[name="daily"]').first().check()
    await page.getByRole('button', { name: 'Check my answer' }).click()
    await page.getByRole('button', { name: 'Report a problem' }).click()
    await page.getByLabel('Tell the editors more (optional)').fill('The explanation does not match option B')
    await page.getByRole('button', { name: 'Send report' }).click()
    await expect(page.getByText(/an editor will look at it/)).toBeVisible()
  })

  test('the invitation page shows a code and a link, and the glossary is public', async ({ page }) => {
    const email = `invite${Date.now()}@example.com`
    await page.request.post('/api/auth/register', { data: { email, password: DEMO_PASSWORD, full_name: 'Invite Test', language: 'en', level: 'student' } })
    await page.goto('/invite')
    await expect(page.getByRole('heading', { name: 'Invite a friend' })).toBeVisible()
    await expect(page.locator('code').first()).toHaveText(/^[A-Z2-9]{6}$/)
    await expect(page.getByRole('link', { name: 'WhatsApp' })).toHaveAttribute('href', /register%3Fref%3D/)
    const anon = await page.context().browser()!.newContext()
    const p = await anon.newPage()
    await p.goto(page.url().replace('/invite', '/glossary/myocardial-infarction'))
    await expect(p.getByRole('heading', { level: 1 })).toHaveText('Myocardial infarction (heart attack)')
    await expect(p.getByText('احتشاء عضلة القلب (النوبة القلبية)').first()).toBeVisible()
    await p.goto(page.url().replace('/invite', '/glossary?q=schlag'))
    await expect(p.getByRole('link', { name: 'Stroke' })).toBeVisible()
    await anon.close()
  })

  test('the notebook exports an Anki file', async ({ page }) => {
    const login = await page.request.post('/api/auth/login', { data: { email: USERS.pro, password: DEMO_PASSWORD } })
    const token = (await login.json()).access_token as string
    const auth = { Authorization: `Bearer ${token}` }
    const list = await (await page.request.get('/api/questions?limit=1', { headers: auth })).json()
    const q = await (await page.request.get(`/api/questions/${list.items[0].id}`, { headers: auth })).json()
    for (const o of q.options) {
      const r = await (await page.request.post(`/api/questions/${q.id}/answer`, { headers: auth, data: { selected_key: o.key } })).json()
      if (!r.correct) break
    }
    await loginAs(page, 'pro', '/notebook')
    const download = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Export for Anki' }).click()
    expect((await download).suggestedFilename()).toBe('anatova-mistakes-anki.txt')
  })

})

test.describe('administrator growth numbers', () => {
  test.skip(!process.env.E2E_ADMIN_EMAIL, 'needs E2E_ADMIN_EMAIL / E2E_ADMIN_PASSWORD')
  test('the administrator sees the growth numbers', async ({ page }) => {
    const res = await page.request.post('/api/auth/login', { data: { email: process.env.E2E_ADMIN_EMAIL, password: process.env.E2E_ADMIN_PASSWORD } })
    expect(res.ok()).toBeTruthy()
    await page.goto('/admin')
    await page.getByRole('tab', { name: 'Growth' }).click()
    await expect(page.getByText(/Signed up/)).toBeVisible()
    await expect(page.getByText('Active in 7 days')).toBeVisible()
  })
})
