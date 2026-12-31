// Shared helpers. Everything here goes through the DOM contract (CONTRACT 4 + 8) and
// /data/graph.json; nothing reads app internals except window.__texgraph.lastLayoutMs.
import { expect, type APIRequestContext, type Locator, type Page } from '@playwright/test';

export interface GNode { id: string; type: string; number: string }
export interface GEdge { from: string; to: string; source: 'statement' | 'proof'; count: number }
export interface Graph { book: { name: string }; nodes: GNode[]; edges: GEdge[] }

export class G {
  readonly deps = new Map<string, Set<string>>();
  readonly dependents = new Map<string, Set<string>>();
  constructor(readonly g: Graph) {
    for (const n of g.nodes) { this.deps.set(n.id, new Set()); this.dependents.set(n.id, new Set()); }
    for (const e of g.edges) { this.deps.get(e.to)?.add(e.from); this.dependents.get(e.from)?.add(e.to); }
  }
  private closure(start: string, m: Map<string, Set<string>>): Set<string> {
    const seen = new Set<string>();
    const todo = [start];
    while (todo.length) {
      for (const d of m.get(todo.pop()!) ?? []) if (!seen.has(d)) { seen.add(d); todo.push(d); }
    }
    seen.delete(start);
    return seen;
  }
  ancestors(id: string) { return this.closure(id, this.deps); }
  descendants(id: string) { return this.closure(id, this.dependents); }
  private memo = new Map<string, number>();
  /** nodes on the longest dependency path ending at id (cycle-safe, memoized) */
  depth(id: string, stack = new Set<string>()): number {
    const hit = this.memo.get(id);
    if (hit !== undefined) return hit;
    if (stack.has(id)) return 0;
    stack.add(id);
    let best = 0;
    for (const d of this.deps.get(id) ?? []) best = Math.max(best, this.depth(d, stack));
    stack.delete(id);
    this.memo.set(id, best + 1);
    return best + 1;
  }
  /** edges with both ends in the set */
  induced(ids: Set<string>) { return this.g.edges.filter((e) => ids.has(e.from) && ids.has(e.to)); }
  /** the node with the deepest dependency chain (ties: largest ancestry) */
  deepest(): string {
    let best = this.g.nodes[0].id;
    for (const n of this.g.nodes) {
      const a = [this.depth(n.id), this.ancestors(n.id).size];
      const b = [this.depth(best), this.ancestors(best).size];
      if (a[0] > b[0] || (a[0] === b[0] && a[1] > b[1])) best = n.id;
    }
    return best;
  }
}

export async function loadGraph(request: APIRequestContext): Promise<G> {
  const r = await request.get('/data/graph.json');
  expect(r.ok(), 'GET /data/graph.json').toBeTruthy();
  return new G((await r.json()) as Graph);
}

export const reader = (page: Page) => page.getByTestId('reader');
export const panel = (page: Page) => page.getByTestId('dag-panel');
export const notes = (page: Page) => page.getByTestId('notes');
export const ready = (page: Page) => page.getByTestId('dag-ready');
export const sectionOf = (page: Page, id: string) => page.locator(`section.result[data-node-id="${id}"]`);
export const headerOf = (page: Page, id: string) => sectionOf(page, id).locator('.result-header').first();
export const dagNode = (page: Page, id: string) => page.locator(`[data-testid="dag-node"][data-node-id="${id}"]`);

export async function gotoBook(page: Page, path = '/') {
  await page.goto(path);
  // generous: a cold Vite dev server optimizes dependencies and reloads on first visit
  await expect(page.locator('section.result').first()).toBeAttached({ timeout: 30_000 });
}

export const scrollTop = (page: Page) => reader(page).evaluate((el) => el.scrollTop);

/** sets the reader's scrollTop and returns the value the browser actually applied */
export async function setScroll(page: Page, top: number): Promise<number> {
  return reader(page).evaluate((el, t) => { el.scrollTop = t; return el.scrollTop; }, top);
}

/** scrolls the reader so the element sits `offset` px below the reader's top edge */
export async function scrollReaderTo(page: Page, target: Locator, offset = 120): Promise<number> {
  const delta = await target.evaluate((el, off) => {
    const r = el.closest('[data-testid="reader"]')!;
    return el.getBoundingClientRect().top - r.getBoundingClientRect().top - off;
  }, offset);
  const now = await scrollTop(page);
  const applied = await setScroll(page, Math.round(now + delta));
  await page.waitForTimeout(100); // let scroll listeners settle
  return applied;
}

/**
 * The reading position the app recorded in the URL hash (`anchor=<id>&off=<px>`): the block at the reader's top, by
 * id / data-node-id or `~<index>` among the book's top-level blocks, and its top minus the reader's top.
 */
export function hashAnchor(url: string): { anchor: string; off: number } | null {
  const h = new URLSearchParams(new URL(url).hash.slice(1));
  const anchor = h.get('anchor');
  return anchor ? { anchor, off: Number(h.get('off') ?? 0) } : null;
}

