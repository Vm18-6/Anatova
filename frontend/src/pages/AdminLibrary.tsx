import { useState } from 'react'
import { ApiError, api, errorMessage } from '../api/client'
import { Alert, Badge, Empty, Loading, Modal, Tabs, useAsync, useToast } from '../components/ui'

// The administrator's library: lessons, glossary terms, drugs, exams and the community, each listed with add / edit / hide / delete. English only (an internal tool).
// Every record is edited as JSON; the server checks it and answers with a list of problems when it does not fit.

type Section = 'lessons' | 'glossary' | 'drugs' | 'exams' | 'community'

const problemsOf = (e: unknown): string[] => {
  if (e instanceof ApiError) {
    const d = e.detail as { problems?: string[] } | undefined
    if (d && Array.isArray(d.problems)) return d.problems
  }
  return [errorMessage(e)]
}

const MONO = { fontFamily: 'ui-monospace, Consolas, monospace', fontSize: '.8rem' } as const

interface EditorProps {
  title: string
  idLabel?: string
  idHint?: string
  initialId: string
  idFixed: boolean
  initialText: string
  hint?: string
  withPublished?: boolean
  initialPublished?: boolean
  onSave: (id: string, data: Record<string, unknown>, published: boolean) => Promise<void>
  onClose: () => void
}

