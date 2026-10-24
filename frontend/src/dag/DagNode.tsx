import { memo } from 'react'
import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { typeClass } from './typeStyle'

export type DagNodeData = {
  label: string        // "Thm 1.12"
  nameHtml: string
  type: string
  isRoot: boolean
  isDirect: boolean
  isPinned: boolean
  height: number
}
export type DagFlowNode = Node<DagNodeData, 'dag'>

function DagNodeImpl({ id, data }: NodeProps<DagFlowNode>) {
  const cls = [
    'dag-node',
    typeClass(data.type),
    data.isRoot && 'dag-node-root',
    data.isDirect && 'dag-node-direct',
    data.isPinned && 'dag-node-pinned',
  ].filter(Boolean).join(' ')
  return (
    <div
      className={cls}
      style={{ height: data.height }}
      data-type={data.type}
      data-testid="dag-node"
      data-node-id={id}
      {...(data.isRoot ? { 'data-root': 'true' } : {})}
      {...(data.isDirect ? { 'data-direct': 'true' } : {})}
    >
      <Handle type="target" position={Position.Top} isConnectable={false} className="dag-handle" />
      <div className="dag-node-label">{data.label}</div>
      {data.nameHtml ? <div className="dag-node-name" dangerouslySetInnerHTML={{ __html: data.nameHtml }} /> : null}
      <Handle type="source" position={Position.Bottom} isConnectable={false} className="dag-handle" />
    </div>
  )
}

export const DagNode = memo(DagNodeImpl)
