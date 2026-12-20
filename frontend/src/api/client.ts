import type { Key } from '../i18n/dictionary'

// Thin fetch wrapper: in-memory access token, transparent refresh via the httpOnly cookie, SSE streaming.

export class ApiError extends Error {
  status: number
  detail: unknown
  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : (detail as { message?: string })?.message ?? `HTTP ${status}`)
    this.status = status
    this.detail = detail
  }
  get code(): string | undefined {
    return (this.detail as { code?: string })?.code
  }
}

// Same-origin by default ('/api'); a split deployment (static frontend + API on another host) sets VITE_API_BASE_URL at build time.
export const API_BASE = `${(import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '')}/api`

let accessToken: string | null = null
let refreshing: Promise<boolean> | null = null
let onAuthLost: (() => void) | null = null

// Remembers (in this browser only, no secret) that the last visit ended signed out, so a visitor who never signed in is not sent to /auth/refresh
// on every page load just to collect a 401 in the console. Unknown (no entry) means "try once".
const HINT = 'anatova.session'
const knownSignedOut = () => { try { return localStorage.getItem(HINT) === '0' } catch { return false } }
const rememberSession = (on: boolean) => { try { localStorage.setItem(HINT, on ? '1' : '0') } catch { /* storage may be unavailable */ } }

export const setAccessToken = (t: string | null) => { accessToken = t; rememberSession(t !== null) }
export const getAccessToken = () => accessToken
export const setAuthLostHandler = (fn: () => void) => { onAuthLost = fn }

// "The server is taking longer than usual": the free host sleeps after 15 quiet minutes and the first request afterwards needs up to a minute.
// A request still waiting for its response after SLOW_MS counts as slow; the UI shows a notice while any is.
const SLOW_MS = 8000
let slowCount = 0
const slowListeners = new Set<() => void>()
export const isServerSlow = () => slowCount > 0
export const subscribeSlow = (fn: () => void) => { slowListeners.add(fn); return () => { slowListeners.delete(fn) } }
const emitSlow = () => slowListeners.forEach((fn) => fn())

async function timed(run: () => Promise<Response>): Promise<Response> {
  let slow = false
  const timer = setTimeout(() => { slow = true; slowCount++; emitSlow() }, SLOW_MS)
  try { return await run() } finally { clearTimeout(timer); if (slow) { slowCount--; emitSlow() } }
}

async function parse(res: Response): Promise<unknown> {
  const text = await res.text()
  if (!text) return null
  try { return JSON.parse(text) } catch { return text }
}

export async function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    if (knownSignedOut()) return false
    const rotate = async () => {
      if (knownSignedOut()) return false
      const res = await timed(() => fetch(`${API_BASE}/auth/refresh`, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: '{}' }))
      if (!res.ok) { rememberSession(false); return false }
      const data = (await res.json()) as { access_token: string }
      accessToken = data.access_token
      rememberSession(true)
      return true
    }
    refreshing = (async () => {
      try {
        // Tabs share the refresh cookie. Let the first response rotate it before another tab sends its request.
        return await (typeof navigator !== 'undefined' && navigator.locks ? navigator.locks.request('anatova-refresh', rotate) : rotate())
      } catch { return false } finally { setTimeout(() => { refreshing = null }, 0) }
    })()
  }
  return refreshing
}

interface Opts { method?: string; body?: unknown; form?: FormData; params?: Record<string, string | number | boolean | undefined | null>; signal?: AbortSignal }

function url(path: string, params?: Opts['params']): string {
  const q = params ? Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&') : ''
  return `${API_BASE}${path}${q ? `?${q}` : ''}`
}

function headers(o: Opts): HeadersInit {
  const h: Record<string, string> = {}
  if (accessToken) h.Authorization = `Bearer ${accessToken}`
  if (o.body !== undefined) h['Content-Type'] = 'application/json'
  if (translateLang !== 'en') h['X-Content-Language'] = translateLang
  return h
}

