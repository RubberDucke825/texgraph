import { expect, test, type Page } from '@playwright/test';
import { dagNode, gotoBook, loadGraph, notes, sectionOf, waitRoot, type G } from './helpers';

const rows = (page: Page) => page.getByTestId('map-row');
const rowIds = (page: Page) => rows(page).evaluateAll((els) => els.map((e) => e.getAttribute('data-node-id')!));
const card = (page: Page) => page.getByTestId('map-card');
const linksOf = (g: G, id: string) => new Set([...g.deps.get(id)!, ...g.dependents.get(id)!]).size;

async function openMap(page: Page) {
  await gotoBook(page);
  await page.getByTestId('map-toggle').click();
  await expect(page.getByTestId('book-map')).toBeVisible();
}

test('the map shows every result once, most connected first', async ({ page, request }) => {
  const g = await loadGraph(request);
  await openMap(page);
  await expect(page.getByTestId('map-dot')).toHaveCount(g.g.nodes.length);
  const ids = await rowIds(page);
  expect([...ids].sort()).toEqual(g.g.nodes.map((n) => n.id).sort());
  const links = ids.map((id) => linksOf(g, id));
  expect(links).toEqual([...links].sort((a, b) => b - a));
});

test('book order lists results as they appear in the text', async ({ page, request }) => {
  const g = await loadGraph(request);
  await openMap(page);
  await page.getByTestId('map-sort-book').click();
  expect(await rowIds(page)).toEqual(g.g.nodes.map((n) => n.id));
});

test('type filters add up and clear again', async ({ page, request }) => {
  const g = await loadGraph(request);
  const [first, second] = [...new Set(g.g.nodes.map((n) => n.type))];
  const count = (...types: string[]) => g.g.nodes.filter((n) => types.includes(n.type)).length;
  const chip = (type: string) => page.locator(`[data-testid="map-type"][data-type="${type}"]`);
  await openMap(page);
  await chip(first).click();
  await expect(rows(page)).toHaveCount(count(first));
  await chip(second).click();
  await expect(rows(page)).toHaveCount(count(first, second));
  await chip(first).click();
  await chip(second).click();
  await expect(rows(page)).toHaveCount(g.g.nodes.length);
});

test('a plain question finds the named result, and nonsense finds nothing', async ({ page }) => {
  await openMap(page);
  const search = page.getByTestId('map-search');
  await search.fill('what is the intermediate value theorem?');
  await expect(rows(page).first()).toContainText(/intermediate value/i);
  await search.press('Enter');
  await expect(card(page)).toContainText(/intermediate value/i);
  const label = await rows(page).first().locator('.map-label').innerText();
  await search.fill(label);
  await expect(rows(page).first()).toContainText(label);
  await search.fill('zzyzx');
  await expect(rows(page)).toHaveCount(0);
  await page.getByTestId('map-clear').click();
  await expect(rows(page)).not.toHaveCount(0);
});

test('"Learn first" lists every prerequisite before the results that need it', async ({ page, request }) => {
  const g = await loadGraph(request);
  const goal = g.deepest();
  await openMap(page);
  await page.locator(`[data-testid="map-row"][data-node-id="${goal}"]`).click();
  await page.getByTestId('map-learn').click();
  const ids = await rowIds(page);
  expect([...ids].sort()).toEqual([...g.ancestors(goal), goal].sort());
  await expect(card(page)).toHaveAttribute('data-node-id', ids[0]);
  for (const [i, id] of ids.entries()) for (const dep of g.deps.get(id)!) if (dep !== id) expect(ids.indexOf(dep)).toBeLessThan(i);
});

test('Next, Previous and the arrow keys step through the list', async ({ page }) => {
  await openMap(page);
  const ids = await rowIds(page);
  await rows(page).first().click();
  await expect(page.getByTestId('map-prev')).toBeDisabled();
  await page.getByTestId('map-next').click();
  await expect(card(page)).toHaveAttribute('data-node-id', ids[1]);
  await page.keyboard.press('ArrowRight');
  await expect(card(page)).toHaveAttribute('data-node-id', ids[2]);
  await page.keyboard.press('ArrowLeft');
  await expect(card(page)).toHaveAttribute('data-node-id', ids[1]);
});

test('a result opens in the text and in the graph; Escape closes the map', async ({ page, request }) => {
  const id = (await loadGraph(request)).deepest();
  const row = page.locator(`[data-testid="map-row"][data-node-id="${id}"]`);
  await openMap(page);
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('book-map')).toHaveCount(0);

  await page.getByTestId('map-toggle').click();
  await row.click();
  await page.getByTestId('map-read').click();
  await expect(page.getByTestId('book-map')).toHaveCount(0);
  await expect(sectionOf(page, id)).toBeInViewport();
  await expect(notes(page)).toHaveCount(0);

  await page.getByTestId('map-toggle').click();
  await row.click();
  await page.getByTestId('map-graph').click();
  await waitRoot(page, id);
  await expect(dagNode(page, id)).toBeVisible();
});
