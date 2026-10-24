# src/math — client-side MathJax (`--math client`)

Books parsed with `--math client` (CONTRACT §10) keep their math as TeX:
`<span class="math">\(…\)</span>` / `<span class="math">\[…\]</span>` in `book.html` and in every node's
`statement_html` / `proof_html` / `name_html`. The browser typesets it with the bundled `mathjax-full`
(MathJax 3, CHTML output, no CDN). Everything MathJax lives in `engine.ts`, which is only reached through a dynamic
import, so it is a separate chunk and the main bundle does not grow.

## API (`typeset.ts`)

```ts
ensureMathJax(macros?: Record<string, [string, number]>): Promise<void>
typesetMath(root: Element): Promise<void>
typesetVisible(reader: HTMLElement, opts?: { onTypeset?(blocks: Element[]): void }): () => void
needsClientMath(graph: GraphIndex | null, root: ParentNode): boolean
```

- `ensureMathJax` loads the engine once. `macros` defaults to the current book's `graph.raw.book.macros` from the
  session store, so callers normally pass nothing. Only the first call's macros count. If MathJax rejects the
  macros, it falls back to none and warns in the console.
- `typesetMath(el)` typesets every `span.math` under `el`, including `el` itself. Each span keeps its place in the
  DOM, gets the `<mjx-container>` as its only child, the class `typeset`, and `data-tex` holding the TeX. A span that
  throws gets `math-error` and keeps its source. Calling it again on the same element is cheap: typeset spans are
  skipped. It resolves once the content is in the DOM and the CHTML stylesheet is updated.
  **For the DAG panel:** call `typesetMath(el)` after you put `statement_html` or `name_html` into the popover,
  the pinned pane, or a node label. You can call it unconditionally, because it does nothing when the element has
  no `span.math`, and MathJax is only loaded when there is something to typeset.
- `typesetVisible(readerScroller)` is what the Reader uses. Every top-level block of `article.book` that contains
  math is observed with an IntersectionObserver whose root margin is one viewport. Blocks are typeset in
  roughly 12 ms slices, visible ones first. About 1.5 s after the last visible work, the remaining blocks are
  typeset in document order during idle time, so the layout converges. It returns a stop function.
  It also wraps bare `\[…\]` text in `div.equation`, as `--math none` writes it, into a `span.math`.
- `needsClientMath` is true when `book.math_output === 'client'`. It is also true for a book with unknown
  `math_output` that still contains untypeset `span.math`, such as an old cache whose prerender failed.
  It is false for `math_output === 'none'`, which means the user asked for raw TeX. With its `fragments` argument
  (the DAG's `typesetIn` passes it) it is also true when `book.fragments_math === 'client'`: the book is
  prerendered but graph.json's node HTML carries TeX, which keeps graph.json small.

## Styling

`src/styles/app.css` resets the raw-TeX look of `span.math.typeset` (the span keeps its box).
This applies in the reader, in `.side-panel` and in `.dag-popover`. Inside `div.equation` the span is the grid
item and its display `<mjx-container>` gets the same margins as a bare one. Untypeset `span.math` keeps the muted monospace look
from `reader.css`.

## Fonts

The MathJax woff files are copied to `frontend/public/mathjax-fonts/`, which Vite copies to
`texgraph/_static/mathjax-fonts/`. The engine's `fontURL` is the page directory (`pageDir()` in
`src/data/loadGraph.ts`) plus `mathjax-fonts`. That gives `/mathjax-fonts` in single-book mode,
`/book/<name>/mathjax-fonts` in library mode and `/texgraph/book/<name>/mathjax-fonts` on a static site under a
subpath, so every page directory must carry a copy of `mathjax-fonts/` next to its `index.html`.

The engine's stylesheet goes first in `<head>`, so the app's CSS overrides MathJax's defaults (otherwise loading
MathJax for a popover would change the margins of the prerendered book's displays). A prerendered book's
`data/mathjax.css` was prepended earlier, so it ends up after the engine's stylesheet. Both declare the same
`@font-face` families; for a prerendered book `fontURL` is the book's `data/fonts` (the same woff files), so both
declarations point at the same URLs and client-typeset glyphs (popover, pinned pane, node names) use the fonts the
book already downloaded instead of fetching a second copy.

## Notes

- `mathjax-full/js/components/version.js` reads the version through `eval('require')` unless a global
  `PACKAGE_VERSION` exists. `ensureMathJax` sets that global before importing the engine, so no Vite `define`
  is needed.
- The engine uses `em: 16, ex: 8, containerWidth: 1280`, the same metrics as `texgraph/prerender`, so client and
  pre-rendered output look the same.
- Scroll restore: the reader restores a reading position by anchor block (`anchor=`/`off=` in the hash), not by
  raw `scrollTop`, because off-screen blocks have estimated heights (content-visibility) and, in client mode,
  blocks above may still be untypeset. Legacy hashes with only `scroll=` can be off by the height those blocks
  gained.
