// Client-side math for DAG content (popover, pinned, node names), for books parsed with --math client
// (math left as <span class="math">\(…\)</span>) or where the prerenderer fell back. Typesetting is Agent B's
// src/math/typeset.ts; this only decides which DAG elements need it.
import type { GraphIndex } from '../data/loadGraph'
import { needsClientMath, typesetMath } from '../math/typeset'

const UNTYPESET = 'span.math:not(.typeset):not(.math-error)'

// typesetMath() collects its spans before awaiting the MathJax load, so two overlapping calls on the same
// element (React StrictMode runs effects twice; hover/pin re-runs) would both convert the same spans, and the
// second would read the already-typeset span's empty textContent and replace the math with an empty container.
// All DAG typesetting therefore runs through one queue: each call starts after the previous one has finished,
// when the spans it typeset carry `.typeset` and are skipped.
let queue: Promise<unknown> = Promise.resolve()

/** Typeset untypeset math inside each element. Resolves true if anything was typeset (callers may re-measure). */
export function typesetIn(graph: GraphIndex, els: (Element | null)[]): Promise<boolean> {
  const run = async () => {
    const todo = els.filter((el): el is Element => !!el && el.isConnected && !!el.querySelector(UNTYPESET) && needsClientMath(graph, el, true))
    try {
      for (const el of todo) if (el.isConnected) await typesetMath(el)
    } catch (e) {
      console.warn('[dag] math typesetting failed', e)
    }
    return todo.length > 0
  }
  const p = queue.then(run, run)
  queue = p.catch(() => {})
  return p
}
