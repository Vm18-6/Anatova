import { studyLanguage } from '../i18n/active'
import { useState } from 'react'
import type { Key } from '../i18n/dictionary'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { Question, Subject } from '../api/types'
import { Alert, Badge, Empty, Loading, PageHeader, Tabs, pct, useAsync, useToast } from '../components/ui'
import { useAuth, useFmtDate, useT, useTr, useUi } from '../state/app'

interface SessionRow { id: string; mode: string; total: number; score: number | null; started_at: string; finished_at: string | null }
interface Generated { created: (Question & { validation?: { llm_checked?: boolean; warnings?: string[] } })[]; rejected: { reason?: string; stem?: string }[]; error?: string | null }
const MODES = ['practice', 'adaptive', 'review'] as const

export default function Mcq() {
  const t = useT()
  const nav = useNavigate()
  const toast = useToast()
  const { lang } = useUi()
  const tr = useTr()
  const fmt = useFmtDate()
  const modeName = (m: string) => (['practice', 'exam', 'timed', 'review', 'adaptive'].includes(m) ? t(`mcq.${m}` as Key) : m)
  const { has } = useAuth()
  const [params] = useSearchParams()
  const [tab, setTab] = useState<'practice' | 'generate'>('practice')
  const [mode, setMode] = useState<(typeof MODES)[number]>('practice')
  const [subject, setSubject] = useState(params.get('subject') ?? '')
  const [topic, setTopic] = useState(params.get('topic') ?? '')
  const [count, setCount] = useState(10)
  const [difficulty, setDifficulty] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const subjects = useAsync(() => api.get<{ items: Subject[] }>('/subjects', { lang }), [lang])
  const sessions = useAsync(() => api.get<{ items: SessionRow[] }>('/practice/sessions', { limit: 8 }), [])
  const topics = subjects.data?.items.find((s) => s.id === subject)?.topics ?? []
  const modeLocked = (m: string) => m !== 'practice' && !has('mcq')

  const start = async () => {
    setBusy(true); setErr('')
    try {
      const s = await api.post<{ id: string }>('/practice/sessions', { mode, subject_id: subject || undefined, topic_id: topic || undefined, count, preferred_language: studyLanguage(lang), difficulty: difficulty ? Number(difficulty) : undefined })
      nav(`/mcq/session/${s.id}`)
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }

  const [gTopic, setGTopic] = useState('')
  const [gCount, setGCount] = useState(3)
  const [gDiff, setGDiff] = useState(3)
  const [gen, setGen] = useState<Generated | null>(null)
  const noneWhy = (g: Generated) => {  // why nothing was kept: the model's error, or what the checks dropped
    if (g.error) return g.error
    const why = [...new Set(g.rejected.map((x) => (x.reason === 'off_topic' ? t('mcq.why.offTopic') : x.reason === 'malformed' ? t('mcq.why.malformed') : (x.reason ?? ''))).filter(Boolean))].slice(0, 3)
    return `${t('mcq.none')}${why.length ? ` ${why.join('; ')}` : ''}`
  }
  const generate = async () => {
    setBusy(true); setErr(''); setGen(null)
    try {
      const r = await api.post<Generated>('/mcq/generate', { topic: gTopic, subject_id: subject || undefined, topic_id: topic || undefined, count: gCount, difficulty: gDiff, language: studyLanguage(lang) })
      setGen(r)
      if (r.error) toast(r.error)
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }

  return (
    <>
      <PageHeader title={t('mcq.title')} actions={has('exams') && <Link className="btn" to="/exams">{t('nav.exams')}</Link>} />
      <Tabs tabs={[{ id: 'practice', label: t('mcq.startSession') }, ...(has('mcq_generate') ? [{ id: 'generate' as const, label: t('mcq.generate') }] : [])]} value={tab} onChange={setTab} />
      {err && <Alert tone="error">{err}</Alert>}
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <div className="card col">
          <label className="field">{t('mcq.subject')}
            <select className="input" value={subject} onChange={(e) => { setSubject(e.target.value); setTopic('') }}>
              <option value="">{t('common.all')}</option>{subjects.data?.items.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <label className="field">{t('mcq.topic')}
            <select className="input" value={topic} onChange={(e) => setTopic(e.target.value)} disabled={!subject}>
              <option value="">{t('common.all')}</option>{topics.map((x) => <option key={x.id} value={x.id}>{lang === 'ru' && x.name_ru ? x.name_ru : tr(x.name)}</option>)}
            </select>
          </label>
          {tab === 'practice' ? (
            <>
              <div className="field"><span style={{ fontWeight: 600, fontSize: '.9rem' }}>{t('mcq.mode')}</span>
                <div className="row">{MODES.map((m) => <button key={m} type="button" className={`btn sm ${mode === m ? 'primary' : ''}`} onClick={() => setMode(m)} disabled={modeLocked(m)} title={modeLocked(m) ? t('common.locked', { plan: 'PREMIUM' }) : ''}>{t(`mcq.${m === 'review' ? 'review' : m}` as 'mcq.practice')}</button>)}</div>
              </div>
              <div className="grid g2">
                <label className="field">{t('mcq.count')}<input className="input" type="number" min={1} max={100} value={count} onChange={(e) => setCount(Math.max(1, Math.min(100, Number(e.target.value) || 1)))} /></label>
                <label className="field">{t('common.difficulty')}<select className="input" value={difficulty} onChange={(e) => setDifficulty(e.target.value)} disabled={mode === 'adaptive'}><option value="">{t('common.all')}</option>{[1, 2, 3, 4, 5].map((d) => <option key={d}>{d}</option>)}</select></label>
              </div>
              <button className="btn primary" onClick={() => void start()} disabled={busy}>{t('mcq.startSession')}</button>
            </>
          ) : (
            <>
              <label className="field">{t('mcq.topicPrompt')}<input className="input" dir="auto" value={gTopic} onChange={(e) => setGTopic(e.target.value)} maxLength={300} /></label>
              <div className="grid g2">
                <label className="field">{t('mcq.count')}<input className="input" type="number" min={1} max={5} value={gCount} onChange={(e) => setGCount(Math.max(1, Math.min(5, Number(e.target.value) || 1)))} /></label>
                <label className="field">{t('common.difficulty')}<select className="input" value={gDiff} onChange={(e) => setGDiff(Number(e.target.value))}>{[1, 2, 3, 4, 5].map((d) => <option key={d}>{d}</option>)}</select></label>
              </div>
              <button className="btn primary" onClick={() => void generate()} disabled={busy || (gTopic.trim().length < 3 && !subject)}>{busy ? t('common.loading') : t('common.generate')}</button>
              <p className="tiny muted">{t('mcq.genNote')}</p>
            </>
          )}
        </div>
        <div className="col">
          {tab === 'generate' && gen && (
            <div className="card">
              <h3>{t('mcq.generated', { n: gen.created.length })} {gen.rejected.length > 0 && <Badge tone="warn">{t('mcq.rejected', { n: gen.rejected.length })}</Badge>}</h3>
              {gen.created.length === 0 ? <><Empty /><p className="small" dir="auto" data-testid="mcq-none-why">{noneWhy(gen)}</p></> : gen.created.map((q) => (
                <div key={q.id} className="source"><div dir="auto"><strong>{q.stem}</strong></div>
                  <ol type="A" className="small" style={{ margin: '.4rem 0' }}>{q.options.map((o) => <li key={o.key} dir="auto" style={{ fontWeight: o.key === q.correct_key ? 700 : 400 }}>{o.text}</li>)}</ol>
                  <div className="tiny muted" dir="auto">{q.explanation}</div>
                  <div className="meta mt-s"><Badge tone="ok">{t('mcq.status.validated')}</Badge></div>
                </div>))}
              {gen.created.length > 0 && <Link className="btn primary mt" to={`/mcq?${subject ? `subject=${subject}` : ''}`} onClick={() => setTab('practice')}>{t('mcq.practice')}</Link>}
            </div>
          )}
          <div className="card">
            <h3>{t('mcq.history')}</h3>
            {sessions.loading ? <Loading /> : !sessions.data?.items.length ? <p className="muted">{t('common.empty')}</p> : (
              <table className="tbl"><tbody>{sessions.data.items.map((s) => (
                <tr key={s.id}><td><Link to={`/mcq/session/${s.id}`}>{fmt(s.started_at)}</Link></td><td><Badge>{modeName(s.mode)}</Badge></td><td>{t('mcq.nQuestions', { n: s.total })}</td><td>{s.finished_at ? pct(s.score) : <Badge tone="warn">{t('cases.status.open')}</Badge>}</td></tr>
              ))}</tbody></table>
            )}
          </div>
        </div>
      </div>
    </>
  )
}
