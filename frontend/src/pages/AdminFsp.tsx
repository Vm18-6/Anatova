import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import { useAuth } from '../state/app'
import { Alert, Badge, Empty, Loading, Modal, useAsync, useToast } from '../components/ui'

// The administrator's tool for the German conversation stations: add, change, hide, mark as reviewed. English only (an internal tool).

interface Row { id: string; title: { de?: string; en?: string }; kind: string; free: boolean; steps: number; published: boolean; review: { status?: string; by?: string; on?: string }; origin: string; attempts: number }
interface Full extends Row { data: Record<string, unknown> }

const ID_HINT = 'lower-case letters, digits and dashes, 4-60 characters (for example anamnese-kopfschmerz)'

function Editor({ initial, isNew, onClose, onSaved }: { initial: Full; isNew: boolean; onClose: () => void; onSaved: () => void }) {
  const [id, setId] = useState(initial.id)
  const [text, setText] = useState(JSON.stringify(initial.data, null, 2))
  const [published, setPublished] = useState(initial.published)
  const [by, setBy] = useState(initial.review?.by ?? '')
  const [note, setNote] = useState('')
  const [issues, setIssues] = useState<string[]>([])
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const parse = (): Record<string, unknown> | null => {
    try { return JSON.parse(text) as Record<string, unknown> } catch (e) { setIssues([`The text is not valid JSON: ${(e as Error).message}`]); return null }
  }
  const check = async () => {
    setErr(''); const data = parse(); if (!data) return false
    const r = await api.post<{ issues: string[] }>('/admin/fsp/validate', { data })
    setIssues(r.issues)
    return r.issues.length === 0
  }
  const save = async (reviewed: boolean) => {
    setBusy(true); setErr('')
    try {
      const data = parse()
      if (!data || !(await check())) return
      if (reviewed && !by.trim()) { setErr('Write the name of the person who reviewed it.'); return }
      await api.put(`/admin/fsp/stations/${id}`, { data, published, ...(reviewed ? { review: { status: 'reviewed', by, note } } : {}) })
      onSaved()
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title={isNew ? 'New German station' : `Edit ${initial.id}`} onClose={onClose} wide>
      <div className="col" style={{ gap: '.7rem' }}>
        <label className="field">Station id{isNew ? '' : ' (fixed)'}<input className="input" value={id} readOnly={!isNew} onChange={(e) => setId(e.target.value.trim())} dir="ltr" /><span className="tiny muted">{ID_HINT}</span></label>
        <label className="row small" style={{ gap: '.5rem' }}><input type="checkbox" checked={published} onChange={(e) => setPublished(e.target.checked)} /> Published (learners can see it)</label>
        <label className="field">The script (JSON)<textarea className="input" dir="ltr" rows={22} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} style={{ fontFamily: 'ui-monospace, Consolas, monospace', fontSize: '.8rem' }} /></label>
        <p className="tiny muted" style={{ margin: 0 }}>Each step: <code>prompt</code>, <code>other</code> (the other person&apos;s line), <code>options</code> (3-4 German sentences; exactly one <code>score</code> 2; the others 1 or 0 with a <code>why</code> in English and Arabic; <code>gloss</code> in English and Arabic) and optionally <code>phase</code>. Make the weaker sentences as long and as polished as the best one, wrong in the way real candidates are wrong. An edit makes the station a draft again.</p>
        {issues.length > 0 && <Alert tone="error"><strong>{issues.length} problem(s):</strong><ul style={{ margin: '.3rem 0 0', paddingInlineStart: '1.1rem' }}>{issues.map((i) => <li key={i}>{i}</li>)}</ul></Alert>}
        {err && <Alert tone="error">{err}</Alert>}
        <div className="card tight"><strong className="small">Review</strong>
          <div className="row mt-s" style={{ flexWrap: 'wrap' }}>
            <input className="input" style={{ maxWidth: 280 }} placeholder="Reviewed by (name, role)" value={by} onChange={(e) => setBy(e.target.value)} />
            <input className="input" style={{ maxWidth: 280 }} placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          <p className="tiny muted" style={{ marginBottom: 0 }}>Mark a station as reviewed only when a German-speaking physician or teacher has read every sentence; learners then no longer see the draft notice for it.</p>
        </div>
        <div className="row end">
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn" disabled={busy} onClick={() => void check().then((ok) => ok && setErr(''))}>Check</button>
          <button className="btn" disabled={busy} onClick={() => void save(false)}>Save as draft</button>
          <button className="btn primary" disabled={busy} onClick={() => void save(true)}>Save and mark as reviewed</button>
        </div>
      </div>
    </Modal>
  )
}

