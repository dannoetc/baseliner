import { test } from '@playwright/test';

test('compare 24h and 7d pulse visuals', async ({ page }) => {
  // Use a longer timeout for the whole test
  test.setTimeout(60000);

  await page.goto('https://dbcheck1771548489.baseliner.online/');
  
  // Wait for the dashboard to be visible
  await page.waitForSelector('text=Operational Status', { timeout: 15000 });
  await page.waitForTimeout(3000);

  // Capture 24h (Default)
  await page.screenshot({ path: 'ui/test-results/pulse-24h-baseline.png' });
  console.log('Captured 24h visual');

  // Switch to 7d using a more robust selector
  // Look for the select that has 24h as current value
  const select = page.locator('select').filter({ hasText: '24h' });
  await select.selectOption('7d');
  
  // Wait for the "WINDOW: 7D_REALTIME" graticule to appear or just wait for data
  await page.waitForTimeout(5000);

  // Capture 7d
  await page.screenshot({ path: 'ui/test-results/pulse-7d-comparison.png' });
  console.log('Captured 7d visual');
});
