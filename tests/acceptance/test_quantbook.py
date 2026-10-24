"""Acceptance tests on the real book (CONTRACT 7 + BOOK_SURVEY numbers).

One `texgraph parse QuantBook --out <tmp>` per session. QuantBook is READ-ONLY:
the session snapshots the whole tree (path, size, mtime_ns of every file and
directory) before and after and requires them to be identical. These tests never
write there; all output goes to pytest's tmp dir.

PINNED holds numbers checked by hand against the source on 2026-10-23 (the oracle
in oracle.py reproduces them). If the book grows, update PINNED; the
oracle-comparison tests keep working unchanged.
"""
from __future__ import annotations

import collections
import re

import pytest

from . import oracle
from .conftest import (MATH_ERROR, QUANTBOOK, ancestors, invariant_problems, longest_path_nodes,
                       mathjax_ran, parse_book)

PINNED = {
    "types": {"definition": 34, "theorem": 30, "proposition": 22, "lemma": 9, "corollary": 5, "example": 7},
    "nodes": 107,
    # BOOK_SURVEY / CONTRACT examples say definition-1.87; counting the shared counter in the
    # source gives 1.98 (97 results precede it in chapter 1).
    "unlabeled": [("definition-1.98", "courses/measure-theory.tex", 4630)],
    "unresolved": 0,
    "edges": 210,                       # BOOK_SURVEY said ~202; the current source gives 210 (oracle == mock)
    "ancestry": {"thm:mt-bm-max-joint": 39, "cor:mt-bm-max-conditional": 40},
    "max_depth": 12,                    # nodes on the longest dependency path, counting the end node
    # BOOK_SURVEY says "12" here, but the proof cites 14 distinct results (checked by hand)
    "direct_deps": {"thm:mt-indep-equiv": 14},
    "direct_dependents": {"thm:mt-indep-equiv": 4},
}


if QUANTBOOK is None:
    pytest.skip("TEXGRAPH_QUANTBOOK is not set (path of the private QuantBook folder)", allow_module_level=True)


@pytest.fixture(scope="session")
def qb(require_cli, tmp_path_factory):
    if not (QUANTBOOK / "main.tex").exists():
        pytest.skip(f"TEXGRAPH_QUANTBOOK={QUANTBOOK} has no main.tex")
    parsed, diff = parse_book(QUANTBOOK, tmp_path_factory.mktemp("quantbook"), timeout=900)
    parsed.book_diff = diff
    return parsed


@pytest.fixture(scope="session")
def orc():
    return oracle.extract(QUANTBOOK)


def test_quantbook_tree_untouched(qb):
    """CONTRACT 0 / 7: no file inside QuantBook is created, modified or deleted."""
    assert qb.book_diff == [], "QuantBook was modified:\n" + "\n".join(qb.book_diff[:50])


def test_parse_succeeds(qb):
    assert qb.proc.returncode == 0, qb.describe()
    assert qb.graph and qb.report and qb.html_raw, qb.describe()


def test_output_not_written_next_to_book(qb):
    assert qb.out.is_dir() and (qb.out / "graph.json").exists()
    assert QUANTBOOK not in qb.out.parents


def test_invariants(qb):
    probs = invariant_problems(qb)
    assert not probs, "\n".join(probs[:40])


def test_node_counts_per_type(qb):
    got = collections.Counter(n["type"] for n in qb.graph["nodes"])
    assert dict(got) == PINNED["types"]
    assert len(qb.graph["nodes"]) == PINNED["nodes"]


def test_types_declared(qb):
    types = qb.graph["book"]["types"]
    assert set(PINNED["types"]) <= set(types)
    assert "remark" not in types, "remark is \\newtheorem* (unnumbered): not a node type (DECISIONS 6)"
    for t in PINNED["types"]:
        assert types[t]["numbered"] is True
        assert types[t]["counter"] == "theorem"
    assert types["theorem"]["display"] == "Theorem" and types["definition"]["abbrev"] == "Def"


