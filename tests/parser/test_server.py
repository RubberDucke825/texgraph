from __future__ import annotations

import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from conftest import make_book
from texgraph.cache import ensure_parsed, is_stale
from texgraph.parser.build import PARSER_VERSION
from texgraph.prerender import fonts_dir
from texgraph.server import App, make_handler


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXGRAPH_HOME", str(tmp_path / "home"))
    book = make_book(tmp_path / "MyBook", r"\chapter{C}\begin{theorem}\label{thm:a} $x$ \end{theorem}")
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>app</title>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    res = ensure_parsed(book, output="none")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(book, res.out_dir, dist)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", book, res.out_dir
    httpd.shutdown()
    httpd.server_close()


def get(url: str):
    try:
        with urllib.request.urlopen(url) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def test_routes(server):
    base, _, out_dir = server
    assert out_dir.name == "MyBook"
    st, h, body = get(base + "/data/graph.json")
    assert st == 200 and h["Content-Type"].startswith("application/json")
    assert h["Cache-Control"] == "no-cache"
    assert json.loads(body)["nodes"][0]["id"] == "thm:a"
    st, h, _ = get(base + "/data/book.html")
    assert st == 200 and h["Content-Type"].startswith("text/html")
    st, h, _ = get(base + "/data/mathjax.css")
    assert st == 200 and h["Content-Type"].startswith("text/css")
    st, h, body = get(base + "/")
    assert st == 200 and b"<title>app</title>" in body
    st, h, body = get(base + "/some/route")
    assert st == 200 and b"<title>app</title>" in body       # SPA fallback
    st, h, _ = get(base + "/assets/app.js")
    assert st == 200 and h["Content-Type"].startswith("text/javascript")
    st, h, body = get(base + "/assets/missing.js")
    assert st == 404 and json.loads(body)["error"] == "not found"
    st, _, body = get(base + "/data/%2e%2e/%2e%2e/MyBook/main.tex")
    assert st == 404
    st, _, _ = get(base + "/api/nope")
    assert st == 404


def test_status_reparses_when_stale(server):
    base, book, _ = server
    st, _, body = get(base + "/api/status")
    s = json.loads(body)
    assert st == 200 and s["book"] == "MyBook" and s["stale"] is False and s["reparsed"] is False
    assert s["parser_version"] == s["server_parser_version"] == PARSER_VERSION
    main = book / "main.tex"
    main.write_text(main.read_text().replace(r"\end{theorem}", r"\end{theorem}\begin{lemma}\label{lem:b} y \end{lemma}"))
    t = time.time() + 5
    os.utime(main, (t, t))
    st, _, body = get(base + "/api/status")
    s = json.loads(body)
    assert s["reparsed"] is True and s["stale"] is False
    ids = [n["id"] for n in json.loads(get(base + "/data/graph.json")[2])["nodes"]]
    assert ids == ["thm:a", "lem:b"]