function JsonEditor({ title, idLabel, idHint, initialId, idFixed, initialText, hint, withPublished, initialPublished, onSave, onClose }: EditorProps) {
  const [id, setId] = useState(initialId)
  const [text, setText] = useState(initialText)
  const [published, setPublished] = useState(initialPublished ?? false)
  const [problems, setProblems] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const save = async () => {
    let data: Record<string, unknown>
    try { data = JSON.parse(text) as Record<string, unknown> } catch (e) { setProblems([`The text is not valid JSON: ${(e as Error).message}`]); return }
    setBusy(true); setProblems([])
    try { await onSave(id, data, published) } catch (e) { setProblems(problemsOf(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title={title} onClose={onClose} wide>
      <div className="col" style={{ gap: '.7rem' }}>
        {idLabel && <label className="field">{idLabel}{idFixed ? ' (fixed)' : ''}<input className="input" dir="ltr" value={id} readOnly={idFixed} onChange={(e) => setId(e.target.value.trim())} />{idHint && <span className="tiny muted">{idHint}</span>}</label>}
        {withPublished && <label className="row small" style={{ gap: '.5rem' }}><input type="checkbox" checked={published} onChange={(e) => setPublished(e.target.checked)} /> Published (visible to learners)</label>}
        <label className="field">The content (JSON)<textarea className="input" dir="ltr" rows={22} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} style={MONO} /></label>
        {hint && <p className="tiny muted" style={{ margin: 0 }}>{hint}</p>}
        {problems.length > 0 && <Alert tone="error"><strong>{problems.length} problem(s):</strong><ul style={{ margin: '.3rem 0 0', paddingInlineStart: '1.1rem' }}>{problems.map((p) => <li key={p}>{p}</li>)}</ul></Alert>}
        <div className="row end"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={busy} onClick={() => void save()}>{busy ? 'Saving...' : 'Save'}</button></div>
      </div>
    </Modal>
  )
}

function Head({ text, onNew, label }: { text: string; onNew: () => void; label: string }) {
  return <div className="row between" style={{ flexWrap: 'wrap' }}><p className="small muted" style={{ margin: 0, maxWidth: 640 }}>{text}</p><button className="btn primary" onClick={onNew}>{label}</button></div>
}

const LESSON_TEMPLATE = {
  slug: 'new-lesson', specialty: 'Cardiology', title: 'Lesson title', summary: 'One sentence about what the learner will be able to do.', minutes: 10,
  source: { title: 'Name of the official guideline', url: 'https://example.org/guideline', year: 2024 },
  claims: { 'claim-1': { text: 'Our statement, with the same numbers as the quote.', quote: 'The exact words of the source, copied as they are.', class: '' } },
  steps: [{ id: 's1', title: 'First step', body: 'Explain the idea.', cite: ['claim-1'], checks: [{ id: 'q1', question: 'A question about the step?', options: [{ key: 'A', text: 'Right answer' }, { key: 'B', text: 'Wrong answer' }], correct: 'A', claim: 'claim-1', explanation: 'Why A is right.' }] }],
}
const TERM_TEMPLATE = { slug: 'new-term', en: 'Term', ar: 'المصطلح', de: 'Begriff', ru: 'термин', def: { en: 'A plain-language definition with no doses.', ar: 'تعريف مبسّط بلا جرعات.' } }

interface LessonRow { slug: string; title: string; specialty: string; steps: number; checks: number; published: boolean; origin: string; problems: number }
function LessonsSection() {
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => api.get<{ items: LessonRow[] }>('/admin/lessons'), [])
  const [edit, setEdit] = useState<{ slug: string; data: Record<string, unknown>; published: boolean; isNew: boolean } | null>(null)
  const open = async (slug: string) => { try { const r = await api.get<{ data: Record<string, unknown>; published: boolean }>(`/admin/lessons/${slug}`); setEdit({ slug, data: r.data, published: r.published, isNew: false }) } catch (e) { toast(errorMessage(e)) } }
  const toggle = async (l: LessonRow) => {
    try { const r = await api.get<{ data: Record<string, unknown> }>(`/admin/lessons/${l.slug}`); await api.put(`/admin/lessons/${l.slug}`, { data: r.data, published: !l.published }); reload() } catch (e) { toast(problemsOf(e).join(' ')) }
  }
  const del = async (l: LessonRow) => { if (!confirm(`Delete the lesson "${l.title}"? Learners lose it at once.`)) return; try { await api.del(`/admin/lessons/${l.slug}`); reload() } catch (e) { toast(errorMessage(e)) } }
  if (loading && !data) return <Loading />
  return (
    <div className="col">
      <Head text="Lessons: every statement is tied to a quote of the official source. A lesson can be published only when each number in a statement is in its quote and every question cites a statement; a draft only needs a sound structure." label="+ New lesson" onNew={() => setEdit({ slug: '', data: LESSON_TEMPLATE, published: false, isNew: true })} />
      <div className="card table-wrap">{!data?.items.length ? <Empty /> : (
        <table className="tbl"><thead><tr><th>Lesson</th><th>Steps</th><th>Questions</th><th>Status</th><th /></tr></thead><tbody>{data.items.map((l) => (
          <tr key={l.slug}>
            <td dir="auto"><strong>{l.title}</strong><div className="tiny muted">{l.slug} - {l.specialty} - {l.origin}</div></td>
            <td>{l.steps}</td><td>{l.checks}</td>
            <td><Badge tone={l.published ? 'ok' : 'warn'}>{l.published ? 'published' : 'hidden'}</Badge>{l.problems !== 0 && <div className="tiny" style={{ color: 'var(--bad)' }}>{l.problems < 0 ? 'broken structure' : `${l.problems} problem(s) to fix before publishing`}</div>}</td>
            <td style={{ textAlign: 'end', whiteSpace: 'nowrap' }}>
              <button className="btn sm" onClick={() => void toggle(l)}>{l.published ? 'Hide' : 'Publish'}</button>{' '}
              <button className="btn sm primary" onClick={() => void open(l.slug)}>Edit</button>{' '}
              <button className="btn sm danger" onClick={() => void del(l)}>Delete</button>
            </td></tr>))}</tbody></table>)}</div>
      {edit && <JsonEditor title={edit.isNew ? 'New lesson' : `Edit ${edit.slug}`} idLabel="Lesson id" idHint="lower-case letters, digits and dashes (for example heart-failure-basics); it must equal the slug inside the JSON" initialId={edit.slug} idFixed={!edit.isNew}
        initialText={JSON.stringify(edit.data, null, 2)} withPublished initialPublished={edit.published} hint="Claims hold the statement (text), the exact words of the source (quote) and, if the source gives one, its strength label (class). Steps cite claims and can hold checks (questions) and an algorithm. Images must come from upload.wikimedia.org with author, licence and page."
        onSave={async (id, data, published) => { await api.put(`/admin/lessons/${id}`, { data, published }); toast('Lesson saved'); setEdit(null); reload() }} onClose={() => setEdit(null)} />}
    </div>
  )
}

interface TermRow { slug: string; en: string; ar: string; de: string; ru: string; published: boolean; origin: string }
function GlossarySection() {
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => api.get<{ items: TermRow[] }>('/admin/glossary'), [])
  const [edit, setEdit] = useState<{ slug: string; data: Record<string, unknown>; published: boolean; isNew: boolean } | null>(null)
  const open = async (slug: string) => { try { const r = await api.get<{ data: Record<string, unknown>; published: boolean }>(`/admin/glossary/${slug}`); setEdit({ slug, data: r.data, published: r.published, isNew: false }) } catch (e) { toast(errorMessage(e)) } }
  const toggle = async (t: TermRow) => {
    try { const r = await api.get<{ data: Record<string, unknown> }>(`/admin/glossary/${t.slug}`); await api.put(`/admin/glossary/${t.slug}`, { data: r.data, published: !t.published }); reload() } catch (e) { toast(problemsOf(e).join(' ')) }
  }
  const del = async (t: TermRow) => { if (!confirm(`Delete the term "${t.en}"?`)) return; try { await api.del(`/admin/glossary/${t.slug}`); reload() } catch (e) { toast(errorMessage(e)) } }
  if (loading && !data) return <Loading />
  return (
    <div className="col">
      <Head text="Glossary: the public pages at /glossary (readable without signing in). Each term needs English, Arabic, German and Russian and a short definition in English and Arabic, without doses." label="+ New term" onNew={() => setEdit({ slug: '', data: TERM_TEMPLATE, published: true, isNew: true })} />
      <div className="card table-wrap">{!data?.items.length ? <Empty /> : (
        <table className="tbl"><thead><tr><th>English</th><th>Arabic</th><th>German</th><th>Russian</th><th /></tr></thead><tbody>{data.items.map((t) => (
          <tr key={t.slug}>
            <td dir="auto"><strong>{t.en}</strong><div className="tiny muted">{t.slug} - {t.origin}{t.published ? '' : ' - hidden'}</div></td>
            <td dir="rtl">{t.ar}</td><td lang="de">{t.de}</td><td lang="ru">{t.ru}</td>
            <td style={{ textAlign: 'end', whiteSpace: 'nowrap' }}>
              <button className="btn sm" onClick={() => void toggle(t)}>{t.published ? 'Hide' : 'Show'}</button>{' '}
              <button className="btn sm primary" onClick={() => void open(t.slug)}>Edit</button>{' '}
              <button className="btn sm danger" onClick={() => void del(t)}>Delete</button>
            </td></tr>))}</tbody></table>)}</div>
      {edit && <JsonEditor title={edit.isNew ? 'New term' : `Edit ${edit.slug}`} idLabel="Term id" idHint="lower-case letters, digits and dashes (for example heart-failure); it must equal the slug inside the JSON" initialId={edit.slug} idFixed={!edit.isNew}
        initialText={JSON.stringify(edit.data, null, 2)} withPublished initialPublished={edit.published}
        onSave={async (id, data, published) => { await api.put(`/admin/glossary/${id}`, { data, published }); toast('Term saved'); setEdit(null); reload() }} onClose={() => setEdit(null)} />}
    </div>
  )
}

