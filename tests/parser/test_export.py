"""`texgraph export` (static site), the server's /api/site and per-book api routes, and the
parser fixes made for the demo book (Lebl's Basic Analysis)."""
from __future__ import annotations

import json
import re
import shutil
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import make_book, text_of

from texgraph import SAMPLE_BOOK
from texgraph.cache import ensure_parsed
from texgraph.cli import main
from texgraph.export import export, load_manifest
from texgraph.parser import parse_book, pdfsvg
from texgraph.server import App, make_handler


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXGRAPH_HOME", str(tmp_path / "home"))


def _manifest(tmp_path: Path, books: str, notice: str = "<p>Notice &amp; thanks</p>") -> Path:
    site = tmp_path / "demo"
    site.mkdir()
    (site / "notice.html").write_text(notice)
    (site / "site.toml").write_text(f'title = "Demo"\nnotice_file = "notice.html"\n{books}')
    return site / "site.toml"


def _no_machine_paths(out: Path, *roots: Path) -> None:
    needles = {str(r.resolve()) for r in roots} | {str(r) for r in roots} | {str(Path.home())}
    for f in out.rglob("*"):
        if f.is_file() and f.suffix in ("", ".json", ".html"):
            text = f.read_text(encoding="utf-8", errors="replace")
            for n in needles:
                assert n not in text, f"{n} leaked into {f.relative_to(out)}"


def test_export_manifest_two_books(tmp_path, monkeypatch):
    monkeypatch.setenv("SAMPLE", str(SAMPLE_BOOK))
    m = _manifest(tmp_path, '[[books]]\nname = "one"\npath = "${SAMPLE}"\n'
                            '[[books]]\nname = "two"\npath = "${SAMPLE}"\ntitle = "Second Copy"\n')
    out = tmp_path / "site"
    assert export(load_manifest(m), out, output="none") == 0
    assert (out / ".nojekyll").is_file() and (out / "index.html").is_file()
    assert not (out / "data").exists()                      # root = library: no sibling data/graph.json
    assert not (out / "data" / "graph.json").exists() and not (out / "library.html").exists()
    for page_dir in (out, out / "book" / "one", out / "book" / "two"):
        assert (page_dir / "index.html").is_file() and (page_dir / "mathjax-fonts").is_dir()
        assert (page_dir / "index.html").read_text().count('<meta name="texgraph-static"') == 1
        assert any((page_dir / "assets").glob("index-*.js"))
        assert not (page_dir / "api" / "status").exists()
    books = json.loads((out / "api" / "books").read_text())
    assert [b["name"] for b in books] == ["one", "two"]
    assert [b["url"] for b in books] == ["book/one/", "book/two/"]
    assert books[1]["title"] == "Second Copy" and books[0]["counts"]["nodes"] == 49
    site = json.loads((out / "api" / "site").read_text())
    assert site["title"] == "Demo" and site["notice_html"] == "<p>Notice &amp; thanks</p>"
    assert site["generator"].startswith("texgraph ") and site["generated_at"].endswith("Z")
    for name in ("one", "two"):
        b = out / "book" / name
        assert (b / "index.html").is_file() and any((b / "assets").iterdir())
        for f in ("graph.json", "book.html", "report.json", "mathjax.css"):
            assert (b / "data" / f).is_file()
        assert (b / "api" / "books").read_text() == (out / "api" / "books").read_text()
        assert (b / "api" / "site").read_text() == (out / "api" / "site").read_text()
        assert not (b / "data" / "meta.json").exists()
    g = json.loads((out / "book" / "two" / "data" / "graph.json").read_text())
    assert g["book"]["title"] == "Second Copy"
    assert not Path(g["book"]["path"]).is_absolute()        # relative to the manifest
    _no_machine_paths(out, SAMPLE_BOOK, tmp_path)
    # re-export reuses the cache and replaces the previous export
    (out / "book" / "two" / "stale.txt").write_text("x")
    assert export(load_manifest(m), out, output="none") == 0
    assert not (out / "book" / "two" / "stale.txt").exists()


