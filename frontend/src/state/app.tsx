import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, refreshSession, setAccessToken, setAuthLostHandler, setErrorTranslator } from '../api/client'
import type { AuthResponse, Lang, Plan, User } from '../api/types'
import { ar, de, en, ru, type Key } from '../i18n/dictionary'
import { setTextLang } from '../i18n/adminTexts'
import { labelFor } from '../i18n/labels'
import { activeLanguage, isActiveLanguage, studyLanguage } from '../i18n/active'

const dicts: Record<Lang, Partial<Record<Key, string>>> = { en, ar, ru, de }
const LANGUAGE_OPTIONS: { code: Lang; label: string; native: string }[] = [
  { code: 'en', label: 'English', native: 'English' }, { code: 'ar', label: 'Arabic', native: 'العربية' },
  { code: 'ru', label: 'Russian', native: 'Русский' }, { code: 'de', label: 'German', native: 'Deutsch' },
]

export const LANGS = LANGUAGE_OPTIONS.filter((l) => isActiveLanguage(l.code))

const safeGet = (k: string) => { try { return localStorage.getItem(k) } catch { return null } }
const safeSet = (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* storage may be unavailable */ } }

// ------------------------------------------------------------------ i18n + theme

interface UiCtx {
  lang: Lang; setLang: (l: Lang) => void; t: (k: Key, vars?: Record<string, string | number>) => string
  /** Display name of built-in study content (topics, case titles, drugs...) in the interface language; other text is returned unchanged. */
  tr: (text: string) => string
  theme: 'light' | 'dark' | 'system'; setTheme: (t: 'light' | 'dark' | 'system') => void; dir: 'ltr' | 'rtl'
}
const Ui = createContext<UiCtx | null>(null)

export function UiProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => activeLanguage(safeGet('anatova-lang')))
  const [theme, setThemeState] = useState<UiCtx['theme']>(() => (safeGet('anatova-theme') as UiCtx['theme']) || 'system')
  const dir: 'ltr' | 'rtl' = lang === 'ar' ? 'rtl' : 'ltr'

  useEffect(() => { document.documentElement.lang = lang; document.documentElement.dir = dir }, [lang, dir])
  useEffect(() => { document.documentElement.dataset.theme = theme }, [theme])

  const setLang = useCallback((l: Lang) => { setLangState(activeLanguage(l)); if (isActiveLanguage(l)) safeSet('anatova-lang', l) }, [])
  const setTheme = useCallback((t: UiCtx['theme']) => { setThemeState(t); safeSet('anatova-theme', t) }, [])
  const t = useCallback((k: Key, vars?: Record<string, string | number>) => {
    let s = dicts[lang][k] ?? en[k] ?? k
    if (vars) for (const [name, v] of Object.entries(vars)) s = s.replaceAll(`{${name}}`, String(v))
    return s
  }, [lang])
  setTextLang(lang)  // the admin console's texts read the language from here (see i18n/adminTexts.ts)
  const tr = useCallback((text: string) => labelFor(text, lang), [lang])
  useEffect(() => { setErrorTranslator(t, studyLanguage(lang)); return () => setErrorTranslator(null) }, [t, lang])
  const value = useMemo(() => ({ lang, setLang, t, tr, theme, setTheme, dir }), [lang, setLang, t, tr, theme, setTheme, dir])
  return <Ui.Provider value={value}>{children}</Ui.Provider>
}

export function useUi(): UiCtx {
  const c = useContext(Ui)
  if (!c) throw new Error('UiProvider missing')
  return c
}
export const useT = () => useUi().t
export const useTr = () => useUi().tr
/** Date formatting in the interface language (month names included). */
export const useFmtDate = () => { const { lang } = useUi(); return useCallback((v: string | Date, opts?: Intl.DateTimeFormatOptions) => new Date(v).toLocaleDateString(lang, opts ?? { dateStyle: 'medium' }), [lang]) }  // '2/1/2027' is February in one country and January in another: always spell the month
/** Label for loading spinners; works even where no UiProvider is mounted. */
export const useLoadingLabel = () => { const c = useContext(Ui); return c ? c.t('a11y.loading') : 'Loading' }

// ------------------------------------------------------------------ auth

interface AuthCtx {
  user: User | null; loading: boolean
  login: (email: string, password: string, captchaToken?: string) => Promise<void>
  googleLogin: (credential: string) => Promise<void>
  register: (data: { email: string; password: string; full_name: string; language: Lang; level: string; captcha_token?: string }) => Promise<void>
  logout: () => Promise<void>; reload: () => Promise<User>
  has: (feature: string) => boolean; plan: Plan
}
const Auth = createContext<AuthCtx | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const { lang, setLang, setTheme } = useUi()
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  const adopt = useCallback((u: User) => {
    setUser(u)
    if (u.profile) { if (isActiveLanguage(u.profile.language)) setLang(u.profile.language); setTheme(u.profile.theme) }
  }, [setLang, setTheme])

  const reload = useCallback(async () => { const updated = await api.get<User>('/auth/me'); adopt(updated); return updated }, [adopt])

  useEffect(() => {
    setAuthLostHandler(() => { setAccessToken(null); setUser(null) })
    void (async () => {
      try { if (await refreshSession()) await reload() } catch { /* not signed in */ } finally { setLoading(false) }
    })()
  }, [reload])

  const login = useCallback(async (email: string, password: string, captchaToken?: string) => {
    const r = await api.post<AuthResponse>('/auth/login', { email, password, ...(captchaToken ? { captcha_token: captchaToken } : {}) })
    setAccessToken(r.access_token); adopt(r.user)
  }, [adopt])
  const googleLogin = useCallback(async (credential: string) => {
    const r = await api.post<AuthResponse>('/auth/google', { credential, language: lang })
    setAccessToken(r.access_token); adopt(r.user)
  }, [adopt, lang])
  const register = useCallback<AuthCtx['register']>(async (data) => {
    const r = await api.post<AuthResponse>('/auth/register', data)
    setAccessToken(r.access_token); adopt(r.user)
  }, [adopt])
  const logout = useCallback(async () => {
    try { await api.post('/auth/logout') } finally { setAccessToken(null); setUser(null) }
  }, [])

  const has = useCallback((f: string) => !!user?.entitlements.features.includes(f), [user])
  const value = useMemo(() => ({ user, loading, login, googleLogin, register, logout, reload, has, plan: (user?.entitlements.plan ?? 'FREE') as Plan }), [user, loading, login, googleLogin, register, logout, reload, has])
  return <Auth.Provider value={value}>{children}</Auth.Provider>
}

export function useAuth(): AuthCtx {
  const c = useContext(Auth)
  if (!c) throw new Error('AuthProvider missing')
  return c
}
