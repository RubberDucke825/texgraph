// Background precomputation of the default layout (deps mode, opening depth) for every result,
// then used-by mode. ELK runs in a worker, so this costs the main thread almost nothing; it also
// warms ELK's JIT. First opens then hit the memo cache. User requests always go first: the
// prefetcher yields while any user-requested layout is in flight.
import type { GraphIndex } from '../data/loadGraph'
import type { Mode } from '../state/session'
import { bfsDepths, extractSubgraph, OPENING_DEPTH } from './subgraph'
import { isCached, layoutKeyOf, layoutSubgraph, whenNoDemand } from './layout'

const MAX_PREFETCH_NODES = 150   // bigger subgraphs are laid out on demand only
const MAX_PREFETCH = 600         // cap for very large books

let running: GraphIndex | null = null

export function prefetchLayouts(g: GraphIndex): void {
  if (running === g) return
  running = g
  // Largest subgraphs first: they are the slow ones on demand; small ones are cheap anyway.
  const jobs: { root: string; mode: Mode; depths: Map<string, number>; size: number }[] = []
  for (const mode of ['deps', 'usedby'] as Mode[]) {
    const js = g.raw.nodes.map((n) => {
      const depths = bfsDepths(g, n.id, mode)
      return { root: n.id, mode, depths, size: [...depths.values()].filter((d) => d <= OPENING_DEPTH).length }
    })
      .filter((j) => j.size >= 2 && j.size <= MAX_PREFETCH_NODES)
      .sort((a, b) => b.size - a.size)
    jobs.push(...js)
  }
  ;(async () => {
    let done = 0
    for (const { root, mode, depths } of jobs) {
      if (running !== g || done >= MAX_PREFETCH) return
      await whenNoDemand()
      const key = layoutKeyOf(root, mode, OPENING_DEPTH)
      if (isCached(g, key)) continue
      try { await layoutSubgraph(g, extractSubgraph(g, root, mode, OPENING_DEPTH, depths), key, true) } catch { /* on-demand will retry */ }
      done++
      window.__texgraph = { ...(window.__texgraph ?? { lastLayoutMs: 0 }), prefetched: done, prefetchTotal: Math.min(jobs.length, MAX_PREFETCH) }
    }
  })()
}
