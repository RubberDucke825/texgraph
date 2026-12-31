import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Popover, type PopoverTarget } from '../dag/Popover'
import { dataBase } from '../data/loadGraph'
import { needsClientMath, typesetVisible } from '../math/typeset'
import { useSession, type ReadingAnchor, type Spot } from '../state/session'
import { Return } from './Return'

const FLASH_MS = 1500
const PICKED_ROOM = 120
const PICKED_TOP = 16
const HOVER_SHOW_MS = 300   // pointer rest on a cross-reference before its statement appears
const HOVER_HIDE_MS = 150   // grace period to move the pointer from the link into the popover
const XLINK = 'http://www.w3.org/1999/xlink'

interface Props {
  html: string
  proofsCollapsed: boolean
  /** Called with the mounted book (after first paint) and with null on unmount. Must be a stable function. */
  onReady?(api: ReaderApi | null): void
}

/** What the reader exposes to its neighbours (the table of contents). */
export interface ReaderApi {
  scroller: HTMLElement
  root: HTMLElement
  /** Scroll the element with this id to `offset` px below the reader's top, re-applied until the layout settles. */
  scrollToTop(id: string, offset: number): void
}

/**
 * The book. book.html is written into the DOM once per `html` value (imperatively, never by React
 * reconciliation); everything afterwards is classes toggled on existing elements plus event delegation.
 */
