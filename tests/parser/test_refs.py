from conftest import nodes_by_id, xrefs
from texgraph.parser.references import find_cycles

BODY = r"""
\chapter{Ch}\label{ch:c}
\section{Sec}\label{sec:s}
\begin{definition}[D]\label{def:a} D. \end{definition}
\begin{theorem}\label{thm:b} Uses \cref{def:a}. \end{theorem}
\begin{theorem}\label{thm:c} C. \end{theorem}
\begin{lemma}\label{lem:d} L.
\begin{equation}\label{eq:d} x = y \end{equation}
\end{lemma}
\begin{proof}
By \cref{thm:b,thm:c}, \cref{thm:b,thm:c,def:a}, \cref{thm:b,lem:d}, \Cref{thm:b}, \ref{thm:c},
\eqref{eq:d} (self), \cref{eq:d}, \cref{sec:s}, \cref{ch:c}, \cref{thm:nope}, \cref{thm:b} again,
\autoref{thm:c}, \hyperref[thm:c]{that result}, \crefrange{thm:b}{thm:c}, \nameref{sec:s}.
\begin{align*} a &= b && \text{(by \cref{thm:c})} \\ c &= \cref{def:a} \end{align*}
\end{proof}
Prose mentions \cref{lem:d} and \eqref{eq:body}.
\begin{equation}\label{eq:body} z \end{equation}
\begin{remark} See \cref{thm:c}. \end{remark}
"""


def test_cleveref_text(parse):
    p = parse(BODY)
    got = xrefs(p.book_html)
    texts = [t for _, t in got]
    assert ("def:a", "Definition 1.1") in got
    assert texts[1:3] == ["1.2", "1.3"]                       # Theorems 1.2 and 1.3
    assert "Theorems 1.2 and 1.3" in p.book_html.replace("</a>", "").replace(
        '<a class="xref" href="#thm:b" data-label="thm:b" data-node-id="thm:b" data-kind="result">', "").replace(
        '<a class="xref" href="#thm:c" data-label="thm:c" data-node-id="thm:c" data-kind="result">', "")
    assert ("lem:d", "Lemma 1.4") in got                       # mixed types: Theorem 1.2 and Lemma 1.4
    assert ("eq:d", "(1.1)") in got and ("eq:d", "Equation (1.1)") in got
    assert ("sec:s", "Section 1.1") in got and ("ch:c", "Chapter 1") in got
    assert ("thm:nope", "??") in got
    assert ("thm:c", "Theorem 1.3") in got                     # \autoref
    assert ("thm:c", "that result") in got                     # \hyperref
    assert ("sec:s", "Sec") in got                             # \nameref
    assert "Theorems " in p.book_html and " to " in p.book_html
    assert 'data-label="eq:d" data-node-id="lem:d" data-kind="equation"' in p.book_html
    assert 'class="xref xref-unresolved" data-label="thm:nope" data-node-id="" data-kind="unresolved"' in p.book_html


def test_three_labels_and_capitalisation(parse):
    p = parse(BODY)
    html = p.book_html
    i = html.index("Theorems", html.index("Theorems") + 1)
    seg = html[i:i + 900]
    assert ", " in seg and " and " in seg
    p2 = parse(r"""
\chapter{C}
\begin{theorem}\label{thm:a} A \end{theorem}
\cref{thm:a} vs \Cref{thm:a} and \cref{eq:x}.
\begin{equation}\label{eq:x} 1 \end{equation}
""", preamble=r"""\usepackage{amsthm}\usepackage{cleveref}\newtheorem{theorem}{Theorem}[chapter]""")
    got = [t for _, t in xrefs(p2.book_html)]
    assert got == ["theorem 1.1", "Theorem 1.1", "eq. (1.1)"]


def test_edges_self_refs_and_report(parse):
    p = parse(BODY)
    edges = {(e["from"], e["to"]): e for e in p.graph["edges"]}
    assert edges[("def:a", "thm:b")]["source"] == "statement"
    e = edges[("thm:b", "lem:d")]
    assert e["source"] == "proof" and e["count"] >= 6
    assert ("thm:c", "lem:d") in edges and ("def:a", "lem:d") in edges
    assert all(f != t for f, t in edges)
    assert ("lem:d", "lem:d") not in edges
    # refs in prose / remarks make no edges
    assert not any(t is None for _, t in edges)
    r = p.report
    assert {(s["node"], s["label"]) for s in r["self_refs_dropped"]} == {("lem:d", "eq:d"), ("lem:d", "lem:d")}
    assert [u["label"] for u in r["unresolved_refs"]] == ["thm:nope"]
    assert u_has_line(r["unresolved_refs"][0])
    kinds = {x["label"]: x["kind"] for x in r["non_result_refs"]}
    assert kinds == {"sec:s": "section", "ch:c": "section", "eq:body": "equation"}
    n = nodes_by_id(p)
    assert n["lem:d"]["labels"] == ["lem:d", "eq:d"]
    assert r["cycles"] == []


def u_has_line(u):
    return u["file"] == "main.tex" and u["line"] > 0 and u["context"] == "proof" and u["in_node"] == "lem:d"


def test_cref_inside_math_becomes_href(parse):
    p = parse(BODY)
    html = p.book_html
    assert r"\text{(by \href{#thm:c}{Theorem 1.3})}" in html
    assert r"c &amp;= \text{\href{#def:a}{Definition 1.1}}" in html
    # and it counts as a proof dependency
    assert ("thm:c", "lem:d") in {(e["from"], e["to"]) for e in p.graph["edges"]}


def test_math_href_typesets_as_link(parse):
    p = parse(BODY, output="svg")
    assert 'href="#thm:c"' in p.book_html
    assert "tex-unknown" not in p.book_html.split('data-label="thm:nope"')[0]


def test_cycle_detection():
    edges = [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}, {"from": "c", "to": "a"},
             {"from": "c", "to": "d"}]
    assert find_cycles(["a", "b", "c", "d"], edges) == [["a", "b", "c", "a"]]


def test_cycles_reported_not_broken(parse):
    p = parse(r"""
\chapter{C}
\begin{theorem}\label{thm:a} A \end{theorem}
\begin{proof} \cref{thm:b} \end{proof}
\begin{theorem}\label{thm:b} B \end{theorem}
\begin{proof} \cref{thm:a} \end{proof}
""")
    assert len(p.graph["edges"]) == 2
    assert p.report["cycles"] == [["thm:a", "thm:b", "thm:a"]]
