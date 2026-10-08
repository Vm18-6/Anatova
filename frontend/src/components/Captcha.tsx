import { useEffect, useRef, useState } from 'react'
import { getPublicConfig } from '../api/google'

interface Turnstile {
  render: (el: HTMLElement, o: { sitekey: string; callback: (token: string) => void; 'expired-callback'?: () => void; 'error-callback'?: () => void; theme?: string }) => string
  reset: (id?: string) => void
  remove: (id?: string) => void
}
declare global { interface Window { turnstile?: Turnstile } }

let script: Promise<void> | null = null
function loadTurnstile(): Promise<void> {
  if (window.turnstile) return Promise.resolve()
  script ??= new Promise<void>((resolve, reject) => {
    const s = document.createElement('script')
    s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'; s.async = true; s.defer = true
    s.onload = () => resolve()
    s.onerror = () => { script = null; s.remove(); reject(new Error('verification could not be loaded')) }
    document.head.appendChild(s)
  })
  return script
}

/** The site key from the server's public config, or '' while the CAPTCHA is off (the form then needs no token). */
export function useCaptchaKey(): string | null {
  const [key, setKey] = useState<string | null>(null)
  useEffect(() => { let alive = true; void getPublicConfig().then((c) => { if (alive) setKey(c.captcha_site_key ?? '') }); return () => { alive = false } }, [])
  return key
}

/** Cloudflare Turnstile. Calls `onToken` with a token once solved (and with '' when it expires); `resetKey` changes to ask for a fresh challenge. */
export function Captcha({ siteKey, onToken, resetKey = 0 }: { siteKey: string; onToken: (token: string) => void; resetKey?: number }) {
  const host = useRef<HTMLDivElement>(null)
  const id = useRef<string | undefined>(undefined)
  const latest = useRef(onToken)
  useEffect(() => { latest.current = onToken }, [onToken])
  useEffect(() => {
    let alive = true
    void loadTurnstile().then(() => {
      if (!alive || !host.current || !window.turnstile) return
      host.current.replaceChildren()
      const dark = document.documentElement.dataset.theme === 'dark'
      id.current = window.turnstile.render(host.current, { sitekey: siteKey, theme: dark ? 'dark' : 'light', callback: (t) => latest.current(t), 'expired-callback': () => latest.current(''), 'error-callback': () => latest.current('') })
    }).catch(() => latest.current(''))
    return () => { alive = false; if (id.current && window.turnstile) window.turnstile.remove(id.current) }
  }, [siteKey])
  useEffect(() => { if (resetKey && id.current && window.turnstile) { window.turnstile.reset(id.current); latest.current('') } }, [resetKey])
  return <div ref={host} data-testid="captcha" style={{ display: 'flex', justifyContent: 'center', minHeight: 65 }} />
}