interface DrugRow { id: string; generic_name: string; drug_class: string; status: string; has_dosing: boolean }
const DRUG_TEMPLATE = { generic_name: 'drugname', brand_names: [], drug_class: '', mechanism: '', indications: [], contraindications: [], adverse_effects: [], interactions: [], dosing: [], special_populations: {}, monitoring: [], references: [], status: 'draft' }
function DrugsSection() {
  const toast = useToast()
  const [q, setQ] = useState('')
  const { data, loading, reload } = useAsync(() => api.get<{ items: DrugRow[] }>('/admin/drugs', { q }), [q])
  const [edit, setEdit] = useState<{ id: string; data: Record<string, unknown> } | null>(null)
  const open = async (id: string) => { try { const r = await api.get<{ data: Record<string, unknown> }>(`/admin/drugs/${id}`); setEdit({ id, data: r.data }) } catch (e) { toast(errorMessage(e)) } }
  const del = async (d: DrugRow) => { if (!confirm(`Delete the drug "${d.generic_name}"?`)) return; try { await api.del(`/admin/drugs/${d.id}`); reload() } catch (e) { toast(errorMessage(e)) } }
  return (
    <div className="col">
      <Head text="Drugs: status approved or imported is shown to learners; draft and rejected are not. A dosing entry must have a text and a valid source_id: dosing is never shown without a source." label="+ New drug" onNew={() => setEdit({ id: '', data: DRUG_TEMPLATE })} />
      <input className="input" style={{ maxWidth: 320 }} placeholder="Search by generic name" value={q} onChange={(e) => setQ(e.target.value)} />
      {loading && !data ? <Loading /> : <div className="card table-wrap">{!data?.items.length ? <Empty /> : (
        <table className="tbl"><thead><tr><th>Drug</th><th>Class</th><th>Status</th><th /></tr></thead><tbody>{data.items.map((d) => (
          <tr key={d.id}><td><strong>{d.generic_name}</strong>{d.has_dosing && <span className="tiny muted"> - with sourced dosing</span>}</td><td>{d.drug_class}</td>
            <td><Badge tone={d.status === 'approved' ? 'ok' : d.status === 'rejected' ? 'bad' : 'warn'}>{d.status}</Badge></td>
            <td style={{ textAlign: 'end', whiteSpace: 'nowrap' }}><button className="btn sm primary" onClick={() => void open(d.id)}>Edit</button>{' '}<button className="btn sm danger" onClick={() => void del(d)}>Delete</button></td></tr>))}</tbody></table>)}</div>}
      {edit && <JsonEditor title={edit.id ? `Edit ${String(edit.data.generic_name)}` : 'New drug'} initialId={edit.id} idFixed initialText={JSON.stringify(edit.data, null, 2)}
        onSave={async (_id, data) => { if (edit.id) await api.put(`/admin/drugs/${edit.id}`, data); else await api.post('/admin/drugs', data); toast('Drug saved'); setEdit(null); reload() }} onClose={() => setEdit(null)} />}
    </div>
  )
}

