// Navigation trail, Back-to-origin with exact scroll restore, browser history, reload (CONTRACT 5/9, 7).
import { expect, test, type Page } from '@playwright/test';
import { type G, anchorOffset, crumbIds, gotoBook, hashAnchor, loadGraph, openFromReader, panel, rerootVia, setScroll,
  waitRoot } from './helpers';

let g: G;
let origin: string;

/** walks n steps down the deepest dependency chain starting at `from` */
function chain(from: string, n: number): string[] {
  const out: string[] = [];
  let cur = from;
  for (let i = 0; i < n; i++) {
    const next = [...g.deps.get(cur)!].sort((a, b) => g.depth(b) - g.depth(a) || a.localeCompare(b))[0];
    if (!next) break;
    out.push(next);
    cur = next;
  }
  return out;
}

async function walk(page: Page, steps: string[]) {
  for (const id of steps) await rerootVia(page, id);
}

test.beforeEach(async ({ page, request }) => {
  g = await loadGraph(request);
  origin = process.env.NAV_ORIGIN ?? g.deepest();
  test.skip(g.depth(origin) < 7, 'needs a dependency chain of 6+ edges');
  await gotoBook(page);
});

test('after 5+ reroots, Back to origin restores the root and the exact reader scroll', async ({ page }) => {
  const recorded = await openFromReader(page, origin);
  expect(recorded).toBeGreaterThan(0);
  // The reader skips layout of off-screen blocks (estimated heights), so the exact position is the anchor block's
  // place on screen, not the raw scrollTop.
  const pos = hashAnchor(page.url());
  expect(pos, 'anchor=…&off=… in the hash').not.toBeNull();
  const steps = chain(origin, 6);
  expect(steps.length).toBe(6);
  await walk(page, steps.slice(0, 3));
  await setScroll(page, 0); // the reader moves away in the meantime
  await walk(page, steps.slice(3));
  expect(await crumbIds(page)).toEqual([origin, ...steps]);

  await page.getByTestId('back-to-origin').click();
  await waitRoot(page, origin);
  await expect.poll(async () => Math.abs((await anchorOffset(page, pos!.anchor))! - pos!.off)).toBeLessThanOrEqual(1);

  // history: backToOrigin pushed an entry, so Back returns to the last rerooted node
  await page.goBack();
  await waitRoot(page, steps[steps.length - 1]);
  await page.goForward();
  await waitRoot(page, origin);

  // reload with the hash present: same root, panel open
  await page.reload();
  await expect(panel(page)).toBeVisible({ timeout: 15_000 });
  await waitRoot(page, origin, 15_000);
});

test('browser Back steps the root back through the trail, Forward replays it', async ({ page }) => {
  await openFromReader(page, origin);
  const steps = chain(origin, 3);
  await walk(page, steps);
  await page.goBack();
  await waitRoot(page, steps[1]);
  await page.goBack();
  await waitRoot(page, steps[0]);
  await page.goForward();
  await waitRoot(page, steps[1]);
});

test('reload with a deep hash restores root, trail and panel', async ({ page }) => {
  await openFromReader(page, origin);
  const steps = chain(origin, 2);
  await walk(page, steps);
  const hash = new URL(page.url()).hash;
  expect(hash).toContain('node=');
  await page.reload();
  await expect(panel(page)).toBeVisible({ timeout: 15_000 });
  await waitRoot(page, steps[1], 15_000);
  expect(await crumbIds(page)).toEqual([origin, ...steps]);
});

test('clicking a breadcrumb truncates the trail', async ({ page }) => {
  await openFromReader(page, origin);
  const steps = chain(origin, 4);
  await walk(page, steps);
  expect(await crumbIds(page)).toEqual([origin, ...steps]);
  await page.getByTestId('crumb').nth(2).click();
  await waitRoot(page, steps[1]);
  expect(await crumbIds(page)).toEqual([origin, steps[0], steps[1]]);
});
