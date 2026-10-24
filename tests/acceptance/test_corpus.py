"""Run the CLI on every tests/corpus/<case>/ and check its expected.json.

Each expectation key becomes its own test id (e.g. test_expectation[cref-multi-edges]),
so a failure names the exact case and rule. Keys listed in expected["optional"]
xfail instead of failing. The format is documented in tests/corpus/README.md.
"""
from __future__ import annotations

import collections
import json
import subprocess
import sys

import pytest

from .conftest import (CORPUS, MATH_ERROR, Parsed, ancestors, invariant_problems, longest_path_nodes,
                       mathjax_ran, parse_book)

MODIFIERS = {"notes", "optional", "edges_exact", "verify", "verify_stub_files", "timeout_s"}


def load(case: str) -> dict:
    return json.loads((CORPUS / case / "expected.json").read_text(encoding="utf-8"))


CASES = sorted(p.parent.name for p in CORPUS.glob("*/expected.json"))


def not_fetched(case: str) -> str | None:
    """Cases with a fetch.py (third-party text, not committed) skip until they are fetched."""
    fetch = CORPUS / case / "fetch.py"
    if fetch.exists() and not (CORPUS / case / load(case).get("main_file", "main.tex")).exists():
        return f"{case} not fetched: run python {fetch.relative_to(CORPUS.parents[1])}"
    return None
PARAMS = [pytest.param(c, k, id=f"{c}-{k}") for c in CASES for k in load(c) if k not in MODIFIERS]


# ------------------------------------------------------------------- the checks

def _set_eq(got, want, what):
    got, want = set(got), set(want)
    if got != want:
        return [f"{what}: missing {sorted(want - got)[:15]}, unexpected {sorted(got - want)[:15]}"]
    return []


def _subset(got, want, what):
    missing = sorted(set(want) - set(got))
    return [f"{what}: missing {missing[:20]}"] if missing else []


def _count(got: int, want: int, what: str, items=None):
    return [] if got == want else [f"{what}: got {got}, expected {want}" + (f" -- {items[:8]}" if items else "")]


