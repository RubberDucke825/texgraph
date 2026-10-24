from conftest import nodes_by_id


def test_shared_counter_and_chapter_reset(parse):
    p = parse(r"""
\chapter{One}
\begin{definition}[A]\label{def:a} x \end{definition}
\begin{theorem}\label{thm:b} y \end{theorem}
\begin{lemma}\label{lem:c} z \end{lemma}
\chapter{Two}
\begin{lemma}\label{lem:d} w \end{lemma}
\begin{theorem}\label{thm:e} v \end{theorem}
""")
    n = nodes_by_id(p)
    assert [n[k]["number"] for k in ("def:a", "thm:b", "lem:c", "lem:d", "thm:e")] == \
        ["1.1", "1.2", "1.3", "2.1", "2.2"]
    assert n["lem:d"]["location"]["chapter"] == "2"


def test_starred_and_remark_envs_are_not_nodes(parse):
    p = parse(r"""
\chapter{C}
\begin{theorem}\label{thm:a} a \end{theorem}
\begin{remark}\label{rem:r} not a node \end{remark}
\begin{theorem*} unnumbered \end{theorem*}
\begin{theorem}\label{thm:b} b \end{theorem}
""", preamble=r"""
\usepackage{amsthm}
\newtheorem{theorem}{Theorem}[chapter]
\newtheorem*{theorem*}{Theorem}
\theoremstyle{remark}
\newtheorem{remark}[theorem]{Remark}
""")
    n = nodes_by_id(p)
    assert set(n) == {"thm:a", "thm:b"}
    # a numbered remark-style env still steps the shared counter
    assert n["thm:b"]["number"] == "1.3"
    assert p.label_numbers["rem:r"] == "1.2"
    assert '<div class="remark remark-remark" id="rem:r">' in p.book_html
    assert '<div class="remark remark-theorem-star">' in p.book_html
    assert set(p.graph["book"]["types"]) == {"theorem"}


def test_frontmatter_part_and_starred_chapters(parse):
    p = parse(r"""
\frontmatter
\chapter{Preface}
\begin{theorem}\label{thm:pre} a \end{theorem}
\mainmatter
\part{P}
\chapter*{Unnumbered}
\chapter{First}\label{ch:first}
\section{S}\label{sec:s}
\subsection{Sub}\label{sec:sub}
\subsubsection{Subsub}\label{sec:subsub}
\begin{theorem}\label{thm:x} a \end{theorem}
\part{Q}
\chapter{Second}\label{ch:second}
""")
    ln = p.label_numbers
    assert ln["ch:first"] == "1" and ln["ch:second"] == "2"
    assert ln["sec:s"] == "1.1" and ln["sec:sub"] == "1.1.1"
    assert ln["sec:subsub"] == "1.1.1"      # book: secnumdepth 2, subsubsection unnumbered
    n = nodes_by_id(p)
    assert n["thm:pre"]["number"] == "0.1"   # as LaTeX prints it before any numbered chapter
    assert n["thm:x"]["number"] == "1.1"
    assert n["thm:x"]["location"]["section"] == "1.1"
    assert n["thm:x"]["location"]["section_title"] == "S"
    assert '<h1 class="chapter" id="auto-sec-' in p.book_html          # \chapter* and frontmatter
    assert '<h1 class="part" id="auto-sec-' in p.book_html and 'data-number="II"' in p.book_html


def test_equation_numbering(parse):
    p = parse(r"""
\chapter{A}
\begin{equation}\label{eq:a} a \end{equation}
\begin{align}
x &= 1 \label{eq:b}\\
y &= 2 \nonumber\\
z &= 3 \tag{$\ast$}\label{eq:star}\\
w &= 4 \label{eq:c}
\end{align}
\begin{align*} p &= q \end{align*}
\[ r \]
\begin{gather} g \label{eq:g} \end{gather}
\chapter{B}
\begin{equation}\label{eq:d} d \end{equation}
\begin{multline} m \\ n \label{eq:m} \end{multline}
""")
    ln = p.label_numbers
    assert ln["eq:a"] == "1.1" and ln["eq:b"] == "1.2" and ln["eq:c"] == "1.3"
    assert ln["eq:star"] == r"$\ast$"
    assert ln["eq:g"] == "1.4" and ln["eq:d"] == "2.1" and ln["eq:m"] == "2.2"
    html = p.book_html
    assert r"\tag{1.2}" in html and r"\tag{1.3}" in html and r"\tag{$\ast$}" in html
    assert 'id="eq:b" data-number="(1.2)"' in html
    assert 'id="eq:c"' in html          # second label of the align is still an anchor
    assert r"\label" not in html and r"\nonumber" not in html


