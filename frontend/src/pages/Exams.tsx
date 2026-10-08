import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { Exam } from '../api/types'
import { Alert, Badge, Icon, Loading, Modal, PageHeader, useAsync } from '../components/ui'
import { useT, useTr } from '../state/app'

export default function Exams() {
  const t = useT()
  const tr = useTr()
  const nav = useNavigate()
  const { data, loading, error } = useAsync(() => api.get<{ items: Exam[] }>('/exams'), [])
  const [sel, setSel] = useState<Exam | null>(null)
  const [count, setCount] = useState(20)
  const [mode, setMode] = useState<'exam' | 'practice'>('exam')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  if (loading) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>

  const open = (e: Exam) => { setSel(e); setCount(Math.min(e.config.question_count ?? 20, Math.max(1, e.question_count)) || 1); setErr('') }
  const start = async () => {
    if (!sel) return
    setBusy(true); setErr('')
    try {
      const s = await api.post<{ id: string }>('/practice/sessions', { mode, exam_code: sel.code, count })
      nav(`/mcq/session/${s.id}`)
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const groups = data.items.reduce<Record<string, Exam[]>>((acc, e) => { (acc[e.category] ||= []).push(e); return acc }, {})

  return (
    <>
      <PageHeader title={t('exams.title')} actions={<Link className="btn" to="/mcq">{t('nav.mcq')}</Link>} />
      {Object.entries(groups).map(([cat, exams]) => (
        <section key={cat} className="mb">
          <h3>{tr(cat)}</h3>
          <div className="grid g2">{exams.map((e) => (
            <div className="card" key={e.id}>
              <div className="row between"><h3 style={{ margin: 0 }} dir="auto">{tr(e.name)}</h3>{e.region && <Badge>{tr(e.region)}</Badge>}</div>
              <p className="small muted mt-s" dir="auto">{tr(e.description)}</p>
              <div className="row tiny muted">{e.config.question_count && <span>{t('exams.questions', { n: e.config.question_count })}</span>}{e.config.minutes && <span><Icon name="clock" size={12} /> {t('exams.minutes', { n: e.config.minutes })}</span>}<span>{t('exams.inBank', { n: e.question_count })}</span></div>
              {e.config.question_count && e.question_count > 0 && e.question_count < e.config.question_count && <div className="tiny" style={{ color: 'var(--warn)' }}>{t('exams.shortBlock', { n: e.question_count })}</div>}
              <button className="btn primary mt" disabled={!e.accessible || e.question_count === 0} onClick={() => open(e)}>{t('exams.startBlock')}</button>
              {e.question_count === 0 && <span className="tiny muted" style={{ marginInlineStart: 8 }}>{t('common.empty')}</span>}
            </div>
          ))}</div>
        </section>
      ))}
      {sel && (
        <Modal title={tr(sel.name)} onClose={() => setSel(null)}>
          <div className="col">
            {err && <Alert tone="error">{err}</Alert>}
            <div className="row"><button className={`btn sm ${mode === 'exam' ? 'primary' : ''}`} onClick={() => setMode('exam')}>{t('mcq.timed')}</button><button className={`btn sm ${mode === 'practice' ? 'primary' : ''}`} onClick={() => setMode('practice')}>{t('mcq.practice')}</button></div>
            <p className="tiny muted">{mode === 'exam' ? t('exams.hiddenNote') : t('exams.shownNote')}</p>
            <label className="field">{t('mcq.count')}<input className="input" type="number" min={1} max={Math.min(100, sel.question_count)} value={count} onChange={(e) => setCount(Math.max(1, Math.min(sel.question_count, Number(e.target.value) || 1)))} /></label>
            <div className="row end"><button className="btn" onClick={() => setSel(null)}>{t('common.cancel')}</button><button className="btn primary" onClick={() => void start()} disabled={busy}>{t('common.start')}</button></div>
          </div>
        </Modal>
      )}
    </>
  )
}
