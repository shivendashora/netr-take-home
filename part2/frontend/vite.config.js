import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `npm run dev` serves the page on :5173 and forwards /api to the Python server (python -m webapp, port 8010).
// `npm run build` writes frontend/dist, which the Python server serves directly.
export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 800 },   // Recharts is most of the bundle; fine for a local dashboard
  server: {
    proxy: { '/api': 'http://127.0.0.1:8010' },
  },
})
