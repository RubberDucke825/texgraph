from conftest import PREAMBLE, nodes_by_id, text_of


def test_enumitem_mapping(parse):
    p = parse(r"""
\begin{enumerate}[label=(\alph*)] \item a \item b \end{enumerate}
\begin{enumerate}[label=(\roman*),start=4] \item iv \item[(x)] custom \item v \end{enumerate}
\begin{enumerate}[label=\arabic*.] \item one \end{enumerate}
\begin{enumerate}[label=\Alph*)] \item A \end{enumerate}
\begin{enumerate}[label={\textbf{Step} \arabic*:}] \item s \end{enumerate}
\begin{enumerate} \item x \begin{enumerate} \item n1 \item n2 \begin{enumerate} \item deep \end{enumerate} \end{enumerate} \item y \end{enumerate}
\begin{enumerate} \item[$\star$] m \end{enumerate}
\begin{itemize} \item[$\star$] custom \item plain \end{itemize}
\begin{description} \item[Term] meaning \end{description}
""", preamble=r"\usepackage{enumitem}")
    h = p.book_html
    assert ('<ol class="enum enum-labeled enum-paren" type="a" data-label-template="(*)">'
            '<li data-label="(a)">a</li><li data-label="(b)">b</li></ol>') in h
    # start= honoured; \item[..] keeps its own text and does not step the counter
    assert ('type="i" start="4" data-label-template="(*)"><li data-label="(iv)">iv</li>'
            '<li class="custom-label" data-label="(x)">custom</li><li data-label="(v)">v</li>') in h
    assert '<ol class="enum enum-labeled" type="1" data-label-template="*."><li data-label="1.">one</li>' in h
    assert '<ol class="enum enum-labeled enum-rparen" type="A" data-label-template="*)"><li data-label="A)">' in h
    assert '<li data-label="Step 1:">s</li>' in h
    # nested enumerates: default level labels and their own counters
    assert '<li data-label="1."><p>x</p><ol class="enum enum-labeled enum-paren" type="a"' in h
    assert '<li data-label="(a)">n1</li><li data-label="(b)">' in h and '<li data-label="i.">deep</li>' in h
    assert '<li data-label="2.">y</li>' in h
    # a custom label with math stays rendered HTML
    assert '<li class="custom-label" data-label=""><span class="item-label"><span class="math">' in h
    assert '<ul class="itemize"><li class="custom-label"><span class="item-label">' in h
    assert '<dl class="description"><dt>Term</dt><dd>meaning</dd></dl>' in h


def test_item_labels_resolve_for_refs(parse):
    p = parse(r"""
\begin{enumerate}[label=(\roman*),start=3] \item a \item b\label{it:b} \end{enumerate}
See \ref{it:b}.
""", preamble=r"\usepackage{enumitem}")
    assert p.label_numbers["it:b"] == "(iv)"


def test_unknown_command_and_environment_fallback(parse):
    p = parse(r"""
Text \frobnicate{arg}[x] more.
\begin{weirdbox}[opt] inside \emph{it} \end{weirdbox}
""")
    h = p.book_html
    assert '<span class="tex-unknown" title="\\frobnicate not supported">\\frobnicate{arg}[x]</span>' in h
    assert '<div class="env-unknown env-weirdbox">' in h and "<em>it</em>" in h
    msgs = [w["message"] for w in p.report["warnings"]]
    assert any("frobnicate" in m for m in msgs) and any("weirdbox" in m for m in msgs)
    assert all(w["file"] == "main.tex" and w["line"] > 0 for w in p.report["warnings"])


def test_malformed_input_does_not_kill_document(parse):
    p = parse(r"""
\chapter{C}
\begin{theorem}\label{thm:a} unclosed group { here \end{theorem}
\begin{lemma}\label{lem:b} broken $math \end{lemma}
stray \end{itemize} and }
\begin{theorem}\label{thm:c} After the mess. \end{theorem}
\begin{proposition}\label{prop:d} never closed
""")
    ids = set(nodes_by_id(p))
    assert {"thm:a", "lem:b", "thm:c", "prop:d"} <= ids
    assert "After the mess." in nodes_by_id(p)["thm:c"]["statement_html"]
    assert len(p.report["warnings"]) >= 4
    assert p.book_html.count('<section class="result ') == 4


def test_renderer_exception_falls_back_to_source(parse, monkeypatch):
    from texgraph.parser import render

    real = render.Walker._list

    def boom(self, env, ctx, out):
        if "boom" in render.src(env.children):
            raise RuntimeError("synthetic")
        return real(self, env, ctx, out)
    monkeypatch.setattr(render.Walker, "_list", boom)
    p = parse(r"""
Before.
\begin{itemize} \item boom \end{itemize}
\begin{itemize} \item fine \end{itemize}
After.
""")
    h = p.book_html
    assert '<pre class="tex-unknown">\\begin{itemize} \\item boom \\end{itemize}</pre>' in h
    assert "<li>fine</li>" in h and "After." in h
    assert any("synthetic" in w["message"] for w in p.report["warnings"])


