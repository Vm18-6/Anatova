import { QuestionSources } from '../components/Question'
import type { CitationReference } from '../api/types'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { PatientDataNotice } from '../components/LegalLinks'
import { Alert, Badge, Bar, Empty, ContentNote, Icon, Loading, PageHeader, pct, useAsync } from '../components/ui'
import type { Key } from '../i18n/dictionary'
import { useT, useTr, useUi } from '../state/app'

interface Station { id: string; title: string; station_type: string; specialty: string; difficulty: number; duration_min: number; candidate_instructions: string; interactive: boolean; written_response: boolean; has_menu?: boolean; has_conclusion?: boolean; best_score: number | null }
interface Turn { role: 'student' | 'patient'; text: string; note?: string }  // `note`: why a poor choice was poor (practice mode)
interface Results {
  score: number; rating: string; earned: number; total: number; critical_missed: string[]; narrative: string; judged_by_ai: boolean; domains: Record<string, number>
  checklist: { id: string; domain: string; text: string; points: number; achieved: boolean; critical: boolean; evidence: string }[]; common_mistakes: string[]; model_approach: string; references?: CitationReference[]
  choice_penalty?: number
  choices_review?: { distractors: { text: string; why: string }[]; conclusion: { label: string; chosen: { text: string; good: boolean; why: string }[]; missed: string[] }[] }
}
interface Menu {
  groups: { title: string; options: { id: string; text: string; asked: boolean }[] }[]
  conclusion: { id: string; label: string; multi: boolean; options: { id: string; text: string }[] }[]
}
interface Attempt { id: string; station: Station; status: string; transcript: Turn[]; remaining_s: number; submission: string; results: Results | null; score: number | null }

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
const ratingTone = (r: string) => (r.includes('pass') || r === 'Pass' ? 'ok' : r === 'Borderline' ? 'warn' : 'bad') as 'ok' | 'warn' | 'bad'

const OSCE_TYPES = ['history', 'examination', 'counseling', 'emergency', 'communication', 'diagnosis', 'management']
const OSCE_ALIASES: Record<string, string> = { counselling: 'counseling', physical: 'examination' }
function stationType(t: (key: Key) => string, raw: string) {
  const k = OSCE_ALIASES[raw] ?? raw
  return OSCE_TYPES.includes(k) ? t(`osce.type.${k}` as Key) : raw
}

function List({ onOpen }: { onOpen: (id: string) => void }) {
  const t = useT()
  const tr = useTr()
  const typeName = (k: string) => stationType(t, k)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState('')
  const { data, loading } = useAsync(() => api.get<{ items: Station[] }>('/osce/stations'), [])
  const start = async (id: string) => { setBusy(id); setErr(''); try { const a = await api.post<Attempt>(`/osce/stations/${id}/start`); onOpen(a.id) } catch (e) { setErr(errorMessage(e)) } finally { setBusy('') } }
  if (loading) return <Loading />
  return (
    <>
      <PageHeader title={t('osce.title')} />
      {err && <Alert tone="error">{err}</Alert>}
      {!data?.items.length ? <Empty /> : <div className="grid g2">{data.items.map((s) => (
        <div className="card" key={s.id}>
          <div className="row between"><h3 style={{ margin: 0 }} dir="auto">{tr(s.title)}</h3>{s.best_score != null && <Badge tone="ok">{pct(s.best_score)}</Badge>}</div>
          <div className="row mt-s"><Badge tone="brand">{typeName(s.station_type)}</Badge><Badge>{s.specialty === 'Clinical communication' ? t('osce.clinicalCommunication') : tr(s.specialty)}</Badge><Badge><Icon name="clock" size={11} /> {s.duration_min} {t('common.minutes')}</Badge>{s.interactive && <Badge tone="blue">{t(s.has_menu ? 'osce.simulatedPatient' : 'osce.aiPatient')}</Badge>}</div>
          <button className="btn primary mt" onClick={() => void start(s.id)} disabled={!!busy}>{t('osce.startStation')}</button>
        </div>))}</div>}
    </>
  )
}