def check(p: Parsed, key: str, want, exp: dict) -> list[str]:
    nodes, rep, h = p.nodes, p.report, p.html
    deps = p.deps()
    if key == "nodes":
        return _count(len(nodes), want, "node count", sorted(nodes))
    if key == "nodes_min":
        return [] if len(nodes) >= want else [f"only {len(nodes)} nodes (< {want})"]
    if key == "node_ids":
        return _subset(nodes, want, "node ids")
    if key == "absent_node_ids":
        return [f"{i} must not be a node" for i in want if i in nodes]
    if key == "edges":
        got = {(e["from"], e["to"], e["source"]) for e in p.edges}
        wanted = {tuple(e) for e in want}
        if exp.get("edges_exact"):
            return _set_eq(got, wanted, "edges (from, to, source)")
        return _subset(got, wanted, "edges (from, to, source)")
    if key == "edges_min":
        return [] if len(p.edges) >= want else [f"only {len(p.edges)} edges (< {want})"]
    if key == "edge_counts":
        c = collections.Counter()
        for e in p.edges:
            c[f"{e['from']}->{e['to']}"] += e["count"]
        return [f"edge {k}: count {c.get(k)}, expected {v}" for k, v in want.items() if c.get(k) != v]
    if key == "labels":
        return [f"{nid}.labels {nodes.get(nid, {}).get('labels')} lacks {sorted(set(labs) - set(nodes.get(nid, {}).get('labels', [])))}"
                for nid, labs in want.items() if not set(labs) <= set(nodes.get(nid, {}).get("labels", []))]
    if key == "xrefs":
        out = []
        for x in want:
            sel = f"a.xref[data-label={x['label']}][data-node-id={x['node_id']}][data-kind={x['kind']}]"
            if not h.select(sel):
                seen = [a.attrs for a in h.select(f"a.xref[data-label={x['label']}]")][:3]
                out.append(f"no {sel}; xrefs with that label: {seen}")
        return out
    if key == "main_file":
        return [] if p.graph["book"]["main_file"] == want else [f"book.main_file {p.graph['book']['main_file']!r} != {want!r}"]
    if key == "equation_numbers":
        out = []
        for lab, num in want.items():
            got = [e.attrs.get("data-number") for e in h.elements if e.attrs.get("id") == lab]
            if num not in got:
                out.append(f"element id={lab!r}: data-number {got}, expected {num!r}")
        return out
    if key == "html_ids":
        return _subset(h.ids, want, "id attributes in book.html")
    if key == "unresolved":
        return _count(len(rep["unresolved_refs"]), want, "unresolved_refs", rep["unresolved_refs"])
    if key == "unresolved_labels":
        return _subset({u["label"] for u in rep["unresolved_refs"]}, want, "unresolved labels")
    if key == "unresolved_have_location":
        return [f"no file/line: {u}" for u in rep["unresolved_refs"]
                if not u.get("file") or not isinstance(u.get("line"), int) or u["line"] < 1]
    if key == "unlabeled":
        flagged = [n for n in nodes if nodes[n]["unlabeled"]]
        return (_count(len(rep["unlabeled_results"]), want, "report.unlabeled_results")
                + _count(len(flagged), want, "nodes with unlabeled=true", flagged))
    if key == "unlabeled_ids":
        return (_set_eq([u["id"] for u in rep["unlabeled_results"]], want, "report.unlabeled_results ids")
                + [f"{i}: labels must be empty, got {nodes[i]['labels']}" for i in want if i in nodes and nodes[i]["labels"]])
    if key == "non_result_refs":
        return _count(len(rep["non_result_refs"]), want, "non_result_refs", rep["non_result_refs"])
    if key == "self_refs_dropped":
        return _count(len(rep["self_refs_dropped"]), want, "self_refs_dropped", rep["self_refs_dropped"])
    if key == "cycles":
        return _count(len(rep["cycles"]), want, "cycles", rep["cycles"])
    if key == "cycle_members":
        got = sorted(sorted(set(c)) for c in rep["cycles"])
        return [] if got == sorted(sorted(c) for c in want) else [f"cycles {rep['cycles']} != {want}"]
    if key == "numbers":
        return [f"{i}: number {nodes[i]['number'] if i in nodes else '<no node>'!r}, expected {v!r}"
                for i, v in want.items() if i not in nodes or nodes[i]["number"] != v]
    if key == "types":
        types = p.graph["book"]["types"]
        out = []
        for t, fields in want.items():
            if t not in types:
                out.append(f"type {t!r} missing from book.types {sorted(types)}")
                continue
            out += [f"types.{t}.{k} = {types[t].get(k)!r}, expected {v!r}" for k, v in fields.items() if types[t].get(k) != v]
        return out
    if key == "absent_types":
        types = p.graph["book"]["types"]
        used = {n["type"] for n in nodes.values()}
        return [f"{t!r} must not be a node type" for t in want if t in types or t in used]
    if key == "type_counts_min":
        c = collections.Counter(n["type"] for n in nodes.values())
        return [f"{t}: {c[t]} nodes (< {v})" for t, v in want.items() if c[t] < v]
    if key == "must_render":
        return [f"text {s!r} not found in book.html" for s in want if s not in h.text]
    if key == "must_not_render":
        return [f"visible text contains {s!r}" for s in want if s in h.text]
    if key == "no_math_errors":
        if not mathjax_ran(p.html_raw):
            pytest.skip("MathJax did not run (no <mjx-container>), nothing to check")
        errs = [m.group(0) for m in MATH_ERROR.finditer(p.html_raw)]
        return [f"{len(errs)} MathJax errors / undefined macros: {errs[:5]}"] if errs else []
    if key == "name_tex":
        return [f"{i}.name_tex {nodes.get(i, {}).get('name_tex')!r} != {v!r}" for i, v in want.items()
                if nodes.get(i, {}).get("name_tex") != v]
    if key == "name_text_contains":
        return [f"{i}.name_text {nodes.get(i, {}).get('name_text')!r} lacks {v!r}" for i, v in want.items()
                if v not in nodes.get(i, {}).get("name_text", "")]
    if key == "proof_null":
        return [f"{i} must have no proof, got {str(nodes[i]['proof_tex'])[:80]!r}" for i in want
                if i not in nodes or nodes[i]["proof_tex"] is not None]
    if key == "proof_nonnull":
        return [f"{i} must have a proof" for i in want if i not in nodes or not nodes[i]["proof_tex"]]
    if key == "proof_for":
        return [f"no div.proof[data-for={i}]" for i in want if not h.select(f"div.proof[data-for={i}]")]
    if key == "locations":
        return [f"{i}.location.file {nodes.get(i, {}).get('location', {}).get('file')!r} != {v!r}"
                for i, v in want.items() if nodes.get(i, {}).get("location", {}).get("file") != v]
    if key == "source_files":
        return _subset({s["path"] for s in p.graph["book"]["source_files"]}, want, "book.source_files")
    if key == "absent_source_files":
        got = {s["path"] for s in p.graph["book"]["source_files"]}
        return [f"{f} must not be in book.source_files" for f in want if f in got]
    if key == "warnings_mention":
        ws = rep["warnings"]
        return [f"no warning mentions {s!r}: {ws[:5]}" for s in want
                if not any(s in (w.get("message", "") + " " + str(w.get("file", ""))) for w in ws)]
    if key == "warnings_not_mention":
        ws = rep["warnings"]
        return [f"a warning mentions {s!r}: {w}" for s in want for w in ws
                if s in (w.get("message", "") + " " + str(w.get("file", "")))]
    if key == "warnings_min":
        return [] if len(rep["warnings"]) >= want else [f"{len(rep['warnings'])} warnings (< {want}): {rep['warnings']}"]
    if key == "html_selectors_min":
        return [f"{len(h.select(s))} x {s} (< {n})" for s, n in want.items() if len(h.select(s)) < n]
    if key == "ancestry":
        return [f"{i}: {len(ancestors(deps, i))} ancestors, expected {v}" for i, v in want.items()
                if len(ancestors(deps, i)) != v]
    if key == "depth":
        return [f"{i}: depth {longest_path_nodes(deps, i)}, expected {v}" for i, v in want.items()
                if longest_path_nodes(deps, i) != v]
    raise KeyError(key)


