import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, import.meta.dirname, 'NEXUS_')
  const backend = env.NEXUS_BACKEND_URL ?? 'http://127.0.0.1:8010'

  return {
    plugins: [react(), tailwindcss()],
    server: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
      // The browser talks to one origin, so no CORS rules are needed
      proxy: { '/health': { target: backend }, '/api': { target: backend } },
    },
    test: { environment: 'jsdom', setupFiles: ['./src/test/setup.ts'] },
  }
})