def test_numbers_match_shared_counter(qb, orc):
    want = {n["id"]: n["number"] for n in orc.nodes}
    got = {nid: n["number"] for nid, n in qb.nodes.items()}
    bad = {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v}
    assert not bad, f"number mismatches (got, expected): {dict(list(bad.items())[:15])}"


def test_unlabeled(qb):
    entries = qb.report["unlabeled_results"]
    got = [(u["id"], u["file"], u["line"]) for u in entries]
    assert got == PINNED["unlabeled"]
    flagged = [nid for nid, n in qb.nodes.items() if n["unlabeled"]]
    assert flagged == [PINNED["unlabeled"][0][0]]
    assert qb.nodes[flagged[0]]["name_text"].startswith("Information up to a stopping time")


def test_no_unresolved_refs(qb):
    assert qb.report["unresolved_refs"] == []
    assert not qb.html.select("a.xref-unresolved")


def test_refs_resolved_pct(qb, orc):
    c = qb.report["counts"]
    assert c["refs_resolved_pct"] >= 95.0
    assert c["refs_resolved_pct"] == pytest.approx(100 * c["refs_to_nodes"] / c["refs_total"], abs=0.11)
    # refs_total may count labels (a \cref{a,b} counts 2) or commands (counts 1)
    text = "\n".join(oracle.strip_comments(f.read_text()) for f in oracle.source_files(QUANTBOOK))
    multi_extra = sum(len(m.group(1).split(",")) - 1 for m in re.finditer(r"\\[cC]ref\{([^}]*,[^}]*)\}", text))
    assert c["refs_total"] in {len(orc.refs), len(orc.refs) - multi_extra}, (c, len(orc.refs), multi_extra)


def test_edges_match_oracle(qb, orc):
    got = {(e["from"], e["to"]) for e in qb.edges}
    want = set(orc.edges)
    assert got == want, f"missing {sorted(want - got)[:15]}\nextra {sorted(got - want)[:15]}"
    assert len(qb.edges) == PINNED["edges"]


def test_edge_sources_and_counts_match_oracle(qb, orc):
    """One edge per (from,to): source=statement if any ref is in the statement, count = all refs."""
    got = {(e["from"], e["to"]): (e["source"], e["count"]) for e in qb.edges}
    want = {k: (v["source"], v["count"]) for k, v in orc.edges.items()}
    bad = {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v}
    assert not bad, f"(got, expected) source/count: {dict(list(bad.items())[:15])}"


def test_self_refs_dropped(qb, orc):
    """A proof citing its own equation: dropped and reported (DECISIONS 10).

    The contract does not say whether the report lists occurrences (22 today),
    distinct (node, label) pairs (11) or nodes (6, the BOOK_SURVEY figure); all are accepted.
    """
    n = len(qb.report["self_refs_dropped"])
    selfs = [r for r in orc.refs if r["node"] is not None and orc.label_owner.get(r["label"]) == r["node"]]
    assert len(selfs) == orc.self_refs
    pairs = {(r["node"], r["label"]) for r in selfs}
    nodes = {r["node"] for r in selfs}
    assert n in {len(selfs), len(pairs), len(nodes)}, \
        f"report lists {n}; source has {len(selfs)} occurrences, {len(pairs)} pairs, {len(nodes)} nodes"
    assert {s["node"] for s in qb.report["self_refs_dropped"]} == nodes


def test_non_result_refs(qb, orc):
    want = [r for r in orc.refs if r["label"] in orc.label_owner and orc.label_owner[r["label"]] is None]
    got = qb.report["non_result_refs"]
    assert len(got) == len(want), (len(got), len(want))
    kinds = {"eq": "equation", "sec": "section", "rem": "remark", "ch": "section"}
    for g in got:
        prefix = g["label"].split(":")[0]
        assert g["kind"] == kinds.get(prefix, "other"), g


