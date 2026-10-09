import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, errorMessage } from '../api/client'
import type { Exam, Subject } from '../api/types'
import { Alert, Badge, Bar, Loading, PageHeader, useAsync, useToast } from '../components/ui'
import { useAuth, useFmtDate, useT, useTr, useUi } from '../state/app'

interface Task { id: string; day: string; kind: string; subject: string; title: string; minutes: number; target_count: number; done: boolean }
interface Plan { id: string; exam_name: string; exam_date: string; start_date: string; hours_per_weekday: number; hours_per_weekend_day: number; subjects: string[]; weak_areas: string[]; summary: Record<string, unknown> & { revision_starts?: string }; tasks: Task[]; progress: { done: number; total: number } }
const KIND_TONE: Record<string, '' | 'brand' | 'ok' | 'warn' | 'blue'> = { study: 'brand', revision: 'blue', practice: 'ok', mock: 'warn', rest: '' }

const localISO = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const isoWeek = (d: string) => { const x = new Date(d + 'T00:00:00'); const day = (x.getDay() + 6) % 7; x.setDate(x.getDate() - day); return localISO(x) }

export default function StudyPlan() {
  const t = useT()
  const tr = useTr()
  const fmt = useFmtDate()
  const toast = useToast()
  const { lang } = useUi()
  const { user } = useAuth()
  const { data, loading, reload } = useAsync(() => api.get<{ plan: Plan | null }>('/study-plan'), [])
  const subjects = useAsync(() => api.get<{ items: Subject[] }>('/subjects', { lang }), [lang])
  const exams = useAsync(() => api.get<{ items: Exam[] }>('/exams').catch(() => ({ items: [] as Exam[] })), [])
  const [examName, setExamName] = useState(user?.profile?.target_exam ?? '')
  const [examDate, setExamDate] = useState(user?.profile?.exam_date ?? '')
  const [chosen, setChosen] = useState<string[]>([])
  const [weak, setWeak] = useState('')
  const [wd, setWd] = useState(2)
  const [we, setWe] = useState(3)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState(false)
  const [flip, setFlip] = useState<Record<string, boolean>>({})
  useEffect(() => { setFlip({}) }, [data])
  const plan = useMemo(() => {
    const raw = data?.plan ?? null
    if (!raw) return null
    const tasks = raw.tasks.map((x) => (x.id in flip ? { ...x, done: flip[x.id] } : x))
    const real = tasks.filter((x) => x.kind !== 'rest')
    return { ...raw, tasks, progress: { done: real.filter((x) => x.done).length, total: real.length } }
  }, [data, flip])
  const today = localISO(new Date())

  const weeks = useMemo(() => {
    const m = new Map<string, Task[]>()
    for (const tk of plan?.tasks ?? []) { const k = isoWeek(tk.day); m.set(k, [...(m.get(k) ?? []), tk]) }
    return [...m.entries()].sort(([a], [b]) => a.localeCompare(b))
  }, [plan])
  const curWeek = isoWeek(today)

  const create = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      const weakAreas = weak.split(',').map((x) => x.trim()).filter(Boolean)
      if (plan && editing) await api.post(`/study-plan/${plan.id}/adjust`, { hours_per_weekday: wd, hours_per_weekend_day: we, exam_date: examDate, weak_areas: weakAreas, subjects: chosen })
      else await api.post('/study-plan', { exam_name: examName, exam_date: examDate, subjects: chosen, weak_areas: weakAreas, hours_per_weekday: wd, hours_per_weekend_day: we, exam_code: exams.data?.items.find((x) => x.name === examName)?.code })
      setEditing(false); reload(); toast(t('profile.saved'))
    } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  const toggle = async (tk: Task) => {
    setFlip((f) => ({ ...f, [tk.id]: !tk.done }))
    try { await api.patch(`/study-plan/tasks/${tk.id}`, { done: !tk.done }); reload() } catch (x) { setFlip({}); toast(errorMessage(x)) }
  }
  const startEdit = () => { if (!plan) return; setEditing(true); setExamName(plan.exam_name); setExamDate(plan.exam_date); setChosen(plan.subjects); setWeak(plan.weak_areas.join(', ')); setWd(plan.hours_per_weekday); setWe(plan.hours_per_weekend_day) }

  if (loading && !data) return <Loading />
  if (!plan || editing) {
    const names = subjects.data?.items.map((s) => s.name_en) ?? []
    return (
      <>
        <PageHeader title={t('plan.title')} actions={editing && <button className="btn" onClick={() => setEditing(false)}>{t('common.cancel')}</button>} />
        <form className="card col" style={{ maxWidth: 680 }} onSubmit={(e) => void create(e)}>
          {err && <Alert tone="error">{err}</Alert>}
          <label className="field">{t('plan.exam')}<input className="input" dir="auto" list="exam-names" value={examName} onChange={(e) => setExamName(e.target.value)} required minLength={2} disabled={editing} /><datalist id="exam-names">{exams.data?.items.map((x) => <option key={x.id} value={x.name} />)}</datalist></label>
          <label className="field">{t('plan.date')}<input className="input" type="date" min={today} value={examDate} onChange={(e) => setExamDate(e.target.value)} required /></label>
          <div className="field"><span style={{ fontWeight: 600, fontSize: '.9rem' }}>{t('plan.subjects')}</span><div className="row">{names.map((n) => <button type="button" key={n} className={`btn sm ${chosen.includes(n) ? 'primary' : ''}`} aria-pressed={chosen.includes(n)} onClick={() => setChosen((c) => (c.includes(n) ? c.filter((x) => x !== n) : [...c, n]))}>{tr(n)}</button>)}</div></div>
          <label className="field">{t('plan.weak')}<input className="input" dir="auto" value={weak} onChange={(e) => setWeak(e.target.value)} placeholder={t('plan.weakPlaceholder')} /><span className="hint">{t('common.commaSeparated')}</span></label>
          <div className="grid g2"><label className="field">{t('plan.weekday')}<input className="input" type="number" min={0} max={14} step={0.5} value={wd} onChange={(e) => setWd(Number(e.target.value))} /></label><label className="field">{t('plan.weekend')}<input className="input" type="number" min={0} max={16} step={0.5} value={we} onChange={(e) => setWe(Number(e.target.value))} /></label></div>
          <div><button className="btn primary" disabled={busy || chosen.length === 0 || !examDate}>{editing ? t('plan.adjust') : t('plan.create')}</button></div>
        </form>
      </>
    )
  }

  const pctDone = plan.progress.total ? plan.progress.done / plan.progress.total : 0
  const todayTasks = plan.tasks.filter((x) => x.day === today)
  return (
    <>
      <PageHeader title={tr(plan.exam_name)} sub={`${fmt(plan.exam_date + 'T00:00:00')} - ${plan.progress.done}/${plan.progress.total} ${t('plan.done')}`} actions={<><button className="btn" onClick={startEdit}>{t('plan.adjust')}</button><button className="btn danger" onClick={async () => { if (confirm(t('common.delete') + '?')) { await api.del(`/study-plan/${plan.id}`); reload() } }}>{t('common.delete')}</button></>} />
      <Bar value={pctDone} />
      <div className="grid g2 mt mb">
        <div className="card"><h3>{t('dash.todayPlan')}</h3>
          {todayTasks.length === 0 ? <p className="muted">{t('common.empty')}</p> : <div className="col" style={{ gap: '.4rem' }}>{todayTasks.map((tk) => <TaskRow key={tk.id} tk={tk} onToggle={() => void toggle(tk)} />)}</div>}</div>
        <div className="card"><h3>{t('plan.targets')}</h3>
          <div className="row">{plan.subjects.map((s) => <Badge key={s} tone="brand">{s}</Badge>)}</div>
          {plan.weak_areas.length > 0 && <><h4 className="mt-s">{t('plan.weak')}</h4><div className="row">{plan.weak_areas.map((s) => <Badge key={s} tone="warn">{s}</Badge>)}</div></>}
          {plan.summary.revision_starts && <p className="small muted mt-s">{t('plan.revision')}: {String(plan.summary.revision_starts)}</p>}
          <p className="small muted">{plan.hours_per_weekday}h / {plan.hours_per_weekend_day}h</p></div>
      </div>
      <div className="col">{weeks.map(([wk, tasks], idx) => (
        <details key={wk} className="card tight" open={wk === curWeek}>
          <summary style={{ cursor: 'pointer', fontWeight: 650 }}>{t('plan.week', { n: idx + 1 })} - {wk} <span className="muted small">({tasks.filter((x) => x.done).length}/{tasks.filter((x) => x.kind !== 'rest').length})</span></summary>
          <div className="table-wrap mt-s"><table className="tbl"><tbody>{tasks.map((tk) => <tr key={tk.id} style={tk.day === today ? { background: 'var(--brand-soft)' } : undefined}><td style={{ width: 96 }}>{fmt(tk.day + 'T00:00:00', { weekday: 'short', day: 'numeric', month: 'short' })}</td><td><TaskRow tk={tk} onToggle={() => void toggle(tk)} /></td></tr>)}</tbody></table></div>
        </details>))}
      </div>
    </>
  )
}

