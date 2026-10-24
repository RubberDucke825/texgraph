import { useEffect, useRef } from 'react'
import type { GraphIndex } from '../data/loadGraph'
import { useSession } from '../state/session'
import { typesetIn } from './math'
import { typeClass } from './typeStyle'

export function Pinned({ graph, id }: { graph: GraphIndex; id: string }) {
  const reroot = useSession((s) => s.reroot)
  const jumpTo = useSession((s) => s.jumpTo)
  const pin = useSession((s) => s.pin)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => { typesetIn(graph, [ref.current]) }, [graph, id])
  const n = graph.byId.get(id)
  if (!n) return null
  return (
    <div className={`dag-pinned ${typeClass(n.type)}`} data-testid="pinned" data-node-id={id} ref={ref} key={id}>
      <div className="dag-pinned-head">
        <span className="dag-pinned-label">{graph.longLabel(id)}</span>
        {n.name_html.trim() ? <span className="dag-pinned-name" dangerouslySetInnerHTML={{ __html: `(${n.name_html})` }} /> : null}
        <span className="dag-pinned-actions">
          <button type="button" data-testid="reroot" onClick={() => reroot(id)}>Re-root here</button>
          <button type="button" data-testid="jump-to-text" onClick={() => jumpTo(id)}>Jump to in text</button>
          <button type="button" data-testid="unpin" onClick={() => pin(null)} aria-label="Unpin">Unpin</button>
        </span>
      </div>
      <div className="dag-pinned-body">
        <div className="dag-statement" dangerouslySetInnerHTML={{ __html: n.statement_html }} />
        {n.proof_html ? (
          <details className="dag-proof" key={id}>
            <summary>Show proof</summary>
            <div className="dag-statement" dangerouslySetInnerHTML={{ __html: n.proof_html }} />
          </details>
        ) : null}
      </div>
    </div>
  )
}
