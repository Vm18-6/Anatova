import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import type { Entitlements, Plan } from '../api/types'
import { Alert, Badge, Bar, Icon, Loading, PageHeader, useAsync, useToast } from '../components/ui'
import { useAuth, useT } from '../state/app'

interface PlanInfo { plan: Plan; price: string; tagline: string; highlights: string[]; features: { key: string; label: string }[] }
interface Data { current: Entitlements & { status: string; source: string }; plans: PlanInfo[]; payments_mode: string; planned_features: string[] }
const RANK: Record<Plan, number> = { FREE: 0, PRO: 1, PREMIUM: 2 }

export default function Subscription() {
  const t = useT()
  const toast = useToast()
  const { reload, user } = useAuth()
  const { data, loading, error, reload: refetch } = useAsync(() => api.get<Data>('/subscription'), [])
  const [busy, setBusy] = useState<Plan | null>(null)
  const [err, setErr] = useState('')
  if (loading && !data) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>
  const cur = data.current.plan
  const admin = user?.role === 'admin'

  const change = async (plan: Plan) => {
    setBusy(plan); setErr('')
    try { await api.post('/subscription/change', { plan }); await reload(); refetch(); toast(`${plan}`) } catch (e) { setErr(errorMessage(e)) } finally { setBusy(null) }
  }
  return (
    <>
      <PageHeader title={t('sub.title')} sub={`${t('sub.current')}: ${admin ? 'ADMIN (all features)' : cur}`} />
      {data.payments_mode === 'simulated' && <Alert tone="warn">{t('sub.simulated')}</Alert>}
      {err && <Alert tone="error">{err}</Alert>}
      <div className="grid g3 mt mb">
        {data.plans.map((p) => (
          <div key={p.plan} className={`card plan-card ${p.plan === cur ? 'current' : ''}`}>
            <div className="row between"><h2 style={{ margin: 0 }}>{p.plan}</h2>{p.plan === cur && <Badge tone="brand">{t('sub.current')}</Badge>}</div>
            <div><span className="price">${p.price}</span> <span className="muted">{t('sub.perMonth')}</span></div>
            <p className="muted small">{p.tagline}</p>
            <ul className="small">{p.highlights.map((h) => <li key={h}>{h}</li>)}</ul>
            <div style={{ marginTop: 'auto' }}>
              {p.plan === cur ? <button className="btn" disabled>{t('sub.current')}</button>
                : <button className={`btn ${RANK[p.plan] > RANK[cur] ? 'primary' : ''}`} disabled={busy !== null || data.payments_mode !== 'simulated'} onClick={() => void change(p.plan)}>{busy === p.plan ? t('common.loading') : RANK[p.plan] > RANK[cur] ? t('common.upgrade') : t('sub.choose')}</button>}
            </div>
          </div>))}
      </div>
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <div className="card"><h3>{t('sub.usage')}</h3>
          <div className="col" style={{ gap: '.7rem' }}>{Object.entries(data.current.quotas).map(([k, q]) => <div key={k}><div className="row between small"><span>{k.replaceAll('_', ' ')}</span><Badge>{q.used}/{q.limit ?? '∞'}</Badge></div>{q.limit ? <Bar value={q.used / q.limit} tone={q.used / q.limit > 0.85 ? 'bad' : ''} /> : null}</div>)}</div>
        </div>
        <div className="card"><h3>{t('nav.subscription')}</h3>
          <ul className="checklist small">{data.plans.find((p) => p.plan === 'PREMIUM')?.features.map((f) => { const on = data.current.features.includes(f.key); return <li key={f.key}><span style={{ color: on ? 'var(--ok)' : 'var(--muted)' }}><Icon name={on ? 'check' : 'lock'} size={15} /></span>{f.label}</li> })}</ul>
          {data.planned_features.length > 0 && <><h4 className="mt">{t('sub.planned')}</h4><div className="row">{data.planned_features.map((f) => <Badge key={f}>{f}</Badge>)}</div></>}
        </div>
      </div>
    </>
  )
}
