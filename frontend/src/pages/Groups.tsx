import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { Alert, Badge, Empty, Loading, PageHeader, useAsync, useToast } from '../components/ui'
import { useT } from '../state/app'

interface Group { id: string; name: string; code: string; members: number; owner: boolean }
interface Board { week: string; top: { rank: number; nickname: string; correct: number; total: number; time_s: number; me: boolean }[]; me: { correct: number; total: number } | null }
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

/** Links that open WhatsApp or Telegram with a ready message; the message carries the group code and the address of the page, never a person's data. */
export const shareLinks = (text: string, url: string) => ({
  whatsapp: `https://wa.me/?text=${encodeURIComponent(`${text} ${url}`)}`,
  telegram: `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`,
})

function GroupCard({ g, onChanged }: { g: Group; onChanged: () => void }) {
  const t = useT()
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const board = useAsync(() => (open ? api.get<Board>(`/groups/${g.id}/leaderboard`) : Promise.resolve(null)), [open, g.id])
  const link = `${window.location.origin}/groups?join=${g.code}`
  const msg = t('groups.shareText', { name: g.name, code: g.code })
  const s = shareLinks(msg, link)
  const run = async (fn: () => Promise<unknown>) => { try { await fn(); onChanged() } catch (e) { toast(errorMessage(e)) } }
  return (
    <div className="card">
      <div className="row between"><h3 style={{ margin: 0 }} dir="auto">{g.name}</h3><Badge>{t('groups.members', { n: g.members })}</Badge></div>
      <p className="small" style={{ margin: '.4rem 0' }}>{t('groups.code')}: <code style={{ fontSize: '1.05rem', letterSpacing: '.1em' }}>{g.code}</code></p>
      <div className="row" style={{ flexWrap: 'wrap' }}>
        <a className="btn sm" href={s.whatsapp} target="_blank" rel="noopener noreferrer">WhatsApp</a>
        <a className="btn sm" href={s.telegram} target="_blank" rel="noopener noreferrer">Telegram</a>
        <button className="btn sm" onClick={() => { void navigator.clipboard.writeText(link); toast(t('common.copied')) }}>{t('groups.copyLink')}</button>
        <button className="btn sm primary" onClick={() => setOpen(!open)} aria-expanded={open}>{t('groups.ranking')}</button>
        <button className="btn sm danger" onClick={() => { if (confirm(g.owner && g.members === 1 ? t('groups.confirmClose') : t('groups.confirmLeave'))) void run(() => api.post(`/groups/${g.id}/leave`)) }}>{t('groups.leave')}</button>
      </div>
      {open && (board.loading ? <Loading /> : !board.data || board.data.top.length === 0 ? <p className="muted small mt">{t('challenge.empty')}</p> : (
        <div className="table-wrap mt"><table className="tbl"><thead><tr><th>{t('challenge.rank')}</th><th /><th>{t('challenge.score')}</th><th>{t('challenge.time')}</th></tr></thead>
          <tbody>{board.data.top.map((r) => <tr key={r.rank} style={r.me ? { background: 'var(--brand-soft)' } : undefined}><td>{r.rank}</td><td dir="auto">{r.nickname || t('challenge.anon')}</td><td>{r.correct}/{r.total}</td><td>{mmss(r.time_s)}</td></tr>)}</tbody></table></div>
      ))}
    </div>
  )
}

export default function Groups() {
  const t = useT()
  const [params, setParams] = useSearchParams()
  const list = useAsync(() => api.get<{ items: Group[] }>('/groups'), [])
  const [name, setName] = useState('')
  const [code, setCode] = useState(params.get('join') ?? '')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const act = async (fn: () => Promise<unknown>) => { setBusy(true); setErr(''); try { await fn(); list.reload() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) } }
  useEffect(() => { if (params.get('join')) setCode(params.get('join') ?? '') }, [params])
  return (
    <>
      <PageHeader title={t('groups.title')} sub={t('groups.sub')} />
      {err && <Alert tone="error">{err}</Alert>}
      <div className="grid g2 mb">
        <form className="card col" style={{ gap: '.5rem' }} onSubmit={(e) => { e.preventDefault(); void act(async () => { await api.post('/groups', { name }); setName('') }) }}>
          <h3 style={{ margin: 0 }}>{t('groups.create')}</h3>
          <input className="input" value={name} maxLength={60} placeholder={t('groups.namePlaceholder')} onChange={(e) => setName(e.target.value)} dir="auto" aria-label={t('groups.create')} />
          <div><button className="btn primary" disabled={busy || name.trim().length < 3}>{t('groups.createBtn')}</button></div>
        </form>
        <form className="card col" style={{ gap: '.5rem' }} onSubmit={(e) => { e.preventDefault(); void act(async () => { await api.post('/groups/join', { code }); setCode(''); setParams({}) }) }}>
          <h3 style={{ margin: 0 }}>{t('groups.join')}</h3>
          <input className="input" value={code} maxLength={8} placeholder="ABC234" onChange={(e) => setCode(e.target.value.toUpperCase())} dir="ltr" aria-label={t('groups.join')} />
          <div><button className="btn primary" disabled={busy || code.trim().length < 4}>{t('groups.joinBtn')}</button></div>
        </form>
      </div>
      {list.loading && !list.data ? <Loading /> : !list.data?.items.length ? <Empty>{t('groups.none')}</Empty> : <div className="col">{list.data.items.map((g) => <GroupCard key={g.id} g={g} onChanged={list.reload} />)}</div>}
    </>
  )
}
