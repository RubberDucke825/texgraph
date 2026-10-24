// Warm the server once: a cold Vite dev server optimizes dependencies on the first visit
// and reloads the page, which would otherwise break whichever test happens to run first.
import { chromium, type FullConfig } from '@playwright/test';

export default async function globalSetup(config: FullConfig) {
  const baseURL = config.projects[0].use.baseURL!;
  const browser = await chromium.launch();
  const page = await browser.newPage();
  for (let i = 0; i < 2; i++) {
    await page.goto(baseURL);
    await page.locator('section.result').first().waitFor({ state: 'attached', timeout: 60_000 });
    await page.waitForLoadState('networkidle');
  }
  await browser.close();
}
