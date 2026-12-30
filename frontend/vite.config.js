import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In development the Flask API runs on port 5001; Vite forwards /api calls to it.
export default defineConfig({
  plugins: [react()],
  test: { environment: 'jsdom', env: { TZ: 'America/New_York' } }, // far from the campus clock, to catch mix-ups
  server: { proxy: { '/api': 'http://127.0.0.1:5001' } },
})
