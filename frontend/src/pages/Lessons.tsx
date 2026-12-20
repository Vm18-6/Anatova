import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { Alert, Badge, Bar, ContentNote, Icon, Loading, PageHeader, useAsync } from '../components/ui'
import { safeHref } from '../lib/safeUrl'
import { useAuth, useT, useTr, useUi } from '../state/app'

interface Claim { text: string; quote: string; source_id?: string; class?: string }
interface Option { key: string; text: string }
interface Check { id: string; stem: string; options: Option[]; claim: string }
interface AlgNode { q?: string; options?: { label: string; next: string }[]; result?: string; claim?: string }
interface Figure { image_url: string; alt: string; caption: string; credit: string; license: string; license_url: string; page_url: string }
interface Step { figure?: Figure; id: string; title: string; kind: 'text' | 'algorithm'; body: string[]; cite: string[]; checks: Check[]; algorithm?: { start: string; nodes: Record<string, AlgNode> } }
interface Source { title: string; url: string; registry?: string; year?: number; language?: string; section?: string }
interface Lesson { slug: string; title: string; summary: string; minutes: number; curated_languages?: string[]; source: Source; sources?: Record<string, Source>; claims: Record<string, Claim>; steps: Step[] }
interface Summary { slug: string; title: string; summary: string; specialty: string; minutes: number; steps: number; checks: number; source: Source; curated_languages?: string[] }
interface Verdict { check_id: string; correct: boolean; correct_key: string; explanation: string; claim: string }

/** "ЕОК IIaB (УУР A , УДД 2)" -> "ESC IIa-B": the European class and level the Russian recommendation carries, with the national grades in the tooltip. */
function classBadge(label?: string) {
  const m = label?.match(/ЕОК\s*(I{1,3}[ab]?)([ABC])\s*\(\s*УУР\s*([ABC])\s*,\s*УДД\s*(\d)\s*\)/)
  return m ? { text: `ESC ${m[1]}-${m[2]}`, title: label! } : label ? { text: label, title: label } : null
}

/** An illustration is only ever shown with its author, its licence and the page it came from (Wikimedia Commons, free licences). */
function FigureView({ fig }: { fig: Figure }) {
  return (
    <figure className="lesson-figure card">
      <img src={fig.image_url} alt={fig.alt} loading="lazy" referrerPolicy="no-referrer" />
      <figcaption className="small">
        <span>{fig.caption}</span>
        <span className="tiny muted" dir="ltr"> {fig.credit} · <a href={safeHref(fig.license_url)} target="_blank" rel="noreferrer noopener">{fig.license}</a> · <a href={safeHref(fig.page_url)} target="_blank" rel="noreferrer noopener">Wikimedia Commons</a></span>
      </figcaption>
    </figure>
  )
}

function LessonSourceList({ lesson }: { lesson: Lesson }) {
  const t = useT()
  const cited = Object.values(lesson.claims).map(claim => lesson.sources?.[claim.source_id ?? ''] ?? lesson.source)
  const documents: Source[] = []
  // Different chapters or verified copies may have the same title. The overview names
  // each guideline once; each claim still links to the particular chapter or copy used.
  for (const source of cited.length ? cited : [lesson.source]) {
    if (!documents.some(x => x.title === source.title || x.url === source.url)) documents.push(source)
  }
  return (
    <p className="small muted" dir="auto">
      {t(documents.length === 1 ? 'lesson.basedOn' : 'lesson.sources')} {documents.map((source, index) => (
        <span key={source.url}>{index > 0 && ' · '}<a href={safeHref(source.url)} target="_blank" rel="noreferrer noopener">{source.title}</a></span>
      ))}
    </p>
  )
}

function ClaimCard({ claim, source }: { claim: Claim; source: Source }) {
  const t = useT()
  const cls = classBadge(claim.class)
  return (
    <div className="claim card">
      <p style={{ margin: 0 }}>{claim.text}</p>
      <details className="claim-source">
        <summary>{t('lesson.official')}{cls && <> <Badge tone="blue"><span title={cls.title}>{cls.text}</span></Badge></>}</summary>
        <blockquote lang={source.language ?? "ru"} dir="ltr">{claim.quote}</blockquote>
        {source.section && <p className="tiny muted" dir="auto" style={{ margin: 0 }}>{source.section}</p>}
        <p className="tiny muted" style={{ margin: 0 }}>{t('lesson.officialHint')} <a href={safeHref(source.url)} target="_blank" rel="noreferrer noopener">{t("lesson.openSource")}: {source.title} <Icon name="link" size={12} /></a></p>
      </details>
    </div>
  )
}

