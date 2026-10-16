import { useCallback, useEffect, useState } from 'react'
import { api, errorMessage } from '../api/client'
import type { Flashcard, Subject } from '../api/types'
import { Alert, Badge, Empty, Icon, Loading, Modal, PageHeader, Tabs, useAsync, useToast } from '../components/ui'
import { useAuth, useFmtDate, useT, useUi } from '../state/app'

interface Stats { total: number; due: number; mature: number; new: number }

function Review({ onDone }: { onDone: () => void }) {
  const t = useT()
  const [queue, setQueue] = useState<Flashcard[] | null>(null)
  const [i, setI] = useState(0)
  const [shown, setShown] = useState(false)
  const [err, setErr] = useState('')
  const [reviewed, setReviewed] = useState(0)
  useEffect(() => { void api.get<{ items: Flashcard[] }>('/flashcards/review/queue', { limit: 30 }).then((r) => setQueue(r.items)).catch((e) => setErr(errorMessage(e))) }, [])
  const rate = useCallback(async (rating: number) => {
    if (!queue) return
    try { await api.post(`/flashcards/${queue[i].id}/review`, { rating }); setReviewed((x) => x + 1); setShown(false); setI((x) => x + 1) } catch (e) { setErr(errorMessage(e)) }
  }, [queue, i])
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return
      if (e.key === ' ') { e.preventDefault(); setShown(true) } else if (shown && ['1', '2', '3', '4'].includes(e.key)) void rate(Number(e.key))
    }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  }, [shown, rate])
  if (err) return <Alert tone="error">{err}</Alert>
  if (!queue) return <Loading />
  if (i >= queue.length) return <div className="card center"><h2>{queue.length === 0 ? t('cards.done') : t('cards.reviewedN', { n: reviewed })}</h2>{queue.length > 0 && <p className="muted">{t('cards.done')}</p>}<button className="btn primary" onClick={onDone}>{t('common.back')}</button></div>
  const c = queue[i]
  return (
    <div className="col" style={{ maxWidth: 720, margin: '0 auto' }}>
      <div className="row between"><Badge tone="brand">{i + 1} / {queue.length}</Badge><div className="row">{c.tags.slice(0, 3).map((x) => <Badge key={x}>{x}</Badge>)}</div></div>
      <div className="card flip" role="button" tabIndex={0} onClick={() => setShown(true)} onKeyDown={(e) => { if (e.key === 'Enter') setShown(true) }} aria-label={t('cards.show')}>
        <div className="col" style={{ alignItems: 'center' }}><div dir="auto">{c.front}</div>{shown && <><hr style={{ width: '60%', border: 0, borderTop: '1px solid var(--border)' }} /><div dir="auto" style={{ color: 'var(--brand-strong)' }}>{c.back}</div></>}</div>
      </div>
      {!shown ? <button className="btn primary" onClick={() => setShown(true)}>{t('cards.show')}</button> : (
        <div className="grid g4">
          {([['cards.again', 1, 'bad'], ['cards.hard', 2, 'warn'], ['cards.good', 3, 'ok'], ['cards.easy', 4, 'blue']] as const).map(([k, r, tone]) => <button key={r} className="btn" onClick={() => void rate(r)}><Badge tone={tone}>{r}</Badge> {t(k)}</button>)}
        </div>
      )}
      <p className="tiny muted center">{t('cards.shortcuts')}</p>
    </div>
  )
}

