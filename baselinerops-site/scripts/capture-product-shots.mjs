import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const UI_BASE_URL = process.env.BASELINER_UI_CAPTURE_URL ?? 'http://127.0.0.1:5173'
const VIEWPORT = { width: 1540, height: 940 }

const shots = [
  {
    name: 'policies',
    filename: 'product-shot-policies.png',
    readyText: 'Policy center',
    tabName: 'Policies',
  },
  {
    name: 'onboarding',
    filename: 'product-shot-onboarding.png',
    readyText: 'Create onboarding plan',
    tabName: 'Onboarding Plans',
  },
  {
    name: 'assignments',
    filename: 'product-shot-assignments.png',
    readyText: 'Assignments',
    tabName: 'Assignments',
  },
]

const standardPolicies = [
  {
    id: 'pol-1',
    name: 'Endpoint Hardening',
    is_active: true,
    is_baseline_pack: false,
    schema_version: '1.0',
    updated_at: '2026-03-01T18:05:00Z',
  },
  {
    id: 'pol-2',
    name: 'Workstation Patch Guard',
    is_active: true,
    is_baseline_pack: false,
    schema_version: '1.0',
    updated_at: '2026-03-01T17:26:00Z',
  },
]

const baselinePolicies = [
  {
    id: 'base-1',
    name: 'CIS Level 1 Workstations',
    is_active: true,
    is_baseline_pack: true,
    schema_version: '1.0',
    updated_at: '2026-03-01T17:45:00Z',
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
    updated_at: '2026-03-01T16:55:00Z',
    baseline_frameworks: ['SOC2'],
    baseline_pack_coverage: { mapped_resources: 18, total_resources: 18, unmapped_resources: 0 },
    baseline_pack_validation: [],
  },
]

const assignmentSummary = {
  total: 3,
  total_assignments: 3,
  device_assignments: 1,
  group_assignments: 2,
  baseline_pack_assignments: 1,
  items: [
    {
      assignment_id: 'assign-1',
      policy_id: 'pol-1',
      policy_name: 'Endpoint Hardening',
      policy_is_baseline_pack: false,
      target_type: 'device',
      target_id: 'dev-1001',
      target_name: 'NSH-WKS-17',
      mode: 'enforce',
      priority: 100,
      active: true,
      matched_onboarding_plans: [{ id: 'plan-1', name: 'Primary Endpoint Rollout' }],
      updated_at: '2026-03-01T18:22:00Z',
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
      updated_at: '2026-03-01T18:11:00Z',
    },
    {
      assignment_id: 'assign-3',
      policy_id: 'pol-2',
      policy_name: 'Workstation Patch Guard',
      policy_is_baseline_pack: false,
      target_type: 'group',
      target_id: 'grp-2',
      target_name: 'Pilot Ring',
      mode: 'audit',
      priority: 70,
      active: true,
      matched_onboarding_plans: [{ id: 'plan-1', name: 'Primary Endpoint Rollout' }],
      updated_at: '2026-03-01T17:58:00Z',
    },
  ],
}

const outDir = resolve(fileURLToPath(new URL('../src/assets', import.meta.url)))

async function registerRoutes(page) {
  await page.route('**/api/v1/admin/whoami', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        principal_type: 'admin',
        tenant_id: 'tenant-1',
        tenant: { id: 'tenant-1', name: 'Northline Managed Services' },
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
      body: JSON.stringify({ items: [{ id: 'tenant-1', name: 'Northline Managed Services' }] }),
    })
  })

  await page.route('**/api/v1/admin/policies**', async (route) => {
    const url = new URL(route.request().url())
    const baselineOnly = url.searchParams.get('baseline_pack_only') === 'true'
    const includeInactive = url.searchParams.get('include_inactive') !== 'false'
    let items = baselineOnly ? baselinePolicies : [...standardPolicies, ...baselinePolicies]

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
            description: 'Audit-first canary wave before staged enforce promotion.',
            mode: 'audit',
            rollout_strategy: 'canary',
            paused: false,
            policy_ids: ['pol-1', 'pol-2'],
            target_group_ids: ['grp-1'],
            canary_group_ids: ['grp-2'],
            created_at: '2026-02-28T18:00:00Z',
            updated_at: '2026-03-01T18:00:00Z',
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
          { id: 'grp-2', name: 'Pilot Ring', membership_mode: 'dynamic' },
        ],
      }),
    })
  })
}

async function capture() {
  const browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({
    viewport: VIEWPORT,
    deviceScaleFactor: 2,
  })
  const page = await context.newPage()

  await page.addInitScript(() => {
    localStorage.setItem('baseliner.apiBaseUrl', '/api')
    localStorage.setItem('baseliner.adminKey', 'baselinerops-site-capture-key')
    localStorage.setItem('baseliner.tenantId', 'tenant-1')
    localStorage.setItem('baseliner.authMode', 'admin')
  })

  await registerRoutes(page)
  await mkdir(outDir, { recursive: true })

  try {
    await page.goto(`${UI_BASE_URL}/policies`, { waitUntil: 'domcontentloaded' })
    await page.getByRole('tab', { name: 'Policies' }).waitFor({ state: 'visible' })
    await page.waitForTimeout(900)

    for (const shot of shots) {
      if (shot.tabName !== 'Policies') {
        await page.getByRole('tab', { name: shot.tabName }).click()
      }

      await page.getByText(shot.readyText).first().waitFor({ state: 'visible' })
      await page.waitForTimeout(450)

      const output = resolve(outDir, shot.filename)
      await mkdir(dirname(output), { recursive: true })
      await page.screenshot({
        path: output,
        fullPage: false,
        animations: 'disabled',
      })
      console.log(`Captured ${shot.name} -> ${output}`)
    }
  } finally {
    await context.close()
    await browser.close()
  }
}

capture().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
