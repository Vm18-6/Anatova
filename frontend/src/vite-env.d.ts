/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Origin of the API for split deployments, e.g. https://api.anatova.com (empty = same origin). */
  readonly VITE_API_BASE_URL?: string
  /** `true` shows the AI chat (AI Tutor page, conversation history and the shortcuts to them); anything else hides it. See src/features.ts. */
  readonly VITE_ENABLE_CHAT?: string
}
interface ImportMeta {
  readonly env: ImportMetaEnv
}
