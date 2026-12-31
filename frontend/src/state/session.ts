import { create } from 'zustand'
import type { GraphIndex } from '../data/loadGraph'
import type { Sort } from '../map/study'

export type Mode = 'deps' | 'usedby'

/**
 * A reading position that survives estimated block heights (the reader skips layout of off-screen blocks): the block
 * at the top of the reader, by `id` / `data-node-id` (or `~<index>` among the book's top-level blocks when it has
 * neither), and `off` = that block's top minus the reader's top, in px (≤ 0 when the block starts above the fold).
 */
export interface ReadingAnchor { id: string; off: number }

export interface StudyView { learn: string | null; picked: string | null; only: string[]; query: string; sort: Sort }

export interface Spot { top: number; anchor: ReadingAnchor | null }

export interface Place extends Spot { id: string | null; session: SessionSnapshot; map: StudyView | null }

export interface JumpFrom { id?: string | null; anchor?: ReadingAnchor | null; map?: StudyView }

export interface SessionSnapshot {
  selectedId: string | null
  originId: string | null
  originScrollTop: number | null
  /** Where originScrollTop pointed, in layout-independent form. Preferred over originScrollTop when present. */
  originAnchor?: ReadingAnchor | null
  trail: string[]
  mode: Mode
  pinnedId: string | null
  panelOpen: boolean
  graphOpen?: boolean
}

export interface SessionState extends SessionSnapshot {
  graph: GraphIndex | null
  map: StudyView | null
  graphDepth: { key: string; depth: number } | null
  places: Place[]
  locate: ((id: string | null) => Spot) | null
  jumpRequest: { id: string; nonce: number } | null
  /** B scrolls the reader to `anchor` (else `top`) whenever this changes (set by backToOrigin / restore). */
  scrollRestore: { top: number; anchor?: ReadingAnchor | null; nonce: number } | null

  setGraph(g: GraphIndex): void
  /** Reader header click: start a new exploration rooted at id. Records the reader scroll position. */
  openFromReader(id: string, scrollTop: number, anchor?: ReadingAnchor | null): void
  /** DAG node / crumb-less navigation: make id the new root and extend the trail. */
  reroot(id: string): void
  /** Click on breadcrumb index: truncate trail and select it. */
  goToCrumb(index: number): void
  /** "Back to <origin>": root on origin, trail reset. Reader restores originScrollTop (B). */
  backToOrigin(): void
  setMode(m: Mode): void
  pin(id: string | null): void
  /** Ask the reader to scroll to + flash a block. Keeps the selection and remembers the place it leaves. */
  jumpTo(id: string, from?: JumpFrom): void
  returnTo(index?: number, session?: Partial<SessionSnapshot>): void
  forgetPlaces(from?: number): void
  openMap(learn: string | null): void
  closeMap(): void
  setGraphDepth(key: string, depth: number): void
  closePanel(): void
  openGraph(): void
  closeGraph(): void
  /** Used by URL-hash sync (C) on popstate / initial load. */
  restore(s: Partial<SessionSnapshot>): void
}

export const useSession = create<SessionState>((set, get) => ({
  graph: null,
  selectedId: null,
  originId: null,
  originScrollTop: null,
  originAnchor: null,
  trail: [],
  mode: 'deps',
  pinnedId: null,
  panelOpen: false,
  graphOpen: false,
  map: null,
  graphDepth: null,
  places: [],
  locate: null,
  jumpRequest: null,
  scrollRestore: null,

  setGraph: (graph) => set({ graph }),
  openFromReader: (id, scrollTop, anchor = null) =>
    set({
      selectedId: id, originId: id, originScrollTop: scrollTop, originAnchor: anchor, trail: [id], pinnedId: null,
      panelOpen: true, graphOpen: false,
    }),
  reroot: (id) => {
    const { trail } = get()
    const next = trail[trail.length - 1] === id ? trail : [...trail, id]
    set({ selectedId: id, trail: next, pinnedId: null })
  },
  goToCrumb: (index) => {
    const { trail } = get()
    if (index < 0 || index >= trail.length) return
    set({ selectedId: trail[index], trail: trail.slice(0, index + 1), pinnedId: null })
  },
  backToOrigin: () => {
    const { originId, originScrollTop, originAnchor, scrollRestore } = get()
    if (!originId) return
    set({
      selectedId: originId, trail: [originId], pinnedId: null,
      scrollRestore: originScrollTop == null
        ? scrollRestore
        : { top: originScrollTop, anchor: originAnchor, nonce: (scrollRestore?.nonce ?? 0) + 1 },
    })
  },
  setMode: (mode) => set({ mode }),
  pin: (pinnedId) => set({ pinnedId }),
  jumpTo: (id, from = {}) => set((s) => ({
    graphOpen: false, map: null, places: leaving(s, from), jumpRequest: { id, nonce: (s.jumpRequest?.nonce ?? 0) + 1 },
  })),
  returnTo: (index = get().places.length - 1, session) => set((s) => {
    const place = s.places[index]
    if (!place) return s
    return {
      ...(session ?? place.session), places: s.places.slice(0, index), map: place.map,
      scrollRestore: { top: place.top, anchor: place.anchor, nonce: (s.scrollRestore?.nonce ?? 0) + 1 },
    }
  }),
  forgetPlaces: (from = 0) => set((s) => ({ places: s.places.slice(0, from) })),
  openMap: (learn) => set({ map: { learn, picked: null, only: [], query: '', sort: 'links' } }),
  closeMap: () => set({ map: null }),
  setGraphDepth: (key, depth) => set({ graphDepth: { key, depth } }),
  closePanel: () => set({ panelOpen: false, graphOpen: false }),
  openGraph: () => set({ graphOpen: true, graphDepth: null, pinnedId: null }),
  closeGraph: () => set({ graphOpen: false, pinnedId: null }),
  restore: (s) =>
    set((prev) => {
      const next = { ...prev, ...s }
      const wantsScroll = s.originScrollTop != null && next.selectedId != null && next.selectedId === next.originId
      return wantsScroll
        ? { ...s, scrollRestore: { top: s.originScrollTop!, anchor: s.originAnchor, nonce: (prev.scrollRestore?.nonce ?? 0) + 1 } }
        : s
    }),
}))

function leaving(s: SessionState, from: JumpFrom): Place[] {
  const id = from.id !== undefined ? from.id : s.panelOpen ? s.originId : null
  const spot = s.locate?.(id) ?? { top: 0, anchor: null }
  const place: Place = { ...spot, anchor: from.anchor ?? spot.anchor, id, session: snapshot(s), map: from.map ?? null }
  const last = s.places[s.places.length - 1]
  const sameView = !!last && !!last.map === !!place.map && !!last.session.graphOpen === !!s.graphOpen
  if (!sameView || last.id !== id || (!id && !place.map)) return [...s.places, place]
  return [...s.places.slice(0, -1), { ...place, top: last.top, anchor: from.anchor ?? last.anchor }]
}

/** Snapshot of the navigable state, for URL sync and tests. */
export function snapshot(s: SessionState): SessionSnapshot {
  const { selectedId, originId, originScrollTop, originAnchor, trail, mode, pinnedId, panelOpen, graphOpen } = s
  return { selectedId, originId, originScrollTop, originAnchor, trail, mode, pinnedId, panelOpen, graphOpen }
}
