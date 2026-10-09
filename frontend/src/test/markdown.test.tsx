import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Markdown } from '../components/Markdown'

describe('model output rendering', () => {
  it('shows adjacent citations as separate chips with a space between them', () => {
    const { container } = render(<Markdown text="Adrenaline is first line [S1][S2][S6]." />)
    const chips = screen.getAllByRole('button')
    expect(chips.map((c) => c.textContent)).toEqual(['1', '2', '6'])
    expect(container.textContent).toContain('1 2 6')  // read aloud or copied, not "126"
  })

  it('turns <br> into a line break outside tables and into a separator inside a table cell', () => {
    const { container } = render(<Markdown text={'| Step | Action |\n|---|---|\n| 1 | Fluids<br>Insulin<br/>Potassium |\n\nFirst<br>second'} />)
    expect(container.textContent).not.toContain('<br')
    expect(container.querySelector('td:last-child')?.textContent).toBe('Fluids / Insulin / Potassium')
    expect(container.querySelector('br')).not.toBeNull()  // the one outside the table
  })

  it('never renders a raw link or script from the model', () => {
    const { container } = render(<Markdown text={'[click](javascript:alert(1)) <script>alert(1)</script>'} />)
    expect(container.querySelector('a[href^="javascript"]')).toBeNull()
    expect(container.querySelector('script')).toBeNull()
  })
})

describe('the language of a question', () => {
  it('is recognised from its script, and left open for Latin text', async () => {
    const { detectScriptLang } = await import('../api/answerPrefs')
    expect(detectScriptLang('ما هي أعراض السكري؟')).toBe('ar')
    expect(detectScriptLang('Что такое сепсис?')).toBe('ru')
    expect(detectScriptLang('What is sepsis?')).toBeNull()
    expect(detectScriptLang('ok')).toBeNull()
  })
})
