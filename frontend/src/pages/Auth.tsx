import { usePublicConfig } from '../api/usePublicConfig'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { useEmailLinkToken } from '../api/emailLink'
import type { Lang } from '../api/types'
import { BetaBanner } from '../components/BetaBanner'
import { Captcha, useCaptchaKey } from '../components/Captcha'
import { GoogleButton } from '../components/GoogleButton'
import { LegalNotice } from '../components/LegalLinks'
import { Alert, Icon, LangSwitch, Spinner, ThemeSwitch } from '../components/ui'
import { useAuth, useT, useUi } from '../state/app'

function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  const t = useT()
  return (
    <div className="auth-wrap">
      <div className="auth-card">
        <div className="row between mb"><Link to="/" className="brand" style={{ padding: 0 }}><span className="logo"><Icon name="stetho" size={20} /></span>{t('app.name')}</Link><div className="row"><LangSwitch /><ThemeSwitch /></div></div>
        <div className="card"><h1 style={{ fontSize: '1.4rem' }}>{title}</h1>{children}</div>
      </div>
    </div>
  )
}

function useGoogleSignIn(googleLogin: (credential: string) => Promise<void>, setErr: (m: string) => void, setBusy: (b: boolean) => void) {
  return async (credential: string) => {
    setBusy(true); setErr('')
    try { await googleLogin(credential) } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
}

export function Login() {
  const t = useT()
  const { user, login, googleLogin } = useAuth()
  const cfg = usePublicConfig()
  const nav = useNavigate()
  const loc = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const captchaKey = useCaptchaKey()
  const [captchaToken, setCaptchaToken] = useState('')
  const [captchaReset, setCaptchaReset] = useState(0)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const onGoogle = useGoogleSignIn(googleLogin, setErr, setBusy)
  if (user) return <Navigate to={(loc.state as { from?: string } | null)?.from ?? '/dashboard'} replace />
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try { await login(email.trim(), password, captchaToken); nav((loc.state as { from?: string } | null)?.from ?? '/dashboard', { replace: true }) } catch (x) { setErr(errorMessage(x)); if (captchaKey) setCaptchaReset((n) => n + 1) } finally { setBusy(false) }
  }
  return (
    <Shell title={t('auth.welcome')}>
      <form className="col" onSubmit={submit}>
        {err && <Alert tone="error">{err}</Alert>}
        <GoogleButton divider onCredential={(c) => void onGoogle(c)} text="signin_with" disabled={busy} />
        <label className="field">{t('auth.email')}<input className="input" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" /></label>
        <label className="field">{t('auth.password')}<input className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} dir="ltr" /></label>
        {captchaKey && <Captcha siteKey={captchaKey} onToken={setCaptchaToken} resetKey={captchaReset} />}
        <button className="btn primary" disabled={busy || (!!captchaKey && !captchaToken)}>{busy ? <Spinner /> : t('auth.login')}</button>
        <p className="small center" style={{ margin: 0 }}><Link to="/forgot-password">{t('auth.forgot')}</Link></p>
        {cfg?.registration_enabled && <p className="small muted center" style={{ margin: 0 }}>{t('auth.noAccount')} <Link to="/register">{t('auth.register')}</Link></p>}
        <LegalNotice />
      </form>
    </Shell>
  )
}

