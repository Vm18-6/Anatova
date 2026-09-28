import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { Entitlements, Plan } from '../api/types'
import { Alert, Badge, Bar, Icon, Loading, Modal, PageHeader, useAsync, useToast } from '../components/ui'
import type { Key } from '../i18n/dictionary'
import { useAuth, useT } from '../state/app'

interface PlanInfo { plan: Plan; price: string; tagline: string; highlights: string[]; features: { key: string; label: string }[] }
interface BillingState {
  status: string; plan: Plan; provider: string | null; renews_at: string | null; cancel_at_period_end: boolean; grace_until: string | null; manageable: boolean
  provider_enabled: boolean; mode: string; provider_name: string | null
}
type ContactChannel = 'telegram' | 'whatsapp' | 'email'
interface ManualBillingConfig { contacts: Partial<Record<ContactChannel, string>>; prices_rub: { PRO: string | null; PREMIUM: string | null } }
interface ManualRequest { id: string; plan: Plan; status: string; contact_channel: ContactChannel; created_at: string }
interface Data {
  current: Entitlements & { status: string; source: string }; billing: BillingState; plans: PlanInfo[]; payments_mode: string; planned_features: string[]
  manual_billing: ManualBillingConfig; manual_request: ManualRequest | null
}
const RANK: Record<Plan, number> = { FREE: 0, PRO: 1, PREMIUM: 2 }
const fmtDate = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' }) : '')

