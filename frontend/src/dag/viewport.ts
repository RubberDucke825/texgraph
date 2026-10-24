// Initial framing of a laid-out DAG (pure; no React Flow).
// Rule: if the whole graph fits at zoom >= FIT_ALL_MIN (or nearly as well as the neighbourhood, or
// it is small), fit all of it. Otherwise frame the root plus
// its direct deps / dependents, zoom clamped to [NB_MIN, NB_MAX], root fully visible near the
// bottom (deps) or top (used-by). `reserveBottom` keeps that band free (the minimap sits there).
import type { Mode } from '../state/session'

export interface Box { x: number; y: number; w: number; h: number }
export interface Viewport { x: number; y: number; zoom: number }

export const FIT_ALL_MIN = 0.55
export const NB_MIN = 0.45
export const NB_MAX = 1
export const FIT_MAX = 1.1
const SMALL_N = 12        // graphs this small are always shown whole ...
const SMALL_MIN = 0.35    // ... unless that needs a zoom below this
const PAD = 0.1   // fraction of each side

const bbox = (boxes: Box[]) => {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  for (const b of boxes) { x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y); x1 = Math.max(x1, b.x + b.w); y1 = Math.max(y1, b.y + b.h) }
  return { x0, y0, w: x1 - x0, h: y1 - y0 }
}

/** Usable screen rectangle after padding and the reserved bottom band. */
function area(W: number, H: number, reserveBottom: number) {
  const left = W * PAD, top = H * PAD
  const uw = Math.max(1, W * (1 - 2 * PAD))
  const uh = Math.max(1, H - reserveBottom - top - H * PAD * 0.5)
  return { left, top, uw, uh }
}

/** Fit every box, centred; zoom in (minZoom, FIT_MAX]. */
export function fitAll(all: Box[], W: number, H: number, reserveBottom: number, minZoom = 0.05): Viewport {
  const { left, top, uw, uh } = area(W, H, reserveBottom)
  const b = bbox(all)
  const zoom = Math.max(minZoom, Math.min(FIT_MAX, uw / b.w, uh / b.h))
  return { zoom, x: left + (uw - b.w * zoom) / 2 - b.x0 * zoom, y: top + (uh - b.h * zoom) / 2 - b.y0 * zoom }
}

export function initialViewport(all: Box[], root: Box, neighbours: Box[], mode: Mode, W: number, H: number, reserveBottom: number): Viewport {
  const { left, top, uw, uh } = area(W, H, reserveBottom)
  const b = bbox(all)
  const zAll = Math.min(uw / b.w, uh / b.h)
  const nb = bbox([root, ...neighbours])
  const zoom = Math.min(NB_MAX, Math.max(NB_MIN, Math.min(uw / nb.w, uh / nb.h)))
  // Fit everything when it is readable, when it costs at most 20% zoom versus the neighbourhood
  // framing, or when the graph is small (never clip a handful of nodes).
  if (zAll >= FIT_ALL_MIN || (zAll >= NB_MIN && zAll >= zoom * 0.8) || (all.length <= SMALL_N && zAll >= SMALL_MIN)) {
    return fitAll(all, W, H, reserveBottom)
  }
  let x = left + (uw - nb.w * zoom) / 2 - nb.x0 * zoom
  // The root must be fully visible even when the neighbourhood is wider than the screen.
  const rl = root.x * zoom + x, rr = (root.x + root.w) * zoom + x
  if (rr > left + uw) x -= rr - (left + uw)
  if (rl < left) x += left - (root.x * zoom + x)
  const y = mode === 'deps' ? top + uh - (root.y + root.h) * zoom : top - root.y * zoom
  return { x, y, zoom }
}
