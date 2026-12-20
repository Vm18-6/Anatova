import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { Question } from '../api/types'
import { QuestionCard, type Feedback } from '../components/Question'
import { Alert, Badge, Bar, ContentNote, Icon, Loading, PageHeader, pct } from '../components/ui'
import type { Key } from '../i18n/dictionary'
import { useT } from '../state/app'

interface Live { id: string; mode: string; time_limit_s: number | null; remaining_s: number | null; answered: string[]; questions: Question[] }
interface ResultItem extends Question { correct_key: string; explanation: string; selected_key: string | null; is_correct: boolean; answered: boolean }
interface Results { id: string; mode: string; score: number; correct: number; total: number; answered: number; items: ResultItem[] }
type Loaded = ({ finished: false } & Live) | ({ finished: true } & Results)

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

export default function McqSession() {
  const t = useT()
  const { id } = useParams()
  const [data, setData] = useState<Loaded | null>(null)
  const [err, setErr] = useState('')
  const [cur, setCur] = useState(0)
  const [picked, setPicked] = useState<Record<string, string>>({})
  const [feedback, setFeedback] = useState<Record<string, Feedback>>({})
  const [done, setDone] = useState<Set<string>>(new Set())
  const [left, setLeft] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const shownAt = useRef(Date.now())

  useEffect(() => {
    void api.get<Live & Partial<Results> & { finished_at?: string | null }>(`/practice/sessions/${id}`).then((d) => {
      if (d.finished_at && d.items) { setData({ ...(d as unknown as Results), finished: true }); return }
      const live = d as Live
      setData({ ...live, finished: false }); setDone(new Set(live.answered)); setLeft(live.remaining_s)
      const firstOpen = live.questions.findIndex((q) => !live.answered.includes(q.id)); setCur(Math.max(0, firstOpen))
    }).catch((e) => setErr(errorMessage(e)))
  }, [id])

  useEffect(() => { shownAt.current = Date.now() }, [cur])

  const finish = useCallback(async () => {
    setBusy(true)
    try { const r = await api.post<Results>(`/practice/sessions/${id}/finish`); setData({ ...r, finished: true }) } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }, [id])

  useEffect(() => {
    if (left === null || !data || data.finished) return
    if (left <= 0) { void finish(); return }
    const h = setTimeout(() => setLeft((x) => (x === null ? x : x - 1)), 1000)
    return () => clearTimeout(h)
  }, [left, data, finish])

  if (err && !data) return <Alert tone="error">{err}</Alert>
  if (!data) return <Loading />

  if (data.finished) {
    return (
      <>
        <PageHeader title={t('mcq.results')} actions={<Link className="btn" to="/mcq">{t('common.back')}</Link>} />
        <div className="grid g3 mb">
          <div className="card stat"><span className="v">{pct(data.score)}</span><span className="l">{t('common.score')}</span></div>
          <div className="card stat"><span className="v">{data.correct}/{data.total}</span><span className="l">{t('mcq.correct')}</span></div>
          <div className="card stat"><span className="v">{data.answered}</span><span className="l">{t('mcq.answered')}</span></div>
        </div>
        <div className="col">
          {data.items.map((q, i) => (
            <div key={q.id}>
              <div className="row mb"><Badge tone={!q.answered ? '' : q.is_correct ? 'ok' : 'bad'}>{i + 1}. {q.is_correct ? t('mcq.correct') : q.answered ? t('mcq.incorrect') : t('mcq.skipped')}</Badge></div>
              <QuestionCard q={q} selected={q.selected_key} onSelect={() => undefined} feedback={{ correct: q.is_correct, skipped: !q.answered, correct_key: q.correct_key, explanation: q.explanation, references: q.references }} />
            </div>
          ))}
        </div>
      </>
    )
  }

  const q = data.questions[cur]
  const timed = data.mode === 'exam' || data.mode === 'timed'
  const isDone = done.has(q.id)
  const confirm = async () => {
    const key = picked[q.id]
    if (!key) return
    setBusy(true); setErr('')
    try {
      const r = await api.post<{ correct?: boolean; correct_key?: string; explanation?: string; references?: Question['references'] }>(`/questions/${q.id}/answer`, { selected_key: key, time_ms: Date.now() - shownAt.current, session_id: data.id })
      setDone((s) => new Set(s).add(q.id))
      if (!timed && r.correct_key) setFeedback((f) => ({ ...f, [q.id]: { correct: !!r.correct, correct_key: r.correct_key!, explanation: r.explanation ?? '', references: r.references } }))
      else if (cur < data.questions.length - 1) setCur(cur + 1)
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const last = cur === data.questions.length - 1
  const answeredCount = done.size

  return (
    <>
      <PageHeader title={`${t('mcq.title')} - ${(['practice', 'exam', 'timed', 'review', 'adaptive'].includes(data.mode) ? t(`mcq.${data.mode}` as Key) : data.mode)}`} actions={<>
        {left !== null && <Badge tone={left < 60 ? 'bad' : 'brand'}><Icon name="clock" size={13} /> {t('mcq.timeLeft')}: {fmt(Math.max(0, left))}</Badge>}
        <button className="btn" onClick={() => { if (!timed || confirmFinish(t('mcq.finishExam'))) void finish() }} disabled={busy}>{timed ? t('mcq.finishExam') : t('common.finish')}</button>
      </>} />
      <Bar value={answeredCount / data.questions.length} />
      <div className="grid mt" style={{ gridTemplateColumns: 'minmax(0,1fr) 200px', alignItems: 'start' }}>
        <div className="col">
          {err && <Alert tone="error">{err}</Alert>}
          <QuestionCard q={q} index={cur} total={data.questions.length} selected={picked[q.id] ?? null} onSelect={(k) => setPicked((p) => ({ ...p, [q.id]: k }))} feedback={feedback[q.id]} locked={isDone} />
          {isDone && !feedback[q.id] && <Alert tone="ok">{t('mcq.answered')}</Alert>}
          <div className="row between">
            <button className="btn" disabled={cur === 0} onClick={() => setCur(cur - 1)}>{t('common.back')}</button>
            {!isDone ? <button className="btn primary" disabled={!picked[q.id] || busy} onClick={() => void confirm()}>{t('mcq.confirm')}</button>
              : last ? <button className="btn primary" onClick={() => void finish()} disabled={busy}>{t('common.finish')}</button>
                : <button className="btn primary" onClick={() => setCur(cur + 1)}>{t('common.next')}</button>}
          </div>
        </div>
        <ContentNote />
        <div className="card tight"><div className="navgrid">{data.questions.map((x, i) => <button key={x.id} className={`${done.has(x.id) ? 'done' : ''} ${i === cur ? 'cur' : ''}`} onClick={() => setCur(i)} aria-label={t('mcq.questionN', { n: i + 1 })}>{i + 1}</button>)}</div></div>
      </div>
    </>
  )
}

const confirmFinish = (label: string) => window.confirm(`${label}?`)
