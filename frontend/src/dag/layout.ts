// ELK layered layout with a per-graph memo cache.
import ELK from 'elkjs/lib/elk-api.js'
import elkWorkerUrl from 'elkjs/lib/elk-worker.min.js?url'
import type { GraphIndex } from '../data/loadGraph'
import type { Subgraph } from './subgraph'

export const NODE_W = 200
// Heights match dag.css (.dag-node: 8+9 px padding, 1 px borders, 13 px label at 1.3, name 2 x 12.5 px at 1.3
// + 2 px gap): measured 35.9 and 70.4 px. The root's 2 px border is offset by its 1 px smaller padding.
export const NODE_H_LABEL = 36   // label only
export const NODE_H_NAME = 72    // label + up to two lines of name

export function nodeHeight(g: GraphIndex, id: string): number {
  const n = g.byId.get(id)
  return n && n.name_html.trim() && n.name_text.trim() ? NODE_H_NAME : NODE_H_LABEL
}

export interface Layout {
  key: string
  positions: Map<string, { x: number; y: number; h: number }>
  elkMs: number   // ELK time when computed; 0 for a cache hit is not tracked here
}

// ELK runs in Web Workers: it never competes with the reader for the main thread, and its 1.4 MB
// of compiled code stays out of the main bundle. Two workers: 'fg' serves user requests only (so a
// click never queues behind background work), 'bg' runs the prefetcher. Falls back to the
// in-thread build if workers are unavailable.
type Elk = { layout: InstanceType<typeof ELK>['layout'] }
type Lane = 'fg' | 'bg'
const elkP: Partial<Record<Lane, Promise<Elk>>> = {}
function getElk(lane: Lane): Promise<Elk> {
  if (!elkP[lane]) {
    elkP[lane] = (async () => {
      try {
        if (typeof Worker === 'undefined') throw new Error('no Worker')
        const e = new ELK({ workerFactory: () => new Worker(elkWorkerUrl) })
        await e.layout({ id: 'probe', children: [{ id: 'a', width: 1, height: 1 }], edges: [] })
        return e
      } catch (err) {
        console.warn('[dag] ELK worker unavailable, using main thread', err)
        const Bundled = (await import('elkjs/lib/elk.bundled.js')).default
        return new Bundled()
      }
    })()
  }
  return elkP[lane]!
}

/**
 * Warm the user-facing ELK worker (its JIT keeps improving for several runs) so the first real
 * layout is fast. Called once the first graph is loaded and the browser is idle. Each run is small and
 * waits until no user request is in flight, so a click never queues behind more than one run.
 */
export function warmElk(): void {
  const n = 24
  const children = Array.from({ length: n }, (_, i) => ({ id: `w${i}`, width: NODE_W, height: NODE_H_NAME }))
  const edges = Array.from({ length: n - 1 }, (_, i) => ({ id: `we${i}`, sources: [`w${Math.floor(i / 2)}`], targets: [`w${i + 1}`] }))
  edges.push(...Array.from({ length: n - 4 }, (_, i) => ({ id: `wx${i}`, sources: [`w${i}`], targets: [`w${i + 4}`] })))
  ;(async () => {
    for (let i = 0; i < 10; i++) {
      await whenNoDemand()
      const e = await getElk('fg')
      const t = performance.now()
      await e.layout({
        id: 'warm', children: children.map((c) => ({ ...c })), edges: edges.map((x) => ({ ...x })),
        layoutOptions: { ...OPTIONS, 'elk.layered.nodePlacement.strategy': i % 3 === 2 ? 'BRANDES_KOEPF' : 'NETWORK_SIMPLEX', 'elk.layered.thoroughness': '3' },
      })
      if (i >= 3 && performance.now() - t < 15) break   // warm enough
    }
    // One large run so the >100-node path (Brandes-Koepf, thoroughness 1) is compiled too.
    const m = 160
    const big = Array.from({ length: m }, (_, i) => ({ id: `b${i}`, width: NODE_W, height: NODE_H_NAME }))
    const bigEdges = Array.from({ length: m - 1 }, (_, i) => ({ id: `be${i}`, sources: [`b${Math.floor(i * 0.8)}`], targets: [`b${i + 1}`] }))
    for (let i = 0; i < 2; i++) {
      await whenNoDemand()
      await (await getElk('fg')).layout({
        id: 'warm-big', children: big.map((c) => ({ ...c })), edges: bigEdges.map((x) => ({ ...x })),
        layoutOptions: { ...OPTIONS, 'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF', 'elk.layered.thoroughness': '1' },
      })
    }
  })().catch(() => {})
}

