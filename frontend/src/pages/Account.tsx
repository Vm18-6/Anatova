import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { completeness, explainFromProfile, explainToBody, type ExplainValue } from '../api/explainPrefs'
import type { Lang, Profile, User } from '../api/types'
import { Avatar } from '../components/Avatar'
import { ExplainPrefs } from '../components/ExplainPrefs'
import { GoogleButton } from '../components/GoogleButton'
import { Alert, Badge, Bar, PageHeader, Spinner, Tabs, useToast } from '../components/ui'
import type { Key } from '../i18n/dictionary'
import { LANGS, useAuth, useT, useUi } from '../state/app'

const LEVELS = ['premed', 'student', 'intern', 'resident', 'doctor'] as const

function ProfileHeader({ user, ex }: { user: User; ex: ExplainValue }) {
  const t = useT()
  const p = user.profile!
  const { pct, missing } = completeness(p, ex)
  return (
    <section className="card profile-head" aria-label={t('profile.title')}>
      <Avatar name={p.full_name} email={user.email} src={p.avatar_url} size={72} />
      <div className="grow col" style={{ gap: '.35rem' }}>
        <h2 style={{ margin: 0 }} dir="auto">{p.full_name || user.email}</h2>
        <div className="muted small" dir="ltr">{user.email}</div>
        <div className="row" style={{ gap: '.4rem' }}>
          <Badge tone="brand">{user.entitlements.plan}</Badge>
          <Badge>{t(`level.${p.level}` as Key)}</Badge>
          {user.role === 'admin' && <Badge tone="warn">{t('profile.adminBadge')}</Badge>}
          {user.auth.email_verified && <Badge tone="ok">{t('profile.verified')}</Badge>}
          {user.auth.google_linked && <Badge tone="blue">Google</Badge>}
        </div>
      </div>
      <div className="profile-meter">
        <div className="small" style={{ fontWeight: 600 }}>{t('profile.completeness', { n: pct })}</div>
        <Bar value={pct / 100} tone={pct < 50 ? 'warn' : ''} />
        {missing.length > 0 && <div className="tiny muted">{t('profile.completeHint')} ({missing.slice(0, 3).map((k) => t(k)).join(', ')})</div>}
      </div>
    </section>
  )
}

type Tab = 'personal' | 'learning' | 'goals'

function ProfileForm() {
  const t = useT()
  const toast = useToast()
  const { user, reload } = useAuth()
  const initial = user!.profile!
  const [p, setP] = useState<Profile>(initial)
  const [ex, setEx] = useState<ExplainValue>(() => explainFromProfile(initial))
  const [saved, setSaved] = useState(() => JSON.stringify([initial, explainFromProfile(initial)]))
  const [tab, setTab] = useState<Tab>('personal')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = <K extends keyof Profile>(k: K, v: Profile[K]) => setP((x) => ({ ...x, [k]: v }))
  const dirty = JSON.stringify([p, ex]) !== saved
  const save = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      await api.put('/profile', {
        full_name: p.full_name, level: p.level, specialty: p.specialty, university: p.university, country: p.country, target_exam: p.target_exam,
        exam_date: p.exam_date || null, daily_goal_minutes: p.daily_goal_minutes, ...explainToBody(ex),
      })
      await reload(); setSaved(JSON.stringify([p, ex])); toast(t('profile.saved'))
    } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ maxWidth: 820 }}>
      <ProfileHeader user={user!} ex={explainFromProfile(user!.profile!)} />
      <form className="card col" onSubmit={(e) => void save(e)}>
        <Tabs<Tab> value={tab} onChange={setTab} tabs={[{ id: 'personal', label: t('profile.tab.personal') }, { id: 'learning', label: t('profile.tab.learning') }, { id: 'goals', label: t('profile.tab.goals') }]} />
        {err && <Alert tone="error">{err}</Alert>}
        {tab === 'personal' && (
          <div className="grid g2">
            <label className="field">{t('auth.fullName')}<input className="input" dir="auto" value={p.full_name} onChange={(e) => set('full_name', e.target.value)} maxLength={120} autoComplete="name" /></label>
            <label className="field">{t('auth.level')}<select className="input" value={p.level} onChange={(e) => set('level', e.target.value)}>{LEVELS.map((l) => <option key={l} value={l}>{t(`level.${l}` as Key)}</option>)}</select></label>
            <label className="field">{t('profile.university')}<input className="input" dir="auto" value={p.university} onChange={(e) => set('university', e.target.value)} maxLength={120} autoComplete="organization" /></label>
            <label className="field">{t('profile.specialty')}<input className="input" dir="auto" value={p.specialty} onChange={(e) => set('specialty', e.target.value)} maxLength={80} /></label>
            <label className="field">{t('profile.country')}<input className="input" dir="auto" value={p.country} onChange={(e) => set('country', e.target.value)} maxLength={60} autoComplete="country-name" /></label>
          </div>
        )}
        {tab === 'learning' && (
          <>
            <div><h3 style={{ margin: 0 }}>{t('learn.title')}</h3><p className="muted small" style={{ margin: '.25rem 0 0' }}>{t('learn.sub')}</p></div>
            <ExplainPrefs value={ex} onChange={setEx} />
          </>
        )}
        {tab === 'goals' && (
          <div className="grid g2">
            <label className="field">{t('plan.exam')}<input className="input" dir="auto" value={p.target_exam} onChange={(e) => set('target_exam', e.target.value)} maxLength={40} /></label>
            <label className="field">{t('plan.date')}<input className="input" type="date" value={p.exam_date ?? ''} onChange={(e) => set('exam_date', e.target.value || null)} /></label>
            <label className="field">{t('profile.goal')}<input className="input" type="number" min={5} max={960} value={p.daily_goal_minutes} onChange={(e) => set('daily_goal_minutes', Math.max(5, Number(e.target.value) || 5))} /></label>
          </div>
        )}
        <div className="row save-bar">
          <button className="btn primary" disabled={busy || !dirty}>{t('common.save')}</button>
          {dirty && <span className="small muted" role="status">{t('profile.unsaved')}</span>}
        </div>
      </form>
    </div>
  )
}

