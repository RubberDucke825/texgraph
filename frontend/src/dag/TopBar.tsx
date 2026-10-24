import { useEffect, useRef } from 'react'
import type { GraphIndex } from '../data/loadGraph'
import { useSession } from '../state/session'

export function TopBar(props: {
  graph: GraphIndex
  depth: number
  maxDepth: number
  onDepth(d: number): void
  directOnly: boolean
  onDirectOnly(v: boolean): void
  hasCycle: boolean
}) {
  const { graph, depth, maxDepth, onDepth, directOnly, onDirectOnly, hasCycle } = props
  const trail = useSession((s) => s.trail)
  const selectedId = useSession((s) => s.selectedId)
  const originId = useSession((s) => s.originId)
  const mode = useSession((s) => s.mode)
  const goToCrumb = useSession((s) => s.goToCrumb)
  const backToOrigin = useSession((s) => s.backToOrigin)
  const setMode = useSession((s) => s.setMode)
  const crumbsRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = crumbsRef.current
    if (el) el.scrollLeft = el.scrollWidth
  }, [trail])

  const label = (id: string) => (graph.byId.has(id) ? graph.shortLabel(id) : id)
  const atOrigin = !originId || selectedId === originId

  return (
    <div className="dag-topbar">
      <div className="dag-row">
        <div className="dag-where">
          <button
            type="button"
            className="dag-back"
            data-testid="back-to-origin"
            disabled={atOrigin}
            onClick={backToOrigin}
            title={originId ? `Back to ${graph.longLabel(originId)} and its reading position` : undefined}
          >
            ← Back to {originId ? label(originId) : '…'}
          </button>
          <div className="dag-crumbs" ref={crumbsRef} aria-label="Exploration trail">
            {trail.map((id, i) => {
              const current = i === trail.length - 1 && id === selectedId
              return (
                <span key={`${i}:${id}`} className="dag-crumb-wrap">
                  {i > 0 ? <span className="dag-crumb-sep" aria-hidden="true">›</span> : null}
                  <button
                    type="button"
                    className={current ? 'dag-crumb dag-crumb-current' : 'dag-crumb'}
                    data-testid="crumb"
                    data-node-id={id}
                    aria-current={current ? 'step' : undefined}
                    onClick={() => goToCrumb(i)}
                    title={graph.byId.get(id)?.name_text || graph.longLabel(id)}
                  >
                    {label(id)}
                  </button>
                </span>
              )
            })}
          </div>
        </div>
      </div>
      <div className="dag-row dag-controls">
        <button
          type="button"
          className="dag-mode"
          data-testid="mode-toggle"
          data-mode={mode}
          aria-pressed={mode === 'usedby'}
          onClick={() => setMode(mode === 'deps' ? 'usedby' : 'deps')}
          title="Switch between dependencies and results that use this one"
        >
          <span className={mode === 'deps' ? 'on' : ''}>Depends on</span>
          <span className={mode === 'usedby' ? 'on' : ''}>Used by</span>
        </button>
        <label className="dag-depth" title="Maximum distance from the root">
          Depth
          <input
            type="range"
            data-testid="depth-slider"
            min={1}
            max={Math.max(1, maxDepth)}
            step={1}
            value={Math.max(1, depth)}
            disabled={maxDepth <= 1 || directOnly}
            onChange={(e) => onDepth(Number(e.target.value))}
          />
          <span className="dag-depth-val">{maxDepth === 0 ? '0' : `${depth}/${maxDepth}`}</span>
        </label>
        <label className="dag-check">
          <input type="checkbox" data-testid="direct-only" checked={directOnly} onChange={(e) => onDirectOnly(e.target.checked)} />
          Direct only
        </label>
        {hasCycle ? <span className="dag-cycle" title="Some references form a cycle; one edge per cycle is drawn against the flow">cycle detected</span> : null}
      </div>
    </div>
  )
}
