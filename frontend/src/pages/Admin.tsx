import { useState, type FormEvent } from 'react'
import { api, errorMessage } from '../api/client'
import { Alert, Badge, Empty, Loading, Modal, PageHeader, Tabs, pct, useAsync, useToast } from '../components/ui'
import { useAuth, useT } from '../state/app'
import { CurriculumTab, GenerateDialog, ImportDialog, OsceTab, QuestionDialog, type EditableQuestion } from './AdminContent'

type Tab = 'users' | 'content' | 'curriculum' | 'osce' | 'knowledge' | 'billing' | 'analytics' | 'audit' | 'ai'
const STATUSES = ['draft', 'pending_review', 'validated', 'approved', 'rejected'] as const
const statusTone = (s: string) => (s === 'approved' ? 'ok' : s === 'rejected' ? 'bad' : s === 'pending_review' ? 'warn' : 'blue') as 'ok' | 'bad' | 'warn' | 'blue'

// ---------------------------------------------------------------- users
interface AUser { id: string; email: string; role: string; is_active: boolean; plan: string; plan_expires_at: string | null; name: string; last_login_at: string | null }
function Users() {
  const toast = useToast()
  const { user: me } = useAuth()
  const [q, setQ] = useState('')
  const [planFor, setPlanFor] = useState<{ user: AUser; plan: string } | null>(null)
  const { data, loading, reload } = useAsync(() => api.get<{ items: AUser[]; total: number }>('/admin/users', { q, limit: 100 }), [q])
  const run = async (fn: () => Promise<unknown>) => { try { await fn(); reload() } catch (e) { toast(errorMessage(e)) } }
  // FREE needs no duration; a paid plan always goes through the dialog so it is never granted forever by accident.
  const pickPlan = (u: AUser, plan: string) => (plan === 'FREE' ? void run(() => api.put(`/admin/users/${u.id}/subscription`, { plan })) : setPlanFor({ user: u, plan }))
  return (
    <>
      <input className="input mb" placeholder="Search email" value={q} onChange={(e) => setQ(e.target.value)} />
      {loading && !data ? <Loading /> : !data?.items.length ? <Empty /> : (
        <div className="card table-wrap"><table className="tbl"><thead><tr><th>Email</th><th>Role</th><th>Plan</th><th>Last login</th><th /></tr></thead><tbody>{data.items.map((u) => (
          <tr key={u.id}>
            <td>{u.email}<div className="tiny muted">{u.name}</div></td>
            <td><select className="input" style={{ minHeight: 32, paddingBlock: 2 }} value={u.role} disabled={u.id === me?.id} onChange={(e) => void run(() => api.patch(`/admin/users/${u.id}`, { role: e.target.value }))}>{['student', 'editor', 'admin'].map((r) => <option key={r}>{r}</option>)}</select></td>
            <td>{u.plan === 'ADMIN' ? <Badge tone="warn">ADMIN</Badge> : <>
              <select className="input" style={{ minHeight: 32, paddingBlock: 2 }} value={u.plan} aria-label={`plan of ${u.email}`} onChange={(e) => pickPlan(u, e.target.value)}>{['FREE', 'PRO', 'PREMIUM'].map((r) => <option key={r}>{r}</option>)}</select>
              {u.plan !== 'FREE' && <div className="tiny muted">{u.plan_expires_at ? `until ${new Date(u.plan_expires_at).toLocaleDateString()}` : 'no end date'}</div>}
            </>}</td>
            <td className="small muted">{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : '-'}</td>
            <td><div className="row" style={{ flexWrap: 'nowrap' }}>
              <button className={`btn sm ${u.is_active ? 'danger' : ''}`} disabled={u.id === me?.id} onClick={() => void run(() => api.patch(`/admin/users/${u.id}`, { is_active: !u.is_active }))}>{u.is_active ? 'Disable' : 'Enable'}</button>
              <button className="btn sm" onClick={() => void run(async () => { const r = await api.post<{ revoked: number }>(`/admin/users/${u.id}/revoke-sessions`); toast(`${r.revoked} session(s) revoked`) })}>Revoke sessions</button></div></td>
          </tr>))}</tbody></table><p className="tiny muted" style={{ margin: '.5rem' }}>{data.total} users</p></div>)}
      {planFor && <PlanDialog user={planFor.user} plan={planFor.plan} onClose={() => setPlanFor(null)} onDone={() => { setPlanFor(null); reload() }} />}
    </>
  )
}

