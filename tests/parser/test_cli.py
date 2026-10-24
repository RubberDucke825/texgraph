"""CLI, sample book, cache naming, and packaging (wheel contents)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from functools import lru_cache
from pathlib import Path

import pytest

from conftest import make_book
from texgraph import FRONTEND_DIST, REPO_ROOT, SAMPLE_BOOK, __version__
from texgraph.cache import cache_dir_for, ensure_parsed
from texgraph.cli import main

SAMPLE_NODES = 49
SAMPLE_EDGES = 86
SAMPLE_UNLABELED = ["example-1.28"]   # the deliberately unlabeled harmonic-series example


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXGRAPH_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"texgraph {__version__}"


def test_missing_path_is_a_friendly_error(home, capsys, tmp_path):
    assert main(["parse", str(tmp_path / "nope")]) == 2
    assert "no such file or directory" in capsys.readouterr().err
    (tmp_path / "notes.txt").write_text("x")
    assert main(["serve", str(tmp_path / "notes.txt"), "--no-open"]) == 2
    assert "not a .tex file" in capsys.readouterr().err


def test_parse_sample_book(home, capsys):
    assert main(["parse", str(SAMPLE_BOOK), "--math", "none"]) == 0
    out_dir = home / "sample-book"
    report = json.loads((out_dir / "report.json").read_text())
    graph = json.loads((out_dir / "graph.json").read_text())
    assert report["counts"]["nodes"] == SAMPLE_NODES
    assert report["counts"]["edges"] == SAMPLE_EDGES
    assert report["unresolved_refs"] == []
    assert [r["id"] for r in report["unlabeled_results"]] == SAMPLE_UNLABELED
    assert report["cycles"] == [] and report["warnings"] == []
    assert graph["book"]["title"] == "A Short Course in Real Analysis"
    assert {"axiom", "definition", "lemma", "proposition", "theorem", "corollary", "example"} <= set(
        graph["book"]["types"])

    deps: dict[str, set[str]] = {}
    for e in graph["edges"]:
        deps.setdefault(e["to"], set()).add(e["from"])

    def ancestors(i: str) -> set[str]:
        seen, stack = set(), [i]
        while stack:
            for d in deps.get(stack.pop(), ()):
                if d not in seen:
                    seen.add(d)
                    stack.append(d)
        return seen

    @lru_cache(None)
    def depth(i: str) -> int:
        return 1 + max((depth(d) for d in deps.get(i, ())), default=0)

    assert depth("thm:evt") >= 8
    assert len(ancestors("ex:babylonian")) >= 15
    # proof given separately via "Proof of \cref{...}" is attached to its theorem
    by_id = {n["id"]: n for n in graph["nodes"]}
    assert "thm:bw" in ancestors("thm:cauchy-criterion") and by_id["thm:cauchy-criterion"]["proof_html"]
    # second run is a cache hit
    assert main(["parse", str(SAMPLE_BOOK), "--math", "none"]) == 0
    assert "up to date" in capsys.readouterr().out


def test_list_and_forget(home, capsys, tmp_path):
    book = make_book(tmp_path / "Tiny", r"\chapter{C}\begin{theorem}\label{thm:a} x \end{theorem}")
    assert main(["parse", str(book), "--math", "none"]) == 0
    capsys.readouterr()
    assert main(["list"]) == 0
    assert re.search(r"^Tiny\s+1 nodes", capsys.readouterr().out, re.M)
    assert main(["forget", "nope"]) == 1
    assert main(["forget", "../Tiny"]) == 1
    assert (home / "Tiny").is_dir()
    assert main(["forget", "Tiny"]) == 0
    assert not (home / "Tiny").exists() and book.is_dir()


def test_same_basename_gets_hashed_cache_dir(home, tmp_path):
    a = make_book(tmp_path / "one" / "Notes", "a")
    b = make_book(tmp_path / "two" / "Notes", "b")
    ra = ensure_parsed(a, output="none")
    rb = ensure_parsed(b, output="none")
    assert ra.out_dir.name == "Notes"
    assert re.fullmatch(r"Notes-[0-9a-f]{8}", rb.out_dir.name)
    assert cache_dir_for(a) == ra.out_dir and cache_dir_for(b) == rb.out_dir   # stable
    assert json.loads((rb.out_dir / "meta.json").read_text())["path"] == str(b.resolve())


def test_demo_serves_root(home, tmp_path):
    """`texgraph demo` parses the sample book and serves it (port 0 = any free port)."""
    env = {**os.environ, "TEXGRAPH_HOME": str(home)}
    proc = subprocess.Popen([sys.executable, "-m", "texgraph.cli", "demo", "--no-open", "--port", "0",
                             "--math", "none"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            env=env)
    try:
        url = None
        deadline = time.time() + 60
        while time.time() < deadline and url is None:
            line = proc.stdout.readline()
            if not line:
                break
            m = re.search(r"serving sample-book at (http://\S+/)", line)
            url = m.group(1) if m else None
        assert url, "demo did not start"
        with urllib.request.urlopen(url + "data/graph.json") as r:
            assert len(json.load(r)["nodes"]) == SAMPLE_NODES
        if FRONTEND_DIST.is_dir():
            with urllib.request.urlopen(url) as r:
                assert r.status == 200 and r.headers["Content-Type"].startswith("text/html")
    finally:
        proc.terminate()
        proc.wait(10)


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not installed")
def test_wheel_contains_frontend_bundle_and_sample_book(tmp_path):
    if not (FRONTEND_DIST / "index.html").is_file():
        pytest.skip("frontend not built (cd frontend && npm run build)")
    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(REPO_ROOT)], check=True,
                   capture_output=True)
    (whl,) = tmp_path.glob("texgraph-*.whl")
    names = set(zipfile.ZipFile(whl).namelist())
    assert "texgraph/_static/index.html" in names
    assert any(n.startswith("texgraph/_static/assets/") and n.endswith(".js") for n in names)
    assert not any(n.startswith("texgraph/_static/data/") for n in names)   # dev mock is not shipped
    assert "texgraph/prerender/prerender.bundle.mjs" in names
    assert "texgraph/prerender/core.mjs" in names
    assert any(n.startswith("texgraph/prerender/fonts/") and n.endswith(".woff") for n in names)
    assert "texgraph/_examples/sample-book/main.tex" in names
    assert "texgraph/_examples/sample-book/figures/ivt.png" in names
    assert not any("__pycache__" in n for n in names)


CLAIM_BODY = r"\chapter{C}\begin{claim}\label{clm:a} x \end{claim}\begin{theorem}\label{thm:b} by \cref{clm:a} \end{theorem}"
CLAIM_TOML = '[types.claim]\ndisplay = "Claim"\nabbrev = "Clm"\ncounter = "theorem"\nnumbered = true\n'


def test_parse_with_explicit_config(home, tmp_path, capsys):
    book = make_book(tmp_path / "Cfg", CLAIM_BODY, preamble=r"\usepackage{amsthm}\newtheorem{theorem}{Theorem}[chapter]"
                     r"\newenvironment{claim}{}{}")
    cfg = tmp_path / "elsewhere.toml"
    cfg.write_text(CLAIM_TOML)
    assert main(["parse", str(book), "--math", "none", "--config", str(cfg)]) == 0
    graph = json.loads((home / "Cfg" / "graph.json").read_text())
    assert "clm:a" in {n["id"] for n in graph["nodes"]}
    assert main(["parse", str(book), "--config", str(tmp_path / "missing.toml")]) == 2
    assert "config file not found" in capsys.readouterr().err


def test_math_client_mode(home, tmp_path):
    book = make_book(tmp_path / "Cl", r"\chapter{C}\begin{theorem}\label{thm:a} $x^2$ \end{theorem}")
    assert main(["parse", str(book), "--math", "client"]) == 0
    graph = json.loads((home / "Cl" / "graph.json").read_text())
    assert graph["book"]["math_output"] == "client"
    assert r"\(x^2\)" in (home / "Cl" / "book.html").read_text()


def test_server_reparse_keeps_explicit_config(home, tmp_path):
    from texgraph.server import App
    book = make_book(tmp_path / "Srv", CLAIM_BODY, preamble=r"\usepackage{amsthm}\newtheorem{theorem}{Theorem}[chapter]"
                     r"\newenvironment{claim}{}{}")
    cfg = tmp_path / "c.toml"
    cfg.write_text(CLAIM_TOML)
    res = ensure_parsed(book, output="none", config=cfg)
    app = App(book, res.out_dir, tmp_path / "nodist", "none", cfg)
    main_tex = book / "main.tex"
    t = time.time() + 5
    os.utime(main_tex, (t, t))
    assert app.status()["reparsed"] is True
    assert "clm:a" in {n["id"] for n in json.loads((res.out_dir / "graph.json").read_text())["nodes"]}
