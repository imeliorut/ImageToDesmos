import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development the Flask API runs separately on port 5000.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:5000',
    },
  },
})
