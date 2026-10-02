import { DEPTH_CHOICES, STYLE_CHOICES, TONE_CHOICES, TOGGLES, type ExplainValue } from '../api/explainPrefs'
import type { Key } from '../i18n/dictionary'
import { useT } from '../state/app'

function Choice<T extends string>({ name, legend, value, options, onChange }: { name: string; legend: string; value: T; options: { id: T; label: string; desc: string }[]; onChange: (v: T) => void }) {
  return (
    <fieldset className="choice-group">
      <legend>{legend}</legend>
      <div className="choice-grid">
        {options.map((o) => (
          <label key={o.id || 'none'} className={`choice ${value === o.id ? 'on' : ''}`}>
            <input type="radio" name={name} value={o.id} checked={value === o.id} onChange={() => onChange(o.id)} />
            <span className="choice-title">{o.label}</span>
            <span className="choice-desc">{o.desc}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

/** Short sentence describing what the learner picked, built from the same labels the choices use. */
function useExplainSummary(v: ExplainValue): string {
  const t = useT()
  const bits: string[] = []
  if (v.answer_depth) bits.push(t(`depth.${v.answer_depth}` as Key).toLowerCase())
  if (v.learning_style !== 'balanced') bits.push(t(`format.${v.learning_style}` as Key).toLowerCase())
  if (v.tone) bits.push(t(`tone.${v.tone}` as Key).toLowerCase())
  for (const k of TOGGLES) if (v[k]) bits.push(t(`learn.${k}` as Key).toLowerCase())
  return bits.length ? t('learn.summary', { list: bits.join(' · ') }) : t('learn.summaryNone')
}

export function ExplainPrefs({ value, onChange }: { value: ExplainValue; onChange: (v: ExplainValue) => void }) {
  const t = useT()
  const set = (patch: Partial<ExplainValue>) => onChange({ ...value, ...patch })
  const summary = useExplainSummary(value)
  return (
    <div className="col" style={{ gap: '1.1rem' }}>
      <Choice name="depth" legend={t('learn.depth')} value={value.answer_depth} onChange={(v) => set({ answer_depth: v })}
        options={DEPTH_CHOICES.map((d) => ({ id: d, label: d ? t(`depth.${d}` as Key) : t('learn.auto'), desc: t(`learn.depth.${d || 'auto'}.d` as Key) }))} />
      <Choice name="style" legend={t('learn.format')} value={value.learning_style} onChange={(v) => set({ learning_style: v })}
        options={STYLE_CHOICES.map((d) => ({ id: d, label: t(`format.${d}` as Key), desc: t(`learn.format.${d}.d` as Key) }))} />
      <Choice name="tone" legend={t('learn.tone')} value={value.tone} onChange={(v) => set({ tone: v })}
        options={TONE_CHOICES.map((d) => ({ id: d, label: d ? t(`tone.${d}` as Key) : t('learn.neutral'), desc: t(`learn.tone.${d || 'none'}.d` as Key) }))} />
      <fieldset className="choice-group">
        <legend>{t('learn.extras')}</legend>
        <div className="choice-grid">
          {TOGGLES.map((k) => (
            <label key={k} className={`choice ${value[k] ? 'on' : ''}`}>
              <input type="checkbox" checked={value[k]} onChange={(e) => set({ [k]: e.target.checked } as Partial<ExplainValue>)} />
              <span className="choice-title">{t(`learn.${k}` as Key)}</span>
              <span className="choice-desc">{t(`learn.${k}.d` as Key)}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <p className="small muted" role="status" style={{ margin: 0 }}>{summary}</p>
    </div>
  )
}
