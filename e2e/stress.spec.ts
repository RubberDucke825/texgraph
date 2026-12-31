// Large ancestry (tests/corpus/wide, 229 nodes). Needs the app serving that corpus; see README.md.
//   texgraph serve tests/corpus/wide --port 9002 --no-open
//   WIDE_BASE_URL=http://127.0.0.1:9002 npx playwright test stress.spec.ts
import { expect, test } from '@playwright/test';
import { expectDagNodes, gotoBook, lastLayoutMs, loadGraph, openFromReader, showAll, toggleMode } from './helpers';

const WIDE = process.env.WIDE_BASE_URL;
const ROOT = process.env.WIDE_ROOT ?? 'thm:wide-main';

test.use({ baseURL: WIDE ?? 'http://127.0.0.1:9002' });
test.skip(!WIDE, 'set WIDE_BASE_URL to an app serving tests/corpus/wide');

test('wide ancestry renders every node with layout under 2 s', async ({ page, request }) => {
  test.setTimeout(90_000);
  const g = await loadGraph(request);
  const want = new Set([ROOT, ...g.ancestors(ROOT)]);
  expect(want.size).toBeGreaterThan(220);
  await gotoBook(page);
  await openFromReader(page, ROOT, 20_000);
  expect(await page.getByTestId('dag-node').count()).toBeLessThan(want.size / 2);
  await showAll(page);
  await expectDagNodes(page, want, 20_000);
  const ms = await lastLayoutMs(page);
  expect(typeof ms).toBe('number');
  expect(ms!).toBeLessThan(2000);
});

test('used-by from a foundation definition shows its large descendant set', async ({ page, request }) => {
  test.setTimeout(90_000);
  const g = await loadGraph(request);
  const leaf = g.g.nodes.filter((n) => n.id.startsWith('def:w1-'))
    .sort((a, b) => g.descendants(b.id).size - g.descendants(a.id).size)[0].id;
  const want = new Set([leaf, ...g.descendants(leaf)]);
  expect(want.size).toBeGreaterThan(50);
  await gotoBook(page);
  await openFromReader(page, leaf, 20_000);
  await toggleMode(page);
  await showAll(page);
  await expectDagNodes(page, want, 20_000);
  expect((await lastLayoutMs(page))!).toBeLessThan(2000);
});
