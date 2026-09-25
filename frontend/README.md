# ANATOVA frontend

React 19 + TypeScript + Vite. See the [repository README](../README.md) for setup.

```bash
npm ci
npm run dev        # http://127.0.0.1:5173, proxies /api to $ANATOVA_BACKEND (default http://127.0.0.1:8010)
npm run build      # type-check + production bundle in dist/ (served by the backend when present)
npm test           # Vitest unit tests
npm run e2e        # Playwright browser tests against a running stack (see docs/TESTING.md)
npm run lint       # oxlint
```

Structure: `src/api` (fetch client with silent token refresh, SSE streaming, types) - `src/state` (i18n/theme and auth contexts) - `src/i18n` (English source of truth; `ar`, `ru`, `de` fall back per key) - `src/components` (design-system primitives, Markdown with citation chips, source cards, question card) - `src/pages` (one file per route; feature pages are lazy-loaded).

Design notes: the access token lives in memory only (the refresh token is an httpOnly cookie); CSS uses logical properties so Arabic RTL mirrors automatically; light/dark follow the system unless the user chooses; model output is rendered as Markdown without raw HTML and only `cite:`/`https:` links.
