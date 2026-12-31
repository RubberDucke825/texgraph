// Reader behaviour (DECISIONS 16-20, CONTRACT 4/8).
import { expect, test } from '@playwright/test';
import { gotoBook, loadGraph, notes, openMenu, openNotes, reader, scrollReaderTo,
  scrollTop, sectionOf, setScroll, waitNote } from './helpers';

test.beforeEach(async ({ page }) => { await gotoBook(page); });

test('book renders one section.result per node', async ({ page, request }) => {
  const g = await loadGraph(request);
  await expect(page.locator('section.result')).toHaveCount(g.g.nodes.length);
  if (process.env.EXPECT_NODES) expect(g.g.nodes.length).toBe(Number(process.env.EXPECT_NODES));
  for (const n of g.g.nodes.slice(0, 20)) {
    await expect(sectionOf(page, n.id)).toHaveAttribute('data-number', n.number);
  }
});

test('clicking a result header opens its notes and keeps the reader position', async ({ page }) => {
  await expect(notes(page)).toHaveCount(0);
  // the first result header below 3000 px (or half-way down a short book), 120 px under the reader's top
  const max = await reader(page).evaluate((r) => r.scrollHeight - r.clientHeight);
  const start = Math.min(3000, Math.floor(max / 2));
  await setScroll(page, start);
  const id = await reader(page).evaluate((r) => {
    const rt = r.getBoundingClientRect().top;
    const h = Array.from(r.querySelectorAll('section.result')).find((s) => s.getBoundingClientRect().top - rt >= 0);
    return h?.getAttribute('data-node-id') ?? null;
  });
  expect(id, 'a result below scrollTop 3000').toBeTruthy();
  await scrollReaderTo(page, page.locator(`section.result[data-node-id="${id}"] .result-header`).first());
  expect(await scrollTop(page)).toBeGreaterThanOrEqual(Math.min(start, max) - 500);
  // The panel narrows the reader; with the contents sidebar open the text reflows, so scrollTop may change: the
  // clicked header must stay where it was on screen.
  const header = page.locator(`section.result[data-node-id="${id}"] .result-header`).first();
  const onScreen = () => header.evaluate((h) =>
    h.getBoundingClientRect().top - h.closest('[data-testid="reader"]')!.getBoundingClientRect().top);
  const before = await onScreen();
  await header.click();
  await expect(notes(page)).toBeVisible();
  await waitNote(page, id!);
  await expect.poll(async () => Math.abs((await onScreen()) - before)).toBeLessThanOrEqual(1);
});

test('plain click on a cross-ref moves the notes to it and does not scroll', async ({ page, request }) => {
  const g = await loadGraph(request);
  const opener = g.g.nodes[0].id;
  await openNotes(page, opener);
  // a resolved xref that points at a node other than the current root
  const xref = page.locator(`a.xref[data-node-id]:not([data-node-id=""]):not([data-node-id="${opener}"])`).nth(5);
  await scrollReaderTo(page, xref, 300);
  const target = (await xref.getAttribute('data-node-id'))!;
  const before = await scrollTop(page);
  await xref.click();
  await waitNote(page, target);
  await page.waitForTimeout(300);
  expect(await scrollTop(page)).toBe(before);
});

test('Cmd/Ctrl-click on a cross-ref jumps to the target and flashes it', async ({ page }) => {
  // an xref whose target is far away (2000 px, or one screen in a short book), so a jump must scroll
  const max = await reader(page).evaluate((r) => r.scrollHeight - r.clientHeight);
  test.skip(max < 300, 'book is too short to scroll');
  const idx = await reader(page).evaluate((r) => {
    const far = Math.min(2000, r.clientHeight);
    const xs = Array.from(r.querySelectorAll('a.xref[data-node-id]:not([data-node-id=""])'));
    return xs.findIndex((a) => {
      const t = r.querySelector(`section.result[data-node-id="${a.getAttribute('data-node-id')}"]`);
      return t && Math.abs(t.getBoundingClientRect().top - a.getBoundingClientRect().top) > far;
    });
  });
  test.skip(idx < 0, 'no cross-ref whose target is at least a screen away');
  const xref = page.locator('a.xref[data-node-id]:not([data-node-id=""])').nth(idx);
  const target = (await xref.getAttribute('data-node-id'))!;
  await scrollReaderTo(page, xref, 300);
  const before = await scrollTop(page);
  // .flash is transient; record whether it is ever added instead of racing a poll against its timer
  await sectionOf(page, target).evaluate((el) => {
    const w = window as unknown as { __flashSeen: boolean };
    w.__flashSeen = false;
    new MutationObserver(() => { if (el.classList.contains('flash')) w.__flashSeen = true; })
      .observe(el, { attributes: true, attributeFilter: ['class'] });
  });
  await xref.click({ modifiers: ['ControlOrMeta'] });
  await expect.poll(() => scrollTop(page)).not.toBe(before);
  await expect.poll(() => page.evaluate(() => (window as unknown as { __flashSeen: boolean }).__flashSeen),
    { message: 'target section received the .flash class' }).toBe(true);
  // the target ends up inside the reader viewport
  const inView = await sectionOf(page, target).evaluate((el) => {
    const r = el.closest('[data-testid="reader"]')!.getBoundingClientRect();
    const b = el.getBoundingClientRect();
    return b.bottom > r.top && b.top < r.bottom;
  });
  expect(inView).toBe(true);
});

