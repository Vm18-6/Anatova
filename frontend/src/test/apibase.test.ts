import { afterEach, describe, expect, it, vi } from 'vitest'

afterEach(() => { vi.unstubAllEnvs(); vi.resetModules() })

describe('API base URL', () => {
  it('is same-origin (/api) unless VITE_API_BASE_URL is set at build time', async () => {
    vi.stubEnv('VITE_API_BASE_URL', '')
    vi.resetModules()
    expect((await import('../api/client')).API_BASE).toBe('/api')
  })

  it('points at a separate API host and ignores trailing slashes', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.anatova.com//')
    vi.resetModules()
    expect((await import('../api/client')).API_BASE).toBe('https://api.anatova.com/api')
  })
})