function PlanDialog({ user, plan, onClose, onDone }: { user: AUser; plan: string; onClose: () => void; onDone: () => void }) {
  const toast = useToast()
  const [days, setDays] = useState(30)
  const [forever, setForever] = useState(false)
  const [busy, setBusy] = useState(false)
  const valid = forever || (Number.isInteger(days) && days >= 1 && days <= 3650)
  const save = async () => {
    setBusy(true)
    try { await api.put(`/admin/users/${user.id}/subscription`, forever ? { plan } : { plan, days }); toast(`${user.email}: ${plan} ${forever ? 'with no end date' : `for ${days} days`}`); onDone() }
    catch (e) { toast(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title={`Set plan - ${user.email}`} onClose={onClose}>
      <div className="col">
        <p style={{ margin: 0 }}><strong>{plan}</strong></p>
        <label className="field">Duration (days)<input className="input" type="number" min={1} max={3650} value={days} disabled={forever} onChange={(e) => setDays(Number(e.target.value))} /></label>
        <label className="row small" style={{ gap: '.4rem' }}><input type="checkbox" checked={forever} onChange={(e) => setForever(e.target.checked)} /> No end date (gift / staff account)</label>
        <p className="tiny muted">{forever ? 'The plan stays until you change it.' : valid ? `Expires on ${new Date(Date.now() + days * 86400000).toLocaleDateString()}, then the account returns to FREE.` : 'Enter 1 to 3650 days.'}</p>
        <div className="row end"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={busy || !valid} onClick={() => void save()}>{busy ? 'Saving...' : 'Confirm'}</button></div>
      </div>
    </Modal>
  )
}

// ---------------------------------------------------------------- content review
interface AQ { id: string; stem: string; options: { key: string; text: string }[]; correct_key: string; explanation: string; status: string; origin: string; difficulty: number; subject_id: string | null; topic_id: string | null; language: string; references: unknown[]; validation: { llm_checked?: boolean; warnings?: string[]; llm?: { verdict?: string; issues?: string[] } } | null }
interface ACase { id: string; title: string; specialty: string; difficulty: number; status: string; origin: string; issues: string[] }
function Content() {
  const toast = useToast()
  const [status, setStatus] = useState('pending_review')
  const [genOpen, setGenOpen] = useState(false)
  const [topic, setTopic] = useState('')
  const [specialty, setSpecialty] = useState('')
  const [busy, setBusy] = useState(false)
  const [tool, setTool] = useState<'new' | 'import' | 'generate' | null>(null)
  const [editQ, setEditQ] = useState<EditableQuestion | null>(null)
  const qs = useAsync(() => api.get<{ items: AQ[]; total: number }>('/admin/questions', { status, limit: 50 }), [status])
  const cases = useAsync(() => api.get<{ items: ACase[] }>('/admin/cases'), [])
  const act = async (fn: () => Promise<unknown>, after: () => void) => { try { await fn(); after() } catch (e) { toast(errorMessage(e)) } }
  const gen = async () => { setBusy(true); try { await api.post('/admin/cases/generate', { topic, specialty }); toast('Draft saved for review'); setGenOpen(false); cases.reload() } catch (e) { toast(errorMessage(e)) } finally { setBusy(false) } }
  return (
    <div className="col">
      <div className="card">
        <div className="row between"><h3 style={{ margin: 0 }}>Questions ({qs.data?.total ?? 0})</h3>
          <div className="row"><button className="btn sm" onClick={() => setTool('new')}>+ New question</button><button className="btn sm" onClick={() => setTool('import')}>Import from Excel</button><button className="btn sm primary" onClick={() => setTool('generate')}>Generate with AI</button>
            <select className="input" style={{ width: 'auto' }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="question status">{STATUSES.map((s) => <option key={s}>{s}</option>)}</select></div></div>
        {qs.loading && !qs.data ? <Loading /> : !qs.data?.items.length ? <Empty /> : <div className="col mt">{qs.data.items.map((q) => (
          <div key={q.id} className="source">
            <div className="row between"><strong dir="auto">{q.stem}</strong><div className="row"><Badge tone={statusTone(q.status)}>{q.status}</Badge><Badge>{q.origin}</Badge></div></div>
            <ol type="A" className="small" style={{ margin: '.4rem 0' }}>{q.options.map((o) => <li key={o.key} dir="auto" style={{ fontWeight: o.key === q.correct_key ? 700 : 400 }}>{o.text}</li>)}</ol>
            <div className="tiny muted" dir="auto">{q.explanation}</div>
            {q.validation && <div className="tiny mt-s">{q.validation.llm_checked ? 'AI-checked' : 'not AI-checked'}{q.validation.warnings?.length ? ` - warnings: ${q.validation.warnings.join('; ')}` : ''}</div>}
            <div className="row mt-s">
              <button className="btn sm primary" onClick={() => void act(() => api.post(`/admin/questions/${q.id}/status`, { status: 'approved' }), qs.reload)}>Approve</button>
              <button className="btn sm danger" onClick={() => void act(() => api.post(`/admin/questions/${q.id}/status`, { status: 'rejected' }), qs.reload)}>Reject</button>
              <button className="btn sm" onClick={() => void act(() => api.post(`/admin/questions/${q.id}/validate`), qs.reload)}>Re-validate</button>
              <button className="btn sm" onClick={() => setEditQ({ id: q.id, stem: q.stem, options: q.options, correct_key: q.correct_key, explanation: q.explanation, difficulty: q.difficulty, subject_id: q.subject_id, topic_id: q.topic_id, language: q.language, status: q.status, references: q.references })}>Edit</button>
              <button className="btn sm danger" onClick={() => { if (confirm('Delete this question?')) void act(() => api.del(`/admin/questions/${q.id}`), qs.reload) }}>Delete</button>
            </div>
          </div>))}</div>}
      </div>
      <div className="card">
        <div className="row between"><h3 style={{ margin: 0 }}>Clinical cases</h3><button className="btn sm primary" onClick={() => setGenOpen(true)}>AI draft</button></div>
        {cases.loading && !cases.data ? <Loading /> : <table className="tbl mt"><tbody>{cases.data?.items.map((c) => (
          <tr key={c.id}><td dir="auto">{c.title}{c.issues.length > 0 && <div className="tiny" style={{ color: 'var(--bad)' }}>{c.issues.join('; ')}</div>}</td><td><Badge>{c.origin}</Badge></td>
            <td><select className="input" style={{ minHeight: 32, paddingBlock: 2 }} value={c.status} onChange={(e) => void act(() => api.post(`/admin/cases/${c.id}/status`, { status: e.target.value }), cases.reload)}>{STATUSES.map((s) => <option key={s}>{s}</option>)}</select></td></tr>))}</tbody></table>}
      </div>
      {tool === 'new' && <QuestionDialog onClose={() => setTool(null)} onSaved={() => { setTool(null); qs.reload() }} />}
      {editQ && <QuestionDialog initial={editQ} onClose={() => setEditQ(null)} onSaved={() => { setEditQ(null); qs.reload() }} />}
      {tool === 'import' && <ImportDialog onClose={() => setTool(null)} onDone={qs.reload} />}
      {tool === 'generate' && <GenerateDialog onClose={() => setTool(null)} onDone={qs.reload} />}
      {genOpen && <Modal title="AI case draft" onClose={() => setGenOpen(false)}><div className="col">
        <label className="field">Topic<input className="input" value={topic} onChange={(e) => setTopic(e.target.value)} maxLength={200} /></label>
        <label className="field">Specialty<input className="input" value={specialty} onChange={(e) => setSpecialty(e.target.value)} /></label>
        <p className="tiny muted">Drafts are grounded in retrieved sources and saved as pending review - never published automatically.</p>
        <div className="row end"><button className="btn" onClick={() => setGenOpen(false)}>Cancel</button><button className="btn primary" disabled={busy || topic.trim().length < 3} onClick={() => void gen()}>{busy ? 'Working...' : 'Generate'}</button></div></div></Modal>}
    </div>
  )
}

// ---------------------------------------------------------------- knowledge
interface ASource { id: string; title: string; source_type: string; authority_tier: number; publisher: string; origin: string; is_trusted: boolean; published_date: string; pmid: string; doi: string }
interface ADoc { id: string; title: string; filename: string; status: string; char_count: number; visibility: string }
function Knowledge() {
  const toast = useToast()
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [srcType, setSrcType] = useState('educational')
  const [tier, setTier] = useState(3)
  const [publisher, setPublisher] = useState('')
  const [url, setUrl] = useState('')
  const [err, setErr] = useState('')
  const [impUrl, setImpUrl] = useState('')
  const [impLang, setImpLang] = useState('')
  const sources = useAsync(() => api.get<{ items: ASource[]; total: number }>('/admin/sources', { q, limit: 50 }), [q])
  const importUrl = async () => {
    setBusy(true); setErr('')
    try { const r = await api.post<{ source: ASource & { language: string; source_kind: string }; chunks: number }>('/admin/sources/import-url', { url: impUrl.trim(), language: impLang }); toast(`Imported: tier ${r.source.authority_tier}, ${r.source.source_kind}, ${r.source.language}, ${r.chunks} chunks`); setImpUrl(''); docs.reload(); sources.reload() } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  const docs = useAsync(() => api.get<{ items: ADoc[]; total: number }>('/admin/documents', { limit: 50 }), [])
  const upload = async (e: FormEvent) => {
    e.preventDefault(); if (!file) return
    setBusy(true); setErr('')
    try {
      const f = new FormData(); f.append('file', file); f.append('title', title); f.append('source_type', srcType); f.append('authority_tier', String(tier)); f.append('publisher', publisher); f.append('url', url)
      const r = await api.upload<{ chunks: number; duplicate: boolean; warnings: string[] }>('/admin/documents', f)
      toast(r.duplicate ? 'Duplicate document - skipped' : `Indexed ${r.chunks} chunks`); setFile(null); setTitle(''); docs.reload(); sources.reload()
    } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  return (
    <div className="col">
      <form className="card col" onSubmit={(e) => void upload(e)}>
        <h3>Upload knowledge document</h3>{err && <Alert tone="error">{err}</Alert>}
        <div className="grid g3">
          <label className="field">File (PDF, DOCX, TXT, MD)<input className="input" type="file" accept=".pdf,.docx,.txt,.md" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
          <label className="field">Title<input className="input" value={title} onChange={(e) => setTitle(e.target.value)} /></label>
          <label className="field">Type<select className="input" value={srcType} onChange={(e) => setSrcType(e.target.value)}>{['guideline', 'systematic_review', 'rct', 'textbook', 'educational', 'drug_label', 'other'].map((x) => <option key={x}>{x}</option>)}</select></label>
          <label className="field">Authority tier (1 best)<select className="input" value={tier} onChange={(e) => setTier(Number(e.target.value))}>{[1, 2, 3, 4, 5].map((x) => <option key={x}>{x}</option>)}</select></label>
          <label className="field">Publisher<input className="input" value={publisher} onChange={(e) => setPublisher(e.target.value)} /></label>
          <label className="field">URL<input className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://..." /></label>
        </div>
        <div className="row"><button className="btn primary" disabled={!file || busy}>{busy ? 'Indexing...' : 'Upload & index'}</button>
          <button type="button" className="btn" onClick={async () => { try { const r = await api.post<Record<string, number>>('/admin/knowledge/reindex'); toast(JSON.stringify(r)) } catch (x) { toast(errorMessage(x)) } }}>Re-index missing embeddings</button></div>
      </form>
      <div className="card col"><h3>Import an official document by URL</h3>
        <p className="small muted" style={{ margin: 0 }}>Guideline pages or PDFs from listed authoritative domains (AWMF, RKI, BfArM, Russian Ministry of Health, WHO, national ministries, ...). Authority tier and publisher type are assigned by the source registry, not by the language of the page.</p>
        <div className="row" style={{ flexWrap: 'nowrap' }}><input className="input" placeholder="https://register.awmf.org/..." value={impUrl} onChange={(e) => setImpUrl(e.target.value)} dir="ltr" />
          <select className="input" style={{ width: 'auto' }} value={impLang} onChange={(e) => setImpLang(e.target.value)} aria-label="language"><option value="">auto</option>{['en', 'de', 'ru', 'ar'].map((l) => <option key={l}>{l}</option>)}</select>
          <button className="btn primary" disabled={busy || impUrl.trim().length < 8} onClick={() => void importUrl()}>Import</button></div></div>
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <div className="card"><h3>Documents ({docs.data?.total ?? 0})</h3>
          {docs.loading && !docs.data ? <Loading /> : <table className="tbl"><tbody>{docs.data?.items.map((d) => <tr key={d.id}><td dir="auto">{d.title}<div className="tiny muted">{d.filename} - {d.char_count} chars</div></td><td><Badge tone={d.status === 'ready' ? 'ok' : 'warn'}>{d.status}</Badge></td><td><button className="btn sm danger" onClick={async () => { if (confirm('Delete document and its chunks?')) { await api.del(`/admin/documents/${d.id}`); docs.reload() } }}>Delete</button></td></tr>)}</tbody></table>}
        </div>
        <div className="card"><h3>Sources ({sources.data?.total ?? 0})</h3><input className="input mb" placeholder="Search title" value={q} onChange={(e) => setQ(e.target.value)} />
          {sources.loading && !sources.data ? <Loading /> : <div className="col" style={{ maxHeight: 460, overflowY: 'auto', gap: '.4rem' }}>{sources.data?.items.map((s) => (
            <div key={s.id} className="source"><div dir="auto"><strong className="small">{s.title}</strong></div>
              <div className="meta mt-s"><Badge>T{s.authority_tier}</Badge><Badge>{s.source_type}</Badge><Badge>{s.origin}</Badge>{s.pmid && <Badge>PMID {s.pmid}</Badge>}<Badge tone={s.is_trusted ? 'ok' : 'bad'}>{s.is_trusted ? 'trusted' : 'untrusted'}</Badge></div></div>))}</div>}
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- billing
interface BillingOverview { contacts: Record<string, string>; subscriptions: { source: string; plan: string; status: string; count: number }[]; manual_requests_pending: number; expiring_within_7_days: number }
interface ManualReq {
  id: string; user_id: string; email: string | null; requested_plan: string; status: string; contact_channel: string; message: string
  created_at: string; reviewed_at: string | null; reviewed_by: string | null; admin_note: string; payment_reference: string
  activated_at: string | null; activated_plan: string | null; expires_at: string | null
}
const MANUAL_STATUS_TONE: Record<string, 'ok' | 'bad' | 'warn' | 'blue'> = { pending: 'warn', contacted: 'blue', payment_pending: 'blue', approved: 'ok', rejected: 'bad', cancelled: 'bad' }

function ManualRequestsSection() {
  const toast = useToast()
  const [status, setStatus] = useState('pending')
  const [plan, setPlan] = useState('')
  const [activateFor, setActivateFor] = useState<ManualReq | null>(null)
  const [rejectFor, setRejectFor] = useState<ManualReq | null>(null)
  const [rejectNote, setRejectNote] = useState('')
  const { data, loading, reload } = useAsync(() => api.get<{ items: ManualReq[]; total: number }>('/admin/billing/manual-requests', { status, plan, limit: 100 }), [status, plan])
  const setReqStatus = async (id: string, s: string) => { try { await api.post(`/admin/billing/manual-requests/${id}/status`, { status: s }); reload() } catch (e) { toast(errorMessage(e)) } }
  const doReject = async () => {
    if (!rejectFor) return
    try { await api.post(`/admin/billing/manual-requests/${rejectFor.id}/reject`, { admin_note: rejectNote || null }); toast('Rejected'); setRejectFor(null); reload() } catch (e) { toast(errorMessage(e)) }
  }
  return (
    <div className="card">
      <div className="row between"><h3 style={{ margin: 0 }}>Manual subscription requests</h3>
        <div className="row">
          <select className="input" style={{ width: 'auto' }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="status">
            {['pending', 'contacted', 'payment_pending', 'approved', 'rejected', 'cancelled', ''].map((s) => <option key={s} value={s}>{s || 'all'}</option>)}
          </select>
          <select className="input" style={{ width: 'auto' }} value={plan} onChange={(e) => setPlan(e.target.value)} aria-label="plan">
            <option value="">all plans</option><option value="PRO">PRO</option><option value="PREMIUM">PREMIUM</option>
          </select>
        </div>
      </div>
      {loading && !data ? <Loading /> : !data?.items.length ? <Empty /> : (
        <div className="table-wrap mt"><table className="tbl"><thead><tr><th>User</th><th>Plan</th><th>Status</th><th>Requested</th><th>Contact</th><th>Note</th><th>Payment ref</th><th /></tr></thead><tbody>
          {data.items.map((r) => (
            <tr key={r.id}>
              <td className="small">{r.email ?? r.user_id}</td>
              <td>{r.requested_plan}</td>
              <td><Badge tone={MANUAL_STATUS_TONE[r.status]}>{r.status}</Badge></td>
              <td className="small">{new Date(r.created_at).toLocaleString()}</td>
              <td className="small">{r.contact_channel}{r.message && <div className="tiny muted" dir="auto">{r.message}</div>}</td>
              <td className="tiny muted" dir="auto">{r.admin_note}</td>
              <td className="tiny muted">{r.payment_reference}</td>
              <td><div className="row" style={{ flexWrap: 'nowrap' }}>
                {(r.status === 'pending' || r.status === 'contacted' || r.status === 'payment_pending') && <>
                  {r.status === 'pending' && <button className="btn sm" onClick={() => void setReqStatus(r.id, 'contacted')}>Contacted</button>}
                  {r.status !== 'payment_pending' && <button className="btn sm" onClick={() => void setReqStatus(r.id, 'payment_pending')}>Payment pending</button>}
                  <button className="btn sm primary" onClick={() => setActivateFor(r)}>Approve</button>
                  <button className="btn sm danger" onClick={() => { setRejectFor(r); setRejectNote('') }}>Reject</button>
                </>}
              </div></td>
            </tr>
          ))}
        </tbody></table></div>
      )}
      {activateFor && <ActivateDialog req={activateFor} onClose={() => setActivateFor(null)} onDone={() => { setActivateFor(null); reload() }} />}
      {rejectFor && (
        <Modal title={`Reject request - ${rejectFor.email ?? rejectFor.user_id}`} onClose={() => setRejectFor(null)}>
          <div className="col">
            <label className="field">Reason (optional, shown only to admins)<textarea className="input" rows={3} maxLength={500} value={rejectNote} onChange={(e) => setRejectNote(e.target.value)} /></label>
            <div className="row end"><button className="btn" onClick={() => setRejectFor(null)}>Cancel</button><button className="btn danger" onClick={() => void doReject()}>Reject</button></div>
          </div>
        </Modal>
      )}
    </div>
  )
}

function ActivateDialog({ req, onClose, onDone }: { req: ManualReq; onClose: () => void; onDone: () => void }) {
  const toast = useToast()
  const [plan, setPlan] = useState(req.requested_plan)
  const [days, setDays] = useState(30)
  const [ref, setRef] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const expiresOn = new Date(Date.now() + days * 86400000).toLocaleDateString()
  const confirmActivate = async () => {
    setBusy(true)
    try { await api.post(`/admin/billing/manual-requests/${req.id}/activate`, { plan, days, payment_reference: ref || null, admin_note: note || null }); setDone(true) }
    catch (e) { toast(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title={`Activate subscription - ${req.email ?? req.user_id}`} onClose={done ? onDone : onClose}>
      {done ? (
        <div className="col"><Alert tone="ok">Activated: {plan} until {expiresOn}.</Alert><div className="row end"><button className="btn primary" onClick={onDone}>Close</button></div></div>
      ) : (
        <div className="col">
          <label className="field">Plan<select className="input" value={plan} onChange={(e) => setPlan(e.target.value)}><option value="PRO">PRO</option><option value="PREMIUM">PREMIUM</option></select></label>
          <label className="field">Duration (days)<input className="input" type="number" min={1} max={3650} value={days} onChange={(e) => setDays(Number(e.target.value))} /></label>
          <p className="tiny muted">Expires on {expiresOn}.</p>
          <label className="field">Payment reference (optional)<input className="input" value={ref} onChange={(e) => setRef(e.target.value)} maxLength={120} /></label>
          <label className="field">Admin note (optional)<textarea className="input" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <div className="row end"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={busy} onClick={() => void confirmActivate()}>{busy ? 'Activating...' : 'Confirm activation'}</button></div>
        </div>
      )}
    </Modal>
  )
}

function BillingTab() {
  const ov = useAsync(() => api.get<BillingOverview>('/admin/billing/overview'), [])
  if (ov.loading && !ov.data) return <Loading />
  if (!ov.data) return <Alert tone="error">{ov.error}</Alert>
  const d = ov.data
  const contacts = Object.entries(d.contacts)
  return (
    <div className="col">
      {contacts.length === 0 && <Alert tone="error">No contact channel is configured (MANUAL_BILLING_TELEGRAM_URL / _WHATSAPP_URL / _EMAIL): users cannot request a paid plan.</Alert>}
      {d.manual_requests_pending > 0 && <Alert tone="warn">{d.manual_requests_pending} manual subscription request(s) awaiting review below.</Alert>}
      {d.expiring_within_7_days > 0 && <Alert tone="warn">{d.expiring_within_7_days} paid subscription(s) expire within 7 days.</Alert>}
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <div className="card"><h3>Subscriptions</h3>{d.subscriptions.length === 0 ? <p className="muted small">none yet</p> : <table className="tbl"><tbody>{d.subscriptions.map((s, i) => <tr key={i}><td>{s.source}</td><td>{s.plan}</td><td><Badge tone={s.status === 'active' ? 'ok' : ''}>{s.status}</Badge></td><td>{s.count}</td></tr>)}</tbody></table>}</div>
        <div className="card"><h3>Contact channels</h3>{contacts.length === 0 ? <p className="muted small">none configured</p> : <table className="tbl"><tbody>{contacts.map(([ch, v]) => <tr key={ch}><td><strong>{ch}</strong></td><td className="small">{v}</td></tr>)}</tbody></table>}
          <p className="tiny muted mt-s">Users pay outside ANATOVA through these channels; approve the request below to activate the plan.</p>
        </div>
      </div>
      <ManualRequestsSection />
    </div>
  )
}

// ---------------------------------------------------------------- analytics / audit / ai
interface Analytics { users: { total: number; active_7d: number; new_7d: number; by_plan: Record<string, number> }; content: Record<string, unknown>; engagement: Record<string, number | null>; feedback: { positive: number; negative: number }; top_queries: { query: string; count: number }[]; cache: Record<string, unknown> }
function AnalyticsTab() {
  const { data, loading, error } = useAsync(() => api.get<Analytics>('/admin/analytics'), [])
  if (loading) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>
  const stat = (v: unknown, l: string) => <div className="card stat" key={l}><span className="v">{v === null || v === undefined ? '-' : typeof v === 'number' && l.includes('accuracy') ? pct(v) : String(v)}</span><span className="l">{l}</span></div>
  return (
    <div className="col">
      <div className="grid g4">{stat(data.users.total, 'users')}{stat(data.users.active_7d, 'active (7d)')}{stat(data.users.new_7d, 'new (7d)')}{Object.entries(data.users.by_plan).map(([p, n]) => stat(n, p))}</div>
      <div className="grid g4">{Object.entries(data.engagement).map(([k, v]) => stat(v, k.replaceAll('_', ' ')))}{stat(data.feedback.positive, 'thumbs up')}{stat(data.feedback.negative, 'thumbs down')}</div>
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <div className="card"><h3>Content</h3><table className="tbl"><tbody>{Object.entries(data.content).map(([k, v]) => <tr key={k}><td>{k.replaceAll('_', ' ')}</td><td>{typeof v === 'object' ? JSON.stringify(v) : String(v)}</td></tr>)}</tbody></table></div>
        <div className="card"><h3>Top searches</h3>{data.top_queries.length === 0 ? <p className="muted">-</p> : <table className="tbl"><tbody>{data.top_queries.map((x) => <tr key={x.query}><td dir="auto">{x.query}</td><td>{x.count}</td></tr>)}</tbody></table>}</div>
      </div>
    </div>
  )
}

interface Audit { id: string; user_id: string | null; action: string; entity: string; entity_id: string; ip: string; created_at: string; meta: Record<string, unknown> }
function AuditTab() {
  const [action, setAction] = useState('')
  const { data, loading } = useAsync(() => api.get<{ items: Audit[]; total: number }>('/admin/audit-logs', { action, limit: 100 }), [action])
  return (
    <>
      <input className="input mb" placeholder="Filter by action prefix, e.g. auth. or admin." value={action} onChange={(e) => setAction(e.target.value)} />
      {loading && !data ? <Loading /> : <div className="card table-wrap"><table className="tbl"><thead><tr><th>Time</th><th>Action</th><th>Entity</th><th>IP</th><th>Details</th></tr></thead><tbody>{data?.items.map((a) => <tr key={a.id}><td className="small">{new Date(a.created_at).toLocaleString()}</td><td><Badge>{a.action}</Badge></td><td className="small">{a.entity} {a.entity_id.slice(0, 8)}</td><td className="small">{a.ip}</td><td className="tiny muted">{Object.keys(a.meta).length ? JSON.stringify(a.meta) : ''}</td></tr>)}</tbody></table></div>}
    </>
  )
}

interface Health { configured_default: string; providers: Record<string, { configured: boolean; reachable: boolean; model_count: number; circuit_open: boolean }>; roles: Record<string, { provider: string; model: string }[]>; embedding: Record<string, unknown>; extractive_fallback: boolean }
function AiTab() {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const [check, setCheck] = useState<Record<string, { ok: boolean; provider?: string; model?: string; latency_ms?: number; error?: string }> | null>(null)
  const { data, loading, reload } = useAsync(() => api.get<Health>('/admin/ai/health', { refresh: true }), [])
  const validate = async () => { setBusy(true); try { setCheck(await api.post('/admin/ai/validate')) } catch (e) { toast(errorMessage(e)) } finally { setBusy(false) } }
  if (loading && !data) return <Loading />
  if (!data) return null
  return (
    <div className="col">
      {data.extractive_fallback && <Alert tone="warn">No AI model is reachable: answers are extractive summaries of retrieved sources.</Alert>}
      <div className="card"><div className="row between"><h3 style={{ margin: 0 }}>Providers</h3><div className="row"><button className="btn sm" onClick={reload}>Refresh</button><button className="btn sm primary" onClick={() => void validate()} disabled={busy}>{busy ? 'Testing...' : 'Live test per role'}</button></div></div>
        <table className="tbl mt"><thead><tr><th>Provider</th><th>Configured</th><th>Reachable</th><th>Models</th><th /></tr></thead><tbody>{Object.entries(data.providers).map(([n, p]) => <tr key={n}><td><strong>{n}</strong></td><td>{p.configured ? <Badge tone="ok">yes</Badge> : <Badge>no</Badge>}</td><td>{p.configured ? <Badge tone={p.reachable ? 'ok' : 'bad'}>{p.reachable ? 'yes' : 'no'}</Badge> : '-'}</td><td>{p.model_count}</td><td>{p.circuit_open && <Badge tone="warn">circuit open</Badge>}</td></tr>)}</tbody></table>
        <p className="tiny muted mt-s">API keys are never displayed: only whether a provider is configured.</p>
      </div>
      <div className="card"><h3>Model routing (fallback order)</h3>
        <table className="tbl"><tbody>{Object.entries(data.roles).map(([r, c]) => <tr key={r}><td style={{ width: 110, textTransform: 'capitalize' }}><strong>{r}</strong></td><td>{c.length ? c.map((x, i) => <span key={i} className="badge" style={{ marginInlineEnd: 4 }}>{i + 1}. {x.provider}/{x.model}</span>) : <span className="muted">none</span>}{check?.[r] && <div className="small mt-s">{check[r].ok ? <Badge tone="ok">{check[r].provider}/{check[r].model} {check[r].latency_ms} ms</Badge> : <Badge tone="bad">{check[r].error}</Badge>}</div>}</td></tr>)}</tbody></table>
        <p className="small muted mt-s">Embeddings: {JSON.stringify(data.embedding)}</p>
        {data.embedding.multilingual === false && <Alert tone="warn">The active embedding model is not multilingual, so cross-language retrieval (Arabic / German / Russian questions against sources in other languages) relies on query translation only. Use a multilingual model such as bge-m3, Gemini or OpenAI embeddings.</Alert>}
      </div>
    </div>
  )
}

export default function Admin() {
  const t = useT()
  const [tab, setTab] = useState<Tab>('users')
  return (
    <>
      <PageHeader title={t('admin.title')} />
      <Tabs tabs={[{ id: 'users', label: t('admin.users') }, { id: 'content', label: t('admin.content') }, { id: 'curriculum', label: t('admin.curriculum') }, { id: 'osce', label: t('admin.osce') }, { id: 'knowledge', label: t('admin.knowledge') }, { id: 'billing', label: t('admin.subs') }, { id: 'analytics', label: t('admin.analytics') }, { id: 'audit', label: t('admin.audit') }, { id: 'ai', label: t('admin.ai') }]} value={tab} onChange={setTab} />
      {tab === 'users' && <Users />}{tab === 'content' && <Content />}{tab === 'curriculum' && <CurriculumTab />}{tab === 'osce' && <OsceTab />}{tab === 'knowledge' && <Knowledge />}{tab === 'billing' && <BillingTab />}{tab === 'analytics' && <AnalyticsTab />}{tab === 'audit' && <AuditTab />}{tab === 'ai' && <AiTab />}
    </>
  )
}
