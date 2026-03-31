import { test } from '@playwright/test';

test('gauge visual audit', async ({ page }) => {
  await page.goto('https://dbcheck1771548489.baseliner.online/');
  await page.waitForTimeout(5000);

  // Focus specifically on the header where gauges are
  const header = page.locator('header, .glassCard').first();
  await header.screenshot({ path: 'ui/test-results/gauge-audit.png' });
  
  console.log('Gauge audit screenshot captured.');
});
