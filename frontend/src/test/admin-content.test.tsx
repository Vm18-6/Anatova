import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Admin from '../pages/Admin'
import { AuthProvider, UiProvider } from '../state/app'
import { ToastProvider } from '../components/ui'

afterEach(() => { vi.restoreAllMocks(); localStorage.clear() })

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const ADMIN_ME = { id: 'admin1', email: 'admin@b.c', role: 'admin', profile: { language: 'en', theme: 'light' }, entitlements: { plan: 'PREMIUM', features: [], planned: [], quotas: {} } }
const SUBJECTS = { items: [{ id: 's1', slug: 'cardiology', name: 'Cardiology', description: '', icon: 'book', sort_order: 0, translations: { ar: { name: 'القلب' } }, question_count: 3, topics: [{ id: 't1', slug: 'acs', name: 'Acute coronary syndrome', specialty: '', description: '', question_count: 2 }] }] }
type Call = { url: string; method: string; body?: BodyInit | null }

function setup(routes: Record<string, (init?: RequestInit) => Response>) {
  const calls: Call[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    calls.push({ url, method: init?.method ?? 'GET', body: init?.body })
    if (url.includes('/auth/refresh')) return json({ access_token: 't' })
    if (url.includes('/auth/me')) return json(ADMIN_ME)
    for (const [k, fn] of Object.entries(routes)) if (url.includes(k)) return fn(init)
    if (url.includes('/admin/users')) return json({ items: [], total: 0 })
    return json({ detail: 'not mocked' }, 404)
  })
  render(<MemoryRouter initialEntries={['/admin']}><UiProvider><AuthProvider><ToastProvider><Admin /></ToastProvider></AuthProvider></UiProvider></MemoryRouter>)
  return calls
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === 'POST' && c.url.includes(path))