interface ExamRow { id: string; code: string; name: string; category: string; region: string; description: string; config: Record<string, unknown>; active: boolean; min_plan: string; question_count: number }
const EXAM_TEMPLATE = { code: 'new-exam', name: 'Exam name', category: 'licensing', region: '', description: '', config: {}, active: true, min_plan: 'PRO' }
function ExamsSection() {
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => api.get<{ items: ExamRow[] }>('/admin/exams'), [])
  const [edit, setEdit] = useState<{ id: string; data: Record<string, unknown> } | null>(null)
  const open = (e: ExamRow) => setEdit({ id: e.id, data: { code: e.code, name: e.name, category: e.category, region: e.region, description: e.description, config: e.config, active: e.active, min_plan: e.min_plan } })
  const del = async (e: ExamRow) => { if (!confirm(`Delete the exam "${e.name}"? Its ${e.question_count} question(s) stay in the bank.`)) return; try { await api.del(`/admin/exams/${e.id}`); reload() } catch (err) { toast(errorMessage(err)) } }
  if (loading && !data) return <Loading />
  return (
    <div className="col">
      <Head text="Exams: the exam definitions learners practise by. Deleting one keeps its questions in the bank and the results of past sessions." label="+ New exam" onNew={() => setEdit({ id: '', data: EXAM_TEMPLATE })} />
      <div className="card table-wrap">{!data?.items.length ? <Empty /> : (
        <table className="tbl"><thead><tr><th>Exam</th><th>Questions</th><th>Plan</th><th>Status</th><th /></tr></thead><tbody>{data.items.map((e) => (
          <tr key={e.id}><td dir="auto"><strong>{e.name}</strong><div className="tiny muted">{e.code} - {e.category}</div></td><td>{e.question_count}</td><td>{e.min_plan}</td>
            <td><Badge tone={e.active ? 'ok' : 'warn'}>{e.active ? 'active' : 'hidden'}</Badge></td>
            <td style={{ textAlign: 'end', whiteSpace: 'nowrap' }}><button className="btn sm primary" onClick={() => open(e)}>Edit</button>{' '}<button className="btn sm danger" onClick={() => void del(e)}>Delete</button></td></tr>))}</tbody></table>)}</div>
      {edit && <JsonEditor title={edit.id ? 'Edit exam' : 'New exam'} initialId={edit.id} idFixed initialText={JSON.stringify(edit.data, null, 2)} hint="code: lower-case letters, digits, dashes or underscores. min_plan: FREE, PRO or PREMIUM. Set active to false to hide the exam without deleting it."
        onSave={async (_id, data) => { if (edit.id) await api.put(`/admin/exams/${edit.id}`, data); else await api.post('/admin/exams', data); toast('Exam saved'); setEdit(null); reload() }} onClose={() => setEdit(null)} />}
    </div>
  )
}