/** The server writes a task's title in English ("Practice questions — Cardiology"); it is shown in the learner's language, subject and topic names included. */
export function taskTitle(title: string, t: ReturnType<typeof useT>, tr: ReturnType<typeof useTr>): string {
  const rules: [RegExp, (m: RegExpMatchArray) => string][] = [
    [/^Practice questions — (.+)$/, (m) => t('plan.t.practice', { s: tr(m[1]) })],
    [/^Questions on weak areas — (.+)$/, (m) => t('plan.t.weak', { s: m[1].split(', ').map(tr).join(', ') })],
    [/^High-yield revision: (.+)$/, (m) => t('plan.t.revision', { s: tr(m[1]) })],
    [/^Flashcard review \(due cards \+ new\)$/, () => t('plan.t.flashDue')],
    [/^Flashcard review$/, () => t('plan.t.flash')],
    [/^Timed mock exam \(mixed subjects\) \+ error review$/, () => t('plan.t.mock')],
    [/^Rest day$/, () => t('plan.t.rest')],
    [/^([^:]+): (.+)$/, (m) => `${tr(m[1])}: ${tr(m[2])}`],
  ]
  for (const [re, f] of rules) { const m = title.match(re); if (m) return f(m) }
  return tr(title)
}

function TaskRow({ tk, onToggle }: { tk: Task; onToggle: () => void }) {
  const t = useT()
  const tr = useTr()
  const title = taskTitle(tk.title, t, tr)
  return (
    <label className="row" style={{ flexWrap: 'nowrap', cursor: tk.kind === 'rest' ? 'default' : 'pointer' }}>
      {tk.kind !== 'rest' && <input type="checkbox" checked={tk.done} onChange={onToggle} aria-label={title} />}
      <Badge tone={KIND_TONE[tk.kind] ?? ''}>{tk.kind}</Badge>
      <span className="grow" dir="auto" style={{ textDecoration: tk.done ? 'line-through' : 'none', opacity: tk.done ? 0.65 : 1 }}>{title}</span>
      {tk.minutes > 0 && <span className="tiny muted">{tk.minutes} {t('common.minutes')}</span>}
    </label>
  )
}
