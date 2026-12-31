import { expect, test, type Page } from '@playwright/test';
import { type G, anchorOffset, gotoBook, headerOf, loadGraph, notes, openFromReader, openNotes, panel, rerootVia, scrollReaderTo,
  sectionOf, setScroll, waitNote, waitRoot } from './helpers';

const back = (page: Page) => page.getByTestId('return');
let g: G;
let origin: string;
let far: string[];

test.beforeEach(async ({ page, request }) => {
  g = await loadGraph(request);
  await gotoBook(page);
  const tops = new Map(await page.locator('section.result').evaluateAll((els) =>
    els.map((e) => [e.getAttribute('data-node-id')!, e.getBoundingClientRect().top] as [string, number])));
  const apart = (a: string, b: string) => Math.abs(tops.get(a)! - tops.get(b)!);
  const farDeps = (id: string) => [...g.deps.get(id)!].filter((d) => apart(id, d) > 1500).sort((a, b) => apart(id, b) - apart(id, a));
  origin = [...g.g.nodes].sort((a, b) => farDeps(b.id).length - farDeps(a.id).length)[0].id;
  far = farDeps(origin);
  test.skip(far.length < 2, 'needs a result with two far-away dependencies');
});

async function readInBook(page: Page, id: string) {
  const item = notes(page).locator(`.notes-list > section > ul > [data-node-id="${id}"]`);
  if (!(await item.getByTestId('note-read').first().isVisible())) await item.locator('.note-head').first().click();
  await item.getByTestId('note-read').first().click();
  await expect(sectionOf(page, id)).toBeInViewport();
}

const isBackAt = (page: Page, id: string, off: number) =>
  expect.poll(async () => Math.abs((await anchorOffset(page, id))! - off)).toBeLessThanOrEqual(1);

test('"Read in book" leaves a button that returns to the exact place and notes', async ({ page }) => {
  await openNotes(page, origin);
  const off = (await anchorOffset(page, origin))!;
  await expect(back(page)).toHaveCount(0);
  await readInBook(page, far[0]);
  await expect(back(page)).toContainText(g.g.nodes.find((n) => n.id === origin)!.number);
  await waitNote(page, origin);
  await page.getByTestId('notes-close').click();
  await back(page).click();
  await isBackAt(page, origin, off);
  await waitNote(page, origin);
  await expect(back(page)).toHaveCount(0);
});

test('the browser Back button returns too', async ({ page }) => {
  await openNotes(page, origin);
  const off = (await anchorOffset(page, origin))!;
  await readInBook(page, far[0]);
  await expect(back(page)).toBeVisible();
  await page.goBack();
  await isBackAt(page, origin, off);
  await waitNote(page, origin);
  await expect(back(page)).toHaveCount(0);
});

test('reading several results from the same notes still leads back to the first theorem', async ({ page }) => {
  await openNotes(page, origin);
  const off = (await anchorOffset(page, origin))!;
  await readInBook(page, far[0]);
  await readInBook(page, far[1]);
  await back(page).click();
  await isBackAt(page, origin, off);
  await expect(back(page)).toHaveCount(0);
});

test('jumps nest: each press of the button goes back one theorem', async ({ page }) => {
  await openNotes(page, origin);
  await readInBook(page, far[0]);
  await openNotes(page, far[0]);
  await page.getByTestId('notes-learn').or(page.getByTestId('notes-graph')).first().waitFor();
  await page.getByTestId('notes-usedby').click();
  await readInBook(page, origin === far[1] ? far[0] : origin);
  await expect(back(page)).toContainText(g.g.nodes.find((n) => n.id === far[0])!.number);
  await back(page).click();
  await waitNote(page, far[0]);
  await expect(sectionOf(page, far[0])).toBeInViewport();
  await expect(back(page)).toContainText(g.g.nodes.find((n) => n.id === origin)!.number);
  await back(page).click();
  await waitNote(page, origin);
  await expect(headerOf(page, origin)).toBeInViewport();
});

test('the button goes away once you scroll back yourself, or dismiss it', async ({ page }) => {
  await openNotes(page, origin);
  await readInBook(page, far[0]);
  await expect(back(page)).toBeVisible();
  await page.mouse.move(600, 400);
  await page.mouse.wheel(0, 1);
  await scrollReaderTo(page, headerOf(page, origin));
  await expect(back(page)).toHaveCount(0);
  await readInBook(page, far[0]);
  await page.getByTestId('return-dismiss').click();
  await expect(back(page)).toHaveCount(0);
  await expect(sectionOf(page, far[0])).toBeInViewport();
});

test('a jump from a link in the text, with no notes open, can be undone', async ({ page }) => {
  const link = sectionOf(page, origin).locator(`a.xref[data-node-id="${far[0]}"]`)
    .or(page.locator(`.proof[data-for="${origin}"] a.xref[data-node-id="${far[0]}"]`)).first();
  await scrollReaderTo(page, link, 300);
  const before = await link.evaluate((el) => el.getBoundingClientRect().top);
  await link.click({ modifiers: ['ControlOrMeta'] });
  await expect(sectionOf(page, far[0])).toBeInViewport();
  await expect(back(page)).toContainText(g.g.nodes.find((n) => n.id === origin)!.number);
  await back(page).click();
  await expect.poll(async () => Math.abs((await link.evaluate((el) => el.getBoundingClientRect().top)) - before)).toBeLessThanOrEqual(1);
  await expect(notes(page)).toHaveCount(0);
});

test('learning step by step resumes at the same step, by button or browser Back', async ({ page }) => {
  await openNotes(page, origin);
  await page.getByTestId('notes-learn').click();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('ArrowRight');
  const card = page.getByTestId('map-card');
  const step = (await card.getAttribute('data-node-id'))!;
  for (const goBack of [() => back(page).click(), () => page.goBack()]) {
    await page.getByTestId('map-read').click();
    await expect(sectionOf(page, step)).toBeInViewport();
    await expect(back(page)).toContainText('learning');
    await goBack();
    await expect(card).toHaveAttribute('data-node-id', step);
    await expect(page.getByTestId('map-row')).toHaveCount(g.ancestors(origin).size + 1);
  }
  await page.keyboard.press('Escape');
  await expect(headerOf(page, origin)).toBeInViewport();
});

test('a jump from the graph returns to the graph at the same slider step', async ({ page }) => {
  await openFromReader(page, origin);
  await page.getByTestId('depth-slider').press('ArrowRight');
  await page.locator(`[data-testid="dag-node"][data-node-id="${far[0]}"]`).waitFor();
  await page.getByTestId('fit-view').click();
  await page.locator(`[data-testid="dag-node"][data-node-id="${far[0]}"]`).click();
  await page.getByTestId('pinned').getByTestId('jump-to-text').click();
  await expect(panel(page)).toHaveCount(0);
  await expect(sectionOf(page, far[0])).toBeInViewport();
  await back(page).click();
  await waitRoot(page, origin);
  await expect(page.getByTestId('depth-slider')).toHaveValue('2');
});

test('exploring in the graph and scrolling away leave no button behind', async ({ page }) => {
  await openFromReader(page, origin);
  await rerootVia(page, far[0]);
  await page.getByTestId('panel-close').click();
  await setScroll(page, 0);
  await expect(back(page)).toHaveCount(0);
});
