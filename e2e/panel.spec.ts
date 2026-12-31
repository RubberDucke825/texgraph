// Split pane: width adjustable and persisted (CONTRACT 7), Escape closes (CONTRACT 8: absent when closed).
import { expect, test } from '@playwright/test';
import { gotoBook, headerOf, loadGraph, notes, openFromReader, openNotes, panel, sectionOf, waitNote } from './helpers';

test('dragging the divider by 150 px resizes the panel and the width survives a reload', async ({ page, request }) => {
  const g = await loadGraph(request);
  const id = g.g.nodes[0].id;
  await gotoBook(page);
  await openNotes(page, id);
  const before = (await page.getByTestId('notes-panel').boundingBox())!.width;
  const d = (await page.getByTestId('divider').boundingBox())!;
  const x = d.x + d.width / 2;
  const y = d.y + d.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x - 150, y, { steps: 15 });
  await page.mouse.up();
  const after = (await page.getByTestId('notes-panel').boundingBox())!.width;
  expect(Math.abs(Math.abs(after - before) - 150)).toBeLessThanOrEqual(10);

  await page.reload();
  await expect(page.locator('section.result').first()).toBeAttached({ timeout: 15_000 });
  if ((await page.getByTestId('notes-panel').count()) === 0) await openNotes(page, id);
  await expect(page.getByTestId('notes-panel')).toBeVisible();
  const reloaded = (await page.getByTestId('notes-panel').boundingBox())!.width;
  expect(Math.abs(reloaded - after)).toBeLessThanOrEqual(2);
});

test('Escape goes back one layer at a time: graph, then notes, then plain text', async ({ page, request }) => {
  const g = await loadGraph(request);
  await gotoBook(page);
  await openFromReader(page, g.deepest());
  await page.keyboard.press('Escape');
  await expect(panel(page)).toHaveCount(0);
  await expect(notes(page)).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(notes(page)).toHaveCount(0);
});

test('notes split what a result needs into statement and proof', async ({ page, request }) => {
  const g = await loadGraph(request);
  const id = g.deepest();
  await gotoBook(page);
  await openNotes(page, id);
  const items = notes(page).locator('.notes-list > section > ul > [data-testid="note-item"]');
  const shown = await items.evaluateAll((els) => els.map((e) => e.getAttribute('data-node-id')!));
  expect([...shown].sort()).toEqual([...g.deps.get(id)!].sort());
  const cited = new Set(g.g.edges.filter((e) => e.to === id && e.source === 'statement').map((e) => e.from));
  expect(shown.map((x) => cited.has(x))).toEqual([...shown.map((x) => cited.has(x))].sort((a, b) => Number(b) - Number(a)));
  await page.getByTestId('notes-usedby').click();
  await expect(notes(page).getByTestId('note-item')).toHaveCount(g.dependents.get(id)!.size);
});

test('a note opens in place down to what it is built on, and leads back to the text', async ({ page, request }) => {
  const g = await loadGraph(request);
  const id = g.deepest();
  const dep = [...g.deps.get(id)!].sort((a, b) => g.depth(b) - g.depth(a))[0];
  await gotoBook(page);
  await openNotes(page, id);
  const item = notes(page).locator(`.notes-list > section > ul > [data-node-id="${dep}"]`);
  await item.locator('.note-head').first().click();
  await expect(item.locator('.note-body [data-testid="note-item"]')).toHaveCount(g.deps.get(dep)!.size);
  await waitNote(page, id);
  await item.getByTestId('note-read').click();
  await expect(sectionOf(page, dep)).toBeInViewport();
});

test('"Learn it step by step" opens the study map at the first prerequisite', async ({ page, request }) => {
  const g = await loadGraph(request);
  const id = g.deepest();
  await gotoBook(page);
  await openNotes(page, id);
  await page.getByTestId('notes-learn').click();
  await expect(page.getByTestId('map-row')).toHaveCount(g.ancestors(id).size + 1);
  expect(g.deps.get((await page.getByTestId('map-card').getAttribute('data-node-id'))!)!.size).toBe(0);
});

test('phone: the notes open under the text and the tapped result stays in view', async ({ page, request }) => {
  const g = await loadGraph(request);
  const id = g.deepest();
  await page.setViewportSize({ width: 420, height: 860 });
  await gotoBook(page);
  await headerOf(page, id).evaluate((el) => el.scrollIntoView({ block: 'end' }));
  await page.waitForTimeout(300);
  await headerOf(page, id).click();
  await waitNote(page, id);
  await expect.poll(async () => {
    const [head, sheet] = [await headerOf(page, id).boundingBox(), await page.getByTestId('notes-panel').boundingBox()];
    return head!.y >= 0 && head!.y + head!.height <= sheet!.y;
  }).toBe(true);
});