export async function request<T = unknown>(path: string, o: Opts = {}, retry = true): Promise<T> {
  const res = await timed(() => fetch(url(path, o.params), { method: o.method ?? 'GET', credentials: 'include', headers: headers(o), body: o.form ?? (o.body !== undefined ? JSON.stringify(o.body) : undefined), signal: o.signal }))
  if (res.status === 401 && retry && !path.startsWith('/auth/')) {
    if (await refreshSession()) return request<T>(path, o, false)
    onAuthLost?.()
  }
  const data = await parse(res)
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail ?? data
    throw new ApiError(res.status, detail)
  }
  return data as T
}

export const api = {
  get: <T,>(p: string, params?: Opts['params'], signal?: AbortSignal) => request<T>(p, { params, signal }),
  post: <T,>(p: string, body?: unknown, params?: Opts['params']) => request<T>(p, { method: 'POST', body: body ?? {}, params }),
  put: <T,>(p: string, body?: unknown) => request<T>(p, { method: 'PUT', body: body ?? {} }),
  patch: <T,>(p: string, body?: unknown) => request<T>(p, { method: 'PATCH', body: body ?? {} }),
  del: <T = void,>(p: string, params?: Opts['params']) => request<T>(p, { method: 'DELETE', params }),
  upload: <T,>(p: string, form: FormData) => request<T>(p, { method: 'POST', form }),
  download: (p: string, filename: string) => download(p, filename),
}

/** Fetches an authenticated binary response (e.g. an Excel template) and hands it to the browser as a file to save. */
async function download(path: string, filename: string, retry = true): Promise<void> {
  const res = await fetch(url(path), { credentials: 'include', headers: headers({}) })
  if (res.status === 401 && retry) {
    if (await refreshSession()) return download(path, filename, false)
    onAuthLost?.()
  }
  if (!res.ok) throw new ApiError(res.status, (await parse(res) as { detail?: unknown } | null)?.detail ?? res.statusText)
  const href = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = href; a.download = filename
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
}

export interface StreamEvent { type: string; [k: string]: unknown }

/** POST + Server-Sent-Events. Calls onEvent for each event; resolves when the stream ends. */
export async function stream(path: string, body: unknown, onEvent: (e: StreamEvent) => void, signal?: AbortSignal, retry = true): Promise<void> {
  const res = await timed(() => fetch(url(path), { method: 'POST', credentials: 'include', headers: headers({ body }), body: JSON.stringify(body), signal }))
  if (res.status === 401 && retry && (await refreshSession())) return stream(path, body, onEvent, signal, false)
  if (!res.ok || !res.body) {
    const data = await parse(res)
    throw new ApiError(res.status, (data as { detail?: unknown } | null)?.detail ?? data)
  }
  const reader = res.body.getReader()
  const dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    let i: number
    while ((i = buf.indexOf('\n\n')) !== -1) {
      const block = buf.slice(0, i)
      buf = buf.slice(i + 2)
      if (block.startsWith('data: ')) {
        try { onEvent(JSON.parse(block.slice(6)) as StreamEvent) } catch { /* ignore malformed keep-alive */ }
      }
    }
  }
}

type Translate = (key: Key, vars?: Record<string, string | number>) => string
let translate: Translate | null = null
let translateLang = 'en'  // also the language the server translates study content into (X-Content-Language)
/** Set by the UI provider so that API errors are shown in the interface language. */
export const setErrorTranslator = (fn: Translate | null, lang = 'en') => { translate = fn; translateLang = lang }