function Algorithm({ alg, claims, source, sources }: { alg: NonNullable<Step['algorithm']>; claims: Record<string, Claim>; source: Source; sources?: Record<string, Source> }) {
  const t = useT()
  const [path, setPath] = useState<{ node: string; label: string }[]>([])
  const current = path.length ? path[path.length - 1].node : alg.start
  const node = alg.nodes[current]
  return (
    <div className="algo card col" aria-live="polite">
      <strong>{t('lesson.algorithm')}</strong>
      {path.map((p, i) => <p key={i} className="small muted" style={{ margin: 0 }}>{alg.nodes[i === 0 ? alg.start : path[i - 1].node].q} <Badge>{p.label}</Badge></p>)}
      {node.q && <>
        <p style={{ margin: 0, fontWeight: 600 }}>{node.q}</p>
        <div className="row">{node.options?.map((o) => <button key={o.label} className="btn" onClick={() => setPath([...path, { node: o.next, label: o.label }])}>{o.label}</button>)}</div>
      </>}
      {node.result && <>
        <Alert tone="ok">{node.result}</Alert>
        {node.claim && claims[node.claim] && <ClaimCard claim={claims[node.claim]} source={sources?.[claims[node.claim].source_id ?? ""] ?? source} />}
      </>}
      {path.length > 0 && <div><button className="btn sm ghost" onClick={() => setPath([])}>{t('lesson.restartTree')}</button></div>}
    </div>
  )
}

function CheckBox({ slug, check, claims, source, sources, verdict, onVerdict }: { slug: string; check: Check; claims: Record<string, Claim>; source: Source; sources?: Record<string, Source>; verdict?: { choice: string; v: Verdict }; onVerdict: (id: string, choice: string, v: Verdict) => void }) {
  const t = useT()
  const [err, setErr] = useState('')
  const pick = async (choice: string) => {
    if (verdict) return
    setErr('')
    try { onVerdict(check.id, choice, await api.post<Verdict>(`/lessons/${slug}/check`, { check_id: check.id, choice })) } catch (e) { setErr(errorMessage(e)) }
  }
  return (
    <fieldset className="check card col">
      <legend className="small muted">{t('lesson.check')}</legend>
      <p style={{ margin: 0, fontWeight: 600 }}>{check.stem}</p>
      {err && <Alert tone="error">{err}</Alert>}
      <div className="col" style={{ gap: '.4rem' }}>
        {check.options.map((o) => {
          const state = !verdict ? '' : o.key === verdict.v.correct_key ? 'right' : o.key === verdict.choice ? 'wrong' : ''
          return <button key={o.key} type="button" className={`choice ${state}`} disabled={!!verdict} aria-pressed={verdict?.choice === o.key} onClick={() => void pick(o.key)}><span className="choice-key">{o.key}</span> {o.text}</button>
        })}
      </div>
      {verdict && <>
        <Alert tone={verdict.v.correct ? 'ok' : 'warn'}><strong>{verdict.v.correct ? t('lesson.correct') : t('lesson.wrong')}</strong> {verdict.v.explanation}</Alert>
        {claims[verdict.v.claim] && <ClaimCard claim={claims[verdict.v.claim]} source={sources?.[claims[verdict.v.claim].source_id ?? ""] ?? source} />}
      </>}
    </fieldset>
  )
}

function LessonTranslationNote({ curated }: { curated: boolean }) {
  const { lang, t } = useUi()
  if (lang === 'en') return null
  return curated ? <p className="tiny muted" role="note">{t('lesson.curatedTranslation')}</p> : <ContentNote />
}

