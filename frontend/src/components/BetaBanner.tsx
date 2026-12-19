import { usePublicConfig } from '../api/usePublicConfig'
import { Alert } from './ui'
import { useUi } from '../state/app'

/** "Open beta: every new account gets all features free for N days" - shown only while the server grants such a trial. */
export function BetaBanner() {
  const { lang, t } = useUi()
  const days = usePublicConfig()?.trial_days ?? 0
  if (days <= 0) return null
  const n = lang === 'ar' ? new Intl.NumberFormat('ar', { style: 'unit', unit: 'day', unitDisplay: 'long' }).format(days) : days
  return <Alert tone="ok">{t('beta.banner', { n })}</Alert>
}
