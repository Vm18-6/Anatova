import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { useEmailLinkToken } from '../api/emailLink'
import { Alert, Icon, LangSwitch, Spinner, ThemeSwitch, useToast } from '../components/ui'
import { useAuth, useT } from '../state/app'

function Shell({ children }: { children: React.ReactNode }) {
  const t = useT()
  return (
    <div className="auth-wrap">
      <div className="auth-card">
        <div className="row between mb"><Link to="/" className="brand" style={{ padding: 0 }}><span className="logo"><Icon name="stetho" size={20} /></span>{t('app.name')}</Link><div className="row"><LangSwitch /><ThemeSwitch /></div></div>
        <div className="card col">{children}</div>
      </div>
    </div>
  )
}

/** The page the confirmation e-mail links to: /verify-email#token=... (works signed in or out, on any device). */
export default function VerifyEmail() {
  const t = useT()
  const { user, reload } = useAuth()
  const token = useEmailLinkToken()
  const [state, setState] = useState<'checking' | 'ok' | 'failed'>(token ? 'checking' : 'failed')
  const [msg, setMsg] = useState('')

  useEffect(() => {
    if (!token) return
    let alive = true
    void (async () => {
      try { await api.post('/auth/verify-email', { token }); if (alive) { setState('ok'); if (user) await reload() } } catch (e) { if (alive) { setState('failed'); setMsg(errorMessage(e)) } }
    })()
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token])

  return (
    <Shell>
      <h1 style={{ fontSize: '1.4rem', margin: 0 }}>{t('verify.title')}</h1>
      {state === 'checking' && <div className="row"><Spinner /> <span>{t('verify.checking')}</span></div>}
      {state === 'ok' && <><Alert tone="ok">{t('verify.ok')}</Alert><Link className="btn primary" to={user ? '/dashboard' : '/login'}>{user ? t('verify.goDashboard') : t('auth.login')}</Link></>}
      {state === 'failed' && <><Alert tone="error">{msg || t('verify.failed')}</Alert><Link className="btn" to={user ? '/dashboard' : '/login'}>{user ? t('verify.goDashboard') : t('auth.login')}</Link></>}
    </Shell>
  )
}

/** Shown instead of the app while a password account has not confirmed its address and the server requires it. */
export function VerifyPending() {
  const t = useT()
  const toast = useToast()
  const nav = useNavigate()
  const { user, reload, logout } = useAuth()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [sent, setSent] = useState(false)
  if (!user) return null
  const resend = async () => {
    setBusy(true); setErr('')
    try {
      const response = await api.post<{ sent: boolean; already_verified?: boolean }>('/auth/resend-verification')
      if (response.already_verified) await reload()
      else setSent(response.sent)
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const check = async () => {
    setBusy(true); setErr('')
    try { if (!(await reload()).auth.email_verified) toast(t('verify.stillNot')) }
    catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <Shell>
      <h1 style={{ fontSize: '1.4rem', margin: 0 }}>{t('verify.pendingTitle')}</h1>
      <p style={{ margin: 0 }}>{t('verify.pendingText', { email: user.email })}</p>
      {sent && <Alert tone="ok">{t('verify.sent')}</Alert>}
      {err && <Alert tone="error">{err}</Alert>}
      <div className="row">
        <button className="btn primary" type="button" disabled={busy} onClick={() => void resend()}>{busy ? <Spinner /> : t('verify.resend')}</button>
        <button className="btn" type="button" disabled={busy} onClick={() => void check()}>{t('verify.iDid')}</button>
        <button className="btn ghost" type="button" onClick={async () => { await logout(); nav('/') }}>{t('auth.logout')}</button>
      </div>
    </Shell>
  )
}
