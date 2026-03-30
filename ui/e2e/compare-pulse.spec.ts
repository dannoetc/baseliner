import { test } from '@playwright/test';

test('compare 24h and 7d pulse visuals', async ({ page }) => {
  await page.goto('https://dbcheck1771548489.baseliner.online/');
  await page.waitForTimeout(4000);

  // Capture 24h (Default)
  await page.screenshot({ path: 'ui/test-results/pulse-24h-baseline.png' });
  console.log('Captured 24h visual');

  // Switch to 7d
  const select = page.locator('select').first();
  await select.selectOption('7d');
  await page.waitForTimeout(5000);

  // Capture 7d
  await page.screenshot({ path: 'ui/test-results/pulse-7d-comparison.png' });
  console.log('Captured 7d visual');
});
