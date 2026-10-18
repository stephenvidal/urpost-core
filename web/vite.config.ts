import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const core = process.env.URPOST_CORE_URL ?? 'http://127.0.0.1:8200'

// In development Vite forwards /api to the running core; in production core serves the built files itself.
export default defineConfig({
  plugins: [react()],
  server: { port: 5174, strictPort: true, proxy: { '/api': { target: core, changeOrigin: false } } },
})
