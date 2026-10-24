---
name: Bug report
about: A book that parses or renders wrongly, or a reader/DAG problem
labels: bug
---

**What happened**

<!-- What you saw, and what you expected instead. -->

**Minimal .tex**

<!-- The smallest standalone book that shows the problem: a main.tex (plus any \input files
     or .sty it needs). Cut it down until removing anything more makes the bug go away.
     Please do not paste text you are not allowed to share. -->

```latex
\documentclass{article}
\usepackage{amsmath,amsthm}
\newtheorem{theorem}{Theorem}
\begin{document}

\end{document}
```

**Parse report**

<!-- Output of `texgraph parse <book> --force`, or the relevant part of
     ~/.texgraph/<book>/report.json (texgraph report <book>). -->

```
```

**Environment**

- texgraph version or commit:
- OS:
- Python / Node versions (`python --version`, `node --version`):
- `--math` mode (chtml, svg, client, none, auto):
- Browser (for reader or DAG problems):
