import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import type { ConversationItem } from '../api/types'
import { Alert, Badge, Empty, Icon, Loading, Modal, PageHeader, Tabs, useAsync, useToast } from '../components/ui'
import { useT, useUi } from '../state/app'

interface Bm { id: string; kind: string; ref_id: string; preview: string; conversation_id?: string }

export default function Conversations() {
  const t = useT()
  const { lang } = useUi()
  const toast = useToast()
  const [tab, setTab] = useState<'active' | 'archived' | 'bookmarks'>('active')
  const [q, setQ] = useState('')
  const [rename, setRename] = useState<ConversationItem | null>(null)
  const [title, setTitle] = useState('')
  const list = useAsync(() => tab === 'bookmarks' ? Promise.resolve(null) : api.get<{ items: ConversationItem[]; total: number }>('/conversations', { q, archived: tab === 'archived' }), [tab, q])
  const bms = useAsync(() => tab === 'bookmarks' ? api.get<{ items: Bm[] }>('/bookmarks', { kind: 'message' }) : Promise.resolve(null), [tab])
  const act = async (fn: () => Promise<unknown>) => { try { await fn(); list.reload(); bms.reload() } catch (e) { toast(errorMessage(e)) } }
  return (
    <>
      <PageHeader title={t('conv.title')} actions={<Link to="/tutor" className="btn primary"><Icon name="plus" size={16} /> {t('chat.new')}</Link>} />
      <Tabs tabs={[{ id: 'active', label: t('conv.title') }, { id: 'archived', label: t('conv.archived') }, { id: 'bookmarks', label: t('conv.bookmarks') }]} value={tab} onChange={setTab} />
      {tab !== 'bookmarks' && <input className="input mb" placeholder={t('conv.search')} value={q} onChange={(e) => setQ(e.target.value)} dir="auto" />}
      {(list.loading || bms.loading) && <Loading />}
      {list.error && <Alert tone="error">{list.error}</Alert>}
      {tab !== 'bookmarks' && list.data && (list.data.items.length === 0 ? <Empty /> : (
        <div className="col">{list.data.items.map((c) => (
          <div key={c.id} className="card tight row" style={{ flexWrap: 'nowrap' }}>
            <Link to={`/tutor/${c.id}`} className="grow" style={{ color: 'inherit' }} dir="auto"><strong>{c.title}</strong><div className="tiny muted">{new Date(c.updated_at).toLocaleString(lang)}</div></Link>
            <Badge>{c.language}</Badge>
            <button className="btn sm ghost" title={t('conv.rename')} onClick={() => { setRename(c); setTitle(c.title) }}><Icon name="file" size={15} /></button>
            <button className="btn sm ghost" title={t('conv.archive')} onClick={() => void act(() => api.patch(`/conversations/${c.id}`, { archived: tab !== 'archived' }))}><Icon name="list" size={15} /></button>
            <button className="btn sm ghost danger" title={t('common.delete')} onClick={() => { if (confirm(t('common.delete') + '?')) void act(() => api.del(`/conversations/${c.id}`)) }}><Icon name="trash" size={15} /></button>
          </div>))}
        </div>))}
      {tab === 'bookmarks' && bms.data && (bms.data.items.length === 0 ? <Empty /> : <div className="col">{bms.data.items.map((b) => (
        <div key={b.id} className="card tight row" style={{ flexWrap: 'nowrap' }}>
          <Icon name="bookmark" /><Link to={b.conversation_id ? `/tutor/${b.conversation_id}` : '#'} className="grow" style={{ color: 'inherit' }} dir="auto">{b.preview}</Link>
          <button className="btn sm ghost danger" onClick={() => void act(() => api.del('/bookmarks', { kind: b.kind, ref_id: b.ref_id }))}><Icon name="trash" size={15} /></button>
        </div>))}</div>)}
      {rename && <Modal title={t('conv.rename')} onClose={() => setRename(null)}>
        <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} dir="auto" autoFocus />
        <div className="row end mt"><button className="btn" onClick={() => setRename(null)}>{t('common.cancel')}</button><button className="btn primary" onClick={() => void act(async () => { await api.patch(`/conversations/${rename.id}`, { title }); setRename(null) })}>{t('common.save')}</button></div>
      </Modal>}
    </>
  )
}
