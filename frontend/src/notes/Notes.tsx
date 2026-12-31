import { useEffect, useMemo, useRef, useState, type MouseEvent } from 'react'
import './notes.css'
import type { GraphIndex } from '../data/loadGraph'
import { typesetIn } from '../dag/math'
import { typeClass } from '../dag/typeStyle'
import { useSession, type Mode } from '../state/session'

const BRIEF_LIMIT = 12
const unique = (ids: string[]) => [...new Set(ids)]

interface Group { title: string; hint: string; ids: string[] }

function groupsOf(graph: GraphIndex, id: string, mode: Mode): Group[] {
  if (mode === 'usedby') {
    const users = new Set(graph.dependents(id))
    return [{ title: '', hint: '', ids: graph.raw.nodes.map((n) => n.id).filter((n) => users.has(n)) }]
  }
  const edges = graph.inEdges.get(id) ?? []
  const statement = unique(edges.filter((e) => e.source === 'statement').map((e) => e.from))
  const proof = unique(edges.map((e) => e.from)).filter((dep) => !statement.includes(dep))
  return [
    { title: 'In the statement', hint: 'needed to understand it', ids: statement },
    { title: 'In the proof', hint: 'needed to see why it is true', ids: proof },
  ].filter((g) => g.ids.length)
}

export function Notes({ onLearn }: { onLearn(id: string): void }) {
  const graph = useSession((s) => s.graph)
  const id = useSession((s) => s.selectedId)
  const mode = useSession((s) => s.mode)
  const trail = useSession((s) => s.trail)
  const { setMode, goToCrumb, reroot, openGraph } = useSession.getState()
  const ref = useRef<HTMLDivElement>(null)
  const groups = useMemo(() => (graph && id ? groupsOf(graph, id, mode) : []), [graph, id, mode])
  useEffect(() => {
    ref.current?.querySelector('.notes-list')?.scrollTo(0, 0)
    if (graph) typesetIn(graph, [ref.current])
  }, [graph, id, mode])

  if (!graph || !id) return null
  const node = graph.byId.get(id)
  if (!node) return <p className="notes-empty" data-testid="notes-unknown">This link points to <code>{id}</code>, which is not in the book.</p>

  const follow = (e: MouseEvent) => {
    const link = (e.target as Element).closest('a.xref')
    if (!link) return
    e.preventDefault()
    const target = link.getAttribute('data-node-id')
    if (target && graph.byId.has(target)) reroot(target)
  }
  const previous = trail.length > 1 ? trail[trail.length - 2] : null
  const tabs: { key: Mode; label: string; count: number }[] = [
    { key: 'deps', label: 'Built on', count: unique(graph.deps(id)).length },
    { key: 'usedby', label: 'Used by', count: unique(graph.dependents(id)).length },
  ]
  const total = groups.reduce((sum, g) => sum + g.ids.length, 0)
  const needs = graph.ancestors(id).size

  return (
    <div className={`notes ${typeClass(node.type)}`} data-testid="notes" data-root={id} data-mode={mode} ref={ref} onClick={follow}>
      <header>
        {previous ? (
          <button type="button" className="notes-back" data-testid="notes-back" onClick={() => goToCrumb(trail.length - 2)}>
            ← {graph.shortLabel(previous)}
          </button>
        ) : null}
        <h2>
          <span className="notes-label">{graph.longLabel(id)}</span>
          {node.name_text.trim() ? <span dangerouslySetInnerHTML={{ __html: node.name_html }} /> : null}
        </h2>
        <div className="notes-tabs" role="group" aria-label="Direction">
          {tabs.map(({ key, label, count }) => (
            <button type="button" key={key} data-testid={`notes-${key}`} aria-pressed={mode === key} onClick={() => setMode(key)}>
              {label} <span>{count}</span>
            </button>
          ))}
        </div>
      </header>
      <div className="notes-list">
        {groups.map(({ title, hint, ids }) => (
          <section key={title}>
            {title ? <h3>{title} <span>{hint}</span></h3> : null}
            <ul>{ids.map((dep) => <Item key={`${id}:${mode}:${dep}`} graph={graph} id={dep} above={[id]} brief={total <= BRIEF_LIMIT} />)}</ul>
          </section>
        ))}
        {total ? null : (
          <p className="notes-empty">{mode === 'deps' ? 'A starting point: it rests on nothing earlier in the book.' : 'Nothing later in the book cites this.'}</p>
        )}
      </div>
      {needs ? (
        <footer>
          <button type="button" data-testid="notes-graph" onClick={openGraph}>See as graph</button>
          <button type="button" data-testid="notes-learn" onClick={() => onLearn(id)}>Learn it step by step ({needs + 1})</button>
        </footer>
      ) : graph.dependents(id).length ? (
        <footer><button type="button" data-testid="notes-graph" onClick={openGraph}>See as graph</button></footer>
      ) : null}
    </div>
  )
}

function Item({ graph, id, above, brief }: { graph: GraphIndex; id: string; above: string[]; brief: boolean }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLLIElement>(null)
  useEffect(() => { typesetIn(graph, [ref.current]) }, [graph, id, open])
  const { jumpTo } = useSession.getState()
  const node = graph.byId.get(id)!
  const deeper = unique(graph.deps(id)).filter((dep) => !above.includes(dep))
  const statement = { __html: node.statement_html }
  return (
    <li className={typeClass(node.type)} data-testid="note-item" data-node-id={id} ref={ref}>
      <button type="button" className="note-head" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="note-name" dangerouslySetInnerHTML={{ __html: node.name_text.trim() ? node.name_html : graph.longLabel(id) }} />
        <span className="note-label">{graph.shortLabel(id)}</span>
      </button>
      {open ? (
        <div className="note-body">
          <div className="dag-statement" dangerouslySetInnerHTML={statement} />
          <button type="button" data-testid="note-read" onClick={() => jumpTo(id)}>Read in book</button>
          {deeper.length ? (
            <>
              <h4>Built on</h4>
              <ul>{deeper.map((dep) => <Item key={dep} graph={graph} id={dep} above={[...above, id]} brief={false} />)}</ul>
            </>
          ) : null}
        </div>
      ) : brief ? (
        <div className="note-brief dag-statement" dangerouslySetInnerHTML={statement} />
      ) : null}
    </li>
  )
}