export function FspTab() {
  const toast = useToast()
  const { user } = useAuth()
  const { data, loading, reload } = useAsync(() => api.get<{ items: Row[] }>('/admin/fsp/stations'), [])
  const [edit, setEdit] = useState<{ full: Full; isNew: boolean } | null>(null)
  const open = async (id: string) => { try { setEdit({ full: await api.get<Full>(`/admin/fsp/stations/${id}`), isNew: false }) } catch (e) { toast(errorMessage(e)) } }
  const copyOf = async (id: string) => {
    try {
      const src = await api.get<Full>(`/admin/fsp/stations/${id}`)
      const data = JSON.parse(JSON.stringify(src.data)) as Record<string, unknown>
      const title = (data.title ?? {}) as Record<string, string>
      data.title = { ...title, de: `${title.de ?? ''} (Kopie)` }
      setEdit({ full: { ...src, id: '', title: { de: `${title.de ?? ''} (Kopie)` }, published: false, review: {}, origin: 'admin', attempts: 0, data }, isNew: true })
    } catch (e) { toast(errorMessage(e)) }
  }
  const toggle = async (r: Row) => {
    try { const f = await api.get<Full>(`/admin/fsp/stations/${r.id}`); await api.put(`/admin/fsp/stations/${r.id}`, { data: f.data, published: !r.published }); reload() } catch (e) { toast(errorMessage(e)) }
  }
  if (loading && !data) return <Loading />
  return (
    <div className="col">
      <div className="row between">
        <p className="small muted" style={{ margin: 0, maxWidth: 640 }}>German conversation stations: the patient or colleague speaks, the learner chooses the best German sentence. Edit a script, hide it, or add a new one by copying an existing station. A hidden station is not shown to learners; only an administrator can delete one.</p>
        {data?.items.length ? <button className="btn primary" onClick={() => void copyOf(data.items[0].id)}>+ New station (copy of the first)</button> : null}
      </div>
      <div className="card table-wrap">{!data?.items.length ? <Empty /> : (
        <table className="tbl"><thead><tr><th>Station</th><th>Steps</th><th>Review</th><th>Attempts</th><th /></tr></thead><tbody>{data.items.map((s) => (
          <tr key={s.id}>
            <td dir="auto"><strong lang="de">{s.title.de}</strong><div className="tiny muted">{s.id} - {s.kind}{s.free ? ' - free preview' : ''} - {s.origin}</div></td>
            <td>{s.steps}</td>
            <td><Badge tone={s.review?.status === 'reviewed' ? 'ok' : 'warn'}>{s.review?.status === 'reviewed' ? `reviewed by ${s.review.by ?? ''}` : 'draft'}</Badge></td>
            <td>{s.attempts}</td>
            <td style={{ textAlign: 'end', whiteSpace: 'nowrap' }}>
              <button className="btn sm" onClick={() => void toggle(s)}>{s.published ? 'Hide' : 'Publish'}</button>{' '}
              <button className="btn sm" onClick={() => void copyOf(s.id)}>Copy</button>{' '}
              <button className="btn sm primary" onClick={() => void open(s.id)}>Edit</button>
              {user?.role === 'admin' && <>{' '}<button className="btn sm danger" onClick={() => { if (confirm(`Delete the station "${s.title.de ?? s.id}"?` + (s.attempts ? ` ${s.attempts} attempt(s) keep their numbers.` : ''))) void api.del(`/admin/fsp/stations/${s.id}`).then(reload).catch((e: unknown) => toast(errorMessage(e))) }}>Delete</button></>}
            </td>
          </tr>))}</tbody></table>
      )}</div>
      {edit && <Editor initial={edit.full} isNew={edit.isNew} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload() }} />}
    </div>
  )
}
