import { describe, expect, it } from 'vitest'
import { taskTitle } from '../pages/StudyPlan'

// the same shape the app's t() has: the key's text with {placeholders} filled in
const dict: Record<string, string> = {
  'plan.t.practice': 'أسئلة تدريبية — {s}', 'plan.t.flashDue': 'مراجعة البطاقات (المستحقة + الجديدة)', 'plan.t.rest': 'يوم راحة', 'plan.t.weak': 'نقاط الضعف — {s}',
}
const t = ((k: string, p?: Record<string, string | number>) => (dict[k] ?? k).replace(/\{(\w+)\}/g, (_m, n: string) => String(p?.[n] ?? ''))) as never
const tr = ((x: string) => (x === 'Cardiology' ? 'أمراض القلب' : x === 'Heart failure' ? 'قصور القلب' : x)) as never

describe('study-plan task titles', () => {
  it('shows the server\'s English titles in the learner\'s language, subject names included', () => {
    expect(taskTitle('Practice questions — Cardiology', t, tr)).toBe('أسئلة تدريبية — أمراض القلب')
    expect(taskTitle('Flashcard review (due cards + new)', t, tr)).toBe('مراجعة البطاقات (المستحقة + الجديدة)')
    expect(taskTitle('Rest day', t, tr)).toBe('يوم راحة')
    expect(taskTitle('Questions on weak areas — Cardiology, Heart failure', t, tr)).toBe('نقاط الضعف — أمراض القلب, قصور القلب')
    expect(taskTitle('Cardiology: Heart failure', t, tr)).toBe('أمراض القلب: قصور القلب')
  })
})
