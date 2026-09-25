import { useState } from 'react'
import type { Source } from '../api/types'
import { useT } from '../state/app'
import { Badge, Icon } from './ui'

const TIER_LABEL: Record<number, string> = { 1: 'Tier 1 - official / government', 2: 'Tier 2 - peer-reviewed / society', 3: 'Tier 3 - recognised institution', 4: 'Tier 4 - general health info', 5: 'Tier 5 - unverified' }

export function SourceCard({ s, open: initial = false, id }: { s: Source; open?: boolean; id?: string }) {
  const t = useT()
  const [open, setOpen] = useState(initial)
  const ext = s.url || (s.doi ? `https://doi.org/${s.doi}` : '')
  return (
    <article className="source" id={id}>
      <div className="row between" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}>
        <h4 className="grow" dir="auto">{s.marker ? <span className="cite" style={{ cursor: 'default' }}>{s.marker}</span> : null} {s.title}</h4>
        <button className="btn sm ghost" onClick={() => setOpen((v) => !v)} aria-expanded={open}>{open ? '-' : '+'}</button>
      </div>
      <div className="meta">
        <Badge tone={s.source_type === 'guideline' ? 'ok' : 'blue'}>{s.evidence_label}</Badge>
        <Badge><span className={`tier tier-${s.authority_tier}`}>T{s.authority_tier}</span></Badge>
        {s.published_date && <Badge>{s.published_date}</Badge>}
        {s.cited === true && <Badge tone="brand">{t('src.cited')}</Badge>}
        {s.cited === false && <Badge>{t('src.notCited')}</Badge>}
        {s.origin === 'seed' && <Badge tone="warn">ANATOVA educational</Badge>}
      </div>
      <div className="small muted" dir="auto">{[s.authors?.slice(0, 3).join(', '), s.journal || s.publisher].filter(Boolean).join(' - ')}</div>
      {open && (
        <div className="mt-s small">
          <div className="muted">{TIER_LABEL[s.authority_tier]}</div>
          <div className="row mt-s">
            {s.pmid && <a className="btn sm" href={`https://pubmed.ncbi.nlm.nih.gov/${s.pmid}/`} target="_blank" rel="noopener noreferrer">PMID {s.pmid}</a>}
            {s.doi && <a className="btn sm" href={`https://doi.org/${s.doi}`} target="_blank" rel="noopener noreferrer">DOI {s.doi}</a>}
            {ext && !s.pmid && <a className="btn sm" href={ext} target="_blank" rel="noopener noreferrer"><Icon name="link" size={14} /> {t('src.open')}</a>}
          </div>
          {(s.snippets?.length || s.quote) ? <blockquote dir="auto">{(s.snippets ?? [s.quote]).filter(Boolean).slice(0, 2).join(' ... ')}</blockquote> : null}
        </div>
      )}
    </article>
  )
}

export function SourceList({ sources, prefix = 'src' }: { sources: Source[]; prefix?: string }) {
  return <div className="sources-panel">{sources.map((s) => <SourceCard key={s.id} s={s} id={`${prefix}-${s.marker ?? s.id}`} />)}</div>
}

export function scrollToSource(prefix: string, marker: number) {
  const el = document.getElementById(`${prefix}-${marker}`)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.classList.add('flash')
  setTimeout(() => el.classList.remove('flash'), 1600)
}
