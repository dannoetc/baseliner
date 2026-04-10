import { test, expect } from '@playwright/test'

test('repro: clicking device row opens HUD', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('baseliner.apiBaseUrl', '/api')
    localStorage.setItem('baseliner.adminKey', 'test-admin-key')
    localStorage.setItem('baseliner.tenantId', 'tenant-1')
    localStorage.setItem('baseliner.authMode', 'admin')
  })

  // Mock device
  await page.route('**/api/v1/admin/devices**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        total: 1,
        items: [
          {
            id: 'dev-repro',
            hostname: 'REPRO-HOST',
            device_key: 'repro-key',
            status: 'active',
            os: 'windows',
            os_version: '10.0',
            arch: 'AMD64',
            last_seen_at: new Date().toISOString(),
            device_group_names: ['Tier-1'],
            health: { compliance_score: 98, status: 'ok' },
          }
        ],
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/device-groups**', async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [] }) })
  })

  await page.goto('/devices')
  
  // Click the row (not the checkbox)
  await page.getByText('REPRO-HOST').click()
  
  // Check if HUD opens
  await expect(page.getByText('[ HARDWARE_DIAGNOSTIC_HUD ]')).toBeVisible()
  
  // Check if "OPEN_FULL_BLUEPRINT" link is there
  const blueprintBtn = page.getByRole('link', { name: 'OPEN_FULL_BLUEPRINT' })
  await expect(blueprintBtn).toBeVisible()
  await expect(blueprintBtn).toHaveAttribute('href', '/devices/dev-repro')
})
