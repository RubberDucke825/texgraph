"""Independent, deliberately simple extractor used as a test oracle.

It understands only the regular LaTeX subset QuantBook uses (the (private) survey of the primary test book):
amsthm \\newtheorem declarations, one shared counter reset per \\chapter, every
proof directly after its result, and \\cref/\\Cref/\\eqref/\\ref/\\autoref refs.
It is NOT the parser under test and must never import from texgraph.
"""
from __future__ import annotations

import collections
import re
from dataclasses import dataclass, field
from pathlib import Path

COMMENT = re.compile(r"(?<!\\)%.*")
INPUT = re.compile(r"\\(input|include)\{([^}]+)\}")
NEWTHM = re.compile(r"\\newtheorem(\*?)\{(\w+)\}(?:\[(\w+)\])?\{([^}]*)\}(?:\[(\w+)\])?")
STYLE = re.compile(r"\\theoremstyle\{(\w+)\}")
TOKEN = re.compile(
    r"\\begin\{(?P<b>[\w*]+)\}|\\end\{(?P<e>[\w*]+)\}|\\label\{(?P<l>[^}]+)\}"
    r"|\\(?P<rc>cref|Cref|eqref|ref|autoref|crefrange|Crefrange)\*?\{(?P<r>[^}]+)\}(?:\{(?P<r2>[^}]+)\})?"
    r"|\\hyperref\[(?P<h>[^\]]+)\]"
    r"|\\chapter(?P<cs>\*?)\{"
)


def strip_comments(text: str) -> str:
    return "\n".join(COMMENT.sub("", line) for line in text.split("\n"))


def resolve_tex(base: Path, name: str) -> Path:
    p = base / name
    return p if p.suffix == ".tex" else p.with_name(p.name + ".tex")


def source_files(book: Path, main: str = "main.tex") -> list[Path]:
    """main.tex plus everything reachable through \\input/\\include, in order."""
    out: list[Path] = []

    def walk(p: Path) -> None:
        if not p.exists() or p in out:
            return
        out.append(p)
        for m in INPUT.finditer(strip_comments(p.read_text(encoding="utf-8"))):
            walk(resolve_tex(book, m.group(2)))

    walk(book / main)
    return out


@dataclass
class Oracle:
    types: dict[str, dict] = field(default_factory=dict)   # env -> {numbered, style}
    nodes: list[dict] = field(default_factory=list)        # {id, type, number, labels, file, line, unlabeled}
    label_owner: dict[str, str | None] = field(default_factory=dict)  # label -> node id or None
    all_labels: list[str] = field(default_factory=list)
    refs: list[dict] = field(default_factory=list)         # {label, ctx: statement|proof|None, node}
    edges: dict[tuple[str, str], dict] = field(default_factory=dict)  # (from,to) -> {source,count}
    self_refs: int = 0
    unresolved: list[str] = field(default_factory=list)

    def deps(self) -> dict[str, set[str]]:
        d: dict[str, set[str]] = collections.defaultdict(set)
        for (f, t) in self.edges:
            d[t].add(f)
        return d

    def dependents(self) -> dict[str, set[str]]:
        d: dict[str, set[str]] = collections.defaultdict(set)
        for (f, t) in self.edges:
            d[f].add(t)
        return d


def extract(book: Path, main: str = "main.tex") -> Oracle:
    o = Oracle()
    files = source_files(book, main)
    style = "plain"
    for p in files:
        for line in strip_comments(p.read_text(encoding="utf-8")).split("\n"):
            if m := STYLE.search(line):
                style = m.group(1)
            if m := NEWTHM.search(line):
                star, env = m.group(1), m.group(2)
                o.types[env] = {"numbered": not star and style != "remark", "style": style,
                                "display": m.group(4)}
    result_envs = {e for e, t in o.types.items() if t["numbered"]}

    chapter, counter = 0, 0
    stack: list[str] = []
    cur: dict | None = None          # node whose statement we are in
    last: dict | None = None         # last result (owner of the next proof)
    in_proof_of: dict | None = None
    for p in files:
        rel = p.relative_to(book).as_posix()
        for lineno, line in enumerate(strip_comments(p.read_text(encoding="utf-8")).split("\n"), 1):
            for m in TOKEN.finditer(line):
                if m.group("cs") is not None:
                    if m.group("cs") == "":
                        chapter, counter = chapter + 1, 0
                elif env := m.group("b"):
                    stack.append(env)
                    if env in result_envs:
                        counter += 1
                        cur = {"id": None, "type": env, "number": f"{chapter}.{counter}",
                               "labels": [], "file": rel, "line": lineno, "unlabeled": False}
                        o.nodes.append(cur)
                        last = cur
                    elif env == "proof":
                        in_proof_of = last
                    elif env in o.types:   # unnumbered theorem-like (remark): consumes nothing here
                        pass
                elif env := m.group("e"):
                    if stack and stack[-1] == env:
                        stack.pop()
                    if env in result_envs:
                        if cur is not None and cur["id"] is None:
                            cur["id"] = f"{cur['type']}-{cur['number']}"
                            cur["unlabeled"] = True
                        cur = None
                    elif env == "proof":
                        in_proof_of = None
                elif lab := m.group("l"):
                    o.all_labels.append(lab)
                    owner = cur if cur is not None else in_proof_of if "proof" in stack else None
                    if owner is not None:
                        owner["labels"].append(lab)
                        if owner["id"] is None:
                            owner["id"] = lab
                    o.label_owner[lab] = owner["id"] if owner is not None else None
                else:
                    raw = [m.group("r"), m.group("r2")] if m.group("r") else [m.group("h")]
                    labels = [x.strip() for r in raw if r for x in r.split(",") if x.strip()]
                    ctx, node = None, None
                    if cur is not None:
                        ctx, node = "statement", cur
                    elif "proof" in stack and in_proof_of is not None:
                        ctx, node = "proof", in_proof_of
                    # an unlabeled node gets its id at \end; keep the dict and resolve later
                    for lab in labels:
                        o.refs.append({"label": lab, "ctx": ctx, "node": node, "file": rel, "line": lineno})

    for r in o.refs:
        lab, node = r["label"], r["node"]
        r["node"] = node["id"] if node is not None else None
        if lab not in o.label_owner:
            o.unresolved.append(lab)
            continue
        target = o.label_owner[lab]
        if target is None or r["node"] is None:
            continue
        if target == r["node"]:
            o.self_refs += 1
            continue
        e = o.edges.setdefault((target, r["node"]), {"source": "proof", "count": 0})
        e["count"] += 1
        if r["ctx"] == "statement":
            e["source"] = "statement"
    return o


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


def depth(deps: dict[str, set[str]], x: str) -> int:
    """Nodes on the longest dependency path ending at x, counting x (acyclic graphs only)."""
    memo: dict[str, int] = {}

    def go(y: str) -> int:
        if y not in memo:
            memo[y] = 1 + max((go(d) for d in deps.get(y, ())), default=0)
        return memo[y]

    return go(x)
