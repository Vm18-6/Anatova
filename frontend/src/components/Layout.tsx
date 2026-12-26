import { LEGAL_PUBLIC } from '../legal-public'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth, useT, useUi } from '../state/app'
import type { Key } from '../i18n/dictionary'
import { Avatar } from './Avatar'
import { LegalLinks } from './LegalLinks'
import { VerifyBanner } from './VerifyBanner'
import { Icon, LangSwitch, StudySafetyNotice, ThemeSwitch, type IconName } from './ui'
import { chatEnabled } from '../features'

interface Item { to: string; key: Key; icon: IconName; feature?: string }
const GROUPS: { label: Key; items: Item[]; secondary?: boolean }[] = [
  { label: 'nav.learn', items: [
    { to: '/dashboard', key: 'nav.dashboard', icon: 'home' }, { to: '/subjects', key: 'nav.subjects', icon: 'book' }, { to: '/daily', key: 'nav.daily', icon: 'calendar', feature: 'daily' },
  ] },
  { label: 'nav.moreStudy', secondary: true, items: [
    { to: '/tutor', key: 'nav.tutor', icon: 'chat', feature: 'chat' }, { to: '/search', key: 'nav.search', icon: 'search', feature: 'search' },
    { to: '/research', key: 'nav.research', icon: 'flask', feature: 'research' }, { to: '/conversations', key: 'nav.conversations', icon: 'list', feature: 'chat_history' }, { to: '/drugs', key: 'nav.drugs', icon: 'pill', feature: 'sources' }, { to: '/lessons', key: 'nav.lessons', icon: 'book' }, { to: '/fsp', key: 'nav.fsp', icon: 'globe' },
    { to: '/challenge', key: 'nav.challenge', icon: 'chart', feature: 'challenge' }, { to: '/groups', key: 'nav.groups', icon: 'user', feature: 'groups' } ] },
  { label: 'nav.practice', items: [
    { to: '/mcq', key: 'nav.mcq', icon: 'check', feature: 'question_bank' }, { to: '/exams', key: 'nav.exams', icon: 'clipboard', feature: 'exams' },
    { to: '/cases', key: 'nav.cases', icon: 'heart', feature: 'cases' }, { to: '/osce', key: 'nav.osce', icon: 'stetho', feature: 'osce' },
    { to: '/notebook', key: 'nav.notebook', icon: 'clipboard', feature: 'notebook' }, { to: '/flashcards', key: 'nav.flashcards', icon: 'cards', feature: 'flashcards' } ] },
  { label: 'nav.plan_group', items: [ { to: '/plan', key: 'nav.plan', icon: 'calendar', feature: 'study_plan' }, { to: '/progress', key: 'nav.progress', icon: 'chart', feature: 'progress' } ] },
  { label: 'nav.account', items: [ { to: '/invite', key: 'nav.invite', icon: 'user', feature: 'referral' }, { to: '/profile', key: 'nav.profile', icon: 'user' }, { to: '/settings', key: 'nav.settings', icon: 'cog' }, { to: '/subscription', key: 'nav.subscription', icon: 'card' }, { to: '/feedback', key: 'nav.feedback', icon: 'chat' } ] },
]

export default function Layout() {
  const { user, has, logout } = useAuth()
  const t = useT()
  const { lang } = useUi()
  const [open, setOpen] = useState(false)
  const nav = useNavigate()
  const loc = useLocation()
  const close = () => setOpen(false)
  useEffect(() => {  // the friend code kept from the invitation link is claimed once, after the first sign-in
    let code: string | null = null
    try { code = localStorage.getItem('anatova-ref') } catch { /* no storage */ }
    if (!code || !user) return
    void api.post('/referrals/claim', { code }).catch(() => undefined).finally(() => { try { localStorage.removeItem('anatova-ref') } catch { /* no storage */ } })
  }, [user?.id])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (loc.pathname !== '/feedback') { try { sessionStorage.setItem('anatova-last-page', loc.pathname) } catch { /* private window: the report simply has no page */ } } }, [loc.pathname])
  const base = chatEnabled() ? [...GROUPS] : GROUPS.map((g) => ({ ...g, items: g.items.filter((i) => i.to !== '/tutor' && i.to !== '/conversations') }))  // the chat is switched off (src/features.ts)
  base.sort((a, b) => Number(!!a.secondary) - Number(!!b.secondary))
  const groups = user?.role === 'admin' ? [...base, { label: 'nav.admin' as Key, items: [{ to: '/admin', key: 'nav.admin' as Key, icon: 'shield' as IconName }] }]
    : user?.role === 'editor' ? [...base, { label: 'nav.admin' as Key, items: [{ to: '/editor', key: 'nav.editor' as Key, icon: 'shield' as IconName }] }] : base
  return (
    <div className="app">
      <aside className={`sidebar ${open ? 'open' : ''}`} aria-label={t('a11y.mainNav')}>
        <Link to="/dashboard" className="brand" onClick={close}><span className="logo"><Icon name="stetho" size={20} /></span>{t('app.name')}</Link>
        {groups.map((g) => {
          const links = g.items.map((i) => (
              <NavLink key={i.to} to={i.to} className={({ isActive }) => `nav-link ${isActive || (i.to !== '/dashboard' && loc.pathname.startsWith(i.to)) ? 'active' : ''}`} onClick={close}>
                <Icon name={i.icon} /> <span>{t(i.key)}</span>
                {i.feature && !has(i.feature) && <span className="lock" title={t('a11y.upgrade')}><Icon name="lock" size={14} /></span>}
              </NavLink>
            ))
          return 'secondary' in g && g.secondary
            ? <details key={g.label} open={g.items.some((i) => loc.pathname === i.to) || undefined}><summary className="nav-group" style={{ cursor: 'pointer' }}>{t(g.label)}</summary>{links}</details>
            : <div key={g.label}><div className="nav-group">{t(g.label)}</div>{links}</div>
        })}
        {LEGAL_PUBLIC && <div className="tiny muted side-legal"><LegalLinks /></div>}
      </aside>
      {open && <div className="scrim" onClick={close} />}
      <div className="main">
        <header className="topbar">
          <button className="btn icon ghost burger" aria-label={t('a11y.menu')} onClick={() => setOpen((v) => !v)}><Icon name="menu" /></button>
          <div className="grow" />
          <Link to="/subscription" className="badge brand" title={t('sub.current')}>{user?.entitlements.plan}</Link>
          {user && <Link to="/profile" className="avatar-link" title={t('nav.profile')} aria-label={t('nav.profile')}><Avatar name={user.profile?.full_name ?? ''} email={user.email} src={user.profile?.avatar_url} size={34} /></Link>}
          <LangSwitch /><ThemeSwitch />
          <button className="btn sm" onClick={async () => { await logout(); nav('/') }}><Icon name="logout" size={16} /> <span className="hide-sm">{t('auth.logout')}</span></button>
        </header>
        <main className="content" id="main" key={lang}>  {/* a language change reloads the page content, so study material is fetched again in the new language */}<VerifyBanner />{!/^\/(admin|editor)(\/|$)/.test(loc.pathname) && <StudySafetyNotice />}<Outlet /></main>
      </div>
    </div>
  )
}
