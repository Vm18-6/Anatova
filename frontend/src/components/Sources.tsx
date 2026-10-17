import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import type { Source } from '../api/types'
import type { Key } from '../i18n/dictionary'
import { safeHref } from '../lib/safeUrl'
import { useT } from '../state/app'
import { Alert, Badge, Icon } from './ui'

const EV_TYPES = ['guideline', 'systematic_review', 'meta_analysis', 'rct', 'clinical_trial', 'drug_label', 'observational', 'review', 'textbook', 'educational', 'case_report', 'opinion', 'other']
const LANG_LABEL: Record<string, string> = { en: 'English', de: 'Deutsch', ru: 'Русский', ar: 'العربية' }

interface Chain {
  answer: { kind: string; id: string; sentences: string[] }
  citation: { id: string; marker: number; quote: string; relevance: number; cited_in_text: boolean; validated: boolean }
  passage: { chunk_id: string; ordinal: number; section: string; text: string } | null
  document: { id: string; title: string; filename: string; language: string; char_count: number; text_hash: string; ingested_at: string } | null
  source: (Source & { links: { original: string; pubmed: string; doi: string; pmc: string }; retrieved_at: string }) | null
}

/** Where a source card is shown, so the provenance chain (answer -> citation -> passage -> document -> source) can be resolved. */
export type ProvenanceRef = { messageId?: string; runId?: string }

