# Data contract and conventions

This document was the shared contract between the parallel coding agents that built texgraph ("Agent A/B/C/D",
"orchestrator"). It remains the reference for the data files, JSON schema, DOM conventions, CLI and server routes.
Sections about agent ownership are historical. "The test book" is a private book used as the primary test input (not included).

Fixed by the orchestrator on 2026-10-23. Agents implement against this; if something here is
impossible, say so in your report instead of silently changing it.

## 0. Ground rules

- **The test book is read-only.** Never create, modify or move anything
  inside it (no `.aux`, no `_minted`, nothing). Any compile goes to a directory under `~/.texgraph/` or the
  scratchpad.
- Repo root: `<repo root>`. Each agent only writes inside its own directories (below).
- Ports: `texgraph serve` = **9000**, Vite dev = **9001**. Both `strictPort`. Never 3000/5173/8000/8080/5000/7000.
- No network at runtime. All JS deps bundled (MathJax from npm, not CDN).
- Python 3.13, uv. Node 24. React 18 + TypeScript + Vite. Graph: `@xyflow/react` + `elkjs`. State: `zustand`.

## 1. Repo layout and ownership

```
LaTeX-DAG/
  README.md  docs/CONTRACT.md  docs/DECISIONS.md
  schema/graph.schema.json          (orchestrator)  JSON Schema for graph.json
  tools/refresh_mock.sh             regenerates frontend/public/data from examples/sample-book
  pyproject.toml                    (orchestrator skeleton; Agent A may add deps)
  texgraph/                         (Agent A)  Python package: parser, prerender driver, CLI, server
    cli.py  server.py  parser/...  prerender/prerender.mjs
  tests/parser/                     (Agent A)  pytest for the parser, run against the test book + tests/corpus
  tests/corpus/                     (Agent D)  hand-written .tex edge cases + expected.json per case
  tests/corpus/stacks/              (Agent D)  one Stacks Project chapter (downloaded once)
  e2e/                              (Agent D)  Playwright (Node) end-to-end tests, own package.json
  frontend/                         Vite app
    package.json vite.config.ts     (orchestrator; agents may add deps, tell orchestrator)
    public/data/{graph.json,book.html,report.json,mathjax.css}   mock data (orchestrator)
    src/types/graph.ts              (orchestrator)  TS types mirroring the schema
    src/state/session.ts            (orchestrator)  zustand store: the B/C seam
    src/data/loadGraph.ts           (orchestrator)  fetches /data/*, builds indexes
    src/app/                        (Agent B)  App shell, split pane, theme, header
    src/reader/                     (Agent B)  Reader pane
    src/dag/                        (Agent C)  DagPanel and everything inside it
    src/styles/                     (B owns global.css; C owns dag.css)
```

## 2. Data files served at `/data/`

| Path | Content |
|---|---|
| `/data/graph.json` | the graph, schema below |
| `/data/book.html` | an HTML **fragment** (no `<html>/<body>`): the whole rendered book, anchor conventions in §4 |
| `/data/report.json` | parse report (§3.3) |
| `/data/mathjax.css` | CSS emitted by MathJax SVG output (needed for the pre-rendered math) |
| `/api/status` | `{"book":..., "parsed_at":..., "stale": bool}`; GET triggers an mtime check and a re-parse if stale, then returns |

In Vite dev these come from `frontend/public/data/` (mock). In `texgraph serve` they come from
`~/.texgraph/<book>/` and take precedence over anything in `frontend/dist`.

## 3. graph.json (schema in `schema/graph.schema.json`)

### 3.1 Top level
```json
{
  "schema_version": 1,
  "book": {
    "name": "MyBook",                          // cache dir basename
    "path": "/path/to/MyBook",
    "main_file": "main.tex",
    "title": "Title TBD",
    "parsed_at": "2026-10-23T18:00:00Z",
    "source_files": [{"path": "courses/measure-theory.tex", "mtime": 1761000000.0}],
    "types": {                                  // every numbered theorem-like env found
      "theorem": {"display": "Theorem", "abbrev": "Thm", "counter": "theorem", "numbered": true},
      "definition": {"display": "Definition", "abbrev": "Def", "counter": "theorem", "numbered": true}
    }
  },
  "nodes": [ ...Node ],
  "edges": [ ...Edge ]
}
```
Node types that appear in `nodes` are exactly the numbered ones in `book.types` (remark-style
unnumbered envs are rendered but are not nodes; see DECISIONS 6).

