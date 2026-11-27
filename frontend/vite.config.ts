import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// /api se proxuje na FastAPI backend (uvicorn story2data.api.main:app --port 8000) -> žádné CORS.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': 'http://localhost:8000' },
  },
})
