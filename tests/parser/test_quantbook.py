"""Integration test on the real book. QuantBook is read-only: verified at the end of the module."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import jsonschema
import pytest

from texgraph import REPO_ROOT
from texgraph.parser import parse_book, write_outputs

_ENV = os.environ.get("TEXGRAPH_QUANTBOOK")
BOOK = Path(_ENV).expanduser() if _ENV else Path("/nonexistent")
pytestmark = pytest.mark.skipif(not BOOK.is_dir(), reason="TEXGRAPH_QUANTBOOK is not set to the QuantBook folder"
                                if not _ENV else f"TEXGRAPH_QUANTBOOK={_ENV} is not a directory")


def snapshot(root: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*"))} | {".": (0, root.stat().st_mtime_ns)}


@pytest.fixture(scope="module")
def before():
    return snapshot(BOOK)


@pytest.fixture(scope="module")
def qb(before, tmp_path_factory):
    parsed = parse_book(BOOK)
    out = tmp_path_factory.mktemp("qb-out")
    write_outputs(parsed, out)
    return parsed, out


def test_node_counts(qb):
    p, _ = qb
    assert Counter(n["type"] for n in p.graph["nodes"]) == {
        "definition": 34, "theorem": 30, "proposition": 22, "lemma": 9, "corollary": 5, "example": 7}
    assert len(p.graph["nodes"]) == 107
    assert p.book_html.count('<section class="result ') == 107


def test_report(qb):
    p, _ = qb
    r = p.report
    assert r["unlabeled_results"] == [{"id": "definition-1.98", "type": "definition",
                                       "file": "courses/measure-theory.tex", "line": 4630}]
    assert r["unresolved_refs"] == []
    assert r["counts"]["refs_resolved_pct"] >= 95
    assert r["cycles"] == []
    assert 195 <= r["counts"]["edges"] <= 215
    assert len({s["node"] for s in r["self_refs_dropped"]}) == 6
    assert all(s["file"] and s["line"] > 0 for s in r["self_refs_dropped"])
    assert {x["kind"] for x in r["non_result_refs"]} <= {"section", "equation", "remark"}
    assert r["warnings"] == []


def test_schema_and_files(qb):
    _, out = qb
    schema = json.loads((REPO_ROOT / "schema" / "graph.schema.json").read_text())
    graph = json.loads((out / "graph.json").read_text())
    jsonschema.validate(graph, schema)
    for name in ("book.html", "report.json", "mathjax.css", "meta.json"):
        assert (out / name).stat().st_size > 0
    meta = json.loads((out / "meta.json").read_text())
    assert {f["path"] for f in meta["source_files"]} >= {
        "main.tex", "preamble.tex", "macros.tex", "frontmatter/preface.tex",
        "courses/measure-theory.tex", "courses/stochastic-calculus.tex", "references.bib"}
    if p_output(out) == "chtml":
        assert (out / "fonts" / "MathJax_Main-Regular.woff").is_file()


def p_output(out: Path) -> str:
    return json.loads((out / "meta.json").read_text())["math_output"]


def test_math_typeset_everywhere(qb):
    p, _ = qb
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    assert p.output in ("svg", "chtml")
    assert "tex-unknown" not in p.book_html
    # node fragments carry math as TeX in span.math (typeset in the browser), book.html is pre-rendered
    assert p.graph["book"]["fragments_math"] == "client" and p.graph["book"]["macros"]
    for n in p.graph["nodes"]:
        assert n["statement_html"].strip() not in ("", '<div class="statement"></div>')
        for field in ("statement_html", "proof_html", "name_html"):
            frag = n[field] or ""
            assert "mjx-container" not in frag, (n["id"], field)
            bare = re.sub(r'<span class="math">[^<]*</span>', "", frag)
            assert "\\(" not in bare and "\\[" not in bare, (n["id"], field)
    assert "\\(" not in p.book_html
    assert len(p.book_html.encode()) < 15 * 2**20


def _source_labels() -> set[str]:
    labels = set()
    for f in ["frontmatter/preface.tex", "courses/measure-theory.tex", "courses/stochastic-calculus.tex"]:
        for line in (BOOK / f).read_text().splitlines():
            line = re.sub(r"(?<!\\)%.*", "", line)
            labels.update(re.findall(r"\\label\{([^}]*)\}", line))
    return labels


def test_every_label_is_an_id(qb):
    p, _ = qb
    ids = re.findall(r' id="([^"]*)"', p.book_html)
    assert len(ids) == len(set(ids)), "duplicate ids"
    missing = _source_labels() - set(ids)
    assert not missing
    assert len(_source_labels()) >= 136


def test_xref_contract(qb):
    p, _ = qb
    by_id = {n["id"]: n for n in p.graph["nodes"]}
    links = re.findall(r'<a class="xref" href="#([^"]*)" data-label="([^"]*)" data-node-id="([^"]*)" '
                       r'data-kind="([^"]*)">', p.book_html)
    assert len(links) >= 330
    ids = set(re.findall(r' id="([^"]*)"', p.book_html))
    for href, label, node_id, kind in links:
        assert href in ids
        assert (node_id != "") == (label in {l for n in p.graph["nodes"] for l in n["labels"]})
        if kind == "result":
            assert node_id == label and node_id in by_id
    # an \eqref to an equation inside a proof resolves to its result
    assert ('eq:mt-indep-lemma', 'eq:mt-indep-lemma', 'lem:mt-independence-lemma', 'equation') in links
    # \cref inside \text{} inside align* (L823) is a link inside the typeset math
    assert re.search(r'<a href="#prop:mt-liminf-props"', p.book_html)


def _aux_numbers(outdir: Path) -> dict[str, str]:
    nums = {}
    for f in outdir.rglob("*.aux"):
        for m in re.finditer(r"\\newlabel\{([^}@]*)\}\{\{([^}]*)\}", f.read_text(errors="replace")):
            nums[m.group(1)] = m.group(2)
    return nums


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="tectonic not installed")
def test_numbers_match_tectonic(qb, tmp_path):
    """Compile a *copy* (tectonic writes .log/.blg into its cwd even with --outdir)."""
    p, _ = qb
    copy = tmp_path / "book"
    shutil.copytree(BOOK, copy)
    out = tmp_path / "aux"
    out.mkdir()
    proc = subprocess.run(["tectonic", "-X", "compile", "main.tex", "--outdir", str(out),
                           "--keep-intermediates"], cwd=copy, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        pytest.skip(f"tectonic failed: {proc.stderr[-300:]}")
    aux = _aux_numbers(out)
    assert len(aux) >= 136
    remark_labels = {"rem:mt-bm-exists"}   # unnumbered remark: LaTeX reuses the subsection number
    mismatches = {k: (v, aux.get(k)) for k, v in p.label_numbers.items()
                  if k not in remark_labels and aux.get(k) != v}
    assert mismatches == {}
    assert set(aux) <= set(p.label_numbers)


def test_cli_parse_and_staleness(tmp_path, monkeypatch, capsys):
    from texgraph.cache import is_stale
    from texgraph.cli import main
    monkeypatch.setenv("TEXGRAPH_HOME", str(tmp_path))
    assert main(["parse", str(BOOK), "--math", "none"]) == 0
    out = capsys.readouterr().out
    assert "nodes 107" in out and "unresolved refs: 0" in out
    assert "courses/measure-theory.tex:4630" in out
    assert not is_stale(tmp_path / "QuantBook")
    assert main(["parse", str(BOOK)]) == 0
    assert "up to date" in capsys.readouterr().out
    assert main(["list"]) == 0
    assert "QuantBook" in capsys.readouterr().out


def test_zz_quantbook_untouched(before):
    """Runs last in this module: nothing above may create or modify files in the book."""
    assert snapshot(BOOK) == before