function LessonView() {
  const t = useT()
  const nav = useNavigate()
  const { slug = '' } = useParams()
  const { lang } = useUi()
  const { data, loading, error } = useAsync(() => api.get<Lesson>(`/lessons/${slug}`), [slug, lang])
  const [i, setI] = useState(0)
  const [answers, setAnswers] = useState<Record<string, { choice: string; v: Verdict }>>({})
  const stepHeading = useRef<HTMLHeadingElement>(null)
  const moveFocus = useRef(false)
  const go = (index: number) => { moveFocus.current = true; setI(index) }
  useEffect(() => {
    if (!moveFocus.current || !stepHeading.current) return
    moveFocus.current = false
    stepHeading.current.focus({ preventScroll: true })
    stepHeading.current.scrollIntoView?.({ block: 'start' })
  }, [i, data])
  if (loading) return <Loading />
  if (error || !data) return <Alert tone="error">{error ?? t('err.notFound')}</Alert>
  const lesson = data
  const total = lesson.steps.reduce((n, s) => n + s.checks.length, 0)
  const right = Object.values(answers).filter((a) => a.v.correct).length
  const done = i >= lesson.steps.length
  const step = lesson.steps[Math.min(i, lesson.steps.length - 1)]
  const record = (id: string, choice: string, v: Verdict) => setAnswers((a) => ({ ...a, [id]: { choice, v } }))
  return (
    <>
      <PageHeader title={lesson.title} sub={lesson.summary} actions={<button className="btn" onClick={() => nav('/lessons')}>{t('common.back')}</button>} />
      <Alert tone="warn">{t('lesson.notice')}</Alert>
      <LessonTranslationNote curated={lesson.curated_languages?.includes(lang) ?? false} />
      <LessonSourceList lesson={lesson} />
      <div className="row between"><span className="small muted">{done ? t('lesson.finish') : t('lesson.stepOf', { n: i + 1, total: lesson.steps.length })}</span><span className="small muted">{t('lesson.score', { a: right, b: total })}</span></div>
      <Bar value={(done ? lesson.steps.length : i) / lesson.steps.length} />
      {!done && (
        <section className="col mt" key={step.id} aria-labelledby="step-h">
          <h2 id="step-h" ref={stepHeading} tabIndex={-1} style={{ scrollMarginTop: 88 }}>{step.title}</h2>
          {step.body.map((p) => <p key={p} style={{ margin: 0 }}>{p}</p>)}
          {step.figure && <FigureView fig={step.figure} />}
          {step.kind === 'algorithm' && step.algorithm && <Algorithm alg={step.algorithm} claims={lesson.claims} source={lesson.source} sources={lesson.sources} />}
          <div className="col">{step.cite.map((c) => lesson.claims[c] && <ClaimCard key={c} claim={lesson.claims[c]} source={lesson.sources?.[lesson.claims[c].source_id ?? ""] ?? lesson.source} />)}</div>
          {step.checks.map((c) => <CheckBox key={c.id} slug={lesson.slug} check={c} claims={lesson.claims} source={lesson.source} sources={lesson.sources} verdict={answers[c.id]} onVerdict={record} />)}
          <div className="row between">
            <button className="btn" disabled={i === 0} onClick={() => go(i - 1)}>{t('common.back')}</button>
            <button className="btn primary" onClick={() => go(i + 1)}>{i === lesson.steps.length - 1 ? t('lesson.finish') : t('common.next')}</button>
          </div>
        </section>
      )}
      {done && (
        <section className="card col mt">
          <h2 ref={stepHeading} tabIndex={-1} style={{ scrollMarginTop: 88 }}>{t('lesson.finish')}</h2>
          <p style={{ margin: 0 }}>{t('lesson.score', { a: right, b: total })}</p>
          <Bar value={total ? right / total : 0} tone={total && right / total < 0.6 ? 'warn' : ''} />
          <p className="small muted" style={{ margin: 0 }}>{t('lesson.finishHint')}</p>
          <div className="row"><button className="btn" onClick={() => { setAnswers({}); go(0) }}>{t('lesson.restart')}</button><Link className="btn primary" to="/lessons">{t('lesson.all')}</Link></div>
        </section>
      )}
    </>
  )
}

function List() {
  const t = useT()
  const tr = useTr()
  const { lang } = useUi()
  const { has } = useAuth()
  const canPractice = has('cases') || has('question_bank')
  const { data, loading, error } = useAsync(() => api.get<{ items: Summary[] }>('/lessons'), [lang])
  if (loading) return <Loading />
  const comingSoon = data?.items.length === 0
  return (
    <>
      <PageHeader actions={comingSoon && <Badge tone="brand">{t('lesson.comingSoon')}</Badge>} title={t('lesson.title')} sub={t('lesson.sub')} />
      {!!data?.items.length && <><Alert tone="warn">{t('lesson.notice')}</Alert><LessonTranslationNote curated={data.items.every((l) => l.curated_languages?.includes(lang))} /></>}
      {error && <Alert tone="error">{error}</Alert>}
      {comingSoon && (
        <section className="card col mt">
          <p style={{ margin: 0 }}>{t('lesson.none')}</p>
          <p className="muted" style={{ margin: 0 }}>{t('lesson.practiceInstead')}</p>
          <div className="row">
            {has('cases') && <Link className="btn primary" to="/cases">{t('nav.cases')}</Link>}
            {has('question_bank') && <Link className={has('cases') ? 'btn' : 'btn primary'} to="/mcq">{t('mcq.title')}</Link>}
            {!canPractice && <Link className="btn primary" to="/preview">{t('preview.try')}</Link>}
          </div>
        </section>
      )}
      {!!data?.items.length && (
        <div className="grid g2 mt">
          {data.items.map((l) => (
            <Link key={l.slug} to={`/lessons/${l.slug}`} className="card lesson-card col" style={{ textDecoration: 'none', color: 'inherit' }}>
              <div className="row"><Badge tone="brand">{tr(l.specialty.charAt(0).toUpperCase() + l.specialty.slice(1))}</Badge><Badge>{t('lesson.minutes', { n: l.minutes })}</Badge><Badge>{t('lesson.checks', { n: l.checks })}</Badge></div>
              <h3 style={{ margin: 0 }}>{l.title}</h3>
              <p className="muted small" style={{ margin: 0 }}>{l.summary}</p>
              <p className="tiny muted" lang="ru" style={{ margin: 0 }}>{l.source.title}</p>
            </Link>
          ))}
        </div>
      )}
    </>
  )
}

export default function Lessons() {
  const { slug } = useParams()
  return slug ? <LessonView key={slug} /> : <List />
}