export const Reader = memo(function Reader({ html, proofsCollapsed, onReady }: Props) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const rootRef = useRef<HTMLDivElement>(null)
  const restoreNonce = useRef<number | null>(null)
  const proofsRef = useRef(proofsCollapsed)
  const settleRef = useRef<(() => void) | null>(null)
  const mountedHtml = useRef<string | null>(null)

  // Mount the fragment, inject proof toggles, then apply store state that arrived before mount.
  useLayoutEffect(() => {
    const root = rootRef.current!
    // Write the DOM once per html value: StrictMode re-runs this effect in dev, and replacing the book a second
    // time would detach every element (and its typeset math) that anything already holds on to.
    if (mountedHtml.current !== html) {
      mountedHtml.current = html
      mountBook(root, html)
    }
    setAllProofs(root, proofsRef.current)
    const s = useSession.getState()
    markSelected(root, null, s.selectedId)
    // Initial / URL-hash restore. Mid-exploration (node != origin) the store sets no scrollRestore, but
    // originScrollTop / originAnchor are still the reading position, so restore that.
    const top = s.scrollRestore?.top ?? s.originScrollTop
    const anchor = s.scrollRestore ? s.scrollRestore.anchor : s.originAnchor
    if (s.scrollRestore) restoreNonce.current = s.scrollRestore.nonce
    if (top != null) settleRef.current = settleScroll(scrollRef.current!, root, top, anchor)
    // Off-screen blocks are not laid out (content-visibility, reader.css): measuring them would lay out the whole
    // book. Wide formulas are marked per block as blocks start rendering; without browser support, all at once.
    const stopTracking = trackRendered(root, (b) => markScrollable(root, b))
    if (!stopTracking) markScrollable(root)
    // --math client: typeset lazily, viewport first; re-measure wide formulas in the blocks that changed.
    const stopMath = needsClientMath(s.graph, root)
      ? typesetVisible(scrollRef.current!, {
          onTypeset: (blocks) => { for (const b of blocks) if (isRendered(root, b)) markScrollable(root, b) },
        })
      : null
    return () => { settleRef.current?.(); stopMath?.(); stopTracking?.() }
  }, [html])

  // Hand the mounted book to neighbours. A passive effect, so a consumer's render never delays the first paint.
  useEffect(() => {
    if (!onReady) return
    const scroller = scrollRef.current!
    const root = rootRef.current!
    onReady({
      scroller,
      root,
      scrollToTop: (id, offset) => scrollToTop(root, id, offset, settleRef),
    })
    return () => onReady(null)
  }, [html, onReady])

  // Width changes (contents sidebar, DAG panel, divider, window) reflow the text: keep the text that was under the
  // reader's top in place. The position is the block clicked last (opening the panel keeps the clicked header still), else
  // the block at the top, as of the last scroll; once the width has changed it is too late to measure.
  useEffect(() => {
    const scroller = scrollRef.current!
    const root = rootRef.current!
    let width = scroller.clientWidth
    let height = scroller.clientHeight
    let kept: ReadingAnchor | null = null
    let recordRaf = 0
    let putRaf = 0
    let frames = 0 // > 0 while putting the position back (those scrolls are ours: not recorded)
    const record = () => { recordRaf = 0; kept = readingAnchor(scroller, root, true); forgetReached(scroller, root) }
    const onScroll = () => { if (!recordRaf && frames <= 0) recordRaf = requestAnimationFrame(record) }
    const onPick = (e: Event) => {
      cancelAnimationFrame(recordRaf)
      recordRaf = 0
      kept = clickedAnchor(scroller, root, e.target) ?? kept
    }
    // Reflow is synchronous and off-screen blocks keep their remembered sizes, so a few frames are enough (a long
    // settle loop here would fight later programmatic scrolls).
    const put = () => {
      putRaf = 0
      const el = kept && anchorElement(root, kept.id)
      if (el && kept) {
        const delta = el.getBoundingClientRect().top - scroller.getBoundingClientRect().top - kept.off
        if (Math.abs(delta) >= 0.5) scroller.scrollTop += delta
      }
      if (--frames > 0) putRaf = requestAnimationFrame(put)
    }
    const ro = new ResizeObserver(() => {
      const selected = clickedAnchor(scroller, root, root.querySelector('.result.is-selected'))
      const covered = [kept, selected].find((a) => a && a.off < height && a.off > scroller.clientHeight - PICKED_ROOM)
      height = scroller.clientHeight
      if (scroller.clientWidth === width && !covered) return
      width = scroller.clientWidth
      if (covered) kept = { ...covered, off: PICKED_TOP }
      cancelAnimationFrame(putRaf)
      frames = 3
      put()
    })
    scroller.addEventListener('scroll', onScroll, { passive: true })
    scroller.addEventListener('click', onPick, true) // before the click opens the panel
    scroller.addEventListener('keydown', onPick, true)
    ro.observe(scroller)
    return () => {
      cancelAnimationFrame(recordRaf)
      cancelAnimationFrame(putRaf)
      ro.disconnect()
      scroller.removeEventListener('scroll', onScroll)
      scroller.removeEventListener('click', onPick, true)
      scroller.removeEventListener('keydown', onPick, true)
    }
  }, [])

  // Wide displays: mark the ones that overflow (fade + scrollbar) and track whether they are scrolled to the end.
  useEffect(() => {
    const scroller = scrollRef.current!
    const root = rootRef.current!
    let raf = 0
    const remark = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => remarkRendered(root)) }
    const ro = new ResizeObserver(remark)
    ro.observe(scroller)
    document.fonts?.ready.then(remark)
    const onScroll = (e: Event) => {
      const el = e.target as Element
      if (el !== scroller && el instanceof HTMLElement && el.classList.contains('is-scrollable')) markEnd(el)
    }
    scroller.addEventListener('scroll', onScroll, true) // capture: scroll does not bubble
    return () => { ro.disconnect(); cancelAnimationFrame(raf); scroller.removeEventListener('scroll', onScroll, true) }
  }, [])

  // Global "collapse all proofs" (also overrides per-proof toggles).
  useLayoutEffect(() => {
    if (proofsRef.current === proofsCollapsed) return
    proofsRef.current = proofsCollapsed
    setAllProofs(rootRef.current!, proofsCollapsed)
  }, [proofsCollapsed])

  useEffect(() => {
    const locate = (id: string | null): Spot => {
      const scroller = scrollRef.current!
      const root = rootRef.current!
      const el = id ? blockFor(root, id) : null
      if (!id || !el) return { top: scroller.scrollTop, anchor: readingAnchor(scroller, root, true) }
      const off = topIn(scroller, el)
      return { top: scroller.scrollTop, anchor: { id, off: startsInView(scroller, el) ? off : PICKED_TOP } }
    }
    useSession.setState({ locate })
    return () => useSession.setState({ locate: null })
  }, [])

  // Store → DOM: jump requests, exact scroll restore, selection outline.
  useEffect(() => {
    return useSession.subscribe((s, prev) => {
      const root = rootRef.current
      const scroller = scrollRef.current
      if (!root || !scroller) return
      if (s.jumpRequest && s.jumpRequest !== prev.jumpRequest) jump(root, s.jumpRequest.id, settleRef)
      if (s.scrollRestore && s.scrollRestore !== prev.scrollRestore && s.scrollRestore.nonce !== restoreNonce.current) {
        restoreNonce.current = s.scrollRestore.nonce
        settleRef.current?.()
        settleRef.current = settleScroll(scroller, root, s.scrollRestore.top, s.scrollRestore.anchor)
      }
      if (s.selectedId !== prev.selectedId) markSelected(root, prev.selectedId, s.selectedId)
      if (s.places !== prev.places) requestAnimationFrame(() => forgetReached(scroller, root))
    })
  }, [])

  // Pointer rest (or keyboard focus) on a cross-reference to a result shows that result's statement in the DAG's
  // popover, under the link. Hidden on leave, scroll, click (the click re-roots the DAG) and Escape; it stays while
  // the pointer is over the popover itself.
  const graph = useSession((s) => s.graph)
  const [hover, setHover] = useState<PopoverTarget | null>(null)
  const showT = useRef(0)
  const hideT = useRef(0)
  const hideNow = useCallback(() => { clearTimeout(showT.current); clearTimeout(hideT.current); setHover(null) }, [])
  const keepOpen = useCallback(() => clearTimeout(hideT.current), [])
  useEffect(() => {
    const scroller = scrollRef.current!
    const root = rootRef.current!
    const linkOf = (t: EventTarget | null): HTMLElement | null => {
      const a = t instanceof Element ? t.closest<HTMLElement>('a.xref[data-node-id]') : null
      return a && root.contains(a) && a.dataset.nodeId && !a.classList.contains('xref-unresolved') ? a : null
    }
    const leavesLink = (a: HTMLElement, e: MouseEvent | FocusEvent) =>
      !(e.relatedTarget instanceof Node && a.contains(e.relatedTarget))
    const show = (a: HTMLElement, delay: number) => {
      clearTimeout(showT.current)
      clearTimeout(hideT.current)
      const id = a.dataset.nodeId!
      showT.current = window.setTimeout(() => setHover({ id, rect: a.getBoundingClientRect() }), delay)
    }
    const onOver = (e: MouseEvent) => { const a = linkOf(e.target); if (a && leavesLink(a, e)) show(a, HOVER_SHOW_MS) }
    const onOut = (e: MouseEvent) => {
      const a = linkOf(e.target)
      if (!a || !leavesLink(a, e)) return
      clearTimeout(showT.current)
      hideT.current = window.setTimeout(() => setHover(null), HOVER_HIDE_MS)
    }
    const onFocusIn = (e: FocusEvent) => { const a = linkOf(e.target); if (a) show(a, 0) }
    const onFocusOut = (e: FocusEvent) => { if (linkOf(e.target)) hideNow() }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') hideNow() }
    scroller.addEventListener('mouseover', onOver)
    scroller.addEventListener('mouseout', onOut)
    scroller.addEventListener('focusin', onFocusIn)
    scroller.addEventListener('focusout', onFocusOut)
    scroller.addEventListener('scroll', hideNow, { passive: true })
    scroller.addEventListener('click', hideNow)
    window.addEventListener('keydown', onKey)
    return () => {
      hideNow()
      scroller.removeEventListener('mouseover', onOver)
      scroller.removeEventListener('mouseout', onOut)
      scroller.removeEventListener('focusin', onFocusIn)
      scroller.removeEventListener('focusout', onFocusOut)
      scroller.removeEventListener('scroll', hideNow)
      scroller.removeEventListener('click', hideNow)
      window.removeEventListener('keydown', onKey)
    }
  }, [hideNow])

  // Reader → store: clicks, delegated on the scroll container.
  useEffect(() => {
    const scroller = scrollRef.current!
    const root = rootRef.current!

    const onClick = (e: MouseEvent) => {
      if (e.button !== 0 && e.button !== 1) return
      const target = e.target as Element | null
      if (!target || !root.contains(target)) return

      const toggle = target.closest<HTMLElement>('.proof-toggle')
      if (toggle) {
        if (e.button !== 0) return
        const proof = toggle.closest<HTMLElement>('.proof')!
        setProof(proof, !proof.classList.contains('collapsed'))
        return
      }

      const link = target.closest('a')
      if (link && root.contains(link)) {
        handleLink(e, link, root, scroller)
        return
      }

      if (e.button !== 0) return
      const header = target.closest('.result-header')
      if (header) {
        const sel = window.getSelection()
        if (sel && !sel.isCollapsed && header.contains(sel.anchorNode)) return // user is selecting text
        const id = header.closest<HTMLElement>('.result')?.dataset.nodeId
        if (id) useSession.getState().openFromReader(id, scroller.scrollTop, readingAnchor(scroller, root))
      }
    }
    // Middle click arrives as auxclick; stop the browser from opening "#id" in a new tab.
    const onAux = (e: MouseEvent) => { if (e.button === 1) onClick(e) }
    // Enter / Space on a focused result header = click.
    const onKey = (e: KeyboardEvent) => {
      if ((e.key !== 'Enter' && e.key !== ' ') || e.repeat) return
      const header = e.target instanceof HTMLElement && e.target.matches('.result > .result-header') ? e.target : null
      const id = header?.closest<HTMLElement>('.result')?.dataset.nodeId
      if (!id || !root.contains(header)) return
      e.preventDefault()
      useSession.getState().openFromReader(id, scroller.scrollTop, readingAnchor(scroller, root))
    }
    // Headers are tabIndex=0 for the keyboard, but a mouse press must not focus them: focusing a partly visible
    // header scrolls it into view, and a focused header becomes Chrome's scroll anchor while the panel reflows
    // the reader. Either moves scrollTop away from the position the click records. Not focusable during the press.
    const onDown = (e: MouseEvent) => {
      const header = e.target instanceof Element ? e.target.closest<HTMLElement>('.result > .result-header') : null
      if (!header || !root.contains(header)) return
      header.removeAttribute('tabindex')
      window.setTimeout(() => { header.tabIndex = 0 })
    }
    scroller.addEventListener('mousedown', onDown, true)
    scroller.addEventListener('click', onClick)
    scroller.addEventListener('auxclick', onAux)
    scroller.addEventListener('keydown', onKey)
    return () => {
      scroller.removeEventListener('mousedown', onDown, true)
      scroller.removeEventListener('click', onClick)
      scroller.removeEventListener('auxclick', onAux)
      scroller.removeEventListener('keydown', onKey)
    }
  }, [])

  return (
    <>
      <div className="reader" data-testid="reader" ref={scrollRef}>
        <div className="book-root" ref={rootRef} />
        <Return />
      </div>
      {hover && graph ? (
        <Popover graph={graph} target={hover} placement="below" onEnter={keepOpen} onLeave={hideNow} />
      ) : null}
    </>
  )
})

