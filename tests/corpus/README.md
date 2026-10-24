# Parser test corpus

Each `<case>/` is a small standalone book (`main.tex`, plus extra files where the case
needs them) and an `expected.json` that says what a correct parse yields. The cases are
consumed by `tests/acceptance/test_corpus.py` (black-box through `texgraph parse`) and
may also be used by `tests/parser/`.

| Case | Exercises |
|---|---|
| `shared-counter` | amsthm shared counter within section, a separate never-reset counter, a numbered remark-style env that is not a node but consumes a number, `\newtheorem*` |
| `unlabeled` | results without `\label` get id `<type>-<number>` and `unlabeled: true` |
| `cref-multi` | `\cref{a,b,c}`, `\Cref`, `\eqref`, `\ref`, `\autoref`, `\hyperref[..]{..}`, `\crefrange`, refs to sections and body equations, equation labels inside a statement and a proof, `\cref` in `\text{}` in `align*`, a self-ref |
| `proof-separated` | `\begin{proof}[Proof of Theorem~\ref{x}]` several results later, and one titled with `\cref` |
| `nested-inputs` | main, `\input` (with and without `.tex`), nested `\input`, `\include`, commented `\includeonly`, a missing `\input` that must only warn |
| `heavy-macros` | `[2][]` optional args, nested macros, `\def#1#2`, `\DeclareMathOperator*`, `\renewcommand\P`, digit-named `\1`, macros in titles, `\cref` in `\text{}` |
| `tcolorbox` | three tcolorbox callout boxes with optional titles; refs inside are not edges; a callout between a result and its proof |
| `cycle` | two lemmas citing each other; exactly one cycle reported |
| `malformed` | unclosed env, unknown env, unknown command, `]` inside a braced optional title, unbalanced brace in a proof (does not compile in LaTeX on purpose) |
| `qedhere-and-enumitem` | `label=(\roman*),start=3`, `(\alph*)`, `\qedhere` in `align*`/`equation*`, an `\item` label |
| `thmtools` | `\declaretheorem` with `numberwithin=`, `sibling=`, `style=`, `numbered=no` |
| `article-paper` | article class, main file `paper.tex` (not main.tex), results sharing the equation counter with `\numberwithin{equation}{section}`, `\appendix` (A.1), plain `\ref` without hyperref |
| `ref-only-book` | book class without cleveref/hyperref: `Theorem~\ref{..}`, `(\ref{eq})`; short env names (thm, lem, defn); unprefixed labels; `\frontmatter`, `\chapter*`, `\part` |
| `custom-envs` | axiom, hypothesis, assumption, claim, conjecture, principle; own and shared counters; `\renewcommand{\theassumption}{A\arabic{assumption}}`; multi-word display name |
| `deep-chain` | GENERATED: 35 lemmas in a chain (ancestry 34, depth 35) |
| `wide` | GENERATED: 229 nodes in 6 layers + 5 unrelated; `thm:wide-main` has 223 ancestors, depth 7 |
| `config-override` | `texgraph.toml`: `main`, `exclude`, `macro_files`, `ref_commands`, `ignore_envs`, a `[types.claim]` added and `[types.lemma]` overridden, a `[callouts]` env (CONTRACT §10) |
| `llncs-paper` | llncs `[envcountsame]`: theorem envs provided by the class (remark numbered but not a node, claim unnumbered); `\DeclarePairedDelimiter`, `\NewDocumentCommand`, `\ensuremath`/`\xspace`, `\widehat\cO`; `\cite`/`\citet` from a `.bib`; abstract, `\maketitle` with `\and`/`\institute`; figure/table captions and refs; `tabular` with `\hline`/`\multicolumn`; `\newif`, `comment` |
| `split-sources` | `\import`, `\subimport`, `\subfile` (sub-document preamble stripped), `\input@path`; `\newtcbtheorem` usage `{title}{label}` with label prefix, starred variant unnumbered |
| `stacks` | the Stacks Project Categories chapter (fetched by `stacks/fetch.py`, not committed): 237 results, per-type counts, 7 LaTeX-verified numbers (subsection counter), 6 unresolved cross-chapter refs; see `stacks/README.md` |

## Tools

```
python3 tests/corpus/gen.py              # regenerate deep-chain/ and wide/ (deterministic)
python3 -I tests/corpus/verify_numbers.py  # compile every case with tectonic in a temp dir and
                                           # compare expected "numbers" with LaTeX's .aux
```

All `numbers` in the compilable cases were checked this way (2026-10-23).

## `expected.json`

Counts refer to entries in `report.json` lists (occurrences) unless noted.

| Key | Meaning |
|---|---|
| `nodes` / `nodes_min` | exact / minimum node count |
| `node_ids`, `absent_node_ids` | ids that must / must not be nodes |
| `edges` | `[from, to, source]` triples; exact set if `edges_exact` is true, else a required subset |
| `edges_min` | minimum edge count |
| `edge_counts` | `{"from->to": n}` sum of `count` over that pair |
| `labels` | `{id: [labels]}` subset of `node.labels` |
| `xrefs` | `{label, node_id, kind}` that some `a.xref` in book.html must carry |
| `html_ids` | ids that must exist in book.html |
| `html_selectors_min` | `{"tag.class[attr=v]": n}` minimum element counts in book.html |
| `unresolved`, `unresolved_labels`, `unresolved_have_location` | count / required labels / every entry has file+line |
| `unlabeled`, `unlabeled_ids` | count (report and `node.unlabeled`) / exact id set |
| `non_result_refs`, `self_refs_dropped`, `cycles` | report list lengths |
| `cycle_members` | node sets of the reported cycles |
| `numbers` | `{id: "1.2"}` as LaTeX prints it |
| `types`, `absent_types`, `type_counts_min` | `book.types` fields / env names that must not be node types / per-type minimum counts |
| `must_render`, `must_not_render` | text that must / must not appear in book.html's visible text (outside math) |
| `no_math_errors` | no MathJax error or undefined-macro marks (only checked when MathJax ran) |
| `name_tex`, `name_text_contains` | exact `name_tex` / substring of `name_text` |
| `proof_null`, `proof_nonnull`, `proof_for` | `proof_tex` is null / set; `div.proof[data-for=id]` exists |
| `main_file` | `book.main_file` (main-file detection) |
| `equation_numbers` | `{label: "(1.2)"}` `data-number` of the element with that id in book.html |
| `locations`, `source_files`, `absent_source_files` | `location.file` per id / required / forbidden `book.source_files` paths |
| `warnings_min`, `warnings_mention`, `warnings_not_mention` | minimum warnings / substrings some warning must / no warning may mention |
| `ancestry`, `depth` | transitive dependency count / nodes on the longest path ending at the id |
| `optional` | keys whose failure is reported as xfail |
| `notes`, `verify`, `verify_stub_files`, `timeout_s` | documentation and tool settings, not checked |

Every case is also checked for the contract invariants (schema, anchors, `section.result`
per node, no self edges, report counts) and must not get any file written into its directory.
