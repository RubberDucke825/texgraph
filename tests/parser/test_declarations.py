"""Declaration forms beyond \\newtheorem / \\newcommand (task: parser generality)."""
from conftest import PREAMBLE, nodes_by_id, text_of, xrefs


def math_tex(p) -> str:
    return text_of(p.book_html)


def test_newtcbtheorem_usage_label_prefix_and_star(parse):
    p = parse(r"""
\section{S}
\begin{mythm}{Main result}{main} body \end{mythm}
\begin{mythm*}{Aside}{} unnumbered \end{mythm*}
\begin{mythm}{}{second} more, see \cref{th:main}. \end{mythm}
""", cls="article", preamble=r"""
\usepackage{amsthm,tcolorbox,cleveref}\tcbuselibrary{theorems}
\newtcbtheorem[number within=section]{mythm}{My Theorem}{colback=red}{th}
""")
    n = nodes_by_id(p)
    assert set(n) == {"th:main", "th:second"}
    assert n["th:main"]["number"] == "1.1" and n["th:second"]["number"] == "1.2"
    assert n["th:main"]["name_tex"] == "Main result" and n["th:second"]["name_tex"] == ""
    assert {(e["from"], e["to"]) for e in p.graph["edges"]} == {("th:main", "th:second")}
    assert "Aside" in text_of(p.book_html) and "unnumbered" in p.book_html


def test_newtcbtheorem_shared_counter(parse):
    p = parse(r"\begin{tthm}{A}{a} x \end{tthm}\begin{tdef}{B}{b} y \end{tdef}", cls="article",
              preamble=r"""\usepackage{tcolorbox}
\newtcbtheorem{tthm}{Theorem}{}{thm}
\newtcbtheorem[use counter from=tthm]{tdef}{Definition}{}{def}""")
    assert {k: v["number"] for k, v in nodes_by_id(p).items()} == {"thm:a": "1", "def:b": "2"}


def test_xparse_commands_in_math_and_text(parse):
    p = parse(r"""
\begin{theorem}\label{t} $\norm{x} + \norm[p]{y} + \pair{a}{b} + \opt*{z}$ and \hello[Bob].
\end{theorem}""", preamble=PREAMBLE + r"""
\NewDocumentCommand{\norm}{O{2} m}{\lVert #2\rVert_{#1}}
\DeclareDocumentCommand\pair{m m}{(#1,#2)}
\NewDocumentCommand{\opt}{s m}{\IfBooleanTF{#1}{#2^*}{#2}}
\NewDocumentCommand{\hello}{o}{Hello\IfValueT{#1}{, #1}}
""")
    t = text_of(p.book_html)
    assert r"\lVert x\rVert_{2}" in t and r"\lVert y\rVert_{p}" in t and "(a,b)" in t and "z^*" in t
    assert "Hello, Bob." in t


def test_paired_delimiters(parse):
    p = parse(r"$\abs{x} \abs*{\frac12} \abs[\big]{y} \set{1,2}$", preamble=PREAMBLE + r"""
\usepackage{mathtools}
\DeclarePairedDelimiter{\abs}{\lvert}{\rvert}
\DeclarePairedDelimiterX{\set}[1]{\{}{\}}{#1}
""")
    t = text_of(p.book_html)
    assert r"\lvert x\rvert" in t and r"\left\lvert \frac12\right\rvert" in t
    assert r"\big\lvert" in t and r"\{ 1,2\}" in t.replace("\\{1", "\\{ 1")


def test_ensuremath_xspace_providecommand_let(parse):
    p = parse(r"Let \R be given and $x \in \R$; also \RR, $\one$.", preamble=PREAMBLE + r"""
\usepackage{xspace}
\newcommand{\R}{\ensuremath{\mathbb{R}}\xspace}
\providecommand{\R}{WRONG}
\let\RR\R
\newcommand{\one}{1}
""")
    t = text_of(p.book_html)
    assert "WRONG" not in t and "ensuremath" not in t and "xspace" not in t
    assert t.count(r"\mathbb{R}") == 3 and "unknown command" not in str(p.report["warnings"])


def test_ifnextchar_macro_left_unknown(parse):
    p = parse(r"Use \foo here.", preamble=PREAMBLE + r"""
\makeatletter
\newcommand{\foo}{\@ifnextchar[{\foo@opt}{\foo@noopt}}
\makeatother""")
    assert "foo" in text_of(p.book_html)
    assert any("\\foo" in w["message"] for w in p.report["warnings"])


def test_counters_swapnumbers_ntheorem_and_late_declarations(parse):
    p = parse(r"""
\chapter{A}\section{S}
\begin{theorem}\label{a} x \end{theorem}
\theoremstyle{plain}\newtheorem{late}[theorem]{Late}
\begin{late}\label{b} y \end{late}
\setcounter{theorem}{9}
\begin{theorem}\label{c} z \end{theorem}
\begin{plainthm}\label{d} w \end{plainthm}
\begin{nonum}\label{e} v \end{nonum}
\begin{fromhook}\label{h} u \end{fromhook}
""", preamble=r"""
\usepackage{amsthm}
\swapnumbers
\newtheorem{theorem}{Theorem}[section]
\counterwithout{theorem}{section}
\counterwithin{theorem}{chapter}
\newtheorem{plainthm}{Plain}
\counterwithin*{plainthm}{chapter}
\theoremseparator{:}\theoremheaderfont{\bfseries}
\theoremstyle{nonumberplain}
\newtheorem{nonum}{Unnumbered}
\setcounter{chapter}{4}
\AtBeginDocument{\theoremstyle{plain}\newtheorem{fromhook}{Hook}}
""")
    n = {k: v["number"] for k, v in nodes_by_id(p).items()}
    assert n == {"a": "5.1", "b": "5.2", "c": "5.10", "d": "1", "h": "1"}
    assert p.graph["book"]["types"]["fromhook"]["display"] == "Hook"   # declared in \AtBeginDocument
    assert not [w for w in p.report["warnings"] if "unknown" in w["message"]]
