import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { Dashboard as Dash } from '../api/types'
import { Alert, Badge, Bar, Empty, Loading, Modal, PageHeader, masteryTone, pct, useAsync, useToast } from '../components/ui'
import { useAuth, useT } from '../state/app'
import { MiniChart } from './Dashboard'

interface Rec { kind: string; priority: number; title: string; reason: string; topic_id?: string; subject_id?: string }
const RECO_LINK: Record<string, string> = { flashcards: '/flashcards', questions: '/mcq', study: '/tutor', mock: '/exams', study_plan: '/plan', cases: '/cases', osce: '/osce', minutes: '/plan', cards: '/flashcards' }
const GOAL_KINDS = ['questions', 'minutes', 'cards', 'cases', 'osce'] as const

export default function Progress() {
  const t = useT()
  const toast = useToast()
  const { has } = useAuth()
  const [days, setDays] = useState(30)
  const dash = useAsync(() => api.get<Dash>('/progress/dashboard', { days, tz: -new Date().getTimezoneOffset() }), [days])
  const recs = useAsync(() => (has('personalization') ? api.get<{ items: Rec[] }>('/progress/recommendations') : Promise.resolve({ items: [] as Rec[] })), [])
  const [goalOpen, setGoalOpen] = useState(false)
  const [kind, setKind] = useState<(typeof GOAL_KINDS)[number]>('questions')
  const [period, setPeriod] = useState<'daily' | 'weekly'>('daily')
  const [target, setTarget] = useState(20)

  if (dash.loading && !dash.data) return <Loading />
  if (dash.error || !dash.data) return <Alert tone="error">{dash.error}</Alert>
  const d = dash.data
  const addGoal = async () => { try { await api.post('/goals', { kind, period, target }); setGoalOpen(false); dash.reload() } catch (e) { toast(errorMessage(e)) } }
  const delGoal = async (id: string) => { await api.del(`/goals/${id}`); dash.reload() }

  return (
    <>
      <PageHeader title={t('progress.title')} actions={<select className="input" style={{ width: 'auto' }} value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="range">{[14, 30, 90, 180].map((x) => <option key={x} value={x}>{x} d</option>)}</select>} />
      <div className="grid g4 mb">
        <div className="card stat"><span className="v">{d.totals.questions}</span><span className="l">{t('dash.questions')} ({pct(d.totals.accuracy)})</span></div>
        <div className="card stat"><span className="v">{Math.round(d.totals.minutes / 6) / 10}h</span><span className="l">{t('dash.studytime')}</span></div>
        <div className="card stat"><span className="v">{d.totals.streak_days}</span><span className="l">{t('dash.streak')}</span></div>
        <div className="card stat"><span className="v">{d.totals.cards_due}</span><span className="l">{t('dash.cards')} / {d.totals.cards_total}</span></div>
        <div className="card stat"><span className="v">{d.totals.cases_completed}</span><span className="l">{t('progress.cases')} {d.totals.avg_case_score != null && `(${pct(d.totals.avg_case_score)})`}</span></div>
        <div className="card stat"><span className="v">{d.totals.osce_completed}</span><span className="l">{t('progress.osce')} {d.totals.avg_osce_score != null && `(${pct(d.totals.avg_osce_score)})`}</span></div>
      </div>
      <div className="card mb"><h3>{t('progress.timeline')}</h3><MiniChart data={d.timeline} /><div className="row tiny muted"><span><span className="badge" style={{ background: 'var(--brand)', width: 10, height: 10, padding: 0 }} /> answered</span><span><span className="badge" style={{ background: 'var(--ok)', width: 10, height: 10, padding: 0 }} /> correct</span></div></div>
      <div className="grid g2 mb" style={{ alignItems: 'start' }}>
        <div className="card"><h3>{t('progress.subjects')}</h3>
          {d.subjects.length === 0 ? <Empty /> : <div className="col" style={{ gap: '.7rem' }}>{d.subjects.map((s) => <div key={s.subject_id}><div className="row between small"><span dir="auto">{s.name}</span><span className="muted">{s.answered} Q - {pct(s.accuracy)}</span></div><Bar value={s.mastery} tone={masteryTone(s.mastery)} /></div>)}</div>}
        </div>
        <div className="card"><h3>{t('progress.weak')}</h3>
          {d.weak_topics.length === 0 ? <p className="muted">{t('common.empty')}</p> : <table className="tbl"><tbody>{d.weak_topics.map((w) => <tr key={w.topic_id}><td dir="auto"><Link to={`/mcq?topic=${w.topic_id}`}>{w.name}</Link></td><td>{w.answered} Q</td><td><Badge tone="bad">{pct(w.accuracy)}</Badge></td></tr>)}</tbody></table>}
        </div>
      </div>
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <div className="card"><div className="row between"><h3 style={{ margin: 0 }}>{t('progress.goals')}</h3><button className="btn sm" onClick={() => setGoalOpen(true)}>{t('progress.addGoal')}</button></div>
          {d.goals.length === 0 ? <p className="muted mt-s">{t('common.empty')}</p> : <div className="col mt" style={{ gap: '.7rem' }}>{d.goals.map((g) => <div key={g.id}><div className="row between small"><span>{g.kind} / {g.period}</span><span>{g.current}/{g.target} {g.achieved && <Badge tone="ok">done</Badge>} <button className="btn sm ghost" onClick={() => void delGoal(g.id)} aria-label={t('common.delete')}>x</button></span></div><Bar value={Math.min(1, g.current / g.target)} tone={g.achieved ? '' : 'warn'} /></div>)}</div>}
        </div>
        <div className="card"><h3>{t('progress.recs')}</h3>
          {!recs.data?.items.length ? <p className="muted">{t('common.empty')}</p> : <div className="col" style={{ gap: '.6rem' }}>{recs.data.items.map((r, i) => <Link key={i} to={RECO_LINK[r.kind] ?? '/tutor'} className="source" style={{ color: 'inherit' }}><strong dir="auto">{r.title}</strong><div className="tiny muted" dir="auto">{r.reason}</div></Link>)}</div>}
        </div>
      </div>
      {goalOpen && (
        <Modal title={t('progress.addGoal')} onClose={() => setGoalOpen(false)}>
          <div className="col">
            <label className="field">Type<select className="input" value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>{GOAL_KINDS.map((k) => <option key={k}>{k}</option>)}</select></label>
            <label className="field">Period<select className="input" value={period} onChange={(e) => setPeriod(e.target.value as typeof period)}><option value="daily">daily</option><option value="weekly">weekly</option></select></label>
            <label className="field">{t('progress.goals')}<input className="input" type="number" min={1} value={target} onChange={(e) => setTarget(Math.max(1, Number(e.target.value) || 1))} /></label>
            <div className="row end"><button className="btn" onClick={() => setGoalOpen(false)}>{t('common.cancel')}</button><button className="btn primary" onClick={() => void addGoal()}>{t('common.save')}</button></div>
          </div>
        </Modal>)}
    </>
  )
}
