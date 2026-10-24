"""Optional TikZ -> SVG (texgraph/parser/tikz.py)."""
import shutil

import pytest

from texgraph.parser import tikz

BODY = r"""
\begin{theorem}\label{t} Picture: \begin{tikzpicture}\draw (0,0) -- (1,1);\end{tikzpicture} \end{theorem}
\begin{tikzcd} A \arrow[r] & B \end{tikzcd}
"""
PRE = r"""\usepackage{amsthm,tikz,tikz-cd}\usetikzlibrary{arrows.meta}
\newtheorem{theorem}{Theorem}\newcommand{\R}{\mathbb{R}}"""
FAKE_SVG = ("<?xml version='1.0'?><!-- dvisvgm --><svg xmlns='http://www.w3.org/2000/svg' "
            "xmlns:xlink='http://www.w3.org/1999/xlink'><defs><path id='g0-1' d='M0 0'/></defs>"
            "<use xlink:href='#g0-1'/><rect fill='url(#g0-1)'/></svg>")


@pytest.fixture
def fake_tools(monkeypatch, tmp_path):
    monkeypatch.setenv("TEXGRAPH_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(tikz, "tools_available", lambda: True)
    calls = []

    def run(doc, workdir):
        calls.append(doc)
        if "FAILME" in doc:
            raise RuntimeError("tectonic failed: ! Undefined control sequence")
        return FAKE_SVG
    monkeypatch.setattr(tikz, "_run_tools", run)
    return calls


def test_pictures_become_inline_svg_and_are_cached(parse, fake_tools):
    p = parse(BODY, preamble=PRE, cls="article")
    h = p.book_html
    assert h.count('<figure class="tikz"><svg') == 2 and "tex-unknown" not in h
    assert "<?xml" not in h and "<!--" not in h
    assert "id='g0-1'" not in h and 'xlink:href="#tz' in h and "url(#tz" in h
    doc = fake_tools[0]
    assert "\\usepackage{tikz-cd}" in doc and "\\usetikzlibrary{arrows.meta}" in doc
    assert "\\providecommand{\\R}{\\mathbb{R}}" in doc
    assert '<figure class="tikz">' in p.graph["nodes"][0]["statement_html"]
    assert not p.report["warnings"]
    parse(BODY, preamble=PRE, cls="article")
    assert len(fake_tools) == 2                        # second parse served from the cache


def test_failure_falls_back_to_source_with_one_warning(parse, fake_tools):
    p = parse(r"\begin{tikzpicture}\FAILME\end{tikzpicture}", preamble=PRE, cls="article")
    assert '<pre class="tex-unknown env-tikzpicture">' in p.book_html
    assert [w["message"] for w in p.report["warnings"]] == [
        "tikzpicture could not be compiled to SVG (tectonic failed: ! Undefined control sequence); shown as source"]
    p = parse(r"\begin{tikzpicture}\FAILME\end{tikzpicture}", preamble=PRE, cls="article")
    assert len(fake_tools) == 1 and len(p.report["warnings"]) == 1   # failure cached too


def test_disabled_by_config(parse, fake_tools):
    p = parse(BODY, preamble=PRE, cls="article", files={"texgraph.toml": "[tikz]\nenabled = false\n"})
    assert "tex-unknown env-tikzpicture" in p.book_html and not fake_tools


@pytest.mark.skipif(not (shutil.which("tectonic") and shutil.which("dvisvgm")),
                    reason="tectonic and dvisvgm not both on PATH")
def test_real_tools(parse, monkeypatch, tmp_path):
    monkeypatch.setenv("TEXGRAPH_HOME", str(tmp_path / "home"))
    p = parse(BODY, preamble=PRE, cls="article")
    assert p.book_html.count('<figure class="tikz"><svg') == 2, p.report["warnings"]