/** book.html → DOM, plus the proof toggles, keyboard-reachable headers and list labels the reader adds. */
function mountBook(root: HTMLElement, html: string) {
  root.innerHTML = rebaseData(html)
  for (const header of root.querySelectorAll<HTMLElement>('.proof > .proof-header')) {
    const btn = document.createElement('button')
    btn.type = 'button'
    btn.className = 'proof-toggle'
    btn.dataset.testid = 'proof-toggle'
    header.prepend(btn) // absolutely positioned on the proof rule by reader.css
  }
  // The header is the click target (reader.css styles :focus-visible): make it reachable by keyboard.
  for (const header of root.querySelectorAll<HTMLElement>('.result > .result-header')) {
    header.tabIndex = 0
    header.setAttribute('role', 'button')
    header.setAttribute('aria-label', `${header.textContent?.trim() ?? ''}: see dependencies`)
  }
  expandEnumLabels(root)
  scaleFigureLabels(root)
}

/**
 * LaTeX picture labels: 11pt (matches the source's \SetFigFont with MathJax's wider math) in a picture `--w` pt wide.
 * Size them as that fraction of the figure's rendered width (cqw), so they shrink with the drawing.
 */
function scaleFigureLabels(root: HTMLElement) {
  for (const fig of root.querySelectorAll<HTMLElement>('.xfig')) {
    const w = parseFloat(fig.style.getPropertyValue('--w'))
    if (w > 0) fig.style.setProperty('--xfig-fs', `${(1100 / w).toFixed(3)}cqw`)
  }
}

