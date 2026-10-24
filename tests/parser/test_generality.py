"""The parser must not depend on QuantBook: other classes, counters, ref styles, file layouts."""
import pytest

from conftest import nodes_by_id, xrefs
from texgraph.parser import BookError, find_main, parse_book


def test_article_with_section_numbering_and_plain_ref(parse):
    p = parse(r"""
\section{Intro}\label{sec:intro}
\begin{theorem}\label{thm:a} No title here. \begin{equation}\label{eq:a} a=b \end{equation} \end{theorem}
\begin{proof} Trivial. \end{proof}
\subsection{More}\label{sec:more}
\begin{lemma}\label{lem:b} By Theorem~\ref{thm:a} and (\ref{eq:a}), see Section~\ref{sec:intro}. \end{lemma}
\begin{proof} Use \ref{thm:a} and \autoref{lem:b}. \end{proof}
\section{Next}
\begin{theorem}\label{thm:c} C \end{theorem}
\begin{equation}\label{eq:c} c \end{equation}
""", cls="article", preamble=r"""
\usepackage{amsmath,amsthm,hyperref}
\numberwithin{equation}{section}
\newtheorem{theorem}{Theorem}[section]
\newtheorem{lemma}[theorem]{Lemma}
""")
    n = nodes_by_id(p)
    assert n["thm:a"]["number"] == "1.1" and n["lem:b"]["number"] == "1.2" and n["thm:c"]["number"] == "2.1"
    assert n["thm:a"]["name_tex"] == "" and n["thm:a"]["name_html"] == ""
    lines = (p.root / "main.tex").read_text().splitlines()
    line = next(k for k, l in enumerate(lines, 1) if l.startswith(r"\begin{theorem}\label{thm:a}"))
    assert n["thm:a"]["location"] == {"file": "main.tex", "line": line, "chapter": "", "section": "1",
                                      "section_title": "Intro", "anchor": "thm:a"}
    ln = p.label_numbers
    assert ln["sec:intro"] == "1" and ln["sec:more"] == "1.1"
    assert ln["eq:a"] == "1.1" and ln["eq:c"] == "2.1"
    got = xrefs(p.book_html)
    assert ("thm:a", "1.1") in got and ("eq:a", "1.1") in got and ("sec:intro", "1") in got
    assert ("lem:b", "Lemma 1.2") in got                  # \autoref uses the declared name
    edges = {(e["from"], e["to"], e["source"]) for e in p.graph["edges"]}
    assert edges == {("thm:a", "lem:b", "statement")}
    assert p.report["unresolved_refs"] == []
    assert "Theorem 1.1" not in p.book_html.split('id="thm:a"')[0]


def test_book_with_section_parent_and_numberwithin(parse):
    p = parse(r"""
\chapter{A}
\section{S}
\begin{theorem}\label{thm:a} x \end{theorem}
\begin{equation}\label{eq:a} e \end{equation}
\section{T}
\begin{theorem}\label{thm:b} y \end{theorem}
""", preamble=r"""
\usepackage{amsmath,amsthm}
\numberwithin{equation}{section}
\newtheorem{theorem}{Theorem}[section]
""")
    n = nodes_by_id(p)
    assert n["thm:a"]["number"] == "1.1.1" and n["thm:b"]["number"] == "1.2.1"
    assert p.label_numbers["eq:a"] == "1.1.1"


def test_main_file_not_called_main(tmp_path):
    (tmp_path / "notes.tex").write_text(
        "\\documentclass{article}\n\\usepackage{amsthm}\\newtheorem{thm}{Theorem}\n"
        "\\begin{document}\\input{part}\\end{document}\n")
    (tmp_path / "part.tex").write_text("\\begin{thm}\\label{t} x \\end{thm}\n")
    (tmp_path / "other.tex").write_text("no documentclass here\n")
    assert find_main(tmp_path) == (tmp_path.resolve(), (tmp_path / "notes.tex").resolve())
    p = parse_book(tmp_path, output="none")
    assert p.graph["book"]["main_file"] == "notes.tex"
    assert nodes_by_id(p)["t"]["location"]["file"] == "part.tex"
    assert parse_book(tmp_path / "notes.tex", output="none").graph["book"]["main_file"] == "notes.tex"
    (tmp_path / "second.tex").write_text("\\documentclass{book}\n")
    with pytest.raises(BookError, match="several"):
        find_main(tmp_path)
    with pytest.raises(BookError):
        find_main(tmp_path / "missing")


def test_unknown_theorem_packages_degrade_gracefully(parse):
    p = parse(r"""
\begin{mdthm}\label{md:a} framed \end{mdthm}
\begin{tcbthm}{Title}{x} tcb theorem \end{tcbthm}
\begin{conjecture} undeclared env \end{conjecture}
See \ref{md:a}.
""", cls="article", preamble=r"""
\usepackage{amsthm,mdframed,tcolorbox}
\newmdtheoremenv[linewidth=1pt]{mdthm}{Framed Theorem}
\newtcbtheorem[number within=section]{tcbthm}{TCB Theorem}{colback=red}{th}
""")
    assert nodes_by_id(p)["md:a"]["number"] == "1"
    assert p.graph["book"]["types"]["mdthm"]["display"] == "Framed Theorem"
    assert "tcb theorem" in p.book_html and "undeclared env" in p.book_html
    assert any("conjecture" in w["message"] for w in p.report["warnings"])
    assert ("md:a", "1") in xrefs(p.book_html)


def test_no_book_specific_names_in_package():
    """Nothing QuantBook-specific (env names, label prefixes, titles) may be hardcoded."""
    from pathlib import Path
    import texgraph
    pkg = Path(texgraph.__file__).parent
    text = "\n".join(p.read_text() for p in pkg.rglob("*.py")) + (pkg / "prerender" / "prerender.mjs").read_text()
    for needle in ("intuition", "pitfall", "Quant Lens", "mt-", "QuantBook", "measure-theory"):
        assert needle not in text, needle


def test_ntheorem_style_and_unstyled_defaults(parse):
    p = parse(r"""
\begin{Theorem}\label{T} a \end{Theorem}
\begin{Def} b \end{Def}
""", cls="report", preamble=r"""
\usepackage{ntheorem}
\theoremstyle{break}
\newtheorem{Theorem}{Theorem}
\newtheorem{Def}[Theorem]{Definition}
""")
    n = nodes_by_id(p)
    assert n["T"]["number"] == "1" and n["Def-2"]["unlabeled"] is True
    assert p.graph["book"]["types"]["Def"]["abbrev"] == "Def"
