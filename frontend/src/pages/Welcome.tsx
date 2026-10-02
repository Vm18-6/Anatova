import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { EXPLAIN_DEFAULT, explainFromProfile, explainToBody, type ExplainValue } from '../api/explainPrefs'
import { Avatar } from '../components/Avatar'
import { ExplainPrefs } from '../components/ExplainPrefs'
import { Alert, Icon, LangSwitch, ThemeSwitch } from '../components/ui'
import type { Key } from '../i18n/dictionary'
import { useAuth, useT } from '../state/app'

const LEVELS = ['premed', 'student', 'intern', 'resident', 'doctor'] as const

/** First-run setup for accounts created through Google: who the learner is, then how they like things explained. Skippable. */
export default function Welcome() {
  const t = useT()
  const nav = useNavigate()
  const { user, reload } = useAuth()
  const profile = user?.profile
  const [step, setStep] = useState<1 | 2>(1)
  const [f, setF] = useState(() => ({ full_name: profile?.full_name ?? '', level: profile?.level ?? 'student', specialty: profile?.specialty ?? '', university: profile?.university ?? '', country: profile?.country ?? '', target_exam: profile?.target_exam ?? '' }))
  const [ex, setEx] = useState<ExplainValue>(() => (profile ? explainFromProfile(profile) : EXPLAIN_DEFAULT))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  if (!user || !profile) return null
  if (profile.preferences.onboarded !== false) return <Navigate to="/dashboard" replace />

  const finish = async (skip: boolean) => {
    setBusy(true); setErr('')
    try {
      if (skip) await api.put('/profile', { preferences: { onboarded: true } })
      else {
        const body = explainToBody(ex)
        await api.put('/profile', { ...f, learning_style: body.learning_style, preferences: { ...body.preferences, onboarded: true } })
      }
      await reload(); nav('/dashboard', { replace: true })
    } catch (x) { setErr(errorMessage(x)) } finally { setBusy(false) }
  }

  return (
    <div className="auth-wrap">
      <div className="auth-card" style={{ width: 'min(720px, 100%)' }}>
        <div className="row between mb"><span className="brand" style={{ padding: 0 }}><span className="logo"><Icon name="stetho" size={20} /></span>{t('app.name')}</span><div className="row"><LangSwitch /><ThemeSwitch /></div></div>
        <div className="card col">
          <div className="row">
            <Avatar name={f.full_name} email={user.email} src={profile.avatar_url} size={48} />
            <div className="grow"><h1 style={{ fontSize: '1.4rem', margin: 0 }}>{t('welcome.title')}</h1><div className="muted small">{t('welcome.sub')}</div></div>
            <span className="badge" aria-live="polite">{step} / 2</span>
          </div>
          {err && <Alert tone="error">{err}</Alert>}
          {step === 1 ? (
            <>
              <h3 style={{ margin: 0 }}>{t('welcome.step1')}</h3>
              <div className="grid g2">
                <label className="field">{t('auth.fullName')}<input className="input" dir="auto" value={f.full_name} maxLength={120} onChange={(e) => setF({ ...f, full_name: e.target.value })} autoComplete="name" /></label>
                <label className="field">{t('auth.level')}<select className="input" value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}>{LEVELS.map((l) => <option key={l} value={l}>{t(`level.${l}` as Key)}</option>)}</select></label>
                <label className="field">{t('profile.university')}<input className="input" dir="auto" value={f.university} maxLength={120} onChange={(e) => setF({ ...f, university: e.target.value })} /></label>
                <label className="field">{t('profile.specialty')}<input className="input" dir="auto" value={f.specialty} maxLength={80} onChange={(e) => setF({ ...f, specialty: e.target.value })} /></label>
                <label className="field">{t('profile.country')}<input className="input" dir="auto" value={f.country} maxLength={60} onChange={(e) => setF({ ...f, country: e.target.value })} /></label>
                <label className="field">{t('plan.exam')}<input className="input" dir="auto" value={f.target_exam} maxLength={40} onChange={(e) => setF({ ...f, target_exam: e.target.value })} /></label>
              </div>
            </>
          ) : (
            <>
              <h3 style={{ margin: 0 }}>{t('welcome.step2')}</h3>
              <ExplainPrefs value={ex} onChange={setEx} />
            </>
          )}
          <div className="row between">
            <button className="btn ghost" type="button" disabled={busy} onClick={() => void finish(true)}>{t('welcome.skip')}</button>
            <div className="row">
              {step === 2 && <button className="btn" type="button" disabled={busy} onClick={() => setStep(1)}>{t('common.back')}</button>}
              {step === 1
                ? <button className="btn primary" type="button" onClick={() => setStep(2)}>{t('common.next')}</button>
                : <button className="btn primary" type="button" disabled={busy} onClick={() => void finish(false)}>{t('welcome.finish')}</button>}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