/** The book's top-level blocks: the unit of content-visibility (reader.css) and of reading anchors. */
function blocksOf(root: HTMLElement): HTMLCollection {
  return (root.querySelector(':scope > article') ?? root).children
}

/** The block under the reader's top edge, as a ReadingAnchor (null for an empty book). */
function readingAnchor(scroller: HTMLElement, root: HTMLElement, exact = false): ReadingAnchor | null {
  const blocks = blocksOf(root)
  if (!blocks.length) return null
  const viewTop = scroller.getBoundingClientRect().top
  // First block whose bottom is below the reader's top (blocks are in document order, so binary search).
  let lo = 0, hi = blocks.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (blocks[mid].getBoundingClientRect().bottom > viewTop) hi = mid
    else lo = mid + 1
  }
  const b = blocks[lo] as HTMLElement
  const id = b.id || b.dataset.nodeId || `~${lo}`
  const off = b.getBoundingClientRect().top - viewTop
  return { id, off: exact ? off : Math.round(off) }
}

/** The top-level block containing `target`, as an exact ReadingAnchor (null outside the book). */
function clickedAnchor(scroller: HTMLElement, root: HTMLElement, target: EventTarget | null): ReadingAnchor | null {
  const container = root.querySelector(':scope > article') ?? root
  let b = target instanceof Element ? target : null
  while (b && b.parentElement !== container) b = b.parentElement
  if (!(b instanceof HTMLElement)) return null
  const id = b.id || b.dataset.nodeId || `~${Array.prototype.indexOf.call(container.children, b)}`
  return { id, off: b.getBoundingClientRect().top - scroller.getBoundingClientRect().top }
}

