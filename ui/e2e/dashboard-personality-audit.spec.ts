import { test, expect } from '@playwright/test'

test('dashboard visual audit for personality extraction', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('baseliner.apiBaseUrl', '/api')
    localStorage.setItem('baseliner.adminKey', 'test-admin-key')
    localStorage.setItem('baseliner.tenantId', 'tenant-1')
    localStorage.setItem('baseliner.authMode', 'admin')
  })

  // Mock dashboard data
  await page.route('**/api/v1/admin/dashboard/pulse**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        points: Array.from({ length: 24 }, (_, i) => ({
          bucket: new Date(Date.now() - i * 3600000).toISOString(),
          runs_total: 10 + Math.floor(Math.random() * 20),
          runs_failed: Math.floor(Math.random() * 2),
        })),
      }),
    })
  })

  await page.route('**/api/v1/admin/devices**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ total: 10, items: [] }),
    })
  })

  await page.route('**/api/v1/admin/runs**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [] }),
    })
  })

  await page.route('**/api/v1/admin/incident-center/incidents**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [] }),
    })
  })

  await page.goto('/dashboard')
  await page.waitForTimeout(1000)

  await page.screenshot({
    path: '../.artifacts/ui-audit/dashboard-personality-audit.png',
    fullPage: true,
  })
})
