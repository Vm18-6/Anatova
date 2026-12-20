import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import type { Question } from '../api/types'
import { Alert, Badge, Loading, PageHeader, useAsync } from '../components/ui'
import { QuestionSources } from '../components/Question'
import { ReportQuestion } from '../components/ReportQuestion'
import { TelegramCard } from '../components/TelegramCard'
import { useT } from '../state/app'

interface Today {
  day: string; question: Question; streak: number; best_streak: number; last7: boolean[]; total_days: number; answered: boolean
  result: { your_key: string; correct: boolean; correct_key: string; explanation: string; references?: Question['references'] } | null
}
interface Answered { correct: boolean; correct_key: string; explanation: string; references?: Question['references']; streak: number; best_streak: number }

export default function Daily() {
  const t = useT()
  const { data, loading, error, reload } = useAsync(() => api.get<Today>('/daily'), [])
  const [picked, setPicked] = useState('')
  const [res, setRes] = useState<Answered | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  if (loading && !data) return <Loading />
  if (!data) return <Alert tone="error">{error}</Alert>
  const q = data.question
  const done = res ?? (data.result ? { ...data.result, streak: data.streak, best_streak: data.best_streak } : null)
  const mine = res ? picked : data.result?.your_key
  const send = async () => {
    setBusy(true); setErr('')
    try { setRes(await api.post<Answered>('/daily/answer', { selected_key: picked })); reload() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <>
      <PageHeader title={t('daily.title')} sub={t('daily.sub')} />
      {err && <Alert tone="error">{err}</Alert>}
      <TelegramCard />
      <div className="grid g3 mb">
        <div className="card stat"><span className="v">{done ? done.streak : data.streak}</span><span className="l">{t('daily.streak')}</span></div>
        <div className="card stat"><span className="v">{done ? done.best_streak : data.best_streak}</span><span className="l">{t('daily.best')}</span></div>
        <div className="card stat"><div className="row" style={{ justifyContent: 'center', gap: '.3rem' }} aria-label={t('daily.last7')}>{data.last7.map((on, i) => <span key={i} className="badge" style={{ background: on ? 'var(--ok)' : 'var(--border)', width: 14, height: 14, padding: 0, borderRadius: 99 }} />)}</div><span className="l">{t('daily.last7')}</span></div>
      </div>
      <div className="card">
        <p dir="auto" style={{ marginTop: 0 }}><strong>{q.stem}</strong></p>
        <div className="col" style={{ gap: '.4rem' }}>{q.options.map((o) => {
          const right = done && o.key === done.correct_key
          const wrong = done && o.key === mine && !done.correct
          return (
            <label key={o.key} className="row small card tight" style={{ alignItems: 'flex-start', gap: '.5rem', borderColor: right ? 'var(--ok)' : wrong ? 'var(--bad)' : undefined }} dir="auto">
              <input type="radio" name="daily" disabled={!!done} checked={mine === o.key || picked === o.key} onChange={() => setPicked(o.key)} /> <span>{o.key}. {o.text}</span>
            </label>
          )
        })}</div>
        {!done && <div className="row end mt"><button className="btn primary" disabled={!picked || busy} onClick={() => void send()}>{t('daily.check')}</button></div>}
        {done && (
          <div className="mt" role="status">
            <Badge tone={done.correct ? 'ok' : 'bad'}>{done.correct ? t('daily.right') : t('daily.wrong')}</Badge>
            {done.explanation && <p className="small" dir="auto" style={{ marginBottom: 0 }}>{done.explanation}</p>}
            <QuestionSources references={done.references} />
            <p className="small muted">{t('daily.comeBack')}</p>
            <ReportQuestion id={q.id} />
          </div>
        )}
      </div>
    </>
  )
}
