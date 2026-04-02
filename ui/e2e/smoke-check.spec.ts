import { test, expect } from '@playwright/test';

test('check for console errors on dashboard', async ({ page }) => {
  const errors: string[] = [];
  page.on('console', msg => {
    if (msg.type() === 'error') {
      errors.push(msg.text());
      console.log(`Error: ${msg.text()}`);
    }
  });

  page.on('pageerror', err => {
    errors.push(err.message);
    console.log(`Page Error: ${err.message}`);
  });

  // Access the live site
  await page.goto('https://dbcheck1771548489.baseliner.online/');
  
  // Wait a bit for JS to execute
  await page.waitForTimeout(5000);

  if (errors.length > 0) {
    console.log('--- FOUND ERRORS ---');
    console.log(errors.join('\n'));
  } else {
    console.log('No console errors found.');
  }
});