def test_includes_comments_and_missing_input(parse):
    p = parse(r"""
\include{ch/one}
\input{missing-file}
\input{ch/two.tex}
""", files={
        "ch/one.tex": "\\chapter{One}\n% a comment \\cref{nope}\n50\\% done % trailing\n\\input{ch/nested}\n",
        "ch/nested.tex": "\\begin{theorem}\\label{thm:n} Nested. \\end{theorem}\n",
        "ch/two.tex": "Second\\\\line.\n",
    })
    assert "50% done" in p.book_html and "nope" not in p.book_html
    assert "Second<br>line." in p.book_html
    n = nodes_by_id(p)["thm:n"]
    assert n["location"]["file"] == "ch/nested.tex" and n["location"]["line"] == 1
    w = [x for x in p.report["warnings"] if "missing-file" in x["message"]]
    main_lines = (p.root / "main.tex").read_text().splitlines()
    assert w and w[0]["file"] == "main.tex"
    assert main_lines[w[0]["line"] - 1] == r"\input{missing-file}"
    assert {f["path"] for f in p.graph["book"]["source_files"]} >= {"main.tex", "ch/one.tex", "ch/nested.tex"}


def test_includeonly(parse):
    p = parse(r"\include{a}\include{b}", preamble=PREAMBLE + r"\includeonly{b}",
              files={"a.tex": "AAA", "b.tex": "BBB"})
    assert "BBB" in p.book_html and "AAA" not in p.book_html


def test_text_typography(parse):
    p = parse(r"""
``Quoted'' text---dash--range, it's e.g.\ fine~here. It\^o, \O{}ksendal, \'etale, \S 3, \ldots{} \textbf{b} \textit{i} \texttt{t} \textsc{s}.
\url{https://x.org/a_b} \href{https://y.org}{link} \cite[p.~4]{knuth,lamport} \footnote{A note.}
\noindent\medskip\vspace{1em}\hfill done
""")
    t = text_of(p.book_html)
    assert "“Quoted” text—dash–range, it’s e.g. fine here." in t
    assert "fine&nbsp;here" in p.book_html
    assert "Itô, Øksendal, étale, §3, …" in t        # TeX eats the space after \S
    assert '<a class="url" href="https://x.org/a_b">' in p.book_html
    assert '<a class="url" href="https://y.org">link</a>' in p.book_html
    assert '<span class="cite">[knuth, lamport, p.&nbsp;4]</span>' in p.book_html
    assert '<span class="footnote">A note.</span>' in p.book_html
    assert "<strong>b</strong> <em>i</em> <code>t</code>" in p.book_html
    assert "tex-unknown" not in p.book_html


def test_headings_ids_and_labels(parse):
    p = parse(r"""
\chapter{Alpha}\label{ch:a}
\section{Unlabeled}
\section{Labeled $x$}\label{sec:l}
Text \label{sec:later} here.
""")
    h = p.book_html
    assert '<h1 class="chapter" id="ch:a" data-number="1">Alpha</h1>' in h
    assert '<h2 class="section" id="auto-sec-1" data-number="1.1">Unlabeled</h2>' in h
    assert 'id="sec:l" data-number="1.2">Labeled' in h
    assert '<span class="label-anchor" id="sec:later"></span>' in h
    assert p.label_numbers["sec:later"] == "1.2"


def test_callout_titles_from_declaration(parse):
    p = parse(r"""
\begin{intuition}[Why it works] body \end{intuition}
\begin{intuition} untitled \end{intuition}
\begin{quant} q \end{quant}
\begin{plainbox}[T] b \end{plainbox}
\begin{boxed}{Given} c \end{boxed}
""", preamble=r"""
\usepackage[most]{tcolorbox}
\newtcolorbox{intuition}[1][]{enhanced, title={Intuition\if\relax\detokenize{#1}\relax\else: #1\fi}}
\newtcolorbox{quant}[1][]{breakable, title={Quant Lens\if\relax\detokenize{#1}\relax\else: #1\fi}}
\newtcolorbox{plainbox}[1][]{colback=red}
\newtcolorbox{boxed}[1]{title={Box: #1}}
""")
    h = p.book_html
    assert '<aside class="callout callout-intuition"><div class="callout-title">Intuition: Why it works</div>' in h
    assert '<div class="callout-title">Intuition</div><p>untitled</p>' in h
    assert '<aside class="callout callout-quant"><div class="callout-title">Quant Lens</div>' in h
    assert '<div class="callout-title">Plainbox: T</div>' in h
    assert '<div class="callout-title">Box: Given</div>' in h


def test_refs_in_callouts_make_no_edges(parse):
    p = parse(r"""
\chapter{C}
\begin{theorem}\label{thm:a} A \end{theorem}
\begin{theorem}\label{thm:b} B
\begin{pitfall} not \cref{thm:a} \end{pitfall}
\end{theorem}
""", preamble=PREAMBLE + r"\usepackage{tcolorbox}\newtcolorbox{pitfall}[1][]{title={Pitfall}}")
    assert p.graph["edges"] == []
    assert "Theorem 1.1" in p.book_html


