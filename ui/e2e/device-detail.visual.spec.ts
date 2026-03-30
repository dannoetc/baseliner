import { test } from '@playwright/test'

test('device detail visual audit snapshots', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('baseliner.apiBaseUrl', '/api')
    localStorage.setItem('baseliner.adminKey', 'test-admin-key')
    localStorage.setItem('baseliner.tenantId', 'tenant-1')
    localStorage.setItem('baseliner.authMode', 'admin')
  })

  await page.route('**/api/v1/admin/devices/dev-1/debug', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        device: {
          id: 'dev-1',
          hostname: 'HQ-LAPTOP-22',
          device_key: 'hq-laptop-22',
          status: 'active',
          os: 'Windows 11',
          os_version: '23H2',
          arch: 'x64',
          agent_version: '0.14.0',
          tenant_id: 'tenant-1',
          last_seen_at: '2026-03-05T18:43:16Z',
          health: { status: 'warn', offline: false },
          tags: ['SITE-HQ', 'TIER-PROD'],
        },
        assignments: [
          {
            assignment_id: 'as-1',
            policy_name: 'Windows Baseline',
            mode: 'enforce',
            priority: 50,
            is_active: true,
          },
        ],
        effective_policy: {
          policy_name: 'Windows Baseline',
          mode: 'enforce',
          document: {
            resources: [
              {
                type: 'winget.package',
                package_id: 'Google.Chrome',
              },
            ],
          },
        },
        last_run: { status: 'failed' },
        last_run_items: [
          { policy_name: 'Windows Baseline', status: 'failed' },
          { policy_name: 'Windows Baseline', status: 'failed' },
          { policy_name: 'CIS Browser Hardening', status: 'passed' },
        ],
      }),
    })
  })

  await page.route('**/api/v1/admin/runs**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          {
            id: 'run-1',
            started_at: '2026-03-05T17:43:18Z',
            ended_at: '2026-03-05T17:43:28Z',
            duration_ms: 10000,
            kind: 'apply',
            status: 'failed',
            summary: { reason: 'policy_apply' },
          },
          {
            id: 'run-2',
            started_at: '2026-03-05T16:43:18Z',
            ended_at: '2026-03-05T16:43:28Z',
            duration_ms: 10000,
            kind: 'apply',
            status: 'succeeded',
            summary: { reason: 'policy_apply' },
          },
        ],
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/devices/dev-1/commands**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          {
            id: 'cmd-preflight',
            type: 'one_off',
            status: 'succeeded',
            created_at: '2026-03-05T17:46:43Z',
            completed_at: '2026-03-05T17:46:46Z',
            payload: { op: 'preflight_summary' },
          },
          {
            id: 'cmd-script',
            type: 'run_library_script',
            status: 'failed',
            created_at: '2026-03-05T17:45:03Z',
            completed_at: '2026-03-05T17:45:08Z',
            payload: { script_id: 'repair-network' },
          },
        ],
      }),
    })
  })

  await page.route('**/api/v1/admin/updates/offers**', async (route) => {
    const offers = Array.from({ length: 10 }, (_, idx) => ({
      id: `offer-${idx + 1}`,
      tenant_id: 'tenant-1',
      device_id: 'dev-1',
      source: idx === 9 ? 'windows_update' : 'winget',
      update_key:
        idx === 0
          ? 'Google.Chrome'
          : idx === 1
            ? 'Mozilla.Firefox'
            : idx === 9
              ? 'KB5030303'
              : `Vendor.App${idx + 1}`,
      title:
        idx === 0
          ? 'Google Chrome'
          : idx === 1
            ? 'Mozilla Firefox'
            : idx === 9
              ? '2026-03 Cumulative Update'
              : `Vendor App ${idx + 1}`,
      classification: idx === 9 ? 'quality' : 'software',
      kb_ids: idx === 9 ? ['KB5030303'] : [],
      current_version: idx === 9 ? null : `1.${idx}.0`,
      available_version: idx === 9 ? null : `1.${idx}.1`,
      reboot_required: idx === 9,
      status: 'available',
      raw: {},
      detected_at: idx < 2 ? '2026-03-05T18:00:00Z' : '2026-03-01T18:00:00Z',
      last_seen_at: '2026-03-05T18:00:00Z',
    }))

    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(offers),
    })
  })

  await page.route('**/api/v1/admin/software-library**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          {
            id: 'lib-chrome',
            name: 'Google Chrome',
            scope: 'local',
            source_type: 'winget',
            winget_id: 'Google.Chrome',
          },
          {
            id: 'lib-firefox',
            name: 'Mozilla Firefox',
            scope: 'global',
            source_type: 'winget',
            winget_id: 'Mozilla.Firefox',
          },
        ],
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/device-commands/cmd-preflight', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 'cmd-preflight',
        type: 'one_off',
        status: 'succeeded',
        created_at: '2026-03-05T17:46:43Z',
        leased_at: '2026-03-05T17:46:44Z',
        completed_at: '2026-03-05T17:46:46Z',
        payload: { op: 'preflight_summary' },
        output: JSON.stringify({
          collected_at: '2026-03-05T17:46:46Z',
          winget: { available: false },
          network: { adapters: [], total_adapters: 0, ip_addresses: [] },
          installed_software: {
            total_found: 3,
            items: [
              {
                name: 'Google Chrome',
                version: '134.0.6998.89',
                publisher: 'Google LLC',
                install_date: '20260301',
              },
              {
                name: 'Mozilla Firefox',
                version: '136.0',
                publisher: 'Mozilla',
                install_date: '20260227',
              },
              {
                name: '7-Zip',
                version: '24.08',
                publisher: 'Igor Pavlov',
                install_date: '20260214',
              },
            ],
          },
        }),
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/device-commands/cmd-script', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        id: 'cmd-script',
        type: 'run_library_script',
        status: 'failed',
        created_at: '2026-03-05T17:45:03Z',
        leased_at: '2026-03-05T17:45:04Z',
        completed_at: '2026-03-05T17:45:08Z',
        started_at: '2026-03-05T17:45:04Z',
        finished_at: '2026-03-05T17:45:08Z',
        payload: { script_id: 'repair-network' },
        progress_state: 'stalled',
        last_progress_message: 'PowerShell parser error.',
        output: JSON.stringify({
          exit_code: 1,
          engine: 'pwsh',
          stderr: 'ParserError: unexpected token',
        }),
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/device-commands/cmd-script/events**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          {
            id: 'evt-1',
            tenant_id: 'tenant-1',
            command_id: 'cmd-script',
            device_id: 'dev-1',
            sequence: 1,
            phase: 'lease',
            level: 'info',
            message: 'Command leased by endpoint.',
            data: { lease_seconds: 900 },
            created_at: '2026-03-05T17:45:04Z',
          },
          {
            id: 'evt-2',
            tenant_id: 'tenant-1',
            command_id: 'cmd-script',
            device_id: 'dev-1',
            sequence: 2,
            phase: 'execute',
            level: 'error',
            message: 'PowerShell parser error.',
            data: { line: 6 },
            created_at: '2026-03-05T17:45:08Z',
          },
        ],
        limit: 500,
        total: 2,
      }),
    })
  })

  await page.goto('/devices/dev-1')
  await page.getByText('HQ-LAPTOP-22').first().waitFor({ state: 'visible' })
  await page.waitForTimeout(500)
  await page.screenshot({
    path: '../.artifacts/ui-audit/device-detail-mock-overview.png',
    fullPage: true,
  })

  await page.getByRole('button', { name: /repair-network/i }).click()
  await page.getByRole('dialog', { name: 'Command Execution' }).waitFor({ state: 'visible' })
  await page.waitForTimeout(350)
  await page.screenshot({
    path: '../.artifacts/ui-audit/device-detail-mock-command-modal.png',
    fullPage: true,
  })
  await page.keyboard.press('Escape')
  await page.getByRole('dialog', { name: 'Command Execution' }).waitFor({ state: 'hidden' })

  await page.getByRole('tab', { name: 'Updates' }).click()
  await page.getByText('Detected offers').waitFor({ state: 'visible' })
  await page.waitForTimeout(350)
  await page.screenshot({
    path: '../.artifacts/ui-audit/device-detail-mock-updates.png',
    fullPage: true,
  })

  await page.getByRole('tab', { name: 'Inventory' }).click()
  await page.getByText('Applications').waitFor({ state: 'visible' })
  await page.getByRole('table').first().waitFor({ state: 'visible' })
  await page.waitForTimeout(350)
  await page.screenshot({
    path: '../.artifacts/ui-audit/device-detail-mock-inventory.png',
    fullPage: true,
  })

  await page.getByRole('tab', { name: 'History' }).click()
  await page.waitForTimeout(350)
  await page.screenshot({
    path: '../.artifacts/ui-audit/device-detail-mock-history.png',
    fullPage: true,
  })
})
