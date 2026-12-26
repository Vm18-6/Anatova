import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useAuth, useLoadingLabel, useT, useUi, LANGS } from '../state/app'
import type { Plan } from '../api/types'
import type { Key } from '../i18n/dictionary'

const P: Record<string, string> = {
  home: 'M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10', chat: 'M21 12a8 8 0 0 1-11.6 7.1L3 21l1.9-5.4A8 8 0 1 1 21 12z', search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM21 21l-4.3-4.3',
  flask: 'M9 3h6M10 3v6L4.5 19a1.5 1.5 0 0 0 1.3 2.2h12.4a1.5 1.5 0 0 0 1.3-2.2L14 9V3', list: 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01', book: 'M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19V5',
  check: 'M4 12l5 5L20 6', clipboard: 'M9 4h6l1 2h3v15H5V6h3zM9 12h6M9 16h6', heart: 'M12 21s-8-5.3-8-11a4.5 4.5 0 0 1 8-2.8A4.5 4.5 0 0 1 20 10c0 5.7-8 11-8 11z', stetho: 'M6 3v6a4 4 0 0 0 8 0V3M10 13v3a5 5 0 0 0 10 0v-2M20 12a2 2 0 1 0 0 4 2 2 0 0 0 0-4z',
  cards: 'M3 7h13v13H3zM8 3h13v13', calendar: 'M4 6h16v15H4zM4 10h16M8 3v4M16 3v4', chart: 'M4 20V4M4 20h16M8 16v-5M12 16V8M16 16v-3', pill: 'M10.5 20.5a5 5 0 0 1-7-7l10-10a5 5 0 0 1 7 7zM8.5 8.5l7 7', user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0', cog: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19 12l2-1-2-4-2 1-2-1-.5-2h-4L10 7 8 8 6 7 4 11l2 1v2l-2 1 2 4 2-1 2 1 .5 2h4l.5-2 2-1 2 1 2-4-2-1z',
  card: 'M3 6h18v12H3zM3 10h18', shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z', lock: 'M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3', menu: 'M4 6h16M4 12h16M4 18h16', sun: 'M12 4V2M12 22v-2M4 12H2M22 12h-2M6 6L4.6 4.6M19.4 19.4L18 18M6 18l-1.4 1.4M19.4 4.6L18 6M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z', moon: 'M21 13A9 9 0 1 1 11 3a7 7 0 0 0 10 10z',
  send: 'M22 2L11 13M22 2l-7 20-4-9-9-4z', copy: 'M9 9h11v11H9zM5 15V4h11', refresh: 'M20 12a8 8 0 1 1-2.3-5.7M20 4v5h-5', thumbup: 'M7 22V11M7 11l4-8a2.5 2.5 0 0 1 3 3l-1 4h6a2 2 0 0 1 2 2.3l-1.2 7A2 2 0 0 1 17.8 21H7', thumbdown: 'M7 2v11M7 13l4 8a2.5 2.5 0 0 0 3-3l-1-4h6a2 2 0 0 0 2-2.3l-1.2-7A2 2 0 0 0 17.8 3H7',
  bookmark: 'M6 3h12v18l-6-4-6 4z', trash: 'M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14', mic: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3', speaker: 'M4 9v6h4l5 4V5L8 9zM16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11', plus: 'M12 5v14M5 12h14', x: 'M6 6l12 12M18 6L6 18',
  link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1', file: 'M6 3h8l4 4v14H6zM14 3v5h5', logout: 'M10 4H5v16h5M16 8l4 4-4 4M20 12H9', alert: 'M12 3l10 18H2zM12 10v5M12 18h.01', star: 'M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z', clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2', globe: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18',
}
export type IconName = keyof typeof P

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={{ flex: 'none' }}><path d={P[name]} /></svg>
}

export function Spinner() { return <span className="spinner" role="status" aria-label={useLoadingLabel()} /> }
export const Loading = () => { const t = useT(); return <div className="empty"><Spinner /> <span style={{ marginInlineStart: 8 }}>{t('common.loading')}</span></div> }
export const Empty = ({ children }: { children?: ReactNode }) => { const t = useT(); return <div className="empty">{children ?? t('common.empty')}</div> }
export const Badge = ({ children, tone = '' }: { children: ReactNode; tone?: '' | 'brand' | 'ok' | 'warn' | 'bad' | 'blue' }) => <span className={`badge ${tone}`}>{children}</span>
export const Alert = ({ children, tone = '' }: { children: ReactNode; tone?: '' | 'error' | 'warn' | 'ok' }) => <div className={`alert ${tone}`} role={tone === 'error' ? 'alert' : undefined}>{children}</div>

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (t: T) => void }) {
  return <div className="tabs" role="tablist">{tabs.map((x) => <button key={x.id} type="button" role="tab" aria-selected={value === x.id} className={`tab ${value === x.id ? 'active' : ''}`} onClick={() => onChange(x.id)}>{x.label}</button>)}</div>
}

