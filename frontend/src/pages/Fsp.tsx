import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { Alert, Badge, Icon, Loading, PageHeader, pct, useAsync } from '../components/ui'
import { useAuth, useT, useUi } from '../state/app'

interface Loc { de: string; en: string; ar: string }
interface StationItem { id: string; lang?: string; kind: string; title: Loc; minutes: number; steps: number; free: boolean; locked: boolean; best_score: number | null; review?: { status?: string; by?: string } }
interface Option { id: string; de: string; gloss: { en: string; ar: string } }
interface Step { index: number; phase?: Loc; prompt: Loc; other: Loc; options: Option[] }
interface Station { id: string; lang?: string; title: Loc; intro: Loc; steps: Step[]; glossary: { de: string; ar: string; en: string }[] }
interface Feedback { step: number; option: string; score: number; why: { en: string; ar: string }; best_option: string; best_de: string; best_gloss: { en: string; ar: string } }
interface ReviewRow { step: number; prompt: Loc; other: Loc; chosen: { de: string; gloss: { en: string; ar: string }; score: number; why: { en: string; ar: string } } | null; best: { de: string; gloss: { en: string; ar: string } } }
interface Results { score: number; points: number; total: number; rating: 'strong' | 'good' | 'needs_practice'; review: ReviewRow[]; glossary: Station['glossary'] }

const TONE = { 2: 'ok', 1: 'warn', 0: 'bad' } as const

