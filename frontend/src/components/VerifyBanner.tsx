import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import { usePublicConfig } from '../api/usePublicConfig'
import { useAuth, useT } from '../state/app'
import { Alert } from './ui'

/** Reminder above every page while the account's e-mail address is unconfirmed (only when the server can send e-mail). */
export function VerifyBanner() {
  const t = useT()
  const { user } = useAuth()
  const cfg = usePublicConfig()
  const [state, setState] = useState<'idle' | 'busy' | 'sent'>('idle')
  const [err, setErr] = useState('')
  if (!user || user.auth.email_verified || user.role === 'admin' || !cfg?.email_enabled) return null
  const resend = async () => {
    setState('busy'); setErr('')
    try { await api.post('/auth/resend-verification'); setState('sent') } catch (e) { setErr(errorMessage(e)); setState('idle') }
  }
  return (
    <Alert tone="warn">
      <div className="row between">
        <span>{state === 'sent' ? t('verify.sent') : t('verify.banner', { email: user.email })}</span>
        {state !== 'sent' && <button className="btn sm" type="button" disabled={state === 'busy'} onClick={() => void resend()}>{t('verify.resend')}</button>}
      </div>
      {err && <div className="small" role="alert">{err}</div>}
    </Alert>
  )
}