def test_own_counter_numberwithin_section_and_article(parse):
    p = parse(r"""
\section{One}
\begin{theorem}\label{thm:a} a \end{theorem}
\begin{equation}\label{eq:a} e \end{equation}
\section{Two}
\begin{theorem}\label{thm:b} b \end{theorem}
\begin{example}\label{ex:a} c \end{example}
""", cls="article", preamble=r"""
\usepackage{amsthm}
\newtheorem{theorem}{Theorem}[section]
\newtheorem{example}{Example}
""")
    n = nodes_by_id(p)
    assert n["thm:a"]["number"] == "1.1" and n["thm:b"]["number"] == "2.1"
    assert n["ex:a"]["number"] == "1"
    assert p.label_numbers["eq:a"] == "1"


def test_thmtools_declaretheorem(parse):
    p = parse(r"""
\chapter{A}
\begin{theorem}\label{thm:a} a \end{theorem}
\begin{lemma}\label{lem:a} b \end{lemma}
\begin{note} unnumbered \end{note}
\begin{claim}\label{cl:a} c \end{claim}
""", preamble=r"""
\usepackage{amsthm,thmtools}
\declaretheorem[name=Theorem, numberwithin=chapter]{theorem}
\declaretheorem[sibling=theorem]{lemma}
\declaretheorem[numbered=no, style=remark]{note}
\declaretheorem[name=Claim]{claim}
""")
    n = nodes_by_id(p)
    assert n["thm:a"]["number"] == "1.1" and n["lem:a"]["number"] == "1.2"
    assert n["cl:a"]["number"] == "1"
    assert p.graph["book"]["types"]["lemma"]["display"] == "Lemma"
    assert "note" not in p.graph["book"]["types"]


def test_appendix_chapters(parse):
    p = parse(r"""
\chapter{A}\label{ch:a}
\appendix
\chapter{Extra}\label{ch:x}
\begin{theorem}\label{thm:x} a \end{theorem}
See \cref{ch:x}.
""")
    assert p.label_numbers["ch:x"] == "A"
    assert nodes_by_id(p)["thm:x"]["number"] == "A.1"
    assert "Appendix A" in p.book_html


def test_renewcommand_the_counter(parse):
    p = parse(r"""
\section{S}
\begin{assumption}\label{as:a} a \end{assumption}
\begin{assumption}\label{as:b} b \end{assumption}
\begin{theorem}\label{thm:a} c \end{theorem}
\begin{equation}\label{eq:a} e \end{equation}
See \cref{as:b}.
""", cls="article", preamble=r"""
\usepackage{amsmath,amsthm,cleveref}
\newtheorem{assumption}{Assumption}
\renewcommand{\theassumption}{A\arabic{assumption}}
\newtheorem{theorem}{Theorem}[section]
\renewcommand{\thetheorem}{\thesection.\Alph{theorem}}
\renewcommand{\theequation}{\roman{equation}}
""")
    n = nodes_by_id(p)
    assert n["as:a"]["number"] == "A1" and n["as:b"]["number"] == "A2"
    assert n["thm:a"]["number"] == "1.A"
    assert p.label_numbers["eq:a"] == "i"
    assert "assumption A2" in p.book_html


def test_def_the_counter_with_numberwithin(parse):
    p = parse(r"""
\section{S}
\begin{theorem}\label{thm:a} a \end{theorem}
\begin{equation}\label{eq:a} e \end{equation}
\section{T}
\begin{theorem}\label{thm:b} b \end{theorem}
\begin{equation}\label{eq:b} f \end{equation}
""", cls="article", preamble=r"""
\usepackage{amsmath,amsthm}
\numberwithin{equation}{section}
\newtheorem{theorem}{Theorem}[section]
\def\thetheorem{T\thesection-\roman{theorem}}
""")
    n = nodes_by_id(p)
    assert n["thm:a"]["number"] == "T1-i" and n["thm:b"]["number"] == "T2-i"
    assert p.label_numbers["eq:a"] == "1.1" and p.label_numbers["eq:b"] == "2.1"
