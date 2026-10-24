// Split pane: width adjustable and persisted (CONTRACT 7), Escape closes (CONTRACT 8: absent when closed).
import { expect, test } from '@playwright/test';
import { gotoBook, loadGraph, openFromReader, panel } from './helpers';

test('dragging the divider by 150 px resizes the panel and the width survives a reload', async ({ page, request }) => {
  const g = await loadGraph(request);
  const id = g.g.nodes[0].id;
  await gotoBook(page);
  await openFromReader(page, id);
  const before = (await panel(page).boundingBox())!.width;
  const d = (await page.getByTestId('divider').boundingBox())!;
  const x = d.x + d.width / 2;
  const y = d.y + d.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x - 150, y, { steps: 15 });
  await page.mouse.up();
  const after = (await panel(page).boundingBox())!.width;
  expect(Math.abs(Math.abs(after - before) - 150)).toBeLessThanOrEqual(10);

  await page.reload();
  await expect(page.locator('section.result').first()).toBeAttached({ timeout: 15_000 });
  if ((await panel(page).count()) === 0) await openFromReader(page, id);
  await expect(panel(page)).toBeVisible();
  const reloaded = (await panel(page).boundingBox())!.width;
  expect(Math.abs(reloaded - after)).toBeLessThanOrEqual(2);
});

test('Escape closes the panel (removed from the DOM)', async ({ page, request }) => {
  const g = await loadGraph(request);
  await gotoBook(page);
  await openFromReader(page, g.g.nodes[0].id);
  await page.keyboard.press('Escape');
  await expect(panel(page)).toHaveCount(0);
});
