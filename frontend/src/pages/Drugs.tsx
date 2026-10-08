import { useState, type FormEvent } from 'react'
import { api, errorMessage } from '../api/client'
import type { Source } from '../api/types'
import { SourceCard } from '../components/Sources'
import { Alert, Badge, Empty, ContentNote, Loading, PageHeader, useAsync, useToast } from '../components/ui'
import type { Key } from '../i18n/dictionary'
import { useT, useTr, useUi } from '../state/app'

interface DrugRow { id: string; generic_name: string; brand_names: string[]; drug_class: string; has_dosing: boolean; status: string }
interface Drug extends DrugRow {
  mechanism: string; indications: string[]; contraindications: string[]; adverse_effects: string[]; interactions: string[]; dosing: { text: string; population?: string; source_id?: string }[]
  dosing_note: string; special_populations: Record<string, string>; monitoring: string[]; references: Source[]
}

const Section = ({ title, items }: { title: string; items: string[] }) => items.length > 0 ? <div className="mt"><h4>{title}</h4><ul dir="auto" style={{ margin: 0, paddingInlineStart: '1.2rem' }}>{items.map((x, i) => <li key={i}>{x.length > 700 ? `${x.slice(0, 700)}...` : x}</li>)}</ul></div> : null

export default function Drugs() {
  const t = useT()
  const { lang } = useUi()
  const tr = useTr()
  const toast = useToast()
  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const [sel, setSel] = useState<string | null>(null)
  const [importing, setImporting] = useState(false)
  const list = useAsync(() => api.get<{ items: DrugRow[] }>('/drugs', { q: term, limit: 60 }), [term])
  const detail = useAsync(() => (sel ? api.get<Drug>(`/drugs/${sel}`) : Promise.resolve(null)), [sel])

  const submit = (e: FormEvent) => { e.preventDefault(); setTerm(q.trim()) }
  const doImport = async () => {
    setImporting(true)
    try {
      const r = await api.post<{ drug: Drug; imported: boolean; note?: string }>('/drugs/import', undefined, { name: q.trim() })
      toast(r.note ?? t('drug.imported')); setTerm(q.trim()); setSel(r.drug.id); list.reload()
    } catch (e) { toast(errorMessage(e)) } finally { setImporting(false) }
  }
  const d = detail.data

  return (
    <>
      <PageHeader title={t('drugs.title')} sub={t('drugs.dosingNote')} />
      <div className="grid" style={{ gridTemplateColumns: 'minmax(220px,300px) minmax(0,1fr)', alignItems: 'start' }}>
        <div className="card tight col">
          <form className="row" style={{ flexWrap: 'nowrap' }} onSubmit={submit}><input className="input" dir="auto" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('drugs.search')} /><button className="btn primary">{t('common.search')}</button></form>
          {list.loading && !list.data ? <Loading /> : !list.data?.items.length ? (
            <div className="col"><Empty />{q.trim().length >= 3 && <button className="btn" onClick={() => void doImport()} disabled={importing}>{importing ? t('common.loading') : t('drugs.import')}</button>}</div>
          ) : <div className="col" style={{ gap: '.2rem' }}>{list.data.items.map((x) => <button key={x.id} className={`nav-link ${sel === x.id ? 'active' : ''}`} style={{ border: 0, background: sel === x.id ? undefined : 'transparent', cursor: 'pointer', textAlign: 'start' }} onClick={() => setSel(x.id)}><span className="grow"><strong style={{ textTransform: lang === 'en' ? 'capitalize' : undefined }}>{tr(x.generic_name)}</strong><div className="tiny muted">{tr(x.drug_class)}</div></span>{x.status === 'imported' && <Badge tone="blue">FDA</Badge>}</button>)}</div>}
          {list.data && list.data.items.length > 0 && q.trim().length >= 3 && <button className="btn sm" onClick={() => void doImport()} disabled={importing}>{t('drugs.import')}</button>}
        </div>
        <div>
          {!sel && <div className="empty card">{t('drugs.search')}</div>}
          {sel && detail.loading && !detail.data && <Loading />}
          {detail.error && <Alert tone="error">{detail.error}</Alert>}
          {d && (
            <div className="card">
              <ContentNote />
              <div className="row between"><h2 style={{ margin: 0, textTransform: lang === 'en' ? 'capitalize' : undefined }}>{tr(d.generic_name)}</h2><Badge tone={d.status === 'approved' ? 'ok' : 'blue'}>{d.status === 'approved' ? t('drug.curated') : t('drug.fdaLabel')}</Badge></div>
              <div className="row mt-s">{d.brand_names.map((b) => <Badge key={b}>{b}</Badge>)}{d.drug_class && <Badge tone="brand">{tr(d.drug_class)}</Badge>}</div>
              {d.mechanism && <><h4 className="mt">{t('drug.mechanism')}</h4><p dir="auto" style={{ margin: 0 }}>{d.mechanism.slice(0, 900)}</p></>}
              <Section title={t('drug.indications')} items={d.indications} />
              <Section title={t('drug.contraindications')} items={d.contraindications} />
              <Section title={t('drug.adverse')} items={d.adverse_effects} />
              <Section title={t('drug.interactions')} items={d.interactions} />
              <Section title={t('drug.monitoring')} items={d.monitoring} />
              {Object.keys(d.special_populations).length > 0 && <div className="mt"><h4>{t('drug.special')}</h4>{Object.entries(d.special_populations).map(([k, v]) => <p key={k} className="small" dir="auto"><strong>{['cardiac', 'children', 'elderly', 'hepatic', 'pregnancy', 'renal'].includes(k) ? t(`drug.pop.${k}` as Key) : k}: </strong>{v.length > 500 ? `${v.slice(0, 500)}...` : v}</p>)}</div>}
              <div className="mt"><h4>{t('drug.dosing')}</h4><Alert tone="warn">{d.dosing.length ? t('drug.dosingQuoted') : t('drugs.dosingNote')}</Alert>
                {d.dosing.map((x, i) => <div key={i} className="source mt-s"><div dir="auto">{x.text.length > 900 ? `${x.text.slice(0, 900)}...` : x.text}</div>{x.population && <div className="tiny muted">{x.population}</div>}</div>)}
              </div>
              {d.references.length > 0 && <div className="mt"><h4>{t('common.sources')}</h4><div className="sources-panel">{d.references.map((s) => <SourceCard key={s.id} s={s} id={`drug-${s.id}`} />)}</div></div>}
            </div>
          )}
        </div>
      </div>
    </>
  )
}
