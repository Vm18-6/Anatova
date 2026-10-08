import { useEffect, useRef, useState } from 'react'
import { getPublicConfig, loadGsi } from '../api/google'
import { useT, useUi } from '../state/app'

type Text = 'signin_with' | 'signup_with' | 'continue_with'

/** Google's own button. Renders nothing when Google sign-in is not configured on the server. */
export function GoogleButton({ onCredential, text = 'continue_with', disabled, divider }: { onCredential: (credential: string) => void; text?: Text; disabled?: boolean; divider?: boolean }) {
  const t = useT()
  const { lang, theme } = useUi()
  const dark = theme === 'dark' || (theme === 'system' && typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-color-scheme: dark)').matches)  // Google's button has no transparent variant: use its dark one on a dark page
  const host = useRef<HTMLDivElement>(null)
  const latest = useRef(onCredential)
  const [state, setState] = useState<'loading' | 'off' | 'ready' | 'failed'>('loading')

  useEffect(() => { latest.current = onCredential }, [onCredential])

  useEffect(() => {
    let alive = true
    void (async () => {
      const cfg = await getPublicConfig()
      if (!alive) return
      if (!cfg.google_client_id) { setState('off'); return }
      try {
        await loadGsi()
        if (!alive || !host.current || !window.google) return
        window.google.accounts.id.initialize({ client_id: cfg.google_client_id, callback: (r) => { if (r.credential) latest.current(r.credential) }, cancel_on_tap_outside: true })
        host.current.replaceChildren()
        window.google.accounts.id.renderButton(host.current, { type: 'standard', theme: dark ? 'filled_black' : 'outline', size: 'large', text, shape: 'rectangular', logo_alignment: 'left', width: Math.min(host.current.clientWidth || 320, 400), locale: lang })
        setState('ready')
      } catch { if (alive) setState('failed') }
    })()
    return () => { alive = false }
  }, [text, lang, dark])

  if (state === 'off') return null
  return (
    <>
      <div className="google-btn" aria-disabled={disabled || undefined} style={disabled ? { opacity: 0.6, pointerEvents: 'none' } : undefined}>
        <div ref={host} data-testid="google-button" style={{ minHeight: state === 'failed' ? 0 : 44, display: 'flex', justifyContent: 'center' }} />
        {state === 'failed' && <p className="small muted center" role="status">{t('auth.googleUnavailable')}</p>}
      </div>
      {divider && <div className="or-divider" role="separator"><span>{t('auth.or')}</span></div>}
    </>
  )
}
