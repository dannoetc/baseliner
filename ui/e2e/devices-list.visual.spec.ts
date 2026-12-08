import { expect, test } from '@playwright/test'

test('devices list visual audit snapshot', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('baseliner.apiBaseUrl', '/api')
    localStorage.setItem('baseliner.adminKey', 'test-admin-key')
    localStorage.setItem('baseliner.tenantId', 'tenant-1')
    localStorage.setItem('baseliner.authMode', 'admin')
  })

  await page.route('**/api/v1/admin/devices**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        total: 3,
        items: [
          {
            id: 'dev-1',
            hostname: 'DESKTOP-FTVVO4A',
            device_key: 'DESKTOP-FTVVO4A',
            status: 'active',
            os: 'windows',
            os_version: '10.0.26200',
            arch: 'AMD64',
            last_seen_at: '2026-02-26T22:00:00Z',
            device_group_names: ['Workstations'],
            health: { status: 'ok' },
            last_run: { status: 'succeeded' },
          },
          {
            id: 'dev-2',
            hostname: 'OFFLINE-LAPTOP',
            device_key: 'OFFLINE-LAPTOP',
            status: 'active',
            os: 'windows',
            os_version: '10.0.19045',
            arch: 'AMD64',
            last_seen_at: '2026-02-20T22:00:00Z',
            device_group_names: [],
            health: { status: 'offline' },
            last_run: { status: 'failed' },
          },
          {
            id: 'dev-3',
            hostname: 'WARN-STATION',
            device_key: 'WARN-STATION',
            status: 'active',
            os: 'windows',
            os_version: '10.0.22631',
            arch: 'AMD64',
            last_seen_at: '2026-02-26T20:30:00Z',
            device_group_names: ['Pilot'],
            health: { status: 'warn', compliance_score: null },
            last_run: { status: 'succeeded' },
          },
        ],
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/device-groups**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [{ id: 'grp-1', name: 'Workstations' }, { id: 'grp-2', name: 'Pilot' }] }),
    })
  })

  await page.route('**/api/v1/admin/policies**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [{ id: 'pol-1', name: 'Security Baseline' }] }),
    })
  })

  await page.goto('/devices')
  await expect(page.getByRole('heading', { name: 'Devices', exact: true })).toBeVisible()
  const inventory = page.getByRole('table', { name: 'Device inventory' })
  await expect(inventory.getByRole('row', { name: /OFFLINE-LAPTOP/i })).toContainText('Run failed')
  await expect(inventory.getByRole('row', { name: /WARN-STATION/i })).toContainText('Degraded')
  await expect(inventory).not.toContainText('100%')

  await page.screenshot({
    path: '../.artifacts/ui-audit/devices-list-refactor.png',
    fullPage: true,
  })
})
