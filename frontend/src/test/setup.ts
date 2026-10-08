import '@testing-library/jest-dom/vitest'
import { afterEach } from 'vitest'

// api/client.ts shares one in-flight token refresh between callers and forgets it on the next macrotask. A test that ends within the same
// tick as its first refresh would hand its (unauthenticated) answer to the next test, so let that macrotask pass between tests.
afterEach(() => new Promise<void>((resolve) => setTimeout(resolve, 5)))

// the "this browser ended signed out" hint (api/client.ts) must not carry over from one test to the next
afterEach(() => { try { localStorage.removeItem('anatova.session') } catch { /* no storage */ } })
