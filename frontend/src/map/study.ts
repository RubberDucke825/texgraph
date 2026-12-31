import type { GraphIndex } from '../data/loadGraph'
import type { GraphNode } from '../types/graph'

export type Sort = 'links' | 'book'

export interface Entry {
  id: string
  type: string
  group: string
  order: number
  links: number
  depth: number
}

export interface Group { key: string; label: string; entries: Entry[] }

export interface Study {
  entries: Entry[]
  groups: Group[]
  maxLinks: number
  ordered(sort: Sort): Entry[]
  search(query: string): Entry[]
  pathTo(id: string): Entry[]
}

const FILLER = new Set(
  ('a about all an and any are be by can do does every find for from give has have how i if in is it its me of on or ' +
    'related result results show some that the their there these this to use used uses using what when where which who why with').split(' '),
)
const SUFFIXES = [
  'abilities', 'ability', 'ations', 'ation', 'atives', 'ative', 'ences', 'ence', 'ents', 'ent', 'ousness', 'ness', 'ities', 'ity',
  'ously', 'ous', 'able', 'als', 'al', 'ions', 'ion', 'ing', 'ies', 'es', 'ed', 'ly', 's', 'e',
]
const MIN_STEM = 4
const WEIGHT = { label: 4, name: 3, section: 1.5, statement: 2 }
const PREFIX = 0.6
const WELL_USED = 0.15
const FAINT = 0.3

const stem = (word: string): string => {
  const suffix = SUFFIXES.find((s) => word.endsWith(s) && word.length - s.length >= MIN_STEM)
  return suffix ? stem(word.slice(0, -suffix.length)) : word
}
const words = (text: string) =>
  text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().match(/[\p{L}\p{N}]+(?:\.\p{N}+)*/gu) ?? []
const COMMONPLACE = new Set(words('function set space number point').map(stem))
const stems = (text: string) => [...new Set(words(text).map(stem))]
const readable = (tex: string) => tex.replace(/\\[a-zA-Z]*ref\*?\{[^}]*\}/g, ' ').replace(/\\/g, ' ')

function groupOf({ location }: GraphNode): { key: string; label: string } {
  if (location.chapter) return { key: `c${location.chapter}`, label: `Ch. ${location.chapter}` }
  const section = location.section.split('.')[0]
  return section ? { key: `s${section}`, label: `§${section}` } : { key: '', label: 'Start' }
}

function depths(graph: GraphIndex): Map<string, number> {
  const depth = new Map<string, number>()
  const open = new Set<string>()
  const visit = (id: string): number => {
    const known = depth.get(id)
    if (known !== undefined) return known
    if (open.has(id)) return 0
    open.add(id)
    const own = graph.deps(id).reduce((deepest, dep) => Math.max(deepest, visit(dep) + 1), 0)
    open.delete(id)
    depth.set(id, own)
    return own
  }
  graph.raw.nodes.forEach((n) => visit(n.id))
  return depth
}

export function buildStudy(graph: GraphIndex): Study {
  const depth = depths(graph)
  const groups = new Map<string, Group>()
  const entries = graph.raw.nodes.map((n, order): Entry => {
    const { key, label } = groupOf(n)
    const links = new Set([...graph.deps(n.id), ...graph.dependents(n.id)]).size
    const entry = { id: n.id, type: n.type, group: key, order, links, depth: depth.get(n.id) ?? 0 }
    const group = groups.get(key) ?? { key, label, entries: [] }
    group.entries.push(entry)
    groups.set(key, group)
    return entry
  })
  const byId = new Map(entries.map((e) => [e.id, e]))
  const byLinks = [...entries].sort((a, b) => b.links - a.links || a.order - b.order)

  let fields: Record<keyof typeof WEIGHT, string[]>[] | undefined
  const indexed = () => (fields ??= graph.raw.nodes.map((n) => ({
    label: stems(`${graph.longLabel(n.id)} ${graph.shortLabel(n.id)}`),
    name: stems(readable(n.name_text)),
    section: stems(n.location.section_title),
    statement: stems(readable(n.statement_tex)),
  })))

  const search = (query: string): Entry[] => {
    const all = words(query)
    const meaningful = all.filter((w) => !FILLER.has(w))
    const terms = [...new Set((meaningful.length ? meaningful : all).map(stem))]
    if (!terms.length) return byLinks
    const names = Object.keys(WEIGHT) as (keyof typeof WEIGHT)[]
    const scores = terms.map((term) => indexed().map((field) => names.reduce((sum, name) => {
      if (field[name].includes(term)) return sum + WEIGHT[name]
      return field[name].some((w) => w.startsWith(term)) ? sum + WEIGHT[name] * PREFIX : sum
    }, 0)))
    const rarity = scores.map((s, t) =>
      Math.log(1 + entries.length / (1 + s.filter(Boolean).length)) * (COMMONPLACE.has(terms[t]) ? FAINT : 1))
    const total = rarity.reduce((sum, r) => sum + r, 0)
    return entries
      .map((entry, i) => {
        const covered = rarity.reduce((sum, r, t) => (scores[t][i] ? sum + r : sum), 0) / total
        const score = scores.reduce((sum, s, t) => sum + s[i] * rarity[t], 0)
        return { entry, covered, score: score * covered ** 2 * (1 + Math.log1p(entry.links) * WELL_USED) }
      })
      .filter(({ covered }) => covered >= 0.5)
      .sort((x, y) => y.score - x.score || x.entry.order - y.entry.order)
      .map(({ entry }) => entry)
  }

  return {
    entries,
    groups: [...groups.values()],
    maxLinks: Math.max(1, byLinks[0]?.links ?? 1),
    ordered: (sort) => (sort === 'links' ? byLinks : entries),
    search,
    pathTo: (id) =>
      [...graph.ancestors(id), id].map((x) => byId.get(x)!).sort((a, b) => a.depth - b.depth || a.order - b.order),
  }
}

export interface Dot { x: number; y: number; r: number; entry: Entry }
export interface Field { cell: number; dots: Map<string, Dot>; heads: { key: string; label: string; x: number }[] }

const HEAD = 30
const GAP = 0.9
const MAX_CELL = 44
const LABEL_ROOM = 40

export function placeDots(study: Study, width: number, height: number): Field {
  const { groups, maxLinks } = study
  const columns = (rows: number) => groups.reduce((sum, g) => sum + Math.ceil(g.entries.length / rows), 0)
  const span = (rows: number) => columns(rows) + GAP * (groups.length - 1)
  const most = Math.max(1, ...groups.map((g) => g.entries.length))
  let rows = 1
  let cell = 0
  for (let r = 1; r <= most; r++) {
    const size = Math.min(MAX_CELL, width / span(r), (height - HEAD) / r)
    if (size > cell) { cell = size; rows = r }
  }
  const dots = new Map<string, Dot>()
  const heads: Field['heads'] = []
  let left = (width - span(rows) * cell) / 2
  const top = HEAD + Math.max(0, (height - HEAD - rows * cell) / 2)
  for (const { key, label, entries } of groups) {
    heads.push({ key, label: cell * (1 + GAP) < LABEL_ROOM ? label.replace('Ch. ', '') : label, x: left })
    entries.forEach((entry, i) => dots.set(entry.id, {
      entry,
      x: left + (Math.floor(i / rows) + 0.5) * cell,
      y: top + ((i % rows) + 0.5) * cell,
      r: cell * (0.14 + 0.3 * Math.sqrt(entry.links / maxLinks)),
    }))
    left += (Math.ceil(entries.length / rows) + GAP) * cell
  }
  return { cell, dots, heads }
}
