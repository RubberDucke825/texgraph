"""Shared helpers for the black-box acceptance tests.

These tests only use the CLI contract (CONTRACT.md 6) and the output files
(CONTRACT.md 2-4); they never import texgraph. Run with

    uv run pytest tests/acceptance

Environment overrides:
    TEXGRAPH_CMD        command prefix instead of "uv run --project <repo> texgraph"
    TEXGRAPH_QUANTBOOK  path of the QuantBook folder; test_quantbook.py skips when unset
"""
from __future__ import annotations

import collections
import functools
import json
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CORPUS = REPO / "tests" / "corpus"
SCHEMA = REPO / "schema" / "graph.schema.json"
QUANTBOOK: Path | None = Path(os.environ["TEXGRAPH_QUANTBOOK"]).expanduser() if os.environ.get("TEXGRAPH_QUANTBOOK") else None


# --------------------------------------------------------------------------- CLI

def texgraph_cmd() -> list[str]:
    if env := os.environ.get("TEXGRAPH_CMD"):
        return shlex.split(env)
    return ["uv", "run", "--project", str(REPO), "texgraph"]


@functools.cache
def cli_unavailable_reason() -> str | None:
    """None if `texgraph parse ... --out DIR` is implemented, else why the tests must skip."""
    cmd = texgraph_cmd()
    if shutil.which(cmd[0]) is None:
        return f"{cmd[0]!r} not on PATH"
    try:
        r = subprocess.run([*cmd, "parse", "--help"], cwd=REPO, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "`texgraph parse --help` timed out"
    out = r.stdout + r.stderr
    if r.returncode != 0:
        return f"`texgraph parse --help` failed (exit {r.returncode}): {out.strip()[-300:]}"
    if "--out" not in out:
        return "texgraph CLI is still the skeleton: `parse` has no --out option yet (CONTRACT 6)"
    return None


@pytest.fixture(scope="session")
def require_cli() -> None:
    if reason := cli_unavailable_reason():
        pytest.skip(reason)


def run_parse(book: Path, out: Path, timeout: float = 600) -> subprocess.CompletedProcess:
    return subprocess.run([*texgraph_cmd(), "parse", str(book), "--out", str(out), "--force"],
                          cwd=REPO, capture_output=True, text=True, timeout=timeout)


# ---------------------------------------------------------------------- snapshots

def snapshot(root: Path) -> dict[str, tuple]:
    """Every file and directory under root: relative path -> (kind, size, mtime_ns).

    Directory mtimes are included so that a file created and deleted again during
    the parse (e.g. a stray .aux) is still detected.
    """
    snap: dict[str, tuple] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        d = Path(dirpath)
        st = d.lstat()
        snap[d.relative_to(root).as_posix() + "/"] = ("dir", None, st.st_mtime_ns)
        for name in filenames:
            p = d / name
            st = p.lstat()
            snap[p.relative_to(root).as_posix()] = ("file", st.st_size, st.st_mtime_ns)
    return snap


def snapshot_diff(before: dict, after: dict) -> list[str]:
    out = [f"created: {p}" for p in sorted(after.keys() - before.keys())]
    out += [f"deleted: {p}" for p in sorted(before.keys() - after.keys())]
    out += [f"changed: {p} {before[p]} -> {after[p]}" for p in sorted(before.keys() & after.keys())
            if before[p] != after[p]]
    return out


# --------------------------------------------------------------------------- HTML

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SELECTOR = re.compile(r"^(?P<tag>[a-z][\w-]*)?(?P<rest>(?:\.[\w-]+|\[[\w-]+=[^\]]*\])*)$")


@dataclass
class Element:
    tag: str
    attrs: dict[str, str]
    text: str = ""          # text content (filled at end tag), entities decoded

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())