test('global proofs toggle hides every .proof-body and shows them again', async ({ page }) => {
  const bodies = page.locator('.proof-body');
  expect(await bodies.count()).toBeGreaterThan(0);
  await expect(page.locator('.proof-body:visible').first()).toBeVisible();
  await openMenu(page);
  await page.getByTestId('proofs-toggle').click();
  await expect(page.locator('.proof-body:visible')).toHaveCount(0);
  await page.getByTestId('proofs-toggle').click();
  await expect(page.locator('.proof-body:visible').first()).toBeVisible();
});

test('per-proof toggle collapses only that proof', async ({ page }) => {
  const first = page.locator('.proof').first();
  await first.scrollIntoViewIfNeeded();
  const visibleBefore = await page.locator('.proof-body:visible').count();
  await first.getByTestId('proof-toggle').click();
  await expect(first.locator('.proof-body')).toBeHidden();
  await expect(page.locator('.proof-body:visible')).toHaveCount(visibleBefore - 1);
});

test('theme toggle flips data-theme on <html>', async ({ page }) => {
  const html = page.locator('html');
  const before = await html.getAttribute('data-theme');
  await openMenu(page);
  await page.getByTestId('theme-toggle').click();
  await expect(html).toHaveAttribute('data-theme', /^(light|dark)$/);
  const after = await html.getAttribute('data-theme');
  expect(after).not.toBe(before);
  await page.getByTestId('theme-toggle').click();
  await expect(html).toHaveAttribute('data-theme', after === 'dark' ? 'light' : 'dark');
});

// ---- Design hand-off (CONTRACT §10, frontend/design/reader.css)

const pseudo = (el: Element, prop: string) => getComputedStyle(el, '::before').getPropertyValue(prop);

test('proof chevron: aria-expanded, .collapsed and the rotated ::before flip on click', async ({ page }) => {
  const proof = page.locator('.proof').first();
  const toggle = proof.getByTestId('proof-toggle');
  await proof.scrollIntoViewIfNeeded();
  // a chevron, not a text button: no text, an accessible name, drawn by ::before
  expect((await toggle.textContent())?.trim() ?? '').toBe('');
  expect(await toggle.getAttribute('aria-label') ?? await toggle.getAttribute('title')).toBeTruthy();
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  const open = await toggle.evaluate((el) => getComputedStyle(el, '::before').transform);
  expect(await toggle.evaluate((el) => getComputedStyle(el, '::before').content)).not.toBe('none');
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(proof).toHaveClass(/\bcollapsed\b/);
  await expect(proof.locator('.proof-body')).toBeHidden();
  await expect.poll(() => toggle.evaluate((el) => getComputedStyle(el, '::before').transform)).not.toBe(open);
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  await expect(proof).not.toHaveClass(/\bcollapsed\b/);
  await expect(proof.locator('.proof-body')).toBeVisible();
  await expect.poll(() => toggle.evaluate((el) => getComputedStyle(el, '::before').transform)).toBe(open);
});

test('hovering a result header reveals "What it needs"', async ({ page }) => {
  const header = page.locator('section.result .result-header').first();
  await header.scrollIntoViewIfNeeded();
  await page.mouse.move(0, 0);
  expect(await header.evaluate(pseudo, 'content')).toContain('What it needs');
  await expect.poll(() => header.evaluate(pseudo, 'opacity')).toBe('0');
  await header.hover();
  await expect.poll(() => header.evaluate(pseudo, 'opacity')).toBe('1');
  await page.mouse.move(0, 0);
  await expect.poll(() => header.evaluate(pseudo, 'opacity')).toBe('0');
});

test('enumerate labels such as "(i)" are drawn by li::before from data-label', async ({ page }) => {
  const items = page.locator('ol.enum li[data-label]:not([data-label=""])');
  test.skip(await items.count() === 0, 'book has no labelled enumerate items');
  const roman = page.locator('ol.enum li[data-label="(i)"]');
  const li = (await roman.count()) > 0 ? roman.first() : items.first();
  await li.scrollIntoViewIfNeeded();
  const label = (await li.getAttribute('data-label'))!;
  expect(await li.evaluate(pseudo, 'content')).toBe(JSON.stringify(label));
  await expect(li.locator('xpath=..')).toHaveClass(/\benum-labeled\b/);
  // the marker is not duplicated: no native list marker and the label is not also in the item text
  expect(await li.evaluate((el) => getComputedStyle(el.parentElement!).listStyleType)).toBe('none');
  expect((await li.innerText()).trimStart().startsWith(label)).toBe(false);
});

test('hovering a cross-reference shows the target statement', async ({ page }) => {
  const link = reader(page).locator('a.xref[data-node-id]:not([data-node-id=""]):not(.xref-unresolved)').first();
  await link.scrollIntoViewIfNeeded();
  const pop = page.getByTestId('popover');
  await expect(pop).toHaveCount(0);
  await link.hover();
  await expect(pop).toBeVisible();
  expect(((await pop.innerText()) ?? '').trim().length).toBeGreaterThan(10);
  // The popover names the target result.
  const id = (await link.getAttribute('data-node-id'))!;
  const g = await loadGraph(page.request);
  const n = g.g.nodes.find((x) => x.id === id)!;
  await expect(pop.locator('.dag-popover-label')).toContainText(n.number);
  await page.mouse.move(1, 1);
  await expect(pop).toBeHidden();
});
