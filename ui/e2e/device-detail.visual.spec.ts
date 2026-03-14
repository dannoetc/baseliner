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
          installed_software: { total_found: 0, items: [] },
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

  await page.getByRole('tab', { name: 'History' }).click()
  await page.waitForTimeout(350)
  await page.screenshot({
    path: '../.artifacts/ui-audit/device-detail-mock-history.png',
    fullPage: true,
  })
})
