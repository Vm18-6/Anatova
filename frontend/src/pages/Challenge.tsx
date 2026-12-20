import { QuestionSources } from '../components/Question'
import type { CitationReference } from '../api/types'
import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import type { Question } from '../api/types'
import { Alert, Badge, Loading, PageHeader, useAsync } from '../components/ui'
import { useFmtDate, useT } from '../state/app'
import { shareLinks } from './Groups'
import { ReportQuestion } from '../components/ReportQuestion'

interface Current { week: string; closes_at: string; total: number; state: 'not_started' | 'in_progress' | 'done'; my: { correct: number; total: number; time_s: number } | null; rank: number | null; participants: number; nickname: string }
interface Board { week: string; top: { rank: number; nickname: string; correct: number; total: number; time_s: number; me: boolean }[]; me: { rank: number } | null }
interface ReviewRow { id: string; stem: string; options: { key: string; text: string }[]; your_key: string; correct_key: string; explanation: string; references?: CitationReference[]; correct: boolean }
interface Submitted { correct: number; total: number; time_s: number; rank: number; review: ReviewRow[] }

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

export default function Challenge() {
  const t = useT()
  const fmt = useFmtDate()
  const cur = useAsync(() => api.get<Current>('/challenge/current'), [])
  const board = useAsync(() => api.get<Board>('/challenge/leaderboard'), [])
  const [nick, setNick] = useState<string | null>(null)
  const [qs, setQs] = useState<Question[] | null>(null)
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [done, setDone] = useState<Submitted | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  const start = async () => {
    setBusy(true); setErr('')
    try { const r = await api.post<{ questions: Question[] }>('/challenge/start', { nickname: (nick ?? cur.data?.nickname ?? '') || undefined }); setQs(r.questions) } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const submit = async () => {
    setBusy(true); setErr('')
    try { setDone(await api.post<Submitted>('/challenge/submit', { answers })); setQs(null); cur.reload(); board.reload() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  if (cur.loading && !cur.data) return <Loading />
  const c = cur.data
  if (!c) return <Alert tone="error">{cur.error}</Alert>
  const b = board.data

  if (qs) {
    const n = Object.keys(answers).length
    return (
      <>
        <PageHeader title={t('challenge.title')} sub={c.week} />
        {err && <Alert tone="error">{err}</Alert>}
        <div className="col">{qs.map((q, i) => (
          <div className="card" key={q.id}>
            <p dir="auto" style={{ marginTop: 0 }}><strong>{i + 1}. {q.stem}</strong></p>
            <div className="col" style={{ gap: '.3rem' }}>{q.options.map((o) => (
              <label key={o.key} className="row small" style={{ alignItems: 'flex-start', gap: '.5rem' }} dir="auto">
                <input type="radio" name={`q-${q.id}`} checked={answers[q.id] === o.key} onChange={() => setAnswers((a) => ({ ...a, [q.id]: o.key }))} /> <span>{o.key}. {o.text}</span>
              </label>
            ))}</div>
          </div>
        ))}</div>
        <div className="row between mt"><span className="muted small">{t('challenge.answered', { a: n, b: qs.length })}</span><button className="btn primary" disabled={busy} onClick={() => void submit()}>{t('challenge.submit')}</button></div>
      </>
    )
  }

  return (
    <>
      <PageHeader title={t('challenge.title')} sub={t('challenge.sub')} />
      {err && <Alert tone="error">{err}</Alert>}
      <div className="card mb">
        <div className="row between"><Badge tone="brand">{c.week}</Badge><span className="small muted">{t('challenge.closes', { d: fmt(c.closes_at, { weekday: 'long', day: 'numeric', month: 'long' }) })} - {t('challenge.participants', { n: c.participants })}</span></div>
        {c.state === 'done' && c.my ? <p style={{ marginBottom: 0 }}><strong>{t('challenge.done', { c: c.my.correct, t: c.my.total, r: c.rank ?? '-' })}</strong> <span className="muted small">{mmss(c.my.time_s)}</span></p> : (
          <div className="col mt" style={{ gap: '.6rem' }}>
            {c.state === 'not_started' && (
              <label className="field">{t('challenge.nickname')}
                <input className="input" maxLength={24} value={nick ?? c.nickname} onChange={(e) => setNick(e.target.value)} />
                <span className="tiny muted">{t('challenge.nicknameHint')}</span>
              </label>
            )}
            <div><button className="btn primary" disabled={busy} onClick={() => void start()}>{c.state === 'in_progress' ? t('challenge.resume') : t('challenge.start')}</button></div>
          </div>
        )}
      </div>

      {done && (() => { const s = shareLinks(t('challenge.shareText', { c: done.correct, t: done.total }), `${window.location.origin}/challenge`); return <div className="row mb"><span className="small">{t('challenge.share')}:</span><a className="btn sm" href={s.whatsapp} target="_blank" rel="noopener noreferrer">WhatsApp</a><a className="btn sm" href={s.telegram} target="_blank" rel="noopener noreferrer">Telegram</a></div> })()}
      {done && (
        <div className="card mb"><h3>{t('challenge.review')}</h3>
          <div className="col" style={{ gap: '.9rem' }}>{done.review.map((r, i) => (
            <div key={r.id}>
              <p dir="auto" style={{ margin: 0 }}><Badge tone={r.correct ? 'ok' : 'bad'}>{r.correct ? '✓' : '✗'}</Badge> <strong>{i + 1}. {r.stem}</strong></p>
              <ol type="A" className="small" style={{ margin: '.3rem 0' }}>{r.options.map((o) => <li key={o.key} dir="auto" style={{ fontWeight: o.key === r.correct_key ? 700 : 400, color: o.key === r.correct_key ? 'var(--ok)' : o.key === r.your_key ? 'var(--bad)' : undefined }}>{o.text}</li>)}</ol>
              {r.explanation && <p className="small muted" dir="auto" style={{ margin: 0 }}>{r.explanation}</p>}
              <QuestionSources references={r.references} />
              <ReportQuestion id={r.id} />
            </div>
          ))}</div>
        </div>
      )}

      <div className="card"><h3>{t('challenge.board')}</h3>
        {!b || b.top.length === 0 ? <p className="muted">{t('challenge.empty')}</p> : (
          <div className="table-wrap"><table className="tbl">
            <thead><tr><th>{t('challenge.rank')}</th><th /><th>{t('challenge.score')}</th><th>{t('challenge.time')}</th></tr></thead>
            <tbody>{b.top.map((r) => <tr key={r.rank} style={r.me ? { background: 'var(--brand-soft)' } : undefined}><td>{r.rank}</td><td dir="auto">{r.nickname || t('challenge.anon')}</td><td>{r.correct}/{r.total}</td><td>{mmss(r.time_s)}</td></tr>)}</tbody>
          </table></div>
        )}
      </div>
    </>
  )
}