class BookHTML(HTMLParser):
    """Minimal DOM-ish view of book.html: all elements, ids, visible text."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.elements: list[Element] = []
        self._stack: list[tuple[Element, list[str]]] = []
        self.text_parts: list[str] = []          # all text outside <svg>/<mjx-container>/<span class=math>
        self.raw_tex_outside_unknown: list[str] = []
        self.feed(html)
        self.close()
        self.text = normalize("".join(self.text_parts))
        self.ids = collections.Counter(e.attrs["id"] for e in self.elements if "id" in e.attrs)

    def _inside(self, pred) -> bool:
        return any(pred(e) for e, _ in self._stack)

    def handle_starttag(self, tag, attrs):
        el = Element(tag, {k: (v or "") for k, v in attrs})
        self.elements.append(el)
        if tag not in VOID:
            self._stack.append((el, []))

    def handle_startendtag(self, tag, attrs):
        self.elements.append(Element(tag, {k: (v or "") for k, v in attrs}))

    def handle_endtag(self, tag):
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0].tag == tag:
                for el, parts in self._stack[i:]:
                    el.text = normalize("".join(parts))
                del self._stack[i:]
                return

    def handle_data(self, data):
        for _, parts in self._stack:
            parts.append(data)
        in_math = self._inside(lambda e: e.tag in ("svg", "mjx-container")
                               or (e.tag == "span" and "math" in e.classes))
        if not in_math:
            self.text_parts.append(data)
        if not self._inside(lambda e: "tex-unknown" in e.classes) and re.search(r"\\[(\[]", data):
            self.raw_tex_outside_unknown.append(data.strip()[:120])

    def select(self, selector: str) -> list[Element]:
        m = SELECTOR.match(selector)
        assert m, f"unsupported selector {selector!r}"
        tag = m.group("tag")
        classes = re.findall(r"\.([\w-]+)", m.group("rest"))
        attrs = re.findall(r"\[([\w-]+)=([^\]]*)\]", m.group("rest"))
        return [e for e in self.elements
                if (tag is None or e.tag == tag) and set(classes) <= e.classes
                and all(e.attrs.get(k) == v.strip("\"'") for k, v in attrs)]


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


MATH_ERROR = re.compile(r'data-mjx-error|data-mml-node="merror"|data-mml-node="mtext"[^>]*fill="red"')


def mathjax_ran(html: str) -> bool:
    return "<mjx-container" in html


# -------------------------------------------------------------------- parse result

@dataclass
class Parsed:
    book: Path
    out: Path
    proc: subprocess.CompletedProcess
    graph: dict = field(default_factory=dict)
    report: dict = field(default_factory=dict)
    html_raw: str = ""
    html: BookHTML | None = None

    @classmethod
    def load(cls, book: Path, out: Path, proc: subprocess.CompletedProcess) -> "Parsed":
        p = cls(book, out, proc)
        if (out / "graph.json").exists():
            p.graph = json.loads((out / "graph.json").read_text(encoding="utf-8"))
        if (out / "report.json").exists():
            p.report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        if (out / "book.html").exists():
            p.html_raw = (out / "book.html").read_text(encoding="utf-8")
            p.html = BookHTML(p.html_raw)
        return p

    @property
    def nodes(self) -> dict[str, dict]:
        return {n["id"]: n for n in self.graph.get("nodes", [])}

    @property
    def edges(self) -> list[dict]:
        return self.graph.get("edges", [])

    def deps(self) -> dict[str, set[str]]:
        d: dict[str, set[str]] = collections.defaultdict(set)
        for e in self.edges:
            d[e["to"]].add(e["from"])
        return d

    def dependents(self) -> dict[str, set[str]]:
        d: dict[str, set[str]] = collections.defaultdict(set)
        for e in self.edges:
            d[e["from"]].add(e["to"])
        return d

    def describe(self) -> str:
        return (f"exit {self.proc.returncode}\n--- stdout ---\n{self.proc.stdout[-2000:]}"
                f"\n--- stderr ---\n{self.proc.stderr[-4000:]}")


def parse_book(book: Path, tmp: Path, timeout: float = 600) -> tuple[Parsed, list[str]]:
    """Run the CLI on book into tmp/out; returns the result and the book-dir diff (must be empty)."""
    out = tmp / "out"
    before = snapshot(book)
    proc = run_parse(book, out, timeout=timeout)
    diff = snapshot_diff(before, snapshot(book))
    return Parsed.load(book, out, proc), diff


# --------------------------------------------------------------------- invariants

def invariant_problems(p: Parsed) -> list[str]:
    """Contract rules that hold for every book (CONTRACT 2-4)."""
    import jsonschema

    probs: list[str] = []
    for f in ("graph.json", "book.html", "report.json"):
        if not (p.out / f).exists():
            probs.append(f"missing output file {f}")
    if probs:
        return probs
    if mathjax_ran(p.html_raw) and not (p.out / "mathjax.css").exists():
        probs.append("MathJax output present but mathjax.css missing")
    schema = json.loads(SCHEMA.read_text())
    for err in sorted(jsonschema.Draft202012Validator(schema).iter_errors(p.graph), key=str)[:10]:
        probs.append(f"schema: {'/'.join(map(str, err.absolute_path))}: {err.message[:200]}")
    if probs:
        return probs

    nodes = p.nodes
    ids = [n["id"] for n in p.graph["nodes"]]
    if dup := [i for i, c in collections.Counter(ids).items() if c > 1]:
        probs.append(f"duplicate node ids {dup[:10]}")
    types = p.graph["book"]["types"]
    for n in p.graph["nodes"]:
        if n["type"] not in types:
            probs.append(f"{n['id']}: type {n['type']!r} not in book.types")
        if n["location"]["anchor"] != n["id"]:
            probs.append(f"{n['id']}: location.anchor {n['location']['anchor']!r} != id")
        if not normalize(re.sub(r"<[^>]*>", " ", n["statement_html"])) and "<mjx-container" not in n["statement_html"] \
                and 'class="math"' not in n["statement_html"]:
            probs.append(f"{n['id']}: empty statement_html")
    for e in p.edges:
        if e["from"] not in nodes or e["to"] not in nodes:
            probs.append(f"edge to/from unknown id: {e}")
        if e["from"] == e["to"]:
            probs.append(f"self edge {e}")
    triples = collections.Counter((e["from"], e["to"], e["source"]) for e in p.edges)
    if dup := [t for t, c in triples.items() if c > 1]:
        probs.append(f"duplicate (from,to,source) edges {dup[:5]}")

    r = p.report
    for k in ("counts", "unresolved_refs", "unlabeled_results", "non_result_refs",
              "self_refs_dropped", "cycles", "warnings"):
        if k not in r:
            probs.append(f"report.json lacks {k!r}")
    c = r.get("counts", {})
    if c.get("nodes") != len(nodes):
        probs.append(f"report counts.nodes {c.get('nodes')} != {len(nodes)} nodes")
    if c.get("edges") != len(p.edges):
        probs.append(f"report counts.edges {c.get('edges')} != {len(p.edges)} edges")
    for u in r.get("unresolved_refs", []):
        if not u.get("file") or not isinstance(u.get("line"), int) or u["line"] < 1:
            probs.append(f"unresolved ref without file+line: {u}")

    h = p.html
    sections = {e.attrs.get("id"): e for e in h.select("section.result")}
    if len(h.select("section.result")) != len(nodes):
        probs.append(f"{len(h.select('section.result'))} section.result in book.html != {len(nodes)} nodes")
    for nid, n in nodes.items():
        s = sections.get(nid)
        if s is None:
            probs.append(f"{nid}: no <section class=\"result\" id=...> in book.html")
            continue
        for attr, want in (("data-node-id", nid), ("data-type", n["type"]), ("data-number", n["number"])):
            if s.attrs.get(attr) != want:
                probs.append(f"{nid}: section {attr}={s.attrs.get(attr)!r}, expected {want!r}")
    for a in h.select("a.xref"):
        nid = a.attrs.get("data-node-id", "")
        if nid and nid not in nodes:
            probs.append(f"xref data-node-id {nid!r} is not a node")
    if dup := [i for i, c in h.ids.items() if c > 1]:
        probs.append(f"duplicate id attributes in book.html: {dup[:10]}")
    return probs


# ------------------------------------------------------------------- graph helpers

def ancestors(deps: dict[str, set[str]], x: str) -> set[str]:
    seen: set[str] = set()
    todo = [x]
    while todo:
        for d in deps.get(todo.pop(), ()):
            if d not in seen:
                seen.add(d)
                todo.append(d)
    seen.discard(x)
    return seen


def longest_path_nodes(deps: dict[str, set[str]], x: str) -> int:
    memo: dict[str, int] = {}

    def go(y: str, stack: frozenset) -> int:
        if y in stack:          # cycle guard: do not loop
            return 0
        if y not in memo:
            memo[y] = 1 + max((go(d, stack | {y}) for d in deps.get(y, ())), default=0)
        return memo[y]

    return go(x, frozenset())