def test_no_cycles(qb):
    assert qb.report["cycles"] == []


def test_ancestry_and_depth(qb):
    deps = qb.deps()
    for nid, size in PINNED["ancestry"].items():
        assert len(ancestors(deps, nid)) == size, nid
    assert max(longest_path_nodes(deps, nid) for nid in qb.nodes) == PINNED["max_depth"]
    for nid, k in PINNED["direct_deps"].items():
        assert len(deps[nid]) == k, (nid, sorted(deps[nid]))
    dependents = qb.dependents()
    for nid, k in PINNED["direct_dependents"].items():
        assert len(dependents[nid]) == k, (nid, sorted(dependents[nid]))


def test_every_label_is_an_html_id(qb, orc):
    missing = sorted(set(orc.all_labels) - set(qb.html.ids))
    assert not missing, f"{len(missing)} \\label's without id=... in book.html: {missing[:20]}"


def test_result_section_count(qb):
    assert qb.html_raw.count('<section class="result') == PINNED["nodes"]


def test_labels_resolve_to_nodes(qb, orc):
    """Equation labels inside a statement or proof are listed in that node's labels."""
    for lab, owner in orc.label_owner.items():
        if owner is not None:
            assert lab in qb.nodes[owner]["labels"], (lab, owner, qb.nodes[owner]["labels"])


def test_statement_html_nonempty(qb):
    empty = [nid for nid, n in qb.nodes.items() if not n["statement_html"].strip()]
    assert not empty


def test_proofs_attached(qb, orc):
    """58 proofs, each directly after its result (BOOK_SURVEY 2)."""
    with_proof = [nid for nid, n in qb.nodes.items() if n["proof_tex"] is not None]
    assert len(with_proof) == 58
    assert len(qb.html.select("div.proof")) >= 58
    for nid in with_proof:
        assert qb.html.select(f"div.proof[data-for={nid}]"), nid


def _mathjax_or_skip(qb):
    if not mathjax_ran(qb.html_raw):
        why = [w for w in qb.report.get("warnings", []) if "node" in w.get("message", "").lower()]
        if why:
            pytest.skip(f"MathJax did not run: {why[0]['message']}")
        pytest.fail("book.html has no <mjx-container> and the report gives no reason (CONTRACT 6)")


def test_no_raw_tex_outside_unknown(qb):
    _mathjax_or_skip(qb)
    raw = qb.html.raw_tex_outside_unknown
    assert not raw, f"{len(raw)} raw \\( or \\[ left in book.html: {raw[:10]}"


def test_math_readable(qb):
    """CONTRACT 7: every theorem-like environment renders with readable math."""
    _mathjax_or_skip(qb)
    errs = [m.group(0) for m in MATH_ERROR.finditer(qb.html_raw)]
    assert not errs, f"{len(errs)} MathJax errors/undefined macros, e.g. {errs[:5]}"
    # graph.json fragments keep math as TeX in span.math for the browser (book.fragments_math = "client")
    assert qb.graph["book"].get("fragments_math") == "client"
    for nid, n in qb.nodes.items():
        assert "mjx-container" not in n["statement_html"], nid
        bare = re.sub(r'<span class="math">[^<]*</span>', "", n["statement_html"])
        if "\\(" in bare or "\\[" in bare:
            pytest.fail(f"{nid}: statement_html has math outside <span class=\"math\">")


def test_no_unknown_commands(qb):
    unknown = qb.html.select("span.tex-unknown")
    assert not unknown, f"{len(unknown)} span.tex-unknown, e.g. {[u.attrs.get('title') for u in unknown[:10]]}"


def test_callouts_rendered(qb):
    assert len(qb.html.select("aside.callout.callout-intuition")) == 16
    assert len(qb.html.select("aside.callout.callout-pitfall")) == 15
    assert len(qb.html.select("div.remark")) == 18