### 3.2 Node
```json
{
  "id": "thm:mt-indep-equiv",      // primary \label, or "<type>-<number>" if unlabeled
  "type": "theorem",               // key into book.types
  "number": "1.12",                // as LaTeX would print it; "" for unnumbered
  "name_tex": "Equivalent characterizations of independence",   // optional title, "" if none
  "name_html": "<span>…pre-rendered title…</span>",
  "name_text": "Equivalent characterizations of independence",  // plain text fallback, math as TeX source
  "statement_tex": "…raw LaTeX of the environment body…",
  "statement_html": "<div class=\"statement\">…pre-rendered…</div>",
  "proof_tex": "…raw LaTeX of the proof body, or null…",
  "proof_html": "…or null…",
  "labels": ["thm:mt-indep-equiv", "eq:mt-indep-lemma"],   // every label that resolves to this node
  "unlabeled": false,
  "location": {
    "file": "courses/measure-theory.tex",
    "line": 1340,                                // 1-based line of \begin{...}
    "chapter": "1", "section": "1.6",            // numbers; "" if none
    "section_title": "Product Measures and Independence",
    "anchor": "thm:mt-indep-equiv"               // id attribute of the block in book.html (== id)
  }
}
```

### 3.3 Edge
```json
{ "from": "lem:mt-independence-lemma", "to": "thm:mt-indep-equiv", "source": "proof", "count": 2 }
```
`from` is the **dependency**, `to` is the result that uses it (edge direction = flow of logic).
`source` is `"statement"` if any ref sits in the statement, else `"proof"`. **One edge per
(from, to)**; `count` = number of ref occurrences. No self-edges. Cycles may exist (report them);
the UI must not hang on them.

### 3.4 report.json
```json
{
  "counts": {"nodes": 107, "edges": 202, "refs_total": 370, "refs_to_nodes": 318, "refs_resolved_pct": 98.4},
  "unresolved_refs": [{"label": "thm:nope", "file": "courses/x.tex", "line": 12, "context": "proof", "in_node": "thm:a"}],
  "unlabeled_results": [{"id": "definition-1.87", "type": "definition", "file": "...", "line": 4630}],
  "non_result_refs": [{"label": "sec:mt-bm", "kind": "section|equation|remark|other", "file": "...", "line": 10, "in_node": "thm:a"}],
  "self_refs_dropped": [{"node": "thm:mt-bm-laplace", "label": "eq:...", "file": "...", "line": 4751}],
  "cycles": [["thm:a", "lem:b", "thm:a"]],
  "warnings": [{"file": "...", "line": 3, "message": "unknown command \\foo rendered as source"}]
}
```

## 4. book.html anchor conventions

Fragment, UTF-8, no scripts. Math is pre-rendered MathJax **CHTML** (`<mjx-container class="MathJax" jax="CHTML" [display="true"]>`;
SVG was 20 MB for the test book vs 4.8 MB for CHTML). The woff fonts live in the cache dir and are served at `/data/fonts/`;
`/data/mathjax.css` references them. `--math svg|chtml|none` on the CLI overrides.
Every `\label` becomes an `id` somewhere. Structure:

