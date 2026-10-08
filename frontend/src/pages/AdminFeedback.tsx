import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import { Badge, Empty, Loading, Tabs, useAsync, useToast } from '../components/ui'
import { ta } from '../i18n/adminTexts'

// ---------------------------------------------------------------- learner messages
interface Msg { id: string; email: string; kind: string; message: string; page: string; status: string; admin_reply: string; created_at: string; replied_at: string | null }
const STATUSES = ['new', 'in_progress', 'fixed', 'declined'] as const
const tone = (s: string) => (s === 'fixed' ? 'ok' : s === 'declined' ? 'bad' : s === 'in_progress' ? 'warn' : 'blue') as 'ok' | 'bad' | 'warn' | 'blue'

function MessageCard({ m, onChange }: { m: Msg; onChange: () => void }) {
  const toast = useToast()
  const [reply, setReply] = useState(m.admin_reply)
  const [status, setStatus] = useState(m.status)
  const [busy, setBusy] = useState(false)
  const dirty = reply !== m.admin_reply || status !== m.status
  const save = async () => {
    setBusy(true)
    try { await api.patch(`/admin/feedback/${m.id}`, { status, admin_reply: reply }); toast(ta('Saved')); onChange() } catch (e) { toast(errorMessage(e)) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!confirm(ta('Delete this message?'))) return
    try { await api.del(`/admin/feedback/${m.id}`); onChange() } catch (e) { toast(errorMessage(e)) }
  }
  return (
    <article className="card col" style={{ gap: '.5rem' }}>
      <div className="row between"><div className="row"><Badge>{ta(m.kind)}</Badge><Badge tone={tone(m.status)}>{ta(m.status)}</Badge><span className="small" dir="ltr">{m.email}</span></div><span className="tiny muted">{new Date(m.created_at).toLocaleString()}</span></div>
      <p style={{ margin: 0, whiteSpace: 'pre-wrap' }} dir="auto">{m.message}</p>
      {m.page && <p className="tiny muted" style={{ margin: 0 }} dir="ltr">{ta('Page')}: {m.page}</p>}
      <label className="field">{ta('Reply to the learner (they see it on their Feedback page)')}<textarea className="input" dir="auto" rows={2} maxLength={2000} value={reply} onChange={(e) => setReply(e.target.value)} /></label>
      <div className="row">
        <select className="input" style={{ minHeight: 32, paddingBlock: 2, minWidth: 150 }} value={status} aria-label={ta('Status')} onChange={(e) => setStatus(e.target.value)}>{STATUSES.map((s) => <option key={s} value={s}>{ta(s)}</option>)}</select>
        <button className="btn sm primary" disabled={!dirty || busy} onClick={() => void save()}>{ta('Save')}</button>
        <button className="btn sm danger" onClick={() => void remove()}>{ta('Delete')}</button>
      </div>
    </article>
  )
}

function Messages() {
  const [status, setStatus] = useState('')
  const { data, loading, reload } = useAsync(() => api.get<{ items: Msg[]; total: number; counts: Record<string, number> }>('/admin/feedback', { status, limit: 100 }), [status])
  return (
    <>
      <div className="row mb">
        <select className="input" style={{ maxWidth: 220 }} value={status} aria-label={ta('Status')} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{ta('all')}</option>{STATUSES.map((s) => <option key={s} value={s}>{ta(s)} ({data?.counts[s] ?? 0})</option>)}
        </select>
      </div>
      {loading && !data ? <Loading /> : !data?.items.length ? <Empty /> : <div className="col">{data.items.map((m) => <MessageCard key={m.id + m.status + m.admin_reply} m={m} onChange={reload} />)}</div>}
    </>
  )
}

// ---------------------------------------------------------------- roadmap
interface Item { id: string; title: string; description: string; status: string; kind: string; done_at: string | null }
const RSTATUS = ['planned', 'in_progress', 'done'] as const
const RKIND = ['improvement', 'fix', 'feature'] as const

