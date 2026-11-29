import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const api = process.env.RESOLVEOPS_DEV_API ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  build: { assetsInlineLimit: 0 },
  server: {
    proxy: { '/sessions': api, '/tickets': api, '/health': api },
  },
})
