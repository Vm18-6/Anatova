import { Fragment } from 'react'
import { Link } from 'react-router-dom'
import { useT } from '../state/app'
import { LEGAL_PUBLIC } from '../legal-public'

/** "Terms of Use · Privacy Policy": the footer links of the public pages. */
export function LegalLinks({ newTab = false }: { newTab?: boolean } = {}) {
  const t = useT()
  if (!LEGAL_PUBLIC) return null
  const target = newTab ? '_blank' : undefined
  return <><Link to="/terms" target={target} rel={newTab ? 'noopener noreferrer' : undefined}>{t('legal.terms')}</Link> · <Link to="/privacy" target={target} rel={newTab ? 'noopener noreferrer' : undefined}>{t('legal.privacy')}</Link></>
}

/** The sentence under the sign-up and sign-in forms: the two names are links, and their order follows the language of the sentence. */
export function LegalNotice() {
  const t = useT()
  if (!LEGAL_PUBLIC) return null
  const parts = t('legal.agree').split(/(\{terms\}|\{privacy\})/)
  return (
    <p className="tiny muted center" style={{ margin: 0 }}>
      {parts.map((p, i) => p === '{terms}' ? <Link key={i} to="/terms" target="_blank">{t('legal.termsLink')}</Link> : p === '{privacy}' ? <Link key={i} to="/privacy" target="_blank">{t('legal.privacyLink')}</Link> : <Fragment key={i}>{p}</Fragment>)}
    </p>
  )
}

/** Shown wherever a learner types free text that leaves the browser: real patient data must never go in. */
export function PatientDataNotice() {
  const t = useT()
  return <p className="tiny muted patient-note" role="note">{t('patient.warn')}</p>
}
