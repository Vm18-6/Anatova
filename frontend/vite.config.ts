/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = process.env.ANATOVA_BACKEND ?? 'http://127.0.0.1:8010'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': { target: backend, changeOrigin: false } },
  },
  preview: { port: 4173, proxy: { '/api': { target: backend, changeOrigin: false } } },
  build: { sourcemap: false, chunkSizeWarningLimit: 900 },
  test: { environment: 'jsdom', setupFiles: ['./src/test/setup.ts'], globals: true, include: ['src/**/*.test.{ts,tsx}'], testTimeout: 20000 },  // a loaded CI runner must not turn a slow render into a failure
})
