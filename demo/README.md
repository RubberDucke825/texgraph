# Demo site

The [live demo](https://rubberducke825.github.io/texgraph/) is a static export of
*Foundations of Mathematical Analysis* ([`book/`](book/main.tex)), an original book written for
texgraph. Its eleven chapters follow the classical route of Rudin's *Principles of Mathematical
Analysis* (real and complex numbers, metric-space topology, sequences and series, continuity,
differentiation, the Riemann–Stieltjes integral, sequences of functions, special functions,
several variables, differential forms, Lebesgue theory); the text, proofs, examples and exercises
are the book's own. It is released under the repository's MIT License.

The book is written for the dependency graph: every proof `\cref`s the definitions and results it
uses, so clicking a late theorem (Stokes, dominated convergence, Stone–Weierstrass) shows a DAG
that reaches back to the field and order axioms of Chapter 1.

`.github/workflows/pages.yml` builds it on every push to `main`:

1. `uv run texgraph export --manifest demo/site.toml --out site`;
2. upload `site/` to GitHub Pages.

Files:

| File | Role |
|---|---|
| `site.toml` | the manifest: site title, footer notice, the books (paths relative to this folder) |
| `notice.html` | attribution shown in the library footer (`api/site`) |
| `book/` | the book: `main.tex` (preamble, macros), `preface.tex`, `chapters/01-numbers.tex` … `11-lebesgue.tex` |

Build it locally:

```sh
uv run texgraph parse demo/book --force                         # report: aim for 0 unresolved refs
uv run texgraph export --manifest demo/site.toml --out site
python -m http.server --directory site 9080   # then open http://127.0.0.1:9080/
```

Or read it directly with `uv run texgraph serve demo/book`. The book also compiles with
`pdflatex` (run it twice for references).
