import type { Question } from '../api/types'
import { Badge, Icon } from './ui'
import { safeHref } from '../lib/safeUrl'
import { useT } from '../state/app'
import { ReportQuestion } from './ReportQuestion'

export interface Feedback { correct: boolean; skipped?: boolean; correct_key: string; explanation: string; references?: Question['references'] }

export function QuestionCard({ q, selected, onSelect, feedback, locked, index, total }: {
  q: Question; selected: string | null; onSelect: (k: string) => void; feedback?: Feedback | null; locked?: boolean; index?: number; total?: number
}) {
  const t = useT()
  return (
    <div className="card">
      <div className="row between mb">
        <div className="row">{index !== undefined && <Badge tone="brand">{index + 1} / {total}</Badge>}<Badge>{t('common.difficulty')} {q.difficulty}/5</Badge>{q.origin === 'ai' && <Badge tone="blue">AI</Badge>}</div>
        {q.status && q.status !== 'approved' && <Badge tone="warn">{t(`mcq.status.${q.status}` as 'mcq.status.validated')}</Badge>}
      </div>
      <p className="q-stem" dir="auto">{q.stem}</p>
      <div className="col" role="radiogroup" aria-label={q.stem}>
        {q.options.map((o) => {
          const cls = feedback ? (o.key === feedback.correct_key ? 'right' : o.key === selected ? 'wrong' : '') : selected === o.key ? 'sel' : ''
          return (
            <button key={o.key} type="button" role="radio" aria-checked={selected === o.key} className={`q-option ${cls}`} disabled={locked || !!feedback} onClick={() => onSelect(o.key)}>
              <span className="q-key">{o.key}</span><span dir="auto">{o.text}</span>
              {feedback && o.key === feedback.correct_key && <span style={{ marginInlineStart: 'auto', color: 'var(--ok)' }}><Icon name="check" /></span>}
            </button>
          )
        })}
      </div>
      {feedback && (
        <div className={`alert mt ${feedback.skipped ? '' : feedback.correct ? 'ok' : 'error'}`}>
          <strong>{feedback.skipped ? t('mcq.skipped') : feedback.correct ? t('mcq.correct') : t('mcq.incorrect')}</strong>
          {feedback.explanation && <div className="mt-s" dir="auto" style={{ color: 'var(--text)' }}><strong>{t('mcq.explanation')}: </strong>{feedback.explanation}</div>}
          <div className="mt-s"><ReportQuestion id={q.id} /></div>
          <QuestionSources references={feedback.references} />
        </div>
      )}
    </div>
  )
}

export function QuestionSources({ references }: { references?: Question['references'] }) {
  const t = useT()
  const sources = (references ?? []).filter((r) => r && (r.title || safeHref(r.url) || r.pmid))
  if (!sources.length) return null
  return <div className="mt-s small" style={{ color: 'var(--text)' }}>
    <strong>{t(sources.length === 1 ? 'common.source' : 'common.sources')}</strong>
    <ul style={{ margin: '.2rem 0 0', paddingInlineStart: '1.1rem' }}>
      {sources.map((r, i) => <li key={i} dir="auto">{safeHref(r.url) ? <a href={safeHref(r.url)} target="_blank" rel="noopener noreferrer">{r.title || r.url}</a> : r.title}{r.section && <span className="muted"> ({r.section})</span>}{r.pmid && <span className="muted"> PMID {r.pmid}</span>}</li>)}
    </ul>
  </div>
}