interface GroupRow { id: string; name: string; code: string; owner: string; members: number }
interface EntryRow { id: string; nickname: string; correct: number; total: number; time_s: number; finished: boolean }
function CommunitySection() {
  const toast = useToast()
  const groups = useAsync(() => api.get<{ items: GroupRow[] }>('/admin/community/groups'), [])
  const entries = useAsync(() => api.get<{ week: string; items: EntryRow[] }>('/admin/community/challenge'), [])
  const run = async (fn: () => Promise<unknown>, after: () => void) => { try { await fn(); after() } catch (e) { toast(errorMessage(e)) } }
  return (
    <div className="col">
      <div className="card">
        <h3 style={{ marginTop: 0 }}>Study groups</h3>
        {groups.loading && !groups.data ? <Loading /> : !groups.data?.items.length ? <Empty /> : (
          <div className="table-wrap"><table className="tbl"><thead><tr><th>Group</th><th>Owner</th><th>Members</th><th /></tr></thead><tbody>{groups.data.items.map((g) => (
            <tr key={g.id}><td dir="auto"><strong>{g.name}</strong><div className="tiny muted">code {g.code}</div></td><td>{g.owner}</td><td>{g.members}</td>
              <td style={{ textAlign: 'end' }}><button className="btn sm danger" onClick={() => { if (confirm(`Delete the group "${g.name}" and remove its members?`)) void run(() => api.del(`/admin/community/groups/${g.id}`), groups.reload) }}>Delete</button></td></tr>))}</tbody></table></div>)}
      </div>
      <div className="card">
        <h3 style={{ marginTop: 0 }}>Weekly challenge {entries.data ? `(${entries.data.week})` : ''}</h3>
        <p className="tiny muted">Remove an entry to take an offensive nickname or a cheat off the leaderboard.</p>
        {entries.loading && !entries.data ? <Loading /> : !entries.data?.items.length ? <Empty /> : (
          <div className="table-wrap"><table className="tbl"><thead><tr><th>Nickname</th><th>Score</th><th>Time</th><th /></tr></thead><tbody>{entries.data.items.map((e) => (
            <tr key={e.id}><td dir="auto">{e.nickname || '-'}</td><td>{e.finished ? `${e.correct}/${e.total}` : 'not finished'}</td><td>{e.finished ? `${e.time_s} s` : '-'}</td>
              <td style={{ textAlign: 'end' }}><button className="btn sm danger" onClick={() => { if (confirm('Remove this entry from the leaderboard?')) void run(() => api.del(`/admin/community/challenge/${e.id}`), entries.reload) }}>Remove</button></td></tr>))}</tbody></table></div>)}
      </div>
    </div>
  )
}

export function LibraryTab() {
  const [section, setSection] = useState<Section>('lessons')
  return (
    <div className="col">
      <Tabs<Section> tabs={[{ id: 'lessons', label: 'Lessons' }, { id: 'glossary', label: 'Glossary' }, { id: 'drugs', label: 'Drugs' }, { id: 'exams', label: 'Exams' }, { id: 'community', label: 'Community' }]} value={section} onChange={setSection} />
      {section === 'lessons' && <LessonsSection />}{section === 'glossary' && <GlossarySection />}{section === 'drugs' && <DrugsSection />}{section === 'exams' && <ExamsSection />}{section === 'community' && <CommunitySection />}
    </div>
  )
}
