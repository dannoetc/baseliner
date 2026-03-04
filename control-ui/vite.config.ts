import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import packageJson from './package.json'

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
  define: {
    __CONTROL_UI_VERSION__: JSON.stringify(packageJson.version),
  },
  server: {
    port: 5174,
    strictPort: true,
    allowedHosts,
  },
  preview: {
    allowedHosts,
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return
          if (id.includes('@mantine')) return 'vendor-mantine'
          if (id.includes('@tabler') || id.includes('chart.js') || id.includes('react-chartjs-2')) return 'vendor-viz'
          if (id.includes('@codemirror') || id.includes('@uiw')) return 'vendor-editor'
          return 'vendor-core'
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.ts',
    exclude: ['**/node_modules/**', '**/e2e/**', '**/dist/**'],
  },
})