const cache = new WeakMap<GraphIndex, Map<string, Promise<Layout>>>()

const OPTIONS: Record<string, string> = {
  'elk.algorithm': 'layered',
  'elk.direction': 'DOWN',
  'elk.layered.spacing.nodeNodeBetweenLayers': '48',
  'elk.spacing.nodeNode': '22',
  // React Flow draws its own edges, so ELK only needs a little room for long-edge dummy nodes.
  'elk.spacing.edgeEdge': '3',
  'elk.spacing.edgeNode': '6',
  'elk.layered.spacing.edgeEdgeBetweenLayers': '3',
  'elk.layered.spacing.edgeNodeBetweenLayers': '6',
  'elk.layered.cycleBreaking.strategy': 'DEPTH_FIRST',
  'elk.separateConnectedComponents': 'false',
}

// ELK's default thoroughness (7) costs ~2x on 250+ nodes for little visible gain; scale it down.
// At <= 80 nodes, 3 vs 7 is visually identical on the primary test book but ~25% cheaper.
const thoroughness = (n: number) => (n <= 200 ? '3' : '1')

/** Memo key for one view of the DAG. DagPanel and the prefetcher must agree on it. */
export const layoutKeyOf = (root: string, mode: string, depth: number, directOnly: boolean) =>
  `${root}|${mode}|${depth}|${directOnly ? 1 : 0}`

/** Number of user-requested layouts in flight; background prefetch yields while > 0. */
let demand = 0
let demandWaiters: (() => void)[] = []
export function whenNoDemand(): Promise<void> {
  return demand === 0 ? Promise.resolve() : new Promise((r) => demandWaiters.push(r))
}

export function isCached(g: GraphIndex, key: string): boolean {
  return !!cache.get(g)?.has(key)
}

/** Memoised by key; edges handed to ELK point dependency -> user, back edges excluded. */
export function layoutSubgraph(g: GraphIndex, sub: Subgraph, key: string, background = false): Promise<Layout> {
  let perGraph = cache.get(g)
  if (!perGraph) { perGraph = new Map(); cache.set(g, perGraph) }
  const hit = perGraph.get(key)
  if (hit) return hit
  if (!background) demand++
  const p = (async () => {
    const heights = new Map(sub.nodeIds.map((id) => [id, nodeHeight(g, id)]))
    const elk = await getElk(background ? 'bg' : 'fg')
    const t0 = performance.now()
    const res = await elk.layout({
      id: 'root',
      layoutOptions: {
        ...OPTIONS,
        'elk.layered.thoroughness': thoroughness(sub.nodeIds.length),
        // Network simplex gives ~40% narrower layouts but costs ~3x; use it while it stays cheap.
        'elk.layered.nodePlacement.strategy': sub.nodeIds.length <= 100 ? 'NETWORK_SIMPLEX' : 'BRANDES_KOEPF',
      },
      children: sub.nodeIds.map((id) => ({ id, width: NODE_W, height: heights.get(id)! })),
      edges: sub.edges.filter((e) => !e.back).map((e) => ({ id: e.id, sources: [e.from], targets: [e.to] })),
    })
    const positions = new Map<string, { x: number; y: number; h: number }>()
    for (const c of res.children ?? []) positions.set(c.id, { x: c.x ?? 0, y: c.y ?? 0, h: heights.get(c.id)! })
    return { key, positions, elkMs: Math.round((performance.now() - t0) * 10) / 10 }
  })()
  p.catch(() => perGraph!.delete(key)).finally(() => {
    if (background) return
    if (--demand === 0) { const w = demandWaiters; demandWaiters = []; w.forEach((f) => f()) }
  })
  perGraph.set(key, p)
  return p
}
