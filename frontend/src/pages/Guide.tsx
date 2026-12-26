import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { Alert, Badge, Loading, PageHeader, useAsync } from '../components/ui'
import { safeHref } from '../lib/safeUrl'
import { useUi } from '../state/app'

interface GuideData {
  title: string; language: string
  definition: string[]; classification: string[]; causes: string[]; mechanism: string[]; diagnosis: string[]; writing: string[]; treatment: string[]
  sources: Record<string, { title: string; url: string }>
  evidence: { source: string; quote: string }[]
}

const TEXT = {
  en: {
    definition: 'Definition', classification: 'Types and classification', key: 'Key for diagnosis', causes: 'Causes', mechanism: 'Disease mechanism',
    diagnosis: 'How to diagnose', writing: 'How to write the diagnosis', treatment: 'Treatment and doses', sources: 'Sources', basis: 'Based on medical recommendations', excerpts: 'Source excerpts',
    back: 'Back to subjects',
    note: 'Study summary written with AI help from the sources listed below. A physician has not reviewed it. Do not use it to prescribe: check every dose against the current official guideline and drug label.',
  },
  ru: {
    definition: 'Определение', classification: 'Виды и классификация', key: 'Ключ к диагнозу', causes: 'Причины', mechanism: 'Механизм развития',
    diagnosis: 'Диагностика', writing: 'Как сформулировать диагноз', treatment: 'Лечение и дозы', sources: 'Источники', basis: 'По клиническим рекомендациям', excerpts: 'Выдержки из источников',
    back: 'Назад к предметам',
    note: 'Учебный конспект, составленный с помощью ИИ по перечисленным источникам. Врач его не проверял. Не используйте для назначений: сверяйте каждую дозу с действующей клинической рекомендацией и инструкцией к препарату.',
  },
  ar: {
    definition: 'التعريف', classification: 'الأنواع والتصنيف', key: 'مفتاح التشخيص', causes: 'الأسباب', mechanism: 'آلية المرض',
    diagnosis: 'طريقة التشخيص', writing: 'كيفية صياغة التشخيص', treatment: 'العلاج والجرعات', sources: 'المصادر', basis: 'استناداً إلى التوصيات الطبية', excerpts: 'مقتطفات من المصادر (بلغتها الأصلية)',
    back: 'العودة إلى المواد',
    note: 'ملخص دراسي كُتب بمساعدة الذكاء الاصطناعي اعتماداً على المصادر المذكورة أدناه، وتُرجم إلى العربية آلياً بالذكاء الاصطناعي. لم يراجعه طبيب ولا مترجم طبي. لا تستخدمه لوصف الأدوية: تحقّق من كل جرعة وفق الإرشادات الرسمية الحالية ونشرة الدواء.',
  },
}
const ORDER = ['definition', 'classification', 'causes', 'mechanism', 'diagnosis', 'writing', 'treatment'] as const

/** One topic in a fixed order of sections, so every guide reads the same way. */
export default function Guide() {
  const { subject = '', topic = '' } = useParams()
  const { lang } = useUi()
  const l = lang === 'ru' || lang === 'ar' ? lang : 'en'
  const { data, loading, error } = useAsync(() => api.get<GuideData>(`/guides/${encodeURIComponent(subject)}/${encodeURIComponent(topic)}`, { lang: l }), [subject, topic, l])
  if (loading) return <Loading />
  if (error || !data) return <Alert tone="error">{error}</Alert>
  // Arabic exists guide by guide: the headings follow the language the server actually returned.
  const shown = data.language === 'ru' || data.language === 'ar' ? data.language : 'en'
  const t = TEXT[shown]
  return (
    <div dir={shown === 'ar' ? 'rtl' : 'ltr'} lang={shown}>
      <PageHeader title={data.title} actions={<Link className="btn" to="/subjects">{t.back}</Link>} />
      <p className="card mb"><strong>{t.basis}:</strong> <bdi>{Object.values(data.sources).map((s) => s.title).join(' · ')}</bdi></p>
      <div className="mb"><Alert tone="warn">{t.note}</Alert></div>
      {ORDER.map((key, i) => (
        <section key={key} className="card mb" style={{ overflowWrap: 'anywhere' }}>
          <div className="row between"><h2 style={{ margin: 0 }}>{i + 1}. {t[key]}</h2>{key === 'classification' && <Badge tone="brand">{t.key}</Badge>}</div>
          <ul className="col mt" style={{ paddingInlineStart: '1.2rem', gap: '.45rem' }}>{data[key].map((line) => <li key={line}>{line}</li>)}</ul>
        </section>
      ))}
      <section className="card mb" style={{ overflowWrap: 'anywhere' }}>
        <h3>{t.sources}</h3>
        <ul className="small">{Object.entries(data.sources).map(([id, s]) => <li key={id}><a href={safeHref(s.url)} target="_blank" rel="noopener noreferrer">{s.title}</a></li>)}</ul>
        <details className="small"><summary style={{ cursor: 'pointer' }}>{t.excerpts}</summary>
          {data.evidence.map((e, i) => <blockquote key={i} className="muted" dir="auto">{e.quote} <span className="tiny">({data.sources[e.source]?.title})</span></blockquote>)}
        </details>
      </section>
    </div>
  )
}
