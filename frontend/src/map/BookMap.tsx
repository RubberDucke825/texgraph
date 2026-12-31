import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import './map.css'
import type { GraphIndex } from '../data/loadGraph'
import { Popover, type PopoverTarget } from '../dag/Popover'
import { typesetIn } from '../dag/math'
import { assignTypeHues, legendTypes, typeClass } from '../dag/typeStyle'
import { useSession, type StudyView } from '../state/session'
import { buildStudy, placeDots, type Dot, type Entry, type Sort, type Study } from './study'

const HOVER_MS = 120
const SORTS: { key: Sort; label: string }[] = [
  { key: 'links', label: 'Most connected' },
  { key: 'book', label: 'Book order' },
]

const BEND = 0.16
const curve = (a: Dot, b: Dot, most: number) => {
  const length = Math.hypot(b.x - a.x, b.y - a.y) || 1
  const bend = Math.min(BEND, most / length)
  const mx = (a.x + b.x) / 2 + Math.abs(b.y - a.y) * bend
  const my = (a.y + b.y) / 2 - Math.abs(b.x - a.x) * bend
  return `M${a.x.toFixed(1)} ${a.y.toFixed(1)}Q${mx.toFixed(1)} ${my.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}`
}

export function BookMap({ graph, from }: { graph: GraphIndex; from: StudyView }) {
  assignTypeHues(graph)
  const study = useMemo(() => buildStudy(graph), [graph])
  const types = useMemo(() => legendTypes(graph), [graph])
  const [only, setOnly] = useState<ReadonlySet<string>>(new Set(from.only))
  const [query, setQuery] = useState(from.query)
  const [sort, setSort] = useState<Sort>(from.sort)
  const [goal, setGoal] = useState(from.learn)
  const [picked, setPicked] = useState(() => from.picked ?? (from.learn ? study.pathTo(from.learn)[0].id : null))

  const list = useMemo(() => {
    const base = goal ? study.pathTo(goal) : query.trim() ? study.search(query) : study.ordered(sort)
    return only.size ? base.filter((e) => only.has(e.type)) : base
  }, [study, goal, query, sort, only])

  const step = useCallback((by: number) => {
    const at = list.findIndex((e) => e.id === picked)
    const next = list[at < 0 ? 0 : at + by]
    if (next) setPicked(next.id)
  }, [list, picked])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'ArrowRight') step(1)
      else if (e.key === 'ArrowLeft') step(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [step])

  const toggleType = (key: string) => setOnly((was) => {
    const next = new Set(was)
    if (!next.delete(key)) next.add(key)
    return next
  })
  const search = (text: string) => { setQuery(text); setGoal(null) }
  const learnFor = (id: string) => { setGoal(id); setQuery(''); setOnly(new Set()); setPicked(study.pathTo(id)[0].id) }
  const read = (id: string) => useSession.getState().jumpTo(id, { map: { learn: goal, picked, only: [...only], query, sort } })
  const openGraph = (id: string) => {
    read(id)
    useSession.getState().restore({
      selectedId: id, originId: id, originScrollTop: null, originAnchor: null, trail: [id], mode: 'deps', pinnedId: null, panelOpen: true, graphOpen: true,
    })
  }

  const count = `${list.length} ${list.length === 1 ? 'result' : 'results'}`
  return (
    <div className="map" data-testid="book-map">
      <DotField graph={graph} study={study} shown={list} picked={picked} goal={goal} onPick={setPicked} />
      <div className="dag-root map-side">
        <div className="map-query">
          <input type="search" autoFocus={!from.learn && !from.picked} data-testid="map-search" value={query} placeholder="Search in plain words, e.g. continuous on a compact set"
            aria-label="Search results" onChange={(e) => search(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && list[0]) setPicked(list[0].id) }} />
          <div className="map-chips" role="group" aria-label="Show only">
            {types.map(({ key, display }) => (
              <button type="button" key={key} data-testid="map-type" data-type={key} aria-pressed={only.has(key)} onClick={() => toggleType(key)}>
                <span className={`dag-swatch ${typeClass(key)}`} />{display}
              </button>
            ))}
          </div>
          <div className="map-order">
            <span data-testid="map-count" aria-live="polite">
              {goal ? `${count} for ${graph.shortLabel(goal)}, in learning order` : query.trim() ? `${count}, best match first` : count}
            </span>
            {goal || query.trim() ? (
              <button type="button" data-testid="map-clear" onClick={() => search('')}>Show all</button>
            ) : (
              <span className="map-sorts" role="group" aria-label="Sort by">
                {SORTS.map(({ key, label }) => (
                  <button type="button" key={key} data-testid={`map-sort-${key}`} aria-pressed={sort === key} onClick={() => setSort(key)}>{label}</button>
                ))}
              </span>
            )}
          </div>
        </div>
        <ResultList graph={graph} list={list} picked={picked} onPick={setPicked} />
        {picked ? (
          <Card graph={graph} id={picked} place={list.findIndex((e) => e.id === picked)} total={list.length}
            needs={graph.ancestors(picked).size} onStep={step} onPick={setPicked} onRead={read}
            onLearn={learnFor} onGraph={openGraph} />
        ) : null}
      </div>
    </div>
  )
}

