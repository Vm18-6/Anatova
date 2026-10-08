import { useState, type FormEvent } from 'react'
import { api, errorMessage } from '../api/client'
import { Alert, Badge, Empty, Loading, PageHeader, Tabs, useAsync } from '../components/ui'
import type { Key } from '../i18n/dictionary'
import { useFmtDate, useT } from '../state/app'

type Kind = 'complaint' | 'bug' | 'suggestion' | 'praise' | 'other'
type Status = 'new' | 'in_progress' | 'fixed' | 'declined'
interface Mine { id: string; kind: Kind; message: string; page: string; status: Status; admin_reply: string; created_at: string; replied_at: string | null }
interface Road { id: string; title: string; description: string; status: 'planned' | 'in_progress' | 'done'; kind: 'improvement' | 'fix' | 'feature'; done_at: string | null }

const KINDS: Kind[] = ['suggestion', 'complaint', 'bug', 'praise', 'other']
const MAX = 2000
const statusTone = (s: Status) => (s === 'fixed' ? 'ok' : s === 'declined' ? 'bad' : s === 'in_progress' ? 'warn' : 'blue') as 'ok' | 'bad' | 'warn' | 'blue'

/** The screen the learner was on before opening this page (kept by the layout), so a bug report says where it happened. */
export const LAST_PAGE_KEY = 'anatova-last-page'
const lastPage = () => { try { return sessionStorage.getItem(LAST_PAGE_KEY) ?? '' } catch { return '' } }

function Send() {
  const t = useT()
  const fmt = useFmtDate()
  const [kind, setKind] = useState<Kind>('suggestion')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [sent, setSent] = useState(false)
  const { data, loading, reload } = useAsync(() => api.get<{ items: Mine[] }>('/feedback/mine'), [])
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(''); setSent(false)
    try { await api.post('/feedback', { kind, message: message.trim(), page: lastPage() }); setMessage(''); setSent(true); reload() } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ maxWidth: 760 }}>
      <form className="card col" onSubmit={(e) => void submit(e)}>
        {sent && <Alert tone="ok">{t('fb.sent')}</Alert>}
        {err && <Alert tone="error">{err}</Alert>}
        <label className="field">{t('fb.kind')}
          <select className="input" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>{KINDS.map((k) => <option key={k} value={k}>{t(`fb.kind.${k}` as Key)}</option>)}</select>
        </label>
        <label className="field">{t('fb.message')}
          <textarea className="input" dir="auto" rows={5} maxLength={MAX} value={message} placeholder={t('fb.placeholder')} onChange={(e) => setMessage(e.target.value)} required minLength={5} />
          <span className="hint">{message.length} / {MAX}</span>
        </label>
        <p className="tiny muted" style={{ margin: 0 }}>{t('fb.privacy')}</p>
        <div><button className="btn primary" disabled={busy || message.trim().length < 5}>{t('fb.send')}</button></div>
      </form>
      <h3 style={{ marginBottom: 0 }}>{t('fb.mine')}</h3>
      {loading ? <Loading /> : !data?.items.length ? <Empty /> : data.items.map((m) => (
        <article key={m.id} className="card col" style={{ gap: '.4rem' }}>
          <div className="row between"><div className="row"><Badge>{t(`fb.kind.${m.kind}` as Key)}</Badge><Badge tone={statusTone(m.status)}>{t(`fb.status.${m.status}` as Key)}</Badge></div><span className="tiny muted">{fmt(m.created_at)}</span></div>
          <p style={{ margin: 0, whiteSpace: 'pre-wrap' }} dir="auto">{m.message}</p>
          {m.admin_reply && <Alert tone="ok"><strong>{t('fb.reply')}</strong> <span dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{m.admin_reply}</span></Alert>}
        </article>
      ))}
    </div>
  )
}

function Roadmap() {
  const t = useT()
  const fmt = useFmtDate()
  const { data, loading, error } = useAsync(() => api.get<{ items: Road[] }>('/roadmap'), [])
  if (loading) return <Loading />
  if (error) return <Alert tone="error">{error}</Alert>
  const groups: { status: Road['status']; label: Key }[] = [{ status: 'in_progress', label: 'fb.rm.in_progress' }, { status: 'planned', label: 'fb.rm.planned' }, { status: 'done', label: 'fb.rm.done' }]
  return (
    <div className="col" style={{ maxWidth: 760 }}>
      {groups.map((g) => {
        const items = (data?.items ?? []).filter((i) => i.status === g.status)
        if (!items.length) return null
        return (
          <section key={g.status} className="col" aria-labelledby={`rm-${g.status}`}>
            <h3 id={`rm-${g.status}`} style={{ marginBottom: 0 }}>{t(g.label)}</h3>
            {items.map((i) => (
              <article key={i.id} className="card col" style={{ gap: '.3rem' }}>
                <div className="row"><Badge tone={g.status === 'done' ? 'ok' : g.status === 'in_progress' ? 'warn' : 'blue'}>{t(`fb.rm.kind.${i.kind}` as Key)}</Badge>{i.done_at && g.status === 'done' && <span className="tiny muted">{t('fb.rm.doneOn', { date: fmt(i.done_at) })}</span>}</div>
                <strong>{i.title}</strong>
                {i.description && <p className="muted small" style={{ margin: 0 }}>{i.description}</p>}
              </article>
            ))}
          </section>
        )
      })}
      {!data?.items.length && <Empty />}
    </div>
  )
}

export default function Feedback() {
  const t = useT()
  const [tab, setTab] = useState<'send' | 'roadmap'>('send')
  return (
    <>
      <PageHeader title={t('fb.title')} sub={t('fb.sub')} />
      <Tabs<'send' | 'roadmap'> value={tab} onChange={setTab} tabs={[{ id: 'send', label: t('fb.tabSend') }, { id: 'roadmap', label: t('fb.tabRoadmap') }]} />
      <div className="mt">{tab === 'send' ? <Send /> : <Roadmap />}</div>
    </>
  )
}
