// Background precomputation of the default layout (deps mode, full depth) for every result,
// then used-by mode. ELK runs in a worker, so this costs the main thread almost nothing; it also
// warms ELK's JIT. First opens then hit the memo cache. User requests always go first: the
// prefetcher yields while any user-requested layout is in flight.
import type { GraphIndex } from '../data/loadGraph'
import type { Mode } from '../state/session'
import { bfsDepths, extractSubgraph } from './subgraph'
import { isCached, layoutKeyOf, layoutSubgraph, whenNoDemand } from './layout'

const MAX_PREFETCH_NODES = 150   // bigger subgraphs are laid out on demand only
const MAX_PREFETCH = 600         // cap for very large books

let running: GraphIndex | null = null

export function prefetchLayouts(g: GraphIndex): void {
  if (running === g) return
  running = g
  // Largest subgraphs first: they are the slow ones on demand; small ones are cheap anyway.
  const jobs: { root: string; mode: Mode; depths: Map<string, number> }[] = []
  for (const mode of ['deps', 'usedby'] as Mode[]) {
    const js = g.raw.nodes.map((n) => ({ root: n.id, mode, depths: bfsDepths(g, n.id, mode) }))
      .filter((j) => j.depths.size >= 2 && j.depths.size <= MAX_PREFETCH_NODES)
      .sort((a, b) => b.depths.size - a.depths.size)
    jobs.push(...js)
  }
  ;(async () => {
    let done = 0
    for (const { root, mode, depths } of jobs) {
      if (running !== g || done >= MAX_PREFETCH) return
      await whenNoDemand()
      let maxDepth = 0
      for (const d of depths.values()) if (d > maxDepth) maxDepth = d
      const key = layoutKeyOf(root, mode, maxDepth, false)
      if (isCached(g, key)) continue
      try { await layoutSubgraph(g, extractSubgraph(g, root, mode, maxDepth, depths), key, true) } catch { /* on-demand will retry */ }
      done++
      window.__texgraph = { ...(window.__texgraph ?? { lastLayoutMs: 0 }), prefetched: done, prefetchTotal: Math.min(jobs.length, MAX_PREFETCH) }
    }
  })()
}