def test_export_single_book_cli(tmp_path, capsys):
    out = tmp_path / "site"
    notice = tmp_path / "n.html"
    notice.write_text("<p>hi</p>")
    assert main(["export", str(SAMPLE_BOOK), "--out", str(out), "--math", "none",
                 "--notice-file", str(notice)]) == 0
    printed = capsys.readouterr().out
    assert re.search(r"sample-book\s+49\s+\d+\s+0\s+\d+\s+parsed", printed)
    assert (out / "data" / "graph.json").is_file() and not (out / "book").exists()
    assert (out / "library.html").read_text() == (out / "index.html").read_text()
    assert '<meta name="texgraph-static" content="1">' in (out / "index.html").read_text()
    books = json.loads((out / "api" / "books").read_text())
    assert len(books) == 1 and books[0]["url"] == "./"
    site = json.loads((out / "api" / "site").read_text())
    assert site["title"] == "A Short Course in Real Analysis" and site["notice_html"] == "<p>hi</p>"
    _no_machine_paths(out, SAMPLE_BOOK, tmp_path)


def test_export_refuses_foreign_out_dir_and_reports_failures(tmp_path, capsys):
    out = tmp_path / "precious"
    out.mkdir()
    (out / "keep.txt").write_text("mine")
    assert main(["export", str(SAMPLE_BOOK), "--out", str(out), "--math", "none"]) == 2
    assert (out / "keep.txt").read_text() == "mine"
    m = _manifest(tmp_path, f'[[books]]\nname = "ok"\npath = "{SAMPLE_BOOK}"\n'
                            '[[books]]\nname = "broken"\npath = "nowhere"\n')
    assert main(["export", "--manifest", str(m), "--out", str(tmp_path / "s"), "--math", "none"]) == 1
    printed = capsys.readouterr().out
    assert "broken" in printed and "FAILED" in printed and "exported 1/2" in printed
    assert json.loads((tmp_path / "s" / "api" / "books").read_text())[0]["name"] == "ok"


def test_manifest_errors(tmp_path):
    from texgraph.parser import BookError
    m = _manifest(tmp_path, '[[books]]\nname = "x"\npath = "${TEXGRAPH_NO_SUCH_VAR}"\n')
    with pytest.raises(BookError, match="TEXGRAPH_NO_SUCH_VAR"):
        load_manifest(m)
    (m.parent / "site.toml").write_text('[[books]]\nname = "../x"\npath = "."\n')
    with pytest.raises(BookError, match="valid book name"):
        load_manifest(m)


# ---------------------------------------------------------------- server: /api/site, /book/<name>/api/*

def _get(url: str):
    try:
        with urllib.request.urlopen(url) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def test_server_site_and_book_api(tmp_path):
    book = make_book(tmp_path / "Alpha", r"\title{Alpha Book}\chapter{C}\begin{theorem}\label{t} x \end{theorem}")
    ensure_parsed(book, output="none")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>app</title>")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(None, None, dist, "none",
                                                                       notice_html="<p>n</p>")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        st, books = _get(base + "/api/books")
        assert st == 200 and books[0]["url"] == "book/Alpha/"
        st, site = _get(base + "/api/site")
        assert st == 200 and site["title"] == "texgraph" and site["notice_html"] == "<p>n</p>"
        assert _get(base + "/book/Alpha/api/books") == (200, books)
        st, site2 = _get(base + "/book/Alpha/api/site")
        assert st == 200 and site2["notice_html"] == "<p>n</p>"
        st, status = _get(base + "/book/Alpha/api/status")
        assert st == 200 and status["name"] == "Alpha" and status["stale"] is False
        assert _get(base + "/book/Alpha/api/nope")[0] == 404
        assert _get(base + "/book/Nope/api/site")[0] == 404
    finally:
        httpd.shutdown()
        httpd.server_close()


# ---------------------------------------------------------------- parser fixes for the demo book

