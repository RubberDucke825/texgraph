# texgraph end-to-end tests (Playwright)

Black-box browser tests written against `CONTRACT.md` only: the DOM test ids of §8,
the `book.html` classes of §4 and `window.__texgraph.lastLayoutMs`. Every expected
node set (ancestors, descendants, direct deps) is computed in the test from
`/data/graph.json`, never read back from the UI.

## Setup (once)

```
cd e2e
npm install
npx playwright install chromium
```

## Against the mock (Vite dev server, port 9001)

```
cd e2e
npx playwright test
```

With `BASE_URL` unset, the config starts `npm run dev -- --host 127.0.0.1` in `../frontend`
(or reuses a dev server already listening on http://127.0.0.1:9001) and the app reads the mock
data in `frontend/public/data/`. The library specs skip there (no `/api/books`).

## Against the real app (`texgraph serve`)

```
uv run texgraph serve examples/sample-book --no-open --port 9000        # terminal 1
cd e2e && BASE_URL=http://127.0.0.1:9000 npx playwright test             # terminal 2
```

The library and client-math specs need two more servers. CI starts all three
(`.github/workflows/ci.yml`):

```
uv run texgraph serve examples/sample-book --math client --out /tmp/tg-client --no-open --port 9001
TEXGRAPH_HOME=$(mktemp -d) uv run texgraph serve --no-open --port 9002     # library mode, empty cache
cd e2e && BASE_URL=http://127.0.0.1:9000 CLIENT_MATH_BASE_URL=http://127.0.0.1:9001 \
  EMPTY_LIBRARY_BASE_URL=http://127.0.0.1:9002 npx playwright test
```

## Stress case (229-node synthetic book, `tests/corpus/wide`)

`stress.spec.ts` is skipped unless `WIDE_BASE_URL` is set. With the real parser:

```
uv run texgraph serve tests/corpus/wide --port 9002 --no-open
cd e2e && WIDE_BASE_URL=http://127.0.0.1:9002 npx playwright test stress.spec.ts
```

Without the parser (UI performance only), serve a frontend build with `/data/*` fabricated
from `tests/corpus/wide/expected.json`:

```
(cd frontend && npx vite build --outDir /tmp/texgraph-dist)
python3 -I e2e/synthetic_server.py --dist /tmp/texgraph-dist --case tests/corpus/wide --port 9002
cd e2e && WIDE_BASE_URL=http://127.0.0.1:9002 npx playwright test stress.spec.ts
```

Any free port works; the ones above are only examples.

## Specs

| File | Tests | Covers |
|---|---|---|
| `reader.spec.ts` | 10 | one `section.result` per node; header click opens the notes without moving `reader.scrollTop`; plain xref click moves the notes without scrolling; Cmd/Ctrl-click jumps and adds `.flash`; global and per-proof collapse; theme toggle flips `html[data-theme]`; proof chevron (`aria-expanded`, `.collapsed`, rotated `::before`); header hover reveals "What it needs" (`::before` opacity); enumerate markers such as "(i)" drawn by `li[data-label]::before` |
| `dag.spec.ts` | 12 | "See as graph" to rendered DAG < 500 ms measured in-page (CONTRACT 7); node set = root + ancestors; `data-direct` / `data-root`; one `dag-edge` per induced edge with `data-source`; `lastLayoutMs` < 500; hover popover; pin / unpin; reroot adds a crumb; opens one step deep, each slider step adds a layer, a new root starts at one step again; used-by = root + descendants; fit-view |
| `navigation.spec.ts` | 4 | open with the reader scrolled, reroot 6 times, scroll the reader away, Back to origin restores root and the exact `scrollTop`; history Back/Forward; reload with hash keeps root, trail, panel; crumb click truncates |
| `map.spec.ts` | 7 | the study map: one dot per result, type filters, plain-word search, sorting, learn-first order, ways back to the text and graph |
| `return.spec.ts` | 9 | every jump (notes, text link, study map, graph) can be undone by the button or the browser's Back: exact place, same notes, same study step, same slider position; nested jumps; dismissing |
| `panel.spec.ts` | 6 | dragging `divider` by 150 px changes the panel width by 150 ± 10, which persists across reload (± 2 px); Escape goes graph → notes → text; notes split statement and proof, open in place, start step-by-step learning; phone layout |
| `library.spec.ts` | 6 | `GET /api/books` fields (CONTRACT §10); `/library` has one `book-row` per cached book with an Open link to `/book/<name>/`; Open loads the reader from `/book/<name>/data`; reload under `/book/<name>/`; empty state ("No books yet") on `/` and `/library` with an empty cache |
| `client-math.spec.ts` | 3 | `--math client`: `book.math_output` and `book.macros` set, raw TeX in book.html; math in the reader viewport ends up as `span.math.typeset > mjx-container` with no errors; popover and pinned statements typeset on demand |
| `stress.spec.ts` | 2 | wide graph: all 224 ancestry nodes rendered, `lastLayoutMs` < 2000; used-by from a foundation definition |

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `BASE_URL` | Vite on `http://127.0.0.1:9001` | app under test; when set, no web server is started |
| `CLIENT_MATH_BASE_URL` | unset (client-math skipped) | a `texgraph serve <book> --math client` |
| `EMPTY_LIBRARY_BASE_URL` | unset (empty-state tests skipped) | a `texgraph serve` in library mode with no cached books |
| `WIDE_BASE_URL` | unset (stress skipped) | app serving `tests/corpus/wide` |
| `DAG_ROOT` | the node with the deepest dependency chain | root for `dag.spec.ts` |
| `USEDBY_ROOT` | the node with the most descendants | root for the used-by test |
| `NAV_ORIGIN` | node with the deepest dependency chain | origin for `navigation.spec.ts` |
| `WIDE_ROOT` | `thm:wide-main` | root for `stress.spec.ts` |
| `EXPECT_NODES` | unset | if set, the book must have exactly this many results |
| `EXPECT_ANCESTRY` | unset | if set, `DAG_ROOT` plus its ancestors must be exactly this many nodes |

## Any book

No spec hard-codes a book: roots default to nodes chosen from `graph.json`, and book-specific
numbers are only asserted through `EXPECT_NODES` / `EXPECT_ANCESTRY`. To run the suite on
another book, e.g. a case from `tests/corpus`:

```
uv run texgraph serve tests/corpus/cref-multi --port 9003 --no-open
cd e2e && BASE_URL=http://127.0.0.1:9003 npx playwright test
```

`navigation.spec.ts` skips books whose longest dependency chain is shorter than 7 nodes, and the
enumerate test skips books without labelled enumerate items.

## Notes

- The panel opens zoomed on the root, so other nodes can be outside the visible canvas.
  Before pointing at a DAG node, the tests press `fit-view` if the node's centre is not
  hit-testable (`ensureClickable` in `helpers.ts`), as a user would.
- `workers: 1` so the layout-time assertions do not compete with parallel browsers.
- The mode toggle is driven by test id only; `toggleMode` copes with a button, a
  select, a checkbox, or a group containing a "Used by" button.