function DotField({ graph, study, shown, picked, goal, onPick }: {
  graph: GraphIndex; study: Study; shown: Entry[]; picked: string | null; goal: string | null; onPick(id: string): void
}) {
  const box = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [hover, setHover] = useState<PopoverTarget | null>(null)
  const timer = useRef(0)
  useLayoutEffect(() => {
    const el = box.current!
    const measure = () => setSize({ width: el.clientWidth, height: el.clientHeight })
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => { watch.disconnect(); clearTimeout(timer.current) }
  }, [])

  const field = useMemo(() => (size.width ? placeDots(study, size.width - 40, size.height - 32) : null), [study, size])
  const visible = useMemo(() => new Set(shown.map((e) => e.id)), [shown])
  const end = goal ?? picked
  const chain = useMemo(() => (end ? new Set([...graph.ancestors(end), end]) : null), [graph, end])
  const lines = useMemo(() => {
    if (!field) return { all: '', chain: '', direct: '' }
    const draw = (keep: (from: string, to: string) => boolean) => graph.raw.edges
      .filter((e) => e.from !== e.to && field.dots.has(e.from) && field.dots.has(e.to) && keep(e.from, e.to))
      .map((e) => curve(field.dots.get(e.from)!, field.dots.get(e.to)!, field.cell * 2)).join('')
    return {
      all: draw((from, to) => visible.has(from) && visible.has(to)),
      chain: chain ? draw((from, to) => chain.has(from) && chain.has(to) && to !== picked) : '',
      direct: picked ? draw((_, to) => to === picked) : '',
    }
  }, [graph, field, visible, chain, picked])

  const peek = (id: string, el: Element) => {
    clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setHover({ id, rect: el.getBoundingClientRect() }), HOVER_MS)
  }
  const unpeek = () => {
    clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setHover(null), HOVER_MS)
  }

  return (
    <div className="map-field" ref={box} {...(chain ? { 'data-picked': '' } : {})}>
      {field ? (
        <svg width={size.width} height={size.height} aria-hidden="true">
          <g transform="translate(20 16)">
            {field.heads.map(({ key, label, x }) => <text key={key} x={x} y={12} className="map-head">{label}</text>)}
            <path className="map-lines" d={lines.all} />
            <path className="map-lines map-lines-chain" d={lines.chain} />
            <path className="map-lines map-lines-direct" d={lines.direct} />
            {[...field.dots.values()].map(({ entry: { id, type }, x, y, r }) => (
              <g key={id} data-testid="map-dot" data-node-id={id}
                className={['map-dot', typeClass(type), !visible.has(id) && 'is-out', chain?.has(id) && 'in-chain', id === picked && 'is-picked'].filter(Boolean).join(' ')}
                onClick={() => onPick(id)} onPointerEnter={(e) => peek(id, e.currentTarget)} onPointerLeave={unpeek}>
                <circle className="map-hit" cx={x} cy={y} r={field.cell / 2} />
                <circle className="map-ink" cx={x} cy={y} r={r} />
              </g>
            ))}
          </g>
        </svg>
      ) : null}
      <p className="map-key">Bigger dots have more connections. Pick one to trace what it depends on.</p>
      {hover ? <Popover graph={graph} target={hover} onEnter={() => clearTimeout(timer.current)} onLeave={unpeek} /> : null}
    </div>
  )
}