def test_unknown_math_command_reports_error(parse):
    p = parse(r"Good $a^2$ and bad $x^1^2$ text.", output="svg")
    assert '<span class="tex-unknown"' in p.book_html
    assert "mjx-container" in p.book_html
    assert any("could not be typeset" in w["message"] for w in p.report["warnings"])


def test_name_text_and_html(parse):
    p = parse(r"""
\chapter{C}
\begin{definition}[$\sigma$-algebra \emph{gen}]\label{def:s} x \end{definition}
""")
    n = nodes_by_id(p)["def:s"]
    assert n["name_tex"] == r"$\sigma$-algebra \emph{gen}"
    assert n["name_text"] == r"$\sigma$-algebra gen"
    assert n["name_html"].startswith("<span>") and "<em>gen</em>" in n["name_html"]
    assert n["statement_tex"] == "x"


def test_opaque_environments_shown_as_source(parse):
    p = parse(r"""
Before.
\begin{tikzpicture} \draw (0,0) -- (1,1); \node at (0,0) {x}; \end{tikzpicture}
After \checkmark.
""")
    assert '<pre class="tex-unknown env-tikzpicture">\\begin{tikzpicture}' in p.book_html
    assert [w["message"] for w in p.report["warnings"]] == ["environment tikzpicture is not rendered; shown as source"]
    assert "After ✓." in p.book_html


def test_includegraphics_copied_to_assets(parse, tmp_path):
    from texgraph.parser import write_outputs
    p = parse(r"\includegraphics[width=3cm]{plot} \includegraphics{nothere}",
              preamble=r"\usepackage{graphicx}\graphicspath{{figures/}}",
              files={"figures/plot.png": "PNG"})
    assert '<img class="graphic" src="data/assets/figures/plot.png" alt="">' in p.book_html
    assert any("nothere" in w["message"] for w in p.report["warnings"])
    write_outputs(p, tmp_path / "out")
    assert (tmp_path / "out" / "assets" / "figures" / "plot.png").read_text() == "PNG"


def test_tabular(parse):
    p = parse(r"\begin{tabular}{|c|c|}\hline a & $b$ \\ \multicolumn{2}{c}{wide} \\ \hline\end{tabular}")
    assert ('<table class="tabular" data-cols="2"><tbody><tr class="rule-above"><td>a</td>'
            '<td><span class="math">\\(b\\)</span></td></tr>'
            '<tr class="rule-below"><td colspan="2">wide</td></tr></tbody></table>') in p.book_html


CONTAIN = r"""
\chapter{C}
\begin{theorem}\label{thm:open} Unclosed theorem.
\begin{lemma}\label{lem:next} Next result. \end{lemma}
\begin{proof} By \cref{thm:open}. \end{proof}
\begin{proposition}\label{prop:open2} Also unclosed, then a section.
\section{S}\label{sec:s}
\begin{weird}[a title] unknown and unclosed
\subsection{Sub}
\begin{theorem}\label{thm:last} Last. \end{theorem}
\begin{proof} \cref{lem:next}. \end{proof}
"""


def test_unclosed_result_is_contained(parse):
    p = parse(CONTAIN)
    n = nodes_by_id(p)
    assert set(n) == {"thm:open", "lem:next", "prop:open2", "thm:last"}
    assert n["thm:open"]["labels"] == ["thm:open"]
    assert "Next result" not in n["thm:open"]["statement_html"]
    assert "a section" in n["prop:open2"]["statement_html"]
    assert "unknown and unclosed" not in n["prop:open2"]["statement_html"]
    assert n["lem:next"]["proof_tex"] is not None and n["thm:last"]["proof_tex"] is not None
    assert {(e["from"], e["to"]) for e in p.graph["edges"]} == {("thm:open", "lem:next"), ("lem:next", "thm:last")}
    msgs = [(w["line"], w["message"]) for w in p.report["warnings"]]
    lines = (p.root / "main.tex").read_text().splitlines()
    for env, at in (("theorem", r"\begin{lemma}"), ("proposition", r"\section"), ("weird", r"\subsection")):
        hit = [m for ln, m in msgs if f"\\begin{{{env}}} never closed; closed at {at}" in m]
        assert hit, (env, msgs)
        assert lines[[ln for ln, m in msgs if m == hit[0]][0] - 1].startswith(f"\\begin{{{env}}}")
    # the unknown env keeps its optional argument as a title, not as "[a title]" text
    assert '<div class="env-unknown env-weird"><div class="env-title">a title</div>' in p.book_html
    assert "[a title]" not in p.book_html
    assert p.book_html.count('<section class="result ') == 4


def test_legitimate_nesting_is_not_auto_closed(parse):
    p = parse(r"""
\chapter{C}
\begin{theorem}\label{thm:a} A. \end{theorem}
\begin{proof}
\begin{lemma}\label{lem:inner} inner claim \end{lemma}
\begin{proof} inner proof \end{proof}
Back in the outer proof, by \cref{lem:inner}.
\end{proof}
""")
    n = nodes_by_id(p)
    assert "Back in the outer proof" in n["thm:a"]["proof_tex"]
    assert not any("never closed" in w["message"] for w in p.report["warnings"])