def test_missing_dist_still_serves_data(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXGRAPH_HOME", str(tmp_path / "home"))
    book = make_book(tmp_path / "B", "hello")
    res = ensure_parsed(book, output="none")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(book, res.out_dir, tmp_path / "nodist")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        assert get(base + "/data/book.html")[0] == 200
        st, _, body = get(base + "/")
        assert st == 404 and b"npm run build" in body
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_cache_from_older_parser_is_stale(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXGRAPH_HOME", str(tmp_path / "home"))
    book = make_book(tmp_path / "Old", "hello")
    res = ensure_parsed(book, output="none")
    assert not is_stale(res.out_dir)
    meta = json.loads((res.out_dir / "meta.json").read_text())
    assert meta["parser_version"] == PARSER_VERSION
    meta["parser_version"] = 1          # what the first parser release wrote
    (res.out_dir / "meta.json").write_text(json.dumps(meta))
    assert is_stale(res.out_dir)
    again = ensure_parsed(book, output="none")
    assert again.reparsed and not is_stale(res.out_dir)


# ---------------------------------------------------------------- library mode (CONTRACT §10)

def _dist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>app</title>")
    (dist / "assets" / "app-abc123.js").write_text("console.log(1)")
    return dist


def _start(app):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def raw(base: str, path: str, method: str = "GET"):
    """Request with the path sent verbatim (urllib would normalise '..')."""
    host, port = base.removeprefix("http://").split(":")
    conn = http.client.HTTPConnection(host, int(port))
    conn.request(method, path)
    r = conn.getresponse()
    body = r.read()
    conn.close()
    return r.status, r.headers, body


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXGRAPH_HOME", str(tmp_path / "home"))
    a = make_book(tmp_path / "Alpha", r"\title{Alpha Book}\chapter{C}\begin{theorem}\label{thm:a} x \end{theorem}"
                  r"\begin{lemma}\label{lem:b} by \cref{thm:a} and \ref{thm:missing} \end{lemma}")
    b = make_book(tmp_path / "Beta", r"\chapter{C}\begin{definition}\label{def:z} z \end{definition}")
    ensure_parsed(a, output="none")
    ensure_parsed(b, output="none")
    httpd, base = _start(App(None, None, _dist(tmp_path)))
    yield base, a, b
    httpd.shutdown()
    httpd.server_close()


def test_library_api_books(library):
    base, a, _ = library
    st, h, body = get(base + "/api/books")
    assert st == 200 and h["Content-Type"].startswith("application/json")
    books = {b["name"]: b for b in json.loads(body)}
    assert set(books) == {"Alpha", "Beta"}
    alpha = books["Alpha"]
    assert alpha["title"] == "Alpha Book" and alpha["path"] == str(a.resolve())
    assert alpha["counts"] == {"nodes": 2, "edges": 1, "unresolved": 1}
    assert alpha["url"] == "/book/Alpha/" and alpha["exists"] is True and alpha["current"] is False
    assert alpha["parser_version"] == PARSER_VERSION and alpha["parsed_at"]


def test_library_routes(library):
    base, _, _ = library
    st, _, body = get(base + "/")
    assert st == 200 and b"<title>app</title>" in body        # app shows the library ...
    assert get(base + "/data/graph.json")[0] == 404             # ... because there is no current book
    assert get(base + "/library")[2] == body
    st, h, body = get(base + "/book/Alpha/data/graph.json")
    assert st == 200 and h["Cache-Control"] == "no-cache"
    assert [n["id"] for n in json.loads(body)["nodes"]] == ["thm:a", "lem:b"]
    for p in ("/book/Alpha/", "/book/Alpha/deep/route", "/book/Beta/"):
        st, _, body = get(base + p)
        assert st == 200 and b"<title>app</title>" in body, p    # SPA fallback under the prefix
    st, h, _ = get(base + "/book/Alpha/assets/app-abc123.js")    # relative ./assets from /book/<name>/
    assert st == 200 and h["Cache-Control"] == "public, max-age=31536000, immutable"
    assert get(base + "/book/Alpha/data/nope.json")[0] == 404
    st, h, _ = raw(base, "/book/Alpha")
    assert st == 302 and h["Location"] == "/book/Alpha/"
    st, _, body = get(base + "/book/Gamma/")
    assert st == 404 and "unknown book" in json.loads(body)["error"]


def test_library_rejects_traversal(library, tmp_path):
    base, _, _ = library
    (tmp_path / "secret.txt").write_text("TOP-SECRET-CONTENT")
    for p in ("/book/../secret.txt", "/book/..%2fsecret.txt/", "/book/%2e%2e/data/graph.json",
              "/book/Alpha/data/../../../secret.txt", "/book/Alpha/data/%2e%2e/%2e%2e/%2e%2e/secret.txt",
              "/book/.hidden/data/graph.json", "/data/../../secret.txt"):
        st, _, body = raw(base, p)
        assert b"TOP-SECRET-CONTENT" not in body and st in (404, 200), p
        if st == 200:   # only ever the SPA index, never a file outside the dist/cache dirs
            assert b"<title>app</title>" in body, p
    st, _, body = get(base + "/api/status?book=..%2FAlpha")
    assert st == 404


def test_library_status_reparses_named_book(library):
    base, a, _ = library
    st, _, body = get(base + "/api/status")
    assert st == 200 and json.loads(body)["library"] is True
    main = a / "main.tex"
    main.write_text(main.read_text().replace(r"\end{lemma}", r"\end{lemma}\begin{theorem}\label{thm:c} c \end{theorem}"))
    t = time.time() + 5
    os.utime(main, (t, t))
    s = json.loads(get(base + "/api/status?book=Alpha")[2])
    assert s["name"] == "Alpha" and s["reparsed"] is True and s["stale"] is False
    assert len(json.loads(get(base + "/book/Alpha/data/graph.json")[2])["nodes"]) == 3
    assert get(base + "/api/status?book=Nope")[0] == 404


def test_head_method_and_json_errors(library):
    base, _, _ = library
    st, h, body = raw(base, "/book/Alpha/data/graph.json", "HEAD")
    assert st == 200 and body == b"" and int(h["Content-Length"]) > 0
    st, h, body = raw(base, "/api/books", "POST")
    assert st == 405 and json.loads(body)["error"] == "method not allowed" and h["Allow"] == "GET, HEAD"
    st, h, body = get(base + "/nope.js")
    assert st == 404 and h["Content-Type"].startswith("application/json")


@pytest.mark.skipif(fonts_dir() is None, reason="no MathJax fonts (prerender bundle not built)")
def test_fonts_fallback_in_library_mode(library):
    base, _, _ = library
    st, h, _ = get(base + "/data/fonts/MathJax_Zero.woff")
    assert st == 200 and h["Content-Type"] == "font/woff"
    assert get(base + "/data/fonts/../graph.json")[0] == 404


def test_single_book_mode_also_exposes_library(library, tmp_path):
    _, a, b = library
    res = ensure_parsed(b, output="none")
    httpd, base = _start(App(b, res.out_dir, _dist(tmp_path / "d2")))
    try:
        assert json.loads(get(base + "/data/graph.json")[2])["nodes"][0]["id"] == "def:z"
        books = {x["name"]: x for x in json.loads(get(base + "/api/books")[2])}
        assert books["Beta"]["current"] is True and books["Alpha"]["current"] is False
        assert json.loads(get(base + "/book/Alpha/data/graph.json")[2])["nodes"][0]["id"] == "thm:a"
        assert get(base + "/book/Beta/data/graph.json")[0] == 200
        assert get(base + "/library")[0] == 200
        assert json.loads(get(base + "/api/status")[2])["name"] == "Beta"
    finally:
        httpd.shutdown()
        httpd.server_close()