function ResultList({ graph, list, picked, onPick }: { graph: GraphIndex; list: Entry[]; picked: string | null; onPick(id: string): void }) {
  const ref = useRef<HTMLOListElement>(null)
  useEffect(() => { typesetIn(graph, [ref.current]) }, [graph, list])
  useEffect(() => {
    if (picked) ref.current?.querySelector(`[data-node-id="${CSS.escape(picked)}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [picked, list])
  if (!list.length) return <p className="map-none">Nothing matches. Try fewer words or another type.</p>
  return (
    <ol className="map-list" ref={ref} data-testid="map-list">
      {list.map(({ id, type, links }) => (
        <li key={id}>
          <button type="button" className={typeClass(type)} data-testid="map-row" data-node-id={id} aria-current={id === picked || undefined} onClick={() => onPick(id)}>
            <span className="map-label">{graph.shortLabel(id)}</span>
            <span className="map-name" dangerouslySetInnerHTML={{ __html: graph.byId.get(id)!.name_html }} />
            <span className="map-links" title={`${links} connections`}>{links}</span>
          </button>
        </li>
      ))}
    </ol>
  )
}

function Card({ graph, id, place, total, needs, onStep, onPick, onRead, onLearn, onGraph }: {
  graph: GraphIndex; id: string; place: number; total: number; needs: number
  onStep(by: number): void; onPick(id: string): void; onRead(id: string): void; onLearn(id: string): void; onGraph(id: string): void
}) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => { typesetIn(graph, [ref.current]) }, [graph, id])
  const node = graph.byId.get(id)!
  const follow = (e: React.MouseEvent) => {
    const link = (e.target as Element).closest('a.xref')
    if (!link) return
    e.preventDefault()
    const target = link.getAttribute('data-node-id')
    if (target && graph.byId.has(target)) onPick(target)
  }
  return (
    <section className={`map-card ${typeClass(node.type)}`} data-testid="map-card" data-node-id={id} ref={ref} key={id}>
      <header>
        <div className="map-title">
          <span className="dag-pinned-label">{graph.longLabel(id)}</span>
          <span dangerouslySetInnerHTML={{ __html: node.name_html }} />
        </div>
        <span className="map-steps">
          <button type="button" data-testid="map-prev" aria-label="Previous result" disabled={place <= 0} onClick={() => onStep(-1)}>←</button>
          <span>{place < 0 ? '–' : place + 1} / {total}</span>
          <button type="button" data-testid="map-next" aria-label="Next result" disabled={place === total - 1} onClick={() => onStep(1)}>→</button>
        </span>
      </header>
      <div className="dag-statement" onClick={follow} dangerouslySetInnerHTML={{ __html: node.statement_html }} />
      <footer>
        <button type="button" data-testid="map-learn" disabled={!needs} onClick={() => onLearn(id)}>{needs ? `Learn first (${needs})` : 'Needs nothing first'}</button>
        <button type="button" data-testid="map-graph" onClick={() => onGraph(id)}>See as graph</button>
        <button type="button" data-testid="map-read" onClick={() => onRead(id)}>Read in book</button>
      </footer>
    </section>
  )
}
