import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ApiError, api, errorMessage, stream, type StreamEvent } from '../api/client'
import type { Conflict, ResearchResult, Source } from '../api/types'
import { Markdown } from '../components/Markdown'
import { SourceCard, SourceList, scrollToSource } from '../components/Sources'
import { Alert, Badge, Icon, PageHeader, Spinner, pct, useToast } from '../components/ui'
import { useAuth, useT } from '../state/app'
import type { Key } from '../i18n/dictionary'

interface HistoryItem { id: string; query: string; mode: string; run_id: string }

function ConflictCard({ c }: { c: Conflict }) {
  return (
    <div className="card flat" style={{ borderColor: 'var(--warn)' }}>
      <h4 style={{ margin: 0 }}><Icon name="alert" size={16} /> {c.topic}</h4>
      <p className="small muted" dir="auto">{c.explanation}</p>
      <table className="tbl"><tbody>{c.positions.map((p) => (
        <tr key={p.marker}><td style={{ width: 40 }}><span className="cite" style={{ cursor: 'default' }}>{p.marker}</span></td><td dir="auto"><strong>{p.publisher || p.title}</strong> <span className="muted small">{p.published_date}</span><div>{p.stance}</div></td></tr>
      ))}</tbody></table>
    </div>
  )
}

export function EvidenceView({ r, showPipeline }: { r: ResearchResult; showPipeline?: boolean }) {
  const t = useT()
  const { user } = useAuth()  // the name of the model is for administrators; a learner sees no model name and never the word "none"
  const [tab, setTab] = useState<'all' | 'guidelines' | 'papers' | 'other'>('all')
  const list: Source[] = tab === 'all' ? r.sources : r.groups[tab]
  const cit = r.diagnostics?.citation
  return (
    <div className="col">
      {r.diagnostics?.degraded && <Alert tone="warn">{t('chat.degraded')}</Alert>}
      {!r.source_verified && <Alert tone="warn">{t('chat.unverified')}</Alert>}
      <div className="card">
        <div className="row between"><h3 style={{ margin: 0 }}>{t('search.summary')}</h3><div className="row">{user?.role === 'admin' && r.provider !== 'none' && <Badge tone="brand">{r.model || r.provider}</Badge>}{cit?.citation_coverage != null && <Badge>{t('search.coverage', { n: pct(cit.citation_coverage) })}</Badge>}</div></div>
        <div className="mt-s"><Markdown text={r.answer} onCite={(n) => scrollToSource('rs', n)} /></div>
        {(cit?.invalid_markers_removed?.length || cit?.unverified_identifiers_removed?.length) ? <p className="tiny muted mt-s"><Icon name="shield" size={12} /> {t('search.removed', { n: (cit.invalid_markers_removed?.length ?? 0) + (cit.unverified_identifiers_removed?.length ?? 0) })}</p> : null}
      </div>
      {r.conflicts.length > 0 ? <div className="col"><h3 style={{ margin: 0 }}>{t('research.conflicts')}</h3>{r.conflicts.map((c, i) => <ConflictCard key={i} c={c} />)}</div> : r.sources.length > 1 && <p className="small muted" style={{ margin: 0 }}><Icon name="check" size={14} /> {t('research.noConflicts')}</p>}
      {r.evidence.length > 0 && (
        <div className="card"><h3>{t('research.evidence')}</h3>
          <div className="col" style={{ gap: '.6rem' }}>{r.evidence.slice(0, 8).map((e, i) => (
            <div key={i} className="row" style={{ flexWrap: 'nowrap', alignItems: 'flex-start' }}><button className="cite" onClick={() => scrollToSource('rs', e.marker)}>{e.marker}</button><div className="grow small" dir="auto">{e.quote}<div className="tiny muted">{e.evidence_label} {e.published_date && `- ${e.published_date}`}</div></div></div>
          ))}</div>
        </div>
      )}
      <div>
        <div className="row between mb"><h3 style={{ margin: 0 }}>{t('common.sources')} ({r.sources.length})</h3>
          <div className="row">{(['all', 'guidelines', 'papers', 'other'] as const).map((k) => <button key={k} className={`btn sm ${tab === k ? 'primary' : ''}`} onClick={() => setTab(k)}>{k === 'all' ? t('common.all') : t(`search.${k}` as Key)} {k === 'all' ? '' : `(${r.groups[k].length})`}</button>)}</div></div>
        {list.length === 0 ? <p className="muted">{t('search.noResults')}</p> : tab === 'all' ? <SourceList sources={list} prefix="rs" prov={{ runId: r.id }} /> : <div className="sources-panel">{list.map((s) => <SourceCard key={s.id} s={s} id={`rs-${s.marker}`} prov={{ runId: r.id }} />)}</div>}
      </div>
      {showPipeline && (
        <div className="card"><h3>{t('research.pipeline')}</h3>
          <table className="tbl"><tbody>
            <tr><td>{t('search.pipeline.analysis')}</td><td className="muted small">{r.plan.analyzer ?? 'heuristic'} {r.plan.english_query && `- "${r.plan.english_query}"`}</td></tr>
            {r.plan.variants && r.plan.variants.length > 0 && <tr><td>{t('research.variants')}</td><td className="small">{r.plan.variants.map((v, i) => <div key={i} dir="auto"><Badge tone={v.purpose === 'original' ? 'brand' : ''}>{v.lang.toUpperCase()}</Badge> {v.text} {v.purpose === 'expansion' && <span className="tiny muted">({t('research.expanded')})</span>}</div>)}</td></tr>}
            {Object.entries(r.diagnostics.timings ?? {}).map(([k, v]) => <tr key={k}><td>{k}</td><td className="muted small">{t('common.ms', { n: v })}</td></tr>)}
            {r.diagnostics.retrieval && <tr><td>{t('search.pipeline.retrieval')}</td><td className="muted small">{JSON.stringify(r.diagnostics.retrieval)}</td></tr>}
          </tbody></table>
        </div>
      )}
    </div>
  )
}

