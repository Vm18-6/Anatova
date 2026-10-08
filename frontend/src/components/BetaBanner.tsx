import { usePublicConfig } from '../api/usePublicConfig'
import { Alert } from './ui'
import { useT } from '../state/app'

/** "Open beta: every new account gets all features free for N days" - shown only while the server grants such a trial. */
export function BetaBanner() {
  const t = useT()
  const days = usePublicConfig()?.trial_days ?? 0
  return days > 0 ? <Alert tone="ok">{t('beta.banner', { n: days })}</Alert> : null
}
