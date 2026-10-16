import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import { useT } from '../state/app'
import { Alert, Modal, useToast } from './ui'

const KINDS = ['wrong_answer', 'unclear', 'outdated', 'typo', 'other'] as const

/** "Report a problem" for a question: a small button and a dialog; the report goes to the physician editors. */
export function ReportQuestion({ id }: { id: string }) {
  const t = useT()
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [kind, setKind] = useState<(typeof KINDS)[number]>('wrong_answer')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const send = async () => {
    setBusy(true); setErr('')
    try { await api.post(`/questions/${id}/report`, { kind, message }); toast(t('report.thanks')); setOpen(false); setMessage('') } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <>
      <button type="button" className="btn sm ghost" onClick={() => setOpen(true)}>{t('report.button')}</button>
      {open && (
        <Modal title={t('report.title')} onClose={() => setOpen(false)}>
          <div className="col" style={{ gap: '.6rem' }}>
            {err && <Alert tone="error">{err}</Alert>}
            <label className="field">{t('report.kind')}<select className="input" value={kind} onChange={(e) => setKind(e.target.value as (typeof KINDS)[number])}>{KINDS.map((k) => <option key={k} value={k}>{t(`report.kind.${k}` as never)}</option>)}</select></label>
            <label className="field">{t('report.message')}<textarea className="input" rows={4} maxLength={500} value={message} onChange={(e) => setMessage(e.target.value)} dir="auto" /></label>
            <div className="row end"><button className="btn" onClick={() => setOpen(false)}>{t('common.cancel')}</button><button className="btn primary" disabled={busy} onClick={() => void send()}>{t('report.send')}</button></div>
          </div>
        </Modal>
      )}
    </>
  )
}