export function Register() {
  const t = useT()
  const { lang } = useUi()
  const { user, register, googleLogin } = useAuth()
  const cfg = usePublicConfig()
  const nav = useNavigate()
  const [f, setF] = useState({ full_name: '', email: '', password: '', level: 'student' })
  const captchaKey = useCaptchaKey()
  const [captchaToken, setCaptchaToken] = useState('')
  const [captchaReset, setCaptchaReset] = useState(0)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const onGoogle = useGoogleSignIn(googleLogin, setErr, setBusy)
  if (user) return <Navigate to="/dashboard" replace />
  if (cfg?.preview_only) return <Navigate to="/preview" replace />
  if (cfg && !cfg.registration_enabled) return <Shell title={t('auth.createTitle')}><Alert tone="warn">{t('err.regDisabled')}</Alert></Shell>
  if (!cfg) return <Shell title={t('auth.createTitle')}><Spinner /></Shell>
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try { await register({ ...f, email: f.email.trim(), language: lang as Lang, ...(captchaKey ? { captcha_token: captchaToken } : {}) }); nav('/dashboard', { replace: true }) } catch (x) { setErr(errorMessage(x)); if (captchaKey) setCaptchaReset((n) => n + 1) } finally { setBusy(false) }
  }
  return (
    <Shell title={t('auth.createTitle')}>
      <form className="col" onSubmit={submit}>
        {err && <Alert tone="error">{err}</Alert>}
        <BetaBanner />
        <GoogleButton divider onCredential={(c) => void onGoogle(c)} text="signup_with" disabled={busy} />
        <label className="field">{t('auth.fullName')}<input className="input" required maxLength={120} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} autoComplete="name" /></label>
        <label className="field">{t('auth.email')}<input className="input" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} autoComplete="email" dir="ltr" /></label>
        <label className="field">{t('auth.password')}<input className="input" type="password" required minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" dir="ltr" /><span className="hint">{t('auth.passwordHint')}</span></label>
        <label className="field">{t('auth.level')}
          <select className="input" value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}>
            {(['premed', 'student', 'intern', 'resident', 'doctor'] as const).map((l) => <option key={l} value={l}>{t(`level.${l}`)}</option>)}
          </select>
        </label>
        {captchaKey && <Captcha siteKey={captchaKey} onToken={setCaptchaToken} resetKey={captchaReset} />}
        <button className="btn primary" disabled={busy || (!!captchaKey && !captchaToken)}>{busy ? <Spinner /> : t('auth.register')}</button>
        <LegalNotice />
        <p className="small muted center" style={{ margin: 0 }}>{t('auth.haveAccount')} <Link to="/login">{t('auth.login')}</Link></p>
      </form>
    </Shell>
  )
}

export function ForgotPassword() {
  const t = useT()
  const [email, setEmail] = useState('')
  const captchaKey = useCaptchaKey()
  const [captchaToken, setCaptchaToken] = useState('')
  const [captchaReset, setCaptchaReset] = useState(0)
  const [err, setErr] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try { await api.post('/auth/password-reset/request', { email: email.trim(), ...(captchaKey ? { captcha_token: captchaToken } : {}) }); setSent(true) } catch (x) { setErr(errorMessage(x)); if (captchaKey) setCaptchaReset((n) => n + 1) } finally { setBusy(false) }
  }
  return (
    <Shell title={t('auth.forgotTitle')}>
      {sent ? (
        <div className="col"><Alert tone="ok">{t('auth.forgotSent')}</Alert><Link className="btn" to="/login">{t('auth.backToLogin')}</Link></div>
      ) : (
        <form className="col" onSubmit={(e) => void submit(e)}>
          <p className="small muted" style={{ margin: 0 }}>{t('auth.forgotHint')}</p>
          {err && <Alert tone="error">{err}</Alert>}
          <label className="field">{t('auth.email')}<input className="input" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" /></label>
          {captchaKey && <Captcha siteKey={captchaKey} onToken={setCaptchaToken} resetKey={captchaReset} />}
          <button className="btn primary" disabled={busy || !email.trim() || (!!captchaKey && !captchaToken)}>{busy ? <Spinner /> : t('auth.sendLink')}</button>
          <p className="small center" style={{ margin: 0 }}><Link to="/login">{t('auth.backToLogin')}</Link></p>
        </form>
      )}
    </Shell>
  )
}

export function ResetPassword() {
  const t = useT()
  const token = useEmailLinkToken()
  const [password, setPassword] = useState('')
  const [err, setErr] = useState('')
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try { await api.post('/auth/password-reset/confirm', { token, password }); setDone(true) } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  return (
    <Shell title={t('auth.resetTitle')}>
      {done ? (
        <div className="col"><Alert tone="ok">{t('auth.resetDone')}</Alert><Link className="btn primary" to="/login">{t('auth.login')}</Link></div>
      ) : !token ? (
        <div className="col"><Alert tone="error">{t('auth.resetBad')}</Alert><Link className="btn" to="/forgot-password">{t('auth.forgotTitle')}</Link></div>
      ) : (
        <form className="col" onSubmit={(e) => void submit(e)}>
          {err && <Alert tone="error">{err}</Alert>}
          <label className="field">{t('auth.newPassword')}<input className="input" type="password" required minLength={10} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} dir="ltr" /></label>
          <button className="btn primary" disabled={busy || password.length < 10}>{busy ? <Spinner /> : t('auth.resetTitle')}</button>
          <p className="small center" style={{ margin: 0 }}><Link to="/forgot-password">{t('auth.forgotTitle')}</Link></p>
        </form>
      )}
    </Shell>
  )
}
