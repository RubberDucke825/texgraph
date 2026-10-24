"""Theorem environments provided by document classes (texgraph/parser/classes.py)."""
import pytest

from conftest import nodes_by_id
from texgraph.parser import parse_book

BODY = r"""
\section{S}
\begin{theorem}\label{t1} a \end{theorem}
\begin{lemma}\label{l1} b \end{lemma}
\begin{definition}\label{d1} c \end{definition}
\begin{remark}\label{r1} d \end{remark}
\begin{claim}\label{c1} e \end{claim}
\section{T}
\begin{lemma}\label{l2} f \end{lemma}
"""


def numbers(p):
    return {k: v["number"] for k, v in nodes_by_id(p).items()}


@pytest.fixture
def parse_opts(tmp_path):
    """parse with class options: parse_opts(body, cls, "opt1,opt2", preamble)"""
    count = [0]

    def _p(body, cls, opts="", preamble=""):
        count[0] += 1
        d = tmp_path / f"o{count[0]}"
        d.mkdir()
        (d / "main.tex").write_text(f"\\documentclass[{opts}]{{{cls}}}\n{preamble}\n"
                                    f"\\begin{{document}}\n{body}\n\\end{{document}}\n")
        return parse_book(d, output="none")
    return _p


def test_llncs_default_own_counters(parse):
    p = parse(BODY, preamble="", cls="llncs")
    assert numbers(p) == {"t1": "1", "l1": "1", "d1": "1", "l2": "2"}   # remark, claim: not nodes
    assert "Claim" in p.book_html and "Remark" in p.book_html
    assert not any("unknown environment" in w["message"] for w in p.report["warnings"])


def test_llncs_envcountsame_and_envcountsect(parse_opts):
    p = parse_opts(BODY, "llncs", "envcountsame")
    assert numbers(p) == {"t1": "1", "l1": "2", "d1": "3", "l2": "5"}   # remark steps the shared counter
    p = parse_opts(BODY, "llncs", "envcountsame,envcountsect")
    assert numbers(p) == {"t1": "1.1", "l1": "1.2", "d1": "1.3", "l2": "2.1"}


def test_acmart_shared_counter_within_section(parse, parse_opts):
    p = parse(BODY.replace(r"\begin{remark}\label{r1} d \end{remark}", "")
              .replace(r"\begin{claim}\label{c1} e \end{claim}", ""), preamble="", cls="acmart")
    assert numbers(p) == {"t1": "1.1", "l1": "1.2", "d1": "1.3", "l2": "2.1"}
    p = parse_opts(BODY, "acmart", "acmthm=false")
    assert numbers(p) == {}


def test_book_declaration_wins_over_class(parse):
    p = parse(BODY, preamble=r"\usepackage{amsthm}\newtheorem{lemma}{Hilfssatz}", cls="llncs")
    assert p.graph["book"]["types"]["lemma"]["display"] == "Hilfssatz"


def test_beamer_unnumbered_unless_template_numbered(parse):
    body = r"\begin{frame}\begin{theorem}\label{bt} x \end{theorem}\end{frame}"
    p = parse(body, preamble="", cls="beamer")
    assert numbers(p) == {} and "Theorem" in p.book_html
    p = parse(body, preamble=r"\setbeamertemplate{theorems}[numbered]", cls="beamer")
    assert numbers(p) == {"bt": "1"}


def test_unknown_local_class_contributes_theorems_only(parse):
    cls = r"""\NeedsTeXFormat{LaTeX2e}\ProvidesClass{mythesis}\LoadClass{book}
\RequirePackage{amsthm}\newtheorem{satz}{Satz}[chapter]
\renewcommand{\maketitle}{\@title BROKEN}"""
    p = parse(r"\chapter{C}\maketitle\begin{satz}\label{s} x \end{satz}", preamble="", cls="mythesis",
              files={"mythesis.cls": cls})
    assert numbers(p) == {"s": "1.1"} and "BROKEN" not in p.book_html
