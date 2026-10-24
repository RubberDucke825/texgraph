import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { ReaderApi } from './Reader'

/** Where a clicked heading lands below the reader's top, and how far below the top a heading still counts as current. */
const TOP_OFFSET = 12
const CURRENT_SLACK = 40

const HEADINGS = 'h1.part, h1.chapter, h2.section, h3.subsection'
const LEVEL: Record<string, number> = { part: 0, chapter: 1, section: 2, subsection: 3 }

interface Entry {
  id: string
  kind: 'part' | 'chapter' | 'section' | 'subsection'
  number: string
  el: HTMLElement
  parent: Entry | null
  children: Entry[]
}

/** The book's headings as a tree. Reads ids and attributes only: no layout. */
function buildEntries(root: HTMLElement): { flat: Entry[]; top: Entry[] } {
  const flat: Entry[] = []
  const top: Entry[] = []
  const stack: Entry[] = []
  for (const el of root.querySelectorAll<HTMLElement>(HEADINGS)) {
    if (!el.id) continue
    const kind = el.classList[0] as Entry['kind']
    while (stack.length && LEVEL[stack[stack.length - 1].kind] >= LEVEL[kind]) stack.pop()
    const parent = stack[stack.length - 1] ?? null
    const e: Entry = { id: el.id, kind, number: el.dataset.number ?? '', el, parent, children: [] }
    ;(parent ? parent.children : top).push(e)
    flat.push(e)
    stack.push(e)
  }
  return { flat, top }
}

/** Index of the last heading at or above the reader's top (+ slack); -1 before the first. */
function currentIndex(flat: Entry[], scroller: HTMLElement, last: number): number {
  const limit = scroller.getBoundingClientRect().top + CURRENT_SLACK
  const above = (i: number) => flat[i].el.getBoundingClientRect().top <= limit
  // Usually unchanged or one step away: check the neighbourhood of the last answer before searching.
  if (last >= 0 && last < flat.length && above(last)) {
    if (last + 1 === flat.length || !above(last + 1)) return last
    if (last + 2 === flat.length || !above(last + 2)) return last + 1
  }
  // Headings are in document order, so their tops increase (estimated sizes included): binary search.
  let lo = 0, hi = flat.length // first index not above
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (above(mid)) lo = mid + 1
    else hi = mid
  }
  return lo - 1
}

interface Props {
  /** null until the book is mounted: the sidebar keeps its width meanwhile, so the reader never reflows. */
  api: ReaderApi | null
  /** After an item was chosen (the narrow drawer closes). */
  onNavigate?(): void
}

/** Table of contents built once from the mounted book's headings; follows the reading position. */
export function Toc({ api, onNavigate }: Props) {
  const { flat, top } = useMemo(() => (api ? buildEntries(api.root) : { flat: [], top: [] }), [api])
  const [active, setActive] = useState(-1)
  // Explicit chevron choices; otherwise the chapter (and part) holding the current heading is open.
  const [overrides, setOverrides] = useState<ReadonlyMap<string, boolean>>(new Map())
  const navRef = useRef<HTMLElement>(null)
  const activeRef = useRef(-1)

  useEffect(() => {
    if (!api) return
    const { scroller } = api
    let raf = 0
    const update = () => {
      raf = 0
      const i = currentIndex(flat, scroller, activeRef.current)
      if (i !== activeRef.current) { activeRef.current = i; setActive(i) }
    }
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(update) }
    scroller.addEventListener('scroll', onScroll, { passive: true })
    const ro = new ResizeObserver(onScroll)
    ro.observe(scroller)
    onScroll()
    return () => { scroller.removeEventListener('scroll', onScroll); ro.disconnect(); cancelAnimationFrame(raf) }
  }, [api, flat])

  const current = flat[active] ?? null
  const isOpen = (e: Entry): boolean => {
    const o = overrides.get(e.id)
    if (o !== undefined) return o
    if (e.kind === 'part') return true
    return e.kind === 'chapter' && !!current && (current === e || isAncestor(e, current))
  }
  // The item marked current: the current heading, or its nearest ancestor that is not folded away.
  let shown: Entry | null = current
  for (let p = current?.parent ?? null; p; p = p.parent) if (!isOpen(p)) shown = p
  const shownId = shown?.id ?? null

  // Keep the current item visible inside the sidebar (never scrolls the reader).
  useLayoutEffect(() => {
    const nav = navRef.current
    const item = shownId ? nav?.querySelector<HTMLElement>(`[data-target="${CSS.escape(shownId)}"]`) : null
    if (!nav || !item) return
    const n = nav.getBoundingClientRect(), r = item.getBoundingClientRect()
    const label = nav.querySelector<HTMLElement>('.toc-label')?.offsetHeight ?? 0
    if (r.top < n.top + label || r.bottom > n.bottom) {
      nav.scrollTop += r.top - n.top - label - (n.height - label) / 3
    }
  }, [shownId])

  const toggle = (e: Entry) => setOverrides((m) => new Map(m).set(e.id, !isOpen(e)))
  const go = (e: Entry) => { api?.scrollToTop(e.id, TOP_OFFSET); onNavigate?.() }

  const renderList = (entries: Entry[]) => (
    <ul className="toc-list">
      {entries.map((e) => {
        const kids = e.children.length > 0
        const open = kids && isOpen(e)
        return (
          <li key={e.id} className={`toc-${e.kind}`}>
            <div className="toc-row">
              {kids && e.kind !== 'part' && (
                <button
                  type="button"
                  className="toc-chevron"
                  aria-expanded={open}
                  aria-label={`${open ? 'Collapse' : 'Expand'} ${e.number || e.el.textContent?.trim() || ''}`.trim()}
                  onClick={() => toggle(e)}
                />
              )}
              <button
                type="button"
                className="toc-item"
                data-testid="toc-item"
                data-target={e.id}
                aria-current={e.id === shownId ? 'true' : undefined}
                onClick={() => go(e)}
              >
                {e.number && <span className="toc-num">{e.number}</span>}
                <Title heading={e.el} />
              </button>
            </div>
            {kids && <div hidden={!open}>{renderList(e.children)}</div>}
          </li>
        )
      })}
    </ul>
  )

  return (
    <nav className="toc" data-testid="toc" aria-label="Table of contents" ref={navRef}>
      <div className="toc-label">Contents</div>
      {renderList(top)}
    </nav>
  )
}

function isAncestor(a: Entry, e: Entry): boolean {
  for (let p = e.parent; p; p = p.parent) if (p === a) return true
  return false
}

/** A heading's title: its text, or a copy of its nodes when it holds (pre-rendered) math. */
function Title({ heading }: { heading: HTMLElement }) {
  const ref = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    const span = ref.current!
    if (!heading.querySelector('mjx-container, .math, img')) { span.textContent = heading.textContent; return }
    const frag = document.createDocumentFragment()
    for (const n of heading.childNodes) frag.append(n.cloneNode(true))
    for (const el of frag.querySelectorAll('[id]')) el.removeAttribute('id')
    span.replaceChildren(frag)
  }, [heading])
  return <span className="toc-title" ref={ref} />
}