export default function Flashcards() {
  const t = useT()
  const fmtDate = useFmtDate()
  const toast = useToast()
  const { lang } = useUi()
  const { user, has } = useAuth()
  const [tab, setTab] = useState<'review' | 'library'>('review')
  const [q, setQ] = useState('')
  const [edit, setEdit] = useState<Partial<Flashcard> | null>(null)
  const [aiOpen, setAiOpen] = useState(false)
  const [aiTopic, setAiTopic] = useState('')
  const [aiCount, setAiCount] = useState(8)
  const [subject, setSubject] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const stats = useAsync(() => api.get<Stats>('/flashcards/stats'), [tab])
  const cards = useAsync(() => (tab === 'library' ? api.get<{ items: Flashcard[]; total: number }>('/flashcards', { q, limit: 100 }) : Promise.resolve(null)), [tab, q])
  const subjects = useAsync(() => api.get<{ items: Subject[] }>('/subjects', { lang }), [lang])
  const reloadAll = () => { stats.reload(); cards.reload() }

  const save = async () => {
    if (!edit?.front || !edit.back) return
    setBusy(true); setErr('')
    try { if (edit.id) await api.put(`/flashcards/${edit.id}`, { front: edit.front, back: edit.back }); else await api.post('/flashcards', { front: edit.front, back: edit.back }); setEdit(null); reloadAll() } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const generate = async () => {
    setBusy(true); setErr('')
    try {
      const r = await api.post<{ created: Flashcard[]; source_grounded: boolean }>('/flashcards/generate', { topic: aiTopic, count: aiCount, language: lang, subject_id: subject || undefined })
      toast(`${r.created.length} ${t('nav.flashcards')}${r.source_grounded ? '' : ` (${t('fc.noSources')})`}`); setAiOpen(false); setAiTopic(''); reloadAll()
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  const bookmark = async (c: Flashcard) => { await api.post(`/flashcards/${c.id}/bookmark`); cards.reload() }
  const remove = async (c: Flashcard) => { if (confirm(t('common.delete') + '?')) { await api.del(`/flashcards/${c.id}`); reloadAll() } }

  return (
    <>
      <PageHeader title={t('cards.title')} sub={stats.data ? t('cards.statsLine', { due: stats.data.due, total: stats.data.total, mature: stats.data.mature }) : undefined}
        actions={<><button className="btn" onClick={() => { setEdit({}); setErr('') }}><Icon name="plus" size={15} /> {t('cards.new')}</button>{user && has('mcq_generate') && <button className="btn primary" onClick={() => { setAiOpen(true); setErr('') }}>{t('common.generate')}</button>}</>} />
      <Tabs tabs={[{ id: 'review', label: `${t('cards.review')}${stats.data?.due ? ` (${stats.data.due})` : ''}` }, { id: 'library', label: t('cards.library') }]} value={tab} onChange={setTab} />
      {tab === 'review' && <Review key={String(stats.data?.total)} onDone={() => { stats.reload(); setTab('library') }} />}
      {tab === 'library' && (
        <>
          <input className="input mb" dir="auto" placeholder={t('common.search')} value={q} onChange={(e) => setQ(e.target.value)} />
          {cards.loading && !cards.data ? <Loading /> : !cards.data?.items.length ? <Empty /> : (
            <div className="col">{cards.data.items.map((c) => (
              <div key={c.id} className="card tight row" style={{ flexWrap: 'nowrap', alignItems: 'flex-start' }}>
                <div className="grow"><strong dir="auto">{c.front}</strong><div className="muted small" dir="auto">{c.back}</div><div className="row tiny muted mt-s">{c.origin === 'ai' && <Badge tone="blue">AI</Badge>}<span>{t('fc.interval', { n: c.interval_days })}</span><span>{t('fc.due', { date: fmtDate(c.due_at) })}</span></div></div>
                <button className="btn sm ghost" onClick={() => void bookmark(c)} style={{ color: c.bookmarked ? 'var(--warn)' : undefined }} aria-label={t('a11y.bookmark')}><Icon name="bookmark" size={15} /></button>
                <button className="btn sm ghost" onClick={() => { setEdit(c); setErr('') }} aria-label={t('common.edit')}><Icon name="file" size={15} /></button>
                <button className="btn sm ghost danger" onClick={() => void remove(c)} aria-label={t('common.delete')}><Icon name="trash" size={15} /></button>
              </div>))}
            </div>)}
        </>
      )}
      {edit && (
        <Modal title={t('cards.new')} onClose={() => setEdit(null)}>
          <div className="col">{err && <Alert tone="error">{err}</Alert>}
            <label className="field">{t('cards.front')}<textarea className="input" dir="auto" rows={3} value={edit.front ?? ''} onChange={(e) => setEdit({ ...edit, front: e.target.value })} maxLength={2000} /></label>
            <label className="field">{t('cards.back')}<textarea className="input" dir="auto" rows={4} value={edit.back ?? ''} onChange={(e) => setEdit({ ...edit, back: e.target.value })} maxLength={4000} /></label>
            <div className="row end"><button className="btn" onClick={() => setEdit(null)}>{t('common.cancel')}</button><button className="btn primary" onClick={() => void save()} disabled={busy || !edit.front || !edit.back}>{t('common.save')}</button></div>
          </div>
        </Modal>)}
      {aiOpen && (
        <Modal title={t('common.generate')} onClose={() => setAiOpen(false)}>
          <div className="col">{err && <Alert tone="error">{err}</Alert>}
            <label className="field">{t('cards.aiTopic')}<input className="input" dir="auto" value={aiTopic} onChange={(e) => setAiTopic(e.target.value)} maxLength={300} /></label>
            <div className="grid g2">
              <label className="field">{t('mcq.subject')}<select className="input" value={subject} onChange={(e) => setSubject(e.target.value)}><option value="">-</option>{subjects.data?.items.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
              <label className="field">{t('mcq.count')}<input className="input" type="number" min={1} max={20} value={aiCount} onChange={(e) => setAiCount(Math.max(1, Math.min(20, Number(e.target.value) || 1)))} /></label>
            </div>
            <div className="row end"><button className="btn" onClick={() => setAiOpen(false)}>{t('common.cancel')}</button><button className="btn primary" onClick={() => void generate()} disabled={busy || aiTopic.trim().length < 3}>{busy ? t('common.loading') : t('common.generate')}</button></div>
          </div>
        </Modal>)}
    </>
  )
}