// Messages the server sends in English that a learner can run into, by exact text or prefix.
const KNOWN: [string, Key][] = [
  ['Invalid email or password', 'err.invalidLogin'], ['Too many failed attempts', 'err.locked'], ['An account with this email already exists. Sign in', 'err.emailExistsGoogle'],
  ['An account with this email already exists', 'err.emailExists'], ['Registration is disabled', 'err.regDisabled'], ['Current password is incorrect', 'err.wrongCurrent'],
  ['Password must be at least', 'err.pwShort'], ['Password must contain at least three', 'err.pwWeak'], ['Not authenticated', 'err.notAuth'],
  ['This confirmation link is invalid', 'err.verifyLink'], ['A confirmation e-mail was sent recently', 'err.verifyWait'], ['E-mail is not available', 'err.emailUnavailable'], ['The confirmation e-mail could not be sent', 'err.mailFailed'], ['You have sent many messages today', 'err.fbLimit'],
  ['Invalid or expired Google', 'err.googleFailed'], ['Google sign-in', 'err.googleFailed'], ['Your Google email', 'err.googleFailed'], ['Unsupported token', 'err.googleFailed'],
  ['Unknown signing key', 'err.googleFailed'], ['Invalid issuer', 'err.googleFailed'], ['Invalid credential', 'err.googleFailed'],
  ['The e-mail address you typed does not match', 'err.deleteEmail'],
  ['Account not found or disabled', 'err.disabled'], ['This Google account is already connected', 'err.googleOther'], ['A Google account is already connected', 'err.googleLinked'],
  ['No Google account is connected', 'err.noGoogle'], ['Set a password first', 'err.setPassword'], ['No refresh token', 'err.notAuth'], ['Invalid or expired refresh token', 'err.notAuth'],
  ['Refresh token reuse', 'err.notAuth'], ['No questions match', 'err.noQuestions'], ['Time is over for this session', 'err.sessionOver'], ['Session already finished', 'err.sessionDone'],
  ['Question already answered', 'err.answered'], ['This attempt is finished', 'err.attemptDone'], ['This station has no interactive patient', 'err.noPatient'],
  ['The AI model could not generate cards', 'err.cardsFailed'], ['Plans are activated by an administrator', 'err.plansManual'], ['No FDA label found', 'err.noFda'], ['Administrator accounts cannot be deleted', 'err.deleteAdmin'],
]

function localized(e: ApiError): string | null {
  if (!translate) return null
  const d = (typeof e.detail === 'object' && e.detail ? e.detail : {}) as { code?: string; required_plan?: string }
  if (e.code === 'upgrade_required') return translate('err.upgrade', { plan: d.required_plan ?? 'PRO' })
  if (e.code === 'quota_exceeded') return translate('err.quota')
  if (e.code === 'email_not_verified') return translate('err.emailNotVerified')
  const known = KNOWN.find(([prefix]) => e.message.startsWith(prefix))
  if (known) return translate(known[1])
  if (translateLang === 'en') return null  // English readers keep the server's own (more specific) wording for the generic cases below
  // anything the server worded in English and this list does not know is still shown in the learner's language, by what kind of refusal it was
  if (e.status === 429) return translate('err.rateLimit')
  if (e.status === 401) return translate('err.notAuth')
  if (e.status === 403) return translate('err.forbidden')
  if (e.status === 404) return translate('err.notFound')
  if (e.status === 409) return translate('err.conflict')
  if (e.status === 400 || e.status === 422) return translate('err.invalid')
  if (e.status >= 500) return translate('err.server')
  return null
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    const local = localized(e)
    if (local) return local
    const d = e.detail as { message?: string; issues?: string[]; problems?: string[] } | string
    if (typeof d === 'object' && d?.issues?.length) return d.issues.join(' ')
    if (typeof d === 'object' && d?.problems?.length) return d.problems.join(' ')
    if (Array.isArray(e.detail)) return (e.detail as { msg?: string }[]).map((x) => x.msg).filter(Boolean).join(' ')
    return e.message
  }
  if (translate && e instanceof TypeError) return translate('err.network')
  return e instanceof Error ? e.message : translate ? translate('err.generic') : 'Unexpected error'
}