def _tiny_pdf() -> bytes:
    """A valid one-page PDF with a filled square, built by hand (xref offsets computed)."""
    stream = b"0 0 1 rg 10 10 80 80 re f"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents 4 0 R >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for k, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % k + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


FIG_PREAMBLE = r"""
\usepackage{amsthm,graphicx,import}
\newtheorem{thm}{Theorem}[section]
\newcommand{\myincludegraphics}[3][]{\includegraphics[#1]{figures/#2}}
\newcommand{\myincludepdft}[2]{\subimport*{figures/}{#1.pdf_t}}
\newenvironment{myfigureht}{\begin{figure}[h!t]\centering}{\end{figure}}
"""
XFIG = r"""\begin{picture}(0,0)%
\includegraphics{over.pdf}%
\end{picture}%
\begin{picture}(100,100)(0,0)
\put(10,10){\makebox(0,0)[lb]{$x$}}
\end{picture}%
"""


def _figure_book(tmp_path: Path) -> Path:
    body = (r"\section{S}\begin{myfigureht}\myincludegraphics[width=2in]{square}{alt text}"
            r"\caption{A square}\end{myfigureht}"
            r"\begin{figure}\myincludepdft{over}{alt}\myincludepdft{combo}{alt}\end{figure}")
    book = make_book(tmp_path / "figs", body, FIG_PREAMBLE, files={
        "figures/over.pdf_t": XFIG,
        "figures/combo.pdf_t": r"\parbox{1in}{\subimport*{}{over.pdf_t}} $f(x) = y$",
    })
    (book / "figures" / "square.pdf").write_bytes(_tiny_pdf())
    (book / "figures" / "over.pdf").write_bytes(_tiny_pdf().replace(b"0 0 1 rg", b"1 0 0 rg"))
    return book


@pytest.mark.skipif(not pdfsvg.available(), reason="pdftocairo (poppler) not installed")
def test_pdf_figures_become_svg(tmp_path):
    book = _figure_book(tmp_path)
    cache = tmp_path / "cache"
    p = parse_book(book, output="none", asset_cache=cache)
    srcs = re.findall(r'<img class="graphic" src="data/assets/(_pdfsvg/[0-9a-f]+\.svg)"', p.book_html)
    assert len(srcs) == 3 and len(set(srcs)) == 2           # square + over (twice: direct and in combo)
    assert all(p.generated[s].lstrip().startswith(b"<?xml") or b"<svg" in p.generated[s][:400] for s in srcs)
    assert "f(x) = y" in text_of(p.book_html)                 # non-xfig .pdf_t is rendered as TeX
    assert p.report["warnings"] == []
    assert p.book_html.count('<span class="xfig"') == 2 and p.book_html.count('class="xfig-label"') == 2
    assert {"figures/over.pdf_t", "figures/combo.pdf_t"} <= {f["path"] for f in p.meta["source_files"]}
    assert sorted(x.name for x in cache.iterdir()) == sorted({Path(s).name for s in srcs})
    mtimes = {x.name: x.stat().st_mtime_ns for x in cache.iterdir()}
    parse_book(book, output="none", asset_cache=cache)        # cached by content hash: no re-conversion
    assert {x.name: x.stat().st_mtime_ns for x in cache.iterdir()} == mtimes


XFIG_LEBL = r"""\begin{picture}(0,0)%
\includegraphics{over.pdf}%
\end{picture}%
\setlength{\unitlength}{4144sp}%
\begingroup\makeatletter\ifx\SetFigFont\undefined%
\gdef\SetFigFont#1#2#3#4#5{%
  \reset@font\fontsize{#1}{#2pt}%
  \fontfamily{#3}\fontseries{#4}\fontshape{#5}%
  \selectfont}%
\fi\endgroup%
\begin{picture}(200,100)(50,-20)
\put(150,30){\makebox(0,0)[lb]{\smash{{\SetFigFont{12}{14.4}{\familydefault}{\mddefault}{\updefault}{\color[rgb]{0,0,0}$x$}%
}}}}
\put(250,80){\makebox(0,0)[rb]{\smash{{\SetFigFont{12}{14.4}{\familydefault}{\mddefault}{\updefault}{\color[rgb]{1,0,0}$B(x,\delta)$}%
}}}}
\put(100,-20){\makebox(0,0)[b]{\smash{\fontsize{12}{14.4}\normalfont {\color[rgb]{0,0,0}apex}%
}}}
\put(50,55){\rotatebox{90.0}{\makebox(0,0)[lb]{\smash{{\SetFigFont{12}{14.4}{\familydefault}{\mddefault}{\updefault}{\color[rgb]{0,0,0}$=$}%
}}}}}
\end{picture}%
"""


