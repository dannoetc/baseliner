import { test, expect } from '@playwright/test';

test('audit notification dropdown content', async ({ page }) => {
  await page.goto('https://dbcheck1771548489.baseliner.online/');
  
  // Use more robust selector
  const bell = page.getByLabel('Notifications');
  await bell.waitFor({ state: 'visible', timeout: 15000 });

  // Click the notification bell
  await bell.click();
  
  // Wait for dropdown
  const dropdown = page.locator('.mantine-Menu-dropdown');
  await dropdown.waitFor({ state: 'visible' });

  // Wait for items to load
  await page.waitForTimeout(3000);

  // Capture all text in the dropdown
  const content = await dropdown.innerText();
  console.log('--- NOTIFICATION DROPDOWN CONTENT ---');
  console.log(content);
  
  // Visual confirmation
  await page.screenshot({ path: 'ui/test-results/notification-audit.png' });
});
