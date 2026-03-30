import { expect, test } from '@playwright/test'

test('reports center command deck visual and interactive filters', async ({ page }) => {
  test.setTimeout(120_000)

  await page.addInitScript(() => {
    localStorage.setItem('baseliner.apiBaseUrl', '/api')
    localStorage.setItem('baseliner.adminKey', 'test-admin-key')
    localStorage.setItem('baseliner.tenantId', 'tenant-1')
    localStorage.setItem('baseliner.authMode', 'admin')
  })

  const now = '2026-02-28T01:15:00Z'

  await page.route('**/api/v1/admin/whoami**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        principal_type: 'admin',
        tenant_id: 'tenant-1',
        tenant: { id: 'tenant-1', name: 'DB Check' },
        admin_key: { scope: 'tenant_admin' },
        admin: {
          effective_tenant_id: 'tenant-1',
          admin_key: { scope: 'tenant_admin' },
        },
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [{ id: 'tenant-1', name: 'DB Check' }] }),
    })
  })

  await page.route('**/api/v1/admin/policies**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          {
            id: 'base-1',
            name: 'CIS Level 1 Workstations',
            schema_version: '1.0',
            is_baseline_pack: true,
            is_active: true,
            updated_at: now,
          },
        ],
        total: 1,
        limit: 500,
        offset: 0,
      }),
    })
  })

  await page.route('**/api/v1/tenants/tenant-1/reports/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname

    if (path.endsWith('/reports/summary')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          generated_at: now,
          data_as_of: now,
          freshness_state: 'fresh',
          snapshot_source: 'live_fallback',
          window_days: 30,
          software_failures: {
            total: 1,
            items: [
              {
                resource_type: 'software.library_item',
                resource_id: 'dropbox-1812',
                failure_events: 7,
                affected_devices: 4,
                last_seen_at: now,
                top_error: 'Installer timeout',
              },
            ],
          },
          drift_hotspots: {
            total: 1,
            items: [
              {
                resource_type: 'script.library_item',
                resource_id: 'security-baseline',
                drift_events: 9,
                affected_devices: 5,
                last_seen_at: now,
              },
            ],
          },
          endpoint_instability: {
            total: 1,
            items: [
              {
                device_id: 'dev-1',
                hostname: 'DBCHK-LAPTOP-01',
                failed_runs: 4,
                drift_events: 5,
                remediation_failures: 1,
                instability_score: 87,
                last_seen_at: now,
              },
            ],
          },
          inventory_coverage: {
            managed_devices: 18,
            stale_devices: 2,
            external_device_assets: 3,
            unmanaged_estimate: 5,
            by_os: [
              { key: 'Windows', count: 11 },
              { key: 'macOS', count: 7 },
            ],
            by_agent_version: [
              { key: '1.12.3', count: 15 },
              { key: '1.11.9', count: 3 },
            ],
          },
          endpoints_with_issues: {
            total: 2,
            items: [
              {
                device_id: 'dev-1',
                hostname: 'DBCHK-LAPTOP-01',
                failed_runs: 4,
                drift_events: 5,
                remediation_failures: 1,
                issue_score: 91,
                last_seen_at: now,
              },
              {
                device_id: 'dev-2',
                hostname: 'HQ-ENG-MACBOOK',
                failed_runs: 2,
                drift_events: 2,
                remediation_failures: 0,
                issue_score: 47,
                last_seen_at: now,
              },
            ],
          },
          scorecard: null,
          device_posture_trend: null,
          waiver_aging: null,
          latest_export: {
            export_id: 'export-1',
            baseline_pack_id: 'base-1',
            status: 'completed',
            include_exceptions: true,
            requested_by: 'admin',
            created_at: now,
            completed_at: now,
            download_url: '/api/v1/tenants/tenant-1/reports/compliance/exports/export-1/download',
            content_type: 'application/zip',
            file_size_bytes: 183240,
            checksum_sha256: 'abc',
            expires_at: '2026-03-01T01:15:00Z',
            filters_json: {
              report_slug: 'compliance-posture',
              window_days: 30,
              framework: 'CIS-Controls-v8',
            },
          },
        }),
      })
    }

    if (path.endsWith('/reports/ops/software-failures')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          generated_at: now,
          window_days: 30,
          total: 1,
          items: [
            {
              resource_type: 'software.library_item',
              resource_id: 'dropbox-1812',
              failure_events: 7,
              affected_devices: 4,
              last_seen_at: now,
              top_error: 'Installer timeout',
            },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/ops/software-failures/details')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          generated_at: now,
          window_days: 30,
          resource_type: 'software.library_item',
          resource_id: 'dropbox-1812',
          total: 1,
          top_errors: [{ error_signature: 'Installer timeout', count: 4 }],
          items: [
            {
              run_id: 'run-9001',
              device_id: 'dev-1',
              hostname: 'DBCHK-LAPTOP-01',
              resource_type: 'software.library_item',
              resource_id: 'dropbox-1812',
              failed_step: 'install',
              error_signature: 'Installer timeout',
              started_at: now,
            },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/ops/drift-hotspots')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          generated_at: now,
          window_days: 30,
          total: 1,
          items: [
            {
              resource_type: 'script.library_item',
              resource_id: 'security-baseline',
              drift_events: 9,
              affected_devices: 5,
              last_seen_at: now,
            },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/ops/drift-hotspots/trend')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          generated_at: now,
          window_days: 30,
          resource_type: 'script.library_item',
          resource_id: 'security-baseline',
          points: [
            {
              date: '2026-02-27',
              drift_events: 3,
              remediation_failures: 1,
              validation_failures: 1,
              affected_devices: 3,
            },
            {
              date: '2026-02-28',
              drift_events: 5,
              remediation_failures: 1,
              validation_failures: 2,
              affected_devices: 4,
            },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/ops/endpoint-instability')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          generated_at: now,
          window_days: 30,
          total: 1,
          items: [
            {
              device_id: 'dev-1',
              hostname: 'DBCHK-LAPTOP-01',
              failed_runs: 4,
              drift_events: 5,
              remediation_failures: 1,
              instability_score: 87,
              last_seen_at: now,
            },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/ops/endpoint-instability/timeline')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          generated_at: now,
          window_days: 30,
          bucket: 'day',
          device_id: 'dev-1',
          hostname: 'DBCHK-LAPTOP-01',
          points: [
            {
              period_start: '2026-02-27',
              failed_runs: 2,
              drift_events: 1,
              remediation_failures: 0,
              instability_score: 45,
            },
            {
              period_start: '2026-02-28',
              failed_runs: 4,
              drift_events: 5,
              remediation_failures: 1,
              instability_score: 87,
            },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/inventory/coverage')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          generated_at: now,
          window_days: 30,
          managed_devices: 18,
          stale_devices: 2,
          external_device_assets: 3,
          unmanaged_estimate: 5,
          by_os: [
            { key: 'Windows', count: 11 },
            { key: 'macOS', count: 7 },
          ],
          by_agent_version: [
            { key: '1.12.3', count: 15 },
            { key: '1.11.9', count: 3 },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/inventory/endpoints-with-issues')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          generated_at: now,
          window_days: 30,
          total: 2,
          items: [
            {
              device_id: 'dev-1',
              hostname: 'DBCHK-LAPTOP-01',
              failed_runs: 4,
              drift_events: 5,
              remediation_failures: 1,
              issue_score: 91,
              last_seen_at: now,
            },
            {
              device_id: 'dev-2',
              hostname: 'HQ-ENG-MACBOOK',
              failed_runs: 2,
              drift_events: 2,
              remediation_failures: 0,
              issue_score: 47,
              last_seen_at: now,
            },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/compliance/scorecard')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          baseline_pack_id: 'base-1',
          generated_at: now,
          controls_total: 120,
          controls_compliant: 102,
          controls_noncompliant: 14,
          controls_unknown: 3,
          controls_waived: 1,
          control_pass_rate: 85,
          devices_total: 18,
          devices_compliant: 12,
          devices_at_risk: 5,
          devices_unknown: 1,
        }),
      })
    }

    if (path.endsWith('/reports/compliance/device-posture-trend')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          baseline_pack_id: 'base-1',
          generated_at: now,
          window_days: 30,
          points: [
            {
              date: '2026-02-27',
              devices_compliant: 11,
              devices_noncompliant: 6,
              devices_unknown: 1,
              control_pass_rate: 82,
            },
            {
              date: '2026-02-28',
              devices_compliant: 12,
              devices_noncompliant: 5,
              devices_unknown: 1,
              control_pass_rate: 85,
            },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/compliance/waiver-aging')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          baseline_pack_id: 'base-1',
          generated_at: now,
          active_total: 3,
          expiring_7d: 1,
          expiring_30d: 1,
          expired_open: 1,
          buckets: [
            { bucket: 'active', count: 3 },
            { bucket: 'expiring_7d', count: 1 },
            { bucket: 'expired_open', count: 1 },
          ],
          controls: [
            {
              framework: 'CIS',
              control_id: '1.1',
              active: 1,
              expiring_7d: 1,
              expiring_30d: 0,
              expired_open: 0,
            },
          ],
        }),
      })
    }

    if (path.endsWith('/reports/compliance/exports') && route.request().method() === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [
            {
              export_id: 'export-1',
              baseline_pack_id: 'base-1',
              status: 'completed',
              include_exceptions: true,
              requested_by: 'admin',
              created_at: now,
              completed_at: now,
              download_url: '/api/v1/tenants/tenant-1/reports/compliance/exports/export-1/download',
              content_type: 'application/zip',
              file_size_bytes: 183240,
              checksum_sha256: 'abc',
              expires_at: '2026-03-01T01:15:00Z',
              filters_json: {
                report_slug: 'compliance-posture',
                window_days: 30,
                framework: 'CIS-Controls-v8',
              },
            },
          ],
          total: 1,
          limit: 50,
          offset: 0,
        }),
      })
    }

    if (path.endsWith('/reports/compliance/exports') && route.request().method() === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          export_id: 'export-new',
          status: 'queued',
          download_url: '/api/v1/tenants/tenant-1/reports/compliance/exports/export-new/download',
          content_type: null,
          file_size_bytes: null,
          checksum_sha256: null,
          expires_at: null,
          filters_json: {},
        }),
      })
    }

    if (path.endsWith('/reports/presets') && route.request().method() === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          items: [
            {
              preset_id: 'preset-1',
              name: 'Ops Daily',
              report_slug: 'ops-health',
              filters_json: { report_slug: 'ops-health', window_days: 30 },
              is_default: true,
              created_by: 'admin',
              updated_by: 'admin',
              created_at: now,
              updated_at: now,
            },
          ],
          total: 1,
        }),
      })
    }

    if (path.endsWith('/reports/presets') && route.request().method() === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          preset_id: 'preset-new',
          name: 'New preset',
          report_slug: 'software-failures',
          filters_json: { report_slug: 'software-failures', window_days: 30 },
          is_default: false,
          created_by: 'admin',
          updated_by: 'admin',
          created_at: now,
          updated_at: now,
        }),
      })
    }

    if (path.includes('/reports/presets/') && route.request().method() === 'PATCH') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          preset_id: 'preset-1',
          name: 'Ops Daily',
          report_slug: 'ops-health',
          filters_json: { report_slug: 'ops-health', window_days: 30 },
          is_default: true,
          created_by: 'admin',
          updated_by: 'admin',
          created_at: now,
          updated_at: now,
        }),
      })
    }

    if (path.includes('/reports/presets/') && route.request().method() === 'DELETE') {
      return route.fulfill({
        status: 204,
        contentType: 'application/json',
        body: '',
      })
    }

    return route.fulfill({
      status: 404,
      contentType: 'application/json',
      body: JSON.stringify({ detail: `Unhandled reports route: ${path}` }),
    })
  })

  await page.goto('/reports')
  await page.getByRole('heading', { name: 'Reports' }).waitFor({ state: 'visible' })
  await expect(page.getByText('Report Navigator')).toBeVisible()
  await page.waitForTimeout(400)

  await page.screenshot({
    path: '../.artifacts/ui-audit/reports-center-ops-health.png',
    fullPage: true,
  })

  await page.getByRole('button', { name: /Software Failures/i }).click()
  await expect(page.getByText('Software failure hotspots')).toBeVisible()
  await page.getByLabel('Search').fill('dropbox')
  await expect(page.getByText('dropbox-1812')).toBeVisible()
  await page.screenshot({
    path: '../.artifacts/ui-audit/reports-center-software-failures.png',
    fullPage: true,
  })

  await page.getByRole('button', { name: /Compliance Posture/i }).click()
  await expect(page.getByText('Select a baseline pack to view compliance posture')).toBeVisible()

  await page.getByRole('button', { name: /Exports/i }).click()
  await expect(page.getByText('Select a baseline pack to create compliance exports')).toBeVisible()
  await expect(page.getByText('Compliance export artifacts')).toBeVisible()
  await page.getByLabel('Search').fill('')
  await expect(page.getByText('export-1')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Create export' })).toBeDisabled()
  await page.screenshot({
    path: '../.artifacts/ui-audit/reports-center-exports.png',
    fullPage: true,
  })
})