@pytest.mark.skipif(not pdfsvg.available(), reason="pdftocairo (poppler) not installed")
def test_xfig_labels_positioned_over_drawing(tmp_path):
    """xfig .pdf_t: every \\put label over the drawing at ((x-x0)/W, (y-y0)/H), baseline on the point."""
    body = r"\begin{figure}\myincludepdft{over}{alt}\caption{C}\end{figure} Text \myincludepdft{over}{alt}."
    book = make_book(tmp_path / "xf", body, FIG_PREAMBLE, files={"figures/over.pdf_t": XFIG_LEBL})
    (book / "figures" / "over.pdf").write_bytes(_tiny_pdf())
    p = parse_book(book, output="none")
    assert p.report["warnings"] == [], p.report["warnings"]
    fig = re.search(r'<span class="xfig" style="([^"]*)">', p.book_html)
    assert fig and fig.group(1) == "--w:12.65pt;--h:6.32pt"           # 200 x 100 units of 4144sp
    labels = re.findall(r'<span class="xfig-label" data-align="([a-z]+)" style="([^"]*)">'
                        r'<span class="xfig-strut" style="display:inline-block;height:10em"></span>(.*?)</span>',
                        p.book_html)
    assert len(labels) == 8                                          # 4 labels, figure used twice
    (a1, s1, h1), (a2, s2, h2), (a3, s3, h3), (a4, s4, _) = labels[:4]
    assert (a1, s1) == ("lb", "left:50.00%;top:calc(50.00% - 10em)")   # black: no colour
    assert "\\(x\\)" in h1 and "SetFigFont" not in h1 and "color" not in h1
    assert (a2, s2) == ("rb", ("left:100.00%;top:calc(0.00% - 10em);transform:translateX(-100%);"
                               "color:rgb(255,0,0)"))
    assert "B(x,\\delta)" in h2
    assert (a3, s3, h3) == ("b", "left:25.00%;top:calc(100.00% - 10em);transform:translateX(-50%)", "apex")
    assert (a4, s4) == ("lb", ("left:0.00%;top:calc(25.00% - 10em);transform-origin:0 10em;"
                               "transform:rotate(-90deg) translateX(0)"))
    # inline in running text: not a block element, so the paragraph stays one <p>
    assert re.search(r'<p>Text <span class="xfig"', p.book_html)


def test_pdf_figures_without_poppler(tmp_path, monkeypatch):
    book = _figure_book(tmp_path)
    real_which = shutil.which
    monkeypatch.setattr(pdfsvg.shutil, "which", lambda n, *a, **k: None if n == "pdftocairo" else real_which(n))
    p = parse_book(book, output="none")
    assert p.book_html.count('<figure class="figure-missing">') == 3
    assert '<figure class="figure-missing">square</figure>' in p.book_html
    assert not p.generated
    assert any("pdftocairo (poppler) not found: 2 PDF" in w["message"] for w in p.report["warnings"])