function Run({ first, onExit }: { first: { attempt_id: string; station: Station }; onExit: () => void }) {
  const t = useT()
  const { lang } = useUi()
  const g = lang === 'ar' ? 'ar' : 'en'
  const st = first.station
  const [cur, setCur] = useState(0)
  const [chosen, setChosen] = useState<Record<number, string>>({})
  const [fb, setFb] = useState<Feedback | null>(null)
  const [show, setShow] = useState(true)
  const [coach, setCoach] = useState(() => { try { return localStorage.getItem('fsp.coach') !== '0' } catch { return true } })
  const [res, setRes] = useState<Results | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const step = st.steps[cur]
  const last = cur === st.steps.length - 1

  const setCoachPref = (v: boolean) => { setCoach(v); try { localStorage.setItem('fsp.coach', v ? '1' : '0') } catch { /* private window */ } }
  const finish = async () => {
    setBusy(true); setErr('')
    try { const r = await api.post<{ results: Results }>(`/fsp/attempts/${first.attempt_id}/finish`); setRes(r.results) } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const pick = async (o: Option) => {
    if (busy || chosen[cur]) return
    setBusy(true); setErr('')
    try {
      const out = await api.post<Feedback | { recorded: boolean }>(`/fsp/attempts/${first.attempt_id}/answer`, { step: cur, option: o.id, coach })
      setChosen((c) => ({ ...c, [cur]: o.id }))
      if ('score' in out) setFb(out)
      else if (last) await finish()
      else setCur((x) => x + 1)
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const next = () => { setFb(null); if (last) void finish(); else setCur((x) => x + 1) }

  if (res) {
    return (
      <>
        <PageHeader title={st.title.de} sub={st.title[g]} actions={<button className="btn" onClick={onExit}>{t('common.back')}</button>} />
        <div className="card">
          <div className="row between"><h2 style={{ margin: 0 }}>{pct(res.score)}</h2><Badge tone={res.rating === 'strong' ? 'ok' : res.rating === 'good' ? 'warn' : 'bad'}>{t(`fsp.rating.${res.rating}` as never)}</Badge></div>
          <p className="tiny muted">{t('fsp.points', { a: res.points, b: res.total })}</p>
        </div>
        <div className="card mt"><h3>{t('fsp.review')}</h3>
          <div className="col" style={{ gap: '1rem' }}>{res.review.map((r) => (
            <div key={r.step}>
              <div className="small muted" lang={st.lang ?? 'de'} dir="ltr">{t('fsp.other')}: {r.other.de}</div>
              {r.chosen ? <div className="row" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}><Badge tone={TONE[r.chosen.score as 0 | 1 | 2]}>{r.chosen.score}/2</Badge><div><div lang={st.lang ?? 'de'} dir="ltr">{r.chosen.de}</div><div className="small muted" dir="auto">{r.chosen.gloss[g]}</div>{r.chosen.score < 2 && <div className="small" dir="auto" style={{ color: 'var(--bad)' }}>{r.chosen.why[g]}</div>}</div></div>
                : <Badge>{t('fsp.notAnswered')}</Badge>}
              {(!r.chosen || r.chosen.score < 2) && <div className="small mt-s" style={{ color: 'var(--ok)' }}><Icon name="check" size={13} /> <span lang={st.lang ?? 'de'} dir="ltr" style={{ display: 'block' }}>{r.best.de}</span><div className="muted" dir="auto">{r.best.gloss[g]}</div></div>}
            </div>
          ))}</div>
        </div>
        <div className="card mt"><h3>{t('fsp.glossary')}</h3>
          <div className="table-wrap"><table className="tbl"><tbody>{res.glossary.map((w) => <tr key={w.de}><td lang={st.lang ?? 'de'} dir="ltr"><strong>{w.de}</strong></td><td dir="auto">{w.ar}</td><td className="muted">{w.en}</td></tr>)}</tbody></table></div>
        </div>
        <div className="row end mt"><button className="btn primary" onClick={onExit}>{t('fsp.again')}</button></div>
      </>
    )
  }

  return (
    <>
      <PageHeader title={st.title.de} sub={st.title[g]} actions={<button className="btn" onClick={onExit}>{t('common.back')}</button>} />
      {err && <Alert tone="error">{err}</Alert>}
      <div className="card mb"><p lang={st.lang ?? 'de'} dir="ltr" style={{ margin: 0 }}>{st.intro.de}</p>{show && <p className="small muted" dir="auto" style={{ margin: '.4rem 0 0' }}>{st.intro[g]}</p>}</div>
      <div className="row mb">
        <label className="row small" style={{ gap: '.4rem' }}><input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> {t('fsp.showGloss')}</label>
        <label className="row small" style={{ gap: '.4rem' }}><input type="checkbox" checked={coach} onChange={(e) => setCoachPref(e.target.checked)} /> {t('fsp.coach')}</label>
        <span className="grow" /><Badge>{t('fsp.step', { a: cur + 1, b: st.steps.length })}</Badge>
      </div>
      <div className="col" style={{ gap: '.6rem' }}>
        {st.steps.slice(0, cur).map((s) => {
          const o = s.options.find((x) => x.id === chosen[s.index])
          return <div key={s.index} className="small muted" style={{ opacity: 0.8 }}><div lang={st.lang ?? 'de'} dir="ltr">{t('fsp.other')}: {s.other.de}</div>{o && <div lang={st.lang ?? 'de'} dir="ltr">{t('fsp.you')}: {o.de}</div>}</div>
        })}
        <div className="card">
          <div className="msg assistant"><div className="bubble"><span className="tiny" style={{ opacity: 0.7 }}>{t('fsp.other')}</span><div lang={st.lang ?? 'de'} dir="ltr" style={{ fontWeight: 600 }}>{step.other.de}</div>{show && <div className="small muted" dir="auto">{step.other[g]}</div>}</div></div>
          {step.phase && <Badge tone="blue">{step.phase.de}</Badge>}<p className="small mt-s" dir="auto"><strong>{t('fsp.task')}:</strong> {step.prompt[g]}</p>
          <div className="col" style={{ gap: '.4rem' }}>
            {step.options.map((o) => {
              const mine = chosen[cur] === o.id
              const best = fb?.best_option === o.id
              return (
                <button key={o.id} type="button" className={`btn ${mine ? 'primary' : ''}`} disabled={busy || !!chosen[cur]} onClick={() => void pick(o)}
                  style={{ justifyContent: 'flex-start', textAlign: 'start', whiteSpace: 'normal', height: 'auto', paddingBlock: '.55rem', outline: best ? '2px solid var(--ok)' : undefined }}>
                  <span><span lang={st.lang ?? 'de'} dir="ltr" style={{ display: 'block' }}>{o.de}</span>{show && <span className="small" style={{ display: 'block', opacity: 0.75 }} dir="auto">{o.gloss[g]}</span>}</span>
                </button>
              )
            })}
          </div>
          {fb && (
            <div className="mt" role="note">
              <Badge tone={TONE[fb.score as 0 | 1 | 2]}>{fb.score}/2</Badge>
              {fb.score < 2 && <p className="small" dir="auto" style={{ margin: '.4rem 0', color: 'var(--bad)' }}>{fb.why[g]}</p>}
              {fb.score < 2 && <p className="small" style={{ margin: '.2rem 0', color: 'var(--ok)' }}><strong>{t('fsp.bestSentence')}:</strong> <span lang={st.lang ?? 'de'} dir="ltr" style={{ display: 'block' }}>{fb.best_de}</span><span className="muted" dir="auto" style={{ display: 'block' }}>{fb.best_gloss[g]}</span></p>}
              <div className="row end"><button className="btn primary" onClick={next} disabled={busy}>{last ? t('fsp.finish') : t('fsp.next')}</button></div>
            </div>
          )}
          {!coach && chosen[cur] && !res && busy && <Loading />}
        </div>
      </div>
    </>
  )
}

export default function Fsp() {
  const t = useT()
  const { lang } = useUi()
  const g = lang === 'ar' ? 'ar' : 'en'
  const { has } = useAuth()
  const list = useAsync(() => api.get<{ items: StationItem[] }>('/fsp/stations'), [])
  const [run, setRun] = useState<{ attempt_id: string; station: Station } | null>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const start = async (id: string) => {
    setBusy(id); setErr('')
    try { setRun(await api.post<{ attempt_id: string; station: Station }>(`/fsp/stations/${id}/start`)) } catch (e) { setErr(errorMessage(e)) } finally { setBusy('') }
  }
  if (run) return <Run first={run} onExit={() => { setRun(null); list.reload() }} />
  if (list.loading) return <Loading />
  return (
    <>
      <PageHeader title={t('fsp.title')} sub={t('fsp.sub')} />
      {list.data?.items.some((s) => s.review?.status !== 'reviewed') && <Alert tone="warn">{t('fsp.draft')}</Alert>}
      {err && <Alert tone="error">{err}</Alert>}
      <div className="grid g2 mt">
        {list.data?.items.map((s) => (
          <div className="card" key={s.id}>
            <div className="row between"><h3 style={{ margin: 0 }} lang={s.lang ?? 'de'} dir="ltr">{s.title.de}</h3>{s.best_score != null && <Badge tone="ok">{pct(s.best_score)}</Badge>}</div>
            <p className="small muted" dir="auto" style={{ margin: '.3rem 0' }}>{s.title[g]}</p>
            <div className="row mt-s"><Badge tone="blue">{(s.lang ?? 'de').toUpperCase()}</Badge><Badge tone="brand">{s.free ? t('fsp.free') : t('fsp.locked')}</Badge><Badge><Icon name="clock" size={11} /> {t('fsp.min', { n: s.minutes })}</Badge><Badge>{t('fsp.steps', { n: s.steps })}</Badge>{s.review?.status === 'reviewed' && <Badge tone="ok">{t('fsp.reviewed')}</Badge>}</div>
            {s.locked && !has('fsp')
              ? <Link className="btn primary mt" to="/subscription"><Icon name="lock" size={15} /> {t('fsp.unlock')}</Link>
              : <button className="btn primary mt" onClick={() => void start(s.id)} disabled={!!busy}>{t('fsp.start')}</button>}
          </div>
        ))}
      </div>
    </>
  )
}