const topIn = (scroller: HTMLElement, el: HTMLElement) => el.getBoundingClientRect().top - scroller.getBoundingClientRect().top

const startsInView = (scroller: HTMLElement, el: HTMLElement) => {
  const top = topIn(scroller, el)
  return top >= 0 && top < scroller.clientHeight - PICKED_ROOM
}

function forgetReached(scroller: HTMLElement, root: HTMLElement) {
  const { places, forgetPlaces } = useSession.getState()
  const last = places[places.length - 1]
  if (!last?.anchor || last.map || last.session.graphOpen) return
  const el = anchorElement(root, last.anchor.id)
  const moved = el ? Math.abs(topIn(scroller, el) - last.anchor.off) : 0
  if (!el || startsInView(scroller, el) || moved < scroller.clientHeight / 2) forgetPlaces(places.length - 1)
}

function anchorElement(root: HTMLElement, id: string): HTMLElement | null {
  const m = /^~(\d+)$/.exec(id)
  if (m) return (blocksOf(root)[Number(m[1])] as HTMLElement | undefined) ?? null
  return blockFor(root, id)
}

/**
 * Put the reading position back: the anchor block `off` px below the reader's top when there is an anchor, else
 * scrollTop = `top` (legacy hashes). Re-applied every frame while the book is still settling (see settle()), because
 * off-screen blocks have estimated heights that change as they render, as do web fonts, MathJax CSS and images.
 */
function settleScroll(
  scroller: HTMLElement, root: HTMLElement, top: number, anchor?: ReadingAnchor | null,
): () => void {
  const el = anchor ? anchorElement(root, anchor.id) : null
  return settle(scroller, () => {
    if (!el || !anchor) {
      if (scroller.scrollTop !== top) scroller.scrollTop = top
      return
    }
    const delta = el.getBoundingClientRect().top - scroller.getBoundingClientRect().top - anchor.off
    if (Math.abs(delta) >= 0.5) scroller.scrollTop += delta
  })
}

/**
 * Call `apply` now and on every frame until the book's layout has settled: scrollHeight stable for ~250 ms after
 * document.fonts.ready, at most 3 s. Any user scroll input cancels it. Returns a cancel function.
 */
