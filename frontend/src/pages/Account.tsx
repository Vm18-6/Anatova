import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { Lang, Profile } from '../api/types'
import { Alert, Badge, PageHeader, useToast } from '../components/ui'
import { LANGS, useAuth, useT, useUi } from '../state/app'

const LEVELS = ['premed', 'student', 'intern', 'resident', 'doctor'] as const
const STYLES = ['balanced', 'visual', 'concise', 'detailed', 'clinical'] as const

function ProfileForm() {
  const t = useT()
  const toast = useToast()
  const { user, reload } = useAuth()
  const [p, setP] = useState<Profile>(user!.profile!)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = <K extends keyof Profile>(k: K, v: Profile[K]) => setP((x) => ({ ...x, [k]: v }))
  const save = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      await api.put('/profile', { full_name: p.full_name, level: p.level, specialty: p.specialty, learning_style: p.learning_style, country: p.country, target_exam: p.target_exam, exam_date: p.exam_date || null, daily_goal_minutes: p.daily_goal_minutes })
      await reload(); toast(t('profile.saved'))
    } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }
  return (
    <form className="card col" style={{ maxWidth: 680 }} onSubmit={(e) => void save(e)}>
      {err && <Alert tone="error">{err}</Alert>}
      <div className="row"><strong>{user!.email}</strong><Badge tone="brand">{user!.entitlements.plan}</Badge>{user!.role === 'admin' && <Badge tone="warn">admin</Badge>}</div>
      <label className="field">{t('auth.fullName')}<input className="input" dir="auto" value={p.full_name} onChange={(e) => set('full_name', e.target.value)} maxLength={120} /></label>
      <div className="grid g2">
        <label className="field">{t('auth.level')}<select className="input" value={p.level} onChange={(e) => set('level', e.target.value)}>{LEVELS.map((l) => <option key={l} value={l}>{t(`level.${l}` as 'level.student')}</option>)}</select></label>
        <label className="field">{t('profile.style')}<select className="input" value={p.learning_style} onChange={(e) => set('learning_style', e.target.value)}>{STYLES.map((l) => <option key={l} value={l}>{t(`style.${l}` as 'style.balanced')}</option>)}</select></label>
        <label className="field">{t('profile.specialty')}<input className="input" dir="auto" value={p.specialty} onChange={(e) => set('specialty', e.target.value)} maxLength={80} /></label>
        <label className="field">{t('profile.country')}<input className="input" dir="auto" value={p.country} onChange={(e) => set('country', e.target.value)} maxLength={60} /></label>
        <label className="field">{t('plan.exam')}<input className="input" dir="auto" value={p.target_exam} onChange={(e) => set('target_exam', e.target.value)} maxLength={40} /></label>
        <label className="field">{t('plan.date')}<input className="input" type="date" value={p.exam_date ?? ''} onChange={(e) => set('exam_date', e.target.value || null)} /></label>
      </div>
      <label className="field">{t('profile.goal')}<input className="input" type="number" min={5} max={960} value={p.daily_goal_minutes} onChange={(e) => set('daily_goal_minutes', Math.max(5, Number(e.target.value) || 5))} /></label>
      <div><button className="btn primary" disabled={busy}>{t('common.save')}</button></div>
    </form>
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

  const pickLang = async (l: Lang) => { setLang(l); try { await api.put('/profile', { language: l }); await reload() } catch { /* local switch still applies */ } }
  const pickTheme = async (th: 'light' | 'dark' | 'system') => { setTheme(th); try { await api.put('/profile', { theme: th }) } catch { /* local only */ } }
  const toggleVoice = async (v: boolean) => { setVoice(v); try { await api.put('/profile', { preferences: { voice: v } }) } catch (e) { toast(errorMessage(e)) } }
  const changePw = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    try { await api.post('/auth/change-password', { current_password: cur, new_password: next }); toast(t('profile.saved')); setCur(''); setNext(''); await logout(); nav('/login') } catch (x) { setErr(errorMessage(x)) }
  }
  return (
    <div className="col" style={{ maxWidth: 680 }}>
      <div className="card col">
        <label className="field">{t('common.language')}<select className="input" value={lang} onChange={(e) => void pickLang(e.target.value as Lang)}>{LANGS.map((l) => <option key={l.code} value={l.code}>{l.native}</option>)}</select></label>
        <div className="field"><span style={{ fontWeight: 600, fontSize: '.9rem' }}>{t('common.theme')}</span>
          <div className="row">{(['light', 'dark', 'system'] as const).map((x) => <button key={x} type="button" className={`btn sm ${theme === x ? 'primary' : ''}`} aria-pressed={theme === x} onClick={() => void pickTheme(x)}>{t(`common.${x}` as 'common.light')}</button>)}</div></div>
        {has('voice') && <label className="row"><input type="checkbox" checked={voice} onChange={(e) => void toggleVoice(e.target.checked)} /> {t('settings.voice')}</label>}
      </div>
      <form className="card col" onSubmit={(e) => void changePw(e)}>
        <h3>{t('settings.password')}</h3>
        {err && <Alert tone="error">{err}</Alert>}
        <label className="field">{t('settings.current')}<input className="input" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required /></label>
        <label className="field">{t('settings.new')}<input className="input" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={10} /><span className="hint">{t('auth.passwordHint')}</span></label>
        <p className="tiny muted">Changing your password signs you out on every device.</p>
        <div><button className="btn primary" disabled={!cur || next.length < 10}>{t('common.save')}</button></div>
      </form>
      <div><button className="btn danger" onClick={async () => { await logout(); nav('/') }}>{t('auth.logout')}</button></div>
    </div>
  )
}

export default function Account({ mode }: { mode: 'profile' | 'settings' }) {
  const t = useT()
  const { user } = useAuth()
  if (!user?.profile) return null
  return (<><PageHeader title={t(mode === 'profile' ? 'profile.title' : 'settings.title')} />{mode === 'profile' ? <ProfileForm /> : <SettingsForm />}</>)
}