describe('admin content tools', () => {
  it('Excel import: check first (dry run), show per-row problems, then import only on confirmation', async () => {
    const report = (created: number) => json({ ok: true, problems: [], total: 2, valid: 1, created, rows: [
      { row: 2, ok: true, stem: 'Good question', language: 'en', issues: [], warnings: [] },
      { row: 3, ok: false, stem: 'Bad', language: '', issues: ['Explanation is missing or too brief.'], warnings: [] }] })
    const calls = setup({
      '/admin/questions/import': (init) => report((init?.body as FormData).get('dry_run') === 'false' ? 1 : 0),
      '/admin/questions': () => json({ items: [], total: 0 }), '/admin/cases': () => json({ items: [] }),
    })
    await userEvent.click(await screen.findByRole('tab', { name: 'Content review' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Import from Excel' }))
    const file = new File(['x'], 'bank.xlsx')
    await userEvent.upload(screen.getByLabelText(/File \(\.xlsx or \.csv\)/), file)
    await userEvent.click(screen.getByRole('button', { name: 'Check file' }))
    expect(await screen.findByText('Explanation is missing or too brief.')).toBeInTheDocument()
    const first = posts(calls, '/admin/questions/import')
    expect(first).toHaveLength(1)
    expect((first[0].body as FormData).get('dry_run')).toBe('true')
    await userEvent.click(screen.getByRole('button', { name: 'Import 1 question(s)' }))
    expect((await screen.findAllByText(/1 question\(s\) imported/)).length).toBeGreaterThan(0)  // the dialog result (and a toast)
    expect((posts(calls, '/admin/questions/import')[1].body as FormData).get('dry_run')).toBe('false')
  })

  it('AI generation from one chosen source sends the source id and explains questions wait for review', async () => {
    const calls = setup({
      '/admin/sources': () => json({ items: [{ id: 'src9', title: 'Hypertension guideline', publisher: 'Minzdrav', authority_tier: 1 }], total: 1 }),
      '/admin/subjects': () => json(SUBJECTS),
      '/admin/questions/generate': () => json({ created: [{ id: 'q1', stem: 'Which drug...', options: [{ key: 'A', text: 'x' }], correct_key: 'A', explanation: 'because', status: 'pending_review', language: 'ru', references: [], validation: { llm_checked: true } }], rejected: [], sources: [] }),
      '/admin/questions': () => json({ items: [], total: 0 }), '/admin/cases': () => json({ items: [] }),
    })
    await userEvent.click(await screen.findByRole('tab', { name: 'Content review' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Generate with AI' }))
    await userEvent.click(screen.getByRole('button', { name: 'From one source' }))
    await userEvent.click(await screen.findByRole('button', { name: /Hypertension guideline/ }))
    await userEvent.selectOptions(screen.getByLabelText('Language of the questions'), 'ru')
    await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
    expect(await screen.findByText(/they appear for students only after you approve them/)).toBeInTheDocument()
    const body = JSON.parse(posts(calls, '/admin/questions/generate')[0].body as string)
    expect(body).toMatchObject({ source_id: 'src9', language: 'ru', count: 5, topic: '' })
  })

  it('curriculum tab adds a subject with an Arabic name and an automatic short id', async () => {
    const calls = setup({ '/admin/subjects': (init) => (init?.method === 'POST' ? json({ id: 'new' }, 201) : json(SUBJECTS)) })
    await userEvent.click(await screen.findByRole('tab', { name: 'Subjects & topics' }))
    expect(await screen.findByText('Cardiology')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: '+ New subject' }))
    await userEvent.type(screen.getByLabelText('Name (English)'), 'Clinical Toxicology')
    await userEvent.type(screen.getByLabelText('Name (ar)'), 'السموم')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(posts(calls, '/admin/subjects')).toHaveLength(1))
    expect(JSON.parse(posts(calls, '/admin/subjects')[0].body as string)).toMatchObject({ slug: 'clinical-toxicology', name: 'Clinical Toxicology', translations: { ar: { name: 'السموم' } } })
  })

  it('OSCE editor: a checklist item linked to a fact is saved with that topic; server problems are listed', async () => {
    const station = { id: 'st1', title: 'Chest pain history', station_type: 'history', specialty: '', difficulty: 3, duration_min: 8, language: 'en', candidate_instructions: 'Take a history.',
      checklist: [{ id: 'c1', domain: 'communication', text: 'Introduces self', points: 1, keywords: [['hello', 'my name'], ['consent']] }],
      patient_state: { persona: { name: 'Mr K' }, opening: 'Hi', default_reply: 'No', facts: [{ id: 'f1', topic: 'onset', keywords: ['when'], reveal: 'Three weeks ago.' }] },
      common_mistakes: [], model_approach: '', status: 'approved' }
    let put: unknown = null
    setup({
      '/admin/osce/st1': (init) => { if (init?.method === 'PUT') { put = JSON.parse(init.body as string); return json({ detail: { issues: ['fact f2 needs reveal text and keywords'] } }, 422) } return json(station) },
      '/admin/osce': () => json({ items: [{ id: 'st1', title: 'Chest pain history', station_type: 'history', status: 'approved', difficulty: 3, issues: [] }] }),
    })
    await userEvent.click(await screen.findByRole('tab', { name: 'OSCE stations' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    expect(await screen.findByDisplayValue('hello, my name | consent')).toBeInTheDocument()  // keyword groups shown, not flattened
    await userEvent.click(screen.getByRole('button', { name: '+ Add checklist item' }))
    await userEvent.type(screen.getByLabelText('item 2'), 'Establishes onset')
    await userEvent.selectOptions(screen.getByLabelText('item 2 fact'), 'onset')
    await userEvent.click(screen.getByRole('button', { name: 'Save station' }))
    expect(await screen.findByText('fact f2 needs reveal text and keywords')).toBeInTheDocument()
    const body = put as { checklist: { id: string; text: string; topic?: string; keywords?: string[][] }[]; id?: string }
    expect(body.id).toBeUndefined()
    expect(body.checklist[0].keywords).toEqual([['hello', 'my name'], ['consent']])
    expect(body.checklist[1]).toMatchObject({ id: 'c2', text: 'Establishes onset', topic: 'onset' })
  })
})