function Provenance({ s, refx }: { s: Source; refx: ProvenanceRef }) {
  const t = useT()
  const [chain, setChain] = useState<Chain | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const load = async () => {
    setBusy(true); setErr('')
    try {
      const path = s.citation_id ? `/provenance/${s.citation_id}` : '/provenance'
      setChain(await api.get<Chain>(path, s.citation_id ? undefined : { marker: s.marker, message_id: refx.messageId, run_id: refx.runId }))
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  if (!chain) return <div className="mt-s">{err && <Alert tone="error">{err}</Alert>}<button className="btn sm" onClick={() => void load()} disabled={busy}>{busy ? t('common.loading') : t('src.provenance')}</button></div>
  const step = (label: string, body: React.ReactNode) => <li><strong>{label}</strong><div className="muted" dir="auto">{body}</div></li>
  return (
    <ol className="small mt-s" style={{ paddingInlineStart: '1.1rem' }} aria-label={t('src.provenance')}>
      {chain.answer.sentences.length > 0 && step(t('src.answerSentence'), chain.answer.sentences.join(' '))}
      {step(`[S${chain.citation.marker}]`, `${t('src.cited')}: ${chain.citation.cited_in_text ? t('common.yes') : t('common.no')} - relevance ${chain.citation.relevance}`)}
      {chain.passage && step(t('src.passage'), <>{chain.passage.section && <em>{chain.passage.section}: </em>}{chain.passage.text.slice(0, 600)}{chain.passage.text.length > 600 ? '...' : ''}</>)}
      {chain.document && step(t('src.document'), `${chain.document.title} (${chain.document.language}, ${chain.document.char_count} chars, sha256 ${chain.document.text_hash.slice(0, 12)}...)`)}
      {chain.source && step(t('src.original'), <>{[chain.source.links.pubmed && <a key="p" href={safeHref(chain.source.links.pubmed)} target="_blank" rel="noopener noreferrer">PubMed</a>, chain.source.links.doi && <a key="d" href={safeHref(chain.source.links.doi)} target="_blank" rel="noopener noreferrer">DOI</a>, chain.source.links.pmc && <a key="c" href={safeHref(chain.source.links.pmc)} target="_blank" rel="noopener noreferrer">PMC</a>, chain.source.links.original && <a key="o" href={safeHref(chain.source.links.original)} target="_blank" rel="noopener noreferrer">{chain.source.links.original}</a>].filter(Boolean).reduce<React.ReactNode[]>((a, x, i) => (i ? [...a, ' | ', x] : [x]), [])} - {t('src.retrieved')} {chain.source.retrieved_at.slice(0, 10)}</>)}
    </ol>
  )
}

export function SourceCard({ s, open: initial = false, id, prov }: { s: Source; open?: boolean; id?: string; prov?: ProvenanceRef }) {
  const t = useT()
  const [open, setOpen] = useState(initial)
  const ext = safeHref(s.url) || (s.doi ? `https://doi.org/${encodeURIComponent(s.doi).replace(/%2F/g, '/')}` : '')
  return (
    <article className="source" id={id}>
      <div className="row between" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}>
        <h4 className="grow" dir="auto">{s.marker ? <span className="cite" style={{ cursor: 'default' }}>{s.marker}</span> : null} {s.title}</h4>
        <button className="btn sm ghost" onClick={() => setOpen((v) => !v)} aria-expanded={open}>{open ? '-' : '+'}</button>
      </div>
      <div className="meta">
        <Badge tone={s.source_type === 'guideline' ? 'ok' : 'blue'}>{s.evidence_type && EV_TYPES.includes(s.evidence_type) ? t(`ev.${s.evidence_type}` as Key) : s.evidence_label}</Badge>
        <Badge><span className={`tier tier-${s.authority_tier}`}>T{s.authority_tier}</span></Badge>
        {s.language && s.language !== 'en' && <Badge tone="brand">{LANG_LABEL[s.language] ?? s.language}</Badge>}
        {s.published_date && <Badge>{s.published_date}</Badge>}
        {s.cited === true && <Badge tone="brand">{t('src.cited')}</Badge>}
        {s.cited === false && <Badge>{t('src.notCited')}</Badge>}
        {s.origin === 'seed' && <Badge tone="warn">{t('src.educational')}</Badge>}
      </div>
      <div className="small muted" dir="auto">{[s.authors?.slice(0, 3).join(', '), s.journal || s.publisher].filter(Boolean).join(' - ')}</div>
      {open && (
        <div className="mt-s small">
          <div className="muted">{t(`tier.${s.authority_tier}` as Key)}</div>
          <div className="tiny muted mt-s">
            {[s.source_kind && s.source_kind !== 'other' && `${t('src.kind')}: ${s.source_kind.replace('_', ' ')}`, s.language && `${t('src.language')}: ${LANG_LABEL[s.language] ?? s.language}`, s.country, s.updated_date && `${t('src.updated')}: ${s.updated_date}`, s.retrieved_at && `${t('src.retrieved')}: ${s.retrieved_at.slice(0, 10)}`].filter(Boolean).join(' - ')}
          </div>
          <div className="row mt-s">
            {s.pmid && <a className="btn sm" href={`https://pubmed.ncbi.nlm.nih.gov/${s.pmid}/`} target="_blank" rel="noopener noreferrer">PMID {s.pmid}</a>}
            {s.doi && <a className="btn sm" href={`https://doi.org/${s.doi}`} target="_blank" rel="noopener noreferrer">DOI {s.doi}</a>}
            {ext && !s.pmid && <a className="btn sm" href={ext} target="_blank" rel="noopener noreferrer"><Icon name="link" size={14} /> {t('src.open')}</a>}
          </div>
          {(s.snippets?.length || s.quote) ? <blockquote dir="auto">{(s.snippets ?? [s.quote]).filter(Boolean).slice(0, 2).join(' ... ')}</blockquote> : null}
          {prov && s.marker !== undefined && (prov.messageId || prov.runId || s.citation_id) && <Provenance s={s} refx={prov} />}
        </div>
      )}
    </article>
  )
}

export function SourceList({ sources, prefix = 'src', prov }: { sources: Source[]; prefix?: string; prov?: ProvenanceRef }) {
  return <div className="sources-panel">{sources.map((s) => <SourceCard key={s.id} s={s} id={`${prefix}-${s.marker ?? s.id}`} prov={prov} />)}</div>
}

export function scrollToSource(prefix: string, marker: number) {
  const el = document.getElementById(`${prefix}-${marker}`)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.classList.add('flash')
  setTimeout(() => el.classList.remove('flash'), 1600)
}
