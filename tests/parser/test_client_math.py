"""--math client: no pre-rendering; TeX stays in span.math, macros ship in graph.book.macros."""
from conftest import PREAMBLE, nodes_by_id

PRE = PREAMBLE + r"""
\newcommand{\R}{\mathbb{R}}
\newcommand{\Rn}{\R^n}
\newcommand{\inner}[2]{\langle #1, #2\rangle}
\newcommand{\opt}[2][x]{#1+#2}
\DeclareMathOperator{\Var}{Var}
\newcommand{\1}{\mathbf{1}}
\NewDocumentCommand{\nrm}{s m}{\IfBooleanTF{#1}{\|#2\|}{|#2|}}
"""
BODY = r"""
\chapter{C}
\begin{theorem}\label{t} For $x \in \Rn$, $\inner{x}{y}$ and
\begin{equation}\label{eq:v} \Var(X) = \nrm{X} \end{equation}
\end{theorem}
\begin{proof} By \eqref{eq:v} and $\text{\cref{t}}$. \end{proof}
"""


def test_client_mode_leaves_tex_and_ships_macros(parse):
    p = parse(BODY, preamble=PRE, output="client")
    h = p.book_html
    assert "mjx-container" not in h and p.css == ""
    assert '<span class="math">\\(x \\in \\mathbb{R}^n\\)</span>' in h          # expanded in the TeX
    assert '<span class="math">\\[' in h and "\\tag{1.1}" in h                 # numbered display keeps \tag
    assert "\\href{#t}{Theorem 1.1}" in h                                       # ref inside math
    book = p.graph["book"]
    assert book["math_output"] == "client" and p.report["math_output"] == "client"
    m = book["macros"]
    assert m["Rn"] == ["\\mathbb{R}^n", 0] and m["inner"] == ["\\langle #1, #2\\rangle", 2]
    assert m["Var"] == ["\\operatorname{Var}", 0]
    assert "opt" not in m and "nrm" not in m and "1" not in m     # optional-arg / xparse / non-letter
    assert all(isinstance(v, list) and len(v) == 2 for v in m.values())   # schema: [body, nargs]
    stmt = nodes_by_id(p)["t"]["statement_html"]
    assert "span class=\"math\"" in stmt and "mjx-container" not in stmt


def test_missing_node_falls_back_to_client(parse, monkeypatch):
    import texgraph.parser.prerender as pr
    monkeypatch.setattr(pr.shutil, "which", lambda name: None)
    p = parse(BODY, preamble=PRE, output="chtml")
    assert p.report["math_output"] == "client" and p.graph["book"]["macros"]["Rn"]
    assert any("client" in w["message"] for w in p.report["warnings"])
    assert "mjx-container" not in p.book_html
