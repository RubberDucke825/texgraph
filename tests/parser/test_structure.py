"""File structure and document-level constructs (task: parser generality, item 4)."""
from conftest import PREAMBLE, nodes_by_id, text_of, xrefs
from texgraph.parser import parse_book


def test_import_subimport_subfile_input_path(parse):
    p = parse(r"""
\import{parts/}{one}
\subfile{sub/two}
\input{three}
""", preamble=PREAMBLE + r"\usepackage{import,subfiles}\makeatletter\def\input@path{{inc/}}\makeatother",
        files={
            "parts/one.tex": r"\chapter{One}\begin{theorem}\label{t1} a \end{theorem}\subimport{deeper/}{x}",
            "parts/deeper/x.tex": r"\begin{lemma}\label{l1} from deeper \end{lemma}",
            "sub/two.tex": "\\documentclass[../main.tex]{subfiles}\n\\begin{document}\n"
                           r"\begin{theorem}\label{t2} sub \end{theorem}" "\n\\end{document}\n",
            "inc/three.tex": r"\begin{theorem}\label{t3} via input@path \end{theorem}",
        })
    n = nodes_by_id(p)
    assert set(n) == {"t1", "l1", "t2", "t3"}
    assert n["l1"]["location"]["file"] == "parts/deeper/x.tex"
    assert "subfiles" not in text_of(p.book_html) and not p.report["warnings"]


def test_comment_env_and_conditionals(parse):
    p = parse(r"""
\begin{comment} \begin{theorem}\label{hidden1} x \end{theorem} \end{comment}
\iffalse \begin{theorem}\label{hidden2} x \end{theorem} \input{missing} \fi
\ifarxiv \begin{theorem}\label{arx} kept \end{theorem}\else \begin{theorem}\label{journal} x \end{theorem}\fi
\begin{theorem}\label{shown} y \end{theorem}
""", preamble=PREAMBLE + r"\usepackage{comment}\newif\ifarxiv\arxivtrue")
    assert set(nodes_by_id(p)) == {"arx", "shown"}
    assert not p.report["warnings"]


def test_abstract_quote_center_verbatim(parse):
    p = parse(r"""
\begin{abstract} We study things. \end{abstract}
\begin{quote} Quoted. \end{quote}
\begin{quotation} Long quote. \end{quotation}
\begin{center} Centered \end{center}
\begin{verbatim}
x < y && \foo
\end{verbatim}
\begin{lstlisting}[language=C]
int x;
\end{lstlisting}
\begin{minted}{python}
print(1)
\end{minted}
Inline \verb|a_b| and \lstinline{c_d}.
""", cls="article")
    h = p.book_html
    assert '<section class="abstract">' in h and "We study things." in h
    assert '<blockquote class="quote">' in h and '<blockquote class="quotation">' in h
    assert '<div class="center">' in h
    assert '<pre class="verbatim">x &lt; y &amp;&amp; \\foo</pre>' in h
    assert '<pre class="verbatim">int x;</pre>' in h and '<pre class="verbatim">print(1)</pre>' in h
    assert "<code>a_b</code>" in h and "<code>c_d</code>" in h


def test_figures_tables_and_refs(parse):
    p = parse(r"""
\chapter{C}
\begin{figure}[ht]\centering\caption{A plot}\label{fig:a}\end{figure}
\begin{table*}\caption{Data}\label{tab:a}
\begin{tabular}{|l|c|r|}\hline
a & b & c \\ \hline
\multicolumn{2}{c}{wide} & z \\
\hline
\end{tabular}\end{table*}
\begin{theorem}\label{t} See \cref{fig:a}, \Cref{tab:a}, \ref{fig:a}, \nameref{sec:x}, \namecref{t}, \vref{t}. \end{theorem}
\section{Named}\label{sec:x}
""")
    got = dict(xrefs(p.book_html))
    assert got["fig:a"] in ("Figure 1.1", "1.1") and got["tab:a"] == "Table 1.1"
    assert ("sec:x", "Named") in xrefs(p.book_html) and ("t", "Theorem") in xrefs(p.book_html)
    assert p.label_numbers["fig:a"] == "1.1"
    h = p.book_html
    assert '<table class="tabular" data-cols="3">' in h and '<td colspan="2">wide</td>' in h
    assert 'class="rule-above"' in h and "rule-below" in h
    kinds = {r["label"]: r["kind"] for r in p.report["non_result_refs"]}
    assert kinds["fig:a"] == "other" and not p.report["unresolved_refs"]


