import { QuestionSources } from '../components/Question'
import type { CitationReference } from '../api/types'
import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { PatientDataNotice } from '../components/LegalLinks'
import { Markdown } from '../components/Markdown'
import { Alert, Badge, Bar, Empty, ContentNote, Icon, Loading, PageHeader, pct, useAsync } from '../components/ui'
import type { Key } from '../i18n/dictionary'
import { useFmtDate, useT, useTr, useUi } from '../state/app'

interface CaseMeta { id: string; title: string; specialty: string; difficulty: number; patient: { age?: number; sex?: string }; best_score: number | null }
interface Revealed { id: string; label: string; result: string }
interface View {
  attempt_id: string; title: string; status: string; stage: string; stage_index: number; stages: { id: string; title: string }[]
  patient: { age?: number; sex?: string }; presentation: { text?: string; prompt?: string }
  revealed: Record<'history' | 'examination' | 'investigations', Revealed[]>; menus: Record<'history' | 'examination' | 'investigations', { id: string; label: string; done: boolean }[]>
  submitted: { differential: { entries: string[]; score: number } | null; diagnosis: { text: string; score: number } | null; management: { text: string; score: number } | null }
  followup?: { text?: string; key_points?: string[] }
  final?: Final
  presentation_note?: string
}
interface Final { score: number; components: Record<string, number>; missed_key_history: string[]; missed_key_examination: string[]; unnecessary_investigations: string[]; teaching_points: string[] }
interface Chat { role: 'user' | 'assistant'; text: string }

const List = ({ onOpen }: { onOpen: (id: string) => void }) => {
  const t = useT()
  const tr = useTr()
  const fmt = useFmtDate()
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const cases = useAsync(() => api.get<{ items: CaseMeta[] }>('/cases'), [])
  const attempts = useAsync(() => api.get<{ items: { id: string; title: string; status: string; score: number | null; created_at: string }[] }>('/case-attempts', { limit: 6 }), [])
  const start = async (id: string) => {
    setBusy(id); setErr('')
    try { const v = await api.post<View>(`/cases/${id}/start`); onOpen(v.attempt_id) } catch (e) { setErr(errorMessage(e)) } finally { setBusy('') }
  }
  if (cases.loading) return <Loading />
  return (
    <>
      <PageHeader title={t('cases.title')} />
      {err && <Alert tone="error">{err}</Alert>}
      {cases.data?.items.length === 0 ? <Empty /> : (
        <div className="grid g2 mb">{cases.data?.items.map((c) => (
          <div className="card" key={c.id}>
            <div className="row between"><h3 style={{ margin: 0 }} dir="auto">{tr(c.title)}</h3>{c.best_score != null && <Badge tone="ok">{pct(c.best_score)}</Badge>}</div>
            <div className="row mt-s"><Badge>{tr(c.specialty)}</Badge><Badge>{t('common.difficulty')} {c.difficulty}/5</Badge>{c.patient.age != null && <Badge>{c.patient.age} {t('common.yShort')} {tr(c.patient.sex ?? '')}</Badge>}</div>
            <button className="btn primary mt" onClick={() => void start(c.id)} disabled={!!busy}>{busy === c.id ? t('common.loading') : t('cases.start')}</button>
          </div>))}
        </div>)}
      {attempts.data && attempts.data.items.length > 0 && (
        <div className="card"><h3>{t('mcq.history')}</h3>
          <table className="tbl"><tbody>{attempts.data.items.map((a) => (
            <tr key={a.id}><td dir="auto">{tr(a.title)}</td><td>{fmt(a.created_at)}</td><td>{a.status === 'completed' ? pct(a.score) : <Badge tone="warn">{t('cases.status.open')}</Badge>}</td><td>{a.status !== 'completed' && <button className="btn sm" onClick={() => onOpen(a.id)}>{t('common.open')}</button>}</td></tr>
          ))}</tbody></table>
        </div>)}
    </>
  )
}