```html
<article class="book">
  <h1 class="chapter" id="ch:sequences" data-number="1">Sequences and Limits</h1>   <!-- \chapter* has no data-number -->
  <h2 class="section" id="sec:mt-spaces" data-number="1.1">Measure Spaces</h2>
  <h3 class="subsection" id="auto-sub-3" data-number="1.1.1">Generated σ-algebras</h3>
  <p>…prose…</p>

  <section class="result result-theorem" id="thm:mt-indep-equiv" data-node-id="thm:mt-indep-equiv" data-type="theorem" data-number="1.12">
    <header class="result-header">
      <span class="result-kind">Theorem</span> <span class="result-number">1.12</span>
      <span class="result-name">(Equivalent characterizations of independence)</span>
    </header>
    <div class="result-body">…statement_html inner content…</div>
  </section>

  <div class="proof" data-for="thm:mt-indep-equiv">
    <div class="proof-header">Proof.</div>            <!-- or the optional title, e.g. "Proof sketch." -->
    <div class="proof-body">…</div>                   <!-- ends with <span class="qed">□</span> -->
  </div>

  <div class="remark" id="rem:mt-bm-exists">          <!-- unnumbered theorem-like env; id only if labeled -->
    <span class="remark-kind">Remark</span> <span class="remark-name">(Existence)</span> …
  </div>

  <aside class="callout callout-intuition"><div class="callout-title">Intuition: One-line hook</div>…</aside>
  <aside class="callout callout-pitfall">…</aside>

  <div class="equation" id="eq:mt-bm-cov" data-number="(1.3)"><mjx-container …></mjx-container><span class="eqno">(1.3)</span></div>

  <ol class="enum" type="a">…</ol>   <!-- enumitem label=(\alph*) → type="a"; (\roman*) → type="i"; start → start="5" -->

  <a class="xref" href="#thm:mt-indep-equiv" data-label="thm:mt-indep-equiv" data-node-id="thm:mt-indep-equiv" data-kind="result">Theorem 1.12</a>
  <a class="xref" href="#eq:mt-bm-cov" data-label="eq:mt-bm-cov" data-node-id="" data-kind="equation">(1.3)</a>
  <a class="xref" href="#sec:mt-bm" data-label="sec:mt-bm" data-node-id="" data-kind="section">Section 1.11</a>
  <a class="xref xref-unresolved" data-label="thm:nope" data-node-id="" data-kind="unresolved">??</a>
  <span class="tex-unknown" title="\foo not supported">\foo{bar}</span>   <!-- graceful fallback -->
</article>
```
Rules: `data-node-id` on an xref is non-empty iff the label resolves to a node (equation labels inside a
result resolve to that result, so an `\eqref` to such a label has `data-kind="equation"` **and** a
non-empty `data-node-id`). Cross-refs inside math (e.g. `\cref` inside `\text{}`) are rendered by MathJax
`\href{#id}{…}`; the reader treats any `<a>` inside an `mjx-container` whose href starts with `#` like an xref.
Reader text for xrefs follows cleveref `[capitalise,noabbrev]`: "Theorem 1.12", "Definition 1.3", "Section 1.2", "(1.3)" for eqref,
and for multi-label `\cref{a,b}`: "Theorems 1.12 and 1.13" → two `<a>`s inside the text.

## 5. Frontend seam: `src/state/session.ts` (zustand)

```ts
interface SessionState {
  graph: GraphIndex | null;            // from loadGraph()
  selectedId: string | null;           // current DAG root (sink)
  originId: string | null;             // the result the user started from ("Back to …")
  originScrollTop: number | null;      // reader scrollTop recorded when origin was set
  trail: string[];                     // breadcrumb path, trail[0] === originId
  mode: 'deps' | 'usedby';
  pinnedId: string | null;             // node whose statement is pinned in the panel
  panelOpen: boolean;
  jumpRequest: { id: string; nonce: number } | null;   // reader scrolls+flashes when this changes

  // actions
  openFromReader(id: string, scrollTop: number): void;   // B calls on header click: sets origin+selected, trail=[id], panelOpen=true
  reroot(id: string): void;            // C calls: selected=id, trail push (dedupe if already last)
  goToCrumb(index: number): void;      // trail truncated to index+1, selected = trail[index]
  backToOrigin(): void;                // selected=origin, trail=[origin]; B restores originScrollTop
  setMode(m): void; pin(id|null): void; jumpTo(id): void; closePanel(): void;
  restore(partial): void;              // C's URL-hash sync uses this on popstate
}
```
The orchestrator ships a working implementation; B and C only consume it. C owns URL hash sync
(`#node=<id>&origin=<id>&trail=a,b,c&mode=deps`), pushing on reroot/goToCrumb/backToOrigin, restoring on popstate.
B owns reader scroll restore: when `selectedId` becomes `originId` via backToOrigin, scroll to `originScrollTop`.
`src/data/loadGraph.ts` exports `loadGraph(): Promise<GraphIndex>` with `byId`, `deps(id)`, `dependents(id)`,
`ancestors(id)` (BFS, cycle-safe), `descendants(id)`.

## 6. CLI (Agent A)

```
texgraph parse <book-dir|main.tex> [--force] [--out DIR]   # parse → ~/.texgraph/<name>/{graph.json,book.html,report.json,mathjax.css,meta.json}
texgraph serve <book-dir|main.tex> [--port 9000] [--no-open] [--force]   # parse if stale, serve frontend/dist + /data, open browser
texgraph report <book-dir>            # print parse report summary
texgraph list                         # list cached books
```
Main file detection: `main.tex` if present, else the single `.tex` containing `\documentclass`.
Staleness: any `.tex/.sty/.bib` reachable from main changed mtime vs `meta.json` → re-parse.
Pre-rendering: Python collects the deduplicated math expressions (plus the expanded macro list) as JSON, runs
`node texgraph/prerender/prerender.mjs` once (uses `mathjax-full` from `frontend/node_modules`), and splices the
typeset CHTML back into book.html and the node fields; emits `mathjax.css` and copies the fonts. If `node` is
missing: warn, keep TeX in `<span class="math">`.

