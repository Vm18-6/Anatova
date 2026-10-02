import type { AnswerDepth, AnswerFormat, AnswerMode, Lang } from '../api/types'
import { ANSWER_MODES, DEPTHS, FORMATS, LANG_NAMES, LANGS, type AnswerPrefs } from '../api/answerPrefs'
import type { Key } from '../i18n/dictionary'
import { useT } from '../state/app'

const sel = { minHeight: 32, paddingBlock: 2, width: 'auto' } as const

export function AnswerOptions({ value, onChange, disabled }: { value: AnswerPrefs; onChange: (p: AnswerPrefs) => void; disabled?: boolean }) {
  const t = useT()
  const set = (patch: Partial<AnswerPrefs>) => onChange({ ...value, ...patch })
  return (
    <div className="row answer-options" role="group" aria-label={t('chat.answerMode')} style={{ flexWrap: 'wrap', gap: '.4rem', marginBottom: '.4rem' }}>
      <select className="input" style={sel} value={value.mode} disabled={disabled} aria-label={t('chat.answerMode')} title={t('chat.answerMode')} onChange={(e) => set({ mode: e.target.value as AnswerMode })}>
        {ANSWER_MODES.map((m) => <option key={m} value={m}>{t(`mode.${m}` as Key)}</option>)}
      </select>
      <select className="input" style={sel} value={value.depth} disabled={disabled} aria-label={t('chat.depth')} title={t('chat.depth')} onChange={(e) => set({ depth: e.target.value as AnswerDepth | '' })}>
        <option value="">{t('chat.depth')}: {t('depth.default')}</option>
        {DEPTHS.map((d) => <option key={d} value={d}>{t(`depth.${d}` as Key)}</option>)}
      </select>
      <select className="input" style={sel} value={value.lang} disabled={disabled} aria-label={t('chat.answerLang')} title={t('chat.answerLang')} onChange={(e) => set({ lang: e.target.value as Lang | '' })}>
        <option value="">{t('chat.answerLang')}: {t('chat.langAuto')}</option>
        {LANGS.map((l) => <option key={l} value={l}>{LANG_NAMES[l]}</option>)}
      </select>
      <select className="input" style={sel} value={value.format} disabled={disabled} aria-label={t('chat.format')} title={t('chat.format')} onChange={(e) => set({ format: e.target.value as AnswerFormat | '' })}>
        <option value="">{t('chat.format')}: {t('format.default')}</option>
        {FORMATS.map((f) => <option key={f} value={f}>{t(`format.${f}` as Key)}</option>)}
      </select>
    </div>
  )
}
