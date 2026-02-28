import { test } from '@playwright/test'

test('policy center visual audit across tabs and modal', async ({ page }) => {
  test.setTimeout(120_000)

  await page.addInitScript(() => {
    localStorage.setItem('baseliner.apiBaseUrl', '/api')
    localStorage.setItem('baseliner.adminKey', 'test-admin-key')
    localStorage.setItem('baseliner.tenantId', 'tenant-1')
    localStorage.setItem('baseliner.authMode', 'admin')
  })

  const standardPolicies = [
    {
      id: 'pol-1',
      name: 'Endpoint Hardening',
      is_active: true,
      is_baseline_pack: false,
      schema_version: '1.0',
      updated_at: '2026-02-28T00:30:00Z',
    },
    {
      id: 'pol-2',
      name: 'Workstation Patch Guard',
      is_active: true,
      is_baseline_pack: false,
      schema_version: '1.0',
      updated_at: '2026-02-27T20:10:00Z',
    },
  ]

  const baselinePolicies = [
    {
      id: 'base-1',
      name: 'CIS Level 1 Workstations',
      is_active: true,
      is_baseline_pack: true,
      schema_version: '1.0',
      updated_at: '2026-02-28T00:05:00Z',
      baseline_frameworks: ['CIS', 'NIST 800-53'],
      baseline_pack_coverage: { mapped_resources: 24, total_resources: 27, unmapped_resources: 3 },
      baseline_pack_validation: ['3 resources unmapped'],
    },
    {
      id: 'base-2',
      name: 'SOC2 Endpoint Starter',
      is_active: true,
      is_baseline_pack: true,
      schema_version: '1.0',
      updated_at: '2026-02-27T23:45:00Z',
      baseline_frameworks: ['SOC2'],
      baseline_pack_coverage: { mapped_resources: 18, total_resources: 18, unmapped_resources: 0 },
      baseline_pack_validation: [],
    },
  ]

  const assignmentSummary = {
    total: 2,
    total_assignments: 2,
    device_assignments: 1,
    group_assignments: 1,
    baseline_pack_assignments: 1,
    items: [
      {
        assignment_id: 'assign-1',
        policy_id: 'pol-1',
        policy_name: 'Endpoint Hardening',
        policy_is_baseline_pack: false,
        target_type: 'device',
        target_id: 'dev-1001',
        target_name: 'DBCHK-LAPTOP-01',
        mode: 'enforce',
        priority: 100,
        active: true,
        matched_onboarding_plans: [{ id: 'plan-1', name: 'Primary Endpoint Rollout' }],
        updated_at: '2026-02-28T00:22:00Z',
      },
      {
        assignment_id: 'assign-2',
        policy_id: 'base-1',
        policy_name: 'CIS Level 1 Workstations',
        policy_is_baseline_pack: true,
        target_type: 'group',
        target_id: 'grp-1',
        target_name: 'Workstations',
        mode: 'audit',
        priority: 80,
        active: true,
        matched_onboarding_plans: [],
        updated_at: '2026-02-28T00:11:00Z',
      },
    ],
  }

  await page.route('**/api/v1/admin/whoami', async (route) => {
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

  await page.route('**/api/v1/admin/tenants', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [{ id: 'tenant-1', name: 'DB Check' }] }),
    })
  })

  await page.route('**/api/v1/admin/policies**', async (route) => {
    const url = new URL(route.request().url())
    const baselineOnly = url.searchParams.get('baseline_pack_only') === 'true'
    const includeInactive = url.searchParams.get('include_inactive') !== 'false'
    let items = baselineOnly
      ? baselinePolicies
      : [...standardPolicies, ...baselinePolicies]
    if (!includeInactive) {
      items = items.filter((item) => item.is_active)
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items,
        total: items.length,
        limit: Number(url.searchParams.get('limit') || items.length || 1),
        offset: Number(url.searchParams.get('offset') || 0),
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/policy-assignments/summary**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(assignmentSummary),
    })
  })

  await page.route('**/api/v1/admin/onboarding/plans**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          {
            id: 'plan-1',
            tenant_id: 'tenant-1',
            name: 'Primary Endpoint Rollout',
            description: 'Canary then staged enforce rollout',
            mode: 'audit',
            rollout_strategy: 'canary',
            paused: false,
            policy_ids: ['pol-1'],
            target_group_ids: ['grp-1'],
            canary_group_ids: ['grp-2'],
            created_at: '2026-02-27T18:00:00Z',
            updated_at: '2026-02-28T00:00:00Z',
          },
        ],
        total: 1,
        limit: 200,
        offset: 0,
      }),
    })
  })

  await page.route('**/api/v1/admin/tenants/tenant-1/device-groups**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: [
          { id: 'grp-1', name: 'Workstations', membership_mode: 'static' },
          { id: 'grp-2', name: 'Pilot', membership_mode: 'dynamic' },
        ],
      }),
    })
  })

  await page.goto('/policies')
  await page.getByRole('tab', { name: 'Policies' }).waitFor({ state: 'visible' })
  await page.waitForTimeout(500)
  await page.screenshot({
    path: '../.artifacts/ui-audit/policy-center-policies-tab.png',
    fullPage: true,
  })

  await page.getByRole('tab', { name: 'Baseline Packs' }).click()
  await page.getByText('Pack readiness console').waitFor({ state: 'visible' })
  await page.screenshot({
    path: '../.artifacts/ui-audit/policy-center-baseline-tab.png',
    fullPage: true,
  })

  await page.getByRole('tab', { name: 'Onboarding Plans' }).click()
  await page.getByRole('heading', { name: 'Create onboarding plan' }).waitFor({ state: 'visible' })
  await page.screenshot({
    path: '../.artifacts/ui-audit/policy-center-onboarding-tab.png',
    fullPage: true,
  })

  await page.getByRole('tab', { name: 'Assignments' }).click()
  await page.getByRole('heading', { name: 'Assignments' }).waitFor({ state: 'visible' })
  await page.screenshot({
    path: '../.artifacts/ui-audit/policy-center-assignments-tab.png',
    fullPage: true,
  })
})
