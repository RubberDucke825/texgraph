// Library mode (CONTRACT §10): /api/books, the /library page, Open -> /book/<name>/, empty state.
// Needs `texgraph serve` (the Vite mock has no /api/books, so these tests skip there).
// The empty-state test needs a second server with an empty cache: EMPTY_LIBRARY_BASE_URL.
import { expect, test, type APIRequestContext } from '@playwright/test';

interface Book {
  name: string;
  path: string;
  title: string;
  parsed_at: string | number;
  counts: { nodes: number; edges: number; unresolved: number };
  url: string;
}

const EMPTY = process.env.EMPTY_LIBRARY_BASE_URL;

async function getBooks(request: APIRequestContext, base = ''): Promise<Book[] | null> {
  const r = await request.get(`${base}/api/books`);
  if (!r.ok() || !(r.headers()['content-type'] ?? '').includes('json')) return null;
  return (await r.json()) as Book[];
}

test('GET /api/books returns the cached books with the contract fields', async ({ request }) => {
  const books = await getBooks(request);
  test.skip(books === null, 'no /api/books (not served by texgraph)');
  expect(Array.isArray(books)).toBe(true);
  for (const b of books!) {
    expect(typeof b.name, JSON.stringify(b)).toBe('string');
    expect(typeof b.path).toBe('string');
    expect(typeof b.title).toBe('string');
    expect(['string', 'number']).toContain(typeof b.parsed_at);
    for (const k of ['nodes', 'edges', 'unresolved'] as const) {
      expect(Number.isInteger(b.counts[k]) && b.counts[k] >= 0, `${b.name}.counts.${k}`).toBe(true);
    }
    expect(b.url).toBe(`book/${encodeURIComponent(b.name)}/`); // relative to the site root (static exports)
  }
  expect(new Set(books!.map((b) => b.name)).size, 'book names are unique').toBe(books!.length);
});

test('/library renders one row per cached book', async ({ page, request }) => {
  const books = await getBooks(request);
  test.skip(books === null, 'no /api/books (not served by texgraph)');
  test.skip(books!.length === 0, 'no cached books');
  await page.goto('/library');
  await expect(page.getByTestId('library')).toBeVisible();
  await expect(page.getByTestId('book-row')).toHaveCount(books!.length);
  for (const b of books!) {
    const row = page.locator(`[data-testid="book-row"][data-book="${b.name}"]`);
    await expect(row).toBeVisible();
    await expect(row).toContainText(b.title || b.name);
    await expect(row.getByRole('link', { name: 'Open' })).toHaveAttribute('href', b.url);
  }
  await expect(page.locator('.library-empty')).toHaveCount(0);
});

test('Open goes to /book/<name>/ and the reader loads that book from /book/<name>/data', async ({ page, request }) => {
  const books = await getBooks(request);
  test.skip(books === null, 'no /api/books (not served by texgraph)');
  test.skip(books!.length === 0, 'no cached books');
  const b = books![0];
  await page.goto('/library');
  const graphReq = page.waitForRequest((r) => new URL(r.url()).pathname === `/${b.url}data/graph.json`);
  await page.locator(`[data-testid="book-row"][data-book="${b.name}"]`).getByRole('link', { name: 'Open' }).click();
  await expect(page).toHaveURL((u) => u.pathname === `/${b.url}`);
  await graphReq; // dataBase() picked the per-book prefix
  await expect(page.locator('section.result').first()).toBeAttached({ timeout: 30_000 });
  await expect(page.locator('section.result')).toHaveCount(b.counts.nodes);
  // the book's own graph, not the single-book /data one
  const g = await (await request.get(`${b.url}data/graph.json`)).json();
  expect(g.book.name).toBe(b.name);
});

test('a book page reloads in place under /book/<name>/ (SPA fallback)', async ({ page, request }) => {
  const books = await getBooks(request);
  test.skip(books === null || books.length === 0, 'no cached books');
  const b = books![0];
  const g = await (await request.get(`${b.url}data/graph.json`)).json();
  const id: string = g.nodes[0].id;
  await page.goto(`${b.url}#${encodeURIComponent(id)}`);
  await expect(page.locator(`section.result[data-node-id="${id}"]`)).toBeAttached({ timeout: 30_000 });
  await page.reload();
  await expect(page.locator(`section.result[data-node-id="${id}"]`)).toBeAttached({ timeout: 30_000 });
});

test.describe('empty library', () => {
  test.skip(!EMPTY, 'EMPTY_LIBRARY_BASE_URL not set (a `texgraph serve` with no cached books)');

  test('/api/books is an empty array', async ({ request }) => {
    expect(await getBooks(request, EMPTY)).toEqual([]);
  });

  for (const path of ['/', '/library']) {
    test(`${path} shows the empty state`, async ({ page }) => {
      await page.goto(`${EMPTY}${path}`);
      const empty = page.locator('.library-empty');
      await expect(empty).toBeVisible({ timeout: 15_000 });
      await expect(empty).toContainText('No books yet');
      await expect(empty).toContainText('texgraph serve');
      await expect(page.getByTestId('book-row')).toHaveCount(0);
    });
  }
});