export function Modal({ title, onClose, children, wide = false }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  useEffect(() => { const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose(); window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h) }, [onClose])
  return <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}><div className={`modal${wide ? ' wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}><div className="row between mb"><h2 style={{ margin: 0 }}>{title}</h2><button className="btn icon ghost" onClick={onClose} aria-label="close"><Icon name="x" /></button></div>{children}</div></div>
}

// ------------------------------------------------------------ toasts
const ToastCtx = createContext<(m: string) => void>(() => {})
export const useToast = () => useContext(ToastCtx)
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; m: string }[]>([])
  const push = useCallback((m: string) => { const id = Date.now() + Math.random(); setItems((s) => [...s, { id, m }]); setTimeout(() => setItems((s) => s.filter((x) => x.id !== id)), 3500) }, [])
  return <ToastCtx.Provider value={push}>{children}<div className="toasts" aria-live="polite">{items.map((i) => <div key={i.id} className="toast">{i.m}</div>)}</div></ToastCtx.Provider>
}

// ------------------------------------------------------------ language + theme
export function LangSwitch() {
  const { lang, setLang, t } = useUi()
  const { user } = useAuth()
  return (
    <select className="input" style={{ width: 'auto', minHeight: 36, paddingBlock: 4 }} aria-label={t('a11y.language')} value={lang} onChange={async (e) => {
      const l = e.target.value as typeof lang
      setLang(l)
      if (user) { try { const { api } = await import('../api/client'); await api.put('/profile', { language: l }) } catch { /* local switch still applies */ } }
    }}>
      {LANGS.map((l) => <option key={l.code} value={l.code}>{l.native}</option>)}
    </select>
  )
}
export function ThemeSwitch() {
  const { theme, setTheme, t } = useUi()
  const next = theme === 'dark' ? 'light' : 'dark'
  const nextName = t(`common.${next}` as Key)
  return <button className="btn icon ghost" aria-label={t('a11y.themeTo', { mode: nextName })} title={nextName} onClick={() => setTheme(next)}><Icon name={theme === 'dark' ? 'sun' : 'moon'} /></button>
}

/** Honest notice on screens that show study material, which is machine-translated for learners who use another interface language. */
export function ContentNote() {
  const { lang, t } = useUi()
  if (lang === 'en' || lang === 'ar') return null
  return <p className="tiny muted" role="note" style={{ margin: '0 0 .6rem' }}>{t('content.autoTranslated')}</p>
}

/** Visible on study screens independently of the language and translation notes. */
export function StudySafetyNotice() {
  const { lang, t } = useUi()
  return <div className="study-safety" role="note"><p>{t('study.safety')}</p>{lang === 'ar' && <p>{t('study.arabicUi')}</p>}</div>
}

// ------------------------------------------------------------ entitlement gate
export function Gate({ feature, plan, label, labelKey, children }: { feature: string; plan: Plan; label?: string; labelKey?: Key; children: ReactNode }) {
  const { has } = useAuth()
  const t = useT()
  if (has(feature)) return <>{children}</>
  return (
    <div className="card gate">
      <div className="logo" style={{ margin: '0 auto 1rem' }}><Icon name="lock" size={20} /></div>
      <h2>{t('gate.title', { plan })}</h2>
      <p className="muted">{t('gate.body', { feature: labelKey ? t(labelKey) : (label ?? feature) })}</p>
      <Link className="btn primary" to="/subscription">{t('common.upgrade')}</Link>
    </div>
  )
}

export function PageHeader({ title, sub, actions }: { title: string; sub?: string; actions?: ReactNode }) {
  return <div className="row between mb"><div><h1 style={{ margin: 0 }}>{title}</h1>{sub && <p className="muted" style={{ margin: '.25rem 0 0' }}>{sub}</p>}</div>{actions && <div className="row">{actions}</div>}</div>
}

export function Bar({ value, tone = '' }: { value: number; tone?: '' | 'warn' | 'bad' }) {
  const pct = Math.max(0, Math.min(100, value * 100))
  return <div className={`bar ${tone}`} role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${pct}%` }} /></div>
}
export const masteryTone = (v: number) => (v >= 0.7 ? '' : v >= 0.45 ? 'warn' : 'bad') as '' | 'warn' | 'bad'
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? '-' : `${Math.round(v * 100)}%`)

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>({ data: null, error: null, loading: true })
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let live = true
    setState((s) => ({ ...s, loading: true, error: null }))
    fn().then((data) => live && setState({ data, error: null, loading: false })).catch((e: unknown) => live && setState({ data: null, error: e instanceof Error ? e.message : String(e), loading: false }))
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])
  return useMemo(() => ({ ...state, reload: () => setTick((x) => x + 1) }), [state])
}

export const tk = (k: string) => k as Key
