import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { Subject } from '../api/types'
import { Alert, Badge, Empty, Loading, PageHeader, Tabs, useAsync } from '../components/ui'
import { useAuth, useT, useTr, useUi } from '../state/app'
import { safeHref } from '../lib/safeUrl'

type Filter = 'all' | 'ready' | 'planned'

export default function Subjects() {
  const t = useT()
  const { lang } = useUi()
  const { has } = useAuth()
  const tr = useTr()
  const [filter, setFilter] = useState<Filter>('all')
  const [query, setQuery] = useState('')
  const { data, loading, error } = useAsync(() => api.get<{ items: Subject[] }>('/subjects', { lang }), [lang])
  if (loading) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>
  const normal = (value: string) => value.toLocaleLowerCase(lang).replaceAll('ё', 'е')
  const questionLabel = (n: number) => t(n === 1 ? 'mcq.oneQuestion' : 'mcq.nQuestions', { n })
  const topicName = (tp: Subject['topics'][number]) => lang === 'ru' && tp.name_ru ? tp.name_ru : tr(tp.name)
  const needle = normal(query.trim())
  const matches = data.items.filter((s) => !needle || normal([s.name, s.name_en, ...s.topics.flatMap((tp) => [tp.name, topicName(tp)])].join(' ')).includes(needle))
  const groups = [{ id: 'ready', items: matches.filter((s) => s.question_count > 0) }, { id: 'planned', items: matches.filter((s) => s.question_count === 0) }] as const
  const visible = groups.filter((g) => g.items.length && (filter === 'all' || filter === g.id))

  return (
    <>
      <PageHeader title={t('subjects.title')} sub={t('subjects.intro')} />
      <div className="card mb col">
        <label className="field">{t('common.search')}<input type="search" className="input" value={query} onChange={(e) => setQuery(e.target.value)} /></label>
        <Tabs<Filter> value={filter} onChange={setFilter} tabs={[{ id: 'all', label: t('common.all') }, { id: 'ready', label: t('subjects.ready') }, { id: 'planned', label: t('subjects.planned') }]} />
        <p className="small muted" style={{ margin: 0 }}>{t('subjects.guideNote')}</p>
      </div>
      {!visible.length && <Empty />}
      {visible.map(({ id, items }) => (
        <section key={id} className="mb">
          <h2>{t(`subjects.${id}`)}</h2>
          <div className="grid g2">
            {items.map((s) => (
              <article className="card" key={s.id}>
                <div className="row between"><h3 style={{ margin: 0 }} dir="auto">{s.name}</h3>{s.question_count > 0 ? <Badge tone="brand">{questionLabel(s.question_count)}</Badge> : <Badge>{t('subjects.planned')}</Badge>}</div>
                <ul className="col small mt" style={{ paddingInlineStart: '1.1rem', gap: '.35rem' }}>
                  {s.topics.map((tp) => <li key={tp.id}>
                    <div className="row between" style={{ gap: '.3rem' }}>
                      {has('question_bank') && (tp.question_count ?? 0) > 0 ? <Link to={`/mcq?subject=${s.id}&topic=${tp.id}`} dir="auto">{topicName(tp)}</Link> : <span dir="auto">{topicName(tp)}</span>}
                      <div className="row" style={{ gap: '.55rem' }}>
                        {tp.has_guide && <Link className="tiny" to={`/guides/${s.slug}/${tp.slug}`}>{lang === 'ru' ? 'Конспект темы' : lang === 'ar' ? (tp.has_guide_ar ? 'دليل الموضوع' : 'دليل الموضوع (بالإنجليزية)') : 'Topic guide'}</Link>}
                        {tp.lesson_slug && <Link className="tiny" to={`/lessons/${tp.lesson_slug}`}>{t('subjects.lesson')}</Link>}
                        <span className="tiny muted">{(tp.question_count ?? 0) > 0 ? questionLabel(tp.question_count ?? 0) : t('subjects.planned')}</span>
                      </div>
                    </div>
                  </li>)}
                </ul>
                <div className="row mt">
                  {has('question_bank') && s.question_count > 0 && <Link className="btn sm primary" to={`/mcq?subject=${s.id}`}>{t('subjects.practice')}</Link>}
                  {(s.guidance ?? []).some((g) => safeHref(g.url)) && <details className="tiny"><summary style={{ cursor: 'pointer' }}>{t('subjects.guides')}</summary>
                    <ul style={{ paddingInlineStart: '1.1rem' }}>{(s.guidance ?? []).map((g) => safeHref(g.url) && <li key={g.url}><a href={safeHref(g.url)} target="_blank" rel="noopener noreferrer">{lang === 'ru' ? g.title_ru ?? g.title : g.title}</a></li>)}</ul>
                  </details>}
                </div>
              </article>
            ))}
          </div>
        </section>
      ))}
    </>
  )
}
