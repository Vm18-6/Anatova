import { useEffect, useState } from 'react'
import { api, errorMessage } from '../api/client'
import { Alert, Badge, Loading, useAsync, useToast } from '../components/ui'

// The administrator's settings: what used to be set only in Render's environment, plus the plans (which feature belongs to which plan, and the daily limits).
// English only (an internal tool). A change applies within seconds and is kept in the database; "Reset" returns to the value in Render / the shipped plans.

interface Item { key: string; label: string; kind: 'bool' | 'int' | 'str' | 'choice' | 'url' | 'email'; help: string; min: number | null; max: number | null; maxlen: number; choices: string[]; value: unknown; default: unknown; overridden: boolean }
interface Plans { names: string[]; features: Record<string, string>; default_features: Record<string, string>; labels: Record<string, string>; quotas: Record<string, Record<string, number | null>>; default_quotas: Record<string, Record<string, number | null>>; overridden: { features: boolean; quotas: boolean } }
interface Overview { groups: { name: string; items: Item[] }[]; plans: Plans }

const show = (v: unknown) => (v === '' || v === null || v === undefined ? '(empty)' : String(v))

function Row({ item, onChanged }: { item: Item; onChanged: () => void }) {
  const toast = useToast()
  const [val, setVal] = useState<unknown>(item.value)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => setVal(item.value), [item.value])
  const changed = JSON.stringify(val) !== JSON.stringify(item.value)
  const save = async () => {
    setBusy(true); setErr('')
    try { await api.put(`/admin/settings/${item.key}`, { value: item.kind === 'int' ? Number(val) : val }); toast('Saved'); onChanged() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const reset = async () => {
    setBusy(true); setErr('')
    try { await api.del(`/admin/settings/${item.key}`); toast('Back to the default'); onChanged() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <div className="source" style={{ display: 'grid', gap: '.35rem' }}>
      <div className="row between" style={{ flexWrap: 'wrap' }}>
        <strong>{item.label}</strong>
        {item.overridden ? <Badge tone="warn">changed here</Badge> : <Badge>default</Badge>}
      </div>
      {item.help && <div className="tiny muted">{item.help}</div>}
      <div className="row" style={{ flexWrap: 'wrap' }}>
        {item.kind === 'bool' ? <label className="row small" style={{ gap: '.4rem' }}><input type="checkbox" checked={val === true} onChange={(e) => setVal(e.target.checked)} /> {val === true ? 'On' : 'Off'}</label>
          : item.kind === 'choice' ? <select className="input" style={{ maxWidth: 260 }} value={String(val)} onChange={(e) => setVal(e.target.value)}>{item.choices.map((c) => <option key={c}>{c}</option>)}</select>
            : item.kind === 'int' ? <input className="input" style={{ maxWidth: 160 }} type="number" min={item.min ?? undefined} max={item.max ?? undefined} value={String(val ?? '')} onChange={(e) => setVal(e.target.value === '' ? '' : Number(e.target.value))} />
              : <input className="input" style={{ maxWidth: 520 }} dir="ltr" value={String(val ?? '')} maxLength={item.maxlen} onChange={(e) => setVal(e.target.value)} />}
        <button className="btn sm primary" disabled={busy || !changed} onClick={() => void save()}>Save</button>
        {item.overridden && <button className="btn sm" disabled={busy} onClick={() => void reset()}>Reset to {show(item.default)}</button>}
      </div>
      {err && <Alert tone="error">{err}</Alert>}
    </div>
  )
}

function PlansEditor({ plans, onChanged }: { plans: Plans; onChanged: () => void }) {
  const toast = useToast()
  const [features, setFeatures] = useState(plans.features)
  const [quotas, setQuotas] = useState(plans.quotas)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { setFeatures(plans.features); setQuotas(plans.quotas) }, [plans])
  const dirty = JSON.stringify(features) !== JSON.stringify(plans.features) || JSON.stringify(quotas) !== JSON.stringify(plans.quotas)
  const save = async () => {
    setBusy(true); setErr('')
    try { await api.put('/admin/settings/plans/all', { features, quotas }); toast('Plans saved'); onChanged() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const reset = async () => {
    if (!confirm('Return the plans to the shipped ones?')) return
    setBusy(true); setErr('')
    try { await api.del('/admin/settings/plans/all'); toast('Plans reset'); onChanged() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const quotaKeys = Object.keys(quotas[plans.names[0]] ?? {})
  return (
    <div className="card">
      <div className="row between" style={{ flexWrap: 'wrap' }}>
        <h3 style={{ margin: 0 }}>Plans</h3>
        <div className="row">{(plans.overridden.features || plans.overridden.quotas) && <Badge tone="warn">changed here</Badge>}
          <button className="btn sm" disabled={busy || !(plans.overridden.features || plans.overridden.quotas)} onClick={() => void reset()}>Reset to the shipped plans</button>
          <button className="btn sm primary" disabled={busy || !dirty} onClick={() => void save()}>Save the plans</button></div>
      </div>
      <p className="tiny muted">Choose the lowest plan that includes each feature. A higher plan always includes the lower ones. Learners see a change at once.</p>
      {err && <Alert tone="error">{err}</Alert>}
      <div className="table-wrap"><table className="tbl"><thead><tr><th>Feature</th><th>Lowest plan</th></tr></thead><tbody>{Object.keys(features).sort((a, b) => plans.names.indexOf(features[a]) - plans.names.indexOf(features[b]) || a.localeCompare(b)).map((f) => (
        <tr key={f}><td>{plans.labels[f] ?? f}<div className="tiny muted">{f}</div></td>
          <td><select className="input" style={{ maxWidth: 160, minHeight: 32, paddingBlock: 2 }} value={features[f]} onChange={(e) => setFeatures({ ...features, [f]: e.target.value })}>{plans.names.map((p) => <option key={p}>{p}</option>)}</select>
            {features[f] !== plans.default_features[f] && <span className="tiny muted"> (shipped: {plans.default_features[f]})</span>}</td></tr>))}</tbody></table></div>
      <h4 className="mt">Daily limits</h4>
      <p className="tiny muted">A number per day for each plan. Leave a box empty for no limit. 0 turns the feature off for that plan.</p>
      <div className="table-wrap"><table className="tbl"><thead><tr><th>Limit</th>{plans.names.map((p) => <th key={p}>{p}</th>)}</tr></thead><tbody>{quotaKeys.map((k) => (
        <tr key={k}><td>{k}</td>{plans.names.map((p) => (
          <td key={p}><input className="input" style={{ maxWidth: 100, minHeight: 32, paddingBlock: 2 }} type="number" min={0} placeholder="no limit" aria-label={`${k} for ${p}`} value={quotas[p]?.[k] ?? ''}
            onChange={(e) => setQuotas({ ...quotas, [p]: { ...quotas[p], [k]: e.target.value === '' ? null : Number(e.target.value) } })} /></td>))}</tr>))}</tbody></table></div>
    </div>
  )
}

export function SettingsTab() {
  const { data, loading, error, reload } = useAsync(() => api.get<Overview>('/admin/settings'), [])
  if (loading && !data) return <Loading />
  if (!data) return <Alert tone="error">{error ?? 'Could not load the settings'}</Alert>
  return (
    <div className="col">
      <Alert>Everything here changes the live site within seconds, with no redeploy. &quot;Reset&quot; goes back to the value in Render&apos;s environment. Secrets (API keys, the database address, passwords) are not shown here on purpose: they stay in Render.</Alert>
      {data.groups.map((g) => (
        <div className="card" key={g.name}>
          <h3 style={{ marginTop: 0 }}>{g.name}</h3>
          <div className="col">{g.items.map((i) => <Row key={i.key} item={i} onChanged={reload} />)}</div>
        </div>))}
      <PlansEditor plans={data.plans} onChanged={reload} />
    </div>
  )
}