def test_footnotes_accents_ligatures(parse):
    p = parse(r"""
Caf\'e na\"ive \^ole \`a ma\~nana fa\c{c}ade Stra\ss e \ae\oe \o\l{} \'{\i}.
A\textendash B\textemdash C -- D --- E \ldots{} \dots{} and\slash or ``q'' `s'.
Text\footnote{Note one.} more\footnotemark{} \footnotetext{Note two.}
""", cls="article")
    t = text_of(p.book_html)
    assert "Café naïve ôle à mañana façade Straße æœøł í." in t
    assert "A–B—C – D — E … … and/or “q” ‘s’." in t
    assert "Note one." in t and "Note two." in t and '<sup class="footnotemark">2</sup>' in p.book_html


def test_citations_from_bib_and_bibliography(parse):
    bib = r"""
@string{spr = "Springer"}
@book{knuth84, author = {Donald E. Knuth}, title = {The {\TeX}book}, publisher = "Addison-Wesley", year = 1984}
@article{ab, author = {Alpha, Ann and Beta, Bob}, title = {Two}, journal = spr # " J.", year = {2001}}
@misc{many, author = {A. One and B. Two and C. Three}, title = {Three}, year = {2010}}
@misc{unused, author = {Zed}, title = {Never cited}, year = {1999}}
"""
    p = parse(r"""
See \cite{knuth84}, \citet{ab}, \citep[p.~5]{many}, \cite{knuth84,ab} and \cite{nokey}.
\bibliographystyle{plain}
\bibliography{refs}
""", cls="article", preamble=r"\usepackage{natbib}", files={"refs.bib": bib})
    t = text_of(p.book_html)
    assert "[Knuth 1984]" in t and "Alpha and Beta (2001)" in t and "[One et al. 2010, p. 5]" in t
    assert "[Knuth 1984; Alpha and Beta 2001]" in t and "[nokey]" in t
    h = p.book_html
    assert '<section class="bibliography">' in h and 'id="bib-knuth84"' in h and "Never cited" not in h
    assert "The TeXbook" in t and "Springer J." in t
    assert "refs.bib" in [f["path"] for f in p.graph["book"]["source_files"]]


def test_thebibliography_numeric_and_natbib_labels(parse):
    p = parse(r"""
\cite{a} \cite{b} \citet{c}
\begin{thebibliography}{9}
\bibitem{a} First.
\bibitem[Lbl]{b} Second.
\bibitem[Smith et~al.(2020)]{c} Third.
\end{thebibliography}
""", cls="article")
    t = text_of(p.book_html)
    assert "[1] [Lbl] Smith et al. (2020)" in t
    assert 'id="bib-c"' in p.book_html


def test_maketitle_with_and_thanks_affil(parse):
    p = parse(r"\maketitle", cls="article", preamble=r"""
\usepackage{authblk}
\title{A Paper\thanks{Funded.}}
\author{Ann Alpha \and Bob Beta}
\affil{Some University}
\date{May 2020}""")
    h = p.book_html
    assert '<div class="author">Ann Alpha, Bob Beta</div>' in h
    assert '<div class="affiliation">Some University</div>' in h and '<div class="date">May 2020</div>' in h
    assert "Funded." in h and p.graph["book"]["title"].startswith("A Paper")


def test_missing_begin_document(tmp_path):
    (tmp_path / "frag.tex").write_text(
        "\\documentclass{article}\\usepackage{amsthm}\\newtheorem{theorem}{Theorem}\n"
        "\\begin{theorem}\\label{t} x \\end{theorem}\n")
    p = parse_book(tmp_path / "frag.tex", output="none")
    assert set(nodes_by_id(p)) == {"t"}
    assert any("begin{document}" in w["message"] for w in p.report["warnings"])


def test_beamer_frames(parse):
    p = parse(r"""
\begin{frame}{Title one}\begin{itemize}\item<2-> a\end{itemize}\pause\only<3>{shown}\end{frame}
\begin{frame}[fragile]\frametitle{Two} body \end{frame}""", cls="beamer", preamble="")
    h = p.book_html
    assert h.count('<section class="frame">') == 2 and "Title one" in h and "Two" in h
    assert "&lt;" not in h and "shown" in h
    assert not [w for w in p.report["warnings"] if "unknown" in w["message"]]
