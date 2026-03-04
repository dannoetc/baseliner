import { expect, test } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const CURRENT_DIR = path.dirname(fileURLToPath(import.meta.url))
const OUT_DIR = path.resolve(CURRENT_DIR, '../../docs/assets/screenshots')
const ADMIN_KEY = process.env.BASELINER_DOCS_CAPTURE_ADMIN_KEY || process.env.BASELINER_ADMIN_KEY || ''

function out(name: string) {
  mkdirSync(OUT_DIR, { recursive: true })
  return path.join(OUT_DIR, name)
}

async function loginWithAdminKey(page: Parameters<typeof test>[0]['page']) {
  if (!ADMIN_KEY) {
    throw new Error('BASELINER_DOCS_CAPTURE_ADMIN_KEY (or BASELINER_ADMIN_KEY) is required for docs screenshot capture.')
  }

  await page.addInitScript((adminKey: string) => {
    window.localStorage.setItem('baseliner.apiBaseUrl', 'http://localhost:8000')
    window.localStorage.setItem('baseliner.adminKey', adminKey)
    window.localStorage.setItem('baseliner.authMode', 'admin')
    window.localStorage.setItem('baseliner.tenantId', '00000000-0000-0000-0000-000000000001')
  }, ADMIN_KEY)
  await page.goto('/dashboard')
  await page.waitForURL('**/dashboard', { timeout: 60_000 })
  await expect(page.getByRole('link', { name: 'Dashboard' })).toBeVisible()
}

test('capture real workflow screenshots from seeded tenant', async ({ page }) => {
  test.setTimeout(300_000)

  await loginWithAdminKey(page)

  await page.goto('/dashboard')
  await expect(page.getByRole('link', { name: 'Dashboard' })).toBeVisible()
  await page.screenshot({ path: out('workflow-dashboard-overview.png'), fullPage: true })

  await page.goto('/devices')
  await expect(page.getByRole('heading', { name: 'Devices' })).toBeVisible()
  await page.screenshot({ path: out('workflow-devices-inventory.png'), fullPage: true })

  await page.goto('/policies')
  await expect(page.getByRole('tab', { name: 'Policies' })).toBeVisible()
  await expect(page.getByText('Policy Center')).toBeVisible()
  await page.screenshot({ path: out('workflow-policy-center-policies.png'), fullPage: true })

  await page.getByRole('tab', { name: 'Baseline Packs' }).click()
  await expect(page.getByText('Pack readiness console')).toBeVisible()
  await page.screenshot({ path: out('workflow-policy-center-baseline-packs.png'), fullPage: true })

  await page.getByRole('tab', { name: 'Onboarding Plans' }).click()
  await expect(page.getByRole('heading', { name: 'Create onboarding plan' })).toBeVisible()
  await page.screenshot({ path: out('workflow-policy-center-onboarding.png'), fullPage: true })

  await page.getByRole('tab', { name: 'Assignments' }).click()
  await expect(page.getByRole('heading', { name: 'Assignments' })).toBeVisible()
  await page.screenshot({ path: out('workflow-policy-center-assignments.png'), fullPage: true })

  await page.goto('/logs?tab=runs')
  await expect(page.getByRole('heading', { name: 'Runs & Logs' })).toBeVisible()
  await page.screenshot({ path: out('workflow-runs-and-logs.png'), fullPage: true })

  await page.goto('/compliance')
  await expect(page.getByRole('heading', { name: 'Compliance' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Control posture' })).toBeVisible()
  await page.screenshot({ path: out('workflow-compliance-control-posture.png'), fullPage: true })

  await page.goto('/incident-center')
  await expect(page.getByRole('heading', { name: 'Operations Command Deck' })).toBeVisible()
  await page.screenshot({ path: out('workflow-incident-center-triage.png'), fullPage: true })

  await page.getByRole('tab', { name: 'Action Queue' }).click()
  await expect(page.getByText('Pending Decisions')).toBeVisible()
  await page.screenshot({ path: out('workflow-incident-center-action-queue.png'), fullPage: true })

  await page.goto('/reports')
  await expect(page.getByRole('heading', { name: 'Reports' })).toBeVisible()
  await expect(page.getByText('Report Navigator')).toBeVisible()
  await page.screenshot({ path: out('workflow-reports-ops-health.png'), fullPage: true })

  await page.getByRole('button', { name: 'Software Failures' }).click()
  await expect(page.getByText('Software failure hotspots')).toBeVisible()
  await page.screenshot({ path: out('workflow-reports-software-failures.png'), fullPage: true })

  await page.getByRole('button', { name: 'Exports' }).click()
  await expect(page.getByText('Compliance export artifacts')).toBeVisible()
  await page.screenshot({ path: out('workflow-reports-exports.png'), fullPage: true })

  await page.goto('/library?tab=software')
  await expect(page.getByRole('tab', { name: 'Software' })).toBeVisible()
  await expect(page.getByText('Software Library')).toBeVisible()
  await page.screenshot({ path: out('workflow-library-software.png'), fullPage: true })

  await page.getByRole('tab', { name: 'Scripts' }).click()
  await expect(page.getByText('Script Library')).toBeVisible()
  await page.screenshot({ path: out('workflow-library-scripts.png'), fullPage: true })

  await page.goto('/settings')
  await expect(page.getByRole('heading', { name: 'Settings' })).toBeVisible()
  await page.screenshot({ path: out('workflow-settings-access.png'), fullPage: true })
})
