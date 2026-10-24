from conftest import nodes_by_id


def test_proof_attaches_to_preceding_result(parse):
    p = parse(r"""
\chapter{C}
\begin{lemma}\label{lem:a} A. \end{lemma}
Some connecting prose.
\begin{proof} Uses nothing. \end{proof}
\begin{theorem}\label{thm:b} B. \end{theorem}
\begin{proof}[Proof sketch] By \cref{lem:a}. \end{proof}
""")
    n = nodes_by_id(p)
    assert "Uses nothing" in n["lem:a"]["proof_tex"]
    assert "cref{lem:a}" in n["thm:b"]["proof_tex"]
    assert '<div class="proof" data-for="lem:a">' in p.book_html
    assert '<div class="proof-header">Proof sketch.</div>' in p.book_html
    assert p.graph["edges"] == [{"from": "lem:a", "to": "thm:b", "source": "proof", "count": 1}]


def test_proof_of_override(parse):
    p = parse(r"""
\chapter{C}
\begin{theorem}\label{thm:a} A. \end{theorem}
\begin{lemma}\label{lem:b} B. \end{lemma}
\begin{proof}[Proof of \cref{thm:a}] By \cref{lem:b}. \end{proof}
""")
    n = nodes_by_id(p)
    assert n["thm:a"]["proof_tex"] is not None and n["lem:b"]["proof_tex"] is None
    # the ref in the proof title is not a dependency (and not a self-edge)
    assert p.graph["edges"] == [{"from": "lem:b", "to": "thm:a", "source": "proof", "count": 1}]
    assert p.report["self_refs_dropped"] == []
    assert "Proof of" in p.book_html and 'data-for="thm:a"' in p.book_html


def test_standalone_proof_warns(parse):
    p = parse(r"""
\chapter{C}
\begin{proof} Orphan. \end{proof}
""")
    assert '<div class="proof" data-for="">' in p.book_html
    assert any("no preceding result" in w["message"] for w in p.report["warnings"])


def test_qedhere_moves_qed_into_display(parse):
    p = parse(r"""
\chapter{C}
\begin{theorem}\label{thm:a} A. \end{theorem}
\begin{proof}
Compute
\begin{align*} a &= b. \qedhere \end{align*}
\end{proof}
\begin{theorem}\label{thm:b} B. \end{theorem}
\begin{proof} Plain. \end{proof}
""")
    html = p.book_html
    a = html[html.index('data-for="thm:a"'):html.index('data-for="thm:b"')]
    assert a.count('class="qed"') == 1
    assert '<span class="qed">□</span></div></div></div>' in a      # inside the equation div
    assert r"\qedhere" not in html
    b = html[html.index('data-for="thm:b"'):]
    assert 'Plain. <span class="qed">□</span></p>' in b
