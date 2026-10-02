// Admin content tooling: question editor, Excel/CSV import, AI question generation, curriculum (subjects/topics) editor,
// OSCE station manager. Everything here talks to /api/admin/* and is reachable only from the Admin page.
import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import { Alert, Badge, Empty, Loading, Modal, useAsync, useToast } from '../components/ui'

const LANGS = ['en', 'ar', 'ru', 'de'] as const
const KEYS = ['A', 'B', 'C', 'D', 'E']
const STATUSES = ['draft', 'pending_review', 'validated', 'approved', 'rejected']
const slugify = (s: string) => s.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 80)
const issuesOf = (e: unknown): string[] => {
  const d = (e as { detail?: unknown })?.detail as { issues?: string[] } | undefined
  return d?.issues?.length ? d.issues : [errorMessage(e)]
}

export interface ATopic { id: string; slug: string; name: string; specialty: string; description: string; question_count: number }
export interface ASubject { id: string; slug: string; name: string; description: string; icon: string; sort_order: number; translations: Record<string, { name?: string }>; question_count: number; topics: ATopic[] }
export const useSubjects = () => useAsync(() => api.get<{ items: ASubject[] }>('/admin/subjects'), [])

function SubjectTopicPicker({ subjects, subjectId, topicId, onChange }: { subjects: ASubject[]; subjectId: string; topicId: string; onChange: (s: string, t: string) => void }) {
  const topics = subjects.find((s) => s.id === subjectId)?.topics ?? []
  return (
    <>
      <label className="field">Subject<select className="input" value={subjectId} onChange={(e) => onChange(e.target.value, '')}><option value="">-</option>{subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
      <label className="field">Topic<select className="input" value={topicId} disabled={!subjectId} onChange={(e) => onChange(subjectId, e.target.value)}><option value="">-</option>{topics.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
    </>
  )
}

// ================================================================== question editor

export interface EditableQuestion { id?: string; stem: string; options: { key: string; text: string }[]; correct_key: string; explanation: string; difficulty: number; subject_id: string | null; topic_id: string | null; language: string; status: string; specialty?: string; references?: unknown[] }

export function QuestionDialog({ initial, onClose, onSaved }: { initial?: EditableQuestion; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const subjects = useSubjects()
  const [q, setQ] = useState<EditableQuestion>(initial ?? { stem: '', options: KEYS.slice(0, 5).map((key) => ({ key, text: '' })), correct_key: 'A', explanation: '', difficulty: 3, subject_id: null, topic_id: null, language: 'en', status: 'approved' })
  const [issues, setIssues] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const opts = [...q.options, ...KEYS.slice(q.options.length).map((key) => ({ key, text: '' }))].slice(0, 5)
  const setOpt = (i: number, text: string) => setQ({ ...q, options: opts.map((o, j) => (j === i ? { ...o, text } : o)) })
  const save = async () => {
    const filled = opts.filter((o) => o.text.trim())
    const body = { stem: q.stem.trim(), options: filled.map((o, i) => ({ key: KEYS[i], text: o.text.trim() })), correct_key: q.correct_key, explanation: q.explanation.trim(), difficulty: q.difficulty,
      subject_id: q.subject_id || null, topic_id: q.topic_id || null, language: q.language, status: q.status, specialty: q.specialty ?? '', references: q.references ?? [] }
    setBusy(true); setIssues([])
    try { await (q.id ? api.put(`/admin/questions/${q.id}`, body) : api.post('/admin/questions', body)); toast(q.id ? 'Question saved' : 'Question added'); onSaved() }
    catch (e) { setIssues(issuesOf(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title={q.id ? 'Edit question' : 'New question'} onClose={onClose} wide>
      <div className="col">
        {issues.length > 0 && <Alert tone="error"><ul style={{ margin: 0, paddingInlineStart: '1.1rem' }}>{issues.map((i) => <li key={i}>{i}</li>)}</ul></Alert>}
        <label className="field">Question (at least 30 characters)<textarea className="input" rows={3} dir="auto" value={q.stem} onChange={(e) => setQ({ ...q, stem: e.target.value })} /></label>
        <div className="col" style={{ gap: '.4rem' }}>
          <span className="small muted">Options (A-D required, E optional) - pick the correct one</span>
          {opts.map((o, i) => (
            <label key={o.key} className="row" style={{ flexWrap: 'nowrap', gap: '.5rem' }}>
              <input type="radio" name="correct" checked={q.correct_key === o.key} onChange={() => setQ({ ...q, correct_key: o.key })} aria-label={`correct ${o.key}`} />
              <strong style={{ width: 18 }}>{o.key}</strong>
              <input className="input" dir="auto" value={o.text} onChange={(e) => setOpt(i, e.target.value)} aria-label={`option ${o.key}`} />
            </label>
          ))}
        </div>
        <label className="field">Explanation (at least 40 characters; say why the others are wrong)<textarea className="input" rows={3} dir="auto" value={q.explanation} onChange={(e) => setQ({ ...q, explanation: e.target.value })} /></label>
        <div className="grid g3">
          {subjects.data && <SubjectTopicPicker subjects={subjects.data.items} subjectId={q.subject_id ?? ''} topicId={q.topic_id ?? ''} onChange={(s, t) => setQ({ ...q, subject_id: s || null, topic_id: t || null })} />}
          <label className="field">Language<select className="input" value={q.language} onChange={(e) => setQ({ ...q, language: e.target.value })}>{LANGS.map((l) => <option key={l}>{l}</option>)}</select></label>
          <label className="field">Difficulty<select className="input" value={q.difficulty} onChange={(e) => setQ({ ...q, difficulty: Number(e.target.value) })}>{[1, 2, 3, 4, 5].map((d) => <option key={d}>{d}</option>)}</select></label>
          <label className="field">Status<select className="input" value={q.status} onChange={(e) => setQ({ ...q, status: e.target.value })}>{STATUSES.map((s) => <option key={s}>{s}</option>)}</select></label>
        </div>
        <div className="row end"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={busy} onClick={() => void save()}>{busy ? 'Saving...' : 'Save'}</button></div>
      </div>
    </Modal>
  )
}

// ================================================================== Excel / CSV import

interface ImportRow { row: number; ok: boolean; stem: string; language: string; issues: string[]; warnings: string[] }
interface ImportReport { ok: boolean; problems: string[]; total: number; valid: number; created: number; rows: ImportRow[] }

export function ImportDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const toast = useToast()
  const [file, setFile] = useState<File | null>(null)
  const [status, setStatus] = useState('approved')
  const [report, setReport] = useState<ImportReport | null>(null)
  const [done, setDone] = useState<ImportReport | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [onlyProblems, setOnlyProblems] = useState(false)
  const send = async (dryRun: boolean) => {
    if (!file) return
    setBusy(true); setErr('')
    try {
      const f = new FormData(); f.append('file', file); f.append('dry_run', String(dryRun)); f.append('status', status)
      const r = await api.upload<ImportReport>('/admin/questions/import', f)
      if (dryRun) setReport(r)
      else { setDone(r); toast(`${r.created} question(s) imported`); onDone() }
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const template = async () => { try { await api.download('/admin/questions/import/template', 'anatova-questions-template.xlsx') } catch (e) { setErr(errorMessage(e)) } }
  const rows = report?.rows.filter((r) => !onlyProblems || !r.ok || r.warnings.length) ?? []
  return (
    <Modal title="Import questions from Excel" onClose={onClose} wide>
      {done ? (
        <div className="col"><Alert tone="ok">{done.created} question(s) imported as "{status}". {done.total - done.valid > 0 ? `${done.total - done.valid} row(s) with problems were skipped.` : ''}</Alert>
          <div className="row end"><button className="btn primary" onClick={onClose}>Close</button></div></div>
      ) : (
        <div className="col">
          <ol className="small" style={{ margin: 0, paddingInlineStart: '1.2rem' }}>
            <li>Download the template, fill one question per row (the <em>Subjects</em> sheet lists the subjects you can use; the <em>Instructions</em> sheet explains every column in English and Arabic).</li>
            <li>Choose the file and press <strong>Check file</strong>: every row is validated and nothing is saved yet.</li>
            <li>Press <strong>Import</strong> to save the valid rows. Duplicates and rows with problems are skipped.</li>
          </ol>
          <div className="row"><button className="btn" onClick={() => void template()}>Download template (.xlsx)</button></div>
          {err && <Alert tone="error">{err}</Alert>}
          <div className="grid g2">
            <label className="field">File (.xlsx or .csv)<input className="input" type="file" accept=".xlsx,.csv" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setReport(null) }} /></label>
            <label className="field">Save imported questions as<select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="approved">approved (students see them now)</option><option value="pending_review">pending_review (I review them first)</option><option value="draft">draft</option></select></label>
          </div>
          {report && !report.ok && <Alert tone="error">{report.problems.join(' ')}</Alert>}
          {report?.ok && (
            <>
              <div className="row between">
                <div className="row"><Badge>{report.total} rows</Badge><Badge tone="ok">{report.valid} ready</Badge>{report.total - report.valid > 0 && <Badge tone="bad">{report.total - report.valid} with problems</Badge>}</div>
                <label className="row small" style={{ gap: '.35rem' }}><input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} /> only rows with problems or warnings</label>
              </div>
              <div className="table-wrap" style={{ maxHeight: 340, overflowY: 'auto' }}><table className="tbl"><thead><tr><th>Row</th><th>Question</th><th>Lang</th><th>Result</th></tr></thead><tbody>
                {rows.map((r) => (
                  <tr key={r.row}><td>{r.row}</td><td className="small" dir="auto">{r.stem}</td><td>{r.language}</td>
                    <td className="small">{r.ok ? <Badge tone="ok">ok</Badge> : <Badge tone="bad">skipped</Badge>}
                      {r.issues.map((i) => <div key={i} style={{ color: 'var(--bad)' }}>{i}</div>)}{r.warnings.map((w) => <div key={w} className="muted">{w}</div>)}</td></tr>))}
              </tbody></table>{rows.length === 0 && <Empty />}</div>
            </>
          )}
          <div className="row end">
            <button className="btn" onClick={onClose}>Cancel</button>
            <button className="btn" disabled={!file || busy} onClick={() => void send(true)}>{busy && !report ? 'Checking...' : 'Check file'}</button>
            <button className="btn primary" disabled={!file || busy || !report?.ok || report.valid === 0} onClick={() => void send(false)}>{busy && report ? 'Importing...' : `Import ${report?.valid ?? ''} question(s)`}</button>
          </div>
        </div>
      )}
    </Modal>
  )
}

// ================================================================== AI generation

interface SourceLite { id: string; title: string; publisher: string; language?: string; authority_tier: number }
interface GenResult { created: (EditableQuestion & { id: string; validation: { llm_checked?: boolean; problems?: string[]; warnings?: string[] } })[]; rejected: { reason: string; stem?: string }[]; sources: SourceLite[] }

export function GenerateDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const subjects = useSubjects()
  const [mode, setMode] = useState<'topic' | 'source'>('topic')
  const [topic, setTopic] = useState('')
  const [subjectId, setSubjectId] = useState('')
  const [topicId, setTopicId] = useState('')
  const [srcQ, setSrcQ] = useState('')
  const [source, setSource] = useState<SourceLite | null>(null)
  const [language, setLanguage] = useState('en')
  const [count, setCount] = useState(5)
  const [difficulty, setDifficulty] = useState(3)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [res, setRes] = useState<GenResult | null>(null)
  const sources = useAsync(() => (mode === 'source' ? api.get<{ items: SourceLite[] }>('/admin/sources', { q: srcQ, limit: 20 }) : Promise.resolve({ items: [] })), [mode, srcQ])
  const ready = mode === 'source' ? !!source : topic.trim().length >= 3 || !!subjectId
  const run = async () => {
    setBusy(true); setErr('')
    try {
      const body = { topic: mode === 'topic' ? topic.trim() : '', source_id: mode === 'source' ? source?.id : null, subject_id: subjectId || null, topic_id: topicId || null, language, count, difficulty }
      setRes(await api.post<GenResult>('/admin/questions/generate', body)); onDone()
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title="Generate questions with AI" onClose={onClose} wide>
      {res ? (
        <div className="col">
          <Alert tone="ok">{res.created.length} question(s) created as <strong>pending_review</strong>: they appear for students only after you approve them in the list below.{res.rejected.length > 0 && ` ${res.rejected.length} were rejected automatically.`}</Alert>
          {res.sources.length > 0 && <p className="small muted" style={{ margin: 0 }}>Based on: {res.sources.map((s) => s.title).join(' · ')}</p>}
          <div className="col" style={{ maxHeight: 420, overflowY: 'auto' }}>{res.created.map((q) => (
            <div key={q.id} className="source"><strong dir="auto">{q.stem}</strong>
              <ol type="A" className="small" style={{ margin: '.3rem 0' }}>{q.options.map((o) => <li key={o.key} dir="auto" style={{ fontWeight: o.key === q.correct_key ? 700 : 400 }}>{o.text}</li>)}</ol>
              <div className="tiny muted" dir="auto">{q.explanation}</div>
              {(q.validation.problems?.length ?? 0) > 0 && <div className="tiny" style={{ color: 'var(--warn)' }}>AI check: {q.validation.problems!.join('; ')}</div>}
            </div>))}</div>
          <div className="row end"><button className="btn" onClick={() => setRes(null)}>Generate more</button><button className="btn primary" onClick={onClose}>Close</button></div>
        </div>
      ) : (
        <div className="col">
          <div className="row"><button className={`btn sm ${mode === 'topic' ? 'primary' : ''}`} onClick={() => setMode('topic')}>From a topic</button><button className={`btn sm ${mode === 'source' ? 'primary' : ''}`} onClick={() => setMode('source')}>From one source</button></div>
          {mode === 'topic' ? (
            <label className="field">Topic (searches the whole knowledge base)<input className="input" dir="auto" value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. management of diabetic ketoacidosis" maxLength={300} /></label>
          ) : (
            <div className="col" style={{ gap: '.4rem' }}>
              <label className="field">Source (upload or import it first in "Knowledge &amp; sources")<input className="input" value={srcQ} onChange={(e) => { setSrcQ(e.target.value); setSource(null) }} placeholder="Search source title" /></label>
              {source ? <div className="row"><Badge tone="ok">selected</Badge><span className="small" dir="auto">{source.title}</span><button className="btn sm ghost" onClick={() => setSource(null)}>change</button></div>
                : <div className="col" style={{ maxHeight: 200, overflowY: 'auto', gap: '.25rem' }}>{sources.data?.items.map((s) => <button key={s.id} className="btn sm" style={{ justifyContent: 'flex-start', textAlign: 'start' }} onClick={() => setSource(s)}><span dir="auto">{s.title}</span> <span className="tiny muted">T{s.authority_tier} {s.publisher}</span></button>)}</div>}
            </div>
          )}
          <div className="grid g3">
            {subjects.data && <SubjectTopicPicker subjects={subjects.data.items} subjectId={subjectId} topicId={topicId} onChange={(s, t) => { setSubjectId(s); setTopicId(t) }} />}
            <label className="field">Language of the questions<select className="input" value={language} onChange={(e) => setLanguage(e.target.value)}>{LANGS.map((l) => <option key={l}>{l}</option>)}</select></label>
            <label className="field">How many (1-10)<input className="input" type="number" min={1} max={10} value={count} onChange={(e) => setCount(Math.max(1, Math.min(10, Number(e.target.value) || 1)))} /></label>
            <label className="field">Difficulty<select className="input" value={difficulty} onChange={(e) => setDifficulty(Number(e.target.value))}>{[1, 2, 3, 4, 5].map((d) => <option key={d}>{d}</option>)}</select></label>
          </div>
          <p className="tiny muted" style={{ margin: 0 }}>Questions are written only from the retrieved source text, checked automatically (an independent AI answers each one blind and a reviewer checks it), linked to their source, and always saved for your review.</p>
          {err && <Alert tone="error">{err}</Alert>}
          <div className="row end"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!ready || busy} onClick={() => void run()}>{busy ? 'Generating (can take a minute)...' : 'Generate'}</button></div>
        </div>
      )}
    </Modal>
  )
}

// ================================================================== curriculum

export function CurriculumTab() {
  const toast = useToast()
  const { data, loading, reload } = useSubjects()
  const [subjectEdit, setSubjectEdit] = useState<Partial<ASubject> | null>(null)
  const [topicEdit, setTopicEdit] = useState<{ subject: ASubject; topic: Partial<ATopic> } | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const removeSubject = async (s: ASubject) => {
    if (!confirm(`Delete subject "${s.name}" and its ${s.topics.length} topic(s)? Its ${s.question_count} question(s) are kept but lose their subject.`)) return
    try { await api.del(`/admin/subjects/${s.id}`); toast('Subject deleted'); reload() } catch (e) { toast(errorMessage(e)) }
  }
  const removeTopic = async (t: ATopic) => {
    if (!confirm(`Delete topic "${t.name}"? Its ${t.question_count} question(s) are kept.`)) return
    try { await api.del(`/admin/topics/${t.id}`); toast('Topic deleted'); reload() } catch (e) { toast(errorMessage(e)) }
  }
  if (loading && !data) return <Loading />
  return (
    <div className="col">
      <div className="row between"><p className="small muted" style={{ margin: 0 }}>Subjects group the question bank, the AI generator and the study plan; topics are the chapters inside a subject.</p>
        <button className="btn primary" onClick={() => setSubjectEdit({ sort_order: (data?.items.length ?? 0) * 10, translations: {} })}>+ New subject</button></div>
      {!data?.items.length ? <Empty /> : data.items.map((s) => (
        <div key={s.id} className="card">
          <div className="row between">
            <button className="btn ghost" style={{ padding: 0 }} onClick={() => setOpen(open === s.id ? null : s.id)} aria-expanded={open === s.id}>
              <strong>{s.name}</strong>{s.translations?.ar?.name && <span className="muted small" style={{ marginInlineStart: '.5rem' }} dir="rtl">{s.translations.ar.name}</span>}
            </button>
            <div className="row"><Badge>{s.topics.length} topics</Badge><Badge>{s.question_count} questions</Badge>
              <button className="btn sm" onClick={() => setSubjectEdit(s)}>Edit</button><button className="btn sm danger" onClick={() => void removeSubject(s)}>Delete</button></div>
          </div>
          {open === s.id && (
            <div className="mt">
              <table className="tbl"><tbody>{s.topics.map((t) => (
                <tr key={t.id}><td dir="auto">{t.name}{t.specialty && <div className="tiny muted">{t.specialty}</div>}</td><td><Badge>{t.question_count} q</Badge></td>
                  <td style={{ textAlign: 'end' }}><button className="btn sm" onClick={() => setTopicEdit({ subject: s, topic: t })}>Edit</button> <button className="btn sm danger" onClick={() => void removeTopic(t)}>Delete</button></td></tr>))}</tbody></table>
              <button className="btn sm mt-s" onClick={() => setTopicEdit({ subject: s, topic: {} })}>+ Add topic</button>
            </div>
          )}
        </div>
      ))}
      {subjectEdit && <SubjectDialog initial={subjectEdit} onClose={() => setSubjectEdit(null)} onSaved={() => { setSubjectEdit(null); reload() }} />}
      {topicEdit && <TopicDialog subject={topicEdit.subject} initial={topicEdit.topic} onClose={() => setTopicEdit(null)} onSaved={() => { setTopicEdit(null); reload() }} />}
    </div>
  )
}

function SubjectDialog({ initial, onClose, onSaved }: { initial: Partial<ASubject>; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(initial.name ?? '')
  const [slug, setSlug] = useState(initial.slug ?? '')
  const [description, setDescription] = useState(initial.description ?? '')
  const [order, setOrder] = useState(initial.sort_order ?? 0)
  const [tr, setTr] = useState<Record<string, string>>(Object.fromEntries(['ar', 'ru', 'de'].map((l) => [l, initial.translations?.[l]?.name ?? ''])))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const effSlug = slug || slugify(name)
  const save = async () => {
    const translations = { ...(initial.translations ?? {}) } as Record<string, Record<string, string>>
    for (const [l, v] of Object.entries(tr)) { if (v.trim()) translations[l] = { ...(translations[l] ?? {}), name: v.trim() }; else delete translations[l] }
    const body = { slug: effSlug, name: name.trim(), description, icon: initial.icon ?? 'book', sort_order: order, translations }
    setBusy(true); setErr('')
    try { await (initial.id ? api.put(`/admin/subjects/${initial.id}`, body) : api.post('/admin/subjects', body)); onSaved() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title={initial.id ? `Edit subject - ${initial.name}` : 'New subject'} onClose={onClose}>
      <div className="col">
        {err && <Alert tone="error">{err}</Alert>}
        <label className="field">Name (English)<input className="input" value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="field">Short id (letters, numbers, dashes)<input className="input" dir="ltr" value={effSlug} onChange={(e) => setSlug(slugify(e.target.value))} disabled={!!initial.id} /></label>
        <div className="grid g3">{(['ar', 'ru', 'de'] as const).map((l) => <label key={l} className="field">Name ({l})<input className="input" dir="auto" value={tr[l]} onChange={(e) => setTr({ ...tr, [l]: e.target.value })} /></label>)}</div>
        <label className="field">Description<textarea className="input" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
        <label className="field">Order in lists<input className="input" type="number" value={order} onChange={(e) => setOrder(Number(e.target.value))} /></label>
        <div className="row end"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={busy || name.trim().length < 2 || effSlug.length < 2} onClick={() => void save()}>Save</button></div>
      </div>
    </Modal>
  )
}

function TopicDialog({ subject, initial, onClose, onSaved }: { subject: ASubject; initial: Partial<ATopic>; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(initial.name ?? '')
  const [specialty, setSpecialty] = useState(initial.specialty ?? '')
  const [description, setDescription] = useState(initial.description ?? '')
  const [err, setErr] = useState('')
  const save = async () => {
    const body = { slug: initial.slug || slugify(name) || 'topic', name: name.trim(), specialty, description }
    try { await (initial.id ? api.put(`/admin/topics/${initial.id}`, body) : api.post(`/admin/subjects/${subject.id}/topics`, body)); onSaved() } catch (e) { setErr(errorMessage(e)) }
  }
  return (
    <Modal title={`${initial.id ? 'Edit' : 'New'} topic - ${subject.name}`} onClose={onClose}>
      <div className="col">
        {err && <Alert tone="error">{err}</Alert>}
        <label className="field">Name<input className="input" dir="auto" value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="field">Specialty (optional)<input className="input" value={specialty} onChange={(e) => setSpecialty(e.target.value)} /></label>
        <label className="field">Description (optional)<textarea className="input" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
        <div className="row end"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={name.trim().length < 2} onClick={() => void save()}>Save</button></div>
      </div>
    </Modal>
  )
}

// ================================================================== OSCE

const STATION_TYPES = ['history', 'examination', 'communication', 'counseling', 'diagnosis', 'emergency']
const DOMAINS = ['communication', 'history', 'examination', 'management', 'safety']
interface Fact { id: string; topic: string; keywords: string[]; reveal: string }
interface CheckItem { id: string; domain?: string; text: string; points?: number; topic?: string; keywords?: string[][]; critical?: boolean; judge?: string; [k: string]: unknown }
interface Station {
  id?: string; title: string; station_type: string; specialty: string; difficulty: number; duration_min: number; language: string; candidate_instructions: string
  checklist: CheckItem[]; patient_state: { persona?: Record<string, string | number>; opening?: string; default_reply?: string; facts?: Fact[]; [k: string]: unknown }
  common_mistakes: string[]; model_approach: string; status: string
}
interface StationRow { id: string; title: string; station_type: string; status: string; difficulty: number; issues: string[] }

export function OsceTab() {
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => api.get<{ items: StationRow[] }>('/admin/osce'), [])
  const [edit, setEdit] = useState<Station | null>(null)
  const [genOpen, setGenOpen] = useState(false)
  const open = async (id: string) => { try { setEdit(await api.get<Station>(`/admin/osce/${id}`)) } catch (e) { toast(errorMessage(e)) } }
  const blank: Station = { title: '', station_type: 'history', specialty: '', difficulty: 3, duration_min: 8, language: 'en', candidate_instructions: '', checklist: [], patient_state: { persona: { name: '', age: '', sex: 'female', occupation: '', demeanor: '' }, opening: '', default_reply: "I'm not sure.", facts: [] }, common_mistakes: [], model_approach: '', status: 'draft' }
  const remove = async (s: StationRow) => { if (confirm(`Delete station "${s.title}" and its attempts?`)) { try { await api.del(`/admin/osce/${s.id}`); reload() } catch (e) { toast(errorMessage(e)) } } }
  if (loading && !data) return <Loading />
  return (
    <div className="col">
      <div className="row between"><p className="small muted" style={{ margin: 0 }}>A station = what the student reads at the door, a simulated patient (hidden facts revealed only when asked about), and the examiner's checklist.</p>
        <div className="row"><button className="btn" onClick={() => setGenOpen(true)}>AI draft</button><button className="btn primary" onClick={() => setEdit(blank)}>+ New station</button></div></div>
      <div className="card table-wrap">{!data?.items.length ? <Empty /> : <table className="tbl"><thead><tr><th>Station</th><th>Type</th><th>Status</th><th /></tr></thead><tbody>{data.items.map((s) => (
        <tr key={s.id}><td dir="auto">{s.title}{s.issues.length > 0 && <div className="tiny" style={{ color: 'var(--bad)' }}>{s.issues.join('; ')}</div>}</td><td><Badge>{s.station_type}</Badge></td>
          <td><select className="input" style={{ minHeight: 32, paddingBlock: 2 }} value={s.status} aria-label={`status of ${s.title}`} onChange={async (e) => { try { await api.post(`/admin/osce/${s.id}/status`, { status: e.target.value }); reload() } catch (x) { toast(errorMessage(x)) } }}>{STATUSES.map((x) => <option key={x}>{x}</option>)}</select></td>
          <td style={{ textAlign: 'end', whiteSpace: 'nowrap' }}><button className="btn sm" onClick={() => void open(s.id)}>Edit</button> <button className="btn sm danger" onClick={() => void remove(s)}>Delete</button></td></tr>))}</tbody></table>}</div>
      {edit && <StationEditor initial={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload() }} />}
      {genOpen && <StationGenerateDialog onClose={() => setGenOpen(false)} onDone={(id) => { setGenOpen(false); reload(); void open(id) }} />}
    </div>
  )
}

function StationGenerateDialog({ onClose, onDone }: { onClose: () => void; onDone: (id: string) => void }) {
  const [topic, setTopic] = useState('')
  const [type, setType] = useState('history')
  const [specialty, setSpecialty] = useState('')
  const [language, setLanguage] = useState('en')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const run = async () => {
    setBusy(true); setErr('')
    try { const r = await api.post<{ id: string }>('/admin/osce/generate', { topic: topic.trim(), station_type: type, specialty, language }); onDone(r.id) } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title="AI OSCE station draft" onClose={onClose}>
      <div className="col">
        {err && <Alert tone="error">{err}</Alert>}
        <label className="field">Topic<input className="input" dir="auto" value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. chest pain, breaking bad news, knee examination" maxLength={200} /></label>
        <div className="grid g3">
          <label className="field">Type<select className="input" value={type} onChange={(e) => setType(e.target.value)}>{STATION_TYPES.map((x) => <option key={x}>{x}</option>)}</select></label>
          <label className="field">Specialty<input className="input" value={specialty} onChange={(e) => setSpecialty(e.target.value)} /></label>
          <label className="field">Language<select className="input" value={language} onChange={(e) => setLanguage(e.target.value)}>{LANGS.map((l) => <option key={l}>{l}</option>)}</select></label>
        </div>
        <p className="tiny muted" style={{ margin: 0 }}>The draft opens in the editor, saved as pending_review: check the patient facts and the checklist before approving it.</p>
        <div className="row end"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={busy || topic.trim().length < 3} onClick={() => void run()}>{busy ? 'Writing the station (up to a minute)...' : 'Generate'}</button></div>
      </div>
    </Modal>
  )
}

const csv = (xs: string[] | undefined) => (xs ?? []).join(', ')
const uncsv = (s: string) => s.split(',').map((x) => x.trim()).filter(Boolean)
// checklist keywords are an AND of OR-groups: "a, b | c, d" = (a or b) and (c or d)
const groupsText = (g: string[][] | undefined) => (g ?? []).map((x) => x.join(', ')).join(' | ')
const parseGroups = (s: string) => s.split('|').map(uncsv).filter((g) => g.length)

export function StationEditor({ initial, onClose, onSaved }: { initial: Station; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [st, setSt] = useState<Station>(initial)
  const [issues, setIssues] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const ps = st.patient_state
  const persona = ps.persona ?? {}
  const facts = ps.facts ?? []
  const setPs = (patch: Partial<Station['patient_state']>) => setSt({ ...st, patient_state: { ...ps, ...patch } })
  const setFact = (i: number, patch: Partial<Fact>) => setPs({ facts: facts.map((f, j) => (j === i ? { ...f, ...patch } : f)) })
  const setItem = (i: number, patch: Partial<CheckItem>) => setSt({ ...st, checklist: st.checklist.map((c, j) => (j === i ? { ...c, ...patch } : c)) })
  const nextId = (prefix: string, ids: string[]) => { let n = ids.length + 1; while (ids.includes(`${prefix}${n}`)) n += 1; return `${prefix}${n}` }
  const save = async () => {
    setBusy(true); setIssues([])
    const { id, ...rest } = st
    const body = { ...rest, common_mistakes: st.common_mistakes.map((m) => m.trim()).filter(Boolean) }
    try { await (id ? api.put(`/admin/osce/${id}`, body) : api.post('/admin/osce', body)); toast('Station saved'); onSaved() } catch (e) { setIssues(issuesOf(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title={st.id ? `Edit station - ${initial.title}` : 'New OSCE station'} onClose={onClose} wide>
      <div className="col">
        {issues.length > 0 && <Alert tone="error"><ul style={{ margin: 0, paddingInlineStart: '1.1rem' }}>{issues.map((i) => <li key={i}>{i}</li>)}</ul></Alert>}
        <h3 style={{ margin: 0 }}>Station</h3>
        <div className="grid g3">
          <label className="field">Title<input className="input" dir="auto" value={st.title} onChange={(e) => setSt({ ...st, title: e.target.value })} /></label>
          <label className="field">Type<select className="input" value={st.station_type} onChange={(e) => setSt({ ...st, station_type: e.target.value })}>{STATION_TYPES.map((x) => <option key={x}>{x}</option>)}</select></label>
          <label className="field">Specialty<input className="input" value={st.specialty} onChange={(e) => setSt({ ...st, specialty: e.target.value })} /></label>
          <label className="field">Language<select className="input" value={st.language} onChange={(e) => setSt({ ...st, language: e.target.value })}>{LANGS.map((l) => <option key={l}>{l}</option>)}</select></label>
          <label className="field">Difficulty<select className="input" value={st.difficulty} onChange={(e) => setSt({ ...st, difficulty: Number(e.target.value) })}>{[1, 2, 3, 4, 5].map((d) => <option key={d}>{d}</option>)}</select></label>
          <label className="field">Minutes<input className="input" type="number" min={1} max={30} value={st.duration_min} onChange={(e) => setSt({ ...st, duration_min: Number(e.target.value) })} /></label>
        </div>
        <label className="field">Instructions the student reads at the door<textarea className="input" rows={3} dir="auto" value={st.candidate_instructions} onChange={(e) => setSt({ ...st, candidate_instructions: e.target.value })} /></label>

        <h3 style={{ margin: '.5rem 0 0' }}>Simulated patient (hidden from the student)</h3>
        <div className="grid g3">
          {(['name', 'age', 'sex', 'occupation', 'demeanor'] as const).map((k) => <label key={k} className="field">{k}<input className="input" dir="auto" value={String(persona[k] ?? '')} onChange={(e) => setPs({ persona: { ...persona, [k]: k === 'age' ? Number(e.target.value) || e.target.value : e.target.value } })} /></label>)}
        </div>
        <label className="field">First sentence of the patient<input className="input" dir="auto" value={ps.opening ?? ''} onChange={(e) => setPs({ opening: e.target.value })} /></label>
        <label className="field">Reply to anything not covered below<input className="input" dir="auto" value={ps.default_reply ?? ''} onChange={(e) => setPs({ default_reply: e.target.value })} /></label>
        <div className="small muted">Facts: the patient reveals a fact only when the student's question contains one of its keywords.</div>
        <div className="table-wrap"><table className="tbl"><thead><tr><th style={{ width: 120 }}>Topic</th><th>Keywords (comma separated)</th><th>Patient's answer</th><th /></tr></thead><tbody>
          {facts.map((f, i) => (
            <tr key={f.id}><td><input className="input" value={f.topic} onChange={(e) => setFact(i, { topic: e.target.value })} aria-label={`fact ${i + 1} topic`} /></td>
              <td><input className="input" dir="auto" value={csv(f.keywords)} onChange={(e) => setFact(i, { keywords: uncsv(e.target.value) })} aria-label={`fact ${i + 1} keywords`} /></td>
              <td><textarea className="input" rows={2} dir="auto" value={f.reveal} onChange={(e) => setFact(i, { reveal: e.target.value })} aria-label={`fact ${i + 1} answer`} /></td>
              <td><button className="btn sm danger" onClick={() => setPs({ facts: facts.filter((_, j) => j !== i) })} aria-label="remove fact">×</button></td></tr>))}
        </tbody></table></div>
        <div><button className="btn sm" onClick={() => setPs({ facts: [...facts, { id: nextId('f', facts.map((f) => f.id)), topic: '', keywords: [], reveal: '' }] })}>+ Add fact</button></div>

        <h3 style={{ margin: '.5rem 0 0' }}>Examiner checklist</h3>
        <div className="small muted">An item is ticked when the student asked about its linked fact, or (without a link) when their words contain one of its keywords.</div>
        <div className="table-wrap"><table className="tbl"><thead><tr><th>What the examiner ticks</th><th style={{ width: 120 }}>Domain</th><th style={{ width: 70 }}>Points</th><th style={{ width: 150 }}>Linked fact / keywords</th><th>Critical</th><th /></tr></thead><tbody>
          {st.checklist.map((c, i) => (
            <tr key={c.id}><td><input className="input" dir="auto" value={c.text} onChange={(e) => setItem(i, { text: e.target.value })} aria-label={`item ${i + 1}`} /></td>
              <td><select className="input" value={c.domain ?? 'history'} onChange={(e) => setItem(i, { domain: e.target.value })}>{DOMAINS.map((d) => <option key={d}>{d}</option>)}</select></td>
              <td><input className="input" type="number" min={1} max={5} value={c.points ?? 1} onChange={(e) => setItem(i, { points: Number(e.target.value) })} /></td>
              <td><select className="input" value={c.topic ?? ''} onChange={(e) => setItem(i, { topic: e.target.value || undefined })} aria-label={`item ${i + 1} fact`}><option value="">(keywords)</option>{facts.filter((f) => f.topic).map((f) => <option key={f.id} value={f.topic}>{f.topic}</option>)}</select>
                {!c.topic && <input className="input mt-s" dir="auto" placeholder="a, b | c, d" title="comma = any of these words; | = and also one of these" value={groupsText(c.keywords)} onChange={(e) => setItem(i, { keywords: parseGroups(e.target.value) })} aria-label={`item ${i + 1} keywords`} />}</td>
              <td><input type="checkbox" checked={!!c.critical} onChange={(e) => setItem(i, { critical: e.target.checked })} aria-label={`item ${i + 1} critical`} /></td>
              <td><button className="btn sm danger" onClick={() => setSt({ ...st, checklist: st.checklist.filter((_, j) => j !== i) })} aria-label="remove item">×</button></td></tr>))}
        </tbody></table></div>
        <div><button className="btn sm" onClick={() => setSt({ ...st, checklist: [...st.checklist, { id: nextId('c', st.checklist.map((c) => c.id)), domain: 'history', text: '', points: 1 }] })}>+ Add checklist item</button></div>

        <label className="field">Common mistakes (one per line)<textarea className="input" rows={3} dir="auto" value={st.common_mistakes.join('\n')} onChange={(e) => setSt({ ...st, common_mistakes: e.target.value.split('\n') })} /></label>
        <label className="field">Model approach (shown after the attempt)<textarea className="input" rows={3} dir="auto" value={st.model_approach} onChange={(e) => setSt({ ...st, model_approach: e.target.value })} /></label>
        <div className="row between">
          <label className="field" style={{ minWidth: 200 }}>Status<select className="input" value={st.status} onChange={(e) => setSt({ ...st, status: e.target.value })}>{STATUSES.map((s) => <option key={s}>{s}</option>)}</select></label>
          <div className="row"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={busy || st.title.trim().length < 3} onClick={() => void save()}>{busy ? 'Saving...' : 'Save station'}</button></div>
        </div>
      </div>
    </Modal>
  )
}
