import { usePublicConfig } from '../api/usePublicConfig'
import { LEGAL_PUBLIC } from '../legal-public'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { LegalLinks } from '../components/LegalLinks'
import { Icon, LangSwitch, StudySafetyNotice, ThemeSwitch } from '../components/ui'
import { useAuth, useT } from '../state/app'

// A single ANATOVA seed question (Appendicitis). Keep the public preview separate
// from the signed-in question bank, attempts and learner analytics.
const options = ['a', 'b', 'c', 'd', 'e'] as const
const correct = 'b'
const source = 'https://www.niddk.nih.gov/health-information/digestive-diseases/appendicitis/symptoms-causes'

export default function Preview() {
  const t = useT()
  const { user } = useAuth()
  const cfg = usePublicConfig()
  const [choice, setChoice] = useState<(typeof options)[number] | null>(null)
  const [answered, setAnswered] = useState(false)
  const result = useRef<HTMLHeadingElement>(null)
  useEffect(() => { if (answered) result.current?.focus() }, [answered])

  return (
    <>
      <nav className="landing-nav">
        <Link to="/" className="brand" style={{ padding: 0 }}><span className="logo"><Icon name="stetho" size={20} /></span>{t('app.name')}</Link>
        <div className="grow" />
        <LangSwitch /><ThemeSwitch />
      </nav>
      <main className="landing mt" style={{ maxWidth: 720 }}>
        <h1>{t('preview.title')}</h1>
        <p className="muted">{t('preview.intro')}</p>
        <section className="card col">
          <form className="col" onSubmit={(e) => { e.preventDefault(); if (choice) setAnswered(true) }}>
            <fieldset className="choice-group" disabled={answered}>
              <legend className="q-stem">{t('preview.stem')}</legend>
              <div className="col">
                {options.map((key) => {
                  const state = answered ? (key === correct ? 'right' : key === choice ? 'wrong' : '') : key === choice ? 'sel' : ''
                  return <label className={`q-option ${state}`} key={key}>
                    <input type="radio" name="preview-answer" value={key} checked={choice === key} onChange={() => setChoice(key)} />
                    <span>{t(`preview.${key}`)}</span>
                  </label>
                })}
              </div>
            </fieldset>
            {!answered && <div><button type="submit" className="btn primary" disabled={!choice}>{t('mcq.confirm')}</button></div>}
          </form>
          {answered && <section aria-labelledby="preview-result" className={`alert ${choice === correct ? 'ok' : 'warn'}`}>
            <h2 id="preview-result" ref={result} tabIndex={-1} style={{ fontSize: '1rem' }}>{t(choice === correct ? 'lesson.correct' : 'lesson.wrong')} {t('preview.b')}</h2>
            <p>{t('preview.explanation')}</p>
            <p className="small" style={{ margin: 0 }}>{t('common.source')}: <a href={source} target="_blank" rel="noopener noreferrer">{t('preview.source')}</a></p>
          </section>}
          {answered && (user || cfg?.registration_enabled) && <div className="row"><Link className="btn primary" to={user ? '/dashboard' : '/register'}>{t(user ? 'landing.open' : 'preview.register')}</Link></div>}
        </section>
        <StudySafetyNotice />
        {LEGAL_PUBLIC && <p className="center small"><LegalLinks /></p>}
      </main>
    </>
  )
}
