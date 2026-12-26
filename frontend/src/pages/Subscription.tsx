import { LegalLinks } from '../components/LegalLinks'
import { LEGAL_PUBLIC } from '../legal-public'
import { useCallback, useState } from 'react'
import { api, errorMessage } from '../api/client'
import type { Entitlements, Plan } from '../api/types'
import { Alert, Badge, Bar, Icon, Loading, Modal, PageHeader, useAsync } from '../components/ui'
import type { Key } from '../i18n/dictionary'
import { useAuth, useFmtDate, useT } from '../state/app'
import { chatEnabled } from '../features'

interface PlanInfo { plan: Plan; price: string; tagline: string; highlights: string[]; features: { key: string; label: string }[] }
// Billing is manual only: the user requests a plan, pays the admin outside ANATOVA and an admin activates it for N days.
interface BillingState { status: string; plan: Plan; source: string; expires_at: string | null; started_at: string | null }
type ContactChannel = 'telegram' | 'whatsapp' | 'email'
interface Quote { source: string; rate_date: string; plans: Record<'PRO' | 'PREMIUM', { USD: number; RUB: number; EGP: number }> }
interface ManualBillingConfig { daily_fx?: boolean; quote?: Quote | null; preview_only?: boolean; contacts: Partial<Record<ContactChannel, string>>; prices: { PRO: string | null; PREMIUM: string | null } }
interface ManualRequest { id: string; plan: Plan; status: string; contact_channel: ContactChannel; created_at: string }
interface Data {
  current: Entitlements & { status: string; source: string }; billing: BillingState; plans: PlanInfo[]; payments_mode: string; planned_features: string[]
  manual_billing: ManualBillingConfig; manual_requests?: ManualRequest[]; manual_request: ManualRequest | null
}
const RANK: Record<Plan, number> = { FREE: 0, PRO: 1, PREMIUM: 2 }
// What each plan includes, shown in the interface language (the server's English texts are only used by API clients).
const HIGHLIGHTS: Record<Plan, Key[]> = {
  FREE: ['feature.chat', 'feature.chat_history', 'feature.challenge', 'feature.groups', 'feature.daily', 'feature.referral', 'hl.fspPreview', 'hl.language'],
  PRO: ['hl.everythingFree', 'hl.examsBanks', 'hl.adaptive', 'feature.notebook', 'hl.plans', 'hl.searchResearch', 'hl.cited', 'hl.live'],
  PREMIUM: ['hl.everythingPro', 'hl.clinical', 'hl.doctorLang', 'feature.mcq_generate', 'feature.advanced_ai', 'hl.voicePers', 'hl.anatomy'],
}