/** where the anchor block's top sits below the reader's top edge, in px */
export async function anchorOffset(page: Page, anchor: string): Promise<number | null> {
  return reader(page).evaluate((r, id) => {
    const m = /^~(\d+)$/.exec(id);
    const el = m
      ? r.querySelector(':scope .book-root > article')?.children[Number(m[1])]
      : r.querySelector(`[id="${CSS.escape(id)}"]`) ?? r.querySelector(`[data-node-id="${CSS.escape(id)}"]:not(a)`);
    return el ? el.getBoundingClientRect().top - r.getBoundingClientRect().top : null;
  }, anchor);
}

export async function waitRoot(page: Page, id: string, timeout = 5_000) {
  await expect(ready(page)).toHaveAttribute('data-root', id, { timeout });
}

export async function waitNote(page: Page, id: string) {
  await expect(notes(page)).toHaveAttribute('data-root', id);
}

export async function openMenu(page: Page) {
  if (!(await page.getByTestId('theme-toggle').isVisible())) await page.getByTestId('display-menu').click();
}

/** opens the notes on `id` by clicking its header in the reader; returns the reader scrollTop at the click */
export async function openNotes(page: Page, id: string): Promise<number> {
  if (await panel(page).isVisible()) await page.getByTestId('panel-close').click();
  await scrollReaderTo(page, headerOf(page, id));
  const top = await scrollTop(page);
  await headerOf(page, id).click();
  await waitNote(page, id);
  return top;
}

/** opens the graph on `id`: its header in the reader, then "See as graph"; returns the reader scrollTop at the click */
export async function openFromReader(page: Page, id: string, timeout = 5_000): Promise<number> {
  const top = await openNotes(page, id);
  await page.getByTestId('notes-graph').click();
  await expect(panel(page)).toBeVisible();
  await waitRoot(page, id, timeout);
  return top;
}

export async function dagNodeIds(page: Page): Promise<string[]> {
  const ids = await page.getByTestId('dag-node').evaluateAll((els) => els.map((e) => e.getAttribute('data-node-id') ?? ''));
  return ids.sort();
}

export async function expectDagNodes(page: Page, want: Iterable<string>, timeout = 5_000) {
  const sorted = [...want].sort();
  await expect.poll(() => dagNodeIds(page), { timeout }).toEqual(sorted);
}

export async function lastLayoutMs(page: Page): Promise<number | undefined> {
  return page.evaluate(() => (window as unknown as { __texgraph?: { lastLayoutMs?: number } }).__texgraph?.lastLayoutMs);
}

/** true if a real pointer at the node's centre would hit the node (not clipped / covered) */
async function hittable(page: Page, id: string): Promise<boolean> {
  return dagNode(page, id).evaluate((n) => {
    const b = n.getBoundingClientRect();
    const e = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2);
    return !!e && n.contains(e);
  });
}

/**
 * The panel may open zoomed on the root with other nodes outside the visible canvas.
 * Like a user, press the contract's fit-view button if the node cannot be pointed at.
 */
export async function ensureClickable(page: Page, id: string) {
  if (await hittable(page, id)) return;
  await page.getByTestId('fit-view').click();
  await expect.poll(() => hittable(page, id), { message: `${id} pointable after fit-view` }).toBe(true);
}

/** click a DAG node, then the pinned panel's reroot button */
export async function rerootVia(page: Page, id: string) {
  await ensureClickable(page, id);
  await dagNode(page, id).click();
  const pinned = page.getByTestId('pinned');
  await expect(pinned).toBeVisible();
  await pinned.getByTestId('reroot').click();
  await waitRoot(page, id);
}

/** the graph opens on the nearest layers only; this moves the depth slider to the end */
export async function showAll(page: Page) {
  const slider = page.getByTestId('depth-slider');
  if (await slider.isEnabled()) await slider.fill((await slider.getAttribute('max'))!);
}

export async function crumbIds(page: Page): Promise<string[]> {
  return page.getByTestId('crumb').evaluateAll((els) => els.map((e) => e.getAttribute('data-node-id') ?? ''));
}

/** switch deps <-> used-by; the contract fixes only the test id, not the control type */
export async function toggleMode(page: Page) {
  const t = page.getByTestId('mode-toggle');
  const kind = await t.evaluate((el) => `${el.tagName}:${(el as HTMLInputElement).type ?? ''}:${el.querySelectorAll('button').length}`);
  if (kind.startsWith('SELECT')) {
    const value = await t.evaluate((el) => (el as HTMLSelectElement).value);
    await t.selectOption(value === 'deps' ? 'usedby' : 'deps');
  } else if (kind.startsWith('INPUT')) {
    await t.click();
  } else if (!kind.endsWith(':0')) {
    await t.getByRole('button', { name: /used/i }).click();
  } else {
    await t.click();
  }
}

/** first element matching `selector` whose box is fully inside the reader's viewport */
export async function firstVisibleIn(page: Page, selector: string, exclude: string[] = []): Promise<string | null> {
  return reader(page).evaluate((r, [sel, ex]) => {
    const rb = r.getBoundingClientRect();
    for (const el of Array.from(r.querySelectorAll(sel as string))) {
      const b = el.getBoundingClientRect();
      const id = el.getAttribute('data-node-id') ?? el.closest('section.result')?.getAttribute('data-node-id') ?? '';
      if (b.top >= rb.top && b.bottom <= rb.bottom && b.height > 0 && !(ex as string[]).includes(id)) return id;
    }
    return null;
  }, [selector, exclude] as const);
}
