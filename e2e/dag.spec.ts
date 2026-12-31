// DAG panel (CONTRACT 8, DECISIONS 11/14/15). Expected node sets come from /data/graph.json, never the UI.
import { expect, test } from '@playwright/test';
import { type G, crumbIds, dagNode, ensureClickable, dagNodeIds, expectDagNodes, gotoBook, lastLayoutMs,
  loadGraph, openFromReader, openNotes, showAll, toggleMode, waitRoot } from './helpers';

// Roots come from DAG_ROOT / USEDBY_ROOT, else they are chosen from graph.json
// (deepest dependency chain / most descendants), so the spec is book-agnostic.
let ROOT: string;
let USEDBY_ROOT: string;

let g: G;
test.beforeEach(async ({ page, request }) => {
  g = await loadGraph(request);
  const has = (id: string | undefined) => !!id && g.g.nodes.some((n) => n.id === id);
  ROOT = process.env.DAG_ROOT ?? g.deepest();
  USEDBY_ROOT = process.env.USEDBY_ROOT
    ?? [...g.g.nodes].sort((a, b) => g.descendants(b.id).size - g.descendants(a.id).size)[0].id;
  test.skip(!has(ROOT), `${ROOT} not in this book`);
  test.skip((g.deps.get(ROOT)?.size ?? 0) === 0, 'book has no edges');
  await gotoBook(page);
  await openFromReader(page, ROOT);
  await showAll(page);
});

test('shows exactly the root and its full ancestry', async ({ page }) => {
  const want = new Set([ROOT, ...g.ancestors(ROOT)]);
  // book-specific pin, e.g. DAG_ROOT=<id> EXPECT_ANCESTRY=40 (root included)
  if (process.env.EXPECT_ANCESTRY) expect(want.size).toBe(Number(process.env.EXPECT_ANCESTRY));
  await expectDagNodes(page, want);
  await expect(page.locator('[data-testid="dag-node"][data-root="true"]')).toHaveCount(1);
  await expect(dagNode(page, ROOT)).toHaveAttribute('data-root', 'true');
});

test('direct dependencies carry data-direct=true, nothing else does', async ({ page }) => {
  const direct = await page.locator('[data-testid="dag-node"][data-direct="true"]')
    .evaluateAll((els) => els.map((e) => e.getAttribute('data-node-id')!).sort());
  expect(direct).toEqual([...g.deps.get(ROOT)!].sort());
});

test('edges: one per graph edge in the subgraph, each with data-source', async ({ page }) => {
  const ids = new Set([ROOT, ...g.ancestors(ROOT)]);
  const induced = g.induced(ids);
  const edges = page.getByTestId('dag-edge');
  await expect(edges).toHaveCount(induced.length);
  const sources = await edges.evaluateAll((els) => els.map((e) => e.getAttribute('data-source')));
  for (const s of sources) expect(['statement', 'proof']).toContain(s);
  expect(sources.filter((s) => s === 'statement').length).toBe(induced.filter((e) => e.source === 'statement').length);
});

test('layout finishes in under 500 ms', async ({ page }) => {
  const ms = await lastLayoutMs(page);
  expect(typeof ms).toBe('number');
  expect(ms!).toBeLessThan(500);
});

