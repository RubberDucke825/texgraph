import { useMemo } from 'react'
import type { GraphIndex } from '../data/loadGraph'
import { legendTypes, typeClass } from './typeStyle'

/** Edge key, then the fixed-palette types on screen, then the custom ones (each group only if non-empty). */
export function Legend({ graph, shown }: { graph: GraphIndex; shown: string[] }) {
  const types = useMemo(() => {
    const present = new Set(shown.map((id) => graph.byId.get(id)?.type))
    return legendTypes(graph).filter((t) => present.has(t.key))
  }, [graph, shown])
  const groups = [types.filter((t) => t.known), types.filter((t) => !t.known)].filter((g) => g.length)
  return (
    <div className="dag-legend" aria-label="Legend" data-testid="dag-legend">
      <span className="dag-legend-group">
        <span className="dag-legend-item">
          <svg width="18" height="6" aria-hidden="true"><line x1="0" y1="3" x2="18" y2="3" className="dag-legend-line" /></svg>
          in statement
        </span>
        <span className="dag-legend-item">
          <svg width="18" height="6" aria-hidden="true"><line x1="0" y1="3" x2="18" y2="3" className="dag-legend-line dashed" /></svg>
          in proof
        </span>
      </span>
      {groups.map((g, i) => (
        <span className="dag-legend-group" key={i}>
          <span className="dag-legend-sep" aria-hidden="true" />
          {g.map(({ key, display }) => (
            <span key={key} className="dag-legend-item" data-type={key}>
              <span className={`dag-swatch ${typeClass(key)}`} />{display}
            </span>
          ))}
        </span>
      ))}
    </div>
  )
}
