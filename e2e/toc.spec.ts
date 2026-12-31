// Table of contents on the left of the reader: items, jumps, current-position highlight, toggle, coexistence with the DAG panel.
import { expect, test, type Page } from '@playwright/test';
import { anchorOffset, gotoBook, hashAnchor, loadGraph, openFromReader, openNotes, panel, reader, rerootVia,
  setScroll, waitRoot } from './helpers';

const toc = (page: Page) => page.getByTestId('toc');
const item = (page: Page, id: string) => page.locator(`[data-testid="toc-item"][data-target="${id}"]`);
const current = (page: Page) => page.locator('[data-testid="toc-item"][aria-current="true"]');
const HEADINGS = 'h1.part, h1.chapter, h2.section, h3.subsection';

/** the heading's top minus the reader's top, in px */
const headingOffset = (page: Page, id: string) => reader(page).evaluate((r, i) =>
  document.getElementById(i)!.getBoundingClientRect().top - r.getBoundingClientRect().top, id);

/** scrolls the heading to `off` px below the reader's top, re-applied while off-screen blocks get their real sizes */
const putAt = (page: Page, id: string, off: number) => reader(page).evaluate(async (r, [i, o]) => {
  const el = document.getElementById(i as string)!;
  for (let n = 0; n < 20; n++) {
    r.scrollTop += el.getBoundingClientRect().top - r.getBoundingClientRect().top - (o as number);
    await new Promise(requestAnimationFrame);
  }
  return el.getBoundingClientRect().top - r.getBoundingClientRect().top;
}, [id, off] as const);

const headingIds = (page: Page, sel: string) =>
  reader(page).locator(sel).evaluateAll((els) => els.map((e) => e.id));

test.beforeEach(async ({ page }) => {
  await gotoBook(page);
  await expect(toc(page)).toBeVisible(); // 1440 px wide, nothing stored: open by default
});

test('one item per part, chapter, section and subsection, in book order', async ({ page }) => {
  const ids = await headingIds(page, HEADINGS);
  expect(ids.length).toBeGreaterThan(2);
  const items = await page.getByTestId('toc-item').evaluateAll((els) => els.map((e) => e.getAttribute('data-target')));
  expect(items).toEqual(ids);
  // unnumbered chapters (Preface, …) are listed too
  const chapters = await reader(page).locator('h1.chapter').evaluateAll((els) => els.map((e) => [e.id, e.hasAttribute('data-number')]));
  for (const [id] of chapters) await expect(item(page, id as string)).toBeVisible();
});

test('clicking an item puts its heading at the top of the reader, without touching the DAG or history', async ({ page }) => {
  const chapters = await headingIds(page, 'h1.chapter');
  const lastChapter = chapters[chapters.length - 1];
  const historyBefore = await page.evaluate(() => history.length);
  const urlBefore = page.url();

  await item(page, lastChapter).click();
  await expect.poll(() => headingOffset(page, lastChapter)).toBeGreaterThanOrEqual(0);
  await expect.poll(async () => Math.abs(await headingOffset(page, lastChapter))).toBeLessThanOrEqual(40);
  await expect(current(page)).toHaveAttribute('data-target', lastChapter);

  // its chapter is now expanded: jump to the last section in it
  const sections = await reader(page).locator('h2.section').evaluateAll((els) => els.map((e) => e.id));
  const section = sections[sections.length - 1];
  await expect(item(page, section)).toBeVisible();
  await item(page, section).click();
  await expect.poll(async () => Math.abs(await headingOffset(page, section))).toBeLessThanOrEqual(40);
  await expect(current(page)).toHaveAttribute('data-target', section);

  await expect(panel(page)).toHaveCount(0);
  expect(await page.evaluate(() => history.length)).toBe(historyBefore);
  expect(page.url()).toBe(urlBefore);
});

test('the current item follows the reader, and its chapter opens', async ({ page }) => {
  const sections = await headingIds(page, 'h2.section');
  expect(sections.length).toBeGreaterThan(2);
  for (const id of [sections[1], sections[sections.length - 1], sections[0]]) {
    expect(Math.abs((await putAt(page, id, 4)) - 4)).toBeLessThanOrEqual(1);
    await expect(current(page)).toHaveAttribute('data-target', id);
    await expect(current(page)).toBeVisible();
    await expect(current(page)).toBeInViewport();
  }
  await setScroll(page, 0);
  const first = (await headingIds(page, HEADINGS))[0];
  await expect.poll(async () => (await current(page).count()) === 0 || (await current(page).getAttribute('data-target')) === first)
    .toBe(true);
});

test('the toggle hides and shows the contents, keeps the reading position, and persists across reload', async ({ page }) => {
  const toggle = page.getByTestId('toc-toggle');
  await expect(toggle).toHaveAttribute('aria-label', 'Table of contents');
  const sections = await headingIds(page, 'h2.section');
  const before = await putAt(page, sections[2], 150);

  await toggle.click();
  await expect(toc(page)).toHaveCount(0);
  await expect.poll(async () => Math.abs((await headingOffset(page, sections[2])) - before)).toBeLessThanOrEqual(1);
  expect(await page.evaluate(() => localStorage.getItem('texgraph.tocOpen'))).toBe('false');

  await page.reload();
  await expect(page.locator('section.result').first()).toBeAttached();
  await expect(toggle).toBeVisible();
  await expect(toc(page)).toHaveCount(0);

  await toggle.click();
  await expect(toc(page)).toBeVisible();
  await page.reload();
  await expect(toc(page)).toBeVisible();
});

test('with the contents open, the graph opens and Back to origin restores the reading position', async ({ page, request }) => {
  const g = await loadGraph(request);
  const origin = g.deepest();
  const dep = [...g.deps.get(origin)!][0];
  test.skip(!dep, 'needs a result with a dependency');
  await openNotes(page, origin);
  await expect(toc(page)).toBeVisible();
  await openFromReader(page, origin);
  const pos = hashAnchor(page.url());
  expect(pos).not.toBeNull();
  await rerootVia(page, dep);
  await setScroll(page, 0);
  await page.getByTestId('back-to-origin').click();
  await waitRoot(page, origin);
  await expect.poll(async () => Math.abs((await anchorOffset(page, pos!.anchor))! - pos!.off)).toBeLessThanOrEqual(1);
});

test('narrow screens: a drawer that closes after a click', async ({ page }) => {
  await page.setViewportSize({ width: 760, height: 900 });
  await page.reload();
  await expect(page.locator('section.result').first()).toBeAttached();
  await expect(toc(page)).toHaveCount(0); // starts closed on narrow screens
  await page.getByTestId('toc-toggle').click();
  const chapters = await headingIds(page, 'h1.chapter');
  const target = chapters[chapters.length - 1];
  await item(page, target).click();
  await expect(toc(page)).toHaveCount(0);
  await expect.poll(async () => Math.abs(await headingOffset(page, target))).toBeLessThanOrEqual(40);
});
