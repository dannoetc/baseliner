import { test, expect } from '@playwright/test'

test('opening device details preserves the filtered list and its selection', async ({ page }) => {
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
            last_seen_at: new Date(Date.now() - 3600_000).toISOString(),
            device_group_names: ['Tier-1'],
            health: { status: 'offline', offline: true },
          }
        ],
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/device-groups**', async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [] }) })
  })

  await page.route('**/api/v1/admin/devices/dev-repro/debug', route => route.fulfill({
    json: {
      device: { id: 'dev-repro', hostname: 'REPRO-HOST', health: { status: 'offline' } },
      assignments: [],
    },
  }))

  await page.goto('/devices?quick=offline&q=REPRO')
  const search = page.getByRole('textbox', { name: 'Search', exact: true })
  const checkbox = page.getByRole('checkbox', { name: 'Select REPRO-HOST' })
  const link = page.getByRole('link', { name: 'REPRO-HOST' })
  await checkbox.check()
  await expect(page.getByText('1 device selected')).toBeVisible()
  await link.focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/devices\/dev-repro\?.*quick=offline/)
  await expect(page.getByRole('heading', { name: 'REPRO-HOST' })).toBeVisible()
  await expect(search).toHaveValue('REPRO')
  await expect(checkbox).toBeChecked()

  await page.getByRole('button', { name: 'Close device details' }).click()
  await expect(page.getByRole('complementary', { name: 'Device details' })).toHaveCount(0)
  await expect(link).toBeFocused()
  await expect(checkbox).toBeChecked()
  await page.getByRole('button', { name: 'Bulk actions' }).click()
  await expect(page.getByRole('menuitem', { name: 'Assign Policy' })).toBeVisible()
})
