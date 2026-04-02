import { test, expect } from '@playwright/test';

test('check 7d view on operational pulse', async ({ page }) => {
  // Access the live site
  await page.goto('https://dbcheck1771548489.baseliner.online/');
  
  // Wait for initial load
  await page.waitForTimeout(3000);

  // Switch to 7d view
  const select = page.locator('select').first(); // The pulse window select
  await select.selectOption('7d');

  // Wait for data to refresh
  await page.waitForTimeout(5000);

  // Capture screenshot to see the "butt ugly" alignment
  await page.screenshot({ path: 'ui/test-results/pulse-7d-check.png', fullPage: true });
  
  console.log('Screenshot captured at ui/test-results/pulse-7d-check.png');
});