function Run({ id, onExit, onOpen }: { id: string; onExit: () => void; onOpen: (id: string) => void }) {
  const t = useT()
  const tr = useTr()
  const typeName = (k: string) => stationType(t, k)
  const { lang } = useUi()
  const [a, setA] = useState<Attempt | null>(null)
  const [text, setText] = useState('')
  const [sub, setSub] = useState('')
  const [left, setLeft] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [menu, setMenu] = useState<Menu | null>(null)
  const [picked, setPicked] = useState<Record<string, string[]>>({})  // the conclusion options chosen at the end: {group id: [option ids]}
  const end = useRef<HTMLDivElement>(null)
  const autoFinished = useRef(false)
  const [coach, setCoach] = useState(() => { try { return localStorage.getItem('osce.coach') !== '0' } catch { return true } })  // practice mode by default
  const setCoachPref = (v: boolean) => { setCoach(v); try { localStorage.setItem('osce.coach', v ? '1' : '0') } catch { /* private window: the choice lasts for this page */ } }

  useEffect(() => { void api.get<Attempt>(`/osce/attempts/${id}`).then((x) => { setA(x); setLeft(x.remaining_s); setSub(x.submission) }).catch((e) => setErr(errorMessage(e))) }, [id])
  useEffect(() => { if (a?.station.has_menu && a.status === 'in_progress') void api.get<Menu>(`/osce/attempts/${id}/menu`).then(setMenu).catch((e) => setErr(errorMessage(e))) }, [id, a?.station.has_menu, a?.status, lang])
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [a?.transcript.length])
  const finish = async () => {
    if (!a) return
    setBusy(true); setErr('')
    try { const r = await api.post<{ attempt: Attempt }>(`/osce/attempts/${id}/finish`, { submission: sub, language: lang, ...(menu?.conclusion.length ? { choices: picked } : {}) }); setA(r.attempt) } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  useEffect(() => {
    if (left === null || !a || a.status !== 'in_progress') return
    if (left <= 0) {  // the station ends when the time does, as in the real examination: what was done so far is marked
      if (!autoFinished.current && !busy) { autoFinished.current = true; void finish() }
      return
    }
    const h = setTimeout(() => setLeft((x) => (x === null ? x : x - 1)), 1000)
    return () => clearTimeout(h)
  }, [left, a, busy])  // eslint-disable-line react-hooks/exhaustive-deps

  if (!a) return err ? <Alert tone="error">{err}</Alert> : <Loading />
  const st = a.station
  const done = a.status === 'completed'
  const say = async (e: FormEvent) => {
    e.preventDefault()
    const msg = text.trim(); if (!msg || busy) return
    setText(''); setBusy(true); setErr('')
    setA((x) => x && { ...x, transcript: [...x.transcript, { role: 'student', text: msg }] })
    try {
      const r = await api.post<{ reply: string }>(`/osce/attempts/${id}/message`, { text: msg, language: lang })
      setA((x) => x && { ...x, transcript: [...x.transcript, { role: 'patient', text: r.reply }] })
    } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  const pick = async (optionId: string, text: string) => {
    if (busy) return
    setBusy(true); setErr('')
    setA((x) => x && { ...x, transcript: [...x.transcript, { role: 'student', text }] })
    setMenu((m) => m && { ...m, groups: m.groups.map((g) => ({ ...g, options: g.options.map((o) => (o.id === optionId ? { ...o, asked: true } : o)) })) })
    try {
      const res = await api.post<{ reply: string; mistake?: string }>(`/osce/attempts/${id}/choose`, { option_id: optionId, coach })
      setA((x) => x && { ...x, transcript: [...x.transcript, { role: 'patient', text: res.reply, ...(res.mistake ? { note: res.mistake } : {}) }] })
    } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  const togglePick = (group: string, optionId: string, multi: boolean) => setPicked((p) => {
    const cur = p[group] ?? []
    return { ...p, [group]: multi ? (cur.includes(optionId) ? cur.filter((x) => x !== optionId) : [...cur, optionId]) : [optionId] }
  })
  const r = a.results
  const asked = menu ? menu.groups.reduce((n, g) => n + g.options.filter((o) => o.asked).length, 0) : 0
  const again = async () => { setBusy(true); setErr(''); try { const x = await api.post<Attempt>(`/osce/stations/${st.id}/start`); onOpen(x.id) } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) } }
  const choiceMode = !!st.has_menu && !!menu

  return (
    <>
      <PageHeader title={tr(st.title)} actions={<>{!done && left !== null && <Badge tone={left < 60 ? 'bad' : 'brand'}><Icon name="clock" size={13} /> {t('osce.timeLeft')}: {fmt(Math.max(0, left))}</Badge>}<button className="btn" onClick={onExit}>{t('common.back')}</button></>} />
      {err && <Alert tone="error">{err}</Alert>}
      <ContentNote />
      {!done && st.interactive && <PatientDataNotice />}
      <div className="card mb"><h4>{t('osce.instructions')}</h4><p dir="auto" style={{ margin: 0 }}>{st.candidate_instructions}</p></div>
      {!done && left !== null && left <= 0 && <Alert tone="warn">{t('osce.timeUp')}</Alert>}
      {!done ? (
        <div className="col">
          {st.interactive && (
            <div className="card">
              <div className="col" style={{ maxHeight: 380, overflowY: 'auto', gap: '.5rem' }} aria-live="polite">
                {a.transcript.length === 0 && <p className="muted small">{t('osce.patient')}</p>}
                {a.transcript.map((m, i) => <div key={i} className={`msg ${m.role === 'student' ? 'user' : 'assistant'}`}><div className="bubble" dir="auto" style={m.role === 'student' ? undefined : { padding: '.5rem .8rem' }}><span className="tiny" style={{ opacity: .7 }}>{m.role === 'student' ? t('osce.you') : t('osce.patient')}</span><div>{m.text}</div>{m.note && <div className="small" role="note" style={{ marginTop: '.4rem', color: 'var(--bad)' }}><Icon name="x" size={13} /> <strong>{t('osce.mistake')}</strong> {m.note}</div>}</div></div>)}
                <div ref={end} />
              </div>
              {!st.has_menu && <form className="composer mt" onSubmit={(e) => void say(e)}><input className="input" dir="auto" value={text} onChange={(e) => setText(e.target.value)} maxLength={600} placeholder={t('osce.askPatient')} aria-label={t('osce.askPatient')} /><button className="btn primary" disabled={busy || !text.trim()}><Icon name="send" size={16} /></button></form>}
            </div>
          )}
          {choiceMode && menu && (
            <div className="col">
              <p className="small muted" style={{ margin: 0 }}>{t('osce.pickHint')} <Badge>{t('osce.chosenCount', { n: asked })}</Badge></p>
              <label className="row small" style={{ gap: '.5rem' }}><input type="checkbox" checked={coach} onChange={(e) => setCoachPref(e.target.checked)} /> {t('osce.coach')}</label>
              {menu.groups.map((g) => (
                <section className="card tight" key={g.title} aria-label={g.title}>
                  <h4 style={{ margin: '0 0 .5rem' }} dir="auto">{g.title}</h4>
                  <div className="col" style={{ gap: '.4rem' }}>
                    {g.options.map((o) => (
                      <button key={o.id} type="button" className={`btn ${o.asked ? 'ghost' : ''}`} disabled={o.asked || busy} onClick={() => void pick(o.id, o.text)} dir="auto"
                        style={{ justifyContent: 'flex-start', textAlign: 'start', whiteSpace: 'normal', height: 'auto', minHeight: 40, paddingBlock: '.5rem', opacity: o.asked ? 0.55 : 1 }}>
                        {o.asked && <Icon name="check" size={16} />}<span>{o.text}</span>
                      </button>
                    ))}
                  </div>
                </section>
              ))}
              {menu.conclusion.length > 0 && (
                <section className="card tight" aria-label={t('osce.conclusion')}>
                  <h4 style={{ margin: '0 0 .5rem' }}>{t('osce.conclusion')}</h4>
                  <p className="small muted" style={{ margin: '0 0 .5rem' }}>{t('osce.conclusionHint')}</p>
                  {menu.conclusion.map((c) => (
                    <fieldset key={c.id} style={{ border: 0, padding: 0, margin: '0 0 .8rem' }}>
                      <legend className="small" style={{ fontWeight: 600 }} dir="auto">{c.label}</legend>
                      {c.options.map((o) => (
                        <label key={o.id} className="row small" style={{ alignItems: 'flex-start', gap: '.5rem', padding: '.25rem 0' }} dir="auto">
                          <input type={c.multi ? 'checkbox' : 'radio'} name={`osce-${c.id}`} checked={(picked[c.id] ?? []).includes(o.id)} onChange={() => togglePick(c.id, o.id, c.multi)} />
                          <span>{o.text}</span>
                        </label>
                      ))}
                    </fieldset>
                  ))}
                </section>
              )}
            </div>
          )}
          {!choiceMode && (st.written_response || !st.interactive) && (
            <label className="field card">{t('osce.written')}<textarea className="input" dir="auto" rows={8} value={sub} onChange={(e) => setSub(e.target.value)} maxLength={6000} /></label>
          )}
          <div className="row end"><button className="btn primary" onClick={() => void finish()} disabled={busy}>{t('osce.finish')}</button></div>
        </div>
      ) : r && (
        <div className="col">
          <div className="card">
            <div className="row between"><h2 style={{ margin: 0 }}>{pct(r.score)}</h2><Badge tone={ratingTone(r.rating)}>{t('osce.rating')}: {r.rating}</Badge></div>
            <p className="tiny muted">{t('osce.points', { a: r.earned, b: r.total })}{r.judged_by_ai ? ` - ${t('osce.aiJudged')}` : ''}</p>
            {r.narrative && <p dir="auto">{r.narrative}</p>}
            {r.critical_missed.length > 0 && <Alert tone="error">{t('osce.criticalMissed', { items: r.critical_missed.join('; ') })}</Alert>}
            <div className="grid g3 mt">{Object.entries(r.domains).map(([k, v]) => <div key={k}><div className="row between small"><span>{typeName(k)}</span><span>{pct(v)}</span></div><Bar value={v} tone={v >= 0.7 ? '' : v >= 0.45 ? 'warn' : 'bad'} /></div>)}</div>
          </div>
          <div className="card"><h3>{t('osce.checklist')}</h3>
            <ul className="checklist">{r.checklist.map((c) => <li key={c.id} dir="auto"><span style={{ color: c.achieved ? 'var(--ok)' : 'var(--bad)' }}><Icon name={c.achieved ? 'check' : 'x'} size={16} /></span><span className="grow">{c.text}{c.critical && <Badge tone="bad"> {t('osce.critical')}</Badge>} <span className="tiny muted">{t('osce.pt', { n: c.points })} {c.evidence && `- ${c.evidence}`}</span></span></li>)}</ul>
          </div>
          {r.choices_review && (r.choices_review.distractors.length > 0 || r.choices_review.conclusion.length > 0) && (
            <div className="card">
              <h3>{t('osce.review')}</h3>
              {!!r.choice_penalty && <p className="small" style={{ color: 'var(--bad)' }}>{t('osce.penalty', { p: pct(r.choice_penalty) })}</p>}
              {r.choices_review.distractors.length > 0 && <><h4>{t('osce.poorPicks')}</h4><ul dir="auto">{r.choices_review.distractors.map((d) => <li key={d.text}><strong>{d.text}</strong><div className="small muted">{d.why}</div></li>)}</ul></>}
              {r.choices_review.conclusion.map((c) => (
                <div key={c.label} className="mt-s">
                  <h4 dir="auto">{c.label}</h4>
                  <ul dir="auto">{c.chosen.map((x) => <li key={x.text} style={{ color: x.good ? 'var(--ok)' : 'var(--bad)' }}><Icon name={x.good ? 'check' : 'x'} size={14} /> {x.text}{!x.good && x.why && <div className="small muted">{x.why}</div>}</li>)}</ul>
                  {c.missed.length > 0 && <p className="small muted" dir="auto">{t('osce.missedGood')}: {c.missed.join('; ')}</p>}
                </div>
              ))}
            </div>
          )}
          <div className="row end"><button className="btn primary" onClick={() => void again()} disabled={busy}>{t('osce.tryAgain')}</button></div>
          {r.common_mistakes.length > 0 && <div className="card"><h3>{t('osce.mistakes')}</h3><ul dir="auto">{r.common_mistakes.map((m) => <li key={m}>{m}</li>)}</ul></div>}
          {r.model_approach && <div className="card"><h3>{t('osce.model')}</h3><p dir="auto" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{r.model_approach}</p><QuestionSources references={r.references} /></div>}
        </div>
      )}
    </>
  )
}

export default function Osce() {
  const [params, setParams] = useSearchParams()
  const attempt = params.get('attempt')
  return attempt ? <Run id={attempt} onExit={() => setParams({})} onOpen={(x) => setParams({ attempt: x })} /> : <List onOpen={(id) => setParams({ attempt: id })} />
}
