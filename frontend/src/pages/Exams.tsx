import { studyLanguage } from '../i18n/active'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { Exam } from '../api/types'
import { Alert, Badge, Icon, Loading, Modal, PageHeader, useAsync } from '../components/ui'
import { useT, useTr, useUi } from '../state/app'

const localeExclusive = (code: string) => code === 'acute-care-practice' || code === 'acute-care-escalation'

const target = (e: Exam) => e.config.question_count ?? 20
const limited = (e: Exam) => e.question_count < target(e)
const countMax = (e: Exam) => Math.min(100, target(e), e.question_count)

export default function Exams() {
  const t = useT()
  const tr = useTr()
  const { lang } = useUi()
  const nav = useNavigate()
  const { data, loading, error } = useAsync(() => api.get<{ items: Exam[] }>('/exams', { lang: studyLanguage(lang) }), [lang])
  const [sel, setSel] = useState<Exam | null>(null)
  const [count, setCount] = useState(20)
  const [mode, setMode] = useState<'exam' | 'practice'>('exam')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  if (loading) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>

  const title = (e: Exam) => e.code === 'acute-care-practice' ? t('exams.acuteCareTitle') : e.code === 'acute-care-escalation' ? t('exams.escalationTitle') : tr(e.name)
  const open = (e: Exam) => { setSel(e); setCount(countMax(e)); setMode(limited(e) ? 'practice' : 'exam'); setErr('') }
  const start = async () => {
    if (!sel) return
    setBusy(true); setErr('')
    try {
      const s = await api.post<{ id: string }>('/practice/sessions', { mode: limited(sel) ? 'practice' : mode, exam_code: sel.code, count, ...(localeExclusive(sel.code) ? { language: studyLanguage(lang) } : {}) })
      nav(`/mcq/session/${s.id}`)
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const groups = data.items.reduce<Record<string, Exam[]>>((acc, e) => { (acc[e.category] ||= []).push(e); return acc }, {})

  return (
    <>
      <PageHeader title={t('exams.title')} sub={t('exams.catalogIntro')} actions={<Link className="btn" to="/mcq">{t('nav.mcq')}</Link>} />
      {Object.entries(groups).map(([cat, exams]) => (
        <section key={cat} className="mb">
          <h3>{tr(cat)}</h3>
          <div className="grid g2">{exams.map((e) => (
            <div className="card" key={e.id}>
              <div className="row between"><h3 style={{ margin: 0 }} dir="auto">{title(e)}</h3>{e.region && <Badge>{tr(e.region)}</Badge>}</div>
              <p className="small muted mt-s" dir="auto">{e.code === 'usmle-step1' ? t('exams.usmleStep1') : e.code === 'usmle-step2ck' ? t('exams.usmleStep2') : e.code === 'acute-care-practice' ? t('exams.acuteCareNote') : e.code === 'acute-care-escalation' ? t('exams.escalationNote') : tr(e.description)}</p>
              <div className="row tiny muted">{limited(e) ? <Badge tone="brand">{t('exams.practiceSet')}</Badge> : <>{e.config.question_count && <span>{t('exams.questions', { n: e.config.question_count })}</span>}{e.config.minutes && <span><Icon name="clock" size={12} /> {t('exams.minutes', { n: e.config.minutes })}</span>}</>}<span>{t('exams.inBank', { n: e.question_count })}</span></div>
              {limited(e) && e.question_count > 0 && <p className="small muted mt-s" style={{ marginBottom: 0 }}>{t('exams.limited', { n: e.question_count, target: target(e) })}</p>}
              <button className="btn primary mt" disabled={!e.accessible || e.question_count === 0} onClick={() => open(e)}>{t(limited(e) ? 'exams.practiceSet' : 'exams.startBlock')}</button>
              {e.question_count === 0 && <span className="tiny muted" style={{ marginInlineStart: 8 }}>{t('common.empty')}</span>}
            </div>
          ))}</div>
        </section>
      ))}
      {sel && (
        <Modal title={title(sel)} onClose={() => setSel(null)}>
          <div className="col">
            {err && <Alert tone="error">{err}</Alert>}
            {!limited(sel) && <div className="row"><button className={`btn sm ${mode === 'exam' ? 'primary' : ''}`} onClick={() => setMode('exam')}>{t('mcq.timed')}</button><button className={`btn sm ${mode === 'practice' ? 'primary' : ''}`} onClick={() => setMode('practice')}>{t('mcq.practice')}</button></div>}
            <p className="tiny muted">{mode === 'exam' ? t('exams.hiddenNote') : t('exams.shownNote')}</p>
            <label className="field">{t('mcq.count')}<input className="input" type="number" min={1} max={countMax(sel)} value={count} onChange={(e) => setCount(Math.max(1, Math.min(countMax(sel), Number(e.target.value) || 1)))} /></label>
            <div className="row end"><button className="btn" onClick={() => setSel(null)}>{t('common.cancel')}</button><button className="btn primary" onClick={() => void start()} disabled={busy}>{t('common.start')}</button></div>
          </div>
        </Modal>
      )}
    </>
  )
}