export default function Subscription() {
  const t = useT()
  const toast = useToast()
  const { reload, user } = useAuth()
  const [params, setParams] = useSearchParams()
  const { data, loading, error, reload: refetch } = useAsync(() => api.get<Data>('/subscription'), [])
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [waiting, setWaiting] = useState<'checkout' | 'change' | null>(null)
  const baseline = useRef<string>('')
  const checkout = params.get('checkout')
  const [manualPlan, setManualPlan] = useState<Plan | null>(null)
  const [manualChannel, setManualChannel] = useState<ContactChannel | ''>('')
  const [manualMsg, setManualMsg] = useState('')
  const [manualBusy, setManualBusy] = useState(false)
  const [manualErr, setManualErr] = useState('')
  const [manualSent, setManualSent] = useState(false)

  const signature = (d: Data | null) => (d ? `${d.billing.plan}|${d.billing.status}|${d.billing.cancel_at_period_end}` : '')

  // Returning from the provider's checkout is NOT proof of payment: poll until the webhook has changed the subscription.
  useEffect(() => {
    if (checkout === 'success' && data && !waiting) { baseline.current = signature(data); setWaiting('checkout') }
  }, [checkout, data, waiting])
  useEffect(() => {
    if (!waiting) return
    let n = 0
    const h = setInterval(async () => {
      n += 1
      try {
        const d = await api.get<Data>('/subscription')
        if (signature(d) !== baseline.current) { clearInterval(h); setWaiting(null); setParams({}, { replace: true }); toast(t('sub.confirmed')); await reload(); refetch() }
      } catch { /* keep polling */ }
      if (n >= 30) { clearInterval(h); setWaiting(null) }
    }, 2000)
    return () => clearInterval(h)
  }, [waiting]) // eslint-disable-line react-hooks/exhaustive-deps

  const act = useCallback(async (key: string, fn: () => Promise<unknown>, after?: () => void) => {
    setBusy(key); setErr('')
    try { await fn(); after?.() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(null) }
  }, [])

  if (loading && !data) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>
  const b = data.billing
  const cur = data.current.plan
  const admin = user?.role === 'admin'
  const simulated = data.payments_mode === 'simulated'
  const online = b.provider_enabled
  const hasProviderSub = !!b.provider && b.status !== 'none' && !['canceled', 'refunded', 'expired'].includes(b.status)

  const goCheckout = (plan: Plan) => act(`co-${plan}`, async () => { const r = await api.post<{ url: string }>('/billing/checkout', { plan }); window.location.assign(r.url) })
  const switchPlan = (plan: Plan) => act(`sw-${plan}`, () => api.post('/billing/change-plan', { plan }), () => { baseline.current = signature(data); setWaiting('change'); toast(t('sub.pending')) })
  const manage = () => act('portal', async () => { const r = await api.post<{ url: string }>('/billing/portal'); window.location.assign(r.url) })
  const cancel = () => { if (confirm(t('sub.confirmCancel'))) void act('cancel', () => api.post('/billing/cancel', { at_period_end: true }), () => { baseline.current = signature(data); setWaiting('change'); toast(t('sub.pending')) }) }
  const resume = () => act('resume', () => api.post('/billing/resume'), () => { baseline.current = signature(data); setWaiting('change'); toast(t('sub.pending')) })
  const simulate = (plan: Plan) => act(`sim-${plan}`, () => api.post('/subscription/change', { plan }), async () => { await reload(); refetch() })

  const contacts = Object.entries(data.manual_billing.contacts) as [ContactChannel, string][]
  const openManual = (plan: Plan) => { setManualPlan(plan); setManualChannel(contacts[0]?.[0] ?? ''); setManualMsg(''); setManualErr(''); setManualSent(false) }
  const closeManual = () => setManualPlan(null)
  const submitManual = async () => {
    if (!manualPlan || !manualChannel) return
    setManualBusy(true); setManualErr('')
    try { await api.post('/billing/manual/request', { plan: manualPlan, preferred_contact: manualChannel, message: manualMsg.trim() }); setManualSent(true); refetch() }
    catch (e) { setManualErr(errorMessage(e)) } finally { setManualBusy(false) }
  }
  const contactHref = (ch: ContactChannel, value: string) => (ch === 'email' ? `mailto:${value}` : value)
  const contactLabel: Record<ContactChannel, string> = { telegram: 'Telegram', whatsapp: 'WhatsApp', email: 'Email' }

  const statusTone = b.status === 'active' || b.status === 'trialing' ? 'ok' : b.status === 'past_due' ? 'warn' : 'bad'
  const statusText = t(`sub.status.${b.status}` as Key)
  const renewLine = b.status === 'past_due' && b.grace_until ? t('sub.accessUntil', { date: fmtDate(b.grace_until) })
    : b.cancel_at_period_end && b.renews_at ? t('sub.cancelsOn', { date: fmtDate(b.cancel_at_period_end ? b.renews_at : null) })
      : b.renews_at && (b.status === 'active' || b.status === 'trialing') ? t('sub.renews', { date: fmtDate(b.renews_at) }) : ''

  return (
    <>
      <PageHeader title={t('sub.title')} sub={`${t('sub.current')}: ${admin ? 'ADMIN (all features)' : cur}`} />
      {simulated && <Alert tone="warn">{t('sub.simulated')}</Alert>}
      {!simulated && !online && !admin && <Alert tone="warn">{t('sub.notEnabled')}</Alert>}
      {online && b.mode === 'test' && <Alert tone="warn">{t('sub.testMode')}</Alert>}
      {checkout === 'cancelled' && <Alert>{t('sub.checkoutCancelled')}</Alert>}
      {waiting && <Alert tone="ok"><span className="row" style={{ gap: '.5rem' }}><span className="spinner" /> {waiting === 'checkout' ? t('sub.waiting') : t('sub.pending')}</span></Alert>}
      {b.status === 'past_due' && <Alert tone="error">{t('sub.pastDueNote')}</Alert>}
      {data.manual_request && <Alert tone="ok">{t('sub.manualPending')} ({data.manual_request.plan})</Alert>}
      {err && <Alert tone="error">{err}</Alert>}

      {b.provider && (
        <div className="card mt" aria-label="billing status">
          <div className="row between">
            <div className="row"><h3 style={{ margin: 0 }}>{cur}</h3><Badge tone={statusTone}>{statusText}</Badge>{b.mode === 'test' && <Badge tone="warn">test</Badge>}</div>
            <div className="row">
              {b.manageable && <button className="btn" onClick={() => void manage()} disabled={busy !== null}>{busy === 'portal' ? t('common.loading') : t('sub.manage')}</button>}
              {hasProviderSub && (b.cancel_at_period_end
                ? <button className="btn" onClick={() => void resume()} disabled={busy !== null}>{t('sub.resume')}</button>
                : <button className="btn danger" onClick={cancel} disabled={busy !== null}>{t('sub.cancel')}</button>)}
            </div>
          </div>
          {renewLine && <p className="muted mt-s" style={{ margin: 0 }}><Icon name="calendar" size={14} /> {renewLine}</p>}
          <p className="tiny muted" style={{ margin: '.4rem 0 0' }}>{t('sub.provider')}: {b.provider}</p>
        </div>
      )}

      <div className="grid g3 mt mb">
        {data.plans.map((p) => {
          const isCurrent = p.plan === cur
          const higher = RANK[p.plan] > RANK[cur]
          return (
            <div key={p.plan} className={`card plan-card ${isCurrent ? 'current' : ''}`}>
              <div className="row between"><h2 style={{ margin: 0 }}>{p.plan}</h2>{isCurrent && <Badge tone="brand">{t('sub.current')}</Badge>}</div>
              <div><span className="price">${p.price}</span> <span className="muted">{t('sub.perMonth')}</span></div>
              <p className="muted small">{p.tagline}</p>
              <ul className="small">{p.highlights.map((h) => <li key={h}>{h}</li>)}</ul>
              <div style={{ marginTop: 'auto' }}>
                {isCurrent ? <button className="btn" disabled>{t('sub.current')}</button>
                  : p.plan === 'FREE' ? <p className="tiny muted" style={{ margin: 0 }}>{hasProviderSub ? t('sub.freeNote') : ''}</p>
                    : simulated ? <button className={`btn ${higher ? 'primary' : ''}`} disabled={busy !== null} onClick={() => void simulate(p.plan)}>{higher ? t('common.upgrade') : t('sub.choose')}</button>
                      : !online ? (
                        data.manual_request && data.manual_request.plan === p.plan ? <button className="btn" disabled>{t('sub.manualPending')}</button>
                          : contacts.length > 0 ? <button className="btn primary" disabled={busy !== null} onClick={() => openManual(p.plan)}>{t('sub.manualCta')}</button>
                            : <button className="btn" disabled>{t('common.upgrade')}</button>
                      )
                        : hasProviderSub && (b.status === 'active' || b.status === 'trialing') ? <button className={`btn ${higher ? 'primary' : ''}`} disabled={busy !== null || !!waiting} onClick={() => void switchPlan(p.plan)}>{busy === `sw-${p.plan}` ? t('common.loading') : t('sub.changePlan')}</button>
                          : <button className="btn primary" disabled={busy !== null || !!waiting || b.status === 'past_due'} onClick={() => void goCheckout(p.plan)}>{busy === `co-${p.plan}` ? t('common.loading') : t('common.upgrade')}</button>}
              </div>
            </div>
          )
        })}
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

      {manualPlan && (
        <Modal title={t('sub.manualTitle')} onClose={closeManual}>
          {manualSent ? (
            <div className="col"><Alert tone="ok">{t('sub.manualSubmitted')}</Alert><div className="row end"><button className="btn primary" onClick={closeManual}>{t('common.close')}</button></div></div>
          ) : (
            <div className="col">
              <p><strong>{manualPlan}</strong>{(manualPlan === 'PRO' ? data.manual_billing.prices_rub.PRO : data.manual_billing.prices_rub.PREMIUM) && (
                <span className="muted small"> - {t('sub.manualPriceNote', { price: (manualPlan === 'PRO' ? data.manual_billing.prices_rub.PRO : data.manual_billing.prices_rub.PREMIUM) ?? '' })}</span>
              )}</p>
              {manualErr && <Alert tone="error">{manualErr}</Alert>}
              {contacts.length === 0 ? <Alert tone="warn">{t('sub.manualNoContact')}</Alert> : (
                <div className="field">
                  <label>{t('sub.manualContact')}</label>
                  <div className="row" style={{ flexWrap: 'wrap' }}>
                    {contacts.map(([ch, value]) => (
                      <a key={ch} href={contactHref(ch, value)} target="_blank" rel="noreferrer" className={`btn sm ${manualChannel === ch ? 'primary' : ''}`}
                        onClick={() => setManualChannel(ch)}>{contactLabel[ch]}</a>
                    ))}
                  </div>
                </div>
              )}
              <label className="field">{t('sub.manualMessage')}<textarea className="input" rows={3} maxLength={500} value={manualMsg} onChange={(e) => setManualMsg(e.target.value)} /></label>
              <p className="tiny muted">{t('sub.manualNote')}</p>
              <div className="row end"><button className="btn" onClick={closeManual}>{t('common.cancel')}</button>
                <button className="btn primary" disabled={manualBusy || !manualChannel} onClick={() => void submitManual()}>{manualBusy ? t('common.loading') : t('sub.manualSend')}</button></div>
            </div>
          )}
        </Modal>
      )}
    </>
  )
}