function settle(scroller: HTMLElement, apply: () => void): () => void {
  const MAX_MS = 3000
  const STABLE_FRAMES = 15
  const start = performance.now()
  let fontsReady = !document.fonts
  let lastHeight = -1
  let stable = 0
  let raf = 0
  let done = false
  const stop = () => {
    if (done) return
    done = true
    cancelAnimationFrame(raf)
    for (const ev of USER_SCROLL_EVENTS) scroller.removeEventListener(ev, stop)
    window.removeEventListener('keydown', stop)
  }
  const tick = () => {
    if (done) return
    const h = scroller.scrollHeight
    stable = h === lastHeight ? stable + 1 : 0
    lastHeight = h
    apply()
    if ((fontsReady && stable >= STABLE_FRAMES) || performance.now() - start > MAX_MS) { stop(); return }
    raf = requestAnimationFrame(tick)
  }
  for (const ev of USER_SCROLL_EVENTS) scroller.addEventListener(ev, stop, { passive: true })
  window.addEventListener('keydown', stop)
  document.fonts?.ready.then(() => { fontsReady = true; if (!done) apply() })
  apply()
  raf = requestAnimationFrame(tick)
  return stop
}

const USER_SCROLL_EVENTS = ['wheel', 'touchstart', 'pointerdown'] as const

// Display math directly in div.equation (or in its client-side span.math wrapper) scrolls with the equation.
const SCROLLABLE_SEL =
  ".equation, mjx-container[display='true']:not(.equation > mjx-container, .equation > span.math > mjx-container), mjx-container.is-wide-inline"

/** Mark overflowing formulas in `scope` (default: the whole book). Widths are compared with the book column. */
function markScrollable(root: HTMLElement, scope: Element = root) {
  // Inline math cannot wrap: only formulas wider than the column get their own horizontal scroll.
  const limit = root.clientWidth
  const all = <T extends Element>(sel: string): T[] => {
    const list = Array.from(scope.querySelectorAll<T>(sel))
    if (scope !== root && scope.matches(sel)) list.unshift(scope as T)
    return list
  }
  for (const el of all<HTMLElement>("mjx-container:not([display='true'])")) {
    el.classList.remove('is-wide-inline') // measure at natural width (no-op for most)
    if (el.offsetWidth > limit) el.classList.add('is-wide-inline')
  }
  for (const el of all<HTMLElement>(SCROLLABLE_SEL)) {
    const over = el.scrollWidth > el.clientWidth + 1
    el.classList.toggle('is-scrollable', over)
    if (over) markEnd(el)
    else el.classList.remove('at-end')
  }
}

function markEnd(el: HTMLElement) {
  el.classList.toggle('at-end', el.scrollLeft + el.clientWidth >= el.scrollWidth - 1)
}

// Blocks whose content the browser currently lays out (content-visibility: auto, not skipped), per book root.
const rendered = new WeakMap<HTMLElement, Set<Element>>()

/**
 * Follow which top-level blocks are rendered and call `onShow` for each block that starts rendering. Returns a stop
 * function, or null when the browser has no content-visibility state events (then every block counts as rendered).
 */
function trackRendered(root: HTMLElement, onShow: (block: Element) => void): (() => void) | null {
  if (typeof (window as { ContentVisibilityAutoStateChangeEvent?: unknown }).ContentVisibilityAutoStateChangeEvent === 'undefined') return null
  const set = new Set<Element>()
  rendered.set(root, set)
  const container = root.querySelector(':scope > article') ?? root
  const on = (e: Event) => {
    const el = e.target as Element
    if (el.parentElement !== container) return
    if ((e as Event & { skipped: boolean }).skipped) set.delete(el)
    else { set.add(el); onShow(el) }
  }
  root.addEventListener('contentvisibilityautostatechange', on, true)
  // Blocks reader.css leaves out of content-visibility are always rendered (and never get the event).
  for (const b of container.children) {
    if (getComputedStyle(b).contentVisibility !== 'auto') { set.add(b); onShow(b) }
  }
  return () => { root.removeEventListener('contentvisibilityautostatechange', on, true); rendered.delete(root) }
}

function isRendered(root: HTMLElement, el: Element): boolean {
  const set = rendered.get(root)
  if (!set) return true
  for (let b: Element | null = el; b && b !== root; b = b.parentElement) if (set.has(b)) return true
  return false
}

