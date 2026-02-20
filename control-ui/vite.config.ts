import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const defaultAllowedHosts = [
  'localhost',
  '127.0.0.1',
  'baseliner.online',
  'control.baseliner.online',
]

const allowedHosts = (
  process.env.VITE_ALLOWED_HOSTS?.split(',').map((item) => item.trim()).filter(Boolean) ??
  defaultAllowedHosts
)

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    strictPort: true,
    allowedHosts,
  },
  preview: {
    allowedHosts,
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.ts',
    exclude: ['**/node_modules/**', '**/e2e/**', '**/dist/**'],
  },
})
