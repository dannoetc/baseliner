import { expect, test } from '@playwright/test'

test('activity dock tooltip shows resolved device identity and run timestamp', async ({ page }) => {
  await page.goto('https://dbcheck1771548489.baseliner.online/')

  const dockBar = page.locator('[class*="commandDock"] div[style*="background-color"]').first()
  await dockBar.waitFor({ state: 'visible', timeout: 15000 })
  await dockBar.hover()

  const tooltip = page.locator('.mantine-Tooltip-tooltip')
  await tooltip.waitFor({ state: 'visible' })

  const content = await tooltip.innerText()

  expect(content).toContain('//')
  expect(content).toMatch(/\d{2}:\d{2}/)
  expect(content).not.toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/im)

  await page.screenshot({ path: 'ui/test-results/dock-tooltip-audit.png' })
})
