import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In development the Flask API runs on port 5001; Vite forwards /api calls to it.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:5001' } },
})
