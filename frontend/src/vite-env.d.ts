/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Origin of the API for split deployments, e.g. https://api.anatova.com (empty = same origin). */
  readonly VITE_API_BASE_URL?: string
}
interface ImportMeta {
  readonly env: ImportMetaEnv
}
