import { defineConfig } from '@playwright/test'

const baseURL = process.env.BASELINER_DOCS_CAPTURE_UI_URL || 'https://baselinerops.com'
const headless = process.env.BASELINER_DOCS_CAPTURE_HEADLESS !== 'false'
const useLocalPreview = process.env.BASELINER_DOCS_CAPTURE_USE_LOCAL_PREVIEW === 'true'

export default defineConfig({
  testDir: './e2e',
  testMatch: /docs-workflows\.capture\.spec\.ts/,
  timeout: 180_000,
  fullyParallel: false,
  use: {
    baseURL,
    headless,
    viewport: { width: 1440, height: 900 },
  },
  webServer: useLocalPreview
    ? {
        command: 'VITE_API_BASE_URL=http://localhost:8000 npm run preview -- --host localhost --port 5173',
        url: 'http://localhost:5173',
        reuseExistingServer: true,
        timeout: 180_000,
      }
    : undefined,
})
