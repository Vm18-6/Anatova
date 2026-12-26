// "Continue with Google": the public config and the Google Identity Services script. The server verifies the credential; nothing here is trusted.
import { api } from './client'

export interface PublicConfig { google_client_id: string; registration_enabled: boolean; email_enabled: boolean; email_verification_required: boolean; support_email?: string; trial_days?: number; preview_only?: boolean; captcha_site_key?: string; chat_enabled?: boolean; announcement?: { text: string; tone: string } | null }

interface GsiId {
  initialize: (o: { client_id: string; callback: (r: { credential?: string }) => void; auto_select?: boolean; cancel_on_tap_outside?: boolean }) => void
  renderButton: (el: HTMLElement, o: Record<string, unknown>) => void
  disableAutoSelect?: () => void
}
declare global { interface Window { google?: { accounts: { id: GsiId } } } }

const OFF: PublicConfig = { google_client_id: '', registration_enabled: false, email_enabled: false, email_verification_required: false }
let config: Promise<PublicConfig> | null = null
let script: Promise<void> | null = null

export function getPublicConfig(): Promise<PublicConfig> {
  config ??= api.get<PublicConfig>('/auth/config').catch(() => { config = null; return OFF })
  return config
}
/** The public sign-in configuration (Google client id, whether e-mail confirmation exists / is required). Fetched once. */
export const resetGoogleCache = () => { config = null; script = null }

export function loadGsi(): Promise<void> {
  if (window.google?.accounts?.id) return Promise.resolve()
  script ??= new Promise<void>((resolve, reject) => {
    const s = document.createElement('script')
    s.src = 'https://accounts.google.com/gsi/client'; s.async = true; s.defer = true
    s.onload = () => resolve()
    s.onerror = () => { script = null; s.remove(); reject(new Error('Google sign-in could not be loaded')) }
    document.head.appendChild(s)
  })
  return script
}