function ConnectedAccounts() {
  const t = useT()
  const toast = useToast()
  const { user, reload } = useAuth()
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const linked = user!.auth.google_linked
  const link = async (credential: string) => {
    setBusy(true); setErr('')
    try { await api.post('/auth/google/link', { credential }); await reload(); toast(t('settings.googleLinked')) } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  const unlink = async () => {
    setBusy(true); setErr('')
    try { await api.del('/auth/google'); await reload(); toast(t('settings.googleUnlinked')) } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  return (
    <section className="card col" aria-labelledby="connected-h">
      <h3 id="connected-h">{t('settings.connected')}</h3>
      {err && <Alert tone="error">{err}</Alert>}
      <div className="row between">
        <div className="row"><strong>Google</strong><Badge tone={linked ? 'ok' : ''}>{linked ? t('settings.googleConnected') : t('settings.googleNot')}</Badge></div>
        {linked && <button className="btn sm" type="button" disabled={busy || !user!.auth.has_password} onClick={() => void unlink()}>{t('settings.disconnect')}</button>}
      </div>
      {linked && !user!.auth.has_password && <p className="small muted" style={{ margin: 0 }}>{t('settings.needPassword')}</p>}
      {!linked && <GoogleButton text="continue_with" onCredential={(c) => void link(c)} disabled={busy} />}
    </section>
  )
}

function ExportData() {
  const t = useT()
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const download = async () => {
    setBusy(true)
    try {
      const data = await api.get<object>('/auth/export-data')
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
      const a = document.createElement('a')
      a.href = url; a.download = 'anatova-my-data.json'; a.click()
      URL.revokeObjectURL(url)
    } catch (x) { toast(errorMessage(x)) } finally { setBusy(false) }
  }
  return (
    <section className="card col" aria-labelledby="export-h">
      <h3 id="export-h">{t('exp.title')}</h3>
      <p className="small muted" style={{ margin: 0 }}>{t('exp.text')}</p>
      <div><button className="btn" type="button" disabled={busy} onClick={() => void download()}>{busy ? <Spinner /> : t('exp.button')}</button></div>
    </section>
  )
}

function DeleteAccount() {
  const t = useT()
  const toast = useToast()
  const nav = useNavigate()
  const { user, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  if (user!.role === 'admin') return <section className="card col"><h3>{t('del.title')}</h3><p className="small muted" style={{ margin: 0 }}>{t('del.adminNote')}</p></section>  // an administrator account is removed by another administrator, never by a stray click
  const hasPw = user!.auth.has_password
  const ready = email.trim().toLowerCase() === user!.email.toLowerCase() && (!hasPw || pw.length > 0)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      await api.post('/auth/delete-account', { email: email.trim(), password: pw })
      try { await logout() } catch { /* the session died with the account */ }
      toast(t('del.done')); nav('/', { replace: true })
    } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  return (
    <section className="card col" aria-labelledby="delete-h" style={{ borderColor: 'var(--bad)' }}>
      <h3 id="delete-h">{t('del.title')}</h3>
      <p className="small muted" style={{ margin: 0 }}>{t('del.warn')}</p>
      {!open ? <div><button className="btn danger" type="button" onClick={() => setOpen(true)}>{t('del.start')}</button></div> : (
        <form className="col" onSubmit={(e) => void submit(e)}>
          {err && <Alert tone="error">{err}</Alert>}
          <label className="field">{t('del.typeEmail')}<input className="input" type="email" dir="ltr" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} placeholder={user!.email} /></label>
          {hasPw && <label className="field">{t('auth.password')}<input className="input" type="password" dir="ltr" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></label>}
          <div className="row">
            <button className="btn danger" disabled={!ready || busy}>{t('del.confirm')}</button>
            <button className="btn" type="button" onClick={() => { setOpen(false); setEmail(''); setPw(''); setErr('') }}>{t('common.cancel')}</button>
          </div>
        </form>
      )}
    </section>
  )
}

function SettingsForm() {
  const t = useT()
  const toast = useToast()
  const nav = useNavigate()
  const { lang, setLang, theme, setTheme } = useUi()
  const { user, logout, reload, has } = useAuth()
  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [err, setErr] = useState('')
  const [voice, setVoice] = useState(user?.profile?.preferences?.voice !== false)
  const hasPassword = user!.auth.has_password

  const pickLang = async (l: Lang) => { setLang(l); try { await api.put('/profile', { language: l }); await reload() } catch { /* local switch still applies */ } }
  const pickTheme = async (th: 'light' | 'dark' | 'system') => { setTheme(th); try { await api.put('/profile', { theme: th }) } catch { /* local only */ } }
  const toggleVoice = async (v: boolean) => { setVoice(v); try { await api.put('/profile', { preferences: { voice: v } }) } catch (e) { toast(errorMessage(e)) } }
  const changePw = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try { await api.post('/auth/change-password', { current_password: cur, new_password: next }); toast(t('profile.saved')); setCur(''); setNext(''); await logout(); nav('/login') } catch (x) { setErr(errorMessage(x)) }
  }
  const signOutEverywhere = async () => {
    try { await api.post('/auth/logout-all') } catch (x) { setErr(errorMessage(x)); return }
    try { await logout() } catch { /* the session is already gone server-side */ }
    nav('/login')
  }
  return (
    <div className="col" style={{ maxWidth: 680 }}>
      <section className="card col" aria-labelledby="appearance-h">
        <h3 id="appearance-h">{t('settings.appearance')}</h3>
        <label className="field">{t('common.language')}<select className="input" value={lang} onChange={(e) => void pickLang(e.target.value as Lang)}>{LANGS.map((l) => <option key={l.code} value={l.code}>{l.native}</option>)}</select></label>
        <div className="field"><span style={{ fontWeight: 600, fontSize: '.9rem' }}>{t('common.theme')}</span>
          <div className="row">{(['light', 'dark', 'system'] as const).map((x) => <button key={x} type="button" className={`btn sm ${theme === x ? 'primary' : ''}`} aria-pressed={theme === x} onClick={() => void pickTheme(x)}>{t(`common.${x}` as 'common.light')}</button>)}</div></div>
        {has('voice') && <label className="row"><input type="checkbox" checked={voice} onChange={(e) => void toggleVoice(e.target.checked)} /> {t('settings.voice')}</label>}
      </section>
      <ConnectedAccounts />
      <form className="card col" onSubmit={(e) => void changePw(e)} aria-labelledby="security-h">
        <h3 id="security-h">{hasPassword ? t('settings.password') : t('settings.setPassword')}</h3>
        {!hasPassword && <p className="small muted" style={{ margin: 0 }}>{t('settings.setPasswordHint')}</p>}
        {err && <Alert tone="error">{err}</Alert>}
        {hasPassword && <label className="field">{t('settings.current')}<input className="input" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required /></label>}
        <label className="field">{t('settings.new')}<input className="input" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={10} /><span className="hint">{t('auth.passwordHint')}</span></label>
        <p className="tiny muted">{t('settings.pwSignsOut')}</p>
        <div><button className="btn primary" disabled={(hasPassword && !cur) || next.length < 10}>{t('common.save')}</button></div>
      </form>
      <section className="card col" aria-labelledby="sessions-h">
        <h3 id="sessions-h">{t('settings.sessions')}</h3>
        <p className="small muted" style={{ margin: 0 }}>{t('settings.signOutAllHint')}</p>
        <div className="row">
          <button className="btn" type="button" onClick={() => void signOutEverywhere()}>{t('settings.signOutAll')}</button>
          <button className="btn danger" type="button" onClick={async () => { await logout(); nav('/') }}>{t('auth.logout')}</button>
        </div>
      </section>
      <ExportData />
      <DeleteAccount />
    </div>
  )
}

export default function Account({ mode }: { mode: 'profile' | 'settings' }) {
  const t = useT()
  const { user } = useAuth()
  if (!user?.profile) return null
  return (<><PageHeader title={t(mode === 'profile' ? 'profile.title' : 'settings.title')} />{mode === 'profile' ? <ProfileForm /> : <SettingsForm />}</>)
}