function ItemRow({ item, onChange }: { item: Item; onChange: () => void }) {
  const toast = useToast()
  const [f, setF] = useState({ title: item.title, description: item.description, status: item.status, kind: item.kind })
  const dirty = JSON.stringify(f) !== JSON.stringify({ title: item.title, description: item.description, status: item.status, kind: item.kind })
  const save = async () => { try { await api.patch(`/admin/roadmap/${item.id}`, f); toast(ta('Saved')); onChange() } catch (e) { toast(errorMessage(e)) } }
  const remove = async () => { if (!confirm(ta('Delete this item?'))) return; try { await api.del(`/admin/roadmap/${item.id}`); onChange() } catch (e) { toast(errorMessage(e)) } }
  return (
    <article className="card col" style={{ gap: '.4rem' }}>
      <input className="input" value={f.title} maxLength={200} aria-label={ta('Title')} onChange={(e) => setF({ ...f, title: e.target.value })} />
      <textarea className="input" rows={2} value={f.description} maxLength={1000} aria-label={ta('Description')} onChange={(e) => setF({ ...f, description: e.target.value })} />
      <div className="row">
        <select className="input" style={{ minHeight: 32, paddingBlock: 2, minWidth: 140 }} value={f.status} aria-label={ta('Status')} onChange={(e) => setF({ ...f, status: e.target.value })}>{RSTATUS.map((s) => <option key={s} value={s}>{ta(s)}</option>)}</select>
        <select className="input" style={{ minHeight: 32, paddingBlock: 2, minWidth: 140 }} value={f.kind} aria-label={ta('Type')} onChange={(e) => setF({ ...f, kind: e.target.value })}>{RKIND.map((s) => <option key={s} value={s}>{ta(s)}</option>)}</select>
        <button className="btn sm primary" disabled={!dirty || f.title.trim().length < 3} onClick={() => void save()}>{ta('Save')}</button>
        <button className="btn sm danger" onClick={() => void remove()}>{ta('Delete')}</button>
      </div>
    </article>
  )
}

function Roadmap() {
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => api.get<{ items: Item[] }>('/admin/roadmap'), [])
  const [f, setF] = useState({ title: '', description: '', status: 'planned', kind: 'improvement' })
  const add = async () => {
    try { await api.post('/admin/roadmap', f); setF({ title: '', description: '', status: 'planned', kind: 'improvement' }); toast(ta('Saved')); reload() } catch (e) { toast(errorMessage(e)) }
  }
  return (
    <div className="col">
      <article className="card col" style={{ gap: '.4rem' }}>
        <strong>{ta('Add an item')}</strong>
        <input className="input" value={f.title} maxLength={200} placeholder={ta('Title')} aria-label={ta('Title')} onChange={(e) => setF({ ...f, title: e.target.value })} />
        <textarea className="input" rows={2} value={f.description} maxLength={1000} placeholder={ta('Description')} aria-label={ta('Description')} onChange={(e) => setF({ ...f, description: e.target.value })} />
        <div className="row">
          <select className="input" style={{ minHeight: 32, paddingBlock: 2, minWidth: 140 }} value={f.status} aria-label={ta('Status')} onChange={(e) => setF({ ...f, status: e.target.value })}>{RSTATUS.map((s) => <option key={s} value={s}>{ta(s)}</option>)}</select>
          <select className="input" style={{ minHeight: 32, paddingBlock: 2, minWidth: 140 }} value={f.kind} aria-label={ta('Type')} onChange={(e) => setF({ ...f, kind: e.target.value })}>{RKIND.map((s) => <option key={s} value={s}>{ta(s)}</option>)}</select>
          <button className="btn sm primary" disabled={f.title.trim().length < 3} onClick={() => void add()}>{ta('Add')}</button>
        </div>
      </article>
      {loading && !data ? <Loading /> : !data?.items.length ? <Empty /> : data.items.map((i) => <ItemRow key={i.id + i.status} item={i} onChange={reload} />)}
    </div>
  )
}

export function FeedbackTab() {
  const [tab, setTab] = useState<'messages' | 'roadmap'>('messages')
  return (
    <>
      <p className="muted small mb">{ta('Complaints and suggestions from learners, and the roadmap every learner can read (what is done, being worked on and planned).')}</p>
      <Tabs<'messages' | 'roadmap'> value={tab} onChange={setTab} tabs={[{ id: 'messages', label: ta('Messages') }, { id: 'roadmap', label: ta('Roadmap') }]} />
      <div className="mt">{tab === 'messages' ? <Messages /> : <Roadmap />}</div>
    </>
  )
}