## 7. Acceptance criteria (verbatim from the brief)
- On the test book, ≥95% of reference commands resolve to a node; every unresolved one in the report with file+line.
- Every theorem-like environment in the test book renders with readable math.
- Clicking any result renders its full ancestry DAG in < 500 ms.
- After navigating 5+ nodes, "Back to original" restores both DAG root and exact reader scroll position.
- Panel width adjustable, persists across reloads.
- No single malformed environment prevents the rest of the book from loading.
- No files inside the test book folder are created or modified.

## 8. DOM test ids (B and C must set these; D's Playwright tests rely on them)

| `data-testid` | Element | Owner |
|---|---|---|
| `reader` | the scrollable reader container (its `scrollTop` is the reading position) | B |
| `divider` | the draggable split handle | B |
| `notes-panel` | the side panel beside the text (absent from DOM when closed); `divider` resizes it | B |
| `notes` | the notes on one result: `data-root` = its id, `data-mode` = `deps` or `usedby` | B |
| `note-item` | one result listed in the notes (carries `data-node-id`); opens in place | B |
| `notes-deps`, `notes-usedby`, `notes-graph`, `notes-learn`, `notes-back` | controls in the notes | B |
| `dag-panel` | the full-width graph view (absent from DOM when closed) | B wraps C |
| `return`, `return-dismiss` | in the reader after a jump (absent otherwise): back to the place it left, or stay | B |
| `map-toggle`, `display-menu` | header buttons: the study map; the menu that holds the two toggles below | B |
| `theme-toggle`, `proofs-toggle` | header buttons | B |
| `proof-toggle` | per-proof collapse button (inside each `.proof`) | B |
| `dag-canvas` | the React Flow wrapper | C |
| `dag-node` | each rendered node; also carries `data-node-id`, `data-direct="true"` on direct deps of the root, `data-root="true"` on the root | C |
| `dag-edge` | each edge; carries `data-source="statement|proof"` | C |
| `crumb` | each breadcrumb (carries `data-node-id`) | C |
| `back-to-origin` | the "Back to …" button (absent while the root is the origin) | C |
| `mode-toggle` | deps / used-by switch | C |
| `depth-slider`, `fit-view` | controls; the slider starts at 1, the direct dependencies | C |
| `popover` | hover statement popover (portal) | C |
| `pinned` | pinned statement area; inside it `reroot`, `jump-to-text`, `unpin` buttons | C |
| `dag-ready` | an element (can be hidden) whose `data-root` equals the current root id **after** layout has rendered; tests wait for it | C |

`window.__texgraph = { lastLayoutMs: number }` is set by C after each layout (for the < 500 ms check).

## 9. Store addition (orchestrator, 2026-10-23)

`scrollRestore: { top: number; nonce: number } | null` is set by `backToOrigin()` (and by `restore()` when it
receives an `originScrollTop` together with `selectedId === originId`). B scrolls the reader to `top` whenever
`scrollRestore` changes. The URL hash also carries `scroll=<originScrollTop>` so a reload keeps it.

## 10. Public release additions (2026-10-23)

**Repo**: https://github.com/RubberDucke825/texgraph (public). Package and CLI stay `texgraph`.

**Build output**: Vite builds into `texgraph/_static/` (committed, shipped in the wheel; `FRONTEND_DIST` points there).
The prerenderer is bundled by esbuild into `texgraph/prerender/prerender.bundle.mjs` (MathJax inlined, committed), so a
`uv tool install git+https://github.com/RubberDucke825/texgraph` needs only Python + `node`; `frontend/node_modules`
is used only as a dev fallback.

**Math modes** (`--math`): `chtml` (default) | `svg` | `client` | `none` | `auto`. `client` = no pre-render: math stays
as `<span class="math">\(…\)</span>` / `<span class="math">\[…\]</span>` in book.html and node fields, `book.macros`
(name → [body, nargs], already expanded of nested user macros where possible) and `book.math_output="client"` are set,
and the frontend typesets in the browser with its bundled MathJax (lazy, per visible section; popover/pinned on demand).
If `node` is missing, the CLI falls back to `client` with a warning instead of leaving raw TeX.

