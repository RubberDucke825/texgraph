// Client-side MathJax for books parsed with `--math client` (CONTRACT §10). See README.md in this folder.
import { dataBase, pageDir } from '../data/loadGraph'
import { useSession } from '../state/session'
import type { GraphIndex } from '../data/loadGraph'
import type { Engine, Macros } from './engine'

const UNTYPESET = 'span.math:not(.typeset):not(.math-error)'

let engine: Promise<Engine> | null = null

/**
 * MathJax fonts are bundled (public/mathjax-fonts) and served next to index.html, so they sit in the page directory.
 * A prerendered (chtml) book ships the same woff files in data/fonts for its mathjax.css: use those, so the duplicate
 * @font-face rules of the two stylesheets point at the same URLs and nothing is downloaded twice.
 */
function fontURL(): string {
  const prerendered = useSession.getState().graph?.raw.book.math_output === 'chtml'
  const dir = prerendered ? `${dataBase()}/fonts` : `${pageDir()}mathjax-fonts`
  return new URL(dir, document.baseURI).href.replace(/\/$/, '')
}

/**
 * Load MathJax (once, lazily, from its own chunk). `macros` defaults to the current book's `book.macros`; only the
 * first call's macros are used, so callers normally omit the argument.
 */
export function ensureMathJax(macros?: Macros): Promise<void> {
  if (!engine) {
    const m = macros ?? useSession.getState().graph?.raw.book.macros ?? {}
    // mathjax-full's components/version.js falls back to eval('require') (Node only) unless this global exists.
    const g = globalThis as { PACKAGE_VERSION?: string }
    g.PACKAGE_VERSION ??= '3.2.1'
    engine = import('./engine').then((mod) => mod.createEngine(m, fontURL()))
    engine.catch(() => { engine = null }) // allow a retry if the chunk failed to load
  }
  return engine.then(() => undefined)
}

/**
 * True when math under `root` must be typeset in the browser. `fragments`: root holds graph.json HTML (popover, pinned
 * pane, DAG node names), which books with `book.fragments_math === 'client'` ship as TeX even when the book itself
 * is prerendered.
 */
export function needsClientMath(graph: GraphIndex | null, root: ParentNode, fragments = false): boolean {
  const mode = graph?.raw.book.math_output
  if (mode === 'client') return true
  if (fragments && graph?.raw.book.fragments_math === 'client') return true
  if (mode === 'none') return false
  return root.querySelector(UNTYPESET) !== null
}

/**
 * Typeset every untypeset `span.math` under `root` (inclusive). Each span keeps its place and gets the
 * `<mjx-container>` as its only child plus the class `typeset`; a span MathJax cannot handle gets `math-error`
 * and keeps its TeX. Safe to call repeatedly (already typeset spans are skipped).
 */
export async function typesetMath(root: Element): Promise<void> {
  const spans = collect(root)
  if (!spans.length) return
  await ensureMathJax()
  const e = await engine!
  for (const s of spans) typesetSpan(e, s)
  e.flushCss()
}

export interface TypesetVisibleOptions {
  /** Called once per block after its math was typeset (batched per frame), e.g. to re-measure wide formulas. */
  onTypeset?(blocks: Element[]): void
}

/**
 * Lazy typesetting for the reader: blocks (top-level children of the book article) that contain math are typeset
 * when they come within ~1 screen of the viewport, the visible ones first; once the reader has been idle for a while
 * the rest of the book is typeset in the background in document order, in small idle-time slices.
 * Returns a function that stops everything. Display equations without a span.math wrapper (as `--math none`
 * writes them) are wrapped first.
 */
