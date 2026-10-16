import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import { Alert, Badge, Empty, Loading, Tabs, useAsync, useToast } from '../components/ui'

// The queue of question reports for physician editors and administrators. English only (an internal tool).

interface Item {
  id: string; kind: string; message: string; status: string; created_at: string; reviewer_note: string; open_for_question: number
  question: { id: string; stem: string; options: { key: string; text: string }[]; correct_key: string; explanation: string; topic: string; origin: string } | null
}
type Filter = 'open' | 'accepted' | 'fixed' | 'rejected'
const KIND: Record<string, string> = { wrong_answer: 'Wrong answer', unclear: 'Unclear', outdated: 'Out of date', typo: 'Typo', other: 'Other' }

export function ReportsTab() {
  const toast = useToast()
  const [status, setStatus] = useState<Filter>('open')
  const [notes, setNotes] = useState<Record<string, string>>({})
  const { data, loading, error, reload } = useAsync(() => api.get<{ items: Item[]; open: number }>('/admin/question-reports', { status }), [status])
  const resolve = async (id: string, to: 'accepted' | 'rejected' | 'fixed') => {
    try { await api.patch(`/admin/question-reports/${id}`, { status: to, note: notes[id] ?? '' }); reload() } catch (e) { toast(errorMessage(e)) }
  }
  return (
    <div className="col">
      <p className="small muted" style={{ margin: 0, maxWidth: 680 }}>Learners report a question that is wrong, unclear, out of date or misspelt. Accept a report that is right (an administrator corrects the question in the content console), reject one that is not, or mark it fixed. Your note is kept with the report.</p>
      <Tabs tabs={[{ id: 'open', label: `Open${data && status === 'open' ? ` (${data.open})` : ''}` }, { id: 'accepted', label: 'Accepted' }, { id: 'fixed', label: 'Fixed' }, { id: 'rejected', label: 'Rejected' }]} value={status} onChange={(v) => setStatus(v as Filter)} />
      {loading && !data ? <Loading /> : !data ? <Alert tone="error">{error}</Alert> : data.items.length === 0 ? <Empty>No reports here.</Empty> : data.items.map((r) => (
        <div className="card" key={r.id}>
          <div className="row between"><div className="row"><Badge tone="warn">{KIND[r.kind] ?? r.kind}</Badge>{r.open_for_question > 1 && <Badge tone="bad">{r.open_for_question} open reports on this question</Badge>}{r.question?.topic && <Badge>{r.question.topic}</Badge>}</div><span className="tiny muted">{new Date(r.created_at).toLocaleDateString()}</span></div>
          {r.message && <p dir="auto" style={{ margin: '.5rem 0' }}><strong>Learner:</strong> {r.message}</p>}
          {r.question && (
            <div className="card tight" style={{ background: 'var(--surface-2, transparent)' }}>
              <div dir="auto"><strong>{r.question.stem}</strong></div>
              <ol type="A" className="small" style={{ margin: '.3rem 0' }}>{r.question.options.map((o) => <li key={o.key} dir="auto" style={{ fontWeight: o.key === r.question!.correct_key ? 700 : 400, color: o.key === r.question!.correct_key ? 'var(--ok)' : undefined }}>{o.text}</li>)}</ol>
              {r.question.explanation && <div className="small muted" dir="auto">{r.question.explanation}</div>}
            </div>
          )}
          {r.status === 'open' ? (
            <div className="row mt" style={{ flexWrap: 'wrap' }}>
              <input className="input" style={{ maxWidth: 360 }} placeholder="Note (optional)" value={notes[r.id] ?? ''} onChange={(e) => setNotes((n) => ({ ...n, [r.id]: e.target.value }))} />
              <button className="btn sm primary" onClick={() => void resolve(r.id, 'accepted')}>Accept</button>
              <button className="btn sm" onClick={() => void resolve(r.id, 'fixed')}>Mark fixed</button>
              <button className="btn sm danger" onClick={() => void resolve(r.id, 'rejected')}>Reject</button>
            </div>
          ) : r.reviewer_note ? <p className="small muted" style={{ marginBottom: 0 }}>Note: {r.reviewer_note}</p> : null}
        </div>
      ))}
    </div>
  )
}