/** Re-mark wide formulas after a width change, only where the browser lays out content (the rest on first render). */
function remarkRendered(root: HTMLElement) {
  const set = rendered.get(root)
  if (!set) { markScrollable(root); return }
  for (const b of set) markScrollable(root, b)
}

/**
 * Fallback for old caches: lists with only a label template on the <ol> (e.g. "(*)" with type="i" start="5") get an
 * exact data-label on every <li>, so they render like lists that already have per-item labels.
 */
function expandEnumLabels(root: HTMLElement) {
  // Current parser output already has enum-labeled + per-item labels: never touched here.
  const sel = 'ol.enum:not(.enum-labeled):is([data-label-template], [data-label])'
  for (const ol of root.querySelectorAll<HTMLOListElement>(sel)) {
    const tpl = ol.dataset.labelTemplate ?? ol.dataset.label ?? ''
    if (!tpl.includes('*')) continue
    const type = ol.getAttribute('type') ?? '1'
    let n = Number(ol.getAttribute('start') ?? '1') || 1
    for (const li of ol.children) {
      if (!(li instanceof HTMLLIElement)) continue
      if (!li.dataset.label) li.dataset.label = tpl.replace('*', formatCounter(n, type))
      n++
    }
    ol.classList.add('enum-labeled')
  }
}

function formatCounter(n: number, type: string): string {
  switch (type) {
    case 'a': return alpha(n)
    case 'A': return alpha(n).toUpperCase()
    case 'i': return roman(n)
    case 'I': return roman(n).toUpperCase()
    default: return String(n)
  }
}

