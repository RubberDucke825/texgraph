import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { GraphIndex } from '../data/loadGraph'
import { typesetIn } from './math'
import { typeClass } from './typeStyle'

export interface PopoverTarget { id: string; rect: DOMRect }

const GAP = 10
const MARGIN = 8

export function Popover({ graph, target, onEnter, onLeave }: {
  graph: GraphIndex; target: PopoverTarget; onEnter(): void; onLeave(): void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null)
  const [mathDone, setMathDone] = useState(0)   // bumps after client-side typesetting, to re-measure
  const n = graph.byId.get(target.id)

  useEffect(() => {
    let live = true
    typesetIn(graph, [ref.current]).then((did) => { if (did && live) setMathDone((v) => v + 1) })
    return () => { live = false }
  }, [graph, target.id])

  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const { width, height } = el.getBoundingClientRect()
    const vw = window.innerWidth, vh = window.innerHeight
    const r = target.rect
    // Prefer the left side of the node (the panel is on the right of the screen), flip if it does not fit.
    let left = r.left - GAP - width
    if (left < MARGIN) left = r.right + GAP
    if (left + width > vw - MARGIN) left = Math.max(MARGIN, vw - MARGIN - width)
    let top = r.top
    if (top + height > vh - MARGIN) top = Math.max(MARGIN, vh - MARGIN - height)
    setPos({ left, top })
  }, [target, mathDone])

  if (!n) return null
  return createPortal(
    <div
      ref={ref}
      className={`dag-popover ${typeClass(n.type)}`}
      data-testid="popover"
      style={pos ? { left: pos.left, top: pos.top } : { left: -9999, top: 0, visibility: 'hidden' }}
      onMouseEnter={onEnter}
      onMouseLeave={onLeave}
    >
      <div className="dag-popover-head">
        <span className="dag-popover-label">{graph.longLabel(n.id)}</span>
        {n.name_html.trim() ? <span className="dag-popover-name" dangerouslySetInnerHTML={{ __html: `(${n.name_html})` }} /> : null}
      </div>
      <div className="dag-statement" dangerouslySetInnerHTML={{ __html: n.statement_html }} />
    </div>,
    document.body,
  )
}