KNOWN = MODIFIERS | {
    "nodes", "nodes_min", "node_ids", "absent_node_ids", "edges", "edges_min", "edge_counts", "labels",
    "xrefs", "html_ids", "unresolved", "unresolved_labels", "unresolved_have_location", "unlabeled",
    "unlabeled_ids", "non_result_refs", "self_refs_dropped", "cycles", "cycle_members", "numbers", "types",
    "absent_types", "type_counts_min", "must_render", "must_not_render", "no_math_errors", "name_tex",
    "name_text_contains", "proof_null", "proof_nonnull", "proof_for", "locations", "source_files",
    "warnings_mention", "warnings_not_mention", "warnings_min", "absent_source_files", "html_selectors_min", "ancestry", "depth", "main_file",
    "equation_numbers"}


# ---------------------------------------------------------- tests without the CLI

@pytest.mark.parametrize("case", CASES)
def test_expected_json_is_well_formed(case):
    exp = load(case)
    assert set(exp) <= KNOWN, f"unknown keys {set(exp) - KNOWN}"
    assert set(exp.get("optional", [])) <= set(exp), "optional lists a key that is not present"
    if reason := not_fetched(case):
        pytest.skip(reason)
    assert (CORPUS / case / exp.get("main_file", "main.tex")).exists()
    assert "nodes" in exp or "nodes_min" in exp


def test_generated_cases_are_up_to_date(tmp_path):
    subprocess.run([sys.executable, "-I", str(CORPUS / "gen.py"), str(tmp_path)], check=True, capture_output=True)
    for case in ("deep-chain", "wide"):
        for f in ("main.tex", "expected.json"):
            assert (tmp_path / case / f).read_text() == (CORPUS / case / f).read_text(), \
                f"{case}/{f} is stale: rerun python3 tests/corpus/gen.py"


# ------------------------------------------------------------- tests with the CLI

@pytest.fixture(scope="session")
def parsed_case(require_cli, tmp_path_factory):
    cache: dict[str, tuple[Parsed, list[str]]] = {}

    def get(case: str) -> tuple[Parsed, list[str]]:
        if reason := not_fetched(case):
            pytest.skip(reason)
        if case not in cache:
            timeout = load(case).get("timeout_s", 300)
            cache[case] = parse_book(CORPUS / case, tmp_path_factory.mktemp(case), timeout=timeout)
        return cache[case]

    return get


@pytest.mark.parametrize("case", CASES)
def test_parse_succeeds(parsed_case, case):
    p, diff = parsed_case(case)
    assert p.proc.returncode == 0, p.describe()
    assert diff == [], f"the parser wrote into tests/corpus/{case}: {diff}"


@pytest.mark.parametrize("case", CASES)
def test_invariants(parsed_case, case):
    p, _ = parsed_case(case)
    probs = invariant_problems(p)
    assert not probs, "\n".join(probs[:40])


@pytest.mark.parametrize("case,key", PARAMS)
def test_expectation(parsed_case, case, key):
    exp = load(case)
    p, _ = parsed_case(case)
    if not p.graph:
        pytest.fail(f"no graph.json produced\n{p.describe()}")
    probs = check(p, key, exp[key], exp)
    if probs and key in exp.get("optional", []):
        pytest.xfail(f"optional expectation not met: {probs[:3]}")
    assert not probs, f"[{case}] {key}:\n  " + "\n  ".join(probs[:30])
