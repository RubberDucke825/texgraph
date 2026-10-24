import { create } from 'zustand'
import type { GraphIndex } from '../data/loadGraph'

export type Mode = 'deps' | 'usedby'

export interface SessionSnapshot {
  selectedId: string | null
  originId: string | null
  originScrollTop: number | null
  trail: string[]
  mode: Mode
  pinnedId: string | null
  panelOpen: boolean
}

export interface SessionState extends SessionSnapshot {
  graph: GraphIndex | null
  jumpRequest: { id: string; nonce: number } | null
  /** B scrolls the reader to `top` whenever this changes (set by backToOrigin / restore). */
  scrollRestore: { top: number; nonce: number } | null

  setGraph(g: GraphIndex): void
  /** Reader header click: start a new exploration rooted at id. Records the reader scroll position. */
  openFromReader(id: string, scrollTop: number): void
  /** DAG node / crumb-less navigation: make id the new root and extend the trail. */
  reroot(id: string): void
  /** Click on breadcrumb index: truncate trail and select it. */
  goToCrumb(index: number): void
  /** "Back to <origin>": root on origin, trail reset. Reader restores originScrollTop (B). */
  backToOrigin(): void
  setMode(m: Mode): void
  pin(id: string | null): void
  /** Ask the reader to scroll to + flash a block. Does not change selection. */
  jumpTo(id: string): void
  closePanel(): void
  /** Used by URL-hash sync (C) on popstate / initial load. */
  restore(s: Partial<SessionSnapshot>): void
}

export const useSession = create<SessionState>((set, get) => ({
  graph: null,
  selectedId: null,
  originId: null,
  originScrollTop: null,
  trail: [],
  mode: 'deps',
  pinnedId: null,
  panelOpen: false,
  jumpRequest: null,
  scrollRestore: null,

  setGraph: (graph) => set({ graph }),
  openFromReader: (id, scrollTop) =>
    set({ selectedId: id, originId: id, originScrollTop: scrollTop, trail: [id], pinnedId: null, panelOpen: true }),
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
    const { originId, originScrollTop, scrollRestore } = get()
    if (!originId) return
    set({
      selectedId: originId, trail: [originId], pinnedId: null,
      scrollRestore: originScrollTop == null ? scrollRestore : { top: originScrollTop, nonce: (scrollRestore?.nonce ?? 0) + 1 },
    })
  },
  setMode: (mode) => set({ mode }),
  pin: (pinnedId) => set({ pinnedId }),
  jumpTo: (id) => set((s) => ({ jumpRequest: { id, nonce: (s.jumpRequest?.nonce ?? 0) + 1 } })),
  closePanel: () => set({ panelOpen: false }),
  restore: (s) =>
    set((prev) => {
      const next = { ...prev, ...s }
      const wantsScroll = s.originScrollTop != null && next.selectedId != null && next.selectedId === next.originId
      return wantsScroll
        ? { ...s, scrollRestore: { top: s.originScrollTop!, nonce: (prev.scrollRestore?.nonce ?? 0) + 1 } }
        : s
    }),
}))

/** Snapshot of the navigable state, for URL sync and tests. */
export function snapshot(s: SessionState): SessionSnapshot {
  const { selectedId, originId, originScrollTop, trail, mode, pinnedId, panelOpen } = s
  return { selectedId, originId, originScrollTop, trail, mode, pinnedId, panelOpen }
}
