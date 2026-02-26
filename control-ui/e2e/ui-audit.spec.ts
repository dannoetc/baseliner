import { test } from '@playwright/test'
import fs from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const shotsDir = path.resolve(__dirname, '../../.artifacts/ui-audit')

async function capture(page: Parameters<typeof test>[0]['page'], name: string, route: string) {
  await page.goto(route)
  await page.waitForLoadState('domcontentloaded')
  await page.waitForTimeout(800)
  await page.screenshot({
    path: path.join(shotsDir, name),
    fullPage: true,
  })
}

test('ui-audit control plane baseline', async ({ page }) => {
  test.setTimeout(180_000)
  await fs.mkdir(shotsDir, { recursive: true })

  await capture(page, 'control-dashboard-refactor.png', '/dashboard')
  await capture(page, 'control-instances-refactor.png', '/instances')
  await capture(page, 'control-instance-detail-refactor.png', '/instances/inst-001')
  await capture(page, 'control-nodes-refactor.png', '/nodes')
  await capture(page, 'control-reports-refactor.png', '/reports')
  await capture(page, 'control-integrations-refactor.png', '/integrations')
  await capture(page, 'control-library-refactor.png', '/library?tab=software')
  await capture(page, 'control-library-software-detail-refactor.png', '/library/software/soft-1')
  await capture(page, 'control-library-script-detail-refactor.png', '/library/scripts/script-1')
  await capture(page, 'control-feed-refactor.png', '/feed')
  await capture(
    page,
    'control-feed-revision-detail-refactor.png',
    '/feed/revisions/stable/rev-2025-02-08-01'
  )
  await capture(page, 'control-database-refactor.png', '/database')
  await capture(page, 'control-audit-refactor.png', '/audit')
  await capture(page, 'control-users-refactor.png', '/users')
  await capture(page, 'control-settings-refactor.png', '/settings')
})
