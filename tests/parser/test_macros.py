from texgraph.parser.preamble import scan
from texgraph.parser.tokenizer import join, tokenize


def expand(preamble: str, tex: str) -> str:
    decl = scan(tokenize(preamble))
    return join(decl.macros.expand(tokenize(tex)))


def test_digit_macro_and_renewcommand():
    pre = r"\newcommand{\1}{\mathbf{1}}\renewcommand{\P}{\mathbb{P}}\newcommand{\E}{\mathbb{E}}"
    assert expand(pre, r"\E[\1_{A}] = \P(A)") == r"\mathbb{E}[\mathbf{1}_{A}] = \mathbb{P}(A)"
    assert expand(pre, r"\E X") == r"\mathbb{E}X"


def test_arguments_defaults_and_nesting():
    pre = (r"\newcommand{\norm}[1]{\left\lVert #1 \right\rVert}"
           r"\newcommand*{\inner}[2][x]{\langle #1, #2\rangle}"
           r"\newcommand\foo{\alpha}"
           r"\newcommand{\T}{^{\!\top}}")
    assert expand(pre, r"\norm{\norm{v}}") == r"\left\lVert \left\lVert v \right\rVert \right\rVert"
    assert expand(pre, r"\inner{y}") == r"\langle x, y\rangle"
    assert expand(pre, r"\inner[a]{b}") == r"\langle a, b\rangle"
    assert expand(pre, r"\foo x") == r"\alpha x"          # no \alphax
    assert expand(pre, r"\norm v") == r"\left\lVert v \right\rVert"
    assert expand(pre, r"A\T B") == r"A^{\!\top}B"


def test_def_let_declaremathoperator_providecommand():
    pre = (r"\def\pair#1#2{(#1,#2)}\let\iff\Leftrightarrow\DeclareMathOperator*{\argmin}{arg\,min}"
           r"\DeclareMathOperator{\tr}{tr}\newcommand{\R}{\mathbb{R}}\providecommand{\R}{X}")
    assert expand(pre, r"\pair{a}{b}") == "(a,b)"
    assert expand(pre, r"\argmin_x \tr A") == r"\operatorname*{arg\,min}_x \operatorname{tr}A"
    assert expand(pre, r"\R") == r"\mathbb{R}"
    decl = scan(tokenize(pre))
    assert decl.macros.mathjax_macros()["pair"] == ["(#1,#2)", 2]


def test_recursion_is_capped():
    table = scan(tokenize(r"\def\loop{\loop x}")).macros
    out = table.expand(tokenize(r"\loop"))
    assert table.warnings and "depth cap" in table.warnings[0]["message"]
    assert len(out) < 10_000


def test_macros_expand_in_rendered_math_and_text(parse):
    p = parse(r"""
\chapter{C}
\begin{theorem}\label{thm:a} $\1_A \le \E X$ and \stress{bold}. \end{theorem}
""", preamble=r"""
\usepackage{amsthm}\newtheorem{theorem}{Theorem}[chapter]
\newcommand{\1}{\mathbf{1}}\newcommand{\E}{\mathbb{E}}\newcommand{\stress}[1]{\textbf{#1}}
""")
    st = p.graph["nodes"][0]["statement_html"]
    assert r"\mathbf{1}_A \le \mathbb{E}X" in st
    assert "<strong>bold</strong>" in st