function alpha(n: number): string {
  let s = ''
  for (; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(97 + ((n - 1) % 26)) + s
  return s
}

function roman(n: number): string {
  const table: [number, string][] = [[1000, 'm'], [900, 'cm'], [500, 'd'], [400, 'cd'], [100, 'c'], [90, 'xc'], [50, 'l'], [40, 'xl'], [10, 'x'], [9, 'ix'], [5, 'v'], [4, 'iv'], [1, 'i']]
  let s = ''
  for (const [v, r] of table) while (n >= v) { s += r; n -= v }
  return s
}

/** a.xref (HTML) or an <a href="#…"> produced by MathJax \href inside an mjx-container (SVG or HTML). */
function handleLink(e: MouseEvent, link: Element, root: HTMLElement, scroller: HTMLElement) {
  const isXref = link.classList.contains('xref')
  const href = link.getAttribute('href') ?? link.getAttributeNS(XLINK, 'href') ?? ''
  if (!isXref && !(link.closest('mjx-container') && href.startsWith('#'))) return // ordinary link: leave alone
  e.preventDefault()
  if (link.classList.contains('xref-unresolved')) return

  const targetId = href.startsWith('#') ? safeDecode(href.slice(1)) : ''
  const nodeId = isXref ? (link as HTMLElement).dataset.nodeId ?? '' : resolveNode(root, targetId)

  const s = useSession.getState()
  const enclosing =
    link.closest<HTMLElement>('.result')?.dataset.nodeId ?? link.closest<HTMLElement>('.proof')?.dataset.for ?? null
  const from = { id: enclosing, anchor: clickedAnchor(scroller, root, link) }
  if (!nodeId) {
    if (targetId) s.jumpTo(targetId, from) // section / equation / remark: in-text jump only
    return
  }
  if (e.metaKey || e.ctrlKey || e.button === 1) {
    s.jumpTo(targetId && byId(root, targetId) ? targetId : nodeId, from)
    return
  }

  // Plain click: re-root the DAG on the target, never scroll.
  if (!s.panelOpen || enclosing !== s.originId) {
    s.openFromReader(enclosing ?? nodeId, scroller.scrollTop, readingAnchor(scroller, root))
    if (enclosing && enclosing !== nodeId) useSession.getState().reroot(nodeId)
  } else {
    s.reroot(nodeId)
  }
}

/** The node a #id inside math points at: the result block itself, or the result containing the anchor. */
function resolveNode(root: HTMLElement, id: string): string {
  if (!id) return ''
  const el = byId(root, id)
  return el?.closest<HTMLElement>('.result[data-node-id]')?.dataset.nodeId ?? ''
}

function byId(root: HTMLElement, id: string): HTMLElement | null {
  const el = document.getElementById(id)
  return el && root.contains(el) ? el : null
}

function blockFor(root: HTMLElement, id: string): HTMLElement | null {
  return byId(root, id) ?? root.querySelector<HTMLElement>(`[data-node-id="${CSS.escape(id)}"]:not(a)`)
}

const flashTimers = new WeakMap<HTMLElement, number>()

/**
 * Scroll a block to the centre of the reader and flash it. No store change. Blocks between here and there may have
 * estimated heights (content-visibility) that become real as they render, so the centring is re-applied until the
 * book settles (cancels any pending restore; user scroll input cancels it). `settleRef` holds the active settle loop.
 */
function jump(root: HTMLElement, id: string, settleRef: { current: (() => void) | null }) {
  const el = blockFor(root, id)
  if (!el) return
  // A collapsed proof would hide the target: open it first.
  const proof = el.closest<HTMLElement>('.proof.collapsed')
  if (proof && !el.classList.contains('proof')) setProof(proof, false)
  const scroller = root.closest<HTMLElement>('.reader')
  settleRef.current?.()
  if (scroller) {
    settleRef.current = settle(scroller, () => {
      const r = el.getBoundingClientRect(), v = scroller.getBoundingClientRect()
      const delta = r.top + r.height / 2 - (v.top + v.height / 2)
      if (Math.abs(delta) >= 1) el.scrollIntoView({ block: 'center', inline: 'nearest' })
    })
  } else {
    el.scrollIntoView({ block: 'center', inline: 'nearest' })
  }
  el.classList.remove('flash')
  void el.offsetWidth // restart the animation
  el.classList.add('flash')
  window.clearTimeout(flashTimers.get(el))
  flashTimers.set(el, window.setTimeout(() => el.classList.remove('flash'), FLASH_MS))
}

/** Put an element `offset` px below the reader's top (no flash, no store change), until the layout settles. */
function scrollToTop(root: HTMLElement, id: string, offset: number, settleRef: { current: (() => void) | null }) {
  const el = byId(root, id)
  const scroller = root.closest<HTMLElement>('.reader')
  if (!el || !scroller) return
  settleRef.current?.()
  settleRef.current = settle(scroller, () => {
    const delta = el.getBoundingClientRect().top - scroller.getBoundingClientRect().top - offset
    if (Math.abs(delta) >= 1) scroller.scrollTop += delta
  })
}

function markSelected(root: HTMLElement, prev: string | null, next: string | null) {
  if (prev) for (const el of root.querySelectorAll('.result.is-selected')) el.classList.remove('is-selected')
  if (next) {
    const el = root.querySelector(`.result[data-node-id="${CSS.escape(next)}"]`) ?? byId(root, next)
    el?.classList.add('is-selected')
  }
}

function setProof(proof: HTMLElement, collapsed: boolean) {
  proof.classList.toggle('collapsed', collapsed)
  const btn = proof.querySelector<HTMLButtonElement>(':scope > .proof-header > .proof-toggle')
  if (btn) {
    btn.setAttribute('aria-expanded', String(!collapsed))
    btn.setAttribute('aria-label', collapsed ? 'Expand proof' : 'Collapse proof')
    btn.title = collapsed ? 'Expand proof' : 'Collapse proof'
  }
}

function setAllProofs(root: HTMLElement, collapsed: boolean) {
  for (const p of root.querySelectorAll<HTMLElement>('.proof')) setProof(p, collapsed)
}

/**
 * book.html points at its images with relative `data/assets/…` URLs (legacy caches: absolute `/data/assets/…`). Both
 * are rewritten to this page's data dir, so they resolve correctly under `/book/<name>/`, a subpath, or a page URL
 * without its trailing slash; done in the string so the browser never fetches the wrong URL.
 */
function rebaseData(html: string): string {
  return html.replace(/(\s(?:src|href|srcset|data)=["'])\/?data\//g, `$1${dataBase()}/`)
}

function safeDecode(s: string): string {
  try { return decodeURIComponent(s) } catch { return s }
}
