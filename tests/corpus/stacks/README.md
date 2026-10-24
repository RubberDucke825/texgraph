# Stacks Project corpus (robustness test)

The Stacks Project text is **not committed** here. Fetch it first:

```
python tests/corpus/stacks/fetch.py
```

`fetch.py` downloads two files from upstream at a pinned commit, checks their SHA-256,
and writes `preamble.tex`, `categories-body.tex` and `main.tex` into this directory
(all three are git-ignored). Without them, the stacks acceptance tests skip. Treated as
untrusted data: nothing in here is executed by the tests; the parser only reads it.

## Provenance and license

The Stacks Project (https://stacks.math.columbia.edu, https://github.com/stacks/stacks-project)
is distributed under the GNU Free Documentation License. This repository only records
where to get the files and their hashes; it does not redistribute them.

| File | Source at commit `a04446e57ec1fbc252a871afcec7752fb2807b14` (master, 2026-07-28) | Upstream last commit touching it |
|---|---|---|
| `preamble.tex` | `preamble.tex` (unchanged) | `0930990` 2024-06-18 |
| `categories-body.tex` | lines 7-9849 of `categories.tex` | `c8f1aa9` 2026-07-14 |
| `main.tex` | written by `fetch.py` (7 lines) | |

SHA-256 (checked by `fetch.py`):

```
3191aa403474341b4ed60f48f8d88dce1d69a672507704a33b197d32d3842ec7  preamble.tex
62f7611af4c3feebd041db4728b42c7112004cfbb9fa5ecb643c6f5d90db3f25  categories.tex (full upstream file)
1e8e4431354741c5b2353b4f55c005a2e1341b4e68ac24a4ac6be7d1f73c1030  categories-body.tex
0466aa19e3db81331722b116f34ee70ec72e035ccd1b606347d4550ef5a875e6  main.tex
```

## What was changed

Upstream `categories.tex` is itself a complete document: `\input{preamble}`,
`\begin{document}`, the chapter, then `\input{chapters}` (the list of all chapters
of the book), `\bibliography{my}` and `\end{document}`. To make a standalone book:

```
sed -n '7,9849p' categories.tex > categories-body.tex
```

keeps only the body (title, `\maketitle`, `\tableofcontents`, all sections) and drops
the chapter list and the bibliography. `main.tex` puts it back between `\input{preamble}`
and `\begin{document}`/`\end{document}`. With these three files the corpus compiles with
`tectonic main.tex` (checked in a temporary copy).

## Why this chapter

`sets.tex` (the suggested short chapter) has only 18 results; Categories has 237
(136 lemmas, 83 definitions, 17 examples, 1 theorem), 317 labels and 294 `\ref`s, of
which 6 point into other chapters through `xr-hyper` `\externaldocument` prefixes and
therefore must show up as unresolved. Other Stacks peculiarities it exercises: results
share the `subsection` counter, `\label` sits on the line after `\begin{lemma}`,
`\def`-style macros, Xy-pic diagrams, and `reference`/`slogan`/`history`
environments that the preamble defines as comments.
