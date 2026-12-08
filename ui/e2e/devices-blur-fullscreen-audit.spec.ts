import { test, expect } from '@playwright/test'

test('device inspector adapts from an interactive split view to a narrow workspace', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('baseliner.apiBaseUrl', '/api')
    localStorage.setItem('baseliner.adminKey', 'test-admin-key')
    localStorage.setItem('baseliner.tenantId', 'tenant-1')
    localStorage.setItem('baseliner.authMode', 'admin')
  })

  // Mock device data
  await page.route('**/api/v1/admin/devices**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        total: 5,
        items: [
          {
            id: 'dev-blur-fs',
            hostname: 'WS-BLUR-FULLSCREEN',
            device_key: 'blur-fs-key',
            status: 'active',
            os: 'windows',
            os_version: '10.0',
            arch: 'AMD64',
            last_seen_at: new Date().toISOString(),
            health: { compliance_score: 94, status: 'ok' },
          }
        ],
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/device-groups**', async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [] }) })
  })

  // Mock device debug for the console
  await page.route('**/api/v1/admin/devices/dev-blur-fs/debug', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        device: {
          id: 'dev-blur-fs',
          hostname: 'WS-BLUR-FULLSCREEN',
          device_key: 'blur-fs-key',
          os: 'windows',
          os_version: '10.0',
          agent_version: '0.19.1',
          last_seen_at: new Date().toISOString(),
          health: { status: 'ok' }
        },
        assignments: [],
        effective_policy: { mode: 'ENFORCE', policy: { name: 'Blur-FS-Standard' } },
        last_run: { status: 'succeeded' }
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/devices/dev-blur-fs/commands**', async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [] }) })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/update-offers**', async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
  })

  await page.goto('/devices/dev-blur-fs')
  await expect(page.getByRole('heading', { name: 'WS-BLUR-FULLSCREEN' })).toBeVisible()
  const search = page.getByRole('textbox', { name: 'Search', exact: true })
  await expect(search).toBeVisible()
  await page.screenshot({ path: '../.artifacts/ui-audit/devices-inspector-desktop.png' })

  await page.setViewportSize({ width: 390, height: 900 })
  await expect(search).toBeHidden()
  await expect(page.getByRole('button', { name: 'Close device details' })).toBeVisible()
  await page.screenshot({ path: '../.artifacts/ui-audit/devices-inspector-mobile.png' })
  await page.getByRole('button', { name: 'Close device details' }).click()
  await expect(page.getByRole('heading', { name: 'Devices', exact: true })).toBeVisible()
})
