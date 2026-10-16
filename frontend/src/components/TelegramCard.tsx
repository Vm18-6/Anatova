import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import { useT } from '../state/app'
import { Alert, useAsync } from './ui'

interface Status { enabled: boolean; bot_username: string; linked: boolean; notify: boolean }

/** The case of the day on Telegram: link with a one-time code, pause or unlink. Shown only when the platform has a bot configured. */
export function TelegramCard() {
  const t = useT()
  const { data, reload } = useAsync(() => api.get<Status>('/telegram/status'), [])
  const [link, setLink] = useState<{ url: string; code: string } | null>(null)
  const [err, setErr] = useState('')
  if (!data?.enabled) return null
  const run = async (fn: () => Promise<unknown>) => { setErr(''); try { await fn(); reload() } catch (e) { setErr(errorMessage(e)) } }
  return (
    <div className="card mb">
      <h3 style={{ marginTop: 0 }}>{t('telegram.title')}</h3>
      {err && <Alert tone="error">{err}</Alert>}
      {!data.linked ? (
        <>
          <p className="small muted">{t('telegram.sub')}</p>
          {link ? (
            <div className="col" style={{ gap: '.4rem' }}>
              <a className="btn primary" href={link.url} target="_blank" rel="noopener noreferrer">{t('telegram.open')}</a>
              <p className="tiny muted" style={{ margin: 0 }}>{t('telegram.codeHint', { code: link.code })}</p>
              <button className="btn sm" onClick={reload}>{t('telegram.done')}</button>
            </div>
          ) : <button className="btn primary" onClick={() => void run(async () => setLink(await api.post<{ url: string; code: string }>('/telegram/link-code')))}>{t('telegram.link')}</button>}
        </>
      ) : (
        <div className="row" style={{ flexWrap: 'wrap' }}>
          <span className="small">{t('telegram.linked', { bot: data.bot_username })}</span>
          <label className="row small" style={{ gap: '.4rem' }}><input type="checkbox" checked={data.notify} onChange={(e) => void run(() => api.post('/telegram/notify', { notify: e.target.checked }))} /> {t('telegram.notify')}</label>
          <button className="btn sm danger" onClick={() => void run(() => api.post('/telegram/unlink'))}>{t('telegram.unlink')}</button>
        </div>
      )}
    </div>
  )
}
