import { useState } from 'react'
import { api } from '../api/client'
import { Alert, Bar, Loading, pct, useAsync } from '../components/ui'

// The administrator's growth numbers (counts of accounts, no personal data). English only (an internal tool).

interface Report {
  days: number; cohort: number; active: { today: number; week: number; month: number }
  funnel: { step: string; users: number; rate: number | null; of?: number }[]
  features: { feature: string; users: number; events: number }[]
  signups: { date: string; count: number }[]
  plans: Record<string, number>
}

export function GrowthTab() {
  const [days, setDays] = useState(30)
  const { data, loading, error } = useAsync(() => api.get<Report>('/admin/growth', { days }), [days])
  if (loading && !data) return <Loading />
  if (!data) return <Alert tone="error">{error}</Alert>
  const max = Math.max(1, ...data.signups.map((s) => s.count))
  const topFeature = Math.max(1, ...data.features.map((f) => f.users))
  return (
    <div className="col">
      <div className="row between">
        <p className="small muted" style={{ margin: 0, maxWidth: 640 }}>Counts of accounts, from the tables that already exist: nothing here identifies a person. The funnel follows the accounts that signed up in the period.</p>
        <label className="row small" style={{ gap: '.4rem' }}>Period<select className="input" style={{ minHeight: 32, paddingBlock: 2 }} value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 14, 30, 60, 90].map((d) => <option key={d} value={d}>{d} days</option>)}</select></label>
      </div>
      <div className="grid g3">
        <div className="card stat"><span className="v">{data.active.today}</span><span className="l">Active today</span></div>
        <div className="card stat"><span className="v">{data.active.week}</span><span className="l">Active in 7 days</span></div>
        <div className="card stat"><span className="v">{data.active.month}</span><span className="l">Active in 30 days</span></div>
      </div>
      <div className="card"><h3>Funnel ({data.cohort} sign-ups in {data.days} days)</h3>
        <div className="col" style={{ gap: '.7rem' }}>{data.funnel.map((f) => (
          <div key={f.step}>
            <div className="row between small"><span>{f.step}</span><span><strong>{f.users}</strong>{f.of !== undefined ? ` of ${f.of}` : ''} <span className="muted">{f.rate == null ? '-' : pct(f.rate)}</span></span></div>
            <Bar value={f.rate ?? 0} />
          </div>
        ))}</div>
      </div>
      <div className="grid g2">
        <div className="card"><h3>What is used (accounts in the period)</h3>
          {data.features.length === 0 ? <p className="muted">Nothing yet.</p> : <div className="col" style={{ gap: '.6rem' }}>{data.features.map((f) => (
            <div key={f.feature}><div className="row between small"><span>{f.feature}</span><span><strong>{f.users}</strong> <span className="muted">({f.events} actions)</span></span></div><Bar value={f.users / topFeature} /></div>
          ))}</div>}
        </div>
        <div className="card"><h3>Sign-ups per day</h3>
          <div className="row" style={{ alignItems: 'flex-end', gap: 2, height: 90, flexWrap: 'nowrap' }} role="img" aria-label="Sign-ups per day">{data.signups.map((s) => <div key={s.date} title={`${s.date}: ${s.count}`} style={{ flex: 1, minWidth: 2, height: `${Math.max(2, (s.count / max) * 100)}%`, background: 'var(--brand)', opacity: s.count ? 1 : 0.25, borderRadius: 2 }} />)}</div>
          <h3 className="mt">Plans now</h3>
          <div className="row" style={{ flexWrap: 'wrap' }}>{Object.entries(data.plans).map(([p, n]) => <span key={p} className="badge">{p}: {n}</span>)}</div>
        </div>
      </div>
    </div>
  )
}
