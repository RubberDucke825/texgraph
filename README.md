# texgraph

[![CI](https://github.com/RubberDucke825/texgraph/actions/workflows/ci.yml/badge.svg)](https://github.com/RubberDucke825/texgraph/actions/workflows/ci.yml)

**Point it at your LaTeX and read it as a web page that knows what every theorem depends on.**

```sh
uv tool install texgraph
texgraph serve path/to/your/paper-or-book
```

It works on lecture notes, a thesis, a paper or a textbook. Your folder is only read, never written to, and
everything runs on your computer. Click a theorem and its notes open beside the text: what its statement needs, what
its proof needs, and what later results use it. Dependencies come only from the `\ref`, `\cref`, `\eqref`, … commands
in a result's statement or proof; nothing is guessed.

![A theorem in the text, with the eight results its proof is built on listed beside it](https://raw.githubusercontent.com/RubberDucke825/texgraph/main/docs/screenshot.jpg)

**See it first:** https://rubberducke825.github.io/texgraph/ shows *Foundations of Mathematical Analysis*, an original
book written for texgraph ([demo/book](https://github.com/RubberDucke825/texgraph/blob/main/demo/book/main.tex), MIT) that follows the classical route of Rudin's
*Principles of Mathematical Analysis*. How the site is built: [demo/README.md](https://github.com/RubberDucke825/texgraph/blob/main/demo/README.md).

## Features

- **Text first.** Pre-rendered math, collapsible proofs, light and dark themes, and any result's statement when you
  hover over a reference to it.
- **Notes beside the text.** Each result a theorem is built on, with a two-line reminder. Open one to read it in full
  and see what that one is built on.
- **A graph when you want it.** It opens with the direct dependencies only; a slider adds one step at a time, back to
  the first definitions.
- **A study map of the whole book.** Search in plain words, filter by definition, theorem or lemma, sort by most
  connected, or learn everything a theorem needs in order.
- Works on any book: theorem types come from the document's own `\newtheorem`, `\declaretheorem`,
  `\newmdtheoremenv`, `\newtcbtheorem` declarations (plus known classes such as llncs, acmart, svmono),
  numbering follows LaTeX (shared counters, `\numberwithin`, `\the<counter>` redefinitions, appendices),
  macros are expanded, `\input`/`\include`/`\import`/`\subfile` are followed. A `texgraph.toml` can
  override anything the parser cannot infer.
- Parse report: counts, unresolved references with file and line, unlabeled results, references to
  non-results, cycles, unsupported constructs (rendered as source, never fatal).
- Runs entirely locally. Your book folder is never written to; everything goes to `~/.texgraph/`.

## Install

You need Python 3.12+ and [uv](https://docs.astral.sh/uv/) (or pipx). Node 18+ is optional: with it, math is rendered
ahead of time; without it, your browser does it.

```sh
uv tool install texgraph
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
| `texgraph export --manifest site.toml --out DIR` | static site of a library of books ([demo/site.toml](https://github.com/RubberDucke825/texgraph/blob/main/demo/site.toml)) |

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

See [docs/WRITING.md](https://github.com/RubberDucke825/texgraph/blob/main/docs/WRITING.md) for a template and the conventions that give a complete dependency graph.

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

- **Click a result's header** to open its notes. The text stays where it is.
- **In the notes**, click a name to open it in place. "Used by" shows what comes later; "Read in book" takes you there.
- **Click a reference in the text** to move the notes to it; Cmd/Ctrl-click to jump there instead.
- **See as graph** shows the same result as a graph. Hover over a box for its statement, click to pin it, double-click
  to start again from it.
- **Learn it step by step** lists everything the result needs, earliest first; the arrow keys move through it.

Whenever you jump somewhere, a "Back to Theorem …" button returns you to the exact place you left, with the same notes,
graph or study step open; the browser's back button does the same. Escape closes the graph, then the notes.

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
