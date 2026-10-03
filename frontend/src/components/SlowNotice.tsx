import { useSyncExternalStore } from 'react'
import { isServerSlow, subscribeSlow } from '../api/client'
import { useT } from '../state/app'

/** Appears while a request has been waiting for the server for several seconds (a sleeping free host needs up to a minute to wake up). */
export function SlowNotice() {
  const t = useT()
  const slow = useSyncExternalStore(subscribeSlow, isServerSlow, () => false)
  if (!slow) return null
  return <div className="slow-notice" role="status">{t('wake.msg')}</div>
}