def test_demo_book_constructs_render_quietly(tmp_path):
    pre = r"""
\usepackage{amsthm,glossaries,microtype,ifpdf,suffix,hyperref}
\newtheorem{thm}{Theorem}[chapter]
\newcommand{\thmref}[1]{\hyperref[#1]{Theorem~\ref*{#1}}}
\WithSuffix\newcommand\thmref*[1]{Theorem~\ref*{#1}}
\newenvironment{myfigureht}{\begin{figure}[h!t]\noindent\rule{\textwidth}{0.4pt}}{\end{figure}}
"""
    body = r"""
\ifpdf \pdfbookmark{Title Page}{title} \fi
\begin{minipage}{\textwidth}\flushright Title\end{minipage}
\chapter{C}
\begin{thm}\label{thm:a} A.\glsadd{not:x} \end{thm}
\begin{thm}\label{thm:b} By \thmref{thm:a} and \thmref*{thm:a}. \end{thm}
\microtypesetup{protrusion=false}
\begin{longtable}{ll} a & b \\ c & d \end{longtable}
\begingroup\setglossarystyle{long3colheader}
\renewenvironment{theglossary}{\begin{longtable}{ll}}{\end{longtable}}
\endgroup
\begin{bibchapter}[Further Reading]
\begin{biblist}
\bib{BS}{book}{author={Bartle, Robert G.}, author={Sherbert, Donald R.},
  title={Introduction to Real Analysis}, edition={3}, publisher={Wiley}, date={2000}}
\end{biblist}
\end{bibchapter}
See \cite{BS}.
"""
    book = make_book(tmp_path / "lebl", body, pre)
    p = parse_book(book, output="none")
    assert p.report["warnings"] == []
    edges = {(e["from"], e["to"]) for e in p.graph["edges"]}
    assert edges == {("thm:a", "thm:b")}
    html_ = p.book_html
    assert ('<table class="tabular" data-cols="2"><tbody><tr><td>a</td><td>b</td></tr>'
            '<tr><td>c</td><td>d</td></tr></tbody></table>') in html_
    assert 'id="bib-BS"' in html_ and "Bartle, Robert G. and Sherbert, Donald R. Introduction to Real Analysis. 3 ed., Wiley, 2000." in text_of(html_)
    assert '<a class="cite-link" href="#bib-BS">BS</a>' in html_
    assert "Further Reading" in text_of(html_)
    assert "Title" in text_of(html_) and "pdfbookmark" not in html_


def test_externaldocument_labels(tmp_path):
    pre = "\\usepackage{amsthm,xr}\n\\newtheorem{thm}{Theorem}[chapter]\n"
    book = tmp_path / "vols"
    make_book(book, r"\chapter{One}\chapter{Two}\begin{thm}\label{thm:x} X \end{thm}", pre)
    (book / "main.tex").rename(book / "vol1.tex")
    (book / "vol2.tex").write_text(
        f"\\documentclass{{book}}\n{pre}\\externaldocument[vI-]{{vol1}}\n\\begin{{document}}\n"
        r"\chapter{C}\begin{thm}\label{thm:y} By Theorem~\ref{vI-thm:x} of volume I and \ref{vI-nope}. \end{thm}"
        "\n\\end{document}\n")
    p = parse_book(book / "vol2.tex", output="none")
    assert "Theorem 2.1 of volume I" in text_of(p.book_html)
    assert [u["label"] for u in p.report["unresolved_refs"]] == ["vI-nope"]
    assert [r["kind"] for r in p.report["non_result_refs"]] == ["external"]
    assert p.graph["edges"] == []
    assert "vol1.tex" in {f["path"] for f in p.meta["source_files"]}   # editing volume I re-parses


def test_demo_book_math_macros(tmp_path):
    pre = ("\\usepackage{amsmath,nicefrac,vogtwidebar}\n"
           "\\newcommand{\\avoidbreak}{\\postdisplaypenalty=100}\n")
    body = (r"\chapter{C}"
            r"\begin{equation*} \widebar{A} = x \avoidbreak \end{equation*}"
            r"\begin{align*} a &= b \allowbreak \\ \displaybreak[2] c &= \nicefrac12 \end{align*}")
    p = parse_book(make_book(tmp_path / "m", body, pre), output="none")
    assert r"\overline{A} = x\end{equation*}" in p.book_html
    assert r"a &amp;= b \\  c &amp;= {}^{1}\!/\!{}_{2}\end{align*}" in p.book_html
    assert p.report["warnings"] == []
