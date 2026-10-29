import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Background, MiniMap, Panel, ReactFlow, ReactFlowProvider, useReactFlow, useStore, type NodeMouseHandler } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import './dag.css'
import type { GraphIndex } from '../data/loadGraph'
import { useSession, type Mode } from '../state/session'
import { bfsDepths, extractSubgraph, type Subgraph } from './subgraph'
import { layoutKeyOf, layoutSubgraph, NODE_W, warmElk, type Layout } from './layout'
import { prefetchLayouts } from './prefetch'
import { fitAll, initialViewport, type Box } from './viewport'
import { DagNode, type DagFlowNode } from './DagNode'
import { ArrowDefs, DagEdge, type DagFlowEdge } from './DagEdge'
import { Popover, type PopoverTarget } from './Popover'
import { Pinned } from './Pinned'
import { TopBar } from './TopBar'
import { Legend } from './Legend'
import { installUrlSync, useUrlSync } from './urlSync'
import { assignTypeHues, typeClass } from './typeStyle'
import { typesetIn } from './math'

export { useUrlSync } from './urlSync'

declare global { interface Window { __texgraph?: { lastLayoutMs: number } & Record<string, unknown> } }

// The hash sync must run even while the panel is closed (reload with #node=… reopens it), so it
// is installed when this module is first imported, not only when DagPanel mounts.
installUrlSync()
// Once the book's graph is loaded (together with book.html, so the reader is mounting), warm ELK and
// precompute default layouts in its worker, but only once the browser is idle: the worker's 1.5 MB
// chunk would otherwise compete with the reader's first paint. A click before then boots ELK on demand.
const whenIdle = (cb: () => void) =>
  typeof requestIdleCallback === 'function' ? requestIdleCallback(cb, { timeout: 5000 }) : setTimeout(cb, 1500)
let warmed = false
const startPrefetch = (g: GraphIndex | null) => {
  if (!g) return
  whenIdle(() => {
    if (useSession.getState().graph !== g) return   // replaced meanwhile; the new graph has its own run
    if (!warmed) { warmed = true; warmElk() }
    prefetchLayouts(g)
  })
}
startPrefetch(useSession.getState().graph)
useSession.subscribe((s, p) => { if (s.graph !== p.graph) startPrefetch(s.graph) })

// Start of the current navigation, for window.__texgraph.lastLayoutMs.
let navStart = typeof performance !== 'undefined' ? performance.now() : 0
useSession.subscribe((s, p) => {
  if (s.selectedId !== p.selectedId || s.mode !== p.mode) navStart = performance.now()
})

// Phase timings of the last navigation (ms since navStart), exposed as window.__texgraph.phases.
const phase: Record<string, number> = {}
const mark = (name: string) => { phase[name] = Math.round((performance.now() - navStart) * 10) / 10 }

const nodeTypes = { dag: DagNode }
const minimapClass = (n: DagFlowNode) => `dag-mm ${typeClass(n.data.type)}${n.data.isRoot ? ' dag-mm-root' : ''}`
// Level of detail: below this zoom node names are illegible, so nodes show only a large label (panel.css).
const LOD_FAR = 0.45
const farSelector = (s: { transform: [number, number, number] }) => s.transform[2] < LOD_FAR
const edgeTypes = { dag: DagEdge }
const FIT = { padding: 0.12, maxZoom: 1.1, minZoom: 0.05 }
// Height of the bottom band kept free for the map dock when the map is shown
// (15 px panel margin + 20 px "Hide map" button + 4 px gap + 76 px map).
const MINIMAP_RESERVE = 116
const LS_MINIMAP = 'texgraph.dag.minimap'
const readMinimapPref = () => { try { return localStorage.getItem(LS_MINIMAP) !== '0' } catch { return true } }
const writeMinimapPref = (on: boolean) => { try { localStorage.setItem(LS_MINIMAP, on ? '1' : '0') } catch { /* private mode */ } }
const DBL_MS = 230

