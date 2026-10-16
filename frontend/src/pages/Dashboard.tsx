import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { Dashboard as Dash, Entitlements } from '../api/types'
import { Alert, Badge, Bar, Icon, Loading, PageHeader, pct, useAsync, type IconName } from '../components/ui'
import { useAuth, useFmtDate, useT } from '../state/app'
import type { Key } from '../i18n/dictionary'
import { chatEnabled } from '../features'

interface Summary { entitlements: Entitlements; recent_conversations: { id: string; title: string; updated_at: string }[]; analytics?: Dash }

const ACTIONS: { to: string; k: Key; icon: IconName; feature?: string }[] = [
  { to: '/daily', k: 'nav.daily', icon: 'calendar', feature: 'daily' }, { to: '/challenge', k: 'nav.challenge', icon: 'chart', feature: 'challenge' },
  { to: '/tutor', k: 'nav.tutor', icon: 'chat' }, { to: '/search', k: 'nav.search', icon: 'search', feature: 'search' }, { to: '/mcq', k: 'nav.mcq', icon: 'check', feature: 'question_bank' },
  { to: '/cases', k: 'nav.cases', icon: 'heart', feature: 'cases' }, { to: '/flashcards', k: 'nav.flashcards', icon: 'cards', feature: 'flashcards' }, { to: '/plan', k: 'nav.plan', icon: 'calendar', feature: 'study_plan' },
]

export function MiniChart({ data }: { data: Dash['timeline'] }) {
  const t = useT()
  const fmt = useFmtDate()
  const day = (d: string) => fmt(`${d}T00:00:00`, { day: 'numeric', month: 'short' })
  const max = Math.max(5, ...data.map((d) => d.questions))
  const w = 100 / Math.max(1, data.length)
  return (
    <svg className="chart" viewBox="0 0 100 60" preserveAspectRatio="none" role="img" aria-label={t('dash.chart')}>
      <line className="axis" x1="0" y1="55" x2="100" y2="55" strokeWidth=".4" />
      {data.map((d, i) => (
        <g key={d.date}>
          <rect className="bar-q" x={i * w + w * 0.15} width={w * 0.7} y={55 - (d.questions / max) * 50} height={(d.questions / max) * 50} opacity=".35"><title>{`${day(d.date)}: ${d.questions}`}</title></rect>
          <rect className="bar-c" x={i * w + w * 0.15} width={w * 0.7} y={55 - (d.correct / max) * 50} height={(d.correct / max) * 50}><title>{t('dash.correctTitle', { date: day(d.date), n: d.correct })}</title></rect>
        </g>
      ))}
    </svg>
  )
}

export default function Dashboard() {
  const t = useT()
  const { user, has } = useAuth()
  const { data, loading, error } = useAsync(() => api.get<Summary>('/dashboard/summary', { tz: -new Date().getTimezoneOffset() }), [])
  if (loading) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>
  const a = data.analytics
  const name = user?.profile?.full_name?.split(' ')[0] || user?.email.split('@')[0] || ''
  return (
    <>
      <PageHeader title={t('dash.greeting', { name })} sub={a?.exam.days_left != null ? t('dash.examIn', { days: a.exam.days_left, exam: a.exam.name || '' }) : t('app.tagline')} />
      <div className="grid g3 mb">
        {ACTIONS.filter((x) => chatEnabled() || x.to !== '/tutor').map((x) => (
          <Link key={x.to} to={x.to} className="card tight row" style={{ color: 'inherit' }}>
            <span className="logo"><Icon name={x.icon} /></span><strong className="grow">{t(x.k)}</strong>
            {x.feature && !has(x.feature) && <Icon name="lock" size={16} />}
          </Link>
        ))}
      </div>
      {a && (
        <div className="grid g4 mb">
          <div className="card stat"><span className="v">{a.totals.questions}</span><span className="l">{t('dash.questions')}</span></div>
          <div className="card stat"><span className="v">{pct(a.totals.accuracy)}</span><span className="l">{t('dash.accuracy')}</span></div>
          <div className="card stat"><span className="v">{t('common.hours', { n: Math.round(a.totals.minutes / 60 * 10) / 10 })}</span><span className="l">{t('dash.studytime')}</span></div>
          <div className="card stat"><span className="v">{a.totals.streak_days}</span><span className="l">{t('dash.streak')}</span></div>
        </div>
      )}
      <div className="grid g2">
        {a && <div className="card"><h3>{t('progress.timeline')}</h3><MiniChart data={a.timeline} />{a.today.tasks.length > 0 && <><h3 className="mt">{t('dash.todayPlan')}</h3><ul style={{ paddingInlineStart: '1.1rem', margin: 0 }}>{a.today.tasks.map((x) => <li key={x.id} style={{ textDecoration: x.done ? 'line-through' : 'none' }}>{x.title} <span className="muted small">({x.minutes} {t('common.minutes')})</span></li>)}</ul></>}</div>}
        <div className="card">
          {chatEnabled() && <>
            <h3>{t('dash.recent')}</h3>
            {data.recent_conversations.length === 0 ? <p className="muted">{t('common.empty')}</p> : <div className="col" style={{ gap: '.4rem' }}>{data.recent_conversations.map((c) => <Link key={c.id} to={`/tutor/${c.id}`} className="nav-link" dir="auto"><Icon name="chat" /> <span className="grow">{c.title}</span></Link>)}</div>}
          </>}
          <h3 className="mt">{t('dash.usage')}</h3>
          <div className="col" style={{ gap: '.6rem' }}>
            {Object.entries(data.entitlements.quotas).filter(([k]) => chatEnabled() || k !== 'chat').map(([k, q]) => (
              <div key={k}><div className="row between small"><span>{t(`quota.${k}` as Key)}</span><Badge>{q.used}/{q.limit ?? '∞'}</Badge></div>{q.limit ? <Bar value={q.used / q.limit} tone={q.used / q.limit > 0.85 ? 'bad' : ''} /> : null}</div>
            ))}
          </div>
        </div>
      </div>
    </>
  )
}
