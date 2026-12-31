# Design decisions (development log)

This is the running decision log kept while texgraph was built, preserved as-is for the record. "Agent A/B/C/D",
"orchestrator" and "reviewer" refer to the parallel coding agents used during development. "The test book" is a
private textbook that served as the primary test input; it is not part of this repository.

All answers from the 2026-10-23 question batch (user replied "yes" = all defaults), plus later
decisions logged by the orchestrator with a one-line rationale.

## Question batch (2026-10-23)

### Parsing
1. **Custom Python parser, no LaTeXML.** Survey: tcolorbox has no LaTeXML binding, LaTeXML gives no file/line numbers, needs Perl, slow. Book uses a small regular LaTeX subset.
2. **Math pre-rendered at parse time with MathJax in Node (SVG output).** Instant reader load and instant hover popovers.
3. **Theorem numbers counted by the parser** (one shared counter per chapter). Optional tectonic aux cross-check in tests.
4. **All `macros.tex` macros expanded server-side** before MathJax (required for the digit-named `\1`).

### Graph semantics
5. Node types: definition, theorem, proposition, lemma, corollary, example, exercise (any `\newtheorem` that is numbered, except remark-style).
6. Remarks are **not nodes**; rendered as blocks; refs inside are plain links.
7. intuition/pitfall/quant tcolorbox envs are styled callouts, not nodes; refs inside are links.
8. Unlabeled results become nodes with generated id `<type>-<number>` (e.g. `definition-1.87`), flagged in the report.
9. Refs to `sec:`, body-level `eq:`, `rem:` labels create no edge; rendered as in-text links; listed in the report as non-result refs.
10. Self-references (a proof citing its own labeled equation) are dropped and counted in the report.
11. Statement-ref edges solid, proof-ref edges dashed, with a legend.
12. Definitions are not forced to be roots.
13. Repeated refs to the same label within one result collapse to one edge (with a `count`).
14. "Used by" toggle shows the full descendant graph, same layout flipped.
15. Large ancestry: always full graph, plus a depth slider and a "direct deps only" toggle. No chapter clustering in v1.

### Reader behavior
16. Clicking a cross-ref link in prose re-roots the DAG on the target without scrolling; Cmd-click (or Ctrl-click) jumps in the text.
17. Proofs expanded by default; per-proof collapse; global "collapse all proofs" remembered.
18. The result header line is the click target that opens the DAG; body text stays selectable.
19. "Jump to in text" scrolls to and flashes the block.

### Look and feel
20. Theme follows the system, with a manual toggle.
21. System serif font stack for body text; no webfonts; no network.
22. Reader shows "Theorem 1.12 (Name)"; DAG nodes show "Thm 1.12" + name; abbreviations Def/Thm/Prop/Lem/Cor/Ex/Exr.
23. Colors: definition blue, lemma green, proposition teal, theorem orange, corollary purple, example gray.

### Environment and persistence
24. Project root `<repo root>`, git repo, CLI name `texgraph`.
25. uv project; `uv tool install -e <repo root>` puts `texgraph` on PATH. Built frontend lives in the repo (`frontend/dist`), served by the Python server.
26. Port 9000 for `texgraph serve`, 9001 for the Vite dev server; both claimed in `the local port registry`.
27. Cache at `~/.texgraph/<book folder basename>/` (`MyBook` → `~/.texgraph/MyBook/`). UI prefs (panel width, theme, proof collapse) in browser localStorage.
28. Re-parse on mtime change, checked on `serve` start and on every page load. No file watcher in v1.
29. No book library screen in v1; `texgraph list` CLI instead.
30. Bibliography not rendered; `\cite` shows `[key]`; preface rendered as an unnumbered chapter.
31. One Stacks Project chapter downloaded as a secondary corpus during development.

## Later decisions (orchestrator)

