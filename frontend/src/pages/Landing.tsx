import { usePublicConfig } from '../api/usePublicConfig'
import { LEGAL_PUBLIC } from '../legal-public'
import { Link } from 'react-router-dom'
import { BetaBanner } from '../components/BetaBanner'
import { LegalLinks } from '../components/LegalLinks'
import { Icon, LangSwitch, StudySafetyNotice, ThemeSwitch, type IconName } from '../components/ui'
import { useAuth, useT, useUi } from '../state/app'
import type { Key } from '../i18n/dictionary'
import { chatEnabled } from '../features'

const FEATURES: { icon: IconName; t: Key; d: Key }[] = [
  { icon: 'link', t: 'landing.f1', d: 'landing.f1d' }, { icon: 'search', t: 'landing.f2', d: 'landing.f2d' }, { icon: 'clipboard', t: 'landing.f3', d: 'landing.f3d' },
  { icon: 'stetho', t: 'landing.f4', d: 'landing.f4d' }, { icon: 'calendar', t: 'landing.f5', d: 'landing.f5d' }, { icon: 'globe', t: 'landing.f6', d: 'landing.f6d' },
]

export default function Landing() {
  const t = useT()
  const { lang } = useUi()
  const { user } = useAuth()
  const cfg = usePublicConfig()
  const registration = cfg?.registration_enabled === true
  const preview = cfg?.preview_only === true
  return (
    <>
      <nav className="landing-nav">
        <span className="brand" style={{ padding: 0 }}><span className="logo"><Icon name="stetho" size={20} /></span>{t('app.name')}</span>
        <div className="grow" />
        <LangSwitch /><ThemeSwitch />
        {user ? <Link className="btn primary" to="/dashboard">{t('landing.open')}</Link> : <><Link className="btn" to="/login">{t('auth.login')}</Link>{registration && <Link className="btn primary" to="/register">{t('auth.register')}</Link>}</>}
      </nav>
      <header className="hero">
        <h1>{t(chatEnabled() ? 'landing.hero' : 'landing.heroNoChat')}</h1>
        <p>{t(preview ? 'preview.only' : chatEnabled() ? 'landing.sub' : 'landing.subNoChat')}</p>
        {!user && registration && <div style={{ maxWidth: 560, margin: '1rem auto 0' }}><BetaBanner /></div>}
        <div className="row" style={{ justifyContent: 'center', marginTop: '1.5rem' }}>
          {(user || registration) && <Link className="btn primary" style={{ padding: '.8rem 1.6rem', fontSize: '1.05rem' }} to={user ? '/dashboard' : '/register'}>{user ? t('landing.open') : t('landing.cta')}</Link>}
          <Link className={registration || user ? "btn" : "btn primary"} style={{ padding: '.8rem 1.6rem', fontSize: '1.05rem' }} to="/preview">{t('preview.try')}</Link>
        </div>
      </header>
      <div className="landing">
        {!preview && <div className="grid g3">
          {FEATURES.filter((f) => chatEnabled() || f.t !== 'landing.f1').map((f) => (  // f1 = "Cited answers" (the chat)
            <div className="card" key={f.t}>
              <div className="logo" style={{ marginBottom: '.75rem' }}><Icon name={f.icon} size={20} /></div>
              <h3>{t(f.t)}</h3><p className="muted small" style={{ margin: 0 }}>{t(f.d)}</p>
            </div>
          ))}
        </div>}
        <StudySafetyNotice />
        <p className="center small"><a href={lang === 'ru' ? '/glossary?lang=ru' : '/glossary'}>{t('landing.glossary')}</a>{LEGAL_PUBLIC && <> · <LegalLinks /></>}</p>
      </div>
    </>
  )
}
