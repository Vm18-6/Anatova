import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, setErrorTranslator } from '../api/client'

afterEach(() => { vi.restoreAllMocks(); setErrorTranslator(null, 'en') })

const headersOfLastCall = (spy: ReturnType<typeof vi.spyOn>) => (spy.mock.calls.at(-1)?.[1] as RequestInit).headers as Record<string, string>

describe('study-content language', () => {
  it('asks the server to translate study content into the interface language', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } }))
    for (const lang of ['ru', 'de', 'ar']) {
      setErrorTranslator((k) => k, lang)
      await api.get('/drugs')
      expect(headersOfLastCall(spy)['X-Content-Language']).toBe(lang)
    }
  })

  it('sends nothing for English, so English readers get the content exactly as stored', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } }))
    setErrorTranslator((k) => k, 'en')
    await api.get('/drugs')
    expect(headersOfLastCall(spy)['X-Content-Language']).toBeUndefined()
  })
})
