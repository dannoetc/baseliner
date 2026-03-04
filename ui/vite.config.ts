import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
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
    include: ['src/**/*.{test,spec}.{ts,tsx}'],
    exclude: ['e2e/**', 'node_modules/**', 'dist/**']
  },
})
