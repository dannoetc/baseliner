import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  grep: /ui-audit/,
  fullyParallel: false,
  retries: 0,
  use: {
    baseURL: 'http://127.0.0.1:5174',
    headless: true,
    viewport: { width: 1680, height: 980 },
  },
  webServer: {
    command: 'npm run preview -- --host 127.0.0.1 --port 5174',
    env: {
      ...process.env,
      VITE_CONTROL_API_ENABLED: 'false',
    },
    url: 'http://127.0.0.1:5174',
    reuseExistingServer: false,
    timeout: 180_000,
  },
})
