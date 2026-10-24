# Writing a book for texgraph

texgraph reads ordinary LaTeX. You do not need a special class or package. A book that follows the conventions
below gets a complete dependency graph, correct numbering, and clean rendering. Everything here is also good
LaTeX practice, so the PDF does not change.

## A minimal template

```latex
\documentclass{book}            % article, report, amsbook, llncs, acmart, svmono … also work
\usepackage{amsmath, amssymb, amsthm}
\usepackage{hyperref}
\usepackage[capitalise]{cleveref} % optional; plain \ref works too

% Theorem-like environments: declare them, texgraph reads the declarations.
\newtheorem{theorem}{Theorem}[chapter]   % numbered within chapters
\newtheorem{lemma}[theorem]{Lemma}       % shares the theorem counter
\newtheorem{proposition}[theorem]{Proposition}
\newtheorem{corollary}[theorem]{Corollary}
\theoremstyle{definition}
\newtheorem{definition}[theorem]{Definition}
\newtheorem{example}[theorem]{Example}
\theoremstyle{remark}
\newtheorem*{remark}{Remark}             % starred / remark-style: shown, but not a graph node

% Macros: define them in the preamble (or an \input-ed macros file).
\newcommand{\R}{\mathbb{R}}
\DeclareMathOperator{\tr}{tr}

\begin{document}
\chapter{Limits}\label{ch:limits}

\begin{definition}[Convergence]\label{def:conv}
A sequence $(x_n)$ converges to $L$ if \dots
\end{definition}

\begin{lemma}\label{lem:unique}
Limits are unique.
\end{lemma}
\begin{proof}
Suppose $x_n \to L$ and $x_n \to M$. By \cref{def:conv}, \dots
\end{proof}

\begin{theorem}[Squeeze theorem]\label{thm:squeeze}
If $a_n \le x_n \le b_n$ and $a_n, b_n \to L$, then $x_n \to L$.
\end{theorem}
\begin{proof}
Uses \cref{def:conv} and \cref{lem:unique}.
\end{proof}
\end{document}
```

Run `texgraph serve path/to/book` and click the Squeeze theorem: its graph shows the lemma and the definition.

## The rules that matter

1. **Dependencies come only from references.** An edge is created when a result's statement or proof contains
   `\ref`, `\cref`, `\Cref`, `\eqref`, `\autoref`, `\hyperref[…]{…}` or `\crefrange` pointing at another result.
   If a proof uses a lemma without citing it, the graph will not show it. Cite what you use.
2. **Label every result you might cite**, with `\label{…}` right after `\begin{theorem}[Title]`. Unlabeled results
   still render, but nothing can point to them; the parse report lists them.
3. **Put each proof right after its statement.** texgraph attaches a `proof` to the result before it. For a proof
   placed elsewhere, name its target: `\begin{proof}[Proof of \cref{thm:squeeze}]`.
4. **Label equations inside results** if you refer to them. `\eqref{eq:…}` to an equation in a theorem or its proof
   counts as a dependency on that theorem. Equations in running text are linked but create no edge.
5. **Declare environments; do not fake them.** Use `\newtheorem`, `\declaretheorem` (thmtools), `\newmdtheoremenv`
   or `\newtcbtheorem`. A bold "Theorem 3." typed by hand is just text. Use `\newtheorem*` or `remark` style for
   things that should not be graph nodes.
6. **Keep macros in the preamble.** `\newcommand`, `\renewcommand`, `\def`, `\DeclareMathOperator`,
   `\NewDocumentCommand` and `\DeclarePairedDelimiter` are expanded so math renders. Macros defined inside the
   document body, or built with low-level TeX (`\csname`, `\expandafter`, `\@ifnextchar`), may not be.
7. **Reference macros are fine.** `\newcommand{\thmref}[1]{\hyperref[#1]{Theorem~\ref*{#1}}}` renders as one link
   and one dependency.

## Structure and files

- Split the book with `\input`, `\include`, `\import`/`\subimport` or `\subfile`; texgraph follows them.
- One main file is easiest. With several (for example one per volume), add a `texgraph.toml` with `main = "…"`
  or pass `--config`. See the README for all config keys.
- Numbering follows LaTeX: shared counters, `[chapter]`/`[section]` parents, `\numberwithin`, `\appendix`,
  `\setcounter`, and `\renewcommand{\thetheorem}{…}`.
- Bibliography: `\cite` resolves against your `.bib` (or an existing `.bbl`); no BibTeX run is needed.

## Figures

- **Best:** PNG, JPG or SVG via `\includegraphics`.
- **PDF figures** are converted to SVG when `pdftocairo` (poppler) is installed; otherwise a placeholder is shown.
- **xfig `.pdf_t` overlays** are supported: the drawing plus its `\put` labels.
- **TikZ** is compiled to SVG only when `tectonic` and `dvisvgm` are installed. Otherwise it shows as source, so
  prefer exported images for diagrams that must always render. `tikzcd` and Xy-pic are not rendered.

## What to avoid

- Hand-typed numbers ("by Theorem 3.2") instead of `\ref`: no link, no edge, and wrong after renumbering.
- Results without labels that other results depend on.
- Very long proofs that cite nothing: they look like roots in the graph.
- Raw TeX programming in the document body (`\makeatletter` tricks, `\loop`, counters driven by `\advance`).

## Checking your book

```sh
texgraph parse path/to/book --force
```

The report lists unresolved references with file and line, unlabeled results, references to non-results,
dependency cycles, and any construct rendered as source. Aim for zero unresolved references and no warnings you
did not expect.
