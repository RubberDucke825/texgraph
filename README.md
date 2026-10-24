# texgraph

[![CI](https://github.com/RubberDucke825/texgraph/actions/workflows/ci.yml/badge.svg)](https://github.com/RubberDucke825/texgraph/actions/workflows/ci.yml)

**Read a LaTeX math book as a web page, and see what every theorem depends on.**

texgraph turns a theorem-heavy LaTeX document (a textbook, lecture notes, a thesis, a paper) into
a local interactive reader. Click any result and a side panel shows the full DAG of results it
depends on, all the way back to definitions, with statements on hover. Dependencies come only from
the explicit `\ref`/`\cref`/`\eqref`/… commands in a result's statement or proof; nothing is inferred.

**Live demo:** https://rubberducke825.github.io/texgraph/ is a library with Jiří Lebl's
*Basic Analysis: Introduction to Real Analysis*, Volumes I and II.
Lebl's book ([jirka.org/ra](https://www.jirka.org/ra/)) is rendered from
[github.com/jirilebl/ra](https://github.com/jirilebl/ra) at commit `e21ec52` under its CC BY-SA 4.0 license
(it is dual-licensed CC BY-SA 4.0 / CC BY-NC-SA 4.0). How the site is built: [demo/README.md](demo/README.md).

![texgraph: reader on the left, dependency DAG of Theorem 2.12 on the right](docs/screenshot.jpg)

## Features

- Reader with pre-rendered MathJax, clickable results, collapsible proofs, light/dark theme.
- Dependency panel: full transitive ancestry (or "used by"), direct dependencies emphasised,
  statement vs proof edges, hover statements, pin + re-root, breadcrumbs, "Back to origin" that also
  restores your exact reading position, browser back/forward, depth slider.
- Works on any book: theorem types come from the document's own `\newtheorem`, `\declaretheorem`,
  `\newmdtheoremenv`, `\newtcbtheorem` declarations (plus known classes such as llncs, acmart, svmono),
  numbering follows LaTeX (shared counters, `\numberwithin`, `\the<counter>` redefinitions, appendices),
  macros are expanded, `\input`/`\include`/`\import`/`\subfile` are followed. A `texgraph.toml` can
  override anything the parser cannot infer.
- Parse report: counts, unresolved references with file and line, unlabeled results, references to
  non-results, cycles, unsupported constructs (rendered as source, never fatal).
- Runs entirely locally. Your book folder is never written to; everything goes to `~/.texgraph/`.

## Install

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/) (or pipx), and optionally Node 18+
for pre-rendering math (without Node, math is typeset in the browser instead).

```sh
uv tool install git+https://github.com/RubberDucke825/texgraph
texgraph demo                      # opens a bundled sample book
texgraph serve path/to/your/book   # a folder with main.tex, or a path to the main .tex file
```

`texgraph serve` parses the book (a few seconds), caches the result under `~/.texgraph/<book>/`,
serves the app at http://127.0.0.1:9000 and opens it. On every page load it checks source mtimes
and re-parses if anything changed.

## Commands

| Command | What it does |
|---|---|
| `texgraph serve [BOOK]` | parse if stale, serve; with no BOOK, open the library of cached books |
| `texgraph parse BOOK [--force]` | parse only and print the report |
| `texgraph report BOOK` | print the last report |
| `texgraph list` / `texgraph forget NAME` | manage cached books |
| `texgraph demo` | serve the bundled sample book |
| `texgraph export BOOK --out DIR` | write a static site of one book (any static host, e.g. GitHub Pages) |
| `texgraph export --manifest site.toml --out DIR` | static site of a library of books ([demo/site.toml](demo/site.toml)) |

Options for `parse` and `serve`: `--out DIR` (cache elsewhere), `--config FILE` (a `texgraph.toml`),
`--math chtml|svg|client|none|auto` (`client` typesets in the browser and is the automatic fallback when
`node` is missing). For `serve` and `demo`: `--port N` (default 9000), `--no-open`, `--host` (LAN; default
loopback only). `serve` also takes `--notice-file FILE` (HTML footer for the library page).

`texgraph export` parses each book (cached under `~/.texgraph/.export/<name>/`) and writes the app,
the data and an `api/` folder of JSON files, so the result works from any static file server. A
manifest lists the books (`name`, `path`, optional `config` and `title`, paths relative to the
manifest, `${VAR}` expanded) plus a site `title` and `notice_file`. `--single` uses the one-book
layout for a one-book manifest; `--force` re-parses everything. The exit status is non-zero if any
book fails. PDF figures are converted to SVG when `pdftocairo` (poppler) is installed.

## Writing a book for texgraph

See [docs/WRITING.md](docs/WRITING.md) for a template and the conventions that give a complete dependency graph.

## Configuring a book (`texgraph.toml`)

Optional. Put it next to `main.tex`, or in `~/.texgraph/<book>/config.toml` if the book folder is
read-only, or pass `--config`.

```toml
main = "paper.tex"
exclude = ["drafts/*.tex"]
macro_files = ["extra-macros.sty"]
ignore_envs = ["tikzpicture"]

[types.claim]
display = "Claim"
abbrev = "Clm"
counter = "theorem"
numbered = true

[callouts]
warning = "Warning"
```

Declarations found in the book always apply; the config adds to or overrides them.

## Using the reader

- Click a result's header to open its dependency DAG. The reader does not scroll.
- Click a cross-reference in the text to re-root the DAG on it; Cmd/Ctrl-click to jump there instead.
- In the DAG: hover a node for its statement, click to pin it, double-click (or "Re-root here") to
  re-root, "Jump to in text" to scroll the reader. Breadcrumbs and "Back to …" undo the exploration
  and restore your reading position; browser back/forward work too.
- "Used by" flips the graph to show what depends on the selected result.

## Known limits

TikZ renders to SVG only when `tectonic` and `dvisvgm` are installed; otherwise TikZ, Xy-pic and algorithm
environments render as source with a warning. In `--math client` mode, "Back to origin" can land a little off
if math above the target was still being typeset when the position was recorded. `\newenvironment`
bodies render without their begin/end code. Resolution of references to figures, sections and
body equations is reported but creates no edges (by design).

## Development

```sh
git clone https://github.com/RubberDucke825/texgraph && cd texgraph
uv sync && (cd frontend && npm install && npm run build)   # build goes to texgraph/_static (committed)
uv run pytest tests/parser tests/acceptance
cd frontend && npm run dev                                # Vite on :9001 with examples/sample-book data
cd e2e && npm install && npx playwright install chromium && npm test
```

See `CONTRIBUTING.md`, `docs/CONTRACT.md` (data formats and DOM conventions) and
`docs/DECISIONS.md` (design decisions and why).

## License

MIT. The sample book in `examples/sample-book` is original content under the same license.