export function DagPanel() {
  useUrlSync()
  const graph = useSession((s) => s.graph)
  const selectedId = useSession((s) => s.selectedId)
  const mode = useSession((s) => s.mode)
  const pinnedId = useSession((s) => s.pinnedId)
  if (graph) assignTypeHues(graph)   // idempotent per graph; must run before children read typeStyle

  let body: JSX.Element
  if (!graph) body = <div className="dag-message">Loading graph…</div>
  else if (!selectedId) body = <div className="dag-message">Click a result header in the text to see its dependencies.</div>
  else if (!graph.byId.has(selectedId)) body = <div className="dag-message" data-testid="dag-unknown">Unknown result: <code>{selectedId}</code></div>
  else body = (
    <ReactFlowProvider>
      <DagView graph={graph} root={selectedId} mode={mode} pinnedId={pinnedId} />
    </ReactFlowProvider>
  )

  return (
    <div className="dag-root">
      {body}
      {graph && pinnedId && graph.byId.has(pinnedId) ? <Pinned graph={graph} id={pinnedId} /> : null}
    </div>
  )
}

interface Shown { graph: GraphIndex; key: string; root: string; sub: Subgraph; layout: Layout }

function DagView({ graph, root, mode, pinnedId }: { graph: GraphIndex; root: string; mode: Mode; pinnedId: string | null }) {
  const pin = useSession((s) => s.pin)
  const reroot = useSession((s) => s.reroot)
  const rf = useReactFlow()
  const canvasRef = useRef<HTMLDivElement>(null)
  const [minimapOn, setMinimapOn] = useState(readMinimapPref)
  const far = useStore(farSelector)
  const toggleMinimap = useCallback(() => setMinimapOn((v) => { writeMinimapPref(!v); return !v }), [])

  // Depth: defaults to the max of the current ancestry; resets whenever root or mode changes.
  const allDepths = useMemo(() => bfsDepths(graph, root, mode), [graph, root, mode])
  const maxDepth = useMemo(() => { let m = 0; for (const d of allDepths.values()) if (d > m) m = d; return m }, [allDepths])
  const rootKey = `${root}|${mode}`
  const [depthPick, setDepthPick] = useState<{ key: string; depth: number } | null>(null)
  const depth = depthPick && depthPick.key === rootKey ? Math.min(depthPick.depth, maxDepth) : maxDepth
  const [directOnly, setDirectOnly] = useState(false)
  const limit = directOnly ? Math.min(1, maxDepth) : depth
  const layoutKey = layoutKeyOf(root, mode, depth, directOnly)

  const sub = useMemo(() => extractSubgraph(graph, root, mode, limit, allDepths), [graph, root, mode, limit, allDepths])

  const [shownRaw, setShown] = useState<Shown | null>(null)
  const shown = shownRaw && shownRaw.graph === graph ? shownRaw : null   // never render a layout against another graph
  useEffect(() => {
    let cancelled = false
    mark('layoutStart')
    layoutSubgraph(graph, sub, layoutKey).then(
      (layout) => { mark('elkDone'); phase.elkMs = layout.elkMs; if (!cancelled) setShown({ graph, key: layoutKey, root, sub, layout }) },
      (err) => console.error('[dag] layout failed', err),
    )
    return () => { cancelled = true }
  }, [graph, sub, layoutKey, root])

  // Base nodes depend only on the layout; pinning swaps in a copy of one node so React Flow
  // re-renders just that node instead of all of them.
  const baseNodes = useMemo<DagFlowNode[]>(() => {
    if (!shown) return []
    const { sub: s, layout } = shown
    return s.nodeIds.map((id) => {
      const p = layout.positions.get(id) ?? { x: 0, y: 0, h: 34 }
      const n = graph.byId.get(id)!
      return {
        id, type: 'dag', position: { x: p.x, y: p.y }, width: NODE_W, height: p.h,
        data: {
          label: graph.shortLabel(id), nameHtml: n.name_html.trim() && n.name_text.trim() ? n.name_html : '',
          type: n.type, isRoot: id === s.root, isDirect: s.direct.has(id), isPinned: false, height: p.h,
        },
      }
    })
  }, [shown, graph])
  const nodes = useMemo(
    () => (pinnedId ? baseNodes.map((n) => (n.id === pinnedId ? { ...n, data: { ...n.data, isPinned: true } } : n)) : baseNodes),
    [baseNodes, pinnedId],
  )

  const edges = useMemo<DagFlowEdge[]>(() => {
    if (!shown) return []
    return shown.sub.edges.map((e) => ({
      id: e.id, source: e.from, target: e.to, type: 'dag', zIndex: e.direct ? 1 : 0,
      data: { source: e.source, direct: e.direct, back: e.back },
    }))
  }, [shown])

  useLayoutEffect(() => { if (shown) mark('commit') }, [shown])

  // Fit everything if it stays readable; otherwise keep readable zoom and frame the root
  // (bottom-centre in deps mode, top-centre in used-by mode). "Fit" always shows everything.
  const boxesOf = (s: Shown) => {
    const box = (id: string): Box => { const p = s.layout.positions.get(id)!; return { x: p.x, y: p.y, w: NODE_W, h: p.h } }
    return { all: s.sub.nodeIds.map(box), root: box(s.root), neighbours: [...s.sub.direct].map(box) }
  }
  const reserve = () => (minimapOn ? MINIMAP_RESERVE : 0)
  const initialView = useCallback((s: Shown) => {
    const el = canvasRef.current
    if (!el || !el.clientWidth || !el.clientHeight) { rf.fitView(FIT); return }
    const { all, root, neighbours } = boxesOf(s)
    rf.setViewport(initialViewport(all, root, neighbours, s.sub.mode, el.clientWidth, el.clientHeight, reserve()))
  }, [rf, minimapOn])

  // After a new layout is in the DOM: frame it, record timing, expose dag-ready.
  const [readyKey, setReadyKey] = useState<string | null>(null)
  useEffect(() => {
    if (!shown) return
    let raf = 0, tries = 0
    const check = () => {
      const sel = `[data-testid="dag-node"][data-node-id="${CSS.escape(shown.root)}"]`
      if (!document.querySelector(sel)) {
        if (tries++ < 120) raf = requestAnimationFrame(check)
        else console.warn('[dag] root node never reached the DOM:', shown.root)
        return
      }
      initialView(shown)
      const lastLayoutMs = Math.round((performance.now() - navStart) * 10) / 10
      mark('ready')
      window.__texgraph = { ...(window.__texgraph ?? {}), lastLayoutMs, phases: { ...phase } }
      setReadyKey(shown.key)
    }
    raf = requestAnimationFrame(check)
    return () => cancelAnimationFrame(raf)
  }, [shown, initialView])

  // Node names rarely contain math; typeset any that do once the layout is on screen (debounced, so
  // rapid re-roots only typeset the view that stays).
  useEffect(() => {
    if (!readyKey) return
    const t = window.setTimeout(() => {
      const el = canvasRef.current
      if (el) typesetIn(graph, [...el.querySelectorAll('.dag-node-name')])
    }, 80)
    return () => clearTimeout(t)
  }, [readyKey, graph])

  // Hover popover (150 ms delay; stays while the pointer is over the popover itself).
  const [hover, setHover] = useState<PopoverTarget | null>(null)
  const showT = useRef<number>(0)
  const hideT = useRef<number>(0)
  const clearTimers = () => { clearTimeout(showT.current); clearTimeout(hideT.current) }
  const hideNow = useCallback(() => { clearTimeout(showT.current); clearTimeout(hideT.current); setHover(null) }, [])
  useEffect(() => () => clearTimers(), [])
  useEffect(() => { hideNow() }, [root, mode, hideNow])
  useEffect(() => {
    if (!hover) return
    const onScroll = (e: Event) => {
      if (e.target instanceof Node && document.querySelector('.dag-popover')?.contains(e.target)) return
      hideNow()
    }
    window.addEventListener('scroll', onScroll, true)
    return () => window.removeEventListener('scroll', onScroll, true)
  }, [hover, hideNow])

  const onNodeMouseEnter = useCallback<NodeMouseHandler<DagFlowNode>>((e, node) => {
    clearTimers()
    const el = e.currentTarget as HTMLElement
    showT.current = window.setTimeout(() => setHover({ id: node.id, rect: el.getBoundingClientRect() }), 150)
  }, [])
  const onNodeMouseLeave = useCallback<NodeMouseHandler<DagFlowNode>>(() => {
    clearTimeout(showT.current)
    hideT.current = window.setTimeout(() => setHover(null), 120)
  }, [])
  // Pin after the double-click window: pinning opens the pinned pane, which shrinks the canvas and
  // would move the node away from under the second click of a double-click.
  const pinT = useRef<number>(0)
  useEffect(() => () => clearTimeout(pinT.current), [])
  const onNodeClick = useCallback<NodeMouseHandler<DagFlowNode>>((e, node) => {
    hideNow()
    clearTimeout(pinT.current)
    if (e.detail > 1) return
    pinT.current = window.setTimeout(() => pin(node.id), DBL_MS)
  }, [pin, hideNow])
  const onNodeDoubleClick = useCallback<NodeMouseHandler<DagFlowNode>>((_e, node) => {
    clearTimeout(pinT.current); hideNow(); reroot(node.id)
  }, [reroot, hideNow])

  // In deps mode the root sits at the bottom: keep the bottom edge anchored when the canvas
  // height changes (e.g. the pinned pane opens or closes).
  useEffect(() => {
    const el = canvasRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    let h = el.clientHeight
    const ro = new ResizeObserver(() => {
      const nh = el.clientHeight
      const dh = nh - h
      h = nh
      if (dh === 0 || mode !== 'deps') return
      const v = rf.getViewport()
      rf.setViewport({ ...v, y: v.y + dh })
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [rf, mode])

  const onDepth = useCallback((d: number) => { navStart = performance.now(); setDepthPick({ key: rootKey, depth: d }) }, [rootKey])
  const onDirectOnly = useCallback((v: boolean) => { navStart = performance.now(); setDirectOnly(v) }, [])
  const onFit = useCallback(() => {
    const el = canvasRef.current
    if (!shown || !el || !el.clientWidth) { rf.fitView({ ...FIT, duration: 200 }); return }
    rf.setViewport(fitAll(boxesOf(shown).all, el.clientWidth, el.clientHeight, reserve()), { duration: 200 })
  }, [rf, shown, minimapOn])

  const lonely = shown && shown.key === layoutKey && shown.sub.nodeIds.length === 1
  return (
    <>
      <TopBar graph={graph} depth={depth} maxDepth={maxDepth} onDepth={onDepth} directOnly={directOnly}
        onDirectOnly={onDirectOnly} hasCycle={sub.hasCycle} />
      <div className="dag-canvas" data-testid="dag-canvas" ref={canvasRef} {...(far ? { 'data-lod': 'far' } : {})}>
        <ArrowDefs />
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodeMouseEnter={onNodeMouseEnter}
          onNodeMouseLeave={onNodeMouseLeave}
          onNodeClick={onNodeClick}
          onNodeDoubleClick={onNodeDoubleClick}
          onMoveStart={hideNow}
          onPaneClick={hideNow}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          zoomOnDoubleClick={false}
          minZoom={0.05}
          maxZoom={2.5}
        >
          <Background gap={24} size={1} className="dag-bg" />
          <Panel position="top-right" className="dag-canvas-tools">
            <button type="button" aria-label="Zoom in" title="Zoom in" onClick={() => rf.zoomIn({ duration: 150 })}>+</button>
            <button type="button" aria-label="Zoom out" title="Zoom out" onClick={() => rf.zoomOut({ duration: 150 })}>−</button>
            <button type="button" data-testid="fit-view" aria-label="Fit view" title="Fit graph to view" onClick={onFit}>FIT</button>
          </Panel>
          <Panel position="bottom-right" className="dag-mapdock">
            <button type="button" data-testid="minimap-toggle" aria-pressed={minimapOn} onClick={toggleMinimap}
              title={minimapOn ? 'Hide the minimap' : 'Show the minimap'}>{minimapOn ? 'Hide map' : 'Map'}</button>
            {minimapOn ? <MiniMap pannable zoomable className="dag-minimap" nodeClassName={minimapClass}
              nodeStrokeWidth={0} nodeBorderRadius={2} maskColor="var(--minimap-mask)" /> : null}
          </Panel>
        </ReactFlow>
        {lonely ? (
          <div className="dag-note">
            {mode === 'deps' ? 'No dependencies: this is a root result.' : 'Not used by any other result.'}
          </div>
        ) : null}
        {readyKey === layoutKey && shown ? (
          <span data-testid="dag-ready" data-root={shown.root} data-mode={mode} data-count={shown.sub.nodeIds.length} hidden />
        ) : null}
      </div>
      <Legend graph={graph} />
      {hover ? (
        <Popover graph={graph} target={hover} onEnter={() => clearTimeout(hideT.current)} onLeave={hideNow} />
      ) : null}
    </>
  )
}
