// `--math client` (CONTRACT §10): book.html keeps <span class="math">\(..\)</span>; the browser typesets it
// lazily with the bundled MathJax (visible sections first, popover/pinned on demand).
// Needs CLIENT_MATH_BASE_URL: a `texgraph serve <book> --math client` on its own port, e.g.
//   uv run texgraph serve examples/sample-book --math client --out /tmp/tg-client --no-open --port 9001
import { expect, test, type Page } from '@playwright/test';
import { G, showAll, type Graph } from './helpers';

const BASE = process.env.CLIENT_MATH_BASE_URL;
test.skip(!BASE, 'CLIENT_MATH_BASE_URL not set (a `texgraph serve <book> --math client`)');

interface ClientGraph extends Graph {
  book: Graph['book'] & { math_output?: string; macros?: Record<string, unknown> };
  nodes: (Graph['nodes'][number] & { statement_html: string })[];
}

let raw: ClientGraph;
test.beforeEach(async ({ request }) => {
  raw = (await (await request.get(`${BASE}/data/graph.json`)).json()) as ClientGraph;
});

const hasMath = (html: string) => /class="math\b/.test(html);

/** untypeset / typeset / error math spans whose box intersects the reader viewport */
function viewportMath(page: Page) {
  return page.getByTestId('reader').evaluate((r) => {
    const rb = r.getBoundingClientRect();
    const out = { untypeset: 0, typeset: 0, errors: 0, mjx: 0 };
    for (const s of Array.from(r.querySelectorAll('span.math'))) {
      const b = s.getBoundingClientRect();
      if (b.bottom < rb.top || b.top > rb.bottom || (b.width === 0 && b.height === 0 && !s.classList.contains('typeset'))) continue;
      if (s.classList.contains('math-error')) out.errors++;
      else if (s.classList.contains('typeset')) {
        out.typeset++;
        if (s.querySelector('mjx-container')) out.mjx++;
      } else out.untypeset++;
    }
    return out;
  });
}

test('graph.json says math_output=client and carries the book macros', async () => {
  expect(raw.book.math_output).toBe('client');
  expect(typeof raw.book.macros).toBe('object');
  expect(raw.nodes.some((n) => hasMath(n.statement_html)), 'some statement keeps <span class="math">').toBe(true);
});

test('book.html ships raw TeX and the reader typesets the math in view', async ({ page, request }) => {
  const html = await (await request.get(`${BASE}/data/book.html`)).text();
  expect(html).toContain('class="math');
  expect(html).not.toContain('<mjx-container');
  await page.goto(BASE!);
  await expect(page.locator('section.result').first()).toBeAttached({ timeout: 30_000 });
  // scroll to the first result whose statement has math, so the viewport is guaranteed to contain some
  const id = raw.nodes.find((n) => hasMath(n.statement_html))!.id;
  await page.locator(`section.result[data-node-id="${id}"]`).scrollIntoViewIfNeeded();
  await expect.poll(async () => (await viewportMath(page)).untypeset, { timeout: 15_000, message: 'untypeset math left in view' })
    .toBe(0);
  const m = await viewportMath(page);
  expect(m.typeset).toBeGreaterThan(0);
  expect(m.mjx, 'every typeset span holds an <mjx-container>').toBe(m.typeset);
  expect(m.errors, 'MathJax errors in view').toBe(0);
  await expect(page.locator(`section.result[data-node-id="${id}"] span.math.typeset mjx-container`).first()).toBeVisible();
});

test('notes, popover and pinned statements are typeset on demand', async ({ page }) => {
  const g = new G(raw);
  // a root whose DAG contains another node with math in its statement
  const withMath = new Set(raw.nodes.filter((n) => hasMath(n.statement_html)).map((n) => n.id));
  let root = '', target = '';
  for (const n of raw.nodes) {
    const hit = [...g.ancestors(n.id)].find((a) => withMath.has(a));
    if (hit) { root = n.id; target = hit; break; }
  }
  test.skip(!root, 'no result depends on a result with math in its statement');
  await page.goto(BASE!);
  const header = page.locator(`section.result[data-node-id="${root}"] .result-header`).first();
  await header.scrollIntoViewIfNeeded();
  await header.click();
  const notes = page.getByTestId('notes');
  await expect(notes).toHaveAttribute('data-root', root);
  await expect(notes.locator('span.math:not(.typeset)')).toHaveCount(0, { timeout: 10_000 });
  await page.getByTestId('notes-graph').click();
  await expect(page.getByTestId('dag-ready')).toHaveAttribute('data-root', root, { timeout: 10_000 });
  const node = page.locator(`[data-testid="dag-node"][data-node-id="${target}"]`);
  await showAll(page);
  await expect(node).toBeAttached();
  await page.getByTestId('fit-view').click();
  await node.hover();
  const pop = page.getByTestId('popover');
  await expect(pop).toBeVisible();
  await expect(pop.locator('mjx-container').first()).toBeVisible({ timeout: 10_000 });
  await expect(pop.locator('span.math:not(.typeset)')).toHaveCount(0);
  await node.click();
  const pinned = page.getByTestId('pinned');
  await expect(pinned).toBeVisible();
  await expect(pinned.locator('mjx-container').first()).toBeVisible({ timeout: 10_000 });
  await expect(pinned.locator('span.math:not(.typeset)')).toHaveCount(0);
});
