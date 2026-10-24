import { memo } from 'react'
import { BaseEdge, getBezierPath, type Edge, type EdgeProps } from '@xyflow/react'
import type { EdgeSource } from '../types/graph'

export type DagEdgeData = { source: EdgeSource; direct: boolean; back: boolean }
export type DagFlowEdge = Edge<DagEdgeData, 'dag'>

function DagEdgeImpl({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data }: EdgeProps<DagFlowEdge>) {
  const [path] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition })
  const src = data?.source ?? 'proof'
  const cls = ['dag-edge', `dag-edge-${src}`, data?.direct && 'dag-edge-direct', data?.back && 'dag-edge-back'].filter(Boolean).join(' ')
  return (
    <g data-testid="dag-edge" data-source={src} className={cls}>
      <BaseEdge path={path} markerEnd={data?.direct ? 'url(#dag-arrow-accent)' : 'url(#dag-arrow)'} />
    </g>
  )
}

export const DagEdge = memo(DagEdgeImpl)

/** Arrow marker defs referenced by every edge. Render once per panel. */
export function ArrowDefs() {
  return (
    <svg className="dag-defs" width="0" height="0" aria-hidden="true" style={{ position: 'absolute' }}>
      <defs>
        <marker id="dag-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse" markerUnits="userSpaceOnUse">
          <path d="M0,0 L10,5 L0,10 z" className="dag-arrow-path" />
        </marker>
        <marker id="dag-arrow-accent" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="10" markerHeight="10" orient="auto-start-reverse" markerUnits="userSpaceOnUse">
          <path d="M0,0 L10,5 L0,10 z" className="dag-arrow-path-accent" />
        </marker>
      </defs>
    </svg>
  )
}