- 2026-10-23: Repo layout, JSON schema, HTML anchor conventions and store contract are fixed in `CONTRACT.md` before any agent starts, so A, B, C, D can work in parallel without touching each other's directories.
- 2026-10-23: Python server is stdlib `http.server` (ThreadingHTTPServer), not FastAPI: it only serves static files and three JSON/HTML data files.
- 2026-10-23: Vite dev mode serves mock data from `frontend/public/data/` so the UI agents never need the parser running. The Python server routes `/data/*` to the cache before falling back to `frontend/dist`, so the mock never shadows real data.
- 2026-10-23: Frontend state shared between reader and DAG lives in one zustand store (`frontend/src/state/session.ts`) written by the orchestrator; the reader agent owns the shell and panel, the DAG agent owns URL-hash sync.
- 2026-10-23 (user, mid-build): **The tool must work on any LaTeX theorem-heavy book; the test book is only the primary example.** Nothing specific to it may be hardcoded in parser or UI (env names, label prefixes, callout titles, macros, file layout). All behaviour derives from the book's own declarations; the test book numbers live only in tests. Corpus must include article-class, \ref-only, and unusual env names (axiom/claim/conjecture) plus the Stacks Project chapter.
- 2026-10-23 (Agent C, accepted): initial DAG framing keeps zoom ≥ 0.75 and frames the root (bottom-centre in deps mode, top-centre in used-by) instead of fitting a 1800 px-wide graph into a 440 px panel; "Fit" still fits everything; minimap added for orientation.
- 2026-10-23 (Agent C, accepted): pinning on single click is delayed 230 ms so a double-click (re-root) does not get swallowed by the pinned pane resizing the canvas.
- 2026-10-23 (Agent C, accepted): React Flow attribution left visible (hiding it is a Pro-only option).
- 2026-10-23 (Agent C, accepted): URL sync is a module-level singleton installed when DagPanel.tsx is imported, so a reload with a hash restores state even though the panel component is unmounted while closed.
- 2026-10-23 (Agent A, accepted): MathJax **CHTML** output instead of SVG. SVG book.html was 20 MB for the test book, CHTML 4.8 MB; fonts served from /data/fonts. `--math svg` can force SVG.
- 2026-10-23 (Agent A, accepted): one edge per (from, to), source "statement" if any occurrence is in the statement; report.self_refs_dropped is per occurrence with file+line.
- 2026-10-23 (Agent A, accepted): a labeled unnumbered remark renders "Remark" (LaTeX would print the enclosing subsection number for \ref to it).
- 2026-10-23 (Agent A, accepted): tectonic writes .log/.blg into its cwd even with --outdir, so the numbering cross-check test always compiles a COPY of the book. Never run tectonic with cwd = book dir.
- 2026-10-23 (Agent A, accepted): book.types lists only types that have at least one node. Enumerate markup carries class enum-paren/enum-rparen and data-label for "(a)"-style markers; \part renders as h1.part; images are copied to the cache and served under /data/assets/.
- 2026-10-23 (orchestrator): the Vite dev mock in frontend/public/data is now a copy of the real parser output for the test book (incl. fonts), refreshed by tools/refresh_mock.sh; tools/make_mock.py is deleted.
- 2026-10-23 (Agent A, accepted): `<span class="math">` wraps only math that was NOT typeset (fallback when node/MathJax is missing); typeset inline math is a bare `<mjx-container>`, display math sits directly in `div.equation`. Xy-pic diagrams are unsupported and render as source with a warning. mdframed `\newmdtheoremenv` is treated like `\newtheorem`.
- 2026-10-23 (Agent C, accepted): ELK runs in Web Workers (one lane for clicks, one for background prefetch of every result's default layout); warm-up at import; thoroughness 3 (≤200 nodes) / 1. Remaining first-open cost (~120–170 ms) is the reader reflowing when the panel opens.
- 2026-10-23 (orchestrator): NOT applying `content-visibility: auto` to reader blocks (C's suggestion). Offscreen sections would get estimated heights until rendered, which shifts scrollTop and breaks the pixel-exact scroll restore that the acceptance criteria require. Panel-open reflow at ~150 ms is acceptable.
- 2026-10-23 (final review, orchestrator): all 7 acceptance criteria passed on the test book (review agent, independent closure check of 15 ancestries and of all 107 nodes' direct deps against the .tex source). Defects dispatched for fixing before hand-off: parser-version in cache staleness; `serve --out/--math`, `--math` default chtml; enumitem markers "(i)"/"(a)" via per-item data-label; unclosed environments auto-closed at the next heading/sibling; initial DAG framing fits root + direct deps (whole graph when it fits at ≥0.55); minimap overlap; distinct hues for custom types and reader headers coloured like the DAG; scroll restore after layout settles and on mid-exploration reload; QED after displays flush right; wide displays scroll with a fade cue; light-theme header contrast; default panel width 38% of window.
- 2026-10-23 (Agent B, accepted): in light mode the result header TEXT is a 70%-to-black mix of the type colour (border keeps the exact DAG colour) to clear 4.5:1 contrast; dark mode uses the exact colour.
- 2026-10-23 (Agent C, accepted): initial DAG framing fits the whole graph when it fits at zoom ≥ 0.55, or at ≥ 0.45 within 80% of the neighbourhood zoom, or when ≤ 12 nodes fit at ≥ 0.35; otherwise frames root + direct neighbours at zoom 0.45–1. Minimap is toggleable (localStorage `texgraph.dag.minimap`) and the framing reserves space for it.
- 2026-10-23 (Agent A, accepted): cache staleness also keys on a parser version = format version + hash of the parser sources, so any parser change invalidates caches automatically.
- 2026-10-23 (user): public repo is https://github.com/RubberDucke825/texgraph (renamed from LaTeX-DAG). "Continue" = all ten public-release defaults accepted: MIT; fresh single-commit `main`; CONTRACT/DECISIONS kept under docs/ with paths generalized, BOOK_SURVEY/tasks private; built assets committed in `texgraph/_static`; Stacks fetched by script; optional TikZ via tectonic+dvisvgm; client-side math fallback; library page + `texgraph demo`; README screenshot from the sample book.
- 2026-10-23 (user): Claude Design output ("First pass built, CSS updated.zip") adopted as the UI: tokens/reader/panel/library stylesheets replace global.css/dag.css; custom type colours move to constant-lightness OKLCH.
- 2026-10-23 (Agent A2, accepted): Python floor is 3.12 (parser uses PEP 701 f-strings). Prerenderer = one core.mjs with two loaders (dev via node_modules, committed esbuild bundle `texgraph/prerender/prerender.bundle.mjs`, fonts in `texgraph/prerender/fonts/`). Sample book ships in the wheel as `texgraph/_examples`. Cache-name collisions get `<basename>-<sha8>`. `/book/<name>` redirects 302. pyproject author is the GitHub handle. `texgraph/_static/data/` (Vite's copy of public/data) is git-ignored and excluded from the wheel.
- 2026-10-23 (orchestrator): the public history's single commit is authored as the GitHub handle with the GitHub no-reply address, so the user's personal name/email are not published; the user's global git config is not changed.
- 2026-10-24 (Agent C, accepted; orchestrator tweak): panel.css adopted verbatim (+1 minimap-dock rule); custom type hues from a greedy OKLCH slot list via `.dag-hue-<h>` classes; node size estimates 36/72 px. Level-of-detail "far" threshold lowered from the design's 0.6 to 0.45 so node names are visible at the default first-open framing.
- 2026-10-24 (Agent A1, accepted): `texgraph.toml` config layer (config.py), class-provided theorem tables (classes.py: llncs, acmart verified against the real classes; svjour3/svmono from memory; beamer), xparse/mathtools/tcolorbox-theorem declarations, figures/tables/verbatim/quotes/bibliography (bib.py reads .bib or splices .bbl), `--math client` with automatic fallback when node is missing, optional TikZ→SVG via tectonic+dvisvgm cached under `$TEXGRAPH_HOME/_tikz/` (tikz.py). Robustness sweep over 12 arXiv papers fixed 7 crashes/mis-renders; remaining unsupported: xymatrix, TikZ inside equations.
- 2026-10-24 (Pages demo): `texgraph export` writes a static multi-book site; GitHub Pages deploys Lebl's *Basic Analysis* I & II (CC BY-SA 4.0 / CC BY-NC-SA 4.0, fetched at pinned commit e21ec52 at build time, never committed; rendering shared under CC BY-SA 4.0 with attribution in the library footer) plus the MIT sample book. PDF figures → SVG via pdftocairo; xfig .pdf_t overlays show the drawing without labels. `/api/books` urls are relative; all frontend fetches resolve against the page directory.
- 2026-10-24: `\hyperref[lab]{TEXT}` renders TEXT verbatim as one link; refs nested inside render as bare numbers and a nested ref to the same label is not counted again (fixes "Proposition Proposition Proposition" with a leaked placeholder in Lebl's `\propref`-style macros; Lebl refs_total drops 1062→625 / 522→314, edges unchanged). xfig `.pdf_t` figures render as `span.xfig` with the drawing plus absolutely positioned labels (inline styles; a span because Lebl places drawings inside paragraphs). Node `*_html` fragments in graph.json use client math (`book.fragments_math = "client"`, `book.macros` always present) while book.html stays pre-rendered: graph.json 10.9→2.1 MB (Vol I), 4.8→0.7 MB (the test book).
- 2026-10-24 (Pages demo, replaced): the demo now serves *Foundations of Mathematical Analysis* (`demo/book`), an original MIT-licensed book written for texgraph whose eleven-chapter plan follows the classical route of Rudin's *Principles of Mathematical Analysis* (text, proofs, examples and exercises are original). It is committed, so `pages.yml` no longer fetches Lebl's sources or installs poppler (the book has no figures). Every proof cites what it uses, and later chapters cite a fixed set of "spine" labels of earlier chapters, so the DAG of a late theorem reaches back to the axioms of Chapter 1.
- 2026-12-31 (user): the text comes first. A result header opens notes beside the text (`frontend/src/notes/`), listing what the statement and the proof need; the graph moved to its own full-width view, opened from the notes. This replaces decision 18's "opens the DAG" and the graph half of decision 16.
- 2026-12-31 (user): the graph opens one step from its root, and the slider adds a step at a time. The "Direct only" checkbox went, since it repeated the slider's first position. Only one-step layouts are precomputed.
- 2026-12-31: the study map (`frontend/src/map/`) shows the whole book as dots by chapter, with plain-word search, type filters and "learn first" order. Search ranks by word rarity in the browser: no model, no network.
- 2026-12-31 (user): a jump never loses your place. `jumpTo` puts the place it leaves on `places` in the session store (reading position, notes, and the study map or graph if it came from there); the "Back to …" button and the browser's Back take the last one off. Each history entry's `state.places` says how many there were. Several jumps from the same notes count as one, and a place is dropped once the reader is back at it.
