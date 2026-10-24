import re

from conftest import PREAMBLE, nodes_by_id, text_of, xrefs

from texgraph.parser import parse_book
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


# Lebl's reference macros: \hyperref around a starred \ref of the same label
HYPER_PRE = PREAMBLE + r"""
\usepackage{hyperref}
\newcommand{\propref}[1]{\hyperref[#1]{Proposition~\ref*{#1}}}
\newcommand{\sectionref}[1]{\hyperref[#1]{\S\ref*{#1}}}
"""
HYPER_BODY = r"""
\chapter{C}
\section{S}\label{sec:s}
\begin{proposition}\label{prop:R11} P. \end{proposition}
\begin{equation}\label{eq:e} x \end{equation}
\begin{theorem}\label{thm:t} T. \end{theorem}
\begin{proof} %s \end{proof}
"""


def _one_link(p, label: str) -> str:
    links = [t for lab, t in xrefs(p.book_html) if lab == label]
    assert len(links) == 1, links
    return links[0]


def test_hyperref_with_nested_ref_star(parse):
    p = parse(HYPER_BODY % r"By \hyperref[prop:R11]{Proposition~\ref*{prop:R11}}.", HYPER_PRE)
    a = re.search(r'<a class="xref"[^>]*data-label="prop:R11"[^>]*>(.*?)</a>', p.book_html)
    assert 'data-node-id="prop:R11" data-kind="result"' in a.group(0)
    assert a.group(1) == "Proposition&nbsp;1.1"                # bare number, no inner link or name
    assert "" not in p.book_html and "xref-nolink" not in p.book_html
    assert p.graph["edges"] == [{"from": "prop:R11", "to": "thm:t", "source": "proof", "count": 1}]
    assert p.report["counts"]["refs_total"] == 1


def test_user_macro_wrapping_hyperref(parse):
    p = parse(HYPER_BODY % r"Prove \propref{prop:R11}. Again \propref{prop:R11}.", HYPER_PRE)
    assert "Prove Proposition 1.1. Again Proposition 1.1." in text_of(p.book_html)
    assert "Proposition Proposition" not in text_of(p.book_html)
    assert [t for lab, t in xrefs(p.book_html) if lab == "prop:R11"] == ["Proposition 1.1"] * 2
    assert p.graph["edges"][0]["count"] == 2 and p.report["counts"]["refs_total"] == 2


def test_hyperref_section_sign_ref_star(parse):
    p = parse(HYPER_BODY % r"See \sectionref{sec:s}.", HYPER_PRE)
    assert _one_link(p, "sec:s") == "§1.1"
    assert 'data-label="sec:s" data-node-id="" data-kind="section">§1.1</a>' in p.book_html
    assert p.report["counts"]["refs_total"] == 1 and len(p.report["non_result_refs"]) == 1


def test_hyperref_plain_text_and_other_nested_refs(parse):
    p = parse(HYPER_BODY % (r"\hyperref[prop:R11]{this result}; "
                            r"\hyperref[thm:t]{eq.~\eqref{eq:e} of \ref{prop:R11}}; \ref*{prop:R11}."),
              HYPER_PRE)
    assert _one_link(p, "thm:t") == "eq. (1.1) of 1.1"          # nested refs: bare text, no links
    assert [t for lab, t in xrefs(p.book_html) if lab == "prop:R11"] == ["this result"]
    assert '<span class="xref-nolink">1.1</span>' in p.book_html  # \ref* on its own: number, no link
    # nested refs to other labels still count; the self-ref to thm:t is dropped as usual
    assert {(e["from"], e["count"]) for e in p.graph["edges"]} == {("prop:R11", 3)}


def test_hyperref_with_ref_star_in_math(parse):
    p = parse(HYPER_BODY % r"$a = b \text{ by \propref{prop:R11}}$", HYPER_PRE)
    assert r"\href{#prop:R11}{Proposition~1.1}" in p.book_html
    assert "" not in p.book_html and "ref*" not in p.book_html
    assert p.graph["edges"][0]["count"] == 1


def test_lebl_ref_macros_regression(tmp_path):
    """The demo's 'Prove Proposition Proposition Proposition R11.' bug, on a tiny doc."""
    (tmp_path / "main.tex").write_text(r"""\documentclass{book}
\usepackage{amsthm,hyperref}
\newtheorem{thm}{Theorem}[section]
\newtheorem{prop}[thm]{Proposition}
\newcommand{\propref}[1]{\hyperref[#1]{Proposition~\ref*{#1}}}
\begin{document}
\chapter{A}\section{B}
\begin{prop}\label{prop:R11} X. \end{prop}
\begin{thm}\label{thm:t} Prove \propref{prop:R11}. \end{thm}
\end{document}
""")
    p = parse_book(tmp_path, output="none")
    node = {n["id"]: n for n in p.graph["nodes"]}["thm:t"]
    for html in (p.book_html, node["statement_html"]):
        assert "" not in html and "" not in html
        assert "Prove Proposition 1.1.1." in text_of(html)
    assert p.graph["edges"] == [{"from": "prop:R11", "to": "thm:t", "source": "statement", "count": 1}]
