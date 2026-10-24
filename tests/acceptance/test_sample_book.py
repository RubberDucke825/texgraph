"""Acceptance tests for examples/sample-book, the book `texgraph demo` serves and CI runs e2e on.

examples/sample-book/expected.json uses the corpus format (tests/corpus/README.md) and is
checked with the same rules as tests/corpus/*/expected.json. Skips while either is absent.
"""
from __future__ import annotations

import json

import pytest

from .conftest import REPO, invariant_problems, parse_book
from .test_corpus import KNOWN, MODIFIERS, check

BOOK = REPO / "examples" / "sample-book"
EXPECTED = BOOK / "expected.json"


def _load() -> dict:
    return json.loads(EXPECTED.read_text(encoding="utf-8")) if EXPECTED.exists() else {}


KEYS = [k for k in _load() if k not in MODIFIERS]

pytestmark = pytest.mark.skipif(not EXPECTED.exists(), reason=f"{EXPECTED.relative_to(REPO)} not present yet")


@pytest.fixture(scope="module")
def sample(require_cli, tmp_path_factory):
    return parse_book(BOOK, tmp_path_factory.mktemp("sample-book"), timeout=_load().get("timeout_s", 300))


def test_expected_json_is_well_formed():
    exp = _load()
    assert set(exp) <= KNOWN, f"unknown keys {set(exp) - KNOWN}"
    assert "nodes" in exp or "nodes_min" in exp
    assert (BOOK / exp.get("main_file", "main.tex")).exists()


def test_parse_succeeds_and_leaves_the_book_untouched(sample):
    p, diff = sample
    assert p.proc.returncode == 0, p.describe()
    # expected.json and the sources are the only things in the book dir; the parse must add nothing
    assert diff == [], f"the parser wrote into examples/sample-book: {diff}"


def test_invariants(sample):
    p, _ = sample
    probs = invariant_problems(p)
    assert not probs, "\n".join(probs[:40])


def test_has_a_dependency_chain(sample):
    """The demo and the e2e suite need something to explore."""
    p, _ = sample
    assert len(p.nodes) >= 5 and len(p.edges) >= 4, (len(p.nodes), len(p.edges))
    assert any(n["proof_tex"] for n in p.nodes.values()), "no result has a proof"


@pytest.mark.parametrize("key", KEYS)
def test_expectation(sample, key):
    exp = _load()
    p, _ = sample
    if not p.graph:
        pytest.fail(f"no graph.json produced\n{p.describe()}")
    probs = check(p, key, exp[key], exp)
    if probs and key in exp.get("optional", []):
        pytest.xfail(f"optional expectation not met: {probs[:3]}")
    assert not probs, f"[sample-book] {key}:\n  " + "\n  ".join(probs[:30])
