import type { GraphEdge, GraphJson, GraphNode } from '../types/graph'

export interface GraphIndex {
  raw: GraphJson
  byId: Map<string, GraphNode>
  /** edges whose `to` is id: the direct dependencies of id */
  inEdges: Map<string, GraphEdge[]>
  /** edges whose `from` is id: the direct dependents of id */
  outEdges: Map<string, GraphEdge[]>
  deps(id: string): string[]
  dependents(id: string): string[]
  /** every transitive dependency of id (excluding id), cycle-safe */
  ancestors(id: string): Set<string>
  /** every transitive dependent of id (excluding id), cycle-safe */
  descendants(id: string): Set<string>
  /** "Thm 1.12" */
  shortLabel(id: string): string
  /** "Theorem 1.12" */
  longLabel(id: string): string
}

export function buildIndex(raw: GraphJson): GraphIndex {
  const byId = new Map(raw.nodes.map((n) => [n.id, n]))
  const inEdges = new Map<string, GraphEdge[]>()
  const outEdges = new Map<string, GraphEdge[]>()
  for (const e of raw.edges) {
    if (e.from === e.to || !byId.has(e.from) || !byId.has(e.to)) continue
    ;(inEdges.get(e.to) ?? inEdges.set(e.to, []).get(e.to)!).push(e)
    ;(outEdges.get(e.from) ?? outEdges.set(e.from, []).get(e.from)!).push(e)
  }
  const walk = (start: string, next: (id: string) => string[]) => {
    const seen = new Set<string>()
    const stack = [start]
    while (stack.length) {
      const cur = stack.pop()!
      for (const n of next(cur)) if (!seen.has(n) && n !== start) { seen.add(n); stack.push(n) }
    }
    return seen
  }
  const idx: GraphIndex = {
    raw, byId, inEdges, outEdges,
    deps: (id) => (inEdges.get(id) ?? []).map((e) => e.from),
    dependents: (id) => (outEdges.get(id) ?? []).map((e) => e.to),
    ancestors: (id) => walk(id, idx.deps),
    descendants: (id) => walk(id, idx.dependents),
    shortLabel: (id) => {
      const n = byId.get(id); if (!n) return id
      const t = raw.book.types[n.type]
      return `${t?.abbrev ?? n.type} ${n.number}`.trim()
    },
    longLabel: (id) => {
      const n = byId.get(id); if (!n) return id
      const t = raw.book.types[n.type]
      return `${t?.display ?? n.type} ${n.number}`.trim()
    },
  }
  return idx
}

/**
 * Directory of the current page, as an absolute path ending in '/'. Every URL the app fetches is resolved against it,
 * so the same build works at `/`, `/book/<name>/`, and under a subpath such as `/texgraph/book/<name>/` (GitHub Pages).
 * `…/library`, `…/library/` → its parent; `…/` → itself; `…/index.html` → its directory; any other last segment is a
 * directory served without its trailing slash (`/texgraph/book/x` → `/texgraph/book/x/`). Hash state is unaffected.
 */
export function pageDir(pathname = location.pathname): string {
  const lib = pathname.match(/^(.*\/)library\/?$/)
  if (lib) return lib[1]
  if (pathname.endsWith('/')) return pathname
  if (pathname.endsWith('index.html')) return pathname.slice(0, pathname.lastIndexOf('/') + 1)
  return pathname + '/'
}

/** `…/book/<name>/` → name; null for a single-book or library root. */
export function bookName(pathname = location.pathname): string | null {
  const m = pageDir(pathname).match(/\/book\/([^/]+)\/$/)
  return m ? safeDecode(m[1]) : null
}

/** The data directory next to the page: `/data`, `/book/<name>/data`, `/texgraph/book/<name>/data`, … (no trailing slash). */
export function dataBase(pathname = location.pathname): string {
  return pageDir(pathname) + 'data'
}

/** The api directory next to the page (`/api`, `/book/<name>/api`, `/texgraph/api`, …; no trailing slash). */
export function apiBase(pathname = location.pathname): string {
  return pageDir(pathname) + 'api'
}

/** Root of the site: the page directory with a trailing `book/<name>/` removed. */
export function siteRoot(pathname = location.pathname): string {
  return pageDir(pathname).replace(/book\/[^/]+\/$/, '')
}

function safeDecode(s: string): string {
  try { return decodeURIComponent(s) } catch { return s }
}

export async function loadGraph(base = dataBase()): Promise<GraphIndex> {
  const res = await fetch(`${base}/graph.json`)
  if (!res.ok) throw new Error(`graph.json: ${res.status}`)
  return buildIndex((await res.json()) as GraphJson)
}

export async function loadBookHtml(base = dataBase()): Promise<string> {
  const res = await fetch(`${base}/book.html`)
  if (!res.ok) throw new Error(`book.html: ${res.status}`)
  return res.text()
}