function useEvidencePage(mode: 'search' | 'research') {
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const [live, setLive] = useState(true)
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState<Key | ''>('')
  const [result, setResult] = useState<ResearchResult | null>(null)
  const [err, setErr] = useState<ApiError | string | null>(null)
  const [history, setHistory] = useState<HistoryItem[]>([])
  const abort = useRef<AbortController | null>(null)

  const loadHistory = () => api.get<{ items: HistoryItem[] }>('/research/history', { limit: 12 }).then((r) => setHistory(r.items.filter((x) => x.mode === mode))).catch(() => undefined)
  useEffect(() => { void loadHistory() }, [])  // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (query: string) => {
    if (query.trim().length < 3) return
    setBusy(true); setErr(null); setResult(null); setStage('stage.analyzing'); setParams({ q: query })
    abort.current = new AbortController()
    try {
      await stream(`/${mode}/stream`, { query, live }, (e: StreamEvent) => {
        if (e.type === 'status') setStage(`stage.${e.stage as string}` as Key)
        if (e.type === 'error') setErr(new ApiError(429, e.error))
        if (e.type === 'done') setResult(e.result as ResearchResult)
      }, abort.current.signal)
      void loadHistory()
    } catch (x) { if (!(x instanceof DOMException)) setErr(x instanceof ApiError ? x : errorMessage(x)) } finally { setBusy(false); setStage('') }
  }
  const open = async (id: string) => { setBusy(true); try { setResult(await api.get<ResearchResult>(`/research/${id}`)) } finally { setBusy(false) } }
  useEffect(() => { const initial = params.get('q'); if (initial) void run(initial) }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  return { q, setQ, live, setLive, busy, stage, result, err, history, run, open, stop: () => abort.current?.abort() }
}

function EvidencePage({ mode }: { mode: 'search' | 'research' }) {
  const t = useT()
  const toast = useToast()
  const s = useEvidencePage(mode)
  const submit = (e: FormEvent) => { e.preventDefault(); void s.run(s.q) }
  return (
    <>
      <PageHeader title={t(mode === 'search' ? 'search.title' : 'research.title')} />
      <form className="card mb" onSubmit={submit}>
        <div className="row" style={{ flexWrap: 'nowrap' }}>
          <input className="input" dir="auto" value={s.q} onChange={(e) => s.setQ(e.target.value)} maxLength={2000} placeholder={t(mode === 'search' ? 'search.placeholder' : 'research.placeholder')} aria-label={t('common.search')} />
          {s.busy ? <button type="button" className="btn" onClick={s.stop}>{t('chat.stop')}</button> : <button className="btn primary" disabled={s.q.trim().length < 3}><Icon name="search" size={16} /> {t('common.search')}</button>}
        </div>
        <label className="row small mt-s"><input type="checkbox" checked={s.live} onChange={(e) => s.setLive(e.target.checked)} /> {t('search.live')}</label>
      </form>
      {s.busy && <div className="card stage mb"><Spinner /> {s.stage ? t(s.stage as Key) : t('common.loading')}</div>}
      {s.err && <Alert tone="error">{errorMessage(s.err)}</Alert>}
      <div className="grid" style={{ gridTemplateColumns: 'minmax(0,1fr) 260px', alignItems: 'start' }}>
        <div>{s.result && <EvidenceView r={s.result} showPipeline={mode === 'research'} />}{!s.result && !s.busy && !s.err && <div className="empty card">{mode === 'search' ? t('search.emptyHint') : t('research.emptyHint')}</div>}</div>
        <aside className="card tight"><h3 style={{ fontSize: '.95rem' }}>{t('search.history')}</h3>
          {s.history.length === 0 ? <p className="muted small">{t('common.empty')}</p> : <div className="col" style={{ gap: '.25rem' }}>{s.history.map((h) => <button key={h.id} className="btn sm ghost" style={{ justifyContent: 'flex-start', textAlign: 'start' }} onClick={() => { s.setQ(h.query); void s.open(h.run_id) }} dir="auto">{h.query.slice(0, 60)}</button>)}</div>}
          {s.result && <button className="btn sm mt" onClick={() => { void navigator.clipboard.writeText(s.result!.answer); toast(t('common.copied')) }}><Icon name="copy" size={14} /> {t('common.copy')}</button>}
        </aside>
      </div>
    </>
  )
}
export const SearchPage = () => <EvidencePage mode="search" />
export const ResearchPage = () => <EvidencePage mode="research" />