test('CONTRACT 7: "See as graph" to rendered DAG in under 500 ms (in-page clock)', async ({ page }) => {
  // measured from the click event to dag-ready[data-root] changing, so Playwright's own
  // actionability waits are excluded; uses a second root because ROOT is already open
  const other = USEDBY_ROOT !== ROOT && g.g.nodes.some((n) => n.id === USEDBY_ROOT) ? USEDBY_ROOT : g.g.nodes[0].id;
  await openNotes(page, other);
  await page.evaluate((root) => {
    const w = window as unknown as { __t: { click: number; ready: number } };
    w.__t = { click: 0, ready: 0 };
    document.addEventListener('click', () => { if (!w.__t.click) w.__t.click = performance.now(); }, { capture: true, once: true });
    const tick = () => {
      if (document.querySelector('[data-testid="dag-ready"]')?.getAttribute('data-root') === root) w.__t.ready = performance.now();
      else requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }, other);
  await page.getByTestId('notes-graph').click();
  await waitRoot(page, other);
  const t = await page.evaluate(() => (window as unknown as { __t: { click: number; ready: number } }).__t);
  expect(t.click).toBeGreaterThan(0);
  expect(t.ready - t.click).toBeLessThan(500);
});

test('hovering a node shows a statement popover', async ({ page }) => {
  const other = [...g.deps.get(ROOT)!][0];
  await ensureClickable(page, other);
  await dagNode(page, other).hover();
  const pop = page.getByTestId('popover');
  await expect(pop).toBeVisible();
  expect(((await pop.innerText()) ?? '').trim().length).toBeGreaterThan(10);
});

test('clicking a node pins its statement with reroot / jump / unpin buttons', async ({ page }) => {
  const other = [...g.deps.get(ROOT)!][0];
  await ensureClickable(page, other);
  await dagNode(page, other).click();
  const pinned = page.getByTestId('pinned');
  await expect(pinned).toBeVisible();
  for (const id of ['reroot', 'jump-to-text', 'unpin']) await expect(pinned.getByTestId(id)).toBeVisible();
  await pinned.getByTestId('unpin').click();
  await expect(pinned).toBeHidden();
});

test('reroot from the pinned panel changes the root and adds a crumb', async ({ page }) => {
  const other = [...g.deps.get(ROOT)!].sort((a, b) => g.ancestors(b).size - g.ancestors(a).size)[0];
  expect(await crumbIds(page)).toEqual([ROOT]);
  await ensureClickable(page, other);
  await dagNode(page, other).click();
  await page.getByTestId('pinned').getByTestId('reroot').click();
  await waitRoot(page, other);
  await showAll(page);
  expect(await crumbIds(page)).toEqual([ROOT, other]);
  await expectDagNodes(page, new Set([other, ...g.ancestors(other)]));
});

test('the graph opens one step deep, and each slider step adds the next layer', async ({ page }) => {
  await openFromReader(page, ROOT);
  const slider = page.getByTestId('depth-slider');
  await expect(slider).toHaveValue('1');
  let layer = [ROOT];
  const want = new Set(layer);
  for (let step = 1; step <= Math.min(3, Number(await slider.getAttribute('max'))); step++) {
    if (step > 1) await slider.press('ArrowRight');
    await expect(slider).toHaveValue(String(step));
    layer = [...new Set(layer.flatMap((id) => [...g.deps.get(id)!]))].filter((id) => !want.has(id));
    layer.forEach((id) => want.add(id));
    await expectDagNodes(page, want);
  }
});

test('a new root starts again at one step', async ({ page }) => {
  const other = [...g.deps.get(ROOT)!].sort((a, b) => g.ancestors(b).size - g.ancestors(a).size)[0];
  await ensureClickable(page, other);
  await dagNode(page, other).click();
  await page.getByTestId('pinned').getByTestId('reroot').click();
  await waitRoot(page, other);
  await expectDagNodes(page, new Set([other, ...g.deps.get(other)!]));
});

test('mode toggle shows all descendants ("used by")', async ({ page }) => {
  await openFromReader(page, USEDBY_ROOT);
  await toggleMode(page);
  await showAll(page);
  const want = new Set([USEDBY_ROOT, ...g.descendants(USEDBY_ROOT)]);
  await expectDagNodes(page, want);
  const shown = new Set(await dagNodeIds(page));
  for (const d of g.dependents.get(USEDBY_ROOT)!) expect(shown.has(d), `direct dependent ${d}`).toBe(true);
  await toggleMode(page);
  await showAll(page);
  await expectDagNodes(page, new Set([USEDBY_ROOT, ...g.ancestors(USEDBY_ROOT)]));
});

test('fit-view button exists and keeps all nodes', async ({ page }) => {
  const fit = page.getByTestId('fit-view');
  await expect(fit).toBeVisible();
  await fit.click();
  await expectDagNodes(page, new Set([ROOT, ...g.ancestors(ROOT)]));
});