export function typesetVisible(reader: HTMLElement, opts: TypesetVisibleOptions = {}): () => void {
  wrapRawEquations(reader)
  const container = reader.querySelector('article') ?? reader
  const blocks: Element[] = []
  const seen = new Set<Element>()
  for (const span of reader.querySelectorAll(UNTYPESET)) {
    let b: Element = span
    while (b.parentElement && b.parentElement !== container && container.contains(b.parentElement)) b = b.parentElement
    if (!seen.has(b)) { seen.add(b); blocks.push(b) }
  }
  if (!blocks.length) return () => {}

  let stopped = false
  const visible: Element[] = []
  const done = new Set<Element>()
  let pending: Element[] = []
  let flushRaf = 0
  let workTimer = 0
  let bgDelay = 0
  let idleId = 0
  let bgIndex = 0

  const report = (b: Element) => {
    pending.push(b)
    if (flushRaf) return
    flushRaf = requestAnimationFrame(() => { flushRaf = 0; const p = pending; pending = []; opts.onTypeset?.(p) })
  }

  const doBlock = (e: Engine, b: Element) => {
    if (done.has(b)) return
    done.add(b)
    io.unobserve(b)
    for (const s of collect(b)) typesetSpan(e, s)
    report(b)
  }

  // Visible blocks: as many as fit in ~12 ms per task, then yield so scrolling stays smooth.
  const work = async () => {
    workTimer = 0
    await ensureMathJax()
    const e = await engine!
    if (stopped) return
    const t0 = performance.now()
    while (visible.length && performance.now() - t0 < 12) doBlock(e, visible.shift()!)
    e.flushCss()
    if (visible.length) workTimer = window.setTimeout(work, 0)
    else scheduleBackground()
  }

  const background = (deadline?: IdleDeadline) => {
    idleId = 0
    if (stopped || visible.length) return
    ensureMathJax().then(() => engine!).then((e) => {
      if (stopped || visible.length) return
      const t0 = performance.now()
      const budget = () => (deadline ? deadline.timeRemaining() > 2 : performance.now() - t0 < 8)
      while (bgIndex < blocks.length && budget()) doBlock(e, blocks[bgIndex++])
      e.flushCss()
      if (bgIndex < blocks.length) idleId = idle(background)
    })
  }
  const scheduleBackground = () => {
    clearTimeout(bgDelay)
    clearIdle(idleId)
    bgDelay = window.setTimeout(() => { idleId = idle(background) }, 1500)
  }

  const io = new IntersectionObserver((entries) => {
    let added = false
    for (const en of entries) if (en.isIntersecting && !done.has(en.target)) { visible.push(en.target); added = true }
    if (!added) return
    visible.sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1))
    if (!workTimer) workTimer = window.setTimeout(work, 0)
  }, { root: reader, rootMargin: '100% 0px' })
  for (const b of blocks) io.observe(b)
  scheduleBackground()

  return () => {
    stopped = true
    io.disconnect()
    clearTimeout(workTimer)
    clearTimeout(bgDelay)
    clearIdle(idleId)
    cancelAnimationFrame(flushRaf)
  }
}

// ---------- helpers ----------

function collect(root: Element): HTMLElement[] {
  const list = Array.from(root.querySelectorAll<HTMLElement>(UNTYPESET))
  if (root.matches(UNTYPESET)) list.unshift(root as HTMLElement)
  return list
}

/** `--math none` leaves display math as bare text in div.equation: give it the same span.math wrapper. */
function wrapRawEquations(root: Element) {
  for (const eq of root.querySelectorAll('.equation')) {
    if (eq.querySelector('mjx-container, span.math')) continue
    const parts = Array.from(eq.childNodes).filter((n) => !(n instanceof Element && n.classList.contains('eqno')))
    if (!parts.some((n) => n.textContent?.trim())) continue
    const span = document.createElement('span')
    span.className = 'math'
    eq.insertBefore(span, parts[0])
    span.append(...parts)
  }
}

function parseTex(span: HTMLElement): { tex: string; display: boolean } {
  const src = (span.textContent ?? '').trim()
  const pairs: [string, string, boolean][] = [['\\(', '\\)', false], ['\\[', '\\]', true], ['$$', '$$', true], ['$', '$', false]]
  for (const [open, close, display] of pairs) {
    if (src.length >= open.length + close.length && src.startsWith(open) && src.endsWith(close)) {
      return { tex: src.slice(open.length, src.length - close.length), display }
    }
  }
  return { tex: src, display: span.closest('.equation') !== null }
}

function typesetSpan(e: Engine, span: HTMLElement) {
  // Overlapping calls (StrictMode, hover re-runs, typesetVisible + typesetMath) may hand us a span that another call
  // typeset meanwhile; its textContent is "" by then, so converting it again would blank the math.
  if (!span.isConnected || span.classList.contains('typeset') || span.classList.contains('math-error')) return
  const { tex, display } = parseTex(span)
  try {
    const node = e.convert(tex, display)
    span.dataset.tex = tex
    span.replaceChildren(node)
    span.classList.add('typeset')
  } catch (err) {
    span.classList.add('math-error')
    span.title = String(err instanceof Error ? err.message : err)
  }
}

const hasIdle = typeof window !== 'undefined' && 'requestIdleCallback' in window
function idle(cb: (d?: IdleDeadline) => void): number {
  return hasIdle ? window.requestIdleCallback(cb, { timeout: 2000 }) : window.setTimeout(() => cb(), 50)
}
function clearIdle(id: number) {
  if (!id) return
  if (hasIdle) window.cancelIdleCallback(id)
  else clearTimeout(id)
}
