// Pure subgraph extraction for the DAG panel: no React, no ELK.
import type { GraphIndex } from '../data/loadGraph'
import type { EdgeSource } from '../types/graph'
import type { Mode } from '../state/session'

export interface SubEdge {
  id: string
  from: string          // dependency
  to: string            // result that uses it
  source: EdgeSource    // 'statement' wins if both kinds exist for the pair
  direct: boolean       // edge between the root and one of its direct deps / dependents
  back: boolean         // dropped from the layout to break a cycle
}

export interface Subgraph {
  root: string
  mode: Mode
  nodeIds: string[]                 // root first, then BFS order
  depthOf: Map<string, number>      // BFS distance from the root (root = 0)
  direct: Set<string>               // depth-1 nodes
  edges: SubEdge[]
  maxDepth: number                  // of the full (unlimited) extraction
  hasCycle: boolean
}

/** BFS distances from root, walking dependencies (deps) or dependents (usedby). Cycle-safe. */
export function bfsDepths(g: GraphIndex, root: string, mode: Mode): Map<string, number> {
  const next = mode === 'deps' ? g.deps : g.dependents
  const depth = new Map<string, number>([[root, 0]])
  const queue = [root]
  for (let i = 0; i < queue.length; i++) {
    const cur = queue[i]
    const d = depth.get(cur)!
    for (const n of next(cur)) if (!depth.has(n)) { depth.set(n, d + 1); queue.push(n) }
  }
  return depth
}

export const OPENING_DEPTH = 1

/**
 * Root + ancestors (deps) or descendants (usedby), limited to BFS depth <= limit.
 * Edges always point dependency -> user. Back edges (found by an iterative DFS from the root in
 * the direction away from it) are flagged so the layout never sees a cycle.
 */
export function extractSubgraph(g: GraphIndex, root: string, mode: Mode, limit: number, allDepths?: Map<string, number>): Subgraph {
  const all = allDepths ?? bfsDepths(g, root, mode)
  let maxDepth = 0
  for (const d of all.values()) if (d > maxDepth) maxDepth = d
  const nodeIds: string[] = []
  const depthOf = new Map<string, number>()
  for (const [id, d] of all) if (d <= limit) { nodeIds.push(id); depthOf.set(id, d) }
  const direct = new Set(nodeIds.filter((id) => depthOf.get(id) === 1))

  // One visual edge per (from, to) inside the node set.
  const byPair = new Map<string, SubEdge>()
  for (const id of nodeIds) {
    for (const e of g.inEdges.get(id) ?? []) {
      if (!depthOf.has(e.from)) continue
      const key = `${e.from}\u0000${e.to}`
      const prev = byPair.get(key)
      if (prev) { if (e.source === 'statement') prev.source = 'statement'; continue }
      const isDirect = mode === 'deps' ? e.to === root && direct.has(e.from) : e.from === root && direct.has(e.to)
      byPair.set(key, { id: `e:${e.from}->${e.to}`, from: e.from, to: e.to, source: e.source, direct: isDirect, back: false })
    }
  }
  const edges = [...byPair.values()]

  // Iterative DFS away from the root; an edge into a node still on the stack is a back edge.
  const away = new Map<string, SubEdge[]>()
  for (const e of edges) {
    const a = mode === 'deps' ? e.to : e.from
    ;(away.get(a) ?? away.set(a, []).get(a)!).push(e)
  }
  const color = new Map<string, 1 | 2>()   // 1 = on stack, 2 = done
  let hasCycle = false
  const visit = (start: string) => {
    const stack: { id: string; i: number }[] = [{ id: start, i: 0 }]
    color.set(start, 1)
    while (stack.length) {
      const top = stack[stack.length - 1]
      const out = away.get(top.id) ?? []
      if (top.i >= out.length) { color.set(top.id, 2); stack.pop(); continue }
      const e = out[top.i++]
      const nxt = mode === 'deps' ? e.from : e.to
      const c = color.get(nxt)
      if (c === 1) { e.back = true; hasCycle = true }
      else if (c === undefined) { color.set(nxt, 1); stack.push({ id: nxt, i: 0 }) }
    }
  }
  visit(root)
  for (const id of nodeIds) if (!color.has(id)) visit(id)   // unreachable only if graph is odd; stay safe

  return { root, mode, nodeIds, depthOf, direct, edges, maxDepth, hasCycle }
}