**Library mode**: `texgraph serve` with no book = library. Routes: `/` library page; `/book/<name>/` the app for a cached
book (SPA fallback under that prefix); `/book/<name>/data/*` its data files; `/api/books` → JSON array of
`{name, path, title, parsed_at, counts:{nodes,edges,unresolved}, url:"book/<name>/"}` (url RELATIVE, resolved
against the page); `/api/site` → `{title, notice_html, generated_at, generator}`; `/api/status?book=<name>`; the same
three endpoints also under `/book/<name>/api/`. The frontend resolves `data` and `api` relative to the page directory
(`pageDir()` in `src/data/loadGraph.ts`), so the same build works at `/`, `/book/<name>/` and under a subpath such as
GitHub Pages' `/texgraph/`.
Single-book mode (`texgraph serve <book>`) keeps `/` and `/data/*` for that book and ALSO exposes `/api/books`,
`/library` and `/book/<name>/…` for the other cached books. `texgraph demo` parses and serves `examples/sample-book`.
Frontend: `dataBase()` in `src/data/loadGraph.ts` picks `/data` or `/book/<name>/data` from the pathname; the library
page renders when the pathname is `/library` or when it is `/` and `/data/graph.json` returns 404.

**Book config override** (`texgraph.toml`, searched in the book dir, then `~/.texgraph/<name>/config.toml`, or `--config`):
```toml
main = "paper.tex"                     # optional
exclude = ["old/*.tex"]                # globs relative to the book
macro_files = ["extra-macros.sty"]
ref_commands = ["ref", "cref", "Cref", "eqref", "autoref", "hyperref", "nameref", "vref", "crefrange", "labelcref"]
ignore_envs = ["tikzpicture"]          # rendered as source without warnings

[types.claim]                          # add or override a theorem-like type
display = "Claim"
abbrev = "Clm"
counter = "theorem"
numbered = true

[callouts]                             # envs rendered as callouts (not nodes); value = title prefix
intuition = "Intuition"
warning = "Warning"
```
Declarations found in the book always apply; config adds to or overrides them.

**Design hand-off**: `frontend/design/` holds the Claude Design stylesheets and mockups; `src/styles/tokens.css` is the
token file (import it before everything else). `reader.css` replaces `global.css`, `panel.css` replaces `dag.css`,
`library.css` is for the library page. Class names/test ids are unchanged; new optional hooks (`.dag-where`,
`.dag-canvas-tools`, `.dag-mapdock`, `.dag-legend-group`, `.dag-legend-sep`, `.dag-canvas[data-lod="far"]` below zoom
0.6, `.dag-crumb-wrap/.dag-crumb-sep`, `.dag-mode span.on`, `.dag-mm/.dag-mm-root`, `.dag-type-dyn` with `--dag-hue`,
`.dag-edge-back`, `.dag-node-pinned`) are listed at the top of panel.css. Custom type colours are
`oklch(var(--dyn-l) var(--dyn-c) <hue>)`; `injectTypeColors` emits `--result-color` in that form.

**Tests**: Tests against the test book are kept out of the repository. CI runs on the
corpus and `examples/sample-book` only. `tools/check_public.sh` greps the tree for private strings before any push.

## 11. Static export (2026-10-24)

`texgraph export --manifest demo/site.toml --out DIR` (or `texgraph export BOOK --out DIR`) writes a fully static site:
root = library (`index.html` + assets, `api/books`, `api/site`, `.nojekyll`), each book under `book/<name>/` with its own
copy of the app, `data/`, and `api/`; single-book exports put `data/` and `api/` at the root and add `library.html`.
PDF figures are converted to SVG with `pdftocairo` when available. `.github/workflows/pages.yml` builds the demo
(*Foundations of Mathematical Analysis*, the original MIT-licensed book in `demo/book`) and deploys it to GitHub Pages.

## 12. Fragments and figures (2026-10-24)

- Node `statement_html`, `proof_html`, `name_html` carry CLIENT math (`<span class="math">\(…\)</span>`, cross-refs inside
  math as `\href{#id}{…}`); `book.fragments_math = "client"` and `book.macros` are set (except `--math none`). The
  frontend typesets popover, pinned and node-name fragments on demand. book.html stays pre-rendered.
- `\hyperref[lab]{TEXT}` → one `<a class="xref">` to lab; refs nested in TEXT render as bare text; `\ref*` →
  `<span class="xref-nolink">`.
- xfig figures: `span.xfig` (style `--w`/`--h` in pt) > `img.graphic` + `span.xfig-label[data-align]` with inline
  `left`, `top:calc(…% − 10em)`, optional `transform`/`color`, and a 10em `span.xfig-strut` baseline strut. CSS must
  not set top/bottom/transform on `.xfig-label`.
- Reading position: the URL hash also carries `anchor=<block id | ~index>&off=<px>`; restores move that block back to
  `off` px below the reader top (`scroll=` kept as fallback). Reader blocks use `content-visibility: auto`.
