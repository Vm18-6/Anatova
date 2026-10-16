import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { Alert, Badge, Bar, Empty, Loading, PageHeader, pct, useAsync } from '../components/ui'
import { useFmtDate, useT, useTr } from '../state/app'
import { useToast } from '../components/ui'
import { ReportQuestion } from '../components/ReportQuestion'

interface Item { id: string; stem: string; options: { key: string; text: string }[]; correct_key: string; explanation: string; my_key: string; wrong_count: number; attempts: number; last_wrong_at: string; subject_id: string | null; topic_id: string | null }
interface Weak { subject_id: string | null; topic_id: string | null; subject: string; topic: string; open: number; attempts: number; accuracy: number }
interface Data { summary: { open: number; mastered: number; answered: number }; weak_topics: Weak[]; items: Item[] }

export default function Notebook() {
  const t = useT()
  const tr = useTr()
  const fmt = useFmtDate()
  const nav = useNavigate()
  const toast = useToast()
  const { data, loading, error } = useAsync(() => api.get<Data>('/notebook'), [])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [openId, setOpenId] = useState<string | null>(null)
  const [printing, setPrinting] = useState(false)

  const cards = async () => {
    setBusy(true); setErr('')
    try { const r = await api.post<{ created: number; already_had: number }>('/notebook/cards', {}); toast(t('notebook.cardsDone', { n: r.created, m: r.already_had })) } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const download = async (format: 'anki' | 'csv') => {
    setErr('')
    try {
      const f = await api.get<{ filename: string; mime: string; content: string; count: number }>('/notebook/export', { format })
      const url = URL.createObjectURL(new Blob([f.content], { type: f.mime }))
      const a = document.createElement('a'); a.href = url; a.download = f.filename; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url)
      toast(t('notebook.exported', { n: f.count }))
    } catch (e) { setErr(errorMessage(e)) }
  }
  const printAll = () => { setPrinting(true); setTimeout(() => { window.print(); setPrinting(false) }, 150) }
  const drill = async (filters: { subject_id?: string | null; topic_id?: string | null } = {}) => {
    setBusy(true); setErr('')
    try {
      const s = await api.post<{ id: string }>('/notebook/practice', { count: 10, subject_id: filters.subject_id || undefined, topic_id: filters.topic_id || undefined })
      nav(`/mcq/session/${s.id}`)
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  if (loading) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>
  const s = data.summary
  return (
    <>
      <PageHeader title={t('nav.notebook')} sub={t('notebook.sub')} actions={s.open > 0 && <><button className="btn" onClick={() => void download('anki')}>{t('notebook.anki')}</button><button className="btn" onClick={() => void download('csv')}>CSV</button><button className="btn" onClick={printAll}>{t('notebook.print')}</button><button className="btn" disabled={busy} onClick={() => void cards()}>{t('notebook.cards')}</button><button className="btn primary" disabled={busy} onClick={() => void drill()}>{t('notebook.drill')}</button></>} />
      {err && <Alert tone="error">{err}</Alert>}
      <div className="grid g3 mb">
        <div className="card stat"><span className="v">{s.open}</span><span className="l">{t('notebook.open')}</span></div>
        <div className="card stat"><span className="v">{s.mastered}</span><span className="l">{t('notebook.mastered')}</span></div>
        <div className="card stat"><span className="v">{s.answered}</span><span className="l">{t('notebook.answered')}</span></div>
      </div>
      {s.open === 0 ? <Empty>{t('notebook.none')}</Empty> : (
        <>
          {data.weak_topics.length > 0 && (
            <div className="card mb"><h3>{t('notebook.weak')}</h3>
              <div className="col" style={{ gap: '.7rem' }}>{data.weak_topics.map((w) => (
                <div key={`${w.subject_id}-${w.topic_id}`}>
                  <div className="row between small"><span dir="auto"><strong>{tr(w.topic || w.subject)}</strong>{w.topic && w.subject ? <span className="muted"> - {tr(w.subject)}</span> : null}</span>
                    <span className="row"><Badge tone="bad">{t('notebook.openN', { n: w.open })}</Badge><Badge>{t('notebook.accuracy', { p: pct(w.accuracy) })}</Badge><button className="btn sm" disabled={busy} onClick={() => void drill({ subject_id: w.subject_id, topic_id: w.topic_id })}>{t('notebook.drillTopic')}</button></span></div>
                  <Bar value={w.accuracy} tone={w.accuracy < 0.45 ? 'bad' : 'warn'} />
                </div>
              ))}</div>
            </div>
          )}
          <div className="col">{data.items.map((q) => {
            const open = printing || openId === q.id
            return (
              <div className="card" key={q.id}>
                <button type="button" className="btn ghost" style={{ width: '100%', justifyContent: 'space-between', textAlign: 'start', whiteSpace: 'normal', height: 'auto' }} aria-expanded={open} onClick={() => setOpenId(open ? null : q.id)}>
                  <span dir="auto">{q.stem}</span><span className="tiny muted">{fmt(q.last_wrong_at)}</span>
                </button>
                <div className="row mt-s"><Badge tone="bad">{t('notebook.wrongTimes', { n: q.wrong_count, m: q.attempts })}</Badge></div>
                {open && (
                  <div className="mt">
                    <ol type="A" className="small" style={{ margin: '.2rem 0' }}>{q.options.map((o) => (
                      <li key={o.key} dir="auto" style={{ fontWeight: o.key === q.correct_key ? 700 : 400, color: o.key === q.correct_key ? 'var(--ok)' : o.key === q.my_key ? 'var(--bad)' : undefined }}>
                        {o.text}{o.key === q.correct_key ? ` (${t('notebook.correct')})` : o.key === q.my_key ? ` (${t('notebook.yours')})` : ''}
                      </li>
                    ))}</ol>
                    {q.explanation && <p className="small muted" dir="auto">{q.explanation}</p>}
                    <ReportQuestion id={q.id} />
                  </div>
                )}
              </div>
            )
          })}</div>
        </>
      )}
    </>
  )
}
