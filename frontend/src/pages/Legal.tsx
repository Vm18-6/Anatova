import { Link } from 'react-router-dom'
import { usePublicConfig } from '../api/usePublicConfig'
import { Icon, LangSwitch, ThemeSwitch } from '../components/ui'
import { LegalLinks } from '../components/LegalLinks'
import { LEGAL, LEGAL_UPDATED } from '../i18n/legal'
import { useAuth, useFmtDate, useT, useUi } from '../state/app'

/** The privacy policy and the terms of use: public pages, readable before signing up, in the interface language. */
export default function Legal({ kind }: { kind: 'privacy' | 'terms' }) {
  const t = useT()
  const { lang } = useUi()
  const { user } = useAuth()
  const fmt = useFmtDate()
  const cfg = usePublicConfig()
  const doc = LEGAL[kind][lang]
  return (
    <>
      <nav className="landing-nav">
        <Link to="/" className="brand" style={{ padding: 0 }}><span className="logo"><Icon name="stetho" size={20} /></span>{t('app.name')}</Link>
        <div className="grow" />
        <LangSwitch /><ThemeSwitch />
        <Link className="btn" to={user ? '/dashboard' : '/'}>{t('legal.back')}</Link>
      </nav>
      <article className="legal">
        <h1>{doc.title}</h1>
        <p className="muted small">{t('legal.updated', { date: fmt(LEGAL_UPDATED, { year: 'numeric', month: 'long', day: 'numeric' }) })}</p>
        {doc.sections.map((s) => (
          <section key={s.h}>
            <h2>{s.h}</h2>
            {s.p.map((p) => <p key={p}>{p}</p>)}
          </section>
        ))}
        <p className="muted small">{cfg?.support_email ? t('legal.contact', { email: cfg.support_email }) : t('legal.contactNone')}</p>
        <p className="small"><LegalLinks /></p>
      </article>
    </>
  )
}
