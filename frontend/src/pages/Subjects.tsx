import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { Subject } from '../api/types'
import { Alert, Badge, Icon, Loading, PageHeader, useAsync } from '../components/ui'
import { useAuth, useT, useTr, useUi } from '../state/app'
import { chatEnabled } from '../features'

export default function Subjects() {
  const t = useT()
  const { lang } = useUi()
  const { has } = useAuth()
  const tr = useTr()
  const { data, loading, error } = useAsync(() => api.get<{ items: Subject[] }>('/subjects', { lang }), [lang])
  if (loading) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>
  return (
    <>
      <PageHeader title={t('subjects.title')} />
      <div className="grid g2">
        {data.items.map((s) => (
          <div className="card" key={s.id}>
            <div className="row between"><h3 style={{ margin: 0 }} dir="auto">{s.name}</h3><Badge tone="brand">{t('mcq.nQuestions', { n: s.question_count })}</Badge></div>
            <div className="row mt-s" style={{ gap: '.35rem' }}>{s.topics.map((tp) => (
              <span key={tp.id} className="row" style={{ gap: 0 }}>
                {has('question_bank') ? <Link className="badge" to={`/mcq?subject=${s.id}&topic=${tp.id}`} title={t('subjects.practice')}>{tr(tp.name)}</Link> : <span className="badge">{tr(tp.name)}</span>}
              </span>
            ))}</div>
            <div className="row mt">
              {chatEnabled() && <Link className="btn sm" to={`/tutor?ask=${encodeURIComponent(s.name)}`}><Icon name="chat" size={14} /> {t('subjects.ask')}</Link>}
              {has('question_bank') && <Link className="btn sm primary" to={`/mcq?subject=${s.id}`}><Icon name="check" size={14} /> {t('subjects.practice')}</Link>}
            </div>
          </div>
        ))}
      </div>
    </>
  )
}
