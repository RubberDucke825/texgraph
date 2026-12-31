// URL hash <-> session store sync.
// Format: #node=<id>&origin=<id>&trail=<id>,<id>&mode=deps|usedby&view=graph&scroll=<int>&anchor=<id>&off=<int>
// (anchor/off: the reading position in layout-independent form, see ReadingAnchor; scroll is the fallback.)
// Each id is encodeURIComponent-ed (so ':' -> %3A and ',' inside an id -> %2C).
import { useEffect } from 'react'
import { useSession, type Mode, type ReadingAnchor, type SessionSnapshot, type SessionState } from '../state/session'

export interface HashState {
  node: string
  origin: string | null
  trail: string[]
  mode: Mode
  graph: boolean
  scroll: number | null
  anchor: ReadingAnchor | null
}

export function encodeHash(
  s: Pick<SessionSnapshot, 'selectedId' | 'originId' | 'trail' | 'mode' | 'originScrollTop' | 'originAnchor' | 'panelOpen' | 'graphOpen'>,
): string {
  if (!s.panelOpen || !s.selectedId) return ''
  const enc = encodeURIComponent
  const parts = [`node=${enc(s.selectedId)}`]
  if (s.originId) parts.push(`origin=${enc(s.originId)}`)
  if (s.trail.length) parts.push(`trail=${s.trail.map(enc).join(',')}`)
  parts.push(`mode=${s.mode}`)
  if (s.graphOpen) parts.push('view=graph')
  if (s.originScrollTop != null) parts.push(`scroll=${Math.round(s.originScrollTop)}`)
  if (s.originAnchor) parts.push(`anchor=${enc(s.originAnchor.id)}`, `off=${Math.round(s.originAnchor.off)}`)
  return '#' + parts.join('&')
}

export function parseHash(hash: string): HashState | null {
  const h = hash.startsWith('#') ? hash.slice(1) : hash
  if (!h) return null
  const kv = new Map<string, string>()
  for (const part of h.split('&')) {
    const i = part.indexOf('=')
    if (i > 0) kv.set(part.slice(0, i), part.slice(i + 1))
  }
  const dec = (v: string) => { try { return decodeURIComponent(v) } catch { return v } }
  const node = kv.get('node')
  if (!node) return null
  const trail = (kv.get('trail') ?? '').split(',').filter(Boolean).map(dec)
  const scroll = kv.has('scroll') ? Number(kv.get('scroll')) : NaN
  const off = kv.has('off') ? Number(kv.get('off')) : 0
  const anchor = kv.get('anchor')
  return {
    node: dec(node),
    origin: kv.has('origin') ? dec(kv.get('origin')!) : null,
    trail,
    mode: kv.get('mode') === 'usedby' ? 'usedby' : 'deps',
    graph: kv.get('view') === 'graph',
    scroll: Number.isFinite(scroll) ? scroll : null,
    anchor: anchor ? { id: dec(anchor), off: Number.isFinite(off) ? off : 0 } : null,
  }
}

function toSnapshot(h: HashState): Partial<SessionSnapshot> {
  const trail = h.trail.length ? h.trail : [h.origin ?? h.node]
  if (trail[trail.length - 1] !== h.node) trail.push(h.node)
  return {
    selectedId: h.node,
    originId: h.origin ?? trail[0],
    trail,
    mode: h.mode,
    originScrollTop: h.scroll,
    originAnchor: h.anchor,
    pinnedId: null,
    panelOpen: true,
    graphOpen: h.graph,
  }
}

const urlOf = (hash: string) => location.pathname + location.search + hash

declare global { interface Window { __texgraphUrlSync?: () => void } }

/** Idempotent: installs one global store<->hash sync. Returns an uninstaller. */
export function installUrlSync(): () => void {
  if (typeof window === 'undefined') return () => {}
  if (window.__texgraphUrlSync) return window.__texgraphUrlSync

  let ready = false        // no hash writes until the initial hash has been applied
  let applying = false     // true while we push hash state into the store

  const apply = (partial: Partial<SessionSnapshot>) => {
    applying = true
    try { useSession.getState().restore(partial) } finally { applying = false }
  }

  const fromHash = () => {
    const h = parseHash(location.hash)
    apply(h ? toSnapshot(h) : { panelOpen: false, graphOpen: false, pinnedId: null })
  }

  const init = () => {
    if (ready) return
    ready = true   // set first: restore() notifies subscribers synchronously (re-entrancy guard)
    if (parseHash(location.hash)) fromHash()
  }

  const navChanged = (a: SessionState, b: SessionState) =>
    a.selectedId !== b.selectedId || a.originId !== b.originId || a.panelOpen !== b.panelOpen || a.graphOpen !== b.graphOpen ||
    a.trail.length !== b.trail.length || a.trail.some((t, i) => t !== b.trail[i])

  const unsub = useSession.subscribe((s, prev) => {
    if (!ready) { if (s.graph) init(); return }
    if (applying) return
    const left = s.places.length > prev.places.length
    const recount = s.places.length !== prev.places.length
    const nav = navChanged(s, prev)
    if (!nav && !recount && s.mode === prev.mode && s.originScrollTop === prev.originScrollTop && s.originAnchor === prev.originAnchor) return
    const hash = encodeHash(s)
    const same = hash === location.hash
    if (same && !recount) return
    const entry = { places: s.places.length }
    if (left || (nav && !same)) history.pushState(entry, '', urlOf(hash))
    else history.replaceState(entry, '', urlOf(hash))
  })

  const onPop = (e: PopStateEvent) => {
    if (!ready) return
    fromHash()
    applying = true
    try { useSession.getState().returnTo((e.state as { places?: number } | null)?.places ?? 0, {}) } finally { applying = false }
  }
  window.addEventListener('popstate', onPop)
  if (useSession.getState().graph) init()

  const uninstall = () => {
    unsub()
    window.removeEventListener('popstate', onPop)
    window.__texgraphUrlSync = undefined
  }
  window.__texgraphUrlSync = uninstall
  return uninstall
}

/**
 * Hook form. Safe to call from several components (App and DagPanel): the sync is a global
 * singleton that stays installed for the page lifetime, so unmounting DagPanel does not stop it.
 */
export function useUrlSync(): void {
  useEffect(() => { installUrlSync() }, [])
}