export default function Subscription() {
  const t = useT()
  const fmtLong = useFmtDate()
  const fmtDate = (iso: string | null) => (iso ? fmtLong(iso, { year: 'numeric', month: 'long', day: 'numeric' }) : '')
  const { reload, user } = useAuth()
  const { data, loading, error, reload: refetch } = useAsync(() => api.get<Data>('/subscription'), [])
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [manualPlan, setManualPlan] = useState<Plan | null>(null)
  const [manualChannel, setManualChannel] = useState<ContactChannel | ''>('')
  const [manualMsg, setManualMsg] = useState('')
  const [manualBusy, setManualBusy] = useState(false)
  const [manualErr, setManualErr] = useState('')
  const [manualSent, setManualSent] = useState(false)
  const [currency, setCurrency] = useState<'RUB' | 'EGP'>('RUB')

  const act = useCallback(async (key: string, fn: () => Promise<unknown>, after?: () => void | Promise<void>) => {
    setBusy(key); setErr('')
    try { await fn(); await after?.() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(null) }
  }, [])

  if (loading && !data) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>
  const b = data.billing
  const cur = data.current.plan
  const admin = user?.role === 'admin'
  const preview = data.manual_billing.preview_only === true
  const simulated = !preview && data.payments_mode === 'simulated'
  const pending = data.manual_requests ?? (data.manual_request ? [data.manual_request] : [])

  const simulate = (plan: Plan) => act(`sim-${plan}`, () => api.post('/subscription/change', { plan }), async () => { await reload(); refetch() })
  const withdraw = (plan: Plan) => { if (confirm(t('sub.manualWithdrawConfirm'))) void act(`withdraw-${plan}`, () => api.post('/billing/manual/request/cancel', {}, { plan }), () => refetch()) }

  const contacts = Object.entries(data.manual_billing.contacts) as [ContactChannel, string][]
  const priceOf = (plan: Plan) => (plan === 'PRO' ? data.manual_billing.prices.PRO : plan === 'PREMIUM' ? data.manual_billing.prices.PREMIUM : null)
  const fx = !preview && data.manual_billing.daily_fx === true
  const quote = fx ? data.manual_billing.quote ?? null : null
  const quoteOf = (plan: Plan) => (quote && plan !== 'FREE' ? quote.plans[plan] : null)
  const noQuote = fx && !quote
  const openManual = (plan: Plan) => { setManualPlan(plan); setManualChannel(contacts[0]?.[0] ?? ''); setManualMsg(''); setManualErr(''); setManualSent(false) }
  const closeManual = () => setManualPlan(null)
  const submitManual = async () => {
    if (!manualPlan || !manualChannel || noQuote) return
    const shown = quoteOf(manualPlan)
    setManualBusy(true); setManualErr('')
    try { await api.post('/billing/manual/request', { plan: manualPlan, preferred_contact: manualChannel, message: manualMsg.trim(), ...(shown && quote ? { currency, amount: shown[currency], rate_date: quote.rate_date } : {}) }); setManualSent(true); refetch() }
    catch (e) { setManualErr(errorMessage(e)); if (fx) refetch() } finally { setManualBusy(false) }
  }
  const contactHref = (ch: ContactChannel, value: string) => (ch === 'email' ? `mailto:${value}` : value)
  const contactLabel: Record<ContactChannel, string> = { telegram: 'Telegram', whatsapp: 'WhatsApp', email: 'Email' }
  const contactLink = (channel: ContactChannel) => {
    const value = data.manual_billing.contacts[channel]
    return value ? <a href={contactHref(channel, value)} target="_blank" rel="noopener noreferrer" className="btn sm">{t('sub.manualFollowUp', { channel: contactLabel[channel] })}</a> : null
  }

  const paid = b.plan !== 'FREE' && b.status !== 'none'
  const statusTone = b.status === 'active' ? 'ok' : 'bad'
  const statusText = t(`sub.status.${b.status}` as Key)

  return (
    <>
      <PageHeader title={t('sub.title')} sub={`${t('sub.current')}: ${admin ? t('sub.adminAll') : cur}`} />
      {preview && <Alert tone="warn">{t('preview.only')}</Alert>}
      {simulated && <Alert tone="warn">{t('sub.simulated')}</Alert>}
      {!preview && !simulated && contacts.length === 0 && !admin && <Alert tone="warn">{t('sub.manualNoContact')}</Alert>}
      {pending.map((req) => (
        <Alert tone="ok" key={req.id}>
          <span className="row between" style={{ gap: '.5rem', flexWrap: 'wrap' }}>
            <span>{t('sub.manualPending')} ({req.plan})</span>
            <span className="row" style={{ flexWrap: 'wrap' }}>
              {contactLink(req.contact_channel)}
              <button className="btn sm" onClick={() => withdraw(req.plan)} disabled={busy !== null}>{busy === `withdraw-${req.plan}` ? t('common.loading') : t('sub.manualWithdraw')}</button>
            </span>
          </span>
        </Alert>
      ))}
      {noQuote && <Alert tone="warn">{t('sub.fxUnavailable')}</Alert>}
      {quote && <p className="small muted">{t('sub.fxNote', { date: fmtDate(quote.rate_date) })}</p>}
      {err && <Alert tone="error">{err}</Alert>}

      {paid && (
        <div className="card mt" aria-label={t('a11y.billing')}>
          <div className="row"><h3 style={{ margin: 0 }}>{b.plan}</h3><Badge tone={statusTone}>{statusText}</Badge></div>
          {b.expires_at && <p className="muted mt-s" style={{ margin: 0 }}><Icon name="calendar" size={14} /> {t(b.status === 'active' ? 'sub.activeUntil' : 'sub.endedOn', { date: fmtDate(b.expires_at) })}</p>}
          {b.source === 'trial' && <p className="small" style={{ margin: '.4rem 0 0' }}>{t('sub.trialNote')}</p>}
          {b.status === 'active' && b.expires_at && b.source !== 'trial' && <p className="tiny muted" style={{ margin: '.4rem 0 0' }}>{t('sub.renewManual')}</p>}
        </div>
      )}

      <div className="grid g3 mt mb">
        {data.plans.map((p) => {
          const isCurrent = p.plan === cur
          const higher = RANK[p.plan] > RANK[cur]
          const renew = isCurrent && !admin && !simulated && p.plan !== 'FREE' && b.status === 'active' && !!b.expires_at && contacts.length > 0
          return (
            <div key={p.plan} className={`card plan-card ${isCurrent ? 'current' : ''}`}>
              <div className="row between"><h2 style={{ margin: 0 }}>{p.plan}</h2>{isCurrent && <Badge tone="brand">{t('sub.current')}</Badge>}</div>
              {p.price && <div><span className="price">{p.price}</span> <span className="muted">{t('sub.perMonth')}</span></div>}
              {quoteOf(p.plan) && <div><span className="price" dir="ltr">${quoteOf(p.plan)!.USD}</span> <span className="muted">{t('sub.perMonth')}</span><div className="small">{t('sub.fxAmounts', { rub: quoteOf(p.plan)!.RUB, egp: quoteOf(p.plan)!.EGP })}</div></div>}
              {!preview && !fx && !p.price && p.plan !== 'FREE' && <div className="small muted">{t('sub.priceAsk')}</div>}
              <p className="muted small">{t(`plan.${p.plan}.tagline` as Key)}</p>
              <ul className="small">{HIGHLIGHTS[p.plan].filter((h) => chatEnabled() || (h !== 'feature.chat' && h !== 'feature.chat_history' && h !== 'hl.voicePers')).map((h) => <li key={h}>{t(h)}</li>)}</ul>
              <div style={{ marginTop: 'auto' }}>
                {pending.some((req) => req.plan === p.plan) ? <button className="btn" disabled>{t('sub.manualPending')}</button>
                  : renew ? <button className="btn primary" disabled={busy !== null} onClick={() => openManual(p.plan)}>{t('sub.manualRenewCta')}</button>
                  : isCurrent ? <button className="btn" disabled>{t('sub.current')}</button>
                  : p.plan === 'FREE' || preview ? null
                    : simulated ? <button className={`btn ${higher ? 'primary' : ''}`} disabled={busy !== null} onClick={() => void simulate(p.plan)}>{higher ? t('common.upgrade') : t('sub.choose')}</button>
                      : contacts.length > 0 ? <button className="btn primary" disabled={busy !== null} onClick={() => openManual(p.plan)}>{t('sub.manualCta')}</button>
                          : <button className="btn" disabled>{t('common.upgrade')}</button>}
              </div>
            </div>
          )
        })}
      </div>

      <div className="grid g2" style={{ alignItems: 'start' }}>
        <div className="card"><h3>{t('sub.usage')}</h3>
          <div className="col" style={{ gap: '.7rem' }}>{Object.entries(data.current.quotas).filter(([k]) => chatEnabled() || k !== 'chat').map(([k, q]) => <div key={k}><div className="row between small"><span>{t(`quota.${k}` as Key)}</span><Badge>{q.used}/{q.limit ?? '∞'}</Badge></div>{q.limit ? <Bar value={q.used / q.limit} tone={q.used / q.limit > 0.85 ? 'bad' : ''} /> : null}</div>)}</div>
        </div>
        <div className="card"><h3>{t('nav.subscription')}</h3>
          <ul className="checklist small">{data.plans.find((p) => p.plan === 'PREMIUM')?.features.filter((f) => chatEnabled() || (f.key !== 'chat' && f.key !== 'chat_history' && f.key !== 'voice')).map((f) => { const on = data.current.features.includes(f.key); return <li key={f.key}><span style={{ color: on ? 'var(--ok)' : 'var(--muted)' }}><Icon name={on ? 'check' : 'lock'} size={15} /></span>{t(`feature.${f.key}` as Key)}</li> })}</ul>
          {data.planned_features.length > 0 && <><h4 className="mt">{t('sub.planned')}</h4><div className="row">{data.planned_features.map((f) => <Badge key={f}>{t(`feature.${f}` as Key)}</Badge>)}</div></>}
        </div>
      </div>

      {manualPlan && (
        <Modal title={t('sub.manualTitle')} onClose={closeManual}>
          {manualSent ? (
            <div className="col"><Alert tone="ok">{t('sub.manualSubmitted')}</Alert><p className="small muted" style={{ margin: 0 }}>{t('sub.manualMatchEmail')}</p><div className="row end" style={{ flexWrap: 'wrap' }}>{manualChannel && contactLink(manualChannel)}<button className="btn primary" onClick={closeManual}>{t('common.close')}</button></div></div>
          ) : (
            <div className="col">
              <p><strong>{manualPlan}</strong>{priceOf(manualPlan) && <span className="muted small"> - {t('sub.manualPriceNote', { price: priceOf(manualPlan) ?? '' })}</span>}</p>
              {manualErr && <Alert tone="error">{manualErr}</Alert>}
              {quoteOf(manualPlan) && (
                <fieldset className="field" style={{ margin: 0, minWidth: 0 }}>
                  <legend>{t('sub.fxChoose')}</legend>
                  <div className="row" style={{ flexWrap: 'wrap' }}>
                    {(['RUB', 'EGP'] as const).map((c) => <label key={c} className="row"><input type="radio" name="quote-currency" checked={currency === c} onChange={() => setCurrency(c)} /><bdi>{quoteOf(manualPlan)![c]} {c}</bdi></label>)}
                  </div>
                </fieldset>
              )}
              {contacts.length === 0 ? <Alert tone="warn">{t('sub.manualNoContact')}</Alert> : (
                <fieldset className="field" style={{ margin: 0, minWidth: 0 }}>
                  <legend>{t('sub.manualContact')}</legend>
                  <div className="row" style={{ flexWrap: 'wrap' }}>
                    {contacts.map(([ch]) => (
                      <label key={ch} className="row"><input type="radio" name="manual-contact" checked={manualChannel === ch} onChange={() => setManualChannel(ch)} />{contactLabel[ch]}</label>
                    ))}
                  </div>
                </fieldset>
              )}
              <label className="field">{t('sub.manualMessage')}<textarea className="input" rows={3} maxLength={500} value={manualMsg} onChange={(e) => setManualMsg(e.target.value)} /></label>
              {LEGAL_PUBLIC && <p className="tiny muted" style={{ margin: 0 }}><LegalLinks newTab /></p>}
              <p className="tiny muted">{t('sub.manualNote')}</p>
              <div className="row end"><button className="btn" onClick={closeManual}>{t('common.cancel')}</button>
                <button className="btn primary" disabled={manualBusy || !manualChannel || noQuote} onClick={() => void submitManual()}>{manualBusy ? t('common.loading') : t('sub.manualSend')}</button></div>
            </div>
          )}
        </Modal>
      )}
    </>
  )
}