function Attempt({ id, onExit }: { id: string; onExit: () => void }) {
  const t = useT()
  const tr = useTr()
  const { lang } = useUi()
  const { data, loading, error, reload } = useAsync(() => api.get<View>(`/case-attempts/${id}`), [id])
  const [view, setView] = useState<View | null>(null)
  const [text, setText] = useState('')
  const [diffs, setDiffs] = useState<string[]>(['', '', ''])
  const [feedback, setFeedback] = useState<Record<string, unknown> | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [chat, setChat] = useState<Chat[]>([])
  const [q, setQ] = useState('')
  const [note, setNote] = useState('')  // the first impression written at the presentation stage
  const [asking, setAsking] = useState(false)
  const v = view ?? data
  if (loading && !v) return <Loading />
  if (!v) return <Alert tone="error">{error}</Alert>

  const call = async <T,>(path: string, body?: unknown): Promise<T | null> => {
    setBusy(true); setErr('')
    try { return await api.post<T>(`/case-attempts/${id}/${path}`, body) } catch (e) { setErr(errorMessage(e)); return null } finally { setBusy(false) }
  }
  const refresh = async () => { setView(await api.get<View>(`/case-attempts/${id}`)); reload() }
  const advance = async () => { const r = await call<View>('advance', stage === 'presentation' && note.trim() ? { note: note.trim() } : undefined); if (r) { setView(r); setFeedback(null); setText('') } }
  const finish = async () => { const r = await call<{ attempt: View }>('finish'); if (r) setView(r.attempt) }
  const ask = async (e: FormEvent) => { e.preventDefault(); if (!text.trim()) return; const r = await call<{ matched: boolean; answer: string }>('history', { text }); if (r) { setText(''); if (!r.matched) setFeedback({ note: r.answer }); else setFeedback(null); await refresh() } }
  const reveal = async (stage: 'examination' | 'investigations', item: string) => { if (await call(stage, { item_id: item })) await refresh() }
  const submit = async (kind: 'differential' | 'diagnosis' | 'management') => {
    const body = kind === 'differential' ? { entries: diffs.filter((d) => d.trim()) } : { text }
    const r = await call<Record<string, unknown>>(kind, body)
    if (r) { setFeedback(r); await refresh() }
  }
  const tutor = async (e: FormEvent) => {
    e.preventDefault(); if (!q.trim() || asking) return
    const msg = q; setQ(''); setChat((c) => [...c, { role: 'user', text: msg }]); setAsking(true)
    try { const r = await api.post<{ reply: string }>(`/case-attempts/${id}/tutor`, { message: msg, language: lang }); setChat((c) => [...c, { role: 'assistant', text: r.reply }]) } catch (x) { setChat((c) => [...c, { role: 'assistant', text: errorMessage(x) }]) } finally { setAsking(false) }
  }

  const done = v.status === 'completed'
  const stage = v.stage
  const pub = v.submitted
  const list = (k: 'history' | 'examination' | 'investigations') => v.revealed[k].length > 0 && (
    <div className="col mt" style={{ gap: '.5rem' }}>{v.revealed[k].map((r) => <div key={r.id} className="source"><strong dir="auto">{r.label}</strong><div dir="auto">{r.result}</div></div>)}</div>)
  const menu = (k: 'examination' | 'investigations') => (
    <div className="row">{v.menus[k].map((m) => <button key={m.id} className={`btn sm ${m.done ? 'primary' : ''}`} disabled={m.done || busy || done} onClick={() => void reveal(k, m.id)}>{m.label}</button>)}</div>)
  const textStage = (kind: 'diagnosis' | 'management') => (
    <>
      {pub[kind] ? <Alert tone="ok">{t('common.submit')}: <span dir="auto">{pub[kind]!.text}</span></Alert> : (
        <form className="col" onSubmit={(e) => { e.preventDefault(); void submit(kind) }}>
          {kind === 'diagnosis' ? <input className="input" dir="auto" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('cases.diagnosis')} /> : <textarea className="input" dir="auto" rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder={t('cases.management')} />}
          <div><button className="btn primary" disabled={text.trim().length < 2 || busy}>{t('common.submit')}</button></div>
        </form>)}
    </>)
  const strings = (x: unknown): string[] => (Array.isArray(x) ? x.map((i) => (typeof i === 'string' ? i : String((i as { text?: string; name?: string }).text ?? (i as { name?: string }).name ?? ''))) : [])

  return (
    <>
      <PageHeader title={tr(v.title)} sub={`${v.patient.age ?? ''} ${v.patient.age != null ? t('common.yShort') : ''} ${tr(v.patient.sex ?? '')}`.trim()} actions={<button className="btn" onClick={onExit}>{t('common.back')}</button>} />
      <ContentNote />
      <PatientDataNotice />
      <div className="stepper mb">{v.stages.map((s, i) => <div key={s.id} className={`step ${i < v.stage_index || done ? 'done' : i === v.stage_index ? 'cur' : ''}`}>{s.title}</div>)}</div>
      <div className="grid" style={{ gridTemplateColumns: 'minmax(0,1fr) 320px', alignItems: 'start' }}>
        <div className="col">
          {err && <Alert tone="error">{err}</Alert>}
          <div className="card"><p dir="auto" style={{ marginBottom: '.4rem' }}>{v.presentation.text}</p>{v.presentation.prompt && !done && stage === 'presentation' && <p className="muted small" dir="auto"><strong>{t('cases.thinkFirst')}</strong> {v.presentation.prompt}</p>}</div>

          {done && v.final ? (
            <div className="card">
              <h2>{t('common.score')}: {pct(v.final.score)}</h2>
              <table className="tbl"><tbody>{Object.entries(v.final.components).map(([k, x]) => <tr key={k}><td>{t(`cases.comp.${k}` as Key)}</td><td style={{ width: '50%' }}><Bar value={x} tone={x >= 0.7 ? '' : x >= 0.45 ? 'warn' : 'bad'} /></td><td>{pct(x)}</td></tr>)}</tbody></table>
              {v.final.missed_key_history.length > 0 && <><h4 className="mt">{t('cases.missedHistory')}</h4><ul className="small" dir="auto">{v.final.missed_key_history.map((x) => <li key={x}>{x}</li>)}</ul></>}
              {v.final.missed_key_examination.length > 0 && <><h4>{t('cases.missedExam')}</h4><ul className="small" dir="auto">{v.final.missed_key_examination.map((x) => <li key={x}>{x}</li>)}</ul></>}
              {v.final.unnecessary_investigations.length > 0 && <><h4>{t('cases.unneededInv')}</h4><ul className="small" dir="auto">{v.final.unnecessary_investigations.map((x) => <li key={x}>{x}</li>)}</ul></>}
              {v.presentation_note && <><h4 className="mt">{t('cases.yourImpression')}</h4><p dir="auto" className="small" style={{ whiteSpace: 'pre-wrap' }}>{v.presentation_note}</p></>}
              <h4 className="mt">{t('cases.teaching')}</h4><ul dir="auto">{v.final.teaching_points.map((x) => <li key={x}>{x}</li>)}</ul>
              {v.followup?.text && <div className="alert"><strong>{t('cases.followup')}: </strong><span dir="auto">{v.followup.text}</span></div>}
            </div>
          ) : (
            <div className="card">
              <h3>{v.stages[v.stage_index]?.title}</h3>
              {stage === 'presentation' && <label className="field">{t('cases.firstImpression')}<textarea className="input" dir="auto" rows={3} maxLength={1500} value={note} onChange={(e) => setNote(e.target.value)} placeholder={t('cases.firstImpressionHint')} /></label>}
              {stage === 'history' && <><form className="row" style={{ flexWrap: 'nowrap' }} onSubmit={(e) => void ask(e)}><input className="input" dir="auto" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('cases.ask')} maxLength={300} /><button className="btn primary" disabled={busy || !text.trim()}>{t('chat.send')}</button></form>{feedback?.note != null && <p className="small muted mt-s">{String(feedback.note)}</p>}{list('history')}</>}
              {stage === 'examination' && <>{menu('examination')}{list('examination')}</>}
              {stage === 'investigations' && <>{menu('investigations')}{list('investigations')}</>}
              {stage === 'differential' && (pub.differential ? <Alert tone="ok"><span dir="auto">{pub.differential.entries.join(' - ')}</span> ({pct(pub.differential.score)})</Alert> : (
                <div className="col">{diffs.map((d, i) => <input key={i} className="input" dir="auto" value={d} onChange={(e) => setDiffs((x) => x.map((y, j) => (j === i ? e.target.value : y)))} placeholder={`${t('cases.differential')} ${i + 1}`} />)}
                  <div className="row"><button className="btn sm" onClick={() => setDiffs((x) => (x.length < 6 ? [...x, ''] : x))} type="button"><Icon name="plus" size={14} /></button><button className="btn primary" disabled={busy || diffs.every((d) => !d.trim())} onClick={() => void submit('differential')}>{t('common.submit')}</button></div></div>))}
              {stage === 'diagnosis' && textStage('diagnosis')}
              {stage === 'management' && textStage('management')}
              {stage === 'followup' && v.followup && <div><p dir="auto">{v.followup.text}</p><ul dir="auto">{v.followup.key_points?.map((x) => <li key={x}>{x}</li>)}</ul></div>}

              {feedback && stage !== 'history' && stage !== 'examination' && stage !== 'investigations' && (
                <div className="alert mt">
                  {'score' in feedback && <strong>{t('common.score')}: {pct(feedback.score as number)}</strong>}
                  {'diagnosis' in feedback && <div dir="auto">{String(feedback.diagnosis)} - {String(feedback.explanation ?? '')}</div>}
                  {strings(feedback.matched).length > 0 && <div className="small">{t('cases.matched')}: {strings(feedback.matched).join(', ')}</div>}
                  {strings(feedback.missed).length > 0 && <div className="small" dir="auto">{t('cases.missed')}: {strings(feedback.missed).join('; ')}</div>}
                  {strings(feedback.covered).length > 0 && <div className="small" dir="auto">{t('cases.covered')}: {strings(feedback.covered).join('; ')}</div>}
                  {strings(feedback.harmful).length > 0 && <div className="small" style={{ color: 'var(--bad)' }} dir="auto">{t('cases.harmful')}: {strings(feedback.harmful).join('; ')}</div>}
                  {typeof feedback.explanation === 'string' && !('diagnosis' in feedback) && <div className="small mt-s" dir="auto">{feedback.explanation}</div>}
                  {Array.isArray(feedback.references) && <QuestionSources references={feedback.references as CitationReference[]} />}
                </div>)}
              <div className="row end mt">
                {stage === 'followup' ? <button className="btn primary" onClick={() => void finish()} disabled={busy}>{t('cases.finish')}</button> : <button className="btn primary" onClick={() => void advance()} disabled={busy}>{t('cases.advance')}</button>}
              </div>
            </div>
          )}
        </div>
        <aside className="card tight col" style={{ position: 'sticky', top: 80 }}>
          <h3 style={{ margin: 0 }}><Icon name="stetho" size={16} /> {t('cases.tutor')}</h3>
          <div className="col" style={{ maxHeight: 340, overflowY: 'auto', gap: '.5rem' }}>
            {chat.length === 0 && <p className="small muted">{t('cases.hintEmpty')}</p>}
            {chat.map((c, i) => <div key={i} className={`alert ${c.role === 'user' ? '' : 'ok'}`} dir="auto" style={{ padding: '.5rem .7rem', overflowWrap: 'anywhere' }}>{c.role === 'user' ? c.text : <Markdown text={c.text} />}</div>)}
            {asking && <div className="stage"><span className="spinner" /></div>}
          </div>
          <form className="row" style={{ flexWrap: 'nowrap' }} onSubmit={(e) => void tutor(e)}><input className="input" dir="auto" value={q} onChange={(e) => setQ(e.target.value)} maxLength={2000} /><button className="btn icon primary" disabled={asking || !q.trim()} aria-label={t('chat.send')}><Icon name="send" size={16} /></button></form>
        </aside>
      </div>
    </>
  )
}

export default function Cases() {
  const [params, setParams] = useSearchParams()
  const attempt = params.get('attempt')
  return attempt ? <Attempt id={attempt} onExit={() => setParams({})} /> : <List onOpen={(id) => setParams({ attempt: id })} />
}
